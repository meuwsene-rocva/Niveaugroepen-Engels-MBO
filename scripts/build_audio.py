#!/usr/bin/env python3
"""Generate realistic multi-voice MP3 listening tracks from JSON scripts.

Features:
- Single Source of Truth 30-voice English allowlist imported & re-exported from
  ``level_loader.VERIFIED_ENGLISH_VOICES``.
- Global cross-process advisory file lock (``/tmp/engels_op_niveau_tts.lock``
  via ``fcntl.flock``) combined with ``asyncio.Semaphore(concurrency)`` and
  pacing jitter to eliminate Edge-TTS WebSocket close-code-1006 throttling.
- 5x exponential backoff retry (2, 4, 8, 16, 30s) with per-segment timeout,
  empty-segment detection, and partial temp-file cleanup.
- Per-level SHA-256 cache manifest (``.audio_manifest.json``) with strict 3-way
  ``--skip-existing`` verification (file exists & non-empty, ``ffprobe >= 10s``,
  and canonical SHA-256 match) and atomic manifest updates.
- Full support for ``exam_listening`` (128k, M1 compatible),
  ``practice_listening`` (96k mono, single-pass default), and ``dictation``
  (128k mono, ``-10%`` rate, 4000ms turn pause + optional pass-2 pause).
"""

from __future__ import annotations

import argparse
import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile
from typing import Any

import aiohttp
import edge_tts
import edge_tts.exceptions
from pydub import AudioSegment
from pydub.generators import Sine

try:
    from level_loader import VERIFIED_ENGLISH_VOICES, discover_levels, load_level
except ImportError:
    from scripts.level_loader import VERIFIED_ENGLISH_VOICES, discover_levels, load_level

# Re-export as Single Source of Truth
VERIFIED_ENGLISH_VOICES = VERIFIED_ENGLISH_VOICES

ROOT: Path = Path(__file__).resolve().parent.parent
CONTENT: Path = ROOT / "content"
AUDIO_OUT: Path = ROOT / "dist" / "audio"

DEFAULT_LOCK_PATH: Path = Path("/tmp/engels_op_niveau_tts.lock")
DEFAULT_CONCURRENCY: int = 2
DEFAULT_RETRY_DELAYS: tuple[float, ...] = (2.0, 4.0, 8.0, 16.0, 30.0)
DEFAULT_PACING_JITTER: float = 0.25
DEFAULT_SEGMENT_TIMEOUT_SEC: float = 60.0
MIN_VALID_MP3_DURATION_SEC: float = 10.0
MANIFEST_FILENAME: str = ".audio_manifest.json"

RETRYABLE_TTS_ERRORS: tuple[type[BaseException], ...] = (
    edge_tts.exceptions.EdgeTTSException,
    aiohttp.ClientError,
    ConnectionError,
    TimeoutError,
    OSError,
)

TRACK_MODE_DEFAULTS: dict[str, dict[str, Any]] = {
    "exam_listening": {
        "bitrate": "128k",
        "ffmpeg_parameters": [],
        "play_twice": True,
        "speech_rate": "-2%",
        "intro_pause_ms": 3500,
        "default_turn_pause_ms": 400,
        "repeat_prompt": "You will now hear the recording a second time.",
        "end_prompt": "That is the end of this recording. Please check your answers.",
    },
    "practice_listening": {
        "bitrate": "96k",
        "ffmpeg_parameters": ["-ac", "1"],
        "play_twice": False,
        "speech_rate": "-2%",
        "intro_pause_ms": 2500,
        "default_turn_pause_ms": 400,
        "repeat_prompt": "You will now hear the recording a second time.",
        "end_prompt": "That is the end of this recording. Please check your answers.",
    },
    "dictation": {
        "bitrate": "128k",
        "ffmpeg_parameters": ["-ac", "1"],
        "play_twice": True,
        "speech_rate": "-10%",
        "intro_pause_ms": 3000,
        "default_turn_pause_ms": 4000,
        "repeat_prompt": "You will now hear the dictation a second time to check your spelling.",
        "end_prompt": "That is the end of the dictation. Please check your spelling carefully.",
    },
}

SynthFn = Callable[[str, str, str, Path, int], Awaitable[AudioSegment]]
DurationProbeFn = Callable[[Path], float | None]


def _display_path(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(ROOT))
    except ValueError:
        return str(path)


def make_chime(duration_ms: int = 380) -> AudioSegment:
    """Synthesize a clean, copyright-free two-tone exam cue chime."""
    t1 = Sine(660).to_audio_segment(duration=duration_ms // 2).apply_gain(-14).fade_in(15).fade_out(40)
    t2 = Sine(880).to_audio_segment(duration=duration_ms // 2).apply_gain(-14).fade_in(15).fade_out(60)
    return t1 + t2


def _resolve_track_settings(track: dict[str, Any]) -> dict[str, Any]:
    """Resolve effective track settings by combining mode defaults with explicit overrides."""
    track_type = track.get("track_type") or "exam_listening"
    if track_type not in TRACK_MODE_DEFAULTS:
        valid = ", ".join(sorted(TRACK_MODE_DEFAULTS))
        raise ValueError(
            f"Track '{track.get('id', '?')}': unsupported track_type '{track_type}'. "
            f"Expected one of: {valid}."
        )
    defaults = TRACK_MODE_DEFAULTS[track_type]

    play_twice = (
        bool(track["play_twice"])
        if "play_twice" in track and track["play_twice"] is not None
        else bool(defaults["play_twice"])
    )
    speech_rate = (
        str(track["speech_rate"])
        if track.get("speech_rate")
        else str(defaults["speech_rate"])
    )
    intro_pause_ms = (
        int(track["intro_pause_ms"])
        if "intro_pause_ms" in track and track["intro_pause_ms"] is not None
        else int(defaults["intro_pause_ms"])
    )
    repeat_prompt = (
        str(track["repeat_prompt"])
        if track.get("repeat_prompt")
        else str(defaults["repeat_prompt"])
    )
    end_prompt = (
        str(track["end_prompt"])
        if track.get("end_prompt")
        else str(defaults["end_prompt"])
    )

    return {
        "track_type": track_type,
        "bitrate": str(defaults["bitrate"]),
        "ffmpeg_parameters": list(defaults["ffmpeg_parameters"]),
        "play_twice": play_twice,
        "speech_rate": speech_rate,
        "intro_pause_ms": intro_pause_ms,
        "default_turn_pause_ms": int(defaults["default_turn_pause_ms"]),
        "repeat_prompt": repeat_prompt,
        "end_prompt": end_prompt,
    }


def validate_track(track: dict[str, Any]) -> None:
    """Validate speaker voices, Narrator presence, and dialogue speaker references.

    Raises ``ValueError`` immediately (no retries) on any invalid voice or schema defect.
    """
    tid = track.get("id", "<unnamed>")
    _resolve_track_settings(track)

    intro_text = track.get("intro_text")
    if not isinstance(intro_text, str) or not intro_text.strip():
        raise ValueError(f"Track '{tid}': 'intro_text' must be a non-empty string.")

    speakers = track.get("speakers")
    if not isinstance(speakers, dict) or not speakers:
        raise ValueError(f"Track '{tid}': 'speakers' must be a non-empty mapping.")
    if "Narrator" not in speakers:
        raise ValueError(f"Track '{tid}': 'speakers' must include required key 'Narrator'.")

    for speaker_name, voice_id in speakers.items():
        if not isinstance(voice_id, str) or voice_id not in VERIFIED_ENGLISH_VOICES:
            raise ValueError(
                f"Track '{tid}': speaker '{speaker_name}' uses unverified/invalid TTS voice "
                f"'{voice_id}'. Voice must be in VERIFIED_ENGLISH_VOICES ({len(VERIFIED_ENGLISH_VOICES)} voices)."
            )

    dialogue = track.get("dialogue")
    if not isinstance(dialogue, list) or not dialogue:
        raise ValueError(f"Track '{tid}': 'dialogue' must be a non-empty list.")

    for idx, turn in enumerate(dialogue):
        if not isinstance(turn, dict):
            raise ValueError(f"Track '{tid}': dialogue turn {idx} must be an object.")
        spk = turn.get("speaker")
        if spk not in speakers:
            raise ValueError(
                f"Track '{tid}': dialogue turn {idx} references undeclared speaker '{spk}'."
            )
        txt = turn.get("text")
        if not isinstance(txt, str) or not txt.strip():
            raise ValueError(f"Track '{tid}': dialogue turn {idx} has empty text.")


def compute_track_hash(track: dict[str, Any]) -> str:
    """Compute a deterministic SHA-256 hex digest over resolved track content & settings."""
    settings = _resolve_track_settings(track)
    canonical_payload = {
        "title": track.get("title", ""),
        "play_twice": settings["play_twice"],
        "speech_rate": settings["speech_rate"],
        "track_type": settings["track_type"],
        "intro_pause_ms": settings["intro_pause_ms"],
        "intro_text": track.get("intro_text", ""),
        "repeat_prompt": settings["repeat_prompt"],
        "end_prompt": settings["end_prompt"],
        "speakers": track.get("speakers", {}),
        "dialogue": track.get("dialogue", []),
    }
    raw = json.dumps(canonical_payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def probe_mp3_duration(path: Path) -> float | None:
    """Return duration in seconds of an MP3 via ``ffprobe``, or ``None`` if unreadable."""
    mp3_path = Path(path)
    if not mp3_path.is_file():
        return None
    try:
        res = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", str(mp3_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode != 0 or not res.stdout.strip():
            return None
        info = json.loads(res.stdout).get("format", {})
        dur = info.get("duration")
        return float(dur) if dur is not None else None
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return None


def _load_manifest(manifest_path: Path) -> dict[str, Any]:
    if not manifest_path.is_file():
        return {"schema_version": 1, "tracks": {}}
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("tracks"), dict):
            return data
    except (OSError, json.JSONDecodeError):
        pass
    return {"schema_version": 1, "tracks": {}}


def _save_manifest_atomic(manifest_path: Path, manifest: dict[str, Any]) -> None:
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(manifest, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    fd, tmp_name = tempfile.mkstemp(
        dir=str(manifest_path.parent),
        prefix=".audio_manifest_",
        suffix=".tmp",
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        tmp_path.replace(manifest_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def should_skip_track(
    out_path: Path,
    current_hash: str,
    manifest: dict[str, Any],
    *,
    duration_probe: DurationProbeFn = probe_mp3_duration,
    min_duration_sec: float = MIN_VALID_MP3_DURATION_SEC,
) -> bool:
    """Return True iff MP3 exists (>0 bytes), manifest SHA-256 matches, and duration >= 10s."""
    mp3_path = Path(out_path)
    if not mp3_path.is_file() or mp3_path.stat().st_size <= 0:
        return False

    entry = manifest.get("tracks", {}).get(mp3_path.name)
    if not isinstance(entry, dict) or entry.get("sha256") != current_hash:
        return False

    dur = duration_probe(mp3_path)
    if dur is None or dur < min_duration_sec:
        return False

    return True


@asynccontextmanager
async def acquire_tts_lock(lock_path: Path | None = DEFAULT_LOCK_PATH) -> AsyncIterator[None]:
    """Acquire a cross-process advisory ``fcntl.flock`` without unlinking the lock file."""
    if lock_path is None:
        yield
        return

    resolved = Path(lock_path)
    resolved.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(resolved), os.O_CREAT | os.O_RDWR, 0o666)
    try:
        await asyncio.to_thread(fcntl.flock, fd, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


async def synth_segment(
    text: str,
    voice: str,
    rate: str,
    tmp_dir: Path,
    idx: int,
) -> AudioSegment:
    """Synthesize a single TTS segment via Microsoft Edge-TTS."""
    if voice not in VERIFIED_ENGLISH_VOICES:
        raise ValueError(
            f"Unverified TTS voice '{voice}'. Must be one of VERIFIED_ENGLISH_VOICES."
        )
    out_file = tmp_dir / f"seg_{idx:04d}.mp3"
    comm = edge_tts.Communicate(text=text, voice=voice, rate=rate)
    await comm.save(str(out_file))
    if not out_file.is_file() or out_file.stat().st_size <= 0:
        raise edge_tts.exceptions.NoAudioReceived(
            f"Edge-TTS produced no audio bytes for segment {idx} ({voice})."
        )
    seg = AudioSegment.from_mp3(str(out_file))
    if len(seg) <= 0:
        raise edge_tts.exceptions.NoAudioReceived(
            f"Synthesized audio segment {idx} ({voice}) had 0ms duration."
        )
    return seg


async def synth_segment_with_retry(
    text: str,
    voice: str,
    rate: str,
    tmp_dir: Path,
    idx: int,
    *,
    synth_fn: SynthFn = synth_segment,
    retry_delays: tuple[float, ...] = DEFAULT_RETRY_DELAYS,
    segment_timeout_sec: float = DEFAULT_SEGMENT_TIMEOUT_SEC,
) -> AudioSegment:
    """Synthesize a segment with timeout, empty-audio check, and exponential backoff retry."""
    if voice not in VERIFIED_ENGLISH_VOICES:
        raise ValueError(
            f"Unverified TTS voice '{voice}'. Must be one of VERIFIED_ENGLISH_VOICES."
        )

    seg_file = tmp_dir / f"seg_{idx:04d}.mp3"
    total_attempts = len(retry_delays) + 1

    for attempt in range(total_attempts):
        seg_file.unlink(missing_ok=True)
        try:
            seg = await asyncio.wait_for(
                synth_fn(text, voice, rate, tmp_dir, idx),
                timeout=segment_timeout_sec,
            )
            if seg is None or len(seg) <= 0:
                raise edge_tts.exceptions.NoAudioReceived(
                    f"Synthesized segment {idx} was empty."
                )
            return seg
        except RETRYABLE_TTS_ERRORS as exc:
            seg_file.unlink(missing_ok=True)
            if attempt >= len(retry_delays):
                raise
            base_delay = float(retry_delays[attempt])
            jitter = random.uniform(0.0, 0.5) if base_delay > 0 else 0.0
            wait_sec = base_delay + jitter
            print(
                f"  [retry {attempt + 1}/{len(retry_delays)}] seg_{idx:04d} ({voice}): "
                f"{type(exc).__name__}: {exc} — sleeping {wait_sec:.2f}s",
                file=sys.stderr,
                flush=True,
            )
            if wait_sec > 0:
                await asyncio.sleep(wait_sec)

    raise RuntimeError(f"Unreachable retry exhaustion for seg_{idx:04d}")


async def render_listening_track(
    track: dict[str, Any],
    out_path: Path,
    *,
    skip_existing: bool = False,
    concurrency: int = DEFAULT_CONCURRENCY,
    manifest_path: Path | None = None,
    synth_fn: SynthFn = synth_segment,
    retry_delays: tuple[float, ...] = DEFAULT_RETRY_DELAYS,
    pacing_jitter: float = DEFAULT_PACING_JITTER,
    lock_path: Path | None = DEFAULT_LOCK_PATH,
    duration_probe: DurationProbeFn = probe_mp3_duration,
    segment_timeout_sec: float = DEFAULT_SEGMENT_TIMEOUT_SEC,
) -> bool:
    """Render one multi-voice MP3 listening track.

    Returns ``True`` if the track was rendered and written, or ``False`` if
    skipped due to a valid 3-way ``--skip-existing`` cache hit.
    """
    if concurrency < 1:
        raise ValueError(f"concurrency must be >= 1, got {concurrency}")

    out_path = Path(out_path)
    validate_track(track)
    settings = _resolve_track_settings(track)
    track_hash = compute_track_hash(track)
    resolved_manifest_path = (
        Path(manifest_path) if manifest_path is not None else (out_path.parent / MANIFEST_FILENAME)
    )
    manifest = _load_manifest(resolved_manifest_path)

    if skip_existing and should_skip_track(
        out_path,
        track_hash,
        manifest,
        duration_probe=duration_probe,
    ):
        print(f"  [skip] {out_path.name} (cached SHA-256 & >=10s verified)", flush=True)
        return False

    print(
        f"  [audio] Rendering {out_path.name} "
        f"({track.get('title', out_path.stem)} · {settings['track_type']}, "
        f"{settings['bitrate']}, rate={settings['speech_rate']})...",
        flush=True,
    )

    speakers = track["speakers"]
    narrator_voice = speakers["Narrator"]
    speech_rate = settings["speech_rate"]
    play_twice = settings["play_twice"]
    sem = asyncio.Semaphore(concurrency)

    async def limited_synth(text: str, voice: str, tmp_dir: Path, idx: int) -> AudioSegment:
        async with sem:
            if pacing_jitter > 0:
                await asyncio.sleep(random.uniform(0.0, pacing_jitter))
            return await synth_segment_with_retry(
                text,
                voice,
                speech_rate,
                tmp_dir,
                idx,
                synth_fn=synth_fn,
                retry_delays=retry_delays,
                segment_timeout_sec=segment_timeout_sec,
            )

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)

        tasks: list[Awaitable[AudioSegment]] = [
            limited_synth(track["intro_text"], narrator_voice, tmp_dir, 0)
        ]
        for i, line in enumerate(track["dialogue"], 1):
            tasks.append(limited_synth(line["text"], speakers[line["speaker"]], tmp_dir, i))

        repeat_idx: int | None = None
        if play_twice:
            repeat_idx = len(tasks)
            tasks.append(
                limited_synth(settings["repeat_prompt"], narrator_voice, tmp_dir, repeat_idx)
            )

        end_idx = len(tasks)
        tasks.append(limited_synth(settings["end_prompt"], narrator_voice, tmp_dir, end_idx))

        # Hold the global TTS lock ONLY during network synthesis, never during ffmpeg export
        async with acquire_tts_lock(lock_path):
            segments = list(await asyncio.gather(*tasks))

    chime = make_chime()
    intro_seg = segments[0]
    default_pause = settings["default_turn_pause_ms"]

    pass1_dialogue = AudioSegment.silent(duration=0)
    for i, line in enumerate(track["dialogue"], 1):
        pause = (
            int(line["pause_after_ms"])
            if line.get("pause_after_ms") is not None
            else default_pause
        )
        pass1_dialogue += segments[i] + AudioSegment.silent(duration=pause)

    combined = (
        AudioSegment.silent(duration=400)
        + intro_seg
        + AudioSegment.silent(duration=settings["intro_pause_ms"])
        + chime
        + AudioSegment.silent(duration=600)
        + pass1_dialogue
    )

    if play_twice and repeat_idx is not None:
        has_custom_repeat_pause = any(
            line.get("repeat_pause_after_ms") is not None for line in track["dialogue"]
        )
        if has_custom_repeat_pause:
            pass2_dialogue = AudioSegment.silent(duration=0)
            for i, line in enumerate(track["dialogue"], 1):
                if line.get("repeat_pause_after_ms") is not None:
                    pause2 = int(line["repeat_pause_after_ms"])
                elif line.get("pause_after_ms") is not None:
                    pause2 = int(line["pause_after_ms"])
                else:
                    pause2 = default_pause
                pass2_dialogue += segments[i] + AudioSegment.silent(duration=pause2)
        else:
            pass2_dialogue = pass1_dialogue

        combined += (
            AudioSegment.silent(duration=1800)
            + segments[repeat_idx]
            + AudioSegment.silent(duration=1200)
            + chime
            + AudioSegment.silent(duration=600)
            + pass2_dialogue
        )

    combined += AudioSegment.silent(duration=1200) + segments[end_idx] + AudioSegment.silent(duration=600)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    export_kwargs: dict[str, Any] = {
        "format": "mp3",
        "bitrate": settings["bitrate"],
    }
    if settings["ffmpeg_parameters"]:
        export_kwargs["parameters"] = settings["ffmpeg_parameters"]

    tmp_mp3 = out_path.with_name(f".{out_path.name}.tmp")
    try:
        exported_fh = combined.export(str(tmp_mp3), **export_kwargs)
        if exported_fh is not None:
            exported_fh.close()
        tmp_mp3.replace(out_path)
    except Exception:
        tmp_mp3.unlink(missing_ok=True)
        raise

    dur_sec = round(len(combined) / 1000.0, 2)
    latest_manifest = _load_manifest(resolved_manifest_path)
    latest_manifest.setdefault("tracks", {})[out_path.name] = {
        "track_id": track.get("id", out_path.stem),
        "sha256": track_hash,
        "track_type": settings["track_type"],
        "bitrate": settings["bitrate"],
        "duration_sec": dur_sec,
        "built_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    _save_manifest_atomic(resolved_manifest_path, latest_manifest)

    print(f"  [done] {_display_path(out_path)} ({dur_sec:.1f}s)", flush=True)
    return True


def discover_audio_jobs(
    *,
    level: str | None = None,
    track_id: str | None = None,
    content_dir: Path | None = None,
    audio_out: Path | None = None,
) -> list[tuple[str, dict[str, Any], Path]]:
    """Discover listening track build jobs across placement and level packages."""
    cdir = Path(content_dir) if content_dir is not None else CONTENT
    aout = Path(audio_out) if audio_out is not None else AUDIO_OUT
    jobs: list[tuple[str, dict[str, Any], Path]] = []

    if level is None or level == "niveaumeting":
        placement_path = cdir / "niveaumeting" / "niveaumeting_config.json"
        if placement_path.exists():
            placement = json.loads(placement_path.read_text(encoding="utf-8"))
            for track in placement.get("tracks", []):
                for lt in track.get("listening", {}).get("tracks", []):
                    jobs.append(("niveaumeting", lt, aout / "niveaumeting" / lt["audio_filename"]))
        elif level == "niveaumeting":
            raise FileNotFoundError(f"Placement config not found at '{placement_path}'.")

    if level is None:
        for lvl in discover_levels(content_dir=cdir):
            data = load_level(lvl, content_dir=cdir)
            for lt in data.get("listening_tracks", []):
                jobs.append((lvl, lt, aout / lvl / lt["audio_filename"]))
    elif level in ("a2", "b1", "b2", "c1"):
        if level not in discover_levels(content_dir=cdir):
            raise FileNotFoundError(f"Level '{level}' content not found in '{cdir / level}'.")
        data = load_level(level, content_dir=cdir)
        for lt in data.get("listening_tracks", []):
            jobs.append((level, lt, aout / level / lt["audio_filename"]))

    if track_id is not None:
        jobs = [job for job in jobs if job[1].get("id") == track_id]
        if not jobs:
            scope = f"level '{level}'" if level else "all levels"
            raise LookupError(f"No listening track with id '{track_id}' found in {scope}.")

    return jobs


async def run(
    *,
    level: str | None = None,
    track_id: str | None = None,
    skip_existing: bool = False,
    concurrency: int = DEFAULT_CONCURRENCY,
    content_dir: Path | None = None,
    audio_out: Path | None = None,
    synth_fn: SynthFn = synth_segment,
    retry_delays: tuple[float, ...] = DEFAULT_RETRY_DELAYS,
    pacing_jitter: float = DEFAULT_PACING_JITTER,
    lock_path: Path | None = DEFAULT_LOCK_PATH,
    duration_probe: DurationProbeFn = probe_mp3_duration,
    segment_timeout_sec: float = DEFAULT_SEGMENT_TIMEOUT_SEC,
) -> dict[str, int]:
    """Discover and render all matching listening tracks."""
    aout = Path(audio_out) if audio_out is not None else AUDIO_OUT
    aout.mkdir(parents=True, exist_ok=True)

    jobs = discover_audio_jobs(
        level=level,
        track_id=track_id,
        content_dir=content_dir,
        audio_out=aout,
    )

    print(f"Building {len(jobs)} audio track(s) (concurrency={concurrency})...", flush=True)
    rendered = 0
    skipped = 0
    for _lvl, lt, out_path in jobs:
        did_render = await render_listening_track(
            lt,
            out_path,
            skip_existing=skip_existing,
            concurrency=concurrency,
            synth_fn=synth_fn,
            retry_delays=retry_delays,
            pacing_jitter=pacing_jitter,
            lock_path=lock_path,
            duration_probe=duration_probe,
            segment_timeout_sec=segment_timeout_sec,
        )
        if did_render:
            rendered += 1
        else:
            skipped += 1

    print(f"Audio build complete: {rendered} rendered, {skipped} skipped.", flush=True)
    return {"rendered": rendered, "skipped": skipped}


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Build multi-voice MP3 listening tracks for Niveaumeting and A2–C1 levels."
    )
    parser.add_argument(
        "--level",
        choices=["niveaumeting", "a2", "b1", "b2", "c1"],
        default=None,
        help="Build audio only for the specified level (default: all discovered levels).",
    )
    parser.add_argument(
        "--track",
        type=str,
        default=None,
        help="Build only the track with this exact id (exits 1 if 0 matches).",
    )
    parser.add_argument(
        "--skip-existing",
        action="store_true",
        help="Skip tracks when MP3 exists, ffprobe duration >= 10s, and manifest SHA-256 matches.",
    )
    parser.add_argument(
        "--concurrency",
        type=int,
        default=DEFAULT_CONCURRENCY,
        help=f"Maximum concurrent Edge-TTS requests per track (default: {DEFAULT_CONCURRENCY}).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    if args.concurrency < 1:
        parser.error("--concurrency must be >= 1")

    try:
        asyncio.run(
            run(
                level=args.level,
                track_id=args.track,
                skip_existing=args.skip_existing,
                concurrency=args.concurrency,
            )
        )
    except (LookupError, FileNotFoundError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

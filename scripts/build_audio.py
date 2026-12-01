#!/usr/bin/env python3
"""Generate realistic multi-voice exam-ready MP3 listening tracks from JSON scripts."""

import argparse
import asyncio
import json
import tempfile
from pathlib import Path

import edge_tts
from pydub import AudioSegment
from pydub.generators import Sine

ROOT = Path(__file__).resolve().parent.parent
CONTENT = ROOT / "content"
AUDIO_OUT = ROOT / "dist" / "audio"


def make_chime(duration_ms: int = 380) -> AudioSegment:
    """Synthesize a clean, copyright-free two-tone exam cue chime."""
    t1 = Sine(660).to_audio_segment(duration=duration_ms // 2).apply_gain(-14).fade_in(15).fade_out(40)
    t2 = Sine(880).to_audio_segment(duration=duration_ms // 2).apply_gain(-14).fade_in(15).fade_out(60)
    return t1 + t2


async def synth_segment(text: str, voice: str, tmp_dir: Path, idx: int) -> AudioSegment:
    out_file = tmp_dir / f"seg_{idx:04d}.mp3"
    comm = edge_tts.Communicate(text=text, voice=voice, rate="-2%")
    await comm.save(str(out_file))
    return AudioSegment.from_mp3(str(out_file))


async def render_listening_track(track: dict, out_path: Path, skip_existing: bool = False) -> None:
    if skip_existing and out_path.exists():
        print(f"  [skip] {out_path.name} already exists", flush=True)
        return

    print(f"  [audio] Rendering {out_path.name} ({track['title']})...", flush=True)
    speakers = track["speakers"]
    narrator_voice = speakers.get("Narrator", "en-GB-LibbyNeural")
    chime = make_chime()
    sem = asyncio.Semaphore(4)

    async def limited_synth(text: str, voice: str, tmp_dir: Path, idx: int) -> AudioSegment:
        async with sem:
            return await synth_segment(text, voice, tmp_dir, idx)

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)

        tasks = [limited_synth(track["intro_text"], narrator_voice, tmp_dir, 0)]
        for i, line in enumerate(track["dialogue"], 1):
            tasks.append(limited_synth(line["text"], speakers[line["speaker"]], tmp_dir, i))
        repeat_idx = len(tasks)
        if track.get("play_twice", True):
            tasks.append(
                limited_synth("You will now hear the recording a second time.", narrator_voice, tmp_dir, repeat_idx)
            )
        end_idx = len(tasks)
        tasks.append(
            limited_synth("That is the end of this recording. Please check your answers.", narrator_voice, tmp_dir, end_idx)
        )

        segments = await asyncio.gather(*tasks)
        intro_seg = segments[0]
        dialogue_audio = AudioSegment.silent(duration=0)
        for i, line in enumerate(track["dialogue"], 1):
            pause = int(line.get("pause_after_ms", 400))
            dialogue_audio += segments[i] + AudioSegment.silent(duration=pause)

        combined = (
            AudioSegment.silent(duration=400)
            + intro_seg
            + AudioSegment.silent(duration=3500)
            + chime
            + AudioSegment.silent(duration=600)
            + dialogue_audio
        )

        if track.get("play_twice", True):
            combined += (
                AudioSegment.silent(duration=1800)
                + segments[repeat_idx]
                + AudioSegment.silent(duration=1200)
                + chime
                + AudioSegment.silent(duration=600)
                + dialogue_audio
            )

        combined += AudioSegment.silent(duration=1200) + segments[end_idx] + AudioSegment.silent(duration=600)

        out_path.parent.mkdir(parents=True, exist_ok=True)
        combined.export(str(out_path), format="mp3", bitrate="128k")
        dur_sec = len(combined) / 1000.0
        print(f"  [done] {out_path.relative_to(ROOT)} ({dur_sec:.1f}s)", flush=True)


async def run(skip_existing: bool = False) -> None:
    AUDIO_OUT.mkdir(parents=True, exist_ok=True)
    jobs: list[tuple[dict, Path]] = []

    # 1. Placement test listening tracks
    placement_path = CONTENT / "niveaumeting" / "niveaumeting_config.json"
    if placement_path.exists():
        placement = json.loads(placement_path.read_text(encoding="utf-8"))
        for track in placement.get("tracks", []):
            for lt in track["listening"]["tracks"]:
                jobs.append((lt, AUDIO_OUT / "niveaumeting" / lt["audio_filename"]))

    # 2. Level packages listening tracks (for Mijlpaal 2-6)
    for lvl in ("a2", "b1", "b2", "c1"):
        lvl_file = CONTENT / lvl / "level_data.json"
        if lvl_file.exists():
            data = json.loads(lvl_file.read_text(encoding="utf-8"))
            for lt in data.get("listening_tracks", []):
                jobs.append((lt, AUDIO_OUT / lvl / lt["audio_filename"]))

    print(f"Building {len(jobs)} audio track(s)...")
    for lt, out_path in jobs:
        await render_listening_track(lt, out_path, skip_existing=skip_existing)


def main() -> int:
    parser = argparse.ArgumentParser(description="Build MP3 listening tracks.")
    parser.add_argument("--skip-existing", action="store_true", help="Skip MP3 files that already exist")
    args = parser.parse_args()
    asyncio.run(run(skip_existing=args.skip_existing))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

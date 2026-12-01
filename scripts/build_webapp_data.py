#!/usr/bin/env python3
"""Build student-safe JSON data projections for the Niveaugroepen Tool webapp.

Reads ``content/curriculum_meta.json``, ``content/niveaumeting/niveaumeting_config.json``,
and every discovered level package via ``scripts/level_loader.py``, strips all
confidential exam keys, teacher guides, summative tests, and exam audio tracks,
runs a recursive confidentiality self-audit, and writes deterministic UTF-8 JSON
files into ``app/src/data/generated/``.
"""

from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path
from typing import Any

try:
    from level_loader import LEVEL_ORDER, discover_levels, load_level
except ImportError:
    from scripts.level_loader import LEVEL_ORDER, discover_levels, load_level

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONTENT_DIR = ROOT / "content"
DEFAULT_OUT_DIR = ROOT / "app" / "src" / "data" / "generated"

FORBIDDEN_CONFIDENTIAL_KEYS: frozenset[str] = frozenset(
    {
        "vocabulary_tests",
        "grammar_tests",
        "erk_subtests",
        "final_test",
        "teacher_guide_md",
        "teacher_instructions_md",
        "assessor_notes",
        "part2_questions",
        "universal_questions",
    }
)

PLACEMENT_FORBIDDEN_KEYS: frozenset[str] = FORBIDDEN_CONFIDENTIAL_KEYS | frozenset(
    {
        "passages",
        "prompt_title",
        "scenario",
        "requirements",
        "part1_pitch",
    }
)

CONFIDENTIAL_AUDIO_PURPOSES: frozenset[str] = frozenset({"subtest_erk", "final_exam"})


def _load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"Required content file not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, payload: Any) -> None:
    path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def _display_path(path: Path) -> str:
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def _recursive_key_audit(
    obj: Any,
    forbidden_keys: frozenset[str],
    path: str,
) -> None:
    """Recursively walk ``obj`` and raise ``ValueError`` if any forbidden key appears."""
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key in forbidden_keys:
                raise ValueError(
                    f"Confidential key '{key}' detected during self-audit at '{path}.{key}'."
                )
            _recursive_key_audit(value, forbidden_keys, f"{path}.{key}")
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            _recursive_key_audit(item, forbidden_keys, f"{path}[{idx}]")


def _audit_placement_meta(placement_meta: dict[str, Any]) -> None:
    """Verify that ``placement_meta`` strips all exam passages, tracks, prompts, and keys."""
    _recursive_key_audit(placement_meta, PLACEMENT_FORBIDDEN_KEYS, "placement_meta")
    for idx, track in enumerate(placement_meta.get("tracks", [])):
        t_path = f"placement_meta.tracks[{idx}]"
        reading = track.get("reading", {})
        listening = track.get("listening", {})
        if "passages" in reading or "questions" in reading:
            raise ValueError(
                f"Confidential reading passages/questions leaked into '{t_path}.reading'."
            )
        if "tracks" in listening or "questions" in listening or "dialogue" in listening:
            raise ValueError(
                f"Confidential listening tracks/questions leaked into '{t_path}.listening'."
            )


def _recursive_audio_ref_audit(
    obj: Any,
    allowed_track_ids: set[str],
    level_id: str,
    path: str,
) -> None:
    """Recursively verify every non-null ``audio_track_id`` (and ``audio_track_ids``)
    anywhere in ``obj`` references an allowed self-study track ID.
    """
    if isinstance(obj, dict):
        for key, value in obj.items():
            cur_path = f"{path}.{key}"
            if key == "audio_track_id" and value is not None:
                if not isinstance(value, str) or value not in allowed_track_ids:
                    raise ValueError(
                        f"Confidential or unknown audio_track_id {value!r} detected "
                        f"during self-audit at '{cur_path}' in self_study_{level_id}."
                    )
            elif key == "audio_track_ids" and value is not None:
                if not isinstance(value, list):
                    raise ValueError(
                        f"Invalid audio_track_ids {value!r} detected during self-audit "
                        f"at '{cur_path}' in self_study_{level_id}."
                    )
                for idx, tid in enumerate(value):
                    if not isinstance(tid, str) or tid not in allowed_track_ids:
                        raise ValueError(
                            f"Confidential or unknown audio_track_id {tid!r} detected "
                            f"during self-audit at '{cur_path}[{idx}]' in self_study_{level_id}."
                        )
            _recursive_audio_ref_audit(value, allowed_track_ids, level_id, cur_path)
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            _recursive_audio_ref_audit(item, allowed_track_ids, level_id, f"{path}[{idx}]")


def _audit_self_study_payload(level_id: str, payload: dict[str, Any]) -> None:
    """Verify strict confidentiality and audio referential integrity for ``self_study_{lvl}``."""
    _recursive_key_audit(payload, FORBIDDEN_CONFIDENTIAL_KEYS, f"self_study_{level_id}")

    for cm in payload.get("collocation_modules", []):
        if "test" in cm:
            raise ValueError(
                f"Confidential 'test' key leaked into collocation module "
                f"'{cm.get('id')}' in self_study_{level_id}."
            )

    allowed_track_ids: set[str] = set()
    for lt in payload.get("listening_tracks", []):
        if lt.get("student_self_study") is not True:
            raise ValueError(
                f"Listening track '{lt.get('id')}' with student_self_study="
                f"{lt.get('student_self_study')!r} leaked into self_study_{level_id}."
            )
        if lt.get("purpose") in CONFIDENTIAL_AUDIO_PURPOSES:
            raise ValueError(
                f"Confidential listening track '{lt.get('id')}' with purpose="
                f"{lt.get('purpose')!r} leaked into self_study_{level_id}."
            )
        tid = lt.get("id")
        if not isinstance(tid, str) or not tid:
            raise ValueError(
                f"Listening track missing valid string 'id' in self_study_{level_id}."
            )
        allowed_track_ids.add(tid)

    for eu in payload.get("erk_units", []):
        ref_tid = eu.get("listening", {}).get("audio_track_id")
        if ref_tid not in allowed_track_ids:
            raise ValueError(
                f"ERK unit '{eu.get('id')}' in level '{level_id}' references "
                f"audio_track_id '{ref_tid}', which is missing from or forbidden "
                f"in student self-study listening_tracks."
            )

    _recursive_audio_ref_audit(
        payload,
        allowed_track_ids,
        level_id,
        f"self_study_{level_id}",
    )


def build_placement_meta(placement_raw: dict[str, Any]) -> dict[str, Any]:
    """Project ``niveaumeting_config.json`` into student-safe placement metadata."""
    tracks_projected: list[dict[str, Any]] = []
    for track in placement_raw["tracks"]:
        reading_questions = [
            q for passage in track["reading"]["passages"] for q in passage["questions"]
        ]
        listening_tracks = track["listening"]["tracks"]
        listening_questions = [
            q for lt in listening_tracks for q in lt["questions"]
        ]

        tracks_projected.append(
            {
                "id": track["id"],
                "name": track["name"],
                "cefr_level": track["cefr_level"],
                "target_group": track["target_group"],
                "outcomes": copy.deepcopy(track["outcomes"]),
                "reading": {
                    "duration_minutes": track["reading"]["duration_minutes"],
                    "total_points": sum(int(q.get("points", 1)) for q in reading_questions),
                    "question_count": len(reading_questions),
                },
                "listening": {
                    "duration_minutes": track["listening"]["duration_minutes"],
                    "total_points": sum(int(q.get("points", 1)) for q in listening_questions),
                    "question_count": len(listening_questions),
                    "track_count": len(listening_tracks),
                },
                "writing": {
                    "duration_minutes": track["writing"]["duration_minutes"],
                    "word_range": track["writing"]["word_range"],
                    "ai_policy": track["writing"]["ai_policy"],
                    "rubric": copy.deepcopy(track["writing"]["rubric"]),
                },
                "speaking": {
                    "duration_minutes": track["speaking"]["duration_minutes"],
                    "format": track["speaking"]["format"],
                    "preparation_minutes": track["speaking"]["preparation_minutes"],
                    "rubric": copy.deepcopy(track["speaking"]["rubric"]),
                },
            }
        )

    return {
        "version": placement_raw["version"],
        "title": placement_raw["title"],
        "duration_weeks": placement_raw["duration_weeks"],
        "scoring_rules": copy.deepcopy(placement_raw["scoring_rules"]),
        "tracks": tracks_projected,
    }


def build_self_study_level(level_id: str, level: dict[str, Any]) -> dict[str, Any]:
    """Project a merged level v2 dict into student-safe self-study JSON."""
    collocation_modules = [
        {
            "id": cm["id"],
            "portfolio_item_id": cm["portfolio_item_id"],
            "track": cm["track"],
            "title": cm["title"],
            "lessons": copy.deepcopy(cm["lessons"]),
        }
        for cm in level.get("collocation_modules", [])
    ]

    self_study_tracks: list[dict[str, Any]] = []
    for lt in level.get("listening_tracks", []):
        if (
            lt.get("student_self_study") is True
            and lt.get("purpose") not in CONFIDENTIAL_AUDIO_PURPOSES
        ):
            projected_track = copy.deepcopy(lt)
            projected_track["audio_url"] = f"/audio/{level_id}/{lt['audio_filename']}"
            self_study_tracks.append(projected_track)

    payload: dict[str, Any] = {
        "level_id": level["level_id"],
        "cefr_code": level["cefr_code"],
        "name": level["name"],
        "title": level["title"],
        "progression_label": level["progression_label"],
        "instruction_language_mode": level["instruction_language_mode"],
        "instruction_language_note": level["instruction_language_note"],
        "vocabulary_units": copy.deepcopy(level["vocabulary_units"]),
        "collocation_modules": collocation_modules,
        "grammar_units": copy.deepcopy(level["grammar_units"]),
    }

    if "grammar_enrichment_units" in level:
        payload["grammar_enrichment_units"] = copy.deepcopy(
            level["grammar_enrichment_units"]
        )

    payload["erk_units"] = copy.deepcopy(level["erk_units"])
    payload["listening_tracks"] = self_study_tracks
    payload["reading_list"] = copy.deepcopy(level["reading_list"])
    return payload


def build_webapp_data(
    content_dir: Path | None = None,
    out_dir: Path | None = None,
) -> dict[str, Any]:
    """Generate all student-safe webapp JSON artifacts and return a build summary."""
    cdir = Path(content_dir) if content_dir is not None else DEFAULT_CONTENT_DIR
    odir = Path(out_dir) if out_dir is not None else DEFAULT_OUT_DIR

    levels_available = discover_levels(cdir)

    # 1. curriculum_meta.json (+ levels_available)
    curriculum_meta = _load_json(cdir / "curriculum_meta.json")
    curriculum_meta_out = copy.deepcopy(curriculum_meta)
    curriculum_meta_out["levels_available"] = list(levels_available)

    # 2. placement_meta.json (student-safe projection)
    placement_raw = _load_json(cdir / "niveaumeting" / "niveaumeting_config.json")
    placement_meta_out = build_placement_meta(placement_raw)

    # 3. rubrics_index.json (placement + discovered levels)
    by_id: dict[str, dict[str, Any]] = {}
    by_linked_item_id: dict[str, dict[str, Any]] = {}

    for track in placement_raw["tracks"]:
        tid = track["id"]
        cefr = track["cefr_level"]
        for skill_key, label_nl in (("writing", "Schrijven"), ("speaking", "Spreken")):
            rid = f"placement_{tid}_{skill_key}"
            rubric_src = track[skill_key]["rubric"]
            entry = {
                "id": rid,
                "title": f"Rubric Niveaumeting {cefr} — {label_nl}",
                "linked_item_id": rid,
                "level_id": "niveaumeting",
                "total_points": rubric_src["total_points"],
                "criteria": copy.deepcopy(rubric_src["criteria"]),
            }
            by_id[rid] = entry
            by_linked_item_id[rid] = entry

    # 4. Per-level self-study projections + level rubrics
    self_study_payloads: dict[str, dict[str, Any]] = {}
    allowed_audio: dict[str, list[str]] = {}

    for lvl in levels_available:
        level_data = load_level(lvl, content_dir=cdir)
        for rubric in level_data.get("rubrics", []):
            rid = rubric["id"]
            linked_id = rubric["linked_item_id"]
            if rid in by_id:
                raise ValueError(
                    f"Duplicate rubric id '{rid}' encountered while indexing level '{lvl}'."
                )
            if linked_id in by_linked_item_id:
                raise ValueError(
                    f"Duplicate rubric linked_item_id '{linked_id}' encountered while indexing level '{lvl}'."
                )
            entry = copy.deepcopy(rubric)
            entry["level_id"] = lvl
            by_id[rid] = entry
            by_linked_item_id[linked_id] = entry

        ss_payload = build_self_study_level(lvl, level_data)
        self_study_payloads[lvl] = ss_payload
        allowed_audio[lvl] = [
            lt["audio_filename"] for lt in ss_payload["listening_tracks"]
        ]

    rubrics_index_out = {
        "by_id": by_id,
        "by_linked_item_id": by_linked_item_id,
        "levels_included": list(levels_available),
    }

    self_study_manifest_out = {
        "levels_available": list(levels_available),
        "allowed_audio": allowed_audio,
    }

    # 5. Mandatory recursive self-audit BEFORE writing any files to disk
    _audit_placement_meta(placement_meta_out)
    for lvl, ss_payload in self_study_payloads.items():
        _audit_self_study_payload(lvl, ss_payload)

    # 6. Write outputs atomically & clean stale self_study_{lvl}.json files
    odir.mkdir(parents=True, exist_ok=True)
    for stale in sorted(odir.glob("self_study_*.json")):
        if stale.name == "self_study_manifest.json":
            continue
        lvl_suffix = stale.stem.removeprefix("self_study_")
        if lvl_suffix not in levels_available:
            stale.unlink()

    files_written: list[str] = []

    def emit(fname: str, data: Any) -> None:
        target = odir / fname
        _write_json(target, data)
        files_written.append(fname)

    emit("curriculum_meta.json", curriculum_meta_out)
    emit("placement_meta.json", placement_meta_out)
    emit("rubrics_index.json", rubrics_index_out)
    for lvl in levels_available:
        emit(f"self_study_{lvl}.json", self_study_payloads[lvl])
    emit("self_study_manifest.json", self_study_manifest_out)

    print(
        f"Webapp data bridge complete: {len(files_written)} files written to "
        f"{_display_path(odir)} (levels: {levels_available or 'none'})."
    )
    return {
        "levels_available": levels_available,
        "out_dir": str(odir),
        "files_written": files_written,
        "allowed_audio": allowed_audio,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate student-safe JSON data for the Niveaugroepen Tool webapp."
    )
    parser.add_argument(
        "--content-dir",
        type=Path,
        default=DEFAULT_CONTENT_DIR,
        help=f"Source content directory (default: {DEFAULT_CONTENT_DIR}).",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=DEFAULT_OUT_DIR,
        help=f"Output generated data directory (default: {DEFAULT_OUT_DIR}).",
    )
    args = parser.parse_args(argv)
    build_webapp_data(content_dir=args.content_dir, out_dir=args.out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

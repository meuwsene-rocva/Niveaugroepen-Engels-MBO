"""Modular level content discovery, loading, and shared voice constants.

Merges the 9 disjoint modular JSON files inside ``content/{lvl}/`` (or falls
back to a legacy monolithic ``level_data.json`` when modular files are absent)
into one canonical v2 level dictionary consumed by all build, validation,
verification, and webapp-bridge pipelines.

This module intentionally uses only the Python standard library so downstream
scripts can import ``VERIFIED_ENGLISH_VOICES`` and loader helpers without
pulling in heavy audio/document dependencies.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT: Path = Path(__file__).resolve().parent.parent
DEFAULT_CONTENT_DIR: Path = ROOT / "content"

LEVEL_ORDER: tuple[str, ...] = ("a2", "b1", "b2", "c1")

MODULAR_FILES: tuple[str, ...] = (
    "meta.json",
    "modules.json",
    "vocabulary.json",
    "grammar.json",
    "erk_units.json",
    "books.json",
    "final_test.json",
    "listening_tracks.json",
    "rubrics.json",
)

MONOLITHIC_FILENAME: str = "level_data.json"

# Single source of truth for the 30 live-verified Inner-Circle English
# Microsoft Edge-TTS voices across en-AU (2), en-CA (2), en-GB (5),
# en-IE (2), en-NZ (2), and en-US (17).
# NOTE: en-AU-WilliamMultilingualNeural is the live Edge-TTS voice ID
# (en-AU-WilliamNeural does not exist).
VERIFIED_ENGLISH_VOICES: frozenset[str] = frozenset(
    {
        # en-AU (2)
        "en-AU-NatashaNeural",
        "en-AU-WilliamMultilingualNeural",
        # en-CA (2)
        "en-CA-ClaraNeural",
        "en-CA-LiamNeural",
        # en-GB (5)
        "en-GB-LibbyNeural",
        "en-GB-MaisieNeural",
        "en-GB-RyanNeural",
        "en-GB-SoniaNeural",
        "en-GB-ThomasNeural",
        # en-IE (2)
        "en-IE-ConnorNeural",
        "en-IE-EmilyNeural",
        # en-NZ (2)
        "en-NZ-MitchellNeural",
        "en-NZ-MollyNeural",
        # en-US (17)
        "en-US-AnaNeural",
        "en-US-AndrewMultilingualNeural",
        "en-US-AndrewNeural",
        "en-US-AriaNeural",
        "en-US-AvaMultilingualNeural",
        "en-US-AvaNeural",
        "en-US-BrianMultilingualNeural",
        "en-US-BrianNeural",
        "en-US-ChristopherNeural",
        "en-US-EmmaMultilingualNeural",
        "en-US-EmmaNeural",
        "en-US-EricNeural",
        "en-US-GuyNeural",
        "en-US-JennyNeural",
        "en-US-MichelleNeural",
        "en-US-RogerNeural",
        "en-US-SteffanNeural",
    }
)

# Short alias shared by validate_content.py and build_audio.py
VERIFIED_EN_VOICES: frozenset[str] = VERIFIED_ENGLISH_VOICES


class LevelLoadError(ValueError):
    """Raised when a level package cannot be discovered, parsed, or merged cleanly."""


def _resolve_content_dir(content_dir: Path | None) -> Path:
    return Path(content_dir) if content_dir is not None else DEFAULT_CONTENT_DIR


def _validate_level_id(level_id: str) -> str:
    if not isinstance(level_id, str) or level_id not in LEVEL_ORDER:
        raise LevelLoadError(
            f"Unknown level_id '{level_id}'. Expected one of: {', '.join(LEVEL_ORDER)}."
        )
    return level_id


def _parse_json_object(path: Path, level_id: str) -> dict[str, Any]:
    """Read and parse a UTF-8 JSON file, requiring a JSON object at root."""

    def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        obj: dict[str, Any] = {}
        for key, value in pairs:
            if key in obj:
                raise LevelLoadError(
                    f"Level '{level_id}': duplicate JSON key '{key}' inside '{path.name}'."
                )
            obj[key] = value
        return obj

    try:
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle, object_pairs_hook=_reject_duplicate_keys)
    except json.JSONDecodeError as exc:
        raise LevelLoadError(
            f"Level '{level_id}': invalid JSON in '{path}' at line {exc.lineno}, "
            f"column {exc.colno}: {exc.msg}"
        ) from exc
    except (OSError, UnicodeDecodeError) as exc:
        raise LevelLoadError(
            f"Level '{level_id}': unable to read/decode '{path}': {exc}"
        ) from exc

    if not isinstance(data, dict):
        raise LevelLoadError(
            f"Level '{level_id}': '{path.name}' must contain a JSON object at root, "
            f"got {type(data).__name__}."
        )
    return data


def discover_levels(content_dir: Path | None = None) -> list[str]:
    """Return present level IDs in deterministic ``LEVEL_ORDER`` sequence.

    A level directory is discovered as soon as either ``level_data.json`` or
    any modular JSON file from ``MODULAR_FILES`` exists inside it, ensuring
    partial/incomplete modular directories are caught by validation rather than
    silently ignored.
    """
    base = _resolve_content_dir(content_dir)
    found: list[str] = []
    for level_id in LEVEL_ORDER:
        lvl_dir = base / level_id
        if not lvl_dir.is_dir():
            continue
        has_mono = (lvl_dir / MONOLITHIC_FILENAME).exists()
        has_modular = any((lvl_dir / fname).exists() for fname in MODULAR_FILES)
        if has_mono or has_modular:
            found.append(level_id)
    return found


def get_level_source_files(
    level_id: str,
    content_dir: Path | None = None,
) -> list[Path]:
    """Return the existing source JSON file path(s) for a level package.

    Validates ``level_id`` against ``LEVEL_ORDER``. Rejects split-brain
    directories containing both modular files and ``level_data.json``.
    Returns present modular files in ``MODULAR_FILES`` order when any exist,
    otherwise falls back to ``[level_data.json]``. Raises ``LevelLoadError``
    when neither format exists.
    """
    _validate_level_id(level_id)
    base = _resolve_content_dir(content_dir)
    lvl_dir = base / level_id
    if not lvl_dir.is_dir():
        raise LevelLoadError(f"Level '{level_id}' not found in '{lvl_dir}'.")

    present_modular = [
        lvl_dir / fname for fname in MODULAR_FILES if (lvl_dir / fname).exists()
    ]
    mono_path = lvl_dir / MONOLITHIC_FILENAME
    if present_modular:
        if mono_path.exists():
            raise LevelLoadError(
                f"Level '{level_id}' has both modular JSON files and "
                f"'{MONOLITHIC_FILENAME}'; remove one format to avoid split-brain."
            )
        return present_modular

    if mono_path.exists():
        return [mono_path]

    raise LevelLoadError(
        f"Level '{level_id}' has neither modular JSON files nor "
        f"'{MONOLITHIC_FILENAME}' in '{lvl_dir}'."
    )


def load_level(
    level_id: str,
    content_dir: Path | None = None,
) -> dict[str, Any]:
    """Load and merge a level package into one canonical v2 dictionary.

    - Supports the 9-file modular layout under ``content/{level_id}/``.
    - Rejects split-brain directories containing both modular files and
      ``level_data.json``.
    - Rejects partial modular directories missing any file in ``MODULAR_FILES``.
    - Rejects duplicate top-level keys across modular files with exact
      conflicting filenames, and rejects duplicate keys within any JSON object.
    - Falls back cleanly to monolithic ``level_data.json`` when no modular
      files are present.
    """
    _validate_level_id(level_id)
    base = _resolve_content_dir(content_dir)
    lvl_dir = base / level_id
    if not lvl_dir.is_dir():
        raise LevelLoadError(f"Level '{level_id}' not found in '{lvl_dir}'.")

    present_modular = [fname for fname in MODULAR_FILES if (lvl_dir / fname).exists()]
    mono_path = lvl_dir / MONOLITHIC_FILENAME

    if present_modular:
        if mono_path.exists():
            raise LevelLoadError(
                f"Level '{level_id}' has both modular JSON files and "
                f"'{MONOLITHIC_FILENAME}'; remove one format to avoid split-brain."
            )
        missing = [fname for fname in MODULAR_FILES if fname not in present_modular]
        if missing:
            raise LevelLoadError(
                f"Level '{level_id}' is missing required modular file(s): "
                f"{', '.join(missing)}"
            )

        merged: dict[str, Any] = {}
        seen_keys: dict[str, str] = {}
        for fname in MODULAR_FILES:
            chunk = _parse_json_object(lvl_dir / fname, level_id)
            for key, value in chunk.items():
                if key in seen_keys:
                    raise LevelLoadError(
                        f"Level '{level_id}': duplicate top-level key '{key}' in "
                        f"'{fname}' (already defined in '{seen_keys[key]}')."
                    )
                seen_keys[key] = fname
                merged[key] = value
        return merged

    if mono_path.exists():
        return _parse_json_object(mono_path, level_id)

    raise LevelLoadError(f"Level '{level_id}' not found in '{lvl_dir}'.")


__all__ = [
    "ROOT",
    "DEFAULT_CONTENT_DIR",
    "LEVEL_ORDER",
    "MODULAR_FILES",
    "MONOLITHIC_FILENAME",
    "VERIFIED_ENGLISH_VOICES",
    "VERIFIED_EN_VOICES",
    "LevelLoadError",
    "discover_levels",
    "get_level_source_files",
    "load_level",
]

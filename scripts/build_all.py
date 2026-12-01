#!/usr/bin/env python3
"""Run validation, build pipelines (Audio, Docs, Canvas, Webapp Data), and verification."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT: Path = Path(__file__).resolve().parent.parent
SCRIPTS: Path = ROOT / "scripts"

LEVEL_CHOICES: tuple[str, ...] = ("all", "niveaumeting", "a2", "b1", "b2", "c1")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run content validation, Audio/Docs/Canvas/Webapp builds, and output verification."
    )
    parser.add_argument(
        "--level",
        choices=LEVEL_CHOICES,
        default="all",
        help="Restrict Audio/Docs/Canvas builds to a single package or build all (default: all).",
    )
    parser.add_argument(
        "--skip-audio",
        action="store_true",
        default=False,
        help="Skip build_audio.py completely (and pass --skip-audio to verify_outputs.py).",
    )
    parser.add_argument(
        "--skip-existing-audio",
        action="store_true",
        default=False,
        help="Pass --skip-existing to build_audio.py so unchanged MP3s are reused.",
    )
    parser.add_argument(
        "--skip-webapp-data",
        action="store_true",
        default=False,
        help="Skip build_webapp_data.py.",
    )
    parser.add_argument(
        "--skip-verify",
        action="store_true",
        default=False,
        help="Skip verify_outputs.py.",
    )
    return parser.parse_args(argv)


def build_steps(args: argparse.Namespace) -> list[tuple[str, list[str]]]:
    """Compute the exact ordered pipeline steps and CLI arguments for the given options."""
    steps: list[tuple[str, list[str]]] = [
        ("validate_content.py", []),
    ]

    if not args.skip_audio:
        audio_args: list[str] = []
        if args.level != "all":
            audio_args.extend(["--level", args.level])
        if args.skip_existing_audio:
            audio_args.append("--skip-existing")
        steps.append(("build_audio.py", audio_args))

    only_args = ["--only", args.level] if args.level != "all" else []
    steps.append(("build_docs.py", list(only_args)))
    steps.append(("build_canvas.py", list(only_args)))

    if not args.skip_webapp_data:
        steps.append(("build_webapp_data.py", []))

    if not args.skip_verify:
        verify_args = ["--skip-audio"] if args.skip_audio else []
        steps.append(("verify_outputs.py", verify_args))

    return steps


def run_step(script_name: str, extra_args: list[str] | None = None) -> int:
    args_list = list(extra_args or [])
    cmd = [sys.executable, str(SCRIPTS / script_name)] + args_list
    args_banner = f" {' '.join(args_list)}" if args_list else ""
    print(f"\n=== Running {script_name}{args_banner} ===")
    res = subprocess.run(cmd, cwd=str(ROOT))
    return res.returncode


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    for script_name, extra_args in build_steps(args):
        rc = run_step(script_name, extra_args)
        if rc != 0:
            return rc
    print("\n=== ALL BUILDS SUCCEEDED ===")
    return 0


__all__ = [
    "ROOT",
    "SCRIPTS",
    "LEVEL_CHOICES",
    "parse_args",
    "build_steps",
    "run_step",
    "main",
]


if __name__ == "__main__":
    raise SystemExit(main())

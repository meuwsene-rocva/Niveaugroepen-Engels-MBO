#!/usr/bin/env python3
"""Run validation and all build pipelines (Audio, PDF/DOCX Docs, Canvas IMSCC)."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"


def run_step(script_name: str, extra_args: list[str] | None = None) -> None:
    cmd = [sys.executable, str(SCRIPTS / script_name)] + (extra_args or [])
    print(f"\n=== Running {script_name} ===")
    res = subprocess.run(cmd, cwd=str(ROOT))
    if res.returncode != 0:
        raise SystemExit(res.returncode)


def main() -> int:
    skip_audio = "--skip-existing-audio" in sys.argv
    run_step("validate_content.py")
    run_step("build_audio.py", ["--skip-existing"] if skip_audio else [])
    run_step("build_docs.py")
    run_step("build_canvas.py")
    print("\n=== ALL BUILDS SUCCEEDED ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Verify all built artifacts in dist/ (PDFs, DOCX, MP3 audio, Canvas IMSCC)."""

import json
import subprocess
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from docx import Document

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"


def verify_pdfs() -> list[str]:
    errs = []
    pdfs = sorted((DIST / "docs").rglob("*.pdf"))
    if not pdfs:
        return ["No PDF files found in dist/docs/"]
    for p in pdfs:
        res = subprocess.run(["pdfinfo", str(p)], capture_output=True, text=True)
        if res.returncode != 0:
            errs.append(f"Invalid PDF: {p.relative_to(ROOT)}")
        else:
            pages = [l for l in res.stdout.splitlines() if l.startswith("Pages:")]
            pcount = pages[0].split(":")[1].strip() if pages else "?"
            print(f"  [PDF OK] {p.relative_to(ROOT)} ({pcount} pages, {p.stat().st_size // 1024} KB)")
    return errs


def verify_docx() -> list[str]:
    errs = []
    docs = sorted((DIST / "docs").rglob("*.docx"))
    if not docs:
        return ["No DOCX files found in dist/docs/"]
    for d in docs:
        try:
            doc = Document(str(d))
            print(
                f"  [DOCX OK] {d.relative_to(ROOT)} "
                f"({len(doc.paragraphs)} paras, {len(doc.tables)} tables, {d.stat().st_size // 1024} KB)"
            )
        except Exception as exc:
            errs.append(f"Invalid DOCX {d.relative_to(ROOT)}: {exc}")
    return errs


def verify_audio() -> list[str]:
    errs = []
    mp3s = sorted((DIST / "audio").rglob("*.mp3"))
    if not mp3s:
        return ["No MP3 files found in dist/audio/"]
    for m in mp3s:
        res = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", str(m)],
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            errs.append(f"Invalid MP3: {m.relative_to(ROOT)}")
            continue
        info = json.loads(res.stdout).get("format", {})
        dur = float(info.get("duration", 0))
        if dur < 10:
            errs.append(f"Suspiciously short MP3 ({dur:.1f}s): {m.relative_to(ROOT)}")
        else:
            print(f"  [MP3 OK] {m.relative_to(ROOT)} ({dur:.1f}s, {m.stat().st_size // 1024} KB)")
    return errs


def verify_canvas() -> list[str]:
    errs = []
    pkgs = sorted((DIST / "canvas").rglob("*.imscc"))
    if not pkgs:
        return ["No .imscc packages found in dist/canvas/"]
    for pkg in pkgs:
        try:
            with zipfile.ZipFile(pkg, "r") as zf:
                names = zf.namelist()
                if "imsmanifest.xml" not in names:
                    errs.append(f"{pkg.name}: missing imsmanifest.xml")
                for n in names:
                    if n.endswith(".xml"):
                        ET.fromstring(zf.read(n))
                mp3_count = sum(1 for n in names if n.endswith(".mp3"))
                print(
                    f"  [IMSCC OK] {pkg.relative_to(ROOT)} "
                    f"({len(names)} files, {mp3_count} embedded MP3s, {pkg.stat().st_size // 1024} KB)"
                )
        except Exception as exc:
            errs.append(f"Invalid IMSCC {pkg.relative_to(ROOT)}: {exc}")
    return errs


def main() -> int:
    errors = []
    errors.extend(verify_pdfs())
    errors.extend(verify_docx())
    errors.extend(verify_audio())
    errors.extend(verify_canvas())
    if errors:
        print("\nOUTPUT VERIFICATION FAILED:", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        return 1
    print("\nALL GENERATED OUTPUTS VERIFIED SUCCESSFULLY.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

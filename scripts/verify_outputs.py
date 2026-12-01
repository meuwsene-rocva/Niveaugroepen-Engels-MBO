#!/usr/bin/env python3
"""Verify all built artifacts in dist/ (PDFs, DOCX, MP3 audio, Canvas IMSCC)."""

from __future__ import annotations

import argparse
import html
import json
import math
import re
import subprocess
import sys
import zipfile
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from docx import Document

try:
    from level_loader import LEVEL_ORDER, LevelLoadError, discover_levels, load_level
except ImportError:
    from scripts.level_loader import LEVEL_ORDER, LevelLoadError, discover_levels, load_level

ROOT: Path = Path(__file__).resolve().parent.parent
CONTENT: Path = ROOT / "content"
DIST: Path = ROOT / "dist"

LEVEL_IMSCC_NAMES: dict[str, str] = {
    "a2": "01_Niveau_A2_Starters.imscc",
    "b1": "02_Niveau_B1_Apprentice.imscc",
    "b2": "03_Niveau_B2_Mastery.imscc",
    "c1": "04_Niveau_C1_Perfectionist.imscc",
}

ALGEMEEN_DOC_STEMS: tuple[str, ...] = (
    "01_Studiehandleiding_Engels_op_Niveau",
    "02_Docentenhandleiding_Niveaugroepen",
    "03_Sjabloon_Beroepsspecifiek_Engels",
)

NIVEAUMETING_DOC_STEMS: tuple[str, ...] = (
    "Niveaumeting_B1_Regulier_Student",
    "Niveaumeting_B1_Regulier_Docent_Antwoorden",
    "Niveaumeting_B2_Hoog_Student",
    "Niveaumeting_B2_Hoog_Docent_Antwoorden",
)

LEVEL_DOC_SUFFIXES: tuple[str, ...] = (
    "01_Curriculum_Overzicht",
    "02_Studentenbundel",
    "03_Beoordelingsboekje",
    "04_Docenten_en_Toetsmap",
    "05_Afsluitende_Toets_Student",
)

RENDER_ARTIFACT_PATTERNS: tuple[str, ...] = (
    "#### ",
    '<div class="page-break">',
    "<!-- PAGEBREAK -->",
)

STUDENT_FORBIDDEN_CI: tuple[str, ...] = (
    "vertrouwelijk",
    "antwoordsleutel",
    "answer key",
    "modelantwoord",
    "model answer",
    "alleen voor docenten",
    "teacher only",
    "[docent]",
)

IMS_NS: dict[str, str] = {"imscp": "http://www.imsglobal.org/xsd/imsccv1p1/imscp_v1p1"}
CC_NS: dict[str, str] = {"cc": "http://canvas.instructure.com/xsd/cccv1p0"}
FILEBASE_RE: re.Pattern[str] = re.compile(r"\$IMS-CC-FILEBASE\$/([^\"'<>\s]+)")


def _display_rel(path: Path, base: Path) -> str:
    try:
        return str(path.relative_to(base))
    except ValueError:
        try:
            return str(path.relative_to(ROOT))
        except ValueError:
            return str(path)


def _is_student_doc(stem: str) -> bool:
    return (
        stem.endswith("_Student")
        or "_02_Studentenbundel" in stem
        or "_05_Afsluitende_Toets_Student" in stem
    )


class _MetaWorkflowParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.workflow_state: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() != "meta":
            return
        attr_map = {k.lower(): (v or "").strip() for k, v in attrs}
        if attr_map.get("name", "").lower() == "workflow_state":
            self.workflow_state = attr_map.get("content", "")


def _extract_meta_workflow_state(html_text: str) -> str | None:
    parser = _MetaWorkflowParser()
    parser.feed(html_text)
    return parser.workflow_state


def _extract_pdf_text(path: Path, base: Path) -> tuple[str, str | None]:
    res = subprocess.run(["pdftotext", str(path), "-"], capture_output=True, text=True)
    if res.returncode != 0:
        return "", f"pdftotext failed for {_display_rel(path, base)}: {res.stderr.strip()}"
    return res.stdout, None


def _collect_table_texts(tables: list[Any], parts: list[str], seen_cells: set[Any]) -> None:
    for table in tables:
        for row in table.rows:
            for cell in row.cells:
                tc = cell._tc
                if tc in seen_cells:
                    continue
                seen_cells.add(tc)
                for p in cell.paragraphs:
                    if p.text:
                        parts.append(p.text)
                if cell.tables:
                    _collect_table_texts(cell.tables, parts, seen_cells)


def _extract_docx_text(path: Path, base: Path) -> tuple[str, str | None]:
    try:
        doc = Document(str(path))
    except Exception as exc:
        return "", f"Unable to open DOCX {_display_rel(path, base)}: {exc}"

    parts: list[str] = [p.text for p in doc.paragraphs if p.text]
    seen_cells: set[Any] = set()
    _collect_table_texts(doc.tables, parts, seen_cells)

    seen_hf: set[Any] = set()
    for section in doc.sections:
        for hf in (
            section.header,
            section.first_page_header,
            section.even_page_header,
            section.footer,
            section.first_page_footer,
            section.even_page_footer,
        ):
            if hf is None:
                continue
            hf_el = hf._element
            if hf_el in seen_hf:
                continue
            seen_hf.add(hf_el)
            for p in hf.paragraphs:
                if p.text:
                    parts.append(p.text)
            if hf.tables:
                _collect_table_texts(hf.tables, parts, seen_cells)

    return "\n".join(parts), None


def verify_completeness(
    content_dir: Path | None = None,
    dist_dir: Path | None = None,
    skip_audio: bool = False,
) -> list[str]:
    """Verify every expected M1 baseline and per-level deliverable exists in dist/."""
    cdir = Path(content_dir) if content_dir is not None else CONTENT
    ddir = Path(dist_dir) if dist_dir is not None else DIST
    errs: list[str] = []

    # 1. Milestone 1 baseline
    for stem in ALGEMEEN_DOC_STEMS:
        for ext in ("pdf", "docx"):
            target = ddir / "docs" / "algemeen" / f"{stem}.{ext}"
            if not target.exists():
                errs.append(f"Missing required artifact: {_display_rel(target, ddir)}")

    for stem in NIVEAUMETING_DOC_STEMS:
        for ext in ("pdf", "docx"):
            target = ddir / "docs" / "niveaumeting" / f"{stem}.{ext}"
            if not target.exists():
                errs.append(f"Missing required artifact: {_display_rel(target, ddir)}")

    if not skip_audio:
        placement_cfg = cdir / "niveaumeting" / "niveaumeting_config.json"
        if not placement_cfg.exists():
            errs.append(
                f"Cannot verify placement audio completeness: missing {_display_rel(placement_cfg, cdir)}"
            )
        else:
            try:
                placement = json.loads(placement_cfg.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                errs.append(
                    f"Cannot verify placement audio completeness: invalid JSON/UTF-8 in "
                    f"{_display_rel(placement_cfg, cdir)}: {exc}"
                )
            else:
                if not isinstance(placement, dict):
                    errs.append(
                        f"Cannot verify placement audio completeness: expected JSON object in "
                        f"{_display_rel(placement_cfg, cdir)}, got {type(placement).__name__}"
                    )
                else:
                    raw_tracks = placement.get("tracks", [])
                    if not isinstance(raw_tracks, list):
                        errs.append(
                            f"Cannot verify placement audio completeness: 'tracks' in "
                            f"{_display_rel(placement_cfg, cdir)} must be a list"
                        )
                    else:
                        for track in raw_tracks:
                            if not isinstance(track, dict):
                                continue
                            listening = track.get("listening")
                            if not isinstance(listening, dict):
                                continue
                            ltracks = listening.get("tracks", [])
                            if not isinstance(ltracks, list):
                                continue
                            for lt in ltracks:
                                if not isinstance(lt, dict):
                                    continue
                                fname = lt.get("audio_filename", "")
                                if not isinstance(fname, str) or not fname:
                                    continue
                                target = ddir / "audio" / "niveaumeting" / fname
                                if not target.exists():
                                    errs.append(
                                        f"Missing required placement MP3: {_display_rel(target, ddir)}"
                                    )

    placement_imscc = ddir / "canvas" / "00_Niveaumeting_Engels_MBO.imscc"
    if not placement_imscc.exists():
        errs.append(f"Missing required Canvas package: {_display_rel(placement_imscc, ddir)}")

    # 2. Per discovered level
    for lvl in discover_levels(content_dir=cdir):
        try:
            data = load_level(lvl, content_dir=cdir)
        except LevelLoadError as exc:
            errs.append(f"Completeness check failed loading level '{lvl}': {exc}")
            continue
        cefr = data.get("cefr_code", lvl.upper())
        for suffix in LEVEL_DOC_SUFFIXES:
            for ext in ("pdf", "docx"):
                target = ddir / "docs" / lvl / f"{cefr}_{suffix}.{ext}"
                if not target.exists():
                    errs.append(
                        f"Missing required level '{lvl}' artifact: {_display_rel(target, ddir)}"
                    )
        if not skip_audio:
            raw_ltracks = data.get("listening_tracks", [])
            if isinstance(raw_ltracks, list):
                for lt in raw_ltracks:
                    if not isinstance(lt, dict):
                        continue
                    fname = lt.get("audio_filename", "")
                    if not isinstance(fname, str) or not fname:
                        continue
                    target = ddir / "audio" / lvl / fname
                    if not target.exists():
                        errs.append(
                            f"Missing required level '{lvl}' MP3: {_display_rel(target, ddir)}"
                        )
        imscc_name = LEVEL_IMSCC_NAMES.get(lvl)
        if imscc_name:
            target = ddir / "canvas" / imscc_name
            if not target.exists():
                errs.append(
                    f"Missing required level '{lvl}' Canvas package: {_display_rel(target, ddir)}"
                )

    return errs


def verify_pdfs(dist_dir: Path | None = None) -> list[str]:
    ddir = Path(dist_dir) if dist_dir is not None else DIST
    errs: list[str] = []
    docs_dir = ddir / "docs"
    pdfs = sorted(docs_dir.rglob("*.pdf")) if docs_dir.exists() else []
    if not pdfs:
        return [f"No PDF files found in {_display_rel(docs_dir, ddir)}/"]
    for p in pdfs:
        res = subprocess.run(["pdfinfo", str(p)], capture_output=True, text=True)
        if res.returncode != 0:
            errs.append(f"Invalid PDF: {_display_rel(p, ddir)}")
        else:
            pages = [line for line in res.stdout.splitlines() if line.startswith("Pages:")]
            pcount = pages[0].split(":")[1].strip() if pages else "?"
            print(f"  [PDF OK] {_display_rel(p, ddir)} ({pcount} pages, {p.stat().st_size // 1024} KB)")
    return errs


def verify_docx(dist_dir: Path | None = None) -> list[str]:
    ddir = Path(dist_dir) if dist_dir is not None else DIST
    errs: list[str] = []
    docs_dir = ddir / "docs"
    docs = sorted(docs_dir.rglob("*.docx")) if docs_dir.exists() else []
    if not docs:
        return [f"No DOCX files found in {_display_rel(docs_dir, ddir)}/"]
    for d in docs:
        try:
            doc = Document(str(d))
            print(
                f"  [DOCX OK] {_display_rel(d, ddir)} "
                f"({len(doc.paragraphs)} paras, {len(doc.tables)} tables, {d.stat().st_size // 1024} KB)"
            )
        except Exception as exc:
            errs.append(f"Invalid DOCX {_display_rel(d, ddir)}: {exc}")
    return errs


def verify_doc_leaks(
    content_dir: Path | None = None,
    dist_dir: Path | None = None,
) -> list[str]:
    """Audit all PDFs and DOCXs for render artifacts, student key leaks, and exam cross-leaks."""
    cdir = Path(content_dir) if content_dir is not None else CONTENT
    ddir = Path(dist_dir) if dist_dir is not None else DIST
    errs: list[str] = []
    docs_dir = ddir / "docs"
    if not docs_dir.exists():
        return [f"No docs directory found at {_display_rel(docs_dir, ddir)}"]

    extracted_cache: dict[Path, str] = {}

    doc_files = sorted(list(docs_dir.rglob("*.pdf")) + list(docs_dir.rglob("*.docx")))
    for path in doc_files:
        if path.suffix.lower() == ".pdf":
            text, err = _extract_pdf_text(path, ddir)
        else:
            text, err = _extract_docx_text(path, ddir)

        if err:
            errs.append(err)
            continue

        extracted_cache[path] = text
        rel = _display_rel(path, ddir)

        # 1. Render-artifact check across ALL PDFs & DOCXs
        for artifact in RENDER_ARTIFACT_PATTERNS:
            if artifact in text:
                errs.append(f"Render artifact '{artifact}' leaked into {rel}")

        # 2. Confidentiality check across all Student docs (whitespace-normalized for PDF wraps)
        if _is_student_doc(path.stem):
            norm_lower = re.sub(r"\s+", " ", text).lower()
            for forbidden in STUDENT_FORBIDDEN_CI:
                if forbidden in norm_lower:
                    errs.append(
                        f"Confidentiality leak in student document {rel}: found forbidden term '{forbidden}'"
                    )

    # 3. Level exam cross-leak guard (Final Exam titles must never appear in 02_Studentenbundel)
    for lvl in discover_levels(content_dir=cdir):
        try:
            data = load_level(lvl, content_dir=cdir)
        except LevelLoadError as exc:
            errs.append(f"Doc leak check failed loading level '{lvl}': {exc}")
            continue
        cefr = data.get("cefr_code", lvl.upper())
        ft = data.get("final_test", {})
        sentinels: list[str] = []
        if isinstance(ft, dict):
            ft_read = ft.get("reading")
            if isinstance(ft_read, dict):
                raw_passages = ft_read.get("passages")
                if isinstance(raw_passages, list):
                    for p in raw_passages:
                        if isinstance(p, dict):
                            raw_t = p.get("title")
                            title = raw_t.strip() if isinstance(raw_t, str) else ""
                            if title:
                                sentinels.append(title)
            ft_write = ft.get("writing")
            if isinstance(ft_write, dict):
                raw_wt = ft_write.get("prompt_title")
                w_title = raw_wt.strip() if isinstance(raw_wt, str) else ""
                if w_title:
                    sentinels.append(w_title)

        for ext in ("pdf", "docx"):
            bundel = docs_dir / lvl / f"{cefr}_02_Studentenbundel.{ext}"
            if not bundel.exists():
                continue
            text = extracted_cache.get(bundel)
            if text is None:
                if ext == "pdf":
                    text, err = _extract_pdf_text(bundel, ddir)
                else:
                    text, err = _extract_docx_text(bundel, ddir)
                if err:
                    errs.append(err)
                    continue
            norm_lower = re.sub(r"\s+", " ", text).lower()
            for sentinel in sentinels:
                norm_sentinel = re.sub(r"\s+", " ", sentinel).lower()
                if norm_sentinel and norm_sentinel in norm_lower:
                    errs.append(
                        f"Final exam cross-leak in {_display_rel(bundel, ddir)}: "
                        f"contains Final Exam title '{sentinel}'"
                    )

    return errs


def verify_audio(dist_dir: Path | None = None) -> list[str]:
    ddir = Path(dist_dir) if dist_dir is not None else DIST
    errs: list[str] = []
    audio_dir = ddir / "audio"
    mp3s = sorted(audio_dir.rglob("*.mp3")) if audio_dir.exists() else []
    if not mp3s:
        return [f"No MP3 files found in {_display_rel(audio_dir, ddir)}/"]
    for m in mp3s:
        res = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", str(m)],
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            errs.append(f"Invalid MP3: {_display_rel(m, ddir)}")
            continue
        try:
            probe_data = json.loads(res.stdout)
        except json.JSONDecodeError as exc:
            errs.append(f"Invalid ffprobe output for {_display_rel(m, ddir)}: {exc}")
            continue
        info = probe_data.get("format", {}) if isinstance(probe_data, dict) else {}
        try:
            dur = float(info.get("duration", 0)) if isinstance(info, dict) else 0.0
        except (TypeError, ValueError):
            dur = 0.0
        if not math.isfinite(dur):
            errs.append(f"Invalid non-finite MP3 duration ({dur!r}): {_display_rel(m, ddir)}")
        elif dur < 10:
            errs.append(f"Suspiciously short MP3 ({dur:.1f}s): {_display_rel(m, ddir)}")
        else:
            print(f"  [MP3 OK] {_display_rel(m, ddir)} ({dur:.1f}s, {m.stat().st_size // 1024} KB)")
    return errs


def _local_tag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child(el: ET.Element, name: str) -> ET.Element | None:
    for c in el:
        if _local_tag(c.tag) == name:
            return c
    return None


def _children(el: ET.Element, name: str) -> list[ET.Element]:
    return [c for c in el if _local_tag(c.tag) == name]


def _child_text(el: ET.Element, name: str) -> str:
    c = _child(el, name)
    return (c.text or "").strip() if c is not None else ""


def _iter_local(el: ET.Element, name: str) -> list[ET.Element]:
    return [node for node in el.iter() if _local_tag(node.tag) == name]


def verify_canvas(dist_dir: Path | None = None) -> list[str]:
    """Verify Canvas .imscc ZIP/XML validity, referential integrity, QTI answers, and unpublished rules."""
    ddir = Path(dist_dir) if dist_dir is not None else DIST
    errs: list[str] = []
    canvas_dir = ddir / "canvas"
    pkgs = sorted(canvas_dir.rglob("*.imscc")) if canvas_dir.exists() else []
    if not pkgs:
        return [f"No .imscc packages found in {_display_rel(canvas_dir, ddir)}/"]

    for pkg in pkgs:
        pkg_errs_before = len(errs)
        is_level_pkg = pkg.name.startswith(("01_", "02_", "03_", "04_"))
        try:
            with zipfile.ZipFile(pkg, "r") as zf:
                names = zf.namelist()
                zip_names = set(names)
                if "imsmanifest.xml" not in zip_names:
                    errs.append(f"{pkg.name}: missing imsmanifest.xml")

                # 1. Parse every XML entry cleanly
                parsed_xml: dict[str, ET.Element] = {}
                for n in names:
                    if n.endswith(".xml"):
                        try:
                            parsed_xml[n] = ET.fromstring(zf.read(n))
                        except ET.ParseError as exc:
                            errs.append(f"{pkg.name} ({n}): malformed XML: {exc}")

                # 2. Manifest resources, files, dependencies, and organization items
                declared_resources: dict[str, str] = {}
                resource_files: dict[str, list[str]] = {}
                resource_deps: dict[str, list[str]] = {}
                manifest = parsed_xml.get("imsmanifest.xml")
                if manifest is not None:
                    for res in _iter_local(manifest, "resource"):
                        rid = (res.attrib.get("identifier") or "").strip()
                        href = (res.attrib.get("href") or "").strip()
                        if rid:
                            declared_resources[rid] = href
                            resource_files[rid] = []
                            resource_deps[rid] = []
                        if href and href not in zip_names:
                            errs.append(
                                f"{pkg.name} (imsmanifest.xml): resource '{rid}' href '{href}' missing from ZIP"
                            )
                        for f_el in _children(res, "file"):
                            fhref = (f_el.attrib.get("href") or "").strip()
                            if rid and fhref:
                                resource_files[rid].append(fhref)
                            if not fhref or fhref not in zip_names:
                                errs.append(
                                    f"{pkg.name} (imsmanifest.xml): <file href='{fhref}'> missing from ZIP"
                                )
                        for dep_el in _children(res, "dependency"):
                            dep_ref = (dep_el.attrib.get("identifierref") or "").strip()
                            if rid and dep_ref:
                                resource_deps[rid].append(dep_ref)

                    for dep_el in _iter_local(manifest, "dependency"):
                        dep_ref = (dep_el.attrib.get("identifierref") or "").strip()
                        if dep_ref not in declared_resources:
                            errs.append(
                                f"{pkg.name} (imsmanifest.xml): dangling <dependency identifierref='{dep_ref}'>"
                            )

                    for orgs_el in _iter_local(manifest, "organizations"):
                        for item_el in _iter_local(orgs_el, "item"):
                            iref = (item_el.attrib.get("identifierref") or "").strip()
                            if iref and iref not in declared_resources:
                                errs.append(
                                    f"{pkg.name} (imsmanifest.xml): dangling organization <item identifierref='{iref}'>"
                                )

                # 3. Rubrics cross-references & <rubric_use_for_grading>
                rubric_ids: set[str] = set()
                rubrics_xml = parsed_xml.get("course_settings/rubrics.xml")
                if rubrics_xml is not None:
                    for r_el in _iter_local(rubrics_xml, "rubric"):
                        rid = (r_el.attrib.get("identifier") or "").strip()
                        if rid:
                            rubric_ids.add(rid)

                for n in sorted(zip_names):
                    if n.startswith("assignments/") and n.endswith("/assignment_settings.xml"):
                        as_xml = parsed_xml.get(n)
                        if as_xml is None:
                            continue
                        rref = _child_text(as_xml, "rubric_identifierref")
                        if rref:
                            if rref not in rubric_ids:
                                errs.append(
                                    f"{pkg.name} ({n}): dangling <rubric_identifierref> '{rref}' "
                                    f"(not found in course_settings/rubrics.xml)"
                                )
                            if is_level_pkg:
                                use_grading = _child_text(as_xml, "rubric_use_for_grading").lower()
                                if use_grading != "true":
                                    errs.append(
                                        f"{pkg.name} ({n}): <rubric_use_for_grading> must be 'true' "
                                        f"when rubric_identifierref='{rref}' is set, got '{use_grading}'"
                                    )

                # 4. Embedded asset integrity ($IMS-CC-FILEBASE$ after html.unescape)
                for n in sorted(zip_names):
                    if not (n.endswith(".xml") or n.endswith(".html")):
                        continue
                    txt = zf.read(n).decode("utf-8", errors="replace")
                    unescaped = html.unescape(txt)
                    for rel_asset in FILEBASE_RE.findall(unescaped):
                        # XML entries (e.g. QTI assessment_meta.xml <description>) store
                        # XML-escaped HTML whose src attribute is itself HTML-escaped
                        # (track&1.mp3 -> track&amp;1.mp3 -> track&amp;amp;1.mp3).
                        # Unescape the extracted asset path a second time AFTER matching
                        # so attribute quote delimiters are preserved during extraction.
                        if n.endswith(".xml"):
                            rel_asset = html.unescape(rel_asset)
                        rel_clean = rel_asset.lstrip("/")
                        target_asset = f"web_resources/{rel_clean}"
                        if target_asset not in zip_names:
                            errs.append(
                                f"{pkg.name} ({n}): broken $IMS-CC-FILEBASE$ reference -> "
                                f"missing '{target_asset}' in ZIP"
                            )

                # 5. QTI non-empty <varequal> check
                for n, root in sorted(parsed_xml.items()):
                    if _local_tag(root.tag) == "questestinterop":
                        for el in _iter_local(root, "varequal"):
                            if not (el.text or "").strip():
                                errs.append(
                                    f"{pkg.name} ({n}): empty <varequal> element in QTI quiz XML"
                                )

                # 6. Confidentiality & workflow_state enforcement via course_settings/module_meta.xml
                mod_meta = parsed_xml.get("course_settings/module_meta.xml")
                if mod_meta is None:
                    if is_level_pkg:
                        errs.append(f"{pkg.name}: missing course_settings/module_meta.xml")
                else:
                    for mod_el in _iter_local(mod_meta, "module"):
                        mod_id = (mod_el.attrib.get("identifier") or "").strip()
                        mod_title = _child_text(mod_el, "title")
                        mod_ws = _child_text(mod_el, "workflow_state")
                        is_mod7 = (
                            mod_title.startswith("7.")
                            or "Afsluitende Toets" in mod_title
                            or mod_id.endswith("_final_test")
                        )
                        if is_mod7 and is_level_pkg and mod_ws != "unpublished":
                            errs.append(
                                f"{pkg.name}: Module 7 ('{mod_title}') must have "
                                f"<workflow_state>unpublished</workflow_state>, got '{mod_ws}'"
                            )

                        items_container = _child(mod_el, "items")
                        mod_items = _children(items_container, "item") if items_container is not None else []
                        for item_el in mod_items:
                            item_title = _child_text(item_el, "title")
                            item_ws = _child_text(item_el, "workflow_state")
                            content_type = _child_text(item_el, "content_type")
                            ref = _child_text(item_el, "identifierref")

                            if ref not in declared_resources:
                                errs.append(
                                    f"{pkg.name} (module_meta.xml): item '{item_title}' references "
                                    f"undeclared identifierref '{ref}'"
                                )

                            # Locate quiz assessment_meta.xml if applicable
                            quiz_meta_path = f"{ref}/assessment_meta.xml"
                            if quiz_meta_path not in parsed_xml:
                                for dep_id in resource_deps.get(ref, []):
                                    for candidate in resource_files.get(dep_id, []):
                                        if candidate.endswith("assessment_meta.xml"):
                                            quiz_meta_path = candidate
                                            break
                            quiz_meta = parsed_xml.get(quiz_meta_path)
                            quiz_type = (
                                _child_text(quiz_meta, "quiz_type") if quiz_meta is not None else ""
                            )

                            # Level-package quizzes MUST ALWAYS have a parseable assessment_meta.xml
                            # with an explicit valid <quiz_type> ('practice_quiz' or 'assignment').
                            if is_level_pkg and content_type == "Quizzes::Quiz":
                                if quiz_meta is None:
                                    errs.append(
                                        f"{pkg.name}: quiz '{item_title}' ({ref}) "
                                        f"missing assessment_meta.xml"
                                    )
                                elif quiz_type not in {"practice_quiz", "assignment"}:
                                    errs.append(
                                        f"{pkg.name} ({quiz_meta_path}): quiz '{item_title}' ({ref}) "
                                        f"missing or invalid <quiz_type> '{quiz_type}' "
                                        f"(expected 'practice_quiz' or 'assignment')"
                                    )

                            # Locate assignment_settings.xml once if applicable; level-package
                            # Assignments MUST ALWAYS carry a parseable assignment_settings.xml
                            # (parity with Quizzes::Quiz assessment_meta.xml).
                            as_path = f"assignments/{ref}/assignment_settings.xml"
                            as_xml: ET.Element | None = None
                            if content_type == "Assignment":
                                if as_path not in parsed_xml:
                                    for candidate in resource_files.get(ref, []):
                                        if candidate.endswith("assignment_settings.xml"):
                                            as_path = candidate
                                            break
                                as_xml = parsed_xml.get(as_path)
                                if is_level_pkg and as_xml is None:
                                    errs.append(
                                        f"{pkg.name}: assignment '{item_title}' ({ref}) "
                                        f"missing assignment_settings.xml"
                                    )

                            # Fail-closed confidentiality classification: on level packages, any quiz
                            # that is unpublished OR not explicitly a 'practice_quiz' (including missing
                            # metadata or missing/mutated <quiz_type>) is treated as confidential.
                            is_confidential = (
                                "[DOCENT]" in item_title
                                or is_mod7
                                or (
                                    is_level_pkg
                                    and content_type == "Quizzes::Quiz"
                                    and (item_ws == "unpublished" or quiz_type != "practice_quiz")
                                )
                            )

                            if is_confidential:
                                if item_ws != "unpublished":
                                    errs.append(
                                        f"{pkg.name} (module_meta.xml): confidential item "
                                        f"'{item_title}' ({ref}) must have workflow_state='unpublished', "
                                        f"got '{item_ws}'"
                                    )

                                if content_type == "Assignment":
                                    if as_xml is None:
                                        if not is_level_pkg:
                                            errs.append(
                                                f"{pkg.name}: confidential assignment '{item_title}' ({ref}) "
                                                f"missing assignment_settings.xml"
                                            )
                                    else:
                                        as_ws = _child_text(as_xml, "workflow_state")
                                        if as_ws != "unpublished":
                                            errs.append(
                                                f"{pkg.name} ({as_path}): confidential assignment "
                                                f"'{item_title}' must have workflow_state='unpublished', "
                                                f"got '{as_ws}'"
                                            )

                                elif content_type == "Quizzes::Quiz" and is_level_pkg:
                                    if quiz_meta is not None:
                                        show_ans = _child_text(
                                            quiz_meta, "show_correct_answers"
                                        ).lower()
                                        if show_ans != "false":
                                            errs.append(
                                                f"{pkg.name} ({quiz_meta_path}): confidential quiz "
                                                f"'{item_title}' must have show_correct_answers='false', "
                                                f"got '{show_ans}'"
                                            )
                                        pub_el = _child(quiz_meta, "published")
                                        if pub_el is None:
                                            errs.append(
                                                f"{pkg.name} ({quiz_meta_path}): confidential quiz "
                                                f"'{item_title}' missing required <published>false</published>"
                                            )
                                        else:
                                            pub_val = (pub_el.text or "").strip().lower()
                                            if pub_val != "false":
                                                errs.append(
                                                    f"{pkg.name} ({quiz_meta_path}): confidential quiz "
                                                    f"'{item_title}' must have <published>false</published>, "
                                                    f"got '{pub_val}'"
                                                )
                                        qws_el = _child(quiz_meta, "workflow_state")
                                        if qws_el is None:
                                            errs.append(
                                                f"{pkg.name} ({quiz_meta_path}): confidential quiz "
                                                f"'{item_title}' missing required "
                                                f"<workflow_state>unpublished</workflow_state>"
                                            )
                                        else:
                                            qws_val = (qws_el.text or "").strip().lower()
                                            if qws_val != "unpublished":
                                                errs.append(
                                                    f"{pkg.name} ({quiz_meta_path}): confidential quiz "
                                                    f"'{item_title}' must have <workflow_state>unpublished</workflow_state>, "
                                                    f"got '{qws_val}'"
                                                )

                            # Unpublished level-package Assignments (e.g. Module 2 summative tasks
                            # outside Module 7) must also carry unpublished workflow_state inside
                            # assignment_settings.xml (missing file already reported above).
                            if (
                                is_level_pkg
                                and content_type == "Assignment"
                                and not is_confidential
                                and item_ws == "unpublished"
                                and as_xml is not None
                            ):
                                as_ws = _child_text(as_xml, "workflow_state")
                                if as_ws != "unpublished":
                                    errs.append(
                                        f"{pkg.name} ({as_path}): unpublished assignment "
                                        f"'{item_title}' must have workflow_state='unpublished', "
                                        f"got '{as_ws}'"
                                    )

                            # WikiPage HTML <meta name="workflow_state"> check for any confidential or unpublished item
                            if content_type == "WikiPage" and (
                                is_confidential or item_ws == "unpublished"
                            ):
                                wiki_href = declared_resources.get(ref, "")
                                if not wiki_href:
                                    for candidate in resource_files.get(ref, []):
                                        if candidate.endswith(".html"):
                                            wiki_href = candidate
                                            break
                                if wiki_href and wiki_href in zip_names:
                                    wiki_html = zf.read(wiki_href).decode("utf-8", errors="replace")
                                    meta_ws = _extract_meta_workflow_state(wiki_html)
                                    if meta_ws is None:
                                        if is_level_pkg:
                                            errs.append(
                                                f"{pkg.name} ({wiki_href}): unpublished WikiPage "
                                                f"'{item_title}' missing <meta name=\"workflow_state\" content=\"unpublished\"/>"
                                            )
                                    elif meta_ws != "unpublished":
                                        errs.append(
                                            f"{pkg.name} ({wiki_href}): unpublished WikiPage "
                                            f"'{item_title}' has <meta name=\"workflow_state\" content=\"{meta_ws}\"/>, "
                                            f"expected 'unpublished'"
                                        )
                                elif is_level_pkg:
                                    errs.append(
                                        f"{pkg.name}: unpublished WikiPage '{item_title}' ({ref}) "
                                        f"missing HTML file in ZIP"
                                    )

                mp3_count = sum(1 for n in names if n.endswith(".mp3"))
                if len(errs) == pkg_errs_before:
                    print(
                        f"  [IMSCC OK] {_display_rel(pkg, ddir)} "
                        f"({len(names)} files, {mp3_count} embedded MP3s, {pkg.stat().st_size // 1024} KB)"
                    )
        except Exception as exc:
            errs.append(f"Invalid IMSCC {_display_rel(pkg, ddir)}: {exc}")
    return errs


def verify_all(
    content_dir: Path | None = None,
    dist_dir: Path | None = None,
    skip_audio: bool = False,
) -> list[str]:
    """Run all output completeness, integrity, anti-leak, audio, and Canvas IMSCC checks."""
    errors: list[str] = []
    errors.extend(verify_completeness(content_dir=content_dir, dist_dir=dist_dir, skip_audio=skip_audio))
    errors.extend(verify_pdfs(dist_dir=dist_dir))
    errors.extend(verify_docx(dist_dir=dist_dir))
    errors.extend(verify_doc_leaks(content_dir=content_dir, dist_dir=dist_dir))
    if not skip_audio:
        errors.extend(verify_audio(dist_dir=dist_dir))
    errors.extend(verify_canvas(dist_dir=dist_dir))
    return errors


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Verify all built artifacts in dist/ (PDFs, DOCX, MP3 audio, Canvas IMSCC)."
    )
    parser.add_argument(
        "--skip-audio",
        action="store_true",
        default=False,
        help="Skip MP3 presence and ffprobe checks (for docs-only verification).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    errors = verify_all(skip_audio=args.skip_audio)
    if errors:
        print(f"\nOUTPUT VERIFICATION FAILED ({len(errors)} error(s)):", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        return 1
    print("\nALL GENERATED OUTPUTS VERIFIED SUCCESSFULLY.")
    return 0


__all__ = [
    "ROOT",
    "CONTENT",
    "DIST",
    "LEVEL_ORDER",
    "LEVEL_IMSCC_NAMES",
    "ALGEMEEN_DOC_STEMS",
    "NIVEAUMETING_DOC_STEMS",
    "LEVEL_DOC_SUFFIXES",
    "RENDER_ARTIFACT_PATTERNS",
    "STUDENT_FORBIDDEN_CI",
    "IMS_NS",
    "CC_NS",
    "FILEBASE_RE",
    "verify_completeness",
    "verify_pdfs",
    "verify_docx",
    "verify_doc_leaks",
    "verify_audio",
    "verify_canvas",
    "verify_all",
    "parse_args",
    "main",
]


if __name__ == "__main__":
    raise SystemExit(main())

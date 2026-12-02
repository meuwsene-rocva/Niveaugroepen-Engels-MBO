"""Tier 3 — Cross-Feature Pairwise Combinations (Opaque-Box E2E Tests).

Covers all 6 pairwise integration areas defined in `TEST_INFRA.md §3.1` & `SCOPE.md`:
1. Area 1 — 5-Layer Single Source of Truth Parity
   (`content/` <-> `dist/docs/` <-> `dist/audio/` <-> `dist/canvas/` <-> `app/`):
   - M1 Niveaumeting cross-layer parity (passes immediately on M1 baseline)
   - `curriculum_meta.json` <-> webapp generated mirror & `placement_meta.json` parity
   - Levels A2–C1 5-layer parity (content, docs, audio, Canvas IMSCC, webapp data/audio)
   - Cross-layer confidentiality & anti-leakage boundary parity across all 5 layers
2. Area 2 — Placement -> Override -> Enroll -> Interactive Rubric -> Final Exam -> Progression Flow
   (Playwright Chromium)
3. Area 3 — View 2 <-> View 3 Dynamic Level Switching Across All 4 Levels (`a2`, `b1`, `b2`, `c1`)
   + Cross-View State Preservation (Playwright Chromium)
4. Area 4 — Role Switcher Pairwise Behavior (`Docent` / `Student` / `SLB`) Across Views
   (Playwright Chromium)
5. Area 5 — `localStorage` Reload Persistence + JSON Backup/Restore Round-Trip + Demo Cohort Loader
   (Playwright Chromium)
6. Area 6 — Practice MP3 Real Chromium Playback + Listening Quiz Submit + Post-Submit Transcript Reveal
   (Playwright Chromium)

Strict opaque-box invariants:
- ZERO imports from `scripts/` or `app/src/`.
- ZERO skips (`@unittest.skip*`, `skipTest`) or dummy assertions.
- Missing M2–M6 deliverables fail with clean, actionable `AssertionError` messages.
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import tempfile
from typing import Any
import unittest
import urllib.error
import urllib.request
import zipfile

from tests.e2e import helpers


# ---------------------------------------------------------------------------
# Local Opaque-Box Inspection Helpers (zero `scripts/` or `app/src/` imports)
# ---------------------------------------------------------------------------

_WHITESPACE_RE = re.compile(r"\s+")
_SHA256_RE = re.compile(r"\b[0-9a-f]{64}\b", re.IGNORECASE)


def _norm_ws(text: str) -> str:
    """Collapse arbitrary whitespace runs to a single space."""
    return _WHITESPACE_RE.sub(" ", text).strip()


def _extract_full_docx_text(path: Path) -> str:
    """Extract full paragraph, table, header, and footer text via fixed helpers.inspect_docx()."""
    return str(helpers.inspect_docx(path)["text"])


def _matches_ordered_tokens(phrase: str, haystack_norm: str, max_gap: int = 240) -> bool:
    """Verify phrase tokens appear in order within a bounded character window.

    Handles Poppler `pdftotext` multi-column table wrapping where adjacent table
    columns can interleave between wrapped lines of a single rubric criterion cell.
    """
    norm_phrase = _norm_ws(phrase)
    if not norm_phrase:
        return False
    if norm_phrase.lower() in haystack_norm.lower():
        return True
    tokens = re.findall(r"[a-zA-Z0-9à-ÿ]+", norm_phrase)
    if not tokens:
        return False
    pattern = rf".{{0,{max_gap}}}".join(re.escape(tok) for tok in tokens)
    return re.search(pattern, haystack_norm, re.IGNORECASE) is not None


def _extract_rubrics_from_webapp_index(index_payload: Any) -> tuple[dict[str, dict[str, Any]], set[str]]:
    """Extract all rubric objects and lookup keys from `rubrics_index.json`."""
    rubrics_by_id: dict[str, dict[str, Any]] = {}
    all_lookup_keys: set[str] = set()

    def _walk(node: Any) -> None:
        if isinstance(node, dict):
            if (
                isinstance(node.get("id"), str)
                and isinstance(node.get("criteria"), list)
                and "total_points" in node
            ):
                rubrics_by_id[node["id"]] = node
                all_lookup_keys.add(node["id"])
                if isinstance(node.get("linked_item_id"), str):
                    all_lookup_keys.add(node["linked_item_id"])
            for k, v in node.items():
                if isinstance(k, str):
                    all_lookup_keys.add(k)
                _walk(v)
        elif isinstance(node, list):
            for item in node:
                _walk(item)

    _walk(index_payload)
    return rubrics_by_id, all_lookup_keys


def _require_level_data(case: unittest.TestCase, level_id: str) -> dict[str, Any]:
    """Load level content or fail cleanly with an actionable Milestone build message."""
    try:
        return helpers.load_level_data(level_id)
    except (FileNotFoundError, ValueError) as exc:
        case.fail(
            f"Level '{level_id}' content is missing or incomplete ({exc}). "
            f"Author content/{level_id}/*.json (9 modular JSON files) before running Tier 3 parity tests."
        )
    raise AssertionError("unreachable")


def _require_json_file(case: unittest.TestCase, path: Path, build_hint: str) -> Any:
    """Load a JSON file or fail cleanly with an actionable AssertionError."""
    if not path.is_file():
        case.fail(f"Required JSON artifact missing: {path.relative_to(helpers.REPO_ROOT)}. {build_hint}")
    try:
        return helpers.load_json(path)
    except (FileNotFoundError, json.JSONDecodeError) as exc:
        case.fail(f"Failed to parse JSON artifact {path.relative_to(helpers.REPO_ROOT)}: {exc}")
    raise AssertionError("unreachable")


# ---------------------------------------------------------------------------
# Area 1 — 5-Layer Single Source of Truth Parity (4 tests)
# ---------------------------------------------------------------------------


class TestArea1FiveLayerSSOTParity(unittest.TestCase):
    """Cross-layer SSOT parity across content/, dist/docs/, dist/audio/, dist/canvas/, and app/."""

    def test_01_m1_niveaumeting_cross_layer_parity(self) -> None:
        """M1 Niveaumeting parity across curriculum_meta, niveaumeting_config, PDFs, DOCXs, MP3s & IMSCC.

        This test MUST PASS immediately on the Milestone 1 baseline.
        """
        meta = helpers.load_curriculum_meta()
        cfg = helpers.load_niveaumeting_config()

        # 1. curriculum_meta.json <-> niveaumeting_config.json placement rules parity
        meta_placement = meta["rules"]["placement"]
        self.assertEqual(cfg["duration_weeks"], meta_placement["duration_weeks"])
        self.assertEqual(cfg["scoring_rules"], meta_placement["thresholds"])

        meta_tracks_by_id = {t["id"]: t for t in meta_placement["tracks"]}
        cfg_tracks_by_id = {t["id"]: t for t in cfg["tracks"]}
        self.assertEqual(set(cfg_tracks_by_id.keys()), {"regulier_b1", "hoog_b2"})
        self.assertEqual(set(cfg_tracks_by_id.keys()), set(meta_tracks_by_id.keys()))
        for tid, cfg_track in cfg_tracks_by_id.items():
            self.assertEqual(cfg_track["cefr_level"], meta_tracks_by_id[tid]["test_level"])
            self.assertEqual(cfg_track["outcomes"], meta_tracks_by_id[tid]["outcomes"])

        # 2. Load Canvas IMSCC archive
        imscc_path = helpers.DIST_CANVAS_DIR / helpers.CANONICAL_IMSCC_BY_LEVEL["niveaumeting"]
        self.assertTrue(imscc_path.is_file(), f"Missing M1 Canvas cartridge: {imscc_path}")
        imscc = helpers.inspect_imscc(imscc_path)

        self.assertEqual(len(imscc["rubrics"]), 4, "Expected exactly 4 placement rubrics in M1 IMSCC.")
        self.assertEqual(len(imscc["assessments"]), 4, "Expected exactly 4 QTI quizzes in M1 IMSCC.")
        self.assertEqual(len(imscc["assignments"]), 4, "Expected exactly 4 graded assignments in M1 IMSCC.")
        self.assertEqual(len(imscc["audio_ref_paths"]), 4, "Expected exactly 4 audio refs in M1 IMSCC.")

        imscc_rubrics = {r["identifier"]: r for r in imscc["rubrics"]}
        imscc_quizzes = {a["identifier"]: a for a in imscc["assessments"]}
        imscc_assign_rubric_refs = {a["rubric_identifierref"] for a in imscc["assignments"]}

        doc_stems_by_track = {
            "regulier_b1": (
                "Niveaumeting_B1_Regulier_Student",
                "Niveaumeting_B1_Regulier_Docent_Antwoorden",
            ),
            "hoog_b2": (
                "Niveaumeting_B2_Hoog_Student",
                "Niveaumeting_B2_Hoog_Docent_Antwoorden",
            ),
        }

        with zipfile.ZipFile(imscc_path, "r") as zf:
            for tid, cfg_track in cfg_tracks_by_id.items():
                stu_stem, doc_stem = doc_stems_by_track[tid]
                stu_pdf_path = helpers.DIST_DOCS_DIR / "niveaumeting" / f"{stu_stem}.pdf"
                stu_docx_path = helpers.DIST_DOCS_DIR / "niveaumeting" / f"{stu_stem}.docx"
                doc_pdf_path = helpers.DIST_DOCS_DIR / "niveaumeting" / f"{doc_stem}.pdf"
                doc_docx_path = helpers.DIST_DOCS_DIR / "niveaumeting" / f"{doc_stem}.docx"

                for required_doc in (stu_pdf_path, stu_docx_path, doc_pdf_path, doc_docx_path):
                    self.assertTrue(required_doc.is_file(), f"Missing M1 Niveaumeting doc: {required_doc}")

                stu_pdf_info = helpers.inspect_pdf(stu_pdf_path)
                doc_pdf_info = helpers.inspect_pdf(doc_pdf_path)
                self.assertGreaterEqual(stu_pdf_info["pages"], 1)
                self.assertGreaterEqual(doc_pdf_info["pages"], 1)

                stu_pdf_norm = _norm_ws(stu_pdf_info["text"])
                stu_docx_norm = _norm_ws(_extract_full_docx_text(stu_docx_path))
                doc_pdf_norm = _norm_ws(doc_pdf_info["text"])
                doc_docx_norm = _norm_ws(_extract_full_docx_text(doc_docx_path))

                # Anti-leakage boundary across Student vs Teacher docs
                self.assertEqual(helpers.scan_student_confidentiality(stu_pdf_norm), [])
                self.assertEqual(helpers.scan_student_confidentiality(stu_docx_norm), [])
                self.assertEqual(helpers.scan_teacher_confidentiality(doc_pdf_norm), [])
                self.assertEqual(helpers.scan_teacher_confidentiality(doc_docx_norm), [])

                # Reading passages & QTI Reading quiz parity
                reading_quiz_id = f"quiz_{tid}_reading"
                self.assertIn(reading_quiz_id, imscc_quizzes)
                reading_quiz = imscc_quizzes[reading_quiz_id]
                expected_reading_qs = sum(len(p["questions"]) for p in cfg_track["reading"]["passages"])
                self.assertEqual(
                    len(reading_quiz["items"]),
                    expected_reading_qs,
                    f"Reading QTI item count mismatch for {tid}",
                )
                reading_quiz_blob = _norm_ws(
                    reading_quiz["description"]
                    + " "
                    + " ".join(it["prompt_text"] for it in reading_quiz["items"])
                )
                for passage in cfg_track["reading"]["passages"]:
                    ptitle = _norm_ws(passage["title"])
                    self.assertIn(ptitle, stu_pdf_norm, f"Passage title missing in {stu_pdf_path.name}: {ptitle}")
                    self.assertIn(ptitle, stu_docx_norm, f"Passage title missing in {stu_docx_path.name}: {ptitle}")
                    self.assertIn(ptitle, reading_quiz_blob, f"Passage title missing in {reading_quiz_id}: {ptitle}")

                # Listening tracks: Content <-> Student/Teacher Docs <-> Disk MP3 <-> Canvas ZIP MP3 & QTI
                listening_quiz_id = f"quiz_{tid}_listening"
                self.assertIn(listening_quiz_id, imscc_quizzes)
                listening_quiz = imscc_quizzes[listening_quiz_id]
                expected_listening_qs = sum(len(lt["questions"]) for lt in cfg_track["listening"]["tracks"])
                self.assertEqual(
                    len(listening_quiz["items"]),
                    expected_listening_qs,
                    f"Listening QTI item count mismatch for {tid}",
                )
                for ltrack in cfg_track["listening"]["tracks"]:
                    afname = ltrack["audio_filename"]
                    ltitle = _norm_ws(ltrack["title"])
                    self.assertIn(ltitle, stu_pdf_norm, f"Track title missing in {stu_pdf_path.name}: {ltitle}")
                    self.assertIn(ltitle, stu_docx_norm, f"Track title missing in {stu_docx_path.name}: {ltitle}")
                    self.assertIn(afname, doc_pdf_norm, f"Audio filename missing in {doc_pdf_path.name}: {afname}")
                    self.assertIn(afname, doc_docx_norm, f"Audio filename missing in {doc_docx_path.name}: {afname}")

                    disk_mp3 = helpers.DIST_AUDIO_DIR / "niveaumeting" / afname
                    self.assertTrue(disk_mp3.is_file(), f"Missing M1 MP3 on disk: {disk_mp3}")
                    mp3_info = helpers.inspect_mp3(disk_mp3)
                    self.assertEqual(mp3_info["codec_name"], "mp3")
                    self.assertGreaterEqual(mp3_info["duration"], 10.0)
                    self.assertGreaterEqual(mp3_info["bit_rate"], 96_000)

                    zip_audio_entry = f"web_resources/audio/{afname}"
                    self.assertIn(zip_audio_entry, imscc["file_set"], f"Missing MP3 in M1 IMSCC: {zip_audio_entry}")
                    self.assertIn(
                        f"audio/{afname}",
                        imscc["audio_ref_paths"],
                        f"Missing $IMS-CC-FILEBASE$ reference for {afname}",
                    )
                    self.assertEqual(
                        zf.getinfo(zip_audio_entry).file_size,
                        mp3_info["size_bytes"],
                        f"Embedded IMSCC MP3 byte size differs from disk MP3 for {afname}",
                    )

                # Writing & Speaking 100p Rubrics: Content <-> Teacher PDF/DOCX <-> Canvas rubrics.xml & assignments
                for skill in ("writing", "speaking"):
                    cfg_rubric = cfg_track[skill]["rubric"]
                    imscc_rub_id = f"rubric_{tid}_{skill}"
                    self.assertIn(imscc_rub_id, imscc_rubrics, f"Missing rubric {imscc_rub_id} in M1 IMSCC")
                    self.assertIn(imscc_rub_id, imscc_assign_rubric_refs, f"Unlinked rubric {imscc_rub_id}")

                    canvas_rub = imscc_rubrics[imscc_rub_id]
                    self.assertEqual(canvas_rub["points_possible"], 100.0)
                    self.assertEqual(
                        [(_norm_ws(c["description"]), float(c["points"])) for c in canvas_rub["criteria"]],
                        [(_norm_ws(c["name"]), float(c["max_points"])) for c in cfg_rubric["criteria"]],
                        f"Rubric criteria mismatch between config and IMSCC for {imscc_rub_id}",
                    )
                    for crit in cfg_rubric["criteria"]:
                        cname = _norm_ws(crit["name"])
                        self.assertIn(
                            cname,
                            doc_docx_norm,
                            f"Rubric criterion missing in {doc_docx_path.name}: {cname}",
                        )
                        self.assertTrue(
                            _matches_ordered_tokens(cname, doc_pdf_norm),
                            f"Rubric criterion missing in {doc_pdf_path.name}: {cname}",
                        )

        # All [DOCENT] wiki pages in M1 IMSCC module_meta.xml must be unpublished
        docent_mod_items = [
            it
            for mod in imscc["modules"]
            for it in mod["items"]
            if "[DOCENT]" in it["title"].upper()
        ]
        self.assertGreaterEqual(len(docent_mod_items), 3)
        for item in docent_mod_items:
            self.assertEqual(
                item["workflow_state"],
                "unpublished",
                f"Teacher item '{item['title']}' must remain unpublished in M1 IMSCC",
            )

    def test_02_curriculum_meta_to_webapp_generated_mirror_parity(self) -> None:
        """Verify content/curriculum_meta.json <-> app/src/data/generated/{curriculum_meta,placement_meta}.json."""
        src_meta = helpers.load_curriculum_meta()
        gen_meta_path = helpers.APP_GENERATED_DATA_DIR / "curriculum_meta.json"
        gen_meta = _require_json_file(
            self,
            gen_meta_path,
            "Run `python3 scripts/build_webapp_data.py` after building all 4 levels.",
        )

        # 1. Global thresholds parity (70 / 10 / 4 / 70 / 40)
        for rule_key, expected_val in (
            ("portfolio_pass_pct", 70),
            ("min_weeks_on_level", 10),
            ("max_test_attempts", 4),
            ("final_test_avg_pass_pct", 70),
            ("final_test_min_skill_pct", 40),
        ):
            self.assertEqual(src_meta["rules"][rule_key], expected_val)
            self.assertEqual(
                gen_meta.get("rules", {}).get(rule_key),
                expected_val,
                f"Webapp curriculum_meta.json mismatch for rules.{rule_key}",
            )
        self.assertEqual(
            gen_meta.get("rules", {}).get("placement"),
            src_meta["rules"]["placement"],
            "Webapp curriculum_meta.json placement rules diverge from content/curriculum_meta.json",
        )

        # 2. Exact parity of all 32 portfolio items (8+7+8+9) and 16 final test skills (4x4)
        src_levels = {lvl["id"]: lvl for lvl in src_meta["levels"]}
        gen_levels = {lvl["id"]: lvl for lvl in (gen_meta.get("levels") or []) if isinstance(lvl, dict)}
        self.assertEqual(set(gen_levels.keys()), set(helpers.LEVEL_IDS))

        total_portfolio = 0
        total_final_skills = 0
        for lvl_id in helpers.LEVEL_IDS:
            src_lvl = src_levels[lvl_id]
            gen_lvl = gen_levels[lvl_id]
            self.assertEqual(gen_lvl.get("code"), src_lvl["code"])
            self.assertEqual(gen_lvl.get("name"), src_lvl["name"])
            self.assertEqual(
                gen_lvl.get("portfolio_items"),
                src_lvl["portfolio_items"],
                f"Portfolio items mismatch for level '{lvl_id}' in webapp curriculum_meta.json",
            )
            self.assertEqual(
                gen_lvl.get("final_test_skills"),
                src_lvl["final_test_skills"],
                f"Final test skills mismatch for level '{lvl_id}' in webapp curriculum_meta.json",
            )
            total_portfolio += len(gen_lvl["portfolio_items"])
            total_final_skills += len(gen_lvl["final_test_skills"])

        self.assertEqual(total_portfolio, 32)
        self.assertEqual(total_final_skills, 16)

        # 3. placement_meta.json parity with niveaumeting_config.json AND strict answer-key stripping
        placement_meta_path = helpers.APP_GENERATED_DATA_DIR / "placement_meta.json"
        placement_meta = _require_json_file(
            self,
            placement_meta_path,
            "Run `python3 scripts/build_webapp_data.py` to generate placement_meta.json.",
        )
        placement_blob = json.dumps(placement_meta, ensure_ascii=False)
        niveaumeting_cfg = helpers.load_niveaumeting_config()

        for track in niveaumeting_cfg["tracks"]:
            self.assertIn(track["id"], placement_blob, f"Missing track {track['id']} in placement_meta.json")
            # Must NOT leak reading/listening explanations or dialogue transcripts into client JSON
            for passage in track["reading"]["passages"]:
                for q in passage["questions"]:
                    expl = q.get("explanation", "")
                    if len(expl) >= 30:
                        self.assertNotIn(
                            expl[:30],
                            placement_blob,
                            f"Confidential reading explanation leaked into placement_meta.json ({q['id']})",
                        )
            for ltrack in track["listening"]["tracks"]:
                for q in ltrack["questions"]:
                    expl = q.get("explanation", "")
                    if len(expl) >= 30:
                        self.assertNotIn(
                            expl[:30],
                            placement_blob,
                            f"Confidential listening explanation leaked into placement_meta.json ({q['id']})",
                        )
                for turn in ltrack["dialogue"]:
                    line = turn.get("text", "")
                    if len(line) >= 35:
                        self.assertNotIn(
                            line[:35],
                            placement_blob,
                            f"Confidential placement listening transcript leaked into placement_meta.json ({ltrack['id']})",
                        )

        # 4. All 4 levels available (`levels_available` contains a2, b1, b2, c1)
        levels_available = gen_meta.get("levels_available")
        self.assertIsInstance(
            levels_available,
            list,
            "app/src/data/generated/curriculum_meta.json must declare a list `levels_available`.",
        )
        self.assertEqual(
            set(levels_available),
            set(helpers.LEVEL_IDS),
            f"Expected all 4 levels {list(helpers.LEVEL_IDS)} in levels_available, got: {levels_available}",
        )

    def test_03_levels_a2_to_c1_five_layer_content_docs_audio_canvas_webapp_parity(self) -> None:
        """Verify 5-layer SSOT parity across all 4 levels (a2, b1, b2, c1).

        Checks parity across:
          1. content/{lvl}/*.json
          2. dist/docs/{lvl}/{CEFR}_02_Studentenbundel & {CEFR}_03_Beoordelingsboekje (.pdf + .docx)
          3. dist/audio/{lvl}/*.mp3 + .audio_manifest.json
          4. dist/canvas/0{1..4}_Niveau_*.imscc (rubrics.xml & web_resources/audio/)
          5. app/src/data/generated/{rubrics_index,self_study_{lvl}}.json + app/dist/audio/{lvl}/
        """
        curriculum_meta = helpers.load_curriculum_meta()
        meta_levels_by_id = {lvl["id"]: lvl for lvl in curriculum_meta["levels"]}
        expected_vocab_words = {"a2": 225, "b1": 225, "b2": 150, "c1": 150}

        # Check webapp generated rubrics_index.json once upfront
        rubrics_index_path = helpers.APP_GENERATED_DATA_DIR / "rubrics_index.json"
        issues: list[str] = []

        rubrics_index_by_id: dict[str, dict[str, Any]] = {}
        rubrics_index_keys: set[str] = set()
        if rubrics_index_path.is_file():
            rubrics_index_by_id, rubrics_index_keys = _extract_rubrics_from_webapp_index(
                helpers.load_json(rubrics_index_path)
            )
        else:
            issues.append(
                f"Layer 5 missing: {rubrics_index_path.relative_to(helpers.REPO_ROOT)} "
                "(run `python3 scripts/build_webapp_data.py`)"
            )

        for lvl in helpers.LEVEL_IDS:
            cefr = helpers.CEFR_BY_LEVEL[lvl]

            # --- Layer 1: Modular Content ---
            try:
                level_data = helpers.load_level_data(lvl)
            except (FileNotFoundError, ValueError) as exc:
                issues.append(f"[{lvl}] Layer 1 content missing/invalid: {exc}")
                continue

            if level_data.get("level_id") != lvl or level_data.get("cefr_code") != cefr:
                issues.append(
                    f"[{lvl}] Layer 1 meta mismatch: level_id={level_data.get('level_id')!r}, "
                    f"cefr_code={level_data.get('cefr_code')!r}"
                )

            rubrics = level_data.get("rubrics") or []
            listening_tracks = level_data.get("listening_tracks") or []
            vocab_units = level_data.get("vocabulary_units") or []
            all_vocab_words = [
                w
                for unit in vocab_units
                for w in (unit.get("words") or [])
                if isinstance(w, dict) and w.get("word")
            ]
            if len(all_vocab_words) != expected_vocab_words[lvl]:
                issues.append(
                    f"[{lvl}] Layer 1 vocab word count {len(all_vocab_words)} != expected {expected_vocab_words[lvl]}"
                )

            # --- Layer 2: Docs (Beoordelingsboekje & Studentenbundel PDF + DOCX) ---
            beoordeling_pdf = helpers.DIST_DOCS_DIR / lvl / f"{cefr}_03_Beoordelingsboekje.pdf"
            beoordeling_docx = helpers.DIST_DOCS_DIR / lvl / f"{cefr}_03_Beoordelingsboekje.docx"
            student_pdf = helpers.DIST_DOCS_DIR / lvl / f"{cefr}_02_Studentenbundel.pdf"
            student_docx = helpers.DIST_DOCS_DIR / lvl / f"{cefr}_02_Studentenbundel.docx"

            for doc_path in (beoordeling_pdf, beoordeling_docx, student_pdf, student_docx):
                if not doc_path.is_file():
                    issues.append(f"[{lvl}] Layer 2 missing doc: {doc_path.relative_to(helpers.REPO_ROOT)}")

            if beoordeling_pdf.is_file() and beoordeling_docx.is_file():
                b_pdf_norm = _norm_ws(helpers.inspect_pdf(beoordeling_pdf)["text"])
                b_docx_norm = _norm_ws(_extract_full_docx_text(beoordeling_docx))

                # Every rubric title declared in content/{lvl}/rubrics.json appears in Beoordelingsboekje
                for rub in rubrics:
                    rtitle = _norm_ws(str(rub.get("title", "")))
                    if rtitle and not _matches_ordered_tokens(rtitle, b_pdf_norm):
                        issues.append(f"[{lvl}] Layer 2 rubric title missing in {beoordeling_pdf.name}: {rtitle!r}")
                    if rtitle and rtitle.lower() not in b_docx_norm.lower():
                        issues.append(f"[{lvl}] Layer 2 rubric title missing in {beoordeling_docx.name}: {rtitle!r}")

                # Every portfolio item from curriculum_meta.json appears in Beoordelingsboekje Afvinkformulier
                for pitem in meta_levels_by_id[lvl]["portfolio_items"]:
                    # Check core title before parenthetical subtitle for formatting tolerance
                    core_title = _norm_ws(pitem["title"].split("(", 1)[0])
                    if not _matches_ordered_tokens(core_title, b_pdf_norm):
                        issues.append(
                            f"[{lvl}] Layer 2 portfolio item '{pitem['id']}' ({core_title!r}) missing in {beoordeling_pdf.name}"
                        )
                    if not _matches_ordered_tokens(core_title, b_docx_norm):
                        issues.append(
                            f"[{lvl}] Layer 2 portfolio item '{pitem['id']}' ({core_title!r}) missing in {beoordeling_docx.name}"
                        )

            if student_pdf.is_file() and student_docx.is_file() and all_vocab_words:
                s_pdf_lower = helpers.inspect_pdf(student_pdf)["text"].lower()
                s_docx_lower = _extract_full_docx_text(student_docx).lower()
                sample_words = [
                    all_vocab_words[0]["word"],
                    all_vocab_words[len(all_vocab_words) // 2]["word"],
                    all_vocab_words[-1]["word"],
                ]
                for word in sample_words:
                    if word.lower() not in s_pdf_lower:
                        issues.append(f"[{lvl}] Layer 2 vocab word {word!r} missing in {student_pdf.name}")
                    if word.lower() not in s_docx_lower:
                        issues.append(f"[{lvl}] Layer 2 vocab word {word!r} missing in {student_docx.name}")

            # --- Layer 3: Disk MP3 Audio + .audio_manifest.json ---
            manifest_path = helpers.DIST_AUDIO_DIR / lvl / ".audio_manifest.json"
            if not manifest_path.is_file():
                issues.append(f"[{lvl}] Layer 3 missing audio manifest: {manifest_path.relative_to(helpers.REPO_ROOT)}")
                manifest_raw = ""
            else:
                manifest_raw = manifest_path.read_text(encoding="utf-8", errors="replace")
                if not _SHA256_RE.search(manifest_raw):
                    issues.append(f"[{lvl}] Layer 3 audio manifest lacks valid SHA-256 digests: {manifest_path.name}")

            for track in listening_tracks:
                afname = track["audio_filename"]
                mp3_path = helpers.DIST_AUDIO_DIR / lvl / afname
                if not mp3_path.is_file():
                    issues.append(f"[{lvl}] Layer 3 missing MP3: {mp3_path.relative_to(helpers.REPO_ROOT)}")
                else:
                    info = helpers.inspect_mp3(mp3_path)
                    if info["codec_name"] != "mp3" or info["duration"] < 10.0:
                        issues.append(
                            f"[{lvl}] Layer 3 invalid MP3 {afname}: codec={info['codec_name']}, duration={info['duration']:.2f}s"
                        )
                if manifest_raw and (track["id"] not in manifest_raw and afname not in manifest_raw):
                    issues.append(f"[{lvl}] Layer 3 track {track['id']}/{afname} absent from .audio_manifest.json")

            # --- Layer 4: Canvas IMSCC ---
            imscc_path = helpers.DIST_CANVAS_DIR / helpers.CANONICAL_IMSCC_BY_LEVEL[lvl]
            if not imscc_path.is_file():
                issues.append(f"[{lvl}] Layer 4 missing Canvas cartridge: {imscc_path.relative_to(helpers.REPO_ROOT)}")
            else:
                imscc = helpers.inspect_imscc(imscc_path)
                canvas_rubrics = imscc["rubrics"]
                for rub in rubrics:
                    rid = rub["id"]
                    rtitle = _norm_ws(rub["title"]).lower()
                    matched = [
                        cr
                        for cr in canvas_rubrics
                        if cr["identifier"] == rid
                        or cr["identifier"] == f"rubric_{rid}"
                        or cr["identifier"].endswith(f"_{rid}")
                        or _norm_ws(cr["title"]).lower() == rtitle
                    ]
                    if not matched:
                        issues.append(f"[{lvl}] Layer 4 rubric {rid!r} ({rub['title']!r}) missing in {imscc_path.name}")
                    else:
                        cr = matched[0]
                        if abs(cr["points_possible"] - 100.0) > 1e-6:
                            issues.append(f"[{lvl}] Layer 4 rubric {rid!r} points_possible={cr['points_possible']} != 100")
                        expected_pts = sorted(float(c["max_points"]) for c in rub["criteria"])
                        actual_pts = sorted(float(c["points"]) for c in cr["criteria"])
                        if actual_pts != expected_pts:
                            issues.append(
                                f"[{lvl}] Layer 4 rubric {rid!r} criterion weights {actual_pts} != content {expected_pts}"
                            )

                for track in listening_tracks:
                    afname = track["audio_filename"]
                    if f"web_resources/audio/{afname}" not in imscc["file_set"]:
                        issues.append(f"[{lvl}] Layer 4 missing embedded MP3 web_resources/audio/{afname} in {imscc_path.name}")

            # --- Layer 5: Webapp Generated Data & Student-Safe Dist Audio ---
            if rubrics_index_path.is_file():
                for rub in rubrics:
                    rid = rub["id"]
                    linked_id = rub["linked_item_id"]
                    if rid not in rubrics_index_by_id:
                        issues.append(f"[{lvl}] Layer 5 rubric id {rid!r} missing in rubrics_index.json")
                    else:
                        idx_rub = rubrics_index_by_id[rid]
                        idx_pts = sorted(float(c.get("max_points", 0)) for c in (idx_rub.get("criteria") or []))
                        src_pts = sorted(float(c["max_points"]) for c in rub["criteria"])
                        if idx_rub.get("total_points") != 100 or idx_pts != src_pts:
                            issues.append(
                                f"[{lvl}] Layer 5 rubric {rid!r} criteria mismatch in rubrics_index.json: "
                                f"got {idx_pts}, expected {src_pts}"
                            )
                    if linked_id not in rubrics_index_keys:
                        issues.append(f"[{lvl}] Layer 5 rubric linked_item_id {linked_id!r} missing in rubrics_index.json")

            self_study_path = helpers.APP_GENERATED_DATA_DIR / f"self_study_{lvl}.json"
            if not self_study_path.is_file():
                issues.append(
                    f"[{lvl}] Layer 5 missing generated self-study JSON: {self_study_path.relative_to(helpers.REPO_ROOT)}"
                )
            else:
                ss_data = helpers.load_json(self_study_path)
                # Vocabulary word-for-word parity
                ss_words = {
                    (w["word"].strip().lower(), w["translation_nl"].strip().lower())
                    for u in (ss_data.get("vocabulary_units") or [])
                    for w in (u.get("words") or [])
                    if isinstance(w, dict) and "word" in w and "translation_nl" in w
                }
                src_words = {
                    (w["word"].strip().lower(), w["translation_nl"].strip().lower())
                    for w in all_vocab_words
                    if "translation_nl" in w
                }
                if ss_words != src_words:
                    issues.append(
                        f"[{lvl}] Layer 5 self_study_{lvl}.json vocabulary mismatch: "
                        f"generated={len(ss_words)} vs content={len(src_words)}"
                    )

                # Listening track parity (ONLY student_self_study === true)
                expected_practice_files = {
                    t["audio_filename"] for t in listening_tracks if t.get("student_self_study") is True
                }
                forbidden_exam_files = {
                    t["audio_filename"] for t in listening_tracks if t.get("student_self_study") is not True
                }
                ss_audio_files = {
                    t["audio_filename"]
                    for t in (ss_data.get("listening_tracks") or [])
                    if isinstance(t, dict) and t.get("audio_filename")
                }
                if ss_audio_files != expected_practice_files:
                    issues.append(
                        f"[{lvl}] Layer 5 self_study_{lvl}.json audio mismatch: "
                        f"missing={sorted(expected_practice_files - ss_audio_files)}, "
                        f"unexpected={sorted(ss_audio_files - expected_practice_files)}"
                    )

                # app/dist/audio/{lvl}/ parity: all practice MP3s present, zero exam MP3s copied
                dist_audio_lvl_dir = helpers.APP_DIST_DIR / "audio" / lvl
                if not dist_audio_lvl_dir.is_dir():
                    issues.append(
                        f"[{lvl}] Layer 5 missing webapp dist audio dir: {dist_audio_lvl_dir.relative_to(helpers.REPO_ROOT)}"
                    )
                else:
                    actual_dist_mp3s = {p.name for p in dist_audio_lvl_dir.glob("*.mp3")}
                    missing_dist = sorted(expected_practice_files - actual_dist_mp3s)
                    leaked_dist = sorted(forbidden_exam_files & actual_dist_mp3s)
                    if missing_dist:
                        issues.append(f"[{lvl}] Layer 5 practice MP3s missing in app/dist/audio/{lvl}/: {missing_dist}")
                    if leaked_dist:
                        issues.append(f"[{lvl}] Layer 5 CONFIDENTIAL exam MP3s leaked into app/dist/audio/{lvl}/: {leaked_dist}")

        self.assertEqual(
            issues,
            [],
            f"5-layer Single Source of Truth parity failures ({len(issues)}):\n  - " + "\n  - ".join(issues[:30]),
        )

    def test_04_cross_layer_security_and_confidentiality_boundary_parity(self) -> None:
        """Verify confidential exam tracks & keys stay teacher-only across all 5 layers simultaneously.

        For every level A2–C1:
        - `student_self_study: false` audio & summative test keys MUST appear in Teacher Doc (`04_Docenten_en_Toetsmap`)
          and stay `unpublished` in Canvas `.imscc`.
        - Those exact confidential artifacts MUST NOT leak into `02_Studentenbundel`, `self_study_{lvl}.json`,
          `app/dist/audio/{lvl}/`, or compiled `app/dist/assets/*.js`.
        """
        issues: list[str] = []

        app_assets_dir = helpers.APP_DIST_DIR / "assets"
        js_bundle_blob = ""
        if app_assets_dir.is_dir():
            js_chunks = [
                p.read_text(encoding="utf-8", errors="replace")
                for p in sorted(app_assets_dir.glob("*.js"))
            ]
            js_bundle_blob = "\n".join(js_chunks)
        else:
            issues.append(
                f"Compiled webapp JS assets missing at {app_assets_dir.relative_to(helpers.REPO_ROOT)} "
                "(build Milestone 3 first)."
            )

        for lvl in helpers.LEVEL_IDS:
            cefr = helpers.CEFR_BY_LEVEL[lvl]
            try:
                level_data = helpers.load_level_data(lvl)
            except (FileNotFoundError, ValueError) as exc:
                issues.append(f"[{lvl}] Content missing: {exc}")
                continue

            # Identify confidential exam tracks (`student_self_study: false`)
            exam_tracks = [
                t for t in (level_data.get("listening_tracks") or []) if t.get("student_self_study") is not True
            ]
            if not exam_tracks:
                issues.append(f"[{lvl}] Expected >= 1 confidential exam listening track (`student_self_study: false`).")

            # Check Student vs Teacher docs
            student_pdf = helpers.DIST_DOCS_DIR / lvl / f"{cefr}_02_Studentenbundel.pdf"
            teacher_pdf = helpers.DIST_DOCS_DIR / lvl / f"{cefr}_04_Docenten_en_Toetsmap.pdf"
            if not student_pdf.is_file() or not teacher_pdf.is_file():
                issues.append(f"[{lvl}] Missing Studentenbundel or Docenten_en_Toetsmap PDF in dist/docs/{lvl}/.")
            else:
                stu_norm = _norm_ws(helpers.inspect_pdf(student_pdf)["text"])
                doc_norm = _norm_ws(helpers.inspect_pdf(teacher_pdf)["text"])
                if helpers.scan_student_confidentiality(stu_norm):
                    issues.append(f"[{lvl}] Confidential markers leaked into {student_pdf.name}")
                if helpers.scan_teacher_confidentiality(doc_norm):
                    issues.append(f"[{lvl}] Missing teacher markers in {teacher_pdf.name}")
                for track in exam_tracks:
                    afname = track["audio_filename"]
                    if afname not in doc_norm:
                        issues.append(f"[{lvl}] Exam audio {afname} absent from {teacher_pdf.name}")
                    for turn in (track.get("dialogue") or [])[:2]:
                        snippet = _norm_ws(str(turn.get("text", "")))[:35]
                        if len(snippet) >= 35 and snippet in stu_norm:
                            issues.append(f"[{lvl}] Exam transcript snippet leaked into {student_pdf.name}: {snippet!r}")

            # Check self_study_{lvl}.json strips all summative test containers & exam tracks
            ss_path = helpers.APP_GENERATED_DATA_DIR / f"self_study_{lvl}.json"
            if not ss_path.is_file():
                issues.append(f"[{lvl}] Missing {ss_path.relative_to(helpers.REPO_ROOT)}")
            else:
                ss_data = helpers.load_json(ss_path)
                for forbidden_key in ("vocabulary_tests", "grammar_tests", "erk_subtests", "final_test"):
                    if forbidden_key in ss_data:
                        issues.append(f"[{lvl}] Forbidden key {forbidden_key!r} leaked into self_study_{lvl}.json")
                for cmod in ss_data.get("collocation_modules") or []:
                    if isinstance(cmod, dict) and ("test" in cmod or "tests" in cmod):
                        issues.append(f"[{lvl}] Confidential collocation test leaked into self_study_{lvl}.json")
                ss_raw = json.dumps(ss_data, ensure_ascii=False)
                for track in exam_tracks:
                    if track["audio_filename"] in ss_raw:
                        issues.append(f"[{lvl}] Exam MP3 {track['audio_filename']} leaked into self_study_{lvl}.json")

            # Check compiled JS bundle and app/dist/audio/ do not expose exam audio or final_test explanations
            dist_audio_lvl = helpers.APP_DIST_DIR / "audio" / lvl
            if dist_audio_lvl.is_dir():
                for track in exam_tracks:
                    leaked_mp3 = dist_audio_lvl / track["audio_filename"]
                    if leaked_mp3.exists():
                        issues.append(
                            f"[{lvl}] Confidential exam MP3 leaked into app/dist/audio/{lvl}/{track['audio_filename']}"
                        )
            if js_bundle_blob:
                for track in exam_tracks:
                    if track["audio_filename"] in js_bundle_blob:
                        issues.append(f"[{lvl}] Exam MP3 {track['audio_filename']} leaked into app/dist/assets/*.js")
                final_reading = (level_data.get("final_test") or {}).get("reading") or {}
                for passage in final_reading.get("passages") or []:
                    for q in (passage.get("questions") or [])[:2]:
                        expl = str(q.get("explanation", ""))
                        if len(expl) >= 35 and expl[:35] in js_bundle_blob:
                            issues.append(
                                f"[{lvl}] Final exam answer explanation ({q.get('id')}) leaked into app/dist/assets/*.js"
                            )

            # Check Canvas Module 7 (Afsluitende Toets) unpublished boundary
            imscc_path = helpers.DIST_CANVAS_DIR / helpers.CANONICAL_IMSCC_BY_LEVEL[lvl]
            if not imscc_path.is_file():
                issues.append(f"[{lvl}] Missing Canvas cartridge {imscc_path.name}")
            else:
                imscc = helpers.inspect_imscc(imscc_path)
                final_mods = [
                    m for m in imscc["modules"] if "afsluitende toets" in m["title"].lower() or "final" in m["title"].lower()
                ]
                if not final_mods:
                    issues.append(f"[{lvl}] Missing Afsluitende Toets module in {imscc_path.name}")
                else:
                    for mod in final_mods:
                        for item in mod["items"]:
                            if item["workflow_state"] != "unpublished":
                                issues.append(
                                    f"[{lvl}] Module 7 item '{item['title']}' in {imscc_path.name} "
                                    f"has workflow_state={item['workflow_state']!r} (must be 'unpublished')"
                                )

        self.assertEqual(
            issues,
            [],
            f"Cross-layer confidentiality parity failures ({len(issues)}):\n  - " + "\n  - ".join(issues[:30]),
        )


# ---------------------------------------------------------------------------
# Shared Playwright Pairwise Interaction Mixin (strictly data-testid + semantic)
# ---------------------------------------------------------------------------


class _Tier3WebappMixin(helpers.WebappTestCase):
    """Reusable semantic Playwright helpers for Tier 3 pairwise combination tests."""

    def _ensure_placement_view(self) -> None:
        add_btn = self.page.get_by_test_id("placement-add-btn")
        if not add_btn.is_visible():
            self.navigate_to("nav-placement")
            add_btn.wait_for(state="visible")

    def _ensure_portfolio_view(self) -> None:
        sel = self.page.get_by_test_id("portfolio-student-select")
        if not sel.is_visible():
            self.navigate_to("nav-portfolio")
            sel.wait_for(state="visible")

    def _ensure_selfstudy_view(self) -> None:
        tab = self.page.get_by_test_id("selfstudy-tab-flashcards")
        if not tab.is_visible():
            self.navigate_to("nav-selfstudy")
            self.page.get_by_test_id("selfstudy-level-b1").wait_for(state="visible")

    def _select_placement_track(self, track_id: str) -> None:
        """Select placement track via `<select>` or segmented button/tab/radio controls."""
        ctrl = self.page.get_by_test_id("placement-track-select")
        ctrl.wait_for(state="visible")
        tag = ctrl.evaluate("el => el.tagName.toUpperCase()")
        if tag == "SELECT" or ctrl.locator("select").count() > 0:
            self.select_dropdown_matching(
                ctrl,
                rf"^{re.escape(track_id)}$|{re.escape(track_id)}",
            )
            return
        pat = r"regulier|b1" if track_id == "regulier_b1" else r"hoog|tweetalig|b2"
        btn = ctrl.locator("button, [role='tab'], [role='radio'], label").filter(
            has_text=re.compile(pat, re.IGNORECASE)
        )
        if btn.count() == 0:
            self.fail(f"Could not select track {track_id!r} in [data-testid='placement-track-select'].")
        btn.first.click()

    def _get_placement_advice_text(self, row: Any) -> str:
        """Extract placement row display text excluding `<select>`, `<option>`, override controls, script/style."""
        return str(
            row.evaluate(
                """el => {
                    const clone = el.cloneNode(true);
                    clone.querySelectorAll('[data-testid^="placement-override-"], select, option, script, style').forEach(n => n.remove());
                    const parts = [];
                    const walker = document.createTreeWalker(clone, NodeFilter.SHOW_TEXT);
                    let tn;
                    while ((tn = walker.nextNode())) {
                        const s = (tn.nodeValue || '').trim();
                        if (s) parts.push(s);
                    }
                    const extras = [];
                    const checkAttr = n => {
                        const a = n.getAttribute('aria-label');
                        const t = n.getAttribute('title');
                        if (a) extras.push(a);
                        if (t) extras.push(t);
                    };
                    checkAttr(clone);
                    clone.querySelectorAll('[aria-label], [title]').forEach(checkAttr);
                    return parts.concat(extras).join(' ').replace(/\\s+/g, ' ').trim();
                }"""
            )
        )

    def _add_and_fill_placement_student(
        self,
        student_name: str,
        track_id: str,
        reading: int | float,
        listening: int | float,
        writing: int | float,
        speaking: int | float,
    ) -> tuple[Any, str]:
        """Select placement track, add a new student row, fill name & 4 scores, return (row_locator, row_id)."""
        self._ensure_placement_view()
        self._select_placement_track(track_id)

        existing_ids: set[str] = set(
            self.page.locator("[data-testid^='placement-row-']").evaluate_all(
                "els => els.map(e => e.getAttribute('data-testid'))"
            )
        )
        self.page.get_by_test_id("placement-add-btn").click()

        self.page.wait_for_function(
            "(prev) => document.querySelectorAll(\"[data-testid^='placement-row-']\").length > prev",
            arg=len(existing_ids),
        )
        all_ids: list[str] = self.page.locator("[data-testid^='placement-row-']").evaluate_all(
            "els => els.map(e => e.getAttribute('data-testid'))"
        )
        new_ids = [tid for tid in all_ids if tid and tid not in existing_ids]
        target_testid = new_ids[-1] if new_ids else all_ids[-1]
        self.assertTrue(
            target_testid and target_testid.startswith("placement-row-"),
            f"Could not detect newly added placement row data-testid. Observed: {all_ids}",
        )
        row_id = target_testid[len("placement-row-") :]
        row = self.page.get_by_test_id(target_testid)
        row.wait_for(state="visible")

        # Fill student name input inside the row if present
        name_inputs = row.locator("input[type='text'], input:not([type])")
        for idx in range(name_inputs.count()):
            cand = name_inputs.nth(idx)
            meta_str = cand.evaluate(
                "el => [el.name, el.placeholder, el.getAttribute('aria-label'), el.getAttribute('data-testid')].join(' ')"
            )
            if not re.search(r"lezen|reading|luisteren|listening|schrijven|writing|spreken|speaking|notitie|note", meta_str, re.I):
                cand.fill(student_name)
                cand.dispatch_event("change")
                cand.blur()
                break

        self.fill_placement_row_scores(row, reading, listening, writing, speaking)
        return row, row_id

    def _apply_placement_override(self, row: Any, row_id: str, target_level: str, note: str) -> None:
        """Apply manual level override + rationale note via `placement-override-{row_id}`."""
        override_el = self.page.get_by_test_id(f"placement-override-{row_id}")
        override_el.wait_for(state="visible")
        tag = override_el.evaluate("el => el.tagName.toUpperCase()")

        scope = row
        if tag == "SELECT":
            self.select_dropdown_matching(override_el, rf"\b{re.escape(target_level)}\b")
        elif override_el.locator("select").count() > 0:
            self.select_dropdown_matching(override_el.locator("select").first, rf"\b{re.escape(target_level)}\b")
            scope = override_el
        else:
            override_el.click()
            dialog = self.page.locator("[role='dialog']")
            if dialog.count() > 0 and dialog.last.is_visible():
                scope = dialog.last
            sel = scope.locator("select")
            if sel.count() > 0:
                self.select_dropdown_matching(sel.first, rf"\b{re.escape(target_level)}\b")
            else:
                lvl_btn = scope.locator("button, [role='radio'], label").filter(
                    has_text=re.compile(rf"\b{re.escape(target_level)}\b", re.IGNORECASE)
                )
                self.assertGreater(
                    lvl_btn.count(),
                    0,
                    f"Could not locate override target level {target_level!r} after interacting with placement-override-{row_id}.",
                )
                lvl_btn.first.click()

        # Fill rationale/note field if present in override control, row, or dialog
        for search_root in (scope, row, self.page.locator("[role='dialog']").last if self.page.locator("[role='dialog']").count() > 0 else row):
            note_fields = search_root.locator("textarea, input[type='text']")
            for idx in range(note_fields.count()):
                field = note_fields.nth(idx)
                if not field.is_visible():
                    continue
                meta_str = field.evaluate(
                    "el => [el.name, el.placeholder, el.getAttribute('aria-label'), el.getAttribute('data-testid')].join(' ')"
                )
                if re.search(r"notitie|note|reden|reason|toelichting|override|opmerking", meta_str, re.I):
                    field.fill(note)
                    field.dispatch_event("change")
                    field.blur()
                    break

        # Confirm dialog if an explicit save button appeared inside an override dialog
        dialog = self.page.locator("[role='dialog']")
        if dialog.count() > 0 and dialog.last.is_visible():
            confirm = dialog.last.locator("button").filter(
                has_text=re.compile(r"opslaan|bevestig|toepassen|save|apply|confirm", re.IGNORECASE)
            )
            if confirm.count() > 0:
                confirm.first.click()

    def _enroll_student_and_select_in_portfolio(self, row_id: str, student_name: str) -> None:
        """Click `placement-enroll-{row_id}`, open View 2 Portfolio, and select `student_name`."""
        enroll_btn = self.page.get_by_test_id(f"placement-enroll-{row_id}")
        enroll_btn.wait_for(state="visible")
        enroll_btn.click()

        self._ensure_portfolio_view()
        self.select_dropdown_matching(
            self.page.get_by_test_id("portfolio-student-select"),
            re.escape(student_name),
        )

    def _open_rubric_and_save_passing(self, item_id: str) -> int:
        """Open interactive 100p rubric modal for `item_id`, select passing bands (>=70), and save."""
        trigger = self.page.get_by_test_id(f"rubric-modal-open-{item_id}")
        trigger.wait_for(state="visible")
        trigger.click()

        save_btn = self.page.get_by_test_id("rubric-save-btn")
        save_btn.wait_for(state="visible")

        anchored = self.page.locator("[role='dialog'], .modal, [data-testid='rubric-modal']").filter(has=save_btn)
        if anchored.count() > 0 and anchored.last.is_visible():
            modal = anchored.last
        else:
            overlay = save_btn.locator("xpath=ancestor::div[contains(@class,'fixed') or contains(@class,'modal')][1]")
            if overlay.count() > 0 and overlay.is_visible():
                modal = overlay
            else:
                modal = self.page.locator("body")

        # Select the highest-point band in each criterion group inside the modal.
        # Support radio groups, visible non-shell rubric selects, or criterion rows/cards with band buttons.
        radio_names: list[str] = modal.evaluate(
            """root => {
                const names = new Set();
                root.querySelectorAll("input[type='radio']").forEach(r => {
                    if (r.offsetParent !== null && !r.disabled && r.name) names.add(r.name);
                });
                return Array.from(names);
            }"""
        )
        if radio_names:
            for rname in radio_names:
                radios = modal.locator(f"input[type='radio'][name='{rname}']")
                if radios.count() > 0:
                    best_idx = radios.evaluate_all(
                        """els => {
                            const txtOf = node => {
                                if (!node) return '';
                                const parts = [];
                                const w = document.createTreeWalker(node, NodeFilter.SHOW_TEXT);
                                let n;
                                while ((n = w.nextNode())) {
                                    const s = (n.nodeValue || '').trim();
                                    if (s) parts.push(s);
                                }
                                return parts.join(' ');
                            };
                            let best = 0, bestPts = -1;
                            els.forEach((el, idx) => {
                                const txt = [el.value, txtOf(el.closest('label') || el.parentElement)].join(' ');
                                const m = txt.match(/\\b(\\d{1,3})\\s*(?:p\\b|pt|pts|ptn|punten|points|\\/\\s*\\d+)/i) || txt.match(/\\b(\\d{1,3})\\b/);
                                const pts = m ? parseInt(m[1], 10) : 0;
                                if (pts > bestPts) { bestPts = pts; best = idx; }
                            });
                            return best;
                        }"""
                    )
                    radios.nth(best_idx).check(force=True)
        else:
            selects = modal.locator(
                "select:not([disabled])"
                ":not([data-testid='portfolio-student-select'])"
                ":not([data-testid='role-switcher'])"
                ":not([data-testid='placement-track-select'])"
                ":not([data-testid^='placement-override-'])"
            )
            updated_selects = 0
            for idx in range(selects.count()):
                sel = selects.nth(idx)
                if not sel.is_visible():
                    continue
                best_val = sel.evaluate(
                    """el => {
                        if (el.closest('[data-testid="portfolio-student-select"], [data-testid="role-switcher"], [data-testid="placement-track-select"], [data-testid^="placement-override-"]')) {
                            return '';
                        }
                        let bestVal = '', bestPts = -1;
                        for (const opt of Array.from(el.options)) {
                            if (opt.disabled) continue;
                            const m = (opt.value + ' ' + opt.textContent).match(/\\b(\\d{1,3})\\b/);
                            const pts = m ? parseInt(m[1], 10) : -1;
                            if (pts > bestPts) { bestPts = pts; bestVal = opt.value; }
                        }
                        return bestVal;
                    }"""
                )
                if best_val:
                    sel.select_option(value=best_val)
                    updated_selects += 1

            if updated_selects == 0:
                # Find clickable band buttons inside each criterion container (buttons showing point values like '25p' / '20 pt')
                clicked_count = modal.evaluate(
                    r"""root => {
                        const txtOf = node => {
                            const parts = [];
                            const w = document.createTreeWalker(node, NodeFilter.SHOW_TEXT);
                            let n;
                            while ((n = w.nextNode())) {
                                const s = (n.nodeValue || '').trim();
                                if (s) parts.push(s);
                            }
                            return parts.join(' ');
                        };
                        const saveBtn = root.querySelector("[data-testid='rubric-save-btn']");
                        const pointRe = /\b([1-9][0-9]?)\s*(?:p\b|pt|pts|ptn|punten|points|\/\s*\d+)/i;
                        const buttons = Array.from(root.querySelectorAll('button')).filter(b => {
                            if (b === saveBtn) return false;
                            if (b.offsetParent === null || b.disabled) return false;
                            const txt = txtOf(b);
                            return pointRe.test(txt) && !/sluiten|annuleer|cancel|close|opslaan|save/i.test(txt);
                        });
                        // Group buttons by their immediate parent container (one criterion row/grid per parent)
                        const groups = new Map();
                        for (const btn of buttons) {
                            const grp = btn.closest('tr, fieldset, [data-criterion], section') || btn.parentElement;
                            if (!groups.has(grp)) groups.set(grp, []);
                            groups.get(grp).push(btn);
                        }
                        let totalClicked = 0;
                        for (const [, grpBtns] of groups.entries()) {
                            // Pick the highest numeric point option in each criterion group
                            let bestBtn = grpBtns[0];
                            let bestPts = -1;
                            for (const b of grpBtns) {
                                const m = txtOf(b).match(pointRe);
                                const pts = m ? parseInt(m[1], 10) : 0;
                                if (pts > bestPts) {
                                    bestPts = pts;
                                    bestBtn = b;
                                }
                            }
                            bestBtn.click();
                            totalClicked += 1;
                        }
                        return totalClicked;
                    }"""
                )
                self.assertGreater(
                    clicked_count,
                    0,
                    f"Could not find selectable criterion band controls inside rubric modal for {item_id}.",
                )

        modal_text = modal.inner_text()
        nums = [int(n) for n in re.findall(r"\b(\d{2,3})\s*(?:%|/\s*100|p\b|ptn|punten|points)", modal_text, re.I)]
        passing_totals = [n for n in nums if 70 <= n <= 100]
        self.assertTrue(
            passing_totals,
            f"Expected rubric modal total >= 70 after selecting passing bands for {item_id}. Modal text:\n{modal_text[:500]}",
        )
        saved_total = max(passing_totals)

        save_btn.click()
        save_btn.wait_for(state="hidden")
        return saved_total

    def _complete_portfolio_item_passing(self, item_id: str, score: int = 80) -> None:
        """Mark a View 2 portfolio item as passing using its visible controls (checkboxes, inputs, or rubric modal)."""
        card = self.page.get_by_test_id(f"portfolio-item-{item_id}")
        card.wait_for(state="visible")
        card.scroll_into_view_if_needed()

        # 1. Check all regular checklist / oral-defence checkboxes (skip teacher exception toggles)
        checkboxes = card.locator("input[type='checkbox']")
        for idx in range(checkboxes.count()):
            cb = checkboxes.nth(idx)
            if not cb.is_visible() or not cb.is_enabled():
                continue
            label_meta = cb.evaluate(
                """el => {
                    const lbl = el.closest('label');
                    return [el.name, el.getAttribute('aria-label'), el.getAttribute('data-testid'), lbl ? lbl.textContent : ''].join(' ');
                }"""
            )
            if re.search(r"uitzondering|exception|override", label_meta, re.I):
                continue
            if not cb.is_checked():
                cb.check()

        # 2. Fill numeric inputs intelligently:
        #    - For attempt series (Attempt 1..4 on the same test), only fill Attempt 1.
        #    - For multi-test series (e.g. vocab P1/P2/P3, micro-tests 1..5, subtests 1..3), fill each sub-test.
        num_inputs = card.locator("input[type='number'], input[inputmode='numeric']")
        input_count = num_inputs.count()
        if input_count > 0:
            input_metas = num_inputs.evaluate_all(
                """els => els.map((el, idx) => {
                    const lbl = el.closest('label');
                    return {
                        idx,
                        disabled: el.disabled || el.readOnly,
                        meta: [el.name, el.placeholder, el.getAttribute('aria-label'), el.getAttribute('data-testid'), lbl ? lbl.textContent : ''].join(' '),
                    };
                })"""
            )
            filled_any = False
            for info in input_metas:
                if info["disabled"]:
                    continue
                meta_text = info["meta"]
                # Skip Attempts 2, 3, 4 when multiple attempt inputs are shown inline
                if re.search(r"(?:poging|attempt)\s*[234]\b", meta_text, re.I):
                    continue
                inp = num_inputs.nth(info["idx"])
                if inp.is_visible() and inp.is_enabled():
                    self.fill_number_control(inp, score)
                    filled_any = True

            # Trigger an inline add/save button if the card uses explicit attempt submission
            add_attempt_btn = card.locator("button").filter(
                has_text=re.compile(r"opslaan|toevoegen|registreer|save|add\s+attempt", re.IGNORECASE)
            )
            if filled_any and add_attempt_btn.count() > 0 and add_attempt_btn.first.is_visible() and add_attempt_btn.first.is_enabled():
                add_attempt_btn.first.click()
        else:
            # Fallback to interactive rubric modal if no direct score input exists
            rubric_btn = self.page.get_by_test_id(f"rubric-modal-open-{item_id}")
            if rubric_btn.count() > 0 and rubric_btn.first.is_visible():
                self._open_rubric_and_save_passing(item_id)

    def _answer_visible_quiz_and_submit(self) -> Any:
        """Select answers for all visible questions in the active quiz and click `quiz-submit-btn`."""
        submit_btn = self.page.get_by_test_id("quiz-submit-btn")
        submit_btn.wait_for(state="visible")

        container = submit_btn.locator("xpath=ancestor::form[1]")
        if container.count() == 0:
            container = submit_btn.locator("xpath=ancestor::section[1]")
        if container.count() == 0:
            container = self.page.locator("main")
        if container.count() == 0:
            container = self.page.locator("body")

        # 1. Radio buttons (one per radio group)
        radio_names: list[str] = container.evaluate(
            """root => {
                const names = new Set();
                root.querySelectorAll("input[type='radio']").forEach(r => { if (r.name && !r.disabled) names.add(r.name); });
                return Array.from(names);
            }"""
        )
        for rname in radio_names:
            group = container.locator(f"input[type='radio'][name='{rname}']")
            if group.count() > 0:
                group.first.check(force=True)

        # 2. If MCQ/TF options are rendered as buttons rather than radios, click the first option per question block
        if not radio_names:
            container.evaluate(
                """root => {
                    const skipTestids = new Set([
                        'quiz-submit-btn', 'listening-transcript-toggle', 'flashcard-flip-btn',
                        'nav-placement', 'nav-portfolio', 'nav-selfstudy',
                        'selfstudy-tab-flashcards', 'selfstudy-tab-quizzes', 'selfstudy-tab-listening',
                        'selfstudy-level-a2', 'selfstudy-level-b1', 'selfstudy-level-b2', 'selfstudy-level-c1'
                    ]);
                    const optionBtns = Array.from(root.querySelectorAll('button')).filter(b => {
                        if (b.disabled) return false;
                        const tid = b.getAttribute('data-testid') || '';
                        if (skipTestids.has(tid) || tid.startsWith('selfstudy-')) return false;
                        const txt = (b.textContent || '').trim();
                        return /^(?:[A-D][.)]\\s+|True$|False$|Waar$|Onwaar$)/i.test(txt);
                    });
                    const groups = new Map();
                    for (const btn of optionBtns) {
                        const grp = btn.parentElement;
                        if (!groups.has(grp)) groups.set(grp, []);
                        groups.get(grp).push(btn);
                    }
                    for (const [, btns] of groups.entries()) {
                        btns[0].click();
                    }
                }"""
            )

        # 3. Fill any visible text / fill-in-the-blank inputs
        text_inputs = container.locator("input[type='text'], textarea")
        for idx in range(text_inputs.count()):
            ti = text_inputs.nth(idx)
            if ti.is_visible() and ti.is_enabled():
                ti.fill("example answer")
                ti.dispatch_event("change")

        submit_btn.click()
        return container

    def _get_audio_element(self) -> Any:
        """Locate the HTML5 `<audio>` element inside or at `listening-audio-player`."""
        player = self.page.get_by_test_id("listening-audio-player")
        player.wait_for(state="visible")
        tag = player.evaluate("el => el.tagName.toUpperCase()")
        if tag == "AUDIO":
            return player
        nested = player.locator("audio")
        self.assertGreater(nested.count(), 0, "No <audio> element found inside [data-testid='listening-audio-player'].")
        return nested.first

    def _wait_for_audio_decoded(self, audio_loc: Any) -> dict[str, Any]:
        """Wait for Chromium to decode MP3 metadata (`readyState >= 1`, positive duration, no media error)."""
        handle = audio_loc.element_handle()
        self.assertIsNotNone(handle, "Could not acquire element handle for <audio> element.")
        self.page.evaluate(
            """el => {
                if (el.readyState === 0 && el.networkState === 0) {
                    el.preload = 'metadata';
                    el.load();
                }
            }""",
            handle,
        )
        self.page.wait_for_function(
            "el => el.error !== null || (el.readyState >= 1 && Number.isFinite(el.duration) && el.duration > 0)",
            arg=handle,
            timeout=8_000,
        )
        state: dict[str, Any] = self.page.evaluate(
            """el => ({
                src: el.getAttribute('src') || (el.querySelector('source') ? el.querySelector('source').getAttribute('src') : ''),
                currentSrc: el.currentSrc || '',
                readyState: el.readyState,
                networkState: el.networkState,
                duration: el.duration,
                playbackRate: el.playbackRate,
                error: el.error ? { code: el.error.code, message: el.error.message } : null,
            })""",
            handle,
        )
        return state


# ---------------------------------------------------------------------------
# Area 2 — Placement -> Override -> Enroll -> Rubric -> Final Exam -> Progression (2 tests)
# ---------------------------------------------------------------------------


class TestArea2PlacementToProgressionFlow(_Tier3WebappMixin):
    """Pairwise Playwright E2E flows from View 1 Placement through View 2 Rubric & Progression Gates."""

    def test_05_placement_borderline_override_enroll_and_interactive_rubric_persistence(self) -> None:
        """View 1 borderline 69.75% -> manual override + note -> 1-click enroll -> View 2 100p rubric modal save."""
        row, row_id = self._add_and_fill_placement_student(
            student_name="Sanne Vermeer",
            track_id="regulier_b1",
            reading=70,
            listening=70,
            writing=69,
            speaking=70,
        )

        # Unrounded 69.75% MUST stay B1 (NOT rounded up to 70% / B2) + display borderline warning
        advice_text = self._get_placement_advice_text(row)
        self.assertRegex(
            advice_text,
            r"69[.,]75",
            f"Expected exact unrounded mean 69.75% in placement row, got: {advice_text!r}",
        )
        self.assertRegex(
            advice_text,
            r"\bB1\b",
            f"Expected unrounded placement advice B1 for 69.75% in regulier_b1, got: {advice_text!r}",
        )
        self.assertNotRegex(
            advice_text,
            r"\bB2\b",
            f"69.75% MUST NOT round up to promote B2 in regulier_b1, got: {advice_text!r}",
        )
        self.assertRegex(
            advice_text,
            re.compile(r"\bgrens(?:score|geval)?\b|\bborderline\b|68\s*[–-]\s*69|48\s*[–-]\s*49", re.IGNORECASE),
            f"Expected borderline warning alert on 69.75% student row, got: {advice_text!r}",
        )

        # Apply manual override to B2 + rationale note, then enroll into View 2 Portfolio
        self._apply_placement_override(
            row=row,
            row_id=row_id,
            target_level="B2",
            note="Sterk mondeling profiel; proefplaatsing naar B2.",
        )
        self._enroll_student_and_select_in_portfolio(row_id=row_id, student_name="Sanne Vermeer")

        # Verify student landed in View 2 at the overridden level B2 (all 8 B2 portfolio items present)
        meta = helpers.load_curriculum_meta()
        b2_items = [lvl for lvl in meta["levels"] if lvl["id"] == "b2"][0]["portfolio_items"]
        for item in b2_items:
            self.page.get_by_test_id(f"portfolio-item-{item['id']}").wait_for(state="visible")

        # Open interactive 100p rubric modal for b2_formal_writing, select passing bands (>= 70), save
        saved_total = self._open_rubric_and_save_passing("b2_formal_writing")
        self.assertGreaterEqual(saved_total, 70)

        # Confirm saved score renders on the portfolio item card AND persists in localStorage
        card_text = self.page.get_by_test_id("portfolio-item-b2_formal_writing").inner_text()
        self.assertIn(
            str(saved_total),
            card_text,
            f"Expected saved rubric score {saved_total} to display on portfolio-item-b2_formal_writing: {card_text!r}",
        )

        storage_state = self.get_storage_state()
        self.assertIsNotNone(storage_state, f"Expected state saved in localStorage[{helpers.LOCAL_STORAGE_KEY}]")
        storage_blob = json.dumps(storage_state, ensure_ascii=False)
        self.assertIn("Sanne Vermeer", storage_blob)
        self.assertIn(str(saved_total), storage_blob)
        self.assert_no_browser_errors()

    def test_06_combined_progression_gate_weeks_portfolio_final_exam_and_certificate(self) -> None:
        """Pairwise interaction of 10-week gate, 100% portfolio, 40% exam floor, Doorstroom badge & print certificate."""
        _, row_id = self._add_and_fill_placement_student(
            student_name="Milan de Groot",
            track_id="regulier_b1",
            reading=60,
            listening=60,
            writing=60,
            speaking=60,
        )
        self._enroll_student_and_select_in_portfolio(row_id=row_id, student_name="Milan de Groot")

        meta = helpers.load_curriculum_meta()
        b1_items = [lvl for lvl in meta["levels"] if lvl["id"] == "b1"][0]["portfolio_items"]

        # Complete all 7 B1 portfolio items with passing scores (>= 75%)
        for item in b1_items:
            self._complete_portfolio_item_passing(item["id"], score=80)

        # Enter passing Final Exam scores (80/80/75/75 -> avg 77.5%, min 75%), BUT keep weeks = 9 (< 10)
        self.fill_number_control(self.page.get_by_test_id("portfolio-weeks-input"), 9)
        for skill, val in (("reading", 80), ("listening", 80), ("speaking", 75), ("writing", 75)):
            self.fill_number_control(self.page.get_by_test_id(f"final-exam-skill-{skill}"), val)

        # Gate Check A: weeks < 10 MUST block progression even with 100% portfolio + passing final exam
        badge = self.page.get_by_test_id("progression-status-badge")
        badge.wait_for(state="visible")
        badge_text_a = badge.inner_text()
        view_text_a = self.page.locator("main").inner_text() if self.page.locator("main").count() > 0 else self.page.locator("body").inner_text()
        self.assertNotRegex(
            badge_text_a,
            re.compile(r"doorstroom\s+behaald|geslaagd|ready\s+to\s+promote|gepromoveerd", re.IGNORECASE),
            f"Progression must stay BLOCKED at 9 weeks, but badge showed: {badge_text_a!r}",
        )
        self.assertRegex(
            view_text_a,
            re.compile(r"10\s*wek|minimaal\s+10|9\s*/\s*10|geblokkeerd|niet\s+gereed|blocked", re.IGNORECASE),
            f"Expected explicit 10-week blocking explanation at 9 weeks, got: {badge_text_a!r}",
        )

        # Gate Check B: set weeks = 10 (>= 10), then fail the 40% floor (90/90/90/35 -> avg 76.25%, min 35% < 40%)
        self.fill_number_control(self.page.get_by_test_id("portfolio-weeks-input"), 10)
        for skill, val in (("reading", 90), ("listening", 90), ("speaking", 90), ("writing", 35)):
            self.fill_number_control(self.page.get_by_test_id(f"final-exam-skill-{skill}"), val)

        badge_text_b = badge.inner_text()
        view_text_b = self.page.locator("main").inner_text() if self.page.locator("main").count() > 0 else self.page.locator("body").inner_text()
        self.assertNotRegex(
            badge_text_b,
            re.compile(r"doorstroom\s+behaald|geslaagd|gepromoveerd|passed", re.IGNORECASE),
            f"Progression must stay BLOCKED when one final exam skill is 35% (<40%), got: {badge_text_b!r}",
        )
        self.assertRegex(
            view_text_b,
            re.compile(r"40%|ondergrens|minimum|gezakt|onvoldoende|geblokkeerd|blocked|fail", re.IGNORECASE),
            f"Expected 40% floor block reason for 90/90/90/35, got: {badge_text_b!r}",
        )

        # Gate Check C: fix final exam to inclusive boundary (85/80/75/40 -> avg 70.0%, min 40%)
        for skill, val in (("reading", 85), ("listening", 80), ("speaking", 75), ("writing", 40)):
            self.fill_number_control(self.page.get_by_test_id(f"final-exam-skill-{skill}"), val)

        badge_text_c = badge.inner_text()
        self.assertRegex(
            badge_text_c,
            re.compile(r"doorstroom|geslaagd|gereed|behaald|promot|pass", re.IGNORECASE),
            f"Expected progression unlocked at 10 weeks + 100% portfolio + 85/80/75/40 final exam, got: {badge_text_c!r}",
        )
        self.assertNotRegex(
            badge_text_c,
            re.compile(r"\b(?:geblokkeerd|blocked|niet\s+gereed|niet\s+behaald|onvoldoende|fail)\b", re.IGNORECASE),
            f"Progression badge MUST NOT show blocked/failed on inclusive 40% floor (85/80/75/40), got: {badge_text_c!r}",
        )

        # Certificate print button enabled, invokes cleanly, & `@media print` renders student details
        cert_btn = self.page.get_by_test_id("certificate-print-btn")
        cert_btn.wait_for(state="visible")
        self.assertTrue(cert_btn.is_enabled(), "Expected certificate-print-btn to be enabled once progression unlocks.")
        self.page.evaluate("() => { window.__e2ePrintInvoked = false; window.print = () => { window.__e2ePrintInvoked = true; }; }")
        cert_btn.click()
        self.expect_print_view_clean()
        self.assertIn("Milan de Groot", self.page.locator("body").inner_text())
        self.assert_no_browser_errors()


# ---------------------------------------------------------------------------
# Area 3 — View 2 <-> View 3 Dynamic Level Switching Across A2–C1 (2 tests)
# ---------------------------------------------------------------------------


class TestArea3DynamicLevelSwitching(_Tier3WebappMixin):
    """Pairwise Playwright E2E tests for dynamic level switching and cross-view state retention."""

    def test_07_view2_portfolio_and_view3_selfstudy_level_switching_all_four_levels(self) -> None:
        """Cycle A2, B1, B2, C1 in View 2 (exact 8/7/8/9 items, 0 stale) and View 3 (real vocab/quizzes/audio)."""
        meta = helpers.load_curriculum_meta()
        items_by_level = {
            lvl["id"]: [it["id"] for it in lvl["portfolio_items"]]
            for lvl in meta["levels"]
        }

        # Verify all 4 levels' content JSONs exist so View 3 word checks are strictly data-driven
        vocab_words_by_level: dict[str, set[str]] = {}
        for lvl in helpers.LEVEL_IDS:
            level_data = _require_level_data(self, lvl)
            words_and_nl: set[str] = set()
            for unit in level_data.get("vocabulary_units") or []:
                for entry in unit.get("words") or []:
                    if isinstance(entry, dict):
                        if entry.get("word"):
                            words_and_nl.add(entry["word"].strip().lower())
                        if entry.get("translation_nl"):
                            words_and_nl.add(entry["translation_nl"].strip().lower())
            self.assertGreaterEqual(len(words_and_nl), 150, f"Expected full vocab corpus for {lvl}")
            vocab_words_by_level[lvl] = words_and_nl

        # Enroll 4 students spanning A2, B1, B2, C1 via View 1 Placement
        cohort = (
            ("a2", "Anouk A2", "regulier_b1", 40, 40, 40, 40),
            ("b1", "Bram B1", "regulier_b1", 60, 60, 60, 60),
            ("b2", "Chloé B2", "regulier_b1", 80, 80, 80, 80),
            ("c1", "Dilan C1", "hoog_b2", 80, 80, 80, 80),
        )
        for _, sname, track, r, l, w, s in cohort:
            _, rid = self._add_and_fill_placement_student(sname, track, r, l, w, s)
            self.page.get_by_test_id(f"placement-enroll-{rid}").click()

        # Cycle all 4 students in View 2 Portfolio: exact expected items, ZERO stale items from prior level
        self._ensure_portfolio_view()
        expected_counts = {"a2": 8, "b1": 7, "b2": 8, "c1": 9}
        for lvl, sname, *_ in cohort:
            self.select_dropdown_matching(
                self.page.get_by_test_id("portfolio-student-select"),
                re.escape(sname),
            )
            expected_ids = items_by_level[lvl]
            self.page.get_by_test_id(f"portfolio-item-{expected_ids[0]}").wait_for(state="visible")
            rendered_testids: list[str] = self.page.locator("[data-testid^='portfolio-item-']").evaluate_all(
                "els => els.map(e => e.getAttribute('data-testid'))"
            )
            rendered_ids = [tid[len("portfolio-item-") :] for tid in rendered_testids if tid]
            self.assertEqual(
                len(rendered_ids),
                expected_counts[lvl],
                f"Level '{lvl}' rendered {len(rendered_ids)} portfolio items ({rendered_ids}), expected {expected_counts[lvl]}",
            )
            self.assertEqual(
                set(rendered_ids),
                set(expected_ids),
                f"Stale or missing portfolio items after switching to '{lvl}': got {rendered_ids}, expected {expected_ids}",
            )

        # Jump to View 3 Self-Study and cycle all 4 levels (`a2`, `b1`, `b2`, `c1`)
        self._ensure_selfstudy_view()
        for lvl in helpers.LEVEL_IDS:
            lvl_btn = self.page.get_by_test_id(f"selfstudy-level-{lvl}")
            lvl_btn.wait_for(state="visible")
            lvl_btn.click()

            # 1. Flashcards tab matches real vocabulary from content/{lvl}/vocabulary.json
            self.page.get_by_test_id("selfstudy-tab-flashcards").click()
            flip_btn = self.page.get_by_test_id("flashcard-flip-btn")
            flip_btn.wait_for(state="visible")
            front_text = self.page.locator("main").inner_text().lower() if self.page.locator("main").count() > 0 else self.page.locator("body").inner_text().lower()
            flip_btn.click()
            back_text = self.page.locator("main").inner_text().lower() if self.page.locator("main").count() > 0 else self.page.locator("body").inner_text().lower()
            combined_card_text = front_text + "\n" + back_text
            matched_word = any(
                re.search(rf"\b{re.escape(w)}\b", combined_card_text)
                for w in vocab_words_by_level[lvl]
                if len(w) >= 4
            )
            self.assertTrue(
                matched_word,
                f"View 3 flashcards for '{lvl}' did not display any real vocabulary word from content/{lvl}/vocabulary.json.",
            )

            # 2. Practice quizzes tab loads real questions & submit button
            self.page.get_by_test_id("selfstudy-tab-quizzes").click()
            self.page.get_by_test_id("quiz-submit-btn").wait_for(state="visible")

            # 3. Listening tab loads real player for that level
            self.page.get_by_test_id("selfstudy-tab-listening").click()
            audio_el = self._get_audio_element()
            src = audio_el.evaluate(
                "el => el.currentSrc || el.getAttribute('src') || (el.querySelector('source') ? el.querySelector('source').getAttribute('src') : '')"
            )
            self.assertIn(
                f"/{lvl}/",
                str(src).lower(),
                f"Expected View 3 listening audio src for '{lvl}' to reference /{lvl}/, got: {src!r}",
            )

        self.assert_no_browser_errors()

    def test_08_cross_view_state_preservation_v2_v3_v1_v2(self) -> None:
        """Switching View 1 -> View 2 -> View 3 -> View 1 -> View 2 retains scores, weeks, selection & self-study."""
        _, row_id = self._add_and_fill_placement_student(
            student_name="Youssef El Amrani",
            track_id="regulier_b1",
            reading=62,
            listening=58,
            writing=60,
            speaking=64,
        )
        self._enroll_student_and_select_in_portfolio(row_id=row_id, student_name="Youssef El Amrani")

        # Enter View 2 weeks + portfolio item score
        self.fill_number_control(self.page.get_by_test_id("portfolio-weeks-input"), 7)
        self._complete_portfolio_item_passing("b1_spelling", score=84)

        # Switch to View 3: flip flashcard and submit a practice quiz
        self._ensure_selfstudy_view()
        self.page.get_by_test_id("selfstudy-level-b1").click()
        self.page.get_by_test_id("selfstudy-tab-flashcards").click()
        self.page.get_by_test_id("flashcard-flip-btn").wait_for(state="visible")
        self.page.get_by_test_id("flashcard-flip-btn").click()

        self.page.get_by_test_id("selfstudy-tab-quizzes").click()
        self._answer_visible_quiz_and_submit()

        # Switch back to View 1: placement student row & scores must remain intact
        self.navigate_to("nav-placement")
        row = self.page.get_by_test_id(f"placement-row-{row_id}")
        row.wait_for(state="visible")
        self.assertIn("Youssef El Amrani", row.inner_text() + " " + " ".join(row.locator("input").evaluate_all("els => els.map(e => e.value)")))

        # Switch back to View 2: weeks = 7 and b1_spelling score = 84 must remain intact
        self._ensure_portfolio_view()
        self.select_dropdown_matching(
            self.page.get_by_test_id("portfolio-student-select"),
            re.escape("Youssef El Amrani"),
        )
        weeks_inp = self.page.get_by_test_id("portfolio-weeks-input")
        weeks_val = weeks_inp.evaluate("el => el.tagName === 'INPUT' ? el.value : (el.querySelector('input')?.value || el.textContent)")
        self.assertEqual(str(weeks_val).strip(), "7", f"Weeks value lost after cross-view switch: {weeks_val!r}")

        spelling_card = self.page.get_by_test_id("portfolio-item-b1_spelling")
        spelling_snapshot = spelling_card.inner_text() + " " + " ".join(
            spelling_card.locator("input").evaluate_all("els => els.map(e => e.value)")
        )
        self.assertIn("84", spelling_snapshot, f"Portfolio score 84 lost after cross-view switch: {spelling_snapshot!r}")

        state = self.get_storage_state()
        self.assertIsNotNone(state)
        self.assertIn("Youssef El Amrani", json.dumps(state, ensure_ascii=False))
        self.assert_no_browser_errors()


# ---------------------------------------------------------------------------
# Area 4 — Role Switcher Pairwise Behavior (Docent / Student / SLB) (2 tests)
# ---------------------------------------------------------------------------


class TestArea4RoleSwitcherPairwise(_Tier3WebappMixin):
    """Pairwise Playwright tests for Docent / Student / SLB role perspectives across views."""

    def test_09_role_switcher_slb_read_only_vs_docent_edit_controls(self) -> None:
        """SLB mode enforces read-only View 2 while keeping progression & CSV export; Docent restores full edit."""
        self.switch_role("Docent")
        _, row_id = self._add_and_fill_placement_student(
            student_name="Nadia Vermeulen",
            track_id="regulier_b1",
            reading=65,
            listening=65,
            writing=60,
            speaking=62,
        )
        self._enroll_student_and_select_in_portfolio(row_id=row_id, student_name="Nadia Vermeulen")
        self.fill_number_control(self.page.get_by_test_id("portfolio-weeks-input"), 10)
        self._complete_portfolio_item_passing("b1_spelling", score=78)

        # Verify Docent has active edit controls
        weeks_ctrl = self.page.get_by_test_id("portfolio-weeks-input")
        self.assertTrue(
            weeks_ctrl.evaluate(
                "el => { const i = el.tagName === 'INPUT' ? el : el.querySelector('input'); return !!i && !i.disabled && !i.readOnly; }"
            ),
            "Expected portfolio-weeks-input to be editable in Docent mode.",
        )

        # Switch to SLB mode
        self.switch_role("SLB")

        # SLB retains visibility of progression badge & functional UTF-8 BOM SLB CSV export
        self.page.get_by_test_id("progression-status-badge").wait_for(state="visible")
        csv_export_btn = self.page.get_by_test_id("portfolio-csv-export")
        csv_export_btn.wait_for(state="visible")
        fname, csv_bytes = self.download_and_read_bytes(csv_export_btn)
        self.assertTrue(fname.lower().endswith(".csv"), f"Expected .csv filename for SLB export, got: {fname!r}")
        self.assertTrue(csv_bytes.startswith(b"\xef\xbb\xbf"), "SLB portfolio CSV export must start with UTF-8 BOM.")
        self.assertIn("Nadia Vermeulen", csv_bytes.decode("utf-8-sig"))

        # SLB MUST enforce read-only posture on View 2 editing controls
        weeks_readonly_or_absent = True
        if weeks_ctrl.count() > 0 and weeks_ctrl.first.is_visible():
            weeks_readonly_or_absent = bool(
                weeks_ctrl.first.evaluate(
                    "el => { const i = el.tagName === 'INPUT' ? el : el.querySelector('input'); return !i || i.disabled || i.readOnly; }"
                )
            )
        self.assertTrue(
            weeks_readonly_or_absent,
            "SLB mode MUST keep portfolio-weeks-input read-only, disabled, or non-editable.",
        )

        # No editable score inputs inside portfolio item cards in SLB mode
        editable_item_inputs = self.page.locator("[data-testid^='portfolio-item-'] input").evaluate_all(
            "els => els.filter(e => e.offsetParent !== null && !e.disabled && !e.readOnly).length"
        )
        self.assertEqual(
            editable_item_inputs,
            0,
            f"SLB mode must be read-only on View 2 portfolio, but found {editable_item_inputs} editable inputs.",
        )

        # Rubric save buttons must not allow grading mutations in SLB mode
        rubric_triggers = self.page.locator("[data-testid^='rubric-modal-open-']")
        enabled_rubric_edit_triggers = rubric_triggers.evaluate_all(
            "els => els.filter(e => e.offsetParent !== null && !e.disabled).length"
        )
        if enabled_rubric_edit_triggers > 0:
            # If SLB is allowed to view a rubric in read-only mode, rubric-save-btn MUST be disabled or hidden
            rubric_triggers.first.click()
            save_btn = self.page.get_by_test_id("rubric-save-btn")
            if save_btn.count() > 0 and save_btn.first.is_visible():
                self.assertFalse(
                    save_btn.first.is_enabled(),
                    "SLB mode must not allow saving rubric grades via rubric-save-btn.",
                )
            self.page.keyboard.press("Escape")

        slb_state = self.get_storage_state()
        self.assertIsNotNone(slb_state)
        self.assertEqual(str(slb_state.get("roleMode", "")).lower(), "slb")

        # Switch back to Docent: full editing & override controls must be restored
        self.switch_role("Docent")
        self._ensure_portfolio_view()
        weeks_ctrl.wait_for(state="visible")
        self.assertTrue(
            weeks_ctrl.evaluate(
                "el => { const i = el.tagName === 'INPUT' ? el : el.querySelector('input'); return !!i && !i.disabled && !i.readOnly; }"
            ),
            "Switching back to Docent mode must restore editable portfolio-weeks-input.",
        )
        self.fill_number_control(weeks_ctrl, 11)
        new_val = weeks_ctrl.evaluate(
            "el => el.tagName === 'INPUT' ? el.value : (el.querySelector('input')?.value || '')"
        )
        self.assertEqual(str(new_val).strip(), "11")
        self.assert_no_browser_errors()

    def test_10_role_switcher_student_perspective_and_zero_teacher_leak(self) -> None:
        """Student mode emphasizes View 3 self-study & student view without teacher controls or exam key leakage."""
        self.switch_role("Student")

        # Verify localStorage records student roleMode and survives reload
        state = self.get_storage_state()
        self.assertIsNotNone(state)
        self.assertEqual(str(state.get("roleMode", "")).lower(), "student")

        # View 3 Self-Study MUST work seamlessly in Student mode
        self._ensure_selfstudy_view()
        self.page.get_by_test_id("selfstudy-level-b1").click()
        self.page.get_by_test_id("selfstudy-tab-flashcards").click()
        flip_btn = self.page.get_by_test_id("flashcard-flip-btn")
        flip_btn.wait_for(state="visible")
        flip_btn.click()

        self.page.get_by_test_id("selfstudy-tab-quizzes").click()
        self._answer_visible_quiz_and_submit()

        # Scan rendered View 3 DOM for zero confidential teacher markers
        v3_text = self.page.locator("body").inner_text()
        self.assertEqual(
            helpers.scan_student_confidentiality(v3_text),
            [],
            "Confidential teacher markers appeared in Student View 3 DOM.",
        )

        # Teacher-only placement override controls MUST NOT be editable in Student mode
        nav_placement = self.page.get_by_test_id("nav-placement")
        if nav_placement.count() > 0 and nav_placement.first.is_visible():
            nav_placement.first.click()
            override_ctrls = self.page.locator("[data-testid^='placement-override-']").evaluate_all(
                """els => els.flatMap(el =>
                    el.matches('select,input,button,textarea')
                        ? [el]
                        : Array.from(el.querySelectorAll('select,input,button,textarea'))
                ).filter(c => c.offsetParent !== null && !c.disabled && !c.readOnly).length"""
            )
            self.assertEqual(
                override_ctrls,
                0,
                "Student mode must not expose active teacher placement-override controls.",
            )

        # If Student can open View 2 own portfolio, verify zero editable teacher override/rubric-save controls & zero leaks
        nav_portfolio = self.page.get_by_test_id("nav-portfolio")
        if nav_portfolio.count() > 0 and nav_portfolio.first.is_visible():
            nav_portfolio.first.click()
            v2_text = self.page.locator("body").inner_text()
            self.assertEqual(
                helpers.scan_student_confidentiality(v2_text),
                [],
                "Confidential teacher markers appeared in Student View 2 DOM.",
            )
            editable_final_inputs = self.page.locator("[data-testid^='final-exam-skill-'] input, input[data-testid^='final-exam-skill-']").evaluate_all(
                "els => els.filter(e => e.offsetParent !== null && !e.disabled && !e.readOnly).length"
            )
            self.assertEqual(
                editable_final_inputs,
                0,
                "Student mode must not allow students to edit their own Final Exam scores.",
            )
            student_rubric_save = self.page.get_by_test_id("rubric-save-btn")
            if student_rubric_save.count() > 0 and student_rubric_save.first.is_visible():
                self.assertFalse(
                    student_rubric_save.first.is_enabled(),
                    "Student mode must not expose enabled rubric-save-btn controls.",
                )

        # Verify zero B1 final exam answer explanations leak into Student UI when B1 content is present
        b1_data = _require_level_data(self, "b1")
        combined_student_dom = _norm_ws(v3_text + "\n" + self.page.locator("body").inner_text())
        for passage in ((b1_data.get("final_test") or {}).get("reading") or {}).get("passages") or []:
            for q in (passage.get("questions") or [])[:2]:
                expl = _norm_ws(str(q.get("explanation", "")))[:35]
                if len(expl) >= 35:
                    self.assertNotIn(
                        expl,
                        combined_student_dom,
                        f"Confidential B1 final exam explanation leaked in Student mode ({q.get('id')}).",
                    )

        # Reload preserves Student roleMode cleanly
        self.page.reload(wait_until="networkidle")
        reloaded_state = self.get_storage_state()
        self.assertIsNotNone(reloaded_state)
        self.assertEqual(str(reloaded_state.get("roleMode", "")).lower(), "student")
        self.assert_no_browser_errors()


# ---------------------------------------------------------------------------
# Area 5 — localStorage Reload + JSON Backup/Restore + Demo Cohort Loader (3 tests)
# ---------------------------------------------------------------------------


class TestArea5PersistenceBackupAndDemo(_Tier3WebappMixin):
    """Pairwise persistence, disaster-recovery backup/restore, and demo-cohort workflow tests."""

    def test_11_localstorage_full_three_view_reload_persistence(self) -> None:
        """Custom data entered across Views 1, 2, and 3 persists identically in localStorage across reload."""
        # View 1: placement scores + override + enroll
        row, row_id = self._add_and_fill_placement_student(
            student_name="Lotte de Vries",
            track_id="regulier_b1",
            reading=70,
            listening=70,
            writing=69,
            speaking=70,
        )
        self._apply_placement_override(row, row_id, target_level="B2", note="Overleg SLB akkoord.")
        self._enroll_student_and_select_in_portfolio(row_id=row_id, student_name="Lotte de Vries")

        # View 2: weeks + portfolio score + final exam reading score
        self.fill_number_control(self.page.get_by_test_id("portfolio-weeks-input"), 11)
        self._complete_portfolio_item_passing("b2_formal_writing", score=86)
        self.fill_number_control(self.page.get_by_test_id("final-exam-skill-reading"), 82)

        # View 3: flashcards + quiz submission
        self._ensure_selfstudy_view()
        self.page.get_by_test_id("selfstudy-level-b1").click()
        self.page.get_by_test_id("selfstudy-tab-flashcards").click()
        self.page.get_by_test_id("flashcard-flip-btn").click()
        mastery_btn = self.page.locator("button").filter(
            has_text=re.compile(r"ken ik|beheers|geleerd|mastered|known|got it", re.IGNORECASE)
        )
        if mastery_btn.count() > 0 and mastery_btn.first.is_visible():
            mastery_btn.first.click()
        self.page.get_by_test_id("selfstudy-tab-quizzes").click()
        self._answer_visible_quiz_and_submit()

        before_state = self.get_storage_state()
        self.assertIsNotNone(before_state, f"Missing {helpers.LOCAL_STORAGE_KEY} before reload.")
        self.assertEqual(before_state.get("version"), 1)
        before_blob = json.dumps(before_state, ensure_ascii=False)
        self.assertIn("Lotte de Vries", before_blob)

        # Reload browser page and verify full restoration across all 3 views
        self.page.reload(wait_until="networkidle")

        after_state = self.get_storage_state()
        self.assertEqual(
            after_state,
            before_state,
            "State in engels_op_niveau_state_v1 mutated or lost fields across page.reload().",
        )

        # Verify View 1 restored
        self._ensure_placement_view()
        reloaded_row = self.page.get_by_test_id(f"placement-row-{row_id}")
        reloaded_row.wait_for(state="visible")
        row_snapshot = reloaded_row.inner_text() + " " + " ".join(
            reloaded_row.locator("input").evaluate_all("els => els.map(e => e.value)")
        )
        self.assertIn("Lotte de Vries", row_snapshot)

        # Verify View 2 restored
        self._ensure_portfolio_view()
        self.select_dropdown_matching(
            self.page.get_by_test_id("portfolio-student-select"),
            re.escape("Lotte de Vries"),
        )
        weeks_val = self.page.get_by_test_id("portfolio-weeks-input").evaluate(
            "el => el.tagName === 'INPUT' ? el.value : (el.querySelector('input')?.value || el.textContent)"
        )
        self.assertEqual(str(weeks_val).strip(), "11")
        fw_card = self.page.get_by_test_id("portfolio-item-b2_formal_writing")
        fw_snapshot = fw_card.inner_text() + " " + " ".join(
            fw_card.locator("input").evaluate_all("els => els.map(e => e.value)")
        )
        self.assertIn("86", fw_snapshot)
        reading_val = self.page.get_by_test_id("final-exam-skill-reading").evaluate(
            "el => el.tagName === 'INPUT' ? el.value : (el.querySelector('input')?.value || el.textContent)"
        )
        self.assertEqual(str(reading_val).strip(), "82")

        # Verify View 3 still loads cleanly after reload
        self._ensure_selfstudy_view()
        self.page.get_by_test_id("selfstudy-level-b1").click()
        self.assert_no_browser_errors()

    def test_12_json_backup_export_clear_and_restore_round_trip(self) -> None:
        """Export JSON backup -> clear localStorage + reload -> restore JSON backup -> verify Views 1–3 restored."""
        # Populate state across Views 1, 2, 3
        _, row_id = self._add_and_fill_placement_student(
            student_name="Daan Bakker",
            track_id="regulier_b1",
            reading=75,
            listening=72,
            writing=74,
            speaking=71,
        )
        self._enroll_student_and_select_in_portfolio(row_id=row_id, student_name="Daan Bakker")
        self.fill_number_control(self.page.get_by_test_id("portfolio-weeks-input"), 12)
        self._complete_portfolio_item_passing("b2_formal_writing", score=88)

        self._ensure_selfstudy_view()
        self.page.get_by_test_id("selfstudy-level-b1").click()
        self.page.get_by_test_id("selfstudy-tab-quizzes").click()
        self._answer_visible_quiz_and_submit()

        # Find JSON backup export trigger (open settings/backup menu if collapsed)
        backup_btn = self._locate_json_backup_export_control()
        self.assertIsNotNone(
            backup_btn,
            "Could not locate JSON backup export button in webapp shell (required by PROJECT.md Feature #16).",
        )
        fname, raw_bytes = self.download_and_read_bytes(backup_btn)
        self.assertTrue(fname.lower().endswith(".json"), f"Expected .json backup filename, got: {fname!r}")
        backup_payload = json.loads(raw_bytes.decode("utf-8-sig"))
        self.assertIsInstance(backup_payload, dict)
        self.assertIn("Daan Bakker", json.dumps(backup_payload, ensure_ascii=False))

        # Wipe localStorage completely and reload
        self.page.evaluate("() => window.localStorage.clear()")
        self.page.reload(wait_until="networkidle")
        cleared_state = self.get_storage_state()
        if cleared_state is not None:
            self.assertNotIn(
                "Daan Bakker",
                json.dumps(cleared_state, ensure_ascii=False),
                "Student data should be absent after localStorage.clear() + reload.",
            )

        # Restore backup JSON file via UI restore/import control and await async FileReader persistence
        with tempfile.TemporaryDirectory(prefix="e2e_backup_") as tmp:
            backup_file = Path(tmp) / (fname or "backup.json")
            backup_file.write_bytes(raw_bytes)
            self._restore_json_backup_file(backup_file)
            self.page.wait_for_function(
                "([k, marker]) => (window.localStorage.getItem(k) || '').includes(marker)",
                arg=[helpers.LOCAL_STORAGE_KEY, "Daan Bakker"],
                timeout=5_000,
            )

        # Verify restored localStorage and rendered DOM across Views 1 & 2
        restored_state = self.get_storage_state()
        self.assertIsNotNone(restored_state, "Expected localStorage repopulated after JSON backup restore.")
        self.assertIn("Daan Bakker", json.dumps(restored_state, ensure_ascii=False))

        self._ensure_placement_view()
        body_v1 = self.page.locator("body").inner_text() + " " + " ".join(
            self.page.locator("input").evaluate_all("els => els.map(e => e.value)")
        )
        self.assertIn("Daan Bakker", body_v1, "Daan Bakker not restored in View 1 after JSON backup import.")

        self._ensure_portfolio_view()
        self.select_dropdown_matching(
            self.page.get_by_test_id("portfolio-student-select"),
            re.escape("Daan Bakker"),
        )
        weeks_val = self.page.get_by_test_id("portfolio-weeks-input").evaluate(
            "el => el.tagName === 'INPUT' ? el.value : (el.querySelector('input')?.value || el.textContent)"
        )
        self.assertEqual(str(weeks_val).strip(), "12", f"Expected 12 weeks restored, got: {weeks_val!r}")
        fw_card = self.page.get_by_test_id("portfolio-item-b2_formal_writing")
        fw_snapshot = fw_card.inner_text() + " " + " ".join(
            fw_card.locator("input").evaluate_all("els => els.map(e => e.value)")
        )
        self.assertIn("88", fw_snapshot, f"Expected portfolio score 88 restored, got: {fw_snapshot!r}")
        self.assert_no_browser_errors()

    def test_13_demo_cohort_loader_populates_views_and_persists(self) -> None:
        """Demo cohort loader populates realistic students across View 1 & View 2 and persists across reload."""
        demo_btn = self._locate_demo_cohort_button()
        self.assertIsNotNone(
            demo_btn,
            "Could not locate sample demo cohort loader button (required by PROJECT.md Feature #16).",
        )
        demo_btn.click()

        # Verify View 1 placement rows populated (>= 2 students)
        self._ensure_placement_view()
        self.page.wait_for_function(
            "() => document.querySelectorAll(\"[data-testid^='placement-row-']\").length >= 2",
            timeout=5_000,
        )
        row_count = self.page.locator("[data-testid^='placement-row-']").count()
        self.assertGreaterEqual(row_count, 2, f"Expected >= 2 demo placement students, got {row_count}.")

        # Verify View 2 portfolio student selector populated & renders progression badge
        self._ensure_portfolio_view()
        options = self.page.get_by_test_id("portfolio-student-select").evaluate(
            """el => {
                const s = el.tagName === 'SELECT' ? el : el.querySelector('select');
                return s ? Array.from(s.options).filter(o => o.value).map(o => o.textContent.trim()) : [];
            }"""
        )
        self.assertGreaterEqual(
            len(options),
            2,
            f"Expected >= 2 demo students in View 2 portfolio-student-select, got: {options}",
        )
        self.page.get_by_test_id("progression-status-badge").wait_for(state="visible")

        # Verify persistence in localStorage across reload
        before_demo = self.get_storage_state()
        self.assertIsNotNone(before_demo)
        self.page.reload(wait_until="networkidle")
        after_demo = self.get_storage_state()
        self.assertEqual(after_demo, before_demo, "Demo cohort state failed to persist across reload.")
        self.assert_no_browser_errors()

    def _open_backup_or_tools_menu_if_present(self) -> None:
        """Expand a header backup/data/settings menu if backup controls are tucked in a dropdown."""
        menu_btn = self.page.locator("header button, nav button").filter(
            has_text=re.compile(r"backup|beheer|data|gegevens|instellingen|settings|menu", re.IGNORECASE)
        )
        if menu_btn.count() > 0 and menu_btn.first.is_visible():
            menu_btn.first.click()

    def _locate_json_backup_export_control(self) -> Any | None:
        """Locate the JSON backup download trigger via semantic testid or accessible label."""
        candidates = [
            self.page.locator("[data-testid*='backup'][data-testid*='export'], [data-testid*='json'][data-testid*='export']"),
            self.page.locator("button, a").filter(
                has_text=re.compile(
                    r"(?:backup|back-up|json).*(?:export|download|opslaan|maken)|(?:export|download|opslaan).*(?:backup|back-up|json)",
                    re.IGNORECASE,
                )
            ),
            self.page.locator("button, a").filter(has_text=re.compile(r"^\s*(?:json\s+)?back-?up\s*$", re.IGNORECASE)),
        ]
        for loc in candidates:
            if loc.count() > 0 and loc.first.is_visible():
                return loc.first
        self._open_backup_or_tools_menu_if_present()
        for loc in candidates:
            if loc.count() > 0 and loc.first.is_visible():
                return loc.first
        return None

    def _restore_json_backup_file(self, backup_file: Path) -> None:
        """Upload a JSON backup file via the UI's JSON restore/import control."""
        # Try direct <input type="file"> accepting JSON first
        json_inputs = self.page.locator(
            "input[type='file'][accept*='json' i], "
            "input[type='file'][data-testid*='backup' i], "
            "input[type='file'][data-testid*='restore' i], "
            "input[type='file'][data-testid*='json' i]"
        )
        if json_inputs.count() == 0:
            self._open_backup_or_tools_menu_if_present()
            json_inputs = self.page.locator(
                "input[type='file'][accept*='json' i], "
                "input[type='file'][data-testid*='backup' i], "
                "input[type='file'][data-testid*='restore' i], "
                "input[type='file'][data-testid*='json' i]"
            )
        if json_inputs.count() > 0:
            json_inputs.first.set_input_files(str(backup_file))
            return

        # Otherwise click a visible restore/import JSON button triggering a file chooser
        restore_btn = self.page.locator("button, label").filter(
            has_text=re.compile(r"(?:herstel|restore|importeer|import).*(?:backup|back-up|json)|(?:backup|back-up|json).*(?:herstel|restore|import)", re.IGNORECASE)
        )
        if restore_btn.count() == 0:
            self._open_backup_or_tools_menu_if_present()
        self.assertGreater(
            restore_btn.count(),
            0,
            "Could not locate JSON backup restore/import control (required by PROJECT.md Feature #16).",
        )
        with self.page.expect_file_chooser() as fc_info:
            restore_btn.first.click()
        fc_info.value.set_files(str(backup_file))

    def _locate_demo_cohort_button(self) -> Any | None:
        """Locate the sample demo cohort loader button across header or View 1."""
        self._ensure_placement_view()
        candidates = [
            self.page.locator("[data-testid*='demo' i]"),
            self.page.locator("button").filter(
                has_text=re.compile(r"demo|voorbeeld(?:klas|cohort|groep|data)?|sample\s+cohort", re.IGNORECASE)
            ),
        ]
        for loc in candidates:
            if loc.count() > 0 and loc.first.is_visible():
                return loc.first
        self._open_backup_or_tools_menu_if_present()
        for loc in candidates:
            if loc.count() > 0 and loc.first.is_visible():
                return loc.first
        return None


# ---------------------------------------------------------------------------
# Area 6 — Practice MP3 Real Chromium Playback + Listening Quiz + Transcript (2 tests)
# ---------------------------------------------------------------------------


class TestArea6ListeningAudioQuizAndTranscript(_Tier3WebappMixin):
    """Pairwise Playwright tests combining served practice MP3 decoding, listening quiz, and transcript gate."""

    def test_14_practice_mp3_real_chromium_decode_and_playback_rate(self) -> None:
        """Real practice MP3 decodes cleanly in Chromium (`readyState>=1`, `duration>10s`), supports speed toggle, and exam MP3s return 404."""
        b1_data = _require_level_data(self, "b1")
        b1_practice_files = {
            t["audio_filename"]
            for t in (b1_data.get("listening_tracks") or [])
            if t.get("student_self_study") is True
        }
        b1_exam_files = [
            t["audio_filename"]
            for t in (b1_data.get("listening_tracks") or [])
            if t.get("student_self_study") is not True
        ]
        self.assertTrue(b1_practice_files, "Expected >= 1 B1 student_self_study practice track.")
        self.assertTrue(b1_exam_files, "Expected >= 1 B1 confidential exam track.")

        # Navigate to View 3 -> B1 -> Listening tab
        self._ensure_selfstudy_view()
        self.page.get_by_test_id("selfstudy-level-b1").click()
        self.page.get_by_test_id("selfstudy-tab-listening").click()

        audio_el = self._get_audio_element()
        state = self._wait_for_audio_decoded(audio_el)

        self.assertIsNone(state["error"], f"Chromium audio decode error on B1 practice track: {state}")
        self.assertGreaterEqual(state["readyState"], 1, f"Expected audio readyState >= 1, got: {state}")
        self.assertGreater(state["duration"], 10.0, f"Expected practice MP3 duration > 10s, got: {state}")

        resolved_src = state["currentSrc"] or state["src"]
        matched_fname = Path(resolved_src.split("?", 1)[0]).name
        self.assertIn(
            matched_fname,
            b1_practice_files,
            f"Loaded B1 audio {resolved_src!r} is not a declared student_self_study practice track: {sorted(b1_practice_files)}",
        )

        # Pairwise security check: confidential exam MP3 MUST return HTTP 404 from the served webapp
        exam_url = f"{self.base_url}/audio/b1/{b1_exam_files[0]}"
        with self.assertRaises(urllib.error.HTTPError) as err_ctx:
            urllib.request.urlopen(exam_url, timeout=5)
        self.assertEqual(
            err_ctx.exception.code,
            404,
            f"Confidential exam MP3 {exam_url} must return HTTP 404, got {err_ctx.exception.code}",
        )

        # Playback rate toggle (0.85x / 1.0x) if present in View 3 listening controls
        slow_btn = self.page.locator("button").filter(has_text=re.compile(r"0[.,]85\s*x?", re.IGNORECASE))
        if slow_btn.count() > 0 and slow_btn.first.is_visible():
            slow_btn.first.click()
            slow_rate = float(audio_el.evaluate("el => el.playbackRate"))
            self.assertAlmostEqual(
                slow_rate,
                0.85,
                places=2,
                msg=f"Clicking 0.85x toggle did not update audio.playbackRate (got {slow_rate})",
            )
            normal_btn = self.page.locator("button").filter(has_text=re.compile(r"\b1(?:[.,]0)?\s*x\b", re.IGNORECASE))
            if normal_btn.count() > 0 and normal_btn.first.is_visible():
                normal_btn.first.click()
                normal_rate = float(audio_el.evaluate("el => el.playbackRate"))
                self.assertAlmostEqual(
                    normal_rate,
                    1.0,
                    places=2,
                    msg=f"Clicking 1.0x toggle did not restore audio.playbackRate (got {normal_rate})",
                )

        # Also verify A2 practice track decodes cleanly when switching levels
        self.page.get_by_test_id("selfstudy-level-a2").click()
        self.page.get_by_test_id("selfstudy-tab-listening").click()
        a2_audio = self._get_audio_element()
        a2_state = self._wait_for_audio_decoded(a2_audio)
        self.assertIsNone(a2_state["error"], f"Chromium audio decode error on A2 practice track: {a2_state}")
        self.assertGreaterEqual(a2_state["readyState"], 1)
        self.assertGreater(a2_state["duration"], 10.0)
        self.assert_no_browser_errors()

    def test_15_listening_quiz_submit_feedback_and_post_submit_transcript_reveal(self) -> None:
        """Transcript is hidden/gated BEFORE listening quiz submission and reveals real dialogue AFTER submit."""
        b1_data = _require_level_data(self, "b1")
        tracks_by_filename = {
            t["audio_filename"]: t
            for t in (b1_data.get("listening_tracks") or [])
            if t.get("student_self_study") is True
        }
        self.assertTrue(tracks_by_filename, "No B1 student_self_study tracks found in content/b1/listening_tracks.json.")

        self._ensure_selfstudy_view()
        self.page.get_by_test_id("selfstudy-level-b1").click()
        self.page.get_by_test_id("selfstudy-tab-listening").click()

        audio_el = self._get_audio_element()
        audio_state = self._wait_for_audio_decoded(audio_el)
        active_fname = Path((audio_state["currentSrc"] or audio_state["src"]).split("?", 1)[0]).name
        self.assertIn(
            active_fname,
            tracks_by_filename,
            f"Active listening audio {active_fname!r} does not match any B1 self-study track.",
        )
        active_track = tracks_by_filename[active_fname]

        # Select a distinctive dialogue snippet (>= 25 chars) from the active track's ground-truth script
        dialogue_turns = [
            _norm_ws(str(turn.get("text", "")))
            for turn in (active_track.get("dialogue") or [])
            if len(_norm_ws(str(turn.get("text", "")))) >= 25
        ]
        self.assertTrue(
            dialogue_turns,
            f"Expected >= 1 substantial dialogue turn (>= 25 chars) in {active_fname}.",
        )
        probe_snippet = dialogue_turns[0][:35]

        # 1. Pre-Submit Gate: transcript dialogue MUST NOT be visible prior to quiz submission
        pre_submit_body = _norm_ws(self.page.locator("body").inner_text())
        self.assertNotIn(
            probe_snippet.lower(),
            pre_submit_body.lower(),
            f"Listening transcript leaked BEFORE quiz submission: found {probe_snippet!r}",
        )
        toggle = self.page.get_by_test_id("listening-transcript-toggle")
        if toggle.count() > 0 and toggle.first.is_visible() and toggle.first.is_enabled():
            # Even if toggle is rendered early, clicking it before submit must NOT reveal the transcript
            toggle.first.click()
            after_premature_click = _norm_ws(self.page.locator("body").inner_text())
            self.assertNotIn(
                probe_snippet.lower(),
                after_premature_click.lower(),
                "Transcript toggle revealed dialogue BEFORE listening quiz was submitted.",
            )

        # 2. Answer listening quiz & click `quiz-submit-btn`
        quiz_container = self._answer_visible_quiz_and_submit()

        # 3. Verify instant score / feedback renders
        post_submit_text = quiz_container.inner_text()
        self.assertRegex(
            post_submit_text,
            re.compile(r"\d+\s*%|\d+\s*/\s*\d+|score|uitslag|feedback|uitleg|goed|juist|correct", re.IGNORECASE),
            f"Expected instant listening quiz score/feedback after submit, got: {post_submit_text[:400]!r}",
        )

        # 4. Click `listening-transcript-toggle` and verify real dialogue text becomes visible
        toggle.wait_for(state="visible")
        self.assertTrue(toggle.is_enabled(), "listening-transcript-toggle should be enabled after quiz submission.")
        toggle.click()

        revealed_body = _norm_ws(self.page.locator("body").inner_text())
        self.assertIn(
            probe_snippet.lower(),
            revealed_body.lower(),
            f"Expected real dialogue snippet {probe_snippet!r} from {active_fname} to be visible after clicking listening-transcript-toggle.",
        )

        # Verify at least one non-Narrator speaker or second turn also appears
        if len(dialogue_turns) > 1:
            second_probe = dialogue_turns[-1][:30]
            self.assertIn(
                second_probe.lower(),
                revealed_body.lower(),
                f"Expected later dialogue turn {second_probe!r} in revealed transcript for {active_fname}.",
            )

        self.assert_no_browser_errors()


if __name__ == "__main__":
    unittest.main()

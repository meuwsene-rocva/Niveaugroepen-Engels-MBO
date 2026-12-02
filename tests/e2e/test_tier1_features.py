"""Tier 1 — Feature Coverage opaque-box E2E tests for Engels op Niveau.

Derived strictly from ORIGINAL_REQUEST.md, PROJECT.md, TEST_INFRA.md,
content/curriculum_meta.json, and Phase 1 exploration blueprints.

Strict architectural invariants:
- ZERO imports from `scripts/` or `app/src/`.
- ZERO skipped tests or dummy assertions.
- Missing M2–M6 deliverables fail with clean, actionable AssertionError messages.
- Domains 1 & 2 validate the committed Milestone 1 baseline immediately.
"""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any
import unittest
import urllib.request

import jsonschema.validators

from tests.e2e import helpers


# ---------------------------------------------------------------------------
# Local Opaque-Box Helper Utilities (Zero Coupling to scripts/ or app/src/)
# ---------------------------------------------------------------------------


def _normalize_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _level_build_hint(level_id: str) -> str:
    milestone_map = {
        "a2": "Milestone 4 (Niveau A2 Starters)",
        "b1": "Milestone 2B (Niveau B1 Apprentice)",
        "b2": "Milestone 5 (Niveau B2 Mastery)",
        "c1": "Milestone 6 (Niveau C1 Perfectionist)",
    }
    return milestone_map.get(level_id, f"level '{level_id}'")


def _require_level_data(case: unittest.TestCase, level_id: str) -> dict[str, Any]:
    """Load merged modular level data or fail cleanly with an actionable AssertionError."""
    level_dir = helpers.CONTENT_DIR / level_id
    if not level_dir.is_dir():
        case.fail(
            f"Missing level content directory {level_dir.relative_to(helpers.REPO_ROOT)}. "
            f"Complete {_level_build_hint(level_id)} with all 9 modular JSON files first."
        )
    try:
        return helpers.load_level_data(level_id)
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        case.fail(
            f"Could not load level '{level_id}' content ({_level_build_hint(level_id)}): {exc}"
        )


def _require_file(case: unittest.TestCase, path: Path, hint: str) -> Path:
    """Assert that a required deliverable file exists on disk with actionable diagnostics."""
    if not path.is_file():
        rel = path.relative_to(helpers.REPO_ROOT) if path.is_relative_to(helpers.REPO_ROOT) else path
        case.fail(f"Missing expected deliverable: {rel}. {hint}")
    return path


def _inspect_pdf_or_fail(case: unittest.TestCase, path: Path, hint: str) -> dict[str, Any]:
    _require_file(case, path, hint)
    try:
        return helpers.inspect_pdf(path)
    except (FileNotFoundError, RuntimeError, ValueError) as exc:
        case.fail(f"PDF inspection failed for {path.name}: {exc}")


def _inspect_docx_or_fail(case: unittest.TestCase, path: Path, hint: str) -> dict[str, Any]:
    _require_file(case, path, hint)
    try:
        return helpers.inspect_docx(path)
    except Exception as exc:  # noqa: BLE001
        case.fail(f"DOCX inspection failed for {path.name}: {exc}")


def _inspect_mp3_or_fail(case: unittest.TestCase, path: Path, hint: str) -> dict[str, Any]:
    _require_file(case, path, hint)
    try:
        return helpers.inspect_mp3(path)
    except (FileNotFoundError, RuntimeError, ValueError, json.JSONDecodeError) as exc:
        case.fail(f"MP3 ffprobe inspection failed for {path.name}: {exc}")


def _inspect_imscc_or_fail(case: unittest.TestCase, path: Path, hint: str) -> dict[str, Any]:
    _require_file(case, path, hint)
    try:
        return helpers.inspect_imscc(path)
    except Exception as exc:  # noqa: BLE001
        case.fail(f"Canvas IMSCC inspection failed for {path.name}: {exc}")


def _collect_complete_level_questions(level_data: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """Collect all level questions via helpers.collect_all_level_questions() (schema v2 complete)."""
    return helpers.collect_all_level_questions(level_data)


def _check_question_contract(case: unittest.TestCase, loc: str, q: dict[str, Any]) -> None:
    """Validate shared opaque-box Question contract (PROJECT.md §1)."""
    qtype = q.get("type")
    case.assertIn(
        qtype,
        {"mcq", "true_false", "fill_blank", "short_answer"},
        f"{loc}: invalid question type {qtype!r}",
    )
    points = q.get("points")
    case.assertIsInstance(points, int, f"{loc}: points must be int, got {points!r}")
    case.assertGreaterEqual(points, 1, f"{loc}: points must be >= 1")
    case.assertTrue(str(q.get("prompt", "")).strip(), f"{loc}: empty prompt")
    case.assertTrue(str(q.get("explanation", "")).strip(), f"{loc}: empty explanation")
    answer = str(q.get("answer", "")).strip()
    case.assertTrue(answer, f"{loc}: empty answer")

    if qtype == "mcq":
        options = q.get("options") or []
        case.assertGreaterEqual(len(options), 3, f"{loc}: MCQ requires >= 3 options")
        prefixes: set[str] = set()
        for opt in options:
            m = re.match(r"^\s*([A-Z])\.", str(opt))
            case.assertIsNotNone(m, f"{loc}: MCQ option missing letter prefix 'A. ...': {opt!r}")
            assert m is not None
            prefixes.add(m.group(1))
        case.assertIn(
            answer,
            prefixes,
            f"{loc}: MCQ answer {answer!r} does not match option prefixes {sorted(prefixes)}",
        )
    elif qtype == "true_false":
        options = q.get("options") or []
        case.assertEqual(options, ["True", "False"], f"{loc}: TF options must be ['True', 'False']")
        case.assertIn(answer, {"True", "False"}, f"{loc}: TF answer must be 'True' or 'False'")
    elif qtype == "fill_blank":
        accepted = q.get("accepted_answers")
        if accepted is not None:
            case.assertIsInstance(accepted, list, f"{loc}: accepted_answers must be a list")
            for alt in accepted:
                case.assertTrue(str(alt).strip(), f"{loc}: empty entry in accepted_answers")


def _check_rubric_100p_contract(
    case: unittest.TestCase,
    label: str,
    rubric: dict[str, Any],
    *,
    exact_band2_70: bool = False,
) -> None:
    """Validate 100-point rubric invariant (sum=100, descending bands, top==max, bottom==0)."""
    case.assertEqual(rubric.get("total_points"), 100, f"{label}: total_points must be 100")
    criteria = rubric.get("criteria") or []
    case.assertGreaterEqual(len(criteria), 2, f"{label}: rubric must have >= 2 criteria")
    total_max = sum(int(c["max_points"]) for c in criteria)
    case.assertEqual(total_max, 100, f"{label}: criterion max_points sum to {total_max}, expected 100")

    band2_sum = 0
    all_have_band2 = True
    for cidx, crit in enumerate(criteria):
        cmax = int(crit["max_points"])
        bands = crit.get("bands") or []
        case.assertGreaterEqual(len(bands), 2, f"{label}.criteria[{cidx}]: needs >= 2 bands")
        pts = [int(b["points"]) for b in bands]
        case.assertEqual(
            pts[0],
            cmax,
            f"{label}.criteria[{cidx}]: top band {pts[0]} != max_points {cmax}",
        )
        case.assertEqual(
            pts[-1],
            0,
            f"{label}.criteria[{cidx}]: bottom band {pts[-1]} != 0",
        )
        case.assertEqual(
            pts,
            sorted(pts, reverse=True),
            f"{label}.criteria[{cidx}]: bands not strictly descending: {pts}",
        )
        case.assertEqual(
            len(set(pts)),
            len(pts),
            f"{label}.criteria[{cidx}]: duplicate band point values: {pts}",
        )
        if len(pts) >= 3:
            band2_sum += pts[1]
        else:
            all_have_band2 = False

    if exact_band2_70:
        case.assertTrue(all_have_band2, f"{label}: expected >= 3 bands per criterion for 70p Band 2 check")
        case.assertEqual(band2_sum, 70, f"{label}: Band 2 pass sum is {band2_sum}, expected 70")
    elif all_have_band2:
        case.assertTrue(
            65 <= band2_sum <= 75,
            f"{label}: Band 2 pass sum is {band2_sum}, expected ~70 (within 65..75)",
        )


def _portfolio_core_title(title: str) -> str:
    """Extract stable core label from a curriculum_meta.json portfolio_items[].title."""
    return title.split("(", 1)[0].split(":", 1)[0].strip()


# ---------------------------------------------------------------------------
# Domain 1 — Repo Hygiene, Dual Licensing & Deel 0 (6 tests, M1 baseline)
# ---------------------------------------------------------------------------


class TestDomain1RepoHygieneAndDeel0(unittest.TestCase):
    """Feature #1 & Milestone 1 baseline: licenses, .gitignore, curriculum_meta.json, Deel 0."""

    def test_dual_license_files_cc_by_sa_and_mit(self) -> None:
        content_path = _require_file(
            self,
            helpers.REPO_ROOT / "LICENSE-CONTENT.md",
            "Restore dual-license CC BY-SA 4.0 content license file.",
        )
        code_path = _require_file(
            self,
            helpers.REPO_ROOT / "LICENSE-CODE.md",
            "Restore dual-license MIT code license file.",
        )

        content_text = content_path.read_text(encoding="utf-8")
        self.assertIn("# Licentie Lesmateriaal — CC BY-SA 4.0", content_text)
        self.assertIn("Creative Commons Naamsvermelding-GelijkDelen 4.0 Internationaal (CC BY-SA 4.0)", content_text)
        self.assertIn("https://creativecommons.org/licenses/by-sa/4.0", content_text)
        self.assertIn("content/", content_text)
        self.assertIn("dist/", content_text)
        self.assertIn("## Wat mag je doen?", content_text)
        self.assertIn("## Onder welke voorwaarden?", content_text)
        self.assertEqual(helpers.scan_text_for_copyright(content_text, "LICENSE-CONTENT.md"), [])

        code_text = code_path.read_text(encoding="utf-8")
        self.assertIn("# MIT License", code_text)
        self.assertIn("Engels op Niveau", code_text)
        self.assertIn("Permission is hereby granted, free of charge", code_text)
        self.assertIn('THE SOFTWARE IS PROVIDED "AS IS"', code_text)
        self.assertEqual(helpers.scan_text_for_copyright(code_text, "LICENSE-CODE.md"), [])

    def test_gitignore_rules_protect_agents_generated_data_and_large_binaries(self) -> None:
        gitignore_path = _require_file(
            self,
            helpers.REPO_ROOT / ".gitignore",
            "Repository .gitignore is required (PROJECT.md Feature #1).",
        )
        raw_lines = [
            line.strip()
            for line in gitignore_path.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
        entries = set(raw_lines)
        required_ignores = (
            ".agents/",
            "app/src/data/generated/",
            "app/public/audio/",
            "dist/audio/",
            "dist/canvas/",
            "app/node_modules/",
            "app/dist/",
        )
        for rule in required_ignores:
            self.assertIn(
                rule,
                entries,
                f"Expected .gitignore to contain '{rule}'. Found entries: {sorted(entries)}",
            )
        self.assertNotIn(
            "dist/docs/",
            entries,
            "dist/docs/ must remain git-tracked for print-ready PDF/DOCX bundles.",
        )

    def test_curriculum_meta_global_rules_tracks_web_exams_and_four_levels(self) -> None:
        meta = helpers.load_curriculum_meta()

        pkg = meta["package"]
        self.assertEqual(pkg["title"], "Engels op Niveau")
        self.assertEqual(pkg["license_content"], "CC BY-SA 4.0")
        self.assertEqual(pkg["license_code"], "MIT")
        self.assertIn("MBO-breed", pkg["target_audience"])

        rules = meta["rules"]
        self.assertEqual(rules["portfolio_pass_pct"], 70)
        self.assertEqual(rules["min_weeks_on_level"], 10)
        self.assertEqual(rules["max_test_attempts"], 4)
        self.assertEqual(rules["final_test_avg_pass_pct"], 70)
        self.assertEqual(rules["final_test_min_skill_pct"], 40)

        placement = rules["placement"]
        self.assertEqual(placement["duration_weeks"], 4)
        self.assertEqual(placement["skills"], ["reading", "listening", "writing", "speaking"])
        self.assertEqual(placement["thresholds"]["promote_min_pct"], 70)
        self.assertEqual(placement["thresholds"]["keep_min_pct"], 50)
        self.assertEqual(placement["thresholds"]["demote_below_pct"], 50)

        tracks = {t["id"]: t for t in placement["tracks"]}
        self.assertEqual(set(tracks.keys()), {"regulier_b1", "hoog_b2"})
        self.assertEqual(tracks["regulier_b1"]["test_level"], "B1")
        self.assertEqual(tracks["regulier_b1"]["outcomes"], {"promote": "B2", "keep": "B1", "demote": "A2"})
        self.assertEqual(tracks["hoog_b2"]["test_level"], "B2")
        self.assertEqual(tracks["hoog_b2"]["outcomes"], {"promote": "C1", "keep": "B2", "demote": "B1"})

        web_rows = meta["mbo_exam_requirements"]
        self.assertEqual(len(web_rows), 4)
        joined_web = "\n".join(json.dumps(r, ensure_ascii=False) for r in web_rows)
        self.assertIn("K0802", joined_web)
        self.assertIn("WEB", joined_web)
        self.assertIn("Tweetalig", joined_web)

        expected_levels = [
            ("a2", "A2", "Starters", "#D97706", "#FEF3C7", (90, 50, 40), 8),
            ("b1", "B1", "Apprentice", "#15803D", "#DCFCE7", (90, 40, 50), 7),
            ("b2", "B2", "Mastery", "#1D4ED8", "#DBEAFE", (90, 50, 40), 8),
            ("c1", "C1", "Perfectionist", "#6D28D9", "#EDE9FE", (135, 50, 85), 9),
        ]
        levels = meta["levels"]
        self.assertEqual(len(levels), 4)
        total_portfolio = 0
        total_final_skills = 0
        for lvl, (eid, code, name, color, accent_bg, ls_tuple, item_cnt) in zip(levels, expected_levels):
            self.assertEqual(lvl["id"], eid)
            self.assertEqual(lvl["code"], code)
            self.assertEqual(lvl["name"], name)
            self.assertEqual(lvl["color"], color)
            self.assertEqual(lvl["accent_bg"], accent_bg)
            ls = lvl["lesson_structure"]
            self.assertEqual(
                (ls["total_minutes"], ls["plenary_minutes"], ls["independent_minutes"]),
                ls_tuple,
            )
            items = lvl["portfolio_items"]
            self.assertEqual(len(items), item_cnt)
            for item in items:
                self.assertEqual(item["pass_pct"], 70)
            total_portfolio += len(items)
            skills = lvl["final_test_skills"]
            self.assertEqual([s["id"] for s in skills], ["reading", "listening", "speaking", "writing"])
            total_final_skills += len(skills)

        self.assertEqual(total_portfolio, 32)
        self.assertEqual(total_final_skills, 16)

    def test_deel0_studiehandleiding_headings_rules_and_orwell_eu_pd(self) -> None:
        path = _require_file(
            self,
            helpers.CONTENT_DIR / "algemeen" / "studiehandleiding.md",
            "Missing Milestone 1 Deel 0 studiehandleiding.md.",
        )
        text = path.read_text(encoding="utf-8")
        self.assertIn("CC BY-SA 4.0", text)
        required_headings = (
            "# Studiehandleiding — Engels op Niveau (A2, B1, B2 & C1)",
            "## 1. Onze visie: leren op jouw eigen niveau",
            "## 2. De Niveaumeting (eerste 4 weken)",
            "## 3. Exameneisen Engels in het MBO",
            "## 4. Het Europees Referentiekader (ERK)",
            "## 5. Hoe werkt het Taalportfolio & Doorstromen?",
            "## 6. Overzicht per Niveau",
            "## 7. Algemene Lesregels & Eerlijk Gebruik van AI",
            "## 8. Vrije & Aanbevolen Leeslijst",
        )
        for heading in required_headings:
            self.assertIn(heading, text, f"Missing heading in studiehandleiding.md: {heading}")

        for token in (
            "Starters",
            "Apprentice",
            "Mastery",
            "Perfectionist",
            "Track Regulier",
            "Track Hoog / Tweetalig",
            "K0802",
            "5 weken",
            "10 weken",
            "70%",
            "4 pogingen",
            "40%",
            "onder toezicht in de les",
        ):
            self.assertIn(token, text, f"Missing key rule token {token!r} in studiehandleiding.md")

        for orwell_title in ("Animal Farm", "1984"):
            self.assertRegex(
                text,
                re.compile(rf"{re.escape(orwell_title)}[^\n]{{0,60}}\[Publiek\s+domein\s+EU\]", re.IGNORECASE),
                f"Expected EU public-domain tag for {orwell_title} in studiehandleiding.md",
            )
        self.assertEqual(helpers.scan_text_for_copyright(text, "studiehandleiding.md"), [])

    def test_deel0_docentenhandleiding_and_sjabloon_headings_sectors_and_exam_training(self) -> None:
        docent_path = _require_file(
            self,
            helpers.CONTENT_DIR / "algemeen" / "docentenhandleiding.md",
            "Missing Milestone 1 Deel 0 docentenhandleiding.md.",
        )
        docent_text = docent_path.read_text(encoding="utf-8")
        self.assertIn("CC BY-SA 4.0", docent_text)
        for heading in (
            "# Docentenhandleiding — Niveaugroepen draaien in de praktijk",
            "## 1. Waarom niveaugroepen werken (en wat er voor nodig is)",
            "## 2. Organisatie & Roostering",
            "## 3. Draaiboek 4-weekse Niveaumeting",
            "## 4. Beoordelen, Portfolioregie & Doorstroom",
            "## 5. AI-bestendige Toetsing & Kalibratie",
            "## 6. Werken met de 3 onderdelen van dit pakket",
        ):
            self.assertIn(heading, docent_text)
        for token in (
            "10 weken",
            "4 pogingen",
            "< 40%",
            "Scheef profiel",
            "Grensscore",
            "1 A4",
            "mondelinge verdediging van 5 minuten",
            "dist/docs/",
            "dist/audio/",
            "dist/canvas/",
            "app/",
        ):
            self.assertIn(token, docent_text, f"Missing teacher guide rule {token!r}")
        self.assertEqual(helpers.scan_text_for_copyright(docent_text, "docentenhandleiding.md"), [])

        sjabloon_path = _require_file(
            self,
            helpers.CONTENT_DIR / "algemeen" / "sjabloon_beroepsspecifiek.md",
            "Missing Milestone 1 Deel 0 sjabloon_beroepsspecifiek.md.",
        )
        sjabloon_text = sjabloon_path.read_text(encoding="utf-8")
        self.assertIn("CC BY-SA 4.0", sjabloon_text)
        for heading in (
            "# Sjabloon Beroepsspecifiek Engels & Examentraining",
            "## 1. Doel van dit sjabloon",
            "## 2. Opleidingsgegevens",
            "## 3. Koppelingsmatrix Kwalificatiedossier → Beroepslessen",
            "## 4. Inspiratievoorbeelden per MBO-sector",
            "## 5. Draaiboek 5-weekse Examentraining",
        ):
            self.assertIn(heading, sjabloon_text)
        for sector in (
            "Travel, Hospitality & Luchtvaart",
            "ICT & Techniek",
            "Zorg & Welzijn",
            "Economie, Handel & Logistiek",
        ):
            self.assertIn(sector, sjabloon_text, f"Missing MBO sector example {sector!r}")
        for week_num in range(1, 6):
            self.assertIn(f"**Week {week_num}**", sjabloon_text)
        self.assertEqual(helpers.scan_text_for_copyright(sjabloon_text, "sjabloon_beroepsspecifiek.md"), [])

    def test_m1_deel0_rendered_pdfs_and_docxs_valid_and_clean(self) -> None:
        hint = "Rebuild Deel 0 docs via: python3 scripts/build_docs.py --only algemeen"
        for stem in helpers.CANONICAL_ALGEMEEN_DOC_STEMS:
            base = helpers.DIST_DOCS_DIR / "algemeen" / stem
            pdf_info = _inspect_pdf_or_fail(self, base.with_suffix(".pdf"), hint)
            docx_info = _inspect_docx_or_fail(self, base.with_suffix(".docx"), hint)

            self.assertGreaterEqual(pdf_info["pages"], 2, f"Too few PDF pages for {stem}")
            self.assertIn("CC BY-SA 4.0", pdf_info["text"], f"Missing CC BY-SA 4.0 in {stem}.pdf")
            self.assertEqual(
                helpers.scan_formatting_defects(pdf_info["text"]),
                [],
                f"Formatting defects in {stem}.pdf",
            )
            self.assertEqual(helpers.scan_text_for_copyright(pdf_info["text"], f"{stem}.pdf"), [])

            self.assertGreater(len(docx_info["text"]), 2000, f"Unexpectedly short DOCX for {stem}")
            self.assertGreaterEqual(docx_info["table_count"], 4, f"Expected tables in {stem}.docx")
            self.assertIn("CC BY-SA 4.0", docx_info["text"], f"Missing CC BY-SA 4.0 in {stem}.docx")
            self.assertEqual(
                helpers.scan_formatting_defects(docx_info["text"]),
                [],
                f"Formatting defects in {stem}.docx",
            )
            self.assertEqual(helpers.scan_text_for_copyright(docx_info["text"], f"{stem}.docx"), [])

            if "Docentenhandleiding" not in stem:
                self.assertEqual(
                    helpers.scan_student_confidentiality(pdf_info["text"]),
                    [],
                    f"Confidential marker leaked into {stem}.pdf",
                )
                self.assertEqual(
                    helpers.scan_student_confidentiality(docx_info["text"]),
                    [],
                    f"Confidential marker leaked into {stem}.docx",
                )


# ---------------------------------------------------------------------------
# Domain 2 — Niveaumeting Track Regulier B1 & Track Hoog B2 (5 tests, M1 baseline)
# ---------------------------------------------------------------------------


class TestDomain2Niveaumeting(unittest.TestCase):
    """Milestone 1 Niveaumeting config, 4+4 PDF/DOCX, 4 MP3s, and 00_Niveaumeting IMSCC."""

    def test_niveaumeting_config_schema_and_exact_track_structures(self) -> None:
        cfg = helpers.load_niveaumeting_config()
        schema_errors = helpers.validate_with_schema(cfg, helpers.SCHEMA_DIR / "placement_schema.json")
        self.assertEqual(schema_errors, [], "placement_schema.json errors:\n" + "\n".join(schema_errors))

        self.assertEqual(cfg["duration_weeks"], 4)
        self.assertEqual(cfg["scoring_rules"], {"promote_min_pct": 70, "keep_min_pct": 50, "demote_below_pct": 50})
        self.assertEqual(len(cfg["tracks"]), 2)
        by_id = {t["id"]: t for t in cfg["tracks"]}
        self.assertEqual(set(by_id.keys()), {"regulier_b1", "hoog_b2"})

        specs = {
            "regulier_b1": {
                "cefr": "B1",
                "outcomes": {"promote": "B2", "keep": "B1", "demote": "A2"},
                "writing_range": r"120\s*[–-]\s*160",
                "speaking_min": 8,
            },
            "hoog_b2": {
                "cefr": "B2",
                "outcomes": {"promote": "C1", "keep": "B2", "demote": "B1"},
                "writing_range": r"180\s*[–-]\s*230",
                "speaking_min": 10,
            },
        }
        for tid, spec in specs.items():
            track = by_id[tid]
            self.assertEqual(track["cefr_level"], spec["cefr"])
            self.assertEqual(track["outcomes"], spec["outcomes"])

            reading_passages = track["reading"]["passages"]
            self.assertEqual(len(reading_passages), 2, f"{tid}: expected 2 reading passages")
            reading_qs = [q for p in reading_passages for q in p["questions"]]
            self.assertEqual(len(reading_qs), 12, f"{tid}: expected 12 reading questions")

            listening_tracks = track["listening"]["tracks"]
            self.assertEqual(len(listening_tracks), 2, f"{tid}: expected 2 listening tracks")
            for lt in listening_tracks:
                self.assertTrue(lt["play_twice"], f"{tid}.{lt['id']}: exam listening must play twice")
            listening_qs = [q for lt in listening_tracks for q in lt["questions"]]
            self.assertEqual(len(listening_qs), 10, f"{tid}: expected 10 listening questions")

            writing = track["writing"]
            self.assertRegex(writing["word_range"], spec["writing_range"], f"{tid}: unexpected writing word_range")
            self.assertTrue(str(writing.get("ai_policy", "")).strip(), f"{tid}: missing writing ai_policy")
            self.assertGreaterEqual(len(writing["requirements"]), 4)

            speaking = track["speaking"]
            self.assertEqual(speaking["duration_minutes"], spec["speaking_min"])
            self.assertEqual(len(speaking["part1_pitch"]["cards"]), 3, f"{tid}: expected 3 pitch cards")
            self.assertEqual(len(speaking["part2_questions"]), 4, f"{tid}: expected 4 part2 questions")
            self.assertTrue(str(speaking.get("assessor_notes", "")).strip(), f"{tid}: missing assessor_notes")

    def test_niveaumeting_rubrics_question_keys_and_seven_verified_voices(self) -> None:
        cfg = helpers.load_niveaumeting_config()
        raw_text = (helpers.CONTENT_DIR / "niveaumeting" / "niveaumeting_config.json").read_text(encoding="utf-8")
        self.assertEqual(helpers.scan_text_for_copyright(raw_text, "niveaumeting_config.json"), [])

        seen_qids: set[str] = set()
        used_voices: set[str] = set()
        rubric_count = 0

        for track in cfg["tracks"]:
            tid = track["id"]
            for passage in track["reading"]["passages"]:
                for q in passage["questions"]:
                    self.assertNotIn(q["id"], seen_qids, f"Duplicate placement question ID: {q['id']}")
                    seen_qids.add(q["id"])
                    _check_question_contract(self, f"{tid}.reading.{q['id']}", q)

            for ltrack in track["listening"]["tracks"]:
                speakers = ltrack["speakers"]
                self.assertIn("Narrator", speakers, f"{tid}.{ltrack['id']}: missing Narrator")
                for spk, voice in speakers.items():
                    self.assertIn(
                        voice,
                        helpers.VERIFIED_TTS_VOICES,
                        f"{tid}.{ltrack['id']}: unverified voice {voice!r} for {spk}",
                    )
                    used_voices.add(voice)
                for turn in ltrack["dialogue"]:
                    self.assertIn(
                        turn["speaker"],
                        speakers,
                        f"{tid}.{ltrack['id']}: undeclared speaker {turn['speaker']!r}",
                    )
                for q in ltrack["questions"]:
                    self.assertNotIn(q["id"], seen_qids, f"Duplicate placement question ID: {q['id']}")
                    seen_qids.add(q["id"])
                    _check_question_contract(self, f"{tid}.listening.{q['id']}", q)

            for skill in ("writing", "speaking"):
                rubric_count += 1
                _check_rubric_100p_contract(
                    self,
                    f"{tid}.{skill}.rubric",
                    track[skill]["rubric"],
                    exact_band2_70=True,
                )

        self.assertEqual(rubric_count, 4)
        self.assertEqual(len(seen_qids), 44)
        self.assertEqual(len(used_voices), 7, f"Expected 7 distinct verified voices in M1, got {sorted(used_voices)}")

    def test_niveaumeting_four_pdfs_and_four_docxs_valid_and_anti_leak(self) -> None:
        cfg = helpers.load_niveaumeting_config()
        by_id = {t["id"]: t for t in cfg["tracks"]}
        hint = "Rebuild Niveaumeting docs via: python3 scripts/build_docs.py --only niveaumeting"

        doc_specs = (
            ("Niveaumeting_B1_Regulier_Student", "student", by_id["regulier_b1"]),
            ("Niveaumeting_B1_Regulier_Docent_Antwoorden", "teacher", by_id["regulier_b1"]),
            ("Niveaumeting_B2_Hoog_Student", "student", by_id["hoog_b2"]),
            ("Niveaumeting_B2_Hoog_Docent_Antwoorden", "teacher", by_id["hoog_b2"]),
        )
        for stem, role, track in doc_specs:
            base = helpers.DIST_DOCS_DIR / "niveaumeting" / stem
            pdf_info = _inspect_pdf_or_fail(self, base.with_suffix(".pdf"), hint)
            docx_info = _inspect_docx_or_fail(self, base.with_suffix(".docx"), hint)

            self.assertGreaterEqual(pdf_info["pages"], 5, f"Too few pages in {stem}.pdf")
            self.assertIn("CC BY-SA 4.0", pdf_info["text"])
            self.assertEqual(helpers.scan_formatting_defects(pdf_info["text"]), [], f"Defects in {stem}.pdf")
            self.assertEqual(helpers.scan_formatting_defects(docx_info["text"]), [], f"Defects in {stem}.docx")
            self.assertEqual(helpers.scan_text_for_copyright(pdf_info["text"], f"{stem}.pdf"), [])
            self.assertEqual(helpers.scan_text_for_copyright(docx_info["text"], f"{stem}.docx"), [])

            if role == "teacher":
                self.assertEqual(
                    helpers.scan_teacher_confidentiality(pdf_info["text"]),
                    [],
                    f"Missing teacher confidentiality markers in {stem}.pdf",
                )
                self.assertEqual(
                    helpers.scan_teacher_confidentiality(docx_info["text"]),
                    [],
                    f"Missing teacher confidentiality markers in {stem}.docx",
                )
            else:
                for label, raw in ((f"{stem}.pdf", pdf_info["text"]), (f"{stem}.docx", docx_info["text"])):
                    self.assertEqual(
                        helpers.scan_student_confidentiality(raw),
                        [],
                        f"Confidentiality marker leaked into student doc {label}",
                    )
                    norm = _normalize_ws(raw)
                    # Deep data-driven anti-leakage: zero transcripts, explanations, assessor notes, or part2 Qs
                    for ltrack in track["listening"]["tracks"]:
                        for turn in ltrack["dialogue"]:
                            snippet = _normalize_ws(turn["text"])[:35]
                            if len(snippet) >= 35:
                                self.assertNotIn(snippet, norm, f"Dialogue turn leaked into {label}: {snippet!r}")
                    for passage in track["reading"]["passages"]:
                        for q in passage["questions"]:
                            exp = _normalize_ws(q.get("explanation", ""))[:30]
                            if len(exp) >= 30:
                                self.assertNotIn(exp, norm, f"Reading explanation leaked into {label}: {exp!r}")
                    assessor_snip = _normalize_ws(track["speaking"]["assessor_notes"])[:35]
                    if len(assessor_snip) >= 35:
                        self.assertNotIn(assessor_snip, norm, f"Assessor notes leaked into {label}")
                    for pq in track["speaking"]["part2_questions"]:
                        pq_snip = _normalize_ws(pq)[:35]
                        if len(pq_snip) >= 35:
                            self.assertNotIn(pq_snip, norm, f"Part 2 speaking question leaked into {label}")

    def test_niveaumeting_four_mp3_audio_tracks_valid_ffprobe(self) -> None:
        cfg = helpers.load_niveaumeting_config()
        hint = "Rebuild Niveaumeting audio via: python3 scripts/build_audio.py --level niveaumeting"
        expected_files = [
            ltrack["audio_filename"]
            for track in cfg["tracks"]
            for ltrack in track["listening"]["tracks"]
        ]
        self.assertEqual(
            expected_files,
            [
                "niveaumeting_b1_track1.mp3",
                "niveaumeting_b1_track2.mp3",
                "niveaumeting_b2_track1.mp3",
                "niveaumeting_b2_track2.mp3",
            ],
        )
        for fname in expected_files:
            info = _inspect_mp3_or_fail(self, helpers.DIST_AUDIO_DIR / "niveaumeting" / fname, hint)
            self.assertEqual(info["codec_name"], "mp3", f"Expected mp3 codec for {fname}")
            self.assertGreaterEqual(info["duration"], 10.0, f"Track {fname} shorter than 10s")
            self.assertEqual(info["bit_rate"], 128_000, f"Expected 128000 bps for exam track {fname}")

    def test_niveaumeting_canvas_imscc_structure_qti_rubrics_and_unpublished(self) -> None:
        imscc_path = helpers.DIST_CANVAS_DIR / helpers.CANONICAL_IMSCC_BY_LEVEL["niveaumeting"]
        info = _inspect_imscc_or_fail(
            self,
            imscc_path,
            "Rebuild Niveaumeting IMSCC via: python3 scripts/build_canvas.py --only niveaumeting",
        )
        self.assertEqual(info["schema"], "IMS Common Cartridge")
        self.assertEqual(info["schemaversion"], "1.1.0")
        self.assertEqual(len(info["modules"]), 3)
        self.assertEqual(len(info["assessments"]), 4)
        self.assertEqual(len(info["assignments"]), 4)
        self.assertEqual(len(info["rubrics"]), 4)

        missing_hrefs = [h for h in info["manifest_hrefs"] if h not in info["file_set"]]
        self.assertEqual(missing_hrefs, [], f"Broken manifest hrefs: {missing_hrefs}")
        for ref in info["org_identifierrefs"] + info["dependency_refs"]:
            self.assertIn(ref, info["resource_ids"], f"Unresolved manifest ref: {ref}")

        self.assertEqual(len(info["audio_ref_paths"]), 4)
        for rel_audio in info["audio_ref_paths"]:
            self.assertIn(f"web_resources/{rel_audio}", info["file_set"], f"Missing embedded audio: {rel_audio}")

        rubric_ids = {r["identifier"] for r in info["rubrics"]}
        for rub in info["rubrics"]:
            self.assertEqual(rub["points_possible"], 100.0)
            self.assertEqual(sum(c["points"] for c in rub["criteria"]), 100.0)
        for assign in info["assignments"]:
            self.assertIn(assign["rubric_identifierref"], rubric_ids)

        for quiz in info["assessments"]:
            self.assertGreater(len(quiz["items"]), 0)
            for item in quiz["items"]:
                if item["question_type"] in {"multiple_choice_question", "true_false_question"}:
                    self.assertTrue(item["correct_idents"], f"Empty correct_ident on {item['ident']}")
                    for cid in item["correct_idents"]:
                        self.assertIn(cid, item["response_labels"])

        docent_items = [
            it
            for mod in info["modules"]
            for it in mod["items"]
            if "[DOCENT]" in it["title"].upper()
        ]
        self.assertEqual(len(docent_items), 3)
        for it in docent_items:
            self.assertEqual(
                it["workflow_state"],
                "unpublished",
                f"Teacher wiki page published in 00_Niveaumeting IMSCC: {it['title']}",
            )


# ---------------------------------------------------------------------------
# Domain 3 — Modular Level Content & Schema v2 Parity Across A2–C1 (7 tests)
# ---------------------------------------------------------------------------


class TestDomain3ModularLevelContent(unittest.TestCase):
    """Features #2, #8–#15, #24–#41: Unified schema v2 & modular content parity for A2, B1, B2, C1."""

    def test_level_schema_v2_is_valid_draft_2020_12(self) -> None:
        schema_path = _require_file(
            self,
            helpers.SCHEMA_DIR / "level_schema.json",
            "Milestone 2A must provide content/schema/level_schema.json (Draft 2020-12).",
        )
        schema = helpers.load_json(schema_path)
        self.assertEqual(schema.get("$schema"), "https://json-schema.org/draft/2020-12/schema")
        # Validate the schema itself via validator_for + check_schema
        validator_cls = jsonschema.validators.validator_for(schema)
        validator_cls.check_schema(schema)
        required_top = {
            "schema_version",
            "level_id",
            "cefr_code",
            "name",
            "title",
            "progression_label",
            "instruction_language_mode",
            "instruction_language_note",
            "lesson_structure",
            "curriculum_overview",
            "modules",
            "vocabulary_units",
            "vocabulary_tests",
            "collocation_modules",
            "grammar_units",
            "grammar_tests",
            "erk_units",
            "erk_subtests",
            "reading_list",
            "book_assignments",
            "final_test",
            "listening_tracks",
            "rubrics",
        }
        self.assertTrue(
            required_top.issubset(set(schema.get("required") or [])),
            f"level_schema.json missing required keys: {sorted(required_top - set(schema.get('required') or []))}",
        )

    def test_all_four_levels_modular_nine_files_load_and_validate_schema_v2(self) -> None:
        curriculum_meta = helpers.load_curriculum_meta()
        meta_by_id = {lvl["id"]: lvl for lvl in curriculum_meta["levels"]}
        schema_path = helpers.SCHEMA_DIR / "level_schema.json"
        failures: list[str] = []

        for lvl in helpers.LEVEL_IDS:
            lvl_dir = helpers.CONTENT_DIR / lvl
            missing_files = [f for f in helpers.LEVEL_MODULAR_FILES if not (lvl_dir / f).is_file()]
            if missing_files:
                failures.append(
                    f"Level '{lvl}' ({_level_build_hint(lvl)}) missing modular files in "
                    f"content/{lvl}/: {', '.join(missing_files)}"
                )
                continue
            try:
                data = helpers.load_level_data(lvl)
            except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
                failures.append(f"Level '{lvl}' merge failed: {exc}")
                continue
            schema_errs = helpers.validate_with_schema(data, schema_path)
            if schema_errs:
                failures.append(f"Level '{lvl}' schema v2 errors ({len(schema_errs)}): " + "; ".join(schema_errs[:5]))
                continue
            cm = meta_by_id[lvl]
            if data["level_id"] != lvl or data["cefr_code"] != cm["code"] or data["name"] != cm["name"]:
                failures.append(f"Level '{lvl}' identity mismatch with curriculum_meta.json")
            if data["lesson_structure"] != cm["lesson_structure"]:
                failures.append(
                    f"Level '{lvl}' lesson_structure {data['lesson_structure']} != {cm['lesson_structure']}"
                )

        if failures:
            self.fail("Modular level content validation failed:\n  - " + "\n  - ".join(failures))

    def test_level_a2_starters_quantitative_and_basis_rubrics_contract(self) -> None:
        data = _require_level_data(self, "a2")
        self.assertEqual(data["instruction_language_mode"], "bilingual_nl_en")

        mod_by_id = {m["id"]: m for m in data["modules"]}
        expected_basis = ("a2_introducing", "a2_numbers", "a2_spelling", "a2_timetelling")
        self.assertEqual(set(mod_by_id.keys()), set(expected_basis))

        rubrics_by_id = {r["id"]: r for r in data["rubrics"]}
        expected_splits = {
            "a2_introducing": [50, 30, 20],
            "a2_numbers": [50, 50],
            "a2_spelling": [40, 30, 30],
            "a2_timetelling": [25, 25, 25, 25],
        }
        for mod_id, split in expected_splits.items():
            rid = mod_by_id[mod_id]["assessment"]["rubric_id"]
            self.assertIn(rid, rubrics_by_id, f"Missing A2 basis rubric {rid!r} for {mod_id}")
            pts = sorted((int(c["max_points"]) for c in rubrics_by_id[rid]["criteria"]), reverse=True)
            self.assertEqual(pts, split, f"A2 basis rubric {mod_id} max_points {pts} != expected {split}")

        vocab_units = data["vocabulary_units"]
        self.assertEqual(len(vocab_units), 15)
        self.assertTrue(all(len(u["words"]) == 15 for u in vocab_units), "Every A2 vocab unit must have 15 words")
        self.assertEqual(sum(len(u["words"]) for u in vocab_units), 225)
        self.assertEqual(len(data["vocabulary_tests"]), 3)
        self.assertEqual(data["collocation_modules"], [])

        grammar_units = data["grammar_units"]
        self.assertEqual(len(grammar_units), 8)
        for gu in grammar_units:
            self.assertEqual(gu["portfolio_item_id"], "a2_grammar")
            self.assertTrue(
                str(gu.get("explanation_nl_md") or "").strip(),
                f"A2 grammar unit {gu['id']} must include Dutch explanation_nl_md",
            )
        self.assertEqual(len(data["grammar_tests"]), 1)

        erk_units = data["erk_units"]
        self.assertEqual(len(erk_units), 8)
        for eu in erk_units:
            self.assertTrue(str(eu["writing"]["prompt_md"]).strip(), f"A2 ERK unit {eu['id']} missing writing task")
        self.assertEqual(len(data["erk_subtests"]), 0)

        self.assertEqual([b["id"] for b in data["book_assignments"]], ["a2_book1"])

        ft = data["final_test"]
        self.assertEqual(ft["pass_avg_pct"], 70)
        self.assertEqual(ft["min_skill_pct"], 40)
        self.assertRegex(ft["writing"]["word_range"], r"60\s*[–-]\s*80")
        self.assertGreaterEqual(len(ft["listening"]["audio_track_ids"]), 2)

    def test_level_b1_apprentice_quantitative_and_dictation_contract(self) -> None:
        data = _require_level_data(self, "b1")
        self.assertEqual(data["instruction_language_mode"], "en_with_nl_grammar")

        mod_by_id = {m["id"]: m for m in data["modules"]}
        self.assertEqual(set(mod_by_id.keys()), {"b1_spelling", "b1_informal_writing"})

        tracks_by_id = {t["id"]: t for t in data["listening_tracks"]}
        rubrics_by_id = {r["id"]: r for r in data["rubrics"]}

        spelling_assess = mod_by_id["b1_spelling"]["assessment"]
        dictation_tid = spelling_assess.get("audio_track_id")
        self.assertTrue(dictation_tid, "b1_spelling assessment must reference a dictation audio_track_id")
        self.assertIn(dictation_tid, tracks_by_id, f"Unresolved b1_spelling audio_track_id {dictation_tid!r}")
        self.assertEqual(tracks_by_id[dictation_tid]["track_type"], "dictation")
        self.assertIn(spelling_assess["rubric_id"], rubrics_by_id)

        inf_mod = mod_by_id["b1_informal_writing"]
        self.assertEqual(len(inf_mod["lessons"]), 4, "b1_informal_writing must have 4 lessons")
        self.assertRegex(str(inf_mod["assessment"].get("word_range") or ""), r"120\s*[–-]\s*160")
        self.assertIn(inf_mod["assessment"]["rubric_id"], rubrics_by_id)

        vocab_units = data["vocabulary_units"]
        self.assertEqual(len(vocab_units), 15)
        self.assertTrue(all(len(u["words"]) == 15 for u in vocab_units), "Every B1 vocab unit must have 15 words")
        self.assertEqual(sum(len(u["words"]) for u in vocab_units), 225)
        self.assertEqual(len(data["vocabulary_tests"]), 3)
        self.assertEqual(data["collocation_modules"], [])

        grammar_units = data["grammar_units"]
        self.assertEqual(len(grammar_units), 8)
        for gu in grammar_units:
            self.assertEqual(gu["portfolio_item_id"], "b1_grammar")
            self.assertTrue(
                str(gu.get("explanation_nl_md") or "").strip(),
                f"B1 grammar unit {gu['id']} must include Dutch explanation_nl_md",
            )
        self.assertEqual(len(data["grammar_tests"]), 1)

        self.assertEqual(len(data["erk_units"]), 10)
        self.assertEqual(len(data["erk_subtests"]), 0)
        self.assertEqual([b["id"] for b in data["book_assignments"]], ["b1_book1", "b1_book2"])

        ft = data["final_test"]
        self.assertEqual(ft["pass_avg_pct"], 70)
        self.assertEqual(ft["min_skill_pct"], 40)
        self.assertRegex(ft["writing"]["word_range"], r"120\s*[–-]\s*160")
        self.assertGreaterEqual(len(ft["listening"]["audio_track_ids"]), 2)

    def test_level_b2_mastery_quantitative_weighted_rubrics_and_microtests(self) -> None:
        data = _require_level_data(self, "b2")
        self.assertEqual(data["instruction_language_mode"], "en_only")

        mod_by_id = {m["id"]: m for m in data["modules"]}
        self.assertEqual(set(mod_by_id.keys()), {"b2_pechakucha", "b2_formal_writing"})
        rubrics_by_id = {r["id"]: r for r in data["rubrics"]}

        pk_assess = mod_by_id["b2_pechakucha"]["assessment"]
        pk_weights = pk_assess.get("weights") or {}
        self.assertEqual(sorted(pk_weights.values()), [20, 80], f"b2_pechakucha weights must split 20/80: {pk_weights}")
        pk_rubric = rubrics_by_id.get(pk_assess["rubric_id"])
        self.assertIsNotNone(pk_rubric, "Missing b2_pechakucha rubric")
        assert pk_rubric is not None
        script_pts = sum(int(c["max_points"]) for c in pk_rubric["criteria"] if c.get("section") == "script")
        live_pts = sum(int(c["max_points"]) for c in pk_rubric["criteria"] if c.get("section") == "live")
        self.assertEqual((script_pts, live_pts), (20, 80), "b2_pechakucha rubric must split 20 script / 80 live")

        fw_mod = mod_by_id["b2_formal_writing"]
        self.assertEqual(len(fw_mod["lessons"]), 3, "b2_formal_writing must have 3 lessons")
        self.assertRegex(str(fw_mod["assessment"].get("word_range") or ""), r"180\s*[–-]\s*230")
        self.assertIn(fw_mod["assessment"]["rubric_id"], rubrics_by_id)

        vocab_units = data["vocabulary_units"]
        self.assertEqual(len(vocab_units), 10)
        self.assertTrue(all(len(u["words"]) == 15 for u in vocab_units), "Every B2 vocab unit must have 15 words")
        self.assertEqual(sum(len(u["words"]) for u in vocab_units), 150)
        self.assertEqual(len(data["vocabulary_tests"]), 2)
        self.assertEqual(data["collocation_modules"], [])

        p1_units = [u for u in data["grammar_units"] if u["portfolio_item_id"] == "b2_grammar_p1"]
        p2_units = [u for u in data["grammar_units"] if u["portfolio_item_id"] == "b2_grammar_p2"]
        self.assertEqual(len(p1_units), 5, "B2 must have 5 P1 grammar units")
        self.assertEqual(len(p2_units), 5, "B2 must have 5 P2 grammar units")
        deepening_count = sum(len(u.get("deepening_exercises") or []) for u in data["grammar_units"])
        self.assertGreater(deepening_count, 0, "B2 grammar_units must populate deepening_exercises")

        p1_tests = [t for t in data["grammar_tests"] if t["portfolio_item_id"] == "b2_grammar_p1"]
        p2_tests = [t for t in data["grammar_tests"] if t["portfolio_item_id"] == "b2_grammar_p2"]
        self.assertEqual(len(p1_tests), 1, "B2 must have 1 P1 grammar final test")
        self.assertEqual(len(p2_tests), 5, "B2 must have 5 P2 grammar micro-tests")
        self.assertEqual({t["subtest_index"] for t in p2_tests}, {1, 2, 3, 4, 5})

        self.assertEqual(len(data["erk_units"]), 10)
        self.assertEqual(len(data["erk_subtests"]), 2)

        books_by_id = {b["id"]: b for b in data["book_assignments"]}
        self.assertEqual(set(books_by_id.keys()), {"b2_book1", "b2_book2"})
        b2_b2_weights = books_by_id["b2_book2"].get("weights") or {}
        self.assertEqual(sorted(b2_b2_weights.values()), [50, 50], f"b2_book2 weights must split 50/50: {b2_b2_weights}")
        b2_book2_rubric = rubrics_by_id.get(books_by_id["b2_book2"]["rubric_id"])
        self.assertIsNotNone(b2_book2_rubric, "Missing b2_book2 rubric")
        assert b2_book2_rubric is not None
        prep_pts = sum(int(c["max_points"]) for c in b2_book2_rubric["criteria"] if c.get("section") == "prep")
        b2_live_pts = sum(int(c["max_points"]) for c in b2_book2_rubric["criteria"] if c.get("section") == "live")
        self.assertEqual((prep_pts, b2_live_pts), (50, 50), "b2_book2 rubric must split 50 prep / 50 live")

        orwell_entries = [
            entry
            for entry in data["reading_list"]
            if "orwell" in entry["author"].lower() or entry["title"].lower() in {"animal farm", "1984", "nineteen eighty-four"}
        ]
        self.assertGreater(len(orwell_entries), 0, "B2 reading_list should include Orwell EU public-domain entry")
        for oe in orwell_entries:
            self.assertIs(oe["public_domain_eu"], True, f"Orwell {oe['title']} must have public_domain_eu=True")
            self.assertIs(oe["public_domain_global"], False, f"Orwell {oe['title']} must have public_domain_global=False")

        ft = data["final_test"]
        self.assertEqual(ft["pass_avg_pct"], 70)
        self.assertEqual(ft["min_skill_pct"], 40)
        self.assertRegex(ft["writing"]["word_range"], r"180\s*[–-]\s*230")
        self.assertGreaterEqual(len(ft["listening"]["audio_track_ids"]), 2)

    def test_level_c1_perfectionist_quantitative_collocations_tedx_and_oral_defence(self) -> None:
        data = _require_level_data(self, "c1")
        self.assertEqual(data["instruction_language_mode"], "en_academic")

        mod_by_id = {m["id"]: m for m in data["modules"]}
        self.assertEqual(
            set(mod_by_id.keys()),
            {"c1_academic_writing_1", "c1_academic_writing_2", "c1_tedxtalk"},
        )
        self.assertEqual(len(mod_by_id["c1_academic_writing_1"]["lessons"]), 4)
        self.assertEqual(len(mod_by_id["c1_academic_writing_2"]["lessons"]), 4)

        tedx_assess = mod_by_id["c1_tedxtalk"]["assessment"]
        tedx_blob = " ".join(
            [
                str(tedx_assess.get("title") or ""),
                str(tedx_assess.get("time_limit_desc") or ""),
                str(tedx_assess.get("student_instructions_md") or ""),
            ]
        )
        self.assertRegex(
            tedx_blob,
            re.compile(r"\b12\s*(?:min|minute)", re.IGNORECASE),
            "c1_tedxtalk must specify 12-minute duration",
        )

        vocab_units = data["vocabulary_units"]
        self.assertEqual(len(vocab_units), 10)
        self.assertTrue(all(len(u["words"]) == 15 for u in vocab_units), "Every C1 vocab unit must have 15 words")
        self.assertEqual(sum(len(u["words"]) for u in vocab_units), 150)
        self.assertEqual(len(data["vocabulary_tests"]), 2)

        colloc_mods = data["collocation_modules"]
        self.assertEqual(len(colloc_mods), 2, "C1 must define 2 collocation modules (B2 & C1 tracks)")
        for cm in colloc_mods:
            self.assertEqual(cm["portfolio_item_id"], "c1_collocations")
            self.assertEqual(len(cm["lessons"]), 4, f"Collocation module {cm['id']} must have 4 lessons")
            self.assertTrue(cm["test"]["questions"], f"Collocation module {cm['id']} test must have questions")

        self.assertEqual(len(data["grammar_units"]), 4)
        self.assertTrue(all(u["portfolio_item_id"] == "c1_grammar" for u in data["grammar_units"]))
        self.assertEqual(len(data["grammar_tests"]), 1)
        self.assertEqual(len(data["erk_units"]), 14)
        self.assertEqual(len(data["erk_subtests"]), 3)

        books_by_id = {b["id"]: b for b in data["book_assignments"]}
        self.assertEqual(set(books_by_id.keys()), {"c1_book1", "c1_book2"})
        self.assertIs(
            books_by_id["c1_book1"]["requires_oral_defence"],
            True,
            "c1_book1 must enforce requires_oral_defence === True",
        )

        ft = data["final_test"]
        self.assertEqual(ft["pass_avg_pct"], 70)
        self.assertEqual(ft["min_skill_pct"], 40)
        self.assertRegex(ft["writing"]["word_range"], r"280\s*[–-]\s*350")
        self.assertGreaterEqual(len(ft["listening"]["audio_track_ids"]), 2)

    def test_all_four_levels_shared_question_rubric_and_reference_invariants(self) -> None:
        for lvl in helpers.LEVEL_IDS:
            data = _require_level_data(self, lvl)

            # 1. Shared Question contract & level-wide unique IDs
            questions = _collect_complete_level_questions(data)
            self.assertGreater(len(questions), 20, f"Level '{lvl}' has too few questions: {len(questions)}")
            seen_qids: set[str] = set()
            for loc, q in questions:
                qid = str(q.get("id", "")).strip()
                self.assertTrue(qid, f"{lvl}.{loc}: missing question id")
                self.assertNotIn(qid, seen_qids, f"{lvl}: duplicate question id {qid!r} at {loc}")
                seen_qids.add(qid)
                _check_question_contract(self, f"{lvl}.{loc}", q)

            # 2. Shared 100p Rubric contract & referential resolution
            rubrics = data["rubrics"]
            self.assertGreaterEqual(len(rubrics), 4, f"Level '{lvl}' has too few rubrics")
            rubric_ids: set[str] = set()
            for rub in rubrics:
                rid = rub["id"]
                self.assertNotIn(rid, rubric_ids, f"{lvl}: duplicate rubric id {rid!r}")
                rubric_ids.add(rid)
                _check_rubric_100p_contract(self, f"{lvl}.rubrics[{rid}]", rub)

            referenced_rubrics: list[tuple[str, str]] = []
            for mod in data["modules"]:
                referenced_rubrics.append((f"modules[{mod['id']}]", mod["assessment"]["rubric_id"]))
            for book in data["book_assignments"]:
                referenced_rubrics.append((f"book_assignments[{book['id']}]", book["rubric_id"]))
            referenced_rubrics.append(("final_test.writing", data["final_test"]["writing"]["rubric_id"]))
            referenced_rubrics.append(("final_test.speaking", data["final_test"]["speaking"]["rubric_id"]))

            for src, rid in referenced_rubrics:
                self.assertIn(rid, rubric_ids, f"{lvl}.{src} references unknown rubric_id {rid!r}")

            # 3. Audio track reference resolution
            track_ids = {t["id"] for t in data["listening_tracks"]}
            for mod in data["modules"]:
                atid = mod["assessment"].get("audio_track_id")
                if atid:
                    self.assertIn(atid, track_ids, f"{lvl}.modules[{mod['id']}] unresolved audio_track_id {atid!r}")
            for eu in data["erk_units"]:
                self.assertIn(
                    eu["listening"]["audio_track_id"],
                    track_ids,
                    f"{lvl}.erk_units[{eu['id']}] unresolved audio_track_id",
                )
            for sub in data["erk_subtests"]:
                for atid in sub["listening"]["audio_track_ids"]:
                    self.assertIn(atid, track_ids, f"{lvl}.erk_subtests[{sub['id']}] unresolved audio_track_id {atid!r}")
            for atid in data["final_test"]["listening"]["audio_track_ids"]:
                self.assertIn(atid, track_ids, f"{lvl}.final_test.listening unresolved audio_track_id {atid!r}")


# ---------------------------------------------------------------------------
# Domain 4 — Level Document Bundles: 5 PDF + 5 DOCX × 4 Levels = 40 Files (5 tests)
# ---------------------------------------------------------------------------


class TestDomain4LevelDocumentBundles(unittest.TestCase):
    """Feature #4: Canonical 5 PDF + 5 DOCX deliverables per level (A2, B1, B2, C1)."""

    def test_all_four_levels_canonical_40_pdf_and_docx_files_exist(self) -> None:
        missing: list[str] = []
        legacy_wrong_order: list[str] = []
        found = 0
        for lvl in helpers.LEVEL_IDS:
            cefr = helpers.CEFR_BY_LEVEL[lvl]
            lvl_docs_dir = helpers.DIST_DOCS_DIR / lvl
            if lvl_docs_dir.is_dir():
                for bad in sorted(lvl_docs_dir.glob(f"0*_{cefr}.*")):
                    legacy_wrong_order.append(str(bad.relative_to(helpers.REPO_ROOT)))
            for template in helpers.CANONICAL_LEVEL_DOC_STEMS:
                stem = template.format(CEFR=cefr)
                for ext in (".pdf", ".docx"):
                    target = lvl_docs_dir / f"{stem}{ext}"
                    if not target.is_file() or target.stat().st_size <= 1024:
                        missing.append(str(target.relative_to(helpers.REPO_ROOT)))
                    else:
                        found += 1
        if missing:
            extra = (
                f" Found rejected legacy-order files: {', '.join(legacy_wrong_order[:4])}."
                if legacy_wrong_order
                else ""
            )
            self.fail(
                f"Expected 40 level PDF/DOCX bundle files (found {found}/40). "
                f"Missing ({len(missing)}): {', '.join(missing[:8])}"
                + (" ..." if len(missing) > 8 else "")
                + f".{extra} Build with: python3 scripts/build_docs.py"
            )
        self.assertEqual(found, 40)

    def test_level_01_curriculum_and_02_studentenbundel_valid_and_clean(self) -> None:
        for lvl in helpers.LEVEL_IDS:
            cefr = helpers.CEFR_BY_LEVEL[lvl]
            hint = f"Build {cefr} docs via: python3 scripts/build_docs.py --only {lvl}"
            for template, min_pages in (
                ("{CEFR}_01_Curriculum_Overzicht", 1),
                ("{CEFR}_02_Studentenbundel", 5),
            ):
                stem = template.format(CEFR=cefr)
                base = helpers.DIST_DOCS_DIR / lvl / stem
                pdf_info = _inspect_pdf_or_fail(self, base.with_suffix(".pdf"), hint)
                docx_info = _inspect_docx_or_fail(self, base.with_suffix(".docx"), hint)

                self.assertGreaterEqual(pdf_info["pages"], min_pages, f"{stem}.pdf has too few pages")
                self.assertIn("CC BY-SA 4.0", pdf_info["text"], f"Missing CC BY-SA 4.0 in {stem}.pdf")
                self.assertIn(cefr, pdf_info["text"], f"Missing CEFR code {cefr} in {stem}.pdf")
                self.assertEqual(helpers.scan_formatting_defects(pdf_info["text"]), [], f"Defects in {stem}.pdf")
                self.assertEqual(helpers.scan_formatting_defects(docx_info["text"]), [], f"Defects in {stem}.docx")
                self.assertEqual(
                    helpers.scan_student_confidentiality(pdf_info["text"]),
                    [],
                    f"Confidential leak in {stem}.pdf",
                )
                self.assertEqual(
                    helpers.scan_student_confidentiality(docx_info["text"]),
                    [],
                    f"Confidential leak in {stem}.docx",
                )

    def test_level_03_beoordelingsboekje_portfolio_tracker_attempts_rubrics_signatures(self) -> None:
        meta = helpers.load_curriculum_meta()
        meta_by_id = {lvl["id"]: lvl for lvl in meta["levels"]}

        for lvl in helpers.LEVEL_IDS:
            cefr = helpers.CEFR_BY_LEVEL[lvl]
            hint = f"Build {cefr} docs via: python3 scripts/build_docs.py --only {lvl}"
            stem = f"{cefr}_03_Beoordelingsboekje"
            base = helpers.DIST_DOCS_DIR / lvl / stem
            pdf_info = _inspect_pdf_or_fail(self, base.with_suffix(".pdf"), hint)
            docx_info = _inspect_docx_or_fail(self, base.with_suffix(".docx"), hint)

            self.assertGreaterEqual(pdf_info["pages"], 3, f"{stem}.pdf too short")
            self.assertIn("CC BY-SA 4.0", pdf_info["text"])

            for label, raw in ((f"{stem}.pdf", pdf_info["text"]), (f"{stem}.docx", docx_info["text"])):
                self.assertEqual(helpers.scan_formatting_defects(raw), [], f"Formatting defects in {label}")
                self.assertEqual(helpers.scan_student_confidentiality(raw), [], f"Confidential leak in {label}")
                norm = _normalize_ws(raw).lower()
                # 1. Every portfolio item from curriculum_meta.json appears
                for item in meta_by_id[lvl]["portfolio_items"]:
                    core = _portfolio_core_title(item["title"]).lower()
                    self.assertIn(core, norm, f"{label}: missing portfolio item {core!r} ({item['id']})")
                # 2. 10-week tracker
                self.assertRegex(
                    raw,
                    re.compile(r"\b10\s*(?:weken|weeks?)\b|week\s*10", re.IGNORECASE),
                    f"{label}: missing 10-week tracker",
                )
                # 3. Attempts 1–4
                self.assertRegex(
                    raw,
                    re.compile(r"poging|attempt", re.IGNORECASE),
                    f"{label}: missing attempts columns",
                )
                self.assertRegex(raw, r"\b4\b", f"{label}: missing attempt 4 reference")
                # 4. 100p rubrics
                self.assertRegex(raw, r"\b100\b", f"{label}: missing 100-point rubric scale")
                # 5. Signatures block
                self.assertRegex(
                    raw,
                    re.compile(r"handtekening|signature|paraa?f", re.IGNORECASE),
                    f"{label}: missing student/teacher signature block",
                )

    def test_level_04_docenten_en_toetsmap_confidential_keys_and_transcripts(self) -> None:
        for lvl in helpers.LEVEL_IDS:
            cefr = helpers.CEFR_BY_LEVEL[lvl]
            hint = f"Build {cefr} docs via: python3 scripts/build_docs.py --only {lvl}"
            data = _require_level_data(self, lvl)
            stem = f"{cefr}_04_Docenten_en_Toetsmap"
            base = helpers.DIST_DOCS_DIR / lvl / stem
            pdf_info = _inspect_pdf_or_fail(self, base.with_suffix(".pdf"), hint)
            docx_info = _inspect_docx_or_fail(self, base.with_suffix(".docx"), hint)

            self.assertGreaterEqual(pdf_info["pages"], 4, f"{stem}.pdf unexpectedly short")
            self.assertIn("CC BY-SA 4.0", pdf_info["text"])
            self.assertEqual(helpers.scan_formatting_defects(pdf_info["text"]), [], f"Defects in {stem}.pdf")
            self.assertEqual(helpers.scan_formatting_defects(docx_info["text"]), [], f"Defects in {stem}.docx")

            self.assertEqual(
                helpers.scan_teacher_confidentiality(pdf_info["text"]),
                [],
                f"Missing confidential markers/keys/transcripts in {stem}.pdf",
            )
            self.assertEqual(
                helpers.scan_teacher_confidentiality(docx_info["text"]),
                [],
                f"Missing confidential markers/keys/transcripts in {stem}.docx",
            )

            # Verify at least one real listening dialogue turn appears in the teacher map transcript section
            sample_snippet = next(
                (
                    _normalize_ws(turn["text"])[:35]
                    for tr in data["listening_tracks"]
                    for turn in tr["dialogue"]
                    if len(_normalize_ws(turn["text"])) >= 35
                ),
                None,
            )
            self.assertIsNotNone(sample_snippet, f"{lvl}: no dialogue turn >= 35 chars found")
            assert sample_snippet is not None
            self.assertIn(
                sample_snippet,
                _normalize_ws(pdf_info["text"]),
                f"{stem}.pdf missing listening transcript excerpt {sample_snippet!r}",
            )

    def test_level_05_afsluitende_toets_student_four_skills_and_anti_leak(self) -> None:
        for lvl in helpers.LEVEL_IDS:
            cefr = helpers.CEFR_BY_LEVEL[lvl]
            hint = f"Build {cefr} docs via: python3 scripts/build_docs.py --only {lvl}"
            stem = f"{cefr}_05_Afsluitende_Toets_Student"
            base = helpers.DIST_DOCS_DIR / lvl / stem
            pdf_info = _inspect_pdf_or_fail(self, base.with_suffix(".pdf"), hint)
            docx_info = _inspect_docx_or_fail(self, base.with_suffix(".docx"), hint)

            self.assertGreaterEqual(pdf_info["pages"], 4, f"{stem}.pdf must span >= 4 pages for 4 skills")
            self.assertIn("CC BY-SA 4.0", pdf_info["text"])
            self.assertTrue(docx_info["has_page_break"], f"{stem}.docx must contain real OOXML page breaks")

            for label, raw in ((f"{stem}.pdf", pdf_info["text"]), (f"{stem}.docx", docx_info["text"])):
                self.assertEqual(helpers.scan_formatting_defects(raw), [], f"Defects in {label}")
                self.assertEqual(helpers.scan_student_confidentiality(raw), [], f"Confidential leak in {label}")
                for skill_name, pattern in (
                    ("Reading", r"\b(?:Reading|Lezen)\b"),
                    ("Listening", r"\b(?:Listening|Luisteren)\b"),
                    ("Speaking", r"\b(?:Speaking|Spreken)\b"),
                    ("Writing", r"\b(?:Writing|Schrijven)\b"),
                ):
                    self.assertRegex(raw, re.compile(pattern, re.IGNORECASE), f"{label}: missing {skill_name} section")


# ---------------------------------------------------------------------------
# Domain 5 — Multi-Voice MP3 Audio & SHA-256 Manifests (5 tests)
# ---------------------------------------------------------------------------


class TestDomain5AudioAndManifests(unittest.TestCase):
    """Feature #3: Multi-voice MP3 tracks, bitrate/channel contract, voices, SHA-256 manifests."""

    def test_all_levels_listening_tracks_declare_narrator_and_verified_voices(self) -> None:
        for lvl in helpers.LEVEL_IDS:
            data = _require_level_data(self, lvl)
            tracks = data["listening_tracks"]
            self.assertGreaterEqual(len(tracks), 10, f"Level '{lvl}' has too few listening tracks")
            seen_ids: set[str] = set()
            seen_filenames: set[str] = set()

            for tr in tracks:
                tid = tr["id"]
                fname = tr["audio_filename"]
                self.assertNotIn(tid, seen_ids, f"{lvl}: duplicate track id {tid!r}")
                self.assertNotIn(fname, seen_filenames, f"{lvl}: duplicate audio_filename {fname!r}")
                seen_ids.add(tid)
                seen_filenames.add(fname)
                self.assertTrue(fname.endswith(".mp3"), f"{lvl}.{tid}: audio_filename must end with .mp3")

                speakers = tr["speakers"]
                self.assertIn("Narrator", speakers, f"{lvl}.{tid}: speakers must declare 'Narrator'")
                for spk, voice in speakers.items():
                    self.assertIn(
                        voice,
                        helpers.VERIFIED_TTS_VOICES,
                        f"{lvl}.{tid}: speaker {spk!r} uses unverified voice {voice!r}",
                    )
                for turn in tr["dialogue"]:
                    self.assertIn(turn["speaker"], speakers, f"{lvl}.{tid}: undeclared speaker {turn['speaker']!r}")

                if tr["purpose"] in {"subtest_erk", "final_exam"}:
                    self.assertIs(
                        tr["student_self_study"],
                        False,
                        f"{lvl}.{tid}: confidential {tr['purpose']} track must set student_self_study=False",
                    )

    def test_all_declared_level_mp3_files_exist_and_pass_ffprobe(self) -> None:
        for lvl in helpers.LEVEL_IDS:
            data = _require_level_data(self, lvl)
            hint = f"Build {lvl.upper()} audio via: python3 scripts/build_audio.py --level {lvl}"
            for tr in data["listening_tracks"]:
                mp3_path = helpers.DIST_AUDIO_DIR / lvl / tr["audio_filename"]
                info = _inspect_mp3_or_fail(self, mp3_path, hint)
                self.assertEqual(info["codec_name"], "mp3", f"{lvl}/{tr['audio_filename']}: wrong codec")
                self.assertGreaterEqual(
                    info["duration"],
                    10.0,
                    f"{lvl}/{tr['audio_filename']}: duration {info['duration']:.2f}s < 10.0s",
                )

    def test_mp3_bitrate_and_channel_contracts_by_track_type(self) -> None:
        for lvl in helpers.LEVEL_IDS:
            data = _require_level_data(self, lvl)
            hint = f"Build {lvl.upper()} audio via: python3 scripts/build_audio.py --level {lvl}"
            for tr in data["listening_tracks"]:
                mp3_path = helpers.DIST_AUDIO_DIR / lvl / tr["audio_filename"]
                info = _inspect_mp3_or_fail(self, mp3_path, hint)
                ttype = tr["track_type"]
                if ttype in {"exam_listening", "dictation"}:
                    self.assertTrue(
                        124_000 <= info["bit_rate"] <= 132_000,
                        f"{lvl}/{tr['audio_filename']} ({ttype}): expected ~128000 bps, got {info['bit_rate']}",
                    )
                    if ttype == "exam_listening":
                        self.assertIs(
                            tr["play_twice"],
                            True,
                            f"{lvl}/{tr['id']}: exam_listening track must set play_twice=True",
                        )
                elif ttype == "practice_listening":
                    self.assertTrue(
                        92_000 <= info["bit_rate"] <= 100_000,
                        f"{lvl}/{tr['audio_filename']} (practice_listening): expected ~96000 bps, got {info['bit_rate']}",
                    )
                    self.assertEqual(
                        info["channels"],
                        1,
                        f"{lvl}/{tr['audio_filename']} (practice_listening): expected mono (1 channel), got {info['channels']}",
                    )
                else:
                    self.fail(f"{lvl}/{tr['id']}: unknown track_type {ttype!r}")

    def test_audio_track_coverage_across_erk_dictation_subtests_and_final_exams(self) -> None:
        expected_min = {
            "a2": {"practice_erk": 8, "final_exam": 2},
            "b1": {"practice_erk": 10, "practice_dictation": 1, "final_exam": 2},
            "b2": {"practice_erk": 10, "subtest_erk": 2, "final_exam": 2},
            "c1": {"practice_erk": 14, "subtest_erk": 3, "final_exam": 2},
        }
        for lvl, minimums in expected_min.items():
            data = _require_level_data(self, lvl)
            counts: dict[str, int] = {}
            for tr in data["listening_tracks"]:
                p = tr["purpose"]
                counts[p] = counts.get(p, 0) + 1
            for purpose, min_cnt in minimums.items():
                self.assertGreaterEqual(
                    counts.get(purpose, 0),
                    min_cnt,
                    f"Level '{lvl}' expected >= {min_cnt} tracks with purpose={purpose!r}, got {counts.get(purpose, 0)}",
                )
            if lvl == "a2":
                a2_practice = [t for t in data["listening_tracks"] if t["purpose"] == "practice_erk"]
                self.assertTrue(
                    all(str(t.get("speech_rate", "")).startswith("-") for t in a2_practice),
                    "A2 ERK practice tracks must specify a slower negative speech_rate (e.g. '-10%')",
                )

    def test_per_level_audio_sha256_manifests_valid_and_complete(self) -> None:
        sha256_re = re.compile(r"^[0-9a-f]{64}$", re.IGNORECASE)
        for lvl in helpers.LEVEL_IDS:
            data = _require_level_data(self, lvl)
            manifest_path = _require_file(
                self,
                helpers.DIST_AUDIO_DIR / lvl / ".audio_manifest.json",
                f"Generate {lvl.upper()} audio manifest via: python3 scripts/build_audio.py --level {lvl}",
            )
            try:
                manifest = helpers.load_json(manifest_path)
            except (FileNotFoundError, json.JSONDecodeError) as exc:
                self.fail(f"Invalid JSON in {manifest_path}: {exc}")
            self.assertIsInstance(manifest, dict, f"{manifest_path} must be a JSON object")
            entries = manifest.get("tracks") if isinstance(manifest.get("tracks"), dict) else manifest

            for tr in data["listening_tracks"]:
                raw_entry = entries.get(tr["id"]) or entries.get(tr["audio_filename"])
                self.assertIsNotNone(
                    raw_entry,
                    f"{manifest_path.name} missing entry for track {tr['id']!r} / {tr['audio_filename']!r}",
                )
                if isinstance(raw_entry, str):
                    digest = raw_entry
                elif isinstance(raw_entry, dict):
                    digest = str(
                        raw_entry.get("sha256")
                        or raw_entry.get("hash")
                        or raw_entry.get("content_hash")
                        or ""
                    )
                else:
                    digest = ""
                self.assertRegex(
                    digest,
                    sha256_re,
                    f"{manifest_path.name} entry for {tr['id']!r} lacks valid 64-hex SHA-256 digest: {raw_entry!r}",
                )


# ---------------------------------------------------------------------------
# Domain 6 — Canvas Common Cartridge .imscc Packages (5 tests)
# ---------------------------------------------------------------------------


class TestDomain6CanvasCartridges(unittest.TestCase):
    """Feature #5: Level Canvas Common Cartridge 1.1 (.imscc) packages for A2–C1."""

    def _inspect_level_imscc(self, level_id: str) -> dict[str, Any]:
        imscc_path = helpers.DIST_CANVAS_DIR / helpers.CANONICAL_IMSCC_BY_LEVEL[level_id]
        return _inspect_imscc_or_fail(
            self,
            imscc_path,
            f"Build {level_id.upper()} Canvas package via: python3 scripts/build_canvas.py --only {level_id}",
        )

    def test_all_four_level_imscc_packages_exist_and_valid_cc11_xml(self) -> None:
        for lvl in helpers.LEVEL_IDS:
            info = self._inspect_level_imscc(lvl)
            self.assertEqual(info["schema"], "IMS Common Cartridge", f"{lvl}: wrong IMS schema")
            self.assertEqual(info["schemaversion"], "1.1.0", f"{lvl}: wrong IMS schema version")
            missing_hrefs = [h for h in info["manifest_hrefs"] if h not in info["file_set"]]
            self.assertEqual(missing_hrefs, [], f"{lvl} IMSCC broken manifest hrefs: {missing_hrefs}")
            for ref in info["org_identifierrefs"] + info["dependency_refs"]:
                self.assertIn(ref, info["resource_ids"], f"{lvl} IMSCC unresolved ref: {ref}")

    def test_level_imscc_exact_seven_module_structure(self) -> None:
        module_slot_patterns = (
            r"start|uitleg|overview|intro",
            r"basis|schrijv|writing|present|speak",
            r"vocab|woordenschat|colloc",
            r"gramma",
            r"erk|cefr|vaardigh|skills",
            r"boek|book|reading",
            r"afsluitende|final",
        )
        for lvl in helpers.LEVEL_IDS:
            info = self._inspect_level_imscc(lvl)
            modules = info["modules"]
            self.assertEqual(
                len(modules),
                7,
                f"{lvl} IMSCC expected exactly 7 Canvas modules, got {len(modules)}: {[m['title'] for m in modules]}",
            )
            for idx, (mod, pat) in enumerate(zip(modules, module_slot_patterns), start=1):
                self.assertRegex(
                    mod["title"],
                    re.compile(pat, re.IGNORECASE),
                    f"{lvl} IMSCC Module {idx} title {mod['title']!r} does not match expected slot /{pat}/i",
                )
                self.assertGreater(len(mod["items"]), 0, f"{lvl} IMSCC Module {idx} ({mod['title']}) has 0 items")
                for it in mod["items"]:
                    self.assertIn(
                        it["identifierref"],
                        info["resource_ids"],
                        f"{lvl} IMSCC Module {idx} item {it['title']!r} has unresolved ref {it['identifierref']!r}",
                    )

    def test_level_imscc_embedded_mp3_audio_and_filebase_resolution(self) -> None:
        for lvl in helpers.LEVEL_IDS:
            data = _require_level_data(self, lvl)
            info = self._inspect_level_imscc(lvl)
            self.assertGreater(len(info["audio_ref_paths"]), 0, f"{lvl} IMSCC contains no $IMS-CC-FILEBASE$ audio refs")
            for rel_path in info["audio_ref_paths"]:
                self.assertIn(
                    f"web_resources/{rel_path}",
                    info["file_set"],
                    f"{lvl} IMSCC references missing embedded audio: web_resources/{rel_path}",
                )
            for tr in data["listening_tracks"]:
                expected_entry = f"web_resources/audio/{tr['audio_filename']}"
                self.assertIn(
                    expected_entry,
                    info["file_set"],
                    f"{lvl} IMSCC missing declared listening track MP3: {expected_entry}",
                )

    def test_level_imscc_qti_quiz_settings_and_valid_correct_idents(self) -> None:
        for lvl in helpers.LEVEL_IDS:
            info = self._inspect_level_imscc(lvl)
            assessments = info["assessments"]
            self.assertGreaterEqual(len(assessments), 4, f"{lvl} IMSCC has too few QTI quizzes")

            practice_quizzes = [q for q in assessments if q["quiz_type"] == "practice_quiz"]
            summative_quizzes = [q for q in assessments if q["quiz_type"] == "assignment"]
            self.assertGreater(len(practice_quizzes), 0, f"{lvl} IMSCC missing practice_quiz QTI assessments")
            self.assertGreater(len(summative_quizzes), 0, f"{lvl} IMSCC missing summative assignment QTI assessments")

            for pq in practice_quizzes:
                self.assertEqual(pq["allowed_attempts"], "-1", f"{lvl} practice quiz {pq['title']} attempts != -1")
                self.assertEqual(
                    pq["show_correct_answers"],
                    "true",
                    f"{lvl} practice quiz {pq['title']} must show_correct_answers=true",
                )

            for sq in summative_quizzes:
                self.assertIn(
                    sq["allowed_attempts"],
                    {"1", "4"},
                    f"{lvl} summative quiz {sq['title']} unexpected allowed_attempts={sq['allowed_attempts']!r}",
                )
                self.assertEqual(
                    sq["show_correct_answers"],
                    "false",
                    f"{lvl} summative quiz {sq['title']} must set show_correct_answers=false",
                )

            final_exam_quizzes = [q for q in summative_quizzes if q["allowed_attempts"] == "1"]
            self.assertGreater(len(final_exam_quizzes), 0, f"{lvl} IMSCC missing Final Exam quizzes (attempts=1)")

            for quiz in assessments:
                self.assertGreater(len(quiz["items"]), 0, f"{lvl} QTI quiz {quiz['title']} has 0 items")
                for item in quiz["items"]:
                    qtype = item["question_type"]
                    if qtype in {"multiple_choice_question", "true_false_question"}:
                        self.assertTrue(
                            bool(item["correct_idents"]) and all(c.strip() for c in item["correct_idents"]),
                            f"{lvl} QTI {item['ident']} empty or blank correct_ident",
                        )
                        for cid in item["correct_idents"]:
                            self.assertIn(
                                cid,
                                item["response_labels"],
                                f"{lvl} QTI {item['ident']} correct_ident {cid!r} not in {item['response_labels']}",
                            )
                    elif qtype == "short_answer_question":
                        self.assertTrue(
                            bool(item["correct_idents"]) and all(c.strip() for c in item["correct_idents"]),
                            f"{lvl} QTI fill_blank/short_answer_question {item['ident']} has empty or blank varequal",
                        )

    def test_level_imscc_assignments_rubrics_use_for_grading_and_unpublished_security(self) -> None:
        for lvl in helpers.LEVEL_IDS:
            info = self._inspect_level_imscc(lvl)
            rubrics = info["rubrics"]
            self.assertGreaterEqual(len(rubrics), 4, f"{lvl} IMSCC missing 100p rubrics")
            rubric_ids = {r["identifier"] for r in rubrics}
            for rub in rubrics:
                self.assertEqual(rub["points_possible"], 100.0, f"{lvl} rubric {rub['identifier']} != 100p")
                self.assertEqual(sum(c["points"] for c in rub["criteria"]), 100.0)
                for crit in rub["criteria"]:
                    rpts = [r["points"] for r in crit["ratings"]]
                    self.assertEqual(rpts, sorted(rpts, reverse=True))
                    self.assertEqual(rpts[0], crit["points"])
                    self.assertEqual(rpts[-1], 0.0)

            rubric_linked = [a for a in info["assignments"] if a["rubric_identifierref"]]
            self.assertGreaterEqual(len(rubric_linked), 4, f"{lvl} IMSCC has too few rubric-linked assignments")
            for assign in rubric_linked:
                self.assertIn(
                    assign["rubric_identifierref"],
                    rubric_ids,
                    f"{lvl} assignment {assign['title']} references unknown rubric {assign['rubric_identifierref']!r}",
                )
                self.assertEqual(
                    assign["rubric_use_for_grading"],
                    "true",
                    f"{lvl} assignment {assign['title']} must set <rubric_use_for_grading>true</rubric_use_for_grading>",
                )

            # All [DOCENT] items, summative assignment quizzes, and ALL Module 7 items must be unpublished
            mod_items_by_ref = {
                it["identifierref"]: it
                for mod in info["modules"]
                for it in mod["items"]
            }
            docent_items = [
                it
                for mod in info["modules"]
                for it in mod["items"]
                if "[DOCENT]" in it["title"].upper()
            ]
            self.assertGreater(len(docent_items), 0, f"{lvl} IMSCC expected at least one [DOCENT] item")
            for it in docent_items:
                self.assertEqual(
                    it["workflow_state"],
                    "unpublished",
                    f"{lvl} IMSCC [DOCENT] item published: {it['title']}",
                )

            for wp in info["wiki_pages"]:
                if "[DOCENT]" in wp["title"].upper() or "docent" in wp["href"].lower():
                    self.assertEqual(
                        wp["meta_workflow_state"],
                        "unpublished",
                        f"{lvl} IMSCC [DOCENT] wiki page missing <meta name='workflow_state' content='unpublished'>: {wp['href']}",
                    )

            for quiz in info["assessments"]:
                if quiz["quiz_type"] == "assignment":
                    if quiz["workflow_state"] is not None:
                        self.assertEqual(
                            quiz["workflow_state"],
                            "unpublished",
                            f"{lvl} IMSCC summative quiz published in assessment_meta.xml: {quiz['title']}",
                        )
                    mod_it = mod_items_by_ref.get(quiz["identifier"])
                    if mod_it is not None:
                        self.assertEqual(
                            mod_it["workflow_state"],
                            "unpublished",
                            f"{lvl} IMSCC summative quiz published in module_meta.xml: {quiz['title']}",
                        )

            self.assertGreaterEqual(
                len(info["modules"]),
                7,
                f"{lvl} IMSCC expected >= 7 modules, found {len(info['modules'])}",
            )
            mod7 = info["modules"][6]
            for it in mod7["items"]:
                self.assertEqual(
                    it["workflow_state"],
                    "unpublished",
                    f"{lvl} IMSCC Module 7 item must be unpublished: {it['title']}",
                )


# ---------------------------------------------------------------------------
# Domain 7 — Student-Safe Webapp Data Bridge & Live Playwright Chromium Views (7 tests)
# ---------------------------------------------------------------------------


class TestDomain7WebappDataBridge(unittest.TestCase):
    """Feature #7: Student-safe generated JSON data bridge in app/src/data/generated/."""

    def test_generated_webapp_data_files_exist_and_strictly_student_safe(self) -> None:
        hint = "Run Milestone 2A/3 data bridge: python3 scripts/build_webapp_data.py"
        gen_dir = helpers.APP_GENERATED_DATA_DIR

        # 1. curriculum_meta.json
        cm_path = _require_file(self, gen_dir / "curriculum_meta.json", hint)
        gen_cm = helpers.load_json(cm_path)
        src_cm = helpers.load_curriculum_meta()
        self.assertEqual(gen_cm.get("rules"), src_cm["rules"])
        self.assertEqual(
            [lvl["id"] for lvl in gen_cm.get("levels") or []],
            list(helpers.LEVEL_IDS),
        )
        levels_avail = gen_cm.get("levels_available")
        self.assertIsInstance(levels_avail, list, "generated curriculum_meta.json must expose levels_available[]")
        self.assertEqual(
            set(levels_avail),
            set(helpers.LEVEL_IDS),
            f"Expected all 4 levels in levels_available, got {levels_avail}",
        )

        # 2. placement_meta.json (tracks, thresholds, 4×100p rubrics, zero reading/listening keys)
        pm_path = _require_file(self, gen_dir / "placement_meta.json", hint)
        gen_pm = helpers.load_json(pm_path)
        self.assertEqual(
            gen_pm.get("scoring_rules"),
            {"promote_min_pct": 70, "keep_min_pct": 50, "demote_below_pct": 50},
        )
        pm_tracks = gen_pm.get("tracks") or []
        self.assertEqual({t["id"] for t in pm_tracks}, {"regulier_b1", "hoog_b2"})
        for pmt in pm_tracks:
            for skill in ("writing", "speaking"):
                rub = (pmt.get(skill) or {}).get("rubric")
                self.assertIsInstance(rub, dict, f"placement_meta.json missing {pmt['id']}.{skill}.rubric")
                self.assertEqual(rub.get("total_points"), 100)
        pm_serialized = json.dumps(gen_pm, ensure_ascii=False)
        niveaumeting_cfg = helpers.load_niveaumeting_config()
        for track in niveaumeting_cfg["tracks"]:
            for passage in track["reading"]["passages"]:
                for q in passage["questions"]:
                    exp = q.get("explanation", "")
                    if len(exp) >= 30:
                        self.assertNotIn(exp, pm_serialized, "Placement reading explanation leaked into placement_meta.json")
            for lt in track["listening"]["tracks"]:
                for turn in lt["dialogue"]:
                    snip = turn["text"][:35]
                    if len(snip) >= 35:
                        self.assertNotIn(snip, pm_serialized, "Placement dialogue leaked into placement_meta.json")

        # 3. rubrics_index.json
        ri_path = _require_file(self, gen_dir / "rubrics_index.json", hint)
        gen_ri = helpers.load_json(ri_path)
        self.assertIsInstance(gen_ri, dict)
        rubric_entries = gen_ri.get("by_id") if isinstance(gen_ri.get("by_id"), dict) else gen_ri
        self.assertGreaterEqual(len(rubric_entries), 4, "rubrics_index.json must contain 100p rubrics")
        for rid, rub in rubric_entries.items():
            if isinstance(rub, dict) and "total_points" in rub:
                self.assertEqual(rub["total_points"], 100, f"rubrics_index.json[{rid}] total_points != 100")

        # 4. self_study_{a2,b1,b2,c1}.json
        forbidden_top_keys = {"vocabulary_tests", "grammar_tests", "erk_subtests", "final_test"}
        for lvl in helpers.LEVEL_IDS:
            ss_path = _require_file(self, gen_dir / f"self_study_{lvl}.json", hint)
            ss = helpers.load_json(ss_path)
            leaked_keys = forbidden_top_keys.intersection(ss.keys())
            self.assertEqual(leaked_keys, set(), f"self_study_{lvl}.json leaked confidential keys: {leaked_keys}")
            self.assertGreater(len(ss.get("vocabulary_units") or []), 0)
            self.assertGreater(len(ss.get("grammar_units") or []), 0)
            self.assertGreater(len(ss.get("erk_units") or []), 0)
            for cmod in ss.get("collocation_modules") or []:
                self.assertNotIn("test", cmod, f"self_study_{lvl}.json leaked collocation summative test")
            tracks = ss.get("listening_tracks") or []
            self.assertGreater(len(tracks), 0, f"self_study_{lvl}.json missing practice listening_tracks")
            for tr in tracks:
                self.assertIs(
                    tr.get("student_self_study"),
                    True,
                    f"self_study_{lvl}.json leaked non-self-study track {tr.get('id')!r}",
                )


class TestDomain7WebappChromiumViews(helpers.WebappTestCase):
    """Features #16–#23: Live headless Chromium verification of all 3 Niveaugroepen Tool views."""

    def _select_placement_track(self, track_id: str) -> None:
        """Select a placement track via `<select>` or segmented button/tab/radio controls."""
        track_sel = self.page.get_by_test_id("placement-track-select")
        track_sel.wait_for(state="visible")
        tag = track_sel.evaluate("el => el.tagName.toUpperCase()")
        if tag == "SELECT" or track_sel.locator("select").count() > 0:
            self.select_dropdown_matching(track_sel, re.escape(track_id))
            return
        pat = r"regulier|b1" if track_id == "regulier_b1" else r"hoog|tweetalig|b2"
        btn = track_sel.locator("button, [role='tab'], [role='radio'], label").filter(
            has_text=re.compile(pat, re.IGNORECASE)
        )
        if btn.count() == 0:
            self.fail(f"Could not select track {track_id!r} in [data-testid='placement-track-select'].")
        btn.first.click()

    def _select_all_rubric_criteria_passing(self, modal: Any = None) -> None:
        """Select one passing (highest-point) band for EVERY visible rubric criterion inside the open rubric modal."""
        del modal  # Always anchor strictly to rubric-save-btn so hidden/other dialogs cannot hijack scope.
        save_btn = self.page.get_by_test_id("rubric-save-btn")
        anchored = self.page.locator("[role='dialog'], .modal, [data-testid='rubric-modal']").filter(has=save_btn)
        if anchored.count() > 0 and anchored.last.is_visible():
            scope = anchored.last
        else:
            overlay = save_btn.locator("xpath=ancestor::div[contains(@class,'fixed') or contains(@class,'modal')][1]")
            if overlay.count() > 0 and overlay.is_visible():
                scope = overlay
            else:
                scope = self.page.locator("body")

        radio_names: list[str] = scope.evaluate(
            """root => {
                const radios = Array.from(root.querySelectorAll('input[type="radio"]'))
                    .filter(r => r.offsetParent !== null && !r.disabled);
                return Array.from(new Set(radios.map(r => r.name).filter(Boolean)));
            }"""
        )
        if radio_names:
            for rname in radio_names:
                radios = scope.locator(f"input[type='radio'][name='{rname}']")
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
            return

        selects = scope.locator(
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
        if updated_selects > 0:
            return

        clicked_count: int = scope.evaluate(
            """root => {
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
                const btns = Array.from(root.querySelectorAll('button'))
                    .filter(b => b.offsetParent !== null && !b.disabled)
                    .filter(b => b.getAttribute('data-testid') !== 'rubric-save-btn')
                    .filter(b => !/annuleer|cancel|sluit|close|opslaan|save|reset/i.test(txtOf(b)));
                const byParent = new Map();
                for (const b of btns) {
                    const parent = b.closest('tr, fieldset, [data-criterion]') || b.parentElement;
                    if (!parent) continue;
                    if (!byParent.has(parent)) byParent.set(parent, []);
                    byParent.get(parent).push(b);
                }
                let clicked = 0;
                for (const group of byParent.values()) {
                    if (group.length < 2) continue;
                    let bestBtn = group[0], bestPts = -1;
                    for (const b of group) {
                        const txt = txtOf(b);
                        const m = txt.match(/\\b(\\d{1,3})\\s*(?:p\\b|pt|pts|ptn|punten|points|\\/\\s*\\d+)/i) || txt.match(/\\b(\\d{1,3})\\b/);
                        const pts = m ? parseInt(m[1], 10) : -1;
                        if (pts > bestPts) { bestPts = pts; bestBtn = b; }
                    }
                    bestBtn.click();
                    clicked++;
                }
                return clicked;
            }"""
        )
        if clicked_count == 0:
            band_btns = scope.locator("button:not([data-testid='rubric-save-btn'])").filter(
                has_text=re.compile(r"\b\d+\s*(?:p|pt|pts|punten)?\b", re.IGNORECASE)
            )
            if band_btns.count() > 0:
                band_btns.first.click()

    def _answer_visible_quiz_questions(self) -> None:
        """Answer all visible radio groups, MCQ/TF option buttons, and text/fill-blank inputs."""
        self.page.evaluate(
            """() => {
                const seenRadioNames = new Set();
                for (const radio of Array.from(document.querySelectorAll('input[type="radio"]'))) {
                    if (radio.offsetParent === null || radio.disabled) continue;
                    const key = radio.name || Math.random().toString();
                    if (seenRadioNames.has(key)) continue;
                    seenRadioNames.add(key);
                    radio.click();
                }
                for (const inp of Array.from(document.querySelectorAll('input[type="text"], input:not([type])'))) {
                    if (inp.offsetParent === null || inp.disabled || inp.readOnly) continue;
                    if (!inp.value) {
                        const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
                        setter.call(inp, 'example');
                        inp.dispatchEvent(new Event('input', { bubbles: true }));
                        inp.dispatchEvent(new Event('change', { bubbles: true }));
                    }
                }
            }"""
        )
        if self.page.locator("input[type='radio']:visible").count() == 0:
            self.page.evaluate(
                """() => {
                    const blocks = Array.from(document.querySelectorAll('fieldset, [data-question-id], article, li'));
                    for (const block of blocks) {
                        const opts = Array.from(block.querySelectorAll('button'))
                            .filter(b => b.offsetParent !== null && !b.disabled)
                            .filter(b => !b.getAttribute('data-testid'))
                            .filter(b => /^[A-D][.):\\s]|^(?:True|False|Waar|Onwaar)\\b/i.test((b.textContent || '').trim()));
                        if (opts.length >= 2) opts[0].click();
                    }
                }"""
            )

    def _enroll_student_from_placement(
        self,
        student_name: str,
        track_id: str,
        scores: tuple[int, int, int, int],
    ) -> str:
        """Drive View 1 Placement UI to add a student, enter 4 scores, and 1-click enroll into View 2."""
        self.switch_role("Docent")
        self.navigate_to("nav-placement")
        self._select_placement_track(track_id)

        rows = self.page.locator("[data-testid^='placement-row-']")
        before_count = rows.count()
        self.page.get_by_test_id("placement-add-btn").click()
        self.assertEqual(
            rows.count(),
            before_count + 1,
            "Clicking placement-add-btn did not add a new placement row.",
        )

        new_row = rows.last
        row_testid = new_row.get_attribute("data-testid") or ""
        student_id = row_testid.removeprefix("placement-row-")
        self.assertTrue(student_id, f"Malformed placement row data-testid: {row_testid!r}")

        # Populate name input if present
        name_input = new_row.locator(
            "input[type='text'], input:not([type]), input[name*='name' i], "
            "input[aria-label*='naam' i], input[aria-label*='name' i]"
        )
        if name_input.count() > 0:
            name_input.first.fill(student_name)

        self.fill_placement_row_scores(new_row, *scores)
        enroll_btn = self.page.get_by_test_id(f"placement-enroll-{student_id}")
        enroll_btn.wait_for(state="visible")
        enroll_btn.click()
        return student_id

    def _open_portfolio_for_student(self, student_name: str) -> None:
        self.navigate_to("nav-portfolio")
        selector = self.page.get_by_test_id("portfolio-student-select")
        selector.wait_for(state="visible")
        self.select_dropdown_matching(selector, re.escape(student_name))

    def test_webapp_shell_loads_navigation_tabs_and_role_switcher_zero_errors(self) -> None:
        body_text = (self.page.locator("body").inner_text() or "").strip()
        self.assertGreater(len(body_text), 40, "Webapp rendered empty body")
        self.assertIn("Engels op Niveau", body_text)

        for nav_id in ("nav-placement", "nav-portfolio", "nav-selfstudy"):
            tab = self.page.get_by_test_id(nav_id)
            tab.wait_for(state="visible")
            tab.click()

        for role in ("Docent", "Student", "SLB", "Docent"):
            self.switch_role(role)

        self.assert_no_browser_errors()

    def test_view1_placement_regulier_b1_scoring_override_enroll_csv_and_print(self) -> None:
        self.switch_role("Docent")
        self.navigate_to("nav-placement")

        self._select_placement_track("regulier_b1")

        rows = self.page.locator("[data-testid^='placement-row-']")
        before = rows.count()
        self.page.get_by_test_id("placement-add-btn").click()
        self.assertEqual(rows.count(), before + 1)

        row = rows.last
        row_testid = row.get_attribute("data-testid") or ""
        sid = row_testid.removeprefix("placement-row-")
        self.assertTrue(sid)

        self.fill_placement_row_scores(row, 75, 75, 75, 75)
        row_text = row.inner_text()
        self.assertRegex(row_text, r"\b75(?:[.,]0+)?\s*%?", f"Expected mean 75% in row text: {row_text!r}")
        self.assertRegex(row_text, r"\bB2\b", f"Expected B2 placement recommendation for 75% on regulier_b1: {row_text!r}")

        override_ctrl = self.page.get_by_test_id(f"placement-override-{sid}")
        override_ctrl.wait_for(state="visible")
        override_tag = override_ctrl.evaluate("el => el.tagName.toUpperCase()")
        if override_tag == "SELECT" or override_ctrl.locator("select").count() > 0:
            self.select_dropdown_matching(override_ctrl, r"\bB1\b")
            self.select_dropdown_matching(override_ctrl, r"\bB2\b|auto|advies|^$")
        else:
            self.assertTrue(override_ctrl.is_enabled(), "placement-override control should be enabled in Docent mode")

        enroll_ctrl = self.page.get_by_test_id(f"placement-enroll-{sid}")
        enroll_ctrl.wait_for(state="visible")
        self.assertTrue(enroll_ctrl.is_enabled(), "placement-enroll control should be enabled for complete row")

        export_btn = self.page.get_by_test_id("placement-csv-export")
        export_btn.wait_for(state="visible")
        fname, raw_csv = self.download_and_read_bytes(export_btn)
        self.assertTrue(fname.lower().endswith(".csv"), f"Expected .csv download, got {fname!r}")
        self.assertTrue(raw_csv.startswith(b"\xef\xbb\xbf"), "Placement CSV export must begin with UTF-8 BOM")

        print_btn = self.page.get_by_test_id("placement-print-btn")
        print_btn.wait_for(state="visible")
        self.expect_print_view_clean()
        self.assert_no_browser_errors()

    def test_view2_portfolio_renders_all_32_items_across_a2_b1_b2_c1(self) -> None:
        meta = helpers.load_curriculum_meta()
        items_by_level = {
            lvl["id"]: [it["id"] for it in lvl["portfolio_items"]]
            for lvl in meta["levels"]
        }
        enroll_vectors = (
            ("a2", "T1 Starter A2", "regulier_b1", (40, 40, 40, 40)),
            ("b1", "T1 Apprentice B1", "regulier_b1", (60, 60, 60, 60)),
            ("b2", "T1 Mastery B2", "regulier_b1", (80, 80, 80, 80)),
            ("c1", "T1 Perfectionist C1", "hoog_b2", (80, 80, 80, 80)),
        )

        rendered_total = 0
        for lvl, student_name, track_id, scores in enroll_vectors:
            self._enroll_student_from_placement(student_name, track_id, scores)
            self._open_portfolio_for_student(student_name)

            for item_id in items_by_level[lvl]:
                card = self.page.get_by_test_id(f"portfolio-item-{item_id}")
                card.wait_for(state="visible")
                rendered_total += 1

        self.assertEqual(rendered_total, 32)
        self.page.get_by_test_id("portfolio-weeks-input").wait_for(state="visible")
        for skill in ("reading", "listening", "speaking", "writing"):
            self.page.get_by_test_id(f"final-exam-skill-{skill}").wait_for(state="visible")
        self.page.get_by_test_id("progression-status-badge").wait_for(state="visible")
        self.page.get_by_test_id("certificate-print-btn").wait_for(state="visible")
        self.page.get_by_test_id("portfolio-csv-export").wait_for(state="visible")
        self.assert_no_browser_errors()

    def test_view2_portfolio_interactive_100p_rubric_modal_and_exports(self) -> None:
        self._enroll_student_from_placement("T1 Rubric Student", "regulier_b1", (60, 60, 60, 60))
        self._open_portfolio_for_student("T1 Rubric Student")

        self.fill_number_control(self.page.get_by_test_id("portfolio-weeks-input"), 10)

        rubric_triggers = self.page.locator("[data-testid^='rubric-modal-open-']")
        self.assertGreater(
            rubric_triggers.count(),
            0,
            "Expected at least one visible rubric-modal-open-* button in View 2 Portfolio.",
        )
        rubric_triggers.first.click()

        save_btn = self.page.get_by_test_id("rubric-save-btn")
        save_btn.wait_for(state="visible")

        # Select one passing rating band per rubric criterion before clicking save
        self._select_all_rubric_criteria_passing()
        save_btn.click()

        fname, raw_csv = self.download_and_read_bytes(self.page.get_by_test_id("portfolio-csv-export"))
        self.assertTrue(fname.lower().endswith(".csv"))
        self.assertTrue(raw_csv.startswith(b"\xef\xbb\xbf"), "Portfolio CSV export must begin with UTF-8 BOM")

        self.expect_print_view_clean()
        self.assert_no_browser_errors()

    def test_view3_selfstudy_level_switching_and_flashcards(self) -> None:
        self.navigate_to("nav-selfstudy")
        for lvl in helpers.LEVEL_IDS:
            btn = self.page.get_by_test_id(f"selfstudy-level-{lvl}")
            btn.wait_for(state="visible")
            btn.click()

        self.page.get_by_test_id("selfstudy-level-b1").click()
        self.page.get_by_test_id("selfstudy-tab-flashcards").click()

        flip_btn = self.page.get_by_test_id("flashcard-flip-btn")
        flip_btn.wait_for(state="visible")
        before_text = self.page.locator("main, [role='main'], body").first.inner_text()
        flip_btn.click()
        after_text = self.page.locator("main, [role='main'], body").first.inner_text()
        self.assertNotEqual(
            before_text.strip(),
            after_text.strip(),
            "Clicking flashcard-flip-btn did not visibly flip or update flashcard content.",
        )
        self.assert_no_browser_errors()

    def test_view3_selfstudy_practice_quiz_and_listening_player_transcript(self) -> None:
        self.navigate_to("nav-selfstudy")
        self.page.get_by_test_id("selfstudy-level-b1").click()

        # 1. Practice quiz submit & feedback (answer all visible questions first)
        self.page.get_by_test_id("selfstudy-tab-quizzes").click()
        submit_btn = self.page.get_by_test_id("quiz-submit-btn")
        submit_btn.wait_for(state="visible")
        self._answer_visible_quiz_questions()
        before_quiz_text = self.page.locator("main, [role='main'], body").first.inner_text()
        submit_btn.click()
        after_quiz_text = self.page.locator("main, [role='main'], body").first.inner_text()
        self.assertNotEqual(
            before_quiz_text.strip(),
            after_quiz_text.strip(),
            "Clicking quiz-submit-btn did not display grading feedback.",
        )

        # 2. Listening MP3 player & transcript toggle
        self.page.get_by_test_id("selfstudy-tab-listening").click()
        player_loc = self.page.get_by_test_id("listening-audio-player")
        player_loc.wait_for(state="visible")

        audio_src = player_loc.evaluate(
            """el => {
                const audio = el.tagName === 'AUDIO' ? el : el.querySelector('audio');
                if (!audio) return '';
                if (audio.currentSrc) return audio.currentSrc;
                if (audio.getAttribute('src')) return audio.getAttribute('src');
                const srcEl = audio.querySelector('source');
                return srcEl ? (srcEl.getAttribute('src') || '') : '';
            }"""
        )
        self.assertTrue(audio_src, "listening-audio-player must expose a non-empty <audio> src")
        self.assertIn("/audio/", audio_src, f"Expected practice audio served under /audio/, got {audio_src!r}")

        # Verify the referenced practice MP3 actually resolves HTTP 200 on the preview server
        full_audio_url = audio_src if audio_src.startswith("http") else f"{self.base_url.rstrip('/')}/{audio_src.lstrip('/')}"
        with urllib.request.urlopen(full_audio_url, timeout=5) as resp:
            self.assertEqual(resp.status, 200, f"Practice audio URL {full_audio_url} failed with status {resp.status}")

        # Answer visible listening questions and submit if a submit button is gating the transcript toggle
        listening_submit = self.page.get_by_test_id("quiz-submit-btn")
        if listening_submit.count() > 0 and listening_submit.first.is_visible():
            self._answer_visible_quiz_questions()
            listening_submit.first.click()

        transcript_toggle = self.page.get_by_test_id("listening-transcript-toggle")
        transcript_toggle.wait_for(state="visible")
        before_tr = self.page.locator("main, [role='main'], body").first.inner_text()
        transcript_toggle.click()
        after_tr = self.page.locator("main, [role='main'], body").first.inner_text()
        self.assertNotEqual(
            before_tr.strip(),
            after_tr.strip(),
            "Clicking listening-transcript-toggle did not reveal or toggle the transcript.",
        )
        self.assert_no_browser_errors()


if __name__ == "__main__":
    unittest.main()

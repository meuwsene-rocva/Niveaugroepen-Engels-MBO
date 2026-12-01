#!/usr/bin/env python3
"""Validate all curriculum, placement, and level content in content/."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

try:
    from level_loader import (
        LEVEL_ORDER,
        LevelLoadError,
        VERIFIED_EN_VOICES,
        VERIFIED_ENGLISH_VOICES,
        discover_levels,
        load_level,
    )
except ImportError:
    from scripts.level_loader import (
        LEVEL_ORDER,
        LevelLoadError,
        VERIFIED_EN_VOICES,
        VERIFIED_ENGLISH_VOICES,
        discover_levels,
        load_level,
    )

ROOT: Path = Path(__file__).resolve().parent.parent
CONTENT: Path = ROOT / "content"
SCHEMA: Path = CONTENT / "schema"

EXPECTED_LANG_MODE: dict[str, str] = {
    "a2": "bilingual_nl_en",
    "b1": "en_with_nl_grammar",
    "b2": "en_only",
    "c1": "en_academic",
}

WEIGHTED_RUBRIC_SECTIONS: dict[str, dict[str, int]] = {
    "b2_pechakucha": {"script": 20, "live": 80},
    "b2_book2": {"prep": 50, "live": 50},
}

PLACEHOLDER_PATTERN: re.Pattern[str] = re.compile(r"\b(?:TODO|FIXME|TBD)\b")

# Empirically verified 31-pattern Copyright & Contamination Blocklist
# (derived from survey_drive_3 §1.2; zero false positives on Milestone 1 content/).
COPYRIGHT_BLOCKLIST: tuple[tuple[re.Pattern[str], str], ...] = (
    # 1. Flocabulary (Nearpod / Renaissance)
    (re.compile(r"\bFlocabulary\b", re.I), "Flocabulary publisher"),
    (re.compile(r"\bWord\s+Up\b"), "Flocabulary Word Up title (case-sensitive)"),
    (
        re.compile(
            r"\bWord\s+Up\s+(?:Project|Orange|Red|Yellow|Blue|Green|SAT)\b", re.I
        ),
        "Flocabulary Word Up series",
    ),
    (re.compile(r"\bWordUp_", re.I), "Flocabulary InDesign metadata"),
    (
        re.compile(
            r"\b(?:We've\s+Got\s+Talent|Kid\s+Who\s+Always\s+Says\s+the\s+Wrong\s+Thing|"
            r"Dreams\s+for\s+Sale|Chad\s+and\s+the\s+Little\s+Horse|Subway\s+Superman|"
            r"Born\s+With\s+a\s+Mic|Battle\s+for\s+the\s+Road|"
            r"Shakespeare\s+Is\s+Hip-Hop|Adventures\s+of\s+Carlito)\b",
            re.I,
        ),
        "Flocabulary song/unit title",
    ),
    # 2. Macmillan Education (Ready for KET/PET/FCE/CAE & Destination B2)
    (
        re.compile(r"\bReady\s+for\s+(?:KET|PET|FCE|CAE)\b", re.I),
        "Macmillan Ready for series",
    ),
    (re.compile(r"\bDestination\s+B2\b", re.I), "Macmillan Destination B2"),
    (re.compile(r"\bMacmillan\b", re.I), "Macmillan publisher"),
    (
        re.compile(r"\bRoy\s+Norris\b|\bAmanda\s+French\b|9783191029272", re.I),
        "Macmillan Ready for author/ISBN",
    ),
    (
        re.compile(r"\bMalcolm\s+Mann\b|\bSteve\s+Taylore-Knowles\b", re.I),
        "Macmillan Destination B2 author",
    ),
    # 3. Cambridge University Press / Cambridge Assessment English commercial series & scales
    #    (NOTE: bare 'Cambridge' is NOT banned because curriculum_meta.json cites 'Cambridge/Anglia' exams)
    (
        re.compile(
            r"\bCambridge\s+(?:Assessment\s+English|University\s+Press|First\s+Certificate|"
            r"Grammar\s+for\s+First\s+Certificate|CAE|CPE)\b",
            re.I,
        ),
        "Cambridge commercial series/publisher",
    ),
    (
        re.compile(
            r"\bFirst\s+Certificate\s+Trainer\b|\bEnglish\s+Unlimited\b", re.I
        ),
        "Cambridge coursebook",
    ),
    (
        re.compile(
            r"\bGrammar\s+(?:and\s+Vocabulary\s+)?for\s+(?:PET|FCE|CAE|First\s+Certificate|Cambridge\s+Advanced)\b|"
            r"\bPET\s+Grammar\s+8\b",
            re.I,
        ),
        "Cambridge Grammar book",
    ),
    (
        re.compile(
            r"\bTarget\s+reader\s+is\s+fully\s+informed\b|\bCommunicative\s+Achievement\b",
            re.I,
        ),
        "Cambridge Writing Assessment Scale boilerplate",
    ),
    # 4. HarperCollins (Collins ELT)
    (
        re.compile(r"\bCollins\s+English\s+for\s+Life\b|\bHarperCollins\b", re.I),
        "Collins ELT",
    ),
    # 5. Pearson / Longman / watermarked piracy site
    (
        re.compile(
            r"\bEnglish\s+for\s+International\s+Tourism\b|\bfrenglish\.ru\b", re.I
        ),
        "Pearson / frenglish.ru",
    ),
    # 6. First Certificate Organiser (Thomson / Heinle / Cengage)
    (
        re.compile(
            r"\bFirst\s+Certificate\s+Organiser\b|\bFCE_ORG\b|\bJohn\s+Flower\b", re.I
        ),
        "First Certificate Organiser",
    ),
    # 7. Tainted third-party decks & web/exam excerpts (survey_drive_3 §1.2 Part B)
    (re.compile(r"\bKelly\s+Mott\b", re.I), "Kelly Mott copyrighted PPTX"),
    (re.compile(r"\bPrudence\s+Springer\b", re.I), "Prudence Springer study guide"),
    (
        re.compile(r"\bLearnEnglish\s+Teens\b|\bBritish\s+Council\b", re.I),
        "British Council",
    ),
    (
        re.compile(
            r"\b1\s+Green\s+Lane\b|\bEuxton\b|\bChorley\b|\bA\s+FOREST\s+DRIP\b", re.I
        ),
        "UK GCSE tainted example",
    ),
    (
        re.compile(
            r"\bAC\s+Group\b|Americans\s+can't\s+get\s+enough\s+of\s+Scotland", re.I
        ),
        "UK news excerpt",
    ),
    (
        re.compile(r"\bHKSAR\b|\b3-3-4\s+system\b|\bUGC-funded\b", re.I),
        "Hong Kong EAP worksheet",
    ),
    (
        re.compile(r"\bJane\s+Black\b", re.I),
        "Cambridge Formal Writing prompt character",
    ),
    (
        re.compile(
            r"The\s+people\s+John\s+lives\s+with\s+don't\s+speak\s+any\s+Arabic|"
            r"\bHussain\s+failed\s+the\s+test\b|"
            r"\bTariq\s+always\s+makes\s+numerous\s+spelling\s+mistakes\b",
            re.I,
        ),
        "IELTS/EAP cohesive devices worksheet",
    ),
    (re.compile(r"\bMiss\s+Thompson\b", re.I), "British Council Jim worksheet"),
    # 8. Legacy external ESL link-farm domains & school Microsoft Forms links
    (
        re.compile(
            r"\b(?:perfect-english-grammar\.com|englisch-hilfen\.de|grammarbook\.com|"
            r"myenglishpages\.com|eltbase\.com|phoneenglish\.es|modalsinnature\.weebly\.com|"
            r"learnenglish\.britishcouncil\.org|ef\.nl|ef\.com)\b",
            re.I,
        ),
        "Legacy external grammar URL",
    ),
    (re.compile(r"https?://forms\.office\.com/", re.I), "Legacy school MS Forms link"),
    # 9. Institution-specific & sensitive legacy artifacts
    #    (NOTE: bare 'ROC' and 'Travel' are NOT banned due to sjabloon_beroepsspecifiek.md)
    (
        re.compile(
            r"\bROC\s+van\s+Amsterdam\b|\bROCvA\b|\bTeam\s+Travel\s*&\s*Hospitality\b|\blocatie\s+AirPort\b",
            re.I,
        ),
        "Institution-specific ROCvA/AirPort",
    ),
    (
        re.compile(
            r"\b(?:ATHTH6m|ATHMT6x|ATH8x|ATH7x|ATH8m|ATHITO6A)\b", re.I
        ),
        "Internal ROCvA class code",
    ),
    (
        re.compile(r"\b(?:OmniPage\s+CSDK|EQScan)\b", re.I),
        "Scanned worksheet OCR metadata",
    ),
)


def _is_strict_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _display_rel(path: Path, base: Path) -> str:
    try:
        return str(path.relative_to(base))
    except ValueError:
        return str(path)


def load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def validate_rubric(
    rubric: dict[str, Any],
    context: str,
    errors: list[str],
    expected_section_weights: dict[str, int] | None = None,
) -> None:
    """Validate 100-point rubric structure, descending bands, 0p floor, and section weights."""
    if not isinstance(rubric, dict):
        errors.append(f"{context}: rubric must be a JSON object")
        return

    total = rubric.get("total_points")
    if not _is_strict_int(total) or total != 100:
        errors.append(f"{context}: rubric total_points is {total!r}, expected 100")

    criteria = rubric.get("criteria")
    if not isinstance(criteria, list) or len(criteria) < 2:
        errors.append(f"{context}: rubric must have at least 2 criteria")
        return

    sum_max = 0
    for idx, c in enumerate(criteria):
        if not isinstance(c, dict):
            errors.append(f"{context}: criterion #{idx} must be an object")
            continue
        cname = c.get("name") or f"#{idx}"
        c_max = c.get("max_points")
        if not _is_strict_int(c_max) or c_max <= 0:
            errors.append(f"{context} -> {cname}: invalid max_points {c_max!r}")
            continue
        sum_max += c_max

        bands = c.get("bands")
        if not isinstance(bands, list) or len(bands) < 2:
            errors.append(f"{context} -> {cname}: criterion must have at least 2 rubric bands")
            continue

        pts: list[int] = []
        valid_band_pts = True
        for b_idx, b in enumerate(bands):
            if not isinstance(b, dict):
                errors.append(f"{context} -> {cname}: band #{b_idx} must be an object")
                valid_band_pts = False
                continue
            bp = b.get("points")
            if not _is_strict_int(bp) or bp < 0:
                errors.append(f"{context} -> {cname}: band #{b_idx} has invalid points {bp!r}")
                valid_band_pts = False
            else:
                pts.append(bp)
            label = b.get("label")
            if not isinstance(label, str) or not label.strip():
                errors.append(f"{context} -> {cname}: band #{b_idx} missing non-empty label")
            desc = b.get("description")
            if not isinstance(desc, str) or not desc.strip():
                errors.append(f"{context} -> {cname}: band #{b_idx} missing non-empty description")

        if valid_band_pts and len(pts) >= 2:
            if not all(pts[i] > pts[i + 1] for i in range(len(pts) - 1)):
                errors.append(
                    f"{context} -> {cname}: band points {pts} must be strictly descending"
                )
            if pts[0] != c_max:
                errors.append(
                    f"{context} -> {cname}: highest band ({pts[0]}) != max_points ({c_max})"
                )
            if pts[-1] != 0:
                errors.append(
                    f"{context} -> {cname}: lowest band ({pts[-1]}) must be 0"
                )

    if sum_max != 100:
        errors.append(f"{context}: sum of criterion max_points is {sum_max}, expected 100")

    if expected_section_weights is not None:
        for idx, c in enumerate(criteria):
            if not isinstance(c, dict):
                continue
            cname = c.get("name") or f"#{idx}"
            sec = c.get("section")
            if not isinstance(sec, str) or sec not in expected_section_weights:
                errors.append(
                    f"{context} -> {cname}: section {sec!r} not in expected weighted sections "
                    f"{sorted(expected_section_weights)}"
                )
        for sec_name, target_sum in expected_section_weights.items():
            actual_sum = sum(
                c.get("max_points", 0)
                for c in criteria
                if isinstance(c, dict)
                and c.get("section") == sec_name
                and _is_strict_int(c.get("max_points"))
            )
            if actual_sum != target_sum:
                errors.append(
                    f"{context}: section '{sec_name}' weight sum is {actual_sum}, expected {target_sum}"
                )


def validate_questions(
    questions: list[dict[str, Any]],
    context: str,
    errors: list[str],
    level_seen_ids: set[str] | None = None,
    *,
    tracks_by_id: dict[str, dict[str, Any]] | None = None,
    referenced_track_ids: set[str] | None = None,
    require_self_study_audio: bool = False,
    forbid_exam_audio: bool = False,
    allowed_audio_track_ids: set[str] | None = None,
    allowed_audio_label: str | None = None,
) -> None:
    """Validate question IDs, metadata, audio references, type-specific constraints, and answer keys."""
    if not isinstance(questions, list):
        errors.append(f"{context}: questions must be a list")
        return

    seen_ids: set[str] = set()
    for idx, q in enumerate(questions):
        if not isinstance(q, dict):
            errors.append(f"{context}: question #{idx} must be an object")
            continue

        raw_id = q.get("id")
        qid = raw_id.strip() if isinstance(raw_id, str) else ""
        if not qid:
            errors.append(f"{context}: question #{idx} missing non-empty id")
            qid_label = f"#{idx}"
        else:
            qid_label = qid
            if qid in seen_ids:
                errors.append(f"{context}: duplicate question id '{qid}'")
            elif level_seen_ids is not None and qid in level_seen_ids:
                errors.append(f"{context}: duplicate question id '{qid}' across level")
            seen_ids.add(qid)
            if level_seen_ids is not None:
                level_seen_ids.add(qid)

        prompt = q.get("prompt")
        if not isinstance(prompt, str) or not prompt.strip():
            errors.append(f"{context} -> {qid_label}: missing non-empty prompt")

        points = q.get("points")
        if not _is_strict_int(points) or points < 1:
            errors.append(f"{context} -> {qid_label}: points must be an integer >= 1, got {points!r}")

        explanation = q.get("explanation")
        if not isinstance(explanation, str) or not explanation.strip():
            errors.append(f"{context} -> {qid_label}: missing non-empty explanation")

        qtype = q.get("type")
        raw_ans = q.get("answer")
        ans = raw_ans.strip() if isinstance(raw_ans, str) else ""

        if qtype == "mcq":
            opts = q.get("options")
            if not isinstance(opts, list) or len(opts) < 3:
                errors.append(f"{context} -> {qid_label}: MCQ needs at least 3 options")
                opts = opts if isinstance(opts, list) else []
            valid_letters: list[str] = []
            seen_letters: set[str] = set()
            for opt_idx, opt in enumerate(opts):
                if not isinstance(opt, str) or "." not in opt:
                    errors.append(
                        f"{context} -> {qid_label}: MCQ option #{opt_idx} must start with 'X.' prefix"
                    )
                    continue
                opt_parts = opt.split(".", 1)
                opt_key = opt_parts[0].strip()
                if not (len(opt_key) == 1 and opt_key.isascii() and opt_key.isalpha() and opt_key.isupper()):
                    errors.append(
                        f"{context} -> {qid_label}: MCQ option #{opt_idx} has invalid prefix '{opt_key}.'"
                    )
                    continue
                if not opt_parts[1].strip():
                    errors.append(
                        f"{context} -> {qid_label}: MCQ option '{opt_key}.' has empty option text"
                    )
                if opt_key in seen_letters:
                    errors.append(
                        f"{context} -> {qid_label}: duplicate MCQ option letter '{opt_key}'"
                    )
                seen_letters.add(opt_key)
                valid_letters.append(opt_key)
            if ans not in valid_letters:
                errors.append(
                    f"{context} -> {qid_label}: MCQ answer '{ans}' not in option keys {valid_letters}"
                )
        elif qtype == "true_false":
            opts = q.get("options")
            if (
                not isinstance(opts, list)
                or len(opts) != 2
                or any(not isinstance(o, str) for o in opts)
                or set(opts) != {"True", "False"}
            ):
                errors.append(
                    f"{context} -> {qid_label}: true_false options must be ['True', 'False'], got {opts!r}"
                )
            if ans not in {"True", "False"}:
                errors.append(
                    f"{context} -> {qid_label}: true_false answer '{ans}' must be True or False"
                )
        elif qtype == "fill_blank":
            if not ans:
                errors.append(f"{context} -> {qid_label}: fill_blank missing non-empty answer")
            if "accepted_answers" in q and q["accepted_answers"] is not None:
                acc = q["accepted_answers"]
                if not isinstance(acc, list) or any(
                    not isinstance(item, str) or not item.strip() for item in acc
                ):
                    errors.append(
                        f"{context} -> {qid_label}: fill_blank accepted_answers must be a list of non-empty strings"
                    )
        elif qtype == "short_answer":
            if not ans:
                errors.append(f"{context} -> {qid_label}: short_answer missing model answer")
        else:
            errors.append(f"{context} -> {qid_label}: unsupported question type '{qtype}'")

        if tracks_by_id is not None and "audio_track_id" in q and q["audio_track_id"] is not None:
            raw_tid = q["audio_track_id"]
            if not isinstance(raw_tid, str) or not raw_tid or raw_tid != raw_tid.strip():
                errors.append(
                    f"{context} -> {qid_label}: invalid audio_track_id {raw_tid!r}"
                )
            else:
                q_tid = raw_tid
                track = tracks_by_id.get(q_tid)
                if track is None:
                    errors.append(
                        f"{context} -> {qid_label}: references unknown audio_track_id '{q_tid}'"
                    )
                else:
                    is_valid_ref = True
                    if require_self_study_audio:
                        if track.get("student_self_study") is not True:
                            is_valid_ref = False
                            errors.append(
                                f"{context} -> {qid_label}: student practice question audio_track_id "
                                f"'{q_tid}' must have student_self_study=True"
                            )
                        if track.get("purpose") in ("subtest_erk", "final_exam"):
                            is_valid_ref = False
                            errors.append(
                                f"{context} -> {qid_label}: student practice question cannot reference "
                                f"confidential track '{q_tid}' (purpose='{track.get('purpose')}')"
                            )
                    elif forbid_exam_audio and track.get("purpose") in ("subtest_erk", "final_exam"):
                        is_valid_ref = False
                        errors.append(
                            f"{context} -> {qid_label}: cannot reference confidential exam track "
                            f"'{q_tid}' (purpose='{track.get('purpose')}')"
                        )
                    if allowed_audio_track_ids is not None and q_tid not in allowed_audio_track_ids:
                        is_valid_ref = False
                        label = allowed_audio_label or f"allowed tracks {sorted(allowed_audio_track_ids)}"
                        errors.append(
                            f"{context} -> {qid_label}: audio_track_id '{q_tid}' not in {label}"
                        )
                    if is_valid_ref and referenced_track_ids is not None:
                        referenced_track_ids.add(q_tid)


def _validate_track_speakers_and_dialogue(
    lt: dict[str, Any],
    context: str,
    errors: list[str],
) -> None:
    """Validate Narrator presence, verified 30-voice allowlist, and dialogue speakers/text."""
    speakers = lt.get("speakers")
    if not isinstance(speakers, dict) or not speakers:
        errors.append(f"{context}: speakers must be a non-empty object")
        return

    if "Narrator" not in speakers:
        errors.append(f"{context}: missing 'Narrator' voice in speakers")

    for spk, voice in speakers.items():
        if not isinstance(voice, str) or voice not in VERIFIED_EN_VOICES:
            errors.append(
                f"{context}: speaker '{spk}' uses unverified voice '{voice}' "
                f"(must be in VERIFIED_EN_VOICES)"
            )

    dialogue = lt.get("dialogue")
    if not isinstance(dialogue, list) or not dialogue:
        errors.append(f"{context}: dialogue must be a non-empty list")
        return

    declared_speakers = set(speakers.keys())
    for idx, line in enumerate(dialogue):
        if not isinstance(line, dict):
            errors.append(f"{context}: dialogue line {idx} must be an object")
            continue
        spk = line.get("speaker")
        if not isinstance(spk, str) or spk not in declared_speakers:
            errors.append(f"{context}: dialogue line {idx} unknown speaker '{spk}'")
        text = line.get("text")
        if not isinstance(text, str) or not text.strip():
            errors.append(f"{context}: dialogue line {idx} missing non-empty text")


def validate_level(
    lvl: str,
    data: dict[str, Any],
    meta_lvl: dict[str, Any],
    level_schema: dict[str, Any],
    errors: list[str],
) -> None:
    """Validate a single merged level package against Schema v2, parity rules, audio, rubrics, and questions."""
    # 1. JSON Schema Draft 2020-12 validation
    level_validator = Draft202012Validator(level_schema)
    for err in sorted(level_validator.iter_errors(data), key=str):
        errors.append(f"{lvl}: schema error: {err.message} (path: {list(err.path)})")

    if not isinstance(data, dict):
        errors.append(f"{lvl}: level data must be a JSON object")
        return

    # 2. Identity & curriculum_meta.json rules parity
    if meta_lvl is not None and not isinstance(meta_lvl, dict):
        errors.append(f"{lvl}: curriculum_meta.json level entry must be an object")
        meta_lvl = {}
    if data.get("level_id") != lvl:
        errors.append(f"{lvl}: level_id '{data.get('level_id')}' != expected '{lvl}'")
    if isinstance(meta_lvl, dict) and meta_lvl:
        if data.get("cefr_code") != meta_lvl.get("code"):
            errors.append(
                f"{lvl}: cefr_code '{data.get('cefr_code')}' != curriculum_meta '{meta_lvl.get('code')}'"
            )
        if data.get("name") != meta_lvl.get("name"):
            errors.append(
                f"{lvl}: name '{data.get('name')}' != curriculum_meta '{meta_lvl.get('name')}'"
            )
        if data.get("progression_label") != meta_lvl.get("progression_label"):
            errors.append(
                f"{lvl}: progression_label '{data.get('progression_label')}' != "
                f"curriculum_meta '{meta_lvl.get('progression_label')}'"
            )
        if data.get("lesson_structure") != meta_lvl.get("lesson_structure"):
            errors.append(
                f"{lvl}: lesson_structure {data.get('lesson_structure')} != "
                f"curriculum_meta {meta_lvl.get('lesson_structure')}"
            )
    expected_lang = EXPECTED_LANG_MODE.get(lvl)
    if expected_lang and data.get("instruction_language_mode") != expected_lang:
        errors.append(
            f"{lvl}: instruction_language_mode '{data.get('instruction_language_mode')}' "
            f"!= expected '{expected_lang}'"
        )

    raw_portfolio_items = meta_lvl.get("portfolio_items") if isinstance(meta_lvl, dict) else None
    portfolio_items: list[dict[str, Any]] = []
    if isinstance(meta_lvl, dict) and meta_lvl:
        if not isinstance(raw_portfolio_items, list):
            errors.append(f"{lvl}: curriculum_meta.json 'portfolio_items' must be a list")
        else:
            for pi_idx, it in enumerate(raw_portfolio_items):
                if not isinstance(it, dict):
                    errors.append(
                        f"{lvl}: curriculum_meta.json portfolio_items[{pi_idx}] must be an object"
                    )
                    continue
                pi_id = it.get("id")
                if not isinstance(pi_id, str) or not pi_id.strip():
                    errors.append(
                        f"{lvl}: curriculum_meta.json portfolio_items[{pi_idx}] "
                        f"(category={it.get('category')!r}) missing valid string 'id'"
                    )
                portfolio_items.append(it)
    expected_ids = {
        item["id"] for item in portfolio_items if isinstance(item.get("id"), str) and item["id"]
    }

    modules = data.get("modules", []) if isinstance(data.get("modules"), list) else []
    vocab_units = data.get("vocabulary_units", []) if isinstance(data.get("vocabulary_units"), list) else []
    vocab_tests = data.get("vocabulary_tests", []) if isinstance(data.get("vocabulary_tests"), list) else []
    colloc_mods = data.get("collocation_modules", []) if isinstance(data.get("collocation_modules"), list) else []
    grammar_units = data.get("grammar_units", []) if isinstance(data.get("grammar_units"), list) else []
    grammar_enrichment = (
        data.get("grammar_enrichment_units", [])
        if isinstance(data.get("grammar_enrichment_units"), list)
        else []
    )
    grammar_tests = data.get("grammar_tests", []) if isinstance(data.get("grammar_tests"), list) else []
    erk_units = data.get("erk_units", []) if isinstance(data.get("erk_units"), list) else []
    erk_subtests = data.get("erk_subtests", []) if isinstance(data.get("erk_subtests"), list) else []
    book_assignments = data.get("book_assignments", []) if isinstance(data.get("book_assignments"), list) else []
    final_test = data.get("final_test", {}) if isinstance(data.get("final_test"), dict) else {}
    listening_tracks = data.get("listening_tracks", []) if isinstance(data.get("listening_tracks"), list) else []
    rubrics = data.get("rubrics", []) if isinstance(data.get("rubrics"), list) else []

    # 3. Exact portfolio_items coverage
    found_ids: set[str] = set()
    mod_by_id: dict[str, dict[str, Any]] = {}
    for mod in modules:
        if not isinstance(mod, dict):
            errors.append(f"{lvl}: modules contains non-object entry")
            continue
        mid = mod.get("id")
        if isinstance(mid, str) and mid:
            if mid in mod_by_id:
                errors.append(f"{lvl}: duplicate module id '{mid}'")
            mod_by_id[mid] = mod
            found_ids.add(mid)
    if vocab_units and vocab_tests:
        found_ids.add(f"{lvl}_vocab")
    for cm in colloc_mods:
        if isinstance(cm, dict) and isinstance(cm.get("portfolio_item_id"), str) and cm["portfolio_item_id"]:
            found_ids.add(cm["portfolio_item_id"])
    for gu in grammar_units:
        if isinstance(gu, dict) and isinstance(gu.get("portfolio_item_id"), str) and gu["portfolio_item_id"]:
            found_ids.add(gu["portfolio_item_id"])
    if erk_units:
        found_ids.add(f"{lvl}_skills")
    book_by_id: dict[str, dict[str, Any]] = {}
    for ba in book_assignments:
        if not isinstance(ba, dict):
            errors.append(f"{lvl}: book_assignments contains non-object entry")
            continue
        bid = ba.get("id")
        if isinstance(bid, str) and bid:
            if bid in book_by_id:
                errors.append(f"{lvl}: duplicate book_assignment id '{bid}'")
            book_by_id[bid] = ba
            found_ids.add(bid)

    if expected_ids:
        missing_ids = sorted(expected_ids - found_ids)
        extra_ids = sorted(found_ids - expected_ids)
        if missing_ids:
            errors.append(f"{lvl}: missing portfolio_items from curriculum_meta.json: {missing_ids}")
        if extra_ids:
            errors.append(f"{lvl}: unexpected portfolio_items not in curriculum_meta.json: {extra_ids}")

    # 4. Module lesson counts, B2 Pecha Kucha weights, A2 NL support
    for item in portfolio_items:
        item_id = item.get("id")
        if "lessons" in item and isinstance(item_id, str) and item_id in mod_by_id:
            expected_lessons = item.get("lessons")
            if not _is_strict_int(expected_lessons) or expected_lessons < 1:
                errors.append(
                    f"{lvl}: curriculum_meta.json portfolio_item '{item_id}' "
                    f"has invalid lessons {expected_lessons!r}"
                )
                continue
            mod = mod_by_id[item_id]
            raw_lessons = mod.get("lessons")
            if not isinstance(raw_lessons, list):
                errors.append(f"{lvl}: module '{item_id}' lessons must be a list")
            else:
                actual_lessons = len(raw_lessons)
                if actual_lessons != expected_lessons:
                    errors.append(
                        f"{lvl}: module '{item_id}' has {actual_lessons} lessons, "
                        f"expected {expected_lessons} per curriculum_meta.json"
                    )

    if lvl == "b2" and "b2_pechakucha" in mod_by_id:
        pk_assess = mod_by_id["b2_pechakucha"].get("assessment")
        pk_weights = pk_assess.get("weights") if isinstance(pk_assess, dict) else None
        expected_pk = {"preparation_script_pct": 20, "live_execution_pct": 80}
        if pk_weights != expected_pk:
            errors.append(
                f"{lvl}: b2_pechakucha assessment.weights is {pk_weights}, expected {expected_pk}"
            )

    if lvl == "a2":
        for mod in modules:
            if not isinstance(mod, dict):
                continue
            mid = mod.get("id", "?")
            mod_lessons = mod.get("lessons")
            if not isinstance(mod_lessons, list):
                continue
            for les in mod_lessons:
                if not isinstance(les, dict):
                    continue
                nl_sup = les.get("theory_nl_support_md")
                if not isinstance(nl_sup, str) or not nl_sup.strip():
                    errors.append(
                        f"{lvl}: module '{mid}' lesson {les.get('lesson_number')} "
                        f"missing required A2 theory_nl_support_md"
                    )

    # 5. Vocabulary parity
    vocab_meta = next((it for it in portfolio_items if it.get("id") == f"{lvl}_vocab"), None)
    if vocab_meta:
        req_units = vocab_meta.get("required_units")
        if not _is_strict_int(req_units) or req_units < 1:
            errors.append(
                f"{lvl}: curriculum_meta.json '{lvl}_vocab' has invalid required_units {req_units!r}"
            )
        else:
            if len(vocab_units) != req_units:
                errors.append(
                    f"{lvl}: vocabulary_units count is {len(vocab_units)}, expected {req_units}"
                )
            unit_nums = [u.get("unit_number") for u in vocab_units if isinstance(u, dict)]
            if len(unit_nums) != req_units or any(
                not _is_strict_int(n) or n != idx for idx, n in enumerate(unit_nums, 1)
            ):
                errors.append(
                    f"{lvl}: vocabulary_units unit_number sequence is {unit_nums}, expected 1..{req_units}"
                )
        for u in vocab_units:
            if not isinstance(u, dict):
                errors.append(f"{lvl}: vocabulary_units contains non-object entry")
                continue
            words = u.get("words")
            if not isinstance(words, list):
                errors.append(
                    f"{lvl}: vocabulary unit '{u.get('id', '?')}' words must be a list"
                )
            elif len(words) != 15:
                errors.append(
                    f"{lvl}: vocabulary unit '{u.get('id', '?')}' has {len(words)} words, expected 15"
                )
        req_tests = vocab_meta.get("total_tests")
        if not _is_strict_int(req_tests) or req_tests < 1:
            errors.append(
                f"{lvl}: curriculum_meta.json '{lvl}_vocab' has invalid total_tests {req_tests!r}"
            )
        elif len(vocab_tests) != req_tests:
            errors.append(
                f"{lvl}: vocabulary_tests count is {len(vocab_tests)}, expected {req_tests}"
            )

    # 6. Collocations parity
    if lvl == "c1":
        if len(colloc_mods) != 2:
            errors.append(f"{lvl}: expected 2 collocation_modules on C1, got {len(colloc_mods)}")
        for cm in colloc_mods:
            if not isinstance(cm, dict):
                errors.append(f"{lvl}: collocation_modules contains non-object entry")
                continue
            cmid = cm.get("id", "?")
            if cm.get("portfolio_item_id") != "c1_collocations":
                errors.append(
                    f"{lvl}: collocation_module '{cmid}' portfolio_item_id must be 'c1_collocations'"
                )
            cm_lessons = cm.get("lessons")
            if not isinstance(cm_lessons, list):
                errors.append(f"{lvl}: collocation_module '{cmid}' lessons must be a list")
            elif len(cm_lessons) != 4:
                errors.append(
                    f"{lvl}: collocation_module '{cmid}' has {len(cm_lessons)} lessons, expected 4"
                )
            cm_test = cm.get("test")
            if (
                not isinstance(cm_test, dict)
                or not isinstance(cm_test.get("questions"), list)
                or not cm_test.get("questions")
            ):
                errors.append(f"{lvl}: collocation_module '{cmid}' missing test questions")
    else:
        if colloc_mods:
            errors.append(
                f"{lvl}: collocation_modules must be empty [] on {lvl}, got {len(colloc_mods)} item(s)"
            )

    # 7. Grammar parity
    grammar_meta_items = [it for it in portfolio_items if it.get("category") == "grammar"]
    valid_grammar_pids = {
        it["id"] for it in grammar_meta_items if isinstance(it.get("id"), str) and it["id"]
    }
    for gt in grammar_tests:
        if not isinstance(gt, dict):
            errors.append(f"{lvl}: grammar_tests contains non-object entry")
            continue
        gt_pid = gt.get("portfolio_item_id")
        if valid_grammar_pids and (not isinstance(gt_pid, str) or gt_pid not in valid_grammar_pids):
            errors.append(
                f"{lvl}: grammar_test '{gt.get('id', '?')}' has unknown portfolio_item_id '{gt_pid}'"
            )

    for g_item in grammar_meta_items:
        gid = g_item.get("id")
        if not isinstance(gid, str) or not gid.strip():
            continue
        g_units = [u for u in grammar_units if isinstance(u, dict) and u.get("portfolio_item_id") == gid]
        g_tests = [t for t in grammar_tests if isinstance(t, dict) and t.get("portfolio_item_id") == gid]
        raw_topics = g_item.get("topics")
        if not isinstance(raw_topics, list):
            errors.append(
                f"{lvl}: curriculum_meta.json grammar '{gid}' 'topics' must be a list"
            )
        else:
            expected_topic_count = len(raw_topics)
            if len(g_units) != expected_topic_count:
                errors.append(
                    f"{lvl}: grammar '{gid}' has {len(g_units)} units, expected {expected_topic_count}"
                )
        g_atype = g_item.get("assessment_type")
        if not isinstance(g_atype, str) or not g_atype.strip():
            errors.append(
                f"{lvl}: curriculum_meta.json grammar '{gid}' has invalid assessment_type {g_atype!r}"
            )
        elif g_atype == "five_micro_tests":
            if len(g_tests) != 5:
                errors.append(
                    f"{lvl}: grammar '{gid}' (five_micro_tests) has {len(g_tests)} tests, expected 5"
                )
            sub_indices = {
                idx for t in g_tests for idx in (t.get("subtest_index"),) if _is_strict_int(idx)
            }
            if sub_indices != {1, 2, 3, 4, 5}:
                errors.append(
                    f"{lvl}: grammar '{gid}' subtest_index set is {sorted(sub_indices)}, "
                    f"expected {{1, 2, 3, 4, 5}}"
                )
            if not any(
                isinstance(u.get("deepening_exercises"), list) and len(u["deepening_exercises"]) >= 1
                for u in g_units
            ):
                errors.append(
                    f"{lvl}: grammar '{gid}' must include non-empty deepening_exercises"
                )
        else:
            if len(g_tests) != 1:
                errors.append(
                    f"{lvl}: grammar '{gid}' has {len(g_tests)} tests, expected 1"
                )

    if lvl in ("a2", "b1"):
        for u in grammar_units:
            if not isinstance(u, dict):
                continue
            nl_md = u.get("explanation_nl_md")
            if not isinstance(nl_md, str) or not nl_md.strip():
                errors.append(
                    f"{lvl}: grammar unit '{u.get('id', '?')}' missing required explanation_nl_md"
                )

    # 8. ERK units & subtests parity
    skills_meta = next((it for it in portfolio_items if it.get("id") == f"{lvl}_skills"), None)
    if skills_meta:
        req_erk = skills_meta.get("required_units")
        if not _is_strict_int(req_erk) or req_erk < 1:
            errors.append(
                f"{lvl}: curriculum_meta.json '{lvl}_skills' has invalid required_units {req_erk!r}"
            )
        else:
            if len(erk_units) != req_erk:
                errors.append(f"{lvl}: erk_units count is {len(erk_units)}, expected {req_erk}")
            erk_nums = [u.get("unit_number") for u in erk_units if isinstance(u, dict)]
            if len(erk_nums) != req_erk or any(
                not _is_strict_int(n) or n != idx for idx, n in enumerate(erk_nums, 1)
            ):
                errors.append(
                    f"{lvl}: erk_units unit_number sequence is {erk_nums}, expected 1..{req_erk}"
                )
        subtest_counts = {
            "unit_completion": 0,
            "two_module_tests": 2,
            "three_module_tests": 3,
        }
        skills_atype = skills_meta.get("assessment_type")
        if not isinstance(skills_atype, str) or skills_atype not in subtest_counts:
            errors.append(
                f"{lvl}: curriculum_meta.json '{lvl}_skills' has invalid assessment_type {skills_atype!r} "
                f"(expected one of {sorted(subtest_counts)})"
            )
        else:
            expected_subtests = subtest_counts[skills_atype]
            if len(erk_subtests) != expected_subtests:
                errors.append(
                    f"{lvl}: erk_subtests count is {len(erk_subtests)}, expected {expected_subtests}"
                )

    # 9. Book assignments parity
    expected_books = [it for it in portfolio_items if it.get("category") == "reading_book"]
    if expected_books and len(book_assignments) != len(expected_books):
        errors.append(
            f"{lvl}: book_assignments count is {len(book_assignments)}, expected {len(expected_books)}"
        )
    if lvl == "b2" and "b2_book2" in book_by_id:
        b2_weights = book_by_id["b2_book2"].get("weights")
        expected_b2_book = {"preparation_questions_pct": 50, "live_interview_pct": 50}
        if b2_weights != expected_b2_book:
            errors.append(
                f"{lvl}: b2_book2 weights is {b2_weights}, expected {expected_b2_book}"
            )
    if lvl == "c1" and "c1_book1" in book_by_id:
        if book_by_id["c1_book1"].get("requires_oral_defence") is not True:
            errors.append(f"{lvl}: c1_book1.requires_oral_defence must be True")

    # 10. Final test 4-skill parity
    if final_test.get("pass_avg_pct") != 70:
        errors.append(f"{lvl}: final_test.pass_avg_pct must be 70, got {final_test.get('pass_avg_pct')!r}")
    if final_test.get("min_skill_pct") != 40:
        errors.append(f"{lvl}: final_test.min_skill_pct must be 40, got {final_test.get('min_skill_pct')!r}")
    for skill_key in ("reading", "listening", "writing", "speaking"):
        if not isinstance(final_test.get(skill_key), dict):
            errors.append(f"{lvl}: final_test missing skill section '{skill_key}'")
    ft_read_check = final_test.get("reading")
    if isinstance(ft_read_check, dict) and (
        not isinstance(ft_read_check.get("passages"), list) or not ft_read_check["passages"]
    ):
        errors.append(f"{lvl}: final_test.reading.passages must be non-empty")
    ft_list_check = final_test.get("listening")
    if isinstance(ft_list_check, dict) and (
        not isinstance(ft_list_check.get("audio_track_ids"), list)
        or not ft_list_check["audio_track_ids"]
    ):
        errors.append(f"{lvl}: final_test.listening.audio_track_ids must be non-empty")

    # 11. Listening tracks, voices & audio referential integrity
    tracks_by_id: dict[str, dict[str, Any]] = {}
    seen_filenames: set[str] = set()
    for lt in listening_tracks:
        if not isinstance(lt, dict):
            errors.append(f"{lvl}: listening_tracks contains non-object entry")
            continue
        raw_tid = lt.get("id")
        tid = raw_tid if isinstance(raw_tid, str) else ""
        raw_fname = lt.get("audio_filename")
        fname = raw_fname if isinstance(raw_fname, str) else ""
        t_ctx = f"{lvl}:listening_track:{tid or '?'}"
        if not tid or tid != tid.strip():
            errors.append(f"{t_ctx}: missing or invalid track id {raw_tid!r}")
        elif tid in tracks_by_id:
            errors.append(f"{lvl}: duplicate listening track id '{tid}'")
        else:
            tracks_by_id[tid] = lt

        if not fname or fname != fname.strip():
            errors.append(f"{t_ctx}: missing or invalid audio_filename {raw_fname!r}")
        elif fname in seen_filenames:
            errors.append(f"{lvl}: duplicate audio_filename '{fname}'")
        else:
            seen_filenames.add(fname)

        _validate_track_speakers_and_dialogue(lt, t_ctx, errors)

        purpose = lt.get("purpose")
        track_type = lt.get("track_type")
        self_study = lt.get("student_self_study")
        if purpose in ("subtest_erk", "final_exam"):
            if self_study is not False:
                errors.append(
                    f"{t_ctx}: confidential track (purpose='{purpose}') must have student_self_study=False"
                )
            if track_type != "exam_listening":
                errors.append(
                    f"{t_ctx}: confidential track (purpose='{purpose}') must have track_type='exam_listening', "
                    f"got '{track_type}'"
                )
        if purpose == "final_exam" and lt.get("play_twice") is not True:
            errors.append(f"{t_ctx}: final_exam track must have play_twice=True")

    referenced_track_ids: set[str] = set()
    for mod in modules:
        if not isinstance(mod, dict):
            continue
        assess = mod.get("assessment")
        if isinstance(assess, dict):
            atid = assess.get("audio_track_id")
            if atid is not None:
                if not isinstance(atid, str) or not atid or atid != atid.strip():
                    errors.append(
                        f"{lvl}: module '{mod.get('id', '?')}' has invalid audio_track_id {atid!r}"
                    )
                else:
                    referenced_track_ids.add(atid)
                    track = tracks_by_id.get(atid)
                    if track is None:
                        errors.append(
                            f"{lvl}: module '{mod.get('id', '?')}' references unknown audio_track_id '{atid}'"
                        )
                    elif track.get("purpose") in ("subtest_erk", "final_exam"):
                        errors.append(
                            f"{lvl}: module '{mod.get('id', '?')}' assessment cannot reference "
                            f"confidential exam track '{atid}' (purpose='{track.get('purpose')}')"
                        )

    for u in erk_units:
        if not isinstance(u, dict):
            continue
        listening = u.get("listening")
        if isinstance(listening, dict):
            atid = listening.get("audio_track_id")
            if atid is not None:
                if not isinstance(atid, str) or not atid or atid != atid.strip():
                    errors.append(
                        f"{lvl}: erk_unit '{u.get('id', '?')}' has invalid audio_track_id {atid!r}"
                    )
                else:
                    referenced_track_ids.add(atid)
                    track = tracks_by_id.get(atid)
                    if track is None:
                        errors.append(
                            f"{lvl}: erk_unit '{u.get('id', '?')}' references unknown audio_track_id '{atid}'"
                        )
                    else:
                        if track.get("student_self_study") is not True:
                            errors.append(
                                f"{lvl}: erk_unit '{u.get('id', '?')}' audio_track_id '{atid}' "
                                f"must have student_self_study=True"
                            )
                        if track.get("purpose") in ("subtest_erk", "final_exam"):
                            errors.append(
                                f"{lvl}: erk_unit '{u.get('id', '?')}' cannot reference confidential track "
                                f"'{atid}' (purpose='{track.get('purpose')}')"
                            )

    for st in erk_subtests:
        if not isinstance(st, dict):
            continue
        listening = st.get("listening")
        if isinstance(listening, dict):
            st_tids = listening.get("audio_track_ids")
            if isinstance(st_tids, list):
                for atid in st_tids:
                    if not isinstance(atid, str) or not atid or atid != atid.strip():
                        errors.append(
                            f"{lvl}: erk_subtest '{st.get('id', '?')}' has invalid audio_track_id {atid!r}"
                        )
                        continue
                    referenced_track_ids.add(atid)
                    track = tracks_by_id.get(atid)
                    if track is None:
                        errors.append(
                            f"{lvl}: erk_subtest '{st.get('id', '?')}' references unknown audio_track_id '{atid}'"
                        )
                    else:
                        if track.get("purpose") != "subtest_erk":
                            errors.append(
                                f"{lvl}: erk_subtest '{st.get('id', '?')}' track '{atid}' "
                                f"must have purpose='subtest_erk', got '{track.get('purpose')}'"
                            )
                        if track.get("student_self_study") is not False:
                            errors.append(
                                f"{lvl}: erk_subtest '{st.get('id', '?')}' track '{atid}' "
                                f"must have student_self_study=False"
                            )

    ft_listening = final_test.get("listening")
    if isinstance(ft_listening, dict):
        ft_tids = ft_listening.get("audio_track_ids")
        if isinstance(ft_tids, list):
            for atid in ft_tids:
                if not isinstance(atid, str) or not atid or atid != atid.strip():
                    errors.append(
                        f"{lvl}: final_test.listening has invalid audio_track_id {atid!r}"
                    )
                    continue
                referenced_track_ids.add(atid)
                track = tracks_by_id.get(atid)
                if track is None:
                    errors.append(
                        f"{lvl}: final_test.listening references unknown audio_track_id '{atid}'"
                    )
                else:
                    if track.get("purpose") != "final_exam":
                        errors.append(
                            f"{lvl}: final_test.listening track '{atid}' "
                            f"must have purpose='final_exam', got '{track.get('purpose')}'"
                        )
                    if track.get("student_self_study") is not False:
                        errors.append(
                            f"{lvl}: final_test.listening track '{atid}' must have student_self_study=False"
                        )

    # 12. Rubrics uniqueness, linked_item_id uniqueness/ownership, weighting & reference resolution
    rubrics_by_id: dict[str, dict[str, Any]] = {}
    seen_linked_ids: dict[str, str] = {}
    allowed_linked_ids = expected_ids | {f"{lvl}_final_writing", f"{lvl}_final_speaking"}
    for r in rubrics:
        if not isinstance(r, dict):
            errors.append(f"{lvl}: rubrics contains non-object entry")
            continue
        raw_rid = r.get("id", "")
        rid = raw_rid if isinstance(raw_rid, str) else ""
        if not rid:
            errors.append(f"{lvl}: rubric missing id")
        elif rid in rubrics_by_id:
            errors.append(f"{lvl}: duplicate rubric id '{rid}'")
        else:
            rubrics_by_id[rid] = r

        raw_linked_id = r.get("linked_item_id", "")
        linked_id = raw_linked_id if isinstance(raw_linked_id, str) else ""
        if not linked_id:
            errors.append(f"{lvl}: rubric '{rid or '?'}' missing linked_item_id")
        else:
            if linked_id in seen_linked_ids:
                errors.append(
                    f"{lvl}: duplicate rubric linked_item_id '{linked_id}' "
                    f"(rubric '{rid or '?'}' conflicts with '{seen_linked_ids[linked_id]}')"
                )
            else:
                seen_linked_ids[linked_id] = rid or "?"
            if expected_ids and linked_id not in allowed_linked_ids:
                errors.append(
                    f"{lvl}: rubric '{rid}' has unknown linked_item_id '{linked_id}' "
                    f"(expected portfolio item ID or '{lvl}_final_writing'/'{lvl}_final_speaking')"
                )

        validate_rubric(
            r,
            f"{lvl}:rubric:{rid or '?'}",
            errors,
            expected_section_weights=WEIGHTED_RUBRIC_SECTIONS.get(linked_id),
        )

    for mod in modules:
        if not isinstance(mod, dict):
            continue
        mid = mod.get("id", "?")
        assess = mod.get("assessment", {})
        if isinstance(assess, dict):
            rr = assess.get("rubric_id")
            if not isinstance(rr, str) or rr not in rubrics_by_id:
                errors.append(
                    f"{lvl}: module '{mid}' assessment references unknown rubric_id '{rr}'"
                )
            else:
                actual_linked = rubrics_by_id[rr].get("linked_item_id")
                if actual_linked != mid:
                    errors.append(
                        f"{lvl}: module '{mid}' assessment references rubric '{rr}' "
                        f"whose linked_item_id is '{actual_linked}', expected '{mid}'"
                    )

    for ba in book_assignments:
        if not isinstance(ba, dict):
            continue
        bid = ba.get("id", "?")
        rr = ba.get("rubric_id")
        if not isinstance(rr, str) or rr not in rubrics_by_id:
            errors.append(
                f"{lvl}: book_assignment '{bid}' references unknown rubric_id '{rr}'"
            )
        else:
            actual_linked = rubrics_by_id[rr].get("linked_item_id")
            if actual_linked != bid:
                errors.append(
                    f"{lvl}: book_assignment '{bid}' references rubric '{rr}' "
                    f"whose linked_item_id is '{actual_linked}', expected '{bid}'"
                )

    for skill_key in ("writing", "speaking"):
        skill_obj = final_test.get(skill_key, {})
        if isinstance(skill_obj, dict):
            rr = skill_obj.get("rubric_id")
            expected_owner = f"{lvl}_final_{skill_key}"
            if not isinstance(rr, str) or rr not in rubrics_by_id:
                errors.append(
                    f"{lvl}: final_test.{skill_key} references unknown rubric_id '{rr}'"
                )
            else:
                actual_linked = rubrics_by_id[rr].get("linked_item_id")
                if actual_linked != expected_owner:
                    errors.append(
                        f"{lvl}: final_test.{skill_key} references rubric '{rr}' "
                        f"whose linked_item_id is '{actual_linked}', expected '{expected_owner}'"
                    )

    # 13. Validate all 11 question collections across the level (shared IDs + question-level audio)
    level_seen_ids: set[str] = set()

    # (1) modules[].lessons[].exercises and (2) modules[].assessment.questions
    for mod in modules:
        if not isinstance(mod, dict):
            continue
        mid = mod.get("id", "?")
        raw_mod_lessons = mod.get("lessons")
        if isinstance(raw_mod_lessons, list):
            for les in raw_mod_lessons:
                if not isinstance(les, dict):
                    continue
                validate_questions(
                    les.get("exercises", []),
                    f"{lvl}:module:{mid}:lesson:{les.get('lesson_number', '?')}",
                    errors,
                    level_seen_ids=level_seen_ids,
                    tracks_by_id=tracks_by_id,
                    referenced_track_ids=referenced_track_ids,
                    require_self_study_audio=True,
                )
        assess = mod.get("assessment")
        if isinstance(assess, dict) and assess.get("questions"):
            validate_questions(
                assess["questions"],
                f"{lvl}:module:{mid}:assessment",
                errors,
                level_seen_ids=level_seen_ids,
                tracks_by_id=tracks_by_id,
                referenced_track_ids=referenced_track_ids,
                forbid_exam_audio=True,
            )

    # (3) vocabulary_units[].exercises
    for vu in vocab_units:
        if not isinstance(vu, dict):
            continue
        validate_questions(
            vu.get("exercises", []),
            f"{lvl}:vocab_unit:{vu.get('id', '?')}",
            errors,
            level_seen_ids=level_seen_ids,
            tracks_by_id=tracks_by_id,
            referenced_track_ids=referenced_track_ids,
            require_self_study_audio=True,
        )

    # (4) vocabulary_tests[].questions
    for vt in vocab_tests:
        if not isinstance(vt, dict):
            continue
        validate_questions(
            vt.get("questions", []),
            f"{lvl}:vocab_test:{vt.get('id', '?')}",
            errors,
            level_seen_ids=level_seen_ids,
            tracks_by_id=tracks_by_id,
            referenced_track_ids=referenced_track_ids,
        )

    # (5) collocation_modules[].lessons[].exercises & collocation_modules[].test.questions
    for cm in colloc_mods:
        if not isinstance(cm, dict):
            continue
        cmid = cm.get("id", "?")
        raw_cm_lessons = cm.get("lessons")
        if isinstance(raw_cm_lessons, list):
            for les in raw_cm_lessons:
                if not isinstance(les, dict):
                    continue
                validate_questions(
                    les.get("exercises", []),
                    f"{lvl}:collocation:{cmid}:lesson:{les.get('lesson_number', '?')}",
                    errors,
                    level_seen_ids=level_seen_ids,
                    tracks_by_id=tracks_by_id,
                    referenced_track_ids=referenced_track_ids,
                    require_self_study_audio=True,
                )
        cm_test = cm.get("test")
        if isinstance(cm_test, dict):
            validate_questions(
                cm_test.get("questions", []),
                f"{lvl}:collocation:{cmid}:test:{cm_test.get('id', '?')}",
                errors,
                level_seen_ids=level_seen_ids,
                tracks_by_id=tracks_by_id,
                referenced_track_ids=referenced_track_ids,
            )

    # (6) grammar_units[].exercises & deepening_exercises
    for gu in grammar_units:
        if not isinstance(gu, dict):
            continue
        guid = gu.get("id", "?")
        validate_questions(
            gu.get("exercises", []),
            f"{lvl}:grammar_unit:{guid}",
            errors,
            level_seen_ids=level_seen_ids,
            tracks_by_id=tracks_by_id,
            referenced_track_ids=referenced_track_ids,
            require_self_study_audio=True,
        )
        if gu.get("deepening_exercises"):
            validate_questions(
                gu["deepening_exercises"],
                f"{lvl}:grammar_unit:{guid}:deepening",
                errors,
                level_seen_ids=level_seen_ids,
                tracks_by_id=tracks_by_id,
                referenced_track_ids=referenced_track_ids,
                require_self_study_audio=True,
            )

    # (7) grammar_enrichment_units[].exercises & deepening_exercises (when present)
    for geu in grammar_enrichment:
        if not isinstance(geu, dict):
            continue
        geuid = geu.get("id", "?")
        validate_questions(
            geu.get("exercises", []),
            f"{lvl}:grammar_enrichment:{geuid}",
            errors,
            level_seen_ids=level_seen_ids,
            tracks_by_id=tracks_by_id,
            referenced_track_ids=referenced_track_ids,
            require_self_study_audio=True,
        )
        if geu.get("deepening_exercises"):
            validate_questions(
                geu["deepening_exercises"],
                f"{lvl}:grammar_enrichment:{geuid}:deepening",
                errors,
                level_seen_ids=level_seen_ids,
                tracks_by_id=tracks_by_id,
                referenced_track_ids=referenced_track_ids,
                require_self_study_audio=True,
            )

    # (8) grammar_tests[].questions
    for gt in grammar_tests:
        if not isinstance(gt, dict):
            continue
        validate_questions(
            gt.get("questions", []),
            f"{lvl}:grammar_test:{gt.get('id', '?')}",
            errors,
            level_seen_ids=level_seen_ids,
            tracks_by_id=tracks_by_id,
            referenced_track_ids=referenced_track_ids,
        )

    # (9) erk_units[].reading.questions & listening.questions
    for eu in erk_units:
        if not isinstance(eu, dict):
            continue
        euid = eu.get("id", "?")
        reading = eu.get("reading", {})
        if isinstance(reading, dict):
            validate_questions(
                reading.get("questions", []),
                f"{lvl}:erk_unit:{euid}:reading",
                errors,
                level_seen_ids=level_seen_ids,
                tracks_by_id=tracks_by_id,
                referenced_track_ids=referenced_track_ids,
                require_self_study_audio=True,
            )
        listening = eu.get("listening", {})
        if isinstance(listening, dict):
            eu_atid = listening.get("audio_track_id")
            eu_allowed = {eu_atid} if isinstance(eu_atid, str) and eu_atid else None
            validate_questions(
                listening.get("questions", []),
                f"{lvl}:erk_unit:{euid}:listening",
                errors,
                level_seen_ids=level_seen_ids,
                tracks_by_id=tracks_by_id,
                referenced_track_ids=referenced_track_ids,
                require_self_study_audio=True,
                allowed_audio_track_ids=eu_allowed,
                allowed_audio_label=f"erk_unit '{euid}' listening audio_track_id ('{eu_atid}')",
            )

    # (10) erk_subtests[].reading.passages[].questions, listening.questions, use_of_english_questions
    for st in erk_subtests:
        if not isinstance(st, dict):
            continue
        stid = st.get("id", "?")
        st_read = st.get("reading")
        if isinstance(st_read, dict):
            raw_st_passages = st_read.get("passages")
            if isinstance(raw_st_passages, list):
                for p in raw_st_passages:
                    if not isinstance(p, dict):
                        continue
                    validate_questions(
                        p.get("questions", []),
                        f"{lvl}:erk_subtest:{stid}:reading:{p.get('id', '?')}",
                        errors,
                        level_seen_ids=level_seen_ids,
                        tracks_by_id=tracks_by_id,
                        referenced_track_ids=referenced_track_ids,
                    )
        st_list = st.get("listening")
        if isinstance(st_list, dict):
            raw_st_tids = st_list.get("audio_track_ids")
            st_tids = (
                {t for t in raw_st_tids if isinstance(t, str) and t}
                if isinstance(raw_st_tids, list)
                else set()
            )
            validate_questions(
                st_list.get("questions", []),
                f"{lvl}:erk_subtest:{stid}:listening",
                errors,
                level_seen_ids=level_seen_ids,
                tracks_by_id=tracks_by_id,
                referenced_track_ids=referenced_track_ids,
                allowed_audio_track_ids=st_tids,
                allowed_audio_label="subtest audio_track_ids",
            )
        if st.get("use_of_english_questions"):
            validate_questions(
                st["use_of_english_questions"],
                f"{lvl}:erk_subtest:{stid}:use_of_english",
                errors,
                level_seen_ids=level_seen_ids,
                tracks_by_id=tracks_by_id,
                referenced_track_ids=referenced_track_ids,
            )

    # (11) final_test.reading.passages[].questions & final_test.listening.questions
    ft_read = final_test.get("reading")
    if isinstance(ft_read, dict):
        raw_ft_passages = ft_read.get("passages")
        if isinstance(raw_ft_passages, list):
            for p in raw_ft_passages:
                if not isinstance(p, dict):
                    continue
                validate_questions(
                    p.get("questions", []),
                    f"{lvl}:final_test:reading:{p.get('id', '?')}",
                    errors,
                    level_seen_ids=level_seen_ids,
                    tracks_by_id=tracks_by_id,
                    referenced_track_ids=referenced_track_ids,
                )
    if isinstance(ft_listening, dict):
        raw_ft_tids = ft_listening.get("audio_track_ids")
        ft_tids_set = (
            {t for t in raw_ft_tids if isinstance(t, str) and t}
            if isinstance(raw_ft_tids, list)
            else set()
        )
        validate_questions(
            ft_listening.get("questions", []),
            f"{lvl}:final_test:listening",
            errors,
            level_seen_ids=level_seen_ids,
            tracks_by_id=tracks_by_id,
            referenced_track_ids=referenced_track_ids,
            allowed_audio_track_ids=ft_tids_set,
            allowed_audio_label="final_test.listening.audio_track_ids",
        )

    # Orphan track check runs after all 11 question collections so valid question-only tracks count
    orphan_tracks = sorted(set(tracks_by_id.keys()) - referenced_track_ids)
    if orphan_tracks:
        errors.append(f"{lvl}: unreferenced orphan listening_tracks: {orphan_tracks}")


def _extract_json_strings(text: str) -> list[str]:
    """Recursively extract all decoded string keys and values from JSON text.

    Preserves strings under duplicate JSON object keys and falls back to raw
    ``[text]`` when ``text`` is not valid JSON.
    """
    strings: list[str] = []

    def _collect_non_dict(val: Any) -> None:
        stack = [val]
        while stack:
            cur = stack.pop()
            if isinstance(cur, str):
                strings.append(cur)
            elif isinstance(cur, list):
                stack.extend(reversed(cur))

    def _pairs_hook(pairs: list[tuple[str, Any]]) -> None:
        for k, v in pairs:
            strings.append(k)
            _collect_non_dict(v)
        return None

    try:
        top = json.loads(text.lstrip("\ufeff"), object_pairs_hook=_pairs_hook)
    except json.JSONDecodeError:
        return [text]
    _collect_non_dict(top)
    return strings


def scan_content_blocklist(content_dir: Path, errors: list[str]) -> None:
    """Scan all content/**/*.{md,json} files for unresolved placeholders and copyright hits."""
    base = Path(content_dir)
    if not base.exists():
        return
    files = sorted(list(base.rglob("*.md")) + list(base.rglob("*.json")))
    for path in files:
        rel = _display_rel(path, base)
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            errors.append(f"Unable to read/decode {rel}: {exc}")
            continue
        chunks = _extract_json_strings(text) if path.suffix.lower() == ".json" else [text]
        for chunk in chunks:
            m_placeholder = PLACEHOLDER_PATTERN.search(chunk)
            if m_placeholder:
                errors.append(f"Unresolved placeholder '{m_placeholder.group(0)}' in {rel}")
                break
        for pattern, label in COPYRIGHT_BLOCKLIST:
            for chunk in chunks:
                m_copy = pattern.search(chunk)
                if m_copy:
                    matched_display = re.sub(r"\s+", " ", m_copy.group(0))
                    errors.append(
                        f"Copyright/contamination blocklist hit ({label}) in {rel}: '{matched_display}'"
                    )
                    break


def _resolve_schema_path(content_dir: Path, filename: str) -> Path:
    local_schema = content_dir / "schema" / filename
    if local_schema.exists():
        return local_schema
    return SCHEMA / filename


def _safe_load_json_object(
    path: Path,
    base: Path,
    errors: list[str],
) -> dict[str, Any] | None:
    """Safely load a UTF-8 JSON object file, recording structured errors instead of raising."""
    rel = _display_rel(path, base)
    try:
        data = load_json(path)
    except json.JSONDecodeError as exc:
        errors.append(
            f"Invalid JSON in {rel} at line {exc.lineno}, column {exc.colno}: {exc.msg}"
        )
        return None
    except (OSError, UnicodeDecodeError) as exc:
        errors.append(f"Unable to read/decode {rel}: {exc}")
        return None
    if not isinstance(data, dict):
        errors.append(
            f"Invalid JSON root in {rel}: expected object, got {type(data).__name__}"
        )
        return None
    return data


def validate_all(content_dir: Path | None = None) -> list[str]:
    """Run all curriculum, placement, level, parity, voice, and copyright checks."""
    base = Path(content_dir) if content_dir is not None else CONTENT
    errors: list[str] = []

    # 1. Check general markdown docs
    required_md = [
        base / "algemeen" / "studiehandleiding.md",
        base / "algemeen" / "docentenhandleiding.md",
        base / "algemeen" / "sjabloon_beroepsspecifiek.md",
    ]
    for md_path in required_md:
        if not md_path.exists():
            errors.append(f"Missing required document: {_display_rel(md_path, base)}")
        else:
            try:
                text = md_path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as exc:
                errors.append(f"Unable to read/decode {_display_rel(md_path, base)}: {exc}")
                continue
            if len(text.strip()) < 500:
                errors.append(f"Document too short: {_display_rel(md_path, base)}")

    # 2. Check curriculum_meta.json
    meta_path = base / "curriculum_meta.json"
    meta_by_level: dict[str, dict[str, Any]] = {}
    if not meta_path.exists():
        errors.append("Missing curriculum_meta.json")
    else:
        meta = _safe_load_json_object(meta_path, base, errors)
        if meta is not None:
            levels_list = meta.get("levels", [])
            if not isinstance(levels_list, list):
                errors.append("curriculum_meta.json: 'levels' must be a list")
                levels_list = []
            for lvl_idx, lvl_entry in enumerate(levels_list):
                if not isinstance(lvl_entry, dict):
                    errors.append(f"curriculum_meta.json: levels[{lvl_idx}] must be an object")
            level_ids = [lvl.get("id") for lvl in levels_list if isinstance(lvl, dict)]
            if level_ids != list(LEVEL_ORDER):
                errors.append(
                    f"curriculum_meta.json levels expected {list(LEVEL_ORDER)}, got {level_ids}"
                )
            rules = meta.get("rules", {})
            if not isinstance(rules, dict):
                rules = {}
            if rules.get("portfolio_pass_pct") != 70:
                errors.append("curriculum_meta.json: portfolio_pass_pct should be 70")
            if rules.get("final_test_min_skill_pct") != 40:
                errors.append("curriculum_meta.json: final_test_min_skill_pct should be 40")
            meta_by_level = {
                lvl["id"]: lvl
                for lvl in levels_list
                if isinstance(lvl, dict) and isinstance(lvl.get("id"), str)
            }

    # 3. Validate placement test against JSON schema + semantic & voice checks
    placement_path = base / "niveaumeting" / "niveaumeting_config.json"
    placement_schema_path = _resolve_schema_path(base, "placement_schema.json")
    if not placement_path.exists():
        errors.append("Missing niveaumeting/niveaumeting_config.json")
    else:
        placement_schema = _safe_load_json_object(placement_schema_path, base, errors)
        placement = _safe_load_json_object(placement_path, base, errors)
        if placement_schema is not None and placement is not None:
            validator = Draft202012Validator(placement_schema)
            for err in sorted(validator.iter_errors(placement), key=str):
                errors.append(
                    f"niveaumeting_config.json schema error: {err.message} (path: {list(err.path)})"
                )

            seen_placement_filenames: set[str] = set()
            tracks_val = placement.get("tracks", [])
            if isinstance(tracks_val, list):
                for track in tracks_val:
                    if not isinstance(track, dict):
                        continue
                    tid = track.get("id", "?")
                    track_seen_qids: set[str] = set()
                    reading_sec = track.get("reading")
                    if isinstance(reading_sec, dict) and isinstance(reading_sec.get("passages"), list):
                        for p in reading_sec["passages"]:
                            if isinstance(p, dict):
                                validate_questions(
                                    p.get("questions", []),
                                    f"placement:{tid}:reading:{p.get('id', '?')}",
                                    errors,
                                    level_seen_ids=track_seen_qids,
                                )
                    listening_sec = track.get("listening")
                    if isinstance(listening_sec, dict) and isinstance(listening_sec.get("tracks"), list):
                        for lt in listening_sec["tracks"]:
                            if not isinstance(lt, dict):
                                continue
                            fname = lt.get("audio_filename", "")
                            if not isinstance(fname, str):
                                if fname is not None:
                                    errors.append(
                                        f"placement:{tid}:listening:{lt.get('id', '?')}: "
                                        f"invalid audio_filename {fname!r}"
                                    )
                            elif fname:
                                if fname in seen_placement_filenames:
                                    errors.append(
                                        f"placement:{tid}: duplicate audio_filename '{fname}'"
                                    )
                                seen_placement_filenames.add(fname)
                            _validate_track_speakers_and_dialogue(
                                lt, f"placement:{tid}:listening:{lt.get('id', '?')}", errors
                            )
                            validate_questions(
                                lt.get("questions", []),
                                f"placement:{tid}:listening:{lt.get('id', '?')}",
                                errors,
                                level_seen_ids=track_seen_qids,
                            )
                    writing_sec = track.get("writing")
                    if isinstance(writing_sec, dict) and "rubric" in writing_sec:
                        validate_rubric(writing_sec["rubric"], f"placement:{tid}:writing", errors)
                    speaking_sec = track.get("speaking")
                    if isinstance(speaking_sec, dict) and "rubric" in speaking_sec:
                        validate_rubric(speaking_sec["rubric"], f"placement:{tid}:speaking", errors)

    # 4. Validate all discovered level packages (A2, B1, B2, C1) via level_loader
    level_schema = _safe_load_json_object(
        _resolve_schema_path(base, "level_schema.json"), base, errors
    )
    if level_schema is not None:
        for lvl in discover_levels(content_dir=base):
            try:
                data = load_level(lvl, content_dir=base)
            except LevelLoadError as exc:
                errors.append(f"{lvl}: {exc}")
                continue
            validate_level(lvl, data, meta_by_level.get(lvl, {}), level_schema, errors)

    # 5. Placeholder & 31-pattern Copyright/Contamination Blocklist scan
    scan_content_blocklist(base, errors)

    return errors


def main(argv: list[str] | None = None) -> int:
    _ = argv
    errors = validate_all()
    if errors:
        print(f"VALIDATION FAILED ({len(errors)} error(s)):", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        return 1

    print(
        "VALIDATION PASSED: All schemas, rubrics (100p), answer keys, speakers, "
        "voices, parity rules, copyright guard, and documents are valid."
    )
    return 0


__all__ = [
    "ROOT",
    "CONTENT",
    "SCHEMA",
    "LEVEL_ORDER",
    "LevelLoadError",
    "VERIFIED_EN_VOICES",
    "VERIFIED_ENGLISH_VOICES",
    "EXPECTED_LANG_MODE",
    "WEIGHTED_RUBRIC_SECTIONS",
    "PLACEHOLDER_PATTERN",
    "COPYRIGHT_BLOCKLIST",
    "load_json",
    "validate_rubric",
    "validate_questions",
    "validate_level",
    "scan_content_blocklist",
    "validate_all",
    "main",
]


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Comprehensive stdlib unittest suite for all Milestone 2A pipelines.

Covers:
1. TestLevelLoaderAndSchema   — modular 9-file loading, monolithic fallback, Draft 2020-12 schema
2. TestValidateContent        — semantic, rubric, question, parity, voice, audio & copyright checks
3. TestBuildAudio             — 30-voice SSOT, SHA-256 manifest, 5x retry, Semaphore(2), flock, modes
4. TestBuildDocs              — all 7 DOCX/HTML fixes, NL/EN lang, 5-bundle builds & anti-leakage
5. TestBuildCanvas            — all 4 QTI types, double-escaping, presets, 7-module IMSCCs
6. TestBuildWebappData        — 5 generated JSONs, stale cleanup, confidentiality stripping & self-audit
7. TestVerifyOutputs          — full synthetic verify_all + negative leak/IMSCC/completeness/MP3 tests
8. TestBuildAllAndM1Regression — build_all CLI/order + read-only & isolated M1 regression verification

All mutable operations execute strictly inside ``tempfile.TemporaryDirectory()`` with zero writes
to ``content/`` or ``dist/`` and zero live network calls.
"""

from __future__ import annotations

import asyncio
import copy
import fcntl
import html
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import warnings
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any
from unittest.mock import patch
from xml.etree import ElementTree as ET
import zipfile

import edge_tts.exceptions
from docx import Document
from docx.oxml.ns import qn
from jsonschema import Draft202012Validator
from pydub import AudioSegment
from pydub.generators import Sine

ROOT: Path = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import (
    build_all,
    build_audio,
    build_canvas,
    build_docs,
    build_webapp_data,
    level_loader,
    validate_content,
    verify_outputs,
)

REPO_CONTENT: Path = ROOT / "content"
REPO_DIST: Path = ROOT / "dist"
LEVEL_SCHEMA: dict[str, Any] = json.loads(
    (REPO_CONTENT / "schema" / "level_schema.json").read_text(encoding="utf-8")
)
CURRICULUM_META: dict[str, Any] = json.loads(
    (REPO_CONTENT / "curriculum_meta.json").read_text(encoding="utf-8")
)
META_BY_LEVEL: dict[str, dict[str, Any]] = {
    entry["id"]: entry for entry in CURRICULUM_META["levels"]
}

# Cache real FFmpeg-encoded dummy MP3 bytes per (duration_ms, bitrate) inside process memory
# so repeated fixture generation stays fast while every file on disk is a real ffprobe-valid MP3.
_DUMMY_MP3_CACHE: dict[tuple[int, str], bytes] = {}


# ---------------------------------------------------------------------------
# Reusable Synthetic Level Fixture Factory (Zero Repo Mutations)
# ---------------------------------------------------------------------------


def make_dummy_mp3(path: Path, duration_ms: int = 11000, bitrate: str = "96k") -> Path:
    """Create a genuine FFmpeg-encoded mono MP3 file of ``duration_ms`` using pydub Sine."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    cache_key = (int(duration_ms), bitrate)
    cached = _DUMMY_MP3_CACHE.get(cache_key)
    if cached is None:
        seg = Sine(440).to_audio_segment(duration=duration_ms).apply_gain(-20)
        buf = io.BytesIO()
        seg.export(buf, format="mp3", bitrate=bitrate, parameters=["-ac", "1"])
        cached = buf.getvalue()
        _DUMMY_MP3_CACHE[cache_key] = cached
    path.write_bytes(cached)
    return path


def make_100p_rubric(
    rid: str,
    title: str,
    linked_item_id: str,
    sections: list[tuple[str, str, int]],
) -> dict[str, Any]:
    """Generate a schema-v2-valid 100-point rubric with 4 strictly descending bands per criterion."""
    criteria: list[dict[str, Any]] = []
    for cname, sec, max_pts in sections:
        band_pass = max(2, min(max_pts - 1, round(max_pts * 0.7)))
        band_dev = max(1, min(band_pass - 1, round(max_pts * 0.4)))
        criteria.append(
            {
                "name": cname,
                "section": sec,
                "max_points": max_pts,
                "bands": [
                    {
                        "points": max_pts,
                        "label": "Excellent",
                        "description": f"Consistently exceeds expectations for {cname.lower()}.",
                    },
                    {
                        "points": band_pass,
                        "label": "Proficient (Pass)",
                        "description": f"Meets the 70% pass standard for {cname.lower()}.",
                    },
                    {
                        "points": band_dev,
                        "label": "Developing",
                        "description": f"Partially meets the criteria for {cname.lower()}.",
                    },
                    {
                        "points": 0,
                        "label": "Not Yet Demonstrated",
                        "description": f"No sufficient evidence provided for {cname.lower()}.",
                    },
                ],
            }
        )
    return {
        "id": rid,
        "title": title,
        "linked_item_id": linked_item_id,
        "total_points": 100,
        "criteria": criteria,
    }


def _copy_base_m1_content(content_dir: Path) -> None:
    """Copy read-only M1 base content files into an isolated temporary ``content_dir``."""
    content_dir.mkdir(parents=True, exist_ok=True)
    meta_dst = content_dir / "curriculum_meta.json"
    if not meta_dst.exists():
        shutil.copy2(REPO_CONTENT / "curriculum_meta.json", meta_dst)

    algemeen_dst = content_dir / "algemeen"
    if not algemeen_dst.exists():
        shutil.copytree(REPO_CONTENT / "algemeen", algemeen_dst)

    niv_dst = content_dir / "niveaumeting"
    if not niv_dst.exists():
        shutil.copytree(REPO_CONTENT / "niveaumeting", niv_dst)

    schema_dst = content_dir / "schema"
    if not schema_dst.exists():
        shutil.copytree(REPO_CONTENT / "schema", schema_dst)


def _make_question_quad(
    prefix: str,
    *,
    sentinel_tag: str = "",
    audio_track_id: str | None = None,
    include_html_chars: bool = False,
) -> list[dict[str, Any]]:
    """Build 4 schema-valid questions exercising mcq, true_false, fill_blank, and short_answer."""
    special = " (check A & B where x < y > 0)" if include_html_chars else ""
    key_suffix = f" {sentinel_tag}" if sentinel_tag else ""
    q_mcq: dict[str, Any] = {
        "id": f"{prefix}_q1",
        "type": "mcq",
        "section_label": "Part A — Selection",
        "prompt": f"Choose the clearest workplace phrase{special}.",
        "options": [
            "A. Confirm the delivery schedule in writing.",
            "B. Ignore the timetable & leave early.",
            "C. Cancel all client notes without warning.",
            "D. Delay the briefing until next year.",
        ],
        "points": 1,
        "answer": "A",
        "explanation": f"Option A confirms the schedule clearly.{key_suffix}",
    }
    q_tf: dict[str, Any] = {
        "id": f"{prefix}_q2",
        "type": "true_false",
        "prompt": f"A polite briefing states the exact deadline{special}.",
        "options": ["True", "False"],
        "points": 1,
        "answer": "True",
        "explanation": f"Clear deadlines prevent workplace misunderstandings.{key_suffix}",
    }
    q_fb: dict[str, Any] = {
        "id": f"{prefix}_q3",
        "type": "fill_blank",
        "prompt": f"Complete the sentence: Please ___ the report before 16:00{special}.",
        "points": 1,
        "answer": "finalise",
        "accepted_answers": ["finalize", "complete"],
        "explanation": f"Use 'finalise' (or 'complete') for finishing a document.{key_suffix}",
    }
    q_sa: dict[str, Any] = {
        "id": f"{prefix}_q4",
        "type": "short_answer",
        "prompt": f"Write one concise sentence explaining why teamwork matters{special}.",
        "points": 2,
        "answer": (
            f"Teamwork shares skills & ensures x < y > 0 targets are met.{key_suffix}"
            if include_html_chars
            else f"Teamwork shares practical skills and keeps projects on schedule.{key_suffix}"
        ),
        "explanation": f"Any clear, accurate sentence naming collaboration earns full marks.{key_suffix}",
    }
    questions = [q_mcq, q_tf, q_fb, q_sa]
    if audio_track_id is not None:
        for q in questions:
            q["audio_track_id"] = audio_track_id
    return questions


def _make_single_question(
    prefix: str,
    cycle_idx: int,
    *,
    sentinel_tag: str = "",
    audio_track_id: str | None = None,
) -> list[dict[str, Any]]:
    """Return 1 schema-valid question cycling across mcq/true_false/fill_blank/short_answer."""
    quad = _make_question_quad(prefix, sentinel_tag=sentinel_tag, audio_track_id=audio_track_id)
    chosen = quad[cycle_idx % len(quad)]
    chosen["id"] = f"{prefix}_q1"
    return [chosen]


def make_synthetic_level(
    level_id: str,
    content_dir: Path,
    *,
    modular: bool = True,
    with_audio_dir: Path | None = None,
    copy_base_content: bool = True,
) -> dict[str, Any]:
    """Generate a 100% schema-v2-valid, curriculum_meta-exact synthetic level for a2/b1/b2/c1.

    Writes either the 9 disjoint modular JSON files (``modular=True``) or a single
    ``level_data.json`` (``modular=False``) into ``content_dir / level_id`` and optionally
    creates real 11-second dummy MP3s inside ``with_audio_dir / level_id``.
    """
    if level_id not in level_loader.LEVEL_ORDER:
        raise ValueError(f"Unsupported synthetic level_id '{level_id}'")

    content_dir = Path(content_dir)
    if copy_base_content:
        _copy_base_m1_content(content_dir)

    meta_lvl = META_BY_LEVEL[level_id]
    cefr = meta_lvl["code"]
    lvl_up = level_id.upper()
    mode_map = {
        "a2": "bilingual_nl_en",
        "b1": "en_with_nl_grammar",
        "b2": "en_only",
        "c1": "en_academic",
    }
    lang_mode = mode_map[level_id]

    # Distinct confidential sentinels (copyright-clean, zero placeholders)
    s_exam_key = f"SENTINEL_{lvl_up}_EXAM_KEY_ALPHA"
    s_transcript = f"SENTINEL_{lvl_up}_TRANSCRIPT_BETA"
    s_final_read_title = f"SENTINEL_{lvl_up}_FINAL_READING_GAMMA"
    s_final_write_title = f"SENTINEL_{lvl_up}_FINAL_WRITING_DELTA"
    s_part2_q = f"SENTINEL_{lvl_up}_PART2_SPEAKING_OMEGA"
    s_assessor = f"SENTINEL_{lvl_up}_ASSESSOR_SIGMA"
    s_book_secret = f"SENTINEL_{lvl_up}_BOOK_SECRET_ZETA"
    s_colloc_key = f"SENTINEL_{lvl_up}_COLLOC_KEY_KAPPA"

    # ---- Listening tracks & Rubrics accumulators ----
    listening_tracks: list[dict[str, Any]] = []
    rubrics: list[dict[str, Any]] = []

    def add_track(
        tid: str,
        purpose: str,
        track_type: str,
        self_study: bool,
        title: str,
        filename: str,
        play_twice: bool,
        speech_rate: str,
        extra_line: str = "",
        dictation_pauses: bool = False,
    ) -> str:
        line_one: dict[str, Any] = {
            "speaker": "Alex",
            "text": f"Welcome to the briefing for {title}. {extra_line}".strip(),
        }
        line_two: dict[str, Any] = {
            "speaker": "Sam",
            "text": f"Thank you, I have noted the schedule for {tid}.",
        }
        if dictation_pauses:
            line_one["pause_after_ms"] = 4000
            line_one["repeat_pause_after_ms"] = 2000
            line_two["pause_after_ms"] = 4000
            line_two["repeat_pause_after_ms"] = 2000

        listening_tracks.append(
            {
                "id": tid,
                "purpose": purpose,
                "track_type": track_type,
                "student_self_study": self_study,
                "title": title,
                "audio_filename": filename,
                "play_twice": play_twice,
                "speech_rate": speech_rate,
                "intro_pause_ms": 2500 if track_type == "practice_listening" else 3500,
                "intro_text": f"Listen carefully to {title}.",
                "speakers": {
                    "Narrator": "en-GB-LibbyNeural",
                    "Alex": "en-AU-WilliamMultilingualNeural",
                    "Sam": "en-GB-RyanNeural",
                },
                "dialogue": [line_one, line_two],
            }
        )
        return tid

    # ---- 1. Modules ----
    modules: list[dict[str, Any]] = []

    def make_lesson(num: int, mod_id: str, include_nl: bool) -> dict[str, Any]:
        return {
            "lesson_number": num,
            "title": f"Lesson {num} — Practical Structure ({mod_id})",
            "objectives": [
                f"Apply core workplace conventions for {mod_id} lesson {num}.",
                "Check spelling, register, and clarity before submitting work.",
            ],
            "theory_md": (
                f"Focus on clear organisation and accurate tone in lesson {num} of `{mod_id}`. "
                "Keep sentences direct and well structured."
            ),
            "theory_nl_support_md": (
                f"Nederlandse ondersteuning voor les {num} van {mod_id}: werk stap voor stap."
                if include_nl
                else None
            ),
            "model_example_md": f"Dear colleague, here is the brief update for step {num}.",
            "exercises": (
                _make_question_quad(f"{mod_id}_l{num}", include_html_chars=True)
                if num == 1
                else _make_single_question(f"{mod_id}_l{num}", num)
            ),
        }

    if level_id == "a2":
        a2_mods = [
            (
                "a2_introducing",
                "Introducing for Starters",
                "basis",
                "speaking_rubric",
                [("Content & Personal Details", "general", 50), ("Pronunciation & Clarity", "general", 30), ("Visual Support", "general", 20)],
                None,
                False,
            ),
            (
                "a2_numbers",
                "Numbers for Starters (0–100)",
                "basis",
                "speaking_writing_test",
                [("Counting 0–100 Aloud", "general", 50), ("Spelling & Writing Numbers", "general", 50)],
                None,
                True,
            ),
            (
                "a2_spelling",
                "Spelling for Starters",
                "basis",
                "speaking_rubric",
                [("Alphabet Accuracy", "general", 40), ("Spelling Names Clearly", "general", 30), ("Pace & Fluency", "general", 30)],
                None,
                False,
            ),
            (
                "a2_timetelling",
                "What's the Time?",
                "basis",
                "speaking_rubric",
                [("12/24-Hour Conversion", "general", 25), ("Quarter & Half Hours", "general", 25), ("Pronunciation", "general", 25), ("Spontaneous Response", "general", 25)],
                None,
                False,
            ),
        ]
        for idx, (mid, mname, cat, atype, r_secs, w_dict, with_q) in enumerate(a2_mods, 1):
            rid = f"rubric_{mid}"
            rubrics.append(make_100p_rubric(rid, f"Rubric {mname}", mid, r_secs))
            assess: dict[str, Any] = {
                "type": atype,
                "title": f"Assessment — {mname}",
                "duration_minutes": 15,
                "word_range": None,
                "time_limit_desc": "5 minutes live",
                "student_instructions_md": f"Prepare and perform the supervised task for {mname} clearly.",
                "teacher_instructions_md": f"Assess {mname} live without digital aids. {s_exam_key}",
                "audio_track_id": None,
                "rubric_id": rid,
                "weights": w_dict,
            }
            if with_q:
                assess["questions"] = _make_question_quad(f"{mid}_assess", sentinel_tag=s_exam_key)
            modules.append(
                {
                    "id": mid,
                    "name": mname,
                    "category": cat,
                    "period": 1 if idx <= 2 else 2,
                    "weeks": 2,
                    "ai_policy": "Live classroom assessment without AI or phones.",
                    "lessons": [make_lesson(1, mid, include_nl=True)],
                    "assessment": assess,
                }
            )
    elif level_id == "b1":
        dict_tid = add_track(
            "b1_dictation_01",
            "practice_dictation",
            "dictation",
            True,
            "B1 Workplace Spelling Dictation",
            "b1_dictation_01.mp3",
            True,
            "-10%",
            extra_line=s_transcript,
            dictation_pauses=True,
        )
        rubrics.append(
            make_100p_rubric(
                "rubric_b1_spelling",
                "Rubric B1 Spelling",
                "b1_spelling",
                [("Word Dictation", "general", 25), ("Sentence Dictation", "general", 25), ("Oral Spelling", "general", 25), ("Punctuation", "general", 25)],
            )
        )
        rubrics.append(
            make_100p_rubric(
                "rubric_b1_informal_writing",
                "Rubric B1 Informal Writing",
                "b1_informal_writing",
                [("Task Completion", "general", 25), ("Organisation", "general", 25), ("Vocabulary & Tone", "general", 25), ("Grammar & Spelling", "general", 25)],
            )
        )
        modules.extend(
            [
                {
                    "id": "b1_spelling",
                    "name": "Spelling Apprentice",
                    "category": "basis",
                    "period": 1,
                    "weeks": 3,
                    "ai_policy": "In-class dictation and oral check without AI tools.",
                    "lessons": [make_lesson(1, "b1_spelling", include_nl=True)],
                    "assessment": {
                        "type": "dictation_and_speaking",
                        "title": "B1 Spelling Dictation & Oral Check",
                        "duration_minutes": 20,
                        "word_range": None,
                        "time_limit_desc": "20 minutes in class",
                        "student_instructions_md": "Listen to the dictation and write every word accurately.",
                        "teacher_instructions_md": f"Play the dictation twice in class. {s_exam_key}",
                        "audio_track_id": dict_tid,
                        "questions": _make_question_quad("b1_spelling_assess", sentinel_tag=s_exam_key),
                        "rubric_id": "rubric_b1_spelling",
                        "weights": None,
                    },
                },
                {
                    "id": "b1_informal_writing",
                    "name": "Informal Writing",
                    "category": "writing",
                    "period": 1,
                    "weeks": 4,
                    "ai_policy": "Supervised in-class writing without AI or translation tools.",
                    "lessons": [make_lesson(n, "b1_informal_writing", include_nl=True) for n in range(1, 5)],
                    "assessment": {
                        "type": "writing_rubric",
                        "title": "B1 Informal Email Writing Test",
                        "duration_minutes": 40,
                        "word_range": "120–160 words",
                        "time_limit_desc": "40 minutes supervised",
                        "student_instructions_md": "Write an informal email to a colleague about your placement week.",
                        "teacher_instructions_md": f"Administer on paper in class. {s_exam_key}",
                        "audio_track_id": None,
                        "rubric_id": "rubric_b1_informal_writing",
                        "weights": None,
                    },
                },
            ]
        )
    elif level_id == "b2":
        rubrics.append(
            make_100p_rubric(
                "rubric_b2_pechakucha",
                "Rubric B2 Pecha Kucha (20/80)",
                "b2_pechakucha",
                [
                    ("Preparation Script & Slide Flow", "script", 20),
                    ("Live Delivery & 20x20 Timing", "live", 40),
                    ("Language Range & Q&A Interaction", "live", 40),
                ],
            )
        )
        rubrics.append(
            make_100p_rubric(
                "rubric_b2_formal_writing",
                "Rubric B2 Formal Writing",
                "b2_formal_writing",
                [("Task Achievement", "general", 25), ("Cohesion & Structure", "general", 25), ("Formal Register", "general", 25), ("Accuracy", "general", 25)],
            )
        )
        modules.extend(
            [
                {
                    "id": "b2_pechakucha",
                    "name": "Pecha Kucha Presentation (20×20s)",
                    "category": "speaking",
                    "period": 1,
                    "weeks": 4,
                    "ai_policy": "Live timed 20×20s presentation with spontaneous Q&A.",
                    "lessons": [make_lesson(1, "b2_pechakucha", include_nl=False)],
                    "assessment": {
                        "type": "script_and_live_rubric",
                        "title": "B2 Pecha Kucha Live Presentation",
                        "duration_minutes": 15,
                        "word_range": None,
                        "time_limit_desc": "6 min 40 sec (20 slides × 20s) + Q&A",
                        "student_instructions_md": "Upload your slide deck script (20%) and present live (80%).",
                        "teacher_instructions_md": f"Verify timing strictly at 20s per slide. {s_exam_key}",
                        "audio_track_id": None,
                        "rubric_id": "rubric_b2_pechakucha",
                        "weights": {"preparation_script_pct": 20, "live_execution_pct": 80},
                    },
                },
                {
                    "id": "b2_formal_writing",
                    "name": "Formal Writing",
                    "category": "writing",
                    "period": 2,
                    "weeks": 4,
                    "ai_policy": "Supervised in-class formal letter without AI assistance.",
                    "lessons": [make_lesson(n, "b2_formal_writing", include_nl=False) for n in range(1, 4)],
                    "assessment": {
                        "type": "writing_rubric",
                        "title": "B2 Formal Advisory Letter Test",
                        "duration_minutes": 45,
                        "word_range": "180–230 words",
                        "time_limit_desc": "45 minutes in class",
                        "student_instructions_md": "Write a formal advisory letter addressing a workplace proposal.",
                        "teacher_instructions_md": f"Collect handwritten or locked-browser scripts. {s_exam_key}",
                        "audio_track_id": None,
                        "rubric_id": "rubric_b2_formal_writing",
                        "weights": None,
                    },
                },
            ]
        )
    else:  # c1
        for rid, title, linked in (
            ("rubric_c1_aw1", "Rubric C1 Academic Writing I", "c1_academic_writing_1"),
            ("rubric_c1_aw2", "Rubric C1 Academic Writing II", "c1_academic_writing_2"),
            ("rubric_c1_tedx", "Rubric C1 TEDxTalk Presentation", "c1_tedxtalk"),
        ):
            rubrics.append(
                make_100p_rubric(
                    rid,
                    title,
                    linked,
                    [("Argument & Depth", "general", 25), ("Structure & Cohesion", "general", 25), ("Academic Lexis", "general", 25), ("Accuracy & Delivery", "general", 25)],
                )
            )
        modules.extend(
            [
                {
                    "id": "c1_academic_writing_1",
                    "name": "Academic Writing I: Essay & Cohesive Devices",
                    "category": "writing",
                    "period": 1,
                    "weeks": 5,
                    "ai_policy": "Process portfolio plus supervised final essay without AI.",
                    "lessons": [make_lesson(n, "c1_academic_writing_1", include_nl=False) for n in range(1, 5)],
                    "assessment": {
                        "type": "writing_rubric",
                        "title": "C1 Academic Essay Assessment",
                        "duration_minutes": 60,
                        "word_range": "280–350 words",
                        "time_limit_desc": "60 minutes supervised",
                        "student_instructions_md": "Write a balanced academic essay using cohesive devices.",
                        "teacher_instructions_md": f"Grade with rubric_c1_aw1 in supervised conditions. {s_exam_key}",
                        "audio_track_id": None,
                        "rubric_id": "rubric_c1_aw1",
                        "weights": None,
                    },
                },
                {
                    "id": "c1_academic_writing_2",
                    "name": "Academic Writing II: Opinion & Newspaper Article",
                    "category": "writing",
                    "period": 2,
                    "weeks": 5,
                    "ai_policy": "Controlled classroom editorial writing without AI.",
                    "lessons": [make_lesson(n, "c1_academic_writing_2", include_nl=False) for n in range(1, 5)],
                    "assessment": {
                        "type": "writing_rubric",
                        "title": "C1 Opinion Article Assessment",
                        "duration_minutes": 60,
                        "word_range": "280–350 words",
                        "time_limit_desc": "60 minutes supervised",
                        "student_instructions_md": "Write an editorial opinion article for an international readership.",
                        "teacher_instructions_md": f"Assess persuasive style and evidence. {s_exam_key}",
                        "audio_track_id": None,
                        "rubric_id": "rubric_c1_aw2",
                        "weights": None,
                    },
                },
                {
                    "id": "c1_tedxtalk",
                    "name": "TEDxTalk Presentation (12 minutes)",
                    "category": "speaking",
                    "period": 3,
                    "weeks": 4,
                    "ai_policy": "Live unscripted 12-minute talk (±30s) followed by critical Q&A.",
                    "lessons": [make_lesson(1, "c1_tedxtalk", include_nl=False)],
                    "assessment": {
                        "type": "speaking_rubric",
                        "title": "C1 TEDxTalk Live Performance",
                        "duration_minutes": 20,
                        "word_range": None,
                        "time_limit_desc": "12 minutes (±30 seconds) live + Q&A",
                        "student_instructions_md": "Deliver a compelling 12-minute talk without reading from notes.",
                        "teacher_instructions_md": f"Time talk strictly within 11:30–12:30. {s_exam_key}",
                        "audio_track_id": None,
                        "rubric_id": "rubric_c1_tedx",
                        "weights": None,
                    },
                },
            ]
        )

    # ---- 2. Vocabulary & Collocations ----
    vocab_meta = next(it for it in meta_lvl["portfolio_items"] if it["id"] == f"{level_id}_vocab")
    req_vocab_units = vocab_meta["required_units"]
    req_vocab_tests = vocab_meta["total_tests"]

    pos_cycle = ("noun", "verb", "adj", "adv", "prep", "conj", "phrase")
    vocabulary_units: list[dict[str, Any]] = []
    for u_num in range(1, req_vocab_units + 1):
        part_idx = 1 if u_num <= 5 else (2 if u_num <= 10 else 3)
        words = [
            {
                "word": f"{level_id}term{u_num}w{w_i}",
                "pos": pos_cycle[(w_i - 1) % len(pos_cycle)],
                "definition_en": f"Practical workplace concept {w_i} from unit {u_num}.",
                "translation_nl": f"Praktijkbegrip {w_i} uit eenheid {u_num}.",
                "example": f"We use {level_id}term{u_num}w{w_i} during daily briefings.",
            }
            for w_i in range(1, 16)
        ]
        vocabulary_units.append(
            {
                "id": f"{level_id}_vocab_u{u_num:02d}",
                "part": f"Part {part_idx}",
                "unit_number": u_num,
                "theme": f"Workplace Theme {u_num}",
                "words": words,
                "exercises": (
                    _make_question_quad(f"{level_id}_vu{u_num:02d}", include_html_chars=True)
                    if u_num == 1
                    else _make_single_question(f"{level_id}_vu{u_num:02d}", u_num)
                ),
            }
        )

    vocabulary_tests: list[dict[str, Any]] = [
        {
            "id": f"{level_id}_vocab_test_{t_i}",
            "part": f"Part {t_i}",
            "title": f"{cefr} Vocabulary Test {t_i}",
            "duration_minutes": 20,
            "pass_pct": 70,
            "ai_policy": "Supervised vocabulary test without external resources.",
            "questions": (
                _make_question_quad(
                    f"{level_id}_vt{t_i}",
                    sentinel_tag=s_exam_key,
                    include_html_chars=True,
                )
                if t_i == 1
                else _make_single_question(
                    f"{level_id}_vt{t_i}",
                    t_i,
                    sentinel_tag=s_exam_key,
                )
            ),
        }
        for t_i in range(1, req_vocab_tests + 1)
    ]

    collocation_modules: list[dict[str, Any]] = []
    if level_id == "c1":
        for cm_idx, track_lbl in ((1, "B2 Core Collocations"), (2, "C1 Academic Collocations")):
            cm_id = f"c1_colloc_m{cm_idx}"
            collocation_modules.append(
                {
                    "id": cm_id,
                    "portfolio_item_id": "c1_collocations",
                    "track": track_lbl,
                    "title": f"Collocations Module {cm_idx}: {track_lbl}",
                    "lessons": [
                        {
                            "lesson_number": l_no,
                            "title": f"{track_lbl} — Lesson {l_no}",
                            "collocations": [
                                {
                                    "phrase": f"draw a distinction ({cm_idx}.{l_no})",
                                    "category": "verb+noun",
                                    "meaning_en": "Identify a clear difference between two concepts.",
                                    "translation_nl": "een duidelijk onderscheid maken",
                                    "example": "Analysts draw a distinction between cost and value.",
                                }
                            ],
                            "exercises": (
                                _make_question_quad(f"{cm_id}_l{l_no}")
                                if l_no == 1
                                else _make_single_question(f"{cm_id}_l{l_no}", l_no)
                            ),
                        }
                        for l_no in range(1, 5)
                    ],
                    "test": {
                        "id": f"{cm_id}_test",
                        "title": f"Collocations Summative Test {cm_idx}",
                        "duration_minutes": 20,
                        "pass_pct": 70,
                        "ai_policy": "Closed-book classroom collocations assessment.",
                        "questions": (
                            _make_question_quad(f"{cm_id}_t", sentinel_tag=s_colloc_key)
                            if cm_idx == 1
                            else _make_single_question(f"{cm_id}_t", cm_idx, sentinel_tag=s_colloc_key)
                        ),
                    },
                }
            )

    # ---- 3. Grammar ----
    grammar_units: list[dict[str, Any]] = []
    grammar_tests: list[dict[str, Any]] = []
    grammar_meta_items = [it for it in meta_lvl["portfolio_items"] if it["category"] == "grammar"]
    g_counter = 1
    for g_item in grammar_meta_items:
        gid = g_item["id"]
        topics = g_item["topics"]
        for t_idx, topic in enumerate(topics, 1):
            gu: dict[str, Any] = {
                "id": f"{level_id}_gram_{g_counter:02d}",
                "portfolio_item_id": gid,
                "part": "Part 2" if gid.endswith("_p2") else "Part 1",
                "topic": topic,
                "explanation_en_md": (
                    f"Use **{topic}** accurately to express clear time, logic, and workplace meaning."
                ),
                "explanation_nl_md": (
                    f"Nederlandse grammaticauitleg voor {topic}: let op de juiste werkwoordsvorm."
                    if level_id in ("a2", "b1")
                    else None
                ),
                "examples": [
                    f"Example 1 demonstrating {topic} in an MBO workplace setting.",
                    f"Example 2 showing accurate register for {topic}.",
                ],
                "common_mistakes": [
                    {
                        "wrong": f"Incorrect pattern for {topic}.",
                        "right": f"Accurate pattern for {topic}.",
                        "why": "Check subject-verb agreement and word order.",
                    }
                ],
                "exercises": (
                    _make_question_quad(f"{level_id}_gu{g_counter:02d}", include_html_chars=True)
                    if g_counter == 1
                    else _make_single_question(f"{level_id}_gu{g_counter:02d}", g_counter)
                ),
            }
            if g_item["assessment_type"] == "five_micro_tests":
                gu["deepening_exercises"] = (
                    _make_question_quad(f"{level_id}_gu{g_counter:02d}_deep")
                    if t_idx == 1
                    else _make_single_question(f"{level_id}_gu{g_counter:02d}_deep", t_idx)
                )
            grammar_units.append(gu)
            g_counter += 1

        if g_item["assessment_type"] == "five_micro_tests":
            for m_idx, topic in enumerate(topics, 1):
                grammar_tests.append(
                    {
                        "id": f"{gid}_micro_{m_idx}",
                        "portfolio_item_id": gid,
                        "subtest_index": m_idx,
                        "title": f"Grammar P2 Micro-Test {m_idx}: {topic}",
                        "topics_covered": [topic],
                        "duration_minutes": 15,
                        "pass_pct": 70,
                        "ai_policy": "Closed-book end-of-lesson micro-test.",
                        "questions": (
                            _make_question_quad(f"{gid}_mt{m_idx}", sentinel_tag=s_exam_key)
                            if m_idx == 1
                            else _make_single_question(f"{gid}_mt{m_idx}", m_idx, sentinel_tag=s_exam_key)
                        ),
                    }
                )
        else:
            grammar_tests.append(
                {
                    "id": f"{gid}_test",
                    "portfolio_item_id": gid,
                    "subtest_index": 1,
                    "title": f"{g_item['title']} — Summative Test",
                    "topics_covered": list(topics),
                    "duration_minutes": 30,
                    "pass_pct": 70,
                    "ai_policy": "Supervised closed-book grammar test.",
                    "questions": _make_question_quad(
                        f"{gid}_gt",
                        sentinel_tag=s_exam_key,
                    ),
                }
            )

    grammar_enrichment_units: list[dict[str, Any]] | None = None
    if level_id == "b2":
        grammar_enrichment_units = [
            {
                "id": "b2_gram_extra_01",
                "portfolio_item_id": "b2_grammar_p2",
                "part": "Enrichment",
                "topic": "Inversion & Emphasis in Formal Reports",
                "explanation_en_md": (
                    "Use negative adverbial inversion sparingly to emphasise key report findings."
                ),
                "explanation_nl_md": None,
                "examples": [
                    "Rarely have we observed such consistent customer satisfaction.",
                    "Not only did the team finish early, but they also cut waste.",
                ],
                "common_mistakes": [
                    {
                        "wrong": "Rarely we have seen this result.",
                        "right": "Rarely have we seen this result.",
                        "why": "Invert the auxiliary verb before the subject after a negative adverbial.",
                    }
                ],
                "exercises": _make_question_quad("b2_gram_extra_01"),
            }
        ]

    # ---- 4. ERK Units & Subtests ----
    skills_meta = next(it for it in meta_lvl["portfolio_items"] if it["id"] == f"{level_id}_skills")
    req_erk_units = skills_meta["required_units"]
    erk_speech_rate = "-10%" if level_id == "a2" else ("-4%" if level_id == "b1" else "0%")
    erk_units: list[dict[str, Any]] = []
    for e_num in range(1, req_erk_units + 1):
        tid = add_track(
            f"{level_id}_erk_{e_num:02d}",
            "practice_erk",
            "practice_listening",
            True,
            f"{cefr} Unit {e_num} Workplace Listening",
            f"{level_id}_erk_{e_num:02d}.mp3",
            False,
            erk_speech_rate,
            extra_line=s_transcript if e_num == 1 else "",
        )
        erk_units.append(
            {
                "id": f"{level_id}_erk_u{e_num:02d}",
                "unit_number": e_num,
                "title": f"{cefr} Skills Unit {e_num}: Workplace Communication",
                "theme": f"Professional Context {e_num}",
                "can_do_goal": f"Can understand and respond to {cefr} workplace updates in unit {e_num}.",
                "reading": {
                    "title": f"Unit {e_num} Briefing Note",
                    "source_type": "Internal memo",
                    "text": (
                        f"Memo {e_num}: Our logistics team has organised a new morning handover "
                        "so every apprentice knows their safety responsibilities before opening."
                    ),
                    "questions": (
                        _make_question_quad(f"{level_id}_eu{e_num:02d}_r")
                        if e_num == 1
                        else _make_single_question(f"{level_id}_eu{e_num:02d}_r", e_num)
                    ),
                },
                "listening": {
                    "audio_track_id": tid,
                    "instructions": "Listen to the recording and answer the comprehension questions.",
                    "questions": (
                        _make_question_quad(f"{level_id}_eu{e_num:02d}_l")
                        if e_num == 1
                        else _make_single_question(f"{level_id}_eu{e_num:02d}_l", e_num + 1)
                    ),
                },
                "speaking": {
                    "prompt_md": f"Discuss two improvements for workplace handover {e_num} with a partner.",
                    "useful_phrases": ["In my view, we could...", "That is a practical point because..."],
                    "task_format": "Pair discussion (4 minutes)",
                },
                "writing": {
                    "prompt_md": f"Write a brief follow-up message summarising handover {e_num}.",
                    "word_range": "80–120 words",
                    "model_checklist": ["Clear greeting and sign-off", "At least two concrete actions"],
                },
            }
        )

    subtest_ranges = {
        "a2": [],
        "b1": [],
        "b2": [("Units 1–5", 1), ("Units 6–10", 2)],
        "c1": [("Units 1–4", 1), ("Units 5–9", 2), ("Units 10–14", 3)],
    }[level_id]
    erk_subtests: list[dict[str, Any]] = []
    for urange, st_idx in subtest_ranges:
        st_tid = add_track(
            f"{level_id}_subtest_{st_idx}",
            "subtest_erk",
            "exam_listening",
            False,
            f"{cefr} ERK Subtest {st_idx} Audio",
            f"{level_id}_subtest_{st_idx}.mp3",
            True,
            "-2%",
            extra_line=s_transcript,
        )
        erk_subtests.append(
            {
                "id": f"{level_id}_erk_subtest_{st_idx}",
                "title": f"{cefr} ERK Module Subtest {st_idx} ({urange})",
                "units_range": urange,
                "duration_minutes": 45,
                "pass_pct": 70,
                "ai_policy": "Supervised module subtest without phones or AI.",
                "reading": {
                    "instructions_student": "Read the passage carefully and answer all questions.",
                    "passages": [
                        {
                            "id": f"{level_id}_st{st_idx}_p1",
                            "title": f"{cefr} Subtest {st_idx} Operational Review",
                            "source_type": "Case study",
                            "text": (
                                f"Operational review {st_idx} examines how regional centres reduced "
                                "turnaround times by standardising daily checklists."
                            ),
                            "questions": (
                                _make_question_quad(f"{level_id}_st{st_idx}_r", sentinel_tag=s_exam_key)
                                if st_idx == 1
                                else _make_single_question(f"{level_id}_st{st_idx}_r", st_idx, sentinel_tag=s_exam_key)
                            ),
                        }
                    ],
                },
                "listening": {
                    "instructions_student": "You will hear the recording twice.",
                    "audio_track_ids": [st_tid],
                    "questions": (
                        _make_question_quad(
                            f"{level_id}_st{st_idx}_l",
                            sentinel_tag=s_exam_key,
                            audio_track_id=st_tid,
                        )
                        if st_idx == 1
                        else _make_single_question(
                            f"{level_id}_st{st_idx}_l",
                            st_idx + 1,
                            sentinel_tag=s_exam_key,
                            audio_track_id=st_tid,
                        )
                    ),
                },
                "use_of_english_questions": (
                    _make_question_quad(f"{level_id}_st{st_idx}_uoe", sentinel_tag=s_exam_key)
                    if st_idx == 1
                    else _make_single_question(f"{level_id}_st{st_idx}_uoe", st_idx + 2, sentinel_tag=s_exam_key)
                ),
            }
        )

    # ---- 5. Books & Reading List ----
    reading_list = [
        {
            "title": "The Hound of the Baskervilles",
            "author": "Arthur Conan Doyle",
            "approx_pages": 190,
            "genre": "Detective fiction",
            "public_domain_eu": True,
            "public_domain_global": True,
            "availability_note": "Public domain worldwide; available free via digital libraries.",
        },
        {
            "title": "Nineteen Eighty-Four (EU Edition Note Example)",
            "author": "George Orwell",
            "approx_pages": 280,
            "genre": "Dystopian fiction",
            "public_domain_eu": True,
            "public_domain_global": False,
            "availability_note": "Public domain in the EU; borrow from local library elsewhere.",
        },
        {
            "title": "A Room with a View",
            "author": "E. M. Forster",
            "approx_pages": 210,
            "genre": "Classic novel",
            "public_domain_eu": True,
            "public_domain_global": True,
            "availability_note": "Public domain worldwide; freely accessible.",
        },
    ]

    book_assignments: list[dict[str, Any]] = []
    book_meta_items = [it for it in meta_lvl["portfolio_items"] if it["category"] == "reading_book"]
    for b_idx, b_item in enumerate(book_meta_items, 1):
        bid = b_item["id"]
        rid = f"rubric_{bid}"
        if bid == "b2_book2":
            r_secs = [("Prepared Questions & Analysis", "prep", 50), ("Live Interview & Probing", "live", 50)]
            b_weights = {"preparation_questions_pct": 50, "live_interview_pct": 50}
        elif bid == "c1_book1":
            r_secs = [("Written Literary Analysis", "written", 60), ("Mandatory 5-Min Oral Defence", "defence", 40)]
            b_weights = None
        else:
            r_secs = [("Comprehension", "general", 25), ("Analysis", "general", 25), ("Language Accuracy", "general", 25), ("Authenticity", "general", 25)]
            b_weights = None
        rubrics.append(make_100p_rubric(rid, f"Rubric {b_item['title']}", bid, r_secs))
        book_assignments.append(
            {
                "id": bid,
                "book_number": b_idx,
                "title": b_item["title"],
                "assessment_type": b_item["assessment_type"],
                "pass_pct": 70,
                "ai_policy": (
                    "Supervised in-class book assessment without AI assistance; includes live oral probing."
                    if level_id in ("b2", "c1")
                    else b_item["ai_proof"]
                ),
                "requires_oral_defence": (bid == "c1_book1"),
                "weights": b_weights,
                "student_instructions_md": (
                    f"Choose a suitable {cefr} book, keep handwritten reading notes, and prepare for assessment."
                ),
                "teacher_guide_md": f"Select two unseen prompts for {bid} and check reading authenticity. {s_book_secret}",
                "universal_questions": [
                    {
                        "id": f"{bid}_uq1",
                        "prompt": f"Explain a turning point in your chosen book. ({s_book_secret})",
                        "focus": "Plot analysis & authentic comprehension",
                        "is_unprepared_probing": True,
                        "points": 10,
                        "assessor_guidance": "Verify concrete detail from the text rather than a generic summary.",
                    }
                ],
                "rubric_id": rid,
            }
        )

    # ---- 6. Final Test (4 skills + 2 confidential listening tracks + 2 rubrics) ----
    ft_tid1 = add_track(
        f"{level_id}_final_l1",
        "final_exam",
        "exam_listening",
        False,
        f"{cefr} Final Exam Listening Part 1",
        f"{level_id}_final_l1.mp3",
        True,
        "-2%",
        extra_line=s_transcript,
    )
    ft_tid2 = add_track(
        f"{level_id}_final_l2",
        "final_exam",
        "exam_listening",
        False,
        f"{cefr} Final Exam Listening Part 2",
        f"{level_id}_final_l2.mp3",
        True,
        "-2%",
        extra_line=s_transcript,
    )

    fw_rid = f"rubric_{level_id}_final_writing"
    fs_rid = f"rubric_{level_id}_final_speaking"
    rubrics.append(
        make_100p_rubric(
            fw_rid,
            f"Rubric {cefr} Final Exam Writing",
            f"{level_id}_final_writing",
            [("Task Completion", "general", 25), ("Cohesion", "general", 25), ("Vocabulary", "general", 25), ("Grammar", "general", 25)],
        )
    )
    rubrics.append(
        make_100p_rubric(
            fs_rid,
            f"Rubric {cefr} Final Exam Speaking",
            f"{level_id}_final_speaking",
            [("Fluency & Interaction", "general", 25), ("Content", "general", 25), ("Vocabulary", "general", 25), ("Pronunciation & Grammar", "general", 25)],
        )
    )

    final_test: dict[str, Any] = {
        "pass_avg_pct": 70,
        "min_skill_pct": 40,
        "reading": {
            "duration_minutes": 40,
            "instructions_student": "Read the text carefully and answer all questions independently.",
            "passages": [
                {
                    "id": f"{level_id}_ft_p1",
                    "title": s_final_read_title,
                    "source_type": "Feature article",
                    "text": (
                        "Vocational training institutes across Europe increasingly combine practical "
                        "workplace projects with clear English communication standards."
                    ),
                    "questions": _make_question_quad(
                        f"{level_id}_ft_r1",
                        sentinel_tag=s_exam_key,
                        include_html_chars=True,
                    ),
                }
            ],
        },
        "listening": {
            "duration_minutes": 35,
            "instructions_student": "You will hear each recording twice.",
            "audio_track_ids": [ft_tid1, ft_tid2],
            "questions": (
                _make_question_quad(f"{level_id}_ft_l1", sentinel_tag=s_exam_key, audio_track_id=ft_tid1)
                + _make_question_quad(f"{level_id}_ft_l2", sentinel_tag=s_exam_key, audio_track_id=ft_tid2)
            ),
        },
        "writing": {
            "duration_minutes": 45,
            "word_range": "120–160 words" if level_id == "b1" else "180–230 words",
            "ai_policy": "Supervised in-class writing exam without AI or internet.",
            "prompt_title": s_final_write_title,
            "scenario": "Your supervisor asked you to summarise a workplace improvement proposal clearly.",
            "requirements": [
                "State the purpose in the opening paragraph.",
                "Provide at least two practical recommendations.",
            ],
            "rubric_id": fw_rid,
        },
        "speaking": {
            "duration_minutes": 10,
            "format": "3-minute prepared pitch + 5-minute spontaneous follow-up Q&A.",
            "preparation_minutes": 5,
            "part1_pitch": {
                "instructions": "Select one topic card and present your viewpoint clearly.",
                "cards": [
                    "Card A: Improving sustainable habits at your placement company.",
                    "Card B: Preparing international visitors for a smooth welcome.",
                ],
            },
            "part2_questions": [
                f"What challenge would you expect first? ({s_part2_q})",
                "How would you evaluate whether the change worked?",
            ],
            "assessor_notes": f"Prompt for spontaneous elaboration without interrupting. {s_assessor}",
            "rubric_id": fs_rid,
        },
    }

    # ---- 7. Assemble canonical v2 level dict ----
    meta_chunk: dict[str, Any] = {
        "schema_version": "2.0.0",
        "level_id": level_id,
        "cefr_code": cefr,
        "name": meta_lvl["name"],
        "title": f"Engels op Niveau — {cefr} {meta_lvl['name']}",
        "progression_label": meta_lvl["progression_label"],
        "instruction_language_mode": lang_mode,
        "instruction_language_note": (
            "English only: full English immersion throughout all lessons and assessments."
            if level_id in ("b2", "c1")
            else meta_lvl["instruction_language"]
        ),
        "lesson_structure": copy.deepcopy(meta_lvl["lesson_structure"]),
        "curriculum_overview": {
            "intro_md": (
                f"Welcome to **{cefr} ({meta_lvl['name']})**. Complete all portfolio components "
                "across at least 10 weeks before taking the 4-skill Final Exam."
            ),
            "cefr_can_do": {
                "listening": f"Can follow {cefr} workplace conversations and announcements.",
                "reading": f"Can extract key details from {cefr} workplace texts.",
                "writing": f"Can produce structured {cefr} messages and reports.",
                "speaking": f"Can deliver organised {cefr} updates and explanations.",
                "interaction": f"Can handle routine and unexpected {cefr} questions.",
            },
            "period_planning": [
                {
                    "period": 1,
                    "weeks": "Weeks 1–10",
                    "modules_label": f"{cefr} Core",
                    "focus": "Core modules, vocabulary, grammar, and ERK skills.",
                    "portfolio_targets": [it["id"] for it in meta_lvl["portfolio_items"]],
                }
            ],
        },
    }

    grammar_chunk: dict[str, Any] = {
        "grammar_units": grammar_units,
        "grammar_tests": grammar_tests,
    }
    if grammar_enrichment_units is not None:
        grammar_chunk["grammar_enrichment_units"] = grammar_enrichment_units

    chunks: dict[str, dict[str, Any]] = {
        "meta.json": meta_chunk,
        "modules.json": {"modules": modules},
        "vocabulary.json": {
            "vocabulary_units": vocabulary_units,
            "vocabulary_tests": vocabulary_tests,
            "collocation_modules": collocation_modules,
        },
        "grammar.json": grammar_chunk,
        "erk_units.json": {
            "erk_units": erk_units,
            "erk_subtests": erk_subtests,
        },
        "books.json": {
            "reading_list": reading_list,
            "book_assignments": book_assignments,
        },
        "final_test.json": {"final_test": final_test},
        "listening_tracks.json": {"listening_tracks": listening_tracks},
        "rubrics.json": {"rubrics": rubrics},
    }

    merged: dict[str, Any] = {}
    for chunk in chunks.values():
        merged.update(chunk)

    lvl_dir = content_dir / level_id
    lvl_dir.mkdir(parents=True, exist_ok=True)
    if modular:
        for fname, payload in chunks.items():
            (lvl_dir / fname).write_text(
                json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
    else:
        (lvl_dir / level_loader.MONOLITHIC_FILENAME).write_text(
            json.dumps(merged, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    if with_audio_dir is not None:
        audio_lvl_dir = Path(with_audio_dir) / level_id
        for lt in listening_tracks:
            make_dummy_mp3(audio_lvl_dir / lt["audio_filename"], duration_ms=11000)

    return merged


def _ffprobe_info(mp3_path: Path) -> dict[str, Any]:
    """Return full ffprobe format + stream JSON for an MP3 file."""
    res = subprocess.run(
        [
            "ffprobe",
            "-v",
            "quiet",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(mp3_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(res.stdout)


def _extract_pdf_text(pdf_path: Path) -> str:
    res = subprocess.run(["pdftotext", str(pdf_path), "-"], capture_output=True, text=True, check=True)
    return res.stdout


def _extract_pdf_pages(pdf_path: Path) -> int:
    res = subprocess.run(["pdfinfo", str(pdf_path)], capture_output=True, text=True, check=True)
    for line in res.stdout.splitlines():
        if line.startswith("Pages:"):
            return int(line.split(":", 1)[1].strip())
    raise AssertionError(f"Pages line missing in pdfinfo output for {pdf_path}")


def _extract_docx_all_text(docx_path: Path) -> str:
    doc = Document(str(docx_path))
    parts: list[str] = [p.text for p in doc.paragraphs]
    for tbl in doc.tables:
        for row in tbl.rows:
            for cell in row.cells:
                parts.extend(p.text for p in cell.paragraphs)
    for sec in doc.sections:
        parts.extend(p.text for p in sec.header.paragraphs)
        parts.extend(p.text for p in sec.footer.paragraphs)
    return "\n".join(parts)


_SHARED_B1_TMP: tempfile.TemporaryDirectory[str] | None = None
_SHARED_B1_INFO: dict[str, Any] | None = None


def _get_shared_b1_bundle() -> dict[str, Any]:
    """Lazily build one complete read-only synthetic B1 bundle inside a TemporaryDirectory.

    Contains real ``build_level_docs("b1")`` (5 PDFs + 5 DOCXs), 13 real 11-second dummy MP3s,
    and real ``build_level_imscc("b1")``. Cleaned up automatically by ``tearDownModule()``.
    """
    global _SHARED_B1_TMP, _SHARED_B1_INFO
    if _SHARED_B1_INFO is not None:
        return _SHARED_B1_INFO

    _SHARED_B1_TMP = tempfile.TemporaryDirectory()
    root = Path(_SHARED_B1_TMP.name)
    cdir = root / "content"
    ddir = root / "dist"
    data = make_synthetic_level("b1", cdir, modular=True, with_audio_dir=ddir / "audio")
    with redirect_stdout(io.StringIO()):
        doc_files = build_docs.build_level_docs("b1", out_dir=ddir / "docs" / "b1", content_dir=cdir)
        imscc_path = build_canvas.build_level_imscc(
            "b1",
            content_dir=cdir,
            audio_dir=ddir / "audio",
            canvas_out=ddir / "canvas",
        )
    _SHARED_B1_INFO = {
        "content_dir": cdir,
        "dist_dir": ddir,
        "data": data,
        "doc_files": doc_files,
        "imscc_path": imscc_path,
    }
    return _SHARED_B1_INFO


def tearDownModule() -> None:
    """Clean up any module-scoped TemporaryDirectory after tests finish."""
    global _SHARED_B1_TMP, _SHARED_B1_INFO
    if _SHARED_B1_TMP is not None:
        _SHARED_B1_TMP.cleanup()
        _SHARED_B1_TMP = None
    _SHARED_B1_INFO = None


# ---------------------------------------------------------------------------
# 1. TestLevelLoaderAndSchema
# ---------------------------------------------------------------------------


class TestLevelLoaderAndSchema(unittest.TestCase):
    """Verify modular 9-file loading, monolithic fallback, error guards & Draft 2020-12 schema."""

    def test_modular_load_all_four_levels(self) -> None:
        validator = Draft202012Validator(LEVEL_SCHEMA)
        with tempfile.TemporaryDirectory() as tmp:
            cdir = Path(tmp) / "content"
            expected_data: dict[str, dict[str, Any]] = {}
            for lvl in ("a2", "b1", "b2", "c1"):
                expected_data[lvl] = make_synthetic_level(lvl, cdir, modular=True)

            self.assertEqual(level_loader.discover_levels(cdir), ["a2", "b1", "b2", "c1"])
            for lvl in ("a2", "b1", "b2", "c1"):
                srcs = level_loader.get_level_source_files(lvl, cdir)
                self.assertEqual([p.name for p in srcs], list(level_loader.MODULAR_FILES))
                loaded = level_loader.load_level(lvl, cdir)
                self.assertEqual(loaded, expected_data[lvl])
                schema_errors = list(validator.iter_errors(loaded))
                self.assertEqual(schema_errors, [], f"{lvl} schema errors: {schema_errors}")

    def test_monolithic_fallback_load(self) -> None:
        validator = Draft202012Validator(LEVEL_SCHEMA)
        with tempfile.TemporaryDirectory() as tmp:
            cdir_mod = Path(tmp) / "mod"
            cdir_mono = Path(tmp) / "mono"
            make_synthetic_level("b1", cdir_mod, modular=True)
            make_synthetic_level("b1", cdir_mono, modular=False)

            self.assertEqual(level_loader.discover_levels(cdir_mono), ["b1"])
            srcs = level_loader.get_level_source_files("b1", cdir_mono)
            self.assertEqual([p.name for p in srcs], [level_loader.MONOLITHIC_FILENAME])

            mod_data = level_loader.load_level("b1", cdir_mod)
            mono_data = level_loader.load_level("b1", cdir_mono)
            self.assertEqual(mono_data, mod_data)
            self.assertEqual(list(validator.iter_errors(mono_data)), [])

    def test_split_brain_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cdir = Path(tmp) / "content"
            data = make_synthetic_level("b1", cdir, modular=True)
            # Full modular + level_data.json
            (cdir / "b1" / "level_data.json").write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaises(level_loader.LevelLoadError) as ctx:
                level_loader.load_level("b1", cdir)
            self.assertIn("split-brain", str(ctx.exception).lower())

            # Partial modular + level_data.json also rejected as split-brain
            (cdir / "b1" / "rubrics.json").unlink()
            with self.assertRaises(level_loader.LevelLoadError) as ctx2:
                level_loader.load_level("b1", cdir)
            self.assertIn("split-brain", str(ctx2.exception).lower())

    def test_duplicate_top_level_and_intra_file_keys_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cdir = Path(tmp) / "content"
            make_synthetic_level("b1", cdir, modular=True)

            # Cross-file duplicate top-level key
            rub_path = cdir / "b1" / "rubrics.json"
            rub_obj = json.loads(rub_path.read_text(encoding="utf-8"))
            rub_obj["modules"] = []
            rub_path.write_text(json.dumps(rub_obj), encoding="utf-8")
            with self.assertRaises(level_loader.LevelLoadError) as ctx:
                level_loader.load_level("b1", cdir)
            self.assertIn("duplicate top-level key 'modules'", str(ctx.exception))
            self.assertIn("rubrics.json", str(ctx.exception))
            self.assertIn("modules.json", str(ctx.exception))

            # Intra-file duplicate key
            cdir2 = Path(tmp) / "content2"
            make_synthetic_level("b1", cdir2, modular=True)
            (cdir2 / "b1" / "rubrics.json").write_text(
                '{"rubrics": [], "rubrics": []}\n', encoding="utf-8"
            )
            with self.assertRaises(level_loader.LevelLoadError) as ctx2:
                level_loader.load_level("b1", cdir2)
            self.assertIn("duplicate JSON key 'rubrics'", str(ctx2.exception))

    def test_missing_modular_file_and_invalid_level_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cdir = Path(tmp) / "content"
            make_synthetic_level("a2", cdir, modular=True)
            (cdir / "a2" / "books.json").unlink()

            # Still discovered so validation catches incomplete directories
            self.assertIn("a2", level_loader.discover_levels(cdir))
            with self.assertRaises(level_loader.LevelLoadError) as ctx:
                level_loader.load_level("a2", cdir)
            self.assertIn("books.json", str(ctx.exception))

            # Unknown level_id rejected
            with self.assertRaises(level_loader.LevelLoadError):
                level_loader.load_level("c2", cdir)
            # Valid level_id absent from disk rejected
            with self.assertRaises(level_loader.LevelLoadError):
                level_loader.load_level("c1", cdir)

    def test_schema_negative_assertions(self) -> None:
        validator = Draft202012Validator(LEVEL_SCHEMA)
        with tempfile.TemporaryDirectory() as tmp:
            base_b2 = make_synthetic_level("b2", Path(tmp) / "content", modular=True)

            # 1. Invalid question.type
            bad_qtype = copy.deepcopy(base_b2)
            bad_qtype["vocabulary_units"][0]["exercises"][0]["type"] = "matching"
            self.assertTrue(list(validator.iter_errors(bad_qtype)))

            # 2. rubric.total_points != 100
            bad_rubric = copy.deepcopy(base_b2)
            bad_rubric["rubrics"][0]["total_points"] = 90
            self.assertTrue(list(validator.iter_errors(bad_rubric)))

            # 3. Invalid instruction_language_mode
            bad_lang = copy.deepcopy(base_b2)
            bad_lang["instruction_language_mode"] = "dutch_only"
            self.assertTrue(list(validator.iter_errors(bad_lang)))

            # 4. subtest_erk with student_self_study=True
            bad_subtest_audio = copy.deepcopy(base_b2)
            for lt in bad_subtest_audio["listening_tracks"]:
                if lt["purpose"] == "subtest_erk":
                    lt["student_self_study"] = True
                    break
            self.assertTrue(list(validator.iter_errors(bad_subtest_audio)))

            # 5. final_exam with student_self_study=True
            bad_exam_audio = copy.deepcopy(base_b2)
            for lt in bad_exam_audio["listening_tracks"]:
                if lt["purpose"] == "final_exam":
                    lt["student_self_study"] = True
                    break
            self.assertTrue(list(validator.iter_errors(bad_exam_audio)))

            # 6. Missing required ai_policy
            bad_ai = copy.deepcopy(base_b2)
            del bad_ai["modules"][0]["ai_policy"]
            self.assertTrue(list(validator.iter_errors(bad_ai)))

    def test_invalid_utf8_and_split_brain_source_files_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # 1. Invalid UTF-8 bytes in monolithic level_data.json -> LevelLoadError (not UnicodeDecodeError)
            cdir_mono = Path(tmp) / "mono_utf8"
            make_synthetic_level("b1", cdir_mono, modular=False)
            (cdir_mono / "b1" / level_loader.MONOLITHIC_FILENAME).write_bytes(b"\xff\xfe\x00\x80")
            with self.assertRaises(level_loader.LevelLoadError) as ctx_mono:
                level_loader.load_level("b1", cdir_mono)
            self.assertIn("unable to read/decode", str(ctx_mono.exception).lower())

            # 2. Invalid UTF-8 bytes in modular JSON -> LevelLoadError (not UnicodeDecodeError)
            cdir_mod = Path(tmp) / "mod_utf8"
            make_synthetic_level("b1", cdir_mod, modular=True)
            (cdir_mod / "b1" / "meta.json").write_bytes(b"\xff\xfe\x00\x80")
            with self.assertRaises(level_loader.LevelLoadError) as ctx_mod:
                level_loader.load_level("b1", cdir_mod)
            self.assertIn("unable to read/decode", str(ctx_mod.exception).lower())

            # 3. Split-brain directory rejected in BOTH get_level_source_files() and load_level()
            cdir_sb = Path(tmp) / "split_brain"
            data = make_synthetic_level("b1", cdir_sb, modular=True)
            (cdir_sb / "b1" / level_loader.MONOLITHIC_FILENAME).write_text(
                json.dumps(data), encoding="utf-8"
            )
            with self.assertRaises(level_loader.LevelLoadError) as ctx_sb_src:
                level_loader.get_level_source_files("b1", cdir_sb)
            self.assertIn("split-brain", str(ctx_sb_src.exception).lower())
            with self.assertRaises(level_loader.LevelLoadError) as ctx_sb_load:
                level_loader.load_level("b1", cdir_sb)
            self.assertIn("split-brain", str(ctx_sb_load.exception).lower())

            # Partial modular + level_data.json also rejected by get_level_source_files()
            (cdir_sb / "b1" / "rubrics.json").unlink()
            with self.assertRaises(level_loader.LevelLoadError) as ctx_sb_part:
                level_loader.get_level_source_files("b1", cdir_sb)
            self.assertIn("split-brain", str(ctx_sb_part.exception).lower())


# ---------------------------------------------------------------------------
# 2. TestValidateContent
# ---------------------------------------------------------------------------


class TestValidateContent(unittest.TestCase):
    """Verify semantic, rubric, question, parity, voice/audio, and copyright guards."""

    def test_valid_synthetic_levels_pass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cdir = Path(tmp) / "content"
            for lvl in ("a2", "b1", "b2", "c1"):
                data = make_synthetic_level(lvl, cdir, modular=True)
                errs: list[str] = []
                validate_content.validate_level(lvl, data, META_BY_LEVEL[lvl], LEVEL_SCHEMA, errs)
                self.assertEqual(errs, [], f"{lvl} failed validate_level: {errs}")

            all_errs = validate_content.validate_all(content_dir=cdir)
            self.assertEqual(all_errs, [], f"validate_all errors: {all_errs}")

    def test_rubric_invariants_negative(self) -> None:
        base_r = make_100p_rubric(
            "r_test",
            "Test Rubric",
            "b1_spelling",
            [("C1", "general", 50), ("C2", "general", 50)],
        )

        # Sum != 100
        r_sum = copy.deepcopy(base_r)
        r_sum["criteria"][1]["max_points"] = 45
        r_sum["criteria"][1]["bands"][0]["points"] = 45
        errs: list[str] = []
        validate_content.validate_rubric(r_sum, "sum", errs)
        self.assertTrue(any("sum of criterion max_points" in e for e in errs))

        # Top band != max_points
        r_top = copy.deepcopy(base_r)
        r_top["criteria"][0]["bands"][0]["points"] = 48
        errs = []
        validate_content.validate_rubric(r_top, "top", errs)
        self.assertTrue(any("highest band" in e for e in errs))

        # Missing 0p floor
        r_floor = copy.deepcopy(base_r)
        r_floor["criteria"][0]["bands"][-1]["points"] = 5
        errs = []
        validate_content.validate_rubric(r_floor, "floor", errs)
        self.assertTrue(any("must be 0" in e for e in errs))

        # Non-descending bands
        r_desc = copy.deepcopy(base_r)
        r_desc["criteria"][0]["bands"][1]["points"] = 20
        r_desc["criteria"][0]["bands"][2]["points"] = 25
        errs = []
        validate_content.validate_rubric(r_desc, "desc", errs)
        self.assertTrue(any("strictly descending" in e for e in errs))

        # Broken B2 Pecha Kucha (20/80 -> 30/70) and B2 Book 2 (50/50 -> 40/60)
        with tempfile.TemporaryDirectory() as tmp:
            b2 = make_synthetic_level("b2", Path(tmp) / "content", modular=True)
            for r in b2["rubrics"]:
                if r["linked_item_id"] == "b2_pechakucha":
                    r["criteria"][0]["max_points"] = 30
                    r["criteria"][0]["bands"][0]["points"] = 30
                    r["criteria"][1]["max_points"] = 30
                    r["criteria"][1]["bands"][0]["points"] = 30
                elif r["linked_item_id"] == "b2_book2":
                    r["criteria"][0]["max_points"] = 40
                    r["criteria"][0]["bands"][0]["points"] = 40
                    r["criteria"][1]["max_points"] = 60
                    r["criteria"][1]["bands"][0]["points"] = 60
            errs = []
            validate_content.validate_level("b2", b2, META_BY_LEVEL["b2"], LEVEL_SCHEMA, errs)
            self.assertTrue(any("section 'script' weight sum is 30, expected 20" in e for e in errs))
            self.assertTrue(any("section 'live' weight sum is 70, expected 80" in e for e in errs))
            self.assertTrue(any("section 'prep' weight sum is 40, expected 50" in e for e in errs))
            self.assertTrue(any("section 'live' weight sum is 60, expected 50" in e for e in errs))

    def test_question_validation_and_unknown_qtype(self) -> None:
        bad_qs = [
            {
                "id": "q_mcq_bad_ans",
                "type": "mcq",
                "prompt": "Pick one",
                "options": ["A. One", "B. Two", "C. Three"],
                "points": 1,
                "answer": "D",
                "explanation": "Bad letter",
            },
            {
                "id": "q_mcq_few_opts",
                "type": "mcq",
                "prompt": "Pick one",
                "options": ["A. One", "B. Two"],
                "points": 1,
                "answer": "A",
                "explanation": "Too few options",
            },
            {
                "id": "q_tf_bad",
                "type": "true_false",
                "prompt": "True or false?",
                "options": ["True", "False"],
                "points": 1,
                "answer": "Maybe",
                "explanation": "Bad TF",
            },
            {
                "id": "q_sa_empty",
                "type": "short_answer",
                "prompt": "Explain.",
                "points": 2,
                "answer": "   ",
                "explanation": "Empty model answer",
            },
            {
                "id": "q_fb_empty",
                "type": "fill_blank",
                "prompt": "Fill ___",
                "points": 1,
                "answer": "",
                "accepted_answers": ["ok", "  "],
                "explanation": "Empty fill_blank and blank accepted_answers",
            },
            {
                "id": "q_unknown_type",
                "type": "drag_drop",
                "prompt": "Unknown type",
                "points": 1,
                "answer": "X",
                "explanation": "Hits else branch",
            },
        ]
        errs: list[str] = []
        validate_content.validate_questions(bad_qs, "test_qs", errs)
        joined = "\n".join(errs)
        self.assertIn("not in option keys", joined)
        self.assertIn("MCQ needs at least 3 options", joined)
        self.assertIn("must be True or False", joined)
        self.assertIn("short_answer missing model answer", joined)
        self.assertIn("fill_blank missing non-empty answer", joined)
        self.assertIn("accepted_answers must be a list of non-empty strings", joined)
        self.assertIn("unsupported question type 'drag_drop'", joined)

        # Cross-level duplicate question ID caught
        with tempfile.TemporaryDirectory() as tmp:
            b1 = make_synthetic_level("b1", Path(tmp) / "content", modular=True)
            dup_id = b1["vocabulary_units"][0]["exercises"][0]["id"]
            b1["grammar_units"][0]["exercises"][0]["id"] = dup_id
            lvl_errs: list[str] = []
            validate_content.validate_level("b1", b1, META_BY_LEVEL["b1"], LEVEL_SCHEMA, lvl_errs)
            self.assertTrue(any(f"duplicate question id '{dup_id}' across level" in e for e in lvl_errs))

    def test_curriculum_meta_parity_negative(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # B1 parity breaks: vocab unit count, word count, vocab test count, missing portfolio item
            b1 = make_synthetic_level("b1", Path(tmp) / "b1_c", modular=True)
            b1_bad = copy.deepcopy(b1)
            b1_bad["vocabulary_units"].pop()  # 14 instead of 15
            b1_bad["vocabulary_units"][0]["words"].pop()  # 14 instead of 15
            b1_bad["vocabulary_tests"].pop()  # 2 instead of 3
            b1_bad["modules"] = [m for m in b1_bad["modules"] if m["id"] != "b1_spelling"]
            errs: list[str] = []
            validate_content.validate_level("b1", b1_bad, META_BY_LEVEL["b1"], LEVEL_SCHEMA, errs)
            joined = "\n".join(errs)
            self.assertIn("vocabulary_units count is 14, expected 15", joined)
            self.assertIn("has 14 words, expected 15", joined)
            self.assertIn("vocabulary_tests count is 2, expected 3", joined)
            self.assertIn("missing portfolio_items from curriculum_meta.json: ['b1_spelling']", joined)

            # B2 parity breaks: 4 grammar micro-tests instead of 5 & 1 ERK subtest instead of 2
            b2 = make_synthetic_level("b2", Path(tmp) / "b2_c", modular=True)
            b2_bad = copy.deepcopy(b2)
            b2_bad["grammar_tests"] = [
                t for t in b2_bad["grammar_tests"] if t["id"] != "b2_grammar_p2_micro_5"
            ]
            b2_bad["erk_subtests"].pop()
            errs = []
            validate_content.validate_level("b2", b2_bad, META_BY_LEVEL["b2"], LEVEL_SCHEMA, errs)
            joined = "\n".join(errs)
            self.assertIn("five_micro_tests) has 4 tests, expected 5", joined)
            self.assertIn("erk_subtests count is 1, expected 2", joined)

            # C1 parity breaks: collocations count & c1_book1.requires_oral_defence == False
            c1 = make_synthetic_level("c1", Path(tmp) / "c1_c", modular=True)
            c1_bad = copy.deepcopy(c1)
            c1_bad["collocation_modules"].pop()
            for ba in c1_bad["book_assignments"]:
                if ba["id"] == "c1_book1":
                    ba["requires_oral_defence"] = False
            errs = []
            validate_content.validate_level("c1", c1_bad, META_BY_LEVEL["c1"], LEVEL_SCHEMA, errs)
            joined = "\n".join(errs)
            self.assertIn("expected 2 collocation_modules on C1, got 1", joined)
            self.assertIn("c1_book1.requires_oral_defence must be True", joined)

    def test_audio_speaker_voice_allowlist_and_orphan_tracks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            b2 = make_synthetic_level("b2", Path(tmp) / "content", modular=True)
            bad = copy.deepcopy(b2)

            # Missing Narrator
            del bad["listening_tracks"][0]["speakers"]["Narrator"]
            # Undeclared dialogue speaker
            bad["listening_tracks"][1]["dialogue"][0]["speaker"] = "GhostSpeaker"
            # Stale en-AU-WilliamNeural voice
            bad["listening_tracks"][2]["speakers"]["Alex"] = "en-AU-WilliamNeural"
            # Duplicate audio_filename
            bad["listening_tracks"][3]["audio_filename"] = bad["listening_tracks"][4]["audio_filename"]
            # student_self_study=True on final_exam and subtest_erk
            for lt in bad["listening_tracks"]:
                if lt["purpose"] in ("final_exam", "subtest_erk"):
                    lt["student_self_study"] = True
            # Orphan unreferenced track
            orphan = copy.deepcopy(bad["listening_tracks"][5])
            orphan["id"] = "b2_orphan_track"
            orphan["audio_filename"] = "b2_orphan_track.mp3"
            bad["listening_tracks"].append(orphan)

            errs: list[str] = []
            validate_content.validate_level("b2", bad, META_BY_LEVEL["b2"], LEVEL_SCHEMA, errs)
            joined = "\n".join(errs)
            self.assertIn("missing 'Narrator' voice", joined)
            self.assertIn("unknown speaker 'GhostSpeaker'", joined)
            self.assertIn("unverified voice 'en-AU-WilliamNeural'", joined)
            self.assertIn("duplicate audio_filename", joined)
            self.assertIn("purpose='subtest_erk') must have student_self_study=False", joined)
            self.assertIn("purpose='final_exam') must have student_self_study=False", joined)
            self.assertIn("unreferenced orphan listening_tracks: ['b2_orphan_track']", joined)

    def test_copyright_blocklist_and_placeholder_guard(self) -> None:
        # 1. Zero false positives on real M1 content/
        m1_errs: list[str] = []
        validate_content.scan_content_blocklist(REPO_CONTENT, m1_errs)
        self.assertEqual(m1_errs, [], f"False positives on real M1 content/: {m1_errs}")

        # 2. Positive hits for every required marker
        markers = [
            "TODO",
            "FIXME",
            "TBD",
            "Flocabulary",
            "Ready for PET",
            "Macmillan",
            "Collins English for Life",
            "First Certificate Organiser",
            "Kelly Mott",
            "HKSAR",
            "ROC van Amsterdam",
            "ATHTH6m",
        ]
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "scan"
            base.mkdir()
            for idx, marker in enumerate(markers):
                ext = "md" if idx % 2 == 0 else "json"
                f = base / f"sample_{idx}.{ext}"
                if ext == "md":
                    f.write_text(f"# Sample\nContains tainted token: {marker}\n", encoding="utf-8")
                else:
                    f.write_text(json.dumps({"note": f"Tainted: {marker}"}), encoding="utf-8")
                errs: list[str] = []
                validate_content.scan_content_blocklist(base, errs)
                self.assertTrue(
                    any(marker.lower() in e.lower() for e in errs),
                    f"Marker '{marker}' was not caught by scan_content_blocklist (errs={errs})",
                )
                f.unlink()

    def test_multiline_json_blocklist_smuggling_and_benign_phrases(self) -> None:
        smuggling_cases = [
            ("nl_todo", json.dumps({"intro_md": "Overview\nTODO complete unit"}), "TODO"),
            ("tab_todo", json.dumps({"intro_md": "Overview\tTODO complete unit"}), "TODO"),
            ("nl_flocab", json.dumps({"intro_md": "Overview\nFlocabulary exercise"}), "Flocabulary"),
            ("nl_ready_cae", json.dumps({"intro_md": "Overview\nReady for CAE unit"}), "Ready for CAE"),
            ("nl_dest_b2", json.dumps({"intro_md": "Overview\nDestination B2 grammar"}), "Destination B2"),
            (
                "nl_target_reader",
                json.dumps({"note": "Target reader\nis fully informed about the task."}),
                "Target reader is fully informed",
            ),
            ("nl_rocva", json.dumps({"note": "School:\nROC van Amsterdam"}), "ROC van Amsterdam"),
            ("nl_hksar", json.dumps({"note": "Origin:\nHKSAR curriculum"}), "HKSAR"),
            ("unicode_escape", '{"note": "Source: \\u0046locabulary deck"}', "Flocabulary"),
            ("double_space_word_up", json.dumps({"note": "Song: Word  Up vocabulary"}), "Word Up"),
            ("double_space_dreams", json.dumps({"note": "Track: Dreams  for  Sale"}), "Dreams for Sale"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            scan_dir = Path(tmp) / "scan"
            scan_dir.mkdir()
            for slug, raw_json, expected_token in smuggling_cases:
                target = scan_dir / f"{slug}.json"
                target.write_text(raw_json + "\n", encoding="utf-8")
                errs: list[str] = []
                validate_content.scan_content_blocklist(scan_dir, errs)
                self.assertTrue(
                    any(expected_token.lower() in e.lower() for e in errs),
                    f"Smuggled payload '{slug}' ({expected_token}) missed by scan_content_blocklist: {errs}",
                )
                target.unlink()

            # Also verify validate_all() catches multiline JSON smuggling inside an isolated content tree
            cdir = Path(tmp) / "content_smuggle"
            make_synthetic_level("b1", cdir, modular=True)
            meta_p = cdir / "b1" / "meta.json"
            meta_obj = json.loads(meta_p.read_text(encoding="utf-8"))
            meta_obj["curriculum_overview"]["intro_md"] = (
                "Welcome.\nTODO\nFlocabulary\nReady for CAE\nDestination B2\n"
                "Target reader\nis fully informed\nROC van Amsterdam\nHKSAR"
            )
            meta_p.write_text(json.dumps(meta_obj, indent=2), encoding="utf-8")
            val_errs = validate_content.validate_all(content_dir=cdir)
            joined_val = "\n".join(val_errs).lower()
            for expected in (
                "todo",
                "flocabulary",
                "ready for cae",
                "destination b2",
                "target reader is fully informed",
                "roc van amsterdam",
                "hksar",
            ):
                self.assertIn(expected, joined_val, f"validate_all missed '{expected}': {val_errs}")

            # Benign phrases must produce 0 false positives in both JSON and Markdown
            benign_dir = Path(tmp) / "benign"
            benign_dir.mkdir()
            benign_phrases = [
                "Students can look a word up in a monolingual dictionary.",
                "I see both sides of the issue in this workplace debate.",
                "Equivalent to Cambridge/Anglia CEFR descriptors.",
                "Instelling: [Naam ROC / MBO-instelling]",
                "Book the client meeting through the local travel agency.",
            ]
            (benign_dir / "benign.json").write_text(
                json.dumps({"examples": benign_phrases}, indent=2), encoding="utf-8"
            )
            (benign_dir / "benign.md").write_text("\n".join(benign_phrases) + "\n", encoding="utf-8")
            benign_errs: list[str] = []
            validate_content.scan_content_blocklist(benign_dir, benign_errs)
            self.assertEqual(benign_errs, [], f"Benign phrases triggered false positives: {benign_errs}")

    def test_corrupt_utf8_and_json_handled_gracefully_by_validate_all(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # 1. Invalid UTF-8 in algemeen/*.md -> structured error, no UnicodeDecodeError crash
            c1 = Path(tmp) / "bad_md_utf8"
            _copy_base_m1_content(c1)
            (c1 / "algemeen" / "studiehandleiding.md").write_bytes(b"\xff\xfe\x00\x80")
            errs1 = validate_content.validate_all(content_dir=c1)
            self.assertTrue(any("Unable to read/decode" in e and "studiehandleiding.md" in e for e in errs1), errs1)

            # 2. Invalid UTF-8 in curriculum_meta.json -> structured error, no crash
            c2 = Path(tmp) / "bad_meta_utf8"
            _copy_base_m1_content(c2)
            (c2 / "curriculum_meta.json").write_bytes(b"\xff\xfe\x00\x80")
            errs2 = validate_content.validate_all(content_dir=c2)
            self.assertTrue(any("Unable to read/decode" in e and "curriculum_meta.json" in e for e in errs2), errs2)

            # 3. Corrupt JSON syntax in curriculum_meta.json -> structured error, no crash
            c3 = Path(tmp) / "bad_meta_json"
            _copy_base_m1_content(c3)
            (c3 / "curriculum_meta.json").write_text("{corrupt: json", encoding="utf-8")
            errs3 = validate_content.validate_all(content_dir=c3)
            self.assertTrue(any("Invalid JSON" in e and "curriculum_meta.json" in e for e in errs3), errs3)

            # 4. Non-object root JSON in curriculum_meta.json -> structured error, no crash
            c4 = Path(tmp) / "bad_meta_root"
            _copy_base_m1_content(c4)
            (c4 / "curriculum_meta.json").write_text("[1, 2, 3]\n", encoding="utf-8")
            errs4 = validate_content.validate_all(content_dir=c4)
            self.assertTrue(any("expected object" in e and "curriculum_meta.json" in e for e in errs4), errs4)

    def test_rubric_duplicate_linked_item_and_owner_mismatch_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            b2 = make_synthetic_level("b2", Path(tmp) / "content", modular=True)

            # 1. Exact duplicate linked_item_id + owner mismatch: reassign b2_pechakucha rubric to b2_formal_writing
            #    with 4x25p general criteria (attempting to bypass 20/80 weighting check)
            bad_dup = copy.deepcopy(b2)
            for idx, r in enumerate(bad_dup["rubrics"]):
                if r["id"] == "rubric_b2_pechakucha":
                    bad_dup["rubrics"][idx] = make_100p_rubric(
                        "rubric_b2_pechakucha",
                        "Reassigned Pecha Kucha Rubric",
                        "b2_formal_writing",
                        [("C1", "general", 25), ("C2", "general", 25), ("C3", "general", 25), ("C4", "general", 25)],
                    )
                    break
            errs_dup: list[str] = []
            validate_content.validate_level("b2", bad_dup, META_BY_LEVEL["b2"], LEVEL_SCHEMA, errs_dup)
            joined_dup = "\n".join(errs_dup)
            self.assertIn("duplicate rubric linked_item_id 'b2_formal_writing'", joined_dup)
            self.assertIn(
                "module 'b2_pechakucha' assessment references rubric 'rubric_b2_pechakucha' "
                "whose linked_item_id is 'b2_formal_writing', expected 'b2_pechakucha'",
                joined_dup,
            )

            # 2. Non-duplicate owner mismatches across book_assignments and final_test writing/speaking
            bad_swap = copy.deepcopy(b2)
            bad_swap["final_test"]["writing"]["rubric_id"], bad_swap["final_test"]["speaking"]["rubric_id"] = (
                bad_swap["final_test"]["speaking"]["rubric_id"],
                bad_swap["final_test"]["writing"]["rubric_id"],
            )
            bad_swap["book_assignments"][0]["rubric_id"], bad_swap["book_assignments"][1]["rubric_id"] = (
                bad_swap["book_assignments"][1]["rubric_id"],
                bad_swap["book_assignments"][0]["rubric_id"],
            )
            errs_swap: list[str] = []
            validate_content.validate_level("b2", bad_swap, META_BY_LEVEL["b2"], LEVEL_SCHEMA, errs_swap)
            joined_swap = "\n".join(errs_swap)
            self.assertIn("final_test.writing references rubric", joined_swap)
            self.assertIn("expected 'b2_final_writing'", joined_swap)
            self.assertIn("final_test.speaking references rubric", joined_swap)
            self.assertIn("expected 'b2_final_speaking'", joined_swap)
            self.assertIn("book_assignment 'b2_book1' references rubric", joined_swap)
            self.assertIn("book_assignment 'b2_book2' references rubric", joined_swap)

    def test_question_level_audio_track_id_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            b2 = make_synthetic_level("b2", Path(tmp) / "content_b2", modular=True)
            c1 = make_synthetic_level("c1", Path(tmp) / "content_c1", modular=True)

            # 1. Unknown audio_track_id rejected
            bad_unk = copy.deepcopy(b2)
            bad_unk["grammar_units"][0]["exercises"][0]["audio_track_id"] = "b2_unknown_track_99"
            errs_unk: list[str] = []
            validate_content.validate_level("b2", bad_unk, META_BY_LEVEL["b2"], LEVEL_SCHEMA, errs_unk)
            self.assertTrue(any("unknown audio_track_id 'b2_unknown_track_99'" in e for e in errs_unk), errs_unk)

            # 2. Confidential final_exam / subtest_erk tracks rejected across student practice collections
            deep_unit_idx = next(
                i for i, gu in enumerate(b2["grammar_units"]) if gu.get("deepening_exercises")
            )
            student_targets = [
                ("modules", lambda d, tid: d["modules"][0]["lessons"][0]["exercises"][0].__setitem__("audio_track_id", tid), "b2_final_l1"),
                ("vocabulary_units", lambda d, tid: d["vocabulary_units"][0]["exercises"][0].__setitem__("audio_track_id", tid), "b2_subtest_1"),
                ("grammar_units", lambda d, tid: d["grammar_units"][0]["exercises"][0].__setitem__("audio_track_id", tid), "b2_final_l1"),
                ("grammar_deepening", lambda d, tid: d["grammar_units"][deep_unit_idx]["deepening_exercises"][0].__setitem__("audio_track_id", tid), "b2_subtest_1"),
                ("grammar_enrichment", lambda d, tid: d["grammar_enrichment_units"][0]["exercises"][0].__setitem__("audio_track_id", tid), "b2_final_l1"),
                ("erk_reading", lambda d, tid: d["erk_units"][0]["reading"]["questions"][0].__setitem__("audio_track_id", tid), "b2_subtest_1"),
                ("erk_listening", lambda d, tid: d["erk_units"][0]["listening"]["questions"][0].__setitem__("audio_track_id", tid), "b2_final_l1"),
            ]
            for label, mutator, conf_tid in student_targets:
                mut = copy.deepcopy(b2)
                mutator(mut, conf_tid)
                errs_c: list[str] = []
                validate_content.validate_level("b2", mut, META_BY_LEVEL["b2"], LEVEL_SCHEMA, errs_c)
                joined_c = "\n".join(errs_c)
                self.assertIn(
                    "cannot reference confidential track",
                    joined_c,
                    f"Collection '{label}' failed to reject confidential track '{conf_tid}': {errs_c}",
                )

            # Also verify C1 collocation_modules[].lessons[].exercises rejects confidential tracks
            c1_bad = copy.deepcopy(c1)
            c1_bad["collocation_modules"][0]["lessons"][0]["exercises"][0]["audio_track_id"] = "c1_subtest_1"
            errs_c1: list[str] = []
            validate_content.validate_level("c1", c1_bad, META_BY_LEVEL["c1"], LEVEL_SCHEMA, errs_c1)
            self.assertTrue(
                any("cannot reference confidential track 'c1_subtest_1'" in e for e in errs_c1),
                errs_c1,
            )

            # 3. Mismatched unit track ID on erk_units[].listening.questions rejected
            bad_mismatch = copy.deepcopy(b2)
            bad_mismatch["erk_units"][0]["listening"]["questions"][0]["audio_track_id"] = "b2_erk_02"
            errs_mm: list[str] = []
            validate_content.validate_level("b2", bad_mismatch, META_BY_LEVEL["b2"], LEVEL_SCHEMA, errs_mm)
            self.assertTrue(
                any("not in erk_unit 'b2_erk_u01' listening audio_track_id" in e for e in errs_mm),
                errs_mm,
            )

            # 4. Positive sanity: valid self-study audio_track_id passes cleanly
            good_ref = copy.deepcopy(b2)
            good_ref["erk_units"][0]["listening"]["questions"][0]["audio_track_id"] = "b2_erk_01"
            good_ref["grammar_units"][0]["exercises"][0]["audio_track_id"] = "b2_erk_01"
            errs_ok: list[str] = []
            validate_content.validate_level("b2", good_ref, META_BY_LEVEL["b2"], LEVEL_SCHEMA, errs_ok)
            self.assertEqual(errs_ok, [], f"Valid self-study question audio_track_id failed: {errs_ok}")

    def test_whitespace_audio_track_id_exam_audio_on_module_and_bom_blocklist(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            b2 = make_synthetic_level("b2", tmp_path / "content_b2", modular=True)

            # 1. Leading/trailing whitespace in question-level audio_track_id must be rejected (no silent .strip())
            ws_q = copy.deepcopy(b2)
            ws_q["grammar_units"][0]["exercises"][0]["audio_track_id"] = " b2_erk_01 "
            errs_ws_q: list[str] = []
            validate_content.validate_level("b2", ws_q, META_BY_LEVEL["b2"], LEVEL_SCHEMA, errs_ws_q)
            self.assertTrue(
                any("invalid audio_track_id ' b2_erk_01 '" in e for e in errs_ws_q),
                f"Expected invalid audio_track_id error for whitespace-padded ID, got: {errs_ws_q}",
            )

            # Also verify whitespace rejection on module/erk/subtest/final_test track refs
            ws_mod = copy.deepcopy(b2)
            ws_mod["modules"][0]["assessment"]["audio_track_id"] = " b2_erk_01"
            ws_mod["erk_units"][0]["listening"]["audio_track_id"] = "b2_erk_01 "
            ws_mod["erk_subtests"][0]["listening"]["audio_track_ids"] = [" b2_subtest_1 "]
            ws_mod["final_test"]["listening"]["audio_track_ids"] = [" b2_final_l1"]
            errs_ws_refs: list[str] = []
            validate_content.validate_level("b2", ws_mod, META_BY_LEVEL["b2"], LEVEL_SCHEMA, errs_ws_refs)
            joined_ws = "\n".join(errs_ws_refs)
            self.assertIn("invalid audio_track_id ' b2_erk_01'", joined_ws)
            self.assertIn("invalid audio_track_id 'b2_erk_01 '", joined_ws)
            self.assertIn("invalid audio_track_id ' b2_subtest_1 '", joined_ws)
            self.assertIn("invalid audio_track_id ' b2_final_l1'", joined_ws)

            # 2. Hardening #1: modules[].assessment.audio_track_id must reject final_exam & subtest_erk tracks
            for exam_tid in ("b2_final_l1", "b2_subtest_1"):
                bad_mod = copy.deepcopy(b2)
                bad_mod["modules"][0]["assessment"]["audio_track_id"] = exam_tid
                errs_exam: list[str] = []
                validate_content.validate_level("b2", bad_mod, META_BY_LEVEL["b2"], LEVEL_SCHEMA, errs_exam)
                self.assertTrue(
                    any(
                        "cannot reference confidential exam track" in e and exam_tid in e
                        for e in errs_exam
                    ),
                    f"Module assessment failed to reject exam track '{exam_tid}': {errs_exam}",
                )

            # 3. Hardening #2: BOM-prefixed JSON file still undergoes decoded string extraction for blocklist scan
            bom_dir = tmp_path / "bom_content"
            bom_dir.mkdir(parents=True, exist_ok=True)
            bom_json = '\ufeff{"note": "\\u0046locabulary worksheet"}'
            extracted = validate_content._extract_json_strings(bom_json)
            self.assertIn("Flocabulary worksheet", extracted)
            (bom_dir / "bom_test.json").write_text(bom_json, encoding="utf-8")
            bom_errs: list[str] = []
            validate_content.scan_content_blocklist(bom_dir, bom_errs)
            self.assertTrue(
                any("Flocabulary" in e for e in bom_errs),
                f"Expected blocklist hit on BOM-prefixed JSON with unicode escape, got: {bom_errs}",
            )

    def test_validate_level_null_subfields_and_non_object_elements_no_crash(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            b2 = make_synthetic_level("b2", tmp_path / "content_b2", modular=True)
            c1 = make_synthetic_level("c1", tmp_path / "content_c1", modular=True)

            b2_mutations = [
                ("modules.lessons=None", lambda d: d["modules"][0].__setitem__("lessons", None)),
                ("modules.assessment=None", lambda d: d["modules"][0].__setitem__("assessment", None)),
                ("vocab.words=None", lambda d: d["vocabulary_units"][0].__setitem__("words", None)),
                ("subtest.listening.audio_track_ids=None", lambda d: d["erk_subtests"][0]["listening"].__setitem__("audio_track_ids", None)),
                ("subtest.reading.passages=None", lambda d: d["erk_subtests"][0]["reading"].__setitem__("passages", None)),
                ("final.listening.audio_track_ids=None", lambda d: d["final_test"]["listening"].__setitem__("audio_track_ids", None)),
                ("final.reading.passages=None", lambda d: d["final_test"]["reading"].__setitem__("passages", None)),
                ("modules=[None]", lambda d: d.__setitem__("modules", [None])),
                ("vocab_units=[None]", lambda d: d.__setitem__("vocabulary_units", [None])),
                ("grammar_tests=[None]", lambda d: d.__setitem__("grammar_tests", [None])),
                ("book_assignments=[None]", lambda d: d.__setitem__("book_assignments", [None])),
                (
                    "tf_unhashable_options",
                    lambda d: d["grammar_units"][0]["exercises"][1].__setitem__("options", [{}, {}]),
                ),
            ]
            for label, mutator in b2_mutations:
                mut = copy.deepcopy(b2)
                mutator(mut)
                errs: list[str] = []
                validate_content.validate_level("b2", mut, META_BY_LEVEL["b2"], LEVEL_SCHEMA, errs)
                self.assertTrue(errs, f"Mutation '{label}' unexpectedly produced zero errors")

            c1_mutations = [
                ("colloc.lessons=None", lambda d: d["collocation_modules"][0].__setitem__("lessons", None)),
                ("colloc=[None]", lambda d: d.__setitem__("collocation_modules", [None])),
            ]
            for label, mutator in c1_mutations:
                mut = copy.deepcopy(c1)
                mutator(mut)
                errs_c1: list[str] = []
                validate_content.validate_level("c1", mut, META_BY_LEVEL["c1"], LEVEL_SCHEMA, errs_c1)
                self.assertTrue(errs_c1, f"C1 mutation '{label}' unexpectedly produced zero errors")

    def test_unhashable_json_values_never_crash_or_abort_copyright_scan(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cdir = tmp_path / "content"
            b2 = make_synthetic_level("b2", cdir, modular=True)

            # 1. Direct level-level checks for each of the 3 level unhashable crash sites
            for bad_sec in ({"bad": True}, ["script"]):
                mut_sec = copy.deepcopy(b2)
                for r in mut_sec["rubrics"]:
                    if r["linked_item_id"] == "b2_pechakucha":
                        r["criteria"][0]["section"] = bad_sec
                        break
                errs_sec: list[str] = []
                validate_content.validate_level("b2", mut_sec, META_BY_LEVEL["b2"], LEVEL_SCHEMA, errs_sec)
                self.assertTrue(
                    any("not in expected weighted sections" in e for e in errs_sec),
                    f"Expected weighted-section error for {bad_sec!r}, got: {errs_sec}",
                )

            for bad_spk in (["Narrator"], {"speaker": "Alex"}):
                mut_spk = copy.deepcopy(b2)
                mut_spk["listening_tracks"][0]["dialogue"][0]["speaker"] = bad_spk
                errs_spk: list[str] = []
                validate_content.validate_level("b2", mut_spk, META_BY_LEVEL["b2"], LEVEL_SCHEMA, errs_spk)
                self.assertTrue(
                    any("unknown speaker" in e for e in errs_spk),
                    f"Expected unknown speaker error for {bad_spk!r}, got: {errs_spk}",
                )

            for bad_pid in ({"bad": True}, ["b2_grammar_p1"]):
                mut_pid = copy.deepcopy(b2)
                mut_pid["grammar_tests"][0]["portfolio_item_id"] = bad_pid
                errs_pid: list[str] = []
                validate_content.validate_level("b2", mut_pid, META_BY_LEVEL["b2"], LEVEL_SCHEMA, errs_pid)
                self.assertTrue(
                    any("unknown portfolio_item_id" in e for e in errs_pid),
                    f"Expected unknown portfolio_item_id error for {bad_pid!r}, got: {errs_pid}",
                )

            # 2. End-to-end validate_all() with ALL 4 unhashable sites + copyright blocklist hit
            #    in another file -> must NOT raise TypeError or abort before scan_content_blocklist()
            rub_path = cdir / "b2" / "rubrics.json"
            rub_obj = json.loads(rub_path.read_text(encoding="utf-8"))
            for r in rub_obj["rubrics"]:
                if r["linked_item_id"] == "b2_pechakucha":
                    r["criteria"][0]["section"] = {"bad": True}
                    break
            rub_path.write_text(json.dumps(rub_obj, indent=2), encoding="utf-8")

            lt_path = cdir / "b2" / "listening_tracks.json"
            lt_obj = json.loads(lt_path.read_text(encoding="utf-8"))
            lt_obj["listening_tracks"][0]["dialogue"][0]["speaker"] = ["Narrator"]
            lt_path.write_text(json.dumps(lt_obj, indent=2), encoding="utf-8")

            gram_path = cdir / "b2" / "grammar.json"
            gram_obj = json.loads(gram_path.read_text(encoding="utf-8"))
            gram_obj["grammar_tests"][0]["portfolio_item_id"] = {"bad": True}
            gram_path.write_text(json.dumps(gram_obj, indent=2), encoding="utf-8")

            plc_path = cdir / "niveaumeting" / "niveaumeting_config.json"
            plc_obj = json.loads(plc_path.read_text(encoding="utf-8"))
            plc_obj["tracks"][0]["listening"]["tracks"][0]["audio_filename"] = ["a.mp3"]
            plc_obj["tracks"][0]["listening"]["tracks"][0]["dialogue"][0]["speaker"] = ["Narrator"]
            plc_path.write_text(json.dumps(plc_obj, indent=2), encoding="utf-8")

            # Plant a copyright violation in a separate document to prove scan_content_blocklist() still runs
            doc_path = cdir / "algemeen" / "studiehandleiding.md"
            doc_path.write_text(
                doc_path.read_text(encoding="utf-8") + "\nTainted reference: Flocabulary\n",
                encoding="utf-8",
            )

            all_errs = validate_content.validate_all(content_dir=cdir)
            joined = "\n".join(all_errs)
            self.assertIn("not in expected weighted sections", joined)
            self.assertIn("unknown speaker", joined)
            self.assertIn("unknown portfolio_item_id", joined)
            self.assertIn("invalid audio_filename ['a.mp3']", joined)
            self.assertIn("Copyright/contamination blocklist hit (Flocabulary publisher)", joined)

    def test_malformed_curriculum_meta_returns_structured_errors_no_crash(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cdir = Path(tmp) / "content"
            b2 = make_synthetic_level("b2", cdir, modular=True)

            bad_meta_lvl = copy.deepcopy(META_BY_LEVEL["b2"])
            for item in bad_meta_lvl["portfolio_items"]:
                if item.get("id") == "b2_vocab":
                    item["required_units"] = None
                    del item["total_tests"]
                elif item.get("id") == "b2_grammar_p1":
                    del item["id"]
                elif item.get("id") == "b2_grammar_p2":
                    item["topics"] = None
                    item["assessment_type"] = ["five_micro_tests"]
                elif item.get("id") == "b2_skills":
                    item["required_units"] = None
                    item["assessment_type"] = ["two_module_tests"]
                elif item.get("id") == "b2_formal_writing":
                    item["lessons"] = None

            errs_direct: list[str] = []
            validate_content.validate_level("b2", b2, bad_meta_lvl, LEVEL_SCHEMA, errs_direct)
            joined = "\n".join(errs_direct)
            self.assertIn("curriculum_meta.json 'b2_vocab' has invalid required_units None", joined)
            self.assertIn("curriculum_meta.json 'b2_vocab' has invalid total_tests None", joined)
            self.assertIn("missing valid string 'id'", joined)
            self.assertIn("curriculum_meta.json grammar 'b2_grammar_p2' 'topics' must be a list", joined)
            self.assertIn("curriculum_meta.json grammar 'b2_grammar_p2' has invalid assessment_type", joined)
            self.assertIn("curriculum_meta.json 'b2_skills' has invalid required_units None", joined)
            self.assertIn("curriculum_meta.json 'b2_skills' has invalid assessment_type ['two_module_tests']", joined)
            self.assertIn("curriculum_meta.json portfolio_item 'b2_formal_writing' has invalid lessons None", joined)

            # Also test end-to-end via validate_all() with malformed curriculum_meta.json on disk
            meta_path = cdir / "curriculum_meta.json"
            full_meta = json.loads(meta_path.read_text(encoding="utf-8"))
            for idx, entry in enumerate(full_meta["levels"]):
                if entry.get("id") == "b2":
                    full_meta["levels"][idx] = bad_meta_lvl
                    break
            meta_path.write_text(json.dumps(full_meta, indent=2), encoding="utf-8")

            all_errs = validate_content.validate_all(content_dir=cdir)
            joined_all = "\n".join(all_errs)
            self.assertIn("curriculum_meta.json 'b2_vocab' has invalid required_units None", joined_all)
            self.assertIn("curriculum_meta.json 'b2_skills' has invalid assessment_type ['two_module_tests']", joined_all)

    def test_module_assessment_question_audio_rejects_exam_tracks_accepts_practice(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            b1 = make_synthetic_level("b1", tmp_path / "content_b1", modular=True)
            b2 = make_synthetic_level("b2", tmp_path / "content_b2", modular=True)

            # 1. B2 module assessment question referencing final_exam or subtest_erk -> REJECTED
            for exam_tid in ("b2_final_l1", "b2_subtest_1"):
                mut_b2 = copy.deepcopy(b2)
                mut_b2["modules"][0]["assessment"]["questions"] = _make_single_question(
                    "b2_pk_assess", 0, audio_track_id=exam_tid
                )
                errs_exam: list[str] = []
                validate_content.validate_level("b2", mut_b2, META_BY_LEVEL["b2"], LEVEL_SCHEMA, errs_exam)
                self.assertTrue(
                    any("cannot reference confidential exam track" in e and exam_tid in e for e in errs_exam),
                    f"Module assessment question failed to reject exam track '{exam_tid}': {errs_exam}",
                )

            # 2. B1 module assessment question referencing practice_dictation or practice_erk -> ACCEPTED
            for ok_tid in ("b1_dictation_01", "b1_erk_01"):
                mut_b1 = copy.deepcopy(b1)
                mut_b1["modules"][0]["assessment"]["questions"][0]["audio_track_id"] = ok_tid
                errs_ok: list[str] = []
                validate_content.validate_level("b1", mut_b1, META_BY_LEVEL["b1"], LEVEL_SCHEMA, errs_ok)
                self.assertEqual(
                    errs_ok,
                    [],
                    f"Valid non-exam track '{ok_tid}' on module assessment question failed: {errs_ok}",
                )

            # 3. Teacher-only non-exam module dictation track (student_self_study=False) -> ACCEPTED
            mut_teacher = copy.deepcopy(b1)
            for lt in mut_teacher["listening_tracks"]:
                if lt["id"] == "b1_dictation_01":
                    lt["student_self_study"] = False
                    break
            mut_teacher["modules"][0]["assessment"]["questions"][0]["audio_track_id"] = "b1_dictation_01"
            errs_teacher: list[str] = []
            validate_content.validate_level("b1", mut_teacher, META_BY_LEVEL["b1"], LEVEL_SCHEMA, errs_teacher)
            self.assertEqual(
                errs_teacher,
                [],
                f"Teacher-only non-exam dictation track on module assessment question failed: {errs_teacher}",
            )


# ---------------------------------------------------------------------------
# 3. TestBuildAudio
# ---------------------------------------------------------------------------


class TestBuildAudio(unittest.TestCase):
    """Verify 30-voice SSOT, SHA-256 manifest, retry backoff, concurrency, flock, modes & CLI."""

    def _sample_track(
        self,
        *,
        tid: str = "t_sample",
        track_type: str = "exam_listening",
        play_twice: bool | None = None,
        speech_rate: str | None = None,
        dialogue: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        track: dict[str, Any] = {
            "id": tid,
            "title": f"Sample Track {tid}",
            "audio_filename": f"{tid}.mp3",
            "intro_text": "Listen carefully to the workplace announcement.",
            "speakers": {
                "Narrator": "en-GB-LibbyNeural",
                "Alex": "en-AU-WilliamMultilingualNeural",
                "Sam": "en-GB-RyanNeural",
            },
            "dialogue": dialogue
            if dialogue is not None
            else [
                {"speaker": "Alex", "text": "Good morning, please check the rota."},
                {"speaker": "Sam", "text": "Everything is confirmed for nine o'clock."},
            ],
        }
        if track_type is not None:
            track["track_type"] = track_type
        if play_twice is not None:
            track["play_twice"] = play_twice
        if speech_rate is not None:
            track["speech_rate"] = speech_rate
        return track

    def test_voice_ssot_and_stale_voice_zero_retries(self) -> None:
        self.assertIs(level_loader.VERIFIED_ENGLISH_VOICES, build_audio.VERIFIED_ENGLISH_VOICES)
        self.assertIs(level_loader.VERIFIED_ENGLISH_VOICES, validate_content.VERIFIED_ENGLISH_VOICES)
        self.assertEqual(len(build_audio.VERIFIED_ENGLISH_VOICES), 30)
        self.assertIn("en-AU-WilliamMultilingualNeural", build_audio.VERIFIED_ENGLISH_VOICES)
        self.assertNotIn("en-AU-WilliamNeural", build_audio.VERIFIED_ENGLISH_VOICES)

        call_count = 0

        async def mock_synth(text: str, voice: str, rate: str, tmp_dir: Path, idx: int) -> AudioSegment:
            nonlocal call_count
            call_count += 1
            return Sine(440).to_audio_segment(duration=1500).apply_gain(-20)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            with self.assertRaises(ValueError):
                asyncio.run(
                    build_audio.synth_segment_with_retry(
                        "Hello",
                        "en-AU-WilliamNeural",
                        "-2%",
                        tmp_path,
                        0,
                        synth_fn=mock_synth,
                        retry_delays=(0.0, 0.0, 0.0, 0.0, 0.0),
                    )
                )
            self.assertEqual(call_count, 0)

            bad_track = self._sample_track()
            bad_track["speakers"]["Alex"] = "en-AU-WilliamNeural"
            with self.assertRaises(ValueError):
                asyncio.run(
                    build_audio.render_listening_track(
                        bad_track,
                        tmp_path / "bad.mp3",
                        synth_fn=mock_synth,
                        retry_delays=(0.0, 0.0),
                        pacing_jitter=0.0,
                        lock_path=None,
                    )
                )
            self.assertEqual(call_count, 0)

    def test_manifest_sha256_skip_and_invalidation(self) -> None:
        calls = 0

        async def mock_synth(text: str, voice: str, rate: str, tmp_dir: Path, idx: int) -> AudioSegment:
            nonlocal calls
            calls += 1
            return Sine(440).to_audio_segment(duration=2500).apply_gain(-20)

        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "b1"
            out_mp3 = out_dir / "t_cache.mp3"
            manifest_path = out_dir / build_audio.MANIFEST_FILENAME
            track = self._sample_track(tid="t_cache", track_type="exam_listening")

            # 1. Initial build writes MP3 + .audio_manifest.json with zero ResourceWarnings
            with warnings.catch_warnings(record=True) as caught_warnings:
                warnings.simplefilter("always", ResourceWarning)
                with redirect_stdout(io.StringIO()):
                    rendered_1 = asyncio.run(
                        build_audio.render_listening_track(
                            track,
                            out_mp3,
                            skip_existing=True,
                            synth_fn=mock_synth,
                            retry_delays=(0.0,),
                            pacing_jitter=0.0,
                            lock_path=None,
                        )
                    )
            self.assertEqual(
                [w for w in caught_warnings if issubclass(w.category, ResourceWarning)],
                [],
                "render_listening_track must close its pydub export file handle cleanly",
            )
            self.assertTrue(rendered_1)
            self.assertTrue(out_mp3.is_file())
            self.assertTrue(manifest_path.is_file())
            self.assertGreater(calls, 0)
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(
                manifest["tracks"]["t_cache.mp3"]["sha256"],
                build_audio.compute_track_hash(track),
            )

            # 2. Second run with skip_existing=True skips with 0 synth calls
            calls_before = calls
            with redirect_stdout(io.StringIO()):
                rendered_2 = asyncio.run(
                    build_audio.render_listening_track(
                        track,
                        out_mp3,
                        skip_existing=True,
                        synth_fn=mock_synth,
                        retry_delays=(0.0,),
                        pacing_jitter=0.0,
                        lock_path=None,
                    )
                )
            self.assertFalse(rendered_2)
            self.assertEqual(calls, calls_before)

            # 3. Dialogue change invalidates cache
            track_mod = copy.deepcopy(track)
            track_mod["dialogue"][0]["text"] = "Updated dialogue line triggers rebuild."
            with redirect_stdout(io.StringIO()):
                rendered_3 = asyncio.run(
                    build_audio.render_listening_track(
                        track_mod,
                        out_mp3,
                        skip_existing=True,
                        synth_fn=mock_synth,
                        retry_delays=(0.0,),
                        pacing_jitter=0.0,
                        lock_path=None,
                    )
                )
            self.assertTrue(rendered_3)
            self.assertGreater(calls, calls_before)

            # 4. speech_rate change invalidates cache
            track_rate = copy.deepcopy(track_mod)
            track_rate["speech_rate"] = "-8%"
            calls_before = calls
            with redirect_stdout(io.StringIO()):
                rendered_4 = asyncio.run(
                    build_audio.render_listening_track(
                        track_rate,
                        out_mp3,
                        skip_existing=True,
                        synth_fn=mock_synth,
                        retry_delays=(0.0,),
                        pacing_jitter=0.0,
                        lock_path=None,
                    )
                )
            self.assertTrue(rendered_4)
            self.assertGreater(calls, calls_before)

            # 5. Truncated <10s MP3 invalidates cache even when SHA-256 matches
            make_dummy_mp3(out_mp3, duration_ms=2000)
            calls_before = calls
            with redirect_stdout(io.StringIO()):
                rendered_5 = asyncio.run(
                    build_audio.render_listening_track(
                        track_rate,
                        out_mp3,
                        skip_existing=True,
                        synth_fn=mock_synth,
                        retry_delays=(0.0,),
                        pacing_jitter=0.0,
                        lock_path=None,
                    )
                )
            self.assertTrue(rendered_5)
            self.assertGreater(calls, calls_before)

    def test_retry_backoff_1006_recovery_and_exhaustion(self) -> None:
        self.assertEqual(build_audio.DEFAULT_RETRY_DELAYS, (2.0, 4.0, 8.0, 16.0, 30.0))

        # Recover on attempt 4 after 3x ConnectionClosedBeforeAudio (1006)
        attempts = 0

        async def flaky_synth(text: str, voice: str, rate: str, tmp_dir: Path, idx: int) -> AudioSegment:
            nonlocal attempts
            attempts += 1
            if attempts <= 3:
                raise edge_tts.exceptions.ConnectionClosedBeforeAudio("WS 1006 closed")
            return Sine(440).to_audio_segment(duration=1000).apply_gain(-20)

        with tempfile.TemporaryDirectory() as tmp:
            with redirect_stderr(io.StringIO()):
                seg = asyncio.run(
                    build_audio.synth_segment_with_retry(
                        "Test line",
                        "en-GB-LibbyNeural",
                        "-2%",
                        Path(tmp),
                        0,
                        synth_fn=flaky_synth,
                        retry_delays=(0.0, 0.0, 0.0, 0.0, 0.0),
                    )
                )
            self.assertEqual(attempts, 4)
            self.assertGreater(len(seg), 0)

            # Exhaust all 5 retries (6 total attempts) -> propagates ConnectionClosedBeforeAudio
            fail_attempts = 0

            async def always_fail(text: str, voice: str, rate: str, tmp_dir: Path, idx: int) -> AudioSegment:
                nonlocal fail_attempts
                fail_attempts += 1
                raise edge_tts.exceptions.ConnectionClosedBeforeAudio("WS 1006 permanent")

            with redirect_stderr(io.StringIO()):
                with self.assertRaises(edge_tts.exceptions.ConnectionClosedBeforeAudio):
                    asyncio.run(
                        build_audio.synth_segment_with_retry(
                            "Test line",
                            "en-GB-LibbyNeural",
                            "-2%",
                            Path(tmp),
                            1,
                            synth_fn=always_fail,
                            retry_delays=(0.0, 0.0, 0.0, 0.0, 0.0),
                        )
                    )
            self.assertEqual(fail_attempts, 6)

    def test_semaphore_concurrency_bound_and_flock(self) -> None:
        active = 0
        peak_active = 0

        async def slow_synth(text: str, voice: str, rate: str, tmp_dir: Path, idx: int) -> AudioSegment:
            nonlocal active, peak_active
            active += 1
            peak_active = max(peak_active, active)
            await asyncio.sleep(0.02)
            active -= 1
            return Sine(440).to_audio_segment(duration=1200).apply_gain(-20)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            lock_file = tmp_path / "test_tts.lock"
            track = self._sample_track(
                tid="t_conc",
                track_type="practice_listening",
                dialogue=[
                    {"speaker": "Alex", "text": f"Turn {i}"} for i in range(6)
                ],
            )
            with redirect_stdout(io.StringIO()):
                asyncio.run(
                    build_audio.render_listening_track(
                        track,
                        tmp_path / "t_conc.mp3",
                        concurrency=2,
                        synth_fn=slow_synth,
                        retry_delays=(0.0,),
                        pacing_jitter=0.0,
                        lock_path=lock_file,
                    )
                )
            self.assertEqual(active, 0)
            self.assertLessEqual(peak_active, 2)
            self.assertEqual(peak_active, 2)
            # Lock file persists (never unlinked to avoid POSIX inode race)
            self.assertTrue(lock_file.exists())

            # Explicitly test acquire_tts_lock exclusivity and clean release
            async def check_lock() -> None:
                async with build_audio.acquire_tts_lock(lock_file):
                    fd2 = os.open(str(lock_file), os.O_RDWR)
                    try:
                        with self.assertRaises(BlockingIOError):
                            fcntl.flock(fd2, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    finally:
                        os.close(fd2)
                # Released after context exit
                fd3 = os.open(str(lock_file), os.O_RDWR)
                try:
                    fcntl.flock(fd3, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    fcntl.flock(fd3, fcntl.LOCK_UN)
                finally:
                    os.close(fd3)

            asyncio.run(check_lock())

    def test_track_modes_practice_exam_and_dictation(self) -> None:
        recorded: list[tuple[str, str]] = []

        async def rec_synth(text: str, voice: str, rate: str, tmp_dir: Path, idx: int) -> AudioSegment:
            recorded.append((text, rate))
            return Sine(440).to_audio_segment(duration=1000).apply_gain(-20)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)

            # 1. practice_listening: 96k mono, play_twice=False default
            recorded.clear()
            prac_mp3 = tmp_path / "prac.mp3"
            prac_track = self._sample_track(tid="prac", track_type="practice_listening")
            with redirect_stdout(io.StringIO()):
                asyncio.run(
                    build_audio.render_listening_track(
                        prac_track,
                        prac_mp3,
                        synth_fn=rec_synth,
                        retry_delays=(0.0,),
                        pacing_jitter=0.0,
                        lock_path=None,
                    )
                )
            prac_info = _ffprobe_info(prac_mp3)
            self.assertEqual(prac_info["streams"][0]["channels"], 1)
            self.assertAlmostEqual(int(prac_info["format"]["bit_rate"]), 96000, delta=12000)
            # Intro + 2 dialogue + end = 4 segments (no repeat prompt!)
            self.assertEqual(len(recorded), 4)

            # 2. exam_listening: 128k, play_twice=True default, -2%
            recorded.clear()
            exam_mp3 = tmp_path / "exam.mp3"
            exam_track = self._sample_track(tid="exam", track_type="exam_listening")
            with redirect_stdout(io.StringIO()):
                asyncio.run(
                    build_audio.render_listening_track(
                        exam_track,
                        exam_mp3,
                        synth_fn=rec_synth,
                        retry_delays=(0.0,),
                        pacing_jitter=0.0,
                        lock_path=None,
                    )
                )
            exam_info = _ffprobe_info(exam_mp3)
            self.assertAlmostEqual(int(exam_info["format"]["bit_rate"]), 128000, delta=12000)
            self.assertTrue(all(rate == "-2%" for _, rate in recorded))
            # Intro + 2 dialogue + repeat_prompt + end = 5 segments
            self.assertEqual(len(recorded), 5)
            self.assertGreater(float(exam_info["format"]["duration"]), float(prac_info["format"]["duration"]))

            # 3. dictation: 128k mono, -10%, pause_after_ms vs repeat_pause_after_ms
            recorded.clear()
            dict_short = tmp_path / "dict_short.mp3"
            dict_long = tmp_path / "dict_long.mp3"
            t_short = self._sample_track(
                tid="dict_short",
                track_type="dictation",
                dialogue=[
                    {"speaker": "Alex", "text": "Schedule.", "pause_after_ms": 2000, "repeat_pause_after_ms": 1000},
                    {"speaker": "Sam", "text": "Confirmed.", "pause_after_ms": 2000, "repeat_pause_after_ms": 1000},
                ],
            )
            t_long = self._sample_track(
                tid="dict_long",
                track_type="dictation",
                dialogue=[
                    {"speaker": "Alex", "text": "Schedule.", "pause_after_ms": 5000, "repeat_pause_after_ms": 3000},
                    {"speaker": "Sam", "text": "Confirmed.", "pause_after_ms": 5000, "repeat_pause_after_ms": 3000},
                ],
            )
            with redirect_stdout(io.StringIO()):
                asyncio.run(
                    build_audio.render_listening_track(
                        t_short, dict_short, synth_fn=rec_synth, retry_delays=(0.0,), pacing_jitter=0.0, lock_path=None
                    )
                )
                asyncio.run(
                    build_audio.render_listening_track(
                        t_long, dict_long, synth_fn=rec_synth, retry_delays=(0.0,), pacing_jitter=0.0, lock_path=None
                    )
                )
            d_short_info = _ffprobe_info(dict_short)
            d_long_info = _ffprobe_info(dict_long)
            self.assertEqual(d_short_info["streams"][0]["channels"], 1)
            self.assertAlmostEqual(int(d_short_info["format"]["bit_rate"]), 128000, delta=12000)
            self.assertTrue(all(rate == "-10%" for _, rate in recorded))
            # Difference should be (5000-2000)*2 + (3000-1000)*2 = 10.0 seconds!
            diff_sec = float(d_long_info["format"]["duration"]) - float(d_short_info["format"]["duration"])
            self.assertAlmostEqual(diff_sec, 10.0, delta=0.8)

    def test_cli_parsing_discovery_and_error_exits(self) -> None:
        parser = build_audio.build_arg_parser()
        ns = parser.parse_args(["--level", "b1", "--track", "b1_erk_01", "--skip-existing", "--concurrency", "3"])
        self.assertEqual(ns.level, "b1")
        self.assertEqual(ns.track, "b1_erk_01")
        self.assertTrue(ns.skip_existing)
        self.assertEqual(ns.concurrency, 3)

        # --concurrency 0 exits with status 2
        with redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as cm:
                build_audio.main(["--concurrency", "0"])
        self.assertEqual(cm.exception.code, 2)

        # Non-existent --track returns 1
        with redirect_stderr(io.StringIO()):
            rc = build_audio.main(["--level", "niveaumeting", "--track", "nonexistent_track_xyz"])
        self.assertEqual(rc, 1)

        # Discovery via level_loader on synthetic modular content
        with tempfile.TemporaryDirectory() as tmp:
            cdir = Path(tmp) / "content"
            aout = Path(tmp) / "audio"
            make_synthetic_level("b1", cdir, modular=True)
            all_b1 = build_audio.discover_audio_jobs(level="b1", content_dir=cdir, audio_out=aout)
            self.assertEqual(len(all_b1), 13)
            one = build_audio.discover_audio_jobs(
                level="b1", track_id="b1_dictation_01", content_dir=cdir, audio_out=aout
            )
            self.assertEqual(len(one), 1)
            self.assertEqual(one[0][2].name, "b1_dictation_01.mp3")


# ---------------------------------------------------------------------------
# 4. TestBuildDocs
# ---------------------------------------------------------------------------


class TestBuildDocs(unittest.TestCase):
    """Verify all 7 DOCX/HTML fixes, NL/EN rendering, 5-bundle level builds & anti-leakage."""

    def test_all_seven_docx_and_html_fixes(self) -> None:
        sample_md = """# Main Title

#### Heading Four *with italic*

> Callout line one  
> Callout line two with **bold**
>
> Second callout paragraph

- Top bullet
  - Level two bullet
    - Level three bullet

1. First numbered item
  1. Nested numbered item

```python
def greet(name: str) -> str:
    return f"Hello {name}"
```

| Column A | Column B |
|---|---|
| Row 1 line 1<br/>Row 1 line 2 | Value 1 |
| Row 2 | Value 2 |

<div class="page-break"></div>

## Page Two Content

<!-- PAGEBREAK -->

## Page Three Content
"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            pdf_path = tmp_path / "fixes.pdf"
            docx_path = tmp_path / "fixes.docx"

            body_html = build_docs.md_to_html(sample_md)
            build_docs.render_pdf(body_html, pdf_path, "Fixes Test", "Subtitle", "Badge", "B1", lang="en")
            build_docs.render_docx_from_markdown(
                sample_md, docx_path, "Fixes Test", "Subtitle", "Badge", "B1", lang="en"
            )

            # PDF checks: valid PDF with >=3 pages (2 real page breaks) and zero raw markers
            self.assertGreaterEqual(_extract_pdf_pages(pdf_path), 3)
            pdf_text = _extract_pdf_text(pdf_path)
            self.assertNotIn("#### ", pdf_text)
            self.assertNotIn('<div class="page-break">', pdf_text)
            self.assertNotIn("<!-- PAGEBREAK -->", pdf_text)
            self.assertNotIn("```", pdf_text)
            self.assertIn("Heading Four with italic", pdf_text)

            # DOCX XML inspections
            doc = Document(str(docx_path))
            docx_text = _extract_docx_all_text(docx_path)
            self.assertNotIn("#### ", docx_text)
            self.assertNotIn("page-break", docx_text)
            self.assertNotIn("PAGEBREAK", docx_text)
            self.assertNotIn("```", docx_text)

            # Fix (a): Heading 4 style
            h4_paras = [p for p in doc.paragraphs if p.style.name == "Heading 4"]
            self.assertEqual(len(h4_paras), 1)
            self.assertEqual(h4_paras[0].text, "Heading Four with italic")

            # Fix (b): 2 real <w:br w:type="page"/> page breaks
            page_breaks = [
                br
                for br in doc.element.body.iter(qn("w:br"))
                if br.get(qn("w:type")) == "page"
            ]
            self.assertEqual(len(page_breaks), 2)

            # Fix (c): Nested list styles
            styles_used = {p.style.name for p in doc.paragraphs}
            self.assertIn("List Bullet", styles_used)
            self.assertIn("List Bullet 2", styles_used)
            self.assertIn("List Bullet 3", styles_used)
            self.assertIn("List Number", styles_used)
            self.assertIn("List Number 2", styles_used)

            # Fix (d): Callout & Code paragraphs styled with <w:pBdr> and <w:shd>
            callout_found = False
            code_found = False
            for p in doc.paragraphs:
                pPr = p._p.find(qn("w:pPr"))
                if pPr is None:
                    continue
                has_bdr = pPr.find(qn("w:pBdr")) is not None
                has_shd = pPr.find(qn("w:shd")) is not None
                if has_bdr and has_shd:
                    if "Callout line one" in p.text:
                        callout_found = True
                    if "def greet" in p.text:
                        code_found = True
            self.assertTrue(callout_found, "Styled callout paragraph with pBdr+shd missing")
            self.assertTrue(code_found, "Styled code block paragraph with pBdr+shd missing")

            # Fix (e): Content table (doc.tables[1], after cover banner doc.tables[0]) has tblHeader & cantSplit
            self.assertGreaterEqual(len(doc.tables), 2)
            content_tbl = doc.tables[1]
            trPr0 = content_tbl.rows[0]._tr.find(qn("w:trPr"))
            self.assertIsNotNone(trPr0)
            self.assertIsNotNone(trPr0.find(qn("w:tblHeader")))
            for row in content_tbl.rows:
                r_trPr = row._tr.find(qn("w:trPr"))
                self.assertIsNotNone(r_trPr)
                self.assertIsNotNone(r_trPr.find(qn("w:cantSplit")))

            # Fix (f): Footer PAGE & NUMPAGES complex fields
            footer_el = doc.sections[0].footer._element
            instr_texts = "".join(el.text or "" for el in footer_el.iter(qn("w:instrText")))
            fld_types = {el.get(qn("w:fldCharType")) for el in footer_el.iter(qn("w:fldChar"))}
            self.assertIn("PAGE", instr_texts)
            self.assertIn("NUMPAGES", instr_texts)
            self.assertTrue({"begin", "separate", "end"}.issubset(fld_types))

    def test_lang_nl_vs_lang_en_pdf_and_docx(self) -> None:
        html_nl = build_docs.build_pdf_html("<p>Hallo</p>", "Titel", "Sub", "Badge", "A2", lang="nl")
        html_en = build_docs.build_pdf_html("<p>Hello</p>", "Title", "Sub", "Badge", "B2", lang="en")
        self.assertIn('<html lang="nl">', html_nl)
        self.assertIn("Pagina ", html_nl)
        self.assertIn('<html lang="en">', html_en)
        self.assertIn("Page ", html_en)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            build_docs.render_pdf("<p>Hallo</p>", tmp_path / "nl.pdf", "Titel", "Sub", "Badge", "A2", lang="nl")
            build_docs.render_pdf("<p>Hello</p>", tmp_path / "en.pdf", "Title", "Sub", "Badge", "B2", lang="en")
            self.assertEqual(_extract_pdf_pages(tmp_path / "nl.pdf"), 1)
            self.assertEqual(_extract_pdf_pages(tmp_path / "en.pdf"), 1)
            self.assertIn("Pagina", _extract_pdf_text(tmp_path / "nl.pdf"))
            self.assertIn("Page", _extract_pdf_text(tmp_path / "en.pdf"))

            build_docs.render_docx_from_markdown("# Titel\n\nHallo", tmp_path / "nl.docx", "Titel", "Sub", "Badge", "A2", lang="nl")
            build_docs.render_docx_from_markdown("# Title\n\nHello", tmp_path / "en.docx", "Title", "Sub", "Badge", "B2", lang="en")
            nl_ftr = " ".join(p.text for p in Document(str(tmp_path / "nl.docx")).sections[0].footer.paragraphs)
            en_ftr = " ".join(p.text for p in Document(str(tmp_path / "en.docx")).sections[0].footer.paragraphs)
            self.assertIn("Pagina", nl_ftr)
            self.assertIn("Page", en_ftr)

    def test_build_level_docs_five_bundles_anti_leak_and_special_levels(self) -> None:
        # 1. Verify all 5 real PDF + 5 real DOCX bundles emitted by build_level_docs("b1")
        shared_b1 = _get_shared_b1_bundle()
        b1_files: list[Path] = shared_b1["doc_files"]
        self.assertEqual(len(b1_files), 10)
        for fpath in b1_files:
            self.assertTrue(fpath.is_file(), f"Missing output {fpath}")
            if fpath.suffix == ".pdf":
                self.assertGreaterEqual(_extract_pdf_pages(fpath), 1)
            else:
                self.assertGreater(len(Document(str(fpath)).paragraphs), 0)

        # End-to-end verify_outputs.verify_doc_leaks on all 10 B1 files -> 0 errors!
        b1_leak_errs = verify_outputs.verify_doc_leaks(
            content_dir=shared_b1["content_dir"],
            dist_dir=shared_b1["dist_dir"],
        )
        self.assertEqual(b1_leak_errs, [], f"verify_doc_leaks failed on B1: {b1_leak_errs}")

        b1_dir = shared_b1["dist_dir"] / "docs" / "b1"
        b1_student_sentinels = [
            "VERTROUWELIJK",
            "Antwoordsleutel",
            "Answer Key",
            "SENTINEL_B1_EXAM_KEY_ALPHA",
            "SENTINEL_B1_TRANSCRIPT_BETA",
            "SENTINEL_B1_PART2_SPEAKING_OMEGA",
            "SENTINEL_B1_ASSESSOR_SIGMA",
            "SENTINEL_B1_BOOK_SECRET_ZETA",
        ]
        for stem in ("B1_02_Studentenbundel", "B1_05_Afsluitende_Toets_Student"):
            pdf_txt = _extract_pdf_text(b1_dir / f"{stem}.pdf")
            docx_txt = _extract_docx_all_text(b1_dir / f"{stem}.docx")
            for s in b1_student_sentinels:
                self.assertNotIn(s.lower(), pdf_txt.lower(), f"Leak '{s}' in {stem}.pdf")
                self.assertNotIn(s.lower(), docx_txt.lower(), f"Leak '{s}' in {stem}.docx")

        # 04_Docenten_en_Toetsmap MUST contain confidential keys, transcripts & assessor notes
        docent_pdf = _extract_pdf_text(b1_dir / "B1_04_Docenten_en_Toetsmap.pdf")
        self.assertIn("VERTROUWELIJK", docent_pdf)
        self.assertIn("SENTINEL_B1_EXAM_KEY_ALPHA", docent_pdf)
        self.assertIn("SENTINEL_B1_TRANSCRIPT_BETA", docent_pdf)
        self.assertIn("SENTINEL_B1_ASSESSOR_SIGMA", docent_pdf)
        self.assertIn("SENTINEL_B1_BOOK_SECRET_ZETA", docent_pdf)

        # 03_Beoordelingsboekje MUST contain all B1 portfolio items, 100p rubrics & signatures
        b1_assess_txt = _extract_docx_all_text(b1_dir / "B1_03_Beoordelingsboekje.docx")
        for item in META_BY_LEVEL["b1"]["portfolio_items"]:
            self.assertIn(item["title"], b1_assess_txt)
        self.assertIn("100", b1_assess_txt)

        # 2. Verify A2, B2 (5 micro-tests & 20/80 + 50/50 weights), and C1 (5-min oral defence gate)
        #    rendering real PDF+DOCX for B2 & C1 Beoordelingsboekje and B2 Final Exam Student!
        global_rules = CURRICULUM_META["rules"]
        with tempfile.TemporaryDirectory() as tmp:
            cdir = Path(tmp) / "content"
            ddir = Path(tmp) / "dist"
            a2_data = make_synthetic_level("a2", cdir, modular=True)
            b2_data = make_synthetic_level("b2", cdir, modular=True)
            c1_data = make_synthetic_level("c1", cdir, modular=True)

            b2_assess_md = build_docs.level_assessment_booklet_markdown(b2_data, META_BY_LEVEL["b2"], global_rules)
            b2_exam_md = build_docs.level_final_exam_student_markdown(b2_data, META_BY_LEVEL["b2"], global_rules)
            c1_assess_md = build_docs.level_assessment_booklet_markdown(c1_data, META_BY_LEVEL["c1"], global_rules)

            for lvl, cefr, stem, md_text in (
                ("b2", "B2", "B2_03_Beoordelingsboekje", b2_assess_md),
                ("b2", "B2", "B2_05_Afsluitende_Toets_Student", b2_exam_md),
                ("c1", "C1", "C1_03_Beoordelingsboekje", c1_assess_md),
            ):
                out_dir = ddir / "docs" / lvl
                out_dir.mkdir(parents=True, exist_ok=True)
                body = build_docs.md_to_html(re.sub(r"^# .+\n+", "", md_text, count=1))
                build_docs.render_pdf(body, out_dir / f"{stem}.pdf", stem, "Sub", "Badge", cefr, lang="en")
                build_docs.render_docx_from_markdown(
                    md_text, out_dir / f"{stem}.docx", stem, "Sub", "Badge", cefr, lang="en"
                )
                self.assertGreaterEqual(_extract_pdf_pages(out_dir / f"{stem}.pdf"), 1)

            self.assertEqual(verify_outputs.verify_doc_leaks(content_dir=cdir, dist_dir=ddir), [])

            b2_assess = _extract_docx_all_text(ddir / "docs" / "b2" / "B2_03_Beoordelingsboekje.docx")
            for item in META_BY_LEVEL["b2"]["portfolio_items"]:
                self.assertIn(item["title"], b2_assess)
            self.assertIn("20%", b2_assess)
            self.assertIn("80%", b2_assess)
            self.assertIn("50%", b2_assess)
            self.assertIn("1st, 2nd & 3rd Conditionals", b2_assess)
            self.assertIn("Signature", b2_assess)

            b2_exam_pdf = _extract_pdf_text(ddir / "docs" / "b2" / "B2_05_Afsluitende_Toets_Student.pdf")
            self.assertNotIn("SENTINEL_B2_EXAM_KEY_ALPHA", b2_exam_pdf)
            self.assertNotIn("SENTINEL_B2_PART2_SPEAKING_OMEGA", b2_exam_pdf)
            self.assertNotIn("SENTINEL_B2_ASSESSOR_SIGMA", b2_exam_pdf)

            c1_assess_pdf = re.sub(
                r"\s+", " ", _extract_pdf_text(ddir / "docs" / "c1" / "C1_03_Beoordelingsboekje.pdf")
            )
            c1_assess_docx = _extract_docx_all_text(ddir / "docs" / "c1" / "C1_03_Beoordelingsboekje.docx")
            self.assertIn("Mandatory 5-minute Oral Defence", c1_assess_pdf)
            self.assertIn("Mandatory 5-minute Oral Defence", c1_assess_docx)
            self.assertIn("Subtest 3", c1_assess_pdf)
            self.assertIn("TEDxTalk Presentation", c1_assess_pdf)
            self.assertIn("Rubric C1 Final Exam Speaking", c1_assess_pdf)
            for item in META_BY_LEVEL["c1"]["portfolio_items"]:
                self.assertIn(item["title"], c1_assess_docx)

            a2_assess_md = build_docs.level_assessment_booklet_markdown(a2_data, META_BY_LEVEL["a2"], global_rules)
            self.assertIn("2 van 3", a2_assess_md)
            self.assertIn("Counting 0–100 Aloud", a2_assess_md)

            b2_student_md = build_docs.level_student_workbook_markdown(b2_data, META_BY_LEVEL["b2"])
            self.assertNotIn("SENTINEL_B2_EXAM_KEY_ALPHA", b2_student_md)
            self.assertNotIn("SENTINEL_B2_FINAL_READING_GAMMA", b2_student_md)

            c1_student_md = build_docs.level_student_workbook_markdown(c1_data, META_BY_LEVEL["c1"])
            self.assertIn("draw a distinction", c1_student_md)
            self.assertNotIn("SENTINEL_C1_COLLOC_KEY_KAPPA", c1_student_md)
            self.assertNotIn("SENTINEL_C1_EXAM_KEY_ALPHA", c1_student_md)

    def test_b2_c1_english_immersion_and_b1_eu_pd_label(self) -> None:
        global_rules = CURRICULUM_META["rules"]
        dutch_leaks = (
            "Twee gecontroleerde",
            "Drie gecontroleerde",
            "Vijf korte",
            "Lezen B2",
            "Luisteren B2",
            "Schrijven B2",
            "Spreken B2",
            "Lezen C1",
            "Luisteren C1",
            "Schrijven C1",
            "Spreken C1",
            "eigen MP3",
            "Afsluitende toets over alle vijf",
            "Formele schrijftoets",
            "Afsluitende C1-grammaticatoets",
        )
        with tempfile.TemporaryDirectory() as tmp:
            cdir = Path(tmp) / "content"
            b1_data = make_synthetic_level("b1", cdir, modular=True)
            b2_data = make_synthetic_level("b2", cdir, modular=True)
            c1_data = make_synthetic_level("c1", cdir, modular=True)

            # 1. B2 & C1 01_Curriculum_Overzicht and 03_Beoordelingsboekje: 100% English AI policies & Final Exam skills
            for lvl, cefr, data, expected_policies in (
                (
                    "b2",
                    "B2",
                    b2_data,
                    (
                        "Supervised vocabulary test without external resources.",
                        "Closed-book end-of-lesson micro-test.",
                        "Supervised module subtest without phones or AI.",
                    ),
                ),
                (
                    "c1",
                    "C1",
                    c1_data,
                    (
                        "Supervised vocabulary test without external resources.",
                        "Closed-book classroom collocations assessment.",
                        "Supervised module subtest without phones or AI.",
                    ),
                ),
            ):
                curr_md = build_docs.level_curriculum_markdown(data, META_BY_LEVEL[lvl], global_rules)
                assess_md = build_docs.level_assessment_booklet_markdown(data, META_BY_LEVEL[lvl], global_rules)
                for doc_name, md_txt in (("01_Curriculum_Overzicht", curr_md), ("03_Beoordelingsboekje", assess_md)):
                    for leak in dutch_leaks:
                        self.assertNotIn(leak, md_txt, f"Dutch leak '{leak}' in {cefr} {doc_name}")
                    for skill in (f"Reading {cefr}", f"Listening {cefr}", f"Writing {cefr}", f"Speaking {cefr}"):
                        self.assertIn(skill, md_txt, f"Missing English Final Exam skill '{skill}' in {cefr} {doc_name}")
                    self.assertIn("original MP3 audio", md_txt)
                    self.assertNotIn(f"SENTINEL_{cefr}_FINAL_READING_GAMMA", md_txt)
                    self.assertNotIn(f"SENTINEL_{cefr}_FINAL_WRITING_DELTA", md_txt)
                for pol in expected_policies:
                    self.assertIn(pol, curr_md, f"Missing English AI policy '{pol}' in {cefr} 01_Curriculum_Overzicht")

            # 2. B1 02_Studentenbundel: consistent [Public Domain EU] label & note (zero [Publiek domein EU])
            b1_student_md = build_docs.level_student_workbook_markdown(b1_data, META_BY_LEVEL["b1"])
            self.assertGreaterEqual(b1_student_md.count("[Public Domain EU]"), 2)
            self.assertNotIn("[Publiek domein EU]", b1_student_md)

    def test_angle_brackets_verbatim_in_pdf_docx_and_css_breakout_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cdir = Path(tmp) / "content"
            b1_data = make_synthetic_level("b1", cdir, modular=True)

            # Inject literal angle brackets & script tag into prompt, option, and table cells
            b1_data["vocabulary_units"][0]["exercises"][0]["prompt"] = (
                "Choose the correct <verb> and <adjective> pair (<script>alert(1)</script>)."
            )
            b1_data["vocabulary_units"][0]["exercises"][0]["options"][0] = (
                "A. Combine <noun> with <verb> cleanly."
            )
            b1_data["vocabulary_units"][0]["words"][0]["example"] = (
                "Pattern: <noun> + <verb> + <adjective> (<script>alert(1)</script>)."
            )

            student_md = build_docs.level_student_workbook_markdown(b1_data, META_BY_LEVEL["b1"])
            body_html = build_docs.md_to_html(re.sub(r"^# .+\n+", "", student_md, count=1))
            pdf_path = Path(tmp) / "B1_02_Studentenbundel.pdf"
            docx_path = Path(tmp) / "B1_02_Studentenbundel.docx"
            build_docs.render_pdf(body_html, pdf_path, "Angle Test", "Sub", "Badge", "B1", lang="en")
            build_docs.render_docx_from_markdown(
                student_md, docx_path, "Angle Test", "Sub", "Badge", "B1", lang="en"
            )

            pdf_text = _extract_pdf_text(pdf_path)
            docx_text = _extract_docx_all_text(docx_path)
            for token in ("<verb>", "<adjective>", "<noun>", "<script>alert(1)</script>"):
                self.assertIn(token, pdf_text, f"Token '{token}' dropped/mangled in WeasyPrint PDF")
                self.assertIn(token, docx_text, f"Token '{token}' dropped/mangled in python-docx DOCX")
            self.assertNotIn("&lt;verb&gt;", docx_text)
            self.assertNotIn("&lt;script&gt;", docx_text)

            # CSS breakout guard in build_css() / build_pdf_html()
            malicious_title = 'Title </style><script>alert(1)</script>"'
            css = build_docs.build_css("#1E3A8A", "#EFF6FF", malicious_title, "Badge", lang="en")
            self.assertNotIn("</style>", css.lower())
            self.assertNotIn("<script>", css.lower())
            full_html = build_docs.build_pdf_html("<p>Body</p>", malicious_title, "Sub", "Badge", "B1", lang="en")
            self.assertNotIn("<script>alert(1)</script>", full_html.lower())
            self.assertEqual(full_html.lower().count("</style>"), 1)

    def test_docx_inline_formatted_nested_uppercase_br_and_code_in_italic(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            docx_path = Path(tmp) / "inline_nested.docx"
            doc = Document()
            p = doc.add_paragraph()
            build_docs.add_inline_formatted(
                p,
                "**bold containing <BR /> uppercase break** and *italic with `code_in_italic` inside* "
                "and ***bold-italic <BR /> `bi_code`***",
            )
            doc.save(str(docx_path))

            reopened = Document(str(docx_path))
            rp = reopened.paragraphs[0]
            self.assertNotIn("<BR", rp.text)
            self.assertNotIn("/>", rp.text)
            self.assertNotIn("`", rp.text)
            for expected in ("bold containing", "uppercase break", "italic with", "code_in_italic", "inside", "bi_code"):
                self.assertIn(expected, rp.text)

            br_elems = list(rp._p.iter(qn("w:br")))
            self.assertGreaterEqual(len(br_elems), 2, "Expected real <w:br/> elements for uppercase <BR />")

            runs_by_text = {r.text.strip(): r for r in rp.runs if r.text.strip()}
            self.assertTrue(runs_by_text["bold containing"].bold)
            self.assertTrue(runs_by_text["uppercase break"].bold)
            code_run = runs_by_text["code_in_italic"]
            self.assertTrue(code_run.italic)
            self.assertEqual(code_run.font.name, "DejaVu Sans Mono")
            bi_code_run = runs_by_text["bi_code"]
            self.assertTrue(bi_code_run.bold)
            self.assertTrue(bi_code_run.italic)
            self.assertEqual(bi_code_run.font.name, "DejaVu Sans Mono")

    def test_wide_audio_index_table_no_clipping_in_teacher_pdf(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cdir = Path(tmp) / "content"
            b2_data = make_synthetic_level("b2", cdir, modular=True)
            for lt in b2_data["listening_tracks"]:
                if lt["purpose"] == "subtest_erk":
                    lt["audio_filename"] = "b2_erk_subtest_01_track_01.mp3"
                    lt["speakers"]["Alex"] = "en-AU-WilliamMultilingualNeural"
                    break

            teacher_md = build_docs.level_teacher_pack_markdown(
                b2_data, META_BY_LEVEL["b2"], CURRICULUM_META["rules"]
            )
            body_html = build_docs.md_to_html(re.sub(r"^# .+\n+", "", teacher_md, count=1))
            pdf_path = Path(tmp) / "B2_04_Docenten_en_Toetsmap.pdf"
            build_docs.render_pdf(body_html, pdf_path, "Docenten- & Toetsmap", "Sub", "VERTROUWELIJK", "B2", lang="nl")

            # 1. Verify zero right-margin overflow/clipping via pdftotext -bbox (A4 content right edge = 538.6pt)
            bbox_out = subprocess.run(
                ["pdftotext", "-bbox", str(pdf_path), "-"],
                capture_output=True,
                text=True,
                check=True,
            ).stdout
            xmaxes = [float(val) for val in re.findall(r'xMax="([0-9.]+)"', bbox_out)]
            self.assertTrue(xmaxes, "No words extracted from PDF bbox output")
            self.assertLessEqual(
                max(xmaxes),
                540.0,
                f"Wide table overflowed A4 right content margin (max xMax={max(xmaxes):.2f}pt > 540pt)",
            )

            # 2. Verify all 7 columns + long filename + rightmost voice ID remain intact in Audio-index pdftotext -raw
            raw_txt = subprocess.run(
                ["pdftotext", "-raw", str(pdf_path), "-"],
                capture_output=True,
                text=True,
                check=True,
            ).stdout
            start_idx = raw_txt.index("Audio-index (alle MP3-fragmenten)")
            end_idx = raw_txt.index("Basis-, Schrijf- & Spreekmodules")
            audio_section_compact = re.sub(r"\s+", "", raw_txt[start_idx:end_idx])
            for header in ("ID", "Doel", "Zelfstudie", "Bestand", "2×", "Tempo", "Sprekers"):
                self.assertIn(header, audio_section_compact)
            self.assertIn("b2_erk_subtest_01_track_01.mp3", audio_section_compact)
            self.assertIn("en-AU-WilliamMultilingualNeural", audio_section_compact)

    def test_docx_table_body_top_level_br_preserves_inline_spans_and_rubrics(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)

            # 1. Multi-line short_answer model answer + accepted_answers via _render_answer_key_table
            ml_qs = [
                {
                    "id": "q1",
                    "type": "short_answer",
                    "prompt": "Write 2 lines",
                    "points": 2,
                    "answer": "First line of model answer\nSecond line of model answer",
                    "accepted_answers": ["Alt line one\nAlt line two"],
                    "explanation": "Expl line 1\nExpl line 2",
                }
            ]
            key_md = "\n".join(build_docs._render_answer_key_table(ml_qs, start_num=1)[0])
            key_docx = tmp_path / "answer_key.docx"
            build_docs.render_docx_from_markdown(key_md, key_docx, "T", "S", "B", "docent", lang="nl")
            doc_key = Document(str(key_docx))
            ans_cell = doc_key.tables[1].cell(1, 1)
            ans_text = "\n".join(p.text for p in ans_cell.paragraphs)
            self.assertNotIn("**", ans_text)
            self.assertNotIn("*", ans_text)
            self.assertIn("First line of model answer", ans_text)
            self.assertIn("Second line of model answer", ans_text)
            self.assertIn("Alt line one", ans_text)
            self.assertIn("Alt line two", ans_text)
            ans_brs = list(ans_cell._tc.iter(qn("w:br")))
            self.assertGreaterEqual(len(ans_brs), 2)
            runs_key = {r.text.strip(): r for p in ans_cell.paragraphs for r in p.runs if r.text.strip()}
            self.assertTrue(runs_key["First line of model answer"].bold)
            self.assertTrue(runs_key["Second line of model answer"].bold)

            # 2. Custom table testing bold, italic, bold-italic, code, nested bold+code+<br/>, and rubric bands
            custom_md = (
                "| Case | Content |\n"
                "|---|---|\n"
                "| bold_br | **bold cell <BR /> line2** |\n"
                "| italic_br | *italic <br/> line2* |\n"
                "| bi_br | ***bold-italic <br/> line2*** |\n"
                "| code_br | cell with `<br/>` code |\n"
                "| nested | **bold `<br/>` still bold**<br/>next paragraph |\n"
                "| rubric | **0–39:** Low band desc<br/>**40–69:** Mid band desc |\n"
            )
            custom_docx = tmp_path / "custom_br.docx"
            build_docs.render_docx_from_markdown(custom_md, custom_docx, "T", "S", "B", "B2", lang="en")
            tbl = Document(str(custom_docx)).tables[1]

            # Row 1: bold_br
            c_bold = tbl.cell(1, 1)
            self.assertEqual(len(c_bold.paragraphs), 1)
            self.assertNotIn("**", c_bold.text)
            self.assertTrue(all(r.bold for r in c_bold.paragraphs[0].runs if r.text.strip()))
            self.assertEqual(len(list(c_bold._tc.iter(qn("w:br")))), 1)

            # Row 2: italic_br
            c_ital = tbl.cell(2, 1)
            self.assertEqual(len(c_ital.paragraphs), 1)
            self.assertNotIn("*", c_ital.text)
            self.assertTrue(all(r.italic for r in c_ital.paragraphs[0].runs if r.text.strip()))
            self.assertEqual(len(list(c_ital._tc.iter(qn("w:br")))), 1)

            # Row 3: bi_br
            c_bi = tbl.cell(3, 1)
            self.assertEqual(len(c_bi.paragraphs), 1)
            self.assertNotIn("*", c_bi.text)
            self.assertTrue(
                all(r.bold and r.italic for r in c_bi.paragraphs[0].runs if r.text.strip())
            )
            self.assertEqual(len(list(c_bi._tc.iter(qn("w:br")))), 1)

            # Row 4: code_br -> stays single paragraph, literal <br/> in monospace run, zero raw backticks
            c_code = tbl.cell(4, 1)
            self.assertEqual(len(c_code.paragraphs), 1)
            self.assertNotIn("`", c_code.text)
            self.assertIn("<br/>", c_code.text)
            mono_runs = [r for r in c_code.paragraphs[0].runs if r.font.name == "DejaVu Sans Mono"]
            self.assertEqual([r.text for r in mono_runs], ["<br/>"])

            # Row 5: nested -> splits ONLY at top-level <br/> into 2 paragraphs
            c_nested = tbl.cell(5, 1)
            self.assertEqual(len(c_nested.paragraphs), 2)
            self.assertNotIn("**", c_nested.text)
            self.assertNotIn("`", c_nested.text)
            self.assertEqual(c_nested.paragraphs[0].text, "bold <br/> still bold")
            self.assertEqual(c_nested.paragraphs[1].text, "next paragraph")
            nested_mono = [r for r in c_nested.paragraphs[0].runs if r.font.name == "DejaVu Sans Mono"]
            self.assertEqual([r.text for r in nested_mono], ["<br/>"])
            self.assertTrue(nested_mono[0].bold)

            # Row 6: rubric bands STILL split into separate paragraphs with space_after == Pt(2)
            c_rub = tbl.cell(6, 1)
            self.assertEqual(len(c_rub.paragraphs), 2)
            self.assertEqual(c_rub.paragraphs[0].text, "0–39: Low band desc")
            self.assertEqual(c_rub.paragraphs[1].text, "40–69: Mid band desc")
            self.assertEqual(c_rub.paragraphs[0].paragraph_format.space_after, build_docs.Pt(2))
            self.assertEqual(c_rub.paragraphs[1].paragraph_format.space_after, build_docs.Pt(2))

    def test_missed_plain_text_sites_escaped_in_docs_builders(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            b2 = make_synthetic_level("b2", Path(tmp) / "content", modular=True)
            b2["name"] = "Mastery <script>alert(99)</script> & <verb>"
            b2["progression_label"] = "B2 -> <noun> C1 & <script>alert(98)</script>"

            assm_md = build_docs.level_assessment_booklet_markdown(
                b2, META_BY_LEVEL["b2"], CURRICULUM_META["rules"]
            )
            assm_html = build_docs.md_to_html(re.sub(r"^# .+\n+", "", assm_md, count=1))
            self.assertNotIn("<script>", assm_html)
            self.assertNotIn("<verb>", assm_html)
            self.assertNotIn("<noun>", assm_html)
            self.assertIn("&lt;script&gt;alert(99)&lt;/script&gt;", assm_html)
            self.assertIn("&lt;verb&gt;", assm_html)
            self.assertIn("&lt;noun&gt;", assm_html)

            tchr_md = build_docs.level_teacher_pack_markdown(
                b2, META_BY_LEVEL["b2"], CURRICULUM_META["rules"]
            )
            tchr_html = build_docs.md_to_html(re.sub(r"^# .+\n+", "", tchr_md, count=1))
            self.assertNotIn("<script>", tchr_html)
            self.assertNotIn("<verb>", tchr_html)
            self.assertIn("&lt;script&gt;alert(99)&lt;/script&gt;", tchr_html)

            # Placement teacher markdown: outcomes & reading passage IDs
            placement_cfg = json.loads(
                (REPO_CONTENT / "niveaumeting" / "niveaumeting_config.json").read_text(encoding="utf-8")
            )
            track = copy.deepcopy(placement_cfg["tracks"][0])
            track["name"] = "Track <script>alert(20)</script> & <verb>"
            track["outcomes"]["promote"] = "B2 <script>alert(21)</script>"
            track["outcomes"]["keep"] = "B1 <verb>"
            track["outcomes"]["demote"] = "A2 <noun>"
            track["reading"]["passages"][0]["id"] = "t1_<script>alert(22)</script>"

            pt_md = build_docs.placement_teacher_markdown(track, placement_cfg["scoring_rules"])
            pt_html = build_docs.md_to_html(pt_md)
            self.assertNotIn("<script>", pt_html)
            self.assertNotIn("<verb>", pt_html)
            self.assertNotIn("<noun>", pt_html)
            self.assertIn("&lt;script&gt;alert(21)&lt;/script&gt;", pt_html)
            self.assertIn("&lt;verb&gt;", pt_html)
            self.assertIn("T1_&lt;SCRIPT&gt;ALERT(22)&lt;/SCRIPT&gt;", pt_html)


# ---------------------------------------------------------------------------
# 5. TestBuildCanvas
# ---------------------------------------------------------------------------


class TestBuildCanvas(unittest.TestCase):
    """Verify QTI 1.2 types, escaping, presets, wiki HTML, assignments & 7-module IMSCCs."""

    def test_qti_all_four_types_lang_escaping_and_presets(self) -> None:
        questions = [
            {
                "id": "q1",
                "type": "mcq",
                "prompt": "Compare A & B where x < y > 0",
                "options": ["A. First & best", "B) Second <option>", "C. Third"],
                "points": 2,
                "answer": "B",
                "explanation": "B works because x < y & clear.",
            },
            {
                "id": "q2",
                "type": "true_false",
                "prompt": "Check <tag> & verify.",
                "options": ["True", "False"],
                "points": 1,
                "answer": "False",
                "explanation": "Statement is false.",
            },
            {
                "id": "q3",
                "type": "fill_blank",
                "prompt": "Write the British verb for ___.",
                "points": 1,
                "answer": "finalise",
                "accepted_answers": ["finalize", "FINALISE", "complete"],
                "explanation": "Use finalise.",
            },
            {
                "id": "q4",
                "type": "short_answer",
                "prompt": "Explain A & B.",
                "points": 3,
                "answer": "Use <tag> & keep x < y (SECRET_MODEL_ANSWER_42).",
                "explanation": "Accept equivalent answers.",
            },
        ]

        # 1a. Practice preset in Dutch (nl) with show_correct_answers=True
        qti_nl, meta_nl = build_canvas.build_qti_quiz(
            "quiz_prac",
            "Oefenquiz",
            "<p>Intro</p>",
            questions,
            time_limit=None,
            quiz_type="practice_quiz",
            allowed_attempts=-1,
            show_correct_answers=True,
            shuffle_answers=True,
            published=True,
            lang="nl",
        )
        root_nl = ET.fromstring(qti_nl)
        mroot_nl = ET.fromstring(meta_nl)
        self.assertIn('title="Vraag 1"', qti_nl)
        self.assertIn("Modelantwoord", qti_nl)
        self.assertIn("Toelichting", qti_nl)
        self.assertIn("<itemfeedback", qti_nl)
        self.assertIn("SECRET_MODEL_ANSWER_42", qti_nl)
        self.assertIn("short_answer_question", qti_nl)
        # Double-escaped HTML inside <mattext> so XML unescape yields valid escaped HTML
        mattexts = [el.text or "" for el in root_nl.iter() if el.tag.endswith("mattext")]
        self.assertTrue(any("&lt;tag&gt; &amp;" in t for t in mattexts))
        self.assertTrue(any("x &lt; y &gt; 0" in t for t in mattexts))
        # Deduplicated case-insensitive <varequal> for fill_blank: finalise, finalize, complete (3 total)
        fb_item = next(el for el in root_nl.iter() if el.tag.endswith("item") and el.attrib.get("ident") == "q3")
        fb_varequals = [el.text for el in fb_item.iter() if el.tag.endswith("varequal")]
        self.assertEqual(fb_varequals, ["finalise", "finalize", "complete"])
        # Practice metadata preset
        self.assertIn("<fieldentry>unlimited</fieldentry>", qti_nl)
        self.assertIsNone(mroot_nl.find("{http://canvas.instructure.com/xsd/cccv1p0}time_limit"))
        self.assertIn("<quiz_type>practice_quiz</quiz_type>", meta_nl)
        self.assertIn("<allowed_attempts>-1</allowed_attempts>", meta_nl)
        self.assertIn("<show_correct_answers>true</show_correct_answers>", meta_nl)
        self.assertIn("<published>true</published>", meta_nl)

        # 1b. Practice preset in English (en) with show_correct_answers=True
        qti_en_prac, _ = build_canvas.build_qti_quiz(
            "quiz_prac_en",
            "Practice Quiz",
            "<p>Intro</p>",
            questions,
            time_limit=None,
            quiz_type="practice_quiz",
            allowed_attempts=-1,
            show_correct_answers=True,
            shuffle_answers=True,
            published=True,
            lang="en",
        )
        ET.fromstring(qti_en_prac)
        self.assertIn('title="Question 1"', qti_en_prac)
        self.assertIn("Model answer", qti_en_prac)
        self.assertIn("Explanation", qti_en_prac)
        self.assertIn("<itemfeedback", qti_en_prac)
        self.assertIn("SECRET_MODEL_ANSWER_42", qti_en_prac)

        # 2. Portfolio summative preset in English (en) with show_correct_answers=False
        #    MUST strictly omit <itemfeedback>, Model answer, Modelantwoord, and secret model answer string!
        qti_en, meta_en = build_canvas.build_qti_quiz(
            "quiz_port",
            "Portfolio Test",
            "<p>Intro</p>",
            questions,
            time_limit=25,
            quiz_type="assignment",
            allowed_attempts=4,
            show_correct_answers=False,
            shuffle_answers=False,
            published=False,
            lang="en",
        )
        ET.fromstring(qti_en)
        ET.fromstring(meta_en)
        self.assertIn('title="Question 1"', qti_en)
        self.assertNotIn("Model answer", qti_en)
        self.assertNotIn("Modelantwoord", qti_en)
        self.assertNotIn("<itemfeedback", qti_en)
        self.assertNotIn("SECRET_MODEL_ANSWER_42", qti_en)
        self.assertIn("<fieldentry>4</fieldentry>", qti_en)
        self.assertIn("<time_limit>25</time_limit>", meta_en)
        self.assertIn("<allowed_attempts>4</allowed_attempts>", meta_en)
        self.assertIn("<show_correct_answers>false</show_correct_answers>", meta_en)
        self.assertIn("<published>false</published>", meta_en)
        self.assertIn("<workflow_state>unpublished</workflow_state>", meta_en)

        # 3. Exam presets (en & nl) with show_correct_answers=False also omit all <itemfeedback> & model answers
        qti_ex, meta_ex = build_canvas.build_qti_quiz(
            "quiz_exam",
            "Final Exam",
            "<p>Intro</p>",
            questions,
            time_limit=40,
            quiz_type="assignment",
            allowed_attempts=1,
            show_correct_answers=False,
            shuffle_answers=False,
            published=False,
            lang="en",
        )
        self.assertIn("<fieldentry>1</fieldentry>", qti_ex)
        self.assertIn("<allowed_attempts>1</allowed_attempts>", meta_ex)
        self.assertIn("<workflow_state>unpublished</workflow_state>", meta_ex)
        self.assertNotIn("Model answer", qti_ex)
        self.assertNotIn("Modelantwoord", qti_ex)
        self.assertNotIn("<itemfeedback", qti_ex)
        self.assertNotIn("SECRET_MODEL_ANSWER_42", qti_ex)

        qti_nl_hidden, _ = build_canvas.build_qti_quiz(
            "quiz_exam_nl",
            "Eindtoets",
            "<p>Intro</p>",
            questions,
            time_limit=40,
            quiz_type="assignment",
            allowed_attempts=1,
            show_correct_answers=False,
            shuffle_answers=False,
            published=False,
            lang="nl",
        )
        self.assertNotIn("Modelantwoord", qti_nl_hidden)
        self.assertNotIn("Model answer", qti_nl_hidden)
        self.assertNotIn("<itemfeedback", qti_nl_hidden)
        self.assertNotIn("SECRET_MODEL_ANSWER_42", qti_nl_hidden)

    def test_qti_negative_guards(self) -> None:
        base_q = {
            "id": "q1",
            "type": "mcq",
            "prompt": "Prompt",
            "options": ["A. One", "B. Two", "C. Three"],
            "points": 1,
            "answer": "A",
            "explanation": "Explanation",
        }
        with self.assertRaises(ValueError):
            build_canvas.build_qti_quiz("q", "T", "", [])
        with self.assertRaises(ValueError):
            build_canvas.build_qti_quiz("q", "T", "", [base_q], lang="fr")

        # Unmatched MCQ answer
        q_bad_mcq = dict(base_q, answer="Z")
        with self.assertRaises(ValueError):
            build_canvas.build_qti_quiz("q", "T", "", [q_bad_mcq])

        # Duplicate MCQ option keys
        q_dup_opt = dict(base_q, options=["A. One", "A. Again", "C. Three"])
        with self.assertRaises(ValueError):
            build_canvas.build_qti_quiz("q", "T", "", [q_dup_opt])

        # Unmatched TF answer
        q_bad_tf = {"id": "q1", "type": "true_false", "prompt": "P", "options": ["True", "False"], "points": 1, "answer": "Maybe"}
        with self.assertRaises(ValueError):
            build_canvas.build_qti_quiz("q", "T", "", [q_bad_tf])

        # Unknown qtype
        q_unk = {"id": "q1", "type": "matching", "prompt": "P", "points": 1, "answer": "A"}
        with self.assertRaises(ValueError):
            build_canvas.build_qti_quiz("q", "T", "", [q_unk])

        # Empty fill_blank answer
        q_fb = {"id": "q1", "type": "fill_blank", "prompt": "P", "points": 1, "answer": "   ", "accepted_answers": []}
        with self.assertRaises(ValueError):
            build_canvas.build_qti_quiz("q", "T", "", [q_fb])

        # Empty short_answer model answer
        q_sa = {"id": "q1", "type": "short_answer", "prompt": "P", "points": 1, "answer": ""}
        with self.assertRaises(ValueError):
            build_canvas.build_qti_quiz("q", "T", "", [q_sa])

    def test_wiki_html_sanitized_ident_and_workflow_state(self) -> None:
        doc_unpub = build_canvas.make_wiki_html(
            "[DOCENT] Antwoorden & Keys — (B2)",
            "<p>Body</p>",
            ident=None,
            published=False,
        )
        m_id = re.search(r'<meta name="identifier" content="([^"]+)"/>', doc_unpub)
        self.assertIsNotNone(m_id)
        self.assertRegex(m_id.group(1), r"^[a-zA-Z0-9_-]+$")
        self.assertIn('<meta name="workflow_state" content="unpublished"/>', doc_unpub)
        self.assertIn('<meta name="editing_roles" content="teachers"/>', doc_unpub)

        doc_pub = build_canvas.make_wiki_html("Overview", "<p>Hi</p>", ident="res_overview", published=True)
        self.assertIn('<meta name="identifier" content="res_overview"/>', doc_pub)
        self.assertIn('<meta name="workflow_state" content="active"/>', doc_pub)

    def test_assignment_unpublished_rubric_grading_and_unregistered_error(self) -> None:
        builder = build_canvas.CanvasCartridgeBuilder("test_course", "CODE", "Test Course", lang="en")
        r = make_100p_rubric("r1", "Rubric 1", "b1_spelling", [("A", "general", 50), ("B", "general", 50)])
        builder.register_rubric("r1", "Rubric 1", r)

        # Duplicate rubric raises ValueError
        with self.assertRaises(ValueError):
            builder.register_rubric("r1", "Rubric 1", r)

        # Unregistered rubric raises ValueError
        with self.assertRaises(ValueError):
            builder.add_assignment("assign_bad", "Bad", "<p>x</p>", rubric_id="missing_r", published=False)

        item = builder.add_assignment("assign_ok", "Exam Task", "<p>x</p>", rubric_id="r1", published=False)
        self.assertEqual(item["workflow_state"], "unpublished")
        settings_xml = builder.files["assignments/assign_ok/assignment_settings.xml"].decode("utf-8")
        self.assertIn("<workflow_state>unpublished</workflow_state>", settings_xml)
        self.assertIn("<rubric_identifierref>r1</rubric_identifierref>", settings_xml)
        self.assertIn("<rubric_use_for_grading>true</rubric_use_for_grading>", settings_xml)

    def test_build_level_imscc_all_four_levels_and_verify_canvas(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cdir = Path(tmp) / "content"
            adir = Path(tmp) / "audio"
            ddir = Path(tmp) / "dist"
            canvas_out = ddir / "canvas"

            # a2 intentionally WITHOUT MP3s on disk -> tests graceful no-broken-ref fallback
            make_synthetic_level("a2", cdir, modular=True, with_audio_dir=None)
            # b1, b2, c1 WITH real dummy MP3s
            make_synthetic_level("b1", cdir, modular=True, with_audio_dir=adir)
            make_synthetic_level("b2", cdir, modular=True, with_audio_dir=adir)
            make_synthetic_level("c1", cdir, modular=True, with_audio_dir=adir)

            expected_mp3s = {"a2": 0, "b1": 13, "b2": 14, "c1": 19}
            for lvl in ("a2", "b1", "b2", "c1"):
                with redirect_stdout(io.StringIO()):
                    pkg_path = build_canvas.build_level_imscc(
                        lvl, content_dir=cdir, audio_dir=adir, canvas_out=canvas_out
                    )
                self.assertEqual(pkg_path.name, build_canvas.LEVEL_IMSCC_META[lvl][0])
                with zipfile.ZipFile(pkg_path, "r") as zf:
                    names = zf.namelist()
                    mp3s = [n for n in names if n.startswith("web_resources/audio/") and n.endswith(".mp3")]
                    self.assertEqual(len(mp3s), expected_mp3s[lvl])

                    mod_meta = ET.fromstring(zf.read("course_settings/module_meta.xml"))
                    mods = [m for m in mod_meta if m.tag.endswith("module")]
                    self.assertEqual(len(mods), 7)

                    # Module 7 must itself be unpublished
                    m7_ws = next(c.text for c in mods[6] if c.tag.endswith("workflow_state"))
                    self.assertEqual(m7_ws, "unpublished")

                    if lvl == "a2":
                        # Zero broken $IMS-CC-FILEBASE$/audio/ references when MP3s absent
                        for n in names:
                            if n.endswith((".xml", ".html")):
                                txt = html.unescape(zf.read(n).decode("utf-8"))
                                self.assertNotIn("$IMS-CC-FILEBASE$/audio/", txt)
                    elif lvl == "b2":
                        mod_xml_str = zf.read("course_settings/module_meta.xml").decode("utf-8")
                        for micro_i in range(1, 6):
                            self.assertIn(f"quiz_b2_grammar_p2_micro_{micro_i}", mod_xml_str)
                        self.assertIn("quiz_b2_erk_subtest_1", mod_xml_str)
                        self.assertIn("quiz_b2_erk_subtest_2", mod_xml_str)
                    elif lvl == "c1":
                        mod_xml_str = zf.read("course_settings/module_meta.xml").decode("utf-8")
                        self.assertIn("Collocations", mod_xml_str)
                        self.assertIn("quiz_c1_erk_subtest_3", mod_xml_str)
                        # Final speaking student assignment omits part2_questions & assessor_notes
                        speak_html = zf.read("assignments/assign_c1_final_speaking/assignment.html").decode("utf-8")
                        self.assertNotIn("SENTINEL_C1_PART2_SPEAKING_OMEGA", speak_html)
                        self.assertNotIn("SENTINEL_C1_ASSESSOR_SIGMA", speak_html)

            # End-to-end verify_outputs.verify_canvas across ALL 4 cartridges -> 0 errors!
            with redirect_stdout(io.StringIO()):
                canvas_errs = verify_outputs.verify_canvas(dist_dir=ddir)
            self.assertEqual(canvas_errs, [], f"verify_canvas errors: {canvas_errs}")

    def test_b2_c1_canvas_english_immersion_and_pipe_escaping(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cdir = Path(tmp) / "content"
            adir = Path(tmp) / "audio"
            ddir = Path(tmp) / "dist"
            canvas_out = ddir / "canvas"

            for lvl in ("b2", "c1"):
                make_synthetic_level(lvl, cdir, modular=True, with_audio_dir=None)
                # Deliberately populate theory_nl_support_md & explanation_nl_md on B2/C1 to prove gating!
                mods_path = cdir / lvl / "modules.json"
                mods_obj = json.loads(mods_path.read_text(encoding="utf-8"))
                mods_obj["modules"][0]["lessons"][0]["theory_nl_support_md"] = (
                    f"NL_THEORY_SUPPRESS_SENTINEL_{lvl.upper()}"
                )
                mods_path.write_text(json.dumps(mods_obj, indent=2), encoding="utf-8")

                gram_path = cdir / lvl / "grammar.json"
                gram_obj = json.loads(gram_path.read_text(encoding="utf-8"))
                gram_obj["grammar_units"][0]["explanation_nl_md"] = (
                    f"NL_GRAMMAR_SUPPRESS_SENTINEL_{lvl.upper()}"
                )
                gram_path.write_text(json.dumps(gram_obj, indent=2), encoding="utf-8")

                # Inject literal pipe '|' inside vocab & collocation cells to verify safe escaping
                vocab_path = cdir / lvl / "vocabulary.json"
                vocab_obj = json.loads(vocab_path.read_text(encoding="utf-8"))
                vocab_obj["vocabulary_units"][0]["words"][0]["definition_en"] = "Choice A | Choice B"
                vocab_obj["vocabulary_units"][0]["words"][0]["example"] = "Compare X | Y carefully."
                if lvl == "c1":
                    vocab_obj["collocation_modules"][0]["lessons"][0]["collocations"][0]["meaning_en"] = (
                        "Cause | Effect contrast"
                    )
                    vocab_obj["collocation_modules"][0]["lessons"][0]["collocations"][0]["example"] = (
                        "Review input | output data."
                    )
                vocab_path.write_text(json.dumps(vocab_obj, indent=2), encoding="utf-8")

            forbidden_in_student_pages = (
                "Vertaling (NL)",
                "Translation (NL)",
                "Nederlandse ondersteuning",
                "Nederlandse uitleg",
                "NL_THEORY_SUPPRESS_SENTINEL_B2",
                "NL_THEORY_SUPPRESS_SENTINEL_C1",
                "NL_GRAMMAR_SUPPRESS_SENTINEL_B2",
                "NL_GRAMMAR_SUPPRESS_SENTINEL_C1",
                "Twee gecontroleerde",
                "Drie gecontroleerde",
                "Vijf korte",
                "Afsluitende C1-grammaticatoets",
            )

            for lvl in ("b2", "c1"):
                with redirect_stdout(io.StringIO()):
                    pkg_path = build_canvas.build_level_imscc(
                        lvl, content_dir=cdir, audio_dir=adir, canvas_out=canvas_out
                    )
                with zipfile.ZipFile(pkg_path, "r") as zf:
                    active_pages = 0
                    for name in zf.namelist():
                        if not (name.startswith("wiki_content/") and name.endswith(".html")):
                            continue
                        if name == "wiki_content/studiehandleiding.html":
                            continue
                        page_html = zf.read(name).decode("utf-8")
                        if '<meta name="workflow_state" content="active"/>' not in page_html:
                            continue
                        active_pages += 1
                        for forbidden in forbidden_in_student_pages:
                            self.assertNotIn(
                                forbidden,
                                page_html,
                                f"Suppressed Dutch string '{forbidden}' leaked into published {lvl} page {name}",
                            )
                    self.assertGreater(active_pages, 10)

                    # Verify vocab table has 4 columns and escaped pipe stayed intact inside cell
                    vocab_html = zf.read(f"wiki_content/{lvl}_vocab_u01.html").decode("utf-8")
                    ths = re.findall(r"<th>(.*?)</th>", vocab_html)
                    self.assertEqual(ths, ["Word", "PoS", "Definition (EN)", "Example"])
                    first_row = re.search(r"<tbody>\s*<tr>(.*?)</tr>", vocab_html, re.S)
                    self.assertIsNotNone(first_row)
                    tds = re.findall(r"<td>(.*?)</td>", first_row.group(1), re.S)
                    self.assertEqual(len(tds), 4, f"Pipe broke vocab table columns: {tds}")
                    self.assertIn("Choice A | Choice B", tds[2])
                    self.assertIn("Compare X | Y carefully.", tds[3])

                    if lvl == "c1":
                        colloc_html = zf.read("wiki_content/c1_colloc_m1_lesson_1.html").decode("utf-8")
                        cths = re.findall(r"<th>(.*?)</th>", colloc_html)
                        self.assertEqual(cths, ["Collocation", "Category", "Meaning (EN)", "Example"])
                        cfirst_row = re.search(r"<tbody>\s*<tr>(.*?)</tr>", colloc_html, re.S)
                        self.assertIsNotNone(cfirst_row)
                        ctds = re.findall(r"<td>(.*?)</td>", cfirst_row.group(1), re.S)
                        self.assertEqual(len(ctds), 4, f"Pipe broke collocation table columns: {ctds}")
                        self.assertIn("Cause | Effect contrast", ctds[2])
                        self.assertIn("Review input | output data.", ctds[3])

            with redirect_stdout(io.StringIO()):
                canvas_errs = verify_outputs.verify_canvas(dist_dir=ddir)
            self.assertEqual(canvas_errs, [], f"verify_canvas errors: {canvas_errs}")

    def test_lowercase_mcq_prefix_and_ampersand_audio_embed(self) -> None:
        # 1. Lowercase MCQ option prefixes ("a) First", "b) Second", "c) Third") match answer="A"
        lc_q = [
            {
                "id": "q_lc",
                "type": "mcq",
                "prompt": "Select the first option.",
                "options": ["a) First", "b) Second", "c) Third"],
                "points": 1,
                "answer": "A",
                "explanation": "Lowercase prefix normalises cleanly to uppercase.",
            }
        ]
        qti_xml, _ = build_canvas.build_qti_quiz(
            "quiz_lc", "Lowercase MCQ", "<p>Test</p>", lc_q, lang="en"
        )
        root = ET.fromstring(qti_xml)
        varequals = [el.text for el in root.iter() if el.tag.endswith("varequal")]
        self.assertEqual(varequals, ["opt_1"])

        # 2. embed_audio() with '&' in filename ("track&1.mp3") in BOTH WikiPage AND QTI Quiz
        #    passes write_imscc() + verify_canvas(), while genuinely missing assets still fail!
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            mp3_src = make_dummy_mp3(tmp_path / "audio" / "track&1.mp3", duration_ms=11000)
            ddir = tmp_path / "dist"
            pkg_path = ddir / "canvas" / "test_amp.imscc"

            builder = build_canvas.CanvasCartridgeBuilder("course_amp", "AMP", "Ampersand Test", lang="en")
            audio_html = builder.embed_audio(mp3_src, "track_amp_1", "track&1.mp3")
            self.assertIn("track&amp;1.mp3", audio_html)
            page_item = builder.add_html_page(
                "res_amp_page", "amp_page.html", "Audio Page", f"<p>Listen:</p>{audio_html}", published=True
            )
            quiz_item = builder.add_quiz(
                "quiz_amp",
                "Audio Quiz",
                f"<p>Listen to track:</p>{audio_html}",
                lc_q,
                quiz_type="practice_quiz",
                show_correct_answers=True,
                published=True,
            )
            builder.add_module("mod_amp", "1. Audio", [page_item, quiz_item], published=True)
            with redirect_stdout(io.StringIO()):
                builder.write_imscc(pkg_path)

            with zipfile.ZipFile(pkg_path, "r") as zf:
                self.assertIn("web_resources/audio/track&1.mp3", zf.namelist())
                manifest_raw = zf.read("imsmanifest.xml").decode("utf-8")
                self.assertIn("web_resources/audio/track&amp;1.mp3", manifest_raw)
                ET.fromstring(manifest_raw)
                meta_raw = zf.read("quiz_amp/assessment_meta.xml").decode("utf-8")
                self.assertIn("track&amp;amp;1.mp3", meta_raw)

            with redirect_stdout(io.StringIO()):
                canvas_errs = verify_outputs.verify_canvas(dist_dir=ddir)
            self.assertEqual(canvas_errs, [], f"verify_canvas failed on ampersand audio filename: {canvas_errs}")

            # Negative check: a genuinely missing asset referenced inside assessment_meta.xml still fails
            bad_ddir = tmp_path / "bad_dist"
            bad_pkg = bad_ddir / "canvas" / "test_amp_missing.imscc"
            bad_builder = build_canvas.CanvasCartridgeBuilder("course_amp2", "AMP2", "Missing", lang="en")
            bad_quiz = bad_builder.add_quiz(
                "quiz_missing",
                "Missing Audio Quiz",
                '<p><audio><source src="$IMS-CC-FILEBASE$/audio/missing&amp;2.mp3"/></audio></p>',
                lc_q,
                quiz_type="practice_quiz",
                show_correct_answers=True,
                published=True,
            )
            bad_builder.add_module("mod_bad", "1. Missing", [bad_quiz], published=True)
            with redirect_stdout(io.StringIO()):
                bad_builder.write_imscc(bad_pkg)
                bad_errs = verify_outputs.verify_canvas(dist_dir=bad_ddir)
            self.assertTrue(
                any("missing 'web_resources/audio/missing&2.mp3'" in e for e in bad_errs),
                f"Expected missing ampersand asset error, got: {bad_errs}",
            )

    def test_canvas_wiki_html_escaping_and_code_cell_pipes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cdir = tmp_path / "content"
            adir = tmp_path / "audio"
            ddir = tmp_path / "dist"
            canvas_out = ddir / "canvas"

            lvl = make_synthetic_level("c1", cdir, modular=False, with_audio_dir=adir)
            lvl["modules"][0]["lessons"][0]["objectives"][0] = (
                "Apply <verb> and `<preserved_code>` without <script>alert(11)</script>"
            )
            lvl["vocabulary_units"][0]["words"][0]["word"] = "scale | scope"
            lvl["vocabulary_units"][0]["words"][0]["pos"] = "n | v"
            lvl["vocabulary_units"][0]["words"][0]["definition_en"] = (
                "Uses <verb> & <script>alert(12)</script>"
            )
            lvl["collocation_modules"][0]["lessons"][0]["collocations"][0]["phrase"] = "draw | reach"
            lvl["collocation_modules"][0]["lessons"][0]["collocations"][0]["category"] = "verb | noun"
            lvl["grammar_units"][0]["examples"][0] = (
                "Form: <subject> + <verb> + -ed (<script>alert(13)</script>) & `<kept_tag>`"
            )
            lvl["grammar_units"][0]["common_mistakes"][0]["wrong"] = "Bad <noun> & <script>alert(14)</script>"
            lvl["grammar_units"][0]["common_mistakes"][0]["right"] = "He used <past_simple> & <noun>"
            lvl["book_assignments"][0]["universal_questions"][0]["prompt"] = (
                "Discuss <theme> & <script>alert(15)</script>"
            )
            lvl["book_assignments"][0]["universal_questions"][0]["assessor_guidance"] = (
                "Check <criterion> carefully"
            )
            lvl["listening_tracks"][0]["intro_text"] = "Listen for <cue> & <script>alert(16)</script>"
            lvl["listening_tracks"][0]["dialogue"][0]["text"] = "Discuss <topic_tag> openly."
            lvl["erk_units"][0]["reading"]["questions"][0]["explanation"] = (
                "Because <clause> matches <script>alert(17)</script>"
            )
            (cdir / "c1" / "level_data.json").write_text(json.dumps(lvl), encoding="utf-8")

            # Also copy curriculum_meta.json with a pipe in a portfolio item id to test _md_code_cell on pitem['id']
            cm_copy = copy.deepcopy(CURRICULUM_META)
            for lv_entry in cm_copy["levels"]:
                if lv_entry["id"] == "c1":
                    lv_entry["portfolio_items"][0]["id"] = "c1_item | alt"
                    break
            (cdir / "curriculum_meta.json").write_text(json.dumps(cm_copy), encoding="utf-8")

            with redirect_stdout(io.StringIO()):
                pkg = build_canvas.build_level_imscc(
                    "c1", content_dir=cdir, audio_dir=adir, canvas_out=canvas_out
                )

            mod0_id = build_canvas.sanitize_ident(lvl["modules"][0]["id"])
            with zipfile.ZipFile(pkg, "r") as zf:
                # 1. Zero raw <script> or grammar placeholder tags in ANY wiki page
                for name in zf.namelist():
                    if not (name.startswith("wiki_content/") and name.endswith(".html")):
                        continue
                    page_html = zf.read(name).decode("utf-8")
                    for raw_tag in (
                        "<script>",
                        "<verb>",
                        "<noun>",
                        "<subject>",
                        "<past_simple>",
                        "<theme>",
                        "<criterion>",
                        "<cue>",
                        "<topic_tag>",
                        "<clause>",
                    ):
                        self.assertNotIn(
                            raw_tag,
                            page_html,
                            f"Raw unescaped HTML tag '{raw_tag}' leaked into {name}",
                        )

                # 2. Verify grammar, lesson, books, and ERK docent pages preserve escaped placeholders
                #    AND do not double-escape inline backticks
                lesson_html = zf.read(f"wiki_content/{mod0_id}_lesson_1.html").decode("utf-8")
                self.assertIn("&lt;verb&gt;", lesson_html)
                self.assertIn("<code>&lt;preserved_code&gt;</code>", lesson_html)
                self.assertNotIn("&amp;lt;preserved_code&amp;gt;", lesson_html)

                gram_html = zf.read("wiki_content/c1_gram_01.html").decode("utf-8")
                self.assertIn("&lt;subject&gt; + &lt;verb&gt;", gram_html)
                self.assertIn("&lt;past_simple&gt; &amp; &lt;noun&gt;", gram_html)
                self.assertIn("<code>&lt;kept_tag&gt;</code>", gram_html)

                books_docent = zf.read("wiki_content/c1_books_docent.html").decode("utf-8")
                self.assertIn("&lt;theme&gt;", books_docent)
                self.assertIn("&lt;criterion&gt;", books_docent)

                erk_docent = zf.read("wiki_content/c1_erk_docent.html").decode("utf-8")
                self.assertIn("&lt;cue&gt;", erk_docent)
                self.assertIn("&lt;topic_tag&gt;", erk_docent)
                self.assertIn("&lt;clause&gt;", erk_docent)

                # 3. Verify vocab, collocation, and portfolio ID code cells preserve columns with ZERO \|
                curr_html = zf.read("wiki_content/c1_curriculum_overzicht.html").decode("utf-8")
                self.assertNotIn(r"c1_item \| alt", curr_html)
                self.assertIn("<code>c1_item &#124; alt</code>", curr_html)

                vocab_html = zf.read("wiki_content/c1_vocab_u01.html").decode("utf-8")
                v_row1 = re.search(r"<tbody>\s*<tr>(.*?)</tr>", vocab_html, re.S)
                self.assertIsNotNone(v_row1)
                v_tds = re.findall(r"<td>(.*?)</td>", v_row1.group(1), re.S)
                self.assertEqual(len(v_tds), 4, f"Expected 4 vocab columns, got {v_tds}")
                self.assertNotIn(r"\|", v_tds[1])
                self.assertEqual(html.unescape(v_tds[1]), "<code>n | v</code>")
                self.assertIn("&lt;verb&gt;", v_tds[2])

                colloc_html = zf.read("wiki_content/c1_colloc_m1_lesson_1.html").decode("utf-8")
                c_row1 = re.search(r"<tbody>\s*<tr>(.*?)</tr>", colloc_html, re.S)
                self.assertIsNotNone(c_row1)
                c_tds = re.findall(r"<td>(.*?)</td>", c_row1.group(1), re.S)
                self.assertEqual(len(c_tds), 4, f"Expected 4 colloc columns, got {c_tds}")
                self.assertNotIn(r"\|", c_tds[1])
                self.assertEqual(html.unescape(c_tds[1]), "<code>verb | noun</code>")

            with redirect_stdout(io.StringIO()):
                canvas_errs = verify_outputs.verify_canvas(dist_dir=ddir)
            self.assertEqual(canvas_errs, [], f"verify_canvas errors: {canvas_errs}")


# ---------------------------------------------------------------------------
# 6. TestBuildWebappData
# ---------------------------------------------------------------------------


class TestBuildWebappData(unittest.TestCase):
    """Verify student-safe webapp JSON export, stale cleanup, and strict self-audit."""

    def test_webapp_export_five_files_stale_cleanup_and_confidentiality(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cdir = Path(tmp) / "content"
            out_dir = Path(tmp) / "generated"
            make_synthetic_level("b1", cdir, modular=True)
            make_synthetic_level("c1", cdir, modular=True)

            # Pre-seed stale self_study_a2.json to verify cleanup
            out_dir.mkdir(parents=True, exist_ok=True)
            stale_file = out_dir / "self_study_a2.json"
            stale_file.write_text('{"stale": true}\n', encoding="utf-8")

            with redirect_stdout(io.StringIO()):
                summary = build_webapp_data.build_webapp_data(content_dir=cdir, out_dir=out_dir)

            self.assertFalse(stale_file.exists(), "Stale self_study_a2.json must be cleaned up")
            self.assertEqual(summary["levels_available"], ["b1", "c1"])
            expected_files = {
                "curriculum_meta.json",
                "placement_meta.json",
                "rubrics_index.json",
                "self_study_b1.json",
                "self_study_c1.json",
                "self_study_manifest.json",
            }
            self.assertEqual(set(summary["files_written"]), expected_files)
            for fname in expected_files:
                self.assertTrue((out_dir / fname).is_file())

            # 1. curriculum_meta.json has levels_available
            cm = json.loads((out_dir / "curriculum_meta.json").read_text(encoding="utf-8"))
            self.assertEqual(cm["levels_available"], ["b1", "c1"])

            # 2. placement_meta.json strips all passages, tracks, prompts, keys, and assessor notes
            pm_raw = (out_dir / "placement_meta.json").read_text(encoding="utf-8")
            pm = json.loads(pm_raw)
            for track in pm["tracks"]:
                self.assertNotIn("passages", track["reading"])
                self.assertNotIn("tracks", track["listening"])
                self.assertNotIn("prompt_title", track["writing"])
                self.assertNotIn("part2_questions", track["speaking"])
                self.assertNotIn("assessor_notes", track["speaking"])

            # 3. rubrics_index.json contains 4 placement + 6 B1 + 7 C1 rubrics
            ri = json.loads((out_dir / "rubrics_index.json").read_text(encoding="utf-8"))
            self.assertEqual(ri["levels_included"], ["b1", "c1"])
            self.assertEqual(len(ri["by_id"]), 4 + 6 + 7)
            self.assertIn("b1_final_writing", ri["by_linked_item_id"])
            self.assertIn("c1_book1", ri["by_linked_item_id"])

            # 4. Strict confidentiality stripping on self_study_b1.json & self_study_c1.json
            for lvl, expected_audio_count in (("b1", 11), ("c1", 14)):
                lvl_up = lvl.upper()
                ss_raw = (out_dir / f"self_study_{lvl}.json").read_text(encoding="utf-8")
                ss = json.loads(ss_raw)
                for forbidden_key in (
                    "vocabulary_tests",
                    "grammar_tests",
                    "erk_subtests",
                    "final_test",
                    "book_assignments",
                    "modules",
                ):
                    self.assertNotIn(forbidden_key, ss)
                for cmod in ss["collocation_modules"]:
                    self.assertNotIn("test", cmod)
                self.assertEqual(len(ss["listening_tracks"]), expected_audio_count)
                for lt in ss["listening_tracks"]:
                    self.assertTrue(lt["student_self_study"])
                    self.assertNotIn(lt["purpose"], ("subtest_erk", "final_exam"))
                    self.assertTrue(lt["audio_url"].startswith(f"/audio/{lvl}/"))
                # Zero confidential sentinels or exam filenames anywhere in serialized JSON
                for sentinel in (
                    f"SENTINEL_{lvl_up}_EXAM_KEY_ALPHA",
                    f"SENTINEL_{lvl_up}_FINAL_READING_GAMMA",
                    f"SENTINEL_{lvl_up}_FINAL_WRITING_DELTA",
                    f"SENTINEL_{lvl_up}_PART2_SPEAKING_OMEGA",
                    f"SENTINEL_{lvl_up}_ASSESSOR_SIGMA",
                    f"SENTINEL_{lvl_up}_BOOK_SECRET_ZETA",
                    f"SENTINEL_{lvl_up}_COLLOC_KEY_KAPPA",
                    f"{lvl}_final_l1.mp3",
                    f"{lvl}_subtest_1.mp3",
                ):
                    self.assertNotIn(sentinel, ss_raw)

            # 5. self_study_manifest.json lists ONLY allowed self-study MP3s
            manifest = json.loads((out_dir / "self_study_manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(len(manifest["allowed_audio"]["b1"]), 11)
            self.assertEqual(len(manifest["allowed_audio"]["c1"]), 14)
            self.assertNotIn("b1_final_l1.mp3", manifest["allowed_audio"]["b1"])
            self.assertNotIn("c1_subtest_1.mp3", manifest["allowed_audio"]["c1"])

    def test_webapp_negative_self_audit_guards(self) -> None:
        # 1. Placement self-audit rejects leaked passages/assessor_notes
        with self.assertRaises(ValueError):
            build_webapp_data._audit_placement_meta({"tracks": [{"reading": {"passages": []}}]})
        with self.assertRaises(ValueError):
            build_webapp_data._audit_placement_meta({"tracks": [{"speaking": {"assessor_notes": "x"}}]})

        # 2. Self-study self-audit rejects confidential keys, collocation tests, confidential tracks, broken ERK ref
        with self.assertRaises(ValueError):
            build_webapp_data._audit_self_study_payload("b1", {"final_test": {}})
        with self.assertRaises(ValueError):
            build_webapp_data._audit_self_study_payload(
                "c1", {"collocation_modules": [{"id": "m1", "test": {}}]}
            )
        with self.assertRaises(ValueError):
            build_webapp_data._audit_self_study_payload(
                "b1", {"listening_tracks": [{"id": "t1", "student_self_study": False, "purpose": "final_exam"}]}
            )
        with self.assertRaises(ValueError):
            build_webapp_data._audit_self_study_payload(
                "b1",
                {
                    "listening_tracks": [{"id": "t_ok", "student_self_study": True, "purpose": "practice_erk"}],
                    "erk_units": [{"id": "u1", "listening": {"audio_track_id": "b1_final_l1"}}],
                },
            )

    def test_question_level_confidential_audio_track_id_rejected_before_write(self) -> None:
        # 1. Direct _audit_self_study_payload() rejects confidential question-level audio_track_id
        with self.assertRaises(ValueError) as ctx_direct:
            build_webapp_data._audit_self_study_payload(
                "b1",
                {
                    "listening_tracks": [
                        {"id": "b1_erk_01", "student_self_study": True, "purpose": "practice_erk"}
                    ],
                    "grammar_units": [
                        {
                            "id": "b1_gram_01",
                            "exercises": [{"id": "q1", "audio_track_id": "b1_final_l1"}],
                        }
                    ],
                    "erk_units": [],
                },
            )
        self.assertIn("b1_final_l1", str(ctx_direct.exception))

        # 2. End-to-end build_webapp_data() raises ValueError BEFORE writing any file to disk
        with tempfile.TemporaryDirectory() as tmp:
            cdir = Path(tmp) / "content"
            out_dir = Path(tmp) / "generated"
            make_synthetic_level("b1", cdir, modular=True)

            gram_path = cdir / "b1" / "grammar.json"
            gram_obj = json.loads(gram_path.read_text(encoding="utf-8"))
            gram_obj["grammar_units"][0]["exercises"][0]["audio_track_id"] = "b1_final_l1"
            gram_path.write_text(json.dumps(gram_obj, indent=2), encoding="utf-8")

            with self.assertRaises(ValueError) as ctx_e2e:
                build_webapp_data.build_webapp_data(content_dir=cdir, out_dir=out_dir)
            self.assertIn("b1_final_l1", str(ctx_e2e.exception))
            self.assertFalse(
                out_dir.exists() and any(out_dir.iterdir()),
                f"build_webapp_data wrote files despite failing self-audit: {list(out_dir.iterdir()) if out_dir.exists() else []}",
            )

            # 3. Positive sanity: replacing with allowed self-study track succeeds cleanly
            gram_obj["grammar_units"][0]["exercises"][0]["audio_track_id"] = "b1_erk_01"
            gram_path.write_text(json.dumps(gram_obj, indent=2), encoding="utf-8")
            with redirect_stdout(io.StringIO()):
                summary = build_webapp_data.build_webapp_data(content_dir=cdir, out_dir=out_dir)
            self.assertIn("self_study_b1.json", summary["files_written"])


# ---------------------------------------------------------------------------
# 7. TestVerifyOutputs
# ---------------------------------------------------------------------------


class TestVerifyOutputs(unittest.TestCase):
    """Verify end-to-end synthetic verify_all plus negative leak, IMSCC, completeness & MP3 checks."""

    def _copy_m1_baseline_dist(self, dist_dir: Path) -> None:
        """Copy read-only M1 artifacts into a temporary dist_dir for isolated completeness tests."""
        shutil.copytree(REPO_DIST / "docs" / "algemeen", dist_dir / "docs" / "algemeen")
        shutil.copytree(REPO_DIST / "docs" / "niveaumeting", dist_dir / "docs" / "niveaumeting")
        shutil.copytree(REPO_DIST / "audio" / "niveaumeting", dist_dir / "audio" / "niveaumeting")
        (dist_dir / "canvas").mkdir(parents=True, exist_ok=True)
        shutil.copy2(
            REPO_DIST / "canvas" / "00_Niveaumeting_Engels_MBO.imscc",
            dist_dir / "canvas" / "00_Niveaumeting_Engels_MBO.imscc",
        )

    def test_verify_all_end_to_end_synthetic_complete_level(self) -> None:
        shared_b1 = _get_shared_b1_bundle()
        with tempfile.TemporaryDirectory() as tmp:
            cdir = Path(tmp) / "content"
            ddir = Path(tmp) / "dist"
            shutil.copytree(shared_b1["content_dir"], cdir)
            self._copy_m1_baseline_dist(ddir)
            shutil.copytree(shared_b1["dist_dir"] / "docs" / "b1", ddir / "docs" / "b1")
            shutil.copytree(shared_b1["dist_dir"] / "audio" / "b1", ddir / "audio" / "b1")
            shutil.copy2(
                shared_b1["imscc_path"],
                ddir / "canvas" / shared_b1["imscc_path"].name,
            )

            with redirect_stdout(io.StringIO()):
                errs = verify_outputs.verify_all(content_dir=cdir, dist_dir=ddir, skip_audio=False)
            self.assertEqual(errs, [], f"Synthetic complete verify_all failed: {errs}")

    def test_doc_leak_negative_student_pdf_docx_artifact_and_cross_leak(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cdir = Path(tmp) / "content"
            ddir = Path(tmp) / "dist"
            b1 = make_synthetic_level("b1", cdir, modular=True)
            b1_docs = ddir / "docs" / "b1"
            b1_docs.mkdir(parents=True, exist_ok=True)

            # 1. Student PDF & DOCX containing forbidden confidentiality term
            leak_md = "# Exam\n\nVERTROUWELIJK — Antwoordsleutel: A\n"
            build_docs.render_pdf(
                build_docs.md_to_html(leak_md),
                b1_docs / "B1_05_Afsluitende_Toets_Student.pdf",
                "Exam",
                "Sub",
                "Badge",
                "B1",
            )
            build_docs.render_docx_from_markdown(
                leak_md,
                b1_docs / "B1_05_Afsluitende_Toets_Student.docx",
                "Exam",
                "Sub",
                "Badge",
                "B1",
            )

            # 2. Student bundle containing Final Exam title cross-leak + raw render artifact
            ft_title = b1["final_test"]["reading"]["passages"][0]["title"]
            cross_html = f"<p>Leaked title: {ft_title}</p><p>#### Raw heading artifact</p>"
            build_docs.render_pdf(
                cross_html,
                b1_docs / "B1_02_Studentenbundel.pdf",
                "Bundel",
                "Sub",
                "Badge",
                "B1",
            )
            # Also craft a DOCX directly containing literal '#### ' and cross-leaked title
            d = Document()
            d.add_paragraph(f"Leaked title: {ft_title}")
            d.add_paragraph("#### Raw heading artifact")
            d.save(str(b1_docs / "B1_02_Studentenbundel.docx"))

            errs = verify_outputs.verify_doc_leaks(content_dir=cdir, dist_dir=ddir)
            joined = "\n".join(errs)
            self.assertIn("Confidentiality leak in student document docs/b1/B1_05_Afsluitende_Toets_Student.pdf", joined)
            self.assertIn("Confidentiality leak in student document docs/b1/B1_05_Afsluitende_Toets_Student.docx", joined)
            self.assertIn("Render artifact '#### ' leaked into docs/b1/B1_02_Studentenbundel.pdf", joined)
            self.assertIn("Render artifact '#### ' leaked into docs/b1/B1_02_Studentenbundel.docx", joined)
            self.assertIn("Final exam cross-leak in docs/b1/B1_02_Studentenbundel.pdf", joined)
            self.assertIn("Final exam cross-leak in docs/b1/B1_02_Studentenbundel.docx", joined)

    def test_imscc_broken_cases_negative(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cdir = tmp_path / "content"
            adir = tmp_path / "audio"
            make_synthetic_level("b1", cdir, modular=True, with_audio_dir=adir)
            base_canvas = tmp_path / "base_dist" / "canvas"
            with redirect_stdout(io.StringIO()):
                good_pkg = build_canvas.build_level_imscc(
                    "b1", content_dir=cdir, audio_dir=adir, canvas_out=base_canvas
                )

            with zipfile.ZipFile(good_pkg, "r") as zf:
                base_entries = {name: zf.read(name) for name in zf.namelist()}

            def verify_mutated(tag: str, entries: dict[str, bytes]) -> list[str]:
                d = tmp_path / f"mut_{tag}"
                (d / "canvas").mkdir(parents=True, exist_ok=True)
                pkg = d / "canvas" / "02_Niveau_B1_Apprentice.imscc"
                with zipfile.ZipFile(pkg, "w", zipfile.ZIP_DEFLATED) as zout:
                    for k, v in entries.items():
                        zout.writestr(k, v)
                with redirect_stdout(io.StringIO()):
                    return verify_outputs.verify_canvas(dist_dir=d)

            # 1. Missing <file href> entry removed from ZIP
            e1 = dict(base_entries)
            del e1["wiki_content/b1_curriculum_overzicht.html"]
            errs1 = verify_mutated("missing_file", e1)
            self.assertTrue(any("missing from ZIP" in e for e in errs1), errs1)

            # 2. Dangling <rubric_identifierref>
            e2 = dict(base_entries)
            assign_key = next(k for k in e2 if k.endswith("/assignment_settings.xml"))
            e2[assign_key] = re.sub(
                rb"<rubric_identifierref>[^<]+</rubric_identifierref>",
                b"<rubric_identifierref>nonexistent_rubric</rubric_identifierref>",
                e2[assign_key],
            )
            errs2 = verify_mutated("dangling_rubric", e2)
            self.assertTrue(any("dangling <rubric_identifierref>" in e for e in errs2), errs2)

            # 3. Missing $IMS-CC-FILEBASE$/audio/x.mp3 (keep manifest clean by editing a wiki HTML)
            e3 = dict(base_entries)
            e3["wiki_content/b1_curriculum_overzicht.html"] += (
                b'<audio><source src="$IMS-CC-FILEBASE$/audio/missing_x.mp3"/></audio>'
            )
            errs3 = verify_mutated("missing_audio_ref", e3)
            self.assertTrue(any("broken $IMS-CC-FILEBASE$ reference" in e for e in errs3), errs3)

            # 4. [DOCENT] item marked active in module_meta.xml
            e4 = dict(base_entries)
            mm4 = e4["course_settings/module_meta.xml"].decode("utf-8")
            mm4 = re.sub(
                r"(<item\b[^>]*>.*?<workflow_state>)unpublished(</workflow_state>\s*<title>\[DOCENT\])",
                r"\1active\2",
                mm4,
                count=1,
                flags=re.S,
            )
            e4["course_settings/module_meta.xml"] = mm4.encode("utf-8")
            errs4 = verify_mutated("docent_active", e4)
            self.assertTrue(any("[DOCENT]" in e and "unpublished" in e for e in errs4), errs4)

            # 5. Module 7 item marked active in module_meta.xml
            e5 = dict(base_entries)
            mm5 = e5["course_settings/module_meta.xml"].decode("utf-8")
            idx_m7 = mm5.index("7. Afsluitende Toets")
            mm5 = mm5[:idx_m7] + mm5[idx_m7:].replace("<workflow_state>unpublished</workflow_state>", "<workflow_state>active</workflow_state>", 2)
            e5["course_settings/module_meta.xml"] = mm5.encode("utf-8")
            errs5 = verify_mutated("mod7_active", e5)
            self.assertTrue(any("Afsluitende Toets" in e or "unpublished" in e for e in errs5), errs5)

            # 6. Empty <varequal>
            e6 = dict(base_entries)
            qti_key = next(k for k in e6 if k.startswith("quiz_") and k.endswith(".xml") and not k.endswith("assessment_meta.xml"))
            e6[qti_key] = re.sub(rb"<varequal([^>]*)>[^<]+</varequal>", rb"<varequal\1></varequal>", e6[qti_key], count=1)
            errs6 = verify_mutated("empty_varequal", e6)
            self.assertTrue(any("empty <varequal>" in e for e in errs6), errs6)

            # 7. Missing <rubric_use_for_grading> on level package assignment
            e7 = dict(base_entries)
            e7[assign_key] = e7[assign_key].replace(b"<rubric_use_for_grading>true</rubric_use_for_grading>", b"")
            errs7 = verify_mutated("missing_use_grading", e7)
            self.assertTrue(any("<rubric_use_for_grading> must be 'true'" in e for e in errs7), errs7)

    def test_completeness_missing_pdf_and_short_mp3_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cdir = Path(tmp) / "content"
            ddir = Path(tmp) / "dist"
            self._copy_m1_baseline_dist(ddir)
            make_synthetic_level("a2", cdir, modular=True, with_audio_dir=ddir / "audio")

            # Missing all 5 A2 PDFs/DOCXs (and specifically missing 1 of 5 after touching others)
            a2_docs = ddir / "docs" / "a2"
            a2_docs.mkdir(parents=True, exist_ok=True)
            for suffix in verify_outputs.LEVEL_DOC_SUFFIXES:
                for ext in ("pdf", "docx"):
                    (a2_docs / f"A2_{suffix}.{ext}").write_bytes(b"stub")
            (a2_docs / "A2_05_Afsluitende_Toets_Student.pdf").unlink()
            (ddir / "canvas" / "01_Niveau_A2_Starters.imscc").write_bytes(b"stub")

            comp_errs = verify_outputs.verify_completeness(content_dir=cdir, dist_dir=ddir, skip_audio=False)
            self.assertEqual(len(comp_errs), 1)
            self.assertIn("A2_05_Afsluitende_Toets_Student.pdf", comp_errs[0])

            # 2-second dummy MP3 fails verify_audio (<10s rejection)
            short_dir = Path(tmp) / "short_dist"
            make_dummy_mp3(short_dir / "audio" / "a2" / "too_short.mp3", duration_ms=2000)
            audio_errs = verify_outputs.verify_audio(dist_dir=short_dir)
            self.assertTrue(any("Suspiciously short MP3" in e for e in audio_errs), audio_errs)

    def test_docx_25_tables_and_pdf_line_wrap_leaks_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cdir = Path(tmp) / "content"
            ddir = Path(tmp) / "dist"
            make_synthetic_level("b2", cdir, modular=True)

            # Give Final Exam passage a multi-word title so narrow CSS forces multi-line wrapping in PDF
            wrapped_ft_title = "Confidential Wrapped Maritime Logistics Review"
            ft_path = cdir / "b2" / "final_test.json"
            ft_obj = json.loads(ft_path.read_text(encoding="utf-8"))
            ft_obj["final_test"]["reading"]["passages"][0]["title"] = wrapped_ft_title
            ft_path.write_text(json.dumps(ft_obj, indent=2), encoding="utf-8")

            b2_docs = ddir / "docs" / "b2"
            b2_docs.mkdir(parents=True, exist_ok=True)

            # 1. 25-table synthetic B2_02_Studentenbundel.docx with VERTROUWELIJK_LEAK_CELL in table 20
            #    (regression against id(cell._tc) GC proxy address reuse)
            doc = Document()
            doc.add_paragraph("Synthetic 25-table student bundle")
            for tbl_idx in range(25):
                tbl = doc.add_table(rows=2, cols=2)
                tbl.cell(0, 0).text = f"TBL_MARKER_{tbl_idx:02d}"
                tbl.cell(0, 1).text = f"Row 0 Col 1 ({tbl_idx})"
                tbl.cell(1, 0).text = f"Row 1 Col 0 ({tbl_idx})"
                tbl.cell(1, 1).text = (
                    "VERTROUWELIJK_LEAK_CELL" if tbl_idx == 20 else f"Safe cell {tbl_idx}"
                )
            docx_path = b2_docs / "B2_02_Studentenbundel.docx"
            doc.save(str(docx_path))

            extracted_docx, extract_err = verify_outputs._extract_docx_text(docx_path, ddir)
            self.assertIsNone(extract_err)
            self.assertIn("VERTROUWELIJK_LEAK_CELL", extracted_docx)
            for tbl_idx in range(25):
                self.assertIn(f"TBL_MARKER_{tbl_idx:02d}", extracted_docx)

            # 2. Narrow-column WeasyPrint PDF wrapping BOTH "Alleen voor docenten" and Final Exam title across lines
            narrow_html = (
                '<div style="width: 65pt; font-size: 14pt; line-height: 1.4;">'
                "<p>Alleen voor docenten</p>"
                f"<p>{wrapped_ft_title}</p>"
                "</div>"
            )
            pdf_path = b2_docs / "B2_02_Studentenbundel.pdf"
            build_docs.render_pdf(narrow_html, pdf_path, "Bundel", "Sub", "Badge", "B2", lang="en")

            raw_pdf = _extract_pdf_text(pdf_path)
            # Prove the PDF genuinely line-wrapped both leaked phrases before testing verify_doc_leaks()
            self.assertNotIn("alleen voor docenten", raw_pdf.lower())
            self.assertNotIn(wrapped_ft_title.lower(), raw_pdf.lower())
            self.assertIn("alleen voor docenten", re.sub(r"\s+", " ", raw_pdf).lower())
            self.assertIn(wrapped_ft_title.lower(), re.sub(r"\s+", " ", raw_pdf).lower())

            leak_errs = verify_outputs.verify_doc_leaks(content_dir=cdir, dist_dir=ddir)
            joined = "\n".join(leak_errs)
            self.assertIn(
                "Confidentiality leak in student document docs/b2/B2_02_Studentenbundel.docx: "
                "found forbidden term 'vertrouwelijk'",
                joined,
            )
            self.assertIn(
                "Confidentiality leak in student document docs/b2/B2_02_Studentenbundel.pdf: "
                "found forbidden term 'alleen voor docenten'",
                joined,
            )
            self.assertIn(
                f"Final exam cross-leak in docs/b2/B2_02_Studentenbundel.pdf: "
                f"contains Final Exam title '{wrapped_ft_title}'",
                joined,
            )

    def test_imscc_confidential_quiz_missing_published_or_workflow_state_rejected(self) -> None:
        shared_b1 = _get_shared_b1_bundle()
        good_pkg: Path = shared_b1["imscc_path"]
        with zipfile.ZipFile(good_pkg, "r") as zf:
            base_entries = {name: zf.read(name) for name in zf.namelist()}

        quiz_meta_key = "quiz_b1_vocab_test_1/assessment_meta.xml"
        self.assertIn(quiz_meta_key, base_entries)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)

            def verify_mutated(tag: str, mutated_meta: bytes) -> list[str]:
                d = tmp_path / f"mut_{tag}"
                (d / "canvas").mkdir(parents=True, exist_ok=True)
                pkg = d / "canvas" / "02_Niveau_B1_Apprentice.imscc"
                entries = dict(base_entries)
                entries[quiz_meta_key] = mutated_meta
                with zipfile.ZipFile(pkg, "w", zipfile.ZIP_DEFLATED) as zout:
                    for k, v in entries.items():
                        zout.writestr(k, v)
                with redirect_stdout(io.StringIO()):
                    return verify_outputs.verify_canvas(dist_dir=d)

            orig_meta = base_entries[quiz_meta_key]

            # 1. Omit <published> -> rejected
            no_pub = orig_meta.replace(b"<published>false</published>", b"")
            errs_no_pub = verify_mutated("no_pub", no_pub)
            self.assertTrue(
                any("missing required <published>false</published>" in e for e in errs_no_pub),
                errs_no_pub,
            )

            # 2. Omit <workflow_state> -> rejected
            no_ws = orig_meta.replace(b"<workflow_state>unpublished</workflow_state>", b"")
            errs_no_ws = verify_mutated("no_ws", no_ws)
            self.assertTrue(
                any("missing required <workflow_state>unpublished</workflow_state>" in e for e in errs_no_ws),
                errs_no_ws,
            )

            # 3. Omit BOTH -> both errors reported
            no_both = no_pub.replace(b"<workflow_state>unpublished</workflow_state>", b"")
            errs_no_both = verify_mutated("no_both", no_both)
            joined_both = "\n".join(errs_no_both)
            self.assertIn("missing required <published>false</published>", joined_both)
            self.assertIn("missing required <workflow_state>unpublished</workflow_state>", joined_both)

            # 4. Wrong values (<published>true</published> & <workflow_state>published</workflow_state>) -> rejected
            wrong_vals = orig_meta.replace(b"<published>false</published>", b"<published>true</published>").replace(
                b"<workflow_state>unpublished</workflow_state>", b"<workflow_state>published</workflow_state>"
            )
            errs_wrong = verify_mutated("wrong_vals", wrong_vals)
            joined_wrong = "\n".join(errs_wrong)
            self.assertIn("must have <published>false</published>", joined_wrong)
            self.assertIn("must have <workflow_state>unpublished</workflow_state>", joined_wrong)

    def test_imscc_fail_closed_omitted_meta_quiz_type_and_assignment_settings(self) -> None:
        shared_b1 = _get_shared_b1_bundle()
        good_pkg: Path = shared_b1["imscc_path"]
        with zipfile.ZipFile(good_pkg, "r") as zf:
            base_entries = {name: zf.read(name) for name in zf.namelist()}

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)

            def verify_entries(tag: str, entries: dict[str, bytes]) -> list[str]:
                d = tmp_path / f"fc_{tag}"
                (d / "canvas").mkdir(parents=True, exist_ok=True)
                pkg = d / "canvas" / "02_Niveau_B1_Apprentice.imscc"
                with zipfile.ZipFile(pkg, "w", zipfile.ZIP_DEFLATED) as zout:
                    for k, v in entries.items():
                        zout.writestr(k, v)
                with redirect_stdout(io.StringIO()):
                    return verify_outputs.verify_canvas(dist_dir=d)

            def strip_quiz_meta_cleanly(entries: dict[str, bytes], qid: str) -> dict[str, bytes]:
                mut = dict(entries)
                del mut[f"{qid}/assessment_meta.xml"]
                mf = mut["imsmanifest.xml"].decode("utf-8")
                mf = re.sub(
                    rf'\s*<dependency identifierref="{re.escape(qid)}_meta"/>',
                    "",
                    mf,
                )
                mf = re.sub(
                    rf'\s*<resource identifier="{re.escape(qid)}_meta"[^>]*>.*?</resource>',
                    "",
                    mf,
                    flags=re.S,
                )
                mut["imsmanifest.xml"] = mf.encode("utf-8")
                return mut

            # 1. Cleanly omit assessment_meta.xml on Module 3 summative quiz (even while flipping it ACTIVE!)
            e1 = strip_quiz_meta_cleanly(base_entries, "quiz_b1_vocab_test_1")
            mm1 = e1["course_settings/module_meta.xml"].decode("utf-8")
            mm1 = re.sub(
                r"(<item identifier=\"item_quiz_b1_vocab_test_1\">.*?<workflow_state>)unpublished(</workflow_state>)",
                r"\1active\2",
                mm1,
                flags=re.S,
            )
            e1["course_settings/module_meta.xml"] = mm1.encode("utf-8")
            errs1 = verify_entries("omit_summative_meta_active", e1)
            missing_meta_errs = [e for e in errs1 if "missing assessment_meta.xml" in e]
            self.assertEqual(len(missing_meta_errs), 1, f"Expected single missing assessment_meta.xml error: {errs1}")
            self.assertTrue(
                any("quiz_b1_vocab_test_1" in e and "workflow_state='unpublished'" in e for e in errs1),
                f"Expected fail-closed unpublished enforcement when meta omitted: {errs1}",
            )

            # 2. Omit <quiz_type> on summative quiz + flip published/show_correct_answers/active -> fails closed!
            e2 = dict(base_entries)
            meta_key = "quiz_b1_vocab_test_1/assessment_meta.xml"
            e2[meta_key] = (
                e2[meta_key]
                .replace(b"<quiz_type>assignment</quiz_type>", b"")
                .replace(b"<published>false</published>", b"<published>true</published>")
                .replace(b"<show_correct_answers>false</show_correct_answers>", b"<show_correct_answers>true</show_correct_answers>")
                .replace(b"<workflow_state>unpublished</workflow_state>", b"<workflow_state>published</workflow_state>")
            )
            e2["course_settings/module_meta.xml"] = mm1.encode("utf-8")
            errs2 = verify_entries("omit_quiz_type", e2)
            joined2 = "\n".join(errs2)
            self.assertIn("missing or invalid <quiz_type>", joined2)
            self.assertIn("show_correct_answers='false'", joined2)
            self.assertIn("must have <published>false</published>", joined2)
            self.assertIn("workflow_state='unpublished'", joined2)

            # 3. Cleanly omit assessment_meta.xml on a PRACTICE quiz -> also rejected!
            e3 = strip_quiz_meta_cleanly(base_entries, "quiz_b1_vocab_u01_practice")
            errs3 = verify_entries("omit_practice_meta", e3)
            self.assertTrue(
                any("quiz_b1_vocab_u01_practice" in e and "missing assessment_meta.xml" in e for e in errs3),
                errs3,
            )

            # 4. Cleanly omit assignment_settings.xml on Module 7 Final Writing confidential assignment -> rejected!
            e4 = dict(base_entries)
            del e4["assignments/assign_b1_final_writing/assignment_settings.xml"]
            e4["imsmanifest.xml"] = e4["imsmanifest.xml"].replace(
                b'<file href="assignments/assign_b1_final_writing/assignment_settings.xml"/>',
                b"",
            )
            errs4 = verify_entries("omit_final_assign_settings", e4)
            self.assertTrue(
                any("assign_b1_final_writing" in e and "missing assignment_settings.xml" in e for e in errs4),
                errs4,
            )

            # 5. Cleanly omit assignment_settings.xml on Module 2 unpublished assignment -> rejected!
            e5 = dict(base_entries)
            del e5["assignments/assign_b1_spelling/assignment_settings.xml"]
            e5["imsmanifest.xml"] = e5["imsmanifest.xml"].replace(
                b'<file href="assignments/assign_b1_spelling/assignment_settings.xml"/>',
                b"",
            )
            errs5 = verify_entries("omit_mod2_assign_settings", e5)
            self.assertTrue(
                any("assign_b1_spelling" in e and "missing assignment_settings.xml" in e for e in errs5),
                errs5,
            )

    def test_verify_completeness_corrupt_placement_json_and_utf8_no_crash(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            ddir = tmp_path / "dist"
            self._copy_m1_baseline_dist(ddir)

            for tag, raw_bytes, expected_substr in (
                ("bad_utf8", b"\xff\xfe\x00invalid", "invalid JSON/UTF-8"),
                ("bad_json", b'{"tracks": [', "invalid JSON/UTF-8"),
                ("non_dict", b"[1, 2, 3]", "expected JSON object"),
            ):
                cdir = tmp_path / f"content_{tag}"
                cfg_path = cdir / "niveaumeting" / "niveaumeting_config.json"
                cfg_path.parent.mkdir(parents=True, exist_ok=True)
                cfg_path.write_bytes(raw_bytes)
                errs = verify_outputs.verify_completeness(
                    content_dir=cdir, dist_dir=ddir, skip_audio=False
                )
                self.assertTrue(
                    any(expected_substr in e for e in errs),
                    f"Case '{tag}': expected '{expected_substr}' in {errs}",
                )

    def test_imscc_published_assignment_missing_settings_rejected_without_duplicates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cdir = tmp_path / "content"
            adir = tmp_path / "audio"
            valid_ddir = tmp_path / "valid_dist"

            # 1. All 4 valid synthetic level IMSCCs (A2/B1/B2/C1) pass verify_canvas() with 0 errors
            for lvl in ("a2", "b1", "b2", "c1"):
                make_synthetic_level(lvl, cdir, modular=True, with_audio_dir=adir)
                with redirect_stdout(io.StringIO()):
                    build_canvas.build_level_imscc(
                        lvl,
                        content_dir=cdir,
                        audio_dir=adir,
                        canvas_out=valid_ddir / "canvas",
                    )
            with redirect_stdout(io.StringIO()):
                valid_errs = verify_outputs.verify_canvas(dist_dir=valid_ddir)
            self.assertEqual(valid_errs, [], f"Valid A2/B1/B2/C1 IMSCCs failed verify_canvas: {valid_errs}")

            b2_pkg = valid_ddir / "canvas" / "03_Niveau_B2_Mastery.imscc"
            with zipfile.ZipFile(b2_pkg, "r") as zf:
                base_entries = {name: zf.read(name) for name in zf.namelist()}

            def verify_stripped_assignment(tag: str, assign_id: str) -> list[str]:
                d = tmp_path / f"strip_{tag}"
                (d / "canvas").mkdir(parents=True, exist_ok=True)
                pkg = d / "canvas" / "03_Niveau_B2_Mastery.imscc"
                entries = dict(base_entries)
                settings_key = f"assignments/{assign_id}/assignment_settings.xml"
                self.assertIn(settings_key, entries)
                del entries[settings_key]
                entries["imsmanifest.xml"] = entries["imsmanifest.xml"].replace(
                    f'<file href="{settings_key}"/>'.encode("utf-8"),
                    b"",
                )
                with zipfile.ZipFile(pkg, "w", zipfile.ZIP_DEFLATED) as zout:
                    for k, v in entries.items():
                        zout.writestr(k, v)
                with redirect_stdout(io.StringIO()):
                    return verify_outputs.verify_canvas(dist_dir=d)

            # 2. Published Module 6 book assignment (assign_b2_book1) missing assignment_settings.xml -> 1 error
            errs_book = verify_stripped_assignment("pub_book1", "assign_b2_book1")
            missing_book = [
                e for e in errs_book if "assign_b2_book1" in e and "missing assignment_settings.xml" in e
            ]
            self.assertEqual(
                len(missing_book),
                1,
                f"Expected exactly 1 missing assignment_settings.xml error for published assign_b2_book1: {errs_book}",
            )

            # 3. Confidential Module 7 assignment (assign_b2_final_writing) -> exactly 1 error (no duplicate!)
            errs_final = verify_stripped_assignment("conf_final", "assign_b2_final_writing")
            missing_final = [
                e
                for e in errs_final
                if "assign_b2_final_writing" in e and "missing assignment_settings.xml" in e
            ]
            self.assertEqual(
                len(missing_final),
                1,
                f"Expected exactly 1 missing assignment_settings.xml error (no duplicate) for confidential assignment: {errs_final}",
            )

            # 4. Unpublished Module 2 assignment (assign_b2_pechakucha) -> exactly 1 error (no duplicate!)
            errs_unpub = verify_stripped_assignment("unpub_mod2", "assign_b2_pechakucha")
            missing_unpub = [
                e
                for e in errs_unpub
                if "assign_b2_pechakucha" in e and "missing assignment_settings.xml" in e
            ]
            self.assertEqual(
                len(missing_unpub),
                1,
                f"Expected exactly 1 missing assignment_settings.xml error (no duplicate) for unpublished assignment: {errs_unpub}",
            )

    def test_verify_audio_rejects_non_finite_ffprobe_durations(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ddir = Path(tmp) / "dist"
            make_dummy_mp3(ddir / "audio" / "b1" / "probe_target.mp3", duration_ms=11000)

            for bad_dur in ("NaN", "inf", "-inf"):
                fake_proc = subprocess.CompletedProcess(
                    args=["ffprobe"],
                    returncode=0,
                    stdout=json.dumps({"format": {"duration": bad_dur}}),
                    stderr="",
                )
                out_buf = io.StringIO()
                with patch.object(verify_outputs.subprocess, "run", return_value=fake_proc):
                    with redirect_stdout(out_buf):
                        errs = verify_outputs.verify_audio(dist_dir=ddir)
                self.assertEqual(
                    len(errs),
                    1,
                    f"Expected 1 error for non-finite duration {bad_dur!r}, got: {errs}",
                )
                self.assertIn("Invalid non-finite MP3 duration", errs[0])
                self.assertNotIn("[MP3 OK]", out_buf.getvalue())

            # Sanity: finite short duration still triggers Suspiciously short MP3; >=10s passes
            short_proc = subprocess.CompletedProcess(
                args=["ffprobe"],
                returncode=0,
                stdout=json.dumps({"format": {"duration": "5.0"}}),
                stderr="",
            )
            with patch.object(verify_outputs.subprocess, "run", return_value=short_proc):
                errs_short = verify_outputs.verify_audio(dist_dir=ddir)
            self.assertTrue(any("Suspiciously short MP3" in e for e in errs_short), errs_short)

            ok_proc = subprocess.CompletedProcess(
                args=["ffprobe"],
                returncode=0,
                stdout=json.dumps({"format": {"duration": "15.5"}}),
                stderr="",
            )
            with patch.object(verify_outputs.subprocess, "run", return_value=ok_proc):
                with redirect_stdout(io.StringIO()):
                    errs_ok = verify_outputs.verify_audio(dist_dir=ddir)
            self.assertEqual(errs_ok, [])


# ---------------------------------------------------------------------------
# 8. TestBuildAllAndM1Regression
# ---------------------------------------------------------------------------


class TestBuildAllAndM1Regression(unittest.TestCase):
    """Verify build_all CLI/step orchestration and Milestone 1 read-only + isolated regeneration."""

    def test_build_all_cli_flags_and_step_order(self) -> None:
        # 1. Default full pipeline step order
        steps_default = build_all.build_steps(build_all.parse_args([]))
        self.assertEqual(
            steps_default,
            [
                ("validate_content.py", []),
                ("build_audio.py", []),
                ("build_docs.py", []),
                ("build_canvas.py", []),
                ("build_webapp_data.py", []),
                ("verify_outputs.py", []),
            ],
        )

        # 2. --level b1 --skip-audio
        steps_b1_no_audio = build_all.build_steps(build_all.parse_args(["--level", "b1", "--skip-audio"]))
        self.assertEqual(
            steps_b1_no_audio,
            [
                ("validate_content.py", []),
                ("build_docs.py", ["--only", "b1"]),
                ("build_canvas.py", ["--only", "b1"]),
                ("build_webapp_data.py", []),
                ("verify_outputs.py", ["--skip-audio"]),
            ],
        )

        # 3. --skip-existing-audio
        steps_skip_existing = build_all.build_steps(
            build_all.parse_args(["--level", "niveaumeting", "--skip-existing-audio"])
        )
        self.assertEqual(
            steps_skip_existing[1],
            ("build_audio.py", ["--level", "niveaumeting", "--skip-existing"]),
        )

        # 4. --skip-verify --skip-webapp-data
        steps_min = build_all.build_steps(
            build_all.parse_args(["--skip-audio", "--skip-webapp-data", "--skip-verify"])
        )
        self.assertEqual(
            [s for s, _ in steps_min],
            ["validate_content.py", "build_docs.py", "build_canvas.py"],
        )

        # 5. Mocked subprocess.run verifies actual command execution & fail-fast on non-zero rc
        called_cmds: list[list[str]] = []

        def fake_run(cmd: list[str], cwd: str | None = None) -> subprocess.CompletedProcess[str]:
            called_cmds.append(cmd)
            return subprocess.CompletedProcess(cmd, returncode=0)

        with patch.object(build_all.subprocess, "run", side_effect=fake_run):
            with redirect_stdout(io.StringIO()):
                rc = build_all.main(["--level", "b1", "--skip-audio"])
        self.assertEqual(rc, 0)
        self.assertEqual(
            [Path(c[1]).name for c in called_cmds],
            ["validate_content.py", "build_docs.py", "build_canvas.py", "build_webapp_data.py", "verify_outputs.py"],
        )
        self.assertEqual(called_cmds[1][2:], ["--only", "b1"])
        self.assertEqual(called_cmds[4][2:], ["--skip-audio"])

        # Fail-fast when validate_content.py returns 1
        called_cmds.clear()

        def fail_first(cmd: list[str], cwd: str | None = None) -> subprocess.CompletedProcess[str]:
            called_cmds.append(cmd)
            return subprocess.CompletedProcess(cmd, returncode=1)

        with patch.object(build_all.subprocess, "run", side_effect=fail_first):
            with redirect_stdout(io.StringIO()):
                rc_fail = build_all.main(["--skip-audio"])
        self.assertEqual(rc_fail, 1)
        self.assertEqual(len(called_cmds), 1)

    def test_m1_repo_content_and_outputs_read_only_valid(self) -> None:
        val_errs = validate_content.validate_all(content_dir=REPO_CONTENT)
        self.assertEqual(val_errs, [], f"Repo M1 validate_all errors: {val_errs}")
        with redirect_stdout(io.StringIO()):
            ver_errs = verify_outputs.verify_all(content_dir=REPO_CONTENT, dist_dir=REPO_DIST)
        self.assertEqual(ver_errs, [], f"Repo M1 verify_all errors: {ver_errs}")

    def test_m1_docs_and_canvas_regeneration_in_tmp(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cdir = Path(tmp) / "content"
            cdir.mkdir()
            for subdir in ("algemeen", "niveaumeting", "schema"):
                shutil.copytree(REPO_CONTENT / subdir, cdir / subdir)
            shutil.copy2(REPO_CONTENT / "curriculum_meta.json", cdir / "curriculum_meta.json")

            ddir = Path(tmp) / "dist"
            with redirect_stdout(io.StringIO()):
                build_docs.build_general_docs(out_dir=ddir / "docs" / "algemeen", content_dir=cdir)
                build_docs.build_placement_docs(out_dir=ddir / "docs" / "niveaumeting", content_dir=cdir)
                imscc_path = build_canvas.build_placement_imscc(
                    content_dir=cdir,
                    audio_dir=REPO_DIST / "audio",
                    canvas_out=ddir / "canvas",
                )
            shutil.copytree(REPO_DIST / "audio" / "niveaumeting", ddir / "audio" / "niveaumeting")

            # 1. Full verify_outputs passes with 0 errors against isolated M1-only content_dir
            with redirect_stdout(io.StringIO()):
                ver_errs = verify_outputs.verify_all(content_dir=cdir, dist_dir=ddir)
            self.assertEqual(ver_errs, [], f"Regenerated M1 verify_all errors: {ver_errs}")

            # 2. Regenerated placement DOCX now has real <w:br w:type="page"/> page breaks
            for fname in (
                "Niveaumeting_B1_Regulier_Student.docx",
                "Niveaumeting_B1_Regulier_Docent_Antwoorden.docx",
            ):
                doc = Document(str(ddir / "docs" / "niveaumeting" / fname))
                pbs = [
                    br
                    for br in doc.element.body.iter(qn("w:br"))
                    if br.get(qn("w:type")) == "page"
                ]
                self.assertGreaterEqual(len(pbs), 3, f"Expected >=3 real DOCX page breaks in {fname}")

            # 3. Regenerated Deel 0 DOCXs fix M1 nested lists
            studie_styles = {
                p.style.name
                for p in Document(
                    str(ddir / "docs" / "algemeen" / "01_Studiehandleiding_Engels_op_Niveau.docx")
                ).paragraphs
            }
            docent_styles = {
                p.style.name
                for p in Document(
                    str(ddir / "docs" / "algemeen" / "02_Docentenhandleiding_Niveaugroepen.docx")
                ).paragraphs
            }
            self.assertIn("List Number 2", studie_styles)
            self.assertIn("List Bullet 2", docent_styles)

            # 4. Regenerated M1 IMSCC upgrades rubrics, sanitized identifiers & [DOCENT] unpublished meta
            with zipfile.ZipFile(imscc_path, "r") as zf:
                names = zf.namelist()
                mp3s = [n for n in names if n.startswith("web_resources/audio/") and n.endswith(".mp3")]
                self.assertEqual(len(mp3s), 4)

                assign_settings = [n for n in names if n.endswith("/assignment_settings.xml")]
                self.assertEqual(len(assign_settings), 4)
                for aset in assign_settings:
                    xml_txt = zf.read(aset).decode("utf-8")
                    self.assertIn("<rubric_use_for_grading>true</rubric_use_for_grading>", xml_txt)
                    self.assertIn("<workflow_state>unpublished</workflow_state>", xml_txt)

                docent_wikis = [
                    "wiki_content/docentenhandleiding.html",
                    "wiki_content/regulier_b1_docent_antwoorden.html",
                    "wiki_content/hoog_b2_docent_antwoorden.html",
                ]
                for dw in docent_wikis:
                    self.assertIn(dw, names)
                    html_txt = zf.read(dw).decode("utf-8")
                    self.assertIn('<meta name="workflow_state" content="unpublished"/>', html_txt)
                    m_id = re.search(r'<meta name="identifier" content="([^"]+)"/>', html_txt)
                    self.assertIsNotNone(m_id)
                    self.assertRegex(m_id.group(1), r"^[a-zA-Z0-9_-]+$")


if __name__ == "__main__":
    unittest.main(verbosity=2)

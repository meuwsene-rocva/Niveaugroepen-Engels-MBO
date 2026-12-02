"""Opaque-box E2E test harness utilities for Engels op Niveau (Niveaugroepen Engels MBO).

This module forms the frozen public contract consumed by all four E2E tier modules
(`test_tier1_features.py` through `test_tier4_scenarios.py`) and `test_self_test.py`.

Strict architectural invariants:
- ZERO imports from `scripts/` or `app/src/`.
- Deterministic offline execution (no external network requests).
- Fail-loud, actionable diagnostics (never fake skips or silent passes).
- Guaranteed cleanup of ephemeral servers, temporary directories, and browser processes.
"""

from __future__ import annotations

import atexit
from collections.abc import Iterator
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import html
import json
import mimetypes
import os
from pathlib import Path
import re
import signal
import socket
import subprocess
import tempfile
import threading
import time
from typing import Any
import unittest
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

import docx
from docx.oxml.ns import qn
import jsonschema
import jsonschema.validators
from playwright.sync_api import sync_playwright

# ---------------------------------------------------------------------------
# Paths & Canonical Constants
# ---------------------------------------------------------------------------

REPO_ROOT: Path = Path(__file__).resolve().parents[2]
CONTENT_DIR: Path = REPO_ROOT / "content"
SCHEMA_DIR: Path = CONTENT_DIR / "schema"
DIST_DIR: Path = REPO_ROOT / "dist"
DIST_DOCS_DIR: Path = DIST_DIR / "docs"
DIST_AUDIO_DIR: Path = DIST_DIR / "audio"
DIST_CANVAS_DIR: Path = DIST_DIR / "canvas"
APP_DIR: Path = REPO_ROOT / "app"
APP_DIST_DIR: Path = APP_DIR / "dist"
APP_GENERATED_DATA_DIR: Path = APP_DIR / "src" / "data" / "generated"

LEVEL_IDS: tuple[str, ...] = ("a2", "b1", "b2", "c1")

CEFR_BY_LEVEL: dict[str, str] = {
    "a2": "A2",
    "b1": "B1",
    "b2": "B2",
    "c1": "C1",
}

LEVEL_MODULAR_FILES: tuple[str, ...] = (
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

CANONICAL_IMSCC_BY_LEVEL: dict[str, str] = {
    "niveaumeting": "00_Niveaumeting_Engels_MBO.imscc",
    "a2": "01_Niveau_A2_Starters.imscc",
    "b1": "02_Niveau_B1_Apprentice.imscc",
    "b2": "03_Niveau_B2_Mastery.imscc",
    "c1": "04_Niveau_C1_Perfectionist.imscc",
}

CANONICAL_LEVEL_DOC_STEMS: tuple[str, ...] = (
    "{CEFR}_01_Curriculum_Overzicht",
    "{CEFR}_02_Studentenbundel",
    "{CEFR}_03_Beoordelingsboekje",
    "{CEFR}_04_Docenten_en_Toetsmap",
    "{CEFR}_05_Afsluitende_Toets_Student",
)

CANONICAL_ALGEMEEN_DOC_STEMS: tuple[str, ...] = (
    "01_Studiehandleiding_Engels_op_Niveau",
    "02_Docentenhandleiding_Niveaugroepen",
    "03_Sjabloon_Beroepsspecifiek_Engels",
)

CANONICAL_NIVEAUMETING_DOC_STEMS: tuple[str, ...] = (
    "Niveaumeting_B1_Regulier_Student",
    "Niveaumeting_B1_Regulier_Docent_Antwoorden",
    "Niveaumeting_B2_Hoog_Student",
    "Niveaumeting_B2_Hoog_Docent_Antwoorden",
)

LOCAL_STORAGE_KEY: str = "engels_op_niveau_state_v1"

# All 29 canonical data-testid patterns (explore_contracts §4.1)
EXPECTED_DATA_TESTIDS: tuple[str, ...] = (
    # Navigation (4)
    "nav-placement",
    "nav-portfolio",
    "nav-selfstudy",
    "role-switcher",
    # View 1: Placement (8)
    "placement-track-select",
    "placement-add-btn",
    "placement-csv-import",
    "placement-csv-export",
    "placement-print-btn",
    "placement-row-{id}",
    "placement-override-{id}",
    "placement-enroll-{id}",
    # View 2: Portfolio (9)
    "portfolio-student-select",
    "portfolio-weeks-input",
    "portfolio-item-{itemId}",
    "rubric-modal-open-{itemId}",
    "rubric-save-btn",
    "final-exam-skill-{skill}",
    "progression-status-badge",
    "certificate-print-btn",
    "portfolio-csv-export",
    # View 3: Self-Study (8)
    "selfstudy-level-{lvl}",
    "selfstudy-tab-flashcards",
    "selfstudy-tab-quizzes",
    "selfstudy-tab-listening",
    "flashcard-flip-btn",
    "quiz-submit-btn",
    "listening-audio-player",
    "listening-transcript-toggle",
)

# Verified offline Edge-TTS English Neural voice allowlist (all live Microsoft
# Edge-TTS en-* Neural voices plus canonical en-AU-WilliamNeural cited in PROJECT.md).
VERIFIED_TTS_VOICES: frozenset[str] = frozenset(
    {
        "en-AU-NatashaNeural",
        "en-AU-WilliamMultilingualNeural",
        "en-AU-WilliamNeural",
        "en-CA-ClaraNeural",
        "en-CA-LiamNeural",
        "en-GB-LibbyNeural",
        "en-GB-MaisieNeural",
        "en-GB-RyanNeural",
        "en-GB-SoniaNeural",
        "en-GB-ThomasNeural",
        "en-HK-SamNeural",
        "en-HK-YanNeural",
        "en-IE-ConnorNeural",
        "en-IE-EmilyNeural",
        "en-IN-NeerjaExpressiveNeural",
        "en-IN-NeerjaNeural",
        "en-IN-PrabhatNeural",
        "en-KE-AsiliaNeural",
        "en-KE-ChilembaNeural",
        "en-NG-AbeoNeural",
        "en-NG-EzinneNeural",
        "en-NZ-MitchellNeural",
        "en-NZ-MollyNeural",
        "en-PH-JamesNeural",
        "en-PH-RosaNeural",
        "en-SG-LunaNeural",
        "en-SG-WayneNeural",
        "en-TZ-ElimuNeural",
        "en-TZ-ImaniNeural",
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
        "en-ZA-LeahNeural",
        "en-ZA-LukeNeural",
    }
)

# XML namespaces for Canvas Common Cartridge 1.1 & QTI 1.2
NS_IMCCP: dict[str, str] = {"cp": "http://www.imsglobal.org/xsd/imsccv1p1/imscp_v1p1"}
NS_CANVAS: dict[str, str] = {"cc": "http://canvas.instructure.com/xsd/cccv1p0"}
NS_QTI: dict[str, str] = {"qti": "http://www.imsglobal.org/xsd/ims_qtiasiv1p2"}

# ---------------------------------------------------------------------------
# Copyright, Contamination, Leakage & Formatting Rules
# ---------------------------------------------------------------------------

_RAW_COPYRIGHT_RULES: tuple[tuple[str, str, str, int], ...] = (
    # Category A — Commercial Publishers, Series, Authors & Scan Metadata (32 rules)
    ("A01_flocabulary", "A", r"\bFlocabulary\b", re.I),
    ("A02_nearpod", "A", r"\bNearpod\b", re.I),
    ("A03_word_up_title", "A", r"\bWord\s+Up\b", 0),
    (
        "A04_word_up_series",
        "A",
        r"\bThe\s+Word\s+Up\s+Project\b|\bWord\s+Up\s+(?:Orange|Red|Yellow|Blue|Green|SAT)\b",
        re.I,
    ),
    ("A05_wordup_indd", "A", r"WordUp_(?:Orange|Red|Yellow|Blue|Green|SAT|Stu)", re.I),
    ("A06_ready_for_abbr", "A", r"\bReady\s+for\s+(?:KET|PET|FCE|CAE|CPE)\b", 0),
    ("A07_ready_for_title", "A", r"\bReady\s+for\s+(?:First|Advanced|Preliminary)\b", 0),
    ("A08_destination_b2", "A", r"\bDestination\s+B2\b", re.I),
    ("A09_macmillan", "A", r"\bMacmillan(?:\s+Education)?\b", re.I),
    ("A10_hueber", "A", r"\bHueber\b", re.I),
    ("A11_collins_efl", "A", r"\bCollins\s+English\s+for\s+Life\b", re.I),
    ("A12_harpercollins", "A", r"\bHarperCollins\b|\bCollins\s+ELT\b", re.I),
    ("A13_pearson_tourism", "A", r"\bEnglish\s+for\s+International\s+Tourism\b", re.I),
    ("A14_pearson_elt", "A", r"\bPearson\s+(?:Education|Longman|ELT)\b", re.I),
    ("A15_fce_organiser", "A", r"\bFirst\s+Certificate\s+Organiser\b", re.I),
    ("A16_fce_org_code", "A", r"\bFCE_ORG\b", re.I),
    ("A17_fce_trainer", "A", r"\bFirst\s+Certificate\s+Trainer\b", re.I),
    (
        "A18_cambridge_pub",
        "A",
        r"\bCambridge\s+(?:University\s+Press|Assessment\s+English|First\s+Certificate|"
        r"CAE|CPE|Proficiency|Advanced|Preliminary|Grammar\s+for)\b",
        re.I,
    ),
    (
        "A19_grammar_for_cam",
        "A",
        r"\b(?:Grammar\s+and\s+Vocabulary|Grammar|Vocabulary)\s+for\s+"
        r"(?:First\s+Certificate|FCE|CAE|Cambridge\s+Advanced)\b",
        re.I,
    ),
    ("A20_grammar_for_pet", "A", r"\bGrammar\s+for\s+PET\b|\bPET\s+Grammar\s+8\b", 0),
    ("A21_english_unlimited", "A", r"\bEnglish\s+Unlimited\s+Advanced\b", re.I),
    ("A22_proficiency_test", "A", r"\bProficiency\s+Practice\s+Test\b", re.I),
    ("A23_frenglish_ru", "A", r"frenglish\.ru", re.I),
    ("A24_isbn_ready_cae", "A", r"978-?3-?19-?102927-?2", 0),
    ("A25_roy_norris", "A", r"\bRoy\s+Norris\b", re.I),
    ("A26_amanda_french", "A", r"\bAmanda\s+French\b", re.I),
    ("A27_malcolm_mann", "A", r"\bMalcolm\s+Mann\b", re.I),
    ("A28_taylore_knowles", "A", r"\bSteve\s+Taylore-Knowles\b", re.I),
    ("A29_john_flower", "A", r"\bJohn\s+Flower\b", re.I),
    ("A30_kelly_mott", "A", r"\bKelly\s+Mott\b|\b2gl21tu\b", re.I),
    ("A31_thomson_heinle", "A", r"\bThomson\s*/?\s*Heinle\b", re.I),
    ("A32_scan_markers", "A", r"\b(?:OmniPage\s+CSDK|EQScan|B2_Starting_Tests)\b", re.I),
    # Category B1 — Distinctive Flocabulary Song Titles & CAE/FCE Red Flags (12 rules)
    ("B01_shakespeare_hiphop", "B1", r"\bShakespeare\s+Is\s+Hip-Hop\b", re.I),
    ("B02_subway_superman", "B1", r"\bSubway\s+Superman\b", re.I),
    ("B03_carlito", "B1", r"\bAdventures\s+of\s+Carlito\b", re.I),
    ("B04_wrong_thing", "B1", r"\bKid\s+Who\s+Always\s+Says\s+the\s+Wrong\s+Thing\b", re.I),
    ("B05_chad_horse", "B1", r"\bChad\s+and\s+the\s+Little\s+Horse\b", re.I),
    ("B06_born_mic", "B1", r"\bBorn\s+With\s+a\s+Mic\b", re.I),
    ("B07_got_talent", "B1", r"\bWe['’]ve\s+Got\s+Talent\b", re.I),
    ("B08_battle_road", "B1", r"\bBattle\s+for\s+the\s+Road\b", re.I),
    ("B09_dreams_sale", "B1", r"\bDreams\s+for\s+Sale\b", re.I),
    ("B10_look_like_us", "B1", r"\bThey\s+Look\s+Like\s+Us\b", re.I),
    ("B11_home_comfort", "B1", r"\bHOME\s+COMFORT\b", 0),
    ("B12_paper_3", "B1", r"\bPaper\s+3\b", 0),
    # Category C — Cambridge Writing Scale Boilerplate, Tainted Excerpts & Grammar Link Farms (35 rules)
    ("C01_target_reader", "C", r"Target\s+reader\s+is\s+(?:fully|generally|minimally)\s+informed", re.I),
    ("C02_comm_achievement", "C", r"\bCommunicative\s+Achievement\b", re.I),
    ("C03_conventions_task", "C", r"Uses\s+the\s+conventions\s+of\s+the\s+communicative\s+task", re.I),
    ("C04_holds_attention", "C", r"Holds\s+the\s+target\s+reader['’]s\s+attention", re.I),
    ("C05_straightforward_ideas", "C", r"Straightforward\s+ideas\s+are\s+communicated", re.I),
    ("C06_hksar", "C", r"\bHKSAR\b", re.I),
    ("C07_334_system", "C", r"\b3-3-4\s+system\b", re.I),
    ("C08_ugc_funded", "C", r"\bUGC-funded\b", re.I),
    ("C09_hk_edu_reform", "C", r"educational\s+reform\s+in\s+Hong\s+Kong", re.I),
    ("C10_ac_group", "C", r"\bAC\s+Group\b", 0),
    ("C11_scotland_news", "C", r"Americans\s+can['’]t\s+get\s+enough\s+of\s+Scotland", re.I),
    ("C12_australians_cambridge", "C", r"Australians\s+love\s+Cambridge", re.I),
    ("C13_green_lane_euxton", "C", r"1\s+Green\s+Lane,\s*Euxton", re.I),
    ("C14_euxton_chorley", "C", r"\bEuxton,\s*Chorley(?:,\s*Lancashire)?\b", re.I),
    ("C15_a_forest_drip", "C", r"\bA\s+FOREST\s+DRIP\b", re.I),
    ("C16_hussain", "C", r"\bHussain\s+failed\s+the\s+test\b", re.I),
    ("C17_tariq", "C", r"\bTariq\s+always\s+makes\s+numerous\s+spelling\s+mistakes\b", re.I),
    ("C18_john_arabic", "C", r"The\s+people\s+John\s+lives\s+with\s+don['’]t\s+speak\s+any\s+Arabic", re.I),
    ("C19_miss_thompson", "C", r"\bMiss\s+Thompson\b", re.I),
    ("C20_petra_bristol", "C", r"(?:\bPetra\b.{0,120}\bBristol\b|\bBristol\b.{0,120}\bPetra\b)", re.I | re.S),
    ("C21_chris_scotland", "C", r"(?:\bChris\b.{0,80}\bScotland\b|\bScotland\b.{0,80}\bChris\b)", re.I | re.S),
    ("C22_iman_hockey", "C", r"(?:\bIman\b.{0,120}\bhockey\b|\bhockey\b.{0,120}\bIman\b)", re.I | re.S),
    ("C23_jane_black", "C", r"\bJane\s+Black\b", re.I),
    ("C24_prudence_springer", "C", r"\bPrudence\s+Springer\b", re.I),
    ("C25_module_e_leertaak", "C", r"\bModule\s+E\s+Leertaak\b", re.I),
    ("C26_scan_boek", "C", r"scan\s+boek\s+tot\s+pagina", re.I),
    ("C27_perfect_eg", "C", r"perfect-english-grammar\.com", re.I),
    ("C28_englisch_hilfen", "C", r"englisch-hilfen\.de", re.I),
    ("C29_bc_learnenglish", "C", r"learnenglish(?:teens)?\.britishcouncil\.org", re.I),
    ("C30_myenglishpages", "C", r"myenglishpages\.com", re.I),
    ("C31_eltbase", "C", r"eltbase\.com", re.I),
    ("C32_modalsinnature", "C", r"modalsinnature\.weebly\.com", re.I),
    ("C33_phoneenglish", "C", r"phoneenglish\.es", re.I),
    ("C34_grammarbook", "C", r"grammarbook\.com", re.I),
    ("C35_ef_links", "C", r"(?:https?://|www\.)ef\.(?:nl|com)\b", re.I),
    # Category D — Institution-Specific & Sensitive Legacy Artifacts (13 rules)
    ("D01_roc_amsterdam", "D", r"\bROC\s+van\s+Amsterdam\b", re.I),
    ("D02_rocva", "D", r"\bROCvA\b", re.I),
    ("D03_team_travel_hosp", "D", r"\bTeam\s+Travel\s*&\s*Hospitality\b", re.I),
    ("D04_locatie_airport", "D", r"\blocatie\s+AirPort\b", re.I),
    ("D05_camel_airport", "D", r"\bAirPort\b", 0),
    ("D06_known_class_codes", "D", r"\b(?:ATHTH6m|ATHMT6x|ATH8x|ATH7x|ATH8m|ATHITO6A)\b", re.I),
    ("D07_gen_class_codes", "D", r"\bATH(?:TH|MT|ITO)?[0-9][A-Za-z]\b", 0),
    ("D08_wizer_me", "D", r"\bWizer\.me\b", re.I),
    ("D09_ms_forms", "D", r"forms\.(?:office|microsoft)\.com", re.I),
    ("D10_arife_palabiyik", "D", r"\bArife\s+Palabiyik\b", re.I),
    ("D11_homo_sapien_typo", "D", r"\bHomo\s+Sapien\b(?!s)", re.I),
    ("D12_acadamic_typo", "D", r"\bAcadamic\s+Writing\b", re.I),
    (
        "D13_legacy_creds",
        "D",
        r"(?:wachtwoord|inloggegevens)\s*[:=]\s*\S+|"
        r"(?:mentimeter|kahoot|wizer\.me).{0,80}(?:password|wachtwoord|login|inlog)",
        re.I,
    ),
    # Category E — Unfinished Placeholder Markers (6 rules)
    ("E01_todo", "E", r"\bTODO\b", 0),
    ("E02_fixme", "E", r"\bFIXME\b", 0),
    ("E03_tbd", "E", r"\bTBD\b", 0),
    ("E04_xxx", "E", r"\bXXX\b", 0),
    ("E05_lorem_ipsum", "E", r"\bLorem\s+ipsum\b", re.I),
    ("E06_bracket_placeholder", "E", r"\[(?:INSERT|PLACEHOLDER)\b", re.I),
)

# 98 compiled rules: tuple of (rule_id, category, compiled_pattern)
COPYRIGHT_RULES: tuple[tuple[str, str, re.Pattern[str]], ...] = tuple(
    (rule_id, category, re.compile(pattern, flags))
    for rule_id, category, pattern, flags in _RAW_COPYRIGHT_RULES
)

# Category B2 — 19 banned exact normalized unit titles (14 Flocabulary + 5 Ready for CAE)
BANNED_EXACT_UNIT_TITLES: frozenset[str] = frozenset(
    {
        # Flocabulary (14)
        "the storm",
        "superstitions",
        "too easy",
        "road trip",
        "the party",
        "i see both sides",
        "the great escape",
        "muhammad ali",
        "wild ride",
        "we're coming up",
        "it's alright",
        "transformation",
        "phobia",
        "friends",
        # Ready for CAE PPTX (5)
        "going places",
        "all in the mind",
        "feeling good",
        "the modern world",
        "house and home",
    }
)

BOOK_ASSIGNMENT_TITLE_LOCK_RE: re.Pattern[str] = re.compile(
    r"\b(?:Charlie\s+(?:and|&)\s+the\s+Chocolate\s+Factory|Willy\s+Wonka|Roald\s+Dahl|"
    r"Everything,\s*Everything|Nicola\s+Yoon|This\s+Is\s+Where\s+It\s+Ends|Marieke\s+Nijkamp|"
    r"Yuval\s+Noah\s+Harari|Homo\s+Deus)\b",
    re.IGNORECASE,
)

LEGACY_A2_FOOTER_RE: re.Pattern[str] = re.compile(
    r"Beoordeling\s+A2\s+Portfolio",
    re.IGNORECASE,
)

STUDENT_FORBIDDEN_CONFIDENTIAL_MARKERS: tuple[str, ...] = (
    r"\bVERTROUWELIJK\b",
    r"\bALLEEN\s+VOOR\s+DOCENTEN\b",
    r"\bCONFIDENTIAL\b",
    r"\bAntwoordsleutels?\b",
    r"\bAnswer\s+Keys?\b",
    r"\bLuistertranscript(?:en)?\b",
    r"\bListening\s+Transcripts?\b",
    r"\bAssessorinstructie\b",
    r"\bAssessornotitie\b",
    r"\bAssessor\s+Notes?\b",
    r"\bVoorbeeld-vervolgvragen\b",
    r"\bModelantwoord(?:en)?\b",
    r"\bModel\s+Answers?\b",
    r"Docenten-\s*&\s*(?:Antwoorden|Toets)map",
)

_CASE_SENSITIVE_CONFIDENTIAL_BANNERS: frozenset[str] = frozenset(
    {
        r"\bVERTROUWELIJK\b",
        r"\bALLEEN\s+VOOR\s+DOCENTEN\b",
        r"\bCONFIDENTIAL\b",
    }
)

_STUDENT_FORBIDDEN_CONFIDENTIAL_RES: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (
        pat,
        re.compile(pat, 0 if pat in _CASE_SENSITIVE_CONFIDENTIAL_BANNERS else re.IGNORECASE),
    )
    for pat in STUDENT_FORBIDDEN_CONFIDENTIAL_MARKERS
)

TEACHER_REQUIRED_CONFIDENTIAL_MARKERS: tuple[tuple[str, str], ...] = (
    ("confidential_banner", r"\b(?:VERTROUWELIJK|CONFIDENTIAL)\b"),
    ("answer_keys", r"\b(?:Antwoordsleutels?|Answer\s+Keys?)\b"),
    ("listening_transcripts", r"\b(?:Luistertranscript(?:en)?|Listening\s+Transcripts?|Transcripts?)\b"),
)

_TEACHER_REQUIRED_CONFIDENTIAL_RES: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (name, re.compile(pat, re.IGNORECASE))
    for name, pat in TEACHER_REQUIRED_CONFIDENTIAL_MARKERS
)

FORMATTING_DEFECT_PATTERNS: tuple[tuple[str, str], ...] = (
    ("raw_md_heading", r"(?:^|\n)\s*#{1,6}\s+"),
    ("raw_page_break", r'<div\s+class=["\']page-break["\']'),
    ("raw_html_tag", r"</?(?:div|br|p|span|table|tr|td|th|ul|ol|li|strong|em|h[1-6])\b[^>]*>"),
    ("raw_fenced_code", r"```"),
    ("raw_md_bold", r"\*\*[^*\n]+\*\*"),
    ("raw_md_link", r"\[[^\]]+\]\(https?://[^)]+\)"),
)

_FORMATTING_DEFECT_RES: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (name, re.compile(pat))
    for name, pat in FORMATTING_DEFECT_PATTERNS
)

# Disjoint calibrated function-word sets (explore_copyright §4.1)
NL_ONLY_WORDS: frozenset[str] = frozenset(
    {
        "het", "een", "voor", "naar", "niet", "zijn", "wordt", "worden", "deze", "maar",
        "ook", "bij", "uit", "aan", "heeft", "hebben", "kunnen", "moet", "moeten", "jouw",
        "jij", "wij", "zij", "geen", "alle", "welke", "wanneer", "omdat", "terwijl", "zonder",
        "tijdens", "tussen", "binnen", "naast", "vaak", "altijd", "alleen", "samen", "elke",
        "iedere", "opdracht", "opdrachten", "vaardigheden", "toets", "studenten", "docent",
        "uitleg", "oefening", "oefeningen", "antwoord", "antwoorden", "woordenschat",
        "grammatica", "luisteren", "lezen", "schrijven", "spreken", "beoordeling",
        "voldoende", "onvoldoende", "gebruikt", "schrijft", "spreekt", "begrijpt", "maakt",
        "vragen", "zinnen", "woorden", "tekst", "teksten", "voorbeeld", "voorbeelden",
        "onderdeel", "onderdelen", "minimaal", "bovendien", "daarom", "echter", "zoals",
        "waarin", "waarbij", "zodat", "indien", "slechts", "meestal",
    }
)

EN_ONLY_WORDS: frozenset[str] = frozenset(
    {
        "the", "and", "that", "with", "for", "are", "this", "from", "you", "your",
        "have", "has", "not", "but", "they", "their", "which", "would", "could", "should",
        "about", "there", "these", "those", "into", "more", "than", "when", "where", "what",
        "who", "how", "why", "been", "being", "were", "will", "can", "may", "might",
        "must", "each", "every", "some", "any", "many", "much", "most", "such", "other",
        "another", "between", "through", "during", "before", "after", "while", "because",
        "although", "however", "therefore", "question", "questions", "answer", "answers",
        "student", "students", "paragraph", "sentence", "sentences", "passage", "example",
        "choose", "complete", "write", "read", "listen", "explain", "describe",
    }
)

ACADEMIC_CONNECTORS: tuple[str, ...] = (
    "consequently",
    "furthermore",
    "nevertheless",
    "moreover",
    "therefore",
    "however",
    "whereas",
    "notwithstanding",
    "hence",
    "conversely",
    "due to",
    "in contrast",
)

# ---------------------------------------------------------------------------
# Content Loaders & Schema Helpers
# ---------------------------------------------------------------------------


def load_json(path: Path) -> Any:
    """Load and parse a UTF-8 JSON file."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"Expected JSON file does not exist: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def load_curriculum_meta(content_dir: Path = CONTENT_DIR) -> dict[str, Any]:
    """Load content/curriculum_meta.json."""
    return load_json(Path(content_dir) / "curriculum_meta.json")


def load_niveaumeting_config(content_dir: Path = CONTENT_DIR) -> dict[str, Any]:
    """Load content/niveaumeting/niveaumeting_config.json."""
    return load_json(Path(content_dir) / "niveaumeting" / "niveaumeting_config.json")


def discover_present_levels(content_dir: Path = CONTENT_DIR) -> list[str]:
    """Return present level IDs in canonical ('a2', 'b1', 'b2', 'c1') order."""
    base = Path(content_dir)
    present: list[str] = []
    for lvl in LEVEL_IDS:
        lvl_dir = base / lvl
        if (lvl_dir / "meta.json").is_file() or (lvl_dir / "level_data.json").is_file():
            present.append(lvl)
    return present


def load_level_data(level_id: str, content_dir: Path = CONTENT_DIR) -> dict[str, Any]:
    """Independently load and merge a level's 9 modular JSON files (or level_data.json fallback).

    Raises:
        ValueError: If `level_id` is invalid or duplicate top-level keys appear across modular files.
        FileNotFoundError: If the level is missing or a modular layout is incomplete.
    """
    if level_id not in LEVEL_IDS:
        raise ValueError(f"Unknown level_id {level_id!r}; expected one of {LEVEL_IDS}.")

    level_dir = Path(content_dir) / level_id
    present_modular = [fname for fname in LEVEL_MODULAR_FILES if (level_dir / fname).is_file()]

    if present_modular:
        missing = [fname for fname in LEVEL_MODULAR_FILES if fname not in present_modular]
        if missing:
            raise FileNotFoundError(
                f"Incomplete modular content for level '{level_id}' in {level_dir}: "
                f"missing required files: {', '.join(missing)}"
            )
        merged: dict[str, Any] = {}
        key_sources: dict[str, str] = {}
        for fname in LEVEL_MODULAR_FILES:
            part_path = level_dir / fname
            part_data = load_json(part_path)
            if not isinstance(part_data, dict):
                raise ValueError(f"Expected JSON object in {part_path}, got {type(part_data).__name__}.")
            for key, val in part_data.items():
                if key in merged:
                    raise ValueError(
                        f"Duplicate top-level key {key!r} in {part_path} "
                        f"(already defined in {level_dir / key_sources[key]})."
                    )
                merged[key] = val
                key_sources[key] = fname
        return merged

    fallback = level_dir / "level_data.json"
    if fallback.is_file():
        data = load_json(fallback)
        if not isinstance(data, dict):
            raise ValueError(f"Expected JSON object in {fallback}, got {type(data).__name__}.")
        return data

    raise FileNotFoundError(
        f"Level '{level_id}' content not found in {level_dir}. "
        f"Expected all 9 modular JSON files ({', '.join(LEVEL_MODULAR_FILES)}) or level_data.json."
    )


def validate_with_schema(data: Any, schema_path: Path) -> list[str]:
    """Validate JSON data against a JSON Schema file using jsonschema.validators.validator_for."""
    schema = load_json(schema_path)
    validator_cls = jsonschema.validators.validator_for(schema)
    validator_cls.check_schema(schema)
    validator = validator_cls(schema)
    errors = sorted(validator.iter_errors(data), key=lambda e: (list(e.absolute_path), e.message))
    formatted: list[str] = []
    for err in errors:
        loc = "/".join(str(part) for part in err.absolute_path) or "<root>"
        formatted.append(f"{loc}: {err.message}")
    return formatted


def _collect_question_list(
    items: Any,
    prefix: str,
    out: list[tuple[str, dict[str, Any]]],
) -> None:
    """Recursively collect question dicts from either flat question lists or exercise blocks."""
    if not isinstance(items, list):
        return
    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        if isinstance(item.get("questions"), list):
            _collect_question_list(item["questions"], f"{prefix}[{idx}].questions", out)
        elif "prompt" in item or item.get("type") in {"mcq", "true_false", "fill_blank", "short_answer"}:
            qid = item.get("id", f"idx_{idx}")
            out.append((f"{prefix}[{qid}]", item))


def collect_all_level_questions(level_data: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """Walk every exercise and assessment container in a level dict and return (location, question) pairs."""
    collected: list[tuple[str, dict[str, Any]]] = []

    for mod in level_data.get("modules") or []:
        if not isinstance(mod, dict):
            continue
        mid = mod.get("id", "module")
        _collect_question_list(mod.get("exercises"), f"modules[{mid}].exercises", collected)
        for lidx, lesson in enumerate(mod.get("lessons") or []):
            if isinstance(lesson, dict):
                _collect_question_list(
                    lesson.get("exercises"),
                    f"modules[{mid}].lessons[{lidx}].exercises",
                    collected,
                )
        assessment = mod.get("assessment")
        if isinstance(assessment, dict):
            _collect_question_list(
                assessment.get("questions"),
                f"modules[{mid}].assessment.questions",
                collected,
            )

    for vunit in level_data.get("vocabulary_units") or []:
        if isinstance(vunit, dict):
            vid = vunit.get("id", "vocab_unit")
            _collect_question_list(vunit.get("exercises"), f"vocabulary_units[{vid}].exercises", collected)

    for vtest in level_data.get("vocabulary_tests") or []:
        if isinstance(vtest, dict):
            tid = vtest.get("id", "vocab_test")
            _collect_question_list(vtest.get("questions"), f"vocabulary_tests[{tid}].questions", collected)

    for cmod in level_data.get("collocation_modules") or []:
        if not isinstance(cmod, dict):
            continue
        cid = cmod.get("id", "colloc_mod")
        _collect_question_list(cmod.get("exercises"), f"collocation_modules[{cid}].exercises", collected)
        for lidx, lesson in enumerate(cmod.get("lessons") or []):
            if isinstance(lesson, dict):
                _collect_question_list(
                    lesson.get("exercises"),
                    f"collocation_modules[{cid}].lessons[{lidx}].exercises",
                    collected,
                )
        ctest = cmod.get("test")
        if isinstance(ctest, dict):
            _collect_question_list(ctest.get("questions"), f"collocation_modules[{cid}].test.questions", collected)
        for tidx, extra_test in enumerate(cmod.get("tests") or []):
            if isinstance(extra_test, dict):
                _collect_question_list(
                    extra_test.get("questions"),
                    f"collocation_modules[{cid}].tests[{tidx}].questions",
                    collected,
                )

    for gunit in level_data.get("grammar_units") or []:
        if isinstance(gunit, dict):
            gid = gunit.get("id", "grammar_unit")
            _collect_question_list(gunit.get("exercises"), f"grammar_units[{gid}].exercises", collected)
            _collect_question_list(
                gunit.get("deepening_exercises"),
                f"grammar_units[{gid}].deepening_exercises",
                collected,
            )

    for gunit in level_data.get("grammar_enrichment_units") or []:
        if isinstance(gunit, dict):
            gid = gunit.get("id", "grammar_enrichment_unit")
            _collect_question_list(
                gunit.get("exercises"),
                f"grammar_enrichment_units[{gid}].exercises",
                collected,
            )
            _collect_question_list(
                gunit.get("deepening_exercises"),
                f"grammar_enrichment_units[{gid}].deepening_exercises",
                collected,
            )

    for gtest in level_data.get("grammar_tests") or []:
        if isinstance(gtest, dict):
            tid = gtest.get("id", "grammar_test")
            _collect_question_list(gtest.get("questions"), f"grammar_tests[{tid}].questions", collected)

    for eunit in level_data.get("erk_units") or []:
        if not isinstance(eunit, dict):
            continue
        eid = eunit.get("id", "erk_unit")
        for skill in ("reading", "listening", "use_of_english"):
            section = eunit.get(skill)
            if not isinstance(section, dict):
                continue
            _collect_question_list(section.get("questions"), f"erk_units[{eid}].{skill}.questions", collected)
            for pidx, passage in enumerate(section.get("passages") or []):
                if isinstance(passage, dict):
                    _collect_question_list(
                        passage.get("questions"),
                        f"erk_units[{eid}].{skill}.passages[{pidx}].questions",
                        collected,
                    )

    for subtest in level_data.get("erk_subtests") or []:
        if not isinstance(subtest, dict):
            continue
        sid = subtest.get("id", "erk_subtest")
        _collect_question_list(subtest.get("questions"), f"erk_subtests[{sid}].questions", collected)
        _collect_question_list(
            subtest.get("use_of_english_questions"),
            f"erk_subtests[{sid}].use_of_english_questions",
            collected,
        )
        for skill in ("reading", "listening", "use_of_english"):
            section = subtest.get(skill)
            if not isinstance(section, dict):
                continue
            _collect_question_list(section.get("questions"), f"erk_subtests[{sid}].{skill}.questions", collected)
            for pidx, passage in enumerate(section.get("passages") or []):
                if isinstance(passage, dict):
                    _collect_question_list(
                        passage.get("questions"),
                        f"erk_subtests[{sid}].{skill}.passages[{pidx}].questions",
                        collected,
                    )
            for tidx, track in enumerate(section.get("tracks") or []):
                if isinstance(track, dict):
                    _collect_question_list(
                        track.get("questions"),
                        f"erk_subtests[{sid}].{skill}.tracks[{tidx}].questions",
                        collected,
                    )

    final_test = level_data.get("final_test")
    if isinstance(final_test, dict):
        reading = final_test.get("reading")
        if isinstance(reading, dict):
            _collect_question_list(reading.get("questions"), "final_test.reading.questions", collected)
            for pidx, passage in enumerate(reading.get("passages") or []):
                if isinstance(passage, dict):
                    _collect_question_list(
                        passage.get("questions"),
                        f"final_test.reading.passages[{pidx}].questions",
                        collected,
                    )
        listening = final_test.get("listening")
        if isinstance(listening, dict):
            _collect_question_list(listening.get("questions"), "final_test.listening.questions", collected)
            for tidx, track in enumerate(listening.get("tracks") or []):
                if isinstance(track, dict):
                    _collect_question_list(
                        track.get("questions"),
                        f"final_test.listening.tracks[{tidx}].questions",
                        collected,
                    )

    return collected


# ---------------------------------------------------------------------------
# Artifact Inspectors (PDF, DOCX, MP3, Canvas IMSCC)
# ---------------------------------------------------------------------------


def inspect_pdf(path: Path) -> dict[str, Any]:
    """Inspect a PDF file using `pdfinfo` and `pdftotext`."""
    pdf_path = Path(path)
    if not pdf_path.is_file():
        raise FileNotFoundError(f"Expected PDF file does not exist: {pdf_path}")

    info_proc = subprocess.run(
        ["pdfinfo", str(pdf_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    if info_proc.returncode != 0:
        raise RuntimeError(
            f"pdfinfo failed (exit {info_proc.returncode}) for {pdf_path}: {info_proc.stderr.strip()}"
        )

    pages_match = re.search(r"^Pages:\s*(\d+)", info_proc.stdout, re.MULTILINE)
    if not pages_match:
        raise ValueError(f"Could not parse page count from pdfinfo output for {pdf_path}.")
    pages = int(pages_match.group(1))

    text_proc = subprocess.run(
        ["pdftotext", str(pdf_path), "-"],
        capture_output=True,
        text=True,
        check=False,
    )
    if text_proc.returncode != 0:
        raise RuntimeError(
            f"pdftotext failed (exit {text_proc.returncode}) for {pdf_path}: {text_proc.stderr.strip()}"
        )

    return {
        "path": pdf_path,
        "pages": pages,
        "text": text_proc.stdout,
        "size_bytes": pdf_path.stat().st_size,
        "pdfinfo_raw": info_proc.stdout,
    }


def _extract_docx_table_text(tables: list[Any]) -> list[str]:
    """Extract text from all cells in python-docx tables without duplicating merged cells.

    Retains live `cell._tc` lxml elements directly in `seen_tc` (never `id(cell._tc)`)
    so transient lxml proxy objects cannot be freed and have memory addresses reused
    across iterations. Also recurses into nested tables inside cells.
    """
    chunks: list[str] = []
    for table in tables:
        seen_tc: set[Any] = set()
        for row in table.rows:
            for cell in row.cells:
                tc = cell._tc
                if tc in seen_tc:
                    continue
                seen_tc.add(tc)
                cell_text = cell.text.strip()
                if cell_text:
                    chunks.append(cell_text)
                if cell.tables:
                    chunks.extend(_extract_docx_table_text(cell.tables))
    return chunks


def inspect_docx(path: Path) -> dict[str, Any]:
    """Inspect a DOCX file using python-docx, extracting full text and OOXML quality flags."""
    docx_path = Path(path)
    if not docx_path.is_file():
        raise FileNotFoundError(f"Expected DOCX file does not exist: {docx_path}")

    doc = docx.Document(str(docx_path))
    parts: list[str] = []

    for para in doc.paragraphs:
        if para.text:
            parts.append(para.text)
    parts.extend(_extract_docx_table_text(doc.tables))

    footer_xml_parts: list[str] = []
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
            for para in hf.paragraphs:
                if para.text:
                    parts.append(para.text)
            parts.extend(_extract_docx_table_text(hf.tables))
        for footer in (section.footer, section.first_page_footer, section.even_page_footer):
            if footer is not None:
                footer_xml_parts.append(footer._element.xml)

    body_el = doc.element.body
    has_tbl_header = bool(body_el.findall(f".//{qn('w:tblHeader')}"))
    has_cant_split = bool(body_el.findall(f".//{qn('w:cantSplit')}"))

    br_tag = qn("w:br")
    type_attr = qn("w:type")
    has_page_break = any(el.get(type_attr) == "page" for el in body_el.iter(br_tag))

    footer_xml = "\n".join(footer_xml_parts)
    has_page_number_fields = bool(
        re.search(r"\bPAGE\b", footer_xml) and re.search(r"\bNUMPAGES\b", footer_xml)
    )

    return {
        "path": docx_path,
        "text": "\n".join(parts),
        "paragraph_count": len(doc.paragraphs),
        "table_count": len(doc.tables),
        "has_tbl_header": has_tbl_header,
        "has_cant_split": has_cant_split,
        "has_page_break": has_page_break,
        "has_page_number_fields": has_page_number_fields,
        "size_bytes": docx_path.stat().st_size,
    }


def inspect_mp3(path: Path) -> dict[str, Any]:
    """Inspect an MP3 audio file using `ffprobe`."""
    mp3_path = Path(path)
    if not mp3_path.is_file():
        raise FileNotFoundError(f"Expected MP3 file does not exist: {mp3_path}")

    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration,bit_rate:stream=codec_name,channels,bit_rate",
            "-of",
            "json",
            str(mp3_path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"ffprobe failed (exit {proc.returncode}) for {mp3_path}: {proc.stderr.strip()}"
        )

    payload = json.loads(proc.stdout)
    streams = payload.get("streams") or []
    if not streams:
        raise ValueError(f"ffprobe found zero streams in {mp3_path}.")
    stream = streams[0]
    fmt = payload.get("format") or {}

    duration = float(fmt.get("duration", 0.0))
    codec_name = str(stream.get("codec_name", ""))
    channels = int(stream.get("channels", 0))
    raw_bit_rate = stream.get("bit_rate") or fmt.get("bit_rate") or 0
    bit_rate = int(float(raw_bit_rate))

    return {
        "path": mp3_path,
        "duration": duration,
        "codec_name": codec_name,
        "channels": channels,
        "bit_rate": bit_rate,
        "size_bytes": mp3_path.stat().st_size,
    }


class _WikiMetaParser(HTMLParser):
    """Minimal stdlib HTML parser extracting <meta name=... content=...> and <title>."""

    def __init__(self) -> None:
        super().__init__()
        self.meta: dict[str, str] = {}
        self.title: str = ""
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_l = tag.lower()
        if tag_l == "meta":
            attr_map = {k.lower(): (v or "") for k, v in attrs}
            name = attr_map.get("name", "").strip().lower()
            if name:
                self.meta[name] = attr_map.get("content", "").strip()
        elif tag_l == "title":
            self._in_title = True

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data


_FILEBASE_REF_RE = re.compile(r"\$IMS-CC-FILEBASE\$/([^\"'<\s]+)")


def _xml_child_text(parent: ET.Element, tag: str, ns: dict[str, str]) -> str | None:
    el = parent.find(tag, ns)
    if el is None or el.text is None:
        return None
    return el.text.strip()


def inspect_imscc(path: Path) -> dict[str, Any]:
    """Deeply inspect a Canvas Common Cartridge (.imscc) ZIP archive.

    Parses EVERY .xml entry with ElementTree, resolves manifest/module/rubric/assignment/
    QTI/wiki structures, extracts all `$IMS-CC-FILEBASE$/...` references, and collects
    all XML/HTML text entries for downstream copyright auditing.
    """
    imscc_path = Path(path)
    if not imscc_path.is_file():
        raise FileNotFoundError(f"Expected IMSCC archive does not exist: {imscc_path}")

    with zipfile.ZipFile(imscc_path, "r") as zf:
        files = zf.namelist()
        file_set = set(files)
        parsed_xml: dict[str, ET.Element] = {}
        text_entries: list[tuple[str, str]] = []
        audio_refs_seen: set[tuple[str, str]] = set()
        audio_refs: list[tuple[str, str]] = []

        for name in files:
            lower = name.lower()
            if lower.endswith(".xml"):
                raw_bytes = zf.read(name)
                raw_text = raw_bytes.decode("utf-8", errors="replace")
                try:
                    root = ET.fromstring(raw_bytes)
                except ET.ParseError as exc:
                    raise ValueError(f"Malformed XML in {imscc_path}::{name}: {exc}") from exc
                parsed_xml[name] = root
                text_entries.append((name, raw_text))
                unescaped = html.unescape(raw_text)
                for match in _FILEBASE_REF_RE.findall(unescaped):
                    pair = (name, match)
                    if pair not in audio_refs_seen:
                        audio_refs_seen.add(pair)
                        audio_refs.append(pair)
                for elem in root.iter():
                    if elem.text and "$IMS-CC-FILEBASE$/" in elem.text:
                        for match in _FILEBASE_REF_RE.findall(html.unescape(elem.text)):
                            pair = (name, match)
                            if pair not in audio_refs_seen:
                                audio_refs_seen.add(pair)
                                audio_refs.append(pair)
            elif lower.endswith((".html", ".htm")):
                raw_text = zf.read(name).decode("utf-8", errors="replace")
                text_entries.append((name, raw_text))
                unescaped = html.unescape(raw_text)
                for match in _FILEBASE_REF_RE.findall(unescaped):
                    pair = (name, match)
                    if pair not in audio_refs_seen:
                        audio_refs_seen.add(pair)
                        audio_refs.append(pair)

        # 1. imsmanifest.xml
        if "imsmanifest.xml" not in parsed_xml:
            raise ValueError(f"Missing required imsmanifest.xml in {imscc_path}")
        manifest_root = parsed_xml["imsmanifest.xml"]
        schema = _xml_child_text(manifest_root, "cp:metadata/cp:schema", NS_IMCCP) or ""
        schemaversion = _xml_child_text(manifest_root, "cp:metadata/cp:schemaversion", NS_IMCCP) or ""

        manifest_hrefs: list[str] = []
        resource_ids: set[str] = set()
        resources: dict[str, dict[str, Any]] = {}
        dependency_refs: list[str] = []

        for res in manifest_root.findall("cp:resources/cp:resource", NS_IMCCP):
            rid = (res.get("identifier") or "").strip()
            rtype = (res.get("type") or "").strip()
            rhref = (res.get("href") or "").strip()
            if rid:
                resource_ids.add(rid)
            if rhref:
                manifest_hrefs.append(rhref)
            res_files: list[str] = []
            for f_el in res.findall("cp:file", NS_IMCCP):
                href = (f_el.get("href") or "").strip()
                if href:
                    manifest_hrefs.append(href)
                    res_files.append(href)
            res_deps: list[str] = []
            for dep_el in res.findall("cp:dependency", NS_IMCCP):
                dep_ref = (dep_el.get("identifierref") or "").strip()
                if dep_ref:
                    dependency_refs.append(dep_ref)
                    res_deps.append(dep_ref)
            if rid:
                resources[rid] = {
                    "type": rtype,
                    "href": rhref,
                    "files": res_files,
                    "dependencies": res_deps,
                }

        org_identifierrefs: list[str] = []
        orgs_el = manifest_root.find("cp:organizations", NS_IMCCP)
        if orgs_el is not None:
            for item_el in orgs_el.iter():
                ref = (item_el.get("identifierref") or "").strip()
                if ref:
                    org_identifierrefs.append(ref)

        # 2. course_settings/module_meta.xml
        modules: list[dict[str, Any]] = []
        if "course_settings/module_meta.xml" in parsed_xml:
            mod_root = parsed_xml["course_settings/module_meta.xml"]
            for mod_el in mod_root.findall("cc:module", NS_CANVAS):
                mod_items: list[dict[str, Any]] = []
                for it_el in mod_el.findall("cc:items/cc:item", NS_CANVAS):
                    mod_items.append(
                        {
                            "identifier": (it_el.get("identifier") or "").strip(),
                            "content_type": _xml_child_text(it_el, "cc:content_type", NS_CANVAS) or "",
                            "title": _xml_child_text(it_el, "cc:title", NS_CANVAS) or "",
                            "workflow_state": _xml_child_text(it_el, "cc:workflow_state", NS_CANVAS) or "",
                            "identifierref": _xml_child_text(it_el, "cc:identifierref", NS_CANVAS) or "",
                            "position": _xml_child_text(it_el, "cc:position", NS_CANVAS) or "",
                        }
                    )
                modules.append(
                    {
                        "identifier": (mod_el.get("identifier") or "").strip(),
                        "title": _xml_child_text(mod_el, "cc:title", NS_CANVAS) or "",
                        "workflow_state": _xml_child_text(mod_el, "cc:workflow_state", NS_CANVAS) or "",
                        "position": _xml_child_text(mod_el, "cc:position", NS_CANVAS) or "",
                        "items": mod_items,
                    }
                )

        # 3. course_settings/rubrics.xml
        rubrics: list[dict[str, Any]] = []
        if "course_settings/rubrics.xml" in parsed_xml:
            rub_root = parsed_xml["course_settings/rubrics.xml"]
            for rub_el in rub_root.findall("cc:rubric", NS_CANVAS):
                criteria: list[dict[str, Any]] = []
                for crit_el in rub_el.findall("cc:criteria/cc:criterion", NS_CANVAS):
                    ratings: list[dict[str, Any]] = []
                    for rat_el in crit_el.findall("cc:ratings/cc:rating", NS_CANVAS):
                        ratings.append(
                            {
                                "id": _xml_child_text(rat_el, "cc:id", NS_CANVAS) or "",
                                "description": _xml_child_text(rat_el, "cc:description", NS_CANVAS) or "",
                                "long_description": _xml_child_text(rat_el, "cc:long_description", NS_CANVAS) or "",
                                "points": float(_xml_child_text(rat_el, "cc:points", NS_CANVAS) or 0.0),
                            }
                        )
                    criteria.append(
                        {
                            "criterion_id": _xml_child_text(crit_el, "cc:criterion_id", NS_CANVAS) or "",
                            "description": _xml_child_text(crit_el, "cc:description", NS_CANVAS) or "",
                            "points": float(_xml_child_text(crit_el, "cc:points", NS_CANVAS) or 0.0),
                            "ratings": ratings,
                        }
                    )
                rubrics.append(
                    {
                        "identifier": (rub_el.get("identifier") or "").strip(),
                        "title": _xml_child_text(rub_el, "cc:title", NS_CANVAS) or "",
                        "points_possible": float(_xml_child_text(rub_el, "cc:points_possible", NS_CANVAS) or 0.0),
                        "criteria": criteria,
                    }
                )

        # 4. assignments/*/assignment_settings.xml
        assignments: list[dict[str, Any]] = []
        for name, root in sorted(parsed_xml.items()):
            if name.startswith("assignments/") and name.endswith("/assignment_settings.xml"):
                assignments.append(
                    {
                        "path": name,
                        "identifier": (root.get("identifier") or "").strip(),
                        "title": _xml_child_text(root, "cc:title", NS_CANVAS) or "",
                        "points_possible": _xml_child_text(root, "cc:points_possible", NS_CANVAS),
                        "workflow_state": _xml_child_text(root, "cc:workflow_state", NS_CANVAS),
                        "rubric_identifierref": _xml_child_text(root, "cc:rubric_identifierref", NS_CANVAS),
                        "rubric_use_for_grading": _xml_child_text(root, "cc:rubric_use_for_grading", NS_CANVAS),
                    }
                )

        # 5. */assessment_meta.xml + corresponding QTI .xml
        assessments: list[dict[str, Any]] = []
        for meta_name, meta_root in sorted(parsed_xml.items()):
            if not meta_name.endswith("/assessment_meta.xml"):
                continue
            parent_dir = meta_name.rsplit("/", 1)[0]
            qti_candidates = sorted(
                k
                for k in parsed_xml
                if k.startswith(f"{parent_dir}/") and k != meta_name and k.endswith(".xml")
            )
            qti_path = qti_candidates[0] if qti_candidates else None
            qti_items: list[dict[str, Any]] = []
            if qti_path is not None:
                qti_root = parsed_xml[qti_path]
                for item_el in qti_root.findall(".//qti:item", NS_QTI):
                    qtype = ""
                    pts = ""
                    for meta_field in item_el.findall(".//qti:itemmetadata//qti:qtimetadatafield", NS_QTI):
                        lbl = _xml_child_text(meta_field, "qti:fieldlabel", NS_QTI) or ""
                        val = _xml_child_text(meta_field, "qti:fieldentry", NS_QTI) or ""
                        if lbl == "question_type":
                            qtype = val
                        elif lbl == "points_possible":
                            pts = val

                    prompt_parts = [
                        (m.text or "")
                        for m in item_el.findall("qti:presentation/qti:material/qti:mattext", NS_QTI)
                    ]
                    response_labels = [
                        (rl.get("ident") or "").strip()
                        for rl in item_el.findall(".//qti:render_choice/qti:response_label", NS_QTI)
                    ]
                    correct_idents = [
                        (ve.text or "").strip()
                        for ve in item_el.findall(".//qti:resprocessing//qti:varequal", NS_QTI)
                    ]
                    feedback_parts = [
                        (fb.text or "")
                        for fb in item_el.findall(".//qti:itemfeedback//qti:mattext", NS_QTI)
                    ]
                    qti_items.append(
                        {
                            "ident": (item_el.get("ident") or "").strip(),
                            "title": (item_el.get("title") or "").strip(),
                            "question_type": qtype,
                            "points_possible": pts,
                            "prompt_text": html.unescape("\n".join(prompt_parts)).strip(),
                            "response_labels": response_labels,
                            "correct_idents": correct_idents,
                            "feedback_text": html.unescape("\n".join(feedback_parts)).strip(),
                        }
                    )

            assessments.append(
                {
                    "identifier": (meta_root.get("identifier") or "").strip(),
                    "meta_path": meta_name,
                    "qti_path": qti_path,
                    "title": _xml_child_text(meta_root, "cc:title", NS_CANVAS) or "",
                    "quiz_type": _xml_child_text(meta_root, "cc:quiz_type", NS_CANVAS) or "",
                    "allowed_attempts": _xml_child_text(meta_root, "cc:allowed_attempts", NS_CANVAS),
                    "show_correct_answers": _xml_child_text(meta_root, "cc:show_correct_answers", NS_CANVAS),
                    "workflow_state": _xml_child_text(meta_root, "cc:workflow_state", NS_CANVAS),
                    "description": html.unescape(_xml_child_text(meta_root, "cc:description", NS_CANVAS) or ""),
                    "items": qti_items,
                }
            )

        # 6. wiki_content/*.html
        wiki_pages: list[dict[str, Any]] = []
        for name in sorted(files):
            if name.startswith("wiki_content/") and name.lower().endswith(".html"):
                raw_html = zf.read(name).decode("utf-8", errors="replace")
                parser = _WikiMetaParser()
                parser.feed(raw_html)
                wiki_pages.append(
                    {
                        "href": name,
                        "identifier": parser.meta.get("identifier", ""),
                        "meta_workflow_state": parser.meta.get("workflow_state"),
                        "title": parser.title.strip(),
                        "raw_html": raw_html,
                    }
                )

    return {
        "path": imscc_path,
        "size_bytes": imscc_path.stat().st_size,
        "files": files,
        "file_set": file_set,
        "schema": schema,
        "schemaversion": schemaversion,
        "manifest_hrefs": manifest_hrefs,
        "resource_ids": resource_ids,
        "resources": resources,
        "org_identifierrefs": org_identifierrefs,
        "dependency_refs": dependency_refs,
        "modules": modules,
        "rubrics": rubrics,
        "assignments": assignments,
        "assessments": assessments,
        "wiki_pages": wiki_pages,
        "audio_refs": audio_refs,
        "audio_ref_paths": sorted({rel for _, rel in audio_refs}),
        "text_entries": text_entries,
    }


# ---------------------------------------------------------------------------
# Compliance, Leakage & Instruction Language Scanners
# ---------------------------------------------------------------------------


def _snippet(text: str, start: int, end: int, radius: int = 40) -> str:
    lo = max(0, start - radius)
    hi = min(len(text), end + radius)
    return re.sub(r"\s+", " ", text[lo:hi]).strip()


def scan_text_for_copyright(text: str, source_label: str = "") -> list[str]:
    """Scan text against all 98 compiled copyright/contamination rules (Categories A, B1, C, D, E)."""
    hits: list[str] = []
    prefix = f"{source_label}: " if source_label else ""
    for rule_id, category, pattern in COPYRIGHT_RULES:
        match = pattern.search(text)
        if match:
            ctx = _snippet(text, match.start(), match.end())
            hits.append(f"{prefix}[{rule_id}/{category}] matched {match.group(0)!r} in {ctx!r}")
    return hits


def _normalize_unit_title(raw: str) -> str:
    """Normalize typographic apostrophes and internal whitespace for Category B2 title matching."""
    norm = raw.replace("\u2019", "'").replace("\u2018", "'").replace("\u2032", "'")
    return re.sub(r"\s+", " ", norm.strip().lower())


def scan_level_unit_titles(level_data: dict[str, Any]) -> list[str]:
    """Check scoped Category B2 banned titles against vocabulary_units, erk_units, and modules."""
    hits: list[str] = []
    lvl = level_data.get("level_id", "unknown")

    for idx, vunit in enumerate(level_data.get("vocabulary_units") or []):
        if isinstance(vunit, dict):
            theme = str(vunit.get("theme", "")).strip()
            if _normalize_unit_title(theme) in BANNED_EXACT_UNIT_TITLES:
                hits.append(f"{lvl}.vocabulary_units[{idx}].theme matched banned B2 title {theme!r}")

    for idx, eunit in enumerate(level_data.get("erk_units") or []):
        if isinstance(eunit, dict):
            for key in ("title", "theme"):
                val = str(eunit.get(key, "")).strip()
                if val and _normalize_unit_title(val) in BANNED_EXACT_UNIT_TITLES:
                    hits.append(f"{lvl}.erk_units[{idx}].{key} matched banned B2 title {val!r}")

    for idx, mod in enumerate(level_data.get("modules") or []):
        if isinstance(mod, dict):
            for key in ("name", "title"):
                val = str(mod.get(key, "")).strip()
                if val and _normalize_unit_title(val) in BANNED_EXACT_UNIT_TITLES:
                    hits.append(f"{lvl}.modules[{idx}].{key} matched banned B2 title {val!r}")

    return hits


def _iter_strings(obj: Any) -> Iterator[str]:
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, list):
        for item in obj:
            yield from _iter_strings(item)
    elif isinstance(obj, dict):
        for val in obj.values():
            yield from _iter_strings(val)


def scan_book_assignments_title_lock(level_data: dict[str, Any]) -> list[str]:
    """Ensure book_assignments[] remain 100% title-agnostic (zero hardcoded commercial novel titles)."""
    hits: list[str] = []
    lvl = level_data.get("level_id", "unknown")
    for idx, assignment in enumerate(level_data.get("book_assignments") or []):
        if not isinstance(assignment, dict):
            continue
        aid = assignment.get("id", f"idx_{idx}")
        for field in ("title", "student_instructions_md", "teacher_guide_md", "universal_questions"):
            if field not in assignment:
                continue
            for text in _iter_strings(assignment[field]):
                match = BOOK_ASSIGNMENT_TITLE_LOCK_RE.search(text)
                if match:
                    ctx = _snippet(text, match.start(), match.end())
                    hits.append(
                        f"{lvl}.book_assignments[{aid}].{field} violated title-lock: "
                        f"matched {match.group(0)!r} in {ctx!r}"
                    )
    return hits


def scan_student_confidentiality(text: str) -> list[str]:
    """Return all confidentiality marker violations found in student-facing text."""
    hits: list[str] = []
    for raw_pat, compiled in _STUDENT_FORBIDDEN_CONFIDENTIAL_RES:
        match = compiled.search(text)
        if match:
            ctx = _snippet(text, match.start(), match.end())
            hits.append(f"Confidential marker {match.group(0)!r} (pattern {raw_pat}) found in {ctx!r}")
    return hits


def scan_teacher_confidentiality(text: str) -> list[str]:
    """Return list of REQUIRED teacher confidentiality markers MISSING from teacher-facing text."""
    missing: list[str] = []
    for name, compiled in _TEACHER_REQUIRED_CONFIDENTIAL_RES:
        if not compiled.search(text):
            missing.append(f"Missing required teacher marker: {name} ({compiled.pattern})")
    return missing


def scan_formatting_defects(text: str) -> list[str]:
    """Scan rendered PDF/DOCX text for raw Markdown or HTML formatting artifacts."""
    hits: list[str] = []
    for name, compiled in _FORMATTING_DEFECT_RES:
        match = compiled.search(text)
        if match:
            ctx = _snippet(text, match.start(), match.end())
            hits.append(f"Formatting defect [{name}] matched {match.group(0)!r} in {ctx!r}")
    return hits


_WORD_TOKEN_RE = re.compile(r"[a-zà-ÿ]+")


def compute_nl_en_stats(text: str) -> dict[str, float | int]:
    """Compute calibrated NL vs EN function-word counts, ratios, and relative shares."""
    tokens = _WORD_TOKEN_RE.findall(text.lower())
    total_tokens = len(tokens)
    nl_hits = sum(1 for tok in tokens if tok in NL_ONLY_WORDS)
    en_hits = sum(1 for tok in tokens if tok in EN_ONLY_WORDS)
    denom = nl_hits + en_hits
    return {
        "total_tokens": total_tokens,
        "nl_hits": nl_hits,
        "en_hits": en_hits,
        "nl_ratio": (nl_hits / total_tokens) if total_tokens else 0.0,
        "en_ratio": (en_hits / total_tokens) if total_tokens else 0.0,
        "nl_share": (nl_hits / denom) if denom else 0.0,
        "en_share": (en_hits / denom) if denom else 0.0,
    }


def collect_level_student_en_text(level_data: dict[str, Any]) -> str:
    """Collect canonical student-facing English content fields from a merged level dict.

    Explicitly excludes `translation_nl`, `availability_note`, `teacher_*`,
    `curriculum_overview`, and `explanation_nl_md`.
    """
    chunks: list[str] = []

    for mod in level_data.get("modules") or []:
        if not isinstance(mod, dict):
            continue
        for lesson in mod.get("lessons") or []:
            if isinstance(lesson, dict) and isinstance(lesson.get("theory_md"), str):
                chunks.append(lesson["theory_md"])
        assessment = mod.get("assessment")
        if isinstance(assessment, dict) and isinstance(assessment.get("student_instructions_md"), str):
            chunks.append(assessment["student_instructions_md"])

    for gunit in level_data.get("grammar_units") or []:
        if isinstance(gunit, dict) and isinstance(gunit.get("explanation_en_md"), str):
            chunks.append(gunit["explanation_en_md"])

    for gunit in level_data.get("grammar_enrichment_units") or []:
        if isinstance(gunit, dict) and isinstance(gunit.get("explanation_en_md"), str):
            chunks.append(gunit["explanation_en_md"])

    for eunit in level_data.get("erk_units") or []:
        if not isinstance(eunit, dict):
            continue
        reading = eunit.get("reading")
        if isinstance(reading, dict):
            if isinstance(reading.get("text"), str):
                chunks.append(reading["text"])
            for passage in reading.get("passages") or []:
                if isinstance(passage, dict) and isinstance(passage.get("text"), str):
                    chunks.append(passage["text"])
        listening = eunit.get("listening")
        if isinstance(listening, dict) and isinstance(listening.get("instructions"), str):
            chunks.append(listening["instructions"])
        for prod_skill in ("speaking", "writing"):
            sec = eunit.get(prod_skill)
            if isinstance(sec, dict):
                for key in ("prompt_md", "prompt"):
                    if isinstance(sec.get(key), str):
                        chunks.append(sec[key])

    for book in level_data.get("book_assignments") or []:
        if isinstance(book, dict) and isinstance(book.get("student_instructions_md"), str):
            chunks.append(book["student_instructions_md"])

    final_test = level_data.get("final_test")
    if isinstance(final_test, dict):
        reading = final_test.get("reading")
        if isinstance(reading, dict):
            if isinstance(reading.get("instructions_student"), str):
                chunks.append(reading["instructions_student"])
            for passage in reading.get("passages") or []:
                if isinstance(passage, dict) and isinstance(passage.get("text"), str):
                    chunks.append(passage["text"])
        listening = final_test.get("listening")
        if isinstance(listening, dict) and isinstance(listening.get("instructions_student"), str):
            chunks.append(listening["instructions_student"])
        writing = final_test.get("writing")
        if isinstance(writing, dict):
            if isinstance(writing.get("scenario"), str):
                chunks.append(writing["scenario"])
            for req in writing.get("requirements") or []:
                if isinstance(req, str):
                    chunks.append(req)
        speaking = final_test.get("speaking")
        if isinstance(speaking, dict):
            pitch = speaking.get("part1_pitch")
            if isinstance(pitch, dict):
                if isinstance(pitch.get("instructions"), str):
                    chunks.append(pitch["instructions"])
                for card in pitch.get("cards") or []:
                    chunks.extend(_iter_strings(card))

    for track in level_data.get("listening_tracks") or []:
        if isinstance(track, dict):
            for turn in track.get("dialogue") or []:
                if isinstance(turn, dict) and isinstance(turn.get("text"), str):
                    chunks.append(turn["text"])

    return "\n".join(c for c in chunks if c)


def collect_level_rubric_text(level_data: dict[str, Any]) -> str:
    """Collect student-facing criterion and band descriptions across all rubrics in a level."""
    chunks: list[str] = []
    for rubric in level_data.get("rubrics") or []:
        if not isinstance(rubric, dict):
            continue
        for criterion in rubric.get("criteria") or []:
            if not isinstance(criterion, dict):
                continue
            for key in ("name", "description"):
                if isinstance(criterion.get(key), str):
                    chunks.append(criterion[key])
            for band in criterion.get("bands") or []:
                if isinstance(band, dict):
                    for key in ("label", "description"):
                        if isinstance(band.get(key), str):
                            chunks.append(band[key])
    return "\n".join(c for c in chunks if c)


def iter_scannable_repo_text_sources(
    include_dist: bool = True,
    include_app: bool = True,
) -> Iterator[tuple[str, str]]:
    """Yield `(source_label, text)` pairs for all scannable deliverables in the repository.

    Strictly excludes `PROJECT.md`, `TEST_INFRA.md`, `TEST_READY.md`, `.agents/**`,
    `tests/**`, `scripts/**`, `node_modules/`, and `.git/`.
    """
    for top_file in ("README.md", "LICENSE-CONTENT.md", "LICENSE-CODE.md"):
        fp = REPO_ROOT / top_file
        if fp.is_file():
            yield (top_file, fp.read_text(encoding="utf-8", errors="replace"))

    if CONTENT_DIR.is_dir():
        for path in sorted(CONTENT_DIR.rglob("*")):
            if path.is_file() and path.suffix.lower() in {".json", ".md"}:
                rel = str(path.relative_to(REPO_ROOT))
                yield (rel, path.read_text(encoding="utf-8", errors="replace"))

    if include_dist:
        if DIST_DOCS_DIR.is_dir():
            for path in sorted(DIST_DOCS_DIR.rglob("*")):
                if not path.is_file():
                    continue
                rel = str(path.relative_to(REPO_ROOT))
                suffix = path.suffix.lower()
                if suffix == ".pdf":
                    yield (rel, inspect_pdf(path)["text"])
                elif suffix == ".docx":
                    yield (rel, inspect_docx(path)["text"])

        if DIST_CANVAS_DIR.is_dir():
            for path in sorted(DIST_CANVAS_DIR.glob("*.imscc")):
                if not path.is_file():
                    continue
                rel = str(path.relative_to(REPO_ROOT))
                info = inspect_imscc(path)
                for entry_name, entry_text in info["text_entries"]:
                    yield (f"{rel}::{entry_name}", entry_text)

    if include_app:
        app_src = APP_DIR / "src"
        if app_src.is_dir():
            for path in sorted(app_src.rglob("*")):
                if "node_modules" in path.parts or not path.is_file():
                    continue
                if path.suffix.lower() in {".ts", ".tsx", ".js", ".jsx", ".json", ".css", ".html"}:
                    rel = str(path.relative_to(REPO_ROOT))
                    yield (rel, path.read_text(encoding="utf-8", errors="replace"))


# ---------------------------------------------------------------------------
# Playwright Environment & Ephemeral Preview Server Lifecycle
# ---------------------------------------------------------------------------


def ensure_playwright_env() -> None:
    """Ensure PLAYWRIGHT_BROWSERS_PATH resolves to /opt/ms-playwright when unset."""
    if not os.environ.get("PLAYWRIGHT_BROWSERS_PATH") and Path("/opt/ms-playwright").is_dir():
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = "/opt/ms-playwright"


def find_free_port() -> int:
    """Bind an ephemeral localhost TCP port and return its port number."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        return int(sock.getsockname()[1])


def _make_spa_handler(dist_root: Path) -> type[BaseHTTPRequestHandler]:
    """Create an HTTP request handler serving a static SPA with strict 404 for missing assets/audio."""
    resolved_root = dist_root.resolve()

    class SPAStaticHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def do_HEAD(self) -> None:  # noqa: N802
            self._serve(send_body=False)

        def do_GET(self) -> None:  # noqa: N802
            self._serve(send_body=True)

        def _serve(self, send_body: bool) -> None:
            parsed = urllib.parse.urlsplit(self.path)
            raw_rel = urllib.parse.unquote(parsed.path).lstrip("/")

            # Reject embedded NUL bytes and explicit directory traversal attempts
            if "\x00" in raw_rel or ".." in Path(raw_rel).parts:
                self._send_simple(404, b"Not Found")
                return

            try:
                candidate = (resolved_root / raw_rel).resolve()
            except (ValueError, OSError):
                self._send_simple(404, b"Not Found")
                return
            if not candidate.is_relative_to(resolved_root):
                self._send_simple(404, b"Not Found")
                return

            target: Path | None = None
            try:
                if raw_rel == "":
                    index_file = resolved_root / "index.html"
                    if index_file.is_file():
                        target = index_file
                elif candidate.is_file():
                    target = candidate
                elif candidate.is_dir() and (candidate / "index.html").is_file():
                    target = candidate / "index.html"
                else:
                    # Strict 404 on missing /audio/*, /assets/*, or any filename containing an extension
                    first_part = Path(raw_rel).parts[0] if raw_rel else ""
                    final_name = Path(raw_rel).name
                    if first_part in {"audio", "assets"} or "." in final_name:
                        self._send_simple(404, b"Not Found")
                        return
                    index_file = resolved_root / "index.html"
                    if index_file.is_file():
                        target = index_file

                if target is None or not target.is_file():
                    self._send_simple(404, b"Not Found")
                    return
            except OSError:
                self._send_simple(404, b"Not Found")
                return

            content_type, _ = mimetypes.guess_type(str(target))
            if not content_type:
                content_type = "application/octet-stream"
            if content_type.startswith(("text/", "application/javascript", "application/json")):
                content_type = f"{content_type}; charset=utf-8"

            data = target.read_bytes()
            total_len = len(data)
            range_header = self.headers.get("Range")

            if range_header and range_header.startswith("bytes="):
                spec = range_header[len("bytes=") :].split(",", 1)[0].strip()
                start_s, _, end_s = spec.partition("-")
                try:
                    start = int(start_s) if start_s else 0
                    end = int(end_s) if end_s else total_len - 1
                except ValueError:
                    self._send_simple(416, b"Range Not Satisfiable")
                    return
                if start < 0 or start >= total_len or end < start:
                    self._send_simple(416, b"Range Not Satisfiable")
                    return
                end = min(end, total_len - 1)
                chunk = data[start : end + 1]
                self.send_response(206)
                self.send_header("Content-Type", content_type)
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Range", f"bytes {start}-{end}/{total_len}")
                self.send_header("Content-Length", str(len(chunk)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                if send_body:
                    self.wfile.write(chunk)
                return

            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(total_len))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if send_body:
                self.wfile.write(data)

        def _send_simple(self, status: int, body: bytes) -> None:
            self.send_response(status)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

    return SPAStaticHandler


def _missing_webapp_message(dist_dir: Path) -> str:
    return (
        f"Webapp production bundle missing at {dist_dir / 'index.html'}.\n"
        "Build Milestone 3 first:\n"
        "  python3 scripts/build_webapp_data.py && npm --prefix app ci && npm --prefix app run build"
    )


class WebappPreviewServer:
    """Context manager managing an ephemeral localhost server for `app/dist/` or static fixtures.

    Supports both `vite preview` (when `app/node_modules/.bin/vite` exists and serving `app/dist/`
    with `mode != 'static'`) and an in-process Python `ThreadingHTTPServer` SPA server.
    """

    def __init__(
        self,
        dist_dir: Path = APP_DIST_DIR,
        app_dir: Path = APP_DIR,
        mode: str = "auto",
    ) -> None:
        self.dist_dir = Path(dist_dir)
        self.app_dir = Path(app_dir)
        self.mode = mode
        self.base_url: str | None = None
        self.active_mode: str | None = None
        self._proc: subprocess.Popen[str] | None = None
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._stopped = False

    def start(self) -> str:
        index_path = self.dist_dir / "index.html"
        if not index_path.is_file():
            raise AssertionError(_missing_webapp_message(self.dist_dir))

        effective_mode = self.mode
        if effective_mode == "auto":
            env_mode = os.environ.get("E2E_SERVER_MODE", "auto").strip().lower()
            if env_mode in {"static", "vite"}:
                effective_mode = env_mode

        vite_bin = self.app_dir / "node_modules" / ".bin" / "vite"
        use_vite = False
        if effective_mode == "vite":
            if not vite_bin.is_file():
                raise AssertionError(
                    f"Requested mode='vite' but Vite binary is missing at {vite_bin}. "
                    "Run `npm --prefix app ci` first."
                )
            use_vite = True
        elif effective_mode == "auto":
            use_vite = (
                vite_bin.is_file()
                and self.dist_dir.resolve() == (self.app_dir / "dist").resolve()
            )
        elif effective_mode != "static":
            raise ValueError(f"Unsupported WebappPreviewServer mode={self.mode!r}; expected 'auto', 'static', or 'vite'.")

        self._stopped = False
        if use_vite:
            self._start_vite(vite_bin)
        else:
            self._start_static()
        assert self.base_url is not None
        return self.base_url

    def _start_vite(self, vite_bin: Path) -> None:
        port = find_free_port()
        cmd = [
            str(vite_bin),
            "preview",
            "--port",
            str(port),
            "--strictPort",
            "--host",
            "127.0.0.1",
        ]
        self._proc = subprocess.Popen(
            cmd,
            cwd=str(self.app_dir),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
        atexit.register(self.stop)
        url = f"http://127.0.0.1:{port}"
        deadline = time.monotonic() + 15.0
        last_err: Exception | None = None
        while time.monotonic() < deadline:
            if self._proc.poll() is not None:
                rc = self._proc.returncode
                stdout, stderr = self._proc.communicate(timeout=2)
                self.stop()
                raise RuntimeError(
                    f"vite preview exited prematurely (rc={rc}).\n"
                    f"stdout: {stdout.strip()}\nstderr: {stderr.strip()}"
                )
            try:
                with urllib.request.urlopen(url, timeout=1.0) as resp:
                    if 200 <= resp.status < 400:
                        self.base_url = url
                        self.active_mode = "vite"
                        return
            except Exception as exc:  # noqa: BLE001
                last_err = exc
                time.sleep(0.1)

        self.stop()
        raise RuntimeError(f"Timed out waiting for vite preview on {url}: {last_err}")

    def _start_static(self) -> None:
        handler_cls = _make_spa_handler(self.dist_dir)

        class _ReusableThreadingServer(ThreadingHTTPServer):
            allow_reuse_address = True
            daemon_threads = True

        self._httpd = _ReusableThreadingServer(("127.0.0.1", 0), handler_cls)
        port = self._httpd.server_address[1]
        self._thread = threading.Thread(
            target=self._httpd.serve_forever,
            kwargs={"poll_interval": 0.05},
            daemon=True,
            name=f"e2e-spa-server-{port}",
        )
        self._thread.start()
        atexit.register(self.stop)
        self.base_url = f"http://127.0.0.1:{port}"
        self.active_mode = "static"

    def stop(self) -> None:
        if self._stopped:
            return
        self._stopped = True
        try:
            atexit.unregister(self.stop)
        except Exception:  # noqa: BLE001
            pass

        if self._proc is not None:
            proc = self._proc
            self._proc = None
            try:
                if proc.poll() is None:
                    try:
                        pgid = os.getpgid(proc.pid)
                        os.killpg(pgid, signal.SIGTERM)
                    except (ProcessLookupError, OSError):
                        proc.terminate()
                    try:
                        proc.wait(timeout=3.0)
                    except subprocess.TimeoutExpired:
                        try:
                            pgid = os.getpgid(proc.pid)
                            os.killpg(pgid, signal.SIGKILL)
                        except (ProcessLookupError, OSError):
                            proc.kill()
                        proc.wait(timeout=2.0)
            except (ProcessLookupError, OSError):
                pass
            finally:
                for stream in (proc.stdout, proc.stderr):
                    if stream is not None:
                        try:
                            stream.close()
                        except Exception:  # noqa: BLE001
                            pass

        if self._httpd is not None:
            httpd = self._httpd
            self._httpd = None
            try:
                httpd.shutdown()
            finally:
                httpd.server_close()

        if self._thread is not None:
            thread = self._thread
            self._thread = None
            thread.join(timeout=3.0)

        self.base_url = None

    def __enter__(self) -> str:
        return self.start()

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.stop()


class WebappTestCase(unittest.TestCase):
    """Base TestCase for Playwright Chromium opaque-box tests against the built Niveaugroepen Tool.

    - Reuses one server + headless Chromium browser per test class.
    - Isolates every test method in a fresh BrowserContext (clean localStorage & downloads).
    - Captures console.error and uncaught pageerror events.
    - When `app/dist/index.html` is absent (e.g. before Milestone 3), fails each test method
      cleanly with actionable build instructions instead of skipping or crashing `setUpClass`.
    """

    dist_dir: Path = APP_DIST_DIR
    app_dir: Path = APP_DIR
    server_mode: str = "auto"
    fail_on_page_errors: bool = True
    fail_on_console_errors: bool = True

    _server: WebappPreviewServer | None = None
    _base_url: str | None = None
    _playwright: Any = None
    _browser: Any = None
    _webapp_unavailable_msg: str | None = None

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls._server = None
        cls._base_url = None
        cls._playwright = None
        cls._browser = None
        cls._webapp_unavailable_msg = None

        if not (cls.dist_dir / "index.html").is_file():
            cls._webapp_unavailable_msg = _missing_webapp_message(cls.dist_dir)
            return

        ensure_playwright_env()
        try:
            cls._server = WebappPreviewServer(
                dist_dir=cls.dist_dir,
                app_dir=cls.app_dir,
                mode=cls.server_mode,
            )
            cls._base_url = cls._server.start()
            cls._playwright = sync_playwright().start()
            cls._browser = cls._playwright.chromium.launch(headless=True)
        except Exception:
            cls._teardown_resources()
            raise

    @classmethod
    def _teardown_resources(cls) -> None:
        try:
            if cls._browser is not None:
                cls._browser.close()
        finally:
            cls._browser = None
            try:
                if cls._playwright is not None:
                    cls._playwright.stop()
            finally:
                cls._playwright = None
                if cls._server is not None:
                    cls._server.stop()
                cls._server = None
                cls._base_url = None

    @classmethod
    def tearDownClass(cls) -> None:
        try:
            cls._teardown_resources()
        finally:
            super().tearDownClass()

    def setUp(self) -> None:
        super().setUp()
        self.context: Any = None
        self.page: Any = None
        self.console_errors: list[str] = []
        self.page_errors: list[str] = []
        self.fail_on_page_errors: bool = type(self).fail_on_page_errors
        self.fail_on_console_errors: bool = type(self).fail_on_console_errors
        self._browser_error_check_raised: bool = False

        if self._webapp_unavailable_msg is not None:
            self.fail(self._webapp_unavailable_msg)

        assert self._browser is not None
        assert self._base_url is not None
        self.context = self._browser.new_context(
            accept_downloads=True,
            viewport={"width": 1280, "height": 800},
        )
        try:
            self.context.set_default_timeout(10_000)
            self.page = self.context.new_page()
            self.page.on(
                "console",
                lambda msg: self.console_errors.append(msg.text) if msg.type == "error" else None,
            )
            self.page.on("pageerror", lambda exc: self.page_errors.append(str(exc)))
            self.page.goto(self._base_url, wait_until="networkidle")
        except BaseException:
            try:
                self.context.close()
            finally:
                self.context = None
                self.page = None
            raise

    def tearDown(self) -> None:
        try:
            if self.context is not None:
                self.context.close()
        finally:
            self.context = None
            self.page = None
            super().tearDown()

        if not self._browser_error_check_raised:
            unasserted_page = list(self.page_errors) if self.fail_on_page_errors else []
            unasserted_console = list(self.console_errors) if self.fail_on_console_errors else []
            if unasserted_page or unasserted_console:
                self.fail(
                    "Unexpected browser runtime errors detected during test teardown:\n"
                    f"  console.error: {unasserted_console}\n"
                    f"  pageerror: {unasserted_page}"
                )

    @property
    def base_url(self) -> str:
        assert self._base_url is not None
        return self._base_url

    def assert_no_browser_errors(self) -> None:
        """Fail if any browser console.error or uncaught pageerror occurred."""
        if self.console_errors or self.page_errors:
            self._browser_error_check_raised = True
            self.fail(
                "Unexpected browser runtime errors detected:\n"
                f"  console.error: {self.console_errors}\n"
                f"  pageerror: {self.page_errors}"
            )

    def navigate_to(self, testid: str) -> None:
        """Click a navigation control identified by its canonical data-testid."""
        ctrl = self.page.get_by_test_id(testid)
        ctrl.wait_for(state="visible")
        ctrl.click()

    def switch_role(self, role: str) -> None:
        """Switch UI perspective ('Docent' | 'Student' | 'SLB') via `role-switcher`."""
        switcher = self.page.get_by_test_id("role-switcher")
        switcher.wait_for(state="visible")
        tag = switcher.evaluate("el => el.tagName.toUpperCase()")
        if tag == "SELECT":
            self.select_dropdown_matching(switcher, rf"^\s*{re.escape(role)}\b|\b{re.escape(role)}\b")
            return
        nested_select = switcher.locator("select")
        if nested_select.count() > 0:
            self.select_dropdown_matching(
                nested_select.first,
                rf"^\s*{re.escape(role)}\b|\b{re.escape(role)}\b",
            )
            return
        target = switcher.locator("button, [role='tab'], [role='radio'], label").filter(
            has_text=re.compile(rf"\b{re.escape(role)}\b", re.IGNORECASE)
        )
        if target.count() == 0:
            self.fail(f"Could not find role option {role!r} inside [data-testid='role-switcher'].")
        target.first.click()

    def get_storage_state(self) -> dict[str, Any] | None:
        """Read and JSON-parse `window.localStorage[LOCAL_STORAGE_KEY]`."""
        raw = self.page.evaluate("(k) => window.localStorage.getItem(k)", LOCAL_STORAGE_KEY)
        if raw is None:
            return None
        return json.loads(raw)

    def set_storage_state(self, payload: dict[str, Any] | str | None, reload: bool = True) -> None:
        """Write JSON (or raw string for corruption testing) into `LOCAL_STORAGE_KEY` and optionally reload."""
        if payload is None:
            self.page.evaluate("(k) => window.localStorage.removeItem(k)", LOCAL_STORAGE_KEY)
        else:
            serialized = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
            self.page.evaluate(
                "([k, v]) => window.localStorage.setItem(k, v)",
                [LOCAL_STORAGE_KEY, serialized],
            )
        if reload:
            self.page.reload(wait_until="networkidle")

    # Aliases matching TEST_INFRA.md §3.3
    get_local_storage_state = get_storage_state
    set_local_storage_state = set_storage_state

    def select_dropdown_matching(self, locator: Any, pattern: str | re.Pattern[str]) -> str:
        """Select the first `<option>` whose value or label matches `pattern`."""
        regex = re.compile(pattern, re.IGNORECASE) if isinstance(pattern, str) else pattern
        tag = locator.evaluate("el => el.tagName.toUpperCase()")
        select_el = locator if tag == "SELECT" else locator.locator("select").first
        options = select_el.evaluate(
            "el => Array.from(el.options).map(o => ({value: o.value, label: (o.textContent || '').trim()}))"
        )
        for opt in options:
            if regex.search(opt["value"]) or regex.search(opt["label"]):
                select_el.select_option(value=opt["value"])
                return str(opt["value"])
        self.fail(
            f"No <option> matched pattern {regex.pattern!r}. Available options: {options}"
        )

    def fill_number_control(self, locator: Any, value: int | float | str | None) -> None:
        """Fill a numeric `<input>` whether `locator` targets the input directly or a wrapper element."""
        tag = locator.evaluate("el => el.tagName.toUpperCase()")
        inp = locator if tag == "INPUT" else locator.locator("input").first
        text_val = "" if value is None else str(value)
        inp.fill(text_val)
        inp.dispatch_event("change")
        inp.blur()

    def fill_placement_row_scores(
        self,
        row_locator: Any,
        reading: int | float | str | None,
        listening: int | float | str | None,
        writing: int | float | str | None,
        speaking: int | float | str | None,
    ) -> None:
        """Fill the 4 placement skill inputs in a placement row (reading, listening, writing, speaking)."""
        skill_values: list[tuple[str, str, int | float | str | None]] = [
            ("reading", r"lezen|reading", reading),
            ("listening", r"luisteren|listening", listening),
            ("writing", r"schrijven|writing", writing),
            ("speaking", r"spreken|speaking", speaking),
        ]

        # Inspect all inputs in the row via DOM metadata to match semantically first.
        input_meta: list[dict[str, Any]] = row_locator.evaluate(
            """row => {
                const inputs = Array.from(row.querySelectorAll('input'));
                return inputs.map((el, idx) => {
                    let labelText = '';
                    if (el.id) {
                        const lbl = row.querySelector(`label[for="${CSS.escape(el.id)}"]`);
                        if (lbl) labelText = lbl.textContent || '';
                    }
                    if (!labelText) {
                        const parentLbl = el.closest('label');
                        if (parentLbl) labelText = parentLbl.textContent || '';
                    }
                    return {
                        idx,
                        type: (el.type || 'text').toLowerCase(),
                        name: el.name || '',
                        aria: el.getAttribute('aria-label') || '',
                        placeholder: el.placeholder || '',
                        testid: el.getAttribute('data-testid') || '',
                        label: labelText,
                    };
                });
            }"""
        )

        matched_indices: dict[str, int] = {}
        for skill_key, pat, _ in skill_values:
            rx = re.compile(pat, re.IGNORECASE)
            for meta in input_meta:
                if meta["type"] in {"checkbox", "radio", "file", "hidden", "button", "submit"}:
                    continue
                haystack = " ".join(
                    [meta["testid"], meta["aria"], meta["name"], meta["placeholder"], meta["label"]]
                )
                if rx.search(haystack) and meta["idx"] not in matched_indices.values():
                    matched_indices[skill_key] = meta["idx"]
                    break

        all_inputs = row_locator.locator("input")
        if len(matched_indices) == 4:
            for skill_key, _, val in skill_values:
                self.fill_number_control(all_inputs.nth(matched_indices[skill_key]), val)
            return

        # Fallback: locate the 4 numeric inputs in canonical placement order (R, L, W, S).
        numeric_indices = [
            m["idx"]
            for m in input_meta
            if m["type"] in {"number", "tel"}
            or (
                m["type"] == "text"
                and not re.search(r"naam|name|student|notitie|note|override", " ".join([m["name"], m["aria"], m["placeholder"], m["testid"]]), re.I)
            )
        ]
        if len(numeric_indices) < 4:
            self.fail(
                f"Could not locate 4 skill score inputs inside placement row. Observed inputs: {input_meta}"
            )
        for (_, _, val), inp_idx in zip(skill_values, numeric_indices[:4]):
            self.fill_number_control(all_inputs.nth(inp_idx), val)

    set_placement_row_scores = fill_placement_row_scores

    def download_and_read_bytes(self, trigger_locator: Any) -> tuple[str, bytes]:
        """Trigger a browser file download, capture it cleanly, and return `(filename, bytes)`."""
        with self.page.expect_download() as download_info:
            trigger_locator.click()
        download = download_info.value
        filename = download.suggested_filename
        with tempfile.TemporaryDirectory(prefix="e2e_dl_") as tmpdir:
            dest = Path(tmpdir) / (filename or "download.bin")
            download.save_as(str(dest))
            return filename, dest.read_bytes()

    def expect_print_view_clean(self) -> None:
        """Emulate `@media print`, verify printable DOM renders cleanly, and restore screen media."""
        self.page.emulate_media(media="print")
        try:
            is_print = self.page.evaluate("() => window.matchMedia('print').matches")
            self.assertTrue(is_print, "Expected window.matchMedia('print').matches to be True.")
            body_text = self.page.evaluate("() => (document.body.innerText || '').trim()")
            self.assertGreater(len(body_text), 20, "Print view rendered empty or near-empty body text.")
            self.assert_no_browser_errors()
        finally:
            self.page.emulate_media(media="screen")

"""Tier 2 Opaque-Box E2E Tests — Boundary, Corner Cases, Security & Compliance.

Covers ALL 16 Edge Cases (`explore_contracts §5` / `survey_specs_2 §4`), plus:
1. Placement & Progression Boundaries in Playwright Chromium (Edge Cases #1–#5 & #9).
2. Non-Uniform Portfolio Rules, Weighted B2 Rubrics & C1 Oral Defence Gate (Edge Cases #6–#8).
3. Dutch Excel CSV I/O, `localStorage` Corruption & Dynamic Level Resilience (Edge Cases #10 & #16).
4. DOCX/PDF Formatting & OOXML Quality, Audio Spec & Canvas `.imscc` Security (Edge Cases #11–#13).
5. Confidentiality Anti-Leakage & Client Bundle / HTTP 404 Audio Security (Edge Case #14).
6. 98-Rule Copyright Blocklist, Category B2 Unit-Title Bans, Book Title-Lock Guard,
   Per-Level Instruction Languages, Orwell EU Public Domain (Edge Case #15) & Repo Hygiene.

Strictly opaque-box:
- ZERO imports from `scripts/` or `app/src/`.
- ZERO skips (`@unittest.skip*`, `skipTest`) or dummy assertions.
- Missing M2–M6 deliverables fail with clean, actionable `AssertionError` messages.
"""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any
import unittest
import urllib.error
import urllib.request
import zipfile

from tests.e2e import helpers

# ---------------------------------------------------------------------------
# Local Opaque-Box Helpers (Clean Actionable Failures, Zero scripts/ Imports)
# ---------------------------------------------------------------------------

_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_SANITIZED_IDENT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
_NEG_RATE_RE = re.compile(r"^-(\d+)%$")

_PASS_WORDS_RE = re.compile(
    r"\b(?:behaald|geslaagd|voldoende|passed|compleet|completed)\b",
    re.IGNORECASE,
)
_FAIL_WORDS_RE = re.compile(
    r"\b(?:niet\s+behaald|onvoldoende|geblokkeerd|not\s+passed|failed|"
    r"in\s+afwachting|openstaand|verdediging\s+vereist|oral\s+defence\s+required|"
    r"afgewezen|niet\s+voldaan)\b",
    re.IGNORECASE,
)
_BORDERLINE_RE = re.compile(
    r"\bgrens(?:score|geval)?\b|\bborderline\b|68\s*[–-]\s*69|48\s*[–-]\s*49",
    re.IGNORECASE,
)
_SKEWED_RE = re.compile(
    r"\bscheef\s+profiel\b|\bskewed(?:\s+profile)?\b|\bspreiding\b|\bgroot\s+verschil\b",
    re.IGNORECASE,
)
_INCOMPLETE_RE = re.compile(
    r"\bincompleet\b|\bonvolledig\b|\bincomplete\b|\b2\s*/\s*4\b|\bniet\s+alle\s+(?:4|vier)\b",
    re.IGNORECASE,
)
_FLOOR_40_RE = re.compile(
    r"40\s*%|ondergrens|compensatie|minimaal\s+40|minimum\s+40|floor",
    re.IGNORECASE,
)
_TEN_WEEKS_RE = re.compile(
    r"10\s*weken|minimaal\s+10|[89]\s*/\s*10|tien\s+weken|10\s*weeks",
    re.IGNORECASE,
)
_FOUR_ATTEMPTS_RE = re.compile(
    r"max\.?\s*4|4\s+poging|vier\s+poging|overleg|slb|uitzondering|4\s+attempts|escalation",
    re.IGNORECASE,
)
_EU_JURISDICTION_RE = re.compile(
    r"\bEU\b|European\s+Union|Europese\s+Unie",
    re.IGNORECASE,
)
_GUTENBERG_URL_RE = re.compile(
    r"(?:https?://)?(?:www\.)?gutenberg\.org",
    re.IGNORECASE,
)


def _normalize_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _require_file(case: unittest.TestCase, path: Path, hint: str) -> Path:
    if not path.is_file():
        case.fail(f"Required artifact missing at {path.relative_to(helpers.REPO_ROOT) if path.is_relative_to(helpers.REPO_ROOT) else path}.\n{hint}")
    return path


def _require_json(case: unittest.TestCase, path: Path, hint: str) -> Any:
    _require_file(case, path, hint)
    try:
        return helpers.load_json(path)
    except (FileNotFoundError, json.JSONDecodeError, OSError) as exc:
        case.fail(f"Failed to load valid JSON from {path}: {exc}\n{hint}")


def _require_level_data(case: unittest.TestCase, level_id: str) -> dict[str, Any]:
    try:
        return helpers.load_level_data(level_id)
    except (FileNotFoundError, ValueError, json.JSONDecodeError, OSError) as exc:
        case.fail(
            f"Level '{level_id}' content missing or invalid: {exc}\n"
            f"Author the 9 modular JSON files under content/{level_id}/ first."
        )


def _require_pdf(case: unittest.TestCase, path: Path, hint: str) -> dict[str, Any]:
    _require_file(case, path, hint)
    try:
        return helpers.inspect_pdf(path)
    except (FileNotFoundError, RuntimeError, ValueError, OSError) as exc:
        case.fail(f"PDF inspection failed for {path}: {exc}")


def _require_docx(case: unittest.TestCase, path: Path, hint: str) -> dict[str, Any]:
    _require_file(case, path, hint)
    try:
        return helpers.inspect_docx(path)
    except Exception as exc:  # noqa: BLE001
        case.fail(f"DOCX inspection failed for {path}: {exc}")


def _require_mp3(case: unittest.TestCase, path: Path, hint: str) -> dict[str, Any]:
    _require_file(case, path, hint)
    try:
        return helpers.inspect_mp3(path)
    except (FileNotFoundError, RuntimeError, ValueError, json.JSONDecodeError, OSError) as exc:
        case.fail(f"MP3 inspection failed for {path}: {exc}")


def _require_imscc(case: unittest.TestCase, level_key: str) -> dict[str, Any]:
    filename = helpers.CANONICAL_IMSCC_BY_LEVEL[level_key]
    imscc_path = helpers.DIST_CANVAS_DIR / filename
    _require_file(
        case,
        imscc_path,
        f"Build Canvas cartridge for '{level_key}' via: python3 scripts/build_canvas.py --only {level_key}",
    )
    try:
        return helpers.inspect_imscc(imscc_path)
    except (FileNotFoundError, ValueError, zipfile.BadZipFile, OSError) as exc:
        case.fail(f"Canvas IMSCC inspection failed for {imscc_path}: {exc}")


def _collect_question_dicts(container: Any) -> list[dict[str, Any]]:
    """Collect question dictionaries from flat lists or nested exercise blocks."""
    out: list[dict[str, Any]] = []
    if not isinstance(container, list):
        return out
    for item in container:
        if not isinstance(item, dict):
            continue
        if isinstance(item.get("questions"), list):
            out.extend(_collect_question_dicts(item["questions"]))
        elif "prompt" in item:
            out.append(item)
    return out


def _collect_summative_questions(level_data: dict[str, Any]) -> list[dict[str, Any]]:
    """Collect all confidential summative test questions across a level."""
    questions: list[dict[str, Any]] = []
    for vtest in level_data.get("vocabulary_tests") or []:
        if isinstance(vtest, dict):
            questions.extend(_collect_question_dicts(vtest.get("questions")))
    for gtest in level_data.get("grammar_tests") or []:
        if isinstance(gtest, dict):
            questions.extend(_collect_question_dicts(gtest.get("questions")))
    for cmod in level_data.get("collocation_modules") or []:
        if isinstance(cmod, dict):
            ctest = cmod.get("test")
            if isinstance(ctest, dict):
                questions.extend(_collect_question_dicts(ctest.get("questions")))
            for extra in cmod.get("tests") or []:
                if isinstance(extra, dict):
                    questions.extend(_collect_question_dicts(extra.get("questions")))
    for subtest in level_data.get("erk_subtests") or []:
        if not isinstance(subtest, dict):
            continue
        reading = subtest.get("reading")
        if isinstance(reading, dict):
            for passage in reading.get("passages") or []:
                if isinstance(passage, dict):
                    questions.extend(_collect_question_dicts(passage.get("questions")))
        listening = subtest.get("listening")
        if isinstance(listening, dict):
            questions.extend(_collect_question_dicts(listening.get("questions")))
        questions.extend(_collect_question_dicts(subtest.get("use_of_english_questions")))
    final_test = level_data.get("final_test")
    if isinstance(final_test, dict):
        reading = final_test.get("reading")
        if isinstance(reading, dict):
            for passage in reading.get("passages") or []:
                if isinstance(passage, dict):
                    questions.extend(_collect_question_dicts(passage.get("questions")))
        listening = final_test.get("listening")
        if isinstance(listening, dict):
            questions.extend(_collect_question_dicts(listening.get("questions")))
    return questions


def _collect_final_test_questions(level_data: dict[str, Any]) -> list[dict[str, Any]]:
    questions: list[dict[str, Any]] = []
    final_test = level_data.get("final_test")
    if not isinstance(final_test, dict):
        return questions
    reading = final_test.get("reading")
    if isinstance(reading, dict):
        for passage in reading.get("passages") or []:
            if isinstance(passage, dict):
                questions.extend(_collect_question_dicts(passage.get("questions")))
    listening = final_test.get("listening")
    if isinstance(listening, dict):
        questions.extend(_collect_question_dicts(listening.get("questions")))
    return questions


def _contains_forbidden_key_recursive(obj: Any, forbidden_keys: set[str], path: str = "$") -> list[str]:
    hits: list[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            child_path = f"{path}.{k}"
            if k in forbidden_keys:
                hits.append(child_path)
            hits.extend(_contains_forbidden_key_recursive(v, forbidden_keys, child_path))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            hits.extend(_contains_forbidden_key_recursive(item, forbidden_keys, f"{path}[{idx}]"))
    return hits


def _extract_manifest_hashes(manifest_obj: Any) -> dict[str, str]:
    """Extract track/filename -> sha256 mapping from canonical `.audio_manifest.json` layouts."""
    if not isinstance(manifest_obj, dict):
        return {}
    source = manifest_obj.get("tracks") if isinstance(manifest_obj.get("tracks"), dict) else manifest_obj
    out: dict[str, str] = {}
    for key, val in source.items():
        if isinstance(val, str):
            out[str(key)] = val.strip()
        elif isinstance(val, dict):
            for hkey in ("sha256", "hash", "digest", "content_hash"):
                hval = val.get(hkey)
                if isinstance(hval, str):
                    out[str(key)] = hval.strip()
                    break
    return out


# ---------------------------------------------------------------------------
# Shared Playwright Semantic Helpers for Tier 2 Webapp Boundary Tests
# ---------------------------------------------------------------------------


class _Tier2WebappBase(helpers.WebappTestCase):
    """Semantic opaque-box UI interaction helpers anchored strictly to the 29 `data-testid` hooks."""

    def _select_placement_track(self, track_id: str) -> None:
        ctrl = self.page.get_by_test_id("placement-track-select")
        ctrl.wait_for(state="visible")
        tag = ctrl.evaluate("el => el.tagName.toUpperCase()")
        if tag == "SELECT" or ctrl.locator("select").count() > 0:
            self.select_dropdown_matching(ctrl, track_id)
            return
        pat = r"regulier|b1" if track_id == "regulier_b1" else r"hoog|tweetalig|b2"
        btn = ctrl.locator("button, [role='tab'], [role='radio'], label").filter(
            has_text=re.compile(pat, re.IGNORECASE)
        )
        if btn.count() == 0:
            self.fail(f"Could not select track {track_id!r} in [data-testid='placement-track-select'].")
        btn.first.click()

    def _get_placement_row_ids(self) -> list[str]:
        return list(
            self.page.locator("[data-testid^='placement-row-']").evaluate_all(
                "els => els.map(e => (e.getAttribute('data-testid') || '').replace(/^placement-row-/, ''))"
            )
        )

    def _add_placement_row(self, student_name: str | None = None) -> tuple[Any, str]:
        before_ids = set(self._get_placement_row_ids())
        add_btn = self.page.get_by_test_id("placement-add-btn")
        add_btn.wait_for(state="visible")
        add_btn.click()

        after_ids = self._get_placement_row_ids()
        new_ids = [rid for rid in after_ids if rid not in before_ids]
        if not new_ids:
            self.fail(
                "Clicking [data-testid='placement-add-btn'] did not add a new [data-testid='placement-row-{id}'] row."
            )
        student_id = new_ids[-1]
        row = self.page.get_by_test_id(f"placement-row-{student_id}")
        row.wait_for(state="visible")

        if student_name is not None:
            name_idx = row.evaluate(
                """el => {
                    const inputs = Array.from(el.querySelectorAll('input'));
                    for (let i = 0; i < inputs.length; i++) {
                        const inp = inputs[i];
                        const t = (inp.type || 'text').toLowerCase();
                        if (t !== 'text' && t !== 'search') continue;
                        const hay = [inp.name, inp.placeholder, inp.getAttribute('aria-label') || '', inp.getAttribute('data-testid') || ''].join(' ');
                        if (/naam|name|student/i.test(hay)) return i;
                    }
                    for (let i = 0; i < inputs.length; i++) {
                        if (((inputs[i].type || 'text').toLowerCase()) === 'text') return i;
                    }
                    return -1;
                }"""
            )
            if name_idx >= 0:
                name_input = row.locator("input").nth(name_idx)
                name_input.fill(student_name)
                name_input.dispatch_event("change")
                name_input.blur()
        return row, student_id

    def _display_text_excluding_selects(self, locator: Any) -> str:
        """Extract visible display text and badge titles/aria-labels while excluding `<select>` & override controls."""
        raw = locator.evaluate(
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
        return str(raw)

    def _enroll_student_at_level(self, level_id: str, student_name: str) -> None:
        """Opaque-box helper: place a student into A2/B1/B2/C1 in View 1 and open their View 2 Portfolio."""
        presets: dict[str, tuple[str, tuple[int, int, int, int]]] = {
            "a2": ("regulier_b1", (40, 40, 40, 40)),
            "b1": ("regulier_b1", (60, 60, 60, 60)),
            "b2": ("regulier_b1", (80, 80, 80, 80)),
            "c1": ("hoog_b2", (80, 80, 80, 80)),
        }
        track_id, scores = presets[level_id]
        self.switch_role("Docent")
        self.navigate_to("nav-placement")
        self._select_placement_track(track_id)
        row, student_id = self._add_placement_row(student_name)
        self.fill_placement_row_scores(row, *scores)

        enroll_btn = self.page.get_by_test_id(f"placement-enroll-{student_id}")
        enroll_btn.wait_for(state="visible")
        enroll_btn.click()

        # Navigate explicitly to View 2 if enroll doesn't auto-switch views.
        if self.page.get_by_test_id("portfolio-student-select").count() == 0:
            self.navigate_to("nav-portfolio")
        select_ctrl = self.page.get_by_test_id("portfolio-student-select")
        select_ctrl.wait_for(state="visible")
        self.select_dropdown_matching(select_ctrl, re.escape(student_name))

        # Wait until at least one portfolio item for this level renders.
        meta = helpers.load_curriculum_meta()
        lvl_meta = next(l for l in meta["levels"] if l["id"] == level_id)
        first_item_id = lvl_meta["portfolio_items"][0]["id"]
        self.page.get_by_test_id(f"portfolio-item-{first_item_id}").wait_for(state="visible")

    def _is_portfolio_item_passed(self, item_locator: Any) -> bool:
        """Determine overall pass/fail state of a `portfolio-item-{id}` card isolated from sub-test badges & labels."""
        info: dict[str, Any] = item_locator.evaluate(
            """el => {
                const parseAttr = node => {
                    if (!node) return null;
                    const dp = node.getAttribute('data-passed');
                    if (dp === 'true') return true;
                    if (dp === 'false') return false;
                    const ds = (node.getAttribute('data-status') || '').toLowerCase();
                    if (['passed', 'pass', 'behaald', 'completed'].includes(ds)) return true;
                    if (['failed', 'fail', 'blocked', 'pending', 'incomplete', 'niet_behaald', 'onvoldoende'].includes(ds)) return false;
                    return null;
                };
                const rootAttr = parseAttr(el);
                const topStatusCandidates = Array.from(el.querySelectorAll('[data-testid*="status"], [role="status"]'))
                    .filter(n => !n.closest('tbody, tr, [data-subtest], [data-test-index], li'));
                const topStatusEl = topStatusCandidates.length > 0 ? topStatusCandidates[0] : null;
                const topStatusAttr = parseAttr(topStatusEl);
                const cleanText = (node, stripLabels) => {
                    if (!node) return '';
                    const clone = node.cloneNode(true);
                    const sel = stripLabels
                        ? 'select, option, script, style, label'
                        : 'select, option, script, style';
                    clone.querySelectorAll(sel).forEach(n => n.remove());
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
                };
                const topStatusText = cleanText(topStatusEl, false);
                const headerEl = el.querySelector('header') || el.firstElementChild;
                const headerText = cleanText(headerEl, true);
                const bodyText = cleanText(el, true);
                return { rootAttr, topStatusAttr, topStatusText, headerText, bodyText };
            }"""
        )
        if isinstance(info["rootAttr"], bool):
            return info["rootAttr"]
        if isinstance(info["topStatusAttr"], bool):
            return info["topStatusAttr"]

        chosen = ""
        for candidate in (info["topStatusText"], info["headerText"], info["bodyText"]):
            if candidate and (_PASS_WORDS_RE.search(candidate) or _FAIL_WORDS_RE.search(candidate)):
                chosen = candidate
                break
        if not chosen:
            chosen = info["bodyText"]

        if _FAIL_WORDS_RE.search(chosen):
            return False
        return bool(_PASS_WORDS_RE.search(chosen))

    def _get_item_numeric_inputs_meta(self, item_locator: Any) -> list[dict[str, Any]]:
        return list(
            item_locator.evaluate(
                """el => {
                    const inputs = Array.from(el.querySelectorAll('input'));
                    return inputs.map((inp, idx) => {
                        let lbl = '';
                        if (inp.id) {
                            const l = el.querySelector(`label[for="${CSS.escape(inp.id)}"]`);
                            if (l) lbl = l.textContent || '';
                        }
                        if (!lbl) {
                            const pl = inp.closest('label');
                            if (pl) lbl = pl.textContent || '';
                        }
                        const rowEl = inp.closest('tr, [data-subtest], [data-component], li');
                        const rowText = rowEl ? (rowEl.textContent || '').replace(/\\s+/g, ' ').trim().slice(0, 80) : '';
                        return {
                            idx,
                            type: (inp.type || 'text').toLowerCase(),
                            disabled: Boolean(inp.disabled),
                            readOnly: Boolean(inp.readOnly),
                            name: inp.name || '',
                            max: inp.getAttribute('max') || '',
                            aria: inp.getAttribute('aria-label') || '',
                            placeholder: inp.placeholder || '',
                            testid: inp.getAttribute('data-testid') || '',
                            label: lbl.replace(/\\s+/g, ' ').trim(),
                            rowText,
                            value: inp.value || '',
                        };
                    });
                }"""
            )
        )

    def _fill_subtest_scores(self, item_locator: Any, scores: list[int | float]) -> None:
        """Fill Attempt 1 for each of `len(scores)` sub-tests inside a multi-test portfolio item."""
        count_needed = len(scores)
        # First try grouping numeric inputs by distinct sub-rows / sub-cards.
        grouped_indices: list[list[int]] = item_locator.evaluate(
            """el => {
                const allInputs = Array.from(el.querySelectorAll('input'));
                const isScoreInput = inp => {
                    const t = (inp.type || 'text').toLowerCase();
                    if (t === 'number' || t === 'tel') return true;
                    if (t !== 'text') return false;
                    const hay = [inp.name, inp.placeholder, inp.getAttribute('aria-label') || ''].join(' ');
                    return /score|%|punt|poging|attempt|test|toets|deel/i.test(hay);
                };
                const rows = Array.from(el.querySelectorAll('tbody tr, [data-subtest], [data-test-index]'));
                const groups = [];
                for (const r of rows) {
                    const rInputs = Array.from(r.querySelectorAll('input')).filter(isScoreInput);
                    if (rInputs.length > 0) {
                        groups.push(rInputs.map(i => allInputs.indexOf(i)));
                    }
                }
                return groups;
            }"""
        )

        all_inputs = item_locator.locator("input")
        if len(grouped_indices) >= count_needed:
            for sub_idx, score in enumerate(scores):
                target_idx = grouped_indices[sub_idx][0]
                self.fill_number_control(all_inputs.nth(target_idx), score)
            return

        meta = self._get_item_numeric_inputs_meta(item_locator)
        score_indices = [
            m["idx"]
            for m in meta
            if not m["disabled"]
            and (
                m["type"] in {"number", "tel"}
                or (
                    m["type"] == "text"
                    and re.search(r"score|%|punt|poging|attempt|test|toets|deel", " ".join([m["name"], m["aria"], m["placeholder"], m["label"]]), re.I)
                )
            )
        ]

        if len(score_indices) == count_needed:
            for idx, score in zip(score_indices, scores):
                self.fill_number_control(all_inputs.nth(idx), score)
            return

        if len(score_indices) == count_needed * 4:
            for sub_idx, score in enumerate(scores):
                self.fill_number_control(all_inputs.nth(score_indices[sub_idx * 4]), score)
            return

        if len(score_indices) >= count_needed:
            for idx, score in zip(score_indices[:count_needed], scores):
                self.fill_number_control(all_inputs.nth(idx), score)
            return

        self.fail(
            f"Could not locate {count_needed} sub-test score inputs inside portfolio item. "
            f"Observed inputs: {meta}"
        )

    def _scale_weighted_score(self, pct: int | float, max_str: str, component_weight: int | None) -> int | float:
        """Scale percentage `pct` to raw component points when input `max` matches component weight (<100)."""
        raw_max = (max_str or "").strip()
        if raw_max and raw_max.replace(".", "", 1).isdigit():
            mval = float(raw_max)
            if component_weight is not None and abs(mval - component_weight) <= 1.0:
                return round(component_weight * pct / 100.0)
            if 0.0 < mval < 100.0:
                return round(mval * pct / 100.0)
        return pct

    def _fill_weighted_component_scores(
        self,
        item_locator: Any,
        first_pattern: str,
        first_score: int | float,
        second_pattern: str,
        second_score: int | float,
        first_weight: int | None = None,
        second_weight: int | None = None,
    ) -> None:
        """Fill the two weighted component inputs (e.g. script/live or prep/live) scaling by input `max` if needed."""
        meta = self._get_item_numeric_inputs_meta(item_locator)
        numeric_meta = [m for m in meta if m["type"] in {"number", "tel"} and not m["disabled"]]
        rx1 = re.compile(first_pattern, re.IGNORECASE)
        rx2 = re.compile(second_pattern, re.IGNORECASE)

        m1: dict[str, Any] | None = None
        m2: dict[str, Any] | None = None
        for m in numeric_meta:
            hay = " ".join([m["testid"], m["name"], m["aria"], m["placeholder"], m["label"], m["rowText"]])
            if m1 is None and rx1.search(hay):
                m1 = m
            elif m2 is None and rx2.search(hay):
                m2 = m

        all_inputs = item_locator.locator("input")
        if m1 is not None and m2 is not None:
            self.fill_number_control(
                all_inputs.nth(m1["idx"]),
                self._scale_weighted_score(first_score, m1.get("max", ""), first_weight),
            )
            self.fill_number_control(
                all_inputs.nth(m2["idx"]),
                self._scale_weighted_score(second_score, m2.get("max", ""), second_weight),
            )
            return

        if len(numeric_meta) >= 2:
            self.fill_number_control(
                all_inputs.nth(numeric_meta[0]["idx"]),
                self._scale_weighted_score(first_score, numeric_meta[0].get("max", ""), first_weight),
            )
            self.fill_number_control(
                all_inputs.nth(numeric_meta[1]["idx"]),
                self._scale_weighted_score(second_score, numeric_meta[1].get("max", ""), second_weight),
            )
            return

        self.fail(
            f"Expected at least 2 weighted component inputs matching ({first_pattern!r}, {second_pattern!r}); "
            f"observed inputs: {meta}"
        )

    def _select_passing_rubric_bands_in_modal(self) -> None:
        """Select one passing (highest-point) band for every visible rubric criterion inside the open rubric modal."""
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

        scope.evaluate(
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
                }
            }"""
        )

    def _pass_all_portfolio_items_for_level(self, level_id: str, score: int = 80) -> None:
        """Mark every portfolio item in `level_id` as passed with `score` via View 2 UI controls."""
        meta = helpers.load_curriculum_meta()
        lvl_meta = next(l for l in meta["levels"] if l["id"] == level_id)
        for pitem in lvl_meta["portfolio_items"]:
            item_loc = self.page.get_by_test_id(f"portfolio-item-{pitem['id']}")
            item_loc.wait_for(state="visible")
            atype = pitem.get("assessment_type", "")
            if atype == "multi_test":
                total = int(pitem.get("total_tests", 2))
                self._fill_subtest_scores(item_loc, [score] * total)
            elif atype == "five_micro_tests":
                self._fill_subtest_scores(item_loc, [score] * 5)
            elif atype == "two_module_tests":
                self._fill_subtest_scores(item_loc, [score] * 2)
            elif atype == "three_module_tests":
                self._fill_subtest_scores(item_loc, [score] * 3)
            elif pitem.get("weights"):
                w_dict = pitem["weights"]
                w_vals = [
                    int(round(v * 100)) if 0 < float(v) <= 1.0 else int(round(float(v)))
                    for v in (w_dict.values() if isinstance(w_dict, dict) else [])
                ]
                w1 = w_vals[0] if len(w_vals) >= 1 else None
                w2 = w_vals[1] if len(w_vals) >= 2 else None
                self._fill_weighted_component_scores(
                    item_loc,
                    r"script|voorbereid|prep",
                    score,
                    r"live|uitvoer|interview|present",
                    score,
                    first_weight=w1,
                    second_weight=w2,
                )
            else:
                # Single-score or checklist+test item: fill first numeric score input
                inputs_meta = self._get_item_numeric_inputs_meta(item_loc)
                num_inputs = [m for m in inputs_meta if m["type"] in {"number", "tel"} and not m["disabled"]]
                if num_inputs:
                    self.fill_number_control(item_loc.locator("input").nth(num_inputs[0]["idx"]), score)
                else:
                    # Fallback: open rubric modal, select passing bands across all criteria, and save
                    rb_btn = self.page.get_by_test_id(f"rubric-modal-open-{pitem['id']}")
                    if rb_btn.count() == 0:
                        self.fail(f"No score input or rubric modal button found on portfolio-item-{pitem['id']}.")
                    rb_btn.first.click()
                    save_btn = self.page.get_by_test_id("rubric-save-btn")
                    save_btn.wait_for(state="visible")
                    self._select_passing_rubric_bands_in_modal()
                    save_btn.click()

            if atype == "written_plus_oral_defence":
                cb = item_loc.locator("input[type='checkbox']")
                if cb.count() > 0 and not cb.first.is_checked():
                    cb.first.check()

    def _enter_sequential_attempts(self, item_locator: Any, scores: list[int]) -> None:
        """Enter sequential attempts (e.g. 4 failed attempts) supporting pre-rendered inputs OR add-attempt button."""
        meta = self._get_item_numeric_inputs_meta(item_locator)
        enabled_nums = [m for m in meta if m["type"] in {"number", "tel"} and not m["disabled"]]
        if len(enabled_nums) >= len(scores):
            all_inputs = item_locator.locator("input")
            for idx_info, sc in zip(enabled_nums[: len(scores)], scores):
                self.fill_number_control(all_inputs.nth(idx_info["idx"]), sc)
            return

        add_btn = item_locator.locator("button").filter(
            has_text=re.compile(r"poging|attempt|toevoeg|add|\+", re.IGNORECASE)
        )
        for sc in scores:
            cur_meta = self._get_item_numeric_inputs_meta(item_locator)
            cur_nums = [m for m in cur_meta if m["type"] in {"number", "tel"} and not m["disabled"]]
            if not cur_nums and add_btn.count() > 0 and add_btn.first.is_enabled():
                add_btn.first.click()
                cur_meta = self._get_item_numeric_inputs_meta(item_locator)
                cur_nums = [m for m in cur_meta if m["type"] in {"number", "tel"} and not m["disabled"]]
            if not cur_nums:
                self.fail(f"No enabled numeric score input found while entering attempt {sc}. Observed: {cur_meta}")
            # Pick first empty input or last input if add-button submits a single form input
            empty = [m for m in cur_nums if not m["value"].strip()]
            target = empty[0] if empty else cur_nums[-1]
            self.fill_number_control(item_locator.locator("input").nth(target["idx"]), sc)
            if add_btn.count() > 0 and add_btn.first.is_enabled():
                add_btn.first.click()

    def _try_find_placement_row_by_name(self, student_name: str) -> Any | None:
        """Return matching placement row locator inspecting both visible text and `<input>`/`<textarea>` values."""
        matches: list[str] = self.page.evaluate(
            """targetName => {
                const needle = targetName.toLowerCase();
                const rows = Array.from(document.querySelectorAll('[data-testid^="placement-row-"]'));
                const found = [];
                for (const row of rows) {
                    const tid = row.getAttribute('data-testid') || '';
                    const text = (row.innerText || '').toLowerCase();
                    const vals = Array.from(row.querySelectorAll('input, textarea'))
                        .map(i => (i.value || '').toLowerCase())
                        .join(' ');
                    if (text.includes(needle) || vals.includes(needle)) {
                        found.push(tid.replace(/^placement-row-/, ''));
                    }
                }
                return found;
            }""",
            student_name,
        )
        if not matches:
            return None
        return self.page.get_by_test_id(f"placement-row-{matches[0]}")

    def _find_placement_row_by_name(self, student_name: str) -> Any:
        """Wait for async CSV/FileReader rendering and return placement row matching `student_name`."""
        try:
            self.page.wait_for_function(
                """targetName => {
                    const needle = targetName.toLowerCase();
                    return Array.from(document.querySelectorAll('[data-testid^="placement-row-"]')).some(row => {
                        const text = (row.innerText || '').toLowerCase();
                        const vals = Array.from(row.querySelectorAll('input, textarea'))
                            .map(i => (i.value || '').toLowerCase())
                            .join(' ');
                        return text.includes(needle) || vals.includes(needle);
                    });
                }""",
                arg=student_name,
                timeout=5_000,
            )
        except Exception:  # noqa: BLE001
            pass
        row = self._try_find_placement_row_by_name(student_name)
        if row is None:
            self.fail(
                f"Expected student {student_name!r} to appear in a [data-testid^='placement-row-'] row "
                "(checking both row text and input values)."
            )
        return row

    def _upload_csv_payload(self, csv_bytes: bytes, filename: str, expected_name: str | None = None) -> None:
        before_count = self.page.locator("[data-testid^='placement-row-']").count()
        ctrl = self.page.get_by_test_id("placement-csv-import")
        ctrl.wait_for(state="attached")
        tag = ctrl.evaluate("el => el.tagName.toUpperCase()")
        file_payload = {"name": filename, "mimeType": "text/csv", "buffer": csv_bytes}
        if tag == "INPUT" and ctrl.evaluate("el => (el.type || '').toLowerCase() === 'file'"):
            ctrl.set_input_files(file_payload)
        elif ctrl.locator("input[type='file']").count() > 0:
            ctrl.locator("input[type='file']").first.set_input_files(file_payload)
        else:
            with self.page.expect_file_chooser() as fc_info:
                ctrl.click()
            fc_info.value.set_files(file_payload)

        # Wait up to 2s for async FileReader to either add rows or open a preview/confirmation dialog.
        try:
            self.page.wait_for_function(
                """([beforeCnt, targetName]) => {
                    const rows = Array.from(document.querySelectorAll('[data-testid^="placement-row-"]'));
                    if (targetName) {
                        const needle = targetName.toLowerCase();
                        if (rows.some(r =>
                            (r.innerText || '').toLowerCase().includes(needle)
                            || Array.from(r.querySelectorAll('input, textarea')).some(i => (i.value || '').toLowerCase().includes(needle))
                        )) return true;
                    } else if (rows.length > beforeCnt) {
                        return true;
                    }
                    const dlgBtns = Array.from(document.querySelectorAll('[role="dialog"] button'))
                        .filter(b => b.offsetParent !== null && !b.disabled);
                    return dlgBtns.length > 0;
                }""",
                arg=[before_count, expected_name or ""],
                timeout=2_000,
            )
        except Exception:  # noqa: BLE001
            pass

        # Click optional confirmation button: query dialog buttons FIRST, and NEVER match placement-add-btn.
        dialog_confirm = self.page.locator("[role='dialog'] button").filter(
            has_text=re.compile(r"bevestig|importeer|importeren|confirm|apply|ok", re.IGNORECASE)
        )
        if dialog_confirm.count() > 0 and dialog_confirm.first.is_visible() and dialog_confirm.first.is_enabled():
            dialog_confirm.first.click()
            return

        already_present = (
            self._try_find_placement_row_by_name(expected_name) is not None
            if expected_name
            else self.page.locator("[data-testid^='placement-row-']").count() > before_count
        )
        if not already_present:
            confirm_btn = self.page.locator(
                "button:not([data-testid='placement-add-btn']):not([data-testid='placement-csv-import'])"
            ).filter(
                has_text=re.compile(r"bevestig|importeer\s+\d|importeer\s+geldige|confirm\s+import", re.IGNORECASE)
            )
            if confirm_btn.count() > 0 and confirm_btn.first.is_visible() and confirm_btn.first.is_enabled():
                confirm_btn.first.click()


# ===========================================================================
# 1. Placement & Progression Boundaries in Playwright Chromium (EC #1–#5 & #9)
# ===========================================================================


class TestPlacementAndProgressionBoundaries(_Tier2WebappBase):
    """Edge Cases #1, #2, #3, #4, #5 & #9 verified live in headless Chromium."""

    def test_ec01_regulier_b1_unrounded_70_boundary_and_borderline(self) -> None:
        """Edge Case #1a/#1c: regulier_b1 70/70/69/70 (69.75%) -> B1 + borderline; 70/70/70/70 -> B2 no borderline."""
        self.switch_role("Docent")
        self.navigate_to("nav-placement")
        self._select_placement_track("regulier_b1")

        row_below, _ = self._add_placement_row("Lotte Vermeer")
        self.fill_placement_row_scores(row_below, 70, 70, 69, 70)
        text_below = self._display_text_excluding_selects(row_below)
        self.assertRegex(
            text_below,
            r"69[.,]75",
            f"Expected unrounded mean 69.75% (not rounded up to 70%) in row text: {text_below!r}",
        )
        self.assertRegex(text_below, r"\bB1\b", f"Expected B1 (keep) advice for 69.75%: {text_below!r}")
        self.assertNotRegex(
            text_below,
            r"\bB2\b",
            f"69.75% MUST NOT round up to promote B2 on regulier_b1: {text_below!r}",
        )
        self.assertRegex(
            text_below,
            _BORDERLINE_RE,
            f"Expected borderline warning (68–69.9%) for 69.75%: {text_below!r}",
        )

        row_exact, _ = self._add_placement_row("Daan Exact70")
        self.fill_placement_row_scores(row_exact, 70, 70, 70, 70)
        text_exact = self._display_text_excluding_selects(row_exact)
        self.assertRegex(text_exact, r"\bB2\b", f"Expected B2 (promote) advice for 70.0%: {text_exact!r}")
        self.assertNotRegex(
            text_exact,
            _BORDERLINE_RE,
            f"Exact 70.0% MUST NOT display a borderline warning: {text_exact!r}",
        )
        self.assert_no_browser_errors()

    def test_ec01_regulier_b1_unrounded_50_boundary_and_borderline(self) -> None:
        """Edge Case #1b: regulier_b1 50/50/49/50 (49.75%) -> A2 + borderline; 50/50/50/50 -> B1 no borderline."""
        self.switch_role("Docent")
        self.navigate_to("nav-placement")
        self._select_placement_track("regulier_b1")

        row_below, _ = self._add_placement_row("Tessa de Vries")
        self.fill_placement_row_scores(row_below, 50, 50, 49, 50)
        text_below = self._display_text_excluding_selects(row_below)
        self.assertRegex(
            text_below,
            r"49[.,]75",
            f"Expected unrounded mean 49.75% (not rounded up to 50%) in row text: {text_below!r}",
        )
        self.assertRegex(text_below, r"\bA2\b", f"Expected A2 (demote) advice for 49.75%: {text_below!r}")
        self.assertRegex(
            text_below,
            _BORDERLINE_RE,
            f"Expected borderline warning (48–49.9%) for 49.75%: {text_below!r}",
        )

        row_exact, _ = self._add_placement_row("Milan Exact50")
        self.fill_placement_row_scores(row_exact, 50, 50, 50, 50)
        text_exact = self._display_text_excluding_selects(row_exact)
        self.assertRegex(text_exact, r"\bB1\b", f"Expected B1 (keep) advice for 50.0%: {text_exact!r}")
        self.assertNotRegex(text_exact, r"\bA2\b", f"Exact 50.0% MUST NOT demote to A2: {text_exact!r}")
        self.assertNotRegex(text_exact, r"\bB2\b", f"Exact 50.0% MUST NOT promote to B2: {text_exact!r}")
        self.assertNotRegex(
            text_exact,
            _BORDERLINE_RE,
            f"Exact 50.0% MUST NOT display a borderline warning: {text_exact!r}",
        )
        self.assert_no_browser_errors()

    def test_ec01_hoog_b2_unrounded_boundaries_and_borderline(self) -> None:
        """Edge Case #1d/#1e: hoog_b2 69.75% -> B2+borderline; 70.0% -> C1; 49.75% -> B1+borderline; 50.0% -> B2."""
        self.switch_role("Docent")
        self.navigate_to("nav-placement")
        self._select_placement_track("hoog_b2")

        row_6975, _ = self._add_placement_row("Nora Hoog6975")
        self.fill_placement_row_scores(row_6975, 70, 70, 69, 70)
        text_6975 = self._display_text_excluding_selects(row_6975)
        self.assertRegex(text_6975, r"69[.,]75", f"Expected 69.75% in hoog_b2 row: {text_6975!r}")
        self.assertRegex(text_6975, r"\bB2\b", f"Expected B2 (keep) for hoog_b2 69.75%: {text_6975!r}")
        self.assertNotRegex(text_6975, r"\bC1\b", f"hoog_b2 69.75% MUST NOT round up to C1: {text_6975!r}")
        self.assertRegex(text_6975, _BORDERLINE_RE, f"Expected borderline alert for hoog_b2 69.75%: {text_6975!r}")

        row_70, _ = self._add_placement_row("Bram Hoog70")
        self.fill_placement_row_scores(row_70, 70, 70, 70, 70)
        text_70 = self._display_text_excluding_selects(row_70)
        self.assertRegex(text_70, r"\bC1\b", f"Expected C1 (promote) for hoog_b2 70.0%: {text_70!r}")
        self.assertNotRegex(text_70, _BORDERLINE_RE, f"hoog_b2 70.0% MUST NOT show borderline: {text_70!r}")

        row_4975, _ = self._add_placement_row("Sana Hoog4975")
        self.fill_placement_row_scores(row_4975, 50, 50, 49, 50)
        text_4975 = self._display_text_excluding_selects(row_4975)
        self.assertRegex(text_4975, r"49[.,]75", f"Expected 49.75% in hoog_b2 row: {text_4975!r}")
        self.assertRegex(text_4975, r"\bB1\b", f"Expected B1 (demote) for hoog_b2 49.75%: {text_4975!r}")
        self.assertNotRegex(text_4975, r"\bC1\b", f"hoog_b2 49.75% MUST NOT promote to C1: {text_4975!r}")
        self.assertRegex(text_4975, _BORDERLINE_RE, f"Expected borderline alert for hoog_b2 49.75%: {text_4975!r}")

        row_50, _ = self._add_placement_row("Hugo Hoog50")
        self.fill_placement_row_scores(row_50, 50, 50, 50, 50)
        text_50 = self._display_text_excluding_selects(row_50)
        self.assertRegex(text_50, r"\bB2\b", f"Expected B2 (keep) for hoog_b2 50.0%: {text_50!r}")
        self.assertNotRegex(text_50, r"\bB1\b", f"hoog_b2 50.0% MUST NOT demote to B1: {text_50!r}")
        self.assertNotRegex(text_50, r"\bC1\b", f"hoog_b2 50.0% MUST NOT promote to C1: {text_50!r}")
        self.assertNotRegex(text_50, _BORDERLINE_RE, f"hoog_b2 50.0% MUST NOT show borderline: {text_50!r}")
        self.assert_no_browser_errors()

    def test_ec02_skewed_skill_profile_triggers_warning_vs_balanced(self) -> None:
        """Edge Case #2: 85/80/30/45 (mean 60%, spread 55) triggers 'Scheef profiel'; 65/65/60/60 does not."""
        self.switch_role("Docent")
        self.navigate_to("nav-placement")
        self._select_placement_track("regulier_b1")

        row_skewed, _ = self._add_placement_row("Karim Bakker")
        self.fill_placement_row_scores(row_skewed, 85, 80, 30, 45)
        text_skewed = self._display_text_excluding_selects(row_skewed)
        self.assertRegex(text_skewed, r"\bB1\b", f"Expected B1 advice for 60.0% mean: {text_skewed!r}")
        self.assertRegex(
            text_skewed,
            _SKEWED_RE,
            f"Expected 'Scheef profiel' warning for 85/80/30/45 (spread 55): {text_skewed!r}",
        )

        row_balanced, _ = self._add_placement_row("Eva Hendriks")
        self.fill_placement_row_scores(row_balanced, 65, 65, 60, 60)
        text_balanced = self._display_text_excluding_selects(row_balanced)
        self.assertRegex(text_balanced, r"\bB1\b", f"Expected B1 advice for 62.5% balanced: {text_balanced!r}")
        self.assertNotRegex(
            text_balanced,
            _SKEWED_RE,
            f"Balanced profile 65/65/60/60 (spread 5) MUST NOT trigger 'Scheef profiel': {text_balanced!r}",
        )
        self.assert_no_browser_errors()

    def test_ec03_incomplete_scores_never_treated_as_zero(self) -> None:
        """Edge Case #3a: 75/80/empty/empty displays 'Incompleet' and NEVER computes 38.75% -> A2."""
        self.switch_role("Docent")
        self.navigate_to("nav-placement")
        self._select_placement_track("regulier_b1")

        row, _ = self._add_placement_row("Youssef Amrani")
        self.fill_placement_row_scores(row, 75, 80, None, None)
        text = self._display_text_excluding_selects(row)
        self.assertRegex(
            text,
            _INCOMPLETE_RE,
            f"Expected 'Incompleet' status for 2/4 filled skills: {text!r}",
        )
        self.assertNotRegex(
            text,
            r"38[.,]75",
            f"Blank skills MUST NOT be treated as 0% (found 38.75%): {text!r}",
        )
        self.assertNotRegex(
            text,
            r"\bA2\b",
            f"Incomplete scores (2/4) MUST NOT falsely demote to A2: {text!r}",
        )
        self.assert_no_browser_errors()

    def test_ec03_out_of_range_placement_scores_rejected_cleanly(self) -> None:
        """Edge Case #3b: negative (-5) and >100 (105) inputs rejected cleanly without false placement or crash."""
        self.switch_role("Docent")
        self.navigate_to("nav-placement")
        self._select_placement_track("regulier_b1")

        row, _ = self._add_placement_row("Stijn de Groot")
        self.fill_placement_row_scores(row, 105, 80, -5, 70)
        text = self._display_text_excluding_selects(row)
        row_values: list[str] = row.evaluate(
            """el => Array.from(el.querySelectorAll('input'))
                .filter(inp => {
                    const t = (inp.type || 'text').toLowerCase();
                    if (t === 'number' || t === 'tel') return true;
                    if (t === 'checkbox' || t === 'radio' || t === 'hidden' || t === 'file') return false;
                    const im = (inp.getAttribute('inputmode') || '').toLowerCase();
                    if (im === 'numeric' || im === 'decimal') return true;
                    const hay = [inp.name, inp.placeholder, inp.getAttribute('aria-label') || ''].join(' ');
                    return !/naam|name|student/i.test(hay);
                })
                .map(e => (e.value || '').trim())"""
        )

        # Either the UI shows an explicit validation/incomplete error and withholds promotion,
        # OR it clamps/rejects invalid values outside 0..100 (must never vacuously pass on empty list).
        has_error_indicator = bool(
            re.search(r"ongeldig|fout|invalid|0\s*[–-]\s*100|incompleet|tussen\s+0", text, re.IGNORECASE)
            or row.locator("[aria-invalid='true'], :invalid").count() > 0
        )
        numeric_values = [v for v in row_values if re.fullmatch(r"-?\d+(?:[.,]\d+)?", v)]
        all_clamped_or_rejected = bool(numeric_values) and all(
            0.0 <= float(v.replace(",", ".")) <= 100.0 for v in numeric_values
        )
        self.assertTrue(
            has_error_indicator or all_clamped_or_rejected,
            f"Out-of-range inputs (105, -5) must be rejected/flagged or clamped cleanly. "
            f"Values={row_values}, text={text!r}",
        )
        self.assertNotRegex(
            text,
            r"62[.,]5\s*%.*\bB1\b",
            f"Raw invalid inputs (105 and -5 averaging 62.5%) must not silently compute valid advice: {text!r}",
        )
        self.assert_no_browser_errors()

    def test_ec04_final_exam_inclusive_40_compensation_floor(self) -> None:
        """Edge Case #4: 90/90/90/35 (76.25%, min 35%) FAIL; 85/80/75/40 (70%, min 40%) PASS; 70/70/70/69 FAIL."""
        self._enroll_student_at_level("b1", "Fleur Visser")
        self.fill_number_control(self.page.get_by_test_id("portfolio-weeks-input"), 10)
        self._pass_all_portfolio_items_for_level("b1", score=80)

        def _set_final(r: int, l: int, s: int, w: int) -> tuple[str, str]:
            self.fill_number_control(self.page.get_by_test_id("final-exam-skill-reading"), r)
            self.fill_number_control(self.page.get_by_test_id("final-exam-skill-listening"), l)
            self.fill_number_control(self.page.get_by_test_id("final-exam-skill-speaking"), s)
            self.fill_number_control(self.page.get_by_test_id("final-exam-skill-writing"), w)
            badge = self.page.get_by_test_id("progression-status-badge")
            badge.wait_for(state="visible")
            badge_text = self._display_text_excluding_selects(badge)
            parent_text = self._display_text_excluding_selects(badge.locator("xpath=.."))
            return badge_text, f"{badge_text} | {parent_text}"

        # (a) 90/90/90/35 -> avg 76.25% >= 70%, BUT writing 35% < 40% floor -> MUST FAIL citing <40%
        badge_floor_fail, region_floor_fail = _set_final(90, 90, 90, 35)
        self.assertRegex(
            badge_floor_fail,
            _FAIL_WORDS_RE,
            f"Final Exam 90/90/90/35 (min 35% < 40%) MUST FAIL on badge: {badge_floor_fail!r}",
        )
        self.assertRegex(
            region_floor_fail,
            _FLOOR_40_RE,
            f"Final Exam 90/90/90/35 MUST cite 40% compensation floor: {region_floor_fail!r}",
        )

        # (b) 85/80/75/40 -> avg 70.0%, min 40% (inclusive floor!) -> MUST PASS
        badge_pass, _ = _set_final(85, 80, 75, 40)
        self.assertRegex(
            badge_pass,
            re.compile(r"doorstroom|behaald|geslaagd|passed|voldaan|gereed|klaar\s+voor\s+B2", re.IGNORECASE),
            f"Final Exam 85/80/75/40 (70.0% avg, inclusive 40% min) MUST PASS: {badge_pass!r}",
        )
        self.assertNotRegex(
            badge_pass,
            _FAIL_WORDS_RE,
            f"Final Exam 85/80/75/40 MUST NOT show blocked/failed status on badge: {badge_pass!r}",
        )

        # (c) 70/70/70/69 -> avg 69.75% < 70% (unrounded!) -> MUST FAIL
        badge_avg_fail, _ = _set_final(70, 70, 70, 69)
        self.assertRegex(
            badge_avg_fail,
            _FAIL_WORDS_RE,
            f"Final Exam 70/70/70/69 (69.75% avg, no rounding up) MUST FAIL on badge: {badge_avg_fail!r}",
        )
        self.assert_no_browser_errors()

    def test_ec05_ten_week_gate_blocks_progression_but_allows_b1_vocab_entry(self) -> None:
        """Edge Case #5: Week 8–9 allows recording b1_vocab=78%, blocks Gate 1 citing 10 weken; Week 10 unblocks."""
        self._enroll_student_at_level("b1", "Sven Jansen")
        weeks_input = self.page.get_by_test_id("portfolio-weeks-input")
        self.fill_number_control(weeks_input, 8)

        # Entering b1_vocab Test 1 = 78% at Week 8 MUST be allowed (NOT hard-locked)
        vocab_card = self.page.get_by_test_id("portfolio-item-b1_vocab")
        vocab_card.wait_for(state="visible")
        self._fill_subtest_scores(vocab_card, [78, 75, 0])
        vocab_vals = vocab_card.locator("input[type='number']").evaluate_all("els => els.map(e => e.value)")
        self.assertIn(
            "78",
            vocab_vals,
            f"Entering b1_vocab Test 1 = 78% at Week 8 MUST be allowed (not hard-locked). Observed: {vocab_vals}",
        )

        # Complete all 7 B1 portfolio items and passing final exam scores while at Week 9
        self.fill_number_control(weeks_input, 9)
        self._pass_all_portfolio_items_for_level("b1", score=80)
        self.fill_number_control(self.page.get_by_test_id("final-exam-skill-reading"), 80)
        self.fill_number_control(self.page.get_by_test_id("final-exam-skill-listening"), 80)
        self.fill_number_control(self.page.get_by_test_id("final-exam-skill-speaking"), 80)
        self.fill_number_control(self.page.get_by_test_id("final-exam-skill-writing"), 80)

        badge = self.page.get_by_test_id("progression-status-badge")
        badge.wait_for(state="visible")
        badge_blocked = self._display_text_excluding_selects(badge)
        region_blocked = f"{badge_blocked} | {self._display_text_excluding_selects(badge.locator('xpath=..'))}"
        self.assertRegex(
            region_blocked,
            _TEN_WEEKS_RE,
            f"At Week 9, Gate 1 MUST remain BLOCKED citing 10 weken: {region_blocked!r}",
        )
        self.assertRegex(
            badge_blocked,
            _FAIL_WORDS_RE,
            f"At Week 9, progression badge MUST indicate blocked/not eligible: {badge_blocked!r}",
        )

        # Flipping weeks to 10 MUST immediately unblock Gate 1
        self.fill_number_control(weeks_input, 10)
        badge_unblocked = self._display_text_excluding_selects(badge)
        self.assertNotRegex(
            badge_unblocked,
            _FAIL_WORDS_RE,
            f"At Week 10 with passed portfolio & final exam, Gate 1 badge MUST unblock immediately: {badge_unblocked!r}",
        )
        self.assert_no_browser_errors()

    def test_ec09_four_attempt_cap_blocks_fifth_attempt_with_escalation(self) -> None:
        """Edge Case #9: 4 failed attempts (55, 60, 64, 68) block 5th attempt & show docent/SLB escalation."""
        self._enroll_student_at_level("b1", "Rik Smit")
        item = self.page.get_by_test_id("portfolio-item-b1_grammar")
        item.wait_for(state="visible")

        self._enter_sequential_attempts(item, [55, 60, 64, 68])
        text = self._display_text_excluding_selects(item)
        self.assertFalse(
            self._is_portfolio_item_passed(item),
            f"Item with 4 failed attempts (55, 60, 64, 68) MUST NOT pass: {text!r}",
        )
        self.assertRegex(
            text,
            _FOUR_ATTEMPTS_RE,
            f"After 4 failed attempts, UI MUST show max 4 attempts / docent-SLB escalation warning: {text!r}",
        )

        # Verify a 5th attempt cannot be added unless teacher exception is explicitly enabled.
        add_btns = item.locator("button").filter(
            has_text=re.compile(r"poging|attempt|toevoeg|add|\+", re.IGNORECASE)
        )
        enabled_num_inputs = item.locator("input[type='number']:not([disabled])")
        fifth_add_enabled = (
            add_btns.count() > 0
            and add_btns.first.is_visible()
            and add_btns.first.is_enabled()
        )
        self.assertLessEqual(
            enabled_num_inputs.count(),
            4,
            f"Should not expose >4 enabled attempt inputs without teacher exception (found {enabled_num_inputs.count()}).",
        )
        self.assertFalse(
            fifth_add_enabled,
            "Add-attempt button MUST be disabled/hidden after 4 failed attempts until teacher exception is enabled.",
        )

        # If an explicit teacher exception/override toggle exists, verify it unlocks cleanly.
        exception_ctrl = item.locator("input[type='checkbox'], button").filter(
            has_text=re.compile(r"uitzondering|exception|herkansing|vrijgeven|reset", re.IGNORECASE)
        )
        if exception_ctrl.count() > 0 and exception_ctrl.first.is_visible():
            exception_ctrl.first.click()
        self.assert_no_browser_errors()


# ===========================================================================
# 2. Non-Uniform Portfolio Rules, Weighted Rubrics & Oral Defence (Content)
# ===========================================================================


class TestPortfolioRulesWeightedRubricsAndOralDefenceContent(unittest.TestCase):
    """Edge Cases #6 (contract), #7 (JSON rubric weights) & #8 (C1 Book 1 oral defence in JSON)."""

    def test_ec06_curriculum_meta_non_uniform_multi_test_rules_contract(self) -> None:
        """M1 Baseline: verify exact non-uniform pass rules in `content/curriculum_meta.json`."""
        meta = helpers.load_curriculum_meta()
        items_by_id = {
            item["id"]: item
            for lvl in meta["levels"]
            for item in lvl["portfolio_items"]
        }

        # A2 & B1 vocab: 2 of 3 tests
        for vid in ("a2_vocab", "b1_vocab"):
            self.assertEqual(items_by_id[vid]["assessment_type"], "multi_test")
            self.assertEqual(items_by_id[vid]["required_tests_passed"], 2)
            self.assertEqual(items_by_id[vid]["total_tests"], 3)

        # B2 vocab, C1 vocab, C1 collocations: 2 of 2 tests
        for vid in ("b2_vocab", "c1_vocab", "c1_collocations"):
            self.assertEqual(items_by_id[vid]["assessment_type"], "multi_test")
            self.assertEqual(items_by_id[vid]["required_tests_passed"], 2)
            self.assertEqual(items_by_id[vid]["total_tests"], 2)

        # B2 grammar P2 (5 micro-tests), B2 skills (2 subtests), C1 skills (3 subtests)
        self.assertEqual(items_by_id["b2_grammar_p2"]["assessment_type"], "five_micro_tests")
        self.assertEqual(len(items_by_id["b2_grammar_p2"]["topics"]), 5)
        self.assertEqual(items_by_id["b2_skills"]["assessment_type"], "two_module_tests")
        self.assertEqual(items_by_id["c1_skills"]["assessment_type"], "three_module_tests")

        # Weighted B2 rubrics & C1 Book 1 oral defence
        self.assertEqual(
            items_by_id["b2_pechakucha"]["weights"],
            {"preparation_script_pct": 20, "live_execution_pct": 80},
        )
        self.assertEqual(
            items_by_id["b2_book2"]["weights"],
            {"preparation_questions_pct": 50, "live_interview_pct": 50},
        )
        self.assertEqual(items_by_id["c1_book1"]["assessment_type"], "written_plus_oral_defence")

    def test_ec07_b2_pechakucha_and_book2_rubric_section_weight_sums_in_content(self) -> None:
        """Edge Case #7 (Content JSON): b2_pechakucha rubric sums 20+80=100; b2_book2 sums 50+50=100."""
        b2 = _require_level_data(self, "b2")
        rubrics_by_id = {r["id"]: r for r in b2.get("rubrics") or []}
        rubrics_by_item = {r.get("linked_item_id"): r for r in b2.get("rubrics") or []}

        # b2_pechakucha: 20% script / 80% live
        pk_mod = next((m for m in b2.get("modules") or [] if m.get("id") == "b2_pechakucha"), None)
        self.assertIsNotNone(pk_mod, "Missing 'b2_pechakucha' module in content/b2/modules.json.")
        pk_weights = (pk_mod.get("assessment") or {}).get("weights") or {}
        self.assertEqual(sum(pk_weights.values()), 100, f"b2_pechakucha weights must sum to 100: {pk_weights}")
        self.assertEqual(sorted(pk_weights.values()), [20, 80], f"b2_pechakucha weights must be 20/80: {pk_weights}")

        pk_rubric = rubrics_by_id.get((pk_mod.get("assessment") or {}).get("rubric_id")) or rubrics_by_item.get(
            "b2_pechakucha"
        )
        self.assertIsNotNone(pk_rubric, "Missing 100p rubric for b2_pechakucha in content/b2/rubrics.json.")
        pk_sections: dict[str, int] = {}
        for crit in pk_rubric["criteria"]:
            sec = crit["section"]
            pk_sections[sec] = pk_sections.get(sec, 0) + int(crit["max_points"])
        self.assertEqual(sum(pk_sections.values()), 100, f"b2_pechakucha rubric must total 100p: {pk_sections}")
        self.assertEqual(
            pk_sections.get("script", 0),
            20,
            f"b2_pechakucha rubric 'script' criteria must sum to 20p, got: {pk_sections}",
        )
        self.assertEqual(
            pk_sections.get("live", 0),
            80,
            f"b2_pechakucha rubric 'live' criteria must sum to 80p, got: {pk_sections}",
        )

        # b2_book2: 50% prep / 50% live
        book2 = next((b for b in b2.get("book_assignments") or [] if b.get("id") == "b2_book2"), None)
        self.assertIsNotNone(book2, "Missing 'b2_book2' in content/b2/books.json.")
        b2_weights = book2.get("weights") or {}
        self.assertEqual(sum(b2_weights.values()), 100, f"b2_book2 weights must sum to 100: {b2_weights}")
        self.assertEqual(sorted(b2_weights.values()), [50, 50], f"b2_book2 weights must be 50/50: {b2_weights}")

        b2_rubric = rubrics_by_id.get(book2.get("rubric_id")) or rubrics_by_item.get("b2_book2")
        self.assertIsNotNone(b2_rubric, "Missing 100p rubric for b2_book2 in content/b2/rubrics.json.")
        b2_sections: dict[str, int] = {}
        for crit in b2_rubric["criteria"]:
            sec = crit["section"]
            b2_sections[sec] = b2_sections.get(sec, 0) + int(crit["max_points"])
        self.assertEqual(sum(b2_sections.values()), 100, f"b2_book2 rubric must total 100p: {b2_sections}")
        self.assertEqual(
            b2_sections.get("prep", 0),
            50,
            f"b2_book2 rubric 'prep' criteria must sum to 50p, got: {b2_sections}",
        )
        self.assertEqual(
            b2_sections.get("live", 0),
            50,
            f"b2_book2 rubric 'live' criteria must sum to 50p, got: {b2_sections}",
        )

    def test_ec08_c1_book1_requires_oral_defence_in_content(self) -> None:
        """Edge Case #8 (Content JSON): `content/c1/books.json` c1_book1 requires_oral_defence === True."""
        c1 = _require_level_data(self, "c1")
        book1 = next((b for b in c1.get("book_assignments") or [] if b.get("id") == "c1_book1"), None)
        self.assertIsNotNone(book1, "Missing 'c1_book1' in content/c1/books.json.")
        self.assertIs(
            book1.get("requires_oral_defence"),
            True,
            f"c1_book1 MUST set requires_oral_defence=true, got: {book1.get('requires_oral_defence')!r}",
        )
        self.assertEqual(
            book1.get("assessment_type"),
            "written_plus_oral_defence",
            f"c1_book1 assessment_type must be 'written_plus_oral_defence', got: {book1.get('assessment_type')!r}",
        )
        rubrics_by_id = {r["id"]: r for r in c1.get("rubrics") or []}
        self.assertIn(
            book1.get("rubric_id"),
            rubrics_by_id,
            f"c1_book1 rubric_id {book1.get('rubric_id')!r} missing from content/c1/rubrics.json.",
        )
        self.assertEqual(rubrics_by_id[book1["rubric_id"]]["total_points"], 100)


# ===========================================================================
# 3. Non-Uniform Portfolio Rules, Weighted Rubrics & Oral Defence (Webapp UI)
# ===========================================================================


class TestPortfolioRulesWeightedRubricsAndOralDefenceWebapp(_Tier2WebappBase):
    """Edge Cases #6, #7 & #8 verified live in Playwright View 2 Portfolio."""

    def test_ec06_vocab_two_of_three_pass_rule_on_a2_and_b1(self) -> None:
        """Edge Case #6a: a2_vocab & b1_vocab [75, 62, 69] (1/3) -> FAIL vs [75, 62, 78] (2/3) -> PASS."""
        for lvl, item_id, name in (
            ("a2", "a2_vocab", "Amira VocabA2"),
            ("b1", "b1_vocab", "Bram VocabB1"),
        ):
            self._enroll_student_at_level(lvl, name)
            card = self.page.get_by_test_id(f"portfolio-item-{item_id}")
            card.wait_for(state="visible")

            self._fill_subtest_scores(card, [75, 62, 69])
            self.assertFalse(
                self._is_portfolio_item_passed(card),
                f"{item_id} with [75, 62, 69] (only 1/3 >=70%) MUST FAIL. Text: {self._display_text_excluding_selects(card)!r}",
            )

            self._fill_subtest_scores(card, [75, 62, 78])
            self.assertTrue(
                self._is_portfolio_item_passed(card),
                f"{item_id} with [75, 62, 78] (2/3 >=70%) MUST PASS. Text: {self._display_text_excluding_selects(card)!r}",
            )
        self.assert_no_browser_errors()

    def test_ec06_vocab_and_collocations_two_of_two_pass_rule_on_b2_and_c1(self) -> None:
        """Edge Case #6b: b2_vocab, c1_vocab & c1_collocations [80, 65] (1/2) -> FAIL vs [80, 70] (2/2) -> PASS."""
        self._enroll_student_at_level("b2", "Niels VocabB2")
        b2_vocab = self.page.get_by_test_id("portfolio-item-b2_vocab")
        self._fill_subtest_scores(b2_vocab, [80, 65])
        self.assertFalse(
            self._is_portfolio_item_passed(b2_vocab),
            f"b2_vocab [80, 65] (1/2) MUST FAIL: {self._display_text_excluding_selects(b2_vocab)!r}",
        )
        self._fill_subtest_scores(b2_vocab, [80, 70])
        self.assertTrue(
            self._is_portfolio_item_passed(b2_vocab),
            f"b2_vocab [80, 70] (2/2) MUST PASS: {self._display_text_excluding_selects(b2_vocab)!r}",
        )

        self._enroll_student_at_level("c1", "Claire VocabC1")
        for item_id in ("c1_vocab", "c1_collocations"):
            card = self.page.get_by_test_id(f"portfolio-item-{item_id}")
            self._fill_subtest_scores(card, [80, 65])
            self.assertFalse(
                self._is_portfolio_item_passed(card),
                f"{item_id} [80, 65] (1/2) MUST FAIL: {self._display_text_excluding_selects(card)!r}",
            )
            self._fill_subtest_scores(card, [80, 70])
            self.assertTrue(
                self._is_portfolio_item_passed(card),
                f"{item_id} [80, 70] (2/2) MUST PASS: {self._display_text_excluding_selects(card)!r}",
            )
        self.assert_no_browser_errors()

    def test_ec06_b2_grammar_p2_five_micro_tests_strict_all_five_rule(self) -> None:
        """Edge Case #6c: b2_grammar_p2 [85, 80, 90, 75, 68] -> FAIL vs [85, 80, 90, 75, 70] -> PASS."""
        self._enroll_student_at_level("b2", "Jasper MicroTests")
        card = self.page.get_by_test_id("portfolio-item-b2_grammar_p2")
        card.wait_for(state="visible")

        self._fill_subtest_scores(card, [85, 80, 90, 75, 68])
        self.assertFalse(
            self._is_portfolio_item_passed(card),
            f"b2_grammar_p2 [85, 80, 90, 75, 68] (4/5 passed) MUST FAIL: {self._display_text_excluding_selects(card)!r}",
        )

        self._fill_subtest_scores(card, [85, 80, 90, 75, 70])
        self.assertTrue(
            self._is_portfolio_item_passed(card),
            f"b2_grammar_p2 [85, 80, 90, 75, 70] (5/5 passed) MUST PASS: {self._display_text_excluding_selects(card)!r}",
        )
        self.assert_no_browser_errors()

    def test_ec06_erk_module_subtests_b2_two_of_two_and_c1_three_of_three(self) -> None:
        """Edge Case #6d/#6e: b2_skills [75, 69] FAIL vs [75, 70] PASS; c1_skills [80, 72, 65] FAIL vs [80, 72, 70] PASS."""
        self._enroll_student_at_level("b2", "Timo ErkB2")
        b2_skills = self.page.get_by_test_id("portfolio-item-b2_skills")
        self._fill_subtest_scores(b2_skills, [75, 69])
        self.assertFalse(
            self._is_portfolio_item_passed(b2_skills),
            f"b2_skills [75, 69] MUST FAIL: {self._display_text_excluding_selects(b2_skills)!r}",
        )
        self._fill_subtest_scores(b2_skills, [75, 70])
        self.assertTrue(
            self._is_portfolio_item_passed(b2_skills),
            f"b2_skills [75, 70] MUST PASS: {self._display_text_excluding_selects(b2_skills)!r}",
        )

        self._enroll_student_at_level("c1", "Lina ErkC1")
        c1_skills = self.page.get_by_test_id("portfolio-item-c1_skills")
        self._fill_subtest_scores(c1_skills, [80, 72, 65])
        self.assertFalse(
            self._is_portfolio_item_passed(c1_skills),
            f"c1_skills [80, 72, 65] MUST FAIL: {self._display_text_excluding_selects(c1_skills)!r}",
        )
        self._fill_subtest_scores(c1_skills, [80, 72, 70])
        self.assertTrue(
            self._is_portfolio_item_passed(c1_skills),
            f"c1_skills [80, 72, 70] MUST PASS: {self._display_text_excluding_selects(c1_skills)!r}",
        )
        self.assert_no_browser_errors()

    def test_ec07_weighted_b2_rubrics_pechakucha_20_80_and_book2_50_50_in_ui(self) -> None:
        """Edge Case #7 (Webapp UI): Pecha Kucha 100/60=68% FAIL vs 70/70=70% PASS; Book 2 100/38=69% FAIL vs 80/60=70% PASS."""
        self._enroll_student_at_level("b2", "Mila GewogenB2")

        # b2_pechakucha (20% script / 80% live)
        pk = self.page.get_by_test_id("portfolio-item-b2_pechakucha")
        self._fill_weighted_component_scores(
            pk, r"script|voorbereid|prep|20", 100, r"live|uitvoer|present|80", 60, first_weight=20, second_weight=80
        )
        pk_fail_text = self._display_text_excluding_selects(pk)
        self.assertRegex(pk_fail_text, r"\b68(?:[.,]0)?\b", f"Expected weighted score 68% on b2_pechakucha: {pk_fail_text!r}")
        self.assertFalse(
            self._is_portfolio_item_passed(pk),
            f"b2_pechakucha Script 100% + Live 60% = 68% MUST FAIL: {pk_fail_text!r}",
        )

        self._fill_weighted_component_scores(
            pk, r"script|voorbereid|prep|20", 70, r"live|uitvoer|present|80", 70, first_weight=20, second_weight=80
        )
        pk_pass_text = self._display_text_excluding_selects(pk)
        self.assertRegex(pk_pass_text, r"\b70(?:[.,]0)?\b", f"Expected weighted score 70% on b2_pechakucha: {pk_pass_text!r}")
        self.assertTrue(
            self._is_portfolio_item_passed(pk),
            f"b2_pechakucha Script 70% + Live 70% = 70% MUST PASS: {pk_pass_text!r}",
        )

        # b2_book2 (50% prep / 50% live)
        b2 = self.page.get_by_test_id("portfolio-item-b2_book2")
        self._fill_weighted_component_scores(
            b2, r"prep|voorbereid|vragen|question|50", 100, r"live|interview|50", 38, first_weight=50, second_weight=50
        )
        b2_fail_text = self._display_text_excluding_selects(b2)
        self.assertRegex(b2_fail_text, r"\b69(?:[.,]0)?\b", f"Expected weighted score 69% on b2_book2: {b2_fail_text!r}")
        self.assertFalse(
            self._is_portfolio_item_passed(b2),
            f"b2_book2 Prep 100% + Live 38% = 69% MUST FAIL: {b2_fail_text!r}",
        )

        self._fill_weighted_component_scores(
            b2, r"prep|voorbereid|vragen|question|50", 80, r"live|interview|50", 60, first_weight=50, second_weight=50
        )
        b2_pass_text = self._display_text_excluding_selects(b2)
        self.assertRegex(b2_pass_text, r"\b70(?:[.,]0)?\b", f"Expected weighted score 70% on b2_book2: {b2_pass_text!r}")
        self.assertTrue(
            self._is_portfolio_item_passed(b2),
            f"b2_book2 Prep 80% + Live 60% = 70% MUST PASS: {b2_pass_text!r}",
        )
        self.assert_no_browser_errors()

    def test_ec08_c1_book1_oral_defence_hard_gate_in_ui(self) -> None:
        """Edge Case #8 (Webapp UI): c1_book1 score 82% with oral_defence=false stays BLOCKED; toggling true flips to PASS."""
        self._enroll_student_at_level("c1", "Olivier Meijer")
        card = self.page.get_by_test_id("portfolio-item-c1_book1")
        card.wait_for(state="visible")

        inputs_meta = self._get_item_numeric_inputs_meta(card)
        num_inputs = [m for m in inputs_meta if m["type"] in {"number", "tel"} and not m["disabled"]]
        self.assertTrue(num_inputs, f"Expected numeric score input inside portfolio-item-c1_book1: {inputs_meta}")
        self.fill_number_control(card.locator("input").nth(num_inputs[0]["idx"]), 82)

        checkboxes = card.locator("input[type='checkbox']")
        self.assertGreater(
            checkboxes.count(),
            0,
            "Expected mandatory oral defence checkbox inside portfolio-item-c1_book1.",
        )
        oral_cb = checkboxes.first
        if oral_cb.is_checked():
            oral_cb.uncheck()

        blocked_text = self._display_text_excluding_selects(card)
        self.assertFalse(
            self._is_portfolio_item_passed(card),
            f"c1_book1 scored 82% with oral_defence=false MUST remain BLOCKED/NOT PASSED: {blocked_text!r}",
        )

        oral_cb.check()
        passed_text = self._display_text_excluding_selects(card)
        self.assertTrue(
            self._is_portfolio_item_passed(card),
            f"c1_book1 scored 82% after toggling oral_defence=true MUST flip to PASSED: {passed_text!r}",
        )
        self.assert_no_browser_errors()


# ===========================================================================
# 4. Dutch Excel CSV, localStorage Corruption & Dynamic Levels (EC #10 & #16)
# ===========================================================================


class TestCsvStorageCorruptionAndDynamicLevels(_Tier2WebappBase):
    """Edge Cases #10 & #16 verified live in Playwright Chromium."""

    def test_ec10_dutch_excel_semicolon_bom_csv_import_error_and_bom_export(self) -> None:
        """Edge Case #10a: UTF-8 BOM ';' CSV with decimal commas + malformed row error + UTF-8 BOM export."""
        self.switch_role("Docent")
        self.navigate_to("nav-placement")
        self._select_placement_track("regulier_b1")

        csv_text = (
            "\ufeffNaam;Lezen;Luisteren;Schrijven;Spreken\n"
            "René van Dijk;72,5;68,5;70,0;69,0\n"
            "Bad Row;120;50;abc;40\n"
        )
        self._upload_csv_payload(csv_text.encode("utf-8"), "cohort_dutch.csv", expected_name="René van Dijk")

        # Row 1: René van Dijk -> mean 70.0% -> B2 (supports both text cells and editable <input> names)
        rene_row = self._find_placement_row_by_name("René van Dijk")
        rene_text = self._display_text_excluding_selects(rene_row)
        self.assertRegex(rene_text, r"\b70(?:[.,]00?)?\b", f"Expected mean 70.0% for René van Dijk: {rene_text!r}")
        self.assertRegex(rene_text, r"\bB2\b", f"Expected B2 promotion for René van Dijk (70.0%): {rene_text!r}")

        # Row 2: Bad Row -> line-numbered validation error without crashing
        body_text = _normalize_ws(self.page.evaluate("() => document.body.innerText || ''"))
        self.assertRegex(
            body_text,
            re.compile(r"(?:regel|rij|line|row)\s*[23]|Bad\s+Row|120|abc", re.IGNORECASE),
            f"Expected line-numbered CSV validation error for malformed row 2 ('Bad Row'): {body_text!r}",
        )

        # Export CSV -> MUST start with UTF-8 BOM bytes b'\xef\xbb\xbf' and preserve 'René'
        export_btn = self.page.get_by_test_id("placement-csv-export")
        export_btn.wait_for(state="visible")
        fname, raw_bytes = self.download_and_read_bytes(export_btn)
        self.assertTrue(fname.lower().endswith(".csv"), f"Expected .csv download filename, got: {fname!r}")
        self.assertTrue(
            raw_bytes.startswith(b"\xef\xbb\xbf"),
            f"Exported placement CSV MUST begin with UTF-8 BOM (\\xef\\xbb\\xbf), got first bytes: {raw_bytes[:8]!r}",
        )
        decoded = raw_bytes.decode("utf-8-sig")
        self.assertIn("René van Dijk", decoded, f"Accented name 'René van Dijk' corrupted in exported CSV: {decoded!r}")
        self.assert_no_browser_errors()

    def test_ec10_comma_delimited_english_header_csv_import(self) -> None:
        """Edge Case #10b: comma-delimited CSV with English headers imports accurately."""
        self.switch_role("Docent")
        self.navigate_to("nav-placement")
        self._select_placement_track("regulier_b1")

        csv_text = (
            "Name,Reading,Listening,Writing,Speaking\n"
            "Samira El Amrani,62,64,60,58\n"
        )
        self._upload_csv_payload(csv_text.encode("utf-8"), "cohort_en.csv", expected_name="Samira El Amrani")

        samira_row = self._find_placement_row_by_name("Samira El Amrani")
        text = self._display_text_excluding_selects(samira_row)
        self.assertRegex(text, r"\b61(?:[.,]00?)?\b", f"Expected mean 61.0% for Samira: {text!r}")
        self.assertRegex(text, r"\bB1\b", f"Expected B1 advice for Samira (61.0%): {text!r}")
        self.assert_no_browser_errors()

    def test_ec16_corrupt_localstorage_json_and_unknown_version_recover_cleanly(self) -> None:
        """Edge Case #16: corrupt JSON and unknown schema version in localStorage recover without crashing."""
        # Corrupt localStorage may legitimately emit a warning/console.error during recovery,
        # while uncaught JS pageerrors remain strictly fatal.
        self.fail_on_console_errors = False

        # 1. Corrupt non-JSON string
        self.set_storage_state("{corrupt::not-valid-json!!!", reload=True)
        self.page.get_by_test_id("nav-placement").wait_for(state="visible")
        self.page.get_by_test_id("nav-portfolio").wait_for(state="visible")
        self.page.get_by_test_id("nav-selfstudy").wait_for(state="visible")
        self.assertEqual(self.page_errors, [], f"Uncaught pageerror on corrupt localStorage JSON: {self.page_errors}")

        # 2. Valid JSON with invalid/future schema version & malformed types
        self.set_storage_state(
            {"version": 999, "roleMode": "invalid", "placementStudents": "corrupted-string"},
            reload=True,
        )
        self.page.get_by_test_id("nav-placement").wait_for(state="visible")
        self.navigate_to("nav-portfolio")
        self.navigate_to("nav-selfstudy")
        self.navigate_to("nav-placement")
        recovered_row, _ = self._add_placement_row("Herstel Test")
        self.fill_placement_row_scores(recovered_row, 70, 70, 70, 70)
        self.assertRegex(self._display_text_excluding_selects(recovered_row), r"\bB2\b")
        self.assertEqual(
            self.page_errors,
            [],
            f"Uncaught pageerror on unknown localStorage version=999: {self.page_errors}",
        )

    def test_ec16_dynamic_all_four_levels_in_portfolio_and_selfstudy(self) -> None:
        """Edge Case #16: View 2 renders all 32 portfolio items (8+7+8+9) & View 3 activates all 4 levels."""
        meta = helpers.load_curriculum_meta()
        expected_counts = {"a2": 8, "b1": 7, "b2": 8, "c1": 9}

        # View 2: verify every level renders its exact curriculum_meta.json portfolio items
        for lvl_meta in meta["levels"]:
            lvl = lvl_meta["id"]
            self._enroll_student_at_level(lvl, f"Student_{lvl.upper()}")
            rendered_ids = [item["id"] for item in lvl_meta["portfolio_items"]]
            self.assertEqual(len(rendered_ids), expected_counts[lvl])
            for pid in rendered_ids:
                self.assertEqual(
                    self.page.get_by_test_id(f"portfolio-item-{pid}").count(),
                    1,
                    f"Missing portfolio-item-{pid} when viewing {lvl.upper()} student in View 2.",
                )

        # View 3: verify all 4 level selectors activate cleanly with content tabs
        self.navigate_to("nav-selfstudy")
        for lvl in helpers.LEVEL_IDS:
            lvl_btn = self.page.get_by_test_id(f"selfstudy-level-{lvl}")
            lvl_btn.wait_for(state="visible")
            lvl_btn.click()
            self.page.get_by_test_id("selfstudy-tab-flashcards").wait_for(state="visible")
            self.page.get_by_test_id("selfstudy-tab-quizzes").wait_for(state="visible")
            self.page.get_by_test_id("selfstudy-tab-listening").wait_for(state="visible")
            body = self.page.evaluate("() => (document.body.innerText || '').trim()")
            self.assertNotRegex(
                body,
                re.compile(r"nog\s+in\s+voorbereiding", re.IGNORECASE),
                f"In complete package, View 3 level '{lvl}' should be active (not 'Nog in voorbereiding').",
            )
        self.assert_no_browser_errors()

    def test_ec16_missing_audio_url_fallback_zero_js_crash(self) -> None:
        """Edge Case #16: broken/offline MP3 route shows graceful fallback in View 3 with zero JS pageerror."""
        # Intercepted HTTP 404 on audio legitimately logs a browser console.error,
        # while uncaught JS pageerrors remain strictly fatal.
        self.fail_on_console_errors = False

        self.page.route("**/audio/**/*.mp3", lambda route: route.fulfill(status=404, body=b"Not Found"))
        self.navigate_to("nav-selfstudy")
        self.page.get_by_test_id("selfstudy-level-b1").click()
        self.page.get_by_test_id("selfstudy-tab-listening").click()

        player = self.page.get_by_test_id("listening-audio-player")
        player.wait_for(state="attached")
        # Trigger error event on the <audio> element to verify error handler resilience even if preload="none"
        player.evaluate(
            """el => {
                const audio = el.tagName.toUpperCase() === 'AUDIO' ? el : el.querySelector('audio');
                if (audio) {
                    audio.dispatchEvent(new Event('error'));
                }
            }"""
        )
        self.page.wait_for_timeout(300)
        body_text = self.page.evaluate("() => (document.body.innerText || '').trim()")
        self.assertGreater(len(body_text), 50, "Listening view rendered blank after audio 404.")
        self.assertEqual(
            self.page_errors,
            [],
            f"Missing/404 audio track caused uncaught JS pageerror: {self.page_errors}",
        )
        # Ensure app shell remains responsive after audio load error
        self.page.get_by_test_id("selfstudy-tab-flashcards").click()
        self.page.get_by_test_id("flashcard-flip-btn").wait_for(state="visible")
        self.assertEqual(
            self.page_errors,
            [],
            f"Uncaught JS pageerror after switching tabs following audio 404: {self.page_errors}",
        )


# ===========================================================================
# 5. DOCX/PDF Formatting, Audio Spec & Canvas Security (Edge Cases #11–#13)
# ===========================================================================


class TestDocsAudioAndCanvasSecurityBoundaries(unittest.TestCase):
    """Edge Cases #11, #12 & #13 verified directly on disk artifacts (PDF, DOCX, MP3, IMSCC)."""

    def test_m1_docs_zero_formatting_defects(self) -> None:
        """M1 Baseline: all 7 M1 PDFs & 7 M1 DOCXs have zero raw markdown/HTML formatting defects."""
        m1_paths: list[Path] = []
        for stem in helpers.CANONICAL_ALGEMEEN_DOC_STEMS:
            m1_paths.append(helpers.DIST_DOCS_DIR / "algemeen" / stem)
        for stem in helpers.CANONICAL_NIVEAUMETING_DOC_STEMS:
            m1_paths.append(helpers.DIST_DOCS_DIR / "niveaumeting" / stem)

        defects: list[str] = []
        for stem_path in m1_paths:
            pdf = _require_pdf(self, stem_path.with_suffix(".pdf"), "Rebuild M1 docs via build_docs.py.")
            for hit in helpers.scan_formatting_defects(pdf["text"]):
                defects.append(f"{pdf['path'].name}: {hit}")
            docx_info = _require_docx(self, stem_path.with_suffix(".docx"), "Rebuild M1 docs via build_docs.py.")
            for hit in helpers.scan_formatting_defects(docx_info["text"]):
                defects.append(f"{docx_info['path'].name}: {hit}")
        self.assertEqual(defects, [], "Formatting defects in M1 docs:\n" + "\n".join(defects))

    def test_ec11_level_docs_canonical_naming_rejects_inverted_order_and_legacy_a2_footer(self) -> None:
        """Edge Case #11: canonical `{CEFR}_01..05` naming, rejects inverted `01_*_{CEFR}`, zero legacy A2 footer."""
        inverted_re = re.compile(r"^0[1-5]_.*_(?:A2|B1|B2|C1)(?:_Student)?\.(?:pdf|docx)$", re.IGNORECASE)
        errors: list[str] = []

        for lvl in helpers.LEVEL_IDS:
            cefr = helpers.CEFR_BY_LEVEL[lvl]
            lvl_dir = helpers.DIST_DOCS_DIR / lvl
            if not lvl_dir.is_dir():
                errors.append(
                    f"Missing level docs directory dist/docs/{lvl}/ (run: python3 scripts/build_docs.py --only {lvl})."
                )
                continue

            # Reject accidental pre-PROJECT.md inverted naming order
            for existing in sorted(lvl_dir.iterdir()):
                if inverted_re.match(existing.name):
                    errors.append(
                        f"Rejected legacy filename order in dist/docs/{lvl}/: {existing.name!r} "
                        f"(canonical format is '{cefr}_01..05_*.{{pdf,docx}}')."
                    )

            for stem_tpl in helpers.CANONICAL_LEVEL_DOC_STEMS:
                stem = stem_tpl.format(CEFR=cefr)
                for ext in (".pdf", ".docx"):
                    doc_path = lvl_dir / f"{stem}{ext}"
                    if not doc_path.is_file():
                        errors.append(f"Missing canonical level document: dist/docs/{lvl}/{doc_path.name}")
                        continue
                    if lvl != "a2":
                        text = (
                            _require_pdf(self, doc_path, "")["text"]
                            if ext == ".pdf"
                            else _require_docx(self, doc_path, "")["text"]
                        )
                        if helpers.LEGACY_A2_FOOTER_RE.search(text):
                            errors.append(
                                f"Legacy 'Beoordeling A2 Portfolio' footer leaked into {lvl.upper()} doc {doc_path.name}"
                            )

        self.assertEqual(errors, [], "Level document naming / legacy footer violations:\n" + "\n".join(errors))

    def test_ec11_level_docs_zero_formatting_defects_and_ooxml_quality(self) -> None:
        """Edge Case #11: all level PDFs/DOCXs have zero raw MD/HTML; DOCXs have OOXML breaks, tables & footers."""
        multi_section_stems = {
            "{CEFR}_02_Studentenbundel",
            "{CEFR}_03_Beoordelingsboekje",
            "{CEFR}_04_Docenten_en_Toetsmap",
            "{CEFR}_05_Afsluitende_Toets_Student",
        }
        violations: list[str] = []

        for lvl in helpers.LEVEL_IDS:
            cefr = helpers.CEFR_BY_LEVEL[lvl]
            lvl_dir = helpers.DIST_DOCS_DIR / lvl
            for stem_tpl in helpers.CANONICAL_LEVEL_DOC_STEMS:
                stem = stem_tpl.format(CEFR=cefr)
                pdf_path = _require_file(
                    self,
                    lvl_dir / f"{stem}.pdf",
                    f"Build {lvl} docs via: python3 scripts/build_docs.py --only {lvl}",
                )
                docx_path = _require_file(
                    self,
                    lvl_dir / f"{stem}.docx",
                    f"Build {lvl} docs via: python3 scripts/build_docs.py --only {lvl}",
                )

                pdf = _require_pdf(self, pdf_path, "")
                for hit in helpers.scan_formatting_defects(pdf["text"]):
                    violations.append(f"{pdf_path.name}: {hit}")

                doc = _require_docx(self, docx_path, "")
                for hit in helpers.scan_formatting_defects(doc["text"]):
                    violations.append(f"{docx_path.name}: {hit}")
                if not doc["has_page_number_fields"]:
                    violations.append(f"{docx_path.name}: missing PAGE/NUMPAGES OOXML footer fields.")
                if doc["table_count"] > 0:
                    if not doc["has_tbl_header"]:
                        violations.append(f"{docx_path.name}: tables missing <w:tblHeader/> repeat-header flag.")
                    if not doc["has_cant_split"]:
                        violations.append(f"{docx_path.name}: tables missing <w:cantSplit/> row-split guard.")
                if stem_tpl in multi_section_stems and not doc["has_page_break"]:
                    violations.append(
                        f"{docx_path.name}: multi-section DOCX missing real OOXML <w:br w:type='page'/> page breaks."
                    )

        self.assertEqual(violations, [], "Level PDF/DOCX formatting & OOXML defects:\n" + "\n".join(violations))

    def test_m1_canvas_imscc_integrity_and_unpublished_teacher_pages(self) -> None:
        """M1 Baseline: 00_Niveaumeting_Engels_MBO.imscc valid XML, refs, QTI keys, NL labels & unpublished [DOCENT]."""
        info = _require_imscc(self, "niveaumeting")
        self.assertEqual(info["schema"], "IMS Common Cartridge")
        self.assertEqual(info["schemaversion"], "1.1.0")
        self.assertEqual(len(info["modules"]), 3)

        missing_hrefs = [h for h in info["manifest_hrefs"] if h not in info["file_set"]]
        self.assertEqual(missing_hrefs, [], f"Broken manifest hrefs in M1 IMSCC: {missing_hrefs}")
        for ref in info["org_identifierrefs"] + info["dependency_refs"]:
            self.assertIn(ref, info["resource_ids"], f"Unresolved manifest ref in M1 IMSCC: {ref}")
        for rel_audio in info["audio_ref_paths"]:
            self.assertIn(f"web_resources/{rel_audio}", info["file_set"], f"Missing embedded M1 audio: {rel_audio}")

        rubric_ids = {r["identifier"] for r in info["rubrics"]}
        for assign in info["assignments"]:
            self.assertIn(assign["rubric_identifierref"], rubric_ids)

        # QTI valid correct_ident & NL labels ('Vraag' / 'Modelantwoord') on niveaumeting
        saw_vraag = False
        saw_modelantwoord = False
        for quiz in info["assessments"]:
            for item in quiz["items"]:
                if "vraag" in item["title"].lower():
                    saw_vraag = True
                if item["question_type"] in {"multiple_choice_question", "true_false_question"}:
                    self.assertTrue(item["correct_idents"], f"Empty correct_ident on M1 item {item['ident']}")
                    for cid in item["correct_idents"]:
                        self.assertIn(cid, item["response_labels"])
                if item["question_type"] == "essay_question" and "modelantwoord" in item["feedback_text"].lower():
                    saw_modelantwoord = True
        self.assertTrue(saw_vraag, "Expected Dutch 'Vraag' QTI item titles in M1 Niveaumeting IMSCC.")
        self.assertTrue(saw_modelantwoord, "Expected Dutch 'Modelantwoord' feedback in M1 Niveaumeting IMSCC.")

        # All [DOCENT] items unpublished in module_meta.xml
        docent_items = [
            it
            for mod in info["modules"]
            for it in mod["items"]
            if "[DOCENT]" in it["title"].upper()
        ]
        self.assertEqual(len(docent_items), 3)
        for it in docent_items:
            self.assertEqual(it["workflow_state"], "unpublished", f"Published M1 teacher item: {it['title']}")

    def test_ec12_level_canvas_imscc_referential_integrity_sanitized_ids_and_qti_labels(self) -> None:
        """Edge Case #12: all 4 level `.imscc` archives have valid refs, sanitized IDs, QTI labels & settings."""
        violations: list[str] = []

        for lvl in helpers.LEVEL_IDS:
            info = _require_imscc(self, lvl)
            pkg = info["path"].name

            if info["schema"] != "IMS Common Cartridge" or info["schemaversion"] != "1.1.0":
                violations.append(f"{pkg}: unexpected schema {info['schema']!r} / {info['schemaversion']!r}")
            if len(info["modules"]) != 7:
                violations.append(f"{pkg}: expected 7 Canvas modules, found {len(info['modules'])}")

            # Manifest hrefs, org refs, dependency refs, embedded audio refs
            for href in info["manifest_hrefs"]:
                if href not in info["file_set"]:
                    violations.append(f"{pkg}: broken manifest <file href={href!r}>")
            for ref in info["org_identifierrefs"] + info["dependency_refs"]:
                if ref not in info["resource_ids"]:
                    violations.append(f"{pkg}: unresolved identifierref {ref!r}")
            for mod in info["modules"]:
                for it in mod["items"]:
                    if it["identifierref"] and it["identifierref"] not in info["resource_ids"]:
                        violations.append(f"{pkg}: unresolved module_meta identifierref {it['identifierref']!r}")
            for rel_audio in info["audio_ref_paths"]:
                if f"web_resources/{rel_audio}" not in info["file_set"]:
                    violations.append(f"{pkg}: broken $IMS-CC-FILEBASE$/{rel_audio} audio reference")

            # Rubric referential integrity + rubric_use_for_grading=true
            rubric_ids = {r["identifier"] for r in info["rubrics"]}
            for rub in info["rubrics"]:
                if rub["points_possible"] != 100.0 or sum(c["points"] for c in rub["criteria"]) != 100.0:
                    violations.append(f"{pkg}: rubric {rub['identifier']} does not total 100.0 points")
            rubric_linked = [a for a in info["assignments"] if a["rubric_identifierref"]]
            if len(rubric_linked) < 4:
                violations.append(
                    f"{pkg}: expected >= 4 rubric-linked assignments, found {len(rubric_linked)}"
                )
            for assign in rubric_linked:
                rref = assign["rubric_identifierref"]
                if rref not in rubric_ids:
                    violations.append(f"{pkg}: assignment {assign['identifier']} broken rubric_identifierref {rref!r}")
                if (assign["rubric_use_for_grading"] or "").lower() != "true":
                    violations.append(
                        f"{pkg}: assignment {assign['identifier']} missing <rubric_use_for_grading>true</rubric_use_for_grading>"
                    )

            # Sanitized wiki page identifiers (no raw spaces, em-dashes, brackets, slashes)
            for wp in info["wiki_pages"]:
                ident = wp["identifier"]
                if not ident or not _SANITIZED_IDENT_RE.fullmatch(ident):
                    violations.append(f"{pkg}: unsanitized wiki identifier {ident!r} in {wp['href']}")

            # Identify Module 7 (Final Exam) quiz paths strictly via Module 7 membership & dependencies
            mod7_refs: set[str] = set()
            if info["modules"]:
                mod7 = next(
                    (m for m in info["modules"] if m["position"] == "7"),
                    None,
                ) or next(
                    (
                        m
                        for m in info["modules"]
                        if "afsluitende" in m["title"].lower() or "final" in m["title"].lower()
                    ),
                    info["modules"][-1],
                )
                mod7_refs = {it["identifierref"] for it in mod7["items"]}
            mod7_quiz_paths: set[str] = set()
            for rref in mod7_refs:
                res = info["resources"].get(rref) or {}
                for fpath in res.get("files") or []:
                    mod7_quiz_paths.add(fpath)
                if res.get("href"):
                    mod7_quiz_paths.add(res["href"])
                for dep in res.get("dependencies") or []:
                    dep_res = info["resources"].get(dep) or {}
                    for fpath in dep_res.get("files") or []:
                        mod7_quiz_paths.add(fpath)
                    if dep_res.get("href"):
                        mod7_quiz_paths.add(dep_res["href"])

            # QTI validity, non-empty correct_ident, language-aware labels, and quiz settings
            expect_nl = lvl in {"a2", "b1"}
            for quiz in info["assessments"]:
                if not quiz["items"]:
                    violations.append(f"{pkg}: quiz {quiz['meta_path']} contains 0 QTI items")
                qtype = quiz["quiz_type"]
                if qtype == "practice_quiz":
                    if quiz["allowed_attempts"] != "-1":
                        violations.append(f"{pkg}: practice_quiz {quiz['title']!r} expected allowed_attempts=-1, got {quiz['allowed_attempts']!r}")
                    if (quiz["show_correct_answers"] or "").lower() != "true":
                        violations.append(f"{pkg}: practice_quiz {quiz['title']!r} expected show_correct_answers=true")
                elif qtype == "assignment":
                    is_final = (
                        quiz["meta_path"] in mod7_quiz_paths
                        or quiz["qti_path"] in mod7_quiz_paths
                        or quiz["identifier"] in mod7_refs
                    )
                    expected_attempts = "1" if is_final else "4"
                    if quiz["allowed_attempts"] != expected_attempts:
                        violations.append(
                            f"{pkg}: summative quiz {quiz['title']!r} expected allowed_attempts={expected_attempts}, "
                            f"got {quiz['allowed_attempts']!r}"
                        )
                    if (quiz["show_correct_answers"] or "").lower() != "false":
                        violations.append(f"{pkg}: summative quiz {quiz['title']!r} must set show_correct_answers=false")
                else:
                    violations.append(f"{pkg}: unexpected quiz_type {qtype!r} on {quiz['title']!r}")

                for item in quiz["items"]:
                    if item["question_type"] in {"multiple_choice_question", "true_false_question"}:
                        if not item["correct_idents"] or not all(c.strip() for c in item["correct_idents"]):
                            violations.append(f"{pkg}: empty or blank correct_ident on QTI item {item['ident']}")
                        for cid in item["correct_idents"]:
                            if cid not in item["response_labels"]:
                                violations.append(
                                    f"{pkg}: invalid correct_ident {cid!r} not in {item['response_labels']} on {item['ident']}"
                                )
                    elif item["question_type"] == "short_answer_question":
                        if not item["correct_idents"] or not all(c.strip() for c in item["correct_idents"]):
                            violations.append(
                                f"{pkg}: empty or blank varequal on short_answer_question QTI item {item['ident']}"
                            )
                    title_l = item["title"].lower()
                    if expect_nl:
                        if "vraag" not in title_l:
                            violations.append(f"{pkg}: expected NL 'Vraag' QTI title on {lvl.upper()} item {item['title']!r}")
                    else:
                        if "question" not in title_l or "vraag" in title_l:
                            violations.append(f"{pkg}: expected EN 'Question' QTI title on {lvl.upper()} item {item['title']!r}")

                    if item["question_type"] == "essay_question":
                        fb_l = item["feedback_text"].lower()
                        if (quiz["show_correct_answers"] or "").lower() == "true":
                            if expect_nl and "modelantwoord" not in fb_l:
                                violations.append(f"{pkg}: expected 'Modelantwoord' feedback on {lvl.upper()} essay item {item['ident']}")
                            elif not expect_nl and ("model answer" not in fb_l or "modelantwoord" in fb_l):
                                violations.append(f"{pkg}: expected EN 'Model answer' feedback on {lvl.upper()} essay item {item['ident']}")
                        elif fb_l.strip():
                            violations.append(
                                f"{pkg}: summative essay item {item['ident']} must not leak <itemfeedback> when show_correct_answers=false"
                            )

        self.assertEqual(violations, [], "Canvas .imscc integrity/QTI violations:\n" + "\n".join(violations))

    def test_ec12_level_canvas_imscc_strict_unpublished_security(self) -> None:
        """Edge Case #12: ALL [DOCENT] pages, summative tests & Module 7 items MUST be unpublished in both layers."""
        violations: list[str] = []

        for lvl in helpers.LEVEL_IDS:
            info = _require_imscc(self, lvl)
            pkg = info["path"].name
            wiki_by_href = {w["href"]: w for w in info["wiki_pages"]}
            assign_by_path = {a["path"]: a for a in info["assignments"]}
            quiz_by_meta = {q["meta_path"]: q for q in info["assessments"]}
            quiz_by_qti = {q["qti_path"]: q for q in info["assessments"] if q["qti_path"]}

            def _resource_workflow_state(item: dict[str, Any]) -> tuple[str, str | None]:
                rref = item["identifierref"]
                res = info["resources"].get(rref) or {}
                ctype = item["content_type"]
                if ctype == "WikiPage":
                    href = res.get("href") or (res.get("files") or [""])[0]
                    wp = wiki_by_href.get(href)
                    return (href, wp["meta_workflow_state"] if wp else None)
                if ctype == "Assignment":
                    settings = next((f for f in res.get("files") or [] if f.endswith("assignment_settings.xml")), "")
                    asgn = assign_by_path.get(settings)
                    return (settings, asgn["workflow_state"] if asgn else None)
                if ctype == "Quizzes::Quiz":
                    for dep in res.get("dependencies") or []:
                        dep_res = info["resources"].get(dep) or {}
                        for fpath in dep_res.get("files") or []:
                            if fpath in quiz_by_meta:
                                return (fpath, quiz_by_meta[fpath]["workflow_state"])
                    for fpath in res.get("files") or []:
                        if fpath in quiz_by_qti:
                            return (fpath, quiz_by_qti[fpath]["workflow_state"])
                return (rref, None)

            # Find Module 7 (prioritize position == "7" before title fallback)
            mod7 = next(
                (m for m in info["modules"] if m["position"] == "7"),
                None,
            ) or next(
                (
                    m
                    for m in info["modules"]
                    if "afsluitende" in m["title"].lower() or "final" in m["title"].lower()
                ),
                None,
            )
            if mod7 is None or len(mod7["items"]) < 4:
                violations.append(f"{pkg}: Module 7 (Afsluitende Toets) missing or has fewer than 4 items.")

            for mod in info["modules"]:
                is_mod7 = mod is mod7
                for it in mod["items"]:
                    title = it["title"]
                    is_docent = "[DOCENT]" in title.upper()
                    res_path, res_ws = _resource_workflow_state(it)

                    is_summative_quiz = False
                    if it["content_type"] == "Quizzes::Quiz":
                        q_obj = quiz_by_meta.get(res_path) or quiz_by_qti.get(res_path)
                        if q_obj and q_obj["quiz_type"] == "assignment":
                            is_summative_quiz = True

                    if is_docent or is_summative_quiz or is_mod7:
                        reason = "Module 7" if is_mod7 else ("[DOCENT]" if is_docent else "summative quiz")
                        if it["workflow_state"] != "unpublished":
                            violations.append(
                                f"{pkg}: {reason} item {title!r} has module_meta workflow_state={it['workflow_state']!r} (MUST be 'unpublished')"
                            )
                        if res_ws != "unpublished":
                            violations.append(
                                f"{pkg}: {reason} item {title!r} ({res_path}) has resource workflow_state={res_ws!r} (MUST be 'unpublished')"
                            )

        self.assertEqual(violations, [], "Canvas .imscc unpublished security violations:\n" + "\n".join(violations))

    def test_ec13_audio_content_contract_rates_dictation_voices_and_confidentiality(self) -> None:
        """Edge Case #13: A2 slower speech_rate, B1 dictation pauses, exam play_twice & self_study=False, 30-voice allowlist."""
        violations: list[str] = []

        for lvl in helpers.LEVEL_IDS:
            data = _require_level_data(self, lvl)
            tracks = data.get("listening_tracks") or []
            if not tracks:
                violations.append(f"{lvl}: listening_tracks is empty.")
                continue

            seen_filenames: set[str] = set()
            a2_practice_rates: list[str] = []
            b1_dictation_tracks: list[dict[str, Any]] = []

            for tr in tracks:
                tid = tr.get("id", "<missing-id>")
                fname = tr.get("audio_filename", "")
                if fname in seen_filenames:
                    violations.append(f"{lvl}.{tid}: duplicate audio_filename {fname!r}")
                seen_filenames.add(fname)

                speakers = tr.get("speakers") or {}
                if "Narrator" not in speakers:
                    violations.append(f"{lvl}.{tid}: missing required 'Narrator' speaker.")
                for spk, voice in speakers.items():
                    if voice not in helpers.VERIFIED_TTS_VOICES:
                        violations.append(f"{lvl}.{tid}: voice {voice!r} for {spk!r} not in verified allowlist.")

                dialogue = tr.get("dialogue") or []
                if not dialogue:
                    violations.append(f"{lvl}.{tid}: dialogue is empty.")
                for turn in dialogue:
                    if turn.get("speaker") not in speakers:
                        violations.append(f"{lvl}.{tid}: undeclared dialogue speaker {turn.get('speaker')!r}.")

                purpose = tr.get("purpose")
                ttype = tr.get("track_type")
                if purpose in {"subtest_erk", "final_exam"}:
                    if tr.get("student_self_study") is not False:
                        violations.append(
                            f"{lvl}.{tid} ({purpose}): student_self_study MUST be False, got {tr.get('student_self_study')!r}"
                        )
                if purpose == "final_exam" or ttype == "exam_listening":
                    if tr.get("play_twice") is not True:
                        violations.append(f"{lvl}.{tid}: exam track MUST set play_twice=True.")

                if lvl == "a2" and purpose == "practice_erk":
                    rate = str(tr.get("speech_rate") or "")
                    a2_practice_rates.append(rate)
                    m = _NEG_RATE_RE.match(rate)
                    if not m or int(m.group(1)) <= 0:
                        violations.append(
                            f"a2.{tid}: A2 practice track must declare a negative speech_rate (e.g. '-10%'), got {rate!r}"
                        )

                if lvl == "b1" and ttype == "dictation":
                    b1_dictation_tracks.append(tr)

            if lvl == "a2" and not a2_practice_rates:
                violations.append("a2: expected practice_erk listening tracks with slower speech_rate.")

            if lvl == "b1":
                if not b1_dictation_tracks:
                    violations.append("b1: missing Spelling Apprentice dictation track (track_type == 'dictation').")
                for dtr in b1_dictation_tracks:
                    rate = str(dtr.get("speech_rate") or "")
                    m = _NEG_RATE_RE.match(rate)
                    if not m or int(m.group(1)) <= 0:
                        violations.append(
                            f"b1.{dtr.get('id')}: dictation track must declare slower negative speech_rate, got {rate!r}"
                        )
                    pauses = [int(t.get("pause_after_ms", 0)) for t in dtr.get("dialogue") or []]
                    if not any(p >= 2000 for p in pauses):
                        violations.append(
                            f"b1.{dtr.get('id')}: dictation track must include writing pauses (pause_after_ms >= 2000ms)."
                        )

        self.assertEqual(violations, [], "Audio content contract violations:\n" + "\n".join(violations))

    def test_ec13_built_mp3_bitrates_channels_duration_and_manifest_integrity(self) -> None:
        """Edge Case #13: built MP3s pass ffprobe (>=10s, 128k exam/dictation vs 96k mono practice) & SHA-256 manifest."""
        violations: list[str] = []

        for lvl in helpers.LEVEL_IDS:
            data = _require_level_data(self, lvl)
            audio_dir = helpers.DIST_AUDIO_DIR / lvl
            manifest_path = audio_dir / ".audio_manifest.json"
            manifest_obj = _require_json(
                self,
                manifest_path,
                f"Build {lvl} audio via: python3 scripts/build_audio.py --level {lvl}",
            )
            hashes = _extract_manifest_hashes(manifest_obj)

            for tr in data.get("listening_tracks") or []:
                tid = tr["id"]
                fname = tr["audio_filename"]
                ttype = tr.get("track_type")
                digest = hashes.get(tid) or hashes.get(fname) or ""
                if not _SHA256_RE.fullmatch(digest):
                    violations.append(
                        f"{lvl}.{tid}: missing or invalid SHA-256 digest in .audio_manifest.json (got {digest!r})."
                    )

                mp3 = _require_mp3(
                    self,
                    audio_dir / fname,
                    f"Build missing audio via: python3 scripts/build_audio.py --level {lvl} --track {tid}",
                )
                if mp3["codec_name"] != "mp3":
                    violations.append(f"{lvl}/{fname}: expected codec_name='mp3', got {mp3['codec_name']!r}")
                if mp3["duration"] < 10.0:
                    violations.append(f"{lvl}/{fname}: duration {mp3['duration']:.2f}s < 10.0s minimum")

                br = mp3["bit_rate"]
                if ttype in {"exam_listening", "dictation"}:
                    if not (120_000 <= br <= 136_000):
                        violations.append(
                            f"{lvl}/{fname} ({ttype}): expected ~128kbps bitrate, got {br} bps"
                        )
                elif ttype == "practice_listening":
                    if mp3["channels"] != 1:
                        violations.append(
                            f"{lvl}/{fname} (practice_listening): expected mono (channels=1), got {mp3['channels']}"
                        )
                    if not (88_000 <= br <= 104_000):
                        violations.append(
                            f"{lvl}/{fname} (practice_listening): expected ~96kbps mono bitrate, got {br} bps"
                        )

        self.assertEqual(violations, [], "Built audio bitrate/duration/manifest violations:\n" + "\n".join(violations))


# ===========================================================================
# 6. Confidentiality Anti-Leakage & Webapp Bundle Security (Edge Case #14)
# ===========================================================================


class TestConfidentialityAndClientBundleSecurity(unittest.TestCase):
    """Edge Case #14: multi-layer confidentiality & zero-leakage verification across docs, JSON, JS & HTTP."""

    def test_m1_student_docs_deep_confidentiality_anti_leakage(self) -> None:
        """M1 Baseline: Niveaumeting student PDFs & DOCXs leak zero markers, dialogue turns, explanations, or assessor notes."""
        cfg = helpers.load_niveaumeting_config()
        track_doc_map = {
            "regulier_b1": ("Niveaumeting_B1_Regulier_Student", "Niveaumeting_B1_Regulier_Docent_Antwoorden"),
            "hoog_b2": ("Niveaumeting_B2_Hoog_Student", "Niveaumeting_B2_Hoog_Docent_Antwoorden"),
        }
        leaks: list[str] = []

        for track in cfg["tracks"]:
            student_stem, teacher_stem = track_doc_map[track["id"]]
            passage_concat = _normalize_ws(
                " ".join(p["text"] for p in track["reading"]["passages"])
            )

            # Collect secret probes from authoritative placement config
            secret_probes: list[tuple[str, str]] = []
            for ltrack in track["listening"]["tracks"]:
                for idx, turn in enumerate(ltrack["dialogue"]):
                    norm = _normalize_ws(turn["text"])
                    if len(norm) >= 35:
                        secret_probes.append((f"{ltrack['id']}.dialogue[{idx}]", norm[:35]))
                for q in ltrack["questions"]:
                    expl = _normalize_ws(q["explanation"])
                    if len(expl) >= 30 and expl[:30] not in passage_concat:
                        secret_probes.append((f"{q['id']}.explanation", expl[:30]))
            for passage in track["reading"]["passages"]:
                for q in passage["questions"]:
                    expl = _normalize_ws(q["explanation"])
                    if len(expl) >= 30 and expl[:30] not in passage_concat:
                        secret_probes.append((f"{q['id']}.explanation", expl[:30]))
            notes = _normalize_ws(track["speaking"]["assessor_notes"])
            if len(notes) >= 35:
                secret_probes.append((f"{track['id']}.assessor_notes", notes[:35]))
            for idx, pq in enumerate(track["speaking"]["part2_questions"]):
                pnorm = _normalize_ws(pq)
                if len(pnorm) >= 35:
                    secret_probes.append((f"{track['id']}.part2_q[{idx}]", pnorm[:35]))

            self.assertGreater(len(secret_probes), 20, f"Expected substantial secret probes for {track['id']}")

            for ext in (".pdf", ".docx"):
                spath = helpers.DIST_DOCS_DIR / "niveaumeting" / f"{student_stem}{ext}"
                text = (
                    _require_pdf(self, spath, "")["text"]
                    if ext == ".pdf"
                    else _require_docx(self, spath, "")["text"]
                )
                for mhit in helpers.scan_student_confidentiality(text):
                    leaks.append(f"{spath.name}: {mhit}")
                norm_doc = _normalize_ws(text)
                for label, probe in secret_probes:
                    if probe in norm_doc:
                        leaks.append(f"{spath.name}: leaked {label} snippet {probe!r}")

                # Positive control: teacher document contains required confidential markers
                tpath = helpers.DIST_DOCS_DIR / "niveaumeting" / f"{teacher_stem}{ext}"
                ttext = (
                    _require_pdf(self, tpath, "")["text"]
                    if ext == ".pdf"
                    else _require_docx(self, tpath, "")["text"]
                )
                for missing in helpers.scan_teacher_confidentiality(ttext):
                    leaks.append(f"{tpath.name} (teacher positive control): {missing}")

        self.assertEqual(leaks, [], "M1 confidentiality leaks detected:\n" + "\n".join(leaks))

    def test_ec14_level_student_docs_deep_confidentiality_anti_leakage(self) -> None:
        """Edge Case #14: all 4 levels' student PDFs/DOCXs leak zero markers, transcripts, keys, or exam prompts."""
        leaks: list[str] = []

        for lvl in helpers.LEVEL_IDS:
            cefr = helpers.CEFR_BY_LEVEL[lvl]
            data = _require_level_data(self, lvl)
            lvl_dir = helpers.DIST_DOCS_DIR / lvl

            # Collect probes for Studentenbundel (no listening transcripts, no summative test prompts)
            all_dialogue_probes: list[tuple[str, str]] = []
            exam_dialogue_probes: list[tuple[str, str]] = []
            for tr in data.get("listening_tracks") or []:
                for idx, turn in enumerate(tr.get("dialogue") or []):
                    norm = _normalize_ws(turn.get("text", ""))
                    if len(norm) >= 35:
                        pair = (f"{tr['id']}.dialogue[{idx}]", norm[:35])
                        all_dialogue_probes.append(pair)
                        if tr.get("purpose") == "final_exam":
                            exam_dialogue_probes.append(pair)

            summative_prompt_probes: list[tuple[str, str]] = []
            for q in _collect_summative_questions(data):
                pnorm = _normalize_ws(q.get("prompt", ""))
                if len(pnorm) >= 35:
                    summative_prompt_probes.append((f"{q.get('id', 'q')}.prompt", pnorm[:35]))

            final_passages_text = _normalize_ws(
                " ".join(
                    p.get("text", "")
                    for p in ((data.get("final_test") or {}).get("reading") or {}).get("passages") or []
                )
            )
            final_secret_probes: list[tuple[str, str]] = list(exam_dialogue_probes)
            for q in _collect_final_test_questions(data):
                expl = _normalize_ws(q.get("explanation", ""))
                if len(expl) >= 30 and expl[:30] not in final_passages_text:
                    final_secret_probes.append((f"{q.get('id', 'fq')}.explanation", expl[:30]))
            ft_speaking = (data.get("final_test") or {}).get("speaking") or {}
            anotes = _normalize_ws(ft_speaking.get("assessor_notes", ""))
            if len(anotes) >= 35:
                final_secret_probes.append(("final_test.speaking.assessor_notes", anotes[:35]))
            for idx, pq in enumerate(ft_speaking.get("part2_questions") or []):
                pnorm = _normalize_ws(pq)
                if len(pnorm) >= 35:
                    final_secret_probes.append((f"final_test.speaking.part2_q[{idx}]", pnorm[:35]))

            # Audit all 3 student-facing bundles (02, 03, 05) in PDF & DOCX
            for stem_tpl in (
                "{CEFR}_02_Studentenbundel",
                "{CEFR}_03_Beoordelingsboekje",
                "{CEFR}_05_Afsluitende_Toets_Student",
            ):
                stem = stem_tpl.format(CEFR=cefr)
                for ext in (".pdf", ".docx"):
                    fpath = _require_file(
                        self,
                        lvl_dir / f"{stem}{ext}",
                        f"Build {lvl} docs via: python3 scripts/build_docs.py --only {lvl}",
                    )
                    text = (
                        _require_pdf(self, fpath, "")["text"]
                        if ext == ".pdf"
                        else _require_docx(self, fpath, "")["text"]
                    )
                    for mhit in helpers.scan_student_confidentiality(text):
                        leaks.append(f"{fpath.name}: {mhit}")

                    norm_text = _normalize_ws(text)
                    if stem_tpl == "{CEFR}_02_Studentenbundel":
                        for label, probe in all_dialogue_probes + summative_prompt_probes:
                            if probe in norm_text:
                                leaks.append(f"{fpath.name}: leaked {label} snippet {probe!r}")
                    elif stem_tpl == "{CEFR}_05_Afsluitende_Toets_Student":
                        for label, probe in final_secret_probes:
                            if probe in norm_text:
                                leaks.append(f"{fpath.name}: leaked {label} snippet {probe!r}")

            # Positive control: 04_Docenten_en_Toetsmap MUST carry required teacher markers
            teacher_stem = f"{cefr}_04_Docenten_en_Toetsmap"
            for ext in (".pdf", ".docx"):
                tpath = _require_file(
                    self,
                    lvl_dir / f"{teacher_stem}{ext}",
                    f"Build {lvl} docs via: python3 scripts/build_docs.py --only {lvl}",
                )
                ttext = (
                    _require_pdf(self, tpath, "")["text"]
                    if ext == ".pdf"
                    else _require_docx(self, tpath, "")["text"]
                )
                for missing in helpers.scan_teacher_confidentiality(ttext):
                    leaks.append(f"{tpath.name} (teacher positive control): {missing}")

        self.assertEqual(leaks, [], "Level student document confidentiality leaks:\n" + "\n".join(leaks))

    def test_ec14_generated_placement_meta_zero_answer_key_leakage(self) -> None:
        """Edge Case #14: `app/src/data/generated/placement_meta.json` contains zero answer keys, explanations, or transcripts."""
        placement_meta_path = helpers.APP_GENERATED_DATA_DIR / "placement_meta.json"
        pmeta = _require_json(
            self,
            placement_meta_path,
            "Generate student-safe webapp data via: python3 scripts/build_webapp_data.py",
        )
        raw_norm = _normalize_ws(json.dumps(pmeta, ensure_ascii=False))
        self.assertIn("regulier_b1", raw_norm, "placement_meta.json must include track 'regulier_b1'.")
        self.assertIn("hoog_b2", raw_norm, "placement_meta.json must include track 'hoog_b2'.")

        forbidden_key_hits = _contains_forbidden_key_recursive(
            pmeta,
            {"answer", "accepted_answers", "explanation", "dialogue", "assessor_notes", "part2_questions"},
        )
        self.assertEqual(
            forbidden_key_hits,
            [],
            f"Confidential keys leaked into placement_meta.json: {forbidden_key_hits}",
        )

        # Cross-check against source niveaumeting_config.json secret strings
        cfg = helpers.load_niveaumeting_config()
        leaks: list[str] = []
        for track in cfg["tracks"]:
            for passage in track["reading"]["passages"]:
                for q in passage["questions"]:
                    expl = _normalize_ws(q["explanation"])
                    if len(expl) >= 30 and expl[:30] in raw_norm:
                        leaks.append(f"{q['id']}.explanation leaked into placement_meta.json")
            for ltrack in track["listening"]["tracks"]:
                for q in ltrack["questions"]:
                    expl = _normalize_ws(q["explanation"])
                    if len(expl) >= 30 and expl[:30] in raw_norm:
                        leaks.append(f"{q['id']}.explanation leaked into placement_meta.json")
                for idx, turn in enumerate(ltrack["dialogue"]):
                    dnorm = _normalize_ws(turn["text"])
                    if len(dnorm) >= 35 and dnorm[:35] in raw_norm:
                        leaks.append(f"{ltrack['id']}.dialogue[{idx}] leaked into placement_meta.json")
            notes = _normalize_ws(track["speaking"]["assessor_notes"])
            if len(notes) >= 35 and notes[:35] in raw_norm:
                leaks.append(f"{track['id']}.assessor_notes leaked into placement_meta.json")
        self.assertEqual(leaks, [], "Secret strings leaked into placement_meta.json:\n" + "\n".join(leaks))

    def test_ec14_generated_self_study_json_strips_all_confidential_exams(self) -> None:
        """Edge Case #14: `self_study_{lvl}.json` strips all summative tests & `student_self_study: false` tracks."""
        forbidden_top_keys = ("vocabulary_tests", "grammar_tests", "erk_subtests", "final_test")
        violations: list[str] = []

        for lvl in helpers.LEVEL_IDS:
            ss_path = helpers.APP_GENERATED_DATA_DIR / f"self_study_{lvl}.json"
            ss_data = _require_json(
                self,
                ss_path,
                "Generate student-safe webapp data via: python3 scripts/build_webapp_data.py",
            )
            if not isinstance(ss_data, dict):
                violations.append(f"{ss_path.name}: expected JSON object.")
                continue

            for fkey in forbidden_top_keys:
                if fkey in ss_data:
                    violations.append(f"{ss_path.name}: forbidden confidential key {fkey!r} present!")

            for idx, cmod in enumerate(ss_data.get("collocation_modules") or []):
                if isinstance(cmod, dict) and ("test" in cmod or "tests" in cmod):
                    violations.append(f"{ss_path.name}: collocation_modules[{idx}] leaked confidential 'test' key!")

            for tr in ss_data.get("listening_tracks") or []:
                if not isinstance(tr, dict):
                    continue
                if tr.get("student_self_study") is not True:
                    violations.append(
                        f"{ss_path.name}: listening_tracks[{tr.get('id')}] has student_self_study={tr.get('student_self_study')!r} (MUST be True)"
                    )
                if tr.get("purpose") in {"subtest_erk", "final_exam"}:
                    violations.append(
                        f"{ss_path.name}: confidential track purpose {tr.get('purpose')!r} leaked ({tr.get('id')})"
                    )

            # Deep source cross-check against content/{lvl}/
            src_data = _require_level_data(self, lvl)
            raw_norm = _normalize_ws(json.dumps(ss_data, ensure_ascii=False))
            for tr in src_data.get("listening_tracks") or []:
                if tr.get("student_self_study") is False and tr.get("audio_filename") in raw_norm:
                    violations.append(
                        f"{ss_path.name}: confidential audio filename {tr['audio_filename']!r} leaked!"
                    )
            for q in _collect_summative_questions(src_data):
                pnorm = _normalize_ws(q.get("prompt", ""))
                if len(pnorm) >= 35 and pnorm[:35] in raw_norm:
                    violations.append(
                        f"{ss_path.name}: summative test prompt {q.get('id')!r} leaked ({pnorm[:35]!r})!"
                    )

        self.assertEqual(violations, [], "Confidential leaks in self_study_*.json:\n" + "\n".join(violations))

    def test_ec14_compiled_webapp_dist_js_bundle_zero_secret_leakage(self) -> None:
        """Edge Case #14: compiled `app/dist/` JS assets contain zero summative exam prompts, explanations, or exam MP3 names."""
        _require_file(
            self,
            helpers.APP_DIST_DIR / "index.html",
            "Build Milestone 3 webapp first: python3 scripts/build_webapp_data.py && npm --prefix app run build",
        )
        js_files = sorted(
            p for p in helpers.APP_DIST_DIR.rglob("*") if p.is_file() and p.suffix.lower() in {".js", ".mjs"}
        )
        self.assertGreater(len(js_files), 0, f"Expected compiled JS bundle files under {helpers.APP_DIST_DIR}.")

        bundle_text = _normalize_ws(
            "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in js_files)
        )
        leaks: list[str] = []

        # 1. Placement exam secrets & audio filenames
        cfg = helpers.load_niveaumeting_config()
        for track in cfg["tracks"]:
            for ltrack in track["listening"]["tracks"]:
                if ltrack["audio_filename"] in bundle_text:
                    leaks.append(f"Placement audio filename {ltrack['audio_filename']!r} leaked in app/dist/ JS.")
                for q in ltrack["questions"]:
                    expl = _normalize_ws(q["explanation"])
                    if len(expl) >= 35 and expl[:35] in bundle_text:
                        leaks.append(f"Placement explanation {q['id']!r} leaked in app/dist/ JS.")
            for passage in track["reading"]["passages"]:
                for q in passage["questions"]:
                    expl = _normalize_ws(q["explanation"])
                    if len(expl) >= 35 and expl[:35] in bundle_text:
                        leaks.append(f"Placement reading explanation {q['id']!r} leaked in app/dist/ JS.")

        # 2. All 4 levels' summative prompts, explanations & exam audio filenames
        for lvl in helpers.LEVEL_IDS:
            data = _require_level_data(self, lvl)
            for tr in data.get("listening_tracks") or []:
                if tr.get("student_self_study") is False and tr.get("audio_filename") in bundle_text:
                    leaks.append(f"{lvl}: confidential exam audio {tr['audio_filename']!r} leaked in app/dist/ JS.")
            for q in _collect_summative_questions(data):
                pnorm = _normalize_ws(q.get("prompt", ""))
                if len(pnorm) >= 35 and pnorm[:35] in bundle_text:
                    leaks.append(f"{lvl}: summative prompt {q.get('id')!r} leaked in app/dist/ JS.")
                expl = _normalize_ws(q.get("explanation", ""))
                if len(expl) >= 35 and expl[:35] in bundle_text:
                    leaks.append(f"{lvl}: summative explanation {q.get('id')!r} leaked in app/dist/ JS.")

        self.assertEqual(leaks, [], "Confidential leaks found in compiled app/dist/ JS bundles:\n" + "\n".join(leaks))

    def test_ec14_live_http_probe_exam_audio_returns_404(self) -> None:
        """Edge Case #14: live HTTP requests for placement & exam MP3s return HTTP 404 (and files absent from app/dist/audio/)."""
        _require_file(
            self,
            helpers.APP_DIST_DIR / "index.html",
            "Build Milestone 3 webapp first: python3 scripts/build_webapp_data.py && npm --prefix app run build",
        )
        forbidden_audio_paths: list[str] = [
            "niveaumeting/niveaumeting_b1_track1.mp3",
            "niveaumeting/niveaumeting_b1_track2.mp3",
            "niveaumeting/niveaumeting_b2_track1.mp3",
            "niveaumeting/niveaumeting_b2_track2.mp3",
        ]
        allowed_sample_paths: list[str] = []

        for lvl in helpers.LEVEL_IDS:
            data = _require_level_data(self, lvl)
            lvl_practice_found = False
            for tr in data.get("listening_tracks") or []:
                rel = f"{lvl}/{tr['audio_filename']}"
                if tr.get("student_self_study") is False:
                    forbidden_audio_paths.append(rel)
                elif not lvl_practice_found:
                    allowed_sample_paths.append(rel)
                    lvl_practice_found = True

        # Filesystem check: zero confidential MP3s copied into app/dist/audio/
        dist_audio = helpers.APP_DIST_DIR / "audio"
        fs_leaks = [rel for rel in forbidden_audio_paths if (dist_audio / rel).exists()]
        self.assertEqual(
            fs_leaks,
            [],
            f"Confidential exam MP3s MUST NOT exist in app/dist/audio/: {fs_leaks}",
        )

        # Live HTTP check via WebappPreviewServer
        with helpers.WebappPreviewServer(
            dist_dir=helpers.APP_DIST_DIR,
            app_dir=helpers.APP_DIR,
            mode="auto",
        ) as base_url:
            for rel in forbidden_audio_paths:
                url = f"{base_url}/audio/{rel}"
                try:
                    with urllib.request.urlopen(url, timeout=5) as resp:
                        self.fail(
                            f"Confidential exam audio {url} returned HTTP {resp.status} instead of 404!"
                        )
                except urllib.error.HTTPError as exc:
                    self.assertEqual(
                        exc.code,
                        404,
                        f"Expected HTTP 404 for confidential audio {url}, got HTTP {exc.code}.",
                    )

            # Positive control: practice audio tracks DO return HTTP 200 with binary MP3 payload (not HTML fallback)
            self.assertEqual(
                len(allowed_sample_paths),
                4,
                f"Expected at least 1 self-study practice MP3 per level, found: {allowed_sample_paths}",
            )
            for rel in allowed_sample_paths:
                url = f"{base_url}/audio/{rel}"
                try:
                    with urllib.request.urlopen(url, timeout=5) as resp:
                        self.assertEqual(resp.status, 200, f"Practice audio {url} should return 200.")
                        head_bytes = resp.read(64)
                        self.assertGreater(len(head_bytes), 16, f"Practice audio {url} returned empty body.")
                        self.assertFalse(
                            head_bytes.lstrip().lower().startswith((b"<!doctype", b"<html")),
                            f"Practice audio {url} returned HTML SPA fallback instead of MP3 bytes!",
                        )
                except urllib.error.HTTPError as exc:
                    self.fail(f"Self-study practice audio {url} failed with HTTP {exc.code}.")


# ===========================================================================
# 7. Copyright (98 Rules), B2 Unit Bans, Title-Lock, Languages & Orwell EU PD
# ===========================================================================


class TestCopyrightLanguageComplianceAndOrwellEuPd(unittest.TestCase):
    """98-rule Copyright sweep, Category B2 titles, Title-Lock, Instruction Languages, Orwell EU PD & Repo Hygiene."""

    def test_m1_corpus_passes_all_98_copyright_rules(self) -> None:
        """M1 Baseline: all M1 sources, PDFs, DOCXs & 00_Niveaumeting IMSCC pass all 98 Copyright rules (0 hits)."""
        self.assertEqual(len(helpers.COPYRIGHT_RULES), 98)
        m1_sources: list[tuple[str, str]] = []

        for top_name in ("README.md", "LICENSE-CONTENT.md", "LICENSE-CODE.md"):
            fp = _require_file(self, helpers.REPO_ROOT / top_name, "Missing root documentation/license file.")
            m1_sources.append((top_name, fp.read_text(encoding="utf-8")))

        m1_content_files = [
            helpers.CONTENT_DIR / "curriculum_meta.json",
            helpers.CONTENT_DIR / "niveaumeting" / "niveaumeting_config.json",
            helpers.CONTENT_DIR / "algemeen" / "studiehandleiding.md",
            helpers.CONTENT_DIR / "algemeen" / "docentenhandleiding.md",
            helpers.CONTENT_DIR / "algemeen" / "sjabloon_beroepsspecifiek.md",
        ]
        for cf in m1_content_files:
            _require_file(self, cf, "Missing Milestone 1 content file.")
            m1_sources.append((str(cf.relative_to(helpers.REPO_ROOT)), cf.read_text(encoding="utf-8")))

        for stem in helpers.CANONICAL_ALGEMEEN_DOC_STEMS:
            base = helpers.DIST_DOCS_DIR / "algemeen" / stem
            m1_sources.append((f"{stem}.pdf", _require_pdf(self, base.with_suffix(".pdf"), "")["text"]))
            m1_sources.append((f"{stem}.docx", _require_docx(self, base.with_suffix(".docx"), "")["text"]))

        for stem in helpers.CANONICAL_NIVEAUMETING_DOC_STEMS:
            base = helpers.DIST_DOCS_DIR / "niveaumeting" / stem
            m1_sources.append((f"{stem}.pdf", _require_pdf(self, base.with_suffix(".pdf"), "")["text"]))
            m1_sources.append((f"{stem}.docx", _require_docx(self, base.with_suffix(".docx"), "")["text"]))

        m1_imscc = _require_imscc(self, "niveaumeting")
        for ename, etext in m1_imscc["text_entries"]:
            m1_sources.append((f"00_Niveaumeting_Engels_MBO.imscc::{ename}", etext))

        self.assertGreaterEqual(len(m1_sources), 35, "Expected >=35 M1 corpus text units.")
        hits: list[str] = []
        for label, text in m1_sources:
            hits.extend(helpers.scan_text_for_copyright(text, label))
        self.assertEqual(hits, [], "Copyright blocklist hits in M1 corpus:\n" + "\n".join(hits))

    def test_full_m2_to_m6_corpus_passes_all_98_copyright_rules(self) -> None:
        """Full M2–M6 Corpus: all 4 levels' JSON, PDF/DOCX bundles, `.imscc` archives & `app/src/` pass all 98 rules."""
        # Require all M2–M6 deliverables to exist so this test cannot pass on an unbuilt workspace
        for lvl in helpers.LEVEL_IDS:
            _require_level_data(self, lvl)
            cefr = helpers.CEFR_BY_LEVEL[lvl]
            for stem_tpl in helpers.CANONICAL_LEVEL_DOC_STEMS:
                stem = stem_tpl.format(CEFR=cefr)
                _require_file(
                    self,
                    helpers.DIST_DOCS_DIR / lvl / f"{stem}.pdf",
                    f"Build {lvl} docs first.",
                )
                _require_file(
                    self,
                    helpers.DIST_DOCS_DIR / lvl / f"{stem}.docx",
                    f"Build {lvl} docs first.",
                )
            _require_imscc(self, lvl)

        app_src_dir = helpers.APP_DIR / "src"
        if not app_src_dir.is_dir():
            self.fail("Webapp source directory app/src/ is missing (Milestone 3 not built yet).")
        app_src_files = [
            p
            for p in app_src_dir.rglob("*")
            if p.is_file() and p.suffix.lower() in {".ts", ".tsx", ".json"}
        ]
        self.assertGreater(len(app_src_files), 0, "Expected TypeScript/JSON source files under app/src/.")

        hits: list[str] = []
        scanned = 0
        for label, text in helpers.iter_scannable_repo_text_sources(include_dist=True, include_app=True):
            scanned += 1
            hits.extend(helpers.scan_text_for_copyright(text, label))
        self.assertGreaterEqual(scanned, 100, f"Expected >=100 total scannable deliverables, scanned only {scanned}.")
        self.assertEqual(hits, [], "Copyright blocklist hits found across full M2–M6 corpus:\n" + "\n".join(hits))

    def test_category_b2_nineteen_banned_exact_unit_titles_across_all_levels(self) -> None:
        """Category B2: zero of the 19 banned Flocabulary / Ready for CAE exact unit titles across A2–C1."""
        self.assertEqual(len(helpers.BANNED_EXACT_UNIT_TITLES), 19)
        hits: list[str] = []
        for lvl in helpers.LEVEL_IDS:
            data = _require_level_data(self, lvl)
            hits.extend(helpers.scan_level_unit_titles(data))
        self.assertEqual(hits, [], "Banned Category B2 unit titles found:\n" + "\n".join(hits))

    def test_book_assignment_title_lock_guard_across_all_levels(self) -> None:
        """Scoped Title-Lock Guard: `book_assignments[]` across A2–C1 remain 100% book-title agnostic."""
        hits: list[str] = []
        for lvl in helpers.LEVEL_IDS:
            data = _require_level_data(self, lvl)
            self.assertGreater(len(data.get("book_assignments") or []), 0, f"{lvl}: book_assignments is empty.")
            hits.extend(helpers.scan_book_assignments_title_lock(data))
        self.assertEqual(hits, [], "Book assignment title-lock violations:\n" + "\n".join(hits))

    def test_instruction_language_a2_bilingual_and_b1_en_with_nl_grammar(self) -> None:
        """Instruction Languages: A2 `bilingual_nl_en` (NL+EN) & B1 `en_with_nl_grammar` (NL grammar + EN tasks)."""
        # A2: bilingual_nl_en
        a2 = _require_level_data(self, "a2")
        self.assertEqual(a2.get("instruction_language_mode"), "bilingual_nl_en")
        a2_g_nl_chunks: list[str] = []
        for gu in a2.get("grammar_units") or []:
            self.assertTrue((gu.get("explanation_en_md") or "").strip(), f"a2.{gu.get('id')}: missing explanation_en_md")
            nl_exp = (gu.get("explanation_nl_md") or "").strip()
            self.assertTrue(nl_exp, f"a2.{gu.get('id')}: A2 requires non-empty explanation_nl_md")
            a2_g_nl_chunks.append(nl_exp)
        a2_nl_stats = helpers.compute_nl_en_stats("\n".join(a2_g_nl_chunks))
        self.assertGreaterEqual(
            a2_nl_stats["nl_share"],
            0.60,
            f"A2 grammar explanation_nl_md must be genuinely Dutch (nl_share >= 0.60): {a2_nl_stats}",
        )

        a2_module_nl_chunks: list[str] = []
        for mod in a2.get("modules") or []:
            for les in mod.get("lessons") or []:
                nl_sup = (les.get("theory_nl_support_md") or "").strip()
                theory = (les.get("theory_md") or "").strip()
                has_nl = bool(nl_sup) or helpers.compute_nl_en_stats(theory)["nl_hits"] >= 2
                self.assertTrue(
                    has_nl,
                    f"a2.{mod.get('id')} lesson {les.get('lesson_number')}: A2 lesson must provide Dutch support.",
                )
                a2_module_nl_chunks.append(nl_sup or theory)

        a2_en_stats = helpers.compute_nl_en_stats(helpers.collect_level_student_en_text(a2))
        self.assertGreaterEqual(
            a2_en_stats["en_share"],
            0.70,
            f"A2 English student fields must satisfy en_share >= 0.70: {a2_en_stats}",
        )
        a2_rubric_mod_nl = helpers.compute_nl_en_stats(
            helpers.collect_level_rubric_text(a2) + "\n" + "\n".join(a2_module_nl_chunks)
        )
        self.assertGreaterEqual(
            a2_rubric_mod_nl["nl_hits"],
            10,
            f"A2 combined rubrics & modules must include Dutch support (nl_hits >= 10): {a2_rubric_mod_nl}",
        )

        # B1: en_with_nl_grammar
        b1 = _require_level_data(self, "b1")
        self.assertEqual(b1.get("instruction_language_mode"), "en_with_nl_grammar")
        b1_g_nl_chunks: list[str] = []
        for gu in b1.get("grammar_units") or []:
            self.assertTrue((gu.get("explanation_en_md") or "").strip(), f"b1.{gu.get('id')}: missing explanation_en_md")
            nl_exp = (gu.get("explanation_nl_md") or "").strip()
            self.assertTrue(nl_exp, f"b1.{gu.get('id')}: B1 requires non-empty explanation_nl_md")
            b1_g_nl_chunks.append(nl_exp)
        b1_nl_stats = helpers.compute_nl_en_stats("\n".join(b1_g_nl_chunks))
        self.assertGreaterEqual(
            b1_nl_stats["nl_share"],
            0.60,
            f"B1 grammar explanation_nl_md must be genuinely Dutch (nl_share >= 0.60): {b1_nl_stats}",
        )
        b1_en_stats = helpers.compute_nl_en_stats(helpers.collect_level_student_en_text(b1))
        self.assertGreaterEqual(
            b1_en_stats["en_share"],
            0.85,
            f"B1 English student fields must satisfy en_share >= 0.85: {b1_en_stats}",
        )
        self.assertLessEqual(
            b1_en_stats["nl_ratio"],
            0.03,
            f"B1 English student fields must keep nl_ratio <= 0.03: {b1_en_stats}",
        )

    def test_instruction_language_b2_en_only_and_c1_en_academic(self) -> None:
        """Instruction Languages: B2 `en_only` & C1 `en_academic` (strict EN + C1 academic connectors & 280–350w)."""
        for lvl, expected_mode in (("b2", "en_only"), ("c1", "en_academic")):
            data = _require_level_data(self, lvl)
            self.assertEqual(data.get("instruction_language_mode"), expected_mode)

            # Structural rule: no explanation_nl_md or theory_nl_support_md on B2/C1
            for gu in (data.get("grammar_units") or []) + (data.get("grammar_enrichment_units") or []):
                self.assertFalse(
                    (gu.get("explanation_nl_md") or "").strip(),
                    f"{lvl}.{gu.get('id')}: {expected_mode} MUST NOT populate explanation_nl_md.",
                )
            for mod in data.get("modules") or []:
                for les in mod.get("lessons") or []:
                    self.assertFalse(
                        (les.get("theory_nl_support_md") or "").strip(),
                        f"{lvl}.{mod.get('id')} lesson {les.get('lesson_number')}: {expected_mode} MUST NOT populate theory_nl_support_md.",
                    )

            en_stats = helpers.compute_nl_en_stats(helpers.collect_level_student_en_text(data))
            self.assertGreaterEqual(
                en_stats["en_share"],
                0.92,
                f"{lvl.upper()} student EN fields must satisfy en_share >= 0.92: {en_stats}",
            )
            self.assertLessEqual(
                en_stats["nl_ratio"],
                0.015,
                f"{lvl.upper()} student EN fields must satisfy nl_ratio <= 0.015: {en_stats}",
            )

            rub_stats = helpers.compute_nl_en_stats(helpers.collect_level_rubric_text(data))
            self.assertGreaterEqual(
                rub_stats["en_share"],
                0.92,
                f"{lvl.upper()} rubrics must be English-only (en_share >= 0.92): {rub_stats}",
            )
            self.assertLessEqual(
                rub_stats["nl_ratio"],
                0.015,
                f"{lvl.upper()} rubrics must be English-only (nl_ratio <= 0.015): {rub_stats}",
            )

            # Per-unit & per-rubric checks eliminate whole-level dilution blind spots
            def _assert_unit_english_only(unit_label: str, raw_text: str) -> None:
                if not raw_text or not raw_text.strip():
                    return
                st = helpers.compute_nl_en_stats(raw_text)
                if st["nl_hits"] + st["en_hits"] >= 5:
                    self.assertGreaterEqual(
                        st["en_share"],
                        0.80,
                        f"{unit_label}: {expected_mode} unit leaked Dutch prose (en_share < 0.80): {st}",
                    )
                    self.assertLessEqual(
                        st["nl_share"],
                        0.20,
                        f"{unit_label}: {expected_mode} unit leaked Dutch prose (nl_share > 0.20): {st}",
                    )

            for idx, gu in enumerate(data.get("grammar_units") or []):
                if isinstance(gu, dict):
                    gid = gu.get("id", f"idx_{idx}")
                    _assert_unit_english_only(
                        f"{lvl}.grammar_units[{gid}].explanation_en_md",
                        str(gu.get("explanation_en_md") or ""),
                    )
            for idx, ge in enumerate(data.get("grammar_enrichment_units") or []):
                if isinstance(ge, dict):
                    gid = ge.get("id", f"idx_{idx}")
                    _assert_unit_english_only(
                        f"{lvl}.grammar_enrichment_units[{gid}].explanation_en_md",
                        str(ge.get("explanation_en_md") or ""),
                    )
            for idx, mod in enumerate(data.get("modules") or []):
                if not isinstance(mod, dict):
                    continue
                mid = mod.get("id", f"idx_{idx}")
                for lidx, les in enumerate(mod.get("lessons") or []):
                    if isinstance(les, dict):
                        _assert_unit_english_only(
                            f"{lvl}.modules[{mid}].lessons[{lidx}].theory_md",
                            str(les.get("theory_md") or ""),
                        )
                assess = mod.get("assessment")
                if isinstance(assess, dict):
                    _assert_unit_english_only(
                        f"{lvl}.modules[{mid}].assessment.student_instructions_md",
                        str(assess.get("student_instructions_md") or ""),
                    )
            for idx, ba in enumerate(data.get("book_assignments") or []):
                if isinstance(ba, dict):
                    bid = ba.get("id", f"idx_{idx}")
                    _assert_unit_english_only(
                        f"{lvl}.book_assignments[{bid}].student_instructions_md",
                        str(ba.get("student_instructions_md") or ""),
                    )
            for ridx, rub in enumerate(data.get("rubrics") or []):
                if not isinstance(rub, dict):
                    continue
                rid = rub.get("id", f"idx_{ridx}")
                rub_parts: list[str] = [str(rub.get("title") or "")]
                for cidx, crit in enumerate(rub.get("criteria") or []):
                    if not isinstance(crit, dict):
                        continue
                    crit_parts: list[str] = [str(crit.get("name") or "")]
                    for bidx, band in enumerate(crit.get("bands") or []):
                        if not isinstance(band, dict):
                            continue
                        bdesc = " ".join(
                            p for p in (str(band.get("label") or ""), str(band.get("description") or "")) if p
                        )
                        crit_parts.append(bdesc)
                        _assert_unit_english_only(
                            f"{lvl}.rubrics[{rid}].criteria[{cidx}].bands[{bidx}]",
                            bdesc,
                        )
                    crit_text = "\n".join(crit_parts)
                    rub_parts.append(crit_text)
                    _assert_unit_english_only(f"{lvl}.rubrics[{rid}].criteria[{cidx}]", crit_text)
                _assert_unit_english_only(f"{lvl}.rubrics[{rid}]", "\n".join(rub_parts))

        # C1 academic discourse register & 280–350w final writing check
        c1 = _require_level_data(self, "c1")
        aw1 = next((m for m in c1.get("modules") or [] if m.get("id") == "c1_academic_writing_1"), None)
        self.assertIsNotNone(aw1, "Missing 'c1_academic_writing_1' in content/c1/modules.json.")
        academic_corpus = json.dumps(aw1, ensure_ascii=False) + "\n" + json.dumps(
            (c1.get("final_test") or {}).get("reading") or {},
            ensure_ascii=False,
        )
        matched_connectors = [
            conn
            for conn in helpers.ACADEMIC_CONNECTORS
            if re.search(rf"\b{re.escape(conn)}\b", academic_corpus, re.IGNORECASE)
        ]
        self.assertGreaterEqual(
            len(matched_connectors),
            5,
            f"C1 academic writing I + final reading must include >=5 distinct academic discourse markers from "
            f"{helpers.ACADEMIC_CONNECTORS}; found {matched_connectors}",
        )
        word_range = str(((c1.get("final_test") or {}).get("writing") or {}).get("word_range") or "")
        self.assertTrue(
            "280" in word_range and "350" in word_range,
            f"C1 final_test.writing.word_range must specify 280–350 words, got: {word_range!r}",
        )

    def test_ec15_m1_studiehandleiding_orwell_eu_public_domain_tag(self) -> None:
        """Edge Case #15 Layer 1 (M1 Baseline): studiehandleiding.md, PDF & DOCX tag Orwell as [Publiek domein EU]."""
        md_path = _require_file(
            self,
            helpers.CONTENT_DIR / "algemeen" / "studiehandleiding.md",
            "Missing M1 studiehandleiding.md.",
        )
        pdf_info = _require_pdf(
            self,
            helpers.DIST_DOCS_DIR / "algemeen" / "01_Studiehandleiding_Engels_op_Niveau.pdf",
            "Missing M1 studiehandleiding PDF.",
        )
        docx_info = _require_docx(
            self,
            helpers.DIST_DOCS_DIR / "algemeen" / "01_Studiehandleiding_Engels_op_Niveau.docx",
            "Missing M1 studiehandleiding DOCX.",
        )

        for label, raw_text in (
            ("studiehandleiding.md", md_path.read_text(encoding="utf-8")),
            ("01_Studiehandleiding.pdf", pdf_info["text"]),
            ("01_Studiehandleiding.docx", docx_info["text"]),
        ):
            norm = _normalize_ws(raw_text)
            for title in ("Animal Farm", "1984"):
                self.assertRegex(
                    norm,
                    re.compile(rf"{re.escape(title)}.{{0,80}}\[Publiek\s+domein\s+EU\]", re.IGNORECASE),
                    f"{label}: expected explicit '[Publiek domein EU]' tag for {title!r} (never bare '[Publiek domein]').",
                )

    def test_ec15_b2_books_json_and_docs_orwell_eu_public_domain_jurisdiction(self) -> None:
        """Edge Case #15 Layers 2 & 3: B2 books.json Orwell EU PD flags (no gutenberg.org URL) & B2 Studentenbundel EU tag."""
        b2 = _require_level_data(self, "b2")
        reading_list = b2.get("reading_list") or []
        orwell_entries = [
            entry
            for entry in reading_list
            if isinstance(entry, dict)
            and (
                "orwell" in str(entry.get("author", "")).lower()
                or str(entry.get("title", "")).strip().lower() in {"animal farm", "1984", "nineteen eighty-four"}
            )
        ]
        self.assertGreaterEqual(
            len(orwell_entries),
            1,
            "content/b2/books.json reading_list MUST include George Orwell (Animal Farm / 1984) per PROJECT.md #35.",
        )

        orwell_titles: list[str] = []
        for entry in orwell_entries:
            title = str(entry.get("title", ""))
            orwell_titles.append(title)
            self.assertIs(
                entry.get("public_domain_eu"),
                True,
                f"B2 Orwell entry {title!r} MUST set public_domain_eu=True.",
            )
            self.assertIs(
                entry.get("public_domain_global"),
                False,
                f"B2 Orwell entry {title!r} MUST set public_domain_global=False (copyrighted in US until 2041/2045).",
            )
            note = str(entry.get("availability_note", ""))
            self.assertRegex(
                note,
                _EU_JURISDICTION_RE,
                f"B2 Orwell entry {title!r} availability_note MUST cite EU jurisdiction: {note!r}",
            )
            self.assertNotRegex(
                note,
                _GUTENBERG_URL_RE,
                f"B2 Orwell entry {title!r} availability_note MUST NOT link to US gutenberg.org: {note!r}",
            )

        # Layer 3: B2 Studentenbundel PDF & DOCX mention EU within 120 chars of Orwell titles
        for ext in (".pdf", ".docx"):
            fpath = _require_file(
                self,
                helpers.DIST_DOCS_DIR / "b2" / f"B2_02_Studentenbundel{ext}",
                "Build B2 docs via: python3 scripts/build_docs.py --only b2",
            )
            norm = _normalize_ws(
                _require_pdf(self, fpath, "")["text"]
                if ext == ".pdf"
                else _require_docx(self, fpath, "")["text"]
            )
            checked_any = False
            for title in orwell_titles:
                all_matches = list(re.finditer(rf"\b{re.escape(title)}\b", norm, re.IGNORECASE))
                if title.strip().lower() == "1984":
                    orwell_matches = [
                        m
                        for m in all_matches
                        if "orwell" in norm[max(0, m.start() - 120) : min(len(norm), m.end() + 120)].lower()
                    ]
                else:
                    orwell_matches = all_matches
                if not orwell_matches:
                    self.fail(
                        f"{fpath.name}: Orwell title {title!r} (in Orwell reading-list context) "
                        "not found in B2 Studentenbundel."
                    )
                checked_any = True
                for m in orwell_matches:
                    lo = max(0, m.start() - 120)
                    hi = min(len(norm), m.end() + 120)
                    window = norm[lo:hi]
                    self.assertRegex(
                        window,
                        _EU_JURISDICTION_RE,
                        f"{fpath.name}: expected explicit EU jurisdiction note within 120 chars of {title!r}; got {window!r}",
                    )
            self.assertTrue(checked_any)

    def test_m1_repo_hygiene_gitignore_and_dual_license_boundaries(self) -> None:
        """M1 Baseline (Feature #1): `.gitignore` excludes generated/agent dirs while tracking docs; dual licenses intact."""
        gitignore = _require_file(self, helpers.REPO_ROOT / ".gitignore", "Missing .gitignore.").read_text(
            encoding="utf-8"
        )
        lines = {line.strip() for line in gitignore.splitlines() if line.strip() and not line.strip().startswith("#")}
        for required_ignore in (
            ".agents/",
            "app/src/data/generated/",
            "app/public/audio/",
            "dist/audio/",
            "dist/canvas/",
        ):
            self.assertIn(required_ignore, lines, f".gitignore missing required entry {required_ignore!r}")
        self.assertNotIn("dist/docs/", lines, ".gitignore MUST NOT ignore tracked dist/docs/ bundles.")

        content_lic = _require_file(self, helpers.REPO_ROOT / "LICENSE-CONTENT.md", "Missing LICENSE-CONTENT.md.").read_text(
            encoding="utf-8"
        )
        code_lic = _require_file(self, helpers.REPO_ROOT / "LICENSE-CODE.md", "Missing LICENSE-CODE.md.").read_text(
            encoding="utf-8"
        )
        self.assertIn("CC BY-SA 4.0", content_lic)
        self.assertIn("MIT License", code_lic)


if __name__ == "__main__":
    unittest.main()

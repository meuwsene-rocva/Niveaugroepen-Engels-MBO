"""Tier 4 Opaque-Box E2E Tests — Real-World MBO Application Scenarios (Scenarios 1–8).

Derived strictly from:
- `.agents/teamwork/ORIGINAL_REQUEST.md`
- `PROJECT.md` (Single Source of Truth Architecture & Interface Contracts §1–§6)
- `TEST_INFRA.md` (§4 — all 8 end-to-end MBO application scenarios)
- `content/curriculum_meta.json`
- Phase 1 exploration blueprints (`explore_runtime`, `explore_contracts`, `explore_copyright`)

Strict opaque-box invariants:
- ZERO imports from `scripts/` or `app/src/`.
- ZERO skips (`@unittest.skip*`, `skipTest`) or dummy assertions.
- Missing M2–M6 deliverables fail cleanly with actionable `AssertionError` messages.
"""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any
import unittest

from tests.e2e import helpers

# ---------------------------------------------------------------------------
# Semantic Regex Constants (Opaque-Box UI & Compliance Assertions)
# ---------------------------------------------------------------------------

_PASS_STATUS_RE = re.compile(
    r"(?<!niet\s)(?<!not\s)\b(?:behaald|voldoende|geslaagd|passed|pass|compleet|afgerond|doorstroomklaar|doorstroom|gereed|eligible|unlocked|ok)\b|[✓✔]",
    re.IGNORECASE,
)
_FAIL_STATUS_RE = re.compile(
    r"\b(?:onvoldoende|niet\s+behaald|geblokkeerd|blocked|not\s+passed|failed|fail|incompleet|openstaand|nog\s+niet|niet\s+gereed|verdediging\s+vereist|oral\s+defence\s+required)\b|[✗✘]",
    re.IGNORECASE,
)
_BORDERLINE_RE = re.compile(
    r"\b(?:grensscore|grensgeval|borderline)\b|68\s*[–-]\s*69|48\s*[–-]\s*49",
    re.IGNORECASE,
)
_OVERRIDE_NOTE_RE = re.compile(
    r"notitie|note|reden|reason|toelichting|opmerking|override",
    re.IGNORECASE,
)
_ORAL_DEFENCE_RE = re.compile(
    r"oral|defen[cs]e|verdediging|mondeling",
    re.IGNORECASE,
)
_MASTERY_BTN_RE = re.compile(
    r"ken\s+ik|beheerst|mastered|known|geleerd|got\s+it|goed|mark",
    re.IGNORECASE,
)

# Canonical A2 basis rubric criterion point splits (PROJECT.md #25, explore_contracts §1.3)
_A2_BASIS_RUBRIC_SPLITS: dict[str, list[int]] = {
    "a2_introducing": [50, 30, 20],
    "a2_numbers": [50, 50],
    "a2_spelling": [40, 30, 30],
    "a2_timetelling": [25, 25, 25, 25],
}

# Expected 7 Canvas module keyword patterns per level (PROJECT.md §4)
_CANVAS_LEVEL_MODULE_PATTERNS: tuple[tuple[int, str, re.Pattern[str]], ...] = (
    (1, "Start & Uitleg", re.compile(r"start|uitleg|overview|overzicht|intro", re.I)),
    (2, "Basis / Schrijven / Presenteren", re.compile(r"basis|schrijv|present|writing|speaking|spelling|pecha|tedx", re.I)),
    (3, "Vocabulaire", re.compile(r"vocab|woordenschat|collocat", re.I)),
    (4, "Grammatica", re.compile(r"gramma", re.I)),
    (5, "ERK Vaardigheden", re.compile(r"erk|vaardigh|skills", re.I)),
    (6, "Boekopdrachten", re.compile(r"boek|book|read", re.I)),
    (7, "Afsluitende Toets", re.compile(r"afsluitend|eindtoets|final\s+(?:test|exam)", re.I)),
)

# Sanitized identifier pattern for M2A+ Canvas wiki pages (no brackets, spaces, or em-dashes)
_SANITIZED_IDENT_RE = re.compile(r"^[A-Za-z0-9_.:-]+$")


def _normalize_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _fail_missing_level(tc: unittest.TestCase, level_id: str) -> dict[str, Any]:
    """Load level content or fail cleanly with an actionable Milestone build message."""
    try:
        return helpers.load_level_data(level_id)
    except (FileNotFoundError, ValueError) as exc:
        cefr = helpers.CEFR_BY_LEVEL.get(level_id, level_id.upper())
        tc.fail(
            f"Missing or incomplete content for Niveau {cefr} (`content/{level_id}/`): {exc}\n"
            f"Author all 9 modular JSON files in content/{level_id}/ and validate with:\n"
            "  python3 scripts/validate_content.py"
        )


def _extract_confidential_level_snippets(level_data: dict[str, Any]) -> dict[str, list[str]]:
    """Collect data-driven confidential text snippets from a level's authoritative JSON."""
    dialogue_lines: list[str] = []
    final_dialogue_lines: list[str] = []
    summative_prompts: list[str] = []
    final_explanations: list[str] = []
    final_speaking_secrets: list[str] = []

    final_track_ids: set[str] = set()
    final_test = level_data.get("final_test") or {}
    if isinstance(final_test, dict):
        listening = final_test.get("listening") or {}
        if isinstance(listening, dict):
            final_track_ids.update(str(tid) for tid in (listening.get("audio_track_ids") or []))

    for track in level_data.get("listening_tracks") or []:
        if not isinstance(track, dict):
            continue
        is_final = track.get("purpose") == "final_exam" or track.get("id") in final_track_ids
        for turn in track.get("dialogue") or []:
            if not isinstance(turn, dict):
                continue
            line = _normalize_ws(str(turn.get("text", "")))
            if len(line) >= 40:
                snippet = line[:40]
                dialogue_lines.append(snippet)
                if is_final:
                    final_dialogue_lines.append(snippet)

    def _collect_prompts(questions: Any, dest: list[str], min_len: int = 40) -> None:
        if not isinstance(questions, list):
            return
        for q in questions:
            if not isinstance(q, dict):
                continue
            prompt = _normalize_ws(str(q.get("prompt", "")))
            if len(prompt) >= min_len:
                dest.append(prompt[:min_len])

    def _collect_explanations(questions: Any, dest: list[str], min_len: int = 35) -> None:
        if not isinstance(questions, list):
            return
        for q in questions:
            if not isinstance(q, dict):
                continue
            expl = _normalize_ws(str(q.get("explanation", "")))
            if len(expl) >= min_len:
                dest.append(expl[:min_len])

    for vt in level_data.get("vocabulary_tests") or []:
        if isinstance(vt, dict):
            _collect_prompts(vt.get("questions"), summative_prompts)
    for gt in level_data.get("grammar_tests") or []:
        if isinstance(gt, dict):
            _collect_prompts(gt.get("questions"), summative_prompts)
    for cm in level_data.get("collocation_modules") or []:
        if isinstance(cm, dict) and isinstance(cm.get("test"), dict):
            _collect_prompts(cm["test"].get("questions"), summative_prompts)
    for es in level_data.get("erk_subtests") or []:
        if not isinstance(es, dict):
            continue
        reading = es.get("reading") or {}
        if isinstance(reading, dict):
            for p in reading.get("passages") or []:
                if isinstance(p, dict):
                    _collect_prompts(p.get("questions"), summative_prompts)
        listening = es.get("listening") or {}
        if isinstance(listening, dict):
            _collect_prompts(listening.get("questions"), summative_prompts)
        _collect_prompts(es.get("use_of_english_questions"), summative_prompts)

    if isinstance(final_test, dict):
        reading = final_test.get("reading") or {}
        if isinstance(reading, dict):
            for p in reading.get("passages") or []:
                if isinstance(p, dict):
                    _collect_prompts(p.get("questions"), summative_prompts)
                    _collect_explanations(p.get("questions"), final_explanations)
        listening = final_test.get("listening") or {}
        if isinstance(listening, dict):
            _collect_prompts(listening.get("questions"), summative_prompts)
            _collect_explanations(listening.get("questions"), final_explanations)
        speaking = final_test.get("speaking") or {}
        if isinstance(speaking, dict):
            notes = _normalize_ws(str(speaking.get("assessor_notes", "")))
            if len(notes) >= 35:
                final_speaking_secrets.append(notes[:35])
            for pq in speaking.get("part2_questions") or []:
                pq_norm = _normalize_ws(str(pq))
                if len(pq_norm) >= 35:
                    final_speaking_secrets.append(pq_norm[:35])

    return {
        "dialogue_lines": sorted(set(dialogue_lines)),
        "final_dialogue_lines": sorted(set(final_dialogue_lines)),
        "summative_prompts": sorted(set(summative_prompts)),
        "final_explanations": sorted(set(final_explanations)),
        "final_speaking_secrets": sorted(set(final_speaking_secrets)),
    }


def _extract_confidential_niveaumeting_snippets(cfg: dict[str, Any]) -> dict[str, list[str]]:
    """Collect data-driven confidential snippets per placement track from niveaumeting_config.json."""
    by_track: dict[str, list[str]] = {}
    for track in cfg.get("tracks") or []:
        tid = str(track.get("id", ""))
        secrets: list[str] = []
        for p in (track.get("reading") or {}).get("passages") or []:
            for q in p.get("questions") or []:
                expl = _normalize_ws(str(q.get("explanation", "")))
                if len(expl) >= 30:
                    secrets.append(expl[:30])
        for lt in (track.get("listening") or {}).get("tracks") or []:
            for turn in lt.get("dialogue") or []:
                txt = _normalize_ws(str(turn.get("text", "")))
                if len(txt) >= 35:
                    secrets.append(txt[:35])
            for q in lt.get("questions") or []:
                expl = _normalize_ws(str(q.get("explanation", "")))
                if len(expl) >= 30:
                    secrets.append(expl[:30])
        speaking = track.get("speaking") or {}
        notes = _normalize_ws(str(speaking.get("assessor_notes", "")))
        if len(notes) >= 35:
            secrets.append(notes[:35])
        for pq in speaking.get("part2_questions") or []:
            pq_norm = _normalize_ws(str(pq))
            if len(pq_norm) >= 35:
                secrets.append(pq_norm[:35])
        by_track[tid] = sorted(set(secrets))
    return by_track


# ---------------------------------------------------------------------------
# Tier 4 — Playwright Chromium Real-World Webapp Scenarios (Scenarios 1–5)
# ---------------------------------------------------------------------------


class TestTier4WebappScenarios(helpers.WebappTestCase):
    """Real-world MBO teacher, student, and SLB workflows executed in headless Chromium."""

    # -- Semantic opaque-box interaction helpers anchored to the 29 data-testid hooks --

    def _upload_placement_csv(self, filename: str, payload: bytes, expected_name: str) -> None:
        ctrl = self.page.get_by_test_id("placement-csv-import")
        self.assertGreater(
            ctrl.count(),
            0,
            "Missing [data-testid='placement-csv-import'] control in View 1 Placement.",
        )
        before_count = self.page.locator("[data-testid^='placement-row-']").count()
        file_obj = {"name": filename, "mimeType": "text/csv", "buffer": payload}
        tag = ctrl.first.evaluate("el => el.tagName.toUpperCase()")
        if tag == "INPUT":
            ctrl.first.set_input_files(file_obj)
        elif ctrl.first.locator("input[type='file']").count() > 0:
            ctrl.first.locator("input[type='file']").first.set_input_files(file_obj)
        else:
            with self.page.expect_file_chooser(timeout=5_000) as fc_info:
                ctrl.first.click()
            fc_info.value.set_files(file_obj)

        # Wait briefly (up to 2s) for async FileReader to populate rows or open a confirmation modal.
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
                arg=[before_count, expected_name],
                timeout=2_000,
            )
        except Exception:  # noqa: BLE001
            pass

        # Handle optional import preview / confirmation modal: query [role='dialog'] FIRST and NEVER match placement-add-btn.
        dialog_confirm = self.page.locator("[role='dialog'] button").filter(
            has_text=re.compile(r"bevestig|importeer|importeren|confirm|apply|ok", re.I)
        )
        if dialog_confirm.count() > 0 and dialog_confirm.first.is_visible() and dialog_confirm.first.is_enabled():
            dialog_confirm.first.click()
            return

        if self._try_find_placement_row(expected_name) is None:
            confirm_candidates = self.page.locator(
                "button:not([data-testid='placement-add-btn']):not([data-testid='placement-csv-import'])"
            ).filter(has_text=re.compile(r"bevestig|importeer\s+\d|importeer\s+geldige|confirm\s+import|apply", re.I))
            if (
                confirm_candidates.count() > 0
                and confirm_candidates.first.is_visible()
                and confirm_candidates.first.is_enabled()
            ):
                confirm_candidates.first.click()

    def _select_placement_track(self, track_id: str) -> None:
        """Select placement track via `<select>` or segmented button/tab/radio controls."""
        ctrl = self.page.get_by_test_id("placement-track-select")
        ctrl.wait_for(state="visible")
        tag = ctrl.evaluate("el => el.tagName.toUpperCase()")
        pat = r"regulier_b1|regulier|\bb1\b" if track_id == "regulier_b1" else r"hoog_b2|hoog|tweetalig|\bb2\b"
        if tag == "SELECT" or ctrl.locator("select").count() > 0:
            self.select_dropdown_matching(ctrl, pat)
            return
        btn = ctrl.locator("button, [role='tab'], [role='radio'], label").filter(
            has_text=re.compile(pat, re.IGNORECASE)
        )
        if btn.count() == 0:
            self.fail(f"Could not select track {track_id!r} in [data-testid='placement-track-select'].")
        btn.first.click()

    def _try_find_placement_row(self, student_name: str) -> tuple[str, Any] | None:
        matches: list[str] = self.page.evaluate(
            """targetName => {
                const needle = targetName.toLowerCase();
                const rows = Array.from(document.querySelectorAll('[data-testid^="placement-row-"]'));
                const found = [];
                for (const row of rows) {
                    const tid = row.getAttribute('data-testid') || '';
                    const text = (row.innerText || '').toLowerCase();
                    const inputVals = Array.from(row.querySelectorAll('input, textarea'))
                        .map(i => (i.value || '').toLowerCase())
                        .join(' ');
                    if (text.includes(needle) || inputVals.includes(needle)) {
                        found.push(tid.replace(/^placement-row-/, ''));
                    }
                }
                return found;
            }""",
            student_name,
        )
        if not matches:
            return None
        sid = matches[0]
        return sid, self.page.get_by_test_id(f"placement-row-{sid}")

    def _find_placement_row(self, student_name: str) -> tuple[str, Any]:
        self.page.wait_for_function(
            """targetName => {
                const needle = targetName.toLowerCase();
                return Array.from(document.querySelectorAll('[data-testid^="placement-row-"]')).some(row => {
                    const text = (row.innerText || '').toLowerCase();
                    const vals = Array.from(row.querySelectorAll('input, textarea'))
                        .map(i => (i.value || '').toLowerCase()).join(' ');
                    return text.includes(needle) || vals.includes(needle);
                });
            }""",
            arg=student_name,
            timeout=6_000,
        )
        result = self._try_find_placement_row(student_name)
        if result is None:
            self.fail(f"Could not find placement row for student {student_name!r}.")
        return result

    def _get_placement_advice_text(self, row: Any) -> str:
        """Read placement row text excluding override controls/<select> option lists to prevent false-positive level matches."""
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

    def _add_placement_student(
        self,
        name: str,
        reading: int | float,
        listening: int | float,
        writing: int | float,
        speaking: int | float,
    ) -> tuple[str, Any]:
        before_ids: list[str] = self.page.evaluate(
            """() => Array.from(document.querySelectorAll('[data-testid^="placement-row-"]'))
                .map(el => (el.getAttribute('data-testid') || '').replace(/^placement-row-/, ''))"""
        )
        add_btn = self.page.get_by_test_id("placement-add-btn")
        add_btn.wait_for(state="visible")
        add_btn.click()

        self.page.wait_for_function(
            "prevCount => document.querySelectorAll('[data-testid^=\"placement-row-\"]').length > prevCount",
            arg=len(before_ids),
            timeout=5_000,
        )
        after_ids: list[str] = self.page.evaluate(
            """() => Array.from(document.querySelectorAll('[data-testid^="placement-row-"]'))
                .map(el => (el.getAttribute('data-testid') || '').replace(/^placement-row-/, ''))"""
        )
        new_ids = [sid for sid in after_ids if sid not in before_ids]
        sid = new_ids[-1] if new_ids else after_ids[-1]
        row = self.page.get_by_test_id(f"placement-row-{sid}")

        # Populate student name input if editable inside the row.
        name_input_idx: int | None = row.evaluate(
            """el => {
                const inputs = Array.from(el.querySelectorAll('input'));
                for (let i = 0; i < inputs.length; i++) {
                    const inp = inputs[i];
                    const t = (inp.type || 'text').toLowerCase();
                    if (t !== 'text' && t !== 'search') continue;
                    const hay = [inp.name, inp.placeholder, inp.getAttribute('aria-label'), inp.getAttribute('data-testid')]
                        .filter(Boolean).join(' ').toLowerCase();
                    if (/naam|name|student/.test(hay)) return i;
                }
                const idx = inputs.findIndex(i => (i.type || 'text').toLowerCase() === 'text');
                return idx >= 0 ? idx : null;
            }"""
        )
        if name_input_idx is not None:
            name_inp = row.locator("input").nth(name_input_idx)
            name_inp.fill(name)
            name_inp.dispatch_event("change")
            name_inp.blur()

        self.fill_placement_row_scores(row, reading, listening, writing, speaking)
        return sid, row

    def _apply_placement_override(self, student_id: str, target_level: str, note: str) -> None:
        ctrl = self.page.get_by_test_id(f"placement-override-{student_id}")
        ctrl.wait_for(state="visible")
        row = self.page.get_by_test_id(f"placement-row-{student_id}")
        tag = ctrl.evaluate("el => el.tagName.toUpperCase()")

        if tag == "SELECT":
            self.select_dropdown_matching(ctrl, rf"\b{re.escape(target_level)}\b")
            container = row
        elif ctrl.locator("select").count() > 0:
            self.select_dropdown_matching(ctrl.locator("select").first, rf"\b{re.escape(target_level)}\b")
            container = ctrl
        else:
            ctrl.click()
            dialog = self.page.locator("[role='dialog']")
            container = dialog.first if dialog.count() > 0 and dialog.first.is_visible() else row
            sel = container.locator("select")
            if sel.count() > 0:
                self.select_dropdown_matching(sel.first, rf"\b{re.escape(target_level)}\b")
            else:
                lvl_btn = container.locator("button, [role='radio'], label").filter(
                    has_text=re.compile(rf"\b{re.escape(target_level)}\b", re.I)
                )
                self.assertGreater(
                    lvl_btn.count(),
                    0,
                    f"Could not select override level {target_level!r} via placement-override-{student_id}.",
                )
                lvl_btn.first.click()

        # Fill teacher rationale / note field if present inside override container or row.
        note_filled = False
        for scope in (container, row):
            note_fields = scope.locator("textarea, input[type='text']")
            for idx in range(note_fields.count()):
                field = note_fields.nth(idx)
                meta = field.evaluate(
                    "el => [el.tagName, el.name, el.placeholder, el.getAttribute('aria-label'), el.getAttribute('data-testid')].filter(Boolean).join(' ')"
                )
                if "TEXTAREA" in meta.upper() or _OVERRIDE_NOTE_RE.search(meta):
                    field.fill(note)
                    field.dispatch_event("change")
                    field.blur()
                    note_filled = True
                    break
            if note_filled:
                break

        dialog = self.page.locator("[role='dialog']")
        if dialog.count() > 0 and dialog.first.is_visible():
            save_btn = dialog.first.locator("button").filter(
                has_text=re.compile(r"opslaan|save|bevestig|apply|ok", re.I)
            )
            if save_btn.count() > 0:
                save_btn.first.click()

    def _enroll_and_open_portfolio(self, student_id: str, student_name: str, expected_level: str) -> None:
        enroll_btn = self.page.get_by_test_id(f"placement-enroll-{student_id}")
        enroll_btn.wait_for(state="visible")
        enroll_btn.click()

        # Ensure View 2 Portfolio is active (supports both automatic redirect and explicit tab switch).
        weeks_ctrl = self.page.get_by_test_id("portfolio-weeks-input")
        if weeks_ctrl.count() == 0 or not weeks_ctrl.first.is_visible():
            self.navigate_to("nav-portfolio")
            weeks_ctrl.wait_for(state="visible")

        student_sel = self.page.get_by_test_id("portfolio-student-select")
        if student_sel.count() > 0 and student_sel.first.is_visible():
            tag = student_sel.first.evaluate("el => el.tagName.toUpperCase()")
            if tag == "SELECT" or student_sel.first.locator("select").count() > 0:
                self.select_dropdown_matching(student_sel.first, re.escape(student_name))

        # Confirm all expected portfolio items for this CEFR level are rendered.
        meta = helpers.load_curriculum_meta()
        lvl_meta = next(l for l in meta["levels"] if l["code"] == expected_level.upper())
        missing_cards: list[str] = []
        for item in lvl_meta["portfolio_items"]:
            card = self.page.get_by_test_id(f"portfolio-item-{item['id']}")
            if card.count() == 0:
                missing_cards.append(item["id"])
        self.assertEqual(
            missing_cards,
            [],
            f"Expected all {len(lvl_meta['portfolio_items'])} {expected_level} portfolio items in View 2, "
            f"missing: {missing_cards}",
        )

    def _check_non_defence_checkboxes(self, card: Any) -> None:
        """Check checklist/topic/unit checkboxes inside a portfolio item card (excluding oral defence)."""
        checkboxes = card.locator("input[type='checkbox']")
        for idx in range(checkboxes.count()):
            cb = checkboxes.nth(idx)
            if not cb.is_visible() or cb.is_disabled():
                continue
            label_text = cb.evaluate(
                """el => {
                    const parts = [el.name, el.id, el.getAttribute('aria-label'), el.getAttribute('data-testid')];
                    const lbl = el.closest('label');
                    if (lbl) parts.push(lbl.textContent);
                    if (el.id) {
                        const explicitLbl = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
                        if (explicitLbl) parts.push(explicitLbl.textContent);
                    }
                    const parent = el.parentElement;
                    if (parent) parts.push(parent.textContent);
                    return parts.filter(Boolean).join(' ');
                }"""
            )
            if _ORAL_DEFENCE_RE.search(label_text):
                continue
            if re.search(r"uitzondering|exception|override", label_text, re.I):
                continue
            if not cb.is_checked():
                cb.check()

    def _find_oral_defence_control(self, card: Any) -> tuple[str, Any]:
        """Locate the mandatory C1 Book 1 oral defence checkbox or switch inside `portfolio-item-c1_book1`."""
        checkboxes = card.locator("input[type='checkbox']")
        for idx in range(checkboxes.count()):
            cb = checkboxes.nth(idx)
            meta = cb.evaluate(
                """el => {
                    const parts = [el.name, el.id, el.getAttribute('aria-label'), el.getAttribute('data-testid')];
                    const lbl = el.closest('label') || el.parentElement;
                    if (lbl) parts.push(lbl.textContent);
                    return parts.filter(Boolean).join(' ');
                }"""
            )
            if _ORAL_DEFENCE_RE.search(meta):
                return ("checkbox", cb)

        switches = card.locator("[role='switch'], button").filter(has_text=_ORAL_DEFENCE_RE)
        if switches.count() > 0:
            return ("switch", switches.first)

        if checkboxes.count() == 1:
            return ("checkbox", checkboxes.first)

        self.fail(
            "Could not locate mandatory 5-min oral defence toggle/checkbox inside "
            "[data-testid='portfolio-item-c1_book1']."
        )

    def _set_oral_defence(self, card: Any, passed: bool) -> None:
        kind, ctrl = self._find_oral_defence_control(card)
        if kind == "checkbox":
            if passed and not ctrl.is_checked():
                ctrl.check()
            elif not passed and ctrl.is_checked():
                ctrl.uncheck()
        else:
            aria_checked = (ctrl.get_attribute("aria-checked") or "").lower() == "true"
            if aria_checked != passed:
                ctrl.click()

    def _ensure_card_inputs_visible(self, card: Any) -> None:
        if card.locator("input[type='number'], input[type='text']").count() > 0:
            return
        expand_btn = card.locator("button:not([data-testid^='rubric-modal-open-'])").filter(
            has_text=re.compile(r"poging|attempt|score|beoordeel|open|toon|expand|\+", re.I)
        )
        if expand_btn.count() > 0 and expand_btn.first.is_visible():
            expand_btn.first.click()

    def _record_single_portfolio_score(self, item_id: str, score: int) -> None:
        card = self.page.get_by_test_id(f"portfolio-item-{item_id}")
        card.wait_for(state="visible")
        self._ensure_card_inputs_visible(card)
        self._check_non_defence_checkboxes(card)

        num_inputs = card.locator("input[type='number']")
        if num_inputs.count() == 0:
            num_inputs = card.locator("input:not([type='checkbox']):not([type='radio']):not([type='hidden'])")
        self.assertGreater(
            num_inputs.count(),
            0,
            f"Expected at least one score input inside [data-testid='portfolio-item-{item_id}'].",
        )

        # If a weighted item has 2 component inputs (e.g. b2_book2 50/50), populate both to target score.
        visible_inputs = [
            num_inputs.nth(i)
            for i in range(num_inputs.count())
            if num_inputs.nth(i).is_visible() and not num_inputs.nth(i).is_disabled()
        ]
        self.assertTrue(
            visible_inputs,
            f"No editable score inputs visible inside [data-testid='portfolio-item-{item_id}'].",
        )
        if len(visible_inputs) == 2 and item_id in {"b2_pechakucha", "b2_book2"}:
            for inp in visible_inputs:
                max_attr = inp.get_attribute("max")
                max_val = float(max_attr) if max_attr and max_attr.replace(".", "", 1).isdigit() else 100.0
                val = round(max_val * score / 100.0) if max_val < 100.0 else score
                self.fill_number_control(inp, val)
        else:
            self.fill_number_control(visible_inputs[0], score)

    def _record_multi_subtest_scores(
        self,
        item_id: str,
        scores: list[int],
        *,
        retry_index: int | None = None,
        retry_score: int | None = None,
    ) -> None:
        """Record scores across N sub-tests inside `portfolio-item-{itemId}` (supports 1-col and 4-attempt grids)."""
        card = self.page.get_by_test_id(f"portfolio-item-{item_id}")
        card.wait_for(state="visible")
        self._ensure_card_inputs_visible(card)
        self._check_non_defence_checkboxes(card)

        # Discover sub-test input grouping dynamically from DOM structure.
        groups: list[list[int]] = card.evaluate(
            """(el, expectedCount) => {
                const allNums = Array.from(el.querySelectorAll('input[type="number"]'))
                    .filter(i => i.offsetParent !== null && !i.disabled);
                if (allNums.length === 0) return [];
                const indexMap = new Map(allNums.map((inp, i) => [inp, i]));

                // Check table rows or repeated direct sub-test containers first.
                const rowCandidates = Array.from(el.querySelectorAll('tbody tr, [data-subtest], [data-test-index], li'))
                    .map(row => Array.from(row.querySelectorAll('input[type="number"]'))
                        .filter(i => indexMap.has(i))
                        .map(i => indexMap.get(i)))
                    .filter(g => g.length > 0);
                if (rowCandidates.length >= expectedCount) {
                    return rowCandidates.slice(0, expectedCount);
                }

                // If total visible inputs is a clean multiple of expectedCount (e.g. N * 4 attempts), slice into N groups.
                if (allNums.length >= expectedCount && allNums.length % expectedCount === 0) {
                    const perGroup = allNums.length / expectedCount;
                    const out = [];
                    for (let g = 0; g < expectedCount; g++) {
                        const slice = [];
                        for (let k = 0; k < perGroup; k++) slice.push(g * perGroup + k);
                        out.push(slice);
                    }
                    return out;
                }

                // Otherwise treat each visible numeric input as its own sub-test slot.
                return allNums.slice(0, expectedCount).map((_, idx) => [idx]);
            }""",
            len(scores),
        )

        visible_nums = card.locator("input[type='number']:visible:enabled")
        if retry_index is not None and retry_score is not None:
            self.assertGreater(
                len(groups),
                retry_index,
                f"Expected at least {retry_index + 1} sub-test input groups in portfolio-item-{item_id}, found {groups}.",
            )
            sub_group = groups[retry_index]
            if len(sub_group) >= 2:
                # Attempt 2 slot already exists in the grid.
                self.fill_number_control(visible_nums.nth(sub_group[1]), retry_score)
            else:
                # Overwrite active attempt input or use newly added attempt input if available.
                self.fill_number_control(visible_nums.nth(sub_group[0]), retry_score)
            return

        self.assertGreaterEqual(
            len(groups),
            len(scores),
            f"Expected {len(scores)} sub-test score inputs inside [data-testid='portfolio-item-{item_id}'], "
            f"found {len(groups)} groups ({groups}).",
        )
        for score, sub_group in zip(scores, groups):
            self.fill_number_control(visible_nums.nth(sub_group[0]), score)

    def _record_weighted_pechakucha_scores(
        self,
        script_pct: int,
        live_pct: int,
        *,
        attempt_index: int = 0,
    ) -> None:
        """Enter Script (20%) and Live Execution (80%) scores inside `portfolio-item-b2_pechakucha`."""
        card = self.page.get_by_test_id("portfolio-item-b2_pechakucha")
        card.wait_for(state="visible")
        self._ensure_card_inputs_visible(card)

        input_info: list[dict[str, Any]] = card.evaluate(
            """el => {
                const inputs = Array.from(el.querySelectorAll('input[type="number"]'))
                    .filter(i => i.offsetParent !== null && !i.disabled);
                return inputs.map((inp, idx) => {
                    const parts = [inp.name, inp.id, inp.placeholder, inp.getAttribute('aria-label'), inp.getAttribute('data-testid')];
                    const lbl = inp.closest('label') || inp.parentElement;
                    if (lbl) parts.push(lbl.textContent);
                    if (inp.id) {
                        const explicitLbl = el.querySelector(`label[for="${CSS.escape(inp.id)}"]`);
                        if (explicitLbl) parts.push(explicitLbl.textContent);
                    }
                    return { idx, max: inp.getAttribute('max') || '', text: parts.filter(Boolean).join(' ') };
                });
            }"""
        )
        visible_nums = card.locator("input[type='number']:visible:enabled")
        self.assertGreaterEqual(
            len(input_info),
            2,
            f"Expected separate Script (20%) and Live (80%) score inputs in portfolio-item-b2_pechakucha; found {input_info}.",
        )

        # Support both single (Script, Live) pair and multi-attempt pair grids.
        pair_start = attempt_index * 2 if len(input_info) >= (attempt_index + 1) * 2 else 0
        pair_slice = input_info[pair_start : pair_start + 2]

        script_entry = next(
            (m for m in pair_slice if re.search(r"script|prep|voorbereid|20\s*%|20p", m["text"], re.I)),
            pair_slice[0],
        )
        live_entry = next(
            (
                m
                for m in pair_slice
                if m["idx"] != script_entry["idx"]
                and re.search(r"live|exec|uitvoer|present|deliver|80\s*%|80p", m["text"], re.I)
            ),
            next(m for m in pair_slice if m["idx"] != script_entry["idx"]),
        )

        def _scale(pct: int, max_str: str, component_max: int) -> int:
            if max_str and max_str.replace(".", "", 1).isdigit():
                mval = float(max_str)
                if abs(mval - component_max) <= 1.0:
                    return round(component_max * pct / 100.0)
            return pct

        self.fill_number_control(
            visible_nums.nth(script_entry["idx"]),
            _scale(script_pct, script_entry["max"], 20),
        )
        self.fill_number_control(
            visible_nums.nth(live_entry["idx"]),
            _scale(live_pct, live_entry["max"], 80),
        )

    def _score_via_interactive_rubric_modal(self, item_id: str) -> None:
        """Open `rubric-modal-open-{itemId}`, select passing bands across all criteria, and click `rubric-save-btn`."""
        open_btn = self.page.get_by_test_id(f"rubric-modal-open-{item_id}")
        open_btn.wait_for(state="visible")
        open_btn.click()

        save_btn = self.page.get_by_test_id("rubric-save-btn")
        save_btn.wait_for(state="visible")

        anchored = self.page.locator("[role='dialog'], .modal, [data-testid='rubric-modal']").filter(has=save_btn)
        if anchored.count() > 0 and anchored.last.is_visible():
            scope = anchored.last
        else:
            overlay = save_btn.locator("xpath=ancestor::div[contains(@class,'fixed') or contains(@class,'modal')][1]")
            if overlay.count() > 0 and overlay.is_visible():
                scope = overlay
            else:
                scope = self.page.locator("body")

        # Strategy A: radio inputs grouped by `name` -> click highest-point (first/top) band per criterion.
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
                radios.nth(best_idx).click()
        else:
            # Strategy B: visible, enabled, non-shell <select> per criterion inside modal.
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

            if updated_selects == 0:
                # Strategy C: clickable band buttons grouped by their parent criterion container.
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
                self.assertGreaterEqual(
                    clicked_count,
                    2,
                    f"Could not locate interactive rubric criteria bands inside rubric modal for {item_id!r}.",
                )

        # Verify modal displays a computed passing total (>= 70) before saving.
        modal_text = scope.inner_text()
        self.assertRegex(
            modal_text,
            re.compile(r"\b(?:[7-9]\d|100)\s*(?:%|/\s*100|p\b|pt|punten)", re.IGNORECASE),
            f"Expected rubric modal for {item_id!r} to display an auto-summed passing score (>=70) "
            f"after selecting top bands; got text: {modal_text[:300]!r}",
        )
        save_btn.click()

    def _enter_final_exam_scores(
        self,
        reading: int,
        listening: int,
        speaking: int,
        writing: int,
    ) -> None:
        for skill, score in (
            ("reading", reading),
            ("listening", listening),
            ("speaking", speaking),
            ("writing", writing),
        ):
            ctrl = self.page.get_by_test_id(f"final-exam-skill-{skill}")
            ctrl.wait_for(state="visible")
            self.fill_number_control(ctrl, score)

    def _extract_card_status_info(self, card: Any) -> dict[str, str]:
        """Extract overall item status metadata/header separately from per-subtest body rows and static labels."""
        return card.evaluate(
            """el => {
                const cardStatus = (el.getAttribute('data-status') || el.getAttribute('data-passed') || '').toLowerCase();
                const statusCandidates = Array.from(
                    el.querySelectorAll('[data-testid*="status"], [role="status"], [data-status]')
                ).filter(n => !n.closest('tbody, tr, [data-subtest], [data-test-index], li'));
                const statusEl = statusCandidates.length > 0 ? statusCandidates[0] : null;
                const statusElAttr = statusEl
                    ? (statusEl.getAttribute('data-status') || statusEl.getAttribute('data-passed') || '').toLowerCase()
                    : '';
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
                const statusElText = cleanText(statusEl, false);
                const headerEl = el.querySelector('header') || el.firstElementChild;
                const headerText = cleanText(headerEl, true);
                const fullText = cleanText(el, true);
                return { cardStatus, statusElAttr, statusElText, headerText, fullText };
            }"""
        )

    def _assert_item_status(self, item_id: str, expected_passed: bool, context: str) -> None:
        card = self.page.get_by_test_id(f"portfolio-item-{item_id}")
        card.wait_for(state="visible")
        info = self._extract_card_status_info(card)

        explicit_attr = info["cardStatus"] or info["statusElAttr"]
        if explicit_attr in {"passed", "pass", "true", "behaald"}:
            if not expected_passed:
                self.fail(
                    f"Expected portfolio-item-{item_id} to FAIL/BLOCK ({context}), "
                    f"but explicit status attribute was {explicit_attr!r} ({info['headerText'][:200]!r})."
                )
            return
        if explicit_attr in {"failed", "fail", "blocked", "false", "incomplete", "pending", "onvoldoende"}:
            if expected_passed:
                self.fail(
                    f"Expected portfolio-item-{item_id} to PASS ({context}), "
                    f"but explicit status attribute was {explicit_attr!r} ({info['headerText'][:200]!r})."
                )
            return

        # Prefer dedicated status element / card header so sub-test badges inside multi-test cards do not collide.
        summary_text = ""
        for candidate in (info["statusElText"], info["headerText"], info["fullText"]):
            if candidate and (_PASS_STATUS_RE.search(candidate) or _FAIL_STATUS_RE.search(candidate)):
                summary_text = candidate
                break
        if not summary_text:
            summary_text = info["fullText"]

        if expected_passed:
            self.assertRegex(
                summary_text,
                _PASS_STATUS_RE,
                f"Expected portfolio-item-{item_id} overall status to PASS ({context}), got: {summary_text[:300]!r}",
            )
            self.assertNotRegex(
                summary_text,
                re.compile(r"\b(?:onvoldoende|niet\s+behaald|geblokkeerd|blocked|not\s+passed|failed)\b", re.IGNORECASE),
                f"Expected portfolio-item-{item_id} overall status NOT to be fail/blocked ({context}), got: {summary_text[:300]!r}",
            )
        else:
            is_fail = bool(_FAIL_STATUS_RE.search(summary_text))
            has_unnegated_pass = bool(
                re.search(r"(?<!niet\s)(?<!not\s)\b(?:behaald|geslaagd|passed)\b", summary_text, re.I)
            )
            self.assertTrue(
                is_fail and not has_unnegated_pass,
                f"Expected portfolio-item-{item_id} overall status to FAIL/BLOCK ({context}), got: {summary_text[:300]!r}",
            )

    def _assert_progression_status(
        self,
        expected_unlocked: bool,
        context: str,
        required_pattern: str | None = None,
    ) -> None:
        badge = self.page.get_by_test_id("progression-status-badge")
        badge.wait_for(state="visible")
        text = badge.inner_text()
        status_attr = (badge.get_attribute("data-status") or "").lower()
        combined = f"{status_attr} {text}"

        if expected_unlocked:
            self.assertRegex(
                combined,
                _PASS_STATUS_RE,
                f"Expected progression-status-badge to show UNLOCKED/DOORSTROOM ({context}), got: {combined!r}",
            )
            self.assertNotRegex(
                combined,
                re.compile(r"\b(?:geblokkeerd|blocked|niet\s+behaald|niet\s+gereed|onvoldoende)\b", re.IGNORECASE),
                f"Expected progression-status-badge NOT to show blocked ({context}), got: {combined!r}",
            )
        else:
            self.assertRegex(
                combined,
                _FAIL_STATUS_RE,
                f"Expected progression-status-badge to show BLOCKED ({context}), got: {combined!r}",
            )

        if required_pattern is not None:
            # Check badge and its parent container (blocking reasons list often sits beside the badge).
            region_text = badge.evaluate("el => (el.parentElement ? el.parentElement.innerText : el.innerText) || ''")
            self.assertRegex(
                f"{combined}\n{region_text}",
                re.compile(required_pattern, re.IGNORECASE),
                f"Expected progression panel ({context}) to match /{required_pattern}/i, got: {region_text[:400]!r}",
            )

    def _answer_and_submit_active_quiz(self) -> str:
        """Answer all visible practice quiz questions in View 3 and click `quiz-submit-btn`."""
        submit_btn = self.page.get_by_test_id("quiz-submit-btn")
        if submit_btn.count() == 0 or not submit_btn.first.is_visible():
            # Select first available quiz/unit if quiz list is presented before the quiz form.
            selectors = self.page.locator("select:visible")
            if selectors.count() > 0:
                selectors.first.evaluate(
                    "el => { if (el.options.length > 1 && !el.value) { el.selectedIndex = 1; el.dispatchEvent(new Event('change', {bubbles: true})); } }"
                )
            start_btn = self.page.locator("button:visible").filter(
                has_text=re.compile(r"start|oefen|quiz|open|unit", re.I)
            )
            if submit_btn.count() == 0 and start_btn.count() > 0:
                start_btn.first.click()

        submit_btn.wait_for(state="visible")

        # Answer radio groups, choice buttons, and fill-in-the-blank text inputs.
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
                for (const inp of Array.from(document.querySelectorAll('input[type="text"]'))) {
                    if (inp.offsetParent === null || inp.disabled) continue;
                    if (!inp.value) {
                        const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
                        setter.call(inp, 'example');
                        inp.dispatchEvent(new Event('input', { bubbles: true }));
                        inp.dispatchEvent(new Event('change', { bubbles: true }));
                    }
                }
            }"""
        )

        # If MCQ options are rendered as buttons rather than radio inputs, click the first option per question block.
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

        submit_btn.click()
        return self.page.locator("body").inner_text()

    def _verify_practice_audio_decodes(self, expected_level: str) -> dict[str, Any]:
        """Verify `listening-audio-player` loads and decodes a real student-safe MP3 in Chromium."""
        player = self.page.get_by_test_id("listening-audio-player")
        player.wait_for(state="visible")
        tag = player.evaluate("el => el.tagName.toUpperCase()")
        audio_el = player if tag == "AUDIO" else player.locator("audio").first
        self.assertGreater(audio_el.count(), 0, "Expected an HTML5 <audio> element inside listening-audio-player.")

        audio_el.evaluate(
            """el => {
                if (el.readyState < 1) {
                    el.preload = 'metadata';
                    el.load();
                }
            }"""
        )
        self.page.wait_for_function(
            """() => {
                const container = document.querySelector('[data-testid="listening-audio-player"]');
                if (!container) return false;
                const a = container.tagName === 'AUDIO' ? container : container.querySelector('audio');
                return Boolean(a && a.readyState >= 1 && Number.isFinite(a.duration) && a.duration > 0);
            }""",
            timeout=10_000,
        )
        info: dict[str, Any] = audio_el.evaluate(
            """el => ({
                src: el.currentSrc || el.getAttribute('src') || (el.querySelector('source')?.getAttribute('src') || ''),
                readyState: el.readyState,
                duration: el.duration,
                error: el.error ? el.error.message || el.error.code : null,
            })"""
        )
        self.assertIsNone(info["error"], f"HTML5 <audio> error on {expected_level}: {info}")
        self.assertGreaterEqual(info["readyState"], 1, f"Audio metadata did not load: {info}")
        self.assertGreater(info["duration"], 10.0, f"Expected real practice MP3 (>10s), got: {info}")
        self.assertIn(".mp3", info["src"].lower(), f"Expected MP3 src on <audio>, got: {info}")
        self.assertNotRegex(
            info["src"],
            re.compile(r"final_exam|final_l\d|subtest|niveaumeting", re.IGNORECASE),
            f"Confidential exam/subtest audio leaked into View 3 player: {info['src']}",
        )
        return info

    # ------------------------------------------------------------------
    # Scenario 1 — MBO-4 Regulier Teacher Cohort Workflow
    # ------------------------------------------------------------------

    def test_scenario_1_mbo4_regulier_teacher_cohort_workflow(self) -> None:
        """Scenario 1: Dutch BOM CSV -> 69.75% borderline B1 -> override -> enroll -> Week 9/10 -> 7 B1 items + rubric + 2/3 vocab -> 85/80/75/40 Final Exam -> Certificate + BOM SLB CSV."""
        self.switch_role("Docent")
        self.navigate_to("nav-placement")
        self._select_placement_track("regulier_b1")

        # 1. Upload Dutch ;-delimited UTF-8 BOM cohort CSV (borderline 69.75% B1, clear B2 w/ decimal commas, clear A2).
        cohort_csv = (
            "\uFEFFNaam;Lezen;Luisteren;Schrijven;Spreken\r\n"
            "Sanne de Vries;70;70;69;70\r\n"
            "Bram Jansen;82,5;78,5;75,0;84,0\r\n"
            "Nadia El-Amrani;42;45;40;41\r\n"
        ).encode("utf-8")
        self._upload_placement_csv("mbo4_regulier_cohort.csv", cohort_csv, "Sanne de Vries")

        sanne_id, sanne_row = self._find_placement_row("Sanne de Vries")
        _, bram_row = self._find_placement_row("Bram Jansen")
        nadia_id, nadia_row = self._find_placement_row("Nadia El-Amrani")

        # 2. Verify unrounded 69.75% -> B1 + borderline warning on Sanne, B2 on Bram, A2 on Nadia.
        sanne_advice = self._get_placement_advice_text(sanne_row)
        self.assertRegex(
            sanne_advice,
            r"69[.,]75",
            f"Expected exact unrounded mean 69.75% on Sanne de Vries row, got: {sanne_advice!r}",
        )
        self.assertRegex(
            sanne_advice,
            r"\bB1\b",
            f"Expected unrounded B1 advice (NOT B2) for 69.75% student, got: {sanne_advice!r}",
        )
        self.assertNotRegex(
            sanne_advice,
            r"\bB2\b",
            f"69.75% borderline student MUST NOT round up to B2! Got row text: {sanne_advice!r}",
        )
        self.assertRegex(
            sanne_advice,
            _BORDERLINE_RE,
            f"Expected borderline warning for 69.75% student, got: {sanne_advice!r}",
        )
        bram_advice = self._get_placement_advice_text(bram_row)
        self.assertRegex(
            bram_advice,
            r"\bB2\b",
            f"Expected B2 placement advice for Bram Jansen (80.0%), got: {bram_advice!r}",
        )
        nadia_advice = self._get_placement_advice_text(nadia_row)
        self.assertRegex(
            nadia_advice,
            r"\bA2\b",
            f"Expected A2 placement advice for Nadia El-Amrani (42.0%), got: {nadia_advice!r}",
        )
        self.assertNotRegex(
            nadia_advice,
            r"\bB1\b",
            f"Expected Nadia El-Amrani (42.0%) NOT to be B1 prior to teacher override, got: {nadia_advice!r}",
        )

        # 3. Apply teacher manual override + note on Nadia (A2 -> B1), proving override updates placement & enrollment.
        self._apply_placement_override(
            nadia_id,
            "B1",
            "Sterke intake-motivatie; start op B1 met herplaatsingscheck in week 6.",
        )
        nadia_advice_after = self._get_placement_advice_text(nadia_row)
        override_val = self.page.get_by_test_id(f"placement-override-{nadia_id}").evaluate(
            """el => {
                if (el.tagName === 'SELECT') return el.value || (el.options[el.selectedIndex]?.textContent || '');
                const sel = el.querySelector('select');
                if (sel) return sel.value || (sel.options[sel.selectedIndex]?.textContent || '');
                const pressed = el.querySelector('[aria-pressed="true"], [aria-checked="true"], [data-active="true"], input:checked');
                if (pressed) return pressed.value || pressed.textContent || '';
                return el.textContent || '';
            }"""
        )
        self.assertTrue(
            bool(re.search(r"\bB1\b", nadia_advice_after))
            or bool(re.search(r"\bB1\b", str(override_val), re.IGNORECASE)),
            f"Expected manual override to B1 reflected on Nadia row advice or active override control; "
            f"advice={nadia_advice_after!r}, override_val={override_val!r}",
        )

        # 4. 1-click enroll overridden B1 student (Nadia) into View 2 Portfolio and verify all 7 B1 items render.
        self._enroll_and_open_portfolio(nadia_id, "Nadia El-Amrani", "B1")
        # Also confirm Sanne's row remains cleanly enrolled-ready in placement state.
        self.assertTrue(sanne_id, "Expected valid placement student ID for Sanne de Vries.")

        # 5. Week 9 MUST block progression even after all 7 B1 portfolio items and Final Exam pass!
        self.fill_number_control(self.page.get_by_test_id("portfolio-weeks-input"), 9)

        # Complete all 7 B1 items (interactive 100p rubric modal on b1_informal_writing + 2-of-3 vocab pass).
        self._score_via_interactive_rubric_modal("b1_informal_writing")
        self._assert_item_status("b1_informal_writing", True, "after saving interactive 100p rubric modal")

        self._record_multi_subtest_scores("b1_vocab", [75, 62, 78])
        self._assert_item_status("b1_vocab", True, "B1 vocab 2-of-3 pass [75, 62, 78]")

        for item_id in ("b1_spelling", "b1_grammar", "b1_skills", "b1_book1", "b1_book2"):
            self._record_single_portfolio_score(item_id, 80)
            self._assert_item_status(item_id, True, f"B1 item {item_id} scored 80%")

        # 6. Enter compensated Final Exam (85/80/75/40 -> mean 70.0%, inclusive 40% floor -> PASS).
        self._enter_final_exam_scores(reading=85, listening=80, speaking=75, writing=40)

        # Gate 1: Week 9 blocks Doorstroom!
        self._assert_progression_status(
            expected_unlocked=False,
            context="B1 student at Week 9 with all 7 items & Final Exam passed",
            required_pattern=r"10|week|weken",
        )

        # 7. Advance to Week 10 -> progression immediately unlocks to B1 -> B2 Doorstroom!
        self.fill_number_control(self.page.get_by_test_id("portfolio-weeks-input"), 10)
        self._assert_progression_status(
            expected_unlocked=True,
            context="B1 student at Week 10 with all 7 items & compensated Final Exam 85/80/75/40",
            required_pattern=r"B2|doorstroom|behaald|geslaagd|passed",
        )

        # 8. Verify @media print A4 Portfolio Certificate renders cleanly (stub window.print to avoid blocking dialog).
        cert_btn = self.page.get_by_test_id("certificate-print-btn")
        cert_btn.wait_for(state="visible")
        self.page.evaluate("() => { window.__e2ePrintCalled = false; window.print = () => { window.__e2ePrintCalled = true; }; }")
        cert_btn.click()
        self.expect_print_view_clean()
        body_text = self.page.locator("body").inner_text()
        self.assertIn("Nadia El-Amrani", body_text, "Expected student name on printable portfolio view.")

        # 9. Download SLB Portfolio CSV & verify leading UTF-8 BOM + enrolled student record present.
        csv_name, csv_bytes = self.download_and_read_bytes(self.page.get_by_test_id("portfolio-csv-export"))
        self.assertTrue(csv_name.lower().endswith(".csv"), f"Expected .csv filename, got {csv_name!r}")
        self.assertTrue(
            csv_bytes.startswith(b"\xef\xbb\xbf"),
            f"SLB Portfolio CSV export {csv_name!r} missing required UTF-8 BOM (first 16 bytes: {csv_bytes[:16]!r}).",
        )
        csv_text = csv_bytes.decode("utf-8-sig")
        self.assertIn("Nadia El-Amrani", csv_text, "Enrolled student missing from SLB Portfolio CSV export.")
        self.assertRegex(csv_text, r"\bB1\b", "Expected level B1 in SLB Portfolio CSV export.")

        self.assert_no_browser_errors()

    # ------------------------------------------------------------------
    # Scenario 2 — MBO-4 Tweetalig Hoog B2 -> C1 Oral Defence Gate
    # ------------------------------------------------------------------

    def test_scenario_2_mbo4_tweetalig_hoog_b2_to_c1_oral_defence_gate(self) -> None:
        """Scenario 2: Track hoog_b2 (>=70% -> C1) -> enroll C1 (9 items) -> c1_book1 82% without oral defence blocks C1 -> toggle oral defence unlocks C1 progression."""
        self.switch_role("Docent")
        self.navigate_to("nav-placement")
        self._select_placement_track("hoog_b2")

        # 1. Enter >= 70% scores on hoog_b2 -> verify C1 placement advice.
        lucas_id, lucas_row = self._add_placement_student("Lucas Vermeer", 78, 76, 74, 80)
        lucas_advice = self._get_placement_advice_text(lucas_row)
        self.assertRegex(
            lucas_advice,
            r"\bC1\b",
            f"Expected C1 advice for hoog_b2 student scoring 77.0%, got: {lucas_advice!r}",
        )

        # 2. 1-click enroll into C1 Portfolio (verify all 9 C1 items rendered).
        self._enroll_and_open_portfolio(lucas_id, "Lucas Vermeer", "C1")

        # 3. Set weeks = 10 & grade c1_book1 written analysis 82% with oral defence UNCHECKED.
        self.fill_number_control(self.page.get_by_test_id("portfolio-weeks-input"), 10)
        self._record_single_portfolio_score("c1_book1", 82)
        c1_book1_card = self.page.get_by_test_id("portfolio-item-c1_book1")
        self._set_oral_defence(c1_book1_card, passed=False)

        # 4. Complete remaining 8 C1 items (incl. 2/2 collocations, 2/2 vocab, 3/3 ERK subtests) + passing C1 Final Exam.
        self._record_multi_subtest_scores("c1_collocations", [80, 76])
        self._assert_item_status("c1_collocations", True, "C1 collocations 2/2 passed [80, 76]")

        self._record_multi_subtest_scores("c1_vocab", [78, 82])
        self._assert_item_status("c1_vocab", True, "C1 vocab 2/2 passed [78, 82]")

        self._record_multi_subtest_scores("c1_skills", [75, 80, 74])
        self._assert_item_status("c1_skills", True, "C1 ERK skills 3/3 subtests passed [75, 80, 74]")

        for item_id in (
            "c1_academic_writing_1",
            "c1_academic_writing_2",
            "c1_grammar",
            "c1_tedxtalk",
            "c1_book2",
        ):
            self._record_single_portfolio_score(item_id, 82)
            self._assert_item_status(item_id, True, f"C1 item {item_id} scored 82%")

        self._enter_final_exam_scores(reading=82, listening=78, speaking=80, writing=76)

        # 5. c1_book1 AND overall C1 progression MUST remain BLOCKED until oral defence passes!
        self._assert_item_status(
            "c1_book1",
            False,
            "c1_book1 written=82% with mandatory 5-min oral defence unchecked",
        )
        self._assert_progression_status(
            expected_unlocked=False,
            context="C1 student with c1_book1 oral defence unchecked",
            required_pattern=r"verdediging|oral|defen[cs]e|c1_book1|book\s+assignment\s+1|portfolio",
        )

        # 6. Toggle mandatory 5-min oral defence to passed -> both c1_book1 AND C1 progression immediately unlock!
        self._set_oral_defence(c1_book1_card, passed=True)
        self._assert_item_status(
            "c1_book1",
            True,
            "c1_book1 written=82% after passing mandatory 5-min oral defence",
        )
        self._assert_progression_status(
            expected_unlocked=True,
            context="C1 student after toggling c1_book1 oral defence to passed",
            required_pattern=r"C2|doorstroom|behaald|geslaagd|passed",
        )

        self.assert_no_browser_errors()

    # ------------------------------------------------------------------
    # Scenario 3 — Student 40-Minute Independent Self-Study Session
    # ------------------------------------------------------------------

    def test_scenario_3_student_40min_independent_self_study_session(self) -> None:
        """Scenario 3: Student role -> View 3 B1 -> flashcards flip & mastery -> grammar quiz submit & feedback -> MP3 listening decode + post-submit transcript -> reload persistence."""
        self.switch_role("Student")
        self.navigate_to("nav-selfstudy")

        b1_btn = self.page.get_by_test_id("selfstudy-level-b1")
        b1_btn.wait_for(state="visible")
        b1_btn.click()

        # 1. Flashcards: flip card & mark mastery.
        self.page.get_by_test_id("selfstudy-tab-flashcards").click()
        flip_btn = self.page.get_by_test_id("flashcard-flip-btn")
        flip_btn.wait_for(state="visible")

        before_flip = self.page.locator("main, #root, body").first.inner_text()
        flip_btn.click()
        after_flip = self.page.locator("main, #root, body").first.inner_text()
        self.assertNotEqual(
            before_flip.strip(),
            after_flip.strip(),
            "Clicking [data-testid='flashcard-flip-btn'] produced no visible card flip change.",
        )

        mastery_btn = self.page.locator("button:visible").filter(has_text=_MASTERY_BTN_RE)
        self.assertGreater(
            mastery_btn.count(),
            0,
            "Expected a flashcard mastery button (e.g. 'Ken ik' / 'Beheerst' / 'Mastered') after flipping card.",
        )
        mastery_btn.first.click()

        # 2. Grammar practice quiz: answer, submit, verify instant explanation feedback & mastery indicator.
        self.page.get_by_test_id("selfstudy-tab-quizzes").click()
        quiz_after_text = self._answer_and_submit_active_quiz()
        self.assertRegex(
            quiz_after_text,
            re.compile(
                r"\d+\s*%|\d+\s*/\s*\d+|uitleg|explanation|score|beheerst|voldoende|onvoldoende|juist|correct|feedback",
                re.IGNORECASE,
            ),
            f"Expected instant grading feedback & score indicator after clicking quiz-submit-btn; got: {quiz_after_text[:400]!r}",
        )

        # 3. Listening practice: real MP3 decode + quiz submission + post-submit transcript reveal.
        self.page.get_by_test_id("selfstudy-tab-listening").click()
        self._verify_practice_audio_decodes("b1")

        # Submit listening quiz if quiz-submit-btn is rendered in listening tab.
        if self.page.get_by_test_id("quiz-submit-btn").count() > 0:
            self._answer_and_submit_active_quiz()

        transcript_toggle = self.page.get_by_test_id("listening-transcript-toggle")
        transcript_toggle.wait_for(state="visible")
        before_transcript = self.page.locator("main, #root, body").first.inner_text()
        transcript_toggle.click()
        after_transcript = self.page.locator("main, #root, body").first.inner_text()
        self.assertGreater(
            len(after_transcript.strip()),
            len(before_transcript.strip()) + 30,
            "Clicking [data-testid='listening-transcript-toggle'] did not reveal listening transcript text.",
        )

        # 4. Reload browser and verify progress persists in `engels_op_niveau_state_v1`.
        self.page.reload(wait_until="networkidle")
        persisted = self.get_storage_state()
        self.assertIsNotNone(
            persisted,
            f"Expected persisted state in window.localStorage[{helpers.LOCAL_STORAGE_KEY!r}] after reload.",
        )
        assert persisted is not None
        self.assertEqual(persisted.get("version"), 1, f"Unexpected state version: {persisted}")
        self.assertEqual(
            str(persisted.get("roleMode", "")).lower(),
            "student",
            f"Expected roleMode='student' persisted across reload, got: {persisted.get('roleMode')!r}",
        )
        progress = persisted.get("selfStudyProgress")
        self.assertTrue(
            bool(progress),
            f"Expected non-empty selfStudyProgress persisted in {helpers.LOCAL_STORAGE_KEY}, got: {persisted!r}",
        )

        self.assert_no_browser_errors()

    # ------------------------------------------------------------------
    # Scenario 4 — B2 Student Blocking & Recovery
    # ------------------------------------------------------------------

    def test_scenario_4_b2_student_blocking_and_recovery(self) -> None:
        """Scenario 4: B2 student -> b2_grammar_p2 [85,80,90,75,68] FAILS & b2_pechakucha 100%(20p)+60%(48p)=68% FAILS -> retry both >=70% -> both PASS & unblock B2 progression."""
        self.switch_role("Docent")
        self.navigate_to("nav-placement")
        self._select_placement_track("regulier_b1")

        # 1. Place & enroll B2 student (all 8 B2 items verified).
        daan_id, daan_row = self._add_placement_student("Daan Bakker", 78, 80, 74, 76)
        daan_advice = self._get_placement_advice_text(daan_row)
        self.assertRegex(daan_advice, r"\bB2\b", f"Expected B2 advice for 77.0% regulier_b1 student, got: {daan_advice!r}")
        self._enroll_and_open_portfolio(daan_id, "Daan Bakker", "B2")

        # 2. Satisfy weeks=10, remaining 6 B2 items, and passing B2 Final Exam so ONLY b2_grammar_p2 & b2_pechakucha block.
        self.fill_number_control(self.page.get_by_test_id("portfolio-weeks-input"), 10)
        self._record_multi_subtest_scores("b2_vocab", [80, 76])
        self._record_multi_subtest_scores("b2_skills", [78, 74])
        for item_id in ("b2_formal_writing", "b2_grammar_p1", "b2_book1", "b2_book2"):
            self._record_single_portfolio_score(item_id, 80)
        self._enter_final_exam_scores(reading=76, listening=80, speaking=78, writing=74)

        # 3. Record b2_grammar_p2 5 micro-tests as [85, 80, 90, 75, 68] -> MUST FAIL!
        self._record_multi_subtest_scores("b2_grammar_p2", [85, 80, 90, 75, 68])
        self._assert_item_status(
            "b2_grammar_p2",
            False,
            "B2 Grammar P2 micro-tests [85, 80, 90, 75, 68] (5th below 70%)",
        )

        # 4. Record b2_pechakucha weighted 20/80: Script 100% (20p) + Live 60% (48p) = 68% -> MUST FAIL!
        self._record_weighted_pechakucha_scores(script_pct=100, live_pct=60)
        self._assert_item_status(
            "b2_pechakucha",
            False,
            "B2 Pecha Kucha 20/80 weighted Script 100% (20p) + Live 60% (48p) = 68%",
        )

        self._assert_progression_status(
            expected_unlocked=False,
            context="B2 student blocked by b2_grammar_p2 (68% 5th micro-test) and b2_pechakucha (68% weighted)",
        )

        # 5. Recovery: retry 5th grammar micro-test to 76% (>=70%) and Pecha Kucha live to 75% (20+60=80% >=70%).
        self._record_multi_subtest_scores(
            "b2_grammar_p2",
            [85, 80, 90, 75, 68],
            retry_index=4,
            retry_score=76,
        )
        self._assert_item_status(
            "b2_grammar_p2",
            True,
            "B2 Grammar P2 after retrying 5th micro-test from 68% to 76%",
        )

        self._record_weighted_pechakucha_scores(script_pct=100, live_pct=75, attempt_index=1)
        self._assert_item_status(
            "b2_pechakucha",
            True,
            "B2 Pecha Kucha after retrying Live from 60% to 75% (weighted 80%)",
        )

        # 6. Both items recovered -> B2 progression immediately unblocks!
        self._assert_progression_status(
            expected_unlocked=True,
            context="B2 student after recovering both b2_grammar_p2 and b2_pechakucha",
            required_pattern=r"C1|doorstroom|behaald|geslaagd|passed",
        )

        self.assert_no_browser_errors()

    # ------------------------------------------------------------------
    # Scenario 5 — A2 Starter Bilingual Experience & Basis Rubrics
    # ------------------------------------------------------------------

    def test_scenario_5_a2_starter_bilingual_experience_and_basis_rubrics(self) -> None:
        """Scenario 5: A2 bilingual NL/EN content + 4 revised 100p basis rubrics (50/30/20, 50/50, 40/30/30, 4x25p) + -10% listening tracks + Playwright A2 View 2 (2/3 vocab, rubric modal) & View 3 bilingual self-study."""
        # Part A: Authoritative A2 Content Contract Verification
        a2_data = _fail_missing_level(self, "a2")

        self.assertEqual(
            a2_data.get("instruction_language_mode"),
            "bilingual_nl_en",
            f"Expected A2 instruction_language_mode == 'bilingual_nl_en', got {a2_data.get('instruction_language_mode')!r}",
        )

        # Grammar units: all 8 must provide both EN and NL explanations with calibrated Dutch ratio.
        grammar_units = a2_data.get("grammar_units") or []
        self.assertEqual(len(grammar_units), 8, f"Expected 8 A2 grammar units, got {len(grammar_units)}")
        nl_grammar_chunks: list[str] = []
        en_grammar_chunks: list[str] = []
        for gunit in grammar_units:
            en_md = str(gunit.get("explanation_en_md") or "").strip()
            nl_md = str(gunit.get("explanation_nl_md") or "").strip()
            self.assertGreater(len(en_md), 15, f"Missing/short explanation_en_md on A2 grammar unit {gunit.get('id')}")
            self.assertGreater(len(nl_md), 15, f"Missing/short explanation_nl_md on A2 grammar unit {gunit.get('id')}")
            en_grammar_chunks.append(en_md)
            nl_grammar_chunks.append(nl_md)

        nl_grammar_stats = helpers.compute_nl_en_stats("\n".join(nl_grammar_chunks))
        self.assertGreaterEqual(
            nl_grammar_stats["nl_share"],
            0.60,
            f"A2 explanation_nl_md must be genuinely Dutch (nl_share >= 0.60), got: {nl_grammar_stats}",
        )
        en_student_stats = helpers.compute_nl_en_stats(
            "\n".join(en_grammar_chunks) + "\n" + helpers.collect_level_student_en_text(a2_data)
        )
        self.assertGreaterEqual(
            en_student_stats["en_share"],
            0.70,
            f"A2 English grammar + reading/listening texts must maintain en_share >= 0.70, got: {en_student_stats}",
        )

        # Module lessons must include bilingual Dutch support.
        modules = a2_data.get("modules") or []
        mod_ids = {m.get("id") for m in modules if isinstance(m, dict)}
        self.assertTrue(
            set(_A2_BASIS_RUBRIC_SPLITS).issubset(mod_ids),
            f"Missing A2 basis modules; expected {sorted(_A2_BASIS_RUBRIC_SPLITS)}, found {sorted(mod_ids)}",
        )
        support_chunks: list[str] = []
        for mod in modules:
            for lesson in mod.get("lessons") or []:
                nl_supp = str(lesson.get("theory_nl_support_md") or "").strip()
                theory_md = str(lesson.get("theory_md") or "").strip()
                if nl_supp:
                    support_chunks.append(nl_supp)
                else:
                    # Bilingual inline fallback in theory_md must contain measurable Dutch support.
                    stats = helpers.compute_nl_en_stats(theory_md)
                    self.assertGreater(
                        stats["nl_hits"],
                        0,
                        f"A2 lesson {mod.get('id')}.L{lesson.get('lesson_number')} lacks both "
                        "theory_nl_support_md and bilingual NL support in theory_md.",
                    )
                    support_chunks.append(theory_md)

        rubric_and_mod_text = "\n".join(support_chunks) + "\n" + helpers.collect_level_rubric_text(a2_data)
        self.assertGreaterEqual(
            helpers.compute_nl_en_stats(rubric_and_mod_text)["nl_hits"],
            10,
            "Expected substantial bilingual Dutch support across A2 modules and rubrics (nl_hits >= 10).",
        )

        # Exact 4 revised 100p basis rubrics: 50/30/20, 50/50, 40/30/30, 4x25p.
        rubrics_by_linked = {
            r.get("linked_item_id"): r
            for r in (a2_data.get("rubrics") or [])
            if isinstance(r, dict)
        }
        rubrics_by_id = {
            r.get("id"): r
            for r in (a2_data.get("rubrics") or [])
            if isinstance(r, dict)
        }
        modules_by_id = {m.get("id"): m for m in modules if isinstance(m, dict)}

        for item_id, expected_split in _A2_BASIS_RUBRIC_SPLITS.items():
            mod = modules_by_id[item_id]
            rid = (mod.get("assessment") or {}).get("rubric_id")
            rubric = rubrics_by_id.get(rid) or rubrics_by_linked.get(item_id)
            self.assertIsNotNone(rubric, f"Missing 100p rubric for A2 basis item {item_id!r} (rubric_id={rid!r}).")
            assert rubric is not None
            self.assertEqual(rubric.get("total_points"), 100, f"Rubric {item_id} total_points != 100")
            criteria = rubric.get("criteria") or []
            actual_split = sorted((int(c["max_points"]) for c in criteria), reverse=True)
            self.assertEqual(
                actual_split,
                expected_split,
                f"A2 basis rubric {item_id!r} criterion max_points split mismatch: expected {expected_split}, got {actual_split}",
            )
            crit_names = [str(c.get("name", "")).strip().lower() for c in criteria]
            self.assertEqual(
                len(crit_names),
                len(set(crit_names)),
                f"Duplicate criterion names detected in A2 rubric {item_id!r}: {crit_names}",
            )
            for crit in criteria:
                pts = [int(b["points"]) for b in crit["bands"]]
                self.assertEqual(pts[0], int(crit["max_points"]))
                self.assertEqual(pts[-1], 0)
                self.assertEqual(pts, sorted(pts, reverse=True))

        # Slower-paced A2 listening tracks (`speech_rate` in -15%..-5%, incl. "-10%").
        a2_tracks = a2_data.get("listening_tracks") or []
        a2_erk_tracks = [t for t in a2_tracks if isinstance(t, dict) and t.get("purpose") == "practice_erk"]
        self.assertEqual(len(a2_erk_tracks), 8, f"Expected 8 A2 ERK listening tracks, found {len(a2_erk_tracks)}")
        non_slow: list[tuple[Any, Any]] = []
        for t in a2_erk_tracks:
            rate_s = str(t.get("speech_rate", "")).strip()
            m_rate = re.fullmatch(r"-(\d+)%", rate_s)
            if not m_rate or not (5 <= int(m_rate.group(1)) <= 15):
                non_slow.append((t.get("id"), t.get("speech_rate")))
        self.assertEqual(
            non_slow,
            [],
            f"Expected slower-paced negative speech_rate (-15%..-5%, e.g. '-10%') on all A2 ERK practice listening tracks; found: {non_slow}",
        )

        # Part B: Playwright Chromium A2 View 2 Portfolio & View 3 Self-Study Workflow
        self.switch_role("Docent")
        self.navigate_to("nav-placement")
        self._select_placement_track("regulier_b1")
        youssef_id, youssef_row = self._add_placement_student("Youssef Amrani", 40, 44, 38, 42)
        youssef_advice = self._get_placement_advice_text(youssef_row)
        self.assertRegex(youssef_advice, r"\bA2\b", f"Expected A2 placement advice for 41.0% student, got: {youssef_advice!r}")

        # Enroll into A2 Portfolio -> verify all 8 A2 items rendered.
        self._enroll_and_open_portfolio(youssef_id, "Youssef Amrani", "A2")

        # Pass 2 of 3 a2_vocab tests ([75, 62, 78] -> PASS).
        self._record_multi_subtest_scores("a2_vocab", [75, 62, 78])
        self._assert_item_status("a2_vocab", True, "A2 vocab 2-of-3 pass [75, 62, 78]")

        # Open an A2 basis rubric modal (a2_introducing) and save passing band score.
        self._score_via_interactive_rubric_modal("a2_introducing")
        self._assert_item_status("a2_introducing", True, "after saving A2 basis rubric modal")

        # Switch to View 3 A2 Self-Study -> bilingual flashcards, quiz & slower-paced MP3 player.
        self.switch_role("Student")
        self.navigate_to("nav-selfstudy")
        a2_btn = self.page.get_by_test_id("selfstudy-level-a2")
        a2_btn.wait_for(state="visible")
        a2_btn.click()

        self.page.get_by_test_id("selfstudy-tab-flashcards").click()
        flip_btn = self.page.get_by_test_id("flashcard-flip-btn")
        flip_btn.wait_for(state="visible")
        before_flip = self.page.locator("main, #root, body").first.inner_text()
        flip_btn.click()
        after_flip = self.page.locator("main, #root, body").first.inner_text()
        self.assertNotEqual(
            before_flip.strip(),
            after_flip.strip(),
            "A2 self-study flashcard failed to flip.",
        )

        self.page.get_by_test_id("selfstudy-tab-quizzes").click()
        quiz_text = self._answer_and_submit_active_quiz()
        self.assertRegex(
            quiz_text,
            re.compile(r"\d+\s*%|\d+\s*/\s*\d+|uitleg|explanation|score|juist|correct|feedback", re.IGNORECASE),
            "Expected instant feedback after submitting A2 practice quiz.",
        )

        self.page.get_by_test_id("selfstudy-tab-listening").click()
        self._verify_practice_audio_decodes("a2")

        self.assert_no_browser_errors()


# ---------------------------------------------------------------------------
# Tier 4 — Full-Package Canvas, Print-Ready Docs & Compliance Audits (Scenarios 6–8)
# ---------------------------------------------------------------------------


class TestTier4PackageAuditScenarios(unittest.TestCase):
    """End-to-end deployment, print-bundle, copyright, confidentiality, and AI-proof audits."""

    # ------------------------------------------------------------------
    # Scenario 6 — Full Teacher Canvas LMS Deployment Audit (All 5 .imscc)
    # ------------------------------------------------------------------

    def test_scenario_6_full_teacher_canvas_lms_deployment_audit(self) -> None:
        """Scenario 6: Audit all 5 .imscc cartridges (00_Niveaumeting + 01_A2..04_C1) for ZIP/XML, 7 modules, audio/file/rubric refs, 100p rubrics, QTI keys/labels, and unpublished security."""
        missing_imscc: list[str] = []
        for key, fname in helpers.CANONICAL_IMSCC_BY_LEVEL.items():
            path = helpers.DIST_CANVAS_DIR / fname
            if not path.is_file():
                missing_imscc.append(f"  - {path.relative_to(helpers.REPO_ROOT)} (key={key})")

        if missing_imscc:
            self.fail(
                "Missing required Canvas Common Cartridge (.imscc) deliverables:\n"
                + "\n".join(missing_imscc)
                + "\nBuild all 5 cartridges with: python3 scripts/build_canvas.py"
            )

        for key, fname in helpers.CANONICAL_IMSCC_BY_LEVEL.items():
            imscc_path = helpers.DIST_CANVAS_DIR / fname
            with self.subTest(cartridge=fname):
                info = helpers.inspect_imscc(imscc_path)
                is_level = key in helpers.LEVEL_IDS

                # 1. Manifest metadata & required course settings XML files.
                self.assertEqual(info["schema"], "IMS Common Cartridge", f"{fname}: wrong schema")
                self.assertEqual(info["schemaversion"], "1.1.0", f"{fname}: wrong schema version")
                for req_entry in (
                    "imsmanifest.xml",
                    "course_settings/course_settings.xml",
                    "course_settings/module_meta.xml",
                    "course_settings/rubrics.xml",
                ):
                    self.assertIn(req_entry, info["file_set"], f"{fname}: missing {req_entry}")

                # 2. Complete manifest & audio referential integrity.
                missing_hrefs = [h for h in info["manifest_hrefs"] if h not in info["file_set"]]
                self.assertEqual(missing_hrefs, [], f"{fname}: broken manifest hrefs: {missing_hrefs}")

                for ref in info["org_identifierrefs"] + info["dependency_refs"]:
                    self.assertIn(ref, info["resource_ids"], f"{fname}: unresolved manifest identifierref {ref!r}")

                for mod in info["modules"]:
                    for it in mod["items"]:
                        if it["identifierref"]:
                            self.assertIn(
                                it["identifierref"],
                                info["resource_ids"],
                                f"{fname}: module item {it['title']!r} has unresolved identifierref {it['identifierref']!r}",
                            )

                min_audio_refs = 8 if is_level else 4
                self.assertGreaterEqual(
                    len(info["audio_ref_paths"]),
                    min_audio_refs,
                    f"{fname}: expected at least {min_audio_refs} embedded MP3 audio refs, found {len(info['audio_ref_paths'])}",
                )
                for rel_path in info["audio_ref_paths"]:
                    self.assertIn(
                        f"web_resources/{rel_path}",
                        info["file_set"],
                        f"{fname}: $IMS-CC-FILEBASE$/{rel_path} missing from web_resources/ inside ZIP",
                    )

                # 3. 100-point rubrics & assignment rubric cross-references.
                rubrics_by_id = {r["identifier"]: r for r in info["rubrics"]}
                self.assertGreater(len(rubrics_by_id), 0, f"{fname}: expected at least 1 Canvas rubric")
                for rub in info["rubrics"]:
                    self.assertEqual(
                        rub["points_possible"],
                        100.0,
                        f"{fname}: rubric {rub['identifier']!r} points_possible != 100.0",
                    )
                    crit_sum = sum(c["points"] for c in rub["criteria"])
                    self.assertEqual(
                        crit_sum,
                        100.0,
                        f"{fname}: rubric {rub['identifier']!r} criteria sum {crit_sum} != 100.0",
                    )
                    for crit in rub["criteria"]:
                        pts = [r["points"] for r in crit["ratings"]]
                        self.assertGreaterEqual(len(pts), 2, f"{fname}: rubric {rub['identifier']!r} too few ratings")
                        self.assertEqual(pts[0], crit["points"], f"{fname}: top rating != criterion points")
                        self.assertEqual(pts[-1], 0.0, f"{fname}: bottom rating != 0.0")
                        self.assertEqual(pts, sorted(pts, reverse=True), f"{fname}: ratings not descending")

                for assign in info["assignments"]:
                    rub_ref = assign["rubric_identifierref"]
                    if rub_ref:
                        self.assertIn(
                            rub_ref,
                            rubrics_by_id,
                            f"{fname}: assignment {assign['title']!r} references missing rubric {rub_ref!r}",
                        )
                        if is_level:
                            self.assertEqual(
                                assign["rubric_use_for_grading"],
                                "true",
                                f"{fname}: level assignment {assign['title']!r} must emit <rubric_use_for_grading>true</rubric_use_for_grading>",
                            )

                # 4. QTI 1.2 item integrity & language-aware labels.
                self.assertGreater(len(info["assessments"]), 0, f"{fname}: expected QTI assessments")
                all_item_titles: list[str] = []
                all_essay_feedback: list[str] = []
                for quiz in info["assessments"]:
                    self.assertGreater(len(quiz["items"]), 0, f"{fname}: empty QTI quiz {quiz['title']!r}")
                    for item in quiz["items"]:
                        all_item_titles.append(item["title"])
                        qtype = item["question_type"]
                        if qtype in {"multiple_choice_question", "true_false_question"}:
                            self.assertTrue(
                                bool(item["correct_idents"]) and all(c.strip() for c in item["correct_idents"]),
                                f"{fname}: empty or blank correct_ident on {quiz['title']!r} item {item['ident']!r}",
                            )
                            for cid in item["correct_idents"]:
                                self.assertIn(
                                    cid,
                                    item["response_labels"],
                                    f"{fname}: correct_ident {cid!r} not in response_labels {item['response_labels']} on {item['ident']!r}",
                                )
                        elif qtype == "short_answer_question":
                            self.assertTrue(
                                bool(item["correct_idents"]) and all(c.strip() for c in item["correct_idents"]),
                                f"{fname}: short_answer_question {item['ident']!r} missing or blank accepted answer <varequal>",
                            )
                        elif qtype == "essay_question":
                            all_essay_feedback.append(item["feedback_text"])

                joined_titles = "\n".join(all_item_titles)
                joined_essay_fb = "\n".join(all_essay_feedback)
                if key in {"niveaumeting", "a2", "b1"}:
                    self.assertRegex(
                        joined_titles,
                        re.compile(r"\bVraag\b", re.IGNORECASE),
                        f"{fname}: expected Dutch QTI question title label 'Vraag' on {key}.",
                    )
                    if all_essay_feedback:
                        self.assertRegex(
                            joined_essay_fb,
                            re.compile(r"Modelantwoord", re.IGNORECASE),
                            f"{fname}: expected Dutch QTI essay feedback label 'Modelantwoord' on {key}.",
                        )
                else:
                    # B2 & C1: 100% English QTI labels
                    self.assertRegex(
                        joined_titles,
                        re.compile(r"\bQuestion\b", re.IGNORECASE),
                        f"{fname}: expected English QTI question title label 'Question' on {key}.",
                    )
                    self.assertNotRegex(
                        joined_titles,
                        re.compile(r"\bVraag\b", re.IGNORECASE),
                        f"{fname}: Dutch 'Vraag' label leaked into English-only QTI cartridge {key}.",
                    )
                    if all_essay_feedback:
                        self.assertRegex(
                            joined_essay_fb,
                            re.compile(r"Model\s+answer", re.IGNORECASE),
                            f"{fname}: expected English QTI essay feedback label 'Model answer' on {key}.",
                        )
                        self.assertNotRegex(
                            joined_essay_fb,
                            re.compile(r"Modelantwoord", re.IGNORECASE),
                            f"{fname}: Dutch 'Modelantwoord' leaked into English-only QTI cartridge {key}.",
                        )

                # 5. Build resource lookup maps for strict unpublished & QTI setting audits.
                wiki_by_href = {wp["href"]: wp for wp in info["wiki_pages"]}
                assign_by_path = {a["path"]: a for a in info["assignments"]}
                quiz_by_qti = {q["qti_path"]: q for q in info["assessments"] if q["qti_path"]}
                quiz_by_meta = {q["meta_path"]: q for q in info["assessments"]}

                def _resolve_resource(ref: str) -> tuple[dict[str, Any] | None, dict[str, Any] | None, dict[str, Any] | None]:
                    res = info["resources"].get(ref) or {}
                    files = list(res.get("files") or [])
                    if res.get("href"):
                        files.insert(0, res["href"])
                    wp = next((wiki_by_href[f] for f in files if f in wiki_by_href), None)
                    asn = next((assign_by_path[f] for f in files if f in assign_by_path), None)
                    qz = next((quiz_by_qti[f] for f in files if f in quiz_by_qti), None)
                    if qz is None:
                        for dep in res.get("dependencies") or []:
                            dep_files = (info["resources"].get(dep) or {}).get("files") or []
                            qz = next((quiz_by_meta[f] for f in dep_files if f in quiz_by_meta), None)
                            if qz is not None:
                                break
                    return wp, asn, qz

                # Every [DOCENT] item across all 5 packages MUST be unpublished.
                docent_items = [
                    it
                    for mod in info["modules"]
                    for it in mod["items"]
                    if "[DOCENT]" in it["title"].upper()
                ]
                self.assertGreater(len(docent_items), 0, f"{fname}: expected at least 1 [DOCENT] item")
                for it in docent_items:
                    self.assertEqual(
                        it["workflow_state"],
                        "unpublished",
                        f"{fname}: [DOCENT] item {it['title']!r} is published in module_meta.xml!",
                    )
                    if is_level:
                        wp, asn, qz = _resolve_resource(it["identifierref"])
                        if wp is not None:
                            self.assertEqual(
                                wp["meta_workflow_state"],
                                "unpublished",
                                f"{fname}: [DOCENT] wiki page {wp['href']} missing <meta name='workflow_state' content='unpublished'/>",
                            )
                        if asn is not None:
                            self.assertEqual(
                                asn["workflow_state"],
                                "unpublished",
                                f"{fname}: [DOCENT] assignment {asn['path']} must be unpublished",
                            )
                        if qz is not None:
                            self.assertEqual(
                                qz["workflow_state"],
                                "unpublished",
                                f"{fname}: [DOCENT] quiz {qz['meta_path']} must be unpublished",
                            )

                if not is_level:
                    self.assertEqual(len(info["modules"]), 3, f"{fname}: expected 3 modules in Niveaumeting")
                    continue

                # 6. Level-specific checks: 7 modules, sanitized wiki identifiers, Module 7 & summative unpublished security.
                self.assertEqual(
                    len(info["modules"]),
                    7,
                    f"{fname}: expected exactly 7 modules per level, got {len(info['modules'])}: "
                    f"{[m['title'] for m in info['modules']]}",
                )
                for (pos_idx, label, pat), mod in zip(_CANVAS_LEVEL_MODULE_PATTERNS, info["modules"]):
                    self.assertRegex(
                        mod["title"],
                        pat,
                        f"{fname}: Module {pos_idx} expected '{label}', got {mod['title']!r}",
                    )

                for wp in info["wiki_pages"]:
                    self.assertRegex(
                        wp["identifier"],
                        _SANITIZED_IDENT_RE,
                        f"{fname}: unsanitized wiki identifier {wp['identifier']!r} in {wp['href']}",
                    )

                practice_quiz_count = 0
                summative_portfolio_quiz_count = 0
                final_exam_quiz_count = 0

                for mod_idx, mod in enumerate(info["modules"], start=1):
                    is_final_module = mod_idx == 7
                    for it in mod["items"]:
                        wp, asn, qz = _resolve_resource(it["identifierref"])

                        if is_final_module:
                            self.assertEqual(
                                it["workflow_state"],
                                "unpublished",
                                f"{fname}: Module 7 item {it['title']!r} MUST be unpublished in module_meta.xml",
                            )
                            if wp is not None:
                                self.assertEqual(
                                    wp["meta_workflow_state"],
                                    "unpublished",
                                    f"{fname}: Module 7 wiki page {wp['href']} MUST be unpublished",
                                )
                            if asn is not None:
                                self.assertEqual(
                                    asn["workflow_state"],
                                    "unpublished",
                                    f"{fname}: Module 7 assignment {asn['title']!r} MUST be unpublished",
                                )
                            if qz is not None:
                                final_exam_quiz_count += 1
                                self.assertEqual(qz["workflow_state"], "unpublished", f"{fname}: Module 7 quiz {qz['title']!r} must be unpublished")
                                self.assertEqual(qz["quiz_type"], "assignment", f"{fname}: Final Exam quiz {qz['title']!r} must be assignment")
                                self.assertEqual(qz["allowed_attempts"], "1", f"{fname}: Final Exam quiz {qz['title']!r} must allow 1 attempt")
                                self.assertEqual(qz["show_correct_answers"], "false", f"{fname}: Final Exam quiz {qz['title']!r} must hide answers")
                        elif qz is not None:
                            if qz["quiz_type"] == "practice_quiz":
                                practice_quiz_count += 1
                                self.assertEqual(
                                    qz["allowed_attempts"],
                                    "-1",
                                    f"{fname}: practice quiz {qz['title']!r} must have allowed_attempts=-1",
                                )
                                self.assertEqual(
                                    qz["show_correct_answers"],
                                    "true",
                                    f"{fname}: practice quiz {qz['title']!r} must have show_correct_answers=true",
                                )
                                self.assertIn(
                                    qz["workflow_state"],
                                    {"published", "active"},
                                    f"{fname}: practice quiz {qz['title']!r} should be published",
                                )
                            else:
                                summative_portfolio_quiz_count += 1
                                self.assertEqual(
                                    it["workflow_state"],
                                    "unpublished",
                                    f"{fname}: summative portfolio test {it['title']!r} MUST be unpublished in module_meta.xml",
                                )
                                self.assertEqual(
                                    qz["workflow_state"],
                                    "unpublished",
                                    f"{fname}: summative portfolio test {qz['title']!r} MUST be unpublished in assessment_meta.xml",
                                )
                                self.assertEqual(
                                    qz["allowed_attempts"],
                                    "4",
                                    f"{fname}: summative portfolio test {qz['title']!r} must allow 4 attempts",
                                )
                                self.assertEqual(
                                    qz["show_correct_answers"],
                                    "false",
                                    f"{fname}: summative portfolio test {qz['title']!r} must hide correct answers",
                                )

                self.assertGreater(practice_quiz_count, 0, f"{fname}: expected practice quizzes in level cartridge")
                self.assertGreater(summative_portfolio_quiz_count, 0, f"{fname}: expected unpublished summative portfolio quizzes")
                self.assertGreater(final_exam_quiz_count, 0, f"{fname}: expected unpublished Module 7 Final Exam quizzes")

    # ------------------------------------------------------------------
    # Scenario 7 — Complete Print-Ready Document Bundle Audit (54 Files)
    # ------------------------------------------------------------------

    def test_scenario_7_complete_print_ready_document_bundle_audit(self) -> None:
        """Scenario 7: Audit all 27 PDFs + 27 DOCXs (Deel 0 [3], Niveaumeting [4], A2–C1 [4x5]) for validity, OOXML tables/breaks/footers, Afvinkformulier & rubrics, teacher banners, and zero student leakage."""
        expected_docs: list[tuple[str, str, Path, str]] = []
        # (group, role, stem_path_without_ext, level_or_track_tag)
        for stem in helpers.CANONICAL_ALGEMEEN_DOC_STEMS:
            role = "teacher_handbook" if "Docentenhandleiding" in stem else "student_general"
            expected_docs.append(("algemeen", role, helpers.DIST_DOCS_DIR / "algemeen" / stem, "algemeen"))

        for stem in helpers.CANONICAL_NIVEAUMETING_DOC_STEMS:
            role = "teacher_exam" if "Docent_Antwoorden" in stem else "student_placement"
            track_id = "regulier_b1" if "B1_Regulier" in stem else "hoog_b2"
            expected_docs.append(("niveaumeting", role, helpers.DIST_DOCS_DIR / "niveaumeting" / stem, track_id))

        for lvl in helpers.LEVEL_IDS:
            cefr = helpers.CEFR_BY_LEVEL[lvl]
            for tmpl in helpers.CANONICAL_LEVEL_DOC_STEMS:
                stem = tmpl.format(CEFR=cefr)
                if stem.endswith("02_Studentenbundel"):
                    role = "student_bundle"
                elif stem.endswith("03_Beoordelingsboekje"):
                    role = "student_assessment_booklet"
                elif stem.endswith("04_Docenten_en_Toetsmap"):
                    role = "teacher_exam"
                elif stem.endswith("05_Afsluitende_Toets_Student"):
                    role = "student_final_exam"
                else:
                    role = "student_overview"
                expected_docs.append((lvl, role, helpers.DIST_DOCS_DIR / lvl / stem, lvl))

        self.assertEqual(len(expected_docs), 27, "Canonical print bundle specification must cover exactly 27 doc pairs (54 files).")

        # 1. Presence check across all 54 PDF + DOCX deliverables (report all missing at once).
        missing_files: list[str] = []
        for _, _, stem_path, _ in expected_docs:
            for ext in (".pdf", ".docx"):
                fp = stem_path.with_suffix(ext)
                if not fp.is_file():
                    missing_files.append(f"  - {fp.relative_to(helpers.REPO_ROOT)}")

        if missing_files:
            # Diagnose accidental pre-PROJECT.md reversed filename order (e.g. 01_Curriculum_Overzicht_B1.pdf).
            reversed_hits: list[str] = []
            for lvl in helpers.LEVEL_IDS:
                lvl_doc_dir = helpers.DIST_DOCS_DIR / lvl
                if lvl_doc_dir.is_dir():
                    for p in sorted(lvl_doc_dir.iterdir()):
                        if re.match(r"^0[1-5]_.*_(?:A2|B1|B2|C1)", p.name):
                            reversed_hits.append(str(p.relative_to(helpers.REPO_ROOT)))
            extra = (
                f"\nDetected rejected pre-PROJECT.md filename order: {reversed_hits}"
                if reversed_hits
                else ""
            )
            self.fail(
                f"Missing {len(missing_files)} of 54 required print-ready document deliverables (27 PDFs + 27 DOCXs):\n"
                + "\n".join(missing_files)
                + extra
                + "\nBuild all document bundles with: python3 scripts/build_docs.py"
            )

        # Load ground-truth configs for data-driven anti-leakage & Afvinkformulier checks.
        curriculum_meta = helpers.load_curriculum_meta()
        meta_by_lvl = {lvl["id"]: lvl for lvl in curriculum_meta["levels"]}
        niv_secrets = _extract_confidential_niveaumeting_snippets(helpers.load_niveaumeting_config())
        level_data_map = {lvl: _fail_missing_level(self, lvl) for lvl in helpers.LEVEL_IDS}
        level_secrets_map = {lvl: _extract_confidential_level_snippets(data) for lvl, data in level_data_map.items()}

        # 2. Inspect every PDF and DOCX pair thoroughly.
        for group, role, stem_path, tag in expected_docs:
            pdf_path = stem_path.with_suffix(".pdf")
            docx_path = stem_path.with_suffix(".docx")
            is_level_doc = group in helpers.LEVEL_IDS

            with self.subTest(doc=stem_path.name):
                pdf_info = helpers.inspect_pdf(pdf_path)
                docx_info = helpers.inspect_docx(docx_path)

                # Basic PDF & DOCX validity + CC BY-SA 4.0 license attribution + zero formatting defects.
                self.assertGreaterEqual(pdf_info["pages"], 1, f"{pdf_path.name}: 0 pages")
                self.assertIn("CC BY-SA 4.0", pdf_info["text"], f"{pdf_path.name}: missing CC BY-SA 4.0 notice")
                self.assertGreater(len(docx_info["text"]), 100, f"{docx_path.name}: near-empty DOCX text")
                self.assertIn("CC BY-SA 4.0", docx_info["text"], f"{docx_path.name}: missing CC BY-SA 4.0 notice")

                self.assertEqual(
                    helpers.scan_formatting_defects(pdf_info["text"]),
                    [],
                    f"Formatting defects in {pdf_path.name}",
                )
                self.assertEqual(
                    helpers.scan_formatting_defects(docx_info["text"]),
                    [],
                    f"Formatting defects in {docx_path.name}",
                )

                # OOXML integrity on all 20 level DOCXs (PROJECT.md §3).
                if is_level_doc:
                    self.assertTrue(
                        docx_info["has_page_number_fields"],
                        f"{docx_path.name}: missing OOXML PAGE/NUMPAGES footer fields",
                    )
                    if docx_info["table_count"] > 0:
                        self.assertTrue(
                            docx_info["has_tbl_header"],
                            f"{docx_path.name}: tables missing OOXML <w:tblHeader/>",
                        )
                        self.assertTrue(
                            docx_info["has_cant_split"],
                            f"{docx_path.name}: tables missing OOXML <w:cantSplit/>",
                        )
                    if role in {
                        "student_bundle",
                        "student_assessment_booklet",
                        "teacher_exam",
                        "student_final_exam",
                    }:
                        self.assertTrue(
                            docx_info["has_page_break"],
                            f"{docx_path.name}: multi-section level DOCX missing real OOXML <w:br w:type='page'/>",
                        )
                    if group in {"b1", "b2", "c1"}:
                        self.assertIsNone(
                            helpers.LEGACY_A2_FOOTER_RE.search(pdf_info["text"]),
                            f"{pdf_path.name}: legacy 'Beoordeling A2 Portfolio' regression detected!",
                        )
                        self.assertIsNone(
                            helpers.LEGACY_A2_FOOTER_RE.search(docx_info["text"]),
                            f"{docx_path.name}: legacy 'Beoordeling A2 Portfolio' regression detected!",
                        )

                # 03_Beoordelingsboekje completeness (Afvinkformulier + all portfolio items + 100p rubrics).
                if role == "student_assessment_booklet":
                    lvl_meta = meta_by_lvl[group]
                    lvl_data = level_data_map[group]
                    for label, doc_text in (("PDF", pdf_info["text"]), ("DOCX", docx_info["text"])):
                        norm = _normalize_ws(doc_text)
                        self.assertRegex(
                            norm,
                            re.compile(r"Afvink|Checklist|Taalportfolio|Portfolio", re.IGNORECASE),
                            f"{stem_path.name} ({label}): missing Afvinkformulier / Portfolio heading",
                        )
                        self.assertRegex(
                            norm,
                            re.compile(r"10\s*wek|week\s*10|minimaal\s+10|10\s*week", re.IGNORECASE),
                            f"{stem_path.name} ({label}): missing 10-week tracker reference",
                        )
                        self.assertRegex(
                            norm,
                            re.compile(r"Handtekening|Signature", re.IGNORECASE),
                            f"{stem_path.name} ({label}): missing Student/Teacher signature block",
                        )
                        self.assertRegex(
                            norm,
                            r"\b100\b",
                            f"{stem_path.name} ({label}): missing 100-point rubric scale",
                        )
                        for pitem in lvl_meta["portfolio_items"]:
                            core_title = pitem["title"].split("(")[0].strip()
                            self.assertIn(
                                core_title.lower(),
                                norm.lower(),
                                f"{stem_path.name} ({label}): missing portfolio item {pitem['id']} ({core_title!r})",
                            )
                        for rub in lvl_data.get("rubrics") or []:
                            rtitle = str(rub.get("title", "")).strip()
                            if rtitle:
                                self.assertIn(
                                    rtitle.lower(),
                                    norm.lower(),
                                    f"{stem_path.name} ({label}): missing rubric {rub.get('id')} ({rtitle!r})",
                                )

                # Confidentiality verification: teacher banners vs zero student leakage.
                if role == "teacher_exam":
                    for label, doc_text in (("PDF", pdf_info["text"]), ("DOCX", docx_info["text"])):
                        missing_markers = helpers.scan_teacher_confidentiality(doc_text)
                        self.assertEqual(
                            missing_markers,
                            [],
                            f"{stem_path.name} ({label}): missing required teacher confidential markers: {missing_markers}",
                        )
                elif role != "teacher_handbook":
                    # All student-facing docs MUST have ZERO confidential markers and ZERO leaked keys/transcripts.
                    for label, doc_text in (("PDF", pdf_info["text"]), ("DOCX", docx_info["text"])):
                        leak_hits = helpers.scan_student_confidentiality(doc_text)
                        self.assertEqual(
                            leak_hits,
                            [],
                            f"{stem_path.name} ({label}): confidential marker leaked into student doc: {leak_hits}",
                        )
                        norm_text = _normalize_ws(doc_text)

                        if role == "student_placement":
                            leaked = [s for s in niv_secrets.get(tag, []) if s in norm_text]
                            self.assertEqual(
                                leaked,
                                [],
                                f"{stem_path.name} ({label}): leaked placement key/transcript/assessor text: {leaked[:3]}",
                            )
                        elif role == "student_bundle":
                            sec = level_secrets_map[group]
                            leaked_dlg = [s for s in sec["dialogue_lines"] if s in norm_text]
                            leaked_prm = [s for s in sec["summative_prompts"] if s in norm_text]
                            self.assertEqual(
                                leaked_dlg,
                                [],
                                f"{stem_path.name} ({label}): listening transcript leaked into Studentenbundel: {leaked_dlg[:3]}",
                            )
                            self.assertEqual(
                                leaked_prm,
                                [],
                                f"{stem_path.name} ({label}): summative test prompts leaked into Studentenbundel: {leaked_prm[:3]}",
                            )
                        elif role == "student_final_exam":
                            sec = level_secrets_map[group]
                            leaked_fin = [
                                s
                                for s in (
                                    sec["final_dialogue_lines"]
                                    + sec["final_explanations"]
                                    + sec["final_speaking_secrets"]
                                )
                                if s in norm_text
                            ]
                            self.assertEqual(
                                leaked_fin,
                                [],
                                f"{stem_path.name} ({label}): final exam transcript/key/assessor secret leaked into student exam booklet: {leaked_fin[:3]}",
                            )

    # ------------------------------------------------------------------
    # Scenario 8 — Zero-Copyright, Dual-License & AI-Proof Compliance Audit
    # ------------------------------------------------------------------

    def test_scenario_8_zero_copyright_dual_license_and_ai_proof_compliance_audit(self) -> None:
        """Scenario 8: Full package audit — dual licenses, 98 copyright rules, B2 unit titles, book title-lock, zero placeholders, zero client-bundle key/audio leakage, Orwell EU PD accuracy, and explicit ai_policy across all 4 levels."""
        # 1. Verify full package deliverables exist before running end-to-end compliance sweep.
        missing_components: list[str] = []
        for req_path in (
            helpers.REPO_ROOT / "LICENSE-CONTENT.md",
            helpers.REPO_ROOT / "LICENSE-CODE.md",
            helpers.REPO_ROOT / "README.md",
            helpers.APP_DIR / "src",
            helpers.APP_GENERATED_DATA_DIR / "curriculum_meta.json",
            helpers.APP_GENERATED_DATA_DIR / "placement_meta.json",
            helpers.APP_GENERATED_DATA_DIR / "rubrics_index.json",
            helpers.APP_DIST_DIR / "index.html",
        ):
            if not req_path.exists():
                missing_components.append(f"  - {req_path.relative_to(helpers.REPO_ROOT)}")

        for lvl in helpers.LEVEL_IDS:
            lvl_dir = helpers.CONTENT_DIR / lvl
            if not ((lvl_dir / "meta.json").is_file() or (lvl_dir / "level_data.json").is_file()):
                missing_components.append(f"  - content/{lvl}/ (missing modular JSONs)")
            gen_ss = helpers.APP_GENERATED_DATA_DIR / f"self_study_{lvl}.json"
            if not gen_ss.is_file():
                missing_components.append(f"  - {gen_ss.relative_to(helpers.REPO_ROOT)}")

        for fname in helpers.CANONICAL_IMSCC_BY_LEVEL.values():
            fp = helpers.DIST_CANVAS_DIR / fname
            if not fp.is_file():
                missing_components.append(f"  - {fp.relative_to(helpers.REPO_ROOT)}")

        for ext in (".pdf", ".docx"):
            b2_doc_req = helpers.DIST_DOCS_DIR / "b2" / f"B2_02_Studentenbundel{ext}"
            if not b2_doc_req.is_file():
                missing_components.append(f"  - {b2_doc_req.relative_to(helpers.REPO_ROOT)}")

        if missing_components:
            self.fail(
                "Cannot complete full-package Scenario 8 compliance audit because deliverables are missing:\n"
                + "\n".join(missing_components)
                + "\nComplete Milestones 2–6 (content, build_all.py, build_webapp_data.py, app build) first."
            )

        # 2. Dual-license integrity (LICENSE-CONTENT.md, LICENSE-CODE.md, README.md).
        content_lic = (helpers.REPO_ROOT / "LICENSE-CONTENT.md").read_text(encoding="utf-8")
        code_lic = (helpers.REPO_ROOT / "LICENSE-CODE.md").read_text(encoding="utf-8")
        readme_text = (helpers.REPO_ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("CC BY-SA 4.0", content_lic)
        self.assertIn("creativecommons.org/licenses/by-sa/4.0", content_lic)
        self.assertIn("MIT License", code_lic)
        self.assertIn('THE SOFTWARE IS PROVIDED "AS IS"', code_lic)
        self.assertIn("CC BY-SA 4.0", readme_text)
        self.assertIn("MIT", readme_text)

        # 3. Full 98-rule Copyright, Contamination & Placeholder Blocklist sweep across ALL deliverables + app/dist/**.
        self.assertEqual(len(helpers.COPYRIGHT_RULES), 98, "Expected all 98 copyright/contamination rules active.")
        copyright_hits: list[str] = []
        scanned_sources = 0

        for label, text in helpers.iter_scannable_repo_text_sources(include_dist=True, include_app=True):
            scanned_sources += 1
            copyright_hits.extend(helpers.scan_text_for_copyright(text, label))

        app_dist_text_chunks: list[tuple[str, str]] = []
        for path in sorted(helpers.APP_DIST_DIR.rglob("*")):
            if path.is_file() and path.suffix.lower() in {".html", ".js", ".mjs", ".css", ".json"}:
                rel = str(path.relative_to(helpers.REPO_ROOT))
                txt = path.read_text(encoding="utf-8", errors="replace")
                app_dist_text_chunks.append((rel, txt))
                scanned_sources += 1
                copyright_hits.extend(helpers.scan_text_for_copyright(txt, rel))

        self.assertGreaterEqual(scanned_sources, 80, f"Expected broad full-package scan (>=80 sources), scanned {scanned_sources}.")
        self.assertEqual(
            copyright_hits,
            [],
            f"Copyright/Contamination/Placeholder violations found ({len(copyright_hits)}):\n"
            + "\n".join(copyright_hits[:25]),
        )

        # 4. Per-level structural compliance: Tier B2 unit titles, Book Title-Lock, legacy A2 footer, and explicit ai_policy.
        level_data_map = {lvl: _fail_missing_level(self, lvl) for lvl in helpers.LEVEL_IDS}
        b2_title_hits: list[str] = []
        title_lock_hits: list[str] = []
        ai_policy_violations: list[str] = []

        for lvl, data in level_data_map.items():
            b2_title_hits.extend(helpers.scan_level_unit_titles(data))
            title_lock_hits.extend(helpers.scan_book_assignments_title_lock(data))

            if lvl in {"b1", "b2", "c1"}:
                raw_json = json.dumps(data, ensure_ascii=False)
                self.assertIsNone(
                    helpers.LEGACY_A2_FOOTER_RE.search(raw_json),
                    f"Legacy 'Beoordeling A2 Portfolio' string found in content/{lvl}/.",
                )

            # Check explicit non-empty ai_policy on every summative writing/basis/speaking module,
            # book assignment, vocabulary test, collocation test, grammar test, ERK subtest, and final exam writing.
            for mod in data.get("modules") or []:
                pol = str(mod.get("ai_policy") or "").strip()
                if len(pol) < 10:
                    ai_policy_violations.append(f"{lvl}.modules[{mod.get('id')}].ai_policy missing/too short")
            for book in data.get("book_assignments") or []:
                pol = str(book.get("ai_policy") or "").strip()
                if len(pol) < 10:
                    ai_policy_violations.append(f"{lvl}.book_assignments[{book.get('id')}].ai_policy missing/too short")
            for vt in data.get("vocabulary_tests") or []:
                pol = str(vt.get("ai_policy") or "").strip()
                if len(pol) < 10:
                    ai_policy_violations.append(f"{lvl}.vocabulary_tests[{vt.get('id')}].ai_policy missing/too short")
            for cm in data.get("collocation_modules") or []:
                ctest = cm.get("test") or {}
                pol = str(ctest.get("ai_policy") or "").strip()
                if len(pol) < 10:
                    ai_policy_violations.append(f"{lvl}.collocation_modules[{cm.get('id')}].test.ai_policy missing/too short")
            for gt in data.get("grammar_tests") or []:
                pol = str(gt.get("ai_policy") or "").strip()
                if len(pol) < 10:
                    ai_policy_violations.append(f"{lvl}.grammar_tests[{gt.get('id')}].ai_policy missing/too short")
            for es in data.get("erk_subtests") or []:
                pol = str(es.get("ai_policy") or "").strip()
                if len(pol) < 10:
                    ai_policy_violations.append(f"{lvl}.erk_subtests[{es.get('id')}].ai_policy missing/too short")
            ft_w = ((data.get("final_test") or {}).get("writing") or {})
            if len(str(ft_w.get("ai_policy") or "").strip()) < 10:
                ai_policy_violations.append(f"{lvl}.final_test.writing.ai_policy missing/too short")

        # Also verify placement writing ai_policy & C1 Book 1 mandatory oral defence flag.
        niv_cfg = helpers.load_niveaumeting_config()
        for track in niv_cfg.get("tracks") or []:
            if len(str((track.get("writing") or {}).get("ai_policy") or "").strip()) < 10:
                ai_policy_violations.append(f"niveaumeting.{track.get('id')}.writing.ai_policy missing/too short")

        c1_book1 = next(
            (b for b in (level_data_map["c1"].get("book_assignments") or []) if b.get("id") == "c1_book1"),
            None,
        )
        self.assertIsNotNone(c1_book1, "Missing c1_book1 in content/c1/books.json")
        assert c1_book1 is not None
        self.assertIs(
            c1_book1.get("requires_oral_defence"),
            True,
            "AI-proof compliance: c1_book1 MUST enforce requires_oral_defence === true.",
        )

        self.assertEqual(b2_title_hits, [], "Banned Tier B2 unit titles detected:\n" + "\n".join(b2_title_hits))
        self.assertEqual(title_lock_hits, [], "Book assignment title-lock violations:\n" + "\n".join(title_lock_hits))
        self.assertEqual(ai_policy_violations, [], "Missing/empty ai_policy fields:\n" + "\n".join(ai_policy_violations))

        # 5. Client-bundle security audit (app/src/data/generated/** + compiled app/dist/** + app/dist/audio/**).
        gen_meta = helpers.load_json(helpers.APP_GENERATED_DATA_DIR / "curriculum_meta.json")
        self.assertEqual(
            set(gen_meta.get("levels_available") or []),
            set(helpers.LEVEL_IDS),
            f"Expected all 4 levels in app/src/data/generated/curriculum_meta.json levels_available, "
            f"got: {gen_meta.get('levels_available')!r}",
        )
        placement_meta_text = _normalize_ws(
            (helpers.APP_GENERATED_DATA_DIR / "placement_meta.json").read_text(encoding="utf-8")
        )
        niv_secrets = _extract_confidential_niveaumeting_snippets(niv_cfg)
        all_niv_secrets = [s for vals in niv_secrets.values() for s in vals]
        leaked_pm = [s for s in all_niv_secrets if s in placement_meta_text]
        self.assertEqual(
            leaked_pm,
            [],
            f"Confidential placement keys/transcripts leaked into placement_meta.json: {leaked_pm[:3]}",
        )

        compiled_bundle_norm = _normalize_ws("\n".join(txt for _, txt in app_dist_text_chunks))
        leaked_niv_dist = [s for s in all_niv_secrets if s in compiled_bundle_norm]
        self.assertEqual(
            leaked_niv_dist,
            [],
            f"Confidential placement keys/transcripts leaked into compiled app/dist/: {leaked_niv_dist[:3]}",
        )

        forbidden_audio_filenames: set[str] = {
            "niveaumeting_b1_track1.mp3",
            "niveaumeting_b1_track2.mp3",
            "niveaumeting_b2_track1.mp3",
            "niveaumeting_b2_track2.mp3",
        }

        for lvl, data in level_data_map.items():
            ss_path = helpers.APP_GENERATED_DATA_DIR / f"self_study_{lvl}.json"
            ss_data = helpers.load_json(ss_path)
            for forbidden_key in ("vocabulary_tests", "grammar_tests", "erk_subtests", "final_test"):
                self.assertNotIn(
                    forbidden_key,
                    ss_data,
                    f"Confidential key {forbidden_key!r} leaked into {ss_path.name}!",
                )
            for cm in ss_data.get("collocation_modules") or []:
                self.assertNotIn("test", cm, f"Confidential collocation test leaked into {ss_path.name}!")
            for track in ss_data.get("listening_tracks") or []:
                self.assertIs(
                    track.get("student_self_study"),
                    True,
                    f"Non-self-study audio track {track.get('id')!r} leaked into {ss_path.name}!",
                )
                self.assertNotIn(
                    track.get("purpose"),
                    {"subtest_erk", "final_exam"},
                    f"Confidential {track.get('purpose')!r} track leaked into {ss_path.name}!",
                )

            for track in data.get("listening_tracks") or []:
                if not track.get("student_self_study") or track.get("purpose") in {"subtest_erk", "final_exam"}:
                    fname = str(track.get("audio_filename") or "").strip()
                    if fname:
                        forbidden_audio_filenames.add(fname)

            sec = _extract_confidential_level_snippets(data)
            leaked_bundle = [
                s
                for s in (sec["final_explanations"] + sec["final_speaking_secrets"] + sec["summative_prompts"])
                if len(s) >= 40 and s in compiled_bundle_norm
            ]
            self.assertEqual(
                leaked_bundle,
                [],
                f"Confidential {lvl.upper()} exam keys/prompts leaked into compiled app/dist/: {leaked_bundle[:3]}",
            )

        # Verify zero confidential MP3 filenames appear in app/dist/audio/ or compiled JS bundle.
        dist_audio_dir = helpers.APP_DIST_DIR / "audio"
        if dist_audio_dir.is_dir():
            exposed_mp3s = {p.name for p in dist_audio_dir.rglob("*.mp3") if p.is_file()}
            leaked_mp3s = sorted(exposed_mp3s & forbidden_audio_filenames)
            self.assertEqual(
                leaked_mp3s,
                [],
                f"Confidential exam/subtest MP3 files copied into public app/dist/audio/: {leaked_mp3s}",
            )
        leaked_audio_refs = [f for f in sorted(forbidden_audio_filenames) if f in compiled_bundle_norm]
        self.assertEqual(
            leaked_audio_refs,
            [],
            f"Confidential exam/subtest audio filenames referenced in compiled app/dist/: {leaked_audio_refs}",
        )

        # 6. Orwell EU public-domain jurisdiction accuracy (3 layers: studiehandleiding, books.json, B2 docs).
        eu_jurisdiction_re = re.compile(r"\bEU\b|European\s+Union|Europese\s+Unie", re.IGNORECASE)
        gutenberg_re = re.compile(r"(?:https?://)?(?:www\.)?gutenberg\.org", re.IGNORECASE)

        studie_md = (helpers.CONTENT_DIR / "algemeen" / "studiehandleiding.md").read_text(encoding="utf-8")
        for title in ("Animal Farm", "1984"):
            self.assertRegex(
                studie_md,
                re.compile(rf"{re.escape(title)}[^\n]{{0,60}}\[Publiek\s+domein\s+EU\]", re.IGNORECASE),
                f"studiehandleiding.md must label {title!r} with [Publiek domein EU].",
            )

        b2_orwell_titles: list[str] = []
        for lvl, data in level_data_map.items():
            for entry in data.get("reading_list") or []:
                author = str(entry.get("author", "")).lower()
                title = str(entry.get("title", "")).strip()
                if "orwell" in author or title.lower() in {"animal farm", "1984", "nineteen eighty-four"}:
                    if lvl == "b2" and title:
                        b2_orwell_titles.append(title)
                    self.assertIs(
                        entry.get("public_domain_eu"),
                        True,
                        f"{lvl} Orwell entry {entry.get('title')!r} must set public_domain_eu=true.",
                    )
                    self.assertIs(
                        entry.get("public_domain_global"),
                        False,
                        f"{lvl} Orwell entry {entry.get('title')!r} must set public_domain_global=false (still copyrighted in US).",
                    )
                    note = str(entry.get("availability_note") or "")
                    self.assertRegex(
                        note,
                        eu_jurisdiction_re,
                        f"{lvl} Orwell entry {entry.get('title')!r} availability_note must mention EU jurisdiction: {note!r}",
                    )
                    self.assertNotRegex(
                        note,
                        gutenberg_re,
                        f"{lvl} Orwell entry {entry.get('title')!r} must NOT link to US Project Gutenberg: {note!r}",
                    )
        self.assertTrue(
            b2_orwell_titles,
            "Expected Orwell (Animal Farm / 1984) on B2 reading_list with EU PD metadata.",
        )

        for ext in (".pdf", ".docx"):
            b2_doc_path = helpers.DIST_DOCS_DIR / "b2" / f"B2_02_Studentenbundel{ext}"
            self.assertTrue(
                b2_doc_path.is_file(),
                f"Missing required B2_02_Studentenbundel{ext} for Layer 3 Orwell EU PD audit.",
            )
            doc_text = _normalize_ws(
                helpers.inspect_pdf(b2_doc_path)["text"]
                if ext == ".pdf"
                else helpers.inspect_docx(b2_doc_path)["text"]
            )
            for title in b2_orwell_titles:
                all_matches = list(re.finditer(rf"\b{re.escape(title)}\b", doc_text, re.IGNORECASE))
                if title.strip().lower() == "1984":
                    orwell_matches = [
                        m
                        for m in all_matches
                        if "orwell" in doc_text[max(0, m.start() - 120) : min(len(doc_text), m.end() + 120)].lower()
                    ]
                else:
                    orwell_matches = all_matches
                self.assertGreaterEqual(
                    len(orwell_matches),
                    1,
                    f"B2_02_Studentenbundel{ext}: Orwell title {title!r} (in Orwell reading-list context) not found.",
                )
                for match in orwell_matches:
                    lo = max(0, match.start() - 120)
                    hi = min(len(doc_text), match.end() + 120)
                    window = doc_text[lo:hi]
                    self.assertRegex(
                        window,
                        eu_jurisdiction_re,
                        f"B2_02_Studentenbundel{ext}: Orwell mention {match.group(0)!r} missing EU PD note in nearby text: {window!r}",
                    )


if __name__ == "__main__":
    unittest.main()

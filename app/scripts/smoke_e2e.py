#!/usr/bin/env python3
"""
MIT License — Engels op Niveau (Niveaugroepen Tool)
Headless Chromium Playwright end-to-end smoke & security verifier against built `app/dist/`.

Usage (from `app/`):
    PLAYWRIGHT_BROWSERS_PATH=/opt/ms-playwright python3 scripts/smoke_e2e.py
"""

from __future__ import annotations

import base64
import http.client
import json
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

APP_DIR = Path(__file__).resolve().parent.parent
DIST_DIR = APP_DIR / "dist"
GENERATED_DIR = APP_DIR / "src" / "data" / "generated"
MANIFEST_PATH = GENERATED_DIR / "self_study_manifest.json"
VITE_BIN = APP_DIR / "node_modules" / ".bin" / "vite"

EXPECTED_LEVEL_AUDIO_COUNTS: dict[str, int] = {
    "a2": 8,
    "b1": 10,
    "b2": 10,
    "c1": 14,
}
EXPECTED_TOTAL_WHITELISTED_MP3S = sum(EXPECTED_LEVEL_AUDIO_COUNTS.values())


def find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def wait_for_server(host: str, port: int, timeout_s: float = 20.0) -> None:
    deadline = time.monotonic() + timeout_s
    last_err: Exception | None = None
    while time.monotonic() < deadline:
        try:
            conn = http.client.HTTPConnection(host, port, timeout=1.5)
            conn.request("GET", "/")
            resp = conn.getresponse()
            resp.read()
            conn.close()
            if resp.status == 200:
                return
        except Exception as exc:  # pragma: no cover - startup poll
            last_err = exc
        time.sleep(0.15)
    raise RuntimeError(f"vite preview failed to start on {host}:{port}: {last_err}")


def terminate_process_group(proc: subprocess.Popen[str]) -> None:
    if proc.poll() is not None:
        return
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        proc.wait(timeout=5.0)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.wait(timeout=5.0)


def raw_http_request(
    host: str,
    port: int,
    method: str,
    path: str,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, str], bytes]:
    conn = http.client.HTTPConnection(host, port, timeout=5.0)
    try:
        conn.request(method, path, headers=headers or {})
        resp = conn.getresponse()
        body = resp.read()
        resp_headers = {k.lower(): v for k, v in resp.getheaders()}
        return resp.status, resp_headers, body
    finally:
        conn.close()


def verify_bundle_confidentiality_and_audio_whitelist() -> None:
    assert DIST_DIR.is_dir(), f"Missing built dist directory: {DIST_DIR}"
    assets_dir = DIST_DIR / "assets"
    js_files = sorted(assets_dir.glob("*.js"))
    assert js_files, f"No JS bundles found in {assets_dir}"

    forbidden_tokens = [
        "VERTROUWELIJK",
        "a2_final_l1.mp3",
        "a2_final_l2.mp3",
        "a2_spelling_dictation.mp3",
        "b1_final_l1.mp3",
        "b1_final_l2.mp3",
        "b1_spelling_dictation.mp3",
        "b2_final_l1.mp3",
        "b2_final_l2.mp3",
        "b2_subtest1_listening.mp3",
        "b2_subtest2_listening.mp3",
        "c1_final_l1.mp3",
        "c1_final_l2.mp3",
        "c1_subtest_1.mp3",
        "c1_subtest_2.mp3",
        "c1_subtest_3.mp3",
        "niveaumeting_b1_track1.mp3",
        "niveaumeting_b1_track2.mp3",
        "niveaumeting_b2_track1.mp3",
        "niveaumeting_b2_track2.mp3",
        "niveaumeting_regulier_b1_l1.mp3",
    ]
    all_js_text_parts: list[str] = []
    for js_file in js_files:
        text = js_file.read_text(encoding="utf-8", errors="replace")
        all_js_text_parts.append(text)
        for token in forbidden_tokens:
            assert token not in text, (
                f"Confidential token '{token}' leaked into built bundle {js_file.name}"
            )

    combined_js = "\n".join(all_js_text_parts)
    for lvl in EXPECTED_LEVEL_AUDIO_COUNTS:
        expected_practice_marker = f"{lvl}_erk_01.mp3"
        assert expected_practice_marker in combined_js, (
            f"Expected live practice marker '{expected_practice_marker}' missing from built JS bundle"
        )

    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    expected_levels = list(EXPECTED_LEVEL_AUDIO_COUNTS.keys())
    assert manifest.get("levels_available") == expected_levels, (
        f"Expected levels_available={expected_levels}, got {manifest.get('levels_available')}"
    )
    allowed_audio = manifest.get("allowed_audio", {})
    assert sorted(allowed_audio.keys()) == sorted(expected_levels), (
        f"Unexpected allowed_audio level keys: {sorted(allowed_audio.keys())}"
    )

    dist_audio_root = DIST_DIR / "audio"
    assert dist_audio_root.is_dir(), f"Missing built audio directory: {dist_audio_root}"
    niveaumeting_dir = dist_audio_root / "niveaumeting"
    assert not niveaumeting_dir.exists(), (
        "Confidential niveaumeting audio leaked into app/dist/audio"
    )

    top_entries = sorted(dist_audio_root.iterdir(), key=lambda p: p.name)
    assert all(p.is_dir() for p in top_entries), (
        f"Unexpected non-directory entries in {dist_audio_root}: {[p.name for p in top_entries]}"
    )
    assert [p.name for p in top_entries] == sorted(expected_levels), (
        f"Unexpected subdirectories in {dist_audio_root}: {[p.name for p in top_entries]}"
    )

    confidential_filename_markers = ("final", "dictation", "subtest", "exam", "niveaumeting")
    per_level_counts: dict[str, int] = {}
    total_actual = 0

    for lvl, expected_count in EXPECTED_LEVEL_AUDIO_COUNTS.items():
        expected_files = sorted(allowed_audio[lvl])
        assert len(expected_files) == expected_count, (
            f"Expected {expected_count} whitelisted {lvl.upper()} MP3s in manifest, "
            f"found {len(expected_files)}"
        )
        level_dir = dist_audio_root / lvl
        assert level_dir.is_dir(), f"Missing built audio directory: {level_dir}"
        entries = list(level_dir.iterdir())
        assert all(p.is_file() for p in entries), (
            f"Unexpected non-file entries in {level_dir}: {[p.name for p in entries]}"
        )
        actual_files = sorted(p.name for p in entries)
        assert actual_files == expected_files, (
            f"Built audio whitelist mismatch for {lvl.upper()}.\n"
            f"Expected: {expected_files}\nActual:   {actual_files}"
        )
        for fname in actual_files:
            lower_name = fname.lower()
            for marker in confidential_filename_markers:
                assert marker not in lower_name, (
                    f"Confidential audio filename '{fname}' found in {level_dir}"
                )
        per_level_counts[lvl] = len(actual_files)
        total_actual += len(actual_files)

    assert total_actual == EXPECTED_TOTAL_WHITELISTED_MP3S, (
        f"Expected {EXPECTED_TOTAL_WHITELISTED_MP3S} total whitelisted MP3s, got {total_actual}"
    )
    counts_summary = ", ".join(f"{lvl}={per_level_counts[lvl]}" for lvl in expected_levels)
    print(
        f"[PASS] Bundle confidentiality & 4-level audio whitelist "
        f"({total_actual} MP3s verified: {counts_summary}; 0 confidential leaks)"
    )


def verify_http_security_probes(host: str, port: int) -> None:
    # Allowed practice audio across all 4 levels -> 200 audio/mpeg + 206 Partial Content
    allowed_probe_paths = [f"/audio/{lvl}/{lvl}_erk_01.mp3" for lvl in EXPECTED_LEVEL_AUDIO_COUNTS]
    for path in allowed_probe_paths:
        status, headers, body = raw_http_request(host, port, "GET", path)
        assert status == 200, f"Expected 200 for allowed MP3 {path}, got {status}"
        assert "audio/mpeg" in headers.get("content-type", ""), (
            f"Unexpected Content-Type for {path}: {headers}"
        )
        assert len(body) > 10_000, f"Expected full MP3 payload for {path}, got {len(body)} bytes"

        status, headers, body = raw_http_request(
            host, port, "GET", path, headers={"Range": "bytes=0-1023"}
        )
        assert status == 206, f"Expected 206 for Range probe on {path}, got {status}"
        assert len(body) == 1024, f"Expected 1024 ranged bytes for {path}, got {len(body)}"
        assert headers.get("content-range", "").startswith("bytes 0-1023/"), (
            f"Unexpected Content-Range for {path}: {headers.get('content-range')}"
        )

    # Confidential (A2, B1, B2, C1, niveaumeting) & traversal probes -> strictly HTTP 404 (NEVER SPA 200 HTML)
    blocked_paths = [
        "/audio/a2/a2_spelling_dictation.mp3",
        "/audio/a2/a2_final_l1.mp3",
        "/audio/b1/b1_final_l1.mp3",
        "/audio/b1/b1_final_l2.mp3",
        "/audio/b1/b1_spelling_dictation.mp3",
        "/audio/b2/b2_subtest1_listening.mp3",
        "/audio/b2/b2_subtest_1.mp3",
        "/audio/b2/b2_final_l1.mp3",
        "/audio/c1/c1_subtest_1.mp3",
        "/audio/c1/c1_final_l1.mp3",
        "/audio/niveaumeting/niveaumeting_b1_track1.mp3",
        "/audio/niveaumeting/niveaumeting_b2_track1.mp3",
        "/audio/niveaumeting/niveaumeting_regulier_b1_l1.mp3",
        "/audio/b1/..%2fb1_final_l1.mp3",
        "/audio/c1/..%2fc1_final_l1.mp3",
    ]
    for path in blocked_paths:
        status, headers, _ = raw_http_request(host, port, "GET", path)
        assert status == 404, (
            f"Security probe failed for {path}: expected HTTP 404, got {status} ({headers})"
        )

    print(
        f"[PASS] Practice-audio HTTP security & 206 Range probes "
        f"({len(allowed_probe_paths)} levels 200/206 OK, {len(blocked_paths)} blocked -> 404)"
    )


def answer_first_visible_question(page: Page) -> None:
    radios = page.locator("input[type='radio']:not([disabled])")
    if radios.count() > 0:
        radios.first.check()
        return
    text_inputs = page.locator("input[type='text']:not([disabled]), textarea:not([disabled])")
    assert text_inputs.count() > 0, "Expected at least one interactive question input"
    text_inputs.first.fill("sample answer")


def verify_browser_e2e(base_url: str) -> None:
    self_study_by_level = {
        lvl: json.loads((GENERATED_DIR / f"self_study_{lvl}.json").read_text(encoding="utf-8"))
        for lvl in EXPECTED_LEVEL_AUDIO_COUNTS
    }
    first_track = self_study_by_level["b1"]["listening_tracks"][0]
    first_dialogue_snippet = first_track["dialogue"][0]["text"][:40]

    console_errors: list[str] = []
    page_errors: list[str] = []
    verified_testids: set[str] = set()

    def mark_testid(page: Page, testid: str, require_visible: bool = True) -> None:
        loc = page.get_by_test_id(testid)
        assert loc.count() >= 1, f"Missing required data-testid='{testid}'"
        if require_visible:
            loc.first.wait_for(state="visible", timeout=5000)
        verified_testids.add(testid)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            context = browser.new_context(accept_downloads=True)
            page = context.new_page()

            page.on(
                "console",
                lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
            )
            page.on("pageerror", lambda err: page_errors.append(str(err)))

            page.goto(base_url, wait_until="networkidle")

            # --- Shell Navigation & Role Switcher (4 contract hooks) ---
            for tid in ("nav-placement", "nav-portfolio", "nav-selfstudy", "role-switcher"):
                mark_testid(page, tid)

            # Verify role switcher options work cleanly
            page.get_by_test_id("role-switcher").select_option("slb")
            assert page.get_by_test_id("placement-add-btn").is_disabled()
            assert page.get_by_test_id("placement-csv-export").is_enabled()
            page.get_by_test_id("role-switcher").select_option("student")
            assert page.get_by_test_id("placement-csv-export").is_disabled()
            page.get_by_test_id("role-switcher").select_option("docent")
            assert page.get_by_test_id("placement-add-btn").is_enabled()

            # --- View 1: Placement (8 contract hooks) ---
            mark_testid(page, "placement-track-select")
            mark_testid(page, "placement-add-btn")
            mark_testid(page, "placement-csv-import", require_visible=False)  # sr-only file input inside label
            mark_testid(page, "placement-csv-export")
            mark_testid(page, "placement-print-btn")
            mark_testid(page, "placement-row-plc_demo_sanne")
            mark_testid(page, "placement-override-plc_demo_sanne")
            mark_testid(page, "placement-enroll-plc_demo_sanne")

            # Verify 69,75% borderline calculation on Sanne de Vries
            sanne_row = page.get_by_test_id("placement-row-plc_demo_sanne")
            sanne_text = sanne_row.inner_text()
            assert "69,75%" in sanne_text, f"Expected 69,75% in Sanne row, got: {sanne_text}"
            assert "Grensgeval" in sanne_text, f"Expected Grensgeval badge in Sanne row"

            # Verify manual override
            page.get_by_test_id("placement-override-plc_demo_sanne").select_option("B2")
            assert "Handmatig" in sanne_row.inner_text()

            # Verify Placement CSV export starts with UTF-8 BOM and uses ';' delimiter
            with page.expect_download() as download_info:
                page.get_by_test_id("placement-csv-export").click()
            download = download_info.value
            csv_path = download.path()
            assert csv_path is not None, "Expected downloaded Placement CSV path"
            csv_bytes = Path(csv_path).read_bytes()
            assert csv_bytes.startswith(b"\xef\xbb\xbf"), "Placement CSV missing UTF-8 BOM"
            assert b";" in csv_bytes, "Placement CSV missing ';' delimiter"
            assert b"Sanne de Vries" in csv_bytes

            # 1-click Enroll -> switches to View 2 Portfolio with Sanne selected
            page.get_by_test_id("placement-enroll-plc_demo_sanne").click()
            assert page.get_by_test_id("nav-portfolio").get_attribute("aria-current") == "page"
            assert page.get_by_test_id("portfolio-student-select").input_value() == "port_plc_demo_sanne"
            print("[PASS] View 1 Placement (69,75% borderline, override, BOM CSV export, 1-click enroll)")

            # --- View 2: Digital Portfolio & Rubrics (9 contract hooks + C1 oral defence) ---
            page.get_by_test_id("portfolio-student-select").select_option("port_b1_milan")

            mark_testid(page, "portfolio-student-select")
            mark_testid(page, "portfolio-weeks-input")
            mark_testid(page, "portfolio-item-b1_informal_writing")
            mark_testid(page, "rubric-modal-open-b1_informal_writing")
            mark_testid(page, "final-exam-skill-reading")
            mark_testid(page, "final-exam-skill-listening")
            mark_testid(page, "final-exam-skill-speaking")
            mark_testid(page, "final-exam-skill-writing")
            mark_testid(page, "progression-status-badge")
            mark_testid(page, "certificate-print-btn")
            mark_testid(page, "portfolio-csv-export")

            # Open rubric modal on b1_informal_writing, select all 5 criteria bands, and save
            page.get_by_test_id("rubric-modal-open-b1_informal_writing").click()
            mark_testid(page, "rubric-save-btn")
            assert page.get_by_test_id("rubric-save-btn").is_disabled()
            for c_idx in range(5):
                page.get_by_test_id(f"rubric-band-{c_idx}-0").click()
            assert page.get_by_test_id("rubric-save-btn").is_enabled()
            page.get_by_test_id("rubric-save-btn").click()
            page.get_by_role("dialog").wait_for(state="hidden", timeout=5000)

            # Complete open b1_book2 via its 100p rubric so Milan has 7/7 B1 items passed
            page.get_by_test_id("rubric-modal-open-b1_book2").click()
            for c_idx in range(5):
                page.get_by_test_id(f"rubric-band-{c_idx}-0").click()
            page.get_by_test_id("rubric-save-btn").click()
            page.get_by_role("dialog").wait_for(state="hidden", timeout=5000)
            assert page.get_by_test_id("portfolio-item-b1_book2").get_attribute("data-passed") == "true"

            # Weeks gate: 9 blocked vs 10 eligible
            badge = page.get_by_test_id("progression-status-badge")
            page.get_by_test_id("portfolio-weeks-input").fill("9")
            assert badge.get_attribute("data-eligible") == "false"
            assert badge.get_attribute("data-can-promote") == "false"

            page.get_by_test_id("portfolio-weeks-input").fill("10")
            assert badge.get_attribute("data-eligible") == "true"

            # Final Exam 40% floor: 90/90/90/35 fails floor -> 85/80/75/40 passes via compensation
            page.get_by_test_id("final-exam-skill-reading").fill("90")
            page.get_by_test_id("final-exam-skill-listening").fill("90")
            page.get_by_test_id("final-exam-skill-speaking").fill("90")
            page.get_by_test_id("final-exam-skill-writing").fill("35")
            assert badge.get_attribute("data-can-promote") == "false"
            assert "40%" in page.locator("main").inner_text()

            page.get_by_test_id("final-exam-skill-reading").fill("85")
            page.get_by_test_id("final-exam-skill-listening").fill("80")
            page.get_by_test_id("final-exam-skill-speaking").fill("75")
            page.get_by_test_id("final-exam-skill-writing").fill("40")
            assert badge.get_attribute("data-can-promote") == "true"

            # Print media emulation renders clean A4 certificate
            page.emulate_media(media="print")
            cert_text = page.locator("main").inner_text()
            assert "Engels op Niveau" in cert_text
            assert "Milan van Dijk" in cert_text
            assert "CC BY-SA 4.0" in cert_text
            for b64_token in ("cm9jdmE=", "bWFjbWlsbGFu", "Y2FtYnJpZGdl", "ZmxvY2FidWxhcnk="):
                forbidden_brand = base64.b64decode(b64_token).decode("utf-8")
                assert forbidden_brand not in cert_text.lower(), (
                    f"Prohibited branding found in print certificate"
                )
            page.emulate_media(media="screen")

            # C1 Book 1 oral defence gate on Noah Hendriks
            page.get_by_test_id("portfolio-student-select").select_option("port_c1_noah")
            c1_book1 = page.get_by_test_id("portfolio-item-c1_book1")
            assert c1_book1.get_attribute("data-passed") == "false"
            defence_cb = page.get_by_test_id("c1-book1-oral-defence-checkbox")
            assert not defence_cb.is_checked()
            defence_cb.check()
            assert c1_book1.get_attribute("data-passed") == "true"
            print("[PASS] View 2 Portfolio (weeks gate, 100p rubric, 40% floor, C1 defence, A4 print)")

            # --- View 3: Self-Study (4 live levels A2-C1 + persistence + audio + strict transcript gate) ---
            page.get_by_test_id("nav-selfstudy").click()
            for lvl in ("a2", "b1", "b2", "c1"):
                mark_testid(page, f"selfstudy-level-{lvl}")
            mark_testid(page, "selfstudy-tab-flashcards")
            mark_testid(page, "selfstudy-tab-quizzes")
            mark_testid(page, "selfstudy-tab-listening")
            mark_testid(page, "flashcard-flip-btn")

            # All 4 levels are live: A2 is active by default and zero levels show pending fallback
            assert page.get_by_test_id("selfstudy-level-a2").get_attribute("aria-pressed") == "true"
            assert "Binnenkort beschikbaar" not in page.locator("main").inner_text()

            # Switch cleanly across all 4 live levels (a2 -> b1 -> b2 -> c1) verifying vocab, grammar, & MP3 audio
            level_audio_durations: dict[str, float] = {}
            for lvl in ("a2", "b1", "b2", "c1"):
                level_data = self_study_by_level[lvl]
                level_btn = page.get_by_test_id(f"selfstudy-level-{lvl}")
                level_btn.click()
                assert level_btn.get_attribute("aria-pressed") == "true"

                # Vocab / Flashcards tab
                page.get_by_test_id("selfstudy-tab-flashcards").click()
                main_text = page.locator("main").inner_text()
                assert "Binnenkort beschikbaar" not in main_text, (
                    f"Unexpected pending fallback shown for live level {lvl.upper()}"
                )
                assert level_data["title"] in main_text, (
                    f"Missing level title '{level_data['title']}' for {lvl.upper()}"
                )
                first_word = level_data["vocabulary_units"][0]["words"][0]["word"]
                assert first_word in main_text, (
                    f"Missing first vocab flashcard '{first_word}' for {lvl.upper()}"
                )

                # Grammar / Quizzes tab
                page.get_by_test_id("selfstudy-tab-quizzes").click()
                first_grammar_topic = level_data["grammar_units"][0]["topic"]
                assert first_grammar_topic in page.locator("main").inner_text(), (
                    f"Missing first grammar topic '{first_grammar_topic}' for {lvl.upper()}"
                )

                # Listening tab: real MP3 src, Chromium audio metadata & pre-submit transcript gate
                page.get_by_test_id("selfstudy-tab-listening").click()
                expected_audio_url = level_data["listening_tracks"][0]["audio_url"]
                page.wait_for_function(
                    """(expectedSrc) => {
                        const el = document.querySelector('[data-testid="listening-audio-player"]');
                        return Boolean(
                            el &&
                            el.getAttribute('src') === expectedSrc &&
                            el.readyState >= 1 &&
                            Number.isFinite(el.duration) &&
                            el.duration > 10
                        );
                    }""",
                    arg=expected_audio_url,
                    timeout=12_000,
                )
                lvl_metrics = page.evaluate(
                    """() => {
                        const el = document.querySelector('[data-testid="listening-audio-player"]');
                        return { src: el.getAttribute('src'), readyState: el.readyState, duration: el.duration };
                    }"""
                )
                assert lvl_metrics["src"] == expected_audio_url
                assert lvl_metrics["readyState"] >= 1 and lvl_metrics["duration"] > 10
                level_audio_durations[lvl] = float(lvl_metrics["duration"])

                lvl_toggle = page.get_by_test_id("listening-transcript-toggle")
                assert lvl_toggle.is_disabled(), (
                    f"Transcript toggle MUST be disabled pre-submit on {lvl.upper()}"
                )
                lvl_snippet = level_data["listening_tracks"][0]["dialogue"][0]["text"][:40]
                assert lvl_snippet not in page.content(), (
                    f"Transcript dialogue text leaked into DOM pre-submit on {lvl.upper()}"
                )

            # Explicitly select B1, flip flashcard, mark mastered & verify reload persistence
            page.get_by_test_id("selfstudy-level-b1").click()
            assert page.get_by_test_id("selfstudy-level-b1").get_attribute("aria-pressed") == "true"
            page.get_by_test_id("selfstudy-tab-flashcards").click()
            page.get_by_test_id("flashcard-flip-btn").click()
            assert page.get_by_test_id("flashcard-flip-btn").get_attribute("aria-pressed") == "true"
            page.get_by_role("button", name="Beheerst", exact=True).click()

            page.reload(wait_until="networkidle")
            persisted_raw = page.evaluate("() => window.localStorage.getItem('engels_op_niveau_state_v1')")
            assert persisted_raw is not None, "Expected localStorage['engels_op_niveau_state_v1'] after reload"
            persisted = json.loads(persisted_raw)
            mastery_keys = list(persisted["selfStudyProgress"]["flashcardMastery"].keys())
            assert len(mastery_keys) >= 1 and any(k.startswith("b1:") for k in mastery_keys), (
                f"B1 flashcard mastery did not persist across page reload: {mastery_keys}"
            )

            # Re-open Self-Study after reload -> default resets cleanly to A2, then explicitly select B1
            page.get_by_test_id("nav-selfstudy").click()
            assert page.get_by_test_id("selfstudy-level-a2").get_attribute("aria-pressed") == "true"
            page.get_by_test_id("selfstudy-level-b1").click()
            assert page.get_by_test_id("selfstudy-level-b1").get_attribute("aria-pressed") == "true"

            # Quizzes tab submit + rationale on B1
            page.get_by_test_id("selfstudy-tab-quizzes").click()
            mark_testid(page, "quiz-submit-btn")
            answer_first_visible_question(page)
            page.get_by_test_id("quiz-submit-btn").click()
            quiz_text = page.locator("main").inner_text()
            assert "quizresultaat" in quiz_text.lower(), "Expected Quizresultaat summary post-submit"
            assert "uitleg:" in quiz_text.lower(), "Expected post-submit rationale (Uitleg:) to appear"

            # Listening tab on B1: real MP3 audio metadata + strict pre-submit DOM absence + post-submit reveal
            page.get_by_test_id("selfstudy-tab-listening").click()
            mark_testid(page, "listening-audio-player")
            mark_testid(page, "listening-transcript-toggle")

            # Verify Chromium loads real B1 MP3 metadata (readyState >= 1, duration > 10s)
            page.wait_for_function(
                """() => {
                    const el = document.querySelector('[data-testid="listening-audio-player"]');
                    return Boolean(
                        el &&
                        el.getAttribute('src') === '/audio/b1/b1_erk_01.mp3' &&
                        el.readyState >= 1 &&
                        Number.isFinite(el.duration) &&
                        el.duration > 10
                    );
                }""",
                timeout=12_000,
            )
            audio_metrics = page.evaluate(
                """() => {
                    const el = document.querySelector('[data-testid="listening-audio-player"]');
                    return { src: el.getAttribute('src'), readyState: el.readyState, duration: el.duration };
                }"""
            )
            assert audio_metrics["src"] == "/audio/b1/b1_erk_01.mp3", (
                f"Expected B1 audio src, got: {audio_metrics}"
            )
            assert audio_metrics["readyState"] >= 1 and audio_metrics["duration"] > 10, (
                f"Unexpected audio metrics: {audio_metrics}"
            )

            # Strict pre-submit transcript gate: disabled button + ZERO dialogue text in DOM
            toggle_btn = page.get_by_test_id("listening-transcript-toggle")
            assert toggle_btn.is_disabled(), "Transcript toggle MUST be disabled pre-submit"
            pre_submit_html = page.content()
            assert first_dialogue_snippet not in pre_submit_html, (
                "Transcript dialogue text was present in DOM prior to quiz submission!"
            )

            # Answer listening question and submit -> unlock & reveal transcript only on explicit click
            answer_first_visible_question(page)
            page.get_by_test_id("quiz-submit-btn").click()
            assert toggle_btn.is_enabled(), "Transcript toggle did not unlock post-submit"
            assert first_dialogue_snippet not in page.content(), (
                "Transcript dialogue appeared before clicking the transcript toggle!"
            )
            toggle_btn.click()
            assert toggle_btn.get_attribute("aria-expanded") == "true"
            assert first_dialogue_snippet in page.locator("main").inner_text(), (
                "Transcript dialogue did not appear after toggling post-submit"
            )

            durations_str = ", ".join(f"{lvl}={dur:.1f}s" for lvl, dur in level_audio_durations.items())
            print(
                f"[PASS] View 3 Self-Study (A2 default, 4 live levels A2-C1 verified [{durations_str}], "
                f"B1 flashcard reload persistence, quiz grading, strict transcript gate)"
            )

            # Assert zero console errors & zero page errors across the ENTIRE browser session
            assert not console_errors, f"Console errors detected: {console_errors}"
            assert not page_errors, f"Uncaught page errors detected: {page_errors}"
            print(f"[PASS] Browser console/pageerror hygiene (0 errors; {len(verified_testids)} contract hooks verified)")
        finally:
            browser.close()


def main() -> int:
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", "/opt/ms-playwright")
    verify_bundle_confidentiality_and_audio_whitelist()

    assert VITE_BIN.exists(), f"Missing vite binary at {VITE_BIN}"
    host = "127.0.0.1"
    port = find_free_port()
    base_url = f"http://{host}:{port}"

    proc = subprocess.Popen(
        [str(VITE_BIN), "preview", "--host", host, "--port", str(port), "--strictPort"],
        cwd=str(APP_DIR),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        wait_for_server(host, port)
        verify_http_security_probes(host, port)
        verify_browser_e2e(base_url)
    finally:
        terminate_process_group(proc)

    print("SMOKE_E2E_ALL_CHECKS_PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())

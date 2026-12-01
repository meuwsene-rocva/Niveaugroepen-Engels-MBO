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
MANIFEST_PATH = APP_DIR / "src" / "data" / "generated" / "self_study_manifest.json"
SELF_STUDY_B1_PATH = APP_DIR / "src" / "data" / "generated" / "self_study_b1.json"
VITE_BIN = APP_DIR / "node_modules" / ".bin" / "vite"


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
        "b1_final_l1.mp3",
        "b1_final_l2.mp3",
        "b1_spelling_dictation.mp3",
        "niveaumeting_b1_track1.mp3",
    ]
    for js_file in js_files:
        text = js_file.read_text(encoding="utf-8", errors="replace")
        for token in forbidden_tokens:
            assert token not in text, (
                f"Confidential token '{token}' leaked into built bundle {js_file.name}"
            )

    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    expected_b1 = sorted(manifest["allowed_audio"]["b1"])
    assert len(expected_b1) == 10, f"Expected 10 whitelisted B1 MP3s, found {len(expected_b1)}"

    dist_b1_audio_dir = DIST_DIR / "audio" / "b1"
    assert dist_b1_audio_dir.is_dir(), f"Missing built audio directory: {dist_b1_audio_dir}"
    actual_b1 = sorted(p.name for p in dist_b1_audio_dir.iterdir() if p.is_file())
    assert actual_b1 == expected_b1, (
        f"Built audio whitelist mismatch.\nExpected: {expected_b1}\nActual:   {actual_b1}"
    )

    niveaumeting_dir = DIST_DIR / "audio" / "niveaumeting"
    assert not niveaumeting_dir.exists(), "Confidential niveaumeting audio leaked into app/dist/audio"
    print(f"[PASS] Bundle confidentiality & audio whitelist ({len(actual_b1)} B1 MP3s verified)")


def verify_http_security_probes(host: str, port: int) -> None:
    # Allowed practice audio -> 200 audio/mpeg
    status, headers, body = raw_http_request(host, port, "GET", "/audio/b1/b1_erk_01.mp3")
    assert status == 200, f"Expected 200 for allowed MP3, got {status}"
    assert "audio/mpeg" in headers.get("content-type", ""), f"Unexpected Content-Type: {headers}"
    assert len(body) > 10_000, f"Expected full MP3 payload, got {len(body)} bytes"

    # Byte-range request -> 206 Partial Content
    status, headers, body = raw_http_request(
        host, port, "GET", "/audio/b1/b1_erk_01.mp3", headers={"Range": "bytes=0-1023"}
    )
    assert status == 206, f"Expected 206 for Range probe, got {status}"
    assert len(body) == 1024, f"Expected 1024 ranged bytes, got {len(body)}"
    assert headers.get("content-range", "").startswith("bytes 0-1023/"), (
        f"Unexpected Content-Range: {headers.get('content-range')}"
    )

    # Confidential & traversal probes -> strictly HTTP 404 (NEVER SPA 200 HTML)
    blocked_paths = [
        "/audio/b1/b1_final_l1.mp3",
        "/audio/b1/b1_final_l2.mp3",
        "/audio/b1/b1_spelling_dictation.mp3",
        "/audio/niveaumeting/niveaumeting_b1_track1.mp3",
        "/audio/b1/..%2fb1_final_l1.mp3",
    ]
    for path in blocked_paths:
        status, headers, _ = raw_http_request(host, port, "GET", path)
        assert status == 404, (
            f"Security probe failed for {path}: expected HTTP 404, got {status} ({headers})"
        )

    print(f"[PASS] Practice-audio HTTP security & 206 Range probes ({len(blocked_paths)} blocked -> 404)")


def answer_first_visible_question(page: Page) -> None:
    radios = page.locator("input[type='radio']:not([disabled])")
    if radios.count() > 0:
        radios.first.check()
        return
    text_inputs = page.locator("input[type='text']:not([disabled]), textarea:not([disabled])")
    assert text_inputs.count() > 0, "Expected at least one interactive question input"
    text_inputs.first.fill("sample answer")


def verify_browser_e2e(base_url: str) -> None:
    self_study_b1 = json.loads(SELF_STUDY_B1_PATH.read_text(encoding="utf-8"))
    first_track = self_study_b1["listening_tracks"][0]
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

            # --- View 3: Self-Study (8 contract hooks + persistence + audio + strict transcript gate) ---
            page.get_by_test_id("nav-selfstudy").click()
            for lvl in ("a2", "b1", "b2", "c1"):
                mark_testid(page, f"selfstudy-level-{lvl}")
            mark_testid(page, "selfstudy-tab-flashcards")
            mark_testid(page, "selfstudy-tab-quizzes")
            mark_testid(page, "selfstudy-tab-listening")
            mark_testid(page, "flashcard-flip-btn")

            assert page.get_by_test_id("selfstudy-level-b1").get_attribute("aria-pressed") == "true"

            # Pending level A2 renders clean fallback with zero errors
            page.get_by_test_id("selfstudy-level-a2").click()
            assert "Binnenkort beschikbaar" in page.locator("main").inner_text()

            # Switch back to B1, flip flashcard, mark mastered & verify reload persistence
            page.get_by_test_id("selfstudy-level-b1").click()
            page.get_by_test_id("flashcard-flip-btn").click()
            assert page.get_by_test_id("flashcard-flip-btn").get_attribute("aria-pressed") == "true"
            page.get_by_role("button", name="Beheerst", exact=True).click()

            page.reload(wait_until="networkidle")
            persisted_raw = page.evaluate("() => window.localStorage.getItem('engels_op_niveau_state_v1')")
            assert persisted_raw is not None, "Expected localStorage['engels_op_niveau_state_v1'] after reload"
            persisted = json.loads(persisted_raw)
            assert len(persisted["selfStudyProgress"]["flashcardMastery"]) >= 1, (
                "Flashcard mastery did not persist across page reload"
            )

            # Quizzes tab submit + rationale
            page.get_by_test_id("nav-selfstudy").click()
            page.get_by_test_id("selfstudy-tab-quizzes").click()
            mark_testid(page, "quiz-submit-btn")
            answer_first_visible_question(page)
            page.get_by_test_id("quiz-submit-btn").click()
            quiz_text = page.locator("main").inner_text()
            assert "quizresultaat" in quiz_text.lower(), "Expected Quizresultaat summary post-submit"
            assert "uitleg:" in quiz_text.lower(), "Expected post-submit rationale (Uitleg:) to appear"

            # Listening tab: real MP3 audio metadata + strict pre-submit DOM absence + post-submit reveal
            page.get_by_test_id("selfstudy-tab-listening").click()
            mark_testid(page, "listening-audio-player")
            mark_testid(page, "listening-transcript-toggle")

            # Verify Chromium loads real B1 MP3 metadata (readyState >= 1, duration > 10s)
            page.wait_for_function(
                """() => {
                    const el = document.querySelector('[data-testid="listening-audio-player"]');
                    return Boolean(el && el.readyState >= 1 && Number.isFinite(el.duration) && el.duration > 10);
                }""",
                timeout=12_000,
            )
            audio_metrics = page.evaluate(
                """() => {
                    const el = document.querySelector('[data-testid="listening-audio-player"]');
                    return { src: el.getAttribute('src'), readyState: el.readyState, duration: el.duration };
                }"""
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

            # Answer listening question and submit -> unlock & reveal transcript
            answer_first_visible_question(page)
            page.get_by_test_id("quiz-submit-btn").click()
            assert toggle_btn.is_enabled(), "Transcript toggle did not unlock post-submit"
            toggle_btn.click()
            assert toggle_btn.get_attribute("aria-expanded") == "true"
            assert first_dialogue_snippet in page.locator("main").inner_text(), (
                "Transcript dialogue did not appear after toggling post-submit"
            )

            print(
                f"[PASS] View 3 Self-Study (A2 fallback, flashcard reload persistence, quiz grading, "
                f"MP3 duration={audio_metrics['duration']:.1f}s, strict transcript gate)"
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

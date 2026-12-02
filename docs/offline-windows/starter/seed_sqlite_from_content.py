#!/usr/bin/env python3
"""
Seed-script: bouwt een volledig gevulde offline SQLite-database voor
'Engels op Niveau (MBO)' rechtstreeks vanuit de rechtenvrije JSON-bronbestanden
in content/ en de declaratieve IFTTT-regels in starter/ifttt_rules.json.

Gebruik:
    python3 docs/offline-windows/starter/seed_sqlite_from_content.py \
        --out dist/engels_op_niveau_seed.db

Optioneel met demogebruikers voor lokaal testen (nooit meeleveren in productie):
    python3 docs/offline-windows/starter/seed_sqlite_from_content.py \
        --out /tmp/demo.db --with-demo-users
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

STARTER_DIR = Path(__file__).resolve().parent
REPO_ROOT = STARTER_DIR.parents[2]
SCRIPTS_DIR = REPO_ROOT / "scripts"
CONTENT_DIR = REPO_ROOT / "content"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from level_loader import discover_levels, load_level  # noqa: E402

NEXT_LEVEL_MAP: dict[str, str | None] = {
    "a2": "b1",
    "b1": "b2",
    "b2": "c1",
    "c1": None,
}

# Mapping van alle 32 portfolio-onderdelen naar de 4 blokken van het Simpel Curriculum
# (plus of het onderdeel verplicht is in Simpel-modus; in Volledig-modus zijn alle onderdelen verplicht).
SIMPLE_CURRICULUM_MAP: dict[str, tuple[str, int]] = {
    # A2 Starters
    "a2_vocab": ("1_woordenschat_grammatica", 1),
    "a2_grammar": ("1_woordenschat_grammatica", 1),
    "a2_numbers": ("1_woordenschat_grammatica", 0),
    "a2_spelling": ("1_woordenschat_grammatica", 0),
    "a2_timetelling": ("1_woordenschat_grammatica", 0),
    "a2_skills": ("2_lezen_luisteren", 1),
    "a2_book1": ("2_lezen_luisteren", 0),
    "a2_introducing": ("3_schrijven_spreken", 1),
    # B1 Apprentice
    "b1_vocab": ("1_woordenschat_grammatica", 1),
    "b1_grammar": ("1_woordenschat_grammatica", 1),
    "b1_spelling": ("1_woordenschat_grammatica", 0),
    "b1_skills": ("2_lezen_luisteren", 1),
    "b1_book1": ("2_lezen_luisteren", 0),
    "b1_book2": ("3_schrijven_spreken", 0),
    "b1_informal_writing": ("3_schrijven_spreken", 1),
    # B2 Mastery
    "b2_vocab": ("1_woordenschat_grammatica", 1),
    "b2_grammar_p1": ("1_woordenschat_grammatica", 1),
    "b2_grammar_p2": ("1_woordenschat_grammatica", 1),
    "b2_skills": ("2_lezen_luisteren", 1),
    "b2_book1": ("2_lezen_luisteren", 0),
    "b2_book2": ("3_schrijven_spreken", 0),
    "b2_formal_writing": ("3_schrijven_spreken", 1),
    "b2_pechakucha": ("3_schrijven_spreken", 1),
    # C1 Perfectionist
    "c1_vocab": ("1_woordenschat_grammatica", 1),
    "c1_grammar": ("1_woordenschat_grammatica", 1),
    "c1_collocations": ("1_woordenschat_grammatica", 0),
    "c1_skills": ("2_lezen_luisteren", 1),
    "c1_book1": ("2_lezen_luisteren", 0),
    "c1_book2": ("3_schrijven_spreken", 0),
    "c1_academic_writing_1": ("3_schrijven_spreken", 1),
    "c1_academic_writing_2": ("3_schrijven_spreken", 0),
    "c1_tedxtalk": ("3_schrijven_spreken", 1),
}


def _to_json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False)


def _format_answer_key(q: dict[str, Any]) -> str:
    ans = q.get("answer", "")
    accepted = q.get("accepted_answers")
    if accepted:
        return _to_json({"answer": ans, "accepted_answers": accepted})
    return str(ans)


def _insert_question(
    conn: sqlite3.Connection,
    *,
    qid: str,
    scope: str,
    level_or_track: str,
    skill: str,
    unit_id: str,
    question_type: str,
    prompt: str,
    options: list[Any],
    answer_key: str,
    explanation: str = "",
    points: int = 1,
    audio_rel_path: str = "",
    confidential: int = 1,
) -> None:
    conn.execute(
        """
        INSERT OR REPLACE INTO question_items (
            id, scope, level_or_track, skill, unit_id, question_type,
            prompt, options_json, answer_key, explanation, points,
            audio_rel_path, confidential
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            qid,
            scope,
            level_or_track,
            skill,
            unit_id,
            question_type,
            prompt,
            _to_json(options),
            answer_key,
            explanation,
            int(points),
            audio_rel_path,
            int(confidential),
        ),
    )


def seed_levels_and_modules(conn: sqlite3.Connection, meta: dict[str, Any]) -> None:
    rules = meta["rules"]
    # Stap 1: alle niveaus aanmaken (zonder next_level_id voor FK-veiligheid)
    for lvl in meta["levels"]:
        conn.execute(
            """
            INSERT INTO curriculum_levels (
                id, code, name, progression_label, next_level_id,
                color_hex, instruction_language, cefr_global,
                min_weeks, pass_threshold_pct, final_min_skill_pct, max_attempts
            ) VALUES (?, ?, ?, ?, NULL, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                lvl["id"],
                lvl["code"],
                lvl["name"],
                lvl["progression_label"],
                lvl["color"],
                lvl["instruction_language"],
                lvl["cefr_global"],
                int(rules["min_weeks_on_level"]),
                int(rules["portfolio_pass_pct"]),
                int(rules["final_test_min_skill_pct"]),
                int(rules["max_test_attempts"]),
            ),
        )

    # Stap 2: doorstroomkoppeling next_level_id leggen
    for lvl_id, next_id in NEXT_LEVEL_MAP.items():
        if next_id is not None:
            conn.execute(
                "UPDATE curriculum_levels SET next_level_id = ? WHERE id = ?",
                (next_id, lvl_id),
            )

    # Stap 3: portfolio-modules + eindtoets-blok per niveau vullen
    for lvl in meta["levels"]:
        lvl_id = lvl["id"]
        lvl_data = load_level(lvl_id, CONTENT_DIR)
        detail_by_id = {m.get("id"): m for m in lvl_data.get("modules", []) if isinstance(m, dict)}

        for idx, item in enumerate(lvl["portfolio_items"], start=1):
            mod_id = item["id"]
            pillar, req_simple = SIMPLE_CURRICULUM_MAP.get(mod_id, ("2_lezen_luisteren", 0))
            enriched = {**item, "module_detail": detail_by_id.get(mod_id, {})}
            conn.execute(
                """
                INSERT INTO curriculum_modules (
                    id, level_id, title, category, simple_pillar,
                    required_in_simple, required_in_full, assessment_type,
                    pass_pct, ai_proof_policy, sort_order, content_json
                ) VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?)
                """,
                (
                    mod_id,
                    lvl_id,
                    item["title"],
                    item["category"],
                    pillar,
                    req_simple,
                    item["assessment_type"],
                    int(item.get("pass_pct", 70)),
                    item.get("ai_proof", ""),
                    idx * 10,
                    _to_json(enriched),
                ),
            )

        # Blok 4 van het Simpel Curriculum: Afsluitende 4-vaardighedentoets
        conn.execute(
            """
            INSERT INTO curriculum_modules (
                id, level_id, title, category, simple_pillar,
                required_in_simple, required_in_full, assessment_type,
                pass_pct, ai_proof_policy, sort_order, content_json
            ) VALUES (?, ?, ?, 'final_exam', '4_eindcheck_doorstroom', 1, 1, 'four_skills_final', ?, ?, 990, ?)
            """,
            (
                f"{lvl_id}_final_exam",
                lvl_id,
                f"Afsluitende Toets {lvl['code']} (Lezen, Luisteren, Schrijven & Spreken)",
                int(rules["final_test_avg_pass_pct"]),
                "Gecontroleerde eindtoets (4 vaardigheden, gem. >= 70%, geen vaardigheid < 40%).",
                _to_json({"final_test_skills": lvl["final_test_skills"]}),
            ),
        )


def seed_niveaumeting(conn: sqlite3.Connection, nm_config: dict[str, Any]) -> None:
    for track in nm_config["tracks"]:
        tid = track["id"]

        # Reading (passages + vragen)
        for passage in track["reading"]["passages"]:
            p_header = f"[{passage['title']} — {passage.get('source_type', 'Tekst')}]\n\n{passage['text']}\n\n---\nVraag: "
            for q in passage["questions"]:
                _insert_question(
                    conn,
                    qid=f"nm_{tid}_{q['id']}",
                    scope="placement",
                    level_or_track=tid,
                    skill="reading",
                    unit_id=passage["id"],
                    question_type=q["type"],
                    prompt=p_header + q["prompt"],
                    options=q.get("options", []),
                    answer_key=_format_answer_key(q),
                    explanation=q.get("explanation", ""),
                    points=q.get("points", 1),
                    confidential=1,
                )

        # Listening (tracks + vragen + relatieve MP3-paden)
        for ltrack in track["listening"]["tracks"]:
            audio_rel = f"audio/niveaumeting/{ltrack['audio_filename']}"
            for q in ltrack["questions"]:
                _insert_question(
                    conn,
                    qid=f"nm_{tid}_{q['id']}",
                    scope="placement",
                    level_or_track=tid,
                    skill="listening",
                    unit_id=ltrack["id"],
                    question_type=q["type"],
                    prompt=f"[{ltrack['title']}]\n{q['prompt']}",
                    options=q.get("options", []),
                    answer_key=_format_answer_key(q),
                    explanation=q.get("explanation", ""),
                    points=q.get("points", 1),
                    audio_rel_path=audio_rel,
                    confidential=1,
                )

        # Writing rubric + prompt
        w = track["writing"]
        w_rubric_id = f"rubric_nm_{tid}_writing"
        w_rubric_obj = {"id": w_rubric_id, "title": f"Niveaumeting {track['cefr_level']} — Schrijven", **w["rubric"]}
        conn.execute(
            "INSERT INTO rubrics (id, level_id, linked_item_id, title, total_points, rubric_json) VALUES (?, 'niveaumeting', ?, ?, ?, ?)",
            (w_rubric_id, f"nm_{tid}_writing", w_rubric_obj["title"], int(w["rubric"]["total_points"]), _to_json(w_rubric_obj)),
        )
        w_reqs = "\n".join(f"- {r}" for r in w.get("requirements", []))
        _insert_question(
            conn,
            qid=f"nm_{tid}_writing_prompt",
            scope="placement",
            level_or_track=tid,
            skill="writing",
            unit_id=f"{tid}_writing",
            question_type="writing_prompt",
            prompt=f"{w['prompt_title']} ({w['word_range']})\n\n{w['scenario']}\n\nEisen:\n{w_reqs}",
            options=[],
            answer_key=w_rubric_id,
            explanation=w.get("ai_policy", ""),
            points=100,
            confidential=1,
        )

        # Speaking rubric + card
        s = track["speaking"]
        s_rubric_id = f"rubric_nm_{tid}_speaking"
        s_rubric_obj = {"id": s_rubric_id, "title": f"Niveaumeting {track['cefr_level']} — Spreken", **s["rubric"]}
        conn.execute(
            "INSERT INTO rubrics (id, level_id, linked_item_id, title, total_points, rubric_json) VALUES (?, 'niveaumeting', ?, ?, ?, ?)",
            (s_rubric_id, f"nm_{tid}_speaking", s_rubric_obj["title"], int(s["rubric"]["total_points"]), _to_json(s_rubric_obj)),
        )
        s_qs = "\n".join(f"- {q}" for q in s.get("part2_questions", []))
        _insert_question(
            conn,
            qid=f"nm_{tid}_speaking_card",
            scope="placement",
            level_or_track=tid,
            skill="speaking",
            unit_id=f"{tid}_speaking",
            question_type="speaking_card",
            prompt=f"Deel 1 (Pitch): {s['part1_pitch']}\n\nDeel 2 (Vervolgvragen):\n{s_qs}",
            options=[],
            answer_key=s_rubric_id,
            explanation=s.get("assessor_notes", ""),
            points=100,
            confidential=1,
        )


def seed_level_content(conn: sqlite3.Connection, lvl_id: str) -> None:
    data = load_level(lvl_id, CONTENT_DIR)
    audio_map = {t["id"]: f"audio/{lvl_id}/{t['audio_filename']}" for t in data.get("listening_tracks", [])}

    # 1. Rubrics
    for rub in data.get("rubrics", []):
        conn.execute(
            """
            INSERT OR REPLACE INTO rubrics (id, level_id, linked_item_id, title, total_points, rubric_json)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                rub["id"],
                lvl_id,
                rub.get("linked_item_id", ""),
                rub["title"],
                int(rub.get("total_points", 100)),
                _to_json(rub),
            ),
        )

    # 2. Zelfstudie: Woordenschat-oefeningen (confidential = 0)
    for vu in data.get("vocabulary_units", []):
        for q in vu.get("exercises", []):
            _insert_question(
                conn,
                qid=f"{lvl_id}_ss_{q['id']}",
                scope="self_study",
                level_or_track=lvl_id,
                skill="vocabulary",
                unit_id=vu["id"],
                question_type=q["type"],
                prompt=q["prompt"],
                options=q.get("options", []),
                answer_key=_format_answer_key(q),
                explanation=q.get("explanation", ""),
                points=q.get("points", 1),
                confidential=0,
            )

    # 3. Zelfstudie: Grammatica-oefeningen (confidential = 0)
    for gu in data.get("grammar_units", []):
        for q in gu.get("exercises", []):
            _insert_question(
                conn,
                qid=f"{lvl_id}_ss_{q['id']}",
                scope="self_study",
                level_or_track=lvl_id,
                skill="grammar",
                unit_id=gu["id"],
                question_type=q["type"],
                prompt=q["prompt"],
                options=q.get("options", []),
                answer_key=_format_answer_key(q),
                explanation=q.get("explanation", ""),
                points=q.get("points", 1),
                confidential=0,
            )

    # 4. Zelfstudie: ERK Units Lezen & Luisteren (confidential = 0)
    for eu in data.get("erk_units", []):
        r_blk = eu.get("reading", {})
        r_prefix = f"[{r_blk.get('title', eu['title'])}]\n\n{r_blk.get('text', '')}\n\n---\nVraag: "
        for q in r_blk.get("questions", []):
            _insert_question(
                conn,
                qid=f"{lvl_id}_ss_{q['id']}",
                scope="self_study",
                level_or_track=lvl_id,
                skill="reading",
                unit_id=eu["id"],
                question_type=q["type"],
                prompt=r_prefix + q["prompt"],
                options=q.get("options", []),
                answer_key=_format_answer_key(q),
                explanation=q.get("explanation", ""),
                points=q.get("points", 1),
                confidential=0,
            )

        l_blk = eu.get("listening", {})
        default_track = audio_map.get(l_blk.get("audio_track_id", ""), "")
        for q in l_blk.get("questions", []):
            t_rel = audio_map.get(q.get("audio_track_id", ""), default_track)
            _insert_question(
                conn,
                qid=f"{lvl_id}_ss_{q['id']}",
                scope="self_study",
                level_or_track=lvl_id,
                skill="listening",
                unit_id=eu["id"],
                question_type=q["type"],
                prompt=q["prompt"],
                options=q.get("options", []),
                answer_key=_format_answer_key(q),
                explanation=q.get("explanation", ""),
                points=q.get("points", 1),
                audio_rel_path=t_rel,
                confidential=0,
            )

    # 5. Summatieve moduletoetsen (confidential = 1)
    for vt in data.get("vocabulary_tests", []):
        for q in vt.get("questions", []):
            _insert_question(
                conn,
                qid=f"{lvl_id}_sum_{vt['id']}_{q['id']}",
                scope="summative_test",
                level_or_track=lvl_id,
                skill="vocabulary",
                unit_id=vt["id"],
                question_type=q["type"],
                prompt=q["prompt"],
                options=q.get("options", []),
                answer_key=_format_answer_key(q),
                explanation=q.get("explanation", ""),
                points=q.get("points", 1),
                confidential=1,
            )

    for cm in data.get("collocation_modules", []):
        ctest = cm.get("test", {})
        for q in ctest.get("questions", []):
            _insert_question(
                conn,
                qid=f"{lvl_id}_sum_{ctest['id']}_{q['id']}",
                scope="summative_test",
                level_or_track=lvl_id,
                skill="vocabulary",
                unit_id=ctest["id"],
                question_type=q["type"],
                prompt=q["prompt"],
                options=q.get("options", []),
                answer_key=_format_answer_key(q),
                explanation=q.get("explanation", ""),
                points=q.get("points", 1),
                confidential=1,
            )

    for gt in data.get("grammar_tests", []):
        for q in gt.get("questions", []):
            _insert_question(
                conn,
                qid=f"{lvl_id}_sum_{gt['id']}_{q['id']}",
                scope="summative_test",
                level_or_track=lvl_id,
                skill="grammar",
                unit_id=gt["id"],
                question_type=q["type"],
                prompt=q["prompt"],
                options=q.get("options", []),
                answer_key=_format_answer_key(q),
                explanation=q.get("explanation", ""),
                points=q.get("points", 1),
                confidential=1,
            )

    for st in data.get("erk_subtests", []):
        for passage in st.get("reading", {}).get("passages", []):
            p_prefix = f"[{passage['title']}]\n\n{passage['text']}\n\n---\nVraag: "
            for q in passage.get("questions", []):
                _insert_question(
                    conn,
                    qid=f"{lvl_id}_sum_{st['id']}_{q['id']}",
                    scope="summative_test",
                    level_or_track=lvl_id,
                    skill="reading",
                    unit_id=st["id"],
                    question_type=q["type"],
                    prompt=p_prefix + q["prompt"],
                    options=q.get("options", []),
                    answer_key=_format_answer_key(q),
                    explanation=q.get("explanation", ""),
                    points=q.get("points", 1),
                    confidential=1,
                )
        for q in st.get("listening", {}).get("questions", []):
            t_rel = audio_map.get(q.get("audio_track_id", ""), "")
            _insert_question(
                conn,
                qid=f"{lvl_id}_sum_{st['id']}_{q['id']}",
                scope="summative_test",
                level_or_track=lvl_id,
                skill="listening",
                unit_id=st["id"],
                question_type=q["type"],
                prompt=q["prompt"],
                options=q.get("options", []),
                answer_key=_format_answer_key(q),
                explanation=q.get("explanation", ""),
                points=q.get("points", 1),
                audio_rel_path=t_rel,
                confidential=1,
            )
        for q in st.get("use_of_english_questions", []):
            _insert_question(
                conn,
                qid=f"{lvl_id}_sum_{st['id']}_{q['id']}",
                scope="summative_test",
                level_or_track=lvl_id,
                skill="grammar",
                unit_id=st["id"],
                question_type=q["type"],
                prompt=q["prompt"],
                options=q.get("options", []),
                answer_key=_format_answer_key(q),
                explanation=q.get("explanation", ""),
                points=q.get("points", 1),
                confidential=1,
            )

    # 6. Afsluitende Eindtoets (confidential = 1)
    ft = data["final_test"]
    for passage in ft["reading"]["passages"]:
        p_prefix = f"[{passage['title']}]\n\n{passage['text']}\n\n---\nVraag: "
        for q in passage["questions"]:
            _insert_question(
                conn,
                qid=f"{lvl_id}_ft_{q['id']}",
                scope="final_exam",
                level_or_track=lvl_id,
                skill="reading",
                unit_id=passage["id"],
                question_type=q["type"],
                prompt=p_prefix + q["prompt"],
                options=q.get("options", []),
                answer_key=_format_answer_key(q),
                explanation=q.get("explanation", ""),
                points=q.get("points", 1),
                confidential=1,
            )

    for q in ft["listening"]["questions"]:
        t_rel = audio_map.get(q.get("audio_track_id", ""), "")
        _insert_question(
            conn,
            qid=f"{lvl_id}_ft_{q['id']}",
            scope="final_exam",
            level_or_track=lvl_id,
            skill="listening",
            unit_id=q.get("audio_track_id", f"{lvl_id}_ft_listening"),
            question_type=q["type"],
            prompt=q["prompt"],
            options=q.get("options", []),
            answer_key=_format_answer_key(q),
            explanation=q.get("explanation", ""),
            points=q.get("points", 1),
            audio_rel_path=t_rel,
            confidential=1,
        )

    ft_w = ft["writing"]
    w_reqs = "\n".join(f"- {r}" for r in ft_w.get("requirements", []))
    _insert_question(
        conn,
        qid=f"{lvl_id}_ft_writing_prompt",
        scope="final_exam",
        level_or_track=lvl_id,
        skill="writing",
        unit_id=f"{lvl_id}_final_writing",
        question_type="writing_prompt",
        prompt=f"{ft_w['prompt_title']} ({ft_w['word_range']})\n\n{ft_w['scenario']}\n\nEisen:\n{w_reqs}",
        options=[],
        answer_key=ft_w["rubric_id"],
        explanation=ft_w.get("ai_policy", ""),
        points=100,
        confidential=1,
    )

    ft_s = ft["speaking"]
    s_qs = "\n".join(f"- {q}" for q in ft_s.get("part2_questions", []))
    _insert_question(
        conn,
        qid=f"{lvl_id}_ft_speaking_card",
        scope="final_exam",
        level_or_track=lvl_id,
        skill="speaking",
        unit_id=f"{lvl_id}_final_speaking",
        question_type="speaking_card",
        prompt=f"Deel 1: {ft_s['part1_pitch']}\n\nDeel 2 (Vragen):\n{s_qs}",
        options=[],
        answer_key=ft_s["rubric_id"],
        explanation=ft_s.get("assessor_notes", ""),
        points=100,
        confidential=1,
    )


def seed_ifttt_rules(conn: sqlite3.Connection, rules_path: Path) -> None:
    raw = json.loads(rules_path.read_text(encoding="utf-8"))
    for rule in raw["rules"]:
        conn.execute(
            """
            INSERT OR REPLACE INTO ifttt_rules (
                id, name, description, trigger_event, priority,
                enabled, conditions_json, actions_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                rule["id"],
                rule["name"],
                rule.get("description", ""),
                rule["trigger_event"],
                int(rule.get("priority", 100)),
                1 if rule.get("enabled", True) else 0,
                _to_json(rule["conditions"]),
                _to_json(rule["actions"]),
            ),
        )


def seed_demo_users(conn: sqlite3.Connection) -> None:
    conn.execute(
        "INSERT INTO users (student_number, full_name, cohort_group, role, curriculum_mode) "
        "VALUES ('DOC-001', 'Demo Docent Engels', 'Docententeam MVT', 'docent', 'full')"
    )
    conn.execute(
        "INSERT INTO users (student_number, full_name, cohort_group, role, curriculum_mode) "
        "VALUES ('20260001', 'Demo Student (Simpel Curriculum)', 'MBO4-26A', 'student', 'simple')"
    )


def build_seed_database(out_path: Path, with_demo_users: bool = False) -> dict[str, int]:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.exists():
        out_path.unlink()

    schema_sql = (STARTER_DIR / "schema.sql").read_text(encoding="utf-8")
    meta = json.loads((CONTENT_DIR / "curriculum_meta.json").read_text(encoding="utf-8"))
    nm_config = json.loads((CONTENT_DIR / "niveaumeting" / "niveaumeting_config.json").read_text(encoding="utf-8"))
    rules_path = STARTER_DIR / "ifttt_rules.json"

    conn = sqlite3.connect(str(out_path))
    try:
        conn.executescript(schema_sql)
        seed_levels_and_modules(conn, meta)
        seed_niveaumeting(conn, nm_config)
        for lvl_id in discover_levels(CONTENT_DIR):
            seed_level_content(conn, lvl_id)
        seed_ifttt_rules(conn, rules_path)
        if with_demo_users:
            seed_demo_users(conn)
        conn.commit()

        # Schakel terug naar DELETE journal-modus voor schone distributie als enkelvoudig .db-bestand
        # (de runtime-app zet bij openen direct PRAGMA journal_mode = WAL).
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
        conn.execute("PRAGMA journal_mode = DELETE;")
        conn.execute("VACUUM;")

        counts: dict[str, int] = {}
        for tbl in (
            "curriculum_levels",
            "curriculum_modules",
            "rubrics",
            "question_items",
            "ifttt_rules",
            "users",
        ):
            counts[tbl] = conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
        return counts
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Bouw de gevulde offline SQLite-database vanuit content/.")
    parser.add_argument(
        "--out",
        type=Path,
        default=REPO_ROOT / "dist" / "engels_op_niveau_seed.db",
        help="Doelpad voor het te genereren SQLite .db-bestand.",
    )
    parser.add_argument(
        "--with-demo-users",
        action="store_true",
        help="Voeg 1 demo-docent en 1 demo-student toe (uitsluitend voor lokaal testen).",
    )
    args = parser.parse_args()

    counts = build_seed_database(args.out, with_demo_users=args.with_demo_users)
    size_kb = args.out.stat().st_size / 1024.0
    print(f"SQLite seed-database succesvol aangemaakt: {args.out} ({size_kb:.1f} KB)")
    for tbl, cnt in counts.items():
        print(f"  - {tbl:22s}: {cnt}")


if __name__ == "__main__":
    main()

-- =============================================================================
-- Engels op Niveau (MBO) — Offline Windows Applicatie
-- SQLite Database Schema v1.0 (SQLite 3.35+, WAL mode, Foreign Keys ON)
-- Licentie: MIT (code/schema) · Content: CC BY-SA 4.0
-- =============================================================================

PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;
PRAGMA synchronous = NORMAL;

-- 1. Gebruikers (Studenten, Docenten, SLB'ers, Beheerders)
CREATE TABLE IF NOT EXISTS users (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    student_number  TEXT UNIQUE,
    full_name       TEXT NOT NULL,
    cohort_group    TEXT DEFAULT '',
    role            TEXT NOT NULL CHECK (role IN ('student', 'docent', 'slb', 'admin')),
    pin_hash        TEXT,                           -- Optionele offline pincode/wachtwoordhash (PBKDF2/Argon2)
    curriculum_mode TEXT NOT NULL DEFAULT 'simple' CHECK (curriculum_mode IN ('simple', 'full')),
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 2. ERK-Niveaus (A2, B1, B2, C1) — gevuld vanuit content/curriculum_meta.json
CREATE TABLE IF NOT EXISTS curriculum_levels (
    id                    TEXT PRIMARY KEY CHECK (id IN ('a2', 'b1', 'b2', 'c1')),
    code                  TEXT NOT NULL UNIQUE,     -- 'A2', 'B1', 'B2', 'C1'
    name                  TEXT NOT NULL,            -- 'Starters', 'Apprentice', 'Mastery', 'Perfectionist'
    progression_label     TEXT NOT NULL,            -- 'A2 → B1', etc.
    next_level_id         TEXT REFERENCES curriculum_levels(id),
    color_hex             TEXT NOT NULL,
    instruction_language  TEXT NOT NULL,
    cefr_global           TEXT NOT NULL,
    min_weeks             INTEGER NOT NULL DEFAULT 10,
    pass_threshold_pct    INTEGER NOT NULL DEFAULT 70,
    final_min_skill_pct   INTEGER NOT NULL DEFAULT 40,
    max_attempts          INTEGER NOT NULL DEFAULT 4
);

-- 3. Curriculum-modules & Portfolio-onderdelen (ondersteunt zowel Simpel 4-staps als Volledig)
CREATE TABLE IF NOT EXISTS curriculum_modules (
    id                  TEXT PRIMARY KEY,           -- bijv. 'b1_informal_writing', 'a2_vocab'
    level_id            TEXT NOT NULL REFERENCES curriculum_levels(id) ON DELETE CASCADE,
    title               TEXT NOT NULL,
    category            TEXT NOT NULL,              -- 'basis', 'vocabulary', 'grammar', 'writing', 'speaking', 'skills', 'reading_book'
    simple_pillar       TEXT NOT NULL CHECK (simple_pillar IN (
                            '1_woordenschat_grammatica',
                            '2_lezen_luisteren',
                            '3_schrijven_spreken',
                            '4_eindcheck_doorstroom'
                        )),
    required_in_simple  INTEGER NOT NULL DEFAULT 1 CHECK (required_in_simple IN (0, 1)),
    required_in_full    INTEGER NOT NULL DEFAULT 1 CHECK (required_in_full IN (0, 1)),
    assessment_type     TEXT NOT NULL,
    pass_pct            INTEGER NOT NULL DEFAULT 70,
    ai_proof_policy     TEXT DEFAULT '',
    sort_order          INTEGER NOT NULL DEFAULT 0,
    content_json        TEXT NOT NULL DEFAULT '{}'  -- Volledige module-definitie (JSON)
);

-- 4. 100-Punten Rubrics (alle 30 rubrics uit A2–C1 + Niveaumeting)
CREATE TABLE IF NOT EXISTS rubrics (
    id                  TEXT PRIMARY KEY,
    level_id            TEXT,                       -- NULL of 'niveaumeting' of 'a2'/'b1'/'b2'/'c1'
    linked_item_id      TEXT,
    title               TEXT NOT NULL,
    total_points        INTEGER NOT NULL DEFAULT 100 CHECK (total_points = 100),
    rubric_json         TEXT NOT NULL               -- Criteria + bands + eventuele sectiegewichten
);

-- 5. Vragen- & Oefenbank (Niveaumeting, Vocabulaire, Grammatica, ERK Lezen/Luisteren, Eindtoetsen)
CREATE TABLE IF NOT EXISTS question_items (
    id                  TEXT PRIMARY KEY,
    scope               TEXT NOT NULL CHECK (scope IN ('placement', 'self_study', 'summative_test', 'final_exam')),
    level_or_track      TEXT NOT NULL,              -- 'regulier_b1', 'hoog_b2', 'a2', 'b1', 'b2', 'c1'
    skill               TEXT NOT NULL CHECK (skill IN ('reading', 'listening', 'writing', 'speaking', 'vocabulary', 'grammar', 'spelling')),
    unit_id             TEXT DEFAULT '',
    question_type       TEXT NOT NULL,              -- 'mcq', 'true_false', 'short_answer', 'writing_prompt', 'speaking_card'
    prompt              TEXT NOT NULL,
    options_json        TEXT DEFAULT '[]',
    answer_key          TEXT NOT NULL,              -- STRIKT afschermen voor student-UI bij scope != 'self_study'
    explanation         TEXT DEFAULT '',
    points              INTEGER NOT NULL DEFAULT 1,
    audio_rel_path      TEXT DEFAULT '',            -- bijv. 'audio/niveaumeting/niveaumeting_b1_track1.mp3'
    confidential        INTEGER NOT NULL DEFAULT 1 CHECK (confidential IN (0, 1))
);

-- 6. Nulmeting-sessies (Interactieve 4-vaardigheden instaptoets door student)
CREATE TABLE IF NOT EXISTS placement_sessions (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id             INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    track_id            TEXT NOT NULL CHECK (track_id IN ('regulier_b1', 'hoog_b2')),
    status              TEXT NOT NULL DEFAULT 'in_progress' CHECK (status IN ('in_progress', 'awaiting_review', 'completed')),
    reading_pct         REAL,
    listening_pct       REAL,
    writing_pct         REAL,
    speaking_pct        REAL,
    average_pct         REAL,
    recommended_level   TEXT REFERENCES curriculum_levels(id),
    assigned_level      TEXT REFERENCES curriculum_levels(id),
    skewed_profile_flag INTEGER NOT NULL DEFAULT 0 CHECK (skewed_profile_flag IN (0, 1)),
    override_note       TEXT DEFAULT '',
    started_at          TEXT NOT NULL DEFAULT (datetime('now')),
    completed_at        TEXT,
    reviewed_by_user_id INTEGER REFERENCES users(id)
);

-- 7. Individuele studentantwoorden & opnames tijdens de Nulmeting
CREATE TABLE IF NOT EXISTS placement_responses (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id          INTEGER NOT NULL REFERENCES placement_sessions(id) ON DELETE CASCADE,
    skill               TEXT NOT NULL CHECK (skill IN ('reading', 'listening', 'writing', 'speaking')),
    question_id         TEXT REFERENCES question_items(id),
    student_answer      TEXT DEFAULT '',            -- Gekozen optie, open antwoord, geschreven tekst of Whisper-transcript
    audio_recording_path TEXT DEFAULT '',           -- Lokale opname van student (WAV/MP3) bij Spreken
    auto_score_points   REAL,
    max_points          REAL,
    llm_suggested_pct   REAL,
    teacher_final_pct   REAL,
    feedback_text       TEXT DEFAULT '',
    submitted_at        TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 8. Actieve inschrijving van student in een niveaugroep
CREATE TABLE IF NOT EXISTS student_enrollments (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id             INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    level_id            TEXT NOT NULL REFERENCES curriculum_levels(id),
    status              TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'promoted', 'archived')),
    start_date          TEXT NOT NULL DEFAULT (date('now')),
    weeks_on_level      INTEGER NOT NULL DEFAULT 0,
    final_exam_unlocked INTEGER NOT NULL DEFAULT 0 CHECK (final_exam_unlocked IN (0, 1)),
    promoted_at         TEXT,
    certificate_path    TEXT DEFAULT ''
);

-- 9. Voortgang en Toetspogingen per module / eindtoets (max 4 pogingen, 70%-cesuur)
CREATE TABLE IF NOT EXISTS assessment_attempts (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    enrollment_id       INTEGER NOT NULL REFERENCES student_enrollments(id) ON DELETE CASCADE,
    module_id           TEXT NOT NULL,              -- module_id of 'final_reading'/'final_listening'/'final_writing'/'final_speaking'
    subtest_key         TEXT DEFAULT '',            -- bijv. 'p1', 'micro_3', 'subtest_1'
    attempt_number      INTEGER NOT NULL CHECK (attempt_number BETWEEN 1 AND 4),
    score_pct           REAL NOT NULL CHECK (score_pct BETWEEN 0 AND 100),
    passed              INTEGER NOT NULL CHECK (passed IN (0, 1)),
    oral_defence_passed INTEGER DEFAULT NULL CHECK (oral_defence_passed IN (0, 1)),
    rubric_breakdown_json TEXT DEFAULT '{}',
    student_artifact_path TEXT DEFAULT '',          -- Pad naar opgeslagen tekst of spraakopname
    assessor_user_id    INTEGER REFERENCES users(id),
    assessor_notes      TEXT DEFAULT '',
    created_at          TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 10. Declaratieve IFTTT-regels (If-This-Then-That) — bewerkbaar zonder codewijziging
CREATE TABLE IF NOT EXISTS ifttt_rules (
    id                  TEXT PRIMARY KEY,           -- bijv. 'R01_PLACEMENT_REGULIER_PROMOTE'
    name                TEXT NOT NULL,
    description         TEXT NOT NULL,
    trigger_event       TEXT NOT NULL,              -- bijv. 'placement.completed', 'attempt.recorded', 'weeks.updated'
    priority            INTEGER NOT NULL DEFAULT 100,
    enabled             INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    conditions_json     TEXT NOT NULL,              -- JSON-voorwaarden (all / any)
    actions_json        TEXT NOT NULL,              -- JSON-actielijst
    updated_at          TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 11. IFTTT Event- & Auditlog (volledige traceerbaarheid van elke automatische beslissing)
CREATE TABLE IF NOT EXISTS ifttt_event_log (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    event_name          TEXT NOT NULL,
    user_id             INTEGER REFERENCES users(id),
    rule_id             TEXT REFERENCES ifttt_rules(id),
    matched             INTEGER NOT NULL CHECK (matched IN (0, 1)),
    payload_json        TEXT NOT NULL,
    actions_executed    TEXT NOT NULL DEFAULT '[]',
    created_at          TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 12. Lokale LLM-evaluaties (100% offline auditspoor — AVG & EU AI Act human-in-the-loop)
CREATE TABLE IF NOT EXISTS llm_evaluations (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id             INTEGER NOT NULL REFERENCES users(id),
    context_type        TEXT NOT NULL CHECK (context_type IN ('placement_writing', 'placement_speaking', 'module_writing', 'self_study_feedback')),
    rubric_id           TEXT REFERENCES rubrics(id),
    model_name          TEXT NOT NULL,              -- bijv. 'qwen2.5-3b-instruct-q4_k_m.gguf'
    input_text          TEXT NOT NULL,
    whisper_transcript  TEXT DEFAULT '',
    raw_json_output     TEXT NOT NULL,
    suggested_score_pct REAL,
    human_approved      INTEGER NOT NULL DEFAULT 0 CHECK (human_approved IN (0, 1)),
    approved_by_user_id INTEGER REFERENCES users(id),
    final_score_pct     REAL,
    latency_ms          INTEGER DEFAULT 0,
    created_at          TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Prestatie-indexen
CREATE INDEX IF NOT EXISTS idx_modules_level ON curriculum_modules(level_id, sort_order);
CREATE INDEX IF NOT EXISTS idx_questions_scope ON question_items(scope, level_or_track, skill);
CREATE INDEX IF NOT EXISTS idx_placement_user ON placement_sessions(user_id, status);
CREATE INDEX IF NOT EXISTS idx_enrollments_user ON student_enrollments(user_id, status);
CREATE INDEX IF NOT EXISTS idx_attempts_enroll ON assessment_attempts(enrollment_id, module_id);
CREATE INDEX IF NOT EXISTS idx_ifttt_trigger ON ifttt_rules(trigger_event, enabled, priority);
CREATE INDEX IF NOT EXISTS idx_ifttt_log_user ON ifttt_event_log(user_id, created_at);

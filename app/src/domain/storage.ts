// Versioned localStorage persistence, safe corruption recovery, JSON backup/restore,
// and 100% original copyright-free Dutch MBO demo cohort.

import { getLevelMeta } from '../data/loader';
import type { CurriculumMeta } from '../types/data';
import {
  STATE_VERSION,
  STORAGE_KEY,
  type AppPersistedState,
  type PlacementStudentRecord,
  type PortfolioStudentRecord,
  type RoleMode,
} from '../types/state';
import { createInitialFinalExamState, createInitialPortfolioItems } from './portfolio';

export { STATE_VERSION, STORAGE_KEY };

const VALID_ROLES = new Set<RoleMode>(['docent', 'student', 'slb']);
const VALID_TRACK_IDS = new Set(['regulier_b1', 'hoog_b2']);
const VALID_CEFR_CODES = new Set(['A2', 'B1', 'B2', 'C1']);
const VALID_LEVEL_IDS = new Set(['a2', 'b1', 'b2', 'c1']);
const VALID_FLASHCARD_STATUSES = new Set(['new', 'learning', 'mastered']);
const REQUIRED_SKILLS = ['reading', 'listening', 'writing', 'speaking'] as const;

export function createEmptyState(): AppPersistedState {
  return {
    version: STATE_VERSION,
    roleMode: 'docent',
    activePlacementTrackId: 'regulier_b1',
    selectedPortfolioStudentId: null,
    placementStudents: [],
    portfolioStudents: [],
    selfStudyProgress: {
      flashcardMastery: {},
      quizResults: {},
      listeningCompleted: {},
    },
  };
}

/**
 * Creates a realistic, 100% original and copyright-free Dutch MBO demo cohort
 * spanning both placement tracks and all 4 CEFR levels (A2, B1, B2, C1).
 */
export function createDemoState(curriculum: CurriculumMeta): AppPersistedState {
  const seededAt = '2026-09-01T09:00:00.000Z';
  const a2Meta = getLevelMeta('a2', curriculum);
  const b1Meta = getLevelMeta('b1', curriculum);
  const b2Meta = getLevelMeta('b2', curriculum);
  const c1Meta = getLevelMeta('c1', curriculum);

  // View 1 demo cohort: demonstrates exact unrounded 69.75% borderline, skewed profile, promote, incomplete, and Hoog B2
  const placementStudents: PlacementStudentRecord[] = [
    {
      id: 'plc_demo_sanne',
      name: 'Sanne de Vries',
      studentNumber: 'S202601',
      group: 'MBO4-A',
      trackId: 'regulier_b1',
      scores: { reading: 70, listening: 70, writing: 69, speaking: 70 },
      overrideLevel: null,
      overrideNote: '',
      enrolledPortfolioId: null,
      createdAt: seededAt,
      updatedAt: seededAt,
    },
    {
      id: 'plc_demo_daan',
      name: 'Thijs Vermeulen',
      studentNumber: 'S202602',
      group: 'MBO4-A',
      trackId: 'regulier_b1',
      scores: { reading: 85, listening: 80, writing: 30, speaking: 45 },
      overrideLevel: null,
      overrideNote: '',
      enrolledPortfolioId: null,
      createdAt: seededAt,
      updatedAt: seededAt,
    },
    {
      id: 'plc_demo_youssef',
      name: 'Youssef El Amrani',
      studentNumber: 'S202603',
      group: 'MBO4-A',
      trackId: 'regulier_b1',
      scores: { reading: 78, listening: 82, writing: 74, speaking: 76 },
      overrideLevel: null,
      overrideNote: '',
      enrolledPortfolioId: null,
      createdAt: seededAt,
      updatedAt: seededAt,
    },
    {
      id: 'plc_demo_lotte',
      name: 'Lotte Janssen',
      studentNumber: 'S202604',
      group: 'MBO4-B',
      trackId: 'regulier_b1',
      scores: { reading: 64, listening: 58, writing: null, speaking: null },
      overrideLevel: null,
      overrideNote: '',
      enrolledPortfolioId: null,
      createdAt: seededAt,
      updatedAt: seededAt,
    },
    {
      id: 'plc_demo_bram',
      name: 'Bram Visser',
      studentNumber: 'S202605',
      group: 'TMBO-1',
      trackId: 'hoog_b2',
      scores: { reading: 74, listening: 78, writing: 70, speaking: 72 },
      overrideLevel: null,
      overrideNote: '',
      enrolledPortfolioId: null,
      createdAt: seededAt,
      updatedAt: seededAt,
    },
  ];

  // View 2 demo student 1: A2 Starters (6 weeks — demonstrates 10-week gate & A2 items)
  const a2Items = createInitialPortfolioItems(a2Meta);
  a2Items.a2_introducing.attempts = [
    { attemptNumber: 1, scorePct: 80, date: '2026-09-18', notes: 'Heldere introductie met slides' },
  ];
  a2Items.a2_numbers.attempts = [{ attemptNumber: 1, scorePct: 75, date: '2026-09-25' }];
  if (a2Items.a2_vocab.subtests) {
    a2Items.a2_vocab.subtests.p1.attempts = [{ attemptNumber: 1, scorePct: 78, date: '2026-10-02' }];
    a2Items.a2_vocab.subtests.p2.attempts = [{ attemptNumber: 1, scorePct: 72, date: '2026-10-16' }];
  }
  a2Items.a2_vocab.completedUnits = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10];
  a2Items.a2_grammar.checkedTopics = (a2Meta.portfolio_items.find((i) => i.id === 'a2_grammar')?.topics ?? []).slice(0, 4);

  const portA2: PortfolioStudentRecord = {
    id: 'port_a2_anouk',
    name: 'Anouk Vermeer',
    studentNumber: 'S202610',
    group: 'MBO3-A',
    levelId: 'a2',
    weeksOnLevel: 6,
    startDate: '2026-09-07',
    items: a2Items,
    finalExam: createInitialFinalExamState(),
    createdAt: seededAt,
    updatedAt: seededAt,
  };

  // View 2 demo student 2 (default selected): B1 Apprentice (12 weeks, 6/7 items passed, 1 item open for rubric/testing)
  const b1Items = createInitialPortfolioItems(b1Meta);
  b1Items.b1_spelling.attempts = [
    { attemptNumber: 1, scorePct: 82, date: '2026-09-24', notes: 'Klassikaal dictee + mondelinge check' },
  ];
  b1Items.b1_informal_writing.completedLessons = [1, 2, 3, 4];
  b1Items.b1_informal_writing.attempts = [
    { attemptNumber: 1, scorePct: 76, date: '2026-10-08', notes: 'Informele e-mail in de les' },
  ];
  b1Items.b1_vocab.completedUnits = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12];
  if (b1Items.b1_vocab.subtests) {
    b1Items.b1_vocab.subtests.p1.attempts = [{ attemptNumber: 1, scorePct: 78, date: '2026-10-01' }];
    b1Items.b1_vocab.subtests.p2.attempts = [{ attemptNumber: 1, scorePct: 74, date: '2026-10-22' }];
  }
  b1Items.b1_grammar.checkedTopics = [
    ...(b1Meta.portfolio_items.find((i) => i.id === 'b1_grammar')?.topics ?? []),
  ];
  b1Items.b1_grammar.attempts = [{ attemptNumber: 1, scorePct: 75, date: '2026-11-05' }];
  b1Items.b1_skills.completedUnits = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10];
  b1Items.b1_book1.bookTitle = 'Treasure Island — Robert Louis Stevenson';
  b1Items.b1_book1.attempts = [{ attemptNumber: 1, scorePct: 80, date: '2026-11-12' }];
  b1Items.b1_book2.bookTitle = 'The Time Machine — H.G. Wells';

  const portB1: PortfolioStudentRecord = {
    id: 'port_b1_milan',
    name: 'Milan van Dijk',
    studentNumber: 'S202611',
    group: 'MBO4-A',
    levelId: 'b1',
    weeksOnLevel: 12,
    startDate: '2026-09-07',
    items: b1Items,
    finalExam: createInitialFinalExamState(),
    createdAt: seededAt,
    updatedAt: seededAt,
  };

  // View 2 demo student 3: B2 Mastery (11 weeks — demonstrates 20/80 Pecha Kucha, 50/50 Book 2, 5 micro-tests)
  const b2Items = createInitialPortfolioItems(b2Meta);
  b2Items.b2_pechakucha.attempts = [
    {
      attemptNumber: 1,
      scorePct: 77,
      date: '2026-10-14',
      componentScores: { preparation_script_pct: 85, live_execution_pct: 75 },
      notes: '20×20s live presentatie over duurzame logistiek',
    },
  ];
  b2Items.b2_formal_writing.completedLessons = [1, 2, 3];
  b2Items.b2_formal_writing.attempts = [{ attemptNumber: 1, scorePct: 74, date: '2026-10-21' }];
  if (b2Items.b2_grammar_p2.subtests) {
    b2Items.b2_grammar_p2.subtests.micro_1.attempts = [{ attemptNumber: 1, scorePct: 80, date: '2026-10-28' }];
    b2Items.b2_grammar_p2.subtests.micro_2.attempts = [{ attemptNumber: 1, scorePct: 76, date: '2026-11-04' }];
    b2Items.b2_grammar_p2.subtests.micro_3.attempts = [{ attemptNumber: 1, scorePct: 72, date: '2026-11-11' }];
  }
  b2Items.b2_skills.completedUnits = [1, 2, 3, 4, 5, 6];
  if (b2Items.b2_skills.subtests) {
    b2Items.b2_skills.subtests.subtest_1.attempts = [{ attemptNumber: 1, scorePct: 74, date: '2026-11-06' }];
  }
  b2Items.b2_book2.bookTitle = 'Frankenstein — Mary Shelley';
  b2Items.b2_book2.attempts = [
    {
      attemptNumber: 1,
      scorePct: 76,
      date: '2026-11-18',
      componentScores: { preparation_questions_pct: 80, live_interview_pct: 72 },
    },
  ];

  const portB2: PortfolioStudentRecord = {
    id: 'port_b2_fleur',
    name: 'Fleur Koning',
    studentNumber: 'S202612',
    group: 'MBO4-B',
    levelId: 'b2',
    weeksOnLevel: 11,
    startDate: '2026-09-07',
    items: b2Items,
    finalExam: createInitialFinalExamState(),
    createdAt: seededAt,
    updatedAt: seededAt,
  };

  // View 2 demo student 4: C1 Perfectionist (14 weeks — demonstrates c1_book1 oral defence gate & 3 module tests)
  const c1Items = createInitialPortfolioItems(c1Meta);
  c1Items.c1_academic_writing_1.completedLessons = [1, 2, 3, 4];
  c1Items.c1_academic_writing_1.attempts = [{ attemptNumber: 1, scorePct: 78, date: '2026-10-09' }];
  if (c1Items.c1_collocations.subtests) {
    c1Items.c1_collocations.subtests.b2_foundation.attempts = [
      { attemptNumber: 1, scorePct: 78, date: '2026-10-16' },
    ];
    c1Items.c1_collocations.subtests.c1_advanced.attempts = [
      { attemptNumber: 1, scorePct: 74, date: '2026-11-06' },
    ];
  }
  c1Items.c1_skills.completedUnits = [1, 2, 3, 4, 5, 6, 7, 8, 9];
  if (c1Items.c1_skills.subtests) {
    c1Items.c1_skills.subtests.subtest_1.attempts = [{ attemptNumber: 1, scorePct: 76, date: '2026-10-20' }];
    c1Items.c1_skills.subtests.subtest_2.attempts = [{ attemptNumber: 1, scorePct: 72, date: '2026-11-17' }];
  }
  c1Items.c1_book1.bookTitle = 'The Picture of Dorian Gray — Oscar Wilde';
  c1Items.c1_book1.attempts = [
    { attemptNumber: 1, scorePct: 82, date: '2026-11-19', notes: 'Analytisch verslag ingeleverd' },
  ];
  c1Items.c1_book1.oralDefencePassed = false;

  const portC1: PortfolioStudentRecord = {
    id: 'port_c1_noah',
    name: 'Noah Hendriks',
    studentNumber: 'S202613',
    group: 'TMBO-1',
    levelId: 'c1',
    weeksOnLevel: 14,
    startDate: '2026-09-07',
    items: c1Items,
    finalExam: createInitialFinalExamState(),
    createdAt: seededAt,
    updatedAt: seededAt,
  };

  return {
    version: STATE_VERSION,
    roleMode: 'docent',
    activePlacementTrackId: 'regulier_b1',
    selectedPortfolioStudentId: portB1.id,
    placementStudents,
    portfolioStudents: [portA2, portB1, portB2, portC1],
    selfStudyProgress: {
      flashcardMastery: {},
      quizResults: {},
      listeningCompleted: {},
    },
  };
}

function isPlainRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function isFiniteNumber(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value);
}

function isNullableFiniteNumber(value: unknown): value is number | null {
  return value === null || isFiniteNumber(value);
}

function isValidRubricSnapshot(value: unknown): boolean {
  if (!isPlainRecord(value)) {
    return false;
  }
  if (typeof value.rubricId !== 'string' || !isFiniteNumber(value.totalPoints)) {
    return false;
  }
  if (!Array.isArray(value.selections) || typeof value.scoredAt !== 'string') {
    return false;
  }
  return value.selections.every(
    (sel) =>
      isPlainRecord(sel) &&
      typeof sel.criterionName === 'string' &&
      isFiniteNumber(sel.maxPoints) &&
      isFiniteNumber(sel.points) &&
      typeof sel.bandLabel === 'string',
  );
}

function isValidScoreAttempt(value: unknown): boolean {
  if (!isPlainRecord(value)) {
    return false;
  }
  if (!isFiniteNumber(value.scorePct)) {
    return false;
  }
  if (value.attemptNumber !== undefined && !isFiniteNumber(value.attemptNumber)) {
    return false;
  }
  if (value.date !== undefined && typeof value.date !== 'string') {
    return false;
  }
  if (value.notes !== undefined && typeof value.notes !== 'string') {
    return false;
  }
  if (value.componentScores !== undefined) {
    if (
      !isPlainRecord(value.componentScores) ||
      !Object.values(value.componentScores).every(isFiniteNumber)
    ) {
      return false;
    }
  }
  if (value.rubricBreakdown !== undefined && !isValidRubricSnapshot(value.rubricBreakdown)) {
    return false;
  }
  return true;
}

function isValidPlacementStudent(value: unknown): boolean {
  if (!isPlainRecord(value)) {
    return false;
  }
  if (typeof value.id !== 'string' || value.id.trim().length === 0) {
    return false;
  }
  if (typeof value.name !== 'string') {
    return false;
  }
  if (typeof value.trackId !== 'string' || !VALID_TRACK_IDS.has(value.trackId)) {
    return false;
  }
  if (!isPlainRecord(value.scores)) {
    return false;
  }
  for (const skill of REQUIRED_SKILLS) {
    if (!isNullableFiniteNumber(value.scores[skill])) {
      return false;
    }
  }
  if (
    value.overrideLevel !== null &&
    (typeof value.overrideLevel !== 'string' || !VALID_CEFR_CODES.has(value.overrideLevel))
  ) {
    return false;
  }
  if (typeof value.overrideNote !== 'string') {
    return false;
  }
  if (value.studentNumber !== undefined && typeof value.studentNumber !== 'string') {
    return false;
  }
  if (value.group !== undefined && typeof value.group !== 'string') {
    return false;
  }
  if (
    value.enrolledPortfolioId !== undefined &&
    value.enrolledPortfolioId !== null &&
    typeof value.enrolledPortfolioId !== 'string'
  ) {
    return false;
  }
  if (value.rubricBreakdowns !== undefined) {
    if (!isPlainRecord(value.rubricBreakdowns)) {
      return false;
    }
    for (const key of ['writing', 'speaking'] as const) {
      if (
        value.rubricBreakdowns[key] !== undefined &&
        !isValidRubricSnapshot(value.rubricBreakdowns[key])
      ) {
        return false;
      }
    }
  }
  return true;
}

function isValidPortfolioItemState(value: unknown): boolean {
  if (!isPlainRecord(value)) {
    return false;
  }
  if (!Array.isArray(value.attempts) || !value.attempts.every(isValidScoreAttempt)) {
    return false;
  }
  if (value.subtests !== undefined) {
    if (!isPlainRecord(value.subtests)) {
      return false;
    }
    for (const sub of Object.values(value.subtests)) {
      if (!isPlainRecord(sub)) {
        return false;
      }
      if (!Array.isArray(sub.attempts) || !sub.attempts.every(isValidScoreAttempt)) {
        return false;
      }
      if (sub.exceptionAllowed !== undefined && typeof sub.exceptionAllowed !== 'boolean') {
        return false;
      }
    }
  }
  if (
    value.completedUnits !== undefined &&
    (!Array.isArray(value.completedUnits) || !value.completedUnits.every(isFiniteNumber))
  ) {
    return false;
  }
  if (
    value.completedLessons !== undefined &&
    (!Array.isArray(value.completedLessons) || !value.completedLessons.every(isFiniteNumber))
  ) {
    return false;
  }
  if (
    value.checkedTopics !== undefined &&
    (!Array.isArray(value.checkedTopics) ||
      !value.checkedTopics.every((topic) => typeof topic === 'string'))
  ) {
    return false;
  }
  if (value.oralDefencePassed !== undefined && typeof value.oralDefencePassed !== 'boolean') {
    return false;
  }
  if (value.bookTitle !== undefined && typeof value.bookTitle !== 'string') {
    return false;
  }
  if (value.exceptionAllowed !== undefined && typeof value.exceptionAllowed !== 'boolean') {
    return false;
  }
  return true;
}

function isValidPortfolioStudent(value: unknown): boolean {
  if (!isPlainRecord(value)) {
    return false;
  }
  if (typeof value.id !== 'string' || value.id.trim().length === 0) {
    return false;
  }
  if (typeof value.name !== 'string') {
    return false;
  }
  if (typeof value.levelId !== 'string' || !VALID_LEVEL_IDS.has(value.levelId)) {
    return false;
  }
  if (!isFiniteNumber(value.weeksOnLevel) || value.weeksOnLevel < 0) {
    return false;
  }
  if (value.studentNumber !== undefined && typeof value.studentNumber !== 'string') {
    return false;
  }
  if (value.group !== undefined && typeof value.group !== 'string') {
    return false;
  }
  if (value.startDate !== undefined && typeof value.startDate !== 'string') {
    return false;
  }
  if (!isPlainRecord(value.items)) {
    return false;
  }
  for (const itemEntry of Object.values(value.items)) {
    if (!isValidPortfolioItemState(itemEntry)) {
      return false;
    }
  }
  if (!isPlainRecord(value.finalExam) || !isPlainRecord(value.finalExam.skills)) {
    return false;
  }
  for (const skill of REQUIRED_SKILLS) {
    const skillState = value.finalExam.skills[skill];
    if (!isPlainRecord(skillState)) {
      return false;
    }
    if (!Array.isArray(skillState.attempts) || !skillState.attempts.every(isValidScoreAttempt)) {
      return false;
    }
    if (
      skillState.exceptionAllowed !== undefined &&
      typeof skillState.exceptionAllowed !== 'boolean'
    ) {
      return false;
    }
  }
  return true;
}

function isValidSelfStudyProgress(value: unknown): boolean {
  if (!isPlainRecord(value)) {
    return false;
  }
  if (
    !isPlainRecord(value.flashcardMastery) ||
    !isPlainRecord(value.quizResults) ||
    !isPlainRecord(value.listeningCompleted)
  ) {
    return false;
  }
  for (const entry of Object.values(value.flashcardMastery)) {
    if (
      !isPlainRecord(entry) ||
      typeof entry.status !== 'string' ||
      !VALID_FLASHCARD_STATUSES.has(entry.status) ||
      !isFiniteNumber(entry.seenCount) ||
      !isFiniteNumber(entry.correctCount)
    ) {
      return false;
    }
  }
  for (const entry of Object.values(value.quizResults)) {
    if (
      !isPlainRecord(entry) ||
      !isFiniteNumber(entry.bestScorePct) ||
      !isFiniteNumber(entry.lastScorePct) ||
      typeof entry.passed !== 'boolean' ||
      !isFiniteNumber(entry.attempts)
    ) {
      return false;
    }
  }
  for (const entry of Object.values(value.listeningCompleted)) {
    if (typeof entry !== 'boolean') {
      return false;
    }
  }
  return true;
}

export function isValidPersistedState(data: unknown): data is AppPersistedState {
  if (!isPlainRecord(data)) {
    return false;
  }
  if (data.version !== STATE_VERSION) {
    return false;
  }
  if (typeof data.roleMode !== 'string' || !VALID_ROLES.has(data.roleMode as RoleMode)) {
    return false;
  }
  if (data.activePlacementTrackId !== 'regulier_b1' && data.activePlacementTrackId !== 'hoog_b2') {
    return false;
  }
  if (
    data.selectedPortfolioStudentId !== null &&
    typeof data.selectedPortfolioStudentId !== 'string'
  ) {
    return false;
  }
  if (!Array.isArray(data.placementStudents) || !Array.isArray(data.portfolioStudents)) {
    return false;
  }
  if (!data.placementStudents.every(isValidPlacementStudent)) {
    return false;
  }
  if (!data.portfolioStudents.every(isValidPortfolioStudent)) {
    return false;
  }
  if (!isValidSelfStudyProgress(data.selfStudyProgress)) {
    return false;
  }
  return true;
}

export interface LoadStateResult {
  state: AppPersistedState;
  warning: string | null;
}

/**
 * Loads application state from `localStorage` safely.
 * Returns demo cohort when empty, and recovers gracefully with a Dutch warning on corrupt JSON/schema.
 */
export function loadAppState(curriculum: CurriculumMeta): LoadStateResult {
  if (typeof window === 'undefined' || !window.localStorage) {
    return { state: createDemoState(curriculum), warning: null };
  }

  let raw: string | null = null;
  try {
    raw = window.localStorage.getItem(STORAGE_KEY);
  } catch {
    return {
      state: createDemoState(curriculum),
      warning: 'Lokale opslag is niet toegankelijk in deze browser; tijdelijke sessie actief.',
    };
  }

  if (raw === null) {
    return { state: createDemoState(curriculum), warning: null };
  }

  try {
    const parsed: unknown = JSON.parse(raw);
    if (!isValidPersistedState(parsed)) {
      return {
        state: createDemoState(curriculum),
        warning:
          'Opgeslagen gegevens hadden een ongeldig formaat en zijn veilig hersteld naar de standaard demogegevens.',
      };
    }
    return { state: parsed, warning: null };
  } catch {
    return {
      state: createDemoState(curriculum),
      warning:
        'Opgeslagen gegevens in de browser waren beschadigd en zijn veilig hersteld naar de standaard demogegevens.',
    };
  }
}

/**
 * Persists application state to `localStorage` safely (never throws on QuotaExceededError or private mode).
 */
export function saveAppState(state: AppPersistedState): boolean {
  if (typeof window === 'undefined' || !window.localStorage) {
    return false;
  }
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
    return true;
  } catch {
    return false;
  }
}

export function exportAppStateJson(state: AppPersistedState): string {
  return JSON.stringify(state, null, 2);
}

export function importAppStateJson(
  raw: string,
): { state: AppPersistedState | null; error: string | null } {
  try {
    const parsed: unknown = JSON.parse(raw);
    if (!isValidPersistedState(parsed)) {
      return {
        state: null,
        error:
          'Het geselecteerde JSON-bestand is geen geldig Engels op Niveau back-upbestand (versie 1 vereist).',
      };
    }
    return { state: parsed, error: null };
  } catch {
    return {
      state: null,
      error: 'Kon het JSON-bestand niet lezen. Controleer of het bestand geldig JSON bevat.',
    };
  }
}

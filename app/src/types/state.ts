// Persisted application state & domain evaluation contracts.
// localStorage key: 'engels_op_niveau_state_v1'

import type {
  CefrCode,
  LevelId,
  PlacementTrackId,
  ProgressionTargetCode,
  RubricSection,
  SkillId,
} from './data';

export const STORAGE_KEY = 'engels_op_niveau_state_v1' as const;
export const STATE_VERSION = 1 as const;

export type RoleMode = 'docent' | 'student' | 'slb';
export type AppView = 'placement' | 'portfolio' | 'selfstudy';

export type SkillScores = Record<SkillId, number | null>;

// ---------- View 1: Placement ----------

export type PlacementWarning = 'borderline' | 'skewed_profile';

export interface PlacementResult {
  average: number | null;
  complete: boolean;
  enteredCount: number;
  recommendedLevel: CefrCode | null;
  outcome: 'promote' | 'keep' | 'demote' | null;
  warnings: PlacementWarning[];
  warningMessages: string[];
}

export interface PlacementGroupDistribution {
  A2: number;
  B1: number;
  B2: number;
  C1: number;
  incomplete: number;
  total: number;
}

export interface PlacementStudentRecord {
  id: string;
  name: string;
  studentNumber?: string;
  group?: string;
  trackId: PlacementTrackId;
  scores: SkillScores;
  rubricBreakdowns?: Partial<Record<'writing' | 'speaking', RubricScoringSnapshot>>;
  overrideLevel: CefrCode | null;
  overrideNote: string;
  enrolledPortfolioId: string | null;
  createdAt: string;
  updatedAt: string;
}

// ---------- View 2: Digital Portfolio & Rubrics ----------

export interface RubricCriterionSelection {
  criterionName: string;
  section?: RubricSection;
  maxPoints: number;
  points: number;
  bandLabel: string;
}

export interface RubricScoringSnapshot {
  rubricId: string;
  isFallback?: boolean;
  totalPoints: number;
  selections: RubricCriterionSelection[];
  scoredAt: string;
}

export interface ScoreAttempt {
  attemptNumber: number;
  scorePct: number;
  date: string;
  notes?: string;
  /** Optional weighted component scores (0–100 each), keyed by curriculum_meta.weights keys. */
  componentScores?: Record<string, number>;
  rubricBreakdown?: RubricScoringSnapshot;
}

export interface SubtestState {
  id: string;
  label: string;
  attempts: ScoreAttempt[];
  exceptionAllowed?: boolean;
  exceptionNote?: string;
}

export interface PortfolioItemState {
  attempts: ScoreAttempt[];
  /** Keyed by canonical subtest ID (e.g., p1/p2/p3, m1/m2, micro_1..5, subtest_1..3). */
  subtests?: Record<string, SubtestState>;
  /** 1-based unit numbers checked off (e.g., 1..15 vocab, 1..8/10/14 ERK). */
  completedUnits?: number[];
  /** 1-based lesson numbers checked off (writing modules). */
  completedLessons?: number[];
  /** Checked grammar topics (exact strings from curriculum_meta.topics). */
  checkedTopics?: string[];
  /** Mandatory 5-min oral defence gate for written_plus_oral_defence (c1_book1). */
  oralDefencePassed?: boolean;
  oralDefenceDate?: string;
  /** Optional chosen book title/author for reading_book items. */
  bookTitle?: string;
  /** Teacher exception allowing attempt 5+ after 4 failed attempts. */
  exceptionAllowed?: boolean;
  exceptionNote?: string;
  notes?: string;
}

export interface FinalExamSkillState {
  attempts: ScoreAttempt[];
  exceptionAllowed?: boolean;
  exceptionNote?: string;
}

export interface FinalExamState {
  skills: Record<SkillId, FinalExamSkillState>;
}

export interface PortfolioStudentRecord {
  id: string;
  name: string;
  studentNumber?: string;
  group?: string;
  levelId: LevelId;
  weeksOnLevel: number;
  startDate?: string;
  items: Record<string, PortfolioItemState>;
  finalExam: FinalExamState;
  createdAt: string;
  updatedAt: string;
}

export type ItemEvaluationStatus =
  | 'not_started'
  | 'in_progress'
  | 'awaiting_defence'
  | 'failed'
  | 'max_attempts'
  | 'passed';

export interface SubtestEvaluation {
  id: string;
  label: string;
  bestScore: number | null;
  attemptsUsed: number;
  passed: boolean;
  maxAttemptsReached: boolean;
}

export interface ItemEvaluation {
  itemId: string;
  passed: boolean;
  status: ItemEvaluationStatus;
  effectiveScore: number | null;
  attemptsUsed: number;
  maxAttemptsReached: boolean;
  subtests?: SubtestEvaluation[];
  requiredSubtestsPassed?: number;
  passedSubtestsCount?: number;
  oralDefenceRequired?: boolean;
  oralDefencePassed?: boolean;
  summaryText: string;
  blockingReason?: string;
}

export interface FinalExamEvaluation {
  complete: boolean;
  enteredCount: number;
  effectiveScores: SkillScores;
  average: number | null;
  minSkill: number | null;
  belowFloorSkills: SkillId[];
  passed: boolean;
  blockingReasons: string[];
}

export interface ProgressionStatus {
  levelId: LevelId;
  nextLevel: ProgressionTargetCode;
  weeksOnLevel: number;
  weeksRequirementMet: boolean;
  passedItemsCount: number;
  totalItemsCount: number;
  portfolioCompletionPct: number;
  allPortfolioItemsPassed: boolean;
  /** Gate 1: weeks >= 10 AND all portfolio items passed */
  finalExamEligible: boolean;
  finalExam: FinalExamEvaluation;
  /** Gate 3: Gate 1 AND Gate 2 passed */
  canProgress: boolean;
  blockingReasons: string[];
  itemEvaluations: Record<string, ItemEvaluation>;
}

// ---------- View 3: Self-Study Progress ----------

export type FlashcardStatus = 'new' | 'learning' | 'mastered';

export interface FlashcardMasteryEntry {
  status: FlashcardStatus;
  seenCount: number;
  correctCount: number;
  lastReviewedAt: string;
}

export interface QuizResultEntry {
  bestScorePct: number;
  lastScorePct: number;
  passed: boolean;
  attempts: number;
  lastAttemptAt: string;
}

export interface SelfStudyProgressState {
  flashcardMastery: Record<string, FlashcardMasteryEntry>;
  quizResults: Record<string, QuizResultEntry>;
  listeningCompleted: Record<string, boolean>;
}

// ---------- Root Persisted State (engels_op_niveau_state_v1) ----------

export interface AppPersistedState {
  version: typeof STATE_VERSION;
  roleMode: RoleMode;
  activePlacementTrackId: PlacementTrackId;
  selectedPortfolioStudentId: string | null;
  placementStudents: PlacementStudentRecord[];
  portfolioStudents: PortfolioStudentRecord[];
  selfStudyProgress: SelfStudyProgressState;
}

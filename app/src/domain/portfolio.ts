// Pure Digital Portfolio, Weighted Rubric, 4-Attempt Cap, Final Exam & 3-Gate Progression Engine.
// Supports all 32 portfolio items across A2 (8), B1 (7), B2 (8), and C1 (9).

import { getNextProgressionTarget } from '../data/loader';
import type {
  CurriculumLevelMeta,
  CurriculumRules,
  LevelId,
  PortfolioAssessmentType,
  PortfolioItemMeta,
  SkillId,
} from '../types/data';
import type {
  FinalExamEvaluation,
  FinalExamState,
  ItemEvaluation,
  ItemEvaluationStatus,
  PlacementStudentRecord,
  PortfolioItemState,
  PortfolioStudentRecord,
  ProgressionStatus,
  ScoreAttempt,
  SkillScores,
  SubtestEvaluation,
  SubtestState,
} from '../types/state';
import { formatPct, PLACEMENT_SKILLS, SKILL_LABELS_NL } from './placement';

const FLOAT_EPSILON = 1e-9;

function formatOptionalPct(score: number | null): string {
  return score !== null ? formatPct(score) : '—';
}

export interface SubtestBlueprint {
  id: string;
  label: string;
}

export interface AttemptAllowance {
  allowed: boolean;
  nextAttemptNumber: number;
  maxReached: boolean;
  attemptsUsed: number;
}

const RUBRIC_ASSESSMENT_TYPES = new Set<PortfolioAssessmentType>([
  'speaking_rubric',
  'speaking_writing_test',
  'dictation_and_speaking',
  'writing_rubric',
  'in_class_book_check',
  'in_class_book_test',
  'interview_rubric',
  'script_and_live_rubric',
  'written_plus_oral_defence',
]);

const SUBTEST_ASSESSMENT_TYPES = new Set<PortfolioAssessmentType>([
  'multi_test',
  'five_micro_tests',
  'two_module_tests',
  'three_module_tests',
]);

export function isRubricItem(metaItem: PortfolioItemMeta): boolean {
  return RUBRIC_ASSESSMENT_TYPES.has(metaItem.assessment_type);
}

export function isSubtestItem(metaItem: PortfolioItemMeta): boolean {
  return SUBTEST_ASSESSMENT_TYPES.has(metaItem.assessment_type);
}

/**
 * Generates canonical subtest blueprints for all multi-test, micro-test, and module-test portfolio items.
 */
export function getSubtestDefinitions(metaItem: PortfolioItemMeta): SubtestBlueprint[] {
  switch (metaItem.assessment_type) {
    case 'multi_test': {
      if (metaItem.total_tests === 3) {
        return [
          { id: 'p1', label: 'Deeltoets P1 (Units 1–5)' },
          { id: 'p2', label: 'Deeltoets P2 (Units 6–10)' },
          { id: 'p3', label: 'Deeltoets P3 (Units 11–15)' },
        ];
      }
      if (metaItem.id === 'c1_collocations') {
        return [
          { id: 'b2_foundation', label: 'Collocations B2 Foundation' },
          { id: 'c1_advanced', label: 'Collocations C1 Advanced' },
        ];
      }
      if (metaItem.id === 'c1_vocab') {
        return [
          { id: 'track_a', label: 'Academic Track A (Units 1–5)' },
          { id: 'track_b', label: 'Academic Track B (Units 6–10)' },
        ];
      }
      return [
        { id: 'm1', label: 'Module 1 (Units 1–5)' },
        { id: 'm2', label: 'Module 2 (Units 6–10)' },
      ];
    }

    case 'five_micro_tests': {
      const topics =
        metaItem.topics && metaItem.topics.length === 5
          ? metaItem.topics
          : [
              'Microtoets 1',
              'Microtoets 2',
              'Microtoets 3',
              'Microtoets 4',
              'Microtoets 5',
            ];
      return topics.map((topic, index) => ({
        id: `micro_${index + 1}`,
        label: topic,
      }));
    }

    case 'two_module_tests':
      return [
        { id: 'subtest_1', label: 'Deeltoets 1 (Units 1–5)' },
        { id: 'subtest_2', label: 'Deeltoets 2 (Units 6–10)' },
      ];

    case 'three_module_tests':
      return [
        { id: 'subtest_1', label: 'Subtest 1 (Units 1–4)' },
        { id: 'subtest_2', label: 'Subtest 2 (Units 5–9)' },
        { id: 'subtest_3', label: 'Subtest 3 (Units 10–14)' },
      ];

    default:
      return [];
  }
}

/**
 * Exact unrounded weighted score calculation (e.g., B2 Pecha Kucha 20/80, B2 Book 2 50/50).
 * Returns `null` if any required component score is missing or outside [0, 100].
 */
export function computeWeightedScore(
  weights: Record<string, number>,
  componentScores: Record<string, number>,
): number | null {
  const entries = Object.entries(weights);
  if (entries.length === 0) {
    return null;
  }

  let totalWeight = 0;
  let weightedSum = 0;

  for (const [key, pct] of entries) {
    if (typeof pct !== 'number' || !Number.isFinite(pct) || pct <= 0) {
      return null;
    }
    const rawScore = componentScores[key];
    if (typeof rawScore !== 'number' || !Number.isFinite(rawScore) || rawScore < 0 || rawScore > 100) {
      return null;
    }
    totalWeight += pct;
    weightedSum += rawScore * pct;
  }

  if (totalWeight <= 0) {
    return null;
  }

  return Number((weightedSum / totalWeight).toFixed(6));
}

export function getEffectiveAttemptScore(
  attempt: ScoreAttempt,
  weights?: Record<string, number>,
): number {
  if (weights && attempt.componentScores) {
    const computed = computeWeightedScore(weights, attempt.componentScores);
    if (computed !== null) {
      return computed;
    }
  }
  return Number(attempt.scorePct.toFixed(6));
}

function getBestAttemptScore(
  attempts: ScoreAttempt[],
  weights?: Record<string, number>,
): number | null {
  const validScores = attempts
    .map((attempt) => getEffectiveAttemptScore(attempt, weights))
    .filter((score) => Number.isFinite(score) && score >= 0 && score <= 100);
  if (validScores.length === 0) {
    return null;
  }
  return Math.max(...validScores);
}

/**
 * Enforces the 4-attempt maximum per portfolio item, subtest, or final exam skill,
 * unless a teacher has explicitly granted an exception.
 */
export function canRecordAttempt(
  attempts: ScoreAttempt[],
  exceptionAllowed = false,
  maxAttempts = 4,
): AttemptAllowance {
  const attemptsUsed = attempts.length;
  const maxReached = attemptsUsed >= maxAttempts;
  return {
    allowed: !maxReached || Boolean(exceptionAllowed),
    nextAttemptNumber: attemptsUsed + 1,
    maxReached,
    attemptsUsed,
  };
}

/**
 * Evaluates a single portfolio item faithfully across all 15 assessment_type variants and all 32 items.
 */
export function evaluatePortfolioItem(
  metaItem: PortfolioItemMeta,
  stateItem?: PortfolioItemState,
  maxAttempts = 4,
): ItemEvaluation {
  const passPct = metaItem.pass_pct ?? 70;
  const attempts = stateItem?.attempts ?? [];

  // 1. Subtest-based items (multi_test, five_micro_tests, two_module_tests, three_module_tests)
  if (isSubtestItem(metaItem)) {
    const blueprints = getSubtestDefinitions(metaItem);
    const requiredSubtestsPassed =
      metaItem.assessment_type === 'multi_test'
        ? (metaItem.required_tests_passed ?? blueprints.length)
        : blueprints.length;

    const subtestEvals: SubtestEvaluation[] = blueprints.map((bp) => {
      const subState = stateItem?.subtests?.[bp.id];
      const subAttempts = subState?.attempts ?? [];
      const bestScore = getBestAttemptScore(subAttempts);
      const passed = bestScore !== null && bestScore >= passPct - FLOAT_EPSILON;
      const maxAttemptsReached =
        !passed && subAttempts.length >= maxAttempts && !subState?.exceptionAllowed;
      return {
        id: bp.id,
        label: subState?.label || bp.label,
        bestScore,
        attemptsUsed: subAttempts.length,
        passed,
        maxAttemptsReached,
      };
    });

    const passedSubtestsCount = subtestEvals.filter((s) => s.passed).length;
    const totalAttemptsUsed = subtestEvals.reduce((sum, s) => sum + s.attemptsUsed, 0);
    const passed = passedSubtestsCount >= requiredSubtestsPassed;
    const anySubtestMaxReached = !passed && subtestEvals.some((s) => s.maxAttemptsReached);

    const attemptedScores = subtestEvals
      .map((s) => s.bestScore)
      .filter((score): score is number => score !== null);
    const effectiveScore =
      attemptedScores.length > 0
        ? Number(
            (
              attemptedScores.reduce((sum, score) => sum + score, 0) / attemptedScores.length
            ).toFixed(6),
          )
        : null;

    const unitsChecked = stateItem?.completedUnits?.length ?? 0;

    let status: ItemEvaluationStatus;
    if (passed) {
      status = 'passed';
    } else if (anySubtestMaxReached) {
      status = 'max_attempts';
    } else if (totalAttemptsUsed === 0 && unitsChecked === 0) {
      status = 'not_started';
    } else if (
      subtestEvals.every((s) => s.attemptsUsed > 0) &&
      passedSubtestsCount < requiredSubtestsPassed
    ) {
      status = 'failed';
    } else {
      status = 'in_progress';
    }

    const summaryText = passed
      ? `Behaald (${passedSubtestsCount}/${blueprints.length} deeltoetsen ≥${passPct}%)`
      : `${passedSubtestsCount}/${requiredSubtestsPassed} vereiste deeltoetsen behaald (van ${blueprints.length})`;

    let blockingReason: string | undefined;
    if (!passed) {
      if (anySubtestMaxReached) {
        const cappedLabels = subtestEvals
          .filter((s) => s.maxAttemptsReached)
          .map((s) => s.label)
          .join(', ');
        blockingReason = `${metaItem.title}: max. ${maxAttempts} pogingen bereikt bij ${cappedLabels} — overleg docent/SLB'er.`;
      } else {
        blockingReason = `${metaItem.title}: ${passedSubtestsCount} van ${requiredSubtestsPassed} vereiste deeltoetsen behaald (min. ${passPct}%).`;
      }
    }

    return {
      itemId: metaItem.id,
      passed,
      status,
      effectiveScore,
      attemptsUsed: totalAttemptsUsed,
      maxAttemptsReached: anySubtestMaxReached,
      subtests: subtestEvals,
      requiredSubtestsPassed,
      passedSubtestsCount,
      summaryText,
      blockingReason,
    };
  }

  // 2. C1 Book Assignment 1: Written Analysis + Mandatory 5-minute Oral Defence gate
  if (metaItem.assessment_type === 'written_plus_oral_defence') {
    const bestScore = getBestAttemptScore(attempts, metaItem.weights);
    const writtenPassed = bestScore !== null && bestScore >= passPct - FLOAT_EPSILON;
    const oralDefencePassed = stateItem?.oralDefencePassed === true;
    const passed = writtenPassed && oralDefencePassed;
    const maxAttemptsReached =
      !writtenPassed && attempts.length >= maxAttempts && !stateItem?.exceptionAllowed;

    let status: ItemEvaluationStatus;
    let summaryText: string;
    let blockingReason: string | undefined;

    if (passed) {
      status = 'passed';
      summaryText = `Behaald (${formatOptionalPct(bestScore)} + mondelinge verdediging)`;
    } else if (writtenPassed && !oralDefencePassed) {
      status = 'awaiting_defence';
      summaryText = `Verslag behaald (${formatOptionalPct(bestScore)}) — wacht op mondelinge verdediging (5 min)`;
      blockingReason = `${metaItem.title}: verplichte mondelinge verdediging (5 min) nog niet behaald.`;
    } else if (maxAttemptsReached) {
      status = 'max_attempts';
      summaryText = `Max. ${maxAttempts} pogingen bereikt (${formatOptionalPct(bestScore)})`;
      blockingReason = `${metaItem.title}: max. ${maxAttempts} pogingen bereikt — overleg docent/SLB'er.`;
    } else if (attempts.length === 0) {
      status = 'not_started';
      summaryText = `Nog niet gestart (min. ${passPct}% + mondelinge verdediging)`;
      blockingReason = `${metaItem.title}: nog niet gestart (min. ${passPct}% + mondelinge verdediging vereist).`;
    } else {
      status = 'failed';
      summaryText = `Hoogste score ${formatOptionalPct(bestScore)} (min. ${passPct}% vereist)`;
      blockingReason = `${metaItem.title}: hoogste score ${formatOptionalPct(bestScore)} (min. ${passPct}% vereist).`;
    }

    return {
      itemId: metaItem.id,
      passed,
      status,
      effectiveScore: bestScore,
      attemptsUsed: attempts.length,
      maxAttemptsReached,
      oralDefenceRequired: true,
      oralDefencePassed,
      summaryText,
      blockingReason,
    };
  }

  // 3. Unit completion (a2_skills 8 units, b1_skills 10 units)
  if (metaItem.assessment_type === 'unit_completion') {
    const requiredUnits = metaItem.required_units ?? 1;
    const completedUnitsCount = new Set(stateItem?.completedUnits ?? []).size;

    if (attempts.length > 0) {
      const bestScore = getBestAttemptScore(attempts);
      const passed = bestScore !== null && bestScore >= passPct - FLOAT_EPSILON;
      const maxAttemptsReached =
        !passed && attempts.length >= maxAttempts && !stateItem?.exceptionAllowed;

      const status: ItemEvaluationStatus = passed
        ? 'passed'
        : maxAttemptsReached
          ? 'max_attempts'
          : 'failed';

      return {
        itemId: metaItem.id,
        passed,
        status,
        effectiveScore: bestScore,
        attemptsUsed: attempts.length,
        maxAttemptsReached,
        summaryText: passed
          ? `Behaald (${formatOptionalPct(bestScore)} · ${completedUnitsCount}/${requiredUnits} units)`
          : maxAttemptsReached
            ? `Max. ${maxAttempts} pogingen bereikt — overleg docent/SLB'er`
            : `Hoogste score ${formatOptionalPct(bestScore)} (${completedUnitsCount}/${requiredUnits} units)`,
        blockingReason: passed
          ? undefined
          : maxAttemptsReached
            ? `${metaItem.title}: max. ${maxAttempts} pogingen bereikt — overleg docent/SLB'er.`
            : `${metaItem.title}: hoogste score ${formatOptionalPct(bestScore)} (min. ${passPct}% vereist).`,
      };
    }

    const passed = completedUnitsCount >= requiredUnits;
    const effectiveScore =
      completedUnitsCount > 0
        ? Math.min(100, Math.round((completedUnitsCount / requiredUnits) * 100))
        : null;
    const status: ItemEvaluationStatus = passed
      ? 'passed'
      : completedUnitsCount > 0
        ? 'in_progress'
        : 'not_started';

    return {
      itemId: metaItem.id,
      passed,
      status,
      effectiveScore,
      attemptsUsed: 0,
      maxAttemptsReached: false,
      summaryText: passed
        ? `Behaald (${completedUnitsCount}/${requiredUnits} units afgerond)`
        : `${completedUnitsCount}/${requiredUnits} units afgerond`,
      blockingReason: passed
        ? undefined
        : `${metaItem.title}: ${completedUnitsCount}/${requiredUnits} units afgerond.`,
    };
  }

  // 4. All single-score / weighted rubric / checklist_and_test items
  const bestScore = getBestAttemptScore(attempts, metaItem.weights);
  const passed = bestScore !== null && bestScore >= passPct - FLOAT_EPSILON;
  const maxAttemptsReached =
    !passed && attempts.length >= maxAttempts && !stateItem?.exceptionAllowed;

  const hasChecklistProgress =
    (stateItem?.checkedTopics?.length ?? 0) > 0 ||
    (stateItem?.completedLessons?.length ?? 0) > 0 ||
    (stateItem?.completedUnits?.length ?? 0) > 0 ||
    Boolean(stateItem?.bookTitle?.trim());

  let status: ItemEvaluationStatus;
  let summaryText: string;
  let blockingReason: string | undefined;

  if (passed) {
    status = 'passed';
    summaryText = `Behaald (${formatOptionalPct(bestScore)})`;
  } else if (maxAttemptsReached) {
    status = 'max_attempts';
    summaryText = `Max. ${maxAttempts} pogingen bereikt — overleg docent/SLB'er`;
    blockingReason = `${metaItem.title}: max. ${maxAttempts} pogingen bereikt — overleg docent/SLB'er.`;
  } else if (attempts.length === 0) {
    status = hasChecklistProgress ? 'in_progress' : 'not_started';
    summaryText = hasChecklistProgress
      ? `In uitvoering — eindtoets nog niet afgenomen (min. ${passPct}%)`
      : `Nog niet gestart (min. ${passPct}% vereist)`;
    blockingReason = `${metaItem.title}: nog geen behaalde toetsscore (min. ${passPct}% vereist).`;
  } else {
    status = 'failed';
    summaryText = `Hoogste score ${formatOptionalPct(bestScore)} (min. ${passPct}% vereist)`;
    blockingReason = `${metaItem.title}: hoogste score ${formatOptionalPct(bestScore)} (min. ${passPct}% vereist).`;
  }

  return {
    itemId: metaItem.id,
    passed,
    status,
    effectiveScore: bestScore,
    attemptsUsed: attempts.length,
    maxAttemptsReached,
    summaryText,
    blockingReason,
  };
}

/**
 * Evaluates the 4-skill Final Exam (Afsluitende Toets) with exact unrounded mean
 * and mandatory 40% minimum floor per skill (40% inclusive passes; < 40% always fails).
 */
export function evaluateFinalExam(
  finalExam: FinalExamState,
  passAvg = 70,
  minFloor = 40,
): FinalExamEvaluation {
  const effectiveScores: SkillScores = {
    reading: getBestAttemptScore(finalExam.skills.reading?.attempts ?? []),
    listening: getBestAttemptScore(finalExam.skills.listening?.attempts ?? []),
    writing: getBestAttemptScore(finalExam.skills.writing?.attempts ?? []),
    speaking: getBestAttemptScore(finalExam.skills.speaking?.attempts ?? []),
  };

  const enteredSkills = PLACEMENT_SKILLS.filter((skill) => effectiveScores[skill] !== null);
  const enteredCount = enteredSkills.length;
  const complete = enteredCount === 4;

  const belowFloorSkills: SkillId[] = enteredSkills.filter(
    (skill) => (effectiveScores[skill] as number) < minFloor - FLOAT_EPSILON,
  );

  const enteredValues = enteredSkills.map((skill) => effectiveScores[skill] as number);
  const minSkill = enteredValues.length > 0 ? Math.min(...enteredValues) : null;

  const blockingReasons: string[] = [];

  if (belowFloorSkills.length > 0) {
    const skillDetails = belowFloorSkills
      .map((skill) => `${SKILL_LABELS_NL[skill]} (${formatPct(effectiveScores[skill] as number)})`)
      .join(', ');
    blockingReasons.push(
      `Afsluitende toets gezakt: ondergrens van ${minFloor}% geschonden bij ${skillDetails}.`,
    );
  }

  if (!complete) {
    blockingReasons.push(
      `Afsluitende toets nog niet volledig ingevuld (${enteredCount}/4 vaardigheden).`,
    );
    return {
      complete: false,
      enteredCount,
      effectiveScores,
      average: null,
      minSkill,
      belowFloorSkills,
      passed: false,
      blockingReasons,
    };
  }

  const average = Number(
    (
      ((effectiveScores.reading as number) +
        (effectiveScores.listening as number) +
        (effectiveScores.writing as number) +
        (effectiveScores.speaking as number)) /
      4
    ).toFixed(6),
  );

  if (average < passAvg - FLOAT_EPSILON) {
    blockingReasons.push(
      `Gemiddelde afsluitende toets is ${formatPct(average)} (minimaal ${passAvg}% vereist).`,
    );
  }

  const passed =
    average >= passAvg - FLOAT_EPSILON &&
    minSkill !== null &&
    minSkill >= minFloor - FLOAT_EPSILON;

  return {
    complete: true,
    enteredCount: 4,
    effectiveScores,
    average,
    minSkill,
    belowFloorSkills,
    passed,
    blockingReasons,
  };
}

/**
 * Runs the full 3-Gate Progression Engine for a portfolio student:
 * - Gate 1 (`finalExamEligible`): `weeksOnLevel >= min_weeks_on_level (10)` AND all portfolio items passed.
 * - Gate 2 (`finalExam.passed`): all 4 skills entered, exact unrounded mean `>= 70%`, AND every skill `>= 40%`.
 * - Gate 3 (`canProgress`): Gate 1 AND Gate 2 passed.
 */
export function evaluateProgression(
  student: PortfolioStudentRecord,
  levelMeta: CurriculumLevelMeta,
  rules: CurriculumRules,
): ProgressionStatus {
  const itemEvaluations: Record<string, ItemEvaluation> = {};
  let passedItemsCount = 0;

  for (const metaItem of levelMeta.portfolio_items) {
    const evaluation = evaluatePortfolioItem(
      metaItem,
      student.items[metaItem.id],
      rules.max_test_attempts,
    );
    itemEvaluations[metaItem.id] = evaluation;
    if (evaluation.passed) {
      passedItemsCount += 1;
    }
  }

  const totalItemsCount = levelMeta.portfolio_items.length;
  const portfolioCompletionPct =
    totalItemsCount > 0 ? Math.round((passedItemsCount / totalItemsCount) * 100) : 0;
  const allPortfolioItemsPassed = totalItemsCount > 0 && passedItemsCount === totalItemsCount;
  const weeksRequirementMet = student.weeksOnLevel >= rules.min_weeks_on_level;
  const finalExamEligible = weeksRequirementMet && allPortfolioItemsPassed;

  const finalExam = evaluateFinalExam(
    student.finalExam,
    rules.final_test_avg_pass_pct,
    rules.final_test_min_skill_pct,
  );

  const canProgress = finalExamEligible && finalExam.passed;

  const blockingReasons: string[] = [];
  if (!weeksRequirementMet) {
    blockingReasons.push(
      `Minimaal ${rules.min_weeks_on_level} weken op huidig niveau vereist (huidig: ${student.weeksOnLevel} weken).`,
    );
  }
  for (const metaItem of levelMeta.portfolio_items) {
    const evaluation = itemEvaluations[metaItem.id];
    if (!evaluation.passed) {
      blockingReasons.push(evaluation.blockingReason ?? `${metaItem.title}: nog niet behaald.`);
    }
  }
  if (!finalExam.passed) {
    blockingReasons.push(...finalExam.blockingReasons);
  }

  return {
    levelId: levelMeta.id,
    nextLevel: getNextProgressionTarget(levelMeta.id),
    weeksOnLevel: student.weeksOnLevel,
    weeksRequirementMet,
    passedItemsCount,
    totalItemsCount,
    portfolioCompletionPct,
    allPortfolioItemsPassed,
    finalExamEligible,
    finalExam,
    canProgress,
    blockingReasons,
    itemEvaluations,
  };
}

// ---------- State Factory Helpers ----------

export function createInitialPortfolioItemState(metaItem: PortfolioItemMeta): PortfolioItemState {
  const itemState: PortfolioItemState = {
    attempts: [],
  };

  if (isSubtestItem(metaItem)) {
    const subtests: Record<string, SubtestState> = {};
    for (const bp of getSubtestDefinitions(metaItem)) {
      subtests[bp.id] = {
        id: bp.id,
        label: bp.label,
        attempts: [],
      };
    }
    itemState.subtests = subtests;
  }

  if (metaItem.required_units && metaItem.required_units > 0) {
    itemState.completedUnits = [];
  }
  if (metaItem.lessons && metaItem.lessons > 0) {
    itemState.completedLessons = [];
  }
  if (metaItem.topics && metaItem.topics.length > 0 && metaItem.assessment_type === 'checklist_and_test') {
    itemState.checkedTopics = [];
  }
  if (metaItem.assessment_type === 'written_plus_oral_defence') {
    itemState.oralDefencePassed = false;
  }

  return itemState;
}

export function createInitialPortfolioItems(
  levelMeta: CurriculumLevelMeta,
): Record<string, PortfolioItemState> {
  const items: Record<string, PortfolioItemState> = {};
  for (const metaItem of levelMeta.portfolio_items) {
    items[metaItem.id] = createInitialPortfolioItemState(metaItem);
  }
  return items;
}

export function createInitialFinalExamState(): FinalExamState {
  return {
    skills: {
      reading: { attempts: [] },
      listening: { attempts: [] },
      writing: { attempts: [] },
      speaking: { attempts: [] },
    },
  };
}

export function createPortfolioStudentRecord(
  params: {
    id?: string;
    name: string;
    studentNumber?: string;
    group?: string;
    levelId: LevelId;
    weeksOnLevel?: number;
  },
  levelMeta: CurriculumLevelMeta,
): PortfolioStudentRecord {
  const now = new Date().toISOString();
  const id =
    params.id ?? `port_${params.levelId}_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`;

  return {
    id,
    name: params.name.trim() || 'Nieuwe student',
    studentNumber: params.studentNumber?.trim() || undefined,
    group: params.group?.trim() || undefined,
    levelId: params.levelId,
    weeksOnLevel: params.weeksOnLevel ?? 0,
    startDate: now.slice(0, 10),
    items: createInitialPortfolioItems(levelMeta),
    finalExam: createInitialFinalExamState(),
    createdAt: now,
    updatedAt: now,
  };
}

export function createPortfolioStudentFromPlacement(
  placementStudent: PlacementStudentRecord,
  levelId: LevelId,
  levelMeta: CurriculumLevelMeta,
): PortfolioStudentRecord {
  return createPortfolioStudentRecord(
    {
      id: placementStudent.enrolledPortfolioId ?? `port_${placementStudent.id}`,
      name: placementStudent.name,
      studentNumber: placementStudent.studentNumber,
      group: placementStudent.group,
      levelId,
      weeksOnLevel: 0,
    },
    levelMeta,
  );
}

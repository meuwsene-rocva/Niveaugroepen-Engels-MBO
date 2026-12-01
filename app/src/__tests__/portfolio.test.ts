import { describe, expect, it } from 'vitest';
import {
  curriculumMeta,
  getFinalExamRubricOrFallback,
  getLevelMeta,
  getRubricOrFallback,
  LEVEL_ORDER,
} from '../data/loader';
import {
  canRecordAttempt,
  computeWeightedScore,
  createInitialFinalExamState,
  createInitialPortfolioItems,
  createPortfolioStudentRecord,
  evaluateFinalExam,
  evaluatePortfolioItem,
  evaluateProgression,
  getSubtestDefinitions,
  isRubricItem,
  isSubtestItem,
} from '../domain/portfolio';
import type { LevelId, PortfolioItemMeta } from '../types/data';
import type {
  FinalExamState,
  PortfolioItemState,
  PortfolioStudentRecord,
  ScoreAttempt,
} from '../types/state';

function makeAttempt(
  attemptNumber: number,
  scorePct: number,
  componentScores?: Record<string, number>,
): ScoreAttempt {
  return {
    attemptNumber,
    scorePct,
    date: '2026-10-15',
    componentScores,
  };
}

function buildPassingItemState(metaItem: PortfolioItemMeta): PortfolioItemState {
  if (isSubtestItem(metaItem)) {
    const blueprints = getSubtestDefinitions(metaItem);
    const subtests: NonNullable<PortfolioItemState['subtests']> = {};
    for (const bp of blueprints) {
      subtests[bp.id] = {
        id: bp.id,
        label: bp.label,
        attempts: [makeAttempt(1, 78)],
      };
    }
    return {
      attempts: [],
      subtests,
      completedUnits: metaItem.required_units
        ? Array.from({ length: metaItem.required_units }, (_, idx) => idx + 1)
        : undefined,
    };
  }

  if (metaItem.assessment_type === 'unit_completion') {
    const count = metaItem.required_units ?? 10;
    return {
      attempts: [],
      completedUnits: Array.from({ length: count }, (_, idx) => idx + 1),
    };
  }

  if (metaItem.assessment_type === 'written_plus_oral_defence') {
    return {
      attempts: [makeAttempt(1, 82)],
      oralDefencePassed: true,
      oralDefenceDate: '2026-11-20',
      bookTitle: 'The Picture of Dorian Gray',
    };
  }

  if (metaItem.weights) {
    const componentScores: Record<string, number> = {};
    for (const key of Object.keys(metaItem.weights)) {
      componentScores[key] = 80;
    }
    return {
      attempts: [makeAttempt(1, 80, componentScores)],
    };
  }

  return {
    attempts: [makeAttempt(1, 76)],
    checkedTopics: metaItem.topics ? [...metaItem.topics] : undefined,
    completedLessons: metaItem.lessons
      ? Array.from({ length: metaItem.lessons }, (_, idx) => idx + 1)
      : undefined,
  };
}

function makeFinalExam(scores: {
  reading?: number[];
  listening?: number[];
  writing?: number[];
  speaking?: number[];
}): FinalExamState {
  const toAttempts = (vals?: number[]) =>
    (vals ?? []).map((v, idx) => makeAttempt(idx + 1, v));
  return {
    skills: {
      reading: { attempts: toAttempts(scores.reading) },
      listening: { attempts: toAttempts(scores.listening) },
      writing: { attempts: toAttempts(scores.writing) },
      speaking: { attempts: toAttempts(scores.speaking) },
    },
  };
}

function makeFullyPassingStudent(levelId: LevelId, weeksOnLevel = 10): PortfolioStudentRecord {
  const levelMeta = getLevelMeta(levelId, curriculumMeta);
  const student = createPortfolioStudentRecord(
    { id: `test_${levelId}`, name: `Test Student ${levelId.toUpperCase()}`, levelId, weeksOnLevel },
    levelMeta,
  );
  for (const itemMeta of levelMeta.portfolio_items) {
    student.items[itemMeta.id] = buildPassingItemState(itemMeta);
  }
  student.finalExam = makeFinalExam({
    reading: [80],
    listening: [75],
    writing: [72],
    speaking: [73],
  });
  return student;
}

describe('Portfolio, Rubric Weights, Final Exam & 3-Gate Progression Engine', () => {
  describe('All 32 canonical portfolio items across A2, B1, B2 & C1', () => {
    it('covers exact counts (8 + 7 + 8 + 9 = 32) and evaluates every item cleanly from not_started to passed', () => {
      const counts = LEVEL_ORDER.map((lvl) => getLevelMeta(lvl, curriculumMeta).portfolio_items.length);
      expect(counts).toEqual([8, 7, 8, 9]);
      expect(counts.reduce((sum, n) => sum + n, 0)).toBe(32);

      for (const lvl of LEVEL_ORDER) {
        const levelMeta = getLevelMeta(lvl, curriculumMeta);
        const initialItems = createInitialPortfolioItems(levelMeta);

        for (const itemMeta of levelMeta.portfolio_items) {
          const initialEval = evaluatePortfolioItem(itemMeta, initialItems[itemMeta.id]);
          expect(initialEval.passed).toBe(false);
          expect(initialEval.status).toBe('not_started');

          const passingState = buildPassingItemState(itemMeta);
          const passingEval = evaluatePortfolioItem(itemMeta, passingState);
          expect(passingEval.passed, `${itemMeta.id} should pass`).toBe(true);
          expect(passingEval.status, `${itemMeta.id} status`).toBe('passed');

          if (isRubricItem(itemMeta)) {
            const { rubric } = getRubricOrFallback(itemMeta, levelMeta);
            const sumPoints = rubric.criteria.reduce((sum, c) => sum + c.max_points, 0);
            expect(rubric.total_points).toBe(100);
            expect(sumPoints, `Rubric sum for ${itemMeta.id}`).toBe(100);
          }
        }

        // Verify Final Exam Writing & Speaking rubrics (real or fallback) also sum to 100
        for (const skill of ['writing', 'speaking'] as const) {
          const { rubric } = getFinalExamRubricOrFallback(levelMeta, skill);
          const sumPoints = rubric.criteria.reduce((sum, c) => sum + c.max_points, 0);
          expect(sumPoints, `Final exam rubric sum for ${lvl}_${skill}`).toBe(100);
        }
      }
    });
  });

  describe('Edge Case #4 — Final Exam 40% inclusive floor & unrounded 70% average', () => {
    it('FAILS 90/90/90/35 (average 76.25% >= 70% but writing 35% violates 40% floor)', () => {
      const result = evaluateFinalExam(
        makeFinalExam({ reading: [90], listening: [90], speaking: [90], writing: [35] }),
      );

      expect(result.complete).toBe(true);
      expect(result.average).toBe(76.25);
      expect(result.minSkill).toBe(35);
      expect(result.belowFloorSkills).toEqual(['writing']);
      expect(result.passed).toBe(false);
      expect(result.blockingReasons.some((r) => r.includes('ondergrens van 40%'))).toBe(true);
    });

    it('PASSES 85/80/75/40 via compensation (average 70.0%, inclusive 40% floor)', () => {
      const result = evaluateFinalExam(
        makeFinalExam({ reading: [85], listening: [80], speaking: [75], writing: [40] }),
      );

      expect(result.complete).toBe(true);
      expect(result.average).toBe(70);
      expect(result.minSkill).toBe(40);
      expect(result.belowFloorSkills).toEqual([]);
      expect(result.passed).toBe(true);
      expect(result.blockingReasons).toEqual([]);
    });

    it('FAILS 70/70/70/69 (strictly unrounded average 69.75% < 70%)', () => {
      const result = evaluateFinalExam(
        makeFinalExam({ reading: [70], listening: [70], speaking: [70], writing: [69] }),
      );

      expect(result.complete).toBe(true);
      expect(result.average).toBe(69.75);
      expect(result.minSkill).toBe(69);
      expect(result.belowFloorSkills).toEqual([]);
      expect(result.passed).toBe(false);
      expect(result.blockingReasons.some((r) => r.includes('69,75%'))).toBe(true);
    });

    it('uses best attempt per skill and immediately flags <40% even while incomplete', () => {
      const incompleteFloor = evaluateFinalExam(
        makeFinalExam({ reading: [80], listening: [35], writing: [75] }),
      );
      expect(incompleteFloor.complete).toBe(false);
      expect(incompleteFloor.enteredCount).toBe(3);
      expect(incompleteFloor.belowFloorSkills).toEqual(['listening']);
      expect(incompleteFloor.passed).toBe(false);

      // Retaking writing from 35 -> 60 clears floor and passes
      const retaken = evaluateFinalExam(
        makeFinalExam({ reading: [80], listening: [75], speaking: [70], writing: [35, 60] }),
      );
      expect(retaken.effectiveScores.writing).toBe(60);
      expect(retaken.average).toBe(71.25);
      expect(retaken.passed).toBe(true);
    });

    it('never displays 70% or 40% in Final Exam blocking reasons for 69.995% average or 39.995% floor violation (DEF-03)', () => {
      const sub70 = evaluateFinalExam(
        makeFinalExam({ reading: [70], listening: [70], writing: [70], speaking: [69.98] }),
      );
      expect(sub70.passed).toBe(false);
      expect(sub70.average).toBe(69.995);
      expect(sub70.blockingReasons[0]).toContain('69,995%');
      expect(sub70.blockingReasons[0]).not.toContain('is 70%');

      const sub40 = evaluateFinalExam(
        makeFinalExam({ reading: [100], listening: [100], speaking: [100], writing: [39.995] }),
      );
      expect(sub40.passed).toBe(false);
      expect(sub40.belowFloorSkills).toEqual(['writing']);
      expect(sub40.blockingReasons[0]).toContain('39,995%');
      expect(sub40.blockingReasons[0]).not.toContain('(40%)');
    });
  });

  describe('Edge Case #5 — Hard 10-week progression gate without locking score entry', () => {
    it('blocks Gate 1 & Gate 3 at weeks = 9 and unlocks at weeks = 10', () => {
      const b1Meta = getLevelMeta('b1', curriculumMeta);
      const studentWeek9 = makeFullyPassingStudent('b1', 9);
      const eval9 = evaluateProgression(studentWeek9, b1Meta, curriculumMeta.rules);

      expect(eval9.allPortfolioItemsPassed).toBe(true);
      expect(eval9.finalExam.passed).toBe(true);
      expect(eval9.weeksRequirementMet).toBe(false);
      expect(eval9.finalExamEligible).toBe(false);
      expect(eval9.canProgress).toBe(false);
      expect(eval9.blockingReasons.some((r) => r.includes('10 weken') && r.includes('9 weken'))).toBe(
        true,
      );

      const studentWeek10 = { ...studentWeek9, weeksOnLevel: 10 };
      const eval10 = evaluateProgression(studentWeek10, b1Meta, curriculumMeta.rules);

      expect(eval10.weeksRequirementMet).toBe(true);
      expect(eval10.finalExamEligible).toBe(true);
      expect(eval10.canProgress).toBe(true);
      expect(eval10.blockingReasons).toEqual([]);
    });

    it('allows recording and passing vocabulary tests at week 8', () => {
      const b1Meta = getLevelMeta('b1', curriculumMeta);
      const student = createPortfolioStudentRecord(
        { name: 'Week 8 Vocab', levelId: 'b1', weeksOnLevel: 8 },
        b1Meta,
      );
      student.items.b1_vocab.subtests!.p1.attempts = [makeAttempt(1, 78)];
      student.items.b1_vocab.subtests!.p2.attempts = [makeAttempt(1, 74)];

      const prog = evaluateProgression(student, b1Meta, curriculumMeta.rules);
      expect(prog.itemEvaluations.b1_vocab.passed).toBe(true);
      expect(prog.weeksRequirementMet).toBe(false);
      expect(prog.finalExamEligible).toBe(false);
    });
  });

  describe('Edge Case #6 — Subtest rules (2-of-3 vs 2-of-2, 5-of-5 micro-tests, 2/2 & 3/3 ERK)', () => {
    it('passes A2/B1 2-of-3 vocab on 75 / 62 / 78 and fails on 75 / 62 / 69', () => {
      const b1Vocab = getLevelMeta('b1', curriculumMeta).portfolio_items.find(
        (i) => i.id === 'b1_vocab',
      )!;
      const a2Vocab = getLevelMeta('a2', curriculumMeta).portfolio_items.find(
        (i) => i.id === 'a2_vocab',
      )!;

      for (const meta of [a2Vocab, b1Vocab]) {
        const passEval = evaluatePortfolioItem(meta, {
          attempts: [],
          subtests: {
            p1: { id: 'p1', label: 'P1', attempts: [makeAttempt(1, 75)] },
            p2: { id: 'p2', label: 'P2', attempts: [makeAttempt(1, 62)] },
            p3: { id: 'p3', label: 'P3', attempts: [makeAttempt(1, 78)] },
          },
        });
        expect(passEval.passed).toBe(true);
        expect(passEval.passedSubtestsCount).toBe(2);
        expect(passEval.requiredSubtestsPassed).toBe(2);

        const failEval = evaluatePortfolioItem(meta, {
          attempts: [],
          subtests: {
            p1: { id: 'p1', label: 'P1', attempts: [makeAttempt(1, 75)] },
            p2: { id: 'p2', label: 'P2', attempts: [makeAttempt(1, 62)] },
            p3: { id: 'p3', label: 'P3', attempts: [makeAttempt(1, 69)] },
          },
        });
        expect(failEval.passed).toBe(false);
        expect(failEval.status).toBe('failed');
      }
    });

    it('enforces strict 2-of-2 on B2 vocab, C1 vocab & C1 collocations (fails on 80 / 65)', () => {
      const b2Vocab = getLevelMeta('b2', curriculumMeta).portfolio_items.find(
        (i) => i.id === 'b2_vocab',
      )!;
      const c1Vocab = getLevelMeta('c1', curriculumMeta).portfolio_items.find(
        (i) => i.id === 'c1_vocab',
      )!;
      const c1Colloc = getLevelMeta('c1', curriculumMeta).portfolio_items.find(
        (i) => i.id === 'c1_collocations',
      )!;

      for (const meta of [b2Vocab, c1Vocab, c1Colloc]) {
        const [first, second] = getSubtestDefinitions(meta);
        const failEval = evaluatePortfolioItem(meta, {
          attempts: [],
          subtests: {
            [first.id]: { id: first.id, label: first.label, attempts: [makeAttempt(1, 80)] },
            [second.id]: { id: second.id, label: second.label, attempts: [makeAttempt(1, 65)] },
          },
        });
        expect(failEval.passed, `${meta.id} should fail on 80/65`).toBe(false);

        const passEval = evaluatePortfolioItem(meta, {
          attempts: [],
          subtests: {
            [first.id]: { id: first.id, label: first.label, attempts: [makeAttempt(1, 80)] },
            [second.id]: { id: second.id, label: second.label, attempts: [makeAttempt(1, 70)] },
          },
        });
        expect(passEval.passed, `${meta.id} should pass on 80/70`).toBe(true);
      }
    });

    it('enforces strict 5-of-5 on B2 grammar_p2 micro-tests (fails on 4/5 + 68%)', () => {
      const b2Micro = getLevelMeta('b2', curriculumMeta).portfolio_items.find(
        (i) => i.id === 'b2_grammar_p2',
      )!;
      const defs = getSubtestDefinitions(b2Micro);
      expect(defs).toHaveLength(5);

      const fourOfFive = evaluatePortfolioItem(b2Micro, {
        attempts: [],
        subtests: {
          micro_1: { id: 'micro_1', label: defs[0].label, attempts: [makeAttempt(1, 80)] },
          micro_2: { id: 'micro_2', label: defs[1].label, attempts: [makeAttempt(1, 75)] },
          micro_3: { id: 'micro_3', label: defs[2].label, attempts: [makeAttempt(1, 72)] },
          micro_4: { id: 'micro_4', label: defs[3].label, attempts: [makeAttempt(1, 70)] },
          micro_5: { id: 'micro_5', label: defs[4].label, attempts: [makeAttempt(1, 68)] },
        },
      });
      expect(fourOfFive.passed).toBe(false);
      expect(fourOfFive.passedSubtestsCount).toBe(4);
      expect(fourOfFive.requiredSubtestsPassed).toBe(5);

      const fiveOfFive = evaluatePortfolioItem(b2Micro, {
        attempts: [],
        subtests: {
          micro_1: { id: 'micro_1', label: defs[0].label, attempts: [makeAttempt(1, 80)] },
          micro_2: { id: 'micro_2', label: defs[1].label, attempts: [makeAttempt(1, 75)] },
          micro_3: { id: 'micro_3', label: defs[2].label, attempts: [makeAttempt(1, 72)] },
          micro_4: { id: 'micro_4', label: defs[3].label, attempts: [makeAttempt(1, 70)] },
          micro_5: { id: 'micro_5', label: defs[4].label, attempts: [makeAttempt(1, 68), makeAttempt(2, 71)] },
        },
      });
      expect(fiveOfFive.passed).toBe(true);
    });

    it('enforces B2 2/2 and C1 3/3 ERK module subtests', () => {
      const b2Skills = getLevelMeta('b2', curriculumMeta).portfolio_items.find(
        (i) => i.id === 'b2_skills',
      )!;
      expect(
        evaluatePortfolioItem(b2Skills, {
          attempts: [],
          subtests: {
            subtest_1: { id: 'subtest_1', label: 'S1', attempts: [makeAttempt(1, 80)] },
            subtest_2: { id: 'subtest_2', label: 'S2', attempts: [makeAttempt(1, 69)] },
          },
        }).passed,
      ).toBe(false);
      expect(
        evaluatePortfolioItem(b2Skills, {
          attempts: [],
          subtests: {
            subtest_1: { id: 'subtest_1', label: 'S1', attempts: [makeAttempt(1, 80)] },
            subtest_2: { id: 'subtest_2', label: 'S2', attempts: [makeAttempt(1, 70)] },
          },
        }).passed,
      ).toBe(true);

      const c1Skills = getLevelMeta('c1', curriculumMeta).portfolio_items.find(
        (i) => i.id === 'c1_skills',
      )!;
      expect(
        evaluatePortfolioItem(c1Skills, {
          attempts: [],
          subtests: {
            subtest_1: { id: 'subtest_1', label: 'S1', attempts: [makeAttempt(1, 76)] },
            subtest_2: { id: 'subtest_2', label: 'S2', attempts: [makeAttempt(1, 74)] },
            subtest_3: { id: 'subtest_3', label: 'S3', attempts: [makeAttempt(1, 69.5)] },
          },
        }).passed,
      ).toBe(false);
      expect(
        evaluatePortfolioItem(c1Skills, {
          attempts: [],
          subtests: {
            subtest_1: { id: 'subtest_1', label: 'S1', attempts: [makeAttempt(1, 76)] },
            subtest_2: { id: 'subtest_2', label: 'S2', attempts: [makeAttempt(1, 74)] },
            subtest_3: { id: 'subtest_3', label: 'S3', attempts: [makeAttempt(1, 70)] },
          },
        }).passed,
      ).toBe(true);
    });
  });

  describe('Edge Case #7 — Weighted component rubrics (b2_pechakucha 20/80 & b2_book2 50/50)', () => {
    it('evaluates b2_pechakucha 20/80: 100 script + 60 live -> 68% FAIL; 50 script + 75 live -> 70% PASS', () => {
      const pkMeta = getLevelMeta('b2', curriculumMeta).portfolio_items.find(
        (i) => i.id === 'b2_pechakucha',
      )!;
      expect(pkMeta.weights).toEqual({ preparation_script_pct: 20, live_execution_pct: 80 });

      expect(
        computeWeightedScore(pkMeta.weights!, {
          preparation_script_pct: 100,
          live_execution_pct: 60,
        }),
      ).toBe(68);

      const failEval = evaluatePortfolioItem(pkMeta, {
        attempts: [
          makeAttempt(1, 99, { preparation_script_pct: 100, live_execution_pct: 60 }),
        ],
      });
      expect(failEval.effectiveScore).toBe(68);
      expect(failEval.passed).toBe(false);

      const passEval = evaluatePortfolioItem(pkMeta, {
        attempts: [
          makeAttempt(1, 70, { preparation_script_pct: 50, live_execution_pct: 75 }),
        ],
      });
      expect(passEval.effectiveScore).toBe(70);
      expect(passEval.passed).toBe(true);
    });

    it('evaluates b2_book2 50/50: 80 prep + 60 live -> 70% PASS; invalid component returns null', () => {
      const book2Meta = getLevelMeta('b2', curriculumMeta).portfolio_items.find(
        (i) => i.id === 'b2_book2',
      )!;
      expect(book2Meta.weights).toEqual({
        preparation_questions_pct: 50,
        live_interview_pct: 50,
      });

      const passEval = evaluatePortfolioItem(book2Meta, {
        attempts: [
          makeAttempt(1, 0, { preparation_questions_pct: 80, live_interview_pct: 60 }),
        ],
      });
      expect(passEval.effectiveScore).toBe(70);
      expect(passEval.passed).toBe(true);

      expect(
        computeWeightedScore(book2Meta.weights!, {
          preparation_questions_pct: 105,
          live_interview_pct: 60,
        }),
      ).toBeNull();
    });
  });

  describe('Edge Case #8 — C1 Book 1 mandatory 5-minute oral defence gate', () => {
    it('blocks c1_book1 at 82% written until oralDefencePassed === true', () => {
      const c1Book1 = getLevelMeta('c1', curriculumMeta).portfolio_items.find(
        (i) => i.id === 'c1_book1',
      )!;

      const blocked = evaluatePortfolioItem(c1Book1, {
        attempts: [makeAttempt(1, 82)],
        oralDefencePassed: false,
      });
      expect(blocked.passed).toBe(false);
      expect(blocked.status).toBe('awaiting_defence');
      expect(blocked.effectiveScore).toBe(82);
      expect(blocked.oralDefenceRequired).toBe(true);
      expect(blocked.oralDefencePassed).toBe(false);
      expect(blocked.blockingReason).toContain('mondelinge verdediging');

      const passed = evaluatePortfolioItem(c1Book1, {
        attempts: [makeAttempt(1, 82)],
        oralDefencePassed: true,
      });
      expect(passed.passed).toBe(true);
      expect(passed.status).toBe('passed');

      // Oral defence alone without >=70% written still fails
      const failedWritten = evaluatePortfolioItem(c1Book1, {
        attempts: [makeAttempt(1, 68)],
        oralDefencePassed: true,
      });
      expect(failedWritten.passed).toBe(false);
      expect(failedWritten.status).toBe('failed');
    });
  });

  describe('Edge Case #9 — 4-Attempt cap & teacher exception override', () => {
    it('blocks attempt 5 after 4 failed attempts and unlocks attempt 5 with teacher exception', () => {
      const b1Writing = getLevelMeta('b1', curriculumMeta).portfolio_items.find(
        (i) => i.id === 'b1_informal_writing',
      )!;
      const fourFails = [
        makeAttempt(1, 52),
        makeAttempt(2, 60),
        makeAttempt(3, 64),
        makeAttempt(4, 68),
      ];

      expect(canRecordAttempt(fourFails, false, 4)).toEqual({
        allowed: false,
        nextAttemptNumber: 5,
        maxReached: true,
        attemptsUsed: 4,
      });

      const cappedEval = evaluatePortfolioItem(b1Writing, {
        attempts: fourFails,
        exceptionAllowed: false,
      });
      expect(cappedEval.passed).toBe(false);
      expect(cappedEval.status).toBe('max_attempts');
      expect(cappedEval.maxAttemptsReached).toBe(true);

      // Grant teacher exception -> attempt 5 allowed
      expect(canRecordAttempt(fourFails, true, 4)).toEqual({
        allowed: true,
        nextAttemptNumber: 5,
        maxReached: true,
        attemptsUsed: 4,
      });

      const unlockedFailEval = evaluatePortfolioItem(b1Writing, {
        attempts: fourFails,
        exceptionAllowed: true,
      });
      expect(unlockedFailEval.maxAttemptsReached).toBe(false);
      expect(unlockedFailEval.status).toBe('failed');

      const attempt5Pass = evaluatePortfolioItem(b1Writing, {
        attempts: [...fourFails, makeAttempt(5, 74)],
        exceptionAllowed: true,
      });
      expect(attempt5Pass.passed).toBe(true);
      expect(attempt5Pass.status).toBe('passed');
    });

    it('also enforces 4-attempt cap on subtest items', () => {
      const b2Micro = getLevelMeta('b2', curriculumMeta).portfolio_items.find(
        (i) => i.id === 'b2_grammar_p2',
      )!;
      const cappedSubtestEval = evaluatePortfolioItem(b2Micro, {
        attempts: [],
        subtests: {
          micro_1: {
            id: 'micro_1',
            label: 'Affixes',
            attempts: [
              makeAttempt(1, 55),
              makeAttempt(2, 60),
              makeAttempt(3, 62),
              makeAttempt(4, 67),
            ],
          },
        },
      });
      expect(cappedSubtestEval.status).toBe('max_attempts');
      expect(cappedSubtestEval.maxAttemptsReached).toBe(true);
    });

    it('renders "—" instead of "0%" when attempts contain only out-of-range scores such as [150] (DEF-05)', () => {
      const b1Spelling = getLevelMeta('b1', curriculumMeta).portfolio_items.find(
        (i) => i.id === 'b1_spelling',
      )!;
      const b1Skills = getLevelMeta('b1', curriculumMeta).portfolio_items.find(
        (i) => i.id === 'b1_skills',
      )!;
      const c1Book1 = getLevelMeta('c1', curriculumMeta).portfolio_items.find(
        (i) => i.id === 'c1_book1',
      )!;

      for (const meta of [b1Spelling, b1Skills, c1Book1]) {
        const evaluated = evaluatePortfolioItem(meta, {
          attempts: [makeAttempt(1, 150)],
        });
        expect(evaluated.passed, `${meta.id} should not pass on out-of-range score`).toBe(false);
        expect(evaluated.effectiveScore).toBeNull();
        expect(evaluated.summaryText).toContain('—');
        expect(evaluated.summaryText).not.toMatch(/\b0%/);
        expect(evaluated.blockingReason).toContain('—');
        expect(evaluated.blockingReason).not.toMatch(/\b0%/);
      }
    });
  });

  describe('Full Doorstroom progression across A2→B1, B1→B2, B2→C1 & C1→C2', () => {
    it.each([
      ['a2', 'B1'],
      ['b1', 'B2'],
      ['b2', 'C1'],
      ['c1', 'C2'],
    ] as const)(
      'evaluates full 3-gate progression for %s → %s',
      (levelId, expectedNext) => {
        const levelMeta = getLevelMeta(levelId, curriculumMeta);
        const passingStudent = makeFullyPassingStudent(levelId, 10);
        const result = evaluateProgression(passingStudent, levelMeta, curriculumMeta.rules);

        expect(result.levelId).toBe(levelId);
        expect(result.nextLevel).toBe(expectedNext);
        expect(result.weeksRequirementMet).toBe(true);
        expect(result.allPortfolioItemsPassed).toBe(true);
        expect(result.portfolioCompletionPct).toBe(100);
        expect(result.finalExamEligible).toBe(true);
        expect(result.finalExam.passed).toBe(true);
        expect(result.canProgress).toBe(true);
        expect(result.blockingReasons).toEqual([]);

        // Removing final exam leaves Gate 1 eligible but blocks Gate 3
        const awaitingFinal = {
          ...passingStudent,
          finalExam: createInitialFinalExamState(),
        };
        const gate1Only = evaluateProgression(awaitingFinal, levelMeta, curriculumMeta.rules);
        expect(gate1Only.finalExamEligible).toBe(true);
        expect(gate1Only.finalExam.passed).toBe(false);
        expect(gate1Only.canProgress).toBe(false);
      },
    );
  });
});

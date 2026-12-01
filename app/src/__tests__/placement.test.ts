import { describe, expect, it } from 'vitest';
import {
  calculatePlacement,
  cefrToLevelId,
  formatPct,
  getEffectivePlacementLevel,
  summarizeGroupDistribution,
  validateSkillScore,
  validateSkillScores,
} from '../domain/placement';
import type { PlacementStudentRecord, SkillScores } from '../types/state';

function makeStudent(
  id: string,
  trackId: 'regulier_b1' | 'hoog_b2',
  scores: SkillScores,
  overrideLevel: PlacementStudentRecord['overrideLevel'] = null,
): PlacementStudentRecord {
  return {
    id,
    name: `Student ${id}`,
    trackId,
    scores,
    overrideLevel,
    overrideNote: '',
    enrolledPortfolioId: null,
    createdAt: '2026-09-01T09:00:00.000Z',
    updatedAt: '2026-09-01T09:00:00.000Z',
  };
}

describe('Placement Domain Engine (Niveaumeting 50%/70% Rules)', () => {
  describe('Edge Case #1 — Strict unrounded 50% and 70% thresholds & borderline warnings', () => {
    it('keeps B1 (never rounds 69.75% up to 70%) and flags borderline on regulier_b1', () => {
      const result = calculatePlacement('regulier_b1', {
        reading: 70,
        listening: 70,
        writing: 69,
        speaking: 70,
      });

      expect(result.complete).toBe(true);
      expect(result.enteredCount).toBe(4);
      expect(result.average).toBe(69.75);
      expect(result.recommendedLevel).toBe('B1');
      expect(result.outcome).toBe('keep');
      expect(result.warnings).toContain('borderline');
      expect(result.warningMessages.some((m) => m.includes('69,75%'))).toBe(true);
      expect(formatPct(result.average!)).toBe('69,75%');
    });

    it('demotes to A2 at 49.75% (never rounds up to 50%) and flags borderline on regulier_b1', () => {
      const result = calculatePlacement('regulier_b1', {
        reading: 50,
        listening: 50,
        writing: 49,
        speaking: 50,
      });

      expect(result.complete).toBe(true);
      expect(result.average).toBe(49.75);
      expect(result.recommendedLevel).toBe('A2');
      expect(result.outcome).toBe('demote');
      expect(result.warnings).toContain('borderline');
      expect(result.warningMessages.some((m) => m.includes('50%'))).toBe(true);
    });

    it('promotes to B2 at exactly 70.0% without borderline warning on regulier_b1', () => {
      const result = calculatePlacement('regulier_b1', {
        reading: 70,
        listening: 70,
        writing: 70,
        speaking: 70,
      });

      expect(result.average).toBe(70);
      expect(result.recommendedLevel).toBe('B2');
      expect(result.outcome).toBe('promote');
      expect(result.warnings).not.toContain('borderline');
    });

    it('keeps B1 at exactly 50.0% without borderline warning on regulier_b1', () => {
      const result = calculatePlacement('regulier_b1', {
        reading: 50,
        listening: 50,
        writing: 50,
        speaking: 50,
      });

      expect(result.average).toBe(50);
      expect(result.recommendedLevel).toBe('B1');
      expect(result.outcome).toBe('keep');
      expect(result.warnings).not.toContain('borderline');
    });

    it('triggers borderline inclusively at 48.0% and 68.0%, and does not trigger at 47.75% or 67.75%', () => {
      expect(
        calculatePlacement('regulier_b1', {
          reading: 48,
          listening: 48,
          writing: 48,
          speaking: 48,
        }).warnings,
      ).toContain('borderline');

      expect(
        calculatePlacement('regulier_b1', {
          reading: 48,
          listening: 48,
          writing: 48,
          speaking: 47,
        }).warnings,
      ).not.toContain('borderline');

      expect(
        calculatePlacement('regulier_b1', {
          reading: 68,
          listening: 68,
          writing: 68,
          speaking: 68,
        }).warnings,
      ).toContain('borderline');

      expect(
        calculatePlacement('regulier_b1', {
          reading: 68,
          listening: 68,
          writing: 68,
          speaking: 67,
        }).warnings,
      ).not.toContain('borderline');
    });

    it('maps all 3 bands accurately on hoog_b2 (B1 / B2 / C1)', () => {
      const demote = calculatePlacement('hoog_b2', {
        reading: 50,
        listening: 50,
        writing: 49,
        speaking: 50,
      });
      expect(demote.average).toBe(49.75);
      expect(demote.recommendedLevel).toBe('B1');
      expect(demote.outcome).toBe('demote');
      expect(demote.warnings).toContain('borderline');

      const keepLow = calculatePlacement('hoog_b2', {
        reading: 50,
        listening: 50,
        writing: 50,
        speaking: 50,
      });
      expect(keepLow.recommendedLevel).toBe('B2');
      expect(keepLow.outcome).toBe('keep');
      expect(keepLow.warnings).not.toContain('borderline');

      const keepHigh = calculatePlacement('hoog_b2', {
        reading: 70,
        listening: 70,
        writing: 69,
        speaking: 70,
      });
      expect(keepHigh.average).toBe(69.75);
      expect(keepHigh.recommendedLevel).toBe('B2');
      expect(keepHigh.outcome).toBe('keep');
      expect(keepHigh.warnings).toContain('borderline');

      const promote = calculatePlacement('hoog_b2', {
        reading: 70,
        listening: 70,
        writing: 70,
        speaking: 70,
      });
      expect(promote.average).toBe(70);
      expect(promote.recommendedLevel).toBe('C1');
      expect(promote.outcome).toBe('promote');
      expect(promote.warnings).not.toContain('borderline');
    });
  });

  describe('Edge Case #2 — Skewed profile detection', () => {
    it('flags skewed_profile on 85/80/30/45 (spread 55 and writing < 40)', () => {
      const result = calculatePlacement('regulier_b1', {
        reading: 85,
        listening: 80,
        writing: 30,
        speaking: 45,
      });

      expect(result.average).toBe(60);
      expect(result.recommendedLevel).toBe('B1');
      expect(result.warnings).toContain('skewed_profile');
      expect(result.warningMessages.some((m) => m.includes('Schrijven'))).toBe(true);
    });

    it('flags skewed_profile when a productive skill is < 40 even if spread < 30 (and max >= 50)', () => {
      const weakWriting = calculatePlacement('regulier_b1', {
        reading: 55,
        listening: 55,
        writing: 35,
        speaking: 55,
      });
      expect(weakWriting.warnings).toContain('skewed_profile');

      const weakSpeaking = calculatePlacement('regulier_b1', {
        reading: 58,
        listening: 54,
        writing: 52,
        speaking: 38,
      });
      expect(weakSpeaking.warnings).toContain('skewed_profile');
      expect(weakSpeaking.warningMessages.some((m) => m.includes('Spreken'))).toBe(true);
    });

    it('flags skewed_profile when spread is exactly 30 with all skills >= 40', () => {
      const spread30 = calculatePlacement('regulier_b1', {
        reading: 80,
        listening: 65,
        writing: 50,
        speaking: 65,
      });
      expect(spread30.warnings).toContain('skewed_profile');

      const spread29 = calculatePlacement('regulier_b1', {
        reading: 79,
        listening: 65,
        writing: 50,
        speaking: 65,
      });
      expect(spread29.warnings).not.toContain('skewed_profile');
    });

    it('does NOT flag skewed_profile on uniformly weak 30/30/30/30 or balanced 65/65/60/60', () => {
      const uniformlyWeak = calculatePlacement('regulier_b1', {
        reading: 30,
        listening: 30,
        writing: 30,
        speaking: 30,
      });
      expect(uniformlyWeak.recommendedLevel).toBe('A2');
      expect(uniformlyWeak.warnings).not.toContain('skewed_profile');

      const balanced = calculatePlacement('regulier_b1', {
        reading: 65,
        listening: 65,
        writing: 60,
        speaking: 60,
      });
      expect(balanced.recommendedLevel).toBe('B1');
      expect(balanced.warnings).toEqual([]);
    });
  });

  describe('Edge Case #3 — Incomplete scores & invalid bounds', () => {
    it('keeps 2/4 scores strictly incomplete and NEVER coerces null to 0%', () => {
      const result = calculatePlacement('regulier_b1', {
        reading: 80,
        listening: 70,
        writing: null,
        speaking: null,
      });

      expect(result.complete).toBe(false);
      expect(result.enteredCount).toBe(2);
      expect(result.average).toBeNull();
      expect(result.recommendedLevel).toBeNull();
      expect(result.outcome).toBeNull();
      expect(result.warnings).toEqual([]);
    });

    it('accepts boundary values 0 and 100 and rejects <0, >100, NaN, and Infinity', () => {
      expect(validateSkillScore(null).valid).toBe(true);
      expect(validateSkillScore(0).valid).toBe(true);
      expect(validateSkillScore(100).valid).toBe(true);
      expect(validateSkillScore(72.5).valid).toBe(true);

      expect(validateSkillScore(-0.1).valid).toBe(false);
      expect(validateSkillScore(100.1).valid).toBe(false);
      expect(validateSkillScore(Number.NaN).valid).toBe(false);
      expect(validateSkillScore(Number.POSITIVE_INFINITY).valid).toBe(false);

      const scoreErrors = validateSkillScores({
        reading: -5,
        listening: 105,
        writing: Number.NaN,
        speaking: 75,
      });
      expect(scoreErrors.reading).not.toBeNull();
      expect(scoreErrors.listening).not.toBeNull();
      expect(scoreErrors.writing).not.toBeNull();
      expect(scoreErrors.speaking).toBeNull();

      // Out-of-range scores must NOT produce a placement recommendation
      const invalidCalc = calculatePlacement('regulier_b1', {
        reading: 105,
        listening: 80,
        writing: 75,
        speaking: 70,
      });
      expect(invalidCalc.complete).toBe(false);
      expect(invalidCalc.enteredCount).toBe(3);
      expect(invalidCalc.average).toBeNull();
      expect(invalidCalc.recommendedLevel).toBeNull();

      // Valid 0/0/0/0 is complete and demotes to A2
      const zeroCalc = calculatePlacement('regulier_b1', {
        reading: 0,
        listening: 0,
        writing: 0,
        speaking: 0,
      });
      expect(zeroCalc.complete).toBe(true);
      expect(zeroCalc.average).toBe(0);
      expect(zeroCalc.recommendedLevel).toBe('A2');
    });
  });

  describe('Overrides, distribution summary & helpers', () => {
    it('gives manual teacher override precedence over calculated or incomplete placement', () => {
      const autoStudent = makeStudent('1', 'regulier_b1', {
        reading: 70,
        listening: 70,
        writing: 69,
        speaking: 70,
      });
      expect(getEffectivePlacementLevel(autoStudent)).toBe('B1');

      const overridden = makeStudent(
        '2',
        'regulier_b1',
        { reading: 70, listening: 70, writing: 69, speaking: 70 },
        'B2',
      );
      expect(getEffectivePlacementLevel(overridden)).toBe('B2');

      const overriddenIncomplete = makeStudent(
        '3',
        'regulier_b1',
        { reading: 60, listening: null, writing: null, speaking: null },
        'A2',
      );
      expect(getEffectivePlacementLevel(overriddenIncomplete)).toBe('A2');
    });

    it('summarizes CEFR group distribution across both tracks, overrides, and incomplete rows', () => {
      const students: PlacementStudentRecord[] = [
        makeStudent('a2', 'regulier_b1', { reading: 40, listening: 45, writing: 42, speaking: 48 }),
        makeStudent('b1', 'regulier_b1', { reading: 65, listening: 60, writing: 62, speaking: 63 }),
        makeStudent('b2_auto', 'regulier_b1', { reading: 75, listening: 75, writing: 72, speaking: 78 }),
        makeStudent(
          'b2_override',
          'regulier_b1',
          { reading: 69, listening: 70, writing: 70, speaking: 70 },
          'B2',
        ),
        makeStudent('c1', 'hoog_b2', { reading: 75, listening: 80, writing: 72, speaking: 74 }),
        makeStudent('inc', 'regulier_b1', { reading: 70, listening: null, writing: null, speaking: null }),
      ];

      expect(summarizeGroupDistribution(students)).toEqual({
        A2: 1,
        B1: 1,
        B2: 2,
        C1: 1,
        incomplete: 1,
        total: 6,
      });
    });

    it('maps CEFR codes to level IDs and formats Dutch percentages cleanly', () => {
      expect(cefrToLevelId('A2')).toBe('a2');
      expect(cefrToLevelId('B1')).toBe('b1');
      expect(cefrToLevelId('B2')).toBe('b2');
      expect(cefrToLevelId('C1')).toBe('c1');

      expect(formatPct(70)).toBe('70%');
      expect(formatPct(50)).toBe('50%');
      expect(formatPct(40)).toBe('40%');
      expect(formatPct(69.75)).toBe('69,75%');
      expect(formatPct(72.5)).toBe('72,5%');
    });

    it('never rounds strictly sub-threshold values up to 40%, 50%, or 70% in formatPct or borderline prose (DEF-03)', () => {
      expect(formatPct(69.995)).toBe('69,995%');
      expect(formatPct(49.995)).toBe('49,995%');
      expect(formatPct(39.995)).toBe('39,995%');
      expect(formatPct(69.99999)).toBe('69,9999%');
      expect(formatPct(49.99999)).toBe('49,9999%');
      expect(formatPct(39.99999)).toBe('39,9999%');

      const near70 = calculatePlacement('regulier_b1', {
        reading: 70,
        listening: 70,
        writing: 70,
        speaking: 69.98,
      });
      expect(near70.average).toBe(69.995);
      expect(near70.outcome).toBe('keep');
      expect(near70.recommendedLevel).toBe('B1');
      expect(near70.warnings).toContain('borderline');
      expect(near70.warningMessages[0]).toContain('Grensgeval (69,995%)');
      expect(near70.warningMessages[0]).not.toContain('Grensgeval (70%)');

      const near50 = calculatePlacement('regulier_b1', {
        reading: 50,
        listening: 50,
        writing: 50,
        speaking: 49.98,
      });
      expect(near50.average).toBe(49.995);
      expect(near50.outcome).toBe('demote');
      expect(near50.recommendedLevel).toBe('A2');
      expect(near50.warningMessages[0]).toContain('Grensgeval (49,995%)');
      expect(near50.warningMessages[0]).not.toContain('Grensgeval (50%)');
    });
  });
});

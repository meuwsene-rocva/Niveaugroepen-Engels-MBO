// Pure Niveaumeting (Placement) calculation & validation engine.
// Implements the exact unrounded 50% / 70% placement rules for Track Regulier B1 and Track Hoog/Tweetalig B2.

import { cefrToLevelId } from '../data/loader';
import type { CefrCode, PlacementTrackId, SkillId } from '../types/data';
import type {
  PlacementGroupDistribution,
  PlacementResult,
  PlacementStudentRecord,
  PlacementWarning,
  SkillScores,
} from '../types/state';

export { cefrToLevelId };

export const PLACEMENT_SKILLS: readonly SkillId[] = [
  'reading',
  'listening',
  'writing',
  'speaking',
] as const;

export const SKILL_LABELS_NL: Record<SkillId, string> = {
  reading: 'Lezen',
  listening: 'Luisteren',
  writing: 'Schrijven',
  speaking: 'Spreken',
};

const TRACK_OUTCOMES: Record<
  PlacementTrackId,
  { promote: CefrCode; keep: CefrCode; demote: CefrCode }
> = {
  regulier_b1: { promote: 'B2', keep: 'B1', demote: 'A2' },
  hoog_b2: { promote: 'C1', keep: 'B2', demote: 'B1' },
};

const PROMOTE_THRESHOLD = 70;
const KEEP_THRESHOLD = 50;
const FLOAT_EPSILON = 1e-9;

const CRITICAL_THRESHOLDS = [40, 50, 70] as const;

export interface SkillScoreValidation {
  valid: boolean;
  error: string | null;
}

function stripTrailingZeros(value: number, decimals: number): string {
  const normalized = value === 0 ? 0 : value;
  if (decimals <= 0) {
    return normalized.toFixed(0);
  }
  return normalized
    .toFixed(decimals)
    .replace(/(\.\d*?[1-9])0+$/, '$1')
    .replace(/\.0+$/, '');
}

/**
 * Formats a numeric percentage value in Dutch decimal-comma notation without EVER
 * rounding a score strictly below a critical decision boundary (40, 50, or 70) up
 * to or across that boundary (e.g., 69.995 -> "69,995", 69.99999 -> "69,9999").
 */
export function formatThresholdSafeNumber(value: number, maxDecimals = 2): string {
  if (!Number.isFinite(value)) {
    return '—';
  }
  const safeMaxDecimals = Math.max(0, Math.floor(maxDecimals));
  const factor = 10 ** safeMaxDecimals;
  const sign = value < 0 ? -1 : 1;
  const rounded = Math.round(value * factor + sign * 1e-9) / factor;

  const crossedBoundary = CRITICAL_THRESHOLDS.find(
    (boundary) => value < boundary - FLOAT_EPSILON && rounded >= boundary - FLOAT_EPSILON,
  );

  if (crossedBoundary !== undefined) {
    const extendedDecimals = Math.max(safeMaxDecimals, 4);
    const extFactor = 10 ** extendedDecimals;
    const extRounded = Math.round(value * extFactor + sign * 1e-9) / extFactor;
    if (extRounded < crossedBoundary - FLOAT_EPSILON) {
      return stripTrailingZeros(extRounded, extendedDecimals).replace('.', ',');
    }
    const floored = Math.min(
      Math.floor(value * extFactor + 1e-9) / extFactor,
      crossedBoundary - 1 / extFactor,
    );
    return stripTrailingZeros(floored, extendedDecimals).replace('.', ',');
  }

  return stripTrailingZeros(rounded, safeMaxDecimals).replace('.', ',');
}

/**
 * Formats a percentage value cleanly in Dutch notation without misleading rounding across thresholds.
 * Keeps up to 2 decimal places (or up to 4 decimals / floored below boundary when strictly below 40/50/70).
 */
export function formatPct(value: number, maxDecimals = 2): string {
  if (!Number.isFinite(value)) {
    return '—';
  }
  return `${formatThresholdSafeNumber(value, maxDecimals)}%`;
}

/**
 * Validates a single skill score input.
 * Empty (`null` / `undefined`) is valid (incomplete, NEVER treated as 0).
 * Numeric values must be finite numbers in [0, 100].
 */
export function validateSkillScore(value: number | null | undefined): SkillScoreValidation {
  if (value === null || value === undefined) {
    return { valid: true, error: null };
  }
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    return { valid: false, error: 'Voer een geldig getal tussen 0 en 100 in.' };
  }
  if (value < 0 || value > 100) {
    return { valid: false, error: 'Score moet tussen 0% en 100% liggen.' };
  }
  return { valid: true, error: null };
}

export function validateSkillScores(scores: SkillScores): Record<SkillId, string | null> {
  return {
    reading: validateSkillScore(scores.reading).error,
    listening: validateSkillScore(scores.listening).error,
    writing: validateSkillScore(scores.writing).error,
    speaking: validateSkillScore(scores.speaking).error,
  };
}

function isEnteredValidScore(value: number | null | undefined): value is number {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0 && value <= 100;
}

/**
 * Computes exact unrounded placement outcome for a student across the 4 skills.
 *
 * Rules:
 * - Incomplete if any of the 4 skills is `null` or out of [0, 100]. Empty skills are NEVER 0.
 * - Unrounded arithmetic mean: `69.75%` stays `< 70%` (NEVER rounded to 70%); `49.75%` stays `< 50%`.
 * - Track `regulier_b1`: `< 50% -> A2`, `50%..69.9999% -> B1`, `>= 70% -> B2`.
 * - Track `hoog_b2`: `< 50% -> B1`, `50%..69.9999% -> B2`, `>= 70% -> C1`.
 * - Borderline warning (`borderline`): `48 <= avg < 50` OR `68 <= avg < 70`.
 * - Skewed profile warning (`skewed_profile`): `max - min >= 30` OR
 *   (`(writing < 40 || speaking < 40)` while at least one skill is `>= 50`).
 */
export function calculatePlacement(
  trackId: PlacementTrackId,
  scores: SkillScores,
): PlacementResult {
  const enteredCount = PLACEMENT_SKILLS.reduce(
    (count, skill) => (isEnteredValidScore(scores[skill]) ? count + 1 : count),
    0,
  );

  if (enteredCount < 4) {
    return {
      average: null,
      complete: false,
      enteredCount,
      recommendedLevel: null,
      outcome: null,
      warnings: [],
      warningMessages: [],
    };
  }

  const reading = scores.reading as number;
  const listening = scores.listening as number;
  const writing = scores.writing as number;
  const speaking = scores.speaking as number;

  // Normalize only at 1e-6 to protect IEEE-754 binary noise without EVER rounding 69.75 -> 70 or 49.75 -> 50.
  const average = Number(((reading + listening + writing + speaking) / 4).toFixed(6));
  const outcomes = TRACK_OUTCOMES[trackId];

  let outcome: 'promote' | 'keep' | 'demote';
  let recommendedLevel: CefrCode;

  if (average >= PROMOTE_THRESHOLD - FLOAT_EPSILON) {
    outcome = 'promote';
    recommendedLevel = outcomes.promote;
  } else if (average >= KEEP_THRESHOLD - FLOAT_EPSILON) {
    outcome = 'keep';
    recommendedLevel = outcomes.keep;
  } else {
    outcome = 'demote';
    recommendedLevel = outcomes.demote;
  }

  const warnings: PlacementWarning[] = [];
  const warningMessages: string[] = [];

  // Borderline check: 48..49.9999 or 68..69.9999 (strictly below 50 or 70)
  const nearKeepThreshold = average >= 48 - FLOAT_EPSILON && average < KEEP_THRESHOLD - FLOAT_EPSILON;
  const nearPromoteThreshold =
    average >= 68 - FLOAT_EPSILON && average < PROMOTE_THRESHOLD - FLOAT_EPSILON;

  if (nearKeepThreshold || nearPromoteThreshold) {
    warnings.push('borderline');
    const boundary = nearKeepThreshold ? '50%' : '70%';
    warningMessages.push(
      `Grensgeval (${formatPct(average)}): score ligt vlak onder de grens van ${boundary} — overweeg docentadvies.`,
    );
  }

  // Skewed profile check
  const values = [reading, listening, writing, speaking];
  const minScore = Math.min(...values);
  const maxScore = Math.max(...values);
  const spread = Number((maxScore - minScore).toFixed(6));
  const weakProductiveSkills: string[] = [];
  if (writing < 40 - FLOAT_EPSILON) {
    weakProductiveSkills.push(`Schrijven (${formatPct(writing)})`);
  }
  if (speaking < 40 - FLOAT_EPSILON) {
    weakProductiveSkills.push(`Spreken (${formatPct(speaking)})`);
  }

  const hasLargeSpread = spread >= 30 - FLOAT_EPSILON;
  const hasSkewedProductiveWeakness =
    weakProductiveSkills.length > 0 && maxScore >= KEEP_THRESHOLD - FLOAT_EPSILON;

  if (hasLargeSpread || hasSkewedProductiveWeakness) {
    warnings.push('skewed_profile');
    const parts: string[] = [];
    if (hasLargeSpread) {
      parts.push(`groot verschil tussen vaardigheden (${formatPct(spread)})`);
    }
    if (weakProductiveSkills.length > 0) {
      parts.push(`productieve vaardigheid onder 40%: ${weakProductiveSkills.join(' en ')}`);
    }
    warningMessages.push(`Scheef profiel: ${parts.join('; ')}.`);
  }

  return {
    average,
    complete: true,
    enteredCount: 4,
    recommendedLevel,
    outcome,
    warnings,
    warningMessages,
  };
}

/**
 * Returns the student's effective placed CEFR level (teacher override takes precedence over calculated advice).
 */
export function getEffectivePlacementLevel(student: PlacementStudentRecord): CefrCode | null {
  if (student.overrideLevel) {
    return student.overrideLevel;
  }
  return calculatePlacement(student.trackId, student.scores).recommendedLevel;
}

/**
 * Counts students per effective CEFR group (A2, B1, B2, C1) plus incomplete entries.
 */
export function summarizeGroupDistribution(
  students: PlacementStudentRecord[],
): PlacementGroupDistribution {
  const summary: PlacementGroupDistribution = {
    A2: 0,
    B1: 0,
    B2: 0,
    C1: 0,
    incomplete: 0,
    total: students.length,
  };

  for (const student of students) {
    const level = getEffectivePlacementLevel(student);
    if (level) {
      summary[level] += 1;
    } else {
      summary.incomplete += 1;
    }
  }

  return summary;
}

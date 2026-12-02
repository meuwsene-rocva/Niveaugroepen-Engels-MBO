import {
  AlertTriangle,
  ArrowRightCircle,
  CheckCircle2,
  ClipboardCheck,
  Trash2,
  UserPlus,
} from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import {
  calculatePlacement,
  formatPct,
  getEffectivePlacementLevel,
  PLACEMENT_SKILLS,
  SKILL_LABELS_NL,
  validateSkillScore,
} from '../../domain/placement';
import type { CefrCode, PlacementTrackId, SkillId } from '../../types/data';
import type { PlacementStudentRecord, SkillScores } from '../../types/state';
import { LevelBadge } from '../shared/LevelBadge';

export interface PlacementRowProps {
  student: PlacementStudentRecord;
  readOnly: boolean;
  autoFocusName?: boolean;
  onAutoFocusHandled?: () => void;
  onUpdateStudent: (id: string, patch: Partial<PlacementStudentRecord>) => void;
  onDeleteStudent: (id: string) => void;
  onEnrollStudent: (studentId: string) => void;
  onOpenRubric: (student: PlacementStudentRecord, skill: 'writing' | 'speaking') => void;
}

const SKILL_ARIA_LABELS: Record<SkillId, string> = {
  reading: 'Lezen (Reading)',
  listening: 'Luisteren (Listening)',
  writing: 'Schrijven (Writing)',
  speaking: 'Spreken (Speaking)',
};

const SCORE_ERROR_MESSAGE = 'Score moet tussen 0 en 100 liggen';
const STRICT_NUMBER_RE = /^[+-]?\d+(?:\.\d+)?$/;
const INCOMPLETE_DECIMAL_RE = /^\d+[.,]$/;

type ParsedScoreDraft =
  | { status: 'empty'; value: null; error: null }
  | { status: 'incomplete_decimal'; value: null; error: null }
  | { status: 'valid'; value: number; error: null }
  | { status: 'invalid'; value: null; error: string };

export function parseScoreDraft(raw: string): ParsedScoreDraft {
  const trimmed = raw.trim();
  if (trimmed === '') {
    return { status: 'empty', value: null, error: null };
  }
  if (INCOMPLETE_DECIMAL_RE.test(trimmed)) {
    return { status: 'incomplete_decimal', value: null, error: null };
  }
  const normalized = trimmed.replace(/%$/, '').replace(/\s+/g, '').replace(',', '.');
  if (!STRICT_NUMBER_RE.test(normalized)) {
    return { status: 'invalid', value: null, error: SCORE_ERROR_MESSAGE };
  }
  const numeric = Number(normalized);
  const check = validateSkillScore(numeric);
  if (!check.valid) {
    return { status: 'invalid', value: null, error: SCORE_ERROR_MESSAGE };
  }
  return { status: 'valid', value: Number(numeric.toFixed(6)), error: null };
}

function formatScoreDraft(value: number | null): string {
  if (value === null) {
    return '';
  }
  return String(value);
}

function formatExactPct(value: number): string {
  const rounded2 = Math.round(value * 100) / 100;
  if ((value < 70 && rounded2 >= 70) || (value < 50 && rounded2 >= 50)) {
    return formatPct(value, 4);
  }
  return formatPct(value, 2);
}

const OUTCOME_LABELS: Record<'promote' | 'keep' | 'demote', string> = {
  promote: 'Doorstroom',
  keep: 'Behoud',
  demote: 'Instap',
};

export function PlacementRow({
  student,
  readOnly,
  autoFocusName = false,
  onAutoFocusHandled,
  onUpdateStudent,
  onDeleteStudent,
  onEnrollStudent,
  onOpenRubric,
}: PlacementRowProps) {
  const nameInputRef = useRef<HTMLInputElement | null>(null);
  const prevPropScoresRef = useRef<SkillScores>(student.scores);

  const [drafts, setDrafts] = useState<Record<SkillId, string>>(() => ({
    reading: formatScoreDraft(student.scores.reading),
    listening: formatScoreDraft(student.scores.listening),
    writing: formatScoreDraft(student.scores.writing),
    speaking: formatScoreDraft(student.scores.speaking),
  }));

  const [skillErrors, setSkillErrors] = useState<Record<SkillId, string | null>>({
    reading: null,
    listening: null,
    writing: null,
    speaking: null,
  });

  useEffect(() => {
    if (autoFocusName && nameInputRef.current) {
      nameInputRef.current.focus();
      onAutoFocusHandled?.();
    }
  }, [autoFocusName, onAutoFocusHandled]);

  // Synchronize drafts when scores change externally (e.g., RubricModal save or parent reset)
  // without clobbering active decimal comma typing or invalid draft error states.
  useEffect(() => {
    const prevScores = prevPropScoresRef.current;
    const changedSkills = PLACEMENT_SKILLS.filter(
      (skill) => student.scores[skill] !== prevScores[skill],
    );
    prevPropScoresRef.current = student.scores;

    if (changedSkills.length === 0) {
      return;
    }

    setDrafts((currentDrafts) => {
      let mutated = false;
      const nextDrafts = { ...currentDrafts };

      for (const skill of changedSkills) {
        const nextScore = student.scores[skill];
        const parsedCurrent = parseScoreDraft(currentDrafts[skill]);
        const draftMatchesProp =
          (nextScore === null && parsedCurrent.status === 'empty') ||
          (nextScore !== null &&
            parsedCurrent.status === 'valid' &&
            Math.abs(parsedCurrent.value - nextScore) < 1e-6);

        if (!draftMatchesProp) {
          nextDrafts[skill] = formatScoreDraft(nextScore);
          mutated = true;
        }
      }

      return mutated ? nextDrafts : currentDrafts;
    });

    setSkillErrors((currentErrors) => {
      let mutated = false;
      const nextErrors = { ...currentErrors };
      for (const skill of changedSkills) {
        if (nextErrors[skill] !== null) {
          nextErrors[skill] = null;
          mutated = true;
        }
      }
      return mutated ? nextErrors : currentErrors;
    });
  }, [student.scores]);

  const result = calculatePlacement(student.trackId, student.scores);
  const effectiveLevel = getEffectivePlacementLevel(student);
  const isEnrolled = Boolean(student.enrolledPortfolioId);

  const borderlineMsg = result.warningMessages.find((msg) => msg.startsWith('Grensgeval'));
  const skewedMsg = result.warningMessages.find((msg) => msg.startsWith('Scheef profiel'));

  const activeErrorEntries = PLACEMENT_SKILLS.filter((skill) => skillErrors[skill] !== null).map(
    (skill) => ({
      skill,
      label: SKILL_LABELS_NL[skill],
      message: skillErrors[skill] as string,
    }),
  );

  const handleScoreChange = (skill: SkillId, rawValue: string) => {
    if (readOnly) {
      return;
    }
    setDrafts((prev) => ({ ...prev, [skill]: rawValue }));
    const parsed = parseScoreDraft(rawValue);

    if (parsed.status === 'empty') {
      setSkillErrors((prev) => ({ ...prev, [skill]: null }));
      onUpdateStudent(student.id, {
        scores: { ...student.scores, [skill]: null },
      });
      return;
    }

    if (parsed.status === 'valid') {
      setSkillErrors((prev) => ({ ...prev, [skill]: null }));
      onUpdateStudent(student.id, {
        scores: { ...student.scores, [skill]: parsed.value },
      });
      return;
    }

    if (parsed.status === 'incomplete_decimal') {
      setSkillErrors((prev) => ({ ...prev, [skill]: null }));
      return;
    }

    // Invalid input (< 0, > 100, or non-numeric): keep inline alert visible and NEVER save bogus numbers
    setSkillErrors((prev) => ({ ...prev, [skill]: parsed.error }));
  };

  const handleScoreBlur = (skill: SkillId) => {
    const raw = drafts[skill].trim();
    if (!INCOMPLETE_DECIMAL_RE.test(raw)) {
      return;
    }
    const stripped = raw.slice(0, -1);
    const parsed = parseScoreDraft(stripped);
    if (parsed.status === 'valid') {
      setDrafts((prev) => ({ ...prev, [skill]: stripped }));
      setSkillErrors((prev) => ({ ...prev, [skill]: null }));
      onUpdateStudent(student.id, {
        scores: { ...student.scores, [skill]: parsed.value },
      });
    } else if (parsed.status === 'invalid') {
      setSkillErrors((prev) => ({ ...prev, [skill]: parsed.error }));
    }
  };

  const handleTrackChange = (nextTrack: PlacementTrackId) => {
    if (readOnly) {
      return;
    }
    onUpdateStudent(student.id, { trackId: nextTrack });
  };

  const handleOverrideChange = (rawLevel: string) => {
    if (readOnly) {
      return;
    }
    const nextOverride: CefrCode | null =
      rawLevel === 'A2' || rawLevel === 'B1' || rawLevel === 'B2' || rawLevel === 'C1'
        ? rawLevel
        : null;
    onUpdateStudent(student.id, { overrideLevel: nextOverride });
  };

  return (
    <tr
      data-testid={`placement-row-${student.id}`}
      data-student-id={student.id}
      className="group border-b border-slate-200 align-top transition-colors hover:bg-slate-50/80"
    >
      {/* Student Name + Optional Group / Student Number + Row Validation Alert */}
      <td className="min-w-[205px] px-3 py-3">
        <input
          ref={nameInputRef}
          type="text"
          value={student.name}
          disabled={readOnly}
          aria-label={`Studentnaam ${student.name || 'nieuwe rij'}`}
          placeholder="Naam student..."
          onChange={(event) => onUpdateStudent(student.id, { name: event.target.value })}
          className="w-full rounded-md border border-slate-200 bg-white px-2.5 py-1.5 text-sm font-semibold text-slate-900 transition focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20 focus:outline-none disabled:bg-slate-50 disabled:text-slate-700"
        />
        <div className="mt-1.5 grid grid-cols-2 gap-1.5">
          <input
            type="text"
            value={student.group ?? ''}
            disabled={readOnly}
            aria-label={`Klas of groep van ${student.name || 'student'}`}
            placeholder="Klas / groep"
            onChange={(event) =>
              onUpdateStudent(student.id, {
                group: event.target.value.trim() ? event.target.value : undefined,
              })
            }
            className="w-full rounded border border-slate-200 bg-white px-2 py-1 text-xs text-slate-700 transition focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500/20 focus:outline-none disabled:bg-slate-50 disabled:text-slate-500"
          />
          <input
            type="text"
            value={student.studentNumber ?? ''}
            disabled={readOnly}
            aria-label={`Studentnummer van ${student.name || 'student'}`}
            placeholder="Studentnr."
            onChange={(event) =>
              onUpdateStudent(student.id, {
                studentNumber: event.target.value.trim() ? event.target.value : undefined,
              })
            }
            className="w-full rounded border border-slate-200 bg-white px-2 py-1 text-xs text-slate-700 transition focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500/20 focus:outline-none disabled:bg-slate-50 disabled:text-slate-500"
          />
        </div>

        {activeErrorEntries.length > 0 ? (
          <div
            role="alert"
            className="mt-2 rounded-md border border-red-300 bg-red-50 px-2.5 py-1.5 text-[11px] font-medium text-red-800"
          >
            {activeErrorEntries.map((entry) => (
              <div key={entry.skill} className="flex items-start gap-1">
                <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-red-700" />
                <span>
                  <strong>{entry.label}:</strong> {entry.message}
                </span>
              </div>
            ))}
          </div>
        ) : null}
      </td>

      {/* Per-Row Track Selector */}
      <td className="min-w-[138px] px-2.5 py-3">
        <select
          value={student.trackId}
          disabled={readOnly}
          aria-label={`Niveaumeting track voor ${student.name || 'student'}`}
          onChange={(event) => handleTrackChange(event.target.value as PlacementTrackId)}
          className="w-full rounded-md border border-slate-200 bg-white px-2 py-1.5 text-xs font-medium text-slate-800 transition focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20 focus:outline-none disabled:bg-slate-50 disabled:text-slate-600"
        >
          <option value="regulier_b1">Regulier (B1)</option>
          <option value="hoog_b2">Hoog (B2)</option>
        </select>
        <p className="mt-1 text-[11px] text-slate-500">
          {student.trackId === 'regulier_b1' ? 'Regulier traject' : 'Hoog / tweetalig'}
        </p>
      </td>

      {/* 4 Skill Score Inputs (Reading, Listening, Writing, Speaking) */}
      {PLACEMENT_SKILLS.map((skill) => {
        const hasError = skillErrors[skill] !== null;
        const isRubricSkill = skill === 'writing' || skill === 'speaking';
        const hasRubricSaved =
          isRubricSkill && Boolean(student.rubricBreakdowns?.[skill]);

        return (
          <td key={skill} className="w-[104px] min-w-[96px] px-2 py-3">
            <div className="relative">
              <input
                type="text"
                inputMode="decimal"
                data-skill={skill}
                aria-label={SKILL_ARIA_LABELS[skill]}
                aria-invalid={hasError ? 'true' : undefined}
                disabled={readOnly}
                placeholder="—"
                value={drafts[skill]}
                onChange={(event) => handleScoreChange(skill, event.target.value)}
                onBlur={() => handleScoreBlur(skill)}
                className={`w-full rounded-md border px-2 py-1.5 pr-5 text-right text-sm font-medium tabular-nums transition focus:ring-2 focus:outline-none disabled:bg-slate-50 disabled:text-slate-600 ${
                  hasError
                    ? 'border-red-500 bg-red-50 text-red-900 focus:border-red-600 focus:ring-red-500/25'
                    : 'border-slate-200 bg-white text-slate-900 focus:border-indigo-500 focus:ring-indigo-500/20'
                }`}
              />
              <span
                aria-hidden="true"
                className="pointer-events-none absolute top-1/2 right-2 -translate-y-1/2 text-[11px] text-slate-400"
              >
                %
              </span>
            </div>

            {isRubricSkill ? (
              <button
                type="button"
                data-testid={`placement-rubric-${student.id}-${skill}`}
                onClick={() => onOpenRubric(student, skill)}
                title={
                  readOnly
                    ? `Bekijk 100-punts placement rubric ${SKILL_LABELS_NL[skill]}`
                    : `Beoordeel ${SKILL_LABELS_NL[skill]} met 100-punts placement rubric`
                }
                className={`mt-1.5 inline-flex w-full items-center justify-center gap-1 rounded border px-1.5 py-0.5 text-[11px] font-medium transition ${
                  hasRubricSaved
                    ? 'border-emerald-200 bg-emerald-50 text-emerald-800 hover:bg-emerald-100'
                    : 'border-slate-200 bg-slate-50 text-slate-700 hover:border-indigo-300 hover:bg-indigo-50 hover:text-indigo-800'
                }`}
              >
                <ClipboardCheck className="h-3 w-3 shrink-0" />
                <span>{hasRubricSaved ? 'Rubric ✓' : 'Rubric'}</span>
              </button>
            ) : null}
          </td>
        );
      })}

      {/* Exact Unrounded Mean, Advised Level & Warnings */}
      <td className="min-w-[185px] px-3 py-3">
        {result.complete && result.average !== null && result.recommendedLevel ? (
          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-sm font-extrabold tabular-nums text-slate-900">
                {formatExactPct(result.average)}
              </span>
              <LevelBadge level={result.recommendedLevel} size="sm" />
              {result.outcome ? (
                <span className="text-[11px] font-medium text-slate-500">
                  {OUTCOME_LABELS[result.outcome]}
                </span>
              ) : null}
            </div>

            {result.warnings.length > 0 ? (
              <div className="space-y-1">
                {result.warnings.includes('borderline') ? (
                  <div
                    title={borderlineMsg}
                    className="rounded-md border border-amber-200 bg-amber-50 px-2 py-1 text-[11px] text-amber-900"
                  >
                    <span className="inline-flex items-center gap-1 font-bold text-amber-800">
                      <AlertTriangle className="h-3 w-3 shrink-0" />
                      Grensgeval
                    </span>
                    {borderlineMsg ? (
                      <p className="mt-0.5 leading-snug text-amber-800/90">
                        {borderlineMsg.replace(/^Grensgeval\s*\([^)]+\):\s*/i, '')}
                      </p>
                    ) : null}
                  </div>
                ) : null}

                {result.warnings.includes('skewed_profile') ? (
                  <div
                    title={skewedMsg}
                    className="rounded-md border border-red-200 bg-red-50 px-2 py-1 text-[11px] text-red-900"
                  >
                    <span className="inline-flex items-center gap-1 font-bold text-red-800">
                      <AlertTriangle className="h-3 w-3 shrink-0" />
                      Scheef profiel
                    </span>
                    {skewedMsg ? (
                      <p className="mt-0.5 leading-snug text-red-800/90">
                        {skewedMsg.replace(/^Scheef profiel:\s*/i, '')}
                      </p>
                    ) : null}
                  </div>
                ) : null}
              </div>
            ) : null}
          </div>
        ) : (
          <div className="space-y-1">
            <span className="inline-flex items-center rounded-full border border-slate-300 bg-slate-100 px-2.5 py-0.5 text-xs font-semibold text-slate-700">
              Incompleet ({result.enteredCount}/4)
            </span>
            <p className="text-[11px] text-slate-500">Vul alle 4 vaardigheden in</p>
          </div>
        )}
      </td>

      {/* Manual Override Select, Effective Placed Badge & Teacher Note */}
      <td className="min-w-[200px] px-3 py-3">
        <div className="space-y-1.5">
          <div className="flex items-center gap-2">
            <select
              data-testid={`placement-override-${student.id}`}
              aria-label="Handmatige niveau-aanpassing"
              value={student.overrideLevel ?? ''}
              disabled={readOnly}
              onChange={(event) => handleOverrideChange(event.target.value)}
              className="w-full rounded-md border border-slate-200 bg-white px-2 py-1.5 text-xs font-medium text-slate-800 transition focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20 focus:outline-none disabled:bg-slate-50 disabled:text-slate-600"
            >
              <option value="">
                Automatisch{result.recommendedLevel ? ` (${result.recommendedLevel})` : ''}
              </option>
              <option value="A2">A2 — Starters</option>
              <option value="B1">B1 — Apprentice</option>
              <option value="B2">B2 — Mastery</option>
              <option value="C1">C1 — Perfectionist</option>
            </select>
          </div>

          <input
            type="text"
            value={student.overrideNote}
            disabled={readOnly}
            aria-label={`Toelichting niveau-aanpassing voor ${student.name || 'student'}`}
            placeholder="Docentnotitie / motivatie..."
            onChange={(event) =>
              onUpdateStudent(student.id, { overrideNote: event.target.value })
            }
            className="w-full rounded border border-slate-200 bg-white px-2 py-1 text-xs text-slate-700 transition focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500/20 focus:outline-none disabled:bg-slate-50 disabled:text-slate-500"
          />

          {effectiveLevel ? (
            <div className="flex flex-wrap items-center gap-1.5 pt-0.5 text-[11px]">
              <span className="font-medium text-slate-500">Geplaatst:</span>
              <LevelBadge level={effectiveLevel} size="sm" />
              {student.overrideLevel ? (
                <span className="rounded bg-indigo-50 px-1.5 py-0.5 text-[10px] font-semibold text-indigo-800 ring-1 ring-indigo-200">
                  Handmatig
                </span>
              ) : null}
            </div>
          ) : null}
        </div>
      </td>

      {/* Actions: 1-Click Enroll + Delete */}
      <td className="min-w-[175px] px-3 py-3">
        <div className="flex items-start gap-1.5">
          <button
            type="button"
            data-testid={`placement-enroll-${student.id}`}
            disabled={readOnly || effectiveLevel === null}
            onClick={() => onEnrollStudent(student.id)}
            className={`inline-flex flex-1 items-center justify-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-semibold shadow-xs transition disabled:cursor-not-allowed disabled:border-slate-200 disabled:bg-slate-100 disabled:text-slate-400 disabled:shadow-none ${
              isEnrolled
                ? 'border border-emerald-300 bg-emerald-50 text-emerald-800 hover:bg-emerald-100'
                : 'text-white hover:opacity-95'
            }`}
            style={
              !isEnrolled && !readOnly && effectiveLevel !== null
                ? { backgroundColor: '#1E3A5F' }
                : undefined
            }
          >
            {isEnrolled ? (
              <>
                <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
                <span>Ingeschreven · Open Portfolio</span>
              </>
            ) : (
              <>
                <UserPlus className="h-3.5 w-3.5 shrink-0" />
                <span>Inschrijven in Portfolio</span>
                <ArrowRightCircle className="h-3.5 w-3.5 shrink-0 opacity-80" />
              </>
            )}
          </button>

          <button
            type="button"
            disabled={readOnly}
            aria-label={`Verwijder ${student.name || 'student'}`}
            title="Student verwijderen"
            onClick={() => onDeleteStudent(student.id)}
            className="rounded-lg border border-slate-200 bg-white p-1.5 text-slate-500 transition hover:border-red-300 hover:bg-red-50 hover:text-red-700 disabled:cursor-not-allowed disabled:opacity-40"
          >
            <Trash2 className="h-4 w-4" />
          </button>
        </div>
      </td>
    </tr>
  );
}

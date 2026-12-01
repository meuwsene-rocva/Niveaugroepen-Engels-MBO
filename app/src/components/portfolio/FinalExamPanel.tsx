import {
  AlertTriangle,
  Award,
  CheckCircle2,
  ClipboardList,
  Info,
  Plus,
  ShieldAlert,
  ShieldCheck,
} from 'lucide-react';
import { useEffect, useState } from 'react';
import { formatPct, PLACEMENT_SKILLS, SKILL_LABELS_NL } from '../../domain/placement';
import { canRecordAttempt } from '../../domain/portfolio';
import type { CurriculumLevelMeta, CurriculumRules, SkillId } from '../../types/data';
import type { PortfolioStudentRecord, ProgressionStatus } from '../../types/state';

export interface FinalExamPanelProps {
  student: PortfolioStudentRecord;
  levelMeta: CurriculumLevelMeta;
  rules: CurriculumRules;
  progression: ProgressionStatus;
  readOnly: boolean;
  onSetSkillAttemptScore: (
    skillId: SkillId,
    attemptIndex: number,
    scorePct: number | null,
  ) => void;
  onToggleSkillException: (skillId: SkillId, allowed: boolean) => void;
  onOpenFinalRubric: (skill: 'writing' | 'speaking', attemptIndex: number) => void;
}

function buildInitialIndices(student: PortfolioStudentRecord): Record<SkillId, number> {
  return {
    reading: Math.max(0, (student.finalExam.skills.reading?.attempts.length ?? 0) - 1),
    listening: Math.max(0, (student.finalExam.skills.listening?.attempts.length ?? 0) - 1),
    writing: Math.max(0, (student.finalExam.skills.writing?.attempts.length ?? 0) - 1),
    speaking: Math.max(0, (student.finalExam.skills.speaking?.attempts.length ?? 0) - 1),
  };
}

function buildInitialDrafts(
  student: PortfolioStudentRecord,
  indices: Record<SkillId, number>,
): Record<SkillId, string> {
  const result = {} as Record<SkillId, string>;
  for (const skill of PLACEMENT_SKILLS) {
    const attempts = student.finalExam.skills[skill]?.attempts ?? [];
    const idx = indices[skill];
    const current = idx < attempts.length ? attempts[idx] : undefined;
    result[skill] = current ? String(current.scorePct) : '';
  }
  return result;
}

export function FinalExamPanel({
  student,
  levelMeta,
  rules,
  progression,
  readOnly,
  onSetSkillAttemptScore,
  onToggleSkillException,
  onOpenFinalRubric,
}: FinalExamPanelProps) {
  const [activeIndexBySkill, setActiveIndexBySkill] = useState<Record<SkillId, number>>(() =>
    buildInitialIndices(student),
  );
  const [draftBySkill, setDraftBySkill] = useState<Record<SkillId, string>>(() =>
    buildInitialDrafts(student, buildInitialIndices(student)),
  );
  const [errorBySkill, setErrorBySkill] = useState<Record<SkillId, string | null>>({
    reading: null,
    listening: null,
    writing: null,
    speaking: null,
  });

  // Reset active attempt indices and drafts when switching students or CEFR levels
  useEffect(() => {
    const nextIndices = buildInitialIndices(student);
    setActiveIndexBySkill(nextIndices);
    setDraftBySkill(buildInitialDrafts(student, nextIndices));
    setErrorBySkill({
      reading: null,
      listening: null,
      writing: null,
      speaking: null,
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [student.id, student.levelId]);

  // Keep input drafts synchronized when scores change externally (e.g., saved from RubricModal)
  useEffect(() => {
    setDraftBySkill((prev) => {
      let changed = false;
      const next = { ...prev };
      for (const skill of PLACEMENT_SKILLS) {
        if (errorBySkill[skill]) {
          continue;
        }
        const attempts = student.finalExam.skills[skill]?.attempts ?? [];
        const rawIdx = activeIndexBySkill[skill];
        const idx = Math.min(rawIdx, attempts.length);
        const externalScore = idx < attempts.length ? attempts[idx].scorePct : null;
        const rawDraft = prev[skill].trim();
        const parsedDraft = rawDraft === '' ? null : Number(rawDraft.replace(',', '.'));

        if (externalScore === null) {
          if (rawDraft !== '') {
            next[skill] = '';
            changed = true;
          }
        } else if (
          parsedDraft === null ||
          !Number.isFinite(parsedDraft) ||
          Math.abs(parsedDraft - externalScore) > 1e-6
        ) {
          next[skill] = String(externalScore);
          changed = true;
        }
      }
      return changed ? next : prev;
    });
  }, [student.finalExam, activeIndexBySkill, errorBySkill]);

  const { finalExam } = progression;
  const maxAttempts = rules.max_test_attempts;
  const hasFloorViolation = finalExam.belowFloorSkills.length > 0;
  const compensationActive =
    finalExam.passed &&
    finalExam.minSkill !== null &&
    finalExam.minSkill < rules.final_test_avg_pass_pct;

  const handleSelectAttemptSlot = (skillId: SkillId, idx: number) => {
    const attempts = student.finalExam.skills[skillId]?.attempts ?? [];
    setActiveIndexBySkill((prev) => ({ ...prev, [skillId]: idx }));
    setDraftBySkill((prev) => ({
      ...prev,
      [skillId]: idx < attempts.length ? String(attempts[idx].scorePct) : '',
    }));
    setErrorBySkill((prev) => ({ ...prev, [skillId]: null }));
  };

  const handleStartNewAttempt = (skillId: SkillId) => {
    if (readOnly) {
      return;
    }
    const skillState = student.finalExam.skills[skillId] ?? { attempts: [] };
    const allowance = canRecordAttempt(
      skillState.attempts,
      skillState.exceptionAllowed,
      maxAttempts,
    );
    if (!allowance.allowed) {
      return;
    }
    const nextIdx = skillState.attempts.length;
    setActiveIndexBySkill((prev) => ({ ...prev, [skillId]: nextIdx }));
    setDraftBySkill((prev) => ({ ...prev, [skillId]: '' }));
    setErrorBySkill((prev) => ({ ...prev, [skillId]: null }));
  };

  const handleScoreInputChange = (skillId: SkillId, rawValue: string) => {
    if (readOnly) {
      return;
    }
    const attempts = student.finalExam.skills[skillId]?.attempts ?? [];
    const effectiveIdx = Math.min(activeIndexBySkill[skillId], attempts.length);

    setDraftBySkill((prev) => ({ ...prev, [skillId]: rawValue }));

    const trimmed = rawValue.trim();
    if (trimmed === '') {
      setErrorBySkill((prev) => ({ ...prev, [skillId]: null }));
      if (effectiveIdx < attempts.length) {
        onSetSkillAttemptScore(skillId, effectiveIdx, null);
      }
      return;
    }

    const normalized = trimmed.replace(',', '.');
    const numeric = Number(normalized);
    if (!Number.isFinite(numeric) || numeric < 0 || numeric > 100) {
      setErrorBySkill((prev) => ({
        ...prev,
        [skillId]: 'Voer een geldige score tussen 0% en 100% in.',
      }));
      return;
    }

    setErrorBySkill((prev) => ({ ...prev, [skillId]: null }));
    onSetSkillAttemptScore(skillId, effectiveIdx, Number(numeric.toFixed(6)));
  };

  return (
    <section
      aria-label="Afsluitende Toets"
      className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs"
    >
      {/* Header & Live Average Summary */}
      <div className="flex flex-wrap items-start justify-between gap-4 border-b border-slate-100 pb-4">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-lg font-bold text-slate-900">
              Afsluitende Toets {levelMeta.code} ({levelMeta.name})
            </h2>
            <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-semibold text-slate-700">
              Gate 2 · Gem. ≥{rules.final_test_avg_pass_pct}% · Min.{' '}
              {rules.final_test_min_skill_pct}% per skill
            </span>
          </div>
          <p className="text-xs text-slate-600">
            Compensatie tussen de vier vaardigheden is toegestaan zolang het onafgeronde gemiddelde
            minimaal {rules.final_test_avg_pass_pct}% bedraagt en geen enkele vaardigheid onder{' '}
            {rules.final_test_min_skill_pct}% scoort.
          </p>
        </div>

        <div className="flex items-center gap-4 rounded-xl border border-slate-200 bg-slate-50 px-4 py-2.5">
          <div className="text-right">
            <span className="block text-[11px] font-semibold tracking-wide text-slate-500 uppercase">
              Gemiddelde
            </span>
            <span
              className={`text-xl font-extrabold ${
                finalExam.average === null
                  ? 'text-slate-400'
                  : finalExam.passed
                    ? 'text-emerald-700'
                    : 'text-red-700'
              }`}
            >
              {finalExam.average !== null ? formatPct(finalExam.average) : '—'}
            </span>
          </div>
          <div className="h-8 w-px bg-slate-200" />
          <div className="text-right">
            <span className="block text-[11px] font-semibold tracking-wide text-slate-500 uppercase">
              Laagste skill
            </span>
            <span
              className={`text-base font-bold ${
                finalExam.minSkill === null
                  ? 'text-slate-400'
                  : hasFloorViolation
                    ? 'text-red-700'
                    : 'text-slate-800'
              }`}
            >
              {finalExam.minSkill !== null ? formatPct(finalExam.minSkill) : '—'}
            </span>
          </div>
        </div>
      </div>

      {/* Advisory Banners */}
      <div className="mt-4 space-y-2.5">
        {!progression.finalExamEligible ? (
          <div className="flex items-start gap-2.5 rounded-lg border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs text-amber-900">
            <Info className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" />
            <span>
              <strong>Gate 1 nog niet volledig voldaan:</strong> voor officiële doorstroom zijn
              minimaal {rules.min_weeks_on_level} weken op niveau (huidig: {student.weeksOnLevel}{' '}
              weken) én alle portfolio-onderdelen ({progression.passedItemsCount}/
              {progression.totalItemsCount}) vereist. Scores kunnen in docentmodus alvast worden
              ingevoerd.
            </span>
          </div>
        ) : null}

        {hasFloorViolation ? (
          <div
            role="alert"
            className="flex items-start gap-2.5 rounded-lg border border-red-300 bg-red-50 px-3.5 py-3 text-xs text-red-900"
          >
            <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-red-700" />
            <div>
              <p className="font-bold">
                Ondergrens {rules.final_test_min_skill_pct}% geschonden
              </p>
              <p className="mt-0.5">
                {finalExam.belowFloorSkills
                  .map(
                    (skill) =>
                      `${SKILL_LABELS_NL[skill]} (${formatPct(finalExam.effectiveScores[skill] as number)})`,
                  )
                  .join(', ')}{' '}
                scoort onder het verplichte minimum van {rules.final_test_min_skill_pct}%.
                {finalExam.average !== null
                  ? ` Ook met een gemiddelde van ${formatPct(finalExam.average)} is de afsluitende toets niet behaald.`
                  : ' Herkansing op deze vaardigheid is noodzakelijk.'}
              </p>
            </div>
          </div>
        ) : null}

        {compensationActive ? (
          <div className="flex items-start gap-2.5 rounded-lg border border-emerald-300 bg-emerald-50 px-3.5 py-2.5 text-xs text-emerald-900">
            <Award className="mt-0.5 h-4 w-4 shrink-0 text-emerald-700" />
            <span>
              <strong>Voldoende (compensatie actief):</strong> gemiddelde{' '}
              {formatPct(finalExam.average!)} (≥{rules.final_test_avg_pass_pct}%) en laagste
              vaardigheid {formatPct(finalExam.minSkill!)} voldoet aan de ondergrens van{' '}
              {rules.final_test_min_skill_pct}%.
            </span>
          </div>
        ) : finalExam.passed ? (
          <div className="flex items-center gap-2 rounded-lg border border-emerald-300 bg-emerald-50 px-3.5 py-2.5 text-xs font-semibold text-emerald-900">
            <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-700" />
            <span>
              Afsluitende toets behaald — alle 4 vaardigheden ≥{rules.final_test_avg_pass_pct}%
              (gemiddelde {formatPct(finalExam.average!)}).
            </span>
          </div>
        ) : finalExam.complete && !hasFloorViolation ? (
          <div className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs text-red-900">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-red-700" />
            <span>
              <strong>Afsluitende toets niet behaald:</strong> onafgerond gemiddelde is{' '}
              {formatPct(finalExam.average!)} (minimaal {rules.final_test_avg_pass_pct}% vereist).
            </span>
          </div>
        ) : null}
      </div>

      {/* 4 Skill Cards */}
      <div className="mt-4 grid grid-cols-1 gap-4 md:grid-cols-2">
        {levelMeta.final_test_skills.map((skill) => {
          const skillState = student.finalExam.skills[skill.id] ?? { attempts: [] };
          const attempts = skillState.attempts;
          const activeIdx = Math.min(activeIndexBySkill[skill.id], attempts.length);
          const bestScore = finalExam.effectiveScores[skill.id];
          const isBelowFloor = finalExam.belowFloorSkills.includes(skill.id);
          const bestPassed = bestScore !== null && bestScore >= rules.final_test_avg_pass_pct;
          const allowance = canRecordAttempt(attempts, skillState.exceptionAllowed, maxAttempts);
          const isCapBlocked = !bestPassed && allowance.maxReached && !skillState.exceptionAllowed;
          const isRubricSkill = skill.id === 'writing' || skill.id === 'speaking';
          const inputError = errorBySkill[skill.id];
          const isAddingNewSlot = activeIdx === attempts.length && attempts.length > 0;

          return (
            <div
              key={skill.id}
              className={`flex flex-col justify-between rounded-xl border p-4 transition ${
                isBelowFloor
                  ? 'border-red-300 bg-red-50/40'
                  : bestPassed
                    ? 'border-emerald-200 bg-emerald-50/20'
                    : 'border-slate-200 bg-slate-50/40'
              }`}
            >
              <div>
                {/* Skill Header */}
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <h3 className="text-sm font-bold text-slate-900">{skill.name}</h3>
                    <p className="text-xs text-slate-600">{skill.format}</p>
                  </div>
                  <div className="text-right">
                    <span
                      className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-bold ${
                        bestScore === null
                          ? 'bg-slate-200 text-slate-600'
                          : isBelowFloor
                            ? 'bg-red-100 text-red-800'
                            : bestPassed
                              ? 'bg-emerald-100 text-emerald-800'
                              : 'bg-amber-100 text-amber-900'
                      }`}
                    >
                      {bestScore !== null ? `Beste: ${formatPct(bestScore)}` : 'Leeg'}
                    </span>
                  </div>
                </div>

                {/* Attempt Selector Pills (P1..P4+) */}
                <div className="mt-3 flex flex-wrap items-center gap-1.5">
                  {attempts.length === 0 ? (
                    <span className="rounded-md border border-indigo-300 bg-indigo-50 px-2 py-0.5 text-xs font-semibold text-indigo-800">
                      P1
                    </span>
                  ) : (
                    attempts.map((attempt, idx) => {
                      const isSelected = activeIdx === idx;
                      const isFloorFail = attempt.scorePct < rules.final_test_min_skill_pct;
                      const isPass = attempt.scorePct >= rules.final_test_avg_pass_pct;
                      return (
                        <button
                          key={`${skill.id}-attempt-${attempt.attemptNumber}-${idx}`}
                          type="button"
                          onClick={() => handleSelectAttemptSlot(skill.id, idx)}
                          className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-xs font-semibold transition ${
                            isSelected
                              ? 'border-indigo-600 bg-indigo-600 text-white shadow-xs'
                              : isFloorFail
                                ? 'border-red-200 bg-red-50 text-red-800 hover:border-red-300'
                                : isPass
                                  ? 'border-emerald-200 bg-emerald-50 text-emerald-800 hover:border-emerald-300'
                                  : 'border-slate-200 bg-white text-slate-700 hover:border-slate-300'
                          }`}
                        >
                          <span>P{idx + 1}:</span>
                          <span>{formatPct(attempt.scorePct)}</span>
                        </button>
                      );
                    })
                  )}

                  {isAddingNewSlot ? (
                    <span className="rounded-md border border-indigo-500 bg-indigo-50 px-2 py-0.5 text-xs font-semibold text-indigo-900">
                      P{attempts.length + 1} (nieuw)
                    </span>
                  ) : null}

                  {!readOnly && attempts.length > 0 && !isAddingNewSlot ? (
                    <button
                      type="button"
                      disabled={!allowance.allowed}
                      onClick={() => handleStartNewAttempt(skill.id)}
                      className="inline-flex items-center gap-1 rounded-md border border-dashed border-slate-300 bg-white px-2 py-0.5 text-xs font-medium text-slate-700 transition hover:border-indigo-400 hover:text-indigo-700 disabled:cursor-not-allowed disabled:opacity-45"
                    >
                      <Plus className="h-3 w-3" />
                      <span>Nieuwe poging</span>
                    </button>
                  ) : null}
                </div>

                {/* Score Input + Rubric Button */}
                <div className="mt-3 flex flex-wrap items-center gap-2">
                  <div className="relative flex-1 min-w-[130px]">
                    <input
                      type="number"
                      min={0}
                      max={100}
                      step={0.5}
                      data-testid={`final-exam-skill-${skill.id}`}
                      aria-label={skill.name}
                      disabled={readOnly}
                      value={draftBySkill[skill.id]}
                      onChange={(event) => handleScoreInputChange(skill.id, event.target.value)}
                      placeholder={`Score P${activeIdx + 1} (0–100%)`}
                      className={`w-full rounded-lg border px-3 py-1.5 pr-8 text-sm font-semibold text-slate-900 focus:ring-2 focus:outline-none disabled:cursor-not-allowed disabled:bg-slate-100 disabled:text-slate-500 ${
                        inputError || isBelowFloor
                          ? 'border-red-400 bg-white focus:border-red-500 focus:ring-red-500/20'
                          : 'border-slate-300 bg-white focus:border-indigo-500 focus:ring-indigo-500/20'
                      }`}
                    />
                    <span className="pointer-events-none absolute top-1/2 right-2.5 -translate-y-1/2 text-xs font-semibold text-slate-400">
                      %
                    </span>
                  </div>

                  {isRubricSkill ? (
                    <button
                      type="button"
                      data-testid={`rubric-modal-open-${student.levelId}_final_${skill.id}`}
                      onClick={() => onOpenFinalRubric(skill.id as 'writing' | 'speaking', activeIdx)}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-200 bg-indigo-50 px-3 py-1.5 text-xs font-semibold text-indigo-800 transition hover:bg-indigo-100"
                    >
                      <ClipboardList className="h-3.5 w-3.5" />
                      <span>100p Rubric</span>
                    </button>
                  ) : null}
                </div>

                {inputError ? (
                  <p role="alert" className="mt-1.5 text-xs font-medium text-red-700">
                    {inputError}
                  </p>
                ) : null}

                {isBelowFloor && !inputError ? (
                  <p className="mt-1.5 text-xs font-semibold text-red-700">
                    Ondergrens {rules.final_test_min_skill_pct}% geschonden — herkansing vereist.
                  </p>
                ) : null}
              </div>

              {/* 4-Attempt Cap Warning + Teacher Exception */}
              {isCapBlocked || skillState.exceptionAllowed ? (
                <div
                  className={`mt-3 rounded-lg border px-3 py-2 text-xs ${
                    isCapBlocked
                      ? 'border-red-200 bg-red-50 text-red-900'
                      : 'border-indigo-200 bg-indigo-50 text-indigo-900'
                  }`}
                >
                  {isCapBlocked ? (
                    <p className="font-semibold">
                      Max. {maxAttempts} pogingen bereikt — overleg docent/SLB&apos;er
                    </p>
                  ) : (
                    <p className="flex items-center gap-1 font-semibold">
                      <ShieldCheck className="h-3.5 w-3.5" />
                      <span>Docent-uitzondering actief (poging {maxAttempts + 1}+ toegestaan)</span>
                    </p>
                  )}
                  {!readOnly ? (
                    <label className="mt-1.5 inline-flex cursor-pointer items-center gap-2 font-medium">
                      <input
                        type="checkbox"
                        checked={Boolean(skillState.exceptionAllowed)}
                        onChange={(event) =>
                          onToggleSkillException(skill.id, event.target.checked)
                        }
                        className="h-3.5 w-3.5 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
                      />
                      <span>Docent-uitzondering toestaan</span>
                    </label>
                  ) : null}
                </div>
              ) : null}
            </div>
          );
        })}
      </div>
    </section>
  );
}

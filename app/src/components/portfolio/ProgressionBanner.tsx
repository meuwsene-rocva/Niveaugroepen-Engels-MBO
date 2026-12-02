import {
  AlertTriangle,
  ArrowRight,
  Award,
  CheckCircle2,
  Clock,
  ShieldAlert,
  Sparkles,
} from 'lucide-react';
import { formatPct } from '../../domain/placement';
import type { CurriculumLevelMeta, CurriculumRules } from '../../types/data';
import type { PortfolioStudentRecord, ProgressionStatus } from '../../types/state';
import { LevelBadge } from '../shared/LevelBadge';

export interface ProgressionBannerProps {
  student: PortfolioStudentRecord;
  levelMeta: CurriculumLevelMeta;
  rules: CurriculumRules;
  progression: ProgressionStatus;
  readOnly: boolean;
  onPromoteStudent: (studentId: string) => void;
}

interface StatusPresentation {
  label: string;
  subtitle: string;
  badgeClass: string;
  borderClass: string;
  icon: 'ready' | 'eligible' | 'floor' | 'failed' | 'blocked';
}

function getStatusPresentation(
  student: PortfolioStudentRecord,
  progression: ProgressionStatus,
  rules: CurriculumRules,
): StatusPresentation {
  if (progression.canProgress) {
    if (student.levelId === 'c1') {
      return {
        label: 'Niveau C1 → C2 volledig afgerond!',
        subtitle: `Alle portfolio-onderdelen, de ${rules.min_weeks_on_level}-wekeneis en de afsluitende C1-toets zijn succesvol behaald.`,
        badgeClass: 'bg-emerald-100 text-emerald-900 border-emerald-300',
        borderClass: 'border-emerald-300 bg-emerald-50/60',
        icon: 'ready',
      };
    }
    return {
      label: `Klaar voor doorstroom naar ${progression.nextLevel}`,
      subtitle:
        'Alle drie doorstroompoorten zijn behaald. De student kan direct doorstromen naar het volgende ERK-niveau.',
      badgeClass: 'bg-emerald-100 text-emerald-900 border-emerald-300',
      borderClass: 'border-emerald-300 bg-emerald-50/60',
      icon: 'ready',
    };
  }

  if (progression.finalExam.belowFloorSkills.length > 0) {
    return {
      label: `Afsluitende Toets niet behaald — ondergrens ${rules.final_test_min_skill_pct}% geschonden`,
      subtitle: `Eén of meer vaardigheden op de afsluitende toets liggen onder het minimum van ${rules.final_test_min_skill_pct}%. Herkansing op dat onderdeel is vereist.`,
      badgeClass: 'bg-red-100 text-red-900 border-red-300',
      borderClass: 'border-red-300 bg-red-50/60',
      icon: 'floor',
    };
  }

  if (progression.finalExam.complete && !progression.finalExam.passed) {
    return {
      label: `Afsluitende Toets niet behaald — gemiddelde onder ${rules.final_test_avg_pass_pct}%`,
      subtitle: `Alle vier vaardigheden zijn ingevuld, maar het onafgeronde gemiddelde haalt de cesuur van ${rules.final_test_avg_pass_pct}% nog niet.`,
      badgeClass: 'bg-red-100 text-red-900 border-red-300',
      borderClass: 'border-red-200 bg-red-50/40',
      icon: 'failed',
    };
  }

  if (progression.finalExamEligible) {
    return {
      label: 'Toelaatbaar tot Afsluitende Toets',
      subtitle: `Gate 1 behaald (${progression.weeksOnLevel} weken & ${progression.passedItemsCount}/${progression.totalItemsCount} portfolio-onderdelen). Neem nu de afsluitende 4-vaardighedentoets af.`,
      badgeClass: 'bg-blue-100 text-blue-900 border-blue-300',
      borderClass: 'border-blue-200 bg-blue-50/50',
      icon: 'eligible',
    };
  }

  if (!progression.weeksRequirementMet) {
    return {
      label: `Geblokkeerd — nog niet toelaatbaar (minimaal ${rules.min_weeks_on_level} weken)`,
      subtitle: `Voldoe eerst aan Gate 1 (minimaal ${rules.min_weeks_on_level} weken op huidig niveau — huidig: ${progression.weeksOnLevel}/${rules.min_weeks_on_level} weken — én alle portfolio-onderdelen ≥${rules.portfolio_pass_pct}%) voordat de afsluitende toets recht geeft op doorstroom.`,
      badgeClass: 'bg-amber-100 text-amber-900 border-amber-300',
      borderClass: 'border-slate-200 bg-white',
      icon: 'blocked',
    };
  }

  return {
    label: 'Geblokkeerd — nog niet toelaatbaar (portfolio onvolledig)',
    subtitle: `Voldoe eerst aan Gate 1 (minimaal ${rules.min_weeks_on_level} weken op huidig niveau én alle portfolio-onderdelen ≥${rules.portfolio_pass_pct}%) voordat de afsluitende toets recht geeft op doorstroom.`,
    badgeClass: 'bg-amber-100 text-amber-900 border-amber-300',
    borderClass: 'border-slate-200 bg-white',
    icon: 'blocked',
  };
}

export function ProgressionBanner({
  student,
  levelMeta,
  rules,
  progression,
  readOnly,
  onPromoteStudent,
}: ProgressionBannerProps) {
  const presentation = getStatusPresentation(student, progression, rules);
  const canClickPromote = progression.canProgress && !readOnly && student.levelId !== 'c1';

  return (
    <section
      aria-label="Voortgang en doorstroomstatus"
      className={`rounded-xl border p-5 shadow-xs transition ${presentation.borderClass}`}
    >
      {/* Top Status Row */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex flex-1 flex-wrap items-center gap-x-2.5 gap-y-2">
          <div
            data-testid="progression-status-badge"
            role="status"
            data-can-promote={progression.canProgress ? 'true' : 'false'}
            data-eligible={progression.finalExamEligible ? 'true' : 'false'}
            className={`inline-flex items-center gap-2 rounded-full border px-3.5 py-1.5 text-sm font-bold ${presentation.badgeClass}`}
          >
            {presentation.icon === 'ready' ? (
              <Award className="h-4 w-4 shrink-0" />
            ) : presentation.icon === 'eligible' ? (
              <Sparkles className="h-4 w-4 shrink-0" />
            ) : presentation.icon === 'floor' || presentation.icon === 'failed' ? (
              <ShieldAlert className="h-4 w-4 shrink-0" />
            ) : (
              <Clock className="h-4 w-4 shrink-0" />
            )}
            <span>{presentation.label}</span>
          </div>

          <span className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-600">
            <span>Traject:</span>
            <LevelBadge level={levelMeta.code} size="sm" />
            <ArrowRight className="h-3.5 w-3.5 text-slate-400" />
            <LevelBadge level={progression.nextLevel} size="sm" />
          </span>

          <p className="basis-full max-w-3xl text-sm text-slate-700">{presentation.subtitle}</p>

          {!progression.canProgress && progression.blockingReasons.length > 0 ? (
            <p className="basis-full max-w-3xl text-xs font-medium text-amber-900">
              Blokkade: {progression.blockingReasons[0]}
            </p>
          ) : null}
        </div>

        {/* Doorstroom CTA / C1 Completion Badge */}
        {progression.canProgress ? (
          student.levelId === 'c1' ? (
            <div className="inline-flex items-center gap-2 rounded-lg border border-purple-300 bg-purple-100 px-4 py-2.5 text-sm font-bold text-purple-900">
              <Award className="h-5 w-5 text-purple-700" />
              <span>Niveau C1 → C2 volledig afgerond!</span>
            </div>
          ) : (
            <button
              type="button"
              disabled={!canClickPromote}
              onClick={() => onPromoteStudent(student.id)}
              className="inline-flex items-center gap-2 rounded-lg bg-emerald-700 px-4 py-2.5 text-sm font-bold text-white shadow-sm transition hover:bg-emerald-800 disabled:cursor-not-allowed disabled:bg-slate-300 disabled:text-slate-600"
            >
              <span>Doorstromen naar {progression.nextLevel}</span>
              <ArrowRight className="h-4 w-4" />
            </button>
          )
        ) : null}
      </div>

      {/* 3-Gate Breakdown */}
      <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-3">
        {/* Gate 1 */}
        <div
          className={`rounded-lg border p-3.5 ${
            progression.finalExamEligible
              ? 'border-emerald-200 bg-emerald-50/70'
              : 'border-slate-200 bg-white'
          }`}
        >
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-bold tracking-wide text-slate-500 uppercase">
              Gate 1 · Portfolio & Duur
            </span>
            {progression.finalExamEligible ? (
              <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2 py-0.5 text-[11px] font-semibold text-emerald-800">
                <CheckCircle2 className="h-3 w-3" />
                Voldaan
              </span>
            ) : (
              <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2 py-0.5 text-[11px] font-semibold text-amber-800">
                <Clock className="h-3 w-3" />
                Openstaand
              </span>
            )}
          </div>
          <ul className="mt-2 space-y-1 text-xs text-slate-700">
            <li className="flex items-center justify-between gap-2">
              <span>Wekeneis (≥{rules.min_weeks_on_level} weken):</span>
              <strong
                className={
                  progression.weeksRequirementMet ? 'text-emerald-700' : 'text-amber-700'
                }
              >
                {progression.weeksOnLevel} / {rules.min_weeks_on_level} wkn
              </strong>
            </li>
            <li className="flex items-center justify-between gap-2">
              <span>Portfolio-onderdelen (≥{rules.portfolio_pass_pct}%):</span>
              <strong
                className={
                  progression.allPortfolioItemsPassed ? 'text-emerald-700' : 'text-slate-900'
                }
              >
                {progression.passedItemsCount} / {progression.totalItemsCount} (
                {progression.portfolioCompletionPct}%)
              </strong>
            </li>
          </ul>
        </div>

        {/* Gate 2 */}
        <div
          className={`rounded-lg border p-3.5 ${
            progression.finalExam.passed
              ? 'border-emerald-200 bg-emerald-50/70'
              : progression.finalExam.belowFloorSkills.length > 0 ||
                  (progression.finalExam.complete && !progression.finalExam.passed)
                ? 'border-red-200 bg-red-50/70'
                : 'border-slate-200 bg-white'
          }`}
        >
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-bold tracking-wide text-slate-500 uppercase">
              Gate 2 · Afsluitende Toets
            </span>
            {progression.finalExam.passed ? (
              <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2 py-0.5 text-[11px] font-semibold text-emerald-800">
                <CheckCircle2 className="h-3 w-3" />
                Behaald
              </span>
            ) : progression.finalExam.belowFloorSkills.length > 0 ||
              progression.finalExam.complete ? (
              <span className="inline-flex items-center gap-1 rounded-full bg-red-100 px-2 py-0.5 text-[11px] font-semibold text-red-800">
                <AlertTriangle className="h-3 w-3" />
                Niet behaald
              </span>
            ) : (
              <span className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-semibold text-slate-700">
                {progression.finalExam.enteredCount}/4 ingevuld
              </span>
            )}
          </div>
          <ul className="mt-2 space-y-1 text-xs text-slate-700">
            <li className="flex items-center justify-between gap-2">
              <span>Gemiddelde (≥{rules.final_test_avg_pass_pct}%):</span>
              <strong
                className={
                  progression.finalExam.average !== null
                    ? progression.finalExam.average >= rules.final_test_avg_pass_pct
                      ? 'text-emerald-700'
                      : 'text-red-700'
                    : 'text-slate-500'
                }
              >
                {progression.finalExam.average !== null
                  ? formatPct(progression.finalExam.average)
                  : '—'}
              </strong>
            </li>
            <li className="flex items-center justify-between gap-2">
              <span>Ondergrens (≥{rules.final_test_min_skill_pct}% per skill):</span>
              <strong
                className={
                  progression.finalExam.minSkill !== null
                    ? progression.finalExam.minSkill >= rules.final_test_min_skill_pct
                      ? 'text-emerald-700'
                      : 'text-red-700'
                    : 'text-slate-500'
                }
              >
                {progression.finalExam.minSkill !== null
                  ? `min. ${formatPct(progression.finalExam.minSkill)}`
                  : '—'}
              </strong>
            </li>
          </ul>
        </div>

        {/* Gate 3 */}
        <div
          className={`rounded-lg border p-3.5 ${
            progression.canProgress
              ? 'border-emerald-200 bg-emerald-50/70'
              : 'border-slate-200 bg-white'
          }`}
        >
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-bold tracking-wide text-slate-500 uppercase">
              Gate 3 · Doorstroom
            </span>
            {progression.canProgress ? (
              <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2 py-0.5 text-[11px] font-semibold text-emerald-800">
                <CheckCircle2 className="h-3 w-3" />
                Vrijgegeven
              </span>
            ) : (
              <span className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-semibold text-slate-700">
                Geblokkeerd
              </span>
            )}
          </div>
          <p className="mt-2 text-xs text-slate-700">
            {progression.canProgress
              ? student.levelId === 'c1'
                ? 'Alle eisen voor C1 (Perfectionist) zijn afgerond.'
                : `Klaar voor overstap van ${levelMeta.code} (${levelMeta.name}) naar ${progression.nextLevel}.`
              : `${progression.blockingReasons.length} openstaand${progression.blockingReasons.length === 1 ? ' actiepunt' : 'e actiepunten'} vóór doorstroom naar ${progression.nextLevel}.`}
          </p>
        </div>
      </div>

      {/* Itemized Blocking Reasons */}
      {progression.blockingReasons.length > 0 ? (
        <div className="mt-4 rounded-lg border border-slate-200/80 bg-white/90 p-3.5">
          <h3 className="flex items-center gap-1.5 text-xs font-bold tracking-wide text-slate-700 uppercase">
            <AlertTriangle className="h-3.5 w-3.5 text-amber-600" />
            Openstaande eisen / blokkades ({progression.blockingReasons.length})
          </h3>
          <ul className="mt-2 space-y-1 text-xs text-slate-700">
            {progression.blockingReasons.map((reason, idx) => (
              <li key={`${idx}-${reason}`} className="flex items-start gap-2">
                <span className="mt-1 h-1.5 w-1.5 shrink-0 rounded-full bg-amber-500" />
                <span>{reason}</span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </section>
  );
}

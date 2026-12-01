import { formatPct } from '../../domain/placement';
import type { CurriculumLevelMeta, CurriculumRules, PortfolioCategory } from '../../types/data';
import type {
  ItemEvaluationStatus,
  PortfolioStudentRecord,
  ProgressionStatus,
} from '../../types/state';
import { LevelBadge } from '../shared/LevelBadge';

export interface PortfolioCertificateProps {
  student: PortfolioStudentRecord;
  levelMeta: CurriculumLevelMeta;
  rules: CurriculumRules;
  progression: ProgressionStatus;
}

const CATEGORY_LABELS_NL: Record<PortfolioCategory, string> = {
  basis: 'Basis',
  grammar: 'Grammatica',
  reading_book: 'Boekopdracht',
  skills: 'ERK Vaardigheden',
  speaking: 'Spreken',
  vocabulary: 'Woordenschat',
  writing: 'Schrijven',
};

const STATUS_LABELS_NL: Record<ItemEvaluationStatus, string> = {
  passed: 'Behaald',
  awaiting_defence: 'Wacht op verdediging',
  max_attempts: 'Max. pogingen',
  failed: 'Onvoldoende',
  in_progress: 'In uitvoering',
  not_started: 'Niet gestart',
};

function formatDateDutch(isoOrDate: Date): string {
  return isoOrDate.toLocaleDateString('nl-NL', {
    day: '2-digit',
    month: 'long',
    year: 'numeric',
  });
}

export function PortfolioCertificate({
  student,
  levelMeta,
  rules,
  progression,
}: PortfolioCertificateProps) {
  const issueDate = formatDateDutch(new Date());

  const progressionAdvice = progression.canProgress
    ? student.levelId === 'c1'
      ? 'Niveau C1 (Perfectionist) volledig afgerond (C1 → C2).'
      : `Positief doorstroomadvies: student voldoet aan alle eisen voor doorstroom naar ${progression.nextLevel}.`
    : progression.finalExam.belowFloorSkills.length > 0
      ? `Geen doorstroom: afsluitende toets niet behaald wegens schending van de ${rules.final_test_min_skill_pct}%-ondergrens.`
      : progression.finalExamEligible
        ? `Student is toelaatbaar tot de afsluitende toets op niveau ${levelMeta.code}.`
        : `Student werkt verder op niveau ${levelMeta.code} (${levelMeta.name}) totdat aan alle portfoliovoorschriften en de ${rules.min_weeks_on_level}-wekeneis is voldaan.`;

  return (
    <article
      aria-label="Printbaar Taalportfolio Certificaat"
      className="hidden bg-white text-slate-900 print:block"
    >
      {/* Top Level Accent Bar */}
      <div
        className="mb-4 h-2 w-full rounded-sm"
        style={{ backgroundColor: levelMeta.color }}
      />

      {/* Brand & Document Header */}
      <header className="mb-5 flex items-start justify-between gap-4 border-b-2 border-slate-800 pb-4">
        <div>
          <p className="text-[11px] font-bold tracking-widest text-slate-600 uppercase">
            Engels op Niveau · MBO Niveaugroepenpakket
          </p>
          <h1 className="mt-1 text-2xl font-extrabold tracking-tight text-slate-900">
            Digitaal Taalportfolio & Voortgangscertificaat
          </h1>
          <p className="mt-0.5 text-xs text-slate-600">
            ERK {levelMeta.code} ({levelMeta.name}) · Doorstroomtraject {levelMeta.progression_label}
          </p>
        </div>
        <div className="flex flex-col items-end gap-1.5">
          <LevelBadge level={levelMeta.code} showName size="lg" />
          <span className="text-xs font-medium text-slate-600">Uitgiftedatum: {issueDate}</span>
        </div>
      </header>

      {/* Student Metadata Grid */}
      <section className="print-avoid-break mb-5 rounded-lg border border-slate-300 bg-slate-50 p-3.5">
        <div className="grid grid-cols-3 gap-x-6 gap-y-2 text-xs">
          <div>
            <span className="block text-[10px] font-semibold tracking-wide text-slate-500 uppercase">
              Studentnaam
            </span>
            <span className="text-sm font-bold text-slate-900">{student.name}</span>
          </div>
          <div>
            <span className="block text-[10px] font-semibold tracking-wide text-slate-500 uppercase">
              Studentnummer
            </span>
            <span className="font-semibold text-slate-900">
              {student.studentNumber || '—'}
            </span>
          </div>
          <div>
            <span className="block text-[10px] font-semibold tracking-wide text-slate-500 uppercase">
              Klas / Groep
            </span>
            <span className="font-semibold text-slate-900">{student.group || '—'}</span>
          </div>
          <div>
            <span className="block text-[10px] font-semibold tracking-wide text-slate-500 uppercase">
              Huidig ERK-niveau
            </span>
            <span className="font-semibold text-slate-900">
              {levelMeta.code} — {levelMeta.name} ({levelMeta.progression_label})
            </span>
          </div>
          <div>
            <span className="block text-[10px] font-semibold tracking-wide text-slate-500 uppercase">
              Weken op niveau
            </span>
            <span className="font-semibold text-slate-900">
              {student.weeksOnLevel} weken (eis: ≥{rules.min_weeks_on_level} weken —{' '}
              {progression.weeksRequirementMet ? 'Voldaan' : 'Openstaand'})
            </span>
          </div>
          <div>
            <span className="block text-[10px] font-semibold tracking-wide text-slate-500 uppercase">
              Portfolio voortgang
            </span>
            <span className="font-semibold text-slate-900">
              {progression.passedItemsCount} / {progression.totalItemsCount} onderdelen behaald (
              {progression.portfolioCompletionPct}%)
            </span>
          </div>
        </div>
      </section>

      {/* Portfolio Items Table */}
      <section className="mb-5">
        <h2 className="mb-2 text-sm font-bold tracking-wide text-slate-900 uppercase">
          1. Overzicht Portfolio-onderdelen ({levelMeta.code} {levelMeta.name})
        </h2>
        <table className="w-full border-collapse text-xs">
          <thead>
            <tr className="border-b-2 border-slate-700 bg-slate-100 text-left">
              <th className="px-2 py-1.5 font-bold text-slate-800">Onderdeel</th>
              <th className="px-2 py-1.5 font-bold text-slate-800">Categorie</th>
              <th className="px-2 py-1.5 text-right font-bold text-slate-800">Resultaat</th>
              <th className="px-2 py-1.5 text-center font-bold text-slate-800">Pogingen</th>
              <th className="px-2 py-1.5 font-bold text-slate-800">Status</th>
            </tr>
          </thead>
          <tbody>
            {levelMeta.portfolio_items.map((item) => {
              const evaluation = progression.itemEvaluations[item.id];
              const stateItem = student.items[item.id];
              return (
                <tr key={item.id} className="border-b border-slate-200 align-top">
                  <td className="px-2 py-1.5">
                    <div className="font-semibold text-slate-900">{item.title}</div>
                    {stateItem?.bookTitle ? (
                      <div className="text-[10px] text-slate-600">
                        Boek: {stateItem.bookTitle}
                      </div>
                    ) : null}
                    {evaluation?.subtests && evaluation.subtests.length > 0 ? (
                      <div className="mt-0.5 text-[10px] text-slate-600">
                        {evaluation.subtests
                          .map(
                            (sub) =>
                              `${sub.label}: ${sub.bestScore !== null ? formatPct(sub.bestScore) : '—'}`,
                          )
                          .join(' · ')}
                      </div>
                    ) : null}
                    {evaluation?.oralDefenceRequired ? (
                      <div className="mt-0.5 text-[10px] text-slate-700">
                        Mondelinge verdediging (5 min):{' '}
                        {evaluation.oralDefencePassed ? 'Behaald' : 'Nog niet behaald'}
                      </div>
                    ) : null}
                  </td>
                  <td className="px-2 py-1.5 text-slate-700">
                    {CATEGORY_LABELS_NL[item.category]}
                  </td>
                  <td className="px-2 py-1.5 text-right font-semibold text-slate-900">
                    {evaluation?.effectiveScore !== null && evaluation?.effectiveScore !== undefined
                      ? formatPct(evaluation.effectiveScore)
                      : '—'}
                  </td>
                  <td className="px-2 py-1.5 text-center text-slate-700">
                    {evaluation?.attemptsUsed ?? 0}
                  </td>
                  <td className="px-2 py-1.5">
                    <span
                      className={`inline-block rounded px-1.5 py-0.5 text-[10px] font-bold ${
                        evaluation?.passed
                          ? 'bg-emerald-100 text-emerald-900'
                          : evaluation?.status === 'awaiting_defence'
                            ? 'bg-amber-100 text-amber-900'
                            : evaluation?.status === 'failed' ||
                                evaluation?.status === 'max_attempts'
                              ? 'bg-red-100 text-red-900'
                              : 'bg-slate-100 text-slate-700'
                      }`}
                    >
                      {evaluation ? STATUS_LABELS_NL[evaluation.status] : 'Niet gestart'}
                    </span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </section>

      {/* 4-Skill Final Exam Table */}
      <section className="print-avoid-break mb-5">
        <h2 className="mb-2 text-sm font-bold tracking-wide text-slate-900 uppercase">
          2. Afsluitende Toets {levelMeta.code} (Cesuur: gem. ≥{rules.final_test_avg_pass_pct}%,
          ondergrens ≥{rules.final_test_min_skill_pct}%)
        </h2>
        <table className="w-full border-collapse text-xs">
          <thead>
            <tr className="border-b-2 border-slate-700 bg-slate-100 text-left">
              <th className="px-2 py-1.5 font-bold text-slate-800">Vaardigheid</th>
              <th className="px-2 py-1.5 font-bold text-slate-800">Toetsvorm</th>
              <th className="px-2 py-1.5 text-right font-bold text-slate-800">Hoogste score</th>
              <th className="px-2 py-1.5 text-center font-bold text-slate-800">Pogingen</th>
              <th className="px-2 py-1.5 font-bold text-slate-800">Ondergrens (≥40%)</th>
            </tr>
          </thead>
          <tbody>
            {levelMeta.final_test_skills.map((skill) => {
              const bestScore = progression.finalExam.effectiveScores[skill.id];
              const attemptsCount = student.finalExam.skills[skill.id]?.attempts.length ?? 0;
              const isBelowFloor = progression.finalExam.belowFloorSkills.includes(skill.id);
              return (
                <tr key={skill.id} className="border-b border-slate-200">
                  <td className="px-2 py-1.5 font-semibold text-slate-900">{skill.name}</td>
                  <td className="px-2 py-1.5 text-slate-700">{skill.format}</td>
                  <td className="px-2 py-1.5 text-right font-semibold text-slate-900">
                    {bestScore !== null ? formatPct(bestScore) : '—'}
                  </td>
                  <td className="px-2 py-1.5 text-center text-slate-700">{attemptsCount}</td>
                  <td className="px-2 py-1.5">
                    {bestScore === null ? (
                      <span className="text-slate-500">Nog niet ingevuld</span>
                    ) : isBelowFloor ? (
                      <span className="font-bold text-red-800">
                        Ondergrens geschonden (&lt;{rules.final_test_min_skill_pct}%)
                      </span>
                    ) : (
                      <span className="font-semibold text-emerald-800">Voldaan</span>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
          <tfoot>
            <tr className="border-t-2 border-slate-700 bg-slate-50 font-bold">
              <td className="px-2 py-2" colSpan={2}>
                Eindgemiddelde Afsluitende Toets (onafgerond)
              </td>
              <td className="px-2 py-2 text-right">
                {progression.finalExam.average !== null
                  ? formatPct(progression.finalExam.average)
                  : '—'}
              </td>
              <td className="px-2 py-2 text-center">
                {progression.finalExam.enteredCount}/4
              </td>
              <td className="px-2 py-2">
                {progression.finalExam.passed
                  ? 'Behaald'
                  : progression.finalExam.belowFloorSkills.length > 0
                    ? 'Gezakt (ondergrens <40%)'
                    : progression.finalExam.complete
                      ? 'Gezakt (gem. <70%)'
                      : 'Incompleet'}
              </td>
            </tr>
          </tfoot>
        </table>
      </section>

      {/* Doorstroom Advice */}
      <section className="print-avoid-break mb-6 rounded-lg border border-slate-300 bg-slate-50 p-3.5">
        <h2 className="text-xs font-bold tracking-wide text-slate-800 uppercase">
          3. Doorstroomadvies
        </h2>
        <p className="mt-1 text-xs font-semibold text-slate-900">{progressionAdvice}</p>
        {progression.blockingReasons.length > 0 ? (
          <ul className="mt-2 list-disc space-y-0.5 pl-4 text-[11px] text-slate-700">
            {progression.blockingReasons.map((reason, idx) => (
              <li key={`${idx}-${reason}`}>{reason}</li>
            ))}
          </ul>
        ) : null}
      </section>

      {/* Signature Lines */}
      <section className="print-avoid-break mt-8 grid grid-cols-3 gap-8 pt-2 text-xs">
        <div>
          <div className="h-10 border-b border-slate-700" />
          <p className="mt-1.5 font-semibold text-slate-800">Handtekening Student</p>
          <p className="text-[10px] text-slate-600">{student.name}</p>
        </div>
        <div>
          <div className="h-10 border-b border-slate-700" />
          <p className="mt-1.5 font-semibold text-slate-800">Handtekening Docent</p>
          <p className="text-[10px] text-slate-600">Beoordelaar Engels</p>
        </div>
        <div>
          <div className="h-10 border-b border-slate-700" />
          <p className="mt-1.5 font-semibold text-slate-800">Datum</p>
          <p className="text-[10px] text-slate-600">{issueDate}</p>
        </div>
      </section>

      {/* License & Originality Footer */}
      <footer className="mt-8 border-t border-slate-300 pt-2.5 text-center text-[10px] text-slate-500">
        Engels op Niveau · MBO Niveaugroepenpakket (ERK A2–C1) · CC BY-SA 4.0 · 100% Eigen &
        Rechtenvrij
      </footer>
    </article>
  );
}

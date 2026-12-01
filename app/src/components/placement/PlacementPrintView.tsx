import { getPlacementTrackMeta } from '../../data/loader';
import {
  calculatePlacement,
  formatPct,
  getEffectivePlacementLevel,
  summarizeGroupDistribution,
} from '../../domain/placement';
import type {
  CefrCode,
  CurriculumMeta,
  PlacementMeta,
  PlacementTrackId,
} from '../../types/data';
import type { PlacementStudentRecord } from '../../types/state';
import { LevelBadge } from '../shared/LevelBadge';

export interface PlacementPrintViewProps {
  curriculum: CurriculumMeta;
  placementMeta: PlacementMeta;
  activeTrackId: PlacementTrackId;
  students: PlacementStudentRecord[];
}

function formatExactPct(value: number): string {
  const rounded2 = Math.round(value * 100) / 100;
  if ((value < 70 && rounded2 >= 70) || (value < 50 && rounded2 >= 50)) {
    return formatPct(value, 4);
  }
  return formatPct(value, 2);
}

const PRINT_GROUP_CARDS: ReadonlyArray<{
  code: CefrCode;
  name: string;
  capacityHint: string;
  color: string;
  bg: string;
  border: string;
}> = [
  {
    code: 'A2',
    name: 'Starters',
    capacityHint: 'Advies max. 16–20',
    color: '#D97706',
    bg: '#FEF3C7',
    border: '#F59E0B',
  },
  {
    code: 'B1',
    name: 'Apprentice',
    capacityHint: 'Advies max. 24–26',
    color: '#15803D',
    bg: '#DCFCE7',
    border: '#22C55E',
  },
  {
    code: 'B2',
    name: 'Mastery',
    capacityHint: 'Advies max. 24–26',
    color: '#1D4ED8',
    bg: '#DBEAFE',
    border: '#3B82F6',
  },
  {
    code: 'C1',
    name: 'Perfectionist',
    capacityHint: 'Topgroep / Tweetalig',
    color: '#6D28D9',
    bg: '#EDE9FE',
    border: '#8B5CF6',
  },
];

export function PlacementPrintView({
  curriculum,
  placementMeta,
  activeTrackId,
  students,
}: PlacementPrintViewProps) {
  const distribution = summarizeGroupDistribution(students);
  const activeTrack = getPlacementTrackMeta(activeTrackId, placementMeta);
  const printDate = new Intl.DateTimeFormat('nl-NL', {
    day: '2-digit',
    month: 'long',
    year: 'numeric',
  }).format(new Date());

  return (
    <section
      aria-label="Printoverzicht Niveaumeting en Plaatsing"
      className="hidden bg-white text-slate-900 print:block"
    >
      {/* Print Header */}
      <header
        className="print-avoid-break mb-5 flex items-start justify-between gap-4 border-b-2 pb-3"
        style={{ borderColor: '#1E3A5F' }}
      >
        <div>
          <p
            className="text-[11px] font-bold tracking-wider uppercase"
            style={{ color: '#1E3A5F' }}
          >
            MBO Niveaugroepenpakket · ERK A2, B1, B2 &amp; C1
          </p>
          <h1 className="mt-0.5 text-xl font-extrabold text-slate-900">
            Engels op Niveau — Niveaumeting &amp; Plaatsingsoverzicht
          </h1>
          <p className="mt-1 text-xs text-slate-600">
            Instapmeting ({placementMeta.duration_weeks} weken) · Actieve track: {activeTrack.name}
          </p>
        </div>
        <div className="text-right text-xs text-slate-700">
          <p className="font-semibold">Datum: {printDate}</p>
          <p>Totaal studenten: {distribution.total}</p>
          <p>
            Geplaatst: {distribution.total - distribution.incomplete} · Incompleet:{' '}
            {distribution.incomplete}
          </p>
        </div>
      </header>

      {/* Group Distribution Summary */}
      <div className="print-avoid-break mb-5">
        <h2 className="mb-2 text-xs font-bold tracking-wide text-slate-700 uppercase">
          Groepsverdeling (op basis van geplaatst niveau)
        </h2>
        <div className="grid grid-cols-5 gap-2">
          {PRINT_GROUP_CARDS.map((card) => (
            <div
              key={card.code}
              className="rounded-lg border p-2.5"
              style={{
                backgroundColor: card.bg,
                borderColor: card.border,
              }}
            >
              <div className="flex items-baseline justify-between">
                <span className="text-xs font-bold" style={{ color: card.color }}>
                  {card.code} · {card.name}
                </span>
                <span className="text-lg font-extrabold" style={{ color: card.color }}>
                  {distribution[card.code]}
                </span>
              </div>
              <p className="mt-0.5 text-[10px] text-slate-700">{card.capacityHint}</p>
            </div>
          ))}
          <div className="rounded-lg border border-slate-300 bg-slate-50 p-2.5">
            <div className="flex items-baseline justify-between">
              <span className="text-xs font-bold text-slate-700">Incompleet</span>
              <span className="text-lg font-extrabold text-slate-800">
                {distribution.incomplete}
              </span>
            </div>
            <p className="mt-0.5 text-[10px] text-slate-600">Wacht op 4/4 scores</p>
          </div>
        </div>
      </div>

      {/* Decision Rules Reference */}
      <div
        className="print-avoid-break mb-5 rounded-lg border px-3 py-2 text-[11px] text-slate-700"
        style={{ backgroundColor: '#EFF6FF', borderColor: '#BFDBFE' }}
      >
        <p className="font-semibold" style={{ color: '#1E3A5F' }}>
          Beslisregels Niveaumeting (exact onafgerond gemiddelde over 4 vaardigheden):
        </p>
        <p className="mt-0.5">
          <strong>Track Regulier (B1):</strong> &lt;50% → A2 · 50–69,99% → B1 · ≥70% → B2
          <span className="mx-2 text-slate-400">|</span>
          <strong>Track Hoog / Tweetalig (B2):</strong> &lt;50% → B1 · 50–69,99% → B2 · ≥70% → C1
        </p>
      </div>

      {/* Full Student Table */}
      <table className="w-full border-collapse text-left text-[11px]">
        <thead>
          <tr className="border-b-2 border-slate-300 bg-slate-100 text-slate-800">
            <th className="px-1.5 py-2 font-bold">#</th>
            <th className="px-1.5 py-2 font-bold">Student</th>
            <th className="px-1.5 py-2 font-bold">Track</th>
            <th className="px-1.5 py-2 text-right font-bold">Lezen</th>
            <th className="px-1.5 py-2 text-right font-bold">Luisteren</th>
            <th className="px-1.5 py-2 text-right font-bold">Schrijven</th>
            <th className="px-1.5 py-2 text-right font-bold">Spreken</th>
            <th className="px-1.5 py-2 text-right font-bold">Gem.</th>
            <th className="px-1.5 py-2 font-bold">Advies</th>
            <th className="px-1.5 py-2 font-bold">Geplaatst</th>
            <th className="px-1.5 py-2 font-bold">Signalering &amp; Notitie</th>
          </tr>
        </thead>
        <tbody>
          {students.length === 0 ? (
            <tr>
              <td colSpan={11} className="border-b border-slate-200 px-2 py-4 text-center text-slate-500">
                Geen studenten opgenomen in het plaatsingsoverzicht.
              </td>
            </tr>
          ) : (
            students.map((student, index) => {
              const result = calculatePlacement(student.trackId, student.scores);
              const effectiveLevel = getEffectivePlacementLevel(student);
              const metaParts = [student.studentNumber, student.group].filter(Boolean);

              return (
                <tr
                  key={student.id}
                  className="print-avoid-break border-b border-slate-200 align-top"
                >
                  <td className="px-1.5 py-2 text-slate-500">{index + 1}</td>
                  <td className="px-1.5 py-2">
                    <div className="font-semibold text-slate-900">
                      {student.name.trim() || '(Naamloos)'}
                    </div>
                    {metaParts.length > 0 ? (
                      <div className="text-[10px] text-slate-500">{metaParts.join(' · ')}</div>
                    ) : null}
                  </td>
                  <td className="px-1.5 py-2 whitespace-nowrap text-slate-700">
                    {student.trackId === 'regulier_b1' ? 'Regulier (B1)' : 'Hoog (B2)'}
                  </td>
                  <td className="px-1.5 py-2 text-right tabular-nums">
                    {student.scores.reading !== null ? formatExactPct(student.scores.reading) : '—'}
                  </td>
                  <td className="px-1.5 py-2 text-right tabular-nums">
                    {student.scores.listening !== null
                      ? formatExactPct(student.scores.listening)
                      : '—'}
                  </td>
                  <td className="px-1.5 py-2 text-right tabular-nums">
                    {student.scores.writing !== null ? formatExactPct(student.scores.writing) : '—'}
                  </td>
                  <td className="px-1.5 py-2 text-right tabular-nums">
                    {student.scores.speaking !== null
                      ? formatExactPct(student.scores.speaking)
                      : '—'}
                  </td>
                  <td className="px-1.5 py-2 text-right font-semibold tabular-nums">
                    {result.complete && result.average !== null
                      ? formatExactPct(result.average)
                      : `Incompleet (${result.enteredCount}/4)`}
                  </td>
                  <td className="px-1.5 py-2">
                    {result.recommendedLevel ? (
                      <LevelBadge level={result.recommendedLevel} size="sm" />
                    ) : (
                      <span className="text-slate-400">—</span>
                    )}
                  </td>
                  <td className="px-1.5 py-2">
                    {effectiveLevel ? (
                      <div className="flex flex-col items-start gap-0.5">
                        <LevelBadge level={effectiveLevel} size="sm" />
                        {student.overrideLevel ? (
                          <span className="text-[9px] font-semibold text-indigo-800">
                            Handmatig aangepast
                          </span>
                        ) : null}
                      </div>
                    ) : (
                      <span className="text-slate-400">—</span>
                    )}
                  </td>
                  <td className="px-1.5 py-2 text-[10px] text-slate-700">
                    {result.warnings.length > 0 ? (
                      <div className="space-y-0.5">
                        {result.warnings.includes('borderline') ? (
                          <span className="mr-1 inline-block rounded bg-amber-100 px-1.5 py-0.5 font-semibold text-amber-900">
                            Grensgeval
                          </span>
                        ) : null}
                        {result.warnings.includes('skewed_profile') ? (
                          <span className="inline-block rounded bg-red-100 px-1.5 py-0.5 font-semibold text-red-900">
                            Scheef profiel
                          </span>
                        ) : null}
                      </div>
                    ) : null}
                    {student.overrideNote.trim() ? (
                      <p className="mt-0.5 text-slate-700">{student.overrideNote.trim()}</p>
                    ) : result.warnings.length === 0 ? (
                      <span className="text-slate-400">—</span>
                    ) : null}
                  </td>
                </tr>
              );
            })
          )}
        </tbody>
      </table>

      {/* Print Footer */}
      <footer className="print-avoid-break mt-6 flex items-center justify-between border-t border-slate-300 pt-2.5 text-[10px] text-slate-500">
        <span>
          Engels op Niveau — Generiek MBO Niveaugroepenpakket ({curriculum.package.version})
        </span>
        <span>
          Lesmateriaal: {curriculum.package.license_content} · Software:{' '}
          {curriculum.package.license_code}
        </span>
      </footer>
    </section>
  );
}

import { AlertTriangle, CheckCircle2, Info, Lock, X } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import type { IndexedRubric, RubricSection } from '../../types/data';
import type { RubricCriterionSelection, RubricScoringSnapshot } from '../../types/state';
import { LevelBadge } from './LevelBadge';

export interface RubricModalProps {
  isOpen: boolean;
  rubric: IndexedRubric;
  isFallback?: boolean;
  readOnly?: boolean;
  attemptNumber?: number;
  maxAttempts?: number;
  initialSnapshot?: RubricScoringSnapshot | null;
  itemTitle?: string;
  onClose: () => void;
  onSave: (snapshot: RubricScoringSnapshot, note: string) => void;
}

const SECTION_LABELS: Record<RubricSection, string> = {
  general: 'Algemeen',
  script: 'Script & Voorbereiding',
  live: 'Live Uitvoering',
  prep: 'Voorbereiding',
  written: 'Schriftelijk Verslag',
  defence: 'Mondelinge Verdediging',
};

function buildInitialBandMap(
  rubric: IndexedRubric,
  initialSnapshot?: RubricScoringSnapshot | null,
): Record<number, number> {
  const map: Record<number, number> = {};
  if (!initialSnapshot) {
    return map;
  }
  rubric.criteria.forEach((criterion, criterionIndex) => {
    const match = initialSnapshot.selections.find(
      (sel) => sel.criterionName === criterion.name,
    );
    if (!match) {
      return;
    }
    const bandIndex = criterion.bands.findIndex(
      (band) => band.points === match.points && band.label === match.bandLabel,
    );
    if (bandIndex >= 0) {
      map[criterionIndex] = bandIndex;
    } else {
      const pointsIndex = criterion.bands.findIndex((band) => band.points === match.points);
      if (pointsIndex >= 0) {
        map[criterionIndex] = pointsIndex;
      }
    }
  });
  return map;
}

export function RubricModal({
  isOpen,
  rubric,
  isFallback = false,
  readOnly = false,
  attemptNumber,
  maxAttempts = 4,
  initialSnapshot = null,
  itemTitle,
  onClose,
  onSave,
}: RubricModalProps) {
  const [selectedBands, setSelectedBands] = useState<Record<number, number>>(() =>
    buildInitialBandMap(rubric, initialSnapshot),
  );
  const [note, setNote] = useState('');

  useEffect(() => {
    if (isOpen) {
      setSelectedBands(buildInitialBandMap(rubric, initialSnapshot));
      setNote('');
    }
  }, [isOpen, rubric, initialSnapshot]);

  useEffect(() => {
    if (!isOpen) {
      return;
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        onClose();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isOpen, onClose]);

  const totalCriteria = rubric.criteria.length;

  const { selectedCount, totalPoints, sectionSummaries, hasWeightedSections } = useMemo(() => {
    let count = 0;
    let earned = 0;
    const sectionOrder: RubricSection[] = [];
    const sectionMap = new Map<RubricSection, { earned: number; max: number }>();

    rubric.criteria.forEach((criterion, idx) => {
      const section: RubricSection = criterion.section ?? 'general';
      if (!sectionMap.has(section)) {
        sectionOrder.push(section);
        sectionMap.set(section, { earned: 0, max: 0 });
      }
      const bucket = sectionMap.get(section)!;
      bucket.max += criterion.max_points;

      const bandIdx = selectedBands[idx];
      if (bandIdx !== undefined && criterion.bands[bandIdx]) {
        const pts = criterion.bands[bandIdx].points;
        count += 1;
        earned += pts;
        bucket.earned += pts;
      }
    });

    const summaries = sectionOrder.map((sec) => ({
      section: sec,
      label: SECTION_LABELS[sec],
      earned: sectionMap.get(sec)!.earned,
      max: sectionMap.get(sec)!.max,
    }));

    const weighted = summaries.some((s) => s.section !== 'general');

    return {
      selectedCount: count,
      totalPoints: earned,
      sectionSummaries: summaries,
      hasWeightedSections: weighted,
    };
  }, [rubric.criteria, selectedBands]);

  if (!isOpen) {
    return null;
  }

  const remainingCriteria = totalCriteria - selectedCount;
  const allSelected = totalCriteria > 0 && remainingCriteria === 0;
  const scorePct =
    rubric.total_points > 0 ? Number(((totalPoints / rubric.total_points) * 100).toFixed(2)) : 0;
  const passesThreshold = scorePct >= 70;

  const handleSelectBand = (criterionIndex: number, bandIndex: number) => {
    if (readOnly) {
      return;
    }
    setSelectedBands((prev) => ({
      ...prev,
      [criterionIndex]: bandIndex,
    }));
  };

  const handleSave = () => {
    if (readOnly || !allSelected) {
      return;
    }
    const selections: RubricCriterionSelection[] = rubric.criteria.map((criterion, idx) => {
      const band = criterion.bands[selectedBands[idx]];
      return {
        criterionName: criterion.name,
        section: criterion.section,
        maxPoints: criterion.max_points,
        points: band.points,
        bandLabel: band.label,
      };
    });

    const snapshot: RubricScoringSnapshot = {
      rubricId: rubric.id,
      isFallback: isFallback || undefined,
      totalPoints,
      selections,
      scoredAt: new Date().toISOString(),
    };
    onSave(snapshot, note.trim());
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 p-4 backdrop-blur-xs print:hidden"
      onClick={onClose}
      role="presentation"
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="rubric-modal-title"
        className="flex max-h-[92vh] w-full max-w-4xl flex-col overflow-hidden rounded-xl bg-white shadow-2xl ring-1 ring-slate-200"
        onClick={(event) => event.stopPropagation()}
      >
        {/* Header */}
        <div className="flex items-start justify-between gap-4 border-b border-slate-200 bg-slate-50 px-6 py-4">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              {rubric.level_id !== 'niveaumeting' ? (
                <LevelBadge level={rubric.level_id} showName size="sm" />
              ) : (
                <span className="inline-flex items-center rounded-full bg-slate-800 px-2.5 py-0.5 text-xs font-semibold text-white">
                  Niveaumeting
                </span>
              )}
              {attemptNumber !== undefined ? (
                <span className="inline-flex items-center rounded-full bg-indigo-50 px-2.5 py-0.5 text-xs font-medium text-indigo-800 ring-1 ring-indigo-200">
                  Poging {attemptNumber} van {maxAttempts}
                </span>
              ) : null}
              <span className="text-xs font-medium text-slate-500">
                Totaal: {rubric.total_points} punten · Cesuur ≥ 70%
              </span>
            </div>
            <h2 id="rubric-modal-title" className="text-lg font-bold text-slate-900">
              {rubric.title}
            </h2>
            {itemTitle && itemTitle !== rubric.title ? (
              <p className="text-xs text-slate-600">{itemTitle}</p>
            ) : null}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Sluiten"
            className="rounded-lg p-1.5 text-slate-500 transition hover:bg-slate-200 hover:text-slate-800"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Banners & Section Summary */}
        <div className="space-y-2 border-b border-slate-100 bg-white px-6 py-3">
          {isFallback ? (
            <div className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
              <Info className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" />
              <span>
                <strong>Gestructureerde fallback-rubric (100 punten):</strong> de volledige
                niveauspecifieke rubric wordt automatisch ingeladen zodra het inhoudspakket voor dit
                niveau is gegenereerd.
              </span>
            </div>
          ) : null}

          {readOnly ? (
            <div className="flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-700">
              <Lock className="h-4 w-4 shrink-0 text-slate-500" />
              <span>
                Alleen-lezen weergave — schakel naar <strong>Docent</strong> om een beoordeling op
                te slaan.
              </span>
            </div>
          ) : null}

          {hasWeightedSections ? (
            <div className="flex flex-wrap items-center gap-2">
              {sectionSummaries.map((summary) => (
                <span
                  key={summary.section}
                  className="inline-flex items-center gap-1.5 rounded-md border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-800"
                >
                  <span>{summary.label}:</span>
                  <strong className="text-indigo-700">
                    {summary.earned}/{summary.max} pt
                  </strong>
                </span>
              ))}
            </div>
          ) : null}
        </div>

        {/* Criteria Body */}
        <div className="flex-1 space-y-5 overflow-y-auto px-6 py-5">
          {rubric.criteria.map((criterion, criterionIndex) => {
            const selectedBandIndex = selectedBands[criterionIndex];
            const selectedBand =
              selectedBandIndex !== undefined ? criterion.bands[selectedBandIndex] : null;

            return (
              <section
                key={`${criterion.name}-${criterionIndex}`}
                className="rounded-xl border border-slate-200 bg-slate-50/50 p-4"
              >
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="text-sm font-semibold text-slate-900">
                      {criterionIndex + 1}. {criterion.name}
                    </h3>
                    {criterion.section && criterion.section !== 'general' ? (
                      <span className="rounded bg-indigo-100 px-2 py-0.5 text-[11px] font-semibold text-indigo-800">
                        {SECTION_LABELS[criterion.section]}
                      </span>
                    ) : null}
                  </div>
                  <span
                    className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                      selectedBand
                        ? 'bg-emerald-100 text-emerald-800'
                        : 'bg-slate-200 text-slate-700'
                    }`}
                  >
                    {selectedBand ? `${selectedBand.points}` : '—'} / {criterion.max_points} pt
                  </span>
                </div>

                <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
                  {criterion.bands.map((band, bandIndex) => {
                    const isSelected = selectedBandIndex === bandIndex;
                    return (
                      <button
                        key={`${band.label}-${band.points}-${bandIndex}`}
                        type="button"
                        disabled={readOnly}
                        aria-pressed={isSelected}
                        data-testid={`rubric-band-${criterionIndex}-${bandIndex}`}
                        data-points={band.points}
                        onClick={() => handleSelectBand(criterionIndex, bandIndex)}
                        className={`flex flex-col rounded-lg border p-3 text-left transition ${
                          isSelected
                            ? 'border-indigo-600 bg-indigo-50 ring-2 ring-indigo-500/30'
                            : 'border-slate-200 bg-white hover:border-indigo-300 hover:bg-slate-50'
                        } ${readOnly ? 'cursor-default opacity-85' : ''}`}
                      >
                        <div className="mb-1.5 flex items-center justify-between gap-2">
                          <span
                            className={`text-xs font-bold ${
                              isSelected ? 'text-indigo-900' : 'text-slate-800'
                            }`}
                          >
                            {band.label}
                          </span>
                          <span
                            className={`rounded px-1.5 py-0.5 text-xs font-bold ${
                              isSelected
                                ? 'bg-indigo-600 text-white'
                                : 'bg-slate-100 text-slate-700'
                            }`}
                          >
                            {band.points} pt
                          </span>
                        </div>
                        <p className="text-xs leading-relaxed text-slate-600">
                          {band.description}
                        </p>
                      </button>
                    );
                  })}
                </div>
              </section>
            );
          })}

          {!readOnly ? (
            <div className="rounded-xl border border-slate-200 bg-white p-4">
              <label
                htmlFor="rubric-assessor-note"
                className="mb-1.5 block text-xs font-semibold text-slate-700"
              >
                Feedback / docentnotitie (optioneel)
              </label>
              <textarea
                id="rubric-assessor-note"
                rows={2}
                value={note}
                onChange={(event) => setNote(event.target.value)}
                placeholder="Noteer sterke punten of concrete vervolgstappen voor de student..."
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20 focus:outline-none"
              />
            </div>
          ) : null}
        </div>

        {/* Sticky Footer */}
        <div className="flex flex-wrap items-center justify-between gap-4 border-t border-slate-200 bg-slate-50 px-6 py-4">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2.5">
              <span className="text-sm font-semibold text-slate-700">Totaalscore:</span>
              <span className="text-xl font-extrabold text-slate-900">
                {totalPoints} / {rubric.total_points} ({scorePct}%)
              </span>
              {allSelected ? (
                passesThreshold ? (
                  <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2.5 py-0.5 text-xs font-semibold text-emerald-800">
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    Voldoende (≥70%)
                  </span>
                ) : (
                  <span className="inline-flex items-center gap-1 rounded-full bg-red-100 px-2.5 py-0.5 text-xs font-semibold text-red-800">
                    <AlertTriangle className="h-3.5 w-3.5" />
                    Onvoldoende (&lt;70%)
                  </span>
                )
              ) : (
                <span className="text-xs font-medium text-amber-700">
                  Nog {remainingCriteria} van {totalCriteria} criteria te selecteren
                </span>
              )}
            </div>
            <div className="h-2 w-64 overflow-hidden rounded-full bg-slate-200">
              <div
                className={`h-full transition-all ${
                  passesThreshold ? 'bg-emerald-600' : 'bg-amber-500'
                }`}
                style={{ width: `${Math.min(100, Math.max(0, scorePct))}%` }}
              />
            </div>
          </div>

          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 transition hover:bg-slate-100"
            >
              {readOnly ? 'Sluiten' : 'Annuleren'}
            </button>
            <button
              type="button"
              data-testid="rubric-save-btn"
              disabled={readOnly || !allSelected}
              onClick={handleSave}
              className="rounded-lg bg-indigo-700 px-4 py-2 text-sm font-semibold text-white shadow-xs transition hover:bg-indigo-800 disabled:cursor-not-allowed disabled:bg-slate-300 disabled:text-slate-500"
            >
              Score opslaan ({scorePct}%)
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

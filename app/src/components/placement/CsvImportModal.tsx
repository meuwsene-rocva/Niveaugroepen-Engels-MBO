import { AlertTriangle, CheckCircle2, FileSpreadsheet, X } from 'lucide-react';
import { useEffect } from 'react';
import type { CsvParseResult } from '../../domain/csv';
import {
  calculatePlacement,
  formatPct,
  getEffectivePlacementLevel,
} from '../../domain/placement';
import type { PlacementTrackId } from '../../types/data';
import type { PlacementStudentRecord } from '../../types/state';
import { LevelBadge } from '../shared/LevelBadge';

export interface CsvImportModalProps {
  isOpen: boolean;
  fileName: string;
  parseResult: CsvParseResult | null;
  defaultTrackId: PlacementTrackId;
  onClose: () => void;
  onConfirm: (rows: PlacementStudentRecord[]) => void;
}

function formatExactPct(value: number): string {
  const rounded2 = Math.round(value * 100) / 100;
  if ((value < 70 && rounded2 >= 70) || (value < 50 && rounded2 >= 50)) {
    return formatPct(value, 4);
  }
  return formatPct(value, 2);
}

export function CsvImportModal({
  isOpen,
  fileName,
  parseResult,
  defaultTrackId,
  onClose,
  onConfirm,
}: CsvImportModalProps) {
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

  if (!isOpen || !parseResult) {
    return null;
  }

  const { rows, errors, delimiter, totalDataRows } = parseResult;
  const defaultTrackLabel =
    defaultTrackId === 'regulier_b1'
      ? 'Track Regulier (B1)'
      : 'Track Hoog / Tweetalig (B2)';

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 p-4 backdrop-blur-xs print:hidden"
      onClick={onClose}
      role="presentation"
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="csv-import-modal-title"
        className="flex max-h-[90vh] w-full max-w-5xl flex-col overflow-hidden rounded-xl bg-white shadow-2xl ring-1 ring-slate-200"
        onClick={(event) => event.stopPropagation()}
      >
        {/* Modal Header */}
        <div className="flex items-start justify-between gap-4 border-b border-slate-200 bg-slate-50 px-6 py-4">
          <div className="flex items-start gap-3">
            <div
              className="mt-0.5 flex h-10 w-10 shrink-0 items-center justify-center rounded-lg text-white"
              style={{ backgroundColor: '#1E3A5F' }}
            >
              <FileSpreadsheet className="h-5 w-5" />
            </div>
            <div>
              <h2 id="csv-import-modal-title" className="text-lg font-bold text-slate-900">
                CSV-import voorvertoning
              </h2>
              <p className="mt-0.5 text-xs text-slate-600">
                Bestand: <strong className="text-slate-800">{fileName}</strong> · Scheidingsteken:{' '}
                <strong className="text-slate-800">
                  {delimiter === ';' ? 'puntkomma (;)' : 'komma (,)'}
                </strong>{' '}
                · Standaardtrack: <strong className="text-slate-800">{defaultTrackLabel}</strong>
              </p>
            </div>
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

        {/* Summary Badges */}
        <div className="flex flex-wrap items-center gap-3 border-b border-slate-100 bg-white px-6 py-3 text-xs">
          <span className="inline-flex items-center gap-1.5 rounded-full bg-slate-100 px-3 py-1 font-semibold text-slate-700">
            Gelezen datarijen: {totalDataRows}
          </span>
          <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-100 px-3 py-1 font-semibold text-emerald-800">
            <CheckCircle2 className="h-3.5 w-3.5" />
            Geldig om te importeren: {rows.length}
          </span>
          {errors.length > 0 ? (
            <span className="inline-flex items-center gap-1.5 rounded-full bg-red-100 px-3 py-1 font-semibold text-red-800">
              <AlertTriangle className="h-3.5 w-3.5" />
              Regels met fouten: {errors.length}
            </span>
          ) : null}
        </div>

        {/* Scrollable Content */}
        <div className="flex-1 space-y-5 overflow-y-auto px-6 py-5">
          {/* Line-Numbered Errors */}
          {errors.length > 0 ? (
            <div
              role="alert"
              className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-900"
            >
              <div className="flex items-center gap-2 font-bold text-red-800">
                <AlertTriangle className="h-4 w-4 shrink-0" />
                <span>
                  {errors.length} {errors.length === 1 ? 'regel bevat' : 'regels bevatten'} fouten
                  en {errors.length === 1 ? 'wordt' : 'worden'} overgeslagen:
                </span>
              </div>
              <ul className="mt-2.5 max-h-40 space-y-1.5 overflow-y-auto text-xs">
                {errors.map((err, idx) => (
                  <li
                    key={`${err.lineNumber}-${idx}`}
                    className="rounded-md border border-red-200/80 bg-white/80 px-2.5 py-1.5"
                  >
                    <span className="font-bold text-red-800">Regel {err.lineNumber}:</span>{' '}
                    <span>{err.message}</span>
                    {err.rawLine ? (
                      <div className="mt-0.5 truncate font-mono text-[11px] text-slate-500">
                        {err.rawLine}
                      </div>
                    ) : null}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}

          {/* Valid Rows Preview Table */}
          {rows.length > 0 ? (
            <div>
              <h3 className="mb-2.5 text-sm font-bold text-slate-800">
                Voorvertoning geldige studenten ({rows.length})
              </h3>
              <div className="overflow-x-auto rounded-xl border border-slate-200">
                <table className="w-full border-collapse text-left text-xs">
                  <thead>
                    <tr className="border-b border-slate-200 bg-slate-50 text-slate-700">
                      <th className="px-3 py-2 font-semibold">Naam</th>
                      <th className="px-3 py-2 font-semibold">Track</th>
                      <th className="px-2.5 py-2 text-right font-semibold">Lezen</th>
                      <th className="px-2.5 py-2 text-right font-semibold">Luisteren</th>
                      <th className="px-2.5 py-2 text-right font-semibold">Schrijven</th>
                      <th className="px-2.5 py-2 text-right font-semibold">Spreken</th>
                      <th className="px-3 py-2 text-right font-semibold">Gem. (exact)</th>
                      <th className="px-3 py-2 font-semibold">Niveau</th>
                      <th className="px-3 py-2 font-semibold">Signalering</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {rows.map((row) => {
                      const calc = calculatePlacement(row.trackId, row.scores);
                      const effectiveLevel = getEffectivePlacementLevel(row);
                      const metaSub = [row.studentNumber, row.group].filter(Boolean).join(' · ');

                      return (
                        <tr key={row.id} className="hover:bg-slate-50/70">
                          <td className="px-3 py-2">
                            <div className="font-semibold text-slate-900">{row.name}</div>
                            {metaSub ? (
                              <div className="text-[11px] text-slate-500">{metaSub}</div>
                            ) : null}
                          </td>
                          <td className="px-3 py-2 whitespace-nowrap text-slate-700">
                            {row.trackId === 'regulier_b1' ? 'Regulier (B1)' : 'Hoog (B2)'}
                          </td>
                          <td className="px-2.5 py-2 text-right tabular-nums text-slate-800">
                            {row.scores.reading !== null ? formatExactPct(row.scores.reading) : '—'}
                          </td>
                          <td className="px-2.5 py-2 text-right tabular-nums text-slate-800">
                            {row.scores.listening !== null
                              ? formatExactPct(row.scores.listening)
                              : '—'}
                          </td>
                          <td className="px-2.5 py-2 text-right tabular-nums text-slate-800">
                            {row.scores.writing !== null ? formatExactPct(row.scores.writing) : '—'}
                          </td>
                          <td className="px-2.5 py-2 text-right tabular-nums text-slate-800">
                            {row.scores.speaking !== null
                              ? formatExactPct(row.scores.speaking)
                              : '—'}
                          </td>
                          <td className="px-3 py-2 text-right font-semibold tabular-nums text-slate-900">
                            {calc.complete && calc.average !== null ? (
                              formatExactPct(calc.average)
                            ) : (
                              <span className="inline-flex rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600">
                                Incompleet ({calc.enteredCount}/4)
                              </span>
                            )}
                          </td>
                          <td className="px-3 py-2">
                            {effectiveLevel ? (
                              <div className="flex items-center gap-1.5">
                                <LevelBadge level={effectiveLevel} size="sm" />
                                {row.overrideLevel ? (
                                  <span className="text-[10px] font-semibold text-indigo-700">
                                    (Aangepast)
                                  </span>
                                ) : null}
                              </div>
                            ) : (
                              <span className="text-slate-400">—</span>
                            )}
                          </td>
                          <td className="px-3 py-2">
                            {calc.warnings.length > 0 ? (
                              <div className="flex flex-wrap gap-1">
                                {calc.warnings.includes('borderline') ? (
                                  <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[11px] font-semibold text-amber-800">
                                    Grensgeval
                                  </span>
                                ) : null}
                                {calc.warnings.includes('skewed_profile') ? (
                                  <span className="rounded-full bg-red-100 px-2 py-0.5 text-[11px] font-semibold text-red-800">
                                    Scheef profiel
                                  </span>
                                ) : null}
                              </div>
                            ) : (
                              <span className="text-slate-400">—</span>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          ) : (
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-6 text-center text-sm text-slate-600">
              Er zijn geen geldige studentenrijen gevonden om te importeren. Controleer de foutmeldingen
              hierboven of download het CSV-sjabloon voor het verwachte formaat.
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 bg-slate-50 px-6 py-4">
          <p className="text-xs text-slate-500">
            Lege scorecellen blijven incompleet (nooit 0%). Geïmporteerde rijen worden toegevoegd aan
            de huidige lijst.
          </p>
          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 transition hover:bg-slate-100"
            >
              Annuleren
            </button>
            <button
              type="button"
              data-testid="csv-import-confirm-btn"
              disabled={rows.length === 0}
              onClick={() => onConfirm(rows)}
              className="rounded-lg px-4 py-2 text-sm font-semibold text-white shadow-xs transition hover:opacity-95 disabled:cursor-not-allowed disabled:bg-slate-300 disabled:text-slate-500"
              style={rows.length > 0 ? { backgroundColor: '#1E3A5F' } : undefined}
            >
              Importeer {rows.length} {rows.length === 1 ? 'student' : 'studenten'}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

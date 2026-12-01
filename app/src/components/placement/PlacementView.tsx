import {
  AlertTriangle,
  CheckCircle2,
  Download,
  FileDown,
  Info,
  Lock,
  Plus,
  Printer,
  Search,
  Upload,
  Users,
  X,
} from 'lucide-react';
import { type ChangeEvent, type KeyboardEvent, useMemo, useState } from 'react';
import { getPlacementTrackMeta, getRubricForPlacement } from '../../data/loader';
import {
  type CsvParseResult,
  exportPlacementCsv,
  generatePlacementCsvTemplate,
  parsePlacementCsv,
} from '../../domain/csv';
import {
  calculatePlacement,
  formatPct,
  PLACEMENT_SKILLS,
  SKILL_LABELS_NL,
  summarizeGroupDistribution,
} from '../../domain/placement';
import type { CefrCode, PlacementTrackId, SkillId } from '../../types/data';
import type {
  PlacementStudentRecord,
  RubricScoringSnapshot,
  SkillScores,
} from '../../types/state';
import type { PlacementViewProps } from '../../types/viewProps';
import { LevelBadge } from '../shared/LevelBadge';
import { RubricModal } from '../shared/RubricModal';
import { CsvImportModal } from './CsvImportModal';
import { PlacementPrintView } from './PlacementPrintView';
import { parseScoreDraft, PlacementRow } from './PlacementRow';

type RowFilterMode = 'all' | 'regulier_b1' | 'hoog_b2' | 'warnings' | 'incomplete';

interface GroupCardMeta {
  code: CefrCode;
  name: string;
  capacityLabel: string;
  maxRecommended?: number;
  color: string;
  bg: string;
  border: string;
}

const GROUP_CARDS: readonly GroupCardMeta[] = [
  {
    code: 'A2',
    name: 'Starters',
    capacityLabel: 'Advies max. 16–20',
    maxRecommended: 20,
    color: '#D97706',
    bg: '#FEF3C7',
    border: '#F59E0B',
  },
  {
    code: 'B1',
    name: 'Apprentice',
    capacityLabel: 'Advies max. 24–26',
    maxRecommended: 26,
    color: '#15803D',
    bg: '#DCFCE7',
    border: '#22C55E',
  },
  {
    code: 'B2',
    name: 'Mastery',
    capacityLabel: 'Advies max. 24–26',
    maxRecommended: 26,
    color: '#1D4ED8',
    bg: '#DBEAFE',
    border: '#3B82F6',
  },
  {
    code: 'C1',
    name: 'Perfectionist',
    capacityLabel: 'Topgroep / Tweetalig',
    color: '#6D28D9',
    bg: '#EDE9FE',
    border: '#8B5CF6',
  },
];

const EMPTY_QUICK_SCORES: Record<SkillId, string> = {
  reading: '',
  listening: '',
  writing: '',
  speaking: '',
};

function readFileAsText(file: File): Promise<string> {
  if (typeof file.text === 'function') {
    return file.text();
  }
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(typeof reader.result === 'string' ? reader.result : '');
    reader.onerror = () => reject(new Error('Kon het CSV-bestand niet uitlezen.'));
    reader.readAsText(file, 'utf-8');
  });
}

function triggerCsvDownload(content: string, filename: string): void {
  const blob = new Blob([content], { type: 'text/csv;charset=utf-8;' });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  link.style.display = 'none';
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function PlacementView({
  roleMode,
  curriculum,
  placementMeta,
  rubricsIndex,
  activeTrackId,
  students,
  onActiveTrackChange,
  onAddStudent,
  onUpdateStudent,
  onDeleteStudent,
  onImportStudents,
  onEnrollStudent,
}: PlacementViewProps) {
  const readOnly = roleMode !== 'docent';
  const canExportCsv = roleMode === 'docent' || roleMode === 'slb';

  // Quick-add state (supports both filled quick-add and blank 1-click inline row append)
  const [quickName, setQuickName] = useState('');
  const [quickGroup, setQuickGroup] = useState('');
  const [quickStudentNumber, setQuickStudentNumber] = useState('');
  const [quickScores, setQuickScores] = useState<Record<SkillId, string>>(EMPTY_QUICK_SCORES);
  const [quickAddError, setQuickAddError] = useState<string | null>(null);
  const [pendingFocusRowId, setPendingFocusRowId] = useState<string | null>(null);

  // Search & filter state (defaults to showing all existing rows across both tracks)
  const [searchQuery, setSearchQuery] = useState('');
  const [rowFilter, setRowFilter] = useState<RowFilterMode>('all');

  // CSV import preview modal state
  const [csvModalOpen, setCsvModalOpen] = useState(false);
  const [csvFileName, setCsvFileName] = useState('');
  const [csvParseResult, setCsvParseResult] = useState<CsvParseResult | null>(null);
  const [statusNotice, setStatusNotice] = useState<string | null>(null);

  // Placement writing/speaking 100p RubricModal state
  const [rubricTarget, setRubricTarget] = useState<{
    studentId: string;
    skill: 'writing' | 'speaking';
  } | null>(null);

  const activeTrackMeta = useMemo(
    () => getPlacementTrackMeta(activeTrackId, placementMeta),
    [activeTrackId, placementMeta],
  );

  const distribution = useMemo(() => summarizeGroupDistribution(students), [students]);

  const warningStats = useMemo(() => {
    let borderline = 0;
    let skewed = 0;
    for (const student of students) {
      const calc = calculatePlacement(student.trackId, student.scores);
      if (calc.warnings.includes('borderline')) {
        borderline += 1;
      }
      if (calc.warnings.includes('skewed_profile')) {
        skewed += 1;
      }
    }
    return { borderline, skewed };
  }, [students]);

  const filteredStudents = useMemo(() => {
    const query = searchQuery.trim().toLowerCase();
    return students.filter((student) => {
      if (rowFilter === 'regulier_b1' && student.trackId !== 'regulier_b1') {
        return false;
      }
      if (rowFilter === 'hoog_b2' && student.trackId !== 'hoog_b2') {
        return false;
      }
      if (rowFilter === 'warnings') {
        const calc = calculatePlacement(student.trackId, student.scores);
        if (calc.warnings.length === 0) {
          return false;
        }
      }
      if (rowFilter === 'incomplete') {
        const calc = calculatePlacement(student.trackId, student.scores);
        if (calc.complete) {
          return false;
        }
      }
      if (!query) {
        return true;
      }
      const haystack = [student.name, student.group ?? '', student.studentNumber ?? '']
        .join(' ')
        .toLowerCase();
      return haystack.includes(query);
    });
  }, [students, searchQuery, rowFilter]);

  const activeRubricStudent = useMemo(
    () => (rubricTarget ? students.find((s) => s.id === rubricTarget.studentId) ?? null : null),
    [rubricTarget, students],
  );

  const activeRubric = useMemo(() => {
    if (!rubricTarget || !activeRubricStudent) {
      return null;
    }
    return getRubricForPlacement(activeRubricStudent.trackId, rubricTarget.skill, rubricsIndex);
  }, [rubricTarget, activeRubricStudent, rubricsIndex]);

  const handleAddStudentClick = () => {
    if (readOnly) {
      return;
    }

    const hasAnyQuickValue =
      quickName.trim().length > 0 ||
      quickGroup.trim().length > 0 ||
      quickStudentNumber.trim().length > 0 ||
      PLACEMENT_SKILLS.some((skill) => quickScores[skill].trim().length > 0);

    // Dual-ergonomic mode A: all quick-add inputs empty -> immediately append blank inline-editable row
    if (!hasAnyQuickValue) {
      setQuickAddError(null);
      setSearchQuery('');
      setRowFilter('all');
      const created = onAddStudent({ trackId: activeTrackId });
      setPendingFocusRowId(created.id);
      return;
    }

    // Dual-ergonomic mode B: quick-add fields filled -> strictly validate 0–100 bounds first
    const parsedScores: SkillScores = {
      reading: null,
      listening: null,
      writing: null,
      speaking: null,
    };
    const invalidSkills: string[] = [];

    for (const skill of PLACEMENT_SKILLS) {
      const parsed = parseScoreDraft(quickScores[skill]);
      if (parsed.status === 'invalid' || parsed.status === 'incomplete_decimal') {
        invalidSkills.push(SKILL_LABELS_NL[skill]);
      } else if (parsed.status === 'valid') {
        parsedScores[skill] = parsed.value;
      } else {
        parsedScores[skill] = null;
      }
    }

    if (invalidSkills.length > 0) {
      setQuickAddError(
        `Score moet tussen 0 en 100 liggen (${invalidSkills.join(', ')}). Corrigeer de invoer voordat je de student toevoegt.`,
      );
      return;
    }

    setQuickAddError(null);
    setSearchQuery('');
    setRowFilter('all');
    onAddStudent({
      name: quickName.trim(),
      group: quickGroup.trim() || undefined,
      studentNumber: quickStudentNumber.trim() || undefined,
      trackId: activeTrackId,
      scores: parsedScores,
    });
    setQuickName('');
    setQuickGroup('');
    setQuickStudentNumber('');
    setQuickScores(EMPTY_QUICK_SCORES);
  };

  const handleQuickAddKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'Enter') {
      event.preventDefault();
      handleAddStudentClick();
    }
  };

  const handleCsvFileSelected = async (event: ChangeEvent<HTMLInputElement>) => {
    if (readOnly) {
      return;
    }
    const input = event.target;
    const file = input.files?.[0];
    // Reset input immediately so re-uploading the same file works cleanly
    input.value = '';
    if (!file) {
      return;
    }

    try {
      const rawText = await readFileAsText(file);
      const parsed = parsePlacementCsv(rawText, activeTrackId);
      setCsvFileName(file.name);
      setCsvParseResult(parsed);
      setCsvModalOpen(true);
    } catch {
      setCsvFileName(file.name);
      setCsvParseResult({
        rows: [],
        errors: [
          {
            lineNumber: 1,
            message: 'Het geselecteerde CSV-bestand kon niet worden gelezen.',
          },
        ],
        delimiter: ';',
        totalDataRows: 0,
      });
      setCsvModalOpen(true);
    }
  };

  const handleConfirmCsvImport = (rows: PlacementStudentRecord[]) => {
    if (readOnly || rows.length === 0) {
      return;
    }
    onImportStudents(rows);
    setCsvModalOpen(false);
    setCsvParseResult(null);
    setSearchQuery('');
    setRowFilter('all');
    setStatusNotice(
      `${rows.length} ${rows.length === 1 ? 'student' : 'studenten'} geïmporteerd uit ${csvFileName}.`,
    );
  };

  const handleExportCsv = () => {
    if (!canExportCsv) {
      return;
    }
    const csv = exportPlacementCsv(students);
    const todayIso = new Date().toISOString().slice(0, 10);
    triggerCsvDownload(csv, `niveaumeting_plaatsing_${todayIso}.csv`);
  };

  const handleDownloadTemplate = () => {
    const templateCsv = generatePlacementCsvTemplate();
    triggerCsvDownload(templateCsv, 'niveaumeting_sjabloon.csv');
  };

  const handleSavePlacementRubric = (snapshot: RubricScoringSnapshot) => {
    if (readOnly || !rubricTarget || !activeRubricStudent || !activeRubric) {
      return;
    }
    const scorePct =
      activeRubric.total_points > 0
        ? Number(((snapshot.totalPoints / activeRubric.total_points) * 100).toFixed(2))
        : 0;
    onUpdateStudent(activeRubricStudent.id, {
      scores: {
        ...activeRubricStudent.scores,
        [rubricTarget.skill]: scorePct,
      },
      rubricBreakdowns: {
        ...activeRubricStudent.rubricBreakdowns,
        [rubricTarget.skill]: snapshot,
      },
    });
    setRubricTarget(null);
  };

  const promoteMin = placementMeta.scoring_rules.promote_min_pct;
  const keepMin = placementMeta.scoring_rules.keep_min_pct;

  return (
    <div className="space-y-6">
      {/* Interactive Screen UI (hidden during A4 printing) */}
      <div className="space-y-6 print:hidden">
        {/* Role Banner when readOnly */}
        {readOnly ? (
          <div
            role="status"
            className="flex items-start gap-3 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-950"
          >
            <Lock className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" />
            <div>
              {roleMode === 'slb' ? (
                <span>
                  <strong>SLB-modus — alleen-lezen:</strong> je kunt plaatsingsadviezen,
                  groepsverdelingen en rubrics bekijken, het overzicht printen en een CSV-export
                  downloaden. Toevoegen, aanpassen en inschrijven zijn alleen beschikbaar in de{' '}
                  <strong>Docent</strong>-modus.
                </span>
              ) : (
                <span>
                  <strong>Studentmodus — alleen-lezen:</strong> je kunt de niveaugrenzen,
                  beoordelingsrubrics en het plaatsingsoverzicht bekijken. Wijzigingen en exports
                  zijn uitgeschakeld.
                </span>
              )}
            </div>
          </div>
        ) : null}

        {/* Top Header & Primary Toolbar */}
        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
          <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
            <div>
              <h1 className="text-xl font-extrabold tracking-tight text-slate-900">
                Niveaumeting &amp; Indeling
              </h1>
              <p className="mt-0.5 text-sm text-slate-600">
                {placementMeta.title} · {placementMeta.duration_weeks} weken · Automatische
                50%/70%-berekening zonder afronding
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2.5">
              {/* Active Track Selector */}
              <div className="flex items-center gap-2">
                <label
                  htmlFor="placement-track-select"
                  className="text-xs font-semibold text-slate-600"
                >
                  Track:
                </label>
                <select
                  id="placement-track-select"
                  data-testid="placement-track-select"
                  aria-label="Niveaumeting Track"
                  value={activeTrackId}
                  onChange={(event) =>
                    onActiveTrackChange(event.target.value as PlacementTrackId)
                  }
                  className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-semibold text-slate-800 shadow-2xs transition focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20 focus:outline-none"
                >
                  <option value="regulier_b1">Track Regulier (Meting op B1)</option>
                  <option value="hoog_b2">Track Hoog / Tweetalig (Meting op B2)</option>
                </select>
              </div>

              {/* CSV Template Download */}
              <button
                type="button"
                onClick={handleDownloadTemplate}
                title="Download voorbeeldbestand (Nederlands Excel-formaat met puntkomma)"
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-700 shadow-2xs transition hover:bg-slate-50"
              >
                <FileDown className="h-4 w-4 text-slate-500" />
                <span>CSV-sjabloon</span>
              </button>

              {/* CSV Import (<input type="file"> directly carries data-testid="placement-csv-import") */}
              <label
                aria-disabled={readOnly}
                className={`inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-semibold text-slate-800 shadow-2xs transition ${
                  readOnly
                    ? 'cursor-not-allowed opacity-50'
                    : 'cursor-pointer hover:border-indigo-300 hover:bg-indigo-50 hover:text-indigo-900'
                }`}
              >
                <Upload className="h-4 w-4 text-slate-600" />
                <span>CSV importeren</span>
                <input
                  type="file"
                  accept=".csv,text/csv"
                  data-testid="placement-csv-import"
                  aria-label="CSV importeren"
                  disabled={readOnly}
                  onChange={handleCsvFileSelected}
                  className="sr-only"
                />
              </label>

              {/* CSV Export */}
              <button
                type="button"
                data-testid="placement-csv-export"
                disabled={!canExportCsv}
                onClick={handleExportCsv}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-semibold text-slate-800 shadow-2xs transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
              >
                <Download className="h-4 w-4 text-slate-600" />
                <span>CSV exporteren</span>
              </button>

              {/* Print Overview */}
              <button
                type="button"
                data-testid="placement-print-btn"
                onClick={() => window.print()}
                className="inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-sm font-semibold text-white shadow-2xs transition hover:opacity-95"
                style={{ backgroundColor: '#1E3A5F' }}
              >
                <Printer className="h-4 w-4" />
                <span>Print overzicht</span>
              </button>
            </div>
          </div>

          {/* Active Track Threshold Legend */}
          <div
            className="mt-4 rounded-xl border px-4 py-3"
            style={{ backgroundColor: '#EFF6FF', borderColor: '#BFDBFE' }}
          >
            <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
              <div className="space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span
                    className="text-xs font-bold tracking-wide uppercase"
                    style={{ color: '#1E3A5F' }}
                  >
                    Actieve niveaugrenzen: {activeTrackMeta.name}
                  </span>
                  <span className="text-xs text-slate-600">
                    ({activeTrackMeta.target_group})
                  </span>
                </div>
                <p className="flex items-center gap-1.5 text-xs text-slate-600">
                  <Info className="h-3.5 w-3.5 shrink-0 text-slate-500" />
                  <span>
                    Exact onafgerond gemiddelde over 4 vaardigheden (69,75% blijft &lt; 70%); lege
                    scores tellen nooit als 0%. Bestaande rijen uit beide tracks blijven zichtbaar.
                  </span>
                </p>
              </div>

              <div className="flex flex-wrap items-center gap-2 text-xs">
                <span className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 font-medium text-slate-700">
                  <span>&lt;{keepMin}% →</span>
                  <LevelBadge level={activeTrackMeta.outcomes.demote} size="sm" />
                </span>
                <span className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 font-medium text-slate-700">
                  <span>
                    {keepMin}–{formatPct(promoteMin - 0.01, 2)} →
                  </span>
                  <LevelBadge level={activeTrackMeta.outcomes.keep} size="sm" />
                </span>
                <span className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 font-medium text-slate-700">
                  <span>≥{promoteMin}% →</span>
                  <LevelBadge level={activeTrackMeta.outcomes.promote} size="sm" />
                </span>
              </div>
            </div>

            <div className="mt-2.5 flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-blue-200/70 pt-2 text-[11px] text-slate-600">
              <span>
                <strong>Lezen:</strong> {activeTrackMeta.reading.duration_minutes} min (
                {activeTrackMeta.reading.question_count} vragen)
              </span>
              <span>
                <strong>Luisteren:</strong> {activeTrackMeta.listening.duration_minutes} min (
                {activeTrackMeta.listening.track_count} tracks)
              </span>
              <span>
                <strong>Schrijven:</strong> {activeTrackMeta.writing.duration_minutes} min (
                {activeTrackMeta.writing.word_range})
              </span>
              <span>
                <strong>Spreken:</strong> {activeTrackMeta.speaking.duration_minutes} min (
                {activeTrackMeta.speaking.preparation_minutes} min voorbereiding)
              </span>
            </div>
          </div>
        </section>

        {/* Live Group Counters Bar (A2 / B1 / B2 / C1 / Incompleet) */}
        <section aria-label="Groepsverdeling niveaugroepen">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600">
            <span className="inline-flex items-center gap-1.5 font-semibold text-slate-700">
              <Users className="h-4 w-4 text-slate-500" />
              Live groepsverdeling ({distribution.total}{' '}
              {distribution.total === 1 ? 'student' : 'studenten'})
            </span>
            <div className="flex flex-wrap items-center gap-3">
              {warningStats.borderline > 0 ? (
                <span className="inline-flex items-center gap-1 font-medium text-amber-800">
                  <AlertTriangle className="h-3.5 w-3.5" />
                  {warningStats.borderline}{' '}
                  {warningStats.borderline === 1 ? 'grensgeval' : 'grensgevallen'}
                </span>
              ) : null}
              {warningStats.skewed > 0 ? (
                <span className="inline-flex items-center gap-1 font-medium text-red-800">
                  <AlertTriangle className="h-3.5 w-3.5" />
                  {warningStats.skewed}{' '}
                  {warningStats.skewed === 1 ? 'scheef profiel' : 'scheve profielen'}
                </span>
              ) : null}
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
            {GROUP_CARDS.map((card) => {
              const count = distribution[card.code];
              const overCapacity =
                card.maxRecommended !== undefined && count > card.maxRecommended;

              return (
                <div
                  key={card.code}
                  className="rounded-xl border bg-white p-4 shadow-2xs transition"
                  style={{
                    borderColor: card.border,
                    borderTopWidth: '4px',
                    borderTopColor: card.color,
                  }}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <LevelBadge level={card.code} showName size="sm" />
                      <p className="mt-1.5 text-xs text-slate-600">{card.capacityLabel}</p>
                    </div>
                    <span
                      className="text-2xl font-extrabold tabular-nums"
                      style={{ color: card.color }}
                    >
                      {count}
                    </span>
                  </div>
                  {overCapacity ? (
                    <p className="mt-2 rounded bg-amber-50 px-2 py-0.5 text-[11px] font-semibold text-amber-800">
                      Boven richtlijn ({card.maxRecommended}) — splitsen overwegen
                    </p>
                  ) : null}
                </div>
              );
            })}

            <div className="rounded-xl border border-slate-300 border-t-4 border-t-slate-500 bg-white p-4 shadow-2xs">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <span className="inline-flex items-center rounded-full border border-slate-300 bg-slate-100 px-2.5 py-0.5 text-xs font-semibold text-slate-700">
                    Incompleet
                  </span>
                  <p className="mt-1.5 text-xs text-slate-600">Wacht op 4/4 scores</p>
                </div>
                <span className="text-2xl font-extrabold tabular-nums text-slate-700">
                  {distribution.incomplete}
                </span>
              </div>
            </div>
          </div>
        </section>

        {/* Dismissible Status Notice (e.g. after CSV import) */}
        {statusNotice ? (
          <div
            role="status"
            className="flex items-center justify-between gap-3 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm font-medium text-emerald-900"
          >
            <div className="flex items-center gap-2">
              <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-700" />
              <span>{statusNotice}</span>
            </div>
            <button
              type="button"
              onClick={() => setStatusNotice(null)}
              aria-label="Melding sluiten"
              className="rounded p-1 text-emerald-700 transition hover:bg-emerald-100"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        ) : null}

        {/* Quick-Add Bar + Dual-Ergonomic placement-add-btn */}
        <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-bold text-slate-900">
              Student toevoegen op {activeTrackMeta.name}
            </h2>
            <p className="text-xs text-slate-500">
              Vul optioneel naam/scores in, of klik direct op <strong>Student toevoegen</strong>{' '}
              voor een lege invulrij.
            </p>
          </div>

          <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-12">
            <div className="lg:col-span-3">
              <label htmlFor="quick-add-name" className="mb-1 block text-[11px] font-semibold text-slate-600">
                Naam student
              </label>
              <input
                id="quick-add-name"
                type="text"
                disabled={readOnly}
                value={quickName}
                onChange={(event) => setQuickName(event.target.value)}
                onKeyDown={handleQuickAddKeyDown}
                placeholder="Bijv. Lisa Bakker"
                className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm text-slate-900 focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20 focus:outline-none disabled:bg-slate-50 disabled:text-slate-500"
              />
            </div>

            <div className="lg:col-span-2">
              <label htmlFor="quick-add-group" className="mb-1 block text-[11px] font-semibold text-slate-600">
                Klas / Studentnr.
              </label>
              <div className="grid grid-cols-2 gap-1.5">
                <input
                  id="quick-add-group"
                  type="text"
                  disabled={readOnly}
                  value={quickGroup}
                  onChange={(event) => setQuickGroup(event.target.value)}
                  onKeyDown={handleQuickAddKeyDown}
                  placeholder="Klas"
                  aria-label="Snel toevoegen klas"
                  className="w-full rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-sm text-slate-900 focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20 focus:outline-none disabled:bg-slate-50 disabled:text-slate-500"
                />
                <input
                  type="text"
                  disabled={readOnly}
                  value={quickStudentNumber}
                  onChange={(event) => setQuickStudentNumber(event.target.value)}
                  onKeyDown={handleQuickAddKeyDown}
                  placeholder="Nr."
                  aria-label="Snel toevoegen studentnummer"
                  className="w-full rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-sm text-slate-900 focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20 focus:outline-none disabled:bg-slate-50 disabled:text-slate-500"
                />
              </div>
            </div>

            {PLACEMENT_SKILLS.map((skill) => (
              <div key={skill} className="lg:col-span-1">
                <label
                  htmlFor={`quick-add-${skill}`}
                  className="mb-1 block text-[11px] font-semibold text-slate-600"
                >
                  {SKILL_LABELS_NL[skill]}
                </label>
                <input
                  id={`quick-add-${skill}`}
                  type="text"
                  inputMode="decimal"
                  disabled={readOnly}
                  value={quickScores[skill]}
                  onChange={(event) => {
                    setQuickScores((prev) => ({ ...prev, [skill]: event.target.value }));
                    if (quickAddError) {
                      setQuickAddError(null);
                    }
                  }}
                  onKeyDown={handleQuickAddKeyDown}
                  placeholder="0–100"
                  aria-label={`Snel toevoegen ${SKILL_LABELS_NL[skill]}`}
                  className="w-full rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-right text-sm tabular-nums text-slate-900 focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20 focus:outline-none disabled:bg-slate-50 disabled:text-slate-500"
                />
              </div>
            ))}

            <div className="flex items-end lg:col-span-3">
              <button
                type="button"
                data-testid="placement-add-btn"
                disabled={readOnly}
                onClick={handleAddStudentClick}
                className="inline-flex w-full items-center justify-center gap-1.5 rounded-lg px-4 py-2 text-sm font-semibold text-white shadow-xs transition hover:opacity-95 disabled:cursor-not-allowed disabled:bg-slate-300 disabled:text-slate-500"
                style={!readOnly ? { backgroundColor: '#1E3A5F' } : undefined}
              >
                <Plus className="h-4 w-4" />
                <span>Student toevoegen</span>
              </button>
            </div>
          </div>

          {quickAddError ? (
            <div
              role="alert"
              className="mt-3 flex items-center gap-2 rounded-lg border border-red-300 bg-red-50 px-3 py-2 text-xs font-medium text-red-800"
            >
              <AlertTriangle className="h-4 w-4 shrink-0 text-red-700" />
              <span>{quickAddError}</span>
            </div>
          ) : null}
        </section>

        {/* Placement Student Table */}
        <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xs">
          {/* Search & Filter Toolbar */}
          <div className="flex flex-col gap-3 border-b border-slate-200 bg-slate-50 px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
            <div className="relative flex-1 sm:max-w-sm">
              <Search className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-slate-400" />
              <input
                type="search"
                value={searchQuery}
                onChange={(event) => setSearchQuery(event.target.value)}
                placeholder="Zoek op naam, klas of studentnummer..."
                aria-label="Zoek studenten in niveaumeting"
                className="w-full rounded-lg border border-slate-300 bg-white py-1.5 pr-3 pl-9 text-sm text-slate-900 focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20 focus:outline-none"
              />
            </div>

            <div className="flex flex-wrap items-center gap-2 text-xs">
              <label htmlFor="placement-row-filter" className="font-semibold text-slate-600">
                Weergave:
              </label>
              <select
                id="placement-row-filter"
                value={rowFilter}
                onChange={(event) => setRowFilter(event.target.value as RowFilterMode)}
                className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-800 focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20 focus:outline-none"
              >
                <option value="all">Alle studenten ({students.length})</option>
                <option value="regulier_b1">Alleen Track Regulier (B1)</option>
                <option value="hoog_b2">Alleen Track Hoog / Tweetalig (B2)</option>
                <option value="warnings">Alleen grensgevallen &amp; scheve profielen</option>
                <option value="incomplete">Alleen incompleet</option>
              </select>
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left">
              <thead>
                <tr className="border-b border-slate-200 bg-slate-50/80 text-xs font-bold tracking-wide text-slate-600 uppercase">
                  <th className="px-3 py-3">Student</th>
                  <th className="px-2.5 py-3">Track</th>
                  <th className="px-2 py-3 text-right">Lezen</th>
                  <th className="px-2 py-3 text-right">Luisteren</th>
                  <th className="px-2 py-3 text-right">Schrijven</th>
                  <th className="px-2 py-3 text-right">Spreken</th>
                  <th className="px-3 py-3">Gem. &amp; Advies</th>
                  <th className="px-3 py-3">Plaatsing &amp; Notitie</th>
                  <th className="px-3 py-3">Portfolio</th>
                </tr>
              </thead>
              <tbody>
                {filteredStudents.length === 0 ? (
                  <tr>
                    <td colSpan={9} className="px-4 py-10 text-center text-sm text-slate-500">
                      {students.length === 0 ? (
                        <div className="space-y-1">
                          <p className="font-semibold text-slate-700">
                            Nog geen studenten in de niveaumeting.
                          </p>
                          <p className="text-xs">
                            Klik op <strong>Student toevoegen</strong> of importeer een CSV-bestand
                            om direct de plaatsingsberekening te starten.
                          </p>
                        </div>
                      ) : (
                        <div className="space-y-2">
                          <p className="font-medium text-slate-700">
                            Geen studenten gevonden voor het huidige zoek- of filtercriterium.
                          </p>
                          <button
                            type="button"
                            onClick={() => {
                              setSearchQuery('');
                              setRowFilter('all');
                            }}
                            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 transition hover:bg-slate-50"
                          >
                            Toon alle {students.length} studenten
                          </button>
                        </div>
                      )}
                    </td>
                  </tr>
                ) : (
                  filteredStudents.map((student) => (
                    <PlacementRow
                      key={student.id}
                      student={student}
                      readOnly={readOnly}
                      autoFocusName={pendingFocusRowId === student.id}
                      onAutoFocusHandled={() => setPendingFocusRowId(null)}
                      onUpdateStudent={onUpdateStudent}
                      onDeleteStudent={onDeleteStudent}
                      onEnrollStudent={onEnrollStudent}
                      onOpenRubric={(targetStudent, skill) =>
                        setRubricTarget({ studentId: targetStudent.id, skill })
                      }
                    />
                  ))
                )}
              </tbody>
            </table>
          </div>
        </section>
      </div>

      {/* CSV Import Preview & Line-Numbered Errors Modal */}
      <CsvImportModal
        isOpen={csvModalOpen}
        fileName={csvFileName}
        parseResult={csvParseResult}
        defaultTrackId={activeTrackId}
        onClose={() => {
          setCsvModalOpen(false);
          setCsvParseResult(null);
        }}
        onConfirm={handleConfirmCsvImport}
      />

      {/* Placement Writing / Speaking 100-Point Rubric Modal */}
      {activeRubric && activeRubricStudent && rubricTarget ? (
        <RubricModal
          isOpen
          rubric={activeRubric}
          isFallback={false}
          readOnly={readOnly}
          initialSnapshot={activeRubricStudent.rubricBreakdowns?.[rubricTarget.skill] ?? null}
          itemTitle={`${activeRubricStudent.name || 'Student'} — Niveaumeting ${SKILL_LABELS_NL[rubricTarget.skill]}`}
          onClose={() => setRubricTarget(null)}
          onSave={handleSavePlacementRubric}
        />
      ) : null}

      {/* Printable A4 Overview (hidden on screen, visible on window.print()) */}
      <PlacementPrintView
        curriculum={curriculum}
        placementMeta={placementMeta}
        activeTrackId={activeTrackId}
        students={students}
      />
    </div>
  );
}

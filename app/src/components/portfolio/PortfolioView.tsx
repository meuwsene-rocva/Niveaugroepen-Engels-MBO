import {
  CheckCircle2,
  Clock,
  Download,
  Lock,
  Printer,
  UserPlus,
  Users,
  X,
} from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import {
  getFinalExamRubricOrFallback,
  getLevelMeta,
  getRubricOrFallback,
  LEVEL_ORDER,
} from '../../data/loader';
import { exportPortfolioSlbCsv } from '../../domain/csv';
import { formatPct } from '../../domain/placement';
import {
  canRecordAttempt,
  createInitialPortfolioItemState,
  evaluateProgression,
} from '../../domain/portfolio';
import type {
  IndexedRubric,
  LevelId,
  PortfolioCategory,
  PortfolioItemMeta,
  SkillId,
} from '../../types/data';
import type {
  PortfolioItemState,
  RubricScoringSnapshot,
  ScoreAttempt,
} from '../../types/state';
import type { PortfolioViewProps } from '../../types/viewProps';
import { LevelBadge } from '../shared/LevelBadge';
import { RubricModal } from '../shared/RubricModal';
import { FinalExamPanel } from './FinalExamPanel';
import { PortfolioCertificate } from './PortfolioCertificate';
import { PortfolioItemCard } from './PortfolioItemCard';
import { ProgressionBanner } from './ProgressionBanner';

type CategoryFilter = 'all' | PortfolioCategory;

const CATEGORY_FILTER_LABELS: Record<CategoryFilter, string> = {
  all: 'Alle onderdelen',
  basis: 'Basis',
  vocabulary: 'Woordenschat',
  grammar: 'Grammatica',
  skills: 'ERK Vaardigheden',
  writing: 'Schrijven',
  speaking: 'Spreken',
  reading_book: 'Boekopdrachten',
};

type ActiveRubricModalState =
  | {
      kind: 'portfolio_item';
      itemMeta: PortfolioItemMeta;
      rubric: IndexedRubric;
      isFallback: boolean;
      readOnly: boolean;
      attemptNumber: number;
      initialSnapshot: RubricScoringSnapshot | null;
    }
  | {
      kind: 'inspect_snapshot';
      itemMeta: PortfolioItemMeta;
      rubric: IndexedRubric;
      isFallback: boolean;
      initialSnapshot: RubricScoringSnapshot;
    }
  | {
      kind: 'final_exam';
      skill: 'writing' | 'speaking';
      attemptIndex: number;
      rubric: IndexedRubric;
      isFallback: boolean;
      readOnly: boolean;
      attemptNumber: number;
      initialSnapshot: RubricScoringSnapshot | null;
    };

function deriveWeightedComponentScores(
  itemMeta: PortfolioItemMeta,
  snapshot: RubricScoringSnapshot,
): Record<string, number> | undefined {
  if (!itemMeta.weights) {
    return undefined;
  }

  const sectionTotals = new Map<string, { earned: number; max: number }>();
  for (const sel of snapshot.selections) {
    const sec = sel.section ?? 'general';
    const current = sectionTotals.get(sec) ?? { earned: 0, max: 0 };
    current.earned += sel.points;
    current.max += sel.maxPoints;
    sectionTotals.set(sec, current);
  }

  const mapped: Record<string, number> = {};
  for (const [weightKey] of Object.entries(itemMeta.weights)) {
    const bucket = weightKey.includes('script')
      ? (sectionTotals.get('script') ?? sectionTotals.get('prep'))
      : weightKey.includes('prep')
        ? sectionTotals.get('prep')
        : weightKey.includes('live')
          ? sectionTotals.get('live')
          : weightKey.includes('defence')
            ? sectionTotals.get('defence')
            : weightKey.includes('written')
              ? sectionTotals.get('written')
              : undefined;
    if (!bucket || bucket.max <= 0) {
      return undefined;
    }
    mapped[weightKey] = Number(((bucket.earned / bucket.max) * 100).toFixed(6));
  }

  return mapped;
}

function todayIsoDate(): string {
  return new Date().toISOString().slice(0, 10);
}

export function PortfolioView({
  roleMode,
  curriculum,
  rubricsIndex,
  students,
  selectedStudentId,
  onSelectStudent,
  onUpdateStudent,
  onAddPortfolioStudent,
  onPromoteStudent,
}: PortfolioViewProps) {
  const readOnly = roleMode !== 'docent';
  const canExportCsv = roleMode === 'docent' || roleMode === 'slb';

  const activeStudent = useMemo(() => {
    if (students.length === 0) {
      return null;
    }
    return students.find((s) => s.id === selectedStudentId) ?? students[0];
  }, [students, selectedStudentId]);

  const levelMeta = useMemo(() => {
    if (!activeStudent) {
      return null;
    }
    return getLevelMeta(activeStudent.levelId, curriculum);
  }, [activeStudent, curriculum]);

  const progression = useMemo(() => {
    if (!activeStudent || !levelMeta) {
      return null;
    }
    return evaluateProgression(activeStudent, levelMeta, curriculum.rules);
  }, [activeStudent, levelMeta, curriculum.rules]);

  // Add-student inline form state (docent mode only)
  const [showAddForm, setShowAddForm] = useState(false);
  const [newName, setNewName] = useState('');
  const [newLevel, setNewLevel] = useState<LevelId>('b1');
  const [newStudentNumber, setNewStudentNumber] = useState('');
  const [newGroup, setNewGroup] = useState('');
  const [addFormError, setAddFormError] = useState<string | null>(null);

  // Weeks input draft (keeps smooth editing while syncing immediately on valid values)
  const [weeksDraft, setWeeksDraft] = useState<string>(() =>
    activeStudent ? String(activeStudent.weeksOnLevel) : '0',
  );
  const [weeksError, setWeeksError] = useState<string | null>(null);

  // Optional category filter (ALWAYS defaults to 'all' so all items render in DOM immediately)
  const [categoryFilter, setCategoryFilter] = useState<CategoryFilter>('all');

  // Active 100p Rubric Modal state
  const [rubricModal, setRubricModal] = useState<ActiveRubricModalState | null>(null);

  useEffect(() => {
    setCategoryFilter('all');
    setWeeksError(null);
    setWeeksDraft(activeStudent ? String(activeStudent.weeksOnLevel) : '0');
  }, [activeStudent?.id, activeStudent?.levelId]);

  useEffect(() => {
    if (!activeStudent || weeksError) {
      return;
    }
    const trimmed = weeksDraft.trim();
    if (trimmed === '' && activeStudent.weeksOnLevel === 0) {
      return;
    }
    if (Number(trimmed) !== activeStudent.weeksOnLevel) {
      setWeeksDraft(String(activeStudent.weeksOnLevel));
    }
  }, [activeStudent?.weeksOnLevel, activeStudent, weeksDraft, weeksError]);

  const handleWeeksChange = (raw: string) => {
    if (readOnly || !activeStudent) {
      return;
    }
    setWeeksDraft(raw);
    const trimmed = raw.trim();
    if (trimmed === '') {
      setWeeksError(null);
      onUpdateStudent(activeStudent.id, (prev) => ({
        ...prev,
        weeksOnLevel: 0,
        updatedAt: new Date().toISOString(),
      }));
      return;
    }
    const parsed = Number(trimmed);
    if (!Number.isFinite(parsed) || !Number.isInteger(parsed) || parsed < 0 || parsed > 100) {
      setWeeksError('Voer een geheel aantal weken tussen 0 en 100 in.');
      return;
    }
    setWeeksError(null);
    onUpdateStudent(activeStudent.id, (prev) => ({
      ...prev,
      weeksOnLevel: parsed,
      updatedAt: new Date().toISOString(),
    }));
  };

  const handleWeeksBlur = () => {
    if (weeksDraft.trim() === '' && activeStudent) {
      setWeeksDraft(String(activeStudent.weeksOnLevel));
    }
  };

  const handleAddStudentSubmit = (event: React.FormEvent) => {
    event.preventDefault();
    if (readOnly) {
      return;
    }
    const trimmedName = newName.trim();
    if (!trimmedName) {
      setAddFormError('Vul de naam van de student in.');
      return;
    }
    const created = onAddPortfolioStudent(trimmedName, newLevel, {
      studentNumber: newStudentNumber.trim() || undefined,
      group: newGroup.trim() || undefined,
    });
    onSelectStudent(created.id);
    setNewName('');
    setNewStudentNumber('');
    setNewGroup('');
    setAddFormError(null);
    setShowAddForm(false);
  };

  const handleExportSlbCsv = () => {
    if (!canExportCsv || students.length === 0) {
      return;
    }
    const csvContent = exportPortfolioSlbCsv(students, curriculum);
    const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = `taalportfolio_slb_${todayIsoDate()}.csv`;
    document.body.appendChild(anchor);
    anchor.click();
    document.body.removeChild(anchor);
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  const handleUpdatePortfolioItem = (
    itemMeta: PortfolioItemMeta,
    updater: (prev: PortfolioItemState) => PortfolioItemState,
  ) => {
    if (readOnly || !activeStudent) {
      return;
    }
    onUpdateStudent(activeStudent.id, (prev) => {
      const currentItem = prev.items[itemMeta.id] ?? createInitialPortfolioItemState(itemMeta);
      return {
        ...prev,
        items: {
          ...prev.items,
          [itemMeta.id]: updater(currentItem),
        },
        updatedAt: new Date().toISOString(),
      };
    });
  };

  const handleOpenItemRubric = (itemMeta: PortfolioItemMeta) => {
    if (!activeStudent || !levelMeta) {
      return;
    }
    const { rubric, isFallback } = getRubricOrFallback(itemMeta, levelMeta, rubricsIndex);
    const stateItem = activeStudent.items[itemMeta.id] ?? createInitialPortfolioItemState(itemMeta);
    const allowance = canRecordAttempt(
      stateItem.attempts,
      stateItem.exceptionAllowed,
      curriculum.rules.max_test_attempts,
    );
    const modalReadOnly = readOnly || !allowance.allowed;
    const latestWithRubric = [...stateItem.attempts]
      .reverse()
      .find((attempt) => Boolean(attempt.rubricBreakdown));

    setRubricModal({
      kind: 'portfolio_item',
      itemMeta,
      rubric,
      isFallback,
      readOnly: modalReadOnly,
      attemptNumber: modalReadOnly ? Math.max(1, stateItem.attempts.length) : allowance.nextAttemptNumber,
      initialSnapshot: modalReadOnly ? (latestWithRubric?.rubricBreakdown ?? null) : null,
    });
  };

  const handleInspectRubricSnapshot = (
    itemMeta: PortfolioItemMeta,
    snapshot: RubricScoringSnapshot,
  ) => {
    if (!levelMeta) {
      return;
    }
    const { rubric, isFallback } = getRubricOrFallback(itemMeta, levelMeta, rubricsIndex);
    setRubricModal({
      kind: 'inspect_snapshot',
      itemMeta,
      rubric,
      isFallback,
      initialSnapshot: snapshot,
    });
  };

  const handleOpenFinalExamRubric = (skill: 'writing' | 'speaking', attemptIndex: number) => {
    if (!activeStudent || !levelMeta) {
      return;
    }
    const { rubric, isFallback } = getFinalExamRubricOrFallback(levelMeta, skill, rubricsIndex);
    const skillState = activeStudent.finalExam.skills[skill] ?? { attempts: [] };
    const existing = attemptIndex < skillState.attempts.length ? skillState.attempts[attemptIndex] : null;
    const isCreatingNew = attemptIndex >= skillState.attempts.length;
    const allowance = canRecordAttempt(
      skillState.attempts,
      skillState.exceptionAllowed,
      curriculum.rules.max_test_attempts,
    );
    const modalReadOnly = readOnly || (isCreatingNew && !allowance.allowed);

    setRubricModal({
      kind: 'final_exam',
      skill,
      attemptIndex,
      rubric,
      isFallback,
      readOnly: modalReadOnly,
      attemptNumber: attemptIndex + 1,
      initialSnapshot: existing?.rubricBreakdown ?? null,
    });
  };

  const handleRubricSave = (snapshot: RubricScoringSnapshot, note: string) => {
    if (!rubricModal || !activeStudent || readOnly) {
      return;
    }

    const totalPoints = rubricModal.rubric.total_points || 100;
    const scorePct = Number(((snapshot.totalPoints / totalPoints) * 100).toFixed(6));

    if (rubricModal.kind === 'portfolio_item') {
      const { itemMeta } = rubricModal;
      const componentScores = deriveWeightedComponentScores(itemMeta, snapshot);
      handleUpdatePortfolioItem(itemMeta, (prev) => {
        const nextAttempt: ScoreAttempt = {
          attemptNumber: prev.attempts.length + 1,
          scorePct,
          date: todayIsoDate(),
          notes: note || undefined,
          componentScores,
          rubricBreakdown: snapshot,
        };
        return {
          ...prev,
          attempts: [...prev.attempts, nextAttempt],
        };
      });
    } else if (rubricModal.kind === 'final_exam') {
      const { skill, attemptIndex } = rubricModal;
      onUpdateStudent(activeStudent.id, (prev) => {
        const skillState = prev.finalExam.skills[skill] ?? { attempts: [] };
        const nextAttempts = [...skillState.attempts];
        const entry: ScoreAttempt = {
          attemptNumber: Math.min(attemptIndex, nextAttempts.length) + 1,
          scorePct,
          date: todayIsoDate(),
          notes: note || undefined,
          rubricBreakdown: snapshot,
        };
        if (attemptIndex < nextAttempts.length) {
          nextAttempts[attemptIndex] = entry;
        } else {
          nextAttempts.push(entry);
        }
        return {
          ...prev,
          finalExam: {
            ...prev.finalExam,
            skills: {
              ...prev.finalExam.skills,
              [skill]: {
                ...skillState,
                attempts: nextAttempts,
              },
            },
          },
          updatedAt: new Date().toISOString(),
        };
      });
    }

    setRubricModal(null);
  };

  const handleSetFinalExamSkillScore = (
    skillId: SkillId,
    attemptIndex: number,
    scorePct: number | null,
  ) => {
    if (readOnly || !activeStudent) {
      return;
    }
    onUpdateStudent(activeStudent.id, (prev) => {
      const skillState = prev.finalExam.skills[skillId] ?? { attempts: [] };
      const nextAttempts = [...skillState.attempts];

      if (scorePct === null) {
        if (attemptIndex < nextAttempts.length) {
          nextAttempts.splice(attemptIndex, 1);
        }
        const reindexed = nextAttempts.map((attempt, idx) => ({
          ...attempt,
          attemptNumber: idx + 1,
        }));
        return {
          ...prev,
          finalExam: {
            ...prev.finalExam,
            skills: {
              ...prev.finalExam.skills,
              [skillId]: {
                ...skillState,
                attempts: reindexed,
              },
            },
          },
          updatedAt: new Date().toISOString(),
        };
      }

      if (attemptIndex < nextAttempts.length) {
        const current = nextAttempts[attemptIndex];
        const keepBreakdown =
          current.rubricBreakdown &&
          Math.abs(current.rubricBreakdown.totalPoints - scorePct) < 1e-6;
        nextAttempts[attemptIndex] = {
          ...current,
          scorePct,
          date: todayIsoDate(),
          rubricBreakdown: keepBreakdown ? current.rubricBreakdown : undefined,
        };
      } else {
        nextAttempts.push({
          attemptNumber: nextAttempts.length + 1,
          scorePct,
          date: todayIsoDate(),
        });
      }

      return {
        ...prev,
        finalExam: {
          ...prev.finalExam,
          skills: {
            ...prev.finalExam.skills,
            [skillId]: {
              ...skillState,
              attempts: nextAttempts,
            },
          },
        },
        updatedAt: new Date().toISOString(),
      };
    });
  };

  const handleToggleFinalExamSkillException = (skillId: SkillId, allowed: boolean) => {
    if (readOnly || !activeStudent) {
      return;
    }
    onUpdateStudent(activeStudent.id, (prev) => {
      const skillState = prev.finalExam.skills[skillId] ?? { attempts: [] };
      return {
        ...prev,
        finalExam: {
          ...prev.finalExam,
          skills: {
            ...prev.finalExam.skills,
            [skillId]: {
              ...skillState,
              exceptionAllowed: allowed,
            },
          },
        },
        updatedAt: new Date().toISOString(),
      };
    });
  };

  const availableCategories = useMemo<CategoryFilter[]>(() => {
    if (!levelMeta) {
      return ['all'];
    }
    const seen = new Set<PortfolioCategory>();
    for (const item of levelMeta.portfolio_items) {
      seen.add(item.category);
    }
    return ['all', ...Array.from(seen)];
  }, [levelMeta]);

  const visibleItems = useMemo(() => {
    if (!levelMeta) {
      return [];
    }
    if (categoryFilter === 'all') {
      return levelMeta.portfolio_items;
    }
    return levelMeta.portfolio_items.filter((item) => item.category === categoryFilter);
  }, [levelMeta, categoryFilter]);

  const minWeeks = curriculum.rules.min_weeks_on_level;
  const weeksPct = activeStudent
    ? Math.min(100, Math.round((activeStudent.weeksOnLevel / minWeeks) * 100))
    : 0;

  return (
    <div className="space-y-6">
      {/* Main Interactive Screen Surface (hidden when printing A4 certificate) */}
      <div className="space-y-6 print:hidden">
        {/* Role Mode Read-Only Banner */}
        {roleMode === 'slb' ? (
          <div className="flex items-center gap-2.5 rounded-xl border border-indigo-200 bg-indigo-50 px-4 py-3 text-xs text-indigo-900">
            <Lock className="h-4 w-4 shrink-0 text-indigo-700" />
            <span>
              <strong>SLB-modus (alleen-lezen):</strong> je kunt alle studentportfolio&apos;s
              bekijken, 100-punts rubrics inzien, voortgangscertificaten printen en het SLB
              CSV-overzicht exporteren.
            </span>
          </div>
        ) : roleMode === 'student' ? (
          <div className="flex items-center gap-2.5 rounded-xl border border-slate-200 bg-slate-100 px-4 py-3 text-xs text-slate-800">
            <Lock className="h-4 w-4 shrink-0 text-slate-600" />
            <span>
              <strong>Studentmodus (alleen-lezen):</strong> je kunt je taalportfolio bekijken,
              rubric-criteria inzien en jouw certificaat printen. Alleen docenten kunnen scores
              vastleggen.
            </span>
          </div>
        ) : null}

        {/* Top Control Toolbar */}
        <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
          <div className="flex flex-wrap items-center justify-between gap-3">
            {/* Student Selector + Add Student */}
            <div className="flex flex-wrap items-center gap-2.5">
              <div className="flex items-center gap-2">
                <Users className="h-4 w-4 text-slate-500" />
                <select
                  data-testid="portfolio-student-select"
                  aria-label="Selecteer student"
                  value={activeStudent?.id ?? ''}
                  onChange={(event) => onSelectStudent(event.target.value)}
                  disabled={students.length === 0}
                  className="min-w-[260px] rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-semibold text-slate-900 focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20 focus:outline-none disabled:bg-slate-100"
                >
                  {students.length === 0 ? (
                    <option value="">Geen studenten ingeschreven</option>
                  ) : (
                    students.map((student) => {
                      const lvl = getLevelMeta(student.levelId, curriculum);
                      return (
                        <option key={student.id} value={student.id}>
                          {`${student.name} — ${lvl.code} (${lvl.name})`}
                        </option>
                      );
                    })
                  )}
                </select>
              </div>

              {!readOnly ? (
                <button
                  type="button"
                  onClick={() => {
                    setShowAddForm((prev) => !prev);
                    setAddFormError(null);
                  }}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-800 transition hover:bg-slate-100"
                >
                  {showAddForm ? <X className="h-3.5 w-3.5" /> : <UserPlus className="h-3.5 w-3.5" />}
                  <span>{showAddForm ? 'Sluiten' : '+ Nieuwe student'}</span>
                </button>
              ) : null}
            </div>

            {/* Print Certificate & SLB CSV Export */}
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                data-testid="portfolio-csv-export"
                disabled={!canExportCsv || students.length === 0}
                onClick={handleExportSlbCsv}
                title={
                  roleMode === 'student'
                    ? 'SLB CSV-export is beschikbaar in Docent- en SLB-modus'
                    : 'Exporteer volledig SLB-overzicht als Excel CSV (;)'
                }
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-800 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
              >
                <Download className="h-3.5 w-3.5" />
                <span>SLB CSV-export</span>
              </button>

              <button
                type="button"
                data-testid="certificate-print-btn"
                disabled={!activeStudent}
                onClick={() => window.print()}
                className="inline-flex items-center gap-1.5 rounded-lg bg-[#1E3A5F] px-3.5 py-2 text-xs font-semibold text-white shadow-xs transition hover:bg-[#162d4b] disabled:cursor-not-allowed disabled:opacity-50"
              >
                <Printer className="h-3.5 w-3.5" />
                <span>Certificaat printen (A4)</span>
              </button>
            </div>
          </div>

          {/* Compact Inline New Student Form (Docent Mode) */}
          {!readOnly && showAddForm ? (
            <form
              onSubmit={handleAddStudentSubmit}
              className="mt-4 rounded-lg border border-indigo-200 bg-indigo-50/40 p-3.5"
            >
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
                <div className="lg:col-span-2">
                  <label
                    htmlFor="portfolio-new-student-name"
                    className="mb-1 block text-xs font-semibold text-slate-700"
                  >
                    Naam student *
                  </label>
                  <input
                    id="portfolio-new-student-name"
                    type="text"
                    value={newName}
                    onChange={(event) => {
                      setNewName(event.target.value);
                      setAddFormError(null);
                    }}
                    placeholder="Bijv. Lisa van den Berg"
                    className="w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm text-slate-900 focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20 focus:outline-none"
                  />
                </div>

                <div>
                  <label
                    htmlFor="portfolio-new-student-level"
                    className="mb-1 block text-xs font-semibold text-slate-700"
                  >
                    ERK-niveau *
                  </label>
                  <select
                    id="portfolio-new-student-level"
                    value={newLevel}
                    onChange={(event) => setNewLevel(event.target.value as LevelId)}
                    className="w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-900 focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20 focus:outline-none"
                  >
                    {LEVEL_ORDER.map((lvlId) => {
                      const meta = getLevelMeta(lvlId, curriculum);
                      return (
                        <option key={lvlId} value={lvlId}>
                          {meta.code} — {meta.name}
                        </option>
                      );
                    })}
                  </select>
                </div>

                <div>
                  <label
                    htmlFor="portfolio-new-student-nr"
                    className="mb-1 block text-xs font-semibold text-slate-700"
                  >
                    Studentnr. / Klas
                  </label>
                  <div className="flex gap-1.5">
                    <input
                      id="portfolio-new-student-nr"
                      type="text"
                      value={newStudentNumber}
                      onChange={(event) => setNewStudentNumber(event.target.value)}
                      placeholder="S2026..."
                      className="w-1/2 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none"
                    />
                    <input
                      type="text"
                      aria-label="Klas"
                      value={newGroup}
                      onChange={(event) => setNewGroup(event.target.value)}
                      placeholder="Klas"
                      className="w-1/2 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none"
                    />
                  </div>
                </div>

                <div className="flex items-end">
                  <button
                    type="submit"
                    className="w-full rounded-lg bg-indigo-700 px-3 py-2 text-xs font-semibold text-white transition hover:bg-indigo-800"
                  >
                    Student toevoegen
                  </button>
                </div>
              </div>
              {addFormError ? (
                <p role="alert" className="mt-2 text-xs font-medium text-red-700">
                  {addFormError}
                </p>
              ) : null}
            </form>
          ) : null}
        </section>

        {/* Empty State */}
        {!activeStudent || !levelMeta || !progression ? (
          <section className="rounded-xl border border-dashed border-slate-300 bg-white p-10 text-center">
            <h2 className="text-base font-bold text-slate-900">
              Nog geen studenten in het Digitaal Taalportfolio
            </h2>
            <p className="mt-1 text-sm text-slate-600">
              Plaats een student vanuit View 1 (Niveaumeting) of voeg hierboven een nieuwe student
              toe.
            </p>
          </section>
        ) : (
          <>
            {/* Student Header & KPI Strip */}
            <section className="grid grid-cols-1 gap-4 lg:grid-cols-12">
              {/* Identity & Level Card */}
              <div
                className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs lg:col-span-5"
                style={{ borderTopWidth: '4px', borderTopColor: levelMeta.color }}
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <h1 className="text-xl font-extrabold text-slate-900">{activeStudent.name}</h1>
                    <p className="mt-0.5 text-xs text-slate-600">
                      {[
                        activeStudent.studentNumber ? `Nr. ${activeStudent.studentNumber}` : null,
                        activeStudent.group ? `Klas ${activeStudent.group}` : null,
                        activeStudent.startDate ? `Start: ${activeStudent.startDate}` : null,
                      ]
                        .filter(Boolean)
                        .join(' · ') || 'Taalportfolio actief'}
                    </p>
                  </div>
                  <LevelBadge level={levelMeta.code} showName size="lg" />
                </div>
                <p className="mt-3 text-xs leading-relaxed text-slate-600">
                  <strong>Instructietaal ({levelMeta.code}):</strong> {levelMeta.instruction_language}
                </p>
              </div>

              {/* 10-Week Tracker Card */}
              <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs lg:col-span-4">
                <div className="flex items-center justify-between gap-2">
                  <label
                    htmlFor="portfolio-weeks-field"
                    className="text-xs font-bold tracking-wide text-slate-600 uppercase"
                  >
                    Weken op huidig niveau
                  </label>
                  <span
                    className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-bold ${
                      progression.weeksRequirementMet
                        ? 'bg-emerald-100 text-emerald-800'
                        : 'bg-amber-100 text-amber-900'
                    }`}
                  >
                    {progression.weeksRequirementMet ? (
                      <>
                        <CheckCircle2 className="h-3 w-3" />
                        <span>≥{minWeeks} wkn voldaan</span>
                      </>
                    ) : (
                      <>
                        <Clock className="h-3 w-3" />
                        <span>
                          Nog {minWeeks - activeStudent.weeksOnLevel}{' '}
                          {minWeeks - activeStudent.weeksOnLevel === 1 ? 'week' : 'weken'}
                        </span>
                      </>
                    )}
                  </span>
                </div>

                <div className="mt-2.5 flex items-center gap-3">
                  <input
                    id="portfolio-weeks-field"
                    type="number"
                    min={0}
                    max={100}
                    step={1}
                    data-testid="portfolio-weeks-input"
                    aria-label="Weken op huidig niveau"
                    disabled={readOnly}
                    value={weeksDraft}
                    onChange={(event) => handleWeeksChange(event.target.value)}
                    onBlur={handleWeeksBlur}
                    className="w-24 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-base font-extrabold text-slate-900 focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20 focus:outline-none disabled:cursor-not-allowed disabled:bg-slate-100 disabled:text-slate-600"
                  />
                  <div className="flex-1">
                    <div className="flex justify-between text-xs font-medium text-slate-600">
                      <span>{activeStudent.weeksOnLevel} weken</span>
                      <span>Eis: {minWeeks} weken</span>
                    </div>
                    <div className="mt-1 h-2.5 w-full overflow-hidden rounded-full bg-slate-200">
                      <div
                        className={`h-full transition-all ${
                          progression.weeksRequirementMet ? 'bg-emerald-600' : 'bg-amber-500'
                        }`}
                        style={{ width: `${weeksPct}%` }}
                      />
                    </div>
                  </div>
                </div>

                {weeksError ? (
                  <p role="alert" className="mt-1.5 text-xs font-medium text-red-700">
                    {weeksError}
                  </p>
                ) : (
                  <p className="mt-2 text-[11px] text-slate-500">
                    De {minWeeks}-wekeneis geldt voor Gate 1 (Afsluitende Toets & doorstroom).
                    Individuele portfolio-onderdelen kunnen op elk moment worden beoordeeld.
                  </p>
                )}
              </div>

              {/* Portfolio Completion & Final Exam Summary KPI */}
              <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs lg:col-span-3">
                <span className="text-xs font-bold tracking-wide text-slate-600 uppercase">
                  Portfolio-voortgang
                </span>
                <div className="mt-2 flex items-baseline justify-between">
                  <span className="text-2xl font-extrabold text-slate-900">
                    {progression.passedItemsCount} / {progression.totalItemsCount}
                  </span>
                  <span className="text-sm font-bold text-slate-600">
                    {progression.portfolioCompletionPct}%
                  </span>
                </div>
                <div className="mt-1.5 h-2.5 w-full overflow-hidden rounded-full bg-slate-200">
                  <div
                    className="h-full transition-all"
                    style={{
                      width: `${progression.portfolioCompletionPct}%`,
                      backgroundColor: levelMeta.color,
                    }}
                  />
                </div>
                <div className="mt-3 flex items-center justify-between border-t border-slate-100 pt-2.5 text-xs text-slate-600">
                  <span>Gem. Afsluitende Toets:</span>
                  <strong className="text-slate-900">
                    {progression.finalExam.average !== null
                      ? formatPct(progression.finalExam.average)
                      : `${progression.finalExam.enteredCount}/4`}
                  </strong>
                </div>
              </div>
            </section>

            {/* 3-Gate Progression Banner */}
            <ProgressionBanner
              student={activeStudent}
              levelMeta={levelMeta}
              rules={curriculum.rules}
              progression={progression}
              readOnly={readOnly}
              onPromoteStudent={onPromoteStudent}
            />

            {/* Portfolio Items Grid */}
            <section aria-label="Portfolio-onderdelen" className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h2 className="text-lg font-bold text-slate-900">
                    Portfolio-onderdelen {levelMeta.code} ({levelMeta.portfolio_items.length}{' '}
                    verplichte onderdelen)
                  </h2>
                  <p className="text-xs text-slate-600">
                    Alle onderdelen vereisen minimaal {curriculum.rules.portfolio_pass_pct}% binnen
                    maximaal {curriculum.rules.max_test_attempts} pogingen.
                  </p>
                </div>

                {/* Optional Category Filter Pills */}
                <div className="flex flex-wrap gap-1.5" role="group" aria-label="Filter op categorie">
                  {availableCategories.map((cat) => {
                    const active = categoryFilter === cat;
                    return (
                      <button
                        key={cat}
                        type="button"
                        onClick={() => setCategoryFilter(cat)}
                        className={`rounded-full px-3 py-1 text-xs font-semibold transition ${
                          active
                            ? 'bg-slate-900 text-white'
                            : 'border border-slate-200 bg-white text-slate-700 hover:bg-slate-100'
                        }`}
                      >
                        {CATEGORY_FILTER_LABELS[cat]}
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
                {visibleItems.map((item) => {
                  const stateItem =
                    activeStudent.items[item.id] ?? createInitialPortfolioItemState(item);
                  const evaluation = progression.itemEvaluations[item.id];
                  return (
                    <PortfolioItemCard
                      key={`${activeStudent.id}-${item.id}`}
                      item={item}
                      stateItem={stateItem}
                      evaluation={evaluation}
                      maxAttempts={curriculum.rules.max_test_attempts}
                      readOnly={readOnly}
                      onUpdateItem={(updater) => handleUpdatePortfolioItem(item, updater)}
                      onOpenRubric={handleOpenItemRubric}
                      onInspectRubricSnapshot={handleInspectRubricSnapshot}
                    />
                  );
                })}
              </div>
            </section>

            {/* Gate 2: Final Exam 4-Skill Panel */}
            <FinalExamPanel
              student={activeStudent}
              levelMeta={levelMeta}
              rules={curriculum.rules}
              progression={progression}
              readOnly={readOnly}
              onSetSkillAttemptScore={handleSetFinalExamSkillScore}
              onToggleSkillException={handleToggleFinalExamSkillException}
              onOpenFinalRubric={handleOpenFinalExamRubric}
            />
          </>
        )}
      </div>

      {/* 100-Point Interactive Rubric Modal */}
      {rubricModal ? (
        <RubricModal
          isOpen
          rubric={rubricModal.rubric}
          isFallback={rubricModal.isFallback}
          readOnly={
            rubricModal.kind === 'inspect_snapshot' ? true : readOnly || rubricModal.readOnly
          }
          attemptNumber={
            rubricModal.kind === 'inspect_snapshot' ? undefined : rubricModal.attemptNumber
          }
          maxAttempts={curriculum.rules.max_test_attempts}
          initialSnapshot={rubricModal.initialSnapshot}
          itemTitle={
            rubricModal.kind === 'final_exam'
              ? `Afsluitende Toets ${levelMeta?.code ?? ''} — ${rubricModal.skill === 'writing' ? 'Schrijven' : 'Spreken'}`
              : rubricModal.itemMeta.title
          }
          onClose={() => setRubricModal(null)}
          onSave={handleRubricSave}
        />
      ) : null}

      {/* Print-only A4 Portfolio Certificate (hidden on screen, visible on @media print) */}
      {activeStudent && levelMeta && progression ? (
        <PortfolioCertificate
          student={activeStudent}
          levelMeta={levelMeta}
          rules={curriculum.rules}
          progression={progression}
        />
      ) : null}
    </div>
  );
}

import { AlertTriangle, CheckCircle2, Info, X } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { AppFooter } from './components/layout/AppFooter';
import { AppHeader } from './components/layout/AppHeader';
import { PlacementView } from './components/placement/PlacementView';
import { PortfolioView } from './components/portfolio/PortfolioView';
import { SelfStudyView } from './components/selfstudy/SelfStudyView';
import {
  cefrToLevelId,
  curriculumMeta,
  getLevelMeta,
  getNextLevelId,
  placementMeta,
  rubricsIndex,
} from './data/loader';
import { getEffectivePlacementLevel } from './domain/placement';
import {
  createInitialFinalExamState,
  createInitialPortfolioItems,
  createPortfolioStudentFromPlacement,
  createPortfolioStudentRecord,
  evaluateProgression,
} from './domain/portfolio';
import {
  createDemoState,
  createEmptyState,
  exportAppStateJson,
  importAppStateJson,
  loadAppState,
  saveAppState,
} from './domain/storage';
import type { LevelId, PlacementTrackId } from './types/data';
import type {
  AppPersistedState,
  AppView,
  FlashcardStatus,
  PlacementStudentRecord,
  PortfolioStudentRecord,
  RoleMode,
} from './types/state';
import type { PlacementNewStudentInput } from './types/viewProps';

interface StatusToast {
  kind: 'success' | 'info' | 'error';
  message: string;
}

function readFileAsText(file: File): Promise<string> {
  if (typeof file.text === 'function') {
    return file.text();
  }
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(typeof reader.result === 'string' ? reader.result : '');
    reader.onerror = () => reject(new Error('Kon het JSON-bestand niet uitlezen.'));
    reader.readAsText(file, 'utf-8');
  });
}

function triggerJsonDownload(content: string, filename: string): void {
  const blob = new Blob([content], { type: 'application/json;charset=utf-8;' });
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

export default function App() {
  const initialLoadRef = useRef<ReturnType<typeof loadAppState> | null>(null);
  if (initialLoadRef.current === null) {
    initialLoadRef.current = loadAppState(curriculumMeta);
  }

  const [appState, setAppState] = useState<AppPersistedState>(() => initialLoadRef.current!.state);
  const [storageWarning, setStorageWarning] = useState<string | null>(
    () => initialLoadRef.current!.warning,
  );
  const [activeView, setActiveView] = useState<AppView>('placement');
  const [statusToast, setStatusToast] = useState<StatusToast | null>(null);
  const idCounterRef = useRef(0);

  const showToast = useCallback((kind: StatusToast['kind'], message: string) => {
    setStatusToast({ kind, message });
  }, []);

  // Auto-persist every state change under localStorage['engels_op_niveau_state_v1']
  useEffect(() => {
    saveAppState(appState);
  }, [appState]);

  // Auto-dismiss non-error status toasts after 5 seconds
  useEffect(() => {
    if (!statusToast || statusToast.kind === 'error') {
      return;
    }
    const timer = window.setTimeout(() => {
      setStatusToast(null);
    }, 5000);
    return () => window.clearTimeout(timer);
  }, [statusToast]);

  // ---------- Header Shell & Data Utilities ----------

  const handleRoleModeChange = useCallback((roleMode: RoleMode) => {
    setAppState((prev) => ({
      ...prev,
      roleMode,
    }));
  }, []);

  const handleLoadDemoCohort = useCallback(() => {
    const demo = createDemoState(curriculumMeta);
    setAppState(demo);
    setStorageWarning(null);
    showToast('success', 'Democohort geladen voor alle vier niveaus (A2, B1, B2 & C1).');
  }, [showToast]);

  const handleExportJsonBackup = useCallback(() => {
    const today = new Date().toISOString().slice(0, 10);
    const json = exportAppStateJson(appState);
    triggerJsonDownload(json, `engels_op_niveau_backup_${today}.json`);
    showToast('info', `JSON back-up gedownload (engels_op_niveau_backup_${today}.json).`);
  }, [appState, showToast]);

  const handleImportJsonBackup = useCallback(
    async (file: File) => {
      try {
        const raw = await readFileAsText(file);
        const { state, error } = importAppStateJson(raw);
        if (error || !state) {
          showToast('error', error ?? 'Ongeldig JSON back-upbestand.');
          return;
        }
        setAppState(state);
        setStorageWarning(null);
        showToast(
          'success',
          `Back-up hersteld: ${state.placementStudents.length} niveaumeting- en ${state.portfolioStudents.length} portfolio-studenten.`,
        );
      } catch {
        showToast('error', 'Kon het geselecteerde JSON-bestand niet lezen.');
      }
    },
    [showToast],
  );

  const handleClearAllData = useCallback(() => {
    setAppState((prev) => ({
      ...createEmptyState(),
      roleMode: prev.roleMode,
    }));
    setStorageWarning(null);
    showToast('info', 'Alle lokale gegevens zijn veilig gewist.');
  }, [showToast]);

  // ---------- View 1: Placement Callbacks ----------

  const handleActiveTrackChange = useCallback((trackId: PlacementTrackId) => {
    setAppState((prev) => ({
      ...prev,
      activePlacementTrackId: trackId,
    }));
  }, []);

  const handleAddPlacementStudent = useCallback(
    (initial?: PlacementNewStudentInput): PlacementStudentRecord => {
      const now = new Date().toISOString();
      idCounterRef.current += 1;
      const newRecord: PlacementStudentRecord = {
        id: `plc_${Date.now()}_${idCounterRef.current}_${Math.random().toString(36).slice(2, 6)}`,
        name: initial?.name?.trim() ?? '',
        studentNumber: initial?.studentNumber?.trim() || undefined,
        group: initial?.group?.trim() || undefined,
        trackId: initial?.trackId ?? appState.activePlacementTrackId,
        scores: {
          reading: initial?.scores?.reading ?? null,
          listening: initial?.scores?.listening ?? null,
          writing: initial?.scores?.writing ?? null,
          speaking: initial?.scores?.speaking ?? null,
        },
        overrideLevel: null,
        overrideNote: '',
        enrolledPortfolioId: null,
        createdAt: now,
        updatedAt: now,
      };

      setAppState((prev) => ({
        ...prev,
        placementStudents: [...prev.placementStudents, newRecord],
      }));

      return newRecord;
    },
    [appState.activePlacementTrackId],
  );

  const handleUpdatePlacementStudent = useCallback(
    (id: string, patch: Partial<PlacementStudentRecord>) => {
      const now = new Date().toISOString();
      setAppState((prev) => ({
        ...prev,
        placementStudents: prev.placementStudents.map((student) =>
          student.id === id
            ? {
                ...student,
                ...patch,
                updatedAt: now,
              }
            : student,
        ),
      }));
    },
    [],
  );

  const handleDeletePlacementStudent = useCallback((id: string) => {
    setAppState((prev) => ({
      ...prev,
      placementStudents: prev.placementStudents.filter((student) => student.id !== id),
    }));
  }, []);

  const handleImportPlacementStudents = useCallback(
    (imported: PlacementStudentRecord[]) => {
      if (imported.length === 0) {
        return;
      }
      setAppState((prev) => ({
        ...prev,
        placementStudents: [...prev.placementStudents, ...imported],
      }));
      showToast(
        'success',
        `${imported.length} ${imported.length === 1 ? 'student' : 'studenten'} geïmporteerd in de Niveaumeting.`,
      );
    },
    [showToast],
  );

  const handleEnrollPlacementStudent = useCallback(
    (studentId: string) => {
      const placementStudent = appState.placementStudents.find((s) => s.id === studentId);
      if (!placementStudent) {
        return;
      }

      const effectiveLevel = getEffectivePlacementLevel(placementStudent);
      if (!effectiveLevel) {
        showToast(
          'error',
          'Vul eerst alle 4 vaardigheden in of kies een handmatig niveau voordat je inschrijft.',
        );
        return;
      }

      const targetLevelId = cefrToLevelId(effectiveLevel);
      const targetLevelMeta = getLevelMeta(targetLevelId, curriculumMeta);
      const targetPortfolioId = placementStudent.enrolledPortfolioId ?? `port_${placementStudent.id}`;
      const now = new Date().toISOString();

      setAppState((prev) => {
        const existingIndex = prev.portfolioStudents.findIndex((p) => p.id === targetPortfolioId);
        let nextPortfolioStudents: PortfolioStudentRecord[];

        if (existingIndex >= 0) {
          const existing = prev.portfolioStudents[existingIndex];
          const levelChanged = existing.levelId !== targetLevelId;
          const updatedRecord: PortfolioStudentRecord = levelChanged
            ? {
                ...existing,
                name: placementStudent.name.trim() || existing.name,
                studentNumber: placementStudent.studentNumber,
                group: placementStudent.group,
                levelId: targetLevelId,
                weeksOnLevel: 0,
                startDate: now.slice(0, 10),
                items: createInitialPortfolioItems(targetLevelMeta),
                finalExam: createInitialFinalExamState(),
                updatedAt: now,
              }
            : {
                ...existing,
                name: placementStudent.name.trim() || existing.name,
                studentNumber: placementStudent.studentNumber,
                group: placementStudent.group,
                updatedAt: now,
              };

          nextPortfolioStudents = prev.portfolioStudents.map((item, idx) =>
            idx === existingIndex ? updatedRecord : item,
          );
        } else {
          const created = createPortfolioStudentFromPlacement(
            {
              ...placementStudent,
              enrolledPortfolioId: targetPortfolioId,
            },
            targetLevelId,
            targetLevelMeta,
          );
          nextPortfolioStudents = [...prev.portfolioStudents, created];
        }

        const nextPlacementStudents = prev.placementStudents.map((s) =>
          s.id === studentId
            ? {
                ...s,
                enrolledPortfolioId: targetPortfolioId,
                updatedAt: now,
              }
            : s,
        );

        return {
          ...prev,
          placementStudents: nextPlacementStudents,
          portfolioStudents: nextPortfolioStudents,
          selectedPortfolioStudentId: targetPortfolioId,
        };
      });

      setActiveView('portfolio');
      showToast(
        'success',
        `${placementStudent.name.trim() || 'Student'} ingeschreven in Taalportfolio (${targetLevelMeta.code} · ${targetLevelMeta.name}).`,
      );
    },
    [appState.placementStudents, showToast],
  );

  // ---------- View 2: Portfolio Callbacks ----------

  const handleSelectPortfolioStudent = useCallback((studentId: string) => {
    setAppState((prev) => ({
      ...prev,
      selectedPortfolioStudentId: studentId,
    }));
  }, []);

  const handleUpdatePortfolioStudent = useCallback(
    (
      studentId: string,
      updater: (prev: PortfolioStudentRecord) => PortfolioStudentRecord,
    ) => {
      setAppState((prev) => ({
        ...prev,
        portfolioStudents: prev.portfolioStudents.map((student) =>
          student.id === studentId ? updater(student) : student,
        ),
      }));
    },
    [],
  );

  const handleAddPortfolioStudent = useCallback(
    (
      name: string,
      levelId: LevelId,
      meta?: { studentNumber?: string; group?: string },
    ): PortfolioStudentRecord => {
      idCounterRef.current += 1;
      const levelMeta = getLevelMeta(levelId, curriculumMeta);
      const record = createPortfolioStudentRecord(
        {
          id: `port_${levelId}_${Date.now()}_${idCounterRef.current}`,
          name,
          studentNumber: meta?.studentNumber,
          group: meta?.group,
          levelId,
          weeksOnLevel: 0,
        },
        levelMeta,
      );

      setAppState((prev) => ({
        ...prev,
        portfolioStudents: [...prev.portfolioStudents, record],
        selectedPortfolioStudentId: record.id,
      }));

      showToast(
        'success',
        `${record.name} toegevoegd aan Taalportfolio (${levelMeta.code} · ${levelMeta.name}).`,
      );

      return record;
    },
    [showToast],
  );

  const handlePromotePortfolioStudent = useCallback(
    (studentId: string) => {
      const target = appState.portfolioStudents.find((s) => s.id === studentId);
      if (!target) {
        return;
      }

      const currentMeta = getLevelMeta(target.levelId, curriculumMeta);
      const progression = evaluateProgression(target, currentMeta, curriculumMeta.rules);
      if (!progression.canProgress) {
        showToast(
          'error',
          `${target.name} voldoet nog niet aan alle doorstroomvoorwaarden voor ${currentMeta.code}.`,
        );
        return;
      }

      const nextLevelId = getNextLevelId(target.levelId);
      if (!nextLevelId) {
        showToast(
          'success',
          `${target.name} heeft niveau C1 (Perfectionist) volledig afgerond richting C2!`,
        );
        return;
      }

      const nextMeta = getLevelMeta(nextLevelId, curriculumMeta);
      const now = new Date().toISOString();

      setAppState((prev) => ({
        ...prev,
        portfolioStudents: prev.portfolioStudents.map((student) =>
          student.id === studentId
            ? {
                ...student,
                levelId: nextLevelId,
                weeksOnLevel: 0,
                startDate: now.slice(0, 10),
                items: createInitialPortfolioItems(nextMeta),
                finalExam: createInitialFinalExamState(),
                updatedAt: now,
              }
            : student,
        ),
        selectedPortfolioStudentId: studentId,
      }));

      showToast(
        'success',
        `${target.name} is doorgestroomd van ${currentMeta.code} naar ${nextMeta.code} (${nextMeta.name})!`,
      );
    },
    [appState.portfolioStudents, showToast],
  );

  // ---------- View 3: Self-Study Callbacks ----------

  const handleUpdateFlashcardMastery = useCallback(
    (cardKey: string, nextStatus: FlashcardStatus, wasCorrect: boolean) => {
      const now = new Date().toISOString();
      setAppState((prev) => {
        const existing = prev.selfStudyProgress.flashcardMastery[cardKey];
        return {
          ...prev,
          selfStudyProgress: {
            ...prev.selfStudyProgress,
            flashcardMastery: {
              ...prev.selfStudyProgress.flashcardMastery,
              [cardKey]: {
                status: nextStatus,
                seenCount: (existing?.seenCount ?? 0) + 1,
                correctCount: (existing?.correctCount ?? 0) + (wasCorrect ? 1 : 0),
                lastReviewedAt: now,
              },
            },
          },
        };
      });
    },
    [],
  );

  const handleRecordQuizResult = useCallback((quizKey: string, scorePct: number) => {
    const now = new Date().toISOString();
    setAppState((prev) => {
      const existing = prev.selfStudyProgress.quizResults[quizKey];
      const bestScorePct = Math.max(existing?.bestScorePct ?? 0, scorePct);
      const passed = (existing?.passed ?? false) || scorePct >= 70;
      return {
        ...prev,
        selfStudyProgress: {
          ...prev.selfStudyProgress,
          quizResults: {
            ...prev.selfStudyProgress.quizResults,
            [quizKey]: {
              bestScorePct,
              lastScorePct: scorePct,
              passed,
              attempts: (existing?.attempts ?? 0) + 1,
              lastAttemptAt: now,
            },
          },
        },
      };
    });
  }, []);

  const handleMarkListeningCompleted = useCallback((trackId: string, completed = true) => {
    setAppState((prev) => ({
      ...prev,
      selfStudyProgress: {
        ...prev.selfStudyProgress,
        listeningCompleted: {
          ...prev.selfStudyProgress.listeningCompleted,
          [trackId]: completed,
        },
      },
    }));
  }, []);

  return (
    <div className="flex min-h-screen flex-col bg-slate-50 text-slate-900 print:bg-white">
      <AppHeader
        activeView={activeView}
        roleMode={appState.roleMode}
        placementCount={appState.placementStudents.length}
        portfolioCount={appState.portfolioStudents.length}
        onViewChange={setActiveView}
        onRoleModeChange={handleRoleModeChange}
        onLoadDemoCohort={handleLoadDemoCohort}
        onExportJsonBackup={handleExportJsonBackup}
        onImportJsonBackup={handleImportJsonBackup}
        onClearAllData={handleClearAllData}
      />

      {/* Main Content Container */}
      <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6 lg:px-8 print:max-w-none print:p-0">
        {/* Corrupt localStorage Self-Recovery Warning Banner */}
        {storageWarning ? (
          <div
            role="alert"
            className="mb-5 flex items-start justify-between gap-3 rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-950 shadow-xs print:hidden"
          >
            <div className="flex items-start gap-2.5">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" />
              <div>
                <p className="font-bold text-amber-900">Automatisch herstel lokale opslag</p>
                <p className="mt-0.5 text-xs text-amber-800">{storageWarning}</p>
              </div>
            </div>
            <button
              type="button"
              aria-label="Waarschuwing sluiten"
              onClick={() => setStorageWarning(null)}
              className="rounded-lg p-1 text-amber-700 transition hover:bg-amber-100 hover:text-amber-950"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        ) : null}

        {/* Non-Intrusive Action Status Toast */}
        {statusToast ? (
          <div
            role="status"
            aria-live="polite"
            className={`mb-5 flex items-center justify-between gap-3 rounded-xl border px-4 py-3 text-sm font-medium shadow-xs print:hidden ${
              statusToast.kind === 'success'
                ? 'border-emerald-200 bg-emerald-50 text-emerald-900'
                : statusToast.kind === 'error'
                  ? 'border-red-200 bg-red-50 text-red-900'
                  : 'border-blue-200 bg-blue-50 text-blue-900'
            }`}
          >
            <div className="flex items-center gap-2">
              {statusToast.kind === 'success' ? (
                <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-700" />
              ) : statusToast.kind === 'error' ? (
                <AlertTriangle className="h-4 w-4 shrink-0 text-red-700" />
              ) : (
                <Info className="h-4 w-4 shrink-0 text-blue-700" />
              )}
              <span>{statusToast.message}</span>
            </div>
            <button
              type="button"
              aria-label="Melding sluiten"
              onClick={() => setStatusToast(null)}
              className="rounded-lg p-1 opacity-75 transition hover:bg-black/5 hover:opacity-100"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        ) : null}

        {/* Active Top-Level View */}
        {activeView === 'placement' ? (
          <PlacementView
            roleMode={appState.roleMode}
            curriculum={curriculumMeta}
            placementMeta={placementMeta}
            rubricsIndex={rubricsIndex}
            activeTrackId={appState.activePlacementTrackId}
            students={appState.placementStudents}
            onActiveTrackChange={handleActiveTrackChange}
            onAddStudent={handleAddPlacementStudent}
            onUpdateStudent={handleUpdatePlacementStudent}
            onDeleteStudent={handleDeletePlacementStudent}
            onImportStudents={handleImportPlacementStudents}
            onEnrollStudent={handleEnrollPlacementStudent}
          />
        ) : activeView === 'portfolio' ? (
          <PortfolioView
            roleMode={appState.roleMode}
            curriculum={curriculumMeta}
            rubricsIndex={rubricsIndex}
            students={appState.portfolioStudents}
            selectedStudentId={appState.selectedPortfolioStudentId}
            onSelectStudent={handleSelectPortfolioStudent}
            onUpdateStudent={handleUpdatePortfolioStudent}
            onAddPortfolioStudent={handleAddPortfolioStudent}
            onPromoteStudent={handlePromotePortfolioStudent}
          />
        ) : (
          <SelfStudyView
            roleMode={appState.roleMode}
            curriculum={curriculumMeta}
            progress={appState.selfStudyProgress}
            onUpdateFlashcardMastery={handleUpdateFlashcardMastery}
            onRecordQuizResult={handleRecordQuizResult}
            onMarkListeningCompleted={handleMarkListeningCompleted}
          />
        )}
      </main>

      <AppFooter />
    </div>
  );
}

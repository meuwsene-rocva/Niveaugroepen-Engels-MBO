import {
  ArrowRight,
  BookOpen,
  CheckCircle2,
  ClipboardCheck,
  Clock,
  Headphones,
  Info,
  Languages,
  Layers,
  Sparkles,
} from 'lucide-react';
import { useMemo, useState } from 'react';
import {
  LEVEL_ORDER,
  availableSelfStudyLevels,
  getLevelMeta,
  selfStudyByLevel as defaultSelfStudyByLevel,
} from '../../data/loader';
import type {
  LevelId,
  PortfolioCategory,
  SelfStudyLevelData,
} from '../../types/data';
import type { SelfStudyViewProps } from '../../types/viewProps';
import { LevelBadge } from '../shared/LevelBadge';
import { FlashcardsTab, buildLevelFlashcards } from './FlashcardsTab';
import { ListeningTab, buildListeningExercises } from './ListeningTab';
import { QuizzesTab } from './QuizzesTab';

type SelfStudyTab = 'flashcards' | 'quizzes' | 'listening';

const CATEGORY_LABELS_NL: Record<PortfolioCategory, string> = {
  basis: 'Basisvaardigheid',
  vocabulary: 'Vocabulaire',
  grammar: 'Grammatica',
  skills: 'ERK Vaardigheden',
  writing: 'Schrijven',
  speaking: 'Spreken',
  reading_book: 'Boek & Lezen',
};

function collectQuizKeys(levelData: SelfStudyLevelData): string[] {
  const keys: string[] = [];

  for (const unit of levelData.grammar_units) {
    if (unit.exercises.length > 0) {
      keys.push(`${levelData.level_id}:grammar:${unit.id}`);
    }
    if (unit.deepening_exercises && unit.deepening_exercises.length > 0) {
      keys.push(`${levelData.level_id}:grammar_deep:${unit.id}`);
    }
  }
  for (const enrich of levelData.grammar_enrichment_units ?? []) {
    if (enrich.exercises.length > 0) {
      keys.push(`${levelData.level_id}:grammar_enrich:${enrich.id}`);
    }
    if (enrich.deepening_exercises && enrich.deepening_exercises.length > 0) {
      keys.push(`${levelData.level_id}:grammar_enrich_deep:${enrich.id}`);
    }
  }
  for (const unit of levelData.vocabulary_units) {
    if (unit.exercises.length > 0) {
      keys.push(`${levelData.level_id}:vocab:${unit.id}`);
    }
  }
  for (const unit of levelData.erk_units) {
    if (unit.reading.questions.length > 0) {
      keys.push(`${levelData.level_id}:erk_reading:${unit.id}`);
    }
  }
  for (const mod of levelData.collocation_modules) {
    for (const lesson of mod.lessons) {
      if (lesson.exercises.length > 0) {
        keys.push(`${levelData.level_id}:colloc:${mod.id}:l${lesson.lesson_number}`);
      }
    }
  }

  return keys;
}

export function SelfStudyView({
  roleMode,
  curriculum,
  progress,
  selfStudyByLevel: selfStudyByLevelOverride,
  availableLevels: availableLevelsOverride,
  onUpdateFlashcardMastery,
  onRecordQuizResult,
  onMarkListeningCompleted,
}: SelfStudyViewProps) {
  const resolvedByLevel = selfStudyByLevelOverride ?? defaultSelfStudyByLevel;

  const resolvedAvailableLevels = useMemo(() => {
    if (availableLevelsOverride) {
      return availableLevelsOverride;
    }
    if (selfStudyByLevelOverride) {
      return LEVEL_ORDER.filter((lvl) => selfStudyByLevelOverride[lvl] !== null);
    }
    return availableSelfStudyLevels;
  }, [availableLevelsOverride, selfStudyByLevelOverride]);

  const [selectedLevel, setSelectedLevel] = useState<LevelId>(
    () => resolvedAvailableLevels[0] ?? 'b1',
  );
  const [activeTab, setActiveTab] = useState<SelfStudyTab>('flashcards');

  const activeLevelMeta = useMemo(
    () => getLevelMeta(selectedLevel, curriculum),
    [selectedLevel, curriculum],
  );
  const activeLevelData = resolvedByLevel[selectedLevel] ?? null;

  const levelMetrics = useMemo(() => {
    if (!activeLevelData) {
      return null;
    }
    const cards = buildLevelFlashcards(activeLevelData);
    const masteredCards = cards.filter(
      (c) => progress.flashcardMastery[c.cardKey]?.status === 'mastered',
    ).length;

    const quizKeys = collectQuizKeys(activeLevelData);
    const passedQuizzes = quizKeys.filter(
      (key) => progress.quizResults[key]?.passed,
    ).length;

    const listeningItems = buildListeningExercises(activeLevelData);
    const completedListening = listeningItems.filter((item) =>
      Boolean(progress.listeningCompleted[item.track.id]),
    ).length;

    return {
      totalCards: cards.length,
      masteredCards,
      totalQuizzes: quizKeys.length,
      passedQuizzes,
      totalListening: listeningItems.length,
      completedListening,
    };
  }, [activeLevelData, progress]);

  return (
    <div className="space-y-6">
      {/* Top Banner & Multi-Level Switcher */}
      <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs sm:p-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-slate-100 px-3 py-1 text-xs font-semibold text-slate-700">
                <Sparkles className="h-3.5 w-3.5 text-slate-600" />
                Zelfstudie-oefenomgeving
              </span>
              <span className="rounded-full bg-blue-50 px-2.5 py-1 text-xs font-medium text-blue-800">
                {roleMode === 'student'
                  ? 'Studentmodus · Voortgang wordt lokaal opgeslagen'
                  : roleMode === 'slb'
                    ? 'SLB-modus · Alle oefeningen vrij te bekijken en te testen'
                    : 'Docentmodus · Alle oefeningen vrij te demonstreren en te testen'}
              </span>
            </div>
            <h2 className="mt-2 text-xl font-extrabold tracking-tight text-slate-900 sm:text-2xl">
              Oefen zelfstandig met flashcards, quizzen &amp; luisteraudio
            </h2>
            <p className="mt-1 max-w-3xl text-sm text-slate-600">
              Kies een ERK-niveau hieronder. Alle oefeningen sluiten direct aan op het
              taalportfolio (70%-cesuur) en bevatten uitsluitend oefenmateriaal — zonder
              vertrouwelijke toetsopgaven.
            </p>
          </div>
        </div>

        {/* 4-Level CEFR Selector Buttons */}
        <div
          className="mt-5 grid grid-cols-2 gap-2.5 sm:grid-cols-4"
          role="group"
          aria-label="Kies ERK-niveau"
        >
          {LEVEL_ORDER.map((lvl) => {
            const meta = getLevelMeta(lvl, curriculum);
            const data = resolvedByLevel[lvl];
            const isAvailable = data !== null;
            const isSelected = selectedLevel === lvl;

            return (
              <button
                key={lvl}
                type="button"
                data-testid={`selfstudy-level-${lvl}`}
                aria-pressed={isSelected}
                onClick={() => setSelectedLevel(lvl)}
                className={`flex flex-col items-start rounded-xl border-2 px-3.5 py-3 text-left transition-all ${
                  isSelected
                    ? 'shadow-sm'
                    : 'border-slate-200 bg-white hover:border-slate-300 hover:bg-slate-50/70'
                }`}
                style={
                  isSelected
                    ? {
                        borderColor: meta.color,
                        backgroundColor: meta.accent_bg,
                      }
                    : undefined
                }
              >
                <div className="flex w-full items-center justify-between gap-2">
                  <span
                    className="inline-flex items-center rounded-md px-2 py-0.5 text-xs font-extrabold tracking-wide text-white"
                    style={{ backgroundColor: meta.color }}
                  >
                    {meta.code}
                  </span>
                  {isAvailable ? (
                    <span className="inline-flex items-center gap-1 rounded-full bg-white/90 px-2 py-0.5 text-[11px] font-semibold text-emerald-700">
                      <CheckCircle2 className="h-3 w-3" />
                      Actief
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-500">
                      <Clock className="h-3 w-3" />
                      Binnenkort
                    </span>
                  )}
                </div>
                <span className="mt-2 text-sm font-bold text-slate-900">
                  {meta.name}
                </span>
                <span className="text-xs text-slate-600">
                  {meta.progression_label}
                </span>
              </button>
            );
          })}
        </div>
      </section>

      {/* Pending Level Empty State (silent fallback, informative curriculum preview) */}
      {activeLevelData === null ? (
        <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs sm:p-8">
          <div className="flex flex-wrap items-start justify-between gap-4 border-b border-slate-100 pb-5">
            <div className="space-y-2">
              <div className="flex flex-wrap items-center gap-2">
                <LevelBadge level={activeLevelMeta.id} showName size="lg" />
                <span className="inline-flex items-center gap-1.5 rounded-full border border-amber-300 bg-amber-50 px-3 py-1 text-xs font-bold text-amber-900">
                  <Clock className="h-3.5 w-3.5" />
                  Binnenkort beschikbaar
                </span>
              </div>
              <h3 className="text-xl font-bold text-slate-900">
                Zelfstudiemateriaal voor {activeLevelMeta.code} ({activeLevelMeta.name}) is in
                voorbereiding
              </h3>
              <p className="max-w-3xl text-sm leading-relaxed text-slate-600">
                {activeLevelMeta.cefr_global}
              </p>
            </div>

            {resolvedAvailableLevels.length > 0 ? (
              <button
                type="button"
                onClick={() => setSelectedLevel(resolvedAvailableLevels[0])}
                className="inline-flex items-center gap-2 rounded-xl bg-slate-900 px-4 py-2.5 text-sm font-semibold text-white shadow-xs hover:bg-slate-800"
              >
                <span>
                  Oefen op{' '}
                  {getLevelMeta(resolvedAvailableLevels[0], curriculum).code} —{' '}
                  {getLevelMeta(resolvedAvailableLevels[0], curriculum).name}
                </span>
                <ArrowRight className="h-4 w-4" />
              </button>
            ) : null}
          </div>

          {/* Instruction Language Policy & Lesson Structure */}
          <div className="mt-5 grid grid-cols-1 gap-4 md:grid-cols-2">
            <div
              className="rounded-xl border p-4"
              style={{
                borderColor: `${activeLevelMeta.color}40`,
                backgroundColor: activeLevelMeta.accent_bg,
              }}
            >
              <h4
                className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider"
                style={{ color: activeLevelMeta.color }}
              >
                <Languages className="h-4 w-4" />
                Instructietaalbeleid ({activeLevelMeta.code})
              </h4>
              <p className="mt-1.5 text-sm leading-relaxed text-slate-800">
                {activeLevelMeta.instruction_language}
              </p>
            </div>

            <div className="rounded-xl border border-slate-200 bg-slate-50 p-4">
              <h4 className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-slate-600">
                <Info className="h-4 w-4" />
                Lesstructuur &amp; Doorstroomdoel
              </h4>
              <p className="mt-1.5 text-sm leading-relaxed text-slate-700">
                Doel: <strong>{activeLevelMeta.progression_label}</strong> ·{' '}
                {activeLevelMeta.lesson_structure.total_minutes} minuten per les (
                {activeLevelMeta.lesson_structure.plenary_minutes} min plenair,{' '}
                {activeLevelMeta.lesson_structure.independent_minutes} min zelfstandig
                werken).
              </p>
            </div>
          </div>

          {/* Planned Curriculum Modules */}
          <div className="mt-6">
            <h4 className="mb-3 text-sm font-bold text-slate-900">
              Geplande curriculummodules voor {activeLevelMeta.code} (
              {activeLevelMeta.portfolio_items.length} portfolio-onderdelen)
            </h4>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {activeLevelMeta.portfolio_items.map((item) => (
                <div
                  key={item.id}
                  className="rounded-xl border border-slate-200 bg-slate-50/70 p-3.5"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="rounded-full bg-white px-2 py-0.5 text-[11px] font-semibold text-slate-600 ring-1 ring-slate-200">
                      {CATEGORY_LABELS_NL[item.category]}
                    </span>
                    <span className="text-[11px] font-semibold text-slate-500">
                      Cesuur ≥{item.pass_pct}%
                    </span>
                  </div>
                  <p className="mt-2 text-sm font-bold text-slate-900">{item.title}</p>
                  <p className="mt-1 text-xs leading-relaxed text-slate-600">
                    {item.ai_proof}
                  </p>
                </div>
              ))}
            </div>
          </div>
        </section>
      ) : (
        <>
          {/* Available Level Context & Progress Summary Strip */}
          <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div className="space-y-1.5">
                <div className="flex flex-wrap items-center gap-2">
                  <LevelBadge level={activeLevelData.level_id} showName size="md" />
                  <span className="text-xs font-semibold text-slate-500">
                    {activeLevelData.progression_label}
                  </span>
                </div>
                <h3 className="text-lg font-bold text-slate-900">
                  {activeLevelData.title}
                </h3>
                <p className="max-w-3xl text-xs leading-relaxed text-slate-600">
                  <span className="font-semibold text-slate-700">Instructietaal: </span>
                  {activeLevelData.instruction_language_note}
                </p>
              </div>

              {/* Live Level Progress Pills */}
              {levelMetrics ? (
                <div className="grid grid-cols-3 gap-2.5 sm:gap-3">
                  <div className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-center">
                    <p className="text-[11px] font-medium text-slate-500">
                      Flashcards
                    </p>
                    <p className="mt-0.5 text-sm font-extrabold text-slate-900">
                      {levelMetrics.masteredCards} / {levelMetrics.totalCards}
                    </p>
                    <p className="text-[10px] text-emerald-700">beheerst</p>
                  </div>

                  <div className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-center">
                    <p className="text-[11px] font-medium text-slate-500">Quizzen</p>
                    <p className="mt-0.5 text-sm font-extrabold text-slate-900">
                      {levelMetrics.passedQuizzes} / {levelMetrics.totalQuizzes}
                    </p>
                    <p className="text-[10px] text-emerald-700">≥70% behaald</p>
                  </div>

                  <div className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-center">
                    <p className="text-[11px] font-medium text-slate-500">
                      Luisteren
                    </p>
                    <p className="mt-0.5 text-sm font-extrabold text-slate-900">
                      {levelMetrics.completedListening} /{' '}
                      {levelMetrics.totalListening}
                    </p>
                    <p className="text-[10px] text-emerald-700">afgerond</p>
                  </div>
                </div>
              ) : null}
            </div>

            {/* 3-Tab Self-Study Mode Switcher */}
            <div
              role="tablist"
              aria-label="Zelfstudie-onderdelen"
              className="mt-5 flex flex-wrap gap-2 border-t border-slate-100 pt-4"
            >
              <button
                type="button"
                role="tab"
                id="tab-selfstudy-flashcards"
                aria-selected={activeTab === 'flashcards'}
                aria-controls="panel-selfstudy-flashcards"
                data-testid="selfstudy-tab-flashcards"
                onClick={() => setActiveTab('flashcards')}
                className={`inline-flex items-center gap-2 rounded-xl border px-4 py-2.5 text-sm font-bold transition-all ${
                  activeTab === 'flashcards'
                    ? 'text-white shadow-xs'
                    : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50'
                }`}
                style={
                  activeTab === 'flashcards'
                    ? {
                        backgroundColor: activeLevelMeta.color,
                        borderColor: activeLevelMeta.color,
                      }
                    : undefined
                }
              >
                <Layers className="h-4 w-4" />
                <span>Flashcards</span>
                {levelMetrics ? (
                  <span
                    className={`rounded-full px-2 py-0.5 text-xs ${
                      activeTab === 'flashcards'
                        ? 'bg-white/20 text-white'
                        : 'bg-slate-100 text-slate-600'
                    }`}
                  >
                    {levelMetrics.totalCards}
                  </span>
                ) : null}
              </button>

              <button
                type="button"
                role="tab"
                id="tab-selfstudy-quizzes"
                aria-selected={activeTab === 'quizzes'}
                aria-controls="panel-selfstudy-quizzes"
                data-testid="selfstudy-tab-quizzes"
                onClick={() => setActiveTab('quizzes')}
                className={`inline-flex items-center gap-2 rounded-xl border px-4 py-2.5 text-sm font-bold transition-all ${
                  activeTab === 'quizzes'
                    ? 'text-white shadow-xs'
                    : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50'
                }`}
                style={
                  activeTab === 'quizzes'
                    ? {
                        backgroundColor: activeLevelMeta.color,
                        borderColor: activeLevelMeta.color,
                      }
                    : undefined
                }
              >
                <ClipboardCheck className="h-4 w-4" />
                <span>Oefenquizzen</span>
                {levelMetrics ? (
                  <span
                    className={`rounded-full px-2 py-0.5 text-xs ${
                      activeTab === 'quizzes'
                        ? 'bg-white/20 text-white'
                        : 'bg-slate-100 text-slate-600'
                    }`}
                  >
                    {levelMetrics.totalQuizzes}
                  </span>
                ) : null}
              </button>

              <button
                type="button"
                role="tab"
                id="tab-selfstudy-listening"
                aria-selected={activeTab === 'listening'}
                aria-controls="panel-selfstudy-listening"
                data-testid="selfstudy-tab-listening"
                onClick={() => setActiveTab('listening')}
                className={`inline-flex items-center gap-2 rounded-xl border px-4 py-2.5 text-sm font-bold transition-all ${
                  activeTab === 'listening'
                    ? 'text-white shadow-xs'
                    : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50'
                }`}
                style={
                  activeTab === 'listening'
                    ? {
                        backgroundColor: activeLevelMeta.color,
                        borderColor: activeLevelMeta.color,
                      }
                    : undefined
                }
              >
                <Headphones className="h-4 w-4" />
                <span>Luisteren (MP3)</span>
                {levelMetrics ? (
                  <span
                    className={`rounded-full px-2 py-0.5 text-xs ${
                      activeTab === 'listening'
                        ? 'bg-white/20 text-white'
                        : 'bg-slate-100 text-slate-600'
                    }`}
                  >
                    {levelMetrics.totalListening}
                  </span>
                ) : null}
              </button>
            </div>
          </section>

          {/* Active Self-Study Tab Content */}
          <div
            role="tabpanel"
            id={`panel-selfstudy-${activeTab}`}
            aria-labelledby={`tab-selfstudy-${activeTab}`}
          >
            {activeTab === 'flashcards' ? (
              <FlashcardsTab
                key={activeLevelData.level_id}
                levelData={activeLevelData}
                accentColor={activeLevelMeta.color}
                accentBg={activeLevelMeta.accent_bg}
                progress={progress}
                onUpdateFlashcardMastery={onUpdateFlashcardMastery}
              />
            ) : null}

            {activeTab === 'quizzes' ? (
              <QuizzesTab
                key={activeLevelData.level_id}
                levelData={activeLevelData}
                accentColor={activeLevelMeta.color}
                accentBg={activeLevelMeta.accent_bg}
                progress={progress}
                onRecordQuizResult={onRecordQuizResult}
              />
            ) : null}

            {activeTab === 'listening' ? (
              <ListeningTab
                key={activeLevelData.level_id}
                levelData={activeLevelData}
                accentColor={activeLevelMeta.color}
                accentBg={activeLevelMeta.accent_bg}
                progress={progress}
                onRecordQuizResult={onRecordQuizResult}
                onMarkListeningCompleted={onMarkListeningCompleted}
              />
            ) : null}
          </div>

          {/* Footer Pedagogical Note */}
          <div className="flex items-center gap-2 rounded-xl border border-slate-200/80 bg-white/80 px-4 py-3 text-xs text-slate-500">
            <BookOpen className="h-4 w-4 shrink-0 text-slate-400" />
            <span>
              Tip: behaal minimaal 70% op de oefenquizzen en luisteroefeningen ter
              voorbereiding op de klassikale portfoliotoetsen (AI-proof).
            </span>
          </div>
        </>
      )}
    </div>
  );
}

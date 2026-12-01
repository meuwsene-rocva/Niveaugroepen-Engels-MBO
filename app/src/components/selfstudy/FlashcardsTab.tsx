import {
  ArrowLeft,
  ArrowLeftRight,
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  List,
  RefreshCw,
  RotateCcw,
  Shuffle,
  Volume2,
} from 'lucide-react';
import { useCallback, useEffect, useMemo, useState } from 'react';
import type { SelfStudyLevelData } from '../../types/data';
import type { FlashcardStatus, SelfStudyProgressState } from '../../types/state';

export interface FlashcardItem {
  cardKey: string;
  sourceType: 'vocab' | 'collocation';
  partOrTrack: string;
  unitId: string;
  unitLabel: string;
  termEn: string;
  categoryLabel: string;
  translationNl: string;
  definitionEn: string;
  example: string;
}

export function buildLevelFlashcards(levelData: SelfStudyLevelData): FlashcardItem[] {
  const cards: FlashcardItem[] = [];

  for (const unit of levelData.vocabulary_units) {
    const unitLabel = `Unit ${unit.unit_number}: ${unit.theme}`;
    unit.words.forEach((word, idx) => {
      cards.push({
        cardKey: `${levelData.level_id}:vocab:${unit.id}:${idx}`,
        sourceType: 'vocab',
        partOrTrack: unit.part,
        unitId: `vocab:${unit.id}`,
        unitLabel,
        termEn: word.word,
        categoryLabel: word.pos,
        translationNl: word.translation_nl,
        definitionEn: word.definition_en,
        example: word.example,
      });
    });
  }

  for (const mod of levelData.collocation_modules) {
    for (const lesson of mod.lessons) {
      const unitLabel = `${mod.track} · Les ${lesson.lesson_number}: ${lesson.title}`;
      lesson.collocations.forEach((col, idx) => {
        cards.push({
          cardKey: `${levelData.level_id}:colloc:${mod.id}:l${lesson.lesson_number}:${idx}`,
          sourceType: 'collocation',
          partOrTrack: mod.track,
          unitId: `colloc:${mod.id}:l${lesson.lesson_number}`,
          unitLabel,
          termEn: col.phrase,
          categoryLabel: col.category,
          translationNl: col.translation_nl,
          definitionEn: col.meaning_en,
          example: col.example,
        });
      });
    }
  }

  return cards;
}

function shuffleOrder(length: number): number[] {
  const indices = Array.from({ length }, (_, idx) => idx);
  for (let i = indices.length - 1; i > 0; i -= 1) {
    const j = Math.floor(Math.random() * (i + 1));
    const tmp = indices[i];
    indices[i] = indices[j];
    indices[j] = tmp;
  }
  return indices;
}

function canUseSpeechSynthesis(): boolean {
  return (
    typeof window !== 'undefined' &&
    'speechSynthesis' in window &&
    typeof window.SpeechSynthesisUtterance !== 'undefined'
  );
}

function speakBritishEnglish(text: string): void {
  if (!canUseSpeechSynthesis()) {
    return;
  }
  try {
    window.speechSynthesis.cancel();
    const utterance = new window.SpeechSynthesisUtterance(text);
    utterance.lang = 'en-GB';
    utterance.rate = 0.95;
    window.speechSynthesis.speak(utterance);
  } catch {
    // Fail silently if speech synthesis is unavailable or blocked.
  }
}

type DeckSourceFilter = 'vocab' | 'collocation';
type DirectionMode = 'en_to_nl' | 'nl_to_en';

export interface FlashcardsTabProps {
  levelData: SelfStudyLevelData;
  accentColor: string;
  accentBg: string;
  progress: SelfStudyProgressState;
  onUpdateFlashcardMastery: (
    cardKey: string,
    nextStatus: FlashcardStatus,
    wasCorrect: boolean,
  ) => void;
}

export function FlashcardsTab({
  levelData,
  accentColor,
  accentBg,
  progress,
  onUpdateFlashcardMastery,
}: FlashcardsTabProps) {
  const allCards = useMemo(() => buildLevelFlashcards(levelData), [levelData]);
  const hasCollocations = levelData.collocation_modules.length > 0;
  const hasSpeech = useMemo(() => canUseSpeechSynthesis(), []);

  const hasVocab = levelData.vocabulary_units.some((u) => u.words.length > 0);
  const [deckSource, setDeckSource] = useState<DeckSourceFilter>(() =>
    hasVocab ? 'vocab' : hasCollocations ? 'collocation' : 'vocab',
  );
  const [selectedPart, setSelectedPart] = useState<string>('ALL');
  const [selectedUnitId, setSelectedUnitId] = useState<string>('ALL');
  const [onlyUnmastered, setOnlyUnmastered] = useState(false);
  const [direction, setDirection] = useState<DirectionMode>('en_to_nl');
  const [shuffleMap, setShuffleMap] = useState<number[] | null>(null);
  const [currentIndex, setCurrentIndex] = useState(0);
  const [isFlipped, setIsFlipped] = useState(false);
  const [showWordList, setShowWordList] = useState(false);

  const sourceCards = useMemo(
    () => allCards.filter((card) => card.sourceType === deckSource),
    [allCards, deckSource],
  );

  // Unique part/track labels in original order (e.g., P1, P2, P3 or M1, M2 or Track A, Track B)
  const availableParts = useMemo(() => {
    const seen = new Set<string>();
    const list: string[] = [];
    for (const card of sourceCards) {
      if (!seen.has(card.partOrTrack)) {
        seen.add(card.partOrTrack);
        list.push(card.partOrTrack);
      }
    }
    return list;
  }, [sourceCards]);

  // Unique units within the active source + part filter
  const availableUnits = useMemo(() => {
    const seen = new Set<string>();
    const list: Array<{ id: string; label: string; part: string }> = [];
    for (const card of sourceCards) {
      if (selectedPart !== 'ALL' && card.partOrTrack !== selectedPart) {
        continue;
      }
      if (!seen.has(card.unitId)) {
        seen.add(card.unitId);
        list.push({
          id: card.unitId,
          label: card.unitLabel,
          part: card.partOrTrack,
        });
      }
    }
    return list;
  }, [sourceCards, selectedPart]);

  // Cards matching source + part + unit (before onlyUnmastered filter — used for deck mastery bar)
  const scopeCards = useMemo(
    () =>
      sourceCards.filter((card) => {
        if (selectedPart !== 'ALL' && card.partOrTrack !== selectedPart) {
          return false;
        }
        if (selectedUnitId !== 'ALL' && card.unitId !== selectedUnitId) {
          return false;
        }
        return true;
      }),
    [sourceCards, selectedPart, selectedUnitId],
  );

  const filteredCards = useMemo(() => {
    if (!onlyUnmastered) {
      return scopeCards;
    }
    return scopeCards.filter(
      (card) => progress.flashcardMastery[card.cardKey]?.status !== 'mastered',
    );
  }, [scopeCards, onlyUnmastered, progress.flashcardMastery]);

  // Ordered deck (respects shuffle if active and matching current length)
  const activeDeck = useMemo(() => {
    if (shuffleMap && shuffleMap.length === filteredCards.length) {
      return shuffleMap.map((idx) => filteredCards[idx]);
    }
    return filteredCards;
  }, [filteredCards, shuffleMap]);

  const safeIndex =
    activeDeck.length > 0 ? Math.min(currentIndex, activeDeck.length - 1) : 0;
  const currentCard = activeDeck[safeIndex] ?? null;

  const masteryStats = useMemo(() => {
    let mastered = 0;
    let learning = 0;
    for (const card of scopeCards) {
      const status = progress.flashcardMastery[card.cardKey]?.status;
      if (status === 'mastered') {
        mastered += 1;
      } else if (status === 'learning') {
        learning += 1;
      }
    }
    const total = scopeCards.length;
    const pct = total > 0 ? Math.round((mastered / total) * 100) : 0;
    return { mastered, learning, remaining: total - mastered - learning, total, pct };
  }, [scopeCards, progress.flashcardMastery]);

  const resetDeckCursor = () => {
    setCurrentIndex(0);
    setIsFlipped(false);
    setShuffleMap(null);
  };

  const handleSourceChange = (nextSource: DeckSourceFilter) => {
    setDeckSource(nextSource);
    setSelectedPart('ALL');
    setSelectedUnitId('ALL');
    resetDeckCursor();
  };

  const handlePartChange = (nextPart: string) => {
    setSelectedPart(nextPart);
    setSelectedUnitId('ALL');
    resetDeckCursor();
  };

  const handleUnitChange = (nextUnitId: string) => {
    setSelectedUnitId(nextUnitId);
    resetDeckCursor();
  };

  const handleToggleShuffle = () => {
    if (shuffleMap) {
      setShuffleMap(null);
      setCurrentIndex(0);
      setIsFlipped(false);
    } else if (filteredCards.length > 1) {
      setShuffleMap(shuffleOrder(filteredCards.length));
      setCurrentIndex(0);
      setIsFlipped(false);
    }
  };

  const handlePrev = useCallback(() => {
    if (activeDeck.length === 0) {
      return;
    }
    setCurrentIndex((prev) => (prev <= 0 ? activeDeck.length - 1 : prev - 1));
    setIsFlipped(false);
  }, [activeDeck.length]);

  const handleNext = useCallback(() => {
    if (activeDeck.length === 0) {
      return;
    }
    setCurrentIndex((prev) => (prev >= activeDeck.length - 1 ? 0 : prev + 1));
    setIsFlipped(false);
  }, [activeDeck.length]);

  const handleFlip = useCallback(() => {
    setIsFlipped((prev) => !prev);
  }, []);

  // Keyboard shortcuts: Space (flip), ArrowLeft (prev), ArrowRight (next)
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      const tag = target?.tagName?.toLowerCase();
      if (
        tag === 'input' ||
        tag === 'select' ||
        tag === 'textarea' ||
        target?.isContentEditable
      ) {
        return;
      }

      if (event.code === 'Space' || event.key === ' ') {
        // Avoid double-trigger when a native button/link already handles Space click
        if (tag === 'button' || tag === 'a') {
          return;
        }
        event.preventDefault();
        handleFlip();
      } else if (event.key === 'ArrowRight') {
        event.preventDefault();
        handleNext();
      } else if (event.key === 'ArrowLeft') {
        event.preventDefault();
        handlePrev();
      }
    };

    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [handleFlip, handleNext, handlePrev]);

  const currentStatus: FlashcardStatus = currentCard
    ? progress.flashcardMastery[currentCard.cardKey]?.status ?? 'new'
    : 'new';

  return (
    <div className="space-y-5">
      {/* Deck Controls Card */}
      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs sm:p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          {/* Source Deck Switcher (Vocabulary + Collocations when available) */}
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => handleSourceChange('vocab')}
              aria-pressed={deckSource === 'vocab'}
              className={`rounded-lg border px-3 py-1.5 text-sm font-semibold transition-colors ${
                deckSource === 'vocab'
                  ? 'shadow-xs'
                  : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50'
              }`}
              style={
                deckSource === 'vocab'
                  ? {
                      borderColor: accentColor,
                      backgroundColor: accentBg,
                      color: accentColor,
                    }
                  : undefined
              }
            >
              Vocabulaire ({levelData.vocabulary_units.reduce((s, u) => s + u.words.length, 0)})
            </button>

            {hasCollocations ? (
              <button
                type="button"
                onClick={() => handleSourceChange('collocation')}
                aria-pressed={deckSource === 'collocation'}
                className={`rounded-lg border px-3 py-1.5 text-sm font-semibold transition-colors ${
                  deckSource === 'collocation'
                    ? 'shadow-xs'
                    : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50'
                }`}
                style={
                  deckSource === 'collocation'
                    ? {
                        borderColor: accentColor,
                        backgroundColor: accentBg,
                        color: accentColor,
                      }
                    : undefined
                }
              >
                Collocations (
                {levelData.collocation_modules.reduce(
                  (sum, m) =>
                    sum + m.lessons.reduce((ls, l) => ls + l.collocations.length, 0),
                  0,
                )}
                )
              </button>
            ) : null}
          </div>

          {/* Direction & Shuffle Controls */}
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => {
                setDirection((prev) =>
                  prev === 'en_to_nl' ? 'nl_to_en' : 'en_to_nl',
                );
                setIsFlipped(false);
              }}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
            >
              <ArrowLeftRight className="h-3.5 w-3.5" />
              {direction === 'en_to_nl' ? 'EN → NL' : 'NL → EN'}
            </button>

            <button
              type="button"
              onClick={handleToggleShuffle}
              aria-pressed={Boolean(shuffleMap)}
              className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-semibold transition-colors ${
                shuffleMap
                  ? 'border-slate-900 bg-slate-900 text-white'
                  : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50'
              }`}
            >
              <Shuffle className="h-3.5 w-3.5" />
              {shuffleMap ? 'Geschud (herstel)' : 'Schudden'}
            </button>
          </div>
        </div>

        {/* Part/Track Filter Pills & Unit Dropdown */}
        <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-slate-100 pt-4">
          {/* Part / Track Pills */}
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              onClick={() => handlePartChange('ALL')}
              className={`rounded-full px-3 py-1 text-xs font-semibold transition-colors ${
                selectedPart === 'ALL'
                  ? 'bg-slate-900 text-white'
                  : 'bg-slate-100 text-slate-700 hover:bg-slate-200'
              }`}
            >
              Alle delen
            </button>
            {availableParts.map((part) => (
              <button
                key={part}
                type="button"
                onClick={() => handlePartChange(part)}
                className={`rounded-full px-3 py-1 text-xs font-semibold transition-colors ${
                  selectedPart === part
                    ? 'bg-slate-900 text-white'
                    : 'bg-slate-100 text-slate-700 hover:bg-slate-200'
                }`}
              >
                {part}
              </button>
            ))}
          </div>

          {/* Individual Unit / Lesson Selector */}
          <div className="min-w-52 flex-1">
            <select
              aria-label="Filter op unit"
              value={selectedUnitId}
              onChange={(e) => handleUnitChange(e.target.value)}
              className="w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-800 focus:border-slate-900 focus:outline-none sm:text-sm"
            >
              <option value="ALL">
                Alle units ({availableUnits.length} {availableUnits.length === 1 ? 'unit' : 'units'})
              </option>
              {availableUnits.map((u) => (
                <option key={u.id} value={u.id}>
                  {u.part} · {u.label}
                </option>
              ))}
            </select>
          </div>

          {/* Unmastered Filter Toggle */}
          <label className="inline-flex cursor-pointer items-center gap-2 text-xs font-medium text-slate-700">
            <input
              type="checkbox"
              checked={onlyUnmastered}
              onChange={(e) => {
                setOnlyUnmastered(e.target.checked);
                resetDeckCursor();
              }}
              className="h-4 w-4 rounded accent-slate-900"
            />
            <span>Alleen nog te oefenen</span>
          </label>
        </div>

        {/* Live Mastery Progress Bar */}
        <div className="mt-4 border-t border-slate-100 pt-3.5">
          <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="font-semibold text-slate-700">
              Beheersing selectie:{' '}
              <span className="text-emerald-700">
                {masteryStats.mastered} / {masteryStats.total} beheerst (
                {masteryStats.pct}%)
              </span>
            </span>
            <span className="text-slate-500">
              Nog oefenen: {masteryStats.learning} · Nieuw: {masteryStats.remaining}
            </span>
          </div>
          <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-100">
            <div
              className="h-full rounded-full transition-all duration-300"
              style={{
                width: `${masteryStats.pct}%`,
                backgroundColor: accentColor,
              }}
            />
          </div>
        </div>
      </div>

      {/* Active Flashcard Stage */}
      {!currentCard ? (
        <div className="rounded-2xl border border-emerald-200 bg-emerald-50/70 p-8 text-center">
          <CheckCircle2 className="mx-auto h-10 w-10 text-emerald-600" />
          <h3 className="mt-3 text-lg font-bold text-emerald-950">
            {onlyUnmastered && scopeCards.length > 0
              ? 'Alle kaarten in deze selectie zijn beheerst!'
              : 'Geen flashcards gevonden in deze selectie.'}
          </h3>
          <p className="mt-1 text-sm text-emerald-800">
            {onlyUnmastered && scopeCards.length > 0
              ? 'Goed gedaan! Schakel het filter uit om alle woorden nog eens te herhalen.'
              : 'Kies een andere unit of een ander deel hierboven.'}
          </p>
          {onlyUnmastered ? (
            <button
              type="button"
              onClick={() => {
                setOnlyUnmastered(false);
                resetDeckCursor();
              }}
              className="mt-4 inline-flex items-center gap-2 rounded-lg bg-emerald-700 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-800"
            >
              <RotateCcw className="h-4 w-4" />
              Toon alle kaarten
            </button>
          ) : null}
        </div>
      ) : (
        <div className="mx-auto max-w-2xl space-y-4">
          {/* Counter & Status Header */}
          <div className="flex flex-wrap items-center justify-between gap-2 px-1">
            <span className="text-xs font-semibold text-slate-500">
              {currentCard.partOrTrack} · {currentCard.unitLabel}
            </span>
            <div className="flex items-center gap-2">
              {currentStatus === 'mastered' ? (
                <span className="rounded-full bg-emerald-100 px-2.5 py-0.5 text-xs font-semibold text-emerald-800">
                  Beheerst
                </span>
              ) : currentStatus === 'learning' ? (
                <span className="rounded-full bg-amber-100 px-2.5 py-0.5 text-xs font-semibold text-amber-800">
                  Nog oefenen
                </span>
              ) : (
                <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-600">
                  Nieuw
                </span>
              )}
              <span className="rounded-full bg-slate-900 px-2.5 py-0.5 text-xs font-bold text-white">
                {safeIndex + 1} / {activeDeck.length}
              </span>
            </div>
          </div>

          {/* Interactive Card Surface */}
          <div
            role="region"
            aria-label="Interactieve flashcard"
            onClick={handleFlip}
            className="flex min-h-72 cursor-pointer flex-col justify-between rounded-2xl border-2 bg-white p-6 shadow-sm transition-all hover:shadow-md sm:p-8"
            style={{
              borderColor: isFlipped ? accentColor : '#e2e8f0',
              backgroundColor: isFlipped ? '#ffffff' : '#ffffff',
            }}
          >
            {/* Card Top Row */}
            <div className="flex items-center justify-between gap-2">
              <span
                className="rounded-full px-3 py-1 text-xs font-bold uppercase tracking-wide"
                style={{
                  backgroundColor: isFlipped ? accentBg : '#f1f5f9',
                  color: isFlipped ? accentColor : '#475569',
                }}
              >
                {isFlipped
                  ? direction === 'en_to_nl'
                    ? 'Achterkant · Betekenis & voorbeeld'
                    : 'Achterkant · Engels & voorbeeld'
                  : direction === 'en_to_nl'
                    ? 'Voorkant · Engels'
                    : 'Voorkant · Nederlands'}
              </span>

              <div className="flex items-center gap-2">
                <span className="rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5 text-xs font-semibold text-slate-700">
                  {currentCard.categoryLabel}
                </span>
                {hasSpeech && (direction === 'en_to_nl' || isFlipped) ? (
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      speakBritishEnglish(currentCard.termEn);
                    }}
                    aria-label={`Spreek ${currentCard.termEn} uit`}
                    title="Uitspraak (Brits Engels)"
                    className="inline-flex items-center gap-1 rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-semibold text-slate-700 hover:border-slate-300 hover:bg-slate-100"
                  >
                    <Volume2 className="h-3.5 w-3.5" />
                    <span className="hidden sm:inline">Uitspraak</span>
                  </button>
                ) : null}
              </div>
            </div>

            {/* Card Center Content */}
            {!isFlipped ? (
              <div className="my-8 text-center">
                <p className="text-2xl font-extrabold tracking-tight text-slate-900 sm:text-3xl">
                  {direction === 'en_to_nl'
                    ? currentCard.termEn
                    : currentCard.translationNl}
                </p>
                <p className="mt-3 text-xs text-slate-500">
                  {direction === 'en_to_nl'
                    ? 'Bedenk de Nederlandse vertaling en Engelse betekenis.'
                    : 'Bedenk het Engelse woord of de uitdrukking.'}
                </p>
              </div>
            ) : (
              <div className="my-5 space-y-4">
                <div className="text-center">
                  <p
                    className="text-2xl font-extrabold tracking-tight sm:text-3xl"
                    style={{ color: accentColor }}
                  >
                    {direction === 'en_to_nl'
                      ? currentCard.translationNl
                      : currentCard.termEn}
                  </p>
                  <p className="mt-1 text-sm font-medium text-slate-500">
                    {direction === 'en_to_nl'
                      ? currentCard.termEn
                      : currentCard.translationNl}
                  </p>
                </div>

                <div className="rounded-xl border border-slate-200 bg-slate-50/80 p-4 text-left">
                  <p className="text-xs font-bold uppercase tracking-wider text-slate-500">
                    English definition
                  </p>
                  <p className="mt-1 text-sm leading-relaxed text-slate-800">
                    {currentCard.definitionEn}
                  </p>
                  <p className="mt-3 text-xs font-bold uppercase tracking-wider text-slate-500">
                    Example in context
                  </p>
                  <p className="mt-1 text-sm italic leading-relaxed text-slate-800">
                    &ldquo;{currentCard.example}&rdquo;
                  </p>
                </div>
              </div>
            )}

            {/* Card Footer Hint */}
            <div className="text-center text-xs text-slate-400">
              Klik op de kaart of druk op <kbd className="rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 font-mono text-[11px] text-slate-600">Spatie</kbd> om om te draaien · <kbd className="rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 font-mono text-[11px] text-slate-600">←</kbd>/<kbd className="rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 font-mono text-[11px] text-slate-600">→</kbd> navigeren
            </div>
          </div>

          {/* Primary Navigation + Flip Action Row */}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <button
              type="button"
              onClick={handlePrev}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-4 py-2.5 text-sm font-semibold text-slate-700 shadow-xs hover:bg-slate-50"
            >
              <ArrowLeft className="h-4 w-4" />
              Vorige
            </button>

            <button
              type="button"
              data-testid="flashcard-flip-btn"
              aria-pressed={isFlipped}
              onClick={handleFlip}
              className="inline-flex items-center gap-2 rounded-xl px-6 py-2.5 text-sm font-bold text-white shadow-xs transition-opacity hover:opacity-95"
              style={{ backgroundColor: accentColor }}
            >
              <RefreshCw className="h-4 w-4" />
              {isFlipped ? 'Toon voorkant' : 'Draai kaart om'}
            </button>

            <button
              type="button"
              onClick={handleNext}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-4 py-2.5 text-sm font-semibold text-slate-700 shadow-xs hover:bg-slate-50"
            >
              Volgende
              <ArrowRight className="h-4 w-4" />
            </button>
          </div>

          {/* Mastery Self-Rating Controls */}
          <div className="flex flex-wrap items-center justify-center gap-3 rounded-xl border border-slate-200 bg-white p-3.5 shadow-xs">
            <span className="text-xs font-semibold text-slate-500">
              Beoordeel je kennis:
            </span>
            <button
              type="button"
              onClick={() =>
                onUpdateFlashcardMastery(currentCard.cardKey, 'learning', false)
              }
              aria-pressed={currentStatus === 'learning'}
              className={`inline-flex items-center gap-1.5 rounded-lg border px-4 py-2 text-sm font-semibold transition-colors ${
                currentStatus === 'learning'
                  ? 'border-amber-500 bg-amber-100 text-amber-950'
                  : 'border-amber-300 bg-amber-50/70 text-amber-900 hover:bg-amber-100'
              }`}
            >
              <RotateCcw className="h-4 w-4" />
              Nog oefenen
            </button>

            <button
              type="button"
              onClick={() =>
                onUpdateFlashcardMastery(currentCard.cardKey, 'mastered', true)
              }
              aria-pressed={currentStatus === 'mastered'}
              className={`inline-flex items-center gap-1.5 rounded-lg border px-4 py-2 text-sm font-semibold transition-colors ${
                currentStatus === 'mastered'
                  ? 'border-emerald-600 bg-emerald-600 text-white'
                  : 'border-emerald-300 bg-emerald-50 text-emerald-900 hover:bg-emerald-100'
              }`}
            >
              <CheckCircle2 className="h-4 w-4" />
              Beheerst
            </button>
          </div>
        </div>
      )}

      {/* Collapsible Overview Wordlist Table */}
      {activeDeck.length > 0 ? (
        <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xs">
          <button
            type="button"
            onClick={() => setShowWordList((prev) => !prev)}
            aria-expanded={showWordList}
            className="flex w-full items-center justify-between px-5 py-3.5 text-left hover:bg-slate-50"
          >
            <span className="flex items-center gap-2 text-sm font-bold text-slate-900">
              <List className="h-4 w-4 text-slate-600" />
              Woordenoverzicht van deze selectie ({activeDeck.length} kaarten)
            </span>
            {showWordList ? (
              <ChevronUp className="h-4 w-4 text-slate-500" />
            ) : (
              <ChevronDown className="h-4 w-4 text-slate-500" />
            )}
          </button>

          {showWordList ? (
            <div className="max-h-96 overflow-auto border-t border-slate-200">
              <table className="min-w-full divide-y divide-slate-200 text-left text-xs sm:text-sm">
                <thead className="sticky top-0 bg-slate-50">
                  <tr>
                    <th className="px-4 py-2.5 font-semibold text-slate-700">
                      Engels
                    </th>
                    <th className="px-4 py-2.5 font-semibold text-slate-700">
                      Type
                    </th>
                    <th className="px-4 py-2.5 font-semibold text-slate-700">
                      Nederlands
                    </th>
                    <th className="px-4 py-2.5 font-semibold text-slate-700">
                      Status
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 bg-white">
                  {activeDeck.map((card, idx) => {
                    const st = progress.flashcardMastery[card.cardKey]?.status ?? 'new';
                    const isActive = idx === safeIndex;
                    return (
                      <tr
                        key={card.cardKey}
                        onClick={() => {
                          setCurrentIndex(idx);
                          setIsFlipped(false);
                        }}
                        className={`cursor-pointer transition-colors hover:bg-slate-50 ${
                          isActive ? 'bg-slate-100/80' : ''
                        }`}
                      >
                        <td className="px-4 py-2 font-semibold text-slate-900">
                          {card.termEn}
                        </td>
                        <td className="px-4 py-2 text-slate-500">
                          {card.categoryLabel}
                        </td>
                        <td className="px-4 py-2 text-slate-700">
                          {card.translationNl}
                        </td>
                        <td className="px-4 py-2">
                          {st === 'mastered' ? (
                            <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-[11px] font-semibold text-emerald-800">
                              Beheerst
                            </span>
                          ) : st === 'learning' ? (
                            <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[11px] font-semibold text-amber-800">
                              Nog oefenen
                            </span>
                          ) : (
                            <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] text-slate-600">
                              Nieuw
                            </span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

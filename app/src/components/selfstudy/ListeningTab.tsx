import {
  AlertCircle,
  CheckCircle2,
  FileText,
  Gauge,
  Headphones,
  Lock,
  RefreshCw,
  RotateCcw,
  Volume2,
} from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type {
  PracticeQuestion,
  SelfStudyLevelData,
  SelfStudyListeningTrack,
} from '../../types/data';
import type { SelfStudyProgressState } from '../../types/state';
import { PracticeQuestionItem, computeQuizScore } from './QuizzesTab';

export interface ListeningExerciseItem {
  id: string;
  quizKey: string;
  badge: string;
  title: string;
  trackTitle: string;
  theme?: string;
  canDoGoal?: string;
  instructions: string;
  track: SelfStudyListeningTrack;
  questions: PracticeQuestion[];
}

export function buildListeningExercises(
  levelData: SelfStudyLevelData,
): ListeningExerciseItem[] {
  const selfStudyTracks = levelData.listening_tracks.filter(
    (track) => track.student_self_study === true,
  );
  const trackById = new Map<string, SelfStudyListeningTrack>(
    selfStudyTracks.map((track) => [track.id, track]),
  );
  const attachedTrackIds = new Set<string>();
  const items: ListeningExerciseItem[] = [];

  // 1. ERK unit listening exercises matched to student_self_study tracks
  for (const unit of levelData.erk_units) {
    const matchedTrack = trackById.get(unit.listening.audio_track_id);
    if (!matchedTrack) {
      continue;
    }
    attachedTrackIds.add(matchedTrack.id);
    items.push({
      id: matchedTrack.id,
      quizKey: `${levelData.level_id}:listening:${matchedTrack.id}`,
      badge: `Unit ${unit.unit_number}`,
      title: unit.title,
      trackTitle: matchedTrack.title,
      theme: unit.theme,
      canDoGoal: unit.can_do_goal,
      instructions: unit.listening.instructions,
      track: matchedTrack,
      questions: unit.listening.questions,
    });
  }

  // 2. Standalone student_self_study tracks not linked to an ERK unit
  for (const track of selfStudyTracks) {
    if (attachedTrackIds.has(track.id)) {
      continue;
    }
    items.push({
      id: track.id,
      quizKey: `${levelData.level_id}:listening:${track.id}`,
      badge:
        track.track_type === 'dictation'
          ? 'Oefendictee'
          : track.purpose === 'practice_basis'
            ? 'Basisoefening'
            : 'Zelfstudie-audio',
      title: track.title,
      trackTitle: track.title,
      instructions:
        'Beluister het audiofragment aandachtig. Na het afronden van de oefening kun je het volledige transcript openen om jezelf te controleren.',
      track,
      questions: [],
    });
  }

  return items;
}

const SPEAKER_BADGE_STYLES = [
  'bg-blue-100 text-blue-900 border-blue-200',
  'bg-emerald-100 text-emerald-900 border-emerald-200',
  'bg-purple-100 text-purple-900 border-purple-200',
  'bg-amber-100 text-amber-900 border-amber-200',
  'bg-rose-100 text-rose-900 border-rose-200',
];

export interface ListeningTabProps {
  levelData: SelfStudyLevelData;
  accentColor: string;
  accentBg: string;
  progress: SelfStudyProgressState;
  onRecordQuizResult: (quizKey: string, scorePct: number) => void;
  onMarkListeningCompleted: (trackId: string, completed?: boolean) => void;
}

export function ListeningTab({
  levelData,
  accentColor,
  accentBg,
  progress,
  onRecordQuizResult,
  onMarkListeningCompleted,
}: ListeningTabProps) {
  const items = useMemo(() => buildListeningExercises(levelData), [levelData]);
  const [selectedId, setSelectedId] = useState<string>(() => items[0]?.id ?? '');
  const [playbackRate, setPlaybackRate] = useState<0.85 | 1>(1);
  const [audioError, setAudioError] = useState(false);

  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [selfChecks, setSelfChecks] = useState<Record<string, boolean>>({});
  const [submitted, setSubmitted] = useState(false);
  const [showTranscript, setShowTranscript] = useState(false);
  const [emptyWarning, setEmptyWarning] = useState(false);
  const [retryQuestionIds, setRetryQuestionIds] = useState<string[] | null>(null);

  const audioRef = useRef<HTMLAudioElement | null>(null);

  const activeItem = useMemo(
    () => items.find((item) => item.id === selectedId) ?? items[0] ?? null,
    [items, selectedId],
  );

  const displayedQuestions = useMemo(() => {
    if (!activeItem) {
      return [];
    }
    if (!retryQuestionIds) {
      return activeItem.questions;
    }
    const idSet = new Set(retryQuestionIds);
    return activeItem.questions.filter((q) => idSet.has(q.id));
  }, [activeItem, retryQuestionIds]);

  const scoreSummary = useMemo(
    () => computeQuizScore(displayedQuestions, answers, selfChecks),
    [displayedQuestions, answers, selfChecks],
  );

  const wrongQuestionIds = useMemo(() => {
    if (!submitted) {
      return [];
    }
    return displayedQuestions
      .filter((q) => !scoreSummary.resultsById[q.id]?.correct)
      .map((q) => q.id);
  }, [displayedQuestions, scoreSummary.resultsById, submitted]);

  const speakerStyleMap = useMemo(() => {
    const map = new Map<string, string>();
    if (!activeItem) {
      return map;
    }
    let idx = 0;
    for (const turn of activeItem.track.dialogue) {
      if (!map.has(turn.speaker)) {
        map.set(
          turn.speaker,
          SPEAKER_BADGE_STYLES[idx % SPEAKER_BADGE_STYLES.length],
        );
        idx += 1;
      }
    }
    return map;
  }, [activeItem]);

  const applyPlaybackRate = useCallback(() => {
    const el = audioRef.current;
    if (el) {
      try {
        el.playbackRate = playbackRate;
      } catch {
        // Ignore if media element cannot update rate in constrained environments.
      }
    }
  }, [playbackRate]);

  useEffect(() => {
    applyPlaybackRate();
  }, [applyPlaybackRate, selectedId]);

  const handleSelectTrack = (trackId: string) => {
    // Switching tracks immediately resets grading, transcript visibility, audio error, and answers.
    setSelectedId(trackId);
    setSubmitted(false);
    setShowTranscript(false);
    setAudioError(false);
    setAnswers({});
    setSelfChecks({});
    setEmptyWarning(false);
    setRetryQuestionIds(null);
  };

  const handleSpeedChange = (rate: 0.85 | 1) => {
    setPlaybackRate(rate);
    const el = audioRef.current;
    if (el) {
      try {
        el.playbackRate = rate;
      } catch {
        // Silent fallback
      }
    }
  };

  const handleAnswerChange = (questionId: string, value: string) => {
    setAnswers((prev) => ({ ...prev, [questionId]: value }));
    if (emptyWarning && value.trim().length > 0) {
      setEmptyWarning(false);
    }
  };

  const handleSelfCheckChange = (questionId: string, checked: boolean) => {
    const nextSelfChecks = { ...selfChecks, [questionId]: checked };
    setSelfChecks(nextSelfChecks);
    if (submitted && activeItem && displayedQuestions.length > 0) {
      const updated = computeQuizScore(displayedQuestions, answers, nextSelfChecks);
      onRecordQuizResult(activeItem.quizKey, updated.scorePct);
    }
  };

  const handleSubmit = () => {
    if (!activeItem) {
      return;
    }
    if (displayedQuestions.length > 0) {
      if (scoreSummary.answeredCount === 0) {
        setEmptyWarning(true);
        return;
      }
      setEmptyWarning(false);
      setSubmitted(true);
      onRecordQuizResult(activeItem.quizKey, scoreSummary.scorePct);
      onMarkListeningCompleted(activeItem.track.id, true);
    } else {
      setEmptyWarning(false);
      setSubmitted(true);
      onMarkListeningCompleted(activeItem.track.id, true);
    }
  };

  const handleRetryAll = () => {
    setAnswers({});
    setSelfChecks({});
    setSubmitted(false);
    setShowTranscript(false);
    setEmptyWarning(false);
    setRetryQuestionIds(null);
  };

  const handleRetryWrong = () => {
    if (wrongQuestionIds.length === 0) {
      return;
    }
    const nextAnswers: Record<string, string> = {};
    const nextSelfChecks: Record<string, boolean> = {};
    for (const qId of wrongQuestionIds) {
      nextAnswers[qId] = '';
      nextSelfChecks[qId] = false;
    }
    setRetryQuestionIds(wrongQuestionIds);
    setAnswers(nextAnswers);
    setSelfChecks(nextSelfChecks);
    setSubmitted(false);
    setShowTranscript(false);
    setEmptyWarning(false);
  };

  const handleRetryAudio = () => {
    setAudioError(false);
    const el = audioRef.current;
    if (el) {
      try {
        el.load();
      } catch {
        // Silent fallback
      }
    }
  };

  if (items.length === 0) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-8 text-center shadow-xs">
        <Headphones className="mx-auto h-10 w-10 text-slate-400" />
        <h3 className="mt-3 text-base font-bold text-slate-900">
          Geen zelfstudie-luisterfragmenten beschikbaar
        </h3>
        <p className="mt-1 text-sm text-slate-500">
          Er zijn op dit moment nog geen oefen-MP3&apos;s gekoppeld aan dit niveau.
        </p>
      </div>
    );
  }

  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
      {/* Track List Sidebar */}
      <aside className="lg:col-span-4">
        <div className="rounded-xl border border-slate-200 bg-white p-3 shadow-xs">
          <div className="mb-2 flex items-center justify-between px-1">
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500">
              Luisterfragmenten ({items.length})
            </h3>
            <span className="text-[11px] font-medium text-slate-500">
              Alleen oefen-audio
            </span>
          </div>
          <div className="max-h-[36rem] space-y-1.5 overflow-y-auto pr-1">
            {items.map((item) => {
              const isSelected = activeItem?.id === item.id;
              const isCompleted = Boolean(progress.listeningCompleted[item.track.id]);
              const savedScore = progress.quizResults[item.quizKey];

              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => handleSelectTrack(item.id)}
                  className={`w-full rounded-lg border px-3 py-2.5 text-left transition-all ${
                    isSelected
                      ? 'border-slate-900 bg-slate-900 text-white shadow-xs'
                      : 'border-slate-200 bg-white text-slate-800 hover:border-slate-300 hover:bg-slate-50'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span
                      className={`rounded px-1.5 py-0.5 text-[11px] font-semibold ${
                        isSelected
                          ? 'bg-white/20 text-white'
                          : 'bg-slate-100 text-slate-600'
                      }`}
                    >
                      {item.badge}
                    </span>
                    <div className="flex items-center gap-1.5">
                      {savedScore ? (
                        <span
                          className={`rounded-full px-2 py-0.5 text-[11px] font-bold ${
                            savedScore.passed
                              ? isSelected
                                ? 'bg-emerald-400/25 text-emerald-100'
                                : 'bg-emerald-100 text-emerald-800'
                              : isSelected
                                ? 'bg-amber-400/25 text-amber-100'
                                : 'bg-amber-100 text-amber-800'
                          }`}
                        >
                          {savedScore.bestScorePct}%
                        </span>
                      ) : null}
                      {isCompleted ? (
                        <CheckCircle2
                          className={`h-4 w-4 shrink-0 ${
                            isSelected ? 'text-emerald-300' : 'text-emerald-600'
                          }`}
                          aria-label="Afgerond"
                        />
                      ) : null}
                    </div>
                  </div>
                  <p className="mt-1 text-sm font-semibold leading-snug">
                    {item.trackTitle}
                  </p>
                  <p
                    className={`mt-0.5 text-xs ${
                      isSelected ? 'text-slate-300' : 'text-slate-500'
                    }`}
                  >
                    {item.questions.length > 0
                      ? `${item.questions.length} luistervragen`
                      : 'Luisteroefening'}
                    {item.track.play_twice ? ' · 2× beluisteren' : ''}
                  </p>
                </button>
              );
            })}
          </div>
        </div>
      </aside>

      {/* Active Listening Exercise Workspace */}
      <section className="space-y-5 lg:col-span-8">
        {activeItem ? (
          <>
            {/* Audio Player Card */}
            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span
                      className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-semibold"
                      style={{ backgroundColor: accentBg, color: accentColor }}
                    >
                      <Headphones className="h-3.5 w-3.5" />
                      {activeItem.badge}
                    </span>
                    {activeItem.theme ? (
                      <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-600">
                        {activeItem.theme}
                      </span>
                    ) : null}
                    {progress.listeningCompleted[activeItem.track.id] ? (
                      <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2.5 py-0.5 text-xs font-semibold text-emerald-800">
                        <CheckCircle2 className="h-3.5 w-3.5" />
                        Afgerond
                      </span>
                    ) : null}
                  </div>
                  <h3 className="mt-1.5 text-lg font-bold text-slate-900">
                    {activeItem.trackTitle}
                  </h3>
                </div>

                {/* Playback Speed Switcher (0.85x / 1.0x) */}
                <div
                  className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 p-1"
                  role="group"
                  aria-label="Afspeelsnelheid"
                >
                  <span className="inline-flex items-center gap-1 px-2 text-xs font-semibold text-slate-600">
                    <Gauge className="h-3.5 w-3.5" />
                    Tempo:
                  </span>
                  {([0.85, 1] as const).map((rate) => {
                    const isActive = playbackRate === rate;
                    const label = rate === 0.85 ? '0.85x' : '1.0x';
                    return (
                      <button
                        key={label}
                        type="button"
                        aria-pressed={isActive}
                        onClick={() => handleSpeedChange(rate)}
                        className={`rounded-md px-2.5 py-1 text-xs font-bold transition-colors ${
                          isActive
                            ? 'text-white shadow-xs'
                            : 'bg-white text-slate-700 hover:bg-slate-100'
                        }`}
                        style={
                          isActive ? { backgroundColor: accentColor } : undefined
                        }
                      >
                        {label}
                      </button>
                    );
                  })}
                </div>
              </div>

              {/* Instructions & Can-do */}
              <p className="mt-3 text-sm leading-relaxed text-slate-700">
                {activeItem.instructions}
              </p>
              {activeItem.canDoGoal ? (
                <p className="mt-2 rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-600">
                  <span className="font-semibold text-slate-700">ERK-leerdoel: </span>
                  {activeItem.canDoGoal}
                </p>
              ) : null}

              {/* HTML5 Audio Element */}
              <div className="mt-4 rounded-xl border border-slate-200 bg-slate-50 p-3.5">
                <div className="mb-2 flex items-center justify-between text-xs text-slate-600">
                  <span className="inline-flex items-center gap-1.5 font-semibold text-slate-700">
                    <Volume2 className="h-4 w-4" />
                    Audiofragment ({activeItem.track.audio_filename})
                  </span>
                  <span>
                    Snelheid: <strong>{playbackRate === 0.85 ? '0.85x' : '1.0x'}</strong>
                  </span>
                </div>

                <audio
                  ref={audioRef}
                  key={activeItem.track.id}
                  data-testid="listening-audio-player"
                  controls
                  preload="metadata"
                  src={`${import.meta.env.BASE_URL}${activeItem.track.audio_url.replace(/^\/+/, '')}`}
                  onError={() => setAudioError(true)}
                  onLoadedMetadata={applyPlaybackRate}
                  onPlay={applyPlaybackRate}
                  className="w-full"
                />

                {audioError ? (
                  <div
                    role="alert"
                    className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-300 bg-amber-50 px-3.5 py-2.5 text-xs text-amber-950"
                  >
                    <span className="flex items-center gap-2 font-medium">
                      <AlertCircle className="h-4 w-4 shrink-0 text-amber-600" />
                      Het luisterfragment kon niet worden geladen. Controleer of de
                      oefen-audio is opgebouwd.
                    </span>
                    <button
                      type="button"
                      onClick={handleRetryAudio}
                      className="inline-flex items-center gap-1 rounded-md border border-amber-300 bg-white px-2.5 py-1 font-semibold text-amber-900 hover:bg-amber-100"
                    >
                      <RefreshCw className="h-3 w-3" />
                      Opnieuw laden
                    </button>
                  </div>
                ) : null}
              </div>

              {/* Strict Post-Submit Transcript Gate Control */}
              <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-4">
                <div className="text-xs text-slate-500">
                  {submitted
                    ? 'Je antwoorden zijn nagekeken. Je kunt nu het transcript raadplegen.'
                    : 'Luister eerst en kijk je antwoorden na om het transcript vrij te geven.'}
                </div>
                <button
                  type="button"
                  data-testid="listening-transcript-toggle"
                  disabled={!submitted}
                  aria-expanded={submitted && showTranscript}
                  onClick={() => {
                    if (submitted) {
                      setShowTranscript((prev) => !prev);
                    }
                  }}
                  className={`inline-flex items-center gap-2 rounded-lg border px-3.5 py-2 text-xs font-semibold transition-colors sm:text-sm ${
                    !submitted
                      ? 'cursor-not-allowed border-slate-200 bg-slate-100 text-slate-500'
                      : showTranscript
                        ? 'border-slate-900 bg-slate-900 text-white hover:bg-slate-800'
                        : 'border-slate-300 bg-white text-slate-800 hover:bg-slate-50'
                  }`}
                >
                  {!submitted ? (
                    <>
                      <Lock className="h-3.5 w-3.5" />
                      Transcript (beschikbaar na nakijken)
                    </>
                  ) : (
                    <>
                      <FileText className="h-4 w-4" />
                      {showTranscript ? 'Verberg transcript' : 'Toon transcript'}
                    </>
                  )}
                </button>
              </div>

              {/* Strictly Post-Submit Mounted Transcript Panel (NEVER mounted while !submitted) */}
              {submitted && showTranscript ? (
                <div
                  aria-label="Transcript van het luisterfragment"
                  className="mt-4 space-y-3 rounded-xl border border-slate-200 bg-slate-50/90 p-4"
                >
                  <div className="flex items-center justify-between border-b border-slate-200 pb-2">
                    <h4 className="text-xs font-bold uppercase tracking-wider text-slate-700">
                      Transcript — {activeItem.trackTitle}
                    </h4>
                  </div>

                  {activeItem.track.intro_text ? (
                    <div className="rounded-lg border border-slate-200 bg-white px-3.5 py-2.5 text-xs italic leading-relaxed text-slate-600">
                      <span className="font-semibold not-italic text-slate-700">
                        Inleiding:{' '}
                      </span>
                      {activeItem.track.intro_text}
                    </div>
                  ) : null}

                  <div className="space-y-2.5">
                    {activeItem.track.dialogue.map((turn, tIdx) => {
                      const speakerBadge =
                        speakerStyleMap.get(turn.speaker) ?? SPEAKER_BADGE_STYLES[0];
                      return (
                        <div
                          key={`${activeItem.track.id}-turn-${tIdx}`}
                          className="rounded-lg border border-slate-200/80 bg-white p-3"
                        >
                          <span
                            className={`inline-block rounded-full border px-2.5 py-0.5 text-[11px] font-bold ${speakerBadge}`}
                          >
                            {turn.speaker}
                          </span>
                          <p className="mt-1.5 text-sm leading-relaxed text-slate-800">
                            {turn.text}
                          </p>
                        </div>
                      );
                    })}
                  </div>
                </div>
              ) : null}
            </div>

            {/* Retry Wrong Only Banner */}
            {retryQuestionIds ? (
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-950">
                <span>
                  Herhalingsmodus: je oefent alleen de{' '}
                  <strong>{displayedQuestions.length}</strong> eerder niet-juist
                  beantwoorde{' '}
                  {displayedQuestions.length === 1 ? 'vraag' : 'vragen'}.
                </span>
                <button
                  type="button"
                  onClick={handleRetryAll}
                  className="rounded-lg border border-amber-300 bg-white px-3 py-1 text-xs font-semibold text-amber-900 hover:bg-amber-100"
                >
                  Toon alle vragen
                </button>
              </div>
            ) : null}

            {/* Listening Questions */}
            {displayedQuestions.length > 0 ? (
              <div className="space-y-4">
                {displayedQuestions.map((question, qIdx) => (
                  <PracticeQuestionItem
                    key={question.id}
                    question={question}
                    index={qIdx}
                    userAnswer={answers[question.id] ?? ''}
                    selfChecked={Boolean(selfChecks[question.id])}
                    submitted={submitted}
                    grade={scoreSummary.resultsById[question.id]}
                    onAnswerChange={(val) => handleAnswerChange(question.id, val)}
                    onSelfCheckChange={(checked) =>
                      handleSelfCheckChange(question.id, checked)
                    }
                  />
                ))}
              </div>
            ) : null}

            {/* Empty Warning */}
            {emptyWarning ? (
              <div
                role="alert"
                className="flex items-center gap-2.5 rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-sm font-medium text-amber-900"
              >
                <AlertCircle className="h-4 w-4 shrink-0 text-amber-600" />
                <span>
                  Beantwoord eerst minimaal één vraag voordat je nakijkt.
                </span>
              </div>
            ) : null}

            {/* Post-Submit Score Summary */}
            {submitted && displayedQuestions.length > 0 ? (
              <div
                role="status"
                className={`rounded-xl border p-4 ${
                  scoreSummary.passed
                    ? 'border-emerald-300 bg-emerald-50 text-emerald-950'
                    : 'border-amber-300 bg-amber-50 text-amber-950'
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <p className="text-xs font-semibold uppercase tracking-wider opacity-75">
                      Luisterresultaat
                    </p>
                    <p className="mt-0.5 text-xl font-bold">
                      {scoreSummary.earnedPoints} / {scoreSummary.maxPoints} punten (
                      {scoreSummary.scorePct}%)
                    </p>
                  </div>
                  <span
                    className={`inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-sm font-bold ${
                      scoreSummary.passed
                        ? 'bg-emerald-600 text-white'
                        : 'bg-amber-600 text-white'
                    }`}
                  >
                    {scoreSummary.passed ? (
                      <>
                        <CheckCircle2 className="h-4 w-4" />
                        Beheerst (≥70%)
                      </>
                    ) : (
                      <>
                        <AlertCircle className="h-4 w-4" />
                        Nog oefenen (&lt;70%)
                      </>
                    )}
                  </span>
                </div>
                {scoreSummary.hasShortAnswer ? (
                  <p className="mt-2 text-xs leading-relaxed opacity-90">
                    Vergelijk je open vraag hierboven met het modelantwoord en vink
                    het zelfcheck-vakje aan om je score bij te werken.
                  </p>
                ) : null}
              </div>
            ) : null}

            {/* Submit / Retry Action Bar */}
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
              <span className="text-xs font-medium text-slate-500">
                {displayedQuestions.length > 0
                  ? `Beantwoord: ${scoreSummary.answeredCount} / ${scoreSummary.totalQuestions}`
                  : 'Zelfstandig luisterfragment'}
              </span>
              <div className="flex flex-wrap items-center gap-2.5">
                {submitted ? (
                  <>
                    <button
                      type="button"
                      onClick={handleRetryAll}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50"
                    >
                      <RotateCcw className="h-4 w-4" />
                      Opnieuw proberen
                    </button>
                    {wrongQuestionIds.length > 0 ? (
                      <button
                        type="button"
                        onClick={handleRetryWrong}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-amber-300 bg-amber-50 px-3.5 py-2 text-sm font-semibold text-amber-900 hover:bg-amber-100"
                      >
                        Alleen foute vragen herhalen ({wrongQuestionIds.length})
                      </button>
                    ) : null}
                  </>
                ) : null}
                <button
                  type="button"
                  data-testid="quiz-submit-btn"
                  disabled={submitted}
                  onClick={handleSubmit}
                  className="inline-flex items-center gap-2 rounded-lg px-5 py-2 text-sm font-semibold text-white shadow-xs transition-opacity hover:opacity-95 disabled:cursor-not-allowed disabled:opacity-50"
                  style={{ backgroundColor: accentColor }}
                >
                  <CheckCircle2 className="h-4 w-4" />
                  {submitted
                    ? 'Nagekeken'
                    : displayedQuestions.length > 0
                      ? 'Antwoorden nakijken'
                      : 'Luisteroefening afronden'}
                </button>
              </div>
            </div>
          </>
        ) : null}
      </section>
    </div>
  );
}

import {
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  ClipboardList,
  Clock,
  Info,
  Plus,
  RotateCcw,
  ShieldAlert,
  ShieldCheck,
  Trash2,
} from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { formatPct } from '../../domain/placement';
import {
  canRecordAttempt,
  computeWeightedScore,
  getEffectiveAttemptScore,
  getSubtestDefinitions,
  isRubricItem,
  isSubtestItem,
} from '../../domain/portfolio';
import type { PortfolioCategory, PortfolioItemMeta } from '../../types/data';
import type {
  ItemEvaluation,
  ItemEvaluationStatus,
  PortfolioItemState,
  RubricScoringSnapshot,
  ScoreAttempt,
} from '../../types/state';

export interface PortfolioItemCardProps {
  item: PortfolioItemMeta;
  stateItem: PortfolioItemState;
  evaluation: ItemEvaluation;
  maxAttempts: number;
  readOnly: boolean;
  onUpdateItem: (updater: (prev: PortfolioItemState) => PortfolioItemState) => void;
  onOpenRubric: (item: PortfolioItemMeta) => void;
  onInspectRubricSnapshot: (item: PortfolioItemMeta, snapshot: RubricScoringSnapshot) => void;
}

const CATEGORY_LABELS: Record<PortfolioCategory, string> = {
  basis: 'Basis',
  grammar: 'Grammatica',
  reading_book: 'Boekopdracht',
  skills: 'ERK Vaardigheden',
  speaking: 'Spreken',
  vocabulary: 'Woordenschat',
  writing: 'Schrijven',
};

const WEIGHT_LABELS: Record<string, string> = {
  preparation_script_pct: 'Script',
  live_execution_pct: 'Live uitvoering',
  preparation_questions_pct: 'Voorbereiding',
  live_interview_pct: 'Live interview',
};

function getWeightComponentLabel(key: string, weightPct: number): string {
  const base =
    WEIGHT_LABELS[key] ??
    key
      .replace(/_pct$/i, '')
      .replace(/_/g, ' ')
      .replace(/\b\w/g, (ch) => ch.toUpperCase());
  return `${base} (${weightPct}%)`;
}

function getStatusBadge(status: ItemEvaluationStatus): { label: string; className: string } {
  switch (status) {
    case 'passed':
      return {
        label: 'Behaald',
        className: 'bg-emerald-100 text-emerald-800 border-emerald-200',
      };
    case 'awaiting_defence':
      return {
        label: 'Wacht op verdediging',
        className: 'bg-amber-100 text-amber-900 border-amber-300',
      };
    case 'max_attempts':
      return {
        label: 'Max. pogingen',
        className: 'bg-red-100 text-red-900 border-red-300',
      };
    case 'failed':
      return {
        label: 'Nog niet behaald',
        className: 'bg-red-50 text-red-800 border-red-200',
      };
    case 'in_progress':
      return {
        label: 'In uitvoering',
        className: 'bg-blue-50 text-blue-800 border-blue-200',
      };
    case 'not_started':
      return {
        label: 'Niet gestart',
        className: 'bg-slate-100 text-slate-600 border-slate-200',
      };
  }
}

function parseScoreInput(raw: string): { value: number | null; error: string | null } {
  const trimmed = raw.trim();
  if (trimmed === '') {
    return { value: null, error: 'Vul een score in tussen 0 en 100.' };
  }
  const normalized = trimmed.replace(',', '.');
  const numeric = Number(normalized);
  if (!Number.isFinite(numeric) || numeric < 0 || numeric > 100) {
    return { value: null, error: 'Score moet tussen 0% en 100% liggen.' };
  }
  return { value: Number(numeric.toFixed(6)), error: null };
}

function todayIsoDate(): string {
  return new Date().toISOString().slice(0, 10);
}

function buildInitialSubtestIndices(
  item: PortfolioItemMeta,
  stateItem: PortfolioItemState,
): Record<string, number> {
  if (!isSubtestItem(item)) {
    return {};
  }
  const indices: Record<string, number> = {};
  for (const bp of getSubtestDefinitions(item)) {
    const len = stateItem.subtests?.[bp.id]?.attempts?.length ?? 0;
    indices[bp.id] = Math.max(0, len - 1);
  }
  return indices;
}

function buildInitialSubtestDrafts(
  item: PortfolioItemMeta,
  stateItem: PortfolioItemState,
  indices: Record<string, number>,
): Record<string, string> {
  if (!isSubtestItem(item)) {
    return {};
  }
  const drafts: Record<string, string> = {};
  for (const bp of getSubtestDefinitions(item)) {
    const subAttempts = stateItem.subtests?.[bp.id]?.attempts ?? [];
    const idx = indices[bp.id] ?? 0;
    const active = idx < subAttempts.length ? subAttempts[idx] : undefined;
    drafts[bp.id] = active ? String(active.scorePct) : '';
  }
  return drafts;
}

function buildComponentDraftsFromAttempt(
  weightEntries: [string, number][],
  attempt?: ScoreAttempt,
): Record<string, string> {
  if (!attempt?.componentScores) {
    return {};
  }
  const drafts: Record<string, string> = {};
  for (const [key] of weightEntries) {
    const val = attempt.componentScores[key];
    if (typeof val === 'number' && Number.isFinite(val)) {
      drafts[key] = String(val);
    }
  }
  return drafts;
}

export function PortfolioItemCard({
  item,
  stateItem,
  evaluation,
  maxAttempts,
  readOnly,
  onUpdateItem,
  onOpenRubric,
  onInspectRubricSnapshot,
}: PortfolioItemCardProps) {
  const statusBadge = getStatusBadge(evaluation.status);
  const hasRubric = isRubricItem(item);
  const hasSubtests = isSubtestItem(item);
  const weightEntries = item.weights ? Object.entries(item.weights) : [];
  const isWeighted = weightEntries.length > 0 && !hasSubtests;
  const isOralDefenceItem = item.assessment_type === 'written_plus_oral_defence';

  const attempts = stateItem.attempts ?? [];
  const mainAllowance = canRecordAttempt(attempts, stateItem.exceptionAllowed, maxAttempts);
  const mainCapBlocked = evaluation.maxAttemptsReached;

  // Mode C — Single-score / Checklist / Unit Completion / Oral Defence active-slot live-save
  const [activeMainIdx, setActiveMainIdx] = useState<number>(() =>
    Math.max(0, attempts.length - 1),
  );
  const [scoreDraft, setScoreDraft] = useState<string>(() => {
    if (hasSubtests || isWeighted) {
      return '';
    }
    const idx = Math.max(0, attempts.length - 1);
    const active = idx < attempts.length ? attempts[idx] : undefined;
    return active ? String(active.scorePct) : '';
  });
  const [scoreError, setScoreError] = useState<string | null>(null);

  // Mode B — Weighted Rubric active-slot live-save
  const [activeWeightedIdx, setActiveWeightedIdx] = useState<number>(() =>
    Math.max(0, attempts.length - 1),
  );
  const [componentDrafts, setComponentDrafts] = useState<Record<string, string>>(() => {
    if (!isWeighted) {
      return {};
    }
    const idx = Math.max(0, attempts.length - 1);
    const active = idx < attempts.length ? attempts[idx] : undefined;
    return buildComponentDraftsFromAttempt(weightEntries, active);
  });
  const [weightedError, setWeightedError] = useState<string | null>(null);

  // Mode A — Subtests active-slot live-save
  const [activeSubtestIndices, setActiveSubtestIndices] = useState<Record<string, number>>(() =>
    buildInitialSubtestIndices(item, stateItem),
  );
  const [subtestDrafts, setSubtestDrafts] = useState<Record<string, string>>(() =>
    buildInitialSubtestDrafts(item, stateItem, buildInitialSubtestIndices(item, stateItem)),
  );
  const [subtestErrors, setSubtestErrors] = useState<Record<string, string | null>>({});

  // Sync external RubricModal saves (and full attempt resets) into active slot & drafts
  const prevAttemptsLenRef = useRef<number>(attempts.length);
  useEffect(() => {
    const prevLen = prevAttemptsLenRef.current;
    prevAttemptsLenRef.current = attempts.length;

    if (hasSubtests) {
      return;
    }

    if (attempts.length > prevLen) {
      const newest = attempts[attempts.length - 1];
      if (newest?.rubricBreakdown) {
        if (isWeighted) {
          setActiveWeightedIdx(attempts.length - 1);
          setComponentDrafts(buildComponentDraftsFromAttempt(weightEntries, newest));
          setWeightedError(null);
        } else {
          setActiveMainIdx(attempts.length - 1);
          setScoreDraft(String(newest.scorePct));
          setScoreError(null);
        }
      }
    } else if (attempts.length === 0 && prevLen > 0) {
      if (isWeighted) {
        setActiveWeightedIdx(0);
        setComponentDrafts({});
        setWeightedError(null);
      } else {
        setActiveMainIdx(0);
        setScoreDraft('');
        setScoreError(null);
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [attempts]);

  const completedUnits = stateItem.completedUnits ?? [];
  const completedLessons = stateItem.completedLessons ?? [];
  const checkedTopics = stateItem.checkedTopics ?? [];

  // Live preview for weighted rubrics (e.g. b2_pechakucha 20/80, b2_book2 50/50)
  const weightedPreview = (() => {
    if (!isWeighted || !item.weights) {
      return null;
    }
    const parsedMap: Record<string, number> = {};
    for (const [key] of weightEntries) {
      const raw = (componentDrafts[key] ?? '').trim();
      if (raw === '') {
        return null;
      }
      const num = Number(raw.replace(',', '.'));
      if (!Number.isFinite(num) || num < 0 || num > 100) {
        return null;
      }
      parsedMap[key] = num;
    }
    return computeWeightedScore(item.weights, parsedMap);
  })();

  const handleSelectMainAttempt = (idx: number) => {
    if (readOnly) {
      return;
    }
    const target = idx < attempts.length ? attempts[idx] : undefined;
    if (isWeighted) {
      setActiveWeightedIdx(idx);
      setComponentDrafts(buildComponentDraftsFromAttempt(weightEntries, target));
      setWeightedError(null);
    } else {
      setActiveMainIdx(idx);
      setScoreDraft(target ? String(target.scorePct) : '');
      setScoreError(null);
    }
  };

  const handleSingleScoreChange = (rawValue: string) => {
    if (readOnly) {
      return;
    }
    setScoreDraft(rawValue);
    const effectiveIdx = Math.min(activeMainIdx, attempts.length);
    const trimmed = rawValue.trim();

    if (trimmed === '') {
      setScoreError(null);
      if (effectiveIdx < attempts.length) {
        const remainingLen = Math.max(0, attempts.length - 1);
        setActiveMainIdx(remainingLen);
        onUpdateItem((prev) => {
          if (effectiveIdx >= prev.attempts.length) {
            return prev;
          }
          const remaining = prev.attempts
            .filter((_, idx) => idx !== effectiveIdx)
            .map((attempt, idx) => ({ ...attempt, attemptNumber: idx + 1 }));
          return {
            ...prev,
            attempts: remaining,
          };
        });
      }
      return;
    }

    const { value, error } = parseScoreInput(rawValue);
    if (error || value === null) {
      setScoreError(error);
      return;
    }

    if (effectiveIdx >= attempts.length && !mainAllowance.allowed) {
      return;
    }

    setScoreError(null);
    onUpdateItem((prev) => {
      const nextAttempts = [...prev.attempts];
      const idx = Math.min(effectiveIdx, nextAttempts.length);
      const existing = idx < nextAttempts.length ? nextAttempts[idx] : undefined;
      const nextEntry: ScoreAttempt = {
        attemptNumber: idx + 1,
        scorePct: value,
        date: todayIsoDate(),
        notes: existing?.notes,
        rubricBreakdown:
          existing && Math.abs(existing.scorePct - value) < 1e-6
            ? existing.rubricBreakdown
            : undefined,
      };
      if (idx < nextAttempts.length) {
        nextAttempts[idx] = nextEntry;
      } else {
        nextAttempts.push(nextEntry);
      }
      return {
        ...prev,
        attempts: nextAttempts,
      };
    });
  };

  const handleAddSingleAttempt = () => {
    if (readOnly || !mainAllowance.allowed) {
      return;
    }
    const { value, error } = parseScoreInput(scoreDraft);
    if (error || value === null) {
      setScoreError(error);
      return;
    }
    const effectiveIdx = Math.min(activeMainIdx, attempts.length);
    setScoreError(null);

    if (effectiveIdx < attempts.length) {
      setActiveMainIdx(attempts.length);
      setScoreDraft('');
      return;
    }

    onUpdateItem((prev) => {
      const nextAttempt: ScoreAttempt = {
        attemptNumber: prev.attempts.length + 1,
        scorePct: value,
        date: todayIsoDate(),
      };
      return {
        ...prev,
        attempts: [...prev.attempts, nextAttempt],
      };
    });
    setActiveMainIdx(attempts.length + 1);
    setScoreDraft('');
  };

  const handleWeightedComponentChange = (key: string, rawValue: string) => {
    if (readOnly || !item.weights) {
      return;
    }
    const nextDrafts = { ...componentDrafts, [key]: rawValue };
    setComponentDrafts(nextDrafts);

    const effectiveIdx = Math.min(activeWeightedIdx, attempts.length);
    const allEmpty = weightEntries.every(([k]) => (nextDrafts[k] ?? '').trim() === '');

    if (allEmpty) {
      setWeightedError(null);
      if (effectiveIdx < attempts.length) {
        const remainingLen = Math.max(0, attempts.length - 1);
        setActiveWeightedIdx(remainingLen);
        onUpdateItem((prev) => {
          if (effectiveIdx >= prev.attempts.length) {
            return prev;
          }
          const remaining = prev.attempts
            .filter((_, idx) => idx !== effectiveIdx)
            .map((attempt, idx) => ({ ...attempt, attemptNumber: idx + 1 }));
          return {
            ...prev,
            attempts: remaining,
          };
        });
      }
      return;
    }

    const allFilled = weightEntries.every(([k]) => (nextDrafts[k] ?? '').trim() !== '');
    if (!allFilled) {
      if (rawValue.trim() !== '') {
        const { error } = parseScoreInput(rawValue);
        const pct = item.weights[key];
        setWeightedError(error ? `${getWeightComponentLabel(key, pct)}: ${error}` : null);
      } else {
        setWeightedError(null);
      }
      return;
    }

    const parsedScores: Record<string, number> = {};
    for (const [k, pct] of weightEntries) {
      const { value, error } = parseScoreInput(nextDrafts[k] ?? '');
      if (error || value === null) {
        setWeightedError(`${getWeightComponentLabel(k, pct)}: ${error ?? 'ongeldige invoer.'}`);
        return;
      }
      parsedScores[k] = value;
    }

    const totalWeighted = computeWeightedScore(item.weights, parsedScores);
    if (totalWeighted === null) {
      setWeightedError('Kon gewogen score niet berekenen. Controleer alle invoervelden (0–100).');
      return;
    }

    if (effectiveIdx >= attempts.length && !mainAllowance.allowed) {
      return;
    }

    setWeightedError(null);
    onUpdateItem((prev) => {
      const nextAttempts = [...prev.attempts];
      const idx = Math.min(effectiveIdx, nextAttempts.length);
      const existing = idx < nextAttempts.length ? nextAttempts[idx] : undefined;
      const nextEntry: ScoreAttempt = {
        attemptNumber: idx + 1,
        scorePct: totalWeighted,
        date: todayIsoDate(),
        notes: existing?.notes,
        componentScores: parsedScores,
        rubricBreakdown:
          existing && Math.abs(existing.scorePct - totalWeighted) < 1e-6
            ? existing.rubricBreakdown
            : undefined,
      };
      if (idx < nextAttempts.length) {
        nextAttempts[idx] = nextEntry;
      } else {
        nextAttempts.push(nextEntry);
      }
      return {
        ...prev,
        attempts: nextAttempts,
      };
    });
  };

  const handleAddWeightedAttempt = () => {
    if (readOnly || !mainAllowance.allowed || !item.weights) {
      return;
    }
    const parsedScores: Record<string, number> = {};
    for (const [key, pct] of weightEntries) {
      const { value, error } = parseScoreInput(componentDrafts[key] ?? '');
      if (error || value === null) {
        setWeightedError(`${getWeightComponentLabel(key, pct)}: ${error ?? 'ongeldige invoer.'}`);
        return;
      }
      parsedScores[key] = value;
    }

    const totalWeighted = computeWeightedScore(item.weights, parsedScores);
    if (totalWeighted === null) {
      setWeightedError('Kon gewogen score niet berekenen. Controleer alle invoervelden (0–100).');
      return;
    }

    const effectiveIdx = Math.min(activeWeightedIdx, attempts.length);
    setWeightedError(null);

    if (effectiveIdx < attempts.length) {
      setActiveWeightedIdx(attempts.length);
      setComponentDrafts({});
      return;
    }

    onUpdateItem((prev) => {
      const nextAttempt: ScoreAttempt = {
        attemptNumber: prev.attempts.length + 1,
        scorePct: totalWeighted,
        date: todayIsoDate(),
        componentScores: parsedScores,
      };
      return {
        ...prev,
        attempts: [...prev.attempts, nextAttempt],
      };
    });
    setActiveWeightedIdx(attempts.length + 1);
    setComponentDrafts({});
  };

  const handleRemoveMainAttempt = (indexToRemove: number) => {
    if (readOnly) {
      return;
    }
    const remainingLen = Math.max(0, attempts.length - 1);
    if (isWeighted) {
      if (indexToRemove === activeWeightedIdx) {
        setActiveWeightedIdx(remainingLen);
        setComponentDrafts({});
        setWeightedError(null);
      } else if (indexToRemove < activeWeightedIdx) {
        setActiveWeightedIdx(activeWeightedIdx - 1);
      } else if (activeWeightedIdx > remainingLen) {
        setActiveWeightedIdx(remainingLen);
        setComponentDrafts({});
        setWeightedError(null);
      }
    } else {
      if (indexToRemove === activeMainIdx) {
        setActiveMainIdx(remainingLen);
        setScoreDraft('');
        setScoreError(null);
      } else if (indexToRemove < activeMainIdx) {
        setActiveMainIdx(activeMainIdx - 1);
      } else if (activeMainIdx > remainingLen) {
        setActiveMainIdx(remainingLen);
        setScoreDraft('');
        setScoreError(null);
      }
    }

    onUpdateItem((prev) => {
      const remaining = prev.attempts
        .filter((_, idx) => idx !== indexToRemove)
        .map((attempt, idx) => ({ ...attempt, attemptNumber: idx + 1 }));
      return {
        ...prev,
        attempts: remaining,
      };
    });
  };

  const handleToggleMainException = (allowed: boolean) => {
    if (readOnly) {
      return;
    }
    onUpdateItem((prev) => ({
      ...prev,
      exceptionAllowed: allowed,
    }));
  };

  const handleSelectSubtestAttempt = (subtestId: string, idx: number) => {
    if (readOnly) {
      return;
    }
    const subAttempts = stateItem.subtests?.[subtestId]?.attempts ?? [];
    const target = idx < subAttempts.length ? subAttempts[idx] : undefined;
    setActiveSubtestIndices((prev) => ({ ...prev, [subtestId]: idx }));
    setSubtestDrafts((prev) => ({
      ...prev,
      [subtestId]: target ? String(target.scorePct) : '',
    }));
    setSubtestErrors((prev) => ({ ...prev, [subtestId]: null }));
  };

  const handleSubtestInputChange = (
    subtestId: string,
    subtestLabel: string,
    rawValue: string,
  ) => {
    if (readOnly) {
      return;
    }
    setSubtestDrafts((prev) => ({ ...prev, [subtestId]: rawValue }));

    const subState = stateItem.subtests?.[subtestId];
    const subAttempts = subState?.attempts ?? [];
    const effectiveIdx = Math.min(activeSubtestIndices[subtestId] ?? 0, subAttempts.length);
    const trimmed = rawValue.trim();

    if (trimmed === '') {
      setSubtestErrors((prev) => ({ ...prev, [subtestId]: null }));
      if (effectiveIdx < subAttempts.length) {
        const remainingLen = Math.max(0, subAttempts.length - 1);
        setActiveSubtestIndices((prev) => ({ ...prev, [subtestId]: remainingLen }));
        onUpdateItem((prev) => {
          const prevSubtests = prev.subtests ?? {};
          const existing = prevSubtests[subtestId];
          if (!existing || effectiveIdx >= existing.attempts.length) {
            return prev;
          }
          const remaining = existing.attempts
            .filter((_, idx) => idx !== effectiveIdx)
            .map((attempt, idx) => ({ ...attempt, attemptNumber: idx + 1 }));
          return {
            ...prev,
            subtests: {
              ...prevSubtests,
              [subtestId]: {
                ...existing,
                attempts: remaining,
              },
            },
          };
        });
      }
      return;
    }

    const { value, error } = parseScoreInput(rawValue);
    if (error || value === null) {
      setSubtestErrors((prev) => ({ ...prev, [subtestId]: error }));
      return;
    }

    const subAllowance = canRecordAttempt(subAttempts, subState?.exceptionAllowed, maxAttempts);
    if (effectiveIdx >= subAttempts.length && !subAllowance.allowed) {
      return;
    }

    setSubtestErrors((prev) => ({ ...prev, [subtestId]: null }));
    onUpdateItem((prev) => {
      const prevSubtests = prev.subtests ?? {};
      const existing = prevSubtests[subtestId] ?? {
        id: subtestId,
        label: subtestLabel,
        attempts: [],
      };
      const nextAttempts = [...existing.attempts];
      const idx = Math.min(effectiveIdx, nextAttempts.length);
      const nextEntry: ScoreAttempt = {
        attemptNumber: idx + 1,
        scorePct: value,
        date: todayIsoDate(),
      };
      if (idx < nextAttempts.length) {
        nextAttempts[idx] = { ...nextAttempts[idx], ...nextEntry };
      } else {
        nextAttempts.push(nextEntry);
      }
      return {
        ...prev,
        subtests: {
          ...prevSubtests,
          [subtestId]: {
            ...existing,
            label: existing.label || subtestLabel,
            attempts: nextAttempts,
          },
        },
      };
    });
  };

  const handleAddSubtestAttempt = (subtestId: string, subtestLabel: string) => {
    if (readOnly) {
      return;
    }
    const subState = stateItem.subtests?.[subtestId];
    const subAttempts = subState?.attempts ?? [];
    const allowance = canRecordAttempt(subAttempts, subState?.exceptionAllowed, maxAttempts);
    if (!allowance.allowed) {
      return;
    }

    const effectiveIdx = Math.min(activeSubtestIndices[subtestId] ?? 0, subAttempts.length);
    const { value, error } = parseScoreInput(subtestDrafts[subtestId] ?? '');
    if (error || value === null) {
      setSubtestErrors((prev) => ({ ...prev, [subtestId]: error }));
      return;
    }

    setSubtestErrors((prev) => ({ ...prev, [subtestId]: null }));

    if (effectiveIdx < subAttempts.length) {
      setActiveSubtestIndices((prev) => ({ ...prev, [subtestId]: subAttempts.length }));
      setSubtestDrafts((prev) => ({ ...prev, [subtestId]: '' }));
      return;
    }

    onUpdateItem((prev) => {
      const prevSubtests = prev.subtests ?? {};
      const existing = prevSubtests[subtestId] ?? {
        id: subtestId,
        label: subtestLabel,
        attempts: [],
      };
      const nextAttempt: ScoreAttempt = {
        attemptNumber: existing.attempts.length + 1,
        scorePct: value,
        date: todayIsoDate(),
      };
      return {
        ...prev,
        subtests: {
          ...prevSubtests,
          [subtestId]: {
            ...existing,
            label: existing.label || subtestLabel,
            attempts: [...existing.attempts, nextAttempt],
          },
        },
      };
    });
    setActiveSubtestIndices((prev) => ({ ...prev, [subtestId]: subAttempts.length + 1 }));
    setSubtestDrafts((prev) => ({ ...prev, [subtestId]: '' }));
  };

  const handleRemoveSubtestAttempt = (subtestId: string, indexToRemove: number) => {
    if (readOnly) {
      return;
    }
    const subAttempts = stateItem.subtests?.[subtestId]?.attempts ?? [];
    const remainingLen = Math.max(0, subAttempts.length - 1);
    const activeIdx = activeSubtestIndices[subtestId] ?? 0;

    if (indexToRemove === activeIdx) {
      setActiveSubtestIndices((prev) => ({ ...prev, [subtestId]: remainingLen }));
      setSubtestDrafts((prev) => ({ ...prev, [subtestId]: '' }));
      setSubtestErrors((prev) => ({ ...prev, [subtestId]: null }));
    } else if (indexToRemove < activeIdx) {
      setActiveSubtestIndices((prev) => ({ ...prev, [subtestId]: activeIdx - 1 }));
    } else if (activeIdx > remainingLen) {
      setActiveSubtestIndices((prev) => ({ ...prev, [subtestId]: remainingLen }));
      setSubtestDrafts((prev) => ({ ...prev, [subtestId]: '' }));
      setSubtestErrors((prev) => ({ ...prev, [subtestId]: null }));
    }

    onUpdateItem((prev) => {
      const prevSubtests = prev.subtests ?? {};
      const existing = prevSubtests[subtestId];
      if (!existing) {
        return prev;
      }
      const remaining = existing.attempts
        .filter((_, idx) => idx !== indexToRemove)
        .map((attempt, idx) => ({ ...attempt, attemptNumber: idx + 1 }));
      return {
        ...prev,
        subtests: {
          ...prevSubtests,
          [subtestId]: {
            ...existing,
            attempts: remaining,
          },
        },
      };
    });
  };

  const handleToggleSubtestException = (
    subtestId: string,
    subtestLabel: string,
    allowed: boolean,
  ) => {
    if (readOnly) {
      return;
    }
    onUpdateItem((prev) => {
      const prevSubtests = prev.subtests ?? {};
      const existing = prevSubtests[subtestId] ?? {
        id: subtestId,
        label: subtestLabel,
        attempts: [],
      };
      return {
        ...prev,
        subtests: {
          ...prevSubtests,
          [subtestId]: {
            ...existing,
            exceptionAllowed: allowed,
          },
        },
      };
    });
  };

  const handleToggleUnit = (unitNum: number) => {
    if (readOnly) {
      return;
    }
    onUpdateItem((prev) => {
      const set = new Set(prev.completedUnits ?? []);
      if (set.has(unitNum)) {
        set.delete(unitNum);
      } else {
        set.add(unitNum);
      }
      return {
        ...prev,
        completedUnits: Array.from(set).sort((a, b) => a - b),
      };
    });
  };

  const handleSetAllUnits = (checked: boolean) => {
    if (readOnly || !item.required_units) {
      return;
    }
    onUpdateItem((prev) => ({
      ...prev,
      completedUnits: checked
        ? Array.from({ length: item.required_units! }, (_, idx) => idx + 1)
        : [],
    }));
  };

  const handleToggleLesson = (lessonNum: number) => {
    if (readOnly) {
      return;
    }
    onUpdateItem((prev) => {
      const set = new Set(prev.completedLessons ?? []);
      if (set.has(lessonNum)) {
        set.delete(lessonNum);
      } else {
        set.add(lessonNum);
      }
      return {
        ...prev,
        completedLessons: Array.from(set).sort((a, b) => a - b),
      };
    });
  };

  const handleToggleTopic = (topic: string) => {
    if (readOnly) {
      return;
    }
    onUpdateItem((prev) => {
      const set = new Set(prev.checkedTopics ?? []);
      if (set.has(topic)) {
        set.delete(topic);
      } else {
        set.add(topic);
      }
      return {
        ...prev,
        checkedTopics: Array.from(set),
      };
    });
  };

  const handleSetAllTopics = (checked: boolean) => {
    if (readOnly || !item.topics) {
      return;
    }
    onUpdateItem((prev) => ({
      ...prev,
      checkedTopics: checked ? [...item.topics!] : [],
    }));
  };

  const handleBookTitleChange = (bookTitle: string) => {
    if (readOnly) {
      return;
    }
    onUpdateItem((prev) => ({
      ...prev,
      bookTitle,
    }));
  };

  const handleToggleOralDefence = (passed: boolean) => {
    if (readOnly) {
      return;
    }
    onUpdateItem((prev) => ({
      ...prev,
      oralDefencePassed: passed,
      oralDefenceDate: passed ? todayIsoDate() : undefined,
    }));
  };

  const blueprints = hasSubtests ? getSubtestDefinitions(item) : [];

  return (
    <section
      data-testid={`portfolio-item-${item.id}`}
      data-passed={evaluation.passed ? 'true' : 'false'}
      className={`rounded-xl border bg-white p-5 shadow-xs transition ${
        evaluation.passed
          ? 'border-emerald-200'
          : evaluation.status === 'awaiting_defence'
            ? 'border-amber-300'
            : evaluation.status === 'max_attempts'
              ? 'border-red-300'
              : 'border-slate-200'
      }`}
    >
      {/* Card Header */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <span className="rounded-md bg-slate-100 px-2 py-0.5 text-[11px] font-semibold tracking-wide text-slate-600 uppercase">
              {CATEGORY_LABELS[item.category]}
            </span>
            <span
              className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-bold ${statusBadge.className}`}
            >
              {evaluation.passed ? (
                <CheckCircle2 className="h-3.5 w-3.5" />
              ) : evaluation.status === 'awaiting_defence' ? (
                <Clock className="h-3.5 w-3.5" />
              ) : evaluation.status === 'max_attempts' || evaluation.status === 'failed' ? (
                <AlertTriangle className="h-3.5 w-3.5" />
              ) : null}
              <span>{statusBadge.label}</span>
            </span>
            <span className="text-xs font-medium text-slate-500">Cesuur ≥{item.pass_pct}%</span>
          </div>

          <h3 className="text-base font-bold text-slate-900">{item.title}</h3>
          <p className="text-xs text-slate-600">{item.ai_proof}</p>
        </div>

        <div className="flex flex-col items-end gap-2">
          <span className="text-xs font-semibold text-slate-700">{evaluation.summaryText}</span>
          {hasRubric ? (
            <button
              type="button"
              data-testid={`rubric-modal-open-${item.id}`}
              onClick={() => onOpenRubric(item)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-200 bg-indigo-50 px-3 py-1.5 text-xs font-semibold text-indigo-800 transition hover:bg-indigo-100"
            >
              <ClipboardList className="h-3.5 w-3.5" />
              <span>{readOnly ? '100p Rubric inzien' : 'Beoordelen (100p Rubric)'}</span>
            </button>
          ) : null}
        </div>
      </div>

      {/* Subtle Informational Note for B1 Vocabulary (Edge Case #5: NEVER blocks entry!) */}
      {item.id === 'b1_vocab' ? (
        <div className="mt-3 flex items-center gap-2 rounded-lg border border-sky-200 bg-sky-50 px-3 py-2 text-xs text-sky-900">
          <Info className="h-3.5 w-3.5 shrink-0 text-sky-700" />
          <span>Tip: toetsaanvraag gebruikelijk vanaf week 10</span>
        </div>
      ) : null}

      {/* Book Title Input (Reading Book Items) */}
      {item.category === 'reading_book' ? (
        <div className="mt-3 rounded-lg border border-slate-200 bg-slate-50/70 p-3">
          <label
            htmlFor={`book-title-${item.id}`}
            className="mb-1 flex items-center gap-1.5 text-xs font-semibold text-slate-700"
          >
            <BookOpen className="h-3.5 w-3.5 text-slate-500" />
            <span>Gekozen boek (titel & auteur)</span>
          </label>
          <input
            id={`book-title-${item.id}`}
            type="text"
            disabled={readOnly}
            value={stateItem.bookTitle ?? ''}
            onChange={(event) => handleBookTitleChange(event.target.value)}
            placeholder="Bijv. Treasure Island — Robert Louis Stevenson"
            className="w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm text-slate-900 focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20 focus:outline-none disabled:cursor-not-allowed disabled:bg-slate-100 disabled:text-slate-600"
          />
        </div>
      ) : null}

      {/* Lesson Checkboxes (Writing Modules) */}
      {item.lessons && item.lessons > 0 ? (
        <div className="mt-3 rounded-lg border border-slate-200 bg-slate-50/60 p-3">
          <div className="mb-2 flex items-center justify-between gap-2">
            <span className="text-xs font-semibold text-slate-700">
              Voorbereidende lessen ({completedLessons.length}/{item.lessons} afgerond)
            </span>
          </div>
          <div className="flex flex-wrap gap-2">
            {Array.from({ length: item.lessons }, (_, idx) => idx + 1).map((lessonNum) => {
              const checked = completedLessons.includes(lessonNum);
              return (
                <label
                  key={`${item.id}-lesson-${lessonNum}`}
                  className={`inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-xs font-medium transition ${
                    checked
                      ? 'border-emerald-300 bg-emerald-50 text-emerald-900'
                      : 'border-slate-200 bg-white text-slate-700'
                  } ${readOnly ? 'cursor-default opacity-80' : 'cursor-pointer hover:border-indigo-300'}`}
                >
                  <input
                    type="checkbox"
                    disabled={readOnly}
                    checked={checked}
                    onChange={() => handleToggleLesson(lessonNum)}
                    className="h-3.5 w-3.5 rounded border-slate-300 text-emerald-600 focus:ring-emerald-500"
                  />
                  <span>Les {lessonNum}</span>
                </label>
              );
            })}
          </div>
        </div>
      ) : null}

      {/* Unit Progress Checkboxes (Vocab & ERK Skills) */}
      {item.required_units && item.required_units > 0 ? (
        <div className="mt-3 rounded-lg border border-slate-200 bg-slate-50/60 p-3">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <span className="text-xs font-semibold text-slate-700">
              Units voortgang ({completedUnits.length}/{item.required_units} units afgerond)
            </span>
            {!readOnly ? (
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => handleSetAllUnits(true)}
                  className="rounded-md border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-[11px] font-semibold text-emerald-800 transition hover:bg-emerald-100"
                >
                  Alle units afvinken
                </button>
                <button
                  type="button"
                  onClick={() => handleSetAllUnits(false)}
                  className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-white px-2 py-0.5 text-[11px] font-medium text-slate-600 transition hover:bg-slate-100"
                >
                  <RotateCcw className="h-3 w-3" />
                  <span>Reset</span>
                </button>
              </div>
            ) : null}
          </div>
          <div className="flex flex-wrap gap-1.5">
            {Array.from({ length: item.required_units }, (_, idx) => idx + 1).map((unitNum) => {
              const checked = completedUnits.includes(unitNum);
              return (
                <label
                  key={`${item.id}-unit-${unitNum}`}
                  className={`inline-flex items-center gap-1 rounded-md border px-2 py-1 text-xs font-medium transition ${
                    checked
                      ? 'border-emerald-300 bg-emerald-50 text-emerald-900'
                      : 'border-slate-200 bg-white text-slate-700'
                  } ${readOnly ? 'cursor-default opacity-80' : 'cursor-pointer hover:border-indigo-300'}`}
                >
                  <input
                    type="checkbox"
                    disabled={readOnly}
                    checked={checked}
                    onChange={() => handleToggleUnit(unitNum)}
                    className="h-3.5 w-3.5 rounded border-slate-300 text-emerald-600 focus:ring-emerald-500"
                  />
                  <span>U{unitNum}</span>
                </label>
              );
            })}
          </div>
        </div>
      ) : null}

      {/* Grammar Topics Checklist (checklist_and_test) */}
      {item.assessment_type === 'checklist_and_test' && item.topics && item.topics.length > 0 ? (
        <div className="mt-3 rounded-lg border border-slate-200 bg-slate-50/60 p-3">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <span className="text-xs font-semibold text-slate-700">
              Grammatica-onderwerpen ({checkedTopics.length}/{item.topics.length} geoefend)
            </span>
            {!readOnly ? (
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => handleSetAllTopics(true)}
                  className="rounded-md border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-[11px] font-semibold text-emerald-800 transition hover:bg-emerald-100"
                >
                  Alles afvinken
                </button>
                <button
                  type="button"
                  onClick={() => handleSetAllTopics(false)}
                  className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-white px-2 py-0.5 text-[11px] font-medium text-slate-600 transition hover:bg-slate-100"
                >
                  <RotateCcw className="h-3 w-3" />
                  <span>Reset</span>
                </button>
              </div>
            ) : null}
          </div>
          <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
            {item.topics.map((topic) => {
              const checked = checkedTopics.includes(topic);
              return (
                <label
                  key={`${item.id}-topic-${topic}`}
                  className={`flex items-center gap-2 rounded-md border px-2.5 py-1.5 text-xs transition ${
                    checked
                      ? 'border-emerald-200 bg-emerald-50/80 text-emerald-950'
                      : 'border-slate-200 bg-white text-slate-700'
                  } ${readOnly ? 'cursor-default opacity-80' : 'cursor-pointer hover:border-indigo-300'}`}
                >
                  <input
                    type="checkbox"
                    disabled={readOnly}
                    checked={checked}
                    onChange={() => handleToggleTopic(topic)}
                    className="h-3.5 w-3.5 shrink-0 rounded border-slate-300 text-emerald-600 focus:ring-emerald-500"
                  />
                  <span>{topic}</span>
                </label>
              );
            })}
          </div>
        </div>
      ) : null}

      {/* MODE A: Subtest-based items (multi_test, five_micro_tests, two_module_tests, three_module_tests) */}
      {hasSubtests ? (
        <div className="mt-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-slate-100 px-3 py-2 text-xs font-semibold text-slate-800">
            <span>
              {item.assessment_type === 'five_micro_tests'
                ? `${evaluation.passedSubtestsCount ?? 0} van 5 deeltoetsen ≥${item.pass_pct}%`
                : `${evaluation.passedSubtestsCount ?? 0} van ${blueprints.length} behaald (min. ${evaluation.requiredSubtestsPassed ?? blueprints.length} vereist)`}
            </span>
            {evaluation.effectiveScore !== null ? (
              <span className="text-slate-600">
                Gem. hoogste scores: {formatPct(evaluation.effectiveScore)}
              </span>
            ) : null}
          </div>

          <div className="space-y-2.5">
            {blueprints.map((bp) => {
              const subState = stateItem.subtests?.[bp.id];
              const subAttempts = subState?.attempts ?? [];
              const subEval = evaluation.subtests?.find((s) => s.id === bp.id);
              const subAllowance = canRecordAttempt(
                subAttempts,
                subState?.exceptionAllowed,
                maxAttempts,
              );
              const subCapBlocked =
                !subEval?.passed && subAllowance.maxReached && !subState?.exceptionAllowed;
              const subError = subtestErrors[bp.id];
              const activeSubIdx = Math.min(activeSubtestIndices[bp.id] ?? 0, subAttempts.length);

              return (
                <div
                  key={bp.id}
                  className={`rounded-lg border p-3 ${
                    subEval?.passed
                      ? 'border-emerald-200 bg-emerald-50/30'
                      : subCapBlocked
                        ? 'border-red-200 bg-red-50/40'
                        : 'border-slate-200 bg-slate-50/50'
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs font-bold text-slate-900">{bp.label}</span>
                    <span
                      className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-bold ${
                        subEval?.passed
                          ? 'bg-emerald-100 text-emerald-800'
                          : subEval?.bestScore !== null && subEval?.bestScore !== undefined
                            ? 'bg-amber-100 text-amber-900'
                            : 'bg-slate-200 text-slate-600'
                      }`}
                    >
                      {subEval?.passed ? <CheckCircle2 className="h-3 w-3" /> : null}
                      <span>
                        {subEval?.bestScore !== null && subEval?.bestScore !== undefined
                          ? `Beste: ${formatPct(subEval.bestScore)}`
                          : 'Nog geen poging'}
                      </span>
                    </span>
                  </div>

                  {/* Attempts Pills */}
                  {subAttempts.length > 0 ? (
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {subAttempts.map((attempt, idx) => {
                        const passedAttempt = attempt.scorePct >= item.pass_pct;
                        const isSelected = !readOnly && activeSubIdx === idx;
                        return (
                          <span
                            key={`${bp.id}-att-${attempt.attemptNumber}-${idx}`}
                            className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-xs font-semibold ${
                              passedAttempt
                                ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
                                : 'border-red-200 bg-white text-red-800'
                            } ${isSelected ? 'ring-2 ring-indigo-400' : ''}`}
                          >
                            {!readOnly ? (
                              <button
                                type="button"
                                onClick={() => handleSelectSubtestAttempt(bp.id, idx)}
                                title={`Selecteer P${idx + 1} om te bewerken`}
                                className="cursor-pointer font-semibold hover:underline focus:outline-none"
                              >
                                P{idx + 1}: {formatPct(attempt.scorePct)}
                              </button>
                            ) : (
                              <span>
                                P{idx + 1}: {formatPct(attempt.scorePct)}
                              </span>
                            )}
                            <span className="text-[10px] font-normal opacity-75">
                              ({attempt.date})
                            </span>
                            {!readOnly ? (
                              <button
                                type="button"
                                aria-label={`Verwijder poging ${idx + 1} van ${bp.label}`}
                                title="Poging verwijderen"
                                onClick={() => handleRemoveSubtestAttempt(bp.id, idx)}
                                className="ml-0.5 rounded p-0.5 text-slate-400 hover:bg-slate-200 hover:text-red-700"
                              >
                                <Trash2 className="h-3 w-3" />
                              </button>
                            ) : null}
                          </span>
                        );
                      })}
                    </div>
                  ) : null}

                  {/* Add / Edit Active Attempt Form */}
                  {!readOnly ? (
                    <div className="mt-2.5 flex flex-wrap items-center gap-2">
                      <input
                        type="number"
                        min={0}
                        max={100}
                        step={0.5}
                        disabled={!subAllowance.allowed}
                        aria-label={`Score voor ${bp.label}`}
                        value={subtestDrafts[bp.id] ?? ''}
                        onChange={(event) =>
                          handleSubtestInputChange(bp.id, bp.label, event.target.value)
                        }
                        onKeyDown={(event) => {
                          if (event.key === 'Enter') {
                            event.preventDefault();
                            handleAddSubtestAttempt(bp.id, bp.label);
                          }
                        }}
                        placeholder={`Poging ${activeSubIdx + 1} (0–100%)`}
                        className="w-40 rounded-lg border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-900 focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20 focus:outline-none disabled:cursor-not-allowed disabled:bg-slate-100"
                      />
                      <button
                        type="button"
                        disabled={!subAllowance.allowed}
                        onClick={() => handleAddSubtestAttempt(bp.id, bp.label)}
                        className="inline-flex items-center gap-1 rounded-lg bg-slate-800 px-2.5 py-1 text-xs font-semibold text-white transition hover:bg-slate-900 disabled:cursor-not-allowed disabled:bg-slate-300 disabled:text-slate-500"
                      >
                        <Plus className="h-3.5 w-3.5" />
                        <span>Poging toevoegen</span>
                      </button>
                    </div>
                  ) : null}

                  {subError ? (
                    <p role="alert" className="mt-1 text-xs font-medium text-red-700">
                      {subError}
                    </p>
                  ) : null}

                  {/* Per-Subtest 4-Attempt Cap + Teacher Exception */}
                  {subCapBlocked || subState?.exceptionAllowed ? (
                    <div
                      className={`mt-2.5 rounded-md border px-2.5 py-2 text-xs ${
                        subCapBlocked
                          ? 'border-red-200 bg-red-50 text-red-900'
                          : 'border-indigo-200 bg-indigo-50 text-indigo-900'
                      }`}
                    >
                      {subCapBlocked ? (
                        <p className="font-semibold">
                          Max. {maxAttempts} pogingen bereikt — overleg docent/SLB&apos;er
                        </p>
                      ) : (
                        <p className="flex items-center gap-1 font-semibold">
                          <ShieldCheck className="h-3.5 w-3.5" />
                          <span>
                            Docent-uitzondering actief (poging {maxAttempts + 1}+ toegestaan)
                          </span>
                        </p>
                      )}
                      {!readOnly ? (
                        <label className="mt-1 inline-flex cursor-pointer items-center gap-2 font-medium">
                          <input
                            type="checkbox"
                            checked={Boolean(subState?.exceptionAllowed)}
                            onChange={(event) =>
                              handleToggleSubtestException(bp.id, bp.label, event.target.checked)
                            }
                            className="h-3.5 w-3.5 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
                          />
                          <span>Docent-uitzondering toestaan</span>
                        </label>
                      ) : null}
                    </div>
                  ) : null}
                </div>
              );
            })}
          </div>
        </div>
      ) : (
        /* MODE B & C: Weighted Rubric or Single-Score / Checklist / Unit Completion / Oral Defence */
        <div className="mt-4 space-y-3">
          {/* Attempts List */}
          <div>
            <div className="mb-1.5 flex items-center justify-between text-xs font-semibold text-slate-700">
              <span>
                {item.assessment_type === 'unit_completion'
                  ? 'Optionele toets-/beoordelingspogingen'
                  : item.assessment_type === 'checklist_and_test'
                    ? 'Eindtoets grammatica — pogingen'
                    : isOralDefenceItem
                      ? 'Schriftelijk analytisch verslag — pogingen'
                      : 'Beoordelingspogingen'}{' '}
                ({attempts.length}/{maxAttempts})
              </span>
              {item.assessment_type === 'unit_completion' && attempts.length === 0 ? (
                <span className="font-normal text-slate-500">
                  Vink alle units af of voer een score ≥{item.pass_pct}% in
                </span>
              ) : null}
            </div>

            {attempts.length === 0 ? (
              <p className="text-xs text-slate-500">Nog geen pogingen geregistreerd.</p>
            ) : (
              <div className="flex flex-wrap gap-2">
                {attempts.map((attempt, idx) => {
                  const effScore = getEffectiveAttemptScore(attempt, item.weights);
                  const passedAttempt = effScore >= item.pass_pct;
                  const activeSlotIdx = isWeighted
                    ? Math.min(activeWeightedIdx, attempts.length)
                    : Math.min(activeMainIdx, attempts.length);
                  const isSelected = !readOnly && activeSlotIdx === idx;
                  return (
                    <div
                      key={`${item.id}-att-${attempt.attemptNumber}-${idx}`}
                      className={`inline-flex flex-wrap items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs ${
                        passedAttempt
                          ? 'border-emerald-200 bg-emerald-50 text-emerald-900'
                          : 'border-red-200 bg-red-50/60 text-red-900'
                      } ${isSelected ? 'ring-2 ring-indigo-400' : ''}`}
                    >
                      {!readOnly ? (
                        <button
                          type="button"
                          onClick={() => handleSelectMainAttempt(idx)}
                          title={`Selecteer P${idx + 1} om te bewerken`}
                          className="cursor-pointer font-bold hover:underline focus:outline-none"
                        >
                          P{idx + 1}: {formatPct(effScore)}
                        </button>
                      ) : (
                        <span className="font-bold">
                          P{idx + 1}: {formatPct(effScore)}
                        </span>
                      )}
                      {attempt.componentScores && item.weights ? (
                        <span className="text-[11px] opacity-80">
                          (
                          {Object.entries(item.weights)
                            .map(([k, pct]) => {
                              const compVal = attempt.componentScores?.[k];
                              const shortName = WEIGHT_LABELS[k] ?? k;
                              return `${shortName} ${pct}%: ${compVal !== undefined ? formatPct(compVal) : '—'}`;
                            })
                            .join(' · ')}
                          )
                        </span>
                      ) : null}
                      <span className="text-[11px] opacity-70">{attempt.date}</span>
                      {attempt.rubricBreakdown ? (
                        <button
                          type="button"
                          onClick={() => onInspectRubricSnapshot(item, attempt.rubricBreakdown!)}
                          className="rounded bg-indigo-100 px-1.5 py-0.5 text-[10px] font-semibold text-indigo-800 hover:bg-indigo-200"
                        >
                          Rubric
                        </button>
                      ) : null}
                      {!readOnly ? (
                        <button
                          type="button"
                          aria-label={`Verwijder poging ${idx + 1} van ${item.title}`}
                          title="Poging verwijderen"
                          onClick={() => handleRemoveMainAttempt(idx)}
                          className="rounded p-0.5 text-slate-400 hover:bg-white hover:text-red-700"
                        >
                          <Trash2 className="h-3 w-3" />
                        </button>
                      ) : null}
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Entry Controls (Weighted vs Single-Score) */}
          {!readOnly ? (
            isWeighted ? (
              <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-3">
                <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                  {weightEntries.map(([key, pct]) => (
                    <div key={key}>
                      <label
                        htmlFor={`weight-${item.id}-${key}`}
                        className="mb-1 block text-xs font-semibold text-slate-700"
                      >
                        {getWeightComponentLabel(key, pct)}
                      </label>
                      <input
                        id={`weight-${item.id}-${key}`}
                        type="number"
                        min={0}
                        max={100}
                        step={0.5}
                        disabled={!mainAllowance.allowed}
                        value={componentDrafts[key] ?? ''}
                        onChange={(event) =>
                          handleWeightedComponentChange(key, event.target.value)
                        }
                        onKeyDown={(event) => {
                          if (event.key === 'Enter') {
                            event.preventDefault();
                            handleAddWeightedAttempt();
                          }
                        }}
                        placeholder="0–100%"
                        className="w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm text-slate-900 focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20 focus:outline-none disabled:cursor-not-allowed disabled:bg-slate-100"
                      />
                    </div>
                  ))}
                </div>

                <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
                  <div className="text-xs font-medium text-slate-700">
                    {weightedPreview !== null ? (
                      <span>
                        Gewogen score:{' '}
                        <strong
                          className={
                            weightedPreview >= item.pass_pct
                              ? 'text-emerald-700'
                              : 'text-red-700'
                          }
                        >
                          {formatPct(weightedPreview)} (
                          {weightedPreview >= item.pass_pct ? '≥70% voldoende' : '<70% onvoldoende'}
                          )
                        </strong>
                      </span>
                    ) : (
                      <span className="text-slate-500">
                        Vul beide onderdelen in voor directe gewogen berekening.
                      </span>
                    )}
                  </div>
                  <button
                    type="button"
                    disabled={!mainAllowance.allowed}
                    onClick={handleAddWeightedAttempt}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-slate-800 px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-slate-900 disabled:cursor-not-allowed disabled:bg-slate-300 disabled:text-slate-500"
                  >
                    <Plus className="h-3.5 w-3.5" />
                    <span>Poging opslaan</span>
                  </button>
                </div>

                {weightedError ? (
                  <p role="alert" className="mt-1.5 text-xs font-medium text-red-700">
                    {weightedError}
                  </p>
                ) : null}
              </div>
            ) : (
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <input
                    type="number"
                    min={0}
                    max={100}
                    step={0.5}
                    disabled={!mainAllowance.allowed}
                    aria-label={`Nieuwe score voor ${item.title}`}
                    value={scoreDraft}
                    onChange={(event) => handleSingleScoreChange(event.target.value)}
                    onKeyDown={(event) => {
                      if (event.key === 'Enter') {
                        event.preventDefault();
                        handleAddSingleAttempt();
                      }
                    }}
                    placeholder={`Poging ${Math.min(activeMainIdx, attempts.length) + 1} (0–100%)`}
                    className="w-44 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm text-slate-900 focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20 focus:outline-none disabled:cursor-not-allowed disabled:bg-slate-100"
                  />
                  <button
                    type="button"
                    disabled={!mainAllowance.allowed}
                    onClick={handleAddSingleAttempt}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-slate-800 px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-slate-900 disabled:cursor-not-allowed disabled:bg-slate-300 disabled:text-slate-500"
                  >
                    <Plus className="h-3.5 w-3.5" />
                    <span>Poging toevoegen</span>
                  </button>
                </div>
                {scoreError ? (
                  <p role="alert" className="mt-1.5 text-xs font-medium text-red-700">
                    {scoreError}
                  </p>
                ) : null}
              </div>
            )
          ) : null}

          {/* 4-Attempt Cap Warning + Teacher Exception */}
          {mainCapBlocked || stateItem.exceptionAllowed ? (
            <div
              className={`rounded-lg border px-3 py-2.5 text-xs ${
                mainCapBlocked
                  ? 'border-red-200 bg-red-50 text-red-900'
                  : 'border-indigo-200 bg-indigo-50 text-indigo-900'
              }`}
            >
              {mainCapBlocked ? (
                <p className="flex items-center gap-1.5 font-semibold">
                  <ShieldAlert className="h-4 w-4 shrink-0 text-red-700" />
                  <span>Max. {maxAttempts} pogingen bereikt — overleg docent/SLB&apos;er</span>
                </p>
              ) : (
                <p className="flex items-center gap-1.5 font-semibold">
                  <ShieldCheck className="h-4 w-4 shrink-0 text-indigo-700" />
                  <span>Docent-uitzondering actief (poging {maxAttempts + 1}+ toegestaan)</span>
                </p>
              )}
              {!readOnly ? (
                <label className="mt-1.5 inline-flex cursor-pointer items-center gap-2 font-medium">
                  <input
                    type="checkbox"
                    checked={Boolean(stateItem.exceptionAllowed)}
                    onChange={(event) => handleToggleMainException(event.target.checked)}
                    className="h-3.5 w-3.5 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
                  />
                  <span>Docent-uitzondering toestaan</span>
                </label>
              ) : null}
            </div>
          ) : null}
        </div>
      )}

      {/* Mandatory 5-Minute Oral Defence Gate (C1 Book 1 — Edge Case #8) */}
      {isOralDefenceItem ? (
        <div
          className={`mt-4 rounded-xl border p-3.5 ${
            stateItem.oralDefencePassed
              ? 'border-emerald-300 bg-emerald-50/70'
              : evaluation.status === 'awaiting_defence'
                ? 'border-amber-400 bg-amber-50'
                : 'border-slate-300 bg-slate-50'
          }`}
        >
          <label
            htmlFor={`oral-defence-${item.id}`}
            className={`flex items-start gap-2.5 text-sm font-semibold ${
              readOnly ? 'cursor-default' : 'cursor-pointer'
            } text-slate-900`}
          >
            <input
              id={`oral-defence-${item.id}`}
              type="checkbox"
              data-testid="c1-book1-oral-defence-checkbox"
              disabled={readOnly}
              checked={Boolean(stateItem.oralDefencePassed)}
              onChange={(event) => handleToggleOralDefence(event.target.checked)}
              className="mt-0.5 h-4 w-4 rounded border-slate-400 text-emerald-700 focus:ring-emerald-500"
            />
            <span>Verplichte mondelinge verdediging (5 min) behaald</span>
          </label>

          {evaluation.status === 'awaiting_defence' ? (
            <p className="mt-2 flex items-center gap-1.5 text-xs font-semibold text-amber-900">
              <Clock className="h-4 w-4 shrink-0 text-amber-700" />
              <span>In afwachting van mondelinge verdediging (5 min) — blokkeert doorstroom</span>
            </p>
          ) : stateItem.oralDefencePassed ? (
            <p className="mt-1.5 text-xs font-medium text-emerald-800">
              Mondelinge verdediging afgetekend
              {stateItem.oralDefenceDate ? ` op ${stateItem.oralDefenceDate}` : ''}.
            </p>
          ) : (
            <p className="mt-1.5 text-xs text-slate-600">
              Zowel het schriftelijk analytisch verslag (≥{item.pass_pct}%) als de mondelinge
              verdediging van 5 minuten zijn verplicht om dit onderdeel te behalen.
            </p>
          )}
        </div>
      ) : null}
    </section>
  );
}

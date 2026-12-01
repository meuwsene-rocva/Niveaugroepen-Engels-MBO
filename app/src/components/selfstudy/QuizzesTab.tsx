import {
  AlertCircle,
  BookMarked,
  BookOpen,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  HelpCircle,
  Layers,
  Library,
  RotateCcw,
  Sparkles,
  XCircle,
} from 'lucide-react';
import { Fragment, useMemo, useState } from 'react';
import type { ReactNode } from 'react';
import type {
  CollocationItem,
  GrammarUnit,
  PracticeQuestion,
  ReadingListItem,
  SelfStudyLevelData,
} from '../../types/data';
import type { SelfStudyProgressState } from '../../types/state';

// ---------- Safe Pure-React Markdown Renderer (Pure React Elements Only) ----------

function renderInlineMarkdown(text: string, keyPrefix: string): ReactNode[] {
  const nodes: ReactNode[] = [];
  let i = 0;
  let buffer = '';
  let tokenIdx = 0;

  const flushBuffer = () => {
    if (buffer.length > 0) {
      nodes.push(<Fragment key={`${keyPrefix}-t-${tokenIdx++}`}>{buffer}</Fragment>);
      buffer = '';
    }
  };

  while (i < text.length) {
    // Bold: **...**
    if (text[i] === '*' && text[i + 1] === '*') {
      const closeIdx = text.indexOf('**', i + 2);
      if (closeIdx > i + 2) {
        flushBuffer();
        const inner = text.slice(i + 2, closeIdx);
        nodes.push(
          <strong
            key={`${keyPrefix}-b-${tokenIdx++}`}
            className="font-semibold text-slate-900"
          >
            {renderInlineMarkdown(inner, `${keyPrefix}-b-${tokenIdx}`)}
          </strong>,
        );
        i = closeIdx + 2;
        continue;
      }
    }

    // Inline code: `...`
    if (text[i] === '`') {
      const closeIdx = text.indexOf('`', i + 1);
      if (closeIdx > i + 1) {
        flushBuffer();
        const inner = text.slice(i + 1, closeIdx);
        nodes.push(
          <code
            key={`${keyPrefix}-c-${tokenIdx++}`}
            className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[0.88em] text-slate-800"
          >
            {inner}
          </code>,
        );
        i = closeIdx + 1;
        continue;
      }
    }

    // Italic: *...* (single asterisk, not followed by another asterisk or space)
    if (text[i] === '*' && text[i + 1] !== '*' && text[i + 1] !== ' ') {
      const closeIdx = text.indexOf('*', i + 1);
      if (closeIdx > i + 1 && text[closeIdx - 1] !== ' ') {
        flushBuffer();
        const inner = text.slice(i + 1, closeIdx);
        nodes.push(
          <em key={`${keyPrefix}-i-${tokenIdx++}`} className="italic">
            {renderInlineMarkdown(inner, `${keyPrefix}-i-${tokenIdx}`)}
          </em>,
        );
        i = closeIdx + 1;
        continue;
      }
    }

    buffer += text[i];
    i += 1;
  }

  flushBuffer();
  return nodes;
}

function isTableDividerLine(line: string): boolean {
  const trimmed = line.trim();
  if (!trimmed.includes('|')) {
    return false;
  }
  const stripped = trimmed.replace(/^\|/, '').replace(/\|$/, '');
  const cells = stripped.split('|').map((c) => c.trim());
  return cells.length >= 2 && cells.every((cell) => /^:?-{2,}:?$/.test(cell));
}

function parseTableRow(line: string): string[] {
  const trimmed = line.trim().replace(/^\|/, '').replace(/\|$/, '');
  return trimmed.split('|').map((c) => c.trim());
}

export function renderSafeMarkdown(markdown: string, keyPrefix = 'md'): ReactNode {
  const lines = markdown.replace(/\r\n/g, '\n').split('\n');
  const blocks: ReactNode[] = [];
  let idx = 0;
  let blockKey = 0;

  while (idx < lines.length) {
    const rawLine = lines[idx];
    const trimmed = rawLine.trim();

    if (trimmed === '') {
      idx += 1;
      continue;
    }

    // Headings (##, ###, ####)
    const headingMatch = /^(#{1,6})\s+(.+)$/.exec(trimmed);
    if (headingMatch) {
      const level = headingMatch[1].length;
      const content = headingMatch[2];
      const headingClass =
        level <= 3
          ? 'mt-4 first:mt-0 text-base font-bold text-slate-900'
          : 'mt-3.5 first:mt-0 text-sm font-bold text-slate-900';
      blocks.push(
        <h4 key={`${keyPrefix}-h-${blockKey++}`} className={headingClass}>
          {renderInlineMarkdown(content, `${keyPrefix}-h-${blockKey}`)}
        </h4>,
      );
      idx += 1;
      continue;
    }

    // Markdown table
    if (
      trimmed.startsWith('|') &&
      idx + 1 < lines.length &&
      isTableDividerLine(lines[idx + 1])
    ) {
      const headers = parseTableRow(trimmed);
      idx += 2;
      const rows: string[][] = [];
      while (idx < lines.length && lines[idx].trim().startsWith('|')) {
        rows.push(parseTableRow(lines[idx]));
        idx += 1;
      }
      const tblId = blockKey++;
      blocks.push(
        <div
          key={`${keyPrefix}-tbl-${tblId}`}
          className="my-3 overflow-x-auto rounded-lg border border-slate-200"
        >
          <table className="min-w-full divide-y divide-slate-200 text-left text-xs sm:text-sm">
            <thead className="bg-slate-50">
              <tr>
                {headers.map((header, hIdx) => (
                  <th
                    key={`${keyPrefix}-th-${tblId}-${hIdx}`}
                    className="px-3 py-2 font-semibold text-slate-700"
                  >
                    {renderInlineMarkdown(header, `${keyPrefix}-th-${tblId}-${hIdx}`)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 bg-white">
              {rows.map((row, rIdx) => (
                <tr key={`${keyPrefix}-tr-${tblId}-${rIdx}`}>
                  {headers.map((_, cIdx) => (
                    <td
                      key={`${keyPrefix}-td-${tblId}-${rIdx}-${cIdx}`}
                      className="px-3 py-2 text-slate-700"
                    >
                      {renderInlineMarkdown(
                        row[cIdx] ?? '',
                        `${keyPrefix}-td-${tblId}-${rIdx}-${cIdx}`,
                      )}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>,
      );
      continue;
    }

    // Unordered list (- or *)
    if (/^\s*[-*•]\s+/.test(rawLine)) {
      const items: string[] = [];
      while (idx < lines.length && /^\s*[-*•]\s+/.test(lines[idx])) {
        items.push(lines[idx].replace(/^\s*[-*•]\s+/, '').trim());
        idx += 1;
      }
      const listId = blockKey++;
      blocks.push(
        <ul
          key={`${keyPrefix}-ul-${listId}`}
          className="my-2 list-disc space-y-1.5 pl-5 text-sm leading-relaxed text-slate-700"
        >
          {items.map((item, liIdx) => (
            <li key={`${keyPrefix}-li-${listId}-${liIdx}`}>
              {renderInlineMarkdown(item, `${keyPrefix}-li-${listId}-${liIdx}`)}
            </li>
          ))}
        </ul>,
      );
      continue;
    }

    // Ordered list (1. )
    if (/^\s*\d+[.)]\s+/.test(rawLine)) {
      const items: string[] = [];
      while (idx < lines.length && /^\s*\d+[.)]\s+/.test(lines[idx])) {
        items.push(lines[idx].replace(/^\s*\d+[.)]\s+/, '').trim());
        idx += 1;
      }
      const listId = blockKey++;
      blocks.push(
        <ol
          key={`${keyPrefix}-ol-${listId}`}
          className="my-2 list-decimal space-y-1.5 pl-5 text-sm leading-relaxed text-slate-700"
        >
          {items.map((item, liIdx) => (
            <li key={`${keyPrefix}-oli-${listId}-${liIdx}`}>
              {renderInlineMarkdown(item, `${keyPrefix}-oli-${listId}-${liIdx}`)}
            </li>
          ))}
        </ol>,
      );
      continue;
    }

    // Paragraph (gather contiguous plain lines)
    const paraLines: string[] = [];
    while (
      idx < lines.length &&
      lines[idx].trim() !== '' &&
      !/^#{1,6}\s+/.test(lines[idx].trim()) &&
      !/^\s*[-*•]\s+/.test(lines[idx]) &&
      !/^\s*\d+[.)]\s+/.test(lines[idx]) &&
      !(
        lines[idx].trim().startsWith('|') &&
        idx + 1 < lines.length &&
        isTableDividerLine(lines[idx + 1])
      )
    ) {
      paraLines.push(lines[idx].trim());
      idx += 1;
    }
    const pId = blockKey++;
    blocks.push(
      <p
        key={`${keyPrefix}-p-${pId}`}
        className="my-2 first:mt-0 last:mb-0 text-sm leading-relaxed text-slate-700"
      >
        {renderInlineMarkdown(paraLines.join(' '), `${keyPrefix}-p-${pId}`)}
      </p>,
    );
  }

  return <div className="space-y-1">{blocks}</div>;
}

// ---------- Shared 4-Type PracticeQuestion Grading Engine ----------

export function normalizeAnswerText(raw: string): string {
  return raw
    .replace(/[\u2018\u2019\u2032\u0060]/g, "'")
    .replace(/[\u201C\u201D]/g, '"')
    .trim()
    .replace(/\s+/g, ' ')
    .toLowerCase();
}

export function extractMcqLetter(optionOrAnswer: string): string {
  const trimmed = optionOrAnswer.trim();
  const prefixed = /^([A-Za-z])\s*[.):-]/.exec(trimmed);
  if (prefixed) {
    return prefixed[1].toUpperCase();
  }
  if (/^[A-Za-z]$/.test(trimmed)) {
    return trimmed.toUpperCase();
  }
  return normalizeAnswerText(trimmed);
}

export interface QuestionGradeResult {
  answered: boolean;
  correct: boolean;
  earnedPoints: number;
  maxPoints: number;
}

export function gradePracticeQuestion(
  question: PracticeQuestion,
  userAnswer: string,
  selfChecked: boolean,
): QuestionGradeResult {
  const maxPoints = question.points > 0 ? question.points : 1;
  const answered = userAnswer.trim().length > 0;

  if (!answered) {
    return { answered: false, correct: false, earnedPoints: 0, maxPoints };
  }

  switch (question.type) {
    case 'mcq': {
      const correct =
        extractMcqLetter(userAnswer) === extractMcqLetter(question.answer);
      return {
        answered: true,
        correct,
        earnedPoints: correct ? maxPoints : 0,
        maxPoints,
      };
    }

    case 'true_false': {
      const correct =
        normalizeAnswerText(userAnswer) === normalizeAnswerText(question.answer);
      return {
        answered: true,
        correct,
        earnedPoints: correct ? maxPoints : 0,
        maxPoints,
      };
    }

    case 'fill_blank': {
      const normalizedUser = normalizeAnswerText(userAnswer);
      const validAnswers = [question.answer, ...(question.accepted_answers ?? [])]
        .map(normalizeAnswerText)
        .filter((val) => val.length > 0);
      const correct = validAnswers.includes(normalizedUser);
      return {
        answered: true,
        correct,
        earnedPoints: correct ? maxPoints : 0,
        maxPoints,
      };
    }

    case 'short_answer': {
      const correct = selfChecked;
      return {
        answered: true,
        correct,
        earnedPoints: correct ? maxPoints : 0,
        maxPoints,
      };
    }
  }
}

export interface QuizScoreSummary {
  answeredCount: number;
  totalQuestions: number;
  earnedPoints: number;
  maxPoints: number;
  scorePct: number;
  passed: boolean;
  hasShortAnswer: boolean;
  resultsById: Record<string, QuestionGradeResult>;
}

export function computeQuizScore(
  questions: PracticeQuestion[],
  answers: Record<string, string>,
  selfChecks: Record<string, boolean>,
): QuizScoreSummary {
  let answeredCount = 0;
  let earnedPoints = 0;
  let maxPoints = 0;
  let hasShortAnswer = false;
  const resultsById: Record<string, QuestionGradeResult> = {};

  for (const question of questions) {
    if (question.type === 'short_answer') {
      hasShortAnswer = true;
    }
    const grade = gradePracticeQuestion(
      question,
      answers[question.id] ?? '',
      Boolean(selfChecks[question.id]),
    );
    resultsById[question.id] = grade;
    if (grade.answered) {
      answeredCount += 1;
    }
    earnedPoints += grade.earnedPoints;
    maxPoints += grade.maxPoints;
  }

  const scorePct = maxPoints > 0 ? Math.round((earnedPoints / maxPoints) * 100) : 0;

  return {
    answeredCount,
    totalQuestions: questions.length,
    earnedPoints,
    maxPoints,
    scorePct,
    passed: scorePct >= 70,
    hasShortAnswer,
    resultsById,
  };
}

// ---------- Shared Practice Question Card Component ----------

const QUESTION_TYPE_LABELS: Record<PracticeQuestion['type'], string> = {
  mcq: 'Meerkeuze',
  true_false: 'True / False',
  fill_blank: 'Invulvraag',
  short_answer: 'Open vraag (zelfcheck)',
};

export interface PracticeQuestionItemProps {
  question: PracticeQuestion;
  index: number;
  userAnswer: string;
  selfChecked: boolean;
  submitted: boolean;
  grade?: QuestionGradeResult;
  onAnswerChange: (value: string) => void;
  onSelfCheckChange: (checked: boolean) => void;
}

export function PracticeQuestionItem({
  question,
  index,
  userAnswer,
  selfChecked,
  submitted,
  grade,
  onAnswerChange,
  onSelfCheckChange,
}: PracticeQuestionItemProps) {
  const maxPoints = question.points > 0 ? question.points : 1;
  const isCorrect = Boolean(submitted && grade?.correct);
  const isWrong = Boolean(submitted && !grade?.correct);

  const borderClasses = submitted
    ? isCorrect
      ? 'border-emerald-300 bg-emerald-50/40'
      : question.type === 'short_answer' && grade?.answered && !selfChecked
        ? 'border-amber-300 bg-amber-50/40'
        : 'border-rose-300 bg-rose-50/40'
    : 'border-slate-200 bg-white';

  return (
    <div className={`rounded-xl border p-4 transition-colors ${borderClasses}`}>
      {/* Header row */}
      <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex h-6 min-w-6 items-center justify-center rounded-full bg-slate-900 px-2 text-xs font-bold text-white">
            {index + 1}
          </span>
          <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-600">
            {QUESTION_TYPE_LABELS[question.type]}
          </span>
          {question.section_label ? (
            <span className="rounded-full bg-blue-50 px-2.5 py-0.5 text-xs font-medium text-blue-700">
              {question.section_label}
            </span>
          ) : null}
        </div>
        <div className="flex items-center gap-2 text-xs font-medium text-slate-500">
          <span>
            {maxPoints} {maxPoints === 1 ? 'punt' : 'punten'}
          </span>
          {submitted && grade ? (
            isCorrect ? (
              <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2 py-0.5 font-semibold text-emerald-800">
                <CheckCircle2 className="h-3.5 w-3.5" />
                Goed ({grade.earnedPoints}/{grade.maxPoints})
              </span>
            ) : question.type === 'short_answer' && grade.answered ? (
              <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2 py-0.5 font-semibold text-amber-800">
                <HelpCircle className="h-3.5 w-3.5" />
                Zelfcheck ({grade.earnedPoints}/{grade.maxPoints})
              </span>
            ) : (
              <span className="inline-flex items-center gap-1 rounded-full bg-rose-100 px-2 py-0.5 font-semibold text-rose-800">
                <XCircle className="h-3.5 w-3.5" />
                {grade.answered ? 'Niet juist' : 'Niet ingevuld'} (0/{grade.maxPoints})
              </span>
            )
          ) : null}
        </div>
      </div>

      {/* Prompt */}
      <p className="mb-3 text-sm font-medium leading-relaxed text-slate-900">
        {question.prompt}
      </p>

      {/* Interactive control by type */}
      {question.type === 'mcq' ? (
        <div
          role="radiogroup"
          aria-label={`Vraag ${index + 1}`}
          className="space-y-2"
        >
          {(question.options ?? []).map((option, optIdx) => {
            const optionLetter = extractMcqLetter(option);
            const value =
              optionLetter.length === 1
                ? optionLetter
                : String.fromCharCode(65 + optIdx);
            const selected = userAnswer === value;
            const correctOption =
              submitted && value === extractMcqLetter(question.answer);
            const wrongSelected = submitted && selected && !correctOption;

            let optionClasses =
              'border-slate-200 bg-white hover:border-slate-300 hover:bg-slate-50';
            if (correctOption) {
              optionClasses = 'border-emerald-400 bg-emerald-50 text-emerald-950';
            } else if (wrongSelected) {
              optionClasses = 'border-rose-400 bg-rose-50 text-rose-950';
            } else if (selected) {
              optionClasses = 'border-slate-900 bg-slate-50 ring-1 ring-slate-900';
            }

            return (
              <label
                key={`${question.id}-opt-${optIdx}`}
                className={`flex items-start gap-3 rounded-lg border px-3.5 py-2.5 text-sm transition-colors ${
                  submitted ? 'cursor-default' : 'cursor-pointer'
                } ${optionClasses}`}
              >
                <input
                  type="radio"
                  name={`quiz-q-${question.id}`}
                  value={value}
                  checked={selected}
                  disabled={submitted}
                  onChange={() => onAnswerChange(value)}
                  className="mt-0.5 h-4 w-4 shrink-0 accent-slate-900"
                />
                <span className="leading-snug">{option}</span>
              </label>
            );
          })}
        </div>
      ) : null}

      {question.type === 'true_false' ? (
        <div
          role="radiogroup"
          aria-label={`Vraag ${index + 1}`}
          className="flex flex-wrap gap-3"
        >
          {(question.options && question.options.length > 0
            ? question.options
            : ['True', 'False']
          ).map((option) => {
            const selected =
              normalizeAnswerText(userAnswer) === normalizeAnswerText(option);
            const correctOption =
              submitted &&
              normalizeAnswerText(option) === normalizeAnswerText(question.answer);
            const wrongSelected = submitted && selected && !correctOption;

            let optionClasses =
              'border-slate-200 bg-white hover:border-slate-300 hover:bg-slate-50';
            if (correctOption) {
              optionClasses = 'border-emerald-400 bg-emerald-50 text-emerald-950';
            } else if (wrongSelected) {
              optionClasses = 'border-rose-400 bg-rose-50 text-rose-950';
            } else if (selected) {
              optionClasses = 'border-slate-900 bg-slate-50 ring-1 ring-slate-900';
            }

            return (
              <label
                key={`${question.id}-tf-${option}`}
                className={`inline-flex min-w-28 items-center gap-2.5 rounded-lg border px-4 py-2 text-sm font-medium transition-colors ${
                  submitted ? 'cursor-default' : 'cursor-pointer'
                } ${optionClasses}`}
              >
                <input
                  type="radio"
                  name={`quiz-q-${question.id}`}
                  value={option}
                  checked={selected}
                  disabled={submitted}
                  onChange={() => onAnswerChange(option)}
                  className="h-4 w-4 accent-slate-900"
                />
                <span>{option}</span>
              </label>
            );
          })}
        </div>
      ) : null}

      {question.type === 'fill_blank' ? (
        <div>
          <input
            type="text"
            value={userAnswer}
            disabled={submitted}
            onChange={(e) => onAnswerChange(e.target.value)}
            placeholder="Typ het ontbrekende woord of de uitdrukking..."
            aria-label={`Antwoord voor vraag ${index + 1}`}
            className="w-full max-w-md rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-slate-900 focus:outline-none focus:ring-2 focus:ring-slate-900/15 disabled:bg-slate-50 disabled:text-slate-700"
          />
        </div>
      ) : null}

      {question.type === 'short_answer' ? (
        <div className="space-y-3">
          <textarea
            rows={3}
            value={userAnswer}
            disabled={submitted}
            onChange={(e) => onAnswerChange(e.target.value)}
            placeholder="Schrijf je korte antwoord in het Engels..."
            aria-label={`Antwoord voor vraag ${index + 1}`}
            className="w-full rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-slate-900 focus:outline-none focus:ring-2 focus:ring-slate-900/15 disabled:bg-slate-50 disabled:text-slate-700"
          />
          {submitted ? (
            <div className="rounded-lg border border-indigo-200 bg-indigo-50/70 p-3">
              <p className="text-xs font-semibold uppercase tracking-wide text-indigo-800">
                Modelantwoord
              </p>
              <p className="mt-1 text-sm font-medium text-indigo-950">
                {question.answer}
              </p>
              {grade?.answered ? (
                <label className="mt-2.5 flex cursor-pointer items-center gap-2.5 text-sm font-medium text-indigo-950">
                  <input
                    type="checkbox"
                    checked={selfChecked}
                    onChange={(e) => onSelfCheckChange(e.target.checked)}
                    className="h-4 w-4 rounded accent-emerald-600"
                  />
                  <span>Mijn antwoord komt overeen met het modelantwoord</span>
                </label>
              ) : (
                <p className="mt-2 text-xs text-indigo-800">
                  Je hebt geen antwoord ingevuld; probeer de vraag opnieuw om de
                  zelfcheck te gebruiken.
                </p>
              )}
            </div>
          ) : null}
        </div>
      ) : null}

      {/* Post-submit feedback & explanation */}
      {submitted ? (
        <div className="mt-3 rounded-lg border border-slate-200/80 bg-white/90 px-3.5 py-2.5 text-xs sm:text-sm">
          {isWrong && question.type !== 'short_answer' ? (
            <p className="mb-1 font-semibold text-slate-900">
              Juiste antwoord:{' '}
              <span className="text-emerald-700">{question.answer}</span>
              {question.accepted_answers && question.accepted_answers.length > 0 ? (
                <span className="font-normal text-slate-600">
                  {' '}
                  (ook goed: {question.accepted_answers.join(', ')})
                </span>
              ) : null}
            </p>
          ) : null}
          {question.explanation ? (
            <p className="leading-relaxed text-slate-700">
              <span className="font-semibold text-slate-800">Uitleg: </span>
              {question.explanation}
            </p>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

// ---------- QuizzesTab Implementation ----------

type QuizCategory = 'grammar' | 'vocabulary' | 'reading' | 'collocations';

interface NormalizedQuizSet {
  id: string;
  quizKey: string;
  category: QuizCategory;
  badge: string;
  title: string;
  subtitle?: string;
  questions: PracticeQuestion[];
  // Optional context cards rendered above questions
  grammarUnit?: GrammarUnit;
  isGrammarDeepening?: boolean;
  isGrammarEnrichment?: boolean;
  readingSection?: {
    unitNumber: number;
    theme: string;
    canDoGoal: string;
    title: string;
    sourceType: string;
    text: string;
  };
  collocationReference?: CollocationItem[];
}

export interface QuizzesTabProps {
  levelData: SelfStudyLevelData;
  accentColor: string;
  accentBg: string;
  progress: SelfStudyProgressState;
  onRecordQuizResult: (quizKey: string, scorePct: number) => void;
}

export function QuizzesTab({
  levelData,
  accentColor,
  accentBg,
  progress,
  onRecordQuizResult,
}: QuizzesTabProps) {
  const hasCollocations = levelData.collocation_modules.length > 0;

  const quizzesByCategory = useMemo(() => {
    const grammar: NormalizedQuizSet[] = [];
    const vocabulary: NormalizedQuizSet[] = [];
    const reading: NormalizedQuizSet[] = [];
    const collocations: NormalizedQuizSet[] = [];

    // 1. Grammar units + optional deepening_exercises + optional grammar_enrichment_units
    for (const unit of levelData.grammar_units) {
      if (unit.exercises.length > 0) {
        grammar.push({
          id: `grammar:${unit.id}`,
          quizKey: `${levelData.level_id}:grammar:${unit.id}`,
          category: 'grammar',
          badge: unit.part,
          title: unit.topic,
          subtitle: `${unit.exercises.length} oefenvragen`,
          questions: unit.exercises,
          grammarUnit: unit,
        });
      }
      if (unit.deepening_exercises && unit.deepening_exercises.length > 0) {
        grammar.push({
          id: `grammar_deep:${unit.id}`,
          quizKey: `${levelData.level_id}:grammar_deep:${unit.id}`,
          category: 'grammar',
          badge: `${unit.part} · Verdieping`,
          title: `${unit.topic} — Verdieping`,
          subtitle: `${unit.deepening_exercises.length} verdiepingsvragen`,
          questions: unit.deepening_exercises,
          grammarUnit: unit,
          isGrammarDeepening: true,
        });
      }
    }

    for (const enrichUnit of levelData.grammar_enrichment_units ?? []) {
      if (enrichUnit.exercises.length > 0) {
        grammar.push({
          id: `grammar_enrich:${enrichUnit.id}`,
          quizKey: `${levelData.level_id}:grammar_enrich:${enrichUnit.id}`,
          category: 'grammar',
          badge: `${enrichUnit.part} · Enrichment`,
          title: enrichUnit.topic,
          subtitle: `${enrichUnit.exercises.length} verdiepingsvragen`,
          questions: enrichUnit.exercises,
          grammarUnit: enrichUnit,
          isGrammarEnrichment: true,
        });
      }
      if (
        enrichUnit.deepening_exercises &&
        enrichUnit.deepening_exercises.length > 0
      ) {
        grammar.push({
          id: `grammar_enrich_deep:${enrichUnit.id}`,
          quizKey: `${levelData.level_id}:grammar_enrich_deep:${enrichUnit.id}`,
          category: 'grammar',
          badge: `${enrichUnit.part} · Extra`,
          title: `${enrichUnit.topic} — Extra`,
          subtitle: `${enrichUnit.deepening_exercises.length} vragen`,
          questions: enrichUnit.deepening_exercises,
          grammarUnit: enrichUnit,
          isGrammarDeepening: true,
          isGrammarEnrichment: true,
        });
      }
    }

    // 2. Vocabulary unit exercises
    for (const unit of levelData.vocabulary_units) {
      if (unit.exercises.length > 0) {
        vocabulary.push({
          id: `vocab:${unit.id}`,
          quizKey: `${levelData.level_id}:vocab:${unit.id}`,
          category: 'vocabulary',
          badge: `${unit.part} · Unit ${unit.unit_number}`,
          title: unit.theme,
          subtitle: `${unit.words.length} woorden · ${unit.exercises.length} vragen`,
          questions: unit.exercises,
        });
      }
    }

    // 3. ERK Reading exercises
    for (const unit of levelData.erk_units) {
      if (unit.reading.questions.length > 0) {
        reading.push({
          id: `reading:${unit.id}`,
          quizKey: `${levelData.level_id}:erk_reading:${unit.id}`,
          category: 'reading',
          badge: `Unit ${unit.unit_number}`,
          title: unit.reading.title,
          subtitle: `${unit.theme} · ${unit.reading.questions.length} vragen`,
          questions: unit.reading.questions,
          readingSection: {
            unitNumber: unit.unit_number,
            theme: unit.theme,
            canDoGoal: unit.can_do_goal,
            title: unit.reading.title,
            sourceType: unit.reading.source_type,
            text: unit.reading.text,
          },
        });
      }
    }

    // 4. Collocations exercises (auto-populated when collocation_modules exist, e.g., C1)
    for (const mod of levelData.collocation_modules) {
      for (const lesson of mod.lessons) {
        if (lesson.exercises.length > 0) {
          collocations.push({
            id: `colloc:${mod.id}:l${lesson.lesson_number}`,
            quizKey: `${levelData.level_id}:colloc:${mod.id}:l${lesson.lesson_number}`,
            category: 'collocations',
            badge: `${mod.track} · Les ${lesson.lesson_number}`,
            title: lesson.title,
            subtitle: `${lesson.collocations.length} collocations · ${lesson.exercises.length} vragen`,
            questions: lesson.exercises,
            collocationReference: lesson.collocations,
          });
        }
      }
    }

    return { grammar, vocabulary, reading, collocations };
  }, [levelData]);

  const categories = useMemo(() => {
    const base: Array<{ id: QuizCategory; label: string; count: number }> = [
      { id: 'grammar', label: 'Grammatica', count: quizzesByCategory.grammar.length },
      {
        id: 'vocabulary',
        label: 'Vocabulaire',
        count: quizzesByCategory.vocabulary.length,
      },
      { id: 'reading', label: 'ERK Lezen', count: quizzesByCategory.reading.length },
    ];
    if (hasCollocations) {
      base.push({
        id: 'collocations',
        label: 'Collocations',
        count: quizzesByCategory.collocations.length,
      });
    }
    return base;
  }, [hasCollocations, quizzesByCategory]);

  const initialCategory: QuizCategory =
    quizzesByCategory.grammar.length > 0
      ? 'grammar'
      : quizzesByCategory.vocabulary.length > 0
        ? 'vocabulary'
        : quizzesByCategory.reading.length > 0
          ? 'reading'
          : quizzesByCategory.collocations.length > 0
            ? 'collocations'
            : 'grammar';

  const [activeCategory, setActiveCategory] = useState<QuizCategory>(initialCategory);
  const currentList = quizzesByCategory[activeCategory];

  const [selectedQuizId, setSelectedQuizId] = useState<string>(
    () => quizzesByCategory[initialCategory][0]?.id ?? '',
  );
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [selfChecks, setSelfChecks] = useState<Record<string, boolean>>({});
  const [submitted, setSubmitted] = useState(false);
  const [emptyWarning, setEmptyWarning] = useState(false);
  const [retryQuestionIds, setRetryQuestionIds] = useState<string[] | null>(null);
  const [showTheory, setShowTheory] = useState(true);
  const [showReadingList, setShowReadingList] = useState(false);

  const activeQuiz = useMemo(
    () => currentList.find((q) => q.id === selectedQuizId) ?? currentList[0] ?? null,
    [currentList, selectedQuizId],
  );

  const displayedQuestions = useMemo(() => {
    if (!activeQuiz) {
      return [];
    }
    if (!retryQuestionIds) {
      return activeQuiz.questions;
    }
    const idSet = new Set(retryQuestionIds);
    return activeQuiz.questions.filter((q) => idSet.has(q.id));
  }, [activeQuiz, retryQuestionIds]);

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

  const resetAttemptState = () => {
    setAnswers({});
    setSelfChecks({});
    setSubmitted(false);
    setEmptyWarning(false);
    setRetryQuestionIds(null);
  };

  const handleSelectCategory = (category: QuizCategory) => {
    setActiveCategory(category);
    const first = quizzesByCategory[category][0];
    setSelectedQuizId(first?.id ?? '');
    resetAttemptState();
  };

  const handleSelectQuiz = (quizId: string) => {
    setSelectedQuizId(quizId);
    resetAttemptState();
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
    if (submitted && activeQuiz) {
      const updated = computeQuizScore(displayedQuestions, answers, nextSelfChecks);
      onRecordQuizResult(activeQuiz.quizKey, updated.scorePct);
    }
  };

  const handleSubmit = () => {
    if (!activeQuiz) {
      return;
    }
    if (scoreSummary.answeredCount === 0) {
      setEmptyWarning(true);
      return;
    }
    setEmptyWarning(false);
    setSubmitted(true);
    onRecordQuizResult(activeQuiz.quizKey, scoreSummary.scorePct);
  };

  const handleRetryAll = () => {
    resetAttemptState();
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
    setEmptyWarning(false);
  };

  const savedQuizProgress = activeQuiz ? progress.quizResults[activeQuiz.quizKey] : undefined;

  return (
    <div className="space-y-6">
      {/* Category Switcher */}
      <div className="flex flex-wrap items-center gap-2">
        {categories.map((cat) => {
          const isActive = activeCategory === cat.id;
          return (
            <button
              key={cat.id}
              type="button"
              onClick={() => handleSelectCategory(cat.id)}
              aria-pressed={isActive}
              className={`inline-flex items-center gap-2 rounded-lg border px-3.5 py-2 text-sm font-semibold transition-all ${
                isActive
                  ? 'shadow-xs'
                  : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50'
              }`}
              style={
                isActive
                  ? {
                      borderColor: accentColor,
                      backgroundColor: accentBg,
                      color: accentColor,
                    }
                  : undefined
              }
            >
              <span>{cat.label}</span>
              <span
                className={`rounded-full px-2 py-0.5 text-xs ${
                  isActive
                    ? 'bg-white/80 font-bold'
                    : 'bg-slate-100 font-medium text-slate-600'
                }`}
              >
                {cat.count}
              </span>
            </button>
          );
        })}
      </div>

      {/* Main 2-column layout: Quiz list + Active quiz workspace */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Quiz Picker */}
        <aside className="lg:col-span-4">
          <div className="rounded-xl border border-slate-200 bg-white p-3 shadow-xs">
            <h3 className="mb-2 px-1 text-xs font-bold uppercase tracking-wider text-slate-500">
              Kies een onderdeel ({currentList.length})
            </h3>
            {currentList.length === 0 ? (
              <p className="px-2 py-4 text-sm text-slate-500">
                Geen oefenquizzen beschikbaar in deze categorie.
              </p>
            ) : (
              <div className="max-h-[34rem] space-y-1.5 overflow-y-auto pr-1">
                {currentList.map((quiz) => {
                  const isSelected = activeQuiz?.id === quiz.id;
                  const result = progress.quizResults[quiz.quizKey];

                  return (
                    <button
                      key={quiz.id}
                      type="button"
                      onClick={() => handleSelectQuiz(quiz.id)}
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
                          {quiz.badge}
                        </span>
                        {result ? (
                          <span
                            className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-bold ${
                              result.passed
                                ? isSelected
                                  ? 'bg-emerald-400/25 text-emerald-100'
                                  : 'bg-emerald-100 text-emerald-800'
                                : isSelected
                                  ? 'bg-amber-400/25 text-amber-100'
                                  : 'bg-amber-100 text-amber-800'
                            }`}
                          >
                            {result.bestScorePct}%{result.passed ? ' ✓' : ''}
                          </span>
                        ) : null}
                      </div>
                      <p className="mt-1 text-sm font-semibold leading-snug">
                        {quiz.title}
                      </p>
                      {quiz.subtitle ? (
                        <p
                          className={`mt-0.5 text-xs ${
                            isSelected ? 'text-slate-300' : 'text-slate-500'
                          }`}
                        >
                          {quiz.subtitle}
                        </p>
                      ) : null}
                    </button>
                  );
                })}
              </div>
            )}
          </div>
        </aside>

        {/* Active Quiz Workspace */}
        <section className="space-y-5 lg:col-span-8">
          {!activeQuiz ? (
            <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-slate-500">
              Selecteer een quiz aan de linkerkant om te starten.
            </div>
          ) : (
            <>
              {/* Header Card */}
              <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span
                        className="rounded-full px-2.5 py-0.5 text-xs font-semibold"
                        style={{ backgroundColor: accentBg, color: accentColor }}
                      >
                        {activeQuiz.badge}
                      </span>
                      {activeQuiz.isGrammarDeepening ? (
                        <span className="inline-flex items-center gap-1 rounded-full bg-purple-100 px-2.5 py-0.5 text-xs font-semibold text-purple-800">
                          <Sparkles className="h-3 w-3" />
                          Verdieping
                        </span>
                      ) : null}
                    </div>
                    <h3 className="mt-1.5 text-lg font-bold text-slate-900">
                      {activeQuiz.title}
                    </h3>
                    {activeQuiz.subtitle ? (
                      <p className="mt-0.5 text-sm text-slate-500">
                        {activeQuiz.subtitle}
                      </p>
                    ) : null}
                  </div>
                  {savedQuizProgress ? (
                    <div className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-right">
                      <p className="text-[11px] font-medium uppercase tracking-wide text-slate-500">
                        Beste score
                      </p>
                      <p
                        className={`text-base font-bold ${
                          savedQuizProgress.passed
                            ? 'text-emerald-700'
                            : 'text-amber-700'
                        }`}
                      >
                        {savedQuizProgress.bestScorePct}%{' '}
                        <span className="text-xs font-normal text-slate-500">
                          ({savedQuizProgress.attempts}{' '}
                          {savedQuizProgress.attempts === 1 ? 'poging' : 'pogingen'})
                        </span>
                      </p>
                    </div>
                  ) : null}
                </div>
              </div>

              {/* Grammar Theory Box */}
              {activeQuiz.grammarUnit ? (
                <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xs">
                  <button
                    type="button"
                    onClick={() => setShowTheory((prev) => !prev)}
                    aria-expanded={showTheory}
                    className="flex w-full items-center justify-between bg-slate-50 px-5 py-3.5 text-left hover:bg-slate-100/80"
                  >
                    <span className="flex items-center gap-2 text-sm font-bold text-slate-900">
                      <BookOpen className="h-4 w-4 text-slate-600" />
                      Grammatica-uitleg, voorbeelden &amp; veelgemaakte fouten
                    </span>
                    {showTheory ? (
                      <ChevronUp className="h-4 w-4 text-slate-500" />
                    ) : (
                      <ChevronDown className="h-4 w-4 text-slate-500" />
                    )}
                  </button>

                  {showTheory ? (
                    <div className="space-y-5 border-t border-slate-200 p-5">
                      {/* English Explanation */}
                      <div>
                        {renderSafeMarkdown(
                          activeQuiz.grammarUnit.explanation_en_md,
                          `gram-en-${activeQuiz.grammarUnit.id}`,
                        )}
                      </div>

                      {/* Optional Dutch Grammar Support (A2/B1) */}
                      {activeQuiz.grammarUnit.explanation_nl_md ? (
                        <div className="rounded-xl border border-blue-200 bg-blue-50/70 p-4">
                          <h4 className="mb-2 text-xs font-bold uppercase tracking-wider text-blue-900">
                            Nederlandse grammatica-ondersteuning
                          </h4>
                          {renderSafeMarkdown(
                            activeQuiz.grammarUnit.explanation_nl_md,
                            `gram-nl-${activeQuiz.grammarUnit.id}`,
                          )}
                        </div>
                      ) : null}

                      {/* Examples */}
                      {activeQuiz.grammarUnit.examples.length > 0 ? (
                        <div>
                          <h4 className="mb-2 text-xs font-bold uppercase tracking-wider text-slate-500">
                            Voorbeeldzinnen
                          </h4>
                          <ul className="space-y-1.5 rounded-lg border border-slate-200 bg-slate-50/70 p-3.5 text-sm text-slate-800">
                            {activeQuiz.grammarUnit.examples.map((ex, idx) => (
                              <li key={`ex-${idx}`} className="flex items-start gap-2">
                                <span
                                  className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full"
                                  style={{ backgroundColor: accentColor }}
                                />
                                <span className="italic">{ex}</span>
                              </li>
                            ))}
                          </ul>
                        </div>
                      ) : null}

                      {/* Common Mistakes Table */}
                      {activeQuiz.grammarUnit.common_mistakes.length > 0 ? (
                        <div>
                          <h4 className="mb-2 text-xs font-bold uppercase tracking-wider text-slate-500">
                            Veelgemaakte fouten (Fout → Goed)
                          </h4>
                          <div className="overflow-x-auto rounded-lg border border-slate-200">
                            <table className="min-w-full divide-y divide-slate-200 text-left text-xs sm:text-sm">
                              <thead className="bg-slate-50">
                                <tr>
                                  <th className="px-3 py-2 font-semibold text-rose-700">
                                    Fout (×)
                                  </th>
                                  <th className="px-3 py-2 font-semibold text-emerald-700">
                                    Goed (✓)
                                  </th>
                                  <th className="px-3 py-2 font-semibold text-slate-700">
                                    Uitleg
                                  </th>
                                </tr>
                              </thead>
                              <tbody className="divide-y divide-slate-100 bg-white">
                                {activeQuiz.grammarUnit.common_mistakes.map(
                                  (mistake, mIdx) => (
                                    <tr key={`cm-${mIdx}`}>
                                      <td className="px-3 py-2 text-rose-800 line-through decoration-rose-400">
                                        {mistake.wrong}
                                      </td>
                                      <td className="px-3 py-2 font-medium text-emerald-800">
                                        {mistake.right}
                                      </td>
                                      <td className="px-3 py-2 text-slate-600">
                                        {mistake.why}
                                      </td>
                                    </tr>
                                  ),
                                )}
                              </tbody>
                            </table>
                          </div>
                        </div>
                      ) : null}
                    </div>
                  ) : null}
                </div>
              ) : null}

              {/* ERK Reading Passage Card */}
              {activeQuiz.readingSection ? (
                <article className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
                  <div className="mb-3 flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
                    <div>
                      <span className="inline-flex items-center gap-1.5 rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-semibold text-slate-700">
                        <BookMarked className="h-3.5 w-3.5" />
                        {activeQuiz.readingSection.sourceType}
                      </span>
                      <h4 className="mt-1.5 text-base font-bold text-slate-900">
                        {activeQuiz.readingSection.title}
                      </h4>
                    </div>
                  </div>
                  <p className="mb-4 rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-600">
                    <span className="font-semibold text-slate-700">ERK-leerdoel: </span>
                    {activeQuiz.readingSection.canDoGoal}
                  </p>
                  <div className="space-y-3 text-sm leading-7 text-slate-800">
                    {activeQuiz.readingSection.text
                      .split(/\n{2,}/)
                      .filter((p) => p.trim().length > 0)
                      .map((paragraph, pIdx) => (
                        <p key={`read-p-${pIdx}`}>{paragraph.trim()}</p>
                      ))}
                  </div>
                </article>
              ) : null}

              {/* Optional Collocations Reference Box */}
              {activeQuiz.collocationReference &&
              activeQuiz.collocationReference.length > 0 ? (
                <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
                  <h4 className="mb-2.5 flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-slate-500">
                    <Layers className="h-3.5 w-3.5" />
                    Collocations in deze les ({activeQuiz.collocationReference.length})
                  </h4>
                  <div className="flex flex-wrap gap-2">
                    {activeQuiz.collocationReference.map((col, cIdx) => (
                      <span
                        key={`col-chip-${cIdx}`}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs"
                      >
                        <span className="font-semibold text-slate-900">
                          {col.phrase}
                        </span>
                        <span className="text-slate-500">({col.category})</span>
                      </span>
                    ))}
                  </div>
                </div>
              ) : null}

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
                    Toon volledige quiz
                  </button>
                </div>
              ) : null}

              {/* Question List */}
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

              {/* Inline Empty Warning */}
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

              {/* Post-Submit Score Summary Banner */}
              {submitted ? (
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
                        Quizresultaat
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
                      Let op: bij open vragen kun je hierboven het modelantwoord
                      vergelijken en het zelfcheck-vakje aanvinken — je score wordt
                      direct bijgewerkt.
                    </p>
                  ) : null}
                </div>
              ) : null}

              {/* Action Bar */}
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
                <span className="text-xs font-medium text-slate-500">
                  Beantwoord: {scoreSummary.answeredCount} /{' '}
                  {scoreSummary.totalQuestions}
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
                    {submitted ? 'Nagekeken' : 'Antwoorden nakijken'}
                  </button>
                </div>
              </div>
            </>
          )}
        </section>
      </div>

      {/* Collapsible Recommended Reading List Reference Drawer */}
      {levelData.reading_list.length > 0 ? (
        <ReadingListCard
          items={levelData.reading_list}
          levelCode={levelData.cefr_code}
          isOpen={showReadingList}
          onToggle={() => setShowReadingList((prev) => !prev)}
        />
      ) : null}
    </div>
  );
}

interface ReadingListCardProps {
  items: ReadingListItem[];
  levelCode: string;
  isOpen: boolean;
  onToggle: () => void;
}

function ReadingListCard({
  items,
  levelCode,
  isOpen,
  onToggle,
}: ReadingListCardProps) {
  return (
    <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xs">
      <button
        type="button"
        onClick={onToggle}
        aria-expanded={isOpen}
        className="flex w-full items-center justify-between px-5 py-3.5 text-left hover:bg-slate-50"
      >
        <span className="flex items-center gap-2.5 text-sm font-bold text-slate-900">
          <Library className="h-4 w-4 text-slate-600" />
          Aanbevolen leeslijst ({levelCode} — {items.length} titels)
        </span>
        {isOpen ? (
          <ChevronUp className="h-4 w-4 text-slate-500" />
        ) : (
          <ChevronDown className="h-4 w-4 text-slate-500" />
        )}
      </button>

      {isOpen ? (
        <div className="border-t border-slate-200 p-5">
          <p className="mb-4 text-xs text-slate-600">
            Vrije boekkeuze voor het taalportfolio op {levelCode}-niveau. Titels met{' '}
            <span className="font-semibold text-emerald-700">
              [Publiek domein EU]
            </span>{' '}
            zijn gratis en rechtenvrij digitaal te vinden.
          </p>
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            {items.map((book, idx) => (
              <div
                key={`book-${idx}`}
                className="rounded-lg border border-slate-200 bg-slate-50/60 p-3.5"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <h4 className="text-sm font-bold text-slate-900">{book.title}</h4>
                    <p className="text-xs text-slate-600">
                      {book.author} · {book.genre} · ca. {book.approx_pages} pag.
                    </p>
                  </div>
                  {book.public_domain_eu ? (
                    <span className="shrink-0 rounded-full bg-emerald-100 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-800">
                      [Publiek domein EU]
                    </span>
                  ) : (
                    <span className="shrink-0 rounded-full bg-slate-200/80 px-2.5 py-0.5 text-[11px] font-medium text-slate-700">
                      Bibliotheek / eigen exemplaar
                    </span>
                  )}
                </div>
                <p className="mt-2 text-xs leading-relaxed text-slate-600">
                  {book.availability_note}
                </p>
              </div>
            ))}
          </div>
        </div>
      ) : null}
    </div>
  );
}

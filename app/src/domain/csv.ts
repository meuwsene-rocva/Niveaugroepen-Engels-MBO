// RFC 4180 quote-aware CSV importer & Dutch-Excel BOM (;)-delimited CSV exporter.

import { getLevelMeta } from '../data/loader';
import type { CefrCode, CurriculumMeta, PlacementTrackId, SkillId } from '../types/data';
import type {
  PlacementStudentRecord,
  PortfolioStudentRecord,
  SkillScores,
} from '../types/state';
import {
  calculatePlacement,
  formatThresholdSafeNumber,
  getEffectivePlacementLevel,
  SKILL_LABELS_NL,
} from './placement';
import { evaluateProgression } from './portfolio';

export const UTF8_BOM = '\uFEFF';

export interface CsvError {
  lineNumber: number;
  message: string;
  rawLine?: string;
}

export interface CsvParseResult {
  rows: PlacementStudentRecord[];
  errors: CsvError[];
  delimiter: ';' | ',';
  totalDataRows: number;
}

type CanonicalColumn =
  | 'name'
  | 'studentNumber'
  | 'group'
  | 'track'
  | 'reading'
  | 'listening'
  | 'writing'
  | 'speaking'
  | 'overrideLevel'
  | 'overrideNote';

const HEADER_ALIASES: Record<CanonicalColumn, readonly string[]> = {
  name: ['naam', 'name', 'student', 'studentnaam', 'leerling', 'volledige_naam', 'full_name'],
  studentNumber: ['studentnummer', 'student_number', 'studentnr', 'nummer', 'id', 'student_id'],
  group: ['klas', 'groep', 'group', 'cohort', 'class'],
  track: ['track', 'route', 'spoor', 'niveaumeting_track'],
  reading: ['lezen', 'reading', 'r', 'lezen_%', 'reading_%', 'lezen_pct', 'reading_pct', 'lezen_(%)'],
  listening: [
    'luisteren',
    'listening',
    'l',
    'luisteren_%',
    'listening_%',
    'luisteren_pct',
    'listening_pct',
    'luisteren_(%)',
  ],
  writing: [
    'schrijven',
    'writing',
    'w',
    'schrijven_%',
    'writing_%',
    'schrijven_pct',
    'writing_pct',
    'schrijven_(%)',
  ],
  speaking: [
    'spreken',
    'speaking',
    's',
    'spreken_%',
    'speaking_%',
    'spreken_pct',
    'speaking_pct',
    'spreken_(%)',
  ],
  overrideLevel: [
    'override',
    'handmatig',
    'override_level',
    'geplaatst_niveau',
    'handmatige_aanpassing',
    'handmatig_niveau',
    'aangepast_niveau',
  ],
  overrideNote: ['notitie', 'opmerking', 'override_note', 'note', 'toelichting', 'motivatie'],
};

const STRICT_NUMBER_RE = /^[+-]?\d+(?:\.\d+)?$/;

function normalizeHeader(rawHeader: string): string {
  return rawHeader.trim().toLowerCase().replace(/[\s-]+/g, '_');
}

function detectDelimiter(headerLine: string): ';' | ',' {
  let inQuotes = false;
  let semicolonCount = 0;
  let commaCount = 0;

  for (let i = 0; i < headerLine.length; i += 1) {
    const ch = headerLine[i];
    if (ch === '"') {
      if (inQuotes && headerLine[i + 1] === '"') {
        i += 1;
      } else {
        inQuotes = !inQuotes;
      }
    } else if (!inQuotes) {
      if (ch === ';') {
        semicolonCount += 1;
      } else if (ch === ',') {
        commaCount += 1;
      }
    }
  }

  if (semicolonCount > commaCount) {
    return ';';
  }
  if (commaCount > semicolonCount) {
    return ',';
  }
  return ';';
}

interface ParsedLogicalRow {
  lineNumber: number;
  fields: string[];
  rawLine: string;
}

function parseRfc4180Rows(normalizedText: string, delimiter: ';' | ','): ParsedLogicalRow[] {
  const rows: ParsedLogicalRow[] = [];
  let fields: string[] = [];
  let currentField = '';
  let inQuotes = false;
  let lineNumber = 1;
  let rowStartLine = 1;
  let rawStartIdx = 0;

  const pushRow = (endIdx: number): void => {
    fields.push(currentField);
    const rawLine = normalizedText.slice(rawStartIdx, endIdx);
    rows.push({ lineNumber: rowStartLine, fields, rawLine });
    fields = [];
    currentField = '';
  };

  for (let i = 0; i < normalizedText.length; i += 1) {
    const ch = normalizedText[i];

    if (inQuotes) {
      if (ch === '"') {
        if (normalizedText[i + 1] === '"') {
          currentField += '"';
          i += 1;
        } else {
          inQuotes = false;
        }
      } else {
        if (ch === '\n') {
          lineNumber += 1;
        }
        currentField += ch;
      }
      continue;
    }

    if (ch === '"' && currentField.length === 0) {
      inQuotes = true;
    } else if (ch === delimiter) {
      fields.push(currentField);
      currentField = '';
    } else if (ch === '\n') {
      pushRow(i);
      lineNumber += 1;
      rowStartLine = lineNumber;
      rawStartIdx = i + 1;
    } else {
      currentField += ch;
    }
  }

  if (currentField.length > 0 || fields.length > 0) {
    pushRow(normalizedText.length);
  }

  return rows;
}

function parseTrackValue(rawValue: string): PlacementTrackId | null {
  const cleaned = rawValue.trim().toLowerCase().replace(/\s+/g, ' ');
  if (
    cleaned === 'regulier_b1' ||
    cleaned === 'regulier' ||
    cleaned === 'b1' ||
    cleaned === 'track regulier' ||
    cleaned === 'regulier b1' ||
    cleaned === 'track regulier (meting op b1)' ||
    cleaned === 'regulier (b1)'
  ) {
    return 'regulier_b1';
  }
  if (
    cleaned === 'hoog_b2' ||
    cleaned === 'hoog' ||
    cleaned === 'tweetalig' ||
    cleaned === 'b2' ||
    cleaned === 'track hoog' ||
    cleaned === 'hoog b2' ||
    cleaned === 'hoog/tweetalig' ||
    cleaned === 'hoog / tweetalig' ||
    cleaned === 'track hoog / tweetalig (meting op b2)' ||
    cleaned === 'hoog (b2)'
  ) {
    return 'hoog_b2';
  }
  return null;
}

function parseOverrideLevel(rawValue: string): CefrCode | null {
  const upper = rawValue.trim().toUpperCase();
  if (upper === 'A2' || upper === 'B1' || upper === 'B2' || upper === 'C1') {
    return upper;
  }
  return null;
}

function parseScoreCell(
  rawCell: string,
  skill: SkillId,
): { value: number | null; error: string | null } {
  const trimmed = rawCell.trim();
  if (trimmed === '') {
    return { value: null, error: null };
  }
  const normalized = trimmed.replace(/%$/, '').replace(/\s+/g, '').replace(',', '.');
  if (!STRICT_NUMBER_RE.test(normalized)) {
    return {
      value: null,
      error: `Ongeldige score voor ${SKILL_LABELS_NL[skill]}: "${trimmed}" (verwacht getal 0–100).`,
    };
  }
  const numeric = Number(normalized);
  if (!Number.isFinite(numeric) || numeric < 0 || numeric > 100) {
    return {
      value: null,
      error: `Score voor ${SKILL_LABELS_NL[skill]} (${trimmed}) valt buiten 0–100%.`,
    };
  }
  return { value: Number(numeric.toFixed(6)), error: null };
}

/**
 * Parses a placement CSV string with auto-detected `;` or `,` delimiter, UTF-8 BOM stripping,
 * Dutch decimal comma normalization (`72,5` -> `72.5`), NL/EN header aliases, and line-numbered errors.
 */
export function parsePlacementCsv(
  raw: string,
  defaultTrackId: PlacementTrackId = 'regulier_b1',
): CsvParseResult {
  const withoutBom = raw.startsWith(UTF8_BOM) ? raw.slice(1) : raw;
  const normalizedText = withoutBom.replace(/\r\n/g, '\n').replace(/\r/g, '\n');

  const firstNonEmptyLine = normalizedText
    .split('\n')
    .find((line) => line.trim().length > 0);

  if (!firstNonEmptyLine) {
    return {
      rows: [],
      errors: [{ lineNumber: 1, message: 'CSV-bestand is leeg.' }],
      delimiter: ';',
      totalDataRows: 0,
    };
  }

  const delimiter = detectDelimiter(firstNonEmptyLine);
  const allRows = parseRfc4180Rows(normalizedText, delimiter).filter((row) =>
    row.fields.some((cell) => cell.trim().length > 0),
  );

  if (allRows.length === 0) {
    return {
      rows: [],
      errors: [{ lineNumber: 1, message: 'CSV-bestand bevat geen bruikbare gegevens.' }],
      delimiter,
      totalDataRows: 0,
    };
  }

  const headerRow = allRows[0];
  const columnMap: Partial<Record<CanonicalColumn, number>> = {};

  headerRow.fields.forEach((rawHeader, index) => {
    const normalized = normalizeHeader(rawHeader);
    for (const [canonical, aliases] of Object.entries(HEADER_ALIASES) as Array<
      [CanonicalColumn, readonly string[]]
    >) {
      if (columnMap[canonical] === undefined && aliases.includes(normalized)) {
        columnMap[canonical] = index;
      }
    }
  });

  if (columnMap.name === undefined) {
    return {
      rows: [],
      errors: [
        {
          lineNumber: headerRow.lineNumber,
          message:
            'Geen kolom voor studentnaam gevonden (verwacht kolomkop zoals "Naam" of "Name").',
          rawLine: headerRow.rawLine,
        },
      ],
      delimiter,
      totalDataRows: Math.max(0, allRows.length - 1),
    };
  }

  const dataRows = allRows.slice(1);
  const parsedRows: PlacementStudentRecord[] = [];
  const errors: CsvError[] = [];
  const now = new Date().toISOString();

  const readCell = (fields: string[], col: CanonicalColumn): string => {
    const idx = columnMap[col];
    if (idx === undefined || idx >= fields.length) {
      return '';
    }
    return fields[idx] ?? '';
  };

  dataRows.forEach((row, index) => {
    const rowErrors: string[] = [];

    const name = readCell(row.fields, 'name').trim();
    if (!name) {
      rowErrors.push('Studentnaam ontbreekt.');
    }

    const rawTrack = readCell(row.fields, 'track').trim();
    let trackId: PlacementTrackId = defaultTrackId;
    if (rawTrack) {
      const parsedTrack = parseTrackValue(rawTrack);
      if (!parsedTrack) {
        rowErrors.push(
          `Ongeldige track "${rawTrack}" (gebruik "regulier_b1" of "hoog_b2").`,
        );
      } else {
        trackId = parsedTrack;
      }
    }

    const scores: SkillScores = {
      reading: null,
      listening: null,
      writing: null,
      speaking: null,
    };

    for (const skill of ['reading', 'listening', 'writing', 'speaking'] as const) {
      const { value, error } = parseScoreCell(readCell(row.fields, skill), skill);
      if (error) {
        rowErrors.push(error);
      } else {
        scores[skill] = value;
      }
    }

    const rawOverride = readCell(row.fields, 'overrideLevel').trim();
    let overrideLevel: CefrCode | null = null;
    if (rawOverride) {
      const parsedOverride = parseOverrideLevel(rawOverride);
      if (!parsedOverride) {
        rowErrors.push(
          `Ongeldig handmatig niveau "${rawOverride}" (gebruik A2, B1, B2 of C1).`,
        );
      } else {
        overrideLevel = parsedOverride;
      }
    }

    if (rowErrors.length > 0) {
      errors.push({
        lineNumber: row.lineNumber,
        message: rowErrors.join(' '),
        rawLine: row.rawLine,
      });
      return;
    }

    const studentNumber = readCell(row.fields, 'studentNumber').trim() || undefined;
    const group = readCell(row.fields, 'group').trim() || undefined;
    const overrideNote = readCell(row.fields, 'overrideNote').trim();

    parsedRows.push({
      id: `plc_csv_${Date.now()}_${index}_${Math.random().toString(36).slice(2, 6)}`,
      name,
      studentNumber,
      group,
      trackId,
      scores,
      overrideLevel,
      overrideNote,
      enrolledPortfolioId: null,
      createdAt: now,
      updatedAt: now,
    });
  });

  return {
    rows: parsedRows,
    errors,
    delimiter,
    totalDataRows: dataRows.length,
  };
}

function sanitizeFormulaPrefix(str: string): string {
  if (/^[=+\-@\t\r]/.test(str)) {
    return `'${str}`;
  }
  return str;
}

export function escapeCsvCell(
  value: string | number | null | undefined,
  delimiter = ';',
): string {
  if (value === null || value === undefined) {
    return '';
  }
  const str = typeof value === 'number' ? formatCsvNumber(value) : sanitizeFormulaPrefix(value);
  if (str.includes(delimiter) || str.includes('"') || str.includes('\n') || str.includes('\r')) {
    return `"${str.replace(/"/g, '""')}"`;
  }
  return str;
}

function formatCsvNumber(value: number | null): string {
  if (value === null || !Number.isFinite(value)) {
    return '';
  }
  return formatThresholdSafeNumber(value, 2);
}

/**
 * Exports placement results as a UTF-8 BOM + semicolon-delimited Dutch Excel CSV.
 */
export function exportPlacementCsv(students: PlacementStudentRecord[]): string {
  const headers = [
    'Naam',
    'Studentnummer',
    'Klas',
    'Track',
    'Lezen (%)',
    'Luisteren (%)',
    'Schrijven (%)',
    'Spreken (%)',
    'Gemiddelde (%)',
    'Adviesniveau',
    'Handmatige aanpassing',
    'Geplaatst niveau',
    'Waarschuwingen',
    'Toelichting',
  ];

  const lines = [headers.map((h) => escapeCsvCell(h)).join(';')];

  for (const student of students) {
    const result = calculatePlacement(student.trackId, student.scores);
    const effective = getEffectivePlacementLevel(student);
    const row = [
      student.name,
      student.studentNumber ?? '',
      student.group ?? '',
      student.trackId,
      student.scores.reading,
      student.scores.listening,
      student.scores.writing,
      student.scores.speaking,
      result.average,
      result.recommendedLevel ?? `Incompleet (${result.enteredCount}/4)`,
      student.overrideLevel ?? '',
      effective ?? '',
      result.warningMessages.join(' | '),
      student.overrideNote,
    ];
    lines.push(row.map((cell) => escapeCsvCell(cell)).join(';'));
  }

  return `${UTF8_BOM}${lines.join('\r\n')}\r\n`;
}

/**
 * Exports all portfolio students as a UTF-8 BOM + semicolon-delimited SLB overview CSV.
 */
export function exportPortfolioSlbCsv(
  students: PortfolioStudentRecord[],
  curriculum: CurriculumMeta,
): string {
  const headers = [
    'Naam',
    'Studentnummer',
    'Klas',
    'Niveau',
    'Niveaunaam',
    'Weken op niveau',
    '10-wekeneis',
    'Portfolio behaald',
    'Portfolio totaal',
    'Portfolio (%)',
    'Toelaatbaar eindtoets',
    'Eindtoets Lezen (%)',
    'Eindtoets Luisteren (%)',
    'Eindtoets Schrijven (%)',
    'Eindtoets Spreken (%)',
    'Eindtoets Gemiddelde (%)',
    'Eindtoets resultaat',
    'Klaar voor doorstroom',
    'Volgend niveau',
    'Blokkades / Actiepunten',
  ];

  const lines = [headers.map((h) => escapeCsvCell(h)).join(';')];

  for (const student of students) {
    const levelMeta = getLevelMeta(student.levelId, curriculum);
    const progression = evaluateProgression(student, levelMeta, curriculum.rules);
    const row = [
      student.name,
      student.studentNumber ?? '',
      student.group ?? '',
      levelMeta.code,
      levelMeta.name,
      student.weeksOnLevel,
      progression.weeksRequirementMet ? 'Voldaan' : 'Nog niet voldaan',
      progression.passedItemsCount,
      progression.totalItemsCount,
      progression.portfolioCompletionPct,
      progression.finalExamEligible ? 'Ja' : 'Nee',
      progression.finalExam.effectiveScores.reading,
      progression.finalExam.effectiveScores.listening,
      progression.finalExam.effectiveScores.writing,
      progression.finalExam.effectiveScores.speaking,
      progression.finalExam.average,
      progression.finalExam.passed
        ? 'Geslaagd'
        : progression.finalExam.complete
          ? 'Gezakt'
          : 'Incompleet',
      progression.canProgress ? 'Ja' : 'Nee',
      progression.nextLevel,
      progression.blockingReasons.join(' | '),
    ];
    lines.push(row.map((cell) => escapeCsvCell(cell)).join(';'));
  }

  return `${UTF8_BOM}${lines.join('\r\n')}\r\n`;
}

/**
 * Generates a ready-to-use Dutch Excel CSV template for Niveaumeting import.
 */
export function generatePlacementCsvTemplate(): string {
  const rows = [
    'Naam;Studentnummer;Klas;Track;Lezen;Luisteren;Schrijven;Spreken',
    'Noor van der Berg;S202691;MBO4-A;regulier_b1;72,5;68;70;74',
    'Timo de Groot;S202692;TMBO-1;hoog_b2;76;80;;',
  ];
  return `${UTF8_BOM}${rows.join('\r\n')}\r\n`;
}

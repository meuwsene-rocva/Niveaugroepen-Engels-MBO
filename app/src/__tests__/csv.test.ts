import { describe, expect, it } from 'vitest';
import { curriculumMeta } from '../data/loader';
import {
  escapeCsvCell,
  exportPlacementCsv,
  exportPortfolioSlbCsv,
  generatePlacementCsvTemplate,
  parsePlacementCsv,
  UTF8_BOM,
} from '../domain/csv';
import { createDemoState } from '../domain/storage';

describe('CSV Importer & Dutch-Excel Exporter (Edge Case #10)', () => {
  it('strips UTF-8 BOM, auto-detects semicolon delimiter, converts decimal commas & preserves blanks as null', () => {
    const raw =
      `${UTF8_BOM}Naam;Studentnummer;Klas;Track;Lezen;Luisteren;Schrijven;Spreken;Handmatig;Notitie\r\n` +
      `"De Vries, Eva";S1001;MBO4-A;regulier_b1;72,5;68,25%;70;74;;\r\n` +
      `Timo de Groot;S1002;TMBO-1;hoog_b2;76;80;;;B2;Sterke luistervaardigheid\r\n`;

    const result = parsePlacementCsv(raw, 'regulier_b1');

    expect(result.delimiter).toBe(';');
    expect(result.errors).toEqual([]);
    expect(result.totalDataRows).toBe(2);
    expect(result.rows).toHaveLength(2);

    const eva = result.rows[0];
    expect(eva.name).toBe('De Vries, Eva');
    expect(eva.studentNumber).toBe('S1001');
    expect(eva.group).toBe('MBO4-A');
    expect(eva.trackId).toBe('regulier_b1');
    expect(eva.scores).toEqual({
      reading: 72.5,
      listening: 68.25,
      writing: 70,
      speaking: 74,
    });
    expect(eva.overrideLevel).toBeNull();

    const timo = result.rows[1];
    expect(timo.trackId).toBe('hoog_b2');
    expect(timo.scores).toEqual({
      reading: 76,
      listening: 80,
      writing: null,
      speaking: null,
    });
    expect(timo.overrideLevel).toBe('B2');
    expect(timo.overrideNote).toBe('Sterke luistervaardigheid');
  });

  it('auto-detects comma delimiter, handles English headers & RFC-4180 quoted fields with commas and escaped quotes', () => {
    const raw = [
      'Name,Student_Number,Group,Track,Reading,Listening,Writing,Speaking',
      '"Van den Berg, ""Joost""",S2001,"MBO4, Klas B",hoog_b2,74.5,78,70,72',
      'Sara Ali,S2002,MBO4-A,regulier_b1,60,,55,62',
    ].join('\n');

    const result = parsePlacementCsv(raw, 'regulier_b1');

    expect(result.delimiter).toBe(',');
    expect(result.errors).toEqual([]);
    expect(result.rows).toHaveLength(2);
    expect(result.rows[0].name).toBe('Van den Berg, "Joost"');
    expect(result.rows[0].group).toBe('MBO4, Klas B');
    expect(result.rows[0].trackId).toBe('hoog_b2');
    expect(result.rows[0].scores.reading).toBe(74.5);
    expect(result.rows[1].scores.listening).toBeNull();
  });

  it('reports line-numbered errors for invalid scores, out-of-range scores, invalid tracks & missing names without crashing', () => {
    const raw = [
      'Naam;Track;Lezen;Luisteren;Schrijven;Spreken;Override',
      'Geldige Student;regulier_b1;70;72;68;74;',
      'Foute Score;regulier_b1;abc;70;70;70;',
      'Te Hoog;regulier_b1;105;70;70;70;',
      ';regulier_b1;70;70;70;70;',
      'Foute Track;onbekend_spoor;70;70;70;70;Z9',
    ].join('\n');

    const result = parsePlacementCsv(raw, 'regulier_b1');

    expect(result.rows).toHaveLength(1);
    expect(result.rows[0].name).toBe('Geldige Student');
    expect(result.errors).toHaveLength(4);
    expect(result.errors.map((e) => e.lineNumber)).toEqual([3, 4, 5, 6]);
    expect(result.errors[0].message).toContain('Lezen');
    expect(result.errors[1].message).toContain('0–100%');
    expect(result.errors[2].message).toContain('Studentnaam ontbreekt');
    expect(result.errors[3].message).toContain('Ongeldige track');
    expect(result.errors[3].message).toContain('Ongeldig handmatig niveau');
  });

  it('returns clear error on empty CSV or missing Name column', () => {
    const empty = parsePlacementCsv('   \n  ');
    expect(empty.rows).toEqual([]);
    expect(empty.errors).toHaveLength(1);
    expect(empty.errors[0].lineNumber).toBe(1);

    const noNameCol = parsePlacementCsv('Lezen;Luisteren;Schrijven;Spreken\n70;70;70;70');
    expect(noNameCol.rows).toEqual([]);
    expect(noNameCol.errors).toHaveLength(1);
    expect(noNameCol.errors[0].message).toContain('studentnaam');
  });

  it('exports UTF-8 BOM + semicolon-delimited Placement & Portfolio SLB CSVs and round-trips cleanly', () => {
    const demo = createDemoState(curriculumMeta);

    const placementCsv = exportPlacementCsv(demo.placementStudents);
    expect(placementCsv.startsWith(UTF8_BOM)).toBe(true);
    expect(placementCsv).toContain(';');
    expect(placementCsv).toContain('69,75');
    expect(placementCsv).toContain('Incompleet (2/4)');

    // Round-trip re-import of exported Placement CSV preserves all students and scores
    const reimported = parsePlacementCsv(placementCsv, 'regulier_b1');
    expect(reimported.errors).toEqual([]);
    expect(reimported.rows).toHaveLength(demo.placementStudents.length);
    expect(reimported.rows[0].name).toBe('Sanne de Vries');
    expect(reimported.rows[0].scores).toEqual({
      reading: 70,
      listening: 70,
      writing: 69,
      speaking: 70,
    });
    expect(reimported.rows[3].scores.writing).toBeNull();

    const slbCsv = exportPortfolioSlbCsv(demo.portfolioStudents, curriculumMeta);
    expect(slbCsv.startsWith(UTF8_BOM)).toBe(true);
    expect(slbCsv).toContain(';');
    expect(slbCsv).toContain('Milan van Dijk');
    expect(slbCsv).toContain('Anouk Vermeer');
    expect(slbCsv).toContain('Fleur Koning');
    expect(slbCsv).toContain('Noah Hendriks');

    const template = generatePlacementCsvTemplate();
    expect(template.startsWith(UTF8_BOM)).toBe(true);
    const parsedTemplate = parsePlacementCsv(template, 'regulier_b1');
    expect(parsedTemplate.errors).toEqual([]);
    expect(parsedTemplate.rows).toHaveLength(2);
    expect(parsedTemplate.rows[0].scores.reading).toBe(72.5);
    expect(parsedTemplate.rows[1].scores.writing).toBeNull();
  });

  it('sanitizes spreadsheet formula injection prefixes including leading minus while leaving numbers untouched (DEF-02)', () => {
    expect(escapeCsvCell('=HYPERLINK("http://example.com")')).toBe(
      `"'=HYPERLINK(""http://example.com"")"`,
    );
    expect(escapeCsvCell('+SUM(A1:A2)')).toBe("'+SUM(A1:A2)");
    expect(escapeCsvCell('-SUM(B1:B2)')).toBe("'-SUM(B1:B2)");
    expect(escapeCsvCell('-1+1')).toBe("'-1+1");
    expect(escapeCsvCell('@SUM(A1:A2)')).toBe("'@SUM(A1:A2)");
    expect(escapeCsvCell('A;B')).toBe('"A;B"');
    expect(escapeCsvCell(69.75)).toBe('69,75');
    expect(escapeCsvCell(-5)).toBe('-5');
    expect(escapeCsvCell(null)).toBe('');

    const demo = createDemoState(curriculumMeta);
    const injectionStudent = {
      ...demo.placementStudents[0],
      overrideNote: '-SUM(B1:B2)',
    };
    const exported = exportPlacementCsv([injectionStudent]);
    expect(exported).toContain("'-SUM(B1:B2)");
    expect(exported).not.toContain(';-SUM(B1:B2)');
  });

  it('never rounds strictly sub-threshold scores up to 40, 50, or 70 in CSV exports (DEF-03)', () => {
    expect(escapeCsvCell(69.995)).toBe('69,995');
    expect(escapeCsvCell(49.995)).toBe('49,995');
    expect(escapeCsvCell(39.995)).toBe('39,995');
    expect(escapeCsvCell(69.99999)).toBe('69,9999');
    expect(escapeCsvCell(70)).toBe('70');

    const demo = createDemoState(curriculumMeta);
    const borderlinePlacementStudent = {
      ...demo.placementStudents[0],
      name: 'Grens Student',
      scores: { reading: 70, listening: 70, writing: 70, speaking: 69.98 },
    };
    const placementCsv = exportPlacementCsv([borderlinePlacementStudent]);
    const placementDataLine = placementCsv.split('\r\n')[1];
    const placementCols = placementDataLine.split(';');
    // Column 8 is Gemiddelde (%)
    expect(placementCols[8]).toBe('69,995');
    expect(placementCols[8]).not.toBe('70');
    expect(placementDataLine).toContain('Grensgeval (69,995%)');
    expect(placementDataLine).not.toContain('Grensgeval (70%)');

    const borderlinePortfolioStudent = {
      ...demo.portfolioStudents[1],
      finalExam: {
        skills: {
          reading: { attempts: [{ attemptNumber: 1, scorePct: 70, date: '2026-11-20' }] },
          listening: { attempts: [{ attemptNumber: 1, scorePct: 70, date: '2026-11-20' }] },
          writing: { attempts: [{ attemptNumber: 1, scorePct: 70, date: '2026-11-20' }] },
          speaking: { attempts: [{ attemptNumber: 1, scorePct: 69.98, date: '2026-11-20' }] },
        },
      },
    };
    const slbCsv = exportPortfolioSlbCsv([borderlinePortfolioStudent], curriculumMeta);
    const slbDataLine = slbCsv.split('\r\n')[1];
    const slbCols = slbDataLine.split(';');
    // Column 15 is Eindtoets Gemiddelde (%)
    expect(slbCols[15]).toBe('69,995');
    expect(slbCols[15]).not.toBe('70');
    expect(slbDataLine).toContain('69,995%');
    expect(slbDataLine).not.toContain('is 70%');
  });
});

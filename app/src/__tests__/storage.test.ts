import { describe, expect, it } from 'vitest';
import { curriculumMeta } from '../data/loader';
import { calculatePlacement } from '../domain/placement';
import {
  createDemoState,
  createEmptyState,
  exportAppStateJson,
  importAppStateJson,
  isValidPersistedState,
  loadAppState,
  saveAppState,
  STATE_VERSION,
  STORAGE_KEY,
} from '../domain/storage';

const PROHIBITED_BRANDING_TOKENS = [
  'cm9jdmE=',
  'YWlycG9ydA==',
  'YXRodGg=',
  'ZmxvY2FidWxhcnk=',
  'cmVhZHkgZm9yIChrZXR8cGV0fGZjZXxjYWUp',
  'bWFjbWlsbGFu',
  'Y2FtYnJpZGdl',
  'Y29sbGlucw==',
  'cGVhcnNvbg==',
  'ZmNlIG9yZ2FuaXNlcg==',
  'a2VsbHkgbW90dA==',
  'cHJ1ZGVuY2Ugc3ByaW5nZXI=',
].map((b64) => atob(b64));

const PROHIBITED_BRANDING_RE = new RegExp(`(${PROHIBITED_BRANDING_TOKENS.join('|')})`, 'i');

describe('Storage Persistence, Self-Recovery, JSON Backup & Demo Cohort', () => {
  it('uses canonical storage key and version 1', () => {
    expect(STORAGE_KEY).toBe('engels_op_niveau_state_v1');
    expect(STATE_VERSION).toBe(1);
  });

  it('loads demo cohort with no warning when localStorage is empty and round-trips persisted state', () => {
    const initial = loadAppState(curriculumMeta);
    expect(initial.warning).toBeNull();
    expect(initial.state.version).toBe(1);
    expect(initial.state.portfolioStudents).toHaveLength(4);

    const modified = {
      ...initial.state,
      roleMode: 'student' as const,
      selfStudyProgress: {
        flashcardMastery: {
          'b1:vocab:u1:w1': {
            status: 'mastered' as const,
            seenCount: 2,
            correctCount: 2,
            lastReviewedAt: '2026-10-15T10:00:00.000Z',
          },
        },
        quizResults: {
          'b1:grammar:g1': {
            bestScorePct: 85,
            lastScorePct: 85,
            passed: true,
            attempts: 1,
            lastAttemptAt: '2026-10-15T10:05:00.000Z',
          },
        },
        listeningCompleted: {
          b1_erk_01_audio: true,
        },
      },
    };

    expect(saveAppState(modified)).toBe(true);
    expect(window.localStorage.getItem(STORAGE_KEY)).not.toBeNull();

    const reloaded = loadAppState(curriculumMeta);
    expect(reloaded.warning).toBeNull();
    expect(reloaded.state).toEqual(modified);
  });

  it('recovers gracefully with warning on corrupt JSON in localStorage', () => {
    window.localStorage.setItem(STORAGE_KEY, '{corrupt json ::: [');

    const loaded = loadAppState(curriculumMeta);
    expect(loaded.warning).not.toBeNull();
    expect(loaded.warning).toContain('beschadigd');
    expect(isValidPersistedState(loaded.state)).toBe(true);
    expect(loaded.state.portfolioStudents).toHaveLength(4);
  });

  it('recovers gracefully with warning on invalid schema version or missing fields', () => {
    window.localStorage.setItem(
      STORAGE_KEY,
      JSON.stringify({
        ...createEmptyState(),
        version: 99,
      }),
    );

    const wrongVersion = loadAppState(curriculumMeta);
    expect(wrongVersion.warning).not.toBeNull();
    expect(wrongVersion.warning).toContain('ongeldig formaat');
    expect(wrongVersion.state.version).toBe(1);

    window.localStorage.setItem(
      STORAGE_KEY,
      JSON.stringify({
        version: 1,
        roleMode: 'unknown_role',
        activePlacementTrackId: 'regulier_b1',
        selectedPortfolioStudentId: null,
        placementStudents: [],
        portfolioStudents: [],
        selfStudyProgress: { flashcardMastery: {}, quizResults: {}, listeningCompleted: {} },
      }),
    );
    const badRole = loadAppState(curriculumMeta);
    expect(badRole.warning).not.toBeNull();
  });

  it('exports and imports JSON backup cleanly and rejects malformed backup payloads', () => {
    const demo = createDemoState(curriculumMeta);
    const json = exportAppStateJson(demo);
    const imported = importAppStateJson(json);

    expect(imported.error).toBeNull();
    expect(imported.state).toEqual(demo);

    const badJson = importAppStateJson('not valid json');
    expect(badJson.state).toBeNull();
    expect(badJson.error).toContain('geldi');

    const badSchema = importAppStateJson(JSON.stringify({ version: 2 }));
    expect(badSchema.state).toBeNull();
    expect(badSchema.error).toContain('versie 1');
  });

  it('provides a complete copyright-free demo cohort spanning both tracks and all 4 CEFR levels', () => {
    const demo = createDemoState(curriculumMeta);

    // Covers both placement tracks & key edge cases
    const tracks = new Set(demo.placementStudents.map((s) => s.trackId));
    expect(tracks).toEqual(new Set(['regulier_b1', 'hoog_b2']));

    const sanne = demo.placementStudents.find((s) => s.id === 'plc_demo_sanne')!;
    const sanneCalc = calculatePlacement(sanne.trackId, sanne.scores);
    expect(sanneCalc.average).toBe(69.75);
    expect(sanneCalc.warnings).toContain('borderline');

    const daan = demo.placementStudents.find((s) => s.id === 'plc_demo_daan')!;
    expect(calculatePlacement(daan.trackId, daan.scores).warnings).toContain('skewed_profile');

    const lotte = demo.placementStudents.find((s) => s.id === 'plc_demo_lotte')!;
    expect(calculatePlacement(lotte.trackId, lotte.scores).complete).toBe(false);

    // Covers all 4 portfolio levels A2, B1, B2, C1
    const portfolioLevels = demo.portfolioStudents.map((s) => s.levelId);
    expect(portfolioLevels).toEqual(['a2', 'b1', 'b2', 'c1']);
    expect(demo.selectedPortfolioStudentId).toBe('port_b1_milan');

    // Zero prohibited publisher / institutional names anywhere in demo state
    const serialized = JSON.stringify(demo);
    expect(PROHIBITED_BRANDING_RE.test(serialized)).toBe(false);
  });

  it('rejects deeply malformed v1 placementStudents, portfolioStudents, and selfStudyProgress payloads (DEF-01)', () => {
    const validBase = createEmptyState();

    const malformedPayloads: Array<{ label: string; payload: unknown }> = [
      {
        label: 'placement student missing required fields',
        payload: {
          ...validBase,
          placementStudents: [{ id: 'corrupt1' }],
        },
      },
      {
        label: 'placement student with invalid trackId',
        payload: {
          ...validBase,
          placementStudents: [
            {
              id: 'plc_bad_track',
              name: 'Bad Track',
              trackId: 'unknown_track',
              scores: { reading: 70, listening: 70, writing: 70, speaking: 70 },
              overrideLevel: null,
              overrideNote: '',
              enrolledPortfolioId: null,
              createdAt: '2026-09-01T09:00:00.000Z',
              updatedAt: '2026-09-01T09:00:00.000Z',
            },
          ],
        },
      },
      {
        label: 'placement student with non-numeric skill score',
        payload: {
          ...validBase,
          placementStudents: [
            {
              id: 'plc_bad_score',
              name: 'Bad Score',
              trackId: 'regulier_b1',
              scores: { reading: '70', listening: 70, writing: 70, speaking: 70 },
              overrideLevel: null,
              overrideNote: '',
              enrolledPortfolioId: null,
              createdAt: '2026-09-01T09:00:00.000Z',
              updatedAt: '2026-09-01T09:00:00.000Z',
            },
          ],
        },
      },
      {
        label: 'placement student with invalid overrideLevel',
        payload: {
          ...validBase,
          placementStudents: [
            {
              id: 'plc_bad_override',
              name: 'Bad Override',
              trackId: 'regulier_b1',
              scores: { reading: 70, listening: 70, writing: 70, speaking: 70 },
              overrideLevel: 'C2',
              overrideNote: '',
              enrolledPortfolioId: null,
              createdAt: '2026-09-01T09:00:00.000Z',
              updatedAt: '2026-09-01T09:00:00.000Z',
            },
          ],
        },
      },
      {
        label: 'portfolio student with unknown levelId z9',
        payload: {
          ...validBase,
          portfolioStudents: [{ id: 'corrupt2', name: 'Bad', levelId: 'z9' }],
        },
      },
      {
        label: 'portfolio student with negative weeksOnLevel',
        payload: {
          ...validBase,
          portfolioStudents: [
            {
              id: 'port_neg_weeks',
              name: 'Negative Weeks',
              levelId: 'b1',
              weeksOnLevel: -2,
              items: {},
              finalExam: {
                skills: {
                  reading: { attempts: [] },
                  listening: { attempts: [] },
                  writing: { attempts: [] },
                  speaking: { attempts: [] },
                },
              },
              createdAt: '2026-09-01T09:00:00.000Z',
              updatedAt: '2026-09-01T09:00:00.000Z',
            },
          ],
        },
      },
      {
        label: 'portfolio student with corrupt item attempts entry',
        payload: {
          ...validBase,
          portfolioStudents: [
            {
              id: 'port_bad_items',
              name: 'Bad Items',
              levelId: 'b1',
              weeksOnLevel: 10,
              items: { b1_spelling: { attempts: [{ scorePct: 'not-a-number' }] } },
              finalExam: {
                skills: {
                  reading: { attempts: [] },
                  listening: { attempts: [] },
                  writing: { attempts: [] },
                  speaking: { attempts: [] },
                },
              },
              createdAt: '2026-09-01T09:00:00.000Z',
              updatedAt: '2026-09-01T09:00:00.000Z',
            },
          ],
        },
      },
      {
        label: 'portfolio student missing finalExam skill object',
        payload: {
          ...validBase,
          portfolioStudents: [
            {
              id: 'port_bad_exam',
              name: 'Bad Final Exam',
              levelId: 'b1',
              weeksOnLevel: 10,
              items: {},
              finalExam: {
                skills: {
                  reading: { attempts: [] },
                  listening: { attempts: [] },
                  writing: { attempts: [] },
                },
              },
              createdAt: '2026-09-01T09:00:00.000Z',
              updatedAt: '2026-09-01T09:00:00.000Z',
            },
          ],
        },
      },
      {
        label: 'selfStudyProgress sub-record is an array instead of a plain object',
        payload: {
          ...validBase,
          selfStudyProgress: {
            flashcardMastery: [],
            quizResults: {},
            listeningCompleted: {},
          },
        },
      },
    ];

    for (const { label, payload } of malformedPayloads) {
      expect(isValidPersistedState(payload), `isValidPersistedState should reject: ${label}`).toBe(
        false,
      );

      const serializedPayload = JSON.stringify(payload);
      const imported = importAppStateJson(serializedPayload);
      expect(imported.state, `importAppStateJson should reject: ${label}`).toBeNull();
      expect(imported.error).not.toBeNull();

      window.localStorage.setItem(STORAGE_KEY, serializedPayload);
      const recovered = loadAppState(curriculumMeta);
      expect(recovered.warning, `loadAppState should warn on: ${label}`).not.toBeNull();
      expect(recovered.state.portfolioStudents).toHaveLength(4);
      expect(isValidPersistedState(recovered.state)).toBe(true);
    }
  });
});

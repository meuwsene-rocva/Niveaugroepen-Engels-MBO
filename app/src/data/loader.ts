import curriculumMetaRaw from './generated/curriculum_meta.json';
import placementMetaRaw from './generated/placement_meta.json';
import rubricsIndexRaw from './generated/rubrics_index.json';
import selfStudyManifestRaw from './generated/self_study_manifest.json';
import type {
  CefrCode,
  CurriculumLevelMeta,
  CurriculumMeta,
  IndexedRubric,
  LevelId,
  PlacementMeta,
  PlacementTrackId,
  PlacementTrackMeta,
  PortfolioItemMeta,
  ProgressionTargetCode,
  RubricBand,
  RubricCriterion,
  RubricSection,
  RubricsIndex,
  SelfStudyLevelData,
  SelfStudyManifest,
} from '../types/data';

export const LEVEL_ORDER: readonly LevelId[] = ['a2', 'b1', 'b2', 'c1'] as const;
export const CEFR_ORDER: readonly CefrCode[] = ['A2', 'B1', 'B2', 'C1'] as const;

export const curriculumMeta = curriculumMetaRaw as unknown as CurriculumMeta;
export const placementMeta = placementMetaRaw as unknown as PlacementMeta;
export const rubricsIndex = rubricsIndexRaw as unknown as RubricsIndex;
export const selfStudyManifest = selfStudyManifestRaw as unknown as SelfStudyManifest;

// Eager Vite glob discovers present self_study_{a2,b1,b2,c1}.json files automatically
// without failing when future levels (A2, B2, C1) have not yet been generated.
const selfStudyGlob = import.meta.glob<SelfStudyLevelData>('./generated/self_study_*.json', {
  eager: true,
  import: 'default',
});

export const selfStudyByLevel: Record<LevelId, SelfStudyLevelData | null> = {
  a2: null,
  b1: null,
  b2: null,
  c1: null,
};

for (const [modulePath, payload] of Object.entries(selfStudyGlob)) {
  const match = /\/self_study_(a2|b1|b2|c1)\.json$/.exec(modulePath);
  if (match && payload) {
    const lvl = match[1] as LevelId;
    selfStudyByLevel[lvl] = payload;
  }
}

export const availableSelfStudyLevels: LevelId[] = LEVEL_ORDER.filter(
  (lvl) => selfStudyByLevel[lvl] !== null,
);

export function cefrToLevelId(code: CefrCode): LevelId {
  switch (code) {
    case 'A2':
      return 'a2';
    case 'B1':
      return 'b1';
    case 'B2':
      return 'b2';
    case 'C1':
      return 'c1';
  }
}

export function levelIdToCefr(levelId: LevelId): CefrCode {
  switch (levelId) {
    case 'a2':
      return 'A2';
    case 'b1':
      return 'B1';
    case 'b2':
      return 'B2';
    case 'c1':
      return 'C1';
  }
}

export function getNextLevelId(levelId: LevelId): LevelId | null {
  switch (levelId) {
    case 'a2':
      return 'b1';
    case 'b1':
      return 'b2';
    case 'b2':
      return 'c1';
    case 'c1':
      return null;
  }
}

export function getNextProgressionTarget(levelId: LevelId): ProgressionTargetCode {
  switch (levelId) {
    case 'a2':
      return 'B1';
    case 'b1':
      return 'B2';
    case 'b2':
      return 'C1';
    case 'c1':
      return 'C2';
  }
}

export function getLevelMeta(
  levelId: LevelId,
  curriculum: CurriculumMeta = curriculumMeta,
): CurriculumLevelMeta {
  const found = curriculum.levels.find((lvl) => lvl.id === levelId);
  if (!found) {
    throw new Error(`Unknown curriculum level ID: ${levelId}`);
  }
  return found;
}

export function getLevelMetaByCefr(
  cefr: CefrCode,
  curriculum: CurriculumMeta = curriculumMeta,
): CurriculumLevelMeta {
  return getLevelMeta(cefrToLevelId(cefr), curriculum);
}

export function getPlacementTrackMeta(
  trackId: PlacementTrackId,
  meta: PlacementMeta = placementMeta,
): PlacementTrackMeta {
  const found = meta.tracks.find((track) => track.id === trackId);
  if (!found) {
    throw new Error(`Unknown placement track ID: ${trackId}`);
  }
  return found;
}

export function getRubricForItem(
  itemId: string,
  index: RubricsIndex = rubricsIndex,
): IndexedRubric | null {
  return index.by_linked_item_id[itemId] ?? index.by_id[itemId] ?? null;
}

export function getRubricForPlacement(
  trackId: PlacementTrackId,
  skill: 'writing' | 'speaking',
  index: RubricsIndex = rubricsIndex,
): IndexedRubric | null {
  const key = `placement_${trackId}_${skill}`;
  return index.by_id[key] ?? index.by_linked_item_id[key] ?? null;
}

export function getRubricForFinalExam(
  levelId: LevelId,
  skill: 'writing' | 'speaking',
  index: RubricsIndex = rubricsIndex,
): IndexedRubric | null {
  const key = `${levelId}_final_${skill}`;
  return index.by_linked_item_id[key] ?? index.by_id[key] ?? null;
}

function makeStandardBands(
  maxPoints: number,
  descriptions: [string, string, string, string],
  labels: [string, string, string, string] = ['Goed', 'Voldoende', 'Matig', 'Onvoldoende'],
): RubricBand[] {
  const good = maxPoints;
  const pass = Math.round(maxPoints * 0.72);
  const weak = Math.round(maxPoints * 0.42);
  return [
    { points: good, label: labels[0], description: descriptions[0] },
    { points: pass, label: labels[1], description: descriptions[1] },
    { points: weak, label: labels[2], description: descriptions[2] },
    { points: 0, label: labels[3], description: descriptions[3] },
  ];
}

function makeCriterion(
  name: string,
  maxPoints: number,
  section: RubricSection,
  descriptions: [string, string, string, string],
  englishLabels = false,
): RubricCriterion {
  const labels: [string, string, string, string] = englishLabels
    ? ['Excellent', 'Pass', 'Developing', 'Insufficient']
    : ['Goed', 'Voldoende', 'Matig', 'Onvoldoende'];
  return {
    name,
    section,
    max_points: maxPoints,
    bands: makeStandardBands(maxPoints, descriptions, labels),
  };
}

/**
 * Builds an exact 100-point structured fallback rubric when a level (e.g. A2/B2/C1)
 * is not yet present in `rubrics_index.json`, preserving all canonical package weights.
 */
export function buildFallbackRubric(
  itemMeta: PortfolioItemMeta,
  levelMeta: CurriculumLevelMeta,
): IndexedRubric {
  const englishLabels = levelMeta.id === 'b2' || levelMeta.id === 'c1';
  let criteria: RubricCriterion[];

  switch (itemMeta.id) {
    case 'a2_introducing':
      criteria = [
        makeCriterion('Inhoud & Presentatie (Content & Delivery)', 50, 'general', [
          'Alle verplichte onderdelen over jezelf zijn volledig, helder en met zelfvertrouwen gepresenteerd.',
          'De meeste gevraagde onderdelen komen aan bod en de presentatie is goed te volgen.',
          'Meerdere onderdelen ontbreken of de presentatie wordt grotendeels voorgelezen.',
          'De opdracht is niet uitgevoerd of onvoldoende begrijpelijk.',
        ]),
        makeCriterion('Uitspraak & Woordenschat (Pronunciation & Vocabulary)', 30, 'general', [
          'Duidelijke A2-uitspraak en passende basiswoordenschat zonder storende vergissingen.',
          'Grotendeels verstaanbare uitspraak met voldoende basiswoorden om alles uit te leggen.',
          'Regelmatig onduidelijke uitspraak of sterke afhankelijkheid van Nederlandse woorden.',
          'Uitspraak en woordenschat belemmeren het begrip ernstig.',
        ]),
        makeCriterion('Grammatica & Visuele Ondersteuning (Grammar & Visuals)', 20, 'general', [
          'Correcte eenvoudige zinnen (to be / have / present simple) en nette, ondersteunende visuals.',
          'Enkele basisfouten, maar zinnen blijven begrijpelijk; visuals ondersteunen het verhaal.',
          'Veel basisfouten en nauwelijks bruikbare visuele ondersteuning.',
          'Geen samenhangende zinnen of visuele ondersteuning aanwezig.',
        ]),
      ];
      break;

    case 'a2_numbers':
      criteria = [
        makeCriterion('Mondeling Tellen & Herkennen 0–100 (Oral Numbers)', 50, 'general', [
          'Spreekt alle gevraagde getallen (0–100, -teen vs. -ty) foutloos en vlot uit.',
          'Spreekt het merendeel correct uit met slechts incidenteel aarzeling bij -teen/-ty.',
          'Haalt regelmatig -teen en -ty door elkaar of heeft veel bedenktijd nodig.',
          'Kan basisgetallen 0–100 mondeling nog niet betrouwbaar benoemen.',
        ]),
        makeCriterion('Schriftelijke Getalcheck (Written Number Accuracy)', 50, 'general', [
          'Noteert gehoorde en uitgeschreven getallen nauwkeurig zonder spelfouten.',
          'Voldoende nauwkeurigheid (≥70%) met enkele kleine schrijffoutjes.',
          'Regelmatig fouten in getalnotatie of spelling van tientallen/eenheden.',
          'Schriftelijke check onvoldoende uitgevoerd of grotendeels onjuist.',
        ]),
      ];
      break;

    case 'a2_spelling':
      criteria = [
        makeCriterion('Uitspraak van het Alfabet (Alphabet Pronunciation)', 40, 'general', [
          'Spreekt alle 26 Engelse letters (incl. A/E/I, G/J, R, W) helder en correct uit.',
          'Beheerst bijna het volledige alfabet met hooguit 1–2 kleine letterverwisselingen.',
          'Regelmatig verwarring tussen Nederlandse en Engelse letterklanken.',
          'Beheerst het Engelse alfabet nog niet op basisniveau.',
        ]),
        makeCriterion('Live Namen & Woorden Spellen (Live Spelling)', 30, 'general', [
          'Spelt aangeboden namen, e-mailadressen en basiswoorden foutloos hardop.',
          'Spelt het merendeel correct met korte herstelmomenten waar nodig.',
          'Maakt herhaaldelijk spelfouten bij eenvoudige namen of woorden.',
          'Kan namen en korte woorden niet zelfstandig spellen.',
        ]),
        makeCriterion('Tempo & Zelfcorrectie (Fluency & Self-Correction)', 30, 'general', [
          'Vlot, duidelijk tempo en corrigeert zichzelf direct bij een verspreking.',
          'Rustig maar begrijpelijk tempo; herstelt na een korte hint.',
          'Erg traag tempo met veel pauzes en weinig eigen herstel.',
          'Komt niet tot een afgeronde mondelinge speltoets.',
        ]),
      ];
      break;

    case 'a2_timetelling':
      criteria = [
        makeCriterion('Hele & Halve Uren (O’clock & Half Past)', 25, 'general', [
          'Benoemt hele en halve uren foutloos en direct in natuurlijk Engels.',
          'Benoemt hele en halve uren grotendeels juist met een enkele aarzeling.',
          'Haalt Nederlandse en Engelse halve-uurconventies regelmatig door elkaar.',
          'Kan hele en halve uren niet correct aangeven.',
        ]),
        makeCriterion('Kwartieren & Minuten (Quarter Past/To & Minutes)', 25, 'general', [
          'Gebruikt quarter past/to en minuten (past/to) foutloos op analoge en digitale klokken.',
          'Past kwartieren en minuten meestal juist toe met enkele kleine foutjes.',
          'Onzeker gebruik van past/to of herhaalde fouten bij kwartieren.',
          'Kan kwartieren en minuten nog niet verwoorden.',
        ]),
        makeCriterion('12-uurs & 24-uurs Conversie (AM/PM & Schedules)', 25, 'general', [
          'Zet 24-uurstijden foutloos om naar natuurlijk 12-uurs Engels (a.m./p.m.).',
          'Zet de meeste roostertijden correct om met kleine onnauwkeurigheden.',
          'Regelmatig verwarring tussen a.m./p.m. of 24-uursnotatie.',
          'Kan digitale roostertijden niet omzetten.',
        ]),
        makeCriterion('Uitspraak & Vlotheid (Pronunciation & Fluency)', 25, 'general', [
          'Duidelijke uitspraak en vlotte reactie op live tijdvragen.',
          'Verstaanbare uitspraak met acceptabele bedenktijd.',
          'Aarzelende uitspraak die het begrip soms bemoeilijkt.',
          'Onvoldoende verstaanbaar of geen antwoorden gegeven.',
        ]),
      ];
      break;

    case 'b2_pechakucha':
      criteria = [
        makeCriterion(
          'Script Structure, Slide Visuals & Preparation',
          20,
          'script',
          [
            'All 20 image-only slides and accompanying script cues are tightly structured, cohesive, and well-rehearsed.',
            'Slides and preparation script cover the topic clearly with minor pacing or alignment gaps.',
            'Preparation is uneven; slides contain excessive text or weak link to spoken script.',
            'Preparation script or 20-slide deck is missing or incomplete.',
          ],
          true,
        ),
        makeCriterion(
          'Timing & 20×20s Pacing Control',
          25,
          'live',
          [
            'Sustains natural pacing across all 20 auto-advancing slides without rushing or stalling.',
            'Maintains good timing across most slides with occasional brief pauses or hurry.',
            'Frequently falls behind or finishes slides too early, disrupting flow.',
            'Unable to follow the timed 20×20s Pecha Kucha format.',
          ],
          true,
        ),
        makeCriterion(
          'Live Delivery, Fluency & Audience Engagement',
          25,
          'live',
          [
            'Speaks spontaneously without reading, using strong eye contact, intonation, and confident presence.',
            'Generally fluent and engaging delivery with only brief reliance on notes.',
            'Hesitant delivery or noticeable reading from notes reduces audience connection.',
            'Reads verbatim or cannot sustain live spoken delivery.',
          ],
          true,
        ),
        makeCriterion(
          'B2 Language Range, Accuracy & Pronunciation',
          20,
          'live',
          [
            'Uses varied B2 vocabulary, complex structures, and clear, natural pronunciation throughout.',
            'Accurate B2 communication with minor errors that do not impede clarity.',
            'Limited range or repeated B1-level errors noticeable during live presentation.',
            'Frequent errors make the presentation difficult to follow.',
          ],
          true,
        ),
        makeCriterion(
          'Live Q&A Interaction',
          10,
          'live',
          [
            'Handles spontaneous audience/teacher questions fluently with reasoned elaboration.',
            'Answers follow-up questions clearly and appropriately.',
            'Gives very brief or partly off-topic answers during Q&A.',
            'Unable to respond to follow-up questions.',
          ],
          true,
        ),
      ];
      break;

    case 'b2_book2':
      criteria = [
        makeCriterion(
          'Depth & Quality of Prepared Interview Questions',
          25,
          'prep',
          [
            'Prepared question set probes themes, character motivation, and authorial choices at B2 depth.',
            'Well-formulated open questions that go beyond surface plot summary.',
            'Questions remain mostly factual or plot-based with limited analytical scope.',
            'Preparation questions are missing or insufficient.',
          ],
          true,
        ),
        makeCriterion(
          'Textual Evidence & Theme Preparation',
          25,
          'prep',
          [
            'Supports prepared angles with accurate references, key moments, and clear thematic links.',
            'Shows solid familiarity with the book and prepares relevant supporting examples.',
            'Superficial textual references; some inaccuracies in plot or character details.',
            'No verifiable preparation grounded in the chosen book.',
          ],
          true,
        ),
        makeCriterion(
          'Live Interview Fluency & Spontaneous Follow-Up',
          25,
          'live',
          [
            'Sustains a natural, interactive B2 interview and responds smoothly to unexpected follow-up questions.',
            'Communicates clearly and handles most spontaneous questions effectively.',
            'Relies heavily on prepared scripts and struggles with unscripted follow-ups.',
            'Cannot maintain a live spoken interview.',
          ],
          true,
        ),
        makeCriterion(
          'Analytical Depth & B2 Language Accuracy',
          25,
          'live',
          [
            'Articulates nuanced viewpoints with rich B2 vocabulary and strong grammatical control.',
            'Expresses clear personal judgement with generally accurate B2 English.',
            'Limited critical reflection and frequent grammatical or lexical slips.',
            'Language or comprehension falls well below B2 standard.',
          ],
          true,
        ),
      ];
      break;

    case 'c1_book1':
      criteria = [
        makeCriterion(
          'Critical Thesis & Literary/Non-Fiction Analysis',
          25,
          'written',
          [
            'Develops an original, tightly argued C1 thesis examining implicit meaning, style, and context.',
            'Presents a coherent analytical argument moving well beyond summary.',
            'Analysis remains largely descriptive with a loose or underdeveloped thesis.',
            'Report lacks analytical engagement or misses core task requirements.',
          ],
          true,
        ),
        makeCriterion(
          'Textual Evidence & Academic Structure',
          25,
          'written',
          [
            'Integrates well-chosen quotations/evidence seamlessly within a polished academic structure.',
            'Supports main points with accurate textual evidence and clear paragraph progression.',
            'Evidence is sparse or poorly integrated; organisation is uneven.',
            'No coherent academic structure or textual substantiation.',
          ],
          true,
        ),
        makeCriterion(
          'C1 Academic Register, Vocabulary & Accuracy',
          20,
          'written',
          [
            'Demonstrates sophisticated C1 lexis, natural collocations, and near-error-free syntax.',
            'Maintains formal academic register with strong accuracy and minor slips only.',
            'Register fluctuates or recurring B2-level inaccuracies undermine precision.',
            'Persistent errors impede academic clarity.',
          ],
          true,
        ),
        makeCriterion(
          'Mandatory 5-Minute Live Oral Defence',
          30,
          'defence',
          [
            'Defends every claim spontaneously with crisp reasoning, authentic textual mastery, and C1 fluency.',
            'Responds convincingly to probing questions, confirming independent authorship and insight.',
            'Gives hesitant or vague answers that raise doubts about depth of comprehension.',
            'Oral defence not completed or unable to substantiate written analysis.',
          ],
          true,
        ),
      ];
      break;

    default: {
      // Respect custom weights on any other weighted item if present
      const weightEntries = itemMeta.weights ? Object.entries(itemMeta.weights) : [];
      const weightSum = weightEntries.reduce((sum, [, pct]) => sum + pct, 0);
      if (weightEntries.length > 0 && Math.abs(weightSum - 100) < 0.001) {
        criteria = weightEntries.map(([key, pct]) => {
          const cleanLabel = key
            .replace(/_pct$/i, '')
            .replace(/_/g, ' ')
            .replace(/\b\w/g, (ch) => ch.toUpperCase());
          const section: RubricSection = key.includes('script')
            ? 'script'
            : key.includes('prep')
              ? 'prep'
              : key.includes('live')
                ? 'live'
                : key.includes('defence')
                  ? 'defence'
                  : key.includes('written')
                    ? 'written'
                    : 'general';
          return makeCriterion(
            `${cleanLabel} (${pct}%)`,
            pct,
            section,
            [
              `Fully meets ${levelMeta.code} standards for ${cleanLabel.toLowerCase()}.`,
              `Meets pass criteria (≥70%) for ${cleanLabel.toLowerCase()} with minor room for growth.`,
              `Partially meets expectations for ${cleanLabel.toLowerCase()}; targeted revision needed.`,
              `Does not yet demonstrate required performance for ${cleanLabel.toLowerCase()}.`,
            ],
            englishLabels,
          );
        });
      } else {
        criteria = [
          makeCriterion(
            englishLabels ? 'Task Achievement & Content' : 'Inhoud & Opdrachtvervulling',
            20,
            'general',
            englishLabels
              ? [
                  `Addresses all task requirements fully and accurately at ${levelMeta.code} level.`,
                  `Covers all core requirements satisfactorily at ${levelMeta.code} level.`,
                  'Some task requirements are incomplete or underdeveloped.',
                  'Task is incomplete or does not address the prompt.',
                ]
              : [
                  `Alle onderdelen van de opdracht zijn volledig en overtuigend op ${levelMeta.code}-niveau uitgewerkt.`,
                  `Alle kernonderdelen komen voldoende aan bod op ${levelMeta.code}-niveau.`,
                  'Enkele verplichte onderdelen ontbreken of zijn te summier uitgewerkt.',
                  'De opdracht is niet uitgevoerd of onvoldoende herkenbaar.',
                ],
            englishLabels,
          ),
          makeCriterion(
            englishLabels ? 'Organisation & Coherence' : 'Opbouw & Samenhang',
            20,
            'general',
            englishLabels
              ? [
                  'Clear, logical structure with effective cohesive devices throughout.',
                  'Recognisable structure and appropriate linking of ideas.',
                  'Structure is uneven or transitions are weak.',
                  'No clear organisation or logical flow.',
                ]
              : [
                  'Heldere, logische structuur en sterke samenhang met passende verbindingswoorden.',
                  'Herkenbare opbouw en voldoende samenhang tussen onderdelen.',
                  'Onregelmatige structuur of beperkte samenhang.',
                  'Geen duidelijke opbouw zichtbaar.',
                ],
            englishLabels,
          ),
          makeCriterion(
            englishLabels ? 'Vocabulary & Register' : 'Woordenschat & Register',
            20,
            'general',
            englishLabels
              ? [
                  `Wide, precise ${levelMeta.code} vocabulary and fully appropriate register.`,
                  `Sufficient ${levelMeta.code} vocabulary and generally appropriate register.`,
                  'Noticeable repetition, limited range, or register slips.',
                  'Vocabulary is too limited to convey the intended message.',
                ]
              : [
                  `Gevarieerde, passende woordenschat en correct register op ${levelMeta.code}-niveau.`,
                  `Voldoende woordenschat en grotendeels passend register.`,
                  'Beperkte woordkeuze, herhaling of onjuist register.',
                  'Te beperkte woordenschat voor begrijpelijke communicatie.',
                ],
            englishLabels,
          ),
          makeCriterion(
            englishLabels ? 'Grammatical Range & Accuracy' : 'Grammatica & Zinsbouw',
            20,
            'general',
            englishLabels
              ? [
                  `Accurate control of ${levelMeta.code} grammatical structures with natural sentence variety.`,
                  'Generally accurate grammar; occasional errors do not hinder comprehension.',
                  'Frequent grammatical errors that occasionally obscure meaning.',
                  'Severe grammatical inaccuracies make meaning unclear.',
                ]
              : [
                  `Correcte beheersing van ${levelMeta.code}-grammatica met gevarieerde zinsbouw.`,
                  'Overwegend correct; incidentele fouten storen het begrip niet.',
                  'Regelmatige fouten in zinsbouw of werkwoordstijden.',
                  'Veel fouten maken de tekst of voordracht moeilijk te volgen.',
                ],
            englishLabels,
          ),
          makeCriterion(
            englishLabels ? 'Delivery, Mechanics & Conventions' : 'Uitvoering, Spelling & Conventies',
            20,
            'general',
            englishLabels
              ? [
                  'Polished delivery/mechanics (pronunciation, fluency, or spelling & punctuation) throughout.',
                  'Clear and reliable execution with only minor slips.',
                  'Inconsistent execution or noticeable mechanical/pronunciation issues.',
                  'Execution falls below the minimum standard for pass.',
                ]
              : [
                  'Verzorgde uitvoering (uitspraak/vlotheid of spelling & interpunctie) zonder storende fouten.',
                  'Duidelijke en verzorgde uitvoering met kleine verbeterpunten.',
                  'Wisselende uitvoering met opvallende fouten in uitspraak of spelling.',
                  'Onvoldoende verzorgde uitvoering.',
                ],
            englishLabels,
          ),
        ];
      }
      break;
    }
  }

  return {
    id: `fallback_${itemMeta.id}`,
    title: `Rubric ${levelMeta.code} — ${itemMeta.title}`,
    linked_item_id: itemMeta.id,
    level_id: levelMeta.id,
    total_points: 100,
    criteria,
  };
}

export function buildFinalExamFallbackRubric(
  levelMeta: CurriculumLevelMeta,
  skill: 'writing' | 'speaking',
): IndexedRubric {
  const englishLabels = levelMeta.id === 'b2' || levelMeta.id === 'c1';
  const linkedId = `${levelMeta.id}_final_${skill}`;

  const criteria: RubricCriterion[] =
    skill === 'writing'
      ? [
          makeCriterion(
            englishLabels ? 'Content & Task Fulfilment' : 'Inhoud & Opdrachtvervulling',
            25,
            'general',
            [
              `Fully addresses every prompt point at ${levelMeta.code} level within the required word range.`,
              `Addresses all required points at ${levelMeta.code} level with minor omissions.`,
              'One or more required points are underdeveloped or length deviates noticeably.',
              'Task not fulfilled or largely off-topic.',
            ],
            englishLabels,
          ),
          makeCriterion(
            englishLabels ? 'Grammar & Sentence Variety' : 'Grammatica & Zinsbouw',
            25,
            'general',
            [
              `Consistent, accurate ${levelMeta.code} grammar and varied sentence structures.`,
              'Generally accurate grammar with minor slips that do not hinder clarity.',
              'Recurring errors reduce clarity or rely on overly simplistic structures.',
              'Severe grammatical errors make the text hard to follow.',
            ],
            englishLabels,
          ),
          makeCriterion(
            englishLabels ? 'Vocabulary & Precision' : 'Woordenschat',
            20,
            'general',
            [
              `Rich, accurate ${levelMeta.code} vocabulary suited to the context.`,
              'Adequate vocabulary to express ideas clearly with minor repetition.',
              'Restricted range or frequent literal L1 transfers.',
              'Vocabulary too limited for the writing task.',
            ],
            englishLabels,
          ),
          makeCriterion(
            englishLabels ? 'Structure, Coherence & Register' : 'Opbouw, Coherentie & Register',
            15,
            'general',
            [
              'Clear paragraphing, natural cohesive links, and consistently appropriate register.',
              'Logical layout and generally appropriate tone.',
              'Weak paragraph transitions or inconsistent register.',
              'No coherent text structure.',
            ],
            englishLabels,
          ),
          makeCriterion(
            englishLabels ? 'Spelling & Punctuation' : 'Spelling & Interpunctie',
            15,
            'general',
            [
              'Accurate spelling and punctuation throughout.',
              'Mostly accurate with occasional minor errors.',
              'Noticeable spelling/punctuation slips that distract the reader.',
              'Frequent mechanical errors impede reading.',
            ],
            englishLabels,
          ),
        ]
      : [
          makeCriterion(
            englishLabels ? 'Content & Argumentation' : 'Inhoud & Argumentatie',
            20,
            'general',
            [
              `Develops clear, well-supported ideas fully aligned with ${levelMeta.code} expectations.`,
              'Presents relevant points and answers questions adequately.',
              'Content remains brief or lacks clear supporting reasons.',
              'Unable to sustain relevant content.',
            ],
            englishLabels,
          ),
          makeCriterion(
            englishLabels ? 'Fluency & Interaction' : 'Vlotheid & Interactie',
            20,
            'general',
            [
              'Speaks smoothly and interacts spontaneously without unnatural hesitation.',
              'Maintains steady flow with brief pauses to search for words.',
              'Frequent pauses impede natural conversation.',
              'Unable to keep the spoken interaction going.',
            ],
            englishLabels,
          ),
          makeCriterion(
            englishLabels ? 'Vocabulary Range' : 'Woordenschat',
            20,
            'general',
            [
              `Uses precise, varied ${levelMeta.code} expressions naturally.`,
              'Has sufficient vocabulary to discuss the topic clearly.',
              'Noticeable gaps in vocabulary causing repetition.',
              'Too limited to convey intended ideas.',
            ],
            englishLabels,
          ),
          makeCriterion(
            englishLabels ? 'Grammatical Accuracy' : 'Grammatica',
            20,
            'general',
            [
              `Strong grammatical control at ${levelMeta.code} level with few errors.`,
              'Generally accurate; errors do not obstruct communication.',
              'Repeated grammatical mistakes occasionally obscure meaning.',
              'Errors severely hinder understanding.',
            ],
            englishLabels,
          ),
          makeCriterion(
            englishLabels ? 'Pronunciation & Intonation' : 'Uitspraak & Intonatie',
            20,
            'general',
            [
              'Clear pronunciation, natural stress, and expressive intonation throughout.',
              'Clearly intelligible with minor accent or stress slips.',
              'Pronunciation occasionally requires listener effort.',
              'Difficult to understand.',
            ],
            englishLabels,
          ),
        ];

  return {
    id: `fallback_${linkedId}`,
    title:
      skill === 'writing'
        ? `Rubric Afsluitende Toets ${levelMeta.code} — Schrijven`
        : `Rubric Afsluitende Toets ${levelMeta.code} — Spreken`,
    linked_item_id: linkedId,
    level_id: levelMeta.id,
    total_points: 100,
    criteria,
  };
}

export function getRubricOrFallback(
  itemMeta: PortfolioItemMeta,
  levelMeta: CurriculumLevelMeta,
  index: RubricsIndex = rubricsIndex,
): { rubric: IndexedRubric; isFallback: boolean } {
  const existing = getRubricForItem(itemMeta.id, index);
  if (existing) {
    return { rubric: existing, isFallback: false };
  }
  return { rubric: buildFallbackRubric(itemMeta, levelMeta), isFallback: true };
}

export function getFinalExamRubricOrFallback(
  levelMeta: CurriculumLevelMeta,
  skill: 'writing' | 'speaking',
  index: RubricsIndex = rubricsIndex,
): { rubric: IndexedRubric; isFallback: boolean } {
  const existing = getRubricForFinalExam(levelMeta.id, skill, index);
  if (existing) {
    return { rubric: existing, isFallback: false };
  }
  return { rubric: buildFinalExamFallbackRubric(levelMeta, skill), isFallback: true };
}

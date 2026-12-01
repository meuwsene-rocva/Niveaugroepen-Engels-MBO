// Generated data & curriculum domain types — strictly mirrors app/src/data/generated/*.json
// and scripts/build_webapp_data.py + content/schema/level_schema.json v2.

export type LevelId = 'a2' | 'b1' | 'b2' | 'c1';
export type CefrCode = 'A2' | 'B1' | 'B2' | 'C1';
export type ProgressionTargetCode = 'B1' | 'B2' | 'C1' | 'C2';
export type SkillId = 'reading' | 'listening' | 'writing' | 'speaking';
export type PlacementTrackId = 'regulier_b1' | 'hoog_b2';

export type InstructionLanguageMode =
  | 'bilingual_nl_en'
  | 'en_with_nl_grammar'
  | 'en_only'
  | 'en_academic';

export type PortfolioCategory =
  | 'basis'
  | 'grammar'
  | 'reading_book'
  | 'skills'
  | 'speaking'
  | 'vocabulary'
  | 'writing';

export type PortfolioAssessmentType =
  | 'checklist_and_test'
  | 'dictation_and_speaking'
  | 'five_micro_tests'
  | 'in_class_book_check'
  | 'in_class_book_test'
  | 'interview_rubric'
  | 'multi_test'
  | 'script_and_live_rubric'
  | 'speaking_rubric'
  | 'speaking_writing_test'
  | 'three_module_tests'
  | 'two_module_tests'
  | 'unit_completion'
  | 'writing_rubric'
  | 'written_plus_oral_defence';

export type RubricSection =
  | 'general'
  | 'script'
  | 'live'
  | 'prep'
  | 'written'
  | 'defence';

export type QuestionType = 'mcq' | 'true_false' | 'fill_blank' | 'short_answer';

export type VocabPos = 'noun' | 'verb' | 'adj' | 'adv' | 'prep' | 'conj' | 'phrase';

export type CollocationCategory =
  | 'adj+prep'
  | 'verb+prep'
  | 'verb+noun'
  | 'noun+verb'
  | 'adj+noun'
  | 'adv+adj'
  | 'fixed_phrase'
  | 'prep';

// ---------- 1. curriculum_meta.json ----------

export interface PackageInfo {
  title: string;
  subtitle: string;
  version: string;
  license_content: string;
  license_code: string;
  target_audience: string;
}

export interface PlacementThresholds {
  promote_min_pct: number;
  keep_min_pct: number;
  demote_below_pct: number;
}

export interface PlacementOutcomes {
  promote: CefrCode;
  keep: CefrCode;
  demote: CefrCode;
}

export interface CurriculumPlacementTrackSummary {
  id: PlacementTrackId;
  name: string;
  target_group: string;
  test_level: CefrCode;
  outcomes: PlacementOutcomes;
}

export interface CurriculumRules {
  portfolio_pass_pct: number;
  min_weeks_on_level: number;
  max_test_attempts: number;
  final_test_avg_pass_pct: number;
  final_test_min_skill_pct: number;
  placement: {
    duration_weeks: number;
    skills: SkillId[];
    thresholds: PlacementThresholds;
    tracks: CurriculumPlacementTrackSummary[];
  };
}

export interface MboExamRequirement {
  programme: string;
  generic_exams: string;
  vocational_exams: string;
}

export interface LessonStructure {
  total_minutes: number;
  plenary_minutes: number;
  independent_minutes: number;
}

export interface PortfolioItemMeta {
  id: string;
  title: string;
  category: PortfolioCategory;
  assessment_type: PortfolioAssessmentType;
  pass_pct: number;
  ai_proof: string;
  required_units?: number;
  required_tests_passed?: number;
  total_tests?: number;
  lessons?: number;
  topics?: string[];
  weights?: Record<string, number>;
}

export interface FinalTestSkillMeta {
  id: SkillId;
  name: string;
  format: string;
}

export interface CurriculumLevelMeta {
  id: LevelId;
  code: CefrCode;
  name: string;
  progression_label: string;
  color: string;
  accent_bg: string;
  instruction_language: string;
  lesson_structure: LessonStructure;
  cefr_global: string;
  portfolio_items: PortfolioItemMeta[];
  final_test_skills: FinalTestSkillMeta[];
}

export interface CurriculumMeta {
  package: PackageInfo;
  rules: CurriculumRules;
  mbo_exam_requirements: MboExamRequirement[];
  levels: CurriculumLevelMeta[];
  levels_available: LevelId[];
}

// ---------- 2. Rubrics & placement_meta.json & rubrics_index.json ----------

export interface RubricBand {
  points: number;
  label: string;
  description: string;
}

export interface RubricCriterion {
  name: string;
  /** Present on level rubrics (a2/b1/b2/c1); omitted on placement rubrics (niveaumeting). */
  section?: RubricSection;
  max_points: number;
  bands: RubricBand[];
}

export interface BaseRubric {
  total_points: number;
  criteria: RubricCriterion[];
}

export interface IndexedRubric extends BaseRubric {
  id: string;
  title: string;
  linked_item_id: string;
  level_id: LevelId | 'niveaumeting';
}

export interface RubricsIndex {
  by_id: Record<string, IndexedRubric>;
  by_linked_item_id: Record<string, IndexedRubric>;
  levels_included: LevelId[];
}

export interface PlacementTrackMeta {
  id: PlacementTrackId;
  name: string;
  cefr_level: CefrCode;
  target_group: string;
  outcomes: PlacementOutcomes;
  reading: {
    duration_minutes: number;
    total_points: number;
    question_count: number;
  };
  listening: {
    duration_minutes: number;
    total_points: number;
    question_count: number;
    track_count: number;
  };
  writing: {
    duration_minutes: number;
    word_range: string;
    ai_policy: string;
    rubric: BaseRubric;
  };
  speaking: {
    duration_minutes: number;
    format: string;
    preparation_minutes: number;
    rubric: BaseRubric;
  };
}

export interface PlacementMeta {
  version: string;
  title: string;
  duration_weeks: number;
  scoring_rules: PlacementThresholds;
  tracks: PlacementTrackMeta[];
}

// ---------- 3. self_study_{lvl}.json & self_study_manifest.json ----------

export interface PracticeQuestion {
  id: string;
  type: QuestionType;
  prompt: string;
  points: number;
  answer: string;
  explanation: string;
  options?: string[];
  accepted_answers?: string[];
  audio_track_id?: string;
  section_label?: string;
}

export interface VocabWord {
  word: string;
  pos: VocabPos;
  definition_en: string;
  translation_nl: string;
  example: string;
}

export interface VocabularyUnit {
  id: string;
  part: string;
  unit_number: number;
  theme: string;
  words: VocabWord[];
  exercises: PracticeQuestion[];
}

export interface CollocationItem {
  phrase: string;
  category: CollocationCategory;
  meaning_en: string;
  translation_nl: string;
  example: string;
}

export interface CollocationLesson {
  lesson_number: number;
  title: string;
  collocations: CollocationItem[];
  exercises: PracticeQuestion[];
}

export interface CollocationModule {
  id: string;
  portfolio_item_id: string;
  track: string;
  title: string;
  lessons: CollocationLesson[];
}

export interface CommonMistake {
  wrong: string;
  right: string;
  why: string;
}

export interface GrammarUnit {
  id: string;
  portfolio_item_id: string;
  part: string;
  topic: string;
  explanation_en_md: string;
  explanation_nl_md?: string | null;
  examples: string[];
  common_mistakes: CommonMistake[];
  exercises: PracticeQuestion[];
  deepening_exercises?: PracticeQuestion[];
}

export interface ErkReadingSection {
  title: string;
  source_type: string;
  text: string;
  questions: PracticeQuestion[];
}

export interface ErkListeningSection {
  audio_track_id: string;
  instructions: string;
  questions: PracticeQuestion[];
}

export interface ErkSpeakingSection {
  prompt_md: string;
  useful_phrases: string[];
  task_format: string;
}

export interface ErkWritingSection {
  prompt_md: string;
  word_range: string;
  model_checklist: string[];
}

export interface ErkUnit {
  id: string;
  unit_number: number;
  title: string;
  theme: string;
  can_do_goal: string;
  reading: ErkReadingSection;
  listening: ErkListeningSection;
  speaking: ErkSpeakingSection;
  writing: ErkWritingSection;
}

export interface DialogueTurn {
  speaker: string;
  text: string;
  pause_after_ms?: number;
  repeat_pause_after_ms?: number;
}

export interface SelfStudyListeningTrack {
  id: string;
  purpose: 'practice_erk' | 'practice_dictation' | 'practice_basis';
  track_type: 'practice_listening' | 'dictation';
  student_self_study: true;
  title: string;
  audio_filename: string;
  audio_url: string;
  play_twice: boolean;
  speech_rate?: string;
  intro_pause_ms?: number;
  intro_text: string;
  repeat_prompt?: string;
  end_prompt?: string;
  speakers: Record<string, string>;
  dialogue: DialogueTurn[];
}

export interface ReadingListItem {
  title: string;
  author: string;
  approx_pages: number;
  genre: string;
  public_domain_eu: boolean;
  public_domain_global: boolean;
  availability_note: string;
}

export interface SelfStudyLevelData {
  level_id: LevelId;
  cefr_code: CefrCode;
  name: string;
  title: string;
  progression_label: string;
  instruction_language_mode: InstructionLanguageMode;
  instruction_language_note: string;
  vocabulary_units: VocabularyUnit[];
  collocation_modules: CollocationModule[];
  grammar_units: GrammarUnit[];
  grammar_enrichment_units?: GrammarUnit[];
  erk_units: ErkUnit[];
  listening_tracks: SelfStudyListeningTrack[];
  reading_list: ReadingListItem[];
}

export interface SelfStudyManifest {
  levels_available: LevelId[];
  allowed_audio: Partial<Record<LevelId, string[]>>;
}

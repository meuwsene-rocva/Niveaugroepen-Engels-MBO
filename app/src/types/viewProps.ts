// Shared top-level view prop contracts for Wave B2 parallel view workers & Wave B3 App integration.

import type {
  CurriculumMeta,
  LevelId,
  PlacementMeta,
  PlacementTrackId,
  RubricsIndex,
  SelfStudyLevelData,
} from './data';
import type {
  FlashcardStatus,
  PlacementStudentRecord,
  PortfolioStudentRecord,
  RoleMode,
  SelfStudyProgressState,
  SkillScores,
} from './state';

export interface PlacementNewStudentInput {
  name?: string;
  studentNumber?: string;
  group?: string;
  trackId?: PlacementTrackId;
  scores?: SkillScores;
}

export interface PlacementViewProps {
  roleMode: RoleMode;
  curriculum: CurriculumMeta;
  placementMeta: PlacementMeta;
  rubricsIndex: RubricsIndex;
  activeTrackId: PlacementTrackId;
  students: PlacementStudentRecord[];
  onActiveTrackChange: (trackId: PlacementTrackId) => void;
  onAddStudent: (initial?: PlacementNewStudentInput) => PlacementStudentRecord;
  onUpdateStudent: (id: string, patch: Partial<PlacementStudentRecord>) => void;
  onDeleteStudent: (id: string) => void;
  onImportStudents: (imported: PlacementStudentRecord[]) => void;
  onEnrollStudent: (studentId: string) => void;
}

export interface PortfolioViewProps {
  roleMode: RoleMode;
  curriculum: CurriculumMeta;
  rubricsIndex: RubricsIndex;
  students: PortfolioStudentRecord[];
  selectedStudentId: string | null;
  onSelectStudent: (studentId: string) => void;
  onUpdateStudent: (
    studentId: string,
    updater: (prev: PortfolioStudentRecord) => PortfolioStudentRecord,
  ) => void;
  onAddPortfolioStudent: (
    name: string,
    levelId: LevelId,
    meta?: { studentNumber?: string; group?: string },
  ) => PortfolioStudentRecord;
  onPromoteStudent: (studentId: string) => void;
}

export interface SelfStudyViewProps {
  roleMode: RoleMode;
  curriculum: CurriculumMeta;
  progress: SelfStudyProgressState;
  /** Optional overrides for tests; defaults to dynamic loader datasets. */
  selfStudyByLevel?: Record<LevelId, SelfStudyLevelData | null>;
  availableLevels?: LevelId[];
  onUpdateFlashcardMastery: (
    cardKey: string,
    nextStatus: FlashcardStatus,
    wasCorrect: boolean,
  ) => void;
  onRecordQuizResult: (quizKey: string, scorePct: number) => void;
  onMarkListeningCompleted: (trackId: string, completed?: boolean) => void;
}

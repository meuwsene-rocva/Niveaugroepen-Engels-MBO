import type { CefrCode, LevelId, ProgressionTargetCode } from '../../types/data';

type BadgeLevel = CefrCode | LevelId | ProgressionTargetCode;

export interface LevelBadgeProps {
  level: BadgeLevel;
  showName?: boolean;
  size?: 'sm' | 'md' | 'lg';
  className?: string;
}

interface LevelVisualStyle {
  code: 'A2' | 'B1' | 'B2' | 'C1' | 'C2';
  name: string;
  color: string;
  bg: string;
  border: string;
}

const LEVEL_STYLES: Record<'A2' | 'B1' | 'B2' | 'C1' | 'C2', LevelVisualStyle> = {
  A2: {
    code: 'A2',
    name: 'Starters',
    color: '#D97706',
    bg: '#FEF3C7',
    border: '#F59E0B',
  },
  B1: {
    code: 'B1',
    name: 'Apprentice',
    color: '#15803D',
    bg: '#DCFCE7',
    border: '#22C55E',
  },
  B2: {
    code: 'B2',
    name: 'Mastery',
    color: '#1D4ED8',
    bg: '#DBEAFE',
    border: '#3B82F6',
  },
  C1: {
    code: 'C1',
    name: 'Perfectionist',
    color: '#6D28D9',
    bg: '#EDE9FE',
    border: '#8B5CF6',
  },
  C2: {
    code: 'C2',
    name: 'Mastery+',
    color: '#1E3A5F',
    bg: '#EFF6FF',
    border: '#1E3A5F',
  },
};

function normalizeLevel(level: BadgeLevel): 'A2' | 'B1' | 'B2' | 'C1' | 'C2' {
  const upper = level.toUpperCase();
  if (upper === 'A2' || upper === 'B1' || upper === 'B2' || upper === 'C1' || upper === 'C2') {
    return upper;
  }
  return 'B1';
}

const SIZE_CLASSES: Record<'sm' | 'md' | 'lg', string> = {
  sm: 'px-2 py-0.5 text-xs',
  md: 'px-2.5 py-1 text-xs',
  lg: 'px-3 py-1.5 text-sm',
};

export function LevelBadge({
  level,
  showName = false,
  size = 'md',
  className = '',
}: LevelBadgeProps) {
  const style = LEVEL_STYLES[normalizeLevel(level)];

  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full border font-semibold tracking-tight whitespace-nowrap ${SIZE_CLASSES[size]} ${className}`.trim()}
      style={{
        color: style.color,
        backgroundColor: style.bg,
        borderColor: style.border,
      }}
    >
      <span>{style.code}</span>
      {showName ? <span className="font-medium opacity-90">· {style.name}</span> : null}
    </span>
  );
}

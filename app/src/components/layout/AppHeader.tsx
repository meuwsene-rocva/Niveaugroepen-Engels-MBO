import {
  BookOpen,
  ClipboardList,
  DatabaseBackup,
  Download,
  GraduationCap,
  RotateCcw,
  Trash2,
  Upload,
  UserCheck,
  X,
} from 'lucide-react';
import { type ChangeEvent, useState } from 'react';
import type { AppView, RoleMode } from '../../types/state';

export interface AppHeaderProps {
  activeView: AppView;
  roleMode: RoleMode;
  placementCount: number;
  portfolioCount: number;
  onViewChange: (view: AppView) => void;
  onRoleModeChange: (roleMode: RoleMode) => void;
  onLoadDemoCohort: () => void;
  onExportJsonBackup: () => void;
  onImportJsonBackup: (file: File) => void;
  onClearAllData: () => void;
}

const ROLE_BADGE_META: Record<
  RoleMode,
  { label: string; description: string; classes: string }
> = {
  docent: {
    label: 'Docentmodus',
    description: 'Volledig bewerkbaar',
    classes: 'border-emerald-200 bg-emerald-50 text-emerald-800',
  },
  student: {
    label: 'Studentmodus',
    description: 'Portfolio inzien & zelfstudie',
    classes: 'border-blue-200 bg-blue-50 text-blue-800',
  },
  slb: {
    label: "SLB'er-modus",
    description: 'Alleen-lezen overzicht & export',
    classes: 'border-indigo-200 bg-indigo-50 text-indigo-800',
  },
};

export function AppHeader({
  activeView,
  roleMode,
  placementCount,
  portfolioCount,
  onViewChange,
  onRoleModeChange,
  onLoadDemoCohort,
  onExportJsonBackup,
  onImportJsonBackup,
  onClearAllData,
}: AppHeaderProps) {
  const [confirmingClear, setConfirmingClear] = useState(false);

  const roleMeta = ROLE_BADGE_META[roleMode];

  const handleJsonFileChange = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    // Reset input immediately so re-importing the same filename always triggers onChange
    event.target.value = '';
    if (file) {
      onImportJsonBackup(file);
    }
  };

  const navItems: Array<{
    id: AppView;
    testId: string;
    label: string;
    badge?: number;
    icon: typeof ClipboardList;
  }> = [
    {
      id: 'placement',
      testId: 'nav-placement',
      label: 'Niveaumeting',
      badge: placementCount,
      icon: ClipboardList,
    },
    {
      id: 'portfolio',
      testId: 'nav-portfolio',
      label: 'Taalportfolio',
      badge: portfolioCount,
      icon: UserCheck,
    },
    {
      id: 'selfstudy',
      testId: 'nav-selfstudy',
      label: 'Zelfstudie',
      icon: BookOpen,
    },
  ];

  return (
    <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 shadow-xs backdrop-blur-xs print:hidden">
      {/* Accent Top Bar */}
      <div className="h-1 w-full" style={{ backgroundColor: '#1E3A5F' }} />

      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        {/* Primary Row: Brand + 3-View Navigation + Role Switcher */}
        <div className="flex flex-wrap items-center justify-between gap-3 py-3">
          {/* Brand Identity */}
          <div className="flex items-center gap-3">
            <div
              className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl text-white shadow-xs"
              style={{ backgroundColor: '#1E3A5F' }}
              aria-hidden="true"
            >
              <GraduationCap className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-base font-extrabold tracking-tight text-slate-900 sm:text-lg">
                Engels op Niveau
              </h1>
              <p className="text-xs font-medium text-slate-500">
                MBO Niveaugroepenpakket · ERK A2–C1
              </p>
            </div>
          </div>

          {/* 3-View Navigation */}
          <nav
            aria-label="Hoofdnavigatie"
            className="flex flex-wrap items-center gap-1 rounded-xl border border-slate-200 bg-slate-100/80 p-1"
          >
            {navItems.map((item) => {
              const Icon = item.icon;
              const isActive = activeView === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  data-testid={item.testId}
                  aria-current={isActive ? 'page' : undefined}
                  onClick={() => onViewChange(item.id)}
                  className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition-all sm:px-3.5 sm:text-sm ${
                    isActive
                      ? 'text-white shadow-xs'
                      : 'text-slate-700 hover:bg-white/80 hover:text-slate-900'
                  }`}
                  style={isActive ? { backgroundColor: '#1E3A5F' } : undefined}
                >
                  <Icon className="h-4 w-4 shrink-0" />
                  <span>{item.label}</span>
                  {item.badge !== undefined ? (
                    <span
                      className={`rounded-full px-1.5 py-0.5 text-[10px] font-bold tabular-nums ${
                        isActive
                          ? 'bg-white/20 text-white'
                          : 'bg-slate-200 text-slate-700'
                      }`}
                    >
                      {item.badge}
                    </span>
                  ) : null}
                </button>
              );
            })}
          </nav>

          {/* Role Perspective Selector + Active Role Pill */}
          <div className="flex flex-wrap items-center gap-2">
            <label htmlFor="app-role-switcher" className="sr-only">
              Rolweergave
            </label>
            <select
              id="app-role-switcher"
              data-testid="role-switcher"
              aria-label="Rolweergave"
              value={roleMode}
              onChange={(event) => onRoleModeChange(event.target.value as RoleMode)}
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-900 shadow-xs transition focus:border-[#1E3A5F] focus:ring-2 focus:ring-[#1E3A5F]/20 focus:outline-none sm:text-sm"
            >
              <option value="docent">Docent</option>
              <option value="student">Student</option>
              <option value="slb">SLB</option>
            </select>

            <span
              className={`hidden items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-semibold md:inline-flex ${roleMeta.classes}`}
              title={`${roleMeta.label}: ${roleMeta.description}`}
            >
              <span>{roleMeta.label}</span>
            </span>
          </div>
        </div>

        {/* Compact Local Data Utility Bar */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 py-2 text-xs">
          <div className="flex items-center gap-1.5 text-slate-500">
            <DatabaseBackup className="h-3.5 w-3.5 shrink-0 text-slate-400" />
            <span>
              Lokale browseropslag ·{' '}
              <span className="font-medium text-slate-700">{roleMeta.description}</span>
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              onClick={() => {
                setConfirmingClear(false);
                onLoadDemoCohort();
              }}
              className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-slate-50 px-2.5 py-1 font-semibold text-slate-700 transition hover:border-slate-300 hover:bg-slate-100"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              <span>Democohort laden</span>
            </button>

            <button
              type="button"
              onClick={onExportJsonBackup}
              className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-white px-2.5 py-1 font-semibold text-slate-700 transition hover:border-slate-300 hover:bg-slate-50"
            >
              <Download className="h-3.5 w-3.5" />
              <span>JSON back-up</span>
            </button>

            <label className="inline-flex cursor-pointer items-center gap-1 rounded-md border border-slate-200 bg-white px-2.5 py-1 font-semibold text-slate-700 transition hover:border-slate-300 hover:bg-slate-50">
              <Upload className="h-3.5 w-3.5" />
              <span>JSON herstellen</span>
              <input
                type="file"
                accept=".json,application/json"
                aria-label="JSON herstellen"
                onChange={handleJsonFileChange}
                className="sr-only"
              />
            </label>

            {confirmingClear ? (
              <div className="inline-flex items-center gap-1 rounded-md border border-red-300 bg-red-50 px-2 py-0.5 text-red-900">
                <span className="font-semibold">Zeker weten?</span>
                <button
                  type="button"
                  onClick={() => {
                    setConfirmingClear(false);
                    onClearAllData();
                  }}
                  className="rounded bg-red-700 px-2 py-0.5 font-semibold text-white hover:bg-red-800"
                >
                  Bevestig wissen
                </button>
                <button
                  type="button"
                  aria-label="Wissen annuleren"
                  onClick={() => setConfirmingClear(false)}
                  className="rounded p-0.5 text-red-700 hover:bg-red-100"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            ) : (
              <button
                type="button"
                onClick={() => setConfirmingClear(true)}
                className="inline-flex items-center gap-1 rounded-md border border-red-200 bg-white px-2.5 py-1 font-semibold text-red-700 transition hover:border-red-300 hover:bg-red-50"
              >
                <Trash2 className="h-3.5 w-3.5" />
                <span>Wis gegevens</span>
              </button>
            )}
          </div>
        </div>
      </div>
    </header>
  );
}

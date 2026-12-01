import { ShieldCheck } from 'lucide-react';
import { STORAGE_KEY } from '../../domain/storage';

export function AppFooter() {
  return (
    <footer className="mt-12 border-t border-slate-200 bg-white py-5 text-xs text-slate-600 print:hidden">
      <div className="mx-auto flex max-w-7xl flex-col gap-2 px-4 sm:flex-row sm:items-center sm:justify-between sm:px-6 lg:px-8">
        <div className="space-y-0.5">
          <p className="font-semibold text-slate-800">
            Engels op Niveau — MBO Niveaugroepenpakket (ERK A2, B1, B2 &amp; C1)
          </p>
          <p className="text-slate-600">
            Lesmateriaal: CC BY-SA 4.0 · Software: MIT · 100% Eigen &amp; Rechtenvrij
          </p>
        </div>

        <div className="flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-[11px] text-slate-600">
          <ShieldCheck className="h-4 w-4 shrink-0 text-[#1E3A5F]" />
          <span>
            Gegevens worden uitsluitend lokaal in je browser opgeslagen onder{' '}
            <code className="rounded bg-slate-200/80 px-1 py-0.5 font-mono text-[10px] text-slate-800">
              {STORAGE_KEY}
            </code>
          </span>
        </div>
      </div>
    </footer>
  );
}

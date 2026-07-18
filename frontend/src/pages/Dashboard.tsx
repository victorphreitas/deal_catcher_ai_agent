import { useState } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../hooks/useAuth";
import { useScanStream } from "../hooks/useScanStream";
import { ConfigPanel } from "../components/ConfigPanel";
import { StepIndicator } from "../components/StepIndicator";
import { LiveLogStream } from "../components/LiveLogStream";
import { CompanyCard } from "../components/CompanyCard";
import { SelectionActionBar } from "../components/SelectionActionBar";
import type { CompanyResult } from "../types/api";

// Shared grid template — must stay in sync with CompanyCard's row grid
export const DEAL_GRID = "grid-cols-[2.5rem_3rem_1fr_5.5rem_10rem_10rem_3rem]";

export default function Dashboard() {
  const { user, isAdmin, signOut } = useAuth();
  const {
    status,
    currentStep,
    logs,
    companies,
    progress,
    errorMessage,
    totalMatches,
    currentPage,
    startScan,
    reset,
    goToPage,
  } = useScanStream();

  // ── Curated selection (independent of useScanStream — survives page nav) ──
  const [selected, setSelected] = useState<Map<string, CompanyResult>>(new Map());

  function toggleSelect(company: CompanyResult) {
    setSelected((prev) => {
      const next = new Map(prev);
      if (next.has(company.company_id)) next.delete(company.company_id);
      else next.set(company.company_id, company);
      return next;
    });
  }

  function selectAllOnPage() {
    setSelected((prev) => {
      const next = new Map(prev);
      companies.forEach((c) => next.set(c.company_id, c));
      return next;
    });
  }

  function deselectAllOnPage() {
    setSelected((prev) => {
      const next = new Map(prev);
      companies.forEach((c) => next.delete(c.company_id));
      return next;
    });
  }

  function clearSelection() {
    setSelected(new Map());
  }

  function handleReset() {
    clearSelection();
    reset();
  }

  const allOnPageSelected =
    companies.length > 0 && companies.every((c) => selected.has(c.company_id));
  const someOnPageSelected = companies.some((c) => selected.has(c.company_id));

  const isActive = status === "running" || status === "starting";
  const totalPages = totalMatches > 0 ? Math.ceil(totalMatches / 50) : 1;

  return (
    <div className="flex flex-col h-screen bg-base text-slate-100 overflow-hidden">
      {/* ── App header ─────────────────────────────────────────────────────── */}
      <header
        className="flex shrink-0 items-center justify-between
                         border-b border-slate-800 px-6 h-10
                         bg-surface/80 backdrop-blur-sm"
      >
        <div className="flex items-center gap-3">
          <span className="text-[11px] font-bold tracking-[0.22em] uppercase text-brand select-none">
            ◈ DealCatcher
          </span>
          <span className="hidden sm:block text-[10px] text-slate-600">
            M&amp;A-Krisenradar
          </span>
        </div>

        <div className="flex items-center gap-4">
          <span className="hidden sm:block text-[10px] text-slate-600">
            {user?.email}
          </span>
          {isAdmin && (
            <Link
              to="/admin"
              className="text-[10px] font-semibold text-slate-500 hover:text-brand transition-colors"
            >
              Admin ↗
            </Link>
          )}
          <button
            onClick={signOut}
            className="text-[10px] font-semibold text-slate-600 hover:text-slate-400 transition-colors"
          >
            Abmelden
          </button>
        </div>
      </header>

      {/* ── Command Ribbon ─────────────────────────────────────────────────── */}
      {/* relative so the advanced drawer (absolute top-full) stays in this stacking context */}
      <div className="relative z-40 shrink-0">
        <ConfigPanel scanStatus={status} onStartScan={startScan} />
      </div>

      {/* ── Main results area ──────────────────────────────────────────────── */}
      <main className="flex-1 overflow-y-auto">
        <div className="mx-auto max-w-screen-2xl px-6 py-5">
          {/* Idle state */}
          {status === "idle" && (
            <div className="flex flex-col items-center justify-center py-32 text-center animate-fade-in">
              <div className="mb-5 text-5xl opacity-10 select-none">◈</div>
              <h2 className="text-base font-semibold gradient-text mb-2">
                Bereit zur Analyse
              </h2>
              <p className="text-sm text-slate-600 max-w-xs leading-relaxed">
                Zielparameter oben konfigurieren und{" "}
                <strong className="text-slate-500 font-semibold">
                  Scan starten
                </strong>
                {" "}drücken.
              </p>
            </div>
          )}

          {/* Connecting */}
          {status === "starting" && (
            <div className="flex items-center gap-3 py-10 animate-fade-in">
              <span className="h-4 w-4 animate-spin rounded-full border-2 border-brand/30 border-t-brand" />
              <span className="text-sm text-slate-500">
                Verbindung zum Scan-Stream wird hergestellt…
              </span>
            </div>
          )}

          {/* Live scan UI */}
          {(isActive || status === "done") && (
            <div className="mb-5 space-y-3">
              <StepIndicator currentStep={currentStep} status={status} />
              <LiveLogStream logs={logs} progress={progress} />
            </div>
          )}

          {/* Error */}
          {status === "error" && (
            <div
              className="rounded-card border border-crisis-acute/25 bg-crisis-acute/5
                            px-5 py-4 mb-5 animate-fade-in"
            >
              <p className="text-sm font-semibold text-crisis-acute mb-1">
                Scan-Fehler
              </p>
              <p className="text-xs text-crisis-acute/70 leading-relaxed">
                {errorMessage}
              </p>
              <button
                onClick={handleReset}
                className="mt-3 text-xs text-slate-500 hover:text-brand transition-colors"
              >
                Zurücksetzen →
              </button>
            </div>
          )}

          {/* Empty complete */}
          {status === "done" && companies.length === 0 && (
            <div className="rounded-card border border-crisis-stable/25 bg-crisis-stable/5 px-5 py-4 mb-5">
              <p className="text-sm font-semibold text-crisis-stable">
                ✓ Scan abgeschlossen — keine Unternehmen entsprechen den aktiven Filtern für diese Seite.
              </p>
              <button
                onClick={handleReset}
                className="mt-2 text-xs text-slate-500 hover:text-brand transition-colors"
              >
                Zurücksetzen →
              </button>
            </div>
          )}

          {/* ── Deal table ──────────────────────────────────────────────────── */}
          {companies.length > 0 && (
            <div className="rounded-card border border-slate-800 overflow-hidden">
              {/* Table meta row */}
              <div
                className="flex items-center justify-between px-4 py-2 border-b border-slate-800
                              bg-surface/60"
              >
                <p className="text-[9px] font-bold tracking-widest uppercase text-slate-600">
                  {isActive
                    ? `${companies.length} Analysiert — Scan läuft`
                    : totalMatches > 0
                      ? `Seite ${currentPage} von ${totalPages} · ${totalMatches.toLocaleString()} Treffer gesamt`
                      : `${companies.length} Unternehmen · Nach Krisenindex sortiert`}
                </p>
                {status === "done" && (
                  <button
                    onClick={handleReset}
                    className="text-[9px] font-semibold text-slate-600 hover:text-brand
                               uppercase tracking-widest transition-colors"
                  >
                    Neuer Scan →
                  </button>
                )}
              </div>

              {/* Column headers */}
              <div
                className={`grid ${DEAL_GRID} border-b border-slate-800 bg-slate-950/40`}
              >
                <div className="h-8 flex items-center justify-center">
                  <input
                    type="checkbox"
                    checked={allOnPageSelected}
                    ref={(el) => {
                      if (el) el.indeterminate = someOnPageSelected && !allOnPageSelected;
                    }}
                    onChange={() =>
                      allOnPageSelected ? deselectAllOnPage() : selectAllOnPage()
                    }
                    aria-label="Alle auf dieser Seite auswählen"
                    className="h-3.5 w-3.5 rounded-sm border-slate-700 bg-slate-900
                               text-brand accent-brand cursor-pointer
                               focus:ring-1 focus:ring-brand/50 focus:ring-offset-0"
                  />
                </div>
                <ColHd center>#</ColHd>
                <ColHd>Unternehmen</ColHd>
                <ColHd center>Score</ColHd>
                <ColHd>Kategorie</ColHd>
                <ColHd right>Jahresergebnis</ColHd>
                <div />
              </div>

              {/* Rows */}
              {companies.map((company) => (
                <CompanyCard
                  key={company.company_id}
                  company={company}
                  selected={selected.has(company.company_id)}
                  onToggleSelect={() => toggleSelect(company)}
                />
              ))}

              {/* ── Pagination strip ───────────────────────────────────────── */}
              {status === "done" && totalPages > 1 && (
                <div
                  className="flex items-center justify-between px-4 py-3
                                border-t border-slate-800 bg-surface/40"
                >
                  <button
                    onClick={() => goToPage(currentPage - 1)}
                    disabled={currentPage <= 1}
                    className="px-3 py-1.5 rounded border text-[10px] font-semibold
                               transition-colors
                               enabled:border-slate-700 enabled:text-slate-400
                               enabled:hover:border-brand enabled:hover:text-brand
                               disabled:border-slate-800 disabled:text-slate-700
                               disabled:cursor-not-allowed"
                  >
                    ← Vorherige
                  </button>

                  <span className="text-[9px] font-mono tabular-nums text-slate-500">
                    Seite {currentPage} von {totalPages}
                    <span className="mx-2 text-slate-700">·</span>
                    {totalMatches.toLocaleString()} Treffer gesamt
                  </span>

                  <button
                    onClick={() => goToPage(currentPage + 1)}
                    disabled={currentPage >= totalPages}
                    className="px-3 py-1.5 rounded border text-[10px] font-semibold
                               transition-colors
                               enabled:border-slate-700 enabled:text-slate-400
                               enabled:hover:border-brand enabled:hover:text-brand
                               disabled:border-slate-800 disabled:text-slate-700
                               disabled:cursor-not-allowed"
                  >
                    Nächste →
                  </button>
                </div>
              )}
            </div>
          )}
        </div>
      </main>

      {selected.size > 0 && (
        <SelectionActionBar
          companies={Array.from(selected.values())}
          onClear={clearSelection}
        />
      )}
    </div>
  );
}

function ColHd({
  children,
  center,
  right,
}: {
  children?: React.ReactNode;
  center?: boolean;
  right?: boolean;
}) {
  return (
    <div
      className={`h-8 flex items-center px-3
                     text-[9px] font-bold tracking-widest uppercase text-slate-600
                     ${center ? "justify-center" : right ? "justify-end" : ""}`}
    >
      {children}
    </div>
  );
}

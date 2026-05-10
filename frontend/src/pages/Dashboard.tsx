import { Link } from 'react-router-dom';
import { useAuth } from '../hooks/useAuth';
import { useScanStream } from '../hooks/useScanStream';
import { ConfigPanel } from '../components/ConfigPanel';
import { StepIndicator } from '../components/StepIndicator';
import { LiveLogStream } from '../components/LiveLogStream';
import { CompanyCard } from '../components/CompanyCard';
import type { ApiConfig } from '../types/api';

export default function Dashboard() {
  const { user, isAdmin, signOut } = useAuth();
  const {
    status, currentStep,
    logs, companies, progress, errorMessage,
    startScan, reset,
  } = useScanStream();

  function handleStartScan(config: Partial<ApiConfig>) {
    startScan(config);
  }

  const isActive = status === 'running' || status === 'starting';

  return (
    <div className="flex flex-col h-screen bg-base text-white overflow-hidden">

      {/* ── Top header ─────────────────────────────────────────────────── */}
      <header className="flex shrink-0 items-center justify-between border-b border-brand/10 px-6 h-14">
        <div className="flex items-center gap-3">
          <span className="pill bg-brand/10 border border-brand/20 text-brand text-[9px]">
            ◈ DEAL CATCHER
          </span>
          <span className="hidden sm:block text-[10px] text-footer">
            Distressed M&amp;A Intelligence
          </span>
        </div>

        <div className="flex items-center gap-3">
          <span className="text-xs text-muted hidden sm:block">{user?.email}</span>
          {isAdmin && (
            <Link
              to="/admin"
              className="rounded-lg border border-brand/15 px-3 py-1.5 text-xs font-semibold
                         text-brand hover:bg-brand/10 hover:border-brand/30 transition-colors"
            >
              Admin ↗
            </Link>
          )}
          <button
            onClick={signOut}
            className="rounded-lg border border-brand/15 px-3 py-1.5 text-xs font-semibold
                       text-muted hover:text-brand hover:border-brand/30 transition-colors"
          >
            Sign out
          </button>
        </div>
      </header>

      {/* ── Body ───────────────────────────────────────────────────────── */}
      <div className="flex flex-1 overflow-hidden">

        {/* ── Left sidebar: config ───────────────────────────────────── */}
        <aside className="w-80 shrink-0 border-r border-brand/10 overflow-hidden flex flex-col">
          <div className="px-5 pt-5 pb-3 border-b border-brand/10">
            <p className="text-[10px] font-bold tracking-widest uppercase text-muted">
              Scan Configuration
            </p>
          </div>
          <div className="flex-1 overflow-hidden">
            <ConfigPanel scanStatus={status} onStartScan={handleStartScan} />
          </div>
        </aside>

        {/* ── Main content ───────────────────────────────────────────── */}
        <main className="flex-1 overflow-y-auto">
          <div className="max-w-4xl mx-auto px-6 py-6 space-y-6">

            {/* IDLE — welcome state */}
            {status === 'idle' && (
              <div className="flex flex-col items-center justify-center py-24 text-center animate-fade-in">
                <div className="mb-4 text-5xl opacity-30">◈</div>
                <h2 className="text-xl font-bold gradient-text mb-2">
                  Ready to Hunt
                </h2>
                <p className="text-sm text-muted max-w-sm">
                  Configure your search parameters in the panel on the left,
                  then press <strong className="text-white/70">Start Scan</strong> to
                  fetch and analyze distressed German Mittelstand companies.
                </p>
              </div>
            )}

            {/* STARTING — brief connecting state */}
            {status === 'starting' && (
              <div className="flex items-center gap-3 py-8 animate-fade-in">
                <span className="h-5 w-5 animate-spin rounded-full border-2 border-brand/30 border-t-brand" />
                <span className="text-sm text-muted">Connecting to scan stream…</span>
              </div>
            )}

            {/* RUNNING or DONE — live scan UI */}
            {(isActive || status === 'done') && (
              <>
                <StepIndicator currentStep={currentStep} status={status} />
                <LiveLogStream logs={logs} progress={progress} />
              </>
            )}

            {/* ERROR state */}
            {status === 'error' && (
              <div className="rounded-card border border-crisis-acute/30 bg-crisis-acute/5 px-5 py-4 animate-fade-in">
                <p className="text-sm font-semibold text-crisis-acute mb-1">Scan Error</p>
                <p className="text-xs text-crisis-acute/80">{errorMessage}</p>
                <div className="mt-4 flex gap-3">
                  <button
                    onClick={reset}
                    className="rounded-lg border border-crisis-acute/30 px-4 py-2 text-xs
                               font-semibold text-crisis-acute hover:bg-crisis-acute/10 transition-colors"
                  >
                    Clear & Reset
                  </button>
                </div>
              </div>
            )}

            {/* DONE banner */}
            {status === 'done' && companies.length === 0 && (
              <div className="rounded-card border border-crisis-stable/30 bg-crisis-stable/5 px-5 py-4">
                <p className="text-sm font-semibold text-crisis-stable">
                  ✓ Scan complete — no companies matched the filters for this page.
                </p>
                <button
                  onClick={reset}
                  className="mt-3 text-xs text-muted hover:text-brand transition-colors"
                >
                  Reset to run again →
                </button>
              </div>
            )}

            {/* Company results (stream in as they arrive) */}
            {companies.length > 0 && (
              <div className="space-y-4">
                <div className="flex items-center justify-between">
                  <p className="text-[10px] font-bold tracking-widest uppercase text-muted">
                    {isActive
                      ? `Results — ${companies.length} analyzed so far…`
                      : `${companies.length} Companies Ranked by Crisis Score`}
                  </p>
                  {status === 'done' && (
                    <button
                      onClick={reset}
                      className="text-[10px] font-semibold text-muted hover:text-brand
                                 transition-colors tracking-widest uppercase"
                    >
                      New Scan →
                    </button>
                  )}
                </div>

                {companies.map(company => (
                  <CompanyCard key={company.company_id} company={company} />
                ))}
              </div>
            )}
          </div>
        </main>
      </div>
    </div>
  );
}

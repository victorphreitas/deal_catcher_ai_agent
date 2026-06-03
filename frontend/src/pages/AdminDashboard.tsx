/**
 * AdminDashboard — Infrastructure Control Center
 *
 * Three sections mirroring the legacy Streamlit Tab 4 (admin-only):
 *   1. API Provider Status  — OpenRegister meta, rate limits, raw headers
 *   2. Credit Allocation    — usage metrics + calibration form
 *   3. VIP Whitelist        — authorized signup emails management
 */
import { type ChangeEvent, type FormEvent, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import client from '../api/client';

// ── API types (inline — admin-only, no need to export) ────────────────────────

interface InfraStatus {
  provider: string;
  api_base_url: string;
  last_endpoint: string | null;
  http_status: number | null;
  last_updated_iso: string | null;
  last_seen_age: string;
  rate_status_label: string;
  rate_status_color: string;
  rate_limit_total: number | null;
  rate_limit_remaining: number | null;
  raw_headers: Record<string, string> | null;
}

interface CreditLedger {
  total_credits: number;
  manual_offset: number;
  tracked_used: number;
  credits_used: number;
  credits_remaining: number;
  used_pct: number;
  exhausted: boolean;
}

// ── Sub-components ────────────────────────────────────────────────────────────

function SectionHeader({ title }: { title: string }) {
  return (
    <div className="flex items-center gap-3 mb-5">
      <span className="text-[10px] font-bold tracking-[0.2em] uppercase text-muted whitespace-nowrap">
        {title}
      </span>
      <span className="flex-1 h-px bg-brand/10" />
    </div>
  );
}

function StatCard({
  label, value, sub, valueColor = 'text-white',
}: {
  label: string; value: string; sub?: string; valueColor?: string;
}) {
  return (
    <div className="rounded-lg border border-brand/10 bg-surface px-4 py-3">
      <p className="text-[9px] font-bold tracking-[0.18em] uppercase text-footer mb-2">{label}</p>
      <p className={`font-mono text-lg font-medium leading-none ${valueColor}`}>{value}</p>
      {sub && <p className="mt-1.5 text-[10px] text-footer">{sub}</p>}
    </div>
  );
}

function ProgressBar({ pct, color = 'bg-brand' }: { pct: number; color?: string }) {
  return (
    <div className="h-1.5 w-full rounded-full bg-white/5 overflow-hidden">
      <div
        className={`h-full rounded-full transition-all duration-500 ${color}`}
        style={{ width: `${Math.min(pct * 100, 100).toFixed(1)}%` }}
      />
    </div>
  );
}

type SaveState    = 'idle' | 'saving' | 'saved' | 'error';
type UploadState  = 'idle' | 'uploading' | 'done' | 'error';

interface IngestionResult {
  rows_ingested: number;
  rows_skipped: number;
  unmapped_columns: string[];
}

function SaveFeedback({ state }: { state: SaveState }) {
  if (state === 'saved') return (
    <p className="text-[10px] text-crisis-stable animate-fade-in">✓ Gespeichert.</p>
  );
  if (state === 'error') return (
    <p className="text-[10px] text-crisis-acute animate-fade-in">✕ Speichern fehlgeschlagen — Verbindung prüfen.</p>
  );
  return null;
}

// ── Main page ─────────────────────────────────────────────────────────────────

export default function AdminDashboard() {
  const [infra, setInfra]     = useState<InfraStatus | null>(null);
  const [credits, setCredits] = useState<CreditLedger | null>(null);
  const [whitelist, setWl]    = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadErr, setLoadErr] = useState(false);

  // Credit calibration form
  const [totalPlan, setTotalPlan]   = useState(0);
  const [priorSpend, setPriorSpend] = useState(0);
  const [saveCred, setSaveCred]     = useState<SaveState>('idle');

  // Whitelist form
  const [wlText, setWlText]         = useState('');
  const [quickAdd, setQuickAdd]     = useState('');
  const [saveWl, setSaveWl]         = useState<SaveState>('idle');

  // Raw headers toggle
  const [headersOpen, setHeadersOpen] = useState(false);

  // North Data CSV ingestion
  const [csvFile, setCsvFile]             = useState<File | null>(null);
  const [uploadState, setUploadState]     = useState<UploadState>('idle');
  const [ingestionResult, setIngResult]   = useState<IngestionResult | null>(null);
  const [uploadError, setUploadError]     = useState('');
  const fileInputRef                      = useRef<HTMLInputElement>(null);

  useEffect(() => {
    Promise.all([
      client.get<InfraStatus>('/api/admin/infra'),
      client.get<CreditLedger>('/api/admin/credits'),
      client.get<{ emails: string[]; count: number }>('/api/admin/whitelist'),
    ])
      .then(([infraRes, creditRes, wlRes]) => {
        setInfra(infraRes.data);
        setCredits(creditRes.data);
        setTotalPlan(creditRes.data.total_credits);
        setPriorSpend(creditRes.data.manual_offset);
        setWl(wlRes.data.emails);
        setWlText(wlRes.data.emails.join('\n'));
      })
      .catch(() => setLoadErr(true))
      .finally(() => setLoading(false));
  }, []);

  async function handleSaveCredits(e: FormEvent) {
    e.preventDefault();
    setSaveCred('saving');
    try {
      const { data } = await client.patch<CreditLedger>('/api/admin/credits', {
        total_credits: totalPlan,
        manual_offset: priorSpend,
      });
      setCredits(data);
      setSaveCred('saved');
      setTimeout(() => setSaveCred('idle'), 3000);
    } catch {
      setSaveCred('error');
      setTimeout(() => setSaveCred('idle'), 3000);
    }
  }

  async function handleSaveWhitelist(e: FormEvent) {
    e.preventDefault();
    setSaveWl('saving');
    const lines = wlText.split('\n').map(l => l.trim()).filter(Boolean);
    if (quickAdd.trim()) lines.push(quickAdd.trim());
    try {
      const { data } = await client.put<{ emails: string[]; count: number }>(
        '/api/admin/whitelist',
        { emails: lines },
      );
      setWl(data.emails);
      setWlText(data.emails.join('\n'));
      setQuickAdd('');
      setSaveWl('saved');
      setTimeout(() => setSaveWl('idle'), 3000);
    } catch {
      setSaveWl('error');
      setTimeout(() => setSaveWl('idle'), 3000);
    }
  }

  async function handleUploadCsv(e: FormEvent) {
    e.preventDefault();
    if (!csvFile) return;

    setUploadState('uploading');
    setIngResult(null);
    setUploadError('');

    const form = new FormData();
    form.append('file', csvFile);

    try {
      // Remove the default application/json Content-Type so Axios sets
      // multipart/form-data with the correct boundary automatically.
      const { data } = await client.post<IngestionResult>(
        '/api/admin/upload-north-data',
        form,
        { headers: { 'Content-Type': undefined } },
      );
      setIngResult(data);
      setUploadState('done');
      setCsvFile(null);
      if (fileInputRef.current) fileInputRef.current.value = '';
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { detail?: string } } })
          ?.response?.data?.detail ?? 'Upload fehlgeschlagen — Server-Logs prüfen.';
      setUploadError(detail);
      setUploadState('error');
    }
  }

  // ── Render ──────────────────────────────────────────────────────────────────

  return (
    <div className="flex flex-col min-h-screen bg-base text-white">

      {/* Header */}
      <header className="flex shrink-0 items-center justify-between border-b border-brand/10 px-6 h-14">
        <div className="flex items-center gap-3">
          <span className="pill bg-brand/10 border border-brand/20 text-brand text-[9px]">
            ◈ ADMIN
          </span>
          <span className="text-sm font-bold gradient-text">Infrastruktur-Kontrollzentrum</span>
        </div>
        <Link
          to="/"
          className="rounded-lg border border-brand/15 px-3 py-1.5 text-xs font-semibold
                     text-muted hover:text-brand hover:border-brand/30 transition-colors"
        >
          ← Dashboard
        </Link>
      </header>

      {/* Body */}
      <main className="flex-1 overflow-y-auto">
        <div className="max-w-3xl mx-auto px-6 py-8 space-y-10">

          {loading && (
            <div className="flex items-center gap-3 py-16">
              <span className="h-5 w-5 animate-spin rounded-full border-2 border-brand/30 border-t-brand" />
              <span className="text-sm text-muted">Infrastrukturdaten werden geladen…</span>
            </div>
          )}

          {loadErr && !loading && (
            <div className="rounded-card border border-crisis-acute/30 bg-crisis-acute/5 px-5 py-4">
              <p className="text-sm font-semibold text-crisis-acute">
                Admin-Daten konnten nicht geladen werden. Bitte als Administrator angemeldet sein.
              </p>
            </div>
          )}

          {!loading && !loadErr && (
            <>
              {/* ── Section 1: API Provider Status ───────────────────────── */}
              <section>
                <SectionHeader title="Primärer Datenanbieter" />

                <div className="grid grid-cols-3 gap-3 mb-5">
                  <StatCard label="Anbieter" value={infra?.provider ?? '—'} />
                  <StatCard
                    label="API-Status"
                    value={infra?.rate_status_label ?? 'UNKNOWN'}
                    valueColor={
                      infra?.rate_status_label === 'HEALTHY'   ? 'text-[#00c8e0]' :
                      infra?.rate_status_label === 'CAUTION'   ? 'text-[#e8a020]' :
                      infra?.rate_status_label === 'EXHAUSTED' ? 'text-crisis-acute' :
                      'text-footer'
                    }
                  />
                  <StatCard
                    label="Letzter erfasster Aufruf"
                    value={infra?.last_seen_age ?? '—'}
                    sub={infra?.last_endpoint ?? undefined}
                  />
                </div>

                {/* Rate limits */}
                {infra?.rate_limit_total != null && infra.rate_limit_remaining != null ? (
                  <div className="space-y-2">
                    <p className="text-[10px] font-mono text-footer">
                      {infra.rate_limit_remaining.toLocaleString()} verbleibend von{' '}
                      {infra.rate_limit_total.toLocaleString()} Anfragen in diesem Zeitfenster
                    </p>
                    <ProgressBar
                      pct={1 - infra.rate_limit_remaining / infra.rate_limit_total}
                      color={
                        infra.rate_limit_remaining / infra.rate_limit_total > 0.2
                          ? 'bg-[#00c8e0]'
                          : 'bg-crisis-acute'
                      }
                    />
                  </div>
                ) : (
                  <p className="text-[10px] font-mono text-footer">
                    Ratenlimit-Daten noch nicht verfügbar — Scan starten.
                  </p>
                )}

                {/* Raw headers expander */}
                {infra?.raw_headers && (
                  <div className="mt-4">
                    <button
                      type="button"
                      onClick={() => setHeadersOpen(v => !v)}
                      className="text-[10px] font-semibold tracking-widest uppercase text-footer
                                 hover:text-brand transition-colors"
                    >
                      Rohe Antwortheader · Letzter Live-Aufruf {headersOpen ? '−' : '+'}
                    </button>
                    {headersOpen && (
                      <pre className="mt-2 rounded-lg border border-brand/10 bg-surface px-4 py-3
                                      text-[10px] font-mono text-white/60 whitespace-pre-wrap
                                      max-h-48 overflow-y-auto animate-fade-in">
                        {Object.entries(infra.raw_headers)
                          .map(([k, v]) => `${k}: ${v}`)
                          .join('\n')}
                      </pre>
                    )}
                  </div>
                )}
              </section>

              <div className="h-px bg-brand/10" />

              {/* ── Section 2: Credit Allocation ─────────────────────────── */}
              <section>
                <SectionHeader title="Monatliches Kreditkontingent" />

                {credits && credits.total_credits > 0 ? (
                  <>
                    <div className="grid grid-cols-3 gap-3 mb-4">
                      <StatCard
                        label="Verbrauchte Credits"
                        value={credits.credits_used.toLocaleString()}
                        sub={`${credits.manual_offset.toLocaleString()} frühere Ausgaben · ${credits.tracked_used.toLocaleString()} in dieser Sitzung`}
                        valueColor="text-[#e8a020]"
                      />
                      <StatCard
                        label="Verbleibende Credits"
                        value={credits.credits_remaining.toLocaleString()}
                        sub={`von ${credits.total_credits.toLocaleString()} monatlich`}
                        valueColor="text-[#00c8e0]"
                      />
                      <StatCard
                        label="Auslastung"
                        value={`${(credits.used_pct * 100).toFixed(1)}%`}
                        sub="des monatlichen Plans"
                      />
                    </div>

                    <ProgressBar
                      pct={credits.used_pct}
                      color={credits.used_pct > 0.85 ? 'bg-crisis-acute' : 'bg-brand'}
                    />

                    {credits.used_pct > 0.85 && (
                      <p className="mt-2 text-[10px] text-[#e8a020]">
                        ⚠ Kreditauslastung über 85 %. Bitte Scan-Häufigkeit anpassen.
                      </p>
                    )}
                  </>
                ) : (
                  <p className="text-[10px] font-mono text-footer mb-4">
                    Kreditkonto nicht initialisiert. Gesamtplan und aktuelle Ausgaben unten festlegen.
                  </p>
                )}

                {/* Calibration form */}
                <div className="mt-6">
                  <p className="text-[10px] font-mono text-footer leading-relaxed mb-4">
                    OpenRegister stellt keine Kreditdaten in API-Headern bereit.
                    Gesamtplan und bereits verbrauchte Credits (aus dem OpenRegister-Dashboard)
                    eintragen, um den Zähler aktuell zu halten.
                  </p>
                  <form onSubmit={handleSaveCredits} className="space-y-4">
                    <div className="grid grid-cols-2 gap-3">
                      <div>
                        <label className="mb-1.5 block text-xs font-semibold tracking-widest uppercase text-muted">
                          Monatliches Kreditkontingent (gesamt)
                        </label>
                        <input
                          type="number"
                          className="input"
                          min={0} max={500_000} step={100}
                          value={totalPlan}
                          onChange={(e: ChangeEvent<HTMLInputElement>) =>
                            setTotalPlan(Number(e.target.value))}
                        />
                      </div>
                      <div>
                        <label className="mb-1.5 block text-xs font-semibold tracking-widest uppercase text-muted">
                          Bereits verbrauchte Credits (laut Dashboard)
                        </label>
                        <input
                          type="number"
                          className="input"
                          min={0} max={500_000} step={10}
                          value={priorSpend}
                          onChange={(e: ChangeEvent<HTMLInputElement>) =>
                            setPriorSpend(Number(e.target.value))}
                        />
                      </div>
                    </div>
                    <div className="flex items-center gap-4">
                      <button
                        type="submit"
                        disabled={saveCred === 'saving'}
                        className="btn-primary px-6 py-2 max-w-[180px] disabled:opacity-40 disabled:cursor-not-allowed"
                      >
                        {saveCred === 'saving' ? 'Wird gespeichert…' : 'Kalibrierung speichern'}
                      </button>
                      <SaveFeedback state={saveCred} />
                    </div>
                  </form>
                </div>
              </section>

              <div className="h-px bg-brand/10" />

              {/* ── Section 3: VIP Whitelist ──────────────────────────────── */}

              <section>
                <SectionHeader title="Zugriffskontrolle · VIP-Whitelist" />

                <p className="text-[10px] font-mono text-footer leading-relaxed mb-5">
                  Nur E-Mails auf dieser Liste können ein neues Konto erstellen.
                  Bestehende Konten können sich weiterhin anmelden.
                  Ist die Liste leer, ist die Registrierung offen.
                </p>

                <form onSubmit={handleSaveWhitelist} className="space-y-4">
                  <div className="grid grid-cols-[1fr_auto] gap-4 items-start">
                    <div>
                      <label className="mb-1.5 block text-xs font-semibold tracking-widest uppercase text-muted">
                        Autorisierte E-Mails — eine pro Zeile
                      </label>
                      <textarea
                        className="input min-h-[140px] resize-none font-mono text-xs"
                        value={wlText}
                        onChange={(e: ChangeEvent<HTMLTextAreaElement>) => setWlText(e.target.value)}
                        placeholder="client@example.com&#10;partner@domain.de"
                      />
                      <p className="mt-1.5 text-[10px] text-footer">
                        {whitelist.length} E-Mail{whitelist.length !== 1 ? 's' : ''} derzeit autorisiert
                      </p>
                    </div>

                    <div className="pt-6 min-w-[200px]">
                      <label className="mb-1.5 block text-xs font-semibold tracking-widest uppercase text-muted">
                        Schnell hinzufügen
                      </label>
                      <input
                        type="email"
                        className="input"
                        placeholder="new@example.com"
                        value={quickAdd}
                        onChange={(e: ChangeEvent<HTMLInputElement>) => setQuickAdd(e.target.value)}
                      />
                    </div>
                  </div>

                  <div className="flex items-center gap-4">
                    <button
                      type="submit"
                      disabled={saveWl === 'saving'}
                      className="btn-primary px-6 py-2 max-w-[180px] disabled:opacity-40 disabled:cursor-not-allowed"
                    >
                      {saveWl === 'saving' ? 'Wird gespeichert…' : 'Whitelist speichern'}
                    </button>
                    <SaveFeedback state={saveWl} />
                  </div>
                </form>
              </section>

              <div className="h-px bg-brand/10" />

              {/* ── Section 4: North Data Ingestion ──────────────────────── */}
              <section>
                <SectionHeader title="North Data — CSV-Import" />

                <p className="text-[10px] font-mono text-footer leading-relaxed mb-5">
                  North-Data-Unternehmensexport (.csv) hochladen. Zeilen werden per
                  Register-ID + Amtsgericht aktualisiert — erneutes Hochladen derselben
                  Datei ist sicher und aktualisiert bestehende Datensätze.
                </p>

                <form onSubmit={handleUploadCsv} className="space-y-4">
                  {/* File picker row */}
                  <div className="flex items-center gap-3">
                    {/* Hidden native input */}
                    <input
                      ref={fileInputRef}
                      type="file"
                      accept=".csv"
                      className="sr-only"
                      id="nd-csv-input"
                      onChange={(e: ChangeEvent<HTMLInputElement>) => {
                        const f = e.target.files?.[0] ?? null;
                        setCsvFile(f);
                        setUploadState('idle');
                        setIngResult(null);
                        setUploadError('');
                      }}
                    />

                    {/* Styled trigger */}
                    <label
                      htmlFor="nd-csv-input"
                      className="cursor-pointer rounded-lg border border-brand/20 bg-surface
                                 px-4 py-2 text-xs font-semibold text-muted
                                 hover:border-brand/40 hover:text-brand transition-colors
                                 select-none whitespace-nowrap"
                    >
                      CSV auswählen
                    </label>

                    {/* Selected file name */}
                    <span className="truncate text-xs font-mono text-footer max-w-xs">
                      {csvFile
                        ? `${csvFile.name} · ${(csvFile.size / 1024).toFixed(1)} KB`
                        : 'Keine Datei ausgewählt'}
                    </span>
                  </div>

                  {/* Submit */}
                  <div className="flex items-center gap-4">
                    <button
                      type="submit"
                      disabled={!csvFile || uploadState === 'uploading'}
                      className="btn-primary px-6 py-2 max-w-[200px] disabled:opacity-40 disabled:cursor-not-allowed"
                    >
                      {uploadState === 'uploading'
                        ? <span className="flex items-center gap-2">
                            <span className="h-3.5 w-3.5 animate-spin rounded-full
                                             border-2 border-white/30 border-t-white" />
                            Wird verarbeitet…
                          </span>
                        : 'CSV verarbeiten'}
                    </button>
                  </div>

                  {/* Result banner */}
                  {uploadState === 'done' && ingestionResult && (
                    <div className="rounded-lg border border-crisis-stable/30 bg-crisis-stable/5
                                    px-4 py-3 animate-fade-in">
                      <p className="text-xs font-semibold text-crisis-stable">
                        ✓ Import abgeschlossen
                      </p>
                      <div className="mt-2 flex gap-6 font-mono text-[10px] text-footer">
                        <span>
                          <span className="text-white">
                            {ingestionResult.rows_ingested.toLocaleString()}
                          </span>{' '}Zeilen importiert
                        </span>
                        {ingestionResult.rows_skipped > 0 && (
                          <span>
                            <span className="text-[#e8a020]">
                              {ingestionResult.rows_skipped.toLocaleString()}
                            </span>{' '}übersprungen (kein Name)
                          </span>
                        )}
                      </div>
                      {ingestionResult.unmapped_columns.length > 0 && (
                        <p className="mt-2 text-[10px] text-[#e8a020]">
                          ⚠ {ingestionResult.unmapped_columns.length} CSV-Spalte
                          {ingestionResult.unmapped_columns.length !== 1 ? 'n' : ''} nicht
                          erkannt und ignoriert:{' '}
                          <span className="font-mono">
                            {ingestionResult.unmapped_columns.slice(0, 5).join(', ')}
                            {ingestionResult.unmapped_columns.length > 5 ? '…' : ''}
                          </span>
                        </p>
                      )}
                    </div>
                  )}

                  {uploadState === 'error' && (
                    <div className="rounded-lg border border-crisis-acute/30 bg-crisis-acute/5
                                    px-4 py-3 animate-fade-in">
                      <p className="text-xs font-semibold text-crisis-acute">✕ {uploadError}</p>
                    </div>
                  )}
                </form>
              </section>

            </>
          )}
        </div>
      </main>
    </div>
  );
}

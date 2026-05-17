/**
 * ConfigPanel — config form wired to GET/PATCH /api/config.
 * Supports two data source modes:
 *   open_register — live OpenRegister API (existing pipeline)
 *   north_data    — local PostgreSQL North Data DB (offline, no credit cost)
 */
import { useEffect, useState, type ChangeEvent, type FormEvent } from 'react';
import client from '../api/client';
import type { ApiConfig, CreditStatus, DataSource, NdOutputFormat, NorthDataFilters, OpenRegisterFilters, ScanPayload } from '../types/api';
import type { ScanStatus } from '../hooks/useScanStream';

interface Props {
  scanStatus: ScanStatus;
  onStartScan: (config: ScanPayload) => void;
}

const DEFAULTS: ApiConfig = {
  target_keywords: '',
  search_batch_size: 10,
  max_net_income_eur: 1_000_000,
  generate_outreach_drafts: false,
  outreach_min_score: 50,
  max_outreach_drafts: 70,
  outreach_draft_language: 'de',
  send_email: false,
  email_to: '',
};

const OR_DEFAULTS: OpenRegisterFilters = {
  or_company_status: undefined,
  or_distress_only: false,
  or_min_revenue: undefined,
  or_legal_form: '',
  or_founded_before: undefined,
};

const ND_DEFAULTS: NorthDataFilters = {
  nd_min_revenue: undefined,
  nd_max_revenue: undefined,
  nd_location_city: '',
  nd_industry_segment: '',
  nd_keyword_subject: '',
  nd_company_status: '',
  nd_legal_form: '',
  nd_founded_before: undefined,
  nd_distress_only: false,
  nd_output_format: 'narrative',
};

type SaveState = 'idle' | 'saving' | 'saved' | 'error';

export function ConfigPanel({ scanStatus, onStartScan }: Props) {
  const [config, setConfig]           = useState<ApiConfig>(DEFAULTS);
  const [dataSource, setDataSource]   = useState<DataSource>('open_register');
  const [ndFilters, setNdFilters]     = useState<NorthDataFilters>(ND_DEFAULTS);
  const [orFilters, setOrFilters]     = useState<OpenRegisterFilters>(OR_DEFAULTS);
  const [loading, setLoading]         = useState(true);
  const [saveState, setSave]          = useState<SaveState>('idle');
  const [creditStatus, setCreditStatus] = useState<CreditStatus | null>(null);

  useEffect(() => {
    const fetchConfig = client
      .get<ApiConfig>('/api/config')
      .then(r => setConfig(r.data))
      .catch(() => {});
    const fetchCredits = client
      .get<CreditStatus>('/api/credits/status')
      .then(r => setCreditStatus(r.data))
      .catch(() => {});
    Promise.all([fetchConfig, fetchCredits]).finally(() => setLoading(false));
  }, []);

  function set<K extends keyof ApiConfig>(key: K, value: ApiConfig[K]) {
    setConfig(prev => ({ ...prev, [key]: value }));
  }

  function setNd<K extends keyof NorthDataFilters>(key: K, value: NorthDataFilters[K]) {
    setNdFilters(prev => ({ ...prev, [key]: value }));
  }

  function setOr<K extends keyof OpenRegisterFilters>(key: K, value: OpenRegisterFilters[K]) {
    setOrFilters(prev => ({ ...prev, [key]: value }));
  }

  async function handleSave(e: FormEvent) {
    e.preventDefault();
    if (dataSource !== 'open_register') return;
    setSave('saving');
    try {
      const { data } = await client.patch<ApiConfig>('/api/config', config);
      setConfig(data);
      setSave('saved');
      setTimeout(() => setSave('idle'), 2500);
    } catch {
      setSave('error');
      setTimeout(() => setSave('idle'), 3000);
    }
  }

  function handleStartScan() {
    const payload: ScanPayload = { data_source: dataSource };
    if (dataSource === 'open_register') {
      Object.assign(payload, config);
      if (orFilters.or_company_status)           payload.or_company_status  = orFilters.or_company_status;
      if (orFilters.or_distress_only)            payload.or_distress_only   = orFilters.or_distress_only;
      if (orFilters.or_min_revenue != null)      payload.or_min_revenue     = orFilters.or_min_revenue;
      if (orFilters.or_legal_form)               payload.or_legal_form      = orFilters.or_legal_form;
      if (orFilters.or_founded_before != null)   payload.or_founded_before  = orFilters.or_founded_before;
    } else {
      if (ndFilters.nd_min_revenue != null)  payload.nd_min_revenue      = ndFilters.nd_min_revenue;
      if (ndFilters.nd_max_revenue != null)  payload.nd_max_revenue      = ndFilters.nd_max_revenue;
      if (ndFilters.nd_location_city)        payload.nd_location_city    = ndFilters.nd_location_city;
      if (ndFilters.nd_industry_segment)     payload.nd_industry_segment = ndFilters.nd_industry_segment;
      if (ndFilters.nd_keyword_subject)      payload.nd_keyword_subject  = ndFilters.nd_keyword_subject;
      if (ndFilters.nd_company_status)       payload.nd_company_status   = ndFilters.nd_company_status;
      if (ndFilters.nd_legal_form)           payload.nd_legal_form       = ndFilters.nd_legal_form;
      if (ndFilters.nd_founded_before != null) payload.nd_founded_before = ndFilters.nd_founded_before;
      if (ndFilters.nd_distress_only)          payload.nd_distress_only    = ndFilters.nd_distress_only;
      // Always forward output format so the backend never has to guess the intent.
      payload.nd_output_format = ndFilters.nd_output_format ?? 'narrative';
    }
    onStartScan(payload);
  }

  const isRunning   = scanStatus === 'running' || scanStatus === 'starting';
  const isSaving    = saveState === 'saving';
  const isExhausted = dataSource === 'open_register' && (creditStatus?.exhausted ?? false);

  if (loading) {
    return (
      <div className="flex h-full items-center justify-center p-8">
        <span className="h-5 w-5 animate-spin rounded-full border-2 border-brand/30 border-t-brand" />
      </div>
    );
  }

  return (
    <form onSubmit={handleSave} className="flex flex-col h-full">
      <div className="flex-1 overflow-y-auto px-5 py-5 space-y-8">

        {/* ── Data Source Toggle ───────────────────────────────────────── */}
        <section>
          <p className="mb-3 flex items-center gap-2 text-[10px] font-bold tracking-widest uppercase text-muted">
            <span>⚡</span> Data Source
          </p>
          <div className="flex gap-2">
            {([
              ['open_register', '🌐 Open Register API'],
              ['north_data',    '🗄 North Data DB'],
            ] as const).map(([val, label]) => (
              <button
                key={val}
                type="button"
                onClick={() => setDataSource(val)}
                className={`flex-1 py-2 rounded-lg text-[10px] font-bold tracking-widest uppercase border transition-colors
                  ${dataSource === val
                    ? 'bg-brand/15 border-brand/40 text-brand'
                    : 'bg-transparent border-brand/15 text-muted hover:border-brand/30'}`}
              >
                {label}
              </button>
            ))}
          </div>
          {dataSource === 'north_data' && (
            <p className="mt-2 text-[10px] text-footer leading-relaxed">
              Queries your local North Data PostgreSQL database — no API credits consumed.
            </p>
          )}
        </section>

        {/* ── Section 1: Market & Targets (open_register only) ────────── */}
        {dataSource === 'open_register' && (
          <Section title="Market & Targets" icon="🎯">
            <Field label="Sector Keywords" hint="Comma-separated, e.g. Tanklager, Logistik">
              <textarea
                className="input min-h-[72px] resize-none"
                placeholder="Tanklager, Lager, Logistik"
                value={config.target_keywords}
                onChange={(e: ChangeEvent<HTMLTextAreaElement>) =>
                  set('target_keywords', e.target.value)
                }
              />
            </Field>

            <Field
              label={`Batch Size — ${config.search_batch_size} companies`}
              hint="Companies fetched per scan run (5–30)"
            >
              <input
                type="range"
                min={5} max={30} step={1}
                value={config.search_batch_size}
                onChange={e => set('search_batch_size', Number(e.target.value))}
                className="slider w-full"
              />
              <div className="flex justify-between text-[10px] text-footer mt-0.5">
                <span>5</span><span>30</span>
              </div>
            </Field>

            <Field
              label="Max Net Income (EUR)"
              hint="Filter threshold — only companies below this value"
            >
              <input
                type="number"
                className="input"
                min={0} max={10_000_000} step={100_000}
                value={config.max_net_income_eur}
                onChange={e => set('max_net_income_eur', Number(e.target.value))}
              />
              <p className="mt-1 text-[10px] text-footer">
                ≤ €{(config.max_net_income_eur / 1_000_000).toFixed(1)}M
              </p>
            </Field>
          </Section>
        )}

        {/* ── Section 1b: North Data Advanced Filters ──────────────────── */}
        {dataSource === 'north_data' && (
          <Section title="Advanced Filters" icon="🔍">
            <Field label="Min Revenue (EUR)" hint="Annual revenue ≥ this value (Y0)">
              <input
                type="number"
                className="input"
                min={0} step={100_000}
                placeholder="e.g. 500000"
                value={ndFilters.nd_min_revenue ?? ''}
                onChange={e =>
                  setNd('nd_min_revenue', e.target.value ? Number(e.target.value) : undefined)
                }
              />
            </Field>

            <Field label="Max Revenue (EUR)" hint="Annual revenue ≤ this value (Y0)">
              <input
                type="number"
                className="input"
                min={0} step={100_000}
                placeholder="e.g. 5000000"
                value={ndFilters.nd_max_revenue ?? ''}
                onChange={e =>
                  setNd('nd_max_revenue', e.target.value ? Number(e.target.value) : undefined)
                }
              />
            </Field>

            <Field label="City" hint="Partial match, e.g. München, Berlin">
              <input
                type="text"
                className="input"
                placeholder="München"
                value={ndFilters.nd_location_city ?? ''}
                onChange={e => setNd('nd_location_city', e.target.value)}
              />
            </Field>

            <Field label="Industry Segment" hint="Partial match on WZ industry segment">
              <input
                type="text"
                className="input"
                placeholder="Tanklager"
                value={ndFilters.nd_industry_segment ?? ''}
                onChange={e => setNd('nd_industry_segment', e.target.value)}
              />
            </Field>

            <Field label="Subject / Keyword" hint="Partial match on business purpose text">
              <input
                type="text"
                className="input"
                placeholder="Lager, Logistik"
                value={ndFilters.nd_keyword_subject ?? ''}
                onChange={e => setNd('nd_keyword_subject', e.target.value)}
              />
            </Field>

            <Field label="Company Status" hint="Filter by registry status">
              <select
                className="input"
                value={ndFilters.nd_company_status ?? ''}
                onChange={e => setNd('nd_company_status', e.target.value)}
              >
                <option value="">— Any status —</option>
                <option value="active">Active</option>
                <option value="liquidation">In Liquidation</option>
                <option value="deleted">Dissolved / Deleted</option>
                <option value="insolvent">Insolvent</option>
              </select>
            </Field>

            <Field label="Legal Form" hint="Filter by registered legal structure">
              <select
                className="input"
                value={ndFilters.nd_legal_form ?? ''}
                onChange={e => setNd('nd_legal_form', e.target.value)}
              >
                <option value="">— Any form —</option>
                <option value="GmbH">GmbH</option>
                <option value="GmbH &amp; Co. KG">GmbH &amp; Co. KG</option>
                <option value="AG">AG</option>
                <option value="UG">UG (haftungsbeschränkt)</option>
                <option value="KG">KG</option>
                <option value="OHG">OHG</option>
              </select>
            </Field>

            <Field label="Founded Before (Year)" hint="Only companies founded on or before this year">
              <input
                type="number"
                className="input"
                min={1800}
                max={new Date().getFullYear()}
                step={1}
                placeholder={`e.g. ${new Date().getFullYear() - 5}`}
                value={ndFilters.nd_founded_before ?? ''}
                onChange={e =>
                  setNd('nd_founded_before', e.target.value ? Number(e.target.value) : undefined)
                }
              />
            </Field>

            <Toggle
              label="Distressed Only (Earnings ≤ 0)"
              checked={ndFilters.nd_distress_only ?? false}
              onChange={v => setNd('nd_distress_only', v)}
            />
          </Section>
        )}

        {/* ── Section 1c: Output Format / Play Type (north_data only) ─── */}
        {dataSource === 'north_data' && (
          <Section title="Output Format" icon="📋">
            <div className="flex gap-2">
              {([
                ['narrative',   '📝 Narrative',   'Logistics Play — human-readable prose analysis'],
                ['json_strict', '{ } JSON Strict', 'Energy Play — raw JSON with German text & resolution dates'],
              ] as const).map(([val, label, title]) => (
                <button
                  key={val}
                  type="button"
                  title={title}
                  onClick={() => setNd('nd_output_format', val as NdOutputFormat)}
                  className={`flex-1 py-2 rounded-lg text-[10px] font-bold tracking-widest uppercase border transition-colors
                    ${(ndFilters.nd_output_format ?? 'narrative') === val
                      ? 'bg-brand/15 border-brand/40 text-brand'
                      : 'bg-transparent border-brand/15 text-muted hover:border-brand/30'}`}
                >
                  {label}
                </button>
              ))}
            </div>
            <p className="mt-2 text-[10px] text-footer leading-relaxed">
              {(ndFilters.nd_output_format ?? 'narrative') === 'narrative'
                ? 'Logistics Play — executive summary rendered as readable prose for rapid human review.'
                : 'Energy Play — executive summary returned as raw JSON with Unternehmensgegenstand, Liquidationsdatum, and full financial schema.'}
            </p>
          </Section>
        )}

        {/* ── Section 1c: Open Register Company Filters ────────────────── */}
        {dataSource === 'open_register' && (
          <Section title="Company Filters" icon="🔍">
            <Field label="Company Status" hint="Filter by registry registration status">
              <select
                className="input"
                value={orFilters.or_company_status ?? ''}
                onChange={e =>
                  setOr('or_company_status', (e.target.value || undefined) as OpenRegisterFilters['or_company_status'])
                }
              >
                <option value="">— Active (default) —</option>
                <option value="active">Active</option>
                <option value="liquidation">In Liquidation</option>
                <option value="any">Any (no restriction)</option>
              </select>
            </Field>

            <Field label="Legal Form" hint="Substring match, e.g. GmbH, AG, GmbH & Co. KG">
              <input
                type="text"
                className="input"
                placeholder="GmbH"
                value={orFilters.or_legal_form ?? ''}
                onChange={e => setOr('or_legal_form', e.target.value)}
              />
            </Field>

            <Field label="Founded Before (Year)" hint="Exclude companies founded after this year">
              <input
                type="number"
                className="input"
                min={1800}
                max={new Date().getFullYear()}
                step={1}
                placeholder={`e.g. ${new Date().getFullYear() - 5}`}
                value={orFilters.or_founded_before ?? ''}
                onChange={e =>
                  setOr('or_founded_before', e.target.value ? Number(e.target.value) : undefined)
                }
              />
            </Field>

            <Field label="Min Revenue (EUR)" hint="Annual revenue floor forwarded to the API search filter">
              <input
                type="number"
                className="input"
                min={0} step={100_000}
                placeholder="e.g. 500000"
                value={orFilters.or_min_revenue ?? ''}
                onChange={e =>
                  setOr('or_min_revenue', e.target.value ? Number(e.target.value) : undefined)
                }
              />
            </Field>

            <Toggle
              label="Distressed Only (Net Income ≤ 0)"
              checked={orFilters.or_distress_only ?? false}
              onChange={v => setOr('or_distress_only', v)}
            />
          </Section>
        )}

        {/* ── Section 2: Outreach Engine (open_register only) ─────────── */}
        {dataSource === 'open_register' && (
          <Section title="Outreach Engine" icon="📧">
            <Toggle
              label="Generate Cold Outreach Drafts"
              checked={config.generate_outreach_drafts}
              onChange={v => set('generate_outreach_drafts', v)}
            />

            <Field
              label={`Min Crisis Score — ${config.outreach_min_score}`}
              hint="Only draft outreach for companies above this score"
            >
              <input
                type="range"
                min={0} max={100} step={5}
                value={config.outreach_min_score}
                onChange={e => set('outreach_min_score', Number(e.target.value))}
                className="slider w-full"
                disabled={!config.generate_outreach_drafts}
              />
              <div className="flex justify-between text-[10px] text-footer mt-0.5">
                <span>0</span><span>100</span>
              </div>
            </Field>

            <Field label="Draft Language">
              <div className="flex gap-2">
                {(['de', 'en'] as const).map(lang => (
                  <button
                    key={lang}
                    type="button"
                    onClick={() => set('outreach_draft_language', lang)}
                    className={`flex-1 py-2 rounded-lg text-xs font-bold tracking-widest uppercase border transition-colors
                      ${config.outreach_draft_language === lang
                        ? 'bg-brand/15 border-brand/40 text-brand'
                        : 'bg-transparent border-brand/15 text-muted hover:border-brand/30'}`}
                  >
                    {lang === 'de' ? '🇩🇪 German' : '🇬🇧 English'}
                  </button>
                ))}
              </div>
            </Field>
          </Section>
        )}

        {/* ── Section 3: Report Delivery ───────────────────────────────── */}
        <Section title="Report Delivery" icon="📤">
          <Toggle
            label="Send Email Report"
            checked={config.send_email}
            onChange={v => set('send_email', v)}
          />

          <Field label="Recipient Email">
            <input
              type="email"
              className="input"
              placeholder="you@example.com"
              value={config.email_to}
              onChange={e => set('email_to', e.target.value)}
              disabled={!config.send_email}
            />
          </Field>
        </Section>
      </div>

      {/* ── Footer actions ────────────────────────────────────────────── */}
      <div className="border-t border-brand/10 px-5 py-4 space-y-2 bg-base/80 backdrop-blur-sm">
        {/* Credit exhaustion banner — open_register only */}
        {isExhausted && (
          <div className="rounded-lg border border-l-2 border-crisis-acute/25 border-l-crisis-acute
                          bg-crisis-acute/5 px-3 py-2.5 animate-fade-in">
            <p className="text-[9px] font-bold tracking-[0.18em] uppercase text-crisis-acute mb-1">
              Compute Allocation Exhausted
            </p>
            <p className="text-[10px] text-crisis-acute/70 leading-relaxed">
              Monthly API bandwidth has reached its limit. Allocation renews on the 1st.
              Contact Victor to provision emergency compute credits.
            </p>
          </div>
        )}

        {/* Save feedback — only relevant for open_register */}
        {saveState === 'saved' && (
          <p className="text-center text-xs text-crisis-stable animate-fade-in">
            ✓ Configuration saved.
          </p>
        )}
        {saveState === 'error' && (
          <p className="text-center text-xs text-crisis-acute animate-fade-in">
            ✕ Save failed — check connection.
          </p>
        )}

        {dataSource === 'open_register' && (
          <button
            type="submit"
            disabled={isSaving}
            className="w-full py-2 rounded-lg border border-brand/20 text-xs font-semibold text-brand
                       hover:bg-brand/10 transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
          >
            {isSaving ? 'Saving…' : 'Save Configuration'}
          </button>
        )}

        <button
          type="button"
          disabled={isRunning || isExhausted}
          onClick={handleStartScan}
          className="btn-primary"
        >
          {isRunning ? (
            <span className="flex items-center justify-center gap-2">
              <span className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-base/40 border-t-base" />
              Scan in progress…
            </span>
          ) : (
            '▶ Start Scan'
          )}
        </button>
      </div>
    </form>
  );
}

// ── Sub-components ────────────────────────────────────────────────────────────

function Section({
  title, icon, children,
}: {
  title: string; icon: string; children: React.ReactNode;
}) {
  return (
    <section>
      <p className="mb-4 flex items-center gap-2 text-[10px] font-bold tracking-widest uppercase text-muted">
        <span>{icon}</span> {title}
      </p>
      <div className="space-y-5">{children}</div>
    </section>
  );
}

function Field({
  label, hint, children,
}: {
  label: string; hint?: string; children: React.ReactNode;
}) {
  return (
    <div>
      <label className="mb-1.5 block text-xs font-semibold text-white/80">{label}</label>
      {hint && <p className="mb-2 text-[10px] text-footer">{hint}</p>}
      {children}
    </div>
  );
}

function Toggle({
  label, checked, onChange,
}: {
  label: string; checked: boolean; onChange: (v: boolean) => void;
}) {
  return (
    <button
      type="button"
      onClick={() => onChange(!checked)}
      className="flex w-full items-center justify-between"
    >
      <span className="text-xs font-semibold text-white/80">{label}</span>
      <span
        className={`relative inline-flex h-5 w-9 shrink-0 rounded-full border-2 transition-colors
          ${checked ? 'border-brand bg-brand/20' : 'border-brand/20 bg-transparent'}`}
      >
        <span
          className={`inline-block h-3.5 w-3.5 mt-px rounded-full transition-transform
            ${checked ? 'translate-x-4 bg-brand' : 'translate-x-px bg-muted'}`}
        />
      </span>
    </button>
  );
}

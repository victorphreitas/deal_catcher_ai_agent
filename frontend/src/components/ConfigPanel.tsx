/**
 * ConfigPanel — Command Ribbon + Advanced Drawer
 *
 * Ribbon (always visible, ~56 px):
 *   Data Source toggle | Primary input | [Filters ▾] | credits | [▶ Run Scan]
 *
 * Advanced Drawer (absolute overlay below ribbon):
 *   4-column grid — Targeting / Company Filters / Outreach / Delivery  (OR mode)
 *   4-column grid — Revenue / Location / Company Profile / Output Format  (ND mode)
 */
import { useEffect, useMemo, useRef, useState, type ChangeEvent } from 'react';
import client from '../api/client';
import type {
  ApiConfig, CreditStatus, DataSource,
  NdOutputFormat, NorthDataFilters, OpenRegisterFilters, ScanPayload,
} from '../types/api';
import type { ScanStatus } from '../hooks/useScanStream';

interface Props {
  scanStatus: ScanStatus;
  onStartScan: (config: ScanPayload) => void;
}

// ── Defaults ────────────────────────────────────────────────────────────────

const DEFAULTS: ApiConfig = {
  target_keywords:        '',
  search_batch_size:      10,
  max_net_income_eur:     1_000_000,
  generate_outreach_drafts: false,
  outreach_min_score:     50,
  max_outreach_drafts:    70,
  outreach_draft_language: 'de',
  send_email:             false,
  email_to:               '',
  email_min_crisis_score: 30,
  report_language:        'de',
};

const OR_DEFAULTS: OpenRegisterFilters = {
  or_company_status:  undefined,
  or_distress_only:   false,
  or_min_revenue:     undefined,
  or_legal_form:      '',
  or_founded_before:  undefined,
};

const ND_DEFAULTS: NorthDataFilters = {
  nd_min_revenue:      undefined,
  nd_max_revenue:      undefined,
  nd_min_earnings:     undefined,
  nd_max_earnings:     undefined,
  nd_location_city:    '',
  nd_industry_segment: '',
  nd_industry_prefix:  '',
  nd_keyword_subject:  '',
  nd_company_status:   '',
  nd_legal_form:       '',
  nd_founded_before:   undefined,
  nd_distress_only:    false,
  nd_output_format:    'narrative',
  nd_min_total_assets: undefined,
  nd_max_total_assets: undefined,
  nd_min_employees:    undefined,
  nd_max_employees:    undefined,
  nd_min_base_capital: undefined,
  nd_max_base_capital: undefined,
  // Distress Core
  nd_max_equity_eur:       undefined,
  nd_min_real_estate_eur:  undefined,
  nd_max_earnings_cagr_pct: undefined,
  nd_min_revenue_cagr_pct:  undefined,
  // Outreach
  nd_generate_outreach:             false,
  nd_outreach_language:             'de' as const,
  nd_min_crisis_score_for_outreach: 50,
  nd_max_outreach_drafts:           10,
};

type SaveState = 'idle' | 'saving' | 'saved' | 'error';

// ── Component ───────────────────────────────────────────────────────────────

export function ConfigPanel({ scanStatus, onStartScan }: Props) {
  const [config, setConfig]           = useState<ApiConfig>(DEFAULTS);
  const [dataSource, setDataSource]   = useState<DataSource>('open_register');
  const [ndFilters, setNdFilters]     = useState<NorthDataFilters>(ND_DEFAULTS);
  const [orFilters, setOrFilters]     = useState<OpenRegisterFilters>(OR_DEFAULTS);
  const [loading, setLoading]         = useState(true);
  const [saveState, setSave]          = useState<SaveState>('idle');
  const [creditStatus, setCreditStatus] = useState<CreditStatus | null>(null);
  const [advOpen, setAdvOpen]         = useState(false);

  const panelRef = useRef<HTMLDivElement>(null);

  // Load initial config + credits
  useEffect(() => {
    Promise.all([
      client.get<ApiConfig>('/api/config').then(r => setConfig(r.data)).catch(() => {}),
      client.get<CreditStatus>('/api/credits/status').then(r => setCreditStatus(r.data)).catch(() => {}),
    ]).finally(() => setLoading(false));
  }, []);

  // Close drawer on outside click
  useEffect(() => {
    if (!advOpen) return;
    function onMouseDown(e: MouseEvent) {
      if (panelRef.current && !panelRef.current.contains(e.target as Node)) {
        setAdvOpen(false);
      }
    }
    document.addEventListener('mousedown', onMouseDown);
    return () => document.removeEventListener('mousedown', onMouseDown);
  }, [advOpen]);

  // Close drawer on Escape
  useEffect(() => {
    if (!advOpen) return;
    function onKey(e: KeyboardEvent) {
      if (e.key === 'Escape') setAdvOpen(false);
    }
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [advOpen]);

  // ── Helpers ───────────────────────────────────────────────────────────────

  function set<K extends keyof ApiConfig>(key: K, value: ApiConfig[K]) {
    setConfig(prev => ({ ...prev, [key]: value }));
  }
  function setNd<K extends keyof NorthDataFilters>(key: K, value: NorthDataFilters[K]) {
    setNdFilters(prev => ({ ...prev, [key]: value }));
  }
  function setOr<K extends keyof OpenRegisterFilters>(key: K, value: OpenRegisterFilters[K]) {
    setOrFilters(prev => ({ ...prev, [key]: value }));
  }

  async function handleSave() {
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
      if (orFilters.or_company_status)          payload.or_company_status  = orFilters.or_company_status;
      if (orFilters.or_distress_only)           payload.or_distress_only   = orFilters.or_distress_only;
      if (orFilters.or_min_revenue != null)     payload.or_min_revenue     = orFilters.or_min_revenue;
      if (orFilters.or_legal_form)              payload.or_legal_form      = orFilters.or_legal_form;
      if (orFilters.or_founded_before != null)  payload.or_founded_before  = orFilters.or_founded_before;
    } else {
      if (ndFilters.nd_min_revenue != null)      payload.nd_min_revenue      = ndFilters.nd_min_revenue;
      if (ndFilters.nd_max_revenue != null)      payload.nd_max_revenue      = ndFilters.nd_max_revenue;
      if (ndFilters.nd_min_earnings != null)     payload.nd_min_earnings     = ndFilters.nd_min_earnings;
      if (ndFilters.nd_max_earnings != null)     payload.nd_max_earnings     = ndFilters.nd_max_earnings;
      if (ndFilters.nd_location_city)            payload.nd_location_city    = ndFilters.nd_location_city;
      if (ndFilters.nd_industry_segment)         payload.nd_industry_segment = ndFilters.nd_industry_segment;
      if (ndFilters.nd_industry_prefix)          payload.nd_industry_prefix  = ndFilters.nd_industry_prefix;
      if (ndFilters.nd_keyword_subject)          payload.nd_keyword_subject  = ndFilters.nd_keyword_subject;
      if (ndFilters.nd_company_status)           payload.nd_company_status   = ndFilters.nd_company_status;
      if (ndFilters.nd_legal_form)               payload.nd_legal_form       = ndFilters.nd_legal_form;
      if (ndFilters.nd_founded_before != null)   payload.nd_founded_before   = ndFilters.nd_founded_before;
      if (ndFilters.nd_distress_only)            payload.nd_distress_only    = ndFilters.nd_distress_only;
      if (ndFilters.nd_min_total_assets != null) payload.nd_min_total_assets = ndFilters.nd_min_total_assets;
      if (ndFilters.nd_max_total_assets != null) payload.nd_max_total_assets = ndFilters.nd_max_total_assets;
      if (ndFilters.nd_min_employees != null)    payload.nd_min_employees    = ndFilters.nd_min_employees;
      if (ndFilters.nd_max_employees != null)    payload.nd_max_employees    = ndFilters.nd_max_employees;
      if (ndFilters.nd_min_base_capital != null) payload.nd_min_base_capital = ndFilters.nd_min_base_capital;
      if (ndFilters.nd_max_base_capital != null) payload.nd_max_base_capital = ndFilters.nd_max_base_capital;
      // Distress Core — Golden Metrics
      if (ndFilters.nd_max_equity_eur != null)        payload.nd_max_equity_eur        = ndFilters.nd_max_equity_eur;
      if (ndFilters.nd_min_real_estate_eur != null)   payload.nd_min_real_estate_eur   = ndFilters.nd_min_real_estate_eur;
      if (ndFilters.nd_max_earnings_cagr_pct != null) payload.nd_max_earnings_cagr_pct = ndFilters.nd_max_earnings_cagr_pct;
      if (ndFilters.nd_min_revenue_cagr_pct != null)  payload.nd_min_revenue_cagr_pct  = ndFilters.nd_min_revenue_cagr_pct;
      // Outreach
      if (ndFilters.nd_generate_outreach)                          payload.nd_generate_outreach             = ndFilters.nd_generate_outreach;
      if (ndFilters.nd_outreach_language)                          payload.nd_outreach_language              = ndFilters.nd_outreach_language;
      if (ndFilters.nd_min_crisis_score_for_outreach != null)      payload.nd_min_crisis_score_for_outreach = ndFilters.nd_min_crisis_score_for_outreach;
      if (ndFilters.nd_max_outreach_drafts != null)                payload.nd_max_outreach_drafts           = ndFilters.nd_max_outreach_drafts;
      payload.nd_output_format = ndFilters.nd_output_format ?? 'narrative';
      // Delivery settings are shared config — pass them through for ND scans too
      payload.send_email            = config.send_email;
      payload.email_to              = config.email_to;
      payload.email_min_crisis_score = config.email_min_crisis_score;
      payload.report_language        = config.report_language;
    }
    onStartScan(payload);
  }

  // ── Derived state ─────────────────────────────────────────────────────────

  const isRunning   = scanStatus === 'running' || scanStatus === 'starting';
  const isSaving    = saveState === 'saving';
  const isExhausted = dataSource === 'open_register' && (creditStatus?.exhausted ?? false);

  const hasActiveFilters = useMemo(() => {
    if (dataSource === 'open_register') {
      return !!(orFilters.or_company_status || orFilters.or_distress_only ||
                orFilters.or_min_revenue != null || orFilters.or_legal_form ||
                orFilters.or_founded_before != null);
    }
    return !!(ndFilters.nd_keyword_subject ||
              ndFilters.nd_min_revenue != null || ndFilters.nd_max_revenue != null ||
              ndFilters.nd_min_earnings != null || ndFilters.nd_max_earnings != null ||
              ndFilters.nd_location_city || ndFilters.nd_industry_segment ||
              ndFilters.nd_industry_prefix || ndFilters.nd_company_status ||
              ndFilters.nd_legal_form || ndFilters.nd_founded_before != null ||
              ndFilters.nd_distress_only ||
              ndFilters.nd_min_total_assets != null || ndFilters.nd_max_total_assets != null ||
              ndFilters.nd_min_employees != null || ndFilters.nd_max_employees != null ||
              ndFilters.nd_min_base_capital != null || ndFilters.nd_max_base_capital != null ||
              ndFilters.nd_max_equity_eur != null || ndFilters.nd_min_real_estate_eur != null ||
              ndFilters.nd_max_earnings_cagr_pct != null || ndFilters.nd_min_revenue_cagr_pct != null ||
              ndFilters.nd_generate_outreach);
  }, [dataSource, orFilters, ndFilters]);

  if (loading) {
    return (
      <div className="flex items-center justify-center h-14 border-b border-slate-800 bg-surface/80">
        <span className="h-4 w-4 animate-spin rounded-full border-2 border-brand/30 border-t-brand" />
      </div>
    );
  }

  return (
    <div ref={panelRef}>

      {/* ── Ribbon ─────────────────────────────────────────────────────────── */}
      <div className="flex items-center gap-3 h-14 px-5 border-b border-slate-800 bg-surface/80 backdrop-blur-sm">

        {/* Data source toggle */}
        <div className="flex shrink-0 rounded-md border border-slate-700 overflow-hidden text-[10px]">
          {(['open_register', 'north_data'] as const).map((src, i) => (
            <button
              key={src}
              type="button"
              onClick={() => setDataSource(src)}
              className={`px-3 py-1.5 font-semibold tracking-wide uppercase transition-colors
                ${dataSource === src
                  ? 'bg-brand/20 text-brand'
                  : 'text-slate-500 hover:text-slate-300 bg-transparent'}
                ${i > 0 ? 'border-l border-slate-700' : ''}`}
            >
              {src === 'open_register' ? 'Open Register' : 'North Data'}
            </button>
          ))}
        </div>

        {/* Separator */}
        <div className="w-px h-5 bg-slate-700 shrink-0" />

        {/* Primary filter input */}
        {dataSource === 'open_register' ? (
          <input
            type="text"
            className="flex-1 min-w-0 h-8 bg-slate-950 border border-slate-700 rounded-md px-3
                       text-sm text-slate-100 placeholder-slate-600
                       focus:outline-none focus:border-brand/60 focus:ring-1 focus:ring-brand/20
                       transition-colors"
            placeholder="Sector keywords — Tanklager, Logistik, Lager…"
            value={config.target_keywords}
            onChange={(e: ChangeEvent<HTMLInputElement>) => set('target_keywords', e.target.value)}
          />
        ) : (
          <input
            type="text"
            className="flex-1 min-w-0 h-8 bg-slate-950 border border-slate-700 rounded-md px-3
                       text-sm text-slate-100 placeholder-slate-600
                       focus:outline-none focus:border-brand/60 focus:ring-1 focus:ring-brand/20
                       transition-colors"
            placeholder="Keywords, comma-separated — Lager, Logistik"
            value={ndFilters.nd_keyword_subject ?? ''}
            onChange={e => setNd('nd_keyword_subject', e.target.value)}
          />
        )}

        {/* Advanced filters button */}
        <button
          type="button"
          onClick={() => setAdvOpen(v => !v)}
          className={`flex shrink-0 items-center gap-1.5 px-3 h-8 rounded-md border
                      text-[10px] font-semibold tracking-wider uppercase transition-colors
                      ${advOpen
                        ? 'bg-brand/20 border-brand/40 text-brand'
                        : `border-slate-700 text-slate-500 hover:text-slate-300 hover:border-slate-600
                           ${hasActiveFilters ? 'bg-brand/10' : 'bg-transparent'}`}`}
        >
          <span>Filters</span>
          {hasActiveFilters && (
            <span className="h-1.5 w-1.5 rounded-full bg-brand" />
          )}
          <span className="opacity-60 text-[8px]">{advOpen ? '▲' : '▼'}</span>
        </button>

        {/* Separator */}
        <div className="w-px h-5 bg-slate-700 shrink-0" />

        {/* Credit indicator — OR only */}
        {dataSource === 'open_register' && creditStatus && (
          <div className="hidden lg:flex shrink-0 items-center gap-2">
            <div className="h-1 w-20 rounded-full bg-slate-800 overflow-hidden">
              <div
                className={`h-full rounded-full transition-all duration-500 ${
                  isExhausted ? 'bg-crisis-acute' : 'bg-brand'
                }`}
                style={{ width: `${Math.min(100, creditStatus.used_pct)}%` }}
              />
            </div>
            <span className={`text-[10px] tabular-nums ${isExhausted ? 'text-crisis-acute' : 'text-slate-500'}`}>
              {creditStatus.credits_remaining.toLocaleString()}cr
            </span>
          </div>
        )}

        {/* Run Scan */}
        <button
          type="button"
          disabled={isRunning || isExhausted}
          onClick={handleStartScan}
          className="btn-primary shrink-0 h-8 px-5 text-[10px] tracking-widest uppercase"
        >
          {isRunning ? (
            <span className="flex items-center gap-2">
              <span className="h-3 w-3 animate-spin rounded-full border-2 border-white/30 border-t-white" />
              Scanning…
            </span>
          ) : '▶ Run Scan'}
        </button>
      </div>

      {/* ── Advanced Drawer ─────────────────────────────────────────────────── */}
      {advOpen && (
        <div className="absolute top-full left-0 right-0 z-50 animate-slide-down
                        border-b border-slate-800 bg-slate-900 shadow-2xl shadow-black/60">

          {dataSource === 'open_register' ? (
            <OrAdvanced
              config={config} set={set}
              orFilters={orFilters} setOr={setOr}
            />
          ) : (
            <NdAdvanced
              ndFilters={ndFilters} setNd={setNd}
              config={config} set={set}
            />
          )}

          {/* Drawer footer */}
          <div className="flex items-center justify-between px-6 py-2.5
                          border-t border-slate-800 bg-slate-950/60">
            <div className="flex items-center gap-3 text-xs">
              {saveState === 'saved' && (
                <span className="text-crisis-stable animate-fade-in">✓ Configuration saved</span>
              )}
              {saveState === 'error' && (
                <span className="text-crisis-acute animate-fade-in">✕ Save failed</span>
              )}
              {isExhausted && (
                <span className="text-crisis-acute">Credits exhausted — contact administrator</span>
              )}
            </div>
            <div className="flex items-center gap-2">
              {dataSource === 'open_register' && (
                <button
                  type="button"
                  onClick={handleSave}
                  disabled={isSaving}
                  className="px-3 py-1.5 rounded-md border border-slate-700 text-[10px] font-semibold
                             text-slate-500 hover:text-slate-300 hover:border-slate-600
                             transition-colors disabled:opacity-40"
                >
                  {isSaving ? 'Saving…' : 'Save Config'}
                </button>
              )}
              <button
                type="button"
                onClick={() => setAdvOpen(false)}
                className="px-3 py-1.5 rounded-md border border-slate-700 text-[10px] font-semibold
                           text-slate-500 hover:text-slate-300 hover:border-slate-600 transition-colors"
              >
                Close ×
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

// ── Advanced drawer — Open Register ─────────────────────────────────────────

function OrAdvanced({
  config, set, orFilters, setOr,
}: {
  config: ApiConfig;
  set: <K extends keyof ApiConfig>(k: K, v: ApiConfig[K]) => void;
  orFilters: OpenRegisterFilters;
  setOr: <K extends keyof OpenRegisterFilters>(k: K, v: OpenRegisterFilters[K]) => void;
}) {
  return (
    <div className="grid grid-cols-4 gap-px bg-slate-800">
      {/* Col 1 — Targeting */}
      <DrawerCol title="Targeting">
        <AdvField label={`Batch Size — ${config.search_batch_size} companies`}>
          <input
            type="range" min={5} max={30} step={1}
            value={config.search_batch_size}
            onChange={e => set('search_batch_size', Number(e.target.value))}
            className="slider"
          />
          <div className="flex justify-between text-[9px] text-slate-600 mt-0.5">
            <span>5</span><span>30</span>
          </div>
        </AdvField>
        <AdvField label="Max Net Income">
          <input
            type="number" className="adv-input"
            min={0} max={10_000_000} step={100_000}
            value={config.max_net_income_eur}
            onChange={e => set('max_net_income_eur', Number(e.target.value))}
          />
          <p className="mt-1 text-[9px] text-slate-600">
            ≤ €{(config.max_net_income_eur / 1_000_000).toFixed(1)}M
          </p>
        </AdvField>
      </DrawerCol>

      {/* Col 2 — Company Filters */}
      <DrawerCol title="Company Filters">
        <AdvField label="Status">
          <select
            className="adv-input"
            value={orFilters.or_company_status ?? ''}
            onChange={e =>
              setOr('or_company_status', (e.target.value || undefined) as OpenRegisterFilters['or_company_status'])
            }
          >
            <option value="">Active (default)</option>
            <option value="active">Active</option>
            <option value="liquidation">In Liquidation</option>
            <option value="any">Any (no restriction)</option>
          </select>
        </AdvField>
        <AdvField label="Legal Form">
          <input
            type="text" className="adv-input"
            placeholder="GmbH, AG, GmbH & Co. KG"
            value={orFilters.or_legal_form ?? ''}
            onChange={e => setOr('or_legal_form', e.target.value)}
          />
        </AdvField>
        <AdvField label="Founded Before (Year)">
          <input
            type="number" className="adv-input"
            min={1800} max={new Date().getFullYear()}
            placeholder={String(new Date().getFullYear() - 5)}
            value={orFilters.or_founded_before ?? ''}
            onChange={e =>
              setOr('or_founded_before', e.target.value ? Number(e.target.value) : undefined)
            }
          />
        </AdvField>
        <AdvField label="Min Revenue (EUR)">
          <input
            type="number" className="adv-input"
            min={0} step={100_000} placeholder="e.g. 500000"
            value={orFilters.or_min_revenue ?? ''}
            onChange={e =>
              setOr('or_min_revenue', e.target.value ? Number(e.target.value) : undefined)
            }
          />
        </AdvField>
        <AdvToggle
          label="Distressed Only (Net Income ≤ 0)"
          checked={orFilters.or_distress_only ?? false}
          onChange={v => setOr('or_distress_only', v)}
        />
      </DrawerCol>

      {/* Col 3 — Outreach */}
      <DrawerCol title="Outreach">
        <AdvToggle
          label="Generate Cold Outreach Drafts"
          checked={config.generate_outreach_drafts}
          onChange={v => set('generate_outreach_drafts', v)}
        />
        <AdvField label={`Min Crisis Score — ${config.outreach_min_score}`}>
          <input
            type="range" min={0} max={100} step={5}
            value={config.outreach_min_score}
            onChange={e => set('outreach_min_score', Number(e.target.value))}
            className="slider"
            disabled={!config.generate_outreach_drafts}
          />
          <div className="flex justify-between text-[9px] text-slate-600 mt-0.5">
            <span>0</span><span>100</span>
          </div>
        </AdvField>
        <AdvField label="Max Drafts">
          <input
            type="number" className="adv-input"
            min={0} step={10}
            value={config.max_outreach_drafts}
            onChange={e => set('max_outreach_drafts', Number(e.target.value))}
            disabled={!config.generate_outreach_drafts}
          />
        </AdvField>
        <AdvField label="Draft Language">
          <div className="flex gap-1">
            {(['de', 'en'] as const).map(lang => (
              <button
                key={lang} type="button"
                onClick={() => set('outreach_draft_language', lang)}
                disabled={!config.generate_outreach_drafts}
                className={`flex-1 py-1 rounded text-[10px] font-semibold border uppercase
                            transition-colors disabled:opacity-40
                            ${config.outreach_draft_language === lang
                              ? 'bg-brand/20 border-brand/40 text-brand'
                              : 'bg-transparent border-slate-700 text-slate-500 hover:text-slate-300'}`}
              >
                {lang === 'de' ? '🇩🇪 DE' : '🇬🇧 EN'}
              </button>
            ))}
          </div>
        </AdvField>
      </DrawerCol>

      {/* Col 4 — Delivery */}
      <DrawerCol title="Delivery">
        <AdvToggle
          label="Email Report on Completion"
          checked={config.send_email}
          onChange={v => set('send_email', v)}
        />
        <AdvField label="Recipient Email">
          <input
            type="email" className="adv-input"
            placeholder="you@example.com"
            value={config.email_to}
            onChange={e => set('email_to', e.target.value)}
            disabled={!config.send_email}
          />
        </AdvField>
        <AdvField label={`Min Crisis Score for Alert — ${config.email_min_crisis_score}`}>
          <input
            type="range" min={0} max={100} step={5}
            value={config.email_min_crisis_score}
            onChange={e => set('email_min_crisis_score', Number(e.target.value))}
            className="slider"
            disabled={!config.send_email}
          />
          <div className="flex justify-between text-[9px] text-slate-600 mt-0.5">
            <span>0</span><span>100</span>
          </div>
          <p className="mt-1 text-[9px] text-slate-600 leading-snug">
            Only companies scoring ≥ this threshold are included in the email.
          </p>
        </AdvField>
        <AdvField label="Report Language">
          <div className="flex gap-1">
            {(['de', 'en'] as const).map(lang => (
              <button
                key={lang} type="button"
                onClick={() => set('report_language', lang)}
                disabled={!config.send_email}
                className={`flex-1 py-1 rounded text-[10px] font-semibold border uppercase
                            transition-colors disabled:opacity-40
                            ${config.report_language === lang
                              ? 'bg-brand/20 border-brand/40 text-brand'
                              : 'bg-transparent border-slate-700 text-slate-500 hover:text-slate-300'}`}
              >
                {lang === 'de' ? '🇩🇪 DE' : '🇬🇧 EN'}
              </button>
            ))}
          </div>
        </AdvField>
      </DrawerCol>
    </div>
  );
}

// ── Advanced drawer — North Data ─────────────────────────────────────────────

function NdAdvanced({
  ndFilters, setNd, config, set,
}: {
  ndFilters: NorthDataFilters;
  setNd: <K extends keyof NorthDataFilters>(k: K, v: NorthDataFilters[K]) => void;
  config: ApiConfig;
  set: <K extends keyof ApiConfig>(k: K, v: ApiConfig[K]) => void;
}) {
  return (
    <div className="grid grid-cols-5 gap-px bg-slate-800">

      {/* Col 1 — Revenue, Earnings & Equity */}
      <DrawerCol title="Revenue, Earnings &amp; Equity">
        <AdvField label="Min Revenue (EUR)">
          <input
            type="number" className="adv-input"
            min={0} step={100_000} placeholder="e.g. 500000"
            value={ndFilters.nd_min_revenue ?? ''}
            onChange={e => setNd('nd_min_revenue', e.target.value ? Number(e.target.value) : undefined)}
          />
        </AdvField>
        <AdvField label="Max Revenue (EUR)">
          <input
            type="number" className="adv-input"
            min={0} step={100_000} placeholder="e.g. 5000000"
            value={ndFilters.nd_max_revenue ?? ''}
            onChange={e => setNd('nd_max_revenue', e.target.value ? Number(e.target.value) : undefined)}
          />
        </AdvField>
        <AdvField label="Min Earnings (EUR)">
          <input
            type="number" className="adv-input"
            step={10_000} placeholder="e.g. -500000"
            value={ndFilters.nd_min_earnings ?? ''}
            onChange={e => setNd('nd_min_earnings', e.target.value ? Number(e.target.value) : undefined)}
          />
        </AdvField>
        <AdvField label="Max Earnings (EUR)">
          <input
            type="number" className="adv-input"
            step={10_000} placeholder="e.g. 0"
            value={ndFilters.nd_max_earnings ?? ''}
            onChange={e => setNd('nd_max_earnings', e.target.value ? Number(e.target.value) : undefined)}
          />
        </AdvField>
        <AdvField
          label="Max Equity (EUR)"
          tooltip="Set to 0 to find §19 InsO negative equity companies"
        >
          <input
            type="number" className="adv-input"
            step={10_000} placeholder="e.g. 0"
            value={ndFilters.nd_max_equity_eur ?? ''}
            onChange={e => setNd('nd_max_equity_eur', e.target.value !== '' ? Number(e.target.value) : undefined)}
          />
        </AdvField>
        <AdvField label="Max Earnings CAGR (%)">
          <input
            type="number" className="adv-input"
            step={1} placeholder="e.g. -5"
            value={ndFilters.nd_max_earnings_cagr_pct ?? ''}
            onChange={e => setNd('nd_max_earnings_cagr_pct', e.target.value !== '' ? Number(e.target.value) : undefined)}
          />
          <p className="mt-1 text-[9px] text-slate-600 leading-snug">
            Filter for declining earnings — e.g. −5 = CAGR ≤ −5%
          </p>
        </AdvField>
        <AdvField label="Min Revenue CAGR (%)">
          <input
            type="number" className="adv-input"
            step={1} placeholder="e.g. -20"
            value={ndFilters.nd_min_revenue_cagr_pct ?? ''}
            onChange={e => setNd('nd_min_revenue_cagr_pct', e.target.value !== '' ? Number(e.target.value) : undefined)}
          />
        </AdvField>
      </DrawerCol>

      {/* Col 2 — Location & Industry */}
      <DrawerCol title="Location &amp; Industry">
        <AdvField label="City">
          <input
            type="text" className="adv-input"
            placeholder="München, Berlin…"
            value={ndFilters.nd_location_city ?? ''}
            onChange={e => setNd('nd_location_city', e.target.value)}
          />
        </AdvField>
        <AdvField label="NACE Code Prefix">
          <input
            type="text" className="adv-input"
            placeholder="e.g. 47  or  10.41"
            value={ndFilters.nd_industry_prefix ?? ''}
            onChange={e => setNd('nd_industry_prefix', e.target.value)}
          />
          <p className="mt-1 text-[9px] text-slate-600 leading-snug">
            Prefix-matches the WZ/NACE industry code — e.g. "47" = all retail,
            "49.4" = freight transport.
          </p>
        </AdvField>
        <AdvField label="Industry Keyword">
          <input
            type="text" className="adv-input"
            placeholder="Tanklager, Logistik…"
            value={ndFilters.nd_industry_segment ?? ''}
            onChange={e => setNd('nd_industry_segment', e.target.value)}
          />
        </AdvField>
      </DrawerCol>

      {/* Col 3 — Company Size & Capital */}
      <DrawerCol title="Company Size &amp; Capital">
        <AdvField label="Min Total Assets (EUR)">
          <input
            type="number" className="adv-input"
            min={0} step={100_000} placeholder="e.g. 1000000"
            value={ndFilters.nd_min_total_assets ?? ''}
            onChange={e => setNd('nd_min_total_assets', e.target.value ? Number(e.target.value) : undefined)}
          />
        </AdvField>
        <AdvField label="Max Total Assets (EUR)">
          <input
            type="number" className="adv-input"
            min={0} step={100_000} placeholder="e.g. 50000000"
            value={ndFilters.nd_max_total_assets ?? ''}
            onChange={e => setNd('nd_max_total_assets', e.target.value ? Number(e.target.value) : undefined)}
          />
        </AdvField>
        <AdvField label="Min Employees">
          <input
            type="number" className="adv-input"
            min={0} step={1} placeholder="e.g. 10"
            value={ndFilters.nd_min_employees ?? ''}
            onChange={e => setNd('nd_min_employees', e.target.value ? Number(e.target.value) : undefined)}
          />
        </AdvField>
        <AdvField label="Max Employees">
          <input
            type="number" className="adv-input"
            min={0} step={1} placeholder="e.g. 250"
            value={ndFilters.nd_max_employees ?? ''}
            onChange={e => setNd('nd_max_employees', e.target.value ? Number(e.target.value) : undefined)}
          />
        </AdvField>
        <AdvField label="Min Base Capital (EUR)">
          <input
            type="number" className="adv-input"
            min={0} step={25_000} placeholder="e.g. 25000"
            value={ndFilters.nd_min_base_capital ?? ''}
            onChange={e => setNd('nd_min_base_capital', e.target.value ? Number(e.target.value) : undefined)}
          />
        </AdvField>
        <AdvField label="Max Base Capital (EUR)">
          <input
            type="number" className="adv-input"
            min={0} step={25_000} placeholder="e.g. 500000"
            value={ndFilters.nd_max_base_capital ?? ''}
            onChange={e => setNd('nd_max_base_capital', e.target.value ? Number(e.target.value) : undefined)}
          />
        </AdvField>
        <AdvField
          label="Min Real Estate (EUR)"
          tooltip="Find companies with tangible recovery assets"
        >
          <input
            type="number" className="adv-input"
            min={0} step={100_000} placeholder="e.g. 500000"
            value={ndFilters.nd_min_real_estate_eur ?? ''}
            onChange={e => setNd('nd_min_real_estate_eur', e.target.value ? Number(e.target.value) : undefined)}
          />
        </AdvField>
      </DrawerCol>

      {/* Col 4 — Company Profile */}
      <DrawerCol title="Company Profile">
        <AdvField label="Company Status">
          <select
            className="adv-input"
            value={ndFilters.nd_company_status ?? ''}
            onChange={e => setNd('nd_company_status', e.target.value)}
          >
            <option value="">— Any status —</option>
            <option value="active">Active</option>
            <option value="liquidation">In Liquidation</option>
            <option value="deleted">Dissolved / Deleted</option>
            <option value="insolvent">Insolvent</option>
          </select>
        </AdvField>
        <AdvField label="Legal Form">
          <select
            className="adv-input"
            value={ndFilters.nd_legal_form ?? ''}
            onChange={e => setNd('nd_legal_form', e.target.value)}
          >
            <option value="">— Any form —</option>
            <optgroup label="Common">
              <option value="GmbH">GmbH</option>
              <option value="GmbH & Co. KG">GmbH &amp; Co. KG</option>
              <option value="AG">AG</option>
              <option value="UG">UG (haftungsbeschränkt)</option>
              <option value="KG">KG</option>
              <option value="OHG">OHG</option>
              <option value="GbR">GbR</option>
              <option value="e.K.">e.K.</option>
            </optgroup>
            <optgroup label="Non-Profit / Charitable">
              <option value="gGmbH">gGmbH</option>
              <option value="gAG">gAG</option>
              <option value="gUG">gUG (haftungsbeschränkt)</option>
              <option value="gSE">gSE</option>
              <option value="e.V.">e.V.</option>
              <option value="eG">eG</option>
            </optgroup>
            <optgroup label="Specialized">
              <option value="eGbR">eGbR</option>
              <option value="KGaA">KGaA</option>
              <option value="InvAG">InvAG</option>
              <option value="REITG">REITG</option>
              <option value="PartG">PartG</option>
              <option value="PartG mbB">PartG mbB</option>
              <option value="SE">SE</option>
              <option value="EWIV">EWIV</option>
            </optgroup>
            <optgroup label="Public Law">
              <option value="AöR">AöR</option>
              <option value="KöR">KöR</option>
              <option value="ZweckV">ZweckV</option>
            </optgroup>
          </select>
        </AdvField>
        <AdvField label="Founded Before (Year)">
          <input
            type="number" className="adv-input"
            min={1800} max={new Date().getFullYear()}
            placeholder={String(new Date().getFullYear() - 5)}
            value={ndFilters.nd_founded_before ?? ''}
            onChange={e =>
              setNd('nd_founded_before', e.target.value ? Number(e.target.value) : undefined)
            }
          />
        </AdvField>
        <AdvToggle
          label="Distressed Only (Earnings ≤ 0)"
          checked={ndFilters.nd_distress_only ?? false}
          onChange={v => setNd('nd_distress_only', v)}
        />
      </DrawerCol>

      {/* Col 5 — Output & Outreach */}
      <DrawerCol title="Output &amp; Outreach">
        {/* Format picker */}
        <div className="space-y-1.5">
          {([
            ['narrative',   '📝 Narrative',   'Readable prose analysis per company'],
            ['json_strict', '{ } JSON Strict', 'Raw JSON with German text & resolution dates'],
          ] as const).map(([val, label, hint]) => (
            <button
              key={val}
              type="button"
              onClick={() => setNd('nd_output_format', val as NdOutputFormat)}
              className={`w-full text-left px-3 py-2 rounded border text-[10px] font-semibold
                          tracking-wide uppercase transition-colors
                          ${(ndFilters.nd_output_format ?? 'narrative') === val
                            ? 'bg-brand/20 border-brand/40 text-brand'
                            : 'bg-transparent border-slate-700 text-slate-500 hover:text-slate-300'}`}
            >
              <div>{label}</div>
              <div className="font-normal normal-case tracking-normal text-[9px] mt-0.5 opacity-60">
                {hint}
              </div>
            </button>
          ))}
        </div>

        {/* Divider */}
        <div className="border-t border-slate-800 pt-3 mt-1 space-y-3">
          <p className="text-[9px] font-bold tracking-widest uppercase text-slate-600">
            Cold Outreach
          </p>

          <AdvToggle
            label="Generate Cold Outreach Drafts"
            checked={ndFilters.nd_generate_outreach ?? false}
            onChange={v => setNd('nd_generate_outreach', v)}
          />

          <AdvField label={`Min Crisis Score — ${ndFilters.nd_min_crisis_score_for_outreach ?? 50}`}>
            <input
              type="range" min={0} max={100} step={5}
              value={ndFilters.nd_min_crisis_score_for_outreach ?? 50}
              onChange={e => setNd('nd_min_crisis_score_for_outreach', Number(e.target.value))}
              className="slider"
              disabled={!ndFilters.nd_generate_outreach}
            />
            <div className="flex justify-between text-[9px] text-slate-600 mt-0.5">
              <span>0</span><span>100</span>
            </div>
          </AdvField>

          <AdvField label="Max Drafts">
            <input
              type="number" className="adv-input"
              min={1} step={1}
              value={ndFilters.nd_max_outreach_drafts ?? 10}
              onChange={e => setNd('nd_max_outreach_drafts', Number(e.target.value))}
              disabled={!ndFilters.nd_generate_outreach}
            />
          </AdvField>

          <AdvField label="Draft Language">
            <div className="flex gap-1">
              {(['de', 'en'] as const).map(lang => (
                <button
                  key={lang} type="button"
                  disabled={!ndFilters.nd_generate_outreach}
                  onClick={() => setNd('nd_outreach_language', lang)}
                  className={`flex-1 py-1 rounded text-[10px] font-semibold border uppercase
                              transition-colors disabled:opacity-40
                              ${(ndFilters.nd_outreach_language ?? 'de') === lang
                                ? 'bg-brand/20 border-brand/40 text-brand'
                                : 'bg-transparent border-slate-700 text-slate-500 hover:text-slate-300'}`}
                >
                  {lang === 'de' ? '🇩🇪 DE' : '🇬🇧 EN'}
                </button>
              ))}
            </div>
          </AdvField>
        </div>

        {/* Report Delivery */}
        <div className="border-t border-slate-800 pt-3 mt-1 space-y-3">
          <p className="text-[9px] font-bold tracking-widest uppercase text-slate-600">
            Report Delivery
          </p>

          <AdvToggle
            label="Email Report on Completion"
            checked={config.send_email}
            onChange={v => set('send_email', v)}
          />

          <AdvField label="Recipient Email">
            <input
              type="email" className="adv-input"
              placeholder="you@example.com"
              value={config.email_to}
              onChange={e => set('email_to', e.target.value)}
              disabled={!config.send_email}
            />
          </AdvField>

          <AdvField label={`Min Crisis Score for Alert — ${config.email_min_crisis_score}`}>
            <input
              type="range" min={0} max={100} step={5}
              value={config.email_min_crisis_score}
              onChange={e => set('email_min_crisis_score', Number(e.target.value))}
              className="slider"
              disabled={!config.send_email}
            />
            <div className="flex justify-between text-[9px] text-slate-600 mt-0.5">
              <span>0</span><span>100</span>
            </div>
          </AdvField>
          <AdvField label="Report Language">
            <div className="flex gap-1">
              {(['de', 'en'] as const).map(lang => (
                <button
                  key={lang} type="button"
                  onClick={() => set('report_language', lang)}
                  disabled={!config.send_email}
                  className={`flex-1 py-1 rounded text-[10px] font-semibold border uppercase
                              transition-colors disabled:opacity-40
                              ${config.report_language === lang
                                ? 'bg-brand/20 border-brand/40 text-brand'
                                : 'bg-transparent border-slate-700 text-slate-500 hover:text-slate-300'}`}
                >
                  {lang === 'de' ? '🇩🇪 DE' : '🇬🇧 EN'}
                </button>
              ))}
            </div>
          </AdvField>
        </div>
      </DrawerCol>
    </div>
  );
}

// ── Drawer sub-components ────────────────────────────────────────────────────

function DrawerCol({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="bg-slate-900 px-5 py-4 space-y-4">
      <p className="text-[9px] font-bold tracking-widest uppercase text-slate-600 mb-3"
         dangerouslySetInnerHTML={{ __html: title }} />
      {children}
    </div>
  );
}

function AdvField({
  label, children, tooltip,
}: {
  label: string; children: React.ReactNode; tooltip?: string;
}) {
  return (
    <div>
      <label className="flex items-center gap-1 text-[10px] font-semibold text-slate-400 mb-1">
        {label}
        {tooltip && (
          <span
            title={tooltip}
            className="cursor-help text-[9px] text-slate-600 hover:text-brand transition-colors"
          >
            ⓘ
          </span>
        )}
      </label>
      {children}
    </div>
  );
}

function AdvToggle({
  label, checked, onChange,
}: {
  label: string; checked: boolean; onChange: (v: boolean) => void;
}) {
  return (
    <button
      type="button"
      onClick={() => onChange(!checked)}
      className="flex w-full items-center justify-between gap-2"
    >
      <span className="text-[10px] font-semibold text-slate-400 text-left leading-snug">
        {label}
      </span>
      <span
        className={`relative inline-flex h-4 w-7 shrink-0 rounded-full border transition-colors
          ${checked ? 'border-brand bg-brand/25' : 'border-slate-600 bg-transparent'}`}
      >
        <span
          className={`inline-block h-2.5 w-2.5 mt-px rounded-full transition-transform
            ${checked ? 'translate-x-3 bg-brand' : 'translate-x-px bg-slate-600'}`}
        />
      </span>
    </button>
  );
}

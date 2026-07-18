/**
 * CompanyCard — high-density deal row for the Dashboard results table.
 *
 * Collapsed: single row matching the Dashboard's DEAL_GRID column template.
 * Expanded:  full-width inline panel with LLM analysis, diagnoses, outreach draft.
 *
 * Grid template (must match Dashboard.tsx DEAL_GRID):
 *   grid-cols-[2.5rem_3rem_1fr_5.5rem_10rem_10rem_3rem]
 */
import { useState } from 'react';
import type { CompanyResult } from '../types/api';

// ── Helpers ──────────────────────────────────────────────────────────────────

function scoreTextColor(score: number): string {
  if (score >= 70) return 'text-crisis-acute';
  if (score >= 50) return 'text-crisis-risk';
  if (score >= 30) return 'text-crisis-strained';
  return 'text-crisis-stable';
}

function fmtEur(val: number): string {
  const abs = Math.abs(val);
  const sign = val < 0 ? '−' : '';
  if (abs >= 1_000_000) return `${sign}€${(abs / 1_000_000).toFixed(1)}M`;
  if (abs >= 1_000)     return `${sign}€${(abs / 1_000).toFixed(0)}k`;
  return `${sign}€${abs.toFixed(0)}`;
}

function fmtPct(val: number): string {
  return `${val >= 0 ? '+' : ''}${val.toFixed(1)}%`;
}

function fmtDateDe(iso: string): string | null {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return null;
  const dd = String(d.getUTCDate()).padStart(2, '0');
  const mm = String(d.getUTCMonth() + 1).padStart(2, '0');
  return `${dd}.${mm}.${d.getUTCFullYear()}`;
}

function scoreBadgeClass(category: string): string {
  const c = category.toLowerCase();
  if (c.includes('acute') || c.includes('akut'))          return 'text-crisis-acute   bg-crisis-acute/10   border-crisis-acute/30';
  if (c.includes('risk')  || c.includes('gefährdet'))     return 'text-crisis-risk    bg-crisis-risk/10    border-crisis-risk/30';
  if (c.includes('strained') || c.includes('angespannt')) return 'text-crisis-strained bg-crisis-strained/10 border-crisis-strained/30';
  return                                                          'text-crisis-stable  bg-crisis-stable/10  border-crisis-stable/10';
}

const DIAGNOSES = [
  { key: 'diagnosis_solvency',              label: 'Solvenz / Eigenkapital' },
  { key: 'diagnosis_liquidity',             label: 'Liquidität'             },
  { key: 'diagnosis_refinancing',           label: 'Refinanzierungsrisiko'  },
  { key: 'diagnosis_working_capital',       label: 'Working Capital'        },
  { key: 'diagnosis_balance_sheet_quality', label: 'Bilanzqualität'         },
] as const;

const GRID = 'grid grid-cols-[2.5rem_3rem_1fr_5.5rem_10rem_10rem_3rem]';

// ── CompanyCard ──────────────────────────────────────────────────────────────

interface Props {
  company: CompanyResult;
  selected: boolean;
  onToggleSelect: () => void;
}

export function CompanyCard({ company: c, selected, onToggleSelect }: Props) {
  const [expanded, setExpanded] = useState(false);

  return (
    <div>
      {/* ── Summary row ──────────────────────────────────────────────────── */}
      <div
        role="row"
        onClick={() => setExpanded(v => !v)}
        className={`${GRID} items-center border-b border-slate-800/70 cursor-pointer
                    transition-colors duration-100
                    ${expanded
                      ? 'bg-slate-900/60'
                      : 'hover:bg-slate-900/40'}`}
      >
        {/* Select */}
        <div className="flex items-center justify-center h-12">
          <input
            type="checkbox"
            checked={selected}
            onChange={onToggleSelect}
            onClick={(e) => e.stopPropagation()}
            aria-label={`${c.name} auswählen`}
            className="h-3.5 w-3.5 rounded-sm border-slate-700 bg-slate-900
                       text-brand accent-brand cursor-pointer
                       focus:ring-1 focus:ring-brand/50 focus:ring-offset-0"
          />
        </div>

        {/* Rank */}
        <div className="flex items-center justify-center h-12 text-[10px] font-mono font-bold text-slate-600">
          {String(c.rank).padStart(2, '0')}
        </div>

        {/* Company name + ID */}
        <div className="py-2 pr-4 min-w-0">
          <div className="flex items-center gap-2 min-w-0">
            <span className="font-semibold text-[13px] text-slate-100 truncate leading-snug">
              {c.name}
            </span>
            {c.has_outreach_draft && (
              <span
                className="shrink-0 h-1.5 w-1.5 rounded-full bg-brand"
                title="Outreach draft ready"
              />
            )}
          </div>
          <span className="text-[10px] text-slate-600 font-mono">{c.company_id}</span>
        </div>

        {/* Crisis score */}
        <div className="flex flex-col items-center justify-center py-2">
          <div className="flex items-baseline gap-px">
            <span className={`text-xl font-extrabold tabular-nums leading-none ${scoreTextColor(c.score)}`}>
              {c.score}
            </span>
            <span className="text-[9px] text-slate-600 font-mono">/100</span>
          </div>
          <div
            className={`mt-1 h-0.5 rounded-full ${scoreTextColor(c.score)
              .replace('text-', 'bg-').replace('/80', '').replace('/70', '')}`}
            style={{ width: `${Math.max(12, Math.round(c.score / 100 * 32))}px`, opacity: 0.5 }}
          />
        </div>

        {/* Category badge */}
        <div className="py-2 pr-2">
          <span className={`pill border ${scoreBadgeClass(c.category)}`}>
            {c.category}
          </span>
          {c.liquidation_date && fmtDateDe(c.liquidation_date) && (
            <span className="block mt-1 text-[9px] text-slate-500 whitespace-nowrap">
              In Liquidation seit {fmtDateDe(c.liquidation_date)}
            </span>
          )}
        </div>

        {/* Net income */}
        <div className="py-2 pr-4 text-right">
          {c.is_profit_hidden ? (
            <span className="text-[11px] text-slate-600 italic">Geschützt</span>
          ) : (
            <span
              className={`text-[11px] font-mono tabular-nums ${
                c.last_year_net_income_eur !== null && c.last_year_net_income_eur < 0
                  ? 'text-crisis-acute/80'
                  : 'text-slate-400'
              }`}
            >
              {c.last_year_net_income_formatted}
            </span>
          )}
        </div>

        {/* Expand chevron */}
        <div className="flex items-center justify-center">
          <span className={`text-slate-600 text-sm transition-transform duration-200 ${expanded ? 'rotate-90' : ''}`}>
            ›
          </span>
        </div>
      </div>

      {/* ── Expanded detail panel ─────────────────────────────────────────── */}
      {expanded && (
        <div className="border-b border-slate-800 bg-slate-900/40 animate-fade-in">

          {/* ── Distress Metrics Bar — shown when North Data distress columns present ── */}
          {(c.equity_eur != null || c.earnings_cagr_pct != null ||
            c.revenue_cagr_pct != null || c.real_estate_eur != null) && (
            <div className="px-8 pt-5 pb-0">
              <p className="text-[9px] font-bold tracking-widest uppercase text-slate-600 mb-2">
                M&amp;A Distress Core
              </p>
              <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2">
                <DistressMetric
                  label="Eigenkapital"
                  value={c.equity_eur != null ? fmtEur(c.equity_eur) : 'N/A'}
                  negative={c.equity_eur != null && c.equity_eur < 0}
                  badge={c.equity_eur != null && c.equity_eur < 0 ? '§19 InsO' : undefined}
                />
                <DistressMetric
                  label="Verbindlichkeiten"
                  value={c.liabilities_eur != null ? fmtEur(c.liabilities_eur) : 'N/A'}
                />
                <DistressMetric
                  label="Kassenbestand"
                  value={c.cash_on_hand_eur != null ? fmtEur(c.cash_on_hand_eur) : 'N/A'}
                  negative={c.cash_on_hand_eur != null && c.cash_on_hand_eur < 50_000}
                />
                <DistressMetric
                  label="Gewinn-CAGR"
                  value={c.earnings_cagr_pct != null ? fmtPct(c.earnings_cagr_pct) : 'N/A'}
                  negative={c.earnings_cagr_pct != null && c.earnings_cagr_pct < -5}
                  positive={c.earnings_cagr_pct != null && c.earnings_cagr_pct >= 0}
                />
                <DistressMetric
                  label="Umsatz-CAGR"
                  value={c.revenue_cagr_pct != null ? fmtPct(c.revenue_cagr_pct) : 'N/A'}
                  negative={c.revenue_cagr_pct != null && c.revenue_cagr_pct < -5}
                  positive={c.revenue_cagr_pct != null && c.revenue_cagr_pct >= 0}
                />
                <DistressMetric
                  label="Immobilien"
                  value={c.real_estate_eur != null ? fmtEur(c.real_estate_eur) : 'N/A'}
                  positive={c.real_estate_eur != null && c.real_estate_eur > 0}
                />
              </div>
            </div>
          )}

          <div className="grid grid-cols-2 gap-8 px-8 py-6">

            {/* ── Left column ──────────────────────────────────────────── */}
            <div className="space-y-5">

              {/* LLM provider */}
              {c.provider && (
                <p className="text-[9px] text-slate-600 uppercase tracking-widest">
                  Analyse durch <span className="text-slate-500 capitalize">{c.provider}</span>
                </p>
              )}

              {/* Executive summary */}
              {c.executive_summary && (
                <div>
                  <SectionLabel>Zusammenfassung</SectionLabel>
                  <p className="text-xs text-slate-300 leading-relaxed">{c.executive_summary}</p>
                </div>
              )}

              {/* Warning signals */}
              {c.top_warning_signals.length > 0 && (
                <div>
                  <SectionLabel>⚠ Warnsignale</SectionLabel>
                  <ul className="space-y-1.5">
                    {c.top_warning_signals.map((sig, i) => (
                      <li key={i} className="flex items-start gap-2 text-[11px] text-slate-400 leading-snug">
                        <span className="shrink-0 text-crisis-strained mt-px">›</span>
                        {sig}
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {/* Next steps + data gaps */}
              {(c.next_review_steps || c.data_gaps) && (
                <div className="space-y-3">
                  {c.next_review_steps && (
                    <div>
                      <SectionLabel>Nächste Prüfschritte</SectionLabel>
                      <p className="text-[11px] text-slate-400 leading-relaxed">{c.next_review_steps}</p>
                    </div>
                  )}
                  {c.data_gaps && (
                    <div>
                      <SectionLabel>Datenlücken</SectionLabel>
                      <p className="text-[11px] text-slate-400 leading-relaxed">{c.data_gaps}</p>
                    </div>
                  )}
                </div>
              )}

              {/* Contact block */}
              {(c.management_names.length > 0 || c.email || c.website || c.address_formatted) && (
                <div className="pt-4 border-t border-slate-800 grid grid-cols-2 gap-x-4 gap-y-1.5">
                  {c.management_names.length > 0 && (
                    <ContactItem icon="👤" label={c.management_names.join(', ')} span />
                  )}
                  {c.address_formatted && (
                    <ContactItem icon="📍" label={c.address_formatted} span />
                  )}
                  {c.email && (
                    <ContactItem icon="✉" label={c.email} href={`mailto:${c.email}`} />
                  )}
                  {c.website && (
                    <ContactItem
                      icon="🔗"
                      label={(() => {
                        try {
                          return new URL(c.website.startsWith('http') ? c.website : `https://${c.website}`).hostname;
                        } catch {
                          return c.website;
                        }
                      })()}
                      href={c.website.startsWith('http') ? c.website : `https://${c.website}`}
                    />
                  )}
                  {c.linkedin_url && (
                    <ContactItem icon="in" label="LinkedIn" href={c.linkedin_url} />
                  )}
                </div>
              )}
            </div>

            {/* ── Right column ─────────────────────────────────────────── */}
            <div className="space-y-5">

              {/* Diagnoses */}
              <div>
                <SectionLabel>Diagnosen</SectionLabel>
                <div className="space-y-3">
                  {DIAGNOSES.map(({ key, label }) => {
                    const text = c[key];
                    if (!text) return null;
                    return (
                      <div key={key}>
                        <p className="text-[9px] font-bold tracking-wide uppercase text-slate-600 mb-0.5">
                          {label}
                        </p>
                        <p className="text-[11px] text-slate-400 leading-relaxed">{text}</p>
                      </div>
                    );
                  })}
                </div>
              </div>

              {/* Ratio overview */}
              {c.ratio_overview && (
                <div>
                  <SectionLabel>Kennzahlenübersicht</SectionLabel>
                  <pre className="text-[10px] font-mono text-slate-500 whitespace-pre-wrap leading-relaxed
                                  bg-slate-950/60 rounded px-3 py-2 border border-slate-800">
                    {c.ratio_overview}
                  </pre>
                </div>
              )}

              {/* Outreach draft */}
              {c.outreach_draft && (
                <OutreachDraft
                  draft={c.outreach_draft}
                  companyEmail={c.email}
                  companyName={c.name}
                />
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

// ── Sub-components ────────────────────────────────────────────────────────────

function SectionLabel({ children }: { children: React.ReactNode }) {
  return (
    <p className="text-[9px] font-bold tracking-widest uppercase text-slate-600 mb-2">
      {children}
    </p>
  );
}

function DistressMetric({
  label, value, negative, positive, badge,
}: {
  label: string;
  value: string;
  negative?: boolean;
  positive?: boolean;
  badge?: string;
}) {
  const valueColor = negative
    ? 'text-crisis-acute'
    : positive
      ? 'text-crisis-stable'
      : 'text-slate-300';

  return (
    <div className={`rounded border px-3 py-2 ${
      negative
        ? 'border-crisis-acute/30 bg-crisis-acute/5'
        : positive
          ? 'border-crisis-stable/20 bg-crisis-stable/5'
          : 'border-slate-800 bg-slate-950/40'
    }`}>
      <p className="text-[9px] font-semibold uppercase tracking-wide text-slate-600 mb-0.5">{label}</p>
      <div className="flex items-center gap-1.5">
        <span className={`text-[13px] font-bold font-mono tabular-nums leading-none ${valueColor}`}>
          {value}
        </span>
        {badge && (
          <span className="text-[8px] font-bold tracking-wide uppercase px-1 py-0.5 rounded
                           bg-crisis-acute/20 text-crisis-acute border border-crisis-acute/30">
            {badge}
          </span>
        )}
      </div>
    </div>
  );
}

function ContactItem({
  icon, label, href, span,
}: {
  icon: string; label: string; href?: string; span?: boolean;
}) {
  const cls = `flex items-start gap-1.5 text-[10px] leading-snug
               ${span ? 'col-span-2' : ''}
               ${href ? 'text-brand hover:text-brand-dark transition-colors' : 'text-slate-500'}`;
  const content = (
    <>
      <span className="shrink-0 mt-px">{icon}</span>
      <span className="truncate">{label}</span>
    </>
  );
  return href ? (
    <a href={href} target="_blank" rel="noopener noreferrer" className={cls}>
      {content}
    </a>
  ) : (
    <span className={cls}>{content}</span>
  );
}

function OutreachDraft({
  draft,
  companyEmail,
  companyName,
}: {
  draft: string;
  companyEmail: string | null;
  companyName: string;
}) {
  const [open, setOpen]     = useState(false);
  const [copied, setCopied] = useState(false);

  const canSend = Boolean(companyEmail?.trim());

  const mailtoHref = canSend
    ? `mailto:${companyEmail}?subject=${encodeURIComponent(`M&A Inquiry: ${companyName}`)}&body=${encodeURIComponent(draft)}`
    : undefined;

  function handleCopy() {
    navigator.clipboard.writeText(draft).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    });
  }

  return (
    <div className="rounded-md border border-brand/20 bg-brand/5">
      {/* Accordion header */}
      <button
        type="button"
        onClick={() => setOpen(v => !v)}
        className="w-full flex items-center justify-between px-4 py-2.5
                   text-[10px] font-semibold tracking-widest uppercase
                   text-brand hover:text-brand/80 transition-colors"
      >
        <span className="flex items-center gap-2">✉ Anschreiben-Entwurf</span>
        <span className="text-xs opacity-60">{open ? '▲' : '▼'}</span>
      </button>

      {open && (
        <div className="px-4 pb-4 animate-fade-in">
          <pre className="whitespace-pre-wrap font-mono text-[11px] text-slate-300 leading-relaxed
                          bg-slate-950/70 rounded border border-slate-800 p-3 max-h-64 overflow-y-auto">
            {draft}
          </pre>

          {/* Action row */}
          <div className="mt-2 flex items-center gap-2 flex-wrap">

            {/* Copy */}
            <button
              type="button"
              onClick={handleCopy}
              className="px-3 py-1.5 rounded border border-brand/25 text-[10px] font-semibold
                         text-brand hover:bg-brand/10 transition-colors"
            >
              {copied ? '✓ Kopiert' : 'In Zwischenablage kopieren'}
            </button>

            {/* Open in email client */}
            <div className="relative group">
              {canSend ? (
                <a
                  href={mailtoHref}
                  className="px-3 py-1.5 rounded border border-brand/40 bg-brand/10
                             text-[10px] font-semibold text-brand hover:bg-brand/20
                             transition-colors inline-block"
                >
                  ↗ Im E-Mail-Programm öffnen
                </a>
              ) : (
                <span
                  className="px-3 py-1.5 rounded border border-slate-700
                             text-[10px] font-semibold text-slate-600
                             cursor-not-allowed inline-block"
                >
                  ↗ Im E-Mail-Programm öffnen
                </span>
              )}

              {/* Tooltip — only when email is missing */}
              {!canSend && (
                <div className="pointer-events-none absolute bottom-full left-1/2 -translate-x-1/2 mb-1.5
                                whitespace-nowrap rounded bg-slate-900 border border-slate-700
                                px-2 py-1 text-[10px] text-slate-400
                                opacity-0 group-hover:opacity-100 transition-opacity z-10">
                  Keine E-Mail-Adresse für dieses Unternehmen verfügbar
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

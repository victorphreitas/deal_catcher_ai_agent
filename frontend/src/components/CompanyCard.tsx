import { useState } from 'react';
import type { CompanyResult } from '../types/api';

function crisisStyle(category: string): string {
  const c = category.toLowerCase();
  if (c.includes('acute'))    return 'text-crisis-acute   bg-crisis-acute/10   border-crisis-acute/30';
  if (c.includes('risk'))     return 'text-crisis-risk    bg-crisis-risk/10    border-crisis-risk/30';
  if (c.includes('strained')) return 'text-crisis-strained bg-crisis-strained/10 border-crisis-strained/30';
  return                              'text-crisis-stable  bg-crisis-stable/10  border-crisis-stable/30';
}

const DIAGNOSES = [
  { key: 'diagnosis_solvency',              label: 'Solvency / Equity' },
  { key: 'diagnosis_liquidity',             label: 'Liquidity' },
  { key: 'diagnosis_refinancing',           label: 'Refinancing Risk' },
  { key: 'diagnosis_working_capital',       label: 'Working Capital' },
  { key: 'diagnosis_balance_sheet_quality', label: 'Balance Sheet Quality' },
] as const;

interface Props {
  company: CompanyResult;
}

export function CompanyCard({ company: c }: Props) {
  const [expanded, setExpanded] = useState(false);
  const style = crisisStyle(c.category);

  return (
    <div className="card p-5 animate-fade-in">
      {/* ── Header ──────────────────────────────────────────────── */}
      <div className="flex items-start gap-4 mb-4">
        {/* Rank */}
        <span className="shrink-0 flex h-8 w-8 items-center justify-center rounded-lg bg-brand/10 border border-brand/20 text-xs font-bold text-brand">
          #{c.rank}
        </span>

        {/* Name + ID */}
        <div className="flex-1 min-w-0">
          <h3 className="font-bold text-white leading-tight truncate">{c.name}</h3>
          <p className="text-[10px] text-footer mt-0.5">{c.company_id}</p>
        </div>

        {/* Score badge */}
        <div className={`shrink-0 flex flex-col items-center rounded-lg border px-3 py-1.5 ${style}`}>
          <span className="text-2xl font-extrabold leading-none tabular-nums">{c.score}</span>
          <span className="text-[9px] font-bold tracking-widest uppercase mt-0.5 opacity-80">
            {c.category}
          </span>
        </div>
      </div>

      {/* ── Net income + provider ────────────────────────────────── */}
      <div className="flex items-center gap-3 mb-4 flex-wrap">
        {c.is_profit_hidden ? (
          <span className="pill bg-crisis-strained/10 border border-crisis-strained/20 text-crisis-strained text-[9px]">
            💰 Profit protected
          </span>
        ) : (
          <span className="pill bg-brand/10 border border-brand/20 text-brand text-[9px]">
            💰 {c.last_year_net_income_formatted}
          </span>
        )}
        {c.has_outreach_draft && (
          <span className="pill bg-brand/10 border border-brand/20 text-brand text-[9px]">
            ✉ Outreach draft ready
          </span>
        )}
        {c.provider && (
          <span className="pill bg-surface border border-brand/10 text-footer text-[9px] capitalize">
            LLM: {c.provider}
          </span>
        )}
      </div>

      {/* ── Executive summary ────────────────────────────────────── */}
      {c.executive_summary && (
        <div className="mb-4 rounded-lg border border-brand/10 bg-base/40 px-4 py-3">
          <p className="text-xs text-white/80 leading-relaxed">{c.executive_summary}</p>
        </div>
      )}

      {/* ── Warning signals ──────────────────────────────────────── */}
      {c.top_warning_signals.length > 0 && (
        <div className="mb-4">
          <p className="mb-2 text-[10px] font-bold tracking-widest uppercase text-muted">
            ⚠ Warning Signals
          </p>
          <ul className="space-y-1">
            {c.top_warning_signals.map((sig, i) => (
              <li key={i} className="flex items-start gap-2 text-xs text-white/70">
                <span className="shrink-0 mt-0.5 text-crisis-strained">›</span>
                {sig}
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* ── Outreach draft ───────────────────────────────────────── */}
      {c.outreach_draft && <OutreachDraft draft={c.outreach_draft} />}

      {/* ── Expandable diagnoses ─────────────────────────────────── */}
      <button
        type="button"
        onClick={() => setExpanded(v => !v)}
        className="w-full flex items-center justify-between py-2 text-[10px] font-bold
                   tracking-widest uppercase text-muted hover:text-brand transition-colors"
      >
        <span>Diagnoses</span>
        <span className="text-base leading-none">{expanded ? '−' : '+'}</span>
      </button>

      {expanded && (
        <div className="mt-2 space-y-3 animate-fade-in">
          {DIAGNOSES.map(({ key, label }) => {
            const text = c[key];
            if (!text) return null;
            return (
              <div key={key}>
                <p className="text-[9px] font-bold tracking-widest uppercase text-footer mb-0.5">
                  {label}
                </p>
                <p className="text-xs text-white/70 leading-relaxed">{text}</p>
              </div>
            );
          })}
          {c.data_gaps && (
            <div>
              <p className="text-[9px] font-bold tracking-widest uppercase text-footer mb-0.5">
                Data Gaps
              </p>
              <p className="text-xs text-white/70 leading-relaxed">{c.data_gaps}</p>
            </div>
          )}
          {c.next_review_steps && (
            <div>
              <p className="text-[9px] font-bold tracking-widest uppercase text-footer mb-0.5">
                Next Steps
              </p>
              <p className="text-xs text-white/70 leading-relaxed">{c.next_review_steps}</p>
            </div>
          )}
          {c.ratio_overview && (
            <div>
              <p className="text-[9px] font-bold tracking-widest uppercase text-footer mb-0.5">
                Ratio Overview (t, t-1, t-2)
              </p>
              <pre className="text-[10px] text-white/60 whitespace-pre-wrap font-mono leading-relaxed">
                {c.ratio_overview}
              </pre>
            </div>
          )}
        </div>
      )}

      {/* ── Contact footer ───────────────────────────────────────── */}
      {(c.address_formatted || c.management_names.length > 0 || c.email || c.website) && (
        <div className="mt-4 pt-4 border-t border-brand/10 grid grid-cols-2 gap-x-4 gap-y-1">
          {c.management_names.length > 0 && (
            <ContactRow icon="👤" label={c.management_names.join(', ')} />
          )}
          {c.address_formatted && (
            <ContactRow icon="📍" label={c.address_formatted} />
          )}
          {c.email && (
            <ContactRow
              icon="✉"
              label={c.email}
              href={`mailto:${c.email}`}
            />
          )}
          {c.website && (
            <ContactRow
              icon="🔗"
              label={new URL(c.website.startsWith('http') ? c.website : `https://${c.website}`).hostname}
              href={c.website.startsWith('http') ? c.website : `https://${c.website}`}
            />
          )}
        </div>
      )}
    </div>
  );
}

function OutreachDraft({ draft }: { draft: string }) {
  const [open, setOpen]     = useState(false);
  const [copied, setCopied] = useState(false);

  function handleCopy() {
    navigator.clipboard.writeText(draft).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    });
  }

  return (
    <div className="mb-4 rounded-lg border border-brand/20 bg-brand/5">
      <button
        type="button"
        onClick={() => setOpen(v => !v)}
        className="w-full flex items-center justify-between px-4 py-2.5 text-[10px] font-bold
                   tracking-widest uppercase text-brand hover:text-brand-dark transition-colors"
      >
        <span className="flex items-center gap-2">
          <span>✉</span> Outreach Draft
        </span>
        <span className="text-base leading-none">{open ? '−' : '+'}</span>
      </button>

      {open && (
        <div className="px-4 pb-4 animate-fade-in">
          <pre className="whitespace-pre-wrap font-mono text-[11px] text-white/80 leading-relaxed
                          bg-base/60 rounded-lg border border-brand/10 p-3 max-h-72 overflow-y-auto">
            {draft}
          </pre>
          <button
            type="button"
            onClick={handleCopy}
            className="mt-2 rounded-lg border border-brand/20 px-3 py-1.5 text-[10px] font-semibold
                       text-brand hover:bg-brand/10 transition-colors"
          >
            {copied ? '✓ Copied' : 'Copy to clipboard'}
          </button>
        </div>
      )}
    </div>
  );
}

function ContactRow({
  icon, label, href,
}: {
  icon: string; label: string; href?: string;
}) {
  const content = (
    <span className="flex items-start gap-1.5 text-[10px] text-footer leading-snug">
      <span className="shrink-0">{icon}</span>
      <span className="truncate">{label}</span>
    </span>
  );
  return href ? (
    <a href={href} target="_blank" rel="noopener noreferrer"
       className="hover:text-brand transition-colors">
      {content}
    </a>
  ) : content;
}

/**
 * SelectionActionBar — floating bar shown once the user has selected one or
 * more companies in the Dashboard table. Sends only the selected companies
 * as an instant "curated" report, independent of the scan-level
 * "Bericht per E-Mail nach Abschluss" toggle in ConfigPanel.
 */
import { useState, type FormEvent } from 'react';
import client from '../api/client';
import type { CompanyResult, SendCuratedReportResponse } from '../types/api';

type SendState = 'idle' | 'sending' | 'sent' | 'error';

interface Props {
  companies: CompanyResult[];
  onClear: () => void;
}

export function SelectionActionBar({ companies, onClear }: Props) {
  const [email, setEmail] = useState('');
  const [state, setState] = useState<SendState>('idle');
  const [errorMsg, setErrorMsg] = useState('');

  async function handleSend(e: FormEvent) {
    e.preventDefault();
    const to = email.trim();
    if (!to || companies.length === 0) return;

    setState('sending');
    setErrorMsg('');
    try {
      await client.post<SendCuratedReportResponse>('/api/reports/send-curated', {
        email_to: to,
        language: 'de',
        companies,
      });
      setState('sent');
      setTimeout(() => {
        setState('idle');
        setEmail('');
        onClear();
      }, 1600);
    } catch (err) {
      setState('error');
      const detail =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
      setErrorMsg(detail || 'Versand fehlgeschlagen. Bitte erneut versuchen.');
    }
  }

  return (
    <form
      onSubmit={handleSend}
      className="card fixed bottom-6 left-1/2 -translate-x-1/2 z-50 animate-slide-up
                 flex items-center gap-3 px-4 py-3 shadow-2xl shadow-black/40
                 border-brand/30"
    >
      <span className="pill border border-brand/30 bg-brand/10 text-brand shrink-0">
        {companies.length} ausgewählt
      </span>

      <input
        type="email"
        required
        placeholder="Empfänger-E-Mail"
        value={email}
        onChange={(e) => setEmail(e.target.value)}
        disabled={state === 'sending' || state === 'sent'}
        className="adv-input w-56"
      />

      <button
        type="submit"
        disabled={state === 'sending' || state === 'sent' || !email.trim()}
        className="btn-primary text-xs px-3 py-1.5"
      >
        {state === 'sending' ? 'Sende…' : state === 'sent' ? '✓ Gesendet' : 'Jetzt senden'}
      </button>

      <button
        type="button"
        onClick={onClear}
        disabled={state === 'sending'}
        className="text-[10px] font-semibold text-slate-500 hover:text-slate-300
                   uppercase tracking-widest transition-colors disabled:opacity-40"
      >
        Auswahl aufheben
      </button>

      {state === 'error' && (
        <span className="text-[10px] text-crisis-acute max-w-[14rem] leading-tight">
          {errorMsg}
        </span>
      )}
    </form>
  );
}

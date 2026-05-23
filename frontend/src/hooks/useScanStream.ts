/**
 * useScanStream — manages the full lifecycle of a single scan.
 *
 * Flow:
 *   startScan(config?) → POST /api/scans → EventSource → parse typed SSE events
 *
 * EventSource is used (not Axios) because it handles HTTP chunked streaming.
 * Cookies are sent automatically (same-origin via Vite proxy / Nginx in prod).
 *
 * Event types emitted by scan_runner.py:
 *   step · company_fetched · company_skipped · company_analyzed
 *   email_sent · done · error
 */
import { useCallback, useRef, useState } from 'react';
import client from '../api/client';
import type { ScanCreated, CompanyResult } from '../types/api';

// ── Public types ──────────────────────────────────────────────────────────────

export type ScanStatus = 'idle' | 'starting' | 'running' | 'done' | 'error';
export type ScanStep   = 'init' | 'search' | 'fetch' | 'score' | 'analyze' | 'done';

export interface LogEntry {
  id: number;
  kind: 'step' | 'fetch' | 'skip' | 'email' | 'error' | 'system';
  message: string;
  ts: Date;
}

export interface ScanProgress {
  current: number;
  total: number;
}

// ── Internal helpers ──────────────────────────────────────────────────────────

let _nextId = 0;
function mkLog(kind: LogEntry['kind'], message: string): LogEntry {
  return { id: _nextId++, kind, message, ts: new Date() };
}

function inferStep(eventType: string, message = ''): ScanStep {
  if (eventType === 'done') return 'done';
  if (eventType === 'company_analyzed') return 'analyze';
  if (eventType === 'company_fetched' || eventType === 'company_skipped') return 'fetch';
  const m = message.toLowerCase();
  if (m.includes('crisis score') || m.includes('scoring')) return 'score';
  if (m.includes('llm') || m.includes('analyzing') || m.includes('cascade')) return 'analyze';
  if (m.includes('search') || m.includes('found') || m.includes('page')) return 'search';
  return 'init';
}

// ── Hook ──────────────────────────────────────────────────────────────────────

interface ScanState {
  status: ScanStatus;
  currentStep: ScanStep;
  logs: LogEntry[];
  companies: CompanyResult[];
  progress: ScanProgress | null;
  errorMessage: string | null;
  totalMatches: number;
  currentPage: number;
}

const INITIAL: ScanState = {
  status: 'idle',
  currentStep: 'init',
  logs: [],
  companies: [],
  progress: null,
  errorMessage: null,
  totalMatches: 0,
  currentPage: 1,
};

export function useScanStream() {
  const [state, setState] = useState<ScanState>(INITIAL);
  const esRef             = useRef<EventSource | null>(null);
  const lastConfigRef     = useRef<object>({});

  const closeStream = useCallback(() => {
    esRef.current?.close();
    esRef.current = null;
  }, []);

  const reset = useCallback(() => {
    closeStream();
    setState(INITIAL);
  }, [closeStream]);

  const startScan = useCallback(async (config?: object) => {
    lastConfigRef.current = config ?? {};
    closeStream();
    setState({ ...INITIAL, status: 'starting' });

    // 1. Create scan job
    let scanId: string;
    try {
      const { data } = await client.post<ScanCreated>('/api/scans', config ?? {});
      scanId = data.scan_id;
    } catch {
      setState(prev => ({
        ...prev,
        status: 'error',
        errorMessage: 'Failed to start scan. Check your API configuration.',
        logs: [mkLog('error', 'POST /api/scans failed — is the backend running?')],
      }));
      return;
    }

    setState(prev => ({
      ...prev,
      status: 'running',
      logs: [mkLog('system', `Scan ${scanId} started.`)],
    }));

    // 2. Open SSE stream (cookies sent automatically — same-origin via Vite proxy)
    const es = new EventSource(`/api/scans/${scanId}/stream`, { withCredentials: true });
    esRef.current = es;

    // Generic dispatcher — reads typed SSE events
    const dispatch = (eventType: string, rawData: string) => {
      let data: Record<string, unknown>;
      try { data = JSON.parse(rawData); }
      catch { return; }

      setState(prev => {
        const newStep = inferStep(eventType, data.message as string);
        const currentStep: ScanStep =
          newStep !== 'init' ? newStep : prev.currentStep;

        switch (eventType) {
          case 'step':
            return {
              ...prev,
              currentStep,
              logs: [...prev.logs, mkLog('step', (data.message as string) ?? '')],
            };

          case 'company_fetched': {
            const idx    = data.index as number;
            const total  = data.total as number;
            const cached = data.from_cache ? ' [cache]' : ' [API]';
            return {
              ...prev,
              currentStep: 'fetch',
              progress: { current: idx, total },
              logs: [
                ...prev.logs,
                mkLog('fetch', `[${idx}/${total}] ${data.name as string}${cached}`),
              ],
            };
          }

          case 'company_skipped': {
            const idx   = data.index as number;
            const total = data.total as number;
            return {
              ...prev,
              progress: { current: idx, total },
              logs: [
                ...prev.logs,
                mkLog('skip',
                  `[${idx}/${total}] ${data.name as string} — skipped: ${data.reason as string}`),
              ],
            };
          }

          case 'company_analyzed':
            return {
              ...prev,
              currentStep: 'analyze',
              // append in rank order (backend already sorted by score desc)
              companies: [...prev.companies, data as unknown as CompanyResult],
            };

          case 'email_sent':
            return {
              ...prev,
              logs: [
                ...prev.logs,
                mkLog('email',
                  `Email sent to ${data.recipient as string} (${data.count as number} companies).`),
              ],
            };

          case 'done':
            return {
              ...prev,
              status: 'done',
              currentStep: 'done',
              totalMatches: (data.total_matches as number) ?? prev.totalMatches,
              currentPage:  (data.page         as number) ?? prev.currentPage,
              logs: [
                ...prev.logs,
                mkLog('system',
                  `Scan complete — ${data.total as number} companies analyzed.`),
              ],
            };

          case 'error': {
            const msg = (data.message as string) ?? 'Unknown error';
            return {
              ...prev,
              status: 'error',
              logs: [...prev.logs, mkLog('error', msg)],
              errorMessage: msg,
            };
          }

          default:
            return prev;
        }
      });

      if (eventType === 'done' || eventType === 'error') {
        closeStream();
      }
    };

    const TYPES = [
      'step', 'company_fetched', 'company_skipped',
      'company_analyzed', 'email_sent', 'done', 'error',
    ];
    TYPES.forEach(t =>
      es.addEventListener(t, (e: MessageEvent) => dispatch(t, e.data)),
    );

    es.onerror = () => {
      setState(prev => ({
        ...prev,
        status: 'error',
        errorMessage: 'SSE connection lost.',
        logs: [...prev.logs, mkLog('error', 'Connection to scan stream lost.')],
      }));
      closeStream();
    };
  }, [closeStream]);

  const goToPage = useCallback((page: number) => {
    startScan({ ...lastConfigRef.current, page });
  }, [startScan]);

  return { ...state, startScan, reset, goToPage };
}

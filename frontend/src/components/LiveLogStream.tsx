import { useEffect, useRef } from 'react';
import type { LogEntry, ScanProgress } from '../hooks/useScanStream';

const KIND_STYLE: Record<LogEntry['kind'], string> = {
  step:   'text-white/70',
  fetch:  'text-brand',
  skip:   'text-crisis-strained',
  email:  'text-brand/80',
  error:  'text-crisis-acute',
  system: 'italic text-footer',
};

const KIND_PREFIX: Record<LogEntry['kind'], string> = {
  step:   '›',
  fetch:  '↓',
  skip:   '⚠',
  email:  '✉',
  error:  '✕',
  system: '◈',
};

interface Props {
  logs: LogEntry[];
  progress: ScanProgress | null;
}

export function LiveLogStream({ logs, progress }: Props) {
  const bottomRef = useRef<HTMLDivElement>(null);

  // Auto-scroll to bottom whenever logs grow
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [logs.length]);

  return (
    <div className="rounded-card border border-brand/10 bg-surface overflow-hidden">
      {/* Header bar */}
      <div className="flex items-center justify-between px-4 py-2.5 border-b border-brand/10">
        <div className="flex items-center gap-2">
          <span className="h-2 w-2 rounded-full bg-brand animate-pulse" />
          <span className="text-[10px] font-bold tracking-widest uppercase text-muted">
            Live Log
          </span>
        </div>
        {progress && (
          <div className="flex items-center gap-3">
            <div className="h-1 w-32 rounded-full bg-brand/10 overflow-hidden">
              <div
                className="h-full rounded-full bg-brand transition-all duration-500"
                style={{ width: `${(progress.current / progress.total) * 100}%` }}
              />
            </div>
            <span className="text-[10px] text-muted tabular-nums">
              {progress.current}/{progress.total}
            </span>
          </div>
        )}
      </div>

      {/* Log entries */}
      <div className="h-52 overflow-y-auto px-4 py-3 font-mono text-[11px] leading-relaxed space-y-0.5">
        {logs.length === 0 ? (
          <p className="italic text-footer">Warte auf Ereignisse…</p>
        ) : (
          logs.map(entry => (
            <div key={entry.id} className={`flex gap-2 ${KIND_STYLE[entry.kind]}`}>
              <span className="shrink-0 w-3 text-center opacity-60">
                {KIND_PREFIX[entry.kind]}
              </span>
              <span className="break-all">{entry.message}</span>
            </div>
          ))
        )}
        <div ref={bottomRef} />
      </div>
    </div>
  );
}

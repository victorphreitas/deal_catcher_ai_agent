import type { ScanStatus, ScanStep } from '../hooks/useScanStream';

const STEPS: { id: ScanStep; label: string; icon: string }[] = [
  { id: 'init',    label: 'Initialisierung', icon: '⚙' },
  { id: 'search',  label: 'Suche',           icon: '🔍' },
  { id: 'fetch',   label: 'Daten laden',     icon: '📥' },
  { id: 'score',   label: 'Bewertung',       icon: '📊' },
  { id: 'analyze', label: 'LLM',             icon: '🧠' },
  { id: 'done',    label: 'Abgeschlossen',   icon: '✓'  },
];

const ORDER: ScanStep[] = ['init', 'search', 'fetch', 'score', 'analyze', 'done'];

interface Props {
  currentStep: ScanStep;
  status: ScanStatus;
}

export function StepIndicator({ currentStep, status }: Props) {
  const currentIdx = ORDER.indexOf(currentStep);

  return (
    <div className="mb-6">
      <div className="flex items-center">
        {STEPS.map((step, i) => {
          const stepIdx  = ORDER.indexOf(step.id);
          const isActive = step.id === currentStep && status === 'running';
          const isDone   = stepIdx < currentIdx || status === 'done';
          const isError  = status === 'error' && step.id === currentStep;

          return (
            <div key={step.id} className="flex flex-1 items-center">
              {/* Node */}
              <div className="flex flex-col items-center gap-1 min-w-[52px]">
                <div
                  className={`flex h-8 w-8 items-center justify-center rounded-full border text-xs font-bold transition-all
                    ${isError  ? 'border-crisis-acute bg-crisis-acute/10 text-crisis-acute' :
                      isDone   ? 'border-crisis-stable bg-crisis-stable/10 text-crisis-stable' :
                      isActive ? 'border-brand bg-brand/15 text-brand animate-pulse' :
                                 'border-brand/15 bg-transparent text-footer'}`}
                >
                  {isActive ? (
                    <span className="h-3 w-3 rounded-full bg-brand animate-pulse" />
                  ) : isDone ? (
                    '✓'
                  ) : isError ? (
                    '✕'
                  ) : (
                    step.icon
                  )}
                </div>
                <span
                  className={`text-[9px] font-semibold tracking-wider uppercase whitespace-nowrap
                    ${isError  ? 'text-crisis-acute' :
                      isDone   ? 'text-crisis-stable' :
                      isActive ? 'text-brand' : 'text-footer'}`}
                >
                  {step.label}
                </span>
              </div>

              {/* Connector (all except last) */}
              {i < STEPS.length - 1 && (
                <div
                  className={`flex-1 h-px mx-1 transition-colors
                    ${stepIdx < currentIdx ? 'bg-crisis-stable/40' : 'bg-brand/10'}`}
                />
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

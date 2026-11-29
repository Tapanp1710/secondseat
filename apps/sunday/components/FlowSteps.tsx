'use client';
import { Check } from 'lucide-react';
import { currentStep, FLOW_STEPS, type FlowStep } from '@/lib/flow';

/** Captured → Understood → Proposed → Approved → Applied, from server state only. A slim stepper: done steps are green,
 * the furthest step reached is marked as current, the rest stay neutral. */
export function FlowSteps({ state }: { state: Record<FlowStep, boolean> }) {
  const cur = currentStep(state);
  return (
    <ol className="flex items-center" aria-label="Where this sale is" data-testid="flow-steps">
      {FLOW_STEPS.map((s, i) => {
        const done = state[s.key];
        const here = cur === s.key;
        const nextDone = i < FLOW_STEPS.length - 1 && state[FLOW_STEPS[i + 1].key];
        return (
          <li key={s.key} title={s.hint} aria-current={here ? 'step' : undefined} data-done={done || undefined}
            className="flex min-w-0 flex-1 items-center justify-center sm:justify-start sm:last:flex-none">
            <span className="flex min-w-0 flex-col items-center gap-1 sm:flex-row sm:gap-1.5">
              <span className={`flex h-[18px] w-[18px] shrink-0 items-center justify-center rounded-full border text-[10px] ${done ? 'border-okx/60 bg-okx/15 text-okx' : 'border-white/15 text-fog-600'} ${here ? 'ring-2 ring-okx/20' : ''}`}>
                {done ? <Check size={11} strokeWidth={3} aria-hidden /> : i + 1}
              </span>
              <span className={`truncate text-[10.5px] leading-tight sm:text-xs ${here ? 'font-medium text-fog-100' : done ? 'text-fog-300' : 'text-fog-600'}`}>{s.label}</span>
            </span>
            {i < FLOW_STEPS.length - 1 && <span aria-hidden className={`mx-3 hidden h-px min-w-[6px] flex-1 sm:block ${nextDone ? 'bg-okx/40' : 'bg-white/10'}`} />}
          </li>
        );
      })}
    </ol>
  );
}

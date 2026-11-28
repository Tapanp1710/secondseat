'use client';
import { Check } from 'lucide-react';
import { currentStep, FLOW_STEPS, type FlowStep } from '@/lib/flow';

/** Captured → Understood → Proposed → Approved → Applied, from server state only. */
export function FlowSteps({ state }: { state: Record<FlowStep, boolean> }) {
  const cur = currentStep(state);
  return (
    <ol className="grid grid-cols-5 gap-1" aria-label="Where this sale is" data-testid="flow-steps">
      {FLOW_STEPS.map((s, i) => {
        const done = state[s.key];
        const here = cur === s.key;
        return (
          <li key={s.key} title={s.hint} aria-current={here ? 'step' : undefined} data-done={done || undefined}
            className={`flex flex-col items-center gap-1 rounded-lg px-1 py-2 text-center ${here ? 'bg-ink-800' : ''}`}>
            <span className={`flex h-7 w-7 items-center justify-center rounded-full border text-xs ${done ? 'border-okx bg-okx text-ink-950' : 'border-ink-600 text-fog-500'}`}>
              {done ? <Check size={14} aria-hidden /> : i + 1}
            </span>
            <span className={`text-[11px] leading-tight sm:text-xs ${done ? 'text-fog-100' : 'text-fog-500'}`}>{s.label}</span>
          </li>
        );
      })}
    </ol>
  );
}

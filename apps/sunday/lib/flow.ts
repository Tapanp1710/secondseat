// The counter workflow as the owner sees it: a conversation being captured is not a proposed sale, a proposed sale is not
// an approved one, and only an approved sale is applied to stock and revenue (it has an order). Derived from server state only.
import type { ConversationDetail, Decision } from './api';

export type FlowStep = 'captured' | 'understood' | 'proposed' | 'approved' | 'applied';
export const FLOW_STEPS: { key: FlowStep; label: string; hint: string }[] = [
  { key: 'captured', label: 'Captured', hint: 'Lines of the conversation reached Kaira' },
  { key: 'understood', label: 'Understood', hint: 'Kaira found products, quantities and prices being negotiated' },
  { key: 'proposed', label: 'Proposed', hint: 'A sale is waiting for your decision. Nothing has changed yet' },
  { key: 'approved', label: 'Approved', hint: 'You confirmed the exact terms' },
  { key: 'applied', label: 'Applied', hint: 'Stock and revenue were updated once, as an order' },
];

const OPEN = new Set(['pending', 'deferred', 'needs_clarification']);

export function flowState(conv: Pick<ConversationDetail, 'utterances' | 'transactions' | 'decisions'> | null): Record<FlowStep, boolean> {
  const ds: Decision[] = conv?.decisions ?? [];
  const confirmed = ds.filter((d) => d.status === 'confirmed');
  return {
    captured: (conv?.utterances.length ?? 0) > 0,
    understood: (conv?.transactions.length ?? 0) > 0,
    proposed: ds.some((d) => OPEN.has(d.status)) || confirmed.length > 0,
    approved: confirmed.length > 0,
    applied: confirmed.some((d) => d.applied_order_id !== null && d.applied_order_id !== undefined),
  };
}

/** The furthest step reached, or null before anything was captured. */
export function currentStep(s: Record<FlowStep, boolean>): FlowStep | null {
  let cur: FlowStep | null = null;
  for (const f of FLOW_STEPS) if (s[f.key]) cur = f.key;
  return cur;
}

/** Decisions of one conversation that still need the owner. */
export function openDecisions(conv: Pick<ConversationDetail, 'decisions'> | null): Decision[] {
  return (conv?.decisions ?? []).filter((d) => OPEN.has(d.status));
}

// Organisation-aware example prompts. Saanjh (the default org) keeps its original wording.
import type { Meta } from './api';

export const DEFAULT_ORG = 'saanjh';

export function orgKeyOf(meta: Meta | null | undefined): string {
  return meta?.org?.key ?? DEFAULT_ORG;
}

const ASSISTANT: Record<string, string[]> = {
  saanjh: [
    'What is happening in the business right now?',
    'Which products are likely to run out of stock?',
    'Which supplier is likely to cause delivery problems?',
    'Why did management choose Kaveri Weaves?',
    'Which courier is underperforming?',
    'What is the potential financial impact of a 15% discount?',
  ],
  wovenwhale: [
    'What is happening in the business right now?',
    'Which products generate high sales but poor margins?',
    'Why did management choose the replacement supplier?',
    'Which courier is underperforming?',
    'What are the five biggest business risks?',
    'What happens if marketing spend increases by 20%?',
  ],
};
const ASSISTANT_GENERIC = [
  'What is happening in the business right now?',
  'Which products are driving the most profit?',
  'Which courier is underperforming?',
  'What are the five biggest business risks?',
];

export function assistantSuggestions(org: string): string[] {
  return ASSISTANT[org] ?? ASSISTANT_GENERIC;
}

const SAANJH_DEMO = 'Can we accept a wholesale order of 200 units of the Indigo Slub Linen Shirt for delivery within 10 days?';

const DECISION_EXAMPLES: Record<string, string[]> = {
  saanjh: [
    SAANJH_DEMO,
    'Should we run a 20% discount on all kurtas for the next 14 days?',
    'Should we move production of the Indigo Slub Linen Shirt away from Kaveri Weaves?',
    'Is it safe to promise 3-day delivery on all orders next week?',
    'Should we hire two more people in Customer Experience?',
    'Should we spend Rs 5 lakh on an influencer campaign next month?',
  ],
  wovenwhale: [
    'Should we increase marketing spend by 20% next month?',
    'Should we keep the replacement supplier for our bestseller?',
    'Should we move volume away from the underperforming courier?',
    'Should we run a 15% discount on slow-moving products for 14 days?',
    'Is it safe to promise 3-day delivery on all orders next week?',
    'Should we hire two more people in customer support?',
  ],
};
const DECISION_GENERIC = [
  'Should we run a 15% discount for the next 14 days?',
  'Is it safe to promise 3-day delivery on all orders next week?',
  'Should we hire two more people in customer support?',
];

export function decisionExamples(org: string): string[] {
  return DECISION_EXAMPLES[org] ?? DECISION_GENERIC;
}

export function decisionPlaceholder(org: string): string {
  return org === DEFAULT_ORG ? 'e.g. Can we accept a wholesale order of 200 units…' : `e.g. ${decisionExamples(org)[0]}`;
}

/** The Decision Room proposal used by the home page's guided demo (Saanjh only). */
export function guidedDemoPrompt(org: string): string | null {
  return org === DEFAULT_ORG ? SAANJH_DEMO : null;
}

export function memorySearchPlaceholder(org: string): string {
  if (org === DEFAULT_ORG) return 'e.g. Kaveri, discount, delay';
  return 'e.g. supplier, courier, campaign';
}

'use client';
import { createContext, useContext } from 'react';
import type { Business } from '@/lib/api';

export type BizCtx = { id: string; business: Business; isOwner: boolean };
export const BizContext = createContext<BizCtx | null>(null);
export function useBiz(): BizCtx {
  const c = useContext(BizContext);
  if (!c) throw new Error('useBiz outside business layout');
  return c;
}

export const NAV: Record<'kirana' | 'fashion', { slug: string; label: string }[]> = {
  kirana: [
    { slug: 'dashboard', label: 'Dashboard' },
    { slug: 'ask', label: 'Ask' },
    { slug: 'store', label: 'Store' },
    { slug: 'inventory', label: 'Inventory' },
    { slug: 'orders', label: 'Orders' },
    { slug: 'counter', label: 'Counter' },
    { slug: 'decisions', label: 'Decisions' },
    { slug: 'operations', label: 'Operations' },
    { slug: 'memory', label: 'Memory' },
  ],
  fashion: [
    { slug: 'dashboard', label: 'Dashboard' },
    { slug: 'ask', label: 'Ask' },
    { slug: 'meetings', label: 'Meetings' },
    { slug: 'decisions', label: 'Decisions' },
    { slug: 'operations', label: 'Operations' },
    { slug: 'memory', label: 'Memory' },
    { slug: 'inventory', label: 'Inventory' },
    { slug: 'orders', label: 'Orders' },
  ],
};

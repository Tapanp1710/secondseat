'use client';
import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { counterOrbState, type OrbState } from '@/lib/orbState';

/** The orb's state OUTSIDE the voice workspace: the microphone is never on here, so the only real facts are "decisions
 * are waiting for the owner" (confirmation) or nothing (idle). Read from the server's summary; refreshed every 20 s and
 * when the tab regains focus. Never listening, never success. */
export function useShopOrbState(biz: string): { state: OrbState; pending: number } {
  const [pending, setPending] = useState(0);
  useEffect(() => {
    let live = true;
    const load = () => { api.summary(biz).then((s) => { if (live) setPending(s.pending_decisions ?? 0); }).catch(() => { /* keep last */ }); };
    load();
    const t = window.setInterval(load, 20000);
    const onFocus = () => load();
    window.addEventListener('focus', onFocus);
    return () => { live = false; window.clearInterval(t); window.removeEventListener('focus', onFocus); };
  }, [biz]);
  return { state: counterOrbState({ error: false, capturing: false, processing: false, pendingDecisions: pending }), pending };
}

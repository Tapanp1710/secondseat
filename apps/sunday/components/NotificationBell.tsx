'use client';
import { useCallback, useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { Bell } from 'lucide-react';
import { Badge, Button } from '@/components/ui';
import { apiV2, errorText, type NotificationItem } from '@/lib/api';
import { NOTIFY_POLL_MS, safeLink, severityTone, shouldPoll, unreadBadge, unreadLabel } from '@/lib/sunday';
import { formatDateTime } from '@/lib/format';

export function NotificationBell({ biz, placement = 'down' }: { biz: string; placement?: 'down' | 'up' }) {
  const [items, setItems] = useState<NotificationItem[]>([]);
  const [count, setCount] = useState(0);
  const [open, setOpen] = useState(false);
  const [err, setErr] = useState('');
  const wrap = useRef<HTMLDivElement>(null);
  const btn = useRef<HTMLButtonElement>(null);
  const seq = useRef(0);

  const load = useCallback(async () => {
    const mine = ++seq.current;
    try {
      const r = await apiV2.notifications(biz, true);
      if (mine !== seq.current) return;
      setItems(Array.isArray(r.items) ? r.items : []);
      setCount(typeof r.unread_count === 'number' ? r.unread_count : (r.items ?? []).length);
      setErr('');
    } catch (e) { if (mine === seq.current) setErr(errorText(e)); }
  }, [biz]);

  // Poll every 60 s, only while the tab is visible; refresh once when it becomes visible again.
  useEffect(() => {
    const s = seq;
    void load();
    const tick = () => { if (shouldPoll(document.visibilityState)) void load(); };
    const timer = window.setInterval(tick, NOTIFY_POLL_MS);
    document.addEventListener('visibilitychange', tick);
    return () => { s.current++; window.clearInterval(timer); document.removeEventListener('visibilitychange', tick); };
  }, [load]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') { setOpen(false); btn.current?.focus(); } };
    const onDown = (e: MouseEvent) => { if (wrap.current && !wrap.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener('keydown', onKey);
    document.addEventListener('mousedown', onDown);
    return () => { document.removeEventListener('keydown', onKey); document.removeEventListener('mousedown', onDown); };
  }, [open]);

  async function read(n: NotificationItem) {
    try { await apiV2.markRead(biz, n.id); } catch (e) { setErr(errorText(e)); return; }
    setItems((l) => l.filter((x) => x.id !== n.id)); setCount((c) => Math.max(0, c - 1));
  }
  async function readAll() {
    try { await apiV2.markAllRead(biz); setItems([]); setCount(0); } catch (e) { setErr(errorText(e)); }
  }

  return (
    <div ref={wrap} className="relative">
      <button ref={btn} type="button" aria-label={unreadLabel(count)} aria-haspopup="dialog" aria-expanded={open} aria-controls="notif-panel"
        onClick={() => { setOpen((o) => !o); if (!open) void load(); }}
        className="k-trans relative inline-flex items-center rounded-k-sm p-2 text-fog-300 hover:bg-white/[0.06] hover:text-fog-100">
        <Bell size={16} aria-hidden />
        {count > 0 && <span className="absolute -right-0.5 -top-0.5 min-w-[1.1rem] rounded-full bg-amberx px-1 text-center text-[10px] font-medium text-ink-950" aria-hidden>{unreadBadge(count)}</span>}
      </button>
      {open && (
        <div id="notif-panel" role="dialog" aria-label="Notifications" className={`k-pop k-enter absolute z-40 w-[min(21rem,calc(100vw-2rem))] p-3 ${placement === 'up' ? 'bottom-full left-0 mb-2' : 'right-0 top-full mt-2'}`}>
          <div className="mb-2 flex items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-fog-100">Notifications</h2>
            <Button variant="ghost" className="!px-2 !py-1 text-xs" disabled={!items.length} onClick={() => void readAll()}>Mark all read</Button>
          </div>
          <div aria-live="polite" className="max-h-80 overflow-y-auto">
            {err && <p role="alert" className="text-xs text-redx">{err}</p>}
            {!err && items.length === 0 && <p className="py-4 text-center text-sm text-fog-500">You are all caught up.</p>}
            <ul className="k-rows">
              {items.map((n) => {
                const href = safeLink(n.link, biz);
                return (
                  <li key={n.id} className="px-1 py-2.5 text-sm">
                    <div className="mb-1 flex items-center gap-2"><Badge tone={severityTone(n.severity)}>{n.severity}</Badge><span className="text-xs text-fog-500">{formatDateTime(n.created_at)}</span></div>
                    <p className="text-fog-100">{n.title}</p>
                    {n.body && <p className="mt-0.5 break-words text-xs text-fog-500">{n.body}</p>}
                    <div className="mt-1 flex gap-3 text-xs">
                      {href && <Link href={href} onClick={() => { void read(n); setOpen(false); }} className="text-glow-soft hover:underline">Open</Link>}
                      <button type="button" onClick={() => void read(n)} className="text-fog-300 hover:underline">Mark read</button>
                    </div>
                  </li>
                );
              })}
            </ul>
          </div>
        </div>
      )}
    </div>
  );
}

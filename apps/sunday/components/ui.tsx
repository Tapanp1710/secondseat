'use client';
import { useCallback, useEffect, useRef, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import { ApiError, errorText } from '@/lib/api';

// Kaira UI primitives on the glass design system (app/globals.css, docs/hackathon/ui-review/DESIGN_SYSTEM.md).
// Rules: one glass level per area (a Card is glass; things inside it use `inset` or plain rows, never another glass
// Card); colour carries meaning only (amber = waiting for the owner, green = done/verified, red = error, azure = action
// or live); numbers use tabular figures.

export function Skeleton({ className = '' }: { className?: string }) { return <div className={`skeleton ${className}`} aria-hidden />; }

export function SkeletonList({ rows = 4 }: { rows?: number }) {
  return (
    <div className="space-y-2.5" role="status" aria-label="Loading">
      {Array.from({ length: rows }).map((_, i) => <Skeleton key={i} className="h-12 w-full" />)}
    </div>
  );
}

export function Empty({ title, hint, children }: { title: string; hint?: string; children?: React.ReactNode }) {
  return (
    <div className="k-inset px-6 py-10 text-center">
      <p className="text-sm font-medium text-fog-200">{title}</p>
      {hint && <p className="mx-auto mt-1 max-w-md text-sm text-fog-500">{hint}</p>}
      {children && <div className="mt-4 flex justify-center">{children}</div>}
    </div>
  );
}

export function ErrorBox({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-k border border-redx/30 bg-redx/[0.08] px-4 py-3 text-sm text-redx">
      <span className="min-w-0">{message}</span>
      {onRetry && (
        <button onClick={onRetry} className="k-trans inline-flex items-center gap-1.5 rounded-k-sm border border-redx/35 px-3 py-1.5 hover:bg-redx/10">
          <RefreshCw size={14} aria-hidden /> Retry
        </button>
      )}
    </div>
  );
}

type Tone = 'slate' | 'amber' | 'red' | 'green' | 'blue';
const TONES: Record<Tone, string> = {
  slate: 'border-white/10 bg-white/[0.04] text-fog-300',
  amber: 'border-amberx/30 bg-amberx/10 text-amberx',
  red: 'border-redx/30 bg-redx/10 text-redx',
  green: 'border-okx/30 bg-okx/10 text-okx',
  blue: 'border-glow/30 bg-glow/10 text-glow-soft',
};
/** A small status label. Use sparingly: one per item, for state only (not decoration). */
export function Badge({ tone = 'slate', children, title }: { tone?: Tone; children: React.ReactNode; title?: string }) {
  return <span title={title} className={`inline-flex items-center whitespace-nowrap rounded-md border px-1.5 py-px text-2xs font-medium ${TONES[tone]}`}>{children}</span>;
}

export function Button({ variant = 'default', className = '', ...p }: React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: 'default' | 'primary' | 'danger' | 'ghost' }) {
  const v = {
    default: 'border border-white/10 bg-white/[0.04] text-fog-100 hover:border-white/20 hover:bg-white/[0.08]',
    primary: 'bg-glow font-medium text-ink-950 shadow-[inset_0_1px_0_rgba(255,255,255,0.35),0_6px_18px_-8px_rgba(130,167,255,0.7)] hover:bg-glow-soft',
    danger: 'border border-redx/35 text-redx hover:bg-redx/10',
    ghost: 'text-fog-300 hover:bg-white/[0.05] hover:text-fog-100',
  }[variant];
  return <button type="button" {...p} className={`k-trans inline-flex min-h-[36px] items-center justify-center gap-1.5 rounded-k-sm px-3.5 py-1.5 text-sm disabled:cursor-not-allowed disabled:opacity-45 ${v} ${className}`} />;
}

export const inputCls = 'k-trans w-full rounded-k-sm border border-white/10 bg-black/25 px-3 py-2 text-sm text-fog-100 placeholder:text-fog-600 hover:border-white/15 focus:border-glow/60 focus:outline-none focus:ring-2 focus:ring-glow/20';

export function Field({ label, children, hint }: { label: string; children: React.ReactNode; hint?: string }) {
  return (
    <label className="block text-sm">
      <span className="mb-1.5 block text-xs font-medium text-fog-300">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-xs text-fog-500">{hint}</span>}
    </label>
  );
}

/** Surface. `panel` (default) = the workspace glass; `float` = a raised control area (the voice stage); `inset` = a flat
 * sub-area inside another surface; `plain` = no surface (layout only). */
export function Card({ children, className = '', variant = 'panel' }: { children: React.ReactNode; className?: string; variant?: 'panel' | 'float' | 'inset' | 'plain' }) {
  const v = { panel: 'k-panel p-5', float: 'k-float p-6', inset: 'k-inset p-4', plain: '' }[variant];
  return <section className={`${v} ${className}`}>{children}</section>;
}

/** Section heading inside a page or a Card: a quiet title with optional meta text and actions on the right. */
export function Section({ title, meta, actions, children, className = '' }: { title: string; meta?: React.ReactNode; actions?: React.ReactNode; children?: React.ReactNode; className?: string }) {
  return (
    <div className={className}>
      <div className="mb-3 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <h2 className="text-sm font-semibold text-fog-200">{title}{meta && <span className="ml-2 font-normal text-fog-500">{meta}</span>}</h2>
        {actions}
      </div>
      {children}
    </div>
  );
}

/** A single figure with its label; tabular numbers. `tone` colours only the value and only for meaning. */
export function Stat({ label, value, hint, tone }: { label: string; value: React.ReactNode; hint?: React.ReactNode; tone?: 'amber' | 'green' | 'red' }) {
  const t = tone === 'amber' ? 'text-amberx' : tone === 'green' ? 'text-okx' : tone === 'red' ? 'text-redx' : 'text-fog-100';
  return (
    <div className="min-w-0">
      <p className="k-label">{label}</p>
      <p className={`k-num mt-1 text-2xl font-semibold tracking-tight ${t}`}>{value}</p>
      {hint && <p className="mt-0.5 text-xs text-fog-500">{hint}</p>}
    </div>
  );
}

/** Figures in one row divided by hairlines (instead of a separate card per figure). */
export function StatRow({ children, className = '' }: { children: React.ReactNode; className?: string }) {
  // two-up until there is room for four figures side by side (with the sidebar, that is the lg breakpoint)
  return <div className={`grid grid-cols-2 gap-x-6 gap-y-5 lg:grid-cols-4 lg:gap-0 lg:divide-x lg:divide-white/[0.07] [&>*]:lg:px-5 [&>*:first-child]:lg:pl-0 ${className}`}>{children}</div>;
}

export function PageTitle({ title, sub, actions }: { title: string; sub?: string; actions?: React.ReactNode }) {
  return (
    <div className="mb-7 flex flex-wrap items-end justify-between gap-3">
      <div className="min-w-0">
        <h1 className="text-[1.6rem] font-semibold leading-tight tracking-[-0.015em] text-fog-100">{title}</h1>
        {sub && <p className="mt-1.5 max-w-2xl text-sm leading-relaxed text-fog-500">{sub}</p>}
      </div>
      {actions}
    </div>
  );
}

/** Generic loader with retry. Skips setState after unmount. */
export function useAsync<T>(fn: () => Promise<T>, deps: unknown[]) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ApiError | Error | null>(null);
  const [loading, setLoading] = useState(true);
  const seq = useRef(0);
  const fnRef = useRef(fn);
  fnRef.current = fn;
  const reload = useCallback(async (quiet = false) => {
    const mine = ++seq.current;
    if (!quiet) setLoading(true);
    try {
      const r = await fnRef.current();
      if (mine === seq.current) { setData(r); setError(null); }
    } catch (e) {
      if (mine === seq.current) setError(e as Error);
    } finally {
      if (mine === seq.current) setLoading(false);
    }
  }, []);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { void reload(); return () => { seq.current++; }; }, deps);
  return { data, error, loading, reload, setData, message: error ? errorText(error) : '' };
}

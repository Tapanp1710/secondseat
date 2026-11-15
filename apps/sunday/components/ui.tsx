'use client';
import { useCallback, useEffect, useRef, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import { ApiError, errorText } from '@/lib/api';

export function Skeleton({ className = '' }: { className?: string }) { return <div className={`skeleton ${className}`} aria-hidden />; }

export function SkeletonList({ rows = 4 }: { rows?: number }) {
  return (
    <div className="space-y-3" role="status" aria-label="Loading">
      {Array.from({ length: rows }).map((_, i) => <Skeleton key={i} className="h-14 w-full" />)}
    </div>
  );
}

export function Empty({ title, hint, children }: { title: string; hint?: string; children?: React.ReactNode }) {
  return (
    <div className="rounded-xl border border-ink-700 border-dashed px-6 py-10 text-center">
      <p className="text-fog-100">{title}</p>
      {hint && <p className="mt-1 text-sm text-fog-500">{hint}</p>}
      {children && <div className="mt-4 flex justify-center">{children}</div>}
    </div>
  );
}

export function ErrorBox({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-redx/40 bg-redx/10 px-4 py-3 text-sm text-redx">
      <span>{message}</span>
      {onRetry && (
        <button onClick={onRetry} className="inline-flex items-center gap-1.5 rounded-lg border border-redx/40 px-3 py-1.5 hover:bg-redx/10">
          <RefreshCw size={14} aria-hidden /> Retry
        </button>
      )}
    </div>
  );
}

type Tone = 'slate' | 'amber' | 'red' | 'green' | 'blue';
const TONES: Record<Tone, string> = {
  slate: 'bg-ink-700 text-fog-300',
  amber: 'bg-amberx/15 text-amberx',
  red: 'bg-redx/15 text-redx',
  green: 'bg-okx/15 text-okx',
  blue: 'bg-glow/15 text-glow-soft',
};
export function Badge({ tone = 'slate', children, title }: { tone?: Tone; children: React.ReactNode; title?: string }) {
  return <span title={title} className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium ${TONES[tone]}`}>{children}</span>;
}

export function Button({ variant = 'default', className = '', ...p }: React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: 'default' | 'primary' | 'danger' | 'ghost' }) {
  const v = {
    default: 'border border-ink-600 bg-ink-800 hover:bg-ink-700 text-fog-100',
    primary: 'bg-glow text-ink-950 hover:bg-glow-soft font-medium',
    danger: 'border border-redx/50 text-redx hover:bg-redx/10',
    ghost: 'text-fog-300 hover:text-fog-100 hover:bg-ink-800',
  }[variant];
  return <button type="button" {...p} className={`inline-flex items-center justify-center gap-1.5 rounded-lg px-3 py-2 text-sm transition-colors disabled:cursor-not-allowed disabled:opacity-50 ${v} ${className}`} />;
}

export const inputCls = 'w-full rounded-lg border border-ink-600 bg-ink-900 px-3 py-2 text-sm text-fog-100 placeholder:text-fog-600';

export function Field({ label, children, hint }: { label: string; children: React.ReactNode; hint?: string }) {
  return (
    <label className="block text-sm">
      <span className="mb-1 block text-fog-300">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-xs text-fog-500">{hint}</span>}
    </label>
  );
}

export function Card({ children, className = '' }: { children: React.ReactNode; className?: string }) {
  return <section className={`rounded-xl border border-ink-700 bg-ink-850 p-4 ${className}`}>{children}</section>;
}

export function PageTitle({ title, sub, actions }: { title: string; sub?: string; actions?: React.ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-xl font-medium text-fog-100">{title}</h1>
        {sub && <p className="mt-1 text-sm text-fog-500">{sub}</p>}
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

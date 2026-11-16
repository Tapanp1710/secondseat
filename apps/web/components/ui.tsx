'use client';
import { useEffect, useRef } from 'react';
import { AlertTriangle, Inbox, Loader2, X } from 'lucide-react';
import type { Evidence, Severity } from '@/lib/api';
import type { AsyncState } from '@/lib/hooks';
import { toText } from '@/lib/format';

export const COLORS = {
  indigo: '#4f46e5',
  slate: '#94a3b8',
  emerald: '#059669',
  amber: '#d97706',
  red: '#dc2626',
  grid: '#e2e8f0',
};

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: string; actions?: React.ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-xl font-semibold tracking-tight text-slate-900">{title}</h1>
        {subtitle && <p className="mt-0.5 text-sm text-slate-500">{subtitle}</p>}
      </div>
      {actions}
    </div>
  );
}

export function Card({ title, actions, children, className = '', testId }: { title?: string; actions?: React.ReactNode; children: React.ReactNode; className?: string; testId?: string }) {
  return (
    <section className={`card min-w-0 ${className}`} data-testid={testId}>
      {(title || actions) && (
        <header className="flex items-center justify-between gap-2 border-b border-slate-100 px-4 py-3">
          {title && <h2 className="text-sm font-semibold text-slate-800">{title}</h2>}
          {actions}
        </header>
      )}
      <div className="p-4">{children}</div>
    </section>
  );
}

export function Loading({ label = 'Loading…' }: { label?: string }) {
  return (
    <div role="status" className="flex items-center gap-2 py-8 text-sm text-slate-500" data-testid="loading">
      <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> {label}
    </div>
  );
}

export function ErrorBox({ error, onRetry }: { error: { message: string; status?: number }; onRetry?: () => void }) {
  return (
    <div role="alert" className="flex items-start gap-3 rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-800" data-testid="error">
      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
      <div className="flex-1">
        <p className="font-medium">Something went wrong{error.status ? ` (${error.status})` : ''}</p>
        <p className="mt-0.5 break-words">{error.message}</p>
      </div>
      {onRetry && <button className="btn-secondary !py-1" onClick={onRetry}>Retry</button>}
    </div>
  );
}

export function Empty({ children = 'Nothing to show.' }: { children?: React.ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-2 py-8 text-sm text-slate-500" data-testid="empty">
      <Inbox className="h-5 w-5" aria-hidden /> {children}
    </div>
  );
}

/** Renders loading / error / data for an async state. */
export function Async<T>({ state, children, isEmpty }: { state: AsyncState<T>; children: (d: T) => React.ReactNode; isEmpty?: (d: T) => boolean }) {
  if (state.loading && !state.data) return <Loading />;
  if (state.error && !state.data) return <ErrorBox error={state.error} onRetry={state.reload} />;
  if (!state.data) return null;
  // A failed refresh keeps the last data on screen but says it could not be updated, instead of silently showing stale data.
  const stale = state.error ? <div className="mb-3"><ErrorBox error={state.error} onRetry={state.reload} /></div> : null;
  if (isEmpty?.(state.data)) return <>{stale}<Empty /></>;
  return <>{stale}{children(state.data)}</>;
}

const sevStyles: Record<Severity, string> = {
  high: 'bg-red-50 text-red-700 ring-red-200',
  medium: 'bg-amber-50 text-amber-800 ring-amber-200',
  low: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
};
export function Badge({ children, tone = 'slate' }: { children: React.ReactNode; tone?: 'slate' | 'red' | 'amber' | 'emerald' | 'indigo' }) {
  const t = {
    slate: 'bg-slate-100 text-slate-700 ring-slate-200',
    red: sevStyles.high, amber: sevStyles.medium, emerald: sevStyles.low,
    indigo: 'bg-indigo-50 text-indigo-700 ring-indigo-200',
  }[tone];
  return <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset ${t}`}>{children}</span>;
}
export function SeverityBadge({ severity }: { severity: Severity }) {
  const tone = severity === 'high' ? 'red' : severity === 'medium' ? 'amber' : 'emerald';
  return <Badge tone={tone}>{severity}</Badge>;
}

export function EvidenceChips({ evidence }: { evidence?: Evidence[] | Evidence | null }) {
  const list = !evidence ? [] : Array.isArray(evidence) ? evidence : [evidence];
  if (!list.length) return null;
  return (
    <ul className="mt-1.5 flex flex-wrap gap-1.5" aria-label="Evidence" data-testid="evidence">
      {list.map((e, i) => (
        <li
          key={i}
          title={[`table: ${e.table}`, e.id !== undefined ? `id: ${e.id}` : '', e.query ? `query: ${e.query}` : ''].filter(Boolean).join('\n')}
          className="inline-flex max-w-full items-center gap-1 rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 text-[11px] text-slate-600"
        >
          <span className="font-mono text-slate-400">{e.table}</span>
          <span className="truncate">{e.label}</span>
          {e.value !== undefined && <span className="font-semibold text-slate-800">{String(e.value)}</span>}
        </li>
      ))}
    </ul>
  );
}

export function Drawer({ open, onClose, title, children, wide }: { open: boolean; onClose: () => void; title: string; children: React.ReactNode; wide?: boolean }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    document.addEventListener('keydown', onKey);
    ref.current?.focus();
    return () => document.removeEventListener('keydown', onKey);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      <div className="absolute inset-0 bg-slate-900/40" onClick={onClose} aria-hidden />
      <div
        ref={ref} tabIndex={-1} role="dialog" aria-modal="true" aria-label={title} data-testid="drawer"
        className={`relative flex h-full w-full ${wide ? 'max-w-3xl' : 'max-w-xl'} flex-col overflow-y-auto bg-white shadow-xl`}
      >
        <header className="sticky top-0 z-10 flex items-center justify-between gap-3 border-b border-slate-200 bg-white px-4 py-3">
          <h2 className="truncate text-base font-semibold">{title}</h2>
          <button className="rounded p-1 text-slate-500 hover:bg-slate-100" onClick={onClose} aria-label="Close panel"><X className="h-5 w-5" /></button>
        </header>
        <div className="space-y-4 p-4">{children}</div>
      </div>
    </div>
  );
}

export function Tabs<T extends string>({ tabs, value, onChange, label }: { tabs: { id: T; label: string }[]; value: T; onChange: (t: T) => void; label: string }) {
  return (
    <div role="tablist" aria-label={label} className="mb-4 flex gap-1 overflow-x-auto border-b border-slate-200">
      {tabs.map((t) => (
        <button
          key={t.id} role="tab" aria-selected={value === t.id} id={`tab-${t.id}`}
          onClick={() => onChange(t.id)}
          className={`-mb-px whitespace-nowrap border-b-2 px-3 py-2 text-sm font-medium ${value === t.id ? 'border-indigo-600 text-indigo-700' : 'border-transparent text-slate-500 hover:text-slate-800'}`}
        >
          {t.label}
        </button>
      ))}
    </div>
  );
}

export function TableWrap({ children }: { children: React.ReactNode }) {
  return <div className="overflow-x-auto"><table className="min-w-full divide-y divide-slate-100">{children}</table></div>;
}

export function Disclaimer({ children }: { children: React.ReactNode }) {
  return <p className="rounded-md border border-slate-200 bg-slate-50 p-3 text-xs text-slate-600" data-testid="disclaimer">{children}</p>;
}

export function Select({ label, value, onChange, options, id }: { label: string; value: string; onChange: (v: string) => void; options: { value: string; label: string }[]; id?: string }) {
  const sid = id ?? `sel-${label.replace(/\s+/g, '-').toLowerCase()}`;
  return (
    <div>
      <label htmlFor={sid} className="label">{label}</label>
      <select id={sid} className="input" value={value} onChange={(e) => onChange(e.target.value)}>
        {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
      </select>
    </div>
  );
}

export function DaysSelector({ value, onChange }: { value: number; onChange: (n: number) => void }) {
  return (
    <div role="group" aria-label="Time window" className="inline-flex overflow-hidden rounded-md border border-slate-300">
      {[30, 60, 90, 180].map((d) => (
        <button
          key={d} aria-pressed={value === d} onClick={() => onChange(d)}
          className={`px-3 py-1.5 text-sm ${value === d ? 'bg-indigo-600 text-white' : 'bg-white text-slate-700 hover:bg-slate-50'}`}
        >
          {d}d
        </button>
      ))}
    </div>
  );
}

export function KeyValues({ data, skip = [] }: { data: Record<string, unknown>; skip?: string[] }) {
  const entries = Object.entries(data).filter(([k, v]) => !skip.includes(k) && v !== null && v !== undefined && v !== '');
  return (
    <dl className="grid grid-cols-1 gap-x-4 gap-y-1.5 text-sm sm:grid-cols-2">
      {entries.map(([k, v]) => (
        <div key={k} className="min-w-0">
          <dt className="text-xs text-slate-500">{k.replace(/_/g, ' ')}</dt>
          <dd className="break-words text-slate-800">{toText(v)}</dd>
        </div>
      ))}
    </dl>
  );
}

export function Pager({ offset, limit, total, onChange }: { offset: number; limit: number; total: number; onChange: (o: number) => void }) {
  const from = total === 0 ? 0 : offset + 1;
  const to = Math.min(offset + limit, total);
  return (
    <div className="mt-3 flex items-center justify-between text-sm text-slate-600">
      <span data-testid="pager-range">{from}–{to} of {total}</span>
      <div className="flex gap-2">
        <button className="btn-secondary" disabled={offset === 0} onClick={() => onChange(Math.max(0, offset - limit))}>Previous</button>
        <button className="btn-secondary" disabled={offset + limit >= total} onClick={() => onChange(offset + limit)}>Next</button>
      </div>
    </div>
  );
}

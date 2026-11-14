'use client';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useState } from 'react';
import { ArrowDown, ArrowDownRight, ArrowUp, ArrowUpRight, Database, Info } from 'lucide-react';
import { Badge, Empty } from './ui';
import { flagLabel, formatDelta, NOT_RECORDED, sortRows, sourceLabel, type SortDir } from '@/lib/business';

export const BIZ_TABS = [
  { href: '/business', label: 'Overview' },
  { href: '/business/products', label: 'Products' },
  { href: '/business/customers', label: 'Customers' },
  { href: '/business/marketing', label: 'Marketing' },
  { href: '/business/logistics', label: 'Logistics' },
  { href: '/business/decisions', label: 'Decisions' },
  { href: '/business/incidents', label: 'Incidents' },
];

/** Section navigation for the Business pages (links, so each view has its own URL). */
export function BizNav() {
  const pathname = usePathname();
  const isActive = (href: string) => (href === '/business' ? pathname === '/business' : pathname.startsWith(href));
  return (
    <nav aria-label="Business sections" className="mb-4 flex gap-1 overflow-x-auto border-b border-slate-200" data-testid="biz-nav">
      {BIZ_TABS.map((t) => (
        <Link key={t.href} href={t.href} aria-current={isActive(t.href) ? 'page' : undefined}
          className={`-mb-px whitespace-nowrap border-b-2 px-3 py-2 text-sm font-medium ${isActive(t.href) ? 'border-indigo-600 text-indigo-700' : 'border-transparent text-slate-500 hover:text-slate-800'}`}>
          {t.label}
        </Link>
      ))}
    </nav>
  );
}

/** Shown in place of a figure the organisation does not record. */
export function NotRecorded({ sources, compact }: { sources?: string[]; compact?: boolean }) {
  const list = (sources ?? []).map(sourceLabel);
  return (
    <span className={`block text-slate-500 ${compact ? 'text-xs' : 'text-sm'}`} data-testid="not-recorded">
      {NOT_RECORDED}
      {list.length > 0 && <span className="block text-[11px] text-slate-400">source: {list.join(', ')}</span>}
    </span>
  );
}

/** Lists the source tables a page's numbers come from. */
export function SourceTables({ sources, label = 'Source tables' }: { sources?: string[] | Record<string, string[]> | null; label?: string }) {
  if (!sources) return null;
  const entries: [string | null, string[]][] = Array.isArray(sources) ? [[null, sources]] : Object.entries(sources);
  if (!entries.length) return null;
  return (
    <div className="mt-5 rounded-md border border-slate-200 bg-white p-3 text-xs text-slate-600" data-testid="source-tables" aria-label={label}>
      <p className="mb-1.5 flex items-center gap-1.5 font-semibold text-slate-700"><Database className="h-3.5 w-3.5" aria-hidden /> {label}</p>
      <ul className="flex flex-wrap gap-x-4 gap-y-1">
        {entries.map(([k, list]) => (
          <li key={k ?? 'all'} className="min-w-0">
            {k && <span className="text-slate-500">{k.replace(/_/g, ' ')}: </span>}
            {list.map((t, i) => <span key={t}><code className="font-mono text-slate-700">{sourceLabel(t)}</code>{i < list.length - 1 ? ', ' : ''}</span>)}
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Explains which sources are missing for this organisation (never zero-filled). */
export function MissingSources({ missing, notes }: { missing?: string[]; notes?: string[] }) {
  if (!missing?.length && !notes?.length) return null;
  return (
    <div role="note" className="mb-4 flex gap-2 rounded-md border border-slate-200 bg-slate-50 p-3 text-xs text-slate-700" data-testid="missing-sources">
      <Info className="mt-0.5 h-4 w-4 shrink-0 text-slate-500" aria-hidden />
      <div className="min-w-0">
        {missing && missing.length > 0 && (
          <p><span className="font-semibold">Not recorded for this organisation:</span> {missing.map(sourceLabel).join(', ')}. Figures that depend on them are shown as unavailable, not as zero.</p>
        )}
        {notes?.map((n) => <p key={n} className="mt-1">{n}</p>)}
      </div>
    </div>
  );
}

/** KPI tile; `value` null renders the not-recorded state. */
export function BizKpi({ id, label, value, delta, deltaUnit = '%', sub, missing, invert }: {
  id: string; label: string; value: string | null; delta?: number | null; deltaUnit?: '%' | 'pts'; sub?: string; missing?: string[];
  /** When true, a rise is bad (e.g. refunds, CAC). */ invert?: boolean;
}) {
  const d = formatDelta(delta, deltaUnit);
  const good = delta != null && (invert ? delta < 0 : delta > 0);
  return (
    <div className="card min-w-0 p-3" data-testid={`biz-kpi-${id}`}>
      <p className="text-xs font-medium text-slate-500">{label}</p>
      {value == null ? <div className="mt-1"><NotRecorded sources={missing} compact /></div> : (
        <>
          <p className="mt-0.5 break-words text-lg font-semibold tracking-tight">{value}</p>
          {d ? (
            <p className={`inline-flex items-center gap-0.5 text-xs font-medium ${delta === 0 ? 'text-slate-500' : good ? 'text-emerald-700' : 'text-red-700'}`}>
              {delta != null && delta > 0 ? <ArrowUpRight className="h-3.5 w-3.5" aria-hidden /> : delta != null && delta < 0 ? <ArrowDownRight className="h-3.5 w-3.5" aria-hidden /> : null}
              {d} <span className="font-normal text-slate-400">vs prior period</span>
            </p>
          ) : sub ? <p className="text-xs text-slate-400">{sub}</p> : null}
        </>
      )}
    </div>
  );
}

const FLAG_TONE: Record<string, 'red' | 'amber' | 'emerald' | 'indigo' | 'slate'> = {
  bestseller: 'emerald', slow_mover: 'amber', high_return: 'red', low_margin_high_sales: 'amber', seasonal_end: 'slate',
  roas_below_1_5: 'red', high_traffic_low_conversion: 'amber', rising_cac: 'amber', underperforming: 'red',
};

export function FlagBadges({ flags, rules }: { flags: string[]; rules?: Record<string, string> }) {
  if (!flags.length) return <span className="text-xs text-slate-400">—</span>;
  return (
    <span className="flex flex-wrap gap-1">
      {flags.map((f) => <span key={f} title={rules?.[f]}><Badge tone={FLAG_TONE[f] ?? 'slate'}>{flagLabel(f)}</Badge></span>)}
    </span>
  );
}

export function FlagRules({ rules }: { rules?: Record<string, string> }) {
  if (!rules || !Object.keys(rules).length) return null;
  return (
    <details className="mt-3 text-xs text-slate-600">
      <summary className="cursor-pointer font-medium">How flags are assigned</summary>
      <dl className="mt-1 space-y-1">
        {Object.entries(rules).map(([k, v]) => <div key={k}><dt className="inline font-semibold">{flagLabel(k)}: </dt><dd className="inline">{v}</dd></div>)}
      </dl>
    </details>
  );
}

export type Column<T> = {
  key: keyof T & string; label: string; numeric?: boolean; sortable?: boolean;
  render?: (row: T) => React.ReactNode; className?: string;
};

/** Accessible sortable table; scrolls horizontally inside its card on narrow screens. */
export function SortableTable<T>({ rows, columns, rowKey, initialSort, initialDir = 'desc', caption, testId }: {
  rows: T[]; columns: Column<T>[]; rowKey: (r: T) => string | number; initialSort?: keyof T & string; initialDir?: SortDir;
  caption?: string; testId?: string;
}) {
  const [sort, setSort] = useState<(keyof T & string) | undefined>(initialSort);
  const [dir, setDir] = useState<SortDir>(initialDir);
  if (!rows.length) return <Empty />;
  const sorted = sort ? sortRows(rows, sort, dir) : rows;
  function toggle(k: keyof T & string, numeric?: boolean) {
    if (sort === k) setDir(dir === 'asc' ? 'desc' : 'asc');
    else { setSort(k); setDir(numeric ? 'desc' : 'asc'); }
  }
  return (
    <div className="overflow-x-auto" data-testid={testId}>
      <table className="min-w-full divide-y divide-slate-100">
        {caption && <caption className="sr-only">{caption}</caption>}
        <thead>
          <tr>
            {columns.map((c) => {
              const active = sort === c.key;
              const aria = active ? (dir === 'asc' ? 'ascending' : 'descending') : 'none';
              return (
                <th key={c.key} className={`th whitespace-nowrap ${c.numeric ? 'text-right' : ''}`} aria-sort={c.sortable === false ? undefined : aria} scope="col">
                  {c.sortable === false ? c.label : (
                    <button type="button" onClick={() => toggle(c.key, c.numeric)} className={`inline-flex items-center gap-0.5 uppercase hover:text-slate-800 ${active ? 'text-indigo-700' : ''}`}>
                      {c.label}
                      {active && (dir === 'asc' ? <ArrowUp className="h-3 w-3" aria-hidden /> : <ArrowDown className="h-3 w-3" aria-hidden />)}
                    </button>
                  )}
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {sorted.map((r) => (
            <tr key={rowKey(r)}>
              {columns.map((c) => (
                <td key={c.key} className={`td ${c.numeric ? 'whitespace-nowrap text-right tabular-nums' : ''} ${c.className ?? ''}`}>
                  {c.render ? c.render(r) : (r[c.key] == null ? '—' : String(r[c.key]))}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function DaysPicker({ value, onChange, options }: { value: number; onChange: (n: number) => void; options: number[] }) {
  return (
    <div role="group" aria-label="Time window" className="inline-flex overflow-hidden rounded-md border border-slate-300">
      {options.map((d) => (
        <button key={d} aria-pressed={value === d} onClick={() => onChange(d)}
          className={`px-3 py-1.5 text-sm ${value === d ? 'bg-indigo-600 text-white' : 'bg-white text-slate-700 hover:bg-slate-50'}`}>
          {d}d
        </button>
      ))}
    </div>
  );
}

'use client';
import { useState } from 'react';
import { EvidenceChips } from '@/components/EvidenceChips';
import { Card, ErrorBox, Skeleton, useAsync } from '@/components/ui';
import { apiV2 } from '@/lib/api';
import { barHeights, normalizeAnalytics, rowFacts, rowLabel, valueKey, type NormSection } from '@/lib/sunday';

const TREND = new Set(['sales_trend', 'demand_patterns']);

function Spark({ rows, title }: { rows: NormSection['rows']; title: string }) {
  const vk = valueKey(rows);
  if (!vk) return null;
  const hs = barHeights(rows.map((r) => r[vk]));
  return (
    <div className="flex h-20 items-end gap-0.5" role="img" aria-label={`${title}: ${rows.map((r) => `${rowLabel(r)} ${String(r[vk])}`).join(', ')}`}>
      {hs.map((h, i) => <div key={i} className="min-w-[2px] flex-1 rounded-t bg-glow/80" style={{ height: `${h}%` }} title={`${rowLabel(rows[i])}: ${String(rows[i][vk])}`} />)}
    </div>
  );
}

function Section({ s }: { s: NormSection }) {
  return (
    <div className="min-w-0 rounded-lg bg-ink-900 p-3">
      <h3 className="mb-2 text-sm text-fog-300">{s.title}</h3>
      {s.lines.length > 0 && <ul className="mb-2 list-inside list-disc space-y-1 text-sm">{s.lines.map((l, i) => <li key={i}>{l}</li>)}</ul>}
      {s.facts.length > 0 && <dl className="mb-2 grid grid-cols-2 gap-x-3 text-sm">{s.facts.map(([k, v]) => <div key={k} className="contents"><dt className="text-fog-500">{k}</dt><dd className="text-right text-fog-100">{v}</dd></div>)}</dl>}
      {s.rows.length > 0 && TREND.has(s.key) && <Spark rows={s.rows} title={s.title} />}
      {s.rows.length > 0 && (
        <ul className="divide-y divide-ink-700">
          {(s.key === 'sales_trend' ? s.rows.slice(-8).reverse() : s.rows.slice(0, 8)).map((r, i) => {
            const facts = rowFacts(r).slice(0, 4);
            return (
              <li key={i} className="flex flex-wrap justify-between gap-x-3 py-1.5 text-sm">
                <span className="text-fog-100">{rowLabel(r) || `Item ${i + 1}`}</span>
                <span className="text-xs text-fog-500">{facts.map(([k, v]) => `${k} ${v}`).join(' · ')}</span>
              </li>
            );
          })}
        </ul>
      )}
      {s.evidence.length > 0 && <div className="mt-2"><EvidenceChips items={s.evidence} /></div>}
      {s.rule && <p className="mt-2 text-xs text-fog-600">Rule: {s.rule}</p>}
    </div>
  );
}

export function AnalyticsPanel({ biz }: { biz: string }) {
  const [days, setDays] = useState<7 | 14 | 30>(14);
  const q = useAsync(() => apiV2.analytics(biz, days), [biz, days]);
  const a = q.data ? normalizeAnalytics(q.data) : null;
  return (
    <section aria-labelledby="an-h" className="mt-6 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="an-h" className="text-base text-fog-100">Analytics</h2>
        <div role="group" aria-label="Time window" className="flex gap-1">
          {([7, 14, 30] as const).map((d) => (
            <button key={d} type="button" aria-pressed={days === d} onClick={() => setDays(d)}
              className={`rounded-lg px-3 py-1.5 text-xs ${days === d ? 'bg-ink-700 text-fog-100' : 'text-fog-500 hover:bg-ink-800'}`}>{d} days</button>
          ))}
        </div>
      </div>
      <div aria-live="polite" aria-busy={q.loading}>
        {q.loading && <Skeleton className="h-24" />}
        {q.error && <ErrorBox message={q.message} onRetry={() => void q.reload()} />}
        {a && (
          <Card className="space-y-4">
            {a.dataLabel === 'synthetic_demo' && <p className="rounded-lg border border-amberx/40 bg-amberx/10 px-3 py-2 text-sm text-amberx" data-testid="analytics-label">Illustrative: synthetic demo data</p>}
            {a.sections.length === 0 ? <p className="text-sm text-fog-500">No analytics available for this window yet.</p> : (
              <div className="grid gap-3 md:grid-cols-2 [&>*]:min-w-0">{a.sections.map((s) => <Section key={s.key} s={s} />)}</div>
            )}
          </Card>
        )}
      </div>
    </section>
  );
}

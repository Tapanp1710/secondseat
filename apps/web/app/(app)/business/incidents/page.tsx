'use client';
import { useState } from 'react';
import { api, type BizIncidents } from '@/lib/api';
import { useAsync } from '@/lib/hooks';
import { Async, Badge, Card, EvidenceChips, Select } from '@/components/ui';
import { MissingSources, SourceTables } from '@/components/business';
import { formatDateTime, formatNum, titleCase, toText } from '@/lib/format';

const sevTone = (s: string) => (s === 'high' || s === 'critical' ? 'red' : s === 'medium' ? 'amber' : 'slate') as 'red' | 'amber' | 'slate';
const statusTone = (s: string) => (s === 'open' ? 'red' : s === 'mitigated' ? 'amber' : 'emerald') as 'red' | 'amber' | 'emerald';

function Body({ d, filtered }: { d: BizIncidents; filtered: boolean }) {
  if (!d.items.length && !filtered) {
    return (
      <>
        <MissingSources missing={['incidents']} />
        <SourceTables sources={d.sources ?? ['incidents']} />
      </>
    );
  }
  const byStatus = d.counts.reduce<Record<string, number>>((a, c) => { a[c.status] = (a[c.status] ?? 0) + c.n; return a; }, {});
  return (
    <div className="space-y-5">
      <p className="flex flex-wrap gap-2 text-xs text-slate-600">
        {Object.entries(byStatus).map(([s, n]) => <Badge key={s} tone={statusTone(s)}>{titleCase(s)}: {formatNum(n)}</Badge>)}
      </p>
      <Card title={`Incidents (${d.count})`} testId="biz-incidents">
        {d.items.length ? (
          <ul className="divide-y divide-slate-100">
            {d.items.map((i) => (
              <li key={i.id} className="py-3 text-sm">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge tone={sevTone(i.severity)}>{i.severity}</Badge>
                  <Badge tone={statusTone(i.status)}>{i.status}</Badge>
                  <span className="font-medium">{i.title}</span>
                </div>
                <p className="mt-0.5 text-xs text-slate-500">
                  {titleCase(i.kind)} · opened {formatDateTime(i.opened_at)}{i.resolved_at ? ` · resolved ${formatDateTime(i.resolved_at)}` : ''}
                  {i.duration_hours != null ? ` · ${formatNum(i.duration_hours)} h` : ''}{i.department ? ` · ${i.department}` : ''}{i.owner ? ` · owner ${i.owner}` : ''}
                </p>
                {i.description && <p className="mt-1 text-slate-700">{i.description}</p>}
                {(i.root_cause || i.impact) && (
                  <dl className="mt-1 grid gap-x-4 gap-y-0.5 text-xs text-slate-600 sm:grid-cols-2">
                    {i.root_cause && <div><dt className="inline font-semibold">Root cause: </dt><dd className="inline">{i.root_cause}</dd></div>}
                    {i.impact && <div><dt className="inline font-semibold">Impact: </dt><dd className="inline">{toText(i.impact)}</dd></div>}
                  </dl>
                )}
              </li>
            ))}
          </ul>
        ) : <p className="text-sm text-slate-500">No incidents with this status.</p>}
        <EvidenceChips evidence={d.evidence} />
      </Card>
      <SourceTables sources={d.sources ?? ['incidents', 'employees']} />
    </div>
  );
}

export default function IncidentsPage() {
  const [status, setStatus] = useState('');
  const state = useAsync(() => api.business.incidents((status || undefined) as 'open' | 'mitigated' | 'resolved' | undefined), [status]);
  return (
    <>
      <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
        <h2 className="text-base font-semibold">Incidents</h2>
        <div className="w-44"><Select label="Status" value={status} onChange={setStatus}
          options={[{ value: '', label: 'All' }, { value: 'open', label: 'Open' }, { value: 'mitigated', label: 'Mitigated' }, { value: 'resolved', label: 'Resolved' }]} /></div>
      </div>
      <Async state={state}>{(d) => <Body d={d} filtered={!!status} />}</Async>
    </>
  );
}

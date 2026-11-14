'use client';
import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import type { MemoryItem } from '@/lib/api';
import { useAsync, useDebounced } from '@/lib/hooks';
import { Async, Badge, Card, Pager, PageHeader, Select, TableWrap, Tabs } from '@/components/ui';
import { AddNoteForm, MemoryDrawer, MemoryList } from '@/components/MemoryList';
import { formatDate, titleCase, toText } from '@/lib/format';
import { useAuth } from '@/components/AuthProvider';
import { memorySearchPlaceholder, orgKeyOf } from '@/lib/orgPrompts';

type Tab = 'timeline' | 'commitments' | 'decisions';
const LIMIT = 50;

function Timeline() {
  const { meta } = useAuth();
  const [q, setQ] = useState('');
  const [kind, setKind] = useState('');
  const [department, setDepartment] = useState('');
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [offset, setOffset] = useState(0);
  const [eps, setEps] = useState('');
  const [stale, setStale] = useState(false);
  const [sel, setSel] = useState<MemoryItem | null>(null);
  const [conflicts, setConflicts] = useState<{ id: string; title: string }[]>([]);
  const dq = useDebounced(q);
  const dd = useDebounced(department);
  useEffect(() => setOffset(0), [dq, kind, dd, from, to, eps, stale]);
  const state = useAsync(() => api.memory({ q: dq, kind, department: dd, from, to, limit: LIMIT, offset, epistemic_status: eps,
                                            include_stale: stale ? 'true' : undefined }), [dq, kind, dd, from, to, offset, eps, stale]);

  return (
    <div className="space-y-4">
      <AddNoteForm onCreated={(m, c) => { setConflicts(c); state.reload(); setSel(m); }} />
      {conflicts.length > 0 && (
        <div role="status" className="rounded-md border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900" data-testid="note-conflicts">
          <p className="font-medium">Related memory about the same entities — check it does not contradict the new note:</p>
          <ul className="mt-1 list-disc pl-5">{conflicts.map((c) => <li key={c.id}>{c.title}</li>)}</ul>
          <button className="mt-1 text-xs underline" onClick={() => setConflicts([])}>Dismiss</button>
        </div>
      )}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <div className="lg:col-span-2">
          <label htmlFor="mem-q" className="label">Search memory</label>
          <input id="mem-q" type="search" className="input" placeholder={memorySearchPlaceholder(orgKeyOf(meta))} value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <Select label="Kind" value={kind} onChange={setKind} options={[{ value: '', label: 'All kinds' }, ...['decision', 'meeting', 'commitment', 'event', 'note'].map((k) => ({ value: k, label: k === 'note' ? 'Notes (contributed)' : titleCase(k) }))]} />
        <div>
          <label htmlFor="mem-dept" className="label">Department</label>
          <input id="mem-dept" className="input" placeholder="Any" value={department} onChange={(e) => setDepartment(e.target.value)} />
        </div>
        <div className="grid grid-cols-2 gap-2">
          <div><label htmlFor="mem-from" className="label">From</label><input id="mem-from" type="date" className="input" value={from} onChange={(e) => setFrom(e.target.value)} /></div>
          <div><label htmlFor="mem-to" className="label">To</label><input id="mem-to" type="date" className="input" value={to} onChange={(e) => setTo(e.target.value)} /></div>
        </div>
      </div>
      <div className="flex flex-wrap items-end gap-4">
        <div className="w-56"><Select label="Basis" value={eps} onChange={setEps} options={[{ value: '', label: 'Any basis' },
          { value: 'observed', label: 'Observed (records)' }, { value: 'stated', label: 'Stated' }, { value: 'inferred', label: 'Inferred' },
          { value: 'unverified', label: 'Unverified' }]} /></div>
        <label className="flex items-center gap-2 pb-2 text-sm text-slate-600">
          <input type="checkbox" checked={stale} onChange={(e) => setStale(e.target.checked)} /> Include expired notes
        </label>
      </div>
      <Async state={state} isEmpty={(d) => d.items.length === 0}>
        {(d) => (
          <Card>
            <MemoryList items={d.items} onSelect={setSel} />
            <Pager offset={offset} limit={LIMIT} total={d.total} onChange={setOffset} />
          </Card>
        )}
      </Async>
      <MemoryDrawer item={sel} onClose={() => setSel(null)} onSelect={setSel} />
    </div>
  );
}

function Commitments() {
  const [status, setStatus] = useState('');
  const state = useAsync(() => api.commitments(status || undefined), [status]);
  return (
    <div className="space-y-4">
      <div className="max-w-xs"><Select label="Status" value={status} onChange={setStatus} options={[{ value: '', label: 'All' }, { value: 'open', label: 'Open' }, { value: 'done', label: 'Done' }, { value: 'missed', label: 'Missed' }]} /></div>
      <Async state={state} isEmpty={(d) => d.items.length === 0}>
        {(d) => (
          <Card>
            <TableWrap>
              <thead><tr><th className="th">Commitment</th><th className="th">Owner</th><th className="th">Made</th><th className="th">Due</th><th className="th">Status</th></tr></thead>
              <tbody className="divide-y divide-slate-100">
                {d.items.map((c) => {
                  const overdue = c.status === 'open' && c.overdue_days > 0;
                  return (
                    <tr key={c.id} className={overdue ? 'bg-red-50/60' : ''} data-testid="commitment-row">
                      <td className="td min-w-64"><p>{c.description}</p><p className="text-xs text-slate-400">{c.department}</p></td>
                      <td className="td whitespace-nowrap">{c.owner.name}<span className="block text-xs text-slate-400">{c.owner.title}</span></td>
                      <td className="td whitespace-nowrap">{formatDate(c.made_at)}</td>
                      <td className="td whitespace-nowrap">{formatDate(c.due_on)}</td>
                      <td className="td whitespace-nowrap">
                        <Badge tone={c.status === 'done' ? 'emerald' : c.status === 'missed' ? 'red' : overdue ? 'red' : 'amber'}>{c.status}</Badge>
                        {overdue && <span className="ml-1.5 text-xs font-medium text-red-700">{c.overdue_days}d overdue</span>}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </TableWrap>
          </Card>
        )}
      </Async>
    </div>
  );
}

function Decisions() {
  const state = useAsync(() => api.decisions(), []);
  return (
    <Async state={state} isEmpty={(d) => d.items.length === 0}>
      {(d) => (
        <ul className="space-y-3">
          {d.items.map((x) => (
            <li key={x.id} className="card p-4 text-sm" data-testid="decision-item">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-medium">{x.title}</span>
                <Badge tone={x.outcome_status === 'achieved' || x.outcome_status === 'success' ? 'emerald' : x.outcome_status ? 'amber' : 'slate'}>{x.outcome_status ? titleCase(x.outcome_status) : 'Outcome pending'}</Badge>
              </div>
              <p className="text-xs text-slate-500">{formatDate(x.decided_at)} · {x.department} · {x.owner.name}, {x.owner.title}</p>
              <p className="mt-2 text-slate-700">{x.rationale}</p>
              <dl className="mt-2 grid gap-2 sm:grid-cols-3">
                <div><dt className="text-xs text-slate-500">Alternatives</dt><dd>{toText(x.alternatives) || '—'}</dd></div>
                <div><dt className="text-xs text-slate-500">Expected outcome</dt><dd>{x.expected_outcome ?? '—'}</dd></div>
                <div><dt className="text-xs text-slate-500">Actual outcome</dt><dd>{x.actual_outcome ?? '—'}</dd></div>
              </dl>
            </li>
          ))}
        </ul>
      )}
    </Async>
  );
}

export default function MemoryPage() {
  const [tab, setTab] = useState<Tab>('timeline');
  return (
    <>
      <PageHeader title="Organisational memory" subtitle="Decisions, meetings, commitments and events the organisation has recorded" />
      <Tabs label="Memory sections" value={tab} onChange={setTab} tabs={[{ id: 'timeline', label: 'Timeline' }, { id: 'commitments', label: 'Commitments' }, { id: 'decisions', label: 'Decisions' }]} />
      {tab === 'timeline' && <Timeline />}
      {tab === 'commitments' && <Commitments />}
      {tab === 'decisions' && <Decisions />}
    </>
  );
}

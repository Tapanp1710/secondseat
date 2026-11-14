'use client';
import { useState } from 'react';
import { api } from '@/lib/api';
import { useAsync } from '@/lib/hooks';
import { useAuth } from '@/components/AuthProvider';
import { Async, Card, PageHeader, TableWrap } from '@/components/ui';
import { formatDateTime, toText } from '@/lib/format';

function GenericTable({ rows }: { rows: Record<string, unknown>[] }) {
  const cols = [...new Set(rows.flatMap((r) => Object.keys(r)))];
  return (
    <TableWrap>
      <thead><tr>{cols.map((c) => <th key={c} className="th">{c.replace(/_/g, ' ')}</th>)}</tr></thead>
      <tbody className="divide-y divide-slate-100">
        {rows.map((r, i) => (
          <tr key={i}>
            {cols.map((c) => {
              const v = r[c];
              const isTime = typeof v === 'string' && /^\d{4}-\d{2}-\d{2}T/.test(v);
              return <td key={c} className="td max-w-xs truncate whitespace-nowrap" title={toText(v)}>{isTime ? formatDateTime(v) : toText(v) || '—'}</td>;
            })}
          </tr>
        ))}
      </tbody>
    </TableWrap>
  );
}

export default function AdminPage() {
  const { user } = useAuth();
  const isExec = user?.role === 'executive';
  const audit = useAsync(() => api.adminAudit(100), [], isExec);
  const tools = useAsync(() => api.adminToolCalls(100), [], isExec);
  const [q, setQ] = useState('');
  const match = (r: Record<string, unknown>) => !q.trim() || Object.values(r).some((v) => toText(v).toLowerCase().includes(q.trim().toLowerCase()));
  if (!isExec) {
    return (<><PageHeader title="Admin" /><p role="alert" className="rounded-md border border-slate-200 bg-white p-4 text-sm">Admin pages are restricted to executives.</p></>);
  }
  return (
    <>
      <PageHeader title="Admin" subtitle="Audit events and assistant tool-call trace (latest 100)" />
      <div className="space-y-5">
        <div className="max-w-sm"><label htmlFor="audit-filter" className="label">Filter (actor, action, target, tool…)</label>
          <input id="audit-filter" className="input" value={q} onChange={(e) => setQ(e.target.value)} placeholder="e.g. decision_review or asha" /></div>
        <Card title="Audit events" testId="audit"><Async state={audit} isEmpty={(d) => d.items.filter(match).length === 0}>{(d) => <GenericTable rows={d.items.filter(match)} />}</Async></Card>
        <Card title="Tool calls" testId="tool-calls"><Async state={tools} isEmpty={(d) => d.items.filter(match).length === 0}>{(d) => <GenericTable rows={d.items.filter(match)} />}</Async></Card>
      </div>
    </>
  );
}

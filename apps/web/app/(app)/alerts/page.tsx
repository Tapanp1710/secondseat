'use client';
import { useState } from 'react';
import { BellRing, RefreshCw } from 'lucide-react';
import { api, type AlertItem } from '@/lib/api';
import { useAsync } from '@/lib/hooks';
import { atLeast } from '@/lib/roles';
import { useAuth } from '@/components/AuthProvider';
import { Async, Badge, Card, Drawer, ErrorBox, EvidenceChips, PageHeader, Select, SeverityBadge } from '@/components/ui';
import { formatDate, formatDateTime, titleCase } from '@/lib/format';

const DOMAINS = ['inventory', 'supplier', 'demand', 'fulfilment', 'financial', 'commitments', 'support', 'forecast'];

function StatusBadge({ a }: { a: AlertItem }) {
  const tone = a.status === 'open' ? 'red' : a.status === 'acknowledged' ? 'amber' : 'emerald';
  return <Badge tone={tone}>{a.status}</Badge>;
}

function AlertDrawer({ id, onClose, onChanged }: { id: string | null; onClose: () => void; onChanged: () => void }) {
  const { user } = useAuth();
  const state = useAsync(() => api.alert(id!), [id], !!id);
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<Error | null>(null);

  async function act(action: 'acknowledge' | 'resolve' | 'reopen' | 'note') {
    if (!id) return;
    setBusy(true); setErr(null);
    try {
      await api.alertAction(id, action, note.trim() || undefined);
      setNote(''); state.reload(); onChanged();
    } catch (e) { setErr(e as Error); } finally { setBusy(false); }
  }

  return (
    <Drawer open={!!id} onClose={onClose} title={state.data?.title ?? 'Alert'} wide>
      <Async state={state}>
        {(a) => (
          <div className="space-y-4 text-sm" data-testid="alert-detail">
            <div className="flex flex-wrap items-center gap-2">
              <SeverityBadge severity={a.severity} /><StatusBadge a={a} />
              <Badge tone={a.basis === 'forecast' ? 'indigo' : 'slate'}>{a.basis === 'forecast' ? 'Forecast (not yet observed)' : 'Observed'}</Badge>
              <Badge>{titleCase(a.domain)}</Badge>
              {a.needs_escalation && <Badge tone="red">Unacknowledged &gt; 24 h</Badge>}
              {a.stale && <Badge tone="amber">Data older than current as-of</Badge>}
            </div>
            <p className="text-slate-700">{a.description}</p>
            <dl className="grid gap-3 sm:grid-cols-2">
              <div><dt className="text-xs font-semibold uppercase text-slate-500">Potential impact</dt><dd>{a.impact ?? '—'}</dd></div>
              <div><dt className="text-xs font-semibold uppercase text-slate-500">Recommended response</dt><dd>{a.recommended_response ?? '—'}</dd></div>
              <div><dt className="text-xs font-semibold uppercase text-slate-500">Confidence</dt><dd>{a.confidence ?? '—'}</dd></div>
              <div><dt className="text-xs font-semibold uppercase text-slate-500">Detected</dt>
                <dd>{formatDateTime(a.first_detected_at)} · seen {a.occurrences}× · data as of {formatDate(a.data_as_of)}</dd></div>
            </dl>
            <div><h3 className="text-xs font-semibold uppercase text-slate-500">Evidence</h3><EvidenceChips evidence={a.evidence} /></div>

            {atLeast(user?.role, 'analyst') && (
              <div className="space-y-2 rounded-md border border-slate-200 p-3">
                <label htmlFor="alert-note" className="label">Note (optional for status changes)</label>
                <textarea id="alert-note" className="input min-h-16" maxLength={2000} value={note} onChange={(e) => setNote(e.target.value)} />
                <div className="flex flex-wrap gap-2">
                  {a.status === 'open' && <button className="btn-primary" disabled={busy} onClick={() => act('acknowledge')}>Acknowledge</button>}
                  {a.status !== 'resolved' && atLeast(user?.role, 'manager') && <button className="btn-secondary" disabled={busy} onClick={() => act('resolve')}>Resolve</button>}
                  {a.status === 'resolved' && atLeast(user?.role, 'manager') && <button className="btn-secondary" disabled={busy} onClick={() => act('reopen')}>Reopen</button>}
                  <button className="btn-secondary" disabled={busy || !note.trim()} onClick={() => act('note')}>Add note</button>
                </div>
                {!atLeast(user?.role, 'manager') && <p className="text-xs text-slate-500">Resolving an alert requires the manager role.</p>}
                {err && <ErrorBox error={err} />}
              </div>
            )}

            <div>
              <h3 className="mb-1 text-xs font-semibold uppercase text-slate-500">History</h3>
              <ol className="space-y-1.5 border-l border-slate-200 pl-3" data-testid="alert-history">
                {(a.history ?? []).map((h, i) => (
                  <li key={i} className="text-xs">
                    <span className="font-medium text-slate-800">{titleCase(h.action)}</span>
                    <span className="text-slate-500"> · {h.actor} · {formatDateTime(h.at)}</span>
                    {h.note && <p className="text-slate-600">{h.note}</p>}
                  </li>
                ))}
              </ol>
            </div>
          </div>
        )}
      </Async>
    </Drawer>
  );
}

export default function AlertsPage() {
  const { user } = useAuth();
  const [status, setStatus] = useState('active');
  const [sev, setSev] = useState('medium');
  const [domain, setDomain] = useState('');
  const [sel, setSel] = useState<string | null>(null);
  const [scanning, setScanning] = useState(false);
  const [scanErr, setScanErr] = useState<Error | null>(null);
  const state = useAsync(() => api.alerts({ status, min_severity: sev, domain }), [status, sev, domain]);

  async function rescan() {
    if (scanning) return;
    setScanning(true); setScanErr(null);
    try { await api.scanAlerts(); state.reload(); }
    catch (e) { setScanErr(e instanceof Error ? e : new Error('Re-scan failed.')); }
    finally { setScanning(false); }
  }

  return (
    <>
      <PageHeader
        title="Early warnings"
        subtitle="Deduplicated signals from operations, memory and the forecast ledger. Observed anomalies are not causes."
        actions={atLeast(user?.role, 'manager') ? (
          <button className="btn-secondary" onClick={rescan} disabled={scanning}><RefreshCw className={`h-4 w-4 ${scanning ? 'animate-spin' : ''}`} aria-hidden /> Re-scan</button>
        ) : undefined}
      />
      {scanErr && <div className="mb-4"><ErrorBox error={scanErr} onRetry={() => void rescan()} /></div>}
      <div className="mb-4 grid gap-3 sm:grid-cols-3">
        <Select label="Status" value={status} onChange={setStatus} options={[
          { value: 'active', label: 'Active (open + acknowledged)' }, { value: 'open', label: 'Open' },
          { value: 'acknowledged', label: 'Acknowledged' }, { value: 'resolved', label: 'Resolved' }, { value: 'all', label: 'All' }]} />
        <Select label="Minimum severity" value={sev} onChange={setSev} options={[
          { value: 'high', label: 'High only' }, { value: 'medium', label: 'Medium and above' }, { value: 'low', label: 'All severities' }]} />
        <Select label="Domain" value={domain} onChange={setDomain} options={[{ value: '', label: 'All domains' }, ...DOMAINS.map((d) => ({ value: d, label: titleCase(d) }))]} />
      </div>
      <Async state={state} isEmpty={(d) => d.items.length === 0}>
        {(d) => (
          <Card title={`${d.items.length} alerts · data as of ${formatDate(d.as_of)}`}>
            <ul className="divide-y divide-slate-100" data-testid="alert-list">
              {d.items.map((a) => (
                <li key={a.id} className="flex items-start gap-3 py-3">
                  <BellRing className={`mt-0.5 h-4 w-4 shrink-0 ${a.severity === 'high' ? 'text-red-600' : a.severity === 'medium' ? 'text-amber-600' : 'text-emerald-600'}`} aria-hidden />
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2 text-xs">
                      <SeverityBadge severity={a.severity} /><StatusBadge a={a} />
                      <span className="text-slate-500">{titleCase(a.domain)}{a.basis === 'forecast' ? ' · forecast' : ''}</span>
                      {a.needs_escalation && <Badge tone="red">Needs escalation</Badge>}
                    </div>
                    <button className="mt-1 text-left text-sm font-medium text-indigo-700 hover:underline" onClick={() => setSel(a.id)}>{a.title}</button>
                    <p className="line-clamp-2 text-sm text-slate-600">{a.description}</p>
                  </div>
                </li>
              ))}
            </ul>
          </Card>
        )}
      </Async>
      <AlertDrawer id={sel} onClose={() => setSel(null)} onChanged={state.reload} />
    </>
  );
}

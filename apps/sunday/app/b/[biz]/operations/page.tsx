'use client';
import { useCallback, useEffect, useRef, useState } from 'react';
import { useBiz } from '@/components/BizContext';
import { EvidenceChips } from '@/components/EvidenceChips';
import { Badge, Button, Card, Empty, ErrorBox, Field, PageTitle, SkeletonList, inputCls, useAsync } from '@/components/ui';
import { apiV2, errorText, newKey, type AlertSettings, type OperationDetail, type OperationItem } from '@/lib/api';
import { ALERT_DECIMAL, ALERT_EDITABLE, ALERT_RANGES, alertLabel, validateAlertSettings } from '@/lib/alertSettings';
import { formatDateTime } from '@/lib/format';
import {
  OP_STATUSES, canCancelOperation, canDecideOperation, createKeyStore, isDraftKind, operationActorText, operationKindLabel, operationStatusInfo, resultVerified,
} from '@/lib/sunday';

function Json({ v }: { v: unknown }) {
  return <pre className="max-h-64 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-ink-900 p-3 text-xs text-fog-300">{JSON.stringify(v, null, 2)}</pre>;
}

function OperationCard({ op, biz, isOwner, keys, onChanged }: { op: OperationItem; biz: string; isOwner: boolean; keys: ReturnType<typeof createKeyStore>; onChanged: () => void }) {
  const [open, setOpen] = useState(false);
  const [detail, setDetail] = useState<OperationDetail | null>(null);
  const [busy, setBusy] = useState('');
  const [err, setErr] = useState('');
  // reject and cancel are not undoable: they ask once more, inline, before anything is sent
  const [confirming, setConfirming] = useState<'reject' | 'cancel' | null>(null);
  const st = operationStatusInfo(op.status);
  const draft = isDraftKind(op.kind);
  const verified = typeof (op as { verified?: unknown }).verified === 'boolean' ? (op as { verified?: boolean }).verified! : resultVerified(op.result);

  async function toggle() {
    const next = !open; setOpen(next);
    if (next && !detail) { try { setDetail(await apiV2.operation(biz, op.id)); } catch (e) { setErr(errorText(e)); } }
  }
  async function act(name: string, fn: () => Promise<unknown>, intent?: string) {
    setBusy(name); setErr('');
    try { await fn(); if (intent) keys.release(intent); setDetail(null); setOpen(false); setConfirming(null); onChanged(); }
    catch (e) { setErr(errorText(e)); if (intent && (e as { status?: number }).status === 409) { keys.release(intent); onChanged(); } }
    finally { setBusy(''); }
  }
  const intent = `approve:${op.id}:${op.version}:${op.payload_hash}`;

  return (
    <li className="rounded-xl border border-ink-700 bg-ink-850 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="min-w-0">
          <p className="break-words text-fog-100">{op.title}</p>
          <p className="text-xs text-fog-500">{operationKindLabel(op.kind)} · created {formatDateTime(op.created_at)}{op.due_at ? ` · due ${formatDateTime(op.due_at)}` : ''}</p>
        </div>
        <span className="flex flex-wrap items-center gap-2">
          {draft && <Badge tone="amber">Draft, not sent</Badge>}
          <Badge tone={st.tone} title={st.hint}>{st.label}</Badge>
        </span>
      </div>
      {op.rationale && <p className="mt-2 text-sm text-fog-300">{op.rationale}</p>}
      <div className="mt-2"><EvidenceChips items={op.evidence ?? []} /></div>
      {(op.status === 'executed' || op.status === 'failed' || op.result != null) && op.result != null && (
        <div className="mt-2">
          <p className="mb-1 text-xs text-fog-500">Execution result {verified === null ? '' : verified ? '(verified)' : '(not verified)'}</p>
          {verified !== null && <Badge tone={verified ? 'green' : 'amber'}>{verified ? 'Verified' : 'Not verified'}</Badge>}
          <Json v={op.result} />
        </div>
      )}
      <div className="mt-3 flex flex-wrap gap-2">
        <Button variant="ghost" aria-expanded={open} onClick={() => void toggle()}>{open ? 'Hide terms' : 'View exact terms'}</Button>
        {isOwner && canDecideOperation(op.status) && (
          <>
            <Button variant="primary" disabled={!!busy} onClick={() => void act('approve', () => apiV2.approveOperation(biz, op, keys.keyFor(intent)), intent)}>{busy === 'approve' ? 'Approving…' : 'Approve these terms'}</Button>
            <Button variant="danger" disabled={!!busy || !!confirming} onClick={() => setConfirming('reject')}>Reject</Button>
          </>
        )}
        {isOwner && canCancelOperation(op.status) && !canDecideOperation(op.status) && <Button variant="danger" disabled={!!busy || !!confirming} onClick={() => setConfirming('cancel')}>Cancel</Button>}
      </div>
      {confirming && (
        <div className="mt-3 flex flex-wrap items-center gap-2 rounded-lg border border-redx/40 bg-redx/5 p-3 text-sm" role="group" aria-label={confirming === 'reject' ? 'Confirm reject' : 'Confirm cancel'}>
          <span>{confirming === 'reject' ? 'Reject this proposal? It cannot be approved afterwards.' : 'Cancel this? It will not run.'}</span>
          <Button variant="danger" disabled={!!busy} onClick={() => {
            const k = keys.keyFor(confirming + ':' + op.id); // one key per intent, reused if the request is retried
            void act(confirming, () => (confirming === 'reject' ? apiV2.rejectOperation(biz, op.id, k) : apiV2.cancelOperation(biz, op.id, k)), confirming + ':' + op.id);
          }}>{busy ? 'Working…' : confirming === 'reject' ? 'Yes, reject' : 'Yes, cancel'}</Button>
          <Button variant="ghost" disabled={!!busy} onClick={() => setConfirming(null)}>Keep it</Button>
        </div>
      )}
      {err && <p role="alert" className="mt-2 text-xs text-redx">{err}</p>}
      {open && (
        <div className="mt-3 space-y-3 border-t border-ink-700 pt-3">
          {draft && <p className="text-xs text-amberx">Draft: nothing is sent to anyone. Approving only saves this draft.</p>}
          <div><h4 className="mb-1 text-xs text-fog-500">Payload being approved</h4><Json v={op.payload ?? {}} /></div>
          {detail?.events?.length ? (
            <div><h4 className="mb-1 text-xs text-fog-500">History</h4>
              <ol className="space-y-1 text-xs text-fog-300">{detail.events.map((e, i) => <li key={i}>{formatDateTime(e.at ?? e.created_at ?? '')}: {e.event}{operationActorText(e) ? ` by ${operationActorText(e)}` : ''}</li>)}</ol></div>
          ) : null}
        </div>
      )}
    </li>
  );
}


function AlertSettingsCard({ biz }: { biz: string }) {
  const q = useAsync(() => apiV2.alertSettings(biz), [biz]);
  // the boxes hold what the person typed (so "1.5" can be typed); numbers are parsed and validated on save
  const [vals, setVals] = useState<Record<string, string>>({});
  const [msg, setMsg] = useState('');
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);
  const fromServer = (d: unknown) => {
    if (!d || typeof d !== 'object') return;
    const o = (d as { settings?: unknown }).settings;
    const s = (o && typeof o === 'object' ? o : d) as AlertSettings;
    setVals(Object.fromEntries(ALERT_EDITABLE.filter((k) => k in s).map((k) => [k, s[k] === null || s[k] === undefined ? '' : String(s[k])])));
  };
  useEffect(() => { fromServer(q.data); }, [q.data]);
  // only the settings the API accepts are editable; read-only fields (updated_at, defaults, business_id) are not shown
  const keys = ALERT_EDITABLE.filter((k) => k in vals);
  async function save(e: React.FormEvent) {
    e.preventDefault(); setMsg(''); setErr('');
    if (busy) return;
    const v = validateAlertSettings(Object.fromEntries(keys.map((k) => [k, vals[k].trim() === '' ? null : Number(vals[k])])));
    if (v.errors.length) { setErr(`Not saved. ${v.errors.join(' ')}`); return; }
    setBusy(true);
    try {
      const saved = await apiV2.saveAlertSettings(biz, v.body);
      fromServer(saved); // show what the server stored, not what was typed
      setMsg('Alert settings saved.');
    } catch (x) { setErr(errorText(x)); } finally { setBusy(false); }
  }
  return (
    <Card>
      <h2 className="mb-3 text-sm text-fog-300">Alert settings</h2>
      {q.loading && <SkeletonList rows={2} />}
      {q.error && <ErrorBox message={q.message} onRetry={() => void q.reload()} />}
      {!q.loading && !q.error && keys.length === 0 && <p className="text-sm text-fog-500">No alert settings available.</p>}
      {keys.length > 0 && (
        <form onSubmit={save} noValidate className="space-y-3">
          <div className="grid gap-3 sm:grid-cols-2">
            {keys.map((k) => (
              <Field key={k} label={alertLabel(k)} hint={`${ALERT_RANGES[k][0]} to ${ALERT_RANGES[k][1]}${ALERT_DECIMAL.has(k) ? ', one decimal' : ''}`}>
                <input className={inputCls} type="text" inputMode={ALERT_DECIMAL.has(k) ? 'decimal' : 'numeric'} maxLength={6} value={vals[k]}
                  onChange={(e) => setVals({ ...vals, [k]: e.target.value })} />
              </Field>
            ))}
          </div>
          <Button type="submit" variant="primary" disabled={busy}>{busy ? 'Saving…' : 'Save settings'}</Button>
          <div aria-live="polite">{msg && <p className="text-sm text-okx">{msg}</p>}{err && <p role="alert" className="text-sm text-redx">{err}</p>}</div>
        </form>
      )}
    </Card>
  );
}

function Reports({ biz }: { biz: string }) {
  const r = useAsync(() => apiV2.reports(biz, 'daily'), [biz]);
  const po = useAsync(() => apiV2.purchaseOrders(biz), [biz]);
  const [shown, setShown] = useState<{ id: number; body: unknown } | null>(null);
  const [err, setErr] = useState('');
  async function view(id: number) {
    setErr('');
    try { const d = await apiV2.report(biz, id); setShown({ id, body: d }); } catch (e) { setErr(errorText(e)); }
  }
  return (
    <div className="grid gap-4 md:grid-cols-2 [&>*]:min-w-0">
      <Card>
        <h2 className="mb-3 text-sm text-fog-300">Daily reports</h2>
        {r.loading && <SkeletonList rows={2} />}
        {r.error && <ErrorBox message={r.message} onRetry={() => void r.reload()} />}
        {r.data && r.data.items.length === 0 && <p className="text-sm text-fog-500">No reports yet. Request one above.</p>}
        <ul className="divide-y divide-ink-700">
          {r.data?.items.map((x) => (
            <li key={x.id} className="flex items-center justify-between gap-2 py-2 text-sm">
              <span className="min-w-0 truncate">{x.title || (x.report_date ? `Daily report for ${String(x.report_date)}` : `Report ${x.id}`)}<span className="ml-2 text-xs text-fog-500">{x.created_at ? formatDateTime(x.created_at) : ''}</span></span>
              <Button variant="ghost" className="!py-1 text-xs" onClick={() => void view(x.id)}>View</Button>
            </li>))}
        </ul>
        {err && <p role="alert" className="mt-2 text-xs text-redx">{err}</p>}
        {shown && <div className="mt-3" aria-live="polite"><Json v={shown.body} /></div>}
      </Card>
      <Card>
        <h2 className="mb-1 text-sm text-fog-300">Purchase orders</h2>
        <p className="mb-3 text-xs text-amberx">Drafts only. Kaira does not send anything to suppliers.</p>
        {po.loading && <SkeletonList rows={2} />}
        {po.error && <ErrorBox message={po.message} onRetry={() => void po.reload()} />}
        {po.data && po.data.items.length === 0 && <p className="text-sm text-fog-500">No purchase orders.</p>}
        <ul className="space-y-2">
          {po.data?.items.map((p) => (
            <li key={p.id} className="rounded-lg bg-ink-900 px-3 py-2 text-sm">
              <div className="flex flex-wrap items-center justify-between gap-2"><span>Order {p.id}{(p.supplier_name ?? p.supplier) ? ` · ${String(p.supplier_name ?? p.supplier)}` : ''}</span><Badge tone="amber">Draft, not sent</Badge></div>
              {p.status && <p className="text-xs text-fog-500">Status: {p.status}</p>}
              {Array.isArray(p.lines) && p.lines.length > 0 && <Json v={p.lines} />}
            </li>))}
        </ul>
      </Card>
    </div>
  );
}

export default function Operations() {
  const { id, isOwner } = useBiz();
  const [status, setStatus] = useState('');
  const [items, setItems] = useState<OperationItem[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [msg, setMsg] = useState('');
  const [busy, setBusy] = useState(false);
  const [title, setTitle] = useState('');
  const [due, setDue] = useState('');
  const keys = useRef(createKeyStore(newKey));
  const seq = useRef(0);

  const load = useCallback(async () => {
    const mine = ++seq.current;
    setLoading(true);
    try { const r = await apiV2.operations(id, status || 'all'); if (mine === seq.current) { setItems(Array.isArray(r.items) ? r.items : []); setError(''); } }
    catch (e) { if (mine === seq.current) setError(errorText(e)); }
    finally { if (mine === seq.current) setLoading(false); }
  }, [id, status]);
  useEffect(() => { const s = seq; void load(); return () => { s.current++; }; }, [load]);

  async function create(body: Parameters<typeof apiV2.createOperation>[1], done: string) {
    setBusy(true); setMsg(''); setError('');
    try { await apiV2.createOperation(id, body); setMsg(done); await load(); } catch (e) { setError(errorText(e)); } finally { setBusy(false); }
  }

  return (
    <div className="space-y-6">
      <PageTitle title="Operations" sub="Actions Kaira proposes. Nothing runs until you approve the exact terms." />
      {isOwner && (
        <Card>
          <h2 className="mb-3 text-sm text-fog-300">Ask Kaira to prepare</h2>
          <div className="flex flex-wrap gap-2">
            <Button disabled={busy} onClick={() => void create({ kind: 'daily_report' }, 'Daily report proposed.')}>Daily report</Button>
            <Button disabled={busy} onClick={() => void create({ kind: 'purchase_order_draft' }, 'Purchase order draft proposed.')}>Purchase order draft</Button>
          </div>
          <form className="mt-4 grid gap-2 sm:grid-cols-[1fr_14rem_auto] sm:items-end" onSubmit={(e) => { e.preventDefault(); void create({ kind: 'reminder', text: title.trim(), due_at: new Date(due).toISOString() }, 'Reminder proposed.').then(() => { setTitle(''); setDue(''); }); }}>
            <Field label="Reminder"><input className={inputCls} value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} placeholder="e.g. Call the rice supplier" /></Field>
            <Field label="Due"><input className={inputCls} type="datetime-local" value={due} onChange={(e) => setDue(e.target.value)} /></Field>
            <Button type="submit" disabled={busy || !title.trim() || !due}>Add reminder</Button>
          </form>
          <div aria-live="polite">{msg && <p className="mt-2 text-sm text-okx">{msg}</p>}</div>
        </Card>
      )}
      <section aria-labelledby="ops-h" className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 id="ops-h" className="text-base text-fog-100">Proposed and past actions</h2>
          <select aria-label="Filter by status" className={`${inputCls} !w-auto`} value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">All statuses</option>{OP_STATUSES.map((s) => <option key={s} value={s}>{operationStatusInfo(s).label}</option>)}
          </select>
        </div>
        {error && <ErrorBox message={error} onRetry={() => void load()} />}
        {loading && !items && <SkeletonList rows={3} />}
        {items && items.length === 0 && !error && <Empty title="No actions here" hint="Proposed actions appear here for your approval." />}
        <ul className="space-y-3" aria-live="polite">
          {items?.map((o) => <OperationCard key={`${o.id}-${o.version}-${o.status}`} op={o} biz={id} isOwner={isOwner} keys={keys.current} onChanged={() => void load()} />)}
        </ul>
      </section>
      <Reports biz={id} />
      <AlertSettingsCard biz={id} />
    </div>
  );
}

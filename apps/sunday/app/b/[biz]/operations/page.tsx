'use client';
import { useCallback, useEffect, useRef, useState } from 'react';
import { ChevronRight } from 'lucide-react';
import { useBiz } from '@/components/BizContext';
import { EvidenceChips } from '@/components/EvidenceChips';
import { Badge, Button, Card, ErrorBox, Field, PageTitle, SkeletonList, inputCls, useAsync } from '@/components/ui';
import { apiV2, errorText, newKey, type AlertSettings, type OperationDetail, type OperationItem, type PurchaseOrder, type ReportItem } from '@/lib/api';
import { ALERT_DECIMAL, ALERT_EDITABLE, ALERT_RANGES, alertLabel, validateAlertSettings } from '@/lib/alertSettings';
import { formatDateTime, formatPaise, formatQty } from '@/lib/format';
import {
  OP_STATUSES, canCancelOperation, canDecideOperation, createKeyStore, isDraftKind, operationActorText, operationKindLabel, operationStatusInfo, resultVerified,
} from '@/lib/sunday';

const WAITING_STEP = 5;
const HISTORY_STEP = 6;
const LIST_STEP = 4;

// ---------- readable values (execution results, terms, reports) instead of raw JSON ----------

const ISO_RE = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/;
const isObj = (v: unknown): v is Record<string, unknown> => !!v && typeof v === 'object' && !Array.isArray(v);

/** "stock_before_milli" → "Stock before"; "report_id" → "Report ID". */
function keyLabel(k: string): string {
  const t = k.replace(/_(paise|milli)$/, '').replace(/_pct$/, ' %').replace(/_id$/, ' ID').replace(/_/g, ' ').trim();
  return t ? t[0].toUpperCase() + t.slice(1) : k;
}

function valueText(k: string, v: unknown, unit?: unknown): string {
  if (v === null || v === undefined || v === '') return '—';
  if (typeof v === 'boolean') return v ? 'Yes' : 'No';
  if (typeof v === 'number') {
    if (k.endsWith('_paise')) return formatPaise(v);
    if (k.endsWith('_milli')) return typeof unit === 'string' ? formatQty(v, unit) : String(v / 1000);
    if (k.endsWith('_pct')) return `${v}%`;
    return String(v);
  }
  if (typeof v === 'string') return ISO_RE.test(v) ? formatDateTime(v) : v;
  if (Array.isArray(v)) return v.length === 0 ? 'None' : v.map((x) => (isObj(x) ? inlineText(x) : valueText(k, x))).join(', ');
  if (isObj(v)) return inlineText(v);
  return String(v);
}

/** One object on one line: its name first, then the other fields; ids and units are folded away. */
function inlineText(o: Record<string, unknown>): string {
  const name = typeof o.name === 'string' ? o.name : typeof o.label === 'string' ? o.label : '';
  const parts = Object.entries(o)
    .filter(([k, v]) => k !== 'name' && k !== 'label' && k !== 'unit' && !k.endsWith('_id') && k !== 'id' && v !== null && v !== undefined && !isObj(v) && !Array.isArray(v))
    .map(([k, v]) => `${keyLabel(k)} ${valueText(k, v, o.unit)}`);
  return [name, ...parts].filter(Boolean).join(' · ') || JSON.stringify(o);
}

/** An object as label/value lines. Lists of records become one line each; nested objects are indented once. */
function KeyValues({ v, depth = 0 }: { v: unknown; depth?: number }) {
  if (!isObj(v)) return <p className="break-words text-sm text-fog-300">{valueText('', v)}</p>;
  const entries = Object.entries(v).filter(([k]) => k !== 'unit');
  if (entries.length === 0) return <p className="text-sm text-fog-500">Nothing recorded.</p>;
  return (
    <dl className="grid grid-cols-[minmax(7rem,max-content)_minmax(0,1fr)] gap-x-4 gap-y-1 text-sm">
      {entries.map(([k, x]) => (
        <div key={k} className="contents">
          <dt className="text-fog-500">{keyLabel(k)}</dt>
          <dd className="min-w-0 break-words text-fog-200">
            {isObj(x) && depth < 1 ? <KeyValues v={x} depth={depth + 1} />
              : Array.isArray(x) && x.some(isObj) ? <ul className="space-y-0.5">{x.map((r, i) => <li key={i} className="k-num">{isObj(r) ? inlineText(r) : valueText(k, r)}</li>)}</ul>
              : <span className="k-num">{valueText(k, x, v.unit)}</span>}
          </dd>
        </div>
      ))}
    </dl>
  );
}

function RawData({ v }: { v: unknown }) {
  return (
    <details className="mt-2 text-xs text-fog-500">
      <summary className="k-trans cursor-pointer text-fog-500 hover:text-fog-200">Raw data</summary>
      <pre className="k-inset mt-1.5 max-h-64 overflow-auto whitespace-pre-wrap break-words p-3 leading-relaxed text-fog-300">{JSON.stringify(v, null, 2)}</pre>
    </details>
  );
}

const linkBtn = 'k-trans rounded text-xs text-glow-soft hover:underline';

/** "Show N more" / "Show less" under a list that starts at `step` rows; each click adds `inc` rows (default `step`). */
function ShowMore({ total, shown, step, inc = step, onMore, onLess }: { total: number; shown: number; step: number; inc?: number; onMore: () => void; onLess?: () => void }) {
  if (total <= step) return null;
  return (
    <div className="flex justify-center gap-2 border-t border-white/[0.07] pt-2.5">
      {total > shown && <Button variant="ghost" className="!min-h-[32px] text-xs" onClick={onMore}>Show {Math.min(inc, total - shown)} more</Button>}
      {shown > step && onLess && <Button variant="ghost" className="!min-h-[32px] text-xs" onClick={onLess}>Show less</Button>}
    </div>
  );
}

// ---------- one action ----------

type RowProps = { op: OperationItem; biz: string; isOwner: boolean; keys: ReturnType<typeof createKeyStore>; onChanged: () => void };

/** Shared state for one action: its exact terms (loaded on demand), the owner's decision and the inline confirmation. */
function useOperation({ op, biz, keys, onChanged }: RowProps) {
  const [open, setOpen] = useState(false);
  const [detail, setDetail] = useState<OperationDetail | null>(null);
  const [busy, setBusy] = useState('');
  const [err, setErr] = useState('');
  // reject and cancel are not undoable: they ask once more, inline, before anything is sent
  const [confirming, setConfirming] = useState<'reject' | 'cancel' | null>(null);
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
  return { open, detail, busy, err, confirming, setConfirming, toggle, act };
}

function Decision({ op, biz, isOwner, keys, s }: RowProps & { s: ReturnType<typeof useOperation> }) {
  const waiting = canDecideOperation(op.status);
  const draft = isDraftKind(op.kind);
  const intent = `approve:${op.id}:${op.version}:${op.payload_hash}`;
  const { open, detail, busy, err, confirming, setConfirming, toggle, act } = s;
  return (
    <>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        {isOwner && waiting && (
          <>
            <Button variant="primary" disabled={!!busy} onClick={() => void act('approve', () => apiV2.approveOperation(biz, op, keys.keyFor(intent)), intent)}>{busy === 'approve' ? 'Approving…' : 'Approve these terms'}</Button>
            <Button variant="danger" disabled={!!busy || !!confirming} onClick={() => setConfirming('reject')}>Reject</Button>
          </>
        )}
        {isOwner && canCancelOperation(op.status) && !waiting && <Button variant="danger" disabled={!!busy || !!confirming} onClick={() => setConfirming('cancel')}>Cancel</Button>}
        <Button variant="ghost" className="text-xs" aria-expanded={open} onClick={() => void toggle()}>{open ? 'Hide terms' : 'View exact terms'}</Button>
      </div>
      {confirming && (
        <div className="mt-3 flex flex-wrap items-center gap-2 rounded-k-sm border border-redx/30 bg-redx/[0.06] p-3 text-sm" role="group" aria-label={confirming === 'reject' ? 'Confirm reject' : 'Confirm cancel'}>
          <span className="text-fog-200">{confirming === 'reject' ? 'Reject this proposal? It cannot be approved afterwards.' : 'Cancel this? It will not run.'}</span>
          <Button variant="danger" disabled={!!busy} onClick={() => {
            const k = keys.keyFor(confirming + ':' + op.id); // one key per intent, reused if the request is retried
            void act(confirming, () => (confirming === 'reject' ? apiV2.rejectOperation(biz, op.id, k) : apiV2.cancelOperation(biz, op.id, k)), confirming + ':' + op.id);
          }}>{busy ? 'Working…' : confirming === 'reject' ? 'Yes, reject' : 'Yes, cancel'}</Button>
          <Button variant="ghost" disabled={!!busy} onClick={() => setConfirming(null)}>Keep it</Button>
        </div>
      )}
      {err && <p role="alert" className="mt-2 text-xs text-redx">{err}</p>}
      {open && (
        <div className="k-inset mt-3 space-y-3 p-3">
          {draft && <p className="text-xs text-amberx">Draft: nothing is sent to anyone. Approving only saves this draft.</p>}
          <div><h4 className="k-label mb-1.5">Terms being approved</h4><KeyValues v={op.payload ?? {}} /><RawData v={op.payload ?? {}} /></div>
          {detail?.events?.length ? (
            <div><h4 className="k-label mb-1.5">History</h4>
              <ol className="k-rows text-xs text-fog-300">{detail.events.map((e, i) => <li key={i} className="py-1.5"><span className="k-num text-fog-500">{formatDateTime(e.at ?? e.created_at ?? '')}</span>: {e.event}{operationActorText(e) ? ` by ${operationActorText(e)}` : ''}</li>)}</ol></div>
          ) : null}
        </div>
      )}
    </>
  );
}

function Meta({ op }: { op: OperationItem }) {
  return (
    <p className="mt-0.5 text-xs text-fog-500">{operationKindLabel(op.kind)} · <span className="k-num">{formatDateTime(op.created_at)}</span>{op.due_at ? <> · due <span className="k-num">{formatDateTime(op.due_at)}</span></> : ''}{isDraftKind(op.kind) ? <span className="text-amberx"> · Draft, not sent</span> : ''}</p>
  );
}

/** An action waiting for the owner: what, why (clamped), and the decision buttons. */
function WaitingCard(p: RowProps) {
  const { op } = p;
  const s = useOperation(p);
  const [full, setFull] = useState(false);
  const long = (op.rationale?.length ?? 0) > 160;
  return (
    <li className="py-4 first:pt-1">
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-1.5">
        <div className="min-w-0 flex-1">
          <p className="break-words text-sm font-medium text-fog-100">{op.title}</p>
          <Meta op={op} />
        </div>
        <Badge tone={operationStatusInfo(op.status).tone} title={operationStatusInfo(op.status).hint}>{operationStatusInfo(op.status).label}</Badge>
      </div>
      {(op.rationale || op.evidence?.length) ? (
        <div className="mt-2 space-y-2">
          {op.rationale && (
            <div className="max-w-3xl">
              <p id={`why-${op.id}`} className={`text-sm leading-relaxed text-fog-300 ${long && !full ? 'line-clamp-2' : ''}`}>{op.rationale}</p>
              {long && <button type="button" aria-expanded={full} aria-controls={`why-${op.id}`} onClick={() => setFull(!full)} className={`${linkBtn} mt-0.5`}>{full ? 'Show less' : 'Show full explanation'}</button>}
            </div>
          )}
          <EvidenceChips items={op.evidence ?? []} />
        </div>
      ) : null}
      <Decision {...p} s={s} />
    </li>
  );
}

/** A decided or past action as one line; why, the execution result and the exact terms open underneath. */
function HistoryRow(p: RowProps) {
  const { op } = p;
  const s = useOperation(p);
  const [open, setOpen] = useState(false);
  const st = operationStatusInfo(op.status);
  const verified = typeof op.verified === 'boolean' ? op.verified : resultVerified(op.result);
  return (
    <li>
      {/* the toggle is a small labelled button, not the whole row, so page-level buttons ("Daily report") keep unique names */}
      <div className="flex items-center gap-3 py-2.5">
        <button type="button" aria-expanded={open} aria-label={open ? 'Hide details' : 'Show details'} onClick={() => setOpen(!open)}
          className="k-trans -ml-1 inline-flex h-6 w-6 shrink-0 items-center justify-center rounded text-fog-500 hover:bg-white/[0.05] hover:text-fog-100">
          <ChevronRight size={15} aria-hidden className={`k-trans ${open ? 'rotate-90' : ''}`} />
        </button>
        <span className="min-w-0 flex-1 truncate text-sm text-fog-100" title={op.title}>{op.title}</span>
        {verified === true && <span className="hidden text-2xs text-okx sm:inline">Verified</span>}
        <Badge tone={st.tone} title={st.hint}>{st.label}</Badge>
        <span className="k-num hidden w-28 shrink-0 text-right text-xs text-fog-500 sm:block">{formatDateTime(op.updated_at || op.created_at)}</span>
      </div>
      {open && (
        <div className="pb-4 pl-7 pr-1">
          <Meta op={op} />
          {op.rationale && <p className="mt-2 max-w-3xl text-sm leading-relaxed text-fog-300">{op.rationale}</p>}
          {op.evidence?.length ? <div className="mt-2"><EvidenceChips items={op.evidence} /></div> : null}
          {op.result != null && (
            <div className="mt-3">
              <p className="mb-1.5 flex items-center gap-2 text-xs text-fog-500">Execution result
                {verified !== null && <Badge tone={verified ? 'green' : 'amber'}>{verified ? 'Verified' : 'Not verified'}</Badge>}</p>
              <div className="k-inset p-3"><KeyValues v={op.result} /><RawData v={op.result} /></div>
            </div>
          )}
          <Decision {...p} s={s} />
        </div>
      )}
    </li>
  );
}

// ---------- alert settings ----------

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
      <h2 className="text-sm font-semibold text-fog-200">Alert settings</h2>
      <p className="mb-4 mt-0.5 text-xs text-fog-500">When Kaira warns about low stock and how much it suggests reordering.</p>
      {q.loading && <SkeletonList rows={2} />}
      {q.error && <ErrorBox message={q.message} onRetry={() => void q.reload()} />}
      {!q.loading && !q.error && keys.length === 0 && <p className="text-sm text-fog-500">No alert settings available.</p>}
      {keys.length > 0 && (
        <form onSubmit={save} noValidate className="space-y-4">
          <div className="grid grid-cols-2 gap-x-4 gap-y-4 xl:grid-cols-3">
            {keys.map((k) => (
              <Field key={k} label={alertLabel(k)} hint={`${ALERT_RANGES[k][0]} to ${ALERT_RANGES[k][1]}${ALERT_DECIMAL.has(k) ? ', one decimal' : ''}`}>
                <input className={`${inputCls} k-num`} type="text" inputMode={ALERT_DECIMAL.has(k) ? 'decimal' : 'numeric'} maxLength={6} value={vals[k]}
                  onChange={(e) => setVals({ ...vals, [k]: e.target.value })} />
              </Field>
            ))}
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <Button type="submit" variant="primary" disabled={busy}>{busy ? 'Saving…' : 'Save settings'}</Button>
            <div aria-live="polite">{msg && <p className="text-sm text-okx">{msg}</p>}{err && <p role="alert" className="text-sm text-redx">{err}</p>}</div>
          </div>
        </form>
      )}
    </Card>
  );
}

// ---------- daily reports and purchase orders ----------

const num = (v: unknown): number | null => (typeof v === 'number' ? v : typeof v === 'string' && v.trim() !== '' && !Number.isNaN(Number(v)) ? Number(v) : null);

/** A daily report's figures as sentences and short lists; anything unrecognised falls back to label/value lines. */
function ReportBody({ body }: { body: ReportItem }) {
  const d = isObj(body.data) ? body.data : isObj(body.body) ? body.body : null;
  if (!d) return <KeyValues v={body} />;
  const top = Array.isArray(d.top_products) ? d.top_products.filter(isObj) : [];
  const low = Array.isArray(d.low_stock) ? d.low_stock.filter(isObj) : [];
  const change = num(d.change_vs_avg_pct);
  const rest = Object.fromEntries(Object.entries(d).filter(([k]) => !['date', 'timezone', 'orders', 'revenue_paise', 'counter_orders', 'storefront_orders',
    'trailing_7d_avg_revenue_paise', 'change_vs_avg_pct', 'top_products', 'low_stock', 'basis'].includes(k)));
  return (
    <div className="space-y-3 text-sm">
      <p className="text-fog-200">
        <span className="k-num">{formatPaise(num(d.revenue_paise))}</span> from <span className="k-num">{num(d.orders) ?? 0}</span> orders
        {num(d.counter_orders) !== null && <> (<span className="k-num">{num(d.counter_orders)}</span> counter, <span className="k-num">{num(d.storefront_orders) ?? 0}</span> storefront)</>}
        {change !== null && <span className={change >= 0 ? 'text-okx' : 'text-amberx'}> · <span className="k-num">{change > 0 ? '+' : ''}{change}%</span> vs 7-day average</span>}.
      </p>
      {top.length > 0 && <div><h4 className="k-label mb-1">Top products</h4><ul className="space-y-0.5 text-fog-300">{top.map((t, i) => <li key={i} className="k-num">{inlineText(t)}</li>)}</ul></div>}
      {low.length > 0 && <div><h4 className="k-label mb-1">Low stock</h4><p className="text-fog-300">{low.map((l) => String(l.name ?? '')).filter(Boolean).join(', ')}</p></div>}
      {Object.keys(rest).length > 0 && <KeyValues v={rest} />}
      {typeof d.basis === 'string' && <p className="text-xs text-fog-500">{d.basis[0].toUpperCase() + d.basis.slice(1)}.</p>}
    </div>
  );
}

function ListHeader({ id, title, meta, shown, total }: { id: string; title: string; meta?: React.ReactNode; shown: number; total: number }) {
  return (
    <div className="mb-1 flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
      <h2 id={id} className="text-sm font-semibold text-fog-200">{title}{meta}</h2>
      {total > 0 && <span className="text-xs text-fog-500">Latest <span className="k-num">{Math.min(shown, total)}</span> of <span className="k-num">{total}</span></span>}
    </div>
  );
}

function Reports({ biz }: { biz: string }) {
  const r = useAsync(() => apiV2.reports(biz, 'daily'), [biz]);
  const po = useAsync(() => apiV2.purchaseOrders(biz), [biz]);
  const [shown, setShown] = useState<{ id: number; body: ReportItem } | null>(null);
  const [err, setErr] = useState('');
  const [nR, setNR] = useState(LIST_STEP);
  const [nP, setNP] = useState(LIST_STEP);
  const [openPo, setOpenPo] = useState<number | null>(null);
  async function view(id: number) {
    setErr('');
    if (shown?.id === id) { setShown(null); return; }
    try { const d = await apiV2.report(biz, id); setShown({ id, body: d }); } catch (e) { setErr(errorText(e)); }
  }
  const reports = r.data?.items ?? [];
  const pos: PurchaseOrder[] = po.data?.items ?? [];
  return (
    <div className="grid gap-5 lg:grid-cols-2 [&>*]:min-w-0">
      <section className="k-panel p-5" aria-labelledby="rep-h">
        <ListHeader id="rep-h" title="Daily reports" shown={nR} total={reports.length} />
        {r.loading && <SkeletonList rows={2} />}
        {r.error && <ErrorBox message={r.message} onRetry={() => void r.reload()} />}
        {r.data && reports.length === 0 && <p className="py-2 text-sm text-fog-500">No reports yet.</p>}
        <ul className="k-rows">
          {reports.slice(0, nR).map((x) => {
            const rev = num(x.revenue_paise), orders = num(x.orders);
            return (
              <li key={x.id} className="py-2">
                <div className="flex items-center justify-between gap-3 text-sm">
                  <span className="min-w-0">
                    <span className="block truncate text-fog-100">{x.title || (x.report_date ? `Daily report for ${String(x.report_date)}` : `Report ${x.id}`)}</span>
                    <span className="k-num block truncate text-xs text-fog-500">{rev !== null ? `${formatPaise(rev)} · ${orders ?? 0} orders` : formatDateTime(x.created_at)}</span>
                  </span>
                  <Button variant="ghost" className="!min-h-[30px] !px-2.5 !py-1 text-xs" aria-expanded={shown?.id === x.id} onClick={() => void view(x.id)}>{shown?.id === x.id ? 'Hide' : 'View'}</Button>
                </div>
                {shown?.id === x.id && <div className="k-inset mt-2 p-3" aria-live="polite"><ReportBody body={shown.body} /><RawData v={shown.body} /></div>}
              </li>
            );
          })}
        </ul>
        {err && <p role="alert" className="mt-2 text-xs text-redx">{err}</p>}
        <ShowMore total={reports.length} shown={nR} step={LIST_STEP} onMore={() => setNR((n) => n + LIST_STEP)} onLess={() => setNR(LIST_STEP)} />
      </section>
      <section className="k-panel p-5" aria-labelledby="po-h">
        <ListHeader id="po-h" title="Purchase orders" meta={<span className="ml-2 text-xs font-normal text-amberx">Drafts only, never sent</span>} shown={nP} total={pos.length} />
        {po.loading && <SkeletonList rows={2} />}
        {po.error && <ErrorBox message={po.message} onRetry={() => void po.reload()} />}
        {po.data && pos.length === 0 && <p className="py-2 text-sm text-fog-500">No purchase orders.</p>}
        <ul className="k-rows">
          {pos.slice(0, nP).map((p) => {
            const lines = Array.isArray(p.lines) ? p.lines.filter(isObj) : [];
            const isOpen = openPo === p.id;
            return (
              <li key={p.id} className="py-2 text-sm">
                <button type="button" className="k-trans flex w-full items-center gap-2 text-left" aria-expanded={isOpen} disabled={lines.length === 0} onClick={() => setOpenPo(isOpen ? null : p.id)}>
                  <ChevronRight size={14} aria-hidden className={`k-trans shrink-0 text-fog-500 ${isOpen ? 'rotate-90' : ''} ${lines.length ? '' : 'invisible'}`} />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-fog-100">Order {p.id}{(p.supplier_name ?? p.supplier) ? <span className="text-fog-500"> · {String(p.supplier_name ?? p.supplier)}</span> : ''}</span>
                    <span className="k-num block truncate text-xs text-fog-500">{lines.length} line{lines.length === 1 ? '' : 's'}{p.status ? ` · ${p.status}` : ''}{p.created_at ? ` · ${formatDateTime(p.created_at)}` : ''}</span>
                  </span>
                  {typeof p.total_paise === 'number' && <span className="k-num shrink-0 text-fog-200">{formatPaise(p.total_paise)}</span>}
                  <Badge tone="amber">Draft, not sent</Badge>
                </button>
                {isOpen && (
                  <div className="pl-6 pt-2">
                    <ul className="k-inset k-rows px-3">
                      {lines.map((l, i) => (
                        <li key={i} className="flex items-baseline justify-between gap-3 py-1.5 text-sm">
                          <span className="min-w-0 text-fog-200">{String(l.name ?? `Product ${String(l.product_id ?? '')}`)}{num(l.qty_milli) !== null && <> · {typeof l.unit === 'string' ? formatQty(num(l.qty_milli)!, l.unit) : num(l.qty_milli)! / 1000}</>}{num(l.est_unit_price_paise) !== null && <span className="text-fog-500"> at {formatPaise(num(l.est_unit_price_paise))}</span>}</span>
                          {num(l.line_paise) !== null && <span className="k-num shrink-0 text-fog-100">{formatPaise(num(l.line_paise))}</span>}
                        </li>
                      ))}
                    </ul>
                    <RawData v={p.lines} />
                  </div>
                )}
              </li>
            );
          })}
        </ul>
        <ShowMore total={pos.length} shown={nP} step={LIST_STEP} onMore={() => setNP((n) => n + LIST_STEP)} onLess={() => setNP(LIST_STEP)} />
      </section>
    </div>
  );
}

// ---------- page ----------

const newest = (a: OperationItem, b: OperationItem) => (b.updated_at || b.created_at).localeCompare(a.updated_at || a.created_at) || b.id - a.id;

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
  const [nWait, setNWait] = useState(WAITING_STEP);
  const [nHist, setNHist] = useState(HISTORY_STEP);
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

  // most recently proposed or refreshed first, so what the owner just asked for is at the top
  const waiting = (items?.filter((o) => canDecideOperation(o.status)) ?? []).sort(newest);
  const rest = items?.filter((o) => !canDecideOperation(o.status)) ?? [];
  const rowProps = (o: OperationItem) => ({ key: `${o.id}-${o.version}-${o.status}`, op: o, biz: id, isOwner, keys: keys.current, onChanged: () => void load() });

  return (
    <div className="space-y-6">
      <PageTitle title="Operations" sub="Nothing runs until you approve the exact terms." />
      {isOwner && (
        <Card>
          <div className="grid gap-5 lg:grid-cols-[auto_minmax(0,1fr)] lg:gap-8">
            <div>
              <h2 className="mb-3 text-sm font-semibold text-fog-200">Ask Kaira to prepare</h2>
              <div className="flex flex-wrap gap-2">
                <Button disabled={busy} onClick={() => void create({ kind: 'daily_report' }, 'Daily report proposed.')}>Daily report</Button>
                <Button disabled={busy} onClick={() => void create({ kind: 'purchase_order_draft' }, 'Purchase order draft proposed.')}>Purchase order draft</Button>
              </div>
            </div>
            <form className="grid gap-3 border-t border-white/[0.07] pt-4 sm:grid-cols-[minmax(0,1fr)_13rem_auto] sm:items-end lg:border-l lg:border-t-0 lg:pl-8 lg:pt-0" onSubmit={(e) => { e.preventDefault(); void create({ kind: 'reminder', text: title.trim(), due_at: new Date(due).toISOString() }, 'Reminder proposed.').then(() => { setTitle(''); setDue(''); }); }}>
              <Field label="Reminder"><input className={inputCls} value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} placeholder="e.g. Call the rice supplier" /></Field>
              <Field label="Due"><input className={inputCls} type="datetime-local" value={due} onChange={(e) => setDue(e.target.value)} /></Field>
              <Button type="submit" disabled={busy || !title.trim() || !due}>Add reminder</Button>
            </form>
          </div>
          <div aria-live="polite">{msg && <p className="mt-3 text-sm text-okx">{msg}</p>}</div>
        </Card>
      )}
      {error && <ErrorBox message={error} onRetry={() => void load()} />}

      <section aria-labelledby="wait-h" className="k-panel p-5">
        <h2 id="wait-h" className="mb-1 flex items-center gap-2 text-sm font-semibold text-fog-200">
          {waiting.length > 0 && <span className="h-1.5 w-1.5 rounded-full bg-amberx" aria-hidden />}Waiting for you
          {items && <span className="k-num font-normal text-fog-500">{waiting.length}</span>}
        </h2>
        {loading && !items && <SkeletonList rows={2} />}
        {items && waiting.length === 0 && !error && <p className="py-2 text-sm text-fog-500">Nothing needs your approval right now.</p>}
        <div aria-live="polite">
          <ul className="k-rows">{waiting.slice(0, nWait).map((o) => { const { key, ...p } = rowProps(o); return <WaitingCard key={key} {...p} />; })}</ul>
        </div>
        <ShowMore total={waiting.length} shown={nWait} step={WAITING_STEP} inc={waiting.length} onMore={() => setNWait(waiting.length)} onLess={() => setNWait(WAITING_STEP)} />
      </section>

      <section aria-labelledby="hist-h" className="k-panel p-5">
        <div className="mb-1 flex flex-wrap items-center justify-between gap-2">
          <h2 id="hist-h" className="text-sm font-semibold text-fog-200">History{rest.length > 0 && <span className="k-num ml-2 font-normal text-fog-500">{rest.length}</span>}</h2>
          <select aria-label="Filter by status" className={`${inputCls} !w-auto !py-1.5 text-xs`} value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">All statuses</option>{OP_STATUSES.map((s) => <option key={s} value={s}>{operationStatusInfo(s).label}</option>)}
          </select>
        </div>
        {loading && !items && <SkeletonList rows={3} />}
        {items && rest.length === 0 && !error && <p className="py-2 text-sm text-fog-500">No past actions{status ? ' with this status' : ''}.</p>}
        <ul className="k-rows">{rest.slice(0, nHist).map((o) => { const { key, ...p } = rowProps(o); return <HistoryRow key={key} {...p} />; })}</ul>
        <ShowMore total={rest.length} shown={nHist} step={HISTORY_STEP} onMore={() => setNHist((n) => n + HISTORY_STEP)} onLess={() => setNHist(HISTORY_STEP)} />
      </section>

      <Reports biz={id} />
      <AlertSettingsCard biz={id} />
    </div>
  );
}

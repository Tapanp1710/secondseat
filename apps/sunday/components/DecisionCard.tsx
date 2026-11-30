'use client';
import { useRef, useState } from 'react';
import { Check, ChevronRight } from 'lucide-react';
import { api, errorText, newKey, type Decision, type DecisionTerms } from '@/lib/api';
import { describeSale, formatDateTime, formatMs, formatPaiseShort, formatQty, lineTotalPaise, parseQtyInput, parseRupeesInput } from '@/lib/format';
import { editError, positivePaise } from '@/lib/decisionForm';
import { agreementInfo, confirmBlockedReason, historyText, priceChangeText } from '@/lib/decision';
import { Badge, Button, Field, inputCls } from './ui';

const STATUS_TONE: Record<string, 'amber' | 'green' | 'red' | 'slate' | 'blue'> = {
  pending: 'amber', needs_clarification: 'blue', deferred: 'slate', confirmed: 'green', rejected: 'red', stale: 'red',
};
const STATUS_LABEL: Record<string, string> = {
  pending: 'Pending', needs_clarification: 'Needs clarification', deferred: 'Not now', confirmed: 'Confirmed', rejected: 'Rejected', stale: 'Stale',
};
const ACTIVE = new Set(['pending', 'deferred', 'needs_clarification']);
export const isActive = (d: Decision) => ACTIVE.has(d.status);

type Mode = 'none' | 'confirm' | 'edit' | 'clarify' | 'reject';
type Snapshot = { version: number; terms: DecisionTerms };

const sameTerms = (a: DecisionTerms, b: DecisionTerms) =>
  a.product_id === b.product_id && a.qty_milli === b.qty_milli && a.unit_price_paise === b.unit_price_paise && a.total_paise === b.total_paise;

function Terms({ t, label, boxed = false }: { t: DecisionTerms; label: string; boxed?: boolean }) {
  return (
    <dl className={`mt-3 grid grid-cols-2 gap-x-4 gap-y-3 text-sm sm:grid-cols-4 ${boxed ? 'k-inset px-3.5 py-3' : ''}`} aria-label={label}>
      <div className="min-w-0"><dt className="k-label">Product</dt><dd className="mt-0.5 break-words text-fog-100">{t.product_name}</dd></div>
      <div><dt className="k-label">Quantity</dt><dd className="k-num mt-0.5 text-fog-100">{formatQty(t.qty_milli, t.unit)}</dd></div>
      <div><dt className="k-label">Unit price</dt><dd className="k-num mt-0.5 text-fog-100">{formatPaiseShort(t.unit_price_paise)}/{t.unit}</dd></div>
      <div><dt className="k-label">Total</dt><dd className="k-num mt-0.5 font-semibold text-fog-100">{formatPaiseShort(t.total_paise)}</dd></div>
    </dl>
  );
}

// `inline`: shown inside another page (the counter) as a <section>, so the Decisions page stays the one place with decision <article>s.
// `compact`: a one-line history row (title, applied order, date, status) that expands to the full record; for decided decisions only.
export function DecisionCard({ d, biz, onChanged, review = false, inline = false, compact = false }: { d: Decision; biz: string; onChanged: (d?: Decision) => void; review?: boolean; inline?: boolean; compact?: boolean }) {
  const Root = inline ? 'section' : 'article';
  const [open, setOpen] = useState(false);
  const [mode, setMode] = useState<Mode>('none');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const [note, setNote] = useState('');
  const [qty, setQty] = useState(String(d.proposal.qty_milli / 1000));
  const [price, setPrice] = useState(String(d.proposal.unit_price_paise / 100));
  const [showHist, setShowHist] = useState(review);
  // The exact version and terms on screen when "Confirm" was opened: they are what is displayed AND what is sent.
  const [snap, setSnap] = useState<Snapshot | null>(null);
  // One key per user intent; reused if the same request is retried, dropped when it succeeds or the inputs change.
  const keys = useRef<Record<string, string>>({});
  const keyFor = (name: string) => (keys.current[name] ??= newKey());

  const active = isActive(d);
  const p = d.proposal;
  const agree = agreementInfo(d);
  const blocked = confirmBlockedReason(d);
  // the decision changed (new version or terms) while the approval panel was open: that approval no longer applies
  const snapChanged = !!snap && (snap.version !== d.version || !sameTerms(snap.terms, p));
  const byUtterance = new Map(d.evidence.map((e) => [e.utterance_id, e]));

  async function run(name: string, fn: (key: string) => Promise<{ decision: Decision } | { decision: Decision; order: unknown }>) {
    if (busy) return;
    setBusy(true); setErr('');
    try {
      const r = await fn(keyFor(name));
      delete keys.current[name];
      setMode('none'); setNote(''); setSnap(null);
      onChanged(r.decision);
    } catch (e) {
      setErr(errorText(e));
      const status = (e as { status?: number }).status;
      // refresh so the server's current state is shown; a refused approval needs a fresh look (and a fresh key)
      if (status === 409 || status === 422) { delete keys.current[name]; setSnap(null); if (name === 'confirm') setMode('none'); onChanged(); }
    } finally { setBusy(false); }
  }

  function openConfirm() { setErr(''); setSnap({ version: d.version, terms: { ...p } }); setMode('confirm'); }

  const editedQty = parseQtyInput(qty);
  const editedPrice = positivePaise(parseRupeesInput(price));
  const editMsg = editError(qty, price, editedQty, editedPrice);

  const cancel = () => { setSnap(null); setMode('none'); };
  const conf = d.confidence !== null ? Math.round(d.confidence * 100) : null;

  const uncertaintyEl = d.uncertainty.length > 0 && (
    <ul className="mt-2 space-y-0.5 pl-3.5 text-xs text-amberx/90" aria-label="Why Kaira is unsure">
      {d.uncertainty.map((u, i) => <li key={i} className="list-disc">{u}</li>)}
    </ul>
  );
  const priceEl = d.price_history?.length > 0 && (
    <section className="k-inset mt-3 px-3.5 py-3" aria-label="Price changes" data-testid="price-history">
      <p className="k-label mb-1.5">Price changes</p>
      <ol className="space-y-1.5 text-sm">
        {d.price_history.map((c, i) => {
          const said = byUtterance.get((c.action === 'revision_accepted' ? c.accepted_utterance_id : c.utterance_id) ?? -1);
          return (
            <li key={i}>
              <span className="text-fog-100">{priceChangeText(c, p.unit)}</span>
              <span className="text-xs text-fog-500"> · {formatDateTime(c.at)}</span>
              {said && <span className="block text-xs text-fog-500">Heard: &ldquo;{said.text}&rdquo;</span>}
            </li>
          );
        })}
      </ol>
    </section>
  );
  const clarEl = d.clarifications?.length > 0 && (
    <section className="mt-3 rounded-k-sm border border-amberx/25 bg-amberx/[0.05] px-3.5 py-3" aria-label="Open questions about this sale">
      <p className="mb-1.5 text-2xs font-medium uppercase tracking-[0.06em] text-amberx">Heard after the sale was recorded</p>
      <ul className="space-y-1.5 text-sm">
        {d.clarifications.map((c, i) => (
          <li key={i}>{c.text ? <>&ldquo;{c.text}&rdquo; </> : null}<span className="text-xs text-fog-500">{formatDateTime(c.at)}</span>
            <span className="block text-xs text-fog-300">{c.note ?? 'The price was revised after the sale was recorded; nothing was changed.'}</span></li>
        ))}
      </ul>
    </section>
  );
  const evidenceEl = d.evidence.length > 0 && (
    <div className="k-inset mt-3 px-3.5 py-3">
      <p className="k-label mb-2">Evidence</p>
      <ul className="space-y-1.5 border-l-2 border-white/10 pl-3 text-sm">
        {d.evidence.map((e, i) => (
          <li key={i} className="leading-snug">
            <span className="mr-1.5 text-xs text-fog-500">{formatMs(e.start_ms) ? `${formatMs(e.start_ms)} · ` : ''}{e.speaker_role === 'unknown' ? 'unknown speaker (voice not confidently matched)' : e.speaker_role}</span>
            <span className="text-fog-200">{e.text}</span>
          </li>
        ))}
      </ul>
    </div>
  );
  const staleEl = d.status === 'stale' && <p className="mt-3 text-sm text-redx">Stale{d.stale_reason ? `: ${d.stale_reason}` : ': stock or price changed since Kaira proposed this'}, so it was not recorded. Stock and revenue are unchanged.</p>;
  const noteEl = d.note && d.status !== 'stale' && <p className="mt-2 text-sm text-fog-300">Note: {d.note}</p>;

  if (compact) {
    // History row: everything a glance needs on one line; the full record (evidence, reasons, price changes, audit trail) on demand.
    const decidedAt = d.decided_at ?? d.created_at;
    const detailId = `decision-${d.id}-detail`;
    return (
      <article className="px-3 py-2.5 sm:px-4" aria-label={describeSale(p)} data-agreement={d.agreement}>
        <header className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <h3 className="min-w-0 flex-1 basis-60 text-sm font-medium leading-snug text-fog-100">
            <button type="button" className="k-trans flex w-full items-start gap-1.5 rounded py-0.5 text-left hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-glow/40"
              aria-expanded={open} aria-controls={detailId} onClick={() => setOpen((o) => !o)}>
              <ChevronRight size={14} aria-hidden className={`mt-[3px] shrink-0 text-fog-500 transition-transform ${open ? 'rotate-90' : ''}`} />
              <span className="min-w-0 break-words">{describeSale(p)}</span>
            </button>
          </h3>
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 pl-5 text-xs text-fog-500 sm:pl-0">
            {d.status === 'confirmed' && d.applied_order_id ? <span className="k-num text-okx/90">Applied as order {d.applied_order_id}</span> : null}
            <time className="k-num" dateTime={decidedAt}>{formatDateTime(decidedAt)}</time>
            <Badge tone={STATUS_TONE[d.status] ?? 'slate'}>{STATUS_LABEL[d.status] ?? d.status}</Badge>
          </div>
        </header>
        {open && (
          <div id={detailId} className="pb-1.5 pl-5">
            <p className="mt-1 text-xs text-fog-500">
              Version {d.version} · proposed {formatDateTime(d.created_at)}
              {conf !== null && <> · Kaira {conf}% sure</>}
              {d.decided_by && <> · decided by {d.decided_by}</>}
            </p>
            {uncertaintyEl}
            {priceEl}
            {clarEl}
            {evidenceEl}
            {staleEl}
            {noteEl}
            {d.history.length > 0 && (
              <div className="mt-3">
                <p className="k-label mb-1.5">History</p>
                <ul className="space-y-1 border-l border-white/10 pl-3 text-xs text-fog-300">
                  {d.history.map((h, i) => (
                    <li key={i}>{historyText(h)}{h.actor ? ` · ${h.actor}` : ''}{h.at ? ` · ${formatDateTime(h.at)}` : ''}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}
      </article>
    );
  }

  return (
    <Root className={`k-panel p-4 sm:p-5 ${d.status === 'confirmed' ? 'border-okx/25' : ''}`} aria-label={describeSale(p)} data-agreement={d.agreement} data-testid={inline ? 'counter-decision' : undefined}>
      <header className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between sm:gap-3">
        <div className="min-w-0 sm:flex-1">
          <h3 className="break-words text-[0.9375rem] font-semibold leading-snug text-fog-100">{describeSale(p)}</h3>
          <p className="mt-1 text-xs text-fog-500">
            Version {d.version} · {formatDateTime(d.created_at)}
            {conf !== null && <span className={conf < 50 ? 'text-amberx/80' : undefined} title="How sure Kaira is that it understood the deal"> · Kaira {conf}% sure</span>}
          </p>
        </div>
        <div className="order-first flex flex-wrap items-center gap-1.5 sm:order-none sm:shrink-0">
          {agree && <Badge tone={agree.tone} title={agree.explain}><span data-testid="agreement-badge">{agree.label}</span></Badge>}
          <Badge tone={STATUS_TONE[d.status] ?? 'slate'}>{STATUS_LABEL[d.status] ?? d.status}</Badge>
        </div>
      </header>

      {agree && active && <p className="mt-3 rounded-k-sm border border-amberx/25 bg-amberx/[0.07] px-3 py-2 text-sm text-amberx" data-testid="agreement-explain">{agree.explain}</p>}
      {review && <Terms t={p} label="Exactly what will be recorded" boxed />}
      {d.status === 'deferred' && <p className="mt-3 text-sm text-fog-300">Kept for later, inventory unchanged. Nothing is recorded until you confirm.</p>}
      {active && d.question && <p className="mt-3 border-l-2 border-amberx/50 pl-3 text-[0.9375rem] leading-snug text-fog-100">{d.question}</p>}
      {uncertaintyEl}
      {priceEl}
      {clarEl}
      {evidenceEl}

      {d.status === 'confirmed' && (
        <p className="mt-3 flex items-center gap-2 rounded-k-sm border border-okx/25 bg-okx/[0.07] px-3 py-2 text-sm text-okx">
          <Check size={15} strokeWidth={2.5} aria-hidden className="shrink-0" />
          <span>Applied{d.applied_order_id ? ` as order ${d.applied_order_id}` : ''}{d.decided_by ? ` by ${d.decided_by}` : ''}.</span>
        </p>
      )}
      {staleEl}
      {noteEl}

      {active && mode === 'none' && (
        <div className="mt-4 flex flex-wrap items-center gap-2">
          {blocked
            ? <p className="w-full text-sm text-redx" data-testid="confirm-blocked">{blocked}</p>
            : <Button variant="primary" disabled={busy} onClick={openConfirm}>Confirm</Button>}
          <Button disabled={busy} onClick={() => { setQty(String(p.qty_milli / 1000)); setPrice(String(p.unit_price_paise / 100)); setMode('edit'); }}>Edit</Button>
          <Button disabled={busy} onClick={() => setMode('clarify')}>Ask for clarification</Button>
          {d.status !== 'deferred' && <Button variant="ghost" disabled={busy} onClick={() => void run('defer', (k) => api.defer(biz, d.id, k))}>Not now</Button>}
          <Button variant="danger" className="sm:ml-auto" disabled={busy} onClick={() => setMode('reject')}>Reject</Button>
        </div>
      )}

      {active && mode === 'confirm' && snap && (
        <div className="mt-4 rounded-k-sm border border-glow/30 bg-glow/[0.05] p-3.5" data-testid="confirm-panel">
          {snapChanged ? (
            <>
              <p role="alert" className="text-sm text-redx">This decision changed while you were reviewing it (now version {d.version}). Your approval of the earlier terms no longer applies; review the new terms.</p>
              <div className="mt-3"><Button onClick={cancel}>Review again</Button></div>
            </>
          ) : blocked ? (
            <>
              <p role="alert" className="text-sm text-redx">{blocked}</p>
              <div className="mt-3"><Button variant="ghost" onClick={cancel}>Back</Button></div>
            </>
          ) : (
            <>
              <p className="text-sm font-medium text-fog-100">{d.requires_explicit_terms
                ? 'The customer did not agree to this price. You are approving exactly these terms yourself:'
                : 'You are about to approve exactly this:'}</p>
              <Terms t={snap.terms} label="Terms you are approving" />
              <p className="mt-3 text-xs text-fog-500">{formatQty(snap.terms.qty_milli, snap.terms.unit)} of {snap.terms.product_name} at {formatPaiseShort(snap.terms.unit_price_paise)} per {snap.terms.unit}, total {formatPaiseShort(snap.terms.total_paise)} (version {snap.version}).</p>
              <p className="mt-1 text-xs text-fog-500">Stock will drop by {formatQty(snap.terms.qty_milli, snap.terms.unit)} and {formatPaiseShort(snap.terms.total_paise)} will be added to revenue.</p>
              <div className="mt-3 flex flex-wrap gap-2">
                <Button variant="primary" disabled={busy} aria-busy={busy} onClick={() => void run('confirm', (k) => api.confirm(biz, d.id, k, snap.version, snap.terms))}>
                  {busy ? 'Recording…' : d.requires_explicit_terms ? 'Yes, record at these terms' : 'Yes, record this sale'}
                </Button>
                <Button variant="ghost" disabled={busy} onClick={cancel}>Back</Button>
              </div>
            </>
          )}
        </div>
      )}

      {active && mode === 'edit' && (
        <div className="k-inset mt-4 space-y-3 p-3.5">
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label={`Quantity (${p.unit})`}><input className={inputCls} inputMode="decimal" maxLength={12} value={qty} onChange={(e) => { setQty(e.target.value); delete keys.current.edit; }} /></Field>
            <Field label={`Price per ${p.unit} (₹)`}><input className={inputCls} inputMode="decimal" maxLength={12} value={price} onChange={(e) => { setPrice(e.target.value); delete keys.current.edit; }} /></Field>
          </div>
          {editMsg && <p role="alert" className="text-sm text-redx">{editMsg}</p>}
          {!editMsg && editedQty && editedPrice !== null && <p className="text-sm text-fog-300">New total: {formatPaiseShort(lineTotalPaise(editedQty, editedPrice))}. This creates a new version that still needs confirming.</p>}
          <div className="flex flex-wrap gap-2">
            <Button variant="primary" disabled={busy || !!editMsg}
              onClick={() => void run('edit', (k) => api.edit(biz, d.id, k, d.version, { qty_milli: editedQty!, unit_price_paise: editedPrice! }))}>{busy ? 'Saving…' : 'Save new version'}</Button>
            <Button variant="ghost" disabled={busy} onClick={() => setMode('none')}>Cancel</Button>
          </div>
        </div>
      )}

      {active && (mode === 'clarify' || mode === 'reject') && (
        <div className={`mt-4 space-y-3 p-3.5 ${mode === 'reject' ? 'rounded-k-sm border border-redx/25 bg-redx/[0.04]' : 'k-inset'}`}>
          <Field label={mode === 'clarify' ? 'What needs clarifying?' : 'Reason (optional)'}>
            <textarea className={inputCls} rows={2} maxLength={mode === 'clarify' ? 500 : 300} value={note} onChange={(e) => { setNote(e.target.value); delete keys.current[mode]; }} />
          </Field>
          <div className="flex flex-wrap gap-2">
            {mode === 'clarify'
              ? <Button variant="primary" disabled={busy || !note.trim()} onClick={() => void run('clarify', (k) => api.clarify(biz, d.id, k, note.trim()))}>Send</Button>
              : <Button variant="danger" disabled={busy} onClick={() => void run('reject', (k) => api.reject(biz, d.id, k, note.trim() || undefined))}>Reject sale</Button>}
            <Button variant="ghost" disabled={busy} onClick={() => setMode('none')}>Cancel</Button>
          </div>
        </div>
      )}

      {err && <p role="alert" className="mt-3 rounded-k-sm border border-redx/30 bg-redx/[0.08] px-3 py-2 text-sm text-redx">{err}</p>}

      {d.history.length > 0 && (
        <div className="mt-3 border-t border-white/[0.06] pt-2.5">
          <button type="button" className="k-trans rounded text-xs text-fog-500 hover:text-fog-200" aria-expanded={showHist} onClick={() => setShowHist((s) => !s)}>{showHist ? 'Hide' : 'Show'} history ({d.history.length})</button>
          {showHist && (
            <ul className="mt-2 space-y-1 border-l border-white/10 pl-3 text-xs text-fog-300">
              {d.history.map((h, i) => (
                <li key={i}>{historyText(h)}{h.actor ? ` · ${h.actor}` : ''}{h.at ? ` · ${formatDateTime(h.at)}` : ''}</li>
              ))}
            </ul>
          )}
        </div>
      )}
    </Root>
  );
}

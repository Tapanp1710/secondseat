'use client';
import { useRef, useState } from 'react';
import { api, errorText, newKey, type Decision } from '@/lib/api';
import { describeSale, formatDateTime, formatMs, formatPaiseShort, formatQty, lineTotalPaise, parseQtyInput, parseRupeesInput } from '@/lib/format';
import { editError, positivePaise } from '@/lib/decisionForm';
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

export function DecisionCard({ d, biz, onChanged, review = false }: { d: Decision; biz: string; onChanged: (d?: Decision) => void; review?: boolean }) {
  const [mode, setMode] = useState<Mode>('none');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const [note, setNote] = useState('');
  const [qty, setQty] = useState(String(d.proposal.qty_milli / 1000));
  const [price, setPrice] = useState(String(d.proposal.unit_price_paise / 100));
  const [showHist, setShowHist] = useState(review);
  // One key per user intent; reused if the same request is retried, dropped when it succeeds or the inputs change.
  const keys = useRef<Record<string, string>>({});
  const keyFor = (name: string) => (keys.current[name] ??= newKey());

  const active = isActive(d);
  const p = d.proposal;

  async function run(name: string, fn: (key: string) => Promise<{ decision: Decision } | { decision: Decision; order: unknown }>) {
    setBusy(true); setErr('');
    try {
      const r = await fn(keyFor(name));
      delete keys.current[name];
      setMode('none'); setNote('');
      onChanged(r.decision);
    } catch (e) {
      setErr(errorText(e));
      const status = (e as { status?: number }).status;
      if (status === 409) { delete keys.current[name]; onChanged(); } // refresh: shows the server's current state
    } finally { setBusy(false); }
  }

  const editedQty = parseQtyInput(qty);
  const editedPrice = positivePaise(parseRupeesInput(price));
  const editMsg = editError(qty, price, editedQty, editedPrice);

  return (
    <article className="rounded-xl border border-ink-700 bg-ink-850 p-4" aria-label={describeSale(p)}>
      <header className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <h3 className="break-words text-base text-fog-100">{describeSale(p)}</h3>
          <p className="mt-0.5 text-xs text-fog-500">Version {d.version} · {formatDateTime(d.created_at)}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {d.confidence !== null && <Badge tone={d.confidence >= 0.8 ? 'green' : d.confidence >= 0.5 ? 'amber' : 'red'} title="How sure Sunday is that it understood the deal">Confidence {Math.round(d.confidence * 100)}%</Badge>}
          <Badge tone={STATUS_TONE[d.status] ?? 'slate'}>{STATUS_LABEL[d.status] ?? d.status}</Badge>
        </div>
      </header>

      {review && (
        <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2 rounded-lg bg-ink-900 p-3 text-sm sm:grid-cols-4" aria-label="Exactly what will be recorded">
          <div><dt className="text-xs text-fog-500">Product</dt><dd className="break-words text-fog-100">{p.product_name}</dd></div>
          <div><dt className="text-xs text-fog-500">Quantity</dt><dd className="text-fog-100">{formatQty(p.qty_milli, p.unit)}</dd></div>
          <div><dt className="text-xs text-fog-500">Unit price</dt><dd className="text-fog-100">{formatPaiseShort(p.unit_price_paise)}/{p.unit}</dd></div>
          <div><dt className="text-xs text-fog-500">Total</dt><dd className="text-fog-100">{formatPaiseShort(p.total_paise)}</dd></div>
        </dl>
      )}
      {d.status === 'deferred' && <p className="mt-3 text-sm text-fog-300">Kept for later, inventory unchanged. Nothing is recorded until you confirm.</p>}
      {active && d.question && <p className="mt-3 text-sm text-amberx">{d.question}</p>}
      {d.uncertainty.length > 0 && (
        <ul className="mt-2 list-inside list-disc text-sm text-amberx" aria-label="Why Sunday is unsure">
          {d.uncertainty.map((u, i) => <li key={i}>{u}</li>)}
        </ul>
      )}

      {d.evidence.length > 0 && (
        <div className="mt-3 rounded-lg bg-ink-900 p-3">
          <p className="mb-1 text-xs uppercase tracking-wider text-fog-600">Evidence</p>
          <ul className="space-y-1 text-sm">
            {d.evidence.map((e, i) => (
              <li key={i}><span className="text-fog-500">{formatMs(e.start_ms) ? `${formatMs(e.start_ms)} · ` : ''}{e.speaker_role === 'unknown' ? 'unknown speaker (voice not confidently matched)' : e.speaker_role}:</span> {e.text}</li>
            ))}
          </ul>
        </div>
      )}

      {d.status === 'confirmed' && <p className="mt-3 text-sm text-okx">Applied{d.applied_order_id ? ` as order ${d.applied_order_id}` : ''}{d.decided_by ? ` by ${d.decided_by}` : ''}.</p>}
      {d.status === 'stale' && <p className="mt-3 text-sm text-redx">Stale: stock or price changed since Sunday proposed this, so it was not recorded. Stock and revenue are unchanged.</p>}
      {d.note && <p className="mt-2 text-sm text-fog-300">Note: {d.note}</p>}

      {active && mode === 'none' && (
        <div className="mt-4 flex flex-wrap gap-2">
          <Button variant="primary" onClick={() => setMode('confirm')}>Confirm</Button>
          <Button onClick={() => { setQty(String(p.qty_milli / 1000)); setPrice(String(p.unit_price_paise / 100)); setMode('edit'); }}>Edit</Button>
          <Button onClick={() => setMode('clarify')}>Ask for clarification</Button>
          {d.status !== 'deferred' && <Button disabled={busy} onClick={() => void run('defer', (k) => api.defer(biz, d.id, k))}>Not now</Button>}
          <Button variant="danger" onClick={() => setMode('reject')}>Reject</Button>
        </div>
      )}

      {active && mode === 'confirm' && (
        <div className="mt-4 rounded-lg border border-glow/40 bg-ink-900 p-3">
          <p className="text-sm">You are about to approve exactly this:</p>
          <p className="mt-1 break-words text-base text-fog-100">{describeSale(p)}</p>
          <p className="mt-1 text-xs text-fog-500">{formatQty(p.qty_milli, p.unit)} of {p.product_name} at {formatPaiseShort(p.unit_price_paise)} per {p.unit}, total {formatPaiseShort(p.total_paise)} (version {d.version}).</p>
          <p className="mt-1 text-xs text-fog-500">Stock will drop by {formatQty(p.qty_milli, p.unit)} and {formatPaiseShort(p.total_paise)} will be added to revenue.</p>
          <div className="mt-3 flex flex-wrap gap-2">
            <Button variant="primary" disabled={busy} onClick={() => void run('confirm', (k) => api.confirm(biz, d.id, k, d.version, p))}>{busy ? 'Recording…' : 'Yes, record this sale'}</Button>
            <Button variant="ghost" onClick={() => setMode('none')}>Back</Button>
          </div>
        </div>
      )}

      {active && mode === 'edit' && (
        <div className="mt-4 space-y-3 rounded-lg border border-ink-600 bg-ink-900 p-3">
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label={`Quantity (${p.unit})`}><input className={inputCls} inputMode="decimal" maxLength={12} value={qty} onChange={(e) => { setQty(e.target.value); delete keys.current.edit; }} /></Field>
            <Field label={`Price per ${p.unit} (₹)`}><input className={inputCls} inputMode="decimal" maxLength={12} value={price} onChange={(e) => { setPrice(e.target.value); delete keys.current.edit; }} /></Field>
          </div>
          {editMsg && <p role="alert" className="text-sm text-redx">{editMsg}</p>}
          {!editMsg && editedQty && editedPrice !== null && <p className="text-sm text-fog-300">New total: {formatPaiseShort(lineTotalPaise(editedQty, editedPrice))}. This creates a new version that still needs confirming.</p>}
          <div className="flex gap-2">
            <Button variant="primary" disabled={busy || !!editMsg}
              onClick={() => void run('edit', (k) => api.edit(biz, d.id, k, d.version, { qty_milli: editedQty!, unit_price_paise: editedPrice! }))}>Save new version</Button>
            <Button variant="ghost" onClick={() => setMode('none')}>Cancel</Button>
          </div>
        </div>
      )}

      {active && (mode === 'clarify' || mode === 'reject') && (
        <div className="mt-4 space-y-3 rounded-lg border border-ink-600 bg-ink-900 p-3">
          <Field label={mode === 'clarify' ? 'What needs clarifying?' : 'Reason (optional)'}>
            <textarea className={inputCls} rows={2} maxLength={mode === 'clarify' ? 500 : 300} value={note} onChange={(e) => { setNote(e.target.value); delete keys.current[mode]; }} />
          </Field>
          <div className="flex gap-2">
            {mode === 'clarify'
              ? <Button variant="primary" disabled={busy || !note.trim()} onClick={() => void run('clarify', (k) => api.clarify(biz, d.id, k, note.trim()))}>Send</Button>
              : <Button variant="danger" disabled={busy} onClick={() => void run('reject', (k) => api.reject(biz, d.id, k, note.trim() || undefined))}>Reject sale</Button>}
            <Button variant="ghost" onClick={() => setMode('none')}>Cancel</Button>
          </div>
        </div>
      )}

      {err && <p role="alert" className="mt-3 rounded-lg border border-redx/40 bg-redx/10 px-3 py-2 text-sm text-redx">{err}</p>}

      {d.history.length > 0 && (
        <div className="mt-3">
          <button className="text-xs text-fog-500 hover:text-fog-100" aria-expanded={showHist} onClick={() => setShowHist((s) => !s)}>{showHist ? 'Hide' : 'Show'} history ({d.history.length})</button>
          {showHist && (
            <ul className="mt-2 space-y-1 border-l border-ink-600 pl-3 text-xs text-fog-300">
              {d.history.map((h, i) => (
                <li key={i}>{String(h.kind ?? h.type ?? 'event')}{h.actor ? ` · ${h.actor}` : ''}{h.at ? ` · ${formatDateTime(h.at)}` : ''}{h.note ? ` · ${h.note}` : ''}</li>
              ))}
            </ul>
          )}
        </div>
      )}
    </article>
  );
}

'use client';
import { useState } from 'react';
import { api, type Epistemic, type MemoryItem } from '@/lib/api';
import { useAsync } from '@/lib/hooks';
import { atLeast } from '@/lib/roles';
import { useAuth } from './AuthProvider';
import { Async, Badge, Drawer, ErrorBox, EvidenceChips } from './ui';
import { formatDate, titleCase, toText } from '@/lib/format';

const kindTone: Record<string, 'indigo' | 'amber' | 'emerald' | 'slate' | 'red'> = {
  decision: 'indigo', meeting: 'slate', commitment: 'amber', event: 'emerald', note: 'indigo',
};

const EPISTEMIC: Record<Epistemic, { label: string; tone: 'emerald' | 'indigo' | 'amber' | 'slate'; help: string }> = {
  observed: { label: 'Observed', tone: 'emerald', help: 'Backed by cited records' },
  stated: { label: 'Stated', tone: 'indigo', help: 'Someone said or wrote this' },
  inferred: { label: 'Inferred', tone: 'amber', help: 'Derived by reasoning, not directly recorded' },
  unverified: { label: 'Unverified', tone: 'slate', help: 'Not yet checked' },
};

export function EpistemicBadge({ status }: { status?: Epistemic | null }) {
  if (!status) return null;
  const e = EPISTEMIC[status];
  return <span title={e.help}><Badge tone={e.tone}>{e.label}</Badge></span>;
}

export function MemoryList({ items, onSelect }: { items: MemoryItem[]; onSelect?: (m: MemoryItem) => void }) {
  return (
    <ul className="divide-y divide-slate-100" data-testid="memory-list">
      {items.map((m) => (
        <li key={`${m.kind}-${m.id}`} className="py-3">
          <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
            <Badge tone={kindTone[m.kind] ?? 'slate'}>{titleCase(m.kind === 'note' && m.category ? `${m.category} note` : m.kind)}</Badge>
            <EpistemicBadge status={m.epistemic_status} />
            <span>{formatDate(m.occurred_at)}</span>
            {m.department && <span>· {m.department}</span>}
            {m.author && <span>· by {m.author}</span>}
          </div>
          {onSelect ? (
            <button className="mt-1 text-left text-sm font-medium text-indigo-700 hover:underline" onClick={() => onSelect(m)}>{m.title}</button>
          ) : <p className="mt-1 text-sm font-medium">{m.title}</p>}
          <p className="mt-0.5 line-clamp-2 text-sm text-slate-600">{m.description}</p>
        </li>
      ))}
    </ul>
  );
}

function evidenceList(v: unknown) {
  return Array.isArray(v) ? (v as { table: string; label: string; value?: string | number }[]).filter((e) => e && typeof e === 'object' && 'table' in e)
    .map((e) => ({ ...e, label: e.label ?? String((e as { id?: unknown }).id ?? '') })) : [];
}

function CorrectNote({ item, onDone }: { item: MemoryItem; onDone: (m: MemoryItem) => void }) {
  const [body, setBody] = useState(item.description);
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [confirmRetract, setConfirmRetract] = useState(false);
  const [err, setErr] = useState<Error | null>(null);
  const id = String(item.id).replace(/^note:/, '');
  async function submit(retract: boolean) {
    setBusy(true); setErr(null);
    try {
      const r = retract ? await api.retractNote(id, reason) : await api.correctNote(id, { reason, body });
      onDone(r.item);
    } catch (e) { setErr(e as Error); } finally { setBusy(false); }
  }
  return (
    <div className="space-y-2 rounded-md border border-slate-200 p-3" data-testid="note-correct">
      <p className="text-xs text-slate-500">Corrections never edit the original. A new version is recorded and the old one stays in the history.</p>
      <label htmlFor="note-body" className="label">Corrected text</label>
      <textarea id="note-body" className="input min-h-20" maxLength={4000} value={body} onChange={(e) => setBody(e.target.value)} />
      <label htmlFor="note-reason" className="label">Reason (required)</label>
      <input id="note-reason" className="input" maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} />
      <div className="flex gap-2">
        <button className="btn-primary" disabled={busy || reason.trim().length < 3 || !body.trim()} onClick={() => submit(false)}>Record correction</button>
        <button className="btn-secondary" disabled={busy || reason.trim().length < 3} onClick={() => setConfirmRetract(true)}>Retract note</button>
      </div>
      {confirmRetract && (
        <div role="alertdialog" aria-label="Confirm retraction" className="rounded-md border border-amber-200 bg-amber-50 p-2 text-xs text-amber-900" data-testid="retract-confirm">
          <p>Retract this note? It stops counting as organisational memory; the original stays in the history.</p>
          <div className="mt-2 flex flex-wrap gap-2">
            <button className="btn-primary !py-1" disabled={busy} onClick={() => void submit(true)}>{busy ? 'Retracting…' : 'Confirm retraction'}</button>
            <button className="btn-secondary !py-1" disabled={busy} onClick={() => setConfirmRetract(false)}>Cancel</button>
          </div>
        </div>
      )}
      {err && <ErrorBox error={err} />}
    </div>
  );
}

export function MemoryDrawer({ item, onClose, onSelect }: { item: MemoryItem | null; onClose: () => void; onSelect?: (m: MemoryItem) => void }) {
  const { user } = useAuth();
  const state = useAsync(() => api.memoryItem(item!.id), [item?.id, item?.kind], !!item);
  const [correcting, setCorrecting] = useState(false);
  const isNote = item?.kind === 'note';
  const current = state.data?.item;
  return (
    <Drawer open={!!item} onClose={() => { setCorrecting(false); onClose(); }} title={item?.title ?? ''}>
      {item && (
        <div className="space-y-4 text-sm">
          <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
            <Badge tone={kindTone[item.kind] ?? 'slate'}>{titleCase(item.kind)}</Badge>
            <EpistemicBadge status={item.epistemic_status} />
            <span>{formatDate(item.occurred_at)}</span>{item.department && <span>· {item.department}</span>}
            {current?.superseded && <Badge tone="amber">Superseded</Badge>}
            {current?.retracted && <Badge tone="red">Retraction</Badge>}
          </div>
          <p className="whitespace-pre-wrap text-slate-700">{item.description}</p>
          {item.outcome && <div><h3 className="text-xs font-semibold uppercase text-slate-500">Outcome</h3><p>{item.outcome}</p></div>}
          {isNote && current && (
            <dl className="grid grid-cols-2 gap-2 text-xs">
              <div><dt className="text-slate-500">Author</dt><dd>{current.author}</dd></div>
              <div><dt className="text-slate-500">Confidence</dt><dd>{Math.round((current.confidence ?? 0) * 100)}%</dd></div>
              <div><dt className="text-slate-500">Valid</dt><dd>{current.valid_from ? formatDate(current.valid_from) : 'open'} → {current.valid_until ? formatDate(current.valid_until) : 'open'}</dd></div>
              <div><dt className="text-slate-500">Visible to</dt><dd>{current.min_role ?? 'viewer'} and above</dd></div>
            </dl>
          )}
          {!!item.entities && toText(item.entities) !== '' && toText(item.entities) !== '[]' && toText(item.entities) !== '{}' && (
            <div><h3 className="text-xs font-semibold uppercase text-slate-500">Entities</h3><p className="break-words text-slate-700">{toText(item.entities)}</p></div>
          )}
          {evidenceList(item.evidence).length > 0 && (
            <div><h3 className="text-xs font-semibold uppercase text-slate-500">Evidence</h3><EvidenceChips evidence={evidenceList(item.evidence) as never} /></div>
          )}
          <p className="text-xs text-slate-400">Source: {item.source_table} #{item.source_id}</p>

          {isNote && state.data?.history && state.data.history.length > 1 && (
            <div>
              <h3 className="mb-1 text-xs font-semibold uppercase text-slate-500">Version history</h3>
              <ol className="space-y-1 border-l border-slate-200 pl-3 text-xs" data-testid="note-history">
                {state.data.history.map((h) => (
                  <li key={String(h.id)}>
                    <button className="font-medium text-indigo-700 hover:underline" onClick={() => onSelect?.(h)}>{formatDate(h.occurred_at)} · {h.author}</button>
                    {h.retracted && <span className="ml-1 text-red-700">(retraction)</span>}
                    <p className="line-clamp-2 text-slate-600">{h.description}</p>
                  </li>
                ))}
              </ol>
            </div>
          )}
          {isNote && current && !current.superseded && !current.retracted && atLeast(user?.role, 'analyst') && (
            correcting ? <CorrectNote item={item} onDone={(m) => { setCorrecting(false); onSelect?.(m); }} />
              : <button className="btn-secondary" onClick={() => setCorrecting(true)}>Correct or retract…</button>
          )}

          <div>
            <h3 className="mb-1 text-xs font-semibold uppercase text-slate-500">Linked items</h3>
            <Async state={state} isEmpty={(d) => d.linked.length === 0}>
              {(d) => <MemoryList items={d.linked} onSelect={onSelect} />}
            </Async>
          </div>
        </div>
      )}
    </Drawer>
  );
}

const CATEGORIES = ['fact', 'decision', 'preference', 'commitment', 'responsibility', 'event', 'lesson', 'policy', 'relationship', 'pattern', 'question'];

export function AddNoteForm({ onCreated }: { onCreated: (m: MemoryItem, conflicts: { id: string; title: string }[]) => void }) {
  const { user } = useAuth();
  const [open, setOpen] = useState(false);
  const [f, setF] = useState({ category: 'fact', epistemic_status: 'stated' as Epistemic, confidence: 0.6, title: '', body: '',
                               department: '', valid_until: '', evidence: '' });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<Error | null>(null);
  if (!atLeast(user?.role, 'analyst')) return null;
  if (!open) return <button className="btn-primary" onClick={() => setOpen(true)}>Add to memory</button>;

  // Evidence as "table:id" pairs, e.g. "decisions:122, purchase_orders:PO-0467" — the server checks every one exists.
  const evidence = f.evidence.split(',').map((x) => x.trim()).filter(Boolean).map((x) => {
    const [table, ...rest] = x.split(':'); return { table: table.trim(), id: rest.join(':').trim() };
  });
  async function submit() {
    setBusy(true); setErr(null);
    try {
      const r = await api.createNote({
        category: f.category, epistemic_status: f.epistemic_status, confidence: f.confidence, title: f.title.trim(), body: f.body.trim(),
        department: f.department.trim() || undefined, valid_until: f.valid_until || undefined, evidence,
      });
      onCreated(r.item, r.possible_conflicts ?? []);
      setOpen(false); setF({ ...f, title: '', body: '', evidence: '' });
    } catch (e) { setErr(e as Error); } finally { setBusy(false); }
  }
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  return (
    <div className="card space-y-3 p-4" data-testid="add-note">
      <div className="grid gap-3 sm:grid-cols-3">
        <div><label className="label" htmlFor="n-cat">Category</label>
          <select id="n-cat" className="input" value={f.category} onChange={set('category')}>{CATEGORIES.map((c) => <option key={c} value={c}>{titleCase(c)}</option>)}</select></div>
        <div><label className="label" htmlFor="n-eps">How do we know?</label>
          <select id="n-eps" className="input" value={f.epistemic_status} onChange={set('epistemic_status')}>
            {(Object.keys(EPISTEMIC) as Epistemic[]).map((k) => <option key={k} value={k}>{EPISTEMIC[k].label} — {EPISTEMIC[k].help}</option>)}
          </select></div>
        <div><label className="label" htmlFor="n-conf">Confidence ({Math.round(f.confidence * 100)}%)</label>
          <input id="n-conf" type="range" min={0} max={1} step={0.05} className="w-full" value={f.confidence}
                 onChange={(e) => setF({ ...f, confidence: Number(e.target.value) })} /></div>
      </div>
      <div><label className="label" htmlFor="n-title">Title</label><input id="n-title" className="input" maxLength={200} value={f.title} onChange={set('title')} /></div>
      <div><label className="label" htmlFor="n-body">Details</label><textarea id="n-body" className="input min-h-20" maxLength={4000} value={f.body} onChange={set('body')} /></div>
      <div className="grid gap-3 sm:grid-cols-3">
        <div><label className="label" htmlFor="n-dept">Department</label><input id="n-dept" className="input" maxLength={60} value={f.department} onChange={set('department')} /></div>
        <div><label className="label" htmlFor="n-until">Valid until (optional)</label><input id="n-until" type="date" className="input" value={f.valid_until} onChange={set('valid_until')} /></div>
        <div><label className="label" htmlFor="n-ev">Evidence (table:id, …)</label><input id="n-ev" className="input" placeholder="decisions:122" value={f.evidence} onChange={set('evidence')} /></div>
      </div>
      {f.epistemic_status === 'observed' && evidence.length === 0 && <p className="text-xs text-amber-700">An observed note must cite at least one record.</p>}
      <div className="flex gap-2">
        <button className="btn-primary" disabled={busy || f.title.trim().length < 3 || !f.body.trim()} onClick={submit}>Save note</button>
        <button className="btn-secondary" onClick={() => setOpen(false)}>Cancel</button>
      </div>
      {err && <ErrorBox error={err} />}
    </div>
  );
}

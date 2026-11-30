'use client';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Search } from 'lucide-react';
import { useBiz } from '@/components/BizContext';
import { MemoryBadge } from '@/components/MemoryBadge';
import { Button, Card, Empty, ErrorBox, Field, PageTitle, SkeletonList, inputCls } from '@/components/ui';
import { api, apiV2, errorText, type BizMemory, type MemoryItem } from '@/lib/api';
import { formatDateTime } from '@/lib/format';
import { conditionLabel, dataLabelText } from '@/lib/sunday';

// must match the API's memory kinds (routers/sunday_memory.py Kind)
const KINDS = ['', 'note', 'customer_preference', 'negotiation_outcome', 'supplier', 'owner_decision', 'transaction', 'inventory_change',
  'operational_issue', 'recurring_problem', 'approved_recommendation', 'decision_outcome', 'meeting'];
const STATUSES = ['', 'verified', 'user_provided', 'inferred', 'hypothesis', 'outdated'];
const STEP = 20;

const words = (k: string) => { const t = (k || '').replace(/_/g, ' '); return t ? t[0].toUpperCase() + t.slice(1) : t; };

function MeetingMemory() {
  const { id } = useBiz();
  const [q, setQ] = useState('');
  const [items, setItems] = useState<MemoryItem[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [asked, setAsked] = useState('');

  async function search(e?: React.FormEvent) {
    e?.preventDefault();
    if (!q.trim()) return;
    setBusy(true); setError('');
    try { const r = await api.memory(id, q.trim()); setItems(r.items); setAsked(q.trim()); }
    catch (err) { setError(errorText(err)); }
    finally { setBusy(false); }
  }
  return (
    <section aria-labelledby="mm-h" className="k-panel min-w-0 p-5">
      <h2 id="mm-h" className="text-sm font-semibold text-fog-200">Conversation memory</h2>
      <p className="mb-3 mt-0.5 text-xs text-fog-500">Search what was said and decided in recorded conversations and meetings.</p>
      <form onSubmit={search} className="flex gap-2" role="search">
        <input aria-label="Search conversation memory" className={inputCls} placeholder="e.g. potatoes, price, invoice" value={q} onChange={(e) => setQ(e.target.value)} />
        <Button type="submit" variant="primary" disabled={busy || !q.trim()}><Search size={14} aria-hidden /> Search</Button>
      </form>
      <div className="mt-3">
        {busy && <SkeletonList rows={3} />}
        {error && <ErrorBox message={error} onRetry={() => void search()} />}
        {!busy && items === null && !error && <Empty title="Search conversation memory" hint="Conversations, decisions, action items and summaries." />}
        {!busy && items && items.length === 0 && <Empty title={`Nothing found for "${asked}"`} hint="Try a product name, or record a conversation first." />}
        <ul className="k-rows" aria-live="polite">
          {!busy && items?.map((m, i) => (
            <li key={i} className="py-3">
              <p className="mb-1 flex flex-wrap items-baseline gap-x-2 text-xs text-fog-500">
                <span className="font-medium text-glow-soft">{words(m.kind)}</span>
                <span className="text-fog-300">{m.title}</span>
                <span className="k-num">{formatDateTime(m.at)}</span>
              </p>
              {m.kind === 'conditional_decision' ? <p className="text-xs text-amberx" data-testid="memory-condition">{conditionLabel(m.condition)} (not in force until confirmed)</p> : null}
              <p className="text-sm leading-relaxed text-fog-100">{m.text}</p>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}

function provenance(m: BizMemory): string {
  const parts: string[] = [];
  const src = m.source_label || (m.source_type ? `${m.source_type}${m.source_id !== null && m.source_id !== undefined ? ` ${m.source_id}` : ''}` : '');
  parts.push(src ? `Source: ${src}` : 'Source: not recorded');
  if (m.observed_at) parts.push(`observed ${formatDateTime(m.observed_at)}`);
  if (m.times_seen) parts.push(`seen ${m.times_seen}x`);
  if (typeof m.confidence === 'number') parts.push(`confidence ${Math.round(m.confidence * 100)}%`);
  if (m.valid_until) parts.push(`valid until ${formatDateTime(m.valid_until)}`);
  return parts.join(' · ');
}

function BusinessMemory({ side }: { side: React.ReactNode }) {
  const { id, isOwner } = useBiz();
  const [q, setQ] = useState('');
  const [kind, setKind] = useState('');
  const [status, setStatus] = useState('');
  const [items, setItems] = useState<BizMemory[] | null>(null);
  const [label, setLabel] = useState<string | undefined>();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [note, setNote] = useState('');
  const [subject, setSubject] = useState('');
  const [msg, setMsg] = useState('');
  const [busy, setBusy] = useState('');
  const [outdating, setOutdating] = useState<number | string | null>(null); // asks once before marking a fact outdated
  const [shown, setShown] = useState(STEP);
  const seq = useRef(0);

  const load = useCallback(async () => {
    const mine = ++seq.current;
    setLoading(true); setError('');
    try {
      const r = await apiV2.memories(id, { q: q.trim() || undefined, kind: kind || undefined, status: status || undefined, limit: 100 });
      if (mine !== seq.current) return;
      setItems(Array.isArray(r.items) ? r.items : []); setLabel(r.data_label);
    } catch (e) { if (mine === seq.current) setError(errorText(e)); }
    finally { if (mine === seq.current) setLoading(false); }
  }, [id, q, kind, status]);
  useEffect(() => { const t = setTimeout(() => void load(), q ? 250 : 0); return () => clearTimeout(t); }, [load, q]);

  async function run(name: string, fn: () => Promise<string | void>) {
    setBusy(name); setMsg(''); setError('');
    try { const m = await fn(); if (m) setMsg(m); await load(); } catch (e) { setError(errorText(e)); } finally { setBusy(''); }
  }
  const synth = dataLabelText(label);
  const small = '!min-h-[30px] !px-2.5 !py-1 text-xs';
  const textBtn = 'k-trans rounded px-1 py-1 text-xs font-medium text-fog-300 hover:text-fog-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-glow/40 disabled:opacity-50';

  return (
    <>
      <section aria-labelledby="bm-h" className="k-panel min-w-0 overflow-hidden">
        <div className="space-y-3 border-b border-white/[0.07] px-4 py-4 sm:px-5">
          <div className="flex flex-wrap items-start justify-between gap-3 md:flex-nowrap">
            <div className="min-w-0 flex-1">
              <h2 id="bm-h" className="text-sm font-semibold text-fog-200">Business memory{items && <span className="ml-2 font-normal text-fog-500 k-num">{items.length}</span>}</h2>
              <p className="mt-0.5 max-w-2xl text-xs text-fog-500">Facts Kaira keeps about your business. Inferred and hypothesis items are not verified until you verify them.</p>
            </div>
            {isOwner && <Button className="shrink-0" disabled={!!busy} onClick={() => void run('extract', async () => { const r = await apiV2.extractMemories(id); return `Extracted ${r.written} new ${r.written === 1 ? 'memory' : 'memories'} from recent activity.`; })}>{busy === 'extract' ? 'Extracting…' : 'Extract from recent activity'}</Button>}
          </div>
          {synth && <p className="rounded-k-sm border border-amberx/30 bg-amberx/[0.08] px-3 py-2 text-xs text-amberx">{synth}</p>}
          <div className="grid gap-2 sm:grid-cols-[minmax(0,1fr)_11rem_10rem]" role="search">
            <div className="relative">
              <Search size={14} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-fog-600" aria-hidden />
              <input aria-label="Search business memory" className={`${inputCls} pl-8`} placeholder="Search memories" value={q} onChange={(e) => { setQ(e.target.value); setShown(STEP); }} />
            </div>
            <select aria-label="Filter by kind" className={inputCls} value={kind} onChange={(e) => { setKind(e.target.value); setShown(STEP); }}>{KINDS.map((k) => <option key={k} value={k}>{k ? k.replace(/_/g, ' ') : 'All kinds'}</option>)}</select>
            <select aria-label="Filter by status" className={inputCls} value={status} onChange={(e) => { setStatus(e.target.value); setShown(STEP); }}>{STATUSES.map((k) => <option key={k} value={k}>{k ? k.replace('_', ' ') : 'All statuses'}</option>)}</select>
          </div>
          <div aria-live="polite">{msg && <p className="text-sm text-okx">{msg}</p>}</div>
          {error && <ErrorBox message={error} onRetry={() => void load()} />}
        </div>
        {loading && !items && <div className="p-4 sm:p-5"><SkeletonList rows={3} /></div>}
        {items && items.length === 0 && !error && <div className="p-4 sm:p-5"><Empty title="No business memories yet" hint="Add a note, or extract from recent activity." /></div>}
        <ul className="k-rows">
          {items?.slice(0, shown).map((m) => (
            <li key={m.id} className={`px-4 py-3 sm:px-5 ${m.status === 'outdated' ? 'opacity-60' : ''}`}>
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0 flex-1">
                  <p className="flex flex-wrap items-baseline gap-x-2 text-xs">
                    <span className="font-medium text-fog-200">{m.subject}</span>
                    <span className="text-fog-500">{words(m.kind)}</span>
                  </p>
                  <p className="mt-0.5 break-words text-sm leading-relaxed text-fog-100">{m.content}</p>
                </div>
                <span className="shrink-0 pt-0.5"><MemoryBadge status={m.status} /></span>
              </div>
              <div className="mt-0.5 flex items-center gap-3 text-2xs text-fog-500">
                <p className="min-w-0 flex-1 truncate" title={provenance(m)}>{provenance(m)}</p>
                {isOwner && m.status !== 'outdated' && outdating !== m.id && (
                  <span className="-my-1 flex shrink-0 items-center gap-1.5">
                    {m.status !== 'verified' && <button type="button" className={textBtn} disabled={!!busy} onClick={() => void run(`v${m.id}`, async () => { await apiV2.verifyMemory(id, m.id); })}>Verify</button>}
                    <button type="button" className={`${textBtn} hover:text-redx`} disabled={!!busy} onClick={() => setOutdating(m.id)}>Mark outdated</button>
                  </span>
                )}
              </div>
              {isOwner && m.status !== 'outdated' && outdating === m.id && (
                <div className="mt-2 flex flex-wrap items-center gap-2 text-xs" role="group" aria-label="Confirm mark outdated">
                  <span className="text-fog-300">No longer true? Kaira will stop using it.</span>
                  <Button variant="danger" className={small} disabled={!!busy} onClick={() => void run(`o${m.id}`, async () => { await apiV2.outdateMemory(id, m.id); setOutdating(null); })}>{busy === `o${m.id}` ? 'Saving…' : 'Yes, mark outdated'}</Button>
                  <Button variant="ghost" className={small} disabled={!!busy} onClick={() => setOutdating(null)}>Keep</Button>
                </div>
              )}
            </li>
          ))}
        </ul>
        {items && items.length > shown && (
          <div className="flex items-center justify-center gap-3 border-t border-white/[0.07] py-2.5">
            <span className="text-xs text-fog-500">Showing <span className="k-num">{shown}</span> of <span className="k-num">{items.length}</span></span>
            <Button variant="ghost" className="!min-h-[32px] text-xs" onClick={() => setShown((n) => n + STEP)}>Show more</Button>
          </div>
        )}
      </section>
      <div className="min-w-0 space-y-6">
      {isOwner && (
        <Card className="min-w-0">
          <h3 className="text-sm font-semibold text-fog-200">Add a note</h3>
          <p className="mb-3 mt-0.5 text-xs text-fog-500">Saved as user provided, with you as the source.</p>
          <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); void run('note', async () => { await apiV2.addNote(id, subject.trim(), note.trim()); setNote(''); setSubject(''); return 'Note saved as user provided.'; }); }}>
            <Field label="Subject"><input className={inputCls} value={subject} onChange={(e) => setSubject(e.target.value)} maxLength={120} /></Field>
            <Field label="Note"><textarea className={inputCls} rows={3} value={note} onChange={(e) => setNote(e.target.value)} maxLength={1000} /></Field>
            <Button type="submit" variant="primary" disabled={!subject.trim() || !note.trim() || !!busy}>{busy === 'note' ? 'Saving…' : 'Save note'}</Button>
          </form>
        </Card>
      )}
      {side}
      </div>
    </>
  );
}

export default function Memory() {
  return (
    <div>
      <PageTitle title="Memory" sub="What Kaira knows and where it came from" />
      <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_24rem]">
        <BusinessMemory side={<MeetingMemory />} />
      </div>
    </div>
  );
}

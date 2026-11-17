'use client';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Search } from 'lucide-react';
import { useBiz } from '@/components/BizContext';
import { MemoryBadge } from '@/components/MemoryBadge';
import { Badge, Button, Card, Empty, ErrorBox, Field, PageTitle, SkeletonList, inputCls } from '@/components/ui';
import { api, apiV2, errorText, type BizMemory, type MemoryItem } from '@/lib/api';
import { formatDateTime } from '@/lib/format';
import { conditionLabel, dataLabelText } from '@/lib/sunday';

// must match the API's memory kinds (routers/sunday_memory.py Kind)
const KINDS = ['', 'note', 'customer_preference', 'negotiation_outcome', 'supplier', 'owner_decision', 'transaction', 'inventory_change',
  'operational_issue', 'recurring_problem', 'approved_recommendation', 'decision_outcome', 'meeting'];
const STATUSES = ['', 'verified', 'user_provided', 'inferred', 'hypothesis', 'outdated'];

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
    <section aria-labelledby="mm-h" className="space-y-3">
      <h2 id="mm-h" className="text-base text-fog-100">Conversation memory</h2>
      <p className="text-sm text-fog-500">Search what was said and decided in recorded conversations and meetings.</p>
      <form onSubmit={search} className="flex gap-2" role="search">
        <input aria-label="Search conversation memory" className={inputCls} placeholder="e.g. potatoes, price, invoice" value={q} onChange={(e) => setQ(e.target.value)} />
        <Button type="submit" variant="primary" disabled={busy || !q.trim()}><Search size={14} aria-hidden /> Search</Button>
      </form>
      {busy && <SkeletonList rows={3} />}
      {error && <ErrorBox message={error} onRetry={() => void search()} />}
      {!busy && items === null && !error && <Empty title="Search conversation memory" hint="Conversations, decisions, action items and summaries." />}
      {!busy && items && items.length === 0 && <Empty title={`Nothing found for "${asked}"`} hint="Try a product name, or record a conversation first." />}
      <ul className="space-y-2" aria-live="polite">
        {!busy && items?.map((m, i) => (
          <li key={i} className="rounded-xl border border-ink-700 bg-ink-850 px-4 py-3">
            <div className="mb-1 flex flex-wrap items-center gap-2 text-xs text-fog-500">
              <Badge tone="blue">{m.kind.replace('_', ' ')}</Badge>
              <span>{m.title}</span><span>{formatDateTime(m.at)}</span>
            </div>
            {m.kind === 'conditional_decision' ? <p className="text-xs text-amberx" data-testid="memory-condition">{conditionLabel(m.condition)} (not in force until confirmed)</p> : null}
            <p className="text-sm">{m.text}</p>
          </li>
        ))}
      </ul>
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

function BusinessMemory() {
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

  return (
    <section aria-labelledby="bm-h" className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="bm-h" className="text-base text-fog-100">Business memory</h2>
        {isOwner && <Button disabled={!!busy} onClick={() => void run('extract', async () => { const r = await apiV2.extractMemories(id); return `Extracted ${r.written} new ${r.written === 1 ? 'memory' : 'memories'} from recent activity.`; })}>{busy === 'extract' ? 'Extracting…' : 'Extract from recent activity'}</Button>}
      </div>
      <p className="text-sm text-fog-500">Facts Sunday keeps about your business. Inferred and hypothesis items are not verified until you verify them.</p>
      {synth && <p className="rounded-lg border border-amberx/40 bg-amberx/10 px-3 py-2 text-xs text-amberx">{synth}</p>}
      <div className="grid gap-2 sm:grid-cols-[1fr_9rem_10rem]" role="search">
        <input aria-label="Search business memory" className={inputCls} placeholder="Search memories" value={q} onChange={(e) => setQ(e.target.value)} />
        <select aria-label="Filter by kind" className={inputCls} value={kind} onChange={(e) => setKind(e.target.value)}>{KINDS.map((k) => <option key={k} value={k}>{k ? k.replace(/_/g, ' ') : 'All kinds'}</option>)}</select>
        <select aria-label="Filter by status" className={inputCls} value={status} onChange={(e) => setStatus(e.target.value)}>{STATUSES.map((k) => <option key={k} value={k}>{k ? k.replace('_', ' ') : 'All statuses'}</option>)}</select>
      </div>
      <div aria-live="polite">{msg && <p className="text-sm text-okx">{msg}</p>}</div>
      {error && <ErrorBox message={error} onRetry={() => void load()} />}
      {loading && !items && <SkeletonList rows={3} />}
      {items && items.length === 0 && !error && <Empty title="No business memories yet" hint="Add a note, or extract from recent activity." />}
      <ul className="space-y-2">
        {items?.map((m) => (
          <li key={m.id} className={`rounded-xl border border-ink-700 bg-ink-850 px-4 py-3 ${m.status === 'outdated' ? 'opacity-60' : ''}`}>
            <div className="mb-1 flex flex-wrap items-center gap-2 text-xs text-fog-500">
              <MemoryBadge status={m.status} /><Badge>{m.kind}</Badge><span className="text-fog-300">{m.subject}</span>
            </div>
            <p className="break-words text-sm">{m.content}</p>
            <p className="mt-1 text-xs text-fog-500">{provenance(m)}</p>
            {isOwner && m.status !== 'outdated' && (
              <div className="mt-2 flex flex-wrap gap-2">
                {m.status !== 'verified' && <Button className="!py-1 text-xs" disabled={!!busy} onClick={() => void run(`v${m.id}`, async () => { await apiV2.verifyMemory(id, m.id); })}>Verify</Button>}
                {outdating === m.id ? (
                  <span className="flex flex-wrap items-center gap-2 text-xs" role="group" aria-label="Confirm mark outdated">
                    <span>No longer true? Sunday will stop using it.</span>
                    <Button variant="danger" className="!py-1 text-xs" disabled={!!busy} onClick={() => void run(`o${m.id}`, async () => { await apiV2.outdateMemory(id, m.id); setOutdating(null); })}>{busy === `o${m.id}` ? 'Saving…' : 'Yes, mark outdated'}</Button>
                    <Button variant="ghost" className="!py-1 text-xs" disabled={!!busy} onClick={() => setOutdating(null)}>Keep</Button>
                  </span>
                ) : <Button variant="danger" className="!py-1 text-xs" disabled={!!busy} onClick={() => setOutdating(m.id)}>Mark outdated</Button>}
              </div>
            )}
          </li>
        ))}
      </ul>
      {isOwner && (
        <Card>
          <h3 className="mb-2 text-sm text-fog-300">Add a note</h3>
          <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); void run('note', async () => { await apiV2.addNote(id, subject.trim(), note.trim()); setNote(''); setSubject(''); return 'Note saved as user provided.'; }); }}>
            <Field label="Subject"><input className={inputCls} value={subject} onChange={(e) => setSubject(e.target.value)} maxLength={120} /></Field>
            <Field label="Note"><textarea className={inputCls} rows={2} value={note} onChange={(e) => setNote(e.target.value)} maxLength={1000} /></Field>
            <Button type="submit" variant="primary" disabled={!subject.trim() || !note.trim() || !!busy}>{busy === 'note' ? 'Saving…' : 'Save note'}</Button>
          </form>
        </Card>
      )}
    </section>
  );
}

export default function Memory() {
  return (
    <div className="space-y-10">
      <PageTitle title="Memory" sub="What Sunday knows and where it came from" />
      <BusinessMemory />
      <MeetingMemory />
    </div>
  );
}

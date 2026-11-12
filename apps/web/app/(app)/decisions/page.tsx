'use client';
import { Suspense, useEffect, useState } from 'react';
import { useSearchParams } from 'next/navigation';
import { Gavel, Send } from 'lucide-react';
import { api, type Review, type Verdict } from '@/lib/api';
import { useAsync } from '@/lib/hooks';
import { useAuth } from '@/components/AuthProvider';
import { Async, Badge, Card, ErrorBox, EvidenceChips, Loading, PageHeader, SeverityBadge } from '@/components/ui';
import { MemoryList } from '@/components/MemoryList';
import { formatDateTime, titleCase } from '@/lib/format';

const EXAMPLES = [
  'Can we accept a wholesale order of 200 units of the Indigo Slub Linen Shirt for delivery within 10 days?',
  'Should we run a 20% discount on all kurtas for the next 14 days?',
  'Should we move production of the Indigo Slub Linen Shirt away from Kaveri Weaves?',
  'Is it safe to promise 3-day delivery on all orders next week?',
];

const verdictStyle: Record<Verdict, { cls: string; label: string }> = {
  proceed: { cls: 'border-emerald-300 bg-emerald-50 text-emerald-900', label: 'Proceed' },
  proceed_with_conditions: { cls: 'border-amber-300 bg-amber-50 text-amber-900', label: 'Proceed with conditions' },
  advise_against: { cls: 'border-red-300 bg-red-50 text-red-900', label: 'Advise against' },
  insufficient_information: { cls: 'border-slate-300 bg-slate-100 text-slate-800', label: 'Insufficient information' },
};

function BulletList({ title, items }: { title: string; items: string[] }) {
  if (!items.length) return null;
  return (
    <Card title={title}><ul className="list-disc space-y-1 pl-5 text-sm text-slate-700">{items.map((x, i) => <li key={i}>{x}</li>)}</ul></Card>
  );
}

function ReviewView({ review, onUpdated }: { review: Review; onUpdated: (r: Review) => void }) {
  const { can } = useAuth();
  const v = verdictStyle[review.verdict] ?? verdictStyle.insufficient_information;
  const [decision, setDecision] = useState('accepted');
  const [note, setNote] = useState('');
  const [outcome, setOutcome] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  async function run(fn: () => Promise<Review>) {
    setBusy(true); setErr(null);
    try { onUpdated(await fn()); } catch (e) { setErr(e instanceof Error ? e.message : 'Request failed'); } finally { setBusy(false); }
  }

  return (
    <div className="space-y-4" data-testid="review-result">
      <div role="status" data-testid="verdict" data-verdict={review.verdict} className={`rounded-lg border-2 p-4 ${v.cls}`}>
        <p className="text-xs font-semibold uppercase tracking-wide opacity-70">Verdict</p>
        <p className="text-xl font-semibold" data-testid="verdict-label">{v.label}</p>
        <p className="mt-2 text-sm">{review.recommendation}</p>
      </div>

      {review.facts.length > 0 && (
        <Card title="Facts">
          <ul className="space-y-2.5 text-sm">
            {review.facts.map((f, i) => (
              <li key={i}><span className="text-slate-500">{f.label}: </span><span className="font-medium">{String(f.value)}</span><EvidenceChips evidence={f.evidence} /></li>
            ))}
          </ul>
        </Card>
      )}
      {review.risks.length > 0 && (
        <Card title="Risks">
          <ul className="space-y-2.5 text-sm">
            {review.risks.map((r, i) => (
              <li key={i}><div className="flex items-center gap-2"><SeverityBadge severity={r.severity} /><span className="font-medium">{r.title}</span></div><p className="mt-0.5 text-slate-600">{r.detail}</p></li>
            ))}
          </ul>
        </Card>
      )}
      <BulletList title="Alternatives" items={review.alternatives} />
      {review.memory.length > 0 && <Card title="Relevant organisational memory"><MemoryList items={review.memory} /></Card>}
      <BulletList title="Uncertainty" items={review.uncertainty} />
      <BulletList title="Missing information" items={review.missing_information} />

      <Card title="Management decision">
        {review.final_decision ? (
          <p className="text-sm" data-testid="final-recorded">Recorded: <Badge tone="indigo">{titleCase(review.final_decision)}</Badge>{review.final_note ? ` — ${review.final_note}` : ''}</p>
        ) : can('manager') ? (
          <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); void run(() => api.finalDecision(review.id, decision, note || undefined)); }}>
            <fieldset>
              <legend className="label">Record management decision</legend>
              <div className="flex flex-wrap gap-4 text-sm">
                {['accepted', 'modified', 'rejected'].map((d) => (
                  <label key={d} className="inline-flex items-center gap-1.5"><input type="radio" name="final" value={d} checked={decision === d} onChange={() => setDecision(d)} /> {titleCase(d)}</label>
                ))}
              </div>
            </fieldset>
            <div><label htmlFor="final-note" className="label">Note (optional)</label><input id="final-note" className="input" value={note} onChange={(e) => setNote(e.target.value)} /></div>
            <button className="btn-primary" disabled={busy}>Record management decision</button>
          </form>
        ) : <p className="text-sm text-slate-500">Only managers and executives can record a decision.</p>}

        {review.final_decision && (
          <div className="mt-4 border-t border-slate-100 pt-4">
            {review.outcome ? <p className="text-sm" data-testid="outcome-recorded">Outcome: {review.outcome}</p> : can('manager') ? (
              <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); if (outcome.trim()) void run(() => api.recordOutcome(review.id, outcome.trim())); }}>
                <div><label htmlFor="outcome" className="label">What happened? (record outcome)</label><textarea id="outcome" rows={2} className="input" value={outcome} onChange={(e) => setOutcome(e.target.value)} /></div>
                <button className="btn-secondary" disabled={busy || !outcome.trim()}>Record outcome</button>
              </form>
            ) : null}
          </div>
        )}
        {err && <div className="mt-3"><ErrorBox error={{ message: err }} /></div>}
        <p className="mt-3 text-xs text-slate-500">Management retains final authority; SecondSeat never executes actions.</p>
      </Card>
    </div>
  );
}

function Inner() {
  const params = useSearchParams();
  const { can } = useAuth();
  const [proposal, setProposal] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [review, setReview] = useState<Review | null>(null);
  const history = useAsync(() => api.reviews(), []);

  useEffect(() => { const p = params.get('prompt'); if (p) setProposal(p); }, [params]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!proposal.trim()) return;
    setBusy(true); setErr(null);
    try { setReview(await api.reviewDecision(proposal.trim())); history.reload(); }
    catch (ex) { setErr(ex instanceof Error ? ex.message : 'Review failed'); }
    finally { setBusy(false); }
  }
  function updated(r: Review) { setReview(r); history.reload(); }

  return (
    <>
      <PageHeader title="Decision Room" subtitle="Describe a proposal. SecondSeat reviews it against evidence and organisational memory." />
      <p className="mb-4 flex items-center gap-2 rounded-md border border-slate-200 bg-white p-3 text-sm text-slate-700"><Gavel className="h-4 w-4 text-indigo-600" aria-hidden /> Management retains final authority; SecondSeat never executes actions.</p>
      <div className="grid gap-5 xl:grid-cols-[1fr_320px]">
        <div className="space-y-4">
          <form onSubmit={submit} className="card space-y-3 p-4">
            <div>
              <label htmlFor="proposal" className="label">Proposal</label>
              <textarea id="proposal" rows={4} className="input" value={proposal} onChange={(e) => setProposal(e.target.value)} placeholder="e.g. Can we accept a wholesale order of 200 units…" />
            </div>
            <div className="flex flex-wrap gap-1.5" aria-label="Example prompts">
              {EXAMPLES.map((x) => <button type="button" key={x} onClick={() => setProposal(x)} className="rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 text-left text-xs text-slate-600 hover:bg-slate-100">{x.length > 70 ? `${x.slice(0, 68)}…` : x}</button>)}
            </div>
            <div className="flex items-center gap-3">
              <button className="btn-primary" disabled={busy || !proposal.trim() || !can('manager')}><Send className="h-4 w-4" aria-hidden /> {busy ? 'Reviewing…' : 'Review proposal'}</button>
              {!can('manager') && <span className="text-xs text-slate-500">Decision reviews require a manager or executive account.</span>}
            </div>
          </form>
          {busy && <Loading label="Reviewing against inventory, suppliers and memory…" />}
          {err && <ErrorBox error={{ message: err }} />}
          {review && <ReviewView key={`${review.id}-${review.final_decision}-${review.outcome}`} review={review} onUpdated={updated} />}
        </div>
        <aside>
          <Card title="Past reviews" testId="past-reviews">
            <Async state={history} isEmpty={(d) => d.items.length === 0}>
              {(d) => (
                <ul className="space-y-2">
                  {d.items.map((r) => (
                    <li key={r.id}>
                      <button className="w-full rounded-md border border-slate-200 p-2 text-left text-sm hover:bg-slate-50" onClick={() => { setReview(r); setProposal(r.proposal); }}>
                        <span className="line-clamp-2">{r.proposal}</span>
                        <span className="mt-1 flex items-center gap-2 text-xs text-slate-500"><Badge tone={r.verdict === 'proceed' ? 'emerald' : r.verdict === 'advise_against' ? 'red' : r.verdict === 'proceed_with_conditions' ? 'amber' : 'slate'}>{titleCase(r.verdict)}</Badge>{formatDateTime(r.created_at)}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </Async>
          </Card>
        </aside>
      </div>
    </>
  );
}

export default function DecisionsPage() {
  return <Suspense fallback={<Loading />}><Inner /></Suspense>;
}

'use client';
import { Suspense, useEffect, useState } from 'react';
import { useSearchParams } from 'next/navigation';
import { Gavel, Send } from 'lucide-react';
import { api, type Challenge, type DecisionOption, type Precedent, type Review, type Verdict } from '@/lib/api';
import { useAsync } from '@/lib/hooks';
import { useAuth } from '@/components/AuthProvider';
import { Async, Badge, Card, ErrorBox, EvidenceChips, Loading, PageHeader, SeverityBadge } from '@/components/ui';
import { MemoryList } from '@/components/MemoryList';
import { formatDate, formatDateTime, titleCase } from '@/lib/format';
import { LIMITS, lengthProblem } from '@/lib/validation';

const BASIS: Record<string, { label: string; tone: 'emerald' | 'indigo' | 'amber' | 'slate' }> = {
  record: { label: 'Record', tone: 'emerald' }, calculation: { label: 'Calculated', tone: 'indigo' },
  simulation: { label: 'Simulated', tone: 'amber' }, user_claim: { label: 'Your figure', tone: 'slate' },
};

const EXAMPLES = [
  'Can we accept a wholesale order of 200 units of the Indigo Slub Linen Shirt for delivery within 10 days?',
  'Should we run a 20% discount on all kurtas for the next 14 days?',
  'Should we move production of the Indigo Slub Linen Shirt away from Kaveri Weaves?',
  'Is it safe to promise 3-day delivery on all orders next week?',
  'Should we hire two more people in Customer Experience?',
  'Should we spend Rs 5 lakh on an influencer campaign next month?',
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

const challengeTone: Record<Challenge['verdict'], 'emerald' | 'amber' | 'red' | 'slate'> = {
  supported: 'emerald', partly_supported: 'amber', not_supported: 'amber', contradicted: 'red', unverifiable: 'slate',
};

function Challenges({ items }: { items: Challenge[] }) {
  if (!items.length) return null;
  return (
    <Card title="Challenged assumptions" testId="challenges">
      <p className="mb-2 text-xs text-slate-500">Premises stated in the proposal, checked against the records.</p>
      <ul className="space-y-3 text-sm">
        {items.map((c, i) => (
          <li key={i} data-verdict={c.verdict}>
            <div className="flex flex-wrap items-center gap-2"><Badge tone={challengeTone[c.verdict] ?? 'slate'}>{titleCase(c.verdict)}</Badge>
              <span className="font-medium">&ldquo;{c.claim}&rdquo;</span></div>
            <p className="mt-0.5 text-slate-600">{c.detail}</p>
            <EvidenceChips evidence={c.evidence} />
          </li>
        ))}
      </ul>
    </Card>
  );
}

const OPTION_COLS: { key: string; label: string; fmt?: (v: number) => string }[] = [
  { key: 'units_committed', label: 'Units' }, { key: 'deliver_by_day', label: 'By day' },
  { key: 'discount_pct', label: 'Discount %' }, { key: 'units', label: 'Units sold' },
  { key: 'on_time_pct', label: 'On time %' },
  { key: 'p_shortfall_pct', label: 'Shortfall prob. %' }, { key: 'extra_unmet_units', label: 'Extra unmet units' },
  { key: 'gross_profit_inr', label: 'Gross profit ₹', fmt: (v) => Math.round(v).toLocaleString('en-IN') },
  { key: 'skus_at_risk', label: 'SKUs at risk' },
  { key: 'price_change_pct', label: 'Price change %' }, { key: 'avg_delay_days', label: 'Avg delay (days)' },
  { key: 'spend_inr', label: 'Spend ₹', fmt: (v) => Math.round(v).toLocaleString('en-IN') },
  { key: 'breakeven_revenue_inr', label: 'Break-even revenue ₹', fmt: (v) => Math.round(v).toLocaleString('en-IN') },
  { key: 'cash_inr', label: 'Cash ₹', fmt: (v) => Math.round(v).toLocaleString('en-IN') },
  { key: 'order_value_inr', label: 'Order value ₹', fmt: (v) => Math.round(v).toLocaleString('en-IN') },
];

function Options({ items }: { items: DecisionOption[] }) {
  if (items.length < 2) return null;
  const cols = OPTION_COLS.filter((c) => items.some((o) => o[c.key] !== undefined && o[c.key] !== null));
  return (
    <Card title="Options compared" testId="options">
      <div className="overflow-x-auto">
        <table className="min-w-full text-sm">
          <thead><tr><th className="th">Option</th>{cols.map((c) => <th key={c.key} className="th text-right">{c.label}</th>)}</tr></thead>
          <tbody className="divide-y divide-slate-100">
            {items.map((o, i) => (
              <tr key={i} className={o.recommended ? 'bg-emerald-50' : ''} data-recommended={o.recommended ? 'true' : undefined}>
                <td className="td">{o.label}{o.recommended && <span className="ml-2"><Badge tone="emerald">Strongest on the records</Badge></span>}</td>
                {cols.map((c) => {
                  const v = o[c.key];
                  return <td key={c.key} className="td text-right tabular-nums">{typeof v === 'number' ? (c.fmt ? c.fmt(v) : v) : v ?? '—'}</td>;
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="mt-2 text-xs text-slate-500">Each option is re-simulated with the same fixed seed. Extra unmet units = regular customer demand left unmet compared with declining.</p>
    </Card>
  );
}

function Sensitivity({ s }: { s: NonNullable<Review['sensitivity']> }) {
  return (
    <Card title="Sensitivity: does the conclusion survive its assumptions?" testId="sensitivity">
      <p className="mb-2 text-sm"><Badge tone={s.robust ? 'emerald' : 'amber'}>{s.robust ? 'Robust' : 'Sensitive'}</Badge> <span className="text-slate-700">{s.note}</span></p>
      <div className="overflow-x-auto">
        <table className="min-w-full text-sm">
          <thead><tr><th className="th">Case (simulated)</th><th className="th text-right">Shortfall prob. %</th><th className="th text-right">Extra unmet units</th></tr></thead>
          <tbody className="divide-y divide-slate-100">
            {s.cases.map((c) => (
              <tr key={c.case}><td className="td">{c.case}</td><td className="td text-right tabular-nums">{c.p_shortfall_pct}</td><td className="td text-right tabular-nums">{c.extra_unmet_units}</td></tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="mt-2 text-xs text-slate-500">Same fixed-seed simulation over {s.horizon_days} days; the proposal as stated in every case.</p>
    </Card>
  );
}

function Precedents({ items }: { items: Precedent[] }) {
  if (!items.length) return null;
  return (
    <Card title="Precedents from the record" testId="precedents">
      <ul className="space-y-3 text-sm">
        {items.map((p) => (
          <li key={`${p.type}-${p.id}`} className="border-l-2 border-indigo-200 pl-3">
            <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
              <Badge tone={p.type === 'decision' ? 'indigo' : 'slate'}>{p.type === 'decision' ? 'Management decision' : 'Earlier review'}</Badge>
              <span>{formatDate(p.date)}</span>{p.owner && <span>· {p.owner}</span>}
              <Badge tone={p.outcome_status === 'positive' ? 'emerald' : p.outcome_status === 'negative' ? 'red' : p.outcome_status === 'mixed' ? 'amber' : 'slate'}>
                {titleCase(p.outcome_status)}
              </Badge>
            </div>
            <p className="mt-0.5 font-medium">{p.title}</p>
            {p.rationale && <p className="text-slate-600">Rationale: {p.rationale}</p>}
            {p.actual_outcome && <p className="text-slate-600">What happened: {p.actual_outcome}</p>}
            {p.source_ref && <p className="text-xs text-slate-400">Source: {p.source_ref}</p>}
          </li>
        ))}
      </ul>
    </Card>
  );
}

function FollowUp({ review, onUpdated }: { review: Review; onUpdated: (r: Review) => void }) {
  const { can } = useAuth();
  const [kind, setKind] = useState<'lesson' | 'follow_up' | 'note'>('lesson');
  const [body, setBody] = useState('');
  const [date, setDate] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const notes = review.notes ?? [];
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true); setErr(null);
    try { onUpdated(await api.addReviewNote(review.id, kind, body.trim(), kind === 'follow_up' ? date : undefined)); setBody(''); }
    catch (ex) { setErr(ex instanceof Error ? ex.message : 'Failed'); } finally { setBusy(false); }
  }
  return (
    <Card title="Follow-up and lessons" testId="review-notes">
      {(review.expected_outcome || review.follow_up_on) && (
        <dl className="mb-3 grid gap-2 text-sm sm:grid-cols-2">
          {review.expected_outcome && <div><dt className="text-xs text-slate-500">Expected outcome (at review time)</dt><dd>{review.expected_outcome}</dd></div>}
          {review.follow_up_on && <div><dt className="text-xs text-slate-500">Check outcome on</dt><dd>{formatDate(review.follow_up_on)}</dd></div>}
        </dl>
      )}
      {notes.length > 0 ? (
        <ol className="space-y-2 border-l border-slate-200 pl-3 text-sm">
          {notes.map((n) => (
            <li key={n.id}>
              <span className="text-xs text-slate-500">{formatDateTime(n.at)} · {n.author} · </span>
              <Badge tone={n.kind === 'outcome' ? 'emerald' : n.kind === 'lesson' ? 'indigo' : 'slate'}>{titleCase(n.kind)}</Badge>
              {n.follow_up_on && <span className="ml-1 text-xs text-slate-500">due {formatDate(n.follow_up_on)}</span>}
              <p className="text-slate-700">{n.body}</p>
            </li>
          ))}
        </ol>
      ) : <p className="text-sm text-slate-500">No follow-up recorded yet.</p>}
      {can('manager') && review.final_decision && (
        <form className="mt-3 space-y-2 border-t border-slate-100 pt-3" onSubmit={submit}>
          <div className="flex flex-wrap gap-3 text-sm">
            {(['lesson', 'follow_up', 'note'] as const).map((k) => (
              <label key={k} className="inline-flex items-center gap-1.5"><input type="radio" name="note-kind" checked={kind === k} onChange={() => setKind(k)} /> {titleCase(k)}</label>
            ))}
          </div>
          <label htmlFor="review-note" className="label">{kind === 'lesson' ? 'Lesson learned' : kind === 'follow_up' ? 'What to check' : 'Note'}</label>
          <textarea id="review-note" rows={2} className="input" maxLength={4000} value={body} onChange={(e) => setBody(e.target.value)} />
          {kind === 'follow_up' && <div className="max-w-xs"><label htmlFor="fu-date" className="label">Follow-up date</label><input id="fu-date" type="date" className="input" value={date} onChange={(e) => setDate(e.target.value)} /></div>}
          <button className="btn-secondary" disabled={busy || !body.trim() || (kind === 'follow_up' && !date)}>Add</button>
          {err && <ErrorBox error={{ message: err }} />}
        </form>
      )}
    </Card>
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
        {review.parsed?.category_label && <p className="text-xs opacity-70" data-testid="decision-category">Decision type: {review.parsed.category_label}</p>}
        <p className="mt-2 text-sm">{review.recommendation}</p>
      </div>

      {review.facts.length > 0 && (
        <Card title="Facts">
          <ul className="space-y-2.5 text-sm">
            {review.facts.map((f, i) => (
              <li key={i} data-basis={f.basis}>
                {f.basis && <span className="mr-1.5 align-middle"><Badge tone={BASIS[f.basis]?.tone ?? 'slate'}>{BASIS[f.basis]?.label ?? f.basis}</Badge></span>}
                <span className="text-slate-500">{f.label}: </span><span className="font-medium">{String(f.value)}</span><EvidenceChips evidence={f.evidence} /></li>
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
      <Challenges items={review.challenges ?? []} />
      <Options items={review.options ?? []} />
      {review.sensitivity && <Sensitivity s={review.sensitivity} />}
      <BulletList title="Alternatives" items={review.alternatives} />
      <Precedents items={review.precedents ?? []} />
      {review.memory.length > 0 && <Card title="Relevant organisational memory"><MemoryList items={review.memory} /></Card>}
      <BulletList title="Assumptions this analysis makes" items={review.assumptions ?? []} />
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
            <div><label htmlFor="final-note" className="label">Note (optional)</label><input id="final-note" className="input" maxLength={LIMITS.finalNote.max} value={note} onChange={(e) => setNote(e.target.value)} /></div>
            <button className="btn-primary" disabled={busy}>Record management decision</button>
          </form>
        ) : <p className="text-sm text-slate-500">Only managers and executives can record a decision.</p>}

        {review.final_decision && (
          <div className="mt-4 border-t border-slate-100 pt-4">
            {review.outcome && <p className="mb-2 text-sm" data-testid="outcome-recorded">Latest outcome: {review.outcome}</p>}
            {can('manager') && (
              <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); if (!lengthProblem(outcome, LIMITS.outcome, 'The outcome')) void run(() => api.recordOutcome(review.id, outcome.trim())); }}>
                <div><label htmlFor="outcome" className="label">{review.outcome ? 'Record a further outcome (earlier ones are kept)' : 'What happened? (record outcome)'}</label><textarea id="outcome" rows={2} className="input" maxLength={LIMITS.outcome.max} value={outcome} onChange={(e) => setOutcome(e.target.value)} /></div>
                <button className="btn-secondary" disabled={busy || !!lengthProblem(outcome, LIMITS.outcome, 'The outcome')}>Record outcome</button>
              </form>
            )}
          </div>
        )}
        {err && <div className="mt-3"><ErrorBox error={{ message: err }} /></div>}
        <p className="mt-3 text-xs text-slate-500">Management retains final authority; SecondSeat never executes actions.</p>
      </Card>
      <FollowUp review={review} onUpdated={onUpdated} />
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
  const followUps = useAsync(() => api.followUps(), []);
  async function open(id: string | number) {
    setErr(null);
    try { const r = await api.review(id); setReview(r); setProposal(r.proposal); }
    catch (ex) { setErr(ex instanceof Error ? ex.message : 'Could not load review'); }
  }

  useEffect(() => { const p = params.get('prompt'); if (p) setProposal(p); }, [params]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const problem = lengthProblem(proposal, LIMITS.proposal, 'The proposal');
    if (problem) { setErr(problem); return; }
    setBusy(true); setErr(null);
    try { setReview(await api.reviewDecision(proposal.trim())); history.reload(); }
    catch (ex) { setErr(ex instanceof Error ? ex.message : 'Review failed'); }
    finally { setBusy(false); }
  }
  function updated(r: Review) { setReview(r); history.reload(); followUps.reload(); }

  return (
    <>
      <PageHeader title="Decision Room" subtitle="Describe a proposal. SecondSeat reviews it against evidence and organisational memory." />
      <p className="mb-4 flex items-center gap-2 rounded-md border border-slate-200 bg-white p-3 text-sm text-slate-700"><Gavel className="h-4 w-4 text-indigo-600" aria-hidden /> Management retains final authority; SecondSeat never executes actions.</p>
      <div className="grid gap-5 xl:grid-cols-[1fr_320px]">
        <div className="space-y-4">
          <form onSubmit={submit} className="card space-y-3 p-4">
            <div>
              <label htmlFor="proposal" className="label">Proposal</label>
              <textarea id="proposal" rows={4} className="input" maxLength={LIMITS.proposal.max} value={proposal} onChange={(e) => setProposal(e.target.value)} placeholder="e.g. Can we accept a wholesale order of 200 units…" />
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
          {review && <ReviewView key={`${review.id}-${review.final_decision}-${review.notes?.length ?? 0}`} review={review} onUpdated={updated} />}
        </div>
        <aside className="space-y-4">
          <Card title="Follow-ups due" testId="follow-ups">
            <Async state={followUps} isEmpty={(d) => d.items.length === 0}>
              {(d) => (
                <ul className="space-y-2 text-sm">
                  {d.items.map((f) => (
                    <li key={f.id}><button className="text-left text-indigo-700 hover:underline" onClick={() => void open(f.id)}>{f.proposal}</button>
                      <span className="block text-xs text-slate-500">{titleCase(f.final_decision)} · check was due {formatDate(f.follow_up_on)}</span></li>
                  ))}
                </ul>
              )}
            </Async>
          </Card>
          <Card title="Past reviews" testId="past-reviews">
            <Async state={history} isEmpty={(d) => d.items.length === 0}>
              {(d) => (
                <ul className="space-y-2">
                  {d.items.map((r) => (
                    <li key={r.id}>
                      <button className="w-full rounded-md border border-slate-200 p-2 text-left text-sm hover:bg-slate-50" onClick={() => void open(r.id)}>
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

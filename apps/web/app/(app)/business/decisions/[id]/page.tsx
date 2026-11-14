'use client';
import Link from 'next/link';
import { useParams } from 'next/navigation';
import { ArrowLeft, CheckCircle2, HelpCircle, XCircle } from 'lucide-react';
import { api, type BizDecisionDetail, type Discussion } from '@/lib/api';
import { useAsync } from '@/lib/hooks';
import { Async, Badge, Card } from '@/components/ui';
import { SourceTables } from '@/components/business';
import { formatDate, formatDateTime, titleCase, toText } from '@/lib/format';
import { asList, evidenceHref, outcomeTone, toEvidenceRows } from '@/lib/business';

function Row({ k, children }: { k: string; children: React.ReactNode }) {
  return (
    <div className="grid gap-1 py-2 sm:grid-cols-[180px_1fr]">
      <dt className="text-xs font-medium text-slate-500">{k}</dt>
      <dd className="min-w-0 break-words text-sm text-slate-800">{children}</dd>
    </div>
  );
}

function List({ v, empty = '—' }: { v: unknown; empty?: string }) {
  const items = asList(v);
  if (!items.length) return <span className="text-slate-400">{empty}</span>;
  if (items.length === 1) return <>{items[0]}</>;
  return <ul className="list-disc space-y-0.5 pl-5">{items.map((x, i) => <li key={i}>{x}</li>)}</ul>;
}

function EvidenceLinks({ v }: { v: unknown }) {
  const rows = toEvidenceRows(v);
  if (!rows.length) return <span className="text-slate-400">No evidence recorded</span>;
  return (
    <ul className="flex flex-wrap gap-1.5" aria-label="Decision evidence" data-testid="decision-evidence">
      {rows.map((e, i) => {
        const href = evidenceHref(e.table, e.id);
        const body = (
          <>
            <span className="font-mono text-slate-400">{e.table}</span>
            <span className="truncate">{e.label}</span>
            {e.value !== undefined && <span className="font-semibold text-slate-800">{String(e.value)}</span>}
          </>
        );
        const cls = 'inline-flex max-w-full items-center gap-1 rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 text-[11px] text-slate-600';
        return <li key={i} className="max-w-full">{href ? <Link href={href} className={`${cls} hover:border-indigo-300 hover:text-indigo-700`}>{body}</Link> : <span className={cls}>{body}</span>}</li>;
      })}
    </ul>
  );
}

const VERIFY: Record<string, { tone: 'emerald' | 'red' | 'slate'; icon: typeof CheckCircle2; label: string }> = {
  verified: { tone: 'emerald', icon: CheckCircle2, label: 'Verified by records' },
  contradicted: { tone: 'red', icon: XCircle, label: 'Contradicted by records' },
  unverified: { tone: 'slate', icon: HelpCircle, label: 'Unverified' },
};

function VerificationBadge({ v }: { v: string | null }) {
  const s = VERIFY[v ?? 'unverified'] ?? VERIFY.unverified;
  const Icon = s.icon;
  return <span data-testid={`verification-${v ?? 'unverified'}`}><Badge tone={s.tone}><Icon className="mr-1 h-3 w-3" aria-hidden />{s.label}</Badge></span>;
}

function stanceTone(s: string | null): 'emerald' | 'red' | 'indigo' | 'slate' {
  if (s === 'supports' || s === 'proposes') return 'emerald';
  if (s === 'opposes') return 'red';
  if (s === 'questions' || s === 'concern' || s === 'raises_concern') return 'indigo';
  return 'slate';
}

function Thread({ posts, note }: { posts: Discussion[]; note?: string }) {
  if (!posts.length) return <p className="text-sm text-slate-500">No discussion posts are linked to this decision.</p>;
  return (
    <>
      <p className="mb-3 text-xs text-slate-500">{note ?? 'Discussion posts are what people said, not facts; the badge says whether the records bore them out.'}</p>
      <ol className="space-y-3" data-testid="discussion-thread">
        {posts.map((p) => (
          <li key={p.id} className="rounded-md border border-slate-200 p-3 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-medium">{p.author.name}</span>
              <span className="text-xs text-slate-500">{p.author.title}{p.department ? ` · ${p.department}` : ''}</span>
              {p.stance && <Badge tone={stanceTone(p.stance)}>{titleCase(p.stance)}</Badge>}
              <VerificationBadge v={p.verification} />
            </div>
            <p className="mt-0.5 text-xs text-slate-400">{formatDateTime(p.posted_at)}{p.channel ? ` · ${p.channel}` : ''}{p.confidence != null ? ` · stated confidence ${Math.round(p.confidence * (p.confidence <= 1 ? 100 : 1))}%` : ''}</p>
            {p.subject && <p className="mt-1 font-medium text-slate-800">{p.subject}</p>}
            <p className="mt-0.5 whitespace-pre-wrap text-slate-700">{p.body}</p>
            {p.evidence != null && toEvidenceRows(p.evidence).length > 0 && <div className="mt-1.5"><EvidenceLinks v={p.evidence} /></div>}
          </li>
        ))}
      </ol>
    </>
  );
}

function Body({ d }: { d: BizDecisionDetail }) {
  const x = d.decision;
  return (
    <div className="space-y-5">
      <div>
        <div className="flex flex-wrap items-center gap-2">
          {x.outcome_class && <Badge tone={outcomeTone(x.outcome_class)}>{titleCase(x.outcome_class)}</Badge>}
          <Badge tone="slate">{x.category || x.department}</Badge>
        </div>
        <h2 className="mt-1 text-lg font-semibold" data-testid="decision-title">{x.title}</h2>
        <p className="text-xs text-slate-500">Decided {formatDate(x.date)} by {x.owner.name}{x.owner.title ? ` (${x.owner.title})` : ''}{x.source_ref ? ` · ${x.source_ref}` : ''}</p>
      </div>
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,1fr)_380px]">
        <div className="min-w-0 space-y-5">
          <Card title="Decision record">
            <dl className="divide-y divide-slate-100">
              <Row k="Problem"><List v={x.problem} /></Row>
              <Row k="Rationale"><List v={x.rationale} /></Row>
              <Row k="Alternatives considered"><List v={x.alternatives} /></Row>
              <Row k="Chosen"><List v={x.chosen} /></Row>
              <Row k="Rejected"><List v={x.rejected} /></Row>
              <Row k="Recommended by">{x.recommended_by.length ? x.recommended_by.join(', ') : <span className="text-slate-400">Not recorded</span>}</Row>
              <Row k="Opposed by">{x.opposed_by.length ? x.opposed_by.join(', ') : <span className="text-slate-400">Not recorded</span>}</Row>
              <Row k="Assumptions"><List v={x.assumptions} /></Row>
              <Row k="Risks"><List v={x.risks} /></Row>
              <Row k="Evidence"><EvidenceLinks v={x.evidence} /></Row>
              {x.confidence != null && <Row k="Confidence">{toText(x.confidence)}</Row>}
            </dl>
          </Card>
          <Card title="Expected vs actual" testId="decision-outcome">
            <dl className="divide-y divide-slate-100">
              <Row k="Expected outcome"><List v={x.expected_outcome} /></Row>
              <Row k="Actual outcome"><List v={x.actual_outcome} empty="Not yet recorded" /></Row>
              <Row k="Variance"><List v={x.variance} /></Row>
              <Row k="Lessons"><List v={x.lessons} /></Row>
              {x.review_date && <Row k="Review date">{formatDate(x.review_date)}</Row>}
            </dl>
          </Card>
          <Card title={`Discussion thread (${d.discussions.length})`} testId="decision-discussion">
            <Thread posts={d.discussions} />
          </Card>
        </div>
        <aside className="min-w-0 space-y-5">
          {d.meeting && (
            <Card title="Meeting">
              <p className="text-sm font-medium">{d.meeting.title}</p>
              <p className="text-xs text-slate-500">{formatDateTime(d.meeting.held_at)}{d.meeting.department ? ` · ${d.meeting.department}` : ''}</p>
              {d.meeting.summary && <p className="mt-1 text-sm text-slate-700">{d.meeting.summary}</p>}
            </Card>
          )}
          <Card title="Commitments">
            {d.commitments.length ? (
              <ul className="space-y-2 text-sm">
                {d.commitments.map((c) => (
                  <li key={c.id}><span>{c.description}</span>
                    <span className="mt-0.5 flex flex-wrap items-center gap-2 text-xs text-slate-500">{c.owner} · due {formatDate(c.due_on)} <Badge tone={c.status === 'done' ? 'emerald' : c.status === 'missed' ? 'red' : 'slate'}>{c.status}</Badge></span></li>
                ))}
              </ul>
            ) : <p className="text-sm text-slate-500">No commitments linked.</p>}
          </Card>
          <Card title="Memory">
            {d.memory.length ? (
              <ul className="space-y-2 text-sm">{d.memory.map((m) => <li key={m.id}><Link href="/memory" className="font-medium text-indigo-700 hover:underline">{m.title}</Link><span className="block text-xs text-slate-500">{titleCase(m.kind)} · {formatDate(m.occurred_at)}</span></li>)}</ul>
            ) : <p className="text-sm text-slate-500">No memory items linked.</p>}
          </Card>
          <Card title="Evidence for this page"><EvidenceLinks v={d.evidence} /></Card>
        </aside>
      </div>
      <SourceTables sources={['decisions', 'employees', 'discussions', 'meetings', 'memory_items', 'commitments']} />
    </div>
  );
}

export default function BusinessDecisionPage() {
  const { id } = useParams<{ id: string }>();
  const state = useAsync(() => api.business.decision(id), [id]);
  return (
    <>
      <Link href="/business/decisions" className="mb-3 inline-flex items-center gap-1 text-sm text-indigo-700 hover:underline"><ArrowLeft className="h-4 w-4" aria-hidden /> All decisions</Link>
      <Async state={state}>{(d) => <Body d={d} />}</Async>
    </>
  );
}

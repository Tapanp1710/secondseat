'use client';
import { useRef, useState } from 'react';
import Link from 'next/link';
import { api } from '@/lib/api';
import type { FollowThrough, MeetingCommitment, MeetingPrep, MeProject } from '@/lib/api';
import { useAsync } from '@/lib/hooks';
import { formatDate } from '@/lib/format';
import { Badge, Card, Empty, ErrorBox, Loading } from './ui';
import { insightBasisLabel } from '@/lib/meetings';
import { singleFlight } from '@/lib/inflight';
import { MeetingEvidenceChips, ModeBadge } from './Meetings';

const listCls = 'divide-y divide-slate-100';
const rowCls = 'min-w-0 py-2.5 first:pt-0 last:pb-0';

function CommitmentRow({ c, onComplete, busy }: { c: MeetingCommitment; onComplete?: (id: number) => void; busy?: boolean }) {
  return (
    <li className={rowCls} data-testid="meeting-commitment">
      <div className="flex flex-wrap items-center gap-2">
        {c.status !== 'open' ? <Badge tone={c.status === 'done' ? 'emerald' : 'slate'}>{c.status}</Badge>
          : c.overdue_days > 0 ? <Badge tone="red">{c.overdue_days} days overdue</Badge> : <Badge tone="amber">Due {formatDate(c.due_on)}</Badge>}
        <span className="min-w-0 flex-1 break-words text-sm text-slate-800">{c.description}</span>
        {onComplete && c.status === 'open' && (
          <button className="btn-secondary !py-1" disabled={busy} onClick={() => onComplete(c.commitment_id)} data-testid="complete-commitment">{busy ? 'Saving…' : 'Mark done'}</button>
        )}
      </div>
      <p className="mt-0.5 text-xs text-slate-500">
        {c.owner_name} · from{' '}
        {c.session_id ? <Link href={`/meetings/${c.session_id}`} className="text-indigo-700 hover:underline">{c.meeting_title}</Link> : c.meeting_title}
      </p>
      <MeetingEvidenceChips evidence={c.evidence} />
    </li>
  );
}

export function FollowThroughView({ d, onChanged }: { d: FollowThrough; onChanged?: () => void }) {
  const [error, setError] = useState<string | null>(null);
  // One request per button at a time: a double click must not send a second request (which would come back as a 409).
  const flight = useRef(singleFlight());
  const [busy, setBusy] = useState<Set<string>>(new Set());
  const guarded = async (key: string, fn: () => Promise<unknown>, fallback: string) => {
    if (flight.current.isPending(key)) return;
    setError(null);
    setBusy((b) => new Set(b).add(key));
    try { await flight.current.run(key, fn); onChanged?.(); }
    catch (e) { setError(e instanceof Error ? e.message : fallback); }
    finally { setBusy((b) => { const n = new Set(b); n.delete(key); return n; }); }
  };
  const complete = (id: number) => guarded(`complete-${id}`, () => api.completeCommitment(id), 'Could not update the commitment.');
  const toMe = d.reassigned_to_me ?? [];
  const fromMe = d.reassigned_from_me ?? [];
  const acknowledge = (id: number) => guarded(`ack-${id}`, () => api.acknowledgeReassignment(id), 'Could not acknowledge.');
  if (!d.pending_captures.length && !d.commitments.length && !(d.closed ?? []).length && !toMe.length && !fromMe.length) return <Empty>Nothing outstanding from your meetings.</Empty>;
  return (
    <div className="space-y-4" data-testid="follow-through">
      {error && <ErrorBox error={{ message: error }} />}
      {(toMe.length > 0 || fromMe.length > 0) && (
        <section data-testid="reassignment-notices">
          <h3 className="mb-1 text-sm font-semibold text-slate-700">Reassigned by a manager</h3>
          <ul className={listCls}>
            {toMe.map((r) => (
              <li key={`to-${r.reassignment_id}`} className={rowCls}>
                <div className="flex flex-wrap items-center gap-2">
                  <Badge tone={r.acknowledged ? 'emerald' : 'amber'}>{r.acknowledged ? 'Seen' : 'New to you'}</Badge>
                  <span className="min-w-0 flex-1 break-words text-sm">{r.description}</span>
                  {!r.acknowledged && (
                    <button className="btn-secondary !py-1" disabled={busy.has(`ack-${r.commitment_id}`)} onClick={() => void acknowledge(r.commitment_id)} data-testid="acknowledge-reassignment">Mark as seen</button>
                  )}
                </div>
                <p className="mt-0.5 text-xs text-slate-500">From {r.from_owner} by {r.actor} · due {formatDate(r.due_on)} · reason: {r.reason}. Marking as seen is not agreeing to the deadline or scope.</p>
              </li>
            ))}
            {fromMe.map((r) => (
              <li key={`from-${r.reassignment_id}`} className={rowCls}>
                <div className="flex flex-wrap items-center gap-2">
                  <Badge>Moved to {r.to_owner}</Badge>
                  <span className="min-w-0 flex-1 break-words text-sm">{r.description}</span>
                </div>
                <p className="mt-0.5 text-xs text-slate-500">By {r.actor} · reason: {r.reason}</p>
              </li>
            ))}
          </ul>
        </section>
      )}
      {d.pending_captures.length > 0 && (
        <section>
          <h3 className="mb-1 text-sm font-semibold text-slate-700">Waiting for you to confirm or discard</h3>
          <ul className={listCls}>
            {d.pending_captures.map((c) => (
              <li key={c.id} className={rowCls} data-testid="pending-capture">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge tone="indigo">{c.kind.replace('_', ' ')}</Badge>
                  <span className="min-w-0 flex-1 break-words text-sm">{c.text}</span>
                </div>
                <p className="mt-0.5 text-xs text-slate-500">
                  In <Link href={`/meetings/${c.session_id}`} className="text-indigo-700 hover:underline">{c.title}</Link>
                  {c.due_on ? ` · due ${formatDate(c.due_on)}` : ''}
                </p>
              </li>
            ))}
          </ul>
        </section>
      )}
      {d.commitments.length > 0 && (
        <section>
          <h3 className="mb-1 text-sm font-semibold text-slate-700">What you committed to in meetings (as of {formatDate(d.as_of)})</h3>
          <ul className={listCls}>{d.commitments.map((c) => <CommitmentRow key={c.commitment_id} c={c} onComplete={(id) => void complete(id)} busy={busy.has(`complete-${c.commitment_id}`)} />)}</ul>
        </section>
      )}
      {(d.closed ?? []).length > 0 && (
        <section>
          <h3 className="mb-1 text-sm font-semibold text-slate-700">Closed</h3>
          <ul className={listCls}>{d.closed.map((c) => <CommitmentRow key={c.commitment_id} c={c} />)}</ul>
        </section>
      )}
    </div>
  );
}

export function PrepView({ d }: { d: MeetingPrep }) {
  return (
    <div className="space-y-4" data-testid="meeting-prep">
      <div className="flex flex-wrap items-center gap-2">
        <ModeBadge mode={d.mode} />
        <span className="font-medium">{d.project.name}</span>
        <span className="text-xs text-slate-500">as of {formatDate(d.as_of)}</span>
      </div>
      {d.talking_points.length > 0 && (
        <section>
          <h3 className="mb-1 text-sm font-semibold text-slate-700">Before you go in</h3>
          <ul className="list-disc space-y-1 pl-5 text-sm" data-testid="talking-points">
            {d.talking_points.map((t, i) => (
              <li key={i} className="break-words">
                {t.basis === 'policy' && <span className="mr-1 text-xs font-medium text-slate-500">[Policy]</span>}
                {t.text}
                <MeetingEvidenceChips evidence={t.evidence} />
              </li>
            ))}
          </ul>
        </section>
      )}
      <section>
        <h3 className="mb-1 text-sm font-semibold text-slate-700">Approved scope</h3>
        {d.scope.length ? (
          <ul className={listCls}>{d.scope.map((s) => (
            <li key={s.id} className={rowCls}><p className="break-words text-sm">{s.description}</p><MeetingEvidenceChips evidence={s.evidence} /></li>
          ))}</ul>
        ) : <Empty>No approved scope recorded.</Empty>}
      </section>
      {d.open_client_requests.length > 0 && (
        <section>
          <h3 className="mb-1 text-sm font-semibold text-slate-700">Open client requests</h3>
          <ul className={listCls}>{d.open_client_requests.map((r) => (
            <li key={r.id} className={rowCls}>
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone={r.in_approved_scope ? 'emerald' : 'amber'}>{r.in_approved_scope ? 'approved scope' : `${r.approval_status}, not approved scope`}</Badge>
                <span className="min-w-0 flex-1 break-words text-sm">{r.description}</span>
              </div>
              <MeetingEvidenceChips evidence={r.evidence} />
            </li>
          ))}</ul>
        </section>
      )}
      {d.attention_tasks.length > 0 && (
        <section>
          <h3 className="mb-1 text-sm font-semibold text-slate-700">Blocked, waiting or overdue tasks</h3>
          <ul className={listCls}>{d.attention_tasks.map((t) => (
            <li key={t.id} className={rowCls}>
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone={t.status === 'blocked' || t.overdue ? 'red' : 'amber'}>{t.status}</Badge>
                <span className="min-w-0 flex-1 break-words text-sm">{t.title}</span>
              </div>
              <p className="mt-0.5 text-xs text-slate-500">{t.assignee ?? 'Unassigned'}{t.due_on ? ` · due ${formatDate(t.due_on)}` : ''} · {t.reason}</p>
              <MeetingEvidenceChips evidence={t.evidence} />
            </li>
          ))}</ul>
        </section>
      )}
      {d.open_commitments.length > 0 && (
        <section>
          <h3 className="mb-1 text-sm font-semibold text-slate-700">Open commitments from earlier meetings</h3>
          <ul className={listCls}>{d.open_commitments.map((c) => <CommitmentRow key={c.commitment_id} c={c} />)}</ul>
        </section>
      )}
      {d.my_earlier_notes.length > 0 && (
        <section>
          <h3 className="mb-1 text-sm font-semibold text-slate-700">Your earlier private notes on this project</h3>
          <ul className={listCls}>{d.my_earlier_notes.map((n) => (
            <li key={n.id} className={rowCls}>
              <div className="flex flex-wrap items-center gap-2">
                <Badge>{n.kind}</Badge>
                <Badge tone={insightBasisLabel(n.basis).tone}>{insightBasisLabel(n.basis).label}</Badge>
                <span className="min-w-0 flex-1 break-words text-sm">{n.title}</span>
              </div>
              <p className="mt-0.5 text-xs text-slate-500">{n.meeting_title} · {n.time_basis === 'event' ? formatDate(n.occurred_at) : `${formatDate(n.occurred_at)} (recorded)`}</p>
            </li>
          ))}</ul>
        </section>
      )}
    </div>
  );
}

export function MeetingPrepCard({ projects }: { projects: MeProject[] }) {
  const [projectId, setProjectId] = useState<number | null>(projects.length ? Number(projects[0].id) : null);
  const [mode, setMode] = useState<'internal' | 'client'>('internal');
  const prep = useAsync(() => (projectId == null ? Promise.resolve(null) : api.meetingPrep(projectId, mode)), [projectId, mode], projectId != null);
  return (
    <Card title="Prepare for a meeting" testId="meeting-prep-card">
      {!projects.length ? <Empty>You are not on any project yet.</Empty> : (
        <div className="space-y-3">
          <div className="flex flex-wrap gap-3">
            <label className="text-sm">
              <span className="mr-2 text-slate-600">Project</span>
              <select className="input !w-auto" value={projectId ?? ''} onChange={(e) => setProjectId(Number(e.target.value))} data-testid="prep-project">
                {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
            </label>
            <label className="text-sm">
              <span className="mr-2 text-slate-600">Meeting type</span>
              <select className="input !w-auto" value={mode} onChange={(e) => setMode(e.target.value as 'internal' | 'client')} data-testid="prep-mode">
                <option value="internal">Internal</option>
                <option value="client">Client</option>
              </select>
            </label>
          </div>
          {prep.error ? <ErrorBox error={prep.error} onRetry={prep.reload} />
            : prep.loading && !prep.data ? <Loading />
            : prep.data ? <PrepView d={prep.data} /> : null}
        </div>
      )}
    </Card>
  );
}

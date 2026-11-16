'use client';
import { useState } from 'react';
import { Users } from 'lucide-react';
import { api } from '@/lib/api';
import type { TeamApprovals, TeamClientRequest, TeamOverview, TeamProjects, TeamRisks, TeamSummary } from '@/lib/api';
import { formatDate } from '@/lib/format';
import {
  APPROVE_CONFIRM, blockingText, daysToDueText, decisionErrorMessage, healthLabel, REJECT_CONFIRM, sortProjects, sortRisks, teamBasisLabel,
} from '@/lib/team';
import { Badge, Empty, SeverityBadge } from './ui';
import { EvidenceRefs } from './Workspace';

const listCls = 'divide-y divide-slate-100';
const rowCls = 'min-w-0 py-2.5 first:pt-0 last:pb-0';

export function NoTeam({ message }: { message?: string }) {
  return (
    <div role="alert" data-testid="team-none" className="card flex items-start gap-3 p-5 text-sm text-slate-700">
      <Users className="mt-0.5 h-5 w-5 shrink-0 text-slate-500" aria-hidden />
      <div className="min-w-0">
        <p className="font-semibold text-slate-900">No team</p>
        <p className="mt-1 break-words">{message || 'Nobody reports to you, so there is no team view for you.'}</p>
        <p className="mt-1 text-slate-500">The manager console is available to people with a reporting line, and to executives.</p>
      </div>
    </div>
  );
}

function RuleNote({ label, text, testId }: { label: string; text?: string; testId: string }) {
  if (!text) return null;
  return <p className="mt-3 break-words text-xs text-slate-500" data-testid={testId}><span className="font-medium">{label}:</span> {text}</p>;
}

export function TeamSummaryView({ d }: { d: TeamSummary }) {
  return (
    <div className="space-y-3 text-sm" data-testid="team-summary">
      <p className="text-xs text-slate-500">As of {formatDate(d.as_of)}</p>
      {d.lines.length === 0 ? <Empty>Nothing to report for your team.</Empty> : (
        <ul className={listCls}>
          {d.lines.map((l, i) => {
            const b = teamBasisLabel(l.basis);
            return (
              <li key={i} className={rowCls}>
                <div className="flex flex-wrap items-start gap-2">
                  <span data-testid="basis-badge"><Badge tone={b.tone}>{b.label}</Badge></span>
                  <span className="min-w-0 flex-1 break-words text-slate-800">{l.text}</span>
                </div>
                <EvidenceRefs evidence={l.evidence} />
              </li>
            );
          })}
        </ul>
      )}
      <p className="rounded-md border border-dashed border-slate-300 p-2 text-xs text-slate-600" data-testid="team-not-included">
        Private notes and conversations are never included.{d.not_included ? ` ${d.not_included}` : ''}
      </p>
    </div>
  );
}

export function TeamProjectsView({ d }: { d: TeamProjects }) {
  const items = sortProjects(d.items);
  return (
    <div data-testid="team-projects">
      {items.length === 0 ? <Empty>No projects in your team&apos;s scope.</Empty> : (
        <ul className="grid gap-3 md:grid-cols-2">
          {items.map((it) => {
            const h = healthLabel(it.health);
            const p = it.project;
            return (
              <li key={String(p.id)} className="min-w-0 rounded-md border border-slate-200 p-3 text-sm" data-testid="team-project">
                <div className="flex flex-wrap items-center gap-2">
                  <span data-testid={`health-${it.health}`}><Badge tone={h.tone}>Health: {h.label}</Badge></span>
                  <span className="min-w-0 flex-1 break-words font-medium text-slate-900">{p.code} · {p.name}</span>
                </div>
                <p className="mt-1 text-xs text-slate-500">
                  {p.status} · owner {p.owner ?? '—'} · due {formatDate(p.due_on)} ({daysToDueText(p.days_to_due)})
                </p>
                <dl className="mt-2 grid grid-cols-5 gap-1 text-center text-xs">
                  {([['Total', it.tasks.total], ['Done', it.tasks.done], ['Open', it.tasks.open], ['Overdue', it.tasks.overdue], ['Blocked', it.tasks.blocked]] as const).map(([k, v]) => (
                    <div key={k} className="min-w-0 rounded bg-slate-50 px-1 py-1">
                      <dt className="truncate text-slate-500">{k}</dt>
                      <dd className={`font-semibold ${(k === 'Overdue' || k === 'Blocked') && v > 0 ? 'text-red-700' : 'text-slate-800'}`}>{v}</dd>
                    </div>
                  ))}
                </dl>
                {it.blocked_tasks.length > 0 && (
                  <div className="mt-2"><p className="text-xs font-semibold text-slate-600">Blocked</p>
                    <ul className="text-xs text-slate-700">{it.blocked_tasks.map((t) => <li key={String(t.id)} className="break-words">#{t.id} {t.title} — {t.assignee ?? 'unassigned'}</li>)}</ul>
                  </div>
                )}
                {it.overdue_tasks.length > 0 && (
                  <div className="mt-2"><p className="text-xs font-semibold text-slate-600">Overdue</p>
                    <ul className="text-xs text-slate-700">{it.overdue_tasks.map((t) => <li key={String(t.id)} className="break-words">#{t.id} {t.title} — {t.assignee ?? 'unassigned'}{t.due_on ? `, due ${formatDate(t.due_on)}` : ''}</li>)}</ul>
                  </div>
                )}
                {it.waiting_on_blocked.length > 0 && (
                  <p className="mt-2 break-words text-xs text-red-700">
                    {it.waiting_on_blocked.map((w) => `#${w.task_id} waits on blocked #${w.depends_on_task_id}`).join('; ')}
                  </p>
                )}
                {it.pending_client_requests.length > 0 && (
                  <div className="mt-2"><p className="text-xs font-semibold text-slate-600">Pending client requests</p>
                    <ul className="text-xs text-slate-700">{it.pending_client_requests.map((r) => <li key={String(r.id)} className="break-words">#{r.id} {r.description}</li>)}</ul>
                  </div>
                )}
                <EvidenceRefs evidence={it.evidence} />
              </li>
            );
          })}
        </ul>
      )}
      <RuleNote label="Health rule" text={d.rules?.health} testId="team-health-rule" />
    </div>
  );
}

export function TeamRisksView({ d }: { d: TeamRisks }) {
  const items = sortRisks(d.items);
  return (
    <div data-testid="team-risks">
      {items.length === 0 ? <Empty>No delivery risks under the stated rules.</Empty> : (
        <ul className={listCls}>
          {items.map((r, i) => (
            <li key={i} className={rowCls}>
              <div className="flex flex-wrap items-center gap-2">
                <SeverityBadge severity={r.severity} />
                <span className="min-w-0 flex-1 break-words font-medium text-slate-800">{r.title}</span>
              </div>
              <p className="mt-0.5 break-words text-slate-600">{r.detail}</p>
              <EvidenceRefs evidence={r.evidence} />
            </li>
          ))}
        </ul>
      )}
      {d.rules && Object.entries(d.rules).map(([k, v]) => <RuleNote key={k} label={`${k[0].toUpperCase()}${k.slice(1)} rule`} text={v} testId={`team-risk-rule-${k}`} />)}
    </div>
  );
}

export function TeamPeopleView({ d }: { d: TeamOverview }) {
  const num = (v: number, bad = false) => <span className={bad && v > 0 ? 'font-semibold text-red-700' : 'text-slate-800'}>{v}</span>;
  return (
    <div data-testid="team-people">
      <p className="mb-2 text-xs text-slate-500">Scope: {d.scope} · as of {formatDate(d.as_of)}</p>
      {d.people.length === 0 ? <Empty>Nobody in scope.</Empty> : (
        <ul className={listCls}>
          {d.people.map((x) => {
            const blocking = blockingText(x.blocking_others);
            return (
              <li key={String(x.employee.id)} className={rowCls} data-testid="team-person">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="min-w-0 break-words font-medium text-slate-900" data-testid="team-person-name">{x.employee.name}</span>
                  {x.employee.direct_report && <Badge tone="indigo">Direct report</Badge>}
                  {x.bottleneck && <span data-testid="bottleneck-badge"><Badge tone="red">Bottleneck{blocking ? ` — ${blocking}` : ''}</Badge></span>}
                </div>
                <p className="text-xs text-slate-500">{[x.employee.title, x.employee.department].filter(Boolean).join(' · ') || '—'}</p>
                <p className="mt-1 flex flex-wrap gap-x-3 gap-y-0.5 text-xs text-slate-600">
                  <span>Open {num(x.open_tasks)}</span>
                  <span>Blocked {num(x.blocked_tasks, true)}</span>
                  <span>Overdue {num(x.overdue_tasks, true)}</span>
                  <span>Due in 7 days {num(x.due_within_7_days)}</span>
                  <span>Commitments {num(x.open_commitments)} ({num(x.overdue_commitments, true)} overdue)</span>
                </p>
                <EvidenceRefs evidence={x.evidence} />
              </li>
            );
          })}
        </ul>
      )}
      <RuleNote label="Bottleneck rule" text={d.rules?.bottleneck} testId="team-bottleneck-rule" />
    </div>
  );
}

function RequestDecision({ r, onDecided }: { r: TeamClientRequest; onDecided: () => void }) {
  const [reason, setReason] = useState('');
  const [pending, setPending] = useState<'approve' | 'reject' | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  async function confirm() {
    if (!pending) return;
    setBusy(true); setMsg(null);
    try {
      const res = await api.teamDecideClientRequest(r.id, pending, reason.trim());
      setMsg({ ok: true, text: `Recorded: ${res.decision}${res.scope_item_id ? ` (scope item #${res.scope_item_id})` : ''}. ${res.note}` });
      setPending(null);
      onDecided();
    } catch (err) {
      setMsg({ ok: false, text: decisionErrorMessage(err) });
    } finally { setBusy(false); }
  }

  const fid = `team-reason-${r.id}`;
  return (
    <div className="mt-2 space-y-2" data-testid="team-decide">
      <div>
        <label htmlFor={fid} className="label">Reason (recorded with the decision)</label>
        <textarea id={fid} className="input min-h-[60px]" maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} disabled={busy} />
      </div>
      {pending ? (
        <div role="alertdialog" aria-label="Confirm decision" className="rounded-md border border-amber-200 bg-amber-50 p-2 text-xs text-amber-900" data-testid="team-confirm">
          <p>{pending === 'approve' ? APPROVE_CONFIRM : REJECT_CONFIRM}</p>
          <div className="mt-2 flex flex-wrap gap-2">
            <button className="btn-primary !py-1" onClick={confirm} disabled={busy}>{busy ? 'Saving…' : `Confirm ${pending}`}</button>
            <button className="btn-secondary !py-1" onClick={() => setPending(null)} disabled={busy}>Cancel</button>
          </div>
        </div>
      ) : (
        <div className="flex flex-wrap gap-2">
          <button className="btn-primary !py-1" onClick={() => { setMsg(null); setPending('approve'); }}>Approve</button>
          <button className="btn-secondary !py-1" onClick={() => { setMsg(null); setPending('reject'); }}>Reject</button>
        </div>
      )}
      {msg && <p role={msg.ok ? 'status' : 'alert'} className={`break-words text-sm ${msg.ok ? 'text-emerald-700' : 'text-red-700'}`} data-testid="team-decision-msg">{msg.text}</p>}
    </div>
  );
}

export function TeamApprovalsView({ d, onDecided }: { d: TeamApprovals; onDecided: () => void }) {
  return (
    <div className="space-y-4" data-testid="team-approvals">
      {d.client_requests.length === 0 ? <Empty>No client requests awaiting a scope decision.</Empty> : (
        <ul className={listCls}>
          {d.client_requests.map((r) => (
            <li key={String(r.id)} className={rowCls} data-testid="team-request">
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone="amber">Awaiting scope decision</Badge>
                <span className="text-xs text-slate-500">#{r.id}</span>
              </div>
              <p className="mt-1 break-words text-slate-800">{r.description}</p>
              <p className="mt-0.5 break-words text-xs text-slate-500">
                {r.client} · {r.project} · requested {formatDate(r.requested_at)}{r.source_type ? ` via ${r.source_type}` : ''}{r.source_ref ? ` (${r.source_ref})` : ''}
              </p>
              <EvidenceRefs evidence={r.evidence} />
              {r.you_can_decide
                ? <RequestDecision r={r} onDecided={onDecided} />
                : <p className="mt-1 break-words text-xs text-slate-600" data-testid="team-cannot-decide">You can&apos;t decide this request: {r.why}</p>}
            </li>
          ))}
        </ul>
      )}
      {d.decision_reviews_without_final_decision.length > 0 && (
        <div data-testid="team-open-reviews">
          <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">Decision reviews without a final decision</h3>
          <ul className={listCls}>
            {d.decision_reviews_without_final_decision.map((x) => (
              <li key={x.id} className={`${rowCls} break-words text-sm`}>
                {x.proposal} <span className="text-xs text-slate-500">— {x.author}, {formatDate(x.created_at)}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

'use client';
import { useRef, useState } from 'react';
import Link from 'next/link';
import { Lock, MessageSquare, ShieldAlert, UserX } from 'lucide-react';
import { api, ApiError } from '@/lib/api';
import type {
  ClientRequest, Evidence, Handover, JournalEntry, MeBlocker, MeCommitment, MeDeadline, MeProfile, MeProject, MeTask, WaitingOn,
  WeeklySummary, WorkPrivacy,
} from '@/lib/api';
import type { AsyncState } from '@/lib/hooks';
import { formatDate, formatDateTime, titleCase } from '@/lib/format';
import {
  ASSISTANT_SUGGESTIONS, basisLabel, epistemicLabel, evidenceList, evidenceRef, newClientKey, PRIVACY_OPTIONS, privacyLabel,
  sectionLabel, WEEKLY_SECTIONS, workspaceErrorKind,
} from '@/lib/workspace';
import { Badge, Card, Empty, ErrorBox, Loading } from './ui';

// ───────────────────────── shared states ─────────────────────────

export function UnlinkedAccount({ message }: { message?: string }) {
  return (
    <div role="alert" data-testid="me-unlinked" className="card flex items-start gap-3 p-5 text-sm text-slate-700">
      <UserX className="mt-0.5 h-5 w-5 shrink-0 text-amber-600" aria-hidden />
      <div className="min-w-0">
        <p className="font-semibold text-slate-900">Your account isn&apos;t linked to an employee record</p>
        <p className="mt-1 break-words">
          {message || 'Personal work data (tasks, commitments, journal) is only available for accounts linked to an employee.'}
        </p>
        <p className="mt-1 text-slate-500">Ask an administrator to link your sign-in to your employee profile.</p>
      </div>
    </div>
  );
}

export function PermissionDenied({ message }: { message?: string }) {
  return (
    <div role="alert" data-testid="permission-denied" className="flex items-start gap-2 rounded-md border border-slate-200 bg-slate-50 p-3 text-sm text-slate-700">
      <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-slate-500" aria-hidden />
      <div className="min-w-0">
        <p className="font-medium">You don&apos;t have permission to see this.</p>
        {message && <p className="mt-0.5 break-words text-slate-500">{message}</p>}
      </div>
    </div>
  );
}

/** Like ui/Async, but maps 403s to the unlinked-account or permission-denied states. */
export function SectionAsync<T>({ state, children, isEmpty, empty }: {
  state: AsyncState<T>; children: (d: T) => React.ReactNode; isEmpty?: (d: T) => boolean; empty?: React.ReactNode;
}) {
  if (state.loading && !state.data) return <Loading />;
  if (state.error && !state.data) {
    const kind = workspaceErrorKind(state.error);
    if (kind === 'unmapped') return <UnlinkedAccount message={state.error.message} />;
    if (kind === 'forbidden') return <PermissionDenied message={state.error.message} />;
    return <ErrorBox error={state.error} onRetry={state.reload} />;
  }
  if (!state.data) return null;
  const stale = state.error ? <div className="mb-3"><ErrorBox error={state.error} onRetry={state.reload} /></div> : null;
  if (isEmpty?.(state.data)) return <>{stale}<Empty>{empty ?? 'Nothing recorded.'}</Empty></>;
  return <>{stale}{children(state.data)}</>;
}

export function EvidenceRefs({ evidence }: { evidence?: Evidence[] | Evidence | null }) {
  const list = evidenceList(evidence);
  if (!list.length) return null;
  return (
    <ul className="mt-1 flex flex-wrap gap-1" aria-label="Evidence">
      {list.map((e, i) => (
        <li key={`${e.table}-${e.id}-${i}`} data-testid="evidence-chip" title={e.label}
          className="inline-flex max-w-full items-center rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 font-mono text-[11px] text-slate-600">
          <span className="truncate">{evidenceRef(e)}</span>
        </li>
      ))}
    </ul>
  );
}

function statusTone(s: string): 'slate' | 'red' | 'amber' | 'emerald' | 'indigo' {
  if (s === 'done' || s === 'completed' || s === 'approved') return 'emerald';
  if (s === 'blocked' || s === 'missed' || s === 'rejected') return 'red';
  if (s === 'in_progress' || s === 'pending') return 'amber';
  return 'slate';
}
function StatusBadge({ status }: { status: string }) {
  return <Badge tone={statusTone(status)}>{titleCase(status)}</Badge>;
}

function WaitingOnList({ items }: { items: WaitingOn[] }) {
  if (!items.length) return null;
  return (
    <ul className="mt-1 space-y-0.5 text-xs text-slate-600" data-testid="waiting-on">
      {items.map((w) => (
        <li key={String(w.id)} className="break-words">
          Waiting on #{w.id} {w.title} — <span className="font-medium">{w.owner ?? 'unassigned'}</span> ({titleCase(w.status)})
        </li>
      ))}
    </ul>
  );
}

const listCls = 'divide-y divide-slate-100';
const rowCls = 'min-w-0 py-2.5 first:pt-0 last:pb-0';

// ───────────────────────── sections ─────────────────────────

export function ProfileView({ d }: { d: MeProfile }) {
  const e = d.employee;
  return (
    <div className="grid gap-4 text-sm sm:grid-cols-2 lg:grid-cols-4" data-testid="me-profile">
      <div className="min-w-0">
        <p className="text-lg font-semibold text-slate-900" data-testid="me-name">{e.name}</p>
        <p className="text-slate-600">{[e.title, e.department].filter(Boolean).join(' · ') || '—'}</p>
        {!e.active && <Badge tone="red">Inactive</Badge>}
      </div>
      <div className="min-w-0">
        <p className="label">Manager</p>
        <p className="text-slate-800">{d.manager?.name ?? 'No manager recorded'}</p>
      </div>
      <div className="min-w-0">
        <p className="label">Teams</p>
        {d.teams.length ? (
          <ul className="flex flex-wrap gap-1">{d.teams.map((t) => <li key={String(t.id)}><Badge>{t.name}{t.role ? ` · ${t.role}` : ''}</Badge></li>)}</ul>
        ) : <p className="text-slate-500">No teams recorded</p>}
      </div>
      <div className="min-w-0">
        <p className="label">Direct reports</p>
        {d.direct_reports.length ? (
          <ul className="space-y-0.5">{d.direct_reports.map((r) => <li key={String(r.id)} className="break-words">{r.name}{r.title ? <span className="text-slate-500"> — {r.title}</span> : null}</li>)}</ul>
        ) : <p className="text-slate-500">None</p>}
      </div>
    </div>
  );
}

export function WeeklySummaryView({ d }: { d: WeeklySummary }) {
  const present = WEEKLY_SECTIONS.filter((k) => (d.sections[k]?.length ?? 0) > 0);
  return (
    <div className="space-y-4 text-sm" data-testid="weekly-summary">
      <p className="text-xs text-slate-500">Period {formatDate(d.period.from)} – {formatDate(d.period.to)}</p>
      {present.length === 0 && <Empty>Nothing recorded this week.</Empty>}
      {present.map((k) => (
        <div key={k} data-testid={`weekly-${k}`}>
          <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">{sectionLabel(k)}</h3>
          <ul className={listCls}>
            {(d.sections[k] ?? []).map((it, i) => {
              const b = basisLabel(it.basis);
              return (
                <li key={i} className={rowCls}>
                  <div className="flex flex-wrap items-start gap-2">
                    <span data-testid="basis-badge"><Badge tone={b.tone}>{b.label}</Badge></span>
                    <span className="min-w-0 flex-1 break-words text-slate-800">{it.text}</span>
                  </div>
                  <EvidenceRefs evidence={it.evidence} />
                </li>
              );
            })}
          </ul>
        </div>
      ))}
      {d.not_recorded.length > 0 && (
        <p className="rounded-md border border-dashed border-slate-300 p-2 text-xs text-slate-600" data-testid="not-recorded">
          Not recorded this week: {d.not_recorded.map(sectionLabel).join(', ')}
        </p>
      )}
      {d.basis_note && <p className="text-xs text-slate-500">{d.basis_note}</p>}
    </div>
  );
}

export function TasksView({ items }: { items: MeTask[] }) {
  return (
    <ul className={listCls} data-testid="me-tasks">
      {items.map((t) => (
        <li key={String(t.id)} className={rowCls}>
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge status={t.status} />
            {t.priority && <Badge tone={t.priority === 'high' || t.priority === 'urgent' ? 'red' : 'slate'}>{titleCase(t.priority)}</Badge>}
            <span className="min-w-0 flex-1 break-words font-medium text-slate-800">#{t.id} {t.title}</span>
          </div>
          <p className="mt-0.5 text-xs text-slate-500">{t.project_code} · {t.project} · due {formatDate(t.due_on)}</p>
          <WaitingOnList items={t.waiting_on} />
          <EvidenceRefs evidence={t.evidence} />
        </li>
      ))}
    </ul>
  );
}

export function BlockersView({ items }: { items: MeBlocker[] }) {
  return (
    <ul className={listCls} data-testid="me-blockers">
      {items.map((b) => (
        <li key={String(b.task.id)} className={rowCls}>
          <p className="break-words font-medium text-slate-800">#{b.task.id} {b.task.title}</p>
          <p className="text-xs text-slate-500">{b.task.project_code} · due {formatDate(b.task.due_on)}</p>
          <p className="mt-0.5 break-words text-sm text-red-700">{b.reason}</p>
          <EvidenceRefs evidence={b.evidence} />
        </li>
      ))}
    </ul>
  );
}

export function CommitmentsView({ items }: { items: MeCommitment[] }) {
  return (
    <ul className={listCls} data-testid="me-commitments">
      {items.map((c) => (
        <li key={String(c.id)} className={`${rowCls} ${c.overdue_days > 0 ? '-mx-2 rounded bg-red-50 px-2' : ''}`} data-overdue={c.overdue_days > 0}>
          <p className="break-words text-slate-800">{c.description}</p>
          <div className="mt-0.5 flex flex-wrap items-center gap-2 text-xs text-slate-500">
            <span>due {formatDate(c.due_on)}</span>
            {c.overdue_days > 0 && <Badge tone="red">{c.overdue_days} day{c.overdue_days === 1 ? '' : 's'} overdue</Badge>}
            {c.status !== 'open' && <StatusBadge status={c.status} />}
          </div>
          <EvidenceRefs evidence={c.evidence} />
        </li>
      ))}
    </ul>
  );
}

export function DeadlinesView({ items }: { items: MeDeadline[] }) {
  return (
    <ul className={listCls} data-testid="me-deadlines">
      {items.map((x) => (
        <li key={`${x.kind}-${x.id}`} className={rowCls}>
          <div className="flex flex-wrap items-center gap-2">
            <Badge>{titleCase(x.kind)}</Badge>
            <span className="min-w-0 flex-1 break-words text-slate-800">{x.title}</span>
          </div>
          <p className="mt-0.5 text-xs text-slate-500">
            due {formatDate(x.due_on)}{x.project ? ` · ${x.project}` : ''} {x.overdue && <Badge tone="red">Overdue</Badge>}
          </p>
          <EvidenceRefs evidence={x.evidence} />
        </li>
      ))}
    </ul>
  );
}

export function ClientRequestsView({ items }: { items: ClientRequest[] }) {
  return (
    <ul className={listCls} data-testid="me-client-requests">
      {items.map((r) => (
        <li key={String(r.id)} className={rowCls}>
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone={statusTone(r.approval_status)}>Approval: {titleCase(r.approval_status)}</Badge>
            {!r.in_approved_scope && <span data-testid="not-approved-scope"><Badge tone="red">Not approved scope</Badge></span>}
            <StatusBadge status={r.status} />
          </div>
          <p className="mt-1 break-words text-slate-800">{r.description}</p>
          <p className="mt-0.5 text-xs text-slate-500">{r.client} · {r.project} · requested {formatDate(r.requested_at)}{r.source_type ? ` via ${r.source_type}` : ''}</p>
          <EvidenceRefs evidence={r.evidence} />
        </li>
      ))}
    </ul>
  );
}

export function JournalView({ items }: { items: JournalEntry[] }) {
  return (
    <ul className={listCls} data-testid="me-journal">
      {items.map((j) => {
        const ep = epistemicLabel(j.epistemic_status);
        return (
          <li key={String(j.id)} className={`${rowCls} ${j.superseded_by ? 'opacity-60' : ''}`}>
            <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
              <span>{formatDateTime(j.occurred_at)}</span>
              <Badge>{titleCase(j.event_type)}</Badge>
              <Badge tone={ep.tone}>{ep.label}</Badge>
              <Badge tone={j.privacy === 'private' ? 'indigo' : 'slate'}>{privacyLabel(j.privacy)}</Badge>
              {j.project_code && <span>{j.project_code}</span>}
            </div>
            <p className="mt-1 break-words text-slate-800">{j.summary}</p>
            {j.privacy === 'private' && (
              <p className="mt-0.5 inline-flex items-center gap-1 text-xs text-indigo-700" data-testid="private-marker">
                <Lock className="h-3 w-3" aria-hidden /> Only you can see this
              </p>
            )}
            {j.superseded_by && <p className="text-xs text-slate-500">Superseded by entry #{j.superseded_by}</p>}
            <EvidenceRefs evidence={j.evidence} />
          </li>
        );
      })}
    </ul>
  );
}

export function HandoverView({ d }: { d: Handover }) {
  const block = (title: string, testId: string, count: number, body: React.ReactNode) => (
    <div data-testid={testId}>
      <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">{title} ({count})</h3>
      {count ? body : <p className="text-sm text-slate-500">None recorded.</p>}
    </div>
  );
  return (
    <div className="space-y-5 text-sm" data-testid="handover">
      <p className="text-xs text-slate-500">As of {formatDate(d.as_of)} — built only from records.</p>
      {block('Active projects', 'handover-projects', d.active_projects.length, (
        <ul className={listCls}>{d.active_projects.map((p) => (
          <li key={String(p.id)} className={rowCls}>
            <span className="font-medium">{p.code}</span> {p.name} <StatusBadge status={p.status} />
            <p className="text-xs text-slate-500">owner {p.owner ?? '—'} · my role {p.role ?? '—'} · due {formatDate(p.due_on)} · {p.my_open_tasks} open task(s)</p>
          </li>))}
        </ul>))}
      {block('Open tasks', 'handover-tasks', d.open_tasks.length, <TasksView items={d.open_tasks} />)}
      {block('Others waiting on this work', 'handover-waiting', d.others_waiting_on_this_work.length, (
        <ul className={listCls}>{d.others_waiting_on_this_work.map((w) => (
          <li key={`${w.id}-${w.my_task_id}`} className={`${rowCls} break-words`}>
            #{w.id} {w.title} ({w.owner ?? 'unassigned'}) is waiting on my #{w.my_task_id} {w.my_task}
          </li>))}
        </ul>))}
      {block('Commitments', 'handover-commitments', d.commitments.length, <CommitmentsView items={d.commitments} />)}
      {block('Blockers', 'handover-blockers', d.blockers.length, <BlockersView items={d.blockers} />)}
      {block('Recent decisions', 'handover-decisions', d.decisions.length, (
        <ul className={listCls}>{d.decisions.map((x) => (
          <li key={String(x.id)} className={`${rowCls} break-words`}>{x.title} <span className="text-xs text-slate-500">({formatDate(x.decided_at)})</span>
            <EvidenceRefs evidence={x.evidence} />
          </li>))}
        </ul>))}
      {block('Client requests', 'handover-client-requests', d.client_requests.length, <ClientRequestsView items={d.client_requests} />)}
      {block('Unverified or inferred notes — check before relying on them', 'handover-unverified', d.unverified_or_inferred_notes.length, (
        <ul className={listCls}>{d.unverified_or_inferred_notes.map((n) => {
          const ep = epistemicLabel(n.epistemic_status);
          return (
            <li key={String(n.id)} className={rowCls}>
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone={ep.tone}>{ep.label} — not verified</Badge>
                <span className="text-xs text-slate-500">{formatDateTime(n.occurred_at)}</span>
              </div>
              <p className="mt-1 break-words text-slate-800">{n.summary}</p>
            </li>
          );
        })}</ul>))}
    </div>
  );
}

// ───────────────────────── add a note ─────────────────────────

export function AddWorkNote({ projects, onCreated }: { projects: MeProject[]; onCreated: () => void }) {
  const [summary, setSummary] = useState('');
  const [privacy, setPrivacy] = useState<WorkPrivacy>('private');
  const [projectId, setProjectId] = useState('');
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  // One idempotency key per note: a retried or double-submitted note reuses it; it is replaced after success.
  const key = useRef<string>('');

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const text = summary.trim();
    if (!text) { setMsg({ ok: false, text: 'Write something first.' }); return; }
    if (!key.current) key.current = newClientKey();
    setBusy(true); setMsg(null);
    try {
      const r = await api.meAddNote({ summary: text, privacy, project_id: projectId ? Number(projectId) : null, client_key: key.current });
      key.current = '';
      setSummary('');
      setMsg({ ok: true, text: r.created ? `Saved as a ${privacyLabel(r.privacy).toLowerCase()} recorded statement.` : 'Already saved.' });
      onCreated();
    } catch (err) {
      const kind = workspaceErrorKind(err);
      setMsg({ ok: false, text: kind === 'unmapped' ? "Your account isn't linked to an employee record." :
        err instanceof ApiError ? err.message : 'Could not save the note.' });
    } finally { setBusy(false); }
  }

  return (
    <form onSubmit={submit} className="space-y-3" data-testid="me-add-note">
      <div>
        <label htmlFor="me-note" className="label">Note</label>
        <textarea id="me-note" className="input min-h-[80px]" maxLength={2000} value={summary}
          onChange={(e) => { setSummary(e.target.value); key.current = ''; }} placeholder="What did you do, decide or learn?" />
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <label htmlFor="me-note-privacy" className="label">Who can see it</label>
          <select id="me-note-privacy" className="input" value={privacy} onChange={(e) => setPrivacy(e.target.value as WorkPrivacy)}>
            {PRIVACY_OPTIONS.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor="me-note-project" className="label">Project (optional)</label>
          <select id="me-note-project" className="input" value={projectId} onChange={(e) => setProjectId(e.target.value)}>
            <option value="">No project</option>
            {projects.map((p) => <option key={String(p.id)} value={String(p.id)}>{p.code} — {p.name}</option>)}
          </select>
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <button type="submit" className="btn-primary" disabled={busy}>{busy ? 'Saving…' : 'Add note'}</button>
        {msg && <p role={msg.ok ? 'status' : 'alert'} className={`text-sm ${msg.ok ? 'text-emerald-700' : 'text-red-700'}`}>{msg.text}</p>}
      </div>
    </form>
  );
}

export function AskAboutMyWork() {
  return (
    <Card title="Ask about my work" testId="me-ask">
      <p className="text-sm text-slate-600">The assistant can answer questions about your recorded work. Try one of these:</p>
      <ul className="mt-2 space-y-1 text-sm">
        {ASSISTANT_SUGGESTIONS.map((s) => <li key={s} className="flex items-start gap-2"><MessageSquare className="mt-0.5 h-3.5 w-3.5 shrink-0 text-indigo-500" aria-hidden /> &ldquo;{s}&rdquo;</li>)}
      </ul>
      <Link href="/assistant" className="btn-secondary mt-3" data-testid="me-ask-link">Open the assistant</Link>
    </Card>
  );
}

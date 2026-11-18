'use client';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Mic, Square, Upload } from 'lucide-react';
import { useBiz } from '@/components/BizContext';
import { TranscriptList } from '@/components/Conversation';
import { useLiveCapture } from '@/components/useLiveCapture';
import { RedactConversation, RemovedNotice } from '@/components/RedactConversation';
import { canRedact, isRedacted } from '@/lib/privacy';
import { Badge, Button, Card, Empty, ErrorBox, Field, PageTitle, SkeletonList, inputCls, useAsync } from '@/components/ui';
import { api, errorText, newKey, type ConversationDetail, type MeetingConditional, type MeetingEvidence, type MeetingInsights, type MeetingLineRef, type Utterance } from '@/lib/api';
import { evidenceTime, formatDateTime } from '@/lib/format';
import { blockedByLabel, conditionLabel, displaySpeaker, dueLabel, meetingSourceLabel, meetingStatusInfo } from '@/lib/sunday';

/** The transcript line an insight was taken from: speaker, time and the words, so nothing is shown without its source.
 * The time is the offset into the recording when known, else the IST clock time the line was captured. */
function Source({ u }: { u: Utterance | undefined }) {
  if (!u) return <span className="block text-xs text-fog-600">Source line not in this transcript.</span>;
  const at = evidenceTime(u.start_ms, u.created_at);
  return <span className="block text-xs text-fog-500" data-testid="insight-evidence">Said by {displaySpeaker(u.speaker_label)}{at ? ` at ${at}` : ''}: &ldquo;{u.text}&rdquo;</span>;
}

/** Every line a decision rests on, with who said it and when (lifecycle evidence from the API). */
function EvidenceLines({ ev }: { ev: MeetingEvidence[] | undefined }) {
  if (!ev || ev.length < 2) return null;
  return (
    <span className="block text-xs text-fog-600" data-testid="decision-evidence">Based on {ev.length} lines: {ev.map((e) => {
      const at = evidenceTime(e.start_ms, e.at);
      return `${displaySpeaker(e.speaker)}${at ? ` at ${at}` : ''}`;
    }).join('; ')}.</span>
  );
}

function StatusBadge({ status }: { status: string | undefined }) {
  const s = meetingStatusInfo(status);
  return <span data-testid="lifecycle-status" data-status={status ?? 'accepted'}><Badge tone={s.tone} title={s.hint}>{s.label}</Badge></span>;
}

/** A related line that may live in another meeting of this business: show the words and which meeting. */
function OtherLine({ r }: { r: MeetingLineRef | null | undefined }) {
  if (!r) return null;
  const where = r.same_meeting === false ? ` in "${r.meeting_title ?? 'another meeting'}"${r.meeting_at ? ` (${formatDateTime(r.meeting_at)})` : ''}` : '';
  return <span className="block text-xs text-fog-500">{r.speaker ? `${displaySpeaker(r.speaker)}${where}` : `Line${where}`}: &ldquo;{r.text ?? ''}&rdquo;</span>;
}

/** A relationship to another line: shown from this transcript when it is here, else with the other meeting's title. */
function Related({ r, byId }: { r: MeetingLineRef | null | undefined; byId: Map<number, Utterance> }) {
  if (!r) return null;
  const here = r.same_meeting !== false ? byId.get(r.utterance_id) : undefined;
  return here ? <Source u={here} /> : <OtherLine r={r} />;
}

/** A conditional decision card: the condition first ("Conditional: if the samples look good"), then what settled it, if anything. */
function ConditionalCard({ k, byId }: { k: MeetingConditional; byId: Map<number, Utterance> }) {
  const settled = k.resolved_by && k.status !== 'conditional';
  return (
    <li data-testid="conditional-decision" data-status={k.status}>
      <span className="block font-medium text-amberx" data-testid="conditional-condition">{conditionLabel(k.condition)}</span>
      <span data-testid="conditional-text">{k.text}</span> <span className="text-fog-500">({displaySpeaker(k.speaker)})</span> <StatusBadge status={k.status} />
      <Source u={byId.get(k.utterance_id)} />
      {k.alternative ? <span className="block text-xs text-fog-500">Otherwise: {k.alternative}</span> : null}
      {k.ratified_by_utterance_id != null && k.ratified_by_utterance_id !== k.utterance_id ? <span className="block text-xs text-fog-500">Agreed: <Source u={byId.get(k.ratified_by_utterance_id)} /></span> : null}
      {k.condition_evidence && settled ? <span className="block text-xs text-fog-500" data-testid="condition-evidence">{k.status === 'condition_failed' ? 'Condition not met' : 'Condition'}{k.by_later_meeting ? ' (a later meeting)' : ''}: <Related r={k.condition_evidence} byId={byId} /></span> : null}
      {settled && k.resolved_by && k.resolved_by.utterance_id !== k.condition_evidence?.utterance_id
        ? <span className="block text-xs text-fog-500" data-testid="condition-resolved-by">{k.status === 'accepted' ? 'Confirmed' : k.status === 'withdrawn' ? 'Withdrawn' : 'Settled'}{k.by_later_meeting ? ' in a later meeting' : ''}: <Related r={k.resolved_by} byId={byId} /></span> : null}
      {k.clarification ? <span className="block text-xs text-amberx">{k.clarification}</span> : null}
      {k.blocked_actions?.length ? <span className="block text-xs text-fog-500">{k.blocked_actions.length} task(s) wait on this.</span> : null}
      <EvidenceLines ev={k.evidence} />
    </li>
  );
}

function Insights({ ins, utterances }: { ins: MeetingInsights; utterances: Utterance[] }) {
  const byId = new Map(utterances.map((u) => [u.id, u]));
  return (
    <div className="space-y-4">
      <section aria-label="Summary"><h3 className="mb-1 text-sm text-fog-300">Summary</h3>
        {ins.summary.length ? <ul className="list-inside list-disc text-sm">{ins.summary.map((s, i) => <li key={i}>{s}</li>)}</ul> : <p className="text-sm text-fog-500">No summary.</p>}</section>
      <section aria-label="Decisions"><h3 className="mb-1 text-sm text-fog-300">Decisions</h3>
        {ins.decisions.length ? <ul className="space-y-2 text-sm">{ins.decisions.map((s, i) => <li key={i}><span data-testid="decision-text">{s.text}</span> <span className="text-fog-500">({displaySpeaker(s.speaker)})</span> <StatusBadge status={s.status} /><Source u={byId.get(s.utterance_id)} />
          {s.ratified_by_utterance_id != null && s.ratified_by_utterance_id !== s.utterance_id ? <span className="block text-xs text-fog-500">Agreed: <Source u={byId.get(s.ratified_by_utterance_id)} /></span> : null}
          <EvidenceLines ev={s.evidence} />
          {s.supersedes ? <span className="block text-xs text-fog-500" data-testid="decision-replaces">Replaces an earlier decision{s.supersedes.same_meeting === false ? ' from another meeting' : ''}: <Related r={s.supersedes} byId={byId} /></span> : null}
          {s.condition_met ? <span className="block text-xs text-fog-500" data-testid="decision-condition-met">Condition met ({s.condition_met.condition}){s.condition_met.condition_evidence ? <>: <Related r={s.condition_met.condition_evidence} byId={byId} /></> : null}</span> : null}</li>)}</ul> : <p className="text-sm text-fog-500">None found.</p>}</section>
      {ins.conditional_decisions?.length ? (
        <section aria-label="Conditional decisions"><h3 className="mb-1 text-sm text-fog-300">Conditional decisions</h3>
          <p className="mb-1 text-xs text-fog-500">Decided only if the condition holds. Not in force until someone confirms the condition; tasks that depend on them wait.</p>
          <ul className="space-y-2 text-sm">{ins.conditional_decisions.map((k, i) => <ConditionalCard key={i} k={k} byId={byId} />)}</ul></section>
      ) : null}
      {ins.disputed_decisions?.length ? (
        <section aria-label="Needs clarification"><h3 className="mb-1 text-sm text-fog-300">Needs clarification</h3>
          <p className="mb-1 text-xs text-fog-500">Someone corrected these agreed terms and nobody confirmed the correction. They are not current.</p>
          <ul className="space-y-2 text-sm">{ins.disputed_decisions.map((d, i) => (
            <li key={i}>{d.text} <span className="text-fog-500">({displaySpeaker(d.speaker)})</span> <StatusBadge status="needs_clarification" /><Source u={byId.get(d.utterance_id)} />
              {d.disputed_by_utterance_id != null ? <span className="block text-xs text-fog-500">Corrected: <Source u={byId.get(d.disputed_by_utterance_id)} /></span> : null}
              <EvidenceLines ev={d.evidence} />
            </li>))}</ul></section>
      ) : null}
      <section aria-label="Action items"><h3 className="mb-1 text-sm text-fog-300">Action items</h3>
        {ins.action_items.length ? (
          <ul className="space-y-2 text-sm">{ins.action_items.map((a, i) => (
            <li key={i} className="flex flex-wrap items-center gap-2"><span data-testid="action-text" className={a.status === 'cancelled' ? 'line-through' : undefined}>{a.text}</span>
              <Badge tone="blue">Owner: {a.owner ?? 'unassigned'}</Badge>
              <span data-testid="action-due"><Badge tone="slate" title={a.due || !a.due_text ? undefined : 'Said without a date: never counted as overdue'}>{dueLabel(a)}</Badge></span>
              {a.status === 'cancelled' ? <Badge tone="slate">Cancelled with its decision</Badge> : null}
              {a.status === 'blocked' && a.blocked_by ? <span data-testid="action-blocked"><Badge tone="amber" title="Not open or overdue until what it waits on happens">{blockedByLabel(a.blocked_by.waits_on)}</Badge></span>
                : a.status === 'blocked' ? <span data-testid="action-blocked"><Badge tone="amber" title="Not open or overdue until the condition is confirmed">Blocked: {conditionLabel(a.depends_on?.condition)}</Badge></span> : null}
              <Source u={byId.get(a.utterance_id)} />
            </li>))}</ul>
        ) : <p className="text-sm text-fog-500">None found.</p>}</section>
      {ins.blockers?.length ? (
        <section aria-label="Blockers"><h3 className="mb-1 text-sm text-fog-300">Blockers and dependencies</h3>
          <ul className="space-y-2 text-sm">{ins.blockers.map((b, i) => (
            <li key={i}><span data-testid="blocker-text">{b.text}</span> <span className="text-fog-500">({displaySpeaker(b.speaker)})</span><Source u={byId.get(b.utterance_id)} />
              {b.waits_on ? <span className="block text-xs text-fog-500">Waits on: {b.waits_on}</span> : null}
              {b.blocks ? <span className="block text-xs text-fog-500">Holds: <Source u={byId.get(b.blocks.utterance_id)} /></span> : null}
            </li>))}</ul></section>
      ) : null}
      <section aria-label="Open questions"><h3 className="mb-1 text-sm text-fog-300">Open questions</h3>
        {ins.open_questions.length ? <ul className="list-inside list-disc text-sm">{ins.open_questions.map((q, i) => <li key={i}><span data-testid="question-text">{q.text}</span><Source u={byId.get(q.utterance_id)} /></li>)}</ul> : <p className="text-sm text-fog-500">None found.</p>}</section>
      {ins.proposals?.length ? (
        <section aria-label="Proposals, not agreed"><h3 className="mb-1 text-sm text-fog-300">Proposals, not agreed</h3>
          <p className="mb-1 text-xs text-fog-500">Suggested in the meeting but never agreed. They are not decisions.</p>
          <ul className="space-y-2 text-sm">{ins.proposals.map((p, i) => <li key={i}>{p.text} <span className="text-fog-500">({displaySpeaker(p.speaker)})</span> <StatusBadge status={p.status ?? 'proposed'} /><Source u={byId.get(p.utterance_id)} />
            {p.rejected_by_utterance_id != null ? <span className="block text-xs text-fog-500">Turned down: <Source u={byId.get(p.rejected_by_utterance_id)} /></span> : null}</li>)}</ul></section>
      ) : null}
      {ins.withdrawn_decisions?.length || ins.withdrawals?.length ? (
        <section aria-label="Withdrawn decisions"><h3 className="mb-1 text-sm text-fog-300">Withdrawn or replaced (history, not current)</h3>
          <ul className="space-y-2 text-sm">{(ins.withdrawn_decisions ?? []).map((w, i) => {
            const replaced = w.status === 'superseded';
            const sameAsEnd = !!w.superseded_by && w.superseded_by.utterance_id === w.withdrawn_by_utterance_id;
            return (
              <li key={i}><span className="line-through">{w.text}</span> <span className="text-fog-500">({displaySpeaker(w.speaker)})</span> <StatusBadge status={w.status ?? 'withdrawn'} /><Source u={byId.get(w.utterance_id)} />
                {w.by_later_meeting
                  ? <span className="block text-xs text-fog-500" data-testid="replaced-by">{replaced ? 'Replaced' : 'Withdrawn'} by a later meeting: <OtherLine r={w.superseded_by} /></span>
                  : replaced && w.superseded_by
                    ? <span className="block text-xs text-fog-500" data-testid="replaced-by">Replaced by: <Related r={w.superseded_by} byId={byId} /></span>
                    : w.withdrawn_by_utterance_id != null ? <span className="block text-xs text-fog-500">Withdrawn: <Source u={byId.get(w.withdrawn_by_utterance_id)} /></span> : null}
                {!w.by_later_meeting && replaced && !sameAsEnd && w.withdrawn_by_utterance_id != null
                  ? <span className="block text-xs text-fog-500">Withdrawn: <Source u={byId.get(w.withdrawn_by_utterance_id)} /></span> : null}
                <EvidenceLines ev={w.evidence} />
              </li>
            );
          })}
            {(ins.withdrawals ?? []).map((w, i) => (
              <li key={`x${i}`}>{w.text} <span className="text-fog-500">({displaySpeaker(w.speaker)})</span><Source u={byId.get(w.utterance_id)} />
                <span className="block text-xs text-fog-500">Withdraws an earlier meeting&apos;s decision: <OtherLine r={w.withdraws} /></span>
              </li>))}</ul></section>
      ) : null}
      <p className="text-xs text-fog-600">Method: {ins.method}</p>
    </div>
  );
}

export default function Meetings() {
  const { id } = useBiz();
  const list = useAsync(() => api.conversations(id, 'meeting'), [id]);
  const [sel, setSel] = useState<string | null>(null);
  const [title, setTitle] = useState('');
  const [consent, setConsent] = useState(false);
  const [creating, setCreating] = useState(false);
  const [err, setErr] = useState('');

  async function create() {
    setCreating(true); setErr('');
    try {
      const c = await api.createConversation(id, 'meeting', title.trim() || 'Untitled meeting');
      setTitle(''); setConsent(false);
      await list.reload(true);
      setSel(c.id);
    } catch (e) { setErr(errorText(e)); }
    finally { setCreating(false); }
  }

  return (
    <div>
      <PageTitle title="Meetings" sub="Capture a meeting, then analyse it into decisions and action items" />
      <div className="grid gap-6 lg:grid-cols-[16rem_minmax(0,1fr)] xl:grid-cols-[18rem_minmax(0,1fr)]">
        <div className="space-y-4">
          <Card>
            <h2 className="mb-3 text-sm text-fog-300">New meeting</h2>
            <div className="space-y-3">
              <Field label="Title"><input className={inputCls} value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} placeholder="e.g. Weekly production sync" /></Field>
              <label className="flex items-start gap-2 text-xs text-fog-300"><input type="checkbox" className="mt-0.5" checked={consent} onChange={(e) => setConsent(e.target.checked)} />Everyone in this meeting agrees to it being transcribed.</label>
              <Button variant="primary" className="w-full" disabled={!consent || creating} onClick={() => void create()}>{creating ? 'Creating…' : 'Create meeting'}</Button>
              {err && <p role="alert" className="text-xs text-redx">{err}</p>}
            </div>
          </Card>
          {list.loading && <SkeletonList rows={3} />}
          {list.error && <ErrorBox message={list.message} onRetry={() => void list.reload()} />}
          {list.data && list.data.items.length === 0 && <Empty title="No meetings yet" hint="Create one above to get started." />}
          <ul className="space-y-2">
            {list.data?.items.map((m) => (
              <li key={m.id}>
                <button onClick={() => setSel(m.id)} aria-current={sel === m.id} className={`w-full rounded-xl border px-4 py-3 text-left text-sm ${sel === m.id ? 'border-glow/60 bg-ink-850' : 'border-ink-700 hover:bg-ink-850'}`}>
                  <span className="block">{m.title}</span>
                  <span className="mt-0.5 flex items-center gap-2 text-xs text-fog-500">{formatDateTime(m.started_at)} <Badge tone={m.status === 'active' ? 'green' : 'slate'}>{m.status}</Badge>{m.redacted_at ? <Badge tone="red">Removed</Badge> : null}</span>
                </button>
              </li>
            ))}
          </ul>
        </div>
        <div>{sel ? <MeetingDetail key={sel} biz={id} cid={sel} onChanged={() => void list.reload(true)} /> : <Empty title="Select a meeting" hint="Pick one from the list, or create a new meeting." />}</div>
      </div>
    </div>
  );
}

function MeetingDetail({ biz, cid, onChanged }: { biz: string; cid: string; onChanged: () => void }) {
  const [conv, setConv] = useState<ConversationDetail | null>(null);
  const [ins, setIns] = useState<MeetingInsights | null>(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState('');
  const [lines, setLines] = useState('');
  const [busy, setBusy] = useState('');
  const [partial, setPartial] = useState('');
  const fileRef = useRef<HTMLInputElement>(null);

  const load = useCallback(async () => {
    try {
      setConv(await api.conversation(biz, cid));
      api.insights(biz, cid).then(setIns).catch(() => {}); // none yet is fine
      setErr('');
    } catch (e) { setErr(errorText(e)); }
    finally { setLoading(false); }
  }, [biz, cid]);
  useEffect(() => { void load(); }, [load]);

  const { isOwner } = useBiz();
  const redacted = isRedacted(conv);
  const active = conv?.status === 'active' && !redacted;
  const capture = useLiveCapture(biz, active ? cid : null, (evs) => {
    for (const e of evs) { if (e.type === 'partial') setPartial(String(e.text ?? '')); else if (e.type === 'final') setPartial(''); }
    void load();
  });

  async function act(name: string, fn: () => Promise<unknown>) {
    setBusy(name); setErr('');
    try { await fn(); await load(); onChanged(); } catch (e) { setErr(errorText(e)); } finally { setBusy(''); }
  }

  const addLines = () => act('lines', async () => {
    const todo = lines.split(/\r?\n/).map((x) => x.trim()).filter(Boolean);
    while (todo.length) {
      const l = todo[0];
      // 'Name: what they said' → a named participant (a typed attribution, not voice identification)
      const mm = /^([^:]{1,60}):\s*(.+)$/.exec(l);
      await api.utterance(biz, cid, { text: mm ? mm[2] : l, speaker_role: 'participant', speaker_label: mm ? mm[1].trim() : 'Unknown speaker', client_key: `${cid}-${newKey()}` });
      todo.shift();
      setLines(todo.join('\n')); // sent lines leave the box, so a retry after a failure never sends them twice
    }
  });
  // The input is cleared whatever happens, so choosing the same file again after a failed upload retries it.
  const upload = (f: File) => act('upload', async () => {
    try { await api.uploadWav(biz, cid, await f.arrayBuffer()); } finally { if (fileRef.current) fileRef.current.value = ''; }
  });

  const source = meetingSourceLabel(conv?.utterances.map((u) => u.transcript_origin) ?? []);
  if (loading) return <SkeletonList rows={3} />;
  if (!conv) return <ErrorBox message={err || 'Meeting not found.'} onRetry={() => void load()} />;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg">{conv.title}</h2>
        <span className="flex flex-wrap gap-2">{redacted && <Badge tone="red">Removed</Badge>}<Badge tone={active ? 'green' : 'slate'}>{conv.status}</Badge></span>
      </div>
      {redacted && <RemovedNotice at={conv.redacted_at} />}
      {(err || capture.error) && <ErrorBox message={err || capture.error} onRetry={() => { setErr(''); capture.clearError(); void load(); }} />}

      {active && (
        <Card>
          <h3 className="mb-3 text-sm text-fog-300">Add to the meeting</h3>
          <div className="space-y-4">
            <div className="flex flex-wrap items-center gap-3">
              {!capture.capturing
                ? <Button variant="primary" disabled={capture.state === 'starting'} onClick={() => void capture.start()}><Mic size={14} aria-hidden /> Capture from microphone</Button>
                : <Button onClick={() => void capture.stop()}><Square size={14} aria-hidden /> Stop capture</Button>}
              {capture.capturing && <span className="text-xs text-fog-500" aria-live="polite">Capturing. Only speech is uploaded.</span>}
              <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-ink-600 bg-ink-800 px-3 py-2 text-sm hover:bg-ink-700 focus-within:outline focus-within:outline-2 focus-within:outline-glow">
                <Upload size={14} aria-hidden /> {busy === 'upload' ? 'Uploading…' : 'Upload meeting recording (WAV)'}
                <input ref={fileRef} type="file" accept=".wav,audio/wav,audio/x-wav" className="sr-only" disabled={!!busy}
                  onChange={(e) => { const f = e.target.files?.[0]; if (f) void upload(f); }} />
              </label>
            </div>
            <label className="block text-sm">
              <span className="mb-1 block text-fog-300">Type lines (one per line, for example Asha: Let&apos;s ship on Friday)</span>
              <textarea className={inputCls} rows={3} value={lines} onChange={(e) => setLines(e.target.value)} />
            </label>
            <Button disabled={!lines.trim() || !!busy} onClick={() => void addLines()}>{busy === 'lines' ? 'Adding…' : 'Add typed lines'}</Button>
          </div>
        </Card>
      )}

      <Card>
        <h3 className="mb-1 text-sm text-fog-300">Transcript</h3>
        <p className="mb-3 text-xs text-fog-500">Each line shows where it came from: live speech recognition, an uploaded recording, or typed text.</p>
        <TranscriptList items={conv.utterances} partial={partial} showRoleLabels={false} emptyHint="No lines yet. Capture audio, upload a WAV, or type lines above." />
      </Card>

      {!redacted && (
        <div className="flex flex-wrap gap-3">
          <Button variant="primary" disabled={!conv.utterances.length || !!busy} onClick={() => void act('analyse', async () => setIns(await api.analyse(biz, cid)))}>{busy === 'analyse' ? 'Analysing…' : 'Analyse'}</Button>
          {active && <Button variant="danger" disabled={!!busy || capture.capturing} onClick={() => void act('end', () => api.endConversation(biz, cid))}>End meeting</Button>}
        </div>
      )}
      {canRedact(isOwner, conv) && (
        <RedactConversation biz={biz} cid={cid} before={async () => { if (capture.capturing) await capture.stop(); }}
          onRedacted={() => { void load(); onChanged(); }} />
      )}
      {ins && <Card><h3 className="mb-1 text-sm text-fog-300">Insights</h3>{source && <p className="mb-3"><Badge tone={source.startsWith('Captured') ? 'green' : 'blue'}>{source}</Badge></p>}<Insights ins={ins} utterances={conv.utterances} /></Card>}
    </div>
  );
}

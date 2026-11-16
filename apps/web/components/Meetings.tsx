'use client';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { EyeOff, FileUp, Mic, MicOff, Send, X } from 'lucide-react';
import { api } from '@/lib/api';
import type {
  ClientRequest, MeetingCapture, MeetingEvidence, MeetingInsight, MeetingListItem, MeetingMode, MeetingParticipant,
  MeetingParticipantIn, MeetingSession, MeetingSharedItem, MeetingTurn, MeProject, TeamPerson,
} from '@/lib/api';
import { formatDate, formatDateTime } from '@/lib/format';
import {
  captureKindLabel, captureStatusLabel, clientsFor, confidencePct, CONSENT_TEXT, expectedIdentity, identityLabel, insightBasisLabel,
  insightKindLabel, isPrivateMode, MEET_IMPORT_NOTE, meetingActionError, MEETING_MODES, MIC_NOTE, MODE_QUESTION, modeBadge,
  modeDescription, parseMeetExport, speakerName, startBlocker, eventTimeLabel, transcriptWindow,
} from '@/lib/meetings';
import { attributionLabel, epistemicLabel, isDevelopmentOrigin, originLabel, surfaceLabel } from '@/lib/liveAudio';
import { evidenceRef, newClientKey } from '@/lib/workspace';
import { Badge, Empty } from './ui';

const listCls = 'divide-y divide-slate-100';
const rowCls = 'min-w-0 py-2.5 first:pt-0 last:pb-0';

export function ModeBadge({ mode }: { mode: string }) {
  const b = modeBadge(mode);
  return <span data-testid="mode-badge"><Badge tone={b.tone}>{b.label}</Badge></span>;
}

export function IdentityBadge({ status }: { status: string | null | undefined }) {
  const b = identityLabel(status);
  return <span data-testid="identity-badge"><Badge tone={b.tone}>{b.label}</Badge></span>;
}

export function MeetingEvidenceChips({ evidence }: { evidence: MeetingEvidence[] | null | undefined }) {
  const list = (evidence ?? []).filter((e) => e && typeof e.table === 'string');
  if (!list.length) return null;
  return (
    <ul className="mt-1 flex flex-wrap gap-1" aria-label="Evidence">
      {list.map((e, i) => (
        <li key={`${e.table}-${e.id}-${i}`} data-testid="evidence-chip"
          className="inline-flex max-w-full items-center rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 font-mono text-[11px] text-slate-600">
          <span className="truncate">{evidenceRef({ table: e.table, id: e.id ?? undefined })}</span>
        </li>
      ))}
    </ul>
  );
}

// ───────────────────────── list ─────────────────────────

export function MeetingList({ items }: { items: MeetingListItem[] }) {
  return (
    <ul className={listCls} data-testid="meeting-list">
      {items.map((m) => (
        <li key={m.id} className={rowCls} data-testid="meeting-row">
          <div className="flex flex-wrap items-center gap-2">
            <ModeBadge mode={m.mode} />
            {m.status !== 'active' && <Badge>Ended</Badge>}
            {!m.is_organiser && <Badge tone="indigo">Participant</Badge>}
            <Link href={`/meetings/${m.id}`} className="min-w-0 flex-1 break-words font-medium text-indigo-700 hover:underline">{m.title}</Link>
          </div>
          <p className="mt-0.5 text-xs text-slate-500" data-testid="meeting-time">Held {eventTimeLabel(m, m.timezone)}</p>
        </li>
      ))}
    </ul>
  );
}

// ───────────────────────── start form ─────────────────────────

type DraftParticipant = MeetingParticipantIn & { key: string };

export function StartMeeting({ projects, requests, colleagues, onCancel }: {
  projects: MeProject[]; requests: ClientRequest[]; colleagues: TeamPerson[]; onCancel: () => void;
}) {
  const router = useRouter();
  const [title, setTitle] = useState('');
  const [mode, setMode] = useState<MeetingMode | ''>('');
  const [consent, setConsent] = useState(false);
  const [projectId, setProjectId] = useState('');
  const [clientId, setClientId] = useState('');
  const [people, setPeople] = useState<DraftParticipant[]>([]);
  const [colleague, setColleague] = useState('');
  const [internalName, setInternalName] = useState('');
  const [guestName, setGuestName] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const clients = useMemo(() => clientsFor(requests, projectId || null), [requests, projectId]);
  useEffect(() => { if (clientId && !clients.some((c) => String(c.id) === clientId)) setClientId(''); }, [clients, clientId]);
  const blocker = startBlocker({ title, mode, consent, projectId, clientId });

  const add = (p: MeetingParticipantIn) => setPeople((xs) => [...xs, { ...p, key: newClientKey() }]);
  const addColleague = () => {
    const c = colleagues.find((x) => String(x.employee.id) === colleague);
    if (!c) return;
    add({ employee_id: Number(c.employee.id), display_name: c.employee.name, external: false });
    setColleague('');
  };
  const addInternal = () => { if (!internalName.trim()) return; add({ display_name: internalName.trim(), external: false }); setInternalName(''); };
  const addGuest = () => { add({ display_name: guestName.trim() || undefined, external: true }); setGuestName(''); };

  async function start() {
    if (blocker || !mode) return;
    setBusy(true); setErr(null);
    try {
      const s = await api.startMeeting({
        title: title.trim(), mode, consent_confirmed: mode !== 'off' && consent,
        project_id: projectId ? Number(projectId) : undefined, client_id: mode === 'client' && clientId ? Number(clientId) : undefined,
        source: 'transcript',
        participants: people.map((p) => (p.employee_id !== undefined
          ? { employee_id: p.employee_id, external: false }
          : { display_name: p.display_name, external: p.external })),
      });
      router.push(`/meetings/${s.id}`);
    } catch (e) {
      setErr(meetingActionError(e, 'Could not start the meeting.'));
      setBusy(false);
    }
  }

  return (
    <div className="space-y-4 text-sm" data-testid="start-meeting">
      <fieldset>
        <legend className="mb-2 font-semibold text-slate-900">{MODE_QUESTION}</legend>
        <div className="grid gap-2 sm:grid-cols-2" role="radiogroup" aria-label={MODE_QUESTION}>
          {MEETING_MODES.map((m) => (
            <label key={m.value} data-testid={`mode-option-${m.value}`}
              className={`flex min-w-0 cursor-pointer items-start gap-2 rounded-md border p-3 ${mode === m.value ? 'border-indigo-500 bg-indigo-50' : 'border-slate-200 hover:bg-slate-50'}`}>
              <input type="radio" name="meeting-mode" value={m.value} checked={mode === m.value} onChange={() => setMode(m.value)} className="mt-0.5" />
              <span className="min-w-0">
                <span className="block font-medium text-slate-900">{m.label}</span>
                <span className="block break-words text-xs text-slate-600">{m.description}</span>
              </span>
            </label>
          ))}
        </div>
      </fieldset>

      <div>
        <label htmlFor="meeting-title" className="label">Meeting title</label>
        <input id="meeting-title" className="input" maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} />
      </div>

      {mode !== 'off' && (
        <div className="grid gap-3 sm:grid-cols-2">
          <div className="min-w-0">
            <label htmlFor="meeting-project" className="label">Project (optional)</label>
            <select id="meeting-project" className="input" value={projectId} onChange={(e) => setProjectId(e.target.value)}>
              <option value="">No project</option>
              {projects.map((p) => <option key={String(p.id)} value={String(p.id)}>{p.code} · {p.name}</option>)}
            </select>
          </div>
          {mode === 'client' && (
            <div className="min-w-0">
              <label htmlFor="meeting-client" className="label">Client (required)</label>
              <select id="meeting-client" className="input" value={clientId} onChange={(e) => setClientId(e.target.value)}>
                <option value="">Choose a client</option>
                {clients.map((c) => <option key={String(c.id)} value={String(c.id)}>{c.name}</option>)}
              </select>
              {clients.length === 0 && (
                <p className="mt-1 text-xs text-slate-500">No client is linked to {projectId ? 'this project' : 'your projects'} in the records you can see.</p>
              )}
            </div>
          )}
        </div>
      )}

      {mode !== 'off' && (
        <div className="space-y-2" data-testid="participants-editor">
          <p className="font-semibold text-slate-900">Participants</p>
          <p className="text-xs text-slate-500">You are added automatically as the organiser (verified).</p>
          {colleagues.length > 0 && (
            <div className="flex flex-wrap items-end gap-2">
              <div className="min-w-0 flex-1">
                <label htmlFor="meeting-colleague" className="label">Colleague from your team</label>
                <select id="meeting-colleague" className="input" value={colleague} onChange={(e) => setColleague(e.target.value)}>
                  <option value="">Choose a colleague</option>
                  {colleagues.map((c) => <option key={String(c.employee.id)} value={String(c.employee.id)}>{c.employee.name}</option>)}
                </select>
              </div>
              <button type="button" className="btn-secondary" onClick={addColleague} disabled={!colleague}>Add colleague</button>
            </div>
          )}
          <div className="flex flex-wrap items-end gap-2">
            <div className="min-w-0 flex-1">
              <label htmlFor="meeting-internal-name" className="label">Internal person (typed name — shown as Claimed)</label>
              <input id="meeting-internal-name" className="input" maxLength={120} value={internalName} onChange={(e) => setInternalName(e.target.value)} />
            </div>
            <button type="button" className="btn-secondary" onClick={addInternal} disabled={!internalName.trim()}>Add person</button>
          </div>
          <div className="flex flex-wrap items-end gap-2">
            <div className="min-w-0 flex-1">
              <label htmlFor="meeting-guest-name" className="label">External guest name</label>
              <input id="meeting-guest-name" className="input" maxLength={120} value={guestName} onChange={(e) => setGuestName(e.target.value)} />
            </div>
            <button type="button" className="btn-secondary" onClick={addGuest}>Add guest</button>
          </div>
          {people.length > 0 && (
            <ul className="flex flex-wrap gap-2" data-testid="draft-participants">
              {people.map((p) => (
                <li key={p.key} className="inline-flex max-w-full items-center gap-1.5 rounded-full border border-slate-200 bg-white py-0.5 pl-2 pr-1 text-xs">
                  <span className="truncate">{p.display_name || 'Guest'}</span>
                  {p.external && <Badge>External</Badge>}
                  <IdentityBadge status={expectedIdentity(p)} />
                  <button type="button" aria-label={`Remove ${p.display_name || 'guest'}`} className="rounded p-0.5 hover:bg-slate-100"
                    onClick={() => setPeople((xs) => xs.filter((x) => x.key !== p.key))}><X className="h-3 w-3" /></button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      {mode && mode !== 'off' && (
        <label className="flex items-start gap-2 rounded-md border border-amber-200 bg-amber-50 p-3 text-amber-900">
          <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} className="mt-0.5" data-testid="consent" />
          <span>{CONSENT_TEXT}</span>
        </label>
      )}

      {blocker && <p className="text-xs text-slate-500" data-testid="start-blocker">{blocker}</p>}
      {err && <p role="alert" className="break-words text-sm text-red-700" data-testid="start-error">{err}</p>}
      <div className="flex flex-wrap gap-2">
        <button type="button" className="btn-primary" onClick={() => void start()} disabled={!!blocker || busy} data-testid="start-submit">
          {busy ? 'Starting…' : 'Start meeting'}
        </button>
        <button type="button" className="btn-secondary" onClick={onCancel} disabled={busy}>Cancel</button>
      </div>
    </div>
  );
}

// ───────────────────────── session view ─────────────────────────

export function MeetingHeader({ s }: { s: MeetingSession }) {
  return (
    <div className="space-y-3" data-testid="meeting-header">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <ModeBadge mode={s.mode} />
        <Badge tone={s.status === 'active' ? 'emerald' : 'slate'}>{s.status === 'active' ? 'In progress' : 'Ended'}</Badge>
        {s.consent_confirmed && <Badge>Consent confirmed</Badge>}
        <span className="text-xs text-slate-500" data-testid="meeting-time">Held {eventTimeLabel(s, s.timezone)}{s.ended_at ? ` · ended (recorded) ${formatDateTime(s.ended_at)}` : ''}</span>
      </div>
      <p className="break-words text-sm text-slate-600">{modeDescription(s.mode)}</p>
      {isPrivateMode(s.mode) && (
        <div role="note" data-testid="private-banner" className="flex items-start gap-2 rounded-md border border-indigo-200 bg-indigo-50 p-3 text-sm text-indigo-900">
          <EyeOff className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
          <span><span className="font-semibold">Private to you.</span> Nothing SecondSeat finds in this meeting is shown or said to the {s.mode === 'client' ? 'client' : 'other participants'}.</span>
        </div>
      )}
      {s.mode === 'off' && (
        <p role="note" className="rounded-md border border-slate-200 bg-slate-50 p-3 text-sm text-slate-700" data-testid="off-note">
          SecondSeat is not active for this meeting. Nothing is recorded or analysed.
        </p>
      )}
    </div>
  );
}

export function ParticipantsView({ items }: { items: MeetingParticipant[] }) {
  if (!items.length) return <Empty>No participants.</Empty>;
  return (
    <ul className={listCls} data-testid="meeting-participants">
      {items.map((p, i) => (
        <li key={p.id} className={`${rowCls} flex flex-wrap items-center gap-2 text-sm`} data-testid="meeting-participant">
          <span className="min-w-0 break-words font-medium text-slate-800">{p.display_name}</span>
          {i === 0 && !p.external && <Badge tone="indigo">Organiser</Badge>}
          {p.external ? <Badge>External</Badge> : <Badge>Internal</Badge>}
          <IdentityBadge status={p.identity_status} />
        </li>
      ))}
    </ul>
  );
}

export function InsightView({ i }: { i: MeetingInsight | MeetingSharedItem }) {
  const k = insightKindLabel(i.kind);
  const b = insightBasisLabel(i.basis);
  const full = 'confidence' in i ? i : null;
  return (
    <li className={rowCls} data-testid="insight" data-kind={i.kind}>
      <div className="flex flex-wrap items-center gap-2">
        <span data-testid="insight-kind"><Badge tone={k.tone}>{k.label}</Badge></span>
        <span data-testid="basis-badge"><Badge tone={b.tone}>{b.label}</Badge></span>
        {full && full.epistemic_status && full.epistemic_status !== full.basis && (
          <span data-testid="epistemic-badge"><Badge tone={epistemicLabel(full.epistemic_status).tone}>{epistemicLabel(full.epistemic_status).label}</Badge></span>
        )}
        {full && <span className="text-xs text-slate-500" data-testid="insight-confidence">Confidence {confidencePct(full.confidence)}</span>}
        {full?.surface && <span className="text-xs text-slate-500" data-testid="insight-surface">{surfaceLabel(full.surface)}</span>}
        {full && isDevelopmentOrigin(full.transcript_origin) && (
          <span title={originLabel('dev_fixture').title} data-testid="insight-dev-origin"><Badge tone="amber">From a development transcript</Badge></span>
        )}
      </div>
      <p className="mt-1 break-words font-medium text-slate-900" data-testid="insight-title">{i.title}</p>
      <p className="mt-0.5 whitespace-pre-line break-words text-sm text-slate-700">{i.detail}</p>
      {full && (
        <>
          <MeetingEvidenceChips evidence={full.evidence} />
          {full.suggested_action && <p className="mt-1 break-words text-sm text-indigo-800"><span className="font-medium">Suggested action:</span> {full.suggested_action}</p>}
          {full.utterance && (
            <p className="mt-1 break-words text-xs text-slate-500">In response to {speakerName(full.speaker_label)}: “{full.utterance}”</p>
          )}
          {full.room_explanation && (
            <p className="mt-1 break-words text-xs font-medium text-slate-600" data-testid="room-explanation" data-decision={full.room_decision ?? ''}>{full.room_explanation}</p>
          )}
          {full.policy_rule && <p className="mt-1 break-words text-[11px] text-slate-500" data-testid="policy-rule">Policy: {full.policy_rule}</p>}
        </>
      )}
    </li>
  );
}

export function SharedView({ items, note, mode }: { items: MeetingSharedItem[]; note?: string; mode: string }) {
  return (
    <div data-testid="meeting-shared">
      {items.length === 0
        ? <Empty>{isPrivateMode(mode) ? 'Nothing is said to the meeting in client and confidential meetings.' : 'SecondSeat has not said anything to the meeting.'}</Empty>
        : <ul className={listCls}>{items.map((x, n) => <InsightView key={n} i={x} />)}</ul>}
      {note && <p className="mt-3 break-words text-xs text-slate-500">{note}</p>}
    </div>
  );
}

export function PrivateView({ items }: { items: MeetingInsight[] }) {
  const priv = items.filter((x) => x.audience === 'private');
  return (
    <div data-testid="meeting-private">
      {priv.length === 0 ? <Empty>Nothing private for you yet.</Empty> : <ul className={listCls}>{[...priv].reverse().map((x) => <InsightView key={x.id} i={x} />)}</ul>}
    </div>
  );
}

function SpeakerMapper({ t, sessionId, participants, onMapped }: { t: MeetingTurn; sessionId: string; participants: MeetingParticipant[]; onMapped: () => void }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function map(pid: string) {
    if (!pid) return;
    setBusy(true); setErr(null);
    try { await api.mapSpeaker(sessionId, t.id, Number(pid)); onMapped(); }
    catch (e) { setErr(meetingActionError(e, 'Could not record who spoke.')); }
    finally { setBusy(false); }
  }
  return (
    <span className="inline-flex flex-wrap items-center gap-1">
      <label className="sr-only" htmlFor={`map-${t.id}`}>Who said this?</label>
      <select id={`map-${t.id}`} className="input !w-auto !py-0.5 text-xs" disabled={busy} value="" onChange={(e) => void map(e.target.value)} data-testid="map-speaker">
        <option value="">{t.attribution_source === 'unknown' ? 'Who said this?' : 'Change speaker…'}</option>
        {participants.map((p) => <option key={p.id} value={String(p.id)}>{p.display_name} ({identityLabel(p.identity_status).label})</option>)}
      </select>
      {err && <span role="alert" className="text-red-700">{err}</span>}
    </span>
  );
}

export function TranscriptView({ items, mapping }: { items: MeetingTurn[]; mapping?: { sessionId: string; participants: MeetingParticipant[]; onMapped: () => void } }) {
  const [all, setAll] = useState(false);
  if (!items.length) return <Empty>No turns recorded yet.</Empty>;
  const { visible, hidden } = all ? { visible: items, hidden: 0 } : transcriptWindow(items);
  return (
    <>
    {hidden > 0 && (
      <button type="button" className="btn-secondary mb-2 !py-1 text-xs" onClick={() => setAll(true)} data-testid="transcript-show-earlier">
        Show {hidden} earlier turn{hidden === 1 ? '' : 's'}
      </button>
    )}
    <ol className={listCls} data-testid="meeting-transcript">
      {visible.map((t) => (
        <li key={t.id} className={rowCls} data-testid="transcript-turn">
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span className="font-semibold text-slate-900" data-testid="turn-speaker">{speakerName(t.speaker_label)}</span>
            <IdentityBadge status={t.identity_status} />
            {t.external && <Badge>External</Badge>}
            <span className="text-slate-500" title={attributionLabel(t.attribution_source)}>Attribution {confidencePct(t.attribution_confidence)}</span>
            {t.attribution_source && t.attribution_source !== 'organiser_selected' && (
              <span className="text-slate-500" data-testid="attribution-source">{attributionLabel(t.attribution_source)}</span>
            )}
            {t.transcript_origin && t.transcript_origin !== 'typed' && (
              <span title={originLabel(t.transcript_origin).title} data-testid="turn-origin"><Badge tone={originLabel(t.transcript_origin).tone}>{originLabel(t.transcript_origin).label}</Badge></span>
            )}
            <span className="text-slate-400">{eventTimeLabel(t)}</span>
            {mapping && t.transcript_origin && t.transcript_origin !== 'typed' && <SpeakerMapper t={t} {...mapping} />}
          </div>
          <p className="mt-0.5 whitespace-pre-line break-words text-sm text-slate-800">{t.text}</p>
        </li>
      ))}
    </ol>
    </>
  );
}

// Minimal Web Speech API typings (same pattern as AssistantConsole).
interface SpeechRec {
  lang: string; interimResults: boolean; continuous: boolean;
  onresult: ((e: { resultIndex: number; results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }) => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void; stop: () => void; abort: () => void;
}
type SpeechRecCtor = new () => SpeechRec;
function getSpeechRec(): SpeechRecCtor | null {
  if (typeof window === 'undefined') return null;
  const w = window as unknown as { SpeechRecognition?: SpeechRecCtor; webkitSpeechRecognition?: SpeechRecCtor };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

export function Composer({ s, onSent }: { s: MeetingSession; onSent: () => void }) {
  const me = s.participants[0];
  const [speaker, setSpeaker] = useState(me ? String(me.id) : '');
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const keyRef = useRef<string | null>(null);
  const recRef = useRef<SpeechRec | null>(null);
  const [listening, setListening] = useState(false);
  const [micSupported, setMicSupported] = useState(false);
  useEffect(() => { setMicSupported(!!getSpeechRec()); return () => recRef.current?.abort(); }, []);

  const changeText = (v: string) => { setText(v); keyRef.current = null; };

  async function send() {
    const t = text.trim();
    if (!t || busy) return;
    if (!keyRef.current) keyRef.current = newClientKey();
    setBusy(true); setMsg(null);
    try {
      const r = await api.meetingSay(s.id, { text: t, participant_id: speaker ? Number(speaker) : undefined, client_key: keyRef.current });
      keyRef.current = null;
      setText('');
      const n = r.insights.length;
      setMsg({ ok: true, text: r.duplicate ? 'Already recorded; nothing new was added.' : `Recorded.${n ? ` ${n} new insight${n === 1 ? '' : 's'}.` : ''}${r.captures.length ? ` ${r.captures.length} proposed capture${r.captures.length === 1 ? '' : 's'}.` : ''}` });
      onSent();
    } catch (e) {
      setMsg({ ok: false, text: meetingActionError(e, 'Could not add the turn.') });
    } finally { setBusy(false); }
  }

  const toggleMic = useCallback(() => {
    if (listening) { recRef.current?.stop(); return; }
    const Ctor = getSpeechRec();
    if (!Ctor) { setMsg({ ok: false, text: 'Speech recognition is not supported in this browser. Type instead.' }); return; }
    const rec = new Ctor();
    rec.lang = 'en-IN'; rec.interimResults = true; rec.continuous = false;
    if (me) setSpeaker(String(me.id)); // the microphone is only ever the signed-in organiser's own voice
    rec.onresult = (e) => {
      let out = '';
      for (let n = 0; n < e.results.length; n++) out += e.results[n][0].transcript;
      setText(out); keyRef.current = null;
    };
    rec.onerror = (e) => {
      if (e.error === 'aborted' || e.error === 'no-speech') return;
      const m: Record<string, string> = {
        'not-allowed': 'Microphone permission was denied. You can type instead.',
        'audio-capture': 'No microphone was found. You can type instead.',
        network: 'The browser’s speech service could not be reached. You can type instead.',
      };
      setMsg({ ok: false, text: m[e.error] ?? `Speech recognition error: ${e.error}.` });
    };
    rec.onend = () => { setListening(false); recRef.current = null; };
    recRef.current = rec;
    try { rec.start(); setListening(true); setMsg(null); } catch { setMsg({ ok: false, text: 'Could not start speech recognition.' }); }
  }, [listening, me]);

  return (
    <div className="space-y-2 text-sm" data-testid="meeting-composer">
      <div className="grid gap-2 sm:grid-cols-[minmax(0,14rem)_minmax(0,1fr)]">
        <div className="min-w-0">
          <label htmlFor="turn-speaker" className="label">Speaker</label>
          <select id="turn-speaker" className="input" value={speaker} onChange={(e) => setSpeaker(e.target.value)} disabled={listening}>
            {s.participants.map((p) => (
              <option key={p.id} value={String(p.id)}>{p.display_name}{p.external ? ' (external)' : ''} — {identityLabel(p.identity_status).label}</option>
            ))}
          </select>
        </div>
        <div className="min-w-0">
          <label htmlFor="turn-text" className="label">What was said</label>
          <textarea id="turn-text" className="input min-h-[64px]" maxLength={4000} value={text} onChange={(e) => changeText(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) void send(); }} />
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" className="btn-primary" onClick={() => void send()} disabled={busy || !text.trim()} data-testid="turn-send">
          <Send className="h-4 w-4" aria-hidden /> {busy ? 'Sending…' : 'Send'}
        </button>
        {micSupported && (
          <button type="button" className="btn-secondary" onClick={toggleMic} aria-pressed={listening} data-testid="use-mic">
            {listening ? <MicOff className="h-4 w-4" aria-hidden /> : <Mic className="h-4 w-4" aria-hidden />} {listening ? 'Stop microphone' : 'Use my microphone'}
          </button>
        )}
      </div>
      <p className="text-xs text-slate-500" data-testid="mic-note">{MIC_NOTE}</p>
      {msg && <p role={msg.ok ? 'status' : 'alert'} className={`break-words ${msg.ok ? 'text-emerald-700' : 'text-red-700'}`} data-testid="turn-msg">{msg.text}</p>}
    </div>
  );
}

export function MeetImport({ s, onImported }: { s: MeetingSession; onImported: () => void }) {
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  async function onFile(f: File | undefined) {
    if (!f) return;
    setBusy(true); setMsg(null);
    try {
      const payload = parseMeetExport(await f.text());
      const r = await api.importMeetTranscript(s.id, payload);
      const dup = r.duplicates ? ` ${r.duplicates} already imported turn${r.duplicates === 1 ? ' was' : 's were'} skipped.` : '';
      setMsg({ ok: true, text: `Imported ${r.imported} turn${r.imported === 1 ? '' : 's'}: ${r.insights} insight${r.insights === 1 ? '' : 's'}, ${r.captures} proposed capture${r.captures === 1 ? '' : 's'}.${dup}` });
      onImported();
    } catch (e) {
      setMsg({ ok: false, text: meetingActionError(e, 'Could not import the transcript.') });
    } finally {
      setBusy(false);
      if (inputRef.current) inputRef.current.value = '';
    }
  }

  return (
    <div className="space-y-2 text-sm" data-testid="meet-import">
      <label htmlFor="meet-import-file" className="label inline-flex items-center gap-1"><FileUp className="h-4 w-4" aria-hidden /> Import Google Meet transcript (JSON)</label>
      <input id="meet-import-file" ref={inputRef} type="file" accept="application/json,.json" disabled={busy}
        className="block w-full min-w-0 text-xs text-slate-600 file:mr-2 file:rounded-md file:border file:border-slate-300 file:bg-white file:px-2 file:py-1"
        onChange={(e) => void onFile(e.target.files?.[0])} />
      <p className="text-xs text-slate-500">{MEET_IMPORT_NOTE}</p>
      {busy && <p role="status" className="text-xs text-slate-500">Importing…</p>}
      {msg && <p role={msg.ok ? 'status' : 'alert'} className={`break-words ${msg.ok ? 'text-emerald-700' : 'text-red-700'}`}>{msg.text}</p>}
    </div>
  );
}

function CaptureRow({ c, sessionId, canDecide, onDecided }: { c: MeetingCapture; sessionId: string; canDecide: boolean; onDecided: () => void }) {
  const [busy, setBusy] = useState(false);
  const [confirmDiscard, setConfirmDiscard] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const st = captureStatusLabel(c.status);
  async function decide(d: 'confirm' | 'discard') {
    setBusy(true); setErr(null);
    try { await api.meetingDecideCapture(sessionId, c.id, d); setConfirmDiscard(false); onDecided(); }
    catch (e) { setErr(meetingActionError(e, 'Could not record the decision.')); }
    finally { setBusy(false); }
  }
  return (
    <li className={rowCls} data-testid="capture">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone="indigo">{captureKindLabel(c.kind)}</Badge>
        <Badge tone={st.tone}>{st.label}</Badge>
        {isDevelopmentOrigin(c.transcript_origin) && (
          <span title={originLabel('dev_fixture').title} data-testid="capture-dev-origin"><Badge tone="amber">From a development transcript</Badge></span>
        )}
      </div>
      <p className="mt-1 break-words text-slate-800">{c.text}</p>
      <p className="mt-0.5 text-xs text-slate-500">
        {c.kind === 'commitment' ? `Owner: ${c.owner_name ?? 'no verified owner'}` : null}
        {c.kind === 'commitment' && c.due_on ? ` · due ${formatDate(c.due_on)}` : null}
        {c.kind === 'commitment_change' && c.related_commitment_id ? `Proposed new date for commitment #${c.related_commitment_id}${c.due_on ? `: ${formatDate(c.due_on)}` : ''}. Confirming records the change; it does not alter the commitment. ` : null}
        {c.linked_table ? `${c.kind === 'commitment' ? ' · ' : ''}Recorded as ${c.linked_table} #${c.linked_id}` : null}
      </p>
      {canDecide && c.status === 'proposed' && (
        <div className="mt-2 flex flex-wrap gap-2">
          <button type="button" className="btn-primary !py-1" disabled={busy} onClick={() => void decide('confirm')}>Confirm</button>
          {confirmDiscard ? (
            <span role="alertdialog" aria-label="Confirm discard" className="inline-flex flex-wrap items-center gap-2 rounded-md border border-amber-200 bg-amber-50 px-2 py-1 text-xs text-amber-900">
              Discard this capture? It cannot be confirmed later.
              <button type="button" className="btn-secondary !py-1" disabled={busy} onClick={() => void decide('discard')}>{busy ? 'Discarding…' : 'Discard'}</button>
              <button type="button" className="btn-secondary !py-1" disabled={busy} onClick={() => setConfirmDiscard(false)}>Keep</button>
            </span>
          ) : (
            <button type="button" className="btn-secondary !py-1" disabled={busy} onClick={() => setConfirmDiscard(true)}>Discard</button>
          )}
        </div>
      )}
      {err && <p role="alert" className="mt-1 break-words text-sm text-red-700" data-testid="capture-error">{err}</p>}
    </li>
  );
}

export function CapturesView({ items, sessionId, canDecide, onDecided }: { items: MeetingCapture[]; sessionId: string; canDecide: boolean; onDecided: () => void }) {
  return (
    <div data-testid="meeting-captures">
      {items.length === 0 ? <Empty>Nothing captured yet.</Empty> : (
        <ul className={listCls}>{items.map((c) => <CaptureRow key={c.id} c={c} sessionId={sessionId} canDecide={canDecide} onDecided={onDecided} />)}</ul>
      )}
      <p className="mt-3 text-xs text-slate-500">A capture becomes an organisational record only when you confirm it. A commitment needs a verified internal owner.</p>
    </div>
  );
}

export function EndMeeting({ s, onEnded }: { s: MeetingSession; onEnded: () => void }) {
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function end() {
    setBusy(true); setErr(null);
    try { await api.endMeeting(s.id); setConfirming(false); onEnded(); }
    catch (e) { setErr(meetingActionError(e, 'Could not end the meeting.')); }
    finally { setBusy(false); }
  }
  return (
    <div className="flex flex-wrap items-center gap-2">
      {confirming ? (
        <div role="alertdialog" aria-label="Confirm end meeting" className="flex flex-wrap items-center gap-2 rounded-md border border-amber-200 bg-amber-50 p-2 text-xs text-amber-900">
          <span>End the meeting? Nothing more can be added.</span>
          <button type="button" className="btn-primary !py-1" disabled={busy} onClick={() => void end()}>{busy ? 'Ending…' : 'End meeting'}</button>
          <button type="button" className="btn-secondary !py-1" disabled={busy} onClick={() => setConfirming(false)}>Cancel</button>
        </div>
      ) : (
        <button type="button" className="btn-secondary" onClick={() => setConfirming(true)} data-testid="end-meeting">End meeting</button>
      )}
      {err && <p role="alert" className="break-words text-sm text-red-700">{err}</p>}
    </div>
  );
}

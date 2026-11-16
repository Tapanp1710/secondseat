'use client';
import { useCallback, useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { Mic, Square } from 'lucide-react';
import { useBiz } from '@/components/BizContext';
import { Orb } from '@/components/Orb';
import { DemoRecording } from '@/components/DemoRecording';
import { SpeakerEnrol } from '@/components/SpeakerEnrol';
import { TranscriptList, TxnCards } from '@/components/Conversation';
import { useLiveCapture } from '@/components/useLiveCapture';
import { Badge, Button, Card, ErrorBox, PageTitle } from '@/components/ui';
import { api, errorText, newKey, type ConversationDetail, type LiveEvent, type ProviderInfo } from '@/lib/api';
import { parseScript } from '@/lib/format';
import { counterOrbState } from '@/lib/orbState';
import { providerLabel, providerReady } from '@/lib/transcript';

const SAMPLE = 'customer: I need one kg of potatoes for 50 rupees\nshopkeeper: It is 60\ncustomer: Make it 55\nshopkeeper: Okay, 55';

const ORB_TEXT = {
  idle: 'Idle. Not listening.',
  listening: 'Listening to the counter',
  processing: 'Working on what it heard',
  speaking: 'Speaking',
  confirmation: 'Waiting for your confirmation',
  error: 'Something went wrong',
} as const;

export default function Counter() {
  const { id, isOwner } = useBiz();
  const [conv, setConv] = useState<ConversationDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [pending, setPending] = useState(0);
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const [partial, setPartial] = useState('');
  const [script, setScript] = useState(SAMPLE);
  const [scripting, setScripting] = useState(false);
  const [scriptMsg, setScriptMsg] = useState('');
  // Sunday asks about waiting sales only when the shopkeeper chooses (never during a capture); the answer is a button.
  const [speaking, setSpeaking] = useState(false);
  const [speakLevel, setSpeakLevel] = useState(0);
  const [asked, setAsked] = useState('');
  const [uploading, setUploading] = useState(false);
  const [provider, setProvider] = useState<ProviderInfo | null>(null);
  const [providerErr, setProviderErr] = useState(false);
  const refreshing = useRef(false);
  const refreshAgain = useRef(false);

  useEffect(() => {
    let live = true;
    api.liveProvider().then((p) => { if (live) setProvider(p); }).catch(() => { if (live) setProviderErr(true); });
    return () => { live = false; };
  }, []);

  const cid = conv && conv.status === 'active' ? conv.id : null;

  const refresh = useCallback(async (convId?: string) => {
    // A refresh asked for while one is in flight is not dropped: it runs once more afterwards, so the page always ends
    // on the state after the latest change (a sent line, an ended conversation), not on a read that started before it.
    if (refreshing.current) { refreshAgain.current = true; return; }
    refreshing.current = true;
    try {
      do {
        refreshAgain.current = false;
        const target = convId ?? conv?.id;
        const [d, p] = await Promise.all([target ? api.conversation(id, target) : Promise.resolve(null), api.decisions(id, 'pending')]);
        if (d) setConv(d);
        setPending(p.items.length);
      } while (refreshAgain.current);
    } catch (e) { setErr(errorText(e)); }
    finally { refreshing.current = false; refreshAgain.current = false; }
  }, [id, conv?.id]);

  // Resume the latest active counter conversation, if any.
  useEffect(() => {
    let live = true;
    (async () => {
      try {
        const list = await api.conversations(id, 'counter');
        const active = list.items.find((c) => c.status === 'active');
        if (active && live) setConv(await api.conversation(id, active.id));
        const p = await api.decisions(id, 'pending');
        if (live) setPending(p.items.length);
      } catch (e) { if (live) setErr(errorText(e)); }
      finally { if (live) setLoading(false); }
    })();
    return () => { live = false; };
  }, [id]);

  const capture = useLiveCapture(id, cid, (evs: LiveEvent[]) => {
    for (const e of evs) {
      if (e.type === 'partial') setPartial(String(e.text ?? ''));
      else if (e.type === 'final') setPartial('');
      else if (e.type === 'error') setErr(String(e.message ?? e.code ?? 'Live transcription error'));
    }
    void refresh();
  });

  // Poll server state while a conversation is open so decisions and negotiations show up without a reload.
  useEffect(() => {
    if (!cid) return;
    const t = setInterval(() => void refresh(), 3000);
    return () => clearInterval(t);
  }, [cid, refresh]);

  async function startConversation() {
    setBusy(true); setErr('');
    try {
      const c = await api.createConversation(id, 'counter', 'Counter');
      setConv({ ...c, utterances: [], transactions: [], decisions: [] });
      setConsent(false);
    } catch (e) { setErr(errorText(e)); }
    finally { setBusy(false); }
  }

  async function endConversation() {
    if (!conv) return;
    setBusy(true); setErr('');
    try {
      if (capture.capturing) await capture.stop();
      await api.endConversation(id, conv.id);
      await refresh(conv.id);
    } catch (e) { setErr(errorText(e)); }
    finally { setBusy(false); }
  }

  async function runScript() {
    if (!cid) return;
    const lines = parseScript(script);
    if (!lines.length) { setScriptMsg('No lines found. Start each line with customer:, shopkeeper: or unknown:'); return; }
    setScripting(true); setScriptMsg(''); setErr('');
    try {
      let n = 0;
      for (const l of lines) {
        await api.utterance(id, cid, { text: l.text, speaker_role: l.role, client_key: `${cid}-${newKey()}`, origin: 'demo_script' });
        n++;
        await refresh();
      }
      setScriptMsg(`Sent ${n} typed line${n === 1 ? '' : 's'}.`);
    } catch (e) { setErr(errorText(e)); }
    finally { setScripting(false); }
  }

  async function askPending() {
    try {
      const list = (await api.decisions(id, 'pending')).items;
      const d = list[list.length - 1]; // the oldest waiting decision
      if (!d) { setAsked('Nothing is waiting.'); return; }
      setAsked(d.question);
      const synth = typeof window !== 'undefined' ? window.speechSynthesis : undefined;
      if (!synth || typeof SpeechSynthesisUtterance === 'undefined') return; // text only: the question is shown on screen
      synth.cancel();
      const u = new SpeechSynthesisUtterance(d.question.replace(/₹/g, 'rupees '));
      u.lang = 'en-IN';
      u.onstart = () => setSpeaking(true);
      u.onboundary = () => setSpeakLevel(0.9);
      u.onend = () => { setSpeaking(false); setSpeakLevel(0); };
      u.onerror = () => { setSpeaking(false); setSpeakLevel(0); };
      synth.speak(u);
    } catch (e) { setErr(errorText(e)); }
  }
  useEffect(() => { // the voice level decays between word boundaries, so the orb moves with the real speech
    if (!speaking) return;
    const t = setInterval(() => setSpeakLevel((v) => Math.max(0.15, v * 0.8)), 80);
    return () => clearInterval(t);
  }, [speaking]);
  useEffect(() => () => { if (typeof window !== 'undefined') window.speechSynthesis?.cancel(); }, []);

  const hasError = !!err || !!capture.error;
  const orb = counterOrbState({
    error: hasError,
    capturing: capture.capturing,
    speaking,
    processing: capture.state === 'starting' || capture.state === 'stopping' || capture.backlog > 0 || scripting || busy || uploading,
    pendingDecisions: pending,
    serverPendingJobs: capture.serverPending,
  });
  const orbText = ORB_TEXT[orb];

  return (
    <div className="space-y-6">
      <PageTitle title="Counter" sub="Sunday listens only after you start it, and only for this conversation" />

      <Card className="flex flex-col items-center gap-3 py-8 text-center">
        <Orb state={orb} level={speaking ? speakLevel : capture.capturing ? capture.level : 0} size={240} />
        <p className="text-sm text-fog-300" role="status">{orbText}</p>
        {capture.reconnecting && <p className="text-xs text-amberx">Connection lost, retrying. Audio is held briefly and re-sent.</p>}
        {pending > 0 && <Link href={`/b/${id}/decisions`} className="text-sm text-amberx underline-offset-4 hover:underline">{pending} decision{pending === 1 ? '' : 's'} waiting for you</Link>}
        {pending > 0 && !capture.capturing && (
          <Button variant="ghost" onClick={() => void askPending()} disabled={speaking}>{speaking ? 'Asking…' : 'Ask me about the oldest one'}</Button>
        )}
        {asked && <p className="max-w-md text-sm text-fog-200" aria-live="polite" data-testid="sunday-question">{asked} <Link href={`/b/${id}/decisions`} className="text-amberx hover:underline">Answer in Decisions</Link></p>}
      </Card>

      {(err || capture.error) && <ErrorBox message={err || capture.error} onRetry={() => { setErr(''); capture.clearError(); void refresh(); }} />}

      <Card>
        <h2 className="mb-3 text-sm text-fog-300">Conversation</h2>
        {loading ? <p className="text-sm text-fog-500">Loading…</p> : !cid ? (
          <div className="space-y-3">
            <label className="flex items-start gap-2 text-sm">
              <input type="checkbox" className="mt-1" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
              <span>I confirm that people at this counter know Sunday may transcribe the conversation, and I agree to it.</span>
            </label>
            <p className="text-sm text-fog-300" data-testid="speech-provider">Speech recognition: <span className={provider && providerReady(provider) ? 'text-fog-100' : 'text-amberx'}>{providerErr ? 'Not available (cannot reach the server)' : provider ? providerLabel(provider) : 'checking…'}</span></p>
            {provider && !providerReady(provider) && <p className="text-xs text-amberx">{provider.detail || 'Live listening is off. You can still use the scripted demo below.'}</p>}
            <Button variant="primary" disabled={!consent || busy} onClick={() => void startConversation()}>{busy ? 'Starting…' : 'Start counter conversation'}</Button>
            {conv && conv.status === 'ended' && <p className="text-xs text-fog-500">The previous conversation ended. Decisions from it are in <Link className="text-glow-soft hover:underline" href={`/b/${id}/decisions`}>Decisions</Link>.</p>}
          </div>
        ) : (
          <div className="flex flex-wrap items-center gap-3">
            <Badge tone="green">Active</Badge>
            <Badge tone="slate" title="Conversation state reported by the server">{conv?.state}</Badge>
            <span className="text-xs text-fog-500">Speech recognition: {providerLabel(provider)}</span>
            {!capture.capturing
              ? <Button variant="primary" disabled={capture.state === 'starting'} onClick={() => void capture.start()}><Mic size={14} aria-hidden /> {capture.state === 'starting' ? 'Starting…' : 'Start listening'}</Button>
              : <Button onClick={() => void capture.stop()}><Square size={14} aria-hidden /> Stop listening</Button>}
            <Button variant="danger" disabled={busy || capture.state === 'stopping'} onClick={() => void endConversation()}>End conversation</Button>
            {capture.capturing && <span className="text-xs text-fog-500">Only speech is uploaded. Silence is dropped on this device.</span>}
          </div>
        )}
      </Card>

      {conv && (
        <div className="grid gap-4 lg:grid-cols-2 [&>*]:min-w-0">
          <Card><h2 className="mb-3 text-sm text-fog-300">Transcript</h2><TranscriptList items={conv.utterances} partial={partial} emptyHint="Nothing heard yet. Start listening or use the scripted demo below." /></Card>
          <Card><h2 className="mb-3 text-sm text-fog-300">Negotiations</h2><TxnCards txns={conv.transactions} /></Card>
        </div>
      )}

      <Card>
        <h2 className="text-sm text-fog-300">Scripted demo</h2>
        <p className="mt-1 text-xs text-amberx">Typed/scripted input, not audio. These lines skip the microphone and go straight to the same deal-detection pipeline.</p>
        <label className="mt-3 block text-sm">
          <span className="sr-only">Scripted lines</span>
          <textarea className="w-full rounded-lg border border-ink-600 bg-ink-900 p-3 font-mono text-sm" rows={5} value={script} onChange={(e) => setScript(e.target.value)} aria-label="Scripted lines, one per line, prefixed with customer: or shopkeeper:" />
        </label>
        <div className="mt-3 flex flex-wrap items-center gap-3">
          <Button variant="primary" disabled={!cid || scripting} onClick={() => void runScript()}>{scripting ? 'Sending…' : 'Send lines'}</Button>
          {!cid && <span className="text-xs text-fog-500">Start a counter conversation first.</span>}
          {scriptMsg && <span role="status" className="text-xs text-fog-300">{scriptMsg}</span>}
        </div>
      </Card>

      <DemoRecording biz={id} cid={cid} onBusy={setUploading} onError={setErr} onUploaded={() => void refresh()} />

      <SpeakerEnrol biz={id} owner={isOwner} />
    </div>
  );
}

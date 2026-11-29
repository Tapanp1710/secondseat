'use client';
import { useCallback, useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { Mic, Square } from 'lucide-react';
import { useBiz } from '@/components/BizContext';
import { Orb } from '@/components/Orb';
import { DemoRecording } from '@/components/DemoRecording';
import { SpeakerEnrol } from '@/components/SpeakerEnrol';
import { TranscriptList, TxnCards } from '@/components/Conversation';
import { DecisionCard } from '@/components/DecisionCard';
import { FlowSteps } from '@/components/FlowSteps';
import { VoiceLine, type VoiceState } from '@/components/VoiceLine';
import { useLiveCapture } from '@/components/useLiveCapture';
import { RedactConversation, RemovedNotice } from '@/components/RedactConversation';
import { canRedact, isRedacted } from '@/lib/privacy';
import { Badge, Button, Card, ErrorBox, PageTitle } from '@/components/ui';
import { api, errorText, newKey, type ConversationDetail, type Decision, type LiveEvent, type ProviderInfo, type Unit } from '@/lib/api';
import { flowState } from '@/lib/flow';
import { formatPaiseShort, formatQty } from '@/lib/format';
import { parseScript } from '@/lib/format';
import { micErrorText } from '@/lib/audio';
import { counterOrbState, ORB_STATUS_TEXT } from '@/lib/orbState';
import { providerLabel, providerReady } from '@/lib/transcript';

// A written sample (Hindi + Telugu words, romanised): the customer corrects the potato quantity ("3 kaadu, 4 kilo" = not 3,
// 4 kilo), bargains 40 -> 38, and leaves the onions undecided. Replayed line by line through the same pipeline.
const SAMPLE = [
  'customer: Aloo 3 kilo aur ullipaya 2 kilo. Aloo kitne ka?',
  'shopkeeper: Aloo 40.',
  'customer: 38 mein do.',
  'shopkeeper: Chalo 38. Ullipaya bhi 38 kavala? Nahi milega, ullipaya 45.',
  'customer: Aloo theek hai 38. Aloo 3 kaadu, 4 kilo kar do.',
  'shopkeeper: Haan 4 kilo, 38 wala.',
  'customer: Ullipaya baad mein chusta.',
].join('\n');
const REPLAY_GAP_MS = 700;

type Impact = { name: string; unit: Unit; before: number | null; after: number; orderId: number | null; revenueToday: number; ordersToday: number };

const UNDERSTANDING_MS = 1500;
const APPROVED_MS = 2000;
// The live-capture error text for a refused microphone (lib/audio.ts micErrorText): shown as permission_denied, not error.
const CAPTURE_DENIED_TEXT = micErrorText({ name: 'NotAllowedError' });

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
  // The oldest waiting sale is shown as TEXT only when the shopkeeper asks for it. Sunday never speaks at the counter:
  // customers would hear it and the live microphone could pick it up.
  const [asked, setAsked] = useState('');
  const [askBusy, setAskBusy] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [provider, setProvider] = useState<ProviderInfo | null>(null);
  const [providerErr, setProviderErr] = useState(false);
  const [impact, setImpact] = useState<Impact | null>(null);
  const stockBefore = useRef<Map<number, number>>(new Map());
  const refreshing = useRef(false);
  const refreshAgain = useRef(false);
  // Browser speech microphone of the "Speak a line" box (reported by VoiceLine on every phase change).
  const [voice, setVoice] = useState<VoiceState>({ phase: 'idle', levelSource: null });
  const [lineBusy, setLineBusy] = useState(false);
  // understanding: the server just returned MORE negotiations or proposed sales than before (a real result), for 1.5 s
  const [understanding, setUnderstanding] = useState(false);
  const counts = useRef<{ id: string; n: number } | null>(null);
  const understandTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  // outcome: 'approved' for 2 s after the server confirmed a decision, then 'applied' once stock/revenue were read back
  const [outcome, setOutcome] = useState<'approved' | 'applied' | null>(null);
  const outcomeSeq = useRef(0);
  const outcomeTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const readBackOk = useRef(false);
  const approvedShown = useRef(false);
  useEffect(() => () => {
    if (understandTimer.current) clearTimeout(understandTimer.current);
    if (outcomeTimer.current) clearTimeout(outcomeTimer.current);
  }, []);
  const resetOutcome = useCallback(() => {
    outcomeSeq.current++;
    if (outcomeTimer.current) { clearTimeout(outcomeTimer.current); outcomeTimer.current = null; }
    setOutcome(null);
  }, []);
  const noteResults = useCallback((d: ConversationDetail) => {
    const n = d.transactions.length + d.decisions.length;
    const prev = counts.current;
    counts.current = { id: d.id, n };
    if (!prev || prev.id !== d.id || n <= prev.n) return;
    setUnderstanding(true);
    if (understandTimer.current) clearTimeout(understandTimer.current);
    understandTimer.current = setTimeout(() => { understandTimer.current = null; setUnderstanding(false); }, UNDERSTANDING_MS);
  }, []);

  useEffect(() => {
    let live = true;
    api.liveProvider().then((p) => { if (live) setProvider(p); }).catch(() => { if (live) setProviderErr(true); });
    return () => { live = false; };
  }, []);

  const cid = conv && conv.status === 'active' && !isRedacted(conv) ? conv.id : null;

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
        if (d) { setConv(d); noteResults(d); }
        setPending(p.items.length);
      } while (refreshAgain.current);
    } catch (e) { setErr(errorText(e)); }
    finally { refreshing.current = false; refreshAgain.current = false; }
  }, [id, conv?.id, noteResults]);

  // Stock of each product with an open decision, read from the database before anyone confirms it.
  useEffect(() => {
    for (const d of conv?.decisions ?? []) {
      const pid = d.proposal.product_id;
      if (d.status === 'confirmed' || stockBefore.current.has(pid)) continue;
      stockBefore.current.set(pid, NaN);
      api.product(id, pid).then((p) => stockBefore.current.set(pid, p.stock_milli)).catch(() => stockBefore.current.delete(pid));
    }
  }, [conv?.decisions, id]);

  async function decisionChanged(d?: Decision) {
    const mine = d && d.status === 'confirmed' ? ++outcomeSeq.current : 0;
    if (mine) {
      // the server answered the confirm with success: approved now, applied only after the database read-back below
      readBackOk.current = false; approvedShown.current = false;
      setOutcome('approved');
      if (outcomeTimer.current) clearTimeout(outcomeTimer.current);
      outcomeTimer.current = setTimeout(() => {
        outcomeTimer.current = null;
        if (mine !== outcomeSeq.current) return;
        approvedShown.current = true;
        setOutcome(readBackOk.current ? 'applied' : null);
      }, APPROVED_MS);
    }
    await refresh();
    if (!d || d.status !== 'confirmed') return;
    try {
      const [p, s] = await Promise.all([api.product(id, d.proposal.product_id), api.summary(id)]);
      const b = stockBefore.current.get(d.proposal.product_id);
      setImpact({ name: p.name, unit: p.unit, before: b !== undefined && !Number.isNaN(b) ? b : null, after: p.stock_milli,
        orderId: d.applied_order_id, revenueToday: s.revenue_today_paise, ordersToday: s.orders_today });
      stockBefore.current.set(d.proposal.product_id, p.stock_milli);
      if (mine === outcomeSeq.current) { readBackOk.current = true; if (approvedShown.current) setOutcome('applied'); }
    } catch (e) { setErr(errorText(e)); }
  }

  // Resume the latest active counter conversation, if any.
  useEffect(() => {
    let live = true;
    (async () => {
      try {
        const list = await api.conversations(id, 'counter');
        // the active conversation, else the most recent one (newest first), so its outcome stays visible after a reload
        const shown = list.items.find((c) => c.status === 'active') ?? list.items[0];
        if (shown && live) { const d = await api.conversation(id, shown.id); setConv(d); counts.current = { id: d.id, n: d.transactions.length + d.decisions.length }; }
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
      setConsent(false); setImpact(null); resetOutcome(); counts.current = { id: c.id, n: 0 };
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
        if (n > 0) await new Promise((r) => setTimeout(r, REPLAY_GAP_MS));
        await api.utterance(id, cid, { text: l.text, speaker_role: l.role, client_key: `${cid}-${newKey()}`, origin: 'demo_script' });
        n++;
        resetOutcome();
        await refresh();
      }
      setScriptMsg(`Sent ${n} typed line${n === 1 ? '' : 's'}.`);
    } catch (e) { setErr(errorText(e)); }
    finally { setScripting(false); }
  }

  async function showOldestPending() {
    setAskBusy(true);
    try {
      const list = (await api.decisions(id, 'pending')).items;
      const d = list[list.length - 1]; // the oldest waiting decision
      setAsked(d ? d.question : 'Nothing is waiting.');
    } catch (e) { setErr(errorText(e)); }
    finally { setAskBusy(false); }
  }

  // One orb state, from real facts only (lib/orbState.ts). The browser speech line only counts while a conversation is open.
  const voicePhase = cid ? voice.phase : 'idle';
  const captureDenied = capture.error === CAPTURE_DENIED_TEXT;
  const orb = counterOrbState({
    error: !!err || (!!capture.error && !captureDenied),
    permissionDenied: voicePhase === 'denied' || captureDenied,
    // server live capture: 'starting' covers both the permission prompt and opening the server stream, which the
    // session does not distinguish, so it stays "processing" (the browser speech line reports requesting separately)
    processing: capture.state === 'starting' || capture.state === 'stopping' || capture.backlog > 0 || scripting || busy || uploading || lineBusy,
    requestingPermission: voicePhase === 'requesting',
    capturing: capture.capturing || voicePhase === 'listening',
    paused: voicePhase === 'paused',
    understanding,
    outcome,
    pendingDecisions: pending,
    serverPendingJobs: capture.serverPending,
  });
  // Live loudness for the orb, read in the orb's own animation frame (no page re-render per frame): the browser speech
  // meter while that microphone is listening, else the server live-capture level (no second microphone is opened).
  const captureLevel = useRef(0);
  captureLevel.current = capture.capturing ? capture.level : 0;
  const readCaptureLevel = useCallback(() => captureLevel.current, []);
  const levelSource = voicePhase === 'listening' && voice.levelSource ? voice.levelSource : capture.capturing ? readCaptureLevel : undefined;

  return (
    <div className="space-y-6">
      <PageTitle title="Counter" sub="Speak the deal. Kaira proposes the sale with evidence. You approve it. Then stock and revenue change." />

      <Card className="flex flex-col items-center gap-2 py-4 text-center">
        <div className="w-[160px] max-w-full sm:w-[200px]">
          <Orb state={orb} levelSource={levelSource} size={200} showStatus statusText={ORB_STATUS_TEXT[orb]} />
        </div>
        {capture.reconnecting && <p className="text-xs text-amberx">Connection lost, retrying. Audio is held briefly and re-sent.</p>}
        {pending > 0 && <Link href={`/b/${id}/decisions`} className="text-sm text-amberx underline-offset-4 hover:underline">{pending} decision{pending === 1 ? '' : 's'} waiting for you</Link>}
        {pending > 0 && !capture.capturing && (
          <Button variant="ghost" onClick={() => void showOldestPending()} disabled={askBusy}>{askBusy ? 'Loading…' : 'Show the oldest one'}</Button>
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
              <span>I confirm that people at this counter know Kaira may transcribe the conversation, and I agree to it.</span>
            </label>
            <p className="text-sm text-fog-300">After you start: tap <span className="text-fog-100">Speak</span> for each line (browser speech recognition, Telugu / Hindi / English), or type / dictate.</p>
            <p className="text-xs text-fog-500" data-testid="speech-provider">Continuous server listening: <span className={provider && providerReady(provider) ? 'text-fog-300' : 'text-fog-500'}>{providerErr ? 'Not available (cannot reach the server)' : provider ? providerLabel(provider) : 'checking…'}</span></p>
            {provider && !providerReady(provider) && <p className="text-xs text-fog-500">{provider.detail || 'Live listening is off. You can still use the scripted demo below.'}</p>}
            <Button variant="primary" disabled={!consent || busy} onClick={() => void startConversation()}>{busy ? 'Starting…' : 'Start counter conversation'}</Button>
            {conv && conv.status === 'ended' && <p className="text-xs text-fog-500">The last conversation has ended. Its transcript and proposed sales are below; all decisions are in <Link className="text-glow-soft hover:underline" href={`/b/${id}/decisions`}>Decisions</Link>.</p>}
          </div>
        ) : (
          <div className="flex flex-wrap items-center gap-3">
            <Badge tone="green">Active</Badge>
            <Badge tone="slate" title="Conversation state reported by the server">{conv?.state}</Badge>
            <span className="text-xs text-fog-500">Server listening: {providerLabel(provider)}</span>
            {!capture.capturing
              ? <Button disabled={capture.state === 'starting'} onClick={() => void capture.start()}><Mic size={14} aria-hidden /> {capture.state === 'starting' ? 'Starting…' : 'Start listening'}</Button>
              : <Button onClick={() => void capture.stop()}><Square size={14} aria-hidden /> Stop listening</Button>}
            <Button variant="danger" disabled={busy || capture.state === 'stopping'} onClick={() => void endConversation()}>End conversation</Button>
            {capture.capturing && <span className="text-xs text-fog-500">Only speech is uploaded. Silence is dropped on this device.</span>}
          </div>
        )}
      </Card>

      {cid && (
        <Card>
          <h2 className="mb-3 text-sm text-fog-300">Speak a line</h2>
          <VoiceLine biz={id} cid={cid} onSent={() => { resetOutcome(); void refresh(); }} onVoiceState={setVoice} onBusy={setLineBusy} disabledHint="Start a counter conversation first" />
        </Card>
      )}

      {conv && !isRedacted(conv) && <Card><FlowSteps state={flowState(conv)} /></Card>}

      {conv && isRedacted(conv) && <RemovedNotice at={conv.redacted_at} />}
      {canRedact(isOwner, conv) && conv && (
        <RedactConversation key={conv.id} biz={id} cid={conv.id} before={async () => { if (capture.capturing) await capture.stop(); }}
          onRedacted={() => { setPartial(''); void refresh(conv.id); }} />
      )}
      {conv && (
        <div className="grid gap-4 lg:grid-cols-2 [&>*]:min-w-0">
          <Card><h2 className="mb-3 text-sm text-fog-300">Transcript</h2><TranscriptList items={conv.utterances} partial={partial} emptyHint="Nothing heard yet. Start listening or use the scripted demo below." /></Card>
          <Card><h2 className="mb-3 text-sm text-fog-300">Negotiations: what Kaira understood</h2><TxnCards txns={conv.transactions} /></Card>
        </div>
      )}

      {conv && conv.decisions.length > 0 && (
        <section aria-label="Proposed sales from this conversation" className="space-y-3">
          <h2 className="text-sm text-fog-300">Proposed sales: nothing changes until you confirm</h2>
          {conv.decisions.map((d) => <DecisionCard key={d.id} d={d} biz={id} inline onChanged={(x) => void decisionChanged(x)} />)}
        </section>
      )}
      {conv && cid && conv.transactions.length > 0 && conv.decisions.length === 0 && (
        <p className="text-sm text-fog-500">When the customer is done, press <span className="text-fog-300">End conversation</span>. Agreed deals become proposed sales for you to check.</p>
      )}

      {impact && (
        <div data-testid="impact"><Card className="border-okx/50">
          <h2 className="text-sm text-okx">Business updated: sale recorded once{impact.orderId ? ` (order ${impact.orderId})` : ''}</h2>
          <dl className="mt-3 grid grid-cols-1 gap-3 text-sm sm:grid-cols-3">
            <div className="rounded-lg bg-ink-900 p-3"><dt className="text-xs text-fog-500">{impact.name} in stock</dt>
              <dd className="mt-1 text-lg text-fog-100">{impact.before !== null ? <>{formatQty(impact.before, impact.unit)} → </> : null}<span className="text-okx">{formatQty(impact.after, impact.unit)}</span></dd></div>
            <div className="rounded-lg bg-ink-900 p-3"><dt className="text-xs text-fog-500">Revenue today</dt><dd className="mt-1 text-lg text-fog-100">{formatPaiseShort(impact.revenueToday)}</dd></div>
            <div className="rounded-lg bg-ink-900 p-3"><dt className="text-xs text-fog-500">Orders today</dt><dd className="mt-1 text-lg text-fog-100">{impact.ordersToday}</dd></div>
          </dl>
          <p className="mt-2 text-xs text-fog-500">Read back from the database after you confirmed. <Link className="text-glow-soft hover:underline" href={`/b/${id}/ask?q=${encodeURIComponent('How much did I sell today?')}`}>Ask Kaira about today</Link></p>
        </Card></div>
      )}

      <Card>
        <h2 className="text-sm text-fog-300">Sample conversation (replay)</h2>
        <p className="mt-1 text-xs text-amberx">A written sample, not a recording and not live. The lines are sent one by one to the same deal-detection pipeline as spoken lines.</p>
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

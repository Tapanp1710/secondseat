'use client';
// KAIRA voice agent: always listening at the counter. Every line it hears goes through the deterministic counter pipeline;
// agreed sales are recorded on their own (server side, exactly once) and KAIRA says so; anything unclear becomes a spoken
// question. "Hey Kaira, …" is a question for KAIRA, answered aloud from the shop's records (Ask only reads).
import { useCallback, useEffect, useRef, useState } from 'react';
import { Mic, MicOff, Send } from 'lucide-react';
import { useBiz } from '@/components/BizContext';
import { Orb } from '@/components/Orb';
import { Button, Card, ErrorBox, PageTitle, inputCls } from '@/components/ui';
import { api, apiV2, errorText, type AgentResult } from '@/lib/api';
import type { OrbState } from '@/lib/orbState';
import { SPEECH_LANGS, recognitionCtor, speechErrorText, type RecognitionLike } from '@/lib/speech';
import { speak as voiceSpeak, stopSpeaking } from '@/lib/voice';
import { parseWake, spokenAnswer } from '@/lib/wake';

type Ev = { id: number; at: string; kind: 'heard' | 'sale' | 'ask' | 'answer' | 'kaira' | 'you' | 'error'; text: string; who?: string };
const ROTATE_MS = 20000; // a quiet counter after a recorded sale starts a fresh conversation for the next customer

export default function Agent() {
  const { id } = useBiz();
  const [consent, setConsent] = useState(false);
  const [lang, setLang] = useState('te-IN');
  const [on, setOn] = useState(false);
  const [hearing, setHearing] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [interim, setInterim] = useState('');
  const [err, setErr] = useState('');
  const [typed, setTyped] = useState('');
  const [events, setEvents] = useState<Ev[]>([]);
  const [voiceSource, setVoiceSource] = useState<'server' | 'browser' | null>(null);
  const supported = typeof window !== 'undefined' && !!recognitionCtor();

  const rec = useRef<RecognitionLike | null>(null);
  const onRef = useRef(false);
  const speakingRef = useRef(false);
  const cid = useRef<string | null>(null);
  const awaiting = useRef(false);
  const spoken = useRef(new Set<string>());
  const queue = useRef<Promise<void>>(Promise.resolve());
  const rotateTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const serverVoice = useRef(true);
  const seq = useRef(0);

  const log = useCallback((kind: Ev['kind'], text: string, who?: string) => {
    setEvents((e) => [{ id: ++seq.current, at: new Date().toLocaleTimeString(), kind, text, who }, ...e].slice(0, 60));
  }, []);

  // ───────── microphone (continuous; restarts itself; paused while KAIRA speaks so it never hears itself)
  const startRec = useCallback(() => {
    const Ctor = recognitionCtor();
    if (!Ctor || !onRef.current || speakingRef.current) return;
    const r = new Ctor();
    r.lang = lang; r.continuous = true; r.interimResults = true; r.maxAlternatives = 1;
    r.onresult = (e) => {
      let tail = '';
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const res = e.results[i];
        const t = res[0]?.transcript ?? '';
        if (res.isFinal) { if (t.trim()) handle(t.trim()); } else tail += t;
      }
      setInterim(tail);
    };
    r.onerror = (e) => {
      if (e.error === 'no-speech' || e.error === 'aborted') return;
      if (e.error === 'not-allowed' || e.error === 'service-not-allowed') { onRef.current = false; setOn(false); }
      setErr(speechErrorText(e.error));
    };
    r.onend = () => { setHearing(false); rec.current = null; if (onRef.current && !speakingRef.current) setTimeout(startRec, 250); };
    try { r.start(); rec.current = r; setHearing(true); } catch { /* already started */ }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lang]);
  const stopRec = useCallback(() => { try { rec.current?.abort(); } catch { /* ignore */ } rec.current = null; setHearing(false); }, []);

  // ───────── KAIRA speaks
  const say = useCallback(async (text: string) => {
    log('kaira', text);
    speakingRef.current = true; setSpeaking(true); stopRec();
    try {
      const src = await voiceSpeak(text, 'en-IN', serverVoice.current ? (t, l) => api.speak(id, t, l) : null);
      if (src === 'browser') serverVoice.current = false;
      setVoiceSource(src);
    } finally {
      speakingRef.current = false; setSpeaking(false);
      if (onRef.current) startRec();
    }
  }, [id, log, startRec, stopRec]);

  async function conversation(): Promise<string> {
    if (cid.current) return cid.current;
    const c = await api.createConversation(id, 'counter', 'KAIRA agent (always listening)');
    cid.current = c.id;
    return c.id;
  }
  async function react(a: AgentResult | undefined) {
    if (!a) return;
    for (const s of a.applied) {
      log('sale', `Recorded order ${s.order_id ?? ''}: ${s.product} ${s.qty_milli / 1000} ${s.unit} at ₹${s.unit_price_paise / 100}/${s.unit} = ₹${s.total_paise / 100}. Stock now ${s.stock_milli / 1000} ${s.unit}.`);
      await say(s.say);
    }
    if (a.applied.length) scheduleRotate();
    const fresh = a.asks.filter((x) => { const k = `${x.decision_id ?? 'u' + x.utterance_id}:${x.version ?? ''}`; if (spoken.current.has(k)) return false; spoken.current.add(k); return true; });
    if (fresh[0]) { log('ask', fresh[0].say); await say(fresh[0].say); }
  }
  function scheduleRotate() {
    if (rotateTimer.current) clearTimeout(rotateTimer.current);
    rotateTimer.current = setTimeout(() => { queue.current = queue.current.then(rotate); }, ROTATE_MS);
  }
  async function rotate() {
    const c = cid.current;
    if (!c) return;
    cid.current = null;
    try { const out = await api.agentEnd(id, c); await react(out.agent); } catch { /* the next line starts a new conversation anyway */ }
  }

  async function answer(question: string) {
    log('you', question, 'Hey Kaira');
    try {
      const r = await apiV2.ask(id, question);
      log('answer', r.answer);
      await say(spokenAnswer(r.answer));
    } catch (e) { const m = errorText(e, 'I could not answer that.'); log('error', m); await say("Sorry, I couldn't answer that."); }
  }

  async function process(text: string) {
    setBusy(true); setErr('');
    try {
      const w = parseWake(text);
      if (awaiting.current || w.wake) {
        const q = awaiting.current && !w.wake ? text : (w.wake ? w.question : '');
        if (!q) { awaiting.current = true; log('you', text, 'Hey Kaira'); await say('Yes? What would you like to know?'); return; }
        awaiting.current = false;
        await answer(q);
        return;
      }
      if (rotateTimer.current) scheduleRotate();
      const c = await conversation();
      let out;
      try { out = await api.agentUtterance(id, c, { text, client_key: crypto.randomUUID() }); }
      catch (e) {
        if (errorText(e, '').match(/ended|long/i)) { cid.current = null; out = await api.agentUtterance(id, await conversation(), { text, client_key: crypto.randomUUID() }); }
        else throw e;
      }
      log('heard', out.utterance.text, out.utterance.speaker_role === 'customer' ? 'Customer' : 'Shopkeeper');
      await react(out.agent);
    } catch (e) { const m = errorText(e, 'KAIRA could not process that line.'); setErr(m); log('error', m); }
    finally { setBusy(false); }
  }
  function handle(text: string) { queue.current = queue.current.then(() => process(text)); }

  function toggle() {
    if (on) { onRef.current = false; setOn(false); stopRec(); stopSpeaking(); return; }
    if (!consent) { setErr('Tick the consent box first: people at the counter must know KAIRA is listening.'); return; }
    setErr(''); onRef.current = true; setOn(true); startRec();
    void say('Kaira is listening. Say "Hey Kaira" to ask me anything.');
  }
  useEffect(() => { if (on) { stopRec(); startRec(); } // language changed while listening
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lang]);
  useEffect(() => () => { onRef.current = false; stopRec(); stopSpeaking(); if (rotateTimer.current) clearTimeout(rotateTimer.current); }, [stopRec]);

  const orb: OrbState = speaking ? 'speaking' : busy ? 'processing' : hearing ? 'listening' : err ? 'error' : 'idle';
  const status = speaking ? 'Kaira is speaking' : busy ? 'Working on what it heard' : hearing ? 'Listening to the counter' : on ? 'Starting the microphone…' : 'Not listening';

  return (
    <div className="mx-auto max-w-5xl">
      <PageTitle title="Kaira Agent" sub="Always listening at the counter. Kaira records agreed sales and updates stock on its own, asks when it is not sure, and answers when you say “Hey Kaira”." />
      <div className="grid gap-6 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        <Card variant="float" className="flex flex-col items-center gap-4 text-center">
          <Orb state={orb} size={200} />
          <p role="status" className="text-sm text-fog-200" data-testid="agent-status">{status}</p>
          {interim && <p className="min-h-[1.5rem] max-w-full break-words text-sm italic text-fog-300">“{interim}”</p>}
          <label className="flex items-start gap-2 text-left text-xs text-fog-300">
            <input type="checkbox" className="mt-0.5" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
            People at this counter know Kaira is listening and recording sales, and they agree to it.
          </label>
          <div className="flex flex-wrap items-center justify-center gap-2">
            <select aria-label="Counter language" className={`${inputCls} min-h-[44px] w-auto`} value={lang} onChange={(e) => setLang(e.target.value)}>
              {SPEECH_LANGS.map((l) => <option key={l.code} value={l.code}>{l.label}</option>)}
            </select>
            <Button variant={on ? 'danger' : 'primary'} className="min-h-[44px]" onClick={toggle} disabled={!supported && !on} data-testid="agent-toggle">
              {on ? <><MicOff size={15} aria-hidden /> Stop listening</> : <><Mic size={15} aria-hidden /> Start listening</>}
            </Button>
          </div>
          {!supported && <p className="text-xs text-amberx">This browser has no speech recognition (use Chrome or Edge). You can still type lines below.</p>}
          <form className="flex w-full gap-2" onSubmit={(e) => { e.preventDefault(); const t = typed.trim(); if (t) { setTyped(''); handle(t); } }}>
            <input aria-label="Type a line" className={`${inputCls} min-h-[44px]`} placeholder="…or type what was said (or “Hey Kaira, …”)" value={typed} onChange={(e) => setTyped(e.target.value)} maxLength={500} />
            <Button type="submit" className="min-h-[44px] shrink-0" disabled={!typed.trim()}><Send size={14} aria-hidden /> Add</Button>
          </form>
          <p className="text-[11px] leading-relaxed text-fog-500">
            Voice: {voiceSource === 'server' ? 'Sarvam AI (server)' : voiceSource === 'browser' ? 'this browser' : 'Sarvam AI when configured, else this browser'}.
            Speech recognition: this browser&apos;s service. Every recorded sale appears in Decisions, Orders and Inventory with its evidence.
          </p>
          {err && <ErrorBox message={err} />}
        </Card>
        <Card className="min-h-[24rem]">
          <p className="k-label mb-3">What Kaira heard and did</p>
          {events.length === 0 && <p className="text-sm text-fog-500">Nothing yet. Start listening, or type a line.</p>}
          <ol className="space-y-2" aria-live="polite" data-testid="agent-log">
            {events.map((e) => (
              <li key={e.id} data-kind={e.kind} className={`rounded-k-sm border px-3 py-2 text-sm ${
                e.kind === 'sale' ? 'border-okx/30 bg-okx/[0.07] text-fog-100'
                  : e.kind === 'ask' ? 'border-amberx/30 bg-amberx/[0.07] text-fog-100'
                  : e.kind === 'kaira' || e.kind === 'answer' ? 'border-glow/25 bg-glow/[0.06] text-fog-100'
                  : e.kind === 'error' ? 'border-redx/30 bg-redx/[0.06] text-redx' : 'border-white/[0.07] bg-white/[0.02] text-fog-200'}`}>
                <span className="mr-2 text-[11px] uppercase tracking-wide text-fog-500">{e.at} · {{ heard: e.who ?? 'Heard', sale: 'Sale recorded', ask: 'Kaira asks', answer: 'Answer', kaira: 'Kaira says', you: e.who ?? 'You', error: 'Error' }[e.kind]}</span>
                <span className="whitespace-pre-line break-words">{e.text}</span>
              </li>
            ))}
          </ol>
        </Card>
      </div>
    </div>
  );
}

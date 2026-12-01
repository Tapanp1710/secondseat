'use client';
import { useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'next/navigation';
import { Mic, MicOff, Send, Sunrise } from 'lucide-react';
import { useBiz } from '@/components/BizContext';
import { AskResultView } from '@/components/AskResultView';
import { MicButton } from '@/components/MicButton';
import { Orb } from '@/components/Orb';
import { Button, Card, ErrorBox, PageTitle, inputCls } from '@/components/ui';
import { api, apiV2, errorText, type AskResult } from '@/lib/api';
import { conciseAnswer, UtteranceCollector } from '@/lib/askVoice';
import { floatToPcm16, openMic, type MicHandle } from '@/lib/audio';
import type { OrbState } from '@/lib/orbState';
import { speak, stopSpeaking } from '@/lib/voice';
import { requestOrbState } from '@/lib/orbState';
import { BRIEFING_QUESTIONS, SUGGESTED } from '@/lib/sunday';

function Working({ children }: { children: React.ReactNode }) {
  return (
    <div className="k-panel flex items-center gap-3 px-5 py-4 text-sm text-fog-500">
      <span aria-hidden className="h-1.5 w-1.5 shrink-0 animate-pulse rounded-full bg-glow" />
      <span className="min-w-0 break-words">{children}</span>
    </div>
  );
}

export default function Ask() {
  const { id, business } = useBiz();
  const [q, setQ] = useState('');
  const [pending, setPending] = useState(false);
  const [res, setRes] = useState<AskResult | null>(null);
  const [asked, setAsked] = useState('');
  const [err, setErr] = useState('');
  const [listening, setListening] = useState(false);
  const reqSeq = useRef(0);
  const [brief, setBrief] = useState<{ q: string; r: AskResult }[] | null>(null);
  const [briefBusy, setBriefBusy] = useState(false);

  // Today's briefing: the same Ask answers (SQL figures with evidence), asked one after another and shown together.
  async function briefing() {
    if (briefBusy) return;
    setBriefBusy(true); setErr(''); setRes(null); setBrief(null);
    try {
      const out: { q: string; r: AskResult }[] = [];
      for (const question of BRIEFING_QUESTIONS) out.push({ q: question, r: await apiV2.ask(id, question) });
      setBrief(out);
    } catch (e) { setErr(errorText(e, 'Kaira could not prepare the briefing.')); }
    finally { setBriefBusy(false); }
  }

  async function ask(text: string): Promise<AskResult | null> {
    const question = text.trim();
    if (!question) return null;
    const mine = ++reqSeq.current;
    setPending(true); setErr(''); setRes(null); setBrief(null); setAsked(question);
    try { const r = await apiV2.ask(id, question); if (mine === reqSeq.current) setRes(r); return r; }
    catch (e) { if (mine === reqSeq.current) setErr(errorText(e, 'Kaira could not answer that.')); return null; }
    finally { if (mine === reqSeq.current) setPending(false); }
  }

  // ───── Hands-free conversation: always listening after "Start conversation"; each question is answered aloud, briefly.
  // The microphone audio goes to the server (Sarvam speech-to-text), so it works in any browser; while KAIRA speaks, what
  // the microphone hears is dropped, so KAIRA never answers itself.
  const [conv, setConv] = useState<'off' | 'starting' | 'listening' | 'thinking' | 'speaking'>('off');
  const [said, setSaid] = useState('');
  const phase = useRef<'off' | 'listening' | 'busy'>('off');
  const mic = useRef<MicHandle | null>(null);
  const collector = useRef(new UtteranceCollector());

  async function reply(text: string) {
    setSaid(text); setConv('speaking');
    await speak(text, 'en-IN', (t, l) => api.speak(id, t, l));
  }
  async function onUtterance(pcm: Int16Array) {
    phase.current = 'busy'; setConv('thinking');
    try {
      const { text } = await api.transcribe(id, pcm);
      if (text) {
        setQ(text);
        const r = await ask(text);
        await reply(r ? conciseAnswer(r.answer) : 'Sorry, I could not answer that.');
      }
    } catch (e) { setErr(errorText(e, 'Kaira could not hear that.')); }
    finally {
      collector.current.reset();
      if (mic.current) { phase.current = 'listening'; setConv('listening'); }
    }
  }
  async function startConversation() {
    setErr(''); setConv('starting');
    try {
      const p = await api.liveProvider();
      if (!p.ready) throw new Error('Server listening is not set up on this server.');
      collector.current.reset();
      mic.current = await openMic((block) => {
        if (phase.current !== 'listening') return;
        const u = collector.current.push(floatToPcm16(block));
        if (u) void onUtterance(u);
      }, { onEnded: () => stopConversation() });
      phase.current = 'busy';
      await reply("I'm listening. Ask me anything.");
      collector.current.reset();
      phase.current = 'listening'; setConv('listening');
    } catch (e) { stopConversation(); setErr(errorText(e, 'Kaira could not start listening.')); }
  }
  function stopConversation() {
    phase.current = 'off';
    mic.current?.stop(); mic.current = null;
    stopSpeaking(); setConv('off');
  }
  useEffect(() => () => { phase.current = 'off'; mic.current?.stop(); stopSpeaking(); }, []);
  const sp = useSearchParams();
  const pre = sp.get('q');
  useEffect(() => { if (pre) { setQ(pre); void ask(pre); } // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pre]);
  const orb: OrbState = conv === 'speaking' ? 'speaking' : conv === 'listening' ? 'listening'
    : requestOrbState({ inFlight: pending || conv === 'thinking' || conv === 'starting', error: !!err, listening });
  const convText = { off: '', starting: 'Starting the microphone…', listening: 'Listening… ask your question', thinking: 'Working on it…', speaking: 'Kaira is speaking' }[conv];
  const onAsk = (question: string) => { setQ(question); void ask(question); };

  return (
    <div className="mx-auto max-w-4xl">
      <PageTitle title="Ask Kaira" sub="Speak or type in Telugu, Hindi or English. Answers come from your own records, with the evidence." />

      <Card variant="float" className="p-4 sm:p-5">
        <div className="flex items-center gap-4">
          <Orb state={orb} size={56} className="hidden shrink-0 sm:block" />
          <form className="flex min-w-0 flex-1 gap-2" onSubmit={(e) => { e.preventDefault(); void ask(q); }} role="search">
            <input aria-label="Your question" className={`${inputCls} min-h-[44px]`} placeholder="Ask about sales, stock, decisions…" value={q} onChange={(e) => setQ(e.target.value)} maxLength={500} />
            <Button type="submit" variant="primary" className="min-h-[44px] shrink-0 px-4" disabled={pending || !q.trim()}><Send size={14} aria-hidden /> Ask</Button>
          </form>
        </div>
        <div className="mt-3 flex flex-wrap items-center justify-between gap-3 sm:pl-[72px]">
          <div className="flex flex-wrap items-center gap-2">
            {conv === 'off'
              ? <Button variant="primary" onClick={() => void startConversation()} className="min-h-[44px]" data-testid="start-conversation"><Mic size={15} aria-hidden /> Start conversation</Button>
              : <Button variant="danger" onClick={stopConversation} className="min-h-[44px]" data-testid="stop-conversation"><MicOff size={15} aria-hidden /> End conversation</Button>}
            {conv === 'off' && <MicButton disabled={pending} onListening={setListening} onText={setQ} onFinal={(t) => void ask(t)} />}
          </div>
          {business.kind === 'kirana' && (
            <Button onClick={() => void briefing()} disabled={briefBusy || pending} data-testid="briefing" className="min-h-[44px]">
              <Sunrise size={15} aria-hidden className="text-fog-300" /> {briefBusy ? 'Preparing…' : "Today's briefing"}
            </Button>
          )}
        </div>
        {conv !== 'off' && (
          <div role="status" data-testid="conversation-status" className="mt-3 rounded-k-sm border border-glow/25 bg-glow/[0.06] px-3 py-2 text-sm sm:ml-[72px]">
            <p className="text-fog-200">{convText}</p>
            {said && <p className="mt-1 text-fog-100"><span className="text-fog-500">Kaira: </span>{said}</p>}
          </div>
        )}
        <div className="mt-4 border-t border-white/[0.07] pt-4">
          <p className="k-label mb-2">Try asking</p>
          <div className="-mx-4 flex gap-1.5 overflow-x-auto px-4 pb-1 sm:mx-0 sm:flex-wrap sm:overflow-visible sm:px-0 sm:pb-0" aria-label="Suggested questions">
            {SUGGESTED[business.kind].map((s) => (
              <button key={s} type="button" disabled={pending} onClick={() => onAsk(s)}
                className="k-trans shrink-0 whitespace-nowrap rounded-full sm:shrink sm:whitespace-normal border border-white/[0.09] bg-white/[0.03] px-3 py-1.5 text-left text-xs text-fog-300 hover:border-glow/45 hover:text-fog-100 disabled:opacity-50">{s}</button>
            ))}
          </div>
        </div>
      </Card>

      <div className="mt-8 space-y-3" aria-live="polite" aria-busy={pending}>
        {(pending || res) && asked && (
          <p className="flex min-w-0 items-baseline gap-2.5 px-1 text-sm text-fog-200">
            <span className="k-label shrink-0">You asked</span><span className="min-w-0 break-words">{asked}</span>
          </p>
        )}
        {pending && <Working>Looking through your records for: {asked}</Working>}
        {err && <ErrorBox message={err} onRetry={() => void ask(asked)} />}
        {res && !pending && <AskResultView r={res} disabled={pending} onAsk={onAsk} />}
        {briefBusy && <Working>Reading today&apos;s records…</Working>}
        {brief && !briefBusy && (
          <section aria-label="Today's briefing" className="space-y-8">
            {brief.map((b) => (
              <div key={b.q} className="space-y-3">
                <p className="flex min-w-0 items-baseline gap-2.5 px-1 text-sm text-fog-200">
                  <span className="k-label shrink-0">Briefing</span><span className="min-w-0 break-words">{b.q}</span>
                </p>
                <AskResultView r={b.r} disabled={pending} onAsk={onAsk} />
              </div>
            ))}
          </section>
        )}
      </div>
    </div>
  );
}

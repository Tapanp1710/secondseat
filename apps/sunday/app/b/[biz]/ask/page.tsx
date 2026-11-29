'use client';
import { useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'next/navigation';
import { Send, Sunrise } from 'lucide-react';
import { useBiz } from '@/components/BizContext';
import { AskResultView } from '@/components/AskResultView';
import { MicButton } from '@/components/MicButton';
import { Orb } from '@/components/Orb';
import { Button, ErrorBox, PageTitle, inputCls } from '@/components/ui';
import { apiV2, errorText, type AskResult } from '@/lib/api';
import { requestOrbState } from '@/lib/orbState';
import { BRIEFING_QUESTIONS, SUGGESTED } from '@/lib/sunday';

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

  async function ask(text: string) {
    const question = text.trim();
    if (!question || pending) return;
    const mine = ++reqSeq.current;
    setPending(true); setErr(''); setRes(null); setBrief(null); setAsked(question);
    try { const r = await apiV2.ask(id, question); if (mine === reqSeq.current) setRes(r); }
    catch (e) { if (mine === reqSeq.current) setErr(errorText(e, 'Kaira could not answer that.')); }
    finally { if (mine === reqSeq.current) setPending(false); }
  }
  const sp = useSearchParams();
  const pre = sp.get('q');
  useEffect(() => { if (pre) { setQ(pre); void ask(pre); } // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pre]);
  const orb = requestOrbState({ inFlight: pending, error: !!err, listening });

  return (
    <div>
      <PageTitle title="Ask Kaira" sub="Speak or type in Telugu, Hindi or English. Answers come from your own records, with the evidence." />
      <div className="mb-4 flex items-center gap-4">
        <Orb state={orb} size={72} className="hidden shrink-0 sm:block" />
        <MicButton disabled={pending} onListening={setListening} onText={setQ} onFinal={(t) => void ask(t)} />
        <form className="flex min-w-0 flex-1 gap-2" onSubmit={(e) => { e.preventDefault(); void ask(q); }} role="search">
          <input aria-label="Your question" className={inputCls} placeholder="Ask about sales, stock, decisions…" value={q} onChange={(e) => setQ(e.target.value)} maxLength={500} />
          <Button type="submit" variant="primary" disabled={pending || !q.trim()}><Send size={14} aria-hidden /> Ask</Button>
        </form>
      </div>
      {business.kind === 'kirana' && (
        <button type="button" onClick={() => void briefing()} disabled={briefBusy || pending} data-testid="briefing"
          className="mb-4 inline-flex min-h-[44px] items-center gap-2 rounded-xl border border-amberx/50 bg-amberx/10 px-4 text-sm text-amberx hover:bg-amberx/20 disabled:opacity-50">
          <Sunrise size={16} aria-hidden /> {briefBusy ? 'Preparing…' : "Today's briefing"}
        </button>
      )}
      <div className="mb-6 flex flex-wrap gap-2" aria-label="Suggested questions">
        {SUGGESTED[business.kind].map((s) => (
          <button key={s} type="button" disabled={pending} onClick={() => { setQ(s); void ask(s); }}
            className="rounded-full border border-ink-600 bg-ink-850 px-3 py-1.5 text-left text-xs text-fog-300 hover:border-glow/60 hover:text-fog-100 disabled:opacity-50">{s}</button>
        ))}
      </div>
      <div aria-live="polite" aria-busy={pending}>
        {pending && <p className="text-sm text-fog-500">Looking through your records for: {asked}</p>}
        {err && <ErrorBox message={err} onRetry={() => void ask(asked)} />}
        {res && !pending && <AskResultView r={res} disabled={pending} onAsk={(question) => { setQ(question); void ask(question); }} />}
        {briefBusy && <p className="text-sm text-fog-500">Reading today&apos;s records…</p>}
        {brief && !briefBusy && (
          <section aria-label="Today's briefing" className="space-y-4">
            {brief.map((b) => (
              <div key={b.q}>
                <p className="mb-1 text-xs uppercase tracking-wider text-fog-600">{b.q}</p>
                <AskResultView r={b.r} disabled={pending} onAsk={(question) => { setQ(question); void ask(question); }} />
              </div>
            ))}
          </section>
        )}
      </div>
    </div>
  );
}

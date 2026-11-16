'use client';
import { useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'next/navigation';
import { Send } from 'lucide-react';
import { useBiz } from '@/components/BizContext';
import { AskResultView } from '@/components/AskResultView';
import { Orb } from '@/components/Orb';
import { Button, ErrorBox, PageTitle, inputCls } from '@/components/ui';
import { apiV2, errorText, type AskResult } from '@/lib/api';
import { requestOrbState } from '@/lib/orbState';
import { SUGGESTED } from '@/lib/sunday';

export default function Ask() {
  const { id, business } = useBiz();
  const [q, setQ] = useState('');
  const [pending, setPending] = useState(false);
  const [res, setRes] = useState<AskResult | null>(null);
  const [asked, setAsked] = useState('');
  const [err, setErr] = useState('');
  const reqSeq = useRef(0);

  async function ask(text: string) {
    const question = text.trim();
    if (!question || pending) return;
    const mine = ++reqSeq.current;
    setPending(true); setErr(''); setRes(null); setAsked(question);
    try { const r = await apiV2.ask(id, question); if (mine === reqSeq.current) setRes(r); }
    catch (e) { if (mine === reqSeq.current) setErr(errorText(e, 'Sunday could not answer that.')); }
    finally { if (mine === reqSeq.current) setPending(false); }
  }
  const sp = useSearchParams();
  const pre = sp.get('q');
  useEffect(() => { if (pre) { setQ(pre); void ask(pre); } // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pre]);
  const orb = requestOrbState({ inFlight: pending, error: !!err });

  return (
    <div>
      <PageTitle title="Ask Sunday" sub="Questions about your business, answered from your own records" />
      <div className="mb-4 flex items-center gap-4">
        <Orb state={orb} size={96} className="shrink-0" />
        <form className="flex min-w-0 flex-1 gap-2" onSubmit={(e) => { e.preventDefault(); void ask(q); }} role="search">
          <input aria-label="Your question" className={inputCls} placeholder="Ask about sales, stock, decisions…" value={q} onChange={(e) => setQ(e.target.value)} maxLength={500} />
          <Button type="submit" variant="primary" disabled={pending || !q.trim()}><Send size={14} aria-hidden /> Ask</Button>
        </form>
      </div>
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
      </div>
    </div>
  );
}

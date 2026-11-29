'use client';
import { useEffect, useRef, useState } from 'react';
import { Mic, Square } from 'lucide-react';
import { joinResults, recognitionCtor, SPEECH_LANGS, speechErrorText, type RecognitionLike } from '@/lib/speech';

/** Speak a question: browser speech recognition fills the question box (text only; Kaira never speaks back).
 * The question is asked automatically only when the recogniser delivered a FINAL result and no error occurred;
 * a half-heard phrase (stopped early, network error) stays in the box for the person to check and send. */
export function MicButton({ onText, onFinal, disabled, onListening }: { onText: (t: string) => void; onFinal?: (t: string) => void; disabled?: boolean; onListening?: (on: boolean) => void }) {
  const [lang, setLang] = useState('hi-IN');
  const [on, setOn] = useState(false);
  const [err, setErr] = useState('');
  const [ok, setOk] = useState<boolean | null>(null);
  const rec = useRef<RecognitionLike | null>(null);
  const finalText = useRef('');
  const failed = useRef(false);
  const listenCb = useRef(onListening);
  listenCb.current = onListening;
  useEffect(() => { setOk(!!recognitionCtor()); return () => rec.current?.abort(); }, []);
  // the page's orb shows listening only while this microphone is really on (reported off again on unmount)
  useEffect(() => { listenCb.current?.(on); }, [on]);
  useEffect(() => () => listenCb.current?.(false), []);

  function start() {
    const C = recognitionCtor();
    if (!C) return;
    setErr(''); finalText.current = ''; failed.current = false;
    const r = new C();
    r.lang = lang; r.continuous = false; r.interimResults = true; r.maxAlternatives = 1;
    r.onresult = (e) => { const { final, interim } = joinResults(e.results); finalText.current = final; onText((final + ' ' + interim).trim()); };
    r.onerror = (e) => { failed.current = true; const m = speechErrorText(e.error); if (m) setErr(m); };
    r.onend = () => { setOn(false); rec.current = null; if (finalText.current && !failed.current && onFinal) onFinal(finalText.current); };
    rec.current = r;
    try { r.start(); setOn(true); } catch { rec.current = null; setErr('The microphone could not start. Type your question instead.'); }
  }

  if (ok === false) {
    return <p className="max-w-[9rem] text-xs text-fog-500" data-testid="mic-unsupported">Voice questions need Chrome or Edge. Type, or dictate with Wispr Flow.</p>;
  }
  return (
    <div className="flex flex-col gap-1">
      <div className="flex items-center gap-2">
        <button type="button" disabled={disabled || ok === null} onClick={() => (on ? rec.current?.stop() : start())}
          aria-label={on ? 'Stop the microphone' : 'Use microphone'} aria-pressed={on}
          className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-full disabled:opacity-40 ${on ? 'bg-redx text-ink-950' : 'bg-glow text-ink-950 hover:bg-glow-soft'}`}>
          {on ? <Square size={18} aria-hidden /> : <Mic size={20} aria-hidden />}
        </button>
        <select aria-label="Speech language" value={lang} disabled={on} onChange={(e) => setLang(e.target.value)}
          className="rounded-lg border border-ink-600 bg-ink-900 px-2 py-2 text-xs text-fog-100">
          {SPEECH_LANGS.map((l) => <option key={l.code} value={l.code}>{l.short}</option>)}
        </select>
      </div>
      {err && <p role="alert" className="text-xs text-redx">{err}</p>}
    </div>
  );
}

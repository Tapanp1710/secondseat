'use client';
import { useEffect, useRef, useState } from 'react';
import { Mic, Square } from 'lucide-react';
import { joinResults, recognitionCtor, SPEECH_LANGS, speechErrorText, type RecognitionLike } from '@/lib/speech';

/** Speak a question: browser speech recognition fills the question box (text only; Kaira never speaks back). */
export function MicButton({ onText, onFinal, disabled }: { onText: (t: string) => void; onFinal?: (t: string) => void; disabled?: boolean }) {
  const [lang, setLang] = useState('hi-IN');
  const [on, setOn] = useState(false);
  const [err, setErr] = useState('');
  const [ok, setOk] = useState<boolean | null>(null);
  const rec = useRef<RecognitionLike | null>(null);
  const last = useRef('');
  useEffect(() => { setOk(!!recognitionCtor()); return () => rec.current?.abort(); }, []);

  function start() {
    const C = recognitionCtor();
    if (!C) return;
    setErr(''); last.current = '';
    const r = new C();
    r.lang = lang; r.continuous = false; r.interimResults = true; r.maxAlternatives = 1;
    r.onresult = (e) => { const { final, interim } = joinResults(e.results); const t = (final + ' ' + interim).trim(); last.current = final || t; onText(t); };
    r.onerror = (e) => { const m = speechErrorText(e.error); if (m) setErr(m); };
    r.onend = () => { setOn(false); rec.current = null; if (last.current && onFinal) onFinal(last.current); };
    rec.current = r;
    try { r.start(); setOn(true); } catch { setErr('The microphone could not start.'); }
  }

  if (ok === false) return null;
  return (
    <div className="flex flex-col gap-1">
      <div className="flex items-center gap-2">
        <button type="button" disabled={disabled || ok === null} onClick={() => (on ? rec.current?.stop() : start())}
          aria-label={on ? 'Stop the microphone' : 'Speak your question'} aria-pressed={on}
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

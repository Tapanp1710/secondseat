'use client';
import { useEffect, useRef, useState } from 'react';
import { Mic, Square, Plus } from 'lucide-react';
import { api, errorText, newKey } from '@/lib/api';
import { joinResults, recognitionCtor, ROLE_TEXT, SPEECH_LANGS, speechErrorText, tidy, type LineRole, type RecognitionLike } from '@/lib/speech';
import { Badge } from './ui';

/**
 * Voice-first line entry for the counter. The shopkeeper picks who is speaking, taps the microphone and speaks in Telugu,
 * Hindi or English; the browser's speech service writes the words into the box, where they can be corrected before they
 * are added. The same box accepts typing or OS-level dictation (Wispr Flow, the phone keyboard's microphone). Only text
 * reaches Kaira. Kaira never speaks back.
 */
export function VoiceLine({ biz, cid, onSent, disabledHint }: { biz: string; cid: string | null; onSent: () => void; disabledHint: string }) {
  const [role, setRole] = useState<LineRole>('customer');
  const [lang, setLang] = useState('hi-IN');
  const [text, setText] = useState('');
  const [interim, setInterim] = useState('');
  const [listening, setListening] = useState(false);
  const [viaMic, setViaMic] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const [supported, setSupported] = useState<boolean | null>(null);
  const rec = useRef<RecognitionLike | null>(null);
  const base = useRef('');
  // the person edited the box while listening: later results of that session must not overwrite the edit
  const edited = useRef(false);
  // one request at a time, and one idempotency key per text, so a double click or retry never adds the line twice
  const sending = useRef(false);
  const pendingKey = useRef<{ text: string; key: string } | null>(null);

  useEffect(() => { setSupported(!!recognitionCtor()); return () => rec.current?.abort(); }, []);
  useEffect(() => { if (!cid) { rec.current?.abort(); setListening(false); } }, [cid]);

  function startMic() {
    const Ctor = recognitionCtor();
    if (!Ctor || !cid) return;
    setErr('');
    const r = new Ctor();
    r.lang = lang; r.continuous = true; r.interimResults = true; r.maxAlternatives = 1;
    base.current = text ? text + ' ' : '';
    edited.current = false;
    r.onresult = (e) => {
      if (edited.current) return;
      const { final, interim: tail } = joinResults(e.results);
      if (final) { setText(tidy(base.current + final)); setViaMic(true); }
      setInterim(tail);
    };
    r.onerror = (e) => { const m = speechErrorText(e.error); if (m) setErr(m); };
    r.onend = () => { setListening(false); setInterim(''); rec.current = null; };
    rec.current = r;
    try { r.start(); setListening(true); } catch { rec.current = null; setErr('The microphone could not start. Try again, or type / dictate into the box.'); }
  }
  function stopMic() { rec.current?.stop(); }

  async function add() {
    const t = tidy(text);
    if (!cid || !t || sending.current) return;
    sending.current = true;
    if (listening) stopMic();
    if (pendingKey.current?.text !== t) pendingKey.current = { text: t, key: `${cid}-${newKey()}` };
    setBusy(true); setErr('');
    try {
      await api.utterance(biz, cid, { text: t, speaker_role: role, client_key: pendingKey.current.key, origin: 'typed' });
      pendingKey.current = null;
      setText(''); setInterim(''); setViaMic(false);
      setRole((r) => (r === 'customer' ? 'shopkeeper' : 'customer')); // conversations alternate; the shopkeeper can change it
      onSent();
    } catch (e) { setErr(errorText(e)); }
    finally { sending.current = false; setBusy(false); }
  }

  const off = !cid;
  return (
    <section aria-label="Add a line by voice" className="space-y-3" data-testid="voice-line">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs text-fog-500">Who is speaking?</span>
        {(['customer', 'shopkeeper'] as LineRole[]).map((r) => (
          <button key={r} type="button" aria-pressed={role === r} disabled={off} onClick={() => setRole(r)}
            className={`min-h-[40px] rounded-full border px-4 text-sm ${role === r ? (r === 'customer' ? 'border-okx bg-okx/15 text-okx' : 'border-glow bg-glow/15 text-glow-soft') : 'border-ink-600 text-fog-300 hover:text-fog-100'} disabled:opacity-40`}>
            {ROLE_TEXT[r]}
          </button>
        ))}
        <label className="ml-auto flex items-center gap-2 text-xs text-fog-500">Language
          <select className="rounded-lg border border-ink-600 bg-ink-900 px-2 py-2 text-sm text-fog-100" value={lang} disabled={listening}
            onChange={(e) => setLang(e.target.value)} aria-label="Speech language">
            {SPEECH_LANGS.map((l) => <option key={l.code} value={l.code}>{l.label}</option>)}
          </select>
        </label>
      </div>

      <div className="flex items-stretch gap-3">
        <button type="button" disabled={off || supported === false}
          onClick={() => (listening ? stopMic() : startMic())}
          aria-label={listening ? 'Stop the microphone' : 'Speak this line'} aria-pressed={listening}
          className={`flex h-20 w-20 shrink-0 flex-col items-center justify-center gap-1 rounded-2xl text-xs font-medium transition-colors disabled:opacity-40 ${listening ? 'bg-redx text-ink-950' : 'bg-glow text-ink-950 hover:bg-glow-soft'}`}>
          {listening ? <Square size={26} aria-hidden /> : <Mic size={28} aria-hidden />}
          {listening ? 'Stop' : 'Speak'}
        </button>
        <div className="min-w-0 flex-1">
          <label className="sr-only" htmlFor="voice-line-text">The line, as heard. Correct it before adding.</label>
          <textarea id="voice-line-text" rows={3} disabled={off} value={text} maxLength={4000}
            onChange={(e) => { setText(e.target.value); setViaMic(false); if (listening) { edited.current = true; stopMic(); } }}
            onKeyDown={(e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); void add(); } }}
            placeholder={off ? disabledHint : 'Speak, type, or dictate (Wispr Flow / keyboard mic) here, then check the words'}
            className="h-full w-full rounded-xl border border-ink-600 bg-ink-900 p-3 text-base text-fog-100 placeholder:text-fog-600" />
          {interim && <p className="mt-1 text-sm italic text-fog-500" aria-live="polite">{interim}…</p>}
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <button type="button" disabled={off || busy || !tidy(text)} onClick={() => void add()}
          className="inline-flex min-h-[44px] items-center gap-2 rounded-xl bg-okx px-5 text-sm font-medium text-ink-950 hover:brightness-110 disabled:opacity-40">
          <Plus size={16} aria-hidden /> {busy ? 'Adding…' : `Add as ${ROLE_TEXT[role]}`}
        </button>
        {text && <Badge tone={viaMic ? 'blue' : 'slate'} title={viaMic ? "Words from the browser's speech recognition, checked by you" : 'Typed or dictated into the box'}>{viaMic ? 'Heard by browser speech' : 'Typed / dictated'}</Badge>}
        {listening && <span className="text-xs text-redx" role="status">● Microphone on</span>}
      </div>

      {supported === false && <p className="text-xs text-amberx">This browser has no built-in speech recognition (use Chrome or Edge). Typing and OS dictation such as Wispr Flow still work in the box.</p>}
      {err && <p role="alert" className="text-sm text-redx">{err}</p>}
      <p className="text-xs text-fog-600">Browser speech recognition: your browser&apos;s speech service turns speech into text (Chrome and Edge use their online service). Kaira receives only the text you add, never audio, and never speaks.</p>
    </section>
  );
}

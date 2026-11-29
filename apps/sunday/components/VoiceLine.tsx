'use client';
import { useEffect, useRef, useState } from 'react';
import { Mic, Pause, Play, Square, Plus } from 'lucide-react';
import { api, errorText, newKey } from '@/lib/api';
import { MicLevelMeter } from '@/lib/micLevel';
import { recognitionCtor, ROLE_TEXT, SPEECH_LANGS, tidy, type LineRole } from '@/lib/speech';
import { formatElapsed, VoiceLineController, type RecognitionCtor, type VoiceLineView, type VoicePhase } from '@/lib/voiceLine';
import { Badge } from './ui';

export type VoiceState = { phase: VoicePhase; levelSource: (() => number) | null };

/**
 * Voice-first line entry for the counter. The shopkeeper picks who is speaking, taps the microphone and speaks in Telugu,
 * Hindi or English; the browser's speech service writes the words into the box, where they can be corrected before they
 * are added. The same box accepts typing or OS-level dictation (Wispr Flow, the phone keyboard's microphone). Only text
 * reaches Kaira. Kaira never speaks back. The microphone is requested only when "Speak this line" is pressed; the
 * lifecycle (pause / resume / stop / denied / unmount) lives in lib/voiceLine.ts and is unit tested.
 */
export function VoiceLine({ biz, cid, onSent, disabledHint, onVoiceState, onBusy }: {
  biz: string; cid: string | null; onSent: () => void; disabledHint: string;
  onVoiceState?: (v: VoiceState) => void; onBusy?: (busy: boolean) => void;
}) {
  const [role, setRole] = useState<LineRole>('customer');
  const [lang, setLang] = useState('hi-IN');
  const [view, setView] = useState<VoiceLineView>({ phase: 'idle', text: '', interim: '', viaMic: false, error: '' });
  const [busy, setBusy] = useState(false);
  const [sendErr, setSendErr] = useState('');
  const [supported, setSupported] = useState<boolean | null>(null);
  const [, tick] = useState(0);
  const voiceCb = useRef(onVoiceState);
  voiceCb.current = onVoiceState;
  const busyCb = useRef(onBusy);
  busyCb.current = onBusy;
  const ctl = useRef<VoiceLineController | null>(null);
  // one request at a time, and one idempotency key per text, so a double click or retry never adds the line twice
  const sending = useRef(false);
  const pendingKey = useRef<{ text: string; key: string } | null>(null);

  // The controller is created on mount but requests nothing: the microphone opens only on "Speak this line".
  useEffect(() => {
    let last: VoicePhase = 'idle';
    const c = new VoiceLineController({
      recognition: () => recognitionCtor() as RecognitionCtor | null,
      meter: () => new MicLevelMeter(),
    }, (v) => {
      setView(v);
      if (v.phase !== last) {
        last = v.phase;
        voiceCb.current?.({ phase: v.phase, levelSource: v.phase === 'listening' ? c.level : null });
      }
    });
    ctl.current = c;
    setSupported(c.supported());
    return () => {
      c.dispose();
      if (ctl.current === c) ctl.current = null;
      if (last !== 'idle') voiceCb.current?.({ phase: 'idle', levelSource: null });
    };
  }, []);
  useEffect(() => { if (!cid) ctl.current?.stop(); }, [cid]);
  useEffect(() => { if (ctl.current) ctl.current.lang = lang; }, [lang]);
  useEffect(() => { busyCb.current?.(busy); }, [busy]);

  const phase = view.phase;
  const on = phase === 'listening' || phase === 'requesting';
  // the duration display ticks once a second while the microphone is on
  useEffect(() => {
    if (phase !== 'listening') return;
    const t = setInterval(() => tick((n) => n + 1), 1000);
    return () => clearInterval(t);
  }, [phase]);

  async function add() {
    const c = ctl.current;
    const t = tidy(view.text);
    if (!c || !cid || !t || sending.current) return;
    sending.current = true;
    if (c.active || c.phase === 'paused') c.stop();
    if (pendingKey.current?.text !== t) pendingKey.current = { text: t, key: `${cid}-${newKey()}` };
    setBusy(true); setSendErr('');
    try {
      await api.utterance(biz, cid, { text: t, speaker_role: role, client_key: pendingKey.current.key, origin: 'typed' });
      pendingKey.current = null;
      c.clearText();
      setRole((r) => (r === 'customer' ? 'shopkeeper' : 'customer')); // conversations alternate; the shopkeeper can change it
      onSent();
    } catch (e) { setSendErr(errorText(e)); }
    finally { sending.current = false; setBusy(false); }
  }

  const off = !cid;
  const err = sendErr || view.error;
  const big = 'flex min-h-[44px] min-w-[44px] items-center justify-center gap-2 rounded-xl px-4 text-sm font-medium disabled:opacity-40';
  return (
    <section aria-label="Add a line by voice" className="space-y-3" data-testid="voice-line">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs text-fog-500">Who is speaking?</span>
        {(['customer', 'shopkeeper'] as LineRole[]).map((r) => (
          <button key={r} type="button" aria-pressed={role === r} disabled={off} onClick={() => setRole(r)}
            className={`min-h-[44px] rounded-full border px-4 text-sm ${role === r ? (r === 'customer' ? 'border-okx bg-okx/15 text-okx' : 'border-glow bg-glow/15 text-glow-soft') : 'border-ink-600 text-fog-300 hover:text-fog-100'} disabled:opacity-40`}>
            {ROLE_TEXT[r]}
          </button>
        ))}
        <label className="ml-auto flex items-center gap-2 text-xs text-fog-500">Language
          <select className="min-h-[44px] rounded-lg border border-ink-600 bg-ink-900 px-2 text-sm text-fog-100" value={lang} disabled={on || phase === 'paused'}
            onChange={(e) => setLang(e.target.value)} aria-label="Speech language">
            {SPEECH_LANGS.map((l) => <option key={l.code} value={l.code}>{l.label}</option>)}
          </select>
        </label>
      </div>

      <div className="flex items-stretch gap-3">
        <div className="flex shrink-0 flex-col gap-2">
          {phase === 'paused' ? (
            <button type="button" disabled={off} onClick={() => ctl.current?.resume()} aria-label="Resume the microphone"
              className="flex h-20 w-20 flex-col items-center justify-center gap-1 rounded-2xl bg-glow text-xs font-medium text-ink-950 hover:bg-glow-soft disabled:opacity-40">
              <Play size={26} aria-hidden /> Resume
            </button>
          ) : on ? (
            <button type="button" onClick={() => ctl.current?.pause()} aria-label="Pause the microphone" disabled={phase === 'requesting'}
              className="flex h-20 w-20 flex-col items-center justify-center gap-1 rounded-2xl bg-amberx text-xs font-medium text-ink-950 disabled:opacity-60">
              <Pause size={26} aria-hidden /> {phase === 'requesting' ? 'Allow…' : 'Pause'}
            </button>
          ) : (
            <button type="button" disabled={off || supported === false} onClick={() => ctl.current?.start()} aria-label="Speak this line"
              className="flex h-20 w-20 flex-col items-center justify-center gap-1 rounded-2xl bg-glow text-xs font-medium text-ink-950 hover:bg-glow-soft disabled:opacity-40">
              <Mic size={28} aria-hidden /> Speak
            </button>
          )}
          {(on || phase === 'paused') && (
            <button type="button" onClick={() => ctl.current?.stop()} aria-label="Stop the microphone"
              className={`${big} bg-redx text-ink-950`}>
              <Square size={16} aria-hidden /> Stop
            </button>
          )}
        </div>
        <div className="min-w-0 flex-1">
          <label className="sr-only" htmlFor="voice-line-text">The line, as heard. Correct it before adding.</label>
          <textarea id="voice-line-text" rows={3} disabled={off} value={view.text} maxLength={4000}
            onChange={(e) => ctl.current?.edit(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); void add(); } }}
            placeholder={off ? disabledHint : 'Speak, type, or dictate (Wispr Flow / keyboard mic) here, then check the words'}
            className="h-full w-full rounded-xl border border-ink-600 bg-ink-900 p-3 text-base text-fog-100 placeholder:text-fog-600" />
          {view.interim && <p className="mt-1 text-sm italic text-fog-500" aria-live="polite">{view.interim}…</p>}
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <button type="button" disabled={off || busy || !tidy(view.text)} onClick={() => void add()}
          className="inline-flex min-h-[44px] items-center gap-2 rounded-xl bg-okx px-5 text-sm font-medium text-ink-950 hover:brightness-110 disabled:opacity-40">
          <Plus size={16} aria-hidden /> {busy ? 'Adding…' : `Add as ${ROLE_TEXT[role]}`}
        </button>
        {view.text && <Badge tone={view.viaMic ? 'blue' : 'slate'} title={view.viaMic ? "Words from the browser's speech recognition, checked by you" : 'Typed or dictated into the box'}>{view.viaMic ? 'Heard by browser speech' : 'Typed / dictated'}</Badge>}
        {phase === 'listening' && (
          <span className="rounded-full bg-redx/15 px-3 py-1 text-sm font-medium text-redx" role="status" data-testid="mic-indicator">
            ● Microphone on <span className="tabular-nums">{formatElapsed(ctl.current?.elapsedMs() ?? 0)}</span>
          </span>
        )}
        {phase === 'requesting' && <span className="text-sm text-fog-300" role="status">Waiting for microphone permission…</span>}
        {phase === 'paused' && <span className="text-sm text-amberx" role="status">Paused. Microphone off.</span>}
      </div>

      {supported === false && <p className="text-xs text-amberx">This browser has no built-in speech recognition (use Chrome or Edge). Typing and OS dictation such as Wispr Flow still work in the box.</p>}
      {phase === 'denied' && <p className="text-sm text-amberx" data-testid="mic-denied">The microphone is blocked for this site. You can allow it from the lock icon in the address bar, or just type the line in the box. Typing works the same.</p>}
      {err && phase !== 'denied' && <p role="alert" className="text-sm text-redx">{err}</p>}
      <p className="text-xs text-fog-600">Browser speech recognition: your browser&apos;s speech service turns speech into text (Chrome and Edge use their online service). Kaira receives only the text you add, never audio, and never speaks. The orb&apos;s movement uses only the loudness, measured on this device while the microphone is on.</p>
    </section>
  );
}

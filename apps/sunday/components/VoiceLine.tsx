'use client';
import { useEffect, useRef, useState } from 'react';
import { Mic, Pause, Play, Square, Plus } from 'lucide-react';
import { api, errorText, newKey } from '@/lib/api';
import { MicLevelMeter } from '@/lib/micLevel';
import { recognitionCtor, ROLE_TEXT, SPEECH_LANGS, tidy, type LineRole } from '@/lib/speech';
import { formatElapsed, VoiceLineController, type RecognitionCtor, type VoiceLineView, type VoicePhase } from '@/lib/voiceLine';

export type VoiceState = { phase: VoicePhase; levelSource: (() => number) | null };

/**
 * Voice-first line entry for the counter. The shopkeeper picks who is speaking, taps the microphone and speaks in Telugu,
 * Hindi or English; the browser's speech service writes the words into the box, where they can be corrected before they
 * are added. The same box accepts typing or OS-level dictation (Wispr Flow, the phone keyboard's microphone). Only text
 * reaches Kaira. Kaira never speaks back. The microphone is requested only when "Speak this line" is pressed; the
 * lifecycle (pause / resume / stop / denied / unmount) lives in lib/voiceLine.ts and is unit tested.
 */
export function VoiceLine({ biz, cid, onSent, disabledHint, onVoiceState, onBusy, stage }: {
  biz: string; cid: string | null; onSent: () => void; disabledHint: string;
  onVoiceState?: (v: VoiceState) => void; onBusy?: (busy: boolean) => void;
  /** The orb and its status line, drawn by the page; the microphone controls are composed directly under it. */
  stage?: { orb: React.ReactNode; status: React.ReactNode };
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
  const btn = 'k-trans inline-flex min-h-[48px] min-w-[48px] items-center justify-center gap-1.5 rounded-full px-4 text-sm font-medium disabled:cursor-not-allowed disabled:opacity-40';
  const primary = 'bg-glow text-ink-950 shadow-[inset_0_1px_0_rgba(255,255,255,0.35),0_8px_22px_-10px_rgba(130,167,255,0.8)] hover:bg-glow-soft';
  const controls = (
    <div className="flex flex-wrap items-center gap-1.5 lg:justify-center">
      {phase === 'paused' ? (
        <button type="button" disabled={off} onClick={() => ctl.current?.resume()} aria-label="Resume the microphone" className={`${btn} ${primary}`}>
          <Play size={17} aria-hidden /> Resume
        </button>
      ) : on ? (
        <button type="button" onClick={() => ctl.current?.pause()} aria-label="Pause the microphone" disabled={phase === 'requesting'}
          className={`${btn} border border-amberx/40 bg-amberx/10 text-amberx hover:bg-amberx/15 disabled:opacity-70`}>
          <Pause size={17} aria-hidden /> {phase === 'requesting' ? 'Allow…' : 'Pause'}
        </button>
      ) : (
        <button type="button" disabled={off || supported === false} onClick={() => ctl.current?.start()} aria-label="Speak this line" className={`${btn} ${primary}`}>
          <Mic size={18} aria-hidden /> Speak
        </button>
      )}
      {(on || phase === 'paused') && (
        <button type="button" onClick={() => ctl.current?.stop()} aria-label="Stop the microphone"
          className={`${btn} border border-redx/40 text-redx hover:bg-redx/10`}>
          <Square size={14} aria-hidden /> Stop
        </button>
      )}
    </div>
  );
  // Shown only while the microphone is really on. It never animates: the orb is the only moving thing.
  const indicator = phase === 'listening' ? (
    <span className="inline-flex items-center gap-1 rounded-full border border-redx/30 bg-redx/10 px-2.5 py-0.5 text-xs font-medium text-redx" role="status" data-testid="mic-indicator">
      ● Microphone on <span className="k-num">{formatElapsed(ctl.current?.elapsedMs() ?? 0)}</span>
    </span>
  ) : null;
  // With a stage, the orb's status line already says "waiting for permission" / "paused"; without one, say it here.
  const phaseText = stage ? null : phase === 'requesting'
    ? <span className="text-sm text-fog-300" role="status">Waiting for microphone permission…</span>
    : phase === 'paused' ? <span className="text-sm text-amberx" role="status">Paused. Microphone off.</span> : null;

  const entry = (
    <div className="min-w-0 space-y-3">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <span className="k-label">Who is speaking?</span>
        <div className="inline-flex rounded-k-sm border border-white/10 bg-black/20 p-0.5">
          {(['customer', 'shopkeeper'] as LineRole[]).map((r) => (
            <button key={r} type="button" aria-pressed={role === r} disabled={off} onClick={() => setRole(r)}
              className={`k-trans min-h-[44px] rounded-[8px] px-3.5 text-sm disabled:opacity-40 ${role === r ? 'bg-white/[0.09] text-fog-100 shadow-[inset_0_1px_0_rgba(255,255,255,0.06)]' : 'text-fog-500 hover:text-fog-200'}`}>
              {ROLE_TEXT[r]}
            </button>
          ))}
        </div>
        <label className="ml-auto flex items-center gap-2 text-xs text-fog-500">Language
          <select className="k-trans min-h-[44px] rounded-k-sm border border-white/10 bg-black/25 px-2 text-sm text-fog-100 hover:border-white/15 focus:border-glow/60 focus:outline-none" value={lang} disabled={on || phase === 'paused'}
            onChange={(e) => setLang(e.target.value)} aria-label="Speech language">
            {SPEECH_LANGS.map((l) => <option key={l.code} value={l.code}>{l.label}</option>)}
          </select>
        </label>
      </div>

      <div>
        <label className="sr-only" htmlFor="voice-line-text">The line, as heard. Correct it before adding.</label>
        <textarea id="voice-line-text" rows={3} disabled={off} value={view.text} maxLength={4000}
          onChange={(e) => ctl.current?.edit(e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); void add(); } }}
          placeholder={off ? disabledHint : 'Speak, type, or dictate (Wispr Flow / keyboard mic) here, then check the words'}
          className="k-trans block w-full resize-y rounded-k-sm border border-white/10 bg-black/25 px-3.5 py-3 text-base leading-relaxed text-fog-100 placeholder:text-fog-600 hover:border-white/15 focus:border-glow/60 focus:outline-none focus:ring-2 focus:ring-glow/20 disabled:opacity-50" />
        {view.interim && <p className="mt-1.5 text-sm italic text-fog-500" aria-live="polite">{view.interim}…</p>}
      </div>

      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <button type="button" disabled={off || busy || !tidy(view.text)} onClick={() => void add()}
          className="k-trans inline-flex min-h-[44px] items-center gap-2 rounded-k-sm bg-fog-100 px-4 text-sm font-medium text-ink-950 hover:bg-white disabled:cursor-not-allowed disabled:opacity-35">
          <Plus size={16} aria-hidden /> {busy ? 'Adding…' : `Add as ${ROLE_TEXT[role]}`}
        </button>
        {view.text && (
          <span className="text-xs text-fog-500" title={view.viaMic ? "Words from the browser's speech recognition, checked by you" : 'Typed or dictated into the box'}>
            {view.viaMic ? 'Heard by browser speech' : 'Typed / dictated'}
          </span>
        )}
        {!stage && indicator}
        {phaseText}
      </div>

      {supported === false && <p className="text-xs text-amberx">This browser has no built-in speech recognition (use Chrome or Edge). Typing and OS dictation such as Wispr Flow still work in the box.</p>}
      {phase === 'denied' && <p className="text-sm text-amberx" data-testid="mic-denied">The microphone is blocked for this site. You can allow it from the lock icon in the address bar, or just type the line in the box. Typing works the same.</p>}
      {err && phase !== 'denied' && <p role="alert" className="text-sm text-redx">{err}</p>}
      <p className="text-2xs leading-relaxed text-fog-600">Browser speech recognition: your browser&apos;s speech service turns speech into text (Chrome and Edge use their online service). Kaira receives only the text you add, never audio, and never speaks. The orb&apos;s movement uses only the loudness, measured on this device while the microphone is on.</p>
    </div>
  );

  if (!stage) {
    return (
      <section aria-label="Add a line by voice" className="space-y-3" data-testid="voice-line">
        {controls}
        {entry}
      </section>
    );
  }
  return (
    <section aria-label="Add a line by voice" className={STAGE_GRID} data-testid="voice-line">
      <VoiceStage orb={stage.orb} status={stage.status}>
        {indicator}
        {controls}
      </VoiceStage>
      {entry}
    </section>
  );
}

/** Two columns on wide screens (the orb stage, then the work area); on phones the orb sits beside its status and controls. */
export const STAGE_GRID = 'grid gap-5 lg:grid-cols-[16rem_minmax(0,1fr)] lg:gap-8';

/** The orb with its status line and the controls that belong to it. Compact on phones: orb left, words and buttons right. */
export function VoiceStage({ orb, status, children }: { orb: React.ReactNode; status: React.ReactNode; children?: React.ReactNode }) {
  return (
    <div className="flex min-w-0 items-center gap-4 lg:flex-col lg:justify-center lg:gap-3 lg:border-r lg:border-white/[0.07] lg:pr-8">
      <div className="w-[104px] shrink-0 sm:w-[136px] lg:w-[184px]">{orb}</div>
      <div className="flex min-w-0 flex-1 flex-col items-start gap-2.5 lg:flex-none lg:items-center lg:text-center">
        {status}
        {children}
      </div>
    </div>
  );
}

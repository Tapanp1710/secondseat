// Lifecycle of the per-line browser speech microphone on the counter (components/VoiceLine.tsx), kept free of React so
// it can be unit tested with mock recognisers and meters (tests/voiceLineController.test.ts).
//
//   idle --start()--> requesting --audiostart/start--> listening --pause()--> paused --resume()--> requesting ...
//   requesting/listening --stop() or recognition end--> idle
//   requesting/listening --error not-allowed--> denied        --other error--> error
//   dispose(): releases recognition and meter (unmount, conversation ended)
//
// start() is the ONLY way the microphone is requested and it is called only from a user action; nothing listens on
// construct, on mount, or automatically. The level meter is started only after the recogniser reported audio
// (permission already granted, so there is no second prompt) and only measures loudness for the orb.
import { joinResults, speechErrorText, tidy, type RecognitionLike } from './speech';

export type VoicePhase = 'idle' | 'requesting' | 'listening' | 'paused' | 'denied' | 'error';

/** Recogniser with the optional start events browsers fire (onaudiostart: audio capture began, i.e. permission granted). */
export type RecognitionWithAudio = RecognitionLike & { onaudiostart?: (() => void) | null; onstart?: (() => void) | null };
export type RecognitionCtor = new () => RecognitionWithAudio;
export type LevelMeterLike = { start(): Promise<unknown> | unknown; stop(): void; level(): number };

export type VoiceLineView = {
  phase: VoicePhase;
  text: string;     // the line as heard / typed; kept across pause and resume
  interim: string;  // the still-changing tail from the recogniser
  viaMic: boolean;  // the text came from speech recognition (not typed)
  error: string;
};

export type VoiceLineDeps = {
  recognition: () => RecognitionCtor | null;
  meter?: () => LevelMeterLike;
  now?: () => number;
};

const DENIED = new Set(['not-allowed', 'service-not-allowed']);
export const MIC_START_FAILED = 'The microphone could not start. Try again, or type / dictate into the box.';

export class VoiceLineController {
  lang = 'hi-IN';
  private v: VoiceLineView = { phase: 'idle', text: '', interim: '', viaMic: false, error: '' };
  private rec: RecognitionWithAudio | null = null;
  private meter: LevelMeterLike | null = null;
  private base = '';
  private edited = false;
  private gen = 0;
  private startedAt: number | null = null;
  private elapsedBase = 0;
  private disposed = false;
  private readonly now: () => number;

  constructor(private readonly deps: VoiceLineDeps, private readonly onChange: (v: VoiceLineView) => void = () => {}) {
    this.now = deps.now ?? (() => Date.now());
  }

  get view(): VoiceLineView { return this.v; }
  get phase(): VoicePhase { return this.v.phase; }
  get active(): boolean { return this.v.phase === 'requesting' || this.v.phase === 'listening'; }
  supported(): boolean { return !!this.deps.recognition(); }

  /** Milliseconds the microphone has been listening in this line (paused time excluded). */
  elapsedMs(): number {
    return this.elapsedBase + (this.startedAt !== null ? Math.max(0, this.now() - this.startedAt) : 0);
  }

  /** Live microphone level 0..1 for the orb; 0 unless listening. */
  level = (): number => (this.v.phase === 'listening' && this.meter ? this.meter.level() : 0);

  private set(p: Partial<VoiceLineView>) {
    this.v = { ...this.v, ...p };
    if (!this.disposed) this.onChange(this.v);
  }

  /** User action: request the microphone and start recognising. Ignored while already requesting or listening. */
  start(): boolean {
    if (this.disposed || this.active) return false;
    const Ctor = this.deps.recognition();
    if (!Ctor) return false;
    const fromPause = this.v.phase === 'paused';
    if (!fromPause) this.elapsedBase = 0;
    const mine = ++this.gen;
    let r: RecognitionWithAudio;
    try { r = new Ctor(); } catch { this.set({ phase: 'error', error: MIC_START_FAILED }); return false; }
    r.lang = this.lang; r.continuous = true; r.interimResults = true; r.maxAlternatives = 1;
    this.base = this.v.text ? this.v.text + ' ' : '';
    this.edited = false;
    const live = () => mine === this.gen && this.rec === r;
    const began = () => { if (live() && this.v.phase === 'requesting') this.beginListening(); };
    r.onaudiostart = began;
    r.onstart = began; // fallback for engines without onaudiostart; the first of the two wins
    r.onresult = (e) => {
      if (mine !== this.gen || this.edited) return; // a later session, or the person edited the box: never overwrite
      const { final, interim } = joinResults(e.results);
      if (final) this.set({ text: tidy(this.base + final), viaMic: true, interim });
      else this.set({ interim });
    };
    r.onerror = (e) => {
      if (mine !== this.gen) return;
      const msg = speechErrorText(e.error);
      if (DENIED.has(e.error)) { this.release(); this.set({ phase: 'denied', error: msg, interim: '' }); return; }
      if (!msg) return; // 'aborted' (we stopped it)
      if (this.active) { this.release(); this.set({ phase: 'error', error: msg, interim: '' }); }
      else this.set({ error: msg });
    };
    r.onend = () => {
      if (this.rec === r) this.rec = null;
      if (mine !== this.gen) return;
      if (this.active) { this.release(); this.set({ phase: 'idle', interim: '' }); }
      else this.set({ interim: '' });
    };
    this.rec = r;
    this.set({ phase: 'requesting', error: '' });
    try { r.start(); } catch {
      this.rec = null; this.gen++;
      this.set({ phase: 'error', error: MIC_START_FAILED });
      return false;
    }
    return true;
  }

  private beginListening() {
    this.startedAt = this.now();
    this.set({ phase: 'listening' });
    if (this.deps.meter) {
      try { this.meter = this.deps.meter(); void Promise.resolve(this.meter.start()).catch(() => {}); }
      catch { this.meter = null; } // no meter: the orb simply does not react to loudness
    }
  }

  /** Stop the meter and fold listening time into the elapsed total. Recognition is handled by the caller. */
  private release() {
    if (this.startedAt !== null) { this.elapsedBase += Math.max(0, this.now() - this.startedAt); this.startedAt = null; }
    if (this.meter) { try { this.meter.stop(); } catch { /* already stopped */ } this.meter = null; }
  }

  /** Pause: the microphone is released (recognition and meter stop); the text stays; resume() continues it. */
  pause(): void {
    if (!this.active) return;
    this.rec?.stop(); // results already in flight for this session may still arrive and are kept
    this.release();
    this.set({ phase: 'paused', interim: '' });
  }

  resume(): boolean { return this.v.phase === 'paused' ? this.start() : false; }

  /** Stop the microphone; the text stays in the box. */
  stop(): void {
    const wasOn = this.active || this.v.phase === 'paused';
    this.rec?.stop();
    this.release();
    if (wasOn) this.set({ phase: 'idle', interim: '' });
    this.elapsedBase = 0;
  }

  /** The person typed in the box. While the mic is on, it stops and later results of that session are ignored. */
  edit(text: string): void {
    if (this.rec) this.edited = true; // includes a session just stopped whose last results are still arriving
    if (this.active) this.stop();
    this.set({ text, viaMic: false });
  }

  /** The line was added: clear the box. */
  clearText(): void { this.set({ text: '', interim: '', viaMic: false }); }
  setError(error: string): void { this.set({ error }); }

  /** Unmount / conversation ended: release everything; no further callbacks. */
  dispose(): void {
    this.gen++;
    const r = this.rec;
    this.rec = null;
    if (r) {
      r.onresult = null; r.onerror = null; r.onend = null; r.onaudiostart = null; r.onstart = null;
      try { r.abort(); } catch { /* already ended */ }
    }
    this.release();
    this.elapsedBase = 0;
    this.v = { ...this.v, phase: 'idle', interim: '' };
    this.disposed = true;
  }
}

export function formatElapsed(ms: number): string {
  const s = Math.max(0, Math.floor(ms / 1000));
  return `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`;
}

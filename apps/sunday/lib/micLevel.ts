// Microphone LEVEL meter for the orb. It only measures loudness, on this device, while the user has the microphone on:
// nothing is recorded, uploaded, stored or played back. It is started only by an explicit call (after the user pressed
// Speak and the browser already granted the microphone), never on page load, and stop() releases everything.
// If Web Audio or getUserMedia is missing or fails, the meter reports available=false and level() stays 0, so the orb
// falls back to a non-reactive "listening" animation. Nothing here ever throws to the UI.

/** The small part of a MediaStreamTrack the meter uses. */
export type TrackLike = {
  stop(): void;
  addEventListener?(type: 'ended', fn: () => void): void;
  removeEventListener?(type: 'ended', fn: () => void): void;
};
export type StreamLike = { getTracks(): TrackLike[] };
export type AnalyserLike = { fftSize: number; getFloatTimeDomainData(buf: Float32Array): void; disconnect?(): void };
export type SourceLike = { connect(node: AnalyserLike): void; disconnect?(): void };
export type AudioContextLike = {
  createMediaStreamSource(stream: StreamLike): SourceLike;
  createAnalyser(): AnalyserLike;
  close?(): Promise<void> | void;
};

export type MicLevelDeps = {
  getUserMedia?: ((c: { audio: unknown; video: false }) => Promise<StreamLike>) | null;
  createAudioContext?: (() => AudioContextLike) | null;
  /** The microphone was ended by the browser or OS (unplugged, permission revoked). The meter has already stopped. */
  onEnded?: () => void;
};

export const METER_FFT_SIZE = 512;
/** RMS at or below this is treated as silence (room noise); at or above CEIL the level is 1. */
export const METER_NOISE_FLOOR = 0.01;
export const METER_CEIL = 0.3;
const ATTACK = 0.5;   // share of the new value when the level rises (fast)
const RELEASE = 0.15; // share of the new value when the level falls (slow decay)

function browserGetUserMedia(): MicLevelDeps['getUserMedia'] {
  if (typeof navigator === 'undefined') return null;
  const md = (navigator as { mediaDevices?: { getUserMedia?: (c: unknown) => Promise<StreamLike> } }).mediaDevices;
  return md && typeof md.getUserMedia === 'function' ? (c) => md.getUserMedia!(c) : null;
}
function browserAudioContext(): MicLevelDeps['createAudioContext'] {
  if (typeof window === 'undefined') return null;
  const w = window as unknown as { AudioContext?: new () => AudioContextLike; webkitAudioContext?: new () => AudioContextLike };
  const C = w.AudioContext ?? w.webkitAudioContext;
  return C ? () => new C() : null;
}

/** Map a raw RMS (0..1 full scale) to 0..1 above the noise floor. Non-finite input is silence. */
export function rmsToLevel(rms: number): number {
  if (!Number.isFinite(rms) || rms <= METER_NOISE_FLOOR) return 0;
  const v = (rms - METER_NOISE_FLOOR) / (METER_CEIL - METER_NOISE_FLOOR);
  return Math.sqrt(Math.min(1, v)); // sqrt: quiet speech still visibly moves the orb
}

/** RMS of time-domain samples, ignoring invalid (NaN / infinite) samples and clamping to -1..1. */
export function rmsOf(buf: Float32Array): number {
  let sum = 0, n = 0;
  for (let i = 0; i < buf.length; i++) {
    const s = buf[i];
    if (!Number.isFinite(s)) continue;
    const c = s > 1 ? 1 : s < -1 ? -1 : s;
    sum += c * c; n++;
  }
  return n ? Math.sqrt(sum / n) : 0;
}

export class MicLevelMeter {
  /** false once Web Audio / getUserMedia turned out to be missing or failed; the orb then does not react to sound. */
  available = true;
  private readonly gum: MicLevelDeps['getUserMedia'];
  private readonly mkCtx: MicLevelDeps['createAudioContext'];
  private readonly onEnded?: () => void;
  private gen = 0;
  private pending: Promise<boolean> | null = null;
  private stream: StreamLike | null = null;
  private ctx: AudioContextLike | null = null;
  private source: SourceLike | null = null;
  private analyser: AnalyserLike | null = null;
  private buf: Float32Array | null = null;
  private smooth = 0;
  private endedFn: (() => void) | null = null;

  constructor(deps: MicLevelDeps = {}) {
    this.gum = deps.getUserMedia !== undefined ? deps.getUserMedia : browserGetUserMedia();
    this.mkCtx = deps.createAudioContext !== undefined ? deps.createAudioContext : browserAudioContext();
    this.onEnded = deps.onEnded;
    if (!this.gum || !this.mkCtx) this.available = false;
  }

  /** True while a stream is open and metered. */
  get running(): boolean { return !!this.analyser; }

  /** Open ONE microphone stream for metering. A repeated call while starting or running is ignored (same promise).
   * Resolves true when metering, false when unavailable or stopped meanwhile. Never rejects. */
  start(): Promise<boolean> {
    if (this.pending) return this.pending;
    if (this.analyser) return Promise.resolve(true);
    if (!this.gum || !this.mkCtx) { this.available = false; return Promise.resolve(false); }
    const mine = ++this.gen;
    const p = this.open(mine).finally(() => { if (this.pending === p) this.pending = null; });
    this.pending = p;
    return p;
  }

  private async open(mine: number): Promise<boolean> {
    let stream: StreamLike;
    try {
      stream = await this.gum!({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true }, video: false });
    } catch { if (mine === this.gen) this.available = false; return false; }
    if (mine !== this.gen) { releaseStream(stream); return false; } // stop() ran while the browser was answering
    try {
      const ctx = this.mkCtx!();
      const analyser = ctx.createAnalyser();
      analyser.fftSize = METER_FFT_SIZE;
      const source = ctx.createMediaStreamSource(stream);
      source.connect(analyser);
      this.stream = stream; this.ctx = ctx; this.source = source; this.analyser = analyser;
      this.buf = new Float32Array(analyser.fftSize);
      this.smooth = 0;
      const ended = () => { if (mine === this.gen) { this.stop(); this.onEnded?.(); } };
      this.endedFn = ended;
      for (const t of stream.getTracks()) t.addEventListener?.('ended', ended);
      return true;
    } catch {
      releaseStream(stream);
      this.available = false;
      this.teardown();
      return false;
    }
  }

  /** Current smoothed level 0..1, computed on demand (the orb reads it from its own animation frame). 0 when stopped. */
  level(): number {
    const a = this.analyser, buf = this.buf;
    if (!a || !buf) return 0;
    let raw = 0;
    try { a.getFloatTimeDomainData(buf); raw = rmsToLevel(rmsOf(buf)); } catch { raw = 0; }
    const k = raw > this.smooth ? ATTACK : RELEASE;
    this.smooth = this.smooth + (raw - this.smooth) * k;
    if (this.smooth < 0.001) this.smooth = 0;
    return Math.max(0, Math.min(1, this.smooth));
  }

  /** Release the microphone and audio graph. Idempotent; also cancels a start() still waiting for the browser. */
  stop(): void {
    this.gen++;
    this.pending = null;
    this.teardown();
  }

  private teardown() {
    const s = this.stream;
    if (s) {
      for (const t of s.getTracks()) { if (this.endedFn) t.removeEventListener?.('ended', this.endedFn); }
      releaseStream(s);
    }
    try { this.source?.disconnect?.(); } catch { /* already disconnected */ }
    try { this.analyser?.disconnect?.(); } catch { /* already disconnected */ }
    const ctx = this.ctx;
    if (ctx) { try { void Promise.resolve(ctx.close?.()).catch(() => {}); } catch { /* already closed */ } }
    this.stream = null; this.ctx = null; this.source = null; this.analyser = null; this.buf = null;
    this.endedFn = null; this.smooth = 0;
  }
}

function releaseStream(s: StreamLike) {
  try { for (const t of s.getTracks()) { try { t.stop(); } catch { /* already stopped */ } } } catch { /* ignore */ }
}

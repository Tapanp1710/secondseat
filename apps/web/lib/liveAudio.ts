// Live meeting audio, client side. Pure logic only (no browser audio APIs) so it can be unit-tested:
//   resampling to 16 kHz mono PCM16, chunk assembly on a wall-clock timeline, and an ordered uploader with a bounded
//   backlog, retries with backoff, duplicate-safe resends and resynchronisation after reconnecting.
// Raw audio is held only in the bounded backlog until the server acknowledges it.
import type {
  AttributionSource, EpistemicStatus, InsightSurface, LiveChunkResult, LiveEvent, TranscriptOrigin,
} from './api';
import type { Tone } from './workspace';

export const TARGET_RATE = 16000;

/** Average-then-pick resampler (box low-pass) from the device rate to 16 kHz. */
export function downsample(input: Float32Array, inRate: number, outRate = TARGET_RATE): Float32Array {
  if (inRate === outRate) return input.slice();
  if (inRate < outRate) throw new Error('Upsampling is not supported');
  const ratio = inRate / outRate;
  const n = Math.floor(input.length / ratio);
  const out = new Float32Array(n);
  for (let i = 0; i < n; i++) {
    const a = Math.floor(i * ratio);
    const b = Math.min(input.length, Math.floor((i + 1) * ratio));
    let sum = 0;
    for (let j = a; j < b; j++) sum += input[j];
    out[i] = b > a ? sum / (b - a) : 0;
  }
  return out;
}

export function floatToPcm16(x: Float32Array): Int16Array {
  const out = new Int16Array(x.length);
  for (let i = 0; i < x.length; i++) {
    const v = Math.max(-1, Math.min(1, x[i]));
    out[i] = v < 0 ? Math.round(v * 32768) : Math.round(v * 32767);
  }
  return out;
}

export type Chunk = { seq: number; offsetMs: number; pcm: ArrayBuffer };

/** Collects 16 kHz samples into fixed-size chunks. offsetMs is on the stream's wall-clock timeline: paused time is added
 * with skip(), so the server can tell a pause from lost audio and event times stay true. */
export class ChunkAssembler {
  private buf: Int16Array;
  private fill = 0;
  private seq = 0;
  private timelineMs = 0;
  constructor(public readonly chunkMs = 500) {
    this.buf = new Int16Array((TARGET_RATE * chunkMs) / 1000);
  }
  push(samples: Int16Array): Chunk[] {
    const out: Chunk[] = [];
    let i = 0;
    while (i < samples.length) {
      const take = Math.min(this.buf.length - this.fill, samples.length - i);
      this.buf.set(samples.subarray(i, i + take), this.fill);
      this.fill += take;
      i += take;
      if (this.fill === this.buf.length) out.push(this.emit());
    }
    return out;
  }
  /** Emit whatever is buffered (stop or pause). */
  flush(): Chunk[] {
    return this.fill > 0 ? [this.emit()] : [];
  }
  /** A pause of `ms`: the next chunk's offset jumps by that much. */
  skip(ms: number) {
    this.timelineMs += Math.max(0, Math.round(ms));
  }
  /** Continue after a server-side resynchronisation (e.g. a resumed stream or a rejected far-ahead chunk). */
  resyncTo(seq: number) {
    this.seq = Math.max(this.seq, seq);
  }
  get nextSeq() { return this.seq; }
  private emit(): Chunk {
    const data = this.buf.slice(0, this.fill);
    const c = { seq: this.seq++, offsetMs: this.timelineMs, pcm: data.buffer };
    this.timelineMs += Math.round((this.fill * 1000) / TARGET_RATE);
    this.fill = 0;
    return c;
  }
}

export type UploaderState = 'live' | 'reconnecting' | 'stopped';
export type SendFn = (c: Chunk, after: number) => Promise<LiveChunkResult>;
type ErrorLike = { status?: number; code?: string; message?: string };

/** Ordered, one-at-a-time upload. A failed send is retried with backoff (the server de-duplicates by seq, so resending
 * after a lost response is safe). The backlog is bounded: when the network is down too long the oldest audio is
 * dropped (the server reports the gap) rather than growing memory without limit. Terminal server answers (paused,
 * stopped, lost stream, forbidden) stop the uploader. */
export class Uploader {
  state: UploaderState = 'live';
  dropped = 0;
  sent = 0;
  retries = 0;
  lastError: string | null = null;
  terminal: string | null = null;
  private queue: Chunk[] = [];
  private running = false;
  private after = 0;
  constructor(
    private send: SendFn,
    private onEvents: (evs: LiveEvent[]) => void,
    private onState: (s: UploaderState, detail?: string) => void = () => {},
    private opts: { maxBacklog?: number; baseDelayMs?: number; maxDelayMs?: number; sleep?: (ms: number) => Promise<void> } = {},
  ) {}

  get backlog() { return this.queue.length; }
  get cursor() { return this.after; }
  setCursor(n: number) { this.after = Math.max(this.after, n); }

  enqueue(chunks: Chunk[]) {
    if (this.state === 'stopped') return;
    this.queue.push(...chunks);
    const max = this.opts.maxBacklog ?? 60;
    while (this.queue.length > max) { this.queue.shift(); this.dropped++; }
    void this.pump();
  }

  /** Resolve when everything queued has been acknowledged (or the uploader stopped). */
  async drain(timeoutMs = 10000): Promise<boolean> {
    const sleep = this.opts.sleep ?? ((ms: number) => new Promise<void>((r) => setTimeout(r, ms)));
    const end = Date.now() + timeoutMs;
    while ((this.queue.length || this.running) && this.state !== 'stopped' && Date.now() < end) await sleep(50);
    return this.queue.length === 0;
  }

  stop(reason = 'stopped') {
    this.state = 'stopped';
    this.terminal = this.terminal ?? reason;
    this.queue = [];
    this.onState('stopped', reason);
  }

  private async pump() {
    if (this.running) return;
    this.running = true;
    const sleep = this.opts.sleep ?? ((ms: number) => new Promise<void>((r) => setTimeout(r, ms)));
    let delay = this.opts.baseDelayMs ?? 250;
    try {
      while (this.queue.length && this.state !== 'stopped') {
        const c = this.queue[0];
        try {
          const r = await this.send(c, this.after);
          this.queue.shift();
          this.sent++;
          if (r.events.length) {
            this.after = Math.max(this.after, ...r.events.map((e) => e.id));
            this.onEvents(r.events);
          }
          if (this.state === 'reconnecting') { this.state = 'live'; this.onState('live'); }
          delay = this.opts.baseDelayMs ?? 250;
        } catch (err) {
          const e = (err ?? {}) as ErrorLike;
          if (e.status === 409 || e.status === 403 || e.status === 404 || e.status === 401) {
            this.stop(e.code ?? `http_${e.status}`);
            return;
          }
          if (e.status === 422 || e.status === 413 || e.status === 415) {  // this chunk can never succeed: drop it
            this.queue.shift();
            this.dropped++;
            this.lastError = e.code ?? 'invalid_chunk';
            continue;
          }
          // network failure, 429 or 5xx: keep the chunk, back off, try again
          this.retries++;
          this.lastError = e.code ?? 'network';
          if (this.state !== 'reconnecting') { this.state = 'reconnecting'; this.onState('reconnecting', this.lastError); }
          await sleep(delay);
          delay = Math.min(this.opts.maxDelayMs ?? 4000, delay * 2);
        }
      }
    } finally {
      this.running = false;
    }
  }
}

// ── labels ──

const ORIGIN: Record<TranscriptOrigin, { label: string; tone: Tone; title: string }> = {
  typed: { label: 'Typed', tone: 'slate', title: 'Typed or pasted by the organiser.' },
  meet_import: { label: 'Meet import', tone: 'slate', title: 'Imported from a Google Meet transcript export.' },
  live_stt: { label: 'Live transcription', tone: 'indigo', title: 'Transcribed from captured audio by the server’s speech-to-text.' },
  dev_fixture: { label: 'Development transcript', tone: 'amber', title: 'Development adapter: NOT recognised from audio. The words come from a fixed script.' },
};
export function originLabel(o: string | null | undefined) {
  return ORIGIN[(o ?? 'typed') as TranscriptOrigin] ?? { label: o ?? 'Unknown', tone: 'slate' as Tone, title: '' };
}
export function isDevelopmentOrigin(o: string | null | undefined) { return o === 'dev_fixture'; }

const EPISTEMIC: Record<EpistemicStatus, { label: string; tone: Tone }> = {
  verified: { label: 'Verified', tone: 'emerald' },
  inferred: { label: 'Inferred', tone: 'amber' },
  unresolved: { label: 'Unresolved', tone: 'red' },
  ignored: { label: 'Ignored instruction', tone: 'slate' },
};
/** Unknown values are shown as Inferred, never as Verified. */
export function epistemicLabel(s: string | null | undefined, basis?: string | null) {
  return EPISTEMIC[(s ?? basis ?? '') as EpistemicStatus] ?? EPISTEMIC.inferred;
}

const SURFACE: Record<InsightSurface, string> = {
  room: 'Said to the meeting',
  private_alert: 'Private alert',
  private_quiet: 'Recorded quietly',
};
export function surfaceLabel(s: string | null | undefined) { return SURFACE[(s ?? '') as InsightSurface] ?? 'Private'; }

const ATTRIBUTION: Record<AttributionSource, string> = {
  organiser_selected: 'Speaker chosen by the organiser',
  device_owner_declared: 'Your microphone (you declared only you are heard)',
  unknown: 'Unknown speaker',
  meet_import: 'Name from the Meet export (not verified)',
  organiser_confirmed: 'Speaker confirmed by the organiser',
};
export function attributionLabel(a: string | null | undefined) { return ATTRIBUTION[(a ?? '') as AttributionSource] ?? 'Unknown speaker'; }

export type LiveUiState = 'idle' | 'requesting' | 'connecting' | 'live' | 'reconnecting' | 'paused' | 'stopping' | 'stopped' | 'error';
const UI: Record<LiveUiState, { label: string; tone: Tone }> = {
  idle: { label: 'Not capturing', tone: 'slate' },
  requesting: { label: 'Waiting for browser permission', tone: 'amber' },
  connecting: { label: 'Connecting', tone: 'amber' },
  live: { label: 'Capturing audio', tone: 'red' },
  reconnecting: { label: 'Connection lost: retrying', tone: 'amber' },
  paused: { label: 'Paused: nothing is captured', tone: 'slate' },
  stopping: { label: 'Finishing transcription', tone: 'amber' },
  stopped: { label: 'Stopped', tone: 'slate' },
  error: { label: 'Error', tone: 'red' },
};
export function liveStateLabel(s: LiveUiState) { return UI[s]; }

const STOP_REASON: Record<string, string> = {
  organiser: 'You stopped capture.',
  meeting_ended: 'The meeting ended, so capture stopped.',
  idle_timeout: 'No audio arrived for a while, so capture paused.',
  access_revoked: 'Your access changed, so capture stopped and the remaining audio was discarded.',
  provider_failed: 'Transcription failed on the server, so capture stopped. Nothing further was recorded.',
  server_restart: 'The server restarted. Start a new capture.',
  stream_lost: 'The server restarted. Start a new capture.',
  stream_stopped: 'Capture has stopped.',
  stream_paused: 'Capture is paused.',
  not_found: 'This capture is no longer available.',
};
export function stopReasonText(r: string | null | undefined) { return r ? STOP_REASON[r] ?? `Capture stopped (${r}).` : ''; }

/** Why Start is disabled; empty string when capture may start. Mirrors the server's checks (which decide). */
export function liveStartBlocker(o: {
  providerReady: boolean; consent: boolean; source: string; policy: string; mode: string; status: string; tabSupported: boolean;
}): string {
  if (o.mode === 'off') return 'SecondSeat is off for this meeting: no audio can be captured.';
  if (o.status !== 'active') return 'This meeting has ended.';
  if (!o.providerReady) return 'Live transcription is not available on this server.';
  if (o.source === 'tab_audio' && !o.tabSupported) return 'This browser cannot share tab audio. Use Chrome or Edge on a desktop.';
  if (o.source === 'tab_audio' && o.policy !== 'unknown') return 'Tab audio carries other people’s voices: speakers stay unknown.';
  if (!o.consent) return 'Confirm that everyone who can be heard has agreed to transcription.';
  return '';
}

export const LIVE_CONSENT_TEXT = 'Everyone who can be heard has been told SecondSeat is transcribing this audio, and has agreed';
export const LIVE_RETENTION_NOTE = 'Audio is sent to the SecondSeat server, held in memory only until it is transcribed, and then discarded. It is never stored.';
export const TAB_AUDIO_NOTE = 'Your browser will ask which tab to share. Pick the meeting tab and tick “Share tab audio”. Only that tab’s sound is captured; everyone heard in it is an unknown speaker until you say who spoke.';

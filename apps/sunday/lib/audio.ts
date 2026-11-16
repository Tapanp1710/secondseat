// Client audio for Sunday: 16 kHz mono PCM16, wall-clock chunking, ordered uploader (ported from SecondSeat liveAudio.ts)
// plus a voice-activity gate so silence is never uploaded. Pure logic is separated from browser APIs for unit tests.
import type { LiveChunkResult, LiveEvent } from './api';

export const TARGET_RATE = 16000;

// ── Resampling (D-15) ──
// Band-limited polyphase resampler: Kaiser-windowed sinc, stopband from the lower Nyquist frequency (8 kHz when going to
// 16 kHz), 1 kHz transition band, ~70 dB design attenuation. The browser twin of resample() in
// apps/api/secondseat/live/audio.py (same design). Replaces the old block-wise box average, which (a) let a 10 kHz tone
// through at about -6 dB, folding it into the speech band, and (b) resampled every audio block independently, dropping
// the fractional output sample of each block (48 kHz, 2048-sample blocks: 682 instead of 682.67 samples), so the stream
// timeline drifted by ~1 ms per second. This one is stateful: output n is always input time n / 16000 s exactly.

const ATTEN_DB = 70;
const TRANSITION_HZ = 1000;
const MAX_EXACT_PHASES = 1024; // all common device rates (44.1/48/88.2/96/192 kHz, 8-32 kHz) need at most 640

function gcd(a: number, b: number): number { while (b) { [a, b] = [b, a % b]; } return a; }
function besselI0(x: number): number {
  let sum = 1, term = 1;
  const q = (x * x) / 4;
  for (let k = 1; k < 60; k++) { term *= q / (k * k); sum += term; if (term < sum * 1e-17) break; }
  return sum;
}
function sinc(x: number): number { return x === 0 ? 1 : Math.sin(Math.PI * x) / (Math.PI * x); }

export function resampleDesign(inRate: number, outRate = TARGET_RATE) {
  const loNyq = Math.min(inRate, outRate) / 2;
  const transition = Math.min(TRANSITION_HZ, loNyq / 8);
  const cutoff = loNyq - transition / 2;
  const half = Math.max(2, Math.ceil(0.5 * ((ATTEN_DB - 7.95) / (14.36 * transition)) * inRate));
  return { cutoff, transition, half };
}

/** Streaming resampler: push() blocks of any size, flush() at the end. Concatenated output is identical whatever the
 * block sizes, has length floor(inputSamples * outRate / inRate) after flush(), and output sample n sits at input time
 * n / outRate (zero delay). Equal rates pass samples through unchanged. Memory: only the filter's history is kept. */
export class StreamResampler {
  private readonly up: number;
  private readonly down: number;
  private readonly half: number;
  private readonly phases: number;
  private readonly table: Float32Array[];
  private buf = new Float32Array(0);
  private bufStart = 0; // absolute input index of buf[0]
  private nIn = 0;
  private nOut = 0;
  constructor(readonly inRate: number, readonly outRate = TARGET_RATE) {
    if (!(inRate > 0 && outRate > 0) || !Number.isInteger(inRate) || !Number.isInteger(outRate)) throw new Error('Invalid sample rate');
    const g = gcd(inRate, outRate);
    this.up = outRate / g;
    this.down = inRate / g;
    const { cutoff, half } = resampleDesign(inRate, outRate);
    this.half = half;
    this.phases = this.up <= MAX_EXACT_PHASES ? this.up : MAX_EXACT_PHASES;
    const fc = cutoff / inRate;
    const beta = 0.1102 * (ATTEN_DB - 8.7);
    const i0b = besselI0(beta);
    this.table = [];
    // exact phases p/up when few; otherwise MAX_EXACT_PHASES+1 quantised phases (error < 1/2048 of an input sample)
    const rows = this.up <= MAX_EXACT_PHASES ? this.up : MAX_EXACT_PHASES + 1;
    for (let p = 0; p < rows; p++) {
      const frac = p / this.phases;
      const w = new Float32Array(2 * half + 1);
      let sum = 0;
      for (let j = -half; j <= half; j++) {
        const u = j - frac;
        const r = u / (half + 1);
        const win = besselI0(beta * Math.sqrt(Math.max(0, 1 - r * r))) / i0b;
        const v = sinc(2 * fc * u) * win;
        w[j + half] = v;
        sum += v;
      }
      for (let j = 0; j < w.length; j++) w[j] /= sum;
      this.table.push(w);
    }
  }
  get passthrough() { return this.up === this.down; }
  /** Input samples held for the filter (bounded by the filter length plus one block). */
  get heldSamples() { return this.buf.length; }
  push(x: Float32Array): Float32Array {
    if (this.passthrough) { this.nIn += x.length; this.nOut += x.length; return x.slice(); }
    const merged = new Float32Array(this.buf.length + x.length);
    merged.set(this.buf, 0);
    merged.set(x, this.buf.length);
    this.buf = merged;
    this.nIn += x.length;
    return this.produce(false);
  }
  /** Emit the remaining output (the end of the input is zero-padded, as on the server). */
  flush(): Float32Array {
    if (this.passthrough) return new Float32Array(0);
    const y = this.produce(true);
    this.buf = new Float32Array(0);
    return y;
  }
  private produce(final: boolean): Float32Array {
    const limit = Math.floor((this.nIn * this.up) / this.down);
    const out: number[] = [];
    const { half, up, down, buf } = this;
    for (;;) {
      const n = this.nOut;
      if (n >= limit) break;
      const num = n * down;
      const k = Math.floor(num / up);
      if (!final && k + half > this.nIn - 1) break;
      const p = num - k * up;
      const w = this.table[up <= MAX_EXACT_PHASES ? p : Math.round((p / up) * MAX_EXACT_PHASES)];
      const base = k - half - this.bufStart;
      let s = 0;
      const j0 = Math.max(0, -base);
      const j1 = Math.min(w.length, buf.length - base);
      for (let j = j0; j < j1; j++) s += w[j] * buf[base + j];
      out.push(s);
      this.nOut++;
    }
    const keepFrom = Math.floor((this.nOut * down) / up) - half;
    if (keepFrom > this.bufStart) {
      const drop = Math.min(keepFrom - this.bufStart, this.buf.length);
      this.buf = this.buf.slice(drop);
      this.bufStart += drop;
    }
    return Float32Array.from(out);
  }
}

/** One-shot resample of a whole buffer (kept for callers of the old API). Length floor(n * outRate / inRate). */
export function downsample(input: Float32Array, inRate: number, outRate = TARGET_RATE): Float32Array {
  const r = new StreamResampler(inRate, outRate);
  const a = r.push(input);
  const b = r.flush();
  const out = new Float32Array(a.length + b.length);
  out.set(a, 0);
  out.set(b, a.length);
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

export function rmsInt16(x: Int16Array): number {
  if (!x.length) return 0;
  let s = 0;
  for (let i = 0; i < x.length; i++) { const v = x[i] / 32768; s += v * v; }
  return Math.sqrt(s / x.length);
}

export type Chunk = { seq: number; offsetMs: number; pcm: ArrayBuffer };

/** Collects 16 kHz samples into fixed-size chunks. offsetMs is on the stream's wall-clock timeline; skip() adds time
 * that was not sent (silence) so the server's event times stay true. */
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
  flush(): Chunk[] { return this.fill > 0 ? [this.emit()] : []; }
  skip(ms: number) { this.timelineMs += Math.max(0, Math.round(ms)); }
  resyncTo(seq: number) { this.seq = Math.max(this.seq, seq); }
  get nextSeq() { return this.seq; }
  get pendingSamples() { return this.fill; }
  private emit(): Chunk {
    const data = this.buf.slice(0, this.fill);
    const c = { seq: this.seq++, offsetMs: this.timelineMs, pcm: data.buffer as ArrayBuffer };
    this.timelineMs += Math.round((this.fill * 1000) / TARGET_RATE);
    this.fill = 0;
    return c;
  }
}

// ── Voice activity gate ──

export type Segment = { startMs: number; pcm: Int16Array };
export type VadOptions = {
  frameMs?: number;       // analysis frame, default 20
  preRollMs?: number;     // audio kept from before speech onset, default 1500
  hangoverMs?: number;    // keep sending after speech ends, default 1000
  threshold?: number;     // RMS (0..1) above which a frame is speech, default 0.012
  adaptive?: boolean;     // raise threshold above 3x the measured noise floor, default true
};

/**
 * Rolling pre-roll ring + hangover. Input is 16 kHz PCM16 of any length; the gate keeps its own wall-clock sample
 * counter (silence advances it), so every emitted Segment carries the true start time. Silence outside
 * pre-roll/hangover is never emitted.
 */
export class VadGate {
  private frame: number;
  private preRollFrames: number;
  private hangFrames: number;
  private base: number;
  private adaptive: boolean;
  private pending = new Int16Array(0);
  private ring: { startSample: number; pcm: Int16Array }[] = [];
  private open = false;
  private hang = 0;
  private pos = 0; // samples consumed into frames
  private noise = 0;
  lastRms = 0;
  speaking = false;

  constructor(o: VadOptions = {}) {
    const frameMs = o.frameMs ?? 20;
    this.frame = Math.round((TARGET_RATE * frameMs) / 1000);
    this.preRollFrames = Math.max(0, Math.round((o.preRollMs ?? 1500) / frameMs));
    this.hangFrames = Math.max(0, Math.round((o.hangoverMs ?? 1000) / frameMs));
    this.base = o.threshold ?? 0.012;
    this.adaptive = o.adaptive ?? true;
  }

  get threshold() { return this.adaptive ? Math.max(this.base, this.noise * 3) : this.base; }
  get timelineMs() { return Math.round((this.pos * 1000) / TARGET_RATE); }

  push(samples: Int16Array): Segment[] {
    const joined = new Int16Array(this.pending.length + samples.length);
    joined.set(this.pending, 0);
    joined.set(samples, this.pending.length);
    const out: Segment[] = [];
    let cur: { startSample: number; parts: Int16Array[] } | null = null;
    const emit = (startSample: number, pcm: Int16Array) => {
      const endOfCur = cur ? cur.startSample + cur.parts.reduce((n, p) => n + p.length, 0) : -1;
      if (cur && startSample === endOfCur) cur.parts.push(pcm);
      else {
        if (cur) out.push(this.seg(cur));
        cur = { startSample, parts: [pcm] };
      }
    };
    let i = 0;
    while (joined.length - i >= this.frame) {
      const f = joined.slice(i, i + this.frame);
      i += this.frame;
      const startSample = this.pos;
      this.pos += this.frame;
      const rms = rmsInt16(f);
      this.lastRms = rms;
      const isSpeech = rms > this.threshold;
      if (!isSpeech) this.noise = this.noise === 0 ? rms : this.noise * 0.95 + rms * 0.05;
      if (isSpeech) {
        if (!this.open) {
          this.open = true;
          for (const r of this.ring) emit(r.startSample, r.pcm);
          this.ring = [];
        }
        this.hang = this.hangFrames;
        emit(startSample, f);
      } else if (this.open) {
        if (this.hang > 0) { this.hang--; emit(startSample, f); }
        else { this.open = false; this.pushRing(startSample, f); }
      } else {
        this.pushRing(startSample, f);
      }
      this.speaking = this.open && this.hang === this.hangFrames;
    }
    this.pending = joined.slice(i);
    if (cur) out.push(this.seg(cur));
    return out;
  }

  /** True while speech (or its hangover) is being passed through. */
  get isOpen() { return this.open; }

  private pushRing(startSample: number, pcm: Int16Array) {
    if (this.preRollFrames === 0) return;
    this.ring.push({ startSample, pcm });
    while (this.ring.length > this.preRollFrames) this.ring.shift();
  }

  private seg(c: { startSample: number; parts: Int16Array[] }): Segment {
    const n = c.parts.reduce((a, p) => a + p.length, 0);
    const pcm = new Int16Array(n);
    let o = 0;
    for (const p of c.parts) { pcm.set(p, o); o += p.length; }
    return { startMs: Math.round((c.startSample * 1000) / TARGET_RATE), pcm };
  }
}

/** Gate + chunker: feeds only speech (with pre-roll/hangover) into 500 ms chunks whose offsets follow the wall clock. */
export class GatedChunker {
  readonly gate: VadGate;
  readonly asm: ChunkAssembler;
  private tlMs = 0; // timeline position of the end of what the assembler has received
  constructor(vad: VadOptions = {}, chunkMs = 500) {
    this.gate = new VadGate(vad);
    this.asm = new ChunkAssembler(chunkMs);
  }
  push(pcm16k: Int16Array): Chunk[] {
    const out: Chunk[] = [];
    for (const s of this.gate.push(pcm16k)) {
      const gap = s.startMs - this.tlMs;
      if (gap > 1) { out.push(...this.asm.flush()); this.asm.skip(gap); this.tlMs = s.startMs; }
      out.push(...this.asm.push(s.pcm));
      this.tlMs += Math.round((s.pcm.length * 1000) / TARGET_RATE);
    }
    return out;
  }
  /** Flush a trailing partial chunk (call on stop). */
  flush(): Chunk[] { return this.asm.flush(); }
}

// ── Uploader ──

export type UploaderState = 'live' | 'reconnecting' | 'stopped';
export type SendFn = (c: Chunk, after: number) => Promise<LiveChunkResult>;
type ErrorLike = { status?: number; code?: string };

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
  get backlog() { return this.queue.length + (this.running ? 1 : 0); }
  get cursor() { return this.after; }
  setCursor(n: number) { this.after = Math.max(this.after, n); }
  enqueue(chunks: Chunk[]) {
    if (this.state === 'stopped') return;
    this.queue.push(...chunks);
    const max = this.opts.maxBacklog ?? 60;
    while (this.queue.length > max) { this.queue.shift(); this.dropped++; }
    void this.pump();
  }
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
          if (e.status === 409 || e.status === 403 || e.status === 404 || e.status === 401) { this.stop(e.code ?? `http_${e.status}`); return; }
          if (e.status === 422 || e.status === 413 || e.status === 415) {
            this.queue.shift(); this.dropped++; this.lastError = e.code ?? 'invalid_chunk'; continue;
          }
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

// ── Browser microphone (unit tested with stubbed browser APIs: tests/audio_lifecycle.test.ts) ──

const WORKLET = `class SundayCapture extends AudioWorkletProcessor {
  constructor() { super(); this.buf = new Float32Array(2048); this.n = 0; }
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (ch) {
      for (let i = 0; i < ch.length; i++) { this.buf[this.n++] = ch[i]; if (this.n === this.buf.length) { this.port.postMessage(this.buf.slice(0)); this.n = 0; } }
    }
    return true;
  }
}
registerProcessor('sunday-capture', SundayCapture);`;

export type MicHandle = { stop: () => void };
/** Why the microphone stopped on its own: the track ended (permission revoked, device unplugged, another app took it). */
export type MicEndReason = 'ended';
export type MicOptions = { onEnded?: (reason: MicEndReason) => void };

/** Open the microphone and deliver 16 kHz mono Float32 blocks. Never plays audio back (the graph ends in a muted gain).
 * stop() is idempotent and releases everything: tracks stopped, nodes disconnected, the worklet port closed, the
 * AudioContext closed; no block is delivered after stop(). If the track ends by itself (permission revoked mid-capture,
 * device removed) onEnded is called once and the handle cleans up the same way. */
export async function openMic(onBlock: (f16k: Float32Array) => void, opts: MicOptions = {}): Promise<MicHandle> {
  if (typeof navigator === 'undefined' || !navigator.mediaDevices?.getUserMedia) {
    throw Object.assign(new Error('This browser cannot capture audio here (a secure https or localhost page is required).'), { code: 'unsupported' });
  }
  const media = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
  let ctx: AudioContext | null = null;
  let closed = false;
  const nodes: AudioNode[] = [];
  let port: MessagePort | null = null;
  let proc: ScriptProcessorNode | null = null;
  const release = () => {
    if (closed) return;
    closed = true;
    media.getTracks().forEach((t) => { t.onended = null; t.stop(); });
    if (port) { port.onmessage = null; try { port.close(); } catch { /* already closed */ } }
    if (proc) proc.onaudioprocess = null;
    nodes.forEach((n) => { try { n.disconnect(); } catch { /* not connected */ } });
    if (ctx) void ctx.close().catch(() => {});
  };
  try {
    ctx = new AudioContext();
    const rs = new StreamResampler(ctx.sampleRate, TARGET_RATE);
    const src = ctx.createMediaStreamSource(media);
    const sink = ctx.createGain();
    sink.gain.value = 0;
    nodes.push(src, sink);
    const handle = (f: Float32Array) => {
      if (closed) return;
      const y = rs.push(f);
      if (y.length) onBlock(y);
    };
    if (ctx.audioWorklet) {
      const url = URL.createObjectURL(new Blob([WORKLET], { type: 'application/javascript' }));
      try { await ctx.audioWorklet.addModule(url); } finally { URL.revokeObjectURL(url); }
      const node = new AudioWorkletNode(ctx, 'sunday-capture');
      port = node.port;
      port.onmessage = (ev: MessageEvent<Float32Array>) => handle(ev.data);
      nodes.push(node);
      src.connect(node).connect(sink).connect(ctx.destination);
    } else {
      proc = ctx.createScriptProcessor(4096, 1, 1);
      proc.onaudioprocess = (ev) => handle(ev.inputBuffer.getChannelData(0).slice(0));
      nodes.push(proc);
      src.connect(proc).connect(sink).connect(ctx.destination);
    }
  } catch (e) {
    release();
    throw e;
  }
  for (const t of media.getAudioTracks()) {
    t.onended = () => { if (closed) return; release(); opts.onEnded?.('ended'); };
  }
  return { stop: release };
}

// ── Capture session (browser-independent; the React hook is a thin wrapper) ──

export type CaptureState = 'idle' | 'starting' | 'live' | 'stopping' | 'error';
export type CaptureView = {
  state: CaptureState; level: number; backlog: number; serverPending: number; reconnecting: boolean; error: string;
  /** chunks of speech that could not be delivered (backlog overflow during an outage, or unsent at stop) */
  lost: number;
};
export type CaptureDeps = {
  start: () => Promise<{ stream_id: string; provider: { ready: boolean } }>;
  send: (sid: string, c: Chunk, after: number) => Promise<LiveChunkResult>;
  events: (sid: string, after: number) => Promise<{ events: LiveEvent[]; pending_jobs?: number }>;
  stop: (sid: string) => Promise<unknown>;
  /** best-effort stop that survives page unload (fetch keepalive); used by dispose() */
  stopOnUnload?: (sid: string) => void;
  openMic: (onBlock: (f16k: Float32Array) => void, opts: MicOptions) => Promise<MicHandle>;
  every?: (fn: () => void, ms: number) => () => void;
  uploaderOpts?: ConstructorParameters<typeof Uploader>[3];
  drainMs?: number;
};

export function micErrorText(e: unknown): string {
  const name = (e as { name?: string })?.name;
  return name === 'NotAllowedError' || name === 'SecurityError'
    ? 'Microphone permission was denied, so nothing is being heard. You can still use the scripted input below.'
    : name === 'NotFoundError' ? 'No microphone was found. You can still use the scripted input below.'
    : name === 'NotReadableError' ? 'The microphone is in use by another application.'
    : name === 'NotSupportedError' || name === 'AbortError'
      ? 'The browser could not open the microphone (no permission prompt or device available). You can still use the scripted input below.'
    : e instanceof Error ? e.message : 'Microphone unavailable.';
}

const defaultEvery = (fn: () => void, ms: number) => { const t = setInterval(fn, ms); return () => clearInterval(t); };

/**
 * One live capture: server stream + microphone + VAD-gated chunker + ordered uploader + event polling.
 * Every await re-checks that this attempt is still current, so stop()/dispose() during start() never leaves a microphone,
 * a timer or a server stream behind. Nothing is ever played back and no audio is kept after it is sent.
 */
export class LiveCaptureSession {
  view: CaptureView = { state: 'idle', level: 0, backlog: 0, serverPending: 0, reconnecting: false, error: '', lost: 0 };
  private gen = 0;
  private mic: MicHandle | null = null;
  private up: Uploader | null = null;
  private gc: GatedChunker | null = null;
  private sid: string | null = null;
  private cancelPoll: (() => void) | null = null;
  private cursor = 0;
  private smooth = 0;
  constructor(private deps: CaptureDeps, private onEvents: (evs: LiveEvent[]) => void,
              private onChange: (v: CaptureView) => void = () => {}) {}

  get streamId() { return this.sid; }
  get micOpen() { return this.mic !== null; }
  get polling() { return this.cancelPoll !== null; }

  private set(p: Partial<CaptureView>) { this.view = { ...this.view, ...p }; this.onChange(this.view); }
  private deliver = (evs: LiveEvent[]) => {
    const fresh = evs.filter((e) => e.id > this.cursor);
    if (!fresh.length) return;
    this.cursor = Math.max(this.cursor, ...fresh.map((e) => e.id));
    this.onEvents(fresh);
  };
  private releaseLocal() {
    this.cancelPoll?.(); this.cancelPoll = null;
    this.mic?.stop(); this.mic = null;
  }

  async start(): Promise<void> {
    if (this.view.state === 'live' || this.view.state === 'starting' || this.view.state === 'stopping') return;
    const gen = ++this.gen;
    this.cursor = 0; this.smooth = 0;
    this.set({ state: 'starting', error: '', lost: 0, level: 0, backlog: 0, serverPending: 0, reconnecting: false });
    let sid: string;
    try {
      const s = await this.deps.start();
      if (!s.provider.ready) throw new Error('Live transcription is not available on this server.');
      sid = s.stream_id;
    } catch (e) {
      if (gen === this.gen) this.set({ state: 'error', error: e instanceof Error && e.message ? e.message : 'Could not start live capture.' });
      return;
    }
    if (gen !== this.gen) { void this.deps.stop(sid).catch(() => {}); return; }
    this.sid = sid;
    const gc = new GatedChunker();
    const u = new Uploader((c, after) => this.deps.send(sid, c, after), this.deliver, (st, detail) => {
      if (gen !== this.gen) return;
      this.set({ reconnecting: st === 'reconnecting' });
      if (st === 'stopped' && detail && detail !== 'stopped') {
        this.releaseLocal();
        this.set({ state: 'error', error: `Capture stopped: ${detail}`, level: 0 });
      }
    }, this.deps.uploaderOpts);
    this.gc = gc; this.up = u;
    let mic: MicHandle;
    try {
      mic = await this.deps.openMic((block) => {
        if (gen !== this.gen || u.state === 'stopped') return;
        const pcm = floatToPcm16(block);
        this.smooth = this.smooth * 0.7 + Math.min(1, rmsInt16(pcm) * 6) * 0.3;
        const chunks = gc.push(pcm);
        if (chunks.length) u.enqueue(chunks);
        this.set({ level: this.smooth, backlog: u.backlog, lost: u.dropped });
      }, { onEnded: () => { if (gen === this.gen) void this.micLost(); } });
    } catch (e) {
      if (gen === this.gen) {
        u.stop('stopped');
        this.up = null; this.gc = null; this.sid = null;
        this.set({ state: 'error', error: micErrorText(e) });
      }
      await this.deps.stop(sid).catch(() => {});
      return;
    }
    if (gen !== this.gen) { mic.stop(); return; } // stopped or unmounted while the permission prompt was open
    this.mic = mic;
    this.cancelPoll = (this.deps.every ?? defaultEvery)(() => {
      this.deps.events(sid, this.cursor).then((r) => {
        if (gen !== this.gen) return;
        this.set({ serverPending: r.pending_jobs ?? 0 });
        this.deliver(r.events);
      }).catch(() => {});
      this.set({ backlog: u.backlog });
    }, 1500);
    this.set({ state: 'live' });
  }

  /** The microphone ended by itself (permission revoked, device unplugged): send what was heard, stop the stream. */
  private async micLost() {
    const gen = ++this.gen;
    this.mic = null;
    this.set({ state: 'stopping' });
    await this.finish();
    if (gen !== this.gen) return;
    this.set({ state: 'error', error: 'Microphone access was lost (permission revoked or device disconnected), so capture stopped. '
      + 'Speech heard before that is still transcribed.' + this.lostText() });
  }

  private lostText() {
    const n = this.view.lost;
    return n ? ` ${n} chunk${n === 1 ? '' : 's'} (about ${(n * 0.5).toFixed(1)} s) of speech could not be sent and ${n === 1 ? 'was' : 'were'} not transcribed.` : '';
  }

  /** Flush, drain (bounded), stop the uploader and the server stream. */
  private async finish() {
    const u = this.up, gc = this.gc, sid = this.sid;
    this.releaseLocal();
    this.set({ level: 0 });
    if (!u || !gc || !sid) return;
    if (u.state !== 'stopped') {
      u.enqueue(gc.flush());
      const drained = await u.drain(this.deps.drainMs ?? 8000);
      const unsent = drained ? 0 : u.backlog;
      u.stop('stopped');
      this.set({ lost: u.dropped + unsent, reconnecting: false });
    }
    try {
      await this.deps.stop(sid);
      const r = await this.deps.events(sid, this.cursor).catch(() => null);
      if (r) this.deliver(r.events);
    } catch { /* already stopped server-side */ }
    this.up = null; this.gc = null; this.sid = null;
    this.set({ backlog: 0, serverPending: 0 });
  }

  async stop(): Promise<void> {
    const s = this.view.state;
    if (s === 'idle' || s === 'stopping') { this.releaseLocal(); return; }
    const gen = ++this.gen; // invalidates an in-flight start()
    if (s === 'error' && !this.up) { this.releaseLocal(); return; }
    this.set({ state: 'stopping' });
    await this.finish();
    if (gen !== this.gen) return;
    const lost = this.lostText();
    this.set(lost ? { state: 'error', error: `Capture stopped.${lost}` } : { state: 'idle' });
  }

  /** Synchronous teardown for unmount / page unload: the microphone and timers are released at once and the server
   * stream is asked to stop with a keepalive request. Audio not yet sent is lost (and was never stored). */
  dispose() {
    this.gen++;
    this.releaseLocal();
    const sid = this.sid;
    if (this.up) this.up.stop('stopped');
    this.up = null; this.gc = null; this.sid = null;
    if (sid) {
      if (this.deps.stopOnUnload) this.deps.stopOnUnload(sid);
      else void this.deps.stop(sid).catch(() => {});
    }
    this.view = { ...this.view, state: 'idle', level: 0, backlog: 0, serverPending: 0, reconnecting: false };
  }

  clearError() { if (this.view.state === 'error') this.set({ state: 'idle', error: '' }); else this.set({ error: '' }); }
}

export function concatInt16(parts: Int16Array[]): Int16Array {
  const out = new Int16Array(parts.reduce((n, p) => n + p.length, 0));
  let o = 0;
  for (const p of parts) { out.set(p, o); o += p.length; }
  return out;
}

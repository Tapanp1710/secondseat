// Client audio for Sunday: 16 kHz mono PCM16, wall-clock chunking, ordered uploader (ported from SecondSeat liveAudio.ts)
// plus a voice-activity gate so silence is never uploaded. Pure logic is separated from browser APIs for unit tests.
import type { LiveChunkResult, LiveEvent } from './api';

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

// ── Browser microphone (not unit tested) ──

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

/** Open the microphone and deliver 16 kHz mono Float32 blocks. Never plays audio back. */
export async function openMic(onBlock: (f16k: Float32Array) => void): Promise<MicHandle> {
  if (typeof navigator === 'undefined' || !navigator.mediaDevices?.getUserMedia) {
    throw Object.assign(new Error('This browser cannot capture audio here (a secure https or localhost page is required).'), { code: 'unsupported' });
  }
  const media = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
  const ctx = new AudioContext();
  try {
    const src = ctx.createMediaStreamSource(media);
    const sink = ctx.createGain();
    sink.gain.value = 0;
    const handle = (f: Float32Array) => onBlock(downsample(f, ctx.sampleRate, TARGET_RATE));
    if (ctx.audioWorklet) {
      const url = URL.createObjectURL(new Blob([WORKLET], { type: 'application/javascript' }));
      await ctx.audioWorklet.addModule(url);
      URL.revokeObjectURL(url);
      const node = new AudioWorkletNode(ctx, 'sunday-capture');
      node.port.onmessage = (ev: MessageEvent<Float32Array>) => handle(ev.data);
      src.connect(node).connect(sink).connect(ctx.destination);
    } else {
      const node = ctx.createScriptProcessor(4096, 1, 1);
      node.onaudioprocess = (ev) => handle(ev.inputBuffer.getChannelData(0).slice(0));
      src.connect(node).connect(sink).connect(ctx.destination);
    }
  } catch (e) {
    media.getTracks().forEach((t) => t.stop());
    void ctx.close();
    throw e;
  }
  return {
    stop: () => {
      media.getTracks().forEach((t) => t.stop());
      void ctx.close().catch(() => {});
    },
  };
}

export function concatInt16(parts: Int16Array[]): Int16Array {
  const out = new Int16Array(parts.reduce((n, p) => n + p.length, 0));
  let o = 0;
  for (const p of parts) { out.set(p, o); o += p.length; }
  return out;
}

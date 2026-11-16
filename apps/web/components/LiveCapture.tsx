'use client';
// Live meeting capture: the organiser explicitly picks an audio source (their microphone, or one browser tab they choose
// in the browser's own picker), confirms consent, and starts capture. Audio is resampled to 16 kHz PCM16 in the browser,
// sent in ordered 500 ms chunks over the normal same-origin API, transcribed on the server, and fed into the meeting
// pipeline. Nothing here can capture system audio or other apps: browsers do not allow it without a user choice.
import { useCallback, useEffect, useRef, useState } from 'react';
import { Mic, Monitor, Pause, Play, Square } from 'lucide-react';
import { api } from '@/lib/api';
import type { LiveCapabilities, LiveEvent, LiveSourceKind, LiveSpeakerPolicy, MeetingInsight, MeetingSession } from '@/lib/api';
import {
  ChunkAssembler, downsample, epistemicLabel, floatToPcm16, isDevelopmentOrigin, LIVE_CONSENT_TEXT, LIVE_RETENTION_NOTE, liveStartBlocker,
  liveStateLabel, originLabel, stopReasonText, surfaceLabel, TAB_AUDIO_NOTE, TARGET_RATE, Uploader, type LiveUiState,
} from '@/lib/liveAudio';
import { insightKindLabel, meetingActionError, speakerName, transcriptWindow } from '@/lib/meetings';
import { Badge, Empty } from './ui';

type Line = { segment: number; text: string; final: boolean; speaker?: string; attribution?: string; startMs: number; origin?: string;
  confidence?: number | null; utteranceId?: number };

const WORKLET = `class SSCapture extends AudioWorkletProcessor {
  constructor() { super(); this.buf = new Float32Array(4096); this.n = 0; }
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (ch) {
      for (let i = 0; i < ch.length; i++) { this.buf[this.n++] = ch[i]; if (this.n === this.buf.length) { this.port.postMessage(this.buf.slice(0)); this.n = 0; } }
    }
    return true;
  }
}
registerProcessor('ss-capture', SSCapture);`;

function tabAudioSupported() {
  return typeof navigator !== 'undefined' && !!navigator.mediaDevices && typeof navigator.mediaDevices.getDisplayMedia === 'function';
}

async function openSource(kind: LiveSourceKind): Promise<MediaStream> {
  if (!navigator.mediaDevices) throw Object.assign(new Error('This browser cannot capture audio here (a secure https page is required).'), { code: 'unsupported' });
  if (kind === 'microphone') {
    return navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
  }
  // Chrome requires video to be requested to offer tab audio; the video track is stopped immediately and never used.
  const s = await navigator.mediaDevices.getDisplayMedia({ video: true, audio: true });
  s.getVideoTracks().forEach((t) => t.stop());
  if (s.getAudioTracks().length === 0) {
    s.getTracks().forEach((t) => t.stop());
    throw Object.assign(new Error('No tab audio was shared. Pick a browser tab and tick “Share tab audio”.'), { code: 'no_tab_audio' });
  }
  return s;
}

function mediaError(e: unknown): string {
  const n = (e as { name?: string; code?: string; message?: string }) ?? {};
  if (n.code === 'no_tab_audio' || n.code === 'unsupported') return n.message ?? 'Capture is not available.';
  if (n.name === 'NotAllowedError') return 'Permission was denied, so nothing is captured. You can still type the transcript.';
  if (n.name === 'NotFoundError') return 'No microphone was found.';
  if (n.name === 'NotReadableError') return 'The microphone is in use by another application.';
  return meetingActionError(e, 'Could not start capture.');
}

export function LiveCapture({ s, onActivity }: { s: MeetingSession; onActivity: () => void }) {
  const [caps, setCaps] = useState<LiveCapabilities | null>(null);
  const [capsErr, setCapsErr] = useState<string | null>(null);
  const [source, setSource] = useState<LiveSourceKind>('microphone');
  const [policy, setPolicy] = useState<LiveSpeakerPolicy>('unknown');
  const [consent, setConsent] = useState(false);
  const [ui, setUi] = useState<LiveUiState>('idle');
  const [detail, setDetail] = useState<string>('');
  const [lines, setLines] = useState<Line[]>([]);
  const [alerts, setAlerts] = useState<MeetingInsight[]>([]);
  const [history, setHistory] = useState<MeetingInsight[]>([]);
  const [notices, setNotices] = useState<string[]>([]);
  const [level, setLevel] = useState(0);
  const [stats, setStats] = useState({ sent: 0, backlog: 0, dropped: 0, retries: 0, latency: null as number | null });
  const [streamSource, setStreamSource] = useState<LiveSourceKind | null>(null);

  const streamRef = useRef<string | null>(null);
  const mediaRef = useRef<MediaStream | null>(null);
  const ctxRef = useRef<AudioContext | null>(null);
  const asmRef = useRef<ChunkAssembler | null>(null);
  const upRef = useRef<Uploader | null>(null);
  const seenRef = useRef<Set<number>>(new Set());
  const cursorRef = useRef(0);
  const pausedAtRef = useRef<number | null>(null);
  const gateRef = useRef(false);  // samples are sent only while open; closed before a pause request leaves the browser
  const uiRef = useRef<LiveUiState>('idle');
  const pollingRef = useRef(false);
  const activityTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const setState = useCallback((v: LiveUiState, d = '') => { uiRef.current = v; setUi(v); setDetail(d); }, []);

  useEffect(() => {
    api.liveCapabilities().then(setCaps).catch((e) => setCapsErr(meetingActionError(e, 'Could not check live transcription.')));
  }, []);
  useEffect(() => { if (source === 'tab_audio') setPolicy('unknown'); }, [source]);

  const bump = useCallback(() => {  // refresh the meeting's transcript, insights and captures, at most every 1.5 s
    if (activityTimer.current) return;
    activityTimer.current = setTimeout(() => { activityTimer.current = null; onActivity(); }, 1500);
  }, [onActivity]);

  const handle = useCallback((evs: LiveEvent[]) => {
    let changed = false;
    for (const e of evs) {
      if (seenRef.current.has(e.id)) continue;
      seenRef.current.add(e.id);
      cursorRef.current = Math.max(cursorRef.current, e.id);
      if (e.type === 'partial') {
        setLines((ls) => [...ls.filter((l) => !(l.segment === e.segment && !l.final)), { segment: e.segment, text: e.text, final: false, startMs: e.start_ms, origin: e.origin }]
          .sort((a, b) => a.startMs - b.startMs));
      } else if (e.type === 'final') {
        setLines((ls) => [...ls.filter((l) => l.segment !== e.segment), {
          segment: e.segment, text: e.text, final: true, speaker: e.speaker, attribution: e.attribution_source, startMs: e.start_ms, origin: e.origin,
          confidence: e.stt_confidence, utteranceId: e.utterance_id,
        }].sort((a, b) => a.startMs - b.startMs));
        changed = true;
      } else if (e.type === 'no_speech') {
        setLines((ls) => ls.filter((l) => !(l.segment === e.segment && !l.final)));
      } else if (e.type === 'insight') {
        setHistory((h) => [...h, e.insight]);
        if (e.insight.surface === 'private_alert' || e.insight.surface === 'room') setAlerts((a) => [e.insight, ...a].slice(0, 20));
        changed = true;
      } else if (e.type === 'capture') {
        changed = true;
      } else if (e.type === 'gap') {
        setNotices((n) => [`${e.missing} audio chunk${e.missing === 1 ? ' was' : 's were'} lost in transit; that audio was not transcribed.`, ...n].slice(0, 5));
      } else if (e.type === 'error') {
        setNotices((n) => [e.message, ...n].slice(0, 5));
      } else if (e.type === 'state' && e.state === 'stopped' && e.reason && e.reason !== 'organiser') {
        setState('stopped', stopReasonText(e.reason));
      } else if (e.type === 'state' && e.state === 'paused' && e.reason === 'idle') {
        setState('paused', stopReasonText('idle_timeout'));
      }
    }
    if (changed) bump();
  }, [bump, setState]);

  const teardownAudio = useCallback(() => {
    mediaRef.current?.getTracks().forEach((t) => t.stop());
    mediaRef.current = null;
    void ctxRef.current?.close().catch(() => {});
    ctxRef.current = null;
    setLevel(0);
  }, []);

  useEffect(() => () => {  // leaving the page stops capture
    teardownAudio();
    const sid = streamRef.current;
    if (sid && uiRef.current !== 'stopped') void api.liveControl(s.id, sid, 'stop').catch(() => {});
  }, [s.id, teardownAudio]);

  useEffect(() => {  // closing or navigating away from the tab: tell the server to stop (best effort; it also expires idle streams)
    const onHide = () => {
      const sid = streamRef.current;
      if (!sid || uiRef.current === 'stopped' || typeof navigator.sendBeacon !== 'function') return;
      navigator.sendBeacon(`/api/meetings/${encodeURIComponent(s.id)}/live/streams/${encodeURIComponent(sid)}/stop`);
    };
    window.addEventListener('pagehide', onHide);
    return () => window.removeEventListener('pagehide', onHide);
  }, [s.id]);

  const poll = useCallback(async () => {
    if (pollingRef.current) return;
    pollingRef.current = true;
    try {
      let idleAfterStop = 0;
      while (streamRef.current) {
        try {
          const r = await api.liveEvents(s.id, streamRef.current, cursorRef.current, 2000);
          handle(r.events);
          setStats((x) => ({ ...x, latency: r.latency_ms.p50 }));
          if (uiRef.current === 'reconnecting' && upRef.current?.state === 'live') setState('live');
          if (r.state === 'stopped') {
            if (r.pending_jobs === 0 && ++idleAfterStop >= 1) {
              if (uiRef.current === 'stopping') setState('stopped', stopReasonText(r.stop_reason));
              bump();
              break;
            }
          }
        } catch (e) {
          const st = (e as { status?: number; code?: string }) ?? {};
          if (st.status === 409 || st.status === 404) { setState('error', stopReasonText(st.code ?? 'not_found')); teardownAudio(); break; }
          if (uiRef.current === 'live') setState('reconnecting', 'Retrying…');
          await new Promise((r) => setTimeout(r, 1500));
        }
      }
    } finally { pollingRef.current = false; }
  }, [s.id, handle, bump, setState, teardownAudio]);

  function makeUploader(sid: string): Uploader {
    const up = new Uploader((c, after) => api.liveChunk(s.id, sid, c.seq, c.offsetMs, c.pcm, after), handle, (state, d) => {
      if (state === 'reconnecting') setState('reconnecting', 'Connection lost: audio is buffered and will be resent.');
      else if (state === 'live' && uiRef.current === 'reconnecting') setState('live');
      // a chunk that raced a pause gets 409 stream_paused: not a failure; resume() builds a fresh uploader
      else if (state === 'stopped' && d && d !== 'stopped' && d !== 'stream_paused' && uiRef.current !== 'stopping' && uiRef.current !== 'paused') {
        gateRef.current = false;
        setState('stopped', stopReasonText(d));
        teardownAudio();
      }
    });
    upRef.current = up;
    return up;
  }

  async function start() {
    if (!caps) return;
    setNotices([]); setLines([]); setAlerts([]); setHistory([]); seenRef.current = new Set(); cursorRef.current = 0;
    setState('requesting');
    let media: MediaStream;
    try { media = await openSource(source); }
    catch (e) { setState('error', mediaError(e)); return; }
    mediaRef.current = media;
    setState('connecting');
    let sid: string;
    try {
      const st = await api.liveStart(s.id, { source_kind: source, speaker_policy: policy, capture_consent: consent });
      sid = st.stream_id;
    } catch (e) { teardownAudio(); setState('error', meetingActionError(e, 'Could not start capture.')); return; }
    streamRef.current = sid;
    setStreamSource(source);
    const asm = new ChunkAssembler(caps.chunk_ms);
    asmRef.current = asm;
    makeUploader(sid);
    try {
      const ctx = new AudioContext();
      ctxRef.current = ctx;
      const src = ctx.createMediaStreamSource(media);
      const sink = ctx.createGain();
      sink.gain.value = 0;  // never played back
      const onSamples = (f: Float32Array) => {
        if (!gateRef.current) return;
        let sum = 0;
        for (let i = 0; i < f.length; i++) sum += f[i] * f[i];
        setLevel(Math.min(1, Math.sqrt(sum / Math.max(1, f.length)) * 6));
        const chunks = asm.push(floatToPcm16(downsample(f, ctx.sampleRate, TARGET_RATE)));
        const up = upRef.current;  // always the current uploader (resume may replace it)
        if (chunks.length && up) {
          up.enqueue(chunks);
          setStats((x) => ({ ...x, sent: up.sent, backlog: up.backlog, dropped: up.dropped, retries: up.retries }));
        }
      };
      if (ctx.audioWorklet) {
        const url = URL.createObjectURL(new Blob([WORKLET], { type: 'application/javascript' }));
        await ctx.audioWorklet.addModule(url);
        URL.revokeObjectURL(url);
        const node = new AudioWorkletNode(ctx, 'ss-capture');
        node.port.onmessage = (ev: MessageEvent<Float32Array>) => onSamples(ev.data);
        src.connect(node).connect(sink).connect(ctx.destination);
      } else {
        const node = ctx.createScriptProcessor(4096, 1, 1);
        node.onaudioprocess = (ev) => onSamples(ev.inputBuffer.getChannelData(0).slice(0));
        src.connect(node).connect(sink).connect(ctx.destination);
      }
      media.getAudioTracks()[0]?.addEventListener('ended', () => { if (uiRef.current === 'live' || uiRef.current === 'paused') void stop('The shared audio source ended.'); });
    } catch (e) {
      await api.liveControl(s.id, sid, 'stop').catch(() => {});
      teardownAudio();
      setState('error', meetingActionError(e, 'The browser could not process audio.'));
      return;
    }
    gateRef.current = true;
    setState('live');
    void poll();
  }

  async function pause() {
    const sid = streamRef.current;
    if (!sid) return;
    gateRef.current = false;  // nothing more is sent from here on
    mediaRef.current?.getAudioTracks().forEach((t) => { t.enabled = false; });
    upRef.current?.enqueue(asmRef.current?.flush() ?? []);
    await upRef.current?.drain(5000);
    pausedAtRef.current = Date.now();
    try { await api.liveControl(s.id, sid, 'pause'); setState('paused'); }
    catch (e) { setState('error', meetingActionError(e, 'Could not pause.')); }
  }

  async function resume() {
    const sid = streamRef.current;
    if (!sid) return;
    try {
      await api.liveControl(s.id, sid, 'resume');
      if (pausedAtRef.current) asmRef.current?.skip(Date.now() - pausedAtRef.current);
      pausedAtRef.current = null;
      mediaRef.current?.getAudioTracks().forEach((t) => { t.enabled = true; });
      if (!upRef.current || upRef.current.state === 'stopped') {  // a racing chunk saw 'paused': continue at the server's position
        const st = await api.liveEvents(s.id, sid, cursorRef.current);
        asmRef.current?.resyncTo(st.expected_seq);
        makeUploader(sid);
      }
      gateRef.current = true;
      setState('live');
    } catch (e) { setState('error', meetingActionError(e, 'Could not resume.')); }
  }

  async function stop(reason?: string) {
    const sid = streamRef.current;
    if (!sid) return;
    setState('stopping');
    gateRef.current = false;
    upRef.current?.enqueue(asmRef.current?.flush() ?? []);
    await upRef.current?.drain(8000);
    teardownAudio();
    try { await api.liveControl(s.id, sid, 'stop'); } catch { /* the server may already have stopped it */ }
    if (reason) setNotices((n) => [reason, ...n]);
    void poll();
  }

  const provider = caps?.server_transcription;
  const capturing = ui === 'live' || ui === 'reconnecting' || ui === 'paused' || ui === 'stopping' || ui === 'connecting';
  const blocker = liveStartBlocker({ providerReady: !!provider?.ready, consent, source, policy, mode: s.mode, status: s.status, tabSupported: tabAudioSupported() });
  const st = liveStateLabel(ui);
  const dev = provider?.kind === 'development';

  return (
    <div className="space-y-3 text-sm" data-testid="live-capture">
      {capsErr && <p role="alert" className="text-red-700">{capsErr}</p>}
      {provider && !provider.ready && (
        <p className="rounded-md border border-slate-200 bg-slate-50 p-2 text-slate-700" data-testid="live-unavailable">
          Live transcription is not available on this server{provider.detail ? ` (${provider.detail})` : ''}. Nothing is captured. You can still type or import a transcript.
        </p>
      )}
      {dev && (
        <p className="rounded-md border border-amber-300 bg-amber-50 p-2 font-medium text-amber-900" data-testid="dev-provider-banner">
          Development transcription adapter: words shown are taken from a fixed script, NOT recognised from your audio. For testing only.
        </p>
      )}

      {!capturing && (
        <fieldset className="space-y-2" disabled={!provider?.ready}>
          <legend className="label">Audio source</legend>
          <div className="flex flex-wrap gap-3">
            <label className="inline-flex items-center gap-2"><input type="radio" name="live-source" checked={source === 'microphone'} onChange={() => setSource('microphone')} />
              <Mic className="h-4 w-4" aria-hidden /> My microphone</label>
            <label className={`inline-flex items-center gap-2 ${tabAudioSupported() ? '' : 'opacity-50'}`}>
              <input type="radio" name="live-source" checked={source === 'tab_audio'} onChange={() => setSource('tab_audio')} disabled={!tabAudioSupported()} />
              <Monitor className="h-4 w-4" aria-hidden /> A browser tab’s audio</label>
          </div>
          {source === 'microphone' ? (
            <div className="flex flex-col gap-1">
              <label className="inline-flex items-start gap-2"><input type="radio" name="live-policy" className="mt-1" checked={policy === 'unknown'} onChange={() => setPolicy('unknown')} />
                <span>Shared room microphone: speakers stay <b>unknown</b> until I say who spoke</span></label>
              <label className="inline-flex items-start gap-2"><input type="radio" name="live-policy" className="mt-1" checked={policy === 'organiser_only'} onChange={() => setPolicy('organiser_only')} />
                <span>Only I can be heard (headset): attribute to me</span></label>
            </div>
          ) : <p className="text-xs text-slate-600" data-testid="tab-audio-note">{TAB_AUDIO_NOTE}</p>}
          <label className="inline-flex items-start gap-2">
            <input type="checkbox" className="mt-1" checked={consent} onChange={(e) => setConsent(e.target.checked)} data-testid="live-consent" />
            <span>{LIVE_CONSENT_TEXT}</span>
          </label>
          <p className="text-xs text-slate-500">{LIVE_RETENTION_NOTE}</p>
          <div className="flex flex-wrap items-center gap-2">
            <button type="button" className="btn-primary" disabled={!!blocker} onClick={() => void start()} data-testid="live-start">Start live capture</button>
            {blocker && <span className="text-xs text-slate-500" data-testid="live-blocker">{blocker}</span>}
          </div>
        </fieldset>
      )}

      <div className="flex flex-wrap items-center gap-2" data-testid="live-status" data-state={ui}>
        {(ui === 'live' || ui === 'reconnecting') && <span className="inline-block h-2.5 w-2.5 animate-pulse rounded-full bg-red-600" aria-hidden />}
        <Badge tone={st.tone}>{st.label}{streamSource && capturing ? ` · ${streamSource === 'microphone' ? 'microphone' : 'tab audio'}` : ''}</Badge>
        {(ui === 'live' || ui === 'reconnecting') && (
          <span className="inline-flex h-2 w-24 overflow-hidden rounded bg-slate-200" aria-label="Input level" data-testid="live-level">
            <span className="bg-emerald-500" style={{ width: `${Math.round(level * 100)}%` }} />
          </span>
        )}
        {capturing && (
          <span className="text-xs text-slate-500" data-testid="live-stats">
            chunks sent {stats.sent}{stats.backlog ? ` · waiting ${stats.backlog}` : ''}{stats.dropped ? ` · dropped ${stats.dropped}` : ''}
            {stats.latency !== null ? ` · transcription p50 ${stats.latency} ms` : ''}
          </span>
        )}
      </div>
      {detail && <p role="status" className="break-words text-slate-700" data-testid="live-detail">{detail}</p>}

      {capturing && ui !== 'stopping' && (
        <div className="flex flex-wrap gap-2">
          {ui === 'paused'
            ? <button type="button" className="btn-secondary" onClick={() => void resume()} data-testid="live-resume"><Play className="h-4 w-4" aria-hidden /> Resume</button>
            : <button type="button" className="btn-secondary" onClick={() => void pause()} disabled={ui === 'connecting'} data-testid="live-pause"><Pause className="h-4 w-4" aria-hidden /> Pause</button>}
          <button type="button" className="btn-secondary" onClick={() => void stop()} disabled={ui === 'connecting'} data-testid="live-stop"><Square className="h-4 w-4" aria-hidden /> Stop</button>
        </div>
      )}

      {notices.length > 0 && (
        <ul className="space-y-1" data-testid="live-notices">{notices.map((n, i) => <li key={i} className="break-words text-xs text-amber-800">{n}</li>)}</ul>
      )}

      {(lines.length > 0 || capturing) && (
        <div>
          <p className="label">Live transcript</p>
          {lines.length === 0 ? <Empty>Listening…</Empty> : (
            <ol className="space-y-1" data-testid="live-transcript">
              {transcriptWindow(lines).hidden > 0 && (
                <li className="text-xs text-slate-500">{transcriptWindow(lines).hidden} earlier lines are in the full transcript below.</li>
              )}
              {transcriptWindow(lines).visible.map((l) => {
                const o = originLabel(l.origin);
                return (
                  <li key={`${l.segment}-${l.final}`} className="min-w-0" data-testid={l.final ? 'live-final' : 'live-partial'}>
                    <span className="mr-2 text-xs font-semibold text-slate-700">{l.final ? speakerName(l.speaker) : '…'}</span>
                    <span className={`break-words ${l.final ? 'text-slate-900' : 'italic text-slate-500'}`}>{l.text}</span>
                    {l.final && isDevelopmentOrigin(l.origin) && <span className="ml-2" title={o.title}><Badge tone={o.tone}>{o.label}</Badge></span>}
                    {l.final && l.confidence !== undefined && l.confidence !== null && <span className="ml-2 text-[11px] text-slate-400">STT {Math.round(l.confidence * 100)}%</span>}
                  </li>
                );
              })}
            </ol>
          )}
        </div>
      )}

      {alerts.length > 0 && (
        <div data-testid="live-alerts">
          <p className="label">Private alerts</p>
          <ul className="space-y-2">
            {alerts.map((i) => {
              const k = insightKindLabel(i.kind);
              const ep = epistemicLabel(i.epistemic_status, i.basis);
              return (
                <li key={i.id} className="rounded-md border border-slate-200 p-2" data-testid="live-alert" data-kind={i.kind} data-surface={i.surface ?? ''}>
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone={k.tone}>{k.label}</Badge><Badge tone={ep.tone}>{ep.label}</Badge>
                    <span className="text-xs text-slate-500">{surfaceLabel(i.surface)}</span>
                    {isDevelopmentOrigin(i.transcript_origin) && <Badge tone="amber">From a development transcript</Badge>}
                  </div>
                  <p className="mt-1 break-words font-medium text-slate-900">{i.title}</p>
                  <p className="break-words text-slate-700">{i.detail}</p>
                  {i.suggested_action && <p className="mt-1 break-words text-indigo-800">Suggested: {i.suggested_action}</p>}
                </li>
              );
            })}
          </ul>
        </div>
      )}

      {history.length > 0 && (
        <details data-testid="live-history">
          <summary className="cursor-pointer text-xs text-slate-600">Intervention history this capture ({history.length})</summary>
          <ul className="mt-1 space-y-1">
            {history.map((i) => (
              <li key={i.id} className="break-words text-xs text-slate-600">
                <b>{insightKindLabel(i.kind).label}</b> · {surfaceLabel(i.surface)} · {epistemicLabel(i.epistemic_status, i.basis).label} — {i.title}
                {i.policy_rule ? <span className="text-slate-400"> ({i.policy_rule})</span> : null}
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

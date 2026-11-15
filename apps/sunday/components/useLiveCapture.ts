'use client';
import { useCallback, useEffect, useRef, useState } from 'react';
import { api, errorText, type LiveEvent } from '@/lib/api';
import { GatedChunker, Uploader, floatToPcm16, openMic, rmsInt16, type MicHandle } from '@/lib/audio';

export type CaptureState = 'idle' | 'starting' | 'live' | 'stopping' | 'error';

/** Live microphone capture for one conversation. Only speech (plus pre-roll/hangover) is uploaded. */
export function useLiveCapture(biz: string, cid: string | null, onEvents: (evs: LiveEvent[]) => void) {
  const [state, setState] = useState<CaptureState>('idle');
  const [level, setLevel] = useState(0);
  const [backlog, setBacklog] = useState(0);
  const [serverPending, setServerPending] = useState(0);
  const [reconnecting, setReconnecting] = useState(false);
  const [error, setError] = useState('');
  const mic = useRef<MicHandle | null>(null);
  const up = useRef<Uploader | null>(null);
  const chunker = useRef<GatedChunker | null>(null);
  const sid = useRef<string | null>(null);
  const cursor = useRef(0);
  const poll = useRef<ReturnType<typeof setInterval> | null>(null);
  const smooth = useRef(0);
  const cb = useRef(onEvents);
  cb.current = onEvents;

  const deliver = useCallback((evs: LiveEvent[]) => {
    const fresh = evs.filter((e) => e.id > cursor.current);
    if (!fresh.length) return;
    cursor.current = Math.max(cursor.current, ...fresh.map((e) => e.id));
    cb.current(fresh);
  }, []);

  const teardown = useCallback(() => {
    if (poll.current) clearInterval(poll.current);
    poll.current = null;
    mic.current?.stop();
    mic.current = null;
    setLevel(0);
  }, []);

  const start = useCallback(async () => {
    if (!cid || state === 'live' || state === 'starting') return;
    setState('starting'); setError(''); cursor.current = 0; smooth.current = 0;
    let streamId: string;
    try {
      const s = await api.liveStart(biz, cid);
      if (!s.provider.ready) throw new Error('Live transcription is not available on this server.');
      streamId = s.stream_id;
    } catch (e) { setState('error'); setError(errorText(e, 'Could not start live capture.')); return; }
    sid.current = streamId;
    const gc = new GatedChunker();
    chunker.current = gc;
    const u = new Uploader(
      (c, after) => api.liveChunk(biz, cid, streamId, c.seq, c.offsetMs, after, c.pcm),
      deliver,
      (s, detail) => {
        setReconnecting(s === 'reconnecting');
        if (s === 'stopped' && detail && detail !== 'stopped') { setError(`Capture stopped: ${detail}`); setState('error'); teardown(); }
      },
    );
    up.current = u;
    try {
      mic.current = await openMic((block) => {
        const pcm = floatToPcm16(block);
        const inst = rmsInt16(pcm);
        smooth.current = smooth.current * 0.7 + Math.min(1, inst * 6) * 0.3;
        setLevel(smooth.current);
        const chunks = gc.push(pcm);
        if (chunks.length) { u.enqueue(chunks); }
        setBacklog(u.backlog);
      });
    } catch (e) {
      await api.liveStop(biz, cid, streamId).catch(() => {});
      setState('error');
      const name = (e as { name?: string })?.name;
      setError(name === 'NotAllowedError' || name === 'SecurityError'
        ? 'Microphone permission was denied, so nothing is being heard. You can still use the scripted input below.'
        : name === 'NotFoundError' ? 'No microphone was found. You can still use the scripted input below.'
        : name === 'NotReadableError' ? 'The microphone is in use by another application.'
        : name === 'NotSupportedError' || name === 'AbortError'
          ? 'The browser could not open the microphone (no permission prompt or device available). You can still use the scripted input below.'
        : e instanceof Error ? e.message : 'Microphone unavailable.');
      return;
    }
    poll.current = setInterval(() => {
      api.liveEvents(biz, cid, streamId, cursor.current).then((r) => { setServerPending(r.pending_jobs ?? 0); deliver(r.events); }).catch(() => {});
      setBacklog(u.backlog);
    }, 1500);
    setState('live');
  }, [biz, cid, state, deliver, teardown]);

  const stop = useCallback(async () => {
    const u = up.current; const gc = chunker.current; const s = sid.current;
    if (!cid || !u || !gc || !s) { teardown(); setState('idle'); return; }
    setState('stopping');
    teardown();
    u.enqueue(gc.flush());
    await u.drain(8000);
    u.stop('stopped');
    try {
      await api.liveStop(biz, cid, s);
      const r = await api.liveEvents(biz, cid, s, cursor.current).catch(() => null);
      if (r) { setServerPending(r.pending_jobs ?? 0); deliver(r.events); }
    } catch { /* already stopped server-side */ }
    up.current = null; chunker.current = null; sid.current = null;
    setBacklog(0); setReconnecting(false); setServerPending(0);
    setState('idle');
  }, [biz, cid, deliver, teardown]);

  // Never leave the mic open after leaving the page.
  useEffect(() => () => { teardown(); up.current?.stop('stopped'); }, [teardown]);

  return { state, level, backlog, serverPending, reconnecting, error, start, stop, capturing: state === 'live', clearError: () => { setError(''); if (state === 'error') setState('idle'); } };
}

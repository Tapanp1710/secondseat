'use client';
import { useCallback, useEffect, useRef, useState } from 'react';
import { api, type LiveEvent } from '@/lib/api';
import { LiveCaptureSession, openMic, type CaptureState, type CaptureView } from '@/lib/audio';

export type { CaptureState };

const stopUrl = (biz: string, cid: string, sid: string) =>
  `/api/sunday/b/${encodeURIComponent(biz)}/conversations/${encodeURIComponent(cid)}/live/${encodeURIComponent(sid)}/stop`;

/** Live microphone capture for one conversation. Only speech (plus pre-roll/hangover) is uploaded. The lifecycle
 * (permission errors, microphone revoked mid-capture, network retry, bounded backlog, stop/unload cleanup) lives in
 * LiveCaptureSession (lib/audio.ts), which is unit tested; this hook only binds it to React state. */
export function useLiveCapture(biz: string, cid: string | null, onEvents: (evs: LiveEvent[]) => void) {
  const cb = useRef(onEvents);
  cb.current = onEvents;
  const session = useRef<LiveCaptureSession | null>(null);
  const [view, setView] = useState<CaptureView>({ state: 'idle', level: 0, backlog: 0, serverPending: 0, reconnecting: false, error: '', lost: 0 });

  // One session per (business, conversation). Leaving the page or switching conversation releases the microphone,
  // timers and the server stream at once.
  useEffect(() => {
    if (!cid) return;
    const s = new LiveCaptureSession({
      start: () => api.liveStart(biz, cid),
      send: (sid, c, after) => api.liveChunk(biz, cid, sid, c.seq, c.offsetMs, after, c.pcm),
      events: (sid, after) => api.liveEvents(biz, cid, sid, after),
      stop: (sid) => api.liveStop(biz, cid, sid),
      stopOnUnload: (sid) => {
        try { void fetch(stopUrl(biz, cid, sid), { method: 'POST', credentials: 'include', keepalive: true }).catch(() => {}); }
        catch { /* the server stops an abandoned stream on its own (idle pause, then expiry) */ }
      },
      openMic,
    }, (evs) => cb.current(evs), setView);
    session.current = s;
    const onHide = () => s.dispose();
    window.addEventListener('pagehide', onHide);
    return () => {
      window.removeEventListener('pagehide', onHide);
      s.dispose();
      if (session.current === s) session.current = null;
      setView((v) => ({ ...v, state: 'idle', level: 0, backlog: 0, reconnecting: false }));
    };
  }, [biz, cid]);

  const start = useCallback(async () => { await session.current?.start(); }, []);
  const stop = useCallback(async () => { await session.current?.stop(); }, []);
  const clearError = useCallback(() => session.current?.clearError(), []);

  return { ...view, start, stop, capturing: view.state === 'live', clearError };
}

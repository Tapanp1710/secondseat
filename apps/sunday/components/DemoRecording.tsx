'use client';
import { useEffect, useState } from 'react';
import { ApiError, api, errorText } from '@/lib/api';
import { Button, Card } from './ui';

/** Fallback panel: pre-generated synthesized recordings, shown only if the local files exist. */
export function DemoRecording({ biz, cid, onUploaded, onBusy, onError }: {
  biz: string; cid: string | null; onUploaded: (ambiguous: boolean) => void; onBusy: (b: boolean) => void; onError: (m: string) => void;
}) {
  const [available, setAvailable] = useState(false);
  const [working, setWorking] = useState('');
  const [msg, setMsg] = useState('');
  const [suggestEnd, setSuggestEnd] = useState(false);

  useEffect(() => {
    let live = true;
    fetch('/demo/counter_clear.wav', { method: 'HEAD' }).then((r) => { if (live) setAvailable(r.ok); }).catch(() => {});
    return () => { live = false; };
  }, []);
  if (!available) return null;

  async function run(name: string, fn: () => Promise<void>) {
    setWorking(name); onBusy(true); setMsg(''); setSuggestEnd(false); onError('');
    try { await fn(); }
    catch (e) {
      onError(e instanceof ApiError && (e.code === 'stt_unavailable' || e.status === 503) ? 'Speech recognition is not available — use the scripted input' : errorText(e));
    } finally { setWorking(''); onBusy(false); }
  }
  async function getBytes(path: string) {
    const r = await fetch(path);
    if (!r.ok) throw new Error('Demo recording file not found.');
    return r.arrayBuffer();
  }
  const enrol = () => run('enrol', async () => {
    const wav = await getBytes('/demo/shopkeeper_enrol.wav');
    await api.speakerEnrol(biz, wav.slice(44));
    setMsg('Shopkeeper voice enrolled from the demo recording.');
  });
  const play = (file: string, ambiguous: boolean) => run(file, async () => {
    if (!cid) throw new Error('Start a counter conversation first.');
    await api.uploadAudio(biz, cid, await getBytes(`/demo/${file}`));
    setMsg('Recording transcribed.');
    setSuggestEnd(ambiguous);
    onUploaded(ambiguous);
  });

  return (
    <Card className="!p-4 sm:!p-5">
      <h2 className="text-sm font-medium text-fog-300">Demo recording (synthesized voices)</h2>
      <p className="mt-1 text-xs text-amberx/90">Synthesized voices, not a live conversation. Transcribed by the server&apos;s speech recognition.</p>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <Button disabled={!!working} onClick={() => void enrol()}>{working === 'enrol' ? 'Enrolling…' : 'Enrol shopkeeper from demo recording'}</Button>
        <Button disabled={!cid || !!working} onClick={() => void play('counter_clear.wav', false)}>{working === 'counter_clear.wav' ? 'Transcribing…' : 'Play clear negotiation'}</Button>
        <Button disabled={!cid || !!working} onClick={() => void play('counter_ambiguous.wav', true)}>{working === 'counter_ambiguous.wav' ? 'Transcribing…' : 'Play ambiguous negotiation'}</Button>
      </div>
      {!cid && <p className="mt-2 text-xs text-fog-500">Start a counter conversation to play a recording.</p>}
      {msg && <p role="status" className="mt-2 text-xs text-fog-300">{msg}</p>}
      {suggestEnd && <p className="mt-1 text-xs text-amberx">The deal was unclear. Choose &quot;End conversation&quot; so it becomes a pending decision for you to settle.</p>}
    </Card>
  );
}

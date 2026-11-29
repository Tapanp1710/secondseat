'use client';
import { useEffect, useRef, useState } from 'react';
import { Mic, Square } from 'lucide-react';
import { api, errorText, type SpeakerProfile } from '@/lib/api';
import { TARGET_RATE, concatInt16, floatToPcm16, openMic, type MicHandle } from '@/lib/audio';
import { formatDateTime } from '@/lib/format';
import { Badge, Button, Card } from './ui';

const MIN_SECONDS = 4;

export function SpeakerEnrol({ biz, owner }: { biz: string; owner: boolean }) {
  const [profile, setProfile] = useState<SpeakerProfile | null>(null);
  const [loadErr, setLoadErr] = useState('');
  const [recording, setRecording] = useState(false);
  const [secs, setSecs] = useState(0);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState('');
  const [err, setErr] = useState('');
  const parts = useRef<Int16Array[]>([]);
  const mic = useRef<MicHandle | null>(null);
  const timer = useRef<ReturnType<typeof setInterval> | null>(null);
  const samples = useRef(0);

  useEffect(() => {
    api.speaker(biz).then(setProfile).catch((e) => setLoadErr(errorText(e)));
    return () => { mic.current?.stop(); if (timer.current) clearInterval(timer.current); };
  }, [biz]);

  async function begin() {
    setErr(''); setMsg(''); parts.current = []; samples.current = 0; setSecs(0);
    try {
      mic.current = await openMic((b) => { const p = floatToPcm16(b); parts.current.push(p); samples.current += p.length; });
      setRecording(true);
      timer.current = setInterval(() => setSecs(Math.floor(samples.current / TARGET_RATE)), 250);
    } catch (e) { setErr(e instanceof Error ? e.message : 'Microphone unavailable.'); }
  }

  async function finish() {
    mic.current?.stop(); mic.current = null;
    if (timer.current) clearInterval(timer.current);
    setRecording(false);
    const pcm = concatInt16(parts.current);
    parts.current = [];
    if (pcm.length < MIN_SECONDS * TARGET_RATE) { setErr(`That was too short. Speak for at least ${MIN_SECONDS} seconds.`); return; }
    setBusy(true);
    try {
      const copy = pcm.buffer.slice(pcm.byteOffset, pcm.byteOffset + pcm.byteLength) as ArrayBuffer;
      setProfile(await api.speakerEnrol(biz, copy));
      setMsg('Voice enrolled.');
    } catch (e) { setErr(errorText(e, 'Enrolment failed.')); }
    finally { setBusy(false); }
  }

  return (
    <Card className="!p-4 sm:!p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-medium text-fog-300">Shopkeeper voice</h2>
        {profile && <Badge tone={profile.enrolled ? 'green' : 'slate'}>{profile.enrolled ? `Enrolled (${profile.samples} sample${profile.samples === 1 ? '' : 's'})` : 'Not enrolled'}</Badge>}
      </div>
      {loadErr && <p className="mt-2 text-sm text-redx" role="alert">{loadErr}</p>}
      {profile?.updated_at && <p className="mt-1 text-xs text-fog-500">Updated {formatDateTime(profile.updated_at)} · method: {profile.method}</p>}
      <p className="mt-2 text-xs leading-relaxed text-fog-500">
        This is a demo-grade similarity check used to guess who is speaking. It is not authentication and must not be used to grant access. Only derived voice features are stored, never the audio.
      </p>
      {!owner ? <p className="mt-3 text-sm text-fog-500">Only the owner can enrol the shopkeeper voice.</p> : (
        <div className="mt-3 flex flex-wrap items-center gap-3">
          {!recording
            ? <Button onClick={() => void begin()} disabled={busy}><Mic size={14} aria-hidden /> {profile?.enrolled ? 'Re-record' : 'Record'} (at least {MIN_SECONDS}s)</Button>
            : <Button variant="danger" onClick={() => void finish()}><Square size={14} aria-hidden /> Stop and save ({secs}s)</Button>}
          {recording && secs < MIN_SECONDS && <span className="text-xs text-fog-500" aria-live="polite">Keep talking normally for {MIN_SECONDS - secs} more second(s).</span>}
          {busy && <span className="text-xs text-fog-500">Saving…</span>}
        </div>
      )}
      {msg && <p role="status" className="mt-2 text-sm text-okx">{msg}</p>}
      {err && <p role="alert" className="mt-2 text-sm text-redx">{err}</p>}
    </Card>
  );
}

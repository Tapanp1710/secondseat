'use client';
import { useCallback, useEffect, useRef, useState } from 'react';
import { BookmarkPlus, History, Mic, Plus, RotateCcw, Send, Sparkles, Square, Volume2 } from 'lucide-react';
import { api, ApiError, type ChatReply, type ConversationSummary, type Evidence } from '@/lib/api';
import { formatDateTime } from '@/lib/format';
import { BASIS_STYLE, parseBasis } from '@/lib/basis';
import { assistantSuggestions, orgKeyOf } from '@/lib/orgPrompts';
import { useAuth } from './AuthProvider';
import { Badge, EvidenceChips } from './ui';

/** Renders a reply; paragraphs that start with a basis label (Fact / Inference / Forecast / Assumption / Hypothetical) get a badge. */
export function ReplyText({ text }: { text: string }) {
  const segs = parseBasis(text);
  if (!segs.some((s) => s.kind)) return <p className="whitespace-pre-wrap">{text}</p>;
  return (
    <div className="space-y-2" data-testid="basis-reply">
      {segs.map((s, i) => (
        <p key={i} className="whitespace-pre-wrap" data-basis={s.kind ?? undefined}>
          {s.kind && s.label && (
            <span title={BASIS_STYLE[s.kind].title} data-testid={`basis-${s.kind}`}
              className={`mr-1.5 inline-flex items-center rounded px-1.5 py-px align-[1px] text-[10px] font-semibold uppercase tracking-wide ring-1 ring-inset ${BASIS_STYLE[s.kind].cls}`}>
              {s.label}
            </span>
          )}
          {s.text}
        </p>
      ))}
    </div>
  );
}

const EVIDENCE_PREVIEW = 6;
/** Evidence chips: the first few always visible, the rest behind a toggle. */
function EvidenceBlock({ evidence }: { evidence: Evidence[] }) {
  const [all, setAll] = useState(false);
  if (!evidence.length) return null;
  const shown = all ? evidence : evidence.slice(0, EVIDENCE_PREVIEW);
  return (
    <div className="text-xs text-slate-600" data-testid="reply-evidence">
      <p className="font-medium">Evidence ({evidence.length})</p>
      <EvidenceChips evidence={shown} />
      {evidence.length > EVIDENCE_PREVIEW && (
        <button type="button" className="mt-1 text-[11px] font-medium text-indigo-700 hover:underline" onClick={() => setAll(!all)} aria-expanded={all}>
          {all ? 'Show fewer' : `Show all ${evidence.length}`}
        </button>
      )}
    </div>
  );
}

type VoiceState = 'idle' | 'listening' | 'processing' | 'speaking' | 'error';
type Msg = { role: 'user' | 'assistant'; text: string; channel: 'text' | 'voice'; reply?: ChatReply; provider?: string | null; question?: string };

function RememberButton({ msg, conversationId }: { msg: Msg; conversationId?: string | number }) {
  const [state, setState] = useState<'idle' | 'saving' | 'saved' | 'error'>('idle');
  const [info, setInfo] = useState('');
  async function save() {
    setState('saving');
    try {
      const title = `Assistant: ${(msg.question || msg.text).slice(0, 150)}`.slice(0, 200);
      const d = await api.createNote({ category: 'fact', epistemic_status: 'inferred', confidence: 0.6, title, body: msg.text.slice(0, 4000),
        conversation_id: conversationId != null ? String(conversationId) : undefined });
      setState('saved'); setInfo(`Saved to memory as an inferred note (${d.item.id}). Verify it before relying on it.`);
    } catch (e) {
      setState('error'); setInfo(e instanceof ApiError && e.status === 409 ? 'Already in memory.' : e instanceof Error ? e.message : 'Could not save.');
    }
  }
  if (state === 'saved' || state === 'error') return <p className="text-[11px] text-slate-500" role="status">{info}</p>;
  return (
    <button type="button" className="inline-flex items-center gap-1 text-[11px] font-medium text-indigo-700 hover:underline disabled:opacity-50"
      onClick={() => void save()} disabled={state === 'saving'} data-testid="remember">
      <BookmarkPlus className="h-3 w-3" aria-hidden /> {state === 'saving' ? 'Saving…' : 'Save to memory'}
    </button>
  );
}

// Minimal Web Speech API typings (not in lib.dom for all TS versions).
interface SpeechRec {
  lang: string; interimResults: boolean; continuous: boolean;
  onresult: ((e: { resultIndex: number; results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }) => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void; stop: () => void; abort: () => void;
}
type SpeechRecCtor = new () => SpeechRec;

function getSpeechRec(): SpeechRecCtor | null {
  if (typeof window === 'undefined') return null;
  const w = window as unknown as { SpeechRecognition?: SpeechRecCtor; webkitSpeechRecognition?: SpeechRecCtor };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

const stateLabel: Record<VoiceState, string> = {
  idle: 'Ready. Tap the microphone and speak.',
  listening: 'Listening… tap again to finish.',
  processing: 'Thinking…',
  speaking: 'Speaking…',
  error: 'Something went wrong.',
};

export function AssistantConsole({ mode }: { mode: 'voice' | 'text' }) {
  const { meta, can } = useAuth();
  const [convs, setConvs] = useState<ConversationSummary[] | null>(null);
  const [convErr, setConvErr] = useState<string | null>(null);
  const [activeConv, setActiveConv] = useState<string | undefined>(undefined);
  const loadConvs = useCallback(() => {
    api.conversations().then((d) => { setConvs(d.items); setConvErr(null); })
      .catch((e) => setConvErr(e instanceof Error ? e.message : 'Could not load conversations.'));
  }, []);
  useEffect(() => { loadConvs(); }, [loadConvs]);
  const [state, setState] = useState<VoiceState>('idle');
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [transcript, setTranscript] = useState('');
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [text, setText] = useState('');
  const [speakReplies, setSpeakReplies] = useState(mode === 'voice');
  const convRef = useRef<string | number | undefined>(undefined);
  const lastRef = useRef<{ text: string; channel: 'text' | 'voice' } | null>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const recRef = useRef<SpeechRec | null>(null);
  const browserTextRef = useRef('');
  const serverSttOk = useRef(true);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const audioUrlRef = useRef<string | null>(null);
  const playId = useRef(0);
  const endRef = useRef<HTMLDivElement>(null);
  const suggestions = assistantSuggestions(orgKeyOf(meta));

  const canRecord = typeof window !== 'undefined' && !!navigator.mediaDevices?.getUserMedia && typeof MediaRecorder !== 'undefined';
  const canBrowserStt = typeof window !== 'undefined' && !!getSpeechRec();
  const micSupported = canRecord || canBrowserStt;

  useEffect(() => { endRef.current?.scrollIntoView({ block: 'end' }); }, [msgs, state]);

  const stopPlayback = useCallback(() => {
    playId.current++;
    if (audioRef.current) { audioRef.current.pause(); audioRef.current = null; }
    if (audioUrlRef.current) { URL.revokeObjectURL(audioUrlRef.current); audioUrlRef.current = null; }
    if (typeof window !== 'undefined' && 'speechSynthesis' in window) window.speechSynthesis.cancel();
  }, []);

  const releaseMic = useCallback(() => {
    streamRef.current?.getTracks().forEach((t) => t.stop());
    streamRef.current = null;
    recorderRef.current = null;
    try { recRef.current?.abort(); } catch { /* already stopped */ }
    recRef.current = null;
  }, []);

  useEffect(() => () => { stopPlayback(); releaseMic(); }, [stopPlayback, releaseMic]);

  const fail = useCallback((message: string) => { setError(message); setState('error'); }, []);

  const speak = useCallback(async (reply: string) => {
    const id = ++playId.current;
    setState('speaking');
    const done = () => { if (playId.current === id) setState('idle'); };
    try {
      const blob = await api.speak(reply);
      if (playId.current !== id) return;
      const url = URL.createObjectURL(blob);
      audioUrlRef.current = url;
      const audio = new Audio(url);
      audioRef.current = audio;
      audio.onended = done;
      audio.onerror = done;
      await audio.play();
    } catch (e) {
      if (playId.current !== id) return;
      if (!(e instanceof ApiError) || e.status === 501 || e.status === 0 || e.status >= 500 || e.name === 'NotAllowedError') {
        // Fall back to the browser's speech synthesis.
        if ('speechSynthesis' in window) {
          const u = new SpeechSynthesisUtterance(reply);
          u.lang = 'en-IN';
          const v = window.speechSynthesis.getVoices().find((x) => x.lang.toLowerCase().startsWith('en-in'));
          if (v) u.voice = v;
          u.onend = done; u.onerror = done;
          window.speechSynthesis.cancel();
          window.speechSynthesis.speak(u);
          return;
        }
      }
      done();
    }
  }, []);

  const send = useCallback(async (message: string, channel: 'text' | 'voice') => {
    const trimmed = message.trim();
    if (!trimmed) { setState('idle'); return; }
    stopPlayback();
    lastRef.current = { text: trimmed, channel };
    setError(null); setNotice(null);
    setMsgs((m) => [...m, { role: 'user', text: trimmed, channel }]);
    setState('processing');
    try {
      const r = await api.chat(trimmed, channel, convRef.current);
      const isNew = convRef.current === undefined;
      convRef.current = r.conversation_id;
      setActiveConv(String(r.conversation_id));
      setMsgs((m) => [...m, { role: 'assistant', text: r.reply, channel, reply: r, question: trimmed }]);
      if (isNew) loadConvs();
      if (speakReplies || channel === 'voice') void speak(r.reply); else setState('idle');
    } catch (e) {
      fail(e instanceof Error ? e.message : 'The assistant could not answer.');
    }
  }, [fail, loadConvs, speak, speakReplies, stopPlayback]);

  // `?q=` (e.g. from a suggested question elsewhere in the app) is asked once on arrival.
  const askedFromUrl = useRef(false);
  useEffect(() => {
    if (askedFromUrl.current || typeof window === 'undefined') return;
    askedFromUrl.current = true;
    const q = new URLSearchParams(window.location.search).get('q');
    if (q && q.trim()) {
      window.history.replaceState(null, '', window.location.pathname);
      void send(q.slice(0, 1000), 'text');
    }
  }, [send]);

  const openConversation = useCallback(async (id: string) => {
    stopPlayback(); setError(null); setNotice(null);
    try {
      const d = await api.conversation(id);
      let lastQ = '';
      setMsgs(d.messages.map((m) => {
        if (m.role === 'user') lastQ = m.content;
        return { role: m.role, text: m.content, channel: 'text' as const, provider: m.provider, question: m.role === 'assistant' ? lastQ : undefined };
      }));
      convRef.current = id; setActiveConv(id); setState('idle');
    } catch (e) { setError(e instanceof Error ? e.message : 'Could not open the conversation.'); }
  }, [stopPlayback]);

  const newConversation = useCallback(() => {
    stopPlayback(); convRef.current = undefined; setActiveConv(undefined); setMsgs([]); setError(null); setNotice(null); setState('idle');
  }, [stopPlayback]);

  const finishWithTranscript = useCallback((t: string) => {
    setTranscript(t);
    if (!t.trim()) { setNotice('I did not catch anything. Please try again.'); setState('idle'); return; }
    void send(t, 'voice');
  }, [send]);

  const startBrowserRec = useCallback((onFinal?: (t: string) => void) => {
    const Ctor = getSpeechRec();
    if (!Ctor) return false;
    const rec = new Ctor();
    rec.lang = 'en-IN'; rec.interimResults = true; rec.continuous = false;
    browserTextRef.current = '';
    rec.onresult = (e) => {
      let s = '';
      for (let i = 0; i < e.results.length; i++) s += e.results[i][0].transcript;
      browserTextRef.current = s;
      setTranscript(s);
    };
    rec.onerror = (e) => {
      if (!onFinal || e.error === 'aborted' || e.error === 'no-speech') return;
      const msg: Record<string, string> = {
        'not-allowed': 'Microphone permission was denied. Allow it in the browser’s site settings, or type instead.',
        'service-not-allowed': 'This browser does not allow speech recognition here. You can type instead.',
        'audio-capture': 'No microphone was found. You can type instead.',
        network: 'The browser’s speech service could not be reached. You can type instead.',
      };
      fail(msg[e.error] ?? `Speech recognition error: ${e.error}. You can type instead.`);
    };
    rec.onend = () => { if (onFinal) onFinal(browserTextRef.current); };
    recRef.current = rec;
    try { rec.start(); return true; } catch { return false; }
  }, [fail]);

  const startListening = useCallback(async () => {
    stopPlayback();
    setError(null); setNotice(null); setTranscript('');
    const useServer = canRecord && serverSttOk.current;
    if (useServer) {
      try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        streamRef.current = stream;
        const rec = new MediaRecorder(stream);
        chunksRef.current = [];
        rec.ondataavailable = (ev) => { if (ev.data.size) chunksRef.current.push(ev.data); };
        rec.onstop = async () => {
          const blob = new Blob(chunksRef.current, { type: rec.mimeType || 'audio/webm' });
          streamRef.current?.getTracks().forEach((t) => t.stop());
          setState('processing');
          try {
            const r = await api.transcribe(blob);
            finishWithTranscript(r.text);
          } catch (e) {
            if (e instanceof ApiError && e.status === 501) {
              serverSttOk.current = false;
              const live = browserTextRef.current;
              if (live.trim()) { setNotice('Server transcription is unavailable; using browser speech recognition.'); finishWithTranscript(live); }
              else { setNotice('Server transcription is unavailable. Browser speech recognition will be used next time — tap the microphone and speak again, or type below.'); setState('idle'); }
            } else fail(e instanceof Error ? e.message : 'Transcription failed.');
          }
        };
        recorderRef.current = rec;
        rec.start();
        startBrowserRec(); // live transcript + fallback text; ignored if the server transcribes
        setState('listening');
      } catch (e) {
        releaseMic();
        if (canBrowserStt) {
          serverSttOk.current = false;
          void startListening();
        } else fail(e instanceof Error && e.name === 'NotAllowedError' ? 'Microphone permission was denied. You can type instead.' : 'Could not access the microphone.');
      }
      return;
    }
    if (canBrowserStt) {
      const ok = startBrowserRec((t) => { recRef.current = null; setState('processing'); finishWithTranscript(t); });
      if (ok) setState('listening'); else fail('Could not start speech recognition.');
      return;
    }
    fail('Voice input is not supported in this browser. Please type instead.');
  }, [canBrowserStt, canRecord, fail, finishWithTranscript, releaseMic, startBrowserRec, stopPlayback]);

  const stopListening = useCallback(() => {
    if (recorderRef.current && recorderRef.current.state !== 'inactive') {
      try { recRef.current?.stop(); } catch { /* ignore */ }
      recorderRef.current.stop();
    } else if (recRef.current) {
      recRef.current.stop(); // onend triggers processing
    }
  }, []);

  function onMic() {
    if (state === 'listening') stopListening();
    else if (state === 'processing') return;
    else void startListening(); // also interrupts playback when speaking
  }

  function onStop() {
    stopPlayback();
    if (state === 'speaking') setState('idle');
  }

  function retry() {
    setError(null);
    const last = lastRef.current;
    if (state === 'error' && last && msgs.length && msgs[msgs.length - 1].role === 'user') {
      setMsgs((m) => m.slice(0, -1));
      void send(last.text, last.channel);
    } else { setState('idle'); if (mode === 'voice' && micSupported) void startListening(); }
  }

  function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    const t = text.trim();
    if (!t || state === 'processing') return;
    setText('');
    void send(t, 'text');
  }

  const micLabel = state === 'listening' ? 'Stop listening' : 'Start listening';

  return (
    <div className="grid grid-cols-1 gap-5 lg:grid-cols-[minmax(0,1fr)_280px]">
      <div className="min-w-0 space-y-4">
        {mode === 'voice' && (
          <section className="card flex flex-col items-center gap-3 p-6" aria-label="Voice controls">
            <button
              onClick={onMic} disabled={!micSupported || state === 'processing'} aria-label={micLabel} aria-pressed={state === 'listening'} data-testid="mic-button" data-state={state}
              className={`flex h-24 w-24 items-center justify-center rounded-full text-white shadow-md transition-colors disabled:opacity-50 ${state === 'listening' ? 'animate-pulse bg-red-600' : state === 'error' ? 'bg-slate-500' : 'bg-indigo-600 hover:bg-indigo-700'}`}
            >
              <Mic className="h-10 w-10" aria-hidden />
            </button>
            <p role="status" aria-live="polite" data-testid="voice-state" className="text-sm font-medium text-slate-700">{stateLabel[state]}</p>
            {!micSupported && <p className="text-xs text-amber-700">Voice input is not supported in this browser — use the text box below.</p>}
            <div className="flex gap-2">
              <button className="btn-secondary" onClick={onStop} disabled={state !== 'speaking'}><Square className="h-4 w-4" aria-hidden /> Stop</button>
              {state === 'error' && <button className="btn-primary" onClick={retry}><RotateCcw className="h-4 w-4" aria-hidden /> Retry</button>}
            </div>
            {transcript && <p className="w-full rounded-md bg-slate-50 p-3 text-center text-sm italic text-slate-700" data-testid="transcript">&ldquo;{transcript}&rdquo;</p>}
            {notice && <p className="text-xs text-slate-500" role="status">{notice}</p>}
            {error && <p role="alert" className="text-sm text-red-700" data-testid="voice-error">{error}</p>}
          </section>
        )}

        <section className="card p-4" aria-label="Conversation">
          <ul className="max-h-[28rem] space-y-4 overflow-y-auto" data-testid="conversation">
            {msgs.length === 0 && (
              <li className="py-4 text-sm text-slate-500">
                <p className="text-center">Ask about sales, stock, suppliers, decisions or forecasts. Every answer shows the tools and evidence behind it.</p>
                <div className="mt-4" aria-label="Suggested questions" role="group" data-testid="suggested-questions">
                  <p className="mb-2 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-slate-500"><Sparkles className="h-3.5 w-3.5" aria-hidden /> Suggested questions</p>
                  <div className="grid gap-2 sm:grid-cols-2">
                    {suggestions.map((q) => (
                      <button key={q} type="button" onClick={() => void send(q, 'text')} disabled={state === 'processing'}
                        className="rounded-md border border-slate-200 bg-slate-50 px-3 py-2 text-left text-sm text-slate-700 hover:border-indigo-300 hover:bg-indigo-50 disabled:opacity-50">
                        {q}
                      </button>
                    ))}
                  </div>
                </div>
              </li>
            )}
            {msgs.map((m, i) => (
              <li key={i} className={m.role === 'user' ? 'flex justify-end' : ''} data-testid={`msg-${m.role}`}>
                <div className={`max-w-[92%] rounded-lg px-3 py-2 text-sm ${m.role === 'user' ? 'bg-indigo-600 text-white' : 'border border-slate-200 bg-white text-slate-800'}`}>
                  {m.role === 'assistant' ? <ReplyText text={m.text} /> : <p className="whitespace-pre-wrap">{m.text}</p>}
                  {m.reply && (
                    <div className="mt-2 space-y-2">
                      {m.reply.tool_calls.length > 0 && (
                        <details className="text-xs text-slate-600" data-testid="tool-trace">
                          <summary className="cursor-pointer font-medium">Tool calls ({m.reply.tool_calls.length})</summary>
                          <ul className="mt-1 space-y-1">
                            {m.reply.tool_calls.map((t, j) => (
                              <li key={j} className="rounded bg-slate-50 p-1.5"><span className="font-mono font-semibold">{t.tool}</span> <span className="text-slate-400">{t.duration_ms} ms</span><br />{t.summary}</li>
                            ))}
                          </ul>
                        </details>
                      )}
                      <EvidenceBlock evidence={m.reply.evidence} />
                      <p className="text-[11px] text-slate-400">via {m.reply.provider}</p>
                    </div>
                  )}
                  {m.role === 'assistant' && !m.reply && m.provider && <p className="mt-1 text-[11px] text-slate-400">via {m.provider} (earlier session)</p>}
                  {m.role === 'assistant' && can('analyst') && <div className="mt-1"><RememberButton msg={m} conversationId={convRef.current} /></div>}
                </div>
              </li>
            ))}
            {state === 'processing' && <li className="text-sm text-slate-500" role="status">Thinking…</li>}
            <div ref={endRef} />
          </ul>
          {mode === 'text' && error && (
            <p role="alert" className="mt-3 flex items-center gap-3 text-sm text-red-700">{error} <button className="btn-secondary !py-1" onClick={retry}><RotateCcw className="h-3.5 w-3.5" aria-hidden /> Retry</button></p>
          )}
          <form onSubmit={onSubmit} className="mt-4 flex gap-2">
            <label htmlFor="assistant-input" className="sr-only">Message</label>
            <input id="assistant-input" className="input" placeholder={mode === 'voice' ? 'Or type your question…' : 'Ask SecondSeat…'} value={text} onChange={(e) => setText(e.target.value)} />
            <button className="btn-primary" disabled={!text.trim() || state === 'processing'}><Send className="h-4 w-4" aria-hidden /> Send</button>
          </form>
          <label className="mt-3 inline-flex items-center gap-2 text-xs text-slate-600">
            <input type="checkbox" checked={speakReplies} onChange={(e) => { setSpeakReplies(e.target.checked); if (!e.target.checked) onStop(); }} />
            <Volume2 className="h-3.5 w-3.5" aria-hidden /> Speak replies aloud
          </label>
        </section>
      </div>

      <div className="min-w-0 space-y-4">
      <aside className="card h-fit p-4 text-sm" aria-label="Recent conversations" data-testid="conversations">
        <div className="mb-2 flex items-center justify-between">
          <h2 className="flex items-center gap-1.5 text-sm font-semibold"><History className="h-4 w-4" aria-hidden /> Recent conversations</h2>
          <button type="button" className="btn-secondary !px-2 !py-1 text-xs" onClick={newConversation} data-testid="new-conversation"><Plus className="h-3.5 w-3.5" aria-hidden /> New</button>
        </div>
        {convErr ? <p role="alert" className="text-xs text-red-700">{convErr} <button className="underline" onClick={loadConvs}>Retry</button></p>
          : convs === null ? <p className="text-xs text-slate-500">Loading…</p>
          : convs.length === 0 ? <p className="text-xs text-slate-500">No earlier conversations yet.</p>
          : (
            <ul className="max-h-64 space-y-1 overflow-y-auto">
              {convs.map((c) => (
                <li key={c.id}>
                  <button type="button" onClick={() => void openConversation(c.id)} aria-current={activeConv === c.id ? 'true' : undefined}
                    className={`w-full rounded-md px-2 py-1.5 text-left text-xs hover:bg-slate-50 ${activeConv === c.id ? 'bg-indigo-50 text-indigo-900' : 'text-slate-700'}`}>
                    <span className="line-clamp-2 block font-medium">{c.title || 'Untitled conversation'}</span>
                    <span className="text-[11px] text-slate-400">{c.channel === 'voice' ? 'Voice · ' : ''}{c.messages} messages{c.last_at ? ` · ${formatDateTime(c.last_at)}` : ''}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        <p className="mt-2 text-[11px] text-slate-500">Only your own conversations are listed. Resuming one gives the assistant its recent context.</p>
      </aside>
      <aside className="card h-fit p-4 text-sm" aria-label="Active providers">
        <h2 className="mb-2 text-sm font-semibold">Active providers</h2>
        {meta ? (
          <dl className="space-y-2" data-testid="providers">
            <div><dt className="text-xs text-slate-500">LLM</dt><dd>{meta.llm.provider} · {meta.llm.model} {meta.llm.configured ? <Badge tone="emerald">configured</Badge> : <Badge tone="amber">not configured</Badge>}</dd></div>
            {meta.llm.chain && meta.llm.chain.length > 1 && <div><dt className="text-xs text-slate-500">Fallback order</dt><dd className="text-xs">{meta.llm.chain.join(' → ')}</dd></div>}
            <div><dt className="text-xs text-slate-500">Speech-to-text</dt><dd>{meta.stt.provider}{!serverSttOk.current ? ' (browser fallback in use)' : ''}</dd></div>
            <div><dt className="text-xs text-slate-500">Text-to-speech</dt><dd>{meta.tts.provider}</dd></div>
          </dl>
        ) : <p className="text-slate-500">Provider information unavailable.</p>}
        <p className="mt-3 text-xs text-slate-500">If server speech services are unavailable, the browser&apos;s built-in speech recognition and synthesis (en-IN) are used.</p>
      </aside>
      </div>
    </div>
  );
}

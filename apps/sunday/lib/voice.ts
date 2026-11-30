// KAIRA's voice (the voice agent page only). The server speaks with Sarvam AI when it has a key (POST /speak returns WAV);
// otherwise the browser's own speech synthesis is used. Either way the promise settles when speaking has finished, so the
// agent can pause its microphone while KAIRA talks and never hear itself.

export type VoiceLang = 'en-IN' | 'hi-IN' | 'te-IN';

let current: HTMLAudioElement | null = null;

export function stopSpeaking(): void {
  try { current?.pause(); } catch { /* ignore */ }
  current = null;
  if (typeof window !== 'undefined' && 'speechSynthesis' in window) window.speechSynthesis.cancel();
}

function browserSpeak(text: string, lang: VoiceLang): Promise<void> {
  return new Promise((resolve) => {
    if (typeof window === 'undefined' || !('speechSynthesis' in window)) { resolve(); return; }
    const u = new SpeechSynthesisUtterance(text);
    u.lang = lang;
    const v = window.speechSynthesis.getVoices().find((x) => x.lang === lang) ?? window.speechSynthesis.getVoices().find((x) => x.lang.startsWith(lang.slice(0, 2)));
    if (v) u.voice = v;
    u.rate = 1;
    u.onend = () => resolve();
    u.onerror = () => resolve();
    window.speechSynthesis.speak(u);
  });
}

/** Speak `text`; resolves when done. `serverVoice` is null when the server has no voice configured (then the browser speaks). */
export async function speak(text: string, lang: VoiceLang, serverVoice: ((t: string, l: VoiceLang) => Promise<Blob>) | null): Promise<'server' | 'browser'> {
  stopSpeaking();
  if (serverVoice) {
    try {
      const blob = await serverVoice(text, lang);
      const url = URL.createObjectURL(blob);
      await new Promise<void>((resolve) => {
        const a = new Audio(url);
        current = a;
        a.onended = () => resolve();
        a.onerror = () => resolve();
        a.play().catch(() => resolve());
      });
      URL.revokeObjectURL(url);
      current = null;
      return 'server';
    } catch { /* fall back to the browser voice */ }
  }
  await browserSpeak(text, lang);
  return 'browser';
}

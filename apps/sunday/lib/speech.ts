// Browser speech INPUT (Web Speech API, SpeechRecognition). Kaira only listens: it never speaks (tests/neverSpeaks.test.ts).
// The browser's own speech service turns speech into text (Chrome and Edge send the audio to their provider; Kaira never
// receives or stores audio on this path, only the text the person chooses to add). Nothing here is a Kaira server call.

export type SpeechLang = { code: string; label: string; short: string };

/** Languages offered for dictation. These are browser recognition locales; Kaira's own understanding of the text is
 * what was tested (Telugu and Hindi in native script and romanised, code-mixed with English). */
export const SPEECH_LANGS: SpeechLang[] = [
  { code: 'te-IN', label: 'తెలుగు (Telugu)', short: 'తెలుగు' },
  { code: 'hi-IN', label: 'हिन्दी (Hindi)', short: 'हिन्दी' },
  { code: 'en-IN', label: 'English (India)', short: 'English' },
];

export const DEFAULT_SPEECH_LANG = 'hi-IN';

export function speechLang(code: string | null | undefined): SpeechLang {
  return SPEECH_LANGS.find((l) => l.code === code) ?? SPEECH_LANGS.find((l) => l.code === DEFAULT_SPEECH_LANG)!;
}

type Ctor = new () => RecognitionLike;
export type RecognitionLike = {
  lang: string; continuous: boolean; interimResults: boolean; maxAlternatives: number;
  onresult: ((e: { resultIndex: number; results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }) => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  onend: (() => void) | null;
  start(): void; stop(): void; abort(): void;
};

/** The SpeechRecognition constructor of this browser, or null (Firefox, most in-app webviews, server side). */
export function recognitionCtor(w: unknown = typeof window === 'undefined' ? undefined : window): Ctor | null {
  if (!w || typeof w !== 'object') return null;
  const o = w as Record<string, unknown>;
  const c = o.SpeechRecognition ?? o.webkitSpeechRecognition;
  return typeof c === 'function' ? (c as Ctor) : null;
}

/** Split recognition results into the settled text and the still-changing tail. */
export function joinResults(results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }>): { final: string; interim: string } {
  // Each result is a separate phrase; some engines (e.g. hi-IN) give no leading space, so phrases are joined with one.
  const final: string[] = [], interim: string[] = [];
  for (let i = 0; i < results.length; i++) {
    const r = results[i];
    const t = r.length ? r[0].transcript : '';
    (r.isFinal ? final : interim).push(t);
  }
  return { final: tidy(final.join(' ')), interim: tidy(interim.join(' ')) };
}

export function tidy(s: string): string { return s.replace(/\s+/g, ' ').trim(); }

/** Human text for a recognition error code (https://wicg.github.io/speech-api/#speechreco-error). */
export function speechErrorText(code: string): string {
  switch (code) {
    case 'not-allowed': case 'service-not-allowed': return 'Microphone permission was refused. Allow the microphone for this site, or type / dictate into the box instead.';
    case 'no-speech': return 'No speech was heard. Tap the microphone and speak again.';
    case 'audio-capture': return 'No microphone was found on this device.';
    case 'network': return "The browser's speech service could not be reached (it needs the internet). Type or dictate into the box instead.";
    case 'language-not-supported': return 'This browser cannot recognise the chosen language. Pick another language or type instead.';
    case 'aborted': return '';
    default: return `Speech recognition stopped (${code}). Type or dictate into the box instead.`;
  }
}

export type LineRole = 'customer' | 'shopkeeper';
export const ROLE_TEXT: Record<LineRole, string> = { customer: 'Customer', shopkeeper: 'Me (shopkeeper)' };

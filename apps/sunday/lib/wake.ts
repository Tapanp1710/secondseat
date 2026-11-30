// "Hey Kaira": a line that starts with KAIRA's name is a question for KAIRA, not part of the counter conversation.
// Browser recognition spells the name many ways ("Kyra", "Keira", "Kira", "Cara"; కైరా; काइरा / कायरा / कैरा).

const NAME = '(?:kaira|kyra|keira|kira|kayra|kairaa|cara|kara|kiara|కైరా|కైర|కాయరా|काइरा|कायरा|कैरा|किरा|केरा)';
const GREET = '(?:hey|hi|hello|ok|okay|ఓ|హే|హాయ్|हे|है|हाय|अरे|arey|are)';
const WAKE = new RegExp(`^\\s*(?:${GREET}[\\s,]*)?${NAME}(?=[\\s,.!?:;]|$)[\\s,.!?:;]*(.*)$`, 'iu');

export type WakeParse = { wake: false } | { wake: true; question: string };

/** Is this line addressed to KAIRA? If so, the rest of the line is the question (may be empty: "Hey Kaira" alone). */
export function parseWake(text: string): WakeParse {
  const m = WAKE.exec(text.trim());
  if (!m) return { wake: false };
  return { wake: true, question: (m[1] ?? '').trim() };
}

/** The first sentences of an Ask answer, short enough to speak (the full answer stays on screen). */
export function spokenAnswer(answer: string, maxChars = 320): string {
  const lines = answer.split('\n').map((l) => l.replace(/^[•\-\s]+/, '').trim()).filter(Boolean);
  let out = '';
  for (const l of lines) {
    if ((out + ' ' + l).length > maxChars) break;
    out = out ? `${out} ${l}` : l;
  }
  return (out || answer.slice(0, maxChars)).replace(/₹\s?([\d,]+(?:\.\d+)?)/g, '$1 rupees');
}

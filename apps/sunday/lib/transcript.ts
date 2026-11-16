// Pure helpers for how transcripts, speakers and the speech provider are described to people.
import type { ProviderInfo, Offer, Txn } from './api';

export type OriginInfo = { label: string; short: string; tone: 'green' | 'blue' | 'amber' | 'slate'; heard: boolean; hint: string };

const ORIGINS: Record<string, OriginInfo> = {
  sarvam: { label: 'Live: Sarvam', short: 'Sarvam', tone: 'green', heard: true, hint: 'Heard live and transcribed by Sarvam (remote provider).' },
  live_stt: { label: 'Local Whisper', short: 'Whisper', tone: 'blue', heard: true, hint: 'Heard live and transcribed on this server by Whisper.' },
  dev_fixture: { label: 'Simulated (development)', short: 'Simulated', tone: 'amber', heard: false, hint: 'Simulated transcript for development. It was not produced from real speech.' },
  typed: { label: 'Typed', short: 'Typed', tone: 'amber', heard: false, hint: 'This line was typed, not heard.' },
  demo_script: { label: 'Scripted demo', short: 'Scripted', tone: 'amber', heard: false, hint: 'Scripted demo line, not audio.' },
  upload: { label: 'Uploaded recording', short: 'Upload', tone: 'slate', heard: true, hint: 'Transcribed from an uploaded recording.' },
};

export function originInfo(origin: string | null | undefined): OriginInfo {
  return ORIGINS[origin ?? ''] ?? { label: origin ? `Source: ${origin}` : 'Source unknown', short: origin || 'unknown', tone: 'slate', heard: false, hint: 'Transcript source not recognised.' };
}
export const originLabel = (o: string | null | undefined) => originInfo(o).label;

/** "Speech recognition: Local Whisper (English)" / "Sarvam (remote, billed)" / "Not available". */
export function providerLabel(p: ProviderInfo | null | undefined): string {
  if (!p || !p.ready) return 'Not available';
  const name = (p.provider || '').toLowerCase();
  const kind = (p.kind || '').toLowerCase();
  if (name.includes('sarvam') || kind === 'remote') return `${name.includes('sarvam') || !p.provider ? 'Sarvam' : p.provider} (remote, billed)`;
  if (name.includes('fixture') || name.includes('dev') || kind === 'fixture' || kind === 'simulated') return 'Simulated (development)';
  if (name.includes('whisper') || kind === 'local') return `Local Whisper${/english|\ben\b/i.test(p.detail ?? '') || !p.detail ? ' (English)' : ` (${p.detail})`}`;
  return p.provider || 'Unknown provider';
}

export function providerReady(p: ProviderInfo | null | undefined): boolean { return !!p && p.ready; }

export function speakerExplain(role: string, confidence: number | null | undefined): string {
  const pct = confidence !== null && confidence !== undefined ? ` (${Math.round(confidence * 100)}% match)` : '';
  if (role === 'unknown') return `Unknown: voice not confidently matched${pct}. Sunday will not guess who said it.`;
  if (role === 'shopkeeper') return `Matched to the shopkeeper's enrolled voice${pct}.`;
  if (role === 'customer') return `Not the shopkeeper's voice, so treated as the customer${pct}.`;
  return `Participant${pct}.`;
}

const OFFER_BY: Record<string, string> = { customer: 'Customer', shopkeeper: 'Shopkeeper' };
export function offerWho(o: Pick<Offer, 'by'>): string { return OFFER_BY[o.by] ?? 'Unknown'; }

/** A negotiation that still needs a human to settle something. */
export function isAmbiguous(t: Pick<Txn, 'uncertainty' | 'state'>): boolean {
  return t.uncertainty.length > 0 && t.state !== 'REJECTED' && t.state !== 'CANCELLED';
}

/** Plain-words explanation for the decision error codes the API sends (routers/sunday.py, sunday/decisions.py). The code
 * decides, not the wording: "revision_not_accepted" mentions a price but is not a list-price change, and "version_mismatch"
 * does not contain the word "version". Unknown codes give null (the caller falls back to the server's message). */
export function decisionErrorMessage(code: string | null | undefined): string | null {
  switch (code) {
    case 'terms_required':
      return 'The customer did not agree to this price, so it can only be recorded with your approval of the exact product, quantity, unit price and total. Nothing was recorded. Review the terms and confirm again.';
    case 'revision_not_accepted':
      return 'The customer has not accepted the revised price yet, so this sale cannot be recorded, not even at the new price. Wait for the customer to accept it at the counter, or reject this and record the sale by hand.';
    case 'version_mismatch':
      return 'This decision changed since you looked at it (for example the price was revised), so your approval was not applied. The latest version is shown; check it and try again.';
    case 'terms_mismatch':
      return 'What you approved is not what this decision says now, so nothing was recorded. The latest terms are shown; review them again.';
    case 'already_applied':
      return 'This sale was already recorded, so nothing was recorded twice. The latest state is shown.';
    case 'key_reused':
      return 'That request was already used for a different action, so nothing changed. Try again.';
    default:
      return null;
  }
}

/** Plain-words explanation for decision action failures. */
export function conflictMessage(status: number | undefined, message: string): string | null {
  if (status !== 409) return null;
  const m = message.toLowerCase();
  if (m.includes('stock')) return 'Not enough stock any more, so this sale was not recorded and nothing changed. Edit the quantity or reject it.';
  if (m.includes('price')) return 'The price changed since Sunday proposed this, so it was not recorded and nothing changed. Review it again.';
  if (m.includes('version')) return 'Someone edited this decision just now, so your answer was not applied. The latest version is shown; check it and try again.';
  return 'This decision was already handled, so nothing was recorded twice. The latest state is shown.';
}

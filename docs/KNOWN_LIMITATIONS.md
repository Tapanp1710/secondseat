# Sunday: known limitations (honest)

## Speech and voice
- **Speech recognition**: real recognition is local Whisper (`faster_whisper`, `tiny.en`), English only. Verified on
  Windows SAPI **synthesized** speech through the live endpoints; never on a real person, real shop noise or a real microphone.
  Hindi/Hinglish speech needs Sarvam (no key yet) or a multilingual model; the extractor itself understands Hinglish text.
- **Sarvam**: the provider is implemented and tested against a mock HTTP server only. Not verified live (no key). The
  default model id `saaras:v3` must be confirmed for your account (you mentioned Saaras v4).
- **Development adapter** (`dev_fixture`): returns scripted lines, it does not recognise speech. Labelled everywhere,
  refused in production.
- **Speaker identification** is demo-grade (MFCC statistics + pitch, pure numpy). Measured: the enrolled voice speaking a
  short phrase can score 0.39 (below the match threshold), other voices 0.25–0.33. It separates very different voices;
  similar voices (two men) are not reliably separated. Short phrases ("55.") are too short to score and are "Unknown".
  It is not authentication; unknown or uncertain speakers never make anything executable.
- **No diarisation**: speaker roles come from the enrolled-voice comparison per speech segment, not from separating
  overlapping voices.
- Not tested: Safari, Firefox, mobile, Bluetooth headsets, long sessions with real audio.

## Conversation understanding
- Deterministic, rule-based extraction (no LLM key). Covers offers, counteroffers, acceptance, rejection, cancellation,
  quantity changes, multiple products, English and common Hinglish words and number words. It will miss phrasings outside
  those patterns; several products in one sentence without separators are matched heuristically; "1 kg 500 g" is not summed.
- Meeting extraction (summary, decisions, action items, open questions) is rule-based and extractive, not generative.

## Business platform
- Payments, delivery, suppliers, GST invoices: not built (out of scope).
- Customer records: a name on the order only.
- One owner role per business plus "staff" in the schema; no staff UI.
- Decisions older than 48 hours become stale on confirm and must be edited or rejected.

## Operations
- Live audio streams live in one API process; a restart loses in-flight audio (reported to the page).
- Live transcription can't run on the Render free instance (measured CPU deficit). Run the API locally for the demo.
- The web app (`apps/sunday`) has not been deployed anywhere.

## Security (from the review, see docs/sunday/SECURITY_REVIEW.md)
- Business isolation is enforced in every API query (tested), not yet by per-request database RLS; some child tables use
  single-column foreign keys rather than composite (business_id, id) ones.
- Live capture capacity is server-wide, not per business. Product price and availability edits are not yet in an audit log.
- Any member of a business (owner or staff) can confirm, edit or reject a sale decision; only the owner edits the catalogue,
  restocks and enrols the shopkeeper's voice.
- A counter conversation holds at most 200 statements; each statement is analysed on its first 300 characters.

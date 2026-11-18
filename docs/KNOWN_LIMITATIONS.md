# Kaira: known limitations (honest)

> Sunday was renamed Kaira on 2026-11-18 ("Kaira — Your AI Business Companion"). Only the product name changed: code identifiers such as `apps/sunday`, `/api/sunday`, `SUNDAY_*` and `docs/sunday/` keep their names (docs/sunday/KAIRA_RENAME.md).

## Speech and voice
- **Speech recognition**: real recognition is local Whisper (`faster_whisper`, `tiny.en`), English only. Verified on
  Windows SAPI **synthesized** speech through the live endpoints; never on a real person, real shop noise or a real microphone.
  Hindi/Hinglish speech needs Sarvam (no key yet) or a multilingual model; the extractor itself understands Hinglish text.
- **Sarvam**: implemented against the documented API (docs.sarvam.ai: `saaras:v4` default, auto-detect / te-IN / en-IN / hi-IN,
  30 s per request) and tested against a mock HTTP server only. **Not verified live (no key).** Telugu-English code-mix
  accuracy, rate limits, latency and pricing are unverified. See `docs/sunday/SARVAM.md`.
- **Development adapter** (`dev_fixture`): returns scripted lines, it does not recognise speech. Labelled everywhere,
  refused in production.
- **Speaker identification** (`mfcc-vq-v2`, pure numpy) is still demo-grade. On a **synthetic** evaluation set (two Windows
  TTS voices with noise/distance degradations, 1,280 trials, reproduced): shopkeeper → shopkeeper 323, → unknown 317,
  → customer 0; customer → shopkeeper **0**, → unknown 195, → customer 445. Near-voice stress set: 0 false identifications of
  768, but thresholds were tuned while looking at that set. Under 0.35 s of voice or very noisy audio → Unknown (by design).
  Through the real pipeline, all 8 synthesized dialogue turns got the right role. **No real people were evaluated; no
  real-world accuracy is claimed.** See `docs/sunday/SPEAKER_EVAL.md`.
- **No diarisation**: speaker roles come from the enrolled-voice comparison per speech segment, not from separating
  overlapping voices.
- Not tested: Safari, Firefox, mobile, Bluetooth headsets, long sessions with real audio.

## Conversation understanding
- Deterministic, rule-based extraction (no LLM key). 184 tests incl. 14 scenarios (`docs/sunday/NEGOTIATION_EVAL.md`):
  corrections, quantity changes, bundles (split stated as proposed, not agreed), discount asks, unclear prices, overlapping
  customers, "not available", customers leaving. Turns naming no product attach to the most recent open negotiation;
  unknown products are reported as unresolved, never invented; "1 kg 500 g" is not summed.
- Meeting extraction is rule-based (`rule-based-v2`): owners only with evidence, cross-meeting links by shared topic words.
  An optional local LLM may rewrite the summary only; it is off by default and labelled when used.

## Business platform
- Payments, delivery, GST invoices: not built (out of scope). Suppliers exist for purchase-order drafts (synthetic in the demo); Kaira never contacts them.
- Customer records: a name on the order only.
- One owner role per business plus "staff" in the schema; no staff UI.
- Decisions older than 48 hours become stale on confirm and must be edited or rejected.

## Operations
- Live audio streams live in one API process; a restart loses in-flight audio (reported to the page).
- Live transcription can't run on the Render free instance (measured CPU deficit). Run the API locally for the demo.
- The web app (`apps/sunday`) has not been deployed anywhere (deployment guide: docs/sunday/FINAL_DEPLOYMENT_GUIDE.md).

## Security (final: docs/sunday/FINAL_SECURITY_REVIEW.md)
- Business isolation is enforced in every API query AND by per-transaction database row-level security (fail-closed),
  with composite (business_id, id) foreign keys. The worker's job table is readable unscoped (ids and counters only).
- Live capture has a server-wide cap and a per-business cap. Price/availability edits are audited (product history).
- Any member of a business (owner or staff) can confirm, edit or reject a sale decision; only the owner edits the catalogue,
  restocks and enrols the shopkeeper's voice.
- A counter conversation holds at most 200 statements; each statement is analysed on its first 300 characters.

## Final build additions (2026-11-16)
- Multilingual negotiation (Telugu, Hindi, code-mixed) is rule-based: time words and the verb "do" are handled, but the
  vocabulary is finite (e.g. "hafta", "mahina" are not time words yet; "55 minute mein dunga" drops the 55).
- Analytics/reasoning on demo businesses are labelled synthetic; customers are not identified at the counter, so
  "which customers negotiate" is answered honestly as unknown.
- Capacity: one API process measured at ~35 req/s with 0 errors; a free instance handles about 4 live streams (estimate).

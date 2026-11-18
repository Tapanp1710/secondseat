# Kirana: real-world validation

> Sunday was renamed Kaira on 2026-11-18 ("Kaira — Your AI Business Companion"). Only the product name changed: code identifiers such as `apps/sunday`, `/api/sunday`, `SUNDAY_*` and `docs/sunday/` keep their names (docs/sunday/KAIRA_RENAME.md).

> **These tests have NOT been performed. No real participant has been recorded. Results must not be claimed until
> they are performed** with consenting participants and the filled-in sheets exist. All thresholds below are
> **proposed** until the owner confirms them in writing.

**Status (2026-11-16): NOT YET PERFORMED.** No consenting speakers, real shop recordings or Sarvam key were available
to Phase 2, so no real-world metric exists yet. The protocol, the measuring tool and the pass criteria below are ready;
the only numbers in this file are labelled synthetic or reference-only and are **not** real-world evidence.

## 1. Tooling (built and tested in Phase 2)
| Tool | What it does | Tests |
|---|---|---|
| `scripts/sarvam_probe.py clip.wav ...` | Authenticated Sarvam request(s) with the API's own client: outcome, detected language, latency, transcript; plus one invalid-key request to confirm rejection. Key read from the environment, never printed. | `test_validate_recordings.py` (local fake server: wiring only) |
| `scripts/validate_recordings.py MANIFEST --provider sarvam --allow-remote --out DIR` | Runs consented recordings through the real pipeline (provider → `live.role_for` voice roles → `negotiation.analyse`) and scores WER/CER per language, segment latency, speaker confusion, and product/quantity/price/state per expected sale, plus **extra agreed sales** (false proposals). Each session also runs on the human reference text with true roles ("oracle"), so an error is attributed to transcription/speaker ID or to the extractor. Refuses sessions without `"consent": true` and remote providers without `--allow-remote`. | 7 tests |
| `docs/sunday/validation/manifest.example.json` | Manifest format, with reference-only Telugu/Hindi/English sessions and one synthesized session | — |

## 2. Protocol for a session
Step-by-step, printable versions for a non-technical owner are in [acceptance/](acceptance/README.md): shopkeeper
procedure (setup, enrolment, microphone placement, start/stop), customer consent (verbal script in English, Hindi and
Telugu, counter notice, opt-out, what is stored), 18 scenario sheets (including "Not agreed", price revision →
"needs clarification" → re-acceptance, "wait, 40 now", walk-away, unknown speakers), the checks before confirming a
card, stock and revenue reconciliation with a worked example, the error form, and the results / pass-fail sheet with
the exact `validate_recordings.py` commands. The summary below is unchanged.

1. Consent: every speaker agrees, in writing or recorded, to being recorded and to the audio being sent to Sarvam for
   transcription. Customers at a real counter are told before speaking; anyone who declines is not recorded.
2. Record each turn as a separate 16-bit WAV (phone voice recorder → convert with `ffmpeg -i in.m4a -ac 1 -ar 16000 out.wav`),
   or one file per conversation (the harness segments it with the production VAD, but then speaker truth is not scored).
   Record 15–30 s of the shopkeeper alone for enrolment.
3. Write the reference transcript of each turn **as the provider writes it**: numerals for prices (`55`, not "fifty five")
   and the script you expect (Telugu script vs romanised). WER penalises spelling differences: the synthesized run below
   lost most of its 33% WER to "55" vs "fifty five".
4. Write the expected sale(s): product as in the catalogue, `qty_milli`, `price_paise` (per unit), state.
5. Keep recordings outside the repository; delete them when the evaluation is done unless participants agreed otherwise.
   Never commit recordings, real manifests, filled consent forms or real transcript excerpts to git. Raw audio is not
   stored by Kaira; transcripts are (see acceptance/DATA_HANDLING.md for retention and deleting the test business).

## 3. Matrix to cover (minimum 20 negotiations per language before real use)
| Dimension | Values |
|---|---|
| Language | Telugu, Hindi, English, Telugu-English mixed |
| Environment | quiet; normal shop; background conversation; road noise |
| Distance | 0.5 m; 1–2 m; phone on the counter |
| Speed / accent | slow, fast; at least 3 different speakers per language |
| Content | quantity change; multiple products; correction ("no, 2 kg"); discount; refusal; ambiguous price; incomplete (customer leaves); time words ("wait two minutes"); similar-sounding voices |

## 4. Pass criteria (proposed; owner to confirm)
| Metric | Threshold |
|---|---|
| Customer turns labelled shopkeeper | **0** (stop condition) |
| Extra AGREED sales (no sale happened) | **0** (stop condition) |
| Agreed price correct, where a price was agreed | ≥ 90% (pipeline); oracle ≥ 97% |
| Quantity correct | ≥ 90% |
| Product correct | ≥ 95% |
| CER per language | report only for the first round; it sets the baseline |
| Segment latency (speech end → transcript) | p95 ≤ 3 s on the deployed API |

### 4a. Complete acceptance criteria (added in the next execution mission; proposed, owner to confirm)
Every threshold applies **per language** (Telugu, Hindi, English, Telugu-English code-mixed), not only pooled, with at
least 20 negotiations per language. A missed agreement counts as wrong in every accuracy figure.
| Area | Metric (how measured) | Threshold |
|---|---|---|
| Transcription | CER per language (`validate_recordings.py`, `wer_cer` by language); references written the way the provider writes numbers (D-09) | baseline in round 1; round 2 must not be worse than round 1 by > 5 points |
| Code-switching | price, quantity and product accuracy on the code-mixed sessions alone | same thresholds as single-language |
| Speaker identification | customer turns labelled shopkeeper (`customer_labelled_shopkeeper`) | **0** (stop condition) |
| Speaker identification | shopkeeper turns labelled customer (confusion `shopkeeper->customer` / shopkeeper turns) | ≤ 5% (labelling "unknown" is acceptable; it never executes) |
| Negotiated price | agreed price correct / agreements in the reference (pipeline) | ≥ 90%; oracle ≥ 97% |
| Quantity / product | correct / expected sales | ≥ 90% / ≥ 95% |
| Agreement detection | agreements found / agreements in the reference (recall) | ≥ 90% |
| False transactions | extra AGREED sales where none happened (`extra_agreed`), incl. the time-word, refusal and "customer leaves" cases | **0** (stop condition) |
| Agreement vs completed sale | stock or revenue changed without a shopkeeper confirmation (day-end stock count vs confirmed sales) | **0** (stop condition) |
| Duplicate execution | a confirmed sale applied twice (double-tap, retry after network loss) | **0** (stop condition) |
| Latency | speech end → transcript on screen, p95 (`latency` in the harness; on the deployed API) | ≤ 3 s |
| Latency | agreement spoken → pending decision card visible, p95 (stopwatch or timestamps in the UI) | ≤ 6 s |
| Latency | confirm tapped → stock and revenue updated, p95 | ≤ 2 s |

### 4b. Behaviours checked on screen (owner-approved product decisions; required in every case)
These are not numeric thresholds and the harness cannot see them; the observer checks them on the Decisions page
(scenarios K-09 to K-11 in acceptance/KIRANA_SCENARIO_SHEETS.md):
- A quoted price never accepted → a pending card labelled "Not agreed", quoted price and evidence kept, no sale, no
  stock or revenue change, explicit confirmation required.
- A price revised after agreement → the same card reopened as "needs clarification", the earlier approval invalid,
  the customer's acceptance of the new price required before it counts as agreed, shopkeeper confirmation before
  completion, the price history kept, no duplicate stock or revenue change; a confirmation of the old terms is refused.
- Ambiguity becomes a clarification item; unknown speakers stay unknown.

## 5. Transaction safety (automated evidence; real-world spot checks still required)
| Case | Automated evidence (synthetic) | Real-world check |
|---|---|---|
| Agreement without completed sale | integrity tests: agreement creates a pending decision only | count stock at day end |
| Confirmation without duplicate execution | idempotency-key and version tests | double-tap confirm on the phone |
| Edited terms | edit-then-confirm tests | shopkeeper edits price on the card |
| Stale pending decision | proposal TTL tests | leave one unconfirmed overnight |
| Concurrent conversations | isolation and integrity tests | two phones at once |
| DB failure / network loss / retry after timeout | failure-mode tests; client retries carry the same idempotency key | switch off Wi-Fi mid-confirm, retry |
| Unknown speaker decides | extractor caps confidence at 0.5 and notes "speaker of the decisive turn is uncertain"; still only a pending decision | — |

## 6. Results so far (NOT real-world)
`scripts/validate_recordings.py docs/sunday/validation/manifest.example.json --provider faster_whisper`, 2026-11-16:
| Session | Kind | Result |
|---|---|---|
| ref-en-1, ref-hi-1, ref-te-1 | human-written reference text, no audio | product, quantity and agreed price correct (3/3) |
| ref-en-wait | reference text, time-word trap | no agreed sale (correct) |
| synth-clear | SYNTHESIZED voices, local Whisper tiny.en | Potatoes, 1 kg, ₹55 agreed (correct); WER 0.33 (mostly "55" vs "fifty five"); latency p50 631 ms / p95 2449 ms on a laptop |

Real-world rows are added here when sessions are run: date, device, place, speakers (no names), language, condition,
the harness summary table, and every wrong or missed sale listed individually.

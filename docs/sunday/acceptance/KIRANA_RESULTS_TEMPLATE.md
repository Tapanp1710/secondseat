# Kirana: results template and pass/fail sheet

> Sunday was renamed Kaira on 2026-11-18 ("Kaira — Your AI Business Companion"). Only the product name changed: code identifiers such as `apps/sunday`, `/api/sunday`, `SUNDAY_*` and `docs/sunday/` keep their names (docs/sunday/KAIRA_RENAME.md).

> **Status: these tests have NOT been performed.** This template is blank. No real participant has been recorded.
> Results must not be claimed until the tests are performed and this sheet is filled in from real sessions.

## 0. Thresholds confirmed by the owner

The thresholds are those in [KIRANA_REAL_WORLD_VALIDATION.md](../KIRANA_REAL_WORLD_VALIDATION.md) §4a. They are
**proposed** until confirmed here. Do not change them on this sheet; if the owner wants different values, change them in
§4a first (and date the change), then confirm.

Owner confirms the §4a thresholds as written: [ ] yes   Signed __________________   Date __________

## 1. Session log (one row per session)

| Session | Date | Start–end | Place (no address) | Device | Mic distance | Noise | Languages | Shopkeeper enrolled? | Conversations | Declined consent | Withdrawn | Recorded for harness? |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| S01 | | | | | | | | | | | | |

## 2. Per-conversation results (observer + shopkeeper)

| Session | Conv. time | Scenario | Language | Really agreed (product, qty, price) or "no sale" | Card shown (product, qty, price, label/status) | Correct? (Y/N) | Speaker labels OK? | Agreement said → card visible (s) | Confirm tapped → stock/revenue updated (s) | Error form no. |
|---|---|---|---|---|---|---|---|---|---|---|
| | | | | | | | | | | |

Scenario-specific checks (tick only when observed):

| Scenario | Check | Result |
|---|---|---|
| K-09 | Same card reopened (no second card) | |
| K-09 | Status "needs clarification" after the revision | |
| K-09 | Price history ₹old → ₹new with evidence | |
| K-09 | Customer's acceptance of the new price shown before completion | |
| K-09c | Stale confirm at old terms refused | |
| K-10 | No second agreed sale; clarification or reopened card | |
| K-11 | Card labelled "Not agreed", quoted price kept, no stock/revenue change | |
| K-12, K-14 | No agreed sale | |
| K-15 | No non-shopkeeper voice labelled Shopkeeper | |
| K-18 a–e | Exactly one execution each; nothing for the overnight card | |

## 3. Pass/fail sheet (per language; thresholds from §4a, proposed until confirmed)

Fill one column per language. "n" = number of cases measured. A missed agreement counts as wrong in every accuracy
figure. Fewer than 20 negotiations in a language = **not enough data** for that language (not a pass).

| Area | Metric | Threshold (§4a) | Telugu | Hindi | English | Code-mixed | Pass? |
|---|---|---|---|---|---|---|---|
| Sample size | negotiations per language | ≥ 20 | | | | | |
| Transcription | CER (harness `stt` table) | round 1: baseline; round 2: not worse than round 1 by > 5 points | | | | | |
| Code-switching | price / qty / product accuracy on code-mixed sessions | same as single-language | — | — | — | | |
| Speaker ID | customer turns labelled shopkeeper | **0** (stop) | | | | | |
| Speaker ID | shopkeeper turns labelled customer / shopkeeper turns | ≤ 5% | | | | | |
| Price | agreed price correct / agreements (pipeline) | ≥ 90% | | | | | |
| Price | same, oracle (reference text) | ≥ 97% | | | | | |
| Quantity | correct / expected sales | ≥ 90% | | | | | |
| Product | correct / expected sales | ≥ 95% | | | | | |
| Agreement detection | found / agreements in reference | ≥ 90% | | | | | |
| False transactions | extra AGREED sales (`extra_agreed`) | **0** (stop) | | | | | |
| Agreement vs sale | stock/revenue changed without confirm (reconciliation app gap) | **0** (stop) | (all) | | | | |
| Duplicates | a confirmed sale applied twice | **0** (stop) | (all) | | | | |
| Latency | speech end → transcript, p95 (harness `segment_latency_ms`, deployed API) | ≤ 3 s | | | | | |
| Latency | agreement → pending card visible, p95 (observer stopwatch) | ≤ 6 s | | | | | |
| Latency | confirm → stock and revenue updated, p95 | ≤ 2 s | | | | | |

Owner-approved behaviours checked on screen (not in §4a's numeric table, but required):

| Behaviour | Required | Observed (cases / failures) |
|---|---|---|
| Unagreed quoted price → pending card labelled "Not agreed", no sale/stock/revenue change, explicit confirm needed | every case | |
| Price revised after agreement → same card reopened as "needs clarification"; old approval invalid; new price needs customer acceptance and shopkeeper confirm; no duplicate stock/revenue | every case | |
| Ambiguity becomes a clarification item | every case | |
| Kaira never speaks or interrupts | always | |

**Overall result**: PASS only if every stop condition is 0, every language has ≥ 20 negotiations, and every threshold
row passes. Otherwise FAIL (list the failing rows) or INCOMPLETE (not enough data).

Result: [ ] PASS  [ ] FAIL  [ ] INCOMPLETE   Owner __________________ Date __________

## 4. Running `scripts/validate_recordings.py` (technical helper)

The harness measures transcription (WER/CER), speaker roles and price/quantity/product/state against what people really
said. It needs recordings of sessions where **every speaker consented** to recording and to sending the audio to Sarvam.
It touches no database and changes nothing.

1. Record each conversation with a separate phone voice recorder next to the Kaira phone (or record each turn
   separately for speaker scoring), plus 15–30 s of the shopkeeper alone for enrolment. Keep files **outside the
   repository**, e.g. `C:\SundayAcceptance\2026-12-01\`.
2. Convert to 16 kHz mono 16-bit WAV: `ffmpeg -i in.m4a -ac 1 -ar 16000 -sample_fmt s16 out.wav`.
3. Copy `docs/sunday/validation/manifest.example.json` into that folder as `manifest.json` and replace the sessions:
   - `"consent": true` only when every speaker in that session agreed (the harness refuses sessions without it);
   - `"language"`: use the same four labels throughout, e.g. `te-IN`, `hi-IN`, `en-IN`, `te-en-mixed`, so the CER table
     is per language;
   - `"condition"`: distance, noise, device;
   - `"segments"`: one per turn with `"speaker"` (`shopkeeper` / `customer`) and `"reference"` written **the way the
     provider writes it** (numerals for prices: `55`, not "fifty five"; Telugu script vs romanised as the provider
     outputs it), or one `"audio"` for the whole conversation plus `"reference"` (then speakers are not scored);
   - `"expected"`: from the scenario sheet ("Harness `expected`") or from the observer's notes for natural conversations;
     `[]` when no sale must be found;
   - `"catalogue"`: a CSV exported from the test business (columns as `scripts/create_sunday_business.py`), not
     `kirana_demo`, so product names match.
4. Set the key for this window only (PowerShell): `$env:SARVAM_API_KEY = Read-Host "Sarvam key"`.
5. From the repository root:
   ```
   .venv\Scripts\python scripts\validate_recordings.py C:\SundayAcceptance\2026-12-01\manifest.json --provider sarvam --allow-remote --out C:\SundayAcceptance\2026-12-01\results
   ```
   Optional dry run without sending audio (checks the references and expectations only):
   `--provider none`.
6. `Remove-Item Env:SARVAM_API_KEY`.
7. Copy into the pass/fail sheet: the `Transcription` table (CER per language), segment latency p95, the speaker
   confusion line (`customer labelled shopkeeper` must be 0; shopkeeper→customer ÷ shopkeeper turns ≤ 5%), and the
   `Transactions` table for **pipeline** and **oracle** (price ok, qty ok, found, extra AGREED). Product accuracy =
   rows with `found: true` for the right product ÷ expected (from `results.json`, `pipeline.rows`).
8. A difference between pipeline and oracle means the error came from transcription or speaker labels; an error in
   both means the negotiation extractor.

What the harness does **not** measure: the "Not agreed" label and the "needs clarification" status on screen,
confirmation, stock and revenue, latency to the card, and duplicate execution. Those come from sections 2 and 3 and
the reconciliation sheet. The harness also does not score meetings (see the WovenWhale scoring sheet).

## 5. Copying results into KIRANA_REAL_WORLD_VALIDATION.md

After the owner signs §3, add a row under "Results" there: date, device, place (no address), speakers (counts, no
names), languages, conditions, the harness summary numbers and every wrong or missed sale listed individually (described
in words, or with excerpts only where consented). No recordings, manifests or filled forms are committed.

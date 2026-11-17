# Sunday: final product status

Date 2026-11-17, after round 3 (final product completion). Branch `hackathon/sunday-autonomous-build`.
Feature classification: FINAL_ACCEPTANCE_MATRIX.md. Test evidence: FINAL_TEST_REPORT.md. How the work was done:
FINAL_EXECUTION_REPORT.md.

## 1. Readiness assessment

Sunday is **not production-ready**, and it has **not been validated in the real world**.

What is true:
- Both demonstration businesses complete their full workflows **on an isolated local stack** with synthetic inputs.
  - **Kirana:** listen at the counter, negotiate in Telugu, Hindi, English or a mix, then get a pending decision. Confirm
    (with the exact terms), edit, clarify, defer or reject it. A sale changes stock and revenue exactly once.
  - **WovenWhale:** record, upload or type a meeting. Get decisions with a lifecycle, action items, owners, deadlines
    and evidence. These go into memory and answer questions with sources.
- Every round-3 change has regression tests, and an independent QA pass reviewed the integrated branch.

What is not true yet:
- No real shop, meeting or participant has been used.
- Sarvam (transcription and diarisation) and any real LLM have only been exercised with mocks.
- Nothing is deployed. DEPLOYMENT_APPROVAL_CHECKLIST.md is unchanged and not approved.
- Two engineering targets are not met on the independent blind set: meeting decision recall, and Hindi/Telugu
  question routing (§3).

## 2. Owner-approved product decisions (implemented)

| # | Decision | Implementation |
|---|---|---|
| 1 | A price quoted but never agreed stays a pending decision marked **Not agreed** | `agreement = "not_agreed"`, "Not agreed: …" label, quoted price and evidence kept; confirming needs the exact product, quantity, price and total (422 `terms_required` otherwise); no stock or revenue change before confirmation |
| 2 | A price revised after an agreement needs new explicit acceptance | the same decision is reopened (new version, `needs_clarification`, `agreement = "revised_unaccepted"`); every earlier approval is refused; it **cannot be confirmed** (409 `revision_not_accepted`) until the customer accepts in the conversation; full price history kept; a revision after a completed sale changes nothing and is recorded as a clarification |
| 3 | Reorder: 14 days of demand, at least twice the low-stock level | one calculation (`analytics.reorder_plan`) for Insights, Ask, purchase-order proposals and approval revalidation. Order = max(14-day demand, 2 × level) − usable stock − confirmed incoming, never negative, rounded up to pack size. Defaults are configurable per business and per product. Every recommendation explains its inputs. Usable stock = stock (Sunday has no reservations). Confirmed incoming = 0, because purchase orders are drafts only, never sent or received. With no history, the 2 × level fallback is used and says so |
| 4 | Request body limit 1 MB | 1 MiB default (`MAX_REQUEST_BYTES`), larger caps only on validated audio-upload and import routes (25 MB upload limit kept), a JSON 413 readable by clients, nothing truncated; a reverse-proxy limit is documented for deployment (FINAL_DEPLOYMENT_GUIDE.md) |

## 3. Engineering targets and measured results

All figures are **synthetic**. The honest measure is the round-3 **blind set**: 20 meetings, 25 negotiations and 160
questions, written by a separate author who never read the code, before any round-3 change was merged. It was
scored three times, in aggregate only: before, after wave 1, and final. It was never used for tuning.

| Measure | Before (c90a90e) | Final | Target | Met |
|---|---|---|---|---|
| Meeting decisions: precision | 0.333 | **0.917** | ≥ 0.90 | yes |
| Meeting decisions: recall | 0.176 | **0.647** | ≥ 0.80 | **no** |
| Action items: precision / recall | 0.929 / 0.897 | **1.000 / 0.931** | ≥ 0.90 / 0.90 | yes |
| Withdrawn decisions still current | 5 | **1** | 0 | **no** |
| Invented owners / deadlines | 0 / 0 | **0 / 0** | 0 | yes |
| Negotiations | 18/25 | **22/25** | — | — |
| Hindi/Telugu/English questions | 126/160 (78.8%) | **150/160 (93.75%)** | ≥ 95% | **no** |
| Questions routed confidently to the wrong function | 21 | **4** | as low as possible | — |

**Independent development data.** A second outside author wrote 30 meetings, 240 questions and 40 negotiations. The
improvement agents first measured the existing code on it:
- meeting decisions P 0.70 / R 0.32;
- questions 83.8%;
- negotiations 72.5%.

They then held back a third of it as a check set:
- meeting decisions on the check set rose only from P 0.33 / R 0.14 to P 0.50 / R 0.29;
- questions on the check set rose from 85% to 87.5%.

Development sets now score near 100%, but that reflects tuning, not generalisation.

## 4. Remaining engineering work (local; no owner input needed; not done)

1. **Meeting decisions on unseen phrasing.** This is the weakest area: blind recall is 0.647, and one withdrawn
   decision is still current. The extractor is rule-based (dialogue acts plus a lifecycle state machine). Closing the
   gap probably needs a learned classifier trained on reviewed real meetings, or many more independently written
   examples.
2. **Hindi/Telugu question routing.** It reaches 93.75% on the blind set (romanised Hindi 24/30 is the weakest), with
   4 questions confidently routed to the wrong function. It relies on a curated vocabulary, not translation.
3. **Negotiations.** 3 of the 25 blind negotiations fail. The case IDs are recorded in
   `test_sunday_r3_blind3_eval.py` and were not examined, to keep the set clean.
4. Insights and Ask list products using a 5-day horizon; the proactive alert uses `low_stock_days_cover` (default 3).
   The quantities are identical, but which products are listed can differ.
5. The demo seed has no staff account, so the browser checks the owner-only redaction action with a simulated role.
   The API's 403 for staff is covered by backend tests.

## 5. Decisions still open for the owner (new, not covered by the four approved decisions)

- A memory that a person marked "verified" is not retired when a later re-analysis withdraws the decision behind it.
  Should it be?
- Bundles: an accepted bundle is labelled agreed, although its per-product split is only proposed. Should bundles also
  require explicit terms?
- The Insights/Ask listing horizon (5 days) and the proactive alert threshold (3 days of cover): unify them or keep both?
- Confirm the proposed real-world acceptance thresholds (KIRANA_REAL_WORLD_VALIDATION.md §4a,
  WOVENWHALE_REAL_WORLD_VALIDATION.md) and choose a retention period (`SUNDAY_TRANSCRIPT_RETENTION_DAYS`).

## 6. Owner-dependent items (each blocks exactly this)

| Item | What it blocks |
|---|---|
| A Sarvam key with a usage limit, provided securely (never in chat) | Live Sarvam transcription and diarisation accuracy; the CER comparison of the new resampler on real recordings (SARVAM.md procedure) |
| An optional LLM key | Live LLM wording; Sunday works fully without one |
| Consenting shop staff, customers and meeting participants | All real-world validation. Protocols, consent scripts and scoring sheets are ready in `docs/sunday/acceptance/` |
| Native Hindi and Telugu reviewers | Review of the curated vocabulary, consent translations and Telugu negotiation forms |
| Hosting, CI visibility and deployment authorisation (a separate future phase) | Any hosted operation; GitHub CI on these commits has not been read from this environment |

## 7. Known limitations (by design or measured)

- **Raw audio is never stored.** If transcription fails for a segment, those words are lost. An error is reported and
  nothing is invented.
- Uploaded meetings without verified speaker separation use "Unknown speaker". An agreement from an unidentified
  speaker cannot ratify a proposal.
- Hindi/Telugu understanding is curated vocabulary plus normalisation, not translation.
- Speaker identification has only been measured on synthetic voices. The new resampler was not re-measured against
  the speaker thresholds.
- Consent withdrawal (`POST …/conversations/{cid}/redact`) removes one conversation's words everywhere they were copied.
  It keeps speaker labels, owners, due dates, decision terms and the owner-typed title. Business records are unchanged.
- The Vercel request-body limit (documented as 4.5 MB for Functions) may apply to uploads through the web app. This
  must be checked on the account before deployment.

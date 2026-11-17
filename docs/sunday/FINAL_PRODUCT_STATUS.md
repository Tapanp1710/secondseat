# Sunday: final product status

Date 2026-11-17, after round 4 (acceptance gap closure); round 3 was the final product completion. Branch `hackathon/sunday-autonomous-build`.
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
- Every round-3 and round-4 change has regression tests, and an independent QA pass reviewed each integrated branch.

What is not true yet:
- No real shop, meeting or participant has been used.
- Sarvam (transcription and diarisation) and any real LLM have only been exercised with mocks.
- Nothing is deployed. DEPLOYMENT_APPROVAL_CHECKLIST.md is unchanged and not approved.
- On a new held-out set written during round 4 (blind4), three targets are still not met: meeting decision recall and
  precision, action recall, and question routing. Blind set 3 now scores 100%, but it was used for development in
  round 4, so that is not evidence of generalisation (§3).

## 2. Owner-approved product decisions (implemented)

| # | Decision | Implementation |
|---|---|---|
| 1 | A price quoted but never agreed stays a pending decision marked **Not agreed** | `agreement = "not_agreed"`, "Not agreed: …" label, quoted price and evidence kept; confirming needs the exact product, quantity, price and total (422 `terms_required` otherwise); no stock or revenue change before confirmation |
| 2 | A price revised after an agreement needs new explicit acceptance | the same decision is reopened (new version, `needs_clarification`, `agreement = "revised_unaccepted"`); every earlier approval is refused; it **cannot be confirmed** (409 `revision_not_accepted`) until the customer accepts in the conversation; full price history kept; a revision after a completed sale changes nothing and is recorded as a clarification |
| 3 | Reorder: 14 days of demand, at least twice the low-stock level | one calculation (`analytics.reorder_plan`) for Insights, Ask, purchase-order proposals and approval revalidation. Order = max(14-day demand, 2 × level) − usable stock − confirmed incoming, never negative, rounded up to pack size. Defaults are configurable per business and per product. Every recommendation explains its inputs. Usable stock = stock (Sunday has no reservations). Confirmed incoming = 0, because purchase orders are drafts only, never sent or received. With no history, the 2 × level fallback is used and says so |
| 4 | Request body limit 1 MB | 1 MiB default (`MAX_REQUEST_BYTES`), larger caps only on validated audio-upload and import routes (25 MB upload limit kept), a JSON 413 readable by clients, nothing truncated; a reverse-proxy limit is documented for deployment (FINAL_DEPLOYMENT_GUIDE.md) |

## 3. Engineering targets and measured results

All figures are **synthetic**. Two sets matter:
- **blind3** (round-3 blind set, 20 meetings / 25 negotiations / 160 questions). At the start of round 4 its failures
  were analysed in the open and fixed by class, so it became **development data**. Its scores below show the
  specific failures are fixed, not that the fixes generalise.
- **blind4** (new held-out set: 20 meetings with 34 gold decisions, 25 negotiations, 160 questions). A separate author
  wrote it during round 4 without reading any code, test or other fixture. It was scored in aggregate only: once
  before round 4 (30b8f7c) and on the merged and final code. Nothing was changed in response to its numbers. **This is
  the honest measure.**

| Measure | Target | blind3 before → after (dev) | **blind4 before → after (held-out)** | Met on blind4 |
|---|---|---|---|---|
| Meeting decisions: precision | ≥ 0.90 | 0.917 → 1.000 | 0.833 → **0.895** | **no** (17 of 19) |
| Meeting decisions: recall | ≥ 0.80 | 0.647 → 1.000 | 0.147 → **0.500** | **no** (17 of 34) |
| Action items: precision / recall | ≥ 0.90 / 0.90 | 1.000 / 0.931 → 1.000 / 1.000 | 0.895 / 0.607 → **0.900 / 0.643** | precision yes, **recall no** |
| Withdrawn decisions still current | 0 | 1 → 0 | 1 → **0** | yes |
| Invented owners / deadlines | 0 | 0 / 0 → 0 / 0 | 0 / 0 → **0 / 0** | yes |
| Deadlines recall | — | 1.0 → 1.0 | 0.75 → 0.882 | — |
| Open questions: precision / recall | — | 0.90 / 0.818 → 1.0 / 1.0 | 0.778 / 0.778 → 0.833 / **0.556** | recall fell |
| Negotiations | 25/25 if achievable | 22/25 → **25/25** | 19/25 → **19/25** | — |
| Questions (6 language families) | ≥ 95% | 150/160 → 160/160 | 138/160 (86.3%) → **147/160 (91.9%)** | **no** |
| Questions routed confidently wrong | as low as possible | 4 → 0 | 11 → 8 | — |

blind4 questions by family, before → after: en 14 → 18/20, hi-deva 27 → 29/30, hi-rom 25 → 26/30, mix 17 → 18/20,
te-rom 27 → 28/30, te-tel 28 → 28/30. No family regressed.

**Generalisation evidence from development data (first score of each new set, before it was used for tuning):**
- Meetings: three further independently written sets (dev7–dev9) each scored decision recall of about 0.40 at first
  sight (P 0.86–0.90), against about 0.10 on the round-3 code. blind4 (0.50) agrees.
- Questions: dev6 parts written after earlier fixes scored 54/67 and 34/53 at first sight; fresh plain-English
  phrasing generalises least.
- Negotiations: the Kirana fixes target classes (shared "both" prices, bundles inside multi-price turns, retraction
  after agreement, acceptance before products) that blind4 evidently exercises little: 19/25 before and after.

## 4. Remaining engineering work (local; no owner input needed; not done)

1. **Meeting decisions on unseen phrasing** (blind4 R 0.50, P 0.895; actions R 0.643; open-question recall 0.556).
   The extractor is rule-based (dialogue acts plus a lifecycle state machine). Each new author brings phrasings the
   rules have not seen, and three independent sets show first-sight recall levelling off around 0.40–0.50. Reaching
   0.80 probably needs a learned or local-model decision classifier, with the rules kept as a precision guard and
   trained or checked on reviewed real meetings. That is a design change and was not made this round.
2. **Question routing** (blind4 91.9%, 8 confidently wrong). Routing is cue-based over a curated vocabulary; plain
   English paraphrases are the weakest. Known older misroutes: "Recipe for dal makhani?" (a catalogue product match
   overrides the out-of-scope check), "What time does the bank close today?" and "What should I cook for dinner
   today?" (today's-attention answer).
3. **Negotiations** (blind4 19/25). Known open cases, all older than round 4: a price before a "do you want salt
   also?" offer attaches to the next product named; "ok 90 for milk and bread" (price before products) is not
   recognised as a bundle; "ok 55" after two products were priced in one turn is matched to the last-touched product;
   "rehne do" with several open items cancels only the latest.
4. **Meeting extraction speed.** Round 4 added about 30 patterns: a 1000-utterance meeting now takes about 0.4 s
   (0.22 s before) on the development machine. The 1.0 s performance test passed in every full run, but the QA agent
   saw it exceed 1.0 s in 3 of 4 isolated runs on a loaded machine. An optimisation pass (keyword prefilters) is needed.
5. Older meeting precision cases: "Agreed, totally." after a plain statement becomes a decision; a third person's
   "Wait, no, I disagree" after "Sounds good" leaves the decision accepted; "I'll probably look at…" becomes a task.
6. Insights and Ask list products using a 5-day horizon; the proactive alert uses `low_stock_days_cover` (default 3).
   The quantities are identical, but which products are listed can differ.
7. The demo seed has no staff account, so the browser checks the owner-only redaction action with a simulated role.
   The API's 403 for staff is covered by backend tests.

## 5. Decisions still open for the owner (new, not covered by the four approved decisions)

- A memory that a person marked "verified" is not retired when a later re-analysis withdraws the decision behind it.
  Should it be?
- Bundles: an accepted bundle is labelled agreed, although its per-product split is only proposed. Should bundles also
  require explicit terms?
- Conditional commitments in meetings ("If the samples look good, we're going with Jaipur"): today they are not
  decisions (an existing rule). The blind4 author counted 3 conditional commitments as decisions. Which should it be?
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

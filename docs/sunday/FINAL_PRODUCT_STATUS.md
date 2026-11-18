# Kaira: final product status

> Sunday was renamed Kaira on 2026-11-18 ("Kaira — Your AI Business Companion"). Only the product name changed: code identifiers such as `apps/sunday`, `/api/sunday`, `SUNDAY_*` and `docs/sunday/` keep their names (docs/sunday/KAIRA_RENAME.md).

Date 2026-11-18, after round 5 (intelligence architecture and acceptance). Round 4 was acceptance gap closure; round 3
was the final product completion. Branch `hackathon/sunday-autonomous-build`.
Feature classification: FINAL_ACCEPTANCE_MATRIX.md. Test evidence: FINAL_TEST_REPORT.md. How the work was done:
FINAL_EXECUTION_REPORT.md.

## 1. Readiness assessment

Kaira is **not production-ready**, and it has **not been validated in the real world**.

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
- On blind set 5, a new held-out set scored once after the code was frozen, most accuracy targets are missed. Meeting
  decisions are P 0.783 / R 0.429, actions P 0.850 / R 0.654, negotiations 14/25 and questions 92.5%. Met: no
  withdrawn decision stays current, and no owner is invented. Development-set scores are near 100% and are not evidence
  of generalisation (§3).
- A local learned classifier was evaluated (§3.2). It helps question routing a little and is used there behind the
  rules. For meetings it is **off by default**, because it lowered precision on held-out sets.

## 2. Owner-approved product decisions (implemented)

| # | Decision | Implementation |
|---|---|---|
| 1 | A price quoted but never agreed stays a pending decision marked **Not agreed** | `agreement = "not_agreed"`, "Not agreed: …" label, quoted price and evidence kept; confirming needs the exact product, quantity, price and total (422 `terms_required` otherwise); no stock or revenue change before confirmation |
| 2 | A price revised after an agreement needs new explicit acceptance | the same decision is reopened (new version, `needs_clarification`, `agreement = "revised_unaccepted"`); every earlier approval is refused; it **cannot be confirmed** (409 `revision_not_accepted`) until the customer accepts in the conversation; full price history kept; a revision after a completed sale changes nothing and is recorded as a clarification |
| 3 | Reorder: 14 days of demand, at least twice the low-stock level | one calculation (`analytics.reorder_plan`) for Insights, Ask, purchase-order proposals and approval revalidation. Order = max(14-day demand, 2 × level) − usable stock − confirmed incoming, never negative, rounded up to pack size. Defaults are configurable per business and per product. Every recommendation explains its inputs. Usable stock = stock (Kaira has no reservations). Confirmed incoming = 0, because purchase orders are drafts only, never sent or received. With no history, the 2 × level fallback is used and says so |
| 4 | Request body limit 1 MB | 1 MiB default (`MAX_REQUEST_BYTES`), larger caps only on validated audio-upload and import routes (25 MB upload limit kept), a JSON 413 readable by clients, nothing truncated; a reverse-proxy limit is documented for deployment (FINAL_DEPLOYMENT_GUIDE.md) |
| 5 | Conditional decisions (round 5): "If the samples look good, we're going with Jaipur" | recorded as a conditional decision with the condition verbatim, the consequence and the speaker; never an accepted decision; dependent tasks `blocked` (never open or overdue, never in memory as facts); becomes accepted only when a later line (same or later meeting) states the condition is met **and** commits, with that evidence; `condition_failed` or `withdrawn` recorded with evidence; ambiguous confirmation → `needs_clarification`; satisfaction never inferred; redacting a confirming meeting reverts it. Migration 0038 |

## 3. Engineering targets and measured results (round 5, latest)

### 3.1 Held-out result: blind set 5
A separate author wrote blind set 5 from a written format specification. They never saw the code, the tests, the docs
or any earlier evaluation example. It has 24 meetings (42 gold decisions, 9 conditional, 52 actions), 25 negotiations
and 200 questions. It was scored **once**, after the code was frozen at c401835, under a protocol written before
scoring, and nothing was changed afterwards.

Two configurations were scored:
- **default:** the local encoder is available, the meeting proposer is off, and Ask uses rules first with a model layer;
- **rules-only:** `SUNDAY_EMBED=off`.

Meeting results were identical in both. The 95% confidence intervals use a meeting-level bootstrap for meetings and
Wilson intervals elsewhere.

| Measure | Target | blind5 (n) | 95% CI | Met |
|---|---|---|---|---|
| Meeting decisions: precision | ≥ 0.90 | **0.783** (18/23) | 0.63–0.93 | no |
| Meeting decisions: recall | ≥ 0.80 | **0.429** (18/42) | 0.29–0.60 | no |
| Actions: precision / recall | ≥ 0.90 / 0.90 | **0.850 / 0.654** (34/40, 34/52) | 0.74–0.94 / 0.49–0.81 | no |
| Withdrawn decisions still current | 0 | **0** | — | yes |
| Invented owners / deadlines | 0 / 0 | **0 / 1** | — | owners yes, **deadlines no** |
| Conditional decisions: precision / recall | — | 1.000 / 0.889 (8/8, 8/9) | — | — |
| Open questions: precision / recall | — | 0.296 / 0.615 | — | — |
| Negotiations | 25/25 | **14/25** (en 1/5, hi 3/4, hi-rom 2/4, mix 3/4, te 3/4, te-rom 2/4) | 0.37–0.73 | no |
| Questions | ≥ 95% | **185/200 = 92.5%** (rules-only 184/200) | 0.88–0.95 | no |
| Off-topic or ambiguous questions refused (no business tool, no figures) | — | 32/32 | — | — |
| Questions routed confidently wrong | low | 12 | — | — |

Questions by family (default): en 38/40, hi-deva 28/30, hi-rom 37/40, mix 28/30, te-rom 27/30, te-tel 27/30. The
weakest intent is attention_today (13/20).

There is no "before" score on blind set 5, because the protocol allowed exactly one scoring. Earlier code scored the
following at first sight on comparable independent sets:
- dev10, round-4 code: decisions P 0.478 / R 0.216, questions 77.5%, negotiations 16/30;
- blind4, round-3 code: decisions P 0.833 / R 0.147.

blind4 on the frozen round-5 code (aggregate only):
- decisions 0.895 / 0.500, unchanged from round 4;
- questions 152/160 = 95.0% — but the Ask agent ran the blind4 floor test while choosing its design, so this is
  weaker evidence;
- negotiations 24/25 — the negotiations are development data since round 5.

### 3.2 Classifier evaluation (development and validation data; no held-out claim)
- **Model:** intfloat/multilingual-e5-small (MIT), int8 ONNX, about 136 MB of files, running on CPU. On an
  i5-1135G7 with 2 threads: load 2.5 s, about 450 MB of extra memory, 3.6–8.4 ms per sentence. Output is
  deterministic, there are no network calls at run time, and any failure falls back to the rules (`encoder.py`,
  `apps/api/requirements-intel.txt`, which is not installed in production).
- **Meetings** (`MEETING_CLASSIFIER.md`): validation set dev10, decision P / R.
  - rules: 0.478 / 0.216;
  - n-gram head: 0.600 / 0.353;
  - embedding head: 0.889 / 0.314;
  - both heads: 0.808 / 0.412;
  - rules plus a gated proposer: 0.594 / 0.373.
  - In model mode, two held-out floors failed (holdout decision precision; blind4 open-question precision), so the
    proposer is **opt-in** (`SUNDAY_MEETING_ACTS=on`).
- **Questions** (`INTELLIGENCE_AND_REASONING.md`, Round 5), dev10 at first sight:
  - rules: 82.9%;
  - n-gram head: 87.5%;
  - encoder head: 86.2%;
  - selected vote: 88.8%.
  - The final design is rules first: the model settles only cases the rules leave open, and it can never override an
    out-of-scope, no-antecedent or other-party verdict.
- **Conclusion:** neither the learned layers nor the rule fixes generalise to a new author's phrasing well enough to
  reach the targets. The gains on development sets did not transfer to blind5.

## 3a. Round 4 measurements (history)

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

1. **Meeting extraction on unseen phrasing** (blind5 decisions R 0.429, P 0.783; actions R 0.654; open-question
   precision 0.296). Each new author's style defeats rules tuned on earlier authors.
   - A rules follow-up (branch `r5/meetfix`, kept locally and **not merged**) raised recall on untouched development
     halves (dev10B 0.222 → 0.444, dev11B 0.583 → 0.667).
   - But precision stayed about 0.62–0.67 there, and it failed the blind4 decision-precision floor (0.821 < 0.89).
   - The likely route is a larger, reviewed training corpus — ideally real meetings with consent — and a stronger model
     than e5-small with a linear head. Keep the rules as validators.
2. **Negotiations on unseen phrasing** (blind5 14/25, English 1/5). Every fix was by failure category on development
   data, yet first-sight scores on new authors stay at 40–55% (dev10 16/30, dev11 9/30). The engine is rule-based and
   needs the same broader treatment.
3. **Question routing** (blind5 92.5%, 12 confidently wrong; attention_today 13/20).
4. Known open issues from QA:
   - a 4,000-character hyphen-only meeting line takes about 1.25 s;
   - in the same meeting, someone else's good news ("my samples for the Lucknow client look good") can confirm a
     condition that names no subject;
   - `_FIRST_SG` (model-mode actions) contains literal backspace characters and never matches, so the opt-in proposer
     misses those actions.
5. Older items still open:
   - Insights and Ask use a 5-day horizon, while the alert uses 3 days of cover;
   - there is no staff demo account.

## 5. Decisions still open for the owner (new, not covered by the five approved decisions)

- A memory that a person marked "verified" is not retired when a later re-analysis withdraws the decision behind it.
  Should it be?
- Bundles: an accepted bundle is labelled agreed, although its per-product split is only proposed. Should bundles also
  require explicit terms?
- Kirana: should a closing "Ok done", said about one product, also accept another product's earlier quote that nobody
  disputed? This is the one blind4 negotiation still failing (b4-cs-02). The current rule is that a bare acceptance
  covers only the offers of the turn it answers.
- Kirana: a low-confidence **unidentified** voice saying "ok done" marks a line agreed (owner confirmation is still
  required). Acceptable?
- Labelling conventions differ between authors, and the owner should fix them:
  - "whose tasks are overdue": meeting question or recurring problem?
  - "next week": a deadline of today + 7, or no deadline?
- Should the meeting proposer be switched on (`SUNDAY_MEETING_ACTS=on`)? It is more recall on development data, but
  lower precision on held-out sets. The current default is off.
- Should the `r5/meetfix` recall-for-precision trade-off be accepted? It is not merged.
- The Insights/Ask listing horizon (5 days) and the proactive alert threshold (3 days of cover): unify them or keep both?
- Confirm the proposed real-world acceptance thresholds (KIRANA_REAL_WORLD_VALIDATION.md §4a,
  WOVENWHALE_REAL_WORLD_VALIDATION.md) and choose a retention period (`SUNDAY_TRANSCRIPT_RETENTION_DAYS`).

## 6. Owner-dependent items (each blocks exactly this)

| Item | What it blocks |
|---|---|
| A Sarvam key with a usage limit, provided securely (never in chat) | Live Sarvam transcription and diarisation accuracy; the CER comparison of the new resampler on real recordings (SARVAM.md procedure) |
| An optional LLM key | Live LLM wording; Kaira works fully without one |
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
- The optional local encoder needs about 450 MB of extra memory per process; it is not in the production requirements.
  Without it Ask falls back to rules (blind5 184/200 instead of 185/200) and meetings are unchanged.
- The Vercel request-body limit (documented as 4.5 MB for Functions) may apply to uploads through the web app. This
  must be checked on the account before deployment.

# Kaira: final product status

> Sunday was renamed Kaira on 2026-11-18 ("Kaira — Your AI Business Companion"). Only the product name changed: code identifiers such as `apps/sunday`, `/api/sunday`, `SUNDAY_*` and `docs/sunday/` keep their names (docs/sunday/KAIRA_RENAME.md).

Date 2026-11-18, after round 6 (Kaira: generalisation, intelligence quality and product identity). Earlier rounds:
- round 5: intelligence architecture;
- round 4: acceptance gap closure;
- round 3: final product completion. Branch `hackathon/sunday-autonomous-build`.
Feature classification: FINAL_ACCEPTANCE_MATRIX.md. Test evidence: FINAL_TEST_REPORT.md. How the work was done:
FINAL_EXECUTION_REPORT.md.

> **Round 10 (2026-11-29, latest).** Hackathon submission build: voice-first counter (browser speech recognition,
> editable lines), approval on the counter with stock and revenue read back from the database, Ask voice input and
> today's briefing, one-command Docker demo, submission package (docs/hackathon/). Backend logic unchanged; accuracy
> as measured in rounds 8–9. No public deployment. Kaira is not production-ready.

> **Round 9 (2026-11-22).** Corrective round under guidelines R9.1 (refusal boundary, meeting lifecycle,
> Kirana number roles) with new independent dev22 / val22 / final9 sets and a pre-registered protocol. Three candidates
> were scored once on val22; none met its rule, so nothing was merged and the code is unchanged from round 8:
> meetings (no held-out change), Ask (refusal recall 15/31 -> 27/31 and unsafe acceptances 15 -> 4, but one false
> refusal where the rule allows none), Kirana (9 -> 10/30, but duplicate transactions 2 where the rule requires 0).
> final9 was not scored and stays sealed. Branches are kept. Kaira is not production-ready. See FINAL_TEST_REPORT.md R9.

> **Round 8 (2026-11-22).** Annotation guidelines R8.1 and new independent sets (dev20 meetings, val21, xv21,
> blind8) under a protocol written first; dev20 negotiations/questions were never produced (author stopped by an API
> safeguard). Four engineering candidates were scored once on held-out validation. Only the Kirana negotiation
> candidate passed and was merged (number roles with evidence, quantity corrections never become prices, product-only
> and quantity-without-price rules). Meetings (breaks earlier blind floors), cross-meeting linking (unsupported links
> 0 -> 3) and Ask (one unrefused change request; the rule requires none) were not merged; their branches are kept.
> blind8 (scored once): decisions P 0.650 / R 0.333; actions P 0.946 / R 0.778; withdrawn still current 4; invented
> owners/deadlines 0; negotiations 10/25 (the Kirana validation gain did not reproduce); Ask 48/60 = 0.800.
> Kaira is not production-ready. See FINAL_TEST_REPORT.md R8.

> **Round 7 (2026-11-19).** New independent sets (dev18, dev19, blind7) with a protocol written first.
> - The meeting and Kirana extractor candidates improved development numbers strongly but failed the pre-registered
>   dev19 check (meetings: withdrawn decisions still current 2 → 4; Kirana: AGREED precision 0.783 → 0.750). They were
>   not merged. Extraction code is therefore unchanged from round 6.1.
> - Merged: cross-meeting lifecycle fixes (docs/sunday/DECISION_LIFECYCLE.md) and Ask grounding fixes ("Not agreed"
>   labels, a state guard on rephrased answers, traceable figures, refusals of business-changing requests).
> - blind7 (scored once): decisions P 0.636 / R 0.296; actions P 0.907 / R 0.636; withdrawn still current 4; invented
>   owners/deadlines 0; negotiations 17/25; Ask 55/60 = 0.917. Only action precision and the no-invention targets
>   are met. Ask fell below its 95% target on this set (base code identical).
> Kaira is not production-ready. See FINAL_TEST_REPORT.md R7.

> **Round 6.1 (2026-11-18).** The blind5 red test is an expected policy incompatibility (see FINAL_TEST_REPORT.md
> R6.1). The withdrawal and precision fixes and the Kirana category fixes were each merged only after passing a
> pre-registered check on a fresh set:
> - dev17 meetings: decision P 0.522 → 0.556, withdrawn current 8 → 7;
> - dev16 negotiations: 24 → 25/40, AGREED precision 0.810 → 0.829.
>
> These are development numbers. No blind set was rescored, and the blind6 targets in §3.1 remain unmet. Kaira is not
> production-ready.

## 1. Readiness assessment

Kaira is **not production-ready**, and it has **not been validated in the real world**.

What is true:
- Both demonstration businesses complete their full workflows **on an isolated local stack** with synthetic inputs.
  - **Kirana:** listen at the counter, negotiate in Telugu, Hindi, English or a mix, then get a pending decision. Confirm
    (with the exact terms), edit, clarify, defer or reject it. A sale changes stock and revenue exactly once.
  - **WovenWhale:** record, upload or type a meeting. Get decisions with a lifecycle, action items, owners, deadlines
    and evidence. These go into memory and answer questions with sources.
- Every change from round 3 to round 6 has regression tests, and an independent QA pass reviewed each integrated branch.

What is not true yet:
- No real shop, meeting or participant has been used.
- Sarvam (transcription and diarisation) and any real LLM have only been exercised with mocks.
- Nothing is deployed. DEPLOYMENT_APPROVAL_CHECKLIST.md is unchanged and not approved.
- **Blind set 6** is the round-6 held-out set, scored once after the code was frozen (§3).
  - Met: Ask Kaira routing (96.7% rules-only, 97.9% with the model layer), no invented owners, no invented deadlines.
  - Not met: meeting decisions (P 0.667 / R 0.294), actions (P 0.850 / R 0.718), withdrawn decisions still current (2),
    negotiations (19/25).
  - Development-set scores are near 100% and are not evidence of generalisation.
- **Local models were measured** (§3.2).
  - The e5 encoders add almost nothing: Ask +5 of 300 on first-sight development data, within the confidence interval.
    e5-base is no better than e5-small.
  - The meeting proposer lowers precision, so it stays **off**.
  - No model weights are in git. A fresh clone runs rules-only until `scripts/build_kaira_models.py` is run.

## 2. Owner-approved product decisions (implemented)

| # | Decision | Implementation |
|---|---|---|
| 1 | A price quoted but never agreed stays a pending decision marked **Not agreed** | `agreement = "not_agreed"`, "Not agreed: …" label, quoted price and evidence kept; confirming needs the exact product, quantity, price and total (422 `terms_required` otherwise); no stock or revenue change before confirmation |
| 2 | A price revised after an agreement needs new explicit acceptance | the same decision is reopened (new version, `needs_clarification`, `agreement = "revised_unaccepted"`); every earlier approval is refused; it **cannot be confirmed** (409 `revision_not_accepted`) until the customer accepts in the conversation; full price history kept; a revision after a completed sale changes nothing and is recorded as a clarification |
| 3 | Reorder: 14 days of demand, at least twice the low-stock level | one calculation (`analytics.reorder_plan`) for Insights, Ask, purchase-order proposals and approval revalidation. Order = max(14-day demand, 2 × level) − usable stock − confirmed incoming, never negative, rounded up to pack size. Defaults are configurable per business and per product. Every recommendation explains its inputs. Usable stock = stock (Kaira has no reservations). Confirmed incoming = 0, because purchase orders are drafts only, never sent or received. With no history, the 2 × level fallback is used and says so |
| 4 | Request body limit 1 MB | 1 MiB default (`MAX_REQUEST_BYTES`), larger caps only on validated audio-upload and import routes (25 MB upload limit kept), a JSON 413 readable by clients, nothing truncated; a reverse-proxy limit is documented for deployment (FINAL_DEPLOYMENT_GUIDE.md) |
| 5 | Conditional decisions (round 5): "If the samples look good, we're going with Jaipur" | recorded as a conditional decision with the condition verbatim, the consequence and the speaker; never an accepted decision; dependent tasks `blocked` (never open or overdue, never in memory as facts); becomes accepted only when a later line (same or later meeting) states the condition is met **and** commits, with that evidence; `condition_failed` or `withdrawn` recorded with evidence; ambiguous confirmation → `needs_clarification`; satisfaction never inferred; redacting a confirming meeting reverts it. Migration 0038 |
| 6 | Round-6 policies | Product named **Kaira** ("Kaira — Your AI Business Companion", "Ask Kaira"; code identifiers unchanged, KAIRA_RENAME.md). Meetings: a vague deadline ("next week", "agle hafte", "vachhe vaaram") gets no date; its words are kept as `due_text`, and it is never overdue (migration 0039). Blockers are extracted with evidence; a blocked task is never open or overdue. An owner is never inferred from participation. Kirana: an unidentified voice can never establish acceptance; a discount request or counteroffer is never an acceptance; a generic ok/done accepts only the offer(s) in the shopkeeper turn it answers; a customer restating a withdrawn price is a counteroffer, not an acceptance. Ask: scope (business / general / personal / other_business / other_entity / ambiguous / unsupported) is decided before any data access; non-business scopes never touch business data; action requests are refused, never executed; "Kaira, …" is ignored as an address. |

## 3. Engineering targets and measured results (round 6, latest)

### 3.1 Held-out result: blind set 6
A separate author wrote blind set 6 by hand from the round-6 format specification. They never saw the code, the tests,
the docs or any earlier evaluation example. It has:
- 30 meetings, with 68 gold decisions, 9 conditional, 71 actions and 14 blockers;
- 25 negotiations;
- 240 questions, 60 of them non-business across six scopes.

It was scored **once**, after the code was frozen at 7ffadb7, under a protocol written before scoring. Nothing was
changed afterwards. Three configurations were scored:
- **out of the box:** no model artifacts, so Ask is rules-only;
- **model mode:** artifacts built with e5-small; the meeting proposer is off, as by default;
- **`SUNDAY_EMBED=off`.**

Meetings and negotiations were identical in all three. The 95% intervals are a meeting-level bootstrap for meetings and
Wilson intervals elsewhere.

| Metric | Target | blind6 (count) | 95% CI | Met |
|---|---|---|---|---|
| Meeting decision precision | ≥ 90% | **66.7%** (20/30) | 50–83% | **no** |
| Meeting decision recall | ≥ 80% | **29.4%** (20/68) | 19–40% | **no** |
| Action item precision | ≥ 90% | **85.0%** (51/60) | 77–94% | **no** |
| Action item recall | ≥ 90% | **71.8%** (51/71) | 57–85% | **no** |
| Withdrawn decisions incorrectly current | 0 | **2** | — | **no** |
| Invented owners | 0 | **0** | — | yes |
| Invented deadlines | 0 | **0** | — | yes |
| Negotiation extraction | 25/25 | **19/25** (en 3/5, hi 3/4, hi-rom 4/4, mix 3/4, te 2/4, te-rom 4/4) | 57–89% | **no** |
| Ask Kaira routing | ≥ 95% | **96.7%** rules-only (232/240); **97.9%** model mode (235/240) | 93.6–98.3%; 95.2–99.1% | **yes** |

Other measurements:
- owners P 0.98 / R 0.98 (one wrong owner);
- deadlines P 1.00 / R 0.86;
- conditional decisions P 1.00 (6/6) / R 0.67 (6/9);
- blockers P 1.00 (4/4) / R 0.29 (4/14);
- open questions P 0.24 / R 0.89.

Questions by family (model mode): en 48/50, hi-deva 35/35, hi-rom 43/45, mix 40/40, te-rom 35/35, te-tel 34/35. By
scope: business 177/180; general 11/11, personal 10/10, ambiguous 9/9, unsupported 10/10, other_business 9/10,
other_entity 9/10. Confidently wrong: 3.

**Comparison with round 5.** Blind sets 5 and 6 are different sets by different authors, so the comparison is
indicative only.

| Area | blind5 (round 5) | blind6 (round 6) |
|---|---|---|
| Questions | 92.5% | 96.7–97.9% |
| Negotiations | 14/25 | 19/25 |
| Decisions P / R | 0.783 / 0.429 | 0.667 / 0.294 |
| Actions R | 0.654 | 0.718 |
| Invented deadlines | 1 | 0 |
| Withdrawn current | 0 | 2 |

### 3.2 Development methodology and first-sight evidence
- **Data.** Two new independent development sets were written from the same specification, with no access to code or
  earlier data:
  - dev12: fast, noisy and code-switched;
  - dev13: mixed generations and native script.
  The coordinator scored both **once** on the renamed code before any change, giving the first-sight baselines. Each
  engineering agent kept dev13 untouched until it had frozen a candidate, then scored dev13 once.
- **dev13 first sight (baseline → candidate):**
  - questions 239/300 → 257/300 (85.7%);
  - negotiations 25/40 → 30/40;
  - meeting decisions (with the settling rule that was later left out) 0.733/0.265 → 0.745/0.422;
  - actions 0.885/0.692 → 0.892/0.846.
- **Model contribution** (dev13 first sight, not used for training):
  - Ask: rules 235/300; +n-gram head 239; +e5-small 240; +e5-base 239.
  - Meeting proposer, decision P / R: rules 0.733/0.265; +e5-small 0.679/0.458; +e5-base 0.696/0.470. Leave-one-file-out
    shows the same pattern.
  - Cost: e5-small 498 MB peak and 11/19 ms per sentence (median/p95); e5-base 651 MB and 25/45 ms.
  - Defaults: e5-small kept, the meeting proposer off, and rules-only recommended for production.
- **Meetings: policy-only by the owner's decision.** The optional recall changes stay unmerged on the local branch
  `r6/meet6`: authority-gated settling replies, a new sentence splitter, native-script romanisation and
  revision-after-objection. They raised dev recall, but on the sealed blind 4 and 5 sets decision precision fell (blind4
  0.895 → 0.815; blind5 0.783 → 0.613, aggregate only).

## 3b. Round 5 measurements (history)

### 3b.1 Held-out result: blind set 5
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

### 3b.2 Classifier evaluation (development and validation data; no held-out claim)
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

1. **Meeting decisions** (blind6 P 0.667, R 0.294).
   - Failure category: implicit agreements, short settling replies and native-script lines are missed (recall). Statements
     that resemble plans are asserted (precision).
   - Root cause: the rules are tuned on earlier authors' phrasing. Every recall rule tried in rounds 5 and 6 lowered
     precision on sealed data, and the learned proposer did the same.
   - Next experiment: build a larger reviewed corpus (ideally consented real meetings) and train a model that abstains,
     with the rules kept as validators. Measure it only on first-sight data. Alternatively, evaluate a small local
     instruct model for decisions only, behind the validators (a new download, which needs your approval).
2. **Actions** (blind6 P 0.85, R 0.72). Same category and cause. The policy-only build deliberately leaves out the new
   owner detections.
3. **Withdrawn decisions still current: 2 on blind6.**
   - Root cause: withdrawals phrased in ways the reversal rules don't recognise.
   - Next: a withdrawal-detection development set from a new author, measured at first sight.
4. **Negotiations** (blind6 19/25).
   - Each round's categories fix development data (dev13 first sight 25 → 30/40). New authors still find about a quarter
     of cases failing, with Telugu script (2/4) and English (3/5) the weakest.
   - The sealed blind5 negotiation floor stays **red** (12 failures against a limit of 11), by the owner's decision.
     Round 6's unidentified-voice policy contradicts the round-5 author specification. Not verified case by case,
     because the set is sealed.
5. **Blockers:** recall is 0.29 on blind6, and the link to the right task was only 3/14 on dev13.
6. **Open-question precision** is 0.24.
7. **Ask:** 3 confidently wrong out of 240 on blind6.
8. **Known from QA, not fixed:**
   - a low-confidence *known* role can still accept, with confidence capped;
   - "haan, pehle wala hi" after a revision agrees at the new price;
   - a product-less "150" after "rice 55" re-prices rice;
   - "make me a cup of tea" is read as a product question;
   - fully native-script meeting lines often yield no actions in rules mode;
   - slow regexes on 50 kB inputs: `_BRACKET_RE`, and the older `_IT_IS`, `_ACK_*` and `_COUNTER` patterns. Inputs are
     capped at 4,000 characters, which bounds them.
9. **Older items:** the 5-day vs 3-day horizon, and there is no staff demo account.

## 5. Decisions still open for the owner (new, not covered by the six approved policy groups)

- A memory that a person marked "verified" is not retired when a later re-analysis withdraws the decision behind it.
  Should it be?
- Bundles: an accepted bundle is labelled agreed, although its per-product split is only proposed. Should bundles also
  require explicit terms?
- Kirana: should a known role heard with low confidence still be able to accept, with confidence capped? The round-6
  rule covers only unidentified voices.
- Kirana fixtures disagree on two points:
  - should a product only mentioned be PENDING or NEGOTIATING?
  - is an unstated quantity 1 unit, or unknown?
- Labelling conventions differ between authors:
  - "which tasks are overdue": meeting question or today's attention?
  - "meeting lo decisions enti": meeting question or past decision?
- `r6/meet6` and `r5/meetfix` (local, not merged) hold recall rules that raise development recall but lower held-out
  precision. Keep them unmerged?
- Should production run rules-only, as the measurements suggest, or build the e5-small artifacts for Ask's +1 to 3
  points?
- The blind5 negotiation floor is red because of the round-6 policy. Should it stay red, or be re-baselined with a note?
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

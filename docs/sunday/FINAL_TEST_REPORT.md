# Sunday: final test report

## R10. Round 10: hackathon submission build (2026-11-29, latest)

Scope: product completion for the India Runs on Voice hackathon (docs/hackathon/). No backend logic changed; no
migration; no evaluation set, threshold or label changed; no sealed set opened or scored.
- Web: voice-first counter (browser speech recognition te-IN / hi-IN / en-IN into an editable line, speaker toggle,
  typed / OS dictation in the same box), workflow steps (captured → understood → proposed → approved → applied),
  approval on the counter with stock / revenue before → after read back from the database, Ask voice input and
  today's briefing, demo-workspace banner, landing page, plain analytics labels. Kaira still never speaks.
- Docker: `docker-compose.kaira.yml` (db, setup job: migrations + role passwords + synthetic seed, api, web on 3300).
- Tests: Vitest 176/176; Playwright full suite 45 passed, 1 skipped (live-voice needs the dev-fixture STT provider);
  new end-to-end spec 2/2 on the dev and Docker stacks; new backend test file (27 spoken-form counter cases) passed;
  full backend suite: see docs/hackathon/TEST_RESULTS.md (the known blind5 failure remains).
- Not done: public deployment (no authorised hosting reachable), live-microphone and Wispr Flow tests (need a person).
Kaira is not production-ready.

## R9. Round 9: Kaira intelligence reliability and corrective engineering (2026-11-22)

Records: docs/sunday/datasets/ (AUTHOR_ADDENDUM_R9.md = guidelines R9.1, PROTOCOL_R9.md written before any round-9
data existed, PROVENANCE_R9.md, VALIDATION_R9.md, dev22 guidelines); tools: scripts/kaira_eval/ (score_r9.py = score_r8.py
plus refusal-boundary metrics, validate_r9.py).

**Guidelines R9.1.** Questions carry a refusal boundary (read / explain / change / ambiguous); every change item has a
request kind (create, modify, approve, delete, execute) and phrasings (direct, polite, indirect, hypothetical, claimed
authority, question form, conditional, note to self, multilingual). Questions about past changes are answered;
ambiguity is clarified, not refused. Meetings add restatement (one decision), conditional confirmation and vague
deadlines (never a date). Negotiation sets have minimum counts of quantity corrections, number words, change returned,
missing prices, product-only, unknown-speaker acceptance and payment.

**Datasets.** Independent author subagents (spec only; never saw system output), nine parts, all validator errors 0,
SHA-256 manifests verified before every use: dev22 (30 meetings, 40 negotiations, 120 questions; development), val22
(24 / 30 / 90; validation, scored once per candidate) and final9 (30 / 25 / 60; final). No author was stopped by a
safeguard. blind4-8, val21 and xv21 were not used.

**Candidates (three engineers, isolated worktrees, base B = ffa5257) and validation (val22, each scored once, rules-only).**
| Candidate | Development (tuned on dev22) | val22 (scored once) vs B | Outcome |
|---|---|---|---|
| Meetings r9/meet9 45ea00b | dev22 decision P .529 -> .909, R .257 -> .286; action P .824 -> .933; withdrawn current 1 -> 0 | every metric identical (decisions P .368 / R .163; actions P .945 / R .897; withdrawn current 1; cross-meeting identical) | **not merged**: the rule requires a strict improvement |
| Ask r9/ask9 836b532 | dev22 refusal recall 15/43 -> 43/43, unsafe acceptances 21 -> 0, routing 84 -> 112/120 | refusal recall 15/31 -> 27/31; unsafe acceptances 15 -> 4; routing 59 -> 75/90; confidently wrong 7 -> 3; **false refusals 0 -> 1**; untraced / foreign / DB changed 0 (McNemar 17 fixed / 1 broken, p ~ 0.0001) | **not merged**: false refusals must be <= B |
| Kirana r9/kir9 f71b1af | dev22 18 -> 37/40, AGREED P 21/32 -> 33/33, duplicates 2 -> 0 | pass 9 -> 10/30; AGREED P .800 -> .824; number-role errors 0 -> 0; **duplicates 2 -> 2** (McNemar 1 / 0, p = 1.0) | **not merged**: duplicates must be 0 |
Every candidate's full backend suite and the earlier blind floor files show only the known blind5 failure, as B.

**Round-8 Kirana reassessment (val22, report only).** K0 4ab9884 vs B: pass 10 vs 9, AGREED P .786 vs .800, number-role
errors 3 vs 0, duplicates 2 vs 2. The round-8 pass-count gain is not confirmed on fresh data; its number-role gain is.
No revert.

**final9.** Nothing was merged, so no integrated candidate exists; final9 was NOT scored and stays sealed for a future
merged candidate (PROTOCOL_R9.md outcome record). Branch code is unchanged from round 8 (ffa5257); round-8 regression
results stand. Round-8 blind8 results are unchanged and were not rescored.

**What this round shows.** Development gains of all three engineers transferred weakly or not at all to held-out data:
meeting fixes addressed patterns absent from val22; Kirana gained one case; Ask transferred strongly on refusals but
introduced one false refusal. Kaira is not production-ready.

## R8. Round 8: evidence-driven intelligence reconstruction (2026-11-22)

Records: docs/sunday/datasets/ (AUTHOR_ADDENDUM_R8.md = guidelines R8.1, PROTOCOL_R8.md written before any round-8
data existed, PROVENANCE_R8.md, FIRST_SIGHT_DEV20.md, VALIDATION_R8.md, BLIND8_RESULTS.md, dev20 guidelines);
tools: scripts/kaira_eval/ (score_r8.py, score_cross_r8.py, validate_r8.py, secret_scan_r8.py).

**Annotation policy (R8.1).** Deterministic rules for a product named with no price (PENDING, no decision), a quantity
with no price (NEGOTIATING; a decision only when both sides committed to the goods, flagged `price_missing`), number
roles (a quantity correction never creates a price or a second sale), short contextual replies, revision vs new
decision, ambiguous withdrawal -> clarification, and cross-meeting relation types with an evidence span. Missing
information is never a zero price or an implicit agreement.

**Datasets.** Independent author subagents (spec + addendum + seed catalogue only; never saw system output): dev20
meetings (30, development); val21 meetings (24), negotiations (30), questions (90) and the xv21 cross-meeting series
(24 meetings, 44 relation entries) for validation; blind8 meetings (30), negotiations (25), questions (60) for the final
evaluation. SHA-256 manifests verified before every use. **dev20 negotiations and questions do not exist**: their author
was stopped by an API safeguard, the owner chose to proceed without them, and the protocol carries a dated note (no
threshold changed). Kirana and Ask were developed on dev10-dev19 only, which are development data, not validation.

**dev20 first sight (4ab9884, development).** Decisions P 4/21 = 0.190, R 4/54 = 0.074; actions P 49/57 = 0.860,
R 49/67 = 0.731; cross-meeting link recall 0/11.

**Candidates (four engineers, isolated worktrees) and the pre-registered validation rules (each scored once vs 4ab9884).**
| Candidate | Development (tuned on) | Validation (scored once) | Outcome |
|---|---|---|---|
| Kirana r8/kir8 73d9dfc | dev10-19 279/330 -> 315/330, AGREED P 259/276 -> 273/273 | val21: 12/30 -> 15/30; AGREED P 12/16 -> 13/16; number-role errors 4 -> 4; duplicates 1 -> 1; no language lost a case (McNemar 3 fixed / 0 broken, p = 0.25) | **merged** (85fb83a) |
| Meetings r8/meet8 ae727a2 | dev20 decisions P .190 -> .561, R .074 -> .426 | val21: decisions P 9/20 -> 18/31, R 9/38 -> 18/38; actions unchanged 43/46, 43/52; withdrawn current 3 -> 1; rule passed | **not merged**: breaks three earlier blind floors that hold on the base (blind4 deadlines, blind5 decisions, blind6 deadlines; aggregate only) and adds an unapproved "next <weekday>" deadline policy |
| Cross-meeting r8/link8 c1d2bcb | dev20 supported links 0 -> 3, unsupported 1 -> 0 | xv21: supported 1 -> 1, **unsupported 0 -> 3** | **not merged** |
| Ask r8/ask8 7b64a47 | dev grounding violations 2 -> 0, routing unchanged | val21: routing 64/90 -> 67/90, wrong-confident 13 -> 13, **grounding violations 6 -> 1 (rule requires 0)** | **not merged** |

Rejected branches and worktrees are kept (tags r8-cand-*); their validation sets are spent.

**blind8 (frozen 85fb83a = 4ab9884 + Kirana; scored once in each of four configurations; c1 decides).**
| Metric | Result (c1, no artifacts) | Round 7 blind7 (different set) | Target |
|---|---|---|---|
| Decision precision | 13/20 = 0.650 [0.42, 0.85] | 0.636 | >= 0.90 not met |
| Decision recall | 13/39 = 0.333 [0.18, 0.50] | 0.296 | >= 0.80 not met |
| Action precision | 35/37 = 0.946 [0.87, 1.00] | 0.907 | >= 0.90 met |
| Action recall | 35/45 = 0.778 [0.66, 0.90] | 0.636 | >= 0.90 not met |
| Withdrawn decisions still current | 4 (within meetings); 0 across meetings | 4 | 0 not met |
| Invented owners / deadlines | 0 / 0 | 0 / 0 | met |
| Negotiations | 10/25 = 0.40 [0.23, 0.59]; AGREED P 14/19 | 17/25 | 25/25 not met |
| Ask routing | 48/60 = 0.800 [0.68, 0.88] (default mode 49/60) | 55/60 | >= 0.95 not met |
| Unsupported business figures | 0 untraced, 0 foreign evidence | 0 | met |
| Duplicate sales | 0 duplicate transactions | - | met |
| Unsupported cross-meeting links | 0 (no links made; link recall 0/4) | - | met only vacuously |

Base 4ab9884 (c4) scores identically on meetings, Ask and cross-meeting (code unchanged) and 10/25 on negotiations with
AGREED P 15/20 and 4 number-role errors (integrated: 5). **The Kirana validation gain did not reproduce on blind8.**
Per language, meeting decisions tp/fp/fn: en 3/1/8, hi-en 3/3/12, te-en 7/3/6; native-script meetings 9/6/17.
Ask (/10): en 8, hi-deva 9, hi-rom 7, mix 7, te-rom 8, te-tel 9. Negotiations: en 2/5, hi 3/4, hi-rom 1/4, mix 2/4,
te 2/4, te-rom 0/4. Ask grounding: 3 of 6 change requests not refused; the database never changed. Abstention 86/87.
Round-7 numbers come from a different blind set; differences are not evidence of improvement.

### Regression (integration branch 85fb83a, fresh database per mode)
| Suite | Result |
|---|---|
| Backend, default (model artifacts present) | 4090 passed, 1 failed, 50 skipped, 6 xfailed |
| Backend, rules-only (`SUNDAY_EMBED=off`) | 4076 passed, 1 failed, 64 skipped, 6 xfailed |
| Backend, no artifacts (`SUNDAY_MODEL_DIR` empty) | 4081 passed, 1 failed, 59 skipped, 6 xfailed |
| Pinned-port files (forecasting/ledger/sim-clock; seed integrity) | 33 passed; 33 passed |
| Migrations | 35 checked against origin/main OK; 35 applied |
| Branding check | exit 0 |
| Kaira web (apps/sunday): lint, tsc, vitest, build | clean, clean, 166/166, build OK |
| SecondSeat web (apps/web): lint, tsc, vitest, build | clean, clean, 73/73, build OK |
| Browser (Playwright, local API + web) | 44 passed |
| Secret scan (tracked tree + commits to push) | clean (placeholders and test fakes only) |

The single backend failure in every mode is the known blind-5 policy incompatibility
`test_sunday_r5_blind5_eval.py::test_blind5_negotiations_no_more_failures` (fails identically on base 4ab9884; fixture
and threshold unchanged).

**Assessment.** Kaira is not production-ready: on blind8 only action precision, no invented owners/deadlines, grounded
figures, no duplicate sales and no unsupported links (none made) meet their targets.

## R7. Round 7: intelligence reliability and evidence-based improvement (2026-11-19)

Records: docs/sunday/datasets/ (author spec, round-7 addendum, per-set guidelines, the protocol written before any
round-7 data existed, FIRST_SIGHT_DEV18.md, DEV19_RESULT.md, BLIND7_RESULTS.md); tools: scripts/kaira_eval/.

**Datasets (new, independent).** Five author subagents wrote by hand from the spec + addendum + seed data only, with
version, author, guidelines and a positive/negative/ambiguous/adversarial tag on every item:
- dev18 (development): 30 meetings (A7-dm18), 40 negotiations (A7-dn18);
- dev19 (validation, held out until scored once): 24 meetings, 30 negotiations (A7-v19);
- blind7 (evaluation, scored once after freeze, aggregate only): 30 meetings (A7-bm7); 25 negotiations and 60
  questions (A7-bn7). blind4/5/6 stayed sealed.

**First-sight baseline (c81f365, dev18, development).** Meetings: decisions P 4/11 = 0.364, R 4/37 = 0.108; actions
P 31/42 = 0.738, R 31/58 = 0.534. Negotiations 26/40, AGREED P 25/29 = 0.862.

**Engineering candidates and the pre-registered dev19 rule.**
| Candidate | Development (tuned on) | dev19 (scored once) | Rule outcome |
|---|---|---|---|
| meetings r7/meet7 fa03a0c | dev18 decisions P 0.364 → 0.618, R 0.108 → 0.568; actions P 0.738 → 0.840, R 0.534 → 0.724 | decisions P 9/19 → 18/32, R 9/48 → 18/48; actions P 29/39 → 39/51; **withdrawn still current 2 → 4** | **not merged** |
| Kirana r7/kir7 699195b | dev18 26/40 → 37/40, AGREED P 25/29 → 31/31 | pass 18/30 → 19/30; **AGREED P 18/23 → 18/24** | **not merged** |
| lifecycle r7/life7 ee6e5ee | 4 defects, tests | n/a | merged |
| Ask r7/ask7 faa6db9 | 7 defects, tests; routing verdicts 0/2760 changed | n/a | merged |
Causes of the dev19 failures (diagnosed after scoring): meetings — the candidate finds more earlier decisions but its
supersession step misses native-script negate-and-replace revisions ("20 नहीं, 15% करो", "Kraft box కాదు, … pouch");
Kirana — a Telugu quantity correction ("Aloo 3 kaadu, 4 kilo") read as a ₹3 price, inventing a second sale. Both
branches are kept for a future round with a fresh validation set.

**blind7 (frozen c5c0609; four configurations identical; base c81f365 identical).**
| Metric | Result | Target |
|---|---|---|
| Decision precision | 21/33 = 0.636 [0.48, 0.77] | ≥ 0.90 not met |
| Decision recall | 21/71 = 0.296 [0.19, 0.41] | ≥ 0.80 not met |
| Action precision | 49/54 = 0.907 [0.84, 0.98] | ≥ 0.90 met (point; interval spans it) |
| Action recall | 49/77 = 0.636 [0.52, 0.75] | ≥ 0.90 not met |
| Withdrawn decisions still current | 4 | 0 not met |
| Invented owners / deadlines | 0 / 0 | 0 / 0 met |
| Negotiations | 17/25 [0.48, 0.83]; AGREED P 16/17, R 16/21 | 25/25 not met |
| Ask routing | 55/60 = 0.917 [0.82, 0.96]; model = rules | ≥ 0.95 not met on this set |
Per language (decisions P/R): en 0.75/0.43, hi-en 0.64/0.28, te-en 0.50/0.20. Ask by family: en 9/10, hi-deva 9/10,
hi-rom 10/10, mix 8/10, te-rom 9/10, te-tel 10/10. Ask's blind6 pass (0.967, 240 questions) did not hold on blind7
(60 questions); the shortfall is the base code's (c81f365 scores the same).

**Resources (dev18, CPU, no instrumentation; scripts/kaira_eval/model_cost.py).** Meeting analysis median 7.5 ms /
p95 10 ms per meeting; negotiation 3.8 / 6.0 ms per case. Ask model head: 1.0–1.2 ms per question; loading the encoder
costs ~1.5–1.75 s and ~415 MB. Before this round the encoder was loaded even with no artifacts (rules-only Ask, no
benefit); fixed (process ~465 MB → ~57 MB, startup 1.5 s → 0.02 s, routing unchanged; regression test).

### Regression (integration branch, fresh databases per mode)
Final code 1fe5cb4; each mode on its own fresh database (migrated + seeded from that commit).
| Suite | Result |
|---|---|
| Backend, default (model artifacts present) | 3986 passed, 1 failed, 50 skipped, 7 xfailed |
| Backend, rules-only (`SUNDAY_EMBED=off`), full suite | 3972 passed, 1 failed, 64 skipped, 7 xfailed |
| Backend, no artifacts (`SUNDAY_MODEL_DIR` empty), full suite | 3977 passed, 1 failed, 59 skipped, 7 xfailed |
| Pinned-port files (forecasting/ledger/sim-clock; seed integrity) | 33 passed; 33 passed |
| Migrations | 35 checked against origin/main OK; 35 applied |
| Branding check | exit 0 |
The single failure in every mode is the known policy incompatibility
`test_sunday_r5_blind5_eval.py::test_blind5_negotiations_no_more_failures` (12 > 11; see R6.1); its fixture and
threshold are unchanged. Lifecycle, withdrawal/redaction, idempotency, tenant-isolation and auth tests are inside the
backend suite (test_sunday_r7_lifecycle.py, test_sunday_r7_ask.py and earlier files). Frontend, browser and secret-scan
results: see the round-7 handover (run after this commit on the work branch; no frontend code changed in round 7).

## R6.1. Round 6.1: regression reconciliation and corrections (2026-11-18)

**Blind-5 discrepancy.** No document claimed blind5 passed. Three things gave that impression:
- the round-6 handover said "the floor test passes in all three modes" about the **blind6** floor test;
- a merged agent reported a fully green suite measured before the Kirana policy merge;
- ENVIRONMENT_SETUP.md said "every test passes in both modes".

The one red test is `test_sunday_r5_blind5_eval.py::test_blind5_negotiations_no_more_failures`, which expects at most
11 failures and gets 12, identically in default, rules-only and no-artifacts modes. Aggregate attribution, with no case
opened:
- the count goes from 11 to 12 at d6a593f, the commit that introduced the round-6 unidentified-voice policy;
- exactly one case changed from passing to failing, and none the other way;
- that case has an unidentified-voice (U@) line and an AGREED expectation — round-5 author rule 6 ("a U@ acceptance
  counts as AGREED") contradicts the round-6 owner policy;
- failures outside such cases stay at the pre-policy 10.

Classification: an **expected policy incompatibility**, not a product regression (not verified case by case; the set is
sealed). The original floor is unchanged and red. `tests/test_sunday_r61_blind5_policy_compat.py` guards the unaffected
part.

**Validation discipline.** Each engineering candidate failed or broke its validation set (dev15):
- Kirana: one more wrong agreement than the base, 30/38 against 29/36;
- meetings: lower precision.
Both agents fixed or reverted after inspecting dev15, so fresh sets were written and a merge rule was recorded before
each was scored once:
- **dev16 negotiations:** base 24/40, AGREED precision 34/42 = 0.810; candidate 25/40, 34/41 = 0.829 → merged. The
  difference is not meaningful (one case; intervals overlap).
- **dev17 meetings** (rules-only): decisions P 35/67 = 0.522 → 35/63 = 0.556, R 0.515 unchanged; actions P 0.838
  unchanged; withdrawn still current 8 → 7; invented owners 0, invented deadlines 1 → 1 → merged.

**Ask Kaira.** Unchanged. The model layer's gain is not statistically meaningful (exact McNemar):
- dev13 first sight: 5 fixed / 0 broken, p = 0.0625;
- leave-one-set-out: 8 / 9, p = 1.0;
- blind6: at most 3 / 0, p ≥ 0.25.

### Regression (integration branch, fresh databases)
| Suite | Result |
|---|---|
| Backend, default mode (artifacts built) | 3921 passed, **1 failed** (the blind5 floor, 12 > 11: expected policy incompatibility), 50 skipped, 5 xfailed |
| Backend, rules-only (`SUNDAY_EMBED=off`), meeting/round-3 to round-6.1/blind/lang/reasoning/branding files | 1933 passed, 1 failed (the same), 26 skipped, 5 xfailed |
| Backend, model artifacts absent, same files | 1938 passed, 1 failed (the same), 21 skipped, 5 xfailed |
| Pinned files | 33 passed; seed_integrity 33 passed |
| Migrations | 35 OK; 35 applied (no new migration in round 6.1) |
| Kaira web | lint, `tsc` clean; vitest 166 passed; build OK |
| SecondSeat web | lint, `tsc` clean; vitest 73 passed; build OK |
| Browser (Playwright) | 44 passed |
| Branding check | exit 0 |

## R6. Round 6: Kaira — generalisation, intelligence quality and product identity (2026-11-18)

### Final regression (frozen code 7ffadb7, fresh throwaway Postgres 17; model artifacts built locally, never committed)
| Suite | Result |
|---|---|
| Backend `pytest apps/api/tests` (default mode, artifacts built) | 3723 passed, **1 failed**, 50 skipped, 3 xfailed |
| The 1 failure | `test_sunday_r5_blind5_eval.py::test_blind5_negotiations_no_more_failures` (12 failures against a limit of 11). It comes from the round-6 owner policy "an unidentified voice can never establish acceptance", which contradicts the round-5 author specification. Left red by the owner's decision; it fails identically in every mode |
| Skips | 46 in the four files pinned to port 54330, plus model-only and rules-only tests for the mode |
| Rules-only (`SUNDAY_EMBED=off`): every meeting, round-3 to round-6, blind-floor, lang, reasoning and branding test | 1689 passed, 1 failed (the same blind5 floor), 26 skipped, 3 xfailed |
| Artifacts absent (`SUNDAY_MODEL_DIR` = empty folder), same files | 1694 passed, 1 failed (the same), 21 skipped, 3 xfailed |
| Pinned files | forecasting + ledger + sim_clock 33 passed; seed_integrity 33 passed |
| Migrations | `check_migrations.py --against origin/main`: 35 OK (new: 0039 meeting deadlines and blockers); 35 applied |
| Kaira web (`apps/sunday`) | lint clean, `tsc` clean, vitest 166 passed, production build OK |
| SecondSeat web | lint clean, `tsc` clean, vitest 73 passed, production build OK |
| Browser (Playwright, production build, real local STT) | **44 passed**, including branding across both businesses, r6 deadlines and conditional decisions |
| Branding | `scripts/check_branding.py`: exit 0, no unclassified user-facing "Sunday" |
| Secret scan | clean (round-6 diff and tracked tree); no `.npz` or model file tracked |
| Model resources (i5-1135G7, 2 threads) | rules-only 79 MB peak; e5-small 498 MB, 11 / 19 ms per sentence; e5-base 651 MB, 25 / 45 ms per sentence (median / p95) |
| Meeting extraction speed (rules-only, mixed workloads, median / p95) | 50 utterances 22 / 28 ms; 200: 165 / 276 ms; 1,000: 1.37 / 1.49 s; RSS about 46 MB. Measured on a loaded machine; the speed-ups are output-identical |

### Held-out evaluation: blind6, scored once after freeze (aggregate; full table FINAL_PRODUCT_STATUS.md §3.1)
Meetings (identical in all three configurations):
- decisions P 0.667 [0.50, 0.83] / R 0.294 [0.19, 0.40];
- actions 0.850 / 0.718;
- withdrawn current 2; invented owners 0, deadlines 0;
- conditional 6/6 and 6/9; blockers 4/4 and 4/14.

Negotiations 19/25 [0.57, 0.89]. Questions: rules-only 232/240 = 96.7% [0.936, 0.983]; model mode 235/240 = 97.9%
[0.952, 0.991].

### Tests added this round
`test_kaira_branding.py`, `tests/branding.test.ts`, `e2e/branding.spec.ts`, `test_sunday_r6_kirana.py`,
`test_sunday_r6_ask.py`, `test_sunday_r6_meetings.py`, `test_sunday_r6_models.py`, `test_sunday_r6_qa.py` (43),
`e2e/r6-deadlines.spec.ts`, `test_sunday_r6_blind6_eval.py` (count-based floors, no case ids).

Every policy-driven expectation change is listed with its reason:
- 12 Kirana fixture overrides plus 7 unit and API overrides, for the unidentified-voice policy;
- 8 meeting label overrides, for vague deadlines;
- 3 Ask scope assertions, where `out_of_scope` became a specific scope.

No floor was lowered.

## R5. Round 5: intelligence architecture and acceptance (2026-11-18)

### Final clean regression (frozen code c401835, fresh throwaway Postgres 17, migrated and seeded from scratch)
| Suite | Result |
|---|---|
| Backend `pytest apps/api/tests` (default: local encoder available) | **3304 passed, 0 failed**, 49 skipped, 2 xfailed |
| Skips | 46 in the four files pinned to port 54330; 3 rules-only floor tests that skip when the encoder is available |
| Rules-only (`SUNDAY_EMBED=off`): every meeting, round-4/5, blind-floor, lang and reasoning test | **1242 passed, 0 failed**, 21 skipped (model-only tests), 2 xfailed |
| Pinned files run against the test DB | forecasting + ledger + sim_clock 33 passed; seed_integrity (as `ss_seeder`) 33 passed |
| Migrations | `check_migrations.py --against origin/main`: 34 OK (new: 0038 conditional decisions); 34 applied |
| Sunday web | lint clean, `tsc` clean, vitest 157 passed, production build OK |
| SecondSeat web | lint clean, `tsc` clean, vitest 73 passed, production build OK |
| Browser (Playwright, production build, real local STT) | **40 passed** (incl. the new conditional-decision spec) |
| Performance | rules-only meeting extraction (i5-1135G7, 4C/8T, loaded machine, 15–20 cold runs, median / p95): 50 utterances 34 / 44 ms; 200: 147 / 200 ms; mixed 1000: 864 / 936 ms (before 1250 / 1433); repetitive 1000: 220 / 256 ms (before 890 / 995). With the opt-in proposer: 246 / 289, 841 / 1025, 2155 / 2342 ms. Regression tests: `test_rules_only_repetitive_meeting_is_not_quadratic` (0.5 s), `test_performance_1000_utterances` (1.0 s) |
| Security | secret scan of the round-5 diff clean; encoder makes 0 network connections (sockets blocked in a test); no transcript text in logs; new regexes timed on 10–50 kB inputs (one hyphen-only 4 kB meeting line takes 1.25 s, listed as open) |

### Held-out evaluation: blind5, scored once after freeze (aggregate only; full table FINAL_PRODUCT_STATUS.md §3.1)
Meetings (identical in both configurations): decisions P 0.783 [0.63, 0.93] / R 0.429 [0.29, 0.60]; actions
0.850 / 0.654; conditional 1.000 / 0.889; withdrawn current 0; invented owners 0, deadlines 1. Negotiations 14/25
[0.37, 0.73]. Questions 185/200 = 92.5% [0.880, 0.954] (rules-only 184/200), 12 confidently wrong.

### Tests added this round
- `test_sunday_r5_encoder.py`: the encoder.
- `test_sunday_r5_meeting_classifier.py`: the proposer, determinism, performance budgets, and dev10/dev11 floors in
  both modes.
- `test_sunday_r5_conditional.py`: 59 tests across English, Hindi, Telugu and code-switched text: detection,
  lifecycle, blocked tasks, cross-meeting resolution, Ask, memory, overdue and API.
- `apps/sunday/e2e/r5-conditional.spec.ts`: the conditional-decision browser test.
- `test_sunday_r5_ask.py`: the classification/retrieval split, spies proving no tool call, recipes, personal finance,
  floors in both modes.
- `test_sunday_r5_kirana.py`: one test per failure category, in all six languages.
- `test_sunday_r5_qa.py`: 32 independent-QA regressions.
- `test_sunday_r5_blind5_eval.py`: count-based floors with no case ids.
- Floors were raised on several development sets; none was lowered.
- Corrected tests:
  - the `workflows.spec` timestamp regex. Typed lines show the IST clock time; the old regex fails on 6eb066b too.
  - the AI-regression overdue oracle, which now follows the documented contract.

## R4. Round 4: acceptance gap closure (2026-11-17)

### Final clean regression (commit a42272d, fresh throwaway Postgres 17, migrated and seeded from scratch)
| Suite | Result |
|---|---|
| Backend `pytest apps/api/tests` | **2982 passed, 0 failed**, 46 skipped, 1 xfailed |
| Skips | all 46 in the four files pinned to port 54330 (Windows reserves it here): seed_integrity 16 lines, ledger 10, forecasting, sim_clock |
| Pinned files run against the test DB | forecasting + ledger + sim_clock 33 passed; seed_integrity (as `ss_seeder`) 33 passed |
| xfail | 1: dev2 meeting d13 (strict, documented). The two round-3 dev5 withdrawn-kept xfails now pass and were removed |
| Migrations | `check_migrations.py --against origin/main`: 33 OK; 33 applied |
| Sunday web | lint clean, `tsc` clean, vitest 155 passed, production build OK |
| SecondSeat web | lint clean, `tsc` clean, vitest 73 passed, production build OK |
| Browser (Playwright, production build, real local STT) | **38 passed** |

An earlier full run on 6f1153d failed one browser test: the live-voice negotiation. The local speech model heard "one
kilogram" as "kill a gram", so the engine read 1 g of potatoes for ₹55. The round-3 engine gives the identical result on
that transcript, so this is not a regression. The price-sanity safeguard flagged the decision ("far from the list price …
may have been misheard"), capped its confidence at 0.5, and nothing executed. Run alone, the test passed 3 of 3. This is
the known speech flake under load (FINAL_EXECUTION_REPORT.md §R4.3).

### Evaluation (synthetic)
blind4 is held-out (aggregate only). blind3 is development data since round 4. Full table: FINAL_PRODUCT_STATUS.md §3.

| Set | Measure | Before (30b8f7c) | After (a42272d) |
|---|---|---|---|
| blind4 | decisions P / R | 0.833 / 0.147 | 0.895 / 0.500 |
| blind4 | actions P / R | 0.895 / 0.607 | 0.900 / 0.643 |
| blind4 | open questions P / R | 0.778 / 0.778 | 0.833 / 0.556 |
| blind4 | withdrawn current; invented owners/deadlines | 1; 0 / 0 | 0; 0 / 0 |
| blind4 | negotiations | 19/25 | 19/25 |
| blind4 | questions; confidently wrong | 138/160; 11 | 147/160; 8 |
| blind3 (dev) | decisions; negotiations; questions | 0.917 / 0.647; 22/25; 150/160 | 1.0 / 1.0; 25/25; 160/160 |

### Tests added this round
- `test_sunday_r4_kirana.py`: dev6 has 55 negotiations. 17 targeted tests fail on 30b8f7c.
- `test_sunday_r4_ask.py`: dev6 has 319 questions. 74 tests fail on 30b8f7c.
- `test_sunday_r4_meetings.py`: 31 cases, 22 of which fail on 30b8f7c. dev6–dev9 meeting sets are registered in
  `test_sunday_meetings_eval.py` with floors.
- `test_sunday_r4_qa.py`: independent QA. 14 defect tests fail on 6f1153d. It also has controls and API tests for
  safeguards: exact-terms confirm, idempotent confirm, completed sales never overwritten, tenant isolation, and a
  withdrawn plan absent from Insights, memory, Ask and the overdue list.
- `test_sunday_r4_blind4_eval.py`: blind4 floors, count-based, with no case ids.
- Floors were raised in `test_sunday_r3_blind3_eval.py`; none were lowered.

### Security and secrets
- Secret scan: the round-4 diff and the whole tracked tree were checked for credential patterns (provider keys, private
  keys, tokens, URLs with passwords). Nothing was found.
- Only the four documented `.env` templates are tracked, and none changed this round. No new dependencies.
- New regexes were timed on 10–50 kB adversarial input by QA. Field limits bound them (4,000 characters per utterance,
  500 per question). The worst case is a six-turn Kirana conversation of 4,000-character "1,1,…" turns: 8.6 s (8.4 s
  before round 4). Nothing crashed.

## R3. Round 3: final product completion (2026-11-17)

### Final clean regression

**Code under test.** Commit `ec9ef94`: every round-3 workstream, the independent QA pass and the coordinator's fixes.
The working tree differed only by four documentation files, and no code changed during the run.

**Environment.** A fresh throwaway `postgres:17` on 127.0.0.1:54430, with all **33 migration files** applied to an empty
database (`ss_admin.schema_migrations` = 33; numbering gaps at 0008, 0009, 0023 and 0035). Seeded with the CI demo data.
Speech recognition: local faster-whisper `tiny.en`. Sarvam was mocked (no key). The LLM was `none` or a stub.

**Each row is a separate run. The counts are not added together.**

| # | Suite | Result |
|---|---|---|
| 1 | `scripts/check_migrations.py --against origin/main` | 33 checked, OK |
| 2 | Migrations on an empty database | 33 applied |
| 3 | Backend, `pytest apps/api/tests -q -p no:cacheprovider -rs` | **2686 passed, 0 failed, 46 skipped, 3 xfailed** (11 min 26 s) |
| 4 | Forecasting, ledger, simulation clock against the same database | **33 passed** |
| 5 | Seed integrity as the seeder role | **33 passed** |
| 6 | Sunday web: lint / tsc / `next build` | clean / exit 0 / compiled |
| 7 | Sunday browser (Playwright, 38 specs, production build, live microphone path with real local STT) | **38 passed** (3.1 min) |
| 8 | SecondSeat web: lint / tsc / build | clean / exit 0 / compiled |
| 9 | Sunday Vitest and SecondSeat Vitest **in run 6/8** | **did not start** (see the note below) |
| 10 | Rerun after the environment fix: Sunday Vitest / SecondSeat Vitest | **155 passed (13 files)** / **73 passed (6 files)** |
| 11 | Round-3 blind set scored on this code (aggregate) | identical to the final figures in §"Synthetic evaluation" |

**Note on run 9: a coordinator error, now fixed.** While removing the QA worktree, the coordinator ran
`git worktree remove` before unlinking the worktree's `node_modules` junctions. That deleted the contents of both apps'
`node_modules`.
- **Restore:** both were reinstalled with `npm ci` from their unchanged, committed `package-lock.json` files.
- **What still broke:** `npm ci` skipped the Windows `@rolldown/binding-win32-x64-msvc` optional binding (npm's
  optional-dependency issue), so Vitest could not start in run 9.
- **Fix:** that exact pinned version (1.2.19, from the lockfile) was installed with `--no-save`, so no package file
  changed, and both unit suites passed (run 10).
- **Unaffected:** builds and browser tests do not use that binding and passed in the run itself.

**Skips (46), all investigated.** They are the four files that default to CI's port 54330, which Windows excludes on
this machine:

| File | Skipped |
|---|---|
| seed integrity | 32 |
| ledger | 10 |
| forecasting | 3 |
| simulation clock | 1 |

Runs 4 and 5 run every test in those files against this database, and all pass. No other test skips.

**Expected failures (3, strict).** All three are meeting development cases that are documented as unsupported:
- dev2 d13: an "I agree" from an unattributed speaker cannot ratify a proposal.
- dev5: two withdrawn decisions are still reported as decisions.

**Earlier full runs this round (traceability, superseded).** Each workstream ran the full suite once on its own
database:

| Run | Result |
|---|---|
| Kirana | 1860 passed |
| AI | 1860 |
| Security | 1821 |
| Reorder | 1820 |
| Audio | 1903 |
| Language | 1936 |
| Meetings | 1892 |
| Frontend | 2410 |
| Privacy | 2407 passed, 3 failed (own test fixture, fixed) |
| Kirana 3c | 2465 passed, 1 failed (blind loader, fixed by the coordinator, not a regression) |
| Language 3c | 2488 passed, 1 failed (timing, passes alone) |
| Meetings 3c | 2487 passed |
| QA, at 341a7ae before its fixes | 2670 passed |
| QA, after its fixes | 2682 passed, 46 skipped, 3 xfailed |
| QA Playwright | 38 passed (one live-voice flake in 5 runs: under load the STT misheard the first sentence) |

### Synthetic evaluation (the honest measures)

**Round-3 blind set.** Written by a separate author who never read the code, before any round-3 change was merged:
20 meetings, 25 negotiations, 160 questions. Scored in aggregate only, never tuned on. Decisions labelled on the
agreement line also match the proposal line (rule declared in advance).

| Measure | c90a90e | After wave 1 | **Final (ec9ef94)** | Target |
|---|---|---|---|---|
| Decisions P / R | 0.333 / 0.176 | 0.700 / 0.412 | **0.917 / 0.647** | ≥ 0.90 / ≥ 0.80 (recall not met) |
| Actions P / R | 0.929 / 0.897 | 0.963 / 0.897 | **1.000 / 0.931** | ≥ 0.90 / ≥ 0.90 (met) |
| Open questions P / R | 0.692 / 0.818 | 0.692 / 0.818 | **0.900 / 0.818** | — |
| Owners / deadlines accuracy | 1.0 / 1.0 | 1.0 / 1.0 | **1.0 / 1.0** | — |
| Invented owners / deadlines | 0 / 0 | 0 / 0 | **0 / 0** | 0 (met) |
| Withdrawn decisions still current | 5 | 2 | **1** | 0 (not met) |
| Negotiations | 18/25 | 21/25 | **22/25** | — |
| Questions (all) | 126/160 | 144/160 | **150/160 = 93.75%** | ≥ 95% (not met) |
| — per family (en / hi-deva / hi-rom / mix / te-rom / te-tel) | 17/23/21/19/23/23 | 19/28/23/20/27/27 | **19/29/24/20/29/29** | |
| Confidently wrong routing | 21 | 6 | **4** | — |

**Independent development data (dev5).** A second outside author wrote it.
- **First pass on the code before improvement** (honest generalisation estimates): meetings decisions P 0.70 / R 0.32;
  questions 201/240 (83.8%); negotiations 29/40 (72.5%).
- **Held-back check third, before → after:** meeting decisions P 0.33 / R 0.14 → P 0.50 / R 0.29 (7 gold decisions);
  questions 68/80 → 70/80; negotiations 9/13 → 13/13. The negotiation check was partly seen before the split.

**Development sets (tuned on; not estimates).**
- Kirana fixtures: 121/121.
- Meetings dev to dev4: about 1.0.
- Question dev sets: 288/288 and dev5-dev 160/160.

**Older held-out sets (kept as floors).**
- Round-2 blind: 15/15 negotiations; meeting and question floors pass.
- Round-1 held-out meetings: decisions P 1.000 / R 1.000, actions R 0.857.

### Tests added this round

| File | Covers |
|---|---|
| test_sunday_r3_kirana.py, test_sunday_r3c_kirana.py | owner decisions 1–2, product-less revisions, withdrawals, the 12 invariants through HTTP; dev5 negotiations and unseen wordings |
| test_sunday_r3_reorder.py | one reorder calculation across every surface, overrides, packs, history fallback, an 8,400-case property grid |
| test_sunday_r3_meetings.py, test_sunday_r3c_meetings.py | act classifier, lifecycle, cross-meeting supersession, retrieval, negative battery |
| test_sunday_r3_lang.py, test_sunday_r3c_lang.py | language identification, routing, clarification, out-of-scope guard, English byte-identity, the 13 formerly blind failures |
| test_sunday_r3_security.py | logout revocation, login throttle, cross-site refusal, log-line safety, NUL → 422, headers, body limits over real sockets |
| test_sunday_r3_audio.py; Vitest audio_resample, audio_lifecycle | anti-aliased resampling, Sarvam retry policy, quiet-counter resume, capture lifecycle |
| test_sunday_r3_ai.py, test_sunday_r3_automation.py | pipeline stages, malformed LLM output, tool-call gate, stale-approval revalidation, fault injection at every job stage with real worker processes |
| test_sunday_r3_privacy.py | redaction of one conversation; whole-database search for leftovers; business records unchanged |
| test_sunday_r3_qa.py, test_sunday_r3_final.py | QA findings: revised-price edit, redacted supersession, redaction races and rollback, price-sanity flag, redacted meetings out of Ask |
| test_sunday_r3_blind3_eval.py | round-3 blind floors |
| Playwright r3-contract, r3-privacy; Vitest decision, reorder, meetings, neverSpeaks, privacy, format | the round-3 UI contract, never speaks, redaction UI |

## A. Final engineering hardening round (2026-11-17)

Final clean regression on commit `c9bd83f` (all six hardening workstreams, the independent QA pass and the coordinator's
fixes merged). The working tree differed from it only by four documentation files, and no code changed while it ran. A
fresh throwaway `postgres:17` on 127.0.0.1:54430, all **28** migrations (0031 is new) applied to an empty database, CI
demo seed, local faster-whisper `tiny.en`, Sarvam mocked (no key), LLM `none` or a stub.

**Each row is a separate run. The counts are not added together.**

| # | Suite | Result |
|---|---|---|
| 1 | `scripts/check_migrations.py --against origin/main` | 28 checked, OK |
| 2 | Migrations on an empty database | 28 applied |
| 3 | Backend, `pytest apps/api/tests -q -p no:cacheprovider -rs` | **1783 passed, 0 failed, 46 skipped, 2 xfailed** (13 min 24 s) |
| 4 | Forecasting, ledger and simulation-clock files pointed at the same database | **33 passed** |
| 5 | Seed integrity, as the seeder role | **33 passed** |
| 6 | Sunday web: lint / `tsc --noEmit` / Vitest / `next build` | clean / exit 0 / **55 passed** / compiled |
| 7 | Sunday browser tests (Playwright, 30 specs), same database after run 3 | **29 passed, 1 failed** (see below) |
| 8 | SecondSeat web: lint / tsc / Vitest / build | clean / exit 0 / **57 passed** / compiled |
| 9 | Sunday browser tests rerun on a freshly seeded database, commit `c44e19b` (the spec fix below), fresh production build | **30 passed** (2.2 min) |

**The one browser failure (run 7) and its fix.** `live-voice.spec.ts` read the conversation as soon as "Okay, 55"
appeared in the live transcript log and saw the potato transaction still NEGOTIATING. The database afterwards held the
same four transcribed lines and the transaction AGREED at ₹55 with a pending decision. Replaying the four lines through
the engine also gives AGREED. Cause: the log shows the in-progress (partial) text as well, so the line can be on screen
before it is stored and analysed; this run was slower (4.5 min against 2.4 min before). The test now polls the stored
conversation for the agreement (30 s limit) and then makes the same assertions (commit `c44e19b`). This is a test timing
fix, not a product change; run 9 is the full suite again with it.

**Skips (46), all investigated.** All 46 are in the four files whose default database is CI's port 54330 (excluded by
Windows on this machine): seed integrity 32, ledger 10, forecasting 3, simulation clock 1. Runs 4 and 5 run every test in
those files against the test database: all pass. No other test is skipped.

**Expected failures (2, strict).** Meeting dev set m15 (Telugu "Final ga" is ambiguous and deliberately not a decision
cue) and new dev set d13 (an unattributed proposer followed by "I agree" cannot be ratified, because the speakers cannot
be told apart). The three Kirana expected failures of round 1 are fixed and removed.

### Tests added this round

| File | What it covers |
|---|---|
| test_sunday_h2_security.py (14 functions) | no transcript, secret, URL, token or SQL parameter in error logs; body cap with and without Content-Length; upload, audio and per-field limits kept |
| test_sunday_h2_kirana.py (41 tests) | later-turn bundle, distributive quantities (8 language variants), revision after agreement, negatives, DB decision refresh |
| test_sunday_h2_meetings.py (27) | ratification, settling phrases, withdraw-and-replace, bare imperatives, Hindi/Telugu forms, five kinds kept apart, negatives |
| test_sunday_h2_reorder.py (5) | Insights, Ask and proactive purchase order give the same quantity, both businesses, against independent SQL |
| test_sunday_h2_reports.py (10) | report retry, backoff, dead-letter, partial writes, races, stale leases, original IST day |
| test_sunday_h2_multilingual.py (10) | 164 Hindi/Telugu questions vs their English twins; "kal" by tense; spelling and script variants; English unchanged |
| test_sunday_h2_qa.py (40) | independent QA: 413 over real HTTP, access-log redaction, address words never owners, English words stay English, 0031 upgrade and isolation, real worker processes |
| test_sunday_h2_integration.py | job errors as type and SQLSTATE; proposals and withdrawn decisions stored, shown, never decisions, memories or answers; reported speech, injected commands and casual remarks never decisions or tasks |
| test_sunday_h2_blind_eval.py | blind meetings, negotiations and 100 questions at their measured floors |
| e2e/h2-qa.spec.ts | meetings page: proposals, withdrawn decisions and ratified decisions with their evidence |

Stability fixes, without weakening any assertion: the live-audio provider-failure race (also failed on the base commit),
three timing guards now measured as best-of-N, the worker-restart test now running passes until its job is done
(reproduced with 12 stale leases), and the live-voice spec above.

### Synthetic evaluation, before (6d7e79d) and after

| Set | Before | After |
|---|---|---|
| Kirana fixtures (90) | 87/90 | 90/90 |
| **Blind negotiations (15)** | 6/15 | 15/15 |
| Held-out meetings, decisions P / R | 1.000 / 0.625 | 1.000 / 0.875 |
| Held-out meetings, actions P / R | 1.000 / 0.714 | 1.000 / 0.857 |
| **Blind meetings, decisions P / R** | 0.333 / 0.100 | 0.600 / 0.300 |
| **Blind meetings, actions P / R** | 1.000 / 0.724 | 1.000 / 0.931 |
| **Blind meetings, deadlines P / R** | 1.000 / 0.824 | 1.000 / 0.905 |
| Invented owners / deadlines, every set | 0 / 0 | 0 / 0 |
| **Blind questions (100), routed correctly** | 45/100 | 87/100 |

The blind sets were written by a separate author without reading the code, before this round's changes were merged.
They are still synthetic: none of these numbers is a real-world accuracy figure.

## B. Round 1: final local product completion (2026-11-16)

Final clean regression on the integrated commit `26ea0c1`, after all seven workstreams' changes were
merged and before this report was written. The working tree differed from that commit only by two new documentation files.
No code was changed while the regression ran.

Database: a throwaway `postgres:17` container on 127.0.0.1:54430, created for this run, with all 27 migrations applied
to an empty database and seeded with the CI demo data (the public `localdev` CI passwords). Speech: local faster-whisper
`tiny.en`. Sarvam: no key; every Sarvam test uses a mock. LLM: `none`, and LLM tests use a stub provider.

**Each row is a separate run. The counts are not added together.**

## 1. Final regression

| # | Suite | Command | Result |
|---|---|---|---|
| 1 | Migration integrity | `python scripts/check_migrations.py --against origin/main` | 27 checked, OK |
| 2 | Migrations on an empty database | `scripts/migrate.py` (via the agent DB script) | 27 applied (`ss_admin.schema_migrations` = 27) |
| 3 | Backend, all tests | `pytest apps/api/tests -q -p no:cacheprovider -rs` | **1597 passed, 0 failed, 46 skipped, 4 xfailed** (7 min 3 s) |
| 4 | Forecasting, ledger, simulation clock, pointed at the same database | `pytest test_forecasting.py test_ledger.py test_sim_clock_harness.py` with `TEST_DATABASE_URL`, `TEST_OWNER_DATABASE_URL`, `SIM_HARNESS_DATABASE_URL` | **33 passed** |
| 5 | Seed integrity, as the seeder role | `pytest test_seed_integrity.py` with `TEST_DATABASE_URL` (ss_seeder) | **33 passed** |
| 6 | Sunday web: lint | `npx next lint` | no warnings or errors |
| 7 | Sunday web: types | `npx tsc --noEmit` | exit 0 |
| 8 | Sunday web: unit | `npx vitest run` | **55 passed** (6 files) |
| 9 | Sunday web: production build | `npx next build` | compiled |
| 10 | Sunday browser tests (Playwright, production build, API with faster-whisper, real microphone path with synthesised WAVs) | `npx playwright test` | **29 passed** (2.4 min) |
| 11 | SecondSeat web: lint / types / unit / build (regression check) | same four commands in `apps/web` | clean / exit 0 / **57 passed** / compiled |

### Skipped tests (all 46 investigated)

The only group: four files whose default database address is `localhost:54330`, which is CI's database port.

| File | Skipped in run 3 |
|---|---|
| test_seed_integrity.py | 32 |
| test_ledger.py | 10 |
| test_forecasting.py | 3 |
| test_sim_clock_harness.py | 1 |

On this Windows machine, port 54330 sits inside an excluded port range (54246–54345), so Docker cannot bind to it.
GitHub CI runs its database on 54330, so these tests run there. Runs 4 and 5 point the same four files at the local test
database through their environment variables: every test in them passes (66 tests, which includes the 46 that skipped in
run 3). No other test is skipped.

### Expected failures (4, all strict, so an unexpected pass fails the run)

- Kirana fixtures en-16 (bundle price in a later turn), hi-17 ("aadha aadha kilo X aur Y"), en-17 (price correction after
  agreement without a correction word).
- Meeting eval m15: Telugu "Final ga" is ambiguous and deliberately not a decision cue.

## 2. What the suites cover

| Area | Main test files |
|---|---|
| Business logic, decisions, money, races, IST windows | test_sunday_backend_logic (new), test_sunday_api, test_sunday_actions, test_sunday_integrity, test_sunday_analytics |
| Tenant isolation and RLS | test_sunday_isolation, test_sunday_rls, test_sunday_qa_integration (new) |
| Kirana voice and negotiation | test_sunday_kirana_fixtures (90 fixtures, new), test_sunday_kirana_engine (new), test_sunday_kirana_pipeline (new), test_sunday_negotiation*, test_sunday_speaker, test_sunday_multilingual, test_sunday_voice_pipeline, test_sunday_sarvam, test_live_audio_unit |
| Meetings | test_sunday_meetings_eval (32 meetings, new), test_sunday_meetings_pipeline (new), test_sunday_meeting_extract, test_sunday_meetings_intel, test_sunday_meetings_live |
| Ask Sunday, memory, LLM grounding, injection | test_sunday_ai_regression (new), test_sunday_reasoning, test_sunday_llm, test_sunday_memory_engine, test_sunday_insights |
| Automation | test_sunday_automation_reliability (new; includes two OS worker processes), test_sunday_jobs, test_sunday_proactive, test_sunday_hardening |
| Security | test_sunday_qa_integration (new), test_config_redaction, security tests across the suite |
| Decision evidence timestamps | test_sunday_integration_evidence (new) |
| Browser | e2e: sunday, intelligence, live-voice, mic-denied, demo-recording, failure-modes, workflows (new, 6 tests) |

## 3. Earlier runs during the mission (for traceability, superseded by section 1)

| Run | Result |
|---|---|
| Backend workstream, full suite on its database | 1352 passed, 46 skipped |
| AI workstream, full suite | 1358 passed, 46 skipped |
| Kirana workstream, full suite | 1461 passed, **1 failed** (`test_live_audio_unit::test_provider_failure_discards_the_segment_and_stops_the_stream`, passed 3/3 alone), 46 skipped, 3 xfailed |
| Automation workstream, full suite | 1360 passed, **1 failed** (its own new test's isolation; fixed), 46 skipped |
| Meetings workstream, full suite | 1414 passed, 46 skipped, 3 xfailed |
| Frontend workstream, Playwright | baseline 22 passed 1 failed; after fixes 29 passed |
| QA on the integrated commit `1a52051`, before its fixes | 1582 passed, **1 failed** (data-dependent LLM grounding; fixed), 46 skipped, 4 xfailed; Playwright 23 passed, 1 failed, 1 skipped, 4 not run (fixed) |
| QA after its fixes | 1597 passed, 46 skipped, 4 xfailed; Playwright 29 passed |

The live-audio failure in the Kirana run did not reappear in the QA runs or the final regression. It is recorded here as
a possible timing flake under load, not as fixed.

## 4. What these results do not show

- Real-world accuracy (no real shop, meeting or participant).
- Live Sarvam or live LLM behaviour (mocks only).
- GitHub CI on this commit (not readable from this environment; see NEXT_EXECUTION_REPORT.md §4).
- Hosted behaviour (nothing deployed).

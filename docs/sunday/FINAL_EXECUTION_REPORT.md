# Sunday: execution report

# Part R6. Round 6: Kaira — generalisation, intelligence quality and product identity (2026-11-18, latest)

Start 13f5e9c; frozen code 7ffadb7. **Not pushed:** this round's brief allows pushing only with explicit authorisation.
None of the following happened: deployment, a merge into `main`, production changes, paid services or cloud inference,
real recordings or personal data.

## R6.1 Owner decisions taken during the round
1. **Model download:** multilingual-e5-base int8 ONNX only, 278.7 MB plus its tokenizer, revision d128750, into the
   local Hugging Face cache, never into git. A research agent reviewed more than 25 candidates using metadata only;
   the small local LLM was not approved.
2. **Meeting settling-reply rule:** off by default.
3. **Meetings:** **policy-only**. The optional recall changes stay on the local branch `r6/meet6`, after both sealed
   sets showed lower decision precision, whether the rule was on or off.
4. **Blind5 negotiation floor:** left failing and reported. The round-6 unidentified-voice policy contradicts the
   blind5 author specification.

## R6.2 How the work was done
1. **Independent data.** Authors wrote only from a written round-6 specification, with no code, docs, tests or prior
   examples:
   - dev12 and dev13 for development;
   - blind6 as the held-out set.
   The coordinator scored dev12 and dev13 **once** before any change, giving the first-sight baselines. Agents kept
   dev13 until they had frozen a candidate, then scored it once.
2. **The Kaira rename ran first**, so later work built on the renamed strings:
   - 184 user-facing occurrences changed;
   - every occurrence classified (KAIRA_RENAME.md);
   - a branding check script added.
3. **Four engineering agents** worked in parallel in isolated worktrees and databases: meetings, Kirana, Ask and
   models. Meetings was later rebuilt as policy-only.
4. **Independent QA** found and fixed 6 defects:
   - a restated withdrawn price became an agreement the owner could confirm;
   - an unidentified voice's offer agreed by the shopkeeper became agreed;
   - "ok, last price?" counted as acceptance;
   - Hindi and Telugu delete/approve commands were answered instead of refused;
   - native-script vague deadlines were not kept as words;
   - a malformed manifest could crash the model store.
5. **Freeze and score.** The code was frozen and a protocol written. The full regression ran in three modes, then
   blind6 was scored once in three configurations.

## R6.3 Integrity notes
- Blind 4 and 5 were never opened. Their aggregate floor results informed two owner decisions (settling rule,
  policy-only meetings); both were made with the owner and are disclosed here.
- Blind 6 was never opened by anyone tuning the code. It was scored once after freeze.
- No agent selected a design by blind pass/fail during development. Floors were run only at the end of each agent's
  work.

# Part R5. Round 5: intelligence architecture and acceptance (2026-11-18)

Start `6eb066b`; frozen code `c401835`. None of the following happened: deployment, a merge into `main`, production
changes, paid services or external AI APIs, real recordings or personal data.

## R5.1 Decisions taken with the owner
- **Model download:** approved for one multilingual sentence-embedding model.
  - Chosen: intfloat/multilingual-e5-small, because its vocabulary covers Telugu; paraphrase-multilingual-MiniLM's
    training languages do not.
  - Downloaded: the int8 ONNX and tokenizer only (136 MB), into the local Hugging Face cache and never into git.
  - Evaluated before use: licence, size, load time, latency, memory, determinism, failure behaviour.
- **Blind set 4:** the owner chose to have the six failed blind4 negotiations inspected. Blind4 negotiations are
  therefore development data; blind4 meetings and questions stayed unopened.

## R5.2 How the work was done
1. Independent authors worked from a written format specification, with no prior examples:
   - blind5 (held-out);
   - dev10 (informal style; the validation set for choosing between models);
   - dev11 (formal style; extra training data).
2. Four engineering agents worked in isolated worktrees and throwaway databases:
   - meeting proposer and performance;
   - conditional decisions (migration 0038, lifecycle, API, UI);
   - Ask architecture and classifier;
   - Kirana failure categories.
   The coordinator wrote the shared encoder first, so that both classifiers used one interface.
3. Independent QA found and fixed 7 defects:
   - conditional decisions accepted on inferred or vanished evidence, or on a cross-meeting topic overlap;
   - redaction not reverting a confirmed conditional;
   - Ask answering about another party's business with this business's figures;
   - discount requests read as acceptances;
   - the model layer dropping the rules' clarification options.
4. A meeting-rules follow-up (`r5/meetfix`) was **not merged**. It raised recall on untouched development halves but
   failed the blind4 decision-precision floor. Finding the cause would have meant tuning against blind4, which was
   refused. The branch is kept locally.
5. The code was frozen at c401835, and a scoring protocol was written. Then came the full regression and a single
   blind5 scoring, in two configurations.

## R5.3 Integrity notes (disclosed)
- The Ask agent ran the blind4 floor test several times while choosing between two designs (pass/fail only; no case
  opened). Its blind4 question score is therefore weaker evidence.
- The meetfix agent printed one dev5 check-set meeting and used check-set aggregates. Its branch was not merged.
- No agent opened blind5. The coordinator never opened any blind5 case.
- Machine load: four agents ran concurrently. One full backend run took about 10 h under load and 12 min on a fresh
  machine.

# Part R4. Round 4: acceptance gap closure (2026-11-17)

Start `30b8f7c` (equal to the remote, clean tree). Scope: meeting decision recall, multilingual question routing, the
three failing blind negotiations. None of the following happened: cloud services, deployment, a merge into `main`,
spending, real credentials, real recordings or real people's data.

## R4.1 How the work was done
1. **Baseline reproduced** on a fresh local database: blind3 exactly as reported in round 3 (decisions 0.917 / 0.647,
   negotiations 22/25, questions 150/160). Failing examples recorded.
2. **Evaluation integrity.** The brief asked for the blind3 failures to be analysed, which makes blind3 development
   data. So a separate author agent wrote a new held-out set, **blind4**, reading only format headers, conventions and
   the catalogue (no code, tests or other fixtures). The coordinator scored it in aggregate only, once before any
   change (30b8f7c) and on the merged/final code. Its aggregate baseline (decision recall 0.147, questions 86.3%,
   negotiations 19/25) was shared with the engineering agents as numbers only, to push for generalisation over
   blind3 sentences. No blind4 case was seen by anyone tuning the code.
3. **Three engineering agents in isolated worktrees and throwaway databases** (meetings, questions, Kirana). Each wrote
   a new development set (dev6) before changing code, fixed causes by class, and added regression tests that fail on
   30b8f7c. The meetings agent also had three more independent authors write dev7–dev9 and recorded each one's first,
   untuned score.
4. **Independent adversarial QA** on the merged code found 8 defects, 5 introduced this round (false Kirana agreements
   from a questioning/negated "ok", a bare "skip" and "no, here is 500" after a sale; false meeting decisions from
   reported speech, jokes, hopes and logistics; tasks of a reverted plan left overdue; everyday words routed to sales
   with figures). All fixed with tests. The QA agent disclosed one slip: a grep glob printed 3 lines of the older
   held-out negotiation set 1; they were not used.
5. **Coordinator**: merged with `--no-ff`, resolved two floor-file conflicts by keeping every raised floor, removed two
   quadratic scans in meeting extraction, added blind4 as a floor test (count-based, no case ids), ran the full
   regression, updated the documents.

## R4.2 Outcome
Targets on the held-out blind4 set: decision recall 0.500 and precision 0.895 (not met), action recall 0.643 (not met),
questions 91.9% (not met), withdrawn decisions current 0 (met), invented owners/deadlines 0 (met), negotiations 19/25
(unchanged). blind3 (now development data) is 100% everywhere. Details: FINAL_PRODUCT_STATUS.md §3.

## R4.3 Live-voice browser test
In the full regression the live-voice test failed once: the local speech model heard "one kilogram" as "kill a gram",
so the engine read 1 g of potatoes for ₹55. The round-3 engine gives the same result on that transcript, so this is
the known speech flake, not a regression. The safeguard held: the pending decision carried the warning "far from the
list price … may have been misheard", its confidence was capped at 0.5, and nothing executed. Rerun alone: 3 of 3 passed.

# Part R3. Round 3: final product completion (2026-11-17)

Branch `hackathon/sunday-autonomous-build`. The start commit `c90a90e` was verified equal to the remote, with a clean
tree. Scope: every locally achievable defect, the four owner decisions, independent QA, and real-world acceptance
preparation.

None of the following happened: cloud services, deployment, a merge into `main`, spending, external authorisation,
real credentials, real recordings.

## R3.1 How the work was done

**Wave 1 (parallel).** Seven implementation workstreams ran in parallel, each with its own git worktree, branch and
throwaway Postgres 17, and its own files:
- Kirana negotiation and owner decisions 1–2
- shared reorder engine
- meeting decision lifecycle
- Hindi/Telugu routing
- security
- Sarvam and audio
- AI pipeline and automation

A documentation agent wrote the acceptance protocols. A separate author wrote the round-3 blind set without reading
any code, before anything was merged.

**Wave 2.**
- The frontend audit of both apps, plus consent-withdrawal redaction.
- A second outside author wrote independent development data (dev5).
- Three generalisation workstreams (meetings, routing, negotiations) used it. Each scored the code on dev5 before
  changing anything and held back a check third.

**Wave 3.** An independent QA pass over the integrated branch, a documentation sync, the coordinator's fixes, and a final
clean regression.

**Merging.** The coordinator merged every branch. Four files received concurrent edits (`reasoning.py`,
`conversations.py`, `actions.py`, `proactive.py`); git merged all of them automatically without conflicts, and the
affected tests were re-run after each merge.

## R3.2 Defects fixed, with commits

| Area | Defect | Commit |
|---|---|---|
| Owner decision 1 | Unagreed quotes had no machine-readable label; confirm accepted them without exact terms | `a1ce75f` (merge of 9140c68; migration 0032) |
| Owner decision 2 | A revision refreshed the decision as `pending`; old approvals could be reused; the owner could confirm an unaccepted revised price | `a1ce75f`, `a722504` |
| Owner decision 2 (QA) | An owner edit of a revised, unaccepted decision made it `pending` but never confirmable | `f202e07` |
| Kirana | "Wait, 40 now" guessed among several products; withdrawals after agreement were ignored or duplicated; completed sales' terms were overwritten by re-analysis; old-vocabulary misses (Indian-English hundreds, number-word variants, quarter kilo, "do" after verbs, change requests); missing local-script aliases | `a1ce75f`, `a602115` |
| Kirana (QA) | A misheard quantity produced ₹55,000/kg with no warning | `ec9ef94` |
| Reorder | Three different formulas; demand diluted over 14 days for short histories; inputs not explained; no overrides or pack sizes | `f5a53cb` (migration 0033) |
| Meetings | Decision extraction rebuilt as dialogue acts plus a lifecycle state machine; agreements with new content, withdrawals without known cues, corrections, cross-meeting supersession; proposals and withdrawn decisions stored apart | `21281df` (migration 0034), `88cd6f8` |
| Meetings (QA) | Re-analysing a later meeting revived a redacted meeting's superseded decision | `f202e07` |
| Meetings / privacy (QA) | Redacted meetings still appeared in Ask's overdue tasks and in search | `ec9ef94` |
| Questions | Devanagari and Telugu script almost unrouted; one English exclusion list; no clarification path; out-of-scope questions routed to a business intent; three English routing gaps | `96c9ee6`, `40d3f95`, `bfd8205` |
| Questions | A mid-line `#` comment had disabled four cues (introduced in `40d3f95`; found by the documentation review) | `1604e2e` |
| Security | Logout did not end the session; the login throttle could be bypassed; no CSRF check beyond SameSite; log-line forgery; NUL → 500; missing headers | `aada7fd` (migration 0036) |
| Privacy | No in-app way to remove one conversation when consent is withdrawn; retention left quotes in decision evidence | `17256ae` (migration 0037) |
| Audio | Aliasing in 16 kHz conversion (server and browser); browser timeline drift; Sarvam retried read timeouts (double billing); quiet counter ended capture after 60 s; microphone lifecycle leaks | `ced3065` |
| AI and automation | Stale proposals approvable between scans; transient database errors failed actions permanently; raw JSON or tool-call replies accepted; oversized structured replies | `d7dc98f` |
| Interface | Sunday spoke at the counter (customers could hear it); wrong decision-history text and error messages; terms not bound to what was shown; times not IST; raw figures; idempotency keys reused; sign-out failures hidden; SecondSeat web audit items | `341a7ae` |
| Tests | The blind negotiation test silently loaded development fixtures after `load()` changed; the Kirana workflow test depended on order count | `6c0bdf8`, `f202e07` |

## R3.3 Results

FINAL_TEST_REPORT.md Part R3 has every run separately. Summary on the final commit, on a fresh database:

| Check | Result |
|---|---|
| Backend | 2686 passed, 0 failed, 46 skipped (explained), 3 expected failures |
| Port-dependent files against the test database | 66 passed |
| Migrations | 33 checked and applied |
| Browser | 38 passed |
| Sunday web unit / SecondSeat web unit | 155 / 73 passed (after the environment fix, see below) |
| Lint, type-check, build | clean in both apps |

On the blind set, meeting decisions reached P 0.917 / R 0.647, actions 1.000 / 0.931, negotiations 22/25 and
questions 150/160. **The decision-recall, withdrawn-decision and question-accuracy targets are not met.**

## R3.4 A coordinator error, recorded

While removing the QA worktree, the coordinator ran `git worktree remove` before unlinking its `node_modules`
junctions. That deleted the contents of the main repository's `apps/sunday/node_modules` and `apps/web/node_modules`.

How it was put right:
1. Both were reinstalled with `npm ci` from the unchanged, committed lockfiles.
2. The Windows `rolldown` binding that `npm ci` skipped was installed at its exact pinned version with `--no-save`.
3. No package file changed. Lint, type-check, both unit suites, both builds and the full browser suite pass.

No source, data or git history was affected.

## R3.5 Remaining work, owner decisions, owner-dependent items

See FINAL_PRODUCT_STATUS.md:
- §4 remaining engineering work;
- §5 new questions for the owner;
- §6 what each owner-dependent item blocks;
- §7 limitations.

The real-world acceptance protocols are in `docs/sunday/acceptance/`. **No test with real participants has been performed.**

---

# Part A. Final engineering hardening round (2026-11-17)

Branch `hackathon/sunday-autonomous-build`, starting commit `6d7e79d` (verified equal to the remote, clean tree). Scope:
the remaining local defects in FINAL_PRODUCT_STATUS.md §3 of round 1. No cloud service, deployment, merge into `main`,
spending, external authorisation or real credential. No real person was recorded. Sunday is **not** described as
production-ready or fully verified: every result below is local and synthetic.

## A1. How the work was done

- Six workstreams, each in its own git worktree and branch from `6d7e79d`, with its own throwaway Postgres 17, owning
  separate files: security and privacy, Kirana negotiation, meeting intelligence, reorder consistency, report retries,
  Hindi/Telugu questions.
- A seventh agent wrote **blind evaluation sets** without reading any engine code, before any change was merged: 12
  meetings, 15 negotiations, 100 owner questions (25 each in Devanagari, romanised Hindi, Telugu script, romanised
  Telugu). They were scored on `6d7e79d` (before) and on the integrated code (after), never used for tuning, and are kept
  as held-out regression floors (`test_sunday_h2_blind_eval.py`).
- The coordinator merged the branches (no conflicts) and fixed integration gaps. An **independent QA agent** then tested
  the integrated code and fixed what it found; the coordinator fixed the precision risks QA reported and reran
  everything on a fresh database.

## A2. Defects fixed, with commits

| Area | Defect | Commit |
|---|---|---|
| Security | Unexpected errors logged raw exception text (transcripts, URLs with credentials, tokens); SQLAlchemy errors carried SQL parameters | `cd4d794` (merge of `09600b9`) |
| Security | No overall request-body cap (a 2 MB login body was read and parsed) | `cd4d794` |
| Security | Stored job errors kept Postgres's own message, which quotes the bad value (e.g. a transcript) | `b3a3f4f` |
| Security (QA) | The 413 usually never reached real HTTP clients (connection reset); the access log printed query strings | `9f84aa1` (merge of `a28db41`) |
| Kirana | Bundle price given in a later turn attached to one product | `1c507dc` (merge of `368b549`) |
| Kirana | "aadha aadha kilo aloo aur pyaaz" not understood (distributive quantities) | `1c507dc` |
| Kirana | "wait, tomato 40 now" after agreement opened a second agreed sale | `1c507dc` |
| Kirana | After a price was reopened, the old pending decision could still be confirmed at the old price | `1c507dc` |
| Meetings | Ratified decisions, settling phrases, withdraw-and-replace, bare imperatives, Hindi/Telugu commitments missed | `b70cca0` (merge of `55b3652`) |
| Meetings | Proposals and withdrawn decisions computed but dropped; ratified decisions did not keep the agreeing line | `5cf8abf` (migration 0031), `c9bd83f` |
| Meetings (QA) | Forms of address and weekdays became task owners ("…, Sir", "…, Monday") | `9f84aa1` |
| Meetings (QA report) | Reported speech became a decision ("the vendor said it's final"); "It's final" turned an injected command into a decision; "take a look at this" became a task; "Rahul ne kaha woh dunga" made the speaker the owner | `cd25bb5` |
| Reorder | Insights, Ask and proactive purchase orders used three formulas (Ghee: 6,990 / 4,175 / 4,000 ml) | `22adaae` (merge of `5d6cfaf`) |
| Reports | A failed daily report was marked done and never retried; a killed worker left it stuck; a job without a date reported today's partial window | `e03f362` (merge of `14d2714`) |
| Questions | Devanagari and Telugu-script questions almost all unrouted; script and variant product names unmatched; "kal"/"ninna" ignored | `3400b0e` (merge of `0dc96d9`, `43654e2`, `f393bcc`) |
| Questions (QA) | English questions rewritten as Hindi/Telugu ("selling well" → price) | `9f84aa1` |
| Tests | Four load- and order-dependent failures (live-audio race, three timing guards, worker recovery batching); live-voice spec read the conversation before the last line was stored | `b734f5b`, `c44e19b` |
| Evaluation | Blind held-out sets added | `b153ad3` |

## A3. Results

FINAL_TEST_REPORT.md Part A has every suite separately. In short:
- Backend 1783 passed, 0 failed, 46 skipped (all explained), 2 strict expected failures.
- The 66 port-dependent tests pass against the test database.
- Migrations: 28 checked and applied.
- Both web apps clean.
- Browser tests: 29 of 30 on the first run (a test timing fault, fixed); 30 of 30 on the rerun with a fresh database.

Synthetic evaluation, before → after:
- **Blind negotiations:** 6/15 → 15/15.
- **Blind questions:** 45/100 → 87/100.
- **Blind meetings:** decisions P 0.333 / R 0.100 → 0.600 / 0.300; actions R 0.724 → 0.931.
- **Held-out meetings:** decisions R 0.625 → 0.875; actions R 0.714 → 0.857.
- **Invented owners and deadlines:** 0 on every set, before and after.

## A4. Remaining defects, owner decisions, real-world needs

FINAL_PRODUCT_STATUS.md §4 (remaining engineering), §5 (owner decisions), §6 (external dependencies), §7
(limitations). The weakest measured area is meeting decisions on unseen phrasing (blind recall 0.30).

---

# Part B. Round 1: final local product completion (2026-11-16)

Date 2026-11-16. Branch `hackathon/sunday-autonomous-build`. Scope: local engineering only. No cloud service was used or
configured, nothing was deployed, nothing was merged into `main`, no money was spent, no CallKaro resource was touched, no
Sarvam key was used, and no person was recorded.

## 1. Baseline

| Item | Finding |
|---|---|
| Starting HEAD | `55d87f0`, equal to `origin/hackathon/sunday-autonomous-build`, clean working tree |
| Changes since `55d87f0` | none |
| Previous completion mission | not executed: none of the six FINAL_* documents of this mission existed |
| Reported test results | not reused; every suite was re-run (FINAL_TEST_REPORT.md) |

## 2. Agents and how the work was isolated

Each code agent had its own git worktree and branch from `55d87f0`, plus its own throwaway Postgres 17 container (migrated
and seeded from that worktree). Each owned a set of files, so no two agents edited the same lines. The coordinator merged
the branches one by one (no conflicts), then ran the QA agent on the integrated commit, merged its fixes, and ran the
final regression.

| # | Workstream | Branch / commit | Defects fixed | New tests |
|---|---|---|---|---|
| 1 | Backend and database business logic | `agent/backend` b692e02 | 3 | test_sunday_backend_logic (10) |
| 2 | AI reasoning, retrieval, memory | `agent/ai` b10f950 | 7 groups | test_sunday_ai_regression (16) |
| 3 | Kirana voice and negotiation | `agent/kirana` 045aafc | 8 | 90 fixtures; engine (≈15), pipeline (17) |
| 4 | WovenWhale meetings | `agent/meetings` 41b5756 | 9 | 32-meeting eval; pipeline tests |
| 5 | Frontend and workflows | committed by the coordinator as 579a94b | 10 | Vitest forms, orbState; 6 Playwright specs |
| 6 | Automation and reliability | `agent/automation` 71f025e | 2 | test_sunday_automation_reliability (19) |
| 7 | Independent QA and security | `agent/qa` 12a13a3, ad2d0cc | 6 | test_sunday_qa_integration (19) |
| — | Coordinator integration | 1a52051 | 1 | test_sunday_integration_evidence (2) |

## 3. Defects fixed

Each defect was reproduced first, and the regression test failed before the fix.

**Backend**
- The 7-day dashboard revenue used a rolling 168 h window, not the IST calendar days of its own bars.
- A restock retried with the same idempotency key but a different quantity was silently ignored.
- The approval question rounded amounts to 6 significant digits (₹15241.2, ₹1e+07).

**AI and memory**
- "Running low", "changed vs last week", "overdue tasks", "pending decisions" and "top revenue products" got no answer or
  the wrong one.
- Answers had no explicit IST time window.
- Questions about other periods got this week's figures.
- Common words hijacked the meeting answer.
- The attention answer cited only some of the open decisions.
- A mocked LLM could claim actions it never took or invent names.
- Contradicting memories were both stated as fact.
- Insights suggested fractional pieces.

**Kirana negotiation**
- One acceptance covered only the last of several products priced in the same turn.
- "No, two kilo" was treated as refusing the price.
- A bare price after a quantity change was read in the wrong basis.
- A refused counteroffer lost the earlier standing offer.
- "saade teen sau" and "dedh sau" were misread.
- "for all three" was read as ₹3.
- "aata hu" was read as the product atta.
- Some Devanagari number spellings were not recognised.

**Meetings**
- Two-digit dates were missed.
- Status statements and percentages became tasks, and so did questions with deadlines.
- Vocative questions and first-person phrases invented owners.
- Requirements, hedges and past references became decisions.
- Reversed decisions were kept.
- Code-mixed meetings extracted nothing.
- A truncated WAV gave HTTP 500.
- Meeting history could not be searched by person or date.

**Frontend**
- Decision evidence showed "NaN:NaN".
- Decided cards still asked the question.
- Confirm did not bind the terms shown on screen.
- Edit and alert-settings forms gave no reasons and silently dropped values.
- API validation errors were generic.
- A failed upload blocked a retry with the same file.
- A failed batch of typed lines re-sent lines that had already succeeded.
- Meeting insights showed no evidence.
- Counter refreshes were dropped.
- Smaller input bounds were missing.

**Automation**
- Quoted and Bearer secrets were stored in dead-letter error text.
- Stale detector proposals stayed approvable after their condition had cleared.

**QA (found after integration)**
- LLM replies could state invented counts or record ids.
- A reversed meeting decision stayed in memory as a fact.
- Job failures logged secrets despite the redacted `last_error`.
- The `x-request-id` header could forge fields in the access log.
- Two browser specs failed on a fresh checkout or on correct data.

**Integration**
- Decision evidence had no `start_ms`, so decision cards could never show times.

## 4. Test results (final clean regression on `26ea0c1`; full detail in FINAL_TEST_REPORT.md)

| Suite | Result |
|---|---|
| Migrations | 27 checked OK; 27 applied on an empty database |
| Backend | 1597 passed, 0 failed, 46 skipped, 4 xfailed |
| Same 4 database-address files pointed at the test database | 33 passed; 33 passed |
| Sunday web | lint clean, tsc clean, 55 unit tests passed, build OK |
| Sunday browser (Playwright) | 29 passed |
| SecondSeat web | lint clean, tsc clean, 57 unit tests passed, build OK |

The 46 skips are the four files whose default database port (54330, CI's) is excluded by Windows on this machine. All
of their tests pass against the local test database.

## 5. Can both demonstration businesses complete their full local workflows?

**Yes, locally, with synthetic inputs.** The browser suite runs them on the production build:
- **Kirana**: login, counter, live or scripted negotiation, pending decision, clarify, edit, defer, reject and confirm,
  then stock, revenue and orders, then Ask.
- **WovenWhale**: login, meetings, upload or typed meeting, transcript with speakers and times, decisions, actions,
  owners and deadlines with evidence, memory, then Ask about the previous meeting.

Not shown: real shops, real meetings, Sarvam, a real LLM, hosted operation.

## 6. Remaining work

- Engineering that remains: FINAL_PRODUCT_STATUS.md §3, nine items. The largest is meeting-extraction recall on unseen
  phrasing.
- Owner decisions: FINAL_PRODUCT_STATUS.md §4.
- External dependencies that genuinely need the owner: §5 there.
  - Sarvam key.
  - Consenting participants.
  - Optional LLM key.
  - Hosting, CI visibility and scheduler approval: DEPLOYMENT_APPROVAL_CHECKLIST.md, unchanged and still NOT APPROVED.

## 7. Housekeeping

- The agent worktrees were removed. The `agent/*` branches are local only, fully merged and not pushed.
- Agent containers were removed. The final-regression container `sunday-agent-integ` (port 54430) is removed after this
  report.
- `node_modules` junctions used by the QA worktree were unlinked before removal; the originals are intact.

# Sunday: execution report

# Part A. Final engineering hardening round (2026-11-17, latest)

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

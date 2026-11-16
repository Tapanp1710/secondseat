# Sunday Phase 2: final report (deployment, live integration, validation)

Date 2026-11-16 · Branch `hackathon/sunday-autonomous-build` · Start commit `fb6b8bf` · Final commit and push status:
see "Git" at the end. Nothing was deployed, nothing merged into `main`, no production data touched, no paid service enabled.

## Where Sunday stands on the mission's sequence
| Stage | State |
|---|---|
| Development complete | yes (verified, PHASE_2_VERIFICATION.md) |
| Configuration complete | **no**: templates and checker are complete; real credentials do not exist yet (Sarvam, Supabase DB URL, JWT secret, cron token) |
| Live integrations verified | **no**: no Sarvam key; no LLM key |
| Deployment verified | **no**: not authorised; account blockers B-01–B-03 |
| Real-world validation | **no**: no consenting speakers, shop or meetings available; protocol and tools ready |
| Defect correction | yes for everything found: 2 product defects (one High) and 4 test or document defects fixed, with regression tests |
| Production readiness | **not ready** (PRODUCTION_READINESS_REPORT.md: 15 gates: 1 met, 1 met locally, 1 partly met, 12 open; every open gate needs the owner) |

## 1. Locally tested (this phase, after all fixes)
| Suite | Result |
|---|---|
| Backend full (`apps/api/tests`, reused local DB, `TEST_OWNER_URL` set, suite alone on the DB) | **1341 passed, 0 failed**, 46 skipped (the same port-pinned files as before) |
| Harness tests (`test_validate_recordings.py`) | 7 passed |
| Reasoning + memory engine (after fixes) | 28 passed |
| Web (`apps/sunday`): tsc / lint / Vitest | clean / clean / 34 passed |
| Browser (Playwright) | **not re-run in Phase 2** (last run: 23 passed at `fb6b8bf`; the only product change since is `/ask` wording, which the browser tests do not assert) |
| Local smoke test (`smoke_sunday.py` → 127.0.0.1:8010) | 12/12 checks passed (PHASE_2_SMOKE_TEST_REPORT.md) |
| Controlled business, business intelligence | 17 checks; 2 failed and were fixed (D-03, D-04); all pass after (BUSINESS_INTELLIGENCE_VALIDATION.md) |
| Controlled business, actions | every kind exercised: approval with exact payload hash, idempotent approval, wrong-hash refusal, negative-stock refusal, reject then approve refused, re-approve of executed refused, audit events, supplier draft refused without a supplier |
| Recording harness on the example manifest | reference-only Telugu/Hindi/English: product, quantity and price correct 3/3; "wait two minutes" trap: no sale; synthesized clip through local Whisper: ₹55 agreed correctly, WER 0.33 (mostly numerals), latency p50 631 ms |

## 2. CI verified
**No.** CI runs cannot be read from this environment (private repository, no `gh` CLI or token, no GitHub connector).
The workflow triggers on `hackathon/**`, so the Phase 2 push should have started a run. The owner must read the result
in GitHub → Actions. Every CI step was run locally and passed.

## 3. Live-provider verified
**None.** Sarvam: no `SARVAM_API_KEY` exists anywhere in the project; the client matches the documented REST contract and
was exercised only against a local fake server. LLM: none configured; all answers were `method: deterministic`.
`scripts/sarvam_probe.py` makes the first authenticated call the moment a key is set.

## 4. Deployed and smoke-tested
**No.** No deployment URL exists. Blockers: owner authorisation; Supabase organisation at its free-plan project limit
(B-01); Vercel signed in to "vikramdevunuri6's projects" (B-02); Render and GitHub not authenticated here (B-03).

## 5. Real-world validated
**Nothing yet.** Ready: KIRANA_REAL_WORLD_VALIDATION.md (protocol, matrix, pass criteria, `validate_recordings.py`),
WOVENWHALE_REAL_WORLD_VALIDATION.md (protocol, scoring sheet).

## 6. Simulated
Synthesized demo recordings (Windows SAPI voices), demo businesses `kirana`/`wovenwhale` (labelled `synthetic_demo`),
synthetic suppliers, the development transcription adapter (refused in production), the local fake Sarvam server in tests,
and the controlled business `bi_check_p2` (local only; real-data label, but test transactions).

## 7. Blocked
| Item | Needs |
|---|---|
| Live Sarvam | `SARVAM_API_KEY` (dashboard.sarvam.ai → API keys), with a usage limit set |
| LLM (optional) | a provider key, only if wanted |
| Database | a Sunday Supabase project: new organisation, a paid plan, or free a slot (never pause `callkaro-production`) |
| API host | Render account access; create the Blueprint from `deploy/render.sunday.yaml` |
| Web host | confirm the Vercel account; project with root directory `apps/sunday`, `API_ORIGIN` env |
| Scheduler | GitHub secrets `SUNDAY_API_URL`, `SUNDAY_CRON_TOKEN`, and `sunday-scheduler.yml` on `main` (D-02) |
| CI evidence | GitHub → Actions |

## 8. Known defects (open)
None of Critical/High/Medium severity. Low/enhancement: D-05 (days-of-stock differs by window, labelled), D-07
(`verified_live` never true), D-11 (run the test suite alone; set `TEST_OWNER_URL`). Full list: PHASE_2_DEFECT_REGISTER.md.

## 9. Accepted limitations
Free-tier sleep and ~4 live streams; single-instance live audio; demo-grade speaker identification; fixed `/ask` question
types; scheduled jobs need the workflow on `main`; no backups on Supabase free. PRODUCTION_READINESS_REPORT.md.

## Changes made in Phase 2
| Change | Why |
|---|---|
| `sunday/reasoning.py`: attention answer reports products at/below the owner's low-stock level; fallback sentence states exactly what was checked | D-03 (High): Sunday said "no product about to run out" while one was at its low-stock level |
| `sunday/reasoning.py`: "sell"/"sold" cues; today's revenue and orders for sales questions about today; reorder answer names its 14-day window | D-04, D-05 |
| `scripts/validate_recordings.py`, `scripts/sarvam_probe.py`, `docs/sunday/validation/manifest.example.json`, 7 tests | real-world measurement and live Sarvam evidence (D-08) |
| Tests: 3 regression tests for D-03/D-04; isolation fixture scoped to demo businesses (D-06); two memory tests made independent of database history (D-10) | |
| Docs: deployment guide corrections (D-01, D-02); the Phase 2 documents listed in docs/PROJECT_STATE.md | |

## What the owner does next (in order)
1. Confirm the accounts: which Supabase organisation (B-01) and which Vercel account (B-02) Sunday should use; give
   Render access.
2. Get a Sarvam key, set a usage limit, then run
   `SARVAM_API_KEY=… python scripts/sarvam_probe.py te.wav hi.wav en.wav --json sarvam_live.json` with three short
   self-recorded clips.
3. Authorise deployment; follow FINAL_DEPLOYMENT_GUIDE.md; run `smoke_sunday.py` against both URLs and paste the output
   into PHASE_2_SMOKE_TEST_REPORT.md.
4. Decide the scheduler route (merge `sunday-scheduler.yml` to `main`, or always-on) and set up a daily `pg_dump`.
5. Run the Kirana matrix with consenting speakers using `validate_recordings.py`, then one week in one shop; then the
   meeting validation.

## Git
Phase 2 commits on `hackathon/sunday-autonomous-build`: `522a26e` (/ask fixes + tests), `a5183bd` (tools, docs), and the
commit that adds this line (the branch head; see `git log`). Each was pushed to `origin`; no force-push, no merge into
`main`. A push triggers CI on `hackathon/**`; its result must be read in GitHub → Actions (not visible from here).

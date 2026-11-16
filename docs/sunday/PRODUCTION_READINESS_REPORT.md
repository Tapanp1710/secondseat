# Sunday: production readiness

**Verdict (2026-11-16): NOT ready for real business use.** The code is complete and passes its checks locally, and
Phase 2 found and fixed two defects in "Ask Sunday" (a false "nothing is about to run out" statement and a misrouted
sales question). Three gates are still open, and each needs the owner:

1. **No live speech provider has ever been called.** Sarvam is untested against the real service (no key).
2. **Nothing is deployed.** No authorisation yet, plus account blockers: the Supabase organisation is at its
   free-plan project limit; Vercel is signed in to a team that needs confirming; Render and GitHub are not
   authenticated in this session.
3. **There is no real-world evidence.** No real speakers, shop or meeting has been measured.

**Update (next execution mission, 2026-11-16):** verdict unchanged (NOT ready). Gate 1 re-verified on an isolated
CI-equivalent database; gates 9 and 10 now have complete measurable pass criteria; the database gate (5) has corrected
options (a new free Supabase organisation does not help: D-14). Per-gate statuses and evidence:
NEXT_EXECUTION_REPORT.md and DEPLOYMENT_APPROVAL_CHECKLIST.md.

## Gate checklist
| # | Gate | State | Evidence / what closes it |
|---|---|---|---|
| 1 | Code complete; local regression suites pass | **met** | PHASE_2_FINAL_REPORT.md test table |
| 2 | CI verified on GitHub | **open** | CI runs cannot be read from this environment; the owner opens GitHub → Actions for `hackathon/sunday-autonomous-build` and records the run for the final commit |
| 3 | Credentials configured | **open** | `env_check --production` passes on the filled `.env.production` (Sarvam key, DB URL, JWT secret, cron token) |
| 4 | Live Sarvam verified | **open** | `scripts/sarvam_probe.py` succeeds with 3+ consented clips (Telugu, Hindi, English) |
| 5 | Deployed (Supabase + Render + Vercel), migrations applied | **open** | owner authorisation + FINAL_DEPLOYMENT_GUIDE.md; blockers B-01, B-02, B-03 |
| 6 | Hosted smoke test passes (web origin and API origin) | **open** | PHASE_2_SMOKE_TEST_REPORT.md (only a local run exists) |
| 7 | Scheduled jobs run on the hosted instance | **open** | requires the scheduler workflow on `main` (D-02) or an always-on instance |
| 8 | Backups | **open** | Supabase free has no point-in-time recovery: daily `pg_dump` or a paid plan before real data |
| 9 | Kirana real-world validation meets the pass criteria | **open** | KIRANA_REAL_WORLD_VALIDATION.md §4, using `scripts/validate_recordings.py` |
| 10 | WovenWhale real-world validation | **open** | WOVENWHALE_REAL_WORLD_VALIDATION.md scoring sheet |
| 11 | Business intelligence on real data | **partly** | controlled local business: all figures correct after the D-03/D-04 fixes; repeat on the deployment with real sales |
| 12 | Actions: approval, idempotency, refusal, audit | **met locally** | controlled run: wrong hash 409, repeated approval executes once, negative stock refused, rejected cannot be approved, executed cannot be re-approved, events proposed→approved→executing→executed→verified; supplier draft refused without a supplier (none invented) |
| 13 | Security on the deployed system | **open** | re-run cross-tenant, auth and abuse checks against the hosted URL; the local isolation matrix and RLS tests pass |
| 14 | Performance on the deployed system | **open** | the laptop load test does not transfer; measure on the hosted instance (free tier estimated ~4 concurrent live streams) |
| 15 | Consent wording at the counter | **open** | owner decision (how customers are told they are being recorded) |

## Accepted limitations (documented, not defects)
- Free Render instance sleeps after 15 minutes idle (cold start 30–60 s); about 4 concurrent live streams (estimate).
- One API process holds each live stream's segmenter; scaling beyond one instance needs sticky routing and a shared
  rate-limit store (FINAL_CAPACITY_AND_COST_ANALYSIS.md).
- Speaker identification is demo-grade voice similarity, not authentication; uncertain → "unknown", which never makes
  anything executable.
- `/ask` covers a fixed set of question types; others get an honest "I can only answer …" (e.g. best seller by name,
  profit margin: no cost data is recorded).
- Days-of-stock figures depend on the window each screen uses (D-05).

## Remaining risks
| Risk | Likelihood | Mitigation in place | Owner action |
|---|---|---|---|
| Real Sarvam accuracy for kirana Telugu/Hindi speech is lower than needed | unknown | every agreement is a pending decision a person confirms; validation harness measures it | run the validation matrix before relying on it |
| A customer voice labelled as shopkeeper | low on synthetic data, unknown on real | conservative thresholds; unknown never executes | stop condition in the checklist |
| Scheduled jobs silently not running before the merge | certain on a sleeping free instance | documented (D-02) | merge the workflow file or pay for always-on |
| Data loss without backups | possible | — | daily `pg_dump` |
| Sarvam cost overrun | low | silence never sent; usage recorded per business | set a Sarvam usage limit |

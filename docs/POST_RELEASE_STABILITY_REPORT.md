# Post-release stability report (updated 14 Nov 2026, 15:41 UTC; release 12:39 UTC)

Evidence window: release to 15:41 UTC. Everything below is observed, not inferred.
Production app commit: `7f6b14c` (Render and Vercel). `main` at the time of the first check: `46b2b79`.

| Area | Evidence | Status |
|---|---|---|
| Backend health | Repeated `/api/health` → `{"status":"ok","database":"ok"}`; 48 successful health checks in the last hour of Render logs | Production verified |
| Runtime errors | Render application logs (last hour loaded): 0 × 5xx, 0 ERROR-level lines, 0 tracebacks, 0 "unhandled error" | Production verified (short window) |
| Deploys | `082bcb8` deploy succeeded; environment-update redeploy for the JWT rotation succeeded; `cde3330` (docs) did not trigger a deploy (outside `apps/api`), as designed | Production verified |
| Frontend | Vercel production `082bcb8` READY; `/`, `/login`, `/decisions` 200 | Production verified |
| Scheduled scans (GitHub Actions) | One **manual** `workflow_dispatch` run (#1) succeeded and is in the audit log at 12:42:22 UTC. The first cron slot, **15:17 UTC, did not run**: at 15:40 UTC the workflow showed only run #1, and the newest `alerts.scan_scheduled` audit entry was still 12:42:22 UTC. See *Scheduled scan investigation* below. | **Not yet observed**: no scheduled execution so far |
| In-process scans | One logged scan at 12:54 UTC (15 min after start). None after the 13:20 redeploy, because the free instance slept. | Works while awake; best-effort by design |
| Deduplication | 32 alerts, each `detected` exactly once across ≥ 6 scans (manual, scheduled, in-process, page views); 0 duplicate keys | Production verified |
| Cooldown / escalation / auto-clear | Production has no transitions yet: 32 `detected` events and 0 others at 15:40 UTC. The escalation flag (`needs_escalation`) is time-based and needs no new data; it will show on the 11 open high-severity alerts after 12:28:36 UTC on 15 Nov. Clearing and cooldown need data to change. All four paths are exercised on an isolated database by the harness below. | Production: **pending** (escalation by time; clear/cooldown blocked by static data). Isolated: **tested** |
| Ledger | 2,706 predictions, 2,568 evaluations, unchanged at 15:40 UTC. `verify_ledger` reported 0 problems at the last API check (13:4x UTC). | Production verified |
| Cold start | About 50 s on the free plan (observed during setup) | Known limit; no paid upgrade (COST_BLOCKED by policy) |

## Scheduled scan investigation (15:17 UTC slot missed)
Checked at 15:40 UTC; nothing was triggered manually to fill the gap.

| Check | Result |
|---|---|
| Workflow file on the default branch | `.github/workflows/alert-scan.yml` on `main` (since the `082bcb8` merge, 12:36 UTC). YAML parses, with triggers `schedule: "17 */3 * * *"` and `workflow_dispatch`. |
| Workflow enabled | The workflow page offers "Run workflow" and shows no "disabled" banner. |
| Repository Actions settings | Actions are enabled: CI run #34 (`c09514d`) ran and passed at about 15:00 UTC. The workflow needs no `GITHUB_TOKEN` permissions (`permissions: {}`). |
| Secrets | `SECONDSEAT_API_URL` and `ALERT_SCAN_TOKEN` exist. Manual run #1 succeeded with them. |
| Run history / logs | No scheduled run exists, so there are no logs. The only run is #1 (manual). |
| API side | `POST /api/internal/alerts/scan` returns 401 without a token, so the endpoint is up and protected. Health returns 200. |

**Conclusion.** No configuration fault was found. GitHub documents scheduled workflows as best-effort: runs can be
delayed under load and are sometimes dropped. This is not counted as a success. The next slots are 18:17, 21:17 and 00:17 UTC. If several consecutive
slots are missed, the free fallback is the in-process scan (`ALERT_SCAN_INTERVAL_S=900`). It runs only while the
Render instance is awake, and `GET /api/alerts` also triggers an idempotent scan, at most once every 10 minutes.
**To check later:** the Actions tab (event "schedule"), and
`select actor, action, count(*), max(at) from ss.audit_events where action like 'alerts.%' group by 1,2;`.
A scheduled run shows up as a new `scheduler` / `alerts.scan_scheduled` row.

## Isolated simulated-business-date harness
`scripts/simulate_business_week.py` (commit `c09514d`, test `apps/api/tests/test_sim_clock_harness.py`):
- runs against a local or CI database only, refuses any non-local host, and has no commit option;
- works inside one transaction that is always rolled back;
- appends synthetic future days (recent orders replayed 14 days later, inventory drawn down) and moves `sim_as_of` from 2026-11-10 to 2026-11-24.

Local run (14 Nov):

| Path | Result |
|---|---|
| Live forecast scoring | 145 matured live forecasts were due and 142 evaluations were written: demand 67, revenue 1, stock-out 42, supplier delay 32. The remaining 3 stayed unscored, as designed for cases with too few observations or a purchase order not yet received. Hash chain verified. |
| Alert clearing | The scan on the new data cleared 11 alerts, redetected or escalated others (3 severity escalations), and found 5 new. |
| Cooldown | One alert was resolved by hand and the scan re-run: the signal was suppressed (`suppressed: 1`) and the alert stayed resolved. |
| 24 h escalation flag | On a newly detected high alert: false at the real time, true with the service clock moved forward 25 h. |
| New model versions | At the new cutoff, live forecasts were issued as `demand-hist-avg-1.2`, `revenue-ma28-aci-1.3`, `stockout-mc-nb-1.1` and `supdelay-beta-recency-1.0`. |
| Isolation | Row counts and `sim_as_of` after rollback were identical to before (`rolled_back_cleanly: true`). |

This proves the mechanics on synthetic future data. It is **not** production evidence. The production date and
data were not changed.

## Structural limitation: static data
Production holds a fixed synthetic dataset (`sim_as_of = 2026-11-10`). Nothing advances it, which means:
- alert signals cannot change, so cooldown, auto-clear and real escalation behaviour cannot be observed;
- live forecasts (targets 11–17 Nov) can never be evaluated.

Continued monitoring alone will not produce that evidence. It needs a real data feed, or a controlled advance of the simulation clock with generated data. That is a product decision; it is listed in TECHNICAL_ROADMAP.md.

## Voice
Not verified on a physical device. The procedure and results table are in `docs/VOICE_DEVICE_TEST.md`.

## Local environment note
At about 15:15 UTC the local dev servers (API :8010, web :3100) were stopped by the host for low memory.
Production was not affected.

## Monitoring left in place
- GitHub Actions scan every 3 h, plus the in-process scan while awake.
- Both are audited in `ss.audit_events` (`actor = 'scheduler'` / `scheduler:in-process` log lines).
- To check later: `select actor, action, count(*), max(at) from ss.audit_events where action like 'alerts.%' group by 1,2;`, plus the Actions tab of the repository.

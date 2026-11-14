# Post-release stability report (14 Nov 2026, ~13:40 UTC; release 12:39 UTC)

Evidence window: about one hour after release. Everything below is observed, not inferred.

| Area | Evidence | Status |
|---|---|---|
| Backend health | Repeated `/api/health` → `{"status":"ok","database":"ok"}`; 48 successful health checks in the last hour of Render logs | Production verified |
| Runtime errors | Render application logs (last hour loaded): 0 × 5xx, 0 ERROR-level lines, 0 tracebacks, 0 "unhandled error" | Production verified (short window) |
| Deploys | `082bcb8` deploy succeeded; environment-update redeploy for the JWT rotation succeeded; `cde3330` (docs) did not trigger a deploy (outside `apps/api`), as designed | Production verified |
| Frontend | Vercel production `082bcb8` READY; `/`, `/login`, `/decisions` 200 | Production verified |
| Scheduled scans (GitHub Actions) | One **manual** `workflow_dispatch` run succeeded (12:42 UTC) and is in the audit log. Cron `17 */3 * * *`: the first natural run is due 15:17 UTC, after this report. | **Pending real-world evidence**: natural scheduled runs not yet observed |
| In-process scans | One logged scan at 12:54 UTC (15 min after start). None after the 13:20 redeploy, because the free instance slept. | Works while awake; best-effort by design |
| Deduplication | 32 alerts, each `detected` exactly once across ≥ 6 scans (manual, scheduled, in-process, page views); 0 duplicate keys | Production verified |
| Cooldown / escalation / auto-clear | No transitions yet. Escalation fires 24 h after first detection (≈ 12:28 UTC on 15 Nov). Clearing needs data to change. | **Pending**; blocked by static data (below) |
| Ledger | 2,706 predictions, 2,568 evaluations, `verify_ledger` 0 problems | Production verified |
| Cold start | About 50 s on the free plan (observed during setup) | Known limit; no paid upgrade (COST_BLOCKED by policy) |

## Structural limitation: static data
Production holds a fixed synthetic dataset (`sim_as_of = 2026-11-10`). Nothing advances it, which means:
- alert signals cannot change, so cooldown, auto-clear and real escalation behaviour cannot be observed;
- live forecasts (targets 11–17 Nov) can never be evaluated.

Continued monitoring alone will not produce that evidence. It needs a real data feed, or a controlled advance of the simulation clock with generated data. That is a product decision; it is listed in TECHNICAL_ROADMAP.md.

## Monitoring left in place
- GitHub Actions scan every 3 h, plus the in-process scan while awake.
- Both are audited in `ss.audit_events` (`actor = 'scheduler'` / `scheduler:in-process` log lines).
- To check later: `select actor, action, count(*), max(at) from ss.audit_events where action like 'alerts.%' group by 1,2;`, plus the Actions tab of the repository.

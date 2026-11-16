# Sunday Phase 2: smoke test report

## Deployed environment: NOT RUN
Sunday is not deployed (no owner authorisation for deployment; Supabase/Vercel/Render blockers B-01–B-03 in
PHASE_2_DEFECT_REGISTER.md). There is no hosted URL, so no hosted smoke result exists. When deployed, run:

```
SMOKE_EMAIL=<owner> SMOKE_PASSWORD=<pw> python scripts/smoke_sunday.py https://<vercel-url>   # also exercises the /api rewrite
SMOKE_EMAIL=<owner> SMOKE_PASSWORD=<pw> python scripts/smoke_sunday.py https://<api>.onrender.com
```
and paste both outputs below with the date and commit.

## Local run (script verification only; NOT deployment evidence)
2026-11-16, API on http://127.0.0.1:8010 (uvicorn, local Postgres 17, `LIVE_STT_PROVIDER=none`, inline worker), owner of
the controlled business `bi_check_p2`:

```
ok    API health                             22 ms  ok
ok    worker health                          40 ms  mode=inline queued=0 dead=35 heartbeat_age_s=1.1
ok    sign in                               433 ms  signed in
ok    speech provider health                 15 ms  provider=none ready=False verified_live=False
ok    businesses                             18 ms  bi_check_p2(live)
ok    summary                                42 ms  ['revenue_today_paise', 'revenue_7d_paise', 'orders_today', 'pending_decisions']
ok    analytics (7 days)                     99 ms  live
ok    ask                                    55 ms  intent=attention_today method=deterministic
ok    notifications                          28 ms  unread=1
ok    operations                             22 ms  open=1
ok    memories                               23 ms  3 shown
ok    unknown business is 404                17 ms

All checks passed.
```
`dead=35`: test artefacts in the local test database (jobs the failure-path tests park as dead on purpose), not defects.
`provider=none ready=False`: live speech deliberately off in this run; on the deployed API this line must read
`provider=sarvam ready=True`, and live speech counts as verified only after `scripts/sarvam_probe.py` succeeds.

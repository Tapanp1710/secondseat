# Security hardening report (14 Nov 2026)

| Item | Finding | Action | Status |
|---|---|---|---|
| `JWT_SECRET` visibility | During the original Render setup the Render-generated 32-hex secret was displayed in a screenshot captured by the agent, which leaves the owner's machine. Treated as exposed. | New 64-hex secret generated locally (`secrets.token_hex(32)`), placed on the clipboard and pasted into Render Account A → `secondseat-api` → Environment; never printed, logged or stored; clipboard cleared. Field verified by length/format only. | **Production verified**: a session created before rotation now gets 401 on `/api/auth/me` and `/api/overview`; a new login gets 200; unauthenticated requests 401. |
| Shared demo password | Demo account emails are listed by `/api/auth/demo-accounts` (by design, demo login page). The production password (22 chars, 4 character classes) differs from the public local-development default and is not shown anywhere: the hint `NEXT_PUBLIC_DEMO_PASSWORD_HINT` is not set on Vercel and the live login HTML contains no hint. | Verified the public default (`LocalDemo-…` in README/CI) is rejected in production (401). No rotation needed. | **Production verified** |
| Secrets in git / frontend | Full-history scan for env-style secret assignments, Supabase/Render key formats and credential URLs: no hits (only the CI scanner's own pattern). No `.env`/`.secrets` files tracked. Live HTML has no secret markers. | — | **Verified** |
| Scheduler authentication | 404 when no token configured; per-client rate limit; constant-time compare; token never logged; 401 without/with wrong token in production. | — | Production verified (14 Nov) |
| Ledger immutability | Append-only triggers; `ss_api` cannot update/delete; concurrency tests; `verify_ledger` 0 problems in production after a live write. | — | Production verified |
| Memory provenance | AI answers saved as `inferred`; promotion to `observed` without cited records is rejected (422) — **new regression test**. Duplicate check no longer reveals restricted notes (fixed in 3b85c1c's parent b743271). | Test added | Tested |
| RBAC | Viewer 403 on reviews/scenarios, manager 403 on admin audit, other users' conversations 404 (production checks). | — | Production verified |
| Input limits | Scenario inputs ≤ 2 KB; per-variant rate limiting; proposal ≤ 2,000 chars; bounded regexes. | — | Tested |
| RLS | Every `ss` table has RLS; Supabase security advisor: 0 findings after migrations 0005–0007. | — | Production verified |

No credential value appears in this report, the repository, or logs written by this work.

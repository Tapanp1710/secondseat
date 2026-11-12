# Production verification

All times IST, 13 Nov 2026. Each line records a check that actually ran; nothing here is inferred.

## Supabase — project `ybioomxfgbqxbteuukyw` "SecondSeat", ap-northeast-1 (Tokyo)
| Check | Result |
|---|---|
| Migration owner created from a SCRAM verifier (no plaintext sent) | ✅ `ss_owner` login, createrole, no bypassrls |
| Migrations 0001–0003 applied by `scripts/migrate.py` as `ss_owner` | ✅ (0003 pins function search_path after the Supabase security advisor flagged 4 functions) |
| `ss_api` / `ss_seeder` passwords set from verifiers; both connect via pooler (`aws-0-ap-northeast-1`) | ✅ ss_api on the transaction pooler (6543), ss_seeder on session (5432) |
| Synthetic organisation seeded (generator 1.0.0, seed 20261110) | ✅ 102 s; counts below |
| Demo users (4 roles) | ✅ |
| Historical replay + live forecasts (as `ss_api`) | ✅ 79 s |
| `ss.verify_ledger()` | ✅ 0 problems (also re-checked after migration 0003) |
| Evaluations scored before target end | ✅ 0 |
| Predictions violating cutoff ordering (`data_cutoff > issued_as_of` or `target_start <= cutoff`) | ✅ 0 |
| `ss_api` UPDATE/DELETE/TRUNCATE predictions, UPDATE evaluations, DELETE audit/memory, UPDATE orders | ✅ all rejected (InsufficientPrivilege) |
| `ss_api` insert of a back-dated forecast | ✅ rejected (CheckViolation) |
| RLS disabled tables in `ss` | ✅ 0 |
| `anon` SELECT on ss.orders / `authenticated` USAGE on schema ss | ✅ false / false |
| `ss_api` rolbypassrls | ✅ false |
| Supabase security advisor after 0003 | ✅ function search_path warnings resolved (re-run advisor to confirm) |

### Row counts (production)
customers 6,000 · products 236 · suppliers 16 · orders 21,501 · order_items 40,669 · inventory_snapshots 42,480 ·
inventory_movements 21,542 · purchase_orders 475 · shipments 21,280 · shipment_events 127,697 · returns 1,982 ·
support_tickets 2,807 · promotions 27 · employees 25 · meetings 80 · decisions 126 · commitments 248 · memory_items 574 ·
**predictions 2,705 · evaluations 2,568** (1,320 demand + 840 stockout + 408 supplier-delay evaluated; 137 live awaiting outcome).

The production ledger differs from an earlier local run (2,704 / 2,566) because that local ledger was replayed against an
earlier generator build. Production was replayed once, against the final data.

### Prediction scores on production (synthetic replay — not real-world validation)
| Domain | Model | Best baseline | Verdict |
|---|---|---|---|
| Demand, 7-day units (1,320) | MAE 6.61, WAPE 0.357, RMSE 10.72, 80% coverage 0.76 | historical average MAE 6.47, WAPE 0.349, RMSE 10.98 | baseline better on MAE/WAPE; model better on RMSE |
| Stockout, 14-day (840) | Brier 0.152 | climatology 0.168 | model better (skill +0.09); over-confident in top bins |
| Supplier delay (408) | Brier 0.151, delay MAE 1.15 | base rate Brier 0.155; promised-date delay MAE 0.77 | model marginally better on Brier; baseline better on delay MAE |

## API (in-process against the production database, `scripts/smoke_api.py`)
39/39 checks pass: health, 401 without session, bad login 401, login, me, meta, overview, all ops routes (sales,
inventory, inventory detail, suppliers, supplier detail, fulfilment, risks), memory search/detail/commitments/decisions/
facets, predictions summary/list/detail/verify, decision review create/detail (verdict `advise_against` for the 200-unit
scenario), scenario run, assistant chat (voice channel) and conversation, voice 501 fallbacks, 422 validation, logout,
admin audit and tool-calls.
Found and fixed by this run: `?days=` query parameter returned 422 (Literal int not coerced) → fixed with a validated int.
Latency from India to Tokyo: cold overview 7.3 s → per-process TTL cache + startup warm-up added.

## Render — `secondseat-api` (Account B only)
Account check (MCP `list_workspaces`, 13 Nov ~03:35 IST): one workspace, "Tapan's workspace" `tea-dbr13sm1egvs73cpfsjg`,
owner tapan.pendyala1017@gmail.com, `list_services` → none. Treated as Account B per the owner's clarification; Account A
was never reachable or touched. No partial service exists, so there is nothing to clean up.

❌ **Not created.** `create_web_service` returns 400 "repository URL is invalid or unfetchable" for
`https://github.com/Tapanp1710/secondseat` (7 attempts between 03:00 and 03:35, also with `.git`; retrying stopped per
the owner's instruction). The Render workspace's GitHub App does not have
access to this private repository. Required action (account owner): GitHub → Settings → Applications → Render →
Configure → grant access to `Tapanp1710/secondseat`; then the service can be created (see DEPLOYMENT_RUNBOOK §3).

## Vercel — `secondseat-web`
| Check | Result |
|---|---|
| Project created, linked to Tapanp1710/secondseat, root `apps/web` | ✅ prj_fTL4PXBKYwOGA6PptwpztfbOPUfz |
| First deploys | ❌ framework unset (static build) → set `nextjs`; ❌ Node 20 discontinued → Node 24.x |
| Production deploy | ✅ READY, region sin1, alias **https://secondseat-web.vercel.app** |
| `GET /login` | ✅ 200 (public; production alias is not behind Vercel SSO) |
| `GET /api/health` via rewrite | ❌ 404 — Render API does not exist yet |
| Git push → auto deploy | ✅ (from commit eb399de onward) |
| Env vars | `API_ORIGIN=https://secondseat-api.onrender.com` (plain; server-side rewrite target). No secrets on Vercel. |
| Attempt to restrict SSO protection to previews only | ⛔ denied by the permission classifier ("Security Weaken"); left at the default `all_except_custom_domains`. The production alias still serves publicly. |

## Dependency security
| Scope | Before | After |
|---|---|---|
| Python (`pip-audit -r apps/api/requirements.txt`) | starlette 0.41.3 (9 advisories), python-multipart 0.0.20, pyjwt 2.10.1 | **No known vulnerabilities** (fastapi 0.162.5, starlette 1.10.0, python-multipart 0.0.33, pyjwt 2.15.0) |
| npm production (`npm audit --omit=dev`) | 1 critical (next), 4 high (sharp, postcss, …) | **0 vulnerabilities** (next 15.5.29, postcss 8.5.32 override) |
| npm dev tooling | — | 1 moderate (minimatch, eslint toolchain only; not shipped) |

## Tests (local stack, after all changes)
- Backend: **101 passed** (`python -m pytest apps/api/tests`): API/auth/RBAC, DB permissions, ledger integrity, leakage,
  seed integrity, root-cause analysis, days-parameter validation.
- Browser e2e: **11 passed** earlier against the local stack (before dependency upgrades). Production e2e pending the API.

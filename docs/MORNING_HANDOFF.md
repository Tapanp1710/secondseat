# Handoff

_Last updated during the overnight run of 13 Nov 2026 (IST). Evidence for every line is in
[PRODUCTION_VERIFICATION.md](PRODUCTION_VERIFICATION.md)._

## Deployment status
| Component | Status | Where |
|---|---|---|
| Database | ✅ **Live** — migrated (0001–0004), seeded, ledger replayed and verified | Supabase `ybioomxfgbqxbteuukyw` "SecondSeat", ap-northeast-1 (Tokyo) |
| Frontend | ✅ **Live** (auto-deploys on push to `main`) | https://secondseat-web.vercel.app |
| API | ❌ **Not deployed** — Render Account B has no GitHub access to the private repo (owner action below) | (planned) https://secondseat-api.onrender.com |
| WovenWhale | Untouched; backend healthy on a Render account not connected here | https://wovenwhale-demo.vercel.app |

Until the API exists, the frontend's `/api/*` calls return 404, so the deployed site shows its login page but cannot sign in.

## v1.2 on branch `feat/autonomous-completion` (local only, not deployed)
Early warnings, contributed memory with corrections, decision precedents/follow-ups, shock scenarios and comparison,
an honest scorecard (log loss, calibration error, verdict vs best baseline, drift) and three new assistant tools.
Tested locally: 131 backend, 9 web unit, 16 Playwright. Migrations 0005/0006 are applied to the local DB only — apply
them to Supabase before deploying this branch. Details: [AUTONOMOUS_COMPLETION_LOG.md](AUTONOMOUS_COMPLETION_LOG.md).

## v1.3 on the same branch (local only, not deployed)
Decision reviews challenge premises and compare options; revenue forecasts; price/cancellation/outage scenarios; revenue and
carrier early warnings; conversation history and save-to-memory; optional local model. Tested locally: 153 backend,
11 web unit, 25 Playwright, smoke 44/44. Migrations **0005–0007** are applied locally only; Supabase still has 0001–0004.
Scores and backlog: [SECONDSEAT_COMPLETION_AUDIT.md](SECONDSEAT_COMPLETION_AUDIT.md).

## To finish the deployment
### Render Account B — exact blocker and how to clear it
Verified via MCP (`list_workspaces`): the only reachable workspace is **"Tapan's workspace" `tea-dbr13sm1egvs73cpfsjg`
(owner tapan.pendyala1017@gmail.com), 0 services** — this is Account B. Account A is not visible to the MCP and was not touched.

`create_web_service` (Python, free, singapore, repo `https://github.com/Tapanp1710/secondseat`, branch `main`) returns
**400 "repository URL is invalid or unfetchable"**: Account B has no GitHub connection that can read this private repo.
Connecting GitHub to a Render account is an interactive OAuth / GitHub-App approval that the Render MCP does not expose,
so it needs you (≈2 minutes):

1. Sign in to https://dashboard.render.com as **tapan.pendyala1017@gmail.com** (Account B). Check the workspace name in the
   top-left is "Tapan's workspace" and that it has no services.
2. New → Web Service → **Connect GitHub** (or Account settings → Git providers → GitHub).
3. On GitHub's "Install & Authorize Render" page choose **Only select repositories → `Tapanp1710/secondseat`**. Do not choose
   "All repositories".
   - Note: GitHub has one Render-app installation per GitHub account. If Account A's Render connection already installed
     the app, GitHub may show "Configure" for that existing installation instead; adding `secondseat` to its repository list
     lets either Render account *see* the repo but changes none of Account A's services. If you want strict separation,
     revoke nothing — just confirm the installation lists only the repos you intend.
4. Stop there (no need to create the service) and tell the agent; it will create `secondseat-api` in Account B, set the
   non-secret env vars, and verify.
5. Secrets: run `python scripts/render_env.py` in your own terminal and paste `DATABASE_URL` and `JWT_SECRET` into
   `secondseat-api` → Environment. (The agent is not permitted to handle these plaintext values.)

## SecondSeat facts
- Repository: https://github.com/Tapanp1710/secondseat (private), `main`.
- Synthetic organisation: Saanjh Threads Pvt. Ltd. (Simulated), 2026-05-15 → 2026-11-10.
- Production rows: orders 21,501 · order_items 40,669 · inventory_snapshots 42,480 · purchase_orders 475 · shipments 21,280 ·
  shipment_events 127,697 · returns 1,982 · support_tickets 2,807 · memory_items 574 · decisions 126 · commitments 248.
- Ledger: **2,705 predictions, 2,568 evaluations**, hash chain verified (0 problems); 137 live forecasts awaiting outcome.
- Scores (synthetic replay, not real-world validation): stockout Brier 0.152 vs climatology 0.168 (model better);
  supplier-delay Brier 0.151 vs 0.155 (marginal), delay MAE 1.15 vs promised-date 0.77 (baseline better);
  demand MAE 6.61 vs historical average 6.47 (baseline better), RMSE 10.72 vs 10.98 (model better).
- Demo logins: `asha.rao@`, `vikram.menon@`, `neha.kapoor@`, `guest.viewer@` + `demo.secondseat.app`; password via
  `python scripts/render_env.py` (bottom line).

## Tests
- Backend: 109 passed locally (API, auth/RBAC, DB permissions, ledger, leakage, seed, root cause, tournament, LLM orchestration).
- Production API smoke (in-process against Supabase): 39/39.
- Browser e2e: 11/11 locally after all upgrades; not yet run against production (needs the API).

## LLM and voice
- Production: `LLM_PROVIDER=none` → deterministic planner over the same tools (as instructed, no Gemini key deployed).
- Verified locally: Gemini `gemini-3.1-flash-lite` function-calling round trip produced a grounded decision-room answer;
  `gemini-3.8-flash` and `gemini-flash-latest` returned 503 (high demand) during the night; timeouts fall back correctly.
- Voice: browser Web Speech API + speechSynthesis; server STT/TTS return 501 by design.

## Security notes
- Supabase security advisor: 0 findings. RLS on all tables; `anon`/`authenticated` have no access; `ss_api` cannot alter history.
- Dependencies: pip-audit clean; `npm audit --omit=dev` 0 vulnerabilities (1 moderate in dev tooling only).
- Vercel SSO protection left at the team default (`all_except_custom_domains`); the production alias is public. Changing it was
  denied by the permission classifier and is your decision.

## New tonight (Phase E)
Root-cause analysis (API, assistant tool, UI) · human-vs-model prediction tournament · LLM time budget + provider tests ·
FK indexes · dependency patches. Roadmap: [PRODUCT_INTELLIGENCE_ROADMAP.md](PRODUCT_INTELLIGENCE_ROADMAP.md).

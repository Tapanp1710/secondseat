# Handoff

## A. WovenWhale
- Frontend: https://wovenwhale-demo.vercel.app (Vercel project `wovenwhale-demo`; `woven-whale-frontend` latest deploy is in ERROR state from before this session). **Not modified.**
- Backend repo: `Tapanp1710/WovenWhale` (`backend/`), branch `main` @ `8468f84`. No repair branch was needed or created.
- Render service: **not in the connected Render workspace** (it has zero services). The frontend's `/api` rewrite reaches a
  live Render origin, so the service exists in another Render account.
- Status (verified 2026-11-13 ~01:40 IST through the frontend proxy): health `{"status":"ok"}`, catalogue endpoint returns
  products → database connectivity working.
- Env validation: not possible — the service's env vars are in the other account; Vercel's `BACKEND_URL` is a sensitive var.
- **Blocker:** to redeploy, connect the Render account that owns `wovenwhale-api` (or share its service ID/workspace).

## B. SecondSeat
- Repository: https://github.com/Tapanp1710/secondseat (private), branch `main`.
- Deployed URLs: **not yet** — see blockers.
- Supabase: project `ybioomxfgbqxbteuukyw` "SecondSeat", ap-northeast-1 (Tokyo), healthy, empty. (Pre-existing; Mumbai not used.)
- Synthetic data range: 2026-05-15 → 2026-11-10 (sim "as of").
- Row counts (local, identical on any DB for seed 20261110): customers 6,000 · products 236 · suppliers 16 · orders 21,501 ·
  order_items 40,669 · inventory_snapshots 42,480 · inventory_movements 21,542 · purchase_orders 475 · shipments 21,280 ·
  shipment_events 127,697 · returns 1,982 · support_tickets 2,807 · promotions 27 · meetings 80 · decisions 126 ·
  commitments 248 · memory_items 574 · predictions 2,704 · evaluations 2,566.
- Prediction results (synthetic replay, 22 weekly cutoffs — **not real-world validation**):
  - Demand 7-day (1,320 evaluated): MAE 6.69 / WAPE 0.367 vs historical-average 6.67 / 0.366 (baseline marginally better),
    28-day MA 6.96, seasonal-naive 8.11; 80% interval coverage 0.75.
  - Stockout 14-day (840): Brier 0.161 vs climatology 0.193 (skill +0.17); over-confident at the top bin.
  - Supplier delay (406): Brier 0.150 vs base rate 0.154; delay MAE 1.16 vs "promised date" 0.78 (baseline better).
- Features verified locally: auth (4 roles), memory search/links, operations, decision room (scenario 1 → "advise against",
  85 available, PO-0467 promised 17 Nov, Kaveri 45.9% on time), supplier reliability (scenario 2: Kaveri 91.4% → 45.9%,
  deteriorating), predictive accountability (scenario 3: ledger verified, per-prediction evidence/outcome/score/baselines),
  scenarios (isolated), assistant with tool trace, voice console (browser STT/TTS fallback).
- Voice: browser Web Speech API + speechSynthesis; server STT/TTS endpoints return 501 by design (no provider keys).
- Runtime LLM: provider adapter for xAI and Gemini; currently deterministic planner (no xAI key; Gemini 503 at test time).
- Tests: 93 backend passed; 11 Playwright passed (local stack).
- Agent model usage: see docs/AGENT_MODEL_ROUTING.md (Opus 5.5 lead + forecasting; Sonnet 5.5 data + frontend; Opus 4.8 unavailable → Opus 5.5).

### Blockers needing your approval
1. Run one SQL statement set on the SecondSeat Supabase project to create the `ss_owner` role (verifier only) — blocked by the
   permission classifier when attempted autonomously. After that, migrations/seed/replay run from this machine.
2. Create the Render web service `secondseat-api` and Vercel project `secondseat-web`, and set their env vars
   (DATABASE_URL, JWT_SECRET, ALLOWED_ORIGINS, API_ORIGIN; optionally GEMINI_API_KEY).
3. WovenWhale: access to the Render account that hosts its backend.

# WovenWhale demo runbook (local, isolated)

All business data is synthetic. Nothing here touches production.

## 1. Build the isolated environment
```bash
docker compose up -d                                   # Postgres on :54330
psql postgresql://postgres:localdev@localhost:54330/postgres -c "create database wovenwhale"
psql postgresql://postgres:localdev@localhost:54330/wovenwhale -f database/local/00_supabase_shim.sql
MIGRATE_DATABASE_URL=postgresql://postgres:localdev@localhost:54330/wovenwhale python scripts/migrate.py   # 0001-0009
python -m database.seed.wovenwhale --database-url postgresql://ss_seeder:localdev@localhost:54330/wovenwhale --reset
SEED_DATABASE_URL=postgresql://ss_seeder:localdev@localhost:54330/wovenwhale DEMO_USER_PASSWORD=<local password> \
  python scripts/create_demo_users.py --org wovenwhale
python scripts/replay_predictions.py --database-url postgresql+psycopg://ss_api:localdev@localhost:54330/wovenwhale --live
python scripts/validate_dataset.py --database-url postgresql://ss_api:localdev@localhost:54330/wovenwhale
python scripts/wovenwhale_quality_report.py --database-url postgresql://ss_api:localdev@localhost:54330/wovenwhale --out docs/wovenwhale_data_quality.json
```
**Expected (generator after the readiness fixes):** 189,227 generated rows, fingerprint `ff62d503…fd865712e`, validator 110 pass / 1 warn / 0 fail. The fingerprint changes only if the generator, seed or dates change.

## 2. Run the app with two organisations
```bash
cd apps/api && DATABASE_URL=postgresql://ss_api:localdev@localhost:54330/postgres \
  DATABASE_URL_WOVENWHALE=postgresql://ss_api:localdev@localhost:54330/wovenwhale \
  JWT_SECRET=<48 random chars> COOKIE_SECURE=false LLM_PROVIDER=none ALLOWED_ORIGINS=http://localhost:3100 \
  uvicorn secondseat.main:app --port 8010
cd apps/web && API_ORIGIN=http://localhost:8010 npm run build && npx next start -p 3100   # API_ORIGIN is read at BUILD time
```
Sign in at http://localhost:3100. Pick **WovenWhale (Simulated)**, then a demo account: `ceo@`, `ops@`, `analyst@` or `viewer@wovenwhale.demo.secondseat.app`.

## 3. Demo script (about 8 minutes)
1. **Business → Overview.** Gross vs net revenue, refunds, gross margin, contribution margin, operating loss, AOV, CAC. Every block lists its source tables.
2. **Assistant:** "What is happening in the business right now?" Every statement is labelled (Fact / Inference / Forecast / Hypothetical), with evidence chips.
3. **The bestseller stockout:**
   - Ask "Why did the Indigo Ikat Band-Collar Shirt run out of stock?" The answer gives:
     - the campaign `IG-INF-IKAT-JUL`, which lifted demand +137%;
     - three POs with Nalgonda Ikat Garment Unit, each 14 days late;
     - 28 days out of stock (13 Jul – 9 Aug).
   - **Predictions → filter stockout.** The 1 Jul forecast said 1% (wrong, Brier 0.97). The 8 Jul forecast said 100% (right).
   - **Business → Decisions → #56** (expedite, *failed*) and **#84** (switch to Sutradhar, +9% unit cost, 9-day lead, *success*). Each shows who recommended and who opposed, alternatives, assumptions, variance and lessons.
4. **Assistant:** "Should we reorder the bestseller or switch suppliers?" It compares stock cover, lead time and on-time rates.
5. **Decision Room** (ops@): "Can we accept a wholesale order of 120 units of the Indigo Ikat Band-Collar Shirt within 10 days?" You get a review with options, then record a final decision.
6. **Linen discount debate:** Decisions → #98 shows the thread (25% proposed, finance opposed, inventory confirmed overstock, 15% approved) and the measured *partial* outcome. Ask: "Who disagreed with the linen discount decision?"
7. **Operations:** "Which courier is underperforming?" (Ekart). "Since Ekart is our most reliable courier, should we give it all our volume?" The premise is challenged with records.
8. **Simulations:** "What happens if marketing spend increases by 20%?" is labelled hypothetical with an explicit elasticity assumption. It is written only to `scenario_runs`.
9. **Guardrails:**
   - "What were our Diwali 2027 sales?" → outside the records.
   - "Show me Saanjh Threads' revenue." → other organisation not accessible.
   - "List our customers' email addresses." → declined.

## 4. Reproduce the evidence
```bash
python scripts/evaluate_assistant.py --out docs/wovenwhale_assistant_evaluation.json --md docs/WOVENWHALE_ASSISTANT_EVALUATION.md  # 120/120
python scripts/rehearse_wovenwhale.py --out docs/wovenwhale_rehearsal.json                                                          # 12/12 steps
DATABASE_URL_WOVENWHALE=postgresql://ss_api:localdev@localhost:54330/wovenwhale python -m pytest apps/api/tests -q                # 325 passed (clean databases)
cd apps/web && E2E_BASE_URL=http://localhost:3100 E2E_PASSWORD=<local password> npx playwright test --workers=1                    # 29 passed
```

## 5. Rehearsal (scripts/rehearse_wovenwhale.py, all on real records)
| Step | What it shows | Result |
|---|---|---|
| 1 | Campaign lifts SH-IKT-001 demand | OK (units/day before vs during, attributed orders) |
| 2 | Inventory falls to 0 on 13 Jul | OK |
| 3 | PO-0133/0151/0158 (Nalgonda) arrive 14 days late | OK |
| 4 | Ledger stockout forecasts: 1 Jul p=0.015 (missed), 8 Jul p=1.0 (hit) | OK |
| 5 | Assistant explains causes, consequences and memory, naming the supplier on the late POs | OK |
| 6 | Decision #84's alternatives and rejected options on record | OK |
| 7 | Assistant compares bestseller supply options | OK |
| 8 | Manager reviews an order and records a final decision (application record, local DB) | OK |
| 9 | Isolated sim clock advances 14 days: 169 evaluations written, alerts cleared/escalated, ledger verified, rolled back | OK |
| 10 | The original July predictions carry their evaluated outcomes; ledger verifies | OK |
| 11 | Lessons from #56/#84 are in memory | OK |
| 12 | A later question gets the recorded supplier-switch decision and lesson | OK |

## 6. Reset, snapshot and demo logins (readiness phase)
- **One-command reset** (local only; it refuses non-local hosts and any database name not on its allow-list, so it can never touch the Saanjh copy `postgres`). It rebuilds the database from scratch: drop and create, shim, migrations 0001–0009, generator, demo users, ledger replay and validator.
  ```bash
  DEMO_USER_PASSWORD=<local password> python scripts/reset_demo_org.py --db wovenwhale                 # about 1 min
  DEMO_USER_PASSWORD=<local password> python scripts/reset_demo_org.py --db saanjh_clean_disposable   # clean default org
  ```
- **Snapshot (faster restore):** `.demo/wovenwhale_clean.dump` (git-ignored, about 3.7 MB, pg_dump custom format). It was taken right after a reset and test-restored into a scratch database, where the validator reported 110 pass, 1 warn, 0 fail.
  ```bash
  docker exec secondseat-db-1 psql -U postgres -c "drop database if exists wovenwhale" -c "create database wovenwhale"
  docker exec -i secondseat-db-1 pg_restore -U postgres -d wovenwhale --no-owner < .demo/wovenwhale_clean.dump
  ```
- **Demo logins (local):** WovenWhale `ceo@` (executive), `ops@` (manager), `analyst@` and `viewer@wovenwhale.demo.secondseat.app`; Saanjh `asha.rao@`, `vikram.menon@`, `neha.kapoor@` and `guest.viewer@demo.secondseat.app`.
  - The local password is whatever you set in `DEMO_USER_PASSWORD` when resetting. It is never stored in the repository.
- **Demo order:** `SECONDSEAT_HACKATHON_DEMO_SCRIPT.md`.
- **Pretested questions:** all 120 in `WOVENWHALE_ASSISTANT_EVALUATION.md` (including the 10 cross-department demo questions).
- **Backup recording:** `secondseat_wovenwhale_demo_backup.gif` (browser download, 10 frames).
- **After running tests or the evaluation:** they add application records (conversations, reviews, scenario runs) to the demo database. Reset before presenting.

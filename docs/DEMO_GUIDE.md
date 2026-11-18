# Kaira: demo guide

> Sunday was renamed Kaira on 2026-11-18 ("Kaira — Your AI Business Companion"). Only the product name changed: code identifiers such as `apps/sunday`, `/api/sunday`, `SUNDAY_*` and `docs/sunday/` keep their names (docs/sunday/KAIRA_RENAME.md).

Everything below runs locally. All business data is **synthetic demo data** and is labelled as such in the app.
Nothing here deploys anything or touches production.

## 1. One-time setup
Prerequisites: Docker (Postgres 17 from `docker-compose.yml`), Python 3.11 with `.venv` (`pip install -r apps/api/requirements.txt`),
Node 20+. For real speech recognition: `pip install -r apps/api/requirements-stt.txt` (local Whisper; the first run downloads
the ~75 MB `tiny.en` model, then set `HF_HUB_OFFLINE=1`).

```bash
# a fresh demo database (DB = any new name; port 54330 is the docker-compose default)
DB=sunday_demo; PG=postgresql://postgres:localdev@127.0.0.1:54330
docker exec -i secondseat-db-1 psql -U postgres -c "create database $DB"
docker exec -i secondseat-db-1 psql -U postgres -d $DB < database/local/00_supabase_shim.sql
MIGRATE_DATABASE_URL=$PG/$DB .venv/Scripts/python.exe scripts/migrate.py
SEED_DATABASE_URL=postgresql://ss_seeder:localdev@127.0.0.1:54330/$DB DEMO_USER_PASSWORD='LocalDemo-2026!' .venv/Scripts/python.exe scripts/seed_sunday.py
```
(Use `127.0.0.1`, not `localhost`: on Windows, `localhost` can add a 2 s IPv6 delay to every new database connection.)

## 2. Run
```bash
# API (port 8010). Pick ONE transcription mode:
#   LIVE_STT_PROVIDER=faster_whisper   real local speech recognition (English)
#   LIVE_STT_PROVIDER=dev_fixture      DEVELOPMENT ONLY: scripted lines, NOT recognition (labelled in the UI)
#   LIVE_STT_PROVIDER=sarvam           Sarvam (needs SARVAM_API_KEY; not verified live in this build)
cd apps/api
DATABASE_URL=postgresql://ss_api:localdev@127.0.0.1:54330/sunday_demo JWT_SECRET=$(python -c "print('x'*48)") COOKIE_SECURE=false \
  LLM_PROVIDER=none ALERT_SCAN_INTERVAL_S=0 LIVE_STT_PROVIDER=faster_whisper LIVE_STT_MODEL=tiny.en \
  ../../.venv/Scripts/python.exe -m uvicorn secondseat.main:app --port 8010

# Web (port 3200), in another terminal
cd apps/sunday && npm install && API_ORIGIN=http://127.0.0.1:8010 npx next build && npx next start -p 3200
```
Open http://localhost:3200. Microphone access needs `localhost` or HTTPS.

## 3. Accounts (demo password: `LocalDemo-2026!`, local only)
| Account | Can open |
|---|---|
| `founder@demo.sunday.app` | Kirana and WovenWhale |
| `ravi.kirana@demo.sunday.app` | Kirana only |
| `ananya.wovenwhale@demo.sunday.app` | WovenWhale only |

## 4. The demo, step by step (≈ 6 minutes)
1. **Home**: the Kaira orb, idle, and a quiet "Sign in". Nothing else, by design.
2. **Sign in** as `founder@…` → choose **Sharma Kirana Store** → the dashboard (revenue, low stock, top products, pending decisions).
3. **Store**: search "atta", add 2 kg, check out. Show **Inventory**: stock fell by exactly 2 kg; **Orders** shows the sale.
4. **Counter** (the key moment):
   - Tick the consent box, start a conversation.
   - *Scripted (always works)*: paste into **Scripted demo** and send:
     ```
     customer: I need one kg of potatoes for 50 rupees
     shopkeeper: It is 60
     customer: 55?
     shopkeeper: Okay, 55
     ```
     The negotiation card shows ₹50 → ₹60 → ₹55 and **AGREED at ₹55** (not 50, not 60). The orb turns amber: a decision waits.
   - *Live microphone (with `faster_whisper`)*: first enrol the shopkeeper's voice (record ≥ 4 s). Press **Start listening**,
     and two people act the dialogue in English. Transcripts appear with speaker roles. Unclear voices are shown as
     **Unknown**, never guessed.
5. **Decisions**: the card says exactly *"Record sale: 1 kg Potatoes at ₹55/kg = ₹55"*, with the evidence lines and
   confidence. Show that stock has **not** changed yet. Then:
   - **Confirm** → stock −1 kg, a ₹55 counter order appears. Press it again: "Already applied", nothing doubles.
   - On another negotiation: **Reject** (nothing changes), **Not now** (stays in the queue), **Edit** (new version, still pending).
6. **Unclear price** (scenario B): `customer: do kilo chawal dena` / `shopkeeper: 55 ka kilo` / `customer: thoda kam karo`,
   then **End conversation** → a pending decision with "final price was not agreed".
7. **Switch business** → **WovenWhale** → **Meetings**: create a meeting, paste the lines of
   `apps/api/secondseat/sunday/fixtures/wovenwhale_meeting.txt` (format `Name: text`), **Analyse** → summary, decisions,
   action items with owners and due dates, open questions. **Memory**: search "linen".
8. Sign in as `ravi.kirana@…`: only Kirana is offered; WovenWhale URLs show "not available" (server-side isolation).

## 4b. Deterministic fallback (no microphone or no live provider)
Generate the **synthesized** demo recordings once (Windows offline voices; nothing is recorded from people; files stay out of git):
```powershell
powershell -ExecutionPolicy Bypass -File scripts/make_demo_audio.ps1   # → apps/sunday/public/demo/*.wav
```
- `shopkeeper_enrol.wav` (enrol the shopkeeper voice), `counter_clear.wav` (₹50 → ₹60 → ₹55, agreed ₹55),
  `counter_ambiguous.wav` (2 kg rice, price never agreed → pending decision with "final price was not agreed").
- Play them through the real pipeline by uploading to a counter conversation (Counter page, or
  `POST /api/sunday/b/kirana/conversations/{id}/upload`). Transcription still runs on the configured provider; say clearly
  that these are synthesized voices. If no provider is available at all, use the **Scripted demo** text box (labelled).
- Measured with local Whisper: the clear dialogue resolves to ₹55 with a pending decision.

## 4c. Business insight
Dashboard → insights (or `GET /api/sunday/b/kirana/insights`): best sellers, slow movers, low stock and reorder suggestions,
each with its rule and labelled **illustrative** because the history is synthetic demo data.

## 4d. Sarvam (when a key is available)
Set `LIVE_STT_PROVIDER=sarvam`, `SARVAM_API_KEY=…` (server only), optionally `SARVAM_STT_MODEL=saaras:v4`,
`SARVAM_LANGUAGE=unknown` (auto-detect; or `te-IN`, `en-IN`, `hi-IN`). Each final speech segment (≤ 30 s) is one billed
request. Details and what is verified: `docs/sunday/SARVAM.md`. Transcripts are labelled "Sarvam" in the app.

## 5. If something goes wrong
- "Speech recognition is not available": the API runs with `LIVE_STT_PROVIDER=none`. Use the scripted input, or restart with
  `faster_whisper`.
- Microphone denied: the counter says so and the scripted input still works.
- 409 on confirm: either it was already applied (shown) or stock changed (the decision becomes **stale**: edit or reject it).

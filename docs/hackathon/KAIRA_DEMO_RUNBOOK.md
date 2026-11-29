# Kaira demo runbook (repeatable recording and live demo)

Synthetic data only. Everything runs on this machine. Nothing here touches the retained demo stack (`kaira`, port 3300)
or any other project.

## Start a fresh, dedicated demo stack

```bash
cd E:/Kaira-R10-Hardening
export KAIRA_WEB_PORT=3330
docker compose -p kaira-video -f docker-compose.kaira.yml -f docker-compose.kaira.video.yml up -d --build   # first time ~5 min
# wait until healthy:
docker ps --filter name=kaira-video-web-1 --format '{{.Status}}'      # "... (healthy)"
```

Open http://127.0.0.1:3330 → *Sign in to the demo shop* → *Fill the demo shop owner account* → *Continue* →
*Sharma Kirana Store*.

- **Accounts (synthetic):**
  - `ravi.kirana@demo.sunday.app` (Sharma Kirana Store owner);
  - `founder@demo.sunday.app` (owner of both demo businesses, used for WovenWhale meetings).
- **Password:** the compose default `KAIRA_DEMO_PASSWORD` (`KairaDemo-2026`; synthetic, local only).

## Starting state (fresh seed, deterministic)

| Item | Value |
|---|---|
| Shop | Sharma Kirana Store: 30 products, 45 demo orders over the last 7 days, 4 synthetic suppliers |
| Potatoes | 55.5 kg, ₹40/kg |
| Pending decisions | 0 |
| Low stock | Ghee 0.5 l, Ginger 1.5 kg (among others), shown by Ask "ఏ సరుకులు తక్కువగా ఉన్నాయి?" and Operations |

## The scenario and expected results

1. *Counter* → tick consent → *Start counter conversation* → language తెలుగు.
2. Add the four lines below, entered as *Customer*, *Me (shopkeeper)*, *Customer*, *Me (shopkeeper)*. Type them, or use
   *Speak* or dictation:
   1. `ఆలుగడ్డలు 3 కిలోలు ఇవ్వండి, ఎంత?`
   2. `కిలో 40 రూపాయలు.`
   3. `3 కాదు, 4 కిలోలు. 38 కి ఇవ్వండి.`
   4. `సరే, 38.`
3. *Negotiations* shows Potatoes · 4 kg · AGREED · ₹38.
4. *End conversation*. The proposed sale reads **"Record sale: 4 kg Potatoes at ₹38/kg = ₹152"**, with the four lines as
   evidence. Stock is still 55.5 kg. The orb shows *Awaiting owner approval*.
5. *Confirm* → *Yes, record this sale*. The *Business updated* card shows Potatoes **55.5 kg → 51.5 kg**, today's
   revenue up by ₹152, and an order number. The orb shows *Approved*, then *Sale applied*.
6. *Inventory* shows Potatoes at 51.5 kg and a −4 kg `counter_sale` movement. *Orders* shows the ₹152 counter order,
   "Confirmed from a decision". *Decisions* shows it as Confirmed and applied, with its history.
7. *Ask* returns grounded answers to:
   - "How much did I sell today?"
   - "aloo ka stock kitna hai?" → 51.5 kg
   - the Telugu low-stock question
   - "set the aloo price to 30" → refused; Ask only reads.

## Reset (affects only this demo stack)

```bash
export KAIRA_WEB_PORT=3330
docker compose -p kaira-video -f docker-compose.kaira.yml -f docker-compose.kaira.video.yml down -v
docker compose -p kaira-video -f docker-compose.kaira.yml -f docker-compose.kaira.video.yml up -d
```

`down -v` with `-p kaira-video` removes only `kaira-video_kaira-db`. Never run `down -v` without `-p kaira-video`.

## Re-recording the videos

```bash
cd apps/sunday
E2E_PASSWORD=KairaDemo-2026 node e2e/record-final.mjs http://127.0.0.1:3330 E:/kaira-video-raw/main main
E2E_PASSWORD=KairaDemo-2026 node e2e/record-final.mjs http://127.0.0.1:3330 E:/kaira-video-raw/walk walkthrough   # reset first
cd ../..
python docs/hackathon/video/compose_final.py E:/kaira-video-raw/main artifacts/maargh-video/KAIRA_MAIN_DEMO_SILENT.mp4
python docs/hackathon/video/compose_final.py E:/kaira-video-raw/walk artifacts/maargh-video/KAIRA_COMPLETE_FEATURE_WALKTHROUGH_SILENT.mp4
python docs/hackathon/video/make_srt.py E:/kaira-video-raw/main/timeline.json artifacts/maargh-video/KAIRA_MAIN_DEMO.srt
```

Reset the stack before each recording so the numbers above are identical every time.

## Voice test on this stack (owner, real microphone)

In Chrome at http://localhost:3330: tap *Speak this line*, allow the microphone, and speak. The orb should go
*Waiting for microphone permission* → *Listening* (it reacts to your voice) → *Paused* / idle on *Pause* or *Stop*, and
"● Microphone on mm:ss" shows only while the microphone is on. The full checklist is A2 in FINAL_OWNER_ACTIONS.md.

# Kaira demo runbook: local Docker demo and reproducing the videos

This runbook covers running the local Docker demo, the click path the videos follow, and how to re-record, assemble and
cut the videos.

- **Synthetic data only.** Everything runs on this machine (branch `r10-glass-ui`). This release is **not publicly
  deployed**.
- **Shell.** Commands are for Git Bash from `E:/Kaira-R10-Hardening` unless marked PowerShell.
- **Always pass `-p <project>`** on any `down -v`, so that only that stack's database volume is removed.

## 0. Storage: keep everything on E:

Before any build, test or video command, source the storage environment. It is process-scoped and points temp files and
the npm, pip and Playwright caches at `E:\KairaStorage`:

```bash
source /e/KairaStorage/kaira-env.sh        # PowerShell: . E:\KairaStorage\kaira-env.ps1
```

Raw captures go to `E:\kaira-video-raw`. The FFmpeg helper container's scratch folder is `E:\KairaStorage\video-temp`
(mounted at `/vt`).

## 1. Stacks and ports

Every stack uses the base file `docker-compose.kaira.yml`, which defines four services: `db` (postgres:17), a one-shot
`setup` (migrations and the synthetic seed), `api` and `web`. Only the web port is published, and only on 127.0.0.1. The
database and API stay inside each stack's network.

| Stack | Project | Files | Web | Purpose |
|---|---|---|---|---|
| Demo | `kaira` (from `name:` in the file) | `docker-compose.kaira.yml` | **127.0.0.1:3300** (`KAIRA_WEB_PORT`, default 3300) | The retained local demo; keeps its data between runs |
| Video | e.g. `kaira-video` | base + `docker-compose.kaira.video.yml` | `KAIRA_WEB_PORT` (**required**, e.g. 3330) | Fresh seed for each recording; own image tag `kaira-api:video` and volume `<project>_kaira-db` |
| Test | `kaira-test` | base + `docker-compose.kaira.test.yml` | **3310** (`KAIRA_WEB_PORT=3310`, required) | Throw-away Playwright stack (`kaira-api:test`, `LIVE_STT_PROVIDER: dev_fixture`) |

In the video and test overrides, `KAIRA_WEB_PORT` uses the `:?` guard: Compose refuses to start without it, so a video
or test stack can never collide with the demo on 3300. On this machine, the current captures were made on projects
`kaira-video-orb` (3330, main) and `kaira-video-orbw` (3331, walkthrough). Any unused project name and port works.

### Demo stack (3300)

```bash
docker compose -f docker-compose.kaira.yml up -d --build      # first build ~5 min
docker compose -f docker-compose.kaira.yml ps                 # db, api, web healthy; setup exited 0
```

Open **http://localhost:3300**. The API's `ALLOWED_ORIGINS` is `http://localhost:${KAIRA_WEB_PORT:-3300}`, so use
`localhost` rather than `127.0.0.1` for this stack. Stop it with `docker compose -f docker-compose.kaira.yml stop`.
**Do not** run `down -v` on it unless you mean to wipe the retained demo data.

### Video stack (fresh seed for each recording)

```bash
export KAIRA_WEB_PORT=3330
docker compose -p kaira-video -f docker-compose.kaira.yml -f docker-compose.kaira.video.yml up -d --build
docker ps --filter name=kaira-video-web-1 --format '{{.Status}}'     # "... (healthy)"
# reset to a fresh seed (removes ONLY kaira-video_kaira-db):
docker compose -p kaira-video -f docker-compose.kaira.yml -f docker-compose.kaira.video.yml down -v
docker compose -p kaira-video -f docker-compose.kaira.yml -f docker-compose.kaira.video.yml up -d
```

The video override allows both `http://localhost:<port>` and `http://127.0.0.1:<port>`. Reset the stack before every
recording; the walkthrough also confirms the same ₹152 sale, so it needs its own fresh seed (a reset, or a second
project on another port).

### Test stack (3310)

```bash
export KAIRA_WEB_PORT=3310
docker compose -p kaira-test -f docker-compose.kaira.yml -f docker-compose.kaira.test.yml up -d --build
cd apps/sunday && E2E_BASE_URL=http://localhost:3310 E2E_PASSWORD=KairaDemo-2026 NEGOTIATION_WAV=/nonexistent.wav npx playwright test
cd ../.. && docker compose -p kaira-test -f docker-compose.kaira.yml -f docker-compose.kaira.test.yml down -v
```

Single specs: `npx playwright test e2e/orb-page.spec.ts` (the orb page never requests the microphone) and
`npx playwright test e2e/orb-voice.spec.ts` (mocked microphone). docs/hackathon/overnight/TEST_ENV_NOTES.md has the
PowerShell version and why the test stack needs `dev_fixture`.

## 2. Demo accounts (synthetic)

| Account | Use |
|---|---|
| `ravi.kirana@demo.sunday.app` | Sharma Kirana Store owner. The sign-in page's *Fill the demo shop owner account* button fills it (`NEXT_PUBLIC_DEMO_EMAIL`) |
| `founder@demo.sunday.app` | Owner of both demo businesses. Used for WovenWhale meetings (walkthrough W17) |

**Password:** `KairaDemo-2026`. This is the default of `KAIRA_DEMO_PASSWORD` in `docker-compose.kaira.yml`, passed to
setup as `DEMO_USER_PASSWORD` and to the web build as `NEXT_PUBLIC_DEMO_PASSWORD`. It is synthetic and for local use
only. Override `KAIRA_DEMO_PASSWORD` for anything else.

## 3. Starting state (fresh seed, deterministic)

| Item | Value |
|---|---|
| Shop | Sharma Kirana Store: 30 products, demo orders over the last 7 days, synthetic suppliers |
| Dashboard | Revenue today ₹0.00; revenue 7 days ₹10,063.50; orders today 0; pending decisions 0 |
| Potatoes | 55.5 kg at ₹40/kg |
| Low stock | Ghee 0.5 l, Ginger 1.5 kg |
| Operations | A Ghee draft purchase order waiting; daily reports for the previous three days in History |

## 4. Demo click path (matches the final video, scenes M1–M11)

| Scene | Click path | Expected |
|---|---|---|
| M1 | `/` → *Sign in to the demo shop* → *Fill the demo shop owner account* → *Continue* → *Sharma Kirana Store* | Kaira's own page (`/b/kirana/kaira`): large orb, "Ready. Not listening." The microphone is not requested |
| M2 | Navigation *Dashboard*; scroll; analytics tabs *Negotiations & prices*, *Overview* | The orb shrinks into the navigation; the figures in section 3 |
| M3 | *Counter* → tick consent → *Start counter conversation* → language తెలుగు | Conversation active |
| M3 | Type, or tap *Speak* / dictate, line 1 as **Customer**, then line 2 as **Me (shopkeeper)**: `ఆలుగడ్డలు 3 కిలోలు ఇవ్వండి, ఎంత?` / `కిలో 40 రూపాయలు.` Press *Add as …* after each | Transcript and *Negotiations*: Potatoes 3 kg, ₹40 offered |
| M4 | Line 3 as Customer `3 కాదు, 4 కిలోలు. 38 కి ఇవ్వండి.`, then line 4 as Me `సరే, 38.` | *Negotiations*: Potatoes 4 kg, **Agreed ₹38**; the orb shows *Awaiting owner approval* |
| M4 | *End conversation* | "Record sale: 4 kg Potatoes at ₹38/kg = ₹152", Pending, with the four lines as evidence. Stock is still 55.5 kg |
| M5 | *Confirm* → *Yes, record this sale* | "Applied as order N"; *Business updated*: Potatoes **55.5 kg → 51.5 kg**, revenue today **₹152**, orders today 1 |
| M6 | *Inventory* (Potatoes row, movements), then *Orders* → open the ₹152 order | 51.5 kg; −4 kg *Counter sale*; "Potatoes · 4 kg at ₹38/kg", "Confirmed from a decision" |
| M7 | *Decisions* → open the History row | Evidence and history (proposed by Kaira; confirmed and recorded by the owner) |
| M8 | *Operations* → *Daily report* → *Approve these terms* | "Daily report proposed."; the report moves to History as Verified / Executed |
| M9 | *Ask*: "How much did I sell today?", `ఏ సరుకులు తక్కువగా ఉన్నాయి?`, "set the aloo price to 30" | ₹152 from 1 order; Ghee and Ginger low, with days of cover; the price change is **refused** ("Nothing was changed.") |
| M10 | *Memory* | The sale, decision and negotiation, each with its source |
| M11 | Click the small orb in the navigation; then open `/` | The orb grows back into Kaira's page; landing page |

In the videos, the counter lines are **typed** into the box the *Speak* button fills, and the video labels say so. For a
live demo you may tap *Speak* (browser speech recognition, which needs a real microphone and Chrome) or dictate; check
the transcript before *Add as …*. Customer credit, payments and expenses are **not implemented**, so do not promise them.

## 5. Re-recording and building the videos

The pipeline has three stages:

1. **Capture:** `apps/sunday/e2e/record-final.mjs`, which uses `e2e/video-kit.mjs`. Chrome runs headless at
   1920×1080, the page runs at half speed, the cursor is drawn and scrolling is eased. Output: `frames/*.jpg`,
   `frames.ffconcat` and `timeline.json`.
2. **Compose the masters:** `docs/hackathon/video/compose_final.py` → `artifacts/maargh-video/*_SILENT.mp4`.
3. **Cut the submission video:** `docs/hackathon/video/cut_main.py` → `artifacts/submission/KAIRA_MAIN_DEMO_FINAL_SILENT.mp4`
   and its timeline. Then `make_srt.py` builds the SRT.

### 5.1 FFmpeg helper container (once)

`compose_final.py` and `cut_main.py` run FFmpeg inside a helper container with the Inter font. The current
`kaira-ffmpeg` container is `python:3.11-slim` with these mounts: `E:/Kaira-R10-Hardening → /repo`,
`E:/kaira-video-raw → /raw` and `E:/KairaStorage/video-temp → /vt`. To recreate it:

```bash
MSYS_NO_PATHCONV=1 docker run -d --name kaira-ffmpeg \
  -v E:/Kaira-R10-Hardening:/repo -v E:/kaira-video-raw:/raw -v E:/KairaStorage/video-temp:/vt \
  python:3.11-slim sleep infinity
MSYS_NO_PATHCONV=1 docker exec kaira-ffmpeg sh -c 'apt-get update -qq && apt-get install -y -qq --no-install-recommends ffmpeg fonts-inter'
```

The scripts expect the font at `/usr/share/fonts/opentype/inter/Inter-Medium.otf`. Prefix `docker exec` commands with
`MSYS_NO_PATHCONV=1` in Git Bash so that `/repo` and `/raw` paths are not rewritten.

### 5.2 Capture (one fresh stack per video)

```bash
source /e/KairaStorage/kaira-env.sh
cd apps/sunday
E2E_PASSWORD=KairaDemo-2026 node e2e/record-final.mjs http://localhost:3330 E:/kaira-video-raw/main-smooth main
# reset the stack (or use a second project/port), then:
E2E_PASSWORD=KairaDemo-2026 node e2e/record-final.mjs http://localhost:3331 E:/kaira-video-raw/walk-smooth walkthrough
cd ../..
```

The script prints a JSON line with the frame count, total length and each scene's status. Every scene must report
`ok`. The last run gave main 4,701 frames / 206.9 s and walkthrough 12,550 frames / 375.0 s.

### 5.3 Compose the two masters

```bash
MSYS_NO_PATHCONV=1 python docs/hackathon/video/compose_final.py kaira-ffmpeg /raw/main-smooth /repo/artifacts/maargh-video/KAIRA_MAIN_DEMO_SILENT.mp4
MSYS_NO_PATHCONV=1 python docs/hackathon/video/compose_final.py kaira-ffmpeg /raw/walk-smooth /repo/artifacts/maargh-video/KAIRA_COMPLETE_FEATURE_WALKTHROUGH_SILENT.mp4
cp /e/kaira-video-raw/main-smooth/timeline.json artifacts/maargh-video/KAIRA_MAIN_DEMO_timeline.json
cp /e/kaira-video-raw/walk-smooth/timeline.json artifacts/maargh-video/KAIRA_COMPLETE_FEATURE_WALKTHROUGH_timeline.json
```

Each master is 1920×1080, 30 fps, H.264 (CRF 17), with a silent stereo AAC 48 kHz track, scene captions, the honesty
label on the counter scenes, a fade in and out, and a poster PNG.

### 5.4 Cut the final submission video (2:52.5)

`cut_main.py` reads `<capture>/base.mp4`: the capture assembled at a constant 30 fps **without overlays**. No script in
the repo writes this file. The command below reproduces the existing `E:\kaira-video-raw\main-smooth\base.mp4` exactly
(6,221 frames, 207.367 s, yuvj420p), checked with `-preset veryfast`. The original preset is not recorded.

```bash
MSYS_NO_PATHCONV=1 docker exec kaira-ffmpeg sh -c 'cd /raw/main-smooth && ffmpeg -y -v error -f concat -safe 0 -i frames.ffconcat -vf "fps=30,scale=1920:1080:flags=lanczos" -c:v libx264 -preset slow -crf 17 -r 30 base.mp4'

MSYS_NO_PATHCONV=1 python docs/hackathon/video/cut_main.py kaira-ffmpeg /raw/main-smooth \
  /repo/artifacts/submission/KAIRA_MAIN_DEMO_FINAL_SILENT.mp4 \
  E:/Kaira-R10-Hardening/artifacts/submission/KAIRA_MAIN_DEMO_FINAL_timeline.json      # prints "cut total 172.50s"

python docs/hackathon/video/make_srt.py artifacts/submission/KAIRA_MAIN_DEMO_FINAL_timeline.json artifacts/submission/KAIRA_MAIN_DEMO_FINAL.srt   # "22 cues"
```

The `CUTS` in `cut_main.py` (seven still holds) are tied to **this** capture's timing. After a re-capture, check each cut
lies inside a still stretch, frame by frame on both sides, before reusing them. The cut's timeline and the storyboard
list them.

### 5.5 Check

```bash
MSYS_NO_PATHCONV=1 docker exec kaira-ffmpeg ffprobe -v error -show_entries format=duration:stream=codec_name,width,height,r_frame_rate,sample_rate,channels -of compact /repo/artifacts/submission/KAIRA_MAIN_DEMO_FINAL_SILENT.mp4
MSYS_NO_PATHCONV=1 docker exec kaira-ffmpeg ffmpeg -v error -i /repo/artifacts/submission/KAIRA_MAIN_DEMO_FINAL_SILENT.mp4 -f null -    # no output = clean decode
MSYS_NO_PATHCONV=1 docker exec kaira-ffmpeg ffmpeg -v error -ss 81 -i /repo/artifacts/submission/KAIRA_MAIN_DEMO_FINAL_SILENT.mp4 -frames:v 1 -vf scale=960:-1 /raw/qa-smooth/x.png   # view E:\kaira-video-raw\qa-smooth\x.png
```

The expected results are 172.5 s, h264 1920×1080 at 30/1, and aac at 48000 Hz with 2 channels. A frame at 81 s shows
*Business updated* with 55.5 → 51.5 kg and ₹152.

### 5.6 Narration

Record your own voice and mix it in by following KAIRA_VOICEOVER_RECORDING_GUIDE.md. The words are in
KAIRA_VOICEOVER_SCRIPT.md and the shots in KAIRA_SHOT_LIST.md.

## 6. Voice test (owner, real microphone)

On the demo stack in Chrome (http://localhost:3300), go to *Counter* → consent → *Start counter conversation*, tap
*Speak*, allow the microphone and speak. The orb should go *Waiting for microphone permission* → *Listening* (reacting
to your voice) → *Paused* or idle on *Pause* or *Stop*. "● Microphone on mm:ss" should show only while the microphone
is on. The full checklist is A2 in FINAL_OWNER_ACTIONS.md. The orb page (`/b/kirana/kaira`) never turns the microphone
on.

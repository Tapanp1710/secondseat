# Submission checklist (Scaler × Wispr Flow, India Runs on Voice, Round 2)

Updated 29 Nov 2026. Final local tag: `r10-submission-*` (see git). Nothing pushed or deployed.

**The official Round 2 problem statement, rubric and submission form have not been read** (participant dashboard only;
ROUND2_OFFICIAL_REQUIREMENTS.md, ROUND2_ALIGNMENT.md).

## Completed and verified

| Item | Evidence |
|---|---|
| Codebase (branch `hackathon/sunday-autonomous-build`, local) | Clean tree; secret scan clean; FINAL_VERIFICATION_REPORT.md |
| Docker execution | `docker compose -f docker-compose.kaira.yml up --build` → http://localhost:3300 (this machine only); rebuilt with the final code, healthy; DOCKER.md, DOCKER_QA.md |
| Core workflow on the real app | End-to-end spec 2/2 on the final Docker build: Telugu/Hindi haggle → proposed 4 kg × ₹38 = ₹152 with evidence → confirm → stock −4 kg, revenue +₹152 → replay refused → reload persists → Ask reads the updated database; rejection changes nothing |
| Tests | Vitest 177/177; counter engine 40/40; Playwright 45 passed / 1 skipped (dev); backend 4117 passed / 1 known blind5 failure (rc1; backend unchanged since) |
| Security review | SECURITY_RELEASE_AUDIT.md: no cross-tenant or unauthenticated access found |
| Project description | PROJECT_OVERVIEW.md; short and long versions in JUDGE_PREPARATION.md §1 |
| Architecture | ARCHITECTURE.md |
| Two-minute script and judge Q&A | DEMO_SCRIPT_2MIN.md, JUDGE_PREPARATION.md |
| Idea deck | `deck/kaira-deck.pdf` (7 slides, re-rendered, no overflow) + `deck/kaira-deck.html` (source) |
| Narrated walkthrough video | `media/kaira-narrated-walkthrough.mp4` v2: 2:11, H.264 1280×720 25 fps + AAC, −16.1 LUFS; decode, sync and frames checked; subtitles `.srt`, poster `.png`. Synthetic local voice; counter lines typed and the narration says so |

## Completed but not independently verified

| Item | Why |
|---|---|
| Speak button with a live microphone (te-IN / hi-IN / en-IN) | No microphone here; tested with a simulated speech API (VOICE_TEST_REPORT.md) |
| Wispr Flow dictation into the counter box | Desktop app not reachable by automation |
| Deck and video fit to the official rubric and limits | Rubric not readable (video is 2:11; trim if a 2:00 limit applies) |

## Blocked by missing permissions

| Item | Blocker |
|---|---|
| Official statement / rubric / form | Dashboard needs your login; the Claude Chrome extension is not connected |
| Public live link | Render not connected in this session; Vercel team has no Kaira project; Supabase free quota is full and the existing `kaira` project's purpose is unconfirmed; explicit approval to deploy publicly not given (DEPLOYMENT_READINESS.md) |
| Push of the branch | Not authorised (a push runs CI only, per DEPLOYMENT_READINESS.md) |

## OWNER ACTIONS REQUIRED

1. **Read the Round 2 dashboard** (needs your login). Copy the problem statement, rubric with weights, mandatory
   features, deliverables / formats and the cutoff time with time zone into ROUND2_ALIGNMENT.md (checklist there), or
   paste them to Claude. Check especially whether you must show that you *built by voice* with Wispr Flow (the public
   page says "build your answer by voice"), the video length limit, and whether a live link is mandatory.
   *Prepared:* alignment matrix and retrieval checklist. *Blocked until done:* any compliance claim.
2. **Microphone test** (your hardware, ~5 min): Chrome → http://localhost:3300 → sign in (fill button) → Counter →
   consent → Start → language తెలుగు → *Speak* the four lines in DEMO_SCRIPT_2MIN.md, checking each before *Add* →
   End conversation → the proposed sale must read 4 kg × ₹38 = ₹152 → Confirm → stock drops by 4 kg and revenue rises by
   ₹152. Repeat one line in Hindi. Deny the microphone once and check the message (VOICE_TEST_REPORT.md has the full
   procedure). *Blocked until done:* calling live speech "tested".
3. **Wispr Flow test**: click into the counter box, dictate one line with Wispr Flow, check it, *Add*.
4. **Video**: upload `media/kaira-narrated-walkthrough.mp4` (YouTube unlisted or Drive) and paste the link into the
   form. Optional but better: record a human voice-over (HUMAN_NARRATION_SCRIPT.md) or a live-speech run
   (VIDEO_PACKAGE.md).
5. **Live link (only if required)**: connect Render, choose a database dedicated to the demo (confirm what the `kaira`
   Supabase project is, or use Neon / Render Postgres), generate new secrets and a new demo password, and explicitly
   approve the push and a public deployment. Plan and required public-demo settings: DEPLOYMENT_READINESS.md,
   SECURITY_RELEASE_AUDIT.md. Without it, submit the repository + Docker instructions.
6. **Repository access for judges**: decide whether to push the branch (needs your approval; runs CI only) and whether
   the repository must be public.
7. **Submit the form** before the cutoff with the descriptions in JUDGE_PREPARATION.md §1, the deck PDF, the video link
   and the repository link.

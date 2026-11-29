# Submission checklist (Scaler × Wispr Flow, India Runs on Voice, Round 2)

Updated 29 Nov 2026 (final hardening round). Release: branch `r10-final-hardening`, tag `r10-hardened-final`
(commits in overnight/OVERNIGHT_FINAL_REPORT.md). **Release status: NOT READY — OWNER ACTIONS REMAIN** (overnight/OVERNIGHT_FINAL_REPORT.md). Previous release `r10-submission-6287416` is unchanged. Local only:
nothing pushed or deployed.

**The official Round 2 problem statement, rubric and submission form have not been read.** They are on the participant
dashboard only (ROUND2_OFFICIAL_REQUIREMENTS.md, ROUND2_ALIGNMENT.md).

## Completed and verified

| Item | Evidence |
|---|---|
| Codebase | Local branch `r10-final-hardening` (from `6287416`); clean tree; secret scan clean; FINAL_VERIFICATION_REPORT.md |
| Public-demo security (code) | Per-visitor isolated synthetic shops and logins; fair, proxy-aware sign-in throttling; production refuses insecure cookies and plain-http origins; Host allow-list; API docs off in production; no account-existence timing signal. Independent review: 7 of 8 findings fixed, 1 documented (SECURITY_RELEASE_AUDIT.md §6) |
| Docker execution | `docker compose -f docker-compose.kaira.yml up --build` → http://localhost:3300 (this machine only); rebuilt with the final code, healthy, data volume kept (DOCKER.md, DOCKER_QA.md) |
| Core workflow on the real app | `e2e/r10-voice-ledger.spec.ts` 2/2 on the final Docker build: Telugu/Hindi haggle → 4 kg × ₹38 = ₹152 with evidence → confirm → stock −4 kg, revenue +₹152 → replay refused → reload persists → Ask reads the updated database; rejection changes nothing. The same flow passes inside an isolated visitor shop (55.5 → 51.5 kg) |
| Tests | Web: lint and types clean, Vitest 177/177. Browser: Playwright **44 passed / 2 skipped / 0 failed** on a separate Docker test stack (all 46 tests ran). Backend: see FINAL_VERIFICATION_REPORT.md. Security suites 115/115 |
| Project description | PROJECT_OVERVIEW.md; short and long versions in JUDGE_PREPARATION.md §1 |
| Architecture | ARCHITECTURE.md |
| Two-minute script and judge Q&A | DEMO_SCRIPT_2MIN.md, JUDGE_PREPARATION.md (35 red-team findings, all resolved or marked) |
| Idea deck | `deck/kaira-deck.pdf` (7 slides, re-rendered after the claim corrections) + `deck/kaira-deck.html` |
| Narrated walkthrough video | `media/kaira-narrated-walkthrough.mp4` **v3**: 2:11, H.264 1280×720 25 fps + AAC, −15.9 LUFS, TP −1.3 dBTP. Segment 2 now says the lines are typed and that Speak / Wispr Flow are untested live. Subtitles `.srt`, poster `.png` (MEDIA_QA.md §10–11) |
| Deployment plan | DEPLOYMENT_RUNBOOK.md (Render, dedicated database, visitor logins, probes, reset, rollback); DEPLOYMENT_READINESS.md |

## Completed but not independently verified

| Item | Why |
|---|---|
| Speak button with a live microphone (te-IN / hi-IN / en-IN) | No microphone here; checked with a simulated speech API and code review (VOICE_TEST_REPORT.md) |
| Wispr Flow dictation into the counter box | Desktop app not reachable by automation |
| Deck and video against the official rubric and limits | Rubric not readable (the video is 2:11; trim it if a 2:00 limit applies) |
| Public-demo security on a hosted deployment | No host authorised; verified locally and in Docker only |

## Blocked by missing permissions

| Item | Blocker |
|---|---|
| Official statement / rubric / form | The dashboard needs your login, and the Claude Chrome extension is not connected |
| Public live link | No Render authorisation and no dedicated demo database. The Supabase free quota is full and the purpose of the `kaira` project is unconfirmed. No approval for a public deployment. **PUBLIC_DEMO_NOT_READY** (DEPLOYMENT_READINESS.md) |
| Push of the branch | Not authorised (pushing `r10-final-hardening` triggers no CI or deploy, per DEPLOYMENT_READINESS.md) |

## OWNER ACTIONS REQUIRED

The full list, with the reason, the effort and the risk of skipping each one, is in **overnight/OWNER_ACTIONS.md**. In short:

1. Read the Round 2 dashboard and copy the statement, rubric with weights, deliverables and cutoff (with time zone)
   into ROUND2_ALIGNMENT.md.
2. Test the microphone (VOICE_TEST_REPORT.md §5, about 5 minutes) and Wispr Flow.
3. Upload the video and put the link in the form.
4. Repository: approve a push, choose visibility, give judges access.
5. A live link, only if required: authorise Render, approve a new dedicated database, approve the push and the
   deployment (DEPLOYMENT_RUNBOOK.md).
6. Submit the form before the cutoff.

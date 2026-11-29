# Kaira: hackathon submission package

**Kaira — Your AI Business Companion.** *Your business speaks. Kaira understands. Your books stay accurate.*

Voice-first bookkeeping for kirana stores: a Telugu / Hindi / English counter conversation becomes a proposed sale with
evidence; the owner approves it; stock and revenue update exactly once; Ask Kaira answers from the records.

**Run it:** `docker compose -f docker-compose.kaira.yml up --build` → http://localhost:3300 → *Sign in to the demo
shop* → *Fill the demo shop owner account* → *Continue* → *Sharma Kirana Store* → *Start at the counter*.

| File | What |
|---|---|
| [PROJECT_OVERVIEW.md](PROJECT_OVERVIEW.md) | Problem, user, why voice, what it does, what is different, limitations |
| [DEMO_SCRIPT_2MIN.md](DEMO_SCRIPT_2MIN.md) | The two-minute live demo, shot by shot, with narration |
| [VIDEO_PACKAGE.md](VIDEO_PACKAGE.md) | The two included recordings (silent WebM, narrated MP4) and how to record a human-narrated version |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Diagram, AI vs deterministic responsibilities, trust guarantees |
| [DOCKER.md](DOCKER.md) | Docker setup, settings, reset, troubleshooting |
| [TEST_RESULTS.md](TEST_RESULTS.md) | What was tested on 28–29 Nov 2026 and the results |
| [KAIRA_FINAL_RELEASE_NOTES.md](KAIRA_FINAL_RELEASE_NOTES.md) | Final release (30 Nov): what is new, tests, the `main` push blocker |
| [KAIRA_FINAL_BASELINE.md](KAIRA_FINAL_BASELINE.md) | Repository baseline and feature coverage matrix (what works, what is not implemented) |
| [KAIRA_FINAL_QA_REPORT.md](KAIRA_FINAL_QA_REPORT.md) | Final test commands and results |
| [PRODUCT_COMPLETION_REPORT.md](PRODUCT_COMPLETION_REPORT.md) | The voice orb and microphone lifecycle |
| [KAIRA_DEMO_RUNBOOK.md](KAIRA_DEMO_RUNBOOK.md) · [KAIRA_VIDEO_STORYBOARD.md](KAIRA_VIDEO_STORYBOARD.md) · [KAIRA_SHOT_LIST.md](KAIRA_SHOT_LIST.md) · [KAIRA_VOICEOVER_SCRIPT.md](KAIRA_VOICEOVER_SCRIPT.md) · [KAIRA_VIDEO_QA.md](KAIRA_VIDEO_QA.md) | Repeatable demo, the two silent videos (`artifacts/maargh-video/`), narration script, shots, QA |
| [FINAL_SUBMISSION_REPORT.md](FINAL_SUBMISSION_REPORT.md) | **Start here:** submission decision, release, tests, security, what is still open |
| [FINAL_OWNER_ACTIONS.md](FINAL_OWNER_ACTIONS.md) | The owner actions still blocked, with exact steps (dashboard, voice test, push, video, live link, form) |
| [SUBMISSION_FORM_PACKAGE.md](SUBMISSION_FORM_PACKAGE.md) | Ready-to-paste form text (title, descriptions, architecture, languages, verified functionality, limitations) |
| [ROUND2_FINAL_COMPLIANCE.md](ROUND2_FINAL_COMPLIANCE.md) | Official Round 2 requirements: UNVERIFIED until the dashboard is read |
| [SUBMISSION_CHECKLIST.md](SUBMISSION_CHECKLIST.md) | Deliverables and their real status (live link: not available) |
| [FINAL_VERIFICATION_REPORT.md](FINAL_VERIFICATION_REPORT.md) | Final release verification (29 Nov): what ran, on which build, results, fixes |
| [JUDGE_PREPARATION.md](JUDGE_PREPARATION.md) | Submission descriptions, 2-minute talk, judge Q&A with file citations, claims register, red-team findings |
| [ROUND2_OFFICIAL_REQUIREMENTS.md](ROUND2_OFFICIAL_REQUIREMENTS.md) | Everything public about Round 2, with sources (the private statement is not included) |
| [DEPLOYMENT_READINESS.md](DEPLOYMENT_READINESS.md) | Hosting state, isolated staging plan, approvals still needed |
| [DEPLOYMENT_RUNBOOK.md](DEPLOYMENT_RUNBOOK.md) | Step-by-step public synthetic demo procedure (not run) |
| [SECURITY_RELEASE_AUDIT.md](SECURITY_RELEASE_AUDIT.md) | Security and privacy audit with live probes; settings required before going public |
| [PRODUCT_QA.md](PRODUCT_QA.md) · [VOICE_TEST_REPORT.md](VOICE_TEST_REPORT.md) · [DOCKER_QA.md](DOCKER_QA.md) · [MEDIA_QA.md](MEDIA_QA.md) | QA reports (first-time judge view, voice input, Docker, video and deck) |
| [HUMAN_NARRATION_SCRIPT.md](HUMAN_NARRATION_SCRIPT.md) | Script and shot list for a human-voiced or live-speech recording |
| [overnight/OVERNIGHT_FINAL_REPORT.md](overnight/OVERNIGHT_FINAL_REPORT.md) | Final hardening round after `r10-submission-6287416`: what changed and what is still open |
| [overnight/TEST_ENV_NOTES.md](overnight/TEST_ENV_NOTES.md) | Why the Docker Playwright run was incomplete and how to run it cleanly |
| [ROUND2_ALIGNMENT.md](ROUND2_ALIGNMENT.md) | Alignment with the official Round 2 statement (not yet readable here) and the public themes |
| `video/` | Narration script and the scripts that produce the narrated MP4 (local voice) |
| [deck/kaira-deck.html](deck/kaira-deck.html) · `deck/kaira-deck.pdf` | Seven-slide idea and technical deck |
| `media/kaira-narrated-walkthrough.mp4` · `.srt` | Narrated 2:11 walkthrough (synthetic local voice; counter lines typed, said in the narration) and subtitles |
| `media/kaira-demo-walkthrough.webm` | Silent screen recording of the running app |
| `screenshots/` | Desktop and mobile screenshots used in the deck |

All data in the demo is synthetic. Kaira is a working prototype, not a production service.

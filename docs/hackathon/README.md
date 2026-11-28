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
| [VIDEO_PACKAGE.md](VIDEO_PACKAGE.md) | What the included recording is, and how to record the narrated public video |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Diagram, AI vs deterministic responsibilities, trust guarantees |
| [DOCKER.md](DOCKER.md) | Docker setup, settings, reset, troubleshooting |
| [TEST_RESULTS.md](TEST_RESULTS.md) | What was tested on 28 Nov 2026 and the results |
| [SUBMISSION_CHECKLIST.md](SUBMISSION_CHECKLIST.md) | Deliverables and their real status (live link: not available) |
| [ROUND2_ALIGNMENT.md](ROUND2_ALIGNMENT.md) | Alignment with the official Round 2 statement (not yet readable here) and the public themes |
| `video/` | Narration script and the scripts that produce the narrated MP4 (local voice) |
| [deck/kaira-deck.html](deck/kaira-deck.html) · `deck/kaira-deck.pdf` | Seven-slide idea and technical deck |
| `media/kaira-demo-walkthrough.webm` | Silent screen recording of the running app |
| `screenshots/` | Desktop and mobile screenshots used in the deck |

All data in the demo is synthetic. Kaira is a working prototype, not a production service.

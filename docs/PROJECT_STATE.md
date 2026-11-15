# Sunday: project state (after the overnight sprint, 2026-11-16 ~03:30 IST)

Branch `hackathon/sunday-autonomous-build` on GitHub (`Tapanp1710/secondseat`). Not merged; nothing deployed; no production
data or configuration touched. COMPLETE = verified with evidence; PARTIAL = implemented, not fully verified; BLOCKED.

| Area | Status | Evidence |
|---|---|---|
| Orb home, sign-in, business selection, workspace | COMPLETE | browser tests 1, 2a, 2b, 9 |
| Server-side business isolation | COMPLETE | isolation matrix (227 checks over every `/b/{biz}` route) + API tests |
| Storefront, inventory, orders, dashboard | COMPLETE | browser test 3; atomic, server-priced, idempotent checkout |
| Business insights (best/slow sellers, low stock, reorder, trend) | COMPLETE | 3 tests; labelled illustrative on demo data; stated rules |
| Negotiation extraction | COMPLETE (rule-based) | 184 tests incl. 14 scenarios; real speech: ₹50 → ₹60 → ₹55 agreed ₹55 |
| Pending decisions (confirm / reject / edit / defer / clarify, review one by one) | COMPLETE | API lifecycle + integrity (15) + browser tests 4–7 |
| Transaction integrity (atomic, idempotent, concurrent, stale, exact terms) | COMPLETE | integrity tests incl. 6-thread approvals, lock-order race, ledger checks |
| Microphone → local Whisper transcription | COMPLETE (synthesized speech) | browser real-speech test; fallback recordings via upload |
| Shopkeeper speaker identification | PARTIAL (much improved) | v2: synthetic eval 323/640 shopkeeper turns identified, 0 false IDs, 0 shopkeeper→customer; all 8 real-pipeline turns correct. No real people tested |
| Sarvam STT | BLOCKED (no key) | implemented against the docs; 22 mock tests; never called |
| WovenWhale meeting intelligence | COMPLETE (rule-based) | evidence-based owners, meeting-relative deadlines, cross-meeting links, ranked memory, open actions; 23+ tests |
| Deterministic fallback demo | COMPLETE | `scripts/make_demo_audio.ps1` (synthesized, gitignored) + counter panel; validated through real STT |
| CI on GitHub | UNVERIFIED | no `gh`, GitHub connector and Chrome extension unavailable |

## Test results (final run of this sprint)
| Suite | Result |
|---|---|
| Backend full (SecondSeat + Sunday) | **865 passed, 0 failed, 0 skipped** + seed integrity 33 passed |
| Sunday web: tsc / lint / Vitest / build | clean / clean / 23 passed / compiled |
| Sunday browser (Playwright, real local Whisper API) | **17 passed** (journeys, failure modes, real-speech microphone test) |
| Speaker evaluation (synthetic, reproduced) | see above and `docs/sunday/SPEAKER_EVAL.md` |

## Live vs simulated
- Live: local Whisper STT (English), audio streaming and VAD, voice matching, database and all business logic.
- Simulated / development: `dev_fixture` transcripts and scripted counter input (labelled), synthesized test voices,
  synthetic business data, the fallback recordings (synthesized, labelled).
- Not integrated: Sarvam (no key), any LLM (optional local endpoint supported, off), payments, delivery.

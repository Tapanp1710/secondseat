# Sunday: project state (final, 2026-11-16 ~02:35 IST)

Branch `hackathon/sunday-autonomous-build`, pushed to GitHub (`Tapanp1710/secondseat`). Built on
`feat/live-meeting-intelligence` → PR #7. Not merged; nothing deployed; no production data or configuration touched.
Statuses: COMPLETE = verified against the acceptance criteria; PARTIAL = implemented, not fully verified; BLOCKED.

| Acceptance criterion | Status | Evidence |
|---|---|---|
| App starts with documented commands | COMPLETE | `docs/DEMO_GUIDE.md` rehearsed on a brand-new database (`sunday_demo`): setup, seed (idempotent), API, sign-in, sale |
| Minimal animated orb home | COMPLETE | `apps/sunday/app/page.tsx`, `components/Orb.tsx`; e2e test 1 |
| Login and business selection; correct workspace | COMPLETE | e2e 2a/2b; API tenancy tests |
| Kirana storefront and workspace | COMPLETE | e2e 3 (checkout, exact stock decrease); dashboard, inventory, orders |
| Products and inventory persisted | COMPLETE | Postgres `sd` schema (0021/0022), append-only stock ledger |
| Microphone path in the supported demo environment | COMPLETE (Chromium, synthesized speech) | `e2e/live-voice.spec.ts`: fake microphone → VAD gate → API → local Whisper → ₹55 agreed. Not tested with a person or a physical microphone |
| Speech reaches transcription | COMPLETE (local Whisper) / BLOCKED (Sarvam, no key) | real STT runs; Sarvam mock-tested only |
| Negotiation extraction → structured output | COMPLETE | 77 extractor tests; scenario A by text, by API, and by real speech |
| Uncertain transactions → pending queue | COMPLETE | scenarios B, G |
| Confirmation / rejection work | COMPLETE | scenarios A, D; e2e 4, 5, 6, 7 |
| Confirmed transactions update inventory correctly | COMPLETE | scenario A, e2e 4, `test_3` exact totals |
| Repeated approvals don't duplicate | COMPLETE | scenario F incl. 4 concurrent confirms → exactly 1 sale |
| Rejected / uncertain don't change stock or revenue | COMPLETE | scenarios B, D, G |
| WovenWhale meeting demo (supported input) | COMPLETE | typed lines / WAV upload / live; analysis tests + e2e 8 |
| Transcript, decisions, action items displayed | COMPLETE | e2e 8 |
| Critical tests pass | COMPLETE | below |
| No known critical security issue | COMPLETE | independent review: 0 critical; high + mediums fixed (`docs/sunday/SECURITY_REVIEW.md`) |
| No dead-end primary workflow | COMPLETE | browser walk-through of every page; failure modes tested |
| Demo data + documentation | COMPLETE | `scripts/seed_sunday.py`, docs set |
| Committed and pushed; no deploy; no secrets | COMPLETE | `git push` succeeded each checkpoint; secret scan on each diff |
| Shopkeeper speaker identification | PARTIAL | demo-grade; separates very different voices; short phrases often "unknown" (measured) |
| CI on the pushed branch | UNVERIFIED | could not read GitHub Actions (no `gh`, connector and browser extension unavailable) |

## Final test results (actual runs)
| Suite | Result |
|---|---|
| Backend full (SecondSeat + Sunday), `ss_sunday_dev` | **468 passed, 0 failed** |
| Seed integrity | 33 passed |
| Sunday unit: negotiation 77, speaker 11, meeting extraction 15, Sarvam (mock) 9 | all passed |
| Sunday API: lifecycle A–G + tenancy 13, meetings/voice/live 5, hardening 8 | all passed |
| Sunday web: tsc, lint, Vitest | clean, clean, 18 passed; production build OK |
| Sunday browser (Playwright), real local Whisper API | **17 passed** (13 journeys + 3 failure modes + 1 real-speech microphone test) |
| Real two-voice negotiation through live endpoints (HTTP) | transcripts accurate; ₹50 → ₹60 → ₹55 → agreed ₹55; pending decision |

## Live vs simulated
- Live: local speech recognition (faster-whisper tiny.en, English), live audio streaming, voice-activity gating, voice
  similarity, database, all business logic.
- Simulated / development: `dev_fixture` transcription (scripted lines, labelled), scripted counter input (labelled),
  synthetic voices (SAPI) in tests, all business data (synthetic).
- Not integrated: Sarvam (no key), any LLM, payments, delivery.

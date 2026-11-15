# Sunday: project state

Branch `hackathon/sunday-autonomous-build` (pushed). Statuses: COMPLETE = verified against the acceptance criteria;
PARTIAL = implemented, not fully verified; BLOCKED = external dependency; NOT STARTED.

| Area | Status | Evidence |
|---|---|---|
| App starts with documented commands | COMPLETE | `docs/DEMO_GUIDE.md`; API + web run locally (ports 8010 / 3200) |
| Orb home (minimal, real states) | COMPLETE | `apps/sunday/app/page.tsx`, `components/Orb.tsx`; browser screenshot; idle only on home |
| Login + business selection | COMPLETE | API tenancy tests; browser walk-through |
| Business data isolation (server-side) | COMPLETE | `test_members_see_only_their_businesses_and_everything_else_is_404` and others |
| Kirana storefront (search, cart, checkout) | COMPLETE (API) / PARTIAL (browser) | atomic, server-priced, idempotent checkout tested; browser tests by QA run |
| Inventory, orders, dashboard, analytics | COMPLETE (API) | summary, movements, restock tests |
| Negotiation extraction (offers → final price) | COMPLETE | 77 extractor tests; scenario A end to end; real STT run extracted ₹55 from ₹50/₹60/₹55 |
| Pending decisions queue (confirm/reject/defer/clarify/edit) | COMPLETE | scenarios A–G API tests, concurrency test, stale/version tests |
| Correct inventory update, no duplicates | COMPLETE | scenario A, F (incl. 4 concurrent confirms → 1 sale) |
| Browser microphone capture → transcription | PARTIAL | live endpoints tested with synthetic audio + dev adapter, and with real Whisper on synthesized two-voice speech via HTTP; browser mic path compiled, browser run pending |
| Shopkeeper speaker identification | PARTIAL | works on clearly different voices; misses on short phrases (measured); uncertain → Unknown |
| Sarvam STT | BLOCKED | no key; provider implemented, mock-tested only |
| WovenWhale meetings (transcript, analysis, memory) | COMPLETE (API) | meetings API tests; extractor 15 tests |
| Docs | COMPLETE | README, DEMO_GUIDE, DECISIONS, KNOWN_LIMITATIONS, OWNER_INPUT_NEEDED, API.md |

## Test results so far (actual runs)
- Backend full suite (SecondSeat + Sunday): 446 passed, 0 failed (before the meetings/live, Sarvam tests were added).
- Sunday API 13 + meetings/live/voice 5 + Sarvam (mock) 9 + negotiation 77 + speaker 11 + meeting extraction 15.
- Web (apps/sunday): tsc clean, lint clean, Vitest 16, production build OK.

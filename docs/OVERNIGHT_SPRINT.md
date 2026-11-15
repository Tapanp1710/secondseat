# Sunday overnight sprint tracker

Started 2026-11-16 02:44 IST, hard stop 09:00 IST. Branch `hackathon/sunday-autonomous-build`, start `badbd9e` (pushed, clean).

## Verified starting state
- Local = remote `badbd9e`; no uncommitted work; no stash. Working DB container `secondseat-db-alt` (127.0.0.1:54400).
- Doc/code discrepancies found: `docs/sunday/API.md` upload limit (says ≤ 10 min; code: 5 min / 25 MB); ids documented
  loosely as strings while the API returns numbers (the cause of the earlier empty-cart bug). Fixed by the coordinator.

## Ownership (no two agents edit the same file; no agent runs git)
| Agent | Task | Files owned | DB |
|---|---|---|---|
| A | Sarvam integration | `live/stt.py` (SarvamProvider and its registration only), `tests/test_sunday_sarvam.py`, `docs/sunday/SARVAM.md` | none |
| B | Speaker identification + evaluation | `sunday/speaker.py`, `tests/test_sunday_speaker.py`, `scripts/eval_speaker.py`, `docs/sunday/SPEAKER_EVAL.md` | none |
| C | Negotiation engine | `sunday/negotiation.py`, `tests/test_sunday_negotiation.py`, `tests/test_sunday_negotiation_scenarios.py` | none |
| D | Transaction integrity | `sunday/decisions.py`, `sunday/core.py`, `tests/test_sunday_integrity.py` | `ss_sprint_d` |
| E | WovenWhale meeting intelligence | `sunday/meeting_extract.py`, `sunday/llm.py` (new), meeting functions in `sunday/conversations.py` | `ss_sprint_e` |
| F | Frontend / UX | `apps/sunday/**` except `e2e/` | none (build checks) |
| G | QA: isolation + journeys | `tests/test_sunday_isolation.py`, later `apps/sunday/e2e/**` | `ss_sprint_g` |
| Coordinator | integration, router, live bridge, business insights, docs, commits | `routers/sunday.py`, `sunday/live.py`, `sunday/insights.py` (new), migrations, docs | `ss_sprint_me` |

## Tasks
| # | Pri | Task | Owner | Status |
|---|---|---|---|---|
| 1 | P0 | Sarvam provider readiness (languages, timeouts, retries, validation, mock tests) | A | done: 22 tests; live BLOCKED (no key) |
| 2 | P0 | Speaker ID: short-utterance analysis, evaluation set, calibrated thresholds | B | done: v2, 0 false IDs on synthetic eval (reproduced) |
| 3 | P0 | Negotiation: 14 scenarios incl. corrections, bundles, overlap, not available | C | done: 184 tests; real-speech 'do' bug fixed |
| 4 | P0 | Decision/transaction integrity review + tests | D | done: 4 bugs fixed (1 high), 15 tests |
| 5 | P1 | Meeting intelligence: attribution, cross-meeting links, LLM abstraction (optional) | E | done: v2, migration 0024 |
| 6 | P1 | UX: orb states, decision review, provider labels | F | done; browser-verified by coordinator (17/17) |
| 7 | P0 | Isolation test matrix | G | done: 227 checks, no bug found |
| 8 | P1 | Business insights (low stock, best/slow sellers, reorder, trends; labelled) | Coordinator | done: 3 tests |
| 9 | P0 | Deterministic fallback demo (recorded synthetic audio, labelled) | Coordinator | done: validated through real STT |

## Result at ~03:30 IST
Backend 865 + 33 passed; web 23 unit + 17 browser passed. See docs/PROJECT_STATE.md.

# Feature matrix: organisational colleague (baseline audit, 15 Nov 2026)

- **Base:** `main` @ `e0d2880` (production release `7f6b14c` plus docs).
- **Working branch:** `feat/org-colleague`.
- **PR #6:** `feat/wovenwhale-synthetic-env` @ `f88d13e`. It is open and kept separate (not merged into this work).
- **Statuses:**
  - IMPLEMENTED = code exists and works on `main`, with tests.
  - PARTIALLY_IMPLEMENTED = some of the capability exists.
  - MISSING = no code.
  - Also used: UNVERIFIED, BLOCKED, COST_BLOCKED.

## Existing platform (main)
| Capability | Status | Evidence |
|---|---|---|
| Auth (JWT cookie), 4 roles (viewer < analyst < manager < executive), role re-read per request | IMPLEMENTED | `apps/api/secondseat/auth.py`, `test_api_security.py` |
| Organisation isolation, database per org | PARTIALLY_IMPLEMENTED | On `main`: one org per deployment, with RLS and an `ss_api` least-privilege role. Multi-org routing exists only in PR #6. |
| Organisational memory (decisions, meetings, commitments, events, notes with epistemic status, correction/retraction) | IMPLEMENTED | `services/memory.py`, `memory_notes`, `test_continuity_and_signals.py` |
| Decision review (premise challenge, options, final decision, outcome) | IMPLEMENTED | `services/decision_room.py`, `test_decision_engine.py` |
| Prediction ledger (append-only, hash-chained), independent evaluation, baselines | IMPLEMENTED, PRODUCTION_VERIFIED | `forecasting/*`, `test_ledger.py`, production `verify_ledger` |
| Alerts lifecycle (dedup, cooldown, escalation flag, clearing) | IMPLEMENTED | `services/alerts.py` |
| Assistant: deterministic planner plus role-gated, Pydantic-validated tools; evidence; conversations per user | IMPLEMENTED | `assistant/*` |
| Voice: browser STT/TTS fallback | IMPLEMENTED, UNVERIFIED on a device | `components/AssistantConsole.tsx`, `VOICE_DEVICE_TEST.md` |
| Scenarios (hypothetical, isolated table) | IMPLEMENTED | `services/scenarios.py` |
| Audit log (`audit_events`, `/admin/audit`) | IMPLEMENTED | `routers/api.py` |

## Directive capabilities
| Capability | Status | Notes |
|---|---|---|
| Employee identity → app user link | PARTIALLY_IMPLEMENTED | `app_users.employee_id` is nullable; no reporting lines or teams |
| Teams / reporting lines / manager scope | IMPLEMENTED, TESTED (local) | 0010; transitive MANAGER_OF; acyclic trigger |
| Projects, tasks, dependencies | IMPLEMENTED, TESTED (local) | Acyclic dependencies; assignee must be a project member |
| Clients and client requests; approved scope | IMPLEMENTED, TESTED (local) | Append-only scope with supersession; disclosure approvals |
| Personal work journal / work history | IMPLEMENTED, TESTED (local) | Append-only, idempotent, privacy and epistemic status |
| Personal commitment tracking | IMPLEMENTED, TESTED (local) | Meeting follow-through; owner-only completion (0013); reassignment follows the current owner |
| Weekly summary / handover / meeting prep | IMPLEMENTED, TESTED (local) | Prep cites a record for every item; policy points labelled |
| Employee workspace UI | IMPLEMENTED, TESTED (local) | `/me` |
| Manager console (team, projects, risks, follow-through) | IMPLEMENTED, TESTED (local) | Team = reporting line; health and bottleneck rules; approval queue; summary with evidence |
| Private employee conversations hidden from managers | IMPLEMENTED for assistant conversations (owner-only, 404 for others) | Needs to extend to new data |
| Meeting sessions: live transcript, utterances, speakers | IMPLEMENTED, TESTED (local) | 0012; append-only utterances; idempotent events; identity verified / claimed / unverified |
| Meeting classification (internal / client / confidential / off) and consent | IMPLEMENTED, TESTED (local) | Chosen explicitly at start; consent required; no automatic detection |
| Internal meeting participation with an intervention policy | IMPLEMENTED, TESTED (local) | Speaks only for direct questions and verified corrections, and only if everyone in the room may see it (ADR-006); text output (no TTS into the meeting) |
| Client-meeting private copilot notifications | IMPLEMENTED, TESTED (local) | CORRECTION / WARNING / INSIGHT / SUGGESTED_RESPONSE, private; shared view empty |
| Real meeting provider integration (Google Meet etc.) | BLOCKED (live), PARTIALLY_IMPLEMENTED (offline v2 import) | ADR-004: Media API needs preview enrolment of all participants |
| Cross-meeting memory: supersession, contradiction | IMPLEMENTED, TESTED (local); dates only | Unresolved (inferred, 0.6) vs superseded by approved scope (verified); ambiguity and duplicates handled; only meetings the organiser could see; confidential and off excluded; access re-checked per utterance (ADR-007) |
| Permission engine for actions (authority ≠ confidence), approvals | IMPLEMENTED for the first action | approve/reject client request; append-only `action_requests`; decide-once trigger |
| Action orchestration with audit | PARTIALLY_IMPLEMENTED | One action type; more needed with meetings |
| Prompt-injection defence for transcripts and documents | IMPLEMENTED for transcripts (tested) | Ignored and logged privately; no action or mode change; meeting answers use read-only tools |
| Streaming STT / diarisation / barge-in | MISSING (documented) | Browser STT only; see `docs/VOICE_AND_MEETING_CAPTURE_LIMITATIONS.md` |
| Employee memory answers (responsible for, overdue, decisions, changes since the last meeting, focus) | IMPLEMENTED, TESTED (local) | `/api/me/*` and assistant `get_my_work`; each line has a basis and evidence |
| Demo scenarios A–E | IMPLEMENTED, VERIFIED (local) | `scripts/demo_scenarios.py` (64 checks), `docs/DEMO_RUNBOOK.md` |
| Simulated-clock dating of app writes | IMPLEMENTED, TESTED | ADR-005 |

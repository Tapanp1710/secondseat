# Sunday: autonomous hackathon build plan

Started 2026-11-16 01:41 IST; hard stop 09:00 IST. Branch `hackathon/sunday-autonomous-build`, created from
`feat/live-meeting-intelligence` (which sits on PR #7 `feat/org-colleague`). Not merged anywhere; no deploy.

## Audit: what existed
- **No Sunday or Kirana code anywhere**: none on this machine, and none of the probed GitHub repositories (`Tapanp1710/sunday`,
  `Sunday`, `sunday-os`, `sunday-ai`, `kirana`) exist. Maargh and CallKaro were excluded by the owner's earlier instruction.
- **SecondSeat** (this repo): FastAPI + Postgres (`ss` schema, migrations 0001–0020, RLS, `ss_api` least-privilege role),
  Next.js 15 web app, cookie-session auth with a stale-response fix, a permission engine, audit log, and a complete **live
  audio pipeline** (`apps/api/secondseat/live/*`): browser capture → ordered 16 kHz PCM16 chunks → energy VAD segmenter →
  pluggable STT (none / local faster-whisper / labelled dev fixture), memory-only audio, restart handling, tests.
- **WovenWhale**: only a synthetic data environment on branch `feat/wovenwhale-synthetic-env` (PR #6, untouched). No
  WovenWhale meeting product exists; SecondSeat's meeting companion is the reusable meeting-intelligence base.
- **Credentials**: none for Sarvam, LLMs or any paid service. Local secrets only (DB roles, JWT).

## Architecture decisions
- One platform, one API process, one database: a new schema `sd` (migration 0021) with `business_id` on every row and
  server-side membership checks (`sd.business_members`). SecondSeat's `ss` schema is untouched apart from new demo users.
- Reuse: SecondSeat auth/session, DB access layer, error model, live audio manager, segmenter, STT providers.
- New frontend `apps/sunday` (Next.js, same versions), so SecondSeat's app and tests are untouched. Port 3200.
- Deterministic business logic for stock, price, revenue and execution. Conversation interpretation is a deterministic
  extractor (no LLM key available). It proposes; only an explicit human confirmation executes.

## File ownership (parallel agents)
| Owner | Files |
|---|---|
| Coordinator | `database/migrations/0021_sunday.sql`, `scripts/seed_sunday.py`, `apps/api/secondseat/sunday/{core,decisions,conversations,live}.py`, `apps/api/secondseat/routers/sunday.py`, Sarvam provider in `live/stt.py`, API tests, docs, integration |
| Agent: frontend | `apps/sunday/**` |
| Agent: negotiation | `apps/api/secondseat/sunday/negotiation.py`, its tests |
| Agent: speaker | `apps/api/secondseat/sunday/speaker.py`, its tests |
| Agent: meetings | `apps/api/secondseat/sunday/meeting_extract.py`, fixture, its tests |

## Implementation order (P0 first)
1. Schema, seed, tenancy, catalogue, storefront orders (atomic, idempotent).
2. Negotiation extractor → negotiation state → pending decisions → confirm/reject/defer/clarify/edit (atomic, idempotent, audited).
3. Live audio into the conversation pipeline; shopkeeper voice enrolment and verification.
4. Frontend: orb home, login, business selection, workspace, store, inventory, orders, counter, decisions.
5. WovenWhale meetings: typed lines, WAV upload or live audio → transcript → summary, decisions, action items, memory.
6. Browser tests, docs, demo guide.

## Technical risks
- Speech recognition of Hindi/Hinglish: local Whisper English models won't transcribe Hindi well. Sarvam needs a key.
- Speaker verification is demo-grade (MFCC statistics); similar voices aren't separated reliably.
- Rule-based extraction covers the scripted patterns and common variants, not arbitrary conversation.

## Completion criteria
The acceptance criteria in the owner's brief (§20), verified by tests and recorded in `docs/PROJECT_STATE.md`.

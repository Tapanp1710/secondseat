# Agent model routing

Coding agents (the models that built SecondSeat) are separate from the runtime LLM the deployed product uses
(xAI Grok → Google Gemini → deterministic planner, see `apps/api/secondseat/assistant/providers.py`).

## What the environment offered
The Claude Code `Agent` tool in this session accepts the model aliases `opus`, `sonnet`, `haiku`, `fable`.
`opus` resolves to **claude-opus-5-5** (the orchestrating session itself runs on claude-opus-5-5).
`sonnet` resolves to **claude-sonnet-5-5**. There is no alias for `claude-opus-4-8`, so Tier‑2 work was routed to
Opus 5.5 (the next permitted model) — documented substitution, no Haiku used anywhere.

## Actual assignments (this build)
| Agent | Requested | Actually ran on | Work delivered |
|---|---|---|---|
| Chief Architect / lead (main session) | Opus 5.5 | claude-opus-5-5 | schema, ledger triggers, roles/RLS, API contract, integration, deployment |
| Backend Engineer (done by lead) | Opus 5.5 | claude-opus-5-5 | FastAPI, auth/RBAC, ops BI, memory, decision room, scenarios, assistant |
| Data Engineer (subagent) | Sonnet 5.5 | sonnet → claude-sonnet-5-5 | `database/seed/generate.py`, provenance doc, seed tests |
| AI/Forecasting Engineer (subagent) | Opus 5.5 | opus → claude-opus-5-5 | `forecasting/`, replay script, ledger/forecast tests, evaluation doc |
| Frontend Engineer (subagent) | Sonnet 5.5 | sonnet → claude-sonnet-5-5 | `apps/web` incl. voice console UI and e2e specs |
| Voice Engineer | Sonnet 5.5 | folded into Frontend (Sonnet) + lead (API adapters) | MediaRecorder/Web Speech/speechSynthesis flow; `/api/voice/*` adapter seam |
| Infrastructure Engineer | Opus 4.8 | claude-opus-5-5 (lead) — substitution | render.yaml, CI, runbook, provisioning |
| QA/Security Engineer | Opus 5.5 | claude-opus-5-5 (lead) | `tests/test_api_security.py`, security review |

Concurrency used: 3 background subagents in parallel with the lead. Agents owned disjoint paths; the lead reviewed,
integrated and committed everything. Project agent definitions live in `.claude/agents/`.

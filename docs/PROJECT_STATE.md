# Sunday: project state (final development mission, 2026-11-16)

The authoritative status is **docs/sunday/FINAL_BUILD_REPORT.md** (capabilities, test results, live vs simulated).
Start there; this file is a short index.

| Document | Purpose |
|---|---|
| docs/sunday/FINAL_BUILD_AUDIT.md | Starting audit (state before the final mission) |
| docs/sunday/FINAL_ARCHITECTURE.md | Architecture, layers, lifecycles, why each choice |
| docs/sunday/ENVIRONMENT_SETUP.md | Every credential and where it goes; `npm run env:check` |
| docs/sunday/FINAL_DEPLOYMENT_GUIDE.md | Supabase → Render → Vercel → GitHub cron; verification; rollback |
| docs/sunday/FINAL_SECURITY_REVIEW.md | Threat model, controls, remaining risks |
| docs/sunday/FINAL_CAPACITY_AND_COST_ANALYSIS.md | Measured load test; 10/100/1,000 businesses; cost formulas |
| docs/sunday/VALIDATION_READINESS_CHECKLIST.md | What to check with real people and devices |
| docs/sunday/KNOWN_EXTERNAL_DEPENDENCIES.md | Credentials, accounts and real-world conditions still needed |
| docs/sunday/{MEMORY_ENGINE,INTELLIGENCE_AND_REASONING,OPERATIONS_ENGINE,VOICE_PIPELINE,SARVAM}.md | Engine details |
| docs/sunday/{SPEAKER_EVAL,NEGOTIATION_EVAL}.md | Evaluations (synthetic) |

Earlier history: docs/OVERNIGHT_SPRINT.md (overnight sprint), docs/AUTONOMOUS_BUILD_PLAN.md (hackathon build).

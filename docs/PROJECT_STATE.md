# Sunday: project state (final development mission, 2026-11-16)

The authoritative status is **docs/sunday/FINAL_BUILD_REPORT.md** (capabilities, test results, live vs simulated).
Start there; this file is a short index.

**Phase 2 (deployment and validation), 2026-11-16:** see **docs/sunday/PHASE_2_FINAL_REPORT.md** and
PRODUCTION_READINESS_REPORT.md (verdict: not yet ready; open gates are owner actions), PHASE_2_DEFECT_REGISTER.md,
PHASE_2_VERIFICATION.md, PHASE_2_SMOKE_TEST_REPORT.md, KIRANA_REAL_WORLD_VALIDATION.md, WOVENWHALE_REAL_WORLD_VALIDATION.md,
BUSINESS_INTELLIGENCE_VALIDATION.md. Validation tools: `scripts/validate_recordings.py`, `scripts/sarvam_probe.py`.

**Next execution mission (blockers, environment, readiness), 2026-11-16:** see **docs/sunday/NEXT_EXECUTION_REPORT.md**
and docs/sunday/DEPLOYMENT_APPROVAL_CHECKLIST.md (deployment gated: not approved).

**Round 10, 2026-11-29 (latest): hackathon submission build.** Voice-first counter, approval with database-read
impact, Ask voice input and briefing, one-command Docker demo, submission package in docs/hackathon/. No backend logic
changed. No public deployment. See docs/hackathon/README.md.

**Round 9, 2026-11-22:**
- Guidelines R9.1 and independent dev22 / val22 / final9 sets with a pre-registered protocol (docs/sunday/datasets/).
- Candidates for meetings, Ask refusal boundary and Kirana number roles; none met its val22 rule; nothing merged.
- final9 not scored (no integrated candidate); stays sealed. See FINAL_TEST_REPORT.md R9.

**Round 8, 2026-11-22:**
- Guidelines R8.1 and independent dev20 (meetings) / val21 / xv21 / blind8 sets with a pre-registered protocol
  (docs/sunday/datasets/); dev20 negotiations/questions were never produced (safeguard stop, documented).
- Merged: Kirana negotiation candidate (passed val21). Not merged: meetings, cross-meeting linking, Ask.
- blind8: most targets not met (decisions P 0.65 / R 0.33, negotiations 10/25, Ask 0.80). See FINAL_TEST_REPORT.md R8.

**Round 7, 2026-11-19:**
- Independent dev18/dev19/blind7 sets with tags and a pre-registered protocol (docs/sunday/datasets/).
- Meeting and Kirana extractor candidates failed the dev19 validation rule and were not merged.
- Merged: cross-meeting lifecycle fixes, Ask grounding fixes, encoder no longer loaded without artifacts.
- blind7: most targets not met; Ask 0.917 (< 0.95). See FINAL_TEST_REPORT.md R7.

**Round 6.1, 2026-11-18:**
- The blind5 red test is classified as an expected policy incompatibility, guarded by a compatibility test.
- Withdrawal and precision fixes (meetings) and category fixes (Kirana) were merged under pre-registered checks on
  fresh sets (dev16, dev17).
- Ask is unchanged; its model gain is not significant.
- No blind set was rescored. Targets not met as in round 6. See FINAL_TEST_REPORT.md R6.1.

**Round 6, Kaira, 2026-11-18:**
- **Rename:** the product is now **Kaira** (KAIRA_RENAME.md).
- **Shipped:**
  - round-6 owner policies across meetings, Kirana and Ask;
  - Ask scope-first routing;
  - no model weights in git;
  - e5-small/base evaluated.
- **Not shipped:** the meeting recall rules (policy-only).
- **blind6** (held-out, scored once):
  - Ask 96.7% (rules-only) and 97.9% (model mode) — **met**;
  - no invented owners or deadlines — **met**;
  - meeting decisions P 0.667 / R 0.294, actions 0.850 / 0.718, withdrawn current 2, negotiations 19/25 — **not met**.
- Local commits only, not pushed. Still not production-ready; no real-world validation.

**Round 5, intelligence architecture and acceptance, 2026-11-18:**
- Shipped:
  - conditional decisions (owner policy; migration 0038);
  - Ask intent classification separated from data retrieval;
  - an optional local encoder (multilingual-e5-small, offline, rules fallback);
  - Kirana failure-category fixes;
  - meeting extraction speed-ups.
- The learned meeting proposer is evaluated and off by default.
- New held-out set **blind5**, scored once after freeze:
  - meeting decisions P 0.783 / R 0.429, actions 0.850 / 0.654;
  - negotiations 14/25;
  - questions 92.5%;
  - withdrawn current 0; invented owners 0, deadlines 1.
- **Targets not met.** See FINAL_PRODUCT_STATUS.md §3–§5. Still not production-ready; no real-world validation.

**Round 4, acceptance gap closure, 2026-11-17:** blind set 3 became development data (all 100% now); a new
held-out set, blind4, is the honest measure: meeting decisions P 0.895 / R 0.500, actions R 0.643, questions 91.9%,
negotiations 19/25, withdrawn decisions current 0, invented owners/deadlines 0. Targets for decision recall/precision,
action recall and question routing are **not met** on blind4. See FINAL_PRODUCT_STATUS.md §3–§4 and the Part R4 /
§R4 sections of the other FINAL_* documents. Still not production-ready; no real-world validation.

**Round 3, final product completion, 2026-11-17:**
- **Start with:** docs/sunday/FINAL_PRODUCT_STATUS.md (readiness, owner decisions, targets and gaps), then
  FINAL_ACCEPTANCE_MATRIX.md, FINAL_TEST_REPORT.md (Part R3), FINAL_EXECUTION_REPORT.md (Part R3),
  FINAL_KIRANA_VALIDATION.md and FINAL_WOVENWHALE_VALIDATION.md (§R3).
- **Real-world acceptance protocols:** docs/sunday/acceptance/ (not performed).
- **Local setup and testing:** docs/sunday/ENVIRONMENT_SETUP.md.
- **Owner decisions recorded and implemented:**
  - Unagreed quotes stay pending and are marked "Not agreed".
  - A revised price needs clarification and new explicit customer acceptance.
  - Reorder: 14-day demand and at least 2× the low-stock level.
  - Request body 1 MB, with validated audio and import exceptions up to the 25 MB upload limit.
- **Status:** both demo businesses complete their full workflows locally with synthetic inputs. The product is not
  production-ready, and there is no real-world, Sarvam or hosted verification.

**Earlier:** the round-1 and hardening-round sections of the same documents.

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

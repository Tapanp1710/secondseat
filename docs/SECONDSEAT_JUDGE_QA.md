# Judge Q&A: hard questions, accurate answers

The answers describe what is implemented and tested on the `feat/wovenwhale-synthetic-env` branch (PR #6), not plans.

**Why is this not just another chatbot?**
- The assistant is a thin layer over deterministic services and an accountable prediction ledger.
- It can only call approved tools: validated arguments, a minimum role, evidence in every result, and no SQL tool.
- Every statement in a business answer is labelled Fact (records), Inference, Forecast (ledger), Assumption or Hypothetical.
- The product also keeps a scorecard of its own forecasts against simple baselines. A chatbot doesn't keep score.

**How does it remember decisions?**
- **Decisions** are rows (`ss.decisions`) with a structured record:
  - owner, problem and evidence;
  - alternatives, chosen and rejected options (with reasons);
  - risks, assumptions and confidence;
  - review date, outcome class, measured outcome evidence, variance and lessons.
- **Discussions** (`ss.discussions`) keep who proposed, supported or opposed, with a verification flag set from the records.
- **Memory items** link back to their source rows.
- **Notes** saved from the assistant are *inferred* and can't become *observed* without cited records (tested: 422).

**How do you know the AI is not hallucinating?**
- Numbers come only from SQL. There's no LLM in the demo; with one configured, it could only rephrase tool results.
- The strict evaluation (120 questions) replays each answer's plan and checks that every ₹ figure in the reply is a value (or rounding) in the tool results, and that every cited record ID exists in that organisation's database. 120/120 pass.
- Questions about periods outside the records, other organisations or customer contact details are declined. Retrieval has a relevance threshold, so an unrelated decision is never presented as an answer (a regression test covers the "Dubai store" case).

**How are predictions evaluated?**
- A forecast is written to the append-only, hash-chained ledger **before** its outcome exists.
- When the target window closes, an independent evaluator scores it (MAE/RMSE/WAPE/coverage, or Brier/log-loss/calibration) **and** scores simple baselines on the same target.
- The scorecard shows model vs best baseline per domain and per model version, with sample size, drift and calibration.
- A leakage test proves that a historical forecast is identical when every later record is deleted.

**What happens when a prediction is wrong?**
- It stays in the ledger with its score; nothing is overwritten. Corrections are new rows that `supersede` the old one.
- The July Ikat stockout is the example: the 1 Jul forecast said 1.5% and was wrong (Brier 0.97). It is shown in the demo, not hidden.

**How does it distinguish employees and organisations?**
- **Employees:** users map to employees and roles (viewer < analyst < manager < executive). Roles are re-read from the database on every request.
- **Organisations:** each has its own database. The signed session claim selects it; the client can't.

**How does it prevent cross-tenant leakage?**
- Database-per-organisation, chosen only from the signed claim and re-checked against the connection.
- Every in-process cache, rate limit, audit write and scheduled scan is keyed by organisation.
- 23 isolation tests: forged or edited claims, other organisations' real alert/prediction/conversation IDs, injected org parameters and headers, a missing mapping (fails closed with 401), an unavailable database (fails closed, no fallback, no connection details), switching organisations on one client, and cross-organisation questions to the assistant.
- **Limit:** organisations are a fixed list in server config, and all share one API process and JWT secret.

**Why use deterministic calculations alongside LLMs?**
- Financial figures must be reproducible and auditable. `finance_daily` reconciles exactly with its source tables (validator).
- Language models are good at phrasing, not arithmetic over 10,000 orders. Keeping the calculations deterministic means the answer doesn't depend on which model, if any, is available.

**What happens when an LLM is unavailable?**
- Nothing changes. The demo runs with `LLM_PROVIDER=none`: the deterministic planner routes questions to tools and composes labelled answers.
- If a configured provider fails, a circuit breaker falls back to the deterministic path.

**How does it learn from business outcomes?**
Three implemented ways:
1. **Model selection by evidence:** a model is replaced only if it beats the baseline under a pre-registered rule. Stockout calibration was adopted this way; the demand alternatives were rejected.
2. **Decisions get measured outcomes and lessons**, which the assistant brings back as precedents for current risks.
3. **Contradicted statements are flagged** in the discussion record.

There's no automatic online learning beyond the stockout calibration refit, which only uses forecasts whose outcome windows have closed.

**Can it work with different industries?**
- The schema is generic retail/operations: products, orders, inventory, suppliers, shipments, support, campaigns, finance and decisions.
- Two different synthetic businesses run on the same code, and the planner matches entity names against each organisation's own catalogue.
- Other industries would need their own record types and tools. That is **not built**.

**How do you handle incomplete or contradictory information?**
- **Missing sources** are reported as "not recorded for this organisation" (null, never 0).
- **Small samples** are flagged as insufficient evidence.
- **Contradicted premises** are challenged with records ("the records say otherwise…").
- **Discussion claims** are labelled unverified or contradicted.
- **Decisions without measurable outcomes** are classed *unevaluable*.

**What is genuinely working today?**
In the local environment, with two isolated synthetic organisations:
- business endpoints and UI;
- an assistant with labelled, evidence-backed answers (120/120 strict evaluation);
- the prediction ledger with independent evaluation;
- decision review with final decisions;
- organisational memory, the alerts lifecycle and hypothetical scenarios;
- the isolation tests.

In production, the single-organisation Saanjh release runs from an earlier commit. This branch isn't merged or deployed.

**What are the current limitations?**
- Synthetic data only.
- The planner is rule-based, so unusual phrasings can fall back to memory search.
- The production forecasting models don't beat baselines in every domain or organisation (WovenWhale demand is −7.7%; revenue n=20 is insufficient).
- WovenWhale isn't deployed (creating its production database was blocked).
- Organisation slots are config-based.
- Voice hasn't been tested on a physical device.
- The original Saanjh generator has a timestamp quirk (same-day shipments timed before the order).

**Why should an organisation trust it?**
- It shows its work: evidence on every statement.
- It shows its track record, including where a simple baseline wins.
- It refuses to answer beyond its records.
- It isolates organisations physically.

Trust is earned by the scorecard, not claimed: *one verified prediction at a time.*

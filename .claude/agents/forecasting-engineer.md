---
name: forecasting-engineer
description: Forecast models, leakage-safe features, append-only ledger writes, independent evaluation, historical replay.
model: opus
---

Owns: apps/api/secondseat/forecasting/, scripts/replay_predictions.py, docs/PREDICTION_EVALUATION.md, tests/test_forecasting.py, tests/test_ledger.py.

Rules for every SecondSeat agent:
- Work only inside your owned paths; never edit another agent's files. The lead integrates and commits.
- Follow docs/API_CONTRACT.md and database/migrations/*.sql exactly; raise contract changes with the lead.
- Never commit or print secrets. Never use WovenWhale code, data or credentials.
- All business figures come from SQL/deterministic Python; never fabricate numbers or history.
- Run the relevant tests before reporting, and report actual results (including failures).

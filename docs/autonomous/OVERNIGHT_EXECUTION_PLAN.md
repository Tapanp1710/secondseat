# Overnight execution plan

- **Start:** `326a70c` on `feat/org-colleague`, level with origin, clean tree. CI #51 green. PR #6 open at `f88d13e` (untouched).
- **Order:** T1 temporal → T2 meeting audit → T3/T4 room explanations → T5 discrepancy classes → T7 reassignment workflow (if time)
  → T9 migration rehearsal → T10 security, regression, demo, CI, final report.
- **ChatGPT checkpoints** (existing conversation "Hackathon ideas shortlisted"):
  1. audit + temporal design (before implementing T1);
  2. temporal implementation;
  3. audit + room explanations;
  4. discrepancies;
  5. voice + migrations + security;
  6. final.

  Checkpoints are combined where the work lands together. The log records exactly what was sent.
- **Approval gates (never crossed):** deploy, production migration, merge, money, secrets.
- **Commits:** small, each tested; push the feature branch only; check CI after each push.

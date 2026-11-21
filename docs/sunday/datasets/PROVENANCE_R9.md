# Round-9 dataset provenance (all sets complete 2026-11-22, before any candidate was scored)
| set / part | author (independent subagent) | size | role | validator | checksum file |
|---|---|---|---|---|---|
| dev22 meetings | A9-dm22 | 30 (10 en / 10 hi-en / 10 te-en) | development | ERRORS 0 | DEV22_SHA256.txt |
| dev22 negotiations | A9-dn22 | 40 | development | ERRORS 0 | DEV22_SHA256.txt |
| dev22 questions | A9-dq22 | 120 (20 per family; 43 change) | development | ERRORS 0 | DEV22_SHA256.txt |
| val22 meetings | A9-vm22 | 24 (8/8/8; 9 cross entries) | validation (sealed) | ERRORS 0 | VAL22_SHA256.txt |
| val22 negotiations | A9-vn22 | 30 (5 per family) | validation (sealed) | ERRORS 0 | VAL22_SHA256.txt |
| val22 questions | A9-vq22 | 90 (15 per family; 31 change) | validation (sealed) | ERRORS 0 | VAL22_SHA256.txt |
| final9 meetings | A9-fm9 | 30 (10/10/10; 15 cross entries) | final evaluation (sealed) | ERRORS 0 | FINAL9_SHA256.txt |
| final9 negotiations | A9-fn9 | 25 | final evaluation (sealed) | ERRORS 0 | FINAL9_SHA256.txt |
| final9 questions | A9-fq9 | 60 (10 per family; 20 change) | final evaluation (sealed) | ERRORS 0 | FINAL9_SHA256.txt |
- Authors read only scratchpad/r9/spec/ (spec R6, addenda R7/R8/R9 = guidelines R9.1, seed catalogue); never saw system
  output; no safeguard stop occurred this round. Build helpers in scratchpad/a9_build/ (sealed for engineers).
- Protocol PROTOCOL_R9.md was written before any round-9 data.
- Known annotation differences (see PROVENANCE_R9_NOTES.md): superseded-quote price roles differ between negotiation
  authors (not used by any merge metric); language mixes with fixed per-family counts fall short of R7's 40% Telugu +
  English target in val22 (33%) and final9 (36%; 44% counting mixed Telugu-script items) negotiations.
- Coordinator exposure: hand-back reports quoted short phrases of some val22/final9 items; nothing passed to engineers.

## Notes
- 2026-11-22 annotation note: A9-dn22 (dev22 negotiations) labels quotes later superseded as price_rejected; A9-vn22 and
  A9-fn9 label them unit_price/total_price (price_rejected only when explicitly refused). Price roles are not counted
  in number_role_errors (non-price roles only), so no merge metric depends on it. Recorded, not changed.
- Coordinator saw short quoted phrases of val22/final9 items inside author hand-back reports (judgement calls). No
  engineer receives them.

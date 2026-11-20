# Round-8 dataset provenance and independence (checked 2026-11-21, before any candidate scoring)
| set | role | author | written | sealed from engineers | checksum |
|---|---|---|---|---|---|
| dev20 meetings (30) | development | A8-md20 (independent subagent) | 2026-11-19 | no (development) | OK |
| dev20 negotiations / questions | — | A8-nd20 stopped by API safeguard | never produced | — | — |
| val21 meetings (24) / negotiations (30) / questions (90) | validation | A8-mv21 / A8-nv21 / A8-qv21 | 2026-11-19 | yes | OK |
| xv21 meetings (24, 44 cross entries) | cross-meeting validation | A8-xv21 | 2026-11-19 | yes | OK |
| blind8 meetings (30) / negotiations (25) / questions (60) | final blind | A8-bm8 / A8-bn8 | 2026-11-19 | yes | OK |
| dev10–dev19 | development only (spent in earlier rounds) | earlier-round authors | earlier | no | — |
- Authors read only scratchpad/r8/spec/ (guidelines R8.1, formats, seed catalogue) and never saw system output.
- PROTOCOL_R8.md (scoring rules, merge rules) was written before the datasets; its only later change is the dated
  2026-11-21 amendment recording the missing dev20 negotiation/question set (no threshold changed).
- Engineers' brief seals val21, xv21, blind8, blind4–7 and the authors' build scripts (scratchpad/a8*).
- Limitation: dev10–dev19 are NOT independent validation; they are development data only. Kirana and Ask had no new
  independent development set this round.
- Independence of each candidate from validation data is checked at freeze time (grep of the candidate diff and the
  engineer's STEPS.md for sealed paths/ids).

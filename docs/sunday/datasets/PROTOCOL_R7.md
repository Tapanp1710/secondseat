# Round 7 evaluation protocol (pre-registered 2026-11-19, before any round-7 dataset existed)

## Sets
| Set | Author(s) | Role | Who may read items |
|---|---|---|---|
| dev18 (30 meetings, 40 negotiations) | A7-dm18, A7-dn18 | development: tune freely | engineers, coordinator |
| dev19 (24 meetings, 30 negotiations) | A7-v19 | validation: held out; scored once per candidate + base | nobody until after its scoring |
| blind7 (30 meetings, 25 negotiations, 60 questions) | A7-bm7, A7-bn7 | independent evaluation: scored once after freeze | nobody, ever (aggregate only) |
| blind4/5/6 | earlier rounds | sealed | nobody |
Authors were independent subagents that read only the author spec, the round-7 addendum and the seed data block.

## Scorer
`scratchpad/r7/score_r7.py <repo> <db> <out.json> <set> <dir>` (committed copy: scripts/kaira_eval/score_r7.py; derived from the round-6 set scorer; same evaluators:
test_sunday_meetings_eval.evaluate, test_sunday_kirana_fixtures.evaluate, reasoning.classify). Aggregate output only.
Meetings: strict and tolerant decisions; 95% meeting-level bootstrap (5000, seed 5); per-language with Wilson.
Negotiations: pass count (Wilson), AGREED precision/recall (Wilson), per language, per tag kind. Paired base-vs-candidate
comparison by exact McNemar on per-case pass/fail (aggregate discordant counts only).

## dev18 baseline
Scored once on c81f365, rules-only and default (model artifacts present), before any round-7 logic change is
evaluated. Sent to engineers as the "before".

## dev19 validation merge rule (per engineer candidate, rules-only primary, default mode secondary)
Score base c81f365 and the frozen candidate once each, in the same sitting.
- Meetings candidate merges only if, rules-only: decision precision ≥ base, action precision ≥ base, withdrawn
  decisions still current ≤ base, invented owners ≤ base, invented deadlines ≤ base, and decision recall + action
  recall not both lower than base. Default mode must not violate the precision conditions either.
- Kirana candidate merges only if: pass count ≥ base and AGREED precision ≥ base (point estimates).
- If a candidate fails, it is NOT merged in this round (no iteration on dev19; dev19 is then spent). The failure is
  reported.
- Lifecycle and Ask candidates: merge on their tests plus "Ask routing on development question sets unchanged or
  better"; neither may change dev19 meeting/negotiation numbers (checked in the integrated dev19 rescoring, report only).

## blind7 (once)
After merging, the integrated candidate is frozen (commit hash recorded here BEFORE scoring). On ONE fresh database:
1. integrated candidate, no model artifacts (SUNDAY_MODEL_DIR = empty dir) — the out-of-the-box configuration;
2. integrated candidate, model artifacts present (meeting proposer off, default);
3. integrated candidate, SUNDAY_EMBED=off;
4. base c81f365, no model artifacts — reference only, same sitting.
Each configuration is scored exactly once. Reported as-is with denominators and intervals. Nothing is changed in
response and blind7 is not scored again. A target "passes" only if the configuration-1 point estimate meets it; the
interval is reported alongside.

## Deviations recorded during authoring
- blind7 negotiations: Telugu script + Indian English = 9/25 (36%), below the addendum's 40%. Cause: the addendum itself (25 cases with every language ≥ 4 leaves at most 9). Coordinator spec error; set kept as written (author A7-bn7).

## Freeze (recorded before blind7 scoring)
- Integrated candidate FROZEN at c5c0609d3f72b6d3e179a3b91f5161ab26ecb5c1 (branch r7/integ) = c81f365 + r7/life7 (ee6e5ee)
  + r7/ask7 (faa6db9) + dev18/dev19 fixtures and dataset records + one test positive-control fix.
- NOT merged (failed the dev19 rule above): r7/meet7 fa03a0c (withdrawn-still-current 2 -> 4), r7/kir7 699195b
  (AGREED precision 18/23 -> 18/24). Consequently the integrated extraction code for meetings and negotiations is
  identical to c81f365; blind7 meeting/negotiation numbers measure the base extractors.
- blind7 checksums verified against BLIND7_SHA256.txt immediately before scoring.

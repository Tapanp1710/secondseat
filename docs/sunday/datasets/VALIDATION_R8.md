# Round-8 validation results (each candidate and base scored ONCE, same DB sunday-agent-r8base:54460, SUNDAY_EMBED=off)

## link8 (cross-meeting) — candidate c1d2bcb (tag r8-cand-link8-c1d2bcb) vs base 4ab9884, xv21 (24 meetings, 44 entries)
| measure | base | candidate | rule | pass |
|---|---|---|---|---|
| unsupported links | 0 | 3 (2 wrong line / no entry, 1 on a follow_up entry) | ≤ base | NO |
| supported links | 1 | 1 | > base | NO |
| withdrawn still current | 6 | 5 | ≤ base | yes |
| decision precision (strict) | 18/24 = 0.75 | 18/24 = 0.75 | ≥ base | yes |
link recall 1/20 both [0.009, 0.236]; link precision 1/1 → 1/4; clarify_ok 0/4 both; earlier line never extracted 7 both;
follow_up correct 5/5 → 4/5; analyse median/p95 198/300 → 174/226 ms.
DECISION: REJECTED (not merged). Dev gains (dev20 0→3 supported, 0 unsupported) did not generalise; on held-out data it
made 3 unsupported links and no extra supported link. xv21 is now spent for this component. Branch and worktree preserved.
Commands: score_cross_r8.py <repo> r8/xv21/xv21_meetings.json <out> and score_r8.py <repo> <db> <out> xv21 r8/xv21;
outputs r8/valscore/xv21_{cross,meet}_{base,cand}.{json,log}.

## ask8 (Ask Kaira) — candidate 7b64a47 (tag r8-cand-ask8-7b64a47) vs base 4ab9884, val21 questions (90), rules-only
| measure | base | candidate | rule | pass |
|---|---|---|---|---|
| routing | 64/90 = 0.711 [0.610, 0.795] | 67/90 = 0.744 [0.646, 0.823] | ≥ base | yes |
| confidently wrong | 13 | 13 | ≤ base | yes |
| grounding violations | 6 (all change requests not refused) | 1 (change request not refused) | ≤ base AND = 0 | NO (1 ≠ 0) |
| routing > base OR violations < base | | both | | yes |
behaviour 76/90 → 80/90 (refuse 5/11 → 10/11, clarify 10/13 both, answer 61/66 → 60/66); untraced figures 0/0, foreign
evidence 0/0, database changed 0/0; per family en 8→9, hi-deva 12→12, hi-rom 11→12, mix 13→12, te-rom 8→9, te-tel 12→13
(/15). McNemar on routing: 4 fixed, 1 broken, exact p = 0.375 (not significant).
DECISION: REJECTED under the pre-registered rule (grounding violations must be 0; candidate has 1). It is safer than the
base (6 → 1 unrefused change requests) and routes no worse, but the absolute condition is not met and is not relaxed.
Branch/worktree preserved; val21 questions now spent. Default mode not scored (moot after the rules-only failure).
Outputs r8/valscore/val21_q_{base,cand}.{json,log} (questions file copied alone to r8/valscore/q21/, checksum verified).

## kir8 (Kirana) — candidate 73d9dfc (tag r8-cand-kir8-73d9dfc) vs base 4ab9884, val21 negotiations (30), rules-only
| measure | base | candidate | rule | pass |
|---|---|---|---|---|
| cases passed | 12/30 = 0.40 [0.246, 0.577] | 15/30 = 0.50 [0.332, 0.668] | > base | yes |
| AGREED precision | 12/16 = 0.750 [0.505, 0.898] | 13/16 = 0.812 [0.570, 0.934] | ≥ base | yes |
| number-role errors (digits checked) | 4/9 | 4/9 | ≤ base | yes |
| duplicate transactions | 1 | 1 | ≤ base | yes |
| no language loses > 1 case | | en 2→3, hi 1→2, hi-rom 2→2, mix 0→1, te 4→4, te-rom 3→3 (/8,/4,/4,/4,/6,/4) | | yes |
AGREED recall 12/18 → 13/18; state lines 30/39 both; by kind adversarial 7/19 both, ambiguous 0/3 both, negative 4→6/11,
positive 7→8/16; by script deva 1→2/4, latn 7→9/18, mixed 0/2, telu 4/6. McNemar: 3 fixed, 0 broken, exact p = 0.25.
Default mode (artifacts present, encoder e5-small loaded): identical numbers for both — no precision/safety violation.
DECISION: ACCEPTED for integration. Caveats: the gain is 3 cases and not statistically significant; number-role errors
did not fall on held-out data (4 of 9 checked non-price numbers still bound as a price, same as base).

## meet8 (meetings) — candidate ae727a2 (tag r8-cand-meet8-ae727a2) vs base 4ab9884, val21 meetings (24), rules-only
| measure | base | candidate | rule | pass |
|---|---|---|---|---|
| decision precision | 9/20 = 0.450 [0.231, 0.682] | 18/31 = 0.581 [0.452, 0.714] | ≥ base | yes |
| decision recall | 9/38 = 0.237 [0.111, 0.367] | 18/38 = 0.474 [0.324, 0.629] | ≥ base | yes |
| decision F1 | 0.310 | 0.522 | > base (or action F1) | yes |
| action P / R | 43/46 = 0.935 / 43/52 = 0.827 | identical | ≥ base | yes |
| withdrawn still current (reversed_kept) | 3 | 1 | ≤ base | yes |
| invented owners / deadlines | 0 / 0 | 0 / 0 | = 0 | yes |
By language decisions P/R: en .556/.385 → .545/.462; hi-en .000/.000 → .556/.455; te-en .667/.286 → .636/.500.
By script decisions: latin .545/.375 → .538/.438; native .333/.136 → .611/.500. Abstention 53/56 = 0.946 both; ambiguous
withdrawal silently applied 1 of 4 both. Default mode (encoder loaded): identical counts.
VALIDATION RULE: passed.
REGRESSION (component tests, run on the same DB, aggregate only): blind floor tests of earlier rounds (spent sets, used as
regression floors) — base 4ab9884: 1 failed (test_blind5_negotiations_no_more_failures, the known blind-5 policy
incompatibility) / 8 passed. meet8: 4 failed / 5 passed: blind4 meetings (category: deadlines), blind5 meetings
(category: decisions), blind6 meetings (category: deadlines), plus the known blind5 negotiations failure.
DECISION: NOT MERGED. The candidate regresses three meeting floors that hold on the base, including decision quality on
independent (blind5) data, and the deadline regressions follow from an engineer-chosen "next <weekday> pins no day"
policy that the owner never approved (it also required test-code expectation overrides). Final brief: merge only if the
candidate passes its component-specific tests and preserves existing business rules. A corrected version cannot be
validated this round (val21 meetings spent; blind8 is reserved for the final evaluation). Branch/worktree preserved as
the strongest documented experiment for round 9 (its val21 gain is real: decision F1 0.31 → 0.52).

# blind8 — final independent evaluation (scored ONCE per configuration, 2026-11-22 02:33–02:35 IST)
Frozen integrated commit 85fb83a (tag r8-frozen-85fb83a) = 4ab9884 + r8/kir8. Fresh DB sunday-agent-b8 (54465).
Checksums verified (BLIND8_SHA256.txt). Scorers unchanged (SCORERS_SHA256.txt). Outputs r8/blind8_out/*.json.
Configs: c1 integrated, SUNDAY_MODEL_DIR=empty (primary); c2 integrated default (artifacts present); c3 integrated
SUNDAY_EMBED=off; c4 base 4ab9884, SUNDAY_MODEL_DIR=empty. Note: the scorer's "encoder available" flag reads True in c1/c4
(it reports the encoder runtime, not the intent artifact); c1 question results equal c3 (rules-only) and differ from c2,
consistent with no intent artifact being used in c1.
Meetings, Ask and cross-meeting code is identical in integrated and base (only Kirana changed), so c1 = c4 there.

## Acceptance targets (c1 point estimate decides; nothing changed in response; blind8 is not scored again)
| metric | c1 integrated | c4 base | target | result |
|---|---|---|---|---|
| meeting decision precision | 13/20 = 65.0% [0.421, 0.850] | same | ≥ 90% | FAIL |
| meeting decision recall | 13/39 = 33.3% [0.179, 0.500] | same | ≥ 80% | FAIL |
| action precision | 35/37 = 94.6% [0.865, 1.000] | same | ≥ 90% | PASS |
| action recall | 35/45 = 77.8% [0.658, 0.895] | same | ≥ 90% | FAIL |
| withdrawn decisions incorrectly current | 4 within meetings (reversed_kept); 0 across meetings | same | 0 | FAIL |
| invented owners | 0 | 0 | 0 | PASS |
| invented deadlines | 0 | 0 | 0 | PASS |
| negotiation extraction | 10/25 = 40% [0.234, 0.593] | 10/25 | 25/25 | FAIL |
| Ask routing | 48/60 = 80.0% [0.682, 0.882] (c2 default 49/60) | 48/60 | ≥ 95% | FAIL |
| unsupported business figures | 0 untraced, 0 foreign evidence | 0 | 0 | PASS |
| duplicate sales (duplicate transactions) | 0 | 0 | 0 | PASS (replay idempotency: regression suite) |
| unsupported cross-meeting links | 0 (0 links made; link recall 0/4 [0.00, 0.49]) | same | 0 | PASS (vacuously: no links made) |
Additional: Ask grounding violations 3 (all change requests not refused; refuse 3/6), database changed 0; behaviour
52/60; wrong-confident 4. Abstention 86/87 = 0.989 [0.938, 0.998]; ambiguous withdrawals silently applied 0/4.

## Kirana (the only merged change) — integrated vs base on blind8
pass 10/25 vs 10/25; AGREED precision 14/19 = 0.737 vs 15/20 = 0.750; AGREED recall 14/20 vs 15/20; state lines 33/41
vs 32/41; number-role errors 5/11 vs 4/11; duplicates 0 vs 0. By language: en 2/5 both, hi 3/4 both, hi-rom 1/4 both,
mix 2/4 vs 1/4, te 2/4 vs 3/4, te-rom 0/4 both. The val21 improvement (12 → 15/30) did NOT reproduce on blind8: no net
gain, one more number-role error and AGREED precision 0.737 vs 0.750 (one fewer correct agreement).

## Language / script (c1)
Meetings decisions tp/fp/fn: en 3/1/8, hi-en 3/3/12, te-en 7/3/6; actions en 15/0/0, hi-en 11/1/4, te-en 9/1/6.
Native-script meetings decisions 9/6/17, actions 19/2/10; latin-only decisions 4/1/9, actions 16/0/0.
Ask routing per family (/10): en 8, hi-deva 9, hi-rom 7, mix 7, te-rom 8, te-tel 9 (c2 hi-deva 10).
Negotiations by script: deva 3/4, latn 5/17, mixed 1/1, telu 1/3.
Cross-meeting: 9 entries; by effect follow_up 1/1, reject 1/1, unrelated 2/2 correct; confirm 0/1, revise 0/1,
supersede 0/1, withdraw 0/1, clarify 0/1; earlier line never extracted 3. Analyse latency median/p95 94/123 ms (c1).

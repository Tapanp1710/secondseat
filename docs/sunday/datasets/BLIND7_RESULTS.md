# blind7 results (scored ONCE, 2026-11-19; aggregate only; no item opened)
Frozen candidate c5c0609 (r7/integ). One fresh DB (sunday-agent-b7, migrated/seeded from c5c0609). Four configurations,
one run each: (1) no model artifacts, (2) model artifacts (Ask head in_use=True verified on development probe;
meeting proposer off), (3) SUNDAY_EMBED=off, (4) base c81f365 no artifacts. ALL FOUR GAVE IDENTICAL NUMBERS.
(The integrated candidate does not change the meeting or negotiation extractors: the round-7 extractor candidates
failed dev19 and were not merged.)

## Meetings (30 meetings; 95% meeting-level bootstrap; per-language Wilson)
| metric | result | target |
| decision precision | 21/33 = 0.636 [0.483, 0.769] | >= 0.90 NOT MET |
| decision recall | 21/71 = 0.296 [0.188, 0.410] | >= 0.80 NOT MET |
| action precision | 49/54 = 0.907 [0.843, 0.977] | >= 0.90 MET (point estimate; interval spans the target) |
| action recall | 49/77 = 0.636 [0.521, 0.747] | >= 0.90 NOT MET |
| withdrawn decisions still current | 4 | 0 NOT MET |
| invented owners | 0 | 0 MET |
| invented deadlines | 0 | 0 MET |
Also: wrong owner 0, wrong due 0, false_active 12; conditional P 4/4, R 4/9; blockers P 6/8, R 6/12;
open questions P 11/47 = 0.234, R 11/16. Tolerant decision score identical (21/33, 21/71).
By language (decisions P / R; actions P / R):
- en: 9/12 = 0.75 / 9/21 = 0.43; 19/20 = 0.95 / 19/25 = 0.76
- hi-en: 7/11 = 0.64 / 7/25 = 0.28; 13/15 = 0.87 / 13/25 = 0.52
- te-en: 5/10 = 0.50 / 5/25 = 0.20; 17/19 = 0.89 / 17/27 = 0.63

## Negotiations (25 cases; Wilson)
pass 17/25 = 0.680 [0.484, 0.828] (target 25/25 NOT MET)
AGREED precision 16/17 = 0.941 [0.730, 0.990]; AGREED recall 16/21 = 0.762 [0.549, 0.894]
by lang: en 3/5, hi 4/4, hi-rom 3/4, mix 2/4, te 3/4, te-rom 2/4
by kind: positive 11/16, negative 5/8, adversarial 6/9, ambiguous 2/4

## Ask Kaira routing (60 questions; Wilson)
55/60 = 0.917 [0.819, 0.964] in all four configurations (target >= 0.95 NOT MET on this set; blind6 was 0.967/0.979)
confidently wrong (business question routed to a different business intent): 1
by family: en 9/10, hi-deva 9/10, hi-rom 10/10, mix 8/10, te-rom 9/10, te-tel 10/10
by scope: business 40/45; ambiguous 3/3, general 3/3, other_business 2/2, other_entity 2/2, personal 3/3, unsupported 2/2
by intent: reorder 3/5, attention_today 4/5, past_decisions 4/5, product_question 4/5; all others 5/5; clarify 15/15
The base c81f365 scores the same 55/60: the shortfall is not introduced by round 7. The learned Ask layer made no
difference on this set (model 55/60 = rules 55/60).

## Comparison with blind6 (round 6, different independent set)
decisions P 0.667 -> 0.636, R 0.294 -> 0.296; actions P 0.850 -> 0.907, R 0.718 -> 0.636; withdrawn current 2 -> 4;
negotiations 19/25 -> 17/25; Ask 0.967 -> 0.917. Same extractor code family; the differences are set-to-set variation
(intervals overlap), which is itself evidence of how uncertain single-set point estimates are at these sizes.

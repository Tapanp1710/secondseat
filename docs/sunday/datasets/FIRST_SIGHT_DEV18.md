# dev18 first-sight baseline on c81f365 (scored once; development data)
## Negotiations (40 cases; identical rules-only and default mode)
pass 26/40 = 0.650 [0.495, 0.779]; AGREED precision 25/29 = 0.862 [0.694, 0.945]; AGREED recall 25/31 = 0.806 [0.637, 0.908]
by lang: en 7/11, hi 4/5, hi-rom 5/7, mix 2/4, te 5/8, te-rom 3/5
by kind: positive 17/25, negative 8/12, adversarial 10/19, ambiguous 2/5

## Meetings (30 meetings; identical rules-only and default mode; files base_dev18_off.json / base_dev18_on.json)
decisions strict: tp 4 fp 7 fn 33 -> P 4/11 = 0.364 [boot 0.10, 0.667], R 4/37 = 0.108 [0.025, 0.222]; tolerant P 4/10
actions: tp 31 fp 11 fn 27 -> P 31/42 = 0.738 [0.63, 0.842], R 31/58 = 0.534 [0.358, 0.704]
conditional P 4/4, R 4/7; open questions P 5/35 = 0.143, R 5/9; blockers P 3/4, R 3/10
invented_owner 1, invented_due 2, wrong_owner 0, wrong_due 0, reversed_kept (withdrawn still current) 1, false_active 6
by lang (decisions tp/fp/fn; actions tp/fp/fn): en 2/4/11, 13/5/4; hi-en 2/0/14, 12/5/13; te-en 0/3/8, 6/1/10
Coordinator check: labels inspected on 8 meetings and are plausible; misses are genuine (short founder directives
"Fix.", "Scrap COD ...", Devanagari "4499 ही रहेगा", agreement turns), not a scorer/format artefact.

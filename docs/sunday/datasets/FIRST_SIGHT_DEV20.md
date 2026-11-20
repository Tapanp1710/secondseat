# dev20 first-sight baseline (scored ONCE on 4ab9884, 2026-11-19; DEVELOPMENT data)
Scorer: scratchpad/r8/score_r8.py and score_cross_r8.py; JSON in scratchpad/r8/first_sight/. Checksums: DEV20_SHA256.txt.
Rules-only (SUNDAY_EMBED=off) and default (model artifacts present, proposer off) gave IDENTICAL numbers.

## Meetings (30; author A8-md20)
| category | tp/fp/fn | precision | recall | F1 |
|---|---|---|---|---|
| decisions | 4/17/50 | 4/21 = 0.190 | 4/54 = 0.074 | 0.107 |
| actions | 49/8/18 | 49/57 = 0.860 | 49/67 = 0.731 | 0.790 |
| owners | 46/1/3 | 0.979 | 0.939 | |
| deadlines | 28/2/1 | 0.933 | 0.966 | |
| open questions | 11/48/3 | 0.186 | 0.786 | |
| conditional | 1/0/5 | 1.000 | 0.167 | |
| blockers | 3/1/5 | 0.750 | 0.375 | |
invented owners 0; invented deadlines 2; wrong owner 1; withdrawn still current (reversed_kept) 1; false_active 17.
By language (decision P/R; action P/R): en 0.25/0.111, 0.692/0.947; hi-en 0.00/0.000, 1.000/0.565; te-en 0.40/0.111, 1.000/0.720.
By script: latin-only decisions 0.25/0.111, actions 0.692/0.947; native-script decisions 0.154/0.056, actions 1.000/0.646.
Abstention: 69/78 = 0.885 [0.795, 0.938] (ack_only 28/28, relation_unclear 2/2, reported 4/4, hypothetical 3/4,
no_commitment 30/35, unclear_target 2/5); ambiguous-withdrawal candidates silently withdrawn: 0 of 6.

## Cross-meeting (27 entries, through the API pipeline)
Links made 1: supported 0, unsupported 1 (no matching entry). State-changing entries 11: link recall 0/11 [0.00, 0.26].
By effect: follow_up 11/11, unrelated 3/3, reject 1/1 correct (no link); confirm 0/4, revise 0/4, withdraw 0/2,
supersede 0/1, clarify 0/1. Withdrawn still current 1; earlier decision line never extracted 6 of 11.
Analyse latency through the API: median 109 ms, p95 133 ms per meeting.

## Negotiations / questions
dev20 negotiations and questions: NOT AVAILABLE (the author agent was stopped by an API safeguard; awaiting the owner's
decision). Kirana/Ask development baseline = dev18 first sight (FIRST_SIGHT_DEV18.md): negotiations 26/40, AGREED
P 25/29; reproduced exactly by score_r8.py (also: state lines 47/57, duplicate transactions 2).

# dev19 validation (scored once per protocol; 2026-11-19)
## Meetings: base c81f365 vs r7/meet7 fa03a0c (rules-only; default mode identical)
| metric | base | candidate | rule |
| decision P | 9/19 = 0.474 [0.214, 0.737] | 18/32 = 0.562 [0.364, 0.722] | >= base OK |
| action P | 29/39 = 0.744 [0.633, 0.848] | 39/51 = 0.765 [0.66, 0.86] | >= base OK |
| withdrawn still current (reversed_kept) | 2 | 4 | <= base FAIL |
| invented owner / due | 1 / 0 | 1 / 0 | OK |
| decision R | 9/48 = 0.188 | 18/48 = 0.375 [0.226, 0.509] | |
| action R | 29/54 = 0.537 | 39/54 = 0.722 [0.586, 0.848] | |
| wrong owner / wrong due | 1 / 0 | 2 / 1 | (not in rule) |
| false_active | 10 | 14 | |
| open questions P | 9/41 = 0.22 | 10/37 = 0.27 | |
by lang decisions tp/fp/fn base -> cand: en 5/3/12 -> 7/5/10; hi-en 4/3/9 -> 6/4/7; te-en 0/4/18 -> 5/5/13
DECISION: meet7 candidate NOT merged (withdrawn-still-current rose 2 -> 4). dev19 meetings spent.
## Negotiations: base c81f365 (rules-only)
pass 18/30 = 0.600 [0.423, 0.754]; AGREED P 18/23 = 0.783 [0.581, 0.903]; AGREED R 18/24 = 0.750
by lang: en 3/7, hi 2/4, hi-rom 2/4, mix 3/4, te 5/6, te-rom 3/5
## Post-scoring diagnosis (dev19 meetings spent; inspected after the decision)
Candidate withdrawn-still-current = 4 meetings (m03, m05, m10 te/hi; m22 te). Root cause: the revision that supersedes
the earlier decision is a native-script negate-and-replace ("20 नहीं, 15% करो"; "Kraft box కాదు, … pouch తోనే";
"Golconda వద్దు. Drop it."; full advance → "సరే, 50% advance"). The candidate now detects the earlier decision (chair
resolution / explicit "Final"/"Done"), but the supersession step does not link these script/mixed revisions, so the old
decision stays current. Recall gain without a matching supersession gain → exactly the failure the precision rule guards.

## Negotiations: base c81f365 vs r7/kir7 699195b (rules-only; analyser has no model path)
| metric | base | candidate | rule |
| pass | 18/30 = 0.600 [0.423, 0.754] | 19/30 = 0.633 [0.455, 0.781] | >= base OK |
| AGREED precision | 18/23 = 0.783 [0.581, 0.903] | 18/24 = 0.750 [0.551, 0.880] | >= base FAIL |
| AGREED recall | 18/24 = 0.750 | 18/24 = 0.750 | |
Paired: 1 case fixed (d19-n28), 0 newly failing; one new wrong AGREED inside an already-failing case.
DECISION: kir7 candidate NOT merged (AGREED precision below base). dev19 negotiations spent.
Post-scoring diagnosis: d19-n29 (mix): quantity correction "Aloo 3 kaadu, 4 kilo kar do" -> candidate reads "3" as a
price (₹3) and opens a SECOND potato sale at 4 kg × ₹3; the base already failed the case (kept 3 kg, did not apply the
correction) but did not invent a sale. Root cause: Telugu negated-quantity correction parsed as a price mention.
Development gain 26/40 -> 37/40 on dev18 did not transfer: dev19 +1 pass, -1 AGREED precision.

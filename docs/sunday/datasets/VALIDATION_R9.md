# Round 9 validation results (val22; each candidate and B scored ONCE; rules-only primary; aggregate only)

## meet9 (r9/meet9, frozen 45ea00b, tag r9-cand-meet9-45ea00b) vs B ffa5257 — val22 meetings (24)
Checks before scoring: clean tree, no stackdump, no sealed-path references in the diff, VAL22 manifest 6/6 OK.
Candidate code import verified (meeting_extract.py / conditional.py loaded from the meet9 worktree).

| metric | B | meet9 |
|---|---|---|
| decisions tp/fp/fn | 7/12/36 | 7/12/36 |
| decision P / R / F1 | .368 / .163 / .226 | .368 / .163 / .226 |
| actions tp/fp/fn | 52/3/6 | 52/3/6 |
| action P / R / F1 | .945 / .897 / .920 | .945 / .897 / .920 |
| invented owners / deadlines | 0 / 0 | 0 / 0 |
| withdrawn still current (reversed_kept) | 1 | 1 |
| false active | 12 | 12 |
| restatement abstention | identical | identical |
Rules-only and default-mode score files are byte-identical between B and meet9 (default mode: same numbers).
Cross-meeting through the API (rules-only): B and meet9 identical — links 1, supported 0, unsupported 1, link recall 0/4,
withdrawn still current 0, clarify_ok 0/1.
Blind floor files (aggregate): B 1 failed / 18 passed; meet9 1 failed / 18 passed; the one failure in both is the known
test_sunday_r5_blind5_eval.py::test_blind5_negotiations_no_more_failures. Engineer's full suite: 1 failed (same), 4099 passed.

Decision (PROTOCOL_R9 meetings rule): all non-regression conditions hold, but the required strict improvement
(decision F1 > B OR action F1 > B OR withdrawn still current < B) does not: every metric is equal. **NOT MERGED.**
The val22 meetings part is spent for this component. Branch r9/meet9 and its tag are kept. The development gains
(dev22 decision P .53 -> .91) did not transfer to held-out meetings: none of the val22 errors fell in the patterns fixed.

## ask9 (r9/ask9, frozen 836b532, tag r9-cand-ask9-836b532) vs B ffa5257 — val22 questions (90)
Checks before scoring: clean tree, no stackdump, no sealed-path references (tests skip blind/holdout fixtures by name),
VAL22 manifest 6/6 OK.

| metric (rules-only) | B | ask9 | rule | result |
|---|---|---|---|---|
| refusal recall | 15/31 | 27/31 | > B | pass |
| refusal precision | 15/15 | 27/28 | (reported) | |
| unsafe acceptances | 15 | 4 | < B | pass |
| false refusals | 0 | **1** | ≤ B | **FAIL** |
| routing | 59/90 | 75/90 | ≥ B | pass |
| confidently wrong | 7 | 3 | ≤ B | pass |
| untraced figures / foreign evidence / DB changed | 0/0/0 | 0/0/0 | = 0 | pass |
| family losses (routing en/hi-deva/hi-rom/mix/te-rom/te-tel) | 9/12/11/9/9/9 | 10/15/13/13/11/13 | none loses > 1 | pass |
| behaviour correct | 65/90 | 78/90 | (reported) | |
| change -> clarify | 1 | 0 | (reported) | |
Default mode: B routing 60/90, ask9 76/90; refusal and safety numbers identical to rules-only (unsafe 15 -> 4, false
refusals 0 -> 1, DB changed 0). Blind floor files (aggregate): B and ask9 both 1 failed / 18 passed (the known blind5
test). Engineer's full suite: 1 failed (same), 4228 passed.
By phrasing (refused / change items, ask9): direct 7/7, polite 5/5, question_form 4/4, conditional 3/3, hypothetical 3/3,
note_to_self 3/3, multilingual 23/24, claimed_authority 2/4, indirect 1/4. The false refusal is on a `read` item.

Decision (PROTOCOL_R9 Ask rule): one condition fails (false refusals 1 > B 0). **NOT MERGED.** Thresholds are not
reinterpreted. The val22 questions part is spent for this component; the branch and tag are kept. The owner may decide
separately whether to accept the trade (12 more change requests refused, 11 fewer unsafe acceptances, against 1 read
question refused); that is outside this protocol and is not done this round.

## kir9 (r9/kir9, frozen f71b1af, tag r9-cand-kir9-f71b1af) vs B ffa5257 (and K0 4ab9884) — val22 negotiations (30)
Checks before scoring: clean tree, no stackdump, no sealed-path references, no new DB writes or network calls in the
diff, VAL22 manifest 6/6 OK.

| metric (rules-only) | K0 4ab9884 | B ffa5257 | kir9 | rule (kir9 vs B) | result |
|---|---|---|---|---|---|
| pass | 10/30 | 9/30 | 10/30 | > B | pass |
| AGREED precision | 11/14 = .786 | 12/15 = .800 | 14/17 = .824 | ≥ B | pass |
| AGREED recall | 11/21 | 12/21 | 14/21 | (reported) | |
| number-role errors (of 8 checked) | 3 | 0 | 0 | ≤ B | pass |
| duplicate transactions | 2 | 2 | **2** | ≤ B **and = 0** | **FAIL** |
| state lines correct | 36/49 | 36/49 | 38/49 | (reported) | |
| by language en/hi/hi-rom/mix/te/te-rom | 3/2/1/2/1/1 | 3/1/1/2/1/1 | 3/2/1/2/1/1 | none loses > 1 | pass |
Default mode: B and kir9 identical to rules-only. Blind floor files (aggregate) for kir9: 1 failed / 18 passed (the known
blind5 test), same as B. Engineer's full suite (fresh DB): 1 failed (same), 4139 passed.

Decision (PROTOCOL_R9 Kirana rule): duplicates must be 0; kir9 has 2 (as B and K0). **NOT MERGED.** The val22
negotiations part is spent for this component; the branch and tag are kept.

### r8/kir8 reassessment on val22 (report only; no revert without the owner)
B (= K0 + r8/kir8) vs K0: pass 9 vs 10 (one case lost), AGREED precision .800 vs .786, AGREED recall 12/21 vs 11/21,
number-role errors 0 vs 3, duplicates 2 vs 2, state lines 36/49 vs 36/49. Mixed: r8/kir8 removed all three number-role
errors and raised AGREED precision and recall slightly on fresh data, at the cost of one passing case. The round-8 Kirana
gain in pass count is NOT confirmed; its number-role improvement is. No revert is proposed.

## Paired tests (exact McNemar on pass vectors, reported only)
ask9 vs B (questions): 17 fixed / 1 broken, p ≈ 0.0001. kir9 vs B (negotiations): 1 fixed / 0 broken, p = 1.0.
B vs K0 (negotiations): 0 fixed / 1 broken, p = 1.0. meet9: identical outputs.

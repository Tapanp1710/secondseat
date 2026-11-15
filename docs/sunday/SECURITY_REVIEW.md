# Sunday: security review and fixes

An independent reviewer (read-only, no access to the author's reasoning) reviewed the Sunday backend. It reported 11
findings, none critical. Each was reproduced against the code where possible, then fixed or recorded as open.

| # | Sev | Finding | Outcome | Test |
|---|---|---|---|---|
| 1 | High | CPU denial of service: every statement re-analysed the whole conversation; one 4,000-character statement took 1.4 s in the extractor (reproduced) | Each statement is analysed on ≤ 300 characters; a counter conversation is capped at 200 statements (409 `conversation_full`) | `test_1_analysis_is_bounded…` |
| 2 | Med | A mis-heard huge price ("999999999999 rupees") overflowed a column, so the conversation could never be ended (500 on every retry) | Implausible prices and quantities are dropped with a stated uncertainty, never stored or proposed | `test_2_an_implausible_spoken_price…` |
| 3 | Med | An agreed total was silently rounded: "3 soap for ₹100" became 3 × ₹33.33 = ₹99.99 (reproduced) | The decision carries the agreed total exactly; confirm accepts a total consistent with its per-unit description within ≤ 1 paisa per unit | `test_3_an_agreed_total_is_recorded_exactly…` |
| 4 | Med | The upload idempotency key used Python's per-process `hash()` of the first 4 KB, so two recordings with the same length and leading silence collided and the second was silently dropped | SHA-256 of the whole file; header-based duration check before decoding; 25 MB / 5 min limits | `test_4_different_recordings…` |
| 5 | Med | Defence in depth: RLS policies are `using (true)`; `ss_api` could insert businesses and memberships | Migration 0022 revokes INSERT on `sd.businesses` / `sd.business_members` from `ss_api`. **Open:** per-request RLS keyed on a session setting, and composite (business_id, id) foreign keys on every child table. Isolation is enforced in every query (tested) | `test_5_the_api_role_cannot_create…` |
| 6 | Low/Med | A spoken "not now" deferred decisions without re-checking their status (could resurrect a rejected decision as deferred under a race) | Rows locked; the update requires an open status | code review |
| 7 | Low | A human outcome (COMPLETED/REJECTED) on a negotiation could be overwritten by a concurrent re-analysis | Row locked; the update keeps human outcomes in SQL | code review |
| 8 | Low | Any shopkeeper turn containing "later" became a defer command, losing "ok deal, pay later" (reproduced) | A command is a short turn with no numbers and no acceptance word | `test_8_pay_later…` |
| 9 | Low | Upload decoded before checking duration; large transient memory | Duration checked from the WAV header first; size limit lowered | (as 4) |
| 10 | Low | Restock key reused across products was ignored; storefront key reused for a different cart returned the old order | Restock keys are per product; a different cart with the same key is 409 `key_reused` | `test_10_idempotency_keys…` |
| 11 | Low | Voice verify was an unlimited score oracle; Sarvam client per call and non-JSON replies unmapped; stream registry never pruned; live capacity global; price edits not audited; staff can edit and confirm | Verify rate-limited (10/min); Sarvam client reused, non-JSON → retryable error; registry pruned after the manager forgets a stream. **Open (documented):** global live capacity, price-edit audit, staff confirm is by design (any member can record a sale) | `test_11_voice_verification_is_rate_limited` |

Verified correct by the reviewer: membership on every route; every query scoped by business; live stream ownership; the
confirm path (lock order, version checks, conditional stock decrement, one order per decision, idempotency by business
and action); stale/rejected/deferred decisions never change stock; owner-only actions; append-only tables; no transcript
path executes anything; the Sarvam key is never returned or logged; meeting extractor not vulnerable to ReDoS.

## Overnight sprint (2026-11-16)
| Area | Finding | Outcome | Test |
|---|---|---|---|
| Decisions (High) | Confirm and conversation re-analysis locked rows in opposite orders → deadlock (500); a just-recorded sale could get a second open decision | One lock order (negotiation row, then decision) everywhere; `propose()` checks after locking | `test_sunday_integrity.py` (fails on the old code) |
| Decisions (Med) | A retry racing its own original got 409 | Idempotency re-checked after the lock | integrity tests |
| Decisions (Med) | "List price changed → stale" was documented but not implemented | Implemented | integrity tests |
| Decisions (Med) | Editing a > 48 h decision revived it | Becomes stale | integrity tests |
| Decisions | Confirm could not be bound to the displayed terms | Optional `expected_*` terms → 409 `terms_mismatch` | `test_confirm_can_be_bound…` |
| Decisions | Later speech overwrote a human correction (version-guarded, but the correction was lost) | Human edits win; the conversation's suggestion is noted | `test_a_human_correction…` |
| Isolation | Full matrix: every `/b/{biz}` route × unauthenticated / other business / foreign ids in URL and body / staff vs owner / memory / idempotency keys / secret scan | No product bug found; new routes fail the test until classified | `test_sunday_isolation.py` (227) |
| Sarvam | Key handling | Never logged, returned or echoed (tested with caplog and error bodies) | `test_sunday_sarvam.py` |
Remaining open items are unchanged (per-request RLS, composite foreign keys, global live capacity, price-edit audit).

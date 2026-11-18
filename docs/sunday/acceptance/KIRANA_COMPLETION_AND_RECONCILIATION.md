# Kirana: transaction completion checks and stock/revenue reconciliation

> Sunday was renamed Kaira on 2026-11-18 ("Kaira — Your AI Business Companion"). Only the product name changed: code identifiers such as `apps/sunday`, `/api/sunday`, `SUNDAY_*` and `docs/sunday/` keep their names (docs/sunday/KAIRA_RENAME.md).

> **Status: these tests have NOT been performed.** The worked example below uses invented numbers to show the
> arithmetic; it is not a result. Results must not be claimed until the tests are performed.

## 1. Before tapping Confirm (shopkeeper, every card)

Agreement is not a sale. A card becomes a sale only when the shopkeeper confirms it. Check, in this order:

| # | Check | If wrong |
|---|---|---|
| 1 | **Did a sale really happen?** Goods handed over and paid (or put on credit as usual). | Reject. |
| 2 | **Product** is the one that was sold (right variety, e.g. toor dal vs moong dal). | Edit the product if the app allows it, or reject and note it. Fill in an error form. |
| 3 | **Quantity** matches what was weighed or counted. | Edit, then confirm. Error form. |
| 4 | **Price per unit and total** match what was agreed out loud and what was paid. Totals must be exact (no rounding). | Edit, then confirm. Error form. |
| 5 | **Label / status**: a card marked **Not agreed** or **needs clarification** is not an agreed sale. Confirm it only if you personally know the sale happened at the shown price (for "needs clarification": only after the customer accepted the **new** price). | Reject or edit. |
| 6 | **Evidence lines** on the card were really said, by the speakers shown. | Error form (wrong speaker / invented text is Critical). |
| 7 | **Only one card** for this sale (no duplicate from a price change or a retry). | Confirm one, reject the duplicate. Error form (duplicate). |
| 8 | Notes on the card (for example "quantity not stated, assumed 1 unit", "bundle share proposed", "speaker uncertain") have been read and the values checked. | Edit. |

After tapping Confirm, check once: the card shows **Confirmed**; the product's stock dropped by the sold quantity;
today's revenue rose by the total. Write the time on the session log (for the "confirm → stock updated" latency).

Never: confirm an old card after the price changed (the app should refuse; if it does not, that is Critical); confirm to
"see what happens"; confirm something the observer did not see sold.

## 2. End-of-session reconciliation (owner + observer)

Purpose: prove that stock and revenue moved **only** for confirmed sales, **exactly once** each
(KIRANA_REAL_WORLD_VALIDATION.md §4a: "Agreement vs completed sale" and "Duplicate execution" must both be 0).

Do it for every product used in the session (at least the scenario products). Before the session, write the physical
opening count and the app's opening stock. Avoid restocking test products during the session; if you must, record it.

### Sheet

| Product | Unit | A. Physical count at start | B. App stock at start | C. Sold by observer's log (real handovers) | D. Confirmed in app (sum of confirmed cards) | E. Restocked during session | F. Expected physical = A − C + E | G. Physical count at end | H. App stock at end | Physical gap = G − F | App gap = H − (B − D + E) | D vs C |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| | | | | | | | | | | | | |

Revenue:

| I. App revenue at start of session | J. Sum of totals of confirmed cards | K. App revenue at end | Revenue gap = K − (I + J) | L. Cash/UPI actually received for those sales (observer) | J vs L |
|---|---|---|---|---|---|
| | | | | | |

How to read it:
- **App gap ≠ 0** → stock moved without a confirm, or twice: **Critical**, stop condition.
- **Revenue gap ≠ 0** → same: **Critical**.
- **D ≠ C** → the shopkeeper confirmed something not sold, or did not confirm a real sale. Not a software failure by
  itself; find the card and write down why (missed card, wrong card, forgot to confirm).
- **Physical gap ≠ 0** → counting error, wastage, sales outside the test (count again; note it, not a Kaira failure).
- **J ≠ L** → a confirmed price differs from the money received: check that card's price (error form).

### Worked example (invented numbers, for illustration only)

Session of one hour, three products.

| Product | Unit | A | B | C | D | E | F = A − C + E | G | H | Physical gap | App gap | D vs C |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Potatoes | kg | 60 | 60 | 4 | 4 | 0 | 56 | 56 | 56 | 0 | 56 − (60 − 4 + 0) = **0** | equal |
| Onions | kg | 50 | 50 | 3 | 3 | 0 | 47 | 46.5 | 47 | −0.5 (spillage noted) | 47 − 47 = **0** | equal |
| Tomatoes | kg | 30 | 30 | 2 | 3 | 0 | 28 | 28 | 27 | 0 | 27 − (30 − 3) = **0** | **D > C by 1** |

Revenue: I = ₹0 (new test business). Confirmed cards: potatoes 4 kg × ₹55 = ₹220; onions 3 kg × ₹45 = ₹135;
tomatoes three 1 kg cards at ₹35, ₹40 and ₹45 = ₹120. J = ₹475, K = ₹475 → revenue gap **0**.
Money received L = ₹220 + ₹135 + ₹80 (two tomato sales, at ₹35 and ₹45) = ₹435 → J − L = ₹40.

Reading: the software kept stock and revenue consistent with the confirmed cards (both app gaps 0, revenue gap 0), so
there was no unconfirmed or double execution. But tomatoes were confirmed for 3 kg while 2 kg were sold, and the money
is ₹40 short. The cards show that the K-09 conversation produced **two** tomato cards, one at the old ₹40 and one at the
revised ₹45, and both were confirmed. A price revision must reopen the **same** card (status "needs clarification"), so a
second card created by Kaira is a **Critical** error (duplicate from a price revision); if the shopkeeper had added
the second sale by hand, it is a procedure error. Fill in an error form with the conversation time and both cards. The
onion half-kilo is spillage, not a Kaira failure.

## 3. Day-end summary line (copy into the results template)

Date ____ | Sessions ____ | Confirmed cards ____ | App stock gaps (must be all 0) ____ | Revenue gap (must be 0) ____ |
Duplicate executions (must be 0) ____ | Sales completed without confirm (must be 0) ____ | D ≠ C cases ____

# Kirana: shopkeeper test procedure

> Sunday was renamed Kaira on 2026-11-18 ("Kaira — Your AI Business Companion"). Only the product name changed: code identifiers such as `apps/sunday`, `/api/sunday`, `SUNDAY_*` and `docs/sunday/` keep their names (docs/sunday/KAIRA_RENAME.md).

> **Status: these tests have NOT been performed.** No real shopkeeper or customer has been recorded. Results must not
> be claimed until the tests are performed and the result sheets are filled in.

For: the owner running the test, the shopkeeper and one observer. Time needed: 30 minutes setup, then sessions of
about 1 hour. Screen labels below are the ones in the app at the time of writing ("Start counter conversation",
"Start listening", "Stop listening", "End conversation"); if they differ, follow the screen and note the difference.

## 1. Before the day

- [ ] Section A of [VALIDATION_READINESS_CHECKLIST.md](../VALIDATION_READINESS_CHECKLIST.md) is done: app deployed,
      Sarvam key entered **with a usage limit in the Sarvam dashboard**, `scripts/smoke_sunday.py` passed.
- [ ] A **separate test business** exists (see [DATA_HANDLING.md](DATA_HANDLING.md)), created with
      `scripts/create_sunday_business.py`, with the shop's real product list, prices and local names (aliases) for each
      product in Telugu, Hindi and English as the shopkeeper actually says them.
- [ ] Opening stock in the app matches a physical count of the products used in the test (write the count on the
      reconciliation sheet, [KIRANA_COMPLETION_AND_RECONCILIATION.md](KIRANA_COMPLETION_AND_RECONCILIATION.md) §2).
- [ ] Shopkeeper's account works on the shop phone; they can sign in and open the business.
- [ ] Printed: counter notice and consent script ([KIRANA_CUSTOMER_CONSENT.md](KIRANA_CUSTOMER_CONSENT.md)), scenario
      sheets, consent log, error forms, reconciliation sheet.
- [ ] Retention period decided and written into the consent script and notice.
- [ ] The shopkeeper has read this page and agreed (in writing, on the consent log) to take part.

## 2. Setup at the counter (each day)

1. Put up the **counter notice** where a customer standing at the counter can read it before they speak.
2. Phone: charged (or on a charger), Wi-Fi or mobile data working, screen timeout set to the longest value, volume
   irrelevant (Kaira never speaks).
3. Open the app in the phone browser, sign in, open the test business, go to **Counter**. Allow microphone access when
   asked. If access was denied earlier, allow it in the browser's site settings.
4. Check the line "Speech recognition:" on the Counter page shows Sarvam as ready. If it says not available, **stop**:
   do not run sessions on the development adapter and call them real.

### Microphone placement

| Do | Don't |
|---|---|
| Phone flat on the counter, microphone end (bottom edge) pointing toward where customers stand, about 0.5–1 m from both people | Phone in the shopkeeper's pocket or hand |
| Same place every session; mark it with tape | Phone behind the weighing scale, next to a fan, radio or TV speaker |
| Note the distance and the noise (quiet / normal / loud / road noise) on the session log | Cover the microphone with a case flap or plastic |

To cover the test matrix (KIRANA_REAL_WORLD_VALIDATION.md §3), some sessions should deliberately use 1–2 m distance and
noisy periods. Write the condition on each session log.

## 3. Shopkeeper voice enrolment (once, then whenever roles look wrong)

1. On the Counter page, open the voice enrolment section (owner sign-in required).
2. Shopkeeper alone, normal speaking voice, phone in its usual counter position: speak for 15–30 seconds (for example,
   read out the day's prices). No customer or other voice during these seconds.
3. Do it once in a quiet moment. If the shop is never quiet, do it in the noise you normally have and note that.
4. Check: in a test conversation with the observer acting as customer, the shopkeeper's lines show as **Shopkeeper**
   and the observer's as **Customer** or **Unknown**.
5. Re-enrol if the shopkeeper is shown as Customer more than now and then. **If any customer line is ever shown as
   Shopkeeper, stop the session and fill in an error form**: that is a stop condition.

Without enrolment every speaker stays "Unknown". That is correct behaviour, not a failure, but cards will carry a
"speaker uncertain" note and lower confidence.

## 4. Running a session

A session is one test period (for example one hour). Inside it there are many **conversations** (one per customer).

For each customer:
1. **Consent first.** Before the customer starts talking about purchases, the shopkeeper says the consent script (or
   points to the notice and asks "is that OK?"). If the customer says no, **do not start** (or end the conversation at
   once) and serve them normally. See [KIRANA_CUSTOMER_CONSENT.md](KIRANA_CUSTOMER_CONSENT.md).
2. Tick the box "I confirm that people at this counter know Kaira may transcribe the conversation, and I agree to it",
   tap **Start counter conversation**, then **Start listening**.
3. Serve the customer normally. Do not speak to the phone, do not repeat things for the app, do not look at the screen
   during the haggling. Kaira never speaks; if it ever makes a sound or interrupts, fill in an error form.
4. The observer writes, on the scenario sheet or a blank log line: customer code (C01, C02 …), language, what was really
   agreed (product, quantity, price) or "no sale", and the clock time when the agreement was said.
5. When the customer leaves: **Stop listening**, then **End conversation**.
6. Go to **Decisions** and handle the card using [KIRANA_COMPLETION_AND_RECONCILIATION.md](KIRANA_COMPLETION_AND_RECONCILIATION.md) §1.
   Do not confirm anything that did not really happen. The shopkeeper may also hand over the goods first and confirm
   afterwards; what matters is that the card is checked against what really happened.
7. Observer writes the time the card appeared and the time stock/revenue changed after confirm (for latency).

Scripted scenarios: for the scenarios in [KIRANA_SCENARIO_SHEETS.md](KIRANA_SCENARIO_SHEETS.md), the "customer" is a
consenting helper (friend, family member, staff) who follows the scenario, not a member of the public. Real customers are
only recorded for natural conversations, with their consent.

## 5. Ending the session

1. Make sure no conversation is left running (Counter page shows no active conversation).
2. Deal with every pending card: confirm (only if it really happened), reject, or leave one deliberately unconfirmed
   overnight if you are testing stale cards (§5 of KIRANA_REAL_WORLD_VALIDATION.md).
3. Count the stock of the test products and compare with the app: reconciliation sheet.
4. Fill in the session log in [KIRANA_RESULTS_TEMPLATE.md](KIRANA_RESULTS_TEMPLATE.md).
5. Take down the counter notice if no more sessions follow today.

## 6. When to stop immediately (stop conditions)

Stop the session, write an error form with severity **Critical**, and do not continue until it is understood:
- a customer line shown as **Shopkeeper**;
- stock or revenue changed without a confirm, or changed twice for one confirm;
- a card with a price nobody agreed to shown as agreed (an "extra agreed sale");
- an old confirmation completing a sale at a changed price;
- data from another business visible;
- Kaira speaks, beeps or otherwise interrupts a customer;
- a transcript shown as live that came from a recording or the development adapter.

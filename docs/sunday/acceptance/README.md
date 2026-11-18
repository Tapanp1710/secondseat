# Kaira: real-world acceptance test pack

> Sunday was renamed Kaira on 2026-11-18 ("Kaira — Your AI Business Companion"). Only the product name changed: code identifiers such as `apps/sunday`, `/api/sunday`, `SUNDAY_*` and `docs/sunday/` keep their names (docs/sunday/KAIRA_RENAME.md).

> **Status: these tests have NOT been performed.** No real participant has been recorded, no real shop or meeting
> has been used, and live Sarvam speech recognition has not been verified. Nothing in this folder is a result.
> Results must not be claimed (in documents, demos, pitches or conversations) until the tests have actually been run
> with consenting participants and the filled-in sheets exist.

This folder holds everything a non-technical owner needs to run the real-world acceptance tests with a shopkeeper (Kirana)
and with a small meeting team (WovenWhale). It is written to be printed. The pass/fail thresholds are **not** defined
here: they live in [KIRANA_REAL_WORLD_VALIDATION.md](../KIRANA_REAL_WORLD_VALIDATION.md) §4a and
[WOVENWHALE_REAL_WORLD_VALIDATION.md](../WOVENWHALE_REAL_WORLD_VALIDATION.md) "Pass criteria". All thresholds are
**proposed** until the owner confirms them in writing.

## What is in this folder

| File | Use it for | Print? |
|---|---|---|
| [DATA_HANDLING.md](DATA_HANDLING.md) | What is stored, where, for how long; deleting test data afterwards; never committing recordings | read once |
| **Kirana (counter)** | | |
| [KIRANA_SHOPKEEPER_PROCEDURE.md](KIRANA_SHOPKEEPER_PROCEDURE.md) | Setup, voice enrolment, microphone placement, starting and stopping a session | yes |
| [KIRANA_CUSTOMER_CONSENT.md](KIRANA_CUSTOMER_CONSENT.md) | Verbal consent script (English, Hindi, Telugu), counter notice, opt-out, what is stored | yes (notice + script) |
| [KIRANA_SCENARIO_SHEETS.md](KIRANA_SCENARIO_SHEETS.md) | 16 scenarios with expected outcomes | yes |
| [KIRANA_COMPLETION_AND_RECONCILIATION.md](KIRANA_COMPLETION_AND_RECONCILIATION.md) | What to check before tapping Confirm; end-of-session stock and revenue count, with a worked example | yes |
| [KIRANA_RESULTS_TEMPLATE.md](KIRANA_RESULTS_TEMPLATE.md) | Session log, per-scenario results, pass/fail sheet, how to run `scripts/validate_recordings.py` | yes |
| **WovenWhale (meetings)** | | |
| [WOVENWHALE_CONSENT_FORM.md](WOVENWHALE_CONSENT_FORM.md) | Written consent form, right to stop, what is stored | yes, one per participant |
| [WOVENWHALE_MEETING_PROCEDURE.md](WOVENWHALE_MEETING_PROCEDURE.md) | Live and upload capture, speaker labels, reviewing decisions, actions, owners, deadlines and evidence; two-reviewer process | yes |
| [WOVENWHALE_SCENARIO_SHEETS.md](WOVENWHALE_SCENARIO_SHEETS.md) | Meeting scenarios, including withdrawn and superseded decisions | yes |
| [WOVENWHALE_SCORING_SHEET.md](WOVENWHALE_SCORING_SHEET.md) | Per-meeting scoring sheet and the summary that is compared with the pass criteria | yes |
| **Both** | | |
| [ERROR_AND_FAILURE_REPORT_TEMPLATE.md](ERROR_AND_FAILURE_REPORT_TEMPLATE.md) | One form per thing that went wrong | yes, several copies |

## Who does what

| Role | Kirana | WovenWhale |
|---|---|---|
| **Owner** (runs the test) | Briefs the shopkeeper, keeps the consent log, fills in the results, decides pass/fail | Collects consent forms, runs capture, organises the review |
| **Shopkeeper** | Serves customers normally, asks for consent, confirms or rejects Kaira's cards | — |
| **Observer** (one helper) | Stands near the counter with the scenario sheet and a watch; writes down what was really said and agreed | Takes the written reference notes during the meeting |
| **Reviewers** (two people) | Optional second check of the error forms | Score each meeting independently, then compare (see the meeting procedure) |
| **Technical helper** | Runs `scripts/validate_recordings.py` if recordings were made for scoring; deletes test data | Same; enables diarised upload if used |

## Order of work

1. Read [DATA_HANDLING.md](DATA_HANDLING.md). Decide the retention period and write it into the consent texts.
2. Owner confirms (or changes) the proposed thresholds and signs the "thresholds confirmed" line in the results template.
3. Work through section A of [VALIDATION_READINESS_CHECKLIST.md](../VALIDATION_READINESS_CHECKLIST.md) (deployment,
   Sarvam key with a spending limit, a separate test business).
4. Kirana: procedure → consent → scenarios → completion checks → reconciliation → results.
5. WovenWhale: consent forms → capture → two-reviewer scoring → results.
6. Delete test data as described in [DATA_HANDLING.md](DATA_HANDLING.md).
7. Only then add result rows to the two `*_REAL_WORLD_VALIDATION.md` documents.

## Words used in these sheets

| Word | Meaning |
|---|---|
| Quoted price | A price someone said. It is **not** an agreed price. |
| Agreed price | A price both sides accepted out loud. It is still **not** a sale. |
| Pending decision / card | What Kaira shows the shopkeeper after a conversation: product, quantity, price, the lines it heard. Nothing changes until the shopkeeper confirms. |
| Completed sale | A card the shopkeeper confirmed. Only now do stock and revenue change, exactly once. |
| "Not agreed" | Label on a card where a price was quoted but never accepted. Must never become a sale without an explicit confirm. |
| "Needs clarification" | Status of a card whose price changed after an earlier agreement. The old confirmation no longer counts; the customer must accept the new price and the shopkeeper must confirm again. |
| Unknown speaker | Kaira could not tell who spoke. It must stay "unknown"; it is never guessed. |

Note on labels: the "Not agreed" label and the "needs clarification" status are the owner-approved behaviour for round 3.
If the screen shows different wording (for example "final price was not agreed" in the card's notes), record exactly
what the screen showed in the results; the test checks the behaviour (no sale, no stock or revenue change, explicit
confirmation needed), not the exact words.

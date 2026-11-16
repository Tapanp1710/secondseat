# Sunday: final product status

Date 2026-11-16. Branch `hackathon/sunday-autonomous-build`. Feature-by-feature classification: FINAL_ACCEPTANCE_MATRIX.md.
Test evidence: FINAL_TEST_REPORT.md.

## 1. Short answer

Sunday is a **complete local product for both demonstration businesses**. On an isolated local stack, both full
workflows run from login to their main outcome:

- **Kirana**: sign in, listen at the counter, negotiate (Telugu, Hindi, English, code-mixed), agree, then a pending
  decision. Then confirm, edit, clarify, defer or reject. A confirmed sale updates the order, stock and revenue exactly
  once, appears in history, and is answered in Ask Sunday.
- **WovenWhale**: sign in, record, upload or type a meeting, get a transcript with speakers and times, then decisions,
  action items, owners, deadlines and open questions with source lines. These go into memory, then answer "what did we
  decide" and "what is overdue" with sources.

It is **not** verified in the real world. No real shop, meeting or participant has been used. Sarvam speech recognition,
Sarvam diarisation and a real LLM provider have only been tested with mocks. Production deployment remains gated
(DEPLOYMENT_APPROVAL_CHECKLIST.md). No feature is classified COMPLETE AND VERIFIED, because none has real external evidence.

## 2. What "complete locally" rests on

- Automated suites on a freshly migrated and seeded Postgres 17 (results in FINAL_TEST_REPORT.md): the backend suite,
  the database-dependent forecasting, ledger and seed tests, the Sunday and SecondSeat web unit tests and builds, and the
  Playwright browser suite. The browser suite runs both workflows, including live microphone capture transcribed by local
  faster-whisper from synthesised speech.
- Synthetic regression sets created in this mission:
  - 90 multilingual negotiations: 87 pass, 3 known gaps.
  - 32 meetings (24 dev, 8 held-out): 0 invented owners or deadlines; held-out decision recall 0.625 and action recall
    0.714.
  - An owner-question fixture for both businesses, checked against independent SQL.

## 3. Engineering work that remains (local, no owner input needed, not done)

These are measured gaps, not hidden failures.

1. Meeting extraction recall on unseen phrasing: held-out decisions 0.625, actions 0.714. Missed: "the plan is settled",
   "I agree", bare imperatives, "bhej do", "forget that, we're switching to …". Precision is 1.0, so the failure is a
   missed item, never an invented one.
2. Three negotiation patterns: a bundle price given in a later turn, "aadha aadha kilo X aur Y", and a price correction
   after agreement without a correction word.
3. No global request-body size cap: an authenticated client can send a very large JSON body that is read before
   validation. Per-field limits and the 25 MB upload limit work. A cap is best set at the proxy or with middleware, and
   the size is a deployment choice.
4. Unhandled request errors log the raw exception text, which can include transcripts (personal data, not secrets).
5. Insights and Ask use different reorder formulas, so they can suggest different quantities.
6. A question about another business is answered from the current business's data without saying so (no data leaks).
7. A failed scheduled daily report is recorded as failed but not retried for that day.
8. Withdrawn meeting decisions are excluded but not stored as their own record (would need a migration).
9. `validate_recordings.py` scores the Kirana flow only; meetings are scored by the manual protocol.

## 4. Product decisions for the owner

- When a counter conversation ends with a price quoted but never agreed, Sunday proposes a decision marked "final price
  was not agreed". Nothing changes until the owner confirms. Keep it, drop it, or file it as "needs clarification"?
- Confirm the proposed real-world acceptance thresholds (KIRANA_REAL_WORLD_VALIDATION.md §4a,
  WOVENWHALE_REAL_WORLD_VALIDATION.md).

## 5. External dependencies that genuinely need the owner

| Dependency | Why it needs the owner |
|---|---|
| Sarvam API key with a usage limit | account and spend; SARVAM.md has the three-language procedure |
| Consenting shop, customers and meeting participants | consent; recordings must not be made without it |
| Optional LLM provider key | account and spend; Sunday works without it |
| Database, API and web hosting; GitHub CI visibility; scheduler on `main` | accounts, money, approval (DEPLOYMENT_APPROVAL_CHECKLIST.md) |

## 6. Known limitations (by design or measured)

- Raw audio is not stored. If speech recognition fails for a segment, those words are lost; an error is reported, and
  nothing is invented.
- Without Sarvam diarisation or typed lines, uploaded meeting speakers are "Unknown speaker".
- Hindi and Telugu question understanding in Ask Sunday is keyword-based and covers the tested phrasings.
- Speaker identification has only been measured on synthetic voices.
- Real-world accuracy is unknown until the validation protocols are run.

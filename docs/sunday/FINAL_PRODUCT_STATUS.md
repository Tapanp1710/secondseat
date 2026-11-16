# Sunday: final product status

Date 2026-11-16, updated after the final engineering hardening round. Branch `hackathon/sunday-autonomous-build`.
Feature-by-feature classification: FINAL_ACCEPTANCE_MATRIX.md. Test evidence: FINAL_TEST_REPORT.md.

## 1. Short answer

Both demonstration businesses complete their full workflows **on an isolated local stack**, with synthetic inputs:

- **Kirana**: sign in, listen at the counter, negotiate (Telugu, Hindi, English, code-mixed), agree, then a pending
  decision. Then confirm, edit, clarify, defer or reject. A confirmed sale updates the order, stock and revenue exactly
  once, appears in history, and is answered in Ask Sunday.
- **WovenWhale**: sign in, record, upload or type a meeting, get a transcript with speakers and times, then decisions,
  proposals, withdrawn decisions, action items, owners, deadlines and open questions with source lines. Decisions and
  actions go into memory and answer "what did we decide" and "what is overdue" with sources.

Sunday is **not production-ready and not fully verified**. No real shop, meeting or participant has been used. Sarvam
speech recognition, Sarvam diarisation and a real LLM provider have only been tested with mocks. Nothing is deployed
(DEPLOYMENT_APPROVAL_CHECKLIST.md is unchanged and not approved). No feature is classified COMPLETE AND VERIFIED, because
none has real external evidence.

## 2. What "complete locally" rests on

- Automated suites on a freshly migrated (28 migrations) and seeded Postgres 17: backend, the database-dependent
  forecasting, ledger and seed tests, the Sunday and SecondSeat web unit tests and builds, and the Playwright browser suite
  (both workflows, including live microphone capture transcribed by local faster-whisper from synthesised speech).
- Synthetic regression sets. All are hand-written; none measures real-world accuracy.

| Set | Written by | Result |
|---|---|---|
| 90 multilingual negotiations | the engine's fixers | 90/90 (was 87/90) |
| 41 meetings for development (24 + 17) | the extractor's fixers | see FINAL_WOVENWHALE_VALIDATION.md |
| 8 held-out meetings | written after round 1, never read while fixing | decisions R 0.875, actions R 0.857, P 1.0 |
| **Blind sets**: 12 meetings, 15 negotiations, 100 Hindi/Telugu owner questions | a separate author who never read the engine code, before this round's changes were merged | table in §3 |
| 164 Hindi/Telugu questions | the question-routing fixer (tuned against) | 164/164 (not an estimate) |

## 3. This round: what was fixed and how it measured

Each item has regression tests (FINAL_TEST_REPORT.md Part A).

| Previous gap (round-1 §3) | Now | Blind measurement, before → after |
|---|---|---|
| 1. Meeting recall on unseen phrasing | Ratified decisions ("I agree", "sounds good, let's do it"), settling phrases, withdraw-and-replace, bare imperatives to a named person, Hindi/Telugu commitments and requests. Proposals and withdrawn decisions are stored and shown separately (migration 0031) | decisions P 0.333 / R 0.100 → **0.600 / 0.300**; actions R 0.724 → **0.931** (P 1.0); deadlines R 0.824 → **0.905**; invented owners/deadlines **0 → 0** |
| 2. Three negotiation patterns | Bundle price in a later turn; distributive quantities ("aadha aadha kilo aloo aur pyaaz", "ek ek", "do do packet", "each", చొప్పున); a price revision after agreement reopens the same transaction and refreshes the pending decision (old terms refused) | negotiations **6/15 → 15/15** |
| 3. No global body-size cap | Body-size middleware: 1 MiB default, larger caps only on the upload, voice-sample and import routes; refuses before reading the whole body (Content-Length or streamed) | not applicable |
| 4. Raw exception text in logs | Process-wide safe logging: type, request id, route, SQLSTATE and frames only; SQL parameters hidden; job errors store database errors as type and SQLSTATE | not applicable |
| 5. Different reorder quantities | One shared rule (`analytics.reorder_plan`) for Insights, Ask and proactive purchase orders | not applicable |
| 7. Failed daily report not retried | Retried with backoff, dead-lettered after the limit, one report per business per IST day across retries, races and restarts | not applicable |
| Hindi/Telugu questions | Normalisation (transliteration, spelling variants, a curated vocabulary, "kal" by tense) before routing; English answers unchanged on the tested questions (see §4 item 7) | **45/100 → 87/100** (Devanagari 2 → 22/25, romanised Hindi 20 → 23/25, Telugu script 2 → 19/25, romanised Telugu 21 → 23/25) |

The independent QA pass of the integrated round then found and fixed: the 413 usually never reached real HTTP clients
(the unread body caused a connection reset; the body is now drained first), the uvicorn access log printed query strings
(now `path?<query>`), task owners invented from forms of address and weekdays ("…, Sir", "…, Monday"), and English
questions rewritten as Hindi/Telugu. The coordinator then fixed the meeting precision risks QA reported: reported speech
("the vendor said it's final", "ne kaha … dunga") is no longer a decision or the speaker's commitment, "It's final" no
longer turns an injected command into a decision, and "take a look at this" is not a task without a deadline. Every
evaluation set scored the same after those fixes; ratified decisions now show their agreeing line on the meetings page.

## 4. Engineering work that remains (local, no owner input needed, not done)

These are measured gaps, not hidden failures.

1. **Meeting decisions on unseen phrasing** remain the weakest area: blind decision recall 0.30, precision 0.60. Missed:
   withdrawals phrased without a known cue ("woh plan chhodo", "scratch the price cut … stays at"), agreements that add
   content ("I agree. The sale runs from …"), and Hindi/Telugu settlement phrases ("300 metre pe agree karte hain", "final ga
   … order chestunnam"). Two withdrawn decisions are still kept as decisions on the blind set. Three plain status questions
   are reported as open questions. The ratification rule needs the contracted "let's"; "let us" is missed.
2. **Hindi/Telugu question routing**: 13 of the 100 blind questions misroute: discount questions split between the
   negotiation and decision intents, "most important work right now" goes to meetings, and some Telugu phrasings for
   missed orders and low stock are unknown. Topic words written in script are not searched in meetings; there is no
   general translation; "Which products earn the most?" in English still routes to unknown.
3. Negotiation phrasings still unsupported: "wait, 40 now" without the product, a per-unit price after several products
   ("28 a packet"), a cancel after agreement creating a separate cancelled line. Telugu distributive forms beyond
   చొప్పున are not covered and were not reviewed by a native speaker.
4. A question about another business is answered from the current business's data without saying so (no data leaks).
5. `validate_recordings.py` scores the Kirana flow only; meetings are scored by the manual protocol.
6. Report dead letters appear only in the worker's total dead count (no per-kind count); a dead day can be queued again
   by the next two days' backfill, bounded at about 15 attempts in 3 days.
7. The English guard in the Hindi/Telugu normaliser is a hand-kept word list: the QA pass found and fixed English words
   that were being read as Hindi/Telugu ("selling well" read "well" as the Telugu word for price; gate, park, warm, shell,
   stack, bench, tend, mango), and other collisions may remain.
8. Ambiguous Hindi that Sunday resolves one way, always for a human to confirm: "pyaaz do do kilo aur aloo bhi" gives
   potatoes 2 kg too (with an "each" note); "hundred rupees note hai" after two products is read as a bundle offer.
9. "How well did paneer sell this week?" is answered business-wide, not for paneer (older routing gap).
10. A 401 to a very large POST body can still reset the connection (the body is drained only before a 413); the new
    `ref_utterance_id` foreign key has no index (utterances are append-only, so this costs nothing today).

## 5. Product decisions for the owner

- When a counter conversation ends with a price quoted but never agreed, Sunday proposes a decision marked "final price
  was not agreed". Nothing changes until the owner confirms. Keep it, drop it, or file it as "needs clarification"?
  Unchanged this round, as instructed.
- New this round, the same question for revisions: after a price is revised following an agreement, the refreshed
  pending decision shows the new, not-yet-agreed price, clearly marked; confirming the old terms is refused. Should a
  revised decision be confirmable before the other party accepts, or held as "needs clarification"?
- The reorder rule: order up to 14 IST days of demand, at least twice the low-stock level, draft purchase orders not
  subtracted (nothing records deliveries). Confirm or choose another rule.
- The request-body cap (1 MiB default, `MAX_REQUEST_BYTES`); a proxy-level cap is still recommended when deployed.
- Confirm the proposed real-world acceptance thresholds (KIRANA_REAL_WORLD_VALIDATION.md §4a,
  WOVENWHALE_REAL_WORLD_VALIDATION.md).

## 6. External dependencies that genuinely need the owner

| Dependency | Why it needs the owner |
|---|---|
| Sarvam API key with a usage limit | account and spend; SARVAM.md has the three-language procedure |
| Consenting shop, customers and meeting participants | consent; recordings must not be made without it |
| Native Hindi and Telugu speakers to review vocabulary and examples | language review; the current vocabulary is the engineers' best effort |
| Optional LLM provider key | account and spend; Sunday works without it |
| Database, API and web hosting; GitHub CI visibility; scheduler on `main` | accounts, money, approval (DEPLOYMENT_APPROVAL_CHECKLIST.md) |

## 7. Known limitations (by design or measured)

- Raw audio is not stored. If speech recognition fails for a segment, those words are lost; an error is reported, and
  nothing is invented.
- Without Sarvam diarisation or typed lines, uploaded meeting speakers are "Unknown speaker", so ratification by
  "another speaker" cannot be recognised in such meetings.
- Hindi and Telugu question understanding is a curated vocabulary plus normalisation, not translation.
- Speaker identification has only been measured on synthetic voices.
- Real-world accuracy is unknown until the validation protocols are run.

# Kaira: your business speaks, Kaira understands, your books stay accurate

**Kaira — Your AI Business Companion.** A voice-first bookkeeping companion for Indian kirana stores.
Built for the Scaler × Wispr Flow *India Runs on Voice* hackathon (Small business / local shops theme).

## The problem

A kirana owner sells all day across the counter: customers ask, bargain, change their minds, mix Telugu, Hindi and
English in one sentence, and pay. Writing each sale down means typing into software built for accountants, in English,
while the next customer waits. So most sales are never recorded, stock counts drift, and the owner cannot answer
"how much did I sell today?" or "what should I reorder?" from anything but memory.

Voice is the natural input at a counter: the deal is already being spoken. But a raw transcript is not bookkeeping.
"Aloo 3 kaadu, 4 kilo" ("not 3, make it 4 kilo of potatoes") is a quantity correction, not a ₹3 price and not a second
sale. "38 mein do" is a counteroffer, not an agreement. A generic "okay" does not accept every open offer. Getting any of
these wrong silently corrupts the books.

## What Kaira does

**Voice → understanding → evidence → proposed sale → owner confirmation → verified update → business answers.**

1. **Speak.** On the Counter screen the owner taps *Speak*, picks who is talking (customer / me) and the language
   (తెలుగు, हिन्दी, English). The browser's speech recognition writes the words into an editable box; the owner can fix a
   misheard word before adding the line. Typing and OS-level dictation (Wispr Flow, the phone keyboard microphone) work
   in the same box.
2. **Understand.** Each line goes to Kaira's negotiation engine, which tracks every product being discussed: quantity,
   unit, quoted prices, counteroffers, corrections, payment and change, and who accepted what. It runs deterministic,
   multilingual rules (Telugu and Hindi in native script and romanised, code-mixed with English) and keeps the exact
   words behind every field.
3. **Propose, with evidence.** When the conversation ends, each agreed deal becomes a *proposed sale*: product,
   quantity, unit price, total, the transcript lines that support it, and anything Kaira is unsure about. A deal whose
   price the customer never accepted is labelled *Not agreed* and cannot be confirmed without the owner entering the
   exact terms.
4. **Approve.** The owner confirms, edits, asks for clarification, defers or rejects. A confirmation is bound to the
   version and the exact terms on screen; if anything changed meanwhile, it is refused.
5. **Apply once.** Only a confirmed sale changes stock and revenue, in one database transaction, exactly once
   (replaying the request records nothing more), with an audit trail. The screen then shows stock before → after and
   today's revenue, read back from the database.
6. **Ask.** "How much did I sell today?", "aloo ka stock kitna hai?", "ఏ సరుకులు తక్కువగా ఉన్నాయి?", "What should I
   reorder?" are answered from the shop's own records with the evidence, by voice or text. *Today's briefing* combines
   today's sales, what needs attention and what to reorder. Ask only reads: it has no way to change prices or records. A
   change request such as "set the aloo price to 30" is answered with a refusal and nothing changes (on held-out sets
   some change requests were not recognised as such and got an ordinary answer instead; the records never changed).

## What makes it different

- **AI proposes, people decide, SQL computes.** No model ever writes to the books or computes a figure. Every number
  shown comes from SQL over integer paise and integer milli-units.
- **Evidence for every claim.** Each proposed field links to the words that were said.
- **Built for messy speech.** Corrections, counteroffers, partial acceptance across products, payment and change, and
  unknown speakers are handled explicitly; ambiguity becomes a question for the owner, never a guess.
- **Trustworthy by construction.** Versioned, idempotent confirmations; row-level tenant isolation in Postgres;
  consent required before any conversation; raw audio is never stored; Kaira never speaks (no speech synthesis anywhere).
- **Measured honestly.** The language engine is evaluated on held-out, independently written sets, each scored once under
  pre-registered rules (docs/sunday/FINAL_TEST_REPORT.md). Results are reported as they are, including weaknesses.

## Working today (verified in this repository)

| Capability | Status |
|---|---|
| Counter: browser speech input (te-IN / hi-IN / en-IN), editable lines, speaker toggle | Implemented for Chrome / Edge; tested with a simulated speech API, **not yet with a live microphone** |
| Typed / OS dictation (e.g. Wispr Flow) into the same box | Typing tested; Wispr Flow works as OS dictation into the box but was **not tested here** |
| Labelled sample replay of a Hindi–Telugu code-mixed haggle with a quantity correction | Working |
| Negotiation understanding, proposed sale with evidence and uncertainty | Working (rule-based) |
| Confirm / edit / clarify / defer / reject; version-bound, idempotent | Working |
| Stock + revenue update once, audit history, before → after shown | Working |
| Ask Kaira (sales, stock, low stock, reorder, pending sales, attention today), refusal of change requests | Working; answers are in English even for Telugu / Hindi questions |
| Today's briefing | Working |
| Reorder suggestions with a visible calculation | Working |
| Docker one-command local demo | Working (`docker compose -f docker-compose.kaira.yml up --build`) |
| Public live deployment | Not available: see SUBMISSION_CHECKLIST.md |

## Limitations (stated plainly)

- **Accuracy is not solved.** On held-out, independently written negotiation sets the engine fully passes about a
  third of cases (9/30 on the round-9 validation set, 10/25 on the round-8 blind set); it prefers *not agreed / needs clarification* over a wrong
  sale, so the owner's confirmation is essential, not decorative.
- **Speech recognition is the browser's.** The *Speak* button uses the browser's built-in speech service (Chrome and
  Edge send audio to their provider; Kaira receives only text). Kaira's own server-side live listening is English-only
  locally (Whisper tiny.en) or needs a Sarvam key, which this demo does not use. There is no Wispr Flow API
  integration: Wispr Flow works as system-wide dictation into the text box.
- **Replies are in English.** Questions in Telugu and Hindi are understood; answers are English text.
- **No voice replies by design.** Kaira never speaks at the counter (a customer would hear it and the microphone would
  pick it up).
- **Synthetic data only**, one demo shop. No payments, POS or accounting integrations.
- **Not production-ready.** Single-instance rate limiting, demo-grade speaker matching, no hosted deployment yet.

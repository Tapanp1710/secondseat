# Sunday: engineering decisions

| # | Decision | Why |
|---|---|---|
| 1 | Build Sunday inside the SecondSeat repo on `hackathon/sunday-autonomous-build` | No Sunday code existed anywhere; SecondSeat already has auth, a hardened DB layer, RLS, and a tested live-audio pipeline. |
| 2 | New schema `sd`, `business_id` on every row, membership checked on the server for every route | Real tenant isolation without touching SecondSeat's single-tenant `ss` schema. Non-members get 404 (no probing). |
| 3 | Separate Next.js app `apps/sunday` (port 3200) | SecondSeat's app and its 39 browser tests stay untouched; clean file ownership for parallel work. |
| 4 | Money in integer paise, quantities in integer milli-units | No floating-point arithmetic anywhere money or stock is decided. |
| 5 | Every negotiation outcome becomes a **pending decision**; only an explicit human confirm executes it | "An agreed price is not a sale." Stock and revenue change only on confirm. |
| 6 | Confirm = one transaction: lock decision, lock product, conditional stock decrement, order + line + ledger + status + event | Atomic; oversell impossible (also a DB CHECK); a concurrent double-confirm yields exactly one sale (tested with 4 threads). |
| 7 | Idempotency keys stored on append-only decision events (unique per business) and on orders | Replays return the original outcome; a second confirm with a new key is 409. |
| 8 | `expected_version` on confirm/edit; conversation changes bump the version | Nobody can approve terms different from what they saw. |
| 9 | Deterministic extractor, re-run over the whole conversation per utterance, with stable keys | Predictable, testable, no LLM key needed; the LLM is never an authority anyway. |
| 10 | Transcribe every speech segment (customer and shopkeeper), but never stream silence | The customer's words carry the product, quantity and offers. A client-side VAD gate with 1.5 s pre-roll and 1 s hangover sends speech only. |
| 11 | Speaker roles: match → shopkeeper, clearly different (< 0.30) → customer, otherwise unknown | Measured: a confident wrong "customer" label happened at the verifier's default threshold. Unknown is honest; unknown speakers never make anything executable or issue spoken commands. |
| 12 | Spoken "not now" defers only when said by a confidently identified shopkeeper, and only for the latest turn | A customer or an unclear voice can't change the queue. |
| 13 | Reuse SecondSeat's live stream manager and STT providers; add a Sarvam provider behind env vars | One pipeline; keys stay server-side; fail closed when no provider is configured. |
| 14 | Meeting outputs are derived and regenerated; the transcript is the source of truth | Re-analysis never duplicates; provenance via utterance ids. |
| 15 | Voice profiles store derived features only, never audio; no `bytea` columns in `sd` | Privacy; tested. |

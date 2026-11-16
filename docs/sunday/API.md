# Sunday API contract (v0, hackathon)

All routes are under `/api/sunday`, same FastAPI process and same session cookie as SecondSeat (`POST /api/auth/login`,
`GET /api/auth/me`, `POST /api/auth/logout`). The browser reaches them through the same-origin `/api` rewrite.
Errors: `{"error": {"code", "message"}}`. Ids are integers except conversation and stream ids (UUID strings). Money is integer **paise** (`*_paise`); quantities are integer **milli-units**
(`qty_milli`: 1 kg = 1000, 1 piece = 1000). `{biz}` is a business id: `kirana` or `wovenwhale`.
Business isolation is enforced on the server: a caller who is not a member of `{biz}` gets 404 for everything under it.

## Businesses
- `GET /api/sunday/businesses` → `{items: [{id, name, kind: "kirana"|"fashion", role: "owner"|"staff", tagline}]}`

## Workspace
- `GET /b/{biz}/summary` → `{revenue_today_paise, revenue_7d_paise, orders_today, pending_decisions, low_stock: [Product],
   top_products: [{product_id, name, qty_milli, revenue_paise}], revenue_by_day: [{day, revenue_paise}], demo_data: true}`
- `GET /b/{biz}/categories` → `{items: [{name, count}]}`
- `GET /b/{biz}/products?q=&category=` → `{items: [Product]}`
- `GET /b/{biz}/products/{id}` → `Product`
- `PATCH /b/{biz}/products/{id}` `{price_paise?, low_stock_milli?, active?}` (owner) → `Product`
- `POST /b/{biz}/products/{id}/restock` `{qty_milli, idempotency_key}` (owner) → `Product`
- `Product = {id, sku, name, category, unit: "kg"|"g"|"l"|"ml"|"piece"|"pack", price_paise, stock_milli, low_stock_milli,
   low_stock: bool, aliases: [str], description, image_hint}` (price is per 1 unit, e.g. per kg)
- `POST /b/{biz}/orders` `{items: [{product_id, qty_milli}], idempotency_key, customer_name?}` → `Order` (storefront checkout;
   prices come from the server; stock is checked and decremented atomically; replaying the key returns the same order)
- `GET /b/{biz}/orders` → `{items: [Order]}`; `Order = {id, channel: "storefront"|"counter", status, total_paise, created_at,
   customer_name, items: [{product_id, name, qty_milli, unit, unit_price_paise, line_paise}], decision_id}`
- `GET /b/{biz}/inventory/movements` → `{items: [{id, product_id, name, delta_milli, reason, ref, actor, at}]}`

- `GET /b/{biz}/insights?window_days=14` → `{window_days, label, demo_data, basis: {orders, days_with_sales, revenue_paise, first_at,
   last_at}, headline: [str], best_sellers, slow_movers, low_stock, reorder: [{product_id, name, unit, stock_milli, daily_rate_milli,
   suggested_qty_milli, days_of_cover, reason}], inventory_trend: [{day, sold_milli, restocked_milli}], channels, decisions, rules}`.
   Computed from persisted orders and the stock ledger; `label` says "illustrative" for demo data or short history.

## Counter conversations (Kirana ambient intelligence)
- `POST /b/{biz}/conversations` `{kind: "counter"|"meeting", title?, consent: true}` → `Conversation`
- `GET /b/{biz}/conversations?kind=` → `{items: [Conversation]}`
- `GET /b/{biz}/conversations/{cid}` → `Conversation & {utterances: [Utterance], transactions: [Txn], decisions: [Decision]}`
- `POST /b/{biz}/conversations/{cid}/utterances` `{text, speaker_role: "shopkeeper"|"customer"|"unknown"|"participant", client_key,
   speaker_confidence?, speaker_label?, origin?: "typed"|"demo_script"}` → `{utterance, duplicate, transactions: [Txn], decisions: [Decision],
   conversation_state, commands, unresolved: [{utterance_id, reason, text}]}` (unresolved = mentions Sunday could not tie to a
   product, e.g. "woh wala"; never turned into a transaction) (typed / scripted input;
   the live audio path calls the same pipeline)
- `POST /b/{biz}/conversations/{cid}/end` → `Conversation` (closes open negotiations into pending decisions)
- `POST /b/{biz}/conversations/{cid}/redact` `{reason (1-300 chars), idempotency_key, confirm: true}` → `{conversation_id,
   redacted: true, redacted_at, redacted_by, reason, counts: {utterances, stt, decisions_rejected, decisions_redacted,
   decision_events, transactions, meeting_outputs, memories_outdated, memory_events, notifications, actions, action_events,
   ended_now}, marker, replayed}`. **Owner only** (staff 403; another business's id 404). Consent withdrawn: in one
   transaction, stops live capture and ends the conversation if active (no re-analysis), rejects its open decisions with
   reason "consent withdrawn" (no sale), replaces every utterance's text and every copy of it (decision evidence quotes,
   quoting uncertainty / note / event lines, meeting output text, memories whose only source it is → outdated, notification
   and operation labels) with `"[removed at the owner's request: consent withdrawn]"`, and writes an audit row (who, when,
   reason, counts; no text). Orders, stock, revenue and confirmed decisions are unchanged. Idempotent: any later request
   returns the first result with `replayed: true`; a key already used for another conversation → 409 `key_reused`.
   `confirm` missing/false → 422 `confirmation_required`. Afterwards `analyse` → 409 `redacted`; `Conversation.redacted_at`
   is set. Cannot be undone.
- `Conversation = {id, kind, title, status: "active"|"ended", state: "IDLE"|"CUSTOMER_SPEAKING"|"SHOPKEEPER_DETECTED"|
   "CONVERSATION_ACTIVE"|"CONVERSATION_ENDED"|"UNCERTAIN", started_at, ended_at, source, redacted_at}`
- `Utterance = {id, speaker_role, speaker_label, speaker_confidence, text, start_ms, end_ms, transcript_origin:
   "live_stt"|"sarvam"|"dev_fixture"|"typed"|"upload"|"demo_script", created_at}`
- `Txn = {id, state: "PENDING"|"NEGOTIATING"|"AGREED"|"COMPLETED"|"REJECTED"|"CANCELLED", product_id, product_name, qty_milli,
   unit, offers: [{by: "customer"|"shopkeeper", price_paise, basis: "per_unit"|"total", utterance_id}], agreed_price_paise,
   price_basis, confidence, uncertainty: [str], evidence: [utterance_id]}`

## Live audio for a conversation
Reuses the SecondSeat live pipeline (16 kHz mono PCM16, 500 ms chunks):
- `POST /b/{biz}/conversations/{cid}/live` `{consent: true}` → `{stream_id, provider: {provider, kind, ready}}`
- `POST /b/{biz}/conversations/{cid}/live/{sid}/chunks?seq=&offset_ms=&after=` (octet-stream) → `{ack, expected_seq, state, events}`
- `GET /b/{biz}/conversations/{cid}/live/{sid}/events?after=&wait_ms=` → `{events, state, ...}`
- `POST /b/{biz}/conversations/{cid}/live/{sid}/stop`
- Events: `partial`, `final` (`{text, speaker_role, speaker_confidence, utterance_id}`), `transaction`, `decision`, `state`, `error`.

## Shopkeeper voice (speaker identification, demo-grade)
- `GET /b/{biz}/speaker` → `{enrolled: bool, samples, updated_at, method, thresholds}`
- `POST /b/{biz}/speaker/enrol` octet-stream PCM16 ≥ 3 s → profile (owner only; stores derived features, never audio)
- `POST /b/{biz}/speaker/verify` octet-stream PCM16 → `{score, decision: "match"|"uncertain"|"no_match", method}`

## Pending decisions
- `GET /b/{biz}/decisions?status=pending|deferred|needs_clarification|confirmed|rejected|stale|all` → `{items: [Decision]}`
- `Decision = {id, kind: "record_sale", status, version, proposal: {product_id, product_name, qty_milli, unit, unit_price_paise,
   total_paise}, confidence, uncertainty: [str], question, evidence: [{utterance_id, speaker_role, text, start_ms}],
   conversation_id, created_at, decided_by, decided_at, note, applied_order_id, history: [DecisionEvent]}`
- `POST /b/{biz}/decisions/{id}/confirm` `{idempotency_key, expected_version}` → `{decision, order}`; executes atomically
   (stock check + decrement, revenue via an order). Replaying the same key returns the same result; a second confirm with a
   new key → 409. Insufficient stock or a changed price → 409 and the decision becomes `stale`.
- Confirm may also carry `expected_product_id`, `expected_qty_milli`, `expected_unit_price_paise`, `expected_total_paise`
   (the exact terms the person saw); any mismatch → 409 `terms_mismatch` and nothing changes. A decision whose product's
   list price changed since it was proposed, or that is older than 48 h, becomes `stale` (`stale_reason` shown) instead of
   executing. A human edit is never overwritten by later speech; the conversation's different suggestion is added to
   `uncertainty` instead. Bundle prices ("1 kg potatoes and 2 kg onions for 150") become one decision per product with a
   proportional split that sums exactly to the bundle price, flagged in `uncertainty`.
- `POST /b/{biz}/decisions/{id}/reject` `{idempotency_key, reason?}` → `{decision}` (no stock or revenue change)
- `POST /b/{biz}/decisions/{id}/defer` `{idempotency_key}` → `{decision}` ("Not now")
- `POST /b/{biz}/decisions/{id}/clarify` `{idempotency_key, note}` → `{decision}` (status `needs_clarification`)
- `POST /b/{biz}/decisions/{id}/edit` `{idempotency_key, expected_version, product_id?, qty_milli?, unit_price_paise?}` →
   `{decision}` (new version, still pending; must be confirmed separately)

## Meetings (WovenWhale)
- Meetings are conversations with `kind: "meeting"`; utterances come from live audio, an uploaded WAV, or typed lines.
- `POST /b/{biz}/conversations/{cid}/upload` octet-stream WAV (16-bit PCM, 8–48 kHz, ≤ 5 min, ≤ 25 MB; the same file again adds nothing) → `{utterances}`
- `POST /b/{biz}/conversations/{cid}/analyse` → `MeetingInsights`
- `GET /b/{biz}/conversations/{cid}/insights` → `MeetingInsights = {summary: [str], decisions: [{text, utterance_id, speaker}],
   action_items: [{text, owner, due, utterance_id, status}], open_questions: [{text, utterance_id}], method}`
- Also `proposals: [{text, utterance_id, speaker}]` (suggested, not agreed) and `withdrawn_decisions: [{text, utterance_id, speaker,
   withdrawn_by_utterance_id}]` (decided, then withdrawn in the same meeting). Neither is ever a decision, a memory or an Ask
   answer. A decision agreed by someone else ("I agree, let's do it") carries `ratified_by_utterance_id` (migration 0031).
- Insights also return `summary_items` (text, speaker, utterance_id), `related` on decisions and action items (earlier meetings of
   the same business sharing the topic), `owner_evidence` on action items (`speaker` | `addressed` | `named`; no owner without
   evidence, never for "Unknown speaker"), `method` (`rule-based-v2` or `llm:<model>` for the summary only) and
   `decisions_method` (always rule-based). Deadlines are resolved from the meeting's date.
- `GET /b/{biz}/actions/open` → `{items: [{id, text, owner, owner_evidence, due, overdue, days_overdue, source: {conversation_id,
   title, utterance_id, speaker, meeting_at}}]}`
- `GET /b/{biz}/memory?q=` (ranked; items carry `score`, `speaker`, `utterance_id`, `due`) → `{items: [{conversation_id, title, kind: "utterance"|"decision"|"action_item"|"summary", text, at}]}`

## Final build additions (all under `/api/sunday`; membership-checked; a foreign id is 404)
Shapes and rules are documented next to each engine; this list is the contract index.

| Route | Who | Doc |
|---|---|---|
| `PATCH /b/{biz}/products/{pid}` gains optional `reason` (≤ 300 chars; written to the price/availability audit) | owner | FINAL_SECURITY_REVIEW.md |
| `GET /b/{biz}/products/{pid}/history` → price / low-stock / active changes (who, when, old → new, reason) | owner | FINAL_SECURITY_REVIEW.md |
| `GET /b/{biz}/memories?q=&kind=&status=&limit=`, `POST /b/{biz}/memories`, `POST /b/{biz}/memories/{mid}/verify`, `.../outdated`, `POST /b/{biz}/memories/extract` | member; verify/outdated/extract owner | MEMORY_ENGINE.md |
| `GET /b/{biz}/analytics?days=7\|14\|30` | member | INTELLIGENCE_AND_REASONING.md |
| `POST /b/{biz}/ask {question}` → `{answer, intent, figures, evidence, memories, uncertainty, method, data_label}` | member | INTELLIGENCE_AND_REASONING.md |
| `GET /intel/llm` (provider status, counters; no secrets) | signed in | INTELLIGENCE_AND_REASONING.md |
| `GET/POST /b/{biz}/operations`, `GET /b/{biz}/operations/{aid}`, `POST .../{aid}/approve\|reject\|cancel` | member reads; owner writes | OPERATIONS_ENGINE.md |
| `GET /b/{biz}/reports?kind=daily`, `GET /b/{biz}/reports/{rid}`, `GET /b/{biz}/purchase-orders` | member | OPERATIONS_ENGINE.md |
| `GET /b/{biz}/notifications?unread=1`, `POST /b/{biz}/notifications/{nid}/read`, `POST /b/{biz}/notifications/read-all` | member | OPERATIONS_ENGINE.md |
| `GET/POST /b/{biz}/alert-settings` | member reads; owner writes | OPERATIONS_ENGINE.md |
| `GET /health/worker` (queue counts, heartbeat age; no business data) | public, rate-limited | OPERATIONS_ENGINE.md |
| `POST /internal/scheduled` (header `X-Sunday-Cron-Token`; 404 when no token is configured) | scheduler | OPERATIONS_ENGINE.md |
| `GET /live/provider/health` (no secrets; `verified_live` is false until a real call succeeds) | signed in | SARVAM.md, VOICE_PIPELINE.md |
| `GET /b/{biz}/live/usage` (requests, audio ms, failures) | owner | VOICE_PIPELINE.md |
| Upload: silent/empty audio → 422 `no_speech` (nothing billed); live events carry `language_probability`; diarised meeting uploads label speakers "Speaker 1/2…" | member | VOICE_PIPELINE.md |
| Live start: 503 `business_capacity` when the business already has `SUNDAY_LIVE_MAX_STREAMS_PER_BUSINESS` streams | member | FINAL_SECURITY_REVIEW.md |

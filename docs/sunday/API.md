# Kaira API contract (v0, hackathon)

> Sunday was renamed Kaira on 2026-11-18 ("Kaira — Your AI Business Companion"). Only the product name changed: code identifiers such as `apps/sunday`, `/api/sunday`, `SUNDAY_*` and `docs/sunday/` keep their names (docs/sunday/KAIRA_RENAME.md).

All routes are under `/api/sunday`, same FastAPI process and same session cookie as SecondSeat (`POST /api/auth/login`,
`GET /api/auth/me`, `POST /api/auth/logout`). The browser reaches them through the same-origin `/api` rewrite.
Errors: `{"error": {"code", "message"}}`. Ids are integers except conversation and stream ids (UUID strings). Money is integer **paise** (`*_paise`); quantities are integer **milli-units**
(`qty_milli`: 1 kg = 1000, 1 piece = 1000). `{biz}` is a business id: `kirana` or `wovenwhale`.
Business isolation is enforced on the server: a caller who is not a member of `{biz}` gets 404 for everything under it.

### Cross-cutting rules (every route, `apps/api/secondseat/main.py`, `request_safety.py`, `auth.py`)
- **Sign-out revokes the session.** `POST /api/auth/logout` records the session token's id (`jti`) in
  `ss.revoked_sessions` (migration 0036) and clears the cookie; any copy of that token is refused afterwards with 401
  `unauthenticated` ("Your session has ended"), even before it expires. Idempotent; `{ok: true}`.
- **Sign-in throttle.** `POST /api/auth/login`: `LOGIN_RATE_LIMIT_PER_MINUTE` per client address and, independently,
  `LOGIN_ACCOUNT_FAILURES_PER_MINUTE` failed attempts per account (any address) → 429 `rate_limited`.
- **Cross-site requests.** A POST/PUT/PATCH/DELETE whose `Sec-Fetch-Site` header is `cross-site` is refused before routing:
  403 `{"error": {"code": "cross_site_request", "message": "Cross-site requests are not accepted."}}` (login and logout
  included). Same-origin calls through the `/api` rewrite and scripts without the header (the cron) are unaffected.
- **Request size (owner decision 4).** Ordinary JSON routes accept at most `MAX_REQUEST_BYTES` (default 1 MiB = 1 048 576
  bytes). Over it: 413 `{"error": {"code": "request_too_large", "message": "The request body is larger than <N> bytes."}}`,
  sent before any handler runs (also for chunked bodies); the body is never truncated. Routes with their own limits keep
  them, under a higher transport cap: meeting/counter upload 25 MiB (route answer 413 `too_large`, transport cap 32 MiB),
  speaker enrol/verify 64000 × 30 bytes (4 MiB cap), live audio chunks 64 000 bytes (1 MiB cap), SecondSeat's Google Meet
  transcript import 5 MiB. Per-field limits (e.g. utterance text ≤ 4000 chars, reason ≤ 300) still apply (422). The
  reverse proxy in front of the API must allow at least 32 MiB on the upload route (FINAL_DEPLOYMENT_GUIDE.md).
- **Invalid values.** A value the database driver refuses (e.g. a NUL character in a path, query or body string) → 422
  `invalid_request`, never a 500; validation errors are 422 `invalid_request` with `details: [{loc, msg}]` (≤ 5).
- Every response carries `x-request-id`, `x-content-type-options: nosniff`, `x-frame-options: DENY`, `cache-control:
  no-store` and (outside the development-only docs) `content-security-policy: default-src 'none'; …`.

## Businesses
- `GET /api/sunday/businesses` → `{items: [{id, name, kind: "kirana"|"fashion", role: "owner"|"staff", tagline}]}`

## Workspace
- `GET /b/{biz}/summary` → `{revenue_today_paise, revenue_7d_paise, orders_today, pending_decisions, low_stock: [Product],
   top_products: [{product_id, name, qty_milli, revenue_paise}], revenue_by_day: [{day, revenue_paise}], demo_data: true}`
- `GET /b/{biz}/categories` → `{items: [{name, count}]}`
- `GET /b/{biz}/products?q=&category=` → `{items: [Product]}`
- `GET /b/{biz}/products/{id}` → `Product & ReorderRule`
- `PATCH /b/{biz}/products/{id}` `{price_paise? (1–10 000 000), low_stock_milli? (0–10^10), active?, reason? (≤ 300),
   reorder_cover_days? (int 1–90), reorder_level_multiplier? (decimal 1.0–10.0, one decimal place), pack_size_milli? (int
   1–10^10)}` (owner; staff → 403 `forbidden`) → `Product & ReorderRule`. The three reorder fields are per-product
   overrides of the reorder rule (owner decision 3, OPERATIONS_ENGINE.md "Reorder calculation"); sending one as `null`
   clears it (back to the business value), omitting it leaves it unchanged. Out of range, more than one decimal, or a
   `pack_size_milli` that is not a whole number of units for a `piece`/`pack` product → 422 `invalid_request` (the database
   check constraints of migration 0033 enforce the same ranges). Reorder overrides and the price/availability change are
   written in one transaction; only price, low-stock level and `active` are recorded in the price/availability audit.
- `ReorderRule = {reorder_cover_days|null, reorder_level_multiplier|null, pack_size_milli|null, reorder_rule_in_effect:
   {cover_days, level_multiplier, pack_size_milli, source: "product"|"business"}}` (in effect: product value, else the
   business's `alert-settings` value, else 14 days / 2.0)
- `POST /b/{biz}/products/{id}/restock` `{qty_milli, idempotency_key}` (owner) → `Product`
- `Product = {id, sku, name, category, unit: "kg"|"g"|"l"|"ml"|"piece"|"pack", price_paise, stock_milli, low_stock_milli,
   low_stock: bool, aliases: [str], description, image_hint}` (price is per 1 unit, e.g. per kg)
- `POST /b/{biz}/orders` `{items: [{product_id, qty_milli}], idempotency_key, customer_name?}` → `Order` (storefront checkout;
   prices come from the server; stock is checked and decremented atomically; replaying the key returns the same order)
- `GET /b/{biz}/orders` → `{items: [Order]}`; `Order = {id, channel: "storefront"|"counter", status, total_paise, created_at,
   customer_name, items: [{product_id, name, qty_milli, unit, unit_price_paise, line_paise}], decision_id}`
- `GET /b/{biz}/inventory/movements` → `{items: [{id, product_id, name, delta_milli, reason, ref, actor, at}]}`

- `GET /b/{biz}/insights?window_days=14` (7–90) → `{window_days, label, demo_data, data_label, basis: {orders, days_with_sales,
   revenue_paise, first_at, last_at}, headline: [str], best_sellers, slow_movers, low_stock: [… & {suggested_qty_milli,
   reorder: ReorderExplanation}], reorder: [{product_id, name, unit, stock_milli, daily_rate_milli, suggested_qty_milli,
   days_of_cover, evidence, reorder: ReorderExplanation, reason}], inventory_trend: [{day, sold_milli, restocked_milli}],
   channels, decisions, rules: {reorder: str, …}}`. Computed from persisted orders and the stock ledger; `label` says
   "illustrative" for demo data or short history. `reason` ends with the explanation of the quantity.
- `ReorderExplanation` (one shared calculation, `analytics.reorder_calc`, used by Insights, `/analytics`, Ask and
   purchase-order proposals) = `{daily_rate_milli, window_days, history_days, first_record, sold_milli, basis:
   "sales_full_window"|"sales_short_history"|"no_sales_history", cover_days, demand_milli, low_stock_milli, level_multiplier,
   level_target_milli, target_milli, stock_milli, reserved_milli, usable_stock_milli, incoming_milli, draft_po_milli,
   draft_po_count, need_milli, pack_size_milli, rounding: "pack"|"whole_unit"|"exact", unit, suggested_qty_milli, notes: [str],
   explanation, rule}`. Rule and worked examples: OPERATIONS_ENGINE.md "Reorder calculation".

## Counter conversations (Kirana ambient intelligence)
- `POST /b/{biz}/conversations` `{kind: "counter"|"meeting", title?, consent: true}` → `Conversation`
- `GET /b/{biz}/conversations?kind=` → `{items: [Conversation]}`
- `GET /b/{biz}/conversations/{cid}` → `Conversation & {utterances: [Utterance], transactions: [Txn], decisions: [Decision]}`
- `POST /b/{biz}/conversations/{cid}/utterances` `{text, speaker_role: "shopkeeper"|"customer"|"unknown"|"participant", client_key,
   speaker_confidence?, speaker_label?, origin?: "typed"|"demo_script"}` → `{utterance, duplicate, transactions: [Txn], decisions: [Decision],
   conversation_state, commands, unresolved: [{utterance_id, reason, text}]}` (unresolved = mentions Kaira could not tie to a
   product, e.g. "woh wala"; never turned into a transaction; also a price correction or revision that names no product
   while several products are under discussion, a withdrawal ("rehne do") with several agreed products, and a price
   revision heard after the sale was already recorded: `{utterance_id, price_paise, text, reason: "price revised after the
   sale was recorded; nothing was changed"}`) (typed / scripted input; the live audio path calls the same pipeline)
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
   "live_stt"|"sarvam"|"dev_fixture"|"typed"|"upload"|"demo_script", stt_confidence, created_at}`
- `Txn = {id, key, state: "PENDING"|"NEGOTIATING"|"AGREED"|"COMPLETED"|"REJECTED"|"CANCELLED", product_id, product_name, qty_milli,
   unit, offers: [{by: "customer"|"shopkeeper", price_paise, basis: "per_unit"|"total", utterance_id}], agreed_price_paise,
   agreed_total_paise, confidence, uncertainty: [str], evidence: [utterance_id], updated_at}`. A revision after an agreement
   moves the Txn back to NEGOTIATING (agreed price cleared) until the customer accepts the new price; a COMPLETED Txn's
   terms never change again (a later revision only adds a clarification to its confirmed decision).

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
Code: `apps/api/secondseat/sunday/decisions.py`. Any member (owner or staff) may act on a decision; nothing executes without
an explicit `confirm`.
- `GET /b/{biz}/decisions?status=open|pending|deferred|needs_clarification|confirmed|rejected|stale|all` (default `open` =
   pending, deferred and needs_clarification; at most 200, open first) → `{items: [Decision]}`; `GET /b/{biz}/decisions/{id}`
   → `Decision`.
- `Decision = {id, kind: "record_sale", status: "pending"|"deferred"|"needs_clarification"|"confirmed"|"rejected"|"stale",
   version, agreement: "agreed"|"not_agreed"|"revised_unaccepted", requires_explicit_terms: bool, proposal: {product_id,
   product_name, qty_milli, unit, unit_price_paise, total_paise}, confidence, uncertainty: [str], question, evidence:
   [{utterance_id, speaker_role, text, start_ms}], conversation_id, transaction_id, created_at, decided_by, decided_at, note,
   stale_reason, applied_order_id, history: [DecisionEvent], price_history: [PriceChange], clarifications: [Clarification]}`
   - `agreement` (migration 0032; owner decisions 1 and 2): `agreed` = the customer accepted exactly these terms in the
     conversation; `not_agreed` = a price was quoted (or agreed, then withdrawn) but never accepted; `revised_unaccepted` =
     the price was revised after an earlier agreement and the customer has not accepted the new price. When it is not
     `agreed`, `uncertainty[0]` starts with "Not agreed:" (the label shown first) and `requires_explicit_terms` is true.
   - `stale_reason`: the reason of a `stale` decision, or "older than 48 hours" for an open one past its window; else null.
- `DecisionEvent = {action, detail, at, actor}` (`actor` = display name, null for Kaira itself; `detail` is an object or
   null). There is no `kind` or `type` field. `action` ∈ `created`, `updated_by_conversation` (the conversation changed the
   terms or the agreement; `detail.withdrawn: true` when the customer withdrew), `deferred`, `clarification_requested`,
   `edited`, `confirmed`, `rejected`, `stale`, `superseded`, `price_revised`, `revision_accepted`,
   `revised_after_completion`. Terms changes carry `detail.from` / `detail.to` = `{product_id, qty_milli, unit_price_paise,
   total_paise, version, agreement}` (`edited`: without `agreement`); `confirmed` carries `{order_id, version, product_id,
   qty_milli, unit_price_paise, total_paise, list_price_paise, agreement}`.
- `PriceChange = {action: "price_revised"|"revision_accepted", at, from_price_paise, from_basis, from_utterance_id,
   to_price_paise, to_basis, utterance_id, by, accepted_utterance_id?}` (oldest first; the revising and accepting
   utterances are the evidence).
- `Clarification = {at, utterance_id, text, recorded_unit_price_paise, recorded_total_paise, heard_price_paise, heard_basis,
   by, note}`: a price revision heard after the sale was confirmed. Recorded once per revising utterance; the order, stock,
   revenue and the decision's terms and version are never changed; the owner settles it with the customer.

### Lifecycle (owner decisions 1 and 2)
- A quoted price that was never accepted when the conversation ends → a `pending` decision with `agreement: not_agreed`
  holding the last quoted price and the transcript evidence. Nothing is created while the conversation is live, and no
  stock, revenue or order changes until a confirm with the explicit terms.
- A price revised after an agreement ("Wait, 40 now") reopens the SAME decision (never a second one): version + 1, status
  `needs_clarification`, `agreement: revised_unaccepted`, proposal = the new price, a `price_revised` event with the old
  and new price and the evidence utterance ids. Every earlier approval is invalid (old version → 409 `version_mismatch`;
  old terms → 409 `terms_mismatch`). When the customer explicitly accepts the new price the decision becomes `pending` and
  `agreed` again (version + 1, `revision_accepted` with `accepted_utterance_id`); the shopkeeper must still confirm.
  Acceptance by an unidentified speaker does not count.
- The customer withdraws after agreeing ("rehne do", "vaddu", "leave it"): the open decision becomes
  `needs_clarification` with `agreement: not_agreed` (version + 1, label "Not agreed: the customer withdrew after
  agreeing; …"); it is never rejected or executed automatically.
- A revision after the sale was confirmed: a `revised_after_completion` event (see `Clarification`); nothing re-executed.
- An owner `edit` keeps `agreement`: an edited `not_agreed` decision still needs the explicit terms to confirm, and editing
  a `revised_unaccepted` one does not make it confirmable.

### Actions
- `POST /b/{biz}/decisions/{id}/confirm` `{idempotency_key, expected_version (≥ 1), expected_product_id?,
   expected_qty_milli?, expected_unit_price_paise?, expected_total_paise?}` → `{decision, order, replayed}`. Executes
   atomically (stock check + decrement, revenue via an order). The `expected_*` values are the exact terms the person saw:
   optional for an `agreed` decision, all four REQUIRED for a `not_agreed` one. Checks, in order:
   1. the same idempotency key as an earlier confirm of this decision → the original result with `replayed: true` (a key
      used for another decision or action → 409 `key_reused`; a key whose confirm found the decision stale → 409 `stale`);
   2. decision already confirmed → 409 `already_applied`; not open (rejected / stale) → 409 `not_open`;
   3. `expected_version` ≠ the current version → 409 `version_mismatch`;
   4. any `expected_*` value ≠ the decision's term → 409 `terms_mismatch`;
   5. `agreement = revised_unaccepted` → 409 `revision_not_accepted`, even with the exact new terms (the customer must
      accept the revised price first; if the acceptance happened but was not captured, reject the card and record the sale
      manually);
   6. `agreement = not_agreed` and any of the four `expected_*` missing → 422 `terms_required`;
   7. older than 48 h, product inactive, the product's list price changed since the terms were proposed, or not enough
      stock → the decision becomes `stale` (reason in `stale_reason`, a `stale` event) and 409 `stale`;
   8. total inconsistent with quantity × price → 409 `invalid_total`.
   Every refusal changes nothing, except 7, which only marks the decision stale. Concurrent confirms execute once.
- A human edit is never overwritten by later speech; the conversation's different suggestion is added to `uncertainty`
   instead (a customer's later price revision still reopens the decision). Bundle prices ("1 kg potatoes and 2 kg onions
   for 150") become one decision per product with a proportional split that sums exactly to the bundle price, flagged in
   `uncertainty`.
- `POST /b/{biz}/decisions/{id}/reject` `{idempotency_key, reason? (≤ 300)}` → `{decision, order: null, replayed}` (no
   stock or revenue change)
- `POST /b/{biz}/decisions/{id}/defer` `{idempotency_key}` → same shape ("Not now")
- `POST /b/{biz}/decisions/{id}/clarify` `{idempotency_key, note (1–500)}` → same shape (status `needs_clarification`)
- `POST /b/{biz}/decisions/{id}/edit` `{idempotency_key, expected_version, product_id?, qty_milli? (1–1 000 000),
   unit_price_paise? (1–10 000 000)}` → same shape (new version, status `pending`; must be confirmed separately; a
   decision past 48 h becomes `stale` instead, 409 `stale`). Exception: a decision whose price was revised after an
   agreement and not yet accepted by the customer (`agreement = "revised_unaccepted"`) stays `needs_clarification`
   after an edit; it becomes `pending`, with the owner's terms kept, only when the customer accepts in the conversation.
- A proposal whose unit price is more than 3× or under ⅓ of the list price gets the note "unit price … is far from the
   list price …: check the quantity and unit" and a confidence of at most 0.5 (usually a misheard quantity or unit).
- Meetings whose words were removed (`redacted_at` set) are left out of `GET /actions/open`, meeting search
   (`GET /memory`) and Ask's meeting answers.
- Idempotency keys: 8–80 characters of `[A-Za-z0-9_.:-]`, unique per business across all decision actions.

## Meetings (WovenWhale)
- Meetings are conversations with `kind: "meeting"`; utterances come from live audio, an uploaded WAV, or typed lines.
- `POST /b/{biz}/conversations/{cid}/upload` octet-stream WAV (16-bit PCM, 8–48 kHz, ≤ 5 min, ≤ 25 MB; the same file again adds nothing) → `{utterances}`
- `POST /b/{biz}/conversations/{cid}/analyse` (20/min per user) → `MeetingInsights`. A redacted conversation → 409 `redacted`.
- `GET /b/{biz}/conversations/{cid}/insights` → `MeetingInsights`:
  ```
  { summary: [str], summary_items: [{text, speaker, utterance_id}], topics: [str], analysed: bool,
    decisions:           [{text, speaker, utterance_id, status: "accepted", current: true, ratified_by_utterance_id,
                           supersedes: LineRef|null, evidence: [Evidence], related,
                           condition_met: {condition, condition_evidence: LineRef|null, confirmed_by: LineRef|null}|null}],
    conditional_decisions: [{text, speaker, utterance_id, status: "conditional"|"accepted"|"condition_failed"|"withdrawn"|
                           "needs_clarification", condition (verbatim), consequence|null, alternative|null, current: false,
                           evidence: [Evidence], ratified_by_utterance_id, condition_evidence: LineRef|null,
                           resolved_by: LineRef|null, by_later_meeting: bool, clarification|null, blocked_actions: [utterance_id]}],
    condition_resolutions: [{text, speaker, utterance_id, status, settles: LineRef, condition_evidence: LineRef|null,
                           clarification|null}],
    withdrawn_decisions: [{text, speaker, utterance_id, status: "withdrawn"|"superseded", withdrawn_by_utterance_id,
                           superseded_by: LineRef|null, by_later_meeting: bool, evidence: [Evidence]}],
    disputed_decisions:  [{text, speaker, utterance_id, status: "needs_clarification", disputed_by_utterance_id, evidence}],
    proposals:           [{text, speaker, utterance_id, status: "proposed"|"rejected", rejected_by_utterance_id,
                           corrects_utterance_id, evidence}],
    withdrawals:         [{text, speaker, utterance_id, status: withdrawn|superseded|needs_clarification, withdraws: LineRef|null,
                          clarification, candidates: [LineRef]}],   # R7: a tie between earlier decisions withdraws nothing (DECISION_LIFECYCLE.md)
    decision_history:    [every decision / withdrawn / disputed / proposal item above + kind, in meeting order],
    action_items:        [{text, owner, owner_evidence, speaker, due, utterance_id, status: "open"|"blocked"|"cancelled",
                           cancelled_by_utterance_id, depends_on: (LineRef + {condition})|null, related}],
    open_questions:      [{text, speaker, utterance_id}],
    method, decisions_method: "rule-based-v2" }
  LineRef  = {utterance_id, conversation_id, meeting_title, meeting_at, same_meeting: bool, text, speaker|null}
  Evidence = {utterance_id, start_ms|null, at|null, speaker|null}
  ```
- Decision lifecycle (migration 0034, `sd.meeting_outputs.status`, `evidence_utterance_ids`, `supersedes_utterance_id`,
  `superseded_by_utterance_id`): only `decisions` (status `accepted`) are current. A decision withdrawn in the same meeting,
  or replaced by a later decision of the same meeting, is a `withdrawn_decision` (`withdrawn` / `superseded`). Agreed terms
  that someone else corrected without the correction being confirmed are a `disputed_decision` (`needs_clarification`).
  Suggestions are `proposals` (`proposed`; `rejected` when turned down; a correction awaiting confirmation carries
  `corrects_utterance_id`). Across meetings, a later decision supersedes an earlier meeting's current decision only when it
  states a change ("switching … instead of …") and shares at least two topic words with it; a later line that withdraws
  an earlier decision ("we're dropping the loyalty card") is stored as a `withdrawal` (kind `withdrawal`) and the earlier
  decision becomes `withdrawn`. The earlier meeting's row is updated, never deleted (`superseded_by` points at the later
  line, `by_later_meeting: true`); re-analysing the later meeting re-derives the links, and an earlier decision whose link
  disappeared is current again. A later decision that merely differs, without change wording, does not supersede anything:
  both stay current. Action items that served a decision withdrawn in the same meeting are `cancelled` and are not listed
  as open. Proposals, withdrawn, superseded and disputed decisions are never memory facts, overdue actions or Ask answers
  (Ask lists them only when the question asks what changed, labelled as history).
- Conditional decisions (migration 0038, owner-approved policy): "If the samples look good, we're going with Jaipur." is a
  `conditional_decision` (kind `conditional_decision`, `condition_text` verbatim), never a current decision, memory fact or
  overdue source. Detected in English ("if / unless / once / provided / as long as X, we ..."; "we'll ... if X" when that is
  the main clause), Hindi ("agar / jab X toh Y", romanised or Devanagari, "-enge" / "-te hain") and Telugu ("-te / -ithe /
  vasthe / unte / cheste ... cheddam / -stam", romanised or script). Hypotheticals ("what if", "suppose"), questions, vague
  conditions ("if needed") and a conditional suggestion nobody commits to ("..., we should / could ...") are not; one another
  identified speaker agrees to is a conditional decision with `ratified_by_utterance_id`. Lifecycle: `conditional` until a
  later line states the condition met AND someone commits to the consequence (`accepted`; the confirming line is a current
  decision carrying `condition_met`), the condition is stated not met (`condition_failed`), the proposal is withdrawn
  (`withdrawn`), or the evidence is ambiguous (`needs_clarification` with a `clarification`: met but no go-ahead, the
  consequence restated without the condition, a negated condition). Nothing is inferred: time passing, silence, "ok", good
  news about another subject or another supplier, a future ("should come Thursday") or another conditional settle nothing.
  A "then ..." restatement of the consequence after a question, forecast, hedge or unclear report about the condition is
  evidence of the conditional (`needs_clarification`), never a separate current decision; a numeric threshold ("if orders
  cross 2000") is met only by a number past it or its own predicate ("orders crossed"), never by "orders look good".
  Across meetings the same evidence rule as supersession applies (the deciding lines share at least two topic words with
  the conditional line), and in addition the line about the condition names the condition's own subject (two of its
  non-evaluative topic words, or all when fewer) and the go-ahead names the consequence's own words (likewise); the later
  meeting stores a `condition_resolution` row (`supersedes_utterance_id` = the conditional
  line) and the earlier row is updated (`resolved_by`, `condition_evidence`, `by_later_meeting: true`), re-derived on every
  analysis. When the meeting holding that `condition_resolution` is removed at the owner's request (redaction), its link is
  no longer evidence: the earlier conditional decision is `conditional` again and its tasks `blocked` again.
  Tasks that depend on a conditional decision (stated inside it, or right after it about its consequence) are
  `blocked` with `depends_on`; they are excluded from `GET /actions/open`, overdue counts, memory and Ask's open tasks, become
  `open` when it is accepted and `cancelled` when it fails or is withdrawn. Ask answers a conditional decision as
  "[conditional decision] Decided to go with Jaipur only IF the samples look good; ... not in force". Redaction masks
  `condition_text` with the other words.
- Also: a decision agreed by someone else ("I agree, let's do it") carries `ratified_by_utterance_id` (migration 0031);
  `related` on decisions and action items (earlier meetings of the same business sharing the topic); `owner_evidence` on
  action items (`speaker` | `addressed` | `named`; no owner without evidence, never for "Unknown speaker"); `method`
  (`rule-based-v2` or `llm:<model>` for the summary only); `decisions_method` (always rule-based). Deadlines are resolved
  from the meeting's date.
- `GET /b/{biz}/actions/open` → `{items: [{id, text, owner, owner_evidence, due, overdue, days_overdue, source: {conversation_id,
   title, utterance_id, speaker, meeting_at}}]}` (only `open` actions: cancelled ones and ones `blocked` by a conditional
   decision are excluded)
- `GET /b/{biz}/memory?q=` (ranked; items carry `score`, `speaker`, `utterance_id`, `due`) → `{items: [{conversation_id, title,
   kind: "utterance"|"decision"|"action_item"|"open_question"|"summary"|"conditional_decision", text, at, condition?,
   conditional_status?}]}` (current decisions only; cancelled and blocked actions excluded; an open or unclear conditional
   decision is listed as `conditional_decision` with its `condition`, never as a decision)

## Ask (`POST /b/{biz}/ask`, details in INTELLIGENCE_AND_REASONING.md)
`{question (1–500)}` → `{question, answer, intent, subject: {product_id, name}|null, figures, evidence, memories, uncertainty,
method, data_label, clarification, language, scope, scope_reason}`.
- `scope` ∈ `business`, `general`, `personal`, `other_business`, `other_entity`, `ambiguous`, `unsupported` (decided before
  any data access), `scope_reason` says why. Only `business` reads records; the others answer why not, with no figure or
  evidence; an `unsupported` request (send / change / book ...) is refused and never executed.
- `intent` ∈ `sales_change`, `unavailable_demand`, `reorder`, `negotiators`, `past_decisions`, `recurring_problems`,
  `attention_today`, `product_question`, `meeting_question`, `unknown`, `clarify`.
- `clarify`: Kaira did not guess. `clarification = {options: [{intent, label, question}] (2–3, in the asker's language
  family), reason: "tie"|"two topics joined"|"only a broad topic"|"low language confidence"}`; `figures`, `evidence` and
  `memories` are empty, `method` is `deterministic`, no data beyond the catalogue is read and no LLM is called. On every
  other intent `clarification` is null.
- `language = {script, language, confidence, reply_family: "en"|"hi-deva"|"hi-rom"|"te-tel"|"te-rom"}` (how the question
  was identified; clarifications are written in `reply_family`).
- A question about something outside the business (weather, cricket, school fees, …) is `unknown`, never routed to a
  business intent.

## Final build additions (all under `/api/sunday`; membership-checked; a foreign id is 404)
Shapes and rules are documented next to each engine; this list is the contract index.

| Route | Who | Doc |
|---|---|---|
| `PATCH /b/{biz}/products/{pid}` gains optional `reason` (≤ 300 chars; written to the price/availability audit) and the reorder overrides (see Workspace) | owner | FINAL_SECURITY_REVIEW.md, OPERATIONS_ENGINE.md |
| `GET /b/{biz}/products/{pid}/history` → price / low-stock / active changes (who, when, old → new, reason) | owner | FINAL_SECURITY_REVIEW.md |
| `GET /b/{biz}/memories?q=&kind=&status=&limit=`, `POST /b/{biz}/memories`, `POST /b/{biz}/memories/{mid}/verify`, `.../outdated`, `POST /b/{biz}/memories/extract` | member; verify/outdated/extract owner | MEMORY_ENGINE.md |
| `GET /b/{biz}/analytics?days=7\|14\|30` | member | INTELLIGENCE_AND_REASONING.md |
| `POST /b/{biz}/ask {question}` → see "Ask" above (`clarify` intent, `clarification`, `language`) | member | INTELLIGENCE_AND_REASONING.md |
| `GET /intel/llm` (provider status, counters; no secrets) | signed in | INTELLIGENCE_AND_REASONING.md |
| `GET/POST /b/{biz}/operations`, `GET /b/{biz}/operations/{aid}`, `POST .../{aid}/approve\|reject\|cancel` (approve re-checks the proposal against today's data: 409 `stale` and the proposal becomes `expired`) | member reads; owner writes | OPERATIONS_ENGINE.md |
| `GET /b/{biz}/reports?kind=daily`, `GET /b/{biz}/reports/{rid}`, `GET /b/{biz}/purchase-orders` | member | OPERATIONS_ENGINE.md |
| `GET /b/{biz}/notifications?unread=1`, `POST /b/{biz}/notifications/{nid}/read`, `POST /b/{biz}/notifications/read-all` | member | OPERATIONS_ENGINE.md |
| `GET/POST /b/{biz}/alert-settings` (also the business reorder rule: `reorder_cover_days` int 1–90, default 14; `reorder_level_multiplier` 1.0–10.0 with one decimal, default 2.0; omitted or null = unchanged; out of range → 422 `invalid_request`) | member reads; owner writes | OPERATIONS_ENGINE.md |
| `GET /health/worker` (queue counts, heartbeat age; no business data) | public, rate-limited | OPERATIONS_ENGINE.md |
| `POST /internal/scheduled` (header `X-Sunday-Cron-Token`; 404 when no token is configured) | scheduler | OPERATIONS_ENGINE.md |
| `GET /live/provider/health` (no secrets; `verified_live` is always false: the probe script, not this route, is the evidence of a live call) | signed in | SARVAM.md, VOICE_PIPELINE.md |
| `GET /b/{biz}/live/usage` (requests, audio ms, failures) | owner | VOICE_PIPELINE.md |
| Upload: silent/empty audio → 422 `no_speech` (nothing billed); live events carry `language_probability`; diarised meeting uploads label speakers "Speaker 1/2…" | member | VOICE_PIPELINE.md |
| Live start: 503 `business_capacity` when the business already has `SUNDAY_LIVE_MAX_STREAMS_PER_BUSINESS` streams | member | FINAL_SECURITY_REVIEW.md |

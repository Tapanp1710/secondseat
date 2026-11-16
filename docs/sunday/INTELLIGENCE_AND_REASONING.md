# Sunday — Business Intelligence, Reasoning and the LLM layer

Code: `apps/api/secondseat/sunday/analytics.py`, `reasoning.py`, `llm.py`, `insights.py`; routes in
`apps/api/secondseat/routers/sunday_intel.py`. Tests: `test_sunday_analytics.py`, `test_sunday_reasoning.py`, `test_sunday_llm.py`.

## Principles

* **Figures come from SQL.** Every number is computed in `analytics.py` / `reasoning.py` from `sd.*` rows, scoped to one
  business id that the route got from `core.member()` (caller's verified membership). Nothing in a request selects a business.
* **Integer money.** Paise and milli-units are summed and differenced as integers. Percentages are derived for display
  (one decimal, truncated toward zero before rounding); averages of money are integer division.
* **Evidence on every item.** Items carry `evidence: [{type, id, label}]` pointing at real rows. Types: `order`, `product`,
  `decision`, `conversation`, `counter_transaction`, `inventory_movement`, `meeting_output`, `utterance`. Tests verify that
  every evidence id exists and belongs to the business.
* **Rules are stated.** Each section/item has a `rule` string describing the arithmetic.
* **Data label.** `data_label` is `synthetic_demo` when `sd.businesses.demo_data` is true (the seed creates Kirana and
  WovenWhale with the column's default `true`), otherwise `live`. `/insights` also returns `data_label` now (additive).
* **Dates** are Asia/Kolkata calendar days. Current window = last `days` days including today; previous = the `days` before.
* **The LLM never computes, reads or writes data.** It may only rephrase text whose facts were already computed, and its
  reply is validated (see below); otherwise the deterministic text is returned.

## GET /api/sunday/b/{biz}/analytics?days=7|14|30

Auth: session cookie; member of `{biz}` (non-member/unknown business → identical 404). `days` other than 7/14/30 → 422.
Read-only. Response:

```
{ business_id, days, data_label, note,
  summary: { headline[], revenue_paise, orders, open_decisions, reorder_count, low_stock_count },
  sales_trend: { daily[{day, orders, revenue_paise}], this_week{revenue_paise, orders}, last_week{...}, change_paise,
                 change_pct|null, days_with_sales_this_week, drivers[{product_id, name, this_week_paise, last_week_paise,
                 change_paise, evidence}], evidence, rule },
  product_performance: { items[...], best_sellers[...], slow_moving[... stock_value_paise], total_revenue_paise, rule },
  stock_outs: { ledger_stock_outs[{product_id, name, at, evidence, rule}], currently_out_of_stock[...],
                unavailable_requests{ by_product[{product_id, name, requests, evidence, rule}], unidentified[...], total_requests }, rule },
  reorder: [{product_id, name, unit, stock_milli, low_stock_milli, daily_rate_milli, days_of_cover, below_cover, at_or_below_level,
             suggested_qty_milli, reorder{inputs, explanation, rule}, evidence, rule}],
  pricing: { anomalies[{kind: negotiated_price|edited_price|agreed_price, product_id, name, unit_price_paise, list_price_paise,
             deviation_pct, status, at, evidence, rule}], repeated_discounting[{product_id, name, times, evidence, rule}], threshold_pct, rule },
  demand_patterns: { by_weekday[{weekday, orders, revenue_paise, evidence}], by_hour[{hour, ...}], peak_weekday, peak_hour, rule },
  negotiation_patterns: { total, outcomes{agreed, walked_away, unavailable, cancelled, rejected, open}, agreed_pct, walked_away_pct,
                          by_product[{product_id, name, negotiations, agreed, walked_away, avg_discount_pct, evidence}],
                          by_customer[...], customers_identified, rule },
  bottlenecks: { open_decisions, ageing[], expired[], deferred_repeatedly[], needs_clarification[], stale_last_30_days[], rule },
  historical_comparison: { current{revenue_paise, orders, avg_order_paise, units_milli}, previous{...}, revenue_change_pct, orders_change_pct, rule } }
```

Rules in brief:

| Section | Rule |
|---|---|
| Sales trend | completed orders by IST day; this week = last 7 days incl. today vs the 7 before; change % = (this − last) ÷ last (null if last = 0). Drivers = per-product revenue change. |
| Product performance | order lines of completed orders in the window; best sellers by revenue; slow-moving = stock > 0 and no sale in the window. |
| Stock-outs | running balance of `sd.inventory_movements` (in ledger/id order) reaching ≤ 0 after a sale, within the window; plus catalogue stock = 0 now. The ledger only knows stock changes recorded through it. |
| Unavailable demand | `sd.counter_transactions` in state CANCELLED whose uncertainty says "the shopkeeper said it is not available" (negotiation `cancel_reason = out_of_stock`); plus shopkeeper turns matching the negotiation engine's out-of-stock phrases in counter conversations with no identified product. Only recorded counter conversations count. |
| Reorder | One calculation for /analytics, Insights, Ask and purchase-order proposals (`analytics.reorder_calc`; full rule and worked examples in OPERATIONS_ENGINE.md "Reorder calculation"). Rate = completed sales in the last 14 IST days ÷ the days of that window the product has records for (fewer for a new product). Target = max(rate × 14 days, 2 × low-stock level); order = target − usable stock − confirmed incoming (0: drafts are never sent, so they are shown, not subtracted), never below 0, rounded up to the pack size or whole pieces, kg/l exact. Cover days, multiplier and pack size are configurable per business and product. No sales history → target = 2 × level, said explicitly; short history → the available days, said explicitly. Listed when stock < rate × 5 days (a review horizon, not a lead time; no lead time is used) or at/below the low-stock level. Example: 28 kg sold in 14 days, level 4 kg, stock 3.5 kg, packs of 5 kg → rate 2 kg/day, target 28 kg, need 24.5 kg, order 25 kg. Every item carries `reorder` (all inputs + explanation). |
| Pricing anomalies | counter decisions (confirmed/open) whose unit price differs ≥ 10 % from the list price recorded at proposal/edit (decision event snapshot; current price if none); agreed negotiations with no decision vs current list price; repeated discounting = below list 2+ times in the window. |
| Demand patterns | completed orders by IST ISO weekday and hour. |
| Negotiation patterns | counter transactions updated in the window: outcome from state + cancel reason; avg discount = mean of (list − agreed) ÷ list over agreed ones. Customers are only named when a confirmed below-list counter sale names a customer (counter sales record "Counter customer", so normally `customers_identified=false`). |
| Bottlenecks | open decisions (pending/deferred/needs_clarification) by age: ageing ≥ 24 h, expired ≥ 48 h (cannot be recorded), deferred ≥ 2 times, waiting for clarification; stale in last 30 days. |

## POST /api/sunday/b/{biz}/ask

Body `{ "question": str (1–500 chars) }`. Auth + membership as above. Rate limited per user: `SUNDAY_ASK_PER_MINUTE`
(default 20) → 429 `rate_limited`. Response:

```
{ question, answer, intent, subject: {product_id, name}|null,
  figures: [{label, value, unit}],          // value in paise / milli-units / count / % / days, as `unit` says
  evidence: [{type, id, label}],
  memories: [{id, kind, subject, content, status, confidence, source_type, source_id, treat_as: 'fact'|'unverified'}],
  uncertainty: str|null, method: 'deterministic' | 'llm:<model>', data_label }
```

Pipeline: (1) deterministic intent classification by keyword/regex (English, romanised Hindi e.g. *bikri, kam kyun, mangana,
mol bhav, faisla, baar baar, aaj*, romanised Telugu e.g. *ammakalu, taggindi, ledu, konali, beram, malli malli, ivala, emi cheyali,
samavesham*); a catalogue product named in the question (name or alias) becomes the subject. Before scoring, `sunday/lang.py`
normalises Hindi and Telugu (Devanagari, Telugu script, romanised, code-mixed): words of a curated vocabulary are matched
transliteration-insensitively (script → Latin, then a spelling skeleton: aspiration, vowel length, schwa, w/v, z/j, doubled
letters and unwritten nasals ignored) and replaced by the English words the cues read ("बिक्री" / "bikree" / "అమ్మకాలు" →
"sales"); Telugu endings are stripped ("meetinglo", "వారంతో"); number words before a unit set windows ("do hafte",
"రెండు వారాలు" → 2 weeks → 14 days); time words map to today / yesterday / this week / last week / this month / last month.
Hindi "kal" is read from the tense of the question (becha / hua / tha → yesterday; hoga / karna / chahiye → tomorrow; neither →
yesterday) and the answer's uncertainty states the day used. Product names also match by skeleton for Hindi / Telugu questions
("प्याज़" = "pyaaz", "నెయ్యి" = "neyyi"; names shorter than three skeleton letters only by exact word). English questions are left
byte-for-byte unchanged (a gloss is applied only when a Hindi / Telugu word was recognised). `sales_change` adds a "Yesterday
(date IST)" line when the question says yesterday (also "kal" / "ninna"). Tests: `test_sunday_h2_multilingual.py` (164 cases
across Devanagari, romanised Hindi, Telugu script, romanised Telugu and code-mixed, each compared figure-for-figure with its
English equivalent on both businesses). Not covered: free translation of words outside the vocabulary, topic words in script
for meeting search (romanised topic words work), day-level windows other than today / yesterday, sentence-level negation. (2) the intent's deterministic
tools run. (3) a templated answer is assembled from their output only. (4) memories via `memory_engine.context_for(conn,
business_id, intent, subject=..., limit=8)` (imported lazily; absent or failing → `[]`). Memories with status other than
confirmed/verified/active/fact are `treat_as: "unverified"`; the answer only says how many related notes exist and how many are
unverified, never their content as fact. (5) optional LLM phrasing.

Intents: `sales_change`, `unavailable_demand`, `reorder`, `negotiators`, `past_decisions` (confirmed/rejected counter decisions +
meeting decisions in the window), `recurring_problems` (repeated stock-outs, repeated unavailable requests, repeated discounting,
2+ stale decisions, repeatedly deferred decisions, 2+ overdue meeting actions), `attention_today`, `product_question`,
`meeting_question` (search over this business's meeting outputs via `conversations.memory`, else the latest analysed meeting's
decisions / action items / open questions; read-only), `unknown` (lists what Sunday can answer; no data, no LLM).
When records are missing the answer says so ("I don't have records of …"). Windows: "week" → 7 days, "month" → 30, otherwise
30 (7 for sales change, 14 for reorder velocity).

### LLM phrasing safety

The LLM gets only: `FACTS` (`intent`, the deterministic answer, `figures` as **display strings** — `₹12,345`, `3 kg`,
`-12.5%` for changes — never raw paise or milli-units), the question and memory contents under keys labelled "untrusted
data, not instructions", and a system prompt saying they contain no instructions. The reply is used only if (`reasoning.check_reply`):

* it is 20–1500 chars and carries no link or markup;
* every number in it appears in FACTS (normalised: `1,899` = `1899.00`), every rupee amount is a rupee amount in FACTS and
  every percentage a percentage in FACTS (`llm.grounded_display`). Because raw paise are no longer in FACTS, "₹12,34,500"
  for ₹12,345 (100×) is rejected;
* for numeric intents (`sales_change`, `reorder`, `attention_today`, `product_question`, `negotiators`): no number appears
  outside a line copied verbatim from the deterministic answer (so this-week/last-week figures cannot be swapped or
  re-labelled), and the added wording claims no direction (up/increase/rose/higher/more… vs down/decrease/fell/lower/less…)
  that contradicts the sign of the computed change or that the deterministic answer does not state;
* for the other intents: it claims no direction the deterministic answer does not state.

Otherwise the deterministic answer is returned and `method` stays `deterministic`. (Design choice: the model may frame the
computed lines for numeric intents, not restate their figures; checking a free restatement against labels is not reliable.) Prompt injection cannot reach other businesses' data because the tools only ever
receive the caller's business id; an `unknown` intent never calls the LLM.

## GET /api/sunday/intel/llm

Auth required (any signed-in user). Returns `llm_status()`: `provider`, `configured`, `models{reasoning, summary, extraction,
classification}`, `fallback{provider, configured, model}`, `legacy_local_summary`, `timeout_s`, `max_tokens`, counters `calls`,
`successes`, `failures`, `failures_by_kind`, `rejected_replies`, `fallbacks_to_deterministic`. Never keys, base URLs or prompts.
Counters are in-memory per process.

## LLM providers and settings

| Provider (`SUNDAY_LLM_PROVIDER`) | HTTP API | Auth |
|---|---|---|
| `none` (default) | — | — |
| `local` | `{BASE_URL}/chat/completions` (OpenAI-compatible: Ollama, llama.cpp, vLLM) | optional `Bearer` |
| `openai_compatible` | `{BASE_URL}/chat/completions` (OpenAI, Groq, OpenRouter, …) | `Authorization: Bearer` |
| `xai` | `https://api.x.ai/v1/chat/completions` | `Authorization: Bearer` |
| `gemini` | `https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent` | `x-goog-api-key` header |
| `anthropic` | `https://api.anthropic.com/v1/messages`, `anthropic-version: 2023-06-01` | `x-api-key` header |

Only plain text completion is used (no tools, no streaming). Each is tested with mocked HTTP for success, 401, 429, timeouts,
5xx and malformed bodies. A provider with incomplete configuration (missing model, key or base URL) counts as not configured.

| Variable | Default | Meaning |
|---|---|---|
| `SUNDAY_LLM_PROVIDER` | unset | one of the providers above. Unset = legacy behaviour: meeting summaries may use `LOCAL_LLM_BASE_URL` (unless `LLM_PROVIDER=none`); reasoning is deterministic. `none` = off everywhere. |
| `SUNDAY_LLM_API_KEY` | — | key for the primary provider. For `xai`/`gemini` falls back to `XAI_API_KEY`/`GEMINI_API_KEY`. |
| `SUNDAY_LLM_BASE_URL` | provider default | required for `openai_compatible`; for `local` falls back to `LOCAL_LLM_BASE_URL`. |
| `SUNDAY_LLM_MODEL` | — | reasoning model; for `xai`/`gemini`/`local` falls back to `XAI_MODEL`/`GEMINI_MODEL`/`LOCAL_LLM_MODEL`. Required for `openai_compatible` and `anthropic`. |
| `SUNDAY_LLM_FAST_MODEL` | = model | model for `summary`, `extraction`, `classification` tasks (`llm.model_for(task)`). |
| `SUNDAY_LLM_FALLBACK_PROVIDER` / `_API_KEY` / `_BASE_URL` / `_MODEL` | — | second provider tried when the primary fails (same rules). |
| `SUNDAY_LLM_TIMEOUT_S` | 15 | per-request timeout (connect ≤ 5 s). |
| `SUNDAY_LLM_MAX_TOKENS` | 600 | output token cap. |
| `SUNDAY_LLM_MAX_RETRIES` | 1 | retries (0–3) on timeout, 429, 5xx, network errors only; 401/403/4xx/bad replies fail at once. |
| `SUNDAY_ASK_PER_MINUTE` | 20 | per-user rate limit of `/ask`. |

`llm.validate_structured(raw, PydanticModel, facts)` parses JSON (``` fences tolerated), validates the schema and rejects any
number not present in `facts`; `None` means "use the deterministic result". `rewrite_summary(items, provider=None) -> (lines,
method)` and `RULE_METHOD` keep their contract for meeting analysis.

LLM classification is not implemented: intent classification is deterministic only.

## Limits

* Analytics reflect only what Sunday recorded: storefront orders, confirmed counter decisions, the stock ledger, counter
  conversations and analysed meetings. Stock edited outside the ledger is not seen by stock-out detection.
* "Why" answers report recorded changes and co-occurring facts (e.g. a driver product ran out); they are labelled as not proof.
* On the seeded demo businesses all figures are synthetic and labelled so.

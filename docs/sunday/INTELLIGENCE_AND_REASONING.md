# Kaira — Business Intelligence, Reasoning and the LLM layer

> Sunday was renamed Kaira on 2026-11-18 ("Kaira — Your AI Business Companion"). Only the product name changed: code identifiers such as `apps/sunday`, `/api/sunday`, `SUNDAY_*` and `docs/sunday/` keep their names (docs/sunday/KAIRA_RENAME.md).

Code: `apps/api/secondseat/sunday/analytics.py`, `reasoning.py`, `llm.py`, `insights.py`; routes in
`apps/api/secondseat/routers/sunday_intel.py`. Language routing: `lang.py`. Tests: `test_sunday_analytics.py`,
`test_sunday_reasoning.py`, `test_sunday_llm.py`, `test_sunday_r3_lang.py`, `test_sunday_r3c_lang.py`, `test_sunday_r3_ai.py`,
`test_sunday_r3_reorder.py`.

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
* **The LLM never computes, reads or writes data, and never proposes on its own authority.** It may rephrase text whose
  facts were already computed (the reply is validated, see below; otherwise the deterministic text is returned). A model
  may at most *suggest* one of a fixed set of tools; a suggestion that passes `llm.validate_tool_call` is turned by
  `actions.propose_from_model` into an ordinary **proposal** whose terms are recomputed from the database and which the
  owner must approve with its exact version and hash ("LLM output validation" below). No route or job asks a model for
  such a suggestion today: the gate exists and is tested, it is not wired in.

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
  uncertainty: str|null, method: 'deterministic' | 'llm:<model>', data_label,
  clarification: {options: [{intent, label, question}], reason} | null,   // only when intent = "clarify"
  language: {script, language: 'en'|'hi'|'te'|'indic', confidence, reply_family: 'en'|'hi-deva'|'hi-rom'|'te-tel'|'te-rom'} }
```

Pipeline (`reasoning.ask`):

**(1) Identify → normalise → route → clarify** (deterministic; `sunday/lang.py`, `reasoning.route`; no LLM).
* *Identify* (`lang.identify`): the script (latin / devanagari / telugu / mixed), then token-level evidence: a Devanagari or
  Telugu word counts for Hindi / Telugu; a Latin word found only in the English lexicon (or English-shaped) counts for
  English; a word found only in a romanised Hindi / Telugu lexicon is strong Hindi / Telugu evidence; a word in both
  ("is", "main", "do") counts half to each side and never makes a question Hindi / Telugu by itself; an unknown word whose
  spelling skeleton, Telugu ending or verb stem matches a Hindi / Telugu word is fuzzy evidence. A question without Indian
  script stays English unless it carries strong evidence, or fuzzy evidence its English words do not outweigh. Result:
  `language`, `confidence` (share of the winning side), `strong` / `fuzzy` evidence.
* *Normalise* (`lang.normalise`): words of a curated vocabulary in Devanagari, Telugu script, romanised or code-mixed
  Hindi / Telugu are matched transliteration-insensitively (script → Latin, then a spelling skeleton: aspiration, vowel
  length, schwa, w/v, z/j, doubled letters and unwritten nasals ignored; SMS-style spellings and common inflections have
  fallbacks) and replaced by the English words the cues read ("बिक्री" / "bikree" / "అమ్మకాలు" → "sales"); Telugu endings
  are stripped ("meetinglo", "వారంతో"); number words before a unit set windows ("do hafte", "రెండు వారాలు" → 14 days); time
  words map to today / yesterday / day before yesterday / tomorrow / this or last week / this or last month. Dates by
  tense: Hindi "kal" (yesterday or tomorrow) and "parso" (day before yesterday or day after tomorrow) are read from the
  verbs of the question (becha / hua / tha → past; hoga / karna / chahiye → future; no tense cue → past, flagged
  ambiguous) and the answer's `uncertainty` states the IST date used; Telugu "monna" (day before yesterday), "ninna",
  "repu" and "ellundi" are unambiguous. Kaira never forecasts: when "kal" / "parso" is read as a future day in a sales
  question, the answer gives recorded sales and says so. Topics Kaira keeps no records of (credit / udhaar, expenses / kharcha) are recognised and answered
  as "Kaira keeps no records of …". English questions are left byte-for-byte unchanged (a gloss is applied only when a
  Hindi / Telugu word was recognised). A catalogue product named in the question (name or alias; for Hindi / Telugu
  questions also by skeleton, e.g. "प्याज़" = "pyaaz", and a two-word name written as one compound word, "కందిపప్పు" =
  "kandi pappu") becomes the subject.
* *Route*: each intent scores one point per distinct cue hit on the gloss (English, romanised Hindi e.g. *bikri, kam kyun,
  mangana, mol bhav, faisla, baar baar, aaj*; romanised Telugu e.g. *ammakalu, taggindi, ledu, konali, beram, malli malli,
  ivala, emi cheyali, samavesham*), +1 for `product_question` when a product is named. English questions take the
  highest score (ties broken by a fixed priority: meeting, unavailable demand, reorder, negotiators, past decisions,
  recurring problems, sales change, attention today, product) exactly as before round 3. Hindi / Telugu questions add
  weighted rules for what the head of the question is when two cue families meet ("who asked for a discount" is
  negotiation, "which discounts did I approve" is a decision, "most important work" is today's attention). The route
  records the winning margin and a 0–1 confidence (margin ÷ top score + 0.5, capped at 1; 0 for clarify / unknown); they
  are internal (used by the development-set evaluation to count confidently wrong routes), not response fields.
* *Out-of-scope guard*: a question that names a topic outside the business (weather, rain, cricket, films, songs, news,
  elections, school fees, exams, doctor, trains, recipes, electricity …, in English, romanised and script Hindi / Telugu),
  with at most one weak business cue and no product, is `unknown`, never routed to a business intent ("aaj mausam kaisa
  hai" says "today" but is not about today's work).
* *Clarify*: a Hindi / Telugu question is not guessed when its best intents tie (outside pairs whose order is reliable),
  when it joins two topics ("stock aur sales"), when it names only a broad topic ("orders?"), or when the only Hindi /
  Telugu evidence is fuzzy and the intent is weak and contested. The answer is then `intent: "clarify"` with
  `clarification: {options: [{intent, label, question}], reason}`: 2–3 likely readings in the asker's language family
  (Devanagari / romanised Hindi, Telugu script / romanised Telugu, English), each with an example question that Kaira
  routes to it, plus an English line for non-English replies. Nothing beyond the catalogue and data label is read and no
  LLM is called. English questions are sent to clarification only by the round-4 rules below or two joined topics.
* *Round-4 rules (every language, English included)*: (a) a reference with nothing to refer to ("that one", "woh wala",
  "iska", "daani", "అది", "it" at the end of a question) with no product named and no clear topic is a clarification
  (reason "reference without antecedent") whose answer asks for the product / person / record by name and lists no figure;
  (b) the out-of-scope guard also covers the owner's personal finances and general knowledge (income tax, salary, loans,
  gold / petrol rates, GDP, capitals, prime minister ...); (c) a recurrence marker with a problem ("har hafte ... out of
  stock", "keep getting deferred", "prathi vaaram ... aipotundi") scores +2 for recurring problems; a marker alone ("har
  hafte kitna becha") does not; (d) a deadline + a task + a person-like name or "who" ("Meera ko Friday tak kya karna
  tha?") scores +2 for meeting questions (names are detected only as words no lexicon knows; never answered as facts);
  (e) a Hindi / Telugu price / stock question naming nothing at all is a clarification (reason "no product named").
  Product matching ignores English words for fuzzy matches ("shop" is not "soap") and reads Telugu / Hindi oblique and
  plural forms (పాల = పాలు, ullipayalu = ullipaya, आटे = आटा). Development data: `fixtures/ask_questions_dev6.json`
  (319 questions, `tests/test_sunday_r4_ask.py`). (f) QA: everyday cue words (cash, busy, quiet, slow, profit, earn,
  deals, trouble, responsible for, looking for ...) count only when the question also mentions the business (shop,
  store, customers, we / our, team, staff, a day or week); "bank account", "amazon", "flipkart" are out of scope.
  Measured on the held-out blind4 set (aggregate only): 138/160 → 147/160 (91.9%), confidently wrong 11 → 8.

### Round 5: classification separated from retrieval; a small learned layer

**Architecture.** Step (1) is now a pure function, `intent.classify(normalised question, catalogue names, business)`
(`secondseat/sunday/intent.py`: no database, analytics, meeting, memory or LLM import; a test parses its imports). The only
business data it sees is the catalogue's names and aliases, loaded by `reasoning.route` (`reasoning.catalogue`). It returns
a verdict: `intent`, `confidence` (0 for clarify / unknown), `scope` (round 5: `business` | `out_of_scope` | `ambiguous`; refined in round 6, below), `reason`,
`language`, `options`, `product`, `source` (`rules` | `model`). `reasoning.ask` calls a retrieval handler only for a
business-scope verdict; `out_of_scope` gets the explicit "I can only answer questions about this business's own records ..."
answer (`reasoning._out_of_scope`), `ambiguous` the clarification; neither reads analytics, meetings, decisions or memories,
nor calls the LLM (tested with spies on every handler, every analytics function, meeting outputs, memories and the LLM,
plus a positive control; `tests/test_sunday_r5_ask.py`).

**Rules added in round 5 (both modes).** (a) *Not a business question, whatever product it names* (checked before the
catalogue match, so a product cannot override it): cooking / recipes / how-to-make a dish ("Recipe for dal makhani?" is not
a Toor dal question; "aloo paratha kaise banaye", "టమాటా పచ్చడి ఎలా చేయాలి"), nutrition and health, the owner's own money
("my salary / home loan / EMI / credit card / savings / bills / PF", "mera credit card bill", "naa current bill"), stock or
share market, mutual funds, PAN / Aadhaar, poems, translation, maths. (b) Recurrence: "every meeting", "meeting after
meeting", "the same items" + discounting / deferring; overdue work that is piling up ("how many overdue", "pending", "pade
hain", "పేరుకుపోయాయి") is a recurring problem ("which tasks are overdue?" stays a meeting question). (c) Decisions across
meetings or over a period ("decisions in our meetings over the past fortnight") are past decisions; one meeting's outcome
stays a meeting question. (d) Ordering a named product ("atta kitna aur mangwaun", "biyyam entha order cheyali") is a
reorder question; a product with a price word ("toor dal rate today") or "how is X selling" is a product question; English
plurals of names match ("Nehru jackets"). (e) Something pending for me / today is today's attention. (f) WovenWhale only
(the business is an input): who / whose / by when / who is responsible / what plan was made, or a person's name with a
task, is a meeting question (skipped for customers, out-of-scope topics, unnamed references, stock questions).
(g) References: "usne / उसने" join the antecedent-less pronouns.

**Learned layer (optional).** The artifact `ask_intent.<encoder>.npz` (about 235 KB; round 6: built locally by `python scripts/build_kaira_models.py` into the git-ignored model store, never committed) holds two multinomial logistic-regression heads over 10
classes (nine intents + `none` = clarify / unknown): hashed character 2–5-grams of the question and its gloss (16,384
dims, idf, L2) and the local multilingual-e5-small vectors of the question and its gloss (768 dims). Their probabilities
are averaged. `intent.combine` (final, **rules first**): a rules business intent always stands (the model never overrides
it); rules abstentions with reasons "outside the business", "reference without antecedent" and "no product named" always
stand; every other rules abstention (no cue at all, a tie, only a broad topic, weak Hindi / Telugu evidence, two joined
topics) goes to a vote of model probability + 0.2 for `none` (the abstention): a business intent that wins by ≥ 0.05
becomes the answer (confidence = its probability, `source: "model"`), otherwise the rules' unknown / clarification stands.
The model never sees or returns data; it only proposes an intent. When the encoder is unavailable (`SUNDAY_EMBED=off`,
files or packages missing) or the artifact is missing, corrupt or built for another encoder / script version, `classify`
returns the rules verdict unchanged.
Training: `python scripts/train_ask_intent.py` (deterministic: zero init, full-batch Adam, fixed iterations, seed recorded;
class-balanced; L2 1e-5; 400 iterations). Data: development question sets only — `ask_questions_dev` (288), `dev5` (240),
`dev6` (319), `blind3` (160, development since round 4), `dev10` (240, after model selection), `dev11` (240), `dev12`
(305, written in round 5) and `devtests` (228 labelled questions collected from the development test modules by
`scripts/collect_ask_test_questions.py`; the formerly-blind DISCLOSED list is excluded); 2,020 questions. Held-out sets (`*_blind4.*`, `*_blind.*`, `*holdout*`, blind5) are never read.

**Option comparison (model selection, before dev10 was inspected).** Same data for every option: trained on dev, dev5,
dev6, blind3, dev11, dev12; validated on dev10 (240 questions by an independent author, informal style; 40 per family).
"Wrong" = confidently wrong (a business intent other than the gold one, or a business intent for a clarify question).
Combination parameters tuned on dev11 + dev12 (note: the round-5 rules had been fixed on those sets' failures, which biases
that tuning towards the rules; the chosen weight was then read off the dev10 plateau, w 0.1–0.3 all within 2 questions).

| option (dev10, n=240) | correct | en | hi-deva | hi-rom | mix | te-rom | te-tel | wrong |
|---|---|---|---|---|---|---|---|---|
| (a) rules (round 4 + round-5 rules then) | 199 (82.9%) | 29/40 | 35/40 | 33/40 | 34/40 | 35/40 | 33/40 | 21 |
| (b) char-n-gram softmax | 210 (87.5%) | 38 | 35 | 35 | 35 | 33 | 34 | 21 |
| (b) same, abstain p<0.6 | 190 (79.2%) | 35 | 34 | 30 | 31 | 30 | 30 | 10 |
| (b') char-n-gram nearest centroid | 180 (75.0%) | 28 | 33 | 30 | 28 | 28 | 33 | 55 |
| (c) encoder softmax | 207 (86.2%) | 38 | 37 | 35 | 31 | 32 | 34 | 29 |
| (c) same, abstain p<0.6 | 194 (80.8%) | 38 | 34 | 33 | 29 | 30 | 30 | 15 |
| (c') encoder nearest centroid | 187 (77.9%) | 35 | 33 | 32 | 29 | 31 | 27 | 44 |
| (b+c) n-gram + encoder averaged | 210 (87.5%) | 39 | 35 | 35 | 34 | 32 | 35 | 24 |
| (d) rules first, encoder fills rules' unknown | 209 (87.1%) | 34 | 35 | 34 | 36 | 36 | 34 | 21 |
| (d) model scope gate on rules (p_none ≥ 0.6) | 198 (82.5%) | 29 | 35 | 33 | 34 | 34 | 33 | 21 |
| (d) rules + n-gram vote (w 0.45, m 0) | 205 (85.4%) | 35 | 34 | 36 | 34 | 34 | 32 | 24 |
| (d) rules + encoder vote (w 0.45, m 0.2) | 203 (84.6%) | 36 | 35 | 34 | 34 | 31 | 33 | 14 |
| **(d) rules + (n-gram + encoder) vote, w 0.2, m 0.05 (selected; later changed to rules first, see below)** | **213 (88.8%)** | 39 | 34 | 37 | 35 | 34 | 34 | 19 |

Latency per question, end to end over all dev sets (shared machine; runs while other agents held the CPU at 100% were up
to 5× slower): rules 2–8 ms (mostly fuzzy catalogue matching, now cached per name); rules + model 10–20 ms (n-gram
features + head ≈ 1–2 ms, the encoder the rest: two short texts, cached per text); encoder load ≈ 2.5 s and ≈ 450 MB once
per process.

**After selection** dev10 became development data: its failures were inspected and fixed by class (rules (e)–(g), the
team / reorder / product-price / target / discount-given rules), and it was added to training. Then the combination was
changed from the selected vote to **rules first** (above), for two reasons, disclosed in full: (1) dev evidence — with the
improved rules, the model trained without dev10 scored dev10 222/240 under the vote but 231/240 when it only resolved rules
abstentions (rules alone 227/240; biased towards the rules, which had been fixed on dev10); (2) the blind4 aggregate floor
test, run with the vote in default mode, failed one family (hi-deva 28 < 29, aggregate only; rules-only mode passed). No
blind4 case was inspected; the floor was not lowered. The re-run with the final combination is reported in the round-5
test report.
Development figures (the rules were fixed on these sets and the weights trained on them; not generalisation):

| set (n) | rules only (`SUNDAY_EMBED=off`) | rules + model (default) |
|---|---|---|
| dev (288), dev5 (240), dev6 (319), blind3 (160) | 100%, 0 wrong | 100%, 0 wrong |
| dev10 (240) | 230 (95.8%), 7 wrong | 233 (97.1%), 7 wrong |
| dev11 (240) | 238 (99.2%), 2 wrong | 238 (99.2%), 2 wrong |
| dev12 (305) | 303 (99.3%), 0 wrong | 305 (100%), 0 wrong |

Remaining dev10 / dev11 misses are mostly label conventions that conflict between authors: "whose / which tasks are
overdue" is `meeting_question` in blind3 / dev / dev6 (test-locked) but `recurring_problems` in dev10 / dev11; "what was
finally decided about X" is `past_decisions` in dev10 but a meeting question elsewhere. The held-out measure is blind4
(aggregate floors in `tests/test_sunday_r4_blind4_eval.py`) and the coordinator's blind5.

Development sets (written by other authors before the rules, never the held-out `*_blind*` sets):
`fixtures/ask_questions_dev.json` (`tests/test_sunday_r3_lang.py`) and `fixtures/ask_questions_dev5.json` (240 questions,
`tests/test_sunday_r3c_lang.py`); both print per-family routing accuracy and the confidently-wrong count with `-s`. The
honest first-pass and final numbers, and the round-3 blind scores, are recorded in the coordinator's round-3 reports
(FINAL_TEST_REPORT.md / FINAL_PRODUCT_STATUS.md) and in the docstring of `tests/test_sunday_r3_blind3_eval.py`; they are
not repeated here. Older tests: `test_sunday_h2_multilingual.py` (164 cases across Devanagari, romanised Hindi, Telugu
script, romanised Telugu and code-mixed, each compared figure-for-figure with its English equivalent on both businesses).
Not covered: free translation of words outside the vocabulary, topic words in script for meeting search (romanised topic
words work), day-level windows other than today / yesterday / day before yesterday, sentence-level negation.

**(2)** the intent's deterministic tools run. **(3)** a templated answer is assembled from their output only. **(4)**
memories via `memory_engine.context_for(conn, business_id, intent, subject=..., limit=8)` (imported lazily; absent or
failing → `[]`). Only `verified` and `user_provided` memories are `treat_as: "fact"`; `inferred`, `hypothesis` (and
`outdated`, which retrieval excludes) are `"unverified"`; when confirmed notes of the same subject disagree, the newest
wins and the older one is demoted to unverified and flagged in `uncertainty`. The answer only says how many related notes
exist and how many are unverified, never their content as fact. **(5)** optional LLM phrasing (never for `unknown` or
`clarify`).

Intents: `sales_change`, `unavailable_demand`, `reorder`, `negotiators`, `past_decisions` (confirmed/rejected counter decisions +
meeting decisions in the window), `recurring_problems` (repeated stock-outs, repeated unavailable requests, repeated discounting,
2+ stale decisions, repeatedly deferred decisions, 2+ overdue meeting actions), `attention_today`, `product_question`,
`meeting_question` (search over this business's meeting outputs via `conversations.memory`, else the latest analysed meeting's
decisions / action items / open questions; read-only), `unknown` (lists what Kaira can answer, or says the topic is
outside the business or not recorded; no data, no LLM), `clarify` (see step 1; no data, no LLM). Meeting answers use only
accepted, current meeting decisions (MEMORY_ENGINE.md, API.md "Meetings"); withdrawn or superseded decisions appear only
when the question asks what changed ("which decisions were withdrawn / replaced / changed"), labelled `[withdrawn]` /
`[replaced]` with the line that replaced them, and cancelled action items never appear.
When records are missing the answer says so ("I don't have records of …"). Windows: "week" → 7 days, "month" → 30, otherwise
30 (7 for sales change, 14 for reorder velocity).

### Round 6: scope first, then intent (Ask Kaira)

**Owner policy.** Classify intent and scope before any data access; non-business scopes never touch business data; answers
traceable to retrieved data; unsupported requests (e.g. "change the price of sugar") are refused, never executed.

**Scope.** Every verdict now carries `scope` ∈ `business` | `general` | `personal` | `other_business` | `other_entity` |
`ambiguous` | `unsupported` and a `scope_reason` (`intent.SCOPES`, `intent.scope_of`, `intent.scope_reason`). The round-5
value `out_of_scope` is replaced by the specific non-business scope (intent stays `unknown`); `ambiguous` is still every
clarification. Order of the scope rules (pure, words only): an action request (English imperative at the start; Hindi /
Telugu strong imperatives such as "bhej do", "badal do", "pampu", "marchu", "badha do"; generic "kar do / cheyyi / pettu"
only with something to change or send in the question: a price, a number, an SMS / WhatsApp, a booking) → `unsupported`;
another shop / company / brand / chain / market ("the shop next door", "saamne wali dukaan", "pakka kottu", "Sharma general
store", "DMart", "Fabindia", "mandi rate") → `other_business`; government, officials, councils, boards, unions, committees
("the GST council", "MLA garu", "मंत्री जी", "చేనేత సంఘం") → `other_entity`; the owner's own money and family matters
(income tax, personal / home loan, EMI, credit card, insurance; a family member's wedding / fees / health) → `personal`;
recipes, how-to for a dish or food, health, weather, sport, news, maths → `general`. The first two entity rules give way
when the owner's own business is the subject ("should I order more", "did anyone ask for something the shop next door has
but we don't"); the family rule gives way to a clear business question ("before I go to my daughter's school, what needs
attention today"); weather / sport words give way to a question about our own figures ("did the rain hit our sales").
Questions about topics Kaira keeps no records of (credit / udhaar, expenses) are `unsupported` with the existing "Kaira
keeps no records of ..." line. A reference with nothing to refer to ("did he agree?", "aa okkati entha?", "उसने हाँ बोला
क्या?") is `ambiguous` whatever cue words it has, unless it names a person or a topic of its own.

**Before any data.** `reasoning.route` runs `intent.prescope` on the words alone first: a general / personal /
other_business / other_entity / unsupported verdict returns before even the catalogue names are read; only the
how-to-with-a-catalogue-product rule and the weak family / weather rules need the catalogue path (still before any
retrieval). Scope verdicts are final: the learned layer is not consulted (`_RULES_FINAL`). Proof: `tests/test_sunday_r6_ask.py`
calls `POST /b/{biz}/ask` through the HTTP route with spies on every handler, analytics function, meeting outputs, memories,
the LLM and the catalogue, plus a SQL recorder on the engine: for these scopes not one statement touches a record table
(products, orders, decisions, meeting outputs, conversations, utterances, memories ...), and decisions / prices / stock /
orders are unchanged after an action request; an ambiguous question reads only the catalogue names; a positive control shows
the recorder sees a business question's reads.

**Answers say why.** `reasoning._scope_lines`: "I only have records for <business>; I can't see another shop's or company's
sales, prices or stock ...", "... I don't know what other people or organisations (government, councils, unions,
officials) decided or said ...", "That is about your personal life or money, not <business>'s records ...", "That is a
general question ... Kaira has no general-knowledge source ... so I can't answer it", and for an action "I can't do that ...
it never sends messages, changes prices or records, approves or cancels anything, or books tickets. Nothing was changed."
Each is followed by the existing "I can only answer questions about this business's own records. Try: ..." line. No figure,
evidence, memory or LLM call. Business answers keep citing the records they used (`evidence`; tested for each intent).

**Assistant address.** `lang.strip_address` removes the assistant's name used as an address ("Kaira, ...", "Kaira ji",
"hey Kaira", "ఓ Kaira", "कायरा जी", "..., Kaira?") before normalisation, so the question routes exactly as without it and
the name is never taken for a person.

**Business-intent rules added (both modes; general causes from dev12, then dev13 after its first-sight score).** Getting
more of a named product ("how much sugar should I get", "do I need onions for tomorrow", "kitne aur chahiye", "repu entha
kavali", "कितने ऑर्डर करें", "ఏమి ఆర్డర్ పెట్టాలి", "दोबारा बनवाने") is a reorder; recurrence in Hindi / Telugu and with
spoiling / delay / repair / left-over events ("har shaam ... khatam", "prati saayantram", "ప్రతిసారి ... మిగిలిపోతుంది",
"kitni baar deri", "ఎన్నిసార్లు") is a recurring problem, unless the head is what customers asked for that we do not keep
("jo hum rakhte hi nahi", "manam ammani", "'nahi hai' bolna pada": unavailable demand); something waiting for the owner now
("pending approvals abhi", "ఈ రోజు నా ఆమోదం కోసం ఆగిన") and overdue work asked about as a whole or right now ("What's overdue
right now?", "గడువు దాటిన పని ఏదైనా ఉందా?") are today's attention — a list of overdue tasks, a meeting's / a person's
overdue items stay meeting questions; who decided: "we decided X" (no meeting named) is a past decision, "they decided /
decide chesaru / నిర్ణయించారు" a meeting question, decisions *taken* in a meeting listed ("कौन-कौन से फ़ैसले") a past decision;
WovenWhale status / finalisation / conditions of a plan are meeting questions; "we gave the most discount to" (తగ్గించాము) is
negotiation; a product's sales over a named month is sales; a quoted price per unit of a named product is a product
question. Lexicon: मँगाने (to order) vs माँगने (to ask for) told apart by exact spelling; "bera aade" = negotiate;
తిరస్కరించాము = rejected; two-word catalogue names also match by consonant skeleton ("नेहरू जैकेट" = Nehru jacket).

**Numbers (development numbers; questions → intent, a non-business gold `clarify` counts when not routed).**

| set (n) | c9ced38 rules | c9ced38 model | this round rules | this round model |
|---|---|---|---|---|
| dev12 r6 (300; tuned on) | 243 (81.0%) | 244 (81.3%) | 297 (99.0%) | 297 (99.0%) |
| dev13 r6 (300) first sight on frozen 240c306 | 235 (78.3%) | 239 (79.7%) | 253 (84.3%) | 257 (85.7%) |
| dev13 r6 after use (300) | | | 295 (98.3%) | 295 (98.3%) |

dev13 first sight per scope (model): business 192/228, general 12/12, personal 12/12, other_business 10/12, other_entity
9/12, ambiguous 12/12, unsupported 10/12; confidently wrong 26 (c9ced38: 31). Older development sets unchanged
(dev 288/288, dev5 240/240, dev6 319/319, dev10 233/240, dev11 238/240, round-5 dev12 305/305, blind3 160/160, devtests
226/228, model mode). The dev12 / dev13 numbers after tuning are development numbers, not estimates of unseen accuracy;
the first-sight dev13 figure (85.7%) is the honest estimate. Remaining dev conflicts are label conventions that differ
between authors (Hindi impersonal "kya decide hua": meeting in one item, past decision in another; "meeting lo decisions
enti": meeting in dev6, past decision in dev12/13).

### Round 6: model artifacts out of git; e5-small vs e5-base; what the learned layer actually adds
**No weights in git.** `ask_intent.npz` was removed from the repository (history keeps it). `scripts/train_ask_intent.py`
(run by `python scripts/build_kaira_models.py`) writes `ask_intent.<encoder>.npz` + manifest into the git-ignored model
store (`apps/api/.kaira-models/` or `SUNDAY_MODEL_DIR`; `secondseat/sunday/models/store.py`). The manifest records the
training files with full sha256, the encoder (repo, revision, file, dim), the script version (`ask-intent/2`), seed,
hyper-parameters, rules_weight / margin and training accuracy. `intent._load_model` accepts the artifact only when the
manifest, the sha256s, the script version, the configured encoder and the array shapes all match; otherwise the learned
layer is off and `classify` returns the rules verdict (logged once). Same data + script + encoder files = byte-identical
artifact. Training sets: dev, dev5, dev6, blind3, dev10, dev11, dev12 (round 5), dev12r6 (round-6 dev12, stored under
that name because `ask_questions_dev12.json` is the round-5 set), devtests: 2,320 questions. dev13 is held out (asserted).

**Encoder** (`SUNDAY_EMBED_MODEL=small|base`, default small; `encoder.py`): intfloat/multilingual-e5-small @ 614241f
(384-d) or intfloat/multilingual-e5-base @ d128750 (768-d), both MIT, int8 ONNX, offline only (`local_files_only`), one
text per ONNX run (batch-independent vectors), vectors cached per (model, text). An unknown name, missing files or
`SUNDAY_EMBED=off` (honoured at call time) mean rules only.

**Comparison** (development data, synthetic; heads trained in memory with the committed script's code and the round-5
hyper-parameters, rules_weight 0.2, margin 0.05; nothing tuned on dev13; `scripts/compare_kaira_models.py`). Scoring =
the coordinator's scorer (correct = gold intent, or gold clarify routed to unknown / clarify); 95% Wilson intervals.
"Answered precision" = correct among questions routed to a business intent; "business recall" = gold business questions
routed to the right intent. Rules = c9ced38 (other round-6 agents change the Ask rules; read the deltas).

dev13 questions (300; 50 per family; 228 business, 72 non-business), scored ONCE per configuration at first sight:

| configuration | accuracy [95%] | answered precision | business recall | confidently wrong | vs rules fixed / broken |
|---|---|---|---|---|---|
| rules only | 235/300 = 0.783 [0.733, 0.826] | 183/233 = 0.785 | 183/228 = 0.803 | 30 | - |
| rules + n-gram head | 239/300 = 0.797 [0.748, 0.838] | 187/238 = 0.786 | 187/228 = 0.820 | 31 | 4 / 0 |
| rules + n-gram + e5-small heads (shipped design) | 240/300 = 0.800 [0.751, 0.841] | 188/240 = 0.783 | 188/228 = 0.825 | 32 | 5 / 0 |
| rules + n-gram + e5-base heads | 239/300 = 0.797 [0.748, 0.838] | 188/240 = 0.783 | 188/228 = 0.825 | 31 | 5 / 1 |
| rules + e5-small head only | 243/300 = 0.810 [0.762, 0.850] | 192/247 = 0.777 | 192/228 = 0.842 | 34 | 9 / 1 |
| rules + e5-base head only | 241/300 = 0.803 [0.755, 0.844] | 191/244 = 0.783 | 191/228 = 0.838 | 31 | 8 / 2 |

Per family (correct / 50): rules en 40, hi-deva 36, hi-rom 42, mix 39, te-rom 40, te-tel 38; n-gram 42, 36, 42, 39, 41,
39; small 42, 36, 42, 39, 41, 40; base 42, 36, 42, 38, 41, 40 (each family's 95% interval is about +-0.11). Per scope the
non-business scopes are identical across configurations except other_entity (rules 6/12, base 5/12) and unsupported
(e5-small-only 6/12 vs 7/12). (c9ced38's shipped model mode, the round-5 weights, scored 239/300 on dev13 at first sight.)

Leave-one-set-out over the 9 training sets (2,320 questions; the rules are in-sample there, so this mainly shows
interference): rules 2247/2320 (0.969 [0.961, 0.975], confidently wrong 35); n-gram 2247 (fixed 7 / broken 7); n-gram +
e5-small 2246 (8 / 9); n-gram + e5-base 2246 (7 / 8); e5-small only 2241 (10 / 16); e5-base only 2245 (12 / 14).

**Decision.** The learned layer's contribution is small: +5 of 300 on first-sight dev13 (+1.7 points, intervals overlap
fully, answered precision unchanged at 0.78, confidently-wrong +2), and net -1 of 2,320 in cross-validation. e5-base is
not better than e5-small (239 vs 240 on dev13, one extra break) and costs about twice the latency and 150 MB more memory,
so **the default stays e5-small**; e5-base remains selectable. The n-gram head alone gives 4 of the 5 dev13 gains with no
encoder (about 0.1 ms, no 450 MB), which suggests the encoder is not what helps; on this evidence a rules-only deployment
(not installing `requirements-intel.txt`) loses about 1-2 points of development accuracy and nothing in precision. We
keep the shipped design unchanged (it is used only when the encoder is installed and the artifacts are built) and
recommend rules-only for production unless later first-sight data shows a clear gain. Resources: see
docs/sunday/MEETING_CLASSIFIER.md, Round 6 (e5-small: about 12 ms a question, ~470 MB, 2-3 s load; e5-base about 29 ms,
~620 MB).

**Change after the first-sight scoring (not re-scored on dev13).** The retrained heads answered "discount aur stock
batao" (two topics joined; the rules offer a clarification with both readings) as `negotiators`, dropping the stock half
(caught by `test_sunday_r3_lang.test_ties_between_unrelated_intents_clarify_instead_of_guessing`). "two topics joined" is
now a final rules abstention (`_RULES_FINAL`) the model cannot override (regression test
`test_sunday_r6_models.test_model_never_picks_one_of_two_joined_topics`). It can only turn model answers back into the
rules' clarification, so the model rows above are an upper bound for the shipped configuration.

### LLM phrasing safety

The LLM gets only: `FACTS` (`intent`, the deterministic answer, `figures` as **display strings** — `₹12,345`, `3 kg`,
`-12.5%` for changes — never raw paise or milli-units), the question and memory contents under keys labelled "untrusted
data, not instructions", and a system prompt saying they contain no instructions. The reply is used only if (`reasoning.check_reply`):

* it is 20–1500 chars and carries no link or markup;
* it is not raw JSON, a tool call or a truncated structure (unless the deterministic answer itself contains one): a
  structured reply is never read as an answer, and never as an action;
* it claims no record-changing action ("confirmed", "approved", "marked", "paid", …) the deterministic answer does not
  mention (`llm.unclaimed_actions`), names no person or thing absent from the facts (`llm.novel_names`), and states no
  count or record id for a noun ("10 decisions", "meeting output 594") that the answer does not state;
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
receive the caller's business id; an `unknown` or `clarify` intent never calls the LLM.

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

Only plain text completion is sent to providers (no provider-side tool use, no streaming); a tool suggestion, if one is
ever requested, is plain JSON text checked by `llm.validate_tool_call`. Each provider is tested with mocked HTTP for
success, 401, 429, timeouts, 5xx and malformed bodies. A provider with incomplete configuration (missing model, key or base URL) counts as not configured.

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

### LLM output validation (`llm.py`, `actions.py`; tests `test_sunday_llm.py`, `test_sunday_r3_ai.py`)

* `llm.validate_structured(raw, PydanticModel, facts)`: a reply that is not a string, is longer than
  `MAX_STRUCTURED_CHARS` (8000, rejected unread) or is not JSON (``` fences tolerated) is rejected; otherwise the schema is
  validated and any number not present in `facts` rejects it. `None` means "use the deterministic result".
* `llm.validate_tool_call(raw, tools, *, business_id, facts)`: accepted only if the reply is a JSON object of exactly
  `{"tool": <name>, "args": {...}}` within `MAX_STRUCTURED_CHARS`; `<name>` is a key of the given tool table (unknown tools
  are refused, never looked up); `args` validate against that tool's pydantic model in **strict** mode (no coercion: `"5"`
  is not `5`) with no extra fields; every business reference in `args` (`business_id`, `tenant`, `org…`) equals the
  caller's verified business; every number in `args` appears in `facts`. Anything else returns `None` and is counted as a
  rejected reply.
* `actions.propose_from_model(conn, business_id, raw, facts)`: the only door from a model's output to the action engine,
  and it opens onto a **proposal**. Tools: `propose_purchase_order` → `purchase_order_draft` (`lines: [{product_id,
  qty_milli}]`, `supplier_id?`), `propose_reminder` → `reminder` (`text`). After validation the terms are recomputed by
  `actions.normalise` from this business's records (names, units, list prices, supplier); a foreign or unknown id is
  refused. The proposal (source `detector`, detector `assistant`, rationale "Suggested by the assistant. Nothing happens
  until you approve these exact terms.") must be approved by the owner with `expected_version` and `expected_payload_hash`
  and is revalidated at approval (OPERATIONS_ENGINE.md §2). A repeat of the same suggestion returns the same open proposal
  (dedupe on the payload hash). It never executes and never commits.
* `rewrite_summary(items, provider=None) -> (lines, method)` and `RULE_METHOD` keep their contract for meeting analysis
  (meeting decisions themselves are always rule-based: `decisions_method`).

LLM classification is not implemented: intent classification is deterministic only.

## Limits

* Analytics reflect only what Kaira recorded: storefront orders, confirmed counter decisions, the stock ledger, counter
  conversations and analysed meetings. Stock edited outside the ledger is not seen by stock-out detection.
* "Why" answers report recorded changes and co-occurring facts (e.g. a driver product ran out); they are labelled as not proof.
* On the seeded demo businesses all figures are synthetic and labelled so.

## Round 7 additions (2026-11-19)
- **Decision states in answers.** A pending Kirana decision whose price was never accepted (or whose revised price is
  unaccepted) is described as "Not agreed … at the quoted ₹X", never as an agreed sale; the proactive price-anomaly
  insight uses the same wording. Conditional decisions state their true status (accepted / condition failed /
  withdrawn / not confirmed). Unclear cross-meeting withdrawals appear as "[needs clarification] …; nothing was
  withdrawn by them".
- **State guard on rephrased answers** (`reasoning._dropped_states`). If the deterministic answer labels an item
  withdrawn, replaced, no longer current, conditional, Not agreed, blocked, unverified or needs clarification, an LLM
  rephrasing that drops the label is rejected and the deterministic answer is kept.
- **Traceable figures.** Every number an answer states is listed among its figures (sales changes, decision totals and
  quantities, negotiation counts, order counts, days of cover, average discount, reorder inputs, action counts and days
  overdue); the "nothing overdue" answer cites the items it counted.
- **Refusals.** Business-changing requests phrased politely ("I want to / can we / let's … change the price",
  "withdraw the decision …") are refused like the imperative form; nothing is ever executed from a question.
- **Model loading.** Ask checks for its trained head before loading the sentence encoder; without artifacts no encoder
  is loaded (rules-only, ~57 MB process instead of ~465 MB).

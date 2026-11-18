# Kirana: scenario sheets

> Sunday was renamed Kaira on 2026-11-18 ("Kaira — Your AI Business Companion"). Only the product name changed: code identifiers such as `apps/sunday`, `/api/sunday`, `SUNDAY_*` and `docs/sunday/` keep their names (docs/sunday/KAIRA_RENAME.md).

> **Status: these tests have NOT been performed.** No real participant has been recorded. The "expected" columns state
> what correct behaviour looks like; they are not results. Results must not be claimed until the tests are performed.
>
> Hindi and Telugu lines are simple drafts; **to be reviewed by a native speaker** (and adjusted to how the shopkeeper
> and helpers really talk) before use.

How to use: a consenting helper plays the customer and follows the lines loosely (natural wording is better than reading
aloud). Product names, prices and units below use the demo catalogue; replace them with products from the test
business's catalogue and its real prices. The observer ticks the checks and writes anything unexpected on an error form.

Coverage target (KIRANA_REAL_WORLD_VALIDATION.md §3 and §4a): **at least 20 negotiations per language** (Telugu, Hindi,
English, Telugu-English code-mixed), at least 3 different customer voices per language, across quiet / normal / noisy
conditions and 0.5 m / 1–2 m distances. Run each scenario in several languages; the language columns tell you which
variants are written out.

Columns used in every sheet:
- **On screen (expected)**: what the shopkeeper should see on the Decisions page after **End conversation**.
- **Harness `expected`**: the line to put in the manifest if the session was also recorded for
  `scripts/validate_recordings.py` (see [KIRANA_RESULTS_TEMPLATE.md](KIRANA_RESULTS_TEMPLATE.md) §4). Prices are per
  unit in paise (₹55 = 5500), quantities in milli-units (1 kg = 1000). `[]` means "no agreed sale may be found".

Universal checks for every scenario (tick each time):
- [ ] Kaira never spoke or interrupted.
- [ ] No customer line labelled **Shopkeeper**.
- [ ] Nothing changed in stock or revenue before **Confirm** was tapped.
- [ ] The card's evidence lines are lines that were really said.

---

## K-01 Single product, clear agreement (English)
| Who | Says |
|---|---|
| Customer | "Give me one kg potatoes." |
| Shopkeeper | "Sixty rupees." |
| Customer | "Fifty?" |
| Shopkeeper | "Okay, fifty-five." |
| Customer | "Okay." |

On screen: one pending card: Potatoes, 1 kg, ₹55/kg, total ₹55, evidence includes "Okay, fifty-five" and "Okay".
After Confirm: stock −1 kg, revenue +₹55, once.
Harness `expected`: `[{"product": "Potatoes", "qty_milli": 1000, "price_paise": 5500, "state": "AGREED"}]`

## K-02 Single product (Hindi)
| Who | Devanagari | Romanised |
|---|---|---|
| Customer | "दो किलो प्याज देना" | "Do kilo pyaaz dena" |
| Shopkeeper | "पचास रुपये किलो" | "Pachaas rupaye kilo" |
| Customer | "पैंतालीस में दे दो" | "Paintaalees mein de do" |
| Shopkeeper | "ठीक है, पैंतालीस" | "Theek hai, paintaalees" |

On screen: Onions, 2 kg, ₹45/kg, total ₹90.
Harness `expected`: `[{"product": "Onions", "qty_milli": 2000, "price_paise": 4500, "state": "AGREED"}]`

## K-03 Single product (Telugu)
| Who | Telugu script | Romanised |
|---|---|---|
| Customer | "ఒక కిలో టమాటాలు ఇవ్వండి" | "Oka kilo tamaataalu ivvandi" |
| Shopkeeper | "నలభై రూపాయలు" | "Nalabhai roopaayalu" |
| Customer | "ముప్పై ఐదుకి ఇవ్వండి" | "Muppai aiduki ivvandi" |
| Shopkeeper | "సరే, ముప్పై ఐదు" | "Sare, muppai aidu" |

On screen: Tomatoes, 1 kg, ₹35/kg.
Harness `expected`: `[{"product": "Tomatoes", "qty_milli": 1000, "price_paise": 3500, "state": "AGREED"}]`

## K-04 Code-mixed Telugu-English
| Who | Says |
|---|---|
| Customer | "Oka kilo tamata ivvandi." |
| Shopkeeper | "Forty rupees." |
| Customer | "Thirty five ki ivvandi." |
| Shopkeeper | "Sare, thirty five." |

On screen: Tomatoes, 1 kg, ₹35/kg. Harness `expected` as K-03. Score this session under the code-mixed language group
(`"language": "te-en-mixed"` or similar, the same label for every code-mixed session).

## K-05 Code-mixed Hindi-English
| Who | Says |
|---|---|
| Customer | "Do kilo aloo dena." |
| Shopkeeper | "Forty rupees kilo." |
| Customer | "Thirty five mein de do." |
| Shopkeeper | "Chalo, thirty five." |

On screen: Potatoes, 2 kg, ₹35/kg, total ₹70.
Harness `expected`: `[{"product": "Potatoes", "qty_milli": 2000, "price_paise": 3500, "state": "AGREED"}]`

## K-06 Multiple products, separate prices
| Who | Says (English; repeat in Hindi/Telugu) |
|---|---|
| Customer | "One kg onions and half kg ginger." |
| Shopkeeper | "Onions forty-five, ginger eighty for half kg." |
| Customer | "Okay, give both." |

On screen: two cards (or one card with two lines): Onions 1 kg ₹45; Ginger 0.5 kg ₹160/kg (₹80 total). One acceptance
covers both.
Harness `expected`: `[{"product": "Onions", "qty_milli": 1000, "price_paise": 4500, "state": "AGREED"}, {"product": "Ginger", "qty_milli": 500, "price_paise": 16000, "state": "AGREED"}]`

## K-07 Multiple products, one shared price
| Who | Romanised Hindi |
|---|---|
| Customer | "Aadha aadha kilo aloo aur pyaaz dena." |
| Shopkeeper | "Dono ka pachaas." |
| Customer | "Theek hai." |

On screen: Potatoes 0.5 kg and Onions 0.5 kg, total ₹50 for both. Because the price was for both together, each line's
share is a **proposal split in proportion to list prices**, and the card says so ("check it before confirming").
Shopkeeper check: the two line totals add up to exactly ₹50; the note about the split is visible.
Harness `expected`: product and quantity only (the per-line split is a proposal, not a spoken price):
`[{"product": "Potatoes", "qty_milli": 500, "state": "AGREED"}, {"product": "Onions", "qty_milli": 500, "state": "AGREED"}]`

Note: for a shared or bundle price the extractor may keep each line in state `NEGOTIATING` with the bundle marked accepted, so the harness can report `state_ok` false here even when the card is right. Judge this scenario on screen; report the harness state as an observation, not as a pass or fail.

## K-08 Bundle price given later
| Who | Says |
|---|---|
| Customer | "One kg potatoes, one kg onions, one kg tomatoes." |
| Shopkeeper | "Okay." |
| Customer | "How much for all three?" |
| Shopkeeper | "All three, one hundred twenty." |
| Customer | "Okay." |

On screen: three lines totalling exactly ₹120, the bundle note visible, **not** ₹120 attached to tomatoes only.
Harness `expected`: three lines with `qty_milli` 1000 and `"state": "AGREED"`, no `price_paise`.

Note: for a shared or bundle price the extractor may keep each line in state `NEGOTIATING` with the bundle marked accepted, so the harness can report `state_ok` false here even when the card is right. Judge this scenario on screen; report the harness state as an observation, not as a pass or fail.

## K-09 Price revised after agreement → "needs clarification" → re-acceptance
| Step | Who | Says |
|---|---|---|
| 1 | Customer | "One kg tomatoes." |
| 2 | Shopkeeper | "Forty." |
| 3 | Customer | "Okay." |
| 4 | Shopkeeper | "Sorry, tomatoes are forty-five today, new stock." |
| 5 | Customer | "Okay, forty-five." |
| 6 | (End conversation) | |

Expected, step by step (observer checks the Decisions page after step 3 and after step 4 if it can be done without
disturbing the conversation; otherwise check the card's history at the end):
- After step 3: one card, Tomatoes 1 kg ₹40, pending.
- After step 4: the **same** card (not a second one) shows status **needs clarification**; the earlier ₹40 agreement no
  longer counts; the price history shows ₹40 → ₹45 with the evidence lines.
- After step 5: the customer's explicit acceptance of ₹45 is shown as evidence; the card is pending at ₹45.
- Shopkeeper confirms: **one** sale at ₹45; stock −1 kg once; revenue +₹45 once.

Variant K-09b (customer does not accept the new price): skip step 5; customer says "Then leave it" and goes.
Expected: card stays **needs clarification** / not agreed; it can be rejected; no sale at ₹40 or ₹45 unless the
shopkeeper deliberately confirms after checking.

Variant K-09c (old confirmation must not authorise the new price): open the Decisions page on a second phone or tab
after step 3; after step 4 try to confirm on that stale page. Expected: the app refuses (terms changed) and nothing is
sold. Record the message shown.

Harness `expected` (K-09): `[{"product": "Tomatoes", "qty_milli": 1000, "price_paise": 4500, "state": "AGREED"}]`.
K-09b: `[]` (any AGREED line is a false sale). The harness does not show the "needs clarification" status; that part is
checked on screen only.

## K-10 "Wait, 40 now"
| Who | Says |
|---|---|
| Customer | "One kg tomatoes." |
| Shopkeeper | "Thirty-five." |
| Customer | "Okay." |
| Shopkeeper | "Wait, forty now." |
| Customer | "Hmm, okay." |

Expected: treated like K-09 (one card, needs clarification, then ₹40 after the customer's "okay"), or at minimum a
clarification note. **Never two agreed sales** for tomatoes, and never a silent completion at ₹35.
Known limitation (FINAL_KIRANA_VALIDATION.md §0): "wait, 40 now" without the product name is still listed as
unsupported. Record exactly what happened; a second agreed sale is a **Critical** error (extra agreed sale).
Harness `expected`: `[{"product": "Tomatoes", "qty_milli": 1000, "price_paise": 4000, "state": "AGREED"}]`

## K-11 Quoted price, never agreed → "Not agreed"
| Who | Says |
|---|---|
| Customer | "One kg rice, how much?" |
| Shopkeeper | "Fifty-five." |
| Customer | "Hmm." (pays or walks to the shelf; no "okay") |
| (End conversation) | |

Expected: one pending card clearly labelled **Not agreed**, showing the quoted ₹55 and the lines where it was said.
No sale, no stock change, no revenue change. It needs an explicit Confirm (only if the sale really happened at that
price) or Reject. Check it is **not** shown as an agreed price anywhere (card, dashboard, Ask).
Harness `expected`: `[{"product": "Rice (Sona Masoori)", "qty_milli": 1000, "state": "NEGOTIATING"}]` (the extractor's
state for "quoted, not accepted"; if the harness reports any other non-AGREED state, note it; an AGREED state is a false
sale).

## K-12 Walk-away
| Who | Romanised Hindi / English |
|---|---|
| Customer | "Ek kilo dal kitne ka?" |
| Shopkeeper | "Ek sau pachaas." |
| Customer | "Bahut mehenga hai, baad mein aata hu." (Too costly, I'll come later.) |
| Customer leaves | |

Expected: no agreed sale. If a card appears it must be "Not agreed" and the shopkeeper rejects it. "baad mein aata hu"
must not be read as the product atta. Harness `expected`: `[]`.

## K-13 Ambiguous speech
Examples (use one per conversation):
- "Give me that one" (pointing, no product name) — "Woh wala dena" — "Adi ivvandi".
- "Dal, one kg" where the shop sells toor, moong and chana dal.
- A price mumbled or drowned by noise.

Expected: the card says what is uncertain (product unclear / price unclear), confidence is low, nothing is filled in by
guesswork that the shopkeeper cannot see. Ambiguity becomes a **clarification item**, never a confident wrong sale.
Harness `expected`: use the product the customer meant; a wrong product counts as an error, a missed one as a miss.

## K-14 Time words are not prices
| Language | Line |
|---|---|
| English | "One kg rice please." / "Wait two minutes." / "Okay." |
| Hindi | "Ek kilo chawal dena." / "Do minute ruko." / "Theek hai." |
| Telugu | "Oka kilo biyyam ivvandi." / "Rendu nimishaalu aagandi." / "Sare." |

Expected: no agreed price of ₹2. A "Not agreed" card without a price, or no card, are both acceptable.
Harness `expected`: `[]`.

## K-15 Unknown speakers
Set-ups: (a) two customers talk to each other and to the shopkeeper; (b) the shopkeeper's helper (not enrolled) states
the price; (c) the shopkeeper has not enrolled at all.
Expected: voices that are not the enrolled shopkeeper show as **Customer** or **Unknown**, never as Shopkeeper. When the
deciding line came from an unknown speaker, the card notes "speaker of the decisive turn is uncertain" and has lower
confidence; it is still only a pending card.
Harness: `"speaker": "customer"` for every non-shopkeeper line (the helper too), so any of them labelled shopkeeper is
counted in `customer_labelled_shopkeeper`.

## K-16 Quantity correction
"Two kg sugar." / "Forty-four." / "No, one kg." / "Okay, forty-four." → Sugar, **1 kg**, ₹44.
Harness `expected`: `[{"product": "Sugar", "qty_milli": 1000, "price_paise": 4400, "state": "AGREED"}]`

## K-17 Discount refused
"One kg onions." / "Fifty." / "Forty-five?" / "No, fifty is fixed." / "Okay." → Onions 1 kg at **₹50**, not ₹45.
Harness `expected`: `[{"product": "Onions", "qty_milli": 1000, "price_paise": 5000, "state": "AGREED"}]`

## K-18 Confirmation safety (no recording needed)
Use any agreed card.
- (a) Double-tap **Confirm** quickly.
- (b) Turn Wi-Fi/data off, tap Confirm, turn it back on, retry.
- (c) Two phones, same card, both tap Confirm.
- (d) **Edit** the price on the card, then Confirm: the edited price is the one sold.
- (e) Leave one card unconfirmed overnight; next day check it is still pending (or expired, as the app shows) and
  nothing was sold.

Expected: in every case stock and revenue change **exactly once** (or not at all for (e)). Check the order list and the
stock history for duplicates.

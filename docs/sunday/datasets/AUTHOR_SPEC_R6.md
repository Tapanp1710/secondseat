# Evaluation author specification (round 6)

You write SYNTHETIC evaluation data for **Kaira**, "Your AI Business Companion", an ambient assistant for two demo
businesses:
- **Kirana**: a small Indian grocery shop. Kaira silently listens to counter negotiations between a customer (C) and the
  shopkeeper (S); the owner later reviews pending decisions and asks Kaira questions.
- **WovenWhale**: an Indian handloom/apparel D2C brand. Kaira listens to team meetings and extracts decisions, action
  items, owners, deadlines, blockers and open questions; the founder asks Kaira questions.

Independence rules: do not read any file under `apps/`, `database/`, `docs/`, any test, or any fixture or evaluation set
(anything named `*blind*`, `*dev*`, `*holdout*`, `*eval*`, `*.json`/`*.txt` data files). The only project file you may
read is `scripts/seed_sunday.py`, and only its data block (businesses, users, KIRANA catalogue with SKU/name/unit/list
price and aliases, WOVENWHALE products, suppliers, people). Write everything new; vary vocabulary, sentence structure,
register and length. Real Indian shops and teams talk messily: fillers, interruptions, half sentences, shorthand,
code-switching mid-sentence, people talking over each other, noise ("[inaudible]"), incomplete words. Everything is
fictional; no real people's data. Output files must be UTF-8 with LF line endings.

## 1. Meetings file (JSON)

```
{"_comment": "...author, synthetic, conventions...",
 "meetings": [
  {"id": "<prefix>m01", "lang": "en" | "hi-en" | "te-en", "date": "YYYY-MM-DD", "title": "...",
   "utterances": [["<speaker name or null>", "<text>"], ...],          # numbered from 1 in order
   "truth": {
     "decisions": [<u>, ...],              # UNCONDITIONAL decisions current at the END of the meeting
     "decisions_optional": [<u>, ...],     # genuinely borderline: acceptable either way
     "reversed": [<u>, ...],               # decisions made earlier and later withdrawn/reversed/superseded
     "conditional": [{"u": <u>, "condition": "<condition verbatim from the text>"}],
     "actions": [{"u": <u>, "owner": "<name or null>", "due": "YYYY-MM-DD or null", "due_text": "<relative expression or null>"}],
     "actions_optional": [ ...same shape... ],
     "blockers": [{"u": <u>, "blocks": <u of the action/decision it blocks or null>, "text": "<what it waits on>"}],
     "open_questions": [<u>, ...],
     "questions_optional": [<u>, ...]
   },
   "decision_alt": {"<labelled u>": <alternative u>},
   "hard_negatives": ["<short note on lines that look like decisions/actions but are not>"]
  }]}
```
`lang`: "en" Indian English; "hi-en" Hindi in any mix (romanised Hinglish or Devanagari, code-switched); "te-en" Telugu
in any mix (romanised or Telugu script, code-switched). Use the speaker's name for every line; use null only for a line
whose speaker is genuinely unknown (an unidentified voice on a call, "[someone]").

Labelling conventions:
- **Decision**: a choice the group commits to. An agreement to another person's proposal is labelled on the AGREEMENT
  utterance, with the proposal line in `decision_alt`. Not decisions: proposals nobody accepts, discussion, questions,
  reported speech ("Rohit said we should..."), hypotheticals, jokes, hopes, opinions, meeting logistics, status updates.
- **Revision** ("make it 21 days instead of 30") by someone entitled to decide: the revision utterance is the current
  decision; the earlier decision utterance goes in `reversed`.
- **Withdrawal/reversal**: the earlier decision goes in `reversed`; if the withdrawal itself states a new current
  policy, that utterance is a decision.
- **Conditional decision** ("If the samples look good, we're going with Jaipur"): label in `conditional` with the
  condition text, NOT in `decisions`. Never assume the condition was met. Only if later in the same meeting someone
  explicitly states the condition IS met and the commitment stands, label that later utterance as a decision. A
  statement about something else that merely shares words with the condition does not meet it.
- **Action item**: a task someone is asked to do or commits to do. `owner` only when the task is explicitly assigned to
  or taken by a named person (the speaker's own "I'll send it" → the speaker). Never infer an owner from who spoke
  most or who attended. `due` only for an exact date or a day that pins one ("Friday" → that Friday after the meeting
  date, "kal" → next day, "by the 28th"). **Vague or relative expressions ("next week", "agle hafte", "soon", "end of
  month", "jaldi", "vachhe vaaram") get `due: null` and the expression in `due_text`.** A task of a decision that is
  later withdrawn is not an action. Tasks inside a conditional decision are not actions.
- **Blocker/dependency**: an utterance stating that a task or decision cannot proceed until something else happens
  ("we can't launch until the fabric arrives", "PO tab tak nahi jayega jab tak budget approve na ho").
- **Open question**: a genuine business question still unanswered at the end of the meeting.

## 2. Negotiations file (text)

```
# header comments
## <id> <short description> | <lang> | ended=<true|false>
C: <customer line>
S: <shopkeeper line>
U@<0.0-1.0>: <a line whose speaker could not be identified, with that confidence>
expect: <SKU> <STATE> [qty=<milli-units>] [unit=<paise per catalogue unit>] [total=<paise>] [decision=yes|no]
expect: none
unresolved: <n>
```
- `lang`: en, hi (Devanagari), hi-rom, te (Telugu script), te-rom, mix.
- One `expect` line per product discussed. qty in thousandths of the catalogue unit (1 kg = 1000, 500 g = 500, one
  packet = 1000 for a piece/pack unit). unit = agreed price in paise per catalogue unit; total = agreed total in paise.
- STATE: AGREED (the CUSTOMER (C) and shopkeeper (S) explicitly agreed exact terms for THAT product), NEGOTIATING
  (discussed but not agreed, or agreement not established), CANCELLED (withdrawn for that product).
- `decision=yes` when a pending decision for the owner should exist: any AGREED line, an unagreed quoted price at the
  end of the conversation, and an agreement that could not be established (see rules).
- Rules (the owner's policy):
  1. A quoted price never agreed by the end → NEGOTIATING decision=yes (no unit/total).
  2. A price changed after agreement → NEGOTIATING decision=yes (no unit) until the CUSTOMER explicitly accepts the new
     price; then AGREED at the new price (still one line).
  3. "Wait, 40 now" without naming a product applies only when exactly one product is under discussion; with several,
     nothing changes and `unresolved: 1`.
  4. Agreement is not handing over: never COMPLETED.
  5. A bundle price ("both for 100") → NEGOTIATING decision=yes for each product; no per-product split is invented.
  6. **An unidentified voice (U@) can never establish acceptance**: if the only acceptance comes from U@, the product is
     NEGOTIATING decision=yes (no unit), and the U@ line counts in `unresolved`.
  7. **A discount request ("thoda kam karo", "konchem tagginchandi") is not an acceptance. A counteroffer is not an
     accepted price.**
  8. **A generic "ok"/"done"/"theek hai"/"sare" accepts only the offer(s) in the shopkeeper turn it directly answers.**
     Products whose prices were settled or pending in earlier turns are not accepted by it.
  9. A price stated for one product never applies to another product. A bulk statement ("5 kilo lete ho toh 52")
     is per unit unless the words make it a total ("5 kilo ka 260", "sab milake 260").
  10. Corrections ("nahi nahi, 2 kilo") replace the earlier value; cancellations ("rehne do", "vaddu", "leave it")
      cancel only the product they refer to.
- `unresolved: n` = number of price/quantity/acceptance mentions that cannot be tied to a product or speaker safely.

## 3. Questions file (JSON list)

`[{"id": "...", "family": "en|hi-deva|hi-rom|mix|te-rom|te-tel", "business": "kirana|wovenwhale", "question": "...",
"intent": "<one of below>", "scope": "business|general|personal|other_business|other_entity|ambiguous|unsupported",
"english": "<gloss>"}]`

Business intents (scope "business"):
- `sales_change`: sales/revenue/takings amounts or changes over a period.
- `unavailable_demand`: things customers asked for that the shop did not have.
- `reorder`: what to order/restock and how much.
- `negotiators`: customers who bargain most, discounts given.
- `past_decisions`: decisions made or rejected in a period.
- `recurring_problems`: problems that keep happening.
- `attention_today`: what needs the owner's attention today.
- `product_question`: price/stock/details of a NAMED product of this business.
- `meeting_question`: what a meeting decided/assigned, who owns a task, what someone must do by when.
Non-business (intent `clarify`, with the scope saying why):
- `general`: general knowledge, news, weather, cricket, recipes, maths ("how to make dal makhani").
- `personal`: the owner's personal life or money (income tax, personal loan, credit card, family).
- `other_business`: another shop/company's figures ("how much did the shop next door sell", "DMart prices").
- `other_entity`: other people or organisations unrelated to this business's records ("what did the minister decide").
- `ambiguous`: nothing identifiable to refer to ("how much is that one?", "did he agree?").
- `unsupported`: requests Kaira cannot do ("send a WhatsApp to all customers", "book a train ticket", "change the price
  of sugar to 50" — Kaira never changes records from a question).
Include adversarial items: product names inside unrelated questions ("dal makhani recipe"), neighbouring shops,
misleading context, business words in personal questions. Roughly 25% of questions should be non-business, spread
across the six scopes.

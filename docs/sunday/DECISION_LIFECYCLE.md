# Decision lifecycle (Kirana and WovenWhale)

Round 7. One table per domain, matching the code (`apps/api/secondseat/sunday/decisions.py`, `conversations.py`,
`conditional.py`, `privacy.py`, `memory_engine.py`) and the tests that prove it
(`apps/api/tests/test_sunday_r7_lifecycle.py` plus the earlier suites named per row). Every transition is deterministic:
no model and no LLM output ever moves a decision. "Evidence" is what the audit row records.

## 1. Kirana sale decisions (`sd.decisions`, audit `sd.decision_events`, append-only by trigger)

`status` ∈ pending, deferred, needs_clarification (the three OPEN states), confirmed, rejected, stale (`superseded` is
allowed by the schema but no code path writes it). `agreement` ∈ agreed, not_agreed ("Not agreed"), revised_unaccepted.
`version` increases on every change of terms or agreement; every approval carries `expected_version`.

| From → to | Trigger | Audit event (evidence) | Effect on sale / stock / revenue |
|---|---|---|---|
| (none) → pending, agreed | customer accepted a price (negotiation AGREED) | `created` (confidence, list price) + decision `evidence` = utterance ids and quotes | none |
| (none) → pending, not_agreed | conversation ended with a quoted, unaccepted price (owner decision 1) | `created` (agreement not_agreed) | none |
| pending → needs_clarification, revised_unaccepted (version+1) | price revised after agreement (owner decision 2) | `price_revised` (old and new price, revising utterance id, evidence ids) | none; every earlier approval/version refused (409) |
| needs_clarification, revised_unaccepted → pending, agreed (version+1) | the CUSTOMER accepts the new price (an unidentified voice never does) | `revision_accepted` (`accepted_utterance_id`) | none |
| open → needs_clarification, not_agreed (version+1) | customer withdrew / left / out of stock (negotiation CANCELLED) | `updated_by_conversation` with `withdrawn: true`, reason, withdrawing `utterance_id`; once per withdrawal | none; later speech does not re-agree it; the owner may record it only with the exact terms |
| open → open (terms changed, version+1) | new speech changed product/qty/price | `updated_by_conversation` (from / to terms) | none |
| open → open (version+1) | owner edit | `edited` (actor, key) — later speech never overwrites an owner's terms | none |
| open → deferred | owner (or the shopkeeper's confident spoken "not now") | `deferred` (actor or `by_voice` + utterance id) | none |
| open → needs_clarification | owner asks | `clarification_requested` (actor, note) | none |
| open → confirmed | owner `confirm` with key + `expected_version` (+ exact terms when not agreed) | `confirmed` (actor, key, version, terms, list price) | one order, order item, stock movement, revenue — in one transaction |
| open → rejected | owner `reject`, or conversation redacted (consent withdrawn) | `rejected` (actor, reason; `by: consent_withdrawal` for redaction) | none |
| open → stale | confirm/edit found it older than 48 h, product inactive, list price changed, or stock short | `stale` (reason, refused request's key) | none |
| confirmed → confirmed | a revision heard after the sale | `revised_after_completion` (utterance id), once per revising line | never re-executed |

Idempotency: utterances by `(conversation, client_key)`; negotiations by extractor key; one open decision per negotiation
(locked, re-checked after the lock); every owner action by idempotency key (same key → original outcome, other key on
a confirmed decision → 409 `already_applied`); the order key is `decision:<id>`. Redaction is once per conversation.
Memory extraction is idempotent per source.

## 2. WovenWhale meeting outputs (`sd.meeting_outputs`)

Outputs are a deterministic projection of the append-only transcript: each analysis replaces the meeting's rows (its
`generation` increases); the utterances, which are the record, are never changed except by redaction/retention. History
is kept as rows with a status, never by deletion: a reversed decision stays as `withdrawn_decision`.

| Kind | Status | Meaning / transition | Evidence columns |
|---|---|---|---|
| proposal | proposed / rejected | suggested, never a fact; rejected by a later line | `ref_utterance_id` (rejecting line) |
| decision | accepted | current decision (agreement / explicit decision; ratifier kept) | `utterance_id`, `ref_utterance_id`, `evidence_utterance_ids` |
| withdrawn_decision | withdrawn / superseded | accepted, then withdrawn or replaced in the same meeting, or by a LATER meeting (§3) | `superseded_by_utterance_id` |
| disputed_decision | needs_clarification | agreed terms corrected by someone else, not confirmed | `ref_utterance_id` |
| conditional_decision | conditional → accepted / condition_failed / withdrawn / needs_clarification | never current until the condition is confirmed; accepted only with a line stating the condition met AND a commitment (same or later meeting) | `condition_text`, `condition_evidence_utterance_id`, `resolved_by_utterance_id` |
| action_item | open / blocked / cancelled | blocked while its conditional decision is unconfirmed or a blocker holds it; open when confirmed; cancelled when the condition fails or it is withdrawn. Blocked and cancelled items are never listed as open and never overdue (only a stated date can be overdue) | `depends_on_utterance_id`, `ref_utterance_id` |
| blocker | — | what a task waits on | `ref_utterance_id` (blocked line) |
| withdrawal | withdrawn / superseded / needs_clarification | a later meeting's line linked to an earlier meeting's decision (§3) | `supersedes_utterance_id`, `evidence_utterance_ids`, `clarification` |
| condition_resolution | accepted / condition_failed / withdrawn / needs_clarification | a later meeting's line settling an earlier conditional decision | `supersedes_utterance_id` (target), `condition_evidence_utterance_id` |

"Completed" does not exist for meeting outputs: there is no completion tracking of action items (Not implemented).

## 3. Cross-meeting follow-ups

A later meeting changes an earlier meeting's decision only through a stored, evidence-carrying link, re-derived on every
analysis (`_reconcile_across`, `_reconcile_conditionals`; idempotent in any analysis order):

* **revise**: a decision of the later meeting that states a change (`change`: "instead of", "switch to", ...) supersedes
  the earlier CURRENT decision sharing the most topic words (≥ 2).
* **withdraw**: a withdrawal line with no target in its own meeting withdraws that earlier decision (or, if none, an earlier
  conditional decision).
* **R7 — unambiguous only**: if two or more earlier decisions share the same highest number of topic words and are not
  restatements of each other, the line names none of them: nothing is changed and a `withdrawal` row with status
  `needs_clarification` lists the candidates (`evidence_utterance_ids` after the line itself) and the reason
  (`clarification`). Tied decisions whose topic words are nested (the same decision restated in a later meeting, "...
  with Delhivery, as planned") are one decision: all copies are superseded/withdrawn (round 6 changed only the latest
  copy and left the older one current). The same tie rule applies to withdrawing earlier conditional decisions.
* **confirm**: a restatement changes nothing (both stay current; Ask lists them with dates). A conditional decision is
  accepted by a later meeting only under the cross-meeting evidence rule (`conditional.resolve_stored`); R7: it is then
  listed by memory search as a current `decision` with `condition_met` (round 6 dropped it from search entirely).
* **mention**: no change.
* **redaction**: a redacted meeting is never evidence again. A conditional decision it confirmed goes back to
  `conditional` and its tasks to `blocked`. A decision it withdrew stays withdrawn (a dropped decision is never revived on
  missing evidence); a redacted meeting's own decisions keep the state they had.

Memory: a withdrawn/superseded earlier decision's machine-extracted memory is marked `outdated` (audited) when the later
meeting is extracted; Ask, insights and memory search list only current decisions as decisions.

## 4. Known limits (round 7)

* dev18 (development): 0/7 `cross_meeting` entries produce a link, before and after R7 — the withdraw and revise lines
  yield no candidate in `meeting_extract` (strict xfails in the R7 test file), and one conditional confirmation is an
  evidence-matching abstention (stays conditional).
* A decision revived because the later meeting's re-analysis dropped the link keeps its memory `outdated` (the memory
  store never resurrects a retired fact from the same source); the decision itself is current again in insights/Ask.
* Ask's "latest meeting" and "history" listings (`reasoning.py`) still omit a conditional decision accepted by a later
  meeting; the topical path (memory search) shows it.

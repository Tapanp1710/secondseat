# Kaira business memory engine

> Sunday was renamed Kaira on 2026-11-18 ("Kaira — Your AI Business Companion"). Only the product name changed: code identifiers such as `apps/sunday`, `/api/sunday`, `SUNDAY_*` and `docs/sunday/` keep their names (docs/sunday/KAIRA_RENAME.md).

Persistent, searchable, per-business memory. Migration `database/migrations/0025_sunday_memory.sql`, engine
`apps/api/secondseat/sunday/memory_engine.py`, routes `apps/api/secondseat/routers/sunday_memory.py`, tests
`apps/api/tests/test_sunday_memory_engine.py` (+ the isolation matrix in `test_sunday_isolation.py`).

The older ranked meeting search (`GET /api/sunday/b/{biz}/memory`, `conversations.memory`) is unchanged.

## Data model

`sd.memories` — one short fact about one business.

| column | meaning |
|---|---|
| `business_id` | `sd.businesses.id` (text slug). Every query is scoped by it. |
| `kind` | customer_preference, negotiation_outcome, supplier, owner_decision, transaction, inventory_change, operational_issue, recurring_problem, approved_recommendation, decision_outcome, meeting, note |
| `subject`, `content` | short subject (product / customer / supplier / meeting title, ≤200) and the fact (≤4000) |
| `status` | `verified` (a person confirmed it, or a recorded system fact: an order, a decided decision), `user_provided` (a person told Kaira, or said it explicitly in a meeting), `inferred` (rule-extracted from a transcript), `hypothesis` (weak inference), `outdated` |
| `confidence` | 0..1 |
| `source_type`, `source_id`, `source_label` | provenance of the first observation: conversation / utterance / decision / order / meeting / action / user / system |
| `observed_at`, `valid_until` | when it was observed; optional expiry. A memory past `valid_until` is treated as outdated everywhere. |
| `dedupe_key` | sha256(kind, normalised subject, normalised content); unique per business among non-outdated rows |
| `times_seen`, `last_seen_at` | how often (from distinct sources) the fact was observed |
| `superseded_by` | an expired memory re-observed from a new source points to the fresh row |
| `created_by` | user (uuid) for user-provided memories |
| `search` | generated `tsvector` with the `simple` config (no stemming: Hindi, Telugu and English tokens all index) |

`sd.memory_events` — append-only audit (trigger-enforced): `created`, `updated` (status upgraded), `seen_again`,
`verified`, `outdated`, `expired`, with actor and `detail.source` (`<source_type>:<source_id>`) for every sighting.

Grants (`ss_api`): select/insert on both tables; update only on `status, confidence, times_seen, last_seen_at,
valid_until, superseded_by, source_label, updated_at`; no delete (and a delete trigger). RLS enabled with the same
policies as 0021. `pg_trgm` is created in schema `extensions` for subject similarity. No embeddings (no pgvector).

## Rules

* **Tenancy.** Routes take the business from `core.member()` (server-side membership). Another business's memory id is a
  404 identical to a nonexistent id. Extraction functions only read rows of the given business.
* **Idempotency.** `remember` with the same fact returns the existing memory. The same `(source_type, source_id)` seen
  again changes nothing (`outcome: unchanged`), so every `extract_*` is safe to re-run. A new source increments
  `times_seen` (`seen_again`).
* **Status only rises with evidence.** A repeat never downgrades `verified`/`user_provided`. Repeated inferences stay
  `inferred` (confidence capped at 0.9). Only a person (`mark`) or an explicitly verified source (a confirmed decision, an
  order) writes `verified`; the upgrade is audited as `updated`.
* **Outdated is sticky for its sources.** A memory a person marked outdated (or that expired) is not resurrected by
  re-running extraction over the same source; a genuinely new observation creates a fresh row.
* **Untrusted text.** Transcript text is stored verbatim as quoted content and returned as data. Nothing in the engine
  interprets it. Consumers that place memories in an LLM prompt must present them as quoted data with their citation.
* **No commits inside the engine.** Callers (routes, the job queue) commit their unit of work.

## Python API (`secondseat.sunday.memory_engine`)

Business ids are text slugs (`'kirana'`); user ids are uuid strings.

```python
remember(conn, business_id, *, kind, subject, content, status, confidence, source_type, source_id,
         source_label=None, observed_at=None, valid_days=None, created_by=None) -> dict   # + "outcome"
search_memories(conn, business_id, query, *, limit=8, kinds=None, include_outdated=False) -> list[dict]  # + "score"
context_for(conn, business_id, task, *, subject=None, limit=8) -> list[dict]          # + "score", "reason", "citation"
extract_from_conversation(conn, business_id, conversation_id) -> int
extract_from_decision(conn, business_id, decision_id) -> int
extract_from_meeting(conn, business_id, conversation_id) -> int
extract_from_order(conn, business_id, order_id) -> int
extract_recent(conn, business_id, *, conversations=20, decisions=50, orders=30) -> int
mark(conn, business_id, memory_id, status, user_id) -> dict      # status: verified | outdated
expire_stale(conn, business_id=None) -> int
```

Ranking (`search_memories`): candidates match the `simple` tsquery (prefix), a substring of any query token, or subject
trigram similarity > 0.3. Score = text relevance (token coverage, `ts_rank_cd`, subject similarity, exact subject phrase)
+ recency (half-life 30 days on `last_seen_at`) + confidence + status weight (verified 1.0, user_provided 0.9,
inferred 0.6, hypothesis 0.3, outdated 0) + a small log bonus for `times_seen`.

### What extraction writes

| source | memory |
|---|---|
| counter negotiation AGREED / COMPLETED | `negotiation_outcome`, inferred: "Agreed 1 kg of Potatoes at ₹55/kg (list …)" |
| counter negotiation REJECTED | `negotiation_outcome`, inferred: no deal, last offers |
| "not available" / out-of-stock reply | `operational_issue`, inferred; after 3 distinct conversations also a `recurring_problem` |
| customer asks for a product not in the catalogue | `operational_issue`, hypothesis, quoting the heard text (as data) |
| decision confirmed | `owner_decision` verified (notes owner corrections), `decision_outcome` verified (order #), and the same `negotiation_outcome` wording as verified (upgrades the inferred one) |
| decision rejected | `owner_decision` verified with the reason given |
| decision stale | `decision_outcome` verified with the reason |
| meeting decision (only `accepted`, current ones: output kind `decision`) / open action item (not `cancelled`), latest analysis generation | `meeting`, inferred; `user_provided` when the evidence utterance states it explicitly ("we decided", "final", "agreed"; for actions also an owner named/speaking). Never `verified` automatically. Proposals, rejected proposals, withdrawn, superseded and disputed decisions and withdrawal lines are never extracted |
| completed order | `transaction` verified; for a named customer, one `customer_preference` (inferred) per product |

When extraction runs (jobs.py, docs/sunday/OPERATIONS_ENGINE.md): events queue it in the same transaction — order created,
conversation ended, decision confirmed, decision **rejected or stale** (`decision_closed`), meeting analysed (once per
analysis **generation**, so a re-analysis is extracted again). The `memory.sweep` catches up on the last 2 days, including
rejected/stale decisions and the latest meeting generation. Each extraction is queued once per key, but a key whose job
died can be queued again.

## Meeting decisions: only current ones are facts (round 3)

Meeting outputs have a lifecycle (migration 0034; API.md "Meetings"): only `accepted` decisions are current. The memory
engine follows it (`extract_from_meeting`; test `test_only_current_accepted_meeting_decisions_become_facts_and_withdrawn_ones_are_outdated_with_audit`
in `test_sunday_r3_ai.py`):

* **Only current accepted decisions become memories.** A proposal, a rejected proposal, a decision withdrawn or superseded
  in the same meeting, a disputed decision (`needs_clarification`) and a cancelled action item are never extracted.
* **Same-meeting re-analysis.** A re-analysis that no longer yields a decision or action (withdrawn, corrected,
  re-attributed) marks the memory an earlier generation of this meeting wrote `outdated`, with a `memory_events` row
  (`outdated`, reason "no longer in the meeting's latest analysis", `generation`). History is kept: nothing is deleted.
* **Cross-meeting supersession.** A later meeting supersedes an earlier meeting's decision only explicitly (change wording
  such as "switching … instead of …", or a withdrawal line, sharing at least two topic words with the earlier decision);
  a later decision that merely differs leaves both current. When the later meeting's analysis is extracted, the memory
  whose only source is the earlier decision's line becomes `outdated` with an audit event (reason "superseded by a later
  meeting" / "withdrawn by a later meeting", `by: meeting:<later conversation id>`). If the later meeting is re-analysed and
  the link disappears, the earlier decision is current again in the meeting outputs, but its outdated memory is **not**
  restored (outdated is sticky for a source; see Rules); a person can add it again as a note.
* **Only machine-extracted memories are retired.** Both rules above touch only memories with status `user_provided`,
  `inferred` or `hypothesis` whose every recorded source is that meeting / that line; memories seen from other sources
  are left alone. **A `verified` memory (one a person verified) is never retired by re-analysis or by a later meeting**:
  it stays a fact until a person marks it outdated. This is the current product rule and it is awaiting the owner's
  decision (whether a later meeting's explicit change should also retire, or only flag, a person-verified memory); until
  then a verified memory and a newer meeting decision can disagree. Ask's conflict rule (newest confirmed note wins, the
  older is shown unverified) covers only single-value kinds (supplier, customer preference, approved recommendation,
  note), not `meeting` memories, so such a disagreement is not flagged automatically; meeting answers themselves read the
  current meeting outputs, not memories.
* **Redaction (consent withdrawn, `POST /b/{biz}/conversations/{cid}/redact`, `sunday/privacy.py`).** Every memory whose
  ONLY sources are the redacted conversation (its utterances, its meeting lines, its decisions) is marked `outdated`
  **whatever its status, `verified` included**, its content is replaced by the removal marker, quoting subject / label text
  is masked, and an `outdated` event records `reason: "consent withdrawn"`, the previous status and `by:
  "consent_withdrawal"`. A memory that also has other sources keeps its status; only the quoted words of the redacted
  conversation are masked in it and in its events. A redacted conversation is never a memory source again (extraction
  skips it). Transcript retention (`SUNDAY_TRANSCRIPT_RETENTION_DAYS`) does not change memories.

## HTTP routes (prefix `/api/sunday`)

| method | path | who | body / query | response |
|---|---|---|---|---|
| GET | `/b/{biz}/memories` | member | `q` (≤200), `kind`, `status`, `limit` 1..200 | `{items: [{id, kind, subject, content, status, confidence, source_type, source_id, source_label, observed_at, valid_until, times_seen, created_at, updated_at}], data_label}` — outdated/expired excluded unless `status=outdated` |
| POST | `/b/{biz}/memories` | member | `{kind="note", subject 1..200, content 1..2000, valid_days?}` | the memory (`user_provided`) + `outcome` |
| POST | `/b/{biz}/memories/{id}/verify` | owner | — | the memory; 409 `outdated` if it is outdated |
| POST | `/b/{biz}/memories/{id}/outdated` | owner | — | the memory |
| POST | `/b/{biz}/memories/extract` | owner | — | `{written, expired}`: expires stale memories, then bounded extraction over the 20 latest conversations, 50 latest decided decisions and 30 latest orders |

Errors follow the API's envelope: 401 unauthenticated, 403 `forbidden` (staff on owner-only), 404 `not_found`
(unknown or foreign business / memory), 422 `invalid_request`, 429 `rate_limited`.

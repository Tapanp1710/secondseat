# Sunday: final acceptance matrix

Date 2026-11-17, after round 3. Every feature has exactly one classification:

| Classification | Meaning |
|---|---|
| **Locally verified** | Implemented and locally verified: automated tests on an isolated local stack (real Postgres, real HTTP, production web build) prove the behaviour |
| **Synthetically validated** | Implemented and synthetically validated: works, and its accuracy has been measured only on synthetic text or speech |
| **Externally unverified** | Implemented but externally unverified: built and tested with mocks or stubs; the real external service or environment has never been used |
| **Partial** | Partially implemented: works, with a stated measured gap |
| **Not implemented** | |
| **Blocked by owner** | Blocked by owner input: cannot proceed without an account, a key, consent or approval |

Synthetic and real-world validation are never combined: **no feature has real-world evidence**. Accuracy figures below
come from the round-3 blind set (written by an outside author who never read the code) unless stated otherwise.

## Platform and security

| Feature | Classification |
|---|---|
| Login; session cookie (HttpOnly, Secure, SameSite=Lax, host-only); HS256 only | Locally verified |
| Logout revokes the session server-side (migration 0036) | Locally verified |
| Per-account sign-in throttle (not bypassable by rotating X-Forwarded-For) | Locally verified |
| Cross-site state-changing requests refused (Sec-Fetch-Site) plus SameSite | Locally verified |
| Tenant isolation on every route (paths and bodies) and database row-level security | Locally verified |
| Owner / staff roles (owner-only routes) | Locally verified (API); browser check uses a simulated staff role (no staff demo account) |
| Request-size limit: 1 MiB default, audio/import exceptions, 25 MB upload limit, JSON 413 that real clients receive | Locally verified |
| Safe logging (no transcripts, credentials, tokens, SQL parameters, query strings; log lines cannot be forged) | Locally verified |
| NUL characters give 422, not 500 | Locally verified |
| Security headers (API: CSP default-src 'none'; web: nosniff, frame DENY, Referrer-Policy, Permissions-Policy, HSTS) | Locally verified |
| Consent-withdrawal redaction of one conversation (owner only, audited, idempotent; business records unchanged) | Locally verified |
| Retention job also removes decision-evidence quotes | Locally verified |
| No raw audio persisted anywhere | Locally verified |
| Dependency audit (npm production dependencies: 0 advisories; requirements.txt: 0; dev tooling: pytest and setuptools advisories, not upgraded) | Locally verified |
| Formal penetration test | Not implemented |
| Hosted deployment, CI visibility | Blocked by owner |

## Kirana

| Feature | Classification |
|---|---|
| Microphone capture, chunk ordering, quiet-counter resume, network recovery, resource cleanup | Locally verified (browser tests with synthesised speech) |
| Anti-aliased 16 kHz resampling (server and browser) | Synthetically validated (tones: ≥ 75 dB stop-band attenuation, ≤ 0.01 dB in-band) |
| Local transcription (faster-whisper) | Synthetically validated (synthesised speech) |
| Sarvam Saaras v4 transcription and diarisation | Externally unverified (mocks only); live testing Blocked by owner (key) |
| Speaker identification (enrolled shopkeeper) | Synthetically validated (synthetic voices only) |
| Unknown speakers never guessed | Locally verified |
| Product, quantity, price, counteroffer, bundle, distributive and multilingual negotiation | Partial: blind 22/25; development fixtures 121/121 |
| Not agreed decisions (owner decision 1) | Locally verified |
| Revised price → needs clarification → customer acceptance → confirm (owner decision 2) | Locally verified |
| Product-less revision ("wait, 40 now") only with one product in context | Locally verified |
| Withdrawal after agreement | Locally verified |
| Exact-terms confirm; old approvals refused; exactly-once under concurrency; idempotent retries | Locally verified |
| Sale → order, stock movement, revenue, history reconcile | Locally verified |
| Sunday never speaks at the counter | Locally verified |
| Real shop accuracy | Blocked by owner (consenting participants) |

## WovenWhale meetings

| Feature | Classification |
|---|---|
| Upload, live chunks, typed lines; audio validation; failed transcription creates nothing | Locally verified |
| Speaker attribution never invented ("Unknown speaker" without verified separation) | Locally verified |
| Decision lifecycle (proposed/accepted/rejected/withdrawn/superseded/needs clarification), evidence, relationships, cross-meeting supersession | Locally verified (storage, API, UI) |
| Decision extraction accuracy | Partial: blind P 0.917 / R 0.647 (target R 0.80 not met); 1 withdrawn decision still current |
| Action items | Synthetically validated: blind P 1.000 / R 0.931 |
| Owners and deadlines never invented | Synthetically validated: 0 on every set |
| Open questions vs commitments | Synthetically validated: blind P 0.90 / R 0.818 |
| Current-only retrieval in Ask, memory, overdue actions and reports | Locally verified |
| Meeting search isolated across businesses and meetings | Locally verified |
| Real meeting accuracy | Blocked by owner (consenting participants) |

## Ask Sunday, memory and actions

| Feature | Classification |
|---|---|
| The nine owner questions answered from SQL with IST windows and same-business sources | Locally verified |
| Hindi/Telugu/English/code-mixed routing with language identification, confidence and clarification | Partial: blind 150/160 (93.75%; target 95% not met); 4 confidently wrong |
| Out-of-scope questions get unknown or clarify, not a business intent | Locally verified (curated list) |
| Ask is read-only; clarification never mutates or calls an LLM | Locally verified |
| Contradictory memories surfaced; history vs current with dates and sources; tenant-isolated retrieval | Locally verified |
| Malformed or ungrounded LLM output rejected (invented numbers, ids, names, action claims, JSON/tool-call text, oversize) | Locally verified (stub LLM) |
| Model suggestions become proposals only; owner approval with matching version and hash | Locally verified (stub); not wired to a live model |
| Real LLM providers | Externally unverified (optional); live testing Blocked by owner (key) |
| Stale proposals revalidated at approval (409 stale) | Locally verified |

## Inventory and reorder

| Feature | Classification |
|---|---|
| One reorder calculation for Insights, Ask, PO proposals and approval revalidation (14 days, 2× level, configurable, pack sizes, explained, history fallback) | Locally verified (both businesses, every surface, before and after sale and restock; 8,400-case property grid) |
| Confirmed incoming stock and reservations | Locally verified as explicit inputs that are always 0 (Sunday has neither) |

## Automation

| Feature | Classification |
|---|---|
| Worker modes, scheduler slots, cron endpoint | Locally verified |
| Bounded retries with backoff, dead-letter, redacted errors and logs | Locally verified |
| Fault injection at every job stage (real worker processes killed mid-run): no duplicate reports, notifications, purchase orders or actions | Locally verified |
| Transient database errors retried, then terminally failed | Locally verified |
| Daily report retry, one report per business-day, original IST date | Locally verified |
| Hosted scheduler (GitHub Actions on `main`) | Blocked by owner |

## Interface (Sunday web and SecondSeat web)

| Feature | Classification |
|---|---|
| Not agreed / needs clarification / price history / revision_not_accepted shown; displayed terms equal approved terms | Locally verified (browser) |
| Meeting lifecycle, relationships and timestamped evidence | Locally verified (browser) |
| Ask clarification options as buttons; language label; evidence | Locally verified (browser) |
| Reorder explanation; product and business reorder settings | Locally verified (browser) |
| Consent-withdrawal removal UI (owner only) | Locally verified (owner); staff hiding checked with a simulated role |
| IST dates, ₹ with Indian grouping, Unknown speaker, long transcripts, duplicate-submission guards, 375 px, accessibility basics | Locally verified (unit tests and browser) |
| SecondSeat web audit fixes | Locally verified (unit tests and build; no browser run) |

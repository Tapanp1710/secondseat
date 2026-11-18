# Kaira: final acceptance matrix

> Sunday was renamed Kaira on 2026-11-18 ("Kaira — Your AI Business Companion"). Only the product name changed: code identifiers such as `apps/sunday`, `/api/sunday`, `SUNDAY_*` and `docs/sunday/` keep their names (docs/sunday/KAIRA_RENAME.md).

Date 2026-11-18, after round 6 (Kaira: generalisation, intelligence quality and product identity). Every feature has exactly one classification:

| Classification | Meaning |
|---|---|
| **Locally verified** | Implemented and locally verified: automated tests on an isolated local stack (real Postgres, real HTTP, production web build) prove the behaviour |
| **Synthetically validated** | Implemented and synthetically validated: works, and its accuracy has been measured only on synthetic text or speech |
| **Externally unverified** | Implemented but externally unverified: built and tested with mocks or stubs; the real external service or environment has never been used |
| **Partial** | Partially implemented: works, with a stated measured gap |
| **Not implemented** | |
| **Blocked by owner** | Blocked by owner input: cannot proceed without an account, a key, consent or approval |

Synthetic and real-world validation are never combined: **no feature has real-world evidence**. Accuracy figures below
come from the round-6 held-out set **blind6**. An outside author wrote it by hand from a format specification alone. It
was scored once, after the code was frozen at 7ffadb7, and nothing was changed afterwards. Round-5 figures (blind5) are
quoted where useful. Other sets are named where quoted:
- **blind4:** its negotiations became development data in round 5;
- **blind3:** development data since round 4.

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
| Round-6 Kirana policies: an unidentified voice never establishes acceptance (nor makes an offer the shopkeeper's "yes" can agree); discount requests and counteroffers never accept; a generic ok/done accepts only the directly answered turn; a restated withdrawn price is a counteroffer | Locally verified (engine and API tests) |
| Product, quantity, price, counteroffer, bundle, distributive and multilingual negotiation | Partial: **blind6 19/25** (95% CI 0.57–0.89; te 2/4, en 3/5); dev13 first sight 25 → 30/40; previously blind5 14/25 |
| Round-5 category fixes (unmarked bulk price per unit, item-total sums, short product forms, one product declined while another chosen, retake after withdrawal, unidentified voices never displace a known party's offer, discount requests never acceptances) | Synthetically validated |
| Shared per-unit price over several products ("both 45 a kilo", dono, rendu kuda); bundle inside a multi-price turn; one acceptance covering a turn's offers; acceptance before products in a turn | Synthetically validated (dev6, QA adversarial tests); never agrees on a questioning, negated or complaining "ok" |
| Refusal plus new price after agreement reopens the sale through owner rule 2 (only a known party, price within ½×–2× of the agreed one) | Synthetically validated |
| Not agreed decisions (owner decision 1) | Locally verified |
| Revised price → needs clarification → customer acceptance → confirm (owner decision 2) | Locally verified |
| Product-less revision ("wait, 40 now") only with one product in context | Locally verified |
| Withdrawal after agreement | Locally verified |
| Exact-terms confirm; old approvals refused; exactly-once under concurrency; idempotent retries | Locally verified |
| Sale → order, stock movement, revenue, history reconcile | Locally verified |
| Kaira never speaks at the counter | Locally verified |
| Real shop accuracy | Blocked by owner (consenting participants) |

## WovenWhale meetings

| Feature | Classification |
|---|---|
| Upload, live chunks, typed lines; audio validation; failed transcription creates nothing | Locally verified |
| Speaker attribution never invented ("Unknown speaker" without verified separation) | Locally verified |
| Decision lifecycle (proposed/accepted/rejected/withdrawn/superseded/needs clarification), evidence, relationships, cross-meeting supersession | Locally verified (storage, API, UI) |
| Decision extraction accuracy | Partial: **blind6 P 0.667 (0.50–0.83) / R 0.294 (0.19–0.40)**; targets P 0.90 / R 0.80 not met; previously blind5 P 0.783 / R 0.429 |
| Conditional decisions (owner policy, round 5): recorded with condition, never accepted without explicit confirmation of condition and commitment, dependent tasks blocked, failure/withdrawal recorded, cross-meeting resolution, redaction reverts | Locally verified (storage, API, UI, browser); accuracy Synthetically validated: blind5 P 1.000 (8/8) / R 0.889 (8/9) |
| Learned meeting dialogue-act proposer (local encoder + n-gram heads; classifier proposes, rules validate; unresolved candidates) | Partial, **off by default** (round 6: lowers decision precision with e5-small and e5-base on first-sight dev13) |
| Withdrawn or superseded decisions never current (status-quo reverts, "rehne do", "vaddu"; their tasks cancelled) | Synthetically validated: 0 kept on blind4 and every development set; storage and retrieval Locally verified |
| Reported speech, jokes, hopes, hypotheticals, conditionals and meeting logistics are not decisions | Synthetically validated (QA adversarial tests) |
| Action items | Partial: **blind6 P 0.850 / R 0.718** (target 0.90 / 0.90 not met) |
| Vague deadlines kept as words (`due_text`), never dated or overdue; blockers with evidence, blocked tasks never overdue (round 6, migration 0039) | Locally verified (storage, API, UI, browser); blind6: invented deadlines 0; blockers P 1.00 / R 0.29 |
| Owners and deadlines never invented | Synthetically validated: blind6 invented owners 0, invented deadlines 0 (1 wrong owner) |
| Withdrawn decisions never current | Partial: **blind6 2 still current** (target 0 not met) |
| Open questions vs commitments | Partial: blind6 P 0.242 / R 0.889 |
| Current-only retrieval in Ask, memory, overdue actions and reports | Locally verified |
| Meeting search isolated across businesses and meetings | Locally verified |
| Real meeting accuracy | Blocked by owner (consenting participants) |

## Ask Kaira, memory and actions

| Feature | Classification |
|---|---|
| The nine owner questions answered from SQL with IST windows and same-business sources | Locally verified |
| Hindi/Telugu/English/code-mixed routing with language identification, confidence and clarification | Synthetically validated: **blind6 96.7% rules-only (232/240, 0.936–0.983); 97.9% model mode (235/240, 0.952–0.991)**; 3 confidently wrong; target 95% met on this set |
| Scope first (business / general / personal / other_business / other_entity / ambiguous / unsupported) before any data access; action requests refused, never executed; "Kaira, …" address ignored | Locally verified (spies and SQL recorder through HTTP); blind6 non-business 58/60 |
| Kaira product name across both business experiences (titles, nav, Ask, answers, errors, docs); code identifiers unchanged | Locally verified (branding vitest/Playwright/backend tests, `scripts/check_branding.py`) |
| Intent classification separated from data retrieval (`intent.py`: no DB/tools; retrieval only for business scope; out-of-scope, other-party and ambiguous questions never call a business tool) | Locally verified (spy tests through the HTTP route, both encoder modes); blind5 clarify 32/32 |
| Local sentence encoder (multilingual-e5-small default, e5-base optional; int8 ONNX, offline, deterministic, rules fallback) | Locally verified (failure modes, no network); optional; adds ~+1–3 points to Ask only; ~500 MB (small) / ~650 MB (base) RSS |
| No model weights in git; trained heads built locally (`scripts/build_kaira_models.py`), manifest-checked, rules-only when absent or mismatched | Locally verified |
| A reference with nothing to refer to ("woh wala kitne ka hai?", "daani sangathi enti?") gets a clarification asking for the name, with no figures | Locally verified (answer path) |
| Out-of-scope questions get unknown or clarify, not a business intent (incl. personal finance, general knowledge, everyday words like cash/busy/deals without business context) | Locally verified (curated list); known older misroutes listed in FINAL_PRODUCT_STATUS.md §4 |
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
| Confirmed incoming stock and reservations | Locally verified as explicit inputs that are always 0 (Kaira has neither) |

## Automation

| Feature | Classification |
|---|---|
| Worker modes, scheduler slots, cron endpoint | Locally verified |
| Bounded retries with backoff, dead-letter, redacted errors and logs | Locally verified |
| Fault injection at every job stage (real worker processes killed mid-run): no duplicate reports, notifications, purchase orders or actions | Locally verified |
| Transient database errors retried, then terminally failed | Locally verified |
| Daily report retry, one report per business-day, original IST date | Locally verified |
| Hosted scheduler (GitHub Actions on `main`) | Blocked by owner |

## Interface (Kaira web and SecondSeat web)

| Feature | Classification |
|---|---|
| Not agreed / needs clarification / price history / revision_not_accepted shown; displayed terms equal approved terms | Locally verified (browser) |
| Meeting lifecycle, relationships and timestamped evidence | Locally verified (browser) |
| Ask clarification options as buttons; language label; evidence | Locally verified (browser) |
| Reorder explanation; product and business reorder settings | Locally verified (browser) |
| Consent-withdrawal removal UI (owner only) | Locally verified (owner); staff hiding checked with a simulated role |
| IST dates, ₹ with Indian grouping, Unknown speaker, long transcripts, duplicate-submission guards, 375 px, accessibility basics | Locally verified (unit tests and browser) |
| SecondSeat web audit fixes | Locally verified (unit tests and build; no browser run) |

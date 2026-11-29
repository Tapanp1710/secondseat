# Kaira final baseline (29–30 Nov 2026)

Verified from the repository, not from earlier reports.

## Repository and Git state at the start of this round

| Item | Value |
|---|---|
| Correct checkout | `E:\Kaira-R10-Hardening`: a git worktree of `C:\Users\Tarun Pendyala\Desktop\hackathon\secondseat` (repository `Tapanp1710/secondseat`). It is the most complete checkout and holds the hardened release |
| Branch | `r10-orb-product-completion`, from `r10-final-hardening` at `f7996ef` |
| Recovery point | Tag `r10-pre-orb-f7996ef`. Earlier tags are unchanged: `r10-hardened-final`, `r10-submission-6287416`, `r10-final-f5ec393`, `r10-rc2-c95041b`, `r10-rc1-084a50d`, `r10-start-c8fd446` |
| `origin/main` | `e0d2880`. It is an **ancestor** of this branch, so a push would be a fast-forward of 252 commits |
| Original checkout | `hackathon/sunday-autonomous-build` at `6287416`, clean, untouched |
| Deployment triggers | `render.yaml` defines the **SecondSeat production API** with `autoDeploy: true` on the default branch (`main`); `main`'s history records production verifications of it. A push to `main` would most likely redeploy that live service (see "Release blocker" below). `deploy/render.sunday.yaml` and `deploy/render.kaira-public.yaml` use `autoDeploy: false`. GitHub Actions CI runs on pushes to `main`, `feature/**`, `feat/**` and `hackathon/**` |
| Disk | C: 10.4 GB free, E: 30.1 GB free. Docker's disk image is on C: |

## Architecture

- **Web:** `apps/sunday`, Next.js 15 / React 19 / Tailwind. The browser calls `/api/*` on the web origin, and a server-side
  rewrite forwards it to the API.
- **API:** `apps/api`, FastAPI (Python 3.11) with SQLAlchemy Core and psycopg 3.
- **Database:** Postgres 17, schema `sd` (Kaira) and schema `ss` (SecondSeat). Row-level security is applied per
  business through `sunday.business_id`.
- **The rule:** AI proposes, people decide, SQL computes. The negotiation engine is deterministic, and the optional LLM is
  off in the demo. Business changes happen only through versioned, idempotent decisions that a person confirms.
- **Voice:**
  - per-line browser speech recognition (Web Speech API: te-IN, hi-IN, en-IN) into an editable box;
  - OS dictation (for example Wispr Flow) typing into the same box;
  - optional server live capture (faster-whisper or Sarvam; off in Docker).
  - Kaira never speaks.
- **Running it:**
  - Docker Compose `docker-compose.kaira.yml`, at `localhost:3300`;
  - a public single-container image, `deploy/kaira/Dockerfile.public`.

## Feature coverage matrix

Statuses: **Working and independently verified (WV)**, **Working, not independently verified (W)**, **Incomplete (I)**,
**Broken (B)**, **Not implemented (NI)**, **Intentionally excluded (X)**.

| Area | Feature | Status | Evidence / note |
|---|---|---|---|
| Access | Sign-in, sign-out, sessions, CSRF, tenant isolation | WV | Security suites (115) and 24 public-demo tests; SECURITY_RELEASE_AUDIT.md |
| Access | Business selection (`/select`), demo workspace | WV | Playwright suite |
| Access | Per-visitor isolated public demo shops | WV | 26/26 production-mode probe (DEPLOYMENT_RUNBOOK.md §0) |
| Counter | Consent, start / end conversation | WV | `e2e/r10-voice-ledger.spec.ts` |
| Counter | Typed / dictated lines in Telugu, Hindi, English and code-mixed | WV | 27 spoken-form backend tests; e2e |
| Counter | *Speak* (browser speech recognition) | W | Only simulated in tests; **live microphone not tested** (owner test pending) |
| Counter | Wispr Flow dictation into the box | W | OS-level typing; **not tested**; no API integration |
| Counter | Server live capture (faster-whisper / Sarvam) | W | Passed on the dev stack earlier; off in Docker |
| Counter | Voice orb with real states | I → in progress this round | See PRODUCT_COMPLETION_REPORT.md when done |
| Negotiation | Products, quantities, corrections, quotes, counteroffers, acceptance, unknown speaker cannot accept, conditional, not agreed | WV | Counter-engine tests; Kaira eval (10/25 and 9/30 held-out fully solved; disclosed) |
| Decisions | Proposed sale with evidence; confirm / reject / defer / clarify / edit; versioned and idempotent; replay refused | WV | Backend suite; e2e |
| Sales | Order recorded once; stock and revenue updated in one transaction | WV | e2e (55.5 → 51.5 kg, +₹152) |
| Sales | Storefront order creation (`POST /orders`) | W | Backend tests |
| Inventory | Catalogue, stock, movements history, restock, low-stock flags, price edit | WV | Backend tests; Playwright workflows |
| Inventory | Reorder suggestions, purchase orders (draft, not counted as incoming) | WV | Backend tests (`reorder`), Operations page |
| Ask Kaira | Grounded answers in en / hi / te, refusal of change requests, briefing | WV | Backend Ask suites; e2e |
| Analytics | Sales trend, weekday pattern, top products, from database records | WV | Backend analytics tests |
| Operations | Owner-approved actions (purchase orders, price, restock), approve / reject / cancel | WV | Backend tests |
| Memory | Business memories with evidence, verify / mark outdated | WV | Backend tests |
| Notifications | Low-stock and decision notifications, read / read-all | WV | Backend tests |
| Reports | Daily report jobs | WV | Backend tests (`h2_reports`) |
| Meetings | WovenWhale meeting capture, decisions and action items | W | Backend tests; not part of the main demo |
| Store | Storefront page | W | Exists; not part of the main demo |
| Privacy | Transcript redaction, consent, no raw audio stored, voice enrolment keeps derived features only | WV | Backend tests |
| **Customers** | Customer records with purchase history | **NI** | `sd.customers` holds only a name; there is no UI |
| **Credit / balances** | Credit sales, outstanding balances | **NI** | No schema, API or UI |
| **Payments** | Partial / full payments, payment history | **NI** | No schema, API or UI |
| **Expenses** | Expense entry, categories, summaries, profit | **NI** | No schema, API or UI |
| Tasks | Commitments / follow-ups from conversations | W (meetings) / NI (kirana) | Meeting action items exist (WovenWhale); there are no kirana follow-up tasks |
| Integrations | WhatsApp, payments, ERP | X | Out of scope |

## Release blocker (push to `main`)

The push to `main` is authorised, but it would fast-forward `main` by 252 commits. `render.yaml` (SecondSeat production API,
`autoDeploy: true`) and any Vercel git integration on `main` would then redeploy the **live SecondSeat production
service** with this code. That is a production deployment, which the brief says is **not** automatically authorised.
Unless that trigger can be verified to be off, the push is held, and the exact blocker and the commands are documented in
KAIRA_FINAL_RELEASE_NOTES.md.

## Demonstrable today

The counter haggle to approved sale (typed lines), decisions, inventory and history, orders, operations, memory, Ask
Kaira, analytics, notifications and the dashboard. Customers, payments and expenses **cannot** be demonstrated, because
they do not exist.

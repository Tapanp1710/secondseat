# Kaira rename (round 6, 2026-11-18)

The product formerly called **Sunday** is named **Kaira** — "Kaira — Your AI Business Companion"; the assistant is
"Ask Kaira". This is a product identity change only: no redesign, no behaviour change. The two demo businesses keep their
names (**Kirana**, **WovenWhale**). Code identifiers keep theirs: the repository, the branch, `apps/sunday`, `docs/sunday/`,
the Python package `secondseat.sunday`, routes `/api/sunday/*`, env vars `SUNDAY_*`, schema `sd`, tables and columns,
migrations, test and fixture file names.

## Method

1. Inventory: every case-insensitive `sunday` in the tracked files (`git grep -n -i sunday` reported 2,555 matching lines
   in 266 files at the base commit 13f5e9c; counted per occurrence below).
2. Classification with `scripts/check_branding.py` (standard library only, read-only). Each occurrence gets one class:
   - **weekday**: Sunday the day of the week (meeting lines, questions, weekday lexicons, schedules, synthetic seed text).
     Never changed.
   - **compatibility**: a name something depends on (env var, route, HTTP header `X-Sunday-Cron-Token`, the RLS setting
     `sunday.business_id`, the stored actor value `'sunday'`, demo login e-mails `@demo.sunday.app`, npm package
     `sunday-web`, Render service names, the branch name, file / directory / module / identifier names).
   - **internal**: code identifiers, comments and docstrings that describe code, test descriptions and negative
     assertions, ops-config comments, fixture data.
   - **historical**: dated reports and history documents, migrations, this record and the one-line rename notes.
   - **user-facing**: anything a person sees (UI text, backend answers / errors / labels, README and current docs,
     script output). These were renamed. A user-facing occurrence left behind makes the script exit 1, unless the exact
     line is in its short `ALLOWED_USER_FACING` list.
3. Sealed held-out fixtures (`*_blind5.*`, `*_blind.*`, `*holdout*`, `blind4_notes.md`, `blind5_notes.md`, blind4
   meetings and questions) are skipped by file name and never opened, so they are not counted. They are data and were not
   changed.
4. The script's classifier was checked by hand against the full listing (`--list all`); its heuristics were tightened
   where they mislabelled a product reference as a weekday ("reused by Sunday", "every Sunday business day").

Run it: `python scripts/check_branding.py` (summary + any failure), `--list all` (every occurrence with its class),
`--json`. It also runs inside the backend suite (`apps/api/tests/test_kaira_branding.py`).

## Counts per class (occurrences; sealed fixtures excluded)

| Class | Before (13f5e9c) | After (this branch) |
|---|---|---|
| user-facing (to rename) | **184** in 57 files | **0** |
| user-facing, allowed (listed) | 6 in 3 files | 6 in 3 files |
| compatibility | 2,055 | 2,245 (rename notes, new tests and this record quote paths, routes, env vars, demo logins) |
| internal | 190 | 321 (+94 the check script itself, +the new branding tests, which must name "Sunday" to test its absence) |
| historical | 385 | 512 (+32 rename-note words, +95 this record) |
| weekday | 48 | 52 (the same 48 + 4 lines in the new branding tests that mention the weekday) |
| total | 2,868 in 261 files | 3,136 in 258 files |

The 184 user-facing occurrences before the rename, by area: Kaira web (`apps/sunday/app`, `components`, `lib`) 36,
backend strings (`secondseat/sunday/*`, `routers/sunday_memory.py`) 16, scripts output (`env_check.py`, `seed_sunday.py`)
8, README 3, current docs 121. The script did not see three more that were renamed too: two route-handler docstrings
(published as OpenAPI descriptions; the backend test checks them) and the stored actor label `'sunday'` that the
Operations page printed as "by sunday" (now displayed as "by Kaira"; the stored value is unchanged).

## What changed

- **Kaira web (both businesses)**: browser title and metadata (`Kaira — Your AI Business Companion`, description,
  `applicationName`) from `lib/brand.ts`; home heading `Kaira`; workspace navigation brand `KAIRA`; Ask page "Ask Kaira";
  dashboard question box "Ask Kaira a question" / "Ask Kaira about your business…"; orb labels ("Kaira is listening", …);
  counter consent and subtitle; decisions empty state; memory, operations, conversation, decision card, redaction texts;
  network error "Cannot reach the Kaira API"; decision explanations and history ("Proposed by Kaira"); memory status hints;
  the stored operation actor label `'sunday'` is shown as Kaira (`operationActorText`). No manifest or favicon exists.
- **API strings**: draft labels ("Kaira never sends …"), proposal expiry / stale errors ("Ask Kaira to look again"),
  consent errors ("… told Kaira is listening"), reorder explanation, memory data label, low-stock purchase-order note,
  Ask answers ("Kaira does not forecast sales", "Kaira keeps no records of …", "Kaira did not guess", "Related notes
  from Kaira's memory"), two route descriptions (OpenAPI).
- **Scripts**: `env_check.py` labels ("LLM (Kaira)", "Kaira web"); `seed_sunday.py` demo founder name "Kaira Demo
  Founder", synthetic supplier note, CLI description. The seeder role cannot update stored rows, so a database seeded
  before the rename keeps the old founder name and supplier note until it is re-created.
- **Docs**: README and current product docs (listed below) say Kaira and carry a one-line rename note at the top.
- **Tests**: assertions on the old text now expect Kaira (none weakened; `decision.test.ts` keeps its negative check for
  both names). New: `apps/api/tests/test_kaira_branding.py`, `apps/sunday/tests/branding.test.ts`,
  `apps/sunday/e2e/branding.spec.ts`.

Current docs updated: README.md, docs/DEMO_GUIDE.md, docs/KNOWN_LIMITATIONS.md, docs/SECURITY.md, and in docs/sunday/:
API, BUSINESS_INTELLIGENCE_VALIDATION, DEPLOYMENT_APPROVAL_CHECKLIST, ENVIRONMENT_SETUP, FINAL_ACCEPTANCE_MATRIX,
FINAL_ARCHITECTURE, FINAL_DEPLOYMENT_GUIDE, FINAL_PRODUCT_STATUS, INTELLIGENCE_AND_REASONING, KIRANA_REAL_WORLD_VALIDATION,
KNOWN_EXTERNAL_DEPENDENCIES, MEMORY_ENGINE, OPERATIONS_ENGINE, SARVAM, VALIDATION_READINESS_CHECKLIST, VOICE_PIPELINE,
WOVENWHALE_REAL_WORLD_VALIDATION and acceptance/ (DATA_HANDLING, ERROR_AND_FAILURE_REPORT_TEMPLATE,
KIRANA_COMPLETION_AND_RECONCILIATION, KIRANA_RESULTS_TEMPLATE, KIRANA_SCENARIO_SHEETS, KIRANA_SHOPKEEPER_PROCEDURE,
README, WOVENWHALE_CONSENT_FORM, WOVENWHALE_MEETING_PROCEDURE, WOVENWHALE_SCORING_SHEET).

## Every remaining "Sunday" reference and why it remains

### Weekday (48; never changed)
- Fixtures (development data): `ask_questions_dev6.json` ("What did we earn on Sunday?"), `ask_questions_dev11.json`
  (2 lines), `ask_questions_dev12.json`, `wovenwhale_meetings_dev5/6/7/8/9/10/11.json` and `wovenwhale_meetings_eval.json`
  (meeting lines: "Sunday tak", "Sunday night", "on Sundays", "Saturday-Sunday", "Sunday opening", …).
- Code lexicons: `secondseat/sunday/intent.py` (time-word regexes), `lang.py` (the `"sunday"` lexicon entry → ravivar /
  itvaar / aadivaram; weekday list), `meeting_extract.py` (capitalised-word stop list, date regexes, a comment quoting a
  meeting line). These are recognisers of the weekday; renaming them would change behaviour.
- Tests: `test_sunday_actions.py` ("Sunday delivery"), `test_sunday_h2_qa.py`, `test_sunday_r3c_meetings.py` (2),
  `test_temporal.py` ("Held on Sunday"), `test_forecasting.py` (comment).
- Synthetic SecondSeat seed `database/seed/generate.py` (3: "Sunday half-shift", "90 on Sundays") and
  docs/SYNTHETIC_DATA_PROVENANCE.md ("90 on Sundays").
- docs/sunday/acceptance/WOVENWHALE_SCENARIO_SHEETS.md ("Sunday stays as it was", a scripted meeting line).

### Compatibility-sensitive (kept by rule)
- Env vars `SUNDAY_*` (config.py, .env templates, docs, tests, workflows, deploy) — 335 occurrences.
- Routes `/api/sunday/*` (routers, web fetchers, request_safety, tests, docs, scripts) — 643.
- HTTP header `X-Sunday-Cron-Token` (routers, workflow, tests, docs) — 12.
- RLS setting `sunday.business_id` (db.py, jobs.py, migrations, tests, docs) — 21.
- Stored actor value `'sunday'` (`sd.actions.created_by`, `sd.action_events.actor_label`, migration 0026 check
  constraints; actions.py, a test, the web display helper) — 7. Displayed as Kaira, stored unchanged.
- Demo login e-mails `founder@`, `ravi.kirana@`, `ananya.wovenwhale@demo.sunday.app` (seed, tests, docs, the sidebar shows
  the signed-in e-mail as a tooltip) — 37. They are account identifiers people type to sign in; changing them would break
  existing demo databases, docs and tests.
- npm package `sunday-web` (package.json, package-lock.json) and Render service names `sunday-api` / `sunday-worker`.
- Branch `hackathon/sunday-autonomous-build` (README title line, deploy blueprint, deployment docs).
- File, directory and module names: `apps/sunday`, `docs/sunday/`, `secondseat/sunday/`, `routers/sunday*.py`,
  `lib/sunday.ts`, `test_sunday_*.py`, `e2e/sunday.spec.ts`, `tests/sunday.test.ts`, `seed_sunday.py`, `smoke_sunday.py`,
  `load_test_sunday.py`, `create_sunday_business.py`, `deploy/render.sunday.yaml`, `.github/workflows/sunday-scheduler.yml`,
  migrations `00NN_sunday_*.sql`, config attributes `sunday_*` — about 1,140.

### Internal (not shown to people)
- Code identifiers: `_SundayManager`, `flattenSundayAnalytics`, the audio worklet `SundayCapture` / `'sunday-capture'`,
  `data-testid="sunday-question"`, rate-limit keys `sunday-*`, thread name `sunday-worker`, logger and log messages
  ("sunday encoder unavailable", "sunday worker iteration failed"), `stop_sunday_worker`, a temp file name in a test.
- Comments and docstrings describing code across `secondseat/sunday/*.py`, `routers/sunday*.py` module docstrings,
  `config.py`, `lib/*.ts` and `scripts/*.py` (module docstrings).
- Test descriptions and negative assertions (e.g. `describe('Sunday never speaks')`, test-module docstrings, the new
  branding tests which must name "Sunday" to check its absence).
- Ops config comments: `.env.example`, `.env.production.example`, `apps/sunday/.env.local.example`,
  `deploy/render.sunday.yaml`, `.github/workflows/sunday-scheduler.yml` (including its `name:`), `requirements-intel.txt`.
  These describe services to an operator next to `SUNDAY_*` keys; they can be renamed later without risk.
- Fixture data: `ask_questions_blind3.json` b3q-mx-20 (an English gloss "not a question Sunday can answer"; development
  data, kept byte-for-byte as fixtures are never edited).
- `scripts/check_branding.py` itself.

### Historical (left as they are)
- Dated reports / history: docs/AUTONOMOUS_BUILD_PLAN.md, DECISIONS.md, OVERNIGHT_SPRINT.md, PROJECT_STATE.md and in
  docs/sunday/: FINAL_BUILD_AUDIT, FINAL_BUILD_REPORT, FINAL_CAPACITY_AND_COST_ANALYSIS, FINAL_EXECUTION_REPORT,
  FINAL_KIRANA_VALIDATION, FINAL_SECURITY_REVIEW, FINAL_TEST_REPORT, FINAL_WOVENWHALE_VALIDATION, NEGOTIATION_EVAL,
  NEXT_EXECUTION_REPORT, PHASE_2_* (4), PRODUCTION_READINESS_REPORT, SECURITY_REVIEW, SPEAKER_EVAL (362 occurrences).
- Migrations (never edited): comments and the `'sunday'` constraint values in 0021, 0022, 0025–0030, 0033, 0037.
- The rename notes at the top of current docs and this record.
- Commit messages and earlier test-report names are history and untouched.

### User-facing, deliberately kept (ALLOWED_USER_FACING)
- docs/sunday/acceptance/DATA_HANDLING.md, KIRANA_RESULTS_TEMPLATE.md, WOVENWHALE_MEETING_PROCEDURE.md: the example local
  folder `C:\SundayAcceptance\…` (6 occurrences). It is a path testers may already have created and that other commands
  in the same procedures use; renaming it is safe but optional.

### Sealed fixtures (not opened)
11 tracked files match the sealed patterns; the script skips them unread. They are evaluation data and were not changed.

## Ambiguous cases decided
- "Ask" in the workspace navigation stays "Ask" (nav labels are unchanged; the page title is "Ask Kaira").
- Demo founder display name: renamed in the seed; existing databases keep the stored old name (no grant change).
- A question that addresses the assistant by name ("Kaira, what should I reorder?") is not given special handling; the
  name is not in any lexicon (not measured in this round). Teaching the router to ignore it would be a behaviour change
  and is left for a deliberate decision.

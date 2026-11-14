# Migration assessment: 0010-0017 against PR #6 (0008/0009)

Date: 2026-11-15. Branch `feat/org-colleague` @ `52b5dfe`. PR #6 = `origin/feat/wovenwhale-synthetic-env` @ `f88d13e`
(merge-base `e0d2880`). Everything ran against the local Docker cluster only (`secondseat-db-1`, localhost:54330,
PostgreSQL 17.11). Production was not contacted. Nothing was committed. No existing database was touched.

## Verdict

| Check | Result |
|---|---|
| Order A: shim, 0001-0007, seed, 0010-0017 | PASS (every file) |
| Order B: shim, 0001-0009 (PR #6 first), 0010-0017 | PASS (every file) |
| Order C: shim, 0001-0007, 0010-0017, then 0008/0009 (late PR #6 merge) | PASS (every file) |
| Real runner (`scripts/migrate.py`): branch tree, then the same tree plus 0008/0009 | PASS, 0008/0009 applied after 0018 |
| Data preservation (order A, 31 pre-existing tables, row count plus content hash) | PASS, identical before and after |
| RLS on every `ss` table after each order | PASS, 0 tables without RLS (A 49/49, B 57/57, C 57/57) |
| B and C end in the same schema | PASS, `pg_dump --schema-only -n ss` identical except pg_dump's random `\restrict` token |
| Table grants to anon/authenticated/PUBLIC | 0 in A, B and C |
| Objects changed by both PR #6 and 0010-0017 | None. They share only tables that one side references by FK and the other alters (see section 1.3) |

0001-0007 are byte-identical on both branches (`git diff --stat HEAD origin/feat/wovenwhale-synthetic-env -- database/migrations/000[1-7]*` is empty). `scripts/migrate.py` and `database/local/` are also identical.

## 1. Objects and dependencies

### 1.1 Per migration

| File | Creates | Alters existing | Functions / triggers | Grants / RLS | Depends on |
|---|---|---|---|---|---|
| 0008 (PR #6) | tables `product_variants, marketing_campaigns, campaign_daily, payments, web_events, expenses, incidents, discussions`; views `finance_daily, customer_metrics, campaign_performance` (security_invoker) | `products` (+9 cols), `order_items.variant_id`, `customers` (+email, loyalty_tier), `orders` (+campaign_id, shipping_fee, payment_method), `shipments` (+cost, attempts, awb), `support_tickets` (+7 cols incl. `assigned_employee_id`), `decisions.details` | none | revoke from public/anon/authenticated; select to ss_api/ss_seeder; seeder insert/delete; RLS plus `app_read/seeder_insert/seeder_delete` on its 8 tables | 0001 (products, orders, order_items, customers, promotions, returns, shipments, support_tickets, employees, decisions, meetings), 0002 (roles) |
| 0009 (PR #6) | none | `scenario_runs` constraint `scenario_runs_kind_check` dropped and recreated (+`marketing_spend`) | none | none | 0007 (last writer of that constraint), 0006 |
| 0010 | `teams, team_members, projects, project_members, tasks, task_dependencies, clients, client_projects, client_requests, project_scope_items, work_journal, disclosure_approvals` | `employees` (+manager_id FK, active, check `employees_not_own_manager`, index); `app_users` (+active, **unique partial index `app_users_employee_id_unique`**) | `tg_reporting_acyclic` (employees), `tg_task_assignee_member` (tasks), `tg_dependency_acyclic`; uses 0001's `tg_reject_mutation` on project_scope_items and work_journal | RLS plus app_read/seeder_insert/seeder_delete on its 12 tables; `api_insert_journal`; `seeder_update_reporting` on employees; `seeder_update_identity` on app_users; column grants on employees/app_users; `grant usage on all sequences in schema ss` | 0001 (employees, app_users, tg_reject_mutation), 0002 (roles), shim (anon/authenticated) |
| 0011 | `action_requests` | none | `tg_client_request_decision_once` on client_requests; tg_reject_mutation on action_requests | RLS on action_requests; policies `api_decide_request` (client_requests), `api_insert_scope` (project_scope_items) | 0010, 0001 (app_users) |
| 0012 | `meeting_sessions, meeting_participants, meeting_utterances, meeting_insights, meeting_captures` | none | tg_reject_mutation on utterances and insights | RLS on its 5 tables; `api_insert_client_request` (client_requests); **`api_insert_commitment` plus insert grant on `ss.commitments`** | 0010 (projects, clients, client_requests), 0001 (app_users, commitments) |
| 0013 | none | none | `tg_commitment_completion` on **`ss.commitments`** | `grant update (status, resolved_at)` on commitments; policy `api_complete_commitment` | 0001 (commitments), 0002 |
| 0014 | none | `meeting_sessions.occurred_at`, `meeting_utterances.occurred_at`, index | `tg_utterance_event_time` | none | 0012 |
| 0015 | none | `occurred_at_source` cols plus NOT VALID provenance checks | none | none | 0014 |
| 0016 | none | `meeting_insights.room_decision` | none | none | 0012 |
| 0017 | none | recreates auto-named `*_occurred_at_source_check`; backfills `occurred_at_source='unknown'`; validates `meeting_session_time_provenance` | none | none | 0015 (relies on PG's auto-generated constraint names) |

### 1.2 Dependency graph

```
shim (anon, authenticated, extensions)
  └─ 0001 core ─ 0002 roles/RLS ─ 0003 ─ 0004 ─ 0005 ─ 0006 ─ 0007
        │                                                    │
        │            PR #6 ──────────────────────────────────┤
        │                                                    ├─ 0008 business_extensions  (needs 0001 tables, 0002 roles)
        │                                                    └─ 0009 marketing_spend      (needs 0007 constraint)
        │
        └─ (this branch, needs only 0001/0002/shim)
           0010 people/work ─┬─ 0011 actions
                             └─ 0012 meetings ─┬─ 0014 event time ─ 0015 provenance ─ 0017 unknown provenance
                                               └─ 0016 room decision
           0013 commitment completion (needs 0001 commitments only; 0018 replaces its function)

No edge between {0008, 0009} and {0010..0017}.
```

### 1.3 Objects both PR #6 and 0010-0017 touch

There is no direct conflict: no object is created, altered or granted by both sides.

- `ss.employees`: 0008 only adds FKs that point to it (marketing_campaigns.owner_id, incidents.owner_id, discussions.author_id, support_tickets.assigned_employee_id). 0010 adds columns, a check, an index, a trigger and an UPDATE policy. The changes are compatible.
- `ss.decisions` / `ss.meetings`: 0008 adds `decisions.details` and FKs from discussions. 0010-0017 do not alter either table.
- `ss.commitments`: changed only by this branch (0012, 0013, 0018). PR #6 does not touch it.
- `ss.scenario_runs.scenario_runs_kind_check`: changed only by 0009.
- Policy names `app_read`, `seeder_insert` and `seeder_delete` are reused by both sides. Postgres scopes policy names per table, and the two sides use different tables, so this is fine.
- One statement depends on order: 0010's `grant usage on all sequences in schema ss` covers only sequences that exist when it runs. 0008 creates no sequences (all of its keys are plain `int`/`bigint`), so B and C still end identical, as the pg_dump diff confirms. If PR #6 adds an identity column later, it would have to grant that sequence itself.

## 2. Rehearsal evidence

Setup. Each file ran through psql in a single transaction, the same way the runner does it:

```
create database ss_rehearsal_{a,b,c}            # as postgres
rehearse.sh: docker exec -i secondseat-db-1 psql -q -X -1 -v ON_ERROR_STOP=1 -U postgres -d $db < $file
PR #6 files: git show origin/feat/wovenwhale-synthetic-env:database/migrations/000{8,9}_*.sql > <scratch>/pr6/
  sha256 0008 a4f66d9fc5c4...  0009 e995d148560d...
```

### 2a. Order A (`ss_rehearsal_a`)
```
PASS 00_supabase_shim.sql
PASS 0001 .. 0007   (0002 emits harmless NOTICE "policy ... does not exist, skipping")
-- seed (see 2d)
PASS 0010_people_work.sql   (NOTICE: constraint/trigger "... does not exist, skipping": from drop ... if exists)
PASS 0011 .. 0017
```
### 2b. Order B (`ss_rehearsal_b`)
```
PASS shim, 0001 .. 0007, 0008_business_extensions.sql, 0009_marketing_spend_scenario.sql
PASS 0010 .. 0017
```
### 2c. Order C (`ss_rehearsal_c`)
```
PASS shim, 0001 .. 0007
PASS 0010 .. 0017
PASS 0008_business_extensions.sql, 0009_marketing_spend_scenario.sql   (late PR #6 merge)
```
Schema equivalence of B and C:
```
pg_dump -U postgres --schema-only --no-owner -n ss ss_rehearsal_{b,c} ; diff
< \restrict vOco...    > \restrict J4zg...      # pg_dump's random token only; 6685 lines otherwise identical
```

### 2c'. The real runner (`ss_rehearsal_runner`)
```
psql shim; MIGRATE_DATABASE_URL=postgresql://postgres:localdev@localhost:54330/ss_rehearsal_runner python scripts/migrate.py
-> applying 0001 .. 0007, 0010 .. 0017, 0018_commitment_reassignment.sql ; migrations up to date
# scratch copy of the runner plus migrations with PR #6's 0008/0009 added:
-> applying 0008_business_extensions.sql
-> applying 0009_marketing_spend_scenario.sql ; migrations up to date
ss_admin.schema_migrations: 18 rows; 0008/0009 recorded after 0018 (applied_at order)
```
The runner applies any file it has not applied yet, wherever it falls in sorted order. A late merge of 0008/0009 therefore works with no manual step, and it gives the same schema as order B.

Note: `database/migrations/0018_commitment_reassignment.sql` showed up partway through this assessment. It is untracked (`?? database/migrations/0018_commitment_reassignment.sql`, sha256 `f7c27d345d04...`, mtime 04:32 IST) and is still in progress. The runner applied that version. I also tested it separately on a clone of seeded A (`ss_rehearsal_a_0018`): PASS, fingerprints unchanged, RLS 49/49, 150 policies. If 0018 is edited before commit, `ss_rehearsal_runner` will report a checksum mismatch for it. That is expected, and that database can be thrown away.

### 2d. Data preservation (order A)
The seed needs only 0001-0007. It writes no 0010+ tables, so it ran before 0010:
```
.venv/Scripts/python database/seed/generate.py --database-url postgresql://ss_seeder:localdev@localhost:54330/ss_rehearsal_a
  orders: 21,501  meetings: 80  decisions: 126  commitments: 248 ... done in 23.7s
```
Fingerprint for each of the 31 pre-existing `ss` base tables: `count(*)` plus an order-independent md5 over the **pre-0010 column list** (`md5(string_agg(md5(row(cols)::text) order by ...))`). The column list was frozen before 0010, so the columns that 0010 adds do not change the hash.

| table | rows before | rows after | hash before = after |
|---|---|---|---|
| orders | 21501 | 21501 | 2872d62c... yes |
| commitments | 248 | 248 | c2a10a2a... yes |
| decisions | 126 | 126 | 06dc6871... yes |
| meetings | 80 | 80 | 42d0b744... yes |
| employees | 25 | 25 | 0a4024bf... yes |
| order_items / shipment_events / inventory_snapshots | 40669 / 127697 / 42480 | same | yes |

`diff a_before.txt a_after.txt` reported no difference across all 31 tables. `app_users` had 0 rows, so the seed did not exercise 0010's unique index on `app_users(employee_id)` (see risk R1).

### 2e. RLS
```
select count(*) filter (where relrowsecurity), count(*) filter (where not relrowsecurity), ..., count(*), (select count(*) from pg_policies where schemaname='ss')
from pg_class c join pg_namespace n ... where nspname='ss' and relkind in ('r','p');
ss_rehearsal_a:       49 | 0 | - | 49 | 149
ss_rehearsal_b:       57 | 0 | - | 57 | 173
ss_rehearsal_c:       57 | 0 | - | 57 | 173
ss_rehearsal_runner:  57 | 0 | - | 57 | 174   (includes 0018)
ss_rehearsal_a_0018:  49 | 0 | - | 49 | 150
```
The 4 views (`finance_daily, customer_metrics, campaign_performance, prediction_status`) cannot carry RLS. The first three are `security_invoker`, so the RLS on their underlying tables still applies.

### 2f. Re-apply probe (`ss_rehearsal_reapply`, clone of C)
```
FAIL 0010_people_work.sql  ERROR: relation "teams" already exists        (rolled back, single txn)
FAIL 0008_business_extensions.sql  ERROR: relation "product_variants" already exists
PASS 0017_time_provenance_unknown.sql
```
Migrations are not idempotent. The `schema_migrations` tracking table is the only thing that stops a second run. A failed re-run still leaves no partial state, because every file runs in one transaction.

## 3. Risks and recommendations

**R1. Production data that the rehearsal could not cover.** 0010 creates `unique index app_users_employee_id_unique on ss.app_users (employee_id) where employee_id is not null`. It fails if production has two app users mapped to the same employee. 0010 also adds `employees_not_own_manager`, but that cannot fail because `manager_id` is new. Before releasing, the owner should run a read-only check on production: `select employee_id, count(*) from ss.app_users where employee_id is not null group by 1 having count(*) > 1;`. I did not run this, because production is off-limits.

**R2. Revision identity.** The runner tracks only `(filename, sha256)`. It has no revision ids, parent pointers or ordering check, and it applies any unapplied file in sorted order. Consequences:
- If PR #6 later adds its own `0010_*.sql`, it sorts beside this branch's `0010_people_work.sql`. Both would be applied, because names are unique. But a database that already has this branch's 0010-0018 would then apply PR #6's file *after* them, while a fresh database would apply it *between* them. Fresh and upgraded databases could end up different without any warning.
- If both branches added a file with the **same name**, the second one would be silently skipped on databases that already have the first. If the content differs, the runner aborts with "changed after being applied".
- A file edited after it was applied (for example the untracked 0018) is caught by the checksum check. This works as intended.

Recommendation:
- Reserve 0008-0009 for PR #6.
- Allocate numbers 0010 and up from a single list on `main`: renumber on rebase, and never reuse a number.
- Add a CI check that fails when a branch adds a migration numbered at or below the highest number already on `main`, or when two files share a number prefix.
- Optionally, make the runner refuse an unapplied file that sorts before the highest applied one unless a flag allows it. Late 0008/0009 would need that flag.
- Merge PR #6 (0008/0009) before this branch, so every environment applies migrations in the same order (order B). Order C was rehearsed and also converges to the same schema.

**R3. 0017 depends on PostgreSQL's auto-generated constraint names** (`meeting_sessions_occurred_at_source_check`). This works on PG 17 here and on Supabase, which runs the same naming rules. A future 0015 written with an explicitly named constraint would break 0017.

**R4. 0010 is the only cross-cutting statement:** `grant usage on all sequences in schema ss`. It is harmless now (section 1.3).

**Rollback and recovery.** All migrations are forward-only, and none has a down-script. The changes are additive, so a down path would be:
- 0017-0014: drop the added columns and constraints in reverse. Note that dropping loses `occurred_at*` and `room_decision` data.
- 0013 and 0018: drop the trigger, policies and column grants.
- 0012 and 0011: drop the meeting_* tables and action_requests, plus their policies on client_requests and commitments.
- 0010: drop the 12 tables, the triggers and functions, the employees/app_users columns, the index and the policies.

After that, delete the matching `ss_admin.schema_migrations` rows. Pre-existing rows are never rewritten (proven in 2d). Only 0017 runs an UPDATE, and it touches only `meeting_sessions` rows it created itself. So rolling back the application without touching the schema is also safe, because old code ignores the new tables and columns. Recovering production data needs a backup or PITR snapshot taken right before the release. That is a production operation, and the owner must approve it. I did not attempt it.

## 4. Databases left in place (nothing dropped)

| Database | Contents |
|---|---|
| `ss_rehearsal_a` | shim, 0001-0007, synthetic seed, 0010-0017 |
| `ss_rehearsal_a_0018` | clone of A, plus the untracked 0018 |
| `ss_rehearsal_b` | shim, 0001-0009, 0010-0017 |
| `ss_rehearsal_c` | shim, 0001-0007, 0010-0017, 0008, 0009 |
| `ss_rehearsal_runner` | shim, then `scripts/migrate.py` (0001-0007, 0010-0018), then 0008/0009 via the runner |
| `ss_rehearsal_reapply` | clone of C used for the re-apply probe (failed files rolled back) |

The helper scripts and outputs (`rehearse.sh`, `fingerprint_a.sql`, `a_before.txt`, `a_after.txt`, `rls.sql`, schema dumps, `runner_tree/`) are in the session scratchpad and are not part of the repo.

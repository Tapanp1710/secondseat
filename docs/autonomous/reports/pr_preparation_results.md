# PR preparation results (15 Nov 2026)

Scope: take `feat/org-colleague` to an evidence-backed pull request against `main`. The authority granted covered inspecting, verifying, documenting, fixing safe in-scope defects and opening the PR. It did not cover merging, deploying, production operations, or changes to PR #6.

## 1. Final state (verified, not taken from earlier reports)

| Item | Value |
|---|---|
| Base | `main` @ `e0d2880` (also the merge base) |
| Head at start | `7454468` (local = `origin/feat/org-colleague`; clean tree; no stash) |
| Head after review fixes | `88070ae` |
| Final head | the docs commit adding this report, directly on top of `88070ae` (see the PR's commit list) |
| Commits on the branch vs `main` | 20 at the start, 22 at the end (fixes and this report) |
| Merged into `main`? | No (`git branch -r --merged origin/main` does not list it) |
| PR #6 | open, not merged, head `f88d13e`, unchanged |
| Existing PR for this branch before this work | none (only #1 to #5, all merged, and #6 exist) |

**`16cf98d` vs `7454468`:**
- `16cf98d` is the overnight report commit, tested by CI #60.
- `7454468` came after it and only logs ChatGPT's O4r reply: three docs files, +4/−1. CI #61 tested it.
- So `7454468` was the true head before this work. The overnight report named `16cf98d` because it was written before the O4r log commit.

## 2. CI (observed on GitHub Actions)

| Run | Commit | Result |
|---|---|---|
| #42 to #45, #47 to #61 | `e6d5f78` … `7454468` | all completed successfully |
| #46 | `37e9b4f` | failed (iteration 3); fixed by `1e6e018`, which passed in #47 |
| #61 | `7454468` | ✅ api 2m43s, web 1m7s, secrets 5s. The "Migration identifier integrity" step ran **before** the "Supabase shim, migrations" step and printed `17 migrations checked against 2 other ref(s): OK`. Vitest summary: 44/44 |
| #62 | `88070ae` | ✅ api 2m41s, web 1m10s, secrets 4s (observed before the PR was opened) |
| PR #7 checks | final head (this report commit) | recorded in the PR; see the final session summary (not written here, because this file can't record CI for its own commit) |

## 3. Full diff review

**Size:** 91 files, +12,919/−6 at the start.
- Code: `apps/api` (23 files), `apps/web` (19), `database/migrations` (10), `scripts` (4), plus `.github/workflows/ci.yml` and `.gitignore`.
- Docs: `docs/` (33 files).

**Automated scans of the diff:**
- **Secrets:** no Supabase, JWT, xAI, Google or OpenAI key patterns and no private keys. The only passwords are the existing local-dev values (`localdev` and the local demo password) in CI and local scripts.
- **Debug code:** no `console.log`, `debugger`, `breakpoint` or `pdb`. The `print` calls are only in CLI scripts.
- **Production URLs:** none (no Supabase project, onrender, vercel.app).
- **Destructive SQL:** no `DROP TABLE`, `TRUNCATE`, `DELETE FROM` or `DISABLE ROW LEVEL SECURITY`.
- **Skips:** no new `skip`, `xfail` or `.only`. The two `skipif` markers (seed present, COO account) never trigger in CI, because CI seeds both. Every local run reported **0 skipped**.
- **Environment and config:** CI gained the migration-check step and the people/work seed step. `.gitignore` gained `.demo/`. No `.env`, Render, Vercel, Docker or dependency changes.

**Second independent review** (a read-only reviewer that was not given the earlier conclusions) reported 7 findings. I verified each one in the code. Disposition:

| # | Finding | Severity | Disposition |
|---|---|---|---|
| 1 | Meet import attached speakers to **verified** participants by display name, so an anonymous guest named "Rohan Mehta" got verified attribution, could own commitments, and left the room looking all-verified | Medium-high | **Fixed** (`routers/meetings.py`): speakers are reused only against earlier non-verified identities. New test `test_meet_import_never_attaches_a_speaker_to_a_verified_participant_by_name` fails before the fix and passes after |
| 2a | Client-request ids could be probed by a non-manager (lookup before the role check) | Medium | **Fixed** (`permissions.py`): the role check comes first. New test `test_a_non_manager_cannot_tell_which_client_request_ids_exist` fails before the fix and passes after |
| 2b | "no such employee" vs "not your work" on `/api/employees/{id}/*` | — | **Not a defect:** employee existence is already visible in the organisation directory (`read_profile` is allowed for everyone in the organisation). Left unchanged |
| 3 | Free text in `audit_events`: client-request decision reason and commitment-completion note | Medium | **Fixed** (`services/team.py`, `services/workspace.py`): the audit holds the outcome, `action_request_id` and `has_note`. Both tests tightened; they fail before the fix and pass after |
| 4 | Organiser-only meeting actions returned 403 to people who cannot see the meeting | Low | **Fixed** (`services/meetings.py` `_not_organiser`): 404 for anyone who can't see the meeting, 403 for a participant. `test_meetings.py` now pins 403 vs 404 instead of accepting `(403, 404)`; `test_meeting_audit.py` gained checks for strangers and unknown ids |
| 5 | Reassignment contract promised 422 for an inactive owner; the code returns 404 (an inactive employee is outside `reports_of`) | Low | **Doc corrected.** The unreachable 422 branch stays as defence in depth |
| 6 | Contract said history includes "meetings attended"; the code and the R2 fix use organiser-only. EVIDENCE was missing from the kind list and from the web `InsightKind` | Low | **Doc corrected**; `InsightKind` and its label map gained EVIDENCE (with a Vitest assertion) |
| 7 | Vacuous tests: memory-view lines were checked only in a loop (overdue-tasks is empty in the seed); the Playwright 375px detail check used `if (count)` | Low | **Fixed:** lines must be non-empty, with a temporary overdue task inserted and removed by the test. The Playwright test now creates a meeting and always checks the detail page |

**Also checked by the reviewer and found clean:**
- Every new route resolves the principal from the session.
- `active` is enforced on login and on every request.
- Private journal rows are filtered per record.
- The team view reads no journals or conversations.
- Client and confidential meetings are always private.
- Consent is enforced in both the API and the database.
- Reassignment authority, the stale-owner guard, and the same 404 for unknown and unauthorised ids.
- Acknowledgement is "seen" only.
- RLS and grants on every new table.

## 4. Migration assessment (0010–0019)

**Dependencies** (details in `migration_assessment.md` §1):
- 0010 depends on 0001, 0002 and the shim.
- 0011 and 0012 depend on 0010.
- 0013 depends on `ss.commitments` from 0001.
- 0014 → 0015 → 0017 build on 0012, as does 0016.
- 0018 replaces 0013's function and adds grants, RLS and a trigger.
- 0019 extends `meeting_insights.kind` (EVIDENCE) and adds `commitment_reassignments` and `commitment_reassignment_acks`.
- No edge connects {0008, 0009} with {0010..0019}.

**Rehearsals.** The earlier assessment covered 0010–0017 and an uncommitted draft of 0018. I re-ran them for the **committed 0018 and 0019** on new disposable databases:

| Order | Database | Result |
|---|---|---|
| A: seeded 0001–0017 (clone of `ss_rehearsal_a`), then 0018, 0019 | `ss_pr_rehearsal_a` | PASS. All 49 pre-existing `ss` tables have the same row count and content hash before and after (e.g. orders 21,501, commitments 248, employees 25). RLS is on for 51 of 51 tables |
| B: shim, 0001–0009 (PR #6 first), then 0010–0019 | `ss_pr_rehearsal_b` | PASS for every file |
| C: shim, 0001–0007, 0010–0019, then 0008/0009 | `ss_pr_rehearsal_c` | PASS for every file |
| B vs C | `pg_dump --schema-only -n ss` | **identical** (6,937 lines) |
| RLS in B and C | — | 59 of 59 tables, 178 policies, 0 tables without RLS |
| Real runner, re-apply probe | (earlier assessment) | PASS; migrations aren't idempotent, and the checksum table is the only guard |
| CI integrity check | local and CI #61 | OK against `origin/main` and PR #6 |

**PR #6 compatibility:**
- 0001–0007 are byte-identical on both branches.
- No object is created, altered or granted by both sides.
- 0010's `grant usage on all sequences` only reaches sequences that exist when it runs; 0008 creates none.

**R1, uniqueness of `app_users(employee_id)`:**
- 0010's unique partial index fails if production has two app users linked to the same employee.
- None of the rehearsal databases had production data, so this is **not verified**. The owner must run the read-only check: `select employee_id, count(*) from ss.app_users where employee_id is not null group by 1 having count(*) > 1;`
- **Not run**, because it has not been separately authorised.

**Runner behaviour:**
- `scripts/migrate.py` records `(filename, sha256)` and applies unapplied files in sorted order, each in one transaction.
- An edited, already-applied file aborts the run.
- It has no revision ids, so a late 0008/0009 is applied after 0019 (order C), which converges to the same schema as B.

**Recovery:**
- Migrations are forward-only, with no down scripts.
- Rolling back the app alone is safe, because old code ignores the new tables and columns.
- Data recovery needs a backup or PITR snapshot taken immediately before the release (owner).
- A manual down path is listed in `migration_assessment.md` §3.

## 5. Security findings, earlier review (verified against code and tests)

All six findings from `overnight_security_review.md` are present in the code, and the named tests exist and pass:
- **R1:** `team.py` UPDATE `... and owner_id = :old`.
- **R2:** organiser-only history, `meetings.py:524`; the `sim_start` floor, `:157`.
- **R3:** generic `policy_rule`.
- **R4:** no reassignment reason in the audit log.
- **R5:** 404 for unauthorised commitment ids.
- **R6:** explicit times refused in legacy sessions.

Test files: `test_reassignment.py`, `test_temporal.py`, `test_meetings.py`, `test_room_decisions.py`, `test_meeting_audit.py`.

**Correction to the overnight report:** it claimed "no reason text in audit events", but that was true only for reassignment. Two other paths copied free text into the audit log; finding 3 above fixed them.

## 6. Test results (final code `88070ae`, observed)

| Suite | Result |
|---|---|
| Backend `pytest`, brand-new `ss_pr_check2` | **312 passed, 0 skipped** (310 + 2 new tests) |
| Backend `pytest`, long-lived `colleague_dev` | **312 passed, 0 skipped** |
| Backend `pytest` on `7454468` before the fixes (`ss_pr_check`, `colleague_dev`) | 310 passed and 310 passed, 0 skipped |
| Web lint / `tsc --noEmit` / build | clean / clean / compiled successfully |
| Vitest | **44 passed** |
| Playwright, full suite, local build on :3106 against the test API on :8010 | **39 passed**. The first attempt failed in about 250ms per test because I forgot to set `E2E_PASSWORD` (my setup error, not a regression); the re-run passed. The test API used `LOGIN_RATE_LIMIT_PER_MINUTE=200` locally only, and the committed default is unchanged |
| Demo A–E, fresh `ss_pr_demo`, API on :8011 with **default** limits | **64/64 and 64/64** |
| `check_migrations.py` | OK |

**Not claimed:**
- No physical-device voice validation; it is still BLOCKED.
- No production checks of any kind.

## 7. Pull request

- **PR #7:** https://github.com/Tapanp1710/secondseat/pull/7
- **Title:** "Organisational colleague: employee workspace, manager console, meeting companion, temporal integrity, reassignment (migrations 0010–0019)"
- **Branches:** base `main`, head `feat/org-colleague`. Opened as a regular PR after CI #62 passed on `88070ae`; no duplicate PR exists.
- **Description sections:** a banner (not production-ready; **merging is a production deploy**), then Summary, Implementation, Verification, Security, Limitations, Migration dependencies, and Owner approval required.
- **Not merged.** No reviewers were requested and no labels were changed.

## 8. Owner-approval gates (open)

1. Read-only R1 duplicate check on production.
2. Final migration ordering decision (PR #6 first, B, is recommended; C is rehearsed and equivalent).
3. Backup or PITR snapshot and restore plan before 0010–0019.
4. Separate approvals for the production migrations and the merge. **Merging is itself a production deploy:** Render (`render.yaml` `autoDeploy: true`, branch `main`) and Vercel deploy on every push to `main`, and nothing runs migrations before deploy. So the migrations must be applied first, or auto-deploy paused, or the new routes will fail against the old schema.
5. Physical-device voice test.

## 9. Confirmation

- **Nothing was merged or deployed.**
- No production database was contacted, and no production migration was run.
- No production data, secrets, routing, DNS, billing or hosting was changed. No paid service was used.
- No force-push and no history rewrite.
- PR #6 was not modified.
- Retained databases were not reset or deleted. New disposable local databases: `ss_pr_check`, `ss_pr_check2`, `ss_pr_demo`, `ss_pr_rehearsal_a`, `ss_pr_rehearsal_b`, `ss_pr_rehearsal_c`.
- Local servers were stopped after use. Port 3100 was not touched.

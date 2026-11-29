# Main release safety report (30 Nov 2026)

## Final result (30 Nov 2026): PUSHED; health unchanged; API code origin NEEDS OWNER CHECK

The owner configured and verified both production safeguards in the platform dashboards (Render Auto-Deploy off and
Blueprint sync paused; Vercel `main` deployment block) and authorised the Git release only.

| Check | Result |
|---|---|
| Pre-push state | Tree clean. Local `main` `99e1f80` = fast-forward of `origin/main` `e0d2880` (262 ahead, 0 behind). Tag `r10-product-complete` → `e1df212` (tag object `1df03f7`), not on the remote |
| Push (2026-11-29T19:33:27Z) | `git push origin refs/heads/main:refs/heads/main refs/tags/r10-product-complete:refs/tags/r10-product-complete`, normal, no force. Result: `e0d2880..99e1f80 main -> main`, `[new tag] r10-product-complete` |
| Remote read-back | `refs/heads/main` = `99e1f800fe7c063d2aee003043bee0b156eee99c`. `refs/tags/r10-product-complete` = `1df03f7…` (annotated) → `e1df212ddd83f4c634e6c0807ba6da8ee9bc226f`, unchanged |
| CI | **Not verified.** The repository is private and this session has no GitHub API tool (no `gh` CLI, no GitHub connector). Check GitHub → Actions for the `CI` run on `99e1f80` |
| Frontend (health / fingerprint, not deployment ID) | 19:33:40Z and 19:37:41Z: HTTP 200 with build ID `34ejfVRO3BFjYkjOq_i3a`, the same as the pre-push baseline (19:23:38Z). **No new frontend build is serving.** The Vercel deployment ID was not readable |
| API health (not deployment ID) | 19:23:38Z (before), 19:33:40Z and 19:37:41Z: HTTP 200 `{"status":"ok","database":"ok","version":"1.0.0"}` |
| API code fingerprint | Read-only, after the push: `GET /api/sunday/businesses` and `/api/sunday/live/provider` → **401**, while unknown paths (`/api/zz-not-a-route-check`, `/api/sunday/zz-not-a-route`) → 404. So the live API **serves Kaira routes**, which the previous `main` (`e0d2880`, `routers/api.py` only) does **not** have. The live API is therefore not running `e0d2880` code. These routes were **not probed before the push**, so this session cannot tell whether that code was already live (for example, a deploy from another branch earlier) or was deployed after the push. Telling the versions apart read-only is not possible: the one observable difference (sign-in timing) would write an audit row to the production database, so it was not tried |
| Deployment IDs | **Not verified** (no Render or Vercel access to the production projects). Not claimed unchanged |
| Migrations / data | None run by this session. No production write requests were made (only GET requests) |

**Owner action now:** open Render → `secondseat-api` (`srv-dbs56ae7bikc73ekk6ng`) → Events / Deploys. If a deploy of
`99e1f80` (or any deploy after 19:33Z) appears, it was triggered despite the safeguard. In that case, do not run
migrations; roll back to the previous deploy or cancel it, then report. If the latest deploy predates the push, production
was already serving Kaira-era code before this release and nothing changed.

## Earlier verdict (before the owner configured the safeguards): BLOCKED BEFORE PUSH

**Second attempt (30 Nov 2026, after the owner said "go ahead"): still blocked, for the same two reasons.**
- No Render tool is available in this session (a tool search for "render" finds none; there is no CLI and no API key).
- The Vercel connector still lists only the team "vikramdevunuri6's projects", with 0 projects matching "secondseat".

So neither Render Auto-Deploy nor Blueprint Auto Sync could be disabled and read back, and neither the Vercel
`main` block nor any deployment IDs could be verified. No push was made.

**Scheduler workflow** (`.github/workflows/sunday-scheduler.yml`, new on `main` with this push): it **cannot affect
production.**
- It has `permissions: {}`, deploys nothing and calls no deploy hook.
- It exits 0 with a notice when `SUNDAY_API_URL` or `SUNDAY_CRON_TOKEN` is unset.
- Even if they were set to the production API, the live service runs `main`'s old code, which has no
  `/api/sunday/internal/scheduled` route, so the call returns 404 and changes nothing.
- The repository's secrets could not be listed (no `gh` CLI); neither case changes production.

Two mandatory safety conditions **cannot be verified** from this session, so `main` and the tag were **not pushed**, as
the release instructions require.

1. **Render: the effective auto-deploy setting of `secondseat-api` cannot be read or changed.**
   - The Render connector needs authorisation (`/mcp` in an interactive Claude Code session).
   - There is no Render CLI and no `RENDER_API_KEY` on this machine.
   - So `autoDeployTrigger: off` on the live service cannot be set or verified, and neither can its baseline deploy ID
     or commit.
2. **Vercel: the `secondseat-web` project is not visible.**
   - The only team the claude.ai Vercel connector can access is "vikramdevunuri6's projects"
     (`team_DZmkZeOxWYOkWADuf0UYpAIP`); searching it for "secondseat" returns 0 projects.
   - So the project ID, root directory, production branch, baseline deployment and the effect of the branch rule cannot
     be verified.

## Git state (verified)

| Item | Value |
|---|---|
| Repository | `https://github.com/Tapanp1710/secondseat.git` |
| Working copy | `E:\Kaira-R10-Hardening`; working tree clean |
| Product release | `e1df212` = tag `r10-product-complete` (annotated; not moved) |
| Safety-only commits on top (local) | `5f06872` chore(release): disable Vercel auto-deploy from main (`apps/web/vercel.json` and `vercel.json`: `git.deploymentEnabled.main = false`; no existing Vercel config existed to merge). `8051f8d` chore(release): turn off Render auto-deploy for `secondseat-api` in the Blueprint (`render.yaml`: `autoDeployTrigger: "off"` replaces `autoDeploy: true`). Plus the commit adding this report |
| Local `main` | the release + the safety commits (fast-forward of `origin/main`; nothing to force) |
| `origin/main` | `e0d2880`, unchanged; local is 0 behind |
| Remote tag `r10-product-complete` | not present on the remote |
| Recovery references | `r10-pre-orb-f7996ef`, `r10-hardened-final`, earlier tags, all unchanged |

## Production baseline (public checks only; no settings were read)

| Service | Evidence | Check at 2026-11-29T19:23Z |
|---|---|---|
| Frontend | https://secondseat-web.vercel.app (Vercel project `secondseat-web`; documented root `apps/web`, `docs/DEPLOYMENT_RUNBOOK.md` on `main`) | HTTP 200; Next.js build ID `34ejfVRO3BFjYkjOq_i3a` (fingerprint for detecting any change) |
| API | https://secondseat-api.onrender.com, Render service `srv-dbs56ae7bikc73ekk6ng`, branch `main`, "auto-deploy on commit" (`docs/RELEASE_HANDOFF.md` on `main`) | `/api/health` HTTP 200 `{"status":"ok","database":"ok","version":"1.0.0"}` (35 s cold start) |

Neither deployment ID nor deployed commit could be read; that needs platform access.

## Other deployment paths (verified in the repository)

| Path | Finding |
|---|---|
| `.github/workflows/ci.yml` (push to `main`, PRs) | Tests only. Migrations run against its own `localhost` Postgres service container. **No deploy, no production access** |
| `.github/workflows/alert-scan.yml` | Already on `main` (cron). Unchanged by this push |
| `.github/workflows/sunday-scheduler.yml` | **New on `main` with this push:** a 30-minute cron that calls `SUNDAY_API_URL/api/sunday/internal/scheduled` if that secret is set. It does not deploy; against the old production API it would get 404 (noise only). If the secret is unset it fails. Optional: disable it in GitHub → Actions until a Kaira API exists |
| Tag-triggered workflows | None |
| Deploy hooks / deploy API calls in workflows | None |
| Production migrations | None run by any workflow; the Render start command does not migrate |
| Blueprint (`render.yaml`) | **Risk if `secondseat-api` is Blueprint-synced:** this release also changes its start command (removes `--forwarded-allow-ips='*'`) and adds `TRUSTED_PROXY_HOPS=2`. A Blueprint sync would apply those to production. Whether the service is Blueprint-managed must be checked in Render |

## How to unblock (any one path; then say "go")

1. **Connect the platforms to Claude.** Authorise the Render connector (`/mcp` in an interactive Claude Code session),
   and connect the claude.ai Vercel connector to the account that owns `secondseat-web`. Claude then:
   - sets and re-reads `autoDeployTrigger: off` on `srv-dbs56ae7bikc73ekk6ng`;
   - pauses any Blueprint sync;
   - records both baseline deployment IDs and commits;
   - verifies the Vercel root directory and branch rule;
   - pushes `main` and the tag;
   - confirms production did not change.
2. **Or do the two settings yourself, then tell Claude the results.**
   - Render → `secondseat-api` → Settings → Build & Deploy → **Auto-Deploy: Off**. If Blueprints lists this service,
     also turn off the Blueprint's auto-sync.
   - Vercel → `secondseat-web` → Settings → Git: confirm **Root Directory** (expected `apps/web`) and that the
     production branch is `main`. Settings → Git → Ignored Build Step → "Don't build anything" gives full certainty;
     `5f06872` adds the same rule in code.
   - Then say "go". Claude pushes with explicit refspecs, no force:
     `git push origin refs/heads/main:refs/heads/main refs/tags/r10-product-complete:refs/tags/r10-product-complete`.
     It then checks the remote SHAs, the CI runs, the frontend build ID and API health, and that no new deployment
     appeared.

Nothing was deployed, no setting was changed on any platform, no migration ran, and no container or process was
stopped (`kaira-video` on 3330, `kaira-r10-testdb` and `E:\kaira-r10-logs` untouched).

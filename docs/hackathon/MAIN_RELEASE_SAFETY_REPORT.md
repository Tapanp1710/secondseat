# Main release safety report (30 Nov 2026)

## Verdict: BLOCKED BEFORE PUSH (nothing pushed, production untouched)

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

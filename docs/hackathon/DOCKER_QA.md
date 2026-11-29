# Docker QA: Kaira local demo stack (R10 final)

Reviewer: agent `docker-qa`. Date: 2026-11-29. Commit reviewed: `f5ec393` on `hackathon/sunday-autonomous-build`.
Method: **read-only**. I read the files and ran `docker compose config`, `docker ps`, `docker logs`, `docker image inspect`,
`docker history`, `docker volume ls/inspect` and `docker system df -v`, plus `curl` GETs against http://localhost:3300.
I did not create, start, stop, rebuild or prune any container, image or volume. Application code was not changed.

Files reviewed: `docker-compose.kaira.yml`, `deploy/kaira/Dockerfile.api`, `deploy/kaira/Dockerfile.web`,
`deploy/kaira/setup.sh`, `deploy/kaira/api.sh`, `.dockerignore`, `apps/sunday/.dockerignore`, `docs/hackathon/DOCKER.md`,
`README.md`, `docs/hackathon/README.md`, `scripts/migrate.py`, `scripts/set_role_passwords.py`,
`scripts/create_demo_users.py`, `scripts/seed_sunday.py`.

## Findings

None of these findings blocks the demo. The stack is running and healthy.

| # | Severity | Finding | Evidence | Proposed minimal fix |
|---|---|---|---|---|
| 1 | Medium (docs) | If you change `KAIRA_DEMO_PASSWORD` after the first run, the demo accounts keep the old password. The "fill" button gets the new one (it is baked into the web build), so sign-in fails. DOCKER.md presents the variable as a plain setting. | `scripts/create_demo_users.py:28-31` and `scripts/seed_sunday.py:166-172` skip users that already exist. The docstring of `create_demo_users.py:1` says "Create (or replace)", but the script never replaces. | DOCKER.md Settings: add "applies to a fresh database only: run `down -v` after changing it". Also fix the docstring to say "Create". |
| 2 | Medium (docs) | If you change `KAIRA_DB_PASSWORD` after the volume exists, `setup` fails to authenticate. The Postgres image applies `POSTGRES_PASSWORD` only when it first creates the database. | `docker-compose.kaira.yml:20` (`POSTGRES_PASSWORD`) and the persistent `kaira-db` volume. | Add the same note to DOCKER.md: "change it only together with `down -v`". `KAIRA_API_DB_PASSWORD` and `KAIRA_SEEDER_PASSWORD` are fine, because `setup.sh` re-applies them on every run. |
| 3 | Low (docs) | DOCKER.md has no notes for Windows, macOS or Linux. The troubleshooting line `KAIRA_WEB_PORT=3400 docker compose ...` (DOCKER.md:68) is bash-only and fails in PowerShell and cmd. | DOCKER.md:68. DOCKER.md never mentions PowerShell, Windows, macOS or Linux. | Add one line: PowerShell `$env:KAIRA_WEB_PORT=3400; docker compose -f docker-compose.kaira.yml up --build`. Or say "or put `KAIRA_WEB_PORT=3400` in `.env`". Optionally add "Windows: Docker Desktop with WSL 2; line endings are enforced by `.gitattributes`". |
| 4 | Low (docs) | Step 1 of DOCKER.md names the landing button *Open the demo shop*, but the app's button reads **Sign in to the demo shop**. docs/hackathon/README.md:8 has the correct label. | DOCKER.md:22 vs `apps/sunday/app/page.tsx:29`. | Change DOCKER.md:22 to "*Sign in to the demo shop*". |
| 5 | Low (docs) | DOCKER.md says to put overrides in a `.env` "next to the compose file". That is the repository root, which **already has a git-ignored `.env`** for development. Compose reads it for interpolation. Today this is harmless: it has no `KAIRA_*` or `COMPOSE_*` names (I checked names only). | `ls -a` of the repository root; DOCKER.md:49. | Change the wording to "add `KAIRA_*` lines to the root `.env` (git-ignored), or export them in your shell". |
| 6 | Low (latent) | The web runtime image does not copy `apps/sunday/public/`. Today `public/demo/` is empty, and `DemoRecording.tsx` hides itself when the HEAD request for `/demo/counter_clear.wav` fails, so nothing is broken. If demo WAVs or other static files are added later, they will be missing from the Docker build. | `deploy/kaira/Dockerfile.web:23-26` (only `package.json`, `node_modules`, `.next` and `next.config.mjs` are copied); `apps/sunday/components/DemoRecording.tsx:17`. | Add `COPY --from=build /web/public ./public` to the runtime stage. |
| 7 | Low (size) | The web image is 818 MB: `node_modules` is 534 MB even after `npm prune --omit=dev`, and `.next` is 84 MB, which probably includes `.next/cache`. The api image is 280 MB. This matters only for disk space. DOCKER.md's "about 3 GB" estimate is consistent with this. | `docker history kaira-web`. | Optional: add `&& rm -rf .next/cache` after `npm run build`. Larger saving: `output: 'standalone'` in `next.config.mjs` (this is an application change, so not for this release). |
| 8 | Info | The API logs one WARNING at start: the `ask_intent.e5-small` model artifact is unavailable, so it uses rules only. This is expected, because model artifacts are built locally and git-ignored. | `docker logs kaira-api-1` (19:50:49). | Optional: add a DOCKER.md troubleshooting row: "this warning is expected; Ask uses rules only in Docker". |
| 9 | Info | `setup` also creates the four legacy SecondSeat demo accounts (`*@demo.secondseat.app`) with the same demo password. | `docker logs kaira-setup-1`; `scripts/create_demo_users.py:12-17`. | None needed (synthetic data). Optionally mention it in DOCKER.md so a reviewer is not surprised. |
| 10 | Info | Something on the **host** (not this stack) answers `localhost:8010` with HTTP 500. `kaira-api-1` does not publish 8010. | `curl localhost:8010/api/health` returned 500; `docker ps` shows `8010/tcp` unpublished. | None. It confirms that only 3300 is published. |

### Demo-fill password in the web build

The password is acceptable for **local use only**. `NEXT_PUBLIC_DEMO_PASSWORD` is set as a build arg in
`docker-compose.kaira.yml:69` and is therefore readable in the client JavaScript bundle. It protects only synthetic
accounts in a database that exists only on the compose network, and the same value is already published in DOCKER.md and
the README. Two conditions must hold:

- The `kaira-web` image built by this compose file must never be pushed or deployed publicly.
- Any hosted deployment must build without these args. When they are empty, the button is hidden (`apps/sunday/app/login/page.tsx:49`).

Recommendation: add one sentence to DOCKER.md saying so.

## Verified items

- **Compose file is valid.** `docker compose -f docker-compose.kaira.yml config --quiet` succeeds. The project name is `kaira`, the network is `kaira_default` and the volume resolves to **`kaira_kaira-db`** (the only volume).
- **Ports.** Only `3300 -> 3200` is published (`kaira-web-1 0.0.0.0:3300->3200/tcp` at review time; since rc2 the compose file binds `127.0.0.1:3300` only). `db` (5432/tcp) and `api` (8010/tcp) are unpublished. `KAIRA_WEB_PORT` also feeds `ALLOWED_ORIGINS`, so changing the port keeps CORS correct.
- **Startup order.** `db` must be `service_healthy` (`pg_isready`). Then `setup` must be `service_completed_successfully`. Then `api` must be `service_healthy` (`/api/health`, which queries the database and returns `{"database":"ok"}`). Only then does `web` start. `setup` has `restart: "no"`; `api` and `web` have `unless-stopped`.
- **Current health.** `kaira-db-1`, `kaira-api-1` and `kaira-web-1` are all Up (healthy). `kaira-setup-1` exited with code 0.
  - `GET /` returns 200. `GET /api/health` through the web proxy returns 200 with `status ok, database ok`.
  - The security headers `X-Frame-Options: DENY` and the CSP are present.
  - The logs contain no ERROR, Traceback or FATAL lines. The only warnings are the expected initdb "trust for local connections" warning and the model-artifact warning (finding 8).
- **Setup run.** All 35 migration files were applied in order; the numbering gaps 0008, 0009, 0023 and 0035 also exist in `database/migrations`. Both role passwords were set. Seven demo users were created. The seed reported Kirana with 30 products and 45 orders, WovenWhale with 10 products and 46 orders, and suppliers linked.
- **Non-root users.**
  - The api image runs as `kaira` (uid 10001), confirmed with `docker image inspect`.
  - The web image runs as `node` (uid 1000).
  - The setup job reuses the api image, so it is also non-root.
- **No secrets in the images.**
  - Image `Config.Env` holds only base and runtime variables; there is no password or `JWT_SECRET`. The web image env does not include the `NEXT_PUBLIC_*` build args, because the runtime stage is a fresh stage.
  - **API image:** `.dockerignore` is an allow-list containing only `requirements.txt`, `apps/api/secondseat`, the migrations, five scripts and `deploy/kaira`. It excludes `__pycache__`, `*.pyc` and `sunday/fixtures`.
    - `docker history` shows the copied package is 1.94 MB, compared with 7.4 MB on disk.
    - There are no `.env*`, `*.db`, `*.sqlite`, `*.pem` or `*.key` files under `apps/api/secondseat`.
    - `.kaira-models` is not copied.
  - **Web image:** `apps/sunday/.dockerignore` excludes `node_modules`, `.next`, `test-results`, `playwright-report`, `.env` and `.env.*`. The build stage also runs `rm -f .env.local`. The runtime stage copies only the four build outputs, so tests, e2e and sources never reach it.
  - Dev dependencies are pruned (`npm prune --omit=dev`). The production dependencies are next, react, react-dom and lucide-react.
- **Runtime secrets.**
  - `JWT_SECRET` is either supplied or generated per container run in `api.sh`.
  - Role passwords are written to a `mktemp` file and deleted right after use. They are stored as SCRAM verifiers only.
  - Demo passwords are stored as bcrypt hashes only.
- **Line endings.** `git ls-files --eol` shows `i/lf w/lf` for both `.sh` files, both Dockerfiles, the compose file and both `.dockerignore` files. `.gitattributes` has `* text=auto eol=lf`, so a Windows checkout keeps LF.
- **`setup.sh` is idempotent.** It uses `set -e` and fails fast on missing variables.
  - `migrate.py` records the sha256 of each applied migration, skips applied files, and refuses edited ones.
  - `set_role_passwords.py` runs `ALTER ROLE` again, which is harmless.
  - `create_demo_users.py` skips existing users.
  - `seed_sunday.py` uses `on conflict do nothing` for businesses, members and suppliers. It leaves an existing catalogue untouched and only merges missing aliases. It refuses non-local hosts unless the host is named (`--allow-remote-host db`).
  - Exception: changed passwords are not re-applied to existing data (findings 1 and 2).
- **Reset.**
  - `down -v` removes only `kaira_kaira-db`, plus the `kaira_default` network.
  - It does not touch the volumes of other projects, which belong to different compose projects.
  - The documented reset sequence is correct: `down -v`, then `up --build`.
- **Docs consistency.** The run command and URL agree in README.md:4, docs/hackathon/README.md:8 and DOCKER.md:17-20. The paths in DOCKER.md exist. Except for findings 1-5, a new developer can follow it as written.

## Storage ownership (read-only inventory, nothing deleted)

C: has 255 MB free (100% used). Docker reports 43 images (3.3 GB), 135 volumes (**30.13 GB**, of which 26.85 GB is reclaimable) and 0 B of build cache.

| Volume | Owner | Size | In use by |
|---|---|---|---|
| `kaira_kaira-db` | **This Kaira demo** (labels `com.docker.compose.project=kaira`, volume `kaira-db`) | 65 MB | `kaira-db-1` |
| `696580e6…` (anonymous) | SecondSeat dev/test DB from `docker-compose.yml`, which has no named volume | **2.71 GB** | `secondseat-db-1` and `secondseat-db-alt` (both exited) |
| `kaira-backend_kaira_pgdata` | Codebenders "kaira-backend" (a different project) | 377 MB | `kaira-backend-db-1` |
| `algohire_pgdata` | algohire | 128 MB | `algohire-postgres-1` |
| `2fdcce56…`, `830e0e1e…` | algohire redis / rabbitmq | under 1 MB | algohire containers |
| 129 other anonymous volumes | **Unknown owner:** no compose labels, no container attached | about 26.8 GB total, mostly 185-245 MB each, created 2026-11-12 to 11-28 | none |

The 129 unattached volumes match the size of a populated Postgres data directory, so they are probably left over from earlier
`postgres:17` test or dev containers. Their owner cannot be proven from labels. I recommend the owner of the machine reviews
them; I did not prune anything.

Images named `kaira-backend:*` and `kaira-frontend:*` belong to the Codebenders project, not to this repository. This Kaira's
images are `kaira-api:local` (280 MB) and `kaira-web:latest` (818 MB).

## Final hardening round (29 Nov 2026, branch `r10-final-hardening`)

| Check | Result |
|---|---|
| Separate test stack `docker compose -p kaira-test -f docker-compose.kaira.yml -f docker-compose.kaira.test.yml up -d --build` (KAIRA_WEB_PORT=3310) | First build **failed**: the root `.dockerignore` allow-list excluded the new visitor scripts (fixed in `542a57d`); second build healthy (db, api, web) on 127.0.0.1:3310, own volume `kaira-test_kaira-db`, own API image tag |
| Full Playwright suite on the test stack (46 tests) | **44 passed, 2 skipped, 0 failed** (3.0 min). Skips: `demo-recording` (the demo WAV is not in the web image) and `live-voice` (needs a real server speech model). The test stack used `LIVE_STT_PROVIDER=dev_fixture` (fixed synthetic script, labelled "Simulated (development)", refused in production) and `LOGIN_ATTEMPTS_PER_MINUTE=300`; failure limits stayed at their defaults |
| Public mode in the image: `run --rm -e KAIRA_PUBLIC_DEMO=1 setup` | Migrations and role passwords only; "public demo mode: no shared demo logins"; exit 0 |
| `scripts/provision_demo_visitors.py` inside the API image | 2 isolated shops created; login file `-rw-------` |
| Visitor probe through the web proxy (127.0.0.1:3310) | Visitor signs in (role `viewer`), sees only their own shop (potatoes 55.5 kg at ₹40), other visitor's shop and both shared shops → 404, wrong password → 401 (the captured synthetic test logins were deleted afterwards) |
| Public web build guard (`--build-arg KAIRA_PUBLIC_DEMO=1` with a demo password) | Build refused at the guard step |
| Test stack teardown | `down -v` with `-p kaira-test` only: removed `kaira-test_kaira-db`; `kaira_kaira-db` and all other volumes untouched |
| Retained local demo rebuilt with the final code (`docker compose -f docker-compose.kaira.yml up -d --build`, volume kept) | db, api, web healthy; web on 127.0.0.1:3300; `e2e/r10-voice-ledger.spec.ts` **2 / 2 passed** |
| Disk | C: 15.47 GB free at the start of the round → 6.1 GB after the builds (Docker's disk image on C: grows and does not shrink by itself); E: 30.6 GB. No prune, no volume deletion |

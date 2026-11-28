# Run Kaira with Docker

One command starts the whole demo: Postgres 17, a one-shot setup job (migrations + synthetic demo data), the FastAPI
API and the Next.js web app. All data is synthetic.

## Requirements

- Docker Desktop (or Docker Engine) with Compose v2.
- About 3 GB of free disk for images; the first build takes a few minutes.
- Chrome or Edge to use voice input (other browsers still work by typing).

## Start

From the repository root:

```bash
docker compose -f docker-compose.kaira.yml up --build
```

Wait for `web` to be healthy, then open **http://localhost:3300**.

1. *Sign in to the demo shop* → on the sign-in page press **Fill the demo shop owner account**, then **Continue**.
2. Choose **Sharma Kirana Store** → **Start at the counter**.

Demo account: `ravi.kirana@demo.sunday.app`, password `KairaDemo-2026` (synthetic; change it with
`KAIRA_DEMO_PASSWORD`).

## What runs

| Service | What it does | Port |
|---|---|---|
| `db` | Postgres 17 with the Supabase compatibility shim; data in the `kaira-db` volume | internal only |
| `setup` | `deploy/kaira/setup.sh`: `scripts/migrate.py` (checksummed migrations), application role passwords, demo accounts, demo shop. Idempotent; exits when done | none |
| `api` | `uvicorn secondseat.main:app` on 8010; health check `/api/health`; starts only after `setup` succeeded | internal only |
| `web` | `next start` on 3200, published as 3300; forwards `/api/*` to `api` (same-origin cookies) | **3300** |

Only port 3300 is published, so the stack does not collide with a local development database (54330) or dev servers
(3100 / 3200 / 8010).

## Settings (optional)

| Variable | Default | Meaning |
|---|---|---|
| `KAIRA_WEB_PORT` | `3300` | Host port of the web app |
| `KAIRA_DEMO_PASSWORD` | `KairaDemo-2026` | Password of the synthetic demo accounts (also used by the "fill" button). Set it before the first start; changing it later needs `down -v` (existing accounts keep the old password) |
| `KAIRA_JWT_SECRET` | random per API start | Session signing key (≥ 32 chars); unset = sessions end when the API restarts |
| `KAIRA_DB_PASSWORD`, `KAIRA_API_DB_PASSWORD`, `KAIRA_SEEDER_PASSWORD` | local demo values | Postgres superuser and application role passwords (internal network only) |

Put overrides in your shell (bash: `KAIRA_WEB_PORT=3400 docker compose …`; PowerShell: `$env:KAIRA_WEB_PORT=3400; docker compose …`). The repository root already has a development `.env` that Compose also reads; it contains no `KAIRA_*` names, so add overrides there only if you know it is yours (never commit it). Changing `KAIRA_DB_PASSWORD` or the role passwords after the first start needs `down -v`. The images contain no
secrets; everything is passed at run time.

## Everyday commands

```bash
docker compose -f docker-compose.kaira.yml ps                 # health of each service
docker compose -f docker-compose.kaira.yml logs -f api web    # follow logs
docker compose -f docker-compose.kaira.yml restart api web    # restart; data is kept
docker compose -f docker-compose.kaira.yml down               # stop; data is kept in the volume
docker compose -f docker-compose.kaira.yml down -v            # stop AND delete the demo database (full reset)
```

**Reset the demo**: `down -v` then `up --build`. This deletes only this stack's `kaira-db` volume.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `port is already allocated` for 3300 | `KAIRA_WEB_PORT=3400 docker compose -f docker-compose.kaira.yml up --build` (PowerShell: `$env:KAIRA_WEB_PORT=3400` first) |
| The demo is not reachable from another device | By design: the web port is bound to 127.0.0.1. Read SECURITY_RELEASE_AUDIT.md before exposing it |
| `setup` exited with an error | `docker compose -f docker-compose.kaira.yml logs setup`; a half-initialised volume can be reset with `down -v` |
| Signed out after restarting the API | Expected without `KAIRA_JWT_SECRET` (a new random key is generated); sign in again |
| *Speak* button disabled / "no built-in speech recognition" | Use Chrome or Edge; allow the microphone for `localhost`. Typing and OS dictation still work |
| "The browser's speech service could not be reached" | Browser speech recognition needs internet access; type or dictate instead |
| Live server listening says "not available" | Expected in Docker: server-side transcription is off (`LIVE_STT_PROVIDER=none`); the browser *Speak* path is used instead |

## Without Docker (development)

See `docs/sunday/ENVIRONMENT_SETUP.md`: Python 3.11 venv + `apps/api/requirements-dev.txt`, `docker compose up -d`
(test database on 54330), `scripts/migrate.py`, the seed scripts, `uvicorn secondseat.main:app --port 8010`, and
`npm run dev` in `apps/sunday` (port 3200).

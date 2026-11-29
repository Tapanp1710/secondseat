# Storage and repository recovery (29 Nov 2026, start of the final hardening round)

Checked before any build, test, agent launch or Docker operation.

## Disk

| Drive | Free at start | Notes |
|---|---|---|
| C: | 15.47 GB | Was 0 MB at the end of the previous round; space was freed by the owner |
| D: | 26.01 GB | Not used |
| E: | 30.65 GB | Working copy, logs, test database files are written here where possible |

Docker Desktop's disk image is still on C: (`C:\Users\Tarun Pendyala\AppData\Local\Docker\wsl\data\ext4.vhdx`, 43.15 GB
allocated). It was not moved (relocation is an owner decision in Docker Desktop → Settings → Resources → Advanced).
With 15 GB free on C:, builds were run one at a time and disk was re-checked between them (see the end of this file).

`docker system df` at start: images 3.39 GB (2.93 GB reclaimable), 135 local volumes 30.13 GB (26.98 GB not attached to a
container), build cache 0.99 GB. **Nothing was pruned or deleted.** Unattached volumes belong to other projects
(algohire, CodeBenders, CallKaro, earlier SecondSeat runs) or are unknown and are not disposable.

## Docker state at start

| Container / volume | State | Action |
|---|---|---|
| `kaira-web-1`, `kaira-api-1`, `kaira-db-1`, `kaira-setup-1` (this repo, project `kaira`) | Exited (stopped cleanly last round) | Left stopped; restart with `docker compose -f docker-compose.kaira.yml up -d` |
| `kaira_kaira-db` volume (retained demo database) | Present | Not touched; never `down -v` |
| `kaira-backend-api-1`, `kaira-backend-db-1` (`kaira-backend_kaira_pgdata`) | Running, healthy | A different project; not touched |
| `secondseat-db-1`, `secondseat-db-alt` | Exited | Not touched |

## Processes using the repository

| PID | Process | Port |
|---|---|---|
| 8976 | `node …\secondseat\apps\sunday\node_modules\next\dist\server\lib\start-server.js` (dev web server of this repo) | 3200 |
| 24536 | `python -m uvicorn secondseat.main:app --port 8010` (dev API of this repo) | 8010 |

Both are leftovers from earlier rounds of this repository. They were left running (not needed, not in the way).

## Git

| Check | Result |
|---|---|
| Original checkout | `C:\Users\Tarun Pendyala\Desktop\hackathon\secondseat`, branch `hackathon/sunday-autonomous-build` |
| HEAD | `6287416` = tag `r10-submission-6287416` |
| Working tree | Clean (no modified or untracked files under the repository) |
| Divergence | 39 commits ahead of `origin/hackathon/sunday-autonomous-build`, 0 behind; nothing pushed; `main` untouched |
| Release tags | `r10-start-c8fd446`, `r10-rc1-084a50d`, `r10-rc2-c95041b`, `r10-final-f5ec393`, `r10-submission-6287416`, all present and pointing at their commits |
| Other worktrees | 14 earlier round worktrees under `hackathon/sunday-wt/` (unchanged) |

## Working copy for this round

`git worktree add E:\Kaira-R10-Hardening -b r10-final-hardening 6287416`

* Same repository object store as the original checkout (so every tag and branch is shared and preserved); new branch
  `r10-final-hardening` starting at the verified release; the original branch and its checkout are untouched and remain
  the recovery point.
* `E:\Kaira-R10-Hardening` did not exist before; nothing was overwritten.

## Media masters

The external folders `E:\kaira-video` (v1/v2 masters, narration WAVs, screen recording) and `E:\kaira-qa` named in the
previous round's documents **no longer exist** (removed while disk space was being recovered). The narrated MP4 in the
repository (`docs/hackathon/media/kaira-narrated-walkthrough.mp4`, 3,687,159 bytes, SHA-256 `7998e28af996d51f…`) is
intact and is now the only master; its video stream can be recovered losslessly with `ffmpeg -an -c:v copy`.

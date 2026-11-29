# Test environment notes: Playwright against a separate Docker stack (`kaira-test`)

Release `6287416`, branch `r10-final-hardening`. Synthetic data only. Nothing here was run against a hosted service.
Written from reading the specs, the API and the Compose files; the only command run was the read-only
`docker compose ... config`. The original failing run's output was not saved, so the login-failure attribution below is
an inference (stated as such), not a record.

## 1. The earlier Docker run: 29 passed, 5 failed, 2 skipped

`npx playwright test --list` reports **46 tests in 14 files**, but 29 + 5 + 2 = 36. The missing 10 fit Playwright's
"did not run": `sunday.spec.ts:87`, `r3-contract.spec.ts:48` and `workflows.spec.ts:55` use
`test.describe.configure({ mode: 'serial' })`, so one failure in a file stops the rest of that file. (For example, if
`sunday.spec.ts` test 2b (the third of its 13) failed at sign-in, the other 10 would not run.) So the run probably did not test
**all** the login-heavy specs, and a clean run is needed, not just the 5 re-runs.

### The 2 skipped (certain)

| Spec | Condition | Why it skips on the Docker stack |
|---|---|---|
| `e2e/live-voice.spec.ts:19` | `test.skip(!REAL \|\| !WAV \|\| !ENROL, ...)` where `REAL = SUNDAY_REAL_STT === '1'`, `WAV = NEGOTIATION_WAV`, `ENROL = ENROL_WAV` | Not set. It also needs `LIVE_STT_PROVIDER=faster_whisper` (asserts `transcript_origin == 'live_stt'`, line 52); the API image does not install `requirements-stt.txt`. Skipped on the dev stack too. |
| `e2e/demo-recording.spec.ts:9` | `test.skip(!wav.ok(), ...)` on `GET /demo/counter_clear.wav` | The web image has no `public/` (Dockerfile.web copies only `.next`, `node_modules`, `package.json`, `next.config.mjs`; and `public/demo/*.wav` is gitignored, not in the worktree). If the wav were served, line 16 `test.skip(!prov.ready, ...)` would apply with `LIVE_STT_PROVIDER=none`. |

Conditional (did not trigger before, could in principle): `e2e/r10-voice-ledger.spec.ts:112`
`test.skip(!d, 'no decision proposed for this exchange')`.

### The 2 live-STT failures (certain from the code)

Both open a server live stream **before** touching the microphone (`apps/sunday/lib/audio.ts:556-557`:
`deps.start()` then `if (!s.provider.ready) throw ...`; `getUserMedia` only at line 576 via `openMic`). With
`LIVE_STT_PROVIDER=none` the server refuses (`apps/api/secondseat/sunday/live.py:221-223`, 503 `stt_unavailable`), so:

| Spec | Failing assertion | With provider `none` |
|---|---|---|
| `e2e/mic-denied.spec.ts:21` | line 25: expects `Microphone permission was denied \| No microphone was found \| could not open the microphone` | The page shows "Speech recognition is not available on this server" instead, because the server refused before the mic was opened. |
| `e2e/failure-modes.spec.ts:58` ("network loss during capture") | line 61: `Stop listening` visible within 20 s | Capture never starts. |

`e2e/failure-modes.spec.ts:48` (server STT unavailable) mocks the 503 itself (`page.route(.../live)`), so it passes either
way.

### The 3 login failures (inferred)

Every spec signs in through `/login` → Next.js proxy → API (`routers/api.py` login). With `TRUSTED_PROXY_HOPS=0` the
client key is the TCP peer, i.e. the **web container**, for every test. Before this round's change, every attempt,
successful ones included, counted against `LOGIN_RATE_LIMIT_PER_MINUTE=10` per address. The suite signs in about 50 times
(`login(page` calls per file: sunday 12, workflows 7, r3-contract 7, intelligence 6, plus 3 inline sign-ins and
branding's per-business loop), so back-to-back short tests can go over 10 in a minute. The failing sign-in then stays on `/login` and
`expect(page).toHaveURL(/\/select$/)` (or `waitForURL(/select/)`) times out. Most likely in the quick, login-per-test files:
`sunday.spec.ts`, `intelligence.spec.ts`, `r3-contract.spec.ts`, `workflows.spec.ts`. The exact three cannot be recovered
without the original output. FINAL_VERIFICATION_REPORT.md says two of them passed when re-run alone, which fits this explanation.

With the coordinator's new interface (`apps/api/secondseat/routers/api.py:62-66` in the working copy):
`LOGIN_ATTEMPTS_PER_MINUTE` (all attempts per address, default 30) is checked first, and the 10/min per-address limit counts only **failures**.
Successful test sign-ins now cost only the 30/min budget. The test override raises that budget to 300 for the
single shared proxy address. Failure limits (per address 10, per account 10) stay at their defaults.

## 2. `dev_fixture` speech provider: what it is and whether it is safe here

`apps/api/secondseat/live/stt.py:84-109` (`DevFixtureProvider`):
- **It does not recognise speech and never inspects audio content.** For segment N of a stream it returns line N (cycling)
  of the fixed script `apps/api/secondseat/live/fixtures/dev_script.txt`. That is five synthetic lines about the synthetic
  "Saanjh Threads Coastal" project. A partial gets a prefix proportional to the audio duration only.
- Every utterance it produces is stored with `transcript_origin='dev_fixture'` (`kind = "development"`). The UI labels
  it **"Simulated (development)"** with the hint "Simulated transcript for development. It was not produced from real
  speech." (`apps/sunday/lib/transcript.ts:9`). Uploads keep that origin too (`sunday/live.py:328`: `upload` origin only
  when `prov.origin == 'live_stt'`). So it can never be shown as a real recognition result.
- **Refused in production:** `get_provider()` returns `None` when `name == "dev_fixture" and settings.is_production`
  (`stt.py:518-519`; `is_production` = `APP_ENV == "production"`, `config.py:12,124-125`). Covered by
  `tests/test_live_audio_unit.py:321` (`test_development_provider_is_never_available_in_production`) and
  `tests/test_env_files.py:90` (env_check flags it as a production problem).
- The script file is in the API image (`.dockerignore` allows `apps/api/secondseat`; only `secondseat/sunday/fixtures` is
  excluded, not `secondseat/live/fixtures`).

Conclusion: safe and usable for a **test-only** stack with `APP_ENV=development` (which the base compose file already
sets). It gives no fabricated results for real audio. It only labels fixed script lines as simulated. It lets
`mic-denied` and `failure-modes` network-loss open a stream. Neither asserts recognised words.

Note: the documented dev stack (docs/sunday/ENVIRONMENT_SETUP.md §2) ran **`faster_whisper`**, not `dev_fixture`. On it,
`demo-recording` passed (it asserts the words "potatoes" / "okay 55" and origin `upload`, which only real recognition
gives). TEST_RESULTS.md's wording "live-voice needs the dev-fixture speech provider" is inaccurate: live-voice needs
`faster_whisper` plus `SUNDAY_REAL_STT=1`, `NEGOTIATION_WAV` and `ENROL_WAV`. Proposed one-line doc fix (not applied):

```diff
-| Playwright, full suite, dev stack | **45 passed, 1 skipped** (`live-voice.spec.ts` needs the dev-fixture speech provider, not configured here) |
+| Playwright, full suite, dev stack | **45 passed, 1 skipped** (`live-voice.spec.ts` needs SUNDAY_REAL_STT=1, NEGOTIATION_WAV and ENROL_WAV with the API on faster_whisper; not set here) |
```

### One interaction to avoid: workflows.spec.ts + dev_fixture + a local wav

`e2e/workflows.spec.ts:146-151` uploads a recording into the WovenWhale meeting when the provider is ready **and**
`NEGOTIATION_WAV` or `<spec dir>/../public/demo/counter_clear.wav` exists **on the machine running Playwright**. The main
checkout (`C:\Users\Tarun Pendyala\Desktop\hackathon\secondseat\apps\sunday\public\demo\`) has those wavs. With
`dev_fixture`, the upload would add the five simulated Coastal lines to the meeting before analysis. That is not what
the test is about, and it could change its Analyse/Ask results. (Its `getByText('Recording')` check passes anyway,
because the "Upload meeting recording (WAV)" button text matches.) **Set `NEGOTIATION_WAV` to a path that does not exist**
for this run. The upload step is then skipped, exactly as on a provider-`none` stack. `live-voice` still skips, because it
also needs `SUNDAY_REAL_STT=1`.

## 3. The override file: `docker-compose.kaira.test.yml`

- Separate project `-p kaira-test` → containers `kaira-test-*`, network `kaira-test_default`, volume
  `kaira-test_kaira-db` (confirmed by `config`). The demo project `kaira` and its volume are untouched.
- **Port:** `docker compose version` = **v2.20.2**. `!override` / `!reset` need v2.24+, and a `ports:` entry in an
  override is *appended* to the base list, so the stack would also try 3300. Instead the base file's own
  `127.0.0.1:${KAIRA_WEB_PORT:-3300}:3200` is used with `KAIRA_WEB_PORT=3310`. The override's
  `ALLOWED_ORIGINS: http://localhost:${KAIRA_WEB_PORT:?...},http://127.0.0.1:${KAIRA_WEB_PORT}` makes `config`/`up` fail
  with a clear message if the variable is unset. This was verified: without it, `config` errors. With it, it publishes
  `127.0.0.1:3310->3200`.
- API image tag `kaira-api:test` for `setup` and `api`, so this build never re-tags the demo stack's `kaira-api:local`
  (the web image is project-scoped automatically: `kaira-test-web`).
- `api`: `APP_ENV: development` (stated explicitly), `LIVE_STT_PROVIDER: dev_fixture`, `LOGIN_ATTEMPTS_PER_MINUTE: "300"`.
  `LOGIN_RATE_LIMIT_PER_MINUTE`, `LOGIN_ACCOUNT_FAILURES_PER_MINUTE` and `TRUSTED_PROXY_HOPS` are left at their defaults.
- No secrets and no production settings. Passwords are the base file's synthetic defaults. `JWT_SECRET` stays empty, so
  `deploy/kaira/api.sh` generates a random one per container run. No fixture mounts are needed (the script ships in the image).

## 4. Commands for the coordinator

PowerShell (repository root `E:\Kaira-R10-Hardening`):

```powershell
cd E:\Kaira-R10-Hardening
$env:KAIRA_WEB_PORT = '3310'
docker compose -p kaira-test -f docker-compose.kaira.yml -f docker-compose.kaira.test.yml config --quiet   # sanity check
docker compose -p kaira-test -f docker-compose.kaira.yml -f docker-compose.kaira.test.yml up -d --build
docker compose -p kaira-test -f docker-compose.kaira.yml -f docker-compose.kaira.test.yml ps              # db, api, web healthy; setup exited 0
# provider check (expects "provider":"dev_fixture","ready":true once signed in; unauthenticated it may 401):
#   curl.exe -s http://127.0.0.1:3310/api/sunday/live/provider

# Playwright: node_modules exist only in the main checkout (same commit 6287416; the worktree's e2e/ is unchanged).
cd "C:\Users\Tarun Pendyala\Desktop\hackathon\secondseat\apps\sunday"
$env:E2E_BASE_URL = 'http://localhost:3310'
$env:E2E_PASSWORD = 'KairaDemo-2026'              # synthetic default of docker-compose.kaira.yml (KAIRA_DEMO_PASSWORD)
$env:NEGOTIATION_WAV = 'C:\does-not-exist\none.wav' # keeps workflows.spec.ts from uploading a local wav into dev_fixture
Remove-Item Env:SUNDAY_REAL_STT -ErrorAction SilentlyContinue
npx playwright test

# Tear down: removes ONLY the kaira-test project's containers, network and volume (kaira-test_kaira-db).
cd E:\Kaira-R10-Hardening
$env:KAIRA_WEB_PORT = '3310'
docker compose -p kaira-test -f docker-compose.kaira.yml -f docker-compose.kaira.test.yml down -v
Remove-Item Env:KAIRA_WEB_PORT, Env:E2E_BASE_URL, Env:E2E_PASSWORD, Env:NEGOTIATION_WAV
```

`down -v` is safe **only** with `-p kaira-test`. Without it the project name falls back to `name: kaira` and would delete
the demo volume `kaira_kaira-db`. Use the same `-f` pair for `down` as for `up`, so the override's `:?` guard is
evaluated (it refuses to run without `KAIRA_WEB_PORT`).

If the coordinator changes a spec in the worktree, copy that spec into the main checkout's `apps/sunday/e2e/` before running.
Specs under `E:\` cannot resolve `@playwright/test` (there is no `node_modules` on that drive).

Expected result: **44 passed, 2 skipped** (`live-voice`, `demo-recording`), with no login or live-STT failures. If a
sign-in still fails, check the API log for `429 rate_limited` on `login:` (budget) versus a real authentication error.

## 5. Still environment-limited, and why

| Spec | Why it cannot run on this stack | Where it is covered |
|---|---|---|
| `live-voice.spec.ts:18` | Needs real recognition (`faster_whisper`, not in the API image) plus `SUNDAY_REAL_STT=1`, a two-voice `NEGOTIATION_WAV` and `ENROL_WAV`; asserts origin `live_stt`. `dev_fixture` must not stand in for it. | Dev-stack runs with faster_whisper (VOICE_TEST_REPORT.md) |
| `demo-recording.spec.ts:6` | The web image serves no `public/demo/*.wav`; and the test asserts real words ("potatoes", "okay 55") and origin `upload`, so with `dev_fixture` it would *fail* rather than pass if the wavs were served. Leave it skipped here. | Dev stack (45 passed run, TEST_RESULTS.md) |
| `mic-denied`, `failure-modes` network loss | Pass on this stack only because `dev_fixture` lets the stream open; they test browser/mic/network handling, not recognition. | This stack |

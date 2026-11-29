# Final owner actions (only what is still blocked)

Updated 29 Nov 2026, 20:45 IST. The cutoff time is unknown (the dashboard is not read), so do **A1 first**, and finish
before the cutoff. Never paste passwords, codes or tokens into chat.

## A1. Sign in to the participant dashboard (mandatory, 2 minutes)

- **Why:** the Round 2 statement, rubric, mandatory features, form fields and **cutoff time** are only there.
- **Done already:** public research; the compliance table is ready to fill (ROUND2_FINAL_COMPLIANCE.md); the Chrome
  extension is connected.
- **You do:** in Chrome, open the tab on **hackos.scaler.com/wispr** in the Claude tab group, click **Log in**, and
  finish the phone and code sign-in yourself. Then tell Claude "logged in".
- **Claude then:** reads the dashboard read-only (never submits), fills ROUND2_FINAL_COMPLIANCE.md and
  ROUND2_ALIGNMENT.md, and fixes the descriptions if the statement needs a different emphasis.
- **Risk if skipped:** missing a mandatory deliverable, or the deadline.

## A2. Voice tests (strongly recommended; possibly mandatory, see A1)

Chrome, http://localhost:3300 (the local demo is running). Sign in with *Fill the demo shop owner account*, go to
*Counter*, tick consent, then *Start*. Mark each line PASS / FAIL and send the list back (a short note on any failure).

| # | Test | Expected | Result |
|---|---|---|---|
| V1 | Language తెలుగు, tap *Speak*, allow the microphone | Chrome permission prompt; listening indicator | |
| V2 | Say line 1 of DEMO_SCRIPT_2MIN.md in Telugu | Words appear in the box, editable | |
| V3 | Fix a misheard word, then *Add* | Line added once, with your correction | |
| V4 | Say lines 2–4, *Add* each, then *End conversation* | Proposed sale 4 kg × ₹38 = ₹152 | |
| V5 | Language हिन्दी, say one line | Hindi words appear | |
| V6 | Language English, say one line | English words appear | |
| V7 | *Speak*, then stop, then *Speak* again | Recognition stops and restarts cleanly | |
| V8 | Double-click *Add* quickly | Exactly one line added | |
| V9 | Block the microphone (padlock → Microphone → Block), tap *Speak* | Friendly "microphone blocked" message; typing still works | |
| V10 | Click into the box, dictate one line with **Wispr Flow** | Text typed into the box; *Add* adds it once | |
| V11 | *Confirm* the proposed sale | Stock −4 kg, revenue +₹152 | |

- **Claude then:** records the results in VOICE_TEST_REPORT.md exactly as reported, keeping browser speech and Wispr Flow
  separate, and investigates and adds regression tests for any FAIL.
- **Risk if skipped:** the submission must keep saying "voice input not tested live".

## A3. Repository for judges (mandatory if the form asks for a repository link)

- **Current state:**
  - `Tapanp1710/secondseat` is **private**;
  - `r10-final-hardening` is not pushed;
  - `main` is untouched (`e0d2880`).
- **What would be pushed:** the branch `r10-final-hardening`, 47+ commits on top of
  `origin/hackathon/sunday-autonomous-build`.
  - All are Kaira R10 work.
  - The secret scan is clean, and no `.env`, credential or visitor-login files are included.
- **Command Claude would run:** `git push origin r10-final-hardening`.
  - No force, no tags, never `main`.
- **What the push triggers:**
  - no GitHub Actions workflow (CI runs only for `main`, `feature/**`, `feat/**`, `hackathon/**` and pull requests);
  - no Render or Vercel deploy (none is linked to this branch).
- **You decide:**
  1. "Approve push of r10-final-hardening to origin"; and
  2. whether judges get access by **making the repository public** (Settings → General → Danger Zone → Change
     visibility, done by you), or by adding judge accounts as collaborators.
  - Making it public also exposes the full history, including SecondSeat code. The history has been secret-scanned for
    this round, but review that you are comfortable with it.
- **Risk if skipped:** judges cannot see the code.

## A4. Upload the video (mandatory if a video is required)

- **File:** `E:\Kaira-R10-Hardening\docs\hackathon\media\kaira-narrated-walkthrough.mp4`.
  - 2:11, 3.7 MB;
  - SHA-256 `a9268c80c261ac03…`.
- **YouTube:**
  1. Go to Studio, choose *Create*, then *Upload*.
  2. Title: "Kaira: voice-first bookkeeping for kirana stores (India Runs on Voice)".
  3. Visibility: **Unlisted**.
  4. Description: "Synthetic demo data. Narration is a synthetic offline voice. Counter lines are typed in this
     recording; Speak and Wispr Flow dictation fill the same box."
  5. Subtitles: upload `kaira-narrated-walkthrough.srt` from the same folder.
- **Or Google Drive:** upload the file, then *Share*, then "Anyone with the link: Viewer".
- **Then:** paste the link to Claude. Claude checks it opens without sign-in and adds it to SUBMISSION_FORM_PACKAGE.md.
- If the limit is 2:00, tell Claude; a trimmed copy is made without touching the verified file.

## A5. Public live link (only if A1 shows it is required)

- **Ready:** a single-container public image, verified locally (26/26 checks), with the API private inside the container.
  - Blueprint: `deploy/render.kaira-public.yaml`.
  - Steps: DEPLOYMENT_RUNBOOK.md §0 and §3–§8.
- **You do:**
  1. Connect Render to Claude (`/mcp` in an interactive Claude Code session), or create the services yourself in the
     Render dashboard.
  2. Approve the exact target:
     - **one free Render web service `kaira-demo`** (Singapore, Docker, branch `r10-final-hardening`, no auto-deploy);
     - **one NEW free Render Postgres `kaira-demo-db`** (synthetic data only; it expires after 30 days).
  3. A3's push is a prerequisite.
- **Cost:** 0. **Never used:** existing Supabase projects, SecondSeat production, CallKaro.
- **Risk if skipped:** no live URL. Submit the repository and the Docker instructions instead, which is fine unless the
  rules require one.

## A6. Submit the form (mandatory)

- **Ready:** SUBMISSION_FORM_PACKAGE.md (title, descriptions, architecture, languages, verified functionality,
  limitations), and the deck `docs/hackathon/deck/kaira-deck.pdf`.
- **You do:** fill and submit the form yourself, after the A3 and A4 links exist. Claude will not submit it.

# Official submission requirements: India Runs on Voice (Scaler × Wispr Flow), Round 2

Checked 30 Nov 2026. Sources: the public page `https://hackos.scaler.com/wispr/` and the dashboard page
`https://hackos.scaler.com/wispr/dashboard.html` as fetched **without signing in**.

> **Access blocker.** The signed-in participant dashboard (the authoritative Round 2 details) could not be opened from
> this environment: no browser session with the owner's sign-in was available. The fetched dashboard page rendered a
> generic panel that itself says "Test controls only. Quality results and scores are simulated", so its contents may
> not match what a signed-in participant sees. **Everything marked UNVERIFIED below must be read from the signed-in
> dashboard by the owner before submitting.** Nothing here is invented.

## What was found

| Item | Found | Source |
|---|---|---|
| Event | "India Runs on Voice", "A Scaler × Wispr Flow hackathon" | public page |
| Tracks | Civic services, Healthcare, Education, **Small business** ("e.g. Voice bookkeeping for shopkeepers"; "Digital tools for India's kirana stores"), Everyday access | public page |
| Round 2 | "The build", online. "One problem statement for everyone… Build your answer by voice, solo or in a team of up to 3." | public page |
| Round 2 dates | Problem statement live 27 Nov; "Submit your build" 29 Nov; shortlist 2 Dec (public page). The fetched dashboard shows "27–30 Nov" and "30 Nov · R2 closes". **The two disagree; no time zone given for Round 2.** | public page, dashboard (unsigned) |
| Round 2 submission items | 1. Codebase, "On the Docker template"; 2. Live link, "Working until 2 Dec"; 3. Video walkthrough, "Public link"; 4. Idea deck, "On your theme" | dashboard (unsigned) |
| Wispr Flow verification | "Use the email you signed up to Wispr Flow with. Matching refreshes every 30 minutes. It only affects R1 prize eligibility." | dashboard (unsigned) |
| Finale | Round 3 on campus, 13 Dec, shortlisted teams | public page |
| Evaluation | "The evaluation criteria for each round are shared in that round's details when it goes live." | public FAQ |

## Not found (UNVERIFIED: read on the signed-in dashboard)

- The exact **Round 2 problem statement** (published 27 Nov; not on public pages).
- **Evaluation criteria and weights** (the dashboard shows a score "/100" but no criteria).
- The **exact submission form fields**, and whether each is mandatory.
- **Deadline**: exact date, time and time zone (29 Nov vs 30 Nov conflict).
- **Video**: maximum duration and accepted format (only "Public link" is stated).
- Whether the **repository must be public** ("Codebase: On the Docker template" — what the "Docker template" is, and how
  the code is handed in).
- Whether the **live link is mandatory** ("Working until 2 Dec").
- The **idea deck** format (PDF / slides) and length.
- Any **declarations** or team details required.

## Requirement → deliverable checklist

| Requirement (as found) | KAIRA deliverable | Status |
|---|---|---|
| Codebase, "On the Docker template" | Monorepo `Tapanp1710/secondseat`; local Docker demo `docker-compose.kaira.yml` (db, setup, api, web) | Ready locally. **Owner:** confirm what "Docker template" means; push to `main` is blocked until the deployment safeguards are verified (see KAIRA_SUBMISSION_CHECKLIST.md) |
| Live link, "Working until 2 Dec" | **None for this release.** The glass UI release is not deployed, and deployment is not authorised. An older production URL must not be presented as this release | **Gap — owner decision** |
| Video walkthrough, "Public link" | `artifacts/submission/KAIRA_MAIN_DEMO_FINAL_SILENT.mp4` (2:52.5, 1080p30, silent for narration) + supporting `artifacts/maargh-video/KAIRA_COMPLETE_FEATURE_WALKTHROUGH_SILENT.mp4` (6:15) | Files ready. **Owner:** add narration, upload, set link to public |
| Idea deck, "On your theme" | `artifacts/submission/KAIRA_Project_Description_Submission.pdf` (project description) | Ready. **Owner:** confirm whether a slide deck is expected instead |
| Theme / track | Small business: voice-first bookkeeping for kirana shopkeepers | Matches the public track description |
| Round 2 problem statement | Unknown | **Cannot check KAIRA against it.** Owner must read it and confirm fit |
| Rubric | Unknown | Form answers are written to the public theme, not to a rubric |
| Wispr Flow usage | The team builds by dictating with Wispr Flow; KAIRA itself does not call a Wispr API | Evidence (Flow account email / Insights) can only come from the owner |

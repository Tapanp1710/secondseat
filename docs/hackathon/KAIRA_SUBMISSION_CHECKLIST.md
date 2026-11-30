# KAIRA: Round 2 submission checklist

Status on 30 Nov 2026. **The deadline may be today**: the public page says 29 Nov and the dashboard says "30 Nov · R2
closes", with no time zone given. Check the signed-in dashboard first.

## Ready (prepared locally)

- [x] Main demo video, silent, ready for narration: `artifacts/submission/KAIRA_MAIN_DEMO_FINAL_SILENT.mp4` (2:52.5, 1080p30)
- [x] Subtitles: `artifacts/submission/KAIRA_MAIN_DEMO_FINAL.srt`
- [x] Supporting walkthrough: `artifacts/maargh-video/KAIRA_COMPLETE_FEATURE_WALKTHROUGH_SILENT.mp4` (6:15)
- [x] Narration script, storyboard, shot list, recording guide (with the FFmpeg command that replaces the audio):
      `docs/hackathon/KAIRA_VOICEOVER_SCRIPT.md`, `KAIRA_VIDEO_STORYBOARD.md`, `KAIRA_SHOT_LIST.md`, `KAIRA_VOICEOVER_RECORDING_GUIDE.md`
- [x] Project document (PDF): `artifacts/submission/KAIRA_Project_Description_Submission.pdf` (8 pages)
- [x] Project description, technical architecture, QA report, demo runbook, release notes (all in `docs/hackathon/`)
- [x] Draft form answers: `docs/hackathon/KAIRA_SUBMISSION_FORM_ANSWERS.md`
- [x] Release committed locally on `r10-glass-ui`; recovery branches `recovery/pre-final-release-r10-glass-ui` and
      `recovery/pre-final-release-origin-main` created

## Blocked: push to `main` (deployment safeguards not verified)

The release instructions allow the push only after these are verified on the live platforms (a config file alone
doesn't count):

| Safeguard | Status | What the owner needs to do |
|---|---|---|
| Render `secondseat-api` (`srv-dbs56ae7bikc73ekk6ng`): Auto-Deploy **Off** | **NOT VERIFIED.** The Render dashboard/API isn't reachable from this environment (the Render connection isn't authorised). `render.yaml` says `autoDeployTrigger: "off"`, which isn't enough | Render dashboard → secondseat-api → Settings → Auto-Deploy = Off |
| Render Blueprint auto-sync paused | **NOT VERIFIED** (same reason) | Render dashboard → Blueprints → confirm sync for this repo is paused / manual |
| Vercel: the project linked to `Tapanp1710/secondseat` doesn't deploy `main` | **NOT VERIFIED.** The connected Vercel account shows one team and no project for this repo, so it may belong to another account. `vercel.json` sets `main` deploymentEnabled false, which isn't enough | In the Vercel account that owns the project: Settings → Git → confirm `main` won't deploy (Ignored Build Step or disabled branch) |
| GitHub Actions on push to `main` | Verified from the repo: `ci.yml` runs tests only; the scheduled workflows are unchanged and don't run on push | — |

Once all three are confirmed, the push is a normal fast-forward (no force):
`git push origin r10-glass-ui:main` from `E:\Kaira-R10-Hardening`. Then watch Render and Vercel for an unexpected
deploy and report it if one starts.

## Owner-only items

- [ ] Read the **signed-in dashboard**: the Round 2 problem statement, evaluation criteria, exact form fields, deadline
      and time zone, maximum video length (see `OFFICIAL_SUBMISSION_REQUIREMENTS.md`, UNVERIFIED list)
- [ ] Confirm what "Codebase: On the Docker template" means and how the code is handed in
- [ ] Record your **own narration** (no synthetic voice) and add it with the command in the recording guide
- [ ] Upload the narrated video and set the link to **public**
- [ ] **Live link:** decide. This release isn't deployed; don't present the older production URL as this release
- [ ] Repository access for judges (visibility was not changed)
- [ ] **Wispr Flow evidence:** genuine only (your Flow account email; an Insights screenshot if asked)
- [ ] Team details and declarations
- [ ] Press Submit yourself (not done here)

## Not claimed

Physical-device microphone tests (Telugu, Hindi, English) weren't run. The counter lines in the videos are typed.
Customer credit, payments and expenses aren't implemented. The glass UI release isn't publicly deployed.

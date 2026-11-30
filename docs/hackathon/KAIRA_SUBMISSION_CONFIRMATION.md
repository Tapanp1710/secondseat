# KAIRA: Round 2 submission status

**Status: NOT SUBMITTED.** Checked 30 Nov 2026. Nothing was clicked, uploaded or created on the hackathon site.

## Why the submission stopped at step 1

The dashboard `https://hackos.scaler.com/wispr/dashboard.html` needs the owner's signed-in browser session. This
environment has no browser tool that can reach that session: Claude in Chrome isn't connected and there is no built-in
browser. Credentials must not be requested in chat. So the following **could not be determined**:

- whether a submission already exists, and whether it is a draft or submitted (so a duplicate can't be ruled out)
- whether edits or resubmission are allowed
- the exact deadline and time zone (public page says 29 Nov; the unsigned dashboard says "30 Nov · R2 closes")
- the official Round 2 problem statement and evaluation criteria
- the actual form fields, which ones are mandatory, accepted file types, maximum video length

Per the instructions ("If a required field cannot be completed truthfully, stop… and report the exact blocker"), no
part of the form was filled.

## Fields that can't be completed truthfully yet, even with dashboard access

| Item | Blocker |
|---|---|
| Video walkthrough, "Public link" | No public link exists. The video has never been uploaded anywhere, and uploading it to a public host needs the owner's account. The video is **silent**: no recorded narration was found in the repository or `E:\kaira-video-raw`. Whether a silent video is allowed is unknown |
| Live link, "Working until 2 Dec" | This release isn't deployed, and deploying isn't authorised. The older production URL doesn't serve this release and must not be used |
| Codebase / repository | `Tapanp1710/secondseat`, but the release (`f994e95` on `r10-glass-ui`) **isn't on `main` or any remote branch**: `origin/main` is `99e1f80`. The push waits on the Render and Vercel safeguards (KAIRA_SUBMISSION_CHECKLIST.md). Evaluators can't see the release until it is pushed. "On the Docker template" is still unexplained |
| Team details, declarations | Not in any project file; must not be invented |
| Wispr Flow evidence | No genuine evidence (screenshot, Flow account email, Insights) exists in the project files |

## Project and assets (checked)

- Repository `E:\Kaira-R10-Hardening`, branch `r10-glass-ui`, HEAD `f994e95`, working tree clean.
- `artifacts/submission/KAIRA_MAIN_DEMO_FINAL_SILENT.mp4`: 172.5 s, H.264 1920×1080, AAC (silent), decodes with 0 errors.
- `artifacts/maargh-video/KAIRA_COMPLETE_FEATURE_WALKTHROUGH_SILENT.mp4`: 375.0 s, H.264 1920×1080, decodes with 0 errors.
- `artifacts/submission/KAIRA_Project_Description_Submission.pdf`: 8 pages, opens.
- Voice-over script, technical architecture, QA report and form answers: present in `docs/hackathon/`.

## Correction to the requested positioning

The brief asked to describe the architecture as "language-model interpretation, deterministic validation and controlled
backend execution". **That isn't how this release works**, so it must not go into the form:

- Counter negotiation understanding is **rule-based** (deterministic normalisation and negotiation rules in Telugu,
  Hindi and English), not interpreted by a language model.
- Ask uses rule-based intent classification and deterministic tools over the shop's records. An optional language model
  may only **reword** an answer. That rewording is checked (no new numbers, no claimed actions) or thrown away, and it
  is **off** in the Docker demo (`LLM_PROVIDER: none`).
- Meeting analysis is rule-based.
- Nothing, rules or language model, changes the books without the owner approving the exact proposed terms; then the
  backend records the sale and updates stock and revenue exactly once.

Accurate wording: "Speech or typed text is interpreted by deterministic rules into a proposed decision with its evidence;
the owner approves it; the backend then executes it once and records the audit trail. A language model is optional and
may only reword answers, never change data."

## Test status to report (unchanged)

Web: 228/228 unit, 55 passed / 2 skipped / 0 failed end-to-end. Backend: **4,124 passed, 2 failed, 33 skipped, 6
expected failures**. One failure is the known negotiation evaluation baseline. The other is an Ask test affected by
leftover data in the shared local test database combined with Ask's 8-decision list limit.

## Not claimed

Customer credit, payment collection and expense tracking aren't implemented. Live microphone recognition in Telugu,
Hindi and English hasn't been verified on a device. The demo counter lines are typed. The release isn't publicly
deployed. No Wispr Flow integration or usage figures.

## To finish the submission

1. Connect Claude in Chrome (signed in to hackos.scaler.com) and run this again, or submit by hand using
   KAIRA_SUBMISSION_FORM_ANSWERS.md with the corrected architecture wording above.
2. Before that: verify the Render and Vercel safeguards and push `r10-glass-ui` to `main`; upload the video (with your
   narration if possible) to a public link; decide on the live link; have team details and genuine Wispr evidence ready.

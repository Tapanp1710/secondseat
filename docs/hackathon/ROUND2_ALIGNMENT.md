# Round 2 alignment

## Status of the official requirements: NOT VERIFIED

The official Round 2 problem statement, judging rubric and submission form are published only on the authenticated
Scaler participant dashboard. On 28–29 Nov 2026 this environment could not open it. In the latest check (29 Nov 2026,
R10 hardening), the Claude in Chrome extension again reported "not connected", so **the dashboard was inaccessible**.
No sign-in was attempted.

- The public page (https://hackos.scaler.com/wispr, re-read 29 Nov 2026) is unchanged. It does not contain the
  statement, the rubric or any deliverable format. It gives these dates: problem statement live 27 Nov, build due
  29 Nov (**no time or time zone**), shortlist 2 Dec. It also says teams are 1–3 people and that each round's rules
  and criteria are shared when the round goes live.
- Web searches on 29 Nov 2026 found no official Round 2 rules, rubric or announcement. Other teams' public READMEs
  name the event and, in four cases, a theme "Livelihoods and small business". None quotes the statement, rubric or
  deliverables.

Full findings, sources and classifications: **ROUND2_OFFICIAL_REQUIREMENTS.md** (source ids S1–S7 below refer to it).

Nothing below substitutes the public track description for the private statement. **Before submitting, open the
dashboard, paste the statement and rubric into the table at the end, and re-check each row.**

## Requirement mapping

Status values:
- `VERIFIED_SATISFIED`: the published requirement is met, with evidence in the repo.
- `PARTIALLY_SATISFIED`: met in part, or met with a known, disclosed gap.
- `MISSING`: not done.
- `UNABLE_TO_VERIFY`: the requirement, or whether Kaira meets it, can only be checked on the private dashboard or
  by the owner.

"Build brief" means the team's own Round 2 build brief, not an official source.

| # | Official requirement | Source | Kaira implementation | Evidence (repo paths) | Status |
|---|---|---|---|---|---|
| 1 | Public theme *Small business*, example "voice bookkeeping for shopkeepers" | S1 | Voice-first kirana bookkeeping. A Telugu/Hindi/English counter conversation becomes a proposed sale with evidence. The owner confirms it, stock and revenue change exactly once, and Ask Kaira answers from the records | `docs/hackathon/PROJECT_OVERVIEW.md`, `apps/sunday/e2e/r10-voice-ledger.spec.ts`, `apps/api/tests/test_sunday_r10_spoken_counter.py` | VERIFIED_SATISFIED (against the public theme only) |
| 2 | Round 2 problem statement (one for everyone, text private) | S1 | Scoped to the public theme, not to the private statement | — | UNABLE_TO_VERIFY |
| 3 | Theme wording "Livelihoods and small business" (other teams' READMEs only; not official) | S4, S7 | The same product fits a livelihoods / small-business reading | `docs/hackathon/PROJECT_OVERVIEW.md` | UNABLE_TO_VERIFY |
| 4 | A voice-first tool for Indian users | S1 | Counter lines are spoken (browser Web Speech API) or dictated (Wispr Flow as OS-level dictation) into an editable box. Ask Kaira accepts spoken questions | `apps/sunday/components/VoiceLine.tsx`, `apps/sunday/components/MicButton.tsx`, `apps/sunday/lib/speech.ts` | PARTIALLY_SATISFIED (implemented and unit-tested; **live microphone and Wispr Flow not physically tested**) |
| 5 | Any Indian language; users may switch mid-sentence | S1 | The counter engine and Ask understand Telugu and Hindi (native script and romanised, code-mixed with English). Answers are in English (disclosed) | `apps/api/tests/test_sunday_r10_spoken_counter.py`, `apps/sunday/e2e/r10-voice-ledger.spec.ts` | PARTIALLY_SATISFIED (text understanding tested; live speech recognition of these languages not tested; replies in English) |
| 6 | "Build your answer by voice" (how this is checked is not public) | S1 | No record in the repo of how much of the build was dictated with Wispr Flow | — | UNABLE_TO_VERIFY |
| 7 | Wispr Flow inside the product (no public rule either way) | S1 (absence) | OS-level dictation into Kaira's text box only; **no Wispr API integration** | `apps/sunday/components/VoiceLine.tsx` | UNABLE_TO_VERIFY |
| 8 | Any editor, terminal or AI tool allowed (FAQ) | S1 | Built with AI coding tools | — | VERIFIED_SATISFIED (permission, not a duty; any AI-use declaration is dashboard-only, see row 16) |
| 9 | Submit the build on 29 Nov | S1 | Local release candidate. Submitting is the owner's action and has not happened | `docs/hackathon/TEST_RESULTS.md`, `docs/hackathon/SUBMISSION_CHECKLIST.md` | PARTIALLY_SATISFIED (code ready locally; not submitted) |
| 10 | Cutoff time and time zone | S1 (date only) | — | — | UNABLE_TO_VERIFY |
| 11 | Judging criteria and weights | S1 (says they are shared when the round goes live) | — | — | UNABLE_TO_VERIFY |
| 12 | Repository link (format not public; build brief) | S1 "Each round has its own rules"; build brief | Code is in a local worktree; **branch not pushed**, so there is no shareable link yet | `docs/hackathon/SUBMISSION_CHECKLIST.md` | MISSING |
| 13 | Working live link (build brief; not on the public page) | Build brief | **No public deployment exists.** Local run only | `docs/hackathon/SUBMISSION_CHECKLIST.md`, `docker-compose.kaira.yml` | MISSING |
| 14 | Video walkthrough (length, format and hosting not public) | Build brief | Narrated 2:11 MP4 of the real app. The voice is synthetic local TTS; counter lines are typed and said in the narration | `docs/hackathon/media/kaira-narrated-walkthrough.mp4`, `docs/hackathon/VIDEO_PACKAGE.md` | PARTIALLY_SATISFIED (not human-narrated, no live speech shown, not uploaded; length limit unknown) |
| 15 | Deck (format and slide limit not public) | Build brief | 7-slide PDF with real screenshots | `docs/hackathon/deck/kaira-deck.pdf` | UNABLE_TO_VERIFY (deck exists; required format unknown) |
| 16 | Declarations (original work, AI use, licence) | S1 (none public) | — | — | UNABLE_TO_VERIFY |
| 17 | Docker / run instructions (not mentioned publicly) | — | One command: `docker compose -f docker-compose.kaira.yml up --build`, then http://localhost:3300 | `docker-compose.kaira.yml`, `docs/hackathon/DOCKER.md` | UNABLE_TO_VERIFY (works as a convenience; whether it is required is unknown) |
| 18 | Proof of building by voice (recordings, Flow stats) | S1 (not mentioned), S3 (indirect) | None prepared | — | UNABLE_TO_VERIFY |
| 19 | Team: solo or up to 3, locked after first submission | S1 | Set on the dashboard | — | UNABLE_TO_VERIFY |

**Counts:** VERIFIED_SATISFIED 2 · PARTIALLY_SATISFIED 4 · MISSING 2 · UNABLE_TO_VERIFY 11 (19 rows).

## What the owner must do

1. Open the participant dashboard and copy **verbatim** (or screenshot) each of these into the table below:
   - the Round 2 problem statement;
   - every rubric criterion with its weight or points, and any tie-break rule;
   - mandatory features or constraints, e.g. Wispr Flow in the build or in the product, required languages, offline or
     no paid APIs, licence, and any proof of building by voice;
   - required deliverables and formats: repository (public or private, which branch), Docker, live link and how long
     it must stay up, video (maximum length, hosting, narration language), deck (format, slide limit), form fields and
     declarations;
   - the cutoff date, time **and time zone**, and whether edits are allowed after submitting.
2. Then re-mark every row above. Use VERIFIED_SATISFIED only with evidence: a file, a test or a screen in the video.
3. Push the branch so a repository link exists (row 12).
4. Decide whether to approve a public deployment (row 13), and upload the video wherever the form requires (row 14).
5. If a live-voice or Wispr Flow demo is required, test the microphone and Wispr Flow dictation in Kaira yourself
   (rows 4–6).
6. Submit as early on 29 Nov as possible. The cutoff time is unknown; 11:59 pm IST is plausible but unconfirmed.

## To fill in from the dashboard

| Official requirement (paste exactly) | Source | Kaira implementation | Evidence | Status |
|---|---|---|---|---|
| Problem statement: … | Dashboard | | | UNABLE_TO_VERIFY |
| Rubric criterion 1 (weight …): … | Dashboard | | | UNABLE_TO_VERIFY |
| Rubric criterion 2 (weight …): … | Dashboard | | | UNABLE_TO_VERIFY |
| Mandatory features: … | Dashboard | | | UNABLE_TO_VERIFY |
| Required submission fields / formats / video length / live-link rules: … | Dashboard | | | UNABLE_TO_VERIFY |
| Deadline with time zone: … | Dashboard | | | UNABLE_TO_VERIFY |
| Declarations (e.g. original work, tools used): … | Dashboard | | | UNABLE_TO_VERIFY |

If the statement asks for something Kaira does not do (for example a different user, a civic or health workflow, or
replies spoken in Indian languages), scope the smallest safe change against it then. Do not claim compliance in the
form without evidence.

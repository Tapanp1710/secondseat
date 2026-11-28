# Round 2 alignment

## Status of the official requirements: NOT VERIFIED

The official Round 2 problem statement, judging rubric and submission form are published only on the authenticated
Scaler participant dashboard. On 28–29 Nov 2026 this environment could not open it:

- the Chrome browser extension (the only way to use your signed-in session) reported "not connected";
- the public page (https://hackos.scaler.com/wispr, re-read 29 Nov 2026) does not contain the statement, the
  rubric or any deliverable format. It states that the problem statement went live on 27 Nov, the build is due on
  29 Nov (**no time or time zone given**), the shortlist is announced on 2 Dec, teams are 1–3 people, and that each
  round's rules and evaluation criteria are shared when the round goes live. Its Terms/Privacy links are placeholders.
- web searches found no public rules page, rubric or announcement with Round 2 details. Other teams' public READMEs
  name the event but none quotes the statement, rubric or deliverables.

Full item-by-item findings, with sources and classifications: **ROUND2_OFFICIAL_REQUIREMENTS.md**.

Nothing below substitutes the public track description for the private statement. **Before submitting, open the
dashboard, paste the statement and rubric into the empty table at the end, and re-check each row.**

## What can be checked against public information

Source for every row: https://hackos.scaler.com/wispr, retrieved 29 Nov 2026, unless the row says otherwise.

| Public requirement or theme | Kaira implementation | Evidence | Status |
|---|---|---|---|
| Theme: *Small business*, example "voice bookkeeping for shopkeepers" (one of five public tracks) | Voice-first bookkeeping for kirana stores | `docs/hackathon/PROJECT_OVERVIEW.md`; Counter, Decisions, Ask screens | Satisfied for the public theme; **unable to verify** against the private statement |
| Round 2: one statement for all entrants (text private) | Kaira was scoped to the public theme, not to the private statement | — | **Unable to verify** |
| Theme wording "livelihoods and small business" (seen in two other teams' READMEs only; weak, indirect evidence; not on the public page) | Same product fits a livelihoods / small-business reading | `docs/hackathon/PROJECT_OVERVIEW.md` | **Unable to verify** (not an official source) |
| A voice-first tool for Indian users | Counter lines are spoken (browser speech recognition) or dictated (Wispr Flow / OS dictation) into an editable box; Ask Kaira takes spoken questions | `apps/sunday/components/VoiceLine.tsx`, `apps/sunday/components/MicButton.tsx`, `apps/sunday/lib/speech.ts` | Partially satisfied: implemented and unit-tested; **live microphone and Wispr Flow not tested here** |
| Build in any Indian language; users may switch mid-sentence | Telugu and Hindi (native script and romanised, code-mixed with English) understood by the counter engine and Ask | `apps/api/tests/test_sunday_r10_spoken_counter.py` (27 cases), `apps/sunday/e2e/r10-voice-ledger.spec.ts` | Satisfied for understanding; answers are in English (disclosed) |
| "Build your answer by voice" / "by talking, not typing" (how this is checked is not public; no proof rule published) | Wispr Flow works as system-wide dictation into Kaira's text box; there is **no** Wispr API integration. No record here of how much of the build was dictated | VoiceLine placeholder and help text | **Unable to verify** (enforcement and any proof requirement are dashboard-only) |
| Any editor or AI tool allowed (FAQ) | Built with AI coding tools | — | Satisfied (permitted publicly); any AI-use declaration is dashboard-only |
| Submit the build on 29 Nov (time of day / time zone not public) | Local release candidate tagged; Docker one-command run | `docs/hackathon/TEST_RESULTS.md`, `docs/hackathon/DOCKER.md` | Code ready; submission is your action; **cutoff time unable to verify** |
| Team: solo or up to 3, locked after first submission | Team set on the dashboard | — | **Unable to verify** here |
| Working live link (named in the build brief, not on the public page) | Not deployed | `docs/hackathon/SUBMISSION_CHECKLIST.md` "Live link" | **Missing** (blocked: hosting authorisation and your explicit approval) |
| Video walkthrough (named in the build brief; length/format not public) | Narrated 2:11 MP4 of the real app (synthetic local voice; counter lines typed, said in the narration) | `docs/hackathon/media/kaira-narrated-walkthrough.mp4`, `docs/hackathon/VIDEO_PACKAGE.md` | **Partially satisfied**: exported and checked; not human-narrated, no live speech shown, not uploaded |
| Idea deck (named in the build brief; format not public) | 7-slide deck, real screenshots | `docs/hackathon/deck/kaira-deck.pdf` | Satisfied for the build brief; rubric fit **unable to verify** |
| Docker (not mentioned publicly) | `docker compose` one-command local run | `docs/hackathon/DOCKER.md` | Satisfied as a convenience; requirement **unable to verify** |

## What the owner must copy from the participant dashboard (private; not yet seen)

Copy each item **verbatim** (or screenshot it) into the table below, then re-check every row:

1. **Round 2 problem statement**: the full text, including any target user, setting, language or "must use voice"
   wording.
2. **Evaluation criteria**: every rubric criterion with its weight or points, and any tie-break rule.
3. **Mandatory features or constraints**: e.g. must use Wispr Flow (for building or in the product), required
   languages, offline / no paid APIs, open-source licence, team-size rules, and any **proof of building by voice**
   (screen recording, Flow usage stats) the submission must include.
4. **Required deliverables and formats**: repository link (public or private? branch?), Docker requirement, live-link
   requirement and how long it must stay up, video (maximum length, hosting, narration language), deck (format, slide
   limit), project description length, any form fields or declarations (original work, AI tools used).
5. **Submission cutoff**: exact date, time **and time zone**, and whether edits are allowed after submitting.

Then, for each criterion, mark the row *Satisfied and verified* only with evidence (a file, a test or a screen in the
video); otherwise *Partially satisfied*, *Missing* or *Unable to verify*.

## To fill in from the dashboard

| Official requirement (paste exactly) | Kaira implementation | Evidence | Status |
|---|---|---|---|
| Problem statement: … | | | Unable to verify |
| Rubric criterion 1: … | | | Unable to verify |
| Rubric criterion 2: … | | | Unable to verify |
| Required submission fields / formats / video length: … | | | Unable to verify |
| Deadline with time zone: … | | | Unable to verify |
| Declarations (e.g. original work, tools used): … | | | Unable to verify |

If the statement asks for something Kaira does not do (for example a different user, a civic or health workflow, or
replies spoken in Indian languages), the smallest safe change should be scoped against it then; do not claim
compliance in the form without evidence.

# Round 2 alignment

## Status of the official requirements: NOT VERIFIED

The official Round 2 problem statement, judging rubric and submission form are published only on the authenticated
Scaler participant dashboard. On 28–29 Nov 2026 this environment could not open it:

- the Chrome browser extension (the only way to use your signed-in session) reported "not connected";
- the public pages (hackos.scaler.com/wispr) do not contain the statement or the rubric. They state that the problem
  statement went live on 27 Nov, the build is due on 29 Nov, the shortlist is announced on 2 Dec, teams are 1–3
  people, and that each round's rules and evaluation criteria are shared when the round goes live.

Nothing below substitutes the public track description for the private statement. **Before submitting, open the
dashboard, paste the statement and rubric into the empty table at the end, and re-check each row.**

## What can be checked against public information

| Public requirement or theme (hackos.scaler.com/wispr) | Kaira implementation | Evidence | Status |
|---|---|---|---|
| Theme: *Small business* (one of five public themes) | Voice-first bookkeeping for kirana stores | PROJECT_OVERVIEW.md; Counter, Decisions, Ask screens | Satisfied for the public theme; **unable to verify** against the private statement |
| Voice-first solution for Indian users | Counter lines are spoken (browser speech recognition) or dictated (Wispr Flow / OS dictation) into an editable box; Ask Kaira takes spoken questions | `apps/sunday/components/VoiceLine.tsx`, `MicButton.tsx`, `lib/speech.ts` | Partially satisfied: implemented and unit-tested; **live microphone and Wispr Flow not tested here** |
| "Build in any Indian language" | Telugu and Hindi (native script and romanised, code-mixed with English) understood by the counter engine and Ask | `apps/api/tests/test_sunday_r10_spoken_counter.py` (27 cases), `e2e/r10-voice-ledger.spec.ts` | Satisfied for understanding; answers are in English (disclosed) |
| Built with Wispr Flow | Wispr Flow works as system-wide dictation into Kaira's text box; there is **no** Wispr API integration. Whether the build itself must be dictated with Wispr Flow is not stated publicly | VoiceLine placeholder and help text | **Unable to verify** the requirement |
| Submit the build by 29 Nov | Local release candidate tagged; Docker one-command run | TEST_RESULTS.md, DOCKER.md | Code ready; submission is your action |
| Working live link (named in the build brief, not on the public page) | Not deployed | SUBMISSION_CHECKLIST.md "Live link" | **Missing** (blocked: hosting authorisation and your explicit approval) |
| Video walkthrough (named in the build brief) | Narrated 2:09 MP4 of the real app (synthetic local voice; counter lines typed, said in the narration) | `media/kaira-narrated-walkthrough.mp4`, VIDEO_PACKAGE.md | **Partially satisfied**: exported and checked; not human-narrated, no live speech shown, not uploaded |
| Idea deck (named in the build brief) | 7-slide deck, real screenshots | `deck/kaira-deck.pdf` | Satisfied for the build brief; rubric fit **unable to verify** |

## What the owner must copy from the participant dashboard (private; not yet seen)

Copy each item **verbatim** (or screenshot it) into the table below, then re-check every row:

1. **Round 2 problem statement**: the full text, including any target user, setting, language or "must use voice"
   wording.
2. **Evaluation criteria**: every rubric criterion with its weight or points, and any tie-break rule.
3. **Mandatory features or constraints**: e.g. must use Wispr Flow (for building or in the product), required
   languages, offline / no paid APIs, open-source licence, team-size rules.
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

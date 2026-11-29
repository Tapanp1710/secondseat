# Round 2 official requirements: what public sources say

Event: *India Runs on Voice* (Scaler x Wispr Flow). All sources retrieved **29 Nov 2026**.

**The private Round 2 problem statement, rubric and submission form have NOT been read.** They are on the
authenticated participant dashboard, which this environment cannot open (Chrome extension disconnected; no login was
attempted). Nothing below is, or should be read as, the private statement.

## Access log (latest refresh: 29 Nov 2026, R10 hardening)

- **Participant dashboard: inaccessible.** One call to the Claude in Chrome `tabs_context_mcp` tool returned
  "Browser extension is not connected". No sign-in, password, OTP or form was attempted. Not read: the Round 2 problem
  statement, rubric and weights, mandatory features, deliverable formats, video limits, live-link rules, form fields,
  deadline time and time zone.
- **S1 re-read 29 Nov 2026:** unchanged. Still no Round 2 statement, criteria, deliverables or deadline time; FAQ
  still says each round's rules and criteria are shared when the round goes live. Nothing is marked as updated.
- **Web searches 29 Nov 2026** (event name + Scaler + Wispr + Round 2; hackos.scaler.com + problem statement):
  no official Scaler / Wispr post, social post or press item about Round 2. Results were Wispr Flow India press
  coverage (e.g. https://techcrunch.com/2026/05/09/voice-ai-in-india-is-hard-wispr-flow-is-betting-on-it-anyway/)
  and unrelated events, none of which describes this round.
- **New indirect evidence (S6, S7):** see Sources and item 6.

Classifications:
- **Official (public page)**: stated on hackos.scaler.com/wispr.
- **Public marketing**: Scaler / Wispr marketing copy (taglines etc.).
- **Indirect (other teams' READMEs)**: weak evidence only; other teams may be wrong and they did not quote the dashboard.
- **Agent inference**: reasoning by this agent, not a stated rule.
- **Unavailable (dashboard only)**: the public page says it exists but does not publish it.

Quotes are short excerpts (under 15 words); everything else is paraphrase.

## Sources

| Id | URL | Notes |
|---|---|---|
| S1 | https://hackos.scaler.com/wispr | Official public event page (rounds, dates, themes, eligibility, prizes, FAQ). Footer "Terms" / "Privacy" links are `#` placeholders; no public rules page exists. |
| S2 | https://api.github.com/search/repositories?q=%22India+Runs+on+Voice%22 | Public GitHub search: 39 repos mention the event name, most created 27–28 Nov 2026. |
| S3 | https://raw.githubusercontent.com/Nah-I-d-hack/wispr-hackathon-2026/main/docs/HACKATHON.md | Another team's notes, which say they come from S1 read on 14 Nov. |
| S4 | https://raw.githubusercontent.com/jahfarth/kadai-khata/main/README.md, https://raw.githubusercontent.com/RuthiKode/kirana-khata/main/README.md | Other teams' READMEs that name a theme. |
| S5 | https://raw.githubusercontent.com/Prathamesh9284/voiceopd-india-runs-on-voice/main/README.md, https://raw.githubusercontent.com/p4rthh/pakka/main/README.md, https://raw.githubusercontent.com/Apd108/Smriti/main/README.md | Other teams' READMEs that name a track or include judge instructions. |
| S6 | https://api.github.com/search/repositories?q=%22India+Runs+on+Voice%22&sort=updated&per_page=50 (accessed 29 Nov 2026) | Re-run of S2: total_count now 50. Visible entries cover many domains (civic grievances, railways, health OPD notes, truck-driver safety, shrimp ponds, tenders, kirana ledgers), created 27–29 Nov. No description quotes the statement, rubric or deliverables. |
| S7 | https://raw.githubusercontent.com/somanth232313/bolke-khata/main/README.md, https://raw.githubusercontent.com/MohanSriJ/voicekhata/main/README.md (accessed 29 Nov 2026) | Two more teams' READMEs: both give the theme as "Livelihoods and small business"; one explicitly says Round 2. Neither quotes the statement, criteria, deliverables or deadline. |

Web searches (Scaler / Wispr announcements, social posts, "judging criteria") found no public Round 2 rules,
rubric or statement. Search results were other Wispr events (Wispr x Bolna hackathon on Luma, WeMakeDevs "No Hands"
challenge, a Wispr x Emergent hiring challenge), which are **not** this event and were ignored.

## Requirements, item by item

| # | Item | What is known | Source | Classification |
|---|---|---|---|---|
| 1 | Event structure | Three rounds from 5 Nov to 13 Dec 2026. Round 1 is an online warm-up (Idea 5 Nov, Prompt 13 Nov, Impact 20 Nov; closes 26 Nov). Round 2 is the online build. Round 3 is an in-person finale on campus on 13 Dec | S1 | Official (public page) |
| 2 | Round 2 dates | Problem statement went live 27 Nov; build "Submit your build" 29 Nov; shortlist announced 2 Dec | S1 | Official (public page) |
| 3 | Round 2 cutoff time and time zone | Only the **date** (29 Nov) is public. No time of day or time zone is given. The only timed deadline on the page is registration: "27 Nov 2026, 11:59 pm IST" | S1 | Unavailable (dashboard only) for the time; date is Official |
| 4 | Problem statement | Round 2 gives every participant the **same** problem statement, published 27 Nov. Its text is not public | S1 | Unavailable (dashboard only) |
| 5 | Public themes | A voice-first tool for India in one of five tracks: Civic services, Healthcare, Education, Small business (example: voice bookkeeping for shopkeepers), Everyday access | S1 | Official (public page) |
| 6 | How tracks relate to the single Round 2 statement | Not stated publicly. Several teams' Round 2 READMEs still name a track (Healthcare, Small business), and now four (S4, S7) name a theme "Livelihoods and small business", wording that is **not** on the public page; one of them ties it to Round 2. This makes it more likely that the wording comes from the private Round 2 material, but it is still not confirmed. Meanwhile S6 shows Round 2 entries across civic, health, transport and agriculture, so the statement (or its themes) is probably broad rather than a single narrow task | S3, S4, S5, S6, S7 | Indirect (other teams' READMEs); "probably broad" is Agent inference |
| 7 | Languages | Build in any Indian language; the page says Flow detects the spoken language and users can switch mid-sentence | S1 | Official (public page) |
| 8 | Building with Wispr Flow | Round 2 says "Build your answer by voice"; the page says tools are built "by talking, not typing". It does **not** say how this is checked or that it is scored | S1 | Official (public page) for the wording; enforcement Unavailable (dashboard only) |
| 9 | Wispr Flow inside the product | Not required anywhere public. The page treats Flow as the builder's dictation tool. No API integration requirement is stated | S1 | Agent inference (absence of a public rule; the private statement may differ) |
| 10 | Proof of voice building (recordings, Flow stats) | Not mentioned on the public page. One team's notes say proof needs vary by round; that is their reading, not page text | S1, S3 | Unavailable (dashboard only); Indirect for S3 |
| 11 | Editors and AI tools | Allowed: "Use the editor, terminal and AI tools you like" (FAQ) | S1 | Official (public page) |
| 12 | Judging criteria and weights | Not public. FAQ says the evaluation criteria for each round are shared when that round goes live. Prize ranking is by total score (1st = highest) | S1 | Unavailable (dashboard only); ranking-by-score is Official |
| 13 | Whether scores accumulate across rounds | Not stated. One team reads "total score" as across rounds | S1, S3 | Indirect / Agent inference |
| 14 | Deliverables: repository | Not specified publicly. FAQ "What do I submit?" answers "Each round has its own rules." | S1 | Unavailable (dashboard only) |
| 15 | Deliverables: live link | Not specified publicly. Many teams ship one, which proves nothing about a requirement | S1, S4 | Unavailable (dashboard only) |
| 16 | Deliverables: video (length, format, hosting) | Not specified publicly. One team describes its own 2.5-minute demo video; not stated as a rule | S1, S4 | Unavailable (dashboard only) |
| 17 | Deliverables: deck | Not specified publicly. One team ships a PDF pitch deck; not stated as a rule | S1, S4 | Unavailable (dashboard only) |
| 18 | Docker | Not specified publicly. Other teams include `docker compose` as setup only | S1, S5 | Unavailable (dashboard only) |
| 19 | Declarations (original work, AI use, licence) | None public. Footer Terms/Privacy links are placeholders | S1 | Unavailable (dashboard only) |
| 20 | Eligibility | In India, 18 or over; students and working professionals; free; no prior AI/voice experience needed | S1 | Official (public page) |
| 21 | Team rules | Solo or up to 3. Members are invited by email and must accept with their registered email. The team locks after the first submission (including the Round 1 idea) | S1 | Official (public page) |
| 22 | Account details | Register with "the email you'll sign in to Wispr Flow with"; phone verified by one-time code | S1 | Official (public page) |
| 23 | Master class | Round 2 includes an online master class with Wispr; no date public | S1 | Official (public page) |
| 24 | Round 3 | Shortlisted teams build and demo in person for Wispr leadership, AI founders and investors on 13 Dec | S1 | Official (public page) |
| 25 | Prizes | Rs 30 L across 15 teams: 7 L / 5 L / 3 L (plus 12 months Flow Pro per member), 4th–15th Rs 1.25 L each; investor pitch, Singapore trip, Wispr interview access; Round 1 builders get 1 month Flow Pro | S1 | Official (public page) |
| 26 | Taglines | "Build for a billion voices"; "22 languages, one voice" | S1 | Public marketing |
| 27 | Support channels | wispr.support@scaler.com and the event Discord linked on the page | S1 | Official (public page) |

## What remains unknown

Items 3, 4, 8 (enforcement), 10, 12, 14–19: the cutoff time and time zone, the statement text, the rubric and
weights, all deliverable formats, any Wispr Flow proof rule and declarations. Only the participant dashboard (or
support / Discord) can answer them. See ROUND2_ALIGNMENT.md for the retrieval checklist.

**Practical risk (Agent inference):** the time of day is unknown. 11:59 pm IST on 29 Nov (the same format as the
registration deadline) is plausible but unconfirmed, so submit as early on 29 Nov as possible and confirm the cutoff
on the dashboard.

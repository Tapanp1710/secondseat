# KAIRA: Round 2 submission form answers (draft for the owner)

**The actual signed-in form could not be read** (see OFFICIAL_SUBMISSION_REQUIREMENTS.md). The fields below are the four
Round 2 items the dashboard lists (codebase, live link, video, idea deck) plus the fields such forms usually have. Copy
what the real form asks for; skip the rest. Nothing here has been submitted.

Items marked **OWNER** need your own input or evidence.

---

### Project name
KAIRA — Your AI Business Companion

### Track / theme
Small business (voice-first bookkeeping for kirana shopkeepers).

### One-line summary (≤ 150 characters)
A kirana shop speaks the deal in Telugu, Hindi or English; KAIRA proposes the sale with evidence, and the owner approves before the books change.

### Short description (≈ 100 words)
KAIRA is a voice-first business companion for small Indian shops. At the counter, the owner speaks (or types) the deal
in Telugu, Hindi or English. KAIRA follows the bargaining, including corrections and counteroffers, and proposes the
sale with the exact words behind every number. Nothing is recorded until the owner approves the exact terms; then stock
and revenue update exactly once, with a full audit trail. Owners can ask questions in their own language and get answers
computed from their own records. Ask only reads: it refuses to change anything. A second demo business shows meetings
turned into decisions, action items and open questions.

### Problem addressed
Kirana owners run the day by talking: customers bargain, quantities get corrected mid-sentence, prices are agreed out
loud. Typing that into an app while serving customers doesn't happen, so the books, stock counts and reorder decisions
lag behind or live in a notebook. Tools that "auto-record" from speech are risky: a misheard number becomes a wrong sale.
The owner needs the speed of speaking with the certainty of approving every change.

### Solution
- Voice-first counter: speech lands in an editable box first; the owner can correct it before it is added.
- Negotiation understanding: product, quantity, offers, counteroffers and corrections ("3 kaadu, 4 kilo"), and whether a
  price was actually agreed.
- Proposed sale with evidence; nothing changes until the owner confirms the exact terms.
- On approval: order recorded, stock reduced and revenue updated exactly once, traceable from order to decision.
- Ask KAIRA in Telugu, Hindi or English, answered from the shop's own records, with the calculation shown; refuses
  changes.
- Operations (daily report, purchase-order drafts) prepared by KAIRA, executed only after approval, results verified.
- Reviewable business memory with sources; a dashboard with analytics.

### Demo result (exact, from the video)
Customer and shopkeeper bargain in Telugu; the customer corrects 3 kg to 4 kg and the price settles at ₹38/kg.
After the owner approves: 4 kg × ₹38/kg = **₹152**; Potatoes stock **55.5 kg → 51.5 kg**; revenue today **+₹152**.

### Target users
Owners of small retail shops in India (kirana / general stores) who handle customers, suppliers and stock themselves,
often in more than one language; secondarily small businesses that run decisions through meetings.

### Main features (implemented)
Kaira home with a state-aware orb · counter with consent, language choice and an editable speech box · negotiation
tracking with corrections and counteroffers · proposed sale with evidence · owner approval, exactly-once stock and
revenue updates · orders traced to decisions · decision history with evidence and audit trail · operations: daily report
and purchase-order drafts approved before they run · Ask KAIRA (en / hi / te) with grounded answers and refusal of
changes · business memory with sources · dashboard with analytics tabs · meeting analysis (decisions, action items, open
questions).

**Not in this release:** customer credit accounts, customer payment collection, expense tracking.

### Technology stack
See KAIRA_PROJECT_DESCRIPTION.md §8 (verified against the repository): Next.js 15 / React 19 / Tailwind web app;
FastAPI (Python) API; PostgreSQL 17 with row-level security; Docker Compose for the local demo; Playwright and Vitest for
tests.

### How voice / Wispr Flow was used
- **In the product:** voice is the main way in at the counter and in Ask. The browser's speech recognition fills an
  editable box (Telugu, Hindi, English); the microphone starts only after consent and a press of Speak. In the submitted
  video the counter lines are **typed into that same box** (the recording is headless, without a microphone), and the
  video says so on screen.
- **In building it:** the team used Wispr Flow to dictate. KAIRA does **not** integrate with a Wispr API.
- **OWNER:** add genuine evidence only (the email linked to your Flow account; a screenshot of Flow Insights, if the
  form asks). Do not estimate usage numbers.

### Demo video link
**OWNER:** upload `artifacts/submission/KAIRA_MAIN_DEMO_FINAL_SILENT.mp4` (2:52.5) after adding your narration
(KAIRA_VOICEOVER_RECORDING_GUIDE.md), set it to public, paste the link. Check the official maximum length first.
Supporting link (optional): `artifacts/maargh-video/KAIRA_COMPLETE_FEATURE_WALKTHROUGH_SILENT.mp4` (6:15).

### Working project / live link
**OWNER decision.** The final release (glass UI) is **not deployed**, and no deployment was authorised. Do not paste the
older production URL as if it were this release. If the form requires a live link, options are: (a) state that the
project runs locally with `docker compose -f docker-compose.kaira.yml up -d` (see KAIRA_DEMO_RUNBOOK.md), or (b) approve a
separate deployment of this release.

### GitHub repository link
`https://github.com/Tapanp1710/secondseat` — **OWNER:** the push of this release to `main` is waiting on the deployment
safeguards (see KAIRA_SUBMISSION_CHECKLIST.md). Repository visibility was not changed; if judges need access, make that
decision yourself.

### Idea deck / project document
`artifacts/submission/KAIRA_Project_Description_Submission.pdf`.

### Team details and declarations
**OWNER:** names, emails (must match the registration email), roles, any declarations on the form.

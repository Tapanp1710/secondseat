# Submission form package (ready to paste)

Every claim below is backed by the release `r10-hardened-final` and its reports. Fields marked **[PENDING]** need an
owner action first (FINAL_OWNER_ACTIONS.md). If the official Round 2 form asks for something else, or stresses a
different point, adjust the wording to it. The private Round 2 statement and rubric have **not** been read yet.

## Project title

**Kaira: voice-first bookkeeping for kirana stores**

## Tagline

Your business speaks. Kaira understands. Your books stay accurate.

## Short description (≈50 words)

Kaira turns multilingual conversations at an Indian kirana counter into evidence-backed sales. The shopkeeper speaks,
dictates or types each line in Telugu, Hindi or English, corrects it, and Kaira proposes the sale (product, quantity,
price) with the exact words as evidence. After the owner approves, stock and revenue update exactly once.

## Full description (≈170 words)

At a kirana counter every sale is spoken. Customers bargain, correct themselves and mix Telugu, Hindi and English, and
almost none of it gets written down. Kaira turns that conversation into accurate business records.

- **Voice:** the shopkeeper taps *Speak* (browser speech recognition, te-IN / hi-IN / en-IN) or uses OS dictation such
  as Wispr Flow to fill an editable box, then fixes any misheard word before adding the line.
- **Understanding:** a deterministic multilingual negotiation engine tracks products, quantities, quotes, counteroffers,
  corrections and who accepted what. "3 kaadu, 4 kilo" is read as a quantity correction, not a ₹3 price.
- **Evidence:** each proposed sale shows the lines behind every number, and deals never agreed are marked *Not agreed*.
- **Human approval:** nothing changes until the owner confirms the exact, versioned terms.
- **Verified records:** one Postgres transaction updates stock and revenue exactly once, with an audit trail. Ask Kaira
  answers questions from those records.

The design rule: AI proposes, people decide, SQL computes.

## Problem-statement alignment

- **Public theme:** "Livelihoods and small business" (India Runs on Voice; ROUND2_OFFICIAL_REQUIREMENTS.md). Kaira's
  kirana counter is a direct small-business livelihood use case.
- **Private Round 2 statement:** **[PENDING: not read]**. Align this field after reading it (ROUND2_FINAL_COMPLIANCE.md).

## Target users

Owners and counter staff of small Indian grocery (kirana) stores who sell by conversation, often in more than one
language, and keep few or no written records.

## Core differentiator

Kaira does not just transcribe. It understands a live haggle, including corrections, counteroffers and who agreed, and
turns it into a proposed transaction with evidence. The owner then approves it, and only deterministic SQL changes stock
and revenue, exactly once. A wrong guess never silently becomes a wrong book entry.

## Technical architecture

- **Web:** Next.js 15 / React 19.
- **API:** FastAPI (Python 3.11).
- **Database:** Postgres 17 with row-level security per business.
- **Engine:** a deterministic negotiation and evidence engine.
- **Approval:** versioned, idempotent decisions (an approval applies once; a replay is refused).
- **Voice input:** the browser Web Speech API fills an editable box; any OS dictation tool, such as Wispr Flow, types
  into the same box. There is no Wispr API integration.
- **Running it:**
  - one-command Docker (`docker compose -f docker-compose.kaira.yml up --build`);
  - a public-demo image with the API private inside the container (`deploy/kaira/Dockerfile.public`);
  - per-visitor isolated synthetic demo shops.
- **Paid services:** none required.

Details: ARCHITECTURE.md.

## Supported languages

- **Input text:**
  - Telugu (script and romanised);
  - Hindi (Devanagari and romanised);
  - English;
  - code-mixed lines.
- **Browser speech recognition:** te-IN, hi-IN, en-IN are configured. They are **not yet tested with a live microphone**.

## Verified functionality (release `r10-hardened-final`)

- **The demo haggle, run in the real app in a browser:**
  - A Telugu/Hindi haggle becomes a proposed sale of 4 kg potatoes × ₹38 = ₹152, with evidence.
  - The owner confirms; stock goes 55.5 → 51.5 kg and revenue rises by ₹152.
  - A replayed confirmation is refused; the state persists after reload.
  - Ask Kaira answers from the updated records; a rejected proposal changes nothing.
- **Tests:**
  - backend 4,139 passed, 1 known historical failure;
  - browser 44 passed, 2 skipped, 0 failed;
  - web unit 177/177;
  - security 115 passed.
- **Public-demo security, verified locally in production mode:**
  - per-visitor isolated shops;
  - API not reachable directly;
  - no credentials in the browser bundle;
  - secure session cookies;
  - fair sign-in throttling;
  - API docs off.

## Known limitations (disclose)

- **Engine accuracy:**
  - fully solves 10 of 25 held-out haggles (round 8) and 9 of 30 (round 9);
  - 5 of 19 deals it called agreed were wrong on a blind set.
  - That is why the owner approves every sale.
- **Live voice not tested yet:** the *Speak* button and Wispr Flow dictation have not been tested live (pending owner
  test). The demo video uses typed lines and says so.
- **Synthetic narration:** the video voice is an offline Windows voice ("Heera").
- **Prototype only:** synthetic demo data, not a production service.

## Links

| Field | Value |
|---|---|
| Repository URL | **[PENDING]** `https://github.com/Tapanp1710/secondseat`, branch `r10-final-hardening`. Today the repository is **private** and the branch is not pushed |
| Live URL | **[PENDING / only if required]** none exists; do not enter one |
| Video URL | **[PENDING]** upload `docs/hackathon/media/kaira-narrated-walkthrough.mp4` (2:11) |
| Deck | `docs/hackathon/deck/kaira-deck.pdf` (7 slides) |

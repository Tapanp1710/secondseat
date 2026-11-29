# Kaira: product QA, first-time judge view (R10 final)

> Note (final round): the evidence folder `E:\kaira-qa\product-qa\` no longer exists; the paths below are a record
> only. Findings 1, 2 and 6 were fixed in `r10-submission-6287416` (FINAL_VERIFICATION_REPORT.md).

Agent: product-qa. Build audited: the local Docker demo at http://localhost:3300 (kaira-web-1, kaira-api-1, kaira-db-1),
source at HEAD `f5ec393`. Date: 2026-11-29. No application code was changed.

## How it was checked

- I used headless Chromium (Playwright from `apps/sunday`) at **desktop 1366x860** and **mobile 390x844** (isMobile, touch).
  The temp scripts were deleted afterwards. Screenshots, text dumps and JSON logs are in `E:\kaira-qa\product-qa\`
  (`crawl-report.json`, `interact-report.json`, `desk-log.json`, `mob-log.json`).
- Pages: `/`, `/login` (including the "Fill the demo shop owner account" button and one wrong-password attempt), `/select`, and
  `/b/kirana/{dashboard,counter,decisions,ask,inventory,orders,store,operations,memory}` as Ravi (owner). I also checked
  `/b/wovenwhale/{dashboard,meetings,decisions,ask}` as Ananya, `/b/nope/dashboard`, and `/b/kirana/dashboard` as Ananya.
- For every page I captured console errors and warnings, page errors, every response with status >= 400, and failed requests. I compared
  `scrollWidth` with `clientWidth`, and I listed every visible button, link and form control that has no accessible name (aria-label,
  label, text or title).
- Ask (read-only): I ran 3 suggested questions ("How much did I sell today?", "ఏ సరుకులు తక్కువగా ఉన్నాయి?", "Why did sales
  decline this week?") and "Today's briefing".
- Counter: I walked through the voice controls with the keyboard and checked computed focus outlines.
  - When the interaction run began, a counter conversation was **already active**. Another agent started it between my two runs, and its
    transcript holds lines such as "double click test". My script added two typed lines to that conversation:
    "నమస్కారం అండి, టమాటాలు ఉన్నాయా?" and "हाँ जी, टमाटर हैं। कितना चाहिए?".
  - The second line created a `Tomatoes · 0 kg PENDING` negotiation.
  - I did not start a new conversation. I did not end any conversation. I did not confirm, reject, edit or defer any decision, and I placed no orders.

## Findings

Severity scale:

- **critical**: blocks the demo or shows false data.
- **major**: misleading figures, or a visible defect a judge will notice on a primary path.
- **minor**: a real defect with a small impact.
- **cosmetic**: polish only.

Rows marked *(preference)* are design opinions, not defects.

No critical findings.

| # | Page | Severity | Finding | Evidence (E:\kaira-qa\product-qa\) | Cause (file:line) | Proposed minimal fix |
|---|------|----------|---------|-----------------------------|-------------------|----------------------|
| 1 | Ask (and Today's briefing) | **major** | Money figure tiles show raw paise: "revenue today 30,400 paise", "revenue this week 9,90,450 paise", "revenue last week: Ghee 1,24,000 paise". The sentence above the tiles correctly says ₹304, so the same answer shows two different-looking numbers. | `desk-20-ask-1.png`, `desk-21-ask-briefing.png` | `apps/sunday/lib/sunday.ts:77-87` (`formatFigure` handles `milli-*` units but not `paise`); rendered at `components/AskResultView.tsx:34-38` | In `formatFigure`: `if (unit === 'paise' && typeof f.value === 'number') return { value: formatPaise(f.value), unit: '' };` |
| 2 | Dashboard → Analytics → Sales trend (both businesses) | **major** | The day list shows only the **oldest 8** days of the window: 2026-11-16 to 11-23, five of them "orders 0 · revenue ₹0". Today and the 5 most recent days are cut off, with no "more" indicator. The sparkline above the list does include all days. | `desk-10-kirana-dashboard.png` (Sales trend card), `desk-40-ww-dashboard.png` | `apps/sunday/components/AnalyticsPanel.tsx:30` (`s.rows.slice(0, 8)`) | For `TREND` sections use `s.rows.slice(-8).reverse()` (newest first), or add a "Show all N days" toggle. |
| 3 | Counter (every load) | minor | Console error `404 HEAD /demo/counter_clear.wav` (twice on mobile). The probe is intentional, but the WAVs are git-ignored and not in the Docker image, so a judge with devtools open sees a red error on the main page. | `desk-log.json`, `mob-log.json`, `interact-report.json` (`deskCounterLog`) | `apps/sunday/components/DemoRecording.tsx:17` | Only probe when a build flag such as `NEXT_PUBLIC_DEMO_RECORDINGS=1` is set. Otherwise render nothing and skip the fetch. |
| 4 | Decisions / Counter / Dashboard / Analytics | minor | The same objects have several names. The nav says "Decisions". The page title says "Pending decisions", although the page also lists History. The dashboard tile says "Pending decisions". The counter says "Proposed sales" and "1 decision waiting for you". Analytics says "open decisions" and "sale decision(s)". | `desk-10-kirana-decisions.txt`, `desk-10-kirana-counter.txt`, `desk-10-kirana-dashboard.txt` | `app/b/[biz]/decisions/page.tsx:37`; `app/b/[biz]/dashboard/page.tsx:118`; `app/b/[biz]/counter/page.tsx:218,278` | Title the page "Decisions" with the subtitle "Proposed sales wait here until you approve them". Use "Decisions waiting" on the dashboard tile and counter link. |
| 5 | Decisions (WovenWhale) | minor | The empty state says "When Kaira hears a deal at the counter…", but the fashion business has no Counter (its nav has Meetings). | `desk-40-ww-decisions.png` | `app/b/[biz]/decisions/page.tsx:62` | Make the hint depend on `business.kind`. For fashion: "Decisions from analysed meetings appear here." |
| 6 | Ask | minor | The suggested question "Why did sales decline this week?" presupposes a decline. The data shows **+277.6 %**, and the answer correctly says "up 277.6%", but the button misleads. | `desk-20-ask-3.png` | `apps/sunday/lib/sunday.ts:113` | Rephrase as "How did sales change this week?" |
| 7 | Ask | minor | "How much did I sell today?" is routed to the `sales_change` intent. The answer opens with today's total, then adds a week-over-week comparison, 11 figure tiles, 13 evidence chips and the caveat "sales records alone cannot prove why customers bought less or more". That is a lot to read for a simple total. | `desk-20-ask-1.png` | `apps/api/secondseat/sunday/intent.py:34` (by design) | Optional: in the UI, collapse the figure tiles and evidence behind "Show the numbers" when the question is about "today". |
| 8 | Dashboard → Analytics | minor | Generic key/value rendering shows internal-looking labels: "change pct", "reorder count", "low stock count", "peak hour 18" (no unit), and "product Ghee" evidence chips repeated under every card. The panel reads unfinished compared with the hand-built cards above it. | `desk-10-kirana-dashboard.png` | `components/AnalyticsPanel.tsx:26,35`; labels from `normalizeAnalytics` in `lib/sunday.ts` | Add a small label map: "change pct" → "Change", "peak hour" → "Busiest hour (18:00)". Hide the evidence chips on the dashboard and keep them in Ask. |
| 9 | Dashboard | minor | "Top products" shows `₹3,410 · qty 5.5` with no unit and no time window. Analytics just below shows Ghee at ₹4,650 over 14 days. Both are correct (7 days vs 14 days), but nothing on screen explains why they differ. | `desk-10-kirana-dashboard-fold.png` | `app/b/[biz]/dashboard/page.tsx:141` | Title the card "Top products, 7 days" and use `formatQty(p.qty_milli, p.unit)`. |
| 10 | Counter (ended conversation) | minor | The negotiation card "Rice (Sona Masoori) · 1 kg" carries the badge **"Ambiguous: needs your decision"**, but the conversation has ended and no decision exists for it. The only pending decision is the onion one. A judge clicking through finds nothing to decide. | `desk-10-kirana-counter.txt` | `components/Conversation.tsx:60` | When the conversation has ended and no decision references the transaction, show "Ambiguous: not proposed (no price)" instead. |
| 11 | Counter | minor | A negotiation with no stated quantity renders as "Tomatoes · 0 kg". | `desk-32-counter-lines.png` | `components/Conversation.tsx:58` | Render "quantity not stated" when `qty_milli` is 0 or null. |
| 12 | Counter, FlowSteps | minor (a11y) | Step state is visual only. A completed step replaces its number with an `aria-hidden` check icon, and nothing tells a screen reader "done". Only the current step has `aria-current`. | `desk-31-voice-focus.png`, `interact-report.json` (`flow`) | `components/FlowSteps.tsx:14-19` | Add `<span className="sr-only">{done ? ' (done)' : ' (not yet)'}</span>` inside each `li`. |
| 13 | Counter, VoiceLine | minor (a11y) | The "Who is speaking?" text is a plain `span`, so the two toggle buttons ("Customer", "Me (shopkeeper)", which correctly use `aria-pressed`) have no group label. | `interact-report.json` (`deskVoice`) | `components/VoiceLine.tsx:67-73` | Wrap them in `role="group" aria-labelledby="who-speaks"` and give the span that id. |
| 14 | Counter | cosmetic | Raw enum badges: "CONVERSATION_ACTIVE", plus negotiation states "NEGOTIATING", "REJECTED", "PENDING". | `desk-30-counter-active.png` | `app/b/[biz]/counter/page.tsx:244`; `components/Conversation.tsx:61` | Map the enums to plain words ("Listening for deals", "Negotiating", …). |
| 15 | Counter transcript | cosmetic | Speaker confidence appears twice ("Customer · 100%" and "100% sure"). For a **typed** line it reads as if a voice match happened. | `desk-31-voice-focus.png` | `components/Conversation.tsx:30-31` | Drop the second span. Hide confidence when the origin is typed. |
| 16 | Ask / Dashboard | cosmetic | The evidence chip reads "order order 93 ₹152…": the type prefix repeats the label. | `desk-20-ask-1.png` | `components/EvidenceChips.tsx:15` | Skip the type span when `evidenceText(e)` already starts with `e.type`. |
| 17 | Sidebar | cosmetic | "Ravi Sharma (Kirana owner) (owner)": the role is shown twice. | `desk-10-kirana-dashboard-fold.png` | `app/b/[biz]/layout.tsx:48` | Hide the role suffix when the display name already contains it, or drop the suffix. |
| 18 | Insights / Analytics / Ask | cosmetic | "1 product(s)", "1 customer request(s)", "1 sale decision(s)", "2 completed order(s)". The lowercase label "illustrative: based on synthetic demo data" differs from "Illustrative: synthetic demo data" a few cards below. | `desk-10-kirana-dashboard.txt` | API text in `apps/api/secondseat/sunday/*` | Pluralise properly and use one label string. |
| 19 | Inventory | cosmetic | Soap shows "47 pcs" next to "₹35.00/piece", while other rows use "pack" consistently. | `desk-10-kirana-inventory.png` | unit label mapping in `lib/format.ts` | Use one word for the unit. |
| 20 | All pages | cosmetic | Every route has the same `<title>` ("Kaira — Your AI Business Companion"), so browser tabs and history are indistinguishable. | `crawl-report.json` | `app/layout.tsx` metadata | Add per-route titles ("Counter · Kaira"). |
| 21 | Landing (mobile) | *(preference)* | At 390x844 the "Sign in to the demo shop" button sits below the fold, after the four step cards. | `mob-01-landing-fold.png` | `app/page.tsx:20-29` | Move the CTA above the steps on small screens, or make the steps a 2x2 grid. |
| 22 | Nav (mobile) | *(preference)* | Counter, the core flow, is the 6th item in a horizontally scrolling nav and is off-screen at 390 px. The dashboard's "Start at the counter" card makes up for this. | `mob-10-kirana-dashboard.png` | `components/BizContext.tsx:16-27` (order) | Put Counter second, after Dashboard. |
| 23 | Insights / Ask | *(preference)* | Reorder suggestions such as "order 12.618 l" and "order 2.868 kg" are exact by the documented rule, but no shopkeeper orders 2.868 kg. | `desk-10-kirana-dashboard.png` | documented rule ("kg and litres exact") | Round kg and litres up to 0.5 or a pack size for display, and keep the exact value in "How this was worked out". |
| 24 | Ask | *(preference)* | A Telugu question gets an English answer (the figures are correct). This matches the docs, but a judge may expect a reply in the question's language. | `desk-20-ask-2.png` | — | Say "Answers are in English" in the Ask subtitle. |

Not a defect, noted to avoid confusion: the bell badge shows **2** while the "Pending decisions" tile shows **1**. The bell counts
unread notifications (aria-label "Notifications, 2 unread"), not decisions (`components/NotificationBell.tsx:25,59`).

## Checked and passed

- **Errors:** I saw no page errors (uncaught exceptions) on any page, at either viewport, for either account. The only non-2xx responses were:
  - the expected initial `401 GET /api/auth/me` before sign-in;
  - the intentional wrong-password `401 POST /api/auth/login`;
  - the `/demo/counter_clear.wav` 404 (finding 3).
- **Mobile overflow:** there is no horizontal overflow at 390 px on any audited page (scrollWidth equals clientWidth). This covers the active counter with
  the voice box and all four WovenWhale pages.
- **Accessible names:** the automated audit found zero visible buttons, links or form controls without an accessible name on any page.
  - The new voice controls have proper names: "Speak this line"/"Stop the microphone" (`aria-pressed`), "Speech language", "Use microphone".
  - The textarea is labelled through a `label` element with the sr-only class.
- **Keyboard:** Tab order through VoiceLine is logical: Customer → Me (shopkeeper) → Speech language → Speak → text box → (Add, when enabled).
  Ask goes mic → language → question. Every focused control showed the 2 px `#7aa2ff` focus-visible outline (`app/globals.css:8`).
- **Telugu and Hindi rendering:** Telugu and Devanagari render correctly in the transcript, the Ask chips, the language selects (తెలుగు, हिन्दी) and the
  decision evidence. Native-script Telugu evidence shows correctly on the Decisions page.
- **Sign-in:**
  - "Fill the demo shop owner account" fills `ravi.kirana@demo.sunday.app` and works on both viewports.
  - A wrong password shows "Email or password is incorrect.".
- **Access control:**
  - Ananya sees only WovenWhale.
  - `/b/kirana/dashboard` as Ananya, and `/b/nope/dashboard`, show "This business is not available" with a link back.
- **Consistency of figures:**
  - Revenue today ₹304.00 = two counter orders of ₹152 (orders 92 and 93), and Orders today = 2.
  - Pending decisions = 1 on the dashboard, Decisions, Counter and "What needs my attention today?".
  - Ask's sentence figures match the dashboard: ₹9,904.50 over 7 days and 37 orders.
- **Ask speed:** the three Ask answers returned in 0.7–1.6 s, and Today's briefing in 0.6 s. All answers carry the "Illustrative:
  synthetic demo data" label, "Computed from your records" and evidence chips.
- **Honesty labels are visible everywhere:**
  - "DEMO WORKSPACE · SYNTHETIC DATA" banner;
  - the "Typed" origin badge on typed lines;
  - "A written sample, not a recording and not live";
  - "Continuous server listening: Not available";
  - "Draft, not sent" on the purchase order;
  - "Inferred, not verified" in Memory.
- **Empty states:** WovenWhale shows "No meetings yet" / "Select a meeting", "No pending decisions" (wording: finding 5),
  "No reports yet", "No purchase orders" and "Your cart is empty".
- **15-second test:**
  - The landing page states the product, the user (kirana stores), the core rule ("AI proposes, you decide, the database computes") and
    four steps, with one primary button.
  - The dashboard leads with "Start at the counter", then four labelled KPI tiles in ₹.
  - A first-time judge can tell what Kaira is and where to click. The main things that would mislead them are finding 1 (paise in Ask)
    and finding 2 (Sales trend list).

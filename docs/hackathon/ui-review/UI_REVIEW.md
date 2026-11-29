# Kaira UI redesign: glass design system (30 Nov 2026)

Branch `r10-glass-ui` (local only; nothing pushed or deployed). Recovery tag: `r10-pre-glass-efb7a50`. Design system:
DESIGN_SYSTEM.md. Screenshots: `before/` and `after/`, 13 pages × desktop 1440 / tablet 834 / mobile 390, full page,
taken from the running app (before: the previous build; after: the production build of this branch, `kaira-test`
stack).

## Audit of the previous UI (from `before/`)

| Area | Problems found |
|---|---|
| Overall | No design system beyond 6 colours and system fonts. Every section is the same bordered box; no hierarchy between the background, navigation, workspace and controls |
| Shell | A flat sidebar that stops at the viewport; a loud full-width demo banner; account controls mixed with the business name |
| Dashboard | Four identical KPI boxes; a small chart floating in a large empty box. Analytics dumped raw internal keys to users ("change pct", "low stock count", "unit l · category Oil & Ghee · sold 7.5 · revenue ₹4,650"), repeated "product X" pills, and several "Illustrative" banners; nested cards inside cards |
| Counter | The orb in a box of its own, far from the controls it reflects; transcript rows piled with badges; negotiations as dense key-value text; pending and agreed deals looked alike |
| Decisions | Five equal-weight buttons, evidence as an unstyled block, badges piled up |
| Inventory | Three identical buttons on every row (90 buttons); an unbounded movement list of 120+ rows; internal reason codes (`counter_sale`, `seed`) shown to users |
| Ask | Answer figures as dozens of equal boxed tiles |
| Entry pages | A centred orb plus four step cards (a generic template look) |

## What changed

- **Design system** (DESIGN_SYSTEM.md):
  - Instrument Sans, with tabular figures.
  - A restrained palette that keeps Kaira's azure; amber, green and red carry meaning only.
  - Five surface levels: background with fixed ambient light, `k-nav`, `k-panel`, `k-inset`, `k-float`, `k-pop`. Glass
    is never stacked on glass, and there are opaque fallbacks.
  - Radius and motion tokens, plus a reduced-motion rule.
  - Primitives: `Card` variants, `Section`, `Stat` / `StatRow`, refined `Button`, `Badge`, inputs, empty and error
    states.
- **Shell:**
  - Desktop: a glass sidebar with a static brand mark, the business, an active indicator, and the account area at the
    bottom.
  - Mobile: a glass top bar with a scrolling nav.
  - One notification bell instance, whose popover opens up or down depending on placement.
- **Dashboard and analytics:**
  - One summary panel: figures, the counter shortcut and Ask.
  - A scaled, labelled revenue chart with a text alternative.
  - Clean lists, and real tables with headers (scrolling inside the panel on tablets, stacked on phones).
  - Weekday and hour charts.
  - One quiet synthetic-data note, with rules under "How this is calculated".
- **Voice workspace:**
  - The orb sits on a glass stage, with a state-coloured status, the real "● Microphone on mm:ss" indicator and the
    Speak / Pause / Resume / Stop controls beside the line composer. The stage is compact on phones.
  - Transcript as chat rows; negotiations as a price ladder (green only when agreed).
  - Decisions with evidence as a quote block, a primary Confirm and a separated Reject.
  - A slim stepper and a green "Business updated" panel.
  - The orb gains a clamped halo and a glass reflection arc. Its 11 states and lifecycle are unchanged.
- **Inventory and operations:**
  - A product table with filters; row actions are quiet (hover or focus on desktop, always visible on touch).
  - Movements in plain language, the latest 20 with "Show more".
  - Orders, operations ("Waiting for your approval" / "Decided and past"), store, decisions (counts, paged history),
    memory and meetings (list and detail, with a real empty state).
- **Entry pages:** an editorial landing page with the orb's honest idle status; a split sign-in; the business list as rows.

All data shown comes from the API; nothing was mocked to improve screenshots. Button names, roles, aria-labels and test
ids were preserved.

## QA

| Check | Result |
|---|---|
| Horizontal overflow, 13 pages × 3 sizes (after) | 0 px everywhere. The first pass found 75 px on the tablet dashboard (an 8-column table) and cramped figures, both fixed |
| Page errors (after) | none |
| Web unit tests | 223 / 223 |
| Type check / lint | clean / clean |
| Production build (`next build` in `deploy/kaira/Dockerfile.web`) | succeeded |
| Browser suite, all 53 tests, production build | 51 passed, 2 skipped (known: demo WAV, live STT), 0 failed (run twice, before and after the last layout fix) |
| Orb and mic lifecycle (mocked mic) | `e2e/orb-voice.spec.ts` 7 / 7 within the suite |
| Reduced motion | covered by the orb test; global rule in globals.css |

## Limitations

- Visual review was done on screenshots from headless Chromium. Real-device checks on Safari and iOS are not done
  (`backdrop-filter` has fallbacks).
- The Indic scripts use system Noto fonts, not Instrument Sans.
- The counter header still shows the server's raw conversation state next to "Active".
- The Next.js dev-mode "N" badge visible in iteration screenshots is not part of the product (absent in `after/`).

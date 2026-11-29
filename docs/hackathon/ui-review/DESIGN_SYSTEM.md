# Kaira glass design system

One system for the whole app. Tokens: `apps/sunday/tailwind.config.ts`. Surfaces and utilities: `apps/sunday/app/globals.css`.
Primitives: `apps/sunday/components/ui.tsx`.

## Principles

1. **Information first.** Business facts (stock, money, decisions) carry the visual weight. Decoration that competes
   with them is removed.
2. **One glass level per area.** The page background holds glass panels. Inside a panel, use flat rows, hairline
   dividers or `k-inset`, **never another glass panel**.
3. **Colour means something.**
   - azure `glow`: action, live, or the current item;
   - amber: waiting for the owner, pending, not agreed;
   - green `okx`: confirmed, applied, verified;
   - red: error or destructive.
   - Neutral by default. Colour is never the only signal; there is always text.
4. **Restraint.**
   - At most one badge per item, used for state.
   - No emoji, no decorative blobs or icons, no random gradients.
   - Uppercase labels (`k-label`) only for small field labels above figures.
5. **Numbers are tabular** (`k-num`) and right-aligned in tables and lists.
6. **Honesty.** No invented figures, no fake activity. Anything synthetic or illustrative is said once, quietly.

## Surfaces (back to front)

| Level | Class | Use |
|---|---|---|
| 0 | `body` | Deep ink with fixed ambient light (cool top-left, faint warm bottom-right). Never animated |
| 1 | `k-nav` | Sidebar and mobile top bar |
| 2 | `k-panel` (= `<Card>`) | Primary workspace sections. Radius 14, hairline border, inner top highlight, soft shadow, blur 14 px |
| 2b | `k-inset` (= `<Card variant="inset">`) | Sub-areas inside a panel (evidence, quoted text, empty states). No blur |
| 3 | `k-float` (= `<Card variant="float">`) | Raised controls: the voice stage, sticky actions. Radius 18 |
| 4 | `k-pop` | Popovers and menus (notifications) |

Opaque fallbacks apply where `backdrop-filter` is unsupported.

## Type

- **Typeface:** Instrument Sans (`next/font`, self-hosted at build), with Noto fallbacks for Telugu and Devanagari.
- **Scale:**
  - page title 1.6 rem semibold, tracking −0.015 em (`PageTitle`);
  - section title 0.875 rem semibold `fog-200` (`Section`);
  - body 0.875 rem;
  - meta 0.75 rem `fog-500`;
  - field label `k-label` (11 px uppercase, tracked).
  - Figures: `Stat` (1.5 rem semibold tabular).

## Components (`components/ui.tsx`)

- `Card` with variants `panel` | `float` | `inset` | `plain`.
- `Section` (title, meta, actions).
- `Stat` and `StatRow` (figures in one row divided by hairlines, never one card per figure).
- `Button`: `default` (hairline glass), `primary` (azure, used once per area), `danger`, `ghost`.
- `Badge`: square-ish, 11 px, tone border.
- `inputCls`, `Field`, `Empty`, `ErrorBox`, `Skeleton`, `PageTitle`.
- `KairaMark` (static brand sphere).
- The live `Orb` belongs only to the voice workspace, Ask, and sign-in or loading states.

## Lists and tables

Rows separated by hairlines (`k-rows`, or `divide-y divide-white/[0.07]`), not a card per row. Actions on rows are
quiet (`ghost` or small `default`). Long histories show the latest N with a "Show more" control.

## Motion

- 180 ms `cubic-bezier(.2,.7,.2,1)` (`k-trans`) for colour, border and shadow.
- Pages enter with a 260 ms, 4 px fade (`k-enter`).
- No looping decoration. The orb is the only continuous animation, and only on the voice workspace.
- `prefers-reduced-motion` disables all of it.

## Must be preserved in every redesign

All existing visible text used by tests and users:
- labels: button names, headings such as "Negotiations: what Kaira understood", "End conversation", "Send lines",
  "Sent N typed lines.";
- every `data-testid`;
- every `aria-label`;
- the `Workspace` navigation.

Also preserve: API calls, routes, props, behaviour, and the voice and orb lifecycle (components/Orb.tsx and its states,
VoiceLine controls, the mic indicator).

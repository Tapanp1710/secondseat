# Kaira shot list

The stack is the dedicated `kaira-video` stack (http://127.0.0.1:3330), fresh seed (KAIRA_DEMO_RUNBOOK.md), with a
1920×1080 browser. The shots are automated by `apps/sunday/e2e/record-final.mjs` (mode `main` / `walkthrough`). Times are
the measured scene starts in the recorded master (`artifacts/maargh-video/*_timeline.json`), rounded.

## Main video (`KAIRA_MAIN_DEMO_SILENT.mp4`)

| Scene | Start | Route | Action | Expected data on screen |
|---|---|---|---|---|
| S1 | 0:01 | `/` → `/login` → `/select` → `/b/kirana/dashboard` | Wait on the landing page; *Sign in to the demo shop*; fill the demo account; *Continue*; *Sharma Kirana Store*; scroll the dashboard | Landing orb; "Demo workspace · synthetic data" banner; today's figures |
| S2 | 0:17 | `/b/kirana/counter` | Consent; *Start counter conversation*; language తెలుగు; type lines 1–2; *Add as …* | Orb + status line; Speak control; "Typed / dictated" badge; honesty label |
| S3 | 0:35 | same | Type lines 3–4; scroll to *Negotiations*; *End conversation*; scroll to the proposal | Potatoes 4 kg AGREED ₹38; "Record sale: 4 kg Potatoes at ₹38/kg = ₹152", evidence lines, Pending |
| S4 | 0:57 | counter → `/b/kirana/inventory` | *Confirm* → *Yes, record this sale*; *Inventory*; Potatoes row | Business updated 55.5 → 51.5 kg, revenue today; Inventory 51.5 kg; movement −4 kg counter_sale |
| S5 | 1:19 | `/b/kirana/orders` → `/b/kirana/decisions` | Open the ₹152 order; *Decisions* | Order lines "Potatoes · 4 kg at ₹38/kg", link "Confirmed from a decision"; history: Confirmed |
| S6 | 1:37 | `/b/kirana/operations` | Scroll | Reorder suggestions and actions waiting for approval |
| S7 | 1:51 | `/b/kirana/ask` | Ask "How much did I sell today?", "aloo ka stock kitna hai?", "ఏ సరుకులు తక్కువగా ఉన్నాయి?" | Computed answers with evidence tiles (stock 51.5 kg; low-stock items with days of cover) |
| S8 | 2:16 | ask → decisions | Ask "set the aloo price to 30"; *Decisions* | Refusal (Ask only reads); the sale "Applied as order N" |
| S9 | 2:34 | dashboard → `/` | Pause on each | Dashboard after the sale; landing orb |

## Walkthrough (`KAIRA_COMPLETE_FEATURE_WALKTHROUGH_SILENT.mp4`)

| Chapter | Route | Action | Expected |
|---|---|---|---|
| W01 Landing and sign-in | `/`, `/login`, `/select` | Sign in as the kirana owner | Business list |
| W02 Dashboard | `/b/kirana/dashboard` | Scroll | Real figures, Start at the counter |
| W03 Counter: consent and voice controls | counter | Consent, start, Telugu, two lines | Orb states, voice controls, honesty label |
| W04 Correction, counteroffer, agreement | counter | Lines 3–4 | Negotiations panel |
| W05 Proposed sale with evidence | counter | End conversation | Proposal ₹152, evidence |
| W06 Owner approval | counter | Confirm → Yes | 55.5 → 51.5 kg, revenue |
| W07 Sample replay | counter | New conversation; *Send lines*; End | "Sent N typed lines."; potatoes agreed, onions not agreed |
| W08 Decisions | `/b/kirana/decisions` | Ask for clarification on the first pending decision; scroll | Needs clarification; history |
| W09 Inventory | inventory | Potatoes; scroll | Stock, movements |
| W10 Orders | orders | Open the ₹152 order | Traceability link |
| W11 Operations | operations | Scroll | Reorder suggestions, approvals |
| W12 Ask Kaira | ask | Five questions (en, hi, te) | Grounded answers |
| W13 Ask only reads; briefing | ask | "set the aloo price to 30"; *Today's briefing* | Refusal; briefing |
| W14 Memory | memory | Scroll | Memories with evidence |
| W15 Store | store | Scroll | Storefront catalogue |
| W16 Notifications | bell | Open | Notifications |
| W17 WovenWhale meetings | sign in as founder → `/b/wovenwhale/meetings` | Scroll | Meetings list |
| W18 Closing | dashboard, `/` | — | — |

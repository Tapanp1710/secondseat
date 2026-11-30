# Kaira release notes: glass UI, Kaira's orb page and the submission video

| Item | Value |
|---|---|
| Branch | `r10-glass-ui` (head `286cd4b`, 30 Nov 2026) |
| Compared with | remote `main` at `99e1f80` (`origin/main`) |
| Range | `git log --oneline 99e1f80..r10-glass-ui`: 12 commits |
| Size | 148 files, +4,158 / −1,436 lines: web app `apps/sunday` (48 files), docs (86), video artifacts (14) |
| Backend | **Unchanged.** No changes under `apps/api`, `database/`, `deploy/` or the compose files; same API, schema and seed |
| Status | **Not deployed.** Local only: not pushed and not publicly deployed |

## Summary

This release changes the look and the presentation of Kaira; its behaviour is the same. The whole web app moves to a
"glass" design system. Kaira gets its own page with a large orb, which docks small in the navigation and travels
between the two. The dashboard, operations, decisions and memory pages are decluttered. New browser tests cover the
orb page. The videos are re-recorded with a smooth capture pipeline, and a 2:52.5 final cut is prepared for the
hackathon submission.

## Changes (oldest first)

### Release documentation

- `efb7a50` docs(release): push result, health checks and API code fingerprint (needs the owner to check Render).

### Glass design system

- `a904712` **Foundation.**
  - Design tokens, an ambient background and glass surface levels (`k-nav`, `k-panel`, `k-inset`, `k-float`, `k-pop`)
    with opaque fallbacks.
  - Instrument Sans, tabular numbers, motion tokens and reduced-motion support.
  - Refined primitives (Card, Section, Stat/StatRow, Button, Badge, inputs, empty and error states) with the same APIs.
  - The glass app shell and a single notification bell.
  - 39 "before" screenshots and `ui-review/DESIGN_SYSTEM.md`.
- `59561bc` **Landing, sign-in and business selection.** An editorial landing page with one primary action and the
  orb's honest idle status; split sign-in; the business list as hairline rows.
- `e198ac8` **Dashboard, analytics and Ask.**
  - One summary panel and a scaled revenue chart with an accessible text table.
  - Labelled analytics figures and tables.
  - Ask gets a floating composer, readable answers and compact evidence tiles.
- `963d7da` **Inventory, orders, operations, store, decisions, memory and meetings.**
  - Inventory: one product table with filters, and movements in plain language.
  - Orders: expandable rows.
  - Operations: waiting work separated from past work.
  - All button names, roles, aria-labels and test ids kept.
- `61a30b1` **Voice workspace on a glass stage.**
  - The orb sits on a float stage with a state-coloured status line.
  - The real microphone indicator and *Speak / Pause / Resume / Stop* sit beside the line composer.
  - The transcript shows as chat rows; negotiations show as a price ladder.
  - Decision cards show evidence as an inset quote and "Applied as order N".
- `c0adb01` **Responsive fixes.** Wide tables scroll inside their panel on tablets, and summary figures go two-up
  below `lg`. Includes "after" screenshots and the UI review: 0 px overflow on 13 pages × 3 sizes.

### Kaira's orb page and docking

- `4cbbdb5` **Kaira's own page and the docking orb.**
  - `/b/[biz]/kaira` shows a large orb (380 px; 250 px on phones) with its real status, and links to the counter and
    to Ask. **The page never starts the microphone.** Choosing a business now opens it.
  - The brand mark becomes a small live orb (`OrbDock`) that links to the page. It shrinks and grows between the two
    on navigation (FLIP with the Web Animations API), and the animation is skipped under reduced motion.
  - The shop's orb state is polled once per business layout.
  - A *Switch* link changes business.

### Orb tests

- `38b426f` **e2e: `e2e/orb-page.spec.ts`.** The orb page shows the real status and never requests the microphone. The
  orb shrinks into the dock and grows back, does not animate under reduced motion, and fits at 375 px.

### Declutter

- `5d0e0c7` **Dashboard, operations, decisions and memory.**
  - Dashboard: analytics in tabs, Overview first. The duplicated summary, reorder, slow-mover and best-seller blocks
    are removed. Anomalies, requests and bottlenecks are grouped per product (`lib/analyticsGroups.ts`).
  - Operations: waiting actions first; history as one-line rows with details on demand. Raw JSON only appears inside a
    closed disclosure.
  - Decisions: history as compact rows that expand to the evidence and the audit trail.
  - Memory: one-line sources and small *Verify* / *Mark outdated* actions.
  - Page heights at 1440 px: dashboard 5,739 → 1,975; operations 15,171 → 2,591; decisions 4,512 → 1,244;
    memory 3,291 → 2,297.
  - Behaviour and API calls are unchanged.

### Videos

- `b3b784b` Re-recorded both silent masters on the new UI with Kaira's orb page (now superseded by `286cd4b`).
- `286cd4b` **Smooth video capture.**
  - `e2e/video-kit.mjs` captures slow motion (page time and animations at half speed). That gives about twice the
    frames of Playwright's recorder, assembled at a constant 30 fps. A drawn cursor glides to clicks with a click ring,
    and scrolling is eased.
  - `record-final.mjs`: main demo with 11 scenes (3:26.9), and a walkthrough with 18 chapters (6:15.0) that now
    includes a WovenWhale meeting analysed into decisions and actions.
  - `compose_final.py`: fades, captions and an honesty label, in Inter.
- **Final submission video (this release; in the working tree, not committed).**
  - `docs/hackathon/video/cut_main.py` cuts the main capture to **2:52.5**
    (`artifacts/submission/KAIRA_MAIN_DEMO_FINAL_SILENT.mp4`). It removes only seven still holds, joined with 0.2 s
    dissolves.
  - The cut has its own timeline and SRT (22 cues).
  - Updated narration script, storyboard, shot list, recording guide and runbook. `make_srt.py` now reads the
    *Narration* column by name.

### Final videos

| Video | File | Length | Format |
|---|---|---|---|
| **Submission (primary)** | `artifacts/submission/KAIRA_MAIN_DEMO_FINAL_SILENT.mp4` + `KAIRA_MAIN_DEMO_FINAL.srt` | 2:52.5 | 1920×1080, 30 fps, H.264; silent stereo AAC 48 kHz for the owner's own narration |
| Feature walkthrough (supporting) | `artifacts/maargh-video/KAIRA_COMPLETE_FEATURE_WALKTHROUGH_SILENT.mp4` | 6:15.0 | same |
| Uncut main master | `artifacts/maargh-video/KAIRA_MAIN_DEMO_SILENT.mp4` | 3:26.9 | same |

The demo scenario shows a typed Telugu counter negotiation (3 → 4 kg, ₹40 → ₹38, agreed) and a sale proposed with
evidence. After the owner approves, **4 kg × ₹38/kg = ₹152** is recorded once: Potatoes **55.5 kg → 51.5 kg**, and
revenue today **+₹152**. The video then traces the sale through inventory, orders and decisions. It also shows an
owner-approved daily report, Ask answering from the shop's records and refusing a price change, and memory with sources.

## Tests

Re-run for this release on 30 Nov 2026 (full results and commands: KAIRA_FINAL_QA_REPORT.md):

- Web: type check and lint clean; unit tests 228/228; `next build` succeeds.
- Browser suite: 55 passed, 2 skipped, 0 failed; orb page spec 16/16 over 4 repeats.
- Backend: 4124 passed, 2 failed (the known negotiation baseline, and an Ask test broken by data left in the reused
  local test database; no backend code changed in this release), 33 skipped, 6 xfailed.
- Earlier, from commit messages: 223/223 unit and 51 passed / 2 skipped browser at `c0adb01`.
- `e2e/orb-voice.spec.ts` and `e2e/r10-voice-ledger.spec.ts` (9/9) against the voice workspace redesign, and
  `e2e/workflows.spec.ts` (6/6) against the page redesigns.

## Known limitations

- **No live speech in the videos.** The counter lines are **typed into the box the *Speak* button fills**, and the
  video says so on screen. Headless recording has no microphone, so the footage does not show live speech recognition.
  The microphone lifecycle is covered by mocked-microphone browser tests. A physical microphone still needs the owner's
  hardware test.
- **The orb page never turns on the microphone.** It only shows status. The microphone opens only from *Speak* on the
  counter.
- **Server live capture** (faster-whisper / Sarvam) is off in the Docker demo (`LIVE_STT_PROVIDER: none`).
- **Not implemented:** customer credit and balances, payments, expenses and profit, and kirana follow-up tasks
  (KAIRA_FINAL_BASELINE.md). The ₹152 is revenue: it is not a payment, a collection or profit.
- **No narration yet.** The final video has a silent track until the owner records their own voice
  (KAIRA_VOICEOVER_RECORDING_GUIDE.md). No synthetic voice is used.
- **Server responses look faster on video.** The capture runs the page at half speed, so on-screen motion is true to
  the app, but server responses can look up to twice as fast as they were.
- **Dashboard loading skeleton.** It shows for about 0.3 s after the orb shrinks (real loading).
- **`base.mp4` is not scripted.** The overlay-free capture that `cut_main.py` reads is not written by any script in the
  repo. KAIRA_DEMO_RUNBOOK.md §5.4 gives a command that reproduces it exactly.

## Not deployed

The glass UI, the orb page and everything else in this release exist **only on the local branch `r10-glass-ui`**. They
are not pushed (no remote branch contains `286cd4b`; `origin/main` is still `99e1f80`) and are **not publicly
deployed**: nothing hosted includes this release. Run it locally with KAIRA_DEMO_RUNBOOK.md (demo stack on http://localhost:3300). Do not describe the glass
UI as live anywhere in the submission.

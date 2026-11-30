# Kaira video QA (30 Nov 2026, decluttered UI, smooth capture)

Both masters were re-recorded after the UI declutter (5d0e0c7), each on a freshly seeded synthetic stack, with the new
capture pipeline (`apps/sunday/e2e/video-kit.mjs`): the page runs at half speed while Chrome's frames are captured, so the
assembled 30 fps video has roughly twice the frames Playwright's recorder delivered (~20 fps). A drawn cursor glides
(eased) to everything that is clicked, scrolling is eased, scene captions and the honesty label fade in and out, and the
video fades in from and out to black. Nothing is generated: every frame is a frame Chrome rendered of the running app.
Previous masters: `artifacts/maargh-video/previous-ui/`.

| | Main demo | Feature walkthrough |
|---|---|---|
| File | `KAIRA_MAIN_DEMO_SILENT.mp4` | `KAIRA_COMPLETE_FEATURE_WALKTHROUGH_SILENT.mp4` |
| Size, SHA-256 prefix | 9,407,719 B, `5b356d438a2819e6` | 18,708,345 B, `f4a1d0a22852dd9a` |
| Duration | **3:26.9** | **6:15.0** |
| Captured frames | 4,701 | 12,550 |
| Video / audio | H.264 1920×1080, constant 30 fps, yuv420p, CRF 17; AAC stereo 48 kHz **silent** | same |
| Full decode | no errors | no errors |
| Subtitles | `KAIRA_MAIN_DEMO.srt`, 23 cues from KAIRA_VOICEOVER_SCRIPT.md | none (no narration script) |
| Scenes | 11, all completed, none over time | 18, all completed, none over time |

## Scene starts

Main: M1 0:00 sign-in and Kaira's page · M2 0:17 dashboard (orb shrinks into the navigation; analytics tabs) · M3 0:36
counter · M4 0:56 negotiation and proposal · M5 1:20 approval, Business updated 55.5 → 51.5 kg, ₹152 · M6 1:38 inventory
and orders · M7 1:58 decision history with evidence · M8 2:13 operations: daily report prepared and approved · M9 2:31
Ask (sales, Telugu low stock, price change refused) · M10 3:01 memory · M11 3:13 orb grows back, landing page.

Walkthrough: W01 0:00 · W02 0:18 dashboard and every analytics tab · W03 0:40 counter · W04 1:02 negotiation · W05 1:24
proposal · W06 1:40 approval · W07 1:58 sample replay · W08 2:24 clarification and history · W09 2:48 inventory · W10
3:06 orders · W11 3:21 operations with readable execution details · W12 3:45 Ask in three languages · W13 4:25 change
refused · W14 4:37 memory · W15 4:51 store · W16 5:03 notifications · W17 5:12 WovenWhale meeting typed, analysed into
decisions, action items and open questions · W18 6:02 closing.

## Checks

- Frames viewed at every scene: no error screens, no empty states where data is expected, captions readable.
- Smoothness: consecutive frames during cursor moves, the orb shrink and scrolls each show a new position (no repeated
  frames during motion).
- **A first walkthrough take was discarded**: the stack's Postgres restarted under machine load (Docker VM memory/I-O
  pressure while capture and composing ran together) and the Decisions page showed "Request failed (500)" for a minute.
  The re-take ran with only the needed stack up; its API logged no 5xx and the database no crash.

## Honesty

- No synthetic narration, no mock UI. The cursor is an overlay drawn by the capture kit, not part of the app.
- **No live microphone.** Counter lines are typed into the box *Speak* fills; the on-screen label says so in every
  counter scene. The orb page never requests the microphone (`e2e/orb-page.spec.ts`).
- The page ran at half speed while captured and the video plays at normal speed, so on-screen motion and waits are true
  to the app; server responses can look up to twice as fast as they were.
- Every number comes from a real backend operation on the fresh synthetic seed.

## Known weaknesses

- Main is 3:27, longer than the earlier ~2:45 target, because it now also shows operations, decision evidence and memory.
- The dashboard shows its loading skeleton for about a third of a second after the orb shrinks (real loading).

# Live meeting intelligence: architecture, limits and measurements

Branch `feat/live-meeting-intelligence`, created from PR #7's head `b69ec46`. **It depends on PR #7** (meeting companion,
migrations 0010–0019) and adds migration **0020**. It can only be integrated after PR #7, and the same production-migration
gates apply. Nothing here has been deployed.

```
browser (organiser)                              API process (FastAPI, one uvicorn worker)                    Postgres
 getUserMedia / getDisplayMedia ─► AudioWorklet ─► POST chunks (seq, offset_ms) ─► LiveManager (per stream):
 (user picks the source)            resample 16 kHz   same-origin /api rewrite        reorder · dedupe · gap
                                    PCM16, 500 ms     bounded backlog, retry          energy VAD segmenter
                                                                                       ▼ worker thread
                                                                                     STT provider (none | faster_whisper | dev_fixture)
                                                                                       ▼ final segment, permissions re-checked
                                                                                     meetings.add_utterance ─► analyse ─► policy ─► insights / proposed captures ─► ss.meeting_*
 ◄────────────── events (partials, finals, insights, captures, gaps, errors) by long-poll ◄──────────────
```

## 1. Audit of what existed before this branch (PR #7 head `b69ec46`)

| Area | State before | Evidence |
|---|---|---|
| Meeting creation, modes, consent | **Works.** Four modes; consent required except `off`; client meetings need a client. | `services/meetings.create_session`; `test_meetings.py` |
| Capture permission | **Works.** Organiser only; `off` and ended meetings rejected and audited. | `check_capture_allowed`; `test_meeting_audit.py` |
| Browser microphone | **Partial.** Web Speech API fills the "What was said" box, one utterance per press, organiser must press Send. Recognition runs in the browser vendor's service; no audio reaches SecondSeat. Tested only with a scripted fake. | `components/Meetings.tsx` `toggleMic` |
| Utterance ingestion | **Works** for typed turns: idempotent per `client_key`. | `add_utterance` |
| Meet import | **Works offline** (REST v2 export). Never attaches to verified participants. | `import_meet` |
| Speaker identity | verified / claimed / unverified; organiser picks speakers. **No way to correct attribution after the fact.** | `_add_participant_from_input` |
| Internal / client / confidential behaviour | **Works.** Room only for answers and verified corrections when every participant may see them. | `audience`, `room_may_see` |
| Cross-meeting memory | **Works** (dates and quantities; keyword matching). | `_cross_meeting` |
| WebSocket infrastructure | **None.** No WebSocket code in API or web. | grep |
| Server STT/TTS | **Stub**: `POST /api/voice/transcribe` and `/voice/speak` return 501. | `routers/api.py` |
| Audit | Lifecycle events without transcript text. | `meeting_audit` |

What was missing for live meetings: any audio path to the server, a transcription engine, segmentation, chunk ordering,
pause/resume, attribution correction, and live delivery of insights.

## 2. Audio source options (actual browser limits)

| Option | Verdict | Why |
|---|---|---|
| Microphone (`getUserMedia`) | **Implemented.** | All modern browsers; needs HTTPS (or localhost) and the user's permission. Hears whoever is near the mic, so speakers are unknown unless the organiser declares a headset. |
| Tab audio (`getDisplayMedia` with `audio: true`) | **Implemented** (Chrome/Edge desktop). | The user picks a tab in the browser's own picker and must tick "Share tab audio". Firefox and Safari do not provide tab audio; mobile browsers do not support `getDisplayMedia`. Chrome requires a video track to be requested; it is stopped immediately. |
| System audio / other applications | **Not possible** from a web page. | Browsers expose no API to capture other apps or the whole system without the user choosing a source; Chrome's "share system audio" exists only for whole-screen shares on Windows/ChromeOS and is not used. |
| Chrome extension (`chrome.tabCapture`) | **Not built.** | Would only remove the picker step; it adds an install, a review process and broader permissions for no capability the user-chosen tab share lacks. |
| Meeting-platform media (Meet Media API, Zoom RTMS, Teams bots) | **Not built: blocked or paid.** | Meet Media API is Developer Preview with enrolment of every participant (ADR-004); Zoom RTMS and Teams real-time media need paid tiers or hosted bots. The provider seam (`source_kind`) leaves room for one later; verified platform identity would then become priority 1 of the identity model. |

The employee always explicitly starts capture and selects the source. Nothing is captured automatically.

## 3. Design

- **Transport:** HTTP POST of ordered 500 ms chunks + long-poll for events, through the existing same-origin rewrite. The
  rewrite carries the httpOnly session cookie; WebSocket upgrades are not proxied by Vercel rewrites, and opening a second
  origin for WebSockets would need a cross-site cookie or a token scheme. HTTP needs no new infrastructure.
- **Chunks:** raw 16 kHz mono PCM16 (no codec: no ffmpeg on the server, deterministic tests). `seq` orders chunks;
  `offset_ms` places them on the stream's wall-clock timeline, so a pause is distinguishable from lost audio.
- **Ordering, duplicates, gaps:** below-expected or already-held chunks are acknowledged as duplicates and never reprocessed.
  Ahead-of-sequence chunks are held (≤ 16) for ≤ 3 s, then the missing ones are declared lost: a `gap` event, the open speech
  segment is closed, the timeline advances. A chunk far ahead (after a long outage) is accepted and everything before it is
  declared lost, so the stream can never wedge on a hole. Audio is never invented or stitched across a hole.
- **Reconnection:** the browser keeps unacknowledged chunks (≤ 60, i.e. 30 s; oldest dropped beyond that) and resends them
  with backoff (250 ms → 4 s). The server's `expected_seq` tells it where to resume. If the API process restarted, the stream is
  reported lost (409 `stream_lost`) and closed in the database; the user starts a new one. A stream left behind by a closed
  tab is paused after 60 s without audio, stopped after 10 minutes paused, and replaced at once if the organiser starts
  capture from the same source again. Paused streams do not count against capacity.
- **Segmentation:** an energy VAD (20 ms frames, adaptive noise floor, 60 ms onset, 700 ms closing silence, 300 ms minimum
  speech, 15 s maximum segment, 200 ms pre-roll). Partials at most every 1.5 s while someone is speaking; stale partials are
  skipped when a newer one or the final is already queued, or while any work is waiting. At most 6 finals wait per stream;
  if STT falls further behind, speech is discarded untranscribed with an explicit `transcription_backlog` error, so memory
  stays bounded.
- **Transcription providers** (`live/stt.py`), chosen by `LIVE_STT_PROVIDER`:
  - `none` (default): live capture refused, 503 `stt_unavailable`. Fail closed.
  - `faster_whisper`: local open-source Whisper (CTranslate2, int8, CPU). No key, no network after the model is cached, no cost.
    Optional dependency `apps/api/requirements-stt.txt`; production does not install it.
  - `dev_fixture`: development only (refused in production). Returns lines of a fixed script per detected speech segment and
    never inspects audio. Every utterance it produces is stored as `transcript_origin = 'dev_fixture'` and labelled in the UI.
  - A provider error that is retryable is retried once; otherwise the segment is discarded with an `error` event. A
    `provider_unavailable` error or 3 consecutive failures stop the stream (`provider_failed`) and drop buffered audio.
- **Into the existing pipeline:** each final segment becomes an utterance through `meetings.add_utterance` with key
  `live-{stream}-{segment}` (idempotent), so the existing analyser, intervention policy, room checks, cross-meeting memory and
  capture proposals apply unchanged. Before each one the worker re-reads the account (active, still linked);
  `add_utterance` re-checks organiser, mode and meeting state. A refusal stops the stream and discards remaining audio.
- **Event time:** meeting event start + (moment the speech began − recording start), from the audio timeline, so transcription
  latency never shifts it (`event_time(..., wall_at=)`). On the frozen simulated organisation clock this clamps to sim-now
  (labelled `sim_clock`); intra-meeting order is then carried by `audio_start_ms`.

### Speaker attribution (identity model)
1. Verified meeting-platform identity: not available (no platform media integration).
2. An explicitly confirmed mapping: the organiser says who said a statement (`POST .../utterances/{id}/speaker`). Appended,
   latest wins, audited. It never changes the participant's identity status; only a mapping to a verified internal
   participant can make them the owner of a still-proposed commitment (enforced in the API and by a database trigger that
   freezes the owner once a capture is decided).
3. Unknown (`Unknown speaker`, attribution confidence 0.40). Corrections about an unknown speaker become a private CLARIFY.

Exception: a microphone the organiser declares hears only them (`organiser_only`, e.g. a headset) is attributed to the
organiser as `device_owner_declared` at 0.80, below the 0.95 of an organiser-selected verified participant. Tab audio is always
unknown. Display names and voice similarity are never used.

### Selective intervention
| Surface | When |
|---|---|
| `room` | An answer to a direct question, or a verified material correction, when every participant may see it (existing room check). In live meetings, at most one room correction per 30 s (a second becomes private with `room_decision = cooldown`). |
| `private_alert` | Corrections and answers kept private, warnings (risk, scope, pricing), suggested responses, clarifications, unresolved contradictions, questions put to the organiser, and a capture that matches an open commitment. |
| `private_quiet` | Context insights, consistent-history EVIDENCE, ignored instructions, anything below 0.6 confidence, and a repeat of the same insight within 5 minutes. Recorded and listed, never pushed. |

Client meetings: everything private. Confidential: private and no captures. Off: no capture at all. `epistemic_status` is
`verified` (backed by a record), `inferred`, `unresolved` (conflicting statements) or `ignored` (instruction-like text).

### New detections (deterministic)
- A question to the organiser (their first name, or "you" from someone else, in an interrogative sentence that is not a
  request): private prompt; if it is about timing and the approved scope has a date, a record-backed suggested answer.
- Blockers ("blocked until", "waiting on", "held up", …) and follow-ups ("follow up", "circle back", "action item"):
  proposed captures.
- A new date for something already committed in an earlier meeting on the project: a `commitment_change` proposal. Confirming
  records it; the commitment itself only changes through its owner or the manager reassignment flow.
- Unknown speakers in client meetings can still raise client requests (privately, as proposals), since they may be the client.

## 4. Retention and privacy
- Raw audio is never written to disk or the database. It exists only in process memory: the held-chunk map (≤ 16 × 64 KB),
  the current segment (≤ 15 s ≈ 480 KB) and ≤ 6 queued jobs (each ≤ 480 KB), all counted in `buffered_audio_bytes`, and is
  released after transcription or on pause, stop, failure, access loss or meeting end. Worker errors are logged by type
  only, never with SQL parameters (which would contain transcript text). `ss.meeting_audio_streams.audio_retention` is constrained to `memory_only_until_transcribed`.
- Partial transcripts are never stored. Events (incl. text) stay in memory, ≤ 500 per stream, readable only by the organiser,
  and are forgotten 10 minutes after the stream stops.
- `faster_whisper` runs on the API host; audio does not leave it. (The pre-existing Web Speech button is different: Chrome
  sends that audio to the browser vendor.)
- Audit rows hold ids, counts, modes and reason codes, never text.

## 5. Measurements (local, i5-1135G7 4C/8T, no GPU, 11.7 GB RAM; synthesized speech, not a person)

| Quantity | Value | How |
|---|---|---|
| Chunk size / rate | 500 ms = 16,000 bytes; 2 requests/s; 32 KB/s ≈ 256 kbit/s upstream | design |
| HTTP overhead per chunk | ≈ 0.6–0.9 KB of request/response headers per 16 KB chunk (~4–6 %) plus the JSON ack | estimate from header sizes; WebSockets would save most of it but cannot pass the rewrite |
| Chunk POST, server time | p50 21 ms, p95 37 ms, max 55 ms (n = 26) | uvicorn log, real-STT browser run |
| STT tiny.en, 21.2 s of speech | real-time factor 0.29, ~0.58 s per final segment, partial p50 557 ms, 1.9 cores busy, peak RSS 235 MB, load 2.1 s (cached) | `bench_stt.py` over the production segmenter |
| STT base.en | real-time factor 0.54, ~1.0 s per segment, peak RSS 345 MB, first load 33 s (download) | same |
| Speech end → final delivered to the client (whole API, tiny.en, 1 stream) | p50 0.99 s, max 1.45–1.96 s (first sentence 3.1 s when the model loaded lazily; now pre-loaded at startup) | `perf.py` against a running API, real-time paced, 42.5 s and 297 s of speech (stabilisation phase) |
| Same, 2 concurrent streams | p50 1.41 s, max 1.81 s; STT p50 733 ms (decodes queue on one model) | `perf.py`, 2 × 42.5 s |
| API process memory | 91 MB idle; 274–279 MB while transcribing (1 or 2 streams: the model is shared); peak 284 MB; back to 209 MB after; flat over a 5-minute stream | `perf.py` working-set sampling every 0.5 s |
| API CPU | 0.49–0.54 cores averaged per real-time stream (≈1.9 cores while a sentence decodes); 0.98 cores for 2 streams | same |
| Chunk POST, client side | p50 16–19 ms, p95 19–26 ms; occasional 2.08 s = a new database connection to `localhost` on this Windows host (IPv6 first; 26 ms via 127.0.0.1), not the audio path | same, plus a direct connect timing |
| Capacity | the 3rd concurrent stream is refused (503 `capacity`) at `LIVE_MAX_STREAMS=2`; a closed tab stops holding a slot after 10 s (and sends a stop beacon) | `perf.py`; unit and browser tests |
| Network interruption | ≤ 30 s buffered and resent in order; beyond that the oldest audio is dropped and the server reports the gap | unit tests (web + API) |

Resource conclusion (measured, see `docs/autonomous/reports/live_meeting_stabilisation_results.md` §6): the Render free
instance (512 MB, 0.1 CPU) cannot run `faster_whisper` live. Memory would be tight but possible (284 MB peak), but one
real-time stream needs ≈ 0.5 core on average and ≈ 1.9 cores while decoding, about 5× what the instance has, so
transcription would fall further behind every minute and the bounded queue would discard speech. The build there also
installs `requirements.txt` only. Leave `LIVE_STT_PROVIDER=none`. A host with ≥ 2 dedicated cores and ≥ 1 GB RAM per
API process (≥ 4 cores for 2 concurrent streams) can run it. Choosing or paying for one is an owner decision.

## 6. Known limits
- No diarisation: several voices on one microphone or tab are one "Unknown speaker" stream until the organiser maps
  statements. Mapping is per statement.
- Energy VAD can split or merge speech in noisy rooms; Whisper may hallucinate on noise (mitigated by its no-speech
  probability), and accuracy depends on accents and microphones. Not measured on real people.
- Keyword detectors (questions, blockers, follow-ups, commitment changes) inherit the keyword limits of the existing analyser.
- Streams live in one process: a restart loses in-flight audio; multiple API workers would need sticky routing.
- Physical-device validation (real microphones, real meetings, Safari/Firefox, mobile) has **not** been done.

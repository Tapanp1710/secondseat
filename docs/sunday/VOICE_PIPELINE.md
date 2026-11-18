# Kaira voice pipeline

> Sunday was renamed Kaira on 2026-11-18 ("Kaira — Your AI Business Companion"). Only the product name changed: code identifiers such as `apps/sunday`, `/api/sunday`, `SUNDAY_*` and `docs/sunday/` keep their names (docs/sunday/KAIRA_RENAME.md).

How speech becomes a sale, what each step guarantees, and what has (and has not) been verified. Sarvam was never called live
(no key): every Sarvam behaviour below is tested against a mocked HTTP transport only. Details of the Sarvam API: SARVAM.md.

## Flow
```
browser mic -> VAD-gated 500 ms PCM16 chunks
  POST /api/sunday/b/{biz}/conversations/{cid}/live/{sid}/chunks?seq=&offset_ms=      (or POST .../upload, a WAV <= 5 min / 25 MB)
    -> LiveManager (ordered chunks) -> Segmenter (energy VAD: 700 ms silence closes a segment, max 15 s)
    -> provider.transcribe(segment)  [none | faster_whisper | dev_fixture | sarvam REST]   wrapped per stream by sunday.live._Metered
         empty / < 0.25 s / silent audio is never sent to a billed provider; > 30 s is refused (Sarvam REST limit)
    -> sunday.live._persist: speaker role (speaker.py mfcc-vq-v2: match -> shopkeeper, clear no_match -> customer, else unknown)
         -> conversations.add_utterance (transcript_origin: sarvam | live_stt | dev_fixture | upload)
         -> sd.utterance_stt (language, probability, chunk timestamps; remote providers only)
         -> negotiation.analyse() over the whole conversation (customer AND shopkeeper turns)
         -> AGREED -> pending decision (never a sale); at the end of a conversation a quoted but unaccepted price ->
            a "Not agreed" pending decision; a revised price -> the same decision reopened (NEGOTIATION_EVAL.md)
  POST /api/sunday/b/{biz}/decisions/{did}/confirm  (explicit human confirmation, idempotency key, expected version)
    -> order + stock movement + revenue, exactly once
```
Meetings (WovenWhale, kind `meeting`) use the same live/upload path; speakers are `participant` / "Unknown speaker". With
`SARVAM_BATCH_DIARIZATION=true` a meeting UPLOAD goes to Sarvam's batch job instead and comes back as "Speaker 1", "Speaker 2"...
(never names, never roles). Meetings never create sales.

## Guarantees
* No silent simulation: no provider / no key -> 503 `stt_unavailable`; a provider failure is an `error` event (stream stops after
  `provider_unavailable` or repeated failures) or a 503 `stt_failed` on upload. Nothing switches to another transcriber.
* Agreement is not completion: only `POST /decisions/{id}/confirm` writes an order, moves stock and adds revenue; a replay with the
  same key returns the same order; a second key gets 409.
* An unknown speaker never makes anything executable on its own (confidence capped at 0.5, "speaker of the decisive turn is uncertain").
* No audio is stored. `sd.provider_usage` and `sd.utterance_stt` (migration 0028) are insert-only and hold no audio, no key.

## Routes added
| Route | Who | Returns |
|---|---|---|
| `GET /api/sunday/live/provider/health` | any logged-in user | provider, configured, ready, model, language, last error code and time, counters since start, `streaming: false`, `batch_diarization`, `verified_live: false`. No key, no response bodies. |
| `GET /api/sunday/b/{biz}/live/usage?days=30` | owner of {biz} | per provider/api: requests, audio_seconds, failures (from `sd.provider_usage`). Classified in tests/test_sunday_isolation.py. |
Upload responses for diarized meetings add `diarized: true` and `speakers: ["Speaker 1", ...]`. Live `final` events add `language_probability`.
A silent/empty upload now returns 422 `no_speech` (nothing sent).

## Multilingual negotiation
English, Hindi (romanised + Devanagari), Telugu (romanised + Telugu script) and code-switching. See NEGOTIATION_EVAL.md for the
80 scenario cases and known gaps.

### Aliases for the seed (added to scripts/seed_sunday.py in round 3)
Telugu names are already recognised inside negotiation.py for these products. Devanagari names are NOT built into the
engine and must come from the catalogue. Round 3 (r3c/kirana2) added Devanagari and Telugu-script names for every seeded
Kirana product to `scripts/seed_sunday.py` (`_MORE_ALIASES`, data only); the table below is the original recommendation:

| Product | Devanagari (needed) | Telugu (recommended) |
|---|---|---|
| Potatoes | आलू | bangaladumpa, alugadda, బంగాళాదుంప, ఆలుగడ్డ |
| Onions | प्याज | ullipaya, ulligadda, ఉల్లిపాయ, ఉల్లిగడ్డ |
| Tomatoes | टमाटर | tamata, టమాటా |
| Ginger / Garlic | अदरक / लहसुन | allam, అల్లం / vellulli, వెల్లుల్లి |
| Green chillies | हरी मिर्च, मिर्च | pachimirchi, mirapakaya, పచ్చిమిర్చి |
| Coriander | धनिया | kothimeera, కొత్తిమీర |
| Bananas / Apples | केला, केले / सेब | aratipandu, అరటిపండు / ఆపిల్ |
| Rice (Sona Masoori) | चावल | biyyam, బియ్యం |
| Wheat flour (atta) | आटा | godhuma pindi, గోధుమ పిండి |
| Toor / Moong / Chana dal | अरहर दाल, दाल / मूंग दाल / चना दाल | kandi pappu, pappu / pesara pappu / senaga pappu (+ script) |
| Sunflower oil / Mustard oil / Ghee | तेल / सरसों का तेल / घी | nune, నూనె / ava nune / neyyi, నెయ్యి |
| Sugar / Salt / Turmeric / Red chilli powder | चीनी, शक्कर / नमक / हल्दी / लाल मिर्च | panchadara, chakkera / uppu / pasupu / karam (+ script) |
| Milk / Curd / Paneer | दूध / दही / पनीर | paalu, పాలు / perugu, పెరుగు / పనీర్ |
| Eggs / Tea / Soap | अंडे, अंडा / चाय / साबुन | gudlu, గుడ్లు / tea podi / sabbu, సబ్బు |

## Settings added
`SARVAM_WITH_TIMESTAMPS` (false), `SARVAM_BATCH_DIARIZATION` (false), `SARVAM_BASE_URL` (https://api.sarvam.ai), `SARVAM_NUM_SPEAKERS`
(unset, 1-20), `SARVAM_BATCH_TIMEOUT_S` (300). Existing: `LIVE_STT_PROVIDER`, `SARVAM_*` (SARVAM.md).

## Tests (real runs, 2026-11-16, database ss_final_voice on 127.0.0.1:54400)
* `tests/test_sunday_negotiation.py` + `test_sunday_negotiation_scenarios.py` (184, unchanged) + `test_sunday_multilingual.py` (80): **264 passed**.
* `tests/test_sunday_sarvam.py` (mock HTTP): **34 passed**.
* `tests/test_sunday_voice_pipeline.py` (DB, mock Sarvam): **6 passed**: live chunks Telugu-English -> pending decision -> confirmed
  once (stock -1 kg, revenue +Rs 55, replay same key, second key 409); WAV upload Hindi -> confirmed once; silent upload 422 with 0
  requests; Sarvam HTTP 500 -> 503, nothing added, usage row `failed`; diarized meeting upload -> "Speaker 1/2"; health/usage routes.
* `tests/test_api_security.py` + `tests/test_sunday_isolation.py`: **409 passed** (new tables are RLS-enabled and closed to client roles;
  `/live/usage` classified owner-only).
* Full backend suite: `DATABASE_URL=postgresql://ss_api:...@127.0.0.1:54400/ss_final_voice TEST_OWNER_URL=postgresql://postgres:...@127.0.0.1:54400/ss_final_voice python -m pytest apps/api/tests -q`
  -> **1216 passed, 46 skipped, 0 failed** (10 min 44 s). Without `TEST_OWNER_URL`, three tests in test_api_security.py try their
  default `localhost:54330` database and fail to connect; that is environment, not code.
* `scripts/check_migrations.py`: OK (24 migrations).

## Speaker identification
Unchanged (mfcc-vq-v2, thresholds unchanged; docs/sunday/SPEAKER_EVAL.md still describes the current code). The end-to-end voice
test replaces `role_for` with a scripted role sequence so it tests transcription -> negotiation -> decision -> sale; speaker
verification is evaluated separately and is demo-grade, not authentication.

## Round 3: audio and capture lifecycle (2026-11-17)
Tests: `apps/api/tests/test_sunday_r3_audio.py` (backend), `apps/sunday/tests/audio_resample.test.ts` and
`apps/sunday/tests/audio_lifecycle.test.ts` (browser logic with stubbed browser APIs). Synthetic signals only.

### Resampling (D-15, fixed)
Browser: the microphone runs at the device rate (usually 44.1 or 48 kHz) and is resampled to 16 kHz by
`StreamResampler`, a stateful Kaiser-windowed-sinc polyphase filter. It replaces a per-block box average that (a) passed a
10 kHz tone at about -6 dB, so it folded into the speech band, and (b) resampled each 2048-sample block on its own,
dropping a fraction of a sample per block (the live timeline drifted about 1 ms per second). Uploads: the server resamples
with the same design (`secondseat.live.audio.resample`). Numbers are in SARVAM.md, "Round 3".

### Lifecycle (`LiveCaptureSession` in lib/audio.ts; `useLiveCapture` only binds it to React)
| Situation | Behaviour |
|---|---|
| Permission denied / no device / device busy | Clear message; the server stream that was opened is stopped; no timer or microphone left. |
| Permission revoked or device unplugged mid-capture | The track's `ended` event stops capture: the speech already captured (including the partial last chunk) is sent, the server stream is stopped, the page says "Microphone access was lost". Before, the page kept showing "listening" while nothing was heard. |
| Stop pressed, or page left, while the permission prompt is open | The microphone granted afterwards is closed at once; the server stream is stopped. Before, it stayed open (mic indicator on) after the page had stopped. |
| Page hidden / closed / component unmounted | Microphone tracks stopped, worklet port closed, nodes disconnected, AudioContext closed, poll timer cleared, a `keepalive` stop request sent. No block is processed after teardown. |
| Quiet counter (nobody speaks for over a minute) | The browser sends nothing during silence. The server used to idle-pause the stream after 60 s and answer the next chunk with 409 `stream_paused`, which ended capture. Now an idle pause is resumed by the next chunk, and an idle stream is kept while the page polls; a closed tab still expires (paused after 60 s, stopped after 10 min). An explicit pause still refuses audio. |
| Network interruption | Chunks are retried in order with backoff (0.25 s doubling to 4 s); "reconnecting" is shown; nothing is reordered or duplicated (the server also drops duplicates by sequence number). |
| Long outage | The client backlog is capped at 60 chunks (30 s); older chunks are dropped and counted, the server records the hole as a gap. At stop, chunks still unsent after 8 s are counted too, and the page says how many seconds of speech were not transcribed. |
| Memory bounds | Browser: VAD pre-roll ring 1.5 s, resampler history ~0.4 s, backlog 30 s. Server: <= 16 held out-of-order chunks (2 s each max), current segment <= 15 s, <= 6 queued finals per stream. |

### What is lost when transcription fails, and what is never fabricated
* Live: a segment whose transcription fails (after the bounded retries) is discarded; the stream gets an `error` event
  ("that audio was discarded") and no utterance is written for it. Its audio is gone (it was only in memory). After
  `provider_unavailable` or 3 consecutive failures, capture stops and all buffered audio is dropped. Segments discarded
  because transcription fell behind (more than 6 queued) are reported as `transcription_backlog`.
* Upload: the first failing segment ends the upload with 503 `stt_failed`; utterances already added stay (each has an
  idempotency key, so re-uploading the same file adds only the missing ones); nothing is added for the failed segment
  or anything after it.
* A provider reply with no text is "no speech"; a malformed reply is an error. No transcript, speaker, language or time
  is ever invented, and nothing switches silently to another transcriber.
* Uploaded meetings without verified speaker separation are "Unknown speaker" (role `participant`); with Sarvam batch
  diarization they are "Speaker 1/2/..." and never names.

### Raw audio is never persisted
Checked: no migration declares a `bytea`/blob column (`ss.meeting_audio_streams.audio_retention` is constrained to
`memory_only_until_transcribed`); the audio code (`live/*.py`, `sunday/live.py`, `sunday/speaker.py`) opens no files
(WAV encoding uses in-memory buffers); speaker enrolment stores derived features only. A test enforces both.

### Kaira never speaks to customers: one violation found, fixed in round 3
The backend has no text-to-speech. The audio workstream found that `apps/sunday/app/b/[biz]/counter/page.tsx`,
`askPending()`, read the oldest pending decision aloud with the browser's `speechSynthesis` ("Ask me about the oldest
one"); at a Kirana counter the customer would hear it, and the live microphone could pick it up as speech. **Fixed** by the
round-3 frontend merge (r3b/frontend): the question is shown as text only and no app, component or lib file uses speech
synthesis. Guarded by `apps/sunday/tests/neverSpeaks.test.ts` (no `speechSynthesis` / `SpeechSynthesisUtterance` anywhere
in `app`, `components`, `lib`; no speaking path on the counter page) and e2e test 4b in `apps/sunday/e2e/sunday.spec.ts`
("the oldest waiting sale is shown as text when the shopkeeper chooses; Kaira never speaks").

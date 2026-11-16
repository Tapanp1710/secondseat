# Sunday voice pipeline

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
         -> AGREED -> pending decision (never a sale)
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

### Aliases the seed should add (scripts/seed_sunday.py is not edited by this change)
Telugu names are already recognised inside negotiation.py for these products; adding them to the catalogue too would make search and
other features see them. Devanagari names are NOT built in and must come from the catalogue:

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

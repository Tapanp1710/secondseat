# Sarvam speech-to-text integration

> Sunday was renamed Kaira on 2026-11-18 ("Kaira — Your AI Business Companion"). Only the product name changed: code identifiers such as `apps/sunday`, `/api/sunday`, `SUNDAY_*` and `docs/sunday/` keep their names (docs/sunday/KAIRA_RENAME.md).

Status: checked against Sarvam's published docs and the official `sarvamai` Python SDK source on 2026-11-16. **Never run against the live service**: no API key was available. Every HTTP behaviour is tested only with `httpx.MockTransport`. Nothing here says anything about recognition quality, latency or cost.

## Sources used (exact URLs)
- REST transcribe reference: https://docs.sarvam.ai/api-reference-docs/speech-to-text/transcribe (also served at https://docs.sarvam.ai/api-reference/speech-to-text/transcribe)
- STT overview (REST / batch / realtime / legacy streaming): https://docs.sarvam.ai/api/api-guides-tutorials/speech-to-text/overview.md
- Batch API guide (jobs, diarization): https://docs.sarvam.ai/api/api-guides-tutorials/speech-to-text/batch-api.md
- Realtime streaming guide (WebSocket): https://docs.sarvam.ai/api/api-guides-tutorials/speech-to-text/realtime-streaming.md
- API reference index: https://docs.sarvam.ai/api-reference/introduction and https://docs.sarvam.ai/llms.txt
- Earlier (previous revision): Saaras model page https://docs.sarvam.ai/api-reference-docs/getting-started/models/saaras, language-code guide https://docs.sarvam.ai/api-reference-docs/api-guides-tutorials/speech-to-text/how-to/specify-language-codes.md
- SDK source: PyPI `sarvamai` 0.1.46 wheel (`sarvamai/speech_to_text_job/raw_client.py`, `job.py`, `types/*.py`, `environment.py`), downloaded and read only. It is NOT a dependency of this repo.

## What the docs say

### REST `POST https://api.sarvam.ai/speech-to-text` (multipart/form-data, header `api-subscription-key`)
| Item | Documented |
|---|---|
| Fields | `file` (required); `model` = `saaras:v4` (default) or `saaras:v3`; `mode` (reference: saaras:v3 only: transcribe, translate, verbatim, translit, codemix); `language_code`; `with_timestamps` (bool, "chunk-level timestamps"); `input_audio_codec` (needed for raw PCM); `keyterms` (saaras:v4 only, up to 50) |
| Languages | `unknown` = auto-detect, `te-IN`, `en-IN`, `hi-IN` and 20 more |
| Response | `request_id`, `transcript`, `language_code` (BCP-47, nullable), `language_probability` (0-1, only when language is `unknown`/omitted), `timestamps` = `{words: [chunk text], start_time_seconds: [...], end_time_seconds: [...]}` only when `with_timestamps`. The docs say the "words" are sentence/phrase chunks, NOT words. No transcript confidence. |
| Limits | "quick responses under 30 seconds"; longer audio -> Batch API |
| Diarization | "Speaker diarization is not supported on the REST API; use the Batch API." |
| Errors | 400, 403, 422, 429, 500, 503; `error.code` in invalid_request_error, internal_server_error, unprocessable_entity_error, insufficient_quota_error, invalid_api_key_error, authentication_error, not_found_error, rate_limit_exceeded_error, model_call_error, gateway_timeout_error, billing_service_unavailable_error |

Discrepancy: the overview lists all five modes for `saaras:v4` on `/speech-to-text`; the API reference says `mode` applies only to `saaras:v3`. We follow the reference (mode sent only with v3). Code-mixed speech: Saaras is described as handling code-mixed/regional speech; Telugu-English is not called out by name. `codemix` mode is a v3 option.

`/speech-to-text-translate` is legacy (`saaras:v2.5`), per the API index and overview. Not used.

### Batch jobs (diarization) — base `https://api.sarvam.ai`
Docs: `POST /speech-to-text/job/v1` (create, body `{"job_parameters": {...}}`), `GET /speech-to-text/job/v1/{job_id}/status`, `POST /speech-to-text/job/v1/download-files` (`{job_id, files}`). Upload and start are shown only as SDK calls (`job.upload_files`, `job.start`); the SDK source gives them as `POST /speech-to-text/job/v1/upload-files` (`{job_id, files}` -> `upload_urls[name].file_url`), a `PUT` of the file to that URL with header `x-ms-blob-type: BlockBlob`, and `POST /speech-to-text/job/v1/{job_id}/start`.
Job parameters: `model`, `mode`, `language_code`, `with_timestamps`, `with_diarization`, `num_speakers` (up to 20), `input_audio_codec`, `keyterms`. Job states: Accepted, Pending, Running, Completed, Failed. Output file JSON: `transcript`, `timestamps`, `language_code`, `request_id`, and with diarization `diarized_transcript.entries[] = {transcript, start_time_seconds, end_time_seconds, speaker_id}` (`speaker_id` a string such as "0"). Files up to 2 h, 20 per job. Webhooks exist (`X-SARVAM-JOB-CALLBACK-TOKEN`); not used.

### Realtime streaming (WebSocket)
`wss://api.sarvam.ai/speech-to-text-realtime/ws` with query `language_code` (or `auto`), `model` (`saaras:v3-realtime` default, or `saaras:v4`), `stream_type` (fast / balanced / simulated), `endpointing` (vad / manual), `encoding` (linear16 ...), `sample_rate` (8000 / 16000), VAD `threshold`, `silence_duration_ms` (500), `min_speech_duration_ms`, `return_timestamps`. Client sends `{"event": "audio_input", "audio": "<base64>"}`, plus `flush`, `end`, `ping`, `config.update`. Server sends `session.begin`, `vad.speech_start` / `vad.speech_end`, `transcript.partial` / `transcript.final` (distinguished by event name; with `auto`, a `language` field and on finals `language_confidence`), `session.end` (`audio_duration_s` billed), `error` (`code`, `is_fatal`, `message`). Close 1008 = inactivity. Full server payload JSON is not shown on the page. No diarization is mentioned for streaming. A "legacy" `saaras:v3` WebSocket streaming API also exists.

## What is implemented (apps/api/secondseat/live/stt.py, apps/api/secondseat/sunday/live.py)
| Feature | Status |
|---|---|
| REST per final segment (`SarvamProvider`) | Implemented (unchanged contract): 16 kHz mono PCM16 WAV, only final segments sent, partials return empty, >30 s refused (`audio_too_long`), never truncated. |
| Telugu / English / Hindi / auto / code-mix | `SARVAM_LANGUAGE` = `unknown` (default, auto-detect) or `te-IN` / `en-IN` / `hi-IN`; `SARVAM_MODE=codemix` with `SARVAM_STT_MODEL=saaras:v3`. The negotiation extractor reads Latin, Devanagari and Telugu script output (see NEGOTIATION_EVAL.md). |
| Language + timestamps into utterance metadata | `language_code` (validated as `xx-XX`), `language_probability`, and chunk timestamps (with `SARVAM_WITH_TIMESTAMPS=true`, shifted onto the conversation timeline) are stored in `sd.utterance_stt` (migration 0028) and sent in the live `final` event. Malformed values are dropped, never invented. |
| Audio validation before billing | `audio_problem()`: odd byte count rejected; empty, < 0.25 s or silent (RMS below about -50 dBFS) audio is NOT sent; a silent/empty upload is refused with 422 `no_speech` before any request. Uploads also keep the WAV checks (16-bit PCM, mono/stereo, 8-48 kHz, 5 min). |
| Usage tracking | Durable: `sd.provider_usage` (business, conversation, provider, api rest/batch, source live/upload, audio ms, outcome ok/failed, error code). One row per segment request (internal retries of the same segment are one row). `GET /api/sunday/b/{biz}/live/usage` (owner only) sums requests, audio seconds, failures per provider. Why durable: per-business cost needs to survive restarts and multiple API processes; rows are insert-only and contain no audio/text/key. Recording is best effort (a DB error is logged, transcription continues); Sarvam's dashboard remains the billing authority. |
| Provider health | `provider_health(settings)` and `GET /api/sunday/live/provider/health` (logged-in users): provider, configured, ready, model, language, last error CODE and time, process counters (requests, ok, failed, refused, audio_ms), `streaming: false`, `batch_diarization`, `verified_live: false`. Never the key or a response body. |
| Batch diarization for meeting uploads | Implemented behind `SARVAM_BATCH_DIARIZATION=true` (with `LIVE_STT_PROVIDER=sarvam` and a key): a WovenWhale (kind `meeting`) upload goes to a batch job with `with_diarization` (`SARVAM_NUM_SPEAKERS` optional). Entries become utterances labelled "Speaker 1", "Speaker 2"... in order of first appearance, role `participant`, confidence 0.4; the raw `speaker_id` is kept in `sd.utterance_stt`. No names are ever invented. The key is sent only to `api.sarvam.ai`, never to the storage URLs. Poll every 5 s up to `SARVAM_BATCH_TIMEOUT_S` (300) inside the upload request. Counter uploads and realtime audio are never diarized. |
| Realtime WebSocket streaming | NOT implemented, no `SARVAM_STREAMING` setting. See below. |
| Retries (round 3) | Only HTTP 429 / 5xx and connection failures where the request never reached Sarvam (connect error, connect/pool timeout), exponential backoff 0.5 s, 1 s, 2 s (`SARVAM_MAX_RETRIES`, capped at 3); a 429 `Retry-After` is honoured up to 5 s. A read timeout, a dropped connection after sending, or an unreadable / malformed 200 reply is NOT retried (Sarvam may already have processed and billed it): the segment fails and is reported. 4xx is never retried. |
| Failures | No fallback anywhere: no key -> live audio 503 `stt_unavailable`; HTTP/network errors -> stream `error` event / upload 503 `stt_failed`; a failed batch job / missing diarization -> 503 / 502 and nothing is added. |

### Why segment REST and not the realtime WebSocket
1. Our pipeline is HTTP: the browser POSTs 500 ms chunks; the server's own `Segmenter` decides segment boundaries; each segment's PCM is used for shopkeeper-voice verification and its index is the utterance idempotency key (`live-{sid}-{index}`). Sarvam's WebSocket does its own server-side endpointing; two VADs would have to be reconciled so the speaker verifier scores exactly the span Sarvam finalised. That is a redesign of `live/streams.py` (not a provider swap).
2. It needs a persistent outbound WebSocket per stream from the API process (a new dependency: `httpx` has no WebSocket client; `websockets` is not in requirements.txt), keep-alive pings (close 1008), and an async bridge into the thread-based stream workers.
3. The page does not show complete server payloads, and without a key no message could be observed. Shipping an unobserved protocol guess behind a flag would be a false claim.
Path if a key becomes available: keep REST for finals and add the WebSocket only as a partial-transcript source (display only, never persisted).

Latency implied by segment REST (estimate, not measured against Sarvam): a final transcript can only start after the segment closes = 700 ms of trailing silence (`end_silence_ms`) + up to one chunk interval (500 ms) of buffering, then one HTTPS upload + Sarvam processing (unknown; timeout 20 s), plus retry backoff on 429/5xx (0.5 s, 1 s ...). Long speech is force-finalised every 15 s (`max_segment_ms`). No partial transcripts are shown with Sarvam.

## Not verified
- Anything live: recognition accuracy for Telugu-English code-switching, whether `unknown` copes with mid-sentence switches, real latency, rate limits (docs point to the pricing page), whether a bad key returns 401 or 403 (both mapped to `provider_unavailable`).
- Batch: the upload-links/start paths and blob header come from the SDK source, not the docs pages; the status response `job_details[].outputs[].file_name` shape is from the SDK types and the docs' download instructions.
- Whether billing counts failed requests (we record them as `failed`).

## Settings (.env)
`LIVE_STT_PROVIDER=sarvam`, `SARVAM_API_KEY`, `SARVAM_STT_MODEL` (default `saaras:v4`), `SARVAM_STT_URL`, `SARVAM_LANGUAGE` (default `unknown`), `SARVAM_MODE` (empty = omit; only sent with saaras:v3), `SARVAM_TIMEOUT_S` (20), `SARVAM_CONNECT_TIMEOUT_S` (5), `SARVAM_MAX_RETRIES` (1, max 3).
Added in this revision: `SARVAM_WITH_TIMESTAMPS` (false), `SARVAM_BATCH_DIARIZATION` (false), `SARVAM_BASE_URL` (`https://api.sarvam.ai`, batch only), `SARVAM_NUM_SPEAKERS` (unset; 1-20), `SARVAM_BATCH_TIMEOUT_S` (300).

## Tests
`apps/api/tests/test_sunday_sarvam.py` (mock HTTP: request shape, errors, retries, key hygiene, timestamps/language mapping, audio refusal, health, batch flow, diarization mapping) and `apps/api/tests/test_sunday_voice_pipeline.py` (mock Sarvam through the live chunk route and the upload route to a pending decision and a single confirmed sale; diarized meeting upload; silent upload; provider failure). Counts are in docs/sunday/VOICE_PIPELINE.md.

## Re-check against the current documentation (2026-11-16, next execution mission)
Compared `SarvamProvider` with docs.sarvam.ai `speech-to-text/transcribe` as published on 2026-11-16. All match:
`POST https://api.sarvam.ai/speech-to-text`, `multipart/form-data`, header `api-subscription-key`; `model` `saaras:v4`
(default) or `saaras:v3`; `mode` sent only with `saaras:v3`; `language_code` `unknown` or a BCP-47 code (`te-IN`,
`hi-IN`, `en-IN`); `with_timestamps` optional; audio sent as 16 kHz mono 16-bit WAV (the documented best rate); REST is for
audio under 30 s and longer segments are refused, never truncated; response fields `transcript`, `language_code`,
`request_id`, optional `timestamps`, `language_probability`; errors 400/403/422/429/500/503: 401/403 are reported as an
authentication failure, 429 and 5xx are retried with backoff, others fail the segment. The docs now also list a
`keyterms` field (saaras:v4, up to 50 terms) that Kaira does not send; it could later carry catalogue names (not added:
no defect, and unmeasured). Diarisation is batch-only, as implemented.
Observation (Low, D-15): WAV uploads at 44.1/48 kHz were resampled to 16 kHz by linear interpolation without a low-pass
filter, aliasing energy above 8 kHz into the speech band. **Fixed in round 3** (see "Round 3" below); the CER comparison
against an ffmpeg conversion still needs a real recording and a key.

## Live verification procedure (three languages; owner runs it, the key never leaves the machine)
1. Sarvam dashboard → API keys → create a key; set a usage or credit limit first.
2. Record three short clips yourself (5–15 s each, quiet room, phone or laptop), one each in Telugu, Hindi, English,
   e.g. a price negotiation line such as "ఒక కిలో ఉల్లిపాయలు ఎంత?" / "एक किलो प्याज़ कितने का है?" / "How much is one kilo
   of onions?". Only your own voice, or people who agreed to it.
3. Convert to 16-bit WAV: `ffmpeg -i te.m4a -ac 1 -ar 16000 -sample_fmt s16 te.wav` (same for hi, en). Since round 3 a
   16-bit WAV at any rate from 8 to 48 kHz also works: the probe resamples it with the server's anti-aliased resampler.
4. In PowerShell, set the key for this window only: `$env:SARVAM_API_KEY = Read-Host "Sarvam key"` and paste it at the
   prompt (input to Read-Host is not saved in command history). Never paste the key into chat or into a repository file.
5. `.venv\Scripts\python scripts\sarvam_probe.py te.wav hi.wav en.wav --json sarvam_live.json`
   (add `--language te-IN` to force a language; default is detection).
6. Pass: the run prints `LIVE SARVAM OK`; each clip has a non-empty transcript, the detected language matches, and the
   invalid-key request is rejected. Keep `sarvam_live.json` (contains transcripts and latency, never the key) as the
   evidence, then remove the variable: `Remove-Item Env:SARVAM_API_KEY`.
7. Only after this passes may any document say "Sarvam verified live".

## Round 3 (2026-11-17): mocked hardening, D-15 resampling
Still never run live (no key). Everything below is tested with `httpx.MockTransport` in
`apps/api/tests/test_sunday_r3_audio.py` and `test_sunday_sarvam.py`.
* Request construction verified field by field: `POST https://api.sarvam.ai/speech-to-text`, multipart with exactly `file`
  (`segment.wav`, `audio/wav`, a 16 kHz mono 16-bit WAV whose frames are the segment PCM byte for byte), `model`,
  `language_code` and, only when enabled, `with_timestamps`; `mode` only with `saaras:v3`; key only in the
  `api-subscription-key` header.
* Retry policy narrowed (table above). Previously read timeouts and non-JSON 200 replies were retried, which could send
  (and bill) the same audio twice.
* A 200 reply whose `transcript` is not a string (number, list, object) is now a `transcription_failed` error; before it
  raised `AttributeError` (HTTP 500 on upload, `internal_error` on live). A missing/null transcript is "no speech":
  nothing is invented.
* The provider's `repr` never shows the key; health, describe, errors and logs were checked not to contain it; the
  frontend source (`apps/sunday/app|components|lib`) contains no `SARVAM_*`, `api-subscription-key` or `api.sarvam.ai`
  and there is no `NEXT_PUBLIC_*SARVAM*`. No `.next` build output exists in the worktree; the same test scans it when present.
* D-15: uploaded WAVs at any rate from 8 to 48 kHz are resampled with a Kaiser-windowed-sinc polyphase filter
  (`secondseat.live.audio.resample`, numpy only; scipy is not installed and was not added): stopband from 8 kHz (or the
  input Nyquist when upsampling), 1 kHz transition, 70 dB design. Measured: tones of 8.5-20 kHz in 48 kHz input are
  75-109 dB down (requirement >= 40 dB); in-band tones 100 Hz-7 kHz within 0.01 dB (requirement 1 dB); output length
  `floor(n * 16000 / rate)` and zero delay (a pulse at 1.25 s lands on sample 20000 +/- 1); 16 kHz input is returned
  bit-exact. Speed: about 0.35-0.45 s per minute of 44.1/48 kHz audio (1.2-1.4 s for a 5-minute upload; 3.6 s for an
  odd rate such as 47 999 Hz). The browser resamples the microphone with the same design (`StreamResampler` in
  `apps/sunday/lib/audio.ts`), so live audio reaches the server already at 16 kHz.

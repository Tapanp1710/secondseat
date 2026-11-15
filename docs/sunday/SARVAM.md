# Sarvam speech-to-text integration

Status: verified against Sarvam's published docs on 2026-11-16. NOT exercised live (no API key was available). All HTTP behaviour is tested only against `httpx.MockTransport`.

## Verified (sources)
- Transcribe reference: https://docs.sarvam.ai/api-reference-docs/speech-to-text/transcribe
- Saaras model page: https://docs.sarvam.ai/api-reference-docs/getting-started/models/saaras
- Language codes guide: https://docs.sarvam.ai/api-reference-docs/api-guides-tutorials/speech-to-text/how-to/specify-language-codes.md

| Item | Documented value |
|---|---|
| Endpoint | `POST https://api.sarvam.ai/speech-to-text`, multipart/form-data |
| Auth | header `api-subscription-key` |
| Fields | `file` (required), `model`, `mode` (saaras:v3 only), `language_code`, `with_timestamps`, `input_audio_codec` (needed for raw PCM), `keyterms` (saaras:v4 only) |
| Models | `saaras:v4` (default, latest), `saaras:v3`. `saaras:v2.5` is deprecated (other endpoint). Older Saarika is legacy ("migrate to Saaras"). |
| Modes (v3) | transcribe (default), translate, verbatim, translit, codemix |
| Languages | `unknown` = auto-detect; `te-IN`, `en-IN`, `hi-IN` and 20 more Indian languages |
| Code-switching | Saaras supports code-mixed audio generally. Telugu-English is not called out by name. |
| Response | `transcript`, `language_code` (nullable), `language_probability` (only with unknown/omitted language), `request_id`, optional `timestamps`. No per-transcript confidence. |
| Formats | WAV, MP3, AAC, AIFF, OGG, OPUS, FLAC, M4A, AMR, WMA, WebM, PCM (PCM must be 16 kHz); 16 kHz recommended; multichannel is merged |
| REST limit | audio up to 30 s ("only accepts audio up to 30 seconds"); longer needs the Batch API (up to 2 h/file) |
| Errors | 400, 403, 422, 429 (quota), 500, 503; body `error.{request_id,message,code}` |
| Streaming | a WebSocket streaming API exists (listed on the Saaras page). NOT implemented here. |

## Not verified
- Rate-limit numbers (docs point to the pricing page's rate-limit section).
- Actual Telugu-English code-mix accuracy; whether `unknown` handles mid-sentence switches well on your audio.
- Whether a 401 or 403 is returned for a bad key (docs list 403 and an `invalid_api_key_error` code; both are mapped the same).
- Live latency, pricing, WebSocket protocol details.

## Behaviour in `SarvamProvider`
- Sends a 16 kHz mono PCM16 WAV (RIFF header, so no `input_audio_codec` needed). Only final segments are sent; partials return empty.
- Audio over 30 s is REFUSED with `audio_too_long` (non-retryable), never truncated or split. Odd byte counts are rejected.
- Retries: `SARVAM_MAX_RETRIES` extra attempts (default 1) on 429/5xx/timeouts/non-JSON, backoff 0.5 s x 2^n. The stream worker retries a retryable error once more, so worst case is (retries+1) x 2 HTTP calls per segment (4 by default).
- 401/403 -> `provider_unavailable` (not retryable). Other 4xx -> `transcription_failed` with status and a whitelisted Sarvam error code only; the body is never echoed.
- `language_code` from the response is kept on the Transcript. No fallback to another provider; no key => provider disabled.
- `describe()`: kind `remote_stt`, origin `sarvam`, plus `remote: true`, `billed: true`. The key is never included.

## Settings (.env)
`LIVE_STT_PROVIDER=sarvam`, `SARVAM_API_KEY`, `SARVAM_STT_MODEL` (default `saaras:v4`), `SARVAM_STT_URL`, `SARVAM_LANGUAGE` (default `unknown`), `SARVAM_MODE` (empty = omit; only sent with saaras:v3), `SARVAM_TIMEOUT_S` (20), `SARVAM_CONNECT_TIMEOUT_S` (5), `SARVAM_MAX_RETRIES` (1, max 3).

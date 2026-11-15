# Owner input needed

Each item has a safe default already in place; nothing is blocked waiting for an answer.

| # | Question | Why it matters | Default in place |
|---|---|---|---|
| 1 | **Sarvam API key** (`SARVAM_API_KEY`) and the exact Saaras model id for your account (`SARVAM_STT_MODEL`, default `saaras:v3`; you mentioned v4). | Hindi and Hinglish counter speech; local Whisper English models do not transcribe Hindi. Each Sarvam request is billed by Sarvam. | Provider implemented but **not verified live**. Without a key it is disabled (fail closed). Transcription runs on local faster-whisper (English) or the labelled development adapter. |
| 2 | Is billed Sarvam usage acceptable during the demo, and with what limit? | Every final speech segment is one request. | Only final segments are sent (no partials). No usage until a key is set. |
| 3 | Where should live transcription run for the demo? | The Render free instance cannot run Whisper live (measured). | Local laptop: run the API locally with `LIVE_STT_PROVIDER=faster_whisper`. |
| 4 | Pushing this branch triggers a Vercel **preview** build of the existing web app (not production). | You asked for pushes; previews are automatic for pushed branches. | Pushing (preview only). Nothing is merged; production is untouched. |
| 5 | Any LLM key (e.g. for richer meeting summaries)? | Interpretation is deterministic today. | No LLM. Rule-based extraction, labelled `rule-based-v1`. |

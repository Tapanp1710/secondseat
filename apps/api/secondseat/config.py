"""Runtime configuration. Every value comes from the environment (see .env.example)."""
from functools import lru_cache
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # KEY= (blank) means unset. hide_input_in_errors: a failed setting never echoes its value (a URL with a password,
    # a short secret) into the startup error, logs or a terminal.
    model_config = SettingsConfigDict(env_file=None, extra="ignore", env_ignore_empty=True, hide_input_in_errors=True)

    environment: str = Field("development", alias="APP_ENV")
    database_url: str = Field(..., alias="DATABASE_URL")          # ss_api role, never the owner
    database_pool_size: int = Field(5, alias="DATABASE_POOL_SIZE")
    jwt_secret: str = Field(..., alias="JWT_SECRET", min_length=32)
    session_hours: int = Field(12, alias="SESSION_HOURS")
    cookie_secure: bool = Field(True, alias="COOKIE_SECURE")
    allowed_origins: str = Field("http://localhost:3000", alias="ALLOWED_ORIGINS")

    # Runtime LLM (provider-independent). Order of preference: xai, gemini, none.
    llm_provider: str = Field("auto", alias="LLM_PROVIDER")
    xai_api_key: str | None = Field(None, alias="XAI_API_KEY")
    xai_model: str = Field("grok-4-fast", alias="XAI_MODEL")
    gemini_api_key: str | None = Field(None, alias="GEMINI_API_KEY")
    gemini_model: str = Field("gemini-3.1-flash-lite", alias="GEMINI_MODEL")
    # Optional local model with an OpenAI-compatible endpoint (e.g. Ollama at http://localhost:11434/v1).
    # No key and no cost; used last in the chain, or first when LLM_PROVIDER=local.
    local_llm_base_url: str | None = Field(None, alias="LOCAL_LLM_BASE_URL")
    local_llm_model: str = Field("llama3.1:8b", alias="LOCAL_LLM_MODEL")
    llm_timeout_s: float = Field(20.0, alias="LLM_TIMEOUT_S")
    llm_max_tool_rounds: int = Field(4, alias="LLM_MAX_TOOL_ROUNDS")
    llm_total_budget_s: float = Field(35.0, alias="LLM_TOTAL_BUDGET_S")  # whole tool loop, then fall back

    # Speech. "browser" means the client uses the Web Speech API fallback.
    stt_provider: str = Field("auto", alias="STT_PROVIDER")
    tts_provider: str = Field("auto", alias="TTS_PROVIDER")

    # Live meeting audio (feat/live-meeting-intelligence). Default "none": live audio is refused, nothing is captured.
    # faster_whisper = local open-source STT (optional requirements-stt.txt); dev_fixture = development only, never production.
    live_stt_provider: str = Field("none", alias="LIVE_STT_PROVIDER")
    live_stt_model: str = Field("tiny.en", alias="LIVE_STT_MODEL")
    live_stt_threads: int = Field(2, alias="LIVE_STT_THREADS", ge=1, le=8)
    live_max_streams: int = Field(2, alias="LIVE_MAX_STREAMS", ge=1, le=8)
    live_chunk_ms: int = Field(500, alias="LIVE_CHUNK_MS", ge=100, le=2000)
    # Sarvam speech-to-text (optional, LIVE_STT_PROVIDER=sarvam). The key is read on the server only and never sent to the
    # browser. Model and URL are configurable: confirm the exact Saaras model id and endpoint for your account.
    sarvam_api_key: str | None = Field(None, alias="SARVAM_API_KEY")
    sarvam_stt_model: str = Field("saaras:v4", alias="SARVAM_STT_MODEL")
    # KAIRA voice agent: spoken replies (Sarvam text-to-speech). Without SARVAM_API_KEY the browser speaks instead.
    sarvam_tts_model: str = Field("bulbul:v3", alias="SARVAM_TTS_MODEL")
    sarvam_tts_speaker: str = Field("kavya", alias="SARVAM_TTS_SPEAKER")
    sarvam_stt_url: str = Field("https://api.sarvam.ai/speech-to-text", alias="SARVAM_STT_URL")
    sarvam_language: str = Field("unknown", alias="SARVAM_LANGUAGE")  # e.g. hi-IN, en-IN, or unknown for detection
    sarvam_mode: str = Field("", alias="SARVAM_MODE")  # transcribe|translate|verbatim|translit|codemix; saaras:v3 only; empty = omit
    sarvam_timeout_s: float = Field(20.0, alias="SARVAM_TIMEOUT_S", gt=0, le=120)
    sarvam_connect_timeout_s: float = Field(5.0, alias="SARVAM_CONNECT_TIMEOUT_S", gt=0, le=60)
    sarvam_max_retries: int = Field(1, alias="SARVAM_MAX_RETRIES", ge=0, le=3)
    live_chunks_per_minute: int = Field(360, alias="LIVE_CHUNKS_PER_MINUTE", ge=60, le=2000)  # own bucket; 500 ms chunks = 120/min

    # Early-warning scheduling. A token enables POST /api/internal/alerts/scan for an external scheduler
    # (e.g. the GitHub Actions cron); the in-process interval only runs while the instance is awake.
    alert_scan_token: str | None = Field(None, alias="ALERT_SCAN_TOKEN", min_length=24)
    alert_scan_interval_s: int = Field(900, alias="ALERT_SCAN_INTERVAL_S")   # 0 disables the in-process loop
    alert_cooldown_days: int = Field(7, alias="ALERT_COOLDOWN_DAYS", ge=0, le=90)

    # Sunday intelligence LLM (optional; docs/sunday/INTELLIGENCE_AND_REASONING.md). Unset/none = deterministic only.
    # Providers: none | local | openai_compatible | xai | gemini | anthropic. Keys stay on the server and are never logged.
    # Empty key for xai/gemini reuses XAI_API_KEY / GEMINI_API_KEY; empty model reuses XAI_MODEL / GEMINI_MODEL / LOCAL_LLM_MODEL.
    sunday_llm_provider: str | None = Field(None, alias="SUNDAY_LLM_PROVIDER")
    sunday_llm_api_key: str | None = Field(None, alias="SUNDAY_LLM_API_KEY")
    sunday_llm_base_url: str | None = Field(None, alias="SUNDAY_LLM_BASE_URL")
    sunday_llm_model: str | None = Field(None, alias="SUNDAY_LLM_MODEL")            # reasoning answers
    sunday_llm_fast_model: str | None = Field(None, alias="SUNDAY_LLM_FAST_MODEL")  # summary / extraction / classification
    sunday_llm_fallback_provider: str | None = Field(None, alias="SUNDAY_LLM_FALLBACK_PROVIDER")
    sunday_llm_fallback_api_key: str | None = Field(None, alias="SUNDAY_LLM_FALLBACK_API_KEY")
    sunday_llm_fallback_base_url: str | None = Field(None, alias="SUNDAY_LLM_FALLBACK_BASE_URL")
    sunday_llm_fallback_model: str | None = Field(None, alias="SUNDAY_LLM_FALLBACK_MODEL")
    sunday_llm_timeout_s: float = Field(15.0, alias="SUNDAY_LLM_TIMEOUT_S", gt=0, le=120)
    sunday_llm_max_tokens: int = Field(600, alias="SUNDAY_LLM_MAX_TOKENS", ge=50, le=4000)
    sunday_llm_max_retries: int = Field(1, alias="SUNDAY_LLM_MAX_RETRIES", ge=0, le=3)
    sunday_ask_per_minute: int = Field(20, alias="SUNDAY_ASK_PER_MINUTE", ge=1, le=600)

    # Sunday operations engine (docs/sunday/OPERATIONS_ENGINE.md): Postgres job queue, scheduler, proactive alerts.
    # inline = worker thread inside the API; external = `python -m secondseat.sunday.worker`; off = only the cron endpoint.
    sunday_worker_mode: str = Field("inline", alias="SUNDAY_WORKER_MODE", pattern=r"^(inline|external|off)$")
    sunday_worker_poll_s: float = Field(5.0, alias="SUNDAY_WORKER_POLL_S", ge=0.2, le=300)
    sunday_worker_batch: int = Field(5, alias="SUNDAY_WORKER_BATCH", ge=1, le=100)
    sunday_job_lock_timeout_min: int = Field(10, alias="SUNDAY_JOB_LOCK_TIMEOUT_MIN", ge=1, le=1440)
    # enables POST /api/sunday/internal/scheduled (header X-Sunday-Cron-Token); unset = the route is 404
    sunday_cron_token: str | None = Field(None, alias="SUNDAY_CRON_TOKEN", min_length=24)
    sunday_scan_interval_min: int = Field(15, alias="SUNDAY_SCAN_INTERVAL_MIN", ge=1, le=1440)
    sunday_memory_sweep_min: int = Field(60, alias="SUNDAY_MEMORY_SWEEP_MIN", ge=5, le=1440)
    sunday_daily_report_hour_ist: int = Field(7, alias="SUNDAY_DAILY_REPORT_HOUR_IST", ge=0, le=23)
    sunday_proposal_ttl_hours: int = Field(72, alias="SUNDAY_PROPOSAL_TTL_HOURS", ge=1, le=720)

    # Sarvam extras (voice pipeline, docs/sunday/SARVAM.md). REST: ask for chunk timestamps. Batch (uploads only):
    # diarized meeting recordings via the async job API; off by default (slower, separate billing).
    sarvam_with_timestamps: bool = Field(False, alias="SARVAM_WITH_TIMESTAMPS")
    sarvam_batch_diarization: bool = Field(False, alias="SARVAM_BATCH_DIARIZATION")
    sarvam_base_url: str = Field("https://api.sarvam.ai", alias="SARVAM_BASE_URL", pattern=r"^https://")
    sarvam_num_speakers: int | None = Field(None, alias="SARVAM_NUM_SPEAKERS", ge=1, le=20)
    sarvam_batch_timeout_s: float = Field(300.0, alias="SARVAM_BATCH_TIMEOUT_S", gt=0, le=1800)

    # Sunday security (docs/sunday/FINAL_SECURITY_REVIEW.md). Per-business share of LIVE_MAX_STREAMS, so one business cannot
    # take every live-transcription slot. Transcript retention: unset = keep transcripts; N = a scheduled job replaces the
    # text of utterances older than N days in ended conversations with "[redacted after N days]" (amounts, decisions,
    # orders and the stock ledger are kept).
    sunday_live_max_streams_per_business: int = Field(2, alias="SUNDAY_LIVE_MAX_STREAMS_PER_BUSINESS", ge=1, le=8)
    sunday_transcript_retention_days: int | None = Field(None, alias="SUNDAY_TRANSCRIPT_RETENTION_DAYS", ge=1, le=36500)
    sunday_analytics_per_minute: int = Field(60, alias="SUNDAY_ANALYTICS_PER_MINUTE", ge=1, le=600)

    # Request-body cap for ordinary (JSON) routes; the upload/audio routes have their own, larger caps
    # (secondseat/request_safety.py). Bigger bodies get 413 before they are read.
    max_request_bytes: int = Field(1024 * 1024, alias="MAX_REQUEST_BYTES", ge=64 * 1024, le=64 * 1024 * 1024)

    rate_limit_per_minute: int = Field(60, alias="RATE_LIMIT_PER_MINUTE")
    # Sign-in throttling (docs/hackathon/SECURITY_RELEASE_AUDIT.md, round 10 hardening). Per client address: FAILED
    # sign-ins (brute force) and ALL attempts (bcrypt CPU); successful sign-ins never count as failures, so visitors sharing
    # one address are not locked out by each other's successful logins. Per account: failed sign-ins from any address.
    login_rate_limit_per_minute: int = Field(10, alias="LOGIN_RATE_LIMIT_PER_MINUTE")
    login_attempts_per_minute: int = Field(30, alias="LOGIN_ATTEMPTS_PER_MINUTE", ge=1, le=10000)
    login_account_failures_per_minute: int = Field(10, alias="LOGIN_ACCOUNT_FAILURES_PER_MINUTE", ge=1, le=1000)
    # How the client address is found (auth.client_key). 0 (default): X-Forwarded-For is ignored; the TCP peer is the
    # client. N > 0: the N-th X-Forwarded-For entry from the right, i.e. the address seen by the outermost of N trusted
    # proxies that each APPEND (or overwrite) the header. Only count proxies that always do so: the Next.js rewrite proxy
    # does not append (it keeps a client-supplied header), so it never counts. See docs/hackathon/DEPLOYMENT_RUNBOOK.md.
    trusted_proxy_hops: int = Field(0, alias="TRUSTED_PROXY_HOPS", ge=0, le=5)
    # Host header allow-list (comma separated). Set: other Host headers get 400. Unset: not checked (local development);
    # production without it logs a warning at startup.
    allowed_hosts: str | None = Field(None, alias="ALLOWED_HOSTS")

    @property
    def hosts(self) -> list[str]:
        return [h.strip().lower() for h in (self.allowed_hosts or "").split(",") if h.strip()]

    def production_problems(self) -> tuple[list[str], list[str]]:
        """(fatal, warnings) for APP_ENV=production. Fatal problems stop the API from starting; nothing is checked
        outside production, so local Docker and development keep working over plain http."""
        if not self.is_production:
            return [], []
        fatal, warn = [], []
        if not self.cookie_secure:
            fatal.append("COOKIE_SECURE must be true in production (session cookies only over HTTPS)")
        if any(o == "*" or not o.startswith("https://") for o in self.origins):
            fatal.append("ALLOWED_ORIGINS must list only https:// origins in production (no '*' or http://)")
        if not self.hosts:
            warn.append("ALLOWED_HOSTS is not set: the Host header is not validated")
        if self.trusted_proxy_hops == 0:
            warn.append("TRUSTED_PROXY_HOPS=0: behind a proxy every visitor shares one sign-in rate-limit address")
        return fatal, warn

    @property
    def origins(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]

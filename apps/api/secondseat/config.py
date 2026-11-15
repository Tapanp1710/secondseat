"""Runtime configuration. Every value comes from the environment (see .env.example)."""
from functools import lru_cache
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, extra="ignore")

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
    sarvam_stt_model: str = Field("saaras:v4", alias="SARVAM_STT_MODEL")  # saaras:v4 (default) or saaras:v3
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

    rate_limit_per_minute: int = Field(60, alias="RATE_LIMIT_PER_MINUTE")
    login_rate_limit_per_minute: int = Field(10, alias="LOGIN_RATE_LIMIT_PER_MINUTE")

    @property
    def origins(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]

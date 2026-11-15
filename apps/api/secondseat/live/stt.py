"""Transcription providers. One interface, chosen by LIVE_STT_PROVIDER:

  none            (default) live audio is refused (503 stt_unavailable): fail closed, nothing is captured.
  faster_whisper  local, open-source (MIT) CTranslate2 Whisper on the API host's CPU. No network after the model is cached,
                  no cost. Optional dependency: requirements-stt.txt. Model: LIVE_STT_MODEL (default tiny.en).
  dev_fixture     DEVELOPMENT ONLY, refused when APP_ENV=production. Does NOT recognise speech: it returns lines of a
                  fixed script for each detected speech segment, so the rest of the pipeline can be exercised
                  deterministically. Every utterance it produces is stored with transcript_origin='dev_fixture' and shown as
                  "Development transcript - not recognised from audio".

No paid or hosted speech service is implemented, and none may be added without the owner's cost approval.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .audio import SAMPLE_RATE, pcm16_to_float


class TranscriptionError(Exception):
    """The provider could not transcribe a segment. `retryable` errors are retried once; others fail the segment."""

    def __init__(self, code: str, message: str, retryable: bool = False):
        super().__init__(message)
        self.code, self.retryable = code, retryable


@dataclass
class Transcript:
    text: str
    language: str | None
    confidence: float | None           # 0..1 when the provider gives one; None otherwise (never invented)
    latency_ms: int = 0
    words: list[dict] = field(default_factory=list)


class TranscriptionProvider:
    name = "base"
    kind = "local_stt"                 # local_stt | development
    origin = "live_stt"                # transcript_origin stored on utterances

    def ready(self) -> tuple[bool, str]:
        return True, ""

    def transcribe(self, pcm: bytes, language: str | None, final: bool) -> Transcript:  # pragma: no cover - interface
        raise NotImplementedError

    def describe(self) -> dict:
        ok, why = self.ready()
        return {"provider": self.name, "kind": self.kind, "origin": self.origin, "ready": ok, "detail": why}


class DevFixtureProvider(TranscriptionProvider):
    """Deterministic development adapter. Segment N of a stream gets script line N (cycling); a partial gets a prefix of
    that line proportional to how much of a typical line's duration has been heard. It never inspects audio content."""
    name = "dev_fixture"
    kind = "development"
    origin = "dev_fixture"
    DEFAULT_SCRIPT = Path(__file__).with_name("fixtures") / "dev_script.txt"

    def __init__(self, script: list[str] | None = None):
        if script is None:
            script = [l.strip() for l in self.DEFAULT_SCRIPT.read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")]
        if not script:
            raise ValueError("empty development script")
        self.script = script
        self._counters: dict[str, int] = {}
        self._lock = threading.Lock()

    def line_for(self, stream_key: str, segment_index: int) -> str:
        return self.script[segment_index % len(self.script)]

    def transcribe(self, pcm: bytes, language: str | None, final: bool, stream_key: str = "", segment_index: int = 0) -> Transcript:
        line = self.line_for(stream_key, segment_index)
        if not final:
            heard_ms = len(pcm) // 2 * 1000 // SAMPLE_RATE
            words = line.split()
            n = max(1, min(len(words) - 1, round(len(words) * heard_ms / 3000)))
            line = " ".join(words[:n])
        return Transcript(text=line, language=language or "en", confidence=None)


class FasterWhisperProvider(TranscriptionProvider):
    """Local Whisper via faster-whisper (CTranslate2, int8 on CPU). The model is loaded lazily once per process.
    Partials use greedy decoding (beam 1) for speed; finals use beam 5. Audio is passed as an in-memory array; nothing is
    written to disk."""
    name = "faster_whisper"
    kind = "local_stt"
    origin = "live_stt"

    def __init__(self, model: str = "tiny.en", compute_type: str = "int8", cpu_threads: int = 2):
        self.model_name, self.compute_type, self.cpu_threads = model, compute_type, cpu_threads
        self._model = None
        self._error: str | None = None
        self._lock = threading.Lock()      # CTranslate2 models are thread-safe, but one decode at a time bounds CPU

    def ready(self) -> tuple[bool, str]:
        try:
            import faster_whisper  # noqa: F401
        except ImportError:
            return False, "faster-whisper is not installed on the API host (pip install -r requirements-stt.txt)"
        if self._error:
            return False, self._error
        return True, f"model {self.model_name} ({'loaded' if self._model else 'loads on first use'})"

    def _load(self):
        if self._model is None:
            from faster_whisper import WhisperModel
            try:
                self._model = WhisperModel(self.model_name, device="cpu", compute_type=self.compute_type, cpu_threads=self.cpu_threads)
            except Exception as e:  # missing model files and no network, corrupt cache, out of memory …
                self._error = f"model could not be loaded: {type(e).__name__}"
                raise TranscriptionError("provider_unavailable", self._error)
        return self._model

    def warm(self) -> None:
        with self._lock:
            self._load()

    def transcribe(self, pcm: bytes, language: str | None, final: bool, **_: object) -> Transcript:
        t0 = time.perf_counter()
        audio = pcm16_to_float(pcm)
        if audio.size < SAMPLE_RATE // 10:
            return Transcript("", language, None)
        with self._lock:
            model = self._load()
            try:
                segs, info = model.transcribe(audio, language=(language or "en")[:2], beam_size=5 if final else 1,
                                              vad_filter=False, condition_on_previous_text=False, without_timestamps=True,
                                              temperature=0.0)
                segs = list(segs)
            except TranscriptionError:
                raise
            except Exception as e:
                raise TranscriptionError("transcription_failed", f"{type(e).__name__}", retryable=True)
        text = " ".join(s.text.strip() for s in segs).strip()
        # Whisper gives avg_logprob per segment; exp() is a per-token probability proxy, reported as such (not calibrated).
        conf = None
        if segs:
            lp = float(np.mean([s.avg_logprob for s in segs]))
            nospeech = float(np.mean([s.no_speech_prob for s in segs]))
            conf = round(max(0.0, min(1.0, float(np.exp(lp)) * (1.0 - nospeech))), 2)
            if nospeech > 0.8 and conf < 0.3:
                text = ""  # the model itself thinks there was no speech: don't emit hallucinated filler
        return Transcript(text=text, language=getattr(info, "language", None) or language,
                          confidence=conf, latency_ms=int((time.perf_counter() - t0) * 1000))


class SarvamProvider(TranscriptionProvider):
    """Sarvam AI speech-to-text over HTTPS (Indian languages and Hinglish). Only built when LIVE_STT_PROVIDER=sarvam and
    SARVAM_API_KEY is set; the key stays on the server. Each final segment is sent as a 16 kHz mono WAV. Partials are not
    sent (fewer billable calls). NOT VERIFIED LIVE in this repository: no key was available; the request format follows
    Sarvam's documented speech-to-text API (multipart `file`, `model`, `language_code`; header `api-subscription-key`;
    JSON `transcript`). Confirm the model id (e.g. a Saaras version) for your account before relying on it."""
    name = "sarvam"
    kind = "remote_stt"
    origin = "sarvam"

    def __init__(self, api_key: str, model: str, url: str, language: str, client=None):
        self._key, self.model, self.url, self.language = api_key, model, url, language
        self._client = client

    def ready(self) -> tuple[bool, str]:
        return (True, f"model {self.model}") if self._key else (False, "SARVAM_API_KEY is not set")

    def describe(self) -> dict:
        d = super().describe()
        d["detail"] = f"Sarvam {self.model} (remote; billed by Sarvam per request)" if self._key else d["detail"]
        return d

    def transcribe(self, pcm: bytes, language: str | None, final: bool, **_: object) -> Transcript:
        if not final:
            return Transcript("", language, None)
        import io
        import wave
        import httpx
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(SAMPLE_RATE); w.writeframes(pcm)
        t0 = time.perf_counter()
        if self._client is None:
            self._client = httpx.Client(timeout=20)  # one pooled client per provider instance
        try:
            client = self._client
            r = client.post(self.url, headers={"api-subscription-key": self._key},
                            files={"file": ("segment.wav", buf.getvalue(), "audio/wav")},
                            data={"model": self.model, "language_code": self.language})
        except httpx.HTTPError as e:
            raise TranscriptionError("transcription_failed", type(e).__name__, retryable=True)
        if r.status_code in (401, 403):
            raise TranscriptionError("provider_unavailable", "Sarvam rejected the API key")
        if r.status_code == 429 or r.status_code >= 500:
            raise TranscriptionError("transcription_failed", f"Sarvam HTTP {r.status_code}", retryable=True)
        if r.status_code != 200:
            raise TranscriptionError("transcription_failed", f"Sarvam HTTP {r.status_code}")
        try:
            j = r.json()
        except ValueError:
            raise TranscriptionError("transcription_failed", "Sarvam returned a non-JSON reply", retryable=True)
        return Transcript(text=(j.get("transcript") or "").strip(), language=j.get("language_code") or language, confidence=None,
                          latency_ms=int((time.perf_counter() - t0) * 1000))


_providers: dict[str, TranscriptionProvider] = {}
_plock = threading.Lock()


def get_provider(settings) -> TranscriptionProvider | None:
    """The configured provider, or None when live transcription is disabled (or not allowed in this environment)."""
    name = (settings.live_stt_provider or "none").lower()
    if name == "none":
        return None
    if name == "dev_fixture" and settings.is_production:
        return None  # a development adapter can never run in production
    with _plock:
        if name not in _providers:
            if name == "dev_fixture":
                _providers[name] = DevFixtureProvider()
            elif name == "sarvam":
                if not getattr(settings, "sarvam_api_key", None):
                    return None  # no key: fail closed, never fall back silently to something else
                _providers[name] = SarvamProvider(settings.sarvam_api_key, settings.sarvam_stt_model, settings.sarvam_stt_url,
                                                  settings.sarvam_language)
            elif name == "faster_whisper":
                _providers[name] = FasterWhisperProvider(settings.live_stt_model, cpu_threads=settings.live_stt_threads)
            else:
                return None
        return _providers[name]

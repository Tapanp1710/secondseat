"""Transcription providers. One interface, chosen by LIVE_STT_PROVIDER:

  none            (default) live audio is refused (503 stt_unavailable): fail closed, nothing is captured.
  faster_whisper  local, open-source (MIT) CTranslate2 Whisper on the API host's CPU. No network after the model is cached,
                  no cost. Optional dependency: requirements-stt.txt. Model: LIVE_STT_MODEL (default tiny.en).
  dev_fixture     DEVELOPMENT ONLY, refused when APP_ENV=production. Does NOT recognise speech: it returns lines of a
                  fixed script for each detected speech segment, so the rest of the pipeline can be exercised
                  deterministically. Every utterance it produces is stored with transcript_origin='dev_fixture' and shown as
                  "Development transcript - not recognised from audio".

  sarvam          Sarvam AI (remote, billed per request; needs SARVAM_API_KEY). REST per final segment; optional batch job
                  with diarization for uploaded meeting recordings. Verified against docs.sarvam.ai only, never live
                  (docs/sunday/SARVAM.md). No fallback: a missing key disables live audio, a failure is an error.
"""
from __future__ import annotations

import re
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
        self.retry_after: float | None = None   # seconds, from a 429 Retry-After header


@dataclass
class Transcript:
    text: str
    language: str | None
    confidence: float | None           # 0..1 when the provider gives one; None otherwise (never invented)
    latency_ms: int = 0
    words: list[dict] = field(default_factory=list)
    language_probability: float | None = None  # Sarvam: only when the language was auto-detected
    chunks: list[dict] = field(default_factory=list)  # [{text, start_ms, end_ms}] relative to the audio sent


def audio_problem(pcm: bytes, min_seconds: float = 0.25, max_seconds: float | None = None,
                  silence_rms: float = 0.003) -> str | None:
    """Why this PCM16 mono 16 kHz audio must NOT be sent to a billed provider, or None when it may be.
    `odd_bytes` / `too_long` are caller errors; `empty`, `too_short` and `silent` are simply not worth a request."""
    if len(pcm) % 2:
        return "odd_bytes"
    if not pcm:
        return "empty"
    seconds = len(pcm) / 2 / SAMPLE_RATE
    if max_seconds is not None and seconds > max_seconds:
        return "too_long"
    if seconds < min_seconds:
        return "too_short"
    x = pcm16_to_float(pcm)
    if float(np.sqrt(np.mean(x * x))) < silence_rms:  # about -50 dBFS: digital silence or an unplugged mic
        return "silent"
    return None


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
    """Sarvam AI speech-to-text, REST endpoint (POST /speech-to-text, multipart, header `api-subscription-key`).
    Verified against docs.sarvam.ai (see docs/sunday/SARVAM.md); NOT exercised live (no key). Remote and billed per request.

    Rules: only final segments are sent (partials return empty, no billing). Audio must be PCM16 mono 16 kHz and at most
    MAX_SECONDS (the documented REST limit is 30 s): longer audio is REFUSED with code `audio_too_long`, never truncated.
    Retries: up to `max_retries` extra attempts, with exponential backoff (a 429's Retry-After is honoured up to
    RETRY_AFTER_CAP_S), ONLY for HTTP 429 / 5xx and for connection failures where the request never reached Sarvam
    (connect error / connect or pool timeout). A read timeout or an unreadable 200 reply is NOT retried: Sarvam may already
    have processed (and billed) the audio, so the segment fails and is reported instead. The stream worker retries a
    retryable error once more, so the worst case is (max_retries+1)*2 HTTP calls per segment. No fallback to another
    provider; nothing is ever substituted for a transcript Sarvam did not return."""
    name = "sarvam"
    kind = "remote_stt"
    origin = "sarvam"
    MAX_SECONDS = 30.0
    RETRY_AFTER_CAP_S = 5.0
    MIN_SECONDS = 0.25   # shorter audio is not sent (the segmenter itself drops bursts under 0.3 s)
    MAX_BODY_ERR_CODES = {"invalid_request_error", "unprocessable_entity_error", "insufficient_quota_error",
                          "invalid_api_key_error", "authentication_error", "rate_limit_exceeded_error", "model_call_error",
                          "gateway_timeout_error", "internal_server_error", "billing_service_unavailable_error"}

    def __init__(self, api_key: str, model: str, url: str, language: str, client=None, *, mode: str = "",
                 connect_timeout_s: float = 5.0, read_timeout_s: float = 20.0, max_retries: int = 1,
                 backoff_s: float = 0.5, sleep=time.sleep, with_timestamps: bool = False):
        self._key, self.model, self.url, self.language = api_key, model, url, language
        self.mode = (mode or "").strip()
        self.with_timestamps = bool(with_timestamps)
        self.stats = {"requests": 0, "ok": 0, "failed": 0, "refused": 0, "audio_ms": 0}
        self.last_error: str | None = None   # an error CODE only (never a message body)
        self.last_error_at: float | None = None
        self.last_ok_at: float | None = None
        self._slock = threading.Lock()
        self.connect_timeout_s, self.read_timeout_s = connect_timeout_s, read_timeout_s
        self.max_retries = max(0, min(int(max_retries), 3))
        self.backoff_s, self._sleep = backoff_s, sleep
        self._client = client
        self._client_lock = threading.Lock()

    def __repr__(self) -> str:  # never the key
        return f"SarvamProvider(model={self.model!r}, language={self.language!r}, configured={bool(self._key)})"

    def ready(self) -> tuple[bool, str]:
        return (True, f"model {self.model}") if self._key else (False, "SARVAM_API_KEY is not set")

    def describe(self) -> dict:
        d = super().describe()
        if self._key:
            d["detail"] = (f"Sarvam {self.model}, language {self.language or 'unknown'} (remote service; each final segment "
                           f"is sent to Sarvam and billed per request)")
        d["remote"], d["billed"] = True, True
        return d

    def _wav(self, pcm: bytes) -> bytes:
        import io
        import wave
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(SAMPLE_RATE); w.writeframes(pcm)
        return buf.getvalue()

    def health(self) -> dict:
        """Configured / ready / last error class and process-lifetime counters. Never includes the key or any body."""
        ok, why = self.ready()
        with self._slock:
            return {"provider": self.name, "configured": bool(self._key), "ready": ok, "detail": why, "model": self.model,
                    "language": self.language or "unknown", "with_timestamps": self.with_timestamps,
                    "last_error": self.last_error, "last_error_at": self.last_error_at, "last_ok_at": self.last_ok_at,
                    "counters": dict(self.stats), "verified_live": False}

    def _note(self, outcome: str, audio_ms: int = 0, code: str | None = None) -> None:
        with self._slock:
            self.stats[outcome] += 1
            if outcome != "refused":
                self.stats["requests"] += 1
                self.stats["audio_ms"] += audio_ms
            if outcome == "failed":
                self.last_error, self.last_error_at = code, time.time()
            elif outcome == "ok":
                self.last_ok_at = time.time()

    def _once(self, wav: bytes, data: dict) -> dict:
        import httpx
        with self._client_lock:  # one shared connection pool per provider, created once even under concurrent streams
            if self._client is None:
                self._client = httpx.Client(timeout=httpx.Timeout(self.read_timeout_s, connect=self.connect_timeout_s))
        try:
            r = self._client.post(self.url, headers={"api-subscription-key": self._key},
                                  files={"file": ("segment.wav", wav, "audio/wav")}, data=data)
        except (httpx.ConnectTimeout, httpx.PoolTimeout, httpx.ConnectError) as e:
            # the request never reached Sarvam: nothing was processed or billed, so it is safe to retry
            raise TranscriptionError("transcription_failed", f"Could not connect to Sarvam ({type(e).__name__})", retryable=True)
        except httpx.TimeoutException:
            raise TranscriptionError("transcription_failed", "Sarvam request timed out (not retried: the audio may "
                                     "already have been processed)")
        except httpx.HTTPError as e:
            raise TranscriptionError("transcription_failed", f"Sarvam network error ({type(e).__name__}; not retried)")
        sc = r.status_code
        if sc in (401, 403):
            raise TranscriptionError("provider_unavailable", "Sarvam rejected the API key")
        if sc == 429 or sc >= 500:
            err = TranscriptionError("transcription_failed", f"Sarvam HTTP {sc}", retryable=True)
            try:
                ra = float(r.headers.get("retry-after", ""))
                err.retry_after = ra if 0 <= ra < 3600 else None
            except ValueError:
                pass
            raise err
        if sc != 200:
            tag = ""
            try:
                c = (r.json().get("error") or {}).get("code")
                if c in self.MAX_BODY_ERR_CODES:
                    tag = f" ({c})"
            except Exception:
                pass
            raise TranscriptionError("transcription_failed", f"Sarvam rejected the audio request, HTTP {sc}{tag}")
        try:
            j = r.json()
            if not isinstance(j, dict):
                raise ValueError
        except ValueError:
            raise TranscriptionError("transcription_failed", "Sarvam returned a non-JSON reply")
        t = j.get("transcript")
        if t is not None and not isinstance(t, str):
            raise TranscriptionError("transcription_failed", "Sarvam returned a malformed transcript")
        return j

    def transcribe(self, pcm: bytes, language: str | None, final: bool, **_: object) -> Transcript:
        if not final:
            return Transcript("", language, None)
        if len(pcm) % 2:
            raise TranscriptionError("transcription_failed", "audio must be PCM16 (even byte count)")
        seconds = len(pcm) / 2 / SAMPLE_RATE
        if seconds > self.MAX_SECONDS:
            raise TranscriptionError("audio_too_long", f"segment is {seconds:.1f}s; Sarvam REST accepts at most "
                                     f"{self.MAX_SECONDS:.0f}s. Refused, not truncated")
        why = audio_problem(pcm, min_seconds=self.MIN_SECONDS)
        if why:  # empty, very short or silent audio is never sent (and never billed): an honest "no speech"
            self._note("refused")
            return Transcript("", language, None)
        wav = self._wav(pcm)
        data = {"model": self.model, "language_code": self.language or "unknown"}
        if self.mode and self.model == "saaras:v3":   # `mode` is documented for saaras:v3 only
            data["mode"] = self.mode
        if self.with_timestamps:
            data["with_timestamps"] = "true"
        t0 = time.perf_counter()
        attempt = 0
        audio_ms = int(seconds * 1000)
        while True:
            try:
                j = self._once(wav, data)
                break
            except TranscriptionError as e:
                if not e.retryable or attempt >= self.max_retries:
                    self._note("failed", audio_ms, e.code)
                    raise
                delay = self.backoff_s * (2 ** attempt)
                ra = getattr(e, "retry_after", None)
                if ra is not None:
                    delay = max(delay, min(ra, self.RETRY_AFTER_CAP_S))
                self._sleep(delay)
                attempt += 1
        self._note("ok", audio_ms)
        return Transcript(text=(j.get("transcript") or "").strip(), language=_lang(j.get("language_code")) or language,
                          confidence=None, latency_ms=int((time.perf_counter() - t0) * 1000),
                          language_probability=_prob(j.get("language_probability")), chunks=sarvam_chunks(j.get("timestamps")))


_LANG_RE = re.compile(r"^[a-z]{2,3}-[A-Z]{2}$")


def _lang(v) -> str | None:
    """A BCP-47 code as Sarvam documents it ("te-IN"), or None. Anything else from the wire is dropped."""
    return v if isinstance(v, str) and _LANG_RE.match(v) else None


def _prob(v) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return round(f, 3) if 0.0 <= f <= 1.0 else None


def sarvam_chunks(ts, offset_ms: int = 0) -> list[dict]:
    """Sarvam `timestamps` ({words: [chunk text], start_time_seconds: [...], end_time_seconds: [...]}; the docs say the
    "words" are sentence/phrase chunks, not words) -> [{text, start_ms, end_ms}], shifted by `offset_ms`. Malformed or
    mismatched lists give [] rather than invented times."""
    if not isinstance(ts, dict):
        return []
    w, a, b = ts.get("words"), ts.get("start_time_seconds"), ts.get("end_time_seconds")
    if not (isinstance(w, list) and isinstance(a, list) and isinstance(b, list)) or not (len(w) == len(a) == len(b)):
        return []
    out = []
    for text, s0, s1 in zip(w, a, b):
        try:
            s0, s1 = float(s0), float(s1)
        except (TypeError, ValueError):
            return []
        if s0 < 0 or s1 < s0:
            return []
        out.append({"text": str(text)[:500], "start_ms": offset_ms + int(round(s0 * 1000)),
                    "end_ms": offset_ms + int(round(s1 * 1000))})
    return out[:200]


class SarvamBatchClient:
    """Sarvam batch speech-to-text job with speaker diarization, for uploaded recordings (not realtime).

    HTTP flow (docs.sarvam.ai batch guide for init/status/download; upload-links and start paths and the blob PUT header
    from the official `sarvamai` Python SDK 0.1.46 source, which the docs use for those steps):
      1. POST {base}/speech-to-text/job/v1                      {"job_parameters": {...}}            -> job_id
      2. POST {base}/speech-to-text/job/v1/upload-files         {"job_id", "files": [name]}          -> upload_urls[name].file_url
      3. PUT  <file_url>  (x-ms-blob-type: BlockBlob; the API key is NOT sent to the storage URL)
      4. POST {base}/speech-to-text/job/v1/{job_id}/start
      5. GET  {base}/speech-to-text/job/v1/{job_id}/status      until job_state Completed | Failed
      6. POST {base}/speech-to-text/job/v1/download-files       {"job_id", "files": [output names]}  -> download_urls
      7. GET  <download file_url>  -> {"transcript", "language_code", "diarized_transcript": {"entries": [...]}}
    NOT exercised live (no key). Any failure raises TranscriptionError; nothing falls back to another provider."""
    TERMINAL = ("Completed", "Failed")

    def __init__(self, api_key: str, base_url: str = "https://api.sarvam.ai", model: str = "saaras:v4",
                 language: str = "unknown", num_speakers: int | None = None, client=None, *, timeout_s: float = 300.0,
                 poll_s: float = 5.0, sleep=time.sleep, clock=time.monotonic):
        self._key, self.base = api_key, base_url.rstrip("/")
        self.model, self.language, self.num_speakers = model, language, num_speakers
        self.timeout_s, self.poll_s, self._sleep, self._clock = timeout_s, poll_s, sleep, clock
        self._client = client

    def _http(self):
        import httpx
        if self._client is None:
            self._client = httpx.Client(timeout=httpx.Timeout(60.0, connect=10.0))
        return self._client

    def _call(self, method: str, url: str, *, api: bool = True, **kw):
        import httpx
        headers = dict(kw.pop("headers", {}) or {})
        if api:
            headers["api-subscription-key"] = self._key
        try:
            r = self._http().request(method, url, headers=headers, **kw)
        except httpx.TimeoutException:
            raise TranscriptionError("transcription_failed", "Sarvam batch request timed out", retryable=True)
        except httpx.HTTPError as e:
            raise TranscriptionError("transcription_failed", f"Sarvam batch network error ({type(e).__name__})", retryable=True)
        if r.status_code in (401, 403) and api:
            raise TranscriptionError("provider_unavailable", "Sarvam rejected the API key")
        if not 200 <= r.status_code < 300:
            raise TranscriptionError("transcription_failed", f"Sarvam batch step failed, HTTP {r.status_code}",
                                     retryable=r.status_code == 429 or r.status_code >= 500)
        return r

    def _json(self, r) -> dict:
        try:
            j = r.json()
            if isinstance(j, dict):
                return j
        except ValueError:
            pass
        raise TranscriptionError("transcription_failed", "Sarvam batch returned a non-JSON reply")

    def run(self, wav: bytes, name: str = "recording.wav") -> dict:
        params = {"model": self.model, "language_code": self.language or "unknown", "with_diarization": True,
                  "with_timestamps": True}
        if self.num_speakers:
            params["num_speakers"] = int(self.num_speakers)
        job = self._json(self._call("POST", f"{self.base}/speech-to-text/job/v1", json={"job_parameters": params}))
        jid = job.get("job_id")
        if not isinstance(jid, str) or not jid:
            raise TranscriptionError("transcription_failed", "Sarvam batch job has no id")
        up = self._json(self._call("POST", f"{self.base}/speech-to-text/job/v1/upload-files", json={"job_id": jid, "files": [name]}))
        url = ((up.get("upload_urls") or {}).get(name) or {}).get("file_url")
        if not isinstance(url, str) or not url.startswith("https://"):
            raise TranscriptionError("transcription_failed", "Sarvam batch gave no upload URL")
        self._call("PUT", url, api=False, content=wav, headers={"x-ms-blob-type": "BlockBlob", "Content-Type": "audio/wav"})
        self._call("POST", f"{self.base}/speech-to-text/job/v1/{jid}/start")
        t_end = self._clock() + self.timeout_s
        while True:
            st = self._json(self._call("GET", f"{self.base}/speech-to-text/job/v1/{jid}/status"))
            state = st.get("job_state")
            if state in self.TERMINAL:
                break
            if self._clock() >= t_end:
                raise TranscriptionError("transcription_failed", f"Sarvam batch job did not finish in {self.timeout_s:.0f}s",
                                         retryable=True)
            self._sleep(self.poll_s)
        if state == "Failed":
            raise TranscriptionError("transcription_failed", "Sarvam batch job failed")
        outs = [o.get("file_name") for d in (st.get("job_details") or []) for o in (d.get("outputs") or [])
                if isinstance(o, dict) and isinstance(o.get("file_name"), str)]
        if not outs:
            raise TranscriptionError("transcription_failed", "Sarvam batch job finished without an output file")
        dl = self._json(self._call("POST", f"{self.base}/speech-to-text/job/v1/download-files", json={"job_id": jid, "files": outs[:1]}))
        durl = ((dl.get("download_urls") or {}).get(outs[0]) or {}).get("file_url")
        if not isinstance(durl, str) or not durl.startswith("https://"):
            raise TranscriptionError("transcription_failed", "Sarvam batch gave no download URL")
        return self._json(self._call("GET", durl, api=False))


def diarized_segments(output: dict) -> list[dict]:
    """Sarvam batch output -> [{speaker_label, speaker_id, text, start_ms, end_ms}] in time order. Provider speaker ids
    ("0", "1", ...) become "Speaker 1", "Speaker 2", ... in order of first appearance: never a name, never a role.
    Without a diarized transcript there are no segments (the caller decides; nothing is invented)."""
    entries = ((output or {}).get("diarized_transcript") or {}).get("entries") if isinstance(output, dict) else None
    if not isinstance(entries, list):
        return []
    labels: dict[str, str] = {}
    out = []
    for e in entries:
        if not isinstance(e, dict):
            continue
        text = str(e.get("transcript") or "").strip()
        try:
            s0, s1 = float(e.get("start_time_seconds")), float(e.get("end_time_seconds"))
        except (TypeError, ValueError):
            continue
        if not text or s0 < 0 or s1 < s0:
            continue
        sid = str(e.get("speaker_id") if e.get("speaker_id") is not None else "?")[:20]
        if sid not in labels:
            labels[sid] = f"Speaker {len(labels) + 1}"
        out.append({"speaker_label": labels[sid], "speaker_id": sid, "text": text[:4000],
                    "start_ms": int(round(s0 * 1000)), "end_ms": int(round(s1 * 1000))})
    out.sort(key=lambda x: (x["start_ms"], x["end_ms"]))
    return out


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
                                                  settings.sarvam_language, mode=getattr(settings, "sarvam_mode", "") or "",
                                                  connect_timeout_s=getattr(settings, "sarvam_connect_timeout_s", 5.0),
                                                  read_timeout_s=getattr(settings, "sarvam_timeout_s", 20.0),
                                                  max_retries=getattr(settings, "sarvam_max_retries", 1),
                                                  with_timestamps=bool(getattr(settings, "sarvam_with_timestamps", False)))
            elif name == "faster_whisper":
                _providers[name] = FasterWhisperProvider(settings.live_stt_model, cpu_threads=settings.live_stt_threads)
            else:
                return None
        return _providers[name]


def batch_client(settings) -> SarvamBatchClient | None:
    """The diarizing batch client, only when the provider is sarvam, a key is set and SARVAM_BATCH_DIARIZATION is on."""
    if (getattr(settings, "live_stt_provider", "") or "").lower() != "sarvam" or not getattr(settings, "sarvam_api_key", None):
        return None
    if not getattr(settings, "sarvam_batch_diarization", False):
        return None
    return SarvamBatchClient(settings.sarvam_api_key, getattr(settings, "sarvam_base_url", "https://api.sarvam.ai"),
                             settings.sarvam_stt_model, settings.sarvam_language,
                             num_speakers=getattr(settings, "sarvam_num_speakers", None),
                             timeout_s=getattr(settings, "sarvam_batch_timeout_s", 300.0))


def provider_health(settings) -> dict:
    """Provider status for operators: which provider, whether it is configured and ready, the last error CODE and
    counters since process start. Never contains a key, a URL with credentials, or any provider response body."""
    name = (getattr(settings, "live_stt_provider", None) or "none").lower()
    out = {"provider": name, "configured": False, "ready": False, "last_error": None, "detail": "",
           "streaming": False, "batch_diarization": False, "verified_live": False}
    if name == "none":
        out["detail"] = "Live transcription is not configured (LIVE_STT_PROVIDER=none)."
        return out
    if name == "sarvam":
        out["batch_diarization"] = bool(getattr(settings, "sarvam_batch_diarization", False))
        out["streaming"] = False  # segment REST only; see docs/sunday/SARVAM.md "Streaming"
        if not getattr(settings, "sarvam_api_key", None):
            out["detail"] = "Sarvam API key is not set: live audio is refused (no fallback)."
            return out
    p = get_provider(settings)
    if p is None:
        out["detail"] = "Provider not available in this environment."
        return out
    if isinstance(p, SarvamProvider):
        h = p.health()
        h.update({k: out[k] for k in ("streaming", "batch_diarization")})
        return h
    ok, why = p.ready()
    out.update(configured=True, ready=ok, detail=why)
    return out

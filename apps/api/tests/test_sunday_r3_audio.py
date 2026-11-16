"""Round 3, audio and meeting-capture lifecycle (workstream A). Synthetic signals only, Sarvam mocked with
httpx.MockTransport (no key, no network):

* D-15: anti-aliased resampling of uploaded WAV (8-48 kHz) to 16 kHz: > 8 kHz content attenuated >= 40 dB, in-band
  tones within 1 dB, exact length and timestamps, 16 kHz input bit-exact, measured speed.
* Sarvam REST client: exact multipart request (v4 without `mode`), 16 kHz mono PCM16 WAV payload, retry policy (429/5xx
  and never-sent connection failures only, Retry-After honoured and capped), malformed replies are errors (never a
  fabricated transcript), the key never appears in repr / health / errors / the frontend source or build.
* Live lifecycle: a quiet counter (the browser VAD sends nothing while nobody speaks) no longer kills capture with
  409 stream_paused after a minute; an open page keeps an idle stream alive, a closed tab still expires it.
* No raw audio is persisted; meeting uploads without diarization stay "Unknown speaker".
"""
import io
import re
import time
import wave
from pathlib import Path

import httpx
import numpy as np
import pytest

from secondseat.errors import ApiError
from secondseat.live import streams as S
from secondseat.live.audio import SAMPLE_RATE, resample
from secondseat.live.stt import SarvamProvider, Transcript, TranscriptionError, TranscriptionProvider
from secondseat.sunday import live as L

ROOT = Path(__file__).resolve().parents[3]
KEY = "r3-mock-key-not-real-0123456789"


def wav_bytes(x: np.ndarray, rate: int, channels: int = 1) -> bytes:
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(channels); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes(np.clip(np.rint(x), -32768, 32767).astype("<i2").tobytes())
    return b.getvalue()


def sine(f: float, rate: int, seconds: float = 1.0, amp: float = 10000.0) -> np.ndarray:
    return amp * np.sin(2 * np.pi * f * np.arange(int(rate * seconds)) / rate)


def decoded(pcm: bytes) -> np.ndarray:
    return np.frombuffer(pcm, dtype="<i2").astype(np.float64)


def tone_amp(y: np.ndarray, f: float, sr: int = SAMPLE_RATE) -> float:
    """Amplitude of the f Hz component in the middle half (edges excluded: the file starts and ends abruptly)."""
    n = len(y)
    m = slice(n // 4, 3 * n // 4)
    t = np.arange(n)[m] / sr
    return 2 * float(np.hypot((y[m] * np.cos(2 * np.pi * f * t)).mean(), (y[m] * np.sin(2 * np.pi * f * t)).mean()))


def mid_rms(y: np.ndarray) -> float:
    n = len(y)
    return float(np.sqrt(np.mean(y[n // 4: 3 * n // 4] ** 2)))


# ───────────── D-15: resampling ─────────────

@pytest.mark.parametrize("f", [8500, 9000, 10000, 12000, 15000, 20000])
def test_d15_tones_above_8khz_in_a_48khz_upload_are_attenuated_at_least_40db(f):
    # before the fix decode_wav interpolated linearly: a 10 kHz tone came out as a ~6 kHz alias at about -1 dB
    x = sine(f, 48000, 2.0)
    y = decoded(L.decode_wav(wav_bytes(x, 48000)))
    att = 20 * np.log10(max(mid_rms(y), 1e-9) * np.sqrt(2) / 10000.0)
    assert att <= -40.0, f"{f} Hz only {att:.1f} dB down"


@pytest.mark.parametrize("rate", [44100, 32000, 22050, 24000])
def test_d15_aliasing_is_removed_at_other_rates_too(rate):
    f = min(10000, rate / 2 - 500)
    y = decoded(L.decode_wav(wav_bytes(sine(f, rate, 2.0), rate)))
    assert 20 * np.log10(max(mid_rms(y), 1e-9) * np.sqrt(2) / 10000.0) <= -40.0


@pytest.mark.parametrize("rate,freqs", [(8000, [300, 1000, 3000, 3400]), (11025, [300, 1000, 3000, 4500]),
                                        (22050, [300, 1000, 3400, 6000, 7000]), (24000, [300, 1000, 3400, 7000]),
                                        (32000, [300, 1000, 3400, 7000]), (44100, [300, 1000, 3400, 6000, 7000]),
                                        (48000, [100, 300, 1000, 3400, 6000, 7000])])
def test_d15_in_band_tones_keep_their_amplitude_within_1db(rate, freqs):
    for f in freqs:
        y = decoded(L.decode_wav(wav_bytes(sine(f, rate, 2.0), rate)))
        gain_db = 20 * np.log10(tone_amp(y, f) / 10000.0)
        assert abs(gain_db) <= 1.0, (rate, f, gain_db)


@pytest.mark.parametrize("rate", [8000, 11025, 12000, 16000, 22050, 24000, 32000, 44100, 47999, 48000])
@pytest.mark.parametrize("n", [0, 1, 2, 3, 441, 44101])
def test_d15_output_length_is_exactly_floor_of_input_duration(rate, n):
    x = np.random.default_rng(n).normal(0, 3000, n)
    assert len(L.decode_wav(wav_bytes(x, rate))) // 2 == n * SAMPLE_RATE // rate


@pytest.mark.parametrize("rate", [8000, 22050, 44100, 48000])
def test_d15_timestamps_are_preserved_zero_delay(rate):
    # a short band-limited pulse at exactly t = 1.25 s must peak at output sample 20000 (1.25 s at 16 kHz)
    t = (np.arange(rate * 3) - int(rate * 1.25)) / rate
    pulse = 20000 * np.exp(-0.5 * (t / 0.0004) ** 2) * np.cos(2 * np.pi * 1000 * t)
    y = decoded(L.decode_wav(wav_bytes(pulse, rate)))
    assert abs(int(np.argmax(np.abs(y))) - 20000) <= 1


def test_d15_16khz_input_is_bit_exact_as_before():
    rng = np.random.default_rng(7)
    mono = rng.integers(-32768, 32767, 16000 * 3).astype("<i2")
    assert L.decode_wav(wav_bytes(mono, 16000)) == mono.tobytes()
    st = rng.integers(-32768, 32767, (16000 * 2, 2)).astype("<i2")
    old = np.clip(st.astype(np.float32).mean(axis=1), -32768, 32767).astype("<i2").tobytes()  # previous code path
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(16000); w.writeframes(st.tobytes())
    assert L.decode_wav(b.getvalue()) == old


def test_d15_stereo_48khz_is_mixed_then_filtered():
    left, right = sine(1000, 48000, 1.0), sine(12000, 48000, 1.0)
    inter = np.stack([left, right], axis=1).reshape(-1)
    y = decoded(L.decode_wav(wav_bytes(inter, 48000, channels=2)))
    assert abs(20 * np.log10(tone_amp(y, 1000) / 5000.0)) <= 1.0          # mono mix halves each channel
    assert tone_amp(y, 4000) < 5000 * 0.01                                 # 12 kHz would alias to 4 kHz


def test_d15_resampling_speed_is_acceptable():
    rng = np.random.default_rng(3)
    timings = {}
    for rate in (48000, 44100, 8000):
        x = rng.normal(0, 3000, rate * 60)
        t0 = time.perf_counter()
        y = resample(x, rate)
        timings[rate] = time.perf_counter() - t0
        assert len(y) == 60 * SAMPLE_RATE
    print("resample 60 s:", {k: f"{v * 1000:.0f} ms" for k, v in timings.items()})
    assert max(timings.values()) < 3.0   # measured about 0.3 s per minute of 48 kHz audio on the dev laptop


def test_d15_resample_rejects_bad_rates_and_returns_16k_unchanged():
    x = np.arange(10, dtype=np.float64)
    assert resample(x, 16000) is x
    with pytest.raises(ValueError):
        resample(x, 0)


# ───────────── Sarvam REST request construction and failure policy ─────────────

def _parts(req: httpx.Request) -> dict:
    boundary = req.headers["content-type"].split("boundary=")[1].encode()
    out = {}
    for chunk in req.content.split(b"--" + boundary)[1:-1]:
        head, _, body = chunk.partition(b"\r\n\r\n")
        name = re.search(rb'name="([^"]+)"', head).group(1).decode()
        out[name] = (head.decode("latin-1"), body[:-2])
    return out


def _prov(handler, model="saaras:v4", **kw):
    kw.setdefault("sleep", lambda s: None)
    return SarvamProvider(KEY, model, "https://api.sarvam.ai/speech-to-text", "unknown",
                          client=httpx.Client(transport=httpx.MockTransport(handler)), **kw)


PCM = (np.sin(np.arange(16000) / 16000 * 2 * np.pi * 220) * 8000).astype("<i2").tobytes()


def test_v4_request_is_multipart_with_exact_fields_and_a_16k_mono_pcm16_wav():
    seen = {}

    def handler(req):
        seen["req"] = req
        return httpx.Response(200, json={"request_id": "r1", "transcript": " namaste ", "language_code": "hi-IN"})
    t = _prov(handler, mode="codemix", with_timestamps=True).transcribe(PCM, None, final=True)
    req = seen["req"]
    assert req.method == "POST" and str(req.url) == "https://api.sarvam.ai/speech-to-text"
    assert req.headers["api-subscription-key"] == KEY and req.headers["content-type"].startswith("multipart/form-data")
    p = _parts(req)
    assert set(p) == {"file", "model", "language_code", "with_timestamps"}     # no `mode` for saaras:v4
    assert p["model"][1] == b"saaras:v4" and p["language_code"][1] == b"unknown" and p["with_timestamps"][1] == b"true"
    assert 'filename="segment.wav"' in p["file"][0] and "audio/wav" in p["file"][0]
    with wave.open(io.BytesIO(p["file"][1])) as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (16000, 1, 2)
        assert w.readframes(w.getnframes()) == PCM
    assert t.text == "namaste" and t.language == "hi-IN" and t.confidence is None


def test_v3_sends_mode():
    seen = {}
    _prov(lambda r: seen.setdefault("p", _parts(r)) and httpx.Response(200, json={"transcript": "x"}),
          model="saaras:v3", mode="codemix").transcribe(PCM, None, final=True)
    assert seen["p"]["mode"][1] == b"codemix"


@pytest.mark.parametrize("exc", [httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout])
def test_connection_failures_before_sending_are_retried_with_backoff(exc):
    calls, sleeps = [], []

    def handler(req):
        calls.append(1)
        if len(calls) < 3:
            raise exc("down")
        return httpx.Response(200, json={"transcript": "ok"})
    assert _prov(handler, max_retries=2, sleep=sleeps.append).transcribe(PCM, None, final=True).text == "ok"
    assert len(calls) == 3 and sleeps == [0.5, 1.0]


@pytest.mark.parametrize("exc", [httpx.ReadTimeout, httpx.WriteTimeout, httpx.ReadError, httpx.RemoteProtocolError])
def test_failures_after_the_request_was_sent_are_not_retried(exc):
    calls = []

    def handler(req):
        calls.append(1)
        raise exc("lost")
    with pytest.raises(TranscriptionError) as e:
        _prov(handler, max_retries=3).transcribe(PCM, None, final=True)
    assert len(calls) == 1 and not e.value.retryable and e.value.code == "transcription_failed"


@pytest.mark.parametrize("status", [400, 404, 413, 415, 422])
def test_4xx_is_never_retried(status):
    calls = []
    with pytest.raises(TranscriptionError) as e:
        _prov(lambda r: calls.append(1) or httpx.Response(status, json={"error": {"code": "invalid_request_error"}}),
              max_retries=3).transcribe(PCM, None, final=True)
    assert len(calls) == 1 and not e.value.retryable


@pytest.mark.parametrize("status", [429, 500, 502, 503, 504])
def test_429_and_5xx_are_retried_a_bounded_number_of_times(status):
    calls, sleeps = [], []
    with pytest.raises(TranscriptionError) as e:
        _prov(lambda r: calls.append(1) or httpx.Response(status), max_retries=5, sleep=sleeps.append
              ).transcribe(PCM, None, final=True)
    assert len(calls) == 4 and sleeps == [0.5, 1.0, 2.0] and e.value.retryable   # max_retries is capped at 3


def test_retry_after_is_honoured_and_capped():
    calls, sleeps = [], []

    def handler(req):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(429, headers={"retry-after": "2"})
        if len(calls) == 2:
            return httpx.Response(429, headers={"retry-after": "120"})
        return httpx.Response(200, json={"transcript": "ok"})
    assert _prov(handler, max_retries=3, sleep=sleeps.append).transcribe(PCM, None, final=True).text == "ok"
    assert sleeps == [2.0, 5.0]


@pytest.mark.parametrize("body", [{"transcript": 42}, {"transcript": ["a"]}, {"transcript": {"t": "x"}}])
def test_a_malformed_transcript_is_an_error_never_a_crash_or_an_invented_text(body):
    # before the fix a non-string transcript raised AttributeError (a 500 on upload, internal_error on live)
    with pytest.raises(TranscriptionError) as e:
        _prov(lambda r: httpx.Response(200, json=body)).transcribe(PCM, None, final=True)
    assert e.value.code == "transcription_failed" and not e.value.retryable


def test_an_unreadable_200_reply_is_not_sent_again():
    calls = []
    with pytest.raises(TranscriptionError):
        _prov(lambda r: calls.append(1) or httpx.Response(200, content=b"<html>"), max_retries=3).transcribe(PCM, None, final=True)
    assert len(calls) == 1


def test_missing_transcript_field_is_no_speech_not_a_fabrication():
    t = _prov(lambda r: httpx.Response(200, json={"request_id": "x", "language_code": None})).transcribe(PCM, None, final=True)
    assert t.text == "" and t.language is None and t.chunks == []


def test_the_key_is_not_in_repr_health_describe_or_errors(caplog):
    p = _prov(lambda r: httpx.Response(500, json={"error": {"message": KEY}}), max_retries=1)
    with pytest.raises(TranscriptionError) as e:
        p.transcribe(PCM, None, final=True)
    blob = repr(p) + str(p.health()) + str(p.describe()) + str(e.value) + repr(e.value) + caplog.text
    assert KEY not in blob


def test_the_key_never_reaches_the_frontend_source_or_build():
    web = ROOT / "apps" / "sunday"
    roots = [web / d for d in ("app", "components", "lib")] + [web / ".next"]
    hits = []
    for r in roots:
        if not r.exists():
            continue
        for f in r.rglob("*"):
            if f.is_file() and f.suffix in (".ts", ".tsx", ".js", ".mjs", ".json", ".html", ".map"):
                s = f.read_text(encoding="utf-8", errors="ignore")
                if re.search(r"SARVAM_|api-subscription-key|api\.sarvam\.ai", s, re.I):  # provider labels are fine
                    hits.append(str(f))
    for cfg in ("next.config.mjs", ".env.example"):
        f = web / cfg
        if f.exists():
            assert not re.search(r"NEXT_PUBLIC_[A-Z_]*SARVAM|SARVAM", f.read_text(encoding="utf-8")), cfg
    assert hits == []


# ───────────── live lifecycle: a quiet counter keeps listening ─────────────

class Echo(TranscriptionProvider):
    name, kind, origin = "echo", "local_stt", "live_stt"

    def transcribe(self, pcm, language, final, **_):
        return Transcript("words" if final else "", language, None)


def _tone_pcm(ms):
    return (np.sin(2 * np.pi * 220 * np.arange(SAMPLE_RATE * ms // 1000) / SAMPLE_RATE) * 9000).astype("<i2").tobytes()


def _stream(mgr):
    return mgr.create(session_id="s", user_id="u", user_email="", source_kind="microphone", speaker_policy="unknown",
                      provider=Echo(), language="en")


def test_after_a_quiet_minute_the_next_words_are_accepted_not_409():
    # before the fix Sunday used the shared LiveManager: idle-paused after 60 s without audio, then 409 stream_paused,
    # and the page ended capture ("Capture stopped: stream_paused") at the first customer after a quiet minute
    mgr = type(L.MANAGER)()
    st = _stream(mgr)
    try:
        assert mgr.receive(st, 0, 0, _tone_pcm(500))["status"] == "accepted"
        st.last_audio = time.monotonic() - S.IDLE_PAUSE_S - 1
        mgr.sweep()
        assert st.state == "paused"
        assert mgr.receive(st, 1, 90_000, _tone_pcm(500))["status"] == "accepted"   # 90 s later on the timeline
        assert st.state == "active" and st.expected_offset_ms == 90_500
    finally:
        mgr.stop(st)


def test_an_explicit_pause_still_refuses_audio():
    mgr = type(L.MANAGER)()
    st = _stream(mgr)
    try:
        mgr.pause(st, reason="organiser")
        with pytest.raises(ApiError) as e:
            mgr.receive(st, 0, 0, _tone_pcm(500))
        assert e.value.status_code == 409
    finally:
        mgr.stop(st)


def test_an_open_page_keeps_an_idle_stream_but_a_closed_tab_still_expires_it():
    mgr = type(L.MANAGER)()
    kept, gone = _stream(mgr), _stream(mgr)
    try:
        for st in (kept, gone):
            st.last_audio = time.monotonic() - S.IDLE_PAUSE_S - 1
        mgr.sweep()
        assert kept.state == gone.state == "paused"
        for st in (kept, gone):
            st.paused_at = time.monotonic() - S.PAUSED_STOP_S - 1
        mgr.touch(kept)                    # the page polled events
        mgr.sweep()
        assert kept.state == "paused" and gone.state == "stopped" and gone.stop_reason == "idle_timeout"
    finally:
        mgr.stop(kept); mgr.stop(gone)


def test_stream_lookup_touches_the_stream(monkeypatch):
    touched = []
    st = type("St", (), {"state": "paused"})()
    monkeypatch.setitem(L._STREAMS, "sid-x", {"business_id": "b", "conversation_id": "c", "user_id": "u", "kind": "counter"})
    monkeypatch.setattr(L.MANAGER, "get", lambda sid: st)
    monkeypatch.setattr(L.MANAGER, "touch", lambda s: touched.append(s))
    m = type("M", (), {"business_id": "b", "user_id": "u"})()
    assert L.stream(m, "c", "sid-x") is st and touched == [st]


# ───────────── retention / speakers ─────────────

def test_meeting_audio_without_diarization_is_unknown_speaker():
    assert L.role_for(None, _tone_pcm(500), "meeting") == ("participant", 0.4, "Unknown speaker")
    assert L.role_for({"anything": 1}, _tone_pcm(500), "meeting")[2] == "Unknown speaker"


def test_no_migration_stores_raw_audio():
    sql = " ".join(p.read_text(encoding="utf-8").lower() for p in (ROOT / "database" / "migrations").glob("*.sql"))
    assert "bytea" not in sql and " blob" not in sql
    assert "memory_only_until_transcribed" in sql


def test_audio_code_never_writes_files():
    pat = re.compile(r"""(?<!wave\.)open\([^)]*['"][wa]b?['"]|write_bytes|tofile|np\.save|tempfile|NamedTemporaryFile""")
    files = list((ROOT / "apps/api/secondseat/live").glob("*.py")) + [ROOT / "apps/api/secondseat/sunday/live.py",
                                                                      ROOT / "apps/api/secondseat/sunday/speaker.py"]
    offenders = [str(f) for f in files if pat.search(f.read_text(encoding="utf-8"))]
    assert offenders == []


# ───────────── end to end (database): a 48 kHz meeting upload through mocked Sarvam ─────────────

from test_sunday_api import ANANYA, login, seeded  # noqa: E402
from test_sunday_voice_pipeline import sarvam, speech  # noqa: E402,F401  (fixture)


@seeded
def test_48khz_meeting_upload_sends_16k_wavs_keeps_timestamps_and_unknown_speakers(app, sarvam, monkeypatch):
    monkeypatch.setattr(L, "batch_client", lambda settings: None)   # no diarization: speakers must stay unknown
    pcm16 = np.frombuffer(speech(3), dtype="<i2").astype(np.float64)
    x48 = resample(pcm16, 16000, 48000)                                # the same speech recorded at 48 kHz
    c = login(app, ANANYA)
    starts = {}
    for rate, x in ((16000, pcm16), (48000, x48)):
        mock = sarvam(["first point", "second point", "third point"])
        m = c.post("/api/sunday/b/wovenwhale/conversations", json={"kind": "meeting", "title": f"r3 {rate}", "consent": True}).json()
        r = c.post(f"/api/sunday/b/wovenwhale/conversations/{m['id']}/upload", content=wav_bytes(x, rate),
                   headers={"content-type": "application/octet-stream"})
        assert r.status_code == 200, r.text
        us = r.json()["utterances"]
        assert [u["text"] for u in us] == ["first point", "second point", "third point"]
        assert all(u["speaker_label"] == "Unknown speaker" and u["speaker_role"] == "participant" for u in us)
        for req in mock.requests:
            with wave.open(io.BytesIO(_parts(req)["file"][1])) as w:
                assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (16000, 1, 2)
        starts[rate] = [(u["start_ms"], u["end_ms"]) for u in us]
    assert all(abs(a[0] - b[0]) <= 40 and abs(a[1] - b[1]) <= 40 for a, b in zip(starts[16000], starts[48000])), starts

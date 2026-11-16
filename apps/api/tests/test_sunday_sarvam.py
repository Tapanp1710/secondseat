"""Sarvam speech-to-text provider against a MOCK HTTP transport. This proves the request shape, key handling and error
mapping only; it is not a live Sarvam test (no key was available) and says nothing about recognition quality."""
import io
import wave

import httpx
import numpy as np
import pytest

from secondseat.live.stt import SarvamProvider, TranscriptionError, get_provider

PCM = (np.sin(np.arange(16000) / 16000 * 2 * np.pi * 220) * 8000).astype("<i2").tobytes()


KEY = "test-key-not-real"


def provider(handler, **kw):
    kw.setdefault("sleep", lambda s: None)
    return SarvamProvider(KEY, "saaras:v3", "https://api.sarvam.ai/speech-to-text", "unknown",
                          client=httpx.Client(transport=httpx.MockTransport(handler)), **kw)


def test_sends_a_wav_with_the_key_in_a_header_and_reads_the_transcript():
    seen = {}

    def handler(req: httpx.Request):
        seen["key"] = req.headers.get("api-subscription-key")
        seen["url"] = str(req.url)
        body = req.content
        seen["has_wav"] = b"RIFF" in body and b"WAVE" in body
        seen["model"] = b'name="model"' in body and b"saaras:v3" in body
        return httpx.Response(200, json={"transcript": "ek kilo aloo pachaas rupaye", "language_code": "hi-IN"})
    t = provider(handler).transcribe(PCM, None, final=True)
    assert t.text == "ek kilo aloo pachaas rupaye" and t.language == "hi-IN" and t.confidence is None
    assert seen == {"key": "test-key-not-real", "url": "https://api.sarvam.ai/speech-to-text", "has_wav": True, "model": True}


def test_partials_are_never_sent():
    calls = []
    p = provider(lambda r: calls.append(r) or httpx.Response(200, json={"transcript": "x"}))
    assert p.transcribe(PCM, None, final=False).text == "" and calls == []


@pytest.mark.parametrize("status,code,retryable", [(401, "provider_unavailable", False), (403, "provider_unavailable", False),
                                                   (429, "transcription_failed", True), (503, "transcription_failed", True),
                                                   (400, "transcription_failed", False)])
def test_http_errors_map_to_provider_errors(status, code, retryable):
    with pytest.raises(TranscriptionError) as e:
        provider(lambda r: httpx.Response(status, json={"error": "x"})).transcribe(PCM, None, final=True)
    assert e.value.code == code and e.value.retryable is retryable


def test_network_failure_is_retryable():
    def boom(r):
        raise httpx.ConnectError("down")
    with pytest.raises(TranscriptionError) as e:
        provider(boom).transcribe(PCM, None, final=True)
    assert e.value.retryable


def test_without_a_key_sarvam_is_disabled_and_nothing_falls_back_silently():
    class S:
        live_stt_provider, is_production = "sarvam", False
        sarvam_api_key, sarvam_stt_model, sarvam_stt_url, sarvam_language = None, "saaras:v3", "https://x", "unknown"
    assert get_provider(S) is None
    assert SarvamProvider("", "m", "u", "l").ready()[0] is False


TELUGU = "నాకు రెండు కిలోల బియ్యం కావాలి, tomorrow morning delivery"


def test_telugu_response_round_trips_and_autodetect_is_sent():
    seen = {}

    def handler(req):
        seen["body"] = req.content
        return httpx.Response(200, json={"transcript": TELUGU, "language_code": "te-IN", "language_probability": 0.98})
    t = provider(handler).transcribe(PCM, None, final=True)
    assert t.text == TELUGU and t.language == "te-IN" and t.confidence is None
    assert b'name="language_code"' in seen["body"] and b"unknown" in seen["body"]


def test_model_language_and_mode_come_from_configuration():
    seen = {}

    def handler(req):
        seen["body"] = req.content
        return httpx.Response(200, json={"transcript": "x", "language_code": "te-IN"})
    p = SarvamProvider(KEY, "saaras:v4", "https://api.sarvam.ai/speech-to-text", "te-IN", mode="codemix",
                       client=httpx.Client(transport=httpx.MockTransport(handler)))
    p.transcribe(PCM, None, final=True)
    assert b"saaras:v4" in seen["body"] and b"te-IN" in seen["body"]
    assert b'name="mode"' not in seen["body"]          # mode is documented for saaras:v3 only
    p3 = provider(handler, mode="codemix")
    p3.transcribe(PCM, None, final=True)
    assert b'name="mode"' in seen["body"] and b"codemix" in seen["body"]


def test_retry_then_success_on_503():
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(503) if len(calls) == 1 else httpx.Response(200, json={"transcript": "ok", "language_code": "en-IN"})
    assert provider(handler).transcribe(PCM, None, final=True).text == "ok" and len(calls) == 2


def test_gives_up_after_max_retries():
    calls = []
    sleeps = []

    def handler(req):
        calls.append(1)
        return httpx.Response(429)
    with pytest.raises(TranscriptionError) as e:
        provider(handler, max_retries=2, sleep=sleeps.append).transcribe(PCM, None, final=True)
    assert len(calls) == 3 and sleeps == [0.5, 1.0] and e.value.retryable


def test_connect_timeout_is_retryable_but_a_read_timeout_is_not():
    # Round 3: retries are limited to 429/5xx and to failures where the request never reached Sarvam. A read timeout
    # may already have been processed and billed, so it is reported (segment lost) instead of being sent again.
    def connect(req):
        raise httpx.ConnectTimeout("slow")
    with pytest.raises(TranscriptionError) as e:
        provider(connect, max_retries=0).transcribe(PCM, None, final=True)
    assert e.value.retryable
    calls = []

    def read(req):
        calls.append(1)
        raise httpx.ReadTimeout("slow")
    with pytest.raises(TranscriptionError) as e:
        provider(read, max_retries=3).transcribe(PCM, None, final=True)
    assert not e.value.retryable and "timed out" in str(e.value) and len(calls) == 1


def test_401_is_not_retried():
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(401, json={"error": {"code": "invalid_api_key_error", "message": KEY}})
    with pytest.raises(TranscriptionError) as e:
        provider(handler, max_retries=3).transcribe(PCM, None, final=True)
    assert len(calls) == 1 and not e.value.retryable and e.value.code == "provider_unavailable"


def test_400_message_is_safe_and_does_not_echo_body():
    with pytest.raises(TranscriptionError) as e:
        provider(lambda r: httpx.Response(422, json={"error": {"code": "unprocessable_entity_error", "message": f"secret {KEY}"}})
                 ).transcribe(PCM, None, final=True)
    assert e.value.code == "transcription_failed" and not e.value.retryable
    assert "422" in str(e.value) and "secret" not in str(e.value) and KEY not in str(e.value)


def test_malformed_json_is_a_clean_retryable_error():
    with pytest.raises(TranscriptionError) as e:
        provider(lambda r: httpx.Response(200, content=b"<html>", headers={"content-type": "text/html"}),
                 max_retries=0).transcribe(PCM, None, final=True)
    assert e.value.code == "transcription_failed" and "non-JSON" in str(e.value)


def test_over_long_audio_is_refused_not_truncated_and_never_sent():
    calls = []
    long_pcm = b"\x00\x00" * (16000 * 31)
    with pytest.raises(TranscriptionError) as e:
        provider(lambda r: calls.append(r) or httpx.Response(200, json={"transcript": "x"})).transcribe(long_pcm, None, final=True)
    assert e.value.code == "audio_too_long" and not e.value.retryable and calls == []
    # exactly 30 s is still accepted (real audio: digital silence is now refused before billing, see below)
    ok = (np.sin(np.arange(16000 * 30) / 16000 * 2 * np.pi * 220) * 8000).astype("<i2").tobytes()
    assert provider(lambda r: httpx.Response(200, json={"transcript": "x"})).transcribe(ok, None, final=True).text == "x"


def test_odd_byte_count_is_rejected():
    with pytest.raises(TranscriptionError):
        provider(lambda r: httpx.Response(200, json={})).transcribe(b"\x00\x00\x00", None, final=True)


def test_describe_states_remote_billed_and_stored_values_are_unchanged():
    p = provider(lambda r: httpx.Response(200, json={}))
    d = p.describe()
    assert (d["kind"], d["origin"], d["provider"]) == ("remote_stt", "sarvam", "sarvam")
    assert d["remote"] and d["billed"] and "billed" in d["detail"] and KEY not in str(d)


def test_get_provider_wires_settings_and_missing_key_fails_closed():
    import secondseat.live.stt as m

    class S:
        live_stt_provider, is_production = "sarvam", False
        sarvam_api_key, sarvam_stt_model, sarvam_stt_url, sarvam_language = KEY, "saaras:v4", "https://x", "te-IN"
        sarvam_mode, sarvam_timeout_s, sarvam_connect_timeout_s, sarvam_max_retries = "", 7.0, 2.0, 2
    m._providers.pop("sarvam", None)
    try:
        p = get_provider(S)
        assert (p.model, p.language, p.read_timeout_s, p.connect_timeout_s, p.max_retries) == ("saaras:v4", "te-IN", 7.0, 2.0, 2)
    finally:
        m._providers.pop("sarvam", None)
    S.sarvam_api_key = None
    assert get_provider(S) is None


def test_key_never_appears_in_errors_or_logs(caplog):
    caplog.set_level("DEBUG")
    msgs = []
    for resp in (httpx.Response(401, json={"error": KEY}), httpx.Response(500, text=KEY), httpx.Response(400, text=KEY)):
        with pytest.raises(TranscriptionError) as e:
            provider(lambda r, resp=resp: resp, max_retries=0).transcribe(PCM, None, final=True)
        msgs.append(str(e.value))
    assert not any(KEY in m for m in msgs)
    assert KEY not in caplog.text and KEY not in repr(provider(lambda r: httpx.Response(200, json={})).describe())


# ───────────── timestamps, language metadata, audio validation, health (mock HTTP only) ─────────────

def test_with_timestamps_is_requested_and_chunks_are_mapped_to_ms():
    seen = {}

    def handler(req):
        seen["body"] = req.content
        return httpx.Response(200, json={"transcript": "yabhai aidu", "language_code": "te-IN", "language_probability": 0.91,
                                         "timestamps": {"words": ["yabhai aidu"], "start_time_seconds": [0.12],
                                                        "end_time_seconds": [0.98]}})
    t = provider(handler, with_timestamps=True).transcribe(PCM, None, final=True)
    assert b'name="with_timestamps"' in seen["body"] and b"true" in seen["body"]
    assert t.language == "te-IN" and t.language_probability == 0.91
    assert t.chunks == [{"text": "yabhai aidu", "start_ms": 120, "end_ms": 980}]


def test_timestamps_are_not_requested_by_default():
    seen = {}

    def handler(req):
        seen["b"] = req.content
        return httpx.Response(200, json={"transcript": "x"})
    provider(handler).transcribe(PCM, None, True)
    assert b"with_timestamps" not in seen["b"]


def test_malformed_language_and_timestamps_are_dropped_not_invented():
    from secondseat.live.stt import sarvam_chunks
    t = provider(lambda r: httpx.Response(200, json={"transcript": "x", "language_code": "<script>", "language_probability": 7,
                                                     "timestamps": {"words": ["a", "b"], "start_time_seconds": [0.1],
                                                                    "end_time_seconds": [0.2]}})).transcribe(PCM, "en", True)
    assert t.language == "en" and t.language_probability is None and t.chunks == []
    assert sarvam_chunks({"words": ["a"], "start_time_seconds": [0.5], "end_time_seconds": [0.2]}) == []
    assert sarvam_chunks({"words": ["a"], "start_time_seconds": [0.5], "end_time_seconds": [0.75]}, offset_ms=1000) == \
        [{"text": "a", "start_ms": 1500, "end_ms": 1750}]


@pytest.mark.parametrize("pcm,reason", [(b"", "empty"), (b"\x00\x00" * 16000, "silent"), (PCM[:3200], "too_short")],
                         ids=["empty", "silent", "too_short"])
def test_empty_silent_or_tiny_audio_is_never_sent(pcm, reason):
    from secondseat.live.stt import audio_problem
    calls = []
    p = provider(lambda r: calls.append(r) or httpx.Response(200, json={"transcript": "x"}))
    assert audio_problem(pcm) == reason
    t = p.transcribe(pcm, None, final=True)
    assert t.text == "" and calls == [] and p.stats["refused"] == 1 and p.stats["requests"] == 0


def test_health_reports_counters_and_last_error_code_without_secrets():
    p = provider(lambda r: httpx.Response(429, json={"error": {"message": KEY}}), max_retries=0)
    with pytest.raises(TranscriptionError):
        p.transcribe(PCM, None, True)
    h = p.health()
    assert (h["configured"], h["ready"], h["last_error"], h["verified_live"]) == (True, True, "transcription_failed", False)
    assert h["counters"]["requests"] == 1 and h["counters"]["failed"] == 1 and h["counters"]["audio_ms"] == 1000
    assert KEY not in repr(h)


def _settings(**kw):
    base = dict(live_stt_provider="sarvam", is_production=False, sarvam_api_key=None, sarvam_stt_model="saaras:v4",
                sarvam_stt_url="https://x", sarvam_language="unknown", sarvam_batch_diarization=False)
    base.update(kw)
    return type("S", (), base)


def test_provider_health_function_states_none_missing_key_and_ready():
    import secondseat.live.stt as m
    from secondseat.live.stt import provider_health
    assert provider_health(_settings(live_stt_provider="none"))["ready"] is False
    h = provider_health(_settings())
    assert (h["configured"], h["ready"], h["streaming"]) == (False, False, False) and "SARVAM" not in str(h)
    m._providers.pop("sarvam", None)
    try:
        h = provider_health(_settings(sarvam_api_key=KEY, sarvam_batch_diarization=True))
        assert (h["configured"], h["ready"], h["batch_diarization"], h["streaming"]) == (True, True, True, False)
        assert KEY not in repr(h)
    finally:
        m._providers.pop("sarvam", None)


# ───────────── batch API with diarization (meeting uploads) ─────────────

BATCH_OUT = {"request_id": "r1", "transcript": "...", "language_code": "en-IN",
             "diarized_transcript": {"entries": [
                 {"transcript": "We launch the linen edit on Friday.", "start_time_seconds": 0.5, "end_time_seconds": 2.9, "speaker_id": "1"},
                 {"transcript": "Rohit will confirm the fabric by Monday.", "start_time_seconds": 3.4, "end_time_seconds": 6.0, "speaker_id": "0"},
                 {"transcript": "Agreed.", "start_time_seconds": 6.2, "end_time_seconds": 6.8, "speaker_id": "1"}]}}


def batch_handler(log, states=("Running", "Completed"), output=BATCH_OUT, init_status=200):
    import json
    st = list(states)

    def handler(req: httpx.Request):
        log.append((req.method, str(req.url), req.headers.get("api-subscription-key"), req.headers.get("x-ms-blob-type")))
        u = str(req.url)
        if u == "https://api.sarvam.ai/speech-to-text/job/v1":
            if init_status != 200:
                return httpx.Response(init_status, json={"error": {"message": KEY}})
            body = json.loads(req.content)
            log.append(("params", body["job_parameters"]))
            return httpx.Response(200, json={"job_id": "job-1", "job_state": "Accepted", "storage_container_type": "Azure",
                                              "job_parameters": body["job_parameters"]})
        if u.endswith("/upload-files"):
            return httpx.Response(200, json={"job_id": "job-1", "job_state": "Accepted", "storage_container_type": "Azure",
                                             "upload_urls": {"rec.wav": {"file_url": "https://blob.example/in/rec.wav?sig=1"}}})
        if u.startswith("https://blob.example/in/"):
            return httpx.Response(201)
        if u.endswith("/job-1/start"):
            return httpx.Response(200, json={"job_id": "job-1", "job_state": "Pending"})
        if u.endswith("/job-1/status"):
            s = st.pop(0) if len(st) > 1 else st[0]
            return httpx.Response(200, json={"job_id": "job-1", "job_state": s, "created_at": "", "updated_at": "",
                                             "storage_container_type": "Azure",
                                             "job_details": [{"inputs": [{"file_name": "rec.wav", "file_id": "0"}],
                                                              "outputs": [{"file_name": "0.json", "file_id": "0"}],
                                                              "state": "Success"}]})
        if u.endswith("/download-files"):
            return httpx.Response(200, json={"job_id": "job-1", "job_state": "Completed", "storage_container_type": "Azure",
                                             "download_urls": {"0.json": {"file_url": "https://blob.example/out/0.json?sig=2"}}})
        if u.startswith("https://blob.example/out/"):
            return httpx.Response(200, json=output)
        return httpx.Response(404)
    return handler


def batch(handler, **kw):
    from secondseat.live.stt import SarvamBatchClient
    kw.setdefault("sleep", lambda s: None)
    return SarvamBatchClient(KEY, "https://api.sarvam.ai", "saaras:v4", "unknown", num_speakers=2,
                             client=httpx.Client(transport=httpx.MockTransport(handler)), **kw)


def test_batch_flow_follows_the_documented_steps_and_never_sends_the_key_to_storage():
    log = []
    out = batch(batch_handler(log)).run(b"RIFF....WAVE", "rec.wav")
    assert out == BATCH_OUT
    calls = [(x[0], x[1]) for x in log if x[0] != "params"]
    assert calls == [("POST", "https://api.sarvam.ai/speech-to-text/job/v1"),
                     ("POST", "https://api.sarvam.ai/speech-to-text/job/v1/upload-files"),
                     ("PUT", "https://blob.example/in/rec.wav?sig=1"),
                     ("POST", "https://api.sarvam.ai/speech-to-text/job/v1/job-1/start"),
                     ("GET", "https://api.sarvam.ai/speech-to-text/job/v1/job-1/status"),
                     ("GET", "https://api.sarvam.ai/speech-to-text/job/v1/job-1/status"),
                     ("POST", "https://api.sarvam.ai/speech-to-text/job/v1/download-files"),
                     ("GET", "https://blob.example/out/0.json?sig=2")]
    for m, u, key, _blob in [x for x in log if x[0] != "params"]:
        assert (key == KEY) == u.startswith("https://api.sarvam.ai")  # the key goes to Sarvam only, never to storage URLs
    assert next(x for x in log if x[0] == "params")[1] == {"model": "saaras:v4", "language_code": "unknown",
                                                          "with_diarization": True, "with_timestamps": True, "num_speakers": 2}
    assert [x[3] for x in log if x[0] == "PUT"] == ["BlockBlob"]


def test_diarized_entries_become_numbered_speakers_in_order_of_first_appearance():
    from secondseat.live.stt import diarized_segments
    segs = diarized_segments(BATCH_OUT)
    assert [(s["speaker_label"], s["speaker_id"], s["start_ms"], s["end_ms"]) for s in segs] == [
        ("Speaker 1", "1", 500, 2900), ("Speaker 2", "0", 3400, 6000), ("Speaker 1", "1", 6200, 6800)]
    assert diarized_segments({"transcript": "no diarization here"}) == []
    assert diarized_segments({"diarized_transcript": {"entries": [{"transcript": "x", "start_time_seconds": "bad"}]}}) == []


def test_batch_job_failure_timeout_and_bad_key_are_errors_not_fallbacks():
    with pytest.raises(TranscriptionError) as e:
        batch(batch_handler([], states=("Failed",))).run(b"x", "rec.wav")
    assert "failed" in str(e.value)
    ticks = iter(range(0, 10_000, 100))
    with pytest.raises(TranscriptionError) as e:
        batch(batch_handler([], states=("Running",)), timeout_s=250, clock=lambda: next(ticks)).run(b"x", "rec.wav")
    assert "did not finish" in str(e.value) and e.value.retryable
    with pytest.raises(TranscriptionError) as e:
        batch(batch_handler([], init_status=403)).run(b"x", "rec.wav")
    assert e.value.code == "provider_unavailable" and KEY not in str(e.value)


def test_batch_client_only_when_sarvam_key_and_flag_are_set():
    from secondseat.live.stt import batch_client
    assert batch_client(_settings(sarvam_api_key=KEY)) is None                          # flag off
    assert batch_client(_settings(sarvam_batch_diarization=True)) is None               # no key
    assert batch_client(_settings(live_stt_provider="faster_whisper", sarvam_api_key=KEY, sarvam_batch_diarization=True)) is None
    b = batch_client(_settings(sarvam_api_key=KEY, sarvam_batch_diarization=True))
    assert b is not None and b.base == "https://api.sarvam.ai"

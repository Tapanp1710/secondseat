"""Sarvam speech-to-text provider against a MOCK HTTP transport. This proves the request shape, key handling and error
mapping only; it is not a live Sarvam test (no key was available) and says nothing about recognition quality."""
import io
import wave

import httpx
import numpy as np
import pytest

from secondseat.live.stt import SarvamProvider, TranscriptionError, get_provider

PCM = (np.sin(np.arange(16000) / 16000 * 2 * np.pi * 220) * 8000).astype("<i2").tobytes()


def provider(handler):
    return SarvamProvider("test-key-not-real", "saaras:v3", "https://api.sarvam.ai/speech-to-text", "unknown",
                          client=httpx.Client(transport=httpx.MockTransport(handler)))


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

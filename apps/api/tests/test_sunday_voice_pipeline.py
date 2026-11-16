"""End-to-end voice pipeline with a MOCKED Sarvam HTTP transport (no key exists, so nothing here is a live Sarvam call and
nothing here measures recognition quality):

  synthetic audio -> live chunk route / WAV upload -> segmenter -> SarvamProvider (httpx.MockTransport returning scripted
  Telugu-English / Hindi transcripts) -> Sunday bridge -> negotiation -> pending decision -> explicit confirmation ->
  stock and revenue change exactly once.

Speaker roles: the shopkeeper-voice verifier is tested on its own (test_sunday_speaker.py, docs/sunday/SPEAKER_EVAL.md); here
`role_for` is replaced by a scripted role sequence so this test is about transcription -> negotiation -> decision -> sale.
"""
import io
import json
import threading
import time
import wave

import httpx
import psycopg
import pytest

from test_sunday_api import _enough_stock  # noqa: F401  (autouse: tests never depend on earlier runs' stock)
from test_sunday_api import ANANYA, FOUNDER, OWNER_URL, RAVI, k, login, pid, revenue, seeded, stock
from test_sunday_meetings_live import quiet, voice

SR = 16000
KEY = "mock-key-not-real"


def wav(pcm: bytes) -> bytes:
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(pcm)
    return b.getvalue()


def speech(n: int) -> bytes:
    """n separated voiced segments (each 1.5 s, 1 s of silence between) -> n segments from the segmenter."""
    pcm = quiet(500)
    for i in range(n):
        pcm += voice(1500, f0=140 if i % 2 else 220, seed=10 + i) + quiet(1000)
    return pcm + quiet(500)


class MockSarvam:
    """Scripted Sarvam REST: the i-th request returns the i-th transcript (thread-safe; requests are counted)."""

    def __init__(self, lines, language="te-IN", fail_with=None):
        self.lines, self.language, self.fail_with = list(lines), language, fail_with
        self.requests = []
        self.lock = threading.Lock()

    def __call__(self, req: httpx.Request):
        with self.lock:
            assert req.headers["api-subscription-key"] == KEY and b"RIFF" in req.content
            self.requests.append(req)
            if self.fail_with:
                return httpx.Response(self.fail_with, json={"error": {"code": "internal_server_error", "message": "x"}})
            text = self.lines[len(self.requests) - 1]
        return httpx.Response(200, json={"request_id": f"r{len(self.requests)}", "transcript": text, "language_code": self.language,
                                         "language_probability": 0.88,
                                         "timestamps": {"words": [text], "start_time_seconds": [0.2], "end_time_seconds": [1.3]}})

    def provider(self):
        from secondseat.live.stt import SarvamProvider
        return SarvamProvider(KEY, "saaras:v4", "https://api.sarvam.ai/speech-to-text", "unknown", with_timestamps=True,
                              client=httpx.Client(transport=httpx.MockTransport(self)), sleep=lambda s: None, max_retries=0)


@pytest.fixture()
def sarvam(monkeypatch):
    from secondseat.sunday import live as L

    def use(lines, roles=None, **kw):
        mock = MockSarvam(lines, **kw)
        prov = mock.provider()
        monkeypatch.setattr(L, "get_provider", lambda settings: prov)
        if roles is not None:
            seq = list(roles)
            monkeypatch.setattr(L, "role_for", lambda profile, pcm, kind: (seq.pop(0), 0.9, "scripted role (test)"))
        return mock
    return use


def usage(cid):
    with psycopg.connect(OWNER_URL) as o:
        return o.execute("select api, source, outcome, error_code, audio_ms from sd.provider_usage where conversation_id = %s order by id",
                         (cid,)).fetchall()


def stt_meta(cid):
    with psycopg.connect(OWNER_URL) as o:
        return o.execute("""select s.provider, s.language_code, s.language_probability, s.chunks, s.speaker_id, u.text
                            from sd.utterance_stt s join sd.utterances u on u.id = s.utterance_id
                            where u.conversation_id = %s order by u.id""", (cid,)).fetchall()


def open_decisions(c, cid):
    return [d for d in c.get(f"/api/sunday/b/kirana/conversations/{cid}").json()["decisions"]
            if d["status"] in ("pending", "deferred", "needs_clarification")]


def confirm_exactly_once(c, d, product_id, qty, total):
    s0, r0 = stock(product_id), revenue()
    key = k()
    out = c.post(f"/api/sunday/b/kirana/decisions/{d['id']}/confirm", json={"idempotency_key": key, "expected_version": d["version"]})
    assert out.status_code == 200, out.text
    assert out.json()["decision"]["status"] == "confirmed" and out.json()["order"]["total_paise"] == total
    assert stock(product_id) == s0 - qty and revenue() == r0 + total
    replay = c.post(f"/api/sunday/b/kirana/decisions/{d['id']}/confirm", json={"idempotency_key": key, "expected_version": d["version"]})
    assert replay.status_code == 200 and replay.json()["replayed"] is True
    other = c.post(f"/api/sunday/b/kirana/decisions/{d['id']}/confirm", json={"idempotency_key": k(), "expected_version": d["version"]})
    assert other.status_code == 409
    assert stock(product_id) == s0 - qty and revenue() == r0 + total  # exactly once


TELUGU_ENGLISH = ["1 kg potatoes ivvandi", "aravai rupayalu", "yabhai?", "yabhai aidu", "sare", "ok, deal"]
ROLES = ["customer", "shopkeeper", "customer", "shopkeeper", "customer", "shopkeeper"]


@seeded
def test_live_chunks_telugu_english_through_sarvam_to_a_confirmed_sale(app, sarvam):
    mock = sarvam(TELUGU_ENGLISH, roles=ROLES)
    c = login(app, RAVI)
    pot = pid(c, "Potatoes")
    s0, r0 = stock(pot["id"]), revenue()
    conv = c.post("/api/sunday/b/kirana/conversations", json={"kind": "counter", "consent": True}).json()
    sid = c.post(f"/api/sunday/b/kirana/conversations/{conv['id']}/live", json={"consent": True}).json()["stream_id"]
    pcm = speech(len(TELUGU_ENGLISH))
    chunk = SR  # 500 ms of PCM16
    for i in range(0, len(pcm), chunk):
        r = c.post(f"/api/sunday/b/kirana/conversations/{conv['id']}/live/{sid}/chunks?seq={i // chunk}&offset_ms={i // chunk * 500}",
                   content=pcm[i:i + chunk], headers={"content-type": "application/octet-stream"})
        assert r.status_code == 200, r.text
    c.post(f"/api/sunday/b/kirana/conversations/{conv['id']}/live/{sid}/stop")
    deadline, ev = time.time() + 30, {"events": []}
    while time.time() < deadline:
        ev = c.get(f"/api/sunday/b/kirana/conversations/{conv['id']}/live/{sid}/events?after=0&wait_ms=500").json()
        if ev["pending_jobs"] == 0 and sum(e["type"] == "final" for e in ev["events"]) >= len(TELUGU_ENGLISH):
            break
    finals = [e for e in ev["events"] if e["type"] == "final"]
    assert [e["text"] for e in finals] == TELUGU_ENGLISH
    assert all(e["language"] == "te-IN" and e["language_probability"] == 0.88 for e in finals)
    assert len(mock.requests) == len(TELUGU_ENGLISH)  # one billed request per final segment, none for partials
    full = c.get(f"/api/sunday/b/kirana/conversations/{conv['id']}").json()
    assert [u["text"] for u in full["utterances"]] == TELUGU_ENGLISH
    assert all(u["transcript_origin"] == "sarvam" for u in full["utterances"])
    # language + absolute chunk timestamps stored beside each utterance; usage recorded per request
    meta = stt_meta(conv["id"])
    assert len(meta) == 6 and all(m[0] == "sarvam" and m[1] == "te-IN" and float(m[2]) == 0.88 for m in meta)
    starts = [u["start_ms"] for u in full["utterances"]]
    assert [m[3][0]["start_ms"] for m in meta] == [s + 200 for s in starts]
    rows = usage(conv["id"])
    assert len(rows) == 6 and all(r[:3] == ("rest", "live", "ok") and r[4] > 1000 for r in rows)
    # agreement is a pending decision; nothing has been sold yet
    t = full["transactions"][0]
    assert (t["state"], t["qty_milli"], t["agreed_price_paise"], t["agreed_total_paise"]) == ("AGREED", 1000, 5500, 5500)
    ds = open_decisions(c, conv["id"])
    assert len(ds) == 1 and ds[0]["status"] == "pending"
    p = ds[0]["proposal"]
    assert (p["product_id"], p["qty_milli"], p["unit_price_paise"], p["total_paise"]) == (pot["id"], 1000, 5500, 5500)
    assert stock(pot["id"]) == s0 and revenue() == r0
    confirm_exactly_once(c, ds[0], pot["id"], 1000, 5500)
    assert c.get(f"/api/sunday/b/kirana/conversations/{conv['id']}").json()["transactions"][0]["state"] == "COMPLETED"


HINDI = ["ek kilo pyaaz dena", "pachaas rupaye", "chaalis", "paintalis", "theek hai"]


@seeded
def test_wav_upload_hindi_through_sarvam_to_a_confirmed_sale(app, sarvam):
    mock = sarvam(HINDI, roles=["customer", "shopkeeper", "customer", "shopkeeper", "customer"], language="hi-IN")
    c = login(app, RAVI)
    oni = pid(c, "Onions")
    s0, r0 = stock(oni["id"]), revenue()
    conv = c.post("/api/sunday/b/kirana/conversations", json={"kind": "counter", "consent": True}).json()
    r = c.post(f"/api/sunday/b/kirana/conversations/{conv['id']}/upload", content=wav(speech(len(HINDI))),
               headers={"content-type": "application/octet-stream"})
    assert r.status_code == 200, r.text
    assert [u["text"] for u in r.json()["utterances"]] == HINDI and len(mock.requests) == len(HINDI)
    assert [m[1] for m in stt_meta(conv["id"])] == ["hi-IN"] * len(HINDI)
    assert [x[:3] for x in usage(conv["id"])] == [("rest", "upload", "ok")] * len(HINDI)
    ds = open_decisions(c, conv["id"])
    assert len(ds) == 1
    p = ds[0]["proposal"]
    assert (p["product_id"], p["qty_milli"], p["unit_price_paise"], p["total_paise"]) == (oni["id"], 1000, 4500, 4500)
    assert stock(oni["id"]) == s0 and revenue() == r0  # agreement is not completion
    confirm_exactly_once(c, ds[0], oni["id"], 1000, 4500)


@seeded
def test_silent_upload_is_refused_before_any_billed_request(app, sarvam):
    mock = sarvam(["should never be used"])
    c = login(app, RAVI)
    conv = c.post("/api/sunday/b/kirana/conversations", json={"kind": "counter", "consent": True}).json()
    r = c.post(f"/api/sunday/b/kirana/conversations/{conv['id']}/upload", content=wav(quiet(3000)),
               headers={"content-type": "application/octet-stream"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "no_speech"
    assert mock.requests == [] and usage(conv["id"]) == []


@seeded
def test_sarvam_failure_is_an_error_never_a_silent_fallback(app, sarvam):
    mock = sarvam(["unused"], fail_with=500)
    c = login(app, RAVI)
    pot = pid(c, "Potatoes")
    s0, r0 = stock(pot["id"]), revenue()
    conv = c.post("/api/sunday/b/kirana/conversations", json={"kind": "counter", "consent": True}).json()
    r = c.post(f"/api/sunday/b/kirana/conversations/{conv['id']}/upload", content=wav(speech(2)),
               headers={"content-type": "application/octet-stream"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "stt_failed"
    assert len(mock.requests) == 1  # stopped at the first failure (max_retries=0 here)
    full = c.get(f"/api/sunday/b/kirana/conversations/{conv['id']}").json()
    assert full["utterances"] == [] and full["decisions"] == []
    assert [x[2:4] for x in usage(conv["id"])] == [("failed", "transcription_failed")]
    assert stock(pot["id"]) == s0 and revenue() == r0


BATCH_OUT = {"request_id": "b1", "transcript": "...", "language_code": "en-IN", "diarized_transcript": {"entries": [
    {"transcript": "We've decided to launch the linen edit on Friday.", "start_time_seconds": 0.4, "end_time_seconds": 2.1, "speaker_id": "0"},
    {"transcript": "Rohit will confirm the fabric shipment by Monday.", "start_time_seconds": 3.0, "end_time_seconds": 4.6, "speaker_id": "1"},
    {"transcript": "Sounds good.", "start_time_seconds": 5.0, "end_time_seconds": 5.6, "speaker_id": "0"}]}}


def _batch_mock(calls):
    def handler(req):
        u = str(req.url)
        calls.append((req.method, u, req.headers.get("api-subscription-key")))
        if u.endswith("/job/v1"):
            return httpx.Response(200, json={"job_id": "j1", "job_state": "Accepted"})
        if u.endswith("/upload-files"):
            name = json.loads(req.content)["files"][0]
            return httpx.Response(200, json={"job_id": "j1", "upload_urls": {name: {"file_url": "https://blob.example/in"}}})
        if u == "https://blob.example/in":
            return httpx.Response(201)
        if u.endswith("/start"):
            return httpx.Response(200, json={"job_id": "j1", "job_state": "Pending"})
        if u.endswith("/status"):
            return httpx.Response(200, json={"job_id": "j1", "job_state": "Completed",
                                             "job_details": [{"outputs": [{"file_name": "0.json", "file_id": "0"}]}]})
        if u.endswith("/download-files"):
            return httpx.Response(200, json={"job_id": "j1", "download_urls": {"0.json": {"file_url": "https://blob.example/out"}}})
        if u == "https://blob.example/out":
            return httpx.Response(200, json=BATCH_OUT)
        return httpx.Response(404)
    return handler


@seeded
def test_meeting_upload_with_batch_diarization_labels_speakers_without_names(app, sarvam, monkeypatch):
    from secondseat.live.stt import SarvamBatchClient
    from secondseat.sunday import live as L
    rest = sarvam(["the REST path must not be used for a diarized meeting upload"])
    calls = []
    bc = SarvamBatchClient(KEY, "https://api.sarvam.ai", "saaras:v4", "unknown", client=httpx.Client(transport=httpx.MockTransport(_batch_mock(calls))),
                           sleep=lambda s: None)
    monkeypatch.setattr(L, "batch_client", lambda settings: bc)
    c = login(app, ANANYA)
    m = c.post("/api/sunday/b/wovenwhale/conversations", json={"kind": "meeting", "title": "Diarized upload", "consent": True}).json()
    r = c.post(f"/api/sunday/b/wovenwhale/conversations/{m['id']}/upload", content=wav(speech(3)),
               headers={"content-type": "application/octet-stream"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["diarized"] and body["speakers"] == ["Speaker 1", "Speaker 2"] and rest.requests == []
    us = body["utterances"]
    assert [(u["speaker_label"], u["speaker_role"], u["start_ms"]) for u in us] == [
        ("Speaker 1", "participant", 400), ("Speaker 2", "participant", 3000), ("Speaker 1", "participant", 5000)]
    assert all(u["transcript_origin"] == "upload" for u in us)
    assert [x[4] for x in stt_meta(m["id"])] == ["0", "1", "0"]
    assert [x[:3] for x in usage(m["id"])] == [("batch", "upload", "ok")]
    assert all((key == KEY) == u.startswith("https://api.sarvam.ai") for _, u, key in calls)
    full = c.get(f"/api/sunday/b/wovenwhale/conversations/{m['id']}").json()
    assert full["transactions"] == [] and full["decisions"] == []  # meetings never make sales


@seeded
def test_provider_health_and_usage_routes_leak_nothing(app, sarvam):
    sarvam(["x"])
    c = login(app, FOUNDER)
    h = c.get("/api/sunday/live/provider/health")
    assert h.status_code == 200 and "provider" in h.json() and h.json()["verified_live"] is False
    assert KEY not in h.text and "api-subscription-key" not in h.text
    from fastapi.testclient import TestClient
    assert TestClient(app).get("/api/sunday/live/provider/health").status_code == 401
    u = c.get("/api/sunday/b/kirana/live/usage?days=7")
    assert u.status_code == 200 and all(set(i) == {"provider", "api", "requests", "audio_seconds", "failures"} for i in u.json()["items"])
    assert login(app, ANANYA).get("/api/sunday/b/kirana/live/usage").status_code == 404

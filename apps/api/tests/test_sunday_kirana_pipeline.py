"""Kirana ambient pipeline, server side, end to end on the test database (Sarvam MOCKED with httpx.MockTransport; no key,
nothing here is a live Sarvam call or a measure of recognition quality).

Covers: audio chunk / upload validation (size, alignment, media type, sample rate, sample width, duration, malformed
audio), silence never reaching the provider, every speech segment kept whoever spoke, unknown speakers staying unknown
when no shopkeeper voice is enrolled, provider failure producing no fabricated utterance, Sunday never emitting speech
during capture, and decisions created only for agreements (with utterance evidence), never for inquiry, live haggling or
walk-away, with stock and revenue unchanged until the owner confirms.
"""
import io
import time
import wave

import numpy as np
import pytest

from test_sunday_api import _enough_stock  # noqa: F401  (autouse: tests never depend on earlier runs' stock)
from test_sunday_api import RAVI, counter, k, login, open_decisions, pid, revenue, seeded, stock
from test_sunday_meetings_live import quiet, voice
from test_sunday_voice_pipeline import sarvam, speech, usage  # noqa: F401  (sarvam is a fixture)

SR = 16000
BASE = "/api/sunday/b/kirana/conversations"
# what a capture stream may emit: transcripts, analysis results and status. Nothing that makes Sunday speak.
CAPTURE_EVENTS = {"state", "partial", "final", "no_speech", "gap", "error", "transaction", "decision", "conversation_state"}


def wav(pcm: bytes, rate: int = SR, width: int = 2, channels: int = 1) -> bytes:
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(channels); w.setsampwidth(width); w.setframerate(rate); w.writeframes(pcm)
    return b.getvalue()


def resample(pcm: bytes, rate: int) -> bytes:
    x = np.frombuffer(pcm, dtype="<i2").astype(np.float64)
    n = int(len(x) * rate / SR)
    return np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype("<i2").tobytes()


def new_counter(c):
    return c.post(BASE, json={"kind": "counter", "consent": True}).json()["id"]


def stream_all(c, cid, pcm, expect_finals, timeout=30):
    sid = c.post(f"{BASE}/{cid}/live", json={"consent": True}).json()["stream_id"]
    chunk = SR  # 500 ms of PCM16
    for i in range(0, len(pcm), chunk):
        r = c.post(f"{BASE}/{cid}/live/{sid}/chunks?seq={i // chunk}&offset_ms={i // chunk * 500}", content=pcm[i:i + chunk],
                   headers={"content-type": "application/octet-stream"})
        assert r.status_code == 200, r.text
    c.post(f"{BASE}/{cid}/live/{sid}/stop")
    deadline, ev = time.time() + timeout, {"events": []}
    while time.time() < deadline:
        ev = c.get(f"{BASE}/{cid}/live/{sid}/events?after=0&wait_ms=500").json()
        if ev["pending_jobs"] == 0 and (sum(e["type"] == "final" for e in ev["events"]) >= expect_finals or ev["state"] == "stopped"):
            break
    return sid, ev["events"]


# ───────────── chunk and upload validation ─────────────

@seeded
def test_live_chunks_are_validated_before_anything_is_processed(app, sarvam):
    mock = sarvam(["never used"])
    c = login(app, RAVI)
    cid = new_counter(c)
    sid = c.post(f"{BASE}/{cid}/live", json={"consent": True}).json()["stream_id"]
    url = f"{BASE}/{cid}/live/{sid}/chunks"
    octet = {"content-type": "application/octet-stream"}
    odd = c.post(f"{url}?seq=0&offset_ms=0", content=b"\x00" * 3201, headers=octet)
    assert odd.status_code == 422 and odd.json()["error"]["code"] == "invalid_chunk"  # half a PCM16 sample
    empty = c.post(f"{url}?seq=0&offset_ms=0", content=b"", headers=octet)
    assert empty.status_code == 422
    big = c.post(f"{url}?seq=0&offset_ms=0", content=b"\x00" * 64002, headers=octet)
    assert big.status_code == 413  # more than 2 s of 16 kHz PCM16
    assert c.post(f"{url}?seq=0&offset_ms=0", content=b"\x00" * 3200, headers={"content-type": "text/plain"}).status_code == 415
    assert c.post(f"{url}?seq=-1&offset_ms=0", content=b"\x00" * 3200, headers=octet).status_code == 422
    ok = c.post(f"{url}?seq=0&offset_ms=0", content=quiet(100), headers=octet).json()
    assert ok["ack"]["status"] == "accepted"
    assert c.post(f"{url}?seq=0&offset_ms=0", content=quiet(100), headers=octet).json()["ack"]["status"] == "duplicate"
    c.post(f"{BASE}/{cid}/live/{sid}/stop")
    assert mock.requests == []
    assert c.get(f"{BASE}/{cid}").json()["utterances"] == []


@seeded
@pytest.mark.parametrize("body,status,code", [
    (b"not a wav at all", 422, "invalid_audio"),
    (b"RIFF\x24\x00\x00\x00WAVEfmt ", 422, "invalid_audio"),                     # truncated header
    (wav(b"\x80" * 16000, rate=SR, width=1), 422, "invalid_audio"),              # 8-bit samples
    (wav(quiet(500), rate=96000), 422, "invalid_audio"),                         # sample rate above 48 kHz
    (wav(b"\x00" * 8000 * 2 * 301, rate=8000), 413, "too_long"),                 # 301 s
], ids=["garbage", "truncated_header", "8bit", "96khz", "301s"])
def test_malformed_or_out_of_range_uploads_are_refused_and_nothing_is_sent(app, sarvam, body, status, code):
    mock = sarvam(["never used"])
    c = login(app, RAVI)
    cid = new_counter(c)
    r = c.post(f"{BASE}/{cid}/upload", content=body, headers={"content-type": "application/octet-stream"})
    assert r.status_code == status and r.json()["error"]["code"] == code, r.text
    assert mock.requests == [] and usage(cid) == []
    assert c.get(f"{BASE}/{cid}").json()["utterances"] == []


@seeded
def test_8khz_stereo_upload_is_resampled_and_every_segment_is_transcribed(app, sarvam):
    lines = ["1 kg tomatoes", "35 rupees", "30?", "ok 30"]
    mock = sarvam(lines, roles=["customer", "shopkeeper", "customer", "shopkeeper"], language="en-IN")
    c = login(app, RAVI)
    cid = new_counter(c)
    mono = resample(speech(len(lines)), 8000)
    stereo = np.repeat(np.frombuffer(mono, dtype="<i2"), 2).tobytes()
    r = c.post(f"{BASE}/{cid}/upload", content=wav(stereo, rate=8000, channels=2), headers={"content-type": "application/octet-stream"})
    assert r.status_code == 200, r.text
    assert [u["text"] for u in r.json()["utterances"]] == lines and len(mock.requests) == len(lines)
    t = c.get(f"{BASE}/{cid}").json()["transactions"][0]
    assert (t["state"], t["qty_milli"], t["agreed_price_paise"], t["agreed_total_paise"]) == ("AGREED", 1000, 3000, 3000)


# ───────────── silence, speakers, provider failure, Sunday never speaks ─────────────

@seeded
def test_live_silence_is_never_sent_and_creates_nothing(app, sarvam):
    mock = sarvam(["never used"])
    c = login(app, RAVI)
    cid = new_counter(c)
    _, events = stream_all(c, cid, quiet(4000), expect_finals=0, timeout=5)
    assert mock.requests == [] and usage(cid) == []
    full = c.get(f"{BASE}/{cid}").json()
    assert full["utterances"] == [] and full["transactions"] == [] and full["decisions"] == []
    assert {e["type"] for e in events} <= CAPTURE_EVENTS


@seeded
def test_without_an_enrolled_voice_every_speaker_stays_unknown_and_no_speech_is_dropped(app, sarvam, monkeypatch):
    from secondseat.sunday import live as L
    lines = ["oka kilo uppu", "iravai aidu", "sare"]
    mock = sarvam(lines)  # roles NOT scripted: the real role_for decides
    monkeypatch.setattr(L, "_profile", lambda conn, business_id: None)
    c = login(app, RAVI)
    salt = pid(c, "Salt")
    s0, r0 = stock(salt["id"]), revenue()
    cid = new_counter(c)
    _, events = stream_all(c, cid, speech(len(lines)), expect_finals=len(lines))
    assert len(mock.requests) == len(lines)
    us = c.get(f"{BASE}/{cid}").json()["utterances"]
    assert [u["text"] for u in us] == lines  # every segment kept, whoever spoke
    assert all(u["speaker_role"] == "unknown" and u["speaker_label"] == "Unknown (no shopkeeper voice enrolled)"
               and u["speaker_confidence"] < 0.6 for u in us)
    assert {e["type"] for e in events} <= CAPTURE_EVENTS  # transcripts and analysis only: Sunday never speaks
    ds = open_decisions(c, cid)
    # unidentified voices may still reach an agreement, but only as a low-confidence proposal a human must confirm
    assert len(ds) == 1 and ds[0]["confidence"] <= 0.5 and any("speaker" in x for x in ds[0]["uncertainty"])
    assert stock(salt["id"]) == s0 and revenue() == r0


def test_role_for_never_guesses_the_shopkeeper():
    from secondseat.sunday import live as L
    from secondseat.sunday import speaker as SPK
    pcm_shop = voice(4000, f0=120, seed=1)
    profile = SPK.enrol([pcm_shop])
    assert L.role_for(None, pcm_shop, "counter")[0] == "unknown"
    assert L.role_for(profile, quiet(1500), "counter")[0] == "unknown"  # silence is not a voice
    other = L.role_for(profile, voice(2000, f0=230, seed=7), "counter")
    assert other[0] in ("customer", "unknown")
    assert L.role_for(profile, pcm_shop, "meeting")[0] == "participant"


@seeded
def test_live_provider_failure_creates_no_utterance_and_reports_an_error(app, sarvam):
    mock = sarvam(["unused"], fail_with=500)
    c = login(app, RAVI)
    cid = new_counter(c)
    _, events = stream_all(c, cid, speech(2), expect_finals=0, timeout=10)
    assert mock.requests  # the audio was attempted, and it failed
    assert any(e["type"] == "error" for e in events) and not any(e["type"] == "final" for e in events)
    full = c.get(f"{BASE}/{cid}").json()
    assert full["utterances"] == [] and full["transactions"] == [] and full["decisions"] == []
    assert all(x[2] == "failed" for x in usage(cid))


# ───────────── decisions only for agreements ─────────────

@seeded
def test_live_haggling_creates_no_decision_and_agreement_creates_one_with_evidence(app):
    c = login(app, RAVI)
    oni = pid(c, "Onions")
    s0, r0 = stock(oni["id"]), revenue()
    cid, last = counter(c, [("customer", "do kilo pyaaz"), ("shopkeeper", "nabbe rupaye"), ("customer", "assi")])
    assert open_decisions(c, cid) == [] and last["transactions"][0]["state"] == "NEGOTIATING"
    cid2, last = counter(c, [("customer", "do kilo pyaaz"), ("shopkeeper", "nabbe rupaye"), ("customer", "assi"),
                             ("shopkeeper", "theek hai, assi")])
    t = last["transactions"][0]
    assert (t["state"], t["qty_milli"], t["agreed_total_paise"]) == ("AGREED", 2000, 8000)
    ds = open_decisions(c, cid2)
    assert len(ds) == 1 and ds[0]["status"] == "pending"
    ids = {u["id"] for u in c.get(f"{BASE}/{cid2}").json()["utterances"]}
    ev = {e["utterance_id"] for e in ds[0]["evidence"]}
    assert ev and ev <= ids and max(ids) in ev  # the accepting turn is part of the evidence
    assert any(e["speaker_role"] == "customer" for e in ds[0]["evidence"])  # the customer's offer is evidence too
    assert stock(oni["id"]) == s0 and revenue() == r0  # agreement is not a sale


@seeded
@pytest.mark.parametrize("lines", [
    [("customer", "bhaiya chawal hai?"), ("shopkeeper", "haan hai"), ("customer", "achha, baad mein aata hu")],  # inquiry
    [("customer", "do kilo pyaaz"), ("shopkeeper", "nabbe rupaye"), ("customer", "bahut mehnga hai, rehne do")],  # walk-away
    [("customer", "1 kg ginger"), ("shopkeeper", "160 rupees"), ("customer", "140 ki ivvandi"),
     ("shopkeeper", "kudaradu sir, 160 ey"), ("customer", "vaddu le")],                                         # refusal + leave
    [("customer", "paneer hai?"), ("shopkeeper", "nahi hai, khatam")],                                          # out of stock
], ids=["inquiry", "walk_away", "refusal_then_leave", "out_of_stock"])
def test_inquiry_walkaway_and_stock_out_never_create_a_decision(app, lines):
    c = login(app, RAVI)
    r0 = revenue()
    cid, last = counter(c, lines, end=True)
    assert last["decisions"] == [] and open_decisions(c, cid) == []
    assert all(t["state"] in ("PENDING", "CANCELLED") for t in last["transactions"])
    assert revenue() == r0


@seeded
def test_one_acceptance_of_two_quoted_products_proposes_both_and_sells_nothing(app):
    c = login(app, RAVI)
    pot, oni = pid(c, "Potatoes"), pid(c, "Onions")
    s0, r0 = (stock(pot["id"]), stock(oni["id"])), revenue()
    cid, last = counter(c, [("customer", "1 kg aloo and 1 kg onions"), ("shopkeeper", "aloo 40, onions 45"), ("customer", "ok done")])
    got = sorted((t["product_id"], t["state"], t["agreed_total_paise"]) for t in last["transactions"])
    assert got == sorted([(pot["id"], "AGREED", 4000), (oni["id"], "AGREED", 4500)])
    ds = open_decisions(c, cid)
    assert sorted(d["proposal"]["product_id"] for d in ds) == sorted([pot["id"], oni["id"]])
    assert all(d["status"] == "pending" and d["evidence"] for d in ds)
    assert (stock(pot["id"]), stock(oni["id"])) == s0 and revenue() == r0

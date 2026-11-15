"""Sunday: WovenWhale meetings (typed transcript, WAV upload, analysis, memory), shopkeeper voice enrolment, and the live
audio bridge into the counter pipeline. Speech recognition here is the labelled development adapter (scripted text, NOT
recognition of the audio); the audio itself is synthetic."""
import io
import os
import time
import uuid
import wave
from pathlib import Path

import numpy as np
import pytest

from test_sunday_api import ANANYA, FOUNDER, RAVI, k, login, seeded

SR = 16000
FIXTURE = Path(__file__).resolve().parents[1] / "secondseat" / "sunday" / "fixtures" / "wovenwhale_meeting.txt"


def voice(ms, f0=140.0, amp=0.25, seed=0):
    """A synthetic voiced signal shaped like speech: glottal harmonics through formant peaks with syllable dips (the speaker
    verifier needs a vocal-tract shape; pure harmonics are not voice-like). Low f0 = the 'shopkeeper' voice, high = another."""
    from test_sunday_speaker import _voice
    formants = (650, 1150, 2500) if f0 < 180 else (850, 1700, 3100)
    pcm = np.frombuffer(_voice(f0, formants, ms / 1000, seed), dtype="<i2").astype(np.float64)
    return (pcm / max(1.0, np.max(np.abs(pcm))) * amp * 32767).astype("<i2").tobytes()


def quiet(ms):
    return np.zeros(SR * ms // 1000, dtype="<i2").tobytes()


def wav(pcm: bytes, rate=SR) -> bytes:
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(pcm)
    return b.getvalue()


@pytest.fixture()
def dev_stt(monkeypatch):
    from secondseat.live.stt import DevFixtureProvider
    from secondseat.sunday import live as L

    def use(lines):
        prov = DevFixtureProvider(lines)
        monkeypatch.setattr(L, "get_provider", lambda settings: prov)
        return prov
    return use


@seeded
def test_wovenwhale_meeting_transcript_analysis_and_memory(app):
    c = login(app, ANANYA)
    m = c.post("/api/sunday/b/wovenwhale/conversations", json={"kind": "meeting", "title": "Weekly merchandising", "consent": True}).json()
    lines = [l for l in FIXTURE.read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")]
    for line in lines:
        speaker, text = line.split(":", 1)
        r = c.post(f"/api/sunday/b/wovenwhale/conversations/{m['id']}/utterances",
                   json={"text": text.strip(), "speaker_role": "participant", "speaker_label": speaker.strip(), "client_key": k()})
        assert r.status_code == 200, r.text
    conv = c.get(f"/api/sunday/b/wovenwhale/conversations/{m['id']}").json()
    assert len(conv["utterances"]) == len(lines) and conv["transactions"] == [] and conv["decisions"] == []  # meetings never make sales
    ins = c.post(f"/api/sunday/b/wovenwhale/conversations/{m['id']}/analyse").json()
    assert ins["analysed"] and ins["summary"] and ins["decisions"] and ins["action_items"]
    assert any("1,899" in d["text"] or "1899" in d["text"] for d in ins["decisions"])
    assert all(a["utterance_id"] for a in ins["action_items"]) and any(a["owner"] for a in ins["action_items"])
    again = c.post(f"/api/sunday/b/wovenwhale/conversations/{m['id']}/analyse").json()  # re-analysis replaces, never duplicates
    assert len(again["decisions"]) == len(ins["decisions"]) and len(again["action_items"]) == len(ins["action_items"])
    hits = c.get("/api/sunday/b/wovenwhale/memory", params={"q": "linen"}).json()["items"]
    assert hits and all(h["conversation_id"] for h in hits)
    # isolation: the Kirana owner cannot read WovenWhale's meeting or its memory
    r = login(app, RAVI)
    assert r.get(f"/api/sunday/b/wovenwhale/conversations/{m['id']}").status_code == 404
    assert r.get(f"/api/sunday/b/kirana/conversations/{m['id']}").status_code == 404
    assert r.get("/api/sunday/b/kirana/memory", params={"q": "linen kurta"}).json()["items"] == []


@seeded
def test_meeting_wav_upload_goes_through_the_stt_provider_and_is_labelled(app, dev_stt):
    dev_stt(["We've decided to launch the linen edit on Friday.", "Rohit will confirm the fabric shipment by Monday."])
    c = login(app, ANANYA)
    m = c.post("/api/sunday/b/wovenwhale/conversations", json={"kind": "meeting", "title": "Upload test", "consent": True}).json()
    audio = wav(quiet(500) + voice(1500) + quiet(1000) + voice(1500, f0=210) + quiet(1000))
    r = c.post(f"/api/sunday/b/wovenwhale/conversations/{m['id']}/upload", content=audio, headers={"content-type": "application/octet-stream"})
    assert r.status_code == 200, r.text
    us = r.json()["utterances"]
    assert [u["text"] for u in us] == ["We've decided to launch the linen edit on Friday.", "Rohit will confirm the fabric shipment by Monday."]
    assert all(u["transcript_origin"] == "dev_fixture" for u in us)  # never presented as speech recognition
    ins = c.post(f"/api/sunday/b/wovenwhale/conversations/{m['id']}/analyse").json()
    assert ins["decisions"] and ins["action_items"]
    bad = c.post(f"/api/sunday/b/wovenwhale/conversations/{m['id']}/upload", content=b"not a wav", headers={"content-type": "application/octet-stream"})
    assert bad.status_code == 422


@seeded
def test_upload_without_a_transcription_provider_fails_closed(app, monkeypatch):
    from secondseat.sunday import live as L
    monkeypatch.setattr(L, "get_provider", lambda settings: None)
    c = login(app, ANANYA)
    m = c.post("/api/sunday/b/wovenwhale/conversations", json={"kind": "meeting", "consent": True}).json()
    r = c.post(f"/api/sunday/b/wovenwhale/conversations/{m['id']}/upload", content=wav(voice(1500)), headers={"content-type": "application/octet-stream"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "stt_unavailable"
    assert c.get(f"/api/sunday/b/wovenwhale/conversations/{m['id']}").json()["utterances"] == []


@seeded
def test_shopkeeper_voice_enrolment_is_owner_only_stores_no_audio_and_verifies(app):
    import psycopg
    from test_sunday_api import OWNER_URL
    c = login(app, RAVI)
    assert c.post("/api/sunday/b/kirana/speaker/enrol", content=voice(1000), headers={"content-type": "application/octet-stream"}).status_code == 422
    s = c.post("/api/sunday/b/kirana/speaker/enrol", content=voice(5000, f0=120, seed=1), headers={"content-type": "application/octet-stream"}).json()
    assert s["enrolled"] and "not authentication" in s["note"]
    same = c.post("/api/sunday/b/kirana/speaker/verify", content=voice(3000, f0=120, seed=2), headers={"content-type": "application/octet-stream"}).json()
    other = c.post("/api/sunday/b/kirana/speaker/verify", content=voice(3000, f0=240, seed=3), headers={"content-type": "application/octet-stream"}).json()
    assert same["score"] > other["score"] and other["decision"] != "match"
    with psycopg.connect(OWNER_URL) as o:
        cols = {r[0] for r in o.execute("select column_name from information_schema.columns where table_schema='sd' and data_type='bytea'")}
    assert cols == set()  # no audio is stored anywhere in Sunday
    assert login(app, ANANYA).post("/api/sunday/b/kirana/speaker/enrol", content=voice(5000),
                                   headers={"content-type": "application/octet-stream"}).status_code == 404


@seeded
def test_live_counter_audio_reaches_the_negotiation_pipeline_with_voice_based_roles(app, dev_stt):
    """Audio → segmenter → (dev) transcript → speaker role from the enrolled voice → negotiation → pending decision."""
    dev_stt(["I need one kg of onions for 40 rupees", "It is 45", "Okay 45"])
    c = login(app, FOUNDER)
    c.post("/api/sunday/b/kirana/speaker/enrol", content=voice(5000, f0=120, seed=1), headers={"content-type": "application/octet-stream"})
    conv = c.post("/api/sunday/b/kirana/conversations", json={"kind": "counter", "consent": True}).json()
    assert c.post(f"/api/sunday/b/kirana/conversations/{conv['id']}/live", json={"consent": False}).status_code == 422
    sid = c.post(f"/api/sunday/b/kirana/conversations/{conv['id']}/live", json={"consent": True}).json()["stream_id"]
    pcm = quiet(500) + voice(1500, f0=240, seed=5) + quiet(1000) + voice(1500, f0=120, seed=6) + quiet(1000) + voice(1500, f0=240, seed=7) + quiet(1500)
    for i in range(0, len(pcm), SR):
        r = c.post(f"/api/sunday/b/kirana/conversations/{conv['id']}/live/{sid}/chunks?seq={i // SR}&offset_ms={i // SR * 500}",
                   content=pcm[i:i + SR], headers={"content-type": "application/octet-stream"})
        assert r.status_code == 200, r.text
    c.post(f"/api/sunday/b/kirana/conversations/{conv['id']}/live/{sid}/stop")
    deadline = time.time() + 15
    while time.time() < deadline:
        ev = c.get(f"/api/sunday/b/kirana/conversations/{conv['id']}/live/{sid}/events?after=0&wait_ms=500").json()
        if ev["pending_jobs"] == 0 and sum(e["type"] == "final" for e in ev["events"]) >= 3:
            break
    full = c.get(f"/api/sunday/b/kirana/conversations/{conv['id']}").json()
    roles = [u["speaker_role"] for u in full["utterances"]]
    assert [u["text"] for u in full["utterances"]] == ["I need one kg of onions for 40 rupees", "It is 45", "Okay 45"]
    assert all(u["transcript_origin"] == "dev_fixture" for u in full["utterances"])
    assert roles[1] == "shopkeeper" and roles[0] != "shopkeeper"  # the enrolled voice, and a clearly different one
    # whoever accepted, nothing executes by itself: the outcome is a decision, or nothing
    assert all(d["status"] in ("pending", "deferred", "needs_clarification") for d in full["decisions"])
    # another business's member can't drive this stream
    assert login(app, ANANYA).get(f"/api/sunday/b/kirana/conversations/{conv['id']}/live/{sid}/events").status_code == 404

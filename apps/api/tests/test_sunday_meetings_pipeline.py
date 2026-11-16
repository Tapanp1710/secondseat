"""WovenWhale meetings end to end on the server: audio validation (format, size, duration, empty, silent, corrupt,
truncated), failed transcription never producing a transcript or summary, timestamps, speaker labels (diarization or
unknown, never names), Sarvam batch diarization (MOCKED: no key, no network), live meeting chunks, IST meeting-date
deadlines, searchable meeting history (keyword / person / date), and source-linked /ask answers.

Speech recognition here is the development adapter (scripted text) except test_faster_whisper_local_upload, which runs
the real local faster-whisper model on speech synthesised by Windows SAPI (skipped where either is unavailable)."""
import glob
import io
import os
import subprocess
import sys
import time
import wave
from datetime import timedelta
from pathlib import Path

import numpy as np
import psycopg
import pytest

from test_sunday_api import ANANYA, OWNER_URL, RAVI, k, login, seeded
from test_sunday_meetings_intel import CREATED, analyse, make, purge  # noqa: F401  (CREATED/_cleanup purge meetings)
from test_sunday_meetings_intel import _cleanup  # noqa: F401  autouse fixture: leaves no meetings behind
from test_sunday_meetings_live import quiet, voice, wav

SR = 16000
OCTET = {"content-type": "application/octet-stream"}


class CountingDev:
    """The development adapter, counting requests: invalid audio must never reach a transcriber."""

    def __init__(self, lines, fail_at=None, empty=False):
        from secondseat.live.stt import DevFixtureProvider
        self.inner, self.calls, self.fail_at, self.empty = DevFixtureProvider(lines), 0, fail_at, empty
        self.name, self.kind, self.origin = self.inner.name, self.inner.kind, self.inner.origin

    def ready(self):
        return True, ""

    def describe(self):
        return self.inner.describe()

    def transcribe(self, pcm, language, final, **kw):
        from secondseat.live.stt import Transcript, TranscriptionError
        self.calls += 1
        if self.fail_at is not None and self.calls >= self.fail_at:
            raise TranscriptionError("provider_unavailable", "down")
        if self.empty:
            return Transcript(text="", language="en", confidence=None)
        return self.inner.transcribe(pcm, language, final, **kw)


@pytest.fixture()
def stt(monkeypatch):
    from secondseat.sunday import live as L

    def use(lines=("We've decided to launch the linen edit on Friday.",), **kw):
        prov = CountingDev(list(lines), **kw)
        monkeypatch.setattr(L, "get_provider", lambda settings: prov)
        return prov
    return use


def meeting(c, title="Pipeline"):
    m = c.post("/api/sunday/b/wovenwhale/conversations", json={"kind": "meeting", "title": title, "consent": True}).json()
    CREATED.append(m["id"])
    return m["id"]


def utterances(c, cid):
    return c.get(f"/api/sunday/b/wovenwhale/conversations/{cid}").json()["utterances"]


def assert_nothing_fabricated(c, cid):
    assert utterances(c, cid) == []
    ins = analyse(c, "wovenwhale", cid)
    assert not ins["analysed"] and ins["summary"] == [] and ins["decisions"] == [] and ins["action_items"] == []


def raw_wav(pcm, rate=SR, ch=1, width=2):
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(ch); w.setsampwidth(width); w.setframerate(rate); w.writeframes(pcm)
    return b.getvalue()


SPEECH = voice(1500)
BAD_AUDIO = {
    "not_wav": (b"this is not audio at all", 422, "invalid_audio"),
    "mp3_bytes": (b"ID3\x03\x00" + b"\x00" * 2000, 422, "invalid_audio"),
    "riff_garbage": (b"RIFF" + b"\x00" * 200, 422, "invalid_audio"),
    "header_only_truncated": (raw_wav(SPEECH)[:30], 422, "invalid_audio"),
    "8_bit": (raw_wav(b"\x80" * 32000, width=1), 422, "invalid_audio"),
    "three_channels": (raw_wav(SPEECH * 3, ch=3), 422, "invalid_audio"),
    "96_khz": (raw_wav(SPEECH, rate=96000), 422, "invalid_audio"),
    "too_long": (raw_wav(np.zeros(8000 * 301, dtype="<i2").tobytes(), rate=8000), 413, "too_long"),
    "empty": (raw_wav(b""), 422, "no_speech"),
    "silent": (raw_wav(quiet(4000)), 422, "no_speech"),
    "one_byte_of_data": (raw_wav(b"") + b"\x01", 422, "no_speech"),
}


@seeded
@pytest.mark.parametrize("case", list(BAD_AUDIO))
def test_bad_audio_is_refused_with_a_clear_error_and_nothing_is_transcribed(app, stt, case):
    prov = stt()
    c = login(app, ANANYA)
    cid = meeting(c)
    data, status, code = BAD_AUDIO[case]
    r = c.post(f"/api/sunday/b/wovenwhale/conversations/{cid}/upload", content=data, headers=OCTET)
    assert (r.status_code, r.json()["error"]["code"]) == (status, code), r.text
    assert prov.calls == 0  # refused before any transcription request
    assert_nothing_fabricated(c, cid)


@seeded
def test_wrong_media_type_and_oversized_body_are_refused(app, stt):
    prov = stt()
    c = login(app, ANANYA)
    cid = meeting(c)
    r = c.post(f"/api/sunday/b/wovenwhale/conversations/{cid}/upload", content=raw_wav(SPEECH), headers={"content-type": "audio/mpeg"})
    assert (r.status_code, r.json()["error"]["code"]) == (415, "unsupported_media_type")
    r = c.post(f"/api/sunday/b/wovenwhale/conversations/{cid}/upload", content=b"\x00" * (25 * 1024 * 1024 + 1), headers=OCTET)
    assert (r.status_code, r.json()["error"]["code"]) == (413, "too_large")
    assert prov.calls == 0
    assert_nothing_fabricated(c, cid)


@seeded
@pytest.mark.parametrize("cut", [1, 3])
def test_truncated_wav_decodes_its_complete_frames_instead_of_a_500(app, stt, cut):
    """Regression: a WAV cut mid-sample (odd data length) or a stereo WAV cut mid-frame raised ValueError -> HTTP 500."""
    stt(["We've decided to launch the linen edit on Friday."])
    c = login(app, ANANYA)
    cid = meeting(c)
    stereo = np.repeat(np.frombuffer(quiet(300) + voice(1500) + quiet(800), dtype="<i2"), 2).tobytes()
    data = raw_wav(stereo, ch=2)[:-cut]
    r = c.post(f"/api/sunday/b/wovenwhale/conversations/{cid}/upload", content=data, headers=OCTET)
    assert r.status_code == 200, r.text
    assert [u["text"] for u in r.json()["utterances"]] == ["We've decided to launch the linen edit on Friday."]


@seeded
def test_failed_transcription_adds_no_transcript_and_no_summary(app, stt):
    c = login(app, ANANYA)
    audio = wav(quiet(500) + voice(1500) + quiet(1000) + voice(1500, f0=210) + quiet(1000))
    stt(fail_at=1)
    cid = meeting(c)
    r = c.post(f"/api/sunday/b/wovenwhale/conversations/{cid}/upload", content=audio, headers=OCTET)
    assert (r.status_code, r.json()["error"]["code"]) == (503, "stt_failed")
    assert_nothing_fabricated(c, cid)
    # the provider hears nothing in any segment: no utterance, nothing to summarise
    stt(empty=True)
    cid = meeting(c)
    r = c.post(f"/api/sunday/b/wovenwhale/conversations/{cid}/upload", content=audio, headers=OCTET)
    assert r.status_code == 200 and r.json()["utterances"] == []
    assert_nothing_fabricated(c, cid)
    # failing part-way keeps only what was really transcribed; nothing is invented for the failed segment
    stt(["I'll send the revised quote tomorrow.", "never transcribed"], fail_at=2)
    cid = meeting(c)
    r = c.post(f"/api/sunday/b/wovenwhale/conversations/{cid}/upload", content=audio, headers=OCTET)
    assert r.status_code == 503
    assert [u["text"] for u in utterances(c, cid)] == ["I'll send the revised quote tomorrow."]


@seeded
def test_upload_timestamps_speakers_and_idempotency(app, stt):
    stt(["I'll send the revised quote tomorrow.", "We've decided to keep the kurta at 1899.", "Priya, can you share the lookbook by Friday?"])
    c = login(app, ANANYA)
    cid = meeting(c)
    audio = wav(quiet(500) + voice(1500) + quiet(1000) + voice(1500, f0=210) + quiet(1000) + voice(1200, seed=4) + quiet(1000))
    r = c.post(f"/api/sunday/b/wovenwhale/conversations/{cid}/upload", content=audio, headers=OCTET)
    assert r.status_code == 200, r.text
    us = utterances(c, cid)
    assert len(us) == 3
    starts = [u["start_ms"] for u in us]
    assert starts == sorted(starts) and all(u["start_ms"] < u["end_ms"] for u in us)
    assert all(a["end_ms"] <= b["start_ms"] for a, b in zip(us, us[1:]))       # segments never overlap
    for u, true_start in zip(us, (500, 3000, 5500)):                          # where the speech really is in the file
        assert abs(u["start_ms"] - true_start) <= 300, (u["start_ms"], true_start)
    assert {(u["speaker_role"], u["speaker_label"]) for u in us} == {("participant", "Unknown speaker")}  # never a guessed name
    ins = analyse(c, "wovenwhale", cid)
    quote = next(a for a in ins["action_items"] if "revised quote" in a["text"])
    assert quote["owner"] is None and quote["speaker"] == "Unknown speaker"   # an unknown speaker owns nothing
    assert next(a for a in ins["action_items"] if "lookbook" in a["text"])["owner"] == "Priya"  # stated by name
    again = c.post(f"/api/sunday/b/wovenwhale/conversations/{cid}/upload", content=audio, headers=OCTET)
    assert again.status_code == 200 and len(utterances(c, cid)) == 3          # the same recording adds nothing


class FakeBatch:
    model = "saarika:v2.5"

    def __init__(self, out=None, fail=False):
        self.out, self.fail = out, fail

    def run(self, wav_bytes, name):
        from secondseat.live.stt import TranscriptionError
        if self.fail:
            raise TranscriptionError("http_500", "batch job failed")
        return self.out


class FakeSarvam:
    name, kind, origin, model = "sarvam", "remote_stt", "sarvam", "saarika:v2.5"

    def ready(self):
        return True, ""

    def describe(self):
        return {"provider": "sarvam", "kind": "remote_stt", "origin": "sarvam", "ready": True, "detail": "mocked in tests"}

    def transcribe(self, *a, **kw):  # pragma: no cover - the diarized path never calls it
        raise AssertionError("realtime transcription must not be used for a diarized upload")


@seeded
def test_diarized_upload_labels_speakers_by_number_only_sarvam_mocked(app, monkeypatch):
    from secondseat.sunday import live as L
    entries = [{"speaker_id": "0", "transcript": "We've decided to move the kurta price to 1999.", "start_time_seconds": 0.5, "end_time_seconds": 3.0},
               {"speaker_id": "1", "transcript": "I'll send the mill the revised order by Thursday.", "start_time_seconds": 3.4, "end_time_seconds": 6.1},
               {"speaker_id": "0", "transcript": "Rohit, can you confirm the shipment date?", "start_time_seconds": 6.5, "end_time_seconds": 8.0},
               {"speaker_id": "1", "transcript": "", "start_time_seconds": 8.2, "end_time_seconds": 8.4}]
    monkeypatch.setattr(L, "get_provider", lambda settings: FakeSarvam())
    monkeypatch.setattr(L, "batch_client", lambda settings: FakeBatch({"diarized_transcript": {"entries": entries}, "language_code": "en-IN"}))
    c = login(app, ANANYA)
    cid = meeting(c, "Diarized")
    r = c.post(f"/api/sunday/b/wovenwhale/conversations/{cid}/upload", content=wav(quiet(300) + voice(8000) + quiet(500)), headers=OCTET)
    assert r.status_code == 200, r.text
    assert r.json()["diarized"] and r.json()["speakers"] == ["Speaker 1", "Speaker 2"]
    us = utterances(c, cid)
    assert [(u["speaker_label"], u["start_ms"], u["end_ms"]) for u in us] == [
        ("Speaker 1", 500, 3000), ("Speaker 2", 3400, 6100), ("Speaker 1", 6500, 8000)]  # the empty entry is dropped
    assert all(u["speaker_role"] == "participant" and u["speaker_confidence"] == 0.4 for u in us)
    ins = analyse(c, "wovenwhale", cid)
    po = next(a for a in ins["action_items"] if "revised order" in a["text"])
    assert (po["owner"], po["owner_evidence"]) == ("Speaker 2", "speaker")    # a diarization label, never a person's name
    assert next(a for a in ins["action_items"] if "shipment date" in a["text"])["owner"] == "Rohit"  # named in the request
    # no diarized transcript, or a failed batch job: an error, nothing added
    for batch, status, code in ((FakeBatch({"transcript": "flat text, no speakers"}), 502, "no_diarization"),
                                (FakeBatch(fail=True), 503, "stt_failed")):
        monkeypatch.setattr(L, "batch_client", lambda settings, b=batch: b)
        cid2 = meeting(c, "Diarized fail")
        r = c.post(f"/api/sunday/b/wovenwhale/conversations/{cid2}/upload", content=wav(quiet(300) + voice(4000) + quiet(500)), headers=OCTET)
        assert (r.status_code, r.json()["error"]["code"]) == (status, code)
        assert_nothing_fabricated(c, cid2)


@seeded
def test_live_meeting_chunks_are_unknown_speaker_with_increasing_timestamps(app, stt):
    stt(["We've decided to launch on Friday.", "I'll book the photographer tomorrow."])
    c = login(app, ANANYA)
    cid = meeting(c, "Live")
    sid = c.post(f"/api/sunday/b/wovenwhale/conversations/{cid}/live", json={"consent": True}).json()["stream_id"]
    pcm = quiet(500) + voice(1500) + quiet(1000) + voice(1500, f0=210) + quiet(1500)
    for i in range(0, len(pcm), SR):
        r = c.post(f"/api/sunday/b/wovenwhale/conversations/{cid}/live/{sid}/chunks?seq={i // SR}&offset_ms={i // SR * 500}",
                   content=pcm[i:i + SR], headers=OCTET)
        assert r.status_code == 200, r.text
    c.post(f"/api/sunday/b/wovenwhale/conversations/{cid}/live/{sid}/stop")
    deadline = time.time() + 15
    while time.time() < deadline:
        ev = c.get(f"/api/sunday/b/wovenwhale/conversations/{cid}/live/{sid}/events?after=0&wait_ms=500").json()
        if ev["pending_jobs"] == 0 and sum(e["type"] == "final" for e in ev["events"]) >= 2:
            break
    full = c.get(f"/api/sunday/b/wovenwhale/conversations/{cid}").json()
    us = full["utterances"]
    assert [u["text"] for u in us] == ["We've decided to launch on Friday.", "I'll book the photographer tomorrow."]
    assert {(u["speaker_role"], u["speaker_label"]) for u in us} == {("participant", "Unknown speaker")}
    assert us[0]["start_ms"] < us[0]["end_ms"] <= us[1]["start_ms"] < us[1]["end_ms"]
    assert abs(us[0]["start_ms"] - 500) <= 300 and abs(us[1]["start_ms"] - 3000) <= 300
    assert full["transactions"] == [] and full["decisions"] == []            # a meeting never becomes a sale
    ins = analyse(c, "wovenwhale", cid)
    assert ins["decisions"] and next(a for a in ins["action_items"] if "photographer" in a["text"])["owner"] is None


@seeded
def test_deadlines_resolve_against_the_ist_meeting_date(app):
    """20:00 UTC on Thursday 5 March is 01:30 IST on Friday 6 March: 'by Friday' is the NEXT Friday, 'tomorrow' Saturday."""
    c = login(app, ANANYA)
    cid = make(c, "wovenwhale", "Late night", [("Sam", "I'll send the report by Friday."), ("Sam", "I'll book the venue tomorrow.")],
               "2026-03-05T20:00:00+00:00")
    due = {a["text"]: a["due"] for a in analyse(c, "wovenwhale", cid)["action_items"]}
    assert due == {"I'll send the report by Friday.": "2026-03-13", "I'll book the venue tomorrow.": "2026-03-07"}


@seeded
def test_meeting_history_search_by_keyword_person_and_date(app):
    c, kr = login(app, ANANYA), login(app, RAVI)
    a = make(c, "wovenwhale", "Launch sync", [("Priya", "I will draft the zardozi launch email by Wednesday."),
                                              ("Rohit", "The zardozi fabric shipment is confirmed.")], "2026-11-16T05:00:00+00:00")
    b = make(c, "wovenwhale", "Pricing sync", [("Ananya", "We've decided to price the zardozi stole at 2499."),
                                               ("Rohit", "I'll update the zardozi price list tomorrow.")], "2026-11-17T20:00:00+00:00")
    analyse(c, "wovenwhale", a)
    analyse(c, "wovenwhale", b)

    def search(q, client=c, biz="wovenwhale"):
        return [h for h in client.get(f"/api/sunday/b/{biz}/memory", params={"q": q}).json()["items"] if h["conversation_id"] in (a, b)]

    kw = search("zardozi")
    assert {h["conversation_id"] for h in kw} == {a, b} and all("zardozi" in h["text"].lower() for h in kw)
    # person: Priya's commitment does not contain her name; it is found by its owner / speaker
    priya = search("Priya")
    assert any(h["kind"] == "action_item" and "launch email" in h["text"] for h in priya)
    assert all(h["conversation_id"] == a for h in priya)
    # date: the IST meeting date (b started 20:00 UTC on the 17th = the 18th in IST)
    assert {h["conversation_id"] for h in search("2026-11-16")} == {a}
    assert {h["conversation_id"] for h in search("2026-11-18")} == {b}
    assert search("2026-11-17") == []
    on_date = search("zardozi price 2026-11-18")
    assert on_date and {h["conversation_id"] for h in on_date} == {b}
    assert search("Priya", client=kr, biz="kirana") == [] and search("2026-11-16", client=kr, biz="kirana") == []


def _set_started(cid, ts_sql):
    with psycopg.connect(OWNER_URL) as o:
        o.execute(f"update sd.conversations set started_at = {ts_sql} where id = %s", (cid,))


@seeded
def test_ask_answers_previous_meeting_decisions_with_sources(app):
    c = login(app, ANANYA)
    old = make(c, "wovenwhale", "Older sync", [("Ananya", "We've decided to stock the indigo dupatta."),
                                               ("Rohit", "I'll call the dye house tomorrow.")], "2026-11-01T05:00:00+00:00")
    new = make(c, "wovenwhale", "Newest sync", [("Ananya", "For the gift boxes, we've decided to use kraft paper packaging."),
                                                ("Rohit", "The kraft paper supplier can't deliver in time."),
                                                ("Ananya", "Okay, scrap that. We're going with the printed cardboard boxes.")],
               "2026-11-01T06:00:00+00:00")
    analyse(c, "wovenwhale", old)
    _set_started(old, "now() - interval '2 days'")
    _set_started(new, "now()")  # the latest meeting of this business
    ins = analyse(c, "wovenwhale", new)
    ids = {d["text"]: d for d in ins["decisions"]}
    assert list(ids) == ["We're going with the printed cardboard boxes."]   # the withdrawn decision is not stored
    r = c.post("/api/sunday/b/wovenwhale/ask", json={"question": "What did we decide in the previous meeting?"}).json()
    assert r["intent"] == "meeting_question", r
    assert "printed cardboard boxes" in r["answer"] and "kraft paper packaging" not in r["answer"]
    assert "indigo dupatta" not in r["answer"]                                 # an older meeting is not "the previous meeting"
    cites = {(e.get("type") or e.get("kind"), str(e.get("id"))) for e in r["evidence"]}
    assert any(str(new) == i for _, i in cites)                               # source-linked to the meeting


def _overdue_meeting(c):
    from datetime import datetime, timezone
    from secondseat.sunday.core import ist_date
    cid = make(c, "wovenwhale", "Overdue check", [("Rohit", "I'll send the vendor list tomorrow.")], "2026-01-05T05:00:00+00:00")
    _set_started(cid, "now() - interval '10 days'")
    ins = analyse(c, "wovenwhale", cid)
    meeting_day = ist_date(datetime.now(timezone.utc) - timedelta(days=10))
    assert ins["action_items"][0]["due"] == (meeting_day + timedelta(days=1)).isoformat()   # overdue by ~9 days
    return cid


@seeded
def test_overdue_meeting_actions_are_listed_and_answered_with_sources(app):
    c = login(app, ANANYA)
    cid = _overdue_meeting(c)
    mine = [i for i in c.get("/api/sunday/b/wovenwhale/actions/open").json()["items"] if i["source"]["conversation_id"] == cid]
    assert len(mine) == 1 and mine[0]["overdue"] and mine[0]["days_overdue"] >= 8 and mine[0]["owner"] == "Rohit"
    assert mine[0]["source"]["utterance_id"] and mine[0]["source"]["title"] == "Overdue check"
    r = c.post("/api/sunday/b/wovenwhale/ask", json={"question": "Which action items are overdue?"}).json()
    assert r["intent"] == "meeting_question" and "overdue" in r["answer"], r
    assert any(f["label"] == "overdue action items" and f["value"] >= 1 for f in r["figures"]), r["figures"]


@seeded
@pytest.mark.xfail(strict=True, reason="reasoning.py (AI agent's file): _CUES['meeting_question'] has no cue for 'task(s)' or "
                   "'overdue', so 'Which tasks are overdue?' scores 0 for every intent and is answered as 'unknown' (generic "
                   "help text, no evidence) although overdue meeting actions exist. 'Which action items are overdue?' works.")
def test_ask_which_tasks_are_overdue(app):
    c = login(app, ANANYA)
    _overdue_meeting(c)
    r = c.post("/api/sunday/b/wovenwhale/ask", json={"question": "Which tasks are overdue?"}).json()
    assert r["intent"] != "unknown" and "vendor list" in r["answer"], r


@seeded
@pytest.mark.xfail(strict=True, reason="reasoning.py (AI agent's file): _meeting() drops only a fixed stop list before a memory "
                   "keyword search; 'previous' (also 'latest', 'recent') is not in it, so when ANY older meeting output contains "
                   "the word, 'What did we decide in the previous meeting?' answers from that keyword hit instead of the latest "
                   "meeting.")
def test_ask_previous_meeting_is_not_hijacked_by_the_word_previous(app):
    c = login(app, ANANYA)
    old = make(c, "wovenwhale", "Older supplier sync", [("Ananya", "We've decided to keep the previous dye supplier.")],
               "2026-11-01T05:00:00+00:00")
    new = make(c, "wovenwhale", "Latest sync", [("Ananya", "We've decided to launch the velvet edit in January.")],
               "2026-11-01T06:00:00+00:00")
    analyse(c, "wovenwhale", old)
    analyse(c, "wovenwhale", new)
    _set_started(old, "now() - interval '2 days'")
    _set_started(new, "now()")
    r = c.post("/api/sunday/b/wovenwhale/ask", json={"question": "What did we decide in the previous meeting?"}).json()
    assert "velvet edit" in r["answer"] and "dye supplier" not in r["answer"], r["answer"]


def _sapi_wav(path: Path, sentences: list[str]) -> bool:
    if sys.platform != "win32":
        return False
    ssml_text = " ".join(f"{s} <break time='1500ms'/>" for s in sentences)
    ps = ("Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
          "$f = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, "
          "[System.Speech.AudioFormat.AudioChannel]::Mono); "
          f"$s.SetOutputToWaveFile('{path}', $f); $s.SpeakSsml(\"<speak version='1.0' xml:lang='en-US'>{ssml_text}</speak>\"); $s.Dispose()")
    try:
        subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True, capture_output=True, timeout=60)
    except Exception:
        return False
    return path.exists() and path.stat().st_size > 10000


def _whisper_snapshot() -> str | None:
    pat = os.path.join(os.path.expanduser("~"), ".cache", "huggingface", "hub", "models--Systran--faster-whisper-tiny.en", "snapshots", "*")
    snaps = [p for p in glob.glob(pat) if os.path.exists(os.path.join(p, "model.bin"))]
    return snaps[0] if snaps else None


@seeded
def test_faster_whisper_local_upload_real_recognition_of_synthetic_speech(app, monkeypatch, tmp_path):
    pytest.importorskip("faster_whisper")
    snap = _whisper_snapshot()
    if not snap:
        pytest.skip("faster-whisper tiny.en model is not cached locally (no download in tests)")
    path = tmp_path / "meeting.wav"
    if not _sapi_wav(path, ["We have decided to launch the linen collection on Friday.", "I will send the price list tomorrow."]):
        pytest.skip("Windows SAPI speech synthesis is not available")
    from secondseat.live.stt import FasterWhisperProvider
    from secondseat.sunday import live as L
    prov = FasterWhisperProvider(snap)
    monkeypatch.setattr(L, "get_provider", lambda settings: prov)
    c = login(app, ANANYA)
    cid = meeting(c, "Whisper local")
    r = c.post(f"/api/sunday/b/wovenwhale/conversations/{cid}/upload", content=path.read_bytes(), headers=OCTET)
    assert r.status_code == 200, r.text
    us = utterances(c, cid)
    text = " ".join(u["text"] for u in us).lower()
    assert "decided" in text and "linen" in text and "price list" in text, text
    assert all(u["transcript_origin"] == "upload" and u["speaker_label"] == "Unknown speaker" for u in us)
    starts = [u["start_ms"] for u in us]
    assert starts == sorted(starts)
    ins = analyse(c, "wovenwhale", cid)
    assert any("linen" in d["text"].lower() for d in ins["decisions"])
    assert all(a["owner"] is None for a in ins["action_items"])               # unknown speaker: no owner

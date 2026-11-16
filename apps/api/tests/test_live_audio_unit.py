"""Live audio units (no database): the voice-activity segmenter, chunk sequencing, duplicates, out-of-order delivery, gaps,
pause/stop flushing, provider failure handling and in-memory retention. Deterministic synthetic PCM, no real speech."""
import time

import numpy as np
import pytest

from secondseat.errors import ApiError
from secondseat.live.audio import SAMPLE_RATE, Segmenter, SegmenterConfig, pcm16_to_float
from secondseat.live.streams import MAX_HOLD, LiveManager
from secondseat.live.stt import DevFixtureProvider, Transcript, TranscriptionError, TranscriptionProvider


def tone(ms, amp=0.3, f=220.0):
    t = np.arange(SAMPLE_RATE * ms // 1000) / SAMPLE_RATE
    return (np.sin(2 * np.pi * f * t) * amp * 32767).astype("<i2").tobytes()


def silence(ms, amp=0.0):
    n = SAMPLE_RATE * ms // 1000
    x = np.random.default_rng(1).normal(0, amp, n) if amp else np.zeros(n)
    return (x * 32767).astype("<i2").tobytes()


def chunks(pcm, ms=500):
    step = SAMPLE_RATE * ms // 1000 * 2
    return [pcm[i:i + step] for i in range(0, len(pcm), step)]


def utterances(*spans):
    """silence/speech pattern, e.g. (500, 1500, 1000) = 0.5 s silence, 1.5 s speech, 1 s silence …"""
    out = b""
    for i, ms in enumerate(spans):
        out += tone(ms) if i % 2 else silence(ms, 0.001)
    return out


# ───────────── segmenter ─────────────

def test_pcm_conversion_rejects_odd_lengths():
    assert pcm16_to_float(b"\x00\x40")[0] == pytest.approx(0.5)
    with pytest.raises(ValueError):
        pcm16_to_float(b"\x00")


def test_segmenter_finds_speech_with_audio_timeline_offsets():
    seg = Segmenter()
    out = []
    for c in chunks(utterances(1000, 1200, 1000, 800, 1000)):
        out += seg.feed(c)
    finals = [s for s in out if s.final]
    assert [s.index for s in finals] == [0, 1]
    # start includes ≤ 200 ms pre-roll before the detected onset at 1000 ms; end is end of speech (+ ≤ 100 ms)
    assert 780 <= finals[0].start_ms <= 1000 and 2200 <= finals[0].end_ms <= 2320
    assert 2980 <= finals[1].start_ms <= 3200 and 3000 <= finals[1].end_ms <= 4120
    assert all(len(s.pcm) % 2 == 0 for s in finals)


def test_segmenter_ignores_short_noise_and_quiet_background():
    seg = Segmenter()
    out = []
    for c in chunks(silence(800, 0.002) + tone(100) + silence(1500, 0.002)):
        out += seg.feed(c)
    assert [s for s in out if s.final] == []


def test_segmenter_forces_a_final_at_max_length_and_emits_partials():
    seg = Segmenter(SegmenterConfig(max_segment_ms=3000, partial_every_ms=1000, partial_min_ms=500))
    out = []
    for c in chunks(silence(300) + tone(7000) + silence(1000)):
        out += seg.feed(c)
    finals = [s for s in out if s.final]
    partials = [s for s in out if not s.final]
    assert len(finals) >= 2 and all(s.end_ms - s.start_ms <= 3100 for s in finals)
    assert partials and all(p.index in {f.index for f in finals} for p in partials)


def test_a_gap_closes_the_open_segment_and_advances_the_timeline():
    seg = Segmenter()
    out = []
    for c in chunks(silence(500) + tone(1000)):
        out += seg.feed(c)
    out += seg.gap(2000)
    assert [s.final for s in out if s.final] == [True]
    assert seg.position == SAMPLE_RATE * 3500 // 1000
    assert seg.buffered_bytes() == 0


# ───────────── stream manager ─────────────

class Recorder:
    def __init__(self):
        self.finals = []

    def __call__(self, st, seg, tr, meta):
        self.finals.append((seg.index, seg.start_ms, seg.end_ms, tr.text))
        return [{"type": "final", "text": tr.text, **meta}]


def mk(provider=None, persist=None):
    m = LiveManager(persist=persist or Recorder())
    st = m.create(session_id="s", user_id="u", user_email="e", source_kind="microphone", speaker_policy="unknown",
                  provider=provider or DevFixtureProvider(["one two three", "four five six", "seven eight nine"]), language="en")
    return m, st


def send(m, st, cs, order=None, start_seq=0, off0=None):
    acks = []
    order = order if order is not None else range(len(cs))
    base = start_seq * 500 if off0 is None else off0
    for i in order:
        acks.append(m.receive(st, start_seq + i, base + i * 500, cs[i]))
    return acks


def wait_idle(m, st):
    m.events_after(st, 10**9, wait_ms=5000, until_idle=True)


def test_in_order_and_out_of_order_delivery_give_the_same_transcript():
    audio = chunks(utterances(500, 1500, 1000, 1500, 1000))
    m1, a = mk()
    send(m1, a, audio)
    m1.stop(a)
    wait_idle(m1, a)
    m2, b = mk()
    order = list(range(len(audio)))
    order[1], order[2], order[4], order[5] = order[2], order[1], order[5], order[4]
    acks = send(m2, b, audio, order)
    m2.stop(b)
    wait_idle(m2, b)
    assert m1.persist.finals == m2.persist.finals and len(m1.persist.finals) == 2
    assert {x["status"] for x in acks} == {"accepted", "held"}
    assert b.counters["missing"] == 0


def test_duplicate_chunks_are_acknowledged_and_never_reprocessed():
    audio = chunks(utterances(500, 1500, 1000))
    m, st = mk()
    send(m, st, audio)
    again = send(m, st, audio)  # a client retry after a lost response
    assert {x["status"] for x in again} == {"duplicate"}
    m.stop(st)
    wait_idle(m, st)
    assert len(m.persist.finals) == 1 and st.counters["duplicate"] == len(audio)


def test_a_lost_chunk_is_reported_as_a_gap_and_never_invented():
    audio = chunks(utterances(500, 1500, 1000, 1500, 1000) + silence(500 * (MAX_HOLD + 2)))
    m, st = mk()
    acks = send(m, st, audio, [i for i in range(len(audio)) if i != 3])
    assert any(a["status"] == "held" for a in acks)
    m.stop(st)
    wait_idle(m, st)
    gaps = [e for e in st.events if e["type"] == "gap"]
    assert gaps and gaps[0]["from_seq"] == 3 and gaps[0]["missing"] == 1 and st.counters["missing"] == 1


def test_reconnection_resumes_from_expected_seq():
    audio = chunks(utterances(500, 1500, 1000))
    m, st = mk()
    send(m, st, audio[:3])
    assert st.expected_seq == 3
    # the client reconnects, asks where to resume and resends everything it is unsure about
    acks = [m.receive(st, i, i * 500, audio[i]) for i in range(1, len(audio))]
    assert [a["status"] for a in acks[:2]] == ["duplicate", "duplicate"] and acks[2]["status"] == "accepted"


def test_pause_flushes_and_rejects_audio_and_resume_continues_on_the_timeline():
    m, st = mk()
    send(m, st, chunks(silence(500) + tone(1500)))
    m.pause(st)
    with pytest.raises(ApiError) as e:
        m.receive(st, 4, 2000, tone(500))
    assert e.value.detail["code"] == "stream_paused"
    wait_idle(m, st)
    assert len(m.persist.finals) == 1  # speech heard before the pause is still transcribed
    m.resume(st)
    # after a 10 s pause the browser's offsets jump: the timeline advances, nothing is stitched across the pause
    before = st.segmenter.position
    send(m, st, chunks(silence(500) + tone(1500) + silence(1000)), start_seq=st.expected_seq, off0=12000)
    m.stop(st)
    wait_idle(m, st)
    assert len(m.persist.finals) == 2
    assert st.counters["missing"] == 0  # a pause is not lost audio
    second = m.persist.finals[1]
    assert second[1] >= 12000 and st.segmenter.position - before >= SAMPLE_RATE * 10  # the jump was applied via gap()


def test_retention_no_audio_is_held_after_stop():
    m, st = mk()
    send(m, st, chunks(silence(500) + tone(3000)))
    m.stop(st)
    wait_idle(m, st)
    assert m.status(st)["buffered_audio_bytes"] == 0 and st.held == {} and st.pending_jobs == 0
    with pytest.raises(ApiError):
        m.receive(st, 99, 99999, tone(100))


class Flaky(TranscriptionProvider):
    name, kind, origin = "flaky", "local_stt", "live_stt"

    def __init__(self, fail_codes):
        self.fail_codes, self.calls = list(fail_codes), 0

    def transcribe(self, pcm, language, final, **_):
        self.calls += 1
        if self.fail_codes:
            code = self.fail_codes.pop(0)
            if code:
                raise TranscriptionError(code, "boom", retryable=(code == "transcription_failed"))
        return Transcript("hello there", "en", 0.9)


def test_a_retryable_transcription_error_is_retried_once():
    m, st = mk(provider=Flaky(["transcription_failed", None]))
    send(m, st, chunks(utterances(500, 1500, 1000)))
    m.stop(st)
    wait_idle(m, st)
    assert [f[3] for f in m.persist.finals] == ["hello there"] and st.counters["failed"] == 0


def test_provider_failure_discards_the_segment_and_stops_the_stream():
    m, st = mk(provider=Flaky(["provider_unavailable"] * 5))
    # The transcription thread may stop the stream while chunks are still arriving; the later chunks are then refused
    # with 409 stream_stopped (correct: the browser stops sending). Which chunk that happens on depends on thread timing.
    for i, c in enumerate(chunks(utterances(500, 1500, 1000, 1500, 1000))):
        try:
            m.receive(st, i, i * 500, c)
        except ApiError as e:
            assert e.status_code == 409 and e.detail["code"] == "stream_stopped"
            break
    wait_idle(m, st)
    assert st.state == "stopped" and st.stop_reason == "provider_failed"
    assert m.persist.finals == [] and m.status(st)["buffered_audio_bytes"] == 0
    assert {"provider_unavailable", "provider_failed"} <= {e.get("code") for e in st.events if e["type"] == "error"}


def test_invalid_chunks_are_rejected():
    m, st = mk()
    for bad in (b"", b"\x00", b"\x00" * 64002):
        with pytest.raises(ApiError):
            m.receive(st, 0, 0, bad)



def test_a_chunk_far_ahead_is_accepted_and_everything_before_it_is_reported_lost():
    """After a long outage the browser drops its oldest audio; the server must not wedge on the hole."""
    m, st = mk()
    send(m, st, chunks(silence(1000)))
    ack = m.receive(st, 500, 250_000, tone(500))
    assert ack["status"] == "accepted" and st.expected_seq == 501 and st.held == {}
    gap = [e for e in st.events if e["type"] == "gap"][-1]
    assert gap["from_seq"] == 2 and gap["to_seq"] == 499 and st.counters["missing"] == 498
    m.stop(st)


class Slow(TranscriptionProvider):
    name, kind, origin = "slow", "local_stt", "live_stt"

    def __init__(self):
        import threading
        self.release = threading.Event()

    def transcribe(self, pcm, language, final, **_):
        self.release.wait(5)
        return Transcript("ok", "en", None)


def test_the_transcription_queue_is_bounded_when_stt_falls_behind():
    from secondseat.live.streams import MAX_QUEUED_JOBS
    prov = Slow()
    m, st = mk(provider=prov)
    send(m, st, chunks(utterances(500, *([800, 800] * (MAX_QUEUED_JOBS + 6)))))
    assert st.pending_jobs <= MAX_QUEUED_JOBS
    assert st.counters.get("overflow", 0) >= 1
    assert any(e["type"] == "error" and e["code"] == "transcription_backlog" for e in st.events)
    queued = m.status(st)["buffered_audio_bytes"]
    assert 0 < queued <= (MAX_QUEUED_JOBS + 1) * 16000 * 2 + 64000 * 17  # queued audio is counted, and bounded
    prov.release.set()
    m.stop(st)
    wait_idle(m, st)
    assert st.pending_jobs == 0 and m.status(st)["buffered_audio_bytes"] == 0


def test_paused_streams_do_not_hold_capacity_and_expire(monkeypatch):
    from secondseat.live import streams as S
    m, st = mk()
    m.pause(st)
    assert m.active_count() == 0  # a paused stream does not block another capture
    other = m.create(session_id="s2", user_id="u", user_email="e", source_kind="microphone", speaker_policy="unknown",
                     provider=DevFixtureProvider(["x"]), language="en", max_active=1)
    with pytest.raises(ApiError) as e:  # capacity is checked atomically with registration
        m.create(session_id="s3", user_id="u", user_email="e", source_kind="microphone", speaker_policy="unknown",
                 provider=DevFixtureProvider(["x"]), language="en", max_active=1)
    assert e.value.status_code == 503
    monkeypatch.setattr(S, "PAUSED_STOP_S", -1.0)  # Windows monotonic clock ticks ~15 ms: use a strictly expired limit
    changed = m.sweep()
    assert st in changed and st.state == "stopped" and st.stop_reason == "idle_timeout"
    m.stop(other)


def test_the_worker_reports_when_it_has_finished():
    seen = []
    m, st = mk(provider=Flaky(["provider_unavailable"] * 5))
    m.on_finished = lambda s: seen.append((s.state, s.stop_reason))
    send(m, st, chunks(utterances(500, 1500, 1000)))
    wait_idle(m, st)
    st.worker.join(5)
    assert seen == [("stopped", "provider_failed")]


def test_dev_fixture_partials_are_prefixes_and_finals_follow_the_script():
    p = DevFixtureProvider(["alpha beta gamma delta epsilon zeta"])
    part = p.transcribe(tone(1000), "en", final=False, segment_index=0)
    fin = p.transcribe(tone(1000), "en", final=True, segment_index=0)
    assert fin.text == "alpha beta gamma delta epsilon zeta" and fin.text.startswith(part.text) and part.text != fin.text
    assert fin.confidence is None  # no confidence is invented


def test_development_provider_is_never_available_in_production():
    from secondseat.live.stt import get_provider

    class S:
        live_stt_provider, live_stt_model, live_stt_threads = "dev_fixture", "tiny.en", 1
        is_production = True
    assert get_provider(S) is None
    S.live_stt_provider, S.is_production = "none", False
    assert get_provider(S) is None


def test_an_abandoned_stream_stops_holding_capacity_quickly():
    """A closed tab sends no more audio: after CAPACITY_STALE_S its stream no longer blocks other captures, even before the
    idle sweep pauses it."""
    import time as _t
    from secondseat.live import streams as S
    m, st = mk()
    assert m.active_count() == 1
    with pytest.raises(ApiError):
        m.create(session_id="s2", user_id="u", user_email="e", source_kind="microphone", speaker_policy="unknown",
                 provider=DevFixtureProvider(["x"]), language="en", max_active=1)
    st.last_audio = _t.monotonic() - S.CAPACITY_STALE_S - 1
    assert m.active_count() == 0 and st.state == "active"
    other = m.create(session_id="s3", user_id="u", user_email="e", source_kind="microphone", speaker_policy="unknown",
                     provider=DevFixtureProvider(["x"]), language="en", max_active=1)
    m.stop(st)
    m.stop(other)


def test_job_accounting_returns_to_zero_under_concurrent_load():
    """Finding 4: pending_jobs/queued_bytes are only changed under the stream lock; after heavy concurrent work and stop,
    both return exactly to zero for every stream (no drift that would keep a stream alive or 'stopping' forever)."""
    import threading
    managers = []

    def run():
        m, st = mk(provider=DevFixtureProvider(["a b c d", "e f g h"]))
        send(m, st, chunks(utterances(300, *([700, 800] * 12))))
        m.stop(st)
        managers.append((m, st))
    threads = [threading.Thread(target=run) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert len(managers) == 8
    for m, st in managers:
        wait_idle(m, st)
        st.worker.join(10)
        assert st.pending_jobs == 0 and st.queued_bytes == 0 and not st.worker.is_alive()


def test_capacity_is_atomic_under_concurrent_starts():
    """Finding 11: two organisers starting at the same instant cannot both pass a capacity check of 1."""
    import threading
    m = LiveManager(persist=Recorder())
    ok, refused, barrier = [], [], threading.Barrier(6)

    def go(i):
        barrier.wait()
        try:
            ok.append(m.create(session_id=f"s{i}", user_id="u", user_email="e", source_kind="microphone", speaker_policy="unknown",
                               provider=DevFixtureProvider(["x"]), language="en", max_active=1))
        except ApiError:
            refused.append(i)
    ts = [threading.Thread(target=go, args=(i,)) for i in range(6)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(10)
    assert len(ok) == 1 and len(refused) == 5
    m.stop(ok[0])


def test_worker_errors_never_log_transcript_text(caplog):
    """Finding 10: a database error raised while recording a statement carries its parameters (the transcript); only the
    exception type may reach the log."""
    import logging
    secret = "CONFIDENTIAL-PRICING-WORDS-42"

    def boom(st, seg, tr, meta):
        raise RuntimeError(f"insert failed, parameters: {{'t': '{secret}'}}")
    m = LiveManager(persist=boom)
    st = m.create(session_id="s", user_id="u", user_email="e", source_kind="microphone", speaker_policy="unknown",
                  provider=DevFixtureProvider([secret]), language="en")
    with caplog.at_level(logging.DEBUG, logger="secondseat.live"):
        send(m, st, chunks(utterances(500, 1500, 1000)))
        m.stop(st)
        wait_idle(m, st)
    logged = " ".join(r.getMessage() + (r.exc_text or "") + str(r.exc_info or "") for r in caplog.records)
    assert "RuntimeError" in logged and secret not in logged
    assert any(e["type"] == "error" and e["code"] == "internal_error" for e in st.events)


def test_the_stt_model_is_warmed_in_the_background_only_when_configured(monkeypatch):
    from secondseat.live import service as L
    calls = []

    class Local(TranscriptionProvider):
        name, kind = "local_test", "local_stt"

        def warm(self):
            calls.append("warm")
    monkeypatch.setattr(L, "get_provider", lambda settings: Local())
    t = L.warm_provider()
    t.join(5)
    assert calls == ["warm"]
    monkeypatch.setattr(L, "get_provider", lambda settings: None)  # LIVE_STT_PROVIDER=none
    assert L.warm_provider() is None
    monkeypatch.setattr(L, "get_provider", lambda settings: DevFixtureProvider(["x"]))  # nothing to load
    assert L.warm_provider() is None

"""Live audio streams: sequencing, reordering, duplicate protection, gaps, pause/resume/stop, and a per-stream worker that
transcribes segments in order and hands finalised text to the existing meeting pipeline (services/meetings.add_utterance).

Process model: streams live in this API process's memory (render.yaml runs one uvicorn worker). If the process restarts,
in-flight audio is lost; the DB row is marked stopped ('server_restart') on next access and the browser starts a new stream.
Running several API processes would need sticky routing per stream; that is documented, not built.

Retention: raw PCM exists only in (a) the out-of-order hold (≤ MAX_HOLD chunks), (b) the segmenter's current segment
(≤ max_segment_ms) and (c) a queued transcription job. Each is released as soon as it is transcribed, or immediately on
pause, stop, failure, access loss or meeting end. Nothing is written to disk or to the database.
"""
from __future__ import annotations

import logging
import queue
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from sqlalchemy import text

from ..db import get_engine, one
from ..errors import ApiError
from .audio import SAMPLE_RATE, Segment, Segmenter, SegmenterConfig
from .stt import TranscriptionError, TranscriptionProvider

log = logging.getLogger("secondseat.live")

MAX_CHUNK_BYTES = 64000          # 2 s of 16 kHz PCM16
MAX_HOLD = 16                    # out-of-order chunks held while waiting for a missing one
GAP_WAIT_S = 3.0                 # how long a missing chunk is waited for before it is declared lost
OFFSET_TOLERANCE_MS = 40
MAX_EVENTS = 500
IDLE_PAUSE_S = 60.0              # an active stream with no audio for this long is paused (flushed)
FORGET_AFTER_S = 600.0           # stopped streams' in-memory events are forgotten after this
MAX_CONSECUTIVE_FAILURES = 3
PAUSED_STOP_S = 600.0            # a stream left paused this long is stopped (a closed tab can never resume it)
MAX_QUEUED_JOBS = 6              # finals waiting for transcription per stream; beyond this audio is discarded, never queued
MAX_QUEUED_PARTIALS = 2
CAPACITY_STALE_S = 10.0          # an active stream with no audio for this long (closed tab, crash) holds no capacity slot          # partials are skipped while this many jobs are already waiting


@dataclass
class Job:
    segment: Segment
    final: bool


@dataclass
class LiveStream:
    id: str
    session_id: str
    user_id: str
    user_email: str
    source_kind: str
    speaker_policy: str
    provider: TranscriptionProvider
    language: str | None
    started_wall: datetime
    state: str = "active"
    expected_seq: int = 0
    expected_offset_ms: int = 0
    held: dict[int, tuple[int, bytes]] = field(default_factory=dict)
    held_since: float | None = None
    segmenter: Segmenter = field(default_factory=Segmenter)
    events: deque = field(default_factory=lambda: deque(maxlen=MAX_EVENTS))
    next_event: int = 1
    jobs: "queue.Queue[Job | None]" = field(default_factory=queue.Queue)
    latest_partial: dict[int, int] = field(default_factory=dict)     # segment index → newest partial job id
    finalised: set[int] = field(default_factory=set)
    last_audio: float = field(default_factory=time.monotonic)
    stopped_at: float | None = None
    stop_reason: str | None = None
    counters: dict[str, int] = field(default_factory=lambda: {"received": 0, "duplicate": 0, "missing": 0, "final": 0,
                                                             "partials": 0, "failed": 0, "no_speech": 0})
    failures: int = 0
    pending_jobs: int = 0
    queued_bytes: int = 0
    paused_at: float | None = None
    latencies_ms: deque = field(default_factory=lambda: deque(maxlen=200))
    cond: threading.Condition = field(default_factory=threading.Condition)
    worker: threading.Thread | None = None
    group: str | None = None    # tenant key for a per-tenant capacity cap (Sunday: the business id)


class LiveManager:
    def __init__(self, persist=None):
        """persist(stream, segment, transcript) → list of event dicts; raises ApiError to stop the stream. Injected so the
        manager has no direct dependency on the meeting service (and tests can observe it)."""
        self.streams: dict[str, LiveStream] = {}
        self.lock = threading.Lock()
        self.persist = persist
        self.on_finished = None     # called once a stream's worker has exited (state and counters are final)
        self.on_finished_skip: set[str] = set()   # streams that never got a database row

    # ───────────── lifecycle ─────────────

    def create(self, *, session_id: str, user_id: str, user_email: str, source_kind: str, speaker_policy: str,
               provider: TranscriptionProvider, language: str | None, stream_id: str | None = None,
               seg_cfg: SegmenterConfig | None = None, max_active: int | None = None, group: str | None = None,
               max_per_group: int | None = None) -> LiveStream:
        st = LiveStream(id=stream_id or str(uuid.uuid4()), session_id=session_id, user_id=user_id, user_email=user_email,
                        source_kind=source_kind, speaker_policy=speaker_policy, provider=provider, language=language,
                        started_wall=datetime.now(timezone.utc), segmenter=Segmenter(seg_cfg or SegmenterConfig()), group=group)
        st.worker = threading.Thread(target=self._work, args=(st,), name=f"live-{st.id[:8]}", daemon=True)
        with self.lock:  # the capacity checks and the registration are one step
            if max_per_group is not None and group is not None and self._live_count(group) >= max_per_group:
                raise ApiError(503, "business_capacity", "This business is already transcribing its maximum number of live streams.")
            if max_active is not None and self._live_count() >= max_active:
                raise ApiError(503, "capacity", "The server is already transcribing the maximum number of streams.")
            self.streams[st.id] = st
        st.worker.start()
        self._event(st, "state", state="active")
        return st

    def get(self, stream_id: str) -> LiveStream | None:
        self.sweep()
        with self.lock:
            return self.streams.get(stream_id)

    def _live_count(self, group: str | None = None) -> int:
        """Streams that hold a capacity slot: active and receiving audio recently (call with self.lock held); with `group`,
        only that tenant's streams."""
        now = time.monotonic()
        return sum(1 for s in self.streams.values() if s.state == "active" and now - s.last_audio <= CAPACITY_STALE_S
                   and (group is None or s.group == group))

    def active_count(self) -> int:
        with self.lock:
            return self._live_count()

    def for_session(self, session_id: str) -> list[LiveStream]:
        with self.lock:
            return [s for s in self.streams.values() if s.session_id == session_id]

    def pause(self, st: LiveStream, reason: str = "organiser") -> None:
        with st.cond:
            if st.state != "active":
                return
            self._drain_held(st, force=True)
            for seg in st.segmenter.flush():
                self._enqueue(st, seg)
            st.held.clear()
            st.state = "paused"
            st.paused_at = time.monotonic()
        self._event(st, "state", state="paused", reason=reason)

    def resume(self, st: LiveStream) -> None:
        with st.cond:
            if st.state != "paused":
                return
            st.state = "active"
            st.paused_at = None
            st.last_audio = time.monotonic()
        self._event(st, "state", state="active")

    def stop(self, st: LiveStream, reason: str = "organiser", drop_audio: bool = False) -> None:
        """Stop capture. Speech already heard is still transcribed unless drop_audio (access revoked, failure)."""
        with st.cond:
            if st.state == "stopped":
                return
            if drop_audio:
                st.segmenter.drop()
                st.held.clear()
                self._clear_jobs(st)
            else:
                self._drain_held(st, force=True)
                for seg in st.segmenter.flush():
                    self._enqueue(st, seg)
            st.held.clear()
            st.state = "stopped"
            st.stop_reason = reason
            st.stopped_at = time.monotonic()
            st.jobs.put(None)  # the worker exits after the queued finals
        self._event(st, "state", state="stopped", reason=reason)

    def sweep(self) -> list[LiveStream]:
        """Idle streams are paused; streams paused too long are stopped and their audio dropped; long-stopped streams are
        forgotten. Returns streams whose state changed here (for DB sync)."""
        now = time.monotonic()
        paused = []
        with self.lock:
            items = list(self.streams.items())
        for sid, st in items:
            if st.state == "active" and now - st.last_audio > IDLE_PAUSE_S:
                self.pause(st, reason="idle")
                paused.append(st)
            if st.state == "paused" and st.paused_at and now - st.paused_at > PAUSED_STOP_S:
                self.stop(st, reason="idle_timeout", drop_audio=True)
                paused.append(st)
            if st.state == "active" and st.held and st.held_since and now - st.held_since > GAP_WAIT_S:
                with st.cond:
                    self._drain_held(st, force=True)
            if st.state == "stopped" and st.stopped_at and now - st.stopped_at > FORGET_AFTER_S and st.pending_jobs == 0:
                with self.lock:
                    self.streams.pop(sid, None)
        return paused

    # ───────────── audio in ─────────────

    def receive(self, st: LiveStream, seq: int, offset_ms: int, pcm: bytes) -> dict:
        """One chunk. Returns an ack: accepted | duplicate | held. Chunks are fed to the segmenter strictly in sequence."""
        if len(pcm) == 0 or len(pcm) > MAX_CHUNK_BYTES or len(pcm) % 2:
            raise ApiError(422, "invalid_chunk", f"A chunk must be 2..{MAX_CHUNK_BYTES} bytes of 16-bit PCM.")
        if seq < 0 or offset_ms < 0:
            raise ApiError(422, "invalid_chunk", "Sequence and offset must be non-negative.")
        with st.cond:
            if st.state == "paused":
                raise ApiError(409, "stream_paused", "Capture is paused; resume before sending audio.")
            if st.state == "stopped":
                raise ApiError(409, "stream_stopped", "Capture has stopped.")
            st.last_audio = time.monotonic()
            if seq < st.expected_seq or seq in st.held:
                st.counters["duplicate"] += 1
                return {"seq": seq, "status": "duplicate"}
            st.counters["received"] += 1
            if seq > st.expected_seq + 4 * MAX_HOLD:
                # far ahead (e.g. after a long outage the client dropped its oldest audio): never buffer towards it;
                # everything before it is declared lost, reported as a gap, and the stream continues from here
                self._drain_held(st, force=True)
                if seq > st.expected_seq:
                    lost = seq - st.expected_seq
                    st.counters["missing"] += lost
                    self._event(st, "gap", from_seq=st.expected_seq, to_seq=seq - 1, missing=lost)
                    st.expected_seq = seq
            if seq > st.expected_seq:
                st.held[seq] = (offset_ms, pcm)
                st.held_since = st.held_since or time.monotonic()
                if len(st.held) > MAX_HOLD or time.monotonic() - st.held_since > GAP_WAIT_S:
                    self._drain_held(st, force=True)
                return {"seq": seq, "status": "held"}
            self._feed(st, seq, offset_ms, pcm)
            self._drain_held(st, force=False)
            return {"seq": seq, "status": "accepted"}

    def _feed(self, st: LiveStream, seq: int, offset_ms: int, pcm: bytes) -> None:
        if offset_ms + OFFSET_TOLERANCE_MS < st.expected_offset_ms:
            # overlapping audio would duplicate speech on the timeline: rejected, never mixed in
            st.counters["duplicate"] += 1
            st.expected_seq = seq + 1
            return
        if offset_ms > st.expected_offset_ms + OFFSET_TOLERANCE_MS:   # paused time or audio lost on the client
            for seg in st.segmenter.gap(offset_ms - st.expected_offset_ms):
                self._enqueue(st, seg)
        for seg in st.segmenter.feed(pcm):
            self._enqueue(st, seg)
        st.expected_seq = seq + 1
        st.expected_offset_ms = max(offset_ms, st.expected_offset_ms) + len(pcm) // 2 * 1000 // SAMPLE_RATE

    def _drain_held(self, st: LiveStream, force: bool) -> None:
        """Feed held chunks that are now in sequence. With force, missing chunks are declared lost (a gap event, the
        segmenter closes any open segment and the timeline advances by the held chunk's offset; no audio is invented)."""
        while st.held:
            if st.expected_seq in st.held:
                off, pcm = st.held.pop(st.expected_seq)
                self._feed(st, st.expected_seq, off, pcm)
                continue
            if not force:
                break
            nxt = min(st.held)
            lost = nxt - st.expected_seq
            st.counters["missing"] += lost
            self._event(st, "gap", from_seq=st.expected_seq, to_seq=nxt - 1, missing=lost)
            st.expected_seq = nxt
        st.held_since = time.monotonic() if st.held else None

    # ───────────── transcription worker ─────────────

    def _enqueue(self, st: LiveStream, seg: Segment) -> None:
        """Queue transcription work (called with st.cond held). Bounded: partials are skipped when work is waiting, and a
        final that would exceed MAX_QUEUED_JOBS is discarded (an error event says so) instead of growing memory."""
        if not seg.final and st.pending_jobs >= MAX_QUEUED_PARTIALS:
            return
        if seg.final and st.pending_jobs >= MAX_QUEUED_JOBS:
            st.counters["overflow"] = st.counters.get("overflow", 0) + 1
            st.finalised.add(seg.index)
            self._event(st, "error", code="transcription_backlog", segment=seg.index,
                        message="Transcription is falling behind; a stretch of speech was discarded untranscribed.")
            return
        if seg.final:
            st.finalised.add(seg.index)
        else:
            st.latest_partial[seg.index] = st.latest_partial.get(seg.index, 0) + 1
            seg = Segment(seg.index, seg.start_ms, seg.end_ms, seg.pcm, final=False)
            seg.__dict__["partial_id"] = st.latest_partial[seg.index]
        st.pending_jobs += 1
        st.queued_bytes += len(seg.pcm)
        st.jobs.put(Job(seg, seg.final))

    def _clear_jobs(self, st: LiveStream) -> None:
        try:
            while True:
                j = st.jobs.get_nowait()
                if j is not None:
                    st.pending_jobs -= 1
                    st.queued_bytes -= len(j.segment.pcm) if j.segment else 0
                    j.segment = None
        except queue.Empty:
            pass

    def _work(self, st: LiveStream) -> None:
        while True:
            job = st.jobs.get()
            if job is None:
                break
            size = len(job.segment.pcm) if job.segment else 0
            try:
                seg = job.segment
                if not job.final and (seg.index in st.finalised or seg.__dict__.get("partial_id") != st.latest_partial.get(seg.index)):
                    continue  # a newer partial or the final for this segment is already queued: skip stale work
                self._transcribe(st, seg, job.final)
            except Exception as e:  # never let one segment kill the stream silently
                # type only: database errors carry bound parameters, which would put transcript text in the logs
                log.error('"live worker error stream=%s type=%s"', st.id, type(e).__name__)
                self._event(st, "error", code="internal_error", message="A segment could not be processed.")
            finally:
                job.segment = None  # release the PCM
                with st.cond:
                    st.pending_jobs -= 1
                    st.queued_bytes -= size
                    st.cond.notify_all()
        with st.cond:
            st.cond.notify_all()
        if self.on_finished and st.id not in self.on_finished_skip:
            try:
                self.on_finished(st)
            except Exception as e:
                log.error('"live finish hook failed stream=%s type=%s"', st.id, type(e).__name__)

    def _transcribe(self, st: LiveStream, seg: Segment, final: bool) -> None:
        kw = {"stream_key": st.id, "segment_index": seg.index} if st.provider.kind == "development" else {}
        t0 = time.perf_counter()
        tr = None
        for attempt in (1, 2):
            try:
                tr = st.provider.transcribe(seg.pcm, st.language, final, **kw)
                break
            except TranscriptionError as e:
                if e.retryable and attempt == 1:
                    continue
                st.failures += 1
                st.counters["failed"] += 1
                self._event(st, "error", code=e.code, message="Transcription failed for a segment; that audio was discarded.",
                            segment=seg.index, final=final)
                if e.code == "provider_unavailable" or st.failures >= MAX_CONSECUTIVE_FAILURES:
                    self.stop(st, reason="provider_failed", drop_audio=True)
                    self._event(st, "error", code="provider_failed", message="Transcription is unavailable; capture stopped.")
                return
        st.failures = 0
        latency = int((time.perf_counter() - t0) * 1000)
        st.latencies_ms.append(latency)
        meta = {"segment": seg.index, "start_ms": seg.start_ms, "end_ms": seg.end_ms, "language": tr.language,
                "stt_confidence": tr.confidence, "origin": st.provider.origin, "latency_ms": latency}
        if not final:
            st.counters["partials"] += 1
            if tr.text:
                self._event(st, "partial", text=tr.text, **meta)
            return
        if not tr.text.strip():
            st.counters["no_speech"] += 1
            self._event(st, "no_speech", **meta)
            return
        st.counters["final"] += 1
        if self.persist is None:
            self._event(st, "final", text=tr.text, **meta)
            return
        try:
            for ev in self.persist(st, seg, tr, meta):
                self._event(st, ev.pop("type"), **ev)
        except ApiError as e:
            code = e.detail.get("code") if isinstance(e.detail, dict) else "error"
            self._event(st, "error", code=code, message="The statement could not be recorded; capture stopped.")
            reason = "meeting_ended" if code == "not_active" else "access_revoked"
            if st.state == "stopped":
                # already stopping (e.g. the organiser pressed stop): still discard the remaining audio and record why
                # the last statements were refused
                with st.cond:
                    st.stop_reason = reason
                    self._clear_jobs(st)
                    st.jobs.put(None)
            else:
                self.stop(st, reason=reason, drop_audio=True)

    # ───────────── events out ─────────────

    def _event(self, st: LiveStream, type_: str, **data) -> None:
        with st.cond:
            st.events.append({"id": st.next_event, "type": type_, "at": datetime.now(timezone.utc).isoformat(), **data})
            st.next_event += 1
            st.cond.notify_all()

    def events_after(self, st: LiveStream, after: int, wait_ms: int = 0, until_idle: bool = False) -> list[dict]:
        """Events newer than `after`. With wait_ms, block until there is one (or, with until_idle, until the worker has
        nothing queued), up to wait_ms."""
        deadline = time.monotonic() + max(0, min(wait_ms, 10000)) / 1000
        with st.cond:
            while True:
                evs = [e for e in st.events if e["id"] > after]
                done = (st.pending_jobs == 0) if until_idle else bool(evs)
                left = deadline - time.monotonic()
                if done or left <= 0:
                    return evs
                st.cond.wait(left)

    def status(self, st: LiveStream) -> dict:
        lat = sorted(st.latencies_ms)
        return {"stream_id": st.id, "state": st.state, "stop_reason": st.stop_reason, "expected_seq": st.expected_seq,
                "expected_offset_ms": st.expected_offset_ms, "held": sorted(st.held), "pending_jobs": st.pending_jobs,
                "buffered_audio_bytes": st.segmenter.buffered_bytes() + sum(len(p) for _, p in st.held.values()) + st.queued_bytes,
                "counters": dict(st.counters), "last_event_id": st.next_event - 1,
                "latency_ms": {"p50": lat[len(lat) // 2] if lat else None, "max": lat[-1] if lat else None, "n": len(lat)},
                "provider": st.provider.describe(), "source_kind": st.source_kind, "speaker_policy": st.speaker_policy}


def wall_at(st: LiveStream, offset_ms: int) -> datetime:
    """Real (wall-clock) time at a point of the stream's audio timeline."""
    return st.started_wall + timedelta(milliseconds=offset_ms)


def sync_row(st: LiveStream) -> None:
    """Persist state and counters (never content) to ss.meeting_audio_streams."""
    with get_engine().connect() as conn:
        conn.execute(text("""update ss.meeting_audio_streams set state = :st, stop_reason = :r,
                             stopped_at = case when :st = 'stopped' then coalesce(stopped_at, clock_timestamp()) else null end,
                             last_seq = :ls, chunks_received = :cr, chunks_duplicate = :cd, chunks_missing = :cm, segments_final = :sf
                             where id = cast(:i as uuid)"""),
                     {"st": st.state, "r": st.stop_reason, "ls": st.expected_seq - 1, "cr": st.counters["received"],
                      "cd": st.counters["duplicate"], "cm": st.counters["missing"], "sf": st.counters["final"], "i": st.id})
        conn.commit()


def row(conn, stream_id: str) -> dict | None:
    try:
        return one(conn, "select * from ss.meeting_audio_streams where id = cast(:i as uuid)", i=stream_id)
    except Exception:
        conn.rollback()
        return None


MANAGER = LiveManager()

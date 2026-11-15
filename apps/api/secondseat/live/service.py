"""Live capture service: consent and permission checks (server-side, fail closed), stream start/pause/resume/stop, and the
bridge from a finalised transcript segment into the existing meeting pipeline (services/meetings.add_utterance), which
re-checks organiser, mode and meeting state and runs analysis, the intervention policy and capture proposals.

Speaker attribution for live audio (identity model, in priority order):
 1. verified meeting-platform identity - not available: no meeting-platform media integration exists (ADR-004);
 2. an explicitly confirmed mapping - the organiser maps a statement to a participant (POST .../utterances/{id}/speaker);
 3. unknown.
The one exception is a microphone the organiser declares hears only them ('organiser_only', e.g. a headset): statements
are attributed to the organiser with attribution_source 'device_owner_declared' and confidence 0.80 (below the 0.95 of an
organiser-selected verified participant). Tab audio is always 'unknown'. Voice similarity is never used.
"""
from __future__ import annotations

import logging
import threading
import uuid

from sqlalchemy import text

from ..config import get_settings
from ..db import get_engine, one, rows
from ..errors import ApiError
from ..permissions import principal_for
from ..services import meetings as M
from . import streams as S
from .audio import SAMPLE_RATE
from .stt import get_provider

log = logging.getLogger("secondseat.live")

DEVICE_OWNER_CONFIDENCE = 0.80
UNKNOWN_CONFIDENCE = 0.40


def warm_provider() -> threading.Thread | None:
    """Load the STT model in the background at startup, so the first meeting does not wait 2-3 s for it and request
    threads are not stalled by the load. Does nothing when live transcription is off or the provider is not ready."""
    prov = get_provider(get_settings())
    if prov is None or not hasattr(prov, "warm") or not prov.ready()[0]:
        return None

    def run():
        try:
            prov.warm()
            log.info('"live STT model loaded provider=%s"', prov.name)
        except Exception as e:  # reported again, with the reason, by ready() and at stream start
            log.error('"live STT warm-up failed provider=%s type=%s"', prov.name, type(e).__name__)
    t = threading.Thread(target=run, name="live-stt-warm", daemon=True)
    t.start()
    return t


def capabilities() -> dict:
    s = get_settings()
    prov = get_provider(s)
    return {"server_transcription": prov.describe() if prov else {"provider": "none", "kind": None, "ready": False,
                                                                  "detail": "Live transcription is not configured on this server."},
            "audio_format": {"encoding": "pcm_s16le", "sample_rate": SAMPLE_RATE, "channels": 1},
            "chunk_ms": s.live_chunk_ms, "max_chunk_bytes": S.MAX_CHUNK_BYTES,
            "sources": [{"kind": "microphone", "speaker_policies": ["organiser_only", "unknown"]},
                        {"kind": "tab_audio", "speaker_policies": ["unknown"],
                         "note": "Chrome/Edge desktop only: the browser asks you to pick a tab and to tick 'Share tab audio'."}],
            "retention": "Audio is held in server memory only until it is transcribed, then discarded. It is never stored.",
            "max_streams": s.live_max_streams}


def _refuse(conn, user, sid, code, status, message, **detail):
    M.meeting_audit(conn, user, "meeting.live_rejected", sid, "rejected" if status != 403 else "denied", reason=code, **detail)
    raise ApiError(status, code, message)


def start(conn, p, user: dict, session_id: str, body: dict) -> dict:
    s = M._session(conn, session_id)
    if str(s["organiser_user_id"]) != p.user_id:
        M.meeting_audit(conn, user, "meeting.live_rejected", s["id"], "denied", reason="not_organiser")
        raise M._not_organiser(conn, p, s, "Only the organiser can capture audio for this meeting.")
    src, policy = body["source_kind"], body["speaker_policy"]
    ctx = {"source_kind": src, "speaker_policy": policy, "mode": s["mode"]}
    if s["mode"] == "off":
        _refuse(conn, user, s["id"], "capture_off", 409, "SecondSeat is switched off for this meeting: no audio is captured.", **ctx)
    if s["status"] != "active":
        _refuse(conn, user, s["id"], "meeting_ended", 409, "This meeting has ended.", **ctx)
    if not s["consent_confirmed"]:
        _refuse(conn, user, s["id"], "consent_required", 422, "The meeting has no recorded consent.", **ctx)
    if not body.get("capture_consent"):
        _refuse(conn, user, s["id"], "capture_consent_required", 422,
                "Confirm that everyone who can be heard has been told SecondSeat is transcribing audio and has agreed.", **ctx)
    if src == "tab_audio" and policy != "unknown":
        _refuse(conn, user, s["id"], "invalid_speaker_policy", 422, "Tab audio carries other people's voices: speakers stay unknown.", **ctx)
    settings = get_settings()
    prov = get_provider(settings)
    ready = prov.ready() if prov else (False, "")
    if prov is not None and prov.kind not in ("local_stt", "development"):
        ready = (False, "remote providers are not enabled for meeting capture")  # SecondSeat meetings: local STT only
    if prov is None or not ready[0]:
        _refuse(conn, user, s["id"], "stt_unavailable", 503, "Live transcription is not available on this server. "
                "Nothing was captured. You can still type or import a transcript.", **ctx)
    # One capture per source per meeting. The organiser's own earlier stream from this source (a closed tab, a crashed
    # browser, a stream paused by the server) is stopped and replaced: it could otherwise block capture until it expired.
    for other in S.MANAGER.for_session(str(s["id"])):
        if other.state != "stopped" and other.source_kind == src and other.user_id == p.user_id:
            S.MANAGER.stop(other, reason="organiser")
            S.sync_row(other)
            M.meeting_audit(conn, user, "meeting.live_stopped", s["id"], "ok", stream=other.id, reason="replaced")
    lang = body.get("language") or "en"
    sid = str(uuid.uuid4())
    try:  # capacity is checked and the stream registered atomically
        st = S.MANAGER.create(session_id=str(s["id"]), user_id=p.user_id, user_email=user["email"], source_kind=src,
                              speaker_policy=policy, provider=prov, language=lang, stream_id=sid, max_active=settings.live_max_streams)
    except ApiError as e:
        _refuse(conn, user, s["id"], e.detail["code"], e.status_code, e.detail["message"], **ctx)
    try:
        conn.execute(text("""insert into ss.meeting_audio_streams(id, session_id, organiser_user_id, source_kind, speaker_policy, provider,
                             provider_kind, language, sample_rate, capture_consent)
                             values (cast(:id as uuid), :s, cast(:u as uuid), :src, :pol, :pv, :pk, :lang, :sr, true)"""),
                     {"id": sid, "s": s["id"], "u": p.user_id, "src": src, "pol": policy, "pv": prov.name, "pk": prov.kind, "lang": lang,
                      "sr": SAMPLE_RATE})
        # the stream's audio timeline is anchored on the database clock, like the meeting's started_at
        st.started_wall = conn.execute(text("select started_at from ss.meeting_audio_streams where id = cast(:i as uuid)"), {"i": sid}).scalar()
        M.meeting_audit(conn, user, "meeting.live_started", s["id"], "ok", commit=False, stream=sid, provider=prov.name,
                        provider_kind=prov.kind, **ctx)
        conn.commit()
    except Exception:
        conn.rollback()
        S.MANAGER.on_finished_skip.add(sid)
        S.MANAGER.stop(st, reason="organiser", drop_audio=True)
        with S.MANAGER.lock:
            S.MANAGER.streams.pop(sid, None)
        raise
    return S.MANAGER.status(st)


def _stream(conn, p, session_id: str, stream_id: str) -> S.LiveStream:
    """The caller's live stream in this meeting. Anything else (someone else's stream, another meeting's stream, an unknown
    id) is the same 404. A stream whose process state was lost (restart) is closed and reported as lost."""
    r = S.row(conn, stream_id)
    if not r or str(r["session_id"]) != str(session_id) or str(r["organiser_user_id"]) != p.user_id:
        raise ApiError(404, "not_found", "Capture stream not found.")
    st = S.MANAGER.get(stream_id)
    if st is None:
        if r["state"] != "stopped":
            conn.execute(text("""update ss.meeting_audio_streams set state = 'stopped', stop_reason = 'server_restart',
                                 stopped_at = clock_timestamp() where id = :i and state <> 'stopped'"""), {"i": r["id"]})
            conn.commit()
        raise ApiError(409, "stream_lost", "This capture stream is no longer running (the server restarted). Start a new capture.")
    return st


def chunk(conn, p, user, session_id, stream_id, seq: int, offset_ms: int, pcm: bytes, after: int) -> dict:
    st = _stream(conn, p, session_id, stream_id)
    ack = S.MANAGER.receive(st, seq, offset_ms, pcm)
    return {"ack": ack, "expected_seq": st.expected_seq, "state": st.state, "events": S.MANAGER.events_after(st, after)}


def control(conn, p, user, session_id, stream_id, action: str) -> dict:
    st = _stream(conn, p, session_id, stream_id)
    if action == "pause":
        S.MANAGER.pause(st)
    elif action == "resume":
        s = M._session(conn, session_id)
        if s["status"] != "active" or s["mode"] == "off":
            S.MANAGER.stop(st, reason="meeting_ended")
            S.sync_row(st)
            raise ApiError(409, "not_active", "This meeting has ended.")
        S.MANAGER.resume(st)
    elif action == "stop":
        S.MANAGER.stop(st, reason="organiser")
    S.sync_row(st)
    M.meeting_audit(conn, user, f"meeting.live_{ {'pause': 'paused', 'resume': 'resumed', 'stop': 'stopped'}[action] }", session_id, "ok",
                    stream=stream_id, chunks=st.counters["received"], finals=st.counters["final"], missing=st.counters["missing"],
                    duplicates=st.counters["duplicate"])
    return S.MANAGER.status(st)


def stop_for_session(session_id: str, reason: str) -> None:
    for st in S.MANAGER.for_session(session_id):
        if st.state != "stopped":
            S.MANAGER.stop(st, reason=reason)
            try:
                S.sync_row(st)
            except Exception:
                log.exception('"live sync failed stream=%s"', st.id)


def persist(st: S.LiveStream, seg, tr, meta: dict) -> list[dict]:
    """A finalised segment → an utterance through the normal pipeline. Runs on the stream's worker thread with its own
    connection. Permissions are re-checked here, at intervention time: the account must still be active and mapped, and
    add_utterance re-checks organiser, mode and meeting state (ApiError stops the stream)."""
    with get_engine().connect() as conn:
        user = one(conn, "select id, email, display_name, role, employee_id, active from ss.app_users where id = cast(:u as uuid)", u=st.user_id)
        if not user or not user["active"]:
            raise ApiError(403, "forbidden", "account inactive")
        user = {**user, "id": str(user["id"])}
        p = principal_for(conn, user)
        if not p.mapped:
            raise ApiError(403, "forbidden", "account not linked to an active employee")
        s = M._session(conn, st.session_id)
        pid, conf, attribution = None, UNKNOWN_CONFIDENCE, "unknown"
        if st.speaker_policy == "organiser_only" and st.source_kind == "microphone":
            org = one(conn, """select id from ss.meeting_participants where session_id = :s and employee_id = :e and identity_status = 'verified'
                               order by id limit 1""", s=s["id"], e=s["organiser_employee_id"])
            if org:
                pid, conf, attribution = org["id"], DEVICE_OWNER_CONFIDENCE, "device_owner_declared"
        r = M.add_utterance(conn, p, user, st.session_id, pid, "Unknown speaker", tr.text[:4000], f"live-{st.id}-{seg.index}",
                            attribution_confidence=conf, origin=st.provider.origin, stream_id=st.id, audio_start_ms=seg.start_ms,
                            audio_end_ms=seg.end_ms, stt_confidence=tr.confidence, language=(tr.language or None),
                            attribution_source=attribution, wall_at=S.wall_at(st, seg.start_ms))
        S.sync_row(st)
        out = [{"type": "final", "text": tr.text, "utterance_id": r["utterance_id"], "duplicate": r["duplicate"],
                "speaker": "Organiser (declared)" if pid else "Unknown speaker", "attribution_source": attribution,
                "attribution_confidence": conf, **meta}]
        out += [{"type": "insight", "insight": i} for i in r["insights"]]
        out += [{"type": "capture", "capture": c} for c in r["captures"]]
        return out


S.MANAGER.persist = persist


def finished(st: S.LiveStream) -> None:
    """The worker has exited: persist final state and counters. Stops the organiser did not ask for (provider failure,
    access revoked, idle timeout, meeting ended) are audited here with their reason; never any content."""
    S.sync_row(st)
    if st.stop_reason and st.stop_reason != "organiser":
        with get_engine().connect() as conn:
            M.meeting_audit(conn, {"email": st.user_email}, "meeting.live_stopped", st.session_id, "stopped", stream=st.id,
                            reason=st.stop_reason, chunks=st.counters["received"], finals=st.counters["final"],
                            missing=st.counters["missing"], duplicates=st.counters["duplicate"])


S.MANAGER.on_finished = finished


def events(conn, p, session_id, stream_id, after: int, wait_ms: int) -> dict:
    """Checks access with `conn`; the caller releases the connection before waiting (wait_events)."""
    st = _stream(conn, p, session_id, stream_id)
    for changed in S.MANAGER.sweep():
        S.sync_row(changed)
    return {"stream": st, "after": after, "wait_ms": wait_ms}


def wait_events(ticket: dict) -> dict:
    st = ticket["stream"]
    evs = S.MANAGER.events_after(st, ticket["after"], ticket["wait_ms"])
    return {"events": evs, **S.MANAGER.status(st)}


def list_streams(conn, p, session_id: str) -> list[dict]:
    s = M._session(conn, session_id)
    if str(s["organiser_user_id"]) != p.user_id:
        raise M._not_organiser(conn, p, s, "Only the organiser sees capture streams.")
    return [{**{k: (v.isoformat() if hasattr(v, "isoformat") else (str(v) if k in ("id", "session_id", "organiser_user_id") else v))
                for k, v in r.items()}, "running": S.MANAGER.get(str(r["id"])) is not None}
            for r in rows(conn, "select * from ss.meeting_audio_streams where session_id = :s order by started_at", s=s["id"])]

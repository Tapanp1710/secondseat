"""Sunday live audio: reuses the SecondSeat live pipeline (ordered PCM16 chunks → energy VAD segmenter → STT provider) with
its own stream manager, and feeds each finalised segment into the Sunday conversation pipeline.

Every speech segment is transcribed, whoever spoke: the customer's words carry the product, quantity and offers.
Speaker roles for a counter conversation come from the enrolled shopkeeper voice (speaker.verify): match → shopkeeper,
no_match → customer, uncertain or no enrolment → unknown (and an unknown speaker never makes anything executable).
Raw audio stays in memory until transcribed and is never stored; voice enrolment stores derived features only.
"""
from __future__ import annotations

import hashlib
import io
import logging
import threading
import uuid
import wave

import numpy as np
from sqlalchemy import text

from ..config import get_settings
from ..db import get_engine, one
from ..errors import ApiError
from ..live.audio import SAMPLE_RATE, Segmenter
from ..live.streams import LiveManager
from ..live.stt import TranscriptionError, get_provider
from . import conversations as C
from . import speaker as SPK
from .core import Member

log = logging.getLogger("secondseat.sunday.live")
MANAGER = LiveManager()
_STREAMS: dict[str, dict] = {}   # stream id → {"business_id", "conversation_id", "user": {...}, "kind"}
_LOCK = threading.Lock()
MAX_UPLOAD_SECONDS = 300
MAX_SHOWN_CONFIDENCE = 0.95  # a demo-grade voice match never displays as certainty
CUSTOMER_MAX_SCORE = 0.25  # speaker v2 evaluation: 0 shopkeepers labelled customer at 0.25 (3 at 0.30); see docs/sunday/SPEAKER_EVAL.md


def provider_info() -> dict:
    p = get_provider(get_settings())
    return p.describe() if p else {"provider": "none", "kind": None, "ready": False, "detail": "Live transcription is not configured on this server."}


def _profile(conn, business_id: str) -> dict | None:
    r = one(conn, """select s.profile from sd.speaker_profiles s join sd.business_members m on m.business_id = s.business_id and m.user_id = s.user_id
                     where s.business_id = :b and m.role = 'owner' order by s.updated_at desc limit 1""", b=business_id)
    return r["profile"] if r else None


def role_for(profile: dict | None, pcm: bytes, kind: str) -> tuple[str, float, str]:
    """(speaker_role, confidence, label) for a segment."""
    if kind == "meeting":
        return "participant", 0.4, "Unknown speaker"
    if not profile:
        return "unknown", 0.4, "Unknown (no shopkeeper voice enrolled)"
    v = SPK.verify(profile, pcm)
    score = float(v.get("score") or 0.0)
    if v["decision"] == "match":
        return "shopkeeper", round(min(score, MAX_SHOWN_CONFIDENCE), 2), "Shopkeeper (voice match)"
    # Measured on real (synthesized) speech through the live path: the enrolled voice speaking a SHORT phrase scored 0.39,
    # inside the verifier's no_match band, while other voices scored 0.25-0.33. So only a clearly low score is labelled
    # customer; everything in between is honestly unknown rather than confidently wrong.
    if v["decision"] == "no_match" and score < CUSTOMER_MAX_SCORE:
        return "customer", round(min(1 - score, MAX_SHOWN_CONFIDENCE), 2), "Customer (not the shopkeeper's voice)"
    return "unknown", round(score, 2), "Unknown (voice match uncertain)"


def _persist(st, seg, tr, meta) -> list[dict]:
    info = _STREAMS.get(st.id)
    if not info:
        raise ApiError(409, "not_active", "stream unknown")
    with get_engine().connect() as conn:
        user = one(conn, "select id, email, display_name, role, active from ss.app_users where id = cast(:u as uuid)", u=info["user_id"])
        if not user or not user["active"]:
            raise ApiError(403, "forbidden", "account inactive")
        from .core import member
        m = member(conn, {"id": str(user["id"])}, info["business_id"])  # membership re-checked for every statement
        role, conf, label = role_for(_profile(conn, m.business_id), seg.pcm, info["kind"])
        r = C.add_utterance(conn, m, info["conversation_id"], tr.text, role, f"live-{st.id}-{seg.index}", origin=st.provider.origin,
                            speaker_confidence=conf, speaker_label=label, start_ms=seg.start_ms, end_ms=seg.end_ms,
                            stt_confidence=tr.confidence)
    u = r["utterance"]
    out = [{"type": "final", "text": u["text"], "utterance_id": u["id"], "speaker_role": u["speaker_role"],
            "speaker_confidence": u["speaker_confidence"], "speaker_label": u["speaker_label"], **meta}]
    out += [{"type": "transaction", "transaction": t} for t in r["transactions"]]
    out += [{"type": "decision", "decision": d} for d in r["decisions"] if d["status"] in ("pending", "deferred", "needs_clarification")]
    out.append({"type": "conversation_state", "state": r["conversation_state"]})
    return out


MANAGER.persist = _persist


def start(conn, m: Member, cid: str, consent: bool) -> dict:
    if not consent:
        raise ApiError(422, "consent_required", "Confirm that everyone who will be heard has been told Sunday is listening.")
    c = C._conv(conn, m, cid)
    if c["status"] != "active":
        raise ApiError(409, "not_active", "This conversation has ended.")
    prov = get_provider(get_settings())
    if prov is None or not prov.ready()[0]:
        raise ApiError(503, "stt_unavailable", "Speech recognition is not available on this server. Use the scripted input instead.")
    for sid, info in list(_STREAMS.items()):
        st = MANAGER.get(sid)
        if info["conversation_id"] == cid and st and st.state != "stopped":
            MANAGER.stop(st, reason="organiser")  # a reconnecting page replaces its own earlier stream
    _prune()
    sid = str(uuid.uuid4())
    st = MANAGER.create(session_id=cid, user_id=m.user_id, user_email="", source_kind="microphone", speaker_policy="unknown",
                        provider=prov, language="en", stream_id=sid, max_active=get_settings().live_max_streams)
    with _LOCK:
        _STREAMS[sid] = {"business_id": m.business_id, "conversation_id": cid, "user_id": m.user_id, "kind": c["kind"]}
    conn.execute(text("update sd.conversations set source = 'live_audio' where id = :c"), {"c": c["id"]})
    conn.commit()
    return {"stream_id": sid, "provider": prov.describe()}


def stream(m: Member, cid: str, sid: str):
    info = _STREAMS.get(sid)
    if not info or info["business_id"] != m.business_id or info["conversation_id"] != cid or info["user_id"] != m.user_id:
        raise ApiError(404, "not_found", "Stream not found.")
    st = MANAGER.get(sid)
    if st is None:
        raise ApiError(409, "stream_lost", "This capture stream is no longer running. Start listening again.")
    return st


def _prune() -> None:
    """Drop registry entries for streams the manager has forgotten (it keeps stopped streams ~10 minutes so the page can
    still read their last events). Keeps the registry bounded without cutting off final transcripts."""
    MANAGER.sweep()
    with _LOCK:
        for sid in [s for s in _STREAMS if s not in MANAGER.streams]:
            _STREAMS.pop(sid, None)


def stop_for_conversation(cid: str) -> None:
    for sid, info in list(_STREAMS.items()):
        if info["conversation_id"] == cid:
            st = MANAGER.get(sid)
            if st and st.state != "stopped":
                MANAGER.stop(st, reason="meeting_ended")


# ───────────── uploads (meetings) ─────────────

def decode_wav(data: bytes) -> bytes:
    """WAV (PCM 16-bit, mono or stereo, any rate ≤ 48 kHz) → 16 kHz mono PCM16."""
    try:
        with wave.open(io.BytesIO(data)) as w:
            ch, rate, width, n = w.getnchannels(), w.getframerate(), w.getsampwidth(), w.getnframes()
            if width != 2 or ch not in (1, 2) or not 8000 <= rate <= 48000:
                raise ApiError(422, "invalid_audio", "Upload a 16-bit PCM WAV (mono or stereo, 8–48 kHz).")
            if n / rate > MAX_UPLOAD_SECONDS:  # checked from the header, before anything is decoded
                raise ApiError(413, "too_long", f"Recordings are limited to {MAX_UPLOAD_SECONDS // 60} minutes.")
            raw = w.readframes(n)
    except (wave.Error, EOFError):
        raise ApiError(422, "invalid_audio", "Upload a WAV file with 16-bit PCM audio.")
    if width != 2 or ch not in (1, 2) or not 8000 <= rate <= 48000:
        raise ApiError(422, "invalid_audio", "Upload a 16-bit PCM WAV (mono or stereo, 8–48 kHz).")
    x = np.frombuffer(raw, dtype="<i2").astype(np.float32)
    if ch == 2:
        x = x.reshape(-1, 2).mean(axis=1)
    if len(x) / rate > MAX_UPLOAD_SECONDS:
        raise ApiError(413, "too_long", f"Recordings are limited to {MAX_UPLOAD_SECONDS // 60} minutes.")
    if rate != SAMPLE_RATE:
        n_out = int(len(x) * SAMPLE_RATE / rate)
        x = np.interp(np.linspace(0, len(x) - 1, n_out), np.arange(len(x)), x)
    return np.clip(x, -32768, 32767).astype("<i2").tobytes()


def upload(conn, m: Member, cid: str, data: bytes) -> dict:
    c = C._conv(conn, m, cid)
    if c["status"] != "active":
        raise ApiError(409, "not_active", "This conversation has ended.")
    prov = get_provider(get_settings())
    if prov is None or not prov.ready()[0]:
        raise ApiError(503, "stt_unavailable", "Speech recognition is not available on this server. Add the transcript lines instead.")
    pcm = decode_wav(data)
    seg = Segmenter()
    segments = []
    for i in range(0, len(pcm), 32000):
        segments += [s for s in seg.feed(pcm[i:i + 32000]) if s.final]
    segments += seg.flush()
    profile = _profile(conn, m.business_id) if c["kind"] == "counter" else None
    added = []
    key = hashlib.sha256(data).hexdigest()[:24]  # the same recording again adds nothing; a different one never collides
    for s in segments:
        try:
            tr = prov.transcribe(s.pcm, "en", True, **({"segment_index": s.index} if prov.kind == "development" else {}))
        except TranscriptionError as e:
            raise ApiError(503, "stt_failed", f"Transcription failed ({e.code}); nothing more was added.")
        if not tr.text.strip():
            continue
        role, conf, label = role_for(profile, s.pcm, c["kind"])
        r = C.add_utterance(conn, m, cid, tr.text, role, f"upload-{key}-{s.index}", origin="upload" if prov.origin == "live_stt" else prov.origin,
                            speaker_confidence=conf, speaker_label=label, start_ms=s.start_ms, end_ms=s.end_ms, stt_confidence=tr.confidence)
        added.append(r["utterance"])
    return {"utterances": added, "segments": len(segments), "provider": prov.describe()}


# ───────────── shopkeeper voice ─────────────

def speaker_status(conn, m: Member) -> dict:
    r = one(conn, "select method, profile, samples, updated_at from sd.speaker_profiles where business_id = :b and user_id = cast(:u as uuid)",
            b=m.business_id, u=m.user_id)
    return {"enrolled": bool(r), "samples": r["samples"] if r else 0, "updated_at": r["updated_at"] if r else None,
            "method": SPK.METHOD, "thresholds": SPK.THRESHOLDS,
            "note": "Demo-grade voice similarity, not authentication. Uncertain matches are treated as unknown speakers."}


def enrol(conn, m: Member, pcm: bytes) -> dict:
    from .core import require_owner
    require_owner(m)
    if len(pcm) % 2 or len(pcm) > 64000 * 30:
        raise ApiError(422, "invalid_audio", "Send 16 kHz mono PCM16, at most 60 seconds.")
    try:
        profile = SPK.enrol([pcm])
    except ValueError as e:
        raise ApiError(422, "insufficient_audio", str(e))
    conn.execute(text("""insert into sd.speaker_profiles(business_id, user_id, method, profile, samples, consent)
                         values (:b, cast(:u as uuid), :m, cast(:p as jsonb), 1, true)
                         on conflict (business_id, user_id) do update set method = excluded.method, profile = excluded.profile,
                         samples = sd.speaker_profiles.samples + 1, updated_at = now()"""),
                 {"b": m.business_id, "u": m.user_id, "m": SPK.METHOD, "p": __import__("json").dumps(profile)})
    conn.commit()
    return speaker_status(conn, m)


def verify(conn, m: Member, pcm: bytes) -> dict:
    profile = _profile(conn, m.business_id)
    if not profile:
        raise ApiError(409, "not_enrolled", "No shopkeeper voice is enrolled for this business.")
    return SPK.verify(profile, pcm)

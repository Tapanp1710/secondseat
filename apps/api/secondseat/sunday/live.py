"""Sunday live audio: reuses the SecondSeat live pipeline (ordered PCM16 chunks → energy VAD segmenter → STT provider) with
its own stream manager, and feeds each finalised segment into the Sunday conversation pipeline.

Every speech segment is transcribed, whoever spoke: the customer's words carry the product, quantity and offers.
Speaker roles for a counter conversation come from the enrolled shopkeeper voice (speaker.verify): match → shopkeeper,
no_match → customer, uncertain or no enrolment → unknown (and an unknown speaker never makes anything executable).
Raw audio stays in memory until transcribed and is never stored; voice enrolment stores derived features only.

Remote providers (Sarvam): every request actually sent is recorded in sd.provider_usage (business, audio ms, outcome,
error code; migration 0028) and the detected language / chunk timestamps go to sd.utterance_stt. Empty, very short or
silent audio is never sent. A failure is an error event or a 503, never a silent switch to another transcriber.
Meeting uploads can use Sarvam's batch API with diarization (SARVAM_BATCH_DIARIZATION=true): speakers become
"Speaker 1", "Speaker 2"... in order of first appearance (never a name). Realtime audio is never diarized.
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
from ..db import get_engine, one, set_business
from ..errors import ApiError
from ..live.audio import SAMPLE_RATE, Segmenter, resample
from ..live.streams import LiveManager
from ..live.stt import TranscriptionError, audio_problem, batch_client, diarized_segments, get_provider
from . import conversations as C
from . import speaker as SPK
from .core import Member

log = logging.getLogger("secondseat.sunday.live")


class _SundayManager(LiveManager):
    """The Sunday page sends audio only while someone is speaking (browser VAD gate), so a quiet counter sends nothing for
    minutes. The shared manager pauses a stream after IDLE_PAUSE_S without audio and a paused stream refuses audio with
    409 `stream_paused`, which the page treats as terminal: capture used to die at the first word after a quiet minute.
    Here an IDLE pause (never an explicit one) is resumed by the next chunk, and while the page is still open and polling
    (`stream()` calls `touch`), an idle-paused stream is not expired. A closed tab stops polling, so its stream is still
    paused after IDLE_PAUSE_S and stopped (audio dropped) after PAUSED_STOP_S, exactly as before."""

    def pause(self, st, reason: str = "organiser") -> None:
        with st.cond:
            was_active = st.state == "active"
        super().pause(st, reason)
        if was_active:
            st.pause_reason = reason

    def _idle_paused(self, st) -> bool:
        return st.state == "paused" and getattr(st, "pause_reason", None) == "idle"

    def receive(self, st, seq: int, offset_ms: int, pcm: bytes) -> dict:
        with st.cond:
            idle = self._idle_paused(st)
        if idle:
            self.resume(st)
        return super().receive(st, seq, offset_ms, pcm)

    def touch(self, st) -> None:
        import time
        with st.cond:
            if self._idle_paused(st):
                st.paused_at = time.monotonic()


MANAGER = _SundayManager()
_STREAMS: dict[str, dict] = {}   # stream id → {"business_id", "conversation_id", "user": {...}, "kind"}
_LOCK = threading.Lock()
MAX_UPLOAD_SECONDS = 300
MAX_SHOWN_CONFIDENCE = 0.95  # a demo-grade voice match never displays as certainty
CUSTOMER_MAX_SCORE = 0.25  # speaker v2 evaluation: 0 shopkeepers labelled customer at 0.25 (3 at 0.30); see docs/sunday/SPEAKER_EVAL.md


class _Metered:
    """Per-stream wrapper around the shared provider: records each request sent to a REMOTE provider against the
    stream's business. Everything else (name, kind, origin, ready, describe) is the wrapped provider's."""

    def __init__(self, inner, business_id: str, conversation_id: str, source: str):
        self._inner, self._b, self._c, self._source = inner, business_id, conversation_id, source

    def __getattr__(self, k):
        return getattr(self._inner, k)

    def transcribe(self, pcm: bytes, language, final: bool, **kw):
        inner = self._inner
        sent = (final and getattr(inner, "kind", "") == "remote_stt"
                and audio_problem(pcm, min_seconds=getattr(inner, "MIN_SECONDS", 0.25),
                                  max_seconds=getattr(inner, "MAX_SECONDS", None)) is None)
        try:
            tr = inner.transcribe(pcm, language, final, **kw)
        except TranscriptionError as e:
            if sent:
                record_usage(self._b, self._c, inner.name, "rest", self._source, len(pcm) // 32, "failed", e.code)
            raise
        if sent:
            record_usage(self._b, self._c, inner.name, "rest", self._source, len(pcm) // 32, "ok")
        return tr


def record_usage(business_id: str, conversation_id: str | None, provider: str, api: str, source: str, audio_ms: int,
                 outcome: str, error_code: str | None = None) -> None:
    """One durable row per request sent to a remote speech provider. Best effort: a failure to record is logged and
    never breaks transcription (the provider's own dashboard stays the billing authority)."""
    log.info('"stt usage business=%s provider=%s api=%s source=%s audio_ms=%d outcome=%s code=%s"', business_id, provider,
             api, source, audio_ms, outcome, error_code or "-")
    try:
        with get_engine().connect() as conn:
            set_business(conn, business_id)  # row-level security (0029): this background write acts for one business
            conn.execute(text("""insert into sd.provider_usage(business_id, conversation_id, provider, api, source, audio_ms, outcome,
                                 error_code) values (:b, cast(:c as uuid), :p, :a, :s, :ms, :o, :e)"""),
                         {"b": business_id, "c": conversation_id, "p": provider, "a": api, "s": source, "ms": max(0, int(audio_ms)),
                          "o": outcome, "e": error_code if error_code and error_code.replace("_", "").isalpha() else None})
            conn.commit()
    except Exception as e:  # e.g. migration 0028 not applied yet
        log.warning('"stt usage not recorded type=%s"', type(e).__name__)


def _record_stt(conn, business_id: str, utterance_id: int, provider: str, model: str | None, language: str | None,
                probability: float | None, chunks: list[dict], speaker_id: str | None = None) -> None:
    """Language / timestamps / diarization id beside the (immutable) utterance. Only for remote providers."""
    try:
        conn.execute(text("""insert into sd.utterance_stt(utterance_id, business_id, provider, model, language_code, language_probability,
                             chunks, speaker_id) values (:u, :b, :p, :m, :l, :lp, cast(:ch as jsonb), :sp)
                             on conflict (utterance_id) do nothing"""),
                     {"u": utterance_id, "b": business_id, "p": provider, "m": (model or None) and model[:40], "l": language,
                      "lp": probability, "ch": __import__("json").dumps(chunks[:200]), "sp": speaker_id})
        conn.commit()
    except Exception as e:
        conn.rollback()
        log.warning('"stt metadata not recorded type=%s"', type(e).__name__)


def usage_summary(conn, m: Member, days: int = 30) -> dict:
    """Requests, audio seconds and failures per provider for THIS business over the last `days` days."""
    from ..db import rows
    from .core import require_owner
    require_owner(m)
    rs = rows(conn, """select provider, api, count(*) as requests, coalesce(sum(audio_ms), 0) as audio_ms,
                              count(*) filter (where outcome = 'failed') as failures
                       from sd.provider_usage where business_id = :b and created_at >= now() - make_interval(days => :d)
                       group by provider, api order by provider, api""", b=m.business_id, d=days)
    return {"days": days, "items": [{"provider": r["provider"], "api": r["api"], "requests": int(r["requests"]),
                                     "audio_seconds": round(int(r["audio_ms"]) / 1000, 1), "failures": int(r["failures"])}
                                    for r in rs],
            "note": "Requests actually sent to a remote speech provider (refused empty/silent audio is not sent). "
                    "The provider's own dashboard is the billing authority."}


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
        if getattr(st.provider, "kind", "") == "remote_stt" and not r.get("duplicate"):
            _record_stt(conn, m.business_id, u["id"], st.provider.name, getattr(st.provider, "model", None), tr.language,
                        tr.language_probability, [dict(c, start_ms=c["start_ms"] + seg.start_ms, end_ms=c["end_ms"] + seg.start_ms)
                                                  for c in (tr.chunks or [])])
    out = [{"type": "final", "text": u["text"], "utterance_id": u["id"], "speaker_role": u["speaker_role"],
            "speaker_confidence": u["speaker_confidence"], "speaker_label": u["speaker_label"],
            "language_probability": tr.language_probability, **meta}]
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
                        provider=_Metered(prov, m.business_id, cid, "live"), language="en", stream_id=sid,
                        max_active=get_settings().live_max_streams, group=m.business_id,
                        max_per_group=get_settings().sunday_live_max_streams_per_business)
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
    MANAGER.touch(st)  # the page is still there (chunk or event poll): a quiet stream is not expired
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
    raw = raw[:len(raw) - len(raw) % (width * ch)]  # a truncated file: decode its complete frames only (never a 500)
    x = np.frombuffer(raw, dtype="<i2").astype(np.float32)
    if ch == 2:
        x = x.reshape(-1, 2).mean(axis=1)
    if len(x) / rate > MAX_UPLOAD_SECONDS:
        raise ApiError(413, "too_long", f"Recordings are limited to {MAX_UPLOAD_SECONDS // 60} minutes.")
    if rate != SAMPLE_RATE:
        # band-limited polyphase resampling (D-15): no aliasing of > 8 kHz content into the speech band; length
        # floor(n * 16000 / rate) and zero delay, so segment timestamps are unchanged. 16 kHz input is untouched.
        x = np.rint(resample(x, rate, SAMPLE_RATE))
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
    if not segments:  # empty or silent recording: refused before any (billed) request
        raise ApiError(422, "no_speech", "No speech was detected in this recording; nothing was sent for transcription.")
    key = hashlib.sha256(data).hexdigest()[:24]  # the same recording again adds nothing; a different one never collides
    bc = batch_client(get_settings()) if c["kind"] == "meeting" and prov.name == "sarvam" else None
    if bc is not None:
        return _upload_diarized(conn, m, cid, pcm, key, bc, prov)
    profile = _profile(conn, m.business_id) if c["kind"] == "counter" else None
    added = []
    metered = _Metered(prov, m.business_id, cid, "upload")
    for s in segments:
        try:
            tr = metered.transcribe(s.pcm, "en", True, **({"segment_index": s.index} if prov.kind == "development" else {}))
        except TranscriptionError as e:
            raise ApiError(503, "stt_failed", f"Transcription failed ({e.code}); nothing more was added.")
        if not tr.text.strip():
            continue
        role, conf, label = role_for(profile, s.pcm, c["kind"])
        r = C.add_utterance(conn, m, cid, tr.text, role, f"upload-{key}-{s.index}", origin="upload" if prov.origin == "live_stt" else prov.origin,
                            speaker_confidence=conf, speaker_label=label, start_ms=s.start_ms, end_ms=s.end_ms, stt_confidence=tr.confidence)
        if prov.kind == "remote_stt" and not r.get("duplicate"):
            _record_stt(conn, m.business_id, r["utterance"]["id"], prov.name, getattr(prov, "model", None), tr.language,
                        tr.language_probability, [dict(x, start_ms=x["start_ms"] + s.start_ms, end_ms=x["end_ms"] + s.start_ms)
                                                  for x in (tr.chunks or [])])
        added.append(r["utterance"])
    return {"utterances": added, "segments": len(segments), "provider": prov.describe()}


def _wav16(pcm: bytes) -> bytes:
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SAMPLE_RATE); w.writeframes(pcm)
    return b.getvalue()


def _upload_diarized(conn, m: Member, cid: str, pcm: bytes, key: str, bc, prov) -> dict:
    """Meeting recording through Sarvam's batch API with diarization. One utterance per diarized entry, labelled
    "Speaker N" (role participant, confidence 0.4: diarization separates voices, it does not identify people)."""
    audio_ms = len(pcm) // 32
    try:
        out = bc.run(_wav16(pcm), f"{key}.wav")
    except TranscriptionError as e:
        record_usage(m.business_id, cid, "sarvam", "batch", "upload", audio_ms, "failed", e.code)
        raise ApiError(503, "stt_failed", f"Transcription failed ({e.code}); nothing was added.")
    record_usage(m.business_id, cid, "sarvam", "batch", "upload", audio_ms, "ok")
    segs = diarized_segments(out)
    if not segs:
        raise ApiError(502, "no_diarization", "Sarvam returned no speaker-separated transcript; nothing was added.")
    lang = out.get("language_code") if isinstance(out.get("language_code"), str) else None
    from ..live.stt import _lang
    lang = _lang(lang)
    added = []
    for i, s in enumerate(segs):
        r = C.add_utterance(conn, m, cid, s["text"], "participant", f"upload-{key}-d{i}", origin="upload",
                            speaker_confidence=0.4, speaker_label=s["speaker_label"], start_ms=s["start_ms"], end_ms=s["end_ms"],
                            stt_confidence=None)
        if not r.get("duplicate"):
            _record_stt(conn, m.business_id, r["utterance"]["id"], "sarvam", bc.model, lang, None,
                        [{"text": s["text"][:500], "start_ms": s["start_ms"], "end_ms": s["end_ms"]}], speaker_id=s["speaker_id"])
        added.append(r["utterance"])
    return {"utterances": added, "segments": len(segs), "diarized": True,
            "speakers": sorted({s["speaker_label"] for s in segs}, key=lambda x: int(x.split()[-1])), "provider": prov.describe()}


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

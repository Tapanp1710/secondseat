"""Live meeting audio API. Transport is plain HTTP through the existing same-origin /api rewrite (Vercel → Render): the
browser POSTs ordered 16 kHz PCM16 chunks and long-polls for events. WebSockets are not used because the same-origin
rewrite that carries the session cookie does not proxy WebSocket upgrades (see docs/LIVE_MEETING_ARCHITECTURE.md)."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.engine import Connection

from ..auth import current_user, limiter
from ..config import get_settings
from ..db import get_conn, get_engine
from ..live.streams import MAX_CHUNK_BYTES
from ..errors import ApiError
from ..live import service as L
from ..services import meetings as M
from .meetings import _p

router = APIRouter(prefix="/api/meetings")


class StreamIn(BaseModel):
    source_kind: Literal["microphone", "tab_audio"]
    speaker_policy: Literal["organiser_only", "unknown"] = "unknown"
    capture_consent: bool = False
    language: str | None = Field(None, pattern=r"^[a-z]{2}(-[A-Za-z]{2,4})?$")


class SpeakerIn(BaseModel):
    participant_id: int


@router.get("/live/capabilities")
def capabilities(conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    _p(conn, user)
    return L.capabilities()


@router.get("/{session_id}/live/streams")
def streams(session_id: str, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return {"items": L.list_streams(conn, _p(conn, user), session_id)}


@router.post("/{session_id}/live/streams")
def start(session_id: str, body: StreamIn, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return L.start(conn, _p(conn, user), user, session_id, body.model_dump())


@router.post("/{session_id}/live/streams/{stream_id}/chunks")
async def chunk(session_id: str, stream_id: str, request: Request, seq: int = Query(..., ge=0, le=10_000_000),
                offset_ms: int = Query(..., ge=0, le=86_400_000), after: int = Query(0, ge=0),
                conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    limiter.check(f"live:{user['id']}", get_settings().live_chunks_per_minute)
    if request.headers.get("content-type", "").split(";")[0].strip() != "application/octet-stream":
        raise ApiError(415, "unsupported_media_type", "Send audio as application/octet-stream (16 kHz mono PCM16).")
    try:
        declared = int(request.headers.get("content-length", "0"))
    except ValueError:
        declared = 0
    if declared > MAX_CHUNK_BYTES:
        raise ApiError(413, "chunk_too_large", f"A chunk is at most {MAX_CHUNK_BYTES} bytes.")
    buf = bytearray()
    async for part in request.stream():  # capped read: a missing or false content-length cannot make the server buffer more
        buf += part
        if len(buf) > MAX_CHUNK_BYTES:
            raise ApiError(413, "chunk_too_large", f"A chunk is at most {MAX_CHUNK_BYTES} bytes.")
    body = bytes(buf)
    from starlette.concurrency import run_in_threadpool
    return await run_in_threadpool(lambda: L.chunk(conn, _p(conn, user), user, session_id, stream_id, seq, offset_ms, body, after))


@router.get("/{session_id}/live/streams/{stream_id}/events")
def events(session_id: str, stream_id: str, request: Request, after: int = Query(0, ge=0), wait_ms: int = Query(0, ge=0, le=10000)):
    # Long-poll: authenticate and authorise on a short-lived connection, release it, then wait. Holding a pooled
    # connection for up to 10 s per poll would exhaust the pool.
    with get_engine().connect() as conn:
        user = current_user(request, conn)
        ticket = L.events(conn, _p(conn, user), session_id, stream_id, after, wait_ms)
    return L.wait_events(ticket)


@router.post("/{session_id}/live/streams/{stream_id}/{action}")
def control(session_id: str, stream_id: str, action: Literal["pause", "resume", "stop"], conn: Connection = Depends(get_conn),
            user: dict = Depends(current_user)):
    return L.control(conn, _p(conn, user), user, session_id, stream_id, action)


@router.post("/{session_id}/utterances/{utterance_id}/speaker")
def map_speaker(session_id: str, utterance_id: int, body: SpeakerIn, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return M.map_speaker(conn, _p(conn, user), user, session_id, utterance_id, body.participant_id)

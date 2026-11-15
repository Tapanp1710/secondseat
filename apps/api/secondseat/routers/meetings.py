"""Meeting companion API (/api/meetings/*). Mode and consent are chosen explicitly by the organiser at the start; nothing
in a transcript can change them. See services/meetings.py for the pipeline and intervention policy."""
from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.engine import Connection

from ..auth import current_user
from ..db import get_conn, one
from ..errors import ApiError
from ..permissions import principal_for, require
from ..services import meetings as M

router = APIRouter(prefix="/api/meetings")


def _p(conn, user):
    p = principal_for(conn, user)
    require(conn, p, "read_work", {"type": "employee", "id": p.employee_id})  # meetings need a linked, active employee
    return p


class ParticipantIn(BaseModel):
    display_name: str | None = Field(None, max_length=120)
    employee_id: int | None = None
    external: bool = False


class SessionIn(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    mode: Literal["internal", "client", "confidential", "off"]
    consent_confirmed: bool = False
    consent_note: str | None = Field(None, max_length=500)
    project_id: int | None = None
    client_id: int | None = None
    source: Literal["transcript", "browser_companion", "meet_transcript_import"] = "transcript"
    participants: list[ParticipantIn] = Field(default_factory=list, max_length=50)
    occurred_at: datetime | None = None  # when the meeting was held (late ingestion); never after the organisation's now


class UtteranceIn(BaseModel):
    text: str = Field(..., min_length=1, max_length=4000)
    participant_id: int | None = None
    speaker_label: str | None = Field(None, max_length=120)
    client_key: str = Field(..., min_length=4, max_length=80, pattern=r"^[A-Za-z0-9_.:-]+$")
    occurred_at: datetime | None = None  # when it was said (late ingestion); within [meeting start, organisation's now]


class MeetImportIn(BaseModel):
    transcript: dict


@router.post("")
def create(body: SessionIn, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return M.create_session(conn, _p(conn, user), user, body.model_dump())


@router.get("")
def list_(conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return {"items": M.list_sessions(conn, _p(conn, user))}


@router.get("/follow-through")
def follow_through(conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return M.follow_through(conn, _p(conn, user))


@router.get("/prep")
def prep(project_id: int, mode: Literal["internal", "client"] = "internal", conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return M.prep(conn, _p(conn, user), project_id, mode)


@router.get("/{session_id}")
def get(session_id: str, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return M.get_session(conn, _p(conn, user), session_id)


@router.post("/{session_id}/utterances")
def utterance(session_id: str, body: UtteranceIn, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return M.add_utterance(conn, _p(conn, user), user, session_id, body.participant_id, body.speaker_label, body.text, body.client_key,
                           occurred_at=body.occurred_at, origin="typed")


@router.get("/{session_id}/insights")
def insights(session_id: str, include_evidence: bool = False, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    """include_evidence=true adds EVIDENCE history (e.g. statements consistent with earlier meetings); never shown by default."""
    return {"items": M.insights_for(conn, _p(conn, user), session_id, include_evidence)}


@router.get("/{session_id}/shared-view")
def shared(session_id: str, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    p = _p(conn, user)
    M.get_session(conn, p, session_id)  # access check
    return {"items": M.shared_view(conn, session_id),
            "note": "This is everything SecondSeat says to the meeting. Client and confidential meetings get nothing here."}


@router.get("/{session_id}/transcript")
def transcript(session_id: str, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return {"items": M.transcript(conn, _p(conn, user), session_id)}


@router.get("/{session_id}/captures")
def captures(session_id: str, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return {"items": M.captures(conn, _p(conn, user), session_id)}


@router.post("/{session_id}/captures/{capture_id}/confirm")
def confirm(session_id: str, capture_id: int, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return M.decide_capture(conn, _p(conn, user), user, session_id, capture_id, True)


@router.post("/{session_id}/captures/{capture_id}/discard")
def discard(session_id: str, capture_id: int, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return M.decide_capture(conn, _p(conn, user), user, session_id, capture_id, False)


@router.post("/{session_id}/end")
def end(session_id: str, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return M.end_session(conn, _p(conn, user), session_id, user)


@router.post("/{session_id}/import-meet-transcript")
def import_meet(session_id: str, body: MeetImportIn, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    """Offline import of a Google Meet REST v2 transcript export (entries + participants). A Meet display name is not proof of
    identity, so an imported speaker is never attached to a verified participant: speakers are reused only against earlier
    non-verified identities of the same name (keeps re-imports idempotent), and anyone else is added as claimed (signed-in)
    or unverified (anonymous or phone). Imported turns therefore never carry verified attribution."""
    p = _p(conn, user)
    s = M.get_session(conn, p, session_id)
    if not s["is_organiser"]:
        raise ApiError(403, "forbidden", "Only the organiser can import a transcript.")
    by_name = {x["display_name"].lower(): x["id"] for x in s["participants"] if x["identity_status"] != "verified"}
    raw = M._session(conn, session_id)
    M.check_capture_allowed(conn, p, user, raw)  # off or ended: rejected and audited before anything is parsed
    turns = M.parse_meet_transcript(body.transcript)
    # 1. Validate every entry first. A bad entry imports nothing; the error names entries, never their text.
    bad = []
    for u in turns:
        try:
            u["occurred_at"] = M.event_time(conn, M.parse_time(u["start"]), raw, "A transcript entry")[0] if u["start"] else None
        except ApiError as e:
            bad.append(f"{(u['ref'] or '?')[:80]} ({e.detail['code']})")
    if bad:
        code = "future_event" if all("future_event" in b for b in bad) else "invalid_time"
        raise ApiError(422, code, "Nothing was imported. Invalid entries: " + "; ".join(bad[:20]))
    # 2. One transaction: every turn or none. Keys come from the source entry id, so a re-import adds nothing new.
    results = []
    try:
        for i, u in enumerate(turns):
            pid = by_name.get(u["speaker"].lower())
            if pid is None:
                pid = M._add_participant(conn, session_id, u["speaker"], None, s["mode"] == "client",
                                         "claimed" if u["signed_in"] else "unverified")
                by_name[u["speaker"].lower()] = pid
            basis = u["ref"] or f"{i}|{u['start']}|{u['speaker']}|{u['text']}"
            key = "meet-" + hashlib.sha256(basis.encode("utf-8")).hexdigest()[:40]
            results.append(M.add_utterance(conn, p, user, session_id, pid, None, u["text"], key,
                                           source_ref=u["ref"], occurred_at=u["occurred_at"], commit=False, origin="meet_import",
                                           attribution_source="meet_import"))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return {"imported": sum(1 for r in results if not r["duplicate"]), "duplicates": sum(1 for r in results if r["duplicate"]),
            "insights": sum(len(r["insights"]) for r in results), "captures": sum(len(r["captures"]) for r in results)}

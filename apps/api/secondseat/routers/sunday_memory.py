"""Sunday business memory routes (/api/sunday/b/{biz}/memories*). Engine: sunday/memory_engine.py; docs/sunday/MEMORY_ENGINE.md.
Every route resolves the caller's membership of {biz} on the server (core.member). Reading and adding a memory is open to
any member; verifying, marking outdated and running extraction are owner-only. The older ranked meeting search stays at
GET /b/{biz}/memory (routers/sunday.py)."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.engine import Connection

from ..auth import current_user, limiter
from ..db import get_conn
from ..errors import ApiError
from ..sunday import core
from ..sunday import memory_engine as ME

router = APIRouter(prefix="/api/sunday")

DATA_LABEL = ("Business memory: facts Sunday learned from this business's conversations, decisions, orders and meetings, "
              "and what people told it. Each item shows its source and whether it is verified, user-provided or inferred.")
Kind = Literal["customer_preference", "negotiation_outcome", "supplier", "owner_decision", "transaction", "inventory_change",
               "operational_issue", "recurring_problem", "approved_recommendation", "decision_outcome", "meeting", "note"]
Status = Literal["verified", "user_provided", "inferred", "hypothesis", "outdated"]
MemId = int


def _out(i: dict) -> dict:
    return {k: i.get(k) for k in ("id", "kind", "subject", "content", "status", "confidence", "source_type", "source_id", "source_label",
                                  "observed_at", "valid_until", "times_seen", "created_at", "updated_at")}


def _mid(memory_id: int) -> int:
    if not 0 < memory_id < 2**62:
        raise ApiError(404, "not_found", "Memory not found.")
    return memory_id


@router.get("/b/{biz}/memories")
def list_memories(biz: str, q: str = Query("", max_length=200), kind: Kind | None = None, status: Status | None = None,
                  limit: int = Query(50, ge=1, le=200), conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    m = core.member(conn, user, biz)
    return {"items": [_out(i) for i in ME.listing(conn, m.business_id, q=q, kind=kind, status=status, limit=limit)], "data_label": DATA_LABEL}


class MemoryIn(BaseModel):
    kind: Kind = "note"
    subject: str = Field(..., min_length=1, max_length=200)
    content: str = Field(..., min_length=1, max_length=2000)
    valid_days: int | None = Field(None, ge=1, le=3650)


@router.post("/b/{biz}/memories")
def add_memory(biz: str, body: MemoryIn, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    m = core.member(conn, user, biz)
    limiter.check(f"sunday-memory:{user['id']}", 60)
    if not body.subject.strip() or not body.content.strip():
        raise ApiError(422, "invalid_request", "A memory needs a subject and content.")
    try:
        r = ME.remember(conn, m.business_id, kind=body.kind, subject=body.subject, content=body.content, status="user_provided",
                        confidence=0.9, source_type="user", source_id=None, source_label=f"Added by {m.role}",
                        valid_days=body.valid_days, created_by=m.user_id)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return {**_out(r), "outcome": r["outcome"]}


def _mark(biz: str, memory_id: int, status: str, conn: Connection, user: dict) -> dict:
    m = core.member(conn, user, biz)
    core.require_owner(m)
    try:
        r = ME.mark(conn, m.business_id, _mid(memory_id), status, m.user_id)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return {**_out(r), "outcome": r["outcome"]}


@router.post("/b/{biz}/memories/{mid}/verify")
def verify_memory(biz: str, mid: int, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return _mark(biz, mid, "verified", conn, user)


@router.post("/b/{biz}/memories/{mid}/outdated")
def outdate_memory(biz: str, mid: int, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return _mark(biz, mid, "outdated", conn, user)


@router.post("/b/{biz}/memories/extract")
def extract_memories(biz: str, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    m = core.member(conn, user, biz)
    core.require_owner(m)
    limiter.check(f"sunday-memory-extract:{user['id']}", 6)
    try:
        expired = ME.expire_stale(conn, m.business_id)
        written = ME.extract_recent(conn, m.business_id)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return {"written": written, "expired": expired}

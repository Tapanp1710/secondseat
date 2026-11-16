"""Sunday intelligence API: business analytics and the reasoning ("ask") endpoint. Contract:
docs/sunday/INTELLIGENCE_AND_REASONING.md. Every /b/{biz} route resolves the caller's membership on the server
(core.member) and passes only that business id to the engines; nothing in a request selects a business."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.engine import Connection

from ..auth import current_user, limiter
from ..config import get_settings
from ..db import get_conn
from ..errors import ApiError
from ..sunday import analytics as A
from ..sunday import core
from ..sunday import llm as L
from ..sunday import reasoning as RZ

router = APIRouter(prefix="/api/sunday")


@router.get("/b/{biz}/analytics")
def analytics(biz: str, days: int = Query(7), conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    m = core.member(conn, user, biz)
    limiter.check(f"sunday-analytics:{user['id']}", get_settings().sunday_analytics_per_minute)  # several aggregate queries
    if days not in A.ALLOWED_DAYS:
        raise ApiError(422, "invalid_request", "days must be 7, 14 or 30.")
    return A.analytics(conn, m.business_id, days)


class AskIn(BaseModel):
    question: str = Field(..., min_length=1, max_length=RZ.MAX_QUESTION)


@router.post("/b/{biz}/ask")
def ask(biz: str, body: AskIn, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    limiter.check(f"sunday-ask:{user['id']}", get_settings().sunday_ask_per_minute)
    m = core.member(conn, user, biz)
    return RZ.ask(conn, m, body.question)


@router.get("/intel/llm")
def llm_status(user: dict = Depends(current_user)):
    """Which Sunday LLM provider/models are configured and usage counters. No keys, no prompts."""
    return L.llm_status()

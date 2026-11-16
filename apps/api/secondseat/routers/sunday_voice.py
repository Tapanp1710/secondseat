"""Sunday voice pipeline routes: speech-provider health and per-business provider usage. Contract: docs/sunday/VOICE_PIPELINE.md.
Neither route ever returns a key, a provider response body or another business's figures."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.engine import Connection

from ..auth import current_user
from ..config import get_settings
from ..db import get_conn
from ..live.stt import provider_health
from ..sunday import core
from ..sunday import live as L

router = APIRouter(prefix="/api/sunday")


@router.get("/live/provider/health")
def live_provider_health(user: dict = Depends(current_user)):
    """Configured / ready / last error code / counters since process start for the configured speech provider."""
    return provider_health(get_settings())


@router.get("/b/{biz}/live/usage")
def live_usage(biz: str, days: int = Query(30, ge=1, le=366), conn: Connection = Depends(get_conn),
               user: dict = Depends(current_user)):
    """Owner only: requests, audio seconds and failures sent to remote speech providers for this business."""
    return L.usage_summary(conn, core.member(conn, user, biz), days)

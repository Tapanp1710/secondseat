"""Sunday operations API (/api/sunday/*): actions (operations), reports, purchase-order drafts, notifications, alert settings,
the worker health probe and the cron trigger. Contract: docs/sunday/OPERATIONS_ENGINE.md.

Every /b/{biz} route resolves the caller's membership on the server first (core.member: a non-member gets the same 404 as
an unknown business), then checks the owner role where the route changes business state, then looks objects up scoped to
that business (another business's id is the same 404 as a nonexistent one)."""
from __future__ import annotations

import hmac
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.engine import Connection

from ..auth import client_key, current_user, limiter
from ..config import get_settings
from ..db import get_conn
from ..errors import ApiError, not_found
from ..sunday import actions as A
from ..sunday import core
from ..sunday import proactive as P

router = APIRouter(prefix="/api/sunday")
Key = Field(..., min_length=8, max_length=80, pattern=r"^[A-Za-z0-9_.:-]+$")
Id = Field(..., ge=1, le=2**53)


def _m(conn, user, biz):
    return core.member(conn, user, biz)


def _owner(conn, user, biz):
    m = core.member(conn, user, biz)
    core.require_owner(m)
    return m


# ───────────── operations (actions) ─────────────

StatusQ = Literal["open", "all", "proposed", "approved", "executing", "executed", "failed", "rejected", "expired", "cancelled"]


@router.get("/b/{biz}/operations")
def operations(biz: str, status: StatusQ = "open", conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return {"items": A.listing(conn, _m(conn, user, biz), status)}


@router.get("/b/{biz}/operations/{aid}")
def operation(biz: str, aid: int, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return A.get(conn, _m(conn, user, biz), aid)


class POLine(BaseModel):
    product_id: int = Id
    qty_milli: int = Field(..., gt=0, le=100_000_000)


class OperationIn(BaseModel):
    kind: Literal["daily_report", "purchase_order_draft", "reminder", "inventory_adjustment", "supplier_message_draft"]
    idempotency_key: str = Key
    date: str | None = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")                        # daily_report
    lines: list[POLine] | None = Field(None, min_length=1, max_length=50)              # purchase_order_draft, supplier_message_draft
    supplier_id: int | None = Field(None, ge=1, le=2**53)
    note: str | None = Field(None, max_length=500)
    text: str | None = Field(None, min_length=1, max_length=500)                       # reminder
    due_at: datetime | None = None
    product_id: int | None = Field(None, ge=1, le=2**53)                               # inventory_adjustment
    delta_milli: int | None = Field(None, ge=-100_000_000, le=100_000_000)
    reason: str | None = Field(None, min_length=3, max_length=200)


@router.post("/b/{biz}/operations")
def request_operation(biz: str, body: OperationIn, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    m = _owner(conn, user, biz)
    limiter.check(f"sunday-ops:{user['id']}", 60)
    params: dict[str, Any] = body.model_dump(exclude={"kind", "idempotency_key"}, exclude_none=True)
    if "lines" in params:
        params["lines"] = [dict(x) for x in params["lines"]]
    return A.request(conn, m, body.kind, params, body.idempotency_key)


class ApproveIn(BaseModel):
    expected_version: int = Field(..., ge=1)
    idempotency_key: str = Key
    expected_payload_hash: str = Field(..., pattern=r"^[0-9a-f]{64}$")


class CloseIn(BaseModel):
    idempotency_key: str = Key
    reason: str | None = Field(None, max_length=300)


@router.post("/b/{biz}/operations/{aid}/approve")
def approve(biz: str, aid: int, body: ApproveIn, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return A.approve(conn, _owner(conn, user, biz), aid, body.idempotency_key, body.expected_version, body.expected_payload_hash)


@router.post("/b/{biz}/operations/{aid}/reject")
def reject(biz: str, aid: int, body: CloseIn, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return A.reject(conn, _owner(conn, user, biz), aid, body.idempotency_key, body.reason)


@router.post("/b/{biz}/operations/{aid}/cancel")
def cancel(biz: str, aid: int, body: CloseIn, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return A.cancel(conn, _owner(conn, user, biz), aid, body.idempotency_key, body.reason)


@router.get("/b/{biz}/reports")
def reports(biz: str, kind: Literal["daily"] = "daily", conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return {"items": A.reports(conn, _m(conn, user, biz), kind)}


@router.get("/b/{biz}/reports/{rid}")
def report(biz: str, rid: int, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return A.report(conn, _m(conn, user, biz), rid)


@router.get("/b/{biz}/purchase-orders")
def purchase_orders(biz: str, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return {"items": A.purchase_orders(conn, _m(conn, user, biz))}


# ───────────── notifications and alert settings ─────────────

@router.get("/b/{biz}/notifications")
def notifications(biz: str, unread: int = Query(0, ge=0, le=1), conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return P.notifications(conn, _m(conn, user, biz), bool(unread))


@router.post("/b/{biz}/notifications/read-all")
def notifications_read_all(biz: str, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return P.mark_all_read(conn, _m(conn, user, biz))


@router.post("/b/{biz}/notifications/{nid}/read")
def notification_read(biz: str, nid: int, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return P.mark_read(conn, _m(conn, user, biz), nid)


@router.get("/b/{biz}/alert-settings")
def alert_settings(biz: str, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return P.settings(conn, _m(conn, user, biz).business_id)


class AlertSettingsIn(BaseModel):
    enabled_kinds: list[Literal["low_stock", "sales_change", "decision_ageing", "price_anomaly", "unavailable_demand", "follow_up",
                                "reminder"]] | None = Field(None, max_length=7)
    low_stock_days_cover: int | None = Field(None, ge=1, le=60)
    sales_change_pct: int | None = Field(None, ge=5, le=500)
    decision_age_hours: int | None = Field(None, ge=1, le=720)
    price_deviation_pct: int | None = Field(None, ge=1, le=100)
    cooldown_hours: int | None = Field(None, ge=1, le=720)
    # business-level reorder rule (analytics.reorder_calc; products may override): defaults 14 days and 2 x the low-stock level
    reorder_cover_days: int | None = Field(None, ge=1, le=90)
    reorder_level_multiplier: Decimal | None = Field(None, ge=1, le=10, max_digits=3, decimal_places=1)


@router.post("/b/{biz}/alert-settings")
def save_alert_settings(biz: str, body: AlertSettingsIn, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return P.save_settings(conn, _owner(conn, user, biz), body.model_dump())


# ───────────── worker health and cron trigger (no business data) ─────────────

@router.get("/health/worker")
def worker_health(request: Request, conn: Connection = Depends(get_conn)):
    """Unauthenticated liveness probe: queue counts and heartbeat age only (no ids, kinds, errors or business names)."""
    limiter.check(f"sunday-health:{client_key(request)}", 60)
    from ..sunday import jobs
    return jobs.health(conn)


@router.post("/internal/scheduled")
def scheduled(request: Request, conn: Connection = Depends(get_conn)):
    """For the external scheduler (GitHub Actions cron) that wakes a sleeping free instance. Disabled (404) unless
    SUNDAY_CRON_TOKEN is set; the token is compared in constant time and never logged. Enqueues the due periodic jobs and
    runs a bounded batch; returns counts only."""
    token = get_settings().sunday_cron_token
    if not token:
        raise not_found("Route")
    limiter.check(f"sunday-cron:{client_key(request)}", 12)
    given = request.headers.get("x-sunday-cron-token", "")
    if not hmac.compare_digest(given.encode(), token.encode()):
        raise ApiError(401, "unauthenticated", "Invalid scheduler token.")
    from ..sunday import worker
    return worker.run_cron_batch(conn)

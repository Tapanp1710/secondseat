"""Business intelligence routes (read-only). Contract: docs/API_CONTRACT.md, "Additions (v1.5)".

Included by routers/api.py under /api. Every route requires a session; the organisation (database) comes
only from the signed session claim via get_conn.
"""
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.engine import Connection

from ..auth import current_user
from ..db import get_conn
from ..errors import ApiError, not_found
from ..services import business

router = APIRouter()
BIZ_DAYS = (7, 14, 30, 60, 90, 180)


def _days(default: int):
    def dep(days: int = Query(default, description="Look-back window: 7, 14, 30, 60, 90 or 180")) -> int:
        if days not in BIZ_DAYS:
            raise ApiError(422, "invalid_request", f"days must be one of {list(BIZ_DAYS)}.")
        return days
    return dep


@router.get("/business/overview")
def business_overview(days: int = Depends(_days(30)), conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return business.overview(conn, days)


@router.get("/business/products")
def business_products(days: int = Depends(_days(90)), sort: Literal["profit", "revenue", "margin", "returns"] = "profit",
                      conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return business.products(conn, days, sort)


@router.get("/business/customers")
def business_customers(conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return business.customers(conn)


@router.get("/business/marketing")
def business_marketing(conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return business.marketing(conn)


@router.get("/business/couriers")
def business_couriers(days: int = Depends(_days(90)), conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return business.couriers(conn, days)


@router.get("/business/support")
def business_support(days: int = Depends(_days(60)), conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return business.support(conn, days)


@router.get("/business/incidents")
def business_incidents(status: Literal["open", "mitigated", "resolved"] | None = None,
                       conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return business.incidents(conn, status)


@router.get("/business/decisions")
def business_decisions(q: str | None = Query(None, max_length=200),
                       outcome_class: str | None = Query(None, max_length=30, pattern=r"^[a-z_]+$"),
                       category: str | None = Query(None, max_length=60),
                       limit: int = Query(100, ge=1, le=300),
                       conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return business.decisions(conn, q, outcome_class, category, limit)


@router.get("/business/decisions/{decision_id}")
def business_decision(decision_id: int, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    d = business.decision_detail(conn, decision_id)
    if not d:
        raise not_found("Decision")
    return d


@router.get("/memory/discussions")
def memory_discussions(q: str | None = Query(None, max_length=200), decision_id: int | None = None,
                       verification: Literal["verified", "unverified", "contradicted"] | None = None,
                       limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
                       conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    # Discussion posts are seeded organisational records (like ss.memory_items): readable by every role.
    return business.discussions(conn, q, decision_id, verification, limit, offset)

"""Database access. SQLAlchemy Core over psycopg 3; the API connects as ss_api only."""
from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache
from typing import Any

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.pool import Pool

from .config import get_settings
from .request_safety import install_safe_logging

install_safe_logging()  # every process that talks to the database (API, worker, scripts) logs errors without their text


def _normalise(url: str) -> str:
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


@lru_cache
def get_engine() -> Engine:
    s = get_settings()
    return create_engine(
        _normalise(s.database_url),
        pool_size=s.database_pool_size,
        max_overflow=2,
        pool_pre_ping=True,
        pool_recycle=300,
        # statement parameters (transcripts, names, amounts) never appear in an exception's text, so not in any log or
        # stored job error either
        hide_parameters=True,
        # Supabase's transaction pooler cannot keep server-side prepared statements.
        connect_args={"prepare_threshold": None},
    )


def get_conn() -> Iterator[Connection]:
    with get_engine().connect() as conn:
        yield conn


def rows(conn: Connection, sql: str, **params: Any) -> list[dict]:
    return [dict(r._mapping) for r in conn.execute(text(sql), params)]


def one(conn: Connection, sql: str, **params: Any) -> dict | None:
    r = conn.execute(text(sql), params).first()
    return dict(r._mapping) if r else None


def scalar(conn: Connection, sql: str, **params: Any) -> Any:
    return conn.execute(text(sql), params).scalar()


# ───────────── per-request business scope (database row-level security, migration 0029) ─────────────
#
# Sunday's business tables show ss_api only the rows of ONE business: the policies compare business_id with the
# transaction-local setting `sunday.business_id` (sd.current_business()). No setting → no rows (fail closed).
#
# * `set_business(conn, b)` is called by core.member() after the membership check, by job handlers for their job's
#   business, and by the few system paths that act for one business at a time (`acting_for`).
# * The value is kept in `conn.info` and re-applied with set_config(..., true) at the start of EVERY transaction on that
#   connection (routes commit several times). Only transaction-local settings are used: Supabase's transaction pooler
#   hands the server connection to other clients between transactions, so a session-level setting could leak.
# * `conn.info` lives on the pooled DBAPI connection, so it is cleared when the connection is checked out of and
#   returned to the pool: a later request on the same pooled connection starts with no business (tested).
# The listeners are registered on the Engine and Pool classes, so every engine in the process (API, worker, tests) has them.

BUSINESS_KEY = "sunday.business_id"


def _apply(conn: Connection, business_id: str | None) -> None:
    conn.execute(text("select set_config('sunday.business_id', :b, true)"), {"b": business_id or ""})


def set_business(conn: Connection, business_id: str | None) -> None:
    """Scope this connection (the current and every later transaction) to one business, or to none (None)."""
    if business_id is None:
        conn.info.pop(BUSINESS_KEY, None)
    else:
        if not isinstance(business_id, str) or not business_id:
            raise ValueError("business id must be a non-empty string")
        conn.info[BUSINESS_KEY] = business_id
    _apply(conn, business_id)


def clear_business(conn: Connection) -> None:
    """Back to no business scope (no statement is sent unless a transaction is open)."""
    conn.info.pop(BUSINESS_KEY, None)
    if conn.in_transaction() and not conn.invalidated:
        _apply(conn, None)


def current_business(conn: Connection) -> str | None:
    return conn.info.get(BUSINESS_KEY)


@contextmanager
def acting_for(conn: Connection, business_id: str):
    """System paths (scheduler sweeps) that visit businesses one at a time: scoped to `business_id` inside the block, the
    previous scope restored afterwards (also after an error: then it is re-applied at the next transaction)."""
    prev = conn.info.get(BUSINESS_KEY)
    set_business(conn, business_id)
    try:
        yield
    finally:
        if prev is None:
            conn.info.pop(BUSINESS_KEY, None)
        else:
            conn.info[BUSINESS_KEY] = prev
        try:
            if conn.in_transaction() and not conn.invalidated:
                _apply(conn, prev)
        except Exception:  # an aborted transaction: the caller rolls back; the next transaction starts with `prev`
            pass


def business_ids(conn: Connection) -> list[str]:
    """Every business id (sd.businesses is readable without a business scope: sign-in and the scheduler need it)."""
    return [r[0] for r in conn.execute(text("select id from sd.businesses order by id"))]


@event.listens_for(Engine, "begin")
def _apply_business_scope(conn: Connection) -> None:
    b = conn.info.get(BUSINESS_KEY)
    if b:
        cur = conn.connection.dbapi_connection.cursor()
        try:
            cur.execute("select set_config('sunday.business_id', %s, true)", (b,))
        finally:
            cur.close()


@event.listens_for(Pool, "checkout")
def _clear_scope_on_checkout(dbapi_connection, connection_record, connection_proxy) -> None:
    connection_record.info.pop(BUSINESS_KEY, None)


@event.listens_for(Pool, "checkin")
def _clear_scope_on_checkin(dbapi_connection, connection_record) -> None:
    if connection_record is not None:
        connection_record.info.pop(BUSINESS_KEY, None)

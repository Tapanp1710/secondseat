"""Database access. SQLAlchemy Core over psycopg 3; the API connects as ss_api only.

One engine per organisation (lazy, cached). Every organisation is a separate database; a request's
connection is chosen from the signed session claim only (auth.session_org), never from a client header.
"""
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from fastapi import Request
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine

from .config import get_settings


def _normalise(url: str) -> str:
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


_ENGINES: dict[tuple[str, str], Engine] = {}
_LOCK = threading.Lock()


def get_engine(org: str | None = None) -> Engine:
    """Engine for an organisation (default: the DATABASE_URL organisation). Cached per (org, url)."""
    from .orgs import DEFAULT_ORG, url_for
    org = org or DEFAULT_ORG
    url = url_for(org)
    key = (org, url)
    eng = _ENGINES.get(key)
    if eng is None:
        with _LOCK:
            eng = _ENGINES.get(key)
            if eng is None:
                s = get_settings()
                eng = create_engine(
                    _normalise(url),
                    pool_size=s.database_pool_size,
                    max_overflow=2,
                    pool_pre_ping=True,
                    pool_recycle=300,
                    # Supabase's transaction pooler cannot keep server-side prepared statements.
                    connect_args={"prepare_threshold": None},
                )
                eng.ss_org = org  # type: ignore[attr-defined]  # used by org_scope() to key in-process caches
                _ENGINES[key] = eng
    return eng


def org_scope(conn: Connection) -> str:
    """Key that separates in-process caches between organisations (physical databases).
    Registered engines carry their org key; any other engine (scripts, tests) is keyed by its URL."""
    eng = conn.engine
    return getattr(eng, "ss_org", None) or eng.url.render_as_string(hide_password=True)


@contextmanager
def connect(org: str | None = None) -> Iterator[Connection]:
    with get_engine(org).connect() as conn:
        yield conn


def get_conn(request: Request) -> Iterator[Connection]:
    """Request-scoped connection on the caller's organisation (from the signed session claim; default org
    when there is no valid session — such requests are then rejected by current_user if the route needs auth)."""
    from .auth import session_org
    from .errors import ApiError
    from .orgs import DEFAULT_ORG
    try:
        org = session_org(request)
    except ApiError:  # stale claim for an org that is no longer configured: current_user rejects it with 401
        org = DEFAULT_ORG
    with get_engine(org).connect() as conn:
        yield conn


def rows(conn: Connection, sql: str, **params: Any) -> list[dict]:
    return [dict(r._mapping) for r in conn.execute(text(sql), params)]


def one(conn: Connection, sql: str, **params: Any) -> dict | None:
    r = conn.execute(text(sql), params).first()
    return dict(r._mapping) if r else None


def scalar(conn: Connection, sql: str, **params: Any) -> Any:
    return conn.execute(text(sql), params).scalar()

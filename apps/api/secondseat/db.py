"""Database access. SQLAlchemy Core over psycopg 3; the API connects as ss_api only."""
from collections.abc import Iterator
from functools import lru_cache
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine

from .config import get_settings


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

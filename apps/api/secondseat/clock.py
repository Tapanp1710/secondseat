"""The organisation's clock. One place for "now" on the business timeline (ADR-008).

Semantics:
* recorded time  - real system time when a row was written (started_at, spoken_at, created_at, decided_at, audit_events.at).
                   Never altered; used for audit and for ordering ties.
* event time     - when the business event happened on the organisation's clock (occurred_at, made_at, approved_at, ...).
* business dates - due dates, scope delivery dates, scheduled dates. They may lie in the future; nothing rejects them.
* sim_now        - the organisation's current instant: the real time, but never after the end of the sim_as_of day in the
                   organisation's timezone. Monotonic non-decreasing, so ordering is preserved (ties after the sim day: by id).
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy.engine import Connection

from .db import scalar

DEFAULT_TZ = "Asia/Kolkata"

# SQL for sim_now. Bind :sim_asof (a date). The timezone is read from org_settings so callers need no extra parameter.
SIM_NOW = ("least(clock_timestamp(), (cast(:sim_asof as date) + 1)::timestamp at time zone "
           "coalesce((select value from ss.org_settings where key = 'timezone'), '" + DEFAULT_TZ + "') - interval '1 second')")


def org_tz(conn: Connection) -> ZoneInfo:
    name = scalar(conn, "select value from ss.org_settings where key = 'timezone'") or DEFAULT_TZ
    try:
        return ZoneInfo(name)
    except Exception:  # an invalid setting must not break the app; fall back and keep working
        return ZoneInfo(DEFAULT_TZ)


def sim_today(conn: Connection) -> date:
    v = scalar(conn, "select value from ss.org_settings where key = 'sim_as_of'")
    return date.fromisoformat(v) if v else datetime.now(org_tz(conn)).date()


def sim_day_end(conn: Connection) -> datetime:
    """The last instant (minus one second) of the organisation's current day, timezone-aware."""
    return datetime.combine(sim_today(conn) + timedelta(days=1), time.min, org_tz(conn)) - timedelta(seconds=1)


def sim_now(conn: Connection, real_now: datetime | None = None) -> datetime:
    real = real_now or datetime.now(timezone.utc)
    return min(real, sim_day_end(conn))


def day_start(conn: Connection, d: date) -> datetime:
    """Start of a calendar day in the organisation's timezone."""
    return datetime.combine(d, time.min, org_tz(conn))

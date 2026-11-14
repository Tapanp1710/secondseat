"""Organisation registry: one deployment, several physically isolated organisations.

Each organisation lives in its own database. ``DATABASE_URL`` is the default organisation (``saanjh``);
``DATABASE_URL_WOVENWHALE`` (optional) makes ``wovenwhale`` available. Nothing else is configurable from the
client: an authenticated request's database is chosen only from the signed session claim (see db.get_conn).
"""
from __future__ import annotations

import re

from .config import get_settings
from .errors import ApiError

DEFAULT_ORG = "saanjh"
# org key -> Settings attribute holding its database URL (registry order = display order)
_ORG_SETTINGS = {"saanjh": "database_url", "wovenwhale": "database_url_wovenwhale"}
_KEY_RE = re.compile(r"^[a-z][a-z0-9_]{1,30}$")


def available() -> dict[str, str]:
    """{org key: database url} for every configured organisation. Read on each call so settings reloads apply."""
    s = get_settings()
    out: dict[str, str] = {}
    for key, attr in _ORG_SETTINGS.items():
        url = getattr(s, attr, None)
        if url:
            out[key] = url
    return out


def is_available(org: str | None) -> bool:
    return bool(org) and org in available()


def resolve(org: str | None) -> str:
    """Validate a client-supplied org key (only for unauthenticated routes and login). Unknown → 404, revealing nothing."""
    if org is None or org == "":
        return DEFAULT_ORG
    if not _KEY_RE.match(org) or org not in available():
        raise ApiError(404, "unknown_org", "Unknown organisation.")
    return org


def url_for(org: str) -> str:
    urls = available()
    if org not in urls:
        raise ApiError(404, "unknown_org", "Unknown organisation.")
    return urls[org]


def listing() -> list[dict]:
    """[{key, name}] for the available organisations. Names come from each database's ss.org_settings."""
    from .db import connect
    from .services import ops
    out = []
    for key in available():
        try:
            with connect(key) as conn:
                name = ops.sim(conn)["org_name"]
        except Exception:  # an unreachable org is listed by key only; it never breaks the others
            name = key
        out.append({"key": key, "name": name})
    return out

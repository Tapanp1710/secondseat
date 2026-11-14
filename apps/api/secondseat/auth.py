"""Session authentication and role-based access control.

Sessions are signed JWTs in an httpOnly cookie. The browser reaches the API
through a same-origin rewrite, so the cookie is first-party (SameSite=Lax).
"""
import time
import uuid
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Depends, Request, Response
from sqlalchemy import text
from sqlalchemy.engine import Connection

from .config import get_settings
from .db import get_conn, one, org_scope
from .errors import ApiError
from .orgs import DEFAULT_ORG, is_available

COOKIE = "ss_session"
ROLE_RANK = {"viewer": 0, "analyst": 1, "manager": 2, "executive": 3}


def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt(rounds=12)).decode()


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode(), hashed.encode())
    except ValueError:
        return False


def issue_session(response: Response, user: dict, org: str = DEFAULT_ORG) -> None:
    s = get_settings()
    now = datetime.now(timezone.utc)
    token = jwt.encode(
        {"sub": str(user["id"]), "role": user["role"], "org": org, "iat": now, "exp": now + timedelta(hours=s.session_hours),
         "jti": uuid.uuid4().hex},
        s.jwt_secret, algorithm="HS256",
    )
    response.set_cookie(COOKIE, token, httponly=True, secure=s.cookie_secure, samesite="lax",
                        max_age=s.session_hours * 3600, path="/")


def clear_session(response: Response) -> None:
    s = get_settings()
    response.delete_cookie(COOKIE, path="/", secure=s.cookie_secure, httponly=True, samesite="lax")


def _claims(request: Request) -> dict | None:
    """Verified session claims (signature + expiry), decoded once per request; None when absent or invalid."""
    if hasattr(request.state, "ss_claims"):
        return request.state.ss_claims
    token = request.cookies.get(COOKIE)
    claims = None
    if token:
        try:
            claims = jwt.decode(token, get_settings().jwt_secret, algorithms=["HS256"], options={"require": ["exp", "sub"]})
        except jwt.PyJWTError:
            claims = None
    request.state.ss_claims = claims
    return claims


def session_org(request: Request) -> str:
    """The organisation of this request: ONLY the signed `org` claim (tokens issued before multi-org have no
    claim and mean the default org). Without a valid session it is the default org; such a request can only
    reach routes that do not require authentication. A signed claim for an org that is no longer configured → 401."""
    claims = _claims(request)
    if not claims:
        return DEFAULT_ORG
    org = claims.get("org") or DEFAULT_ORG
    if not isinstance(org, str) or not is_available(org):
        raise ApiError(401, "unauthenticated", "Your session is no longer valid. Sign in again.")
    return org


def current_user(request: Request, conn: Connection = Depends(get_conn)) -> dict:
    if not request.cookies.get(COOKIE):
        raise ApiError(401, "unauthenticated", "Sign in to continue.")
    claims = _claims(request)
    if not claims:
        raise ApiError(401, "unauthenticated", "Your session has expired. Sign in again.")
    org = session_org(request)
    if org_scope(conn) != org:  # defence in depth: the connection must be on the claimed org's database
        raise ApiError(401, "unauthenticated", "Your session is no longer valid. Sign in again.")
    # Role is re-read from the database on every request so demotions apply immediately.
    user = one(conn, "select id, email, display_name, role, employee_id from ss.app_users where id = cast(:id as uuid)",
               id=claims["sub"])
    if not user:
        raise ApiError(401, "unauthenticated", "Unknown user.")
    user["id"] = str(user["id"])
    user["org"] = org
    return user


def user_key(user: dict) -> str:
    """Per-user key for in-process state (rate limits): user ids are per-database UUIDs, so key by (org, user)."""
    return f"{user.get('org') or DEFAULT_ORG}:{user['id']}"


def require_role(minimum: str):
    def dep(user: dict = Depends(current_user)) -> dict:
        if ROLE_RANK[user["role"]] < ROLE_RANK[minimum]:
            raise ApiError(403, "forbidden", f"This action requires the {minimum} role or higher.")
        return user
    return dep


def audit(conn: Connection, actor: str, action: str, target: str | None = None, detail: dict | None = None) -> None:
    import json
    conn.execute(text("insert into ss.audit_events(actor, action, target, detail) values (:a, :b, :t, cast(:d as jsonb))"),
                 {"a": actor, "b": action, "t": target, "d": json.dumps(detail or {}, default=str)})


class RateLimiter:
    """Small in-process sliding-window limiter (one Render instance; good enough here)."""

    def __init__(self) -> None:
        self.hits: dict[str, deque] = defaultdict(deque)

    def check(self, key: str, limit: int, window_s: int = 60) -> None:
        now = time.monotonic()
        q = self.hits[key]
        while q and now - q[0] > window_s:
            q.popleft()
        if len(q) >= limit:
            raise ApiError(429, "rate_limited", "Too many requests. Please wait a moment.")
        q.append(now)


limiter = RateLimiter()


def client_key(request: Request) -> str:
    # Render terminates TLS and appends the client IP last-but-one hop; for rate
    # limiting purposes the first X-Forwarded-For entry is sufficient here.
    fwd = request.headers.get("x-forwarded-for", "")
    return (fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "unknown"))

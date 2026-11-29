"""Session authentication and role-based access control.

Sessions are signed JWTs in an httpOnly cookie. The browser reaches the API
through a same-origin rewrite, so the cookie is first-party (SameSite=Lax).
"""
import re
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
from .db import get_conn, one
from .errors import ApiError

COOKIE = "ss_session"
ROLE_RANK = {"viewer": 0, "analyst": 1, "manager": 2, "executive": 3}


def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt(rounds=12)).decode()


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode(), hashed.encode())
    except ValueError:
        return False


def issue_session(response: Response, user: dict) -> None:
    s = get_settings()
    now = datetime.now(timezone.utc)
    token = jwt.encode(
        {"sub": str(user["id"]), "role": user["role"], "iat": now, "exp": now + timedelta(hours=s.session_hours),
         "jti": uuid.uuid4().hex},
        s.jwt_secret, algorithm="HS256",
    )
    response.set_cookie(COOKIE, token, httponly=True, secure=s.cookie_secure, samesite="lax",
                        max_age=s.session_hours * 3600, path="/")


def clear_session(response: Response) -> None:
    s = get_settings()
    response.delete_cookie(COOKIE, path="/", secure=s.cookie_secure, httponly=True, samesite="lax")


_JTI = re.compile(r"[0-9a-f]{32}")
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def _claims(token: str) -> dict | None:
    """The verified claims of a session token, or None. HS256 with the server secret only (never "none" or another
    algorithm); exp, sub and jti required and well formed."""
    try:
        c = jwt.decode(token, get_settings().jwt_secret, algorithms=["HS256"], options={"require": ["exp", "sub", "jti"]})
    except jwt.PyJWTError:
        return None
    if not (isinstance(c.get("jti"), str) and _JTI.fullmatch(c["jti"]) and isinstance(c.get("sub"), str) and _UUID.fullmatch(c["sub"])):
        return None
    return c


def current_user(request: Request, conn: Connection = Depends(get_conn)) -> dict:
    token = request.cookies.get(COOKIE)
    if not token:
        raise ApiError(401, "unauthenticated", "Sign in to continue.")
    claims = _claims(token)
    if claims is None:
        raise ApiError(401, "unauthenticated", "Your session has expired. Sign in again.")
    # Role is re-read from the database on every request so demotions apply immediately; a token whose id was revoked at
    # logout (ss.revoked_sessions, migration 0036) is refused even though its signature and expiry are still valid.
    user = one(conn, """select id, email, display_name, role, employee_id, active,
                               exists (select 1 from ss.revoked_sessions r where r.jti = :j) as revoked
                        from ss.app_users where id = cast(:id as uuid)""", id=claims["sub"], j=claims["jti"])
    if not user or not user["active"] or user["revoked"]:  # deactivated or signed out: access ends immediately
        raise ApiError(401, "unauthenticated", "Your session has ended. Sign in again.")
    del user["revoked"]
    user["id"] = str(user["id"])
    return user


def revoke_session(conn: Connection, request: Request) -> None:
    """Logout: record the presented token's id so no copy of it is accepted again (even before it expires). An absent,
    invalid or expired token needs nothing. Idempotent."""
    token = request.cookies.get(COOKIE)
    claims = _claims(token) if token else None
    if claims is None:
        return
    conn.execute(text("""insert into ss.revoked_sessions(jti, user_id, expires_at)
                         select :j, id, to_timestamp(:e) from ss.app_users where id = cast(:u as uuid)
                         on conflict (jti) do nothing"""), {"j": claims["jti"], "u": claims["sub"], "e": int(claims["exp"])})
    conn.commit()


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
    """Small in-process sliding-window limiter (one Render instance; good enough here). Bounded: keys can be chosen by a
    client (an e-mail, an address), so a lookup never creates a key, idle keys are dropped, and at most MAX_KEYS are kept
    (the least recently used go first)."""

    MAX_KEYS = 50_000
    WINDOW_S = 60

    def __init__(self) -> None:
        self.hits: dict[str, deque] = defaultdict(deque)

    def exceeded(self, key: str, limit: int, window_s: int = 60) -> bool:
        """True when `key` already has `limit` hits in the window (nothing is recorded)."""
        q = self.hits.get(key)
        if q is None:
            return False
        now = time.monotonic()
        while q and now - q[0] > window_s:
            q.popleft()
        if not q:
            del self.hits[key]
            return False
        return len(q) >= limit

    def hit(self, key: str) -> None:
        q = self.hits.pop(key, None) or deque()
        q.append(time.monotonic())
        self.hits[key] = q  # re-inserted last: dict order is least-recently-used first
        if len(self.hits) > self.MAX_KEYS:
            self._shrink()

    def _shrink(self) -> None:
        now = time.monotonic()
        for k in [k for k, q in self.hits.items() if not q or now - q[-1] > self.WINDOW_S]:
            del self.hits[k]
        while len(self.hits) > self.MAX_KEYS:  # still too many live keys: drop the least recently used
            del self.hits[next(iter(self.hits))]

    def check(self, key: str, limit: int, window_s: int = 60) -> None:
        if self.exceeded(key, limit, window_s):
            raise ApiError(429, "rate_limited", "Too many requests. Please wait a moment.")
        self.hit(key)


limiter = RateLimiter()


def client_key(request: Request) -> str:
    """The client address used for per-address rate limits. X-Forwarded-For is trusted only as far as TRUSTED_PROXY_HOPS
    says: with 0 (default) it is ignored and the TCP peer is the client; with N it is the N-th entry from the right (the
    address the outermost of N appending proxies saw). Entries further left are chosen by the client and never used, so a
    forged header cannot pick or rotate another visitor's bucket. Anything that must not be bypassable even when the hop
    count is misconfigured (sign-in failures) is ALSO limited per account (routers/api.py login)."""
    peer = request.client.host if request.client else "unknown"
    hops = get_settings().trusted_proxy_hops
    if hops <= 0:
        return peer
    joined = ",".join(request.headers.getlist("x-forwarded-for"))  # several headers count as one list, in order
    entries = [e.strip() for e in joined.split(",") if e.strip()]
    if len(entries) < hops:  # the header did not pass through every trusted proxy: fall back to the peer
        return peer
    return _ip(entries[-hops]) or peer


def _ip(value: str) -> str | None:
    """A forwarded entry as a canonical IP address (an IPv4 port or a bracketed IPv6 port is dropped), else None."""
    import ipaddress
    v = value.strip()
    if v.startswith("["):
        v = v[1:v.find("]")] if "]" in v else ""
    elif v.count(":") == 1:
        v = v.split(":", 1)[0]
    try:
        return str(ipaddress.ip_address(v))
    except ValueError:
        return None

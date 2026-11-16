"""Request safety: privacy-safe error logging and a request-body size cap (docs/sunday/FINAL_PRODUCT_STATUS.md §3, items 3-4).

Safe error logging
------------------
An exception's text is data, not code: a SQLAlchemy error carries "[SQL: ...]" and "[parameters: ...]" (transcripts,
customer names), a psycopg connection error can carry the connection string, an HTTP client error a URL with a token.
`install_safe_logging()` replaces the process's LogRecord factory once, so EVERY record from every logger (ours,
uvicorn's "Exception in ASGI application", starlette, the job worker, background threads) that carries `exc_info` is
rendered by `safe_traceback()` instead of `traceback.format_exception`: exception type (and chained causes' types), the
Postgres SQLSTATE when there is one, and the stack frames as file:line in function -- never the exception message,
never source lines, never local values. Exception objects passed as plain log arguments are reduced to their type name.
The record keeps everything needed to debug (type, where it happened; the request log line adds the request id, route
template and status).

Body size cap
-------------
`BodySizeLimit` is pure ASGI middleware. A declared Content-Length above the route's cap is refused with 413 before the
application is called. A body without Content-Length (chunked) is, for ordinary JSON routes, read into memory only up to
the cap before the application is called (so an oversized one never reaches a handler); for the streaming audio routes
it is counted while the route reads it and refused as soon as the cap is passed. Routes with their own, stricter limits
(the 25 MB recording upload, live audio chunks, voice samples) get a cap above their own so their own 413/422 answers
are unchanged; every other route gets MAX_REQUEST_BYTES (default 1 MiB).
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import traceback
from collections.abc import Iterable

from starlette.exceptions import HTTPException as StarletteHTTPException

MiB = 1024 * 1024

# ───────────────────────────── safe exception rendering ─────────────────────────────

_MAX_FRAMES = 30
_MAX_CHAIN = 5
_SAFE_NAME = re.compile(r"[^A-Za-z0-9_.<>]")


def _type_name(e: BaseException) -> str:
    t = type(e)
    mod = t.__module__
    name = t.__qualname__ if mod in ("builtins", "__main__") else f"{mod}.{t.__qualname__}"
    return _SAFE_NAME.sub("_", name)[:200]


def _short_path(filename: str) -> str:
    parts = re.split(r"[\\/]+", filename or "?")
    for anchor in ("secondseat", "site-packages"):
        if anchor in parts:
            i = len(parts) - 1 - parts[::-1].index(anchor)
            return "/".join(parts[i if anchor == "secondseat" else i + 1:])
    return "/".join(parts[-2:])


def _sqlstate(e: BaseException) -> str | None:
    orig = getattr(e, "orig", None)  # SQLAlchemy DBAPIError wraps the driver error
    for x in (e, orig):
        code = getattr(x, "sqlstate", None) or getattr(x, "pgcode", None)
        if isinstance(code, str) and re.fullmatch(r"[0-9A-Z]{5}", code):
            return code
    return None


def safe_summary(e: BaseException) -> str:
    """One line: the exception type, the driver's type and SQLSTATE for a database error. Never the message."""
    out = _type_name(e)
    orig = getattr(e, "orig", None)
    if isinstance(orig, BaseException):
        out += f" (driver {_type_name(orig)})"
    code = _sqlstate(e)
    if code:
        out += f" sqlstate={code}"
    return out


def _chain(e: BaseException) -> list[BaseException]:
    seen, out, cur = set(), [], e
    while cur is not None and id(cur) not in seen and len(out) < _MAX_CHAIN:
        seen.add(id(cur))
        out.append(cur)
        cur = cur.__cause__ or (None if cur.__suppress_context__ else cur.__context__)
    return out[::-1]  # oldest first, like a normal traceback


def safe_traceback(e: BaseException) -> str:
    """Traceback text with types and frames only: no exception messages, no source lines, no local values."""
    lines: list[str] = []
    for i, x in enumerate(_chain(e)):
        if i:
            lines.append("  (then)")
        lines.append("Traceback (most recent call last), message withheld:")
        frames = traceback.extract_tb(x.__traceback__)
        if len(frames) > _MAX_FRAMES:
            lines.append(f"  ... {len(frames) - _MAX_FRAMES} earlier frames")
            frames = frames[-_MAX_FRAMES:]
        for f in frames:
            lines.append(f"  {_short_path(f.filename)}:{f.lineno} in {_SAFE_NAME.sub('_', f.name or '?')}")
        lines.append(safe_summary(x))
    return "\n".join(lines)


def _safe_arg(a):
    return f"<{safe_summary(a)}>" if isinstance(a, BaseException) else a


_installed = False


def install_safe_logging() -> None:
    """Idempotent. Every LogRecord created afterwards, by any logger, has its exception rendered by safe_traceback()."""
    global _installed
    if _installed:
        return
    previous = logging.getLogRecordFactory()

    def factory(*args, **kwargs):
        rec = previous(*args, **kwargs)
        ei = rec.exc_info
        if ei and isinstance(ei, tuple) and ei[1] is not None:
            rec.exc_text = safe_traceback(ei[1])  # the formatter appends exc_text as is
            rec.exc_info = None                   # no handler/formatter can re-render the original message
        elif ei:
            rec.exc_info = None
        if isinstance(rec.args, tuple) and any(isinstance(a, BaseException) for a in rec.args):
            rec.args = tuple(_safe_arg(a) for a in rec.args)
        elif isinstance(rec.args, dict) and any(isinstance(v, BaseException) for v in rec.args.values()):
            rec.args = {k: _safe_arg(v) for k, v in rec.args.items()}
        if isinstance(rec.msg, BaseException):
            rec.msg = f"<{safe_summary(rec.msg)}>"
        if rec.name == "uvicorn.access" and isinstance(rec.args, tuple) and len(rec.args) == 5 and isinstance(rec.args[2], str):
            # uvicorn's access line prints the full path: a search query (?q=<words from a transcript or memory>) is data, so
            # only the path is logged, like the request log line in main.py
            a = rec.args
            rec.args = (a[0], a[1], a[2].split("?", 1)[0] + ("?<query>" if "?" in a[2] else ""), a[3], a[4])
        return rec

    logging.setLogRecordFactory(factory)
    _installed = True


def route_template(scope) -> str:
    """The matched route's path template (/api/sunday/b/{biz}/...), never the raw path or query string."""
    route = scope.get("route")
    path = getattr(route, "path_format", None) or getattr(route, "path", None)
    return path if isinstance(path, str) else "<unmatched>"


def log_unhandled(log: logging.Logger, e: BaseException, rid: str, method: str, scope) -> None:
    fields = {"event": "unhandled_error", "rid": rid, "method": method, "route": route_template(scope), "status": 500,
              "type": safe_summary(e)}
    log.error("%s", json.dumps(fields), exc_info=(type(e), e, e.__traceback__))


# ───────────────────────────── request-body size cap ─────────────────────────────

class BodyTooLarge(StarletteHTTPException):
    def __init__(self, limit: int) -> None:
        super().__init__(status_code=413, detail={"code": "request_too_large",
                                                  "message": f"The request body is larger than {limit} bytes."})


# Routes that read their own (raw, streamed) bodies and enforce their own limits. Their caps sit ABOVE the route's own
# limit so the route's own answer (413 too_large / chunk_too_large, 422 invalid_chunk, 413 too_long) is unchanged.
STREAMING_ROUTES: list[tuple[re.Pattern, int]] = [
    (re.compile(r"^/api/sunday/b/[^/]+/conversations/[^/]+/upload/?$"), 32 * MiB),       # route: 25 MiB + duration
    (re.compile(r"^/api/sunday/b/[^/]+/speaker/(?:enrol|verify)/?$"), 4 * MiB),           # route: 64000 * 30 bytes
    (re.compile(r"^/api/sunday/b/[^/]+/conversations/[^/]+/live/[^/]+/chunks/?$"), 1 * MiB),  # route: 64000 bytes
    (re.compile(r"^/api/meetings/[^/]+/live/streams/[^/]+/chunks/?$"), 1 * MiB),          # route: 64000 bytes
]
# JSON routes that legitimately carry more than the default (a full Google Meet transcript export).
LARGE_JSON_ROUTES: list[tuple[re.Pattern, int]] = [
    (re.compile(r"^/api/meetings/[^/]+/import-meet-transcript/?$"), 5 * MiB),
]


def _content_length(scope) -> int | None:
    vals = [v for k, v in scope.get("headers") or () if k == b"content-length"]
    if not vals:
        return None
    try:
        n = int(vals[0])
    except ValueError:
        return None
    return n if n >= 0 else None


# Before a 413 is sent for a body that is still arriving, the rest of it is read and discarded (bounded): closing a connection
# with unread request data makes the TCP stack send a reset, and the client then usually sees "connection reset" instead of
# the 413 (reproduced with httpx: 7 of 8 oversized requests lost their 413). Beyond these bounds the request is abusive and
# the connection is simply closed.
DRAIN_MAX_BYTES = 64 * MiB
DRAIN_MAX_SECONDS = 5.0


async def _drain(receive, already: int = 0) -> None:
    """Read and discard the rest of the request body, at most DRAIN_MAX_BYTES in all and DRAIN_MAX_SECONDS."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + DRAIN_MAX_SECONDS
    total = already
    while total <= DRAIN_MAX_BYTES:
        left = deadline - loop.time()
        if left <= 0:
            return
        try:
            message = await asyncio.wait_for(receive(), timeout=left)
        except asyncio.TimeoutError:
            return
        if message["type"] != "http.request":
            return
        total += len(message.get("body", b""))
        if not message.get("more_body", False):
            return


async def _send_413(send, limit: int) -> None:
    body = json.dumps({"error": BodyTooLarge(limit).detail}).encode()
    await send({"type": "http.response.start", "status": 413,
                "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()),
                            (b"connection", b"close")]})
    await send({"type": "http.response.body", "body": body})


class BodySizeLimit:
    def __init__(self, app, default_limit: int,
                 streaming: Iterable[tuple[re.Pattern, int]] = STREAMING_ROUTES,
                 large_json: Iterable[tuple[re.Pattern, int]] = LARGE_JSON_ROUTES) -> None:
        self.app = app
        self.default_limit = int(default_limit)
        self.streaming = list(streaming)
        self.large_json = list(large_json)

    def limit_for(self, path: str) -> tuple[int, bool]:
        """(cap in bytes, streamed?) for a request path."""
        for rx, cap in self.streaming:
            if rx.match(path):
                return max(cap, self.default_limit), True
        for rx, cap in self.large_json:
            if rx.match(path):
                return max(cap, self.default_limit), False
        return self.default_limit, False

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        limit, streamed = self.limit_for(scope.get("path") or "")
        declared = _content_length(scope)
        if declared is not None and declared > limit:
            # a client that asked "Expect: 100-continue" has not sent the body: answer at once (reading would invite it)
            expects = any(k == b"expect" and v.lower() == b"100-continue" for k, v in scope.get("headers") or ())
            if declared <= DRAIN_MAX_BYTES and not expects:
                await _drain(receive)  # discarded, never stored or parsed: only so the client can read the 413
            return await _send_413(send, limit)  # refused before the application (and any handler) runs

        started = False
        body_done = declared == 0

        async def send_wrapper(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                if message.get("status") == 413 and not body_done:
                    await _drain(receive)  # a route's own 413 (e.g. the 25 MB upload limit): let the client read it
            await send(message)

        if declared is None and not streamed:
            # no length: read at most `limit` bytes now, so an oversized body never reaches a handler
            buffered, total = [], 0
            while True:
                message = await receive()
                if message["type"] == "http.request":
                    total += len(message.get("body", b""))
                    if total > limit:
                        buffered.clear()
                        if message.get("more_body", False):
                            await _drain(receive, total)
                        return await _send_413(send, limit)
                    buffered.append(message)
                    if not message.get("more_body", False):
                        break
                else:  # http.disconnect
                    buffered.append(message)
                    break

            body_done = True

            async def replay():
                return buffered.pop(0) if buffered else await receive()
            inner_receive = replay
        else:
            total = 0

            async def counting():
                nonlocal total, body_done
                message = await receive()
                if message["type"] == "http.request":
                    total += len(message.get("body", b""))
                    if not message.get("more_body", False):
                        body_done = True
                    if total > limit:
                        raise BodyTooLarge(limit)
                else:
                    body_done = True
                return message
            inner_receive = counting

        try:
            await self.app(scope, inner_receive, send_wrapper)
        except BodyTooLarge:
            if started:
                raise
            if not body_done:
                await _drain(receive, total)
            await _send_413(send, limit)


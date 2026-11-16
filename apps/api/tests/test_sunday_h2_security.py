"""H2 security: unexpected errors are logged without their text (transcripts, SQL parameters, credentials, tokens), and a
request-body size cap refuses oversized bodies with 413 before any handler runs, without changing the upload/audio
routes' own limits or the per-field 422 limits (secondseat/request_safety.py)."""
import asyncio
import logging

import pytest
from sqlalchemy import create_engine, text

from test_sunday_api import FOUNDER, OWNER_URL, RAVI, k, login, seeded

pytestmark = [seeded]

TRANSCRIPT = "Ravi bhaiya do kilo basmati aath sau rupaye mein final karo"
PASSWORD = "hunter2-Sup3rSecret"
PG_URL = "postgresql://ss_owner:Pg-Passw0rd-xyz@db.internal.example:5432/prod"
TOKEN = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ1MSJ9.c2lnbmF0dXJlLXZhbHVl"
API_KEY = "sk-live-0123456789abcdefABCDEF"
SECRETS = [TRANSCRIPT, "basmati aath sau", PASSWORD, "Pg-Passw0rd-xyz", PG_URL, TOKEN, API_KEY]


class _Collect(logging.Handler):
    """A plain handler on the ROOT logger with a normal formatter: what a real log sink would receive."""
    def __init__(self):
        super().__init__(level=logging.DEBUG)
        self.setFormatter(logging.Formatter("%(levelname)s %(name)s %(message)s"))
        self.lines: list[str] = []

    def emit(self, record):
        self.lines.append(self.format(record) + " " + repr(record.args) + " " + str(record.exc_info))

    @property
    def text(self):
        return "\n".join(self.lines)


@pytest.fixture()
def logs(caplog):
    caplog.set_level(logging.DEBUG)
    h = _Collect()
    root = logging.getLogger()
    root.addHandler(h)
    old = root.level
    root.setLevel(logging.DEBUG)
    try:
        yield caplog, h
    finally:
        root.removeHandler(h)
        root.setLevel(old)


def _all_text(caplog, h):
    fmt = logging.Formatter("%(message)s")
    return caplog.text + "\n" + "\n".join(fmt.format(r) for r in caplog.records) + "\n" + h.text


def _assert_clean(blob):
    for s in SECRETS:
        assert s not in blob, f"secret leaked into logs: {s[:12]}..."


def _meeting(c, biz="kirana"):
    return c.post(f"/api/sunday/b/{biz}/conversations", json={"kind": "counter", "consent": True}).json()["id"]


def _utt(text_=TRANSCRIPT, **extra):
    return {"text": text_, "speaker_role": "customer", "client_key": k(), **extra}


# ───────────── 1. unexpected errors are logged without their text ─────────────

def test_unhandled_route_error_logs_type_rid_and_route_but_no_transcript_or_secret(app, logs, monkeypatch):
    from secondseat.sunday import conversations as C
    caplog, h = logs
    c = login(app, RAVI)
    cid = _meeting(c)

    def boom(conn, m, cid_, text_, *a, **kw):
        raise RuntimeError(f"could not store {text_!r} password={PASSWORD} dsn={PG_URL} "
                           f"Authorization: Bearer {TOKEN} api_key={API_KEY}")
    monkeypatch.setattr(C, "add_utterance", boom)
    r = c.post(f"/api/sunday/b/kirana/conversations/{cid}/utterances", json=_utt(),
               headers={"x-request-id": "h2-rid-unhandled-1", "authorization": f"Bearer {TOKEN}", "x-api-key": API_KEY})
    assert r.status_code == 500
    assert r.json()["error"] == {"code": "internal_error", "message": "Something went wrong.", "request_id": "h2-rid-unhandled-1"}
    blob = _all_text(caplog, h)
    _assert_clean(blob)
    assert "RuntimeError" in blob and "h2-rid-unhandled-1" in blob
    assert "/api/sunday/b/{biz}/conversations/{cid}/utterances" in blob  # route template, not the raw path
    assert "test_sunday_h2_security.py" in blob and "in boom" in blob   # where it happened (frames kept)
    assert '"status": 500' in blob
    assert all(r_.exc_info is None for r_ in caplog.records)             # nothing left for a handler to re-render


def test_sqlalchemy_error_from_a_route_never_logs_sql_parameters(app, logs, monkeypatch):
    from secondseat.sunday import conversations as C
    caplog, h = logs
    c = login(app, RAVI)
    cid = _meeting(c)

    def bad_sql(conn, m, cid_, text_, *a, **kw):  # a real database error whose parameters are the transcript + secrets
        conn.execute(text("select cast(:t as integer)"), {"t": f"{text_} {PASSWORD} {PG_URL} {TOKEN} {API_KEY}"})
    monkeypatch.setattr(C, "add_utterance", bad_sql)
    r = c.post(f"/api/sunday/b/kirana/conversations/{cid}/utterances", json=_utt(), headers={"x-request-id": "h2-rid-sql-1"})
    assert r.status_code == 500 and TRANSCRIPT not in r.text
    blob = _all_text(caplog, h)
    _assert_clean(blob)
    assert "[parameters" not in blob and "[SQL" not in blob
    assert "DataError" in blob and "sqlstate=22P02" in blob and "h2-rid-sql-1" in blob


def test_app_engine_hides_parameters_from_exception_text():
    from secondseat.db import get_engine
    with get_engine().connect() as conn:
        with pytest.raises(Exception) as ei:
            conn.execute(text("select cast(:t as integer)"), {"t": TRANSCRIPT})
    msg = str(ei.value)
    assert "[SQL parameters hidden due to hide_parameters=True]" in msg and "[parameters:" not in msg
    # NOTE: Postgres' own message can still quote a bad value ('invalid input syntax for type integer: "..."'), which is
    # why the log path never renders exception messages at all (tests above).


def test_logging_alone_withholds_parameters_even_from_an_engine_that_shows_them(logs):
    """Defence in depth: an engine WITHOUT hide_parameters (a script, a test owner engine) still logs no parameters."""
    caplog, h = logs
    eng = create_engine(OWNER_URL.replace("postgresql://", "postgresql+psycopg://", 1))
    try:
        with eng.connect() as conn:
            try:
                conn.execute(text("select cast(:t as integer)"), {"t": f"{TRANSCRIPT} {PASSWORD}"})
            except Exception as e:
                assert TRANSCRIPT in str(e) and "[parameters" in str(e)  # precondition: the raw text DOES carry them
                logging.getLogger("secondseat").exception("db failure")
                logging.getLogger("uvicorn.error").error("Exception in ASGI application", exc_info=e)
                logging.getLogger("secondseat.sunday").warning("job failed: %s", e)
                logging.getLogger("secondseat.sunday").warning("job failed: %(err)s", {"err": e})
    finally:
        eng.dispose()
    blob = _all_text(caplog, h)
    _assert_clean(blob)
    assert "[parameters" not in blob and "[SQL" not in blob
    assert blob.count("sqlalchemy.exc.DataError") >= 4 and "psycopg.errors.InvalidTextRepresentation" in blob


def test_chained_connection_error_keeps_types_but_not_the_connection_string(logs):
    caplog, h = logs
    try:
        try:
            raise ConnectionError(f"could not connect to {PG_URL}")
        except ConnectionError as inner:
            raise ValueError(f"retry failed for token {TOKEN}") from inner
    except ValueError:
        logging.getLogger("secondseat.worker").exception("sunday worker iteration failed")
    blob = _all_text(caplog, h)
    _assert_clean(blob)
    assert "ConnectionError" in blob and "ValueError" in blob and "test_chained_connection_error" in blob


def test_config_errors_never_echo_the_bad_value():
    """The Settings side stays as before: hide_input_in_errors, and the new MAX_REQUEST_BYTES field is bounded."""
    from pydantic import ValidationError
    from secondseat.config import Settings
    with pytest.raises(ValidationError) as ei:
        Settings(DATABASE_URL=PG_URL, JWT_SECRET="short-" + PASSWORD)
    assert PASSWORD not in str(ei.value) and PG_URL not in str(ei.value)
    with pytest.raises(ValidationError):
        Settings(DATABASE_URL="postgresql://x", JWT_SECRET="x" * 40, MAX_REQUEST_BYTES=10)
    assert Settings(DATABASE_URL="postgresql://x", JWT_SECRET="x" * 40).max_request_bytes == 1024 * 1024


# ───────────── 2. request-body size cap ─────────────

def _pad(n):
    return {**_utt("two kilo rice"), "padding": "x" * n}


def test_oversized_json_with_content_length_is_413_before_the_handler(app, monkeypatch):
    from secondseat.sunday import conversations as C
    c = login(app, RAVI)
    cid = _meeting(c)
    calls = []
    monkeypatch.setattr(C, "add_utterance", lambda *a, **kw: calls.append(1) or {"ok": True})
    url = f"/api/sunday/b/kirana/conversations/{cid}/utterances"
    assert c.post(url, json=_pad(500_000)).status_code == 200 and calls == [1]  # under the cap: the handler runs
    r = c.post(url, json=_pad(1_100_000))
    assert r.status_code == 413 and r.json()["error"]["code"] == "request_too_large"
    assert calls == [1]                                    # the handler never ran
    assert r.headers.get("x-request-id") and r.headers.get("x-content-type-options") == "nosniff"


def test_oversized_json_without_content_length_is_413_before_the_handler(app, monkeypatch):
    import json
    from secondseat.sunday import conversations as C
    c = login(app, RAVI)
    cid = _meeting(c)
    calls = []
    monkeypatch.setattr(C, "add_utterance", lambda *a, **kw: calls.append(1) or {"ok": True})
    url = f"/api/sunday/b/kirana/conversations/{cid}/utterances"

    def chunks(body):
        for i in range(0, len(body), 65536):
            yield body[i:i + 65536]
    small = json.dumps(_pad(100_000)).encode()
    r = c.post(url, content=chunks(small), headers={"content-type": "application/json"})
    assert r.status_code == 200 and calls == [1]
    big = json.dumps(_pad(1_200_000)).encode()
    r = c.post(url, content=chunks(big), headers={"content-type": "application/json"})
    assert r.status_code == 413 and r.json()["error"]["code"] == "request_too_large" and calls == [1]


def test_unauthenticated_oversized_body_is_413_not_parsed():
    from fastapi.testclient import TestClient
    from secondseat.main import app
    r = TestClient(app).post("/api/auth/login", json={"email": "a@b.c", "password": "x" * 2_000_000})
    assert r.status_code == 413 and r.json()["error"]["code"] == "request_too_large"


def test_chunked_body_stops_being_read_once_the_cap_is_passed():
    """ASGI level: a body with no Content-Length is read only up to the cap; the app is never called."""
    from secondseat.request_safety import BodySizeLimit
    called, reads, sent = [], [0], []

    async def inner(scope, receive, send):
        called.append(1)

    async def receive():
        reads[0] += 1
        return {"type": "http.request", "body": b"x" * 100_000, "more_body": reads[0] < 1000}  # 100 MB offered

    async def send(m):
        sent.append(m)
    mw = BodySizeLimit(inner, default_limit=1024 * 1024)
    scope = {"type": "http", "method": "POST", "path": "/api/sunday/b/kirana/orders",
             "headers": [(b"transfer-encoding", b"chunked")]}
    asyncio.run(mw(scope, receive, send))
    # 11 x 100 kB > 1 MiB: the app is never called and nothing more is kept. The rest is read and DISCARDED before the 413 (QA:
    # closing with unread data reset the connection and clients lost the 413), bounded by DRAIN_MAX_BYTES, never the 100 MB.
    from secondseat.request_safety import DRAIN_MAX_BYTES
    assert not called and sent[0]["status"] == 413 and 11 < reads[0] <= DRAIN_MAX_BYTES // 100_000 + 1 < 1000

    # a streamed audio route: counted while the route reads, refused as soon as its cap is passed
    reads[0], sent[:] = 0, []

    async def reader(scope, receive, send):
        while (await receive()).get("more_body"):
            pass
    mw = BodySizeLimit(reader, default_limit=1024 * 1024)
    scope = {**scope, "path": "/api/sunday/b/kirana/conversations/c1/upload"}
    asyncio.run(mw(scope, receive, send))
    # refused at the 32 MiB cap (336 x 100 kB); the rest is drained (discarded) up to DRAIN_MAX_BYTES, not the 1000 chunks offered
    assert sent[0]["status"] == 413 and 336 <= reads[0] <= 336 + DRAIN_MAX_BYTES // 100_000 + 1


def test_every_body_route_has_a_cap_and_only_the_audio_and_import_routes_exceed_the_default(app):
    from secondseat.request_safety import BodySizeLimit
    mw = BodySizeLimit(None, default_limit=1024 * 1024)
    big, n = {}, 0
    for path, ops in app.openapi()["paths"].items():
        if set(ops) & {"post", "put", "patch", "delete"}:
            n += 1
            cap, _ = mw.limit_for(path.replace("{", "").replace("}", ""))
            assert cap >= 1024 * 1024
            if cap > 1024 * 1024:
                big[path] = cap
    assert n >= 60  # every body-accepting route was seen
    assert big == {
        "/api/sunday/b/{biz}/conversations/{cid}/upload": 32 * 1024 * 1024,
        "/api/sunday/b/{biz}/speaker/enrol": 4 * 1024 * 1024,
        "/api/sunday/b/{biz}/speaker/verify": 4 * 1024 * 1024,
        "/api/meetings/{session_id}/import-meet-transcript": 5 * 1024 * 1024,
    }


def test_24mb_upload_passes_the_cap_and_26mb_gets_the_routes_own_413(app, monkeypatch):
    from secondseat.sunday import live as L
    c = login(app, FOUNDER)
    cid = c.post("/api/sunday/b/wovenwhale/conversations", json={"kind": "meeting", "consent": True}).json()["id"]
    got = []
    monkeypatch.setattr(L, "upload", lambda conn, m, cid_, data: got.append(len(data)) or {"bytes": len(data)})
    url = f"/api/sunday/b/wovenwhale/conversations/{cid}/upload"
    hdr = {"content-type": "application/octet-stream"}
    r = c.post(url, content=b"\0" * (24 * 1024 * 1024), headers=hdr)
    assert r.status_code == 200 and r.json() == {"bytes": 24 * 1024 * 1024}
    r = c.post(url, content=b"\0" * (25 * 1024 * 1024), headers=hdr)
    assert r.status_code == 200  # exactly the route's limit still works
    r = c.post(url, content=b"\0" * (26 * 1024 * 1024), headers=hdr)
    assert r.status_code == 413 and r.json()["error"]["code"] == "too_large"  # the route's own answer, unchanged
    assert got == [24 * 1024 * 1024, 25 * 1024 * 1024]


def test_audio_chunk_and_voice_sample_routes_keep_their_own_limits(app):
    c = login(app, RAVI)
    hdr = {"content-type": "application/octet-stream"}
    r = c.post("/api/sunday/b/kirana/conversations/x/live/y/chunks?seq=0&offset_ms=0", content=b"\0" * 64_002, headers=hdr)
    assert r.status_code == 413 and r.json()["error"]["code"] == "too_large"
    r = c.post("/api/sunday/b/kirana/speaker/enrol", content=b"\0" * (64000 * 30 + 2), headers=hdr)
    assert r.status_code == 413 and r.json()["error"]["code"] == "too_large"
    r = c.post("/api/meetings/x/live/streams/y/chunks?seq=0&offset_ms=0", content=b"\0" * 64_002, headers=hdr)
    assert r.status_code in (403, 404, 413)
    if r.status_code == 413:
        assert r.json()["error"]["code"] == "chunk_too_large"


def test_per_field_limits_still_return_422(app):
    c = login(app, RAVI)
    cid = _meeting(c)
    r = c.post(f"/api/sunday/b/kirana/conversations/{cid}/utterances", json=_utt("x" * 4001))
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_request"
    r = c.post("/api/sunday/b/kirana/orders", json={"items": [{"product_id": 1, "qty_milli": 1}] * 51, "idempotency_key": k()})
    assert r.status_code == 422
    r = c.post("/api/sunday/b/kirana/ask", json={"question": "x" * 5000})
    assert r.status_code == 422

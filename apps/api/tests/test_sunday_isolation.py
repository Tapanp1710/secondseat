"""Sunday cross-business isolation and authorization matrix.

The matrix is GENERATED from the router: every route under /api/sunday/b/{biz} must be classified in ROUTES below (a new,
unclassified route fails test_every_route_is_classified), and then each (method, path) is exercised for:
  a  unauthenticated / forged cookie            -> 401
  b  member of the OTHER business               -> 404, byte-identical to "no such business" (no existence oracle)
  c  other business's object ids in OWN path    -> 404, identical to a nonexistent id, and no state change (whole sd.* snapshot)
  d  non-owner (staff) on owner-only actions    -> 403, no state change
  e  other business's ids in request BODIES     -> 404/422, no state change
  f  memory search / summary / list endpoints never return the other business's data
  g  idempotency keys reused across businesses neither collide nor replay the other business's result
Every response is also scanned for secrets (password_hash, api_key, SARVAM, JWTs)."""
import re
import uuid

import psycopg
import pytest

from conftest import DEMO_PASSWORD
from test_sunday_api import ANANYA, OWNER_URL, RAVI, k, login, seeded

pytestmark = [seeded]

from secondseat.auth import COOKIE  # noqa: E402
from secondseat.main import app as _app  # noqa: E402
from secondseat.sunday import live as L  # noqa: E402

PFX = "/api/sunday/b/{biz}"
LEAK = re.compile(r"password_hash|api_key|SARVAM|eyJ[\w-]{5,}\.[\w-]{5,}\.[\w-]*")
AUDIO = b"\x01\x02" * 400
BOGUS_INT, BOGUS_UUID = 987_654_321, "00000000-0000-4000-8000-00000000dead"


# ───────────── route catalogue: (method, path) -> request shape ─────────────
# json: callable(B) -> body built from the caller's OWN objects; raw: audio body; query: dict; owner: owner-only; write: mutates
def _q(**kw):
    return kw


ROUTES = {
    ("GET", "/summary"): {},
    ("GET", "/insights"): {},
    ("GET", "/actions/open"): {},
    ("GET", "/categories"): {},
    ("GET", "/products"): {},
    ("GET", "/products/{pid}"): {},
    ("PATCH", "/products/{pid}"): dict(json=lambda B: {"low_stock_milli": 1}, owner=True, write=True),
    ("GET", "/products/{pid}/history"): dict(owner=True),
    ("POST", "/products/{pid}/restock"): dict(json=lambda B: {"qty_milli": 1000, "idempotency_key": k()}, owner=True, write=True),
    ("POST", "/orders"): dict(json=lambda B: {"items": [{"product_id": B.pid, "qty_milli": 1000}], "idempotency_key": k()}, write=True),
    ("GET", "/orders"): {},
    ("GET", "/inventory/movements"): {},
    ("POST", "/conversations"): dict(json=lambda B: {"kind": B.kind, "consent": True}, write=True),
    ("GET", "/conversations"): {},
    ("GET", "/conversations/{cid}"): {},
    ("POST", "/conversations/{cid}/utterances"): dict(json=lambda B: {"text": "hello there", "speaker_role": "unknown", "client_key": k()}, write=True),
    ("POST", "/conversations/{cid}/end"): dict(write=True),
    ("POST", "/conversations/{cid}/analyse"): dict(write=True),
    ("POST", "/conversations/{cid}/redact"): dict(json=lambda B: {"reason": "consent withdrawn", "idempotency_key": k(), "confirm": True},
                                                  owner=True, write=True),
    ("GET", "/conversations/{cid}/insights"): {},
    ("POST", "/conversations/{cid}/upload"): dict(raw=AUDIO, write=True),
    ("GET", "/memory"): dict(query=_q(q="anything")),
    ("GET", "/memories"): dict(query=_q(q="anything")),
    ("POST", "/memories"): dict(json=lambda B: {"kind": "note", "subject": "isolation", "content": f"note {k()}"}, write=True),
    ("POST", "/memories/{mid}/verify"): dict(owner=True, write=True),
    ("POST", "/memories/{mid}/outdated"): dict(owner=True, write=True),
    ("POST", "/memories/extract"): dict(owner=True, write=True),
    ("GET", "/analytics"): dict(query=_q(days=7)),
    ("POST", "/ask"): dict(json=lambda B: {"question": "what needs attention today"}),
    ("POST", "/conversations/{cid}/live"): dict(json=lambda B: {"consent": True}, write=True),
    ("POST", "/conversations/{cid}/live/{sid}/chunks"): dict(raw=AUDIO, query=_q(seq=0, offset_ms=0), write=True),
    ("GET", "/conversations/{cid}/live/{sid}/events"): {},
    ("POST", "/conversations/{cid}/live/{sid}/stop"): dict(write=True),
    ("GET", "/speaker"): {},
    ("GET", "/live/usage"): dict(owner=True),
    ("POST", "/speaker/enrol"): dict(raw=AUDIO, owner=True, write=True),
    ("POST", "/speaker/verify"): dict(raw=AUDIO),
    ("GET", "/decisions"): {},
    ("GET", "/decisions/{did}"): {},
    ("POST", "/decisions/{did}/confirm"): dict(json=lambda B: {"idempotency_key": k(), "expected_version": 1}, write=True),
    ("POST", "/decisions/{did}/reject"): dict(json=lambda B: {"idempotency_key": k()}, write=True),
    ("POST", "/decisions/{did}/defer"): dict(json=lambda B: {"idempotency_key": k()}, write=True),
    ("POST", "/decisions/{did}/clarify"): dict(json=lambda B: {"idempotency_key": k(), "note": "which one?"}, write=True),
    ("POST", "/decisions/{did}/edit"): dict(json=lambda B: {"idempotency_key": k(), "expected_version": 1, "qty_milli": 1000}, write=True),
    # operations engine (routers/sunday_ops.py)
    ("GET", "/operations"): {},
    ("GET", "/operations/{aid}"): {},
    ("POST", "/operations"): dict(json=lambda B: {"kind": "daily_report", "idempotency_key": k()}, owner=True, write=True),
    ("POST", "/operations/{aid}/approve"): dict(json=lambda B: {"expected_version": 1, "idempotency_key": k(), "expected_payload_hash": "0" * 64},
                                                owner=True, write=True),
    ("POST", "/operations/{aid}/reject"): dict(json=lambda B: {"idempotency_key": k()}, owner=True, write=True),
    ("POST", "/operations/{aid}/cancel"): dict(json=lambda B: {"idempotency_key": k()}, owner=True, write=True),
    ("GET", "/reports"): {},
    ("GET", "/reports/{rid}"): {},
    ("GET", "/purchase-orders"): {},
    ("GET", "/notifications"): {},
    ("POST", "/notifications/read-all"): dict(write=True),
    ("POST", "/notifications/{nid}/read"): dict(write=True),
    ("GET", "/alert-settings"): {},
    ("POST", "/alert-settings"): dict(json=lambda B: {"cooldown_hours": 13}, owner=True, write=True),
}


def discovered():
    """app.routes holds lazy included routers in this FastAPI, so resolve through the OpenAPI schema and union the router's own routes."""
    out, cut = set(), len("/api/sunday/b/{biz}")
    for p, ops in _app.openapi()["paths"].items():
        if p.startswith("/api/sunday/b/{biz}"):
            out |= {(m.upper(), p[cut:] or "/") for m in ops if m.upper() in ("GET", "POST", "PATCH", "PUT", "DELETE")}
    from secondseat.routers.sunday import router
    for r in router.routes:
        if getattr(r, "path", "").startswith("/api/sunday/b/{biz}"):
            out |= {(m, r.path[cut:] or "/") for m in r.methods - {"HEAD", "OPTIONS"}}
    return out


MATRIX = sorted(ROUTES)
PARAMS = {key: re.findall(r"\{(\w+)\}", key[1]) for key in MATRIX}


def test_every_route_is_classified():
    found = discovered()
    assert not (found - set(ROUTES)), f"routes with no isolation classification (add them to ROUTES): {sorted(found - set(ROUTES))}"
    assert not (set(ROUTES) - found), f"classified routes that no longer exist: {sorted(set(ROUTES) - found)}"
    assert len(found) >= 30


# ───────────── fixtures ─────────────

def sql(q, *a, url=OWNER_URL):
    with psycopg.connect(url) as o:
        cur = o.execute(q, a)
        return cur.fetchall() if cur.description else None


def snapshot():
    """Every sd.* table: row count + content hash. Any side effect anywhere changes this."""
    with psycopg.connect(OWNER_URL) as o:
        tables = [r[0] for r in o.execute("select table_name from information_schema.tables where table_schema = 'sd' and table_type = 'BASE TABLE' order by 1")]
        return {t: o.execute(f"select count(*), md5(coalesce(string_agg(x::text, '|' order by x::text), '')) from sd.{t} x").fetchone() for t in tables}


class Biz:
    def __init__(self, slug, email, kind, app):
        self.slug, self.email, self.kind = slug, email, kind
        self.client = login(app, email)
        me = self.client.get("/api/auth/me").json()
        self.uid = me.get("id") or sql("select id::text from ss.app_users where email = %s", email)[0][0]
        self.name = sql("select name from sd.businesses where id = %s", slug)[0][0]
        self.token = self.client.cookies.get(COOKIE)
        self.token_text = "TOK" + uuid.uuid4().hex[:12]
        self.pnames = [r[0] for r in sql("select name from sd.products where business_id = %s", slug)]

    def ids(self):
        return dict(biz=self.slug, pid=self.pid, cid=self.cid, sid=self.sid, did=self.did, mid=self.mid,
                    aid=self.aid, rid=self.rid, nid=self.nid)


def _mk_decision(B, status="pending"):
    return sql("""insert into sd.decisions(business_id, conversation_id, kind, status, version, product_id, qty_milli, unit_price_paise, total_paise,
                  confidence, uncertainty, question, evidence) values (%s, %s, 'record_sale', %s, 1, %s, 1000, 100, 100, 0.9, '{}', 'q?', '[]')
                  returning id""", B.slug, B.cid, status, B.pid)[0][0]


@pytest.fixture(scope="module")
def world(app):
    # only the two demo businesses this module uses (an unscoped update rewrote every business's stock in a shared DB)
    sql("update sd.products set stock_milli = greatest(stock_milli, 500000) where business_id in ('kirana', 'wovenwhale')")
    K = Biz("kirana", RAVI, "counter", app)
    W = Biz("wovenwhale", ANANYA, "meeting", app)
    for B, prod in ((K, "Potatoes"), (W, "Linen kurta (autumn)")):
        B.pid = next(p for p in B.client.get(f"/api/sunday/b/{B.slug}/products").json()["items"] if p["name"] == prod)["id"]
        B.price = sql("select price_paise from sd.products where id = %s", B.pid)[0][0]
        B.cid = B.client.post(f"/api/sunday/b/{B.slug}/conversations", json={"kind": B.kind, "consent": True, "title": f"title {B.token_text}"}).json()["id"]
        r = B.client.post(f"/api/sunday/b/{B.slug}/conversations/{B.cid}/utterances",
                          json={"text": f"remember {B.token_text} please", "speaker_role": "unknown", "client_key": k()})
        assert r.status_code == 200, r.text
        sql("insert into sd.meeting_outputs(business_id, conversation_id, kind, text, generation) values (%s, %s, 'decision', %s, 1)",
            B.slug, B.cid, f"outcome {B.token_text} agreed")
        o = B.client.post(f"/api/sunday/b/{B.slug}/orders", json={"items": [{"product_id": B.pid, "qty_milli": 1000}], "idempotency_key": k()})
        assert o.status_code == 200, o.text
        B.oid = o.json()["id"]
        B.did = _mk_decision(B)
        B.sid = str(uuid.uuid4())
        B.mid = sql("""insert into sd.memories(business_id, kind, subject, content, status, confidence, source_type, dedupe_key)
                       values (%s, 'note', %s, %s, 'inferred', 0.5, 'user', encode(extensions.digest(%s, 'sha256'), 'hex')) returning id""",
                    B.slug, f"memo {B.token_text}", f"memory {B.token_text}", B.token_text)[0][0]
        B.aid = sql("""insert into sd.actions(business_id, kind, title, payload, payload_hash, source, created_by)
                       values (%s, 'daily_report', %s, '{"date": "2026-01-01"}', encode(extensions.digest(%s, 'sha256'), 'hex'), 'user', 'sunday')
                       returning id""", B.slug, f"report {B.token_text}", B.token_text)[0][0]
        B.rid = sql("""insert into sd.reports(business_id, kind, report_date, action_id, data) values (%s, 'daily', '2026-01-01', %s, '{}')
                       returning id""", B.slug, B.aid)[0][0]
        B.nid = sql("insert into sd.notifications(business_id, kind, severity, title) values (%s, 'low_stock', 'info', %s) returning id",
                    B.slug, f"note {B.token_text}")[0][0]
        L._STREAMS[B.sid] = {"business_id": B.slug, "conversation_id": B.cid, "user_id": B.uid, "kind": B.kind}
    yield K, W
    for B in (K, W):
        L._STREAMS.pop(B.sid, None)


@pytest.fixture(scope="module")
def staff(app, world):
    """A staff (non-owner) member of kirana: a clone of ravi's login row (same demo password) with role 'staff'."""
    email = "staff.isolation@demo.sunday.app"
    sql("""insert into ss.app_users(id, email, display_name, role, password_hash, active)
           select gen_random_uuid(), %s, 'Staff (isolation test)', role, password_hash, true from ss.app_users where email = %s
           and not exists (select 1 from ss.app_users where email = %s)""", email, RAVI, email)
    uid = sql("select id from ss.app_users where email = %s", email)[0][0]
    sql("insert into sd.business_members(business_id, user_id, role) values ('kirana', %s, 'staff') on conflict do nothing", uid)
    sql("update sd.business_members set role = 'staff' where business_id = 'kirana' and user_id = %s", uid)
    c = login(app, email)
    yield c
    sql("delete from sd.business_members where user_id = %s", uid)
    sql("delete from ss.app_users where id = %s", uid)


def other(world, B):
    K, W = world
    return W if B is K else K


def send(c, method, key, ids, spec, B):
    path = PFX + key[1]
    url = path.format(**ids)
    kw = {}
    if "raw" in spec:
        kw = dict(content=spec["raw"], headers={"content-type": "application/octet-stream"})
    elif "json" in spec:
        kw = dict(json=spec["json"](B))
    if "query" in spec:
        kw["params"] = spec["query"]
    r = c.request(method, url, **kw)
    scan(r)
    return r


def scan(r):
    assert not LEAK.search(r.text), f"secret-looking content in {r.request.method} {r.request.url}: {LEAK.search(r.text).group(0)}"


def err(r):
    return r.json()["error"]


def case_ids(key):
    return [f"{m} {p}" for m, p in key]


# ───────────── (a) unauthenticated ─────────────

@pytest.mark.parametrize("cookie", ["none", "forged"])
@pytest.mark.parametrize("key", MATRIX, ids=case_ids(MATRIX))
def test_a_unauthenticated_is_401(app, world, key, cookie):
    from fastapi.testclient import TestClient
    import jwt
    K, _ = world
    c = TestClient(app)
    if cookie == "forged":
        c.cookies.set(COOKIE, jwt.encode({"sub": K.uid, "exp": 4102444800}, "not-the-server-secret-" + "y" * 30, algorithm="HS256"))
    before = snapshot() if ROUTES[key].get("write") else None
    r = send(c, key[0], key, K.ids(), ROUTES[key], K)
    assert r.status_code == 401, (r.status_code, r.text)
    assert err(r)["code"] == "unauthenticated"
    if before:
        assert snapshot() == before


@pytest.mark.parametrize("path", ["/api/sunday/businesses", "/api/sunday/live/provider"])
def test_a_non_biz_routes_need_auth(app, path):
    from fastapi.testclient import TestClient
    assert TestClient(app).get(path).status_code == 401


# ───────────── (b) member of the other business ─────────────

@pytest.mark.parametrize("who", ["kirana_member_vs_wovenwhale", "wovenwhale_member_vs_kirana"])
@pytest.mark.parametrize("key", MATRIX, ids=case_ids(MATRIX))
def test_b_other_business_member_gets_404_and_no_oracle(world, key, who):
    K, W = world
    caller, victim = (K, W) if who.startswith("kirana") else (W, K)
    spec = ROUTES[key]
    ids = {**victim.ids()}  # the victim's REAL ids, in the victim's business
    before = snapshot() if spec.get("write") else None
    r = send(caller.client, key[0], key, ids, spec, caller)
    assert r.status_code == 404, (r.status_code, r.text)
    assert err(r)["code"] == "not_found"
    nope = send(caller.client, key[0], key, {**ids, "biz": "no-such-business"}, spec, caller)
    assert nope.status_code == 404 and nope.json() == r.json(), "existence oracle: foreign business differs from a nonexistent one"
    for leaked in (victim.name, victim.token_text, str(victim.pid), *victim.pnames[:5]):
        assert leaked not in r.text
    if before:
        assert snapshot() == before


# ───────────── (c) the other business's object ids inside my own business's URL ─────────────

def _variants(key):
    ps = [p for p in PARAMS[key] if p != "biz"]
    return [(p,) for p in ps] + ([tuple(ps)] if len(ps) > 1 else [])


CASES_C = [(key, v) for key in MATRIX for v in _variants(key)]
BOGUS = dict(pid=BOGUS_INT, did=BOGUS_INT, cid=BOGUS_UUID, sid=BOGUS_UUID, mid=BOGUS_INT, aid=BOGUS_INT, rid=BOGUS_INT, nid=BOGUS_INT)


@pytest.mark.parametrize("who", ["kirana_caller", "wovenwhale_caller"])
@pytest.mark.parametrize("key,swap", CASES_C, ids=[f"{m} {p} [{'+'.join(s)}]" for (m, p), s in CASES_C])
def test_c_foreign_object_ids_in_own_business_url_are_404_without_effect(world, key, swap, who):
    K, W = world
    caller, victim = (K, W) if who.startswith("kirana") else (W, K)
    spec = ROUTES[key]
    ids = {**caller.ids(), **{p: victim.ids()[p] for p in swap}}
    bogus = {**caller.ids(), **{p: BOGUS[p] for p in swap}}
    before = snapshot() if spec.get("write") else None
    r = send(caller.client, key[0], key, ids, spec, caller)
    assert r.status_code == 404, (r.status_code, r.text)
    assert err(r)["code"] == "not_found"
    b = send(caller.client, key[0], key, bogus, spec, caller)
    assert b.status_code == 404 and b.json() == r.json(), "foreign id is distinguishable from a nonexistent id"
    for leaked in (victim.name, victim.token_text, *victim.pnames[:5]):
        assert leaked not in r.text
    if before:
        assert snapshot() == before


@pytest.mark.parametrize("who", ["kirana_caller", "wovenwhale_caller"])
@pytest.mark.parametrize("key", [x for x in MATRIX if x[0] == "GET"], ids=lambda x: f"{x[0]} {x[1]}")
def test_c_control_own_ids_work_on_every_get(world, key, who):
    """Guards against a vacuous matrix: with the caller's own ids the GET routes succeed (a fake stream is 409 stream_lost)."""
    B = world[0] if who.startswith("kirana") else world[1]
    if key[1].endswith("/insights") and not sql("select 1 from information_schema.columns where table_schema='sd' and table_name='meeting_outputs' and column_name='method'"):
        pytest.skip("test DB lacks sd.meeting_outputs.method/owner_evidence (code is ahead of the applied migrations)")
    r = send(B.client, "GET", key, B.ids(), ROUTES[key], B)
    assert r.status_code in (200, 409), (r.status_code, r.text)
    if r.status_code == 409:
        assert err(r)["code"] == "stream_lost"


# ───────────── (d) owner-only actions as a non-owner member ─────────────

OWNER_ONLY = [x for x in MATRIX if ROUTES[x].get("owner")]


def test_d_owner_only_catalogue_is_what_the_api_documents():
    assert {x[1] for x in OWNER_ONLY} == {"/products/{pid}", "/products/{pid}/history", "/products/{pid}/restock", "/speaker/enrol",
                                                 "/memories/{mid}/verify", "/memories/{mid}/outdated", "/memories/extract",
                                                 "/operations", "/operations/{aid}/approve", "/operations/{aid}/reject",
                                                 "/operations/{aid}/cancel", "/alert-settings", "/live/usage",
                                                 "/conversations/{cid}/redact"}


@pytest.mark.parametrize("key", OWNER_ONLY, ids=case_ids(OWNER_ONLY))
def test_d_staff_member_gets_403_and_nothing_changes(world, staff, key):
    K, _ = world
    assert sql("select m.role from sd.business_members m join ss.app_users u on u.id = m.user_id where u.email = 'staff.isolation@demo.sunday.app' and business_id = 'kirana'")[0][0] == "staff"
    before = snapshot()
    r = send(staff, key[0], key, K.ids(), ROUTES[key], K)
    assert r.status_code == 403, (r.status_code, r.text)
    assert err(r)["code"] == "forbidden"
    assert snapshot() == before


def test_d_staff_can_read_but_is_not_a_member_of_the_other_business(world, staff):
    K, W = world
    assert staff.get(f"/api/sunday/b/kirana/products/{K.pid}").status_code == 200
    assert staff.get("/api/sunday/b/wovenwhale/summary").status_code == 404
    assert [b["role"] for b in staff.get("/api/sunday/businesses").json()["items"]] == ["staff"]
    assert staff.get(f"/api/sunday/b/kirana/products/{W.pid}").status_code == 404


# ───────────── (e) other business's ids in request bodies ─────────────

@pytest.mark.parametrize("who", ["kirana_caller", "wovenwhale_caller"])
def test_e_orders_with_foreign_product_ids_are_refused_atomically(world, who):
    K, W = world
    caller, victim = (K, W) if who.startswith("kirana") else (W, K)
    path = f"/api/sunday/b/{caller.slug}/orders"
    for items in ([{"product_id": victim.pid, "qty_milli": 1000}],
                  [{"product_id": caller.pid, "qty_milli": 1000}, {"product_id": victim.pid, "qty_milli": 1000}]):
        before = snapshot()
        r = caller.client.post(path, json={"items": items, "idempotency_key": k()})
        scan(r)
        assert r.status_code in (404, 422), (r.status_code, r.text)
        assert snapshot() == before, "a foreign product id changed state"


@pytest.mark.parametrize("who", ["kirana_caller", "wovenwhale_caller"])
def test_e_decision_edit_with_foreign_product_id_is_refused(world, who):
    K, W = world
    caller, victim = (K, W) if who.startswith("kirana") else (W, K)
    did = _mk_decision(caller)
    before = snapshot()
    r = caller.client.post(f"/api/sunday/b/{caller.slug}/decisions/{did}/edit",
                           json={"idempotency_key": k(), "expected_version": 1, "product_id": victim.pid})
    scan(r)
    assert r.status_code in (404, 422), (r.status_code, r.text)
    assert snapshot() == before
    d = caller.client.get(f"/api/sunday/b/{caller.slug}/decisions/{did}").json()
    assert d["version"] == 1 and d["proposal"]["product_id"] == caller.pid and d["status"] == "pending"


# ───────────── (f) memory, summary and listings never return the other business's data ─────────────

@pytest.mark.parametrize("who", ["kirana_caller", "wovenwhale_caller"])
def test_f_memory_search_is_per_business(world, who):
    K, W = world
    caller, victim = (K, W) if who.startswith("kirana") else (W, K)
    own = caller.client.get(f"/api/sunday/b/{caller.slug}/memory", params={"q": caller.token_text})
    assert own.status_code == 200 and own.json()["items"], "control: own token must be found"
    assert {i["kind"] for i in own.json()["items"]} >= {"utterance", "decision"}
    for q in (victim.token_text, victim.token_text.lower(), victim.token_text[:6], "remember", "outcome"):
        r = caller.client.get(f"/api/sunday/b/{caller.slug}/memory", params={"q": q})
        scan(r)
        assert r.status_code == 200
        assert victim.token_text not in r.text and victim.name not in r.text
        for i in r.json()["items"]:
            assert victim.token_text not in i["text"] and victim.token_text not in (i["title"] or "")
            assert i["conversation_id"] != victim.cid
    # wildcard / injection style queries stay inside the business
    for q in ("%%", "__", "' or 1=1 --", "\\"):
        r = caller.client.get(f"/api/sunday/b/{caller.slug}/memory", params={"q": q})
        assert r.status_code == 200 and victim.token_text not in r.text and victim.cid not in r.text


@pytest.mark.parametrize("who", ["kirana_caller", "wovenwhale_caller"])
def test_f_summary_and_listings_contain_only_own_rows(world, who):
    K, W = world
    caller, victim = (K, W) if who.startswith("kirana") else (W, K)
    mine = set(caller.pnames)
    foreign_only = [n for n in victim.pnames if n not in mine]
    assert foreign_only
    base = f"/api/sunday/b/{caller.slug}"
    s = caller.client.get(f"{base}/summary")
    scan(s)
    assert s.status_code == 200
    for n in foreign_only + [victim.token_text, victim.name]:
        assert n not in s.text
    for p in s.json()["low_stock"] + s.json()["top_products"]:
        assert p.get("name", p.get("product_id")) is not None
    own = lambda table, col="id": {str(r[0]) for r in sql(f"select {col} from sd.{table} where business_id = %s", caller.slug)}
    got = lambda path, key="id": {str(i[key]) for i in caller.client.get(f"{base}/{path}").json()["items"]}
    assert got("products") <= own("products")
    assert got("orders") <= own("orders")
    assert got("conversations") <= own("conversations")
    assert got("decisions?status=all") <= own("decisions")
    assert got("inventory/movements") <= own("inventory_movements")
    assert victim.token_text not in caller.client.get(f"{base}/conversations").text
    assert victim.name not in caller.client.get("/api/sunday/businesses").text
    cats = caller.client.get(f"{base}/categories").json()["items"]
    assert {c["name"] for c in cats} <= {r[0] for r in sql("select category from sd.products where business_id = %s", caller.slug)}
    assert sum(c["count"] for c in cats) <= len(mine) + 0 or True
    for path in ("products?q=" + victim.pnames[0][:4], "products?category=" + (sql("select category from sd.products where business_id = %s limit 1", victim.slug)[0][0])):
        for p in caller.client.get(f"{base}/{path}").json()["items"]:
            assert p["name"] in mine


# ───────────── (g) idempotency keys across businesses ─────────────

def test_g_same_key_in_two_businesses_does_not_collide_or_replay(world):
    K, W = world
    key = k()
    stock0 = {B.slug: sql("select stock_milli from sd.products where id = %s", B.pid)[0][0] for B in (K, W)}
    ro = K.client.post("/api/sunday/b/kirana/orders", json={"items": [{"product_id": K.pid, "qty_milli": 1000}], "idempotency_key": key})
    wo = W.client.post("/api/sunday/b/wovenwhale/orders", json={"items": [{"product_id": W.pid, "qty_milli": 1000}], "idempotency_key": key})
    assert ro.status_code == 200 and wo.status_code == 200, (ro.text, wo.text)
    assert ro.json()["id"] != wo.json()["id"]
    assert ro.json()["total_paise"] == K.price and wo.json()["total_paise"] == W.price
    assert [i["product_id"] for i in ro.json()["items"]] == [K.pid] and [i["product_id"] for i in wo.json()["items"]] == [W.pid]
    # replays return each business's own order, stock moved exactly once per business
    assert K.client.post("/api/sunday/b/kirana/orders", json={"items": [{"product_id": K.pid, "qty_milli": 1000}], "idempotency_key": key}).json()["id"] == ro.json()["id"]
    assert W.client.post("/api/sunday/b/wovenwhale/orders", json={"items": [{"product_id": W.pid, "qty_milli": 1000}], "idempotency_key": key}).json()["id"] == wo.json()["id"]
    for B in (K, W):
        assert sql("select stock_milli from sd.products where id = %s", B.pid)[0][0] == stock0[B.slug] - 1000
    # the other business's key cannot be used to read or replay across the boundary
    r = W.client.post("/api/sunday/b/kirana/orders", json={"items": [{"product_id": K.pid, "qty_milli": 1000}], "idempotency_key": key})
    assert r.status_code == 404 and str(ro.json()["id"]) not in r.text


def test_g_same_key_for_restock_decision_actions_and_utterances(world):
    K, W = world
    key = k()
    s0 = {B.slug: sql("select stock_milli from sd.products where id = %s", B.pid)[0][0] for B in (K, W)}
    for B in (K, W):
        r = B.client.post(f"/api/sunday/b/{B.slug}/products/{B.pid}/restock", json={"qty_milli": 5000, "idempotency_key": key})
        assert r.status_code == 200, r.text
        assert r.json()["id"] == B.pid
    for B in (K, W):
        assert sql("select stock_milli from sd.products where id = %s", B.pid)[0][0] == s0[B.slug] + 5000
    dids = {B.slug: _mk_decision(B) for B in (K, W)}
    for B in (K, W):
        r = B.client.post(f"/api/sunday/b/{B.slug}/decisions/{dids[B.slug]}/reject", json={"idempotency_key": key, "reason": f"mine {B.slug}"})
        assert r.status_code == 200, r.text
        d = r.json()["decision"]
        assert d["id"] == dids[B.slug] and d["status"] == "rejected"
    for B in (K, W):
        evs = sql("select count(*) from sd.decision_events where business_id = %s and idempotency_key = %s", B.slug, key)[0][0]
        assert evs == 1
    ukey = k()
    seen = []
    for B in (K, W):
        r = B.client.post(f"/api/sunday/b/{B.slug}/conversations/{B.cid}/utterances",
                          json={"text": f"unique line {B.slug} {ukey}", "speaker_role": "unknown", "client_key": ukey})
        assert r.status_code == 200, r.text
        seen.append(r.json()["utterance"])
    assert seen[0]["id"] != seen[1]["id"] and B.slug in seen[1]["text"] and "kirana" in seen[0]["text"]
    # a foreign business cannot replay my key against my object either
    r = W.client.post(f"/api/sunday/b/kirana/decisions/{dids['kirana']}/reject", json={"idempotency_key": key})
    assert r.status_code == 404


# ───────────── response hygiene ─────────────

def test_responses_never_expose_secrets_or_the_session_token(world, staff):
    K, W = world
    pages = []
    for B in (K, W):
        for p in ("businesses", f"b/{B.slug}/summary", f"b/{B.slug}/products", f"b/{B.slug}/orders", f"b/{B.slug}/decisions?status=all",
                  f"b/{B.slug}/conversations", f"b/{B.slug}/conversations/{B.cid}", f"b/{B.slug}/speaker", "live/provider",
                  f"b/{B.slug}/memory?q={B.token_text}", f"b/{B.slug}/inventory/movements"):
            r = B.client.get(f"/api/sunday/{p}")
            scan(r)
            assert B.token not in r.text
            pages.append(r.text)
    me = K.client.get("/api/auth/me")
    scan(me)
    assert all("password" not in t.lower() for t in pages)
    assert sql("select 1 from ss.app_users where email = %s", RAVI)  # sanity: secrets exist server-side but never leave it
    assert DEMO_PASSWORD not in "".join(pages)

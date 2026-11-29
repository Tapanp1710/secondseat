"""Round 10 public-demo hardening (docs/hackathon/SECURITY_RELEASE_AUDIT.md, findings F1-F3).

F1 shared owner login -> per-visitor isolated synthetic shops (scripts/provision_demo_visitors.py) and a batch reset that
   only deactivates logins (scripts/retire_demo_visitors.py).
F2 one shared sign-in bucket behind the proxy -> client address from TRUSTED_PROXY_HOPS (never a client-chosen
   X-Forwarded-For entry); per address only FAILED sign-ins lock out, plus an all-attempts cap; per-account limit kept.
F3 development settings -> production refuses insecure cookies / plain-http origins, Host allow-list, API docs off.

Synthetic values only."""
import os
import subprocess
import sys
import uuid
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request

from secondseat.auth import client_key
from secondseat.config import Settings, get_settings

API_DIR = Path(__file__).resolve().parents[1]
REPO = API_DIR.parents[1]
sys.path.insert(0, str(REPO / "scripts"))

WRONG = "Synthetic-wrong-password-1"


def _req(peer: str, xff: str | None) -> Request:
    headers = [(b"x-forwarded-for", xff.encode())] if xff is not None else []
    return Request({"type": "http", "method": "POST", "path": "/", "headers": headers, "client": (peer, 1234),
                    "query_string": b""})


# ───────────── F2: which address is the client (no database) ─────────────

def test_forwarded_for_is_ignored_by_default(monkeypatch):
    monkeypatch.setattr(get_settings(), "trusted_proxy_hops", 0)
    assert client_key(_req("10.0.0.5", "203.0.113.7")) == "10.0.0.5"
    assert client_key(_req("10.0.0.5", None)) == "10.0.0.5"


@pytest.mark.parametrize("hops,xff,expected", [
    (1, "203.0.113.7", "203.0.113.7"),                       # the edge appended the real address
    (1, "198.51.100.66, 203.0.113.7", "203.0.113.7"),        # forged left entry never chosen
    (1, "1.1.1.1, 2.2.2.2, 203.0.113.7", "203.0.113.7"),     # nor any number of them
    (2, "198.51.100.66, 203.0.113.7, 10.1.1.1", "203.0.113.7"),  # two appending proxies (e.g. CDN, then host edge)
    (2, "203.0.113.7", "10.0.0.5"),                          # too few entries: header bypassed a proxy -> TCP peer
    (1, "", "10.0.0.5"),
])
def test_forwarded_for_trusts_only_the_configured_hops(monkeypatch, hops, xff, expected):
    monkeypatch.setattr(get_settings(), "trusted_proxy_hops", hops)
    assert client_key(_req("10.0.0.5", xff)) == expected


# ───────────── F3: production configuration (no database) ─────────────

_BASE = {"DATABASE_URL": "postgresql://u:p@localhost:1/x", "JWT_SECRET": "s" * 40}


def test_production_problems():
    bad = Settings(**{"APP_ENV": "production", "COOKIE_SECURE": "false", "ALLOWED_ORIGINS": "http://x.example"}, **_BASE)
    fatal, warn = bad.production_problems()
    assert any("COOKIE_SECURE" in f for f in fatal) and any("ALLOWED_ORIGINS" in f for f in fatal)
    assert Settings(**{"APP_ENV": "production", "ALLOWED_ORIGINS": "*"}, **_BASE).production_problems()[0]
    good = Settings(**{"APP_ENV": "production", "COOKIE_SECURE": "true", "ALLOWED_ORIGINS": "https://kaira.example",
                       "ALLOWED_HOSTS": "api.example", "TRUSTED_PROXY_HOPS": "1"}, **_BASE)
    assert good.production_problems() == ([], [])
    assert Settings(**{"APP_ENV": "development", "COOKIE_SECURE": "false"}, **_BASE).production_problems() == ([], [])


def _run_app(env: dict, code: str) -> subprocess.CompletedProcess:
    full = {k: v for k, v in os.environ.items() if not k.startswith(("APP_", "ALLOWED_", "COOKIE_", "TRUSTED_"))}
    full.update(_BASE, LLM_PROVIDER="none", ALERT_SCAN_INTERVAL_S="0", SUNDAY_WORKER_MODE="off", **env)
    return subprocess.run([sys.executable, "-c", code], cwd=API_DIR, env=full, capture_output=True, text=True, timeout=120)


def test_production_refuses_to_start_with_insecure_cookies():
    r = _run_app({"APP_ENV": "production", "COOKIE_SECURE": "false", "ALLOWED_ORIGINS": "https://kaira.example"},
                 "import secondseat.main")
    assert r.returncode != 0 and "unsafe production configuration" in r.stderr and "COOKIE_SECURE" in r.stderr


def test_production_disables_api_docs_and_validates_the_host():
    code = """
from fastapi.testclient import TestClient
from secondseat.main import app
c = TestClient(app, base_url="https://api.kaira.example")
print(c.get("/api/docs").status_code, c.get("/api/openapi.json").status_code)
print(TestClient(app, base_url="https://evil.example").get("/api/docs").status_code)
"""
    r = _run_app({"APP_ENV": "production", "ALLOWED_ORIGINS": "https://kaira.example", "ALLOWED_HOSTS": "api.kaira.example",
                  "TRUSTED_PROXY_HOPS": "1"}, code)
    assert r.returncode == 0, r.stderr[-2000:]
    lines = r.stdout.strip().splitlines()
    assert lines[-2] == "404 404"   # interactive docs and schema are off in production
    assert lines[-1] == "400"       # unknown Host header refused before routing


def test_development_keeps_docs_and_has_no_host_check():
    code = """
from fastapi.testclient import TestClient
from secondseat.main import app
print(TestClient(app, base_url="http://anything.local").get("/api/openapi.json").status_code)
"""
    r = _run_app({"APP_ENV": "development", "COOKIE_SECURE": "false"}, code)
    assert r.returncode == 0 and r.stdout.strip().splitlines()[-1] == "200", r.stderr[-2000:]


def test_public_web_build_refuses_a_bundled_demo_login():
    text = (REPO / "deploy/kaira/Dockerfile.web").read_text(encoding="utf-8")
    assert 'ARG KAIRA_PUBLIC_DEMO=0' in text and "must be empty in a public build" in text
    setup = (REPO / "deploy/kaira/setup.sh").read_text(encoding="utf-8")
    public = setup[setup.index('if [ "${KAIRA_PUBLIC_DEMO:-0}" = "1" ]'):setup.index("create_demo_users.py", setup.index("exit 0"))]
    assert "exit 0" in public  # public mode stops before any shared demo account is created


# ───────────── database-backed tests ─────────────

from test_sunday_api import OWNER_URL, RAVI, seeded  # noqa: E402
from conftest import DEMO_PASSWORD  # noqa: E402


def _provision(batch: str, count: int, out) -> list[tuple]:
    import provision_demo_visitors as prov
    old = os.environ.get("SEED_DATABASE_URL")
    os.environ["SEED_DATABASE_URL"] = OWNER_URL
    try:
        assert prov.main(["--batch", batch, "--count", str(count), "--out", str(out)]) == 0
    finally:
        if old is None:
            os.environ.pop("SEED_DATABASE_URL", None)
        else:
            os.environ["SEED_DATABASE_URL"] = old
    return [tuple(ln.split("\t")) for ln in out.read_text(encoding="utf-8").splitlines() if not ln.startswith("#")]


@pytest.fixture(scope="module")
def visitors(tmp_path_factory):
    """Two isolated visitor shops, provisioned ONCE per run: shops cannot be deleted (append-only ledgers), so the suite
    adds only three businesses in total (these two + one in the retire test) to the test database. Other tests count
    businesses (e.g. one daily report job per business), so keep this number small."""
    batch = "t" + uuid.uuid4().hex[:6]
    rows = _provision(batch, 2, tmp_path_factory.mktemp("visitors") / "logins.txt")
    assert len(rows) == 2 and len({r[2] for r in rows}) == 2  # a different password per visitor
    return batch, rows


def _login(app, email, pw, xff=None):
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"email": email, "password": pw}, headers={"x-forwarded-for": xff} if xff else {})
    return c, r


@seeded
def test_failed_sign_ins_from_one_address_do_not_lock_out_other_addresses(app, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "trusted_proxy_hops", 1)
    monkeypatch.setattr(s, "login_rate_limit_per_minute", 5)
    monkeypatch.setattr(s, "login_attempts_per_minute", 50)
    monkeypatch.setattr(s, "login_account_failures_per_minute", 1000)
    codes = [_login(app, f"nobody{i}@demo.sunday.app", WRONG, "203.0.113.10")[1].status_code for i in range(7)]
    assert codes[:5] == [401] * 5 and codes[5:] == [429, 429], codes
    # the attacker's address stays blocked even with a forged left-hand entry...
    assert _login(app, RAVI, DEMO_PASSWORD, "198.51.100.1, 203.0.113.10")[1].status_code == 429
    # ...while a visitor at another address signs in normally
    assert _login(app, RAVI, DEMO_PASSWORD, "203.0.113.20")[1].status_code == 200


@seeded
def test_successful_sign_ins_behind_one_shared_address_do_not_lock_anyone_out(app, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "trusted_proxy_hops", 0)  # every request has the same TCP peer (e.g. one proxy, hops unset)
    monkeypatch.setattr(s, "login_rate_limit_per_minute", 3)
    monkeypatch.setattr(s, "login_attempts_per_minute", 50)
    for _ in range(12):  # more successful sign-ins than the failure limit: never 429
        assert _login(app, RAVI, DEMO_PASSWORD)[1].status_code == 200


@seeded
def test_all_attempts_from_one_address_are_capped(app, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "trusted_proxy_hops", 1)
    monkeypatch.setattr(s, "login_attempts_per_minute", 4)
    codes = [_login(app, RAVI, DEMO_PASSWORD, "203.0.113.30")[1].status_code for _ in range(5)]
    assert codes == [200] * 4 + [429], codes
    assert _login(app, RAVI, DEMO_PASSWORD, "203.0.113.31")[1].status_code == 200


@seeded
def test_account_failure_limit_still_applies_across_addresses(app, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "trusted_proxy_hops", 1)
    monkeypatch.setattr(s, "login_account_failures_per_minute", 3)
    codes = [_login(app, RAVI, WRONG, f"203.0.113.{40 + i}")[1].status_code for i in range(5)]
    assert codes == [401] * 3 + [429, 429], codes


@seeded
def test_each_visitor_sees_only_their_own_shop(app, visitors):
    _, rows = visitors
    (b1, e1, p1), (b2, e2, p2) = rows
    c1, r = _login(app, e1, p1)
    assert r.status_code == 200 and r.json()["user"]["role"] == "viewer"  # lowest SecondSeat role
    assert [b["id"] for b in c1.get("/api/sunday/businesses").json()["items"]] == [b1]
    assert c1.get(f"/api/sunday/b/{b1}/products").status_code == 200
    for other in (b2, "kirana", "wovenwhale"):  # another visitor's shop and the shared demo shops
        assert c1.get(f"/api/sunday/b/{other}/products").status_code in (403, 404)
        assert c1.post(f"/api/sunday/b/{other}/notifications/read-all").status_code in (403, 404)
    # the shared demo owner cannot see a visitor shop either
    cr, _ = _login(app, RAVI, DEMO_PASSWORD)
    assert cr.get(f"/api/sunday/b/{b1}/products").status_code in (403, 404)
    # no SecondSeat manager / executive powers
    assert c1.get("/api/team/overview").status_code in (403, 404)


@seeded
def test_visitor_shop_has_the_demo_catalogue_and_owner_approval_is_still_required(app, visitors):
    _, rows = visitors
    biz, email, pw = rows[0]
    c, _ = _login(app, email, pw)
    items = c.get(f"/api/sunday/b/{biz}/products").json()["items"]
    pot = next(p for p in items if p["sku"] == "VEG-POT")
    assert pot["price_paise"] == 4000

    def k():
        return uuid.uuid4().hex

    def stock_rev():
        with psycopg.connect(OWNER_URL) as o:
            return (o.execute("select stock_milli from sd.products where id = %s", (pot["id"],)).fetchone()[0],
                    o.execute("select coalesce(sum(total_paise), 0) from sd.orders where business_id = %s", (biz,)).fetchone()[0])

    conv = c.post(f"/api/sunday/b/{biz}/conversations", json={"kind": "counter", "consent": True}).json()
    for role, text in (("customer", "aloo 3 kilo, nahi 4 kilo, kitne ka?"), ("shopkeeper", "40 rupaye kilo"),
                       ("customer", "38 kar do"), ("shopkeeper", "theek hai, 38")):
        r = c.post(f"/api/sunday/b/{biz}/conversations/{conv['id']}/utterances",
                   json={"text": text, "speaker_role": role, "client_key": k()})
        assert r.status_code == 200, r.text
    c.post(f"/api/sunday/b/{biz}/conversations/{conv['id']}/end")
    d = next(x for x in c.get(f"/api/sunday/b/{biz}/conversations/{conv['id']}").json()["decisions"] if x["status"] == "pending")
    assert (d["proposal"]["qty_milli"], d["proposal"]["unit_price_paise"], d["proposal"]["total_paise"]) == (4000, 3800, 15200)
    s0, r0 = stock_rev()
    assert s0 == 55500  # every visitor shop starts like the documented demo shop (55.5 kg of potatoes)
    # another visitor cannot approve it (their own login, a different shop)
    _, (b2, e2, p2) = rows
    c2, _ = _login(app, e2, p2)
    assert c2.post(f"/api/sunday/b/{biz}/decisions/{d['id']}/confirm",
                   json={"idempotency_key": k(), "expected_version": d["version"]}).status_code in (403, 404)
    assert stock_rev() == (s0, r0)
    key = k()
    a = c.post(f"/api/sunday/b/{biz}/decisions/{d['id']}/confirm", json={"idempotency_key": key, "expected_version": d["version"]})
    assert a.status_code == 200 and a.json()["order"]["total_paise"] == 15200
    assert stock_rev() == (s0 - 4000, r0 + 15200)
    again = c.post(f"/api/sunday/b/{biz}/decisions/{d['id']}/confirm", json={"idempotency_key": k(), "expected_version": d["version"]})
    assert again.status_code == 409 and stock_rev() == (s0 - 4000, r0 + 15200)  # exactly once


@seeded
def test_retiring_a_batch_ends_its_sessions_and_touches_nothing_else(app, visitors, monkeypatch, tmp_path):
    import retire_demo_visitors as retire
    # the batch to retire: its own single shop; the module's visitor batch is the unrelated one that must survive
    batch = "r" + uuid.uuid4().hex[:6]
    (b1, e1, p1), = _provision(batch, 1, tmp_path / "retire.txt")
    _, ((ob, oe, op), _) = visitors
    c1, _ = _login(app, e1, p1)
    assert c1.get("/api/sunday/businesses").status_code == 200
    with psycopg.connect(OWNER_URL) as o:
        before = o.execute("select count(*) from sd.products where business_id = %s", (b1,)).fetchone()[0]
        active_before = o.execute("select count(*) from ss.app_users where active").fetchone()[0]
    monkeypatch.setenv("MIGRATE_DATABASE_URL", OWNER_URL)
    assert retire.main(["--batch", batch]) == 0
    assert c1.get("/api/sunday/businesses").status_code == 401   # the existing session ends immediately
    assert _login(app, e1, p1)[1].status_code == 401             # and the login no longer works
    assert _login(app, oe, op)[1].status_code == 200             # other batch unaffected
    assert _login(app, RAVI, DEMO_PASSWORD)[1].status_code == 200  # shared local demo unaffected
    with psycopg.connect(OWNER_URL) as o:
        assert o.execute("select count(*) from sd.products where business_id = %s", (b1,)).fetchone()[0] == before
        assert o.execute("select count(*) from ss.app_users where active").fetchone()[0] == active_before - 1
        assert o.execute("select count(*) from ss.audit_events where actor = %s and action = 'auth.login'", (e1,)).fetchone()[0] >= 1


@seeded
def test_provisioning_refuses_to_overwrite_or_write_inside_the_repo(tmp_path, monkeypatch):
    import provision_demo_visitors as prov
    monkeypatch.setenv("SEED_DATABASE_URL", OWNER_URL)
    existing = tmp_path / "x.txt"
    existing.write_text("keep", encoding="utf-8")
    assert prov.main(["--batch", "zz", "--count", "1", "--out", str(existing)]) == 2
    assert existing.read_text(encoding="utf-8") == "keep"
    assert prov.main(["--batch", "zz", "--count", "1", "--out", str(REPO / "visitors.txt")]) == 2
    assert not (REPO / "visitors.txt").exists()
    assert prov.main(["--batch", "BAD!", "--count", "1", "--out", str(tmp_path / "y.txt")]) == 2


@seeded
def test_unknown_accounts_cost_the_same_password_check(app, monkeypatch):
    """F5: an unknown e-mail is checked against a dummy hash, so timing does not reveal which accounts exist."""
    import secondseat.routers.api as api_mod
    calls = []
    real = api_mod.verify_password
    monkeypatch.setattr(api_mod, "verify_password", lambda pw, h: calls.append(h) or real(pw, h))
    assert _login(app, f"nobody-{uuid.uuid4().hex[:8]}@demo.sunday.app", WRONG)[1].status_code == 401
    assert _login(app, RAVI, WRONG)[1].status_code == 401
    assert len(calls) == 2 and all(h.startswith("$2") for h in calls)


# ───────────── review follow-ups (no database) ─────────────

def test_several_forwarded_headers_and_garbage_entries(monkeypatch):
    monkeypatch.setattr(get_settings(), "trusted_proxy_hops", 1)
    req = Request({"type": "http", "method": "POST", "path": "/", "client": ("10.0.0.5", 1), "query_string": b"",
                   "headers": [(b"x-forwarded-for", b"198.51.100.1"), (b"x-forwarded-for", b"203.0.113.7")]})
    assert client_key(req) == "203.0.113.7"  # the appended header, not the first one
    assert client_key(_req("10.0.0.5", "203.0.113.7:4431")) == "203.0.113.7"
    assert client_key(_req("10.0.0.5", "[2001:db8::1]:443")) == "2001:db8::1"
    assert client_key(_req("10.0.0.5", "not-an-address")) == "10.0.0.5"
    assert client_key(_req("10.0.0.5", "x" * 5000)) == "10.0.0.5"


def test_rate_limiter_memory_is_bounded(monkeypatch):
    from secondseat.auth import RateLimiter
    rl = RateLimiter()
    monkeypatch.setattr(RateLimiter, "MAX_KEYS", 100)
    for i in range(1000):
        assert not rl.exceeded(f"login-fail:attacker{i}@x.example", 10)  # lookups never create keys
    assert len(rl.hits) == 0
    for i in range(1000):
        rl.hit(f"k{i}")
    assert len(rl.hits) <= 100 and "k999" in rl.hits  # newest kept, oldest dropped
    for _ in range(3):
        rl.hit("k999")
    assert rl.exceeded("k999", 4) and not rl.exceeded("k999", 5)


def test_visitor_logins_are_not_guessable():
    import re as _re
    import provision_demo_visitors as prov
    a, b = prov.visitor_email("a", 1), prov.visitor_email("a", 1)
    assert a != b and _re.fullmatch(r"visitor-a-01-[0-9a-f]{8}@demo\.sunday\.app", a)

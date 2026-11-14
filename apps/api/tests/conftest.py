import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

os.environ.setdefault("DATABASE_URL", "postgresql://ss_api:localdev@localhost:54330/postgres")
os.environ.setdefault("JWT_SECRET", "test-secret-" + "x" * 40)
os.environ.setdefault("COOKIE_SECURE", "false")
os.environ.setdefault("RATE_LIMIT_PER_MINUTE", "1000")
os.environ.setdefault("LOGIN_RATE_LIMIT_PER_MINUTE", "1000")
os.environ.setdefault("LLM_PROVIDER", "none")

DEMO_PASSWORD = os.environ.get("TEST_DEMO_PASSWORD", "LocalDemo-2026!")
USERS = {
    "executive": "asha.rao@demo.secondseat.app",
    "manager": "vikram.menon@demo.secondseat.app",
    "analyst": "neha.kapoor@demo.secondseat.app",
    "viewer": "guest.viewer@demo.secondseat.app",
}


def _db_ready() -> bool:
    try:
        import psycopg
        with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=3) as c:
            return c.execute("select count(*) from ss.orders").fetchone()[0] > 0 and \
                   c.execute("select count(*) from ss.app_users").fetchone()[0] >= 4
    except Exception:
        return False


requires_db = pytest.mark.skipif(not _db_ready(), reason="seeded database not reachable")


@pytest.fixture(scope="session")
def app():
    from secondseat.main import app as a
    return a


@pytest.fixture()
def client_for(app):
    from fastapi.testclient import TestClient

    def make(role: str | None):
        c = TestClient(app)
        if role:
            r = c.post("/api/auth/login", json={"email": USERS[role], "password": DEMO_PASSWORD})
            assert r.status_code == 200, r.text
        return c
    return make


@pytest.fixture(autouse=True)
def _fresh_rate_limits():
    """Each test starts with empty per-user rate-limit windows (limits stay enforced inside a test;
    test_login_rate_limit still exercises them). Without this, the order of tests decides whether
    the 20-reviews-per-minute limit trips."""
    from secondseat.auth import limiter
    limiter.hits.clear()
    yield

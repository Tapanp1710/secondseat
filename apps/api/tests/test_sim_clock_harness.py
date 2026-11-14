"""The isolated simulated-business-date harness (scripts/simulate_business_week.py).

Exercises what the static production snapshot can never show: live-forecast scoring, alert clearing,
cooldown suppression and the 24 h escalation flag. Everything runs in one transaction that is rolled back.
"""
import importlib.util
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SUPER_URL = os.environ.get("SIM_HARNESS_DATABASE_URL", "postgresql://postgres:localdev@localhost:54330/postgres")


def _load():
    spec = importlib.util.spec_from_file_location("simulate_business_week", ROOT / "scripts" / "simulate_business_week.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _engine():
    from sqlalchemy import create_engine
    try:
        e = create_engine(SUPER_URL.replace("postgresql://", "postgresql+psycopg://", 1))
        with e.connect() as c:
            c.exec_driver_sql("select 1 from ss.orders limit 1")
        return e
    except Exception:
        return None


def test_harness_refuses_non_local_hosts():
    m = _load()
    for url in ("postgresql://u:p@aws-0-ap-south-1.pooler.supabase.com:5432/postgres",
                "postgresql+psycopg://u:p@db.example.com/postgres"):
        with pytest.raises(SystemExit):
            m.assert_local(url)
    m.assert_local("postgresql://postgres:localdev@localhost:54330/postgres")


def test_advancing_the_clock_exercises_lifecycle_and_rolls_back():
    eng = _engine()
    if eng is None:
        pytest.skip("local superuser database not reachable")
    m = _load()
    with eng.connect() as conn:
        before = m._counts(conn)
        conn.rollback()
        trans = conn.begin()
        try:
            r = m.run(conn, 14)
        finally:
            trans.rollback()
        after = m._counts(conn)
    from secondseat.services import ops
    ops._CACHE.clear()

    assert after == before, "harness must leave no trace"
    assert r["advanced"]["to"] > r["advanced"]["from"]
    # Prediction scoring: every live domain gets matured evaluations; the chain stays intact.
    assert r["evaluations_written"] > 0
    assert set(r["live_scored_by_domain"]) >= {"demand", "revenue", "stockout"}
    assert r["ledger_verified"] is True
    # Alert lifecycle on new data.
    assert r["scan_after_advance"]["cleared"] > 0
    assert r["scan_after_manual_resolve"]["suppressed"] >= 1
    assert r["resolved_alert_status_after_rescan"] == "resolved"
    if "needs_escalation_flag_plus_25h" in r:
        assert r["needs_escalation_flag_now"] is False and r["needs_escalation_flag_plus_25h"] is True
    # The current production model versions issue live forecasts at the new cutoff.
    assert {"demand-hist-avg-1.2", "revenue-ma28-aci-1.3"} <= set(r["live_model_versions_at_new_cutoff"])

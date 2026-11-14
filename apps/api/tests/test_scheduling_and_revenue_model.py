"""Scheduled alert scans (token, idempotency, concurrency) and the production revenue forecaster."""
import os

import numpy as np
import psycopg
import pytest

from conftest import requires_db

URL = os.environ["DATABASE_URL"]


@pytest.fixture()
def scan_token(monkeypatch):
    from secondseat import config
    monkeypatch.setenv("ALERT_SCAN_TOKEN", "t" * 32)
    config.get_settings.cache_clear()
    yield "t" * 32
    monkeypatch.delenv("ALERT_SCAN_TOKEN", raising=False)
    config.get_settings.cache_clear()


@requires_db
def test_scheduler_route_is_disabled_without_a_token(client_for):
    assert client_for(None).post("/api/internal/alerts/scan").status_code == 404


@requires_db
def test_scheduler_route_requires_the_exact_token_and_is_idempotent(client_for, scan_token):
    c = client_for(None)
    assert c.post("/api/internal/alerts/scan").status_code == 401
    assert c.post("/api/internal/alerts/scan", headers={"x-scan-token": "t" * 31 + "x"}).status_code == 401
    first = c.post("/api/internal/alerts/scan", headers={"x-scan-token": scan_token})
    assert first.status_code == 200, first.text
    again = c.post("/api/internal/alerts/scan", headers={"x-scan-token": scan_token}).json()
    assert again["new"] == 0 and again["reopened"] == 0, "re-running on unchanged data changes nothing"
    with psycopg.connect(URL) as db:
        assert db.execute("select count(*) from ss.audit_events where actor = 'scheduler' and action = 'alerts.scan_scheduled'").fetchone()[0] >= 2


@requires_db
def test_concurrent_scan_is_skipped_not_duplicated(client_for, scan_token):
    with psycopg.connect(URL) as holder:
        holder.execute("select pg_advisory_xact_lock(hashtext('ss.alerts.scan'))")  # another scan in progress
        r = client_for(None).post("/api/internal/alerts/scan", headers={"x-scan-token": scan_token}).json()
        assert r.get("skipped") is True and r["new"] == 0
        holder.rollback()


# ───────────────────────── revenue forecaster (pure) ─────────────────────────

def _series(n=200, seed=3):
    rng = np.random.default_rng(seed)
    dows = (np.arange(n) % 7).astype(int)
    R = 100_000 * (1 + 0.3 * (dows >= 5)) * rng.lognormal(0, 0.15, n)
    return R, dows


def test_revenue_forecast_uses_only_the_history_it_is_given():
    from secondseat.forecasting.models import forecast_revenue_baseline
    R, dows = _series()
    a = forecast_revenue_baseline(R[:150], dows[:150])
    R2 = R.copy(); R2[150:] *= 10          # the "future" changes wildly
    b = forecast_revenue_baseline(R2[:150], dows[:150])
    assert a == b
    assert a["low"] <= a["total"] <= a["high"] and a["method"] == "moving_average_28d"
    assert abs(a["total"] - R[150 - 28:150].mean() * 7) < 1e-6


def test_revenue_interval_is_calibrated_on_a_stationary_series():
    from secondseat.forecasting.models import forecast_revenue_baseline
    R, dows = _series(600, seed=11)
    hits = []
    for t in range(200, 590, 7):
        f = forecast_revenue_baseline(R[:t], dows[:t])
        hits.append(f["low"] <= R[t:t + 7].sum() <= f["high"])
    assert 0.65 <= np.mean(hits) <= 0.95, np.mean(hits)


def test_revenue_short_history_falls_back_honestly():
    from secondseat.forecasting.models import forecast_revenue_baseline
    R, dows = _series(30)
    f = forecast_revenue_baseline(R, dows)
    assert "fallback" in f["interval"] and f["n_backtest"] < 10

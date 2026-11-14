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


# ───────────────────────── v1.2 demand / v1.3 revenue (post-release) ─────────────────────────

def test_aci_widens_after_a_shift_and_stays_within_pre_cutoff_data():
    from secondseat.forecasting.models import aci_log_halfwidth
    stable = [(100.0, 100.0 * (1 + 0.05 * ((i % 5) - 2) / 2)) for i in range(60)]
    shifted = stable[:40] + [(140.0, 100.0)] * 20          # forecasts keep missing low
    q_stable, n1, a1 = aci_log_halfwidth(stable)
    q_shift, n2, a2 = aci_log_halfwidth(shifted)
    assert q_shift > q_stable and a2 < a1, "repeated misses must widen the interval"
    q_few, n3, _ = aci_log_halfwidth(stable[:5])
    assert n3 == 5 and abs(q_few - np.log(1.25)) < 1e-9


def test_demand_hist_avg_uses_only_given_history():
    from secondseat.forecasting.models import forecast_demand_hist_avg, historical_average
    rng = np.random.default_rng(5)
    Y = rng.poisson(4, size=(8, 120)).astype(float)
    A = np.ones_like(Y, bool)
    a = forecast_demand_hist_avg(Y[:, :90], A[:, :90])
    Y2 = Y.copy(); Y2[:, 90:] *= 50
    b = forecast_demand_hist_avg(Y2[:, :90], A[:, :90])
    assert np.allclose(a["total"], b["total"]) and np.allclose(a["high"], b["high"])
    assert np.allclose(a["total"], historical_average(Y[:, :90], A[:, :90], 7))
    assert (a["low"] <= a["total"]).all() and (a["total"] <= a["high"]).all()


@requires_db
def test_demand_v12_rows_record_the_retired_model_as_challenger():
    """Built from a point-in-time snapshot of the local DB; nothing is written to the ledger."""
    from datetime import timedelta as _td
    from secondseat.db import get_engine
    from secondseat.forecasting import MODEL_VERSIONS
    from secondseat.forecasting.features import build_snapshot, cutoff_for
    from secondseat.forecasting.replay import _Context, demand_forecasts
    with get_engine().connect() as conn:
        a = conn.execute(__import__("sqlalchemy").text("select value::date from ss.org_settings where key='sim_as_of'")).scalar()
        rows = demand_forecasts(_Context(build_snapshot(conn, cutoff_for(a - _td(days=14)))), "historical_replay")
    assert rows and MODEL_VERSIONS["demand"] == "demand-hist-avg-1.2"
    for r in rows:
        assert r["model_version"] == "demand-hist-avg-1.2"
        assert "damped_ets_challenger" in r["baselines"] and "historical_average" not in r["baselines"]
        assert r["interval_low"] <= r["predicted_value"] <= r["interval_high"]
        assert r["target_start"] > r["data_cutoff"].date(), "targets start after the cutoff (no leakage)"


@requires_db
def test_scorecard_separates_model_versions(client_for):
    s = client_for("analyst").get("/api/predictions/summary").json()
    dem = next(d for d in s["domains"] if d["domain"] == "demand")
    vers = dem["by_model_version"]
    assert vers and sum(v["evaluated"] for v in vers) == dem["evaluated"]
    assert all(v["metric"] == "mae" for v in vers)

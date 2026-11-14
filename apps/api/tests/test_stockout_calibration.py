"""Stockout 1.2 (Platt-recalibrated Monte Carlo): deterministic model tests and the leakage boundary of its
calibration pairs. DB tests are read-only (ss_api) and skip when the local database is not reachable."""
from __future__ import annotations

import os
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from secondseat.forecasting import MODEL_VERSIONS, features, models  # noqa: E402

DB_URLS = [os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://ss_api:localdev@localhost:54330/postgres"),
           os.environ.get("DATABASE_URL_WOVENWHALE", "postgresql://ss_api:localdev@localhost:54330/wovenwhale")]


def _overconfident(n=600, seed=3):
    rng = np.random.default_rng(seed)
    true = rng.uniform(0.0, 0.4, n)
    y = (rng.random(n) < true).astype(float)
    p_raw = np.clip(true * 2.2, 0, 1)          # the raw model doubles every risk
    return p_raw, y


def test_platt_fixes_overconfidence_and_is_deterministic():
    p_raw, y = _overconfident()
    coef = models.fit_platt(p_raw, y)
    assert coef is not None and coef == models.fit_platt(p_raw, y)
    p = models.platt_apply(p_raw, coef)
    assert models.brier(p, y) < models.brier(p_raw, y)
    assert abs(p.mean() - y.mean()) < abs(p_raw.mean() - y.mean())
    order = np.argsort(p_raw)
    assert np.all(np.diff(p[order]) >= -1e-12)   # monotone: ranking (discrimination) is preserved
    assert np.all((p > 0) & (p < 1))


def test_platt_falls_back_to_raw_without_enough_history():
    p_raw, y = _overconfident(n=99)
    assert models.fit_platt(p_raw, y) is None                       # < 100 pairs
    assert models.fit_platt(np.full(200, 0.3), np.zeros(200)) is None  # no events
    raw = np.array([0.0, 0.2, 1.0])
    assert models.platt_apply(raw, None).tolist() == raw.tolist()


def test_platt_identity_when_already_calibrated():
    rng = np.random.default_rng(11)
    p_raw = rng.uniform(0.02, 0.6, 4000)
    y = (rng.random(4000) < p_raw).astype(float)
    a, b = models.fit_platt(p_raw, y)
    assert abs(a) < 0.25 and abs(b - 1) < 0.15


def test_calibration_query_is_cutoff_bound_and_ignores_evaluations():
    s = features.SQL_STOCKOUT_CALIBRATION.text
    assert features.ALL_SQL["stockout_calibration"] is features.SQL_STOCKOUT_CALIBRATION
    assert "p.data_cutoff <= :cutoff" in s and "p.target_end <= :cutoff_date" in s
    assert "s.snapshot_date <= :cutoff_date" in s
    assert "prediction_evaluations" not in s   # outcomes are recomputed from point-in-time inventory data


def test_assert_point_in_time_rejects_future_calibration_pair():
    snap = features.Snapshot.__new__(features.Snapshot)
    cd = date(2026, 8, 1)
    snap.cutoff = features.cutoff_for(cd)
    snap.demand = type("D", (), {"end": cd})()
    snap.products, snap.purchase_orders, snap.reorder_history = [], [], {}
    snap.inventory = features.InventoryState({}, {}, {}, {})
    snap.stockout_calibration = [features.CalibrationPair(cd + timedelta(days=1), 0.5, True)]
    with pytest.raises(features.LeakageError):
        features.assert_point_in_time(snap)


def _engine(url):
    sa = pytest.importorskip("sqlalchemy")
    url = url.replace("postgresql://", "postgresql+psycopg://", 1) if url.startswith("postgresql://") else url
    eng = sa.create_engine(url)
    try:
        with eng.connect() as c:
            n = c.execute(sa.text("select count(*) from ss.predictions where domain = 'stockout'")).scalar()
    except Exception as e:  # pragma: no cover - environment dependent
        pytest.skip(f"database not reachable: {e}")
    if not n:
        pytest.skip("no stockout forecasts in this ledger")
    return eng


@pytest.mark.parametrize("url", DB_URLS, ids=["saanjh", "wovenwhale"])
def test_calibration_pairs_are_point_in_time(url):
    """Pairs at C are exactly the pairs a later cutoff sees for windows that had ended by C (a later cutoff adds
    pairs but never changes an earlier one), and none of them ends after C."""
    from sqlalchemy import text
    eng = _engine(url)
    with eng.connect() as c:
        c.execute(text("set transaction read only"))
        lo, hi = c.execute(text("select min(target_end), max(target_end) from ss.predictions where domain = 'stockout' "
                                "and origin = 'historical_replay'")).one()
        C = lo + (hi - lo) / 2
        at_c = features.load_stockout_calibration(c, features.cutoff_for(C))
        later = features.load_stockout_calibration(c, features.cutoff_for(C + timedelta(days=28)))
        c.rollback()
    assert at_c and all(p.target_end <= C for p in at_c)
    assert len(later) > len(at_c)
    key = lambda p: (p.target_end, p.p_raw, p.outcome)  # noqa: E731
    assert sorted(map(key, at_c)) == sorted(key(p) for p in later if p.target_end <= C)


@pytest.mark.parametrize("url", DB_URLS, ids=["saanjh", "wovenwhale"])
def test_stockout_rows_record_raw_probability_and_recalibrate(url):
    from sqlalchemy import text
    from secondseat.forecasting.replay import _Context, stockout_forecasts
    eng = _engine(url)
    with eng.connect() as c:
        c.execute(text("set transaction read only"))
        hi = c.execute(text("select max(target_end) from ss.predictions where domain = 'stockout' "
                            "and origin = 'historical_replay'")).scalar()
        snap = features.build_snapshot(c, features.cutoff_for(hi))
        c.rollback()
    rows = stockout_forecasts(_Context(snap), "test")
    assert rows and MODEL_VERSIONS["stockout"] == "stockout-mc-platt-1.2"
    coef = models.fit_platt([p.p_raw for p in snap.stockout_calibration], [p.outcome for p in snap.stockout_calibration])
    assert coef is not None   # the replay ledger supplies enough history at its last cutoff
    raw = np.array([r["baselines"]["mc_uncalibrated"]["prob"] for r in rows])
    got = np.array([r["predicted_prob"] for r in rows])
    assert np.allclose(got, models.platt_apply(raw, coef), atol=2e-3)   # raw is stored rounded to 4 dp
    assert all(r["model_version"] == "stockout-mc-platt-1.2" for r in rows)

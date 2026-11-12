"""Forecasting: known-answer metric tests, model behaviour, and the anti-leakage boundary.

DB tests use TEST_DATABASE_URL (ss_api) and, for the mutation-based leakage test,
TEST_OWNER_DATABASE_URL (the schema owner). Everything they write happens inside a
transaction that is rolled back.
"""
from __future__ import annotations

import os
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from secondseat.forecasting import features, models  # noqa: E402
from secondseat.forecasting.evaluation import score_demand, score_probability, score_supplier  # noqa: E402

DB_URL = os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://ss_api:localdev@localhost:54330/postgres")
OWNER_URL = os.environ.get("TEST_OWNER_DATABASE_URL", "postgresql+psycopg://postgres:localdev@localhost:54330/postgres")


# ───────────────────────── known-answer metrics ─────────────────────────

def test_brier_known_answer():
    assert models.brier([0.2, 0.9], [0, 1]) == pytest.approx((0.04 + 0.01) / 2)
    assert models.brier([1.0], [1]) == 0.0
    assert models.brier([0.0], [1]) == 1.0


def test_interval_score_known_answer():
    # central 80% interval → alpha = 0.2, penalty factor 2/alpha = 10
    assert models.interval_score(10, 20, 15, 0.2) == pytest.approx(10)
    assert models.interval_score(10, 20, 25, 0.2) == pytest.approx(10 + 10 * 5)
    assert models.interval_score(10, 20, 7, 0.2) == pytest.approx(10 + 10 * 3)
    assert models.interval_score(10, 20, 20, 0.2) == pytest.approx(10)  # boundary counts as covered


def test_wape_known_answer():
    assert models.wape([10, 0, 5], [8, 1, 5]) == pytest.approx(3 / 15)
    assert np.isnan(models.wape([0, 0], [1, 1]))


def test_calibration_bins_only_non_empty():
    bins = models.calibration_bins([0.05, 0.07, 0.95, 1.0], [0, 1, 1, 1])
    assert [b["bin_low"] for b in bins] == [0.0, 0.9]
    assert bins[0]["observed_rate"] == 0.5 and bins[0]["n"] == 2
    assert bins[1]["n"] == 2  # p == 1.0 lands in the top bin


def test_score_demand_metrics_and_baselines():
    pred = {"predicted_value": 10.0, "interval_low": 6.0, "interval_high": 14.0, "interval_level": 0.8,
            "baselines": {"seasonal_naive": {"value": 12.0}, "historical_average": {"value": 5.0}}}
    m = score_demand(pred, 16.0)
    assert m["abs_error"] == 6 and m["sq_error"] == 36 and m["actual_abs"] == 16
    assert m["covered"] is False
    assert m["interval_score"] == pytest.approx(8 + 10 * 2)
    assert m["baselines"]["seasonal_naive"] == {"abs_error": 4, "sq_error": 16}
    assert m["baselines"]["historical_average"]["abs_error"] == 11


def test_score_probability_and_supplier():
    m = score_probability(0.3, True, {"climatology": {"prob": 0.1}})
    assert m["brier"] == pytest.approx(0.49) and m["baselines"]["climatology"]["brier"] == pytest.approx(0.81)
    s = score_supplier({"predicted_prob": 0.6, "predicted_value": 2.0,
                        "baselines": {"historical_base_rate": {"prob": 0.2, "value": 1.0}}}, True, 5.0, False)
    assert s["delay_abs_error"] == 3 and s["baselines"]["historical_base_rate"]["delay_abs_error"] == 4
    c = score_supplier({"predicted_prob": 0.6, "predicted_value": 2.0, "baselines": {}}, True, 5.0, True)
    assert c["delay_abs_error"] is None  # censored delays are excluded from MAE


# ───────────────────────── demand model & baselines ─────────────────────────

def _weekly(P=3, weeks=10, pattern=(1, 2, 3, 4, 5, 6, 7), start_dow=0):
    T = weeks * 7
    dows = (start_dow + np.arange(T)) % 7
    Y = np.tile(np.array(pattern, float)[dows], (P, 1))
    return Y, np.ones_like(Y, bool), dows


def test_baselines_known_answer():
    Y, A, dows = _weekly(P=1, weeks=5)
    assert models.seasonal_naive(Y, A, 7)[0] == 28
    assert models.moving_average_28d(Y, A, 7)[0] == pytest.approx(28)
    Y2 = np.concatenate([np.zeros((1, 28)), np.full((1, 28), 2.0)], axis=1)
    A2 = np.ones_like(Y2, bool)
    assert models.historical_average(Y2, A2, 7)[0] == pytest.approx(7.0)  # mean 1/day
    assert models.moving_average_28d(Y2, A2, 7)[0] == pytest.approx(14.0)
    A2[:, :28] = False  # not launched yet → ignored
    assert models.historical_average(Y2, A2, 7)[0] == pytest.approx(14.0)


def test_ets_recovers_weekly_pattern():
    Y, A, dows = _weekly(P=2, weeks=10)
    fc = models.damped_ets_forecast(Y, A, dows, 7, alpha=0.2)
    # next day after a Sunday-ending series is Monday (pattern value 1)
    assert fc.daily[0] == pytest.approx([1, 2, 3, 4, 5, 6, 7], rel=0.02)
    assert fc.total[0] == pytest.approx(28, rel=0.02)


def test_ets_ignores_pre_launch_zeros():
    T = 70
    dows = np.arange(T) % 7
    Y = np.zeros((1, T)); Y[0, 35:] = 4.0
    A = np.zeros((1, T), bool); A[0, 35:] = True
    fc = models.damped_ets_forecast(Y, A, dows, 7)
    assert fc.total[0] == pytest.approx(28, rel=0.05)


def test_forecast_demand_interval_coverage_on_holdout():
    rng = np.random.default_rng(0)
    P, T, H = 300, 120, 7
    dows = np.arange(T + H) % 7
    rate = rng.gamma(2.0, 2.0, P)[:, None] * (1 + 0.3 * (dows[None, :] >= 5))
    Y = rng.poisson(rate).astype(float)
    A = np.ones((P, T), bool)
    res = models.forecast_demand(Y[:, :T], A, dows[:T], H)
    actual = Y[:, T:].sum(1)
    cov = np.mean((actual >= res.low) & (actual <= res.high))
    assert 0.65 <= cov <= 0.93, cov
    assert res.n_residuals >= 30
    # the model should not be worse than the long-run average on a stationary series by much
    ha = models.historical_average(Y[:, :T], A, H)
    assert np.abs(actual - res.total).mean() <= 1.15 * np.abs(actual - ha).mean()


def test_forecast_only_depends_on_past():
    """Same history prefix ⇒ identical forecast, whatever happens afterwards."""
    rng = np.random.default_rng(1)
    Y = rng.poisson(3, (20, 100)).astype(float)
    A = np.ones_like(Y, bool)
    dows = np.arange(100) % 7
    a = models.forecast_demand(Y[:, :80], A[:, :80], dows[:80])
    Y2 = Y.copy(); Y2[:, 80:] *= 50
    b = models.forecast_demand(Y2[:, :80], A[:, :80], dows[:80])
    assert np.array_equal(a.total, b.total) and np.array_equal(a.low, b.low)


# ───────────────────────── stockout & supplier delay ─────────────────────────

def test_stockout_probability_extremes_and_inbound():
    mu = np.full((3, 14), 5.0)
    p = models.stockout_probability(np.array([10_000, 3, 40]), mu, [[], [], []], nb_size=5)
    assert p[0] < 0.001 and p[1] > 0.99
    assert 0.5 < p[2] < 1.0
    big_po = models.InboundPO(qty=500, days_until_promised=2, p_late=0.0, mean_delay_late=3)
    p2 = models.stockout_probability(np.array([40.0]), mu[:1], [[big_po]], nb_size=5)
    assert p2[0] < p[2]
    late_po = models.InboundPO(qty=500, days_until_promised=2, p_late=1.0, mean_delay_late=30)
    p3 = models.stockout_probability(np.array([40.0]), mu[:1], [[late_po]], nb_size=5)
    assert p3[0] > p2[0]  # a supplier expected to be late gives less protection


def test_stockout_climatology_known_answer():
    # product 1 observed days 0..29, stocked out on day 20 only; horizon 5
    clim, per = models.stockout_climatology({1: [20]}, {1: 0}, {1: 29}, horizon=5, shrink=0)
    # window starts s=0..24 with stock at s (s != 20); event iff 20 in (s, s+5] → s=15..19
    assert per[1] == pytest.approx(5 / 24)
    assert clim == pytest.approx((5 + 0.5) / (24 + 1))


def test_cover_rule():
    assert models.cover_rule([10, 100], [1, 1], 14).tolist() == [1.0, 0.0]


def _po(sup, ordered, promised, received, lead=20):
    return models.PORecord(sup, ordered, promised, received, lead)


def test_supplier_delay_model_ranks_suppliers_and_uses_only_resolved_pos():
    as_of = 1000
    hist = []
    for k in range(20):
        hist.append(_po(1, 900 + k, 920 + k, 920 + k))          # supplier 1 always on time
        hist.append(_po(2, 900 + k, 920 + k, 926 + k))          # supplier 2 always 6 days late
    # unresolved (promised after as_of) — must not influence anything
    hist += [_po(1, 990, 1010, None)] * 50
    m = models.fit_supplier_delay(hist, as_of)
    p1, _ = m.predict(1, 990, 1010, 20)
    p2, d2 = m.predict(2, 990, 1010, 20)
    assert p1 < 0.3 < 0.7 < p2
    assert d2 == pytest.approx(6, rel=0.25)
    assert m.n_history == 40


def test_po_outcome_as_of():
    r = _po(1, 0, 10, 15)
    assert models.po_outcome_as_of(r, 9) is None
    assert models.po_outcome_as_of(r, 12) == (True, 2, True)        # unreceived, censored
    assert models.po_outcome_as_of(r, 20) == (True, 5, False)
    assert models.po_outcome_as_of(_po(1, 0, 10, 8), 20) == (False, 0, False)


# ───────────────────────── leakage boundary ─────────────────────────

def test_every_feature_query_is_cutoff_bound():
    for name, sql in features.ALL_SQL.items():
        s = sql.text
        assert ":cutoff" in s, name
    assert "o.placed_at <= :cutoff" in features.SQL_DAILY_DEMAND.text
    assert "snapshot_date <= :cutoff_date" in features.SQL_LATEST_INVENTORY.text
    assert "snapshot_date <= :cutoff_date" in features.SQL_INVENTORY_HISTORY.text
    po = features.SQL_PURCHASE_ORDERS.text
    assert "ordered_on <= :cutoff_date" in po
    assert "case when received_on <= :cutoff_date then received_on end" in po
    assert "status" not in po and "notes" not in po  # current-state columns are never read
    assert "lifecycle" not in features.SQL_PRODUCTS.text


def _engine(url):
    sa = pytest.importorskip("sqlalchemy")
    eng = sa.create_engine(url)
    try:
        with eng.connect() as c:
            c.execute(sa.text("select 1 from ss.predictions limit 1"))
    except Exception as e:  # pragma: no cover - environment dependent
        pytest.skip(f"database not reachable: {e}")
    return eng


def _snapshot_signature(s: features.Snapshot):
    d = s.demand
    return (d.start, d.end, d.product_ids.tolist(), d.units.tolist(), d.revenue.tolist(),
            sorted((k, tuple(sorted(v.items()))) for k, v in s.inventory.latest.items()),
            sorted(s.inventory.stockout_days.items()), sorted(s.inventory.last_day.items()),
            [tuple(vars(p).values()) for p in s.purchase_orders], [p["id"] for p in s.products])


def test_snapshot_unchanged_by_post_cutoff_data():
    """Build features at C, then add/alter data after C (as the owner, rolled back): identical features.
    Then alter data *before* C: the features change (the test is sensitive)."""
    from sqlalchemy import text
    eng = _engine(OWNER_URL)
    C = date(2026, 7, 1)
    cutoff = features.cutoff_for(C)
    B = 900_000_000
    with eng.connect() as c:
        tx = c.begin()
        try:
            c.execute(text("insert into ss.suppliers values (:i,'TST-SUP','Test supplier','X','Y','linen',20,'2026-01-01')"),
                      {"i": B})
            c.execute(text("""insert into ss.products values (:i,'TST-SKU-1','Test','test','linen',:s,100,200,
                              '2026-01-01',5,50,'core')"""), {"i": B, "s": B})
            c.execute(text("insert into ss.customers values (:i,'TST-C','c','X','Y','new','2026-01-01','web')"), {"i": B})

            def order(k, ts, qty):
                c.execute(text("""insert into ss.orders (id, order_no, customer_id, placed_at, channel, status,
                                  gross_amount, net_amount, ship_city, ship_state)
                                  values (:i, :no, :c, :ts, 'web', 'delivered', 1, 1, 'X', 'Y')"""),
                          {"i": B + k, "no": f"TST-{k}", "c": B, "ts": ts})
                c.execute(text("""insert into ss.order_items values (:i, :o, :p, :q, 200, 100, 0, 200)"""),
                          {"i": B + k, "o": B + k, "p": B, "q": qty})

            for k in range(1, 21):
                order(k, datetime(2026, 6, 10, 12, tzinfo=features.IST) + timedelta(days=k), 2)
            for k in range(0, 25):
                d = date(2026, 6, 10) + timedelta(days=k)
                c.execute(text("insert into ss.inventory_snapshots values (:d, :p, 30, 0, 30, 0)"), {"d": d, "p": B})
            c.execute(text("""insert into ss.purchase_orders values (:i,'TST-PO-1',:s,:p,100,100,'2026-06-20',
                              '2026-06-28','2026-07-05','received',null)"""), {"i": B, "s": B, "p": B})
            before = _snapshot_signature(features.build_snapshot(c, cutoff))
            po = next(p for p in features.build_snapshot(c, cutoff).purchase_orders if p.id == B)
            assert po.received_on is None and po.open  # received after C → unknown at C

            # ── post-cutoff changes: orders 1 second after C, later snapshots, later receipt date, new PO
            order(100, cutoff + timedelta(seconds=1), 999)
            order(101, cutoff + timedelta(days=3), 999)
            c.execute(text("insert into ss.inventory_snapshots values ('2026-07-10', :p, 0, 0, 0, 0)"), {"p": B})
            c.execute(text("update ss.purchase_orders set received_on = '2026-07-09', status = 'cancelled', "
                           "notes = 'late' where id = :i"), {"i": B})
            c.execute(text("""insert into ss.purchase_orders values (:i,'TST-PO-2',:s,:p,5,100,'2026-07-02',
                              '2026-07-20',null,'open',null)"""), {"i": B + 1, "s": B, "p": B})
            c.execute(text("insert into ss.products values (:i,'TST-SKU-2','T2','test','linen',:s,100,200,"
                           "'2026-07-05',5,50,'new')"), {"i": B + 1, "s": B})
            after = _snapshot_signature(features.build_snapshot(c, cutoff))
            assert after == before

            # ── sensitivity: a change at/before C must show up
            order(102, cutoff - timedelta(seconds=1), 7)
            changed = _snapshot_signature(features.build_snapshot(c, cutoff))
            assert changed != before
        finally:
            tx.rollback()


def test_real_db_snapshot_respects_cutoff():
    from sqlalchemy import text
    eng = _engine(DB_URL)
    with eng.connect() as c:
        rng = c.execute(text("select min(placed_at), max(placed_at) from ss.orders")).one()
        if rng[0] is None:
            pytest.skip("operational tables are empty (seed not loaded)")
        mid = (rng[0] + (rng[1] - rng[0]) / 2).astimezone(features.IST).date()
        snap = features.build_snapshot(c, features.cutoff_for(mid))
        assert snap.demand.end == mid
        later = c.execute(text("select count(*) from ss.orders where placed_at > :c"),
                          {"c": features.cutoff_for(mid)}).scalar()
        assert later > 0  # there *is* future data the loaders had to ignore
        features.assert_point_in_time(snap)


def test_replay_smoke_rolled_back():
    from sqlalchemy import text
    from secondseat.forecasting import ledger
    from secondseat.forecasting.replay import run_historical_replay
    eng = _engine(DB_URL)
    with eng.connect() as c:
        s = dict(c.execute(text("select key, value from ss.org_settings")).all())
        if "sim_start" not in s or not c.execute(text("select exists(select 1 from ss.orders)")).scalar():
            pytest.skip("seed not loaded")
        try:
            # an offset that is not on the default weekly grid, so existing replay cutoffs are not skipped
            start = date.fromisoformat(s["sim_start"]) + timedelta(days=30)
            res = run_historical_replay(c, start, start + timedelta(days=21), commit=False)
            assert res["created_total"] > 50 and res["evaluated"] > 0
            bad = c.execute(text("select count(*) from ss.predictions where target_start <= (data_cutoff at time zone "
                                 "'Asia/Kolkata')::date")).scalar()
            assert bad == 0
            assert ledger.verify(c)["verified"]
        finally:
            c.rollback()

"""Prediction-ledger integrity, exercised as the deployed role (ss_api).

Every test runs inside a transaction that is rolled back, so the real ledger is never
touched (and, because seq is derived from the current max, no gaps are left behind).
"""
from __future__ import annotations

import os
import sys
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

sa = pytest.importorskip("sqlalchemy")
from sqlalchemy import text  # noqa: E402

from secondseat.forecasting import ledger  # noqa: E402
from secondseat.forecasting.evaluation import score_demand  # noqa: E402
from secondseat.forecasting.features import cutoff_for  # noqa: E402

DB_URL = os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://ss_api:localdev@localhost:54330/postgres")
OWNER_URL = os.environ.get("TEST_OWNER_DATABASE_URL", "postgresql+psycopg://postgres:localdev@localhost:54330/postgres")


def _engine(url):
    eng = sa.create_engine(url)
    try:
        with eng.connect() as c:
            c.execute(text("select 1 from ss.predictions limit 1"))
    except Exception as e:  # pragma: no cover
        pytest.skip(f"database not reachable: {e}")
    return eng


@pytest.fixture
def conn():
    eng = _engine(DB_URL)
    with eng.connect() as c:
        assert c.execute(text("select current_user")).scalar() == "ss_api" or os.environ.get("TEST_DATABASE_URL")
        try:
            yield c
        finally:
            c.rollback()
    eng.dispose()


CUT = date(2026, 6, 1)


def _pred(**over):
    f = dict(domain="demand", entity_type="product", entity_id="test-1", origin="historical_replay",
             issued_as_of=cutoff_for(CUT), data_cutoff=cutoff_for(CUT), target_start=CUT + timedelta(days=1),
             target_end=CUT + timedelta(days=7), model_version="test-0", predicted_value=10.5,
             interval_low=6, interval_high=15, interval_level=0.8,
             baselines={"seasonal_naive": {"value": 9}}, evidence=[{"table": "test", "label": "x", "value": 1}])
    f.update(over)
    return f


def test_insert_as_app_role_and_chain_links(conn):
    a = ledger.record_prediction(conn, **_pred())
    b = ledger.record_prediction(conn, **_pred(entity_id="test-2"))
    assert b["seq"] == a["seq"] + 1
    assert b["prev_hash"] == a["hash"]
    assert len(a["hash"]) == 64
    assert ledger.verify(conn)["verified"]


def test_batch_insert(conn):
    ids = ledger.record_predictions(conn, [_pred(entity_id=f"b{i}") for i in range(25)])
    n = conn.execute(text("select count(*) from ss.predictions where id = any(cast(:ids as uuid[]))"), {"ids": ids}).scalar()
    assert n == 25
    assert ledger.verify(conn)["verified"]


def test_update_delete_truncate_rejected(conn):
    a = ledger.record_prediction(conn, **_pred())
    for sql in ("update ss.predictions set predicted_value = 99 where id = :id",
                "delete from ss.predictions where id = :id",
                "truncate ss.predictions"):
        sp = conn.begin_nested()
        with pytest.raises(sa.exc.DBAPIError):
            conn.execute(text(sql), {"id": a["id"]})
        sp.rollback()
    assert conn.execute(text("select predicted_value from ss.predictions where id = :id"), {"id": a["id"]}).scalar() == 10.5


def test_forged_seq_hash_and_timestamp_are_overwritten(conn):
    pid = str(uuid.uuid4())
    row = conn.execute(text("""
        insert into ss.predictions (id, seq, prev_hash, hash, recorded_at, domain, entity_type, entity_id, origin,
            issued_as_of, data_cutoff, target_start, target_end, model_version, predicted_value)
        values (:id, 999999, 'forged-prev', 'forged-hash', '2000-01-01', 'demand', 'product', 'x', 'live',
            :c, :c, :s, :e, 'm', 1)
        returning seq, prev_hash, hash, recorded_at"""),
        {"id": pid, "c": cutoff_for(CUT), "s": CUT + timedelta(days=1), "e": CUT + timedelta(days=2)}).one()
    assert row.seq != 999999 and row.hash != "forged-hash" and row.prev_hash != "forged-prev"
    assert row.recorded_at.year >= 2025
    # the python API drops those fields too
    r = ledger.record_prediction(conn, **_pred(seq=1, hash="h", prev_hash="p", recorded_at=datetime(2000, 1, 1)))
    assert r["hash"] != "h"
    assert ledger.verify(conn)["verified"]


def test_cannot_forecast_the_past(conn):
    sp = conn.begin_nested()
    with pytest.raises(sa.exc.DBAPIError):
        ledger.record_prediction(conn, **_pred(target_start=CUT))  # target_start must be > cutoff date
    sp.rollback()


def test_evaluation_before_target_end_rejected(conn):
    a = ledger.record_prediction(conn, **_pred())
    sp = conn.begin_nested()
    with pytest.raises(sa.exc.DBAPIError, match="before its target period ends"):
        ledger.record_evaluation(conn, a["id"], evaluator_version="t", metrics={},
                                 observed_through=CUT + timedelta(days=6), actual_value=1)
    sp.rollback()


def test_double_evaluation_rejected_and_evaluations_immutable(conn):
    a = ledger.record_prediction(conn, **_pred())
    m = score_demand({"predicted_value": 10.5, "interval_low": 6, "interval_high": 15, "interval_level": 0.8,
                      "baselines": {"seasonal_naive": {"value": 9}}}, 12)
    e = ledger.record_evaluation(conn, a["id"], evaluator_version="t", metrics=m,
                                 observed_through=CUT + timedelta(days=7), actual_value=12)
    assert len(e["hash"]) == 64
    sp = conn.begin_nested()
    with pytest.raises(sa.exc.IntegrityError):
        ledger.record_evaluation(conn, a["id"], evaluator_version="t", metrics=m,
                                 observed_through=CUT + timedelta(days=8), actual_value=13)
    sp.rollback()
    sp = conn.begin_nested()
    with pytest.raises(sa.exc.DBAPIError):
        conn.execute(text("update ss.prediction_evaluations set actual_value = 0 where id = :id"), {"id": e["id"]})
    sp.rollback()
    assert ledger.verify(conn)["verified"]


def test_supersedes_must_reference_existing_prediction(conn):
    a = ledger.record_prediction(conn, **_pred())
    ledger.record_prediction(conn, **_pred(supersedes=a["id"]))
    sp = conn.begin_nested()
    with pytest.raises(sa.exc.DBAPIError):
        ledger.record_prediction(conn, **_pred(supersedes=str(uuid.uuid4())))
    sp.rollback()


def test_unknown_fields_rejected():
    with pytest.raises(ValueError):
        ledger._prediction_params(_pred(bogus=1))


def test_summary_on_ledger(conn):
    from secondseat.forecasting.summary import domain_summary
    a = ledger.record_prediction(conn, **_pred(entity_id="sum-test"))
    m = score_demand({"predicted_value": 10.5, "interval_low": 6, "interval_high": 15, "interval_level": 0.8,
                      "baselines": {"seasonal_naive": {"value": 9}}}, 12)
    ledger.record_evaluation(conn, a["id"], evaluator_version="t", metrics=m,
                             observed_through=CUT + timedelta(days=7), actual_value=12)
    s = domain_summary(conn)
    dem = next(d for d in s["domains"] if d["domain"] == "demand")
    assert dem["evaluated"] >= 1 and dem["model"]["mae"] is not None
    assert "seasonal_naive" in dem["baselines"]
    assert s["ledger"]["chain_verified"] is True
    assert "SYNTHETIC" in s["disclaimer"]


def test_tampering_by_owner_is_detected():
    """The DB owner can bypass the triggers — but verify() then reports it."""
    eng = _engine(OWNER_URL)
    with eng.connect() as c:
        try:
            a = ledger.record_prediction(c, **_pred(entity_id="tamper"))
            c.execute(text("alter table ss.predictions disable trigger user"))
            c.execute(text("update ss.predictions set predicted_value = 1000 where id = :id"), {"id": a["id"]})
            c.execute(text("alter table ss.predictions enable trigger user"))
            v = ledger.verify(c)
            assert not v["verified"]
            assert any(p["seq"] == a["seq"] and p["problem"] == "hash mismatch" for p in v["problems"])
        finally:
            c.rollback()

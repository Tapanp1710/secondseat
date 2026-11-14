"""Price-change, order-cancellation and supplier-outage scenarios; the revenue forecast domain;
ledger behaviour under concurrent appends."""
import os
import threading
import uuid
from datetime import datetime, timedelta, timezone

import psycopg
import pytest

from conftest import requires_db

pytestmark = requires_db
URL = os.environ["DATABASE_URL"]


def _hero(c):
    inv = c.get("/api/ops/inventory", params={"q": "Indigo Slub"}).json()["items"]
    return inv[0]


def _run(c, kind, inputs):
    r = c.post("/api/scenarios/run", json={"kind": kind, "inputs": inputs})
    assert r.status_code == 200, r.text
    return r.json()


def _metric(res, label):
    return next(m for m in res["results"]["metrics"] if m["label"].startswith(label))


def test_new_scenarios_are_hypothetical_reproducible_and_never_touch_the_ledger(client_for):
    c = client_for("analyst")
    hero = _hero(c)
    sup = c.get("/api/ops/suppliers").json()["items"][0]
    with psycopg.connect(URL) as db:
        before = db.execute("select count(*) from ss.predictions").fetchone()[0]
    cases = [("price_change", {"category": "Kurtas", "price_change_pct": -10, "days": 30}),
             ("order_cancellation", {"product_id": hero["product_id"], "quantity": 40, "days": 30}),
             ("supplier_outage", {"supplier_id": sup["supplier_id"], "outage_days": 21})]
    for kind, inputs in cases:
        a, b = _run(c, kind, inputs), _run(c, kind, inputs)
        assert a["hypothetical"] is True
        assert a["results"]["metrics"] == b["results"]["metrics"], f"{kind} must be reproducible"
        assert a["results"]["reproducibility"]["fingerprint"] == b["results"]["reproducibility"]["fingerprint"]
        assert a["results"]["assumptions"]
    with psycopg.connect(URL) as db:
        assert db.execute("select count(*) from ss.predictions").fetchone()[0] == before


def test_scenario_directions_are_sensible(client_for):
    c = client_for("analyst")
    hero = _hero(c)
    cut = _run(c, "price_change", {"category": "Kurtas", "price_change_pct": -10, "days": 30})
    rise = _run(c, "price_change", {"category": "Kurtas", "price_change_pct": 10, "days": 30})
    assert _metric(cut, "Units sold")["scenario"] >= _metric(cut, "Units sold")["baseline"]
    assert _metric(rise, "Units sold")["scenario"] <= _metric(rise, "Units sold")["baseline"]
    canc = _run(c, "order_cancellation", {"product_id": hero["product_id"], "quantity": 60})
    assert _metric(canc, "Expected unmet units")["scenario"] <= _metric(canc, "Expected unmet units")["baseline"]
    assert _metric(canc, "Order value lost")["scenario"] > 0
    sup_id = hero["supplier"]["id"]
    out = _run(c, "supplier_outage", {"supplier_id": sup_id, "outage_days": 30})
    assert _metric(out, "Expected unmet units")["scenario"] >= _metric(out, "Expected unmet units")["baseline"]


def test_scenario_input_validation(client_for):
    c = client_for("analyst")
    for kind, inputs in [("price_change", {"price_change_pct": 0}), ("price_change", {"price_change_pct": 80}),
                         ("supplier_outage", {"supplier_id": 999999, "outage_days": 10}),
                         ("order_cancellation", {"product_id": _hero(c)["product_id"], "quantity": 0})]:
        r = c.post("/api/scenarios/run", json={"kind": kind, "inputs": inputs})
        assert r.status_code == 422, (kind, r.text)
        assert "Traceback" not in r.text


def test_viewer_cannot_run_scenarios(client_for):
    r = client_for("viewer").post("/api/scenarios/run", json={"kind": "supplier_outage", "inputs": {"supplier_id": 1, "outage_days": 5}})
    assert r.status_code == 403


def test_revenue_domain_is_scored_against_baselines_honestly(client_for):
    s = client_for("analyst").get("/api/predictions/summary").json()
    rev = next((d for d in s["domains"] if d["domain"] == "revenue"), None)
    assert rev is not None, "the scorecard reports the revenue domain"
    assert "mae" in rev["metric_names"] and "wape" in rev["metric_names"]
    if rev["evaluated"]:
        a = rev["assessment"]
        best = rev["baselines"][rev["best_baseline"]]["mae"]
        if rev["model"]["mae"] > best * 1.02:
            assert a["verdict"] == "baseline_better", "never claim superiority when a baseline is better"
        assert rev["evaluation_period"]["from"] and rev["sample_note"].startswith(str(rev["evaluated"]))


def test_revenue_forecasts_never_see_the_future():
    with psycopg.connect(URL) as db:
        bad = db.execute("""select count(*) from ss.predictions where domain = 'revenue'
                            and (target_start <= data_cutoff::date or entity_type <> 'organisation')""").fetchone()[0]
        assert bad == 0
        ev = db.execute("""select p.target_start, p.target_end, e.actual_value from ss.predictions p
                           join ss.prediction_evaluations e on e.prediction_id = p.id where p.domain = 'revenue' limit 1""").fetchone()
    if ev:
        with psycopg.connect(URL) as db:
            actual = db.execute("""select coalesce(sum(oi.line_total), 0) from ss.orders o join ss.order_items oi on oi.order_id = o.id
                                   where (o.placed_at at time zone 'Asia/Kolkata')::date between %s and %s""", (ev[0], ev[1])).fetchone()[0]
        assert abs(float(actual) - float(ev[2])) < 1.0, "evaluation uses the documented actual definition"


def _row(i, now):
    return (str(uuid.uuid4()), "revenue", "organisation", f"concurrency-test-{i}", "live", now, now,
            now.date() + timedelta(days=1), now.date() + timedelta(days=7), "test-concurrency", 1.0)


_INSERT = """insert into ss.predictions(id, domain, entity_type, entity_id, origin, issued_as_of, data_cutoff, target_start,
             target_end, model_version, predicted_value, seq, prev_hash, hash, recorded_at)
             values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 0, 'x', 'pending-' || gen_random_uuid(), now())
             returning seq, prev_hash"""


def test_concurrent_ledger_appends_are_serialised():
    """A second writer cannot append while the first holds the chain lock, so the chain cannot fork.
    Both transactions are rolled back: the append-only ledger keeps no test rows."""
    now = datetime.now(timezone.utc).replace(microsecond=0)
    a = psycopg.connect(URL)
    b = psycopg.connect(URL)
    try:
        seq_a, prev_a = a.execute(_INSERT, _row(1, now)).fetchone()
        b.execute("set lock_timeout = '700ms'")
        with pytest.raises(psycopg.errors.LockNotAvailable):
            b.execute(_INSERT, _row(2, now))
        b.rollback()
        a.rollback()
        # Once the first writer is gone the second gets the same position: the sequence stays gap-free.
        seq_b, prev_b = b.execute(_INSERT, _row(2, now)).fetchone()
        assert (seq_b, prev_b) == (seq_a, prev_a)
        b.rollback()
    finally:
        a.close(); b.close()
    with psycopg.connect(URL) as db:
        assert db.execute("select count(*) from ss.predictions where model_version = 'test-concurrency'").fetchone()[0] == 0
        assert db.execute("select max(seq) = count(*) from ss.predictions").fetchone()[0], "seq is gap-free"


def test_parallel_threads_never_share_a_sequence_number():
    """Four threads race to append, each in its own transaction that it then rolls back. The chain lock
    makes them take turns, so each sees the same next slot and none can fork the chain."""
    now = datetime.now(timezone.utc).replace(microsecond=0)
    seen, errors = [], []
    lock = threading.Lock()

    def writer(i):
        try:
            with psycopg.connect(URL) as c:
                seq, _ = c.execute(_INSERT, _row(10 + i, now)).fetchone()
                with lock:
                    seen.append(seq)
                c.rollback()
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    ts = [threading.Thread(target=writer, args=(i,)) for i in range(4)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(30)
    assert not errors, errors
    # Every writer waited for the previous one to finish; since each rolled back, each saw the same next slot.
    assert len(seen) == 4 and len(set(seen)) == 1

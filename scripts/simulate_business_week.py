"""Isolated simulated-business-date harness (local / CI databases only; always rolled back).

Production holds a fixed synthetic snapshot (``sim_as_of``), so alert clearing, cooldown suppression,
time-based escalation and scoring of live forecasts can never be observed there. This harness
exercises those paths end to end against a *local* copy of the seeded database:

1. scan alerts and issue live forecasts at the current ``sim_as_of`` (baseline);
2. inside ONE transaction, append synthetic future days (the last N days of orders replayed N days
   later, inventory snapshots drawn down by those sales, no new support tickets) and advance
   ``sim_as_of`` by N days (default 14, which covers every live target window);
3. score matured live forecasts with ``evaluate_due`` and verify the ledger hash chain;
4. re-scan alerts (clear / redetect), resolve one alert and re-scan (cooldown suppression),
   and evaluate the 24 h escalation flag on a newly detected high alert with the clock moved +25 h;
5. issue live forecasts at the new date (current model versions);
6. ROLL BACK. Nothing persists; the script refuses non-local hosts and has no commit option.

Usage (local docker database, superuser so the date and synthetic rows can be written in-transaction):
    python scripts/simulate_business_week.py \
        --database-url postgresql://postgres:localdev@localhost:54330/postgres
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "api"))

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
DEFAULT_URL = "postgresql://postgres:localdev@localhost:54330/postgres"


def assert_local(url: str) -> None:
    host = (urlsplit(url.replace("postgresql+psycopg://", "postgresql://")).hostname or "").lower()
    if host not in LOCAL_HOSTS:
        raise SystemExit(f"refusing to run against non-local host {host!r}: this harness is for isolated databases only")


def _counts(conn) -> dict:
    from sqlalchemy import text
    q = lambda s: conn.execute(text(s)).scalar()  # noqa: E731
    return {"sim_as_of": q("select value from ss.org_settings where key='sim_as_of'"),
            "orders": q("select count(*) from ss.orders"), "predictions": q("select count(*) from ss.predictions"),
            "evaluations": q("select count(*) from ss.prediction_evaluations"), "alerts": q("select count(*) from ss.alerts"),
            "alert_events": q("select count(*) from ss.alert_events")}


def _append_synthetic_week(conn, a, days: int) -> dict:
    """Replay the last ``days`` IST days of orders ``days`` days later and draw down inventory."""
    from sqlalchemy import text
    x = lambda s, **p: conn.execute(text(s), p)  # noqa: E731
    shift = timedelta(days=days)
    win = "(o.placed_at at time zone 'Asia/Kolkata')::date between cast(:a as date) - :k + 1 and cast(:a as date)"
    o_off = x("select coalesce(max(id), 0) from ss.orders").scalar()
    i_off = x("select coalesce(max(id), 0) from ss.order_items").scalar()
    n_orders = x(f"""insert into ss.orders(id, order_no, customer_id, placed_at, channel, status, promotion_id, gross_amount,
                                          discount_amount, net_amount, ship_city, ship_state)
                    select o.id + :off, 'SIM-' || o.order_no, o.customer_id, o.placed_at + :sh, o.channel, 'placed', null,
                           o.gross_amount, o.discount_amount, o.net_amount, o.ship_city, o.ship_state
                    from ss.orders o where {win}""", off=o_off, sh=shift, a=a, k=days).rowcount
    n_items = x(f"""insert into ss.order_items(id, order_id, product_id, qty, unit_price, unit_cost, discount, line_total)
                   select i.id + :ioff, i.order_id + :off, i.product_id, i.qty, i.unit_price, i.unit_cost, i.discount, i.line_total
                   from ss.order_items i join ss.orders o on o.id = i.order_id where {win}""",
                ioff=i_off, off=o_off, a=a, k=days).rowcount
    # Daily inventory: start from the as-of snapshot, subtract replayed sales cumulatively, floor at 0.
    n_snap = x("""insert into ss.inventory_snapshots(snapshot_date, product_id, on_hand, reserved, available, inbound)
                  select d::date, s.product_id, v, 0, v, s.inbound
                  from ss.inventory_snapshots s
                  cross join generate_series(cast(:a as date) + 1, cast(:a as date) + :k, interval '1 day') d
                  cross join lateral (
                    select greatest(0, s.available - coalesce((
                      select sum(i.qty) from ss.order_items i join ss.orders o on o.id = i.order_id
                      where o.id > :off and i.product_id = s.product_id
                        and (o.placed_at at time zone 'Asia/Kolkata')::date <= d::date), 0))::int as v) z
                  where s.snapshot_date = :a
                  on conflict do nothing""", a=a, k=days, off=o_off).rowcount
    return {"orders": n_orders, "order_items": n_items, "inventory_snapshots": n_snap}


def run(conn, days: int = 14) -> dict:
    """Run the full scenario on ``conn`` WITHOUT committing. The caller must roll back."""
    from sqlalchemy import text
    from secondseat.forecasting import ledger
    from secondseat.forecasting.evaluation import evaluate_due
    from secondseat.forecasting.replay import issue_live_forecasts
    from secondseat.services import alerts, ops

    def fresh_sim():
        ops._CACHE.clear()
        return ops.sim(conn)["sim_as_of"]

    out: dict = {"before": _counts(conn)}
    a0 = fresh_sim()
    out["baseline_scan"] = alerts.scan(conn, actor="sim-harness")
    out["baseline_live_issue"] = issue_live_forecasts(conn, a0)
    out["synthetic_rows"] = _append_synthetic_week(conn, a0, days)
    a1 = a0 + timedelta(days=days)
    conn.execute(text("update ss.org_settings set value = :v where key = 'sim_as_of'"), {"v": a1.isoformat()})
    assert fresh_sim() == a1
    out["advanced"] = {"from": a0.isoformat(), "to": a1.isoformat()}

    # Prediction scoring of matured live forecasts.
    live_due = conn.execute(text("""select count(*) from ss.predictions p where p.origin='live' and p.target_end <= :a
                                    and not exists (select 1 from ss.prediction_evaluations e where e.prediction_id = p.id)"""),
                            {"a": a1}).scalar()
    out["live_due"] = live_due
    out["evaluations_written"] = evaluate_due(conn, a1)
    out["live_scored_by_domain"] = {d: n for d, n in conn.execute(text("""
        select p.domain, count(*) from ss.predictions p join ss.prediction_evaluations e on e.prediction_id = p.id
        where p.origin='live' and p.data_cutoff >= :c group by 1 order by 1"""), {"c": a0 - timedelta(days=1)})}
    v = ledger.verify(conn)
    out["ledger_verified"] = v.get("verified", not v.get("problems"))

    # Alert lifecycle on new data: clear / redetect.
    out["scan_after_advance"] = alerts.scan(conn, actor="sim-harness")
    # Cooldown: resolve an open alert by hand, then re-scan; its signal must be suppressed, not reopened.
    target = conn.execute(text("select id from ss.alerts where status='open' order by first_detected_at limit 1")).scalar()
    if target:
        alerts.transition(conn, str(target), "sim-harness", "resolve", "harness: cooldown check")
        out["scan_after_manual_resolve"] = alerts.scan(conn, actor="sim-harness")
        out["resolved_alert_status_after_rescan"] = conn.execute(
            text("select status from ss.alerts where id=:i"), {"i": target}).scalar()
    # Time-based escalation flag. Alert identity (incl. first_detected_at) is immutable by trigger, so the
    # wall clock seen by the alert service is moved 25 h forward instead (harness-only patch, restored after).
    # Only an alert first detected inside this transaction (now() = transaction start) is young enough to
    # show the flag flipping from false to true.
    hi = conn.execute(text("""select id from ss.alerts where status='open' and severity='high' and first_detected_at >= now()
                              order by first_detected_at limit 1""")).scalar()
    out["escalation_check"] = "no new high-severity alert in this run" if not hi else "checked on a newly detected alert"
    if hi:
        from datetime import datetime as _dt
        real = alerts.datetime
        out["needs_escalation_flag_now"] = alerts.get_alert(conn, str(hi))["needs_escalation"]

        class _Later(_dt):
            @classmethod
            def now(cls, tz=None):
                return real.now(tz) + timedelta(hours=25)
        alerts.datetime = _Later
        try:
            out["needs_escalation_flag_plus_25h"] = alerts.get_alert(conn, str(hi))["needs_escalation"]
        finally:
            alerts.datetime = real
    out["clear_events"] = conn.execute(text("select count(*) from ss.alert_events where action='cleared' and actor='sim-harness'")).scalar()

    # Current model versions issue live forecasts at the new cutoff.
    out["live_issue_after_advance"] = issue_live_forecasts(conn, a1)
    out["live_model_versions_at_new_cutoff"] = sorted(r[0] for r in conn.execute(text(
        "select distinct model_version from ss.predictions where origin='live' and data_cutoff >= :c"), {"c": a1}))
    out["after_in_transaction"] = _counts(conn)
    return out


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--database-url", default=os.environ.get("SIM_HARNESS_DATABASE_URL", DEFAULT_URL))
    p.add_argument("--days", type=int, default=14, help="14 covers every live target window (stock-out horizons are 14 days)")
    args = p.parse_args()
    assert_local(args.database_url)
    # Settings needed by service code (cooldown length etc.); local-only placeholders, never production values.
    os.environ["DATABASE_URL"] = args.database_url
    os.environ.setdefault("JWT_SECRET", "sim-harness-local-only-" + "x" * 32)
    os.environ.setdefault("LLM_PROVIDER", "none")
    from sqlalchemy import create_engine
    url = args.database_url.replace("postgresql://", "postgresql+psycopg://", 1)
    eng = create_engine(url)
    with eng.connect() as conn:
        trans = conn.begin()
        try:
            res = run(conn, args.days)
        finally:
            trans.rollback()
        with eng.connect() as c2:
            res["after_rollback"] = _counts(c2)
    res["rolled_back_cleanly"] = res["after_rollback"] == res["before"]
    print(json.dumps(res, indent=2, default=str))


if __name__ == "__main__":
    main()

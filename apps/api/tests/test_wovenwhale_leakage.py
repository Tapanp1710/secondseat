"""No look-ahead: a historical forecast on the WovenWhale data is identical whether or not the records AFTER its cutoff
exist. Runs inside one transaction on the local isolated WovenWhale database (owner role) and is always rolled back.
"""
import os
from datetime import date
from urllib.parse import urlsplit

import pytest

OWNER_URL = os.environ.get("WOVENWHALE_OWNER_URL", "postgresql://postgres:localdev@localhost:54330/wovenwhale")
CUTOFF = date(2026, 9, 15)


def _engine():
    if (urlsplit(OWNER_URL).hostname or "") not in ("localhost", "127.0.0.1", "::1"):
        return None
    from sqlalchemy import create_engine
    try:
        e = create_engine(OWNER_URL.replace("postgresql://", "postgresql+psycopg://", 1))
        with e.connect() as c:
            if not c.exec_driver_sql("select count(*) from ss.orders").scalar():
                return None
        return e
    except Exception:
        return None


def _forecasts(conn):
    from secondseat.forecasting.features import build_snapshot, cutoff_for
    from secondseat.forecasting.replay import _Context, demand_forecasts, revenue_forecasts, stockout_forecasts, supplier_delay_forecasts
    ctx = _Context(build_snapshot(conn, cutoff_for(CUTOFF)))
    rows = demand_forecasts(ctx, "replay") + stockout_forecasts(ctx, "replay") + revenue_forecasts(ctx, "replay") \
        + supplier_delay_forecasts(ctx, "replay", latest={}, revise_threshold=None)
    keep = ("domain", "entity_id", "target_start", "target_end", "predicted_value", "predicted_prob", "interval_low", "interval_high")
    return sorted(tuple(str(r.get(k)) for k in keep) for r in rows)


def test_historical_forecasts_do_not_depend_on_future_records():
    eng = _engine()
    if eng is None:
        pytest.skip("local WovenWhale database (owner role) not available")
    from sqlalchemy import text
    with eng.connect() as conn:
        trans = conn.begin()
        try:
            before = _forecasts(conn)
            assert before, "expected forecasts at the historical cutoff"
            cut = "timestamptz '2026-09-15 23:59:59+05:30'"
            x = lambda s: conn.execute(text(s))  # noqa: E731
            future_orders = f"(select id from ss.orders where placed_at > {cut})"
            x(f"delete from ss.web_events where occurred_at > {cut} or order_id in {future_orders}")
            x(f"delete from ss.payments where order_id in {future_orders} or occurred_at > {cut}")
            x(f"delete from ss.support_tickets where order_id in {future_orders} or opened_at > {cut}")
            x(f"delete from ss.returns where order_id in {future_orders} or requested_at > {cut}")
            x(f"delete from ss.shipment_events where shipment_id in (select id from ss.shipments where order_id in {future_orders}) or event_at > {cut}")
            x(f"delete from ss.shipments where order_id in {future_orders}")
            x(f"delete from ss.order_items where order_id in {future_orders}")
            x(f"delete from ss.orders where placed_at > {cut}")
            x("delete from ss.inventory_snapshots where snapshot_date > date '2026-09-15'")
            x(f"delete from ss.inventory_movements where moved_at > {cut}")
            # POs raised after the cutoff vanish; POs received after it become (as they were then) not yet received.
            x("delete from ss.purchase_orders where ordered_on > date '2026-09-15'")
            x("update ss.purchase_orders set received_on = null, status = 'open' where received_on > date '2026-09-15'")
            remaining = conn.execute(text(f"select count(*) from ss.orders where placed_at > {cut}")).scalar()
            assert remaining == 0
            after = _forecasts(conn)
        finally:
            trans.rollback()
    assert after == before, "a historical forecast changed when future records were removed (look-ahead leakage)"

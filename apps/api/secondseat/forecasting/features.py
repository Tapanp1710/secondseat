"""Point-in-time feature loaders — the anti-leakage boundary.

Every loader takes ``(conn, cutoff)`` and only returns information that was recorded on
or before ``cutoff``:

* orders / order_items      ``orders.placed_at <= cutoff`` (and ``>= since`` for the window)
* inventory_snapshots       ``snapshot_date <= cutoff_date``
* purchase_orders           ``ordered_on <= cutoff_date``; ``received_on`` is returned only
                            if ``<= cutoff_date`` (otherwise NULL = "not yet received");
                            ``status`` and ``notes`` are never read because they describe
                            the PO's *current* state, not its state at the cutoff
* products / suppliers      only those launched / onboarded by the cutoff; mutable
                            classification columns (e.g. ``lifecycle``) are not read

Models never touch the database themselves; they receive a :class:`Snapshot`.
``build_snapshot`` re-checks every returned timestamp against the cutoff and raises
``LeakageError`` if anything slipped through.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone

import numpy as np
from sqlalchemy import text
from sqlalchemy.engine import Connection

IST = timezone(timedelta(hours=5, minutes=30), "IST")
HERO_SKU = "SKU-SHR-LIN-001"


class LeakageError(AssertionError):
    pass


def cutoff_for(d: date) -> datetime:
    """Business cutoff for a calendar day: 23:59:59 IST."""
    return datetime.combine(d, time(23, 59, 59), IST)


def cutoff_date(cutoff: datetime) -> date:
    if cutoff.tzinfo is None:
        raise ValueError("cutoff must be timezone-aware")
    return cutoff.astimezone(IST).date()


# ───────────────────────── SQL (each statement filters on the cutoff) ─────────────────────────
# Kept as module constants so the leakage test can assert every statement is cutoff-bound.

SQL_PRODUCTS = text("""
    select p.id, p.sku, p.name, p.category, p.supplier_id, p.unit_cost, p.list_price,
           p.launched_on, p.reorder_point, p.reorder_qty, s.base_lead_days
    from ss.products p join ss.suppliers s on s.id = p.supplier_id
    where p.launched_on <= :cutoff_date
    order by p.id""")

SQL_SUPPLIERS = text("""
    select id, code, name, base_lead_days from ss.suppliers
    where onboarded_on <= :cutoff_date order by id""")

SQL_DAILY_DEMAND = text("""
    select oi.product_id, (o.placed_at at time zone 'Asia/Kolkata')::date as d,
           sum(oi.qty)::float8 as units, sum(oi.line_total)::float8 as revenue
    from ss.orders o join ss.order_items oi on oi.order_id = o.id
    where o.placed_at <= :cutoff and o.placed_at >= :since
    group by 1, 2""")

SQL_FIRST_ORDER = text("""
    select (min(placed_at) at time zone 'Asia/Kolkata')::date from ss.orders
    where placed_at <= :cutoff""")

SQL_LATEST_INVENTORY = text("""
    select distinct on (product_id) product_id, snapshot_date, on_hand, reserved, available, inbound
    from ss.inventory_snapshots
    where snapshot_date <= :cutoff_date
    order by product_id, snapshot_date desc""")

SQL_INVENTORY_HISTORY = text("""
    select product_id, min(snapshot_date) as first_d, max(snapshot_date) as last_d, count(*) as n,
           coalesce(array_agg(snapshot_date order by snapshot_date) filter (where available <= 0),
                    '{}') as stockout_days
    from ss.inventory_snapshots
    where snapshot_date <= :cutoff_date and snapshot_date >= :since_date
    group by product_id""")

SQL_PURCHASE_ORDERS = text("""
    select id, po_no, supplier_id, product_id, qty, ordered_on, promised_on,
           case when received_on <= :cutoff_date then received_on end as received_on
    from ss.purchase_orders
    where ordered_on <= :cutoff_date
    order by id""")

# Stock position (available + inbound) on the day before each past PO was raised: reveals the
# business's actual reorder trigger without reading products.reorder_point (a current value).
SQL_REORDER_HISTORY = text("""
    select po.product_id, po.ordered_on, po.qty, (po.promised_on - po.ordered_on) as promised_lead,
           (s.available + s.inbound) as position
    from ss.purchase_orders po
    join ss.inventory_snapshots s on s.product_id = po.product_id and s.snapshot_date = po.ordered_on - 1
    where po.ordered_on <= :cutoff_date and s.snapshot_date <= :cutoff_date
    order by po.product_id, po.ordered_on""")

ALL_SQL = {
    "products": SQL_PRODUCTS, "suppliers": SQL_SUPPLIERS, "daily_demand": SQL_DAILY_DEMAND,
    "first_order": SQL_FIRST_ORDER, "latest_inventory": SQL_LATEST_INVENTORY,
    "inventory_history": SQL_INVENTORY_HISTORY, "purchase_orders": SQL_PURCHASE_ORDERS,
    "reorder_history": SQL_REORDER_HISTORY,
}


# ───────────────────────── loaders ─────────────────────────

def load_products(conn: Connection, cutoff: datetime) -> list[dict]:
    rows = conn.execute(SQL_PRODUCTS, {"cutoff_date": cutoff_date(cutoff)}).mappings().all()
    return [dict(r) for r in rows]


def load_suppliers(conn: Connection, cutoff: datetime) -> dict[int, dict]:
    rows = conn.execute(SQL_SUPPLIERS, {"cutoff_date": cutoff_date(cutoff)}).mappings().all()
    return {r["id"]: dict(r) for r in rows}


@dataclass
class DemandHistory:
    product_ids: np.ndarray          # (P,)
    start: date
    end: date                        # == cutoff date
    units: np.ndarray                # (P, T)
    revenue: np.ndarray              # (P, T)
    active: np.ndarray               # (P, T) bool — on/after launch and on/after first data day

    @property
    def dows(self) -> np.ndarray:
        T = self.units.shape[1]
        return (self.start.weekday() + np.arange(T)) % 7

    @property
    def index(self) -> dict[int, int]:
        return {int(p): i for i, p in enumerate(self.product_ids)}


def load_daily_demand(conn: Connection, cutoff: datetime, products: list[dict], *,
                      lookback_days: int = 400) -> DemandHistory:
    """Daily units ordered (all orders placed, whatever their later status) per product, IST days."""
    cd = cutoff_date(cutoff)
    since = cutoff_for(cd - timedelta(days=lookback_days))
    first = conn.execute(SQL_FIRST_ORDER, {"cutoff": cutoff}).scalar()
    pids = np.array([p["id"] for p in products], dtype=int)
    if first is None:
        first = cd
    start = max(first, cd - timedelta(days=lookback_days - 1))
    T = (cd - start).days + 1
    units = np.zeros((len(pids), T))
    revenue = np.zeros((len(pids), T))
    idx = {int(p): i for i, p in enumerate(pids)}
    rows = conn.execute(SQL_DAILY_DEMAND, {"cutoff": cutoff, "since": since}).all()
    for pid, d, u, rv in rows:
        i = idx.get(pid)
        if i is None or d < start:
            continue
        if d > cd:
            raise LeakageError(f"demand row dated {d} after cutoff {cd}")
        units[i, (d - start).days] += u
        revenue[i, (d - start).days] += rv
    launch = np.array([(max(p["launched_on"], start) - start).days for p in products], dtype=int)
    active = np.arange(T)[None, :] >= launch[:, None]
    return DemandHistory(pids, start, cd, units, revenue, active)


@dataclass
class InventoryState:
    latest: dict[int, dict]                     # product_id -> latest snapshot row (<= cutoff)
    stockout_days: dict[int, list[int]]         # product_id -> ordinals with available <= 0
    first_day: dict[int, int]
    last_day: dict[int, int]


def load_inventory(conn: Connection, cutoff: datetime, *, history_days: int = 400) -> InventoryState:
    cd = cutoff_date(cutoff)
    latest = {}
    for r in conn.execute(SQL_LATEST_INVENTORY, {"cutoff_date": cd}).mappings():
        latest[r["product_id"]] = dict(r)
    so, fd, ld = {}, {}, {}
    rows = conn.execute(SQL_INVENTORY_HISTORY, {"cutoff_date": cd,
                                                "since_date": cd - timedelta(days=history_days)}).all()
    for pid, f, l, _n, days in rows:
        fd[pid], ld[pid] = f.toordinal(), l.toordinal()
        so[pid] = [d.toordinal() for d in (days or [])]
    return InventoryState(latest, so, fd, ld)


@dataclass
class PurchaseOrderAsOf:
    id: int
    po_no: str
    supplier_id: int
    product_id: int
    qty: int
    ordered_on: date
    promised_on: date
    received_on: date | None      # None = not received as of the cutoff

    @property
    def open(self) -> bool:
        return self.received_on is None


def load_purchase_orders(conn: Connection, cutoff: datetime) -> list[PurchaseOrderAsOf]:
    """POs placed by the cutoff, as they looked at the cutoff (receipt hidden if later).

    Cancellation is not time-stamped in the schema, so a PO cancelled at any time is seen
    as 'open, not received' until its promised date passes — exactly what a planner would
    have seen. The evaluator scores such POs as 'not delivered on time'.
    """
    rows = conn.execute(SQL_PURCHASE_ORDERS, {"cutoff_date": cutoff_date(cutoff)}).all()
    return [PurchaseOrderAsOf(*r) for r in rows]


def load_reorder_history(conn: Connection, cutoff: datetime) -> dict[int, list[dict]]:
    out: dict[int, list[dict]] = {}
    for r in conn.execute(SQL_REORDER_HISTORY, {"cutoff_date": cutoff_date(cutoff)}).mappings():
        out.setdefault(r["product_id"], []).append(dict(r))
    return out


@dataclass
class Snapshot:
    cutoff: datetime
    products: list[dict]
    suppliers: dict[int, dict]
    demand: DemandHistory
    inventory: InventoryState
    purchase_orders: list[PurchaseOrderAsOf]
    product_by_id: dict[int, dict] = field(default_factory=dict)
    reorder_history: dict[int, list[dict]] = field(default_factory=dict)

    @property
    def cutoff_date(self) -> date:
        return cutoff_date(self.cutoff)


def build_snapshot(conn: Connection, cutoff: datetime) -> Snapshot:
    """Everything a model may know at ``cutoff``. The only DB entry point for models."""
    cd = cutoff_date(cutoff)
    products = load_products(conn, cutoff)
    suppliers = load_suppliers(conn, cutoff)
    demand = load_daily_demand(conn, cutoff, products)
    inv = load_inventory(conn, cutoff)
    pos = load_purchase_orders(conn, cutoff)
    snap = Snapshot(cutoff, products, suppliers, demand, inv, pos, {p["id"]: p for p in products},
                    load_reorder_history(conn, cutoff))
    assert_point_in_time(snap)
    return snap


def assert_point_in_time(snap: Snapshot) -> None:
    """Defensive re-check: nothing in the snapshot is dated after the cutoff."""
    cd = snap.cutoff_date
    if snap.demand.end != cd:
        raise LeakageError("demand matrix does not end at the cutoff")
    for p in snap.products:
        if p["launched_on"] > cd:
            raise LeakageError(f"product {p['id']} launched after cutoff")
    for r in snap.inventory.latest.values():
        if r["snapshot_date"] > cd:
            raise LeakageError("inventory snapshot after cutoff")
    if any(v > cd.toordinal() for v in snap.inventory.last_day.values()):
        raise LeakageError("inventory history after cutoff")
    for po in snap.purchase_orders:
        if po.ordered_on > cd or (po.received_on is not None and po.received_on > cd):
            raise LeakageError(f"purchase order {po.po_no} leaks post-cutoff information")
    for rows in snap.reorder_history.values():
        if any(r["ordered_on"] > cd for r in rows):
            raise LeakageError("reorder history after cutoff")

"""Sunday core: business membership (tenancy), catalogue, storefront orders, inventory and the dashboard summary.

Tenancy rule: every query is scoped by a business id that comes from `member()`, which checks the caller's membership in
sd.business_members on the server. A caller who is not a member gets the same 404 as for an unknown business. Nothing
the client sends can select another business's rows.

Money is integer paise; quantities are integer milli-units. Stock never goes below zero (CHECK constraint, plus
row locks and conditional updates here). Every stock change writes an append-only sd.inventory_movements row.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.engine import Connection

from ..db import one, rows, scalar, set_business
from ..errors import ApiError

IST_ZONE = ZoneInfo("Asia/Kolkata")  # every Sunday business day is an Asia/Kolkata calendar day


def ist_date(ts: datetime | None = None) -> date:
    """The Asia/Kolkata calendar date of `ts` (now when None). A naive datetime is taken as UTC (how Postgres timestamptz
    values never arrive, but defensive for callers)."""
    ts = ts or datetime.now(timezone.utc)
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return ts.astimezone(IST_ZONE).date()


@dataclass(frozen=True)
class Member:
    business_id: str
    kind: str
    name: str
    role: str
    user_id: str

    @property
    def owner(self) -> bool:
        return self.role == "owner"


def member(conn: Connection, user: dict, biz: str) -> Member:
    r = one(conn, """select b.id, b.kind, b.name, m.role from sd.business_members m join sd.businesses b on b.id = m.business_id
                     where m.business_id = :b and m.user_id = cast(:u as uuid)""", b=biz, u=user["id"])
    if not r:
        raise ApiError(404, "not_found", "Business not found.")
    set_business(conn, r["id"])  # database row-level security: from here on this connection sees only this business (0029)
    return Member(r["id"], r["kind"], r["name"], r["role"], user["id"])


def _event_hook(conn: Connection, business_id: str, event: str, ref_id, *, version=None) -> None:
    """Queue background work (memory extraction, a debounced proactive scan) in the same transaction. Never raises.
    `version` (e.g. a meeting's analysis generation) makes a new version of the same object queue its extraction again."""
    try:
        from .jobs import enqueue_after_event
    except ImportError:  # pragma: no cover
        return
    enqueue_after_event(conn, business_id, event, ref_id, version=version)


def require_owner(m: Member) -> None:
    if not m.owner:
        raise ApiError(403, "forbidden", "Only the business owner can do this.")


def businesses(conn: Connection, user: dict) -> list[dict]:
    return rows(conn, """select b.id, b.name, b.kind, b.tagline, m.role, b.demo_data from sd.business_members m
                         join sd.businesses b on b.id = m.business_id where m.user_id = cast(:u as uuid) order by b.id""", u=user["id"])


# ───────────── catalogue ─────────────

PRODUCT_COLS = """id, sku, name, category, unit, price_paise, stock_milli, low_stock_milli, aliases, description, image_hint, active"""


def _product(r: dict) -> dict:
    return {**r, "low_stock": r["stock_milli"] <= r["low_stock_milli"]}


def products(conn: Connection, m: Member, q: str | None = None, category: str | None = None, include_inactive: bool = False) -> list[dict]:
    sql = f"select {PRODUCT_COLS} from sd.products where business_id = :b"
    params: dict = {"b": m.business_id}
    if not include_inactive:
        sql += " and active"
    if category:
        sql += " and category = :c"
        params["c"] = category
    if q and q.strip():
        sql += " and (name ilike :q or sku ilike :q or category ilike :q or exists (select 1 from unnest(aliases) a where a ilike :q))"
        params["q"] = f"%{q.strip()[:80]}%"
    return [_product(r) for r in rows(conn, sql + " order by category, name", **params)]


def product(conn: Connection, m: Member, pid: int, lock: bool = False) -> dict:
    r = one(conn, f"select {PRODUCT_COLS} from sd.products where business_id = :b and id = :p" + (" for update" if lock else ""),
            b=m.business_id, p=pid)
    if not r:
        raise ApiError(404, "not_found", "Product not found.")
    return _product(r)


def categories(conn: Connection, m: Member) -> list[dict]:
    return rows(conn, """select category as name, count(*)::int as count from sd.products where business_id = :b and active
                         group by category order by category""", b=m.business_id)


def update_product(conn: Connection, m: Member, pid: int, body: dict) -> dict:
    require_owner(m)
    p = product(conn, m, pid, lock=True)
    sets, params = [], {"b": m.business_id, "p": pid}
    for k in ("price_paise", "low_stock_milli", "active"):
        if body.get(k) is not None:
            sets.append(f"{k} = :{k}")
            params[k] = body[k]
    if sets:
        # sd.product_changes (migration 0029) is written by a trigger; these transaction-local settings name who and why
        conn.execute(text("select set_config('sunday.actor_id', :u, true), set_config('sunday.change_reason', :r, true)"),
                     {"u": str(m.user_id), "r": (str(body.get("reason") or "").strip())[:300]})
        conn.execute(text(f"update sd.products set {', '.join(sets)}, updated_at = now() where business_id = :b and id = :p"), params)
    conn.commit()
    return product(conn, m, p["id"])


def product_history(conn: Connection, m: Member, pid: int, limit: int = 100) -> dict:
    """Append-only audit of price / low-stock threshold / availability changes for one product (owner only)."""
    require_owner(m)
    product(conn, m, pid)  # 404 for another business's product
    items = rows(conn, """select c.id, c.changed_at, c.actor, u.display_name actor_name, c.reason, c.old_price_paise, c.new_price_paise,
                                 c.old_low_stock_milli, c.new_low_stock_milli, c.old_active, c.new_active
                          from sd.product_changes c left join ss.app_users u on u.id = c.actor
                          where c.business_id = :b and c.product_id = :p order by c.changed_at desc, c.id desc limit :n""",
                 b=m.business_id, p=pid, n=max(1, min(limit, 500)))
    return {"product_id": pid, "items": items}


def restock(conn: Connection, m: Member, pid: int, qty_milli: int, key: str) -> dict:
    require_owner(m)
    ref = f"restock:{pid}:{key}"
    product(conn, m, pid, lock=True)  # lock first: a concurrent retry of the same key waits here, then sees the movement
    prior = scalar(conn, "select delta_milli from sd.inventory_movements where business_id = :b and ref = :r", b=m.business_id, r=ref)
    if prior is not None:
        conn.rollback()
        if prior != qty_milli:  # the key names one request: a different quantity under it is not a retry
            raise ApiError(409, "key_reused", "This idempotency key was already used for a different restock.")
        return product(conn, m, pid)  # the same restock request again: applied once
    conn.execute(text("update sd.products set stock_milli = stock_milli + :q, updated_at = now() where business_id = :b and id = :p"),
                 {"q": qty_milli, "b": m.business_id, "p": pid})
    conn.execute(text("""insert into sd.inventory_movements(business_id, product_id, delta_milli, reason, ref, actor)
                         values (:b, :p, :q, 'restock', :r, cast(:u as uuid))"""),
                 {"b": m.business_id, "p": pid, "q": qty_milli, "r": ref, "u": m.user_id})
    conn.commit()
    return product(conn, m, pid)


def line_total(unit_price_paise: int, qty_milli: int) -> int:
    """Line total in paise, rounded half up (integer arithmetic only)."""
    return (unit_price_paise * qty_milli + 500) // 1000


# ───────────── orders ─────────────

def _order(conn: Connection, m: Member, oid: int) -> dict:
    o = one(conn, """select id, channel, status, total_paise, created_at, customer_name, decision_id from sd.orders
                     where business_id = :b and id = :o""", b=m.business_id, o=oid)
    if not o:
        raise ApiError(404, "not_found", "Order not found.")
    o["items"] = rows(conn, """select i.product_id, p.name, i.qty_milli, p.unit, i.unit_price_paise, i.line_paise from sd.order_items i
                               join sd.products p on p.business_id = i.business_id and p.id = i.product_id
                               where i.order_id = :o order by i.id""", o=oid)
    return o


def create_order(conn: Connection, m: Member, items: list[dict], key: str, customer_name: str | None) -> dict:
    """Storefront checkout. Prices come from the catalogue (never the client). All lines succeed or none: rows are locked
    in id order (no deadlocks), stock is checked, decremented and logged in one transaction. A repeated key returns the
    original order."""
    existing = scalar(conn, "select id from sd.orders where business_id = :b and idempotency_key = :k", b=m.business_id, k=f"store:{key}")
    if existing:
        return _same_cart(conn, m, existing, items)
    if not items:
        raise ApiError(422, "invalid_request", "The cart is empty.")
    merged: dict[int, int] = {}
    for it in items:
        merged[it["product_id"]] = merged.get(it["product_id"], 0) + it["qty_milli"]
    try:
        locked = {}
        for pid in sorted(merged):
            p = product(conn, m, pid, lock=True)
            if not p["active"]:
                raise ApiError(409, "unavailable", f"{p['name']} is not available.")
            if p["stock_milli"] < merged[pid]:
                raise ApiError(409, "insufficient_stock", f"Only {p['stock_milli'] / 1000:g} {p['unit']} of {p['name']} left.")
            locked[pid] = p
        lines = [(pid, q, locked[pid]["price_paise"], line_total(locked[pid]["price_paise"], q)) for pid, q in merged.items()]
        total = sum(x[3] for x in lines)
        oid = conn.execute(text("""insert into sd.orders(business_id, channel, status, customer_name, total_paise, idempotency_key, created_by)
                                   values (:b, 'storefront', 'completed', :c, :t, :k, cast(:u as uuid)) returning id"""),
                           {"b": m.business_id, "c": (customer_name or "Walk-in customer")[:120], "t": total, "k": f"store:{key}",
                            "u": m.user_id}).scalar()
        for pid, q, price, line in lines:
            _sell(conn, m, oid, pid, q, price, line, "storefront_order")
        _event_hook(conn, m.business_id, "order_created", oid)
        conn.commit()
    except IntegrityError:
        conn.rollback()  # a concurrent request with the same key won: return its order
        existing = scalar(conn, "select id from sd.orders where business_id = :b and idempotency_key = :k", b=m.business_id, k=f"store:{key}")
        if not existing:
            raise
        return _same_cart(conn, m, existing, items)
    except Exception:
        conn.rollback()
        raise
    return _order(conn, m, oid)


def _same_cart(conn: Connection, m: Member, oid: int, items: list[dict]) -> dict:
    """A replayed key returns the original order only for the same cart; reusing a key for a different cart is an error."""
    o = _order(conn, m, oid)
    want: dict[int, int] = {}
    for it in items:
        want[it["product_id"]] = want.get(it["product_id"], 0) + it["qty_milli"]
    if {i["product_id"]: i["qty_milli"] for i in o["items"]} != want:
        raise ApiError(409, "key_reused", "This idempotency key was already used for a different order.")
    return o


def _sell(conn: Connection, m: Member, oid: int, pid: int, q: int, price: int, line: int, reason: str) -> None:
    conn.execute(text("""insert into sd.order_items(order_id, business_id, product_id, qty_milli, unit_price_paise, line_paise)
                         values (:o, :b, :p, :q, :pr, :l)"""), {"o": oid, "b": m.business_id, "p": pid, "q": q, "pr": price, "l": line})
    n = conn.execute(text("""update sd.products set stock_milli = stock_milli - :q, updated_at = now()
                             where business_id = :b and id = :p and stock_milli >= :q"""), {"q": q, "b": m.business_id, "p": pid}).rowcount
    if n != 1:
        raise ApiError(409, "insufficient_stock", "Not enough stock.")
    conn.execute(text("""insert into sd.inventory_movements(business_id, product_id, delta_milli, reason, ref, actor)
                         values (:b, :p, :d, :r, :ref, cast(:u as uuid))"""),
                 {"b": m.business_id, "p": pid, "d": -q, "r": reason, "ref": f"order:{oid}", "u": m.user_id})


def orders(conn: Connection, m: Member, limit: int = 100) -> list[dict]:
    ids = [r["id"] for r in rows(conn, "select id from sd.orders where business_id = :b order by created_at desc, id desc limit :n",
                                 b=m.business_id, n=limit)]
    return [_order(conn, m, i) for i in ids]


def movements(conn: Connection, m: Member, limit: int = 200) -> list[dict]:
    return rows(conn, """select v.id, v.product_id, p.name, p.unit, v.delta_milli, v.reason, v.ref, u.display_name actor, v.at
                         from sd.inventory_movements v join sd.products p on p.business_id = v.business_id and p.id = v.product_id
                         left join ss.app_users u on u.id = v.actor where v.business_id = :b order by v.at desc, v.id desc limit :n""",
                b=m.business_id, n=limit)


def summary(conn: Connection, m: Member) -> dict:
    tz = "Asia/Kolkata"
    rev = one(conn, f"""select coalesce(sum(total_paise) filter (where (created_at at time zone '{tz}')::date = (now() at time zone '{tz}')::date), 0) today,
                               coalesce(sum(total_paise) filter (where (created_at at time zone '{tz}')::date
                                                                 > (now() at time zone '{tz}')::date - 7), 0) d7,
                               count(*) filter (where (created_at at time zone '{tz}')::date = (now() at time zone '{tz}')::date) orders_today
                        from sd.orders where business_id = :b and status = 'completed'""", b=m.business_id)
    by_day = rows(conn, f"""select to_char(d, 'YYYY-MM-DD') as day, coalesce(sum(o.total_paise), 0)::bigint revenue_paise
                            from generate_series((now() at time zone '{tz}')::date - 6, (now() at time zone '{tz}')::date, interval '1 day') d
                            left join sd.orders o on o.business_id = :b and o.status = 'completed'
                                 and (o.created_at at time zone '{tz}')::date = d::date
                            group by d order by d""", b=m.business_id)
    # the same 7 Asia/Kolkata calendar days as revenue_by_day (today and the 6 days before), so the figures reconcile
    top = rows(conn, f"""select i.product_id, p.name, p.unit, sum(i.qty_milli)::bigint qty_milli, sum(i.line_paise)::bigint revenue_paise
                         from sd.order_items i join sd.orders o on o.id = i.order_id
                         join sd.products p on p.business_id = i.business_id and p.id = i.product_id
                         where i.business_id = :b and o.status = 'completed'
                           and (o.created_at at time zone '{tz}')::date > (now() at time zone '{tz}')::date - 7
                         group by 1, 2, 3 order by revenue_paise desc, i.product_id limit 5""", b=m.business_id)
    low = [_product(r) for r in rows(conn, f"""select {PRODUCT_COLS} from sd.products where business_id = :b and active
                                              and stock_milli <= low_stock_milli order by stock_milli::numeric / greatest(low_stock_milli, 1)""",
                                     b=m.business_id)]
    pending = scalar(conn, """select count(*) from sd.decisions where business_id = :b and status in ('pending', 'deferred', 'needs_clarification')""",
                     b=m.business_id)
    demo = scalar(conn, "select demo_data from sd.businesses where id = :b", b=m.business_id)
    return {"revenue_today_paise": int(rev["today"]), "revenue_7d_paise": int(rev["d7"]), "orders_today": int(rev["orders_today"]),
            "pending_decisions": int(pending), "low_stock": low, "top_products": top, "revenue_by_day": by_day, "demo_data": bool(demo)}

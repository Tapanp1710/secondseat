"""Sunday Business Intelligence Engine: deterministic SQL analytics over one business's persisted data.

Rules (see docs/sunday/INTELLIGENCE_AND_REASONING.md):
* Every figure is computed here from sd.* rows scoped to ONE business id that the caller obtained from core.member().
  No LLM is involved; nothing is forecast beyond the stated arithmetic rule.
* Money is integer paise and quantities integer milli-units; sums and differences are integer. Percentages are the only
  derived decimals and are rounded to one place for display.
* Every item carries `evidence` ([{type, id, label}] pointing at real rows: order, product, decision, conversation,
  counter_transaction, inventory_movement, meeting_output) and the `rule` that produced it.
* `data_label` is 'synthetic_demo' when sd.businesses.demo_data is true (the seed marks Kirana and WovenWhale so), else 'live'.
* Dates are calendar days in Asia/Kolkata. The current window is the last `days` days including today; the previous window
  is the `days` days before it.
"""
from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.engine import Connection

from ..db import one, rows, scalar
from ..errors import ApiError

TZ = "Asia/Kolkata"
ALLOWED_DAYS = (7, 14, 30)
REORDER_HORIZON_DAYS = 5      # reorder lists: products with less than this many days of stock (a review horizon, NOT a lead time)
LEAD_DAYS, SAFETY_DAYS = 3, 2  # legacy names for the 5-day horizon (Sunday records no supplier lead time and uses none)
TARGET_COVER_DAYS = 14        # default cover days of the reorder target (DEFAULT_COVER_DAYS; configurable per business/product)
REORDER_WINDOW_DAYS = 14      # sales window behind every reorder figure (insights, /ask, proactive purchase orders)
PRICE_DEVIATION_PCT = 10      # a sale / agreement this far from list price is an anomaly
REPEAT_DISCOUNT_MIN = 2       # discounted this many times in the window = repeated discounting
STALE_HOURS = 48              # matches decisions.STALE_AFTER
AGEING_HOURS = 24
REPEAT_DEFER_MIN = 2
EVIDENCE_CAP = 10

OUT_OF_STOCK_TEXT = "the shopkeeper said it is not available"   # conversations.CANCEL_TEXT['out_of_stock']
LEFT_TEXTS = ("the customer left", "the customer declined")
GENERIC_CUSTOMERS = ("Walk-in customer", "Counter customer", "Demo customer", "")


def ev(type_: str, id_, label: str) -> dict:
    return {"type": type_, "id": str(id_), "label": label[:160]}


def rupees(paise: int | None) -> str:
    """Display only (integer paise in, exact string out)."""
    if paise is None:
        return "—"
    sign = "-" if paise < 0 else ""
    p = abs(int(paise))
    whole, frac = divmod(p, 100)
    return f"{sign}₹{_indian(whole)}" + (f".{frac:02d}" if frac else "")


def _indian(n: int) -> str:
    """Indian digit grouping: 1234567 -> 12,34,567."""
    s = str(n)
    if len(s) <= 3:
        return s
    head, tail = s[:-3], s[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return ",".join(parts) + "," + tail


def qty(milli: int | None, unit: str) -> str:
    if milli is None:
        return "—"
    whole, frac = divmod(abs(int(milli)), 1000)
    s = f"{whole}" + (f".{frac:03d}".rstrip("0") if frac else "")
    return f"{'-' if milli < 0 else ''}{s} {unit}"


def pct_change(cur: int, prev: int) -> float | None:
    """(cur - prev) / prev in percent, one decimal; None when there is no base to compare with."""
    if not prev:
        return None
    return round((cur - prev) * 1000 // prev / 10, 1) if cur >= prev else -round((prev - cur) * 1000 // prev / 10, 1)


def pct_of(part: int, whole: int) -> float | None:
    if not whole:
        return None
    return round(part * 1000 // whole / 10, 1)


def data_label(conn: Connection, business_id: str) -> str:
    demo = scalar(conn, "select demo_data from sd.businesses where id = :b", b=business_id)
    return "synthetic_demo" if demo else "live"


def _days(days: int) -> int:
    return days if days in ALLOWED_DAYS else 7


_WIN = f"""(o.created_at at time zone '{TZ}')::date between (now() at time zone '{TZ}')::date - (:d - 1)
                                                        and (now() at time zone '{TZ}')::date"""
_PREV = f"""(o.created_at at time zone '{TZ}')::date between (now() at time zone '{TZ}')::date - (2 * :d - 1)
                                                         and (now() at time zone '{TZ}')::date - :d"""


# ───────────── sales trend ─────────────

def sales_trend(conn: Connection, b: str, days: int = 7) -> dict:
    d = _days(days)
    daily = rows(conn, f"""select to_char(g, 'YYYY-MM-DD') as day, count(o.id)::int as orders,
                                  coalesce(sum(o.total_paise), 0)::bigint as revenue_paise
                           from generate_series((now() at time zone '{TZ}')::date - (:d - 1), (now() at time zone '{TZ}')::date,
                                                interval '1 day') g
                           left join sd.orders o on o.business_id = :b and o.status = 'completed'
                                and (o.created_at at time zone '{TZ}')::date = g::date
                           group by g order by g""", b=b, d=d)
    for r in daily:
        r["revenue_paise"] = int(r["revenue_paise"])
    weeks = one(conn, f"""select
          coalesce(sum(total_paise) filter (where (created_at at time zone '{TZ}')::date > (now() at time zone '{TZ}')::date - 7), 0)::bigint this_rev,
          count(*) filter (where (created_at at time zone '{TZ}')::date > (now() at time zone '{TZ}')::date - 7)::int this_orders,
          coalesce(sum(total_paise) filter (where (created_at at time zone '{TZ}')::date between (now() at time zone '{TZ}')::date - 13
                                                 and (now() at time zone '{TZ}')::date - 7), 0)::bigint last_rev,
          count(*) filter (where (created_at at time zone '{TZ}')::date between (now() at time zone '{TZ}')::date - 13
                                 and (now() at time zone '{TZ}')::date - 7)::int last_orders
        from sd.orders where business_id = :b and status = 'completed'""", b=b)
    this_rev, last_rev = int(weeks["this_rev"]), int(weeks["last_rev"])
    recent = rows(conn, f"""select o.id, o.total_paise, to_char(o.created_at at time zone '{TZ}', 'YYYY-MM-DD HH24:MI') at from sd.orders o
                            where o.business_id = :b and o.status = 'completed'
                              and (o.created_at at time zone '{TZ}')::date > (now() at time zone '{TZ}')::date - 7
                            order by o.created_at desc, o.id desc limit :n""", b=b, n=EVIDENCE_CAP)
    # what moved: per-product revenue this week vs last week (the biggest absolute changes)
    drivers = rows(conn, f"""select p.id product_id, p.name, p.unit,
          coalesce(sum(i.line_paise) filter (where (o.created_at at time zone '{TZ}')::date > (now() at time zone '{TZ}')::date - 7), 0)::bigint this_rev,
          coalesce(sum(i.line_paise) filter (where (o.created_at at time zone '{TZ}')::date between (now() at time zone '{TZ}')::date - 13
                                                    and (now() at time zone '{TZ}')::date - 7), 0)::bigint last_rev
        from sd.order_items i join sd.orders o on o.id = i.order_id and o.business_id = i.business_id
        join sd.products p on p.business_id = i.business_id and p.id = i.product_id
        where i.business_id = :b and o.status = 'completed' and (o.created_at at time zone '{TZ}')::date > (now() at time zone '{TZ}')::date - 14
        group by p.id, p.name, p.unit""", b=b)
    for r in drivers:
        r["this_rev"], r["last_rev"] = int(r["this_rev"]), int(r["last_rev"])
        r["change_paise"] = r["this_rev"] - r["last_rev"]
    drivers.sort(key=lambda r: (-abs(r["change_paise"]), r["product_id"]))
    days_this = sum(1 for r in daily[-7:] if r["orders"])
    return {
        "daily": daily,
        "this_week": {"revenue_paise": this_rev, "orders": weeks["this_orders"]},
        "last_week": {"revenue_paise": last_rev, "orders": weeks["last_orders"]},
        "change_paise": this_rev - last_rev,
        "change_pct": pct_change(this_rev, last_rev),
        "days_with_sales_this_week": days_this,
        "drivers": [{"product_id": r["product_id"], "name": r["name"], "this_week_paise": r["this_rev"], "last_week_paise": r["last_rev"],
                     "change_paise": r["change_paise"], "evidence": [ev("product", r["product_id"], r["name"])]}
                    for r in drivers[:5] if r["change_paise"]],
        "evidence": [ev("order", r["id"], f"order {r['id']} {rupees(r['total_paise'])} at {r['at']}") for r in recent],
        "rule": "completed orders by Asia/Kolkata calendar day; this week = last 7 days incl. today, last week = the 7 days before; "
                "change % = (this − last) ÷ last",
    }


# ───────────── product performance ─────────────

def _per_product(conn: Connection, b: str, d: int) -> list[dict]:
    out = rows(conn, f"""select p.id product_id, p.name, p.unit, p.category, p.price_paise, p.stock_milli, p.low_stock_milli, p.supplier_id,
                                coalesce(s.qty, 0)::bigint sold_milli, coalesce(s.rev, 0)::bigint revenue_paise, coalesce(s.n, 0)::int orders,
                                coalesce(pv.rev, 0)::bigint prev_revenue_paise,
                                to_char(s.last_sale at time zone '{TZ}', 'YYYY-MM-DD HH24:MI') last_sale, s.order_ids
                         from sd.products p
                         left join (select i.product_id, sum(i.qty_milli) qty, sum(i.line_paise) rev, count(distinct o.id) n,
                                           max(o.created_at) last_sale, (array_agg(o.id order by o.created_at desc, o.id desc))[1:5] order_ids
                                    from sd.order_items i join sd.orders o on o.id = i.order_id and o.business_id = i.business_id
                                    where i.business_id = :b and o.status = 'completed' and {_WIN}
                                    group by i.product_id) s on s.product_id = p.id
                         left join (select i.product_id, sum(i.line_paise) rev
                                    from sd.order_items i join sd.orders o on o.id = i.order_id and o.business_id = i.business_id
                                    where i.business_id = :b and o.status = 'completed' and {_PREV}
                                    group by i.product_id) pv on pv.product_id = p.id
                         where p.business_id = :b and p.active order by p.id""", b=b, d=d)
    for r in out:
        r["sold_milli"], r["revenue_paise"], r["prev_revenue_paise"] = int(r["sold_milli"]), int(r["revenue_paise"]), int(r["prev_revenue_paise"])
        r["daily_rate_milli"] = r["sold_milli"] // d
        r["days_of_cover"] = (r["stock_milli"] * 10 // r["daily_rate_milli"]) / 10 if r["daily_rate_milli"] else None
        r["order_ids"] = list(r["order_ids"] or [])
        r["stock_milli"], r["low_stock_milli"] = int(r["stock_milli"]), int(r["low_stock_milli"])
    return out


def _prod_item(r: dict) -> dict:
    return {"product_id": r["product_id"], "name": r["name"], "unit": r["unit"], "category": r["category"],
            "sold_milli": r["sold_milli"], "revenue_paise": r["revenue_paise"], "orders": r["orders"],
            "prev_revenue_paise": r["prev_revenue_paise"], "change_pct": pct_change(r["revenue_paise"], r["prev_revenue_paise"]),
            "stock_milli": r["stock_milli"], "price_paise": r["price_paise"], "days_of_cover": r["days_of_cover"], "last_sale": r["last_sale"],
            "evidence": [ev("product", r["product_id"], r["name"])] + [ev("order", o, f"order {o}") for o in r["order_ids"]]}


def product_performance(conn: Connection, b: str, days: int = 7, per: list[dict] | None = None) -> dict:
    d = _days(days)
    per = per if per is not None else _per_product(conn, b, d)
    total = sum(r["revenue_paise"] for r in per)
    best = sorted([r for r in per if r["revenue_paise"] > 0], key=lambda r: (-r["revenue_paise"], r["product_id"]))
    slow = sorted([r for r in per if r["stock_milli"] > 0 and r["sold_milli"] == 0],
                  key=lambda r: (-(r["stock_milli"] * r["price_paise"]), r["product_id"]))
    items = [{**_prod_item(r), "share_pct": pct_of(r["revenue_paise"], total)} for r in sorted(per, key=lambda r: (-r["revenue_paise"], r["product_id"]))]
    return {
        "items": items,
        "best_sellers": [{**_prod_item(r), "rule": f"top revenue in the last {d} days"} for r in best[:5]],
        "slow_moving": [{**_prod_item(r), "stock_value_paise": r["stock_milli"] * r["price_paise"] // 1000,
                         "rule": f"stock on hand but no completed sale in the last {d} days"} for r in slow[:8]],
        "total_revenue_paise": total,
        "rule": f"order lines of completed orders in the last {d} days; previous = the {d} days before",
    }


# ───────────── stock-outs and unavailable demand ─────────────

def stock_outs(conn: Connection, b: str, days: int = 7) -> dict:
    d = _days(days)
    hits = rows(conn, f"""with led as (
            select v.id, v.product_id, v.delta_milli, v.reason, v.ref, v.at,
                   sum(v.delta_milli) over (partition by v.product_id order by v.id) bal  -- id = order applied (backdated rows keep their place)
            from sd.inventory_movements v where v.business_id = :b)
        select l.id, l.product_id, p.name, p.unit, l.ref, to_char(l.at at time zone '{TZ}', 'YYYY-MM-DD HH24:MI') at
        from led l join sd.products p on p.business_id = :b and p.id = l.product_id
        where l.bal <= 0 and l.delta_milli < 0
          and (l.at at time zone '{TZ}')::date > (now() at time zone '{TZ}')::date - :d
        order by l.at desc, l.id desc limit 50""", b=b, d=d)
    zero_now = rows(conn, """select id, name, unit from sd.products where business_id = :b and active and stock_milli = 0 order by id""", b=b)
    unavailable = unavailable_demand(conn, b, d)
    events = []
    for h in hits:
        e = [ev("inventory_movement", h["id"], f"stock of {h['name']} reached zero at {h['at']}"), ev("product", h["product_id"], h["name"])]
        if h["ref"] and h["ref"].startswith("order:") and h["ref"][6:].isdigit():
            e.append(ev("order", h["ref"][6:], f"order {h['ref'][6:]}"))
        events.append({"product_id": h["product_id"], "name": h["name"], "at": h["at"], "evidence": e,
                       "rule": "running balance of the stock ledger reached zero after a sale"})
    return {
        "ledger_stock_outs": events,
        "currently_out_of_stock": [{"product_id": r["id"], "name": r["name"], "evidence": [ev("product", r["id"], r["name"])],
                                    "rule": "catalogue stock is 0 now"} for r in zero_now],
        "unavailable_requests": unavailable,
        "rule": f"last {d} days: stock ledger (sd.inventory_movements) running balance; counter conversations where the shopkeeper "
                "said the product is not available",
    }


def unavailable_demand(conn: Connection, b: str, days: int = 7) -> dict:
    """Customer requests that could not be served: counter negotiations cancelled because the shopkeeper said the product is
    not available, plus shopkeeper 'not available' turns in counter conversations with no identifiable catalogue product."""
    from .negotiation import _OOS_RE
    d = _days(days)
    txns = rows(conn, f"""select t.id, t.product_id, p.name, t.conversation_id::text conversation_id,
                                 to_char(t.updated_at at time zone '{TZ}', 'YYYY-MM-DD HH24:MI') at
                          from sd.counter_transactions t join sd.products p on p.business_id = t.business_id and p.id = t.product_id
                          where t.business_id = :b and t.state = 'CANCELLED'
                            and exists (select 1 from unnest(t.uncertainty) u where u like :oos)
                            and (t.updated_at at time zone '{TZ}')::date > (now() at time zone '{TZ}')::date - :d
                          order by t.updated_at desc, t.id desc""", b=b, d=d, oos=f"%{OUT_OF_STOCK_TEXT}%")
    by_product: dict[int, dict] = {}
    for t in txns:
        g = by_product.setdefault(t["product_id"], {"product_id": t["product_id"], "name": t["name"], "requests": 0, "evidence": [
            ev("product", t["product_id"], t["name"])], "rule": "counter negotiation cancelled because the product was not available"})
        g["requests"] += 1
        if len(g["evidence"]) < EVIDENCE_CAP:
            g["evidence"] += [ev("counter_transaction", t["id"], f"request for {t['name']} at {t['at']}"),
                              ev("conversation", t["conversation_id"], f"counter conversation at {t['at']}")]
    covered = {t["conversation_id"] for t in txns}
    turns = rows(conn, f"""select u.id, u.conversation_id::text conversation_id, u.text,
                                  to_char(u.created_at at time zone '{TZ}', 'YYYY-MM-DD HH24:MI') at
                           from sd.utterances u join sd.conversations c on c.business_id = u.business_id and c.id = u.conversation_id
                           where u.business_id = :b and c.kind = 'counter' and u.speaker_role = 'shopkeeper'
                             and (u.created_at at time zone '{TZ}')::date > (now() at time zone '{TZ}')::date - :d
                           order by u.id desc limit 500""", b=b, d=d)
    other = [{"utterance_id": u["id"], "conversation_id": u["conversation_id"], "at": u["at"],
              "evidence": [ev("conversation", u["conversation_id"], f"counter conversation at {u['at']}"),
                           ev("utterance", u["id"], f"shopkeeper said it is not available ({u['at']})")],
              "rule": "shopkeeper said 'not available' but no catalogue product was identified"}
             for u in turns if u["conversation_id"] not in covered and _OOS_RE.search(u["text"].lower())]
    items = sorted(by_product.values(), key=lambda g: (-g["requests"], g["product_id"]))
    return {"by_product": items, "unidentified": other[:EVIDENCE_CAP], "total_requests": sum(g["requests"] for g in items) + len(other)}


# ───────────── reorder (the ONE reorder calculation: Insights, /ask, /analytics and every purchase-order proposal use it) ─────────────
#
# Owner decision 3 (docs/sunday/OPERATIONS_ENGINE.md "Reorder calculation"):
#   target = max(forecast demand over cover days, level multiplier × low-stock level)        defaults 14 days and 2×
#   order  = target − usable stock − confirmed incoming stock, never below 0, rounded UP to the pack size (or whole pieces)
# `reorder_calc` is the pure arithmetic; `reorder_plan` gathers its inputs from the database for every active product. Nothing
# else in Sunday computes a purchase quantity.

DEFAULT_COVER_DAYS = 14
DEFAULT_LEVEL_MULTIPLIER_TENTHS = 20       # 2.0 × the low-stock level (integer tenths: exact arithmetic)
WHOLE_UNITS = ("piece", "pack")
BASES = ("sales_full_window", "sales_short_history", "no_sales_history")


def _mult_txt(tenths: int) -> str:
    return f"{tenths // 10}" if tenths % 10 == 0 else f"{tenths // 10}.{tenths % 10}"


def reorder_calc(*, stock_milli: int, low_stock_milli: int, sold_milli: int, history_days: int, unit: str,
                 window_days: int = REORDER_WINDOW_DAYS, cover_days: int = DEFAULT_COVER_DAYS,
                 level_multiplier_tenths: int = DEFAULT_LEVEL_MULTIPLIER_TENTHS, pack_size_milli: int | None = None,
                 reserved_milli: int = 0, incoming_milli: int = 0, draft_po_milli: int = 0, draft_po_count: int = 0,
                 first_record: str | None = None) -> dict:
    """The reorder quantity for one product and every input behind it (integer milli-units of the product's unit).

    Inputs (all explicit, so every surface passes the same numbers):
      stock_milli       on-hand stock (sd.products.stock_milli; sales move it only when they complete)
      reserved_milli    stock promised but not yet moved. Sunday has no reservations (orders are only completed or cancelled;
                        an open sale decision is not an agreement to deliver), so callers pass 0. usable = stock − reserved.
      incoming_milli    CONFIRMED incoming stock. Sunday's purchase orders are drafts that are never sent or received, so
                        nothing is confirmed and callers pass 0. Drafts are reported (draft_po_*) but never subtracted.
      sold_milli        completed sales in the window; history_days = days of that window the product has records for
                        (≤ window_days; 0 = no record at all)
    Rule: rate = sold ÷ history days (floored); demand = rate × cover days; level target = ⌈level × multiplier⌉;
    target = max(demand, level target); need = max(target − usable − incoming, 0); order = need rounded UP to the pack size,
    else to whole units for piece/pack, else exact (kg, g, l, ml). No sales in the window (or no history at all): demand is 0
    and the target is the level target alone (the documented fallback); nothing is extrapolated and no lead time is used.
    Raises ValueError on impossible inputs (negative quantities, a fractional pack of a countable unit, ...)."""
    ints = dict(stock_milli=stock_milli, low_stock_milli=low_stock_milli, sold_milli=sold_milli, history_days=history_days,
                window_days=window_days, cover_days=cover_days, level_multiplier_tenths=level_multiplier_tenths,
                reserved_milli=reserved_milli, incoming_milli=incoming_milli, draft_po_milli=draft_po_milli, draft_po_count=draft_po_count)
    for k, v in ints.items():
        if not isinstance(v, int) or isinstance(v, bool) or v < 0:
            raise ValueError(f"{k} must be a non-negative integer")
    if not 1 <= window_days or history_days > window_days:
        raise ValueError("history_days must be between 0 and window_days")
    if not 1 <= cover_days <= 90 or not 10 <= level_multiplier_tenths <= 100:
        raise ValueError("cover_days must be 1..90 and the level multiplier 1.0..10.0")
    if pack_size_milli is not None and (not isinstance(pack_size_milli, int) or isinstance(pack_size_milli, bool) or pack_size_milli <= 0
                                        or (unit in WHOLE_UNITS and pack_size_milli % 1000)):
        raise ValueError("pack_size_milli must be a positive integer (whole units for piece/pack)")
    usable = max(stock_milli - reserved_milli, 0)
    if sold_milli and history_days:
        rate = sold_milli // history_days
        basis = "sales_full_window" if history_days >= window_days else "sales_short_history"
    else:
        rate, basis = 0, "no_sales_history"
    demand = rate * cover_days
    level_target = -(-low_stock_milli * level_multiplier_tenths // 10)
    target = max(demand, level_target)
    need = max(target - usable - incoming_milli, 0)
    if pack_size_milli:
        order, rounding = -(-need // pack_size_milli) * pack_size_milli, "pack"
    elif unit in WHOLE_UNITS:
        order, rounding = -(-need // 1000) * 1000, "whole_unit"
    else:
        order, rounding = need, "exact"
    mult = _mult_txt(level_multiplier_tenths)
    notes = []
    if basis == "no_sales_history":
        notes.append(f"No sales history: no completed sale in the last {window_days} days" if history_days else
                     "No sales history: no sale or stock record for this product yet")
        notes[-1] += f", so the target is {mult} × the low-stock level (no demand is assumed)."
    elif basis == "sales_short_history":
        notes.append(f"Only {history_days} day(s) of history" + (f" (first record {first_record})" if first_record else "")
                     + f": the daily rate uses those {history_days} day(s), not {window_days}.")
    if draft_po_milli:
        notes.append(f"Draft purchase orders ({qty(draft_po_milli, unit)} in {draft_po_count} draft(s)) are not subtracted: "
                     "Sunday never sends them, so nothing is confirmed incoming.")
    q = lambda m: qty(m, unit)
    rate_txt = (f"daily rate {q(rate)}/day = {q(sold_milli)} sold ÷ {history_days} day(s) of history (window {window_days} days)"
                if basis != "no_sales_history" else f"daily rate 0 (no completed sales in the last {window_days} days)")
    explanation = (f"{rate_txt}; demand for {cover_days} days = {q(demand)}; {mult} × low-stock level {q(low_stock_milli)} = "
                   f"{q(level_target)}; target = the larger = {q(target)}; usable stock {q(usable)}"
                   + (f" ({q(stock_milli)} on hand − {q(reserved_milli)} reserved)" if reserved_milli else "")
                   + f"; confirmed incoming {q(incoming_milli)}; need {q(need)}; order {q(order)}"
                   + {"pack": f" (rounded up to whole packs of {q(pack_size_milli or 0)})",
                      "whole_unit": f" (rounded up to whole {unit}s)", "exact": ""}[rounding] + ".")
    return {"daily_rate_milli": rate, "window_days": window_days, "history_days": history_days, "first_record": first_record,
            "sold_milli": sold_milli, "basis": basis, "cover_days": cover_days, "demand_milli": demand,
            "low_stock_milli": low_stock_milli, "level_multiplier": float(mult), "level_target_milli": level_target,
            "target_milli": target, "stock_milli": stock_milli, "reserved_milli": reserved_milli, "usable_stock_milli": usable,
            "incoming_milli": incoming_milli, "draft_po_milli": draft_po_milli, "draft_po_count": draft_po_count,
            "need_milli": need, "pack_size_milli": pack_size_milli, "rounding": rounding, "unit": unit,
            "suggested_qty_milli": order, "notes": notes, "explanation": explanation + (" " + " ".join(notes) if notes else ""),
            "rule": reorder_rule(window_days, cover_days, level_multiplier_tenths)}


def reorder_qty_milli(stock_milli: int, low_stock_milli: int, daily_rate_milli: int, unit: str) -> int:
    """Default-rule quantity for a product with a full window of history at `daily_rate_milli` (kept for callers and tests that
    reason in rates): exactly reorder_calc with sold = rate × window."""
    return reorder_calc(stock_milli=stock_milli, low_stock_milli=low_stock_milli, sold_milli=daily_rate_milli * REORDER_WINDOW_DAYS,
                        history_days=REORDER_WINDOW_DAYS, unit=unit)["suggested_qty_milli"]


def reorder_rule(d: int = REORDER_WINDOW_DAYS, cover_days: int = DEFAULT_COVER_DAYS,
                 level_multiplier_tenths: int = DEFAULT_LEVEL_MULTIPLIER_TENTHS) -> str:
    """The stated rule behind every reorder figure (shown with each recommendation)."""
    mult = _mult_txt(level_multiplier_tenths)
    return (f"daily rate = completed sales in the last {d} Asia/Kolkata calendar days (incl. today) ÷ the days of that window the "
            f"product has records for (fewer for a new product; no sales = no demand assumed); "
            f"listed when stock < rate × {REORDER_HORIZON_DAYS} days or at or below your low-stock level; "
            f"target = the larger of {cover_days} days of demand and {mult} × your low-stock level; "
            f"order = target − usable stock − confirmed incoming stock, never below 0, rounded up to the pack size "
            f"(pieces and packs to whole units; kg and litres exact); "
            "draft purchase orders are shown but not subtracted because Sunday never sends them, and no supplier lead time is used")


def reorder_settings(conn: Connection, b: str) -> dict:
    """The business-level reorder rule (sd.alert_settings; defaults 14 days and 2× when the business has no row)."""
    r = one(conn, "select reorder_cover_days, reorder_level_multiplier from sd.alert_settings where business_id = :b", b=b)
    if not r:
        return {"cover_days": DEFAULT_COVER_DAYS, "level_multiplier_tenths": DEFAULT_LEVEL_MULTIPLIER_TENTHS}
    return {"cover_days": int(r["reorder_cover_days"]), "level_multiplier_tenths": int(round(r["reorder_level_multiplier"] * 10))}


REORDER_PRODUCT_FIELDS = ("reorder_cover_days", "reorder_level_multiplier", "pack_size_milli")


def product_reorder_rule(conn: Connection, b: str, pid: int) -> dict:
    """A product's own reorder settings (null = use the business setting / no pack) and the values in effect."""
    r = one(conn, "select unit, reorder_cover_days, reorder_level_multiplier, pack_size_milli from sd.products where business_id = :b and id = :p",
            b=b, p=pid)
    if not r:
        return {}
    biz = reorder_settings(conn, b)
    mult = float(r["reorder_level_multiplier"]) if r["reorder_level_multiplier"] is not None else None
    return {"reorder_cover_days": r["reorder_cover_days"], "reorder_level_multiplier": mult, "pack_size_milli": r["pack_size_milli"],
            "reorder_rule_in_effect": {"cover_days": r["reorder_cover_days"] or biz["cover_days"],
                                       "level_multiplier": mult if mult is not None else biz["level_multiplier_tenths"] / 10,
                                       "pack_size_milli": r["pack_size_milli"],
                                       "source": "product" if (r["reorder_cover_days"] or mult is not None) else "business"}}


def set_product_reorder_rule(conn: Connection, b: str, pid: int, fields: dict) -> None:
    """Write a product's reorder overrides (the only write in this module; the caller checked the owner role and commits).
    `fields` holds only the keys the owner sent; None clears an override. Ranges are enforced by the request model and again
    by the table's check constraints (migration 0033); a pack of a countable unit must be whole units."""
    fields = {k: v for k, v in fields.items() if k in REORDER_PRODUCT_FIELDS}
    if not fields:
        return
    unit = scalar(conn, "select unit from sd.products where business_id = :b and id = :p for update", b=b, p=pid)
    if unit is None:
        raise ApiError(404, "not_found", "Product not found.")
    pack = fields.get("pack_size_milli")
    if pack is not None and unit in WHOLE_UNITS and pack % 1000:
        raise ApiError(422, "invalid_request", f"A pack of {unit}s must be a whole number of {unit}s (pack_size_milli in steps of 1000).")
    conn.execute(text(f"update sd.products set {', '.join(f'{k} = :{k}' for k in fields)}, updated_at = now() "
                      "where business_id = :b and id = :p"),
                 {**{k: (str(v) if k == "reorder_level_multiplier" and v is not None else v) for k, v in fields.items()}, "b": b, "p": pid})


def reorder_plan(conn: Connection, b: str, per: list[dict] | None = None) -> list[dict]:
    """Every active product with the shared reorder figures: the single source of truth for reorder quantities.

    `per` may be passed only if it was computed by `_per_product(conn, b, REORDER_WINDOW_DAYS)`.
    Each row keeps the _per_product fields and adds: daily_rate_milli and days_of_cover (from reorder_calc: sold ÷ days of
    history; days of cover = usable stock ÷ rate, floored to 0.1, None without sales), below_cover (rate > 0 and usable stock
    < rate × REORDER_HORIZON_DAYS), at_or_below_level (stock ≤ low-stock level), suggested_qty_milli, and `reorder` (the full
    reorder_calc result: every input, the rule, the rounding and an explanation).

    Window: the last REORDER_WINDOW_DAYS calendar days in Asia/Kolkata including today. History: a product's first record is
    its earliest stock movement or completed sale (Sunday stores no product creation date); history days = days from that IST
    date to today inclusive, capped at the window. Rule settings: product override, else the business setting, else 14 / 2×.
    """
    per = per if per is not None else _per_product(conn, b, REORDER_WINDOW_DAYS)
    d = REORDER_WINDOW_DAYS
    biz = reorder_settings(conn, b)
    extra = {r["product_id"]: r for r in rows(conn, f"""
        select p.id product_id, p.reorder_cover_days, p.reorder_level_multiplier, p.pack_size_milli,
               (now() at time zone '{TZ}')::date today,
               (least((select min(v.at) from sd.inventory_movements v where v.business_id = p.business_id and v.product_id = p.id),
                      (select min(o.created_at) from sd.order_items i join sd.orders o on o.id = i.order_id and o.business_id = i.business_id
                       where i.business_id = p.business_id and i.product_id = p.id and o.status = 'completed'))
                at time zone '{TZ}')::date first_day,
               coalesce(po.qty, 0)::bigint draft_po_milli, coalesce(po.n, 0)::int draft_po_count
        from sd.products p
        left join (select l.product_id, sum(l.qty_milli) qty, count(distinct l.purchase_order_id) n
                   from sd.purchase_order_lines l join sd.purchase_orders o on o.id = l.purchase_order_id and o.business_id = l.business_id
                   where l.business_id = :b and o.status = 'draft'
                     and (o.created_at at time zone '{TZ}')::date > (now() at time zone '{TZ}')::date - :d
                   group by l.product_id) po on po.product_id = p.id
        where p.business_id = :b and p.active""", b=b, d=d)}
    out = []
    for r in per:
        x = extra.get(r["product_id"])
        if x is None:  # deactivated between the two reads: not reorderable
            continue
        first = None
        hist = 0
        if x["first_day"] is not None:
            first = x["first_day"].isoformat()
            hist = max(1, min(d, (x["today"] - x["first_day"]).days + 1))
        calc = reorder_calc(
            stock_milli=r["stock_milli"], low_stock_milli=r["low_stock_milli"], sold_milli=r["sold_milli"], history_days=hist,
            unit=r["unit"], window_days=d,
            cover_days=int(x["reorder_cover_days"]) if x["reorder_cover_days"] is not None else biz["cover_days"],
            level_multiplier_tenths=(int(round(x["reorder_level_multiplier"] * 10)) if x["reorder_level_multiplier"] is not None
                                     else biz["level_multiplier_tenths"]),
            pack_size_milli=int(x["pack_size_milli"]) if x["pack_size_milli"] is not None else None,
            reserved_milli=0,   # no reservation concept in Sunday (see reorder_calc)
            incoming_milli=0,   # no confirmed purchase orders exist: drafts are never sent or received (see reorder_calc)
            draft_po_milli=int(x["draft_po_milli"]), draft_po_count=int(x["draft_po_count"]), first_record=first)
        rate, usable = calc["daily_rate_milli"], calc["usable_stock_milli"]
        out.append({**r, "daily_rate_milli": rate, "days_of_cover": (usable * 10 // rate) / 10 if rate else None,
                    "below_cover": bool(rate) and usable < rate * REORDER_HORIZON_DAYS,
                    "at_or_below_level": r["stock_milli"] <= r["low_stock_milli"],
                    "suggested_qty_milli": calc["suggested_qty_milli"], "reorder": calc})
    return out


def reorder_recommendations(conn: Connection, b: str, days: int = REORDER_WINDOW_DAYS, per: list[dict] | None = None,
                            include_low_level: bool = False) -> list[dict]:
    """Products to reorder now, from reorder_plan. Default: those below REORDER_HORIZON_DAYS of cover (the documented list).
    include_low_level=True also lists products at or below the owner's low-stock level (after the cover-based ones).
    `per`, if given, must come from `_per_product(conn, b, REORDER_WINDOW_DAYS)`; `days` is accepted for compatibility and
    ignored: every reorder figure uses REORDER_WINDOW_DAYS so the surfaces agree."""
    out = []
    for r in reorder_plan(conn, b, per):
        if not (r["below_cover"] or (include_low_level and r["at_or_below_level"])):
            continue
        out.append({"product_id": r["product_id"], "name": r["name"], "unit": r["unit"], "stock_milli": r["stock_milli"],
                    "low_stock_milli": r["low_stock_milli"], "daily_rate_milli": r["daily_rate_milli"], "days_of_cover": r["days_of_cover"],
                    "below_cover": r["below_cover"], "at_or_below_level": r["at_or_below_level"],
                    "suggested_qty_milli": r["suggested_qty_milli"], "reorder": r["reorder"],
                    "evidence": [ev("product", r["product_id"], r["name"])] + [ev("order", o, f"order {o}") for o in r["order_ids"]],
                    "rule": r["reorder"]["rule"]})
    # cover-based first (most urgent first), then products only flagged by the owner's own level
    out.sort(key=lambda x: (not x["below_cover"], x["days_of_cover"] if x["days_of_cover"] is not None else 0, x["product_id"]))
    return out


# ───────────── pricing anomalies ─────────────

def pricing_anomalies(conn: Connection, b: str, days: int = 7) -> dict:
    d = _days(days)
    th = PRICE_DEVIATION_PCT
    # sales recorded at a price away from the list price at the time (the decision's snapshot when there is one)
    sold = rows(conn, f"""select dd.id decision_id, dd.applied_order_id order_id, dd.product_id, p.name, p.unit, dd.unit_price_paise,
                                 coalesce((select (e.detail->>'list_price_paise')::int from sd.decision_events e where e.decision_id = dd.id
                                           and e.action in ('created', 'updated_by_conversation', 'edited') order by e.id desc limit 1),
                                          p.price_paise) list_price_paise,
                                 exists (select 1 from sd.decision_events e where e.decision_id = dd.id and e.action = 'edited') edited,
                                 dd.conversation_id::text conversation_id, dd.status,
                                 to_char(coalesce(dd.decided_at, dd.created_at) at time zone '{TZ}', 'YYYY-MM-DD HH24:MI') at
                          from sd.decisions dd join sd.products p on p.business_id = dd.business_id and p.id = dd.product_id
                          where dd.business_id = :b and dd.status in ('confirmed', 'pending', 'deferred', 'needs_clarification')
                            and (coalesce(dd.decided_at, dd.created_at) at time zone '{TZ}')::date > (now() at time zone '{TZ}')::date - :d
                          order by dd.id""", b=b, d=d)
    agreed = rows(conn, f"""select t.id, t.product_id, p.name, p.unit, t.agreed_price_paise, p.price_paise list_price_paise,
                                   t.conversation_id::text conversation_id, t.state,
                                   to_char(t.updated_at at time zone '{TZ}', 'YYYY-MM-DD HH24:MI') at
                            from sd.counter_transactions t join sd.products p on p.business_id = t.business_id and p.id = t.product_id
                            where t.business_id = :b and t.agreed_price_paise is not null and t.state in ('AGREED', 'COMPLETED')
                              and not exists (select 1 from sd.decisions x where x.transaction_id = t.id)
                              and (t.updated_at at time zone '{TZ}')::date > (now() at time zone '{TZ}')::date - :d
                            order by t.id""", b=b, d=d)
    anomalies = []
    discounts: dict[int, list] = {}
    for s in sold:
        lp, up = s["list_price_paise"], s["unit_price_paise"]
        dev = pct_change(up, lp)
        e = [ev("decision", s["decision_id"], f"decision {s['decision_id']} ({s['status']})"), ev("product", s["product_id"], s["name"])]
        if s["order_id"]:
            e.append(ev("order", s["order_id"], f"order {s['order_id']}"))
        if s["conversation_id"]:
            e.append(ev("conversation", s["conversation_id"], "counter conversation"))
        if up < lp:
            discounts.setdefault(s["product_id"], []).append((s["name"], e[0]))
        if dev is not None and abs(dev) >= th:
            anomalies.append({"kind": "edited_price" if s["edited"] else "negotiated_price", "product_id": s["product_id"], "name": s["name"],
                              "unit_price_paise": up, "list_price_paise": lp, "deviation_pct": dev, "status": s["status"], "at": s["at"],
                              "evidence": e, "rule": f"price differs from the list price by {th}% or more"})
    for t in agreed:
        lp, up = t["list_price_paise"], t["agreed_price_paise"]
        dev = pct_change(up, lp)
        e = [ev("counter_transaction", t["id"], f"negotiation on {t['name']}"), ev("product", t["product_id"], t["name"]),
             ev("conversation", t["conversation_id"], "counter conversation")]
        if up < lp:
            discounts.setdefault(t["product_id"], []).append((t["name"], e[0]))
        if dev is not None and abs(dev) >= th:
            anomalies.append({"kind": "agreed_price", "product_id": t["product_id"], "name": t["name"], "unit_price_paise": up,
                              "list_price_paise": lp, "deviation_pct": dev, "status": t["state"], "at": t["at"], "evidence": e,
                              "rule": f"agreed price differs from the current list price by {th}% or more"})
    repeated = [{"product_id": pid, "name": v[0][0], "times": len(v), "evidence": [ev("product", pid, v[0][0])] + [x[1] for x in v[:EVIDENCE_CAP]],
                 "rule": f"sold or agreed below list price {REPEAT_DISCOUNT_MIN}+ times in the last {d} days"}
                for pid, v in discounts.items() if len(v) >= REPEAT_DISCOUNT_MIN]
    repeated.sort(key=lambda r: (-r["times"], r["product_id"]))
    anomalies.sort(key=lambda a: (-abs(a["deviation_pct"] or 0), a["product_id"]))
    return {"anomalies": anomalies, "repeated_discounting": repeated, "threshold_pct": th,
            "rule": "unit price of counter decisions vs the list price recorded when proposed/edited; agreed negotiations vs the current list price"}


# ───────────── demand patterns ─────────────

_WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def demand_patterns(conn: Connection, b: str, days: int = 7) -> dict:
    d = _days(days)
    wd = rows(conn, f"""select extract(isodow from o.created_at at time zone '{TZ}')::int dow, count(*)::int orders,
                               sum(o.total_paise)::bigint revenue_paise, (array_agg(o.id order by o.id desc))[1:3] ids
                        from sd.orders o where o.business_id = :b and o.status = 'completed' and {_WIN}
                        group by 1 order by 1""", b=b, d=d)
    hr = rows(conn, f"""select extract(hour from o.created_at at time zone '{TZ}')::int as hour, count(*)::int orders,
                               sum(o.total_paise)::bigint revenue_paise, (array_agg(o.id order by o.id desc))[1:3] ids
                        from sd.orders o where o.business_id = :b and o.status = 'completed' and {_WIN}
                        group by 1 order by 1""", b=b, d=d)
    shape = lambda r, lab: {"orders": r["orders"], "revenue_paise": int(r["revenue_paise"]),
                            "evidence": [ev("order", i, f"order {i}") for i in (r["ids"] or [])], "label": lab}
    by_wd = [{"weekday": _WEEKDAYS[r["dow"] - 1], **shape(r, _WEEKDAYS[r["dow"] - 1])} for r in wd]
    by_hr = [{"hour": r["hour"], **shape(r, f"{r['hour']:02d}:00–{r['hour']:02d}:59")} for r in hr]
    peak_wd = max(by_wd, key=lambda r: (r["orders"], r["revenue_paise"]), default=None)
    peak_hr = max(by_hr, key=lambda r: (r["orders"], r["revenue_paise"]), default=None)
    return {"by_weekday": by_wd, "by_hour": by_hr, "peak_weekday": peak_wd["weekday"] if peak_wd else None,
            "peak_hour": peak_hr["hour"] if peak_hr else None,
            "rule": f"completed orders in the last {d} days grouped by Asia/Kolkata weekday and hour"}


# ───────────── negotiation patterns ─────────────

def _outcome(state: str, uncertainty: list[str]) -> str:
    u = " ".join(uncertainty or [])
    if state in ("AGREED", "COMPLETED"):
        return "agreed"
    if state == "CANCELLED":
        if OUT_OF_STOCK_TEXT in u:
            return "unavailable"
        if any(t in u for t in LEFT_TEXTS):
            return "walked_away"
        return "cancelled"
    if state == "REJECTED":
        return "rejected"
    return "open"


def negotiation_patterns(conn: Connection, b: str, days: int = 7) -> dict:
    d = _days(days)
    ts = rows(conn, f"""select t.id, t.product_id, p.name, p.price_paise list_price_paise, t.state, t.uncertainty, t.agreed_price_paise,
                               jsonb_array_length(t.offers) n_offers, t.conversation_id::text conversation_id
                        from sd.counter_transactions t join sd.products p on p.business_id = t.business_id and p.id = t.product_id
                        where t.business_id = :b and (t.updated_at at time zone '{TZ}')::date > (now() at time zone '{TZ}')::date - :d
                        order by t.id""", b=b, d=d)
    outcomes = {"agreed": 0, "walked_away": 0, "unavailable": 0, "cancelled": 0, "rejected": 0, "open": 0}
    per: dict[int, dict] = {}
    for t in ts:
        o = _outcome(t["state"], t["uncertainty"])
        outcomes[o] += 1
        g = per.setdefault(t["product_id"], {"product_id": t["product_id"], "name": t["name"], "negotiations": 0, "agreed": 0, "walked_away": 0,
                                             "discount_bp_sum": 0, "discounted": 0, "evidence": [ev("product", t["product_id"], t["name"])]})
        g["negotiations"] += 1
        g["agreed"] += o == "agreed"
        g["walked_away"] += o == "walked_away"
        if o == "agreed" and t["agreed_price_paise"] and t["list_price_paise"]:
            g["discount_bp_sum"] += (t["list_price_paise"] - t["agreed_price_paise"]) * 10000 // t["list_price_paise"]
            g["discounted"] += 1
        if len(g["evidence"]) < EVIDENCE_CAP:
            g["evidence"].append(ev("counter_transaction", t["id"], f"negotiation on {t['name']} ({o})"))
    by_product = []
    for g in per.values():
        bp = g.pop("discount_bp_sum")
        n = g.pop("discounted")
        g["avg_discount_pct"] = round(bp // n / 100, 1) if n else None
        g["rule"] = "average of (list − agreed) ÷ list over agreed negotiations; list = current catalogue price"
        by_product.append(g)
    by_product.sort(key=lambda g: (-g["negotiations"], g["product_id"]))
    # customers are only known when a recorded sale names one (counter sales record 'Counter customer')
    cust = rows(conn, f"""select o.customer_name, count(*)::int discounted_sales, array_agg(dd.id order by dd.id) decision_ids,
                                 array_agg(o.id order by o.id) order_ids
                          from sd.decisions dd join sd.orders o on o.id = dd.applied_order_id and o.business_id = dd.business_id
                          join sd.products p on p.business_id = dd.business_id and p.id = dd.product_id
                          where dd.business_id = :b and dd.status = 'confirmed' and dd.unit_price_paise < p.price_paise
                            and coalesce(o.customer_name, '') <> all(:generic)
                            and (dd.decided_at at time zone '{TZ}')::date > (now() at time zone '{TZ}')::date - :d
                          group by o.customer_name having count(*) >= 2 order by 2 desc, 1""", b=b, d=d, generic=list(GENERIC_CUSTOMERS))
    total = len(ts)
    return {
        "total": total, "outcomes": outcomes,
        "agreed_pct": pct_of(outcomes["agreed"], total), "walked_away_pct": pct_of(outcomes["walked_away"], total),
        "by_product": by_product,
        "by_customer": [{"customer": c["customer_name"], "discounted_sales": c["discounted_sales"],
                         "evidence": [ev("decision", x, f"decision {x}") for x in c["decision_ids"][:5]] +
                                     [ev("order", x, f"order {x}") for x in c["order_ids"][:5]],
                         "rule": "2+ confirmed counter sales below list price recorded for the same named customer"} for c in cust],
        "customers_identified": bool(cust),
        "rule": f"counter negotiations updated in the last {d} days (sd.counter_transactions)",
    }


# ───────────── operational bottlenecks ─────────────

def bottlenecks(conn: Connection, b: str) -> dict:
    open_ = rows(conn, f"""select dd.id, dd.status, p.name, dd.total_paise, floor(extract(epoch from now() - dd.created_at) / 3600)::int age_hours,
                                  (select count(*) from sd.decision_events e where e.decision_id = dd.id and e.action = 'deferred')::int deferrals
                           from sd.decisions dd join sd.products p on p.business_id = dd.business_id and p.id = dd.product_id
                           where dd.business_id = :b and dd.status in ('pending', 'deferred', 'needs_clarification')
                           order by dd.created_at, dd.id""", b=b)
    stale = rows(conn, f"""select dd.id, p.name, dd.note, to_char(dd.created_at at time zone '{TZ}', 'YYYY-MM-DD HH24:MI') at
                           from sd.decisions dd join sd.products p on p.business_id = dd.business_id and p.id = dd.product_id
                           where dd.business_id = :b and dd.status = 'stale' and dd.created_at > now() - interval '30 days'
                           order by dd.id desc limit 20""", b=b)
    item = lambda r, rule: {"decision_id": r["id"], "name": r["name"], "status": r["status"], "age_hours": r["age_hours"],
                            "deferrals": r["deferrals"], "total_paise": int(r["total_paise"]),
                            "evidence": [ev("decision", r["id"], f"decision {r['id']}: {r['name']} ({r['status']}, {r['age_hours']} h)")],
                            "rule": rule}
    return {
        "open_decisions": len(open_),
        "ageing": [item(r, f"open for {AGEING_HOURS} h or more") for r in open_ if AGEING_HOURS <= r["age_hours"] < STALE_HOURS],
        "expired": [item(r, f"open for {STALE_HOURS} h or more: can no longer be recorded") for r in open_ if r["age_hours"] >= STALE_HOURS],
        "deferred_repeatedly": [item(r, f"deferred {REPEAT_DEFER_MIN}+ times") for r in open_ if r["deferrals"] >= REPEAT_DEFER_MIN],
        "needs_clarification": [item(r, "waiting for a clarification") for r in open_ if r["status"] == "needs_clarification"],
        "stale_last_30_days": [{"decision_id": r["id"], "name": r["name"], "reason": r["note"], "at": r["at"],
                                "evidence": [ev("decision", r["id"], f"decision {r['id']} became stale: {r['note'] or ''}")],
                                "rule": "decision marked stale in the last 30 days"} for r in stale],
        "rule": "open = pending, deferred or needs_clarification; ages from decision creation",
    }


# ───────────── historical comparison + summary ─────────────

def historical_comparison(conn: Connection, b: str, days: int = 7) -> dict:
    d = _days(days)
    r = one(conn, f"""select coalesce(sum(o.total_paise) filter (where {_WIN}), 0)::bigint cur_rev,
                             count(*) filter (where {_WIN})::int cur_orders,
                             coalesce(sum(o.total_paise) filter (where {_PREV}), 0)::bigint prev_rev,
                             count(*) filter (where {_PREV})::int prev_orders
                      from sd.orders o where o.business_id = :b and o.status = 'completed'""", b=b, d=d)
    units = one(conn, f"""select coalesce(sum(i.qty_milli) filter (where {_WIN}), 0)::bigint cur, coalesce(sum(i.qty_milli) filter (where {_PREV}), 0)::bigint prev
                          from sd.order_items i join sd.orders o on o.id = i.order_id and o.business_id = i.business_id
                          where i.business_id = :b and o.status = 'completed'""", b=b, d=d)
    cr, pr = int(r["cur_rev"]), int(r["prev_rev"])
    aov = lambda rev, n: rev // n if n else None
    return {
        "current": {"revenue_paise": cr, "orders": r["cur_orders"], "avg_order_paise": aov(cr, r["cur_orders"]), "units_milli": int(units["cur"])},
        "previous": {"revenue_paise": pr, "orders": r["prev_orders"], "avg_order_paise": aov(pr, r["prev_orders"]), "units_milli": int(units["prev"])},
        "revenue_change_pct": pct_change(cr, pr), "orders_change_pct": pct_change(r["cur_orders"], r["prev_orders"]),
        "rule": f"last {d} days (incl. today) vs the {d} days before; avg order = revenue ÷ orders (integer paise)",
    }


def analytics(conn: Connection, business_id: str, days: int = 7) -> dict:
    """All sections for one business. `business_id` must come from core.member()."""
    d = _days(days)
    b = business_id
    per = _per_product(conn, b, d)
    trend = sales_trend(conn, b, d)
    perf = product_performance(conn, b, d, per)
    so = stock_outs(conn, b, d)
    reo = reorder_recommendations(conn, b, REORDER_WINDOW_DAYS, per if d == REORDER_WINDOW_DAYS else None)
    price = pricing_anomalies(conn, b, d)
    dem = demand_patterns(conn, b, d)
    neg = negotiation_patterns(conn, b, d)
    bot = bottlenecks(conn, b)
    hist = historical_comparison(conn, b, d)
    label = data_label(conn, b)
    headline = []
    ch = trend["change_pct"]
    headline.append(f"This week {rupees(trend['this_week']['revenue_paise'])} from {trend['this_week']['orders']} orders"
                    + (f" ({'+' if ch >= 0 else ''}{ch}% vs last week)." if ch is not None else " (no sales last week to compare)."))
    if perf["best_sellers"]:
        bs = perf["best_sellers"][0]
        headline.append(f"Best seller over {d} days: {bs['name']} ({rupees(bs['revenue_paise'])}).")
    if reo:
        headline.append(f"Reorder soon: {reo[0]['name']} ({reo[0]['days_of_cover']} days of stock at the current rate).")
    if so["unavailable_requests"]["total_requests"]:
        headline.append(f"{so['unavailable_requests']['total_requests']} customer request(s) for unavailable items in {d} days.")
    if bot["open_decisions"]:
        headline.append(f"{bot['open_decisions']} sale decision(s) waiting for you.")
    if price["anomalies"]:
        headline.append(f"{len(price['anomalies'])} sale(s) priced {PRICE_DEVIATION_PCT}%+ away from list price.")
    return {
        "business_id": b, "days": d, "data_label": label,
        "note": ("Figures are computed from synthetic demo data; treat patterns as illustrative." if label == "synthetic_demo"
                 else "Figures are computed from this business's recorded data."),
        "summary": {"headline": headline, "revenue_paise": hist["current"]["revenue_paise"], "orders": hist["current"]["orders"],
                    "open_decisions": bot["open_decisions"], "reorder_count": len(reo), "low_stock_count": sum(
                        1 for r in per if r["stock_milli"] <= r["low_stock_milli"])},
        "sales_trend": trend, "product_performance": perf, "stock_outs": so, "reorder": reo, "pricing": price,
        "demand_patterns": dem, "negotiation_patterns": neg, "bottlenecks": bot, "historical_comparison": hist,
    }

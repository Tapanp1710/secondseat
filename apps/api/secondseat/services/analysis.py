"""Shared quantitative helpers for the decision room and scenario simulator.

These run Monte Carlo projections with a fixed RNG seed, so the same inputs
always give the same answer (and the answer is reproducible from evidence).
"""
import re
from datetime import date, timedelta

import numpy as np
from sqlalchemy import text
from sqlalchemy.engine import Connection

from ..db import one, rows
from .ops import inventory_rows, ist, sim

SEED = 20261110


def daily_demand(conn: Connection, product_id: int, as_of: date, days: int = 56) -> np.ndarray:
    r = rows(conn, f"""
        with d as (select generate_series(cast(:a as date) - (:n - 1), cast(:a as date), interval '1 day')::date d),
             u as (select {ist('o.placed_at')} d, sum(li.qty) units from ss.order_items li join ss.orders o on o.id=li.order_id
                   where li.product_id=:p and o.status<>'cancelled' and {ist('o.placed_at')} between cast(:a as date) - (:n - 1) and :a group by 1)
        select coalesce(u.units,0) units from d left join u using(d) order by d.d""", p=product_id, a=as_of, n=days)
    return np.array([float(x["units"]) for x in r])


def supplier_delay_profile(conn: Connection, supplier_id: int, as_of: date) -> dict:
    """Empirical delay distribution of POs promised in the last 120 days (overdue open POs counted at current lateness)."""
    r = rows(conn, """
        select coalesce(greatest(received_on - promised_on, 0), greatest(cast(:a as date) - promised_on, 0)) delay
        from ss.purchase_orders where supplier_id=:s and status<>'cancelled'
          and promised_on between cast(:a as date) - 120 and :a and (received_on is not null or promised_on < :a)""",
             s=supplier_id, a=as_of)
    delays = np.array([float(x["delay"]) for x in r]) if r else np.array([0.0])
    return {"n": len(r), "delays": delays, "on_time_rate": float(np.mean(delays <= 0)) if r else None,
            "mean_delay": float(np.mean(delays)) if r else None, "p80_delay": float(np.percentile(delays, 80)) if r else None}


def project_stock(conn: Connection, product_id: int, horizon: int, extra_commit: int = 0, commit_by_day: int | None = None,
                  demand_multiplier: float = 1.0, supplier_id: int | None = None, sims: int = 2000,
                  extra_delay_days: int = 0, release_units: int = 0, supply_blocked_days: int = 0) -> dict:
    """Monte Carlo of available stock over `horizon` days.

    Demand: negative-binomial-ish via bootstrapping the last 56 days of daily units (keeps weekday mix and spikes).
    Supply: open POs arrive at promised_on + a delay drawn from the supplier's recent empirical delays.
    `extra_commit` units are consumed by `commit_by_day` (a hypothetical/proposed order).
    `release_units` are returned to available stock on day 1 (e.g. a cancelled customer order).
    `supply_blocked_days`: no purchase order can arrive before that day (supplier unavailable).
    """
    a = sim(conn)["sim_as_of"]
    item = inventory_rows(conn, product_id)[0]
    hist = daily_demand(conn, product_id, a)
    sid = supplier_id or item["supplier"]["id"]
    prof = supplier_delay_profile(conn, sid, a)
    pos = rows(conn, "select po_no, qty, promised_on from ss.purchase_orders where product_id=:p and status in ('open','in_transit')",
               p=product_id)
    rng = np.random.default_rng(SEED + product_id)
    idx = rng.integers(0, len(hist), size=(sims, horizon))
    demand = hist[idx] * demand_multiplier
    arrivals = np.zeros((sims, horizon))
    for po in pos:
        base = (po["promised_on"] - a).days
        d = rng.choice(prof["delays"], size=sims) + extra_delay_days
        # A PO that is already overdue cannot arrive in the past: earliest is tomorrow.
        day = np.maximum(np.maximum(base + d, 1), supply_blocked_days + 1).astype(int) - 1
        ok = day < horizon
        arrivals[np.arange(sims)[ok], day[ok]] += po["qty"]
    stock = np.full(sims, float(item["available"] + release_units))
    path = np.zeros((sims, horizon))
    short_days = np.zeros(sims)
    unmet = np.zeros(sims)
    commit_day = (commit_by_day or horizon) - 1
    for t in range(horizon):
        stock += arrivals[:, t]
        need = demand[:, t] + (extra_commit if (extra_commit and t == min(commit_day, horizon - 1)) else 0)
        filled = np.minimum(stock, need)
        unmet += need - filled
        short_days += (need - filled) > 0
        stock -= filled
        path[:, t] = stock
    return {
        "item": item, "as_of": a, "supplier_profile": {k: v for k, v in prof.items() if k != "delays"},
        "open_pos": [{"po_no": p["po_no"], "qty": p["qty"], "promised_on": p["promised_on"].isoformat()} for p in pos],
        "demand_per_day_mean": float(hist[-28:].mean()) if len(hist) else 0.0,
        "demand_per_day_sd": float(hist[-28:].std()) if len(hist) else 0.0,
        "p_any_shortfall": float(np.mean(unmet > 0)),
        "expected_unmet_units": float(unmet.mean()),
        "p90_unmet_units": float(np.percentile(unmet, 90)),
        "expected_short_days": float(short_days.mean()),
        "median_path": np.median(path, axis=0).round(1).tolist(),
        "p10_path": np.percentile(path, 10, axis=0).round(1).tolist(),
    }


# ───────────────────────── Proposal parsing ─────────────────────────

NUM_WORDS = {"hundred": 100, "thousand": 1000}


def find_product(conn: Connection, text_: str) -> dict | None:
    t = text_.lower()
    m = re.search(r"\bsku[-\s]?[a-z]{2,4}-[a-z]{2,4}-\d{3}\b", t)
    if m:
        p = one(conn, "select id, sku, name, supplier_id from ss.products where lower(sku)=:s", s=m.group(0).replace(" ", "-"))
        if p:
            return p
    # Any organisation's SKU format: an exact match of a hyphenated token against the catalogue.
    toks = re.findall(r"\b[a-z0-9]+(?:-[a-z0-9]+){2,}\b", t)
    if toks:
        p = one(conn, "select id, sku, name, supplier_id from ss.products where lower(sku) = any(:t) limit 1", t=toks)
        if p:
            return p
    best, best_score = None, 0.0
    catalogue = rows(conn, "select id, sku, name, supplier_id from ss.products")
    # Words in more than half of this catalogue's product names (e.g. a garment type) do not identify a product.
    freq: dict[str, int] = {}
    for p in catalogue:
        for w in set(re.findall(r"[a-z]{3,}", p["name"].lower())):
            freq[w] = freq.get(w, 0) + 1
    common = {w for w, n in freq.items() if n > 0.5 * len(catalogue)}
    words = set(re.findall(r"[a-z]{3,}", t)) - {"the", "can", "accept", "order", "units", "with", "for", "this", "that",
                                                  "within", "days", "delivery", "another", "wholesale", "should", "shirt", "shirts"} - common
    for p in catalogue:
        pw = set(re.findall(r"[a-z]{3,}", p["name"].lower()))
        if not pw:
            continue
        overlap = len(words & pw)
        score = overlap / len(pw) + (0.5 if p["name"].lower() in t else 0)
        if overlap >= 2 and score > best_score:
            best, best_score = p, score
    return best


def find_supplier(conn: Connection, text_: str) -> dict | None:
    """Match against this organisation's own supplier names: full name first, then a distinctive first word or the code."""
    t = text_.lower()
    sups = rows(conn, "select id, name, code from ss.suppliers order by id")
    for s in sups:
        if s["name"].lower() in t:
            return s
    product_words = {w for (n,) in conn.execute(text("select name from ss.products")).all() for w in re.findall(r"[a-z]{3,}", n.lower())}
    for s in sups:
        first = s["name"].split()[0].lower()
        if first in product_words:  # e.g. a colour such as "Indigo" also names products: not distinctive
            first = ""
        code = s["code"].lower()
        if (first and len(first) > 3 and re.search(rf"\b{re.escape(first)}\b", t)) or (len(code) >= 3 and re.search(rf"\b{re.escape(code)}\b", t)):
            return s
    return None


def parse_quantity(text_: str) -> int | None:
    t = text_.lower()
    # "we have 500 units" describes stock, not the quantity being proposed.
    t = re.sub(r"\bwe\s+(?:have|hold|still\s+have)\s+(?:about\s+|around\s+|roughly\s+)?\d[\d,]*\s*(?:units|pcs|pieces)\b", " ", t)
    nums = [int(x.replace(",", "")) for x in re.findall(r"\b(\d[\d,]*)\s*(?:more\s+)?(?:units|pcs|pieces)\b", t)]
    if nums:
        return nums[0]
    # Otherwise the first bare number that is not a duration, percentage, money or SKU code.
    for m in re.finditer(r"(?<![\w-])(\d[\d,]*)(?![\d,]|\s*(?:days?|weeks?|%|percent|-))", t):
        if t[max(0, m.start() - 1):m.start()] in ("₹", "$"):
            continue
        v = int(m.group(1).replace(",", ""))
        if 0 < v < 100000:
            return v
    return None


def parse_horizon(text_: str) -> int | None:
    t = text_.lower()
    m = re.search(r"(?:within|in|by|next)\s+(\d{1,3})\s*days?", t)
    if m:
        return int(m.group(1))
    m = re.search(r"(?:within|in|next)\s+(\d{1,2})\s*weeks?", t)
    if m:
        return int(m.group(1)) * 7
    if "next week" in t or "this week" in t:
        return 7
    if "fortnight" in t:
        return 14
    return None

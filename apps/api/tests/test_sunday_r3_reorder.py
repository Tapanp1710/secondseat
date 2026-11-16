"""Owner decision 3: one deterministic reorder calculation (analytics.reorder_calc) for Insights, Ask and purchase-order proposals.

  rate   = completed sales in the 14-IST-day window ÷ the days of that window the product has records for (floored)
  target = max(rate × cover days, ⌈multiplier × low-stock level⌉)                      defaults 14 days and 2×
  order  = target − usable stock − confirmed incoming, never < 0, rounded UP to the pack size (whole pieces; kg/l exact)

Part 1 is a deterministic generated grid over the pure function (hypothesis is not installed in the venv): never negative,
monotonic in demand and level, anti-monotonic in stock and incoming, target ≥ 2× level, idempotent (ordering the suggestion and
recomputing gives 0), pack rounding never below the need and less than one pack above it, units, missing history.
Part 2 drives the HTTP API and the proactive scan on both demo businesses with a product of known history and rule settings,
and checks that Insights, Ask (English and Hindi) and the purchase-order proposal give the SAME quantity, equal to a hand
computation, before and after a sale and a restock, with every input explained on each surface."""
import itertools
import uuid

import psycopg
import pytest

from test_sunday_api import ANANYA, OWNER_URL, RAVI, k, login, seeded

from secondseat.db import get_engine, set_business
from secondseat.sunday import analytics as A

TZ = "Asia/Kolkata"


# ───────────── part 1: the pure calculation ─────────────

def calc(**kw):
    base = dict(stock_milli=0, low_stock_milli=0, sold_milli=0, history_days=14, unit="kg")
    return A.reorder_calc(**{**base, **kw})


STOCKS = (0, 1, 999, 1000, 2500, 7000, 40000)
LEVELS = (0, 1, 500, 1000, 3000, 12500)
SOLDS = (0, 1, 13, 14, 1000, 7001, 28000, 140000)
HISTS = (0, 1, 3, 7, 14)
UNITS = ("kg", "l", "g", "ml", "piece", "pack")


def _grid():
    for stock, low, sold, hist, unit in itertools.product(STOCKS, LEVELS, SOLDS, HISTS, UNITS):
        yield dict(stock_milli=stock, low_stock_milli=low, sold_milli=sold, history_days=hist, unit=unit)


def test_grid_never_negative_target_at_least_twice_level_and_units():
    n = 0
    for g in _grid():
        r = calc(**g)
        n += 1
        assert r["suggested_qty_milli"] >= 0 and r["need_milli"] >= 0
        assert r["target_milli"] >= 2 * g["low_stock_milli"] and r["target_milli"] >= r["demand_milli"]
        assert r["suggested_qty_milli"] >= r["need_milli"]                       # rounding never orders less than needed
        if g["unit"] in ("piece", "pack"):
            assert r["suggested_qty_milli"] % 1000 == 0 and r["suggested_qty_milli"] - r["need_milli"] < 1000
            assert r["rounding"] == "whole_unit"
        else:
            assert r["suggested_qty_milli"] == r["need_milli"] and r["rounding"] == "exact"   # kg / l exact
        # the stock after the delivery covers the target: nothing more would be suggested (idempotent)
        again = calc(**{**g, "stock_milli": g["stock_milli"] + r["suggested_qty_milli"]})
        assert again["suggested_qty_milli"] == 0
        assert calc(**g) == r                                                     # deterministic
    assert n == len(STOCKS) * len(LEVELS) * len(SOLDS) * len(HISTS) * len(UNITS)


def test_grid_monotonic_in_demand_level_stock_and_incoming():
    for stock, low, hist, unit in itertools.product(STOCKS, LEVELS, HISTS[1:], UNITS):
        qs = [calc(stock_milli=stock, low_stock_milli=low, sold_milli=s, history_days=hist, unit=unit)["suggested_qty_milli"] for s in SOLDS]
        assert qs == sorted(qs), ("demand", stock, low, hist, unit, qs)
    for stock, sold, hist, unit in itertools.product(STOCKS, SOLDS, HISTS, UNITS):
        qs = [calc(stock_milli=stock, low_stock_milli=lv, sold_milli=sold, history_days=hist, unit=unit)["suggested_qty_milli"] for lv in LEVELS]
        assert qs == sorted(qs), ("level", stock, sold, hist, unit, qs)
    for low, sold, unit in itertools.product(LEVELS, SOLDS, UNITS):
        qs = [calc(stock_milli=s, low_stock_milli=low, sold_milli=sold, unit=unit)["suggested_qty_milli"] for s in STOCKS]
        assert qs == sorted(qs, reverse=True), ("stock", low, sold, unit, qs)
        qi = [calc(stock_milli=1000, low_stock_milli=low, sold_milli=sold, unit=unit, incoming_milli=i)["suggested_qty_milli"]
              for i in (0, 500, 1000, 5000, 100000)]
        assert qi == sorted(qi, reverse=True), ("incoming", low, sold, unit, qi)


def test_pack_rounding_grid():
    for need_stock, pack, unit in itertools.product((0, 1, 4999, 5000, 5001, 12345, 60000), (1, 250, 1000, 5000, 12000), ("kg", "piece")):
        if unit == "piece" and pack % 1000:
            with pytest.raises(ValueError):
                calc(stock_milli=0, low_stock_milli=need_stock, unit=unit, pack_size_milli=pack)
            continue
        r = calc(stock_milli=0, low_stock_milli=need_stock, sold_milli=0, unit=unit, pack_size_milli=pack)
        need = 2 * need_stock
        assert r["need_milli"] == need and r["rounding"] == "pack"
        q = r["suggested_qty_milli"]
        assert q % pack == 0 and need <= q < need + pack, (need, pack, q)
        assert f"packs of {A.qty(pack, unit)}" in r["explanation"]


def test_rule_defaults_and_configuration():
    # defaults: 14 days, 2×
    r = calc(stock_milli=3500, low_stock_milli=4000, sold_milli=28000, unit="kg")
    assert (r["daily_rate_milli"], r["demand_milli"], r["level_target_milli"], r["target_milli"], r["need_milli"]) == (2000, 28000, 8000, 28000, 24500)
    assert r["cover_days"] == 14 and r["level_multiplier"] == 2.0 and r["basis"] == "sales_full_window"
    # cover days and multiplier change the target as configured; multiplier tenths are exact and rounded up (never under)
    assert calc(stock_milli=0, low_stock_milli=0, sold_milli=28000, unit="kg", cover_days=7)["target_milli"] == 14000
    assert calc(stock_milli=0, low_stock_milli=3333, unit="kg", level_multiplier_tenths=25)["level_target_milli"] == 8333  # ⌈8332.5⌉
    assert calc(stock_milli=0, low_stock_milli=1000, unit="kg", level_multiplier_tenths=10)["target_milli"] == 1000
    # confirmed incoming is subtracted; draft purchase orders are shown but NOT subtracted
    assert calc(stock_milli=1000, low_stock_milli=5000, unit="kg", incoming_milli=4000)["suggested_qty_milli"] == 5000
    d = calc(stock_milli=1000, low_stock_milli=5000, unit="kg", draft_po_milli=9000, draft_po_count=1)
    assert d["suggested_qty_milli"] == 9000 and "not subtracted" in d["explanation"]
    # reserved stock is not usable
    assert calc(stock_milli=5000, low_stock_milli=5000, unit="kg", reserved_milli=2000)["usable_stock_milli"] == 3000
    assert calc(stock_milli=1000, low_stock_milli=0, unit="kg", reserved_milli=2000)["usable_stock_milli"] == 0
    # the legacy rate-based helper is the same calculation
    assert A.reorder_qty_milli(3500, 4000, 2000, "kg") == 24500


def test_missing_and_short_history_are_explicit_and_never_invent_demand():
    none = calc(stock_milli=1000, low_stock_milli=3000, sold_milli=0, history_days=0, unit="piece")
    assert none["basis"] == "no_sales_history" and none["daily_rate_milli"] == 0 and none["demand_milli"] == 0
    assert none["target_milli"] == 6000 and none["suggested_qty_milli"] == 5000
    assert "No sales history" in none["explanation"] and "no sale or stock record" in none["explanation"]
    zero = calc(stock_milli=1000, low_stock_milli=3000, sold_milli=0, history_days=14, unit="piece")
    assert zero["basis"] == "no_sales_history" and zero["suggested_qty_milli"] == 5000
    assert "No sales history: no completed sale in the last 14 days" in zero["explanation"]
    # 4 days of history: 6 l ÷ 4 days = 1.5 l/day, not 6 ÷ 14 (the old rule diluted a new product's demand)
    short = calc(stock_milli=1000, low_stock_milli=1000, sold_milli=6000, history_days=4, unit="l", first_record="2026-11-14")
    assert short["basis"] == "sales_short_history" and short["daily_rate_milli"] == 1500 and short["demand_milli"] == 21000
    assert "Only 4 day(s) of history (first record 2026-11-14)" in short["explanation"]
    # no lead time anywhere in the rule
    assert "no supplier lead time is used" in short["rule"] and "lead" not in short["explanation"]


def test_every_input_is_explained():
    r = calc(stock_milli=3500, low_stock_milli=4000, sold_milli=28000, unit="kg", pack_size_milli=5000)
    e = r["explanation"]
    for part in ("daily rate 2 kg/day", "28 kg sold", "14 day(s) of history", "window 14 days", "demand for 14 days = 28 kg",
                 "2 × low-stock level 4 kg = 8 kg", "target = the larger = 28 kg", "usable stock 3.5 kg", "confirmed incoming 0 kg",
                 "need 24.5 kg", "order 25 kg", "rounded up to whole packs of 5 kg"):
        assert part in e, (part, e)
    for key in ("daily_rate_milli", "window_days", "history_days", "stock_milli", "usable_stock_milli", "incoming_milli",
                "low_stock_milli", "level_target_milli", "target_milli", "rule", "rounding", "pack_size_milli", "basis"):
        assert key in r


@pytest.mark.parametrize("bad", [dict(stock_milli=-1), dict(sold_milli=-5), dict(history_days=15), dict(cover_days=0),
                                 dict(cover_days=91), dict(level_multiplier_tenths=9), dict(level_multiplier_tenths=101),
                                 dict(pack_size_milli=0), dict(unit="piece", pack_size_milli=1500), dict(incoming_milli=-1),
                                 dict(stock_milli=1.5)])
def test_impossible_inputs_are_rejected(bad):
    with pytest.raises(ValueError):
        calc(**bad)


# ───────────── part 2: every surface, both businesses ─────────────

def owner(q, *a):
    with psycopg.connect(OWNER_URL) as o:
        cur = o.execute(q, a)
        return cur.fetchall() if cur.description else None


def expect(stock, low, sold, hist, cover, mult_tenths, pack):
    """Hand computation of the documented rule (independent of the application code)."""
    rate = sold // hist if sold and hist else 0
    target = max(rate * cover, -(-low * mult_tenths // 10))
    need = max(target - stock, 0)
    return -(-need // pack) * pack


def surfaces(app, biz, user, pid, name, hindi):
    """The quantity for `pid` on Insights, Ask (English, product-specific English, Hindi) and the proactive proposal."""
    from test_sunday_h2_reorder import proactive_qty
    c = login(app, user)
    ins = c.get(f"/api/sunday/b/{biz}/insights")
    assert ins.status_code == 200, ins.text
    ins = ins.json()
    items = [r for r in ins["reorder"] + ins["low_stock"] if r["product_id"] == pid]
    assert items, "the test product is listed on the Insights page"
    q_ins = {r["suggested_qty_milli"] for r in items}
    for r in items:  # every input is explained on the page
        assert r["reorder"]["suggested_qty_milli"] == r["suggested_qty_milli"] and r["reorder"]["explanation"]
    out = {"insights": q_ins.pop() if len(q_ins) == 1 else q_ins, "insights_reorder": items[0]["reorder"]}
    for label, question in (("ask_en", "What should I reorder and why?"), ("ask_en_product", f"How much {name} should I reorder?"),
                            ("ask_hi", hindi)):
        r = c.post(f"/api/sunday/b/{biz}/ask", json={"question": question})
        assert r.status_code == 200, r.text
        a = r.json()
        assert a["intent"] == "reorder", (question, a["intent"])
        figs = {f["label"]: f["value"] for f in a["figures"]}
        out[label] = figs.get(f"suggested reorder: {name}")
        if out[label] is not None:
            assert f"How: {out['insights_reorder']['explanation']}" in a["answer"], a["answer"]
            for lab in ("target stock", "usable stock", "confirmed incoming", "history days"):
                assert f"{lab}: {name}" in figs
            assert figs[f"confirmed incoming: {name}"] == 0
    pro = proactive_qty(biz, {pid})
    out["proactive"] = pro.get(pid)
    rs = owner("select payload, rationale from sd.actions where business_id = %s and dedupe_key = %s and status = 'proposed'", biz, f"low_stock:{pid}")
    if rs:
        payload, rationale = rs[0]
        line = payload["lines"][0]
        assert line["qty_source"] == "reorder_rule" and line["reorder"]["suggested_qty_milli"] == line["qty_milli"]
        assert line["reorder"]["incoming_milli"] == 0 and line["reorder"]["explanation"] in rationale
    return out


@pytest.fixture()
def product(request):
    """A fresh product with known history and rule settings.
    kirana: kg, a full window (first record 20 days ago), 2 kg sold on each of the last 14 days, level 4 kg, stock 3.5 kg,
            product override: packs of 5 kg (business defaults 14 days, 2×).
    wovenwhale: pieces, a SHORT history (first record 4 days ago: 5 days of history), 2 pieces sold on each of those 5 days,
            level 6, stock 5, business rule 10 days and 2.5× (alert settings), product override: packs of 4 pieces."""
    biz = request.param
    tag = uuid.uuid4().hex[:8]
    unit, stock, low, days, hist_ago = (("kg", 3500, 4000, 14, 20) if biz == "kirana" else ("piece", 5000, 6000, 5, 4))
    name = f"Reotest {tag}"
    pid = owner("""insert into sd.products(business_id, sku, name, category, unit, price_paise, stock_milli, low_stock_milli)
                   values (%s, %s, %s, 'test', %s, 100, %s, %s) returning id""", biz, f"r3-{tag}", name, unit, stock, low)[0][0]
    owner("""insert into sd.inventory_movements(business_id, product_id, delta_milli, reason, ref, at)
             values (%s, %s, %s, 'seed', 'r3 opening stock', now() - make_interval(days => %s))""", biz, pid, stock, hist_ago)
    oids = []
    for d in range(days):
        oid = owner("""insert into sd.orders(business_id, channel, status, customer_name, total_paise, idempotency_key, created_at)
                       values (%s, 'storefront', 'completed', 'Demo customer', 200, %s, now() - make_interval(days => %s)) returning id""",
                    biz, f"r3-{tag}-{d}", d)[0][0]
        owner("""insert into sd.order_items(order_id, business_id, product_id, qty_milli, unit_price_paise, line_paise)
                 values (%s, %s, %s, 2000, 100, 200)""", oid, biz, pid)
        oids.append(oid)
    saved = owner("select enabled_kinds, low_stock_days_cover, sales_change_pct, decision_age_hours, price_deviation_pct, cooldown_hours, "
                  "reorder_cover_days, reorder_level_multiplier from sd.alert_settings where business_id = %s", biz)
    try:
        yield {"biz": biz, "pid": pid, "name": name, "unit": unit, "stock": stock, "low": low, "sold": 2000 * days,
               "hist": 14 if biz == "kirana" else 5}
    finally:
        owner("update sd.orders set status = 'cancelled' where business_id = %s and idempotency_key like %s", biz, f"r3-{tag}-%")
        owner("update sd.orders set status = 'cancelled' where business_id = %s and id in (select order_id from sd.order_items where product_id = %s)",
              biz, pid)
        owner("update sd.products set active = false where id = %s", pid)
        owner("update sd.actions set status = 'expired', updated_at = now() where business_id = %s and dedupe_key = %s and status = 'proposed'",
              biz, f"low_stock:{pid}")
        owner("delete from sd.alert_settings where business_id = %s", biz)
        if saved:
            owner("""insert into sd.alert_settings(business_id, enabled_kinds, low_stock_days_cover, sales_change_pct, decision_age_hours,
                     price_deviation_pct, cooldown_hours, reorder_cover_days, reorder_level_multiplier) values (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                  biz, *saved[0])


HINDI = "मुझे क्या मंगाना चाहिए और क्यों?"


@seeded
@pytest.mark.parametrize("product", ["kirana", "wovenwhale"], indirect=True)
def test_same_quantity_on_every_surface_before_and_after_a_sale_and_a_restock(app, product):
    biz, pid, name = product["biz"], product["pid"], product["name"]
    user = RAVI if biz == "kirana" else ANANYA
    c = login(app, user)
    # the rule as configured by the owner: a product pack size everywhere; wovenwhale also a business-level rule
    pack = 5000 if biz == "kirana" else 4000
    r = c.patch(f"/api/sunday/b/{biz}/products/{pid}", json={"pack_size_milli": pack})
    assert r.status_code == 200, r.text
    assert r.json()["pack_size_milli"] == pack and r.json()["reorder_rule_in_effect"]["pack_size_milli"] == pack
    cover, mult = (14, 20) if biz == "kirana" else (10, 25)
    body = {"low_stock_days_cover": 5}  # so the proactive detector also flags the product after the restock below
    if biz == "wovenwhale":
        body |= {"reorder_cover_days": 10, "reorder_level_multiplier": 2.5}
    r = c.post(f"/api/sunday/b/{biz}/alert-settings", json=body)
    assert r.status_code == 200, r.text
    assert (r.json()["reorder_cover_days"], r.json()["reorder_level_multiplier"]) == (cover, mult / 10)

    stock, sold, hist, low = product["stock"], product["sold"], product["hist"], product["low"]
    hindi = HINDI
    exp0 = expect(stock, low, sold, hist, cover, mult, pack)
    s0 = surfaces(app, biz, user, pid, name, hindi)
    assert exp0 == (25000 if biz == "kirana" else 16000)
    for key in ("insights", "ask_en_product", "proactive"):
        assert s0[key] == exp0, (key, s0, exp0)
    for key in ("ask_en", "ask_hi"):  # the general list shows at most 6 products; when ours is listed, it is the same number
        assert s0[key] in (None, exp0), (key, s0)
    rc = s0["insights_reorder"]
    assert (rc["history_days"], rc["window_days"], rc["cover_days"], rc["level_multiplier"], rc["pack_size_milli"]) == \
        (hist, 14, cover, mult / 10, pack)
    assert rc["incoming_milli"] == 0 and rc["usable_stock_milli"] == stock and rc["rounding"] == "pack"
    if biz == "wovenwhale":
        assert rc["basis"] == "sales_short_history" and "Only 5 day(s) of history" in rc["explanation"]
    else:
        assert rc["basis"] == "sales_full_window"

    # a sale through the storefront API: stock falls, the window's sales rise
    r = c.post(f"/api/sunday/b/{biz}/orders", json={"items": [{"product_id": pid, "qty_milli": 1000}], "idempotency_key": k()})
    assert r.status_code == 200, r.text
    stock, sold = stock - 1000, sold + 1000
    exp1 = expect(stock, low, sold, hist, cover, mult, pack)
    s1 = surfaces(app, biz, user, pid, name, hindi)
    for key in ("insights", "ask_en_product", "proactive"):
        assert s1[key] == exp1, (key, s1, exp1)

    # a restock through the API: the quantity drops by what arrived (rounded to packs)
    r = c.post(f"/api/sunday/b/{biz}/products/{pid}/restock", json={"qty_milli": 3000, "idempotency_key": k()})
    assert r.status_code == 200, r.text
    stock += 3000
    exp2 = expect(stock, low, sold, hist, cover, mult, pack)
    s2 = surfaces(app, biz, user, pid, name, hindi)
    for key in ("insights", "ask_en_product", "proactive"):
        assert s2[key] == exp2, (key, s2, exp2)
    assert exp2 < exp1 and exp2 % pack == 0


@seeded
def test_hindi_question_lists_the_same_quantity(app):
    """The Hindi phrasing reaches the same reorder handler and the same numbers as the English one (whole list)."""
    c = login(app, RAVI)
    ghee = next(p for p in c.get("/api/sunday/b/kirana/products").json()["items"] if p["name"] == "Ghee")
    owner("update sd.products set stock_milli = low_stock_milli where id = %s", ghee["id"])  # at its level: listed
    try:
        en = c.post("/api/sunday/b/kirana/ask", json={"question": "What should I reorder and why?"}).json()
        hi = c.post("/api/sunday/b/kirana/ask", json={"question": HINDI}).json()
    finally:
        owner("update sd.products set stock_milli = %s where id = %s", ghee["stock_milli"], ghee["id"])
    assert en["intent"] == hi["intent"] == "reorder"
    pick = lambda a: {f["label"]: f["value"] for f in a["figures"] if f["label"].startswith("suggested reorder: ")}
    assert "suggested reorder: Ghee" in pick(en) and pick(en) == pick(hi)


@seeded
def test_short_history_is_not_diluted_over_fourteen_days(app):
    """Regression: a product with 3 days of records sold 9 kg → 3 kg/day. The old rule divided by 14 (0.642 kg/day), so the
    suggested order for 14 days of cover was ~9 kg instead of ~42 kg."""
    tag = uuid.uuid4().hex[:8]
    pid = owner("""insert into sd.products(business_id, sku, name, category, unit, price_paise, stock_milli, low_stock_milli)
                   values ('kirana', %s, %s, 'test', 'kg', 100, 1000, 0) returning id""", f"r3s-{tag}", f"Shorthist {tag}")[0][0]
    owner("""insert into sd.inventory_movements(business_id, product_id, delta_milli, reason, ref, at)
             values ('kirana', %s, 1000, 'seed', 'r3 opening', now() - interval '2 days')""", pid)
    for d in range(3):
        oid = owner("""insert into sd.orders(business_id, channel, status, customer_name, total_paise, idempotency_key, created_at)
                       values ('kirana', 'storefront', 'completed', 'Demo customer', 300, %s, now() - make_interval(days => %s)) returning id""",
                    f"r3s-{tag}-{d}", d)[0][0]
        owner("""insert into sd.order_items(order_id, business_id, product_id, qty_milli, unit_price_paise, line_paise)
                 values (%s, 'kirana', %s, 3000, 100, 300)""", oid, pid)
    try:
        with get_engine().connect() as conn:
            set_business(conn, "kirana")
            row = next(r for r in A.reorder_plan(conn, "kirana") if r["product_id"] == pid)
        assert row["daily_rate_milli"] == 3000 and row["suggested_qty_milli"] == 42000 - 1000   # old rule: 642/day, 7988
        assert row["reorder"]["history_days"] == 3 and row["reorder"]["basis"] == "sales_short_history"
    finally:
        owner("update sd.orders set status = 'cancelled' where business_id = 'kirana' and idempotency_key like %s", f"r3s-{tag}-%")
        owner("update sd.products set active = false where id = %s", pid)


@seeded
def test_new_product_without_history_uses_the_level_fallback(app):
    tag = uuid.uuid4().hex[:8]
    pid = owner("""insert into sd.products(business_id, sku, name, category, unit, price_paise, stock_milli, low_stock_milli)
                   values ('wovenwhale', %s, %s, 'test', 'piece', 100, 1000, 3000) returning id""", f"r3n-{tag}", f"Newprod {tag}")[0][0]
    try:
        c = login(app, ANANYA)
        ins = c.get("/api/sunday/b/wovenwhale/insights").json()
        row = next(r for r in ins["low_stock"] if r["product_id"] == pid)
        cfg = owner("select reorder_cover_days, reorder_level_multiplier from sd.alert_settings where business_id = 'wovenwhale'")
        mult10 = int(cfg[0][1] * 10) if cfg else 20
        assert row["reorder"]["basis"] == "no_sales_history" and row["reorder"]["history_days"] == 0
        assert row["suggested_qty_milli"] == -(-max(-(-3000 * mult10 // 10) - 1000, 0) // 1000) * 1000
        assert "No sales history" in row["reorder"]["explanation"]
    finally:
        owner("update sd.products set active = false where id = %s", pid)


@seeded
def test_draft_purchase_orders_are_shown_not_subtracted(app):
    """A stored draft purchase order is not stock on the way: the quantity is unchanged, the draft is reported."""
    from conftest import scoped
    from secondseat.sunday import actions as _A
    A_ = scoped(_A)
    c = login(app, RAVI)
    ghee = next(p for p in c.get("/api/sunday/b/kirana/products").json()["items"] if p["name"] == "Ghee")
    with get_engine().connect() as conn:
        set_business(conn, "kirana")
        before = next(r for r in A.reorder_plan(conn, "kirana") if r["product_id"] == ghee["id"])
    r = c.post("/api/sunday/b/kirana/operations", json={"kind": "purchase_order_draft", "idempotency_key": k(),
                                                        "lines": [{"product_id": ghee["id"], "qty_milli": 7000}]})
    assert r.status_code == 200, r.text
    act = r.json()["action"]
    line = act["payload"]["lines"][0]
    # the owner's own quantity is kept as asked; the rule's figure and inputs are attached for comparison (computed server-side)
    assert line["qty_milli"] == 7000 and line["reorder"]["suggested_qty_milli"] == before["suggested_qty_milli"]
    assert line["qty_source"] == ("reorder_rule" if before["suggested_qty_milli"] == 7000 else "requested")
    assert line["reorder"]["incoming_milli"] == 0
    with get_engine().connect() as conn:
        A_._exec_po(conn, "kirana", {"id": act["id"], "payload": act["payload"]})
        conn.commit()
        set_business(conn, "kirana")
        after = next(r for r in A.reorder_plan(conn, "kirana") if r["product_id"] == ghee["id"])
    assert after["suggested_qty_milli"] == before["suggested_qty_milli"]
    assert after["reorder"]["draft_po_milli"] >= before["reorder"]["draft_po_milli"] + 7000
    assert "not subtracted" in after["reorder"]["explanation"]
    owner("update sd.actions set status = 'cancelled', updated_at = now() where id = %s", act["id"])


@seeded
@pytest.mark.parametrize("body,code", [
    ({"reorder_cover_days": 0}, 422), ({"reorder_cover_days": 91}, 422), ({"reorder_level_multiplier": 0.5}, 422),
    ({"reorder_level_multiplier": 2.55}, 422), ({"reorder_level_multiplier": 11}, 422), ({"pack_size_milli": 0}, 422),
    ({"pack_size_milli": -5}, 422), ({"reorder_cover_days": 7, "reorder_level_multiplier": 3.5, "pack_size_milli": 5000}, 200)])
def test_product_patch_validation(app, body, code):
    c = login(app, RAVI)
    rice = next(p for p in c.get("/api/sunday/b/kirana/products").json()["items"] if p["unit"] == "kg")
    try:
        r = c.patch(f"/api/sunday/b/kirana/products/{rice['id']}", json=body)
        assert r.status_code == code, r.text
        got = c.get(f"/api/sunday/b/kirana/products/{rice['id']}").json()
        if code == 200:
            assert (got["reorder_cover_days"], got["reorder_level_multiplier"], got["pack_size_milli"]) == (7, 3.5, 5000)
            assert got["reorder_rule_in_effect"]["source"] == "product"
            # null clears an override (back to the business rule)
            r = c.patch(f"/api/sunday/b/kirana/products/{rice['id']}", json={"reorder_cover_days": None, "reorder_level_multiplier": None,
                                                                               "pack_size_milli": None})
            assert r.status_code == 200 and r.json()["reorder_cover_days"] is None and r.json()["pack_size_milli"] is None
            assert r.json()["reorder_rule_in_effect"]["source"] == "business"
        else:
            assert got["reorder_cover_days"] is None and got["pack_size_milli"] is None
    finally:
        owner("update sd.products set reorder_cover_days = null, reorder_level_multiplier = null, pack_size_milli = null where id = %s", rice["id"])


@seeded
def test_piece_pack_must_be_whole_and_other_business_is_404(app):
    c = login(app, ANANYA)
    piece = next(p for p in c.get("/api/sunday/b/wovenwhale/products").json()["items"] if p["unit"] == "piece")
    r = c.patch(f"/api/sunday/b/wovenwhale/products/{piece['id']}", json={"pack_size_milli": 1500})
    assert r.status_code == 422, r.text
    assert owner("select pack_size_milli from sd.products where id = %s", piece["id"])[0][0] is None
    # a member of another business cannot touch it (same 404 as a missing business)
    r = login(app, RAVI).patch(f"/api/sunday/b/wovenwhale/products/{piece['id']}", json={"pack_size_milli": 12000})
    assert r.status_code == 404
    assert owner("select pack_size_milli from sd.products where id = %s", piece["id"])[0][0] is None


@seeded
@pytest.mark.parametrize("body", [{"reorder_cover_days": 0}, {"reorder_cover_days": 91}, {"reorder_level_multiplier": 2.55},
                                  {"reorder_level_multiplier": 0.9}])
def test_business_rule_validation(app, body):
    c = login(app, RAVI)
    before = c.get("/api/sunday/b/kirana/alert-settings").json()
    r = c.post("/api/sunday/b/kirana/alert-settings", json=body)
    assert r.status_code == 422, r.text
    after = c.get("/api/sunday/b/kirana/alert-settings").json()
    assert (after["reorder_cover_days"], after["reorder_level_multiplier"]) == (before["reorder_cover_days"], before["reorder_level_multiplier"])


def test_documented_worked_examples():
    """The worked examples in docs/sunday/OPERATIONS_ENGINE.md "Reorder calculation"."""
    assert calc(stock_milli=3500, low_stock_milli=4000, sold_milli=28000, unit="kg", pack_size_milli=5000)["suggested_qty_milli"] == 25000
    assert calc(stock_milli=70, low_stock_milli=1000, sold_milli=4900, unit="kg")["suggested_qty_milli"] == 4830
    assert calc(stock_milli=1000, low_stock_milli=3000, history_days=0, unit="piece")["suggested_qty_milli"] == 5000
    assert calc(stock_milli=1000, low_stock_milli=1000, sold_milli=6000, history_days=4, unit="l")["suggested_qty_milli"] == 20000
    assert calc(stock_milli=5000, low_stock_milli=6000, sold_milli=10000, history_days=5, unit="piece", cover_days=10,
                level_multiplier_tenths=25, pack_size_milli=4000)["suggested_qty_milli"] == 16000
    assert calc(stock_milli=3500, low_stock_milli=4000, sold_milli=28000, unit="kg", pack_size_milli=5000, draft_po_milli=7000,
                draft_po_count=1)["suggested_qty_milli"] == 25000
    assert calc(stock_milli=40000, low_stock_milli=4000, sold_milli=28000, unit="kg")["suggested_qty_milli"] == 0

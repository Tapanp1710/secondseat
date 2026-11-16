"""One reorder rule everywhere: the quantity on the Insights page (GET /insights), in the Ask answer ("What should I reorder and
why?") and in the proactive low-stock purchase-order proposal is the same number for the same product, for both demo
businesses, and it equals an independent SQL recomputation of the documented rule:

  daily rate = completed sales in the last 14 Asia/Kolkata calendar days (incl. today) ÷ the days of that window the product
               has records for (its first stock movement or completed sale; at most 14) (integer milli-units, floored)
  suggested  = max(rate × 14, 2 × low-stock level) − stock, never below 0; pieces and packs rounded up to whole units.

Scenarios per business: the seed's own urgent product, a fast mover (rate × 14 dominates), a slow mover (the low-stock floor
dominates), a product with zero sales at its low-stock level, a product at its low-stock level with plenty of cover, and a
product above both thresholds (nobody suggests it). Units: kg / l in Kirana, pieces in WovenWhale."""
import uuid

import psycopg
import pytest

from test_sunday_api import ANANYA, OWNER_URL, RAVI, login, seeded

from secondseat.db import get_engine
from secondseat.sunday import analytics as A
from secondseat.sunday import proactive as _P
from conftest import scoped  # noqa: E402

P = scoped(_P)  # direct engine calls are scoped to their business like a request or job

pytestmark = [seeded]
TZ = "Asia/Kolkata"
QUESTION = "What should I reorder and why?"
USERS = {"kirana": RAVI, "wovenwhale": ANANYA}
WHOLE = ("piece", "pack")


def owner(q, *a):
    with psycopg.connect(OWNER_URL) as o:
        cur = o.execute(q, a)
        return cur.fetchall() if cur.description else None


# ───────────── independent SQL (owner connection, no application code) ─────────────

def sold_14_ist(biz):
    """{product_id: (name, unit, stock, low, sold_milli in the last 14 IST calendar days incl. today, history days)} for active
    products. History days = IST days from the product's first stock movement or completed sale to today, capped at 14."""
    rs = owner(f"""select p.id, p.name, p.unit, p.stock_milli, p.low_stock_milli,
                          coalesce((select sum(i.qty_milli) from sd.order_items i join sd.orders o on o.id = i.order_id
                                    where i.business_id = p.business_id and i.product_id = p.id and o.status = 'completed'
                                      and (o.created_at at time zone '{TZ}')::date > (now() at time zone '{TZ}')::date - 14), 0)::bigint,
                          coalesce(least(14, (now() at time zone '{TZ}')::date - (least(
                              (select min(v.at) from sd.inventory_movements v where v.product_id = p.id),
                              (select min(o.created_at) from sd.order_items i join sd.orders o on o.id = i.order_id
                               where i.product_id = p.id and o.status = 'completed')) at time zone '{TZ}')::date + 1), 0)
                   from sd.products p where p.business_id = %s and p.active order by p.id""", biz)
    return {r[0]: r[1:] for r in rs}


def rate_of(t):
    """Daily rate of a sold_14_ist tuple: sold ÷ history days (0 without sales or history)."""
    return t[4] // t[5] if t[4] and t[5] else 0


def expected_qty(stock, low, rate, unit):
    q = max(max(rate * 14, 2 * low) - stock, 0)
    return -(-q // 1000) * 1000 if unit in WHOLE else q


def flagged(stock, low, rate):
    return (rate > 0 and stock < rate * 5) or stock <= low


# ───────────── the three surfaces ─────────────

def insights_qty(c, biz):
    ins = c.get(f"/api/sunday/b/{biz}/insights").json()
    out = {r["product_id"]: r["suggested_qty_milli"] for r in ins["low_stock"]}
    for r in ins["reorder"]:
        assert out.get(r["product_id"], r["suggested_qty_milli"]) == r["suggested_qty_milli"], "one page, one quantity"
        out[r["product_id"]] = r["suggested_qty_milli"]
    return ins, out


def ask_qty(c, biz):
    r = c.post(f"/api/sunday/b/{biz}/ask", json={"question": QUESTION})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["intent"] == "reorder"
    return out, {f["label"][len("suggested reorder: "):]: f["value"] for f in out["figures"] if f["label"].startswith("suggested reorder: ")}


def proactive_qty(biz, pids):
    owner("update sd.actions set updated_at = now() - interval '400 days' where business_id = %s and detector = 'low_stock'", biz)
    with get_engine().connect() as c:
        P.scan(c, biz)
        c.commit()
    out = {}
    for pid in pids:
        rs = owner("select payload from sd.actions where business_id = %s and dedupe_key = %s and status = 'proposed'", biz, f"low_stock:{pid}")
        if rs:
            lines = rs[0][0]["lines"]
            assert len(lines) == 1 and lines[0]["product_id"] == pid
            out[pid] = lines[0]["qty_milli"]
    return out


# ───────────── scenario setup ─────────────

@pytest.fixture()
def scenario(request):
    biz = request.param
    base = sold_14_ist(biz)
    flagged0 = {pid for pid, t in base.items() if flagged(t[2], t[3], rate_of(t))}
    unit = "kg" if biz == "kirana" else "piece"
    # by daily rate, excluding what the seed already flags (kept as the "seed urgent" case)
    movers = sorted([(rate_of(t), pid) for pid, t in base.items() if rate_of(t) and pid not in flagged0])
    fast = next(pid for rate, pid in reversed(movers) if base[pid][1] == unit)
    slow = next(pid for rate, pid in movers if pid != fast)
    plenty = max((pid for rate, pid in movers if pid not in (fast, slow)), key=lambda p: (base[p][2] // rate_of(base[p]), p))  # most cover
    above = next(pid for rate, pid in movers if pid not in (fast, slow, plenty))
    saved = {pid: base[pid][2:4] for pid in (fast, slow, plenty, above)}
    sku = f"h4-zero-{uuid.uuid4().hex[:8]}"
    zero = owner("""insert into sd.products(business_id, sku, name, category, unit, price_paise, stock_milli, low_stock_milli)
                    values (%s, %s, %s, 'test', %s, 1000, 1500, 1500) returning id""",
                 biz, sku, f"Zeroseller {sku[-8:]}", unit)[0][0]                          # zero sales, exactly at its level
    fast_rate = rate_of(base[fast])
    owner("update sd.products set stock_milli = %s, low_stock_milli = %s where id = %s", fast_rate, fast_rate, fast)   # 1 day
    owner("update sd.products set stock_milli = %s where id = %s", 2 * rate_of(base[slow]), slow)                     # 2 days
    owner("update sd.products set low_stock_milli = stock_milli where id = %s", plenty)                                # at level
    owner("""update sd.products set stock_milli = greatest(stock_milli, %s), low_stock_milli = least(low_stock_milli, 1000)
             where id = %s""", rate_of(base[above]) * 20 + 5000, above)                                              # above both
    owner("delete from sd.alert_settings where business_id = %s", biz)  # default alert policy: low_stock on, 3 days of cover
    try:
        yield {"biz": biz, "fast": fast, "slow": slow, "plenty": plenty, "above": above, "zero": zero, "seed": flagged0}
    finally:
        for pid, (s, low) in saved.items():
            owner("update sd.products set stock_milli = %s, low_stock_milli = %s where id = %s", s, low, pid)
        owner("delete from sd.notifications where business_id = %s and link = %s", biz, f"/products/{zero}")
        owner("update sd.actions set status = 'expired', updated_at = now() where business_id = %s and dedupe_key = %s and status = 'proposed'",
              biz, f"low_stock:{zero}")
        owner("delete from sd.products where id = %s", zero)
        with get_engine().connect() as c:  # restored stock: the scan expires the proposals it no longer supports
            P.scan(c, biz)
            c.commit()


@pytest.mark.parametrize("scenario", ["kirana", "wovenwhale"], indirect=True)
def test_insights_ask_and_proactive_suggest_the_same_quantity(app, scenario):
    biz = scenario["biz"]
    c = login(app, USERS[biz])
    data = sold_14_ist(biz)
    ins, by_ins = insights_qty(c, biz)
    ask, by_ask = ask_qty(c, biz)
    roles = ("seed", "fast", "slow", "plenty", "zero")
    pids = set(scenario["seed"]) | {scenario[k] for k in roles[1:]}
    by_pro = proactive_qty(biz, pids | {scenario["above"]})
    units_seen = set()
    for pid in sorted(pids):
        name, unit, stock, low, sold, hist = data[pid]
        rate = rate_of(data[pid])
        exp = expected_qty(stock, low, rate, unit)
        assert exp > 0, (name, stock, low, rate)
        assert by_ins.get(pid) == exp, ("insights", name, by_ins.get(pid), exp)
        assert by_ask.get(name) == exp, ("ask", name, by_ask, exp)
        # the proactive detector alerts on its own policy (at/below the level, or < low_stock_days_cover = 3 days by default),
        # the Insights/Ask lists on a 5-day horizon: a seed product with 3 to 5 days of cover is listed but not proposed.
        # Whenever it IS proposed, the quantity is the same.
        if stock <= low or stock < rate * 3:
            assert by_pro.get(pid) == exp, ("proactive", name, by_pro.get(pid), exp)
        else:
            assert by_pro.get(pid) in (None, exp), ("proactive", name, by_pro.get(pid), exp)
        if unit in WHOLE:
            assert exp % 1000 == 0
        units_seen.add(unit)
    # the product above both thresholds is suggested by nobody
    above = data[scenario["above"]][0]
    assert scenario["above"] not in by_ins and above not in by_ask and scenario["above"] not in by_pro
    # the fast mover is topped up to 14 days of cover; the slow mover and the zero seller to twice their low-stock level
    f_name, f_unit, f_stock, f_low, f_sold, _h = data[scenario["fast"]]
    assert by_ins[scenario["fast"]] == expected_qty(f_stock, 0, rate_of(data[scenario["fast"]]), f_unit)
    s_name, s_unit, s_stock, s_low, s_sold, _h = data[scenario["slow"]]
    assert rate_of(data[scenario["slow"]]) * 14 < 2 * s_low and by_ins[scenario["slow"]] == expected_qty(s_stock, s_low, 0, s_unit)
    assert by_ins[scenario["zero"]] == expected_qty(1500, 1500, 0, data[scenario["zero"]][1])
    # the cover-based list on the Insights page keeps its pinned rule; level-only products are in its low-stock list
    for r in ins["reorder"]:
        assert r["daily_rate_milli"] > 0 and r["stock_milli"] < r["daily_rate_milli"] * 5
    assert scenario["plenty"] not in {r["product_id"] for r in ins["reorder"]}
    # one stated rule on every surface
    assert ins["rules"]["reorder"] == A.reorder_rule() and "Rule:" in ask["uncertainty"]
    if biz == "wovenwhale":
        assert units_seen == {"piece"}
    else:
        assert "kg" in units_seen


@pytest.mark.parametrize("biz", ["kirana", "wovenwhale"])
def test_reorder_demand_estimate_equals_independent_sql(app, biz):
    """daily rate, days of cover and quantity of every product, from the shared rule, against owner-side SQL."""
    data = sold_14_ist(biz)
    with get_engine().connect() as conn:
        from secondseat.db import set_business
        set_business(conn, biz)
        plan = {r["product_id"]: r for r in A.reorder_plan(conn, biz)}
    assert set(plan) == set(data)
    for pid, (name, unit, stock, low, sold, hist) in data.items():
        rate = rate_of(data[pid])
        p = plan[pid]
        assert p["daily_rate_milli"] == rate, name
        assert p["days_of_cover"] == ((stock * 10 // rate) / 10 if rate else None), name
        assert p["suggested_qty_milli"] == expected_qty(stock, low, rate, unit), name
        assert p["below_cover"] == (rate > 0 and stock < rate * 5) and p["at_or_below_level"] == (stock <= low), name
    # the Insights page's and the Ask answer's daily rates are the same 14-IST-day figure
    c = login(app, USERS[biz])
    for r in c.get(f"/api/sunday/b/{biz}/insights?window_days=30").json()["reorder"]:  # another display window: same rule
        assert r["daily_rate_milli"] == rate_of(data[r["product_id"]])
    out = c.post(f"/api/sunday/b/{biz}/ask", json={"question": QUESTION}).json()
    for f in out["figures"]:
        if f["label"].startswith("days of cover: "):
            name = f["label"][len("days of cover: "):]
            pid = next(i for i, d in data.items() if d[0] == name)
            assert f["value"] == plan[pid]["days_of_cover"]


def test_reorder_quantity_rule_units():
    assert A.reorder_qty_milli(500, 2000, 535, "l") == 535 * 14 - 500            # 14 days of cover dominates, exact litres
    assert A.reorder_qty_milli(70, 1000, 35, "kg") == 2000 - 70                  # slow mover: twice the low-stock level
    assert A.reorder_qty_milli(1000, 5000, 1214, "piece") == 16000              # 16996 − 1000 = 15996 → 16 whole pieces
    assert A.reorder_qty_milli(1500, 1500, 0, "piece") == 2000                   # zero sales at level: 1.5 → 2 pieces
    assert A.reorder_qty_milli(50000, 1000, 100, "kg") == 0                      # plenty of stock: never negative
    assert A.reorder_qty_milli(0, 0, 0, "pack") == 0

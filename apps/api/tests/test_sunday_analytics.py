"""Sunday Business Intelligence Engine (GET /api/sunday/b/{biz}/analytics): figures equal an independent SQL recomputation,
every evidence id belongs to the business, data is labelled, and other businesses get the same 404 as a missing one."""
import psycopg
import pytest

from test_sunday_api import ANANYA, FOUNDER, OWNER_URL, RAVI, _enough_stock, counter, k, login, open_decisions, pid, seeded  # noqa: F401

pytestmark = [seeded]
TZ = "Asia/Kolkata"
EVIDENCE_TABLE = {"order": ("sd.orders", "id"), "product": ("sd.products", "id"), "decision": ("sd.decisions", "id"),
                  "conversation": ("sd.conversations", "id"), "counter_transaction": ("sd.counter_transactions", "id"),
                  "inventory_movement": ("sd.inventory_movements", "id"), "meeting_output": ("sd.meeting_outputs", "id"),
                  "utterance": ("sd.utterances", "id")}


def q1(sql, *a):
    with psycopg.connect(OWNER_URL) as o:
        return o.execute(sql, a).fetchone()


def walk_evidence(obj, out=None):
    out = [] if out is None else out
    if isinstance(obj, dict):
        for kk, v in obj.items():
            if kk == "evidence" and isinstance(v, list):
                out.extend(v)
            else:
                walk_evidence(v, out)
    elif isinstance(obj, list):
        for v in obj:
            walk_evidence(v, out)
    return out


def assert_evidence_owned(payload, biz):
    evs = walk_evidence(payload)
    with psycopg.connect(OWNER_URL) as o:
        for e in evs:
            assert set(e) == {"type", "id", "label"}, e
            table, col = EVIDENCE_TABLE[e["type"]]
            cast = "::uuid" if e["type"] == "conversation" else "::bigint"
            row = o.execute(f"select business_id from {table} where {col} = %s{cast}", (e["id"],)).fetchone()
            assert row is not None, f"evidence points at a missing row: {e}"
            assert row[0] == biz, f"evidence from another business: {e}"
    return evs


def week_sums(biz):
    return q1(f"""select coalesce(sum(total_paise) filter (where (created_at at time zone '{TZ}')::date > (now() at time zone '{TZ}')::date - 7), 0),
                         count(*) filter (where (created_at at time zone '{TZ}')::date > (now() at time zone '{TZ}')::date - 7),
                         coalesce(sum(total_paise) filter (where (created_at at time zone '{TZ}')::date between (now() at time zone '{TZ}')::date - 13
                                                                  and (now() at time zone '{TZ}')::date - 7), 0),
                         count(*) filter (where (created_at at time zone '{TZ}')::date between (now() at time zone '{TZ}')::date - 13
                                                and (now() at time zone '{TZ}')::date - 7)
                  from sd.orders where business_id = %s and status = 'completed'""", biz)


@pytest.mark.parametrize("biz", ["kirana", "wovenwhale"])
@pytest.mark.parametrize("days", [7, 14, 30])
def test_figures_equal_independent_sql(app, biz, days):
    c = login(app, FOUNDER)
    a = c.get(f"/api/sunday/b/{biz}/analytics?days={days}")
    assert a.status_code == 200, a.text
    a = a.json()
    assert a["days"] == days and a["data_label"] == "synthetic_demo" and a["business_id"] == biz
    tw, tn, lw, ln = week_sums(biz)
    t = a["sales_trend"]
    assert (t["this_week"]["revenue_paise"], t["this_week"]["orders"], t["last_week"]["revenue_paise"], t["last_week"]["orders"]) == (tw, tn, lw, ln)
    assert t["change_paise"] == tw - lw
    if lw:
        assert abs(t["change_pct"] - float((tw - lw) * 100 / lw)) <= 0.1
    assert len(t["daily"]) == days
    cur = q1(f"""select coalesce(sum(total_paise), 0), count(*) from sd.orders where business_id = %s and status = 'completed'
                 and (created_at at time zone '{TZ}')::date > (now() at time zone '{TZ}')::date - %s""", biz, days)
    prev = q1(f"""select coalesce(sum(total_paise), 0), count(*) from sd.orders where business_id = %s and status = 'completed'
                  and (created_at at time zone '{TZ}')::date between (now() at time zone '{TZ}')::date - (2 * %s - 1)
                  and (now() at time zone '{TZ}')::date - %s""", biz, days, days)
    h = a["historical_comparison"]
    assert (h["current"]["revenue_paise"], h["current"]["orders"]) == tuple(cur)
    assert (h["previous"]["revenue_paise"], h["previous"]["orders"]) == tuple(prev)
    assert sum(r["revenue_paise"] for r in t["daily"]) == cur[0] and sum(r["orders"] for r in t["daily"]) == cur[1]
    assert sum(r["orders"] for r in a["demand_patterns"]["by_weekday"]) == cur[1]
    assert sum(r["orders"] for r in a["demand_patterns"]["by_hour"]) == cur[1]
    lines = q1(f"""select coalesce(sum(i.line_paise), 0) from sd.order_items i join sd.orders o on o.id = i.order_id
                   where i.business_id = %s and o.status = 'completed' and (o.created_at at time zone '{TZ}')::date > (now() at time zone '{TZ}')::date - %s""",
               biz, days)[0]
    perf = a["product_performance"]
    assert perf["total_revenue_paise"] == lines
    for b in perf["best_sellers"]:
        exp = q1(f"""select coalesce(sum(i.line_paise), 0), coalesce(sum(i.qty_milli), 0) from sd.order_items i join sd.orders o on o.id = i.order_id
                     where i.business_id = %s and i.product_id = %s and o.status = 'completed'
                     and (o.created_at at time zone '{TZ}')::date > (now() at time zone '{TZ}')::date - %s""", biz, b["product_id"], days)
        assert (b["revenue_paise"], b["sold_milli"]) == tuple(exp)
    revs = [b["revenue_paise"] for b in perf["best_sellers"]]
    assert revs == sorted(revs, reverse=True)
    for s in perf["slow_moving"]:
        assert s["sold_milli"] == 0 and s["stock_milli"] > 0
    for r in a["reorder"]:  # reorder always uses the shared 14 IST-day rate (same quantity as insights, /ask, proactive), whatever `days`
        sold14 = q1(f"""select coalesce(sum(i.qty_milli), 0) from sd.order_items i join sd.orders o on o.id = i.order_id
                        where i.business_id = %s and i.product_id = %s and o.status = 'completed'
                        and (o.created_at at time zone '{TZ}')::date > (now() at time zone '{TZ}')::date - 14""", biz, r["product_id"])[0]
        # ÷ the days of the window the product has records for (first stock movement or completed sale; at most 14): a product
        # with 8 days of history is not diluted over 14 (owner decision 3, test_sunday_r3_reorder)
        hist = q1(f"""select least(14, (now() at time zone '{TZ}')::date - (least(
                          (select min(v.at) from sd.inventory_movements v where v.product_id = %s),
                          (select min(o.created_at) from sd.order_items i join sd.orders o on o.id = i.order_id
                           where i.product_id = %s and o.status = 'completed')) at time zone '{TZ}')::date + 1)""",
                  r["product_id"], r["product_id"])[0]
        assert r["daily_rate_milli"] == sold14 // hist and r["reorder"]["history_days"] == hist
        assert r["stock_milli"] < r["daily_rate_milli"] * 5 and r["suggested_qty_milli"] >= 0 and r["rule"]
    open_n = q1("select count(*) from sd.decisions where business_id = %s and status in ('pending', 'deferred', 'needs_clarification')", biz)[0]
    assert a["bottlenecks"]["open_decisions"] == open_n == a["summary"]["open_decisions"]
    for key in ("sales_trend", "product_performance", "stock_outs", "pricing", "demand_patterns", "negotiation_patterns", "bottlenecks",
                "historical_comparison"):
        assert a[key]["rule"], key
    assert_evidence_owned(a, biz)


def test_counter_activity_shows_up_as_pricing_anomaly_unavailable_demand_and_negotiation_pattern(app):
    c = login(app, RAVI)
    tom, gin = pid(c, "Tomatoes"), pid(c, "Ginger")
    cid, _ = counter(c, [("customer", "2 kg tomatoes for 60"), ("shopkeeper", "ok 60")])
    d = open_decisions(c, cid)[0]
    assert d["proposal"]["unit_price_paise"] == 3000 and tom["price_paise"] == 3500
    cid2, _ = counter(c, [("customer", "1 kg ginger for 150"), ("shopkeeper", "ginger stock nahi hai")])
    a = c.get("/api/sunday/b/kirana/analytics?days=7").json()
    an = [x for x in a["pricing"]["anomalies"] if any(e["type"] == "decision" and e["id"] == str(d["id"]) for e in x["evidence"])]
    assert an and an[0]["unit_price_paise"] == 3000 and an[0]["list_price_paise"] == 3500 and an[0]["deviation_pct"] == pytest.approx(-14.2, abs=0.1)
    un = next(g for g in a["stock_outs"]["unavailable_requests"]["by_product"] if g["product_id"] == gin["id"])
    assert un["requests"] >= 1 and any(e["type"] == "conversation" and e["id"] == cid2 for e in un["evidence"])
    neg = a["negotiation_patterns"]
    assert neg["total"] >= 2 and neg["outcomes"]["agreed"] >= 1 and neg["outcomes"]["unavailable"] >= 1
    assert neg["customers_identified"] is False or neg["by_customer"]
    exp = q1("select count(*) from sd.counter_transactions where business_id = 'kirana' and updated_at > now() - interval '8 days'")[0]
    assert neg["total"] <= exp
    assert a["bottlenecks"]["open_decisions"] >= 1
    assert_evidence_owned(a, "kirana")


def test_other_business_and_unknown_business_are_the_same_404(app):
    a = login(app, ANANYA)
    other = a.get("/api/sunday/b/kirana/analytics")
    missing = a.get("/api/sunday/b/nope/analytics")
    assert other.status_code == missing.status_code == 404 and other.content == missing.content
    r = login(app, RAVI)
    assert r.get("/api/sunday/b/wovenwhale/analytics?days=30").status_code == 404
    from fastapi.testclient import TestClient
    assert TestClient(app).get("/api/sunday/b/kirana/analytics").status_code == 401


def test_days_are_validated_and_insights_stay_backwards_compatible(app):
    c = login(app, RAVI)
    assert c.get("/api/sunday/b/kirana/analytics?days=5").status_code == 422
    assert c.get("/api/sunday/b/kirana/analytics?days=abc").status_code == 422
    ins = c.get("/api/sunday/b/kirana/insights").json()
    for key in ("window_days", "label", "demo_data", "basis", "headline", "best_sellers", "slow_movers", "low_stock", "reorder",
                "inventory_trend", "channels", "decisions", "rules"):
        assert key in ins
    assert ins["data_label"] == "synthetic_demo"


def test_analytics_do_not_write(app):
    def counts():
        return q1("""select (select count(*) from sd.orders), (select count(*) from sd.decisions), (select count(*) from sd.inventory_movements),
                            (select count(*) from sd.decision_events), (select sum(stock_milli) from sd.products)""")
    before = counts()
    c = login(app, FOUNDER)
    for biz in ("kirana", "wovenwhale"):
        assert c.get(f"/api/sunday/b/{biz}/analytics?days=30").status_code == 200
    assert counts() == before

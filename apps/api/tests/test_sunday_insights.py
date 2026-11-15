"""Business insights: every figure follows from persisted orders and the stock ledger, rules are stated, and results on demo
data are labelled illustrative."""
import psycopg

from test_sunday_api import ANANYA, FOUNDER, OWNER_URL, RAVI, _enough_stock, k, login, pid, seeded  # noqa: F401


@seeded
def test_insights_are_computed_from_persisted_sales_and_labelled(app):
    c = login(app, FOUNDER)
    ghee = pid(c, "Ghee")
    before = c.get("/api/sunday/b/kirana/insights").json()
    assert before["demo_data"] is True and before["label"].startswith("illustrative")
    assert "reorder" in before["rules"] and before["basis"]["orders"] >= 1
    sold0 = next((r["sold_milli"] for r in before["best_sellers"] + before["slow_movers"] + before["low_stock"] if r["product_id"] == ghee["id"]), None)
    # a real sale changes the figures by exactly what was sold
    r = c.post("/api/sunday/b/kirana/orders", json={"items": [{"product_id": ghee["id"], "qty_milli": 1000}], "idempotency_key": k()})
    assert r.status_code == 200, r.text
    after = c.get("/api/sunday/b/kirana/insights").json()
    assert after["basis"]["orders"] == before["basis"]["orders"] + 1
    assert after["basis"]["revenue_paise"] == before["basis"]["revenue_paise"] + ghee["price_paise"]
    row = next((x for x in after["best_sellers"] + after["low_stock"] + after["slow_movers"] if x["product_id"] == ghee["id"]), None)
    if row is not None and sold0 is not None:
        assert row["sold_milli"] == sold0 + 1000
    assert len(after["inventory_trend"]) == 7 and after["inventory_trend"][-1]["sold_milli"] >= 1000
    for rec in after["reorder"]:
        assert rec["stock_milli"] < rec["daily_rate_milli"] * 5 and rec["reason"]


@seeded
def test_slow_movers_and_reorder_follow_the_stated_rules(app):
    c = login(app, RAVI)
    ins = c.get("/api/sunday/b/kirana/insights?window_days=14").json()
    sold = {r["product_id"]: r for r in ins["best_sellers"]}
    for s in ins["slow_movers"]:
        assert s["sold_milli"] == 0 and s["stock_milli"] > 0 and s["product_id"] not in sold
    for r in ins["reorder"]:
        assert r["daily_rate_milli"] > 0 and r["suggested_qty_milli"] > 0


@seeded
def test_insights_are_business_scoped(app):
    a = login(app, ANANYA)
    ww = a.get("/api/sunday/b/wovenwhale/insights").json()
    with psycopg.connect(OWNER_URL) as o:
        kirana_names = {r[0] for r in o.execute("select name from sd.products where business_id = 'kirana'")}
    names = {r["name"] for section in ("best_sellers", "slow_movers", "low_stock") for r in ww[section]}
    assert names and not (names & kirana_names)
    assert a.get("/api/sunday/b/kirana/insights").status_code == 404

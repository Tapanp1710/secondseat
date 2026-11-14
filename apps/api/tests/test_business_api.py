"""Business endpoints over the 0008 data, on the default organisation (whose 0008 tables are empty):
every endpoint answers, empty sources give explicit nulls/empties (never invented numbers), and revenue
vocabulary is kept straight (gross vs net, cancelled orders and refunds are never revenue)."""
import os

import psycopg
import pytest

from conftest import requires_db

pytestmark = requires_db
OWNER_URL = os.environ.get("TEST_OWNER_URL", "postgresql://postgres:localdev@localhost:54330/postgres")

ROUTES = ["/api/business/overview", "/api/business/products", "/api/business/customers", "/api/business/marketing",
          "/api/business/couriers", "/api/business/support", "/api/business/incidents", "/api/business/decisions",
          "/api/memory/discussions"]


def _new_tables_empty() -> bool:
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        return all(c.execute(f"select count(*) from ss.{t}").fetchone()[0] == 0
                   for t in ("payments", "campaign_daily", "marketing_campaigns", "expenses", "incidents", "discussions"))


@pytest.mark.parametrize("path", ROUTES)
def test_business_routes_require_a_session_and_viewer_can_read(client_for, path):
    assert client_for(None).get(path).status_code == 401
    r = client_for("viewer").get(path)
    assert r.status_code == 200, r.text


def test_days_validated(client_for):
    v = client_for("viewer")
    assert v.get("/api/business/overview", params={"days": 9}).status_code == 422
    assert v.get("/api/business/products", params={"sort": "nonsense"}).status_code == 422
    assert v.get("/api/business/decisions/999999").status_code == 404


def test_empty_0008_sources_are_explicit_not_invented(client_for):
    if not _new_tables_empty():
        pytest.skip("this database records the 0008 concepts")
    v = client_for("viewer")
    o = v.get("/api/business/overview").json()
    cur = o["current"]
    assert {"payments", "campaign_daily", "expenses"} <= set(o["missing_sources"])
    for k in ("marketing_spend", "gateway_fees", "contribution_margin", "operating_expenses", "operating_profit", "cac"):
        assert cur[k] is None, k
    assert cur["refund_source"] == "returns" and o["notes"]
    m = v.get("/api/business/marketing").json()
    assert m["campaigns"] == [] and m["totals"]["campaigns"] == 0 and m["totals"]["roas"] is None
    assert "not accounting revenue" in m["attribution_note"]
    assert v.get("/api/business/incidents").json()["items"] == []
    d = v.get("/api/memory/discussions").json()
    assert d["items"] == [] and d["total"] == 0
    c = v.get("/api/business/couriers").json()
    assert all(x["avg_cost"] is None for x in c["carriers"]) and "shipment_costs" in c["missing_sources"]


def test_revenue_vocabulary_matches_source_rows(client_for):
    """gross ≥ net sales ≥ net revenue; cancelled orders are excluded; the figures equal a direct SQL recomputation."""
    v = client_for("viewer")
    o = v.get("/api/business/overview", params={"days": 30}).json()
    cur = o["current"]
    with psycopg.connect(OWNER_URL) as db:
        g, n, k, x = db.execute("""
            select coalesce(sum(gross_amount) filter (where status <> 'cancelled'),0), coalesce(sum(net_amount) filter (where status <> 'cancelled'),0),
                   count(*) filter (where status <> 'cancelled'), count(*) filter (where status = 'cancelled')
            from ss.orders where (placed_at at time zone 'Asia/Kolkata')::date between %s and %s""", (cur["start"], cur["end"])).fetchone()
    assert cur["gross_revenue"] == pytest.approx(float(g), abs=0.01)
    assert cur["net_sales"] == pytest.approx(float(n), abs=0.01)
    assert cur["orders"] == k and cur["cancelled_orders"] == x
    assert cur["gross_revenue"] >= cur["net_sales"] >= cur["net_revenue"]
    assert cur["net_revenue"] == pytest.approx(cur["net_sales"] - cur["refunds"], abs=0.02)
    assert cur["aov"] == pytest.approx(cur["net_sales"] / cur["orders"], abs=0.01)
    assert len(o["weekly"]) <= 26 and o["sources"]["revenue"]


def test_products_customers_support_shapes(client_for):
    v = client_for("viewer")
    p = v.get("/api/business/products", params={"days": 90, "sort": "margin"}).json()
    assert p["sort"] == "margin_pct" and p["items"]
    sold = [i for i in p["items"] if i["units"] > 0]
    assert all(i["gross_profit"] == pytest.approx(i["net_sales"] - i["cogs"], abs=0.02) for i in sold)
    assert {f for i in p["items"] for f in i["flags"]} <= set(p["flag_rules"])
    c = v.get("/api/business/customers").json()
    assert set(c["segments"]) == {"new", "repeat", "high_value", "discount_sensitive", "inactive", "churn_risk", "high_returns"}
    assert all("email" not in x and x["code"] for x in c["high_value_at_risk"]), "customer emails are never exposed"
    s = v.get("/api/business/support", params={"days": 60}).json()
    assert s["totals"]["tickets"] == sum(x["tickets"] for x in s["by_category"])


def test_decision_detail_and_discussion_route_order(client_for):
    v = client_for("viewer")
    d = v.get("/api/business/decisions", params={"outcome_class": "failure"}).json()
    assert all(x["outcome_class"] == "failure" for x in d["items"])
    first = v.get("/api/business/decisions").json()["items"][0]
    det = v.get(f"/api/business/decisions/{first['id']}").json()
    assert det["decision"]["owner"]["name"] and det["decision"]["id"] == first["id"]
    assert "discussions" in det and "memory" in det
    # /memory/discussions must not be swallowed by /memory/{item_id}
    assert "items" in v.get("/api/memory/discussions", params={"verification": "contradicted"}).json()


def test_business_endpoints_are_read_only(client_for):
    tables = ("orders", "payments", "campaign_daily", "expenses", "incidents", "discussions", "decisions", "support_tickets")
    with psycopg.connect(OWNER_URL) as db:
        before = [db.execute(f"select count(*) from ss.{t}").fetchone()[0] for t in tables]
    v = client_for("viewer")
    for path in ROUTES:
        v.get(path)
    with psycopg.connect(OWNER_URL) as db:
        assert [db.execute(f"select count(*) from ss.{t}").fetchone()[0] for t in tables] == before

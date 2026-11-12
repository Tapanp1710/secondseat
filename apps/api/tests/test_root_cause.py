"""Root-cause analysis must be grounded in records and reproduce the seeded event chain."""
import psycopg
import os

from conftest import requires_db

pytestmark = requires_db


def _hero_id():
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        return db.execute("select id from ss.products where sku='SKU-SHR-LIN-001'").fetchone()[0]


def test_hero_stockout_traced_to_late_supply(client_for):
    d = client_for("viewer").get(f"/api/insights/root-cause/{_hero_id()}").json()
    assert d["stockout_episodes_total"] >= 1
    longest = max(d["episodes"], key=lambda e: e["days"])
    types = [c["type"] for c in longest["causes"]]
    assert "supply_delay" in types
    late = next(c for c in longest["causes"] if c["type"] == "supply_delay")
    assert late["evidence"] and all(ev["table"] == "purchase_orders" for ev in late["evidence"])


def test_every_cause_has_evidence_or_says_unexplained(client_for):
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        pids = [r[0] for r in db.execute("select distinct product_id from ss.inventory_snapshots where available <= 0 limit 8")]
    c = client_for("viewer")
    for pid in pids:
        for e in c.get(f"/api/insights/root-cause/{pid}").json()["episodes"]:
            for cause in e["causes"]:
                assert cause["evidence"] or cause["type"] == "unexplained"


def test_unknown_product_404(client_for):
    assert client_for("viewer").get("/api/insights/root-cause/999999").status_code == 404


def test_assistant_explains_stockout(client_for):
    r = client_for("analyst").post("/api/assistant/chat", json={"message": "What caused the previous inventory problem with the Indigo Slub Linen Shirt?"}).json()
    assert any(t["tool"] == "explain_stockout_root_cause" for t in r["tool_calls"])
    assert "out of stock" in r["reply"]

"""End-to-end rehearsal of the WovenWhale bestseller-stockout scenario on the generated records (local, isolated only).

Every step reads real rows (SQL) or calls the real API (FastAPI TestClient, deterministic assistant). Steps:
 1 campaign lifts demand  2 inventory declines  3 supplier delays  4 the ledger's stockout predictions (and their
 scores)  5 assistant explains evidence + impact  6 alternatives on record  7 assistant compares options (decision
 review)  8 management records a decision (final decision on that review)  9 history advances in the isolated
 sim-clock harness (rolled back)  10 predictions are evaluated against outcomes  11 the lesson in memory
 12 the assistant uses that lesson in a later decision.
Writes are limited to application records in the LOCAL WovenWhale database (conversation, decision review, final
decision); step 9 runs inside a transaction that is always rolled back.

Usage: python scripts/rehearse_wovenwhale.py --out docs/wovenwhale_rehearsal.json
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api"))
for k, v in {"COOKIE_SECURE": "false", "LLM_PROVIDER": "none", "RATE_LIMIT_PER_MINUTE": "10000", "LOGIN_RATE_LIMIT_PER_MINUTE": "10000",
             "DATABASE_URL": "postgresql://ss_api:localdev@localhost:54330/postgres",
             "DATABASE_URL_WOVENWHALE": "postgresql://ss_api:localdev@localhost:54330/wovenwhale"}.items():
    os.environ.setdefault(k, v)
os.environ.setdefault("JWT_SECRET", "rehearsal-local-only-" + "x" * 32)
OWNER = os.environ.get("WOVENWHALE_OWNER_URL", "postgresql://postgres:localdev@localhost:54330/wovenwhale")
for u in (OWNER, os.environ["DATABASE_URL_WOVENWHALE"]):
    if (urlsplit(u.replace("+psycopg", "")).hostname or "") not in ("localhost", "127.0.0.1", "::1"):
        raise SystemExit("rehearsal runs against local databases only")
PW = os.environ.get("TEST_DEMO_PASSWORD", "LocalDemo-2026!")

import psycopg  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    from fastapi.testclient import TestClient

    from secondseat.main import app
    out: dict = {"steps": []}

    def step(n, title, ok, evidence):
        out["steps"].append({"step": n, "title": title, "ok": bool(ok), "evidence": evidence})
        print(f"{n:2d} {'OK  ' if ok else 'FAIL'} {title}")

    db = psycopg.connect(OWNER)
    q = lambda s, *p: db.execute(s, p).fetchall()  # noqa: E731
    pid, sku, pname = q("select id, sku, name from ss.products where sku = 'SH-IKT-001'")[0]
    camp = q("select id, code, name, starts_on, ends_on from ss.marketing_campaigns where code = 'IG-INF-IKAT-JUL'")[0]

    # 1. campaign lifts demand (units/day for the SKU: 4 weeks before vs campaign window)
    pre, dur = q("""select coalesce(sum(i.qty) filter (where o.placed_at::date between %s::date - 28 and %s::date - 1), 0) / 28.0,
                           coalesce(sum(i.qty) filter (where o.placed_at::date between %s and %s), 0) / greatest(1, %s::date - %s::date + 1)
                    from ss.order_items i join ss.orders o on o.id = i.order_id where i.product_id = %s and o.status <> 'cancelled'""",
                 camp[3], camp[3], camp[3], camp[4], camp[4], camp[3], pid)[0]
    attributed = q("select count(*) from ss.orders o join ss.order_items i on i.order_id = o.id where o.campaign_id = %s and i.product_id = %s",
                   camp[0], pid)[0][0]
    step(1, f"Campaign {camp[1]} ({camp[3]}..{camp[4]}) lifts demand for {sku}", float(dur) > float(pre),
         {"units_per_day_4w_before": round(float(pre), 2), "units_per_day_during": round(float(dur), 2),
          "orders_attributed_with_sku": attributed, "tables": ["marketing_campaigns", "orders", "order_items"]})
    # 2. inventory declines
    snaps = q("select snapshot_date::text, available from ss.inventory_snapshots where product_id = %s and snapshot_date between %s and '2026-08-14' "
              "and extract(dow from snapshot_date) in (1, 4) order by 1", pid, camp[3])
    first_zero = q("select min(snapshot_date)::text from ss.inventory_snapshots where product_id = %s and available = 0 and snapshot_date >= %s", pid, camp[3])[0][0]
    step(2, f"Inventory of {sku} declines to zero", first_zero is not None, {"first_stockout_day": first_zero, "available_mon_thu": snaps})
    # 3. supplier delays
    pos = q("""select po.po_no, s.name, po.ordered_on::text, po.promised_on::text, po.received_on::text, po.received_on - po.promised_on
               from ss.purchase_orders po join ss.suppliers s on s.id = po.supplier_id
               where po.product_id = %s and po.ordered_on between %s::date - 14 and '2026-08-20' order by po.ordered_on""", pid, camp[3])
    step(3, "Supplier delays replenishment", any((r[5] or 0) > 0 for r in pos),
         {"purchase_orders": [{"po": r[0], "supplier": r[1], "ordered": r[2], "promised": r[3], "received": r[4], "days_late": r[5]} for r in pos]})
    # 4. the ledger's stockout predictions around the event (issued before the outcome; scored afterwards)
    preds = q("""select p.id::text, p.issued_as_of::date::text, p.target_start::text, p.target_end::text, round(p.predicted_prob::numeric, 3),
                        p.model_version, e.actual_outcome, (e.metrics->>'brier')::float, (p.baselines->'climatology'->>'prob')
                 from ss.predictions p left join ss.prediction_evaluations e on e.prediction_id = p.id
                 where p.domain = 'stockout' and p.entity_id = %s and p.issued_as_of::date between %s::date - 14 and %s
                 order by p.issued_as_of""", str(pid), camp[3], first_zero)
    detected = [r for r in preds if r[4] is not None and float(r[4]) >= 0.5 and r[1] < first_zero]
    step(4, "The ledger flags the emerging stockout before it happens", bool(detected),
         {"predictions": [{"id": r[0], "issued": r[1], "target": f"{r[2]}..{r[3]}", "prob": float(r[4]), "model": r[5],
                           "actual_stockout": r[6], "brier": r[7]} for r in preds],
          "note": "An earlier forecast (lower probability) missed the campaign-driven spike; see the Brier scores."})

    def login(email):
        c = TestClient(app)
        r = c.post("/api/auth/login", json={"email": email, "password": PW, "org": "wovenwhale"})
        assert r.status_code == 200, r.text
        return c
    analyst, mgr = login("analyst@wovenwhale.demo.secondseat.app"), login("ops@wovenwhale.demo.secondseat.app")

    def ask(c, msg):
        j = c.post("/api/assistant/chat", json={"message": msg}).json()
        return {"question": msg, "tools": [t["tool"] for t in j["tool_calls"]], "reply": j["reply"], "evidence": j["evidence"][:12]}

    # 5. assistant explains evidence and impact
    r5 = ask(analyst, f"Why did the {pname} run out of stock?")
    step(5, "Assistant explains the stockout with evidence and impact", "explain_stockout_root_cause" in r5["tools"] and r5["evidence"], r5)
    # 6. alternatives on record
    d84 = q("select id, title, details from ss.decisions where id = 84")[0]
    d56 = q("select id, title, details->>'outcome_class', actual_outcome from ss.decisions where id = 56")[0]
    step(6, "Alternatives considered are on record", bool(d84[2].get("alternatives")),
         {"decision_56": {"title": d56[1], "outcome_class": d56[2], "actual_outcome": d56[3]},
          "decision_84": {"title": d84[1], "alternatives": d84[2].get("alternatives"), "rejected": d84[2].get("rejected_alternatives"),
                          "expected_financial_impact_inr": d84[2].get("expected_financial_impact_inr")}})
    # 7. assistant compares cost, lead time and risk
    r7 = ask(analyst, "Should we reorder the bestseller or switch suppliers?")
    step(7, "Assistant compares suppliers on cost, lead time and reliability", "get_bestseller_supply" in r7["tools"] and r7["evidence"], r7)
    # 8. management records a decision (decision review + final decision; application records, local WovenWhale DB)
    rv = mgr.post("/api/decisions/review", json={"proposal": f"Can we accept a wholesale order of 120 units of the {pname} within 10 days?"}).json()
    fin = mgr.post(f"/api/decisions/reviews/{rv['id']}/final", json={"final_decision": "modified", "note": "Accept 40 units now; the rest after the next receipt."})
    step(8, "Management records a decision against a reviewed recommendation", fin.status_code == 200,
         {"review_id": rv["id"], "verdict": rv.get("verdict"), "recommendation": rv.get("recommendation", "")[:300],
          "final_status": fin.status_code, "final": fin.json() if fin.status_code == 200 else fin.text[:200]})
    # 9. history advances in the isolated harness (rolled back)
    h = subprocess.run([sys.executable, str(ROOT / "scripts" / "simulate_business_week.py"), "--database-url", OWNER, "--days", "14"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900)
    try:
        hr = json.loads(h.stdout[h.stdout.index("{"):])
    except ValueError:
        hr = {"error": (h.stderr or h.stdout)[-800:]}
    step(9, "Business history advances to actual outcomes (isolated, rolled back)", hr.get("rolled_back_cleanly") is True,
         {k: hr.get(k) for k in ("advanced", "evaluations_written", "live_scored_by_domain", "ledger_verified", "scan_after_advance",
                                 "rolled_back_cleanly", "error")})
    # 10. the original predictions were evaluated against outcomes (historical ledger)
    ev = [p for p in out["steps"][3]["evidence"]["predictions"] if p["actual_stockout"] is not None]
    step(10, "Original predictions evaluated against what happened", bool(ev),
         {"evaluated": ev, "ledger_verify": analyst.get("/api/predictions/verify").json()})
    # 11. the lesson is in organisational memory
    mem = q("select id, kind, title, outcome from ss.memory_items where source_table = 'decisions' and source_id in ('56', '84')")
    step(11, "The lesson is recorded in organisational memory", bool(mem) and bool(d84[2].get("lessons_learned")),
         {"memory_items": [{"id": m[0], "kind": m[1], "title": m[2], "outcome": m[3]} for m in mem], "lessons_learned_84": d84[2].get("lessons_learned")})
    # 12. the assistant uses the lesson in a later decision
    r12 = ask(analyst, f"What did we learn from the {pname} stockout and supplier switch?")
    uses = any(str(e.get("id")) in ("56", "84") and e.get("table") == "decisions" for e in r12["evidence"]) or "Sutradhar" in r12["reply"]
    step(12, "Assistant brings the recorded lesson into a later question", uses, r12)
    out["passed"] = sum(s["ok"] for s in out["steps"])
    out["total"] = len(out["steps"])
    print(f"{out['passed']}/{out['total']} steps OK")
    if a.out:
        Path(a.out).write_text(json.dumps(out, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    return 0 if out["passed"] == out["total"] else 1


if __name__ == "__main__":
    sys.exit(main())

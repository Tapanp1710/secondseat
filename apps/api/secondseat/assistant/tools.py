"""Approved tools the assistant may call.

This is the ONLY surface through which the LLM touches data: each tool has a
validated argument schema, a minimum role, and returns compact JSON with
evidence. There is no SQL tool and no write tool except decision reviews
(manager+) and hypothetical scenarios (isolated table).
"""
import time
from typing import Any, Callable, Literal

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.engine import Connection

from ..auth import ROLE_RANK
from ..db import rows
from ..services import alerts, decision_room, memory, ops, root_cause, scenarios
from ..services.analysis import find_product, find_supplier


class MetricsArgs(BaseModel):
    days: int = Field(30, ge=7, le=180, description="Look-back window in days")


class MemoryArgs(BaseModel):
    query: str = Field(..., min_length=2, max_length=200, description="Keywords, e.g. a supplier, product, promotion or topic")
    kind: Literal["decision", "meeting", "commitment", "event", "escalation", "recommendation", "supplier_commitment", "objective", "note"] | None = None
    limit: int = Field(6, ge=1, le=15)


class InventoryArgs(BaseModel):
    product: str | None = Field(None, max_length=200, description="Product name or SKU; omit for the at-risk list")
    status: Literal["stockout", "at_risk", "excess", "healthy"] | None = None


class SupplierArgs(BaseModel):
    supplier: str | None = Field(None, max_length=120, description="Supplier name; omit to rank all suppliers")


class ForecastArgs(BaseModel):
    domain: Literal["demand", "stockout", "supplier_delay", "revenue"] | None = None
    product_or_supplier: str | None = Field(None, max_length=200)
    limit: int = Field(5, ge=1, le=20)


class CommitmentArgs(BaseModel):
    status: Literal["open", "done", "missed"] | None = "open"


class RisksArgs(BaseModel):
    pass


class RootCauseArgs(BaseModel):
    product: str = Field(..., min_length=2, max_length=200, description="Product name or SKU whose stockouts to explain")


class ReviewArgs(BaseModel):
    proposal: str = Field(..., min_length=5, max_length=1000, description="The management proposal to assess, in plain words")


class ScenarioArgs(BaseModel):
    kind: Literal["order_quantity", "promotion", "supplier_change", "reorder_point", "delivery_commitment", "demand_supply_shock",
                  "price_change", "order_cancellation", "supplier_outage"]
    inputs: dict[str, Any]


class AlertsArgs(BaseModel):
    min_severity: Literal["low", "medium", "high"] = "medium"
    domain: Literal["inventory", "supplier", "financial", "fulfilment", "demand", "commitments", "support", "forecast"] | None = None


class RecallArgs(BaseModel):
    query: str = Field(..., min_length=2, max_length=200, description="What the decision was about, e.g. 'supplier switch', 'Kaveri', 'Diwali promotion'")
    limit: int = Field(4, ge=1, le=8)


class ShockArgs(BaseModel):
    product: str = Field(..., min_length=2, max_length=200, description="Product name or SKU")
    demand_change_pct: float = Field(0, ge=-90, le=300, description="e.g. 20 for +20% demand")
    supplier_extra_delay_days: int = Field(0, ge=0, le=60, description="Extra days of supplier lateness on open POs")
    days: int = Field(30, ge=7, le=90)


def _alerts(conn, user, a: AlertsArgs):
    alerts.ensure_scanned(conn)
    res = alerts.list_alerts(conn, "active", a.min_severity, a.domain)
    items = res["items"][:12]
    return {"as_of": res["as_of"], "count": len(res["items"]),
            "alerts": [{k: x[k] for k in ("id", "severity", "domain", "title", "description", "basis", "status",
                                         "recommended_response", "needs_escalation")} for x in items],
            "evidence": [{"table": "alerts", "id": x["id"], "label": x["title"]} for x in items]}


def _recall(conn, user, a: RecallArgs):
    """Past management decisions with their recorded rationale, alternatives and outcomes."""
    hits = memory.search_memory(conn, q=a.query, kind="decision", limit=a.limit, role=user["role"])["items"]
    if not hits:
        words = [w for w in a.query.split() if len(w) > 3]
        if words:
            hits = memory.search_memory(conn, q=" or ".join(words[:6]), kind="decision", limit=a.limit, role=user["role"])["items"]
    ids = [int(h["source_id"]) for h in hits if h["source_table"] == "decisions"]
    found = rows(conn, """select d.id, d.decided_at, d.title, d.department, d.rationale, d.alternatives, d.expected_outcome,
                                 d.actual_outcome, d.outcome_status, d.source_ref, e.name owner, m.title meeting
                          from ss.decisions d join ss.employees e on e.id = d.owner_id left join ss.meetings m on m.id = d.meeting_id
                          where d.id = any(:ids)""", ids=ids) if ids else []
    order = {i: k for k, i in enumerate(ids)}
    found.sort(key=lambda r: order[r["id"]])
    return {"found": bool(found), "decisions": [{
                "id": r["id"], "date": r["decided_at"].date().isoformat(), "title": r["title"], "owner": r["owner"],
                "department": r["department"], "meeting": r["meeting"], "rationale": r["rationale"],
                "alternatives_considered": r["alternatives"], "expected_outcome": r["expected_outcome"],
                "actual_outcome": r["actual_outcome"], "outcome_status": r["outcome_status"], "source_ref": r["source_ref"]}
                for r in found],
            "evidence": [{"table": "decisions", "id": r["id"], "label": r["title"]} for r in found]}


def _shock(conn, user, a: ShockArgs):
    p = find_product(conn, a.product)
    if not p:
        hits = [i for i in ops.inventory_rows(conn) if a.product.lower() in i["name"].lower() or a.product.lower() in i["sku"].lower()]
        if not hits:
            return {"found": False, "message": f"No product matching '{a.product}'."}
        p = {"id": hits[0]["product_id"]}
    res = scenarios.run(conn, user, "demand_supply_shock", {"product_id": p["id"], "demand_change_pct": a.demand_change_pct,
                                                            "supplier_extra_delay_days": a.supplier_extra_delay_days, "days": a.days})
    return {"hypothetical": True, "scenario_id": res["id"], **{k: res["results"][k] for k in ("summary", "metrics", "risks", "assumptions")},
            "evidence": [{"table": "scenario_runs", "id": res["id"], "label": "Hypothetical scenario (not recorded as fact)"}]}


def _metrics(conn, user, a: MetricsArgs):
    s = ops.sales(conn, a.days)
    f = ops.fulfilment(conn, a.days)
    return {"as_of": s["as_of"], "window_days": a.days, "totals": s["totals"], "by_category": s["by_category"][:6],
            "top_products": [{k: p[k] for k in ("sku", "name", "units", "revenue")} for p in s["top_products"][:5]],
            "fulfilment": {k: f[k] for k in ("late_rate", "delivery_success_rate", "avg_fulfilment_days", "awaiting_shipment", "backordered", "refunds_total_inr")},
            "evidence": [{"table": "orders", "label": f"Orders in the last {a.days} days to {s['as_of']}"},
                         {"table": "shipments", "label": f"Shipments for orders in the last {a.days} days"}]}


def _memory(conn, user, a: MemoryArgs):
    res = memory.search_memory(conn, q=a.query, kind=a.kind, limit=a.limit, role=user["role"])
    return {"total_matches": res["total"], "items": [
        {"id": m["id"], "kind": m["kind"], "date": m["occurred_at"][:10], "title": m["title"], "description": m["description"][:600],
         "outcome": m["outcome"], "source": f"{m['source_table']}#{m['source_id']}",
         "epistemic_status": m.get("epistemic_status"), "author": m.get("author")} for m in res["items"]],
        "evidence": [{"table": m["source_table"], "id": m["source_id"], "label": m["title"]} for m in res["items"]]}


def _inventory(conn, user, a: InventoryArgs):
    if a.product:
        p = find_product(conn, a.product)
        if not p:
            hits = [i for i in ops.inventory_rows(conn) if a.product.lower() in i["name"].lower() or a.product.lower() in i["sku"].lower()]
            if not hits:
                return {"found": False, "message": f"No product matching '{a.product}'."}
            p = {"id": hits[0]["product_id"]}
        d = ops.product_detail(conn, p["id"])
        return {"found": True, "product": d["product"], "open_pos": d["open_pos"], "evidence": d["evidence"]}
    inv = ops.inventory(conn, None, None, a.status)
    items = inv["items"] if a.status else [i for i in inv["items"] if i["status"] in ("stockout", "at_risk")]
    return {"summary": inv["summary"], "items": [{k: i[k] for k in ("sku", "name", "available", "avg_daily_demand_28d", "days_of_cover", "status", "next_receipt")}
                                                 for i in items[:10]],
            "evidence": [{"table": "inventory_snapshots", "label": f"Latest snapshot {inv['as_of']}"}]}


def _supplier(conn, user, a: SupplierArgs):
    if a.supplier:
        s = find_supplier(conn, a.supplier)
        if not s:
            return {"found": False, "message": f"No supplier matching '{a.supplier}'."}
        d = ops.supplier_detail(conn, s["id"])
        return {"found": True, "supplier": d["supplier"], "monthly": d["monthly"],
                "late_purchase_orders": [p for p in d["purchase_orders"] if (p["delay_days"] or 0) > 0][:8],
                "related_memory": [{"id": m["id"], "date": m["occurred_at"][:10], "title": m["title"], "outcome": m["outcome"]} for m in d["memory"][:6]],
                "evidence": d["evidence"]}
    return {"suppliers": ops.suppliers(conn), "evidence": [{"table": "purchase_orders", "label": "POs due in the last 90 days"}]}


def _forecasts(conn, user, a: ForecastArgs):
    from ..forecasting import summary as fsum
    cond, params = ["true"], {"l": a.limit}
    if a.domain:
        cond.append("p.domain = :d"); params["d"] = a.domain
    if a.product_or_supplier:
        p = find_product(conn, a.product_or_supplier)
        if p:
            cond.append("p.entity_type='product' and p.entity_id = :e"); params["e"] = str(p["id"])
        else:
            s = find_supplier(conn, a.product_or_supplier)
            if s:
                cond.append("p.entity_type='purchase_order' and p.entity_id in (select cast(id as text) from ss.purchase_orders where supplier_id = :s)")
                params["s"] = s["id"]
    preds = rows(conn, f"""select p.id, p.domain, p.entity_type, p.entity_id, p.issued_as_of, p.target_start, p.target_end, p.model_version,
                                  p.predicted_value, p.predicted_prob, p.interval_low, p.interval_high, p.evaluation_status,
                                  p.actual_value, p.actual_outcome, p.metrics
                           from ss.prediction_status p where {' and '.join(cond)} order by p.issued_as_of desc, p.seq desc limit :l""", **params)
    summ = fsum.domain_summary(conn)
    return {"recent_predictions": [{**{k: (str(v) if k == "id" else v) for k, v in r.items() if k != "metrics"},
                                    "issued_as_of": r["issued_as_of"].isoformat(), "target_start": r["target_start"].isoformat(),
                                    "target_end": r["target_end"].isoformat(),
                                    "score": (r["metrics"] or {}).get("brier") if r["metrics"] else None,
                                    "abs_error": (r["metrics"] or {}).get("abs_error") if r["metrics"] else None}
                                   for r in preds],
            "track_record": [{k: d.get(k) for k in ("domain", "predictions", "evaluated", "awaiting_outcome", "model", "baselines", "evaluation_period")}
                             for d in summ.get("domains", []) if not a.domain or d["domain"] == a.domain],
            "disclaimer": summ.get("disclaimer"),
            "evidence": [{"table": "predictions", "id": str(r["id"]), "label": f"{r['domain']} prediction for {r['entity_type']} {r['entity_id']}"} for r in preds]}


def _commitments(conn, user, a: CommitmentArgs):
    items = memory.commitments(conn, a.status)
    return {"count": len(items), "items": [{k: c[k] for k in ("id", "description", "owner", "due_on", "status", "overdue_days", "department")} for c in items[:15]],
            "evidence": [{"table": "commitments", "id": c["id"], "label": c["description"][:80]} for c in items[:15]]}


def _risks(conn, user, a: RisksArgs):
    r = ops.risks(conn)
    return {"risks": [{k: x[k] for k in ("severity", "title", "detail", "entity")} for x in r[:10]],
            "evidence": [e for x in r[:10] for e in x["evidence"]][:20]}


def _root_cause(conn, user, a: RootCauseArgs):
    p = find_product(conn, a.product)
    if not p:
        hits = [i for i in ops.inventory_rows(conn) if a.product.lower() in i["name"].lower() or a.product.lower() in i["sku"].lower()]
        if not hits:
            return {"found": False, "message": f"No product matching '{a.product}'."}
        p = {"id": hits[0]["product_id"]}
    d = root_cause.analyse_product(conn, p["id"])
    return {"found": True, "product": d["product"], "stockout_episodes_total": d["stockout_episodes_total"],
            "stockout_days_total": d["stockout_days_total"],
            "episodes": [{"start": e["start"], "end": e["end"], "days": e["days"],
                          "causes": [{"title": c["title"], "detail": c["detail"]} for c in e["causes"]],
                          "consequences": [{"title": c["title"], "detail": c["detail"]} for c in e["consequences"]],
                          "memory": [{"date": m["occurred_at"][:10], "title": m["title"], "outcome": m["outcome"]} for m in e["memory"][:4]]}
                         for e in d["episodes"]],
            "method": d["method"],
            "evidence": [ev for e in d["episodes"] for c in e["causes"] + e["consequences"] for ev in c["evidence"]][:20]}


def _review(conn, user, a: ReviewArgs):
    res = decision_room.create_review(conn, user, a.proposal)
    return {"review_id": res["id"], "verdict": res["verdict"], "recommendation": res["recommendation"], "risks": res["risks"],
            "alternatives": res["alternatives"], "facts": [{"label": f["label"], "value": f["value"]} for f in res["facts"]],
            "missing_information": res["missing_information"], "uncertainty": res["uncertainty"],
            "assumptions": res["assumptions"], "challenges": [{k: c[k] for k in ("claim", "verdict", "detail")} for c in res["challenges"]],
            "options": res["options"],
            "evidence": [f["evidence"] for f in res["facts"]]}


def _scenario(conn, user, a: ScenarioArgs):
    res = scenarios.run(conn, user, a.kind, a.inputs)
    return {"hypothetical": True, "scenario_id": res["id"], **{k: res["results"][k] for k in ("summary", "metrics", "risks", "assumptions")},
            "evidence": [{"table": "scenario_runs", "id": res["id"], "label": "Hypothetical scenario (not recorded as fact)"}]}


class MyWorkArgs(BaseModel):
    section: Literal["weekly", "handover", "blockers", "commitments", "tasks", "deadlines", "journal", "client_requests", "responsibilities",
                     "overdue_tasks", "project_decisions", "changes", "focus", "meeting_commitments"] = "weekly"


class ColleagueWorkArgs(BaseModel):
    person: str = Field(..., min_length=2, max_length=120, description="The colleague's name")


def _my_work(conn, user, a: MyWorkArgs):
    """The signed-in employee's own work, from records only, filtered by the permission engine."""
    from ..permissions import authorize, principal_for
    from ..services import workspace as W
    p = principal_for(conn, user)
    if not authorize(conn, p, "read_work", {"type": "employee", "id": p.employee_id}).allowed:
        return {"found": False, "message": "Your account is not linked to an employee record, so I have no personal work history for you."}
    eid = p.employee_id
    if a.section == "weekly":
        r = W.weekly_summary(conn, p, eid)
    elif a.section == "handover":
        r = W.handover(conn, p, eid)
    elif a.section == "blockers":
        r = {"items": W.blockers(conn, eid)}
    elif a.section == "commitments":
        r = {"items": W.commitments(conn, eid, "open")}
    elif a.section == "tasks":
        r = {"items": W.tasks(conn, eid, W.OPEN_TASK)}
    elif a.section == "deadlines":
        r = {"items": W.deadlines(conn, eid)}
    elif a.section == "client_requests":
        r = {"items": W.client_requests(conn, p, eid)}
    elif a.section == "responsibilities":
        r = W.responsibilities(conn, p, eid)
    elif a.section == "overdue_tasks":
        r = W.overdue_tasks(conn, eid)
    elif a.section == "project_decisions":
        r = W.project_decisions(conn, p, eid)
    elif a.section == "changes":
        r = W.changes_since_last_meeting(conn, p, eid)
    elif a.section == "focus":
        r = W.focus(conn, p, eid)
    elif a.section == "meeting_commitments":
        from ..services import meetings as M
        ft = M.follow_through(conn, p)
        r = {"as_of": ft["as_of"], "title": "Commitments you made in meetings",
             "lines": [W._line(f"{c['description'][:160]} - due {c['due_on']}" + (f", {c['overdue_days']} days overdue" if c["overdue_days"] else "")
                               + f" (from {c['meeting_title']})", "record", c["due_on"], c["evidence"]) for c in ft["commitments"]]
                      + [W._line(f"{c['status'].capitalize()}: {c['description'][:160]} (from {c['meeting_title']})", "record", c["due_on"], c["evidence"])
                         for c in ft["closed"]]
                      + [W._line(f"Captured in your meeting, awaiting your confirmation: {c['text'][:140]}", "unverified", c["due_on"], c["evidence"])
                         for c in ft["pending_captures"] if c["kind"] == "commitment"],
             "note": "Only commitments confirmed by the meeting organiser are records; proposed captures are unverified until confirmed."}
    else:
        r = {"items": W.journal(conn, p, eid, limit=20)}
    ev = []
    def walk(x):
        if isinstance(x, dict):
            for e in x.get("evidence") or []:
                if isinstance(e, dict) and e not in ev:
                    ev.append(e)
            for v in x.values():
                if isinstance(v, (list, dict)):
                    walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(r)
    return {"found": True, "section": a.section, "employee_id": eid, "result": r, "evidence": ev[:25]}


def _colleague_work(conn, user, a: ColleagueWorkArgs):
    """Another employee's weekly work — only if the permission engine allows (self, manager-of, executive). A denial
    reveals nothing about the person's work."""
    from ..permissions import authorize, principal_for
    from ..services import workspace as W
    p = principal_for(conn, user)
    hit = rows(conn, "select id, name from ss.employees where lower(name) = lower(:n) or lower(name) like lower(:l) order by id limit 2",
               n=a.person.strip(), l=f"%{a.person.strip()}%")
    if len(hit) != 1:
        return {"found": False, "message": "I couldn't identify exactly one colleague with that name."}
    d = authorize(conn, p, "read_work", {"type": "employee", "id": hit[0]["id"]})
    if not d.allowed:
        return {"found": False, "denied": True, "message": f"You don't have access to {hit[0]['name']}'s work records."}
    r = W.weekly_summary(conn, p, hit[0]["id"])
    return {"found": True, "person": hit[0]["name"], "scope": d.scope, "result": r,
            "evidence": [e for sec in r["sections"].values() for it in sec for e in it["evidence"]][:25]}


def _team_status(conn, user, a: "NoTeamArgs"):
    """Evidence-backed status of the signed-in manager's team (reporting line). Refuses without a team."""
    from ..permissions import authorize, principal_for
    from ..services import team as TM
    p = principal_for(conn, user)
    if not authorize(conn, p, "read", {"type": "team"}).allowed:
        return {"found": False, "message": "Nobody reports to you, so there is no team status to show. Ask about your own work instead."}
    s, r = TM.summary(conn, p), TM.risks(conn, p)
    return {"found": True, "summary": s, "risks": r["items"][:6],
            "evidence": [e for ln in s["lines"] for e in ln["evidence"]][:25]}


class NoTeamArgs(BaseModel):
    pass


class Tool(BaseModel):
    model_config = {"arbitrary_types_allowed": True}
    name: str
    description: str
    args: type[BaseModel]
    fn: Callable
    min_role: str = "analyst"


TOOLS: dict[str, Tool] = {t.name: t for t in [
    Tool(name="get_my_work", description="The signed-in employee's own work: weekly update, handover, blockers, commitments, tasks, deadlines, journal or client requests on their projects (records only, permission-filtered).", args=MyWorkArgs, fn=_my_work, min_role="viewer"),
    Tool(name="get_team_status", description="The signed-in manager's team: project health, delivery risks, bottlenecks and workload, each with evidence (reporting line only).", args=NoTeamArgs, fn=_team_status, min_role="viewer"),
    Tool(name="get_colleague_work", description="A colleague's weekly work summary, only if the signed-in user may see it (themselves, someone in their reporting line, or an executive). Private entries are never included.", args=ColleagueWorkArgs, fn=_colleague_work, min_role="viewer"),
    Tool(name="get_business_metrics", description="Revenue, orders, AOV, gross margin, returns-adjusted revenue, growth, category mix and fulfilment KPIs for the last N days.", args=MetricsArgs, fn=_metrics),
    Tool(name="search_memory", description="Search organisational memory (decisions with rationale and outcomes, meetings, commitments, operational events, escalations).", args=MemoryArgs, fn=_memory),
    Tool(name="get_inventory", description="Stock for one product (available, reserved, inbound, 28-day demand, days of cover, open POs) or the list of at-risk SKUs.", args=InventoryArgs, fn=_inventory),
    Tool(name="get_supplier_status", description="Supplier reliability: on-time rate, delays, lead times, open/overdue POs, monthly trend and related memory; or a ranking of all suppliers.", args=SupplierArgs, fn=_supplier),
    Tool(name="get_forecasts", description="Recorded predictions from the immutable ledger and their independently evaluated track record vs baselines.", args=ForecastArgs, fn=_forecasts),
    Tool(name="get_commitments", description="Commitments made by employees/suppliers and whether they are open, done or missed (with overdue days).", args=CommitmentArgs, fn=_commitments),
    Tool(name="get_risks", description="Current operational and financial risks: stockout exposure, supplier reliability, margin pressure, refunds, excess stock, backorders.", args=RisksArgs, fn=_risks),
    Tool(name="explain_stockout_root_cause", description="Explain why a product ran out of stock: late purchase orders, demand surges and promotions before each stockout episode, plus the consequences (backorders, late deliveries, tickets) and what was recorded in memory.", args=RootCauseArgs, fn=_root_cause),
    Tool(name="create_decision_review", description="Assess a management proposal (e.g. accepting an order) against stock, demand, supply and memory, and record the review. Manager role required.", args=ReviewArgs, fn=_review, min_role="manager"),
    Tool(name="run_hypothetical_scenario", description="Run a HYPOTHETICAL what-if (order_quantity{product_id,quantity,ship_within_days}, promotion{category,discount_pct,days}, supplier_change{product_id,new_supplier_id}, reorder_point{product_id,reorder_point,reorder_qty}, delivery_commitment{days,orders_per_day}, demand_supply_shock{product_id,demand_change_pct,supplier_extra_delay_days,days}, price_change{product_id|category,price_change_pct,days}, order_cancellation{product_id,quantity,days}, supplier_outage{supplier_id,outage_days}). Never recorded as fact.", args=ScenarioArgs, fn=_scenario),
    Tool(name="simulate_demand_supply_shock", description="HYPOTHETICAL: what happens to one product's stock if demand changes by X% and/or its supplier delivers Y days later. Takes a product name. Never recorded as fact.", args=ShockArgs, fn=_shock),
    Tool(name="get_alerts", description="Active early-warning alerts (deduplicated): inventory, supplier, demand anomalies, support surges, overdue commitments and high-probability forecasts, each with evidence and a recommended response.", args=AlertsArgs, fn=_alerts),
    Tool(name="recall_decisions", description="Retrieve past management decisions from the record: rationale, alternatives considered, expected vs actual outcome. Use for 'why did we…' questions about earlier choices.", args=RecallArgs, fn=_recall),
]}


def openai_tool_specs(role: str) -> list[dict]:
    return [{"type": "function", "function": {"name": t.name, "description": t.description, "parameters": t.args.model_json_schema()}}
            for t in TOOLS.values() if ROLE_RANK[role] >= ROLE_RANK[t.min_role]]


def execute(conn: Connection, user: dict, name: str, raw_args: dict) -> tuple[dict, dict]:
    """Validate + authorise + run one tool. Returns (result, trace)."""
    t0 = time.perf_counter()
    tool = TOOLS.get(name)
    if not tool:
        result = {"error": f"unknown tool {name}"}
    elif ROLE_RANK[user["role"]] < ROLE_RANK[tool.min_role]:
        result = {"error": f"{name} requires the {tool.min_role} role; the current user is {user['role']}."}
    else:
        try:
            args = tool.args.model_validate(raw_args or {})
            result = tool.fn(conn, user, args)
        except ValidationError as e:
            result = {"error": "invalid arguments", "details": e.errors(include_url=False)[:3]}
        except Exception as e:  # tool failures are reported to the model, not raised
            conn.rollback()
            result = {"error": f"{type(e).__name__}: {str(e)[:200]}"}
    ms = int((time.perf_counter() - t0) * 1000)
    summary = result.get("error") or next((f"{k}: {len(v)}" for k, v in result.items() if isinstance(v, list) and k != "evidence"), "ok")
    return result, {"tool": name, "args": raw_args, "summary": summary, "duration_ms": ms}

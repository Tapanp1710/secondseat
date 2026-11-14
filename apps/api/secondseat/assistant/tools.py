"""Approved tools the assistant may call.

This is the ONLY surface through which the LLM touches data: each tool has a
validated argument schema, a minimum role, and returns compact JSON with
evidence. There is no SQL tool and no write tool except decision reviews
(manager+) and hypothetical scenarios (isolated table).
"""
import re
import time
from typing import Any, Callable, Literal

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import text
from sqlalchemy.engine import Connection

from ..auth import ROLE_RANK
from ..db import rows
from ..services import alerts, business, decision_room, memory, ops, root_cause, scenarios
from ..services.analysis import find_product, find_supplier


# Words that never identify what a question is about (so a match on them alone is not a relevant record).
_GENERIC = {"why", "what", "which", "when", "where", "who", "how", "did", "does", "decide", "decided", "decision", "decisions", "open",
            "opened", "our", "the", "and", "for", "with", "from", "that", "this", "have", "has", "was", "were", "about", "into",
            "store", "stores", "business", "company", "management", "previous", "last", "first", "make", "made", "take", "taken",
            "tell", "show", "give", "list", "records", "record", "data", "number", "numbers", "figure", "figures", "total", "value",
            "disagreed", "disagree", "opposed", "recommended", "said", "says", "discussed", "discussion", "talked", "think",
            "finance", "marketing", "team", "people", "anyone", "someone"}


def _distinct_terms(q: str) -> list[str]:
    return [w for w in dict.fromkeys(re.findall(r"[a-z0-9][a-z0-9-]{3,}", (q or "").lower())) if w not in _GENERIC]


def _relevant(text_: str, q: str, need: float = 0.5) -> bool:
    """True when at least `need` of the question's distinctive terms appear in the record (prefix match for inflections)."""
    terms = _distinct_terms(q)
    if not terms:
        return True
    low = (text_ or "").lower()
    hit = sum(1 for w in terms if w in low or w[:5] in low)
    return hit / len(terms) >= need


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
    product: str | None = Field(None, min_length=2, max_length=200,
                                description="Product name or SKU whose stockouts to explain; omit for the costliest recent stockout")


class ReviewArgs(BaseModel):
    proposal: str = Field(..., min_length=5, max_length=1000, description="The management proposal to assess, in plain words")


class ScenarioArgs(BaseModel):
    kind: Literal["order_quantity", "promotion", "supplier_change", "reorder_point", "delivery_commitment", "demand_supply_shock",
                  "price_change", "order_cancellation", "supplier_outage", "marketing_spend"]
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
    hits = [h for h in hits if _relevant(f"{h['title']} {h['description']} {h.get('outcome') or ''}", a.query)]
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
    # An OR-search can match on one incidental word; keep only items that mention most of the distinctive terms.
    q_plain = a.query.replace(" or ", " ")
    res = {**res, "items": [m for m in res["items"] if _relevant(f"{m['title']} {m['description']} {m.get('outcome') or ''}", q_plain)]}
    res["total"] = len(res["items"])
    return {"total_matches": res["total"], "items": [
        {"id": m["id"], "kind": m["kind"], "date": m["occurred_at"][:10], "title": m["title"], "description": m["description"][:600],
         "outcome": m["outcome"], "source": f"{m['source_table']}#{m['source_id']}",
         "epistemic_status": m.get("epistemic_status"), "author": m.get("author")} for m in res["items"]],
        "evidence": [_memory_citation(conn, m) for m in res["items"]]}


_CITABLE = re.compile(r"^[a-z_]{2,40}$")


def _memory_citation(conn, m: dict) -> dict:
    """Cite the memory item's source row only if that row exists in this organisation's database; otherwise cite the
    memory item itself (some narrative items, e.g. objectives, have no source row)."""
    t, i = m.get("source_table"), m.get("source_id")
    if t and i and _CITABLE.match(t) and t != "memory_items":
        try:
            ok = conn.execute(text("select to_regclass(:t) is not null"), {"t": f"ss.{t}"}).scalar() and                 conn.execute(text(f"select 1 from ss.{t} where id::text = :i limit 1"), {"i": str(i)}).first() is not None
        except Exception:
            conn.rollback()
            ok = False
        if ok:
            return {"table": t, "id": i, "label": m["title"]}
    return {"table": "memory_items", "id": m["id"], "label": m["title"]}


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
    # Only forecasts issued on or before the simulation's today (no future information).
    cond, params = ["(p.issued_as_of at time zone 'Asia/Kolkata')::date <= :asof"], {"l": a.limit, "asof": ops.sim(conn)["sim_as_of"]}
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


def _worst_stockout_product(conn) -> dict | None:
    """The product whose stockouts in the last 180 days cost the most (stockout days x average daily sales)."""
    from ..db import one
    return one(conn, f"""
        with so as (select product_id, count(*) d from ss.inventory_snapshots where available <= 0
                    and snapshot_date between cast(:a as date) - 179 and :a group by 1),
             rev as (select i.product_id, sum(i.line_total) / 180 r from ss.order_items i join ss.orders o on o.id = i.order_id
                     where o.status <> 'cancelled' and {ops.ist('o.placed_at')} between cast(:a as date) - 179 and :a group by 1)
        select so.product_id id from so join rev using (product_id) order by so.d * rev.r desc, so.product_id limit 1""",
               a=ops.sim(conn)["sim_as_of"])


def _root_cause(conn, user, a: RootCauseArgs):
    if not a.product:  # no product named: explain this organisation's costliest recent stockout
        p = _worst_stockout_product(conn)
        if not p:
            return {"found": False, "message": "No product has been out of stock in the last 180 days."}
    else:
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
    from ..errors import ApiError
    try:
        res = scenarios.run(conn, user, a.kind, a.inputs)
    except ApiError as e:  # e.g. no observed marketing spend: say so instead of simulating from nothing
        conn.rollback()
        return {"found": False, "hypothetical": True, "message": f"I can't run that simulation: {e.detail['message']}"}
    ev = ({"table": "scenario_runs", "id": res["id"], "label": "Hypothetical scenario (not recorded as fact)"} if res["id"] else
          {"table": "scenario_runs", "label": "Hypothetical scenario (computed, not stored: kind awaits a migration)"})
    return {"hypothetical": True, "scenario_id": res["id"], "kind": a.kind, "inputs": a.inputs,
            **{k: res["results"][k] for k in ("summary", "metrics", "risks", "assumptions")},
            **({"sensitivity": res["results"]["sensitivity"]} if "sensitivity" in res["results"] else {}),
            "evidence": [ev]}


# ───────────────────────── business tools (0008 data) ─────────────────────────

class FinancialsArgs(BaseModel):
    days: Literal[7, 14, 30, 60, 90, 180] = 30
    include_drivers: bool = Field(False, description="Add where net sales changed vs the previous window (category, channel, campaign)")
    rank_weeks: bool = Field(False, description="Add the strongest and weakest of the last 26 weeks by net revenue")


class ProductPerfArgs(BaseModel):
    days: Literal[30, 60, 90, 180] = 90
    sort: Literal["profit", "revenue", "margin", "returns"] = "profit"
    flag: Literal["bestseller", "slow_mover", "high_return", "low_margin_high_sales", "seasonal_end"] | None = None
    limit: int = Field(8, ge=1, le=20)


class NoArgs(BaseModel):
    pass


class CourierArgs(BaseModel):
    days: Literal[30, 60, 90, 180] = 90


class SupportArgs(BaseModel):
    days: Literal[14, 30, 60, 90] = 60


class LimitsArgs(BaseModel):
    reason: Literal["out_of_range", "personal_data", "other_org"]
    requested: str | None = Field(None, max_length=120, description="The period or data the user asked for")


def _limits(conn, user, a: LimitsArgs):
    """What the records cover, so questions outside them are declined instead of answered with other data."""
    s = ops.sim(conn)
    first = conn.execute(text("select min(placed_at)::date from ss.orders")).scalar()
    cov = {"org": s["org_name"], "records_from": (first or s["sim_start"]).isoformat() if (first or s["sim_start"]) else None,
           "records_to": s["sim_as_of"].isoformat(), "requested": a.requested, "reason": a.reason}
    if a.reason == "other_org":
        cov["message"] = (f"I can only access {s['org_name']}'s records in this session. Other organisations' data is held in separate "
                          "databases and is not available to me here, so I can't report on it.")
    elif a.reason == "personal_data":
        cov["message"] = ("I can't share customer contact details (emails, phone numbers, addresses): they are not exposed through the assistant or the API; "
                          "customers are referred to by their codes only.")
    else:
        cov["message"] = (f"The records for {s['org_name']} cover {cov['records_from']} to {cov['records_to']}"
                          + (f"; {a.requested} is outside that period" if a.requested else "")
                          + ", so I can't report figures for it. I won't substitute another period or a forecast as if it were actual.")
    return {**cov, "evidence": [{"table": "org_settings", "label": f"Recorded period {cov['records_from']} to {cov['records_to']}"}]}


class IncidentArgs(BaseModel):
    status: Literal["open", "mitigated", "resolved"] | None = None
    limit: int = Field(8, ge=1, le=20)


class DecisionHistoryArgs(BaseModel):
    query: str | None = Field(None, max_length=200, description="What the decision was about: supplier, product, campaign, topic")
    category: str | None = Field(None, max_length=60)
    outcome_class: Literal["success", "failure", "mixed", "partial", "pending", "unevaluable", "reversed", "obsolete"] | None = None
    limit: int = Field(5, ge=1, le=10)


class DiscussionArgs(BaseModel):
    query: str | None = Field(None, max_length=200)
    decision_id: int | None = None
    verification: Literal["verified", "unverified", "contradicted"] | None = None
    decisions_only: bool = Field(False, description="Only statements made in decision discussions (claims and assumptions)")
    limit: int = Field(8, ge=1, le=20)


_FAIL = {"failure", "failed", "negative", "poor", "unsuccessful"}
_MIXED = {"mixed", "partial"}
_SUCCESS = {"success", "successful", "positive"}


def _outcome_matches(d: dict, want: str | None) -> bool:
    if not want:
        return True
    oc = (d.get("outcome_class") or "").lower()
    if want == "failure":
        return oc in _FAIL or d["outcome_status"] == "negative"
    if want == "success":
        return oc in _SUCCESS or d["outcome_status"] == "positive"
    if want == "pending":
        return oc == "pending" or d["outcome_status"] == "pending"
    if want in _MIXED:
        return oc in _MIXED or d["outcome_status"] == "mixed"
    return oc == want or d["outcome_status"] == want


def _financials(conn, user, a: FinancialsArgs):
    o = business.overview(conn, a.days)
    out = {"as_of": o["as_of"], "days": a.days, "current": o["current"], "previous": o["previous"], "change_pct": o["change_pct"],
           "weekly_recent": o["weekly"][-8:], "missing_sources": o["missing_sources"], "notes": o["notes"],
           "definitions": {k: o["definitions"][k] for k in ("gross_revenue", "net_sales", "net_revenue", "contribution_margin")},
           "evidence": list(o["evidence"])}
    if a.rank_weeks:
        wk = [w for w in o["weekly"] if w.get("net_revenue") is not None]
        ranked = sorted(wk, key=lambda w: -w["net_revenue"])
        out["weeks_ranked"] = {"strongest": ranked[:3], "weakest": ranked[-3:][::-1], "weeks_considered": len(wk)}
    if a.include_drivers:
        d = business.revenue_drivers(conn, a.days)
        out["drivers"] = {k: d[k] for k in ("net_sales", "orders", "aov", "discount_rate_pct", "current_window", "previous_window")}
        cats = d["by_category"]
        out["drivers"]["by_category"] = cats[:4] + cats[-2:] if len(cats) > 6 else cats
        out["drivers"]["by_channel"] = d["by_channel"]
        out["drivers"]["by_source"] = d["by_source"]
        out["evidence"] += d["evidence"]
    return out


def _product_perf(conn, user, a: ProductPerfArgs):
    p = business.products(conn, a.days, a.sort)
    keep = ("product_id", "sku", "name", "category", "supplier", "units", "net_sales", "gross_profit", "margin_pct", "return_rate_pct",
            "rating", "status", "season", "available", "flags")
    items = [i for i in p["items"] if i["units"] > 0 and (not a.flag or a.flag in i["flags"])]
    flagged = {f: [i["name"] for i in p["items"] if f in i["flags"]][:6]
               for f in ("bestseller", "low_margin_high_sales", "high_return", "slow_mover", "seasonal_end")}
    return {"as_of": p["as_of"], "days": a.days, "window": [p["start"], p["end"]], "sort": p["sort"], "flag": a.flag,
            "totals": p["totals"], "items": [{k: i[k] for k in keep} for i in items[:a.limit]], "flagged": flagged,
            "flag_rules": p["flag_rules"] if a.flag is None else {a.flag: p["flag_rules"][a.flag]},
            "evidence": p["evidence"] + [{"table": "products", "id": i["product_id"], "label": i["name"]} for i in items[:a.limit]]}


def _retention(conn, user, a: NoArgs):
    c = business.customers(conn)
    return {"as_of": c["as_of"], "customers": c["customers"], "customers_with_orders": c["customers_with_orders"],
            "segments": c["segments"], "inactivity_by_segment": c["inactivity_by_segment"],
            "monthly_repeat_rate": c["monthly_repeat_rate"][-6:], "high_value_at_risk": c["high_value_at_risk"],
            "rules": {k: c["rules"][k] for k in ("inactive", "churn_risk", "high_value")}, "evidence": c["evidence"]}


class MarketingArgs(BaseModel):
    sort: Literal["spend", "roas", "cac"] = Field("spend", description="Order campaigns by spend (default), ROAS (high first) or CAC (low first)")


def _marketing(conn, user, a: MarketingArgs):
    m = business.marketing(conn)
    min_rule = None
    if a.sort == "roas":
        # Tiny sends produce extreme ROAS on a handful of orders: rank only campaigns with a meaningful sample.
        min_rule = "spend of at least INR 10,000 and at least 10 new customers"
        camps = sorted([c for c in m["campaigns"] if c["roas"] is not None and c["spend"] >= 10000 and (c["new_customers"] or 0) >= 10],
                       key=lambda x: -x["roas"])
    elif a.sort == "cac":
        camps = sorted([c for c in m["campaigns"] if c["cac"] is not None and c["new_customers"]], key=lambda x: x["cac"])
    else:
        camps = sorted(m["campaigns"], key=lambda x: -x["spend"])
    keep = ("code", "name", "channel", "starts_on", "ends_on", "owner", "spend", "clicks", "ctr_pct", "attributed_orders",
            "conversion_rate_pct", "attributed_net_sales", "roas", "new_customers", "cac", "flags")
    return {"as_of": m["as_of"], "totals": m["totals"], "channels": m["channels"],
            "campaigns": [{k: c[k] for k in keep} for c in camps[:10]],
            "flagged": {f: [c["name"] for c in m["campaigns"] if f in c["flags"]][:6] for f in m["flag_rules"]},
            "attribution_note": m["attribution_note"], "sort": a.sort, "ranking_rule": min_rule,
            "evidence": m["evidence"] + [{"table": "marketing_campaigns", "id": c["campaign_id"], "label": c["name"]} for c in camps[:8]]}


def _couriers(conn, user, a: CourierArgs):
    c = business.couriers(conn, a.days)
    return {"as_of": c["as_of"], "days": a.days, "window": [c["start"], c["end"]], "overall_late_rate_pct": c["overall_late_rate_pct"],
            "carriers": c["carriers"], "underperforming": [x["carrier"] for x in c["carriers"] if x["underperforming"]],
            "missing_sources": c["missing_sources"], "definitions": c["definitions"], "evidence": c["evidence"]}


def _support(conn, user, a: SupportArgs):
    s = business.support(conn, a.days)
    return {"as_of": s["as_of"], "days": a.days, "window": [s["start"], s["end"]], "totals": s["totals"],
            "by_category": s["by_category"][:8], "biggest_increases": s["biggest_increases"],
            "backlog_by_department": s["backlog_by_department"][:8], "backlog_by_assignee": s["backlog_by_assignee"][:5],
            "root_causes": s["root_causes"][:5], "escalations": s["escalations"][:5], "evidence": s["evidence"]}


def _incidents(conn, user, a: IncidentArgs):
    i = business.incidents(conn, a.status, a.limit)
    keep = ("id", "opened_at", "resolved_at", "kind", "severity", "department", "title", "root_cause", "impact", "status", "owner")
    return {"as_of": i["as_of"], "status": a.status, "count": i["count"], "items": [{k: x[k] for k in keep} for x in i["items"]],
            "evidence": i["evidence"][:a.limit]}


_Q_STOP = {"why", "did", "does", "management", "choose", "chose", "chosen", "select", "selected", "pick", "picked", "the", "and",
           "what", "were", "was", "which", "with", "from", "that", "this", "for", "our", "have", "has", "previous", "last", "about",
           "decision", "decisions", "considered", "alternatives", "learn", "learned", "learnt", "they", "go", "went", "who", "how"}


def _query_terms(q: str) -> list[str]:
    import re
    return [w for w in re.findall(r"[a-z0-9][a-z0-9-]{2,}", q.lower()) if w not in _Q_STOP]


def _decision_history(conn, user, a: DecisionHistoryArgs):
    if a.query:
        found = business.decisions(conn, a.query, None, a.category, 50)["items"]
        if found:  # decisions that name the subject in their title, and selection decisions, first
            import re
            ql = a.query.lower()
            sel = re.compile(r"\b(select|choose|chose|appoint|onboard|award|switch|move|engage|sign|contract|primary|approve)", re.I)
            found.sort(key=lambda d: (ql not in d["title"].lower(), not sel.search(d["title"])))
        else:  # rank decisions by how many of the query's terms they mention
            score: dict[int, list] = {}
            for w in _query_terms(a.query)[:6]:
                for d in business.decisions(conn, w, None, a.category, 50)["items"]:
                    score.setdefault(d["id"], [0, d])[0] += 1
            found = [d for _, d in sorted(score.values(), key=lambda x: (-x[0], -x[1]["id"]))]
    else:
        found = business.decisions(conn, None, None, a.category, 300)["items"]
    if a.query:
        found = [d for d in found if _relevant(" ".join(str(d.get(k) or "") for k in
                                                        ("title", "rationale", "alternatives", "chosen", "category", "lessons")), a.query, 0.33)]
    hits = [d for d in found if _outcome_matches(d, a.outcome_class)][:a.limit]
    said: dict[int, list] = {}
    for d in hits:
        if d["discussion_posts"]:
            said[d["id"]] = [{"id": x["id"], "author": x["author"]["name"], "stance": x["stance"], "said": x["body"][:220],
                              "verification": x["verification"]}
                             for x in business.discussions(conn, decision_id=d["id"], limit=50)["items"]
                             if x["stance"] in ("proposes", "opposes", "concludes")][:4]
    keep = ("id", "date", "title", "category", "department", "rationale", "alternatives", "chosen", "rejected", "evidence",
            "assumptions", "expected_outcome", "actual_outcome", "outcome_status", "outcome_class", "variance", "lessons", "source_ref")
    return {"found": bool(hits), "query": a.query, "outcome_class": a.outcome_class, "decisions": [
                {**{k: d[k] for k in keep}, "owner": d["owner"]["name"], "owner_title": d["owner"]["title"],
                 "recommended_by": d["recommended_by"], "opposed_by": d["opposed_by"], "discussion": said.get(d["id"], [])}
                for d in hits],
            "evidence": [{"table": "decisions", "id": d["id"], "label": d["title"]} for d in hits]
                        + [{"table": "discussions", "id": q["id"], "label": f"{q['author']} ({q['stance']})"}
                           for qs in said.values() for q in qs][:10]}


def _discussions(conn, user, a: DiscussionArgs):
    r = business.discussions(conn, a.query, a.decision_id, a.verification, 200 if a.decisions_only else a.limit)
    if a.decisions_only:
        kept = [x for x in r["items"] if x["decision_id"] is not None and x["stance"] in ("proposes", "supports", "opposes")][:a.limit]
        r = {**r, "items": kept, "total": len(kept),
             "evidence": [{"table": "discussions", "id": x["id"], "label": x["subject"][:80]} for x in kept]}
    if a.query and not r["items"]:
        terms = _query_terms(a.query)
        if terms:
            r = business.discussions(conn, " or ".join(terms[:6]), a.decision_id, a.verification, a.limit)
    return {"total": r["total"], "note": r["note"], "items": [
                {"id": x["id"], "date": x["posted_at"][:10], "author": x["author"]["name"], "department": x["department"],
                 "channel": x["channel"], "subject": x["subject"], "body": x["body"][:300], "stance": x["stance"],
                 "confidence": x["confidence"], "verification": x["verification"], "decision_id": x["decision_id"]}
                for x in r["items"]],
            "evidence": r["evidence"]}


def _revenue_forecast(conn, user, a: NoArgs):
    """Latest company revenue forecast in the ledger issued on or before sim_as_of (never a later one)."""
    from ..forecasting import summary as fsum
    as_of = ops.sim(conn)["sim_as_of"]
    p = rows(conn, """select p.id, p.issued_as_of, p.target_start, p.target_end, p.model_version, p.origin, p.predicted_value,
                             p.interval_low, p.interval_high, p.interval_level, p.evaluation_status
                      from ss.prediction_status p
                      where p.domain = 'revenue' and (p.issued_as_of at time zone 'Asia/Kolkata')::date <= :a
                        and not exists (select 1 from ss.predictions n where n.supersedes = p.id)
                      order by p.issued_as_of desc, p.seq desc limit 1""", a=as_of)
    if not p:
        return {"found": False, "message": "There is no company revenue forecast in the prediction ledger for this organisation, "
                                           "so I can't give an expected revenue figure.", "evidence": []}
    r = p[0]
    track = next((d for d in fsum.domain_summary(conn).get("domains", []) if d["domain"] == "revenue"), {})
    f = lambda v: float(v) if v is not None else None  # noqa: E731
    return {"found": True, "sim_as_of": as_of.isoformat(),
            "forecast": {"id": str(r["id"]), "issued_as_of": r["issued_as_of"].isoformat(), "target_start": r["target_start"].isoformat(),
                         "target_end": r["target_end"].isoformat(), "horizon_days": (r["target_end"] - r["target_start"]).days + 1,
                         "model_version": r["model_version"], "origin": r["origin"], "predicted_value": f(r["predicted_value"]),
                         "interval_low": f(r["interval_low"]), "interval_high": f(r["interval_high"]),
                         "interval_level": f(r["interval_level"]), "evaluation_status": r["evaluation_status"]},
            "measure": "Company revenue as the ledger's revenue domain defines it (order line totals of orders placed), not net revenue.",
            "track_record": {k: track.get(k) for k in ("predictions", "evaluated", "model", "assessment")} if track else None,
            "evidence": [{"table": "predictions", "id": str(r["id"]), "label": f"Revenue forecast {r['target_start']}–{r['target_end']}"}]}


def _bestseller_supply(conn, user, a: NoArgs):
    """Facts for 'reorder the bestseller or switch suppliers?': the top seller's stock and its supplier vs alternatives."""
    p = business.products(conn, 90, "revenue")
    best = next((i for i in p["items"] if "bestseller" in i["flags"]), None) or next((i for i in p["items"] if i["units"] > 0), None)
    if not best:
        return {"found": False, "message": "No product has sales in the last 90 days, so there is no bestseller to assess."}
    inv = ops.inventory_rows(conn, best["product_id"])
    item = inv[0] if inv else None
    sups = ops.suppliers(conn)
    sid = item["supplier"]["id"] if item else None
    cur = next((s for s in sups if s["supplier_id"] == sid), None)
    cat_sups = {r["supplier_id"] for r in rows(conn, "select distinct supplier_id from ss.products where category = :c", c=best["category"])}
    alts = sorted([s for s in sups if s["supplier_id"] in cat_sups and s["supplier_id"] != sid and s["on_time_rate_90d"] is not None],
                  key=lambda s: -s["on_time_rate_90d"])
    keep = ("supplier_id", "name", "on_time_rate_90d", "trend", "avg_delay_days_90d", "pos_late_open", "base_lead_days")
    return {"found": True,
            "bestseller": {k: best[k] for k in ("product_id", "sku", "name", "category", "units", "net_sales", "gross_profit", "margin_pct")},
            "stock": {k: item[k] for k in ("available", "inbound", "avg_daily_demand_28d", "days_of_cover", "reorder_point", "reorder_qty",
                                           "status", "next_receipt")} if item else None,
            "current_supplier": {k: cur[k] for k in keep} if cur else None,
            "alternative_suppliers_same_category": [{k: s[k] for k in keep} for s in alts[:3]],
            "evidence": [{"table": "products", "id": best["product_id"], "label": best["name"]},
                         {"table": "inventory_snapshots", "label": f"Latest stock for {best['sku']}"},
                         {"table": "purchase_orders", "label": "Supplier on-time record, last 90 days"}]}



def _precedents(conn, user, a: NoArgs):
    """For each of today's top risks, past decisions about the same product, its supplier or its category, with their
    recorded outcome and lesson. Matching is by entity names in the decision record; nothing is inferred."""
    rk = ops.risks(conn)[:5]
    seen, items = set(), []
    for r in rk:
        e = r.get("entity") or {}
        terms = []
        if e.get("type") == "product":
            p = rows(conn, """select p.sku, p.name, p.category, s.name supplier from ss.products p join ss.suppliers s on s.id = p.supplier_id
                              where p.id = :i""", i=e.get("id"))
            if p:
                terms = [(p[0]["sku"], "same product"), (p[0]["name"], "same product"), (p[0]["supplier"], "same supplier"),
                         (p[0]["category"], "same category")]
        elif e.get("type") == "supplier":
            terms = [(e.get("name"), "same supplier")]
        for term, why in terms:
            if not term:
                continue
            for d in business.decisions(conn, term, None, None, 20)["items"]:
                if d["id"] in seen or d["outcome_class"] in (None, "pending"):
                    continue
                seen.add(d["id"])
                items.append({"risk": r["title"], "risk_severity": r["severity"], "match": f"{why} ({term})", "decision_id": d["id"],
                              "date": d["date"], "title": d["title"], "owner": d["owner"]["name"], "outcome_class": d["outcome_class"],
                              "actual_outcome": d["actual_outcome"], "lessons": d["lessons"]})
            if len(items) >= 6:
                break
        if len(items) >= 6:
            break
    return {"risks_considered": [{"title": r["title"], "severity": r["severity"]} for r in rk], "precedents": items[:6],
            "evidence": [{"table": "decisions", "id": x["decision_id"], "label": x["title"]} for x in items[:6]]
            + [{"table": "inventory_snapshots", "label": "Current risks (ops.risks)"}]}


class Tool(BaseModel):
    model_config = {"arbitrary_types_allowed": True}
    name: str
    description: str
    args: type[BaseModel]
    fn: Callable
    min_role: str = "analyst"


TOOLS: dict[str, Tool] = {t.name: t for t in [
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
    Tool(name="get_financials", description="Business P&L for the last N days vs the previous N days: gross revenue, discounts, net sales, refunds, net revenue, COGS, gross profit and margin, marketing spend, courier cost, gateway fees, contribution margin, operating expenses/profit, orders, AOV, refund rate, CAC, repeat share; weekly series; optional revenue drivers (category, channel, campaign).", args=FinancialsArgs, fn=_financials, min_role="viewer"),
    Tool(name="get_product_performance", description="Per-product units, net sales, COGS, gross profit, margin, return rate, rating and flags (bestseller, slow_mover, high_return, low_margin_high_sales, seasonal_end).", args=ProductPerfArgs, fn=_product_perf, min_role="viewer"),
    Tool(name="get_customer_retention", description="Customer segments (new, repeat, high value, discount-sensitive, inactive, churn risk, high returns), inactivity by segment, monthly repeat-purchase rate and high-value customers at risk (codes only).", args=NoArgs, fn=_retention, min_role="viewer"),
    Tool(name="get_marketing_performance", description="Campaign and channel spend, clicks, CTR, attributed orders, conversion, attributed net sales (last-touch, not accounting revenue), ROAS, CAC and flags.", args=MarketingArgs, fn=_marketing, min_role="viewer"),
    Tool(name="get_courier_performance", description="Per-carrier shipments, late rate vs promise, failed/RTO rate, attempts, cost, related delivery tickets and refunds on affected orders.", args=CourierArgs, fn=_couriers, min_role="viewer"),
    Tool(name="get_support_summary", description="Support tickets by category vs the previous window, open backlog by department and assignee, response/resolution times, CSAT, root causes and escalations.", args=SupportArgs, fn=_support, min_role="viewer"),
    Tool(name="get_incidents", description="Operational incidents (website, payments, courier, warehouse, supplier, quality, stock, customer service) with severity, owner, root cause and impact.", args=IncidentArgs, fn=_incidents, min_role="viewer"),
    Tool(name="get_decision_history", description="Past management decisions searched by text/category/outcome: owner, who recommended and who opposed, alternatives, evidence, assumptions, actual outcome, variance and lessons, with the discussion around them.", args=DecisionHistoryArgs, fn=_decision_history, min_role="viewer"),
    Tool(name="search_discussions", description="Internal discussion posts: what people said, with stance, confidence and whether the records verified or contradicted it.", args=DiscussionArgs, fn=_discussions, min_role="viewer"),
    Tool(name="get_revenue_forecast", description="The latest company revenue forecast from the prediction ledger (issued on or before today in the simulation), with its interval, horizon and track record.", args=NoArgs, fn=_revenue_forecast, min_role="viewer"),
    Tool(name="get_bestseller_supply", description="The current bestseller's stock position and its supplier's reliability vs alternative suppliers in the same category (facts for reorder-or-switch questions).", args=NoArgs, fn=_bestseller_supply, min_role="viewer"),
    Tool(name="explain_data_limits", description="State the period the records cover (for questions about periods outside it) or that personal contact data is not available.", args=LimitsArgs, fn=_limits, min_role="viewer"),
    Tool(name="get_relevant_precedents", description="Past decisions about the products, suppliers or categories behind today's top risks, with their recorded outcomes and lessons.", args=NoArgs, fn=_precedents, min_role="viewer"),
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

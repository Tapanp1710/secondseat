"""Early warning: turns operational signals into deduplicated, trackable alerts.

Detection is deterministic (SQL + simple statistics). Each signal has a stable
``dedup_key``; re-detecting the same signal refreshes one alert instead of creating
a new one. Lifecycle changes are written to the append-only ``ss.alert_events``.

Fatigue controls
- dedup by key; related items are grouped (e.g. overdue commitments per department)
- severity thresholds: low-severity signals are stored but hidden by default in the UI
- cooldown: a resolved alert is not reopened for ``COOLDOWN_DAYS`` unless it escalates
- signals that disappear are cleared automatically (status → resolved, action 'cleared')
- escalation flag: a high-severity alert left open and unacknowledged for 24 h

Language: alerts describe *observed* anomalies or *forecast* risks. They never claim a cause.
"""
from __future__ import annotations

import json
import math
import time
from datetime import datetime, timedelta, timezone

import numpy as np
from sqlalchemy.engine import Connection

from ..db import one, org_scope, rows
from . import ops

def _cooldown_days() -> int:
    from ..config import get_settings
    return get_settings().alert_cooldown_days


COOLDOWN_DAYS = 7  # default; the effective value comes from ALERT_COOLDOWN_DAYS
ESCALATE_AFTER = timedelta(hours=24)
SCAN_INTERVAL_S = 600
SEV_RANK = {"low": 0, "medium": 1, "high": 2}
_last_scan: dict = {}   # {org scope: {"at": monotonic, "as_of": date}} — per organisation database
LABEL = {"stockout": "Stockout forecasts", "supplier_delay": "Supplier-delay forecasts"}

_RESPONSE = {
    "inventory": ("Lost sales and backorders on the affected SKU while it is short.",
                  "Confirm the next receipt date with the supplier; consider limiting new wholesale commitments until stock lands."),
    "supplier": ("Late purchase orders delay replenishment of every SKU this supplier makes.",
                 "Ask for written dispatch confirmations on open POs; review dual-sourcing for the highest-revenue SKUs."),
    "financial": ("Lower profit or cash tied up if the trend continues.",
                  "Review the underlying lines in Operations before changing prices or purchasing."),
    "fulfilment": ("Customer delays, support load and refund exposure.",
                   "Prioritise backordered orders against incoming stock and inform affected customers."),
}


def _signals(conn: Connection) -> list[dict]:
    a = ops.sim(conn)["sim_as_of"]
    out: list[dict] = []
    # 1. Operational risks already computed for the dashboard (stable ids).
    for r in ops.risks(conn):
        impact, response = _RESPONSE.get(r["category"], (None, None))
        out.append({"dedup_key": f"risk:{r['id']}", "domain": r["category"], "severity": r["severity"],
                    "title": r["title"], "description": r["detail"], "entity": r["entity"], "evidence": r["evidence"],
                    "impact": impact, "recommended_response": response,
                    "confidence": "Measured from current records.", "basis": "observed"})

    # 2. Overdue commitments, grouped per department.
    for r in rows(conn, """
            select c.department, count(*) n, min(c.due_on) oldest, array_agg(c.id order by c.due_on) ids
            from ss.commitments c where c.status = 'open' and c.due_on < :a group by c.department""", a=a):
        days = (a - r["oldest"]).days
        out.append({"dedup_key": f"commitments:{r['department']}", "domain": "commitments",
                    "severity": "high" if days > 14 and r["n"] >= 3 else "medium",
                    "title": f"{r['n']} overdue commitment{'s' if r['n'] != 1 else ''} in {r['department']}",
                    "description": f"Open commitments past their due date; the oldest is {days} days overdue.",
                    "entity": {"type": "department", "id": r["department"], "name": r["department"]},
                    "evidence": [{"table": "commitments", "id": i, "label": "Overdue commitment"} for i in r["ids"][:10]],
                    "impact": "Decisions that depended on these commitments may not have been carried out.",
                    "recommended_response": "Ask each owner for a new date or close the commitment as missed.",
                    "confidence": "Measured from the commitment register.", "basis": "observed"})

    # 3. Unusual demand: last 7 days vs the 28 days before (Poisson-like z-score).
    for r in rows(conn, f"""
            with d as (
              select oi.product_id, {ops.ist('o.placed_at')} as day, sum(oi.qty) u
              from ss.orders o join ss.order_items oi on oi.order_id = o.id
              where o.placed_at >= cast(:a as date) - 35 and o.placed_at < cast(:a as date) + 1 group by 1, 2)
            select p.id, p.name, p.sku,
                   coalesce(sum(u) filter (where day > cast(:a as date) - 7), 0)::float8 recent,
                   coalesce(sum(u) filter (where day <= cast(:a as date) - 7), 0)::float8 / 28.0 base_rate
            from ss.products p left join d on d.product_id = p.id group by p.id, p.name, p.sku""", a=a):
        exp = r["base_rate"] * 7
        if exp < 3 and r["recent"] < 10:
            continue
        z = (r["recent"] - exp) / math.sqrt(max(exp, 1.0))
        if abs(z) >= 4 and abs(r["recent"] - exp) >= 10:
            up = z > 0
            out.append({"dedup_key": f"demand:{r['id']}:{'up' if up else 'down'}", "domain": "demand",
                        "severity": "medium" if abs(z) >= 6 else "low",
                        "title": f"Unusual {'rise' if up else 'drop'} in demand: {r['name']}",
                        "description": (f"{r['recent']:.0f} units ordered in the last 7 days against ~{exp:.0f} expected from the "
                                        f"previous 28 days ({z:+.1f} standard deviations). This is an observed change; its cause "
                                        f"has not been established."),
                        "entity": {"type": "product", "id": r["id"], "name": r["name"]},
                        "evidence": [{"table": "order_items", "label": "Units, last 7 days", "value": r["recent"]},
                                     {"table": "order_items", "label": "Expected 7-day units (prior 28-day rate)", "value": round(exp, 1)}],
                        "impact": "Stock cover may be shorter than planned." if up else "Possible excess stock or a listing/availability issue.",
                        "recommended_response": "Check promotions, listings and stock for this SKU before adjusting purchasing.",
                        "confidence": f"Statistical anomaly (|z| = {abs(z):.1f}); one week of data.", "basis": "observed"})

    # 4. Support ticket surge per category: last 7 days vs weekly average of the 4 weeks before.
    for r in rows(conn, """
            select category,
                   count(*) filter (where opened_at >= cast(:a as date) - 6)::float8 recent,
                   count(*) filter (where opened_at < cast(:a as date) - 6)::float8 / 4.0 weekly
            from ss.support_tickets where opened_at >= cast(:a as date) - 34 and opened_at < cast(:a as date) + 1
              and category <> 'positive_feedback'  -- more praise is not a support problem
            group by category""", a=a):
        if r["recent"] >= 10 and r["recent"] >= 1.5 * max(r["weekly"], 1):
            out.append({"dedup_key": f"support:{r['category']}", "domain": "support",
                        "severity": "medium" if r["recent"] >= 2 * max(r["weekly"], 1) else "low",
                        "title": f"Support tickets rising: {r['category'].replace('_', ' ')}",
                        "description": f"{r['recent']:.0f} tickets in the last 7 days vs a weekly average of {r['weekly']:.1f} over the prior 4 weeks.",
                        "entity": {"type": "ticket_category", "id": r["category"], "name": r["category"]},
                        "evidence": [{"table": "support_tickets", "label": "Tickets, last 7 days", "value": r["recent"]},
                                     {"table": "support_tickets", "label": "Prior weekly average", "value": round(r["weekly"], 1)}],
                        "impact": "Customer experience and support workload.",
                        "recommended_response": "Read a sample of recent tickets to identify the common issue.",
                        "confidence": "Measured counts; cause not established.", "basis": "observed"})

    # 5. Forecast risks from the live ledger (still awaiting outcome), grouped per domain so a
    #    batch of forecasts raises one alert rather than one per SKU.
    fc = rows(conn, """
            select p.id, p.domain, p.entity_id, p.predicted_prob::float8 prob, p.target_start, p.target_end, p.model_version,
                   coalesce(pr.name, po.po_no) as name
            from ss.prediction_status p
            left join ss.products pr on p.entity_type = 'product' and pr.id::text = p.entity_id
            left join ss.purchase_orders po on p.entity_type = 'purchase_order' and po.id::text = p.entity_id
            where p.origin = 'live' and p.model_version not like 'human:%' and p.evaluation_status = 'awaiting_outcome'
              and p.domain in ('stockout', 'supplier_delay') and p.predicted_prob >= 0.6
              and not exists (select 1 from ss.predictions s where s.supersedes = p.id)
            order by p.predicted_prob desc""")
    for dom in ("stockout", "supplier_delay"):
        g = [r for r in fc if r["domain"] == dom]
        if not g:
            continue
        what = ("SKUs forecast to stock out" if dom == "stockout" else "purchase orders forecast to arrive late")
        top = ", ".join(f"{r['name']} ({r['prob']*100:.0f}%)" for r in g[:5])
        out.append({"dedup_key": f"forecast:{dom}", "domain": "forecast",
                    "severity": "high" if sum(r["prob"] >= 0.8 for r in g) >= 3 else "medium",
                    "title": f"{len(g)} {what}",
                    "description": (f"Live forecasts (window {g[0]['target_start']} → {g[0]['target_end']}) with probability ≥ 60%. "
                                    f"Highest: {top}. These are ledger forecasts, not observed events."),
                    "entity": {"type": "domain", "id": dom, "name": LABEL.get(dom, dom)},
                    "evidence": [{"table": "predictions", "id": str(r["id"]), "label": r["name"], "value": round(r["prob"], 3)} for r in g[:10]],
                    "impact": "Stockouts and lost sales." if dom == "stockout" else "Later replenishment of the affected SKUs.",
                    "recommended_response": "Check this domain's calibration on the Predictions page before acting; confirm dates with suppliers.",
                    "confidence": f"{len(g)} forecasts from model {g[0]['model_version']}; see the domain's calibration.",
                    "basis": "forecast"})

    # 6. Revenue below its recent pace: last 7 days vs the weekly average of the 4 weeks before.
    wk = {int(x["wk"]): float(x["rev"]) for x in rows(conn, f"""
            select (cast(:a as date) - {ops.ist('o.placed_at')}) / 7 as wk, sum(oi.line_total)::float8 rev
            from ss.orders o join ss.order_items oi on oi.order_id = o.id
            where o.status <> 'cancelled' and {ops.ist('o.placed_at')} between cast(:a as date) - 34 and :a
            group by 1""", a=a)}
    sig = revenue_drop_signal(wk.get(0, 0.0), [wk.get(i, 0.0) for i in (1, 2, 3, 4)])
    if sig:
        out.append(sig)

    # 7. Carrier bottleneck: late-delivery rate in the last 14 days vs the 60 days before, per carrier.
    for r in rows(conn, f"""
            select sh.carrier,
                   count(*) filter (where {ops.ist('sh.delivered_at')} > cast(:a as date) - 14) n_recent,
                   count(*) filter (where {ops.ist('sh.delivered_at')} > cast(:a as date) - 14 and {ops.ist('sh.delivered_at')} > sh.promised_by) late_recent,
                   count(*) filter (where {ops.ist('sh.delivered_at')} <= cast(:a as date) - 14) n_prior,
                   count(*) filter (where {ops.ist('sh.delivered_at')} <= cast(:a as date) - 14 and {ops.ist('sh.delivered_at')} > sh.promised_by) late_prior
            from ss.shipments sh
            where sh.delivered_at is not null and {ops.ist('sh.delivered_at')} between cast(:a as date) - 73 and :a
            group by sh.carrier""", a=a):
        sig = carrier_late_signal(r["carrier"], r["n_recent"], r["late_recent"], r["n_prior"], r["late_prior"])
        if sig:
            out.append(sig)
    return out


def revenue_drop_signal(recent: float, prior_weeks: list[float]) -> dict | None:
    """Alert when the last 7 days' revenue is at least 15% below the prior 4-week weekly average AND the
    drop is more than 1.5x the usual week-to-week variation (so ordinary noise does not alert)."""
    weekly = sum(prior_weeks) / len(prior_weeks) if prior_weeks else 0.0
    if weekly <= 0:
        return None
    sd_pct = float(np.std(prior_weeks, ddof=1)) / weekly * 100 if len(prior_weeks) > 1 else 0.0
    drop = (recent / weekly - 1) * 100
    if not (drop <= -15 and drop <= -1.5 * max(sd_pct, 5)):
        return None
    return {"dedup_key": "revenue:weekly_drop", "domain": "financial",
            "severity": "high" if drop <= -30 else "medium",
            "title": f"Revenue {abs(drop):.0f}% below its recent weekly pace",
            "description": (f"\u20b9{recent:,.0f} in the last 7 days against a weekly average of \u20b9{weekly:,.0f} over the "
                            f"4 weeks before (week-to-week variation about {sd_pct:.0f}%). This is an observed change; its cause "
                            f"has not been established."),
            "entity": {"type": "org", "id": 0, "name": "Company"},
            "evidence": [{"table": "order_items", "label": "Revenue, last 7 days (INR)", "value": round(recent, 2)},
                         {"table": "order_items", "label": "Weekly average, prior 4 weeks (INR)", "value": round(weekly, 2)}],
            "impact": "Lower cash inflow; purchasing plans sized for the old pace may overstock.",
            "recommended_response": "Check the demand anomalies and stockouts on this page and the sales trend in Operations before cutting spend.",
            "confidence": f"Measured; week-to-week variation {sd_pct:.0f}%.", "basis": "observed"}


def carrier_late_signal(carrier: str, n_recent: int, late_recent: int, n_prior: int, late_prior: int) -> dict | None:
    """Alert when a carrier's 14-day late rate is >= 15%, at least 8 points above its prior 60 days, and the
    rise is significant (two-proportion z >= 3). Needs >= 30 recent and >= 60 prior deliveries."""
    if n_recent < 30 or n_prior < 60:
        return None
    rec, pri = late_recent / n_recent * 100, late_prior / n_prior * 100
    pool = (late_recent + late_prior) / (n_recent + n_prior)
    se = math.sqrt(max(pool * (1 - pool) * (1 / n_recent + 1 / n_prior), 1e-9)) * 100
    z = (rec - pri) / se
    if not (rec >= 15 and rec - pri >= 8 and z >= 3):
        return None
    return {"dedup_key": f"carrier:{carrier}:late", "domain": "fulfilment",
            "severity": "high" if rec >= 35 else "medium",
            "title": f"{carrier}: late deliveries up to {rec:.0f}%",
            "description": (f"{late_recent} of {n_recent} deliveries in the last 14 days arrived after the promised date "
                            f"({rec:.0f}%), against {pri:.0f}% in the 60 days before (z = {z:.1f})."),
            "entity": {"type": "carrier", "id": carrier, "name": carrier},
            "evidence": [{"table": "shipments", "label": "Late rate, last 14 days (%)", "value": round(rec, 1)},
                         {"table": "shipments", "label": "Late rate, prior 60 days (%)", "value": round(pri, 1)},
                         {"table": "shipments", "label": "Deliveries, last 14 days", "value": n_recent}],
            "impact": "Missed delivery promises, support tickets and refund requests.",
            "recommended_response": "Raise it with the carrier and consider routing new orders to a better-performing carrier.",
            "confidence": f"Measured on {n_recent} recent deliveries; cause not established.", "basis": "observed"}


def scan(conn: Connection, actor: str = "secondseat") -> dict:
    """Detect signals and reconcile them with stored alerts. Idempotent for unchanged data.

    Concurrency: a transaction-scoped advisory lock means only one scan (user, in-process timer or
    external scheduler, on any instance) reconciles at a time; a concurrent caller returns skipped."""
    from sqlalchemy import text as _t
    last = _last_scan.setdefault(org_scope(conn), {})
    if not conn.execute(_t("select pg_try_advisory_xact_lock(hashtext('ss.alerts.scan'))")).scalar():
        last["at"] = time.monotonic()
        return {"detected": 0, "new": 0, "reopened": 0, "escalated": 0, "suppressed": 0, "cleared": 0, "skipped": True}
    a = ops.sim(conn)["sim_as_of"]
    now = datetime.now(timezone.utc)
    signals = {s["dedup_key"]: s for s in _signals(conn)}
    stats = {"detected": 0, "new": 0, "reopened": 0, "escalated": 0, "suppressed": 0, "cleared": 0}

    def ev(aid, action, note=None, detail=None):
        conn.execute(_text("insert into ss.alert_events(alert_id, actor, action, note, detail) values (:a, :ac, :x, :n, cast(:d as jsonb))"),
                     {"a": aid, "ac": actor, "x": action, "n": note, "d": json.dumps(detail or {}, default=str)})

    for key, s in signals.items():
        stats["detected"] += 1
        created = one(conn, """insert into ss.alerts(dedup_key, domain, severity, title, description, entity, evidence, impact,
                                recommended_response, confidence, basis, data_as_of)
                              values (:k, :dom, :sev, :t, :d, cast(:e as jsonb), cast(:ev as jsonb), :imp, :rr, :c, :b, :a)
                              on conflict (dedup_key) do nothing returning id""",
                      k=key, dom=s["domain"], sev=s["severity"], t=s["title"], d=s["description"],
                      e=json.dumps(s["entity"], default=str), ev=json.dumps(s["evidence"], default=str),
                      imp=s["impact"], rr=s["recommended_response"], c=s["confidence"], b=s["basis"], a=a)
        if created:
            ev(created["id"], "detected", detail={"severity": s["severity"]}); stats["new"] += 1
            continue
        cur = one(conn, "select * from ss.alerts where dedup_key = :k for update", k=key)
        up = SEV_RANK[s["severity"]] - SEV_RANK[cur["severity"]]
        status, action = cur["status"], None
        if cur["status"] == "resolved":
            if cur["cooldown_until"] and cur["cooldown_until"] > now and up <= 0:
                stats["suppressed"] += 1
                continue
            status, action = "open", "reopened"; stats["reopened"] += 1
        elif up > 0:
            status, action = "open", "escalated"; stats["escalated"] += 1
        elif up < 0:
            action = "deescalated"
        elif cur["data_as_of"] != a:
            action = "redetected"
        if action is None:
            continue
        conn.execute(_text("""update ss.alerts set severity=:sev, title=:t, description=:d, entity=cast(:e as jsonb),
                                evidence=cast(:ev as jsonb), impact=:imp, recommended_response=:rr, confidence=:c, status=:st,
                                last_detected_at=clock_timestamp(), data_as_of=:a, occurrences=occurrences+1,
                                cooldown_until = case when :st = 'open' then null else cooldown_until end
                              where id=:i"""),
                     {"sev": s["severity"], "t": s["title"], "d": s["description"], "e": json.dumps(s["entity"], default=str),
                      "ev": json.dumps(s["evidence"], default=str), "imp": s["impact"], "rr": s["recommended_response"],
                      "c": s["confidence"], "st": status, "a": a, "i": cur["id"]})
        ev(cur["id"], action, detail={"severity": s["severity"], "previous_severity": cur["severity"]})

    # Signals that are no longer present are cleared (only by a scan over the same or newer data).
    for r in rows(conn, "select id, dedup_key from ss.alerts where status <> 'resolved' and data_as_of <= :a for update", a=a):
        if r["dedup_key"] not in signals:
            conn.execute(_text("update ss.alerts set status='resolved', cooldown_until=null where id=:i"), {"i": r["id"]})
            ev(r["id"], "cleared", note="Signal no longer present in the latest data."); stats["cleared"] += 1
    last["at"], last["as_of"] = time.monotonic(), a
    return {"as_of": a.isoformat(), **stats}


def ensure_scanned(conn: Connection) -> None:
    a = ops.sim(conn)["sim_as_of"]
    last = _last_scan.get(org_scope(conn), {})
    if last.get("as_of") != a or time.monotonic() - last.get("at", 0) > SCAN_INTERVAL_S:
        scan(conn)
        conn.commit()


def _row(r: dict, as_of) -> dict:
    now = datetime.now(timezone.utc)
    return {
        "id": str(r["id"]), "dedup_key": r["dedup_key"], "domain": r["domain"], "severity": r["severity"],
        "title": r["title"], "description": r["description"], "entity": r["entity"], "evidence": r["evidence"],
        "impact": r["impact"], "recommended_response": r["recommended_response"], "confidence": r["confidence"],
        "basis": r["basis"], "status": r["status"], "first_detected_at": r["first_detected_at"].isoformat(),
        "last_detected_at": r["last_detected_at"].isoformat(), "data_as_of": r["data_as_of"].isoformat(),
        "occurrences": r["occurrences"],
        "cooldown_until": r["cooldown_until"].isoformat() if r["cooldown_until"] else None,
        "stale": r["data_as_of"] < as_of,
        "needs_escalation": r["severity"] == "high" and r["status"] == "open" and now - r["first_detected_at"] > ESCALATE_AFTER,
    }


def list_alerts(conn: Connection, status: str | None = None, min_severity: str = "low", domain: str | None = None) -> dict:
    a = ops.sim(conn)["sim_as_of"]
    cond, params = ["severity = any(:sevs)"], {"sevs": [k for k, v in SEV_RANK.items() if v >= SEV_RANK[min_severity]]}
    if status == "active":
        cond.append("status <> 'resolved'")
    elif status and status != "all":
        cond.append("status = :st"); params["st"] = status
    if domain:
        cond.append("domain = :dom"); params["dom"] = domain
    items = [_row(r, a) for r in rows(conn, f"""select * from ss.alerts where {' and '.join(cond)}
              order by (status='resolved'), case severity when 'high' then 0 when 'medium' then 1 else 2 end,
                       last_detected_at desc limit 200""", **params)]
    counts = {r["status"]: r["n"] for r in rows(conn, "select status, count(*) n from ss.alerts group by 1")}
    return {"as_of": a.isoformat(), "items": items, "counts": counts}


def get_alert(conn: Connection, alert_id: str) -> dict | None:
    r = one(conn, "select * from ss.alerts where id = cast(:i as uuid)", i=alert_id)
    if not r:
        return None
    hist = [{"at": e["at"].isoformat(), "actor": e["actor"], "action": e["action"], "note": e["note"], "detail": e["detail"]}
            for e in rows(conn, "select * from ss.alert_events where alert_id = :i order by id", i=r["id"])]
    return {**_row(r, ops.sim(conn)["sim_as_of"]), "history": hist}


def transition(conn: Connection, alert_id: str, actor: str, action: str, note: str | None) -> dict | None:
    r = one(conn, "select * from ss.alerts where id = cast(:i as uuid) for update", i=alert_id)
    if not r:
        return None
    from ..errors import ApiError
    if action == "acknowledge":
        if r["status"] != "open":
            raise ApiError(409, "conflict", f"Only open alerts can be acknowledged (this one is {r['status']}).")
        conn.execute(_text("update ss.alerts set status='acknowledged' where id=:i"), {"i": r["id"]})
        name = "acknowledged"
    elif action == "resolve":
        if r["status"] == "resolved":
            raise ApiError(409, "conflict", "Alert is already resolved.")
        conn.execute(_text("update ss.alerts set status='resolved', cooldown_until=clock_timestamp() + make_interval(days => :d) where id=:i"),
                     {"i": r["id"], "d": _cooldown_days()})
        name = "resolved"
    elif action == "reopen":
        if r["status"] != "resolved":
            raise ApiError(409, "conflict", "Only resolved alerts can be reopened.")
        conn.execute(_text("update ss.alerts set status='open', cooldown_until=null where id=:i"), {"i": r["id"]})
        name = "reopened"
    else:
        if not note:
            raise ApiError(422, "invalid_request", "A note is required.")
        name = "note"
    conn.execute(_text("insert into ss.alert_events(alert_id, actor, action, note) values (:a, :ac, :x, :n)"),
                 {"a": r["id"], "ac": actor, "x": name, "n": note})
    return get_alert(conn, alert_id)


def _text(sql: str):
    from sqlalchemy import text
    return text(sql)

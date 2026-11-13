"""Decision intervention.

Turns a management proposal into an evidence-backed review. The verdict and every
figure are computed deterministically here; an LLM (if configured) may only
rephrase the recommendation, never change the numbers or the verdict.
SecondSeat records its analysis but never executes the decision.
"""
import json
from datetime import date, timedelta

from sqlalchemy import text
from sqlalchemy.engine import Connection

from ..db import one, rows
from .analysis import find_product, find_supplier, parse_horizon, parse_quantity, project_stock
from .memory import search_memory
from .ops import sim, suppliers


def _ev(table: str, label: str, value, id_=None) -> dict:
    e = {"table": table, "label": label, "value": value}
    if id_ is not None:
        e["id"] = id_
    return e


def _intent(t: str) -> str:
    t = t.lower()
    if any(w in t for w in ("accept", "take on", "commit to", "fulfil", "fulfill", "wholesale order", "bulk order", "order of", "more units")):
        return "accept_order"
    if any(w in t for w in ("discount", "promotion", "promo", "sale ", "% off", "percent off")):
        return "promotion"
    if any(w in t for w in ("switch supplier", "change supplier", "move to", "replace supplier", "dual-source", "dual source", "drop ")):
        return "supplier_change"
    if any(w in t for w in ("reorder", "purchase order", "restock", "buy more", "order more")):
        return "replenish"
    return "general"


def precedents(conn: Connection, product: dict | None, supplier: dict | None, exclude_review: str | None = None) -> list[dict]:
    """Earlier management decisions and SecondSeat reviews about the same product or supplier,
    with what actually happened. Retrieved from records, never generated."""
    ents = []
    if product:
        ents.append(json.dumps([{"type": "product", "id": product["id"]}]))
    if supplier:
        ents.append(json.dumps([{"type": "supplier", "id": supplier["id"]}]))
    out: list[dict] = []
    if ents:
        for r in rows(conn, """select d.id, d.decided_at, d.title, d.rationale, d.alternatives, d.expected_outcome, d.actual_outcome,
                                      d.outcome_status, d.source_ref, e.name owner
                               from ss.decisions d join ss.employees e on e.id = d.owner_id
                               where exists (select 1 from unnest(cast(:ents as text[])) x where d.entities @> cast(x as jsonb))
                               order by d.decided_at desc limit 6""", ents=ents):
            out.append({"type": "decision", "id": r["id"], "memory_id": f"decision:{r['id']}", "date": r["decided_at"].date().isoformat(),
                        "title": r["title"], "owner": r["owner"], "rationale": r["rationale"], "alternatives": r["alternatives"],
                        "expected_outcome": r["expected_outcome"], "actual_outcome": r["actual_outcome"],
                        "outcome_status": r["outcome_status"], "source_ref": r["source_ref"]})
    conds, params = [], {"ex": exclude_review}
    if product:
        conds.append("(dr.parsed->'product'->>'id')::int = :pid"); params["pid"] = product["id"]
    if supplier:
        conds.append("(dr.parsed->'supplier'->>'id')::int = :sid"); params["sid"] = supplier["id"]
    if conds:
        for r in rows(conn, f"""select dr.id, dr.created_at, dr.proposal, dr.verdict, dr.final_decision, dr.outcome
                                from ss.decision_reviews dr where ({' or '.join(conds)})
                                  and (cast(:ex as uuid) is null or dr.id <> cast(:ex as uuid))
                                order by dr.created_at desc limit 4""", **params):
            out.append({"type": "review", "id": str(r["id"]), "date": r["created_at"].date().isoformat(), "title": r["proposal"],
                        "verdict": r["verdict"], "final_decision": r["final_decision"], "actual_outcome": r["outcome"],
                        "outcome_status": "pending" if not r["outcome"] else "recorded"})
    return out


def analyse(conn: Connection, proposal: str) -> dict:
    a = sim(conn)["sim_as_of"]
    intent = _intent(proposal)
    product = find_product(conn, proposal)
    supplier = find_supplier(conn, proposal)
    qty = parse_quantity(proposal)
    horizon = parse_horizon(proposal)
    parsed = {"intent": intent,
              "product": {"id": product["id"], "sku": product["sku"], "name": product["name"]} if product else None,
              "supplier": {"id": supplier["id"], "name": supplier["name"]} if supplier else None,
              "quantity": qty, "horizon_days": horizon}
    facts: list[dict] = []
    risks: list[dict] = []
    alternatives: list[str] = []
    uncertainty: list[str] = []
    missing: list[str] = []
    memory_items: list[dict] = []
    verdict, recommendation = "insufficient_information", ""

    if product and not supplier:
        supplier = one(conn, "select id, name, code from ss.suppliers where id=:i", i=product["supplier_id"])
    sup_stats = next((s for s in suppliers(conn) if supplier and s["supplier_id"] == supplier["id"]), None)

    if product:
        q = qty or 0
        h = horizon or 14
        if horizon is None:
            missing.append("No delivery deadline was stated; assumed 14 days.")
        base = project_stock(conn, product["id"], horizon=max(h, 21))
        item = base["item"]
        with_order = project_stock(conn, product["id"], horizon=max(h, 21), extra_commit=q, commit_by_day=h) if q else base
        mean_d = base["demand_per_day_mean"]
        nr = item["next_receipt"]
        facts += [
            {"label": "Available stock (as of " + a.isoformat() + ")", "value": item["available"],
             "evidence": _ev("inventory_snapshots", f"{item['sku']} available on {a}", item["available"], f"{a}:{item['product_id']}")},
            {"label": "On hand / reserved for open orders", "value": f"{item['on_hand']} / {item['reserved']}",
             "evidence": _ev("inventory_snapshots", "on_hand / reserved", f"{item['on_hand']}/{item['reserved']}", f"{a}:{item['product_id']}")},
            {"label": "Average daily demand (last 28 days)", "value": round(mean_d, 1),
             "evidence": _ev("order_items", f"units of {item['sku']} ordered per day, 28d", round(mean_d, 2))},
            {"label": f"Expected regular demand over {h} days", "value": round(mean_d * h),
             "evidence": _ev("order_items", "28-day rate × horizon", round(mean_d * h))},
        ]
        for po in base["open_pos"]:
            facts.append({"label": f"Open purchase order {po['po_no']}", "value": f"{po['qty']} units promised {po['promised_on']}",
                          "evidence": _ev("purchase_orders", f"{po['po_no']} promised", po["promised_on"], po["po_no"])})
        if not base["open_pos"]:
            facts.append({"label": "Open purchase orders", "value": "none",
                          "evidence": _ev("purchase_orders", f"open POs for {item['sku']}", 0)})
        if sup_stats:
            facts.append({"label": f"{sup_stats['name']} on-time delivery (90 days)", "value": f"{sup_stats['on_time_rate_90d']}%",
                          "evidence": _ev("purchase_orders", f"{sup_stats['name']} POs due in last 90 days delivered on time", sup_stats["on_time_rate_90d"])})
            facts.append({"label": f"{sup_stats['name']} average delay per due PO (90 days)", "value": f"{sup_stats['avg_delay_days_90d']} days",
                          "evidence": _ev("purchase_orders", "average days late", sup_stats["avg_delay_days_90d"])})
        backorders = one(conn, """select count(distinct o.id) n, coalesce(sum(li.qty),0) units from ss.orders o
                                  join ss.order_items li on li.order_id=o.id where o.status='backordered' and li.product_id=:p""",
                         p=product["id"])
        if backorders and backorders["n"]:
            facts.append({"label": "Existing backordered orders for this SKU", "value": f"{backorders['n']} orders / {backorders['units']} units",
                          "evidence": _ev("orders", "status = backordered", backorders["n"])})
        facts.append({"label": f"Probability of any stock shortfall within {h} days — current plan", "value": f"{base['p_any_shortfall']*100:.0f}%",
                      "evidence": _ev("inventory_snapshots", "Monte Carlo: bootstrapped 56-day demand × supplier's empirical delays", round(base["p_any_shortfall"], 3))})
        if q:
            facts.append({"label": f"… if the {q}-unit order is accepted", "value": f"{with_order['p_any_shortfall']*100:.0f}% (expected unmet {with_order['expected_unmet_units']:.0f} units)",
                          "evidence": _ev("inventory_snapshots", "same simulation including the proposed order", round(with_order["p_any_shortfall"], 3))})

        # Feasible quantity: what can ship within the horizon without pushing expected
        # unmet regular demand up, assuming median PO arrival.
        arriving = 0
        prof = base["supplier_profile"]
        exp_delay = prof["mean_delay"] or 0
        for po in base["open_pos"]:
            from datetime import date as _d
            eta = _d.fromisoformat(po["promised_on"]) + timedelta(days=round(exp_delay))
            if eta <= a + timedelta(days=h):
                arriving += po["qty"]
        free_now = max(0, int(item["available"] - mean_d * min(h, 7)))
        feasible = max(0, int(item["available"] + arriving - mean_d * h))
        facts.append({"label": f"Units free to promise within {h} days (available + expected arrivals − regular demand)", "value": feasible,
                      "evidence": _ev("purchase_orders", f"expected arrivals using mean supplier delay {exp_delay:.1f}d", arriving)})

        if intent in ("accept_order", "general", "replenish") and q:
            if with_order["p_any_shortfall"] <= 0.2 and q <= feasible:
                verdict = "proceed"
                recommendation = (f"Accepting {q} units of {item['name']} looks safe: {item['available']} are available, regular demand is about "
                                  f"{mean_d:.1f}/day, and the simulated shortfall probability stays at {with_order['p_any_shortfall']*100:.0f}%.")
            elif feasible > 0 and q > feasible:
                verdict = "advise_against" if feasible < q * 0.5 else "proceed_with_conditions"
                recommendation = (f"I would advise against accepting the full {q} units within {h} days. Only {item['available']} units are available, "
                                  f"regular demand is ~{mean_d:.1f}/day (~{mean_d*h:.0f} over {h} days)"
                                  + (f", and the next receipt ({nr['po_no']}, {nr['qty']} units) is promised for {nr['promised_on']} by a supplier that has been on time "
                                     f"{sup_stats['on_time_rate_90d']}% of the time recently" if nr and sup_stats else "")
                                  + f". Accepting it raises the probability of stocking out to {with_order['p_any_shortfall']*100:.0f}% "
                                    f"(expected unmet {with_order['expected_unmet_units']:.0f} units). About {feasible} units can be promised with reasonable confidence.")
                alternatives.append(f"Accept {feasible} units now and schedule the remaining {q - feasible} after the next receipt is physically received.")
            elif q <= feasible and item["available"] < q + mean_d * h:
                # Enough stock is coming, but only if the open PO lands in time: a timing risk.
                verdict = "advise_against" if with_order["p_any_shortfall"] >= 0.35 else "proceed_with_conditions"
                late_note = (f" {sup_stats['name']} has delivered only {sup_stats['on_time_rate_90d']}% of purchase orders on time over the last 90 days"
                             f" (mean delay {exp_delay:.1f} days)." if sup_stats else "")
                recommendation = ((f"I would advise against accepting the full {q} units within {h} days. " if verdict == "advise_against" else
                                   f"Accept {q} units only on conditions. ")
                                  + f"Current available stock is {item['available']} units against regular demand of ~{mean_d:.1f}/day (~{mean_d*h:.0f} over {h} days), "
                                  + (f"so the order depends on {nr['po_no']} ({nr['qty']} units), which is promised in {(date.fromisoformat(nr['promised_on']) - a).days} days ({nr['promised_on']})." if nr else "and there is no open purchase order.")
                                  + late_note
                                  + f" In simulation, stock runs short within {h} days in {base['p_any_shortfall']*100:.0f}% of cases already"
                                  + (" (whenever the PO is late)" if nr else "")
                                  + f"; accepting the order raises that to {with_order['p_any_shortfall']*100:.0f}% and expected unmet demand from "
                                    f"{base['expected_unmet_units']:.0f} to {with_order['expected_unmet_units']:.0f} units.")
                if free_now > 0:
                    alternatives.insert(0, f"Ship at most {min(free_now, q)} units from current stock now and the remaining {max(q - free_now, 0)} only after {nr['po_no'] if nr else 'replenishment'} is physically received.")
            else:
                verdict = "advise_against"
                recommendation = (f"I would advise against accepting {q} units of {item['name']} within {h} days. Available stock ({item['available']}) "
                                  f"plus expected arrivals does not cover the order and regular demand of ~{mean_d*h:.0f} units, and the shortfall probability "
                                  f"rises to {with_order['p_any_shortfall']*100:.0f}% if accepted.")
            if nr:
                alternatives.append(f"Offer a delivery date after {nr['po_no']} lands (promised {nr['promised_on']}; add ~{exp_delay:.0f} days for this supplier's recent delays).")
            alternatives.append("Ask the supplier to confirm a dispatch date in writing before committing to the customer.")
            alt_sup = [s for s in suppliers(conn) if s["supplier_id"] != (supplier or {}).get("id") and (s["on_time_rate_90d"] or 0) >= 85]
            if alt_sup:
                s0 = sorted(alt_sup, key=lambda s: -(s["on_time_rate_90d"] or 0))[0]
                alternatives.append(f"Explore expedited production with {s0['name']} ({s0['on_time_rate_90d']}% on time over 90 days) for the wholesale quantity.")
        elif intent == "accept_order" and not q:
            missing.append("The quantity was not stated.")
            recommendation = f"Tell me the quantity and delivery date and I can test it against {item['name']}'s stock, demand and supply."
        else:
            verdict = "proceed_with_conditions" if base["p_any_shortfall"] > 0.3 else "proceed"
            recommendation = (f"{item['name']}: {item['available']} available, ~{mean_d:.1f}/day demand, "
                              f"{base['p_any_shortfall']*100:.0f}% probability of a shortfall within {h} days on the current plan.")

        if with_order["p_any_shortfall"] > 0.5:
            risks.append({"severity": "high", "title": "Stockout risk",
                          "detail": f"{with_order['p_any_shortfall']*100:.0f}% chance of running out within {h} days; ~{with_order['expected_unmet_units']:.0f} units of demand would go unmet on average."})
        elif with_order["p_any_shortfall"] > 0.2:
            risks.append({"severity": "medium", "title": "Stockout risk",
                          "detail": f"{with_order['p_any_shortfall']*100:.0f}% chance of a shortfall within {h} days."})
        if sup_stats and (sup_stats["on_time_rate_90d"] or 100) < 75:
            risks.append({"severity": "high" if sup_stats["on_time_rate_90d"] < 65 else "medium", "title": f"Supplier reliability ({sup_stats['name']})",
                          "detail": f"On time {sup_stats['on_time_rate_90d']}% over 90 days; recent 45 days {sup_stats['on_time_recent_45d']}%; "
                                    f"average delay {sup_stats['avg_delay_days_90d']} days; {sup_stats['pos_late_open']} open POs already overdue."})
        if backorders and backorders["n"]:
            risks.append({"severity": "medium", "title": "Existing customer commitments",
                          "detail": f"{backorders['n']} orders ({backorders['units']} units) for this SKU are already backordered and would compete for incoming stock."})
        uncertainty += [
            f"Daily demand varies (28-day standard deviation {base['demand_per_day_sd']:.1f} units/day); the simulation resamples the last 56 days.",
            f"Supplier delay is drawn from {prof['n']} recent purchase orders" + (f" (mean {prof['mean_delay']:.1f} days, 80th percentile {prof['p80_delay']:.0f} days)." if prof["n"] else "; there is little history."),
            "Upcoming festival or promotion effects beyond recent history are not modelled.",
        ]
        mq = item["name"].split()[0] + " " + (supplier["name"].split()[0] if supplier else "")
        memory_items = search_memory(conn, entity=("product", product["id"]), limit=4)["items"]
        if supplier:
            memory_items += search_memory(conn, entity=("supplier", supplier["id"]), limit=5)["items"]
        if not memory_items:
            memory_items = search_memory(conn, q=mq, limit=6)["items"]
    elif supplier and sup_stats:
        verdict = "proceed_with_conditions" if (sup_stats["on_time_rate_90d"] or 100) < 75 else "proceed"
        recommendation = (f"{sup_stats['name']} has delivered {sup_stats['on_time_rate_90d']}% of purchase orders on time over 90 days "
                          f"(recent 45 days: {sup_stats['on_time_recent_45d']}%, trend {sup_stats['trend']}), with an average delay of "
                          f"{sup_stats['avg_delay_days_90d']} days and {sup_stats['pos_late_open']} open orders overdue. It supplies {sup_stats['skus_supplied']} SKUs "
                          f"({sup_stats['revenue_dependency_pct']}% of 90-day revenue).")
        facts += [{"label": "On-time rate (90d)", "value": f"{sup_stats['on_time_rate_90d']}%", "evidence": _ev("purchase_orders", "on-time rate", sup_stats["on_time_rate_90d"])},
                  {"label": "Revenue dependency", "value": f"{sup_stats['revenue_dependency_pct']}%", "evidence": _ev("order_items", "share of 90-day revenue", sup_stats["revenue_dependency_pct"])}]
        if (sup_stats["on_time_rate_90d"] or 100) < 75:
            risks.append({"severity": "high", "title": "Delivery reliability", "detail": recommendation})
            alternatives += ["Dual-source the highest-revenue SKUs.", "Add a contractual late-delivery penalty and weekly dispatch confirmations."]
        memory_items = search_memory(conn, entity=("supplier", supplier["id"]), limit=8)["items"] or search_memory(conn, q=supplier["name"].split()[0], limit=8)["items"]
    else:
        missing.append("I could not identify a specific product or supplier in the proposal. Name the SKU/product or supplier so I can retrieve its records.")
        recommendation = "I don't have enough specifics to assess this proposal against the records. " + missing[-1]
        memory_items = search_memory(conn, q=proposal[:120], limit=5)["items"]

    if intent == "promotion":
        uncertainty.append("For promotions, use the Scenario Simulator to estimate uplift from past promotions' measured results.")

    prec = precedents(conn, product, supplier)
    for p in prec:
        if p["type"] == "decision" and p["outcome_status"] == "negative":
            risks.append({"severity": "medium", "title": f"Precedent: {p['title']} ({p['date']})",
                          "detail": "A previous decision on the same " + ("product" if product else "supplier")
                                    + " had a negative outcome: " + (p["actual_outcome"] or "see the decision record") + "."})
    expected = None
    if product and qty:
        expected = (f"If accepted as proposed: ~{with_order['p_any_shortfall']*100:.0f}% probability of a stock shortfall within "
                    f"{horizon or 14} days and ~{with_order['expected_unmet_units']:.0f} units of expected unmet demand "
                    f"(current plan: {base['p_any_shortfall']*100:.0f}%, {base['expected_unmet_units']:.0f} units).")
    elif product:
        expected = f"On the current plan: ~{base['p_any_shortfall']*100:.0f}% probability of a shortfall within {horizon or 14} days."
    follow_up_on = (a + timedelta(days=(horizon or 14))).isoformat() if (product or supplier) else None

    return {"precedents": prec, "expected_outcome": expected, "follow_up_on": follow_up_on,
            "parsed": parsed, "verdict": verdict, "recommendation": recommendation, "risks": risks,
            "alternatives": alternatives, "facts": facts, "memory": memory_items[:8], "uncertainty": uncertainty,
            "missing_information": missing, "as_of": a.isoformat()}


def create_review(conn: Connection, user: dict, proposal: str) -> dict:
    res = analyse(conn, proposal)
    evidence = {"facts": res["facts"], "memory": [m["id"] for m in res["memory"]], "uncertainty": res["uncertainty"],
                "missing_information": res["missing_information"], "alternatives": res["alternatives"], "as_of": res["as_of"],
                "precedents": res["precedents"], "expected_outcome": res["expected_outcome"], "follow_up_on": res["follow_up_on"]}
    r = one(conn, """insert into ss.decision_reviews(created_by, proposal, parsed, evidence, risks, recommendation, verdict)
                     values (cast(:u as uuid), :p, cast(:parsed as jsonb), cast(:ev as jsonb), cast(:risks as jsonb), :rec, :v)
                     returning id, created_at""",
            u=user["id"], p=proposal, parsed=json.dumps(res["parsed"]), ev=json.dumps(evidence, default=str),
            risks=json.dumps(res["risks"]), rec=res["recommendation"], v=res["verdict"])
    return {"id": str(r["id"]), "created_at": r["created_at"].isoformat(), "proposal": proposal, **res}


def get_review(conn: Connection, review_id: str) -> dict | None:
    r = one(conn, """select dr.*, u.display_name created_by_name, f.display_name final_by_name
                     from ss.decision_reviews dr join ss.app_users u on u.id=dr.created_by
                     left join ss.app_users f on f.id=dr.final_decided_by where dr.id = cast(:i as uuid)""", i=review_id)
    if not r:
        return None
    ev = r["evidence"]
    mem = []
    if ev.get("memory"):
        from .memory import fetch_items
        mem = fetch_items(conn, ev["memory"])
    return {
        "id": str(r["id"]), "created_at": r["created_at"].isoformat(), "created_by": r["created_by_name"],
        "proposal": r["proposal"], "parsed": r["parsed"], "verdict": r["verdict"], "recommendation": r["recommendation"],
        "risks": r["risks"], "facts": ev.get("facts", []), "alternatives": ev.get("alternatives", []),
        "uncertainty": ev.get("uncertainty", []), "missing_information": ev.get("missing_information", []),
        "memory": mem, "as_of": ev.get("as_of"),
        "precedents": ev.get("precedents", []), "expected_outcome": ev.get("expected_outcome"),
        "follow_up_on": ev.get("follow_up_on"), "notes": notes(conn, review_id),
        "final_decision": r["final_decision"], "final_note": r["final_note"], "final_decided_by": r["final_by_name"],
        "final_decided_at": r["final_decided_at"].isoformat() if r["final_decided_at"] else None,
        "outcome": r["outcome"], "outcome_recorded_at": r["outcome_recorded_at"].isoformat() if r["outcome_recorded_at"] else None,
    }


def list_reviews(conn: Connection, limit: int = 50) -> list[dict]:
    return [{"id": str(r["id"]), "created_at": r["created_at"].isoformat(), "proposal": r["proposal"], "verdict": r["verdict"],
             "final_decision": r["final_decision"], "created_by": r["display_name"], "outcome": r["outcome"]}
            for r in rows(conn, """select dr.id, dr.created_at, dr.proposal, dr.verdict, dr.final_decision, dr.outcome, u.display_name
                                   from ss.decision_reviews dr join ss.app_users u on u.id=dr.created_by
                                   order by dr.created_at desc limit :l""", l=limit)]


def record_final(conn: Connection, review_id: str, user: dict, decision: str, note: str | None) -> None:
    conn.execute(text("""update ss.decision_reviews set final_decision=:d, final_note=:n, final_decided_by=cast(:u as uuid),
                         final_decided_at=now() where id=cast(:i as uuid) and final_decision is null"""),
                 {"d": decision, "n": note, "u": user["id"], "i": review_id})


def record_outcome(conn: Connection, review_id: str, outcome: str, user: dict | None = None) -> None:
    """The review keeps the latest outcome for quick display; every recorded outcome is also
    appended to ss.decision_review_notes, so earlier versions are never lost."""
    conn.execute(text("update ss.decision_reviews set outcome=:o, outcome_recorded_at=now() where id=cast(:i as uuid)"),
                 {"o": outcome, "i": review_id})
    if user:
        add_note(conn, review_id, user, "outcome", outcome)


def add_note(conn: Connection, review_id: str, user: dict, kind: str, body: str, follow_up_on: date | None = None) -> None:
    conn.execute(text("""insert into ss.decision_review_notes(review_id, author_id, kind, body, follow_up_on)
                         values (cast(:r as uuid), cast(:u as uuid), :k, :b, :f)"""),
                 {"r": review_id, "u": user["id"], "k": kind, "b": body, "f": follow_up_on})


def notes(conn: Connection, review_id: str) -> list[dict]:
    return [{"id": r["id"], "at": r["at"].isoformat(), "author": r["display_name"], "kind": r["kind"], "body": r["body"],
             "follow_up_on": r["follow_up_on"].isoformat() if r["follow_up_on"] else None}
            for r in rows(conn, """select n.*, u.display_name from ss.decision_review_notes n join ss.app_users u on u.id = n.author_id
                                   where n.review_id = cast(:i as uuid) order by n.id""", i=review_id)]


def follow_ups_due(conn: Connection) -> list[dict]:
    """Accepted/modified reviews whose follow-up date has passed and that have no recorded outcome."""
    a = sim(conn)["sim_as_of"]
    out = []
    for r in rows(conn, """select dr.id, dr.proposal, dr.final_decision, dr.evidence->>'follow_up_on' f,
                                  (select n.follow_up_on from ss.decision_review_notes n
                                   where n.review_id = dr.id and n.kind = 'follow_up' order by n.id desc limit 1) latest
                           from ss.decision_reviews dr where dr.final_decision in ('accepted','modified') and dr.outcome is null"""):
        due = r["latest"] or (date.fromisoformat(r["f"]) if r["f"] else None)
        if due and due <= a:
            out.append({"id": str(r["id"]), "proposal": r["proposal"], "final_decision": r["final_decision"],
                        "follow_up_on": due.isoformat()})
    return out

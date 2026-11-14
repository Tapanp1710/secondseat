"""Meetings, decision records, discussions, commitments, incidents and the memory index."""
from __future__ import annotations

import datetime as dt
import json
from collections import defaultdict

import numpy as np

from . import config as C
from .narrative import Ana, emp_e, ent, ev, inr, measure, pct
from .policies import meeting_calendar
from .world import day_ts

D = C.D
IST = C.IST
CLASS_STATUS = {"success": "positive", "partial": "mixed", "failed": "negative", "reversed": "negative", "obsolete": "mixed",
                "unevaluable": "mixed", None: "pending"}
WAR_ROOMS = {
    "hero": (D(2026, 7, 15), 16, "Indigo Ikat stockout war-room", "Inventory", [2, 28, 29, 30, 32, 33, 9, 11]),
    "linen": (D(2026, 8, 28), 15, "Linen overstock: discount decision", "Management", [1, 5, 6, 9, 10, 28, 31]),
    "quality": (D(2026, 9, 3), 12, "XL fit defect: supplier quality review", "Procurement", [32, 34, 40, 19, 28]),
    "release": (D(2026, 9, 17), 18, "Checkout incident review: release r2026.09.08", "Website Operations", [46, 47, 48, 49, 2, 5, 19]),
    "courier": (D(2026, 9, 21), 16, "Courier escalation: delivery performance", "Delivery", [42, 43, 44, 2, 19]),
    "bridge": (D(2026, 9, 9), 11, "Checkout payment failures: incident bridge", "Website Operations", [46, 48, 49, 19, 5]),
    "festive": (D(2026, 9, 28), 11, "Festive readiness review", "Management", [1, 2, 9, 28, 32, 36, 42, 19, 46]),
}


def J(x):
    return json.dumps(x, ensure_ascii=False, default=str)


def build(W, S, R):
    A = Ana(W, S, R)
    rng = np.random.default_rng([W["seed"], 5150])
    T, days, start, as_of = S.T, S.days, S.start, W["as_of"]
    cutoff = R["cutoff"]
    prods = S.prods

    # ───────── meetings ─────────
    meets = []
    for m in meeting_calendar(start, as_of):
        meets.append(dict(key=None, series=m["series"], t=dt.datetime(m["date"].year, m["date"].month, m["date"].day, m["hour"], 0, tzinfo=IST),
                          title=m["title"], dept=m["dept"], att=m["att"], decs=[], date=m["date"]))
    for key, (d, hh, title, dept, att) in WAR_ROOMS.items():
        if start <= d <= as_of:
            meets.append(dict(key=key, series=None, t=dt.datetime(d.year, d.month, d.day, hh, 0, tzinfo=IST), title=title, dept=dept,
                              att=att, decs=[], date=d))
    meets.sort(key=lambda m: (m["t"], m["title"]))
    for k, m in enumerate(meets, 1):
        m["id"] = k
    by_key = {m["key"]: m for m in meets if m["key"]}
    by_series_date = {(m["series"], m["date"]): m for m in meets if m["series"]}

    # ───────── decisions: measure, frame, link ─────────
    decs = S.decisions
    slot = defaultdict(int)
    for d in decs:
        d["dept"] = C.EMP[d["owner"]][3]
        m = None
        if d.get("war_room") and d["war_room"] in by_key:
            m = by_key[d["war_room"]]
        elif (d["series"], d["date"]) in by_series_date:
            m = by_series_date[(d["series"], d["date"])]
        else:
            cands = [x for x in meets if x["dept"] == d["dept"] and abs((x["date"] - d["date"]).days) <= 3 and x["date"] <= d["date"]]
            m = cands[-1] if cands else None
        if m is not None:
            slot[m["id"]] += 1
            d["at"] = m["t"] + dt.timedelta(minutes=15 * slot[m["id"]])
            d["meeting"] = m
            m["decs"].append(d)
        else:
            d["at"] = dt.datetime(d["date"].year, d["date"].month, d["date"].day, 15, int(rng.integers(0, 50)), tzinfo=IST)
            d["meeting"] = None
    decs.sort(key=lambda d: (d["at"], d["key"]))
    for k, d in enumerate(decs, 1):
        d["id"] = k
    key2dec = {d["key"]: d for d in decs}
    for d in decs:
        res = measure(A, d)
        d["res"] = res
        cls = res.get("cls")
        if d.get("reversed_by"):
            cls = "reversed"
            rv = key2dec[d["reversed_by"]]
            res["text"] = (res.get("text") or "") + f" Reversed by decision #{rv['id']} on {rv['date']:%d %b} ({rv['title']})."
            res["review"] = min(res.get("review") or rv["t"], rv["t"])
            res["pending"] = False
        elif d.get("obsolete") or res.get("obsolete"):
            cls = "obsolete"
            res["text"] = d.get("obsolete") or res.get("obsolete")
            res["review"] = d["t"] + 21
            res["pending"] = False
        elif d.get("superseded_by"):
            sp = key2dec[d["superseded_by"]]
            cls = "obsolete"
            res["text"] = f"Superseded by decision #{sp['id']} ({sp['title']}) on {sp['date']:%d %b} before the review date. " + (res.get("text") or "")
            res["review"] = sp["t"]
            res["pending"] = False
        elif res.get("pending"):
            cls = None
        elif d.get("unevaluable") or res.get("unev"):
            cls = "unevaluable"
            res["text"] = (d.get("unevaluable") or res.get("unev")) + (" Measured anyway: " + res["text"] if res.get("text") else "")
            res["review"] = res.get("review") or d["t"] + 28
        elif cls is None:
            cls = "unevaluable"
            res["text"] = (res.get("text") or "") + " The records did not contain enough observations to judge the outcome."
        d["cls"] = cls
        rv_t = res.get("review") if res.get("review") is not None else d["t"] + 28
        d["review_on"] = start + dt.timedelta(days=int(rv_t))
        if cls is not None and d["review_on"] > as_of:
            d["review_on"] = as_of
        d["frame"] = frame(A, d)
    # ───────── decision rows ─────────
    dec_rows = []
    for d in decs:
        f, res = d["frame"], d["res"]
        cls = d["cls"]
        out_at = None
        if cls is not None:
            od = d["review_on"]
            out_at = max(dt.datetime(od.year, od.month, od.day, 12, 0, tzinfo=IST), d["at"] + dt.timedelta(hours=2))
            out_at = min(out_at, cutoff)
        actual = res.get("text") if cls is not None else None
        outcome_ev = [x for x in res.get("evid", []) if x]
        if cls is not None and not outcome_ev:
            outcome_ev = f["evidence"][:2]
        if cls is not None and not outcome_ev:
            outcome_ev = [ev("meetings", d["meeting"]["id"], d["meeting"]["title"])] if d["meeting"] else [ev("employees", d["owner"], C.EMP[d["owner"]][1])]
        lessons = lesson(d, cls)
        details = dict(
            category=d["cat"], problem=f["problem"], evidence=f["evidence"], alternatives=f["alts"], chosen_option=f["chosen"],
            rejected_alternatives=f["rejected"], expected_outcome=f["expected"], expected_financial_impact_inr=f["fin"],
            expected_operational_impact=f["op"], risks=f["risks"], assumptions=f["assumptions"], confidence=f["conf"],
            review_on=d["review_on"].isoformat(), recommended_by=d["rec"], opposed_by=list(d["opp"]),
            outcome_class=cls, outcome_evidence=outcome_ev if cls is not None else [],
            variance=dict(text=actual, **(res.get("var") or {})) if cls is not None else None,
            lessons_learned=lessons)
        ents = f["entities"]
        dec_rows.append((d["id"], d["at"], d["title"], d["dept"], d["owner"], d["meeting"]["id"] if d["meeting"] else None,
                         f["problem"] + " " + f["why"], "; ".join(f["alts"]), J(ents), f["expected"], actual, CLASS_STATUS[cls], out_at,
                         f"decision-log/WW-DEC-{d['id']:04d}", J(details)))
    R["decisions"] = dec_rows

    # ───────── meeting summaries ─────────
    meet_rows = []
    for m in meets:
        summ = meeting_summary(A, m)
        if m["decs"]:
            summ += " Decisions: " + "; ".join(f"#{d['id']} {d['title']}" for d in m["decs"]) + "."
        m["summary"] = summ
        m["source_ref"] = f"minutes/{m['t']:%Y-%m-%d}-{''.join(c if c.isalnum() else '-' for c in m['title'].lower())[:40].strip('-')}"
        meet_rows.append((m["id"], m["t"], m["title"], m["dept"], m["att"], summ, m["source_ref"]))
    R["meetings"] = meet_rows

    # ───────── commitments ─────────
    comms = []
    for d in decs:
        for (desc, owner, due_days) in commit_specs(A, d):
            comms.append(dict(made=d["at"], owner=owner, desc=desc, due=d["date"] + dt.timedelta(days=due_days), dec=d,
                              meeting=d["meeting"], supplier=False, ents=d["frame"]["entities"][:2], fixed=None))
    # supplier commitments: promised dates on purchase orders that slipped or are at risk
    for po in S.pos:
        if po["cancelled"] or po["launch"]:
            continue
        late = po["recv_t"] > po["promised_t"]
        if not late and rng.random() > 0.04:
            continue
        if po["ord_t"] < 0 or po["promised_t"] >= T:
            continue
        sup = C.SUP[po["sup"]]
        made = day_ts(start, po["ord_t"], 12 * 3600)
        due = po["promised"]
        if po["recv_date"] is not None:
            status, res_d = ("done", po["recv_date"]) if po["recv_date"] <= due else ("missed", po["recv_date"])
        else:
            status, res_d = ("missed", None) if due < as_of else ("open", None)
        comms.append(dict(made=made, owner=35 if po["id"] % 2 else 33, desc=f"{sup[2]} to deliver PO-{po['id']:04d} ({po['qty']} units of {prods[po['p']].sku}) by {due:%d %b}",
                          due=due, dec=None, meeting=None, supplier=True, ents=[ent("supplier", sup[0], sup[2]), ent("product", prods[po["p"]].id, prods[po["p"]].name)],
                          fixed=(status, res_d), po=po))
    for c in comms:
        if c["fixed"]:
            c["status"], rd = c["fixed"]
            c["resolved"] = None if rd is None else dt.datetime(rd.year, rd.month, rd.day, 17, 0, tzinfo=IST)
            if c["status"] == "missed" and rd is None:
                c["resolved"] = None
        else:
            if c["due"] > as_of:
                c["status"], c["resolved"] = "open", None
            else:
                u = rng.random()
                if u < 0.72:
                    c["status"] = "done"
                    rd = max(c["made"].date(), c["due"] - dt.timedelta(days=int(rng.integers(0, 5))))
                elif u < 0.88:
                    c["status"] = "missed"
                    rd = min(as_of, c["due"] + dt.timedelta(days=int(rng.integers(1, 7))))
                else:
                    c["status"], rd = "open", None
                # A decision whose outcome was measured was, by definition, implemented and reported: its commitments
                # must agree with that record (the random draws above are still consumed, so every other row is unchanged).
                cls = c["dec"]["cls"] if c["dec"] else None
                if cls in ("success", "partial", "failed", "reversed", "unevaluable"):
                    if c["status"] != "done":
                        c["status"], rd = "done", max(c["made"].date(), c["due"] - dt.timedelta(days=1))
                elif cls == "obsolete" and c["status"] == "open":
                    c["status"], rd = "missed", min(as_of, c["due"] + dt.timedelta(days=3))
                c["resolved"] = None if rd is None else dt.datetime(rd.year, rd.month, rd.day, 17, 0, tzinfo=IST)
        if c["resolved"] is not None:
            c["resolved"] = min(max(c["resolved"], c["made"] + dt.timedelta(hours=2)), cutoff)
        if c["due"] < c["made"].date():
            c["due"] = c["made"].date() + dt.timedelta(days=3)
    comms.sort(key=lambda c: (c["made"], c["desc"]))
    com_rows = []
    for k, c in enumerate(comms, 1):
        c["id"] = k
        dept = C.EMP[c["owner"]][3]
        com_rows.append((k, c["made"], c["owner"], dept, c["desc"], c["due"], c["status"], c["resolved"],
                         c["dec"]["id"] if c["dec"] else None, c["meeting"]["id"] if c["meeting"] else None, J(c["ents"])))
    R["commitments"] = com_rows

    # ───────── incidents ─────────
    R["incidents"], incs = incidents(A, rng, cutoff)
    # ───────── discussions ─────────
    R["discussions"] = discussions(A, rng, decs, meets, incs, comms, cutoff)
    # ───────── promotions outcome ─────────
    prow = []
    for row in R["promotions"]:
        k = row[0] - 1
        pr = S.promos[k]
        txt = None
        if pr["kind"] == "promo" and A.ti(pr["end"]) < T:
            s, e = max(0, A.ti(pr["start"])), A.ti(pr["end"])
            idx = [i for i, p in enumerate(prods) if pr["scope"] is None or p.cat == pr["scope"]]
            pre = max(0, s - 14)
            if s > pre:
                u0 = A.U[idx, pre:s].sum() / (s - pre)
                u1 = A.U[idx, s:e + 1].sum() / (e - s + 1)
                g0 = A.GP[idx, pre:s].sum() / (s - pre)
                g1 = A.GP[idx, s:e + 1].sum() / (e - s + 1)
                n = sum(1 for o in S.orders if o.promo == k and o.final != "cancelled")
                txt = (f"{n} orders used it. Units/day {u0:.1f} -> {u1:.1f} ({pct(u1 / u0 - 1) if u0 else 'n/a'}); "
                       f"gross profit/day {inr(g0)} -> {inr(g1)} ({pct(g1 / g0 - 1) if g0 else 'n/a'}) vs the prior 14 days.")
        elif pr["kind"] in ("coupon", "trade"):
            n = sum(1 for o in S.orders if o.promo == k and o.final != "cancelled")
            txt = f"Used on {n} orders in the period."
        prow.append(row[:9] + (txt,))
    R["promotions"] = prow
    R["memory_items"] = memory(A, decs, meets, comms, incs, cutoff)
    R["ana"] = A
    return R


# ───────────────────────── decision framing ─────────────────────────
def frame(A: Ana, d: dict) -> dict:
    S, t, p_ = A.S, d["t"], d["params"]
    prods = A.prods
    tm = d["tmpl"]
    ents = [d["entity"]] if d.get("entity") else []
    evid, alts, rejected, risks, assumptions = [], [], [], [], []
    fin, conf = None, 0.6
    problem = why = expected = op = chosen = ""
    mt = d["metric"] or {}
    if tm in ("price_up", "price_down", "price_revert"):
        i = p_["pid"]
        p = prods[i]
        _, r28 = A.norm_units(i, t - 28, t)
        cov = float(A.AV[i, t - 1]) / max(r28, 0.1)
        margin = (p_["old"] - p.cost) / p_["old"]
        evid = [ev("products", p.id, p.sku), A.snap(i, t - 1)] + _orders_before(A, i, t, 2)
        if tm == "price_up":
            problem = f"{p.sku} sells {r28:.1f} units/day (top-10 SKU by volume) at INR {p_['old']:,.0f} with a {margin * 100:.0f}% product margin."
            why = "Demand looks strong enough to absorb a modest increase."
            chosen = f"Raise to INR {p_['new']:,.0f}"
            alts = [chosen, "Hold the price", "Raise by INR 200", "Bundle with a second shirt instead"]
            rejected = [dict(option="Raise by INR 200", reason="Too close to the next price band; risk of losing the impulse buyer."),
                        dict(option="Hold the price", reason="Leaves margin on the table while demand is strong.")]
            expected = f"Gross profit/day from {p.sku} up about 6% with units down no more than 8%."
            fin = round(r28 * (p_["new"] - p_["old"]) * 28 * 0.92, 0)
            risks = ["Handloom shoppers are price-sensitive; volume may fall more than expected.", "Competitor parity on marketplaces."]
            assumptions = ["Price elasticity around -1 for this SKU.", "No change in ad spend on the SKU."]
            conf = 0.55
        elif tm == "price_down":
            problem = f"{p.sku} has {int(A.AV[i, t - 1])} units available, about {cov:.0f} days of cover at {r28:.1f} units/day."
            why = "A lower price should move stock faster than a promotion and keeps the listing clean."
            chosen = f"Cut to INR {p_['new']:,.0f}"
            alts = [chosen, "Category promotion instead", "Leave it and stop reordering", "Bundle offer"]
            rejected = [dict(option="Category promotion instead", reason="Would discount healthy SKUs too."),
                        dict(option="Leave it and stop reordering", reason="Ties up working capital for months.")]
            expected = f"Units/day up at least 20% relative to the rest of the catalogue."
            fin = round(-r28 * (p_["old"] - p_["new"]) * 28, 0)
            risks = ["Margin dilution if demand does not respond."]
            assumptions = ["Elastic demand for this design."]
            conf = 0.5
        else:
            problem = f"After the increase, {p.sku}'s share of units fell about {p_['drop'] * 100:.0f}% relative to the catalogue."
            why = "The increase is costing more volume than it adds in margin."
            chosen = f"Revert to INR {p_['new']:,.0f}"
            alts = [chosen, "Keep the higher price for another month"]
            rejected = [dict(option="Keep the higher price for another month", reason="Volume loss is already visible in three weeks of orders.")]
            expected = "Units recover to at least 15% above the post-increase level."
            risks = ["Customers who saw the higher price may wait for a sale."]
            assumptions = ["The fall was price-driven, not seasonal."]
            conf = 0.65
        op = "No operational change."
    elif tm in ("promo",):
        pr = S.promos[p_["promo"]]
        idx = [i for i, p in enumerate(prods) if p.cat == pr["scope"]]
        problem = f"{pr['scope']}: {p_['cover']:.0f} days of stock cover; units {p_['u14']:.0f} in the last 14 days vs {p_['u28']:.0f} in the 14 before."
        why = "A short, category-scoped offer should lift sell-through without discounting the whole site."
        chosen = f"{pr['pct']}% off {pr['scope']} for {(pr['end'] - pr['start']).days + 1} days"
        alts = [chosen, f"{pr['pct'] + 10}% off", "Sitewide sale", "No promotion; push via email only"]
        rejected = [dict(option=f"{pr['pct'] + 10}% off", reason="Contribution margin would fall below the 20% floor set by finance."),
                    dict(option="Sitewide sale", reason="Discounts SKUs that are already selling.")]
        expected = "Category units/day at least 30% above the prior two weeks with gross profit/day not lower than before."
        fin = round(sum(float(A.GP[i, max(0, t - 14):t].sum()) for i in idx) / 14 * 0.1 * ((pr["end"] - pr["start"]).days + 1), 0)
        evid = [ev("promotions", p_["promo"] + 1, pr["code"])] + [A.snap(i, t - 1) for i in idx[:2]]
        risks = ["Pull-forward: sales after the offer may dip.", "Margin erosion if uplift is weak."]
        assumptions = ["Uplift of 30-60% based on earlier category offers."]
        op = "Warehouse to expect higher volume for the category during the offer."
        ents = [ent("category", pr["scope"], pr["scope"]), ent("promotion", p_["promo"] + 1, pr["code"])]
        conf = 0.6
    elif tm in ("safety_up", "trim"):
        i = p_["pid"]
        p = prods[i]
        so = int((A.AV[i, max(0, t - 28):t] <= 0).sum())
        _, r28 = A.norm_units(i, t - 28, t)
        evid = [A.snap(i, t - 1), ev("products", p.id, p.sku)] + _pos_before(A, i, t, 2)
        if tm == "safety_up":
            problem = f"{p.sku} was out of stock on {so} of the last 28 days; demand {r28:.1f} units/day; supplier {C.SUP[S.sup_cur[i]][2]}."
            why = "Stockouts are losing demand; a larger buffer is cheaper than lost sales."
            chosen = "Raise reorder quantity 35% and safety stock by 3 days"
            alts = [chosen, "Expedite current PO only", "Move to another supplier", "Do nothing"]
            rejected = [dict(option="Move to another supplier", reason="No qualified alternate with the same fabric this month."),
                        dict(option="Expedite current PO only", reason="Fixes this cycle, not the pattern.")]
            expected = "Stockout days in the next six weeks at most half of the previous six weeks."
            fin = round(-r28 * 3 * p.cost, 0)
            op = "Higher average stock for the SKU; slightly more warehouse space."
            risks = ["Working capital up", "If the stockouts were supplier delays, buffer may not help."]
            assumptions = ["Supplier lead times stay at their recent average."]
        else:
            problem = f"{p.sku} holds {int(A.AV[i, t - 1])} units, about {p_['cover']:.0f} days of cover at {r28:.1f} units/day."
            why = "Free working capital on a slow mover."
            chosen = "Cut reorder quantity by 30%"
            alts = [chosen, "Markdown", "Stop reordering entirely"]
            rejected = [dict(option="Stop reordering entirely", reason="SKU still sells steadily; delisting would lose loyal buyers.")]
            expected = "Average on-hand down at least 20% with no more than 3 stockout days."
            fin = round(float(A.OH[i, t - 1]) * 0.2 * p.cost, 0)
            op = "Smaller, more frequent POs."
            risks = ["More frequent stockouts if demand picks up."]
            assumptions = ["Demand stays flat."]
        conf = 0.6
    elif tm in ("sup_move", "sup_terms", "quality"):
        if tm == "quality":
            i = S.qsku
            p = prods[i]
            qb = S.qbatch_t or t - 30
            rets = [r for r in A.rets if S.LP[r["li"]] == i and S.vsize[S.LV[r["li"]]] == "XL" and qb <= r["final_t"] < t and r["req_t"] < t]
            problem = (f"{len(rets)} returns of {p.sku} in XL since the batch received on {A.ds(qb)}, most citing size or fit; "
                       f"support tickets describe the XL fitting like an L.")
            why = "The defect is batch- and size-specific, so quarantine and a chargeback contain it without delisting the design."
            chosen = "Quarantine remaining XL units, charge back the supplier, add pre-dispatch fit QC on every inbound batch"
            alts = [chosen, "Delist the SKU", "Keep selling with a size note", "Switch the garment unit"]
            rejected = [dict(option="Keep selling with a size note", reason="Customers buying XL still get the wrong fit."),
                        dict(option="Switch the garment unit", reason="Other sizes and earlier batches are fine; fix the pattern first.")]
            expected = "XL return rate for the SKU back under 10% on deliveries after the quarantine."
            fin = -round(sum(1 for v in p.vids if S.vsize[v] == "XL") * 20 * p.cost, 0)
            evid = [ev("returns", r["id"], f"XL return #{r['id']} ({r['reason']})") for r in rets[:4]] + [A.snap(i, t - 1)]
            op = "XL out of stock until the next batch; QC adds about half a day to inbound processing."
            risks = ["Lost XL sales until restock."]
            assumptions = ["The defect is limited to the one batch."]
            ents = [ent("product", p.id, p.name), ent("supplier", p.sup, C.SUP[p.sup][2])]
            conf = 0.75
        else:
            s = p_.get("sup", p_.get("from"))
            n, ok = p_["n"], p_["ok"]
            rows = [po for po in S.pos if po["sup"] == s and t - 90 <= po["promised_t"] < t and not po["cancelled"] and not po["launch"]]
            evid = [ev("purchase_orders", po["id"], f"PO-{po['id']:04d} promised {po['promised']:%d %b}, " + (f"received {po['recv_date']:%d %b}" if po['recv_date'] and po['recv_t'] < t else "not received by then")) for po in rows[:4]]
            problem = f"{C.SUP[s][2]} delivered {ok} of {n} POs on time in the last 90 days ({ok / max(n, 1) * 100:.0f}%)."
            if tm == "sup_move":
                i = p_["pid"]
                p = prods[i]
                problem += f" {p.sku} depends on it."
                why = f"{C.SUP[p_['to']][2]} has capacity and a better recent record."
                chosen = f"Move {p.sku} to {C.SUP[p_['to']][2]}"
                alts = [chosen, "Keep the current supplier with penalties", "Dual-source 50/50"]
                rejected = [dict(option="Dual-source 50/50", reason="Volumes too small for two minimum order quantities.")]
                expected = "At least 85% of the SKU's POs on time over the next two months."
                ents = [ent("product", p.id, p.name), ent("supplier", p_["to"], C.SUP[p_["to"]][2]), ent("supplier", s, C.SUP[s][2])]
                risks = ["New unit's fit and finish untested at volume.", f"Unit cost factor {C.SUP[p_['to']][11]:.2f}x."]
            else:
                why = "A commercial lever is quicker than re-sourcing."
                chosen = f"Agree {p_['terms']}"
                alts = [chosen, "Move SKUs to an alternate unit", "Accept the delays and hold more stock"]
                rejected = [dict(option="Move SKUs to an alternate unit", reason="Alternate units lack the weaving relationship.")]
                expected = "On-time rate up at least 20 points over the next eight weeks."
                ents = [ent("supplier", s, C.SUP[s][2])]
                risks = ["Supplier may agree and still slip."]
            assumptions = ["The delays are capacity-driven, not raw-material shortages."]
            op = "Procurement to track weekly."
            conf = 0.55
    elif tm in ("hero_expedite", "hero_switch"):
        i = S.hero
        p = prods[i]
        n, ok = 0, 0
        rows = [po for po in S.pos if po["sup"] == 1 and t - 90 <= po["promised_t"] < t and not po["cancelled"]]
        for po in rows:
            n += 1
            ok += int(po["recv_t"] <= po["promised_t"])
        so = int((A.AV[i, max(0, t - 42):t] <= 0).sum())
        lost = float(S.lost[i, max(0, t - 42):t].sum())
        evid = [A.snap(i, t - 1), ev("marketing_campaigns", next(c["id"] for c in S.camps if c["code"] == "IG-INF-IKAT-JUL"), "IG-INF-IKAT-JUL")] + \
               [ev("purchase_orders", po["id"], f"PO-{po['id']:04d} promised {po['promised']:%d %b}") for po in S.pos if po["p"] == i and t - 30 <= po["ord_t"] <= t][:3]
        if tm == "hero_expedite":
            problem = (f"{p.sku} has been at zero availability since {A.ds(int(np.argmax(A.AV[i, :t + 1] <= 0)) if (A.AV[i, :t + 1] <= 0).any() else t)} "
                       f"while the creator campaign drives traffic; {lost:.0f} units of demand lost so far; the July reorder run for this SKU was missed while the planner was on leave.")
            why = f"{C.SUP[1][2]} says the open PO can be expedited; pausing the campaign would waste the creator's fixed fee."
            chosen = "Expedite the open PO and keep the campaign live"
            alts = [chosen, "Pause the campaign until stock lands", "Air-freight a partial lot from an alternate unit"]
            rejected = [dict(option="Pause the campaign until stock lands", reason="Creator fee is sunk; other Ikat SKUs still convert."),
                        dict(option="Air-freight a partial lot from an alternate unit", reason="No alternate has the yardage in stock.")]
            expected = "Back in stock within 7 days."
            op = "Backorders accepted; customers told to expect 10-14 days."
            risks = ["Supplier may not deliver; backorder cancellations."]
            assumptions = [f"{C.SUP[1][2]}'s promise is reliable."]
            conf = 0.45
        else:
            problem = (f"{p.sku} was out of stock {so} of the last 42 days; {lost:.0f} units of demand lost. {C.SUP[1][2]} delivered "
                       f"{ok} of {n} POs on time in the last 90 days.")
            why = f"{C.SUP[2][2]} quotes a 9-day lead and has a strong on-time record; the 9% higher unit cost is less than the margin lost to stockouts."
            chosen = f"Move the hero Ikat SKUs to {C.SUP[2][2]}"
            alts = [chosen, f"Stay with {C.SUP[1][2]} and hold 3 extra weeks of stock", "Dual-source"]
            rejected = [dict(option=f"Stay with {C.SUP[1][2]} and hold 3 extra weeks of stock", reason="Buffer does not fix 10-14 day slips; ties up cash."),
                        dict(option="Dual-source", reason="Ikat yardage allocation would be split; neither unit gets volume.")]
            expected = "At least 85% of hero POs on time and no extended stockouts over the next ten weeks."
            fin = round(-0.09 * p.cost * 5 * 70, 0)
            op = "Faster replenishment (9-day lead)."
            risks = ["Higher unit cost (+9%) erodes margin.", "New unit's Ikat finishing untested."]
            assumptions = ["Ikat yardage supply from the weavers is unchanged."]
            conf = 0.7
            ents = [ent("product", p.id, p.name), ent("supplier", 1, C.SUP[1][2]), ent("supplier", 2, C.SUP[2][2])]
    elif tm == "linen":
        idx = [i for i, p in enumerate(prods) if p.cat == "Linen Shirts"]
        oh = int(A.OH[idx, t - 1].sum())
        r = float(A.U[idx, max(0, t - 28):t].sum()) / 28
        wc = sum(float(A.OH[i, t - 1]) * prods[i].cost for i in idx)
        price = float(np.mean([S.price[i] for i in idx]))
        cost = float(np.mean([prods[i].cost for i in idx]))
        cm = lambda dpc: (price * (1 - dpc) - cost - 62 - 38 - 0.02 * price * (1 - dpc)) / (price * (1 - dpc))
        problem = (f"Linen Shirts hold {oh} units ({inr(wc)} at cost), {oh / max(r, 0.1):.0f} days of cover at {r:.1f} units/day; the summer line stopped selling with the monsoon.")
        why = f"15% keeps contribution margin at {cm(0.15) * 100:.0f}% versus {cm(0.25) * 100:.0f}% at 25%, below the 20% floor."
        chosen = "15% off Linen Shirts for 14 days (1-14 Sep)"
        alts = [chosen, "25% off for three weeks", "Hold until next summer", "Sell the lot to a wholesale buyer at 40% off"]
        rejected = [dict(option="25% off for three weeks", reason=f"Contribution margin falls to {cm(0.25) * 100:.0f}%, below the 20% threshold."),
                    dict(option="Hold until next summer", reason=f"{inr(wc)} of working capital idle for nine months."),
                    dict(option="Sell the lot to a wholesale buyer at 40% off", reason="Undercuts our own channel and the brand.")]
        expected = "Linen units/day up 30%+ during the offer and on-hand down meaningfully, without losing gross profit/day."
        fin = round(wc * 0.15, 0)
        op = "No change."
        risks = ["Uplift may be small in the off-season.", "Customers learn to wait for linen discounts."]
        assumptions = ["Elastic demand at 15%.", "Offer limited to the category."]
        conf = 0.5
        evid = [A.snap(i, t - 1) for i in idx[:3]] + [ev("products", prods[i].id, prods[i].sku) for i in idx[:2]]
        ents = [ent("category", "Linen Shirts", "Linen Shirts"), ent("promotion", p_["promo"] + 1, "LINEN15")]
    elif tm == "budget":
        f = p_["fam"]
        problem = f"{d['entity']['name']}: ROAS {p_['roas']:.2f} over the last 28 days ({inr(p_['rev'])} attributed net sales on {inr(p_['spend'])} spend)."
        sp, rv, n, nn, ids = A.fam_stats(f, t - 28, t)
        if nn:
            problem += f" Cost per new customer {inr(sp / nn)}."
        why = "Move money towards the channels that return the most per rupee." if p_["up"] else "Spend is not paying back at current CPCs."
        chosen = ("Increase" if p_["up"] else "Cut") + " budget by 30%"
        alts = [chosen, "Keep budget flat", "Pause the channel"]
        rejected = [dict(option="Pause the channel", reason="Loses the learning and the brand-term floor."),
                    dict(option="Keep budget flat", reason="Leaves a known gap in efficiency unaddressed.")]
        expected = ("ROAS stays at or above 1.8 while attributed sales grow." if p_["up"] else "ROAS improves at least 10% with the lower spend.")
        fin = round((0.3 if p_["up"] else -0.3) * p_["spend"], 0)
        op = "None."
        risks = ["Diminishing returns at higher spend." if p_["up"] else "Lost volume if the channel was incremental."]
        assumptions = ["Last-touch attribution is directionally right."]
        evid = [ev("marketing_campaigns", x, "campaign") for x in ids[:2]] + [ev("campaign_daily", f"{x}:{A.days[t - 1]}", "spend") for x in ids[:1]
                                                                                 if any(r[0] == x and r[1] == A.days[t - 1] for r in A.R["campaign_daily"])]
        conf = 0.55
    elif tm == "search_cut":
        sp, rv, n, nn, ids = A.fam_stats("PS-SHIRTS", t - 28, t)
        sp0, rv0, n0, nn0, _ = A.fam_stats("PS-SHIRTS", 0, 42)
        problem = (f"Generic shirt search: cost per new customer {inr(sp / max(nn, 1))} in the last 28 days vs {inr(sp0 / max(nn0, 1))} in the first six weeks; "
                   f"ROAS {rv / max(sp, 1):.2f}. CPCs have risen while conversion has stayed flat.")
        why = "Instagram prospecting is acquiring customers more cheaply."
        chosen = "Cut generic search 20-30% and add 25% to Instagram prospecting"
        alts = [chosen, "Keep search and raise bids for the festive season", "Cut search entirely"]
        rejected = [dict(option="Cut search entirely", reason="Search still captures high-intent festive demand."),
                    dict(option="Keep search and raise bids for the festive season", reason="CAC already above target.")]
        expected = "Generic search CAC down at least 15%."
        fin = round(0.3 * sp, 0)
        op = "None."
        risks = ["Festive search demand may be under-served."]
        assumptions = ["Instagram CAC holds at higher spend."]
        conf = 0.6
        evid = [ev("marketing_campaigns", x, "PS-SHIRTS") for x in ids[:2]]
    elif tm == "zone_route":
        problem = f"{p_['zone']} zone: {p_['rate'] * 100:.0f}% of {p_['n']} deliveries late in the last 28 days; {p_['carrier']} was late on {p_['crate'] * 100:.0f}% there."
        why = f"{p_['carrier']} has the best recent record in this zone."
        chosen = f"Route 60% of {p_['zone']} parcels to {p_['carrier']}"
        alts = [chosen, "Keep allocation by price", "Negotiate SLA credits"]
        rejected = [dict(option="Negotiate SLA credits", reason="Credits do not get parcels there on time.")]
        expected = "Zone late-delivery rate down 25%."
        op = "Courier mix change; small cost impact."
        risks = ["The better carrier may degrade with more volume."]
        assumptions = ["Carrier performance persists."]
        v = A.late_rate(t - 28, t, zone=p_["zone"])[2]
        evid = [ev("shipments", x["sid"], f"{x['carrier']} {x['late']}d late") for x in v if x["late"] > 0][:3]
        conf = 0.55
    elif tm == "ekart_shift":
        rb, nb, v = A.late_rate(t - 28, t, carrier=C.DEGRADED_CARRIER)
        r0, n0, _ = A.late_rate(0, A.ti(C.COURIER_DEGRADE), carrier=C.DEGRADED_CARRIER)
        ro, no, _ = A.late_rate(t - 28, t)
        problem = (f"{C.DEGRADED_CARRIER} late-delivery rate {rb * 100:.0f}% over the last 28 days ({nb} deliveries) vs {r0 * 100:.0f}% before mid-August; "
                   f"failed first attempts and RTOs have risen and late-delivery tickets with it.")
        why = "Delhivery and Blue Dart cost more per parcel but are on time; late parcels drive tickets, refunds and lost repeat purchases."
        chosen = f"Cut {C.DEGRADED_CARRIER} to about 7% of volume; move the rest to Delhivery and Blue Dart"
        alts = [chosen, f"Keep {C.DEGRADED_CARRIER} and claim SLA credits", f"Drop {C.DEGRADED_CARRIER} entirely"]
        rejected = [dict(option=f"Keep {C.DEGRADED_CARRIER} and claim SLA credits", reason="Credits don't recover the customer."),
                    dict(option=f"Drop {C.DEGRADED_CARRIER} entirely", reason="It is still the only option in some pin codes.")]
        expected = "Company late-delivery rate down 30% within four weeks."
        fin = -round(no * 0.25 * 20, 0)
        op = "Courier cost per parcel up about INR 10-20 on shifted volume."
        risks = ["Festive volume may overload the other carriers."]
        assumptions = ["Other carriers keep their recent performance."]
        evid = [ev("shipments", x["sid"], f"{x['carrier']} {x['late']}d late") for x in v if x["late"] > 0][:4]
        conf = 0.7
    elif tm in ("release", "release_bad", "rollback", "ux", "ux_app"):
        if tm == "rollback":
            g = A.ti(C.BAD_RELEASE_START.date())
            cb = A.conv[g - 14:g].sum() / max(1, A.chk[g - 14:g].sum())
            cn = A.conv[g + 1:t].sum() / max(1, A.chk[g + 1:t].sum())
            pf = int(A.payfail[g:t].sum())
            problem = (f"Since r2026.09.08 went live checkout conversion fell from {cb * 100:.1f}% to {cn * 100:.1f}% and {pf} payment_failed events were logged; "
                       f"the gateway SDK upgrade in the release breaks UPI collect on some Android browsers.")
            why = "Fixing forward needs the gateway's patch; rolling back restores the old checkout today."
            chosen = "Roll back to the previous checkout"
            alts = [chosen, "Hot-fix forward", "Disable UPI collect only"]
            rejected = [dict(option="Hot-fix forward", reason="Gateway patch not available for 5-7 days."),
                        dict(option="Disable UPI collect only", reason="UPI is over half of prepaid payments.")]
            expected = "Checkout conversion back to its pre-release level (+10% vs the broken period)."
            evid = _web_ev_rel(A, "r2026.09.08", 4)
            conf = 0.85
            risks = ["Loses the redesign's improvements."]
        elif tm == "release_bad":
            problem = "The one-page checkout redesign removes two steps and upgrades the payment gateway SDK."
            why = "Fewer steps should reduce abandonment."
            chosen = "Ship r2026.09.08 on 8 Sep"
            alts = [chosen, "Ship behind a 10% feature flag first", "Wait until after the festive season"]
            rejected = [dict(option="Ship behind a 10% feature flag first", reason="Flagging the payment SDK is not supported by the storefront platform."),
                        dict(option="Wait until after the festive season", reason="Wanted the gain before the festive peak.")]
            expected = "Checkout conversion up about 3%."
            evid = [ev("web_events", r[0], "checkout_started") for r in A.R["web_events"] if r[4] == "checkout_started" and A.ti(r[1].astimezone(IST).date()) == t - 1][:2]
            risks = ["Payment SDK upgrade not tested on all Android browsers (QA flagged)."]
            conf = 0.6
        elif tm == "release":
            problem = f"Release {p_['rel']}: bug fixes and small storefront changes."
            why = "Passed QA regression."
            chosen = f"Ship {p_['rel']}"
            alts = [chosen, "Delay one week"]
            rejected = [dict(option="Delay one week", reason="No blocking issues found.")]
            expected = "No drop in checkout conversion."
            evid = [ev("web_events", r[0], "checkout_started") for r in A.R["web_events"] if r[4] == "checkout_started" and A.ti(r[1].astimezone(IST).date()) == max(0, t - 1)][:2]
            risks = ["Regression in checkout."]
            conf = 0.7
        else:
            problem = d["title"] + ": proposed to reduce friction seen in support tickets and session recordings."
            why = "Low effort; customers ask about it regularly."
            chosen = d["title"]
            alts = [chosen, "Defer"]
            rejected = [dict(option="Defer", reason="Small change with a plausible benefit.")]
            expected = {"size_all": "Size-related returns down 10%.", "payfail": "Failed payment attempts per order down 15%."}.get(p_.get("kind"), "Better conversion.")
            evid = [ev("support_tickets", x["id"], x["cat"]) for x in A.tix if A.ti(x["ts"].astimezone(IST).date()) < t and x["cat"] in ("website_issue", "size_exchange", "payment_problem")][-2:]
            risks = ["Engineering time."]
            conf = 0.5
        op = "Website change."
        assumptions = ["Traffic mix stays similar."]
    elif tm in ("loyalty", "reengage", "winback"):
        if tm == "loyalty":
            chosen = d["title"]
            if p_.get("kind") == "perk":
                coh = p_["cohort"]
                problem = f"{len(coh)} customers in the {d['entity']['name']} segment; their order frequency has been flat."
                evid = [ev("customers", A.S.cust[c]["id"], A.S.cust[c]["code"]) for c in coh[:3]]
                expected = "Orders from the cohort up 10% as a share of all orders."
            else:
                firsts = [o for o in S.orders if t - 30 <= o.t < t and o.first]
                problem = f"{len(firsts)} first-time buyers in the last 30 days; most never place a second order."
                evid = [ev("orders", o.oid, o.no) for o in firsts[:3]]
                expected = "30-day repeat rate of new first-time buyers up 10%."
        else:
            code = "EM-WINBACK-LAPSED" if tm == "winback" else "WA-REENGAGE-90D"
            camp = next(c for c in S.camps if c["code"] == code)
            gap = 45 if tm == "winback" else 90
            lapsed = [i for i in range(len(S.cust)) if not S.cust[i]["wholesale"] and (A.cust_orders_day.get(i) or [-999])[-1] < t - gap and
                      (tm != "winback" or S.cust_spend.get(i, 0) >= 6000)]
            problem = (f"{len(lapsed)} customers have not ordered in {gap}+ days" + (" despite gold/platinum spend levels" if tm == "winback" else "") + ".")
            if tm == "winback":
                hv = [i for i in S.hv_churned][:3]
                evid = [ev("customers", S.cust[i]["id"], S.cust[i]["code"]) for i in hv]
            else:
                evid = [ev("customers", S.cust[i]["id"], S.cust[i]["code"]) for i in lapsed[:3]]
            evid.append(ev("marketing_campaigns", camp["id"], code))
            chosen = f"Run {code}"
            expected = f"At least {d['metric']['target']} attributed orders."
        why = "Retaining existing customers is cheaper than acquiring new ones."
        alts = [chosen, "Blanket discount to all customers", "Do nothing"]
        rejected = [dict(option="Blanket discount to all customers", reason="Gives margin away to customers who would buy anyway.")]
        risks = ["Discount fatigue."]
        assumptions = ["Lapsed customers still read email/WhatsApp."]
        op = "None."
        conf = 0.5
    elif tm in ("discontinue", "printed_exit"):
        pids = p_["pids"]
        names = ", ".join(prods[i].sku for i in pids)
        u = sum(float(A.U[i, max(0, t - 56):t].sum()) for i in pids)
        oh = sum(int(A.OH[i, t - 1]) for i in pids)
        problem = f"{names}: {u:.0f} units sold in 56 days; {oh} units on hand."
        why = "Slow movers consume photography, listing and warehouse effort."
        chosen = "Archive and clear at 30% off"
        alts = [chosen, "Keep listed without reordering", "Donate / write off"]
        rejected = [dict(option="Donate / write off", reason="Stock still has resale value.")]
        expected = "Clear at least half the remaining stock within five weeks."
        fin = round(oh * 0.5 * float(np.mean([S.price[i] for i in pids])), 0)
        evid = [A.snap(i, t - 1) for i in pids[:3]]
        risks = ["Some loyal buyers liked the design."]
        assumptions = ["Clearance price moves the stock."]
        op = "Remove from reorder runs."
        conf = 0.6
    elif tm == "launch":
        i = A.S.pidx[next(p.sku for p in prods if p.id == d["entity"]["id"])]
        p = prods[i]
        catu = sum(float(A.U[j, max(0, t - 28):t].sum()) for j, q in enumerate(prods) if q.cat == p.cat) / 28
        problem = f"{p.cat} sells {catu:.1f} units/day; the range has no {p.sub.lower()} {p.style.lower()} option at this price point (INR {S.base_price[i]:,.0f})."
        why = "Fills a gap in the range for the season."
        chosen = f"Launch {p.sku} on {p_['launch']:%d %b} with an opening buy"
        alts = [chosen, "Launch later", "Test as pre-order"]
        rejected = [dict(option="Test as pre-order", reason="Handloom lead times make pre-orders slow to fulfil.")]
        expected = "35% sell-through of the opening buy in 28 days."
        evid = [ev("products", p.id, p.sku)] + [ev("products", q.id, q.sku) for q in prods if q.cat == p.cat and q.id != p.id][:2]
        risks = ["Cannibalises existing SKUs."]
        assumptions = ["Category demand holds."]
        op = "Photography and listing work."
        conf = 0.5
    elif tm in ("support_hire", "packers", "analyst"):
        n_t = sum(1 for x in A.tix if t - 28 <= A.ti(x["ts"].astimezone(IST).date()) < t)
        if tm == "support_hire":
            problem = f"{n_t} tickets in the last 28 days for six agents; the festive peak usually doubles volume."
            expected = "Median first-response time down 25% during the festive peak."
            fin = -2 * 30000 * 2
            evid = [ev("support_tickets", x["id"], x["cat"]) for x in A.tix if A.ti(x["ts"].astimezone(IST).date()) < t][-3:]
        elif tm == "packers":
            lagd = [o.disp_t - o.ready_t for o in A.ships_all if t - 28 <= o.disp_t < t and o.ready_t is not None]
            problem = f"Average dispatch lag {np.mean(lagd) if lagd else 0:.2f} days; Diwali volumes are forecast at 2x current capacity of about 95 orders/day."
            expected = "Dispatch lag under 1.2 days through the peak."
            fin = -8 * 850 * 40
            evid = [ev("orders", o.oid, o.no) for o in A.ships_all if t - 3 <= o.disp_t < t][:3]
        else:
            problem = "Campaign reporting is manual; ROAS by channel takes two days to compile."
            expected = "Faster, more consistent campaign reporting."
            evid = [ev("marketing_campaigns", c["id"], c["code"]) for c in S.camps[:2]]
        why = "Capacity ahead of demand."
        chosen = d["title"]
        alts = [chosen, "Overtime for existing staff", "Outsource"]
        rejected = [dict(option="Overtime for existing staff", reason="Not sustainable for six weeks.")]
        risks = ["Training time."]
        assumptions = ["Peak volumes as forecast."]
        op = "Headcount change."
        conf = 0.65
    elif tm in ("festive_build",):
        idx = [i for i, p in enumerate(prods) if p.cat == "Kurtas" and S.launch_t[i] < t]
        so = int(sum((A.AV[i, max(0, t - 35):t] <= 0).sum() for i in idx))
        problem = f"Kurtas had {so} stockout SKU-days in the last five weeks; festive demand for kurtas typically doubles in October."
        why = "Kurta suppliers have 16-17 day leads and slip more in the festive season."
        chosen = "1.5x reorder cover and +3 days safety stock on all kurtas"
        alts = [chosen, "Place one large festive buy now", "Keep normal planning"]
        rejected = [dict(option="Place one large festive buy now", reason="Size curve risk; supplier capacity limited.")]
        expected = "Halve kurta stockout SKU-days during the festive window."
        evid = [A.snap(i, t - 1) for i in idx[:3]]
        risks = ["Post-Diwali excess stock."]
        assumptions = ["Suppliers accept larger POs."]
        op = "Higher inbound volumes in late September."
        conf = 0.6
    else:
        problem = d["title"] + "."
        why = "Expected to improve the business."
        chosen = d["title"]
        alts = [chosen, "Do nothing"]
        rejected = [dict(option="Do nothing", reason="Leaves the issue unaddressed.")]
        expected = {"pack_cost": "Packaging cost per order down at least 10%.", "expense_cat": "Spend in the category down 15%.",
                    "courier_cost": "Courier cost per unit down 4%.", "channel_rev": "Wholesale net sales up 25%.",
                    "campaign_family_orders": f"At least {mt.get('target')} orders in the first eight weeks."}.get(mt.get("kind"), "Improvement.")
        if tm == "packaging":
            problem = "Kraft mailers cost about INR 38 per order; compostable bags from a local vendor quote about INR 33.5."
            evid = [ev("expenses", x[1], "packaging") for x in A.exp_rows["packaging"] if x[0] < t][-2:]
            risks = ["Thinner bags may tear in transit."]
        elif tm == "software":
            problem = "Helpdesk, messaging and analytics tools are billed separately with overlapping features."
            evid = [ev("expenses", x[1], "software") for x in A.exp_rows["software"] if x[0] < t][-3:]
            risks = ["Migration effort."]
        elif tm == "cost":
            evid = [ev("expenses", x[1], p_.get("kind")) for x in A.exp_rows.get(p_.get("kind"), []) if x[0] < t][-2:] or \
                   [ev("shipments", A.R["ship_of"][o.oid], "courier cost") for o in A.ships_all if o.ship["disp_t"] < t][-2:]
            risks = ["Service quality may drop."]
        elif tm == "wholesale":
            problem = "Two boutiques have asked for trade terms; wholesale is a small but profitable channel."
            evid = [ev("customers", A.S.cust[i]["id"], A.S.cust[i]["name"]) for i in A.W["wh_ids"][:2]]
            risks = ["Channel conflict with D2C pricing."]
        elif tm == "marketplace_b":
            problem = "Marketplace A brings a steady share of orders; Marketplace B reaches tier-2 shoppers we do not reach."
            evid = [ev("marketing_campaigns", c["id"], c["code"]) for c in S.camps if c["family"] == "MP-ADS-A"][:2]
            risks = ["Commission and returns on marketplaces are higher."]
        assumptions = ["Volumes stay similar."]
        op = "Minor."
        conf = 0.55
    evid = [x for x in evid if x]
    if not evid:
        evid = [ev("meetings", d["meeting"]["id"], d["meeting"]["title"])] if d.get("meeting") else []
    if not ents:
        ents = [ent("department", d["dept"], d["dept"])]
    return dict(problem=problem, why=why, evidence=evid, alts=alts, chosen=chosen, rejected=rejected, expected=expected, fin=fin, op=op,
                risks=risks, assumptions=assumptions, conf=round(float(conf), 2), entities=ents)


def lesson(d, cls):
    if cls is None:
        return None
    tm = d["tmpl"]
    base = {"success": "The approach worked as expected; reuse it for similar cases.",
            "partial": "Direction was right but the effect was smaller than planned; size expectations more conservatively.",
            "failed": "The expected effect did not appear in the records; revisit the assumption before repeating.",
            "reversed": "Reversed once the records showed harm; set a guardrail metric and a review date up front.",
            "obsolete": "Overtaken by later events; decisions on the same entity should be reviewed together.",
            "unevaluable": "Define a measurable success metric and an isolated test window before deciding."}[cls]
    extra = {"hero_switch": " Paying more per unit for a reliable, faster supplier beat holding buffer stock.",
             "hero_expedite": " An expedite promise from a supplier that has been slipping is not a plan.",
             "linen": " Off-season markdowns move units but cost margin; buy summer linen closer to the season.",
             "ekart_shift": " Carrier performance should be reviewed weekly, not after six weeks of complaints.",
             "rollback": " Payment changes need a staged rollout even if the storefront makes it awkward.",
             "release_bad": " The QA concern about Android browsers was right.",
             "quality": " Fit QC on inbound batches catches size-specific defects before customers do.",
             "packaging": " Cheaper packaging raised transit damage; include returns in packaging cost comparisons.",
             "search_cut": " Watch CAC monthly; rising CPCs with flat conversion erode search economics."}.get(tm, "")
    return base + extra


def _orders_before(A, i, t, n):
    out = []
    S = A.S
    for o in reversed(S.orders):
        if o.t >= t:
            continue
        if any(S.LP[li] == i for li in range(o.l0, o.l1)):
            out.append(ev("orders", o.oid, o.no))
            if len(out) >= n:
                break
    return out


def _pos_before(A, i, t, n):
    return [ev("purchase_orders", po["id"], f"PO-{po['id']:04d}") for po in A.S.pos if po["p"] == i and po["ord_t"] < t][-n:]


def _web_ev_rel(A, rel, n):
    return [ev("web_events", r[0], r[4]) for r in A.R["web_events"] if r[10] == rel and r[4] == "payment_failed"][:n]


def commit_specs(A, d):
    tm = d["tmpl"]
    o = d["owner"]
    dept = d["dept"]
    others = [e for e in C.EMP_BY_DEPT[dept] if e != o] or [o]
    a = others[d["id"] % len(others)]
    out = [(f"{C.EMP[a][1]} to implement: {d['title']}", a, 7)]
    if d["cls"] is not None and d["id"] % 2 == 0:
        out.append((f"{C.EMP[d['rec']][1]} to report the measured result of decision #{d['id']} at review", d["rec"], max(10, (d['review_on'] - d['date']).days)))
    if tm in ("hero_switch",):
        out.append(("Procurement to place the next Indigo Ikat PO with the new unit", 33, 3))
    return out


# ───────────────────────── meeting minutes ─────────────────────────
def meeting_summary(A: Ana, m) -> str:
    S = A.S
    t = A.ti(m["date"])
    t0 = max(0, t - 7)
    orders = int(A.orders_day[t0:t].sum())
    rev = float(A.net_day[t0:t].sum())
    prev = float(A.net_day[max(0, t - 14):t0].sum())
    chg = (rev / prev - 1) * 100 if prev else 0.0
    lr, n, _ = A.late_rate(t0, t)
    so = [i for i in range(A.P) if S.launch_t[i] < t and t > 0 and A.AV[i, t - 1] <= 0]
    k = m["series"] or m["key"]
    if t <= 0:
        return "First review of the period; baseline dashboards circulated."
    if k == "wbr" or k == "mbr":
        s = (f"Last 7 days: {orders} orders, {inr(rev)} net sales ({chg:+.0f}% vs the week before). "
             f"Late deliveries {('n/a' if lr is None else f'{lr * 100:.1f}%')} of {n}. {len(so)} SKUs at zero availability"
             + (f" (incl. {', '.join(A.prods[i].sku for i in so[:3])})" if so else "") + ".")
        wk = [float(A.net_day[max(0, t - 7 * (j + 1)):t - 7 * j].sum()) for j in range(4)]
        if wk[0] < wk[1] < wk[2] < wk[3]:
            s += " Net sales have fallen three weeks in a row."
        return s
    if k == "inv" or k == "hero" or k == "festive":
        cov = sorted(((float(A.AV[i, t - 1]) / max(float(A.U[i, max(0, t - 28):t].sum()) / 28, 0.1), A.prods[i].sku) for i in range(A.P)
                      if S.launch_t[i] < t - 28), reverse=True)[:2]
        return (f"{len(so)} SKUs at zero availability; highest cover {', '.join(f'{s_} ({c:.0f} days)' for c, s_ in cov)}. "
                f"{sum(1 for po in S.pos if po['ord_t'] < t and po['recv_t'] >= t and po['promised_t'] < t and not po['cancelled'])} open POs past promised date.")
    if k in ("proc", "quality"):
        r, n_, _ = A.po_ontime(t - 28, t)
        return f"Supplier on-time rate over the last 28 days {('n/a' if r is None else f'{r * 100:.0f}%')} across {n_} POs due."
    if k == "cs":
        tk = [x for x in A.tix if t - 14 <= A.ti(x["ts"].astimezone(IST).date()) < t]
        cats = defaultdict(int)
        for x in tk:
            cats[x["cat"]] += 1
        top = sorted(cats.items(), key=lambda x: -x[1])[:3]
        frt = np.median([x["frt_h"] for x in tk]) if tk else 0
        return f"{len(tk)} tickets in two weeks; top categories {', '.join(f'{c} ({n_})' for c, n_ in top)}; median first response {frt:.1f} h."
    if k in ("web", "release", "bridge"):
        c = A.conv[t0:t].sum() / max(1, A.chk[t0:t].sum())
        return f"Checkout conversion last 7 days {c * 100:.1f}%; {int(A.payfail[t0:t].sum())} payment_failed events."
    if k == "mkt":
        sp = sum(A.spend[j][t0:t].sum() for j in range(len(S.camps)))
        rv = sum(A.att[j][t0:t].sum() for j in range(len(S.camps)))
        return f"Last 7 days: marketing spend {inr(sp)}, attributed net sales {inr(rv)} (blended ROAS {rv / max(sp, 1):.2f})."
    if k == "wh":
        return f"Dispatched {sum(S.disp_count[t0:t])} orders in 7 days; {S.dock_len[t - 1]} waiting at the dock at close yesterday."
    if k == "fin" or k == "linen":
        disc = float(A.disc_day[t0:t].sum())
        gp = float(A.GP[:, t0:t].sum())
        rv = float(A.REV[:, t0:t].sum())
        return f"Last 7 days: retail gross margin {gp / max(rv, 1) * 100:.1f}% after {inr(disc)} of discounts."
    if k in ("del", "courier"):
        parts = []
        for c in C.CARRIERS:
            r, n_, _ = A.late_rate(t - 14, t, carrier=c[0])
            if n_:
                parts.append(f"{c[0]} {r * 100:.0f}% ({n_})")
        return "Late-delivery rate by carrier, last 14 days: " + ", ".join(parts) + "."
    if k == "sales":
        mp = sum(1 for o in S.orders if t0 <= o.t < t and o.chan == "marketplace")
        wh = sum(o.net / 100 for o in S.orders if t - 28 <= o.t < t and o.chan == "wholesale")
        return f"Marketplace orders last 7 days: {mp}; wholesale net sales last 28 days {inr(wh)}."
    return "Standing review."


# ───────────────────────── incidents ─────────────────────────
def incidents(A: Ana, rng, cutoff):
    S, T, start = A.S, A.T, A.start
    prods = A.prods
    incs = []

    def add(t_open, h, t_res, kind, sev, dept, title, desc, root, impact, owner, ents, evid, key=None):
        op = day_ts(start, t_open, h * 3600)
        if op > cutoff:
            return
        res = None if t_res is None else day_ts(start, t_res, 18 * 3600)
        if res is not None and res < op:
            res = op + dt.timedelta(hours=6)
        if res is not None and res > cutoff:
            res = None
        status = "resolved" if res else ("mitigated" if t_res is not None else "open")
        incs.append(dict(op=op, res=res, kind=kind, sev=sev, dept=dept, title=title, desc=desc, root=root, impact=impact, status=status,
                         owner=owner, ents=ents, evid=evid, key=key, t=t_open))
    # stockouts (>= 3 days)
    for e in A.so_eps:
        if e["n"] < 2:
            continue
        i = e["p"]
        p = prods[i]
        sev = "critical" if i == S.hero else ("high" if e["lost"] >= 15 else "medium")
        ongoing = e["te"] >= T - 1
        late_po = [po for po in S.pos if po["p"] == i and po["promised_t"] <= e["te"] and po["recv_t"] > po["promised_t"] and po["recv_t"] >= e["ts"] and not po["cancelled"]]
        root = (f"Open PO-{late_po[0]['id']:04d} from {C.SUP[late_po[0]['sup']][2]} arrived after its promised date" if late_po
                else "Reorder triggered too late for the demand level")
        if i == S.hero:
            root = "Creator campaign demand plus a missed reorder run and a 10-14 day supplier slip"
        add(e["ts"], 9, None if ongoing else e["te"] + 1, "stock", sev, "Inventory", f"Stockout: {p.name} ({p.sku})",
            f"{p.sku} reached zero availability on {A.ds(e['ts'])}" + (" and is still out of stock." if ongoing else f" for {e['n']} days."),
            root, f"{e['lost']:.0f} units of demand lost; backorders accepted for some customers.", 29,
            [ent("product", p.id, p.name)], [A.snap(i, e["ts"])] + [ev("purchase_orders", po["id"], f"PO-{po['id']:04d}") for po in late_po[:2]],
            key=("hero_so" if i == S.hero and A.ds(e["ts"]).endswith("Jul") else None))
    # supplier delays
    for po in S.pos:
        if po["cancelled"] or po["launch"]:
            continue
        dly = (min(po["recv_t"], T - 1) - po["promised_t"])
        if dly >= 2 and po["promised_t"] + 2 < T:
            add(po["promised_t"] + 2, 10, po["recv_t"] if po["recv_t"] <= T - 1 else None, "supplier", "high" if dly >= 10 else "medium", "Procurement",
                f"Supplier delay: PO-{po['id']:04d} ({C.SUP[po['sup']][2]})",
                f"PO-{po['id']:04d} for {po['qty']} units of {prods[po['p']].sku} was promised {po['promised']:%d %b}; " +
                (f"received {po['recv_date']:%d %b} ({dly} days late)." if po["recv_date"] else "still not received."),
                "Supplier capacity / fabric delay", f"Stock cover for {prods[po['p']].sku} reduced.", 33,
                [ent("supplier", po["sup"], C.SUP[po["sup"]][2]), ent("product", prods[po["p"]].id, prods[po["p"]].name)],
                [ev("purchase_orders", po["id"], f"PO-{po['id']:04d}")])
    # courier weeks
    for c in C.CARRIERS:
        for w0 in range(0, T - 7, 7):
            r, n, v = A.late_rate(w0, w0 + 7, carrier=c[0])
            if n >= 15 and r is not None and r >= 0.18:
                add(w0 + 7, 11 if w0 + 7 < T else 11, w0 + 9 if w0 + 9 < T else None, "courier", "high" if r >= 0.3 else "medium", "Delivery",
                    f"{c[0]}: {r * 100:.0f}% late deliveries in the week of {A.days[w0]:%d %b}",
                    f"{sum(1 for x in v if x['late'] > 0)} of {n} {c[0]} deliveries arrived after the promised date.",
                    "Carrier hub congestion and missed first-mile pickups" if c[0] == C.DEGRADED_CARRIER else "Monsoon / festive volume",
                    "Late-delivery tickets and refunds rose.", 43, [ent("carrier", c[0], c[0])],
                    [ev("shipments", x["sid"], f"{x['late']}d late") for x in v if x["late"] > 0][:3])
    # return-to-origin clusters per carrier and fortnight
    for c in C.CARRIERS:
        for w0 in range(0, T - 14, 14):
            rto = [o for o in A.ships_all if o.ship["carrier"] == c[0] and o.ship["rto_t"] is not None and w0 <= o.ship["rto_t"] < w0 + 14]
            if len(rto) >= 3:
                add(w0 + 14, 12, w0 + 16 if w0 + 16 < T else None, "courier", "medium" if len(rto) < 8 else "high", "Delivery",
                    f"{c[0]}: {len(rto)} parcels returned to origin in the fortnight from {A.days[w0]:%d %b}",
                    "Three failed delivery attempts each; parcels sent back to the warehouse.", "Failed attempts (customer unavailable / address issues / COD refusals)",
                    "Lost sales, double courier cost and refunds on prepaid orders.", 44, [ent("carrier", c[0], c[0])],
                    [ev("shipments", A.R["ship_of"][o.oid], f"RTO {o.no}") for o in rto[:3]])
    # release incident
    g = A.ti(C.BAD_RELEASE_START.date())
    if g + 1 < T:
        add(g + 1, 10, A.ti(C.BAD_RELEASE_END.date()) + 1, "website", "critical", "Website Operations", "Checkout payment failures after release r2026.09.08",
            "UPI collect and some card payments fail at the payment step on Android browsers since the 8 Sep release.",
            "Payment gateway SDK upgrade in the release; not covered by the QA browser matrix.",
            "Checkout conversion fell sharply; customers abandoned after repeated payment failures.", 48,
            [ent("release", "r2026.09.08", "r2026.09.08")], _web_ev_rel(A, "r2026.09.08", 3), key="release")
        add(g + 1, 9, A.ti(C.BAD_RELEASE_END.date()) + 1, "payment_gateway", "high", "Finance", "Gateway error spike on UPI collect",
            "Gateway reports error code bursts on UPI collect requests from the new SDK.", "Gateway SDK version incompatibility",
            "Failed payments and retries; some customers paid twice.", 48, [ent("release", "r2026.09.08", "r2026.09.08")],
            [ev("payments", p[0], "failed charge") for p in A.R["payments"] if p[9] == "gateway_error" and A.ti(p[2].astimezone(IST).date()) >= g][:3])
    # duplicate captures (by week)
    dup_w = defaultdict(list)
    for p in A.R["payments"]:
        if p[5] == "duplicate_reversed":
            dup_w[A.ti(p[2].astimezone(IST).date()) // 14].append(p)
    for w, ps in sorted(dup_w.items()):
        if len(ps) >= 2:
            t0 = A.ti(ps[-1][2].astimezone(IST).date())
            add(t0, 18, t0 + 2 if t0 + 2 < T else None, "payment_gateway", "medium", "Finance", f"{len(ps)} duplicate captures in a fortnight",
                f"The gateway captured {len(ps)} orders twice; each duplicate was auto-reversed.", "Gateway retry on timeout",
                "Customer confusion and support tickets.", 6, [ent("department", "Finance", "Finance")],
                [ev("payments", p[0], f"duplicate on order {p[1]}") for p in ps[:3]])
    # quality
    if S.qbatch_t is not None:
        i = S.qsku
        rets = [r for r in A.rets if S.LP[r["li"]] == i and S.vsize[S.LV[r["li"]]] == "XL" and r["defect"]]
        if rets:
            t0 = min(r["req_t"] for r in rets) + 5
            add(t0, 12, A.ti(D(2026, 9, 3)) + 2, "quality", "high", "Procurement", f"Fit defect in XL batch of {prods[i].sku}",
                f"XL units from the batch received {A.ds(S.qbatch_t)} are cut about one size small through the chest and shoulders.",
                f"Pattern grading error at {C.SUP[prods[i].sup][2]} for one batch", "Returns, exchanges and quality tickets.", 34,
                [ent("product", prods[i].id, prods[i].name), ent("supplier", prods[i].sup, C.SUP[prods[i].sup][2])],
                [ev("returns", r["id"], f"return #{r['id']}") for r in rets[:3]], key="quality")
    q_month = defaultdict(list)
    for r in A.rets:
        if r["reason"] == "quality" and not r["defect"]:
            q_month[(C.SUP[S.prods[S.LP[r["li"]]].sup][0], A.days[min(r["req_t"], T - 1)].month)].append(r)
    for (s, mth), rs in sorted(q_month.items()):
        if len(rs) >= 3:
            t0 = max(r["req_t"] for r in rs)
            add(min(t0, T - 1), 15, min(t0 + 6, T + 5), "quality", "low", "Procurement", f"{len(rs)} quality returns from {C.SUP[s][2]} products",
                "Loose threads, colour bleeding or uneven weave reported.", "Finishing checks at the garment unit", "Returns and refunds.", 34,
                [ent("supplier", s, C.SUP[s][2])], [ev("returns", r["id"], f"return #{r['id']}") for r in rs[:3]])
    # warehouse: dispatch backlog and mispicks
    t = 0
    while t < T:
        if S.dock_len[t] >= 60:
            e = t
            while e + 1 < T and S.dock_len[e + 1] >= 60:
                e += 1
            add(t, 18, e + 1 if e + 1 < T else None, "warehouse", "high" if max(S.dock_len[t:e + 1]) > 120 else "medium", "Warehouse",
                "Dispatch backlog at the fulfilment centre", f"Orders waiting for dispatch peaked at {max(S.dock_len[t:e + 1])} between {A.ds(t)} and {A.ds(e)}.",
                "Festive volume above packing capacity", "Later dispatch and more late deliveries.", 36, [ent("department", "Warehouse", "Warehouse")],
                [ev("orders", o.oid, o.no) for o in S.orders if o.ready_t is not None and o.ready_t <= t and (o.disp_t or T) > t][:3])
            t = e + 1
        else:
            t += 1
    wi = defaultdict(list)
    for r in A.rets:
        if r["reason"] == "wrong_item":
            wi[r["req_t"] // 21].append(r)
    for w, rs in sorted(wi.items()):
        if rs:
            t0 = max(r["req_t"] for r in rs)
            add(min(t0, T - 1), 16, min(t0 + 3, T + 5), "warehouse", "low", "Warehouse", f"{len(rs)} wrong-item shipments (mispicks)",
                "Customers received a different design or size than ordered.", "Similar-looking SKUs stored in adjacent bins", "Return shipping cost and tickets.",
                37, [ent("department", "Warehouse", "Warehouse")], [ev("returns", r["id"], f"return #{r['id']}") for r in rs[:3]])
    # customer service SLA days
    per = defaultdict(list)
    for x in A.tix:
        per[A.ti(x["ts"].astimezone(IST).date())].append(x)
    for t0 in sorted(per):
        v = per[t0]
        if len(v) >= 8 and np.median([x["frt_h"] for x in v]) > 5:
            add(t0, 20, t0 + 1, "customer_service", "medium", "Customer Support", f"First-response SLA breached on {A.ds(t0)}",
                f"{len(v)} tickets opened; median first response {np.median([x['frt_h'] for x in v]):.1f} h against a 4 h target.",
                "Ticket volume above agent capacity", "Lower CSAT.", 20, [ent("department", "Customer Support", "Customer Support")],
                [ev("support_tickets", x["id"], x["cat"]) for x in v[:3]])
    # site bugs (cluster)
    bugs = [x for x in A.tix if x["root"] == "site_bug"]
    for k in range(0, len(bugs), 4):
        grp = bugs[k:k + 4]
        if len(grp) >= 2:
            t0 = A.ti(grp[-1]["ts"].astimezone(IST).date())
            add(t0, 19, t0 + 2, "website", "low", "Website Operations", "Minor storefront bugs reported by customers",
                "; ".join(sorted({x["summary"] for x in grp})), "Front-end regressions", "Minor friction.", 47,
                [ent("department", "Website Operations", "Website Operations")], [ev("support_tickets", x["id"], x["cat"]) for x in grp])
    incs.sort(key=lambda x: (x["op"], x["title"]))
    rows = []
    for k, x in enumerate(incs, 1):
        x["id"] = k
        rows.append((k, x["op"], x["res"], x["kind"], x["sev"], x["dept"], x["title"], x["desc"], x["root"], x["impact"], x["status"],
                     x["owner"], J(x["ents"]), J(x["evid"])))
    return rows, incs


# ───────────────────────── discussions ─────────────────────────
def discussions(A: Ana, rng, decs, meets, incs, comms, cutoff):
    S, T, start = A.S, A.T, A.start
    prods = A.prods
    threads = []

    def thread(posts):
        posts = [p for p in posts if p and p["at"] <= cutoff]
        if posts:
            threads.append(posts)

    def P(at, author, channel, subject, body, stance=None, ents=None, evid=None, conf=None, ver="unverified", dec=None, meet=None):
        return dict(at=at, author=author, channel=channel, subject=subject, body=body, stance=stance, ents=ents or [], evid=evid or [],
                    conf=None if conf is None else round(float(conf), 2), ver=ver, dec=dec, meet=meet)

    # 1. decision threads
    for d in decs:
        f = d["frame"]
        cls = d["cls"]
        mid = d["meeting"]["id"] if d["meeting"] else None
        at = d["at"]
        subj = d["title"][:120]
        ch = {"Marketing": "marketing", "Finance": "finance_review", "Inventory": "inventory_planning", "Procurement": "supplier_call",
              "Management": "management", "Website Operations": "incident" if d["tmpl"] in ("rollback",) else "department_update"}.get(d["dept"], "department_update")
        if d["tmpl"] == "linen":
            thread(linen_thread(A, d, P))
            continue
        pred_ok = {"success": "verified", "failed": "contradicted", "reversed": "contradicted"}.get(cls, "unverified")
        opp_ok = {"success": "contradicted", "failed": "verified", "reversed": "verified"}.get(cls, "unverified")
        posts = [P(at - dt.timedelta(hours=3), d["rec"], ch, subj, f"Proposal: {f['chosen']}. {f['problem']}", "proposes", f["entities"], f["evidence"][:3],
                   0.65 + 0.2 * rng.random(), "verified", d["id"], mid),
                 P(at - dt.timedelta(hours=2, minutes=20), d["opp"][0], ch, subj,
                   f"I am not convinced. {f['risks'][0] if f['risks'] else 'The upside looks overstated.'} I'd expect us to miss the target: {f['expected']}",
                   "opposes", f["entities"][:1], [], 0.45 + 0.3 * rng.random(), opp_ok, d["id"], mid)]
        if f["rejected"]:
            r0 = f["rejected"][0]
            posts.append(P(at - dt.timedelta(hours=1, minutes=40), d["rec"], ch, subj, f"We looked at '{r0['option']}': {r0['reason']}", "informs",
                           [], [], 0.7, "unverified", d["id"], mid))
        if rng.random() < 0.9:
            q = [e for e in C.EMP_BY_DEPT["Finance"] if e != d["owner"]][int(rng.integers(3))]
            posts.append(P(at - dt.timedelta(minutes=50), q, ch, subj, f"What is the downside if it doesn't work? Expected impact noted as "
                           f"{inr(f['fin']) if f['fin'] is not None else 'not quantified'}.", "questions", [], [], None, "unverified", d["id"], mid))
        posts.append(P(at - dt.timedelta(minutes=30), [e for e in C.EMP_BY_DEPT[d["dept"]] if e not in (d["owner"], d["rec"])][0]
                       if len(C.EMP_BY_DEPT[d["dept"]]) > 2 else d["owner"], ch, subj,
                       f"Supporting. {f['why']} Expected: {f['expected']}", "supports", f["entities"][:1], f["evidence"][:1], 0.6 + 0.25 * rng.random(),
                       pred_ok, d["id"], mid))
        posts.append(P(at + dt.timedelta(minutes=5), d["owner"], ch, subj, f"Decided: {f['chosen']}. Review on {d['review_on']:%d %b}.",
                       "concludes", f["entities"], [], 0.8, "verified", d["id"], mid))
        if cls is not None and d["res"].get("text"):
            od = d["review_on"]
            posts.append(P(dt.datetime(od.year, od.month, od.day, 18, 0, tzinfo=IST), 7 if d["dept"] != "Finance" else 4, ch, subj,
                           f"Outcome review ({cls}): {d['res']['text']}", "informs", f["entities"], d["res"].get("evid", [])[:3], 0.9, "verified", d["id"], None))
        thread(posts)
    # 2. weekly business reviews with data claims (some contradicted)
    for m in meets:
        if m["series"] != "wbr":
            continue
        t = A.ti(m["date"])
        if t < 7:
            continue
        thread(wbr_thread(A, m, P, rng))
    # 3. department updates
    for m in meets:
        if m["series"] in (None, "wbr", "mbr"):
            continue
        at = m["t"] + dt.timedelta(minutes=5)
        summ = meeting_summary(A, m)
        a1 = m["att"][1 % len(m["att"])]
        a2 = m["att"][2 % len(m["att"])]
        ch = {"inv": "inventory_planning", "proc": "supplier_call", "mkt": "marketing", "fin": "finance_review"}.get(m["series"], "department_update")
        thread([P(at, a1, ch, m["title"], f"Numbers for today: {summ}", "informs", [ent("department", m["dept"], m["dept"])],
                  [ev("meetings", m["id"], m["title"])], 0.9, "verified", None, m["id"]),
                P(at + dt.timedelta(minutes=12), a2, ch, m["title"], rng.choice([
                    "I think next fortnight will be better; the trend is turning.", "We should keep an eye on this before the festive season.",
                    "Feels like the issue is seasonal rather than structural.", "Can we get the same view split by channel next time?"]),
                  rng.choice(["informs", "questions"]), [], [], 0.4 + 0.3 * rng.random(), "unverified", None, m["id"]),
                P(at + dt.timedelta(minutes=20), m["att"][3 % len(m["att"])], ch, m["title"], rng.choice([
                    "Agree with the numbers; the bigger risk is the next two weeks.", "We need supplier dates confirmed before we commit.",
                    "Customers are noticing; tickets on this are up.", "Let's not over-react to one week."]), "informs", [], [], 0.5, "unverified", None, m["id"]),
                P(at + dt.timedelta(minutes=30), m["att"][0], ch, m["title"], "Noted. Actions captured in the commitments register.",
                  "concludes", [], [], None, "verified", None, m["id"])])
    # 4. supplier calls for slipping POs
    for po in S.pos:
        if po["cancelled"] or po["launch"] or po["promised_t"] >= T - 1:
            continue
        if po["recv_t"] <= po["promised_t"]:
            continue
        sup = C.SUP[po["sup"]]
        t1 = po["promised_t"] + 1
        at = day_ts(start, t1, 11 * 3600)
        promise_t = t1 + 3 + int(rng.integers(0, 6))
        prom_d = A.days[min(promise_t, T - 1)] if promise_t < T else start + dt.timedelta(days=promise_t)
        recv = po["recv_t"]
        ver = "verified" if recv <= promise_t else ("contradicted" if recv < T or promise_t <= T - 1 else "unverified")
        if promise_t > T - 1 and recv > T - 1:
            ver = "unverified"
        ents = [ent("supplier", sup[0], sup[2]), ent("product", prods[po["p"]].id, prods[po["p"]].name)]
        e1 = [ev("purchase_orders", po["id"], f"PO-{po['id']:04d}")]
        posts = [P(at, 35 if po["id"] % 2 else 33, "supplier_call", f"PO-{po['id']:04d} status",
                   f"PO-{po['id']:04d} ({po['qty']} units of {prods[po['p']].sku}) was due {po['promised']:%d %b} and has not arrived. Called {sup[2]}.",
                   "informs", ents, e1, 0.95, "verified"),
                 P(at + dt.timedelta(minutes=40), 35 if po["id"] % 2 else 33, "supplier_call", f"PO-{po['id']:04d} status",
                   f"{sup[2]} commits to deliver by {prom_d:%d %b}" + (" and says they are always on time with us." if po["sup"] == 1 and po["promised_t"] > 40 else "."),
                   "informs", ents, e1, 0.6, ver)]
        if recv <= T - 1:
            posts.append(P(day_ts(start, recv, 17 * 3600), 30, "supplier_call", f"PO-{po['id']:04d} status",
                           f"PO-{po['id']:04d} received {A.ds(recv)}, {recv - po['promised_t']} days after the original promise"
                           + (", later than the revised date." if recv > promise_t else "."), "informs", ents, e1, 0.95, "verified"))
        thread(posts)
    # 5. support escalations
    for x in A.tix:
        if x["status"] != "escalated" and not (x["prio"] == "urgent"):
            continue
        at = x["ts"] + dt.timedelta(hours=1)
        dept = x["dept"]
        resp = [e for e in C.EMP_BY_DEPT[dept] if e != C.DEPT_HEAD[dept]] or C.EMP_BY_DEPT[dept]
        e1 = [ev("support_tickets", x["id"], f"ticket {x['id']}")] + ([ev("orders", x["o"].oid, x["o"].no)] if x["o"] else [])
        posts = [P(at, 20, "support_escalation", f"Escalation: ticket {x['id']} ({x['cat']})", f"{x['summary']} Escalating to {dept}.", "informs",
                   [ent("customer", A.S.cust[x["cust"]]["id"], A.S.cust[x["cust"]]["code"])], e1, 0.9, "verified"),
                 P(at + dt.timedelta(hours=3), resp[x["id"] % len(resp)], "support_escalation", f"Escalation: ticket {x['id']} ({x['cat']})",
                   "Looking into it; will update the customer today.", "informs", [], [], 0.6,
                   "verified" if x["resolved"] is not None and x["resolved"] - x["ts"] < dt.timedelta(hours=40) else "contradicted" if x["resolved"] is not None else "unverified")]
        if x["resolved"] is not None:
            posts.append(P(x["resolved"], resp[x["id"] % len(resp)], "support_escalation", f"Escalation: ticket {x['id']} ({x['cat']})",
                           f"Resolved. {x['root'].replace('_', ' ')} confirmed as root cause.", "concludes", [], e1[:1], 0.85, "verified"))
        thread(posts)
    # 6. incidents
    for x in incs:
        at = x["op"]
        e1 = [ev("incidents", x["id"], x["title"])] + x["evid"][:2]
        head = C.DEPT_HEAD[x["dept"]]
        posts = [P(at + dt.timedelta(minutes=10), x["owner"], "incident", x["title"], f"{x['desc']} Impact: {x['impact']}", "informs", x["ents"], e1, 0.9, "verified"),
                 P(at + dt.timedelta(hours=1), head, "incident", x["title"], f"Suspected cause: {x['root']}. Owner {C.EMP[x['owner']][1]}.", "informs",
                   x["ents"], [], 0.6, "verified" if x["status"] == "resolved" else "unverified")]
        if x["res"] is not None:
            posts.append(P(x["res"], x["owner"], "incident", x["title"], "Closed. " + ("Mitigation in place and confirmed in the records." if x["kind"] != "stock" else "Stock received; availability restored."),
                           "concludes", x["ents"], e1[:1], 0.85, "verified"))
        if x.get("key") == "release":
            posts.insert(1, P(at + dt.timedelta(minutes=30), 47, "incident", x["title"], "Could this just be the gateway having a bad day? Our release didn't touch payments logic.",
                              "questions", x["ents"], [], 0.4, "contradicted"))
        thread(posts)
    # 7. campaign reviews
    for k, c in enumerate(S.camps):
        e = A.ti(c["end"])
        if e >= T - 1:
            continue
        sp, rv = float(A.spend[k].sum()), float(A.att[k].sum())
        n, nn = float(A.att_n[k].sum()), float(A.att_new[k].sum())
        cl = float(A.clicks[k].sum())
        if sp <= 0:
            continue
        at = day_ts(start, e + 1, 12 * 3600)
        roas = rv / sp
        body = (f"{c['code']} wrap-up: spend {inr(sp)}, {cl:,.0f} clicks, {n:.0f} attributed orders ({nn:.0f} new customers), net sales {inr(rv)}, ROAS {roas:.2f}"
                + (f", CAC {inr(sp / nn)}" if nn else "") + ".")
        claim = ""
        ver2 = "unverified"
        if c["code"] == "IG-REELS-FESTIVE-TEASER":
            claim, ver2 = "Huge reach and traffic - this is our best festive campaign so far.", "contradicted"
        elif c["code"] == "EM-JAMDANI-HERITAGE":
            claim, ver2 = f"Tiny audience but every order is a premium piece; ROAS {roas:.1f}x.", "verified"
        elif roas < 1.5 and c["mode"] == "inc":
            claim, ver2 = "Below the 1.5x floor; worth revisiting before renewing.", "verified"
        posts = [P(at, c["owner"], "marketing", f"Campaign review: {c['code']}", body, "informs", [ent("campaign", c["id"], c["code"])],
                   [ev("marketing_campaigns", c["id"], c["code"])] + [ev("orders", oid, "attributed order") for oid in A.att_orders[k][:2]], 0.9, "verified")]
        if claim:
            posts.append(P(at + dt.timedelta(minutes=45), c["owner"] if ver2 != "verified" else 7, "marketing", f"Campaign review: {c['code']}", claim,
                           "informs", [ent("campaign", c["id"], c["code"])], [ev("marketing_campaigns", c["id"], c["code"])], 0.7, ver2))
        if True:
            posts.append(P(at + dt.timedelta(hours=2), 7, "marketing", f"Campaign review: {c['code']}",
                           f"Note that last-touch credit flatters warm-audience campaigns; {('new-customer share ' + format(nn / n * 100, '.0f') + '%') if n else 'no orders'}.",
                           "informs", [], [], 0.8, "verified"))
        thread(posts)
    # 8. inventory planning for stockout episodes and finance threads
    for e in A.so_eps:
        if e["n"] < 2 or e["ts"] < 1:
            continue
        i = e["p"]
        p = prods[i]
        at = day_ts(start, e["ts"], 10 * 3600)
        thread([P(at, 29, "inventory_planning", f"{p.sku} out of stock", f"{p.sku} hit zero availability today; {int(S.lost[i, max(0, e['ts'] - 7):e['ts'] + 1].sum())} units of demand unserved in the last week.",
                  "informs", [ent("product", p.id, p.name)], [A.snap(i, e["ts"])], 0.95, "verified"),
                P(at + dt.timedelta(hours=2), 30, "inventory_planning", f"{p.sku} out of stock",
                  f"Next receipt expected in about {max(1, e['n'] - int(rng.integers(0, 4)))} days.", "informs", [ent("product", p.id, p.name)], [], 0.55,
                  "verified" if e["te"] < T - 1 else "unverified")])
    thread(linen_recovery_claim(A, P))
    thread(ekart_claim(A, P))
    rows = []
    threads.sort(key=lambda th: (min(p["at"] for p in th), th[0]["subject"]))
    allp = []
    for k, th in enumerate(threads, 1):
        for p in th:
            p["thread"] = k
            allp.append(p)
    allp.sort(key=lambda p: (p["at"], p["thread"], p["author"]))
    for k, p in enumerate(allp, 1):
        rows.append((k, p["thread"], p["at"], p["author"], C.EMP[p["author"]][3], p["channel"], p["subject"][:200], p["body"], p["stance"],
                     J(p["ents"]), J(p["evid"]), p["conf"], p["ver"], p["dec"], p["meet"]))
    return rows


def wbr_thread(A, m, P, rng):
    S = A.S
    t = A.ti(m["date"])
    at = m["t"]
    wk = [float(A.net_day[max(0, t - 7 * (j + 1)):t - 7 * j].sum()) for j in range(4)]
    posts = [P(at + dt.timedelta(minutes=2), 7, "weekly_review", m["title"], f"Net sales last week {inr(wk[0])} vs {inr(wk[1])} the week before ({(wk[0] / max(wk[1], 1) - 1) * 100:+.0f}%).",
               "informs", [], [ev("meetings", m["id"], m["title"])], 0.95, "verified", None, m["id"])]
    lr, n, v = A.late_rate(t - 7, t)
    if lr is not None:
        posts.append(P(at + dt.timedelta(minutes=8), 42, "weekly_review", m["title"], f"Late deliveries {lr * 100:.1f}% of {n} last week.", "informs",
                       [], [ev("shipments", x["sid"], "late") for x in v if x["late"] > 0][:2], 0.9, "verified", None, m["id"]))
    so = [i for i in range(A.P) if S.launch_t[i] < t and A.AV[i, t - 1] <= 0]
    posts.append(P(at + dt.timedelta(minutes=14), 28, "weekly_review", m["title"], f"{len(so)} SKUs at zero availability.", "informs",
                   [], [A.snap(i, t - 1) for i in so[:2]], 0.9, "verified", None, m["id"]))
    d = m["date"]
    if wk[0] < wk[1] < wk[2] < wk[3] and t > 21:
        mtd = float(A.net_day[A.ti(D(d.year, d.month, 1)) if D(d.year, d.month, 1) >= A.start else 0:t].sum())
        posts.append(P(at + dt.timedelta(minutes=20), 7, "weekly_review", m["title"],
                       f"Flagging: net sales have now fallen three weeks running ({inr(wk[3])} -> {inr(wk[2])} -> {inr(wk[1])} -> {inr(wk[0])}), "
                       f"even though month-to-date ({inr(mtd)}) looks fine because of the strong first week.", "informs", [], [], 0.9, "verified", None, m["id"]))
    if d == D(2026, 8, 10):
        posts.append(P(at + dt.timedelta(minutes=25), 15, "weekly_review", m["title"], "July closed healthy against June, so I don't see a revenue problem.",
                       "opposes", [], [], 0.6, "verified" if A.net_day[A.ti(D(2026, 7, 1)):A.ti(D(2026, 8, 1))].sum() >= A.net_day[A.ti(D(2026, 6, 1)):A.ti(D(2026, 7, 1))].sum() else "contradicted",
                       None, m["id"]))
    if d == D(2026, 7, 20):
        r, n_, rows = A.po_ontime(A.ti(D(2026, 5, 13)), t, sup=1)
        posts.append(P(at + dt.timedelta(minutes=27), 33, "weekly_review", m["title"],
                       f"{C.SUP[1][2]} has always been on time for us; this Ikat delay is a one-off.", "informs", [ent("supplier", 1, C.SUP[1][2])],
                       [ev("purchase_orders", po["id"], f"PO-{po['id']:04d} {po['recv_t'] - po['promised_t']:+d}d") for po in rows if po["recv_t"] > po["promised_t"]][:4],
                       0.7, "contradicted" if r is not None and r < 0.8 else "verified", None, m["id"]))
    posts.append(P(at + dt.timedelta(minutes=40), 1, "weekly_review", m["title"], "Thanks. Owners please update the commitments register.", "concludes",
                   [], [], None, "verified", None, m["id"]))
    return posts


def linen_thread(A, d, P):
    S = A.S
    t = d["t"]
    idx = [i for i, p in enumerate(A.prods) if p.cat == "Linen Shirts"]
    oh = int(A.OH[idx, t - 1].sum())
    r = float(A.U[idx, t - 28:t].sum()) / 28
    price = float(np.mean([S.price[i] for i in idx]))
    cost = float(np.mean([A.prods[i].cost for i in idx]))
    cm = lambda dpc: (price * (1 - dpc) - cost - 62 - 38 - 0.02 * price * (1 - dpc)) / (price * (1 - dpc))
    mid = d["meeting"]["id"] if d["meeting"] else None
    at = d["at"]
    subj = "Linen overstock: discount proposal"
    ents = [ent("category", "Linen Shirts", "Linen Shirts")]
    snaps = [A.snap(i, t - 1) for i in idx[:3]]
    res = d["res"]
    var = res.get("var") or {}
    posts = [
        P(at - dt.timedelta(days=2, hours=-2), 10, "management", subj,
          f"Proposal: 25% off all Linen Shirts for three weeks. We are sitting on {oh} linen units and they are barely moving ({r:.1f}/day).",
          "proposes", ents, snaps, 0.7, "verified", d["id"], mid),
        P(at - dt.timedelta(days=2, hours=-4), 6, "finance_review", subj,
          f"At 25% off, contribution margin after courier, packaging and gateway falls to about {cm(0.25) * 100:.0f}%, below our 20% floor. "
          f"At 15% it is about {cm(0.15) * 100:.0f}%.", "opposes", ents, [ev("products", A.prods[i].id, A.prods[i].sku) for i in idx[:2]], 0.85, "verified", d["id"], mid),
        P(at - dt.timedelta(days=1, hours=-1), 28, "inventory_planning", subj,
          f"Confirming the overstock: {oh} units on hand = {oh / max(r, 0.1):.0f} days of cover; no linen POs since June.", "supports", ents, snaps, 0.95, "verified", d["id"], mid),
        P(at - dt.timedelta(hours=1), 10, "management", subj, "A 15% offer won't move off-season linen. It needs 25% to work.", "opposes", ents, [], 0.55,
          "contradicted" if (var.get("actual") or 0) >= 0.3 else "verified", d["id"], mid),
        P(at, 1, "management", subj, "Approved: 15% on Linen Shirts for 1-14 September only (LINEN15). Finance to measure the result after it ends.",
          "concludes", ents + [ent("promotion", d["params"]["promo"] + 1, "LINEN15")], [ev("promotions", d["params"]["promo"] + 1, "LINEN15")], 0.8, "verified", d["id"], mid),
    ]
    if d["cls"] is not None:
        od = d["review_on"]
        posts.append(P(dt.datetime(od.year, od.month, od.day, 17, 0, tzinfo=IST), 7, "finance_review", subj, f"Measured outcome: {res['text']}",
                       "informs", ents, res.get("evid", [])[:3], 0.95, "verified", d["id"], None))
    return posts


def linen_recovery_claim(A, P):
    t = A.ti(C.WHOLESALE_SPIKE) + 2
    if t >= A.T:
        return []
    idx = [i for i, p in enumerate(A.prods) if p.cat == "Linen Shirts"]
    tot = float(A.U[idx, t - 7:t].sum() + A.Uw[idx, t - 7:t].sum())
    prev = float(A.U[idx, t - 14:t - 7].sum() + A.Uw[idx, t - 14:t - 7].sum())
    ret = float(A.U[idx, t - 7:t].sum())
    retp = float(A.U[idx, t - 14:t - 7].sum())
    wh = [o for o in A.S.orders if o.wholesale and o.t == A.ti(C.WHOLESALE_SPIKE)]
    at = day_ts(A.start, t, 11 * 3600)
    s = "Linen demand"
    return [P(at, 15, "management", s, f"Linen is recovering: {tot:.0f} units last week vs {prev:.0f} the week before.", "informs",
              [ent("category", "Linen Shirts", "Linen Shirts")], [], 0.6, "contradicted"),
            P(at + dt.timedelta(hours=1), 31, "management", s,
              f"That is one wholesale order ({wh[0].no if wh else 'n/a'}). Retail linen units were {ret:.0f} vs {retp:.0f}; no recovery.", "opposes",
              [ent("category", "Linen Shirts", "Linen Shirts")], [ev("orders", o.oid, o.no) for o in wh[:1]], 0.9, "verified")]


def ekart_claim(A, P):
    t = A.ti(D(2026, 8, 31))
    if t >= A.T:
        return []
    r, n, v = A.late_rate(t - 14, t, carrier=C.DEGRADED_CARRIER)
    r2, n2, _ = A.late_rate(t, t + 28, carrier=C.DEGRADED_CARRIER)
    at = day_ts(A.start, t, 12 * 3600)
    s = f"{C.DEGRADED_CARRIER} delays"
    return [P(at, 43, "department_update", s, f"{C.DEGRADED_CARRIER} late rate {r * 100:.0f}% over two weeks; it's the monsoon, it will normalise within a week.",
              "informs", [ent("carrier", C.DEGRADED_CARRIER, C.DEGRADED_CARRIER)], [ev("shipments", x["sid"], "late") for x in v if x["late"]][:2], 0.6,
              "contradicted" if r2 is not None and r2 > 0.2 else "verified"),
            P(at + dt.timedelta(hours=2), 44, "department_update", s, "Other carriers on the same lanes are on time, so it is not just the weather.", "opposes",
              [ent("carrier", C.DEGRADED_CARRIER, C.DEGRADED_CARRIER)], [], 0.75, "verified")]


# ───────────────────────── memory index ─────────────────────────
def memory(A, decs, meets, comms, incs, cutoff):
    S = A.S
    items = []

    def add(id_, kind, ts, dept, title, desc, ents, evid, outcome, st, sid):
        items.append((id_, kind, min(ts, cutoff), dept, title[:200], desc, J(ents), J(evid), outcome, st, str(sid)))
    for m in meets:
        ents = [emp_e(i) for i in m["att"][:5]]
        for d in m["decs"]:
            ents += d["frame"]["entities"][:1]
        add(f"meeting:{m['id']}", "meeting", m["t"], m["dept"], m["title"], m["summary"], ents, [ev("meetings", m["id"], m["title"])], None, "meetings", m["id"])
    for d in decs:
        f = d["frame"]
        desc = f"{f['problem']} {f['why']} Chosen: {f['chosen']}. Alternatives: {'; '.join(f['alts'][1:])}. Expected: {f['expected']}"
        out = f"[{d['cls']}] {d['res'].get('text')}" if d["cls"] else "[pending] Outcome not yet measurable."
        add(f"decision:{d['id']}", "decision", d["at"], d["dept"], d["title"], desc, f["entities"] + [emp_e(d["owner"])], f["evidence"], out, "decisions", d["id"])
    for c in comms:
        kind = "supplier_commitment" if c["supplier"] else "commitment"
        out = {"done": "Done.", "missed": "Missed.", "open": "Open."}[c["status"]]
        evd = [ev("purchase_orders", c["po"]["id"], f"PO-{c['po']['id']:04d}")] if c.get("po") else ([ev("decisions", c["dec"]["id"], c["dec"]["title"])] if c["dec"] else [])
        add(f"{kind}:{c['id']}", kind, c["made"], C.EMP[c["owner"]][3], c["desc"][:140], f"{c['desc']}. Owner {C.EMP[c['owner']][1]}; due {c['due']:%d %b %Y}.",
            c["ents"] + [emp_e(c["owner"])], evd, out, "commitments", c["id"])
    for x in incs:
        if x["sev"] in ("high", "critical") or x.get("key"):
            add(f"event:incident-{x['id']}", "event", x["op"], x["dept"], x["title"], f"{x['desc']} Root cause: {x['root']}. Impact: {x['impact']}",
                x["ents"], [ev("incidents", x["id"], x["title"])] + x["evid"][:2], f"Incident {x['status']}.", "incidents", x["id"])
    for x in A.tix:
        if x["status"] == "escalated" or x["prio"] == "urgent":
            if x["id"] % 3 == 0:
                add(f"escalation:{x['id']}", "escalation", x["ts"], x["dept"], f"Escalated ticket {x['id']}: {x['cat'].replace('_', ' ')}",
                    f"{x['summary']} Priority {x['prio']}.", [ent("customer", S.cust[x["cust"]]["id"], S.cust[x["cust"]]["code"])],
                    [ev("support_tickets", x["id"], f"ticket {x['id']}")], f"Ticket {x['status']}.", "support_tickets", x["id"])
    # high-value customers who went quiet
    hv = [i for i in S.hv_churned if A.cust_orders_day.get(i)]
    if hv:
        last = max(A.cust_orders_day[i][-1] for i in hv)
        add("event:hv-lapse", "event", day_ts(A.start, min(A.T - 1, last + 21), 10 * 3600), "Marketing", "High-value customers going quiet",
            f"{len(hv)} customers with the highest spend in the period have not ordered since mid-September (detectable in customer_metrics: high net_sales, last_order_at before 25 Sep).",
            [ent("segment", "high_value", "High-value customers")], [ev("customers", S.cust[i]["id"], S.cust[i]["code"]) for i in hv[:4]], None, "customers", "hv-lapse")
    objs = [
        (D(2026, 4, 1), "Q1 FY27", 2, "Keep late deliveries under 10%", "Delivery promise kept on at least 90% of parcels."),
        (D(2026, 4, 1), "Q1 FY27", 5, "Hold retail gross margin above 50% after discounts", "Discount discipline."),
        (D(2026, 4, 1), "Q1 FY27", 9, "Blended ROAS of at least 2.0", "Marketing efficiency."),
        (D(2026, 7, 1), "Q2 FY27", 28, "Cut stockout SKU-days by 25%", "Earlier reorders and supplier discipline."),
        (D(2026, 7, 1), "Q2 FY27", 32, "Every garment unit at 85% on-time", "Supplier scorecards."),
        (D(2026, 7, 1), "Q2 FY27", 19, "Median first response under 4 hours", "Support staffing."),
        (D(2026, 10, 1), "Q3 FY27", 1, "Grow festive net sales 40% over September", "Navratri and Diwali."),
        (D(2026, 10, 1), "Q3 FY27", 46, "No checkout incident in the festive season", "Release freeze from 20 October."),
        (D(2026, 10, 1), "Q3 FY27", 12, "Re-activate lapsed high-value customers", "Win-back programme."),
    ]
    for k, (d0, q, own, title, desc) in enumerate(objs, 1):
        ts = dt.datetime(max(d0, A.start).year, max(d0, A.start).month, max(d0, A.start).day, 10, 0, tzinfo=IST)
        add(f"objective:{k}", "objective", ts, C.EMP[own][3], f"{q} objective: {title}", f"{desc} Owner: {C.EMP[own][1]}.", [emp_e(own)], [], None, "objectives", f"{q}-O{k}")
    seen, out = set(), []
    for it in items:
        if it[0] not in seen:
            seen.add(it[0])
            out.append(it)
    return out

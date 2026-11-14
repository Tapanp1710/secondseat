"""Decision intelligence beyond stock and suppliers.

Each analyser answers one category of business decision from the records that actually exist
(orders, customers, employees, commitments, promotions, returns, tickets, suppliers). Every figure is
computed here with SQL or arithmetic; nothing is estimated by a language model. When the records cannot
answer the question (salaries, ad performance, rent, opex), the analyser says exactly what is missing and
does not recommend with false confidence.

Each fact carries ``basis``: record (read from the database), calculation (arithmetic on records or on a
user-stated figure), simulation (Monte Carlo / scenario model) or user_claim.
"""
from __future__ import annotations

import re
from datetime import timedelta

from sqlalchemy.engine import Connection

from ..db import one, rows
from . import scenarios as _scn
from .memory import search_memory
from .ops import ist, sales_window, sim, suppliers

CATEGORIES = {
    "hiring": r"\b(hire|hiring|recruit|headcount|new (staff|employee|agent|person|people)|add(ing)? (staff|agents?|people))\b",
    "marketing_spend": r"\b(marketing|ad spend|advertis\w*|campaign|influencer|paid (social|search)|performance marketing)\b",
    "retention": r"\b(retention|churn|loyalty|repeat (customers?|purchase)|win[- ]back|retain)\b",
    "expansion": r"\b(expand|expansion|new (city|market|region|state|store|channel)|open (a |an )?(store|outlet|warehouse)|enter (the )?\w+ market)\b",
    "product_launch": r"\b(launch|new (product|line|collection|range|sku)|introduce)\b",
    "pricing": r"\b(raise|increase|cut|lower|reduce|change)\b(?:\s+[a-z-]+){0,3}\s+prices?\b|\bpric(e|ing) (increase|rise|cut|change)\b|\breprice\b",
    "cost_control": r"\b(cut|reduce|control|lower) (our )?(costs?|spend\w*|expenses?|overheads?)\b|\bcost[- ](cutting|control|saving)\b|\bbudget\b|\ballocat\w+\b|\binvest\w*\b",
    "vendor_selection": r"\b(which|best|choose|select|pick) (a |the )?(supplier|vendor|manufacturer)s?\b|\bvendor selection\b",
}
LABEL = {"hiring": "Hiring and workforce", "marketing_spend": "Marketing spend", "retention": "Customer retention",
         "expansion": "Expansion", "product_launch": "Product launch", "pricing": "Pricing",
         "cost_control": "Cost control and allocation", "vendor_selection": "Vendor selection"}


def classify(text: str) -> str | None:
    t = text.lower()
    for k in ("pricing", "vendor_selection", "hiring", "retention", "expansion", "product_launch", "marketing_spend", "cost_control"):
        if re.search(CATEGORIES[k], t):
            return k
    return None


def parse_inr(text: str) -> float | None:
    """₹5 lakh, Rs 2.5 crore, INR 300000, 50k → rupees. None if no amount is stated."""
    t = text.lower().replace(",", "")
    m = re.search(r"(?:₹|rs\.?|inr)\s*(\d+(?:\.\d+)?)\s*(lakhs?|lacs?|l\b|crores?|cr\b|k\b|thousand)?", t) or \
        re.search(r"(\d+(?:\.\d+)?)\s*(lakhs?|lacs?|crores?|cr\b)", t)
    if not m:
        return None
    v = float(m.group(1))
    unit = (m.group(2) or "").strip()
    mult = 1e5 if unit.startswith(("lakh", "lac", "l")) else 1e7 if unit.startswith(("crore", "cr")) else 1e3 if unit in ("k", "thousand") else 1
    return v * mult


def _f(label, value, table, basis="record", detail=None, id_=None):
    ev = {"table": table, "label": detail or label, "value": value}
    if id_ is not None:
        ev["id"] = id_
    return {"label": label, "value": value, "basis": basis, "evidence": ev}


def _inr(v: float) -> str:
    return f"₹{v:,.0f}"


def _windows(conn):
    a = sim(conn)["sim_as_of"]
    return a, sales_window(conn, a - timedelta(days=89), a), sales_window(conn, a - timedelta(days=179), a - timedelta(days=90))


def _growth(cur, prev):
    return (cur / prev - 1) * 100 if prev else None


def _departments(conn):
    return [r["department"] for r in rows(conn, "select distinct department from ss.employees order by 1")]


def _find_department(conn, t: str) -> str | None:
    t = t.lower()
    alias = {"customer support": "Customer Experience", "support": "Customer Experience", "cx": "Customer Experience",
             "warehouse": "Operations", "logistics": "Supply Chain", "procurement": "Supply Chain", "buying": "Merchandising",
             "accounts": "Finance", "sales": "Marketing"}
    for d in _departments(conn):
        if d.lower() in t:
            return d
    for k, d in alias.items():
        if re.search(rf"\b{k}\b", t):
            return d
    return None


# ───────────────────────── analysers ─────────────────────────

def hiring(conn: Connection, text: str, ctx: dict) -> dict:
    a = sim(conn)["sim_as_of"]
    dept = _find_department(conn, text)
    facts, risks, missing = [], [], ["Salary and on-boarding cost per hire (no payroll data is recorded).",
                                     "Hiring lead time and the budget available."]
    if not dept:
        missing.insert(0, "Which department the hire is for.")
    head = one(conn, "select count(*) n from ss.employees where (cast(:d as text) is null or department = :d)", d=dept)["n"]
    facts.append(_f(f"Current headcount{' in ' + dept if dept else ''}", head, "employees"))
    c = one(conn, """select count(*) filter (where status='open') open_n,
                            count(*) filter (where status='open' and due_on < :a) overdue,
                            count(*) filter (where status='missed') missed
                     from ss.commitments where (cast(:d as text) is null or department = :d)""", d=dept, a=a)
    facts.append(_f("Open commitments (overdue)", f"{c['open_n']} ({c['overdue']})", "commitments"))
    signal_up = False
    if dept in (None, "Customer Experience"):
        w = one(conn, f"""select count(*) filter (where {ist('opened_at')} > cast(:a as date) - 28)::float8 recent,
                                 count(*) filter (where {ist('opened_at')} between cast(:a as date) - 84 and cast(:a as date) - 57)::float8 prior,
                                 avg(extract(epoch from resolved_at - opened_at)/3600) filter (where {ist('opened_at')} > cast(:a as date) - 28) hrs
                          from ss.support_tickets where opened_at >= cast(:a as date) - 90""", a=a)
        g = _growth(w["recent"], w["prior"])
        facts.append(_f("Support tickets, last 28 days vs the same span 8 weeks earlier",
                        f"{w['recent']:.0f} vs {w['prior']:.0f}" + (f" ({g:+.0f}%)" if g is not None else ""), "support_tickets"))
        if w["hrs"] is not None:
            facts.append(_f("Average resolution time, last 28 days (hours)", round(float(w["hrs"]), 1), "support_tickets"))
        if head:
            facts.append(_f("Tickets per Customer Experience employee, last 28 days", round(w["recent"] / max(head, 1), 1), "support_tickets",
                            basis="calculation"))
        signal_up = signal_up or (g is not None and g > 15)
    if dept in (None, "Operations", "Supply Chain"):
        o = one(conn, f"""select count(*) filter (where {ist('placed_at')} > cast(:a as date) - 28)::float8 recent,
                                 count(*) filter (where {ist('placed_at')} between cast(:a as date) - 84 and cast(:a as date) - 57)::float8 prior
                          from ss.orders where placed_at >= cast(:a as date) - 90""", a=a)
        g = _growth(o["recent"], o["prior"])
        facts.append(_f("Orders, last 28 days vs the same span 8 weeks earlier", f"{o['recent']:.0f} vs {o['prior']:.0f}"
                        + (f" ({g:+.0f}%)" if g is not None else ""), "orders"))
        signal_up = signal_up or (g is not None and g > 15)
    if c["overdue"] >= 3:
        risks.append({"severity": "medium", "title": "Overdue commitments",
                      "detail": f"{c['overdue']} commitments{' in ' + dept if dept else ''} are past due — a capacity or prioritisation signal."})
        signal_up = True
    verdict = "proceed_with_conditions" if (signal_up and dept) else "insufficient_information"
    rec = ((f"The records show rising workload or slipping commitments in {dept}, which supports a case for more capacity. "
            "They cannot show whether a hire pays back: salary, on-boarding cost and productivity are not recorded. "
            "Confirm the budget and consider a fixed-term or part-time role first.") if verdict == "proceed_with_conditions" else
           ("The records do not show a clear workload increase" + (f" in {dept}" if dept else "") +
            ", and cost data is not recorded, so there is not enough evidence to recommend a hire."))
    return {"verdict": verdict, "recommendation": rec, "facts": facts, "risks": risks, "missing": missing, "options": [],
            "alternatives": ["Re-assign overdue commitments or close those that are no longer needed before adding headcount.",
                             "Measure a 4-week workload baseline per person, then decide."],
            "uncertainty": ["Workload proxies (tickets, orders, commitments) are not a direct measure of staff capacity."],
            "memory_q": f"{dept or ''} hiring workload".strip()}


def marketing_spend(conn: Connection, text: str, ctx: dict) -> dict:
    a, cur, prev = _windows(conn)
    spend = parse_inr(text)
    gm = cur["gross_margin_pct"]
    past = [p for p in _scn.promotions_performance(conn) if p["uplift_pct"] is not None and p["ends_on"] <= a.isoformat()]
    facts = [_f("Revenue, last 90 days", _inr(cur["revenue"]), "orders"),
             _f("Revenue growth vs the previous 90 days", f"{_growth(cur['revenue'], prev['revenue']):+.1f}%" if prev["revenue"] else "n/a",
                "orders", basis="calculation"),
             _f("Gross margin, last 90 days", f"{gm}%", "order_items")]
    if past:
        med = sorted(p["uplift_pct"] for p in past)[len(past) // 2]
        facts.append(_f("Median unit uplift of completed promotions", f"{med:+.0f}% ({len(past)} promotions)", "promotions", basis="calculation"))
    missing = ["Expected reach, click-through and conversion of the campaign (no advertising performance data is recorded)."]
    options, risks = [], []
    if spend:
        breakeven = spend / (gm / 100) if gm > 0 else None
        facts.append(_f("Stated campaign spend", _inr(spend), "proposal", basis="user_claim"))
        if breakeven:
            share = breakeven / cur["revenue"] * 100 if cur["revenue"] else None
            facts.append(_f("Extra revenue needed just to recover the spend (spend ÷ gross margin)", _inr(breakeven), "order_items",
                            basis="calculation"))
            if share is not None:
                facts.append(_f("…as a share of the last 90 days' revenue", f"{share:.1f}%", "orders", basis="calculation"))
                if share > 10:
                    risks.append({"severity": "high", "title": "High break-even bar",
                                  "detail": f"The campaign must add {share:.0f}% of a quarter's revenue just to break even."})
            options = [{"label": "Spend as proposed", "spend_inr": spend, "breakeven_revenue_inr": round(breakeven)},
                       {"label": "Pilot at a quarter of the spend", "spend_inr": spend / 4, "breakeven_revenue_inr": round(breakeven / 4)},
                       {"label": "No campaign", "spend_inr": 0, "breakeven_revenue_inr": 0}]
            for o in options:
                o["recommended"] = o["label"].startswith("Pilot")
    else:
        missing.insert(0, "The amount to be spent.")
    verdict = "proceed_with_conditions" if spend else "insufficient_information"
    rec = ((f"At a {gm}% gross margin, {_inr(spend)} of spend needs about {_inr(spend / (gm / 100))} of extra revenue to break even. "
            "There is no campaign-performance history in the records to show it would achieve that, so run a smaller, measurable pilot "
            "first and record the result.") if spend and gm > 0 else
           "State the amount and goal of the spend. The records hold no advertising performance data, so any return estimate would be a guess.")
    return {"verdict": verdict, "recommendation": rec, "facts": facts, "risks": risks, "missing": missing, "options": options,
            "alternatives": ["Use a time-boxed promotion instead (its effect is measurable from order data)."],
            "uncertainty": ["Promotion uplift is a proxy for marketing response; paid media can behave differently."],
            "memory_q": "marketing campaign promotion"}


def retention(conn: Connection, text: str, ctx: dict) -> dict:
    a, cur, prev = _windows(conn)
    r = one(conn, f"""with c as (select customer_id, count(*) n from ss.orders where status <> 'cancelled'
                                 and {ist('placed_at')} > cast(:a as date) - 180 group by 1)
                      select count(*) buyers, count(*) filter (where n >= 2) repeat_buyers from c""", a=a)
    rr = r["repeat_buyers"] / r["buyers"] * 100 if r["buyers"] else 0
    seg = rows(conn, f"""select cu.segment, count(distinct o.customer_id) buyers, sum(o.net_amount)::float8 rev
                         from ss.orders o join ss.customers cu on cu.id = o.customer_id
                         where o.status <> 'cancelled' and {ist('o.placed_at')} > cast(:a as date) - 90 group by 1 order by rev desc""", a=a)
    reasons = rows(conn, f"""select reason, count(*) n from ss.returns where {ist('requested_at')} > cast(:a as date) - 90
                             group by 1 order by n desc limit 3""", a=a)
    tickets = one(conn, f"select count(*) n from ss.support_tickets where {ist('opened_at')} > cast(:a as date) - 90", a=a)["n"]
    facts = [_f("Customers buying twice or more in 180 days (repeat rate)", f"{rr:.1f}% of {r['buyers']}", "orders", basis="calculation"),
             _f("Return rate, last 90 days", f"{cur['return_rate']}% (previous 90 days {prev['return_rate']}%)", "returns"),
             _f("Support tickets per 100 orders, last 90 days", round(tickets / max(cur["orders"], 1) * 100, 1), "support_tickets",
                basis="calculation")]
    for s in seg[:4]:
        facts.append(_f(f"Revenue from {s['segment']} customers, last 90 days", _inr(s["rev"]), "customers",
                        detail=f"{s['buyers']} buyers"))
    if reasons:
        facts.append(_f("Top return reasons, last 90 days", ", ".join(f"{x['reason']} ({x['n']})" for x in reasons), "returns"))
    risks = []
    if cur["return_rate"] > prev["return_rate"] + 1:
        risks.append({"severity": "medium", "title": "Returns are rising",
                      "detail": f"Return rate {cur['return_rate']}% vs {prev['return_rate']}% — fixing the top return reason may retain more customers than a programme."})
    spend = parse_inr(text)
    missing = ["What the retention programme costs and offers."] if not spend else []
    missing.append("Customer lifetime value by segment over more than 180 days (the record covers a limited period).")
    if spend:
        facts.append(_f("Stated programme cost", _inr(spend), "proposal", basis="user_claim"))
        aov_gp = cur["aov"] * cur["gross_margin_pct"] / 100
        if aov_gp > 0:
            facts.append(_f("Extra repeat orders needed to recover the cost (cost ÷ gross profit per order)", round(spend / aov_gp),
                            "orders", basis="calculation"))
    rec = (f"{rr:.0f}% of recent buyers came back within 180 days. " +
           ("Returns are rising, so start with the leading return reasons. " if risks else "") +
           ("A programme's return cannot be confirmed from the records; pilot it on one segment with a control group." if spend else
            "State the programme and its cost to test it against these figures."))
    return {"verdict": "proceed_with_conditions" if spend else "insufficient_information", "recommendation": rec, "facts": facts,
            "risks": risks, "missing": missing, "options": [],
            "alternatives": ["Target the segment with the most revenue first.", "Address the top return reason before discounting."],
            "uncertainty": ["Repeat rate is measured over 180 days only; seasonality affects it."], "memory_q": "customer retention repeat returns"}


def expansion(conn: Connection, text: str, ctx: dict) -> dict:
    a = sim(conn)["sim_as_of"]
    t = text.lower()
    states = rows(conn, f"""select ship_state st,
                                   sum(net_amount) filter (where {ist('placed_at')} > cast(:a as date) - 90)::float8 cur,
                                   sum(net_amount) filter (where {ist('placed_at')} between cast(:a as date) - 179 and cast(:a as date) - 90)::float8 prev
                            from ss.orders where status <> 'cancelled' and placed_at > cast(:a as date) - 180 group by 1
                            order by cur desc nulls last""", a=a)
    chans = rows(conn, f"""select channel, sum(net_amount)::float8 rev from ss.orders where status <> 'cancelled'
                           and {ist('placed_at')} > cast(:a as date) - 90 group by 1 order by rev desc""", a=a)
    total = sum(s["cur"] or 0 for s in states)
    named = next((s for s in states if s["st"] and s["st"].lower() in t), None)
    facts = []
    for s in states[:5]:
        g = _growth(s["cur"] or 0, s["prev"] or 0)
        facts.append(_f(f"Revenue from {s['st']}, last 90 days", f"{_inr(s['cur'] or 0)} ({(s['cur'] or 0) / total * 100:.0f}% of total"
                        + (f", {g:+.0f}% vs prior 90 days" if g is not None else "") + ")", "orders"))
    facts.append(_f("Revenue by channel, last 90 days", ", ".join(f"{c['channel']} {_inr(c['rev'])}" for c in chans), "orders"))
    if named:
        g = _growth(named["cur"] or 0, named["prev"] or 0)
        facts.insert(0, _f(f"Existing demand from {named['st']} (shipped there), last 90 days",
                           f"{_inr(named['cur'] or 0)}" + (f" ({g:+.0f}% vs prior 90 days)" if g is not None else ""), "orders"))
    missing = ["Set-up and running costs of the new location or channel (rent, staff, marketplace fees).",
               "Local demand beyond what the company already ships there."]
    rec = ((f"The company already ships {_inr(named['cur'] or 0)} a quarter to {named['st']}, which is real evidence of demand there. "
            if named else "No existing demand from the named market was found in the order records. ") +
           "Whether expansion pays back depends on costs that are not recorded; the records cannot support a go decision alone.")
    return {"verdict": "insufficient_information" if not named else "proceed_with_conditions", "recommendation": rec, "facts": facts,
            "risks": [] if named else [{"severity": "medium", "title": "No observed demand", "detail": "No orders ship to the named market."}],
            "missing": missing, "options": [],
            "alternatives": ["Test the market through the existing online channel with targeted promotion before a physical presence."],
            "uncertainty": ["Shipping destination is a proxy for local demand."], "memory_q": "expansion market"}


def product_launch(conn: Connection, text: str, ctx: dict) -> dict:
    from .decision_checks import find_category
    a = sim(conn)["sim_as_of"]
    cat = find_category(conn, text)
    rs = rows(conn, f"""select p.category,
                               sum(li.line_total) filter (where {ist('o.placed_at')} > cast(:a as date) - 90)::float8 cur,
                               sum(li.line_total) filter (where {ist('o.placed_at')} between cast(:a as date) - 179 and cast(:a as date) - 90)::float8 prev,
                               sum(li.line_total - li.qty * li.unit_cost) filter (where {ist('o.placed_at')} > cast(:a as date) - 90)::float8 gp
                        from ss.order_items li join ss.orders o on o.id = li.order_id join ss.products p on p.id = li.product_id
                        where o.status <> 'cancelled' and o.placed_at > cast(:a as date) - 180 group by 1 order by cur desc""", a=a)
    facts = []
    for r in rs:
        if cat and r["category"] != cat:
            continue
        g = _growth(r["cur"] or 0, r["prev"] or 0)
        facts.append(_f(f"{r['category']}: revenue last 90 days, growth, gross margin",
                        f"{_inr(r['cur'] or 0)}, {g:+.0f}%, {(r['gp'] or 0) / (r['cur'] or 1) * 100:.0f}%" if g is not None else _inr(r["cur"] or 0),
                        "order_items", basis="calculation"))
    launches = rows(conn, """select p.name, p.launched_on from ss.products p where (cast(:c as text) is null or p.category = :c)
                             order by p.launched_on desc limit 3""", c=cat)
    if launches:
        facts.append(_f("Most recent launches in scope", ", ".join(f"{x['name']} ({x['launched_on']})" for x in launches), "products"))
    missing = ["Development, sampling and minimum-order cost of the new product.", "Any customer research or pre-orders for it."]
    target = next((r for r in rs if r["category"] == cat), None)
    growing = target is not None and target["prev"] and (target["cur"] or 0) > target["prev"]
    rec = ((f"{cat} revenue is growing, which supports adding range there; " if growing else
            f"{cat} revenue is not growing; " if target else "No category was identified; ") +
           "the cost and expected demand of the specific product are not in the records. Launch in a small first batch and track its "
           "first-60-day sell-through against the category.")
    return {"verdict": "proceed_with_conditions" if growing else "insufficient_information", "recommendation": rec, "facts": facts,
            "risks": [], "missing": missing + ([] if cat else ["The category of the product."]), "options": [],
            "alternatives": ["Extend a best-selling existing SKU (new colour/fabric) instead of a new line."],
            "uncertainty": ["Category growth does not guarantee demand for a specific new product."], "memory_q": f"{cat or ''} launch".strip()}


def pricing(conn: Connection, text: str, ctx: dict) -> dict:
    from .decision_checks import find_category, parse_pct
    t = text.lower()
    pct = parse_pct(text)
    cat = find_category(conn, text)
    if pct is None:
        return {"verdict": "insufficient_information", "recommendation": "State the size of the price change (for example 'raise kurta prices by 8%').",
                "facts": [], "risks": [], "missing": ["The percentage price change."], "options": [], "alternatives": [], "uncertainty": [],
                "memory_q": "pricing"}
    sign = -1 if re.search(r"\b(cut|lower|reduce|decrease)\b", t) else 1
    chg = max(-50.0, min(50.0, sign * pct))
    days = 30
    opts = []
    for v in sorted({chg, round(chg / 2, 1), 0.0}, key=lambda x: -abs(x)):
        if v == 0:
            res = _scn.price_change(conn, {"category": cat, "price_change_pct": 1, "days": days})  # for baseline values
            m = {x["label"]: x for x in res["metrics"]}
            opts.append({"label": "Keep prices", "price_change_pct": 0, "units": round(m["Units sold"]["baseline"]),
                         "gross_profit_inr": round(m["Gross profit"]["baseline"])})
            continue
        res = _scn.price_change(conn, {"category": cat, "price_change_pct": v, "days": days})
        m = {x["label"]: x for x in res["metrics"]}
        opts.append({"label": f"{v:+.0f}% for {days} days", "price_change_pct": v, "units": round(m["Units sold"]["scenario"]),
                     "gross_profit_inr": round(m["Gross profit"]["scenario"])})
        if v == chg:
            main = res
    best = max(opts, key=lambda o: o["gross_profit_inr"])
    for o in opts:
        o["recommended"] = o is best
    mm = {x["label"]: x for x in main["metrics"]}
    gp = mm["Gross profit"]
    facts = [_f(x["label"] + " (now → after change)", f"{x['baseline']:,.0f} → {x['scenario']:,.0f} {x['unit']}".strip(),
                "order_items", basis="simulation") for x in main["metrics"]]
    gp_change = (gp["scenario"] / gp["baseline"] - 1) * 100 if gp["baseline"] else 0
    verdict = "proceed_with_conditions" if gp_change > 0 else "advise_against"
    rec = (main["summary"] + f" Estimated gross profit change {gp_change:+.0f}%. " +
           ("Price sensitivity is inferred from past discounts; test on part of the range first." if chg > 0 else
            "Lower prices raise units but the estimate depends on discount history."))
    return {"verdict": verdict, "recommendation": rec, "facts": facts,
            "risks": [{"severity": "medium", "title": "Modelled, not observed", "detail": r} for r in main["risks"]],
            "missing": ["Competitor prices (not recorded)."], "options": opts,
            "alternatives": ["Change prices on the slowest-moving SKUs only.", f"Highest estimated gross profit among options: {best['label']}."],
            "uncertainty": main["assumptions"], "memory_q": "pricing price change"}


def cost_control(conn: Connection, text: str, ctx: dict) -> dict:
    from .ops import inventory_rows
    a, cur, prev = _windows(conn)
    inv = inventory_rows(conn)
    excess = [i for i in inv if i["status"] == "excess"]
    tied = sum(i["on_hand"] * i["unit_cost"] for i in excess)
    facts = [_f("Gross margin, last 90 days (previous 90 days)", f"{cur['gross_margin_pct']}% ({prev['gross_margin_pct']}%)", "order_items"),
             _f("Refunds, last 90 days", _inr(cur["refunds"]), "returns"),
             _f("Capital in slow-moving stock (>120 days of cover)", f"{_inr(tied)} across {len(excess)} SKUs", "inventory_snapshots",
                basis="calculation")]
    amount = parse_inr(text)
    if amount:
        facts.append(_f("Amount stated in the proposal", _inr(amount), "proposal", basis="user_claim"))
    options = [{"label": "Clear slow-moving stock (frees cash, no margin effect beyond markdowns)", "cash_inr": round(tied), "recommended": True},
               {"label": "Reduce refunds by fixing the top return reason", "cash_inr": round(cur["refunds"] * 0.25), "recommended": False},
               ] if tied else []
    if options:
        facts.append(_f("If a quarter of refunds were avoided", _inr(cur["refunds"] * 0.25), "returns", basis="calculation"))
    return {"verdict": "insufficient_information" if not tied else "proceed_with_conditions",
            "recommendation": ("The records show where cash is tied up and lost: " + _inr(tied) + " in slow-moving stock and " + _inr(cur["refunds"]) +
                               " of refunds in 90 days. Operating expenses (rent, salaries, software, marketing) are not recorded, so cuts "
                               "there cannot be assessed here."),
            "facts": facts, "risks": [], "missing": ["Operating expense ledger (not recorded).", "Which budget line the proposal targets."],
            "options": options, "alternatives": ["Review supplier terms on the highest-spend SKUs."],
            "uncertainty": ["Markdown losses on clearing stock are not estimated."], "memory_q": "cost budget margin"}


def vendor_selection(conn: Connection, text: str, ctx: dict) -> dict:
    from .decision_checks import find_category
    cat = find_category(conn, text)
    sups = suppliers(conn)
    if cat:
        ids = {r["supplier_id"] for r in rows(conn, "select distinct supplier_id from ss.products where category = :c", c=cat)}
        sups = [s for s in sups if s["supplier_id"] in ids] or sups
    ranked = sorted([s for s in sups if s["on_time_rate_90d"] is not None], key=lambda s: (-(s["on_time_rate_90d"] or 0), s["avg_delay_days_90d"] or 0))
    facts = [_f(f"{s['name']}: on time (90d), average delay, open POs overdue",
                f"{s['on_time_rate_90d']}%, {s['avg_delay_days_90d']} days, {s['pos_late_open']}", "purchase_orders", id_=s["supplier_id"])
             for s in ranked[:6]]
    options = [{"label": s["name"], "on_time_pct": s["on_time_rate_90d"], "avg_delay_days": s["avg_delay_days_90d"],
                "recommended": i == 0} for i, s in enumerate(ranked[:4])]
    best = ranked[0] if ranked else None
    return {"verdict": "proceed_with_conditions" if best else "insufficient_information",
            "recommendation": (f"On delivery records, {best['name']} is the most reliable{' supplier for ' + cat if cat else ''} "
                               f"({best['on_time_rate_90d']}% on time over 90 days). Quality, unit cost and capacity are not in the delivery "
                               "data — check them before committing volume." if best else "No supplier has enough recent purchase orders to compare."),
            "facts": facts, "risks": [], "missing": ["Unit cost quotes and quality inspection results (not recorded)."], "options": options,
            "alternatives": ["Split volume between the top two suppliers to reduce dependency."],
            "uncertainty": ["On-time rates over 90 days can be noisy for suppliers with few POs."], "memory_q": f"supplier {cat or ''}".strip()}


ANALYSERS = {"hiring": hiring, "marketing_spend": marketing_spend, "retention": retention, "expansion": expansion,
             "product_launch": product_launch, "pricing": pricing, "cost_control": cost_control, "vendor_selection": vendor_selection}


def analyse_domain(conn: Connection, category: str, text: str) -> dict:
    res = ANALYSERS[category](conn, text, {})
    res["category"] = category
    res["memory"] = search_memory(conn, q=res.pop("memory_q") or category, limit=6)["items"]
    return res

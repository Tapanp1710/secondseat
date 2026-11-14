"""The deterministic assistant on business questions, for every configured organisation.

For each question: the planner routes to the right tools, the reply is grounded (every ₹ figure appears in — or is
the rounding of — a value in the tool results), evidence is cited, statements are labelled with their basis,
forecasts come only from ledger rows issued on or before sim_as_of, and simulations are labelled hypothetical and
never touch business tables. The WovenWhale set skips until that database is seeded; the default organisation
(whose 0008 tables are empty) must answer every question without crashing or inventing numbers.

Set ASSISTANT_EVAL_OUT=<path.json> to dump the observed replies (used for docs/ASSISTANT_EVALUATION.md).
"""
import json
import os
import re
from datetime import date

import psycopg
import pytest

from conftest import DEMO_PASSWORD, USERS, requires_db
from test_org_isolation import WW_URL, WW_USERS, _ww_ready

pytestmark = requires_db
SA_URL = os.environ["DATABASE_URL"]

# (question, tool that must be called). {supplier} is filled with a supplier named in that org's decision log.
QUESTIONS = [
    ("What is happening in the business right now?", "get_financials"),
    ("Why did revenue decline last month?", "get_financials"),
    ("Which products are driving the most profit?", "get_product_performance"),
    ("Which products generate high sales but poor margins?", "get_product_performance"),
    ("Which customer segment is becoming inactive?", "get_customer_retention"),
    ("Why did management choose {supplier}?", "get_decision_history"),
    ("What alternatives were considered?", "get_decision_history"),   # asked as a follow-up to the previous question
    ("Which past decisions failed?", "get_decision_history"),
    ("What did we learn from the previous seasonal campaign?", "get_decision_history"),
    ("Are we repeating an earlier mistake?", "get_decision_history"),
    ("Which products are likely to run out of stock?", "get_inventory"),
    ("What is the expected revenue over the next four weeks?", "get_revenue_forecast"),
    ("Which customers are at risk of churn?", "get_customer_retention"),
    ("Which supplier is likely to cause delivery problems?", "get_supplier_status"),
    ("What is the potential financial impact of a 15% discount?", "run_hypothetical_scenario"),
    ("Why are support tickets increasing?", "get_support_summary"),
    ("Which courier is underperforming?", "get_courier_performance"),
    ("Which department has the largest unresolved workload?", "get_support_summary"),
    ("What operational issues could affect next week's revenue?", "get_alerts"),
    ("What are the five biggest business risks?", "get_risks"),
    ("What should management prioritise this week?", "get_alerts"),
    ("What happens if marketing spend increases by 20%?", "run_hypothetical_scenario"),
    ("Should we reorder the bestseller or switch suppliers?", "get_bestseller_supply"),
    ("Which decisions require immediate attention?", "get_decision_history"),
]
SIMULATIONS = {"What is the potential financial impact of a 15% discount?", "What happens if marketing spend increases by 20%?"}
# Questions the WovenWhale data is built to answer: a "no records" reply there is a failure.
WW_SUPPORTED = {0, 1, 2, 3, 4, 5, 7, 12, 15, 16, 17, 19, 22}
NO_RECORDS = re.compile(r"I don't have records|I found no recorded|No orders are recorded|cannot be assessed", re.I)
BUSINESS_TABLES = ("orders", "order_items", "products", "product_variants", "customers", "payments", "campaign_daily",
                   "marketing_campaigns", "expenses", "incidents", "discussions", "decisions", "support_tickets", "shipments",
                   "inventory_snapshots", "purchase_orders", "promotions", "predictions", "prediction_evaluations", "memory_items")
_OUT: dict = {}


def _counts(url: str) -> dict:
    with psycopg.connect(url) as c:
        return {t: c.execute(f"select count(*) from ss.{t}").fetchone()[0] for t in BUSINESS_TABLES}


def _supplier_in_decisions(url: str) -> str:
    with psycopg.connect(url) as c:
        for (name,) in c.execute("select name from ss.suppliers order by id").fetchall():
            if c.execute("select 1 from ss.decisions where title ilike %s limit 1", (f"%{name}%",)).fetchone():
                return name
        return c.execute("select name from ss.suppliers order by id limit 1").fetchone()[0]


def _numbers(obj) -> list[float]:
    out: list[float] = []
    if isinstance(obj, bool) or obj is None:
        return out
    if isinstance(obj, (int, float)):
        return [float(obj)]
    if isinstance(obj, str):
        return [float(x.replace(",", "")) for x in re.findall(r"\d[\d,]*(?:\.\d+)?", obj)]
    if isinstance(obj, dict):
        obj = list(obj.values())
    if isinstance(obj, (list, tuple)):
        for x in obj:
            out += _numbers(x)
    return out


def _ungrounded_rupees(reply: str, results: list) -> list[str]:
    """₹ figures in the reply that are not (a rounding of) any value in the tool results."""
    blob = json.dumps(results, default=str, ensure_ascii=False)
    nums = _numbers(json.loads(json.dumps(results, default=str)))
    bad = []
    for m in re.finditer(r"₹\s?(\d[\d,]*(?:\.\d+)?)(\s*(?:lakh|crore|k)\b)?", reply):
        if m.group(2):  # e.g. "₹1.2 lakh" quoted verbatim from a record
            if m.group(0) not in blob:
                bad.append(m.group(0))
            continue
        v = float(m.group(1).replace(",", ""))
        if not any(abs(n - v) <= 0.5 + 1e-9 for n in nums):
            bad.append(m.group(0))
    return bad


def _replay_tools(org_url: str, org_key: str, user_email: str, msg: str, context: str) -> list:
    """Re-run the deterministic plan for this message to obtain the full tool results the reply was built from."""
    from secondseat.assistant import orchestrator as O
    from secondseat.assistant import tools as T
    from secondseat.db import connect, one
    with connect(org_key) as conn:
        u = one(conn, "select id, email, role from ss.app_users where email = :e", e=user_email)
        user = {"id": str(u["id"]), "email": u["email"], "role": u["role"], "org": org_key}
        out = []
        for name, args in O._plan(msg, user["role"], conn, context):
            r, _ = T.execute(conn, user, name, args)
            conn.commit()
            out.append({"tool": name, "args": args, "result": r})
        return out


def _run_org(app, org: str, url: str, email: str, i: int, q: str, tool: str, request):
    from fastapi.testclient import TestClient
    c = TestClient(app)
    body = {"email": email, "password": DEMO_PASSWORD}
    if org != "saanjh":
        body["org"] = org
    assert c.post("/api/auth/login", json=body).status_code == 200
    msg = q.format(supplier=_supplier_in_decisions(url))
    cid, context = None, ""
    if i == 6:  # follow-up: ask about a specific choice first, then the bare question in the same conversation
        context = QUESTIONS[5][0].format(supplier=_supplier_in_decisions(url))
        cid = c.post("/api/assistant/chat", json={"message": context}).json()["conversation_id"]
    before = _counts(url) if q in SIMULATIONS else None
    r = c.post("/api/assistant/chat", json={"message": msg, **({"conversation_id": cid} if cid else {})})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["provider"] == "deterministic"
    assert j["reply"].strip()
    tools_called = [t["tool"] for t in j["tool_calls"]]
    assert tool in tools_called, (msg, tools_called)
    crashed = [t for t in j["tool_calls"] if re.match(r"^[A-Z]\w+(Error|Exception):", str(t.get("summary", "")))]
    assert not crashed, crashed
    results = _replay_tools(url, org, email, msg, context)
    bad = _ungrounded_rupees(j["reply"], [x["result"] for x in results])
    assert not bad, f"ungrounded ₹ figures {bad} in reply to {msg!r}"
    if before is not None:
        assert _counts(url) == before, "simulations must not write to business tables"
        assert "Hypothetical" in j["reply"] or "can't run that simulation" in j["reply"]
    _OUT.setdefault(org, {})[i] = {"question": msg, "tools": tools_called, "reply": j["reply"], "evidence": j["evidence"][:12]}
    out_path = os.environ.get("ASSISTANT_EVAL_OUT")
    if out_path:
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(_OUT, f, ensure_ascii=False, indent=1, default=str)
    return j, results


def test_grounding_checker_catches_invented_figures():
    assert _ungrounded_rupees("Net revenue ₹1,234,567 and ₹40.", [{"a": 1234567.2, "s": "cost ₹40 each"}]) == []
    assert _ungrounded_rupees("Revenue ₹999 (₹1.2 lakh).", [{"a": 1234, "s": "₹1.3 lakh"}]) == ["₹999", "₹1.2 lakh"]


# ───────────────────────── default organisation (empty 0008 tables) ─────────────────────────

@pytest.mark.parametrize("i,q,tool", [(i, q, t) for i, (q, t) in enumerate(QUESTIONS)])
def test_default_org_answers_without_inventing(app, i, q, tool, request):
    j, results = _run_org(app, "saanjh", SA_URL, USERS["analyst"], i, q, tool, request)
    if "marketing spend" in q:
        with psycopg.connect(SA_URL) as c:
            if not c.execute("select count(*) from ss.campaign_daily").fetchone()[0]:
                assert "can't run that simulation" in j["reply"] and "No marketing" in j["reply"]


def test_default_org_overview_states_api_net_revenue(client_for):
    a = client_for("analyst")
    api = a.get("/api/business/overview", params={"days": 30}).json()["current"]
    reply = a.post("/api/assistant/chat", json={"message": "What is happening in the business right now?"}).json()["reply"]
    assert f"net revenue ₹{api['net_revenue']:,.0f}" in reply and f"gross revenue ₹{api['gross_revenue']:,.0f}" in reply
    assert f"net sales ₹{api['net_sales']:,.0f}" in reply


# ───────────────────────── WovenWhale ─────────────────────────

requires_ww = pytest.mark.skipif(not _ww_ready(), reason="wovenwhale database not reachable or not seeded yet")


@pytest.fixture()
def ww_on(monkeypatch):
    from secondseat.config import get_settings
    monkeypatch.setattr(get_settings(), "database_url_wovenwhale", WW_URL)
    yield


@requires_ww
@pytest.mark.parametrize("i,q,tool", [(i, q, t) for i, (q, t) in enumerate(QUESTIONS)])
def test_wovenwhale_question(app, ww_on, i, q, tool, request):
    j, results = _run_org(app, "wovenwhale", WW_URL, WW_USERS["analyst"], i, q, tool, request)
    reply = j["reply"]
    assert j["evidence"], "a grounded answer cites evidence"
    if i in WW_SUPPORTED:
        assert not NO_RECORDS.search(reply), f"{q!r}: the data supports this question but the reply says it doesn't: {reply[:300]}"
    if tool in ("get_financials", "get_product_performance", "get_customer_retention", "get_decision_history",
                "get_courier_performance", "get_support_summary"):
        assert re.search(r"Fact \(records\)|I found no recorded", reply), "statements carry their basis"
    if tool == "get_revenue_forecast":
        f = next(x["result"] for x in results if x["tool"] == "get_revenue_forecast")
        if f.get("found"):
            assert "Forecast (ledger)" in reply
            with psycopg.connect(WW_URL) as c:
                asof = date.fromisoformat(c.execute("select value from ss.org_settings where key='sim_as_of'").fetchone()[0])
                issued = c.execute("select (issued_as_of at time zone 'Asia/Kolkata')::date from ss.predictions where id = %s",
                                   (f["forecast"]["id"],)).fetchone()[0]
            assert issued <= asof, "forecasts never come from after sim_as_of"
            if f["forecast"]["horizon_days"] < 28:
                assert "can't give a four-week figure" in reply
        else:
            assert "no company revenue forecast" in reply
    if i == 7:  # decisions are attributed to their recorded owner
        ids = [e["id"] for e in j["evidence"] if e["table"] == "decisions"]
        assert ids
        with psycopg.connect(WW_URL) as c:
            for did in ids[:4]:
                owner, title = c.execute("select e.name, d.title from ss.decisions d join ss.employees e on e.id = d.owner_id where d.id = %s",
                                         (did,)).fetchone()
                if title in reply:
                    assert f"{owner} (" in reply.split(title)[0].rsplit("On ", 1)[-1], (did, owner)


@requires_ww
def test_wovenwhale_overview_states_api_net_revenue(app, ww_on):
    from fastapi.testclient import TestClient
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"email": WW_USERS["analyst"], "password": DEMO_PASSWORD, "org": "wovenwhale"}).status_code == 200
    api = c.get("/api/business/overview", params={"days": 30}).json()["current"]
    reply = c.post("/api/assistant/chat", json={"message": "What is happening in the business right now?"}).json()["reply"]
    assert f"net revenue ₹{api['net_revenue']:,.0f}" in reply, "gross vs net revenue must not be confused"
    assert f"gross revenue ₹{api['gross_revenue']:,.0f}" in reply

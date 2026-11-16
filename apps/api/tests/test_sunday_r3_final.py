"""Coordinator fixes after the round-3 independent QA pass.

1. A unit price far from the list price (a misheard quantity: "and kill a gram of potatoes for 50 rupees" -> 1 g at
   ₹55,000/kg) is flagged on the decision and its confidence lowered; nothing is blocked and nothing executes.
2. A meeting whose words were removed (consent withdrawn) no longer appears in the open/overdue action list, meeting
   search or Ask's meeting answers (the follow-up detector already skipped it)."""
from datetime import datetime, timezone

from test_sunday_api import _enough_stock  # noqa: F401  (autouse)
from test_sunday_api import ANANYA, RAVI, counter, k, login, open_decisions, pid, revenue, seeded, stock
from test_sunday_meetings_intel import CREATED, analyse, make  # noqa: F401
from test_sunday_meetings_intel import _cleanup  # noqa: F401  autouse: removes the meetings it creates


@seeded
def test_a_unit_price_far_from_the_list_price_is_flagged_and_lowers_confidence(app):
    c = login(app, RAVI)
    pot = pid(c, "Potatoes")
    s0, r0 = stock(pot["id"]), revenue()
    cid, _ = counter(c, [("customer", "and kill a gram of potatoes for 50 rupees."), ("shopkeeper", "It is 60 rupees."),
                         ("customer", "55."), ("shopkeeper", "Okay, 55.")])
    [d] = open_decisions(c, cid)
    assert d["proposal"]["qty_milli"] == 1 and d["proposal"]["unit_price_paise"] == 5_500_000  # the misheard terms
    assert any("far from the list price" in u for u in d["uncertainty"]), d["uncertainty"]
    assert d["confidence"] <= 0.5
    assert stock(pot["id"]) == s0 and revenue() == r0


@seeded
def test_a_normal_price_is_not_flagged(app):
    c = login(app, RAVI)
    cid, _ = counter(c, [("customer", "one kg potatoes for 50 rupees"), ("shopkeeper", "60"), ("customer", "55"),
                         ("shopkeeper", "ok 55")])
    [d] = open_decisions(c, cid)
    assert not any("far from the list price" in u for u in d["uncertainty"]), d["uncertainty"]


@seeded
def test_a_redacted_meeting_leaves_open_actions_search_and_ask(app):
    c = login(app, ANANYA)
    tag = "zq" + k()[:6].lower()
    lines = [("Ananya", f"We decided to stock the {tag} saffron stoles."),
             ("Ananya", f"Rohit, please email the {tag} weaver by 1 November.")]
    cid = make(c, "wovenwhale", f"Redact {tag}", lines, "2026-10-20T05:00:00+00:00")
    analyse(c, "wovenwhale", cid)
    base = "/api/sunday/b/wovenwhale"

    def mine(items):
        return [i for i in items if tag in (i.get("text") or "")]
    acts = c.get(f"{base}/actions/open").json()
    acts = acts.get("items", acts) if isinstance(acts, dict) else acts
    assert mine(acts), "the action is listed before redaction"
    assert mine(c.get(f"{base}/memory", params={"q": tag}).json()["items"])

    r = c.post(f"{base}/conversations/{cid}/redact", json={"reason": "consent withdrawn", "idempotency_key": k(), "confirm": True})
    assert r.status_code == 200, r.text
    marker = r.json()["marker"]

    acts = c.get(f"{base}/actions/open").json()
    acts = acts.get("items", acts) if isinstance(acts, dict) else acts
    assert not [a for a in acts if a.get("conversation_id") == cid or (a.get("source") or {}).get("conversation_id") == cid]
    assert not any(marker in (a.get("text") or "") for a in acts)
    hits = c.get(f"{base}/memory", params={"q": "removed owner request consent"}).json()["items"]
    assert not [h for h in hits if h["conversation_id"] == cid]
    for q in ("Which action items are overdue?", "What did we decide in the previous meeting?"):
        ans = c.post(f"{base}/ask", json={"question": q}).json()["answer"]
        assert marker not in ans and "removed at the owner" not in ans, (q, ans)
    assert datetime.now(timezone.utc)  # keep the import used

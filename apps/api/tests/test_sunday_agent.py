"""KAIRA voice agent (sunday/agent.py): the always-listening counter records agreed sales on its own, exactly once, and asks
when it is not sure. Lines are sent with speaker_role "unknown" (a microphone cannot tell who spoke) and agent=True."""
import pytest

from secondseat.sunday import agent as A
from test_sunday_api import RAVI, _enough_stock, k, login, seeded  # noqa: F401  (_enough_stock is an autouse fixture)

DEMO = ["ఆలుగడ్డలు 3 కిలోలు ఇవ్వండి, ఎంత?", "కిలో 40 రూపాయలు.", "3 కాదు, 4 కిలోలు. 38 కి ఇవ్వండి.", "సరే, 38."]


@pytest.mark.parametrize("text,prev,want", [
    ("ఆలుగడ్డలు 3 కిలోలు ఇవ్వండి, ఎంత?", [], "customer"),
    ("కిలో 40 రూపాయలు.", ["customer"], "shopkeeper"),
    ("3 కాదు, 4 కిలోలు. 38 కి ఇవ్వండి.", ["customer", "shopkeeper"], "customer"),
    ("సరే, 38.", ["customer", "shopkeeper", "customer"], "shopkeeper"),
    ("aloo 2 kilo dijiye, kitna hua?", [], "customer"),
    ("40 rupaye kilo", ["customer"], "shopkeeper"),
    ("theek hai", ["shopkeeper"], "customer"),
    ("hmm", ["customer"], "shopkeeper"),
    ("hello", [], "customer"),
])
def test_guess_role(text, prev, want):
    assert A.guess_role(text, prev) == want


def _stock(c, name="Potatoes"):
    return next(p for p in c.get("/api/sunday/b/kirana/products").json()["items"] if p["name"] == name)["stock_milli"]


@seeded
def test_agent_records_an_agreed_sale_by_itself_exactly_once(app):
    c = login(app, RAVI)
    cid = c.post("/api/sunday/b/kirana/conversations", json={"kind": "counter", "consent": True}).json()["id"]
    before = _stock(c)
    outs, keys = [], []
    for line in DEMO:
        key = k(); keys.append(key)
        r = c.post(f"/api/sunday/b/kirana/conversations/{cid}/utterances",
                   json={"text": line, "speaker_role": "unknown", "client_key": key, "agent": True})
        assert r.status_code == 200, r.text
        outs.append(r.json())
    roles = [o["utterance"]["speaker_role"] for o in outs]
    assert roles == ["customer", "shopkeeper", "customer", "shopkeeper"]
    applied = outs[-1]["agent"]["applied"]
    assert len(applied) == 1, outs[-1]["agent"]
    a = applied[0]
    assert (a["product"], a["qty_milli"], a["unit_price_paise"], a["total_paise"]) == ("Potatoes", 4000, 3800, 15200)
    assert "Recorded" in a["say"] and "152 rupees" in a["say"]
    assert _stock(c) == before - 4000
    d = c.get(f"/api/sunday/b/kirana/decisions/{a['decision_id']}").json()
    assert d["status"] == "confirmed" and d["applied_order_id"] == a["order_id"]
    # the same line again (a retry) and the end of the conversation never record it twice
    again = c.post(f"/api/sunday/b/kirana/conversations/{cid}/utterances",
                   json={"text": DEMO[-1], "speaker_role": "unknown", "client_key": keys[-1], "agent": True}).json()
    assert again["duplicate"] is True and "agent" not in again
    end = c.post(f"/api/sunday/b/kirana/conversations/{cid}/end?agent=true").json()
    assert end["agent"]["applied"] == []
    assert _stock(c) == before - 4000


@seeded
def test_agent_asks_instead_of_recording_when_the_price_was_not_agreed(app):
    c = login(app, RAVI)
    cid = c.post("/api/sunday/b/kirana/conversations", json={"kind": "counter", "consent": True}).json()["id"]
    before = _stock(c, "Soap")
    out = None
    for line in ["2 soap dijiye", "35 rupaye each"]:
        out = c.post(f"/api/sunday/b/kirana/conversations/{cid}/utterances",
                     json={"text": line, "speaker_role": "unknown", "client_key": k(), "agent": True}).json()
    end = c.post(f"/api/sunday/b/kirana/conversations/{cid}/end?agent=true").json()
    asks = (out["agent"]["asks"] or []) + (end["agent"]["asks"] or [])
    assert end["agent"]["applied"] == [] and out["agent"]["applied"] == []
    assert any("Soap" in x["say"] and "price" in x["say"] for x in asks), asks
    assert _stock(c, "Soap") == before


@seeded
def test_counter_without_agent_flag_is_unchanged(app):
    c = login(app, RAVI)
    cid = c.post("/api/sunday/b/kirana/conversations", json={"kind": "counter", "consent": True}).json()["id"]
    roles = ["customer", "shopkeeper", "customer", "shopkeeper"]
    for line, role in zip(DEMO, roles):
        out = c.post(f"/api/sunday/b/kirana/conversations/{cid}/utterances",
                     json={"text": line, "speaker_role": role, "client_key": k()}).json()
    assert "agent" not in out
    pending = [d for d in out["decisions"] if d["status"] == "pending"]
    assert pending, out["decisions"]  # still waits for the owner

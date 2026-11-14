"""Deterministic discrepancy classes across meetings (T5): dates and quantities; consistent, superseded, unresolved and
announced-revision outcomes; ambiguity; unit isolation. SecondSeat never picks the authoritative value."""
import uuid

from conftest import requires_db
from test_permissions_workspace import PRIYA, _login, seeded

pytestmark = requires_db


def tag():
    return " ".join("".join(chr(97 + int(c, 16) % 26) for c in uuid.uuid4().hex[:7]) for _ in range(2))  # 2 unique topic words


def _m(c, title, project_id=3):
    s = c.post("/api/meetings", json={"title": title, "mode": "internal", "consent_confirmed": True, "project_id": project_id}).json()
    return s["id"], s["participants"][0]["id"]


def _say(c, sid, pid, text):
    r = c.post(f"/api/meetings/{sid}/utterances", json={"participant_id": pid, "text": text, "client_key": uuid.uuid4().hex[:12]})
    assert r.status_code == 200, r.text
    return [i for i in r.json()["insights"] if any(e["table"] == "meeting_sessions" for e in (i["evidence"] or []))]


@seeded
def test_quantity_discrepancy_is_unresolved_and_cites_both(app):
    c, t = _login(app, PRIYA), tag()
    a, pa = _m(c, "Qty A")
    _say(c, a, pa, f"The {t} order is 200 shirts.")
    b, pb = _m(c, "Qty B")
    ins = _say(c, b, pb, f"The {t} order is 240 shirts.")
    assert len(ins) == 1 and ins[0]["title"].startswith("Unresolved") and "200 shirts" in ins[0]["title"] and "240 shirts" in ins[0]["title"]
    assert ins[0]["basis"] == "inferred" and "has not decided which quantity" in ins[0]["detail"]
    assert sum(1 for e in ins[0]["evidence"] if e["table"] == "meeting_utterances") == 2


@seeded
def test_quantity_matching_approved_scope_is_superseded_not_a_discrepancy(app):
    c, t = _login(app, PRIYA), tag()
    a, pa = _m(c, "Scope qty A")
    _say(c, a, pa, f"The {t} supply is 180 units.")
    b, pb = _m(c, "Scope qty B")
    ins = _say(c, b, pb, f"The {t} supply is 200 units.")  # approved scope #1: 200 units
    assert ins and ins[0]["basis"] == "verified" and "matches approved scope" in ins[0]["title"]
    assert any(e["table"] == "project_scope_items" for e in ins[0]["evidence"])


@seeded
def test_announced_revision_without_approval_stays_unresolved(app):
    c, t = _login(app, PRIYA), tag()
    a, pa = _m(c, "Rev A")
    _say(c, a, pa, f"The {t} handover is on 19 Nov.")
    b, pb = _m(c, "Rev B")
    ins = _say(c, b, pb, f"The {t} handover has moved to 26 Nov.")
    assert ins and ins[0]["title"].startswith("Unresolved: date change to 26 Nov announced") and ins[0]["basis"] == "inferred"


@seeded
def test_consistency_across_meetings_is_a_private_inferred_note_and_silent_within_a_meeting(app):
    c, t = _login(app, PRIYA), tag()
    a, pa = _m(c, "Same A")
    _say(c, a, pa, f"The {t} sample count is 12 pieces.")
    assert _say(c, a, pa, f"The {t} sample count is 12 pieces.") == []      # repeated in the same meeting: nothing
    b, pb = _m(c, "Same B")
    assert _say(c, b, pb, f"The {t} sample count is 12 pieces.") == []      # history, not a notification (review O3r)
    ev = [i for i in c.get(f"/api/meetings/{b}/insights", params={"include_evidence": "true"}).json()["items"] if i["kind"] == "EVIDENCE"]
    assert ev and ev[0]["title"].startswith("Consistent:") and ev[0]["basis"] == "inferred" and ev[0]["audience"] == "private"
    assert "not verification" in ev[0]["detail"]
    assert all(i["kind"] != "EVIDENCE" for i in c.get(f"/api/meetings/{b}/insights").json()["items"])
    prep = c.get("/api/meetings/prep", params={"project_id": 3}).json()
    assert all(n["kind"] != "EVIDENCE" for n in prep["my_earlier_notes"])


@seeded
def test_date_and_quantity_in_one_statement_are_classified_separately(app):
    c, t = _login(app, PRIYA), tag()
    a, pa = _m(c, "Both A")
    _say(c, a, pa, f"The {t} dispatch is 50 cartons on 21 Nov.")
    b, pb = _m(c, "Both B")
    titles = [i["title"] for i in _say(c, b, pb, f"The {t} dispatch is 60 cartons on 21 Nov.")]
    assert any(x.startswith("Unresolved") and "60 cartons" in x for x in titles)
    ev = c.get(f"/api/meetings/{b}/insights", params={"include_evidence": "true"}).json()["items"]
    assert any(i["kind"] == "EVIDENCE" and "21 Nov" in i["title"] for i in ev)


@seeded
def test_ambiguous_quantities_and_different_units_are_not_compared(app):
    c, t = _login(app, PRIYA), tag()
    a, pa = _m(c, "Amb A")
    _say(c, a, pa, f"The {t} lot is 30 boxes.")
    b, pb = _m(c, "Amb B")
    assert _say(c, b, pb, f"The {t} lot is 30 or 40 boxes.") == []           # two values: ambiguous
    assert _say(c, b, pb, f"The {t} lot is 45 metres.") == []                # a different unit is a different fact

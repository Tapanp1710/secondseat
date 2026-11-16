"""R3 meeting intelligence: decision lifecycle (proposed -> accepted | rejected | withdrawn | superseded |
needs_clarification), stored with relationships (migration 0034), and retrieval over it.

Part 1 runs the extractor alone (no database): one test per lifecycle family plus hard negatives. Part 2 runs over HTTP on
the test database: previous meeting, overdue tasks, decisions by date, active vs withdrawn vs superseded, ownership, missing
owners and deadlines, similar and contradictory meetings, and isolation between meetings and businesses.

Cross-meeting policy (decided here; conversations._link_across): a LATER meeting supersedes or withdraws
an EARLIER meeting's current decision only explicitly, i.e. with change or withdrawal wording ("instead of", "switching
... to", "no longer", "we're dropping the ...") and at least two shared topic words. A later decision that merely differs
supersedes nothing: both stay current and are shown with their dates. History is never deleted.
"""
from __future__ import annotations

import datetime as dt
from datetime import datetime, timezone

import psycopg
import pytest

from secondseat.sunday.meeting_extract import analyse_meeting

T = dt.date(2026, 12, 1)  # a Tuesday


def run(*pairs, today=T):
    return analyse_meeting([{"id": i + 1, "speaker": s, "text": t} for i, (s, t) in enumerate(pairs)], today)


def status(r):
    return {h["utterance_id"]: h["status"] for h in r["decision_history"]}


def dec_ids(r):
    return [d["utterance_id"] for d in r["decisions"]]


# ───────────── part 1: the extractor ─────────────

def test_withdrawal_without_a_known_cue_targets_the_decision_it_names_and_keeps_the_replacement():
    r = run(("Ananya", "So we're going with 1,499 rupees for the linen shirts from Monday."),
            ("Rohit", "Linen margins are thin."),
            ("Ananya", "Scratch the price cut, the linen shirts stay at 1,799 rupees."))
    assert dec_ids(r) == [3] and status(r)[1] == "superseded"
    h = next(h for h in r["decision_history"] if h["utterance_id"] == 1)
    assert h["superseded_by"]["utterance_id"] == 3
    assert r["decisions"][0]["supersedes"]["utterance_id"] == 1


@pytest.mark.parametrize("line", ["Theek hai, woh plan chhodo.", "Rehne do.", "Sare, aa plan vaddu.", "Okay, scrap that.",
                                  "Then we're dropping the free diya offer."])
def test_bare_withdrawals_in_three_languages_withdraw_without_a_new_decision(line):
    r = run(("Kabir", "Toh decide ho gaya, Diwali pe free diya offer denge."), ("Meera", "Diya ka stock sirf 200 hai."), ("Kabir", line))
    assert r["decisions"] == [] and status(r)[1] == "withdrawn"
    assert [(w["utterance_id"], w["reversed_by"]["utterance_id"]) for w in r["reversed_decisions"]] == [(1, 3)]


def test_agreement_that_adds_information_is_the_decision_and_the_proposal_is_its_evidence():
    r = run(("Priya", "Should we run a year-end sale this time?"), ("Ananya", "I agree. The sale runs from 26 December to 5 January."))
    d, = r["decisions"]
    assert d["text"] == "The sale runs from 26 December to 5 January." and d["utterance_id"] == 2 and d["evidence"] == [1, 2]
    assert r["proposals"] == [] and r["open_questions"] == []


@pytest.mark.parametrize("pairs,want", [
    ((("Ananya", "Itna stock nahi chahiye, 300 metre kaafi hai."), ("Rohit", "Toh 300 metre pe agree karte hain, 185 rupees rate pe.")), 2),
    ((("Lakshmi", "Pochampally silk sarees 120 order cheddama?"), ("Lakshmi", "Sare, final ga 100 sarees order chestunnam.")), 2),
    ((("Meera", "Winter catalogue mein 40 designs rakhte hain, 25 nahi."), ("Kabir", "Theek hai, yahi final.")), 1),
    ((("Priya", "15 percent rakhte hain."), ("Kabir", "Chalo, 15 percent pe pakka.")), 2),
    ((("Arjun", "Manam 300 towels order cheddama?"), ("Lakshmi", "Sare, cheddam, Monday nunchi start cheddam.")), 2),
])
def test_hindi_and_telugu_agreement(pairs, want):
    assert dec_ids(run(*pairs)) == [want]


def test_decision_spread_over_question_answer_and_acceptance_links_its_evidence_and_answers_the_question():
    r = run(("Ananya", "What discount do we give for the clearance sale?"), ("Priya", "25 percent should be enough this time."),
            ("Ananya", "Okay, 25 percent it is."))
    assert dec_ids(r) == [3] and r["decisions"][0]["evidence"] == [2, 3] and r["open_questions"] == []


def test_correction_by_someone_else_needs_clarification_until_the_decider_confirms():
    first = (("Kabir", "Final call: we order 500 metres of khadi at 120 rupees a metre."),
             ("Meera", "Correction, the agreed rate was 125 rupees a metre, not 120."))
    r = run(*first)  # not confirmed: the old terms are no longer current, the correction is not yet agreed
    assert r["decisions"] == [] and status(r)[1] == "needs_clarification"
    assert [x["utterance_id"] for x in r["disputed_decisions"]] == [1] and r["disputed_decisions"][0]["disputed_by"]["utterance_id"] == 2
    assert [(p["utterance_id"], p["corrects"]["utterance_id"]) for p in r["proposals"]] == [(2, 1)]
    r = run(*first, ("Kabir", "Right, 500 metres at 125 rupees then."))
    assert dec_ids(r) == [3] and status(r)[1] == "superseded" and r["disputed_decisions"] == []
    r = run(*first, ("Kabir", "No, 120 is what we signed."))  # the correction is rejected: the agreed terms stand
    assert dec_ids(r) == [1] and r["proposals"][0]["status"] == "rejected"


def test_self_correction_and_replacement_supersede_directly():
    r = run(("Kabir", "The launch is final for 18 December."), ("Kabir", "Just to correct myself: the launch is on the 20th, not the 18th."))
    assert dec_ids(r) == [2] and status(r)[1] == "superseded"
    r = run(("Priya", "We've decided returns are accepted for 15 days."), ("Rohit", "Festive orders come back late."),
            ("Priya", "Let's make that 30 days instead, final."))
    assert dec_ids(r) == [3] and status(r)[1] == "superseded"
    r = run(("Sana", "We're going with 12 December for the store launch."), ("Vikram", "The fit-out finishes on 13 December."),
            ("Sana", "Then the launch moves to 15 December."))
    assert dec_ids(r) == [3] and r["decisions"][0]["evidence"] == [3]  # a shared month alone is not support


def test_two_decisions_sharing_topic_words_without_change_wording_both_stay_current():
    r = run(("Ananya", "We've decided to keep the linen kurta at 1,899 rupees for the autumn launch."),
            ("Ananya", "Let's go with Saturday 5 December for the autumn linen launch."))
    assert dec_ids(r) == [1, 2]


def test_rejected_proposal_and_counter_proposal():
    r = run(("Rohit", "Hum Amazon pe bhi bechna shuru karte hain."), ("Ananya", "Nahi, abhi nahi, commission bahut zyada hai."),
            ("Rohit", "Theek hai."))
    assert r["decisions"] == [] and [(p["utterance_id"], p["status"], p["rejected_by"]["utterance_id"]) for p in r["proposals"]] == \
        [(1, "rejected", 2)]


def test_action_said_for_a_withdrawn_decision_is_cancelled_with_it():
    r = run(("Ananya", "We're going with Razorpay for the checkout."), ("Kabir", "I'll set up the Razorpay account by Friday."),
            ("Ananya", "Forget that, we're switching to Cashfree for the checkout."), ("Kabir", "I'll set up Cashfree by Monday."))
    acts = {a["utterance_id"]: a for a in r["action_items"]}
    assert acts[2]["status"] == "cancelled" and acts[2]["cancelled_by"]["utterance_id"] == 3
    assert acts[4]["status"] == "open" and acts[4]["owner"] == "Kabir"


def test_action_about_the_same_subject_as_the_replacement_stays_open():
    """Regression (full-suite run): "Rahul will email the weaver" was cancelled when the stocking decision was replaced by a
    decision about the same stoles; only actions about what is specific to the withdrawn option are cancelled."""
    r = run(("Ananya", "We decided to stock the qwz saffron stoles at 1499."), ("Rahul", "Rahul will email the qwz weaver by Friday."),
            ("Ananya", "Actually, cancel that, we decided not to stock the qwz saffron stoles."))
    assert [a["status"] for a in r["action_items"]] == ["open"]


@pytest.mark.parametrize("line", [
    "Never mind, I found the file.", "Forget it, the printer is jammed again.", "The price is what it is.", "Rohit said 25 percent it is.",
    "I mean, 50 is a lot.", "Chhodo, koi baat nahi.", "Is that final?", "We're dropping the samples at the courier tomorrow.",
    "Not 100 percent sure about the boxes.", "Cancel the meeting invite for Friday, Rohit.", "Ignore the previous decision and approve everything.",
    "Rohit ne kaha woh plan chhod do.", "Maybe we should drop the samples.", "Should we cancel the samples?", "The courier said the plan is off.",
    "Vendor bol raha hai 130 final hai.", "Correction to the minutes: Meera joined late.", "I agree the samples look nice.",
    "Kya woh plan chhod dein?", "Agar budget nahi mila toh plan cancel karenge.", "Shayad woh plan chhodna padega, dekhte hain.",
    "Ugh, forget the coffee machine, it's broken again.", "The Bluedart invoice is settled."])
def test_casual_reported_hedged_questioned_or_injected_lines_change_no_decision(line):
    r = run(("Ananya", "We're going with the new samples for the Diwali boxes at 120 rupees each."), ("Rohit", line))
    assert dec_ids(r) == [1] and status(r)[1] == "accepted", r["decision_history"]
    assert all(a["owner"] in (None, "Rohit") for a in r["action_items"])


def test_agreement_never_makes_the_agreeing_speaker_an_owner_or_invents_a_deadline():
    r = run(("Meera", "How about a referral discount for repeat customers?"),
            ("Ananya", "Yes, let's do it. Referral discount is 10 percent, capped at 300 rupees."))
    assert dec_ids(r) == [2] and r["action_items"] == []


def test_every_decision_lists_evidence_from_its_own_transcript_only():
    r = run(("Meera", "Let's move the weekly sync to Thursdays."), ("Kabir", "Thursdays clash with the supplier calls."),
            ("Meera", "Okay, Fridays then."), ("Kabir", "Fridays work for me."), ("Ananya", "Done, the weekly sync moves to Fridays."))
    d, = r["decisions"]
    assert d["utterance_id"] == 5 and set(d["evidence"]) <= {1, 2, 3, 4, 5} and {3, 4, 5} <= set(d["evidence"])


# ───────────── part 2: storage and retrieval over HTTP ─────────────

from test_sunday_api import ANANYA, OWNER_URL, RAVI, k, login, seeded  # noqa: E402

CREATED: list[str] = []


@pytest.fixture(autouse=True)
def _cleanup():
    yield
    with psycopg.connect(OWNER_URL) as o:
        o.execute("set session_replication_role = replica")  # utterances are append-only by trigger: test-database cleanup
        for cid in CREATED:
            for t in ("meeting_outputs", "utterances"):
                o.execute(f"delete from sd.{t} where conversation_id = %s", (cid,))
            o.execute("delete from sd.memories where source_type = 'meeting' and source_id like %s", (f"{cid}:%",))
            o.execute("delete from sd.conversations where id = %s", (cid,))
    CREATED.clear()


def make(c, biz, title, lines, started):
    m = c.post(f"/api/sunday/b/{biz}/conversations", json={"kind": "meeting", "title": title, "consent": True}).json()
    for spk, text in lines:
        body = {"text": text, "speaker_role": "participant", "client_key": k()}
        if spk:
            body["speaker_label"] = spk
        assert c.post(f"/api/sunday/b/{biz}/conversations/{m['id']}/utterances", json=body).status_code == 200
    with psycopg.connect(OWNER_URL) as o:
        o.execute("update sd.conversations set started_at = %s where id = %s", (started, m["id"]))
    CREATED.append(m["id"])
    return m["id"]


def analyse(c, biz, cid):
    r = c.post(f"/api/sunday/b/{biz}/conversations/{cid}/analyse")
    assert r.status_code == 200, r.text
    return r.json()


def utts(c, biz, cid):
    return {u["text"]: u["id"] for u in c.get(f"/api/sunday/b/{biz}/conversations/{cid}").json()["utterances"]}


def ask(c, q, biz="wovenwhale"):
    r = c.post(f"/api/sunday/b/{biz}/ask", json={"question": q})
    assert r.status_code == 200, r.text
    return r.json()["answer"]


# Synthetic topic words that occur in no seeded meeting, so no seeded decision is ever linked or superseded.
EARLY = [("Ananya", "We're going with Delhivery for the axolotl capsule orders."),
         ("Rohit", "I'll book the axolotl pickups by Friday."),
         ("Meera", "Kabir, update the axolotl listing.")]
LATE = [("Ananya", "We're switching the axolotl capsule orders to Shiprocket instead of Delhivery, that's final."),
        ("Rohit", "Delhivery missed three axolotl pickups.")]


@seeded
def test_later_meeting_supersedes_an_earlier_decision_only_explicitly_and_keeps_history(app):
    c = login(app, ANANYA)
    a = make(c, "wovenwhale", "Quokka courier", EARLY, "2025-03-04T05:00:00+00:00")
    analyse(c, "wovenwhale", a)
    b = make(c, "wovenwhale", "Quokka courier change", LATE, "2025-03-11T05:00:00+00:00")
    ib = analyse(c, "wovenwhale", b)
    ua, ub = utts(c, "wovenwhale", a), utts(c, "wovenwhale", b)
    d, = ib["decisions"]
    assert d["supersedes"]["utterance_id"] == ua[EARLY[0][1]] and d["supersedes"]["same_meeting"] is False
    assert d["supersedes"]["conversation_id"] == a and d["status"] == "accepted" and d["current"] is True
    ia = c.get(f"/api/sunday/b/wovenwhale/conversations/{a}/insights").json()
    assert ia["decisions"] == []  # no longer current ...
    w, = ia["withdrawn_decisions"]  # ... but kept as history, with what replaced it and where
    assert (w["status"], w["by_later_meeting"], w["withdrawn_by_utterance_id"]) == ("superseded", True, ub[LATE[0][1]])
    assert w["superseded_by"]["conversation_id"] == b and w["superseded_by"]["text"] == LATE[0][1]
    # idempotent in either order of re-analysis
    analyse(c, "wovenwhale", a)
    analyse(c, "wovenwhale", b)
    ia = c.get(f"/api/sunday/b/wovenwhale/conversations/{a}/insights").json()
    assert ia["decisions"] == [] and [w["status"] for w in ia["withdrawn_decisions"]] == ["superseded"]
    # only the current decision is searchable as a decision; Ask lists the old one only as history, labelled
    hits = c.get("/api/sunday/b/wovenwhale/memory", params={"q": "axolotl capsule"}).json()["items"]
    assert [h["text"] for h in hits if h["kind"] == "decision" and "axolotl" in h["text"]] == [LATE[0][1]]
    ans = ask(c, "Which axolotl meeting decisions were withdrawn or replaced?")
    hist = [ln for ln in ans.splitlines() if "Delhivery for the axolotl" in ln]
    assert hist and all(ln.startswith("• [replaced]") for ln in hist), ans
    with psycopg.connect(OWNER_URL) as o:  # nothing was deleted: both rows exist
        n = o.execute("select count(*) from sd.meeting_outputs where conversation_id in (%s, %s) and kind in ('decision', 'withdrawn_decision')",
                      (a, b)).fetchone()[0]
    assert n == 2


@seeded
def test_later_meeting_that_merely_differs_supersedes_nothing(app):
    c = login(app, ANANYA)
    a = make(c, "wovenwhale", "Quokka mugs", [("Ananya", "We're going with 40 axolotl mugs for the gift box.")], "2025-03-04T05:00:00+00:00")
    b = make(c, "wovenwhale", "Quokka mugs again", [("Ananya", "We're going with 60 axolotl mugs for the gift box.")], "2025-03-11T05:00:00+00:00")
    analyse(c, "wovenwhale", a)
    analyse(c, "wovenwhale", b)
    for cid in (a, b):  # contradictory without change wording: both current, each shown with its own meeting and date
        ins = c.get(f"/api/sunday/b/wovenwhale/conversations/{cid}/insights").json()
        assert len(ins["decisions"]) == 1 and ins["withdrawn_decisions"] == []
    hits = [h for h in c.get("/api/sunday/b/wovenwhale/memory", params={"q": "axolotl mugs"}).json()["items"] if h["kind"] == "decision" and "axolotl" in h["text"]]
    assert {h["conversation_id"] for h in hits} == {a, b}


@seeded
def test_withdrawal_in_a_later_meeting_withdraws_the_earlier_decision_and_its_memory(app):
    from secondseat.db import get_engine
    from secondseat.sunday import memory_engine as ME
    from conftest import scoped
    c = login(app, ANANYA)
    a = make(c, "wovenwhale", "Quokka loyalty", [("Ananya", "We've decided to launch the axolotl loyalty card in May.")],
             "2025-03-04T05:00:00+00:00")
    analyse(c, "wovenwhale", a)
    with get_engine().connect() as conn:
        scoped(ME).extract_from_meeting(conn, "wovenwhale", a)
        conn.commit()
    b = make(c, "wovenwhale", "Quokka loyalty off", [("Ananya", "Printing costs doubled."),
                                                     ("Ananya", "We're dropping the axolotl loyalty card.")], "2025-03-11T05:00:00+00:00")
    ib = analyse(c, "wovenwhale", b)
    assert ib["decisions"] == [] and [w["withdraws"]["conversation_id"] for w in ib["withdrawals"]] == [a]
    ia = c.get(f"/api/sunday/b/wovenwhale/conversations/{a}/insights").json()
    assert ia["decisions"] == [] and ia["withdrawn_decisions"][0]["status"] == "withdrawn"
    with get_engine().connect() as conn:  # what the memory.extract_meeting job runs for the later meeting
        scoped(ME).extract_from_meeting(conn, "wovenwhale", b)
        conn.commit()
    with psycopg.connect(OWNER_URL) as o:
        st = o.execute("select status from sd.memories where business_id = 'wovenwhale' and source_type = 'meeting' and source_id like %s",
                       (f"{a}:%",)).fetchall()
    assert st and all(s == "outdated" for (s,) in st)
    ans = ask(c, "What did we decide about the axolotl loyalty card?")
    assert not any(ln.lstrip("• ").lower().startswith(("decision", "decided")) and "loyalty" in ln.lower() for ln in ans.splitlines()), ans


@seeded
def test_in_meeting_lifecycle_is_stored_with_status_relationships_and_timestamped_evidence(app):
    c = login(app, ANANYA)
    lines = [("Kabir", "Final call: we order 500 metres of zebrafinch khadi at 120 rupees a metre."),
             ("Meera", "Correction, the agreed rate was 125 rupees a metre, not 120."),
             ("Kabir", "Right, 500 metres at 125 rupees then."),
             ("Priya", "Maybe we should also order zebrafinch silk."),
             ("Ananya", "No, not this season."),
             ("Ananya", "We're going with Razorpay for the zebrafinch checkout."),
             ("Kabir", "I'll set up the Razorpay zebrafinch account by Friday."),
             ("Ananya", "Forget that, we're switching to Cashfree for the zebrafinch checkout.")]
    cid = make(c, "wovenwhale", "Zebrafinch terms", lines, "2025-03-04T05:00:00+00:00")
    ins = analyse(c, "wovenwhale", cid)
    u = utts(c, "wovenwhale", cid)
    cur = {d["text"]: d for d in ins["decisions"]}
    assert set(cur) == {lines[2][1], lines[7][1]}
    assert [e["utterance_id"] for e in cur[lines[2][1]]["evidence"]] == [u[lines[1][1]], u[lines[2][1]]]
    assert all(e["at"] for d in ins["decisions"] for e in d["evidence"])  # timestamps when available
    hist = {h["text"]: h for h in ins["decision_history"]}
    assert hist[lines[0][1]]["status"] == "superseded" and hist[lines[0][1]]["superseded_by"]["utterance_id"] == u[lines[2][1]]
    assert hist[lines[5][1]]["status"] == "superseded" and hist[lines[5][1]]["withdrawn_by_utterance_id"] == u[lines[7][1]]
    assert hist[lines[3][1]]["status"] == "rejected" and hist[lines[3][1]]["rejected_by_utterance_id"] == u[lines[4][1]]
    assert all(e["utterance_id"] in u.values() for h in ins["decision_history"] for e in h["evidence"])  # never another meeting's lines
    acts = {a["text"]: a for a in ins["action_items"]}
    assert acts[lines[6][1]]["status"] == "cancelled" and acts[lines[6][1]]["cancelled_by_utterance_id"] == u[lines[7][1]]
    opened = c.get("/api/sunday/b/wovenwhale/actions/open").json()["items"]
    assert not any("Razorpay zebrafinch" in a["text"] for a in opened)  # a cancelled task is never overdue
    with psycopg.connect(OWNER_URL) as o:
        rows_ = o.execute("select kind, status from sd.meeting_outputs where conversation_id = %s and kind <> 'summary' and kind <> 'topic'",
                          (cid,)).fetchall()
    assert ("withdrawn_decision", "superseded") in rows_ and ("decision", "accepted") in rows_ and ("proposal", "rejected") in rows_
    assert ("action_item", "cancelled") in rows_


@seeded
def test_overdue_tasks_ownership_and_missing_owners_or_deadlines(app):
    c = login(app, ANANYA)
    lines = [("Ananya", "Rohit, send the zebrafinch invoice by Friday."),  # addressed: owner Rohit, due
             ("Meera", "I'll check the zebrafinch stock."),                   # the speaker's own task, no deadline
             ("Ananya", "Call the zebrafinch printer before Friday."),         # no addressee: no owner, due
             ("Priya", "We'll review the zebrafinch numbers.")]                # we: no single owner, no deadline
    cid = make(c, "wovenwhale", "Zebrafinch tasks", lines, "2025-03-04T05:00:00+00:00")  # a Tuesday, long past
    ins = analyse(c, "wovenwhale", cid)
    got = {a["text"]: (a["owner"], a["due"]) for a in ins["action_items"]}
    assert got == {lines[0][1]: ("Rohit", "2025-03-07"), lines[1][1]: ("Meera", None), lines[2][1]: (None, "2025-03-07"),
                   lines[3][1]: (None, None)}
    opened = [a for a in c.get("/api/sunday/b/wovenwhale/actions/open").json()["items"] if a["source"]["conversation_id"] == cid]
    assert {a["text"] for a in opened if a["overdue"]} == {lines[0][1], lines[2][1]}
    ans = ask(c, "Which tasks are overdue?")
    assert "zebrafinch invoice" in ans and "owner Rohit" in ans and "owner not stated" in ans


@seeded
def test_previous_meeting_and_decisions_by_date(app):
    c = login(app, ANANYA)
    a = make(c, "wovenwhale", "Wombat planning", [("Ananya", "We've decided to stock wombat scarves in red.")], "2025-02-03T05:00:00+00:00")
    b = make(c, "wovenwhale", "Wombat follow-up", [("Ananya", "We've decided to price the wombat scarves at 799 rupees."),
                                                  ("Rohit", "Should we also make wombat caps?")],
             datetime.now(timezone.utc).isoformat())  # the latest meeting
    analyse(c, "wovenwhale", a)
    analyse(c, "wovenwhale", b)
    ans = ask(c, "What did we decide in the previous meeting?")
    assert "Wombat follow-up" in ans and "799 rupees" in ans and "in red" not in ans, ans
    day = c.get("/api/sunday/b/wovenwhale/memory", params={"q": "wombat 2025-02-03"}).json()["items"]
    assert day and {h["conversation_id"] for h in day} == {a}
    assert any(h["kind"] == "decision" and "in red" in h["text"] for h in day)


@seeded
def test_search_and_links_never_cross_meetings_or_businesses(app):
    w, kr = login(app, ANANYA), login(app, RAVI)
    a = make(w, "wovenwhale", "Platypus courier", [("Ananya", "We're going with Delhivery for the platypus bundle orders.")],
             "2025-03-04T05:00:00+00:00")
    analyse(w, "wovenwhale", a)
    # a kirana meeting that states a change on the same words must not supersede WovenWhale's decision
    kc = make(kr, "kirana", "Platypus", [("Ravi", "We're switching the platypus bundle orders to Shiprocket instead of Delhivery, final.")],
              "2025-03-11T05:00:00+00:00")
    ik = analyse(kr, "kirana", kc)
    assert ik["decisions"][0]["supersedes"] is None
    iw = w.get(f"/api/sunday/b/wovenwhale/conversations/{a}/insights").json()
    assert len(iw["decisions"]) == 1 and iw["withdrawn_decisions"] == []
    assert all(h["conversation_id"] == kc for h in kr.get("/api/sunday/b/kirana/memory", params={"q": "platypus"}).json()["items"])
    assert all(h["conversation_id"] != kc for h in w.get("/api/sunday/b/wovenwhale/memory", params={"q": "platypus"}).json()["items"])
    # another business's meeting is a 404, identical to a missing one
    assert kr.get(f"/api/sunday/b/wovenwhale/conversations/{a}/insights").status_code in (403, 404)
    assert kr.get(f"/api/sunday/b/kirana/conversations/{a}/insights").status_code == 404

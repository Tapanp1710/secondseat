"""Conditional decisions in WovenWhale meetings (owner-approved policy, round 5; secondseat/sunday/conditional.py, migration 0038).

"If the samples look good, we're going with Jaipur." is a CONDITIONAL decision: recorded with its verbatim condition, evidence
line and speaker, never an accepted decision, and the tasks that depend on it are blocked (never open, never overdue). A later
line that confirms the condition AND the commitment makes it accepted (same meeting or a later one, with evidence); a failed
condition or a withdrawal is recorded with its evidence; nothing is ever inferred (time, silence, "ok", someone else's good
news, a different condition); ambiguity becomes needs_clarification. English, Hindi (romanised and Devanagari), Telugu
(romanised and script) and code-switched lines.
"""
from __future__ import annotations

import datetime as dt

import psycopg
import pytest

from secondseat.sunday.conditional import parse
from secondseat.sunday.meeting_extract import analyse_meeting

T = dt.date(2026, 11, 17)


def run(*pairs, today=T):
    return analaw([{"id": i + 1, "speaker": s, "text": t} for i, (s, t) in enumerate(pairs)], today)


def analaw(utts, today):
    return analyse_meeting(utts, today)


def conds(r):
    return {k["utterance_id"]: k for k in r["conditional_decisions"]}


def dec_ids(r):
    return [d["utterance_id"] for d in r["decisions"]]


def acts(r):
    return {a["utterance_id"]: a for a in r["action_items"]}


# ───────────── detection: the condition is separated from the consequence, verbatim ─────────────

@pytest.mark.parametrize("text,condition", [
    ("If the samples look good, we're going with Jaipur.", "If the samples look good"),
    ("We'll go with Jaipur if the samples look good.", "if the samples look good"),
    ("ok if Guntur samples pass the shrink test, we move shirts to Guntur", "if Guntur samples pass the shrink test"),
    ("If the edits come back within two days, we launch on the twentieth; otherwise we slide to the twenty-third.",
     "If the edits come back within two days"),
    ("Once the GST number comes through, we will open the Pune store.", "Once the GST number comes through"),
    # Hindi, romanised and Devanagari
    ("agar Jaipur wale 15 din mein sample bhej de toh 2 naye prints launch karenge", "agar Jaipur wale 15 din mein sample bhej de"),
    ("अगर Bagru का trial batch ठीक निकला तो 30% order उनको देंगे", "अगर Bagru का trial batch ठीक निकला"),
    ("Teal tabhi lenge agar Jaipur wale dye-lot consistency ki guarantee dein; warna olive.",
     "agar Jaipur wale dye-lot consistency ki guarantee dein"),
    ("Jab naya stock aa jaye tab sale shuru karenge.", "Jab naya stock aa jaye"),
    # Telugu, romanised and script
    ("varsham padakapothe Golconda lo cheddam", "varsham padakapothe"),
    ("vallu 200 sarees commit cheste 30% advance istham", "vallu 200 sarees commit cheste"),
    ("Permission two weeks lo vasthe Golconda lo shoot cheddam; lekapothe studio lo.", "Permission two weeks lo vasthe"),
    ("samples బాగుంటే Jaipur తో వెళ్దాం", "samples బాగుంటే"),
    # code-switched
    ("Agar samples look good, toh hum Jaipur ke saath jayenge nahi, Jaipur se order karenge.", "Agar samples look good"),
    ("Sare, December twentieth ki saree stock fifteen kante ekkuva unte, sarees ki twelve percent isdam.",
     "December twentieth ki saree stock fifteen kante ekkuva unte"),
])
def test_conditional_commitments_are_detected_with_the_condition_verbatim(text, condition):
    p = parse(text)
    assert p is not None and p["kind"] == "group", (text, p)
    assert p["condition"] == condition and condition in text
    assert p["consequence"] and p["consequence"] in text


@pytest.mark.parametrize("text", [
    "What if we skip silk entirely this season?",                         # hypothetical question
    "Suppose the samples are good, we'd go with Jaipur.",                 # hypothetical
    "Imagine if we got the Jaipur printer to do it.",
    "If the samples look good, maybe we could go with Jaipur.",           # conditional proposal: no commitment
    "If it's 2000 at the same rate, I'd say we switch.",
    "Are we going with Jaipur if the samples are good?",                  # a question
    "Agar sample achha aaya toh dekhenge.",                               # "we'll see": no commitment
    "outdoor ayithe light baguntundi",                                    # an opinion, not a commitment
    "Ayithe fifty each cheddam.",                                         # "ayithe" = "then": no condition
    "Even if sales drop, we keep the price.",                             # concessive: unconditional
    "If we pay the advance, they'll ship by Friday.",                     # someone else's action
    "We'll add more staff if needed.",                                    # vague condition
    "Let us ask for forty-five, but we will accept thirty if they insist.",  # the main clause is unconditional
    "If we go above 5,000 we fall out of the Myntra price band. Period.",  # a consequence, not a commitment
    "Okavela saree stock ekkuvaga unte, sarees ni kuda include cheddama?",  # Telugu question
])
def test_hypotheticals_questions_and_unagreed_conditional_proposals_are_not_conditional_decisions(text):
    p = parse(text)
    assert p is None or p["kind"] != "group", (text, p)
    r = run(("Ananya", text))
    assert r["conditional_decisions"] == [], text
    if text not in UNCONDITIONAL:  # those two are ordinary decisions of the group (the condition is a detail, not a gate)
        assert r["decisions"] == [], text


UNCONDITIONAL = {"We'll add more staff if needed.", "Let us ask for forty-five, but we will accept thirty if they insist.",
                 "Even if sales drop, we keep the price."}


def test_a_conditional_decision_is_recorded_never_accepted_and_keeps_condition_evidence_and_speaker():
    r = run(("Kabir", "The Jaipur printer sent a quote."), ("Ananya", "If the samples look good, we're going with Jaipur."),
            ("Meera", "Okay."))
    assert r["decisions"] == []  # a vague "Okay." confirms nothing
    k = conds(r)[2]
    assert (k["status"], k["condition"], k["speaker"], k["utterance_id"]) == ("conditional", "If the samples look good", "Ananya", 2)
    assert k["consequence"] == "we're going with Jaipur" and 2 in k["evidence"]
    assert [h["status"] for h in r["decision_history"] if h["utterance_id"] == 2] == ["conditional"]


def test_conditional_proposal_nobody_commits_to_is_a_proposal_and_one_agreed_to_is_conditional_not_accepted():
    r = run(("Kabir", "If the samples look good, we should go with Jaipur."), ("Meera", "The courier is late again."))
    assert r["decisions"] == [] and r["conditional_decisions"] == []
    r = run(("Kabir", "If the samples look good, we should go with Jaipur."), ("Ananya", "I agree."))
    assert r["decisions"] == []
    k = conds(r)[1]
    assert k["status"] == "conditional" and k["ratified_by"]["utterance_id"] == 2


# Regressions (each failed before conditional.py: the line was reported as an accepted, unconditional decision)
@pytest.mark.parametrize("pairs", [
    [("Ananya", "vallu 200 sarees commit cheste 30% advance istham")],                                   # dev10 d10m29
    [("Ananya", "Teal tabhi lenge agar Jaipur wale dye-lot consistency ki guarantee dein; warna olive.")],  # dev11 d11m16
    [("Ananya", "Jab naya stock aa jaye tab sale shuru karenge.")],
    [("Kabir", "If the samples look good, we should go with Jaipur."), ("Ananya", "I agree.")],          # agreed, still conditional
    [("Pooja", "shoot location, Golconda aa studio aa?"), ("Ananya", "varsham padakapothe Golconda lo cheddam"),
     ("Sandeep", "permit kavali kada akkada")],                                                          # dev10 d10m24
])
def test_regression_conditional_lines_are_not_accepted_decisions(pairs):
    r = run(*pairs)
    assert r["decisions"] == [], pairs
    assert [k["status"] for k in r["conditional_decisions"]] == ["conditional"]


# ───────────── in-meeting lifecycle ─────────────

def test_confirmation_of_condition_and_commitment_in_the_same_meeting_makes_it_accepted_with_evidence():
    r = run(("Ananya", "If the samples look good, we're going with Jaipur."), ("Kabir", "Let me chase the courier."),
            ("Meera", "Samples came in great, so Jaipur it is."))
    k = conds(r)[1]
    assert k["status"] == "accepted" and k["resolved_by"]["utterance_id"] == 3 and k["condition_evidence"]["utterance_id"] == 3
    d, = r["decisions"]
    assert d["condition_met"]["condition"] == "If the samples look good" and d["condition_met"]["confirmed_by"]["utterance_id"] == 3


def test_condition_reported_by_one_speaker_and_go_ahead_by_another_confirms_it():
    # d10m08 shape: the condition is met (a number above the threshold), then the decider commits
    r = run(("Ananya", "if Diwali orders cross 2000, we take a temp helper for November"),
            ("Raghu", "orders already 2150 as of this morning"),
            ("Ananya", "oh nice. then yes, temp helper for November. done"))
    k = conds(r)[1]
    assert (k["status"], k["condition_evidence"]["utterance_id"], k["resolved_by"]["utterance_id"]) == ("accepted", 2, 3)
    assert r["decisions"] and r["decisions"][0]["status"] == "accepted"


def test_hindi_and_telugu_confirmations():
    r = run(("Ananya", "Agar woh five hundred metres ke order pe four fifty hold karte hain, toh hum five hundred metres order karenge."),
            ("Kabir", "Abhi unka reply aa gaya: they have agreed to four fifty for five hundred metres."),
            ("Ananya", "Badhiya, toh five hundred metres final, order kar dete hain."))
    assert conds(r)[1]["status"] == "accepted"
    r = run(("Ananya", "Permission two weeks lo vasthe Golconda lo shoot cheddam; lekapothe studio lo."),
            ("Harini", "Golconda permission vachindi, ninne approve chesaru."),
            ("Ananya", "Super, appudu Golconda lo shoot cheddam."))
    k = conds(r)[1]
    assert k["status"] == "accepted" and k["alternative"] == "lekapothe studio lo"


def test_failed_condition_is_recorded_with_evidence_and_nothing_is_decided():
    r = run(("Ananya", "If the samples look good, we're going with Jaipur."), ("Kabir", "Kabir, send the PO to Jaipur by Friday."),
            ("Meera", "The Jaipur samples were bad, the colour bled."))
    k = conds(r)[1]
    assert k["status"] == "condition_failed" and k["condition_evidence"]["utterance_id"] == 3
    assert r["decisions"] == []
    r = run(("Ananya", "if Diwali orders cross 2000, we take a temp helper for November"), ("Raghu", "orders are only 1400 so far"))
    assert conds(r)[1]["status"] == "condition_failed"


def test_withdrawn_conditional_proposal_is_recorded_as_withdrawn():
    r = run(("Ananya", "If the samples look good, we're going with Jaipur."), ("Kabir", "Jaipur's rates went up again."),
            ("Ananya", "Forget the Jaipur plan."))
    k = conds(r)[1]
    assert k["status"] == "withdrawn" and k["resolved_by"]["utterance_id"] == 3 and r["decisions"] == []
    r = run(("Ananya", "We're going with Delhivery for the kurtas."), ("Ananya", "If the samples look good, we're going with Jaipur."),
            ("Ananya", "Actually, scrap that."))
    assert conds(r)[2]["status"] == "withdrawn" and dec_ids(r) == [1]  # the anaphor withdraws the latest: the conditional


@pytest.mark.parametrize("later", [
    [("Meera", "A week has passed.")],                                       # time passing
    [("Meera", "Okay."), ("Kabir", "Sure.")],                                # vague acknowledgements
    [("Kabir", "Diwali sales were great this week!")],                       # someone else's unrelated good news
    [("Kabir", "The Surat samples look good.")],                             # a different condition (another supplier)
    [("Kabir", "The samples should come on Thursday.")],                     # a future, not an outcome
    [("Kabir", "Will the samples be good?")],                                # a question
    [("Kabir", "If the samples are late, we'll call them.")],                # another conditional
])
def test_satisfaction_is_never_inferred(later):
    r = run(("Ananya", "If the Jaipur samples look good, we're going with Jaipur for the block prints."), *later)
    assert conds(r)[1]["status"] == "conditional", later
    assert r["decisions"] == []


def test_ambiguous_confirmation_needs_clarification():
    # condition reported met, nobody commits
    r = run(("Ananya", "If the samples look good, we're going with Jaipur."), ("Kabir", "The samples look good."),
            ("Meera", "The courier is late again."), ("Rohit", "Lunch?"))
    k = conds(r)[1]
    assert k["status"] == "needs_clarification" and k["clarification"] and k["condition_evidence"]["utterance_id"] == 2
    assert r["decisions"] == []
    # a negated condition: whether it held is not decided by a word list
    r = run(("Ananya", "Agar landlord eight percent pe nahi maanta, toh hum ten percent tak accept karenge."),
            ("Deepak", "Landlord ne eight percent pe baat ki."))
    assert conds(r)[1]["status"] == "needs_clarification"


def test_dependent_actions_are_blocked_never_overdue_then_follow_the_outcome():
    cond = ("Ananya", "If the Jaipur samples look good, we're going with Jaipur for the block prints.")
    po = ("Ananya", "Kabir, send the purchase order to Jaipur by Friday.")
    prereq = ("Lakshmi", "I'll get the samples checked by Wednesday.")
    r = run(cond, prereq, po)
    a = acts(r)
    assert a[3]["status"] == "blocked" and a[3]["depends_on"]["utterance_id"] == 1
    assert a[3]["depends_on"]["condition"] == "If the Jaipur samples look good"
    assert a[2]["status"] == "open"  # checking the condition is a prerequisite, not a dependent task
    r = run(cond, prereq, po, ("Meera", "The Jaipur samples look great, so Jaipur it is."))
    assert acts(r)[3]["status"] == "open"
    r = run(cond, prereq, po, ("Meera", "The Jaipur samples were bad."))
    assert acts(r)[3]["status"] == "cancelled" and acts(r)[3]["cancelled_by"]["utterance_id"] == 4
    # a first person conditional commitment is a blocked task, not a decision
    r = run(("Rohit", "If the samples pass, I'll raise the PO by Friday."))
    assert r["decisions"] == [] and acts(r)[1]["status"] == "blocked" and acts(r)[1]["owner"] == "Rohit"


def test_unknown_speaker_stays_unknown():
    r = run((None, "If the samples look good, we're going with Jaipur."))
    k = conds(r)[1]
    assert k["speaker"] == "Unknown speaker" and k["status"] == "conditional"


def test_dev10_dev11_conditional_labels_are_found_with_lifecycle():
    """Development data (dev10 informal, dev11 formal; independent authors): every labelled conditional is found, none extra,
    and the two in-meeting confirmations (d10m08, d11m14) are accepted with the confirming line as a current decision."""
    import json
    from pathlib import Path
    fx = Path(__file__).resolve().parents[1] / "secondseat" / "sunday" / "fixtures"
    seen = {}
    for name in ("wovenwhale_meetings_dev10.json", "wovenwhale_meetings_dev11.json"):
        for m in json.loads((fx / name).read_text(encoding="utf-8"))["meetings"]:
            out = analaw([{"id": i + 1, "speaker": s, "text": t} for i, (s, t) in enumerate(m["utterances"])],
                         dt.date.fromisoformat(m["date"]))
            gold = {c["u"] for c in m["truth"].get("conditional", [])}
            assert {k["utterance_id"] for k in out["conditional_decisions"]} == gold, m["id"]
            for k in out["conditional_decisions"]:
                assert k["condition"] in m["utterances"][k["utterance_id"] - 1][1]
                assert k["utterance_id"] not in dec_ids(out) or k["status"] == "accepted"
                seen[(m["id"], k["utterance_id"])] = k["status"]
    assert seen[("d10m08", 7)] == "accepted" and seen[("d11m14", 3)] == "accepted"
    assert sum(1 for s in seen.values() if s == "conditional") >= 15


# ───────────── storage, API, memory, Ask, overdue, cross-meeting, redaction (needs the database) ─────────────

from test_sunday_api import ANANYA, OWNER_URL, k, login, seeded  # noqa: E402
from test_sunday_meetings_intel import CREATED, make, purge  # noqa: E402,F401
from test_sunday_meetings_intel import _cleanup  # noqa: E402,F401  autouse: leaves no meetings behind

B = "wovenwhale"
# synthetic topic words that occur in no seeded meeting
COND_LINE = "If the pangolin samples look good, we're going with the narwhal printer for the pangolin prints."
EARLY = [("Ananya", COND_LINE),
         ("Ananya", "Kabir, send the pangolin purchase order to the narwhal printer by tomorrow."),
         ("Lakshmi", "I'll get the pangolin samples checked by Wednesday.")]


def analyse(c, cid):
    r = c.post(f"/api/sunday/b/{B}/conversations/{cid}/analyse")
    assert r.status_code == 200, r.text
    return r.json()


def insights(c, cid):
    return c.get(f"/api/sunday/b/{B}/conversations/{cid}/insights").json()


def ask(c, q):
    r = c.post(f"/api/sunday/b/{B}/ask", json={"question": q})
    assert r.status_code == 200, r.text
    return r.json()["answer"]


def _early(c, started="now() - interval '10 days'"):
    a = make(c, B, "Pangolin print sync", EARLY, "2025-03-04T05:00:00+00:00")
    with psycopg.connect(OWNER_URL) as o:
        o.execute(f"update sd.conversations set started_at = {started} where id = %s", (a,))
    return a, analyse(c, a)


@seeded
def test_api_exposes_condition_status_evidence_and_blocked_actions_and_overdue_excludes_them(app):
    c = login(app, ANANYA)
    a, ins = _early(c)
    assert ins["decisions"] == []
    k, = ins["conditional_decisions"]
    assert (k["status"], k["condition"], k["speaker"], k["current"]) == ("conditional", "If the pangolin samples look good", "Ananya", False)
    assert k["consequence"].startswith("we're going with the narwhal printer") and k["evidence"][0]["utterance_id"] == k["utterance_id"]
    po = next(x for x in ins["action_items"] if "purchase order" in x["text"])
    assert po["status"] == "blocked" and po["depends_on"]["utterance_id"] == k["utterance_id"]
    assert po["depends_on"]["condition"] == "If the pangolin samples look good" and po["due"] is not None
    assert k["blocked_actions"] == [po["utterance_id"]]
    assert [h["status"] for h in ins["decision_history"] if h["kind"] == "conditional_decision"] == ["conditional"]
    # the PO was due 9 days ago, but it waits on the condition: not open, not overdue
    items = c.get(f"/api/sunday/b/{B}/actions/open").json()["items"]
    mine = [i for i in items if i["source"]["conversation_id"] == a]
    assert [i["text"] for i in mine] == [EARLY[2][1]]  # the prerequisite stays an open task
    assert not any("purchase order" in i["text"] for i in mine)
    ans = ask(c, "Which action items are overdue?")
    assert "pangolin purchase order" not in ans and "wait on a conditional decision" in ans, ans


@seeded
def test_ask_and_memory_answer_a_conditional_decision_as_conditional_never_as_a_fact(app):
    from conftest import scoped
    from secondseat.db import get_engine
    from secondseat.sunday import memory_engine as ME
    c = login(app, ANANYA)
    a, _ = _early(c, "now()")
    with get_engine().connect() as conn:  # what the memory.extract_meeting job runs
        scoped(ME).extract_from_meeting(conn, B, a)
        conn.commit()
    with psycopg.connect(OWNER_URL) as o:
        n = o.execute("""select count(*) from sd.memories where business_id = %s and source_type = 'meeting'
                         and source_id like %s and content ilike '%%narwhal%%'""", (B, f"{a}:%")).fetchone()[0]
    assert n == 0  # neither the conditional decision nor the task blocked by it is remembered as a fact
    hits = c.get(f"/api/sunday/b/{B}/memory", params={"q": "narwhal printer"}).json()["items"]
    ch = [h for h in hits if h["kind"] == "conditional_decision"]
    assert ch and ch[0]["condition"] == "If the pangolin samples look good" and ch[0]["conditional_status"] == "conditional"
    assert not any(h["kind"] == "decision" and "narwhal" in h["text"] for h in hits)
    ans = ask(c, "What did we decide in the meeting about the narwhal printer?")
    line = next(ln for ln in ans.splitlines() if "narwhal" in ln)
    assert line.startswith("• [conditional decision]") and "only IF the pangolin samples look good" in line, ans
    assert "not in force" in line
    assert not any(ln.lstrip("• ").lower().startswith(("decision", "decided")) and "narwhal" in ln for ln in ans.splitlines())


@seeded
def test_later_meeting_confirms_with_evidence_unblocks_the_task_and_is_idempotent(app):
    c = login(app, ANANYA)
    a, _ = _early(c, "now() - interval '3 days'")
    b = make(c, B, "Pangolin samples back", [("Meera", "The pangolin samples came in great."),
                                              ("Ananya", "Then we're going with the narwhal printer for the pangolin prints.")],
             "2025-03-11T05:00:00+00:00")
    with psycopg.connect(OWNER_URL) as o:
        o.execute("update sd.conversations set started_at = now() where id = %s", (b,))
    ib = analyse(c, b)
    assert len(ib["condition_resolutions"]) == 1 and ib["condition_resolutions"][0]["status"] == "accepted"
    ia = insights(c, a)
    k, = ia["conditional_decisions"]
    assert k["status"] == "accepted" and k["by_later_meeting"] is True
    assert k["resolved_by"]["conversation_id"] == b and k["condition_evidence"]["text"] == "The pangolin samples came in great."
    po = next(x for x in ia["action_items"] if "purchase order" in x["text"])
    assert po["status"] == "open"
    # idempotent in either order; re-analysing the earlier meeting keeps the later meeting's confirmation
    analyse(c, a)
    analyse(c, b)
    analyse(c, a)
    ia = insights(c, a)
    assert [x["status"] for x in ia["conditional_decisions"]] == ["accepted"]
    assert next(x for x in ia["action_items"] if "purchase order" in x["text"])["status"] == "open"


@seeded
def test_later_meeting_failure_cancels_and_unrelated_news_or_time_changes_nothing(app):
    c = login(app, ANANYA)
    a, _ = _early(c, "now() - interval '5 days'")
    b = make(c, B, "Unrelated news", [("Kabir", "Diwali sales were great this week!"), ("Meera", "Okay.")], "2025-03-11T05:00:00+00:00")
    with psycopg.connect(OWNER_URL) as o:
        o.execute("update sd.conversations set started_at = now() - interval '2 days' where id = %s", (b,))
    analyse(c, b)
    assert [x["status"] for x in insights(c, a)["conditional_decisions"]] == ["conditional"]
    f = make(c, B, "Pangolin samples failed", [("Lakshmi", "The pangolin samples were bad, the narwhal colours bled.")],
             "2025-03-12T05:00:00+00:00")
    with psycopg.connect(OWNER_URL) as o:
        o.execute("update sd.conversations set started_at = now() where id = %s", (f,))
    analyse(c, f)
    ia = insights(c, a)
    k, = ia["conditional_decisions"]
    assert k["status"] == "condition_failed" and k["resolved_by"]["conversation_id"] == f
    po = next(x for x in ia["action_items"] if "purchase order" in x["text"])
    assert po["status"] == "cancelled"
    # the link disappears (as when the later meeting's re-analysis no longer finds it): the conditional is open again, and
    # its task is blocked again
    with psycopg.connect(OWNER_URL) as o:
        o.execute("delete from sd.meeting_outputs where conversation_id = %s and kind = 'condition_resolution'", (f,))
    analyse(c, b)
    assert [x["status"] for x in insights(c, a)["conditional_decisions"]] == ["conditional"]
    assert next(x for x in insights(c, a)["action_items"] if "purchase order" in x["text"])["status"] == "blocked"


@seeded
def test_later_meeting_withdrawal_withdraws_the_conditional_decision_and_cancels_its_task(app):
    c = login(app, ANANYA)
    a, _ = _early(c, "now() - interval '3 days'")
    # words of no other meeting: a withdrawal that also matches an earlier current decision withdraws that decision first
    w = make(c, B, "Pangolin plan dropped", [("Ananya", "Narwhal costs doubled."),
                                             ("Ananya", "We're dropping the narwhal pangolin plan.")],
             "2025-03-11T05:00:00+00:00")
    with psycopg.connect(OWNER_URL) as o:
        o.execute("update sd.conversations set started_at = now() where id = %s", (w,))
    iw = analyse(c, w)
    assert [r["status"] for r in iw["condition_resolutions"]] == ["withdrawn"]
    ia = insights(c, a)
    k, = ia["conditional_decisions"]
    assert k["status"] == "withdrawn" and k["by_later_meeting"] is True and k["resolved_by"]["conversation_id"] == w
    assert next(x for x in ia["action_items"] if "purchase order" in x["text"])["status"] == "cancelled"


@seeded
def test_redaction_masks_the_condition_and_constraints_hold(app):
    c = login(app, ANANYA)
    a, _ = _early(c, "now()")
    r = c.post(f"/api/sunday/b/{B}/conversations/{a}/redact",
               json={"reason": "consent withdrawn", "idempotency_key": k(), "confirm": True})
    assert r.status_code == 200, r.text
    with psycopg.connect(OWNER_URL) as o:
        rows = o.execute("select condition_text, text from sd.meeting_outputs where conversation_id = %s and condition_text is not null",
                         (a,)).fetchall()
        assert rows and all("pangolin" not in (ct or "") and "pangolin" not in t for ct, t in rows)
        utt = o.execute("select id from sd.utterances where conversation_id = %s limit 1", (a,)).fetchone()[0]
        o.execute("savepoint s")
        with pytest.raises(psycopg.errors.CheckViolation):  # a conditional decision always keeps its condition
            o.execute("""insert into sd.meeting_outputs(business_id, conversation_id, kind, text, status, utterance_id)
                         values (%s, %s, 'conditional_decision', 'x', 'conditional', %s)""", (B, a, utt))
        o.execute("rollback to savepoint s")
        with pytest.raises(psycopg.errors.CheckViolation):
            o.execute("""insert into sd.meeting_outputs(business_id, conversation_id, kind, text, status, condition_text)
                         values (%s, %s, 'conditional_decision', 'x', 'accepted_maybe', 'if x')""", (B, a))
        o.rollback()
    assert "pangolin" not in ask(c, "What did we decide in the meeting about the narwhal printer?").lower()

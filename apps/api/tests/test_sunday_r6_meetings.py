"""Kaira round 6, WovenWhale meeting intelligence (rules layer), policy-only build: the owner policies, each with a minimal
reproduction. Vague / relative deadlines keep the expression (due_text) and never get a date; blockers and dependencies are
extracted with evidence and hold the task they block (never open or overdue); owners only from an explicit assignment or a
self-commitment (false tasks and wrong owners removed); unknown speakers never own a task. Storage / API / Ask / redaction
tests at the end need the database."""
from __future__ import annotations

import datetime as dt

import psycopg
import pytest

from secondseat.sunday.meeting_extract import analyse_meeting

T = dt.date(2026, 11, 17)  # a Tuesday


def run(*pairs, today=T):
    return analyse_meeting([{"id": i + 1, "speaker": s, "text": t} for i, (s, t) in enumerate(pairs)], today)


def acts(r):
    return {a["utterance_id"]: a for a in r["action_items"]}


def dec_ids(r):
    return [d["utterance_id"] for d in r["decisions"]]


# ───────────── deadlines: vague expressions keep due_text, never a date ─────────────

@pytest.mark.parametrize("text,expr", [
    ("I'll send the report next week.", "next week"),
    ("Main agle hafte tak quote bhej dungi.", "agle hafte tak"),
    ("Nenu vachhe vaaram lo adugutha.", "vachhe vaaram lo"),
    ("Ok teen sau, main jaldi kar dungi.", "jaldi"),
    ("I'll file the papers by end of month.", "by end of month"),
    ("Main Diwali tak packing ka plan bana dunga.", "Diwali tak"),
    ("I'll get the quotes this week.", "this week"),
])
def test_vague_deadline_is_kept_verbatim_and_never_a_date(text, expr):
    a, = run(("Sam", text))["action_items"]
    assert a["due"] is None and a["due_text"] == expr


@pytest.mark.parametrize("text,due", [
    ("I'll send the report by Friday.", "2026-11-20"),
    ("Main kal tak bhej dungi.", "2026-11-18"),
    ("I'll call them in two days.", "2026-11-19"),
    ("Main is hafte rates nikaal ke rakhta hoon, Friday tak.", "2026-11-20"),  # a pinned day wins over "is hafte"
])
def test_pinned_deadlines_still_give_the_date(text, due):
    a, = run(("Sam", text))["action_items"]
    assert a["due"] == due and a["due_text"] is None


def test_an_unaddressed_instruction_with_only_a_vague_deadline_is_not_a_task():
    # dev12m17: "Toh tailoring se do log packing mein bhejo, Diwali tak." directs the business; nobody owns it
    assert run(("Ananya", "Toh tailoring se do log packing mein bhejo, Diwali tak."))["action_items"] == []


def test_recurring_weekday_is_no_deadline():
    a, = run(("Kabir", "Main margin report har Monday bhejunga."))["action_items"]
    assert a["due"] is None


# ───────────── owners: explicit assignment or self-commitment only ─────────────

def test_a_quoted_refused_commitment_is_not_the_speakers_task():
    # dev12m14: "Dekh leta hoon nahi, baat karo." refuses Nikhil's "I'll look into it"; Ananya does not own it
    r = run(("Nikhil", "Gateway wale se main baat kar lunga."), ("Ananya", "Dekh leta hoon nahi, baat karo. Is hafte."))
    assert all(a["owner"] != "Ananya" for a in r["action_items"])


def test_phone_asides_and_needs_and_deferred_answers_are_not_tasks():
    assert run(("Kiran", "[phone rings] one sec— yes, yes I'll call back— where were we."))["action_items"] == []
    assert run(("Kiran", "Ok. And I'll need the shirt samples, all five colours, by Monday, otherwise no shoot."))["action_items"] == []
    assert run(("Farhan", "I'll tell you after I see the cost sheet."))["action_items"] == []
    assert run(("Suresh", "Pune ka paisa abhi nahi aaya, aur Linen Mills ko do lakh dena hai is hafte."))["action_items"] == []


def test_unknown_speaker_commitment_has_no_owner():
    a, = run((None, "I'll send the quote by Friday."))["action_items"]
    assert a["owner"] is None and a["speaker"] == "Unknown speaker"


# ───────────── blockers / dependencies ─────────────

@pytest.mark.parametrize("text,waits", [
    ("So can't buy till we get cash.", "we get cash"),
    ("But he won't sign till he gets our GST certificate copy.", "he gets our GST certificate copy"),
    ("We can't launch without that fabric.", "that fabric"),
    ("Exception ka logic tab tak nahi ban sakta jab tak payment gateway wala API change na kare.", "payment gateway wala API change na kare"),
    ("Adi vachhe varaku rust cheyyalemu.", "Adi vachhe varaku"),
    ("Photos lekunda print avvadu.", "Photos lekunda"),
])
def test_blockers_are_extracted_with_what_they_wait_on(text, waits):
    b, = run(("Ananya", text))["blockers"]
    assert b["utterance_id"] == 1 and b["waits_on"] == waits


@pytest.mark.parametrize("text", ["If the samples pass we order 300.", "Can we launch without the fabric?",
                                  "Rohit said they can't ship till Monday."])
def test_conditions_questions_and_reported_speech_are_not_blockers(text):
    assert run(("Ananya", text))["blockers"] == []


def test_a_blocker_holds_the_task_it_blocks_and_links_to_it():
    r = run(("Ananya", "Padma, print the ID cards by Monday."),
            ("Padma", "Photos kavali, vaallu inka ivvaledu. Photos lekunda print avvadu."))
    a, = r["action_items"]
    b, = r["blockers"]
    assert a["status"] == "blocked" and a["due"] == "2026-11-23" and a["blocked_by"]["utterance_id"] == 2
    assert b["blocks"]["utterance_id"] == 1 and b["blocks_kind"] == "action"


# ───────────── decisions ─────────────

LEAD = ("Ananya", "Pooja, scan the PO and send it to Imran by Friday.")


def test_only_if_then_across_sentences_is_not_an_unconditional_decision():
    r = run(LEAD, ("Farhan", "Should we get some fabric from the Erode mill as backup?"),
            ("Ananya", "Only if Linen Mills says more than three weeks. Then we order a hundred metres from Erode."))
    assert dec_ids(r) == []


def test_every_new_output_quotes_its_line_verbatim():
    pairs = [LEAD, ("Padma", "Photos lekunda print avvadu."), ("Kiran", "I'll send the quote next week."),
             ("Sravani", "ఇస్తాం, ఈసారి కూడా. ఒక్కొక్కరికి అర కిలో."), ("Ananya", "We can't launch without that fabric.")]
    r = run(*pairs)
    for x in r["decisions"] + r["action_items"] + r["blockers"]:
        assert x["text"] in pairs[x["utterance_id"] - 1][1]


# ───────────── round-6 development sets: floors at the measured values (rules only, policy-only build) ─────────────
# dev12 (round-6 development) and dev13 (scored once on the r6/meet6 frozen candidate, then used for development there).
# Measured here (decisions P/R, actions P/R): dev12 0.769 (10/13) / 0.152 (10/66), 0.822 (37/45) / 0.607 (37/61);
# dev13 0.733 (22/30) / 0.265 (22/83), 0.885 (54/61) / 0.692 (54/78). Blockers dev12 14/14 (0 false), dev13 11/18 (0 false).
R6_FLOORS = {
    "dev12": {"decisions": (0.76, 0.15), "actions": (0.82, 0.60), "blockers": (1.0, 1.0)},
    "dev13": {"decisions": (0.73, 0.26), "actions": (0.88, 0.69), "blockers": (1.0, 0.61)},
}


@pytest.mark.parametrize("which", sorted(R6_FLOORS))
def test_round6_development_floors(monkeypatch, which):
    import test_sunday_meetings_eval as ME
    from secondseat.sunday import meeting_extract as MX
    monkeypatch.setattr(MX, "_model_on", lambda: False)  # rules only, in either SUNDAY_EMBED mode
    monkeypatch.setitem(ME.SETS, which, ME.FIXTURES / f"wovenwhale_meetings_{which}.json")
    ME.totals.cache_clear()
    try:
        t = ME.totals(which)
    finally:
        ME.totals.cache_clear()
    for cat, (pmin, rmin) in R6_FLOORS[which].items():
        sc = t["scores"][cat]
        assert sc["precision"] >= pmin and sc["recall"] >= rmin, (cat, sc)
    assert t["invented_owner"] == 0 and t["invented_due"] <= 1 and t["wrong_owner"] == 0
    assert t["relative_due_hit"] >= {"dev12": 5, "dev13": 9}[which]


# ───────────── storage, API, Ask, redaction (needs the database) ─────────────

from test_sunday_api import ANANYA, OWNER_URL, k, login, seeded  # noqa: E402
from test_sunday_meetings_intel import CREATED, make, purge  # noqa: E402,F401
from test_sunday_meetings_intel import _cleanup  # noqa: E402,F401  autouse: leaves no meetings behind

B = "wovenwhale"
LINES = [("Ananya", "Kabir, get the axolotl labels reprinted next week."),
         ("Ananya", "Meera, print the axolotl ID cards by Friday."),
         ("Meera", "Photos kavali, vaallu inka ivvaledu. Photos lekunda print avvadu.")]


def _analysed(c, started="now() - interval '20 days'"):
    a = make(c, B, "Axolotl label sync", LINES, "2025-03-04T05:00:00+00:00")
    with psycopg.connect(OWNER_URL) as o:
        o.execute(f"update sd.conversations set started_at = {started} where id = %s", (a,))
    r = c.post(f"/api/sunday/b/{B}/conversations/{a}/analyse")
    assert r.status_code == 200, r.text
    return a, r.json()


@seeded
def test_api_stores_due_text_and_blockers_and_neither_is_ever_overdue(app):
    c = login(app, ANANYA)
    a, ins = _analysed(c)
    by = {x["utterance_id"]: x for x in ins["action_items"]}
    labels = next(x for x in by.values() if "labels" in x["text"])
    cards = next(x for x in by.values() if "ID cards" in x["text"])
    assert (labels["due"], labels["due_text"], labels["status"]) == (None, "next week", "open")
    assert cards["status"] == "blocked" and cards["due"] is not None and cards["blocked_by"]["waits_on"] == "Photos lekunda"
    assert cards["depends_on"] is None  # not a conditional decision
    b, = ins["blockers"]
    assert b["blocks"]["utterance_id"] == cards["utterance_id"] and b["speaker"] == "Meera"
    # 20 days later: the card task's Friday has passed, but it is blocked; the vague one has no date
    items = [i for i in c.get(f"/api/sunday/b/{B}/actions/open").json()["items"] if i["source"]["conversation_id"] == a]
    assert [(i["text"], i["due"], i["due_text"], i["overdue"]) for i in items] == [(LINES[0][1], None, "next week", False)]
    r = c.post(f"/api/sunday/b/{B}/ask", json={"question": "Which action items are overdue?"})
    ans = r.json()["answer"]
    assert "axolotl" not in ans.lower() or "overdue" not in ans.lower().split("axolotl")[0][-40:], ans
    assert "blocked by something they wait on" in ans, ans


@seeded
def test_redaction_masks_due_text_and_blocker_wording(app):
    c = login(app, ANANYA)
    a, _ = _analysed(c, "now()")
    r = c.post(f"/api/sunday/b/{B}/conversations/{a}/redact",
               json={"reason": "consent withdrawn", "idempotency_key": k(), "confirm": True})
    assert r.status_code == 200, r.text
    with psycopg.connect(OWNER_URL) as o:
        rows = o.execute("select kind, text, due_text, condition_text from sd.meeting_outputs where conversation_id = %s", (a,)).fetchall()
        assert any(kd == "blocker" for kd, *_ in rows)
        assert all("axolotl" not in (t or "") and (dt_ is None or "next week" not in dt_) and "Photos" not in (ct or "")
                   for _, t, dt_, ct in rows)
        o.execute("savepoint s")
        utt = o.execute("select id from sd.utterances where conversation_id = %s limit 1", (a,)).fetchone()[0]
        with pytest.raises(psycopg.errors.CheckViolation):  # a vague deadline never sits next to a date
            o.execute("""insert into sd.meeting_outputs(business_id, conversation_id, kind, text, status, utterance_id, due_on, due_text)
                         values (%s, %s, 'action_item', 'x', 'open', %s, current_date, 'next week')""", (B, a, utt))
        o.rollback()

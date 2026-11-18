import datetime as dt
import re
import time
from pathlib import Path

from secondseat.sunday.meeting_extract import analyse_meeting

TODAY = dt.date(2026, 11, 16)  # a Monday
FIXTURE = Path(__file__).resolve().parents[1] / "secondseat" / "sunday" / "fixtures" / "wovenwhale_meeting.txt"


def parse(text):
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        spk, body = line.split(":", 1)
        out.append({"id": len(out) + 1, "speaker": re.sub(r"\(.*?\)", "", spk).strip(), "text": body.strip()})
    return out


def U(*pairs):
    return [{"id": i + 1, "speaker": s, "text": t} for i, (s, t) in enumerate(pairs)]


def fixture_result():
    return analyse_meeting(parse(FIXTURE.read_text(encoding="utf-8")), TODAY)


def test_fixture_decisions():
    r = fixture_result()
    texts = [d["text"] for d in r["decisions"]]
    assert any("keep the linen kurta at ₹1,899" in t for t in texts)
    assert any("Let's go with Saturday 5 December" in t for t in texts)
    # Meera's bare "Agreed." right after the kurta-price decision carries no content of its own: it is an acknowledgement,
    # not a second (content-free) decision (H3: bare acknowledgements only ratify what came before)
    assert "Agreed." not in texts
    assert len(texts) == 2
    d = next(d for d in r["decisions"] if "₹1,899" in d["text"])
    assert d["speaker"] == "Ananya" and d["utterance_id"] == 10


def test_fixture_non_decisions_not_extracted():
    r = fixture_result()
    joined = " ".join(d["text"] for d in r["decisions"])
    for bad in ("returns rate", "packaging", "park that", "warehouse", "Are we planning"):
        assert bad not in joined


def test_fixture_action_items_owner_and_due():
    r = fixture_result()

    def find(frag):
        m = [a for a in r["action_items"] if frag in a["text"]]
        assert len(m) == 1, frag
        return m[0]

    a = find("Rohit, can you confirm")
    assert (a["owner"], a["due"]) == ("Rohit", "2026-11-20")
    a = find("call the mill tomorrow")
    assert (a["owner"], a["due"]) == ("Rohit", "2026-11-20")  # "by Friday" preferred
    a = find("update the product page")
    assert (a["owner"], a["due"]) == ("Meera", "2026-11-25")
    a = find("draft the launch email")
    assert (a["owner"], a["due"]) == ("Priya", "2026-11-18")
    a = find("influencer shortlist")
    assert (a["owner"], a["due"]) == ("Priya", "2026-11-25")
    # R6 owner policy: "by end of week" / "next week" pin no day: no date (never overdue), the expression kept as due_text
    a = find("restock banner")
    assert (a["owner"], a["due"], a["due_text"]) == ("Meera", None, "by end of week")
    a = find("follow up on the restock")
    assert (a["owner"], a["due"], a["due_text"]) == (None, None, "next week")  # "we'll follow up" names no single owner
    assert len(r["action_items"]) == 7


def test_fixture_non_actions():
    r = fixture_result()
    joined = " ".join(a["text"] for a in r["action_items"])
    for bad in ("returns rate", "packaging", "Let's go with", "port strike", "margin on the linen"):
        assert bad not in joined


def test_fixture_open_questions():
    r = fixture_result()
    qs = [q["text"] for q in r["open_questions"]]
    assert any("dark indigo" in q for q in qs)
    assert any("How soon can we restock" in q for q in qs)
    assert not any("raise the price" in q for q in qs)  # answered by Rohit's margin reply
    assert not any("can you confirm" in q for q in qs)  # a request, not a question
    q = next(q for q in r["open_questions"] if "dark indigo" in q["text"])
    assert q["speaker"] == "Meera" and q["utterance_id"] == 17


def test_fixture_summary_and_topics():
    r = fixture_result()
    assert 3 <= len(r["summary"]) <= 6
    assert all(re.search(r"\([A-Za-z]+\)$", s) for s in r["summary"])
    assert "₹1,899" in r["summary"][0]  # decisions first
    assert len(set(r["summary"])) == len(r["summary"])
    assert "linen" in r["topics"] and "launch" in r["topics"]
    assert "ananya" not in r["topics"]
    assert r["method"] == "rule-based-v2"


def test_empty_and_whitespace():
    for inp in ([], [{"id": 1, "speaker": "A", "text": "   "}], [{"id": 1, "speaker": "A", "text": ""}],
                [{"id": 1, "speaker": "A", "text": None}], None):
        r = analyse_meeting(inp, TODAY)
        assert r["summary"] == [] and r["decisions"] == [] and r["action_items"] == []
        assert r["open_questions"] == [] and r["topics"] == [] and r["method"] == "rule-based-v2"


def test_no_decisions():
    r = analyse_meeting(U(("A", "The weather was lovely this weekend."), ("B", "Sales were flat compared to last month.")), TODAY)
    assert r["decisions"] == [] and r["action_items"] == []


def test_negated_or_question_decision_not_extracted():
    r = analyse_meeting(U(("A", "Has the budget been approved?"), ("B", "We have not agreed on the price yet."),
                          ("A", "I disagree with that plan.")), TODAY)
    assert r["decisions"] == []


def test_question_answered_vs_open():
    answered = analyse_meeting(U(("A", "What is the delivery date for the denim order?"),
                                 ("B", "The denim order delivery lands next Thursday.")), TODAY)
    assert answered["open_questions"] == []
    unrelated = analyse_meeting(U(("A", "What is the delivery date for the denim order?"),
                                  ("B", "Lunch is at one o'clock today.")), TODAY)
    assert len(unrelated["open_questions"]) == 1
    same_speaker = analyse_meeting(U(("A", "What is the delivery date for the denim order?"),
                                     ("A", "The denim order delivery date is unclear.")), TODAY)
    assert len(same_speaker["open_questions"]) == 1
    answer_is_question = analyse_meeting(U(("A", "What is the delivery date for the denim order?"),
                                           ("B", "Which denim order delivery date do you mean?")), TODAY)
    assert [q["utterance_id"] for q in answer_is_question["open_questions"]] == [1, 2]  # a question never answers


def test_relative_dates():
    def due(text):
        return analyse_meeting(U(("Sam", text)), TODAY)["action_items"][0]["due"]

    assert due("I'll send the report tomorrow.") == "2026-11-17"
    assert due("I'll send the report by Friday.") == "2026-11-20"
    assert due("I'll send the report by Monday.") == "2026-11-23"  # strictly after today
    assert due("I'll send the report by next Friday.") == "2026-11-27"
    # R6 owner policy: vague / relative deadlines give no date; the expression is kept verbatim as due_text
    assert due("I'll send the report by end of week.") is None
    assert due("I'll send the report next week.") is None
    assert due("I'll send the report by 25 Nov.") == "2026-11-25"
    assert due("I'll send the report by November 25.") == "2026-11-25"
    assert due("I'll send the report by 3rd Jan.") == "2027-01-03"  # rolls to next year
    assert due("I'll send the report by 31 Feb.") is None
    assert due("I'll send the report soon.") is None


def test_owner_rules():
    r = analyse_meeting(U(("Sam", "Priya, can you book the photographer?"), ("Priya", "Yes."),
                          ("Sam", "Please share the lookbook with everyone."),
                          ("Sam", "Priya will order the samples by Friday."),
                          ("Sam", "I'll check the stock count.")), TODAY)
    owners = {a["text"]: a["owner"] for a in r["action_items"]}
    assert owners["Priya, can you book the photographer?"] == "Priya"
    assert owners["Please share the lookbook with everyone."] is None
    assert owners["Priya will order the samples by Friday."] == "Priya"
    assert owners["I'll check the stock count."] == "Sam"


def test_curly_apostrophes():
    r = analyse_meeting(U(("A", "We’ve decided to drop the silk line.")), TODAY)
    assert len(r["decisions"]) == 1


def test_determinism():
    inp = parse(FIXTURE.read_text(encoding="utf-8"))
    assert analyse_meeting(inp, TODAY) == analyse_meeting(inp, TODAY)


def test_performance_1000_utterances():
    base = parse(FIXTURE.read_text(encoding="utf-8"))
    inp = [dict(base[i % len(base)], id=i) for i in range(1000)]
    t = time.perf_counter()
    r = analyse_meeting(inp, TODAY)
    assert time.perf_counter() - t < 1.0
    assert len(r["summary"]) <= 6


# ───────────── regressions found by the evaluation set (test_sunday_meetings_eval.py) ─────────────

def _acts(r):
    return {a["text"]: a for a in r["action_items"]}


def test_two_digit_day_deadline_without_owner_is_an_action():
    # was missed: the deadline cue matched only a single digit ("by 5 Nov", not "by 20 November")
    r = analyse_meeting(U(("Ananya", "The GST filing for October needs to be submitted by 20 November.")), TODAY)
    a = r["action_items"]
    assert len(a) == 1 and a[0]["owner"] is None and a[0]["due"] == "2026-11-20"


def test_status_with_a_date_or_by_percent_is_not_an_action():
    # was an action: any "by|before <something>" made a task, including statuses and amounts
    r = analyse_meeting(U(("Rohit", "The courier rates went up by 8 percent this quarter."),
                          ("Priya", "The printer usually delivers by Tuesday."),
                          ("Rohit", "The supplier told me they can't deliver before December 10.")), TODAY)
    assert r["action_items"] == []


def test_question_with_a_deadline_is_an_open_question_not_a_task():
    r = analyse_meeting(U(("Meera", "Do we need to update the size chart by Friday?")), TODAY)
    assert r["action_items"] == [] and [q["utterance_id"] for q in r["open_questions"]] == [1]


def test_vocative_question_is_not_a_task_for_the_named_person():
    # was an action owned by Rohit ("Rohit, will ...?" matched the request pattern): an invented owner
    r = analyse_meeting(U(("Meera", "Rohit, will the new batch arrive before Black Friday?"),
                          ("Ananya", "Rohit, would the warehouse be ready by Monday?"),
                          ("Ananya", "Rohit, could you share the customs paperwork by Friday?")), TODAY)
    assert [(a["text"][:14], a["owner"]) for a in r["action_items"]] == [("Rohit, could y", "Rohit")]
    assert len(r["open_questions"]) == 2


def test_let_me_know_and_going_to_be_are_not_the_speakers_commitments():
    r = analyse_meeting(U(("Ananya", "Let me know by Thursday if the fit feedback looks bad."),
                          ("Kabir", "I'm going to be travelling on Thursday and Friday."),
                          ("Ananya", "Then let me review the sale dashboard on Tuesday.")), TODAY)
    a = _acts(r)
    assert "I'm going to be travelling on Thursday and Friday." not in a
    lmk = a.get("Let me know by Thursday if the fit feedback looks bad.")
    assert lmk is None or lmk["owner"] is None  # was a task owned by Ananya: an invented owner
    assert a["Then let me review the sale dashboard on Tuesday."]["owner"] == "Ananya"


def test_we_commitment_names_no_single_owner():
    r = analyse_meeting(U(("Meera", "We'll update the store locator page once the warehouse is live."),
                          ("Meera", "We'll launch on Friday and I'll write the email.")), TODAY)
    a = _acts(r)
    x = a["We'll update the store locator page once the warehouse is live."]
    assert (x["owner"], x["owner_evidence"]) == (None, None)  # was Meera: invented
    assert a["We'll launch on Friday and I'll write the email."]["owner"] == "Meera"  # a singular commitment is present


def test_requirement_hedge_and_past_reference_are_not_decisions():
    r = analyse_meeting(U(("Ananya", "The catalogue proof must be approved by Monday."),
                          ("Meera", "The models must not be approved before we see their portfolios."),
                          ("Meera", "I'm not sure the new price is approved by the brand team."),
                          ("Kabir", "Last week we agreed to keep the shawl price at ₹2,499."),
                          ("Ananya", "Let's go with Saturday 5 December for the launch, as we agreed before."),
                          ("Ananya", "The budget for the spring catalogue has been approved.")), TODAY)
    assert [d["utterance_id"] for d in r["decisions"]] == [5, 6]


def test_decision_reversed_in_the_same_meeting_is_withdrawn_with_evidence():
    r = analyse_meeting(U(("Ananya", "For the gift boxes, we've decided to use kraft paper packaging."),
                          ("Rohit", "The kraft paper supplier can't deliver in time."),
                          ("Ananya", "Okay, scrap that. We're going with the printed cardboard boxes."),
                          ("Ananya", "We have decided to open a store in Kochi next quarter."),
                          ("Rohit", "The Kochi lease costs double what we budgeted."),
                          ("Ananya", "In that case we've decided not to open in Kochi this year.")), TODAY)
    assert [d["utterance_id"] for d in r["decisions"]] == [3, 6]
    rev = {x["utterance_id"]: x["reversed_by"]["utterance_id"] for x in r["reversed_decisions"]}
    assert rev == {1: 3, 4: 6}
    assert not any("kraft paper packaging" in s for s in r["summary"])  # a withdrawn decision is not summarised
    # an unrelated negative choice withdraws nothing; "scrap that" long after a decision does not either
    r = analyse_meeting(U(("A", "We've decided to launch the linen edit on Friday."), ("B", "Let's not order more denim.")), TODAY)
    assert len(r["decisions"]) == 1 and r["reversed_decisions"] == []
    far = U(*([("A", "We've decided to launch the linen edit on Friday.")] + [("B", f"Note number {i} about stock levels.") for i in range(7)]
              + [("A", "Scrap that idea about the banner colour.")]))
    assert len(analyse_meeting(far, TODAY)["decisions"]) == 1


def test_code_mixed_hindi_and_telugu():
    r = analyse_meeting(U(("Ananya", "Humne decide kiya hai ki linen kurta ka price ₹1,899 hi rahega."),
                          ("Rohit", "Main Friday tak mill se revised date confirm kar dunga."),
                          ("Ananya", "Meera, kya aap product page Wednesday tak update kar sakti hain?"),
                          ("Ananya", "Dono ideas acche hain, lekin abhi final nahi hai."),
                          ("Ananya", "Manam decide chesam, silk sarees ki 200 pieces order chestunnam."),
                          ("Rohit", "Nenu Wednesday lopala supplier ki order pampistanu."),
                          (None, "Nenu repu video shoot plan chestanu.")), TODAY)
    assert [d["utterance_id"] for d in r["decisions"]] == [1, 5]
    got = {a["utterance_id"]: (a["owner"], a["due"]) for a in r["action_items"]}
    assert got == {2: ("Rohit", "2026-11-20"), 3: ("Meera", "2026-11-18"), 6: ("Rohit", "2026-11-18"), 7: (None, "2026-11-17")}
    assert r["open_questions"] == []  # a request phrased as a question is a task


def test_more_relative_dates():
    def due(text, today=dt.date(2026, 11, 27)):  # a Friday
        return analyse_meeting(U(("Sam", text)), today)["action_items"][0]["due"]

    assert due("I'll file the vendor payments by the 3rd.") == "2026-12-03"  # next such day of a month
    assert due("I'll file the vendor payments by the 28th.") == "2026-11-28"
    assert due("I'll check the courier invoices in two days.") == "2026-11-29"
    assert due("I'll check the courier invoices in 2 weeks.") == "2026-12-11"
    assert due("I'll check the courier invoices the day after tomorrow.") == "2026-11-29"
    assert due("Main kal tak bhej dunga.") == "2026-11-28"
    assert due("Main parso tak staff arrange kar dunga.") == "2026-11-29"
    assert due("Nenu Monday lopala order pampistanu.") == "2026-11-30"
    assert due("I'll send the report by 31 Feb.") is None  # impossible dates are never guessed

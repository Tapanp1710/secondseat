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
    assert "Agreed." in texts
    assert len(texts) == 3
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
    a = find("restock banner")
    assert (a["owner"], a["due"]) == ("Meera", "2026-11-20")
    a = find("follow up on the restock")
    assert (a["owner"], a["due"]) == ("Ananya", "2026-11-23")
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
    assert r["method"] == "rule-based-v1"


def test_empty_and_whitespace():
    for inp in ([], [{"id": 1, "speaker": "A", "text": "   "}], [{"id": 1, "speaker": "A", "text": ""}],
                [{"id": 1, "speaker": "A", "text": None}], None):
        r = analyse_meeting(inp, TODAY)
        assert r["summary"] == [] and r["decisions"] == [] and r["action_items"] == []
        assert r["open_questions"] == [] and r["topics"] == [] and r["method"] == "rule-based-v1"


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
    assert due("I'll send the report by end of week.") == "2026-11-20"
    assert due("I'll send the report next week.") == "2026-11-23"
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

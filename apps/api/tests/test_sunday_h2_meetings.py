"""H3 meeting intelligence: implicit decisions and conversational commitments (rule-based, no LLM, no database).

Each new rule has a positive case and the safeguards that bound it: an acknowledgement never makes its speaker an owner,
a proposal nobody ratifies stays a proposal, "I agree that ..." is not a decision, hedges and sarcasm are never ratified,
a question is never a commitment, a bare imperative gets an owner only when that person is addressed by name in the same
sentence, and no deadline is ever invented.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from secondseat.sunday.meeting_extract import analyse_meeting

TODAY = dt.date(2026, 11, 18)  # a Wednesday: Friday = 2026-11-20, tomorrow = 2026-11-19
FIX = Path(__file__).resolve().parents[1] / "secondseat" / "sunday" / "fixtures" / "wovenwhale_meetings_dev2.json"


def run(*pairs, today=TODAY):
    return analyse_meeting([{"id": i + 1, "speaker": s, "text": t} for i, (s, t) in enumerate(pairs)], today)


def dec_ids(r):
    return [d["utterance_id"] for d in r["decisions"]]


def prop_ids(r):
    return [p["utterance_id"] for p in r["proposals"]]


def acts(r):
    return {a["utterance_id"]: (a["owner"], a["due"]) for a in r["action_items"]}


# ── ratified proposals ──

def test_i_agree_ratifies_the_proposal_and_never_makes_the_acknowledger_an_owner():
    r = run(("Priya", "Maybe we should extend the return window to 30 days."), ("Ananya", "I agree."))
    assert dec_ids(r) == [1] and r["proposals"] == []
    d = r["decisions"][0]
    assert d["speaker"] == "Priya" and d["text"].startswith("Maybe we should extend")
    assert d["ratified_by"] == {"text": "I agree.", "utterance_id": 2, "speaker": "Ananya"}
    assert r["action_items"] == []  # "I agree" is not a task for Ananya (or anyone)


def test_unratified_proposal_stays_a_proposal():
    r = run(("Priya", "Maybe we should extend the return window to 30 days."),
            ("Ananya", "Let's look at the return numbers first."))
    assert r["decisions"] == [] and prop_ids(r) == [1]


def test_i_agree_that_clause_is_not_a_decision_or_ratification():
    r = run(("Kabir", "We could add a second warehouse shift."), ("Ananya", "I agree that it's hard to staff."))
    assert r["decisions"] == [] and prop_ids(r) == [1]
    r = run(("Kabir", "We could add a second warehouse shift."), ("Ananya", "I agree it's been a rough month."))
    assert r["decisions"] == [] and prop_ids(r) == [1]


def test_the_proposer_agreeing_with_herself_does_not_ratify():
    r = run(("Priya", "Let's run the winter sale for ten days."), ("Priya", "I agree."))
    assert r["decisions"] == [] and prop_ids(r) == [1]


def test_unattributed_proposer_cannot_be_ratified_by_i_agree():
    r = run((None, "I propose we stop cash on delivery above 5,000 rupees."), ("Ananya", "I agree."))
    assert r["decisions"] == [] and prop_ids(r) == [1]


def test_hedged_or_sarcastic_proposal_is_never_ratified():
    r = run(("Kabir", "I guess we could just give everything away for free."), ("Priya", "I agree."))
    assert r["decisions"] == [] and prop_ids(r) == [1]


def test_bare_sounds_good_acknowledges_without_ratifying_but_lets_do_it_ratifies():
    r = run(("Rohit", "Maybe we should wait for the third quote."), ("Kabir", "Sounds good."))
    assert r["decisions"] == [] and prop_ids(r) == [1]
    r = run(("Rohit", "Maybe we should wait for the third quote."), ("Kabir", "Sounds good, let's do it."))
    assert dec_ids(r) == [1] and r["decisions"][0]["ratified_by"]["speaker"] == "Kabir"


def test_i_agree_with_nothing_to_ratify_is_nothing():
    r = run(("Ananya", "The vendor list is not final, two quotes are pending."), ("Priya", "I agree."))
    assert r["decisions"] == [] and r["proposals"] == []
    r = run(("Rohit", "Sales were flat this week."), ("Kabir", "Agreed."))
    assert r["decisions"] == []  # a bare "Agreed." is not a decision on its own


def test_ratification_must_follow_the_proposal_closely():
    r = run(("Priya", "Maybe we should extend the return window."), ("Rohit", "The courier was late again."),
            ("Kabir", "Returns are up 4 percent."), ("Meera", "I agree."))
    assert r["decisions"] == [] and prop_ids(r) == [1]


def test_ratified_question_proposal_is_a_decision_not_an_open_question():
    r = run(("Meera", "How about bundling the scarves with the jackets at 10 percent off?"), ("Rohit", "Sounds good, let's do it."))
    assert dec_ids(r) == [1] and r["open_questions"] == [] and r["proposals"] == []
    r = run(("Rohit", "Should we email existing customers about the bundle?"), ("Ananya", "Hmm, I'm not sure the list is clean."))
    assert r["decisions"] == [] and [q["utterance_id"] for q in r["open_questions"]] == [1] and prop_ids(r) == [1]


def test_agreed_with_restated_content_is_one_decision_and_settles_the_proposal():
    r = run(("Priya", "What about 20 percent only on last season's stock?"),
            ("Ananya", "Agreed, 20 percent off last season's stock only."))
    assert dec_ids(r) == [2] and r["proposals"] == []


def test_hindi_and_telugu_ratifications():
    r = run(("Meera", "Diwali stock ke liye hum ek naya godown le sakte hain?"), ("Ananya", "Haan theek hai, yahi karte hain."))
    assert dec_ids(r) == [1] and r["open_questions"] == [] and r["action_items"] == []
    r = run(("Rohit", "Manam Hyderabad lo pop-up store pedadama?"), ("Ananya", "Sare, alage cheddam."))
    assert dec_ids(r) == [1] and r["action_items"] == []
    r = run(("Priya", "Shayad hum discount 15 percent kar sakte hain."), ("Ananya", "Theek hai."))
    assert r["decisions"] == [] and prop_ids(r) == [1]  # a bare "theek hai" ratifies nothing


# ── settling phrases ──

def test_settling_phrases_are_decisions():
    for text in ("The plan is settled: the warehouse moves to Bhiwandi on 5 January.",
                 "The packing budget stays at 40,000 rupees, it's final.",
                 "We're going ahead with seven days this year.",
                 "Yes, we're switching to the new banner design from Friday.",
                 "Toh sale 3 December se shuru hogi, yeh final hai."):
        assert dec_ids(run(("Ananya", text))) == [1], text
    r = run(("Ananya", "Then we move all Mumbai orders to Delhivery. That's settled."))
    assert dec_ids(r) == [1] and r["decisions"][0]["text"].startswith("Then we move")
    r = run(("Priya", "We should hire two temporary packers."), ("Ananya", "Agreed then."))
    assert dec_ids(r) == [1]


def test_unsettled_negated_conditional_or_questioned_settling_is_not_a_decision():
    for text in ("Nothing is settled on the new logo yet.", "The vendor list is not final.", "It's not final yet.",
                 "Is the plan settled?", "Is it final?", "Are we switching to the new banner design?",
                 "The Bluedart invoice is settled.", "Yeh abhi final nahi hai.", "We're switching to the next topic."):
        assert run(("Ananya", text))["decisions"] == [], text
    r = run(("Rohit", "Once the plan is settled, I'll book the trucks."))
    assert r["decisions"] == [] and acts(r) == {1: ("Rohit", None)}
    r = run(("Rohit", "Sales were flat this week."), ("Ananya", "That's settled."))
    assert r["decisions"] == []  # another speaker's status line is not "settled" by a bare phrase


# ── withdrawals ──

def test_forget_that_withdraws_the_old_decision_and_states_the_new_one():
    r = run(("Ananya", "We're going with Razorpay for the new checkout."),
            ("Kabir", "Razorpay's settlement takes three days."),
            ("Ananya", "Forget that, we're switching to Cashfree for the checkout."))
    assert dec_ids(r) == [3]
    assert [(x["utterance_id"], x["reversed_by"]["utterance_id"]) for x in r["reversed_decisions"]] == [(1, 3)]


def test_withdrawal_replacement_without_a_cue_word():
    r = run(("Ananya", "We've decided to drop the linen range from the catalogue."), ("Priya", "Linen sold well."),
            ("Ananya", "On second thought, we keep linen in the spring catalogue."))
    assert dec_ids(r) == [3] and [x["utterance_id"] for x in r["reversed_decisions"]] == [1]


def test_bare_withdrawal_states_no_new_decision_and_hindi_withdrawal():
    r = run(("Ananya", "We're going with Razorpay."), ("Ananya", "Scrap that."))
    assert r["decisions"] == [] and [x["utterance_id"] for x in r["reversed_decisions"]] == [1]
    r = run(("Ananya", "Toh tay hua, sale 1 December se shuru hogi."), ("Kabir", "1 December ko maintenance hai."),
            ("Ananya", "Achha, woh chhodo, sale ab 3 December se shuru hogi, yeh final hai."))
    assert dec_ids(r) == [3] and [x["utterance_id"] for x in r["reversed_decisions"]] == [1]
    r = run(("Ananya", "Forget that, maybe we could try Cashfree."))
    assert r["decisions"] == []  # nothing to withdraw, and a hedge is not a replacement decision


# ── bare imperatives ──

def test_bare_imperative_to_a_named_person_makes_that_person_the_owner():
    r = run(("Ananya", "Kabir, take the old bundle offer off the site by Friday."))
    assert acts(r) == {1: ("Kabir", "2026-11-20")} and r["action_items"][0]["owner_evidence"] == "addressed"
    r = run(("Ananya", "Update the size chart on the kurta page by Friday, Meera."))
    assert acts(r) == {1: ("Meera", "2026-11-20")}
    r = run(("Ananya", "Priya, check whether the influencer invoices are paid."))
    assert acts(r) == {1: ("Priya", None)}  # no deadline stated, none invented


def test_named_person_outside_the_imperative_sentence_is_not_the_owner():
    r = run(("Ananya", "Kabir mentioned the site is slow. Take the banner off by Friday."))
    assert list(acts(r).values()) == [(None, "2026-11-20")]
    r = run(("Ananya", "Meera mentioned the courier was late again."))
    assert r["action_items"] == []


def test_statements_praise_and_questions_to_a_named_person_are_not_tasks():
    for text in ("Kabir, the GST filing went through yesterday.", "Rohit, great work on the Diwali numbers.",
                 "Rohit, are you going to check the damaged pieces?", "Kabir, send it by Friday?"):
        assert run(("Ananya", text))["action_items"] == [], text


def test_unaddressed_imperative_is_a_task_only_with_a_deadline_and_has_no_owner():
    assert acts(run(("Rohit", "Call the printer before Friday."))) == {1: (None, "2026-11-20")}
    assert acts(run(("Meera", "Send me the final bundle images by tomorrow."))) == {1: (None, "2026-11-19")}
    assert run(("Rohit", "Call the printer sometime."))["action_items"] == []
    assert run(("Rohit", "Book sales were strong until Monday."))["action_items"] == []
    assert run(("Rohit", "Ha, sure, and close the shop by Christmas."))["action_items"] == []


# ── Hindi / Telugu commitments and requests ──

def test_hindi_requests_and_commitments():
    r = run(("Ananya", "Rohit, supplier ko purchase order kal tak bhej do."), ("Rohit", "Haan, main bhej deta hoon."),
            ("Meera", "Theek hai, main Friday tak photos bhej deti hoon."), ("Rohit", "Kal tak teen options bhej dunga."),
            ("Ananya", "Meera, Friday tak packaging ka sample mangwa do."))
    assert acts(r) == {1: ("Rohit", "2026-11-19"), 2: ("Rohit", None), 3: ("Meera", "2026-11-20"), 4: ("Rohit", "2026-11-19"),
                       5: ("Meera", "2026-11-20")}


def test_hindi_non_commitments():
    for text in ("Main sochta hoon ki discount zyada hai.", "Main woh discount nahi dunga.", "Main sochunga is baare mein.",
                 "Haan, ho jayega."):
        assert run(("Kabir", text))["action_items"] == [], text
    # "ho jayega" with a deadline is a task, but states no owner
    assert acts(run(("Kabir", "Pricing sheet Friday tak ho jayega."))) == {1: (None, "2026-11-20")}
    # a first-person commitment from an unattributed line has no owner
    assert acts(run((None, "Kal tak report bhej dunga."))) == {1: (None, "2026-11-19")}
    assert acts(run(("Priya", "Main aaj banner update kar dungi."))) == {1: ("Priya", "2026-11-18")}


def test_telugu_commitments_and_requests():
    r = run(("Rohit", "Repu venue list pampistanu."), ("Meera", "Kabir, stock list ivvandi."))
    assert acts(r) == {1: ("Rohit", "2026-11-19"), 2: ("Kabir", None)}
    assert run(("Kabir", "Bahusa manam Bangalore lo kuda cheyochu."))["action_items"] == []


def test_a_question_is_never_a_commitment():
    for text in ("Will I send the invoice by Friday?", "Kya main kal tak bhej dunga?", "Should we send the invoice by Friday?"):
        assert run(("Rohit", text))["action_items"] == [], text


# ── five separate output kinds ──

def test_output_distinguishes_proposal_question_commitment_decision_and_withdrawn_decision():
    r = run(("Ananya", "We're going with Razorpay for checkout."),
            ("Ananya", "Forget that, we're switching to Cashfree for checkout."),
            ("Kabir", "I'll set up the Cashfree sandbox by Friday."),
            ("Meera", "We could also add UPI autopay later."),
            ("Priya", "Do refunds still go through the old account?"))
    assert [d["utterance_id"] for d in r["decisions"]] == [2]
    assert [x["utterance_id"] for x in r["reversed_decisions"]] == [1]
    assert acts(r) == {3: ("Kabir", "2026-11-20")}
    assert prop_ids(r) == [4]
    assert [q["utterance_id"] for q in r["open_questions"]] == [5]
    kinds = ("decisions", "reversed_decisions", "action_items", "proposals", "open_questions")
    ids = [{x["utterance_id"] for x in r[k]} for k in kinds]
    assert sum(len(x) for x in ids) == len(set().union(*ids))  # no utterance reported under two kinds


def test_dev2_proposals_precision_and_recall():
    tp = fp = fn = 0
    for m in json.loads(FIX.read_text(encoding="utf-8"))["meetings"]:
        r = run(*[tuple(x) for x in m["utterances"]], today=dt.date.fromisoformat(m["date"]))
        got, want = set(prop_ids(r)), set(m["truth"]["proposals"])
        assert not got & set(dec_ids(r)), m["id"]  # never both a proposal and a decision
        tp, fp, fn = tp + len(got & want), fp + len(got - want), fn + len(want - got)
    # measured 10 / 2 / 0: d13 u1 (an unattributed proposal kept as a proposal) and "What about orders from repeat
    # customers?" (a scoping question read as a suggestion)
    assert tp / (tp + fp) >= 0.8 and tp / (tp + fn) >= 0.95, (tp, fp, fn)

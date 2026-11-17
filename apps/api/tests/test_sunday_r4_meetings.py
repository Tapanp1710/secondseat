"""R4 meeting decision extraction: regression tests for the decision acts added in round 4 (announced plans, revision by whoever
took the decision, withdrawal with a return to the status quo, short and anaphoric agreements, hortatives that resolve a
discussion, terse settling, self-correction in a turn), named Hindi / Telugu imperatives, relative deadlines and open-question
deferrals, plus the hard negatives each rule must leave alone. Synthetic text written for these tests (not from any fixture).
All of these failed on 30b8f7c except the negatives, which guard precision."""
from __future__ import annotations

import datetime as dt

import pytest

from secondseat.sunday.meeting_extract import analyse_meeting

DAY = dt.date(2026, 12, 2)  # a Wednesday


def run(*utts, day=DAY):
    return analyse_meeting([{"id": i + 1, "speaker": s, "text": t} for i, (s, t) in enumerate(utts)], day)


def dec_ids(r):
    return sorted(d["utterance_id"] for d in r["decisions"])


def acts(r):
    return {a["utterance_id"]: (a["owner"], a["due"]) for a in r["action_items"]}


# ───────────── announced plans of the group are decisions ─────────────

@pytest.mark.parametrize("text", [
    "We'll introduce a gift card at 2,000 rupees before Christmas.",
    "We're shifting the Kolkata orders to Ecom Express next month.",
    "Hum is season sirf hand-block prints hi bechenge.",
    "Manam ee Sankranti ki combo offers istunnam.",
    "From January, the shop opens at 10 instead of 11.",
    "No more free alterations on sale items from next week.",
])
def test_an_announced_plan_is_a_decision(text):
    assert dec_ids(run(("Ananya", text))) == [1], text


@pytest.mark.parametrize("text", [
    "We'll need a second packer for the sale.",          # a need, not a choice
    "We'll see how the first week goes.",                # wait and see
    "We're switching to the next topic now.",            # meeting talk
    "We're dropping the parcels at the depot tonight.",  # delivering
    "Agar Myntra ne commission badhaya toh hum wahan se hat jayenge.",  # contingent
    "The returns are high this month.",                  # a plural noun is not a verb
    "Supplier ne bola ki woh rate kam nahi karenge.",    # reported speech
])
def test_needs_waiting_meeting_talk_deliveries_conditions_and_reports_are_not_plans(text):
    assert run(("Ananya", text))["decisions"] == [], text


def test_a_negated_plan_after_no_is_a_decision_but_a_bare_refusal_is_not():
    r = run(("Kabir", "Should we run a flash sale this weekend?"), ("Ananya", "No, we won't run any flash sale before Diwali stock clears."))
    assert dec_ids(r) == [2]
    r = run(("Kabir", "Let's run a flash sale this weekend."), ("Ananya", "We are not doing that."))
    assert r["decisions"] == []


# ───────────── revisions, withdrawals, status quo ─────────────

def test_the_person_who_agreed_may_revise_the_value():
    r = run(("Rohit", "I propose we keep 120 stoles in the shop for the expo."), ("Ananya", "Agreed, 120 stoles."),
            ("Kabir", "The shop shelf only takes about 90."), ("Ananya", "Okay, let's do 90 instead of 120."))
    assert dec_ids(r) == [4] and {h["utterance_id"]: h["status"] for h in r["decision_history"]}.get(2) == "superseded"


def test_a_revision_by_someone_else_is_not_current_until_confirmed():
    r = run(("Ananya", "We've decided to print 500 catalogues."), ("Rohit", "Let's make it 800 instead."))
    assert r["decisions"] == []  # disputed, not current either way


def test_withdrawal_reverting_to_the_status_quo_replaces_the_decision():
    r = run(("Ananya", "We're going ahead with a 49 rupee packing fee."), ("Meera", "Customers will hate that at checkout."),
            ("Ananya", "Fine, forget it then. Packing stays free like before."))
    assert dec_ids(r) == [3] and [x["utterance_id"] for x in r["reversed_decisions"]] == [1]
    r = run(("Ananya", "Humne decide kiya hai ki ab se shop Monday ko band rahegi."), ("Rohit", "Monday ko hi sabse zyada walk-in hote hain."),
            ("Ananya", "Achha, toh jaane do. Shop pehle jaisa Monday ko bhi khuli rahegi."))
    assert dec_ids(r) == [3] and [x["utterance_id"] for x in r["reversed_decisions"]] == [1]


def test_a_named_cancel_withdraws_by_its_subject_and_an_unrelated_never_mind_does_not():
    r = run(("Ananya", "Manam December 20 na Vizag lo pop-up pedutunnam."), ("Rohit", "Venue rent rendu rettlu ayyindi."),
            ("Ananya", "Ayite Vizag pop-up cancel."))
    assert r["decisions"] == [] and [x["utterance_id"] for x in r["reversed_decisions"]] == [1]
    r = run(("Ananya", "We're going ahead with the indigo tote."), ("Kabir", "Never mind, I found the old invoice."))
    assert dec_ids(r) == [1]


def test_self_correction_in_one_turn_decides_the_corrected_value():
    r = run(("Rohit", "How many sample sets should we send to Myntra?"), ("Ananya", "Ten sets. Actually no, make it 6, they never return them."))
    assert dec_ids(r) == [2]


# ───────────── agreements ─────────────

@pytest.mark.parametrize("proposal,reply", [
    ("I suggest we add a size guide video to every kurta page.", "Makes sense, let's do that before the sale."),
    ("Hum saree ke saath ek free blouse piece de sakte hain.", "Achha idea hai, Diwali se aisa hi karte hain."),
    ("Manam festive orders ki gift note pettadama?", "Sare, ade cheddam."),
    ("Toh har Saturday stock count kar lete hain?", "Haan, karwa lo."),
])
def test_short_and_anaphoric_agreements_ratify_the_proposal(proposal, reply):
    assert len(run(("Kabir", proposal), ("Ananya", reply))["decisions"]) == 1, reply


def test_an_acknowledgement_that_commits_the_group_accepts_a_tentative_suggestion():
    r = run(("Meera", "I think we should stock 300 more cotton dupattas."), ("Ananya", "Okay, let's order 300 dupattas."))
    assert len(r["decisions"]) == 1
    r = run(("Meera", "I think we should stock 300 more cotton dupattas."), ("Ananya", "Okay."))
    assert r["decisions"] == []  # a backchannel still does not


def test_a_hortative_that_resolves_a_discussion_is_a_decision_unless_contested():
    r = run(("Rohit", "Courier pickups keep missing the 6 pm slot."), ("Ananya", "Let's move the pickup to 4 pm."),
            ("Rohit", "I'll call the courier tomorrow."))
    assert dec_ids(r) == [2]
    r = run(("Rohit", "Courier pickups keep missing the 6 pm slot."), ("Ananya", "Let's move the pickup to 4 pm."),
            ("Rohit", "But the tailors finish only by 5."))
    assert r["decisions"] == []
    r = run(("Ananya", "Let's move the pickup to 4 pm."), ("Rohit", "Okay."))
    assert r["decisions"] == []  # opening a topic is a proposal


def test_terse_settling_after_the_terms():
    r = run(("Kabir", "The printer quoted 18 rupees a tag, can we push for 15?"), ("Ananya", "Fine. 16. Done."))
    assert len(r["decisions"]) == 1


# ───────────── actions and deadlines ─────────────

def test_named_hindi_and_telugu_imperatives_are_tasks_with_relative_deadlines():
    r = run(("Ananya", "Rohit, do din mein Surat wale se sample mangwa lo."),
            ("Ananya", "Sravani, vachhe Monday lopala GST file pampu."),
            ("Ananya", "Meera, rendu rojullo photos select chey."),
            ("Ananya", "Kabir, within three days send me the cash flow."),
            ("Ananya", "Priya, catalogue ki proof Friday tak dekh lena."))
    assert acts(r) == {1: ("Rohit", "2026-12-04"), 2: ("Sravani", "2026-12-07"), 3: ("Meera", "2026-12-04"),
                       4: ("Kabir", "2026-12-05"), 5: ("Priya", "2026-12-04")}


def test_someone_needs_to_and_third_person_futures_and_offers():
    # (an owner is only ever a participant of the meeting, so Rohit speaks in it)
    r = run(("Ananya", "Someone needs to call the courier about the lost parcel."), ("Ananya", "Rohit dekh lega ki packing time pe ho."),
            ("Kabir", "I can send the ledger tomorrow."), ("Rohit", "Theek hai."))
    assert acts(r) == {1: (None, None), 2: ("Rohit", None), 3: ("Kabir", "2026-12-03")}


def test_jokes_and_hypotheticals_are_not_tasks_and_group_deferrals_are_not_tasks():
    r = run(("Kabir", "Imagine if Rohit had to deliver all of them himself by Friday."))
    assert r["action_items"] == []
    r = run(("Ananya", "Not now, we'll discuss the bonus in January."))
    assert r["action_items"] == []


# ───────────── open questions ─────────────

def test_deferred_or_unanswerable_questions_stay_open_and_anaphoric_answers_close_them():
    r = run(("Kabir", "How many returns did the Myntra orders have?"), ("Rohit", "I don't have those figures right now."))
    assert [q["utterance_id"] for q in r["open_questions"]] == [1]
    r = run(("Meera", "Should we put the new range on Amazon too?"), ("Ananya", "Let's not get into that today."))
    assert [q["utterance_id"] for q in r["open_questions"]] == [1] and r["decisions"] == []
    r = run(("Kabir", "Naya stock kab aayega?"), ("Rohit", "Woh agle Tuesday ko aayega."))
    assert r["open_questions"] == []


# ───────────── lifecycle invariants still hold ─────────────

def test_a_withdrawn_plan_is_never_current_and_its_task_is_cancelled():
    r = run(("Ananya", "We'll launch the wool shawls on 12 December."), ("Meera", "I'll book the shoot for the shawls."),
            ("Ananya", "Scrap that, the wool hasn't arrived."))
    assert r["decisions"] == [] and r["reversed_decisions"][0]["utterance_id"] == 1

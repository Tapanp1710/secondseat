"""Kaira round 6.1, WovenWhale meeting intelligence (deterministic rules): withdrawals before recall. Each test is a minimal
reproduction of a failure class found on the development sets (dev14 first, then dev10..dev13), in English, romanised
Hindi, romanised Telugu and code-switching:

- withdrawals the rules missed (a bare named object, an object-first Hindi "X cancel", "let's not do that after all", the
  Telugu "decision venakki teesukundam", "X vaddu"), withdrawals that wrongly became a new decision ("hold karo, abhi nahi
  karenge"), a conditional withdrawal treated as unconditional;
- revival: regret, references and questions about a withdrawn decision never revive it; only an explicit re-decision
  ("phir se on hai", "back on", "after all") is a new current decision, and the withdrawn one stays in the history;
- revisions: a value-only acceptance of a change proposal, the speaker revising the value of her own plan ("3 months kaadu,
  2 months chaalu");
- precision: habitual and intransitive statements, conditional agreements, suggestions, a third party's agreement,
  deferrals, acknowledgement replies to a request, "shut till Monday".
Script-written (Devanagari / Telugu) lines are not read by these rules: a romanisation layer was tried and reverted because
it lowered first-sight dev15 (validation) precision below the base.
"""
from __future__ import annotations

import datetime as dt

import pytest

from secondseat.sunday.meeting_extract import analyse_meeting

T = dt.date(2026, 11, 17)  # a Tuesday


def run(*pairs, today=T):
    return analyse_meeting([{"id": i + 1, "speaker": s, "text": t} for i, (s, t) in enumerate(pairs)], today)


def dec_ids(r):
    return [d["utterance_id"] for d in r["decisions"]]


def hist(r):
    return {h["utterance_id"]: h for h in r["decision_history"]}


def act_ids(r):
    return [a["utterance_id"] for a in r["action_items"]]


# ───────────── withdrawals: a withdrawn decision is never current ─────────────

@pytest.mark.parametrize("withdraw", [
    "Twelve per parcel? That kills it. Okay, scrap Hoskote.",       # en: a bare named object
    "Okay, drop Hoskote.",
])
def test_a_withdrawal_naming_its_object_withdraws_the_decision(withdraw):
    r = run(("Imran", "We've seen two places in Hoskote. The bigger one is 38k."),
            ("Ananya", "Let's take the bigger Hoskote one."),
            ("Nisha", "Wait, will the courier even come to Hoskote?"),
            ("Farhan", "They charge extra beyond city limits, 12 rupees a parcel."),
            ("Ananya", withdraw))
    assert 2 not in dec_ids(r)
    assert hist(r)[2]["status"] == "withdrawn" and hist(r)[2]["withdrawn_by"]["utterance_id"] == 5


@pytest.mark.parametrize("withdraw", [
    "Kya? Toh rehne do, Surat cancel.",       # hi-rom: dismissal, then the object-first "Surat cancel"
    "क्या? तो रहने दो, Surat cancel.",         # Devanagari with the English name
])
def test_hindi_object_first_cancel_after_a_dismissal_withdraws_the_named_decision(withdraw):
    r = run(("Meera", "Mulmul dupatta ke liye naya supplier, Surat wala. Sasta hai."),
            ("Ananya", "Chalo, Surat se 50 piece ka trial order dete hain."),
            ("Kabir", "Ananya, unka GST registration bhi nahi hai, maine check kiya."),
            ("Ananya", withdraw))
    assert 2 not in dec_ids(r) and hist(r)[2]["status"] == "withdrawn"


def test_lets_not_do_that_after_all_withdraws_and_the_next_sentence_replaces():
    r = run(("Arjun", "Ludhiana quote came: 640 per stole for 100."),
            ("Meera", "Current one is 610 but we keep getting pilling complaints."),
            ("Ananya", "Okay, we go with Ludhiana for the 100 stoles."),
            ("Meera", "Hold on, Ludhiana wants 50 percent advance."),
            ("Ananya", "Fifty? Hmm. Okay, let's not do that after all. We stay with the current supplier for now."),
            ("Deepa", "Such a pity, those Ludhiana stoles were really soft."),   # revival risk: regret
            ("Arjun", "Should I tell Ludhiana no?"))                             # revival risk: a question
    assert dec_ids(r) == [5]
    assert hist(r)[3]["status"] == "superseded" and hist(r)[3]["superseded_by"]["utterance_id"] == 5
    assert 2 not in hist(r)  # "we keep getting pilling complaints" reports what happens: no plan


@pytest.mark.parametrize("withdraw", [
    "Ayyo, 300 orders ki 60 thousand worth kaadu. Aa decision venakki teesukundam.",   # te-rom
])
def test_telugu_take_the_decision_back_is_a_withdrawal_and_sare_ratifies_nothing(withdraw):
    r = run(("Venkat", "Hyderabad hub kosam Kukatpally lo place undi, 22 thousand."),
            ("Ananya", "Kukatpally hub teesukundam, January nunchi."),
            ("Srinivas", "Iddarini hire cheyyali, nelaki total 60 thousand."),
            ("Ananya", withdraw),
            ("Venkat", "Sare."),
            ("Harsha", "Kukatpally place chala bagundi though, metro pakkane."))   # revival risk
    assert dec_ids(r) == []
    assert 4 not in hist(r) or hist(r)[4]["status"] != "accepted"


@pytest.mark.parametrize("line", [
    "Hmm... theek hai, Jaipur order hold karo, abhi nahi karenge.",   # hi-rom
])
def test_a_withdrawal_phrased_as_a_negated_plan_is_not_a_new_decision(line):
    r = run(("Meera", "Jaipur Block Print ko 200 kurte ka order de dete hain."),
            ("Kabir", "Unka dispatch 25 din ka hai, hamara launch 20 tareekh ko hai."),
            ("Ananya", line),
            ("Meera", "Shame yaar, woh print sach mein accha tha."))   # revival risk: regret
    assert dec_ids(r) == []
    assert hist(r)[1]["status"] == "withdrawn"
    assert not any(h["utterance_id"] == 3 and h["status"] == "accepted" for h in r["decision_history"])


def test_telugu_vaddu_withdraws_the_named_decision():
    # dev11 d11m30: "Jackets vaddu, stoles matrame." (no jackets, only stoles) withdraws the jackets decision just taken
    r = run(("Ravi", "Bangalore warehouse ki stoles transfer cheyyali ani request vachindi: fifteen pieces."),
            ("Ananya", "Sare, fifteen stoles Bangalore ki transfer cheddam."),
            ("Ravi", "Nehru jackets kuda pampudama? Winter lo Bangalore lo demand untundi."),
            ("Ananya", "Jackets kuda pampudam, ten pieces."),
            ("Ravi", "Jackets stock ippudu twenty-two, pop-up kosam twelve reserve chesam kada."),
            ("Ananya", "Avunu, marchipoyanu. Jackets vaddu, stoles matrame."))
    assert 4 not in dec_ids(r) and hist(r)[4]["status"] in ("withdrawn", "superseded")
    assert 2 in dec_ids(r)


def test_telugu_vaddu_with_a_replacement_and_no_target_is_still_the_proposal():
    # dev7 c7-18: nothing live to withdraw; the hortative after "X vaddu" is the group's plan
    r = run(("Ravi", "Launch ki influencers ni pilavala?"),
            ("Ananya", "Influencers vaddu, mana Instagram page lone launch cheddam."),
            ("Ravi", "Nenu samples ellundi lopala ready chestanu."))
    assert 2 in dec_ids(r)


def test_a_conditional_withdrawal_withdraws_nothing_yet():
    r = run(("Ananya", "Okay, let's do the Jaipur cotton kurta order. 200 pieces."),
            ("Meera", "But wait, they want us to pay for the screens. 18k."),
            ("Ananya", "We're not paying for screens. Tell them."),
            ("Farhan", "If they insist, we split 50-50?"),
            ("Ananya", "No splitting. If they insist on screen charges, the order is off."))
    assert 3 in dec_ids(r) and hist(r)[3]["status"] == "accepted"


# ───────────── revival: only an explicit re-decision is current again ─────────────

@pytest.mark.parametrize("redecide,lang", [
    ("Theek hai, Surat ka 50 piece trial phir se on hai.", "hi"),
    ("Fine, the Surat trial order is back on.", "en"),
    ("Sare, Surat trial malli on.", "te"),
])
def test_an_explicit_re_decision_is_current_and_the_withdrawal_stays_in_history(redecide, lang):
    r = run(("Ananya", "Chalo, Surat se 50 piece ka trial order dete hain."),
            ("Kabir", "Unka GST registration bhi nahi hai."),
            ("Ananya", "Toh rehne do, Surat cancel."),
            ("Arjun", "Registration ho raha hai, is hafte aa jayega."),
            ("Ananya", redecide))
    assert dec_ids(r) == [5]
    h = hist(r)
    assert h[1]["status"] == "withdrawn" and h[5]["redecides"]["utterance_id"] == 1
    assert r["decisions"][0]["redecides"]["status"] == "withdrawn"


@pytest.mark.parametrize("mention", [
    "Honestly Hoskote was so nice though. That loading bay...",          # en: nostalgia
    "Hoskote rents will only go up, everyone's moving there.",            # en: unrelated same-topic remark
    "Should we have kept Hoskote?",                                       # en: a question
    "Hoskote wala godown accha tha yaar, sach mein.",                     # hi-rom: regret
    "Hoskote godown chala bagundi kada, kani parledu.",                   # te-rom: regret
])
def test_a_later_mention_never_revives_a_withdrawn_decision(mention):
    r = run(("Ananya", "Let's take the bigger Hoskote one."),
            ("Farhan", "They charge extra beyond city limits."),
            ("Ananya", "Okay, scrap Hoskote."),
            ("Nisha", mention))
    assert dec_ids(r) == [] and hist(r)[1]["status"] == "withdrawn"


@pytest.mark.parametrize("line", [
    "600 dati te appudu hub gurinchi malli matladadam.",    # te-rom: we'll talk about the hub again
    "600 cross hue toh hub pe phir se baat karenge.",       # hi-rom
    "If we cross 600 we can talk about it again.",          # en
])
def test_talking_about_it_again_is_a_deferral_not_a_decision(line):
    r = run(("Ananya", "Hub abhi nahi, Bangalore se hi dispatch."), ("Venkat", "Kani orders perigithe?"), ("Ananya", line))
    assert 3 not in dec_ids(r)


# ───────────── revisions: the new value is current, the old one is not ─────────────

def test_a_value_only_acceptance_of_a_change_proposal_supersedes_the_decision():
    r = run(("Ananya", "From now on every parcel above 2,000 rupees goes insured."),
            ("Imran", "Sorry, is it above 2,000 per parcel or per order?"),
            ("Ananya", "Per parcel."),
            ("Farhan", "Actually let's make it 1,500. Most linen shirts are 1,599, they'd fall outside."),
            ("Ananya", "Hmm, true. Okay, 1,500 and above."))
    assert 1 not in dec_ids(r) and hist(r)[1]["status"] == "superseded" and hist(r)[1]["superseded_by"]["utterance_id"] == 5
    assert len(r["decisions"]) == 1 and {4, 5} <= set(r["decisions"][0]["evidence"])  # the proposal and its acceptance


def test_a_value_only_acceptance_is_found_after_other_business():
    # dev14m19: the acceptance "Okay, 1,500 and above." of Farhan's "make it 1,500" was missed. (The original decision, eleven
    # turns back, is still not superseded: an anaphoric "make it" links only within six turns; a known remaining case.)
    r = run(("Ananya", "Okay okay. From now on every parcel above 2,000 rupees goes insured."),
            ("Farhan", "Insurance is 1.5 percent. On a kurta that's thirty rupees."),
            ("Ananya", "Fine, it's worth it."),
            (None, "[on speaker] Hello? Am I audible? This is from the courier side"),
            ("Farhan", "Yes, go ahead."),
            (None, "We can waive insurance charges if you sign the annual contract."),
            ("Ananya", "We're not signing an annual anything right now."),
            ("Nisha", "I'll file the claims for the eleven by Friday."),
            ("Imran", "Sorry, the insured thing, is it above 2,000 per parcel or per order?"),
            ("Ananya", "Per parcel."),
            ("Farhan", "Actually let's make it 1,500. Most linen shirts are 1,599, they'd fall outside."),
            ("Ananya", "Hmm, true. Okay, 1,500 and above."))
    assert any({11, 12} <= set(d["evidence"]) for d in r["decisions"])


def test_a_value_alone_does_not_accept_a_different_value():
    r = run(("Ananya", "From now on every parcel above 2,000 rupees goes insured."),
            ("Farhan", "Actually let's make it 1,500."),
            ("Ananya", "Okay, 1,800 and above."))
    assert not any(d["utterance_id"] == 2 for d in r["decisions"])


@pytest.mark.parametrize("plan,revise", [
    ("Haa, adi correct. 3 months yarn ippude konukundam.", "Okay, 3 months kaadu, 2 months chaalu."),   # te-rom
    ("Theek hai, 3 months ka yarn abhi le lete hain.", "Okay, 3 months nahi, 2 months ka lo."),          # hi-rom
])
def test_the_speaker_revising_the_value_of_her_own_plan_supersedes_it(plan, revise):
    r = run(("Venkat", "Yarn rate 12 percent perigindi."), ("Ananya", plan),
            ("Lakshmi", "Godown lo space konchem undi, 3 months ki saripodu emo."), ("Ananya", revise))
    assert dec_ids(r) == [4]
    assert hist(r)[2]["status"] == "superseded" and hist(r)[2]["superseded_by"]["utterance_id"] == 4


# ───────────── precision: statements, conditions, suggestions, deferrals ─────────────

@pytest.mark.parametrize("line", [
    "Current one is 610 but we keep getting pilling complaints.",   # habitual
    "2 roll mein 90-95 piece hi niklenge.",                          # intransitive Hindi future
    "Baaki 60 tab tak nahi banenge jab tak naya cotton roll nahi aata.",
    "Jaipur agreed to re-grade the M from the next batch.",          # a third party's agreement
    "Let's park that, I need to check with Vikram first.",           # deferral
    "Uske liye alag baithte hain.",
    "Adi fabric vachaka decide cheddam.",
    "Oka suggestion: full shift kakunda, metros ki matrame new partner istham.",   # a suggestion
])
def test_statements_suggestions_and_deferrals_are_not_decisions(line):
    r = run(("Meera", "Hmm, okay, let's see."), ("Ananya", line))
    assert 2 not in dec_ids(r)


@pytest.mark.parametrize("reply", [
    "Yeah, fine — if Varanasi delivers before the 25th, sarees go in at 15.",   # dev14m04
    "Theek hai, agar Varanasi 25 se pehle de de toh sarees 15 pe.",
])
def test_an_agreement_with_a_condition_attached_is_not_an_unconditional_decision(reply):
    r = run(("Ananya", "Let me think about sarees. Varanasi stock is low anyway."),
            ("Imran", "If Varanasi delivers the 30 sarees before the 25th, we could add sarees at 15 percent."),
            ("Ananya", reply))
    assert dec_ids(r) == []


def test_a_hortative_with_a_trailing_condition_is_not_settled_uncontested():
    r = run(("Harsha", "Forum mall December 18 to 20 available antunnaru."), ("Ananya", "Forum lo cheddam, if rent 50k lopala unte."),
            ("Harsha", "Sare."))
    assert 2 not in dec_ids(r)


def test_that_is_better_accepts_the_suggestion_right_before():
    r = run(("Kiran", "Sare, second partner ki shift cheddam November first nunchi."),
            ("Lakshmi", "Oka suggestion: full shift kakunda, metros ki matrame new partner."),
            ("Kiran", "Adi better. Metros ki matrame new partner, November first nunchi."))
    assert any({2, 3} <= set(d["evidence"]) for d in r["decisions"])


def test_telugu_trailing_adi_final_settles():
    r = run(("Ananya", "Ippatiki Hyderabad orders anni Bangalore nunche dispatch, adi final."))
    assert dec_ids(r) == [1]


@pytest.mark.parametrize("request_,reply", [
    ("Farhan, warehouse ka count kal tak bhej do.", "Haan, bhej dunga."),
    ("Harsha, OD follow up chey, repu.", "Sare, chestanu."),
    ("Imran, can you send the count by Friday?", "Sure, will do."),
])
def test_an_acknowledgement_of_a_request_is_not_a_second_task(request_, reply):
    spk = request_.split(",")[0]
    r = run(("Ananya", request_), (spk, reply))
    assert act_ids(r) == [1] and r["action_items"][0]["owner"] == spk


def test_a_reply_that_adds_its_own_task_is_still_a_task():
    r = run(("Ananya", "Farhan, warehouse ka count kal tak bhej do."), ("Farhan", "Haan, aur main Surat wale ko bhi call karunga."))
    assert act_ids(r) == [1, 2]


def test_asking_someone_and_reporting_back_stays_a_task():
    r = run(("Ravi", "GST rate change ayyinda?"), ("Kavya", "CA ni adigi chepta."))
    assert act_ids(r) == [2]


def test_shut_till_monday_is_no_deadline():
    r = run(("Ananya", "Farhan, order 300 boxes from the usual guy, next week is fine, he's shut till Monday anyway."))
    a = r["action_items"][0]
    assert a["due"] is None and a["due_text"]


# ───────────── dev14 (round-6.1 development set): floors at the measured values, rules only ─────────────
# Base b442e44 -> this change (decisions P/R, actions P/R): 0.577 (15/26) / 0.263 (15/57) -> 0.950 (19/20) / 0.333 (19/57);
# 0.868 (33/38) / 0.579 (33/57) -> 0.892 (33/37) / 0.579 (33/57); withdrawn decisions still current 5 -> 1 (dev14m19: a
# revision accepted eleven turns after the decision). Development numbers, not evidence of generalisation.
def test_dev14_development_floor(monkeypatch):
    import test_sunday_meetings_eval as ME
    from secondseat.sunday import meeting_extract as MX
    monkeypatch.setattr(MX, "_model_on", lambda: False)  # rules only, in either SUNDAY_EMBED mode
    monkeypatch.setitem(ME.SETS, "dev14", ME.FIXTURES / "wovenwhale_meetings_dev14.json")
    ME.totals.cache_clear()
    try:
        t = ME.totals("dev14")
    finally:
        ME.totals.cache_clear()
    for cat, (pmin, rmin) in {"decisions": (0.94, 0.33), "actions": (0.89, 0.57)}.items():
        sc = t["scores"][cat]
        assert sc["precision"] >= pmin and sc["recall"] >= rmin, (cat, sc)
    assert t["reversed_kept"] <= 1 and t["invented_owner"] == 0 and t["wrong_owner"] == 0 and t["invented_due"] <= 1

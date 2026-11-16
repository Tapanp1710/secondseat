"""WovenWhale meeting intelligence v2: meeting-date deadlines, owner evidence, speaker honesty, business-scoped cross-meeting
links, ranked memory, open actions across meetings, and the optional LLM summary label."""
from datetime import date
from pathlib import Path

import psycopg
import pytest

from test_sunday_api import ANANYA, OWNER_URL, RAVI, k, login, seeded

FIX = Path(__file__).resolve().parents[1] / "secondseat" / "sunday" / "fixtures"


CREATED: list[str] = []


@pytest.fixture(autouse=True)
def _cleanup():
    yield
    purge(*CREATED)  # these tests reuse WovenWhale words in a persistent database; leave no meetings behind
    CREATED.clear()


def lines_of(name):
    out = []
    for line in (FIX / name).read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            spk, text = line.split(":", 1)
            out.append((spk.split("(")[0].strip(), text.strip()))
    return out


def make(c, biz, title, lines, started):
    """Create a meeting, add typed lines ((speaker|None, text); None = audio, unknown speaker), pin its start date."""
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


def purge(*cids):
    """The kirana meetings these tests create reuse WovenWhale words; remove them so other tests' empty-memory checks hold."""
    with psycopg.connect(OWNER_URL) as o:
        o.execute("set session_replication_role = replica")  # utterances are append-only by trigger; this is test-database cleanup
        for cid in cids:
            for t in ("meeting_outputs", "utterances"):
                o.execute(f"delete from sd.{t} where conversation_id = %s", (cid,))
            o.execute("delete from sd.conversations where id = %s", (cid,))


def analyse(c, biz, cid):
    r = c.post(f"/api/sunday/b/{biz}/conversations/{cid}/analyse")
    assert r.status_code == 200, r.text
    return r.json()


def member(biz="wovenwhale"):
    from secondseat.sunday.core import Member
    return Member(biz, "x", biz, "owner", "00000000-0000-0000-0000-000000000000")


def conn(biz="wovenwhale"):
    from secondseat.db import get_engine, set_business
    c = get_engine().connect()
    set_business(c, biz)  # scoped like a request for member(biz) (row-level security, 0029)
    return c


@seeded
def test_deadlines_resolve_against_the_meeting_date_not_today(app):
    c = login(app, ANANYA)
    cid = make(c, "wovenwhale", "Old sync", [("Sam", "I'll send the report by Friday."), ("Sam", "I'll book the venue tomorrow.")],
               "2026-03-02T10:00:00+00:00")  # a Monday
    ins = analyse(c, "wovenwhale", cid)
    due = {a["text"]: a["due"] for a in ins["action_items"]}
    assert due["I'll send the report by Friday."] == "2026-03-06"
    assert due["I'll book the venue tomorrow."] == "2026-03-03"
    assert ins["method"] == "rule-based-v2" and ins["decisions_method"] == "rule-based-v2"


@seeded
def test_owner_evidence_and_unknown_speaker_never_assigned(app):
    c = login(app, ANANYA)
    cid = make(c, "wovenwhale", "Owners", [
        ("Sam", "I'll check the stock count by Friday."),
        ("Sam", "Priya, can you book the photographer?"),
        ("Sam", "Please share the lookbook with everyone."),
        ("Sam", "Zed will order the samples by Friday."),       # Zed is not in the meeting: no owner
        (None, "I'll send the revised quote tomorrow."),         # audio, unknown speaker
        (None, "We've decided to drop the silk line."),
    ], "2026-03-02T10:00:00+00:00")
    ins = analyse(c, "wovenwhale", cid)
    a = {x["text"]: x for x in ins["action_items"]}
    assert (a["I'll check the stock count by Friday."]["owner"], a["I'll check the stock count by Friday."]["owner_evidence"]) == ("Sam", "speaker")
    assert (a["Priya, can you book the photographer?"]["owner"], a["Priya, can you book the photographer?"]["owner_evidence"]) == ("Priya", "addressed")
    assert a["Please share the lookbook with everyone."]["owner"] is None
    assert a["Zed will order the samples by Friday."]["owner"] is None
    u = a["I'll send the revised quote tomorrow."]
    assert u["owner"] is None and u["owner_evidence"] is None and u["speaker"] == "Unknown speaker" and u["utterance_id"]
    d = ins["decisions"][0]
    assert d["speaker"] == "Unknown speaker" and d["utterance_id"]
    assert all(x["speaker"] and x["utterance_id"] for x in ins["action_items"] + ins["decisions"] + ins["summary_items"])


def ww_meeting_ids():
    with psycopg.connect(OWNER_URL) as o:
        return {str(r[0]) for r in o.execute("select id from sd.conversations where business_id = 'wovenwhale' and kind = 'meeting'")}


@seeded
def test_cross_meeting_links_stay_inside_the_business(app):
    w, kr = login(app, ANANYA), login(app, RAVI)
    a_id = make(w, "wovenwhale", "Merch sync 1", lines_of("wovenwhale_meeting.txt"), "2026-11-09T10:00:00+00:00")
    # a kirana meeting that uses the very same words, earlier than both
    k_id = make(kr, "kirana", "Kirana chat", lines_of("wovenwhale_meeting_2.txt"), "2026-11-02T10:00:00+00:00")
    if True:  # noqa
        b_id = make(w, "wovenwhale", "Merch sync 2", lines_of("wovenwhale_meeting_2.txt"), "2026-11-16T10:00:00+00:00")
        analyse(w, "wovenwhale", a_id)
        ins = analyse(w, "wovenwhale", b_id)
        mine = ww_meeting_ids()
        price = next(d for d in ins["decisions"] if "₹1,999" in d["text"])
        assert price["related"] and {r["conversation_id"] for r in price["related"]} <= mine and k_id not in mine
        rel = next(r for r in price["related"] if "1,899" in r["text"])  # the earlier price statement (older copies may also appear)
        assert rel["title"] and rel["utterance_id"] and rel["at"] and "kurta" in rel["shared_topics"]
        everything = ins["decisions"] + ins["action_items"]
        assert all(r["conversation_id"] in mine and r["conversation_id"] != b_id for x in everything for r in x["related"])
        banner = next(x for x in ins["action_items"] if "restock banner" in x["text"])
        assert banner["related"]
        # an earlier meeting never links forward, and the kirana meeting never links into WovenWhale
        first = analyse(w, "wovenwhale", a_id)
        assert all(r["conversation_id"] != b_id for x in first["decisions"] + first["action_items"] for r in x["related"])
        kin = analyse(kr, "kirana", k_id)
        assert all(r["conversation_id"] not in mine for x in kin["decisions"] + kin["action_items"] for r in x["related"])
        # memory is business scoped too
        hits = kr.get("/api/sunday/b/kirana/memory", params={"q": "linen kurta price"}).json()["items"]
        assert hits and all(h["conversation_id"] == k_id for h in hits)


@seeded
def test_fixture_two_follow_up_owners_and_dates(app):
    c = login(app, ANANYA)
    cid = make(c, "wovenwhale", "Follow-up", lines_of("wovenwhale_meeting_2.txt"), "2026-11-16T10:00:00+00:00")
    ins = analyse(c, "wovenwhale", cid)
    a = {x["text"]: x for x in ins["action_items"]}
    po = next(v for t, v in a.items() if "purchase order" in t)
    assert (po["owner"], po["due"]) == ("Rohit", "2026-11-19")
    pp = next(v for t, v in a.items() if "product page" in t)
    assert (pp["owner"], pp["due"]) == ("Meera", "2026-11-30")
    assert 3 <= len(ins["summary"]) <= 6 and len(set(ins["summary"])) == len(ins["summary"])
    assert any("1,999" in d["text"] for d in ins["decisions"])
    assert any("courier" in q["text"] for q in ins["open_questions"])


@seeded
def test_memory_is_ranked_and_carries_title_and_time(app):
    c = login(app, ANANYA)
    cid = make(c, "wovenwhale", "Pricing review", lines_of("wovenwhale_meeting_2.txt"), "2026-11-16T10:00:00+00:00")
    analyse(c, "wovenwhale", cid)
    items = c.get("/api/sunday/b/wovenwhale/memory", params={"q": "linen kurta price"}).json()["items"]
    assert items
    scores = [i["score"] for i in items]
    assert scores == sorted(scores, reverse=True)
    assert items[0]["kind"] in ("decision", "action_item") and "linen kurta price" in items[0]["text"].lower()
    assert all(i["title"] and i["at"] and i["conversation_id"] for i in items)
    assert {"decision", "utterance"} <= {i["kind"] for i in items}
    # a decision's utterance is not repeated as a plain utterance
    seen = [(i["conversation_id"], i["utterance_id"]) for i in items if i["utterance_id"]]
    assert len(seen) == len(set(seen))
    assert c.get("/api/sunday/b/wovenwhale/memory", params={"q": "x"}).json()["items"] == []
    assert c.get("/api/sunday/b/wovenwhale/memory", params={"q": "100%_zzz"}).json()["items"] == []  # wildcards are literal


@seeded
def test_open_actions_across_meetings_with_overdue_flag(app):
    from secondseat.sunday import conversations as C
    w, kr = login(app, ANANYA), login(app, RAVI)
    cid = make(w, "wovenwhale", "Overdue sync", [("Sam", "I'll send the vendor list by Friday."), ("Lee", "I'll file the GST return by 20 Dec.")],
               "2026-01-05T10:00:00+00:00")
    analyse(w, "wovenwhale", cid)
    kid = make(kr, "kirana", "Kirana only", [("Ravi", "I'll reorder the rice by Friday.")], "2026-01-05T10:00:00+00:00")
    analyse(kr, "kirana", kid)
    with conn() as cx:
        mine = [i for i in C.open_actions(cx, member(), today=date(2026, 1, 12)) if i["source"]["conversation_id"] == cid]
        assert {i["owner"] for i in mine} == {"Sam", "Lee"}
        sam = next(i for i in mine if i["owner"] == "Sam")
        assert sam["due"] == "2026-01-09" and sam["overdue"] and sam["days_overdue"] == 3
        lee = next(i for i in mine if i["owner"] == "Lee")
        assert lee["due"] == "2026-12-20" and not lee["overdue"]
        assert sam["source"]["title"] == "Overdue sync" and sam["source"]["utterance_id"] and sam["source"]["meeting_at"]
        allw = C.open_actions(cx, member(), today=date(2026, 1, 12))
        assert all(i["source"]["conversation_id"] != kid for i in allw)           # business scoped
        flags = [i["overdue"] for i in allw]
        assert flags == sorted(flags, reverse=True)                                 # overdue first
        assert not next(i for i in C.open_actions(cx, member(), today=date(2026, 1, 8)) if i["id"] == sam["id"])["overdue"]


class Stub:
    method = "llm:stub"

    def __init__(self, reply=None, boom=False):
        self.reply, self.boom = reply, boom

    def complete(self, system, user):
        if self.boom:
            raise TimeoutError("down")
        if self.reply is not None:
            return self.reply
        import json
        try:  # the bullets arrive as a JSON array of untrusted data; echo the first one
            return "- " + next(iter(json.loads(user).values()))[0]
        except ValueError:
            return "- " + user.splitlines()[0]


def test_llm_absent_by_default_and_failures_fall_back():
    from types import SimpleNamespace
    from secondseat.sunday import llm
    assert llm.get_provider(SimpleNamespace(llm_provider="auto", local_llm_base_url=None)) is None
    assert llm.get_provider(SimpleNamespace(llm_provider="none", local_llm_base_url="http://x/v1")) is None
    p = llm.get_provider(SimpleNamespace(llm_provider="auto", local_llm_base_url="http://x/v1", local_llm_model="m", llm_timeout_s=1))
    assert p.method == "llm:m"
    src = ["The price stays at ₹1,899. (Ananya)", "Launch is on 5 December. (Ananya)"]
    assert llm.rewrite_summary(src, Stub(boom=True)) == (src, "rule-based-v2")
    assert llm.rewrite_summary(src, Stub(reply="Price now ₹2,999 (Ananya)")) == (src, "rule-based-v2")  # invented number rejected
    assert llm.rewrite_summary(src, Stub(reply="")) == (src, "rule-based-v2")
    assert llm.rewrite_summary(src, Stub()) == (["The price stays at ₹1,899. (Ananya)"], "llm:stub")


@seeded
def test_llm_only_rewrites_the_summary_and_is_labelled(app):
    from secondseat.sunday import conversations as C
    c = login(app, ANANYA)
    cid = make(c, "wovenwhale", "LLM label", lines_of("wovenwhale_meeting.txt"), "2026-11-09T10:00:00+00:00")
    base = analyse(c, "wovenwhale", cid)
    assert base["method"] == "rule-based-v2"
    with conn() as cx:
        out = C.analyse_meeting(cx, member(), cid, llm=Stub())
    assert out["method"] == "llm:stub" and len(out["summary"]) == 1
    assert out["decisions_method"] == "rule-based-v2"
    assert [d["text"] for d in out["decisions"]] == [d["text"] for d in base["decisions"]]
    assert [(a["text"], a["owner"], a["due"]) for a in out["action_items"]] == [(a["text"], a["owner"], a["due"]) for a in base["action_items"]]
    with conn() as cx:
        out = C.analyse_meeting(cx, member(), cid, llm=Stub(boom=True))
    assert out["method"] == "rule-based-v2" and len(out["summary"]) >= 3

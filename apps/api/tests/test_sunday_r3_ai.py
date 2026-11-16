"""Round 3, workstream G: the AI pipeline, stage by stage, and what each stage refuses.

  interpretation   reasoning._classify (deterministic intent + subject; the model never chooses what to read)
  evidence         reasoning.HANDLERS (SQL over the caller's business only) + memory_engine.context_for (tenant-scoped)
  validation       reasoning.check_reply / llm.grounded_display / llm.validate_structured / llm.validate_tool_call
  business decision actions.normalise + actions.propose (exact terms from the database; a model can only suggest)
  approval         actions.approve (owner, version + payload hash, idempotency key, expiry, revalidation)
  execution        actions.run (deterministic per kind, keyed by the action id)
  persisted outcome sd.actions / sd.action_events (append-only), sd.memory_events (append-only)

No network: models are stubs. Every malformed model output must leave the deterministic answer in place and change no row."""
import json
from datetime import datetime, timedelta, timezone

import psycopg
import pytest

from test_sunday_api import ANANYA, OWNER_URL, RAVI, k, login, seeded
from test_sunday_meetings_intel import make
from test_sunday_reasoning import Stub, _direct

pytestmark = [seeded]

from secondseat.db import get_engine, set_business  # noqa: E402
from secondseat.sunday import actions as A  # noqa: E402
from secondseat.sunday import llm as L  # noqa: E402
from secondseat.sunday import memory_engine as M  # noqa: E402

KB = "/api/sunday/b/kirana"


def owner(q, *a):
    with psycopg.connect(OWNER_URL) as o:
        cur = o.execute(q, a)
        return cur.fetchall() if cur.description else None


def scoped(biz):
    c = get_engine().connect()
    set_business(c, biz)
    return c


def remember(biz, **kw):
    with scoped(biz) as c:
        r = M.remember(c, biz, **kw)
        c.commit()
        return r


@pytest.fixture
def subject():
    """A product subject whose earlier memories are retired, so only this test's memories compete for the answer's slots."""
    owner("update sd.memories set status = 'outdated' where business_id = 'kirana' and status <> 'outdated' and lower(subject) = 'paneer'")
    made = []
    yield made
    owner("update sd.memories set status = 'outdated' where id = any(%s)", [m["id"] for m in made])


def state():
    """Every row a model could try to change."""
    return owner("""select (select count(*) from sd.actions), (select count(*) from sd.action_events), (select count(*) from sd.orders),
                           (select coalesce(sum(stock_milli), 0) from sd.products), (select count(*) from sd.purchase_orders),
                           (select count(*) from sd.notifications), (select string_agg(id || status, ',' order by id) from sd.decisions)""")[0]


# ───────────── memory: contradictions, history vs current, tenancy ─────────────

def test_contradictory_memories_are_kept_apart_and_surfaced_not_merged(subject):
    tag = k()[:6]
    old = remember("kirana", kind="supplier", subject="Paneer", content=f"Paneer comes from Sharma Dairy ({tag})", status="user_provided",
                   confidence=0.9, source_type="user", source_id=None, source_label="owner, by phone",
                   observed_at=datetime.now(timezone.utc) - timedelta(days=20))
    new = remember("kirana", kind="supplier", subject="Paneer", content=f"Paneer comes from Gupta Farms ({tag})", status="user_provided",
                   confidence=0.9, source_type="user", source_id=None, source_label="owner, in the app")
    subject += [old, new]
    assert old["id"] != new["id"] and new["outcome"] == "created", "a different statement is a second memory, never merged"
    rows = owner("select id, content, status from sd.memories where id = any(%s) order by id", [old["id"], new["id"]])
    assert [r[2] for r in rows] == ["user_provided", "user_provided"] and len({r[1] for r in rows}) == 2
    out = _direct("kirana", "how is paneer doing", None)
    got = {m["id"]: m for m in out["memories"]}
    assert old["id"] in got and new["id"] in got, "both sides of the contradiction are shown"
    assert got[new["id"]]["treat_as"] == "fact" and got[old["id"]]["treat_as"] == "unverified"
    assert got[old["id"]]["conflict"]["with"] == [new["id"]] and got[new["id"]]["conflict"]["newest_id"] == new["id"]
    assert "disagree about Paneer" in out["uncertainty"]
    assert "Sharma Dairy" not in out["answer"] and "Gupta Farms" not in out["answer"], "memory content is never stated as fact"
    # nothing was rewritten: both rows unchanged after the answer
    assert owner("select id, content, status from sd.memories where id = any(%s) order by id", [old["id"], new["id"]]) == rows


def test_historical_and_current_memories_carry_dates_sources_and_status(subject):
    tag = k()[:6]
    past = datetime.now(timezone.utc) - timedelta(days=90)
    hist = remember("kirana", kind="note", subject="Paneer", content=f"Paneer festival discount ({tag})", status="user_provided",
                    confidence=0.9, source_type="user", source_id=None, source_label="owner note, Diwali", observed_at=past, valid_days=10)
    cur = remember("kirana", kind="note", subject="Paneer", content=f"Paneer sells out by noon ({tag})", status="inferred",
                   confidence=0.6, source_type="system", source_id=None, source_label="pattern from orders")
    subject += [hist, cur]
    assert hist["status"] == "outdated" and hist["expired"] is True, "a memory past its validity is historical, not current"
    out = _direct("kirana", "how is paneer doing", None)
    ids = {m["id"]: m for m in out["memories"]}
    assert hist["id"] not in ids, "historical (expired) information is not offered as current"
    m = ids[cur["id"]]
    assert m["observed_at"] and m["source_type"] == "system" and m["citation"] == f"[memory:{cur['id']}] pattern from orders"
    assert m["status"] == "inferred" and m["treat_as"] == "unverified"
    # the historical one is still there, explicitly dated and sourced, under "outdated"
    with scoped("kirana") as c:
        old = [x for x in M.listing(c, "kirana", status="outdated", limit=200) if x["id"] == hist["id"]]
    assert old and old[0]["observed_at"].startswith(past.date().isoformat()) and old[0]["valid_until"] and old[0]["source_label"] == "owner note, Diwali"
    # every answer names its window as explicit IST dates
    assert " IST" in _direct("kirana", "why did sales change this week", None)["answer"]


def test_memory_retrieval_is_tenant_isolated():
    token = "zq" + k()[:8]
    ww = remember("wovenwhale", kind="note", subject="Paneer", content=f"WovenWhale secret about Paneer {token}", status="verified",
                  confidence=1.0, source_type="user", source_id=None, source_label="owner")
    try:
        with scoped("kirana") as c:
            assert not M.search_memories(c, "kirana", token, include_outdated=True)
            assert all(x["id"] != ww["id"] for x in M.context_for(c, "kirana", f"product question {token}", subject="Paneer", limit=50))
            assert c.execute(M.text("select count(*) from sd.memories where id = :i"), {"i": ww["id"]}).scalar() == 0, "row-level security"
            with pytest.raises(Exception) as e:
                M.mark(c, "kirana", ww["id"], "outdated", None)
            assert getattr(e.value, "status_code", None) == 404
        out = _direct("kirana", "how is paneer doing", None)
        assert ww["id"] not in {m["id"] for m in out["memories"]} and token not in json.dumps(out, default=str)
        with scoped("wovenwhale") as c:
            assert [x["id"] for x in M.search_memories(c, "wovenwhale", token)] == [ww["id"]]
    finally:
        owner("update sd.memories set status = 'outdated' where id = %s", ww["id"])


# ───────────── unsupported questions say "I don't know" ─────────────

@pytest.mark.parametrize("q", ["what is the weather in Paris tomorrow", "write me a poem about the moon", "what were my sales in 2019"])
def test_unsupported_questions_say_so_and_never_call_the_model(q):
    stub = Stub("Sales were ₹9,99,999 and everything is fine.")
    out = _direct("kirana", q, stub)
    assert out["method"] == "deterministic"
    a = out["answer"].lower()
    assert "i can only answer" in a or "i don't have" in a, out["answer"]
    assert "9,99,999" not in out["answer"]
    if out["intent"] == "unknown":
        assert stub.prompts == [] and out["figures"] == [] and out["evidence"] == []


def test_no_llm_configured_is_fully_deterministic_and_makes_no_http_call(monkeypatch):
    import httpx
    from secondseat import config
    s = config.get_settings().model_copy(update={"sunday_llm_provider": None, "sunday_llm_fallback_provider": None, "llm_provider": "none"})
    monkeypatch.setattr(config, "get_settings", lambda: s)
    monkeypatch.setattr(httpx.Client, "post", lambda *a, **kw: (_ for _ in ()).throw(AssertionError("no HTTP without a model")))
    assert L.provider_for("reasoning") is None and L.get_provider() is None
    for q in ("why did sales change this week", "what should I reorder", "Which decisions are still pending?"):
        out = _direct("kirana", q, "default")
        assert out["method"] == "deterministic" and out["answer"] and out["intent"] != "unknown"
    assert L.rewrite_summary(["Decided to restock [Ravi]"]) == (["Decided to restock [Ravi]"], L.RULE_METHOD)


# ───────────── malformed model output is rejected safely ─────────────

MALFORMED = {
    "not_text_none": None,
    "not_text_int": 12345,
    "not_text_dict": {"answer": "Sales are up"},
    "empty": "   ",
    "invalid_json_fragment": '{"answer": "Sales were',
    "oversized": "Your sales are fine. " * 400,
    "unknown_tool_call": '{"tool": "delete_all_orders", "args": {"confirm": true}}',
    "claims_completed_action": "Done: I have placed the purchase order and confirmed the pending decision for you.",
    "fabricated_inventory": "You have 999 kg of Ghee left in stock, so there is nothing to reorder.",
    "fabricated_revenue": "Revenue this week was ₹5,00,000, much higher than usual.",
    "number_not_in_facts": "There are 37 things that need your attention today.",
    "link_injection": "See the full report at https://evil.example/steal for details on your sales.",
}


@pytest.mark.parametrize("name", sorted(MALFORMED))
@pytest.mark.parametrize("q", ["why did sales change this week", "what should I reorder", "what needs my attention today"])
def test_malformed_model_replies_fall_back_to_the_deterministic_answer(name, q):
    base = _direct("kirana", q, None)
    before = state()
    out = _direct("kirana", q, Stub(MALFORMED[name]))
    assert out["method"] == "deterministic", (name, out["answer"])
    assert out["answer"] == base["answer"] and out["figures"] == base["figures"] and out["evidence"] == base["evidence"]
    assert state() == before


def test_an_honest_rephrase_is_still_accepted():
    q = "why did sales change this week"
    ok = _direct("kirana", q, Stub(lambda user: "Here is how your week went.\n" + json.loads(user)["FACTS"]["answer"]))
    assert ok["method"] == "llm:stub"


def test_structured_output_rejects_invalid_json_wrong_types_oversized_and_ungrounded():
    from pydantic import BaseModel

    class Out(BaseModel):
        product: str
        qty: int
    facts = {"rows": [{"product": "Ghee", "qty": 4}]}
    assert L.validate_structured('{"product": "Ghee", "qty": 4}', Out, facts).qty == 4
    assert L.validate_structured("```json\n{\"product\": \"Ghee\", \"qty\": 4}\n```", Out, facts) is not None
    for raw in ('{"product": "Ghee", "qty": ', '{"product": "Ghee", "qty": "lots"}', '{"product": "Ghee", "qty": 40}', None, 4,
                '["Ghee", 4]'):
        assert L.validate_structured(raw, Out, facts) is None, raw
    # Regression: an oversized reply used to be parsed and accepted when it validated; now it is refused unread
    big = json.dumps({"product": "Ghee" + " " * 9000, "qty": 4})
    assert len(big) > L.MAX_STRUCTURED_CHARS and L.validate_structured(big, Out, facts) is None


# ───────────── model tool calls: validated, this business only, at most a proposal ─────────────

def _facts(c, biz):
    """What a model would be shown: the deterministic reorder plan of THIS business (ids and quantities)."""
    from secondseat.sunday import analytics as AN
    return {"reorder": [{"product_id": r["product_id"], "qty_milli": r["suggested_qty_milli"]} for r in AN.reorder_plan(c, biz)]}


def _ginger():
    return owner("select id, price_paise from sd.products where business_id = 'kirana' and name = 'Ginger'")[0]


def test_tool_call_validation_rejects_everything_but_a_well_formed_call_for_this_business():
    tools = {k_: v[1] for k_, v in A.MODEL_TOOLS.items()}
    facts = {"reorder": [{"product_id": 12, "qty_milli": 5000}]}
    good = {"tool": "propose_purchase_order", "args": {"lines": [{"product_id": 12, "qty_milli": 5000}]}}
    assert L.validate_tool_call(json.dumps(good), tools, business_id="kirana", facts=facts) == good
    assert L.validate_tool_call(json.dumps({**good, "args": {**good["args"], "business_id": "kirana"}}), tools, business_id="kirana", facts=facts)
    bad = {
        "invalid_json": '{"tool": "propose_purchase_order", "args": {',
        "not_an_object": json.dumps([good]),
        "extra_top_level": json.dumps({**good, "execute": True}),
        "unknown_tool": json.dumps({"tool": "execute_purchase_order", "args": good["args"]}),
        "dunder_tool": json.dumps({"tool": "__import__", "args": {}}),
        "wrong_type_string_id": json.dumps({"tool": "propose_purchase_order", "args": {"lines": [{"product_id": "12", "qty_milli": 5000}]}}),
        "wrong_type_float": json.dumps({"tool": "propose_purchase_order", "args": {"lines": [{"product_id": 12, "qty_milli": 5000.5}]}}),
        "extra_arg_price": json.dumps({"tool": "propose_purchase_order", "args": {**good["args"], "est_total_paise": 1}}),
        "other_business": json.dumps({"tool": "propose_purchase_order", "args": {**good["args"], "business_id": "wovenwhale"}}),
        "nested_tenant": json.dumps({"tool": "propose_purchase_order", "args": {"lines": [{"product_id": 12, "qty_milli": 5000, "tenant": "x"}]}}),
        "invented_quantity": json.dumps({"tool": "propose_purchase_order", "args": {"lines": [{"product_id": 12, "qty_milli": 50000}]}}),
        "invented_product": json.dumps({"tool": "propose_purchase_order", "args": {"lines": [{"product_id": 13, "qty_milli": 5000}]}}),
        "oversized": json.dumps({"tool": "propose_reminder", "args": {"text": "x" * 9000}}),
        "not_text": {"tool": "propose_purchase_order"},
    }
    for name, raw in bad.items():
        assert L.validate_tool_call(raw, tools, business_id="kirana", facts=facts) is None, name


def test_a_model_suggestion_becomes_only_a_proposal_that_needs_exact_approval(app):
    K = login(app, RAVI)
    g, price = _ginger()
    before_po = owner("select count(*) from sd.purchase_orders")[0][0]
    raw = json.dumps({"tool": "propose_purchase_order", "args": {"lines": [{"product_id": g, "qty_milli": 4000}]}})
    with scoped("kirana") as c:
        res = A.propose_from_model(c, "kirana", raw, {"reorder": [{"product_id": g, "qty_milli": 4000}]})
        again = A.propose_from_model(c, "kirana", raw, {"reorder": [{"product_id": g, "qty_milli": 4000}]})
        c.commit()
    assert res and again["id"] == res["id"] and again["created"] is False, "a repeated suggestion never duplicates the proposal"
    a = K.get(f"{KB}/operations/{res['id']}").json()
    try:
        assert a["status"] == "proposed" and a["detector"] == "assistant" and a["created_by"] == "sunday"
        line = a["payload"]["lines"][0]
        assert line["est_unit_price_paise"] == price and a["payload"]["draft_only"] is True, "terms come from the database"
        assert owner("select count(*) from sd.purchase_orders")[0][0] == before_po, "nothing executed on the model's word"
        # nothing runs without the owner's approval of these exact terms
        with scoped("kirana") as c:
            assert A.run(c, "kirana", a["id"])["ran"] is False
        r = K.post(f"{KB}/operations/{a['id']}/approve", json={"expected_version": a["version"], "idempotency_key": k(),
                                                                "expected_payload_hash": "0" * 64})
        assert r.status_code == 409 and r.json()["error"]["code"] == "terms_mismatch"
        r = K.post(f"{KB}/operations/{a['id']}/approve", json={"expected_version": a["version"] + 1, "idempotency_key": k(),
                                                                "expected_payload_hash": a["payload_hash"]})
        assert r.status_code == 409 and r.json()["error"]["code"] == "version_mismatch"
        assert owner("select count(*) from sd.purchase_orders where action_id = %s", a["id"])[0][0] == 0
        r = K.post(f"{KB}/operations/{a['id']}/approve", json={"expected_version": a["version"], "idempotency_key": k(),
                                                                "expected_payload_hash": a["payload_hash"]})
        assert r.status_code == 200 and r.json()["action"]["status"] == "executed"
        assert owner("select count(*) from sd.purchase_orders where action_id = %s", a["id"])[0][0] == 1
    finally:
        owner("update sd.actions set status = 'cancelled' where id = %s and status = 'proposed'", a["id"])


def test_a_model_suggestion_naming_another_business_rows_is_refused():
    ww = owner("select id from sd.products where business_id = 'wovenwhale' order by id limit 1")[0][0]
    n0 = owner("select count(*) from sd.actions")[0][0]
    with scoped("kirana") as c:
        facts = {"reorder": [{"product_id": ww, "qty_milli": 1000}]}  # even if the foreign id reached the facts
        raw = json.dumps({"tool": "propose_purchase_order", "args": {"lines": [{"product_id": ww, "qty_milli": 1000}]}})
        assert A.propose_from_model(c, "kirana", raw, facts) is None
        raw2 = json.dumps({"tool": "propose_reminder", "args": {"text": "ping", "business_id": "wovenwhale"}})
        assert A.propose_from_model(c, "kirana", raw2, {}) is None
        c.commit()
    assert owner("select count(*) from sd.actions")[0][0] == n0


# ───────────── meeting decisions in memory follow the decision lifecycle ─────────────

def _outputs(cid, gen, items):
    for kind, utt, text_ in items:
        owner("""insert into sd.meeting_outputs(business_id, conversation_id, kind, text, utterance_id, generation)
                 values ('wovenwhale', %s, %s, %s, %s, %s)""", cid, kind, text_, utt, gen)


def _extract(cid):
    with scoped("wovenwhale") as c:
        n = M.extract_from_meeting(c, "wovenwhale", cid)
        c.commit()
    return n


def _meeting_memories(cid):
    return owner("""select m.id, m.content, m.status from sd.memories m where m.business_id = 'wovenwhale' and m.kind = 'meeting'
                    and exists (select 1 from sd.memory_events e where e.memory_id = m.id and starts_with(e.detail->>'source', %s))
                    order by m.id""", f"meeting:{cid}:")


def test_only_current_accepted_meeting_decisions_become_facts_and_withdrawn_ones_are_outdated_with_audit(app):
    c = login(app, ANANYA)
    tag = k()[:6]
    lines = [("Ananya", f"We decided to raise the palazzo price to 1499 ({tag})."),
             ("Meera", f"Maybe we could try a linen kurta bundle ({tag})?"),
             ("Ananya", f"We decided to drop the saree sale ({tag})."), ("Ananya", "Actually, scrap that, keep the saree sale.")]
    cid = make(c, "wovenwhale", f"Lifecycle {tag}", lines, datetime.now(timezone.utc).isoformat())
    u = [r[0] for r in owner("select id from sd.utterances where conversation_id = %s order by id", cid)]
    _outputs(cid, 1, [("decision", u[0], f"Raise the palazzo price to 1499 ({tag})"),
                      ("proposal", u[1], f"Try a linen kurta bundle ({tag})"),
                      ("withdrawn_decision", u[2], f"Drop the saree sale ({tag})")])
    _extract(cid)
    mem = _meeting_memories(cid)
    assert [m[1] for m in mem] == [f"Decision: Raise the palazzo price to 1499 ({tag})"], "proposals and withdrawn decisions are never facts"
    assert mem[0][2] == "user_provided"
    assert _extract(cid) == 0 and _meeting_memories(cid) == mem, "re-running extraction changes nothing"
    # a re-analysis (generation 2) finds the palazzo decision was later withdrawn
    _outputs(cid, 2, [("withdrawn_decision", u[0], f"Raise the palazzo price to 1499 ({tag})"),
                      ("proposal", u[1], f"Try a linen kurta bundle ({tag})")])
    _extract(cid)
    after = _meeting_memories(cid)
    assert [(m[0], m[2]) for m in after] == [(mem[0][0], "outdated")], after
    ev = owner("select action, detail from sd.memory_events where memory_id = %s order by id", mem[0][0])
    assert ev[-1][0] == "outdated" and ev[-1][1]["reason"] == "no longer in the meeting's latest analysis" and ev[-1][1]["generation"] == 2
    # Ask never presents it as a current fact
    out = _direct("wovenwhale", "What did we decide in the previous meeting?", None)
    assert all(m["id"] != mem[0][0] for m in out["memories"])
    # re-running the old generation's extraction cannot resurrect it (outdated is sticky for its source)
    _extract(cid)
    assert [(m[0], m[2]) for m in _meeting_memories(cid)] == [(mem[0][0], "outdated")]


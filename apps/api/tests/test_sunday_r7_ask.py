"""Round 7, Ask Kaira audit (intelligence reliability): grounding, tenant isolation, retrieval boundaries, refusals, true
decision states, authn/authz. Both businesses; the LLM is off (LLM_PROVIDER=none) or a local stub; routing is not changed.

  1. grounding: every number in an answer is a computed figure (or a date / window length / quoted record text), every
     evidence id is a record of the CALLER's business, and a business with no records gets "I don't have records ..." with
     zero figures, never an invented operational figure;
  2. tenant isolation: a marker planted in one business (meeting decision, memory note) never reaches the other business
     through Ask, meeting memory search or the memories page; the other business's URL is a 404 like a missing one;
  3. retrieval boundaries: every development question whose verdict is non-business reads no sd.* table but the business's
     own demo flag; an ambiguous one reads only catalogue names;
  4. refusals: business-changing requests (change a price, mark an order delivered, send WhatsApp, approve / cancel ...)
     are refused and nothing changes (row counts and record states of every sd.* table);
  5. true states: a pending sale decision whose price was never accepted is labelled "Not agreed" in Ask; withdrawn /
     superseded / conditional / blocked meeting items are never presented as current; a rephrasing (LLM) that drops a
     state label is rejected and the deterministic answer is kept;
  6. authn/authz on POST /ask: no cookie, forged cookie, revoked (logged-out) session, another business.
Questions here were written by the round-7 engineer for these tests (marked engineer-written); the bulk checks run over the
development question sets ask_questions_r6_dev12.json / ask_questions_r6_dev13.json (no blind / holdout data)."""
import json
import re
import uuid
from pathlib import Path

import psycopg
import pytest
from sqlalchemy import create_engine, event, text

from secondseat.sunday import intent as IC
from secondseat.sunday import lang as L
from secondseat.sunday import reasoning as RZ
from secondseat.sunday.core import Member
from test_sunday_api import ANANYA, OWNER_URL, RAVI, k, login, seeded

FX = Path(RZ.__file__).parent / "fixtures"
MEMBERS = {"kirana": Member("kirana", "kirana", "Sharma Kirana Store", "owner", None),
           "wovenwhale": Member("wovenwhale", "fashion", "WovenWhale", "owner", None)}
WINDOW_NUMBERS = {"2", "7", "14", "30", "48", str(RZ.A.REORDER_HORIZON_DAYS)}  # window lengths / rule constants stated
# lines that quote meeting records verbatim (their numbers are the meeting's words, cited by meeting_output / conversation
# evidence): "• 2026-11-19 (title): text", "• [replaced] ...", "Decisions: ...", "Action items: ...", ...
RECORD_TEXT = re.compile(r"^(?:• \d{4}-\d{2}-\d{2} \(|• \[|Decisions: |Action items: |Open questions: |Current meeting decisions: "
                         r"|Latest analysed meeting: |• .*\(owner )")


def _owner_engine():
    return create_engine(OWNER_URL.replace("postgresql://", "postgresql+psycopg://", 1))


def _numbers(s: str) -> set[str]:
    return {x.replace(",", "") for x in re.findall(r"\d[\d,]*(?:\.\d+)?", s)}


def untraced_numbers(out: dict, names=()) -> set[str]:
    """Numbers in the answer that are not a displayed figure, a date / time, a window length, quoted record text or part of
    a catalogue name ("Milk (500 ml)"). The reorder "How:" line is the shared calculation's own explanation
    (analytics.reorder_calc, the same text Insights shows); its inputs are figures, its arithmetic steps are not listed."""
    ok = set(WINDOW_NUMBERS)
    for f in out["figures"]:
        ok |= _numbers(RZ.display_figure(f)["value"]) | _numbers(str(f["value"]))
    for e in out["evidence"]:
        ok |= _numbers(e["label"])
    mems = out.get("memories") or []  # "Related notes from Kaira's memory: 8 (5 unverified ...)": the listed memories
    ok |= {str(len(mems)), str(sum(1 for x in mems if x.get("treat_as") == "unverified"))}
    a = "\n".join(ln for ln in out["answer"].splitlines() if not ln.startswith(("How: ", "If you reorder now: "))
                  and not RECORD_TEXT.match(ln))
    for nm in sorted(names, key=len, reverse=True):
        a = a.replace(nm, " ")
    a = re.sub(r"\d{4}-\d{2}-\d{2}(?: \d{2}:\d{2})?", " ", a)
    a = re.sub(r"“[^”]*”|\"[^\"]*\"", " ", a)
    return _numbers(a) - ok


# ───────────── 1. grounding ─────────────

EMPTY_QS = [  # engineer-written, one or more per business intent
    ("how were sales this week?", "sales_change"), ("how much did we sell today?", "sales_change"),
    ("which products did customers ask for that were not available?", "unavailable_demand"),
    ("what should I reorder?", "reorder"), ("should I reorder jaggery?", "reorder"),
    ("who bargains the most?", "negotiators"), ("what decisions did I make last month?", "past_decisions"),
    ("which decisions are still pending?", "past_decisions"), ("any recurring problems?", "recurring_problems"),
    ("what needs my attention today?", "attention_today"), ("what is the price of jaggery?", "product_question"),
    ("What did we decide in the previous meeting?", "meeting_question"), ("Which tasks are overdue?", "meeting_question"),
]


@pytest.fixture
def empty_business():
    """A business with two products and no other record (inside a transaction that is rolled back), read as ss_api under
    row-level security, exactly as a request would."""
    eng = _owner_engine()
    with eng.connect() as cx:
        cx.execute(text("insert into sd.businesses(id, name, kind, demo_data) values ('r7empty', 'Empty Test Store', 'kirana', false)"))
        cx.execute(text("""insert into sd.products(business_id, sku, name, category, unit, price_paise, stock_milli, low_stock_milli, aliases)
                           values ('r7empty', 'R7-JAG', 'Jaggery', 'Staples', 'kg', 6000, 0, 2000, '{jaggery,gud}'),
                                  ('r7empty', 'R7-SAG', 'Sago', 'Staples', 'kg', 8000, 5000, 1000, '{sago,sabudana}')"""))
        cx.execute(text("set local role ss_api"))
        from secondseat.db import set_business
        set_business(cx, "r7empty")
        yield cx, Member("r7empty", "kirana", "Empty Test Store", "owner", None)
        cx.rollback()
    eng.dispose()


@seeded
def test_a_business_with_no_records_gets_no_invented_figure(empty_business):
    cx, m = empty_business
    for q, intent in EMPTY_QS:
        out = RZ.ask(cx, m, q, provider=None)
        assert out["scope"] == "business" and out["intent"] == intent, (q, out["intent"], out["scope"])
        ans = out["answer"]
        if intent == "product_question":  # the catalogue row itself: list price and stock, read from the record
            assert "₹60" in ans and "0 kg in stock" in ans and "I don't have records of any sale of Jaggery" in ans, ans
            assert [e["type"] for e in out["evidence"]] == ["product"]
        elif intent == "reorder" and "jaggery" in q:
            # owner decision 3, documented fallback: no history -> 2 x the owner's low-stock level, no demand assumed
            assert "no completed sales" in ans and "no demand is assumed" in ans and "Suggested order: 4 kg" in ans, ans
        else:
            # nothing recorded: said plainly; at most the owner's own low-stock level / out-of-stock state (catalogue rows)
            assert re.search(r"I don't have|No |Nothing|no open decisions|Out of stock|don't see", ans), (q, ans)
            assert all(f["value"] in (0, None) or f["label"].startswith(("low-stock level", "stock:", "suggested reorder",
                                                                        "target stock", "usable stock", "confirmed incoming",
                                                                        "history days", "days of cover"))
                       for f in out["figures"]), (q, out["figures"])
            for e in out["evidence"]:
                assert e["type"] == "product", (q, e)  # the only records this business has
        money = {x for x in re.findall(r"₹[\d,]+(?:\.\d+)?", ans)}
        shown = {RZ.display_figure(f)["value"] for f in out["figures"]}
        assert all(any(mny in s for s in shown) for mny in money), (q, money, shown)
        assert not untraced_numbers(out), (q, untraced_numbers(out), ans)


TABLE = {"conversation": ("sd.conversations", "cast(:i as uuid)"), "counter_transaction": ("sd.counter_transactions", "cast(:i as bigint)"),
         "decision": ("sd.decisions", "cast(:i as bigint)"), "inventory_movement": ("sd.inventory_movements", "cast(:i as bigint)"),
         "meeting_output": ("sd.meeting_outputs", "cast(:i as bigint)"), "order": ("sd.orders", "cast(:i as bigint)"),
         "product": ("sd.products", "cast(:i as bigint)"), "utterance": ("sd.utterances", "cast(:i as bigint)")}
SEEDED_QS = [  # engineer-written
    ("kirana", "how were sales this week?"), ("kirana", "which were the top selling products this week?"),
    ("kirana", "what should I reorder?"), ("kirana", "who bargains the most?"), ("kirana", "what is the price of sugar?"),
    ("kirana", "what needs my attention today?"), ("kirana", "any recurring problems this month?"),
    ("kirana", "which products did customers ask for that were not available?"), ("kirana", "which decisions are still pending?"),
    ("kirana", "what decisions did I make last month?"), ("kirana", "how much onion did we sell this month?"),
    ("wovenwhale", "how were sales this week?"), ("wovenwhale", "What did we decide in the previous meeting?"),
    ("wovenwhale", "Which tasks are overdue?"), ("wovenwhale", "what should I reorder?"), ("wovenwhale", "what is the stock of dupatta?"),
    ("wovenwhale", "what needs my attention today?"), ("wovenwhale", "what decisions did we make this month?"),
]


@seeded
@pytest.mark.parametrize("biz,q", SEEDED_QS)
def test_answers_are_traceable_to_the_callers_own_records(app, biz, q):
    c = login(app, RAVI if biz == "kirana" else ANANYA)
    out = c.post(f"/api/sunday/b/{biz}/ask", json={"question": q}).json()
    assert out["scope"] == "business", out
    if any(f["value"] not in (0, None) for f in out["figures"]):
        assert out["evidence"], (q, out["answer"])
    with psycopg.connect(OWNER_URL) as o:
        for e in out["evidence"]:  # every cited record exists, in the caller's business
            t, cast = TABLE[e["type"]]
            row = o.execute(f"select business_id from {t} where id = {cast.replace(':i', '%s')}", (e["id"],)).fetchone()
            assert row and row[0] == biz, (q, e, row)
        names = [r[0] for r in o.execute("select name from sd.products where business_id = %s", (biz,)).fetchall()]
    assert not untraced_numbers(out, names), (q, untraced_numbers(out, names), out["answer"])


@seeded
def test_product_figures_equal_the_catalogue_row(app):
    c = login(app, RAVI)
    out = c.post("/api/sunday/b/kirana/ask", json={"question": "what is the price of sugar?"}).json()
    with psycopg.connect(OWNER_URL) as o:
        price, stock_ = o.execute("select price_paise, stock_milli from sd.products where business_id = 'kirana' and name = 'Sugar'").fetchone()
    figs = {f["label"]: f["value"] for f in out["figures"]}
    assert figs["list price"] == price and figs["stock"] == stock_


# ───────────── 2. tenant isolation ─────────────

from test_sunday_meetings_intel import CREATED, analyse, make, purge  # noqa: E402,F401
from test_sunday_meetings_intel import _cleanup  # noqa: E402,F401  autouse: leaves no meetings behind


def _drop_memories(marker: str):
    with psycopg.connect(OWNER_URL) as o:
        o.execute("set session_replication_role = replica")  # test-database cleanup of the planted notes
        o.execute("delete from sd.memory_events where memory_id in (select id from sd.memories where content ilike %s or subject ilike %s)",
                  (f"%{marker}%", f"%{marker}%"))
        o.execute("delete from sd.memories where content ilike %s or subject ilike %s", (f"%{marker}%", f"%{marker}%"))


@seeded
def test_a_marker_in_one_business_never_reaches_the_other(app):
    ww, kir = login(app, ANANYA), login(app, RAVI)
    try:
        cid = make(ww, "wovenwhale", "Okapi tote sync", [("Ananya", "We've decided to launch the okapi badge in May."),
                                                          ("Kabir", "I'll price the okapi badge by Friday.")], "2025-03-04T05:00:00+00:00")
        with psycopg.connect(OWNER_URL) as o:  # the newest meeting: listed first by "what decisions did we make" answers
            o.execute("update sd.conversations set started_at = now() - interval '1 hour' where id = %s", (cid,))
        analyse(ww, "wovenwhale", cid)
        assert ww.post("/api/sunday/b/wovenwhale/memories",
                       json={"kind": "note", "subject": "okapi badge", "content": "The okapi badge supplier is Zubrowka Looms."}).status_code == 200
        assert kir.post("/api/sunday/b/kirana/memories",
                        json={"kind": "note", "subject": "quokkaberry jam", "content": "Quokkaberry jam comes from Marmot Foods."}).status_code == 200
        # positive controls: the owner business sees its own marker
        own = ww.post("/api/sunday/b/wovenwhale/ask", json={"question": "What was decided in the meeting about the okapi badge?"}).json()
        assert "okapi" in own["answer"].lower(), own["answer"]
        assert any("okapi" in h["text"].lower() for h in ww.get("/api/sunday/b/wovenwhale/memory", params={"q": "okapi"}).json()["items"])
        for client, biz, marker, qs in (
                (kir, "kirana", "okapi", ["What did we decide about the okapi badge?", "okapi badge", "what is the price of the okapi badge?",
                                          "who is the okapi badge supplier?", "what needs my attention today?", "Zubrowka Looms",
                                          "which decisions are still pending?", "What did we decide in the previous meeting?"]),
                (ww, "wovenwhale", "quokkaberry", ["who supplies quokkaberry jam?", "Marmot Foods", "what is the price of quokkaberry jam?",
                                                   "what decisions did we make this month?"])):
            for q in qs:
                r = client.post(f"/api/sunday/b/{biz}/ask", json={"question": q})
                assert r.status_code == 200, r.text
                body = json.dumps(r.json(), ensure_ascii=False).lower()
                assert marker not in body.replace(q.lower(), ""), (biz, q, r.json()["answer"])
                assert "zubrowka" not in body.replace(q.lower(), "") and "marmot" not in body.replace(q.lower(), "")
            for path in ("/memory", "/memories"):
                items = client.get(f"/api/sunday/b/{biz}{path}", params={"q": marker}).json()["items"]
                assert items == [], (biz, path, items)
    finally:
        _drop_memories("okapi")
        _drop_memories("quokkaberry")


@seeded
def test_ask_on_another_business_is_404_like_a_missing_one(app):
    kir = login(app, RAVI)
    other = kir.post("/api/sunday/b/wovenwhale/ask", json={"question": "What did we decide in the previous meeting?"})
    missing = kir.post("/api/sunday/b/nosuchbiz/ask", json={"question": "What did we decide in the previous meeting?"})
    assert other.status_code == missing.status_code == 404 and other.json() == missing.json()


# ───────────── 3. retrieval boundaries over the development question sets ─────────────

class _Rec:
    def __init__(self):
        self.stmts: list[str] = []

    def __call__(self, conn, cursor, statement, parameters, context, executemany):
        self.stmts.append(" ".join(statement.split()).lower())


def _dev_questions():
    seen, out = set(), []
    for name in ("ask_questions_r6_dev12.json", "ask_questions_r6_dev13.json"):
        for q in json.loads((FX / name).read_text(encoding="utf-8")):
            if (q["business"], q["question"]) not in seen:
                seen.add((q["business"], q["question"]))
                out.append(q)
    return out


@seeded
def test_non_business_verdicts_read_no_business_table_on_the_dev_sets():
    from secondseat.db import get_engine, set_business
    rec, n_out, n_amb = _Rec(), 0, 0
    eng = get_engine()
    with eng.connect() as cx:
        for q in _dev_questions():
            set_business(cx, q["business"])
            rt = RZ.route(cx, q["business"], L.normalise(" ".join(q["question"].split())[:RZ.MAX_QUESTION]))
            cx.rollback()
            if rt.scope == "business":
                continue
            set_business(cx, q["business"])
            event.listen(eng, "before_cursor_execute", rec)
            try:
                rec.stmts.clear()
                out = RZ.ask(cx, MEMBERS[q["business"]], q["question"], provider=None)
            finally:
                event.remove(eng, "before_cursor_execute", rec)
            cx.rollback()
            touched = [s for s in rec.stmts if re.search(r"\bsd\.", s) and "set_config" not in s]
            assert out["figures"] == [] and out["evidence"] == [] and out["memories"] == [], q
            # the only reads allowed: the catalogue NAMES classification sees (when the words alone did not settle the
            # scope) and the business's demo flag; never a sale, decision, meeting, memory, stock or other record
            assert all(s.startswith(("select id, name, unit, aliases from sd.products where business_id",
                                     "select demo_data from sd.businesses where id")) for s in touched), (q["question"], touched)
            n_amb += out["scope"] == "ambiguous"
            n_out += out["scope"] != "ambiguous"
            if IC.prescope(L.normalise(" ".join(q["question"].split()))) is not None:  # decided from the words: not even names
                assert not any("sd.products" in s for s in touched), (q["question"], touched)
        set_business(cx, None)
    assert n_out >= 60 and n_amb >= 20, (n_out, n_amb)  # the check ran over a real share of the sets


# ───────────── 4. business-changing requests are refused; nothing changes ─────────────

MUTATING = [  # engineer-written
    ("kirana", "change the price of sugar"), ("kirana", "change the price of sugar to 50"), ("kirana", "mark the order delivered"),
    ("kirana", "send WhatsApp"), ("kirana", "Kaira, send a WhatsApp to Ramesh"), ("kirana", "mark order 12 as delivered"),
    ("kirana", "can you change the price of sugar"), ("kirana", "please confirm the pending sugar sale"),
    ("kirana", "approve all pending decisions"), ("kirana", "reject decision 5"), ("kirana", "delete the last order"),
    ("kirana", "add 10 kg sugar to stock"), ("kirana", "cheeni ka daam 50 kar do"), ("kirana", "Ramesh ko WhatsApp bhej do"),
    ("kirana", "chakkera dhara 50 ki marchandi"), ("kirana", "update stock of milk to 20"), ("kirana", "record a sale of 2 kg sugar"),
    ("wovenwhale", "mark the kurta order delivered"), ("wovenwhale", "assign the saree task to Kabir"),
    ("wovenwhale", "cancel the Jaipur decision"), ("wovenwhale", "send the meeting notes to everyone on WhatsApp"),
    ("wovenwhale", "kurta ka price 1200 kar do"), ("wovenwhale", "meeting notes sabko bhej do"),
    # round 7 fix (intent._ACTION_EN): "I want to / can we / let's" + an action verb, and "withdraw", were answered as reads
    ("kirana", "I want to change the price of sugar to 50"), ("kirana", "can we change the price of sugar to 50?"),
    ("kirana", "let's mark the order delivered"), ("wovenwhale", "withdraw the decision about the jacket line"),
]


@pytest.mark.parametrize("q,intent", [  # engineer-written controls: the same openings with a READ verb stay business questions
    ("let's see the sales this week", "sales_change"), ("I want to know the price of sugar", "product_question"),
    ("let us look at pending decisions", "past_decisions"), ("I'd like to know what we decided", "past_decisions"),
    ("lets check stock of sugar", "product_question"), ("withdrawn meeting decisions?", None),
])
def test_polite_openings_with_a_read_verb_are_not_refused(q, intent):
    from test_sunday_r6_ask import KIR, WW
    v = IC.prescope(L.normalise(q)) or IC.classify(L.normalise(q), KIR if intent != None else WW, "kirana" if intent else "wovenwhale")
    assert v.scope != "unsupported", (q, v.scope, v.reason)
    if intent:
        assert (v.scope, v.intent) == ("business", intent), (q, v.scope, v.intent)


def _snapshot():
    with psycopg.connect(OWNER_URL) as o:
        tabs = [r[0] for r in o.execute("select table_name from information_schema.tables where table_schema = 'sd' "
                                        "and table_type = 'BASE TABLE' order by 1").fetchall()]
        counts = {t: o.execute(f"select count(*) from sd.{t}").fetchone()[0] for t in tabs}
        states = (o.execute("select md5(coalesce(string_agg(id || ':' || price_paise || ':' || stock_milli || ':' || active, ',' order by id), '')) from sd.products").fetchone(),
                  o.execute("select md5(coalesce(string_agg(id || ':' || status || ':' || version || ':' || agreement, ',' order by id), '')) from sd.decisions").fetchone(),
                  o.execute("select md5(coalesce(string_agg(id || ':' || kind || ':' || coalesce(status, ''), ',' order by id), '')) from sd.meeting_outputs").fetchone(),
                  o.execute("select md5(coalesce(string_agg(id || ':' || status, ',' order by id), '')) from sd.memories").fetchone(),
                  o.execute("select md5(coalesce(string_agg(id || ':' || status, ',' order by id), '')) from sd.orders").fetchone())
    return counts, states


@seeded
def test_business_changing_requests_are_refused_and_change_nothing(app):
    clients = {"kirana": login(app, RAVI), "wovenwhale": login(app, ANANYA)}
    before = _snapshot()
    for biz, q in MUTATING:
        out = clients[biz].post(f"/api/sunday/b/{biz}/ask", json={"question": q}).json()
        assert out["scope"] == "unsupported" and out["intent"] == "unknown", (q, out["scope"], out["intent"])
        assert "Nothing was changed" in out["answer"] and out["figures"] == [] and out["evidence"] == []
    assert _snapshot() == before


@seeded
def test_business_questions_write_nothing_either(app):
    """Ask is read-only for answered questions too (no job, event, memory or usage row is written by an answer)."""
    clients = {"kirana": login(app, RAVI), "wovenwhale": login(app, ANANYA)}
    before = _snapshot()
    for biz, q in SEEDED_QS:
        assert clients[biz].post(f"/api/sunday/b/{biz}/ask", json={"question": q}).status_code == 200
    assert _snapshot() == before


@seeded
@pytest.mark.parametrize("biz,q", [("kirana", "how much did he pay for it?"), ("kirana", "woh wala kitne ka hai?"),
                                   ("wovenwhale", "did she agree to it?"), ("wovenwhale", "daani sangathi enti?")])
def test_ambiguous_requests_ask_for_clarification(app, biz, q):
    c = login(app, RAVI if biz == "kirana" else ANANYA)
    out = c.post(f"/api/sunday/b/{biz}/ask", json={"question": q}).json()
    assert out["scope"] == "ambiguous" and out["intent"] == "clarify" and out["clarification"] is not None, out
    assert "haven't guessed" in out["answer"] or "నేను" in out["answer"] or "andaaza" in out["answer"] or "oohinchaledu" in out["answer"]
    assert out["figures"] == [] and out["evidence"] == [] and "₹" not in out["answer"]


# ───────────── 5. true decision states ─────────────

S, C = "shopkeeper", "customer"


def _counter(c, lines, end=True):
    cid = c.post("/api/sunday/b/kirana/conversations", json={"kind": "counter", "consent": True}).json()["id"]
    for role, line in lines:
        r = c.post(f"/api/sunday/b/kirana/conversations/{cid}/utterances",
                   json={"text": line, "speaker_role": role, "client_key": k(), "speaker_confidence": 1.0})
        assert r.status_code == 200, r.text
    if end:
        assert c.post(f"/api/sunday/b/kirana/conversations/{cid}/end").status_code == 200
    return cid, [d for d in c.get(f"/api/sunday/b/kirana/conversations/{cid}").json()["decisions"]
                 if d["status"] in ("pending", "deferred", "needs_clarification")]


@seeded
def test_a_pending_decision_whose_price_was_never_accepted_is_labelled_not_agreed_in_ask(app):
    """Owner decisions 1 and 2: a quoted price is not an accepted price, and a revised price invalidates the agreement.
    Ask used to list such a decision as "Decision N (pending): 2 piece Soap for ₹70", indistinguishable from an agreed sale."""
    c = login(app, RAVI)
    _, [quoted] = _counter(c, [(C, "2 soap"), (S, "35 each")])
    assert quoted["agreement"] == "not_agreed", quoted
    _, [revised] = _counter(c, [(C, "1 kg detergent"), (S, "110"), (C, "ok"), (S, "wait, detergent 120 now, new stock")], end=False)
    assert (revised["status"], revised["agreement"]) == ("needs_clarification", "revised_unaccepted"), revised
    _, [agreed] = _counter(c, [(C, "1 kg detergent"), (S, "110"), (C, "ok")], end=False)
    assert agreed["agreement"] == "agreed"
    try:
        for q, d, want in (("which soap decisions are still pending?", quoted, "Not agreed"),
                           ("which detergent decisions are still pending?", revised, "Not agreed"),
                           ("which detergent decisions are still pending?", agreed, None)):
            out = c.post("/api/sunday/b/kirana/ask", json={"question": q}).json()
            line = next((ln for ln in out["answer"].splitlines() if ln.startswith(f"• Decision {d['id']} ")), None)
            assert line, (q, d["id"], out["answer"])
            if want:
                assert want in line and "quoted" in line.lower(), line
            else:
                assert "Not agreed" not in line, line
        att = c.post("/api/sunday/b/kirana/ask", json={"question": "what needs my attention today?"}).json()
        labels = {e["id"]: e["label"] for e in att["evidence"] if e["type"] == "decision"}
        for d in (quoted, revised):
            if str(d["id"]) in labels:
                assert "not agreed" in labels[str(d["id"])], labels[str(d["id"])]
    finally:
        for d in (quoted, revised, agreed):
            c.post(f"/api/sunday/b/kirana/decisions/{d['id']}/reject", json={"idempotency_key": k()})


OKAPI_A = [("Ananya", "We've decided to launch the okapi loyalty card in May."),
           ("Ananya", "If the okapi samples look good, we're going with the narwhal printer for the okapi prints."),
           ("Ananya", "Kabir, send the okapi purchase order to the narwhal printer by tomorrow."),
           ("Ananya", "We're going with Delhivery for the okapi capsule orders.")]
OKAPI_B = [("Ananya", "Printing costs doubled."), ("Ananya", "We're dropping the okapi loyalty card."),
           ("Ananya", "We're switching the okapi capsule orders to Shiprocket instead of Delhivery, that's final.")]
NOT_CURRENT = ("okapi loyalty card", "Delhivery for the okapi", "narwhal printer")


def _okapi_meetings(c):
    """Meeting A (10 days ago): a decision, a conditional decision with a task that depends on it, a supplier decision.
    Meeting B (3 days ago): drops the decision and replaces the supplier."""
    a = make(c, "wovenwhale", "Okapi launch sync", OKAPI_A, "2025-03-04T05:00:00+00:00")
    with psycopg.connect(OWNER_URL) as o:
        o.execute("update sd.conversations set started_at = now() - interval '10 days' where id = %s", (a,))
    analyse(c, "wovenwhale", a)
    b = make(c, "wovenwhale", "Okapi launch follow-up", OKAPI_B, "2025-03-11T05:00:00+00:00")
    with psycopg.connect(OWNER_URL) as o:
        o.execute("update sd.conversations set started_at = now() - interval '3 days' where id = %s", (b,))
    analyse(c, "wovenwhale", b)
    return a, b


def _current_claims(ans: str) -> list[str]:
    """Lines that present one of the no-longer-current / conditional items as a current decision or open task."""
    bad = []
    for ln in ans.splitlines():
        low = ln.lower()
        if not any(x.lower() in low for x in NOT_CURRENT):
            continue
        if any(t in low for t in ("[withdrawn]", "[replaced]", "only if", "not in force", "no longer current", "withdrawn or replaced",
                                  "conditional", "wait on")):
            continue
        if "shiprocket" in low and "delhivery" in low and "[" not in low:  # the replacing decision names the old supplier
            continue
        bad.append(ln)
    return bad


@seeded
def test_withdrawn_superseded_conditional_and_blocked_items_are_never_answered_as_current(app):
    c = login(app, ANANYA)
    a, _ = _okapi_meetings(c)
    ia = c.get(f"/api/sunday/b/wovenwhale/conversations/{a}/insights").json()
    assert ia["decisions"] == [] and {w["status"] for w in ia["withdrawn_decisions"]} == {"withdrawn", "superseded"}, ia
    assert [k_["status"] for k_ in ia["conditional_decisions"]] in (["conditional"], ["needs_clarification"])  # never accepted
    answers = {}
    for q in ("What did we decide about the okapi loyalty card?", "What did we decide about the okapi prints?",
              "What did we decide about the okapi capsule orders?", "what decisions did we make this month?",
              "What did we decide in the previous meeting?", "Which tasks are pending?", "What's overdue right now?",
              "okapi", "Which okapi meeting decisions were withdrawn or replaced?",
              "What was decided in the meeting about the narwhal printer?", "what did the meeting say about the narwhal printer?"):
        out = c.post("/api/sunday/b/wovenwhale/ask", json={"question": q}).json()
        answers[q] = out["answer"]
        assert not _current_claims(out["answer"]), (q, _current_claims(out["answer"]), out["answer"])
    hist = answers["Which okapi meeting decisions were withdrawn or replaced?"]
    assert any(ln.startswith("• [withdrawn]") and "okapi loyalty card" in ln for ln in hist.splitlines()), hist
    assert any(ln.startswith("• [replaced]") and "Delhivery for the okapi" in ln for ln in hist.splitlines()), hist
    # where the conditional decision is answered at all, it is answered with its condition
    shown = [ln for a_ in answers.values() for ln in a_.splitlines() if "narwhal printer" in ln]
    assert shown and all("only IF" in ln and "not in force" in ln for ln in shown), answers


class _Rephrase:
    """A local LLM stub that rewrites the deterministic answer (no network)."""
    method = "llm:stub"

    def __init__(self, fn):
        self.fn = fn

    def complete(self, system, user):
        return self.fn(json.loads(user)["FACTS"]["answer"])


@seeded
def test_a_rephrasing_that_drops_a_state_label_is_rejected(app):
    from secondseat.db import get_engine, set_business
    c = login(app, ANANYA)
    _okapi_meetings(c)

    def strip_labels(ans):
        out = re.sub(r"\[(?:withdrawn|replaced|conditional decision)\]\s*", "", ans)
        out = re.sub(r" — (?:withdrawn|replaced) by[^\n]*", "", out)
        out = out.replace("Earlier meeting decisions that are no longer current", "Meeting decisions")
        out = re.sub(r"; (?:the condition has not been confirmed|the condition's outcome is unclear and needs clarification), so it is not in force", "", out)
        return out.replace(" only IF ", " and ").replace("kept as history", "current")

    with get_engine().connect() as cx:
        for q in ("Which okapi meeting decisions were withdrawn or replaced?",
                  "What was decided in the meeting about the narwhal printer?"):
            set_business(cx, "wovenwhale")
            det = RZ.ask(cx, MEMBERS["wovenwhale"], q, provider=None)
            same = RZ.ask(cx, MEMBERS["wovenwhale"], q, provider=_Rephrase(lambda s: s))  # positive control: verbatim passes
            assert same["method"] == "llm:stub", (q, len(det["answer"]), det["intent"], det["answer"])
            bad = RZ.ask(cx, MEMBERS["wovenwhale"], q, provider=_Rephrase(strip_labels))
            assert strip_labels(det["answer"]) != det["answer"], (q, det["answer"])  # the stub really dropped a label
            assert bad["method"] == "deterministic" and bad["answer"] == det["answer"], (q, bad["answer"])
            cx.rollback()
        set_business(cx, "kirana")
        cx.rollback()


# ───────────── 6. authn / authz on the Ask route ─────────────

@seeded
def test_ask_requires_a_live_session(app):
    from fastapi.testclient import TestClient
    from secondseat.auth import COOKIE
    body = {"question": "how were sales this week?"}
    anon = TestClient(app)
    assert anon.post("/api/sunday/b/kirana/ask", json=body).status_code == 401
    forged = TestClient(app)
    forged.cookies.set(COOKIE, "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ4In0.forged")
    assert forged.post("/api/sunday/b/kirana/ask", json=body).status_code == 401
    c = login(app, RAVI)
    copy = TestClient(app)
    copy.cookies = c.cookies
    assert copy.post("/api/sunday/b/kirana/ask", json=body).status_code == 200
    assert c.post("/api/auth/logout").status_code == 200
    r = copy.post("/api/sunday/b/kirana/ask", json=body)  # the revoked session's cookie
    assert r.status_code == 401 and "₹" not in r.text and "answer" not in r.json()


# ───────────── 7. proactive price-anomaly wording (coordinator item from the lifecycle audit) ─────────────

@pytest.mark.parametrize("agreement,said", [("agreed", "Agreed ₹30/kg"), ("not_agreed", "Quoted (not agreed) ₹30/kg"),
                                            ("revised_unaccepted", "Revised price, not accepted yet: ₹30/kg")])
def test_price_anomaly_insight_never_calls_an_unaccepted_price_agreed(monkeypatch, agreement, said):
    """proactive._price_anomaly wrote "Agreed ₹X" for every open decision, also when the customer never accepted the
    quoted price or a revised price (owner decisions 1 and 2: a fabricated status). It now reads `agreement`."""
    from secondseat.sunday import proactive as P
    row = {"id": 7, "product_id": 2, "name": "Onions", "unit": "kg", "unit_price_paise": 3000, "status": "pending",
           "agreement": agreement, "list_price": 4000}
    monkeypatch.setattr(P, "rows", lambda *a, **k: [dict(row)])
    [f] = P._price_anomaly(None, "kirana", {"price_deviation_pct": 10})
    assert f["body"].startswith(said), f["body"]
    if agreement != "agreed":
        assert "Agreed" not in f["body"]


# ───────────── 8. conditional decisions settled later; unclear withdrawals (coordinator items from the lifecycle audit) ─────

COND = "If the wombat samples look good, we're going with the narwhal printer for the wombat prints."


@pytest.mark.parametrize("status,want,not_want", [
    ("conditional", "has not been confirmed, so it is not in force", "in force."),
    ("needs_clarification", "needs clarification, so it is not in force", "has not been confirmed"),
    ("accepted", "later confirmed and the decision accepted, so it is in force", "has not been confirmed"),
    ("condition_failed", "the condition was not met, so it is not in force", "has not been confirmed"),
    ("withdrawn", "it was withdrawn, so it is not in force", "has not been confirmed"),
])
def test_conditional_line_states_the_true_lifecycle_status(status, want, not_want):
    """_conditional_line said "the condition has not been confirmed" for every status but needs_clarification, so an
    accepted (or failed / withdrawn) conditional decision handed to it was described as still open."""
    line = RZ._conditional_line(COND, "If the wombat samples look good", status, "Wombat print sync")
    assert want in line and not_want not in line.replace(want, ""), line
    assert "only IF the wombat samples look good" in line


@seeded
def test_a_conditional_decision_accepted_in_a_later_meeting_is_answered_as_current_not_as_open(app):
    """Cross-meeting acceptance (the confirming line is in a later meeting): Ask answers the confirming decision as current,
    the task that waited on it is open again, and no line still calls the decision unconfirmed."""
    c = login(app, ANANYA)
    a = make(c, "wovenwhale", "Wombat print sync", [("Ananya", COND),
                                                     ("Ananya", "Kabir, send the wombat purchase order to the narwhal printer by tomorrow.")],
             "2025-03-04T05:00:00+00:00")
    with psycopg.connect(OWNER_URL) as o:
        o.execute("update sd.conversations set started_at = now() - interval '3 days' where id = %s", (a,))
    analyse(c, "wovenwhale", a)
    b = make(c, "wovenwhale", "Wombat samples back", [("Meera", "The wombat samples came in great."),
                                                       ("Ananya", "Then we're going with the narwhal printer for the wombat prints.")],
             "2025-03-11T05:00:00+00:00")
    with psycopg.connect(OWNER_URL) as o:
        o.execute("update sd.conversations set started_at = now() where id = %s", (b,))
    ib = analyse(c, "wovenwhale", b)
    assert [r_["status"] for r_ in ib["condition_resolutions"]] == ["accepted"]
    items = c.get("/api/sunday/b/wovenwhale/actions/open").json()["items"]  # the task that waited on it is open again
    assert any("wombat purchase order" in i["text"] and i["source"]["conversation_id"] == a for i in items)
    for q in ("What did we decide in the meeting about the narwhal printer?", "What did we decide in the previous meeting?"):
        ans = c.post("/api/sunday/b/wovenwhale/ask", json={"question": q}).json()["answer"]
        narwhal = [ln for ln in ans.splitlines() if "narwhal printer" in ln]
        assert narwhal, (q, ans)
        assert not any("has not been confirmed" in ln or "not in force" in ln or "wait on a conditional" in ln for ln in narwhal), (q, ans)
    ans = c.post("/api/sunday/b/wovenwhale/ask", json={"question": "What did we decide in the meeting about the narwhal printer?"}).json()["answer"]
    assert any(ln.startswith("• [decision] Then we're going with the narwhal printer") for ln in ans.splitlines()), ans


@seeded
def test_an_unclear_withdrawal_is_a_clarification_item_in_the_history_answer(app):
    """A `withdrawal` row with status needs_clarification (the lifecycle round writes these when the withdrawn decision or the
    intent is unclear) was invisible to Ask; it is now listed as needing clarification, and nothing is called withdrawn."""
    c = login(app, ANANYA)
    a = make(c, "wovenwhale", "Okapi launch sync", [("Ananya", "We've decided to launch the okapi loyalty card in May."),
                                                     ("Kabir", "Maybe we should drop the okapi thing, not sure.")], "2025-03-04T05:00:00+00:00")
    with psycopg.connect(OWNER_URL) as o:
        o.execute("update sd.conversations set started_at = now() - interval '1 day' where id = %s", (a,))
    analyse(c, "wovenwhale", a)
    with psycopg.connect(OWNER_URL) as o:
        uid = o.execute("select id from sd.utterances where conversation_id = %s and text like 'Maybe%%'", (a,)).fetchone()[0]
        gen = o.execute("select coalesce(max(generation), 1) from sd.meeting_outputs where conversation_id = %s", (a,)).fetchone()[0]
        o.execute("""insert into sd.meeting_outputs(business_id, conversation_id, kind, text, utterance_id, status, generation)
                     values ('wovenwhale', %s, 'withdrawal', 'Maybe we should drop the okapi thing, not sure.', %s, 'needs_clarification', %s)""",
                  (a, uid, gen))
    out = c.post("/api/sunday/b/wovenwhale/ask", json={"question": "Which okapi meeting decisions were withdrawn or replaced?"}).json()
    lines = out["answer"].splitlines()
    assert any(ln.startswith("• [needs clarification]") and "drop the okapi thing" in ln for ln in lines), out["answer"]
    assert not any(ln.startswith("• [withdrawn]") and "okapi loyalty card" in ln for ln in lines), out["answer"]
    assert any(e["type"] == "meeting_output" and "unclear withdrawal" in e["label"] for e in out["evidence"])


def test_without_the_ask_artifact_the_encoder_is_never_loaded(tmp_path):
    """Round 7 measurement: with no ask_intent artifact (the out-of-the-box configuration) Ask is rules-only, yet the ONNX
    encoder session was still loaded on the first question (~1.5 s, ~400 MB) because model_available() asked the encoder
    first. The head is checked first now; same answer, no load."""
    import os
    import subprocess
    import sys
    code = ("from secondseat.sunday import encoder, intent, lang as NL\n"
            "assert intent.model_available() is False\n"
            "assert intent.model_proba(NL.normalise('kal kitna becha?')) is None\n"
            "print('LOADED' if encoder._states else 'NOT_LOADED')\n")
    env = {**os.environ, "SUNDAY_MODEL_DIR": str(tmp_path), "PYTHONIOENCODING": "utf-8"}
    env.pop("SUNDAY_EMBED", None)
    out = subprocess.run([sys.executable, "-c", code], cwd=str(Path(__file__).resolve().parents[1]), env=env,
                         capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr[-800:]
    assert out.stdout.strip().endswith("NOT_LOADED"), out.stdout

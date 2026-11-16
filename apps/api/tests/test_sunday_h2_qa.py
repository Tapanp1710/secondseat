"""Independent QA of the integrated "final engineering hardening" round (H2): regression tests for the defects QA found and
for invariants that cross the workstreams (security x upload routes, negotiation x decisions, meetings x memory/Ask,
reorder x languages). All transcripts are synthetic.

Defects reproduced and fixed here:
* BodySizeLimit answered 413 while the client was still sending; closing a socket with unread data resets it, so most real
  clients saw "connection reset" instead of the 413 (httpx on loopback: 7 of 8). The rest of the body is now drained
  (bounded) before the 413 is sent; a client that sent "Expect: 100-continue" is answered at once.
* uvicorn's access log printed the full query string (?q=<search words>); the safe-logging factory now drops it.
* Bare-imperative owners: a trailing form of address or a weekday ("..., Sir.", "..., Monday.") became the task's owner.
* lang.normalise read common English words as Hindi / Telugu ("well" ~ Telugu "vela" = price, "gate" ~ "ghate" = declined,
  "park", "warm", "shell", "stack", "bench", "tend"), so "Is the ghee selling well?" was answered as a price question.
"""
from __future__ import annotations

import asyncio
import json
import logging
import socket
import threading
import time

import psycopg
import pytest

from secondseat.request_safety import BodySizeLimit, install_safe_logging
from secondseat.sunday import lang as NL
from secondseat.sunday.meeting_extract import analyse_meeting as extract
from secondseat.sunday.negotiation import Utt, analyse

from test_sunday_api import _enough_stock  # noqa: F401  (autouse)
from test_sunday_api import OWNER_URL, RAVI, ANANYA, k, login, open_decisions, pid, revenue, seeded, stock
from test_sunday_kirana_fixtures import CAT, SKU

C, S = "customer", "shopkeeper"


# ───────────── BodySizeLimit: the 413 must reach the client ─────────────

def _asgi_run(mw, scope, chunks):
    """Drive the middleware with a receive() that yields `chunks`; returns (messages sent, chunks read before the response)."""
    sent, state = [], {"read": 0, "read_at_start": None}

    async def receive():
        if state["read"] < len(chunks):
            state["read"] += 1
            return {"type": "http.request", "body": chunks[state["read"] - 1], "more_body": state["read"] < len(chunks)}
        await asyncio.sleep(10)  # a client that sends nothing more
        return {"type": "http.disconnect"}

    async def send(m):
        if m["type"] == "http.response.start":
            state["read_at_start"] = state["read"]
        sent.append(m)

    asyncio.run(mw(scope, receive, send))
    return sent, state["read_at_start"]


async def _echo_app(scope, receive, send):
    body = b""
    while True:
        m = await receive()
        body += m.get("body", b"")
        if not m.get("more_body"):
            break
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": str(len(body)).encode()})


def _scope(path="/api/sunday/b/kirana/ask", headers=()):
    return {"type": "http", "method": "POST", "path": path, "headers": list(headers)}


def test_declared_oversized_body_is_drained_before_the_413():
    mw = BodySizeLimit(_echo_app, default_limit=1000)
    chunks = [b"x" * 600] * 5
    sent, read_at_start = _asgi_run(mw, _scope(headers=[(b"content-length", b"3000")]), chunks)
    assert sent[0]["status"] == 413 and read_at_start == 5  # every chunk read (and discarded) before answering
    assert json.loads(sent[1]["body"])["error"]["code"] == "request_too_large"


def test_chunked_oversized_body_is_drained_before_the_413():
    mw = BodySizeLimit(_echo_app, default_limit=1000)
    sent, read_at_start = _asgi_run(mw, _scope(), [b"x" * 600] * 5)
    assert sent[0]["status"] == 413 and read_at_start == 5


def test_expect_100_continue_is_answered_without_reading_the_body():
    mw = BodySizeLimit(_echo_app, default_limit=1000)
    sent, read_at_start = _asgi_run(mw, _scope(headers=[(b"content-length", b"3000"), (b"expect", b"100-continue")]), [b"x" * 3000])
    assert sent[0]["status"] == 413 and read_at_start == 0


def test_a_routes_own_413_is_also_sent_after_the_body_is_drained():
    async def strict(scope, receive, send):  # like the upload route: reads part of the body, then refuses it
        await receive()
        await send({"type": "http.response.start", "status": 413, "headers": []})
        await send({"type": "http.response.body", "body": b"too_large"})
    mw = BodySizeLimit(strict, default_limit=1000)
    path = "/api/sunday/b/kirana/conversations/x/upload"
    sent, read_at_start = _asgi_run(mw, _scope(path, [(b"content-length", b"2400")]), [b"x" * 600] * 4)
    assert sent[0]["status"] == 413 and read_at_start == 4


def test_a_client_that_stops_sending_cannot_hold_the_413_forever(monkeypatch):
    import secondseat.request_safety as RS
    monkeypatch.setattr(RS, "DRAIN_MAX_SECONDS", 0.3)
    mw = BodySizeLimit(_echo_app, default_limit=1000)
    t0 = time.monotonic()
    sent, _ = _asgi_run(mw, _scope(headers=[(b"content-length", b"50000")]), [b"x" * 100])  # declares 50 kB, sends 100 B
    assert sent[0]["status"] == 413 and time.monotonic() - t0 < 3


def test_normal_bodies_still_reach_the_app_unchanged():
    mw = BodySizeLimit(_echo_app, default_limit=1000)
    sent, _ = _asgi_run(mw, _scope(headers=[(b"content-length", b"900")]), [b"x" * 450] * 2)
    assert sent[0]["status"] == 200 and sent[1]["body"] == b"900"
    sent, _ = _asgi_run(mw, _scope(), [b"y" * 300] * 3)  # chunked, under the cap
    assert sent[0]["status"] == 200 and sent[1]["body"] == b"900"


def test_real_http_clients_receive_the_413_not_a_connection_reset():
    """A real uvicorn server on loopback: every oversized request gets its 413 response (before the fix most were reset)."""
    import httpx
    import uvicorn
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    server = uvicorn.Server(uvicorn.Config(BodySizeLimit(_echo_app, default_limit=64 * 1024), host="127.0.0.1", port=port,
                                           log_level="warning", lifespan="off"))
    th = threading.Thread(target=server.run, daemon=True)
    th.start()
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.05)
        big = b"x" * (1536 * 1024)
        got = []
        for i in range(8):
            with httpx.Client(timeout=30) as c:
                try:
                    if i % 2:
                        r = c.post(f"http://127.0.0.1:{port}/api/x", content=(big[j:j + 65536] for j in range(0, len(big), 65536)))
                    else:
                        r = c.post(f"http://127.0.0.1:{port}/api/x", content=big)
                    got.append(r.status_code)
                except httpx.HTTPError as e:
                    got.append(type(e).__name__)
        assert got == [413] * 8, got
    finally:
        server.should_exit = True
        th.join(timeout=10)


# ───────────── safe logging: access log without query strings ─────────────

def test_access_log_line_drops_the_query_string():
    install_safe_logging()
    records = []

    class H(logging.Handler):
        def emit(self, record):
            records.append(record.getMessage())
    lg = logging.getLogger("uvicorn.access")
    h = H()
    lg.addHandler(h)
    old = lg.level
    lg.setLevel(logging.INFO)
    try:
        lg.info('%s - "%s %s HTTP/%s" %d', "127.0.0.1:5000", "GET", "/api/sunday/b/kirana/memory?q=customer+said+secret", "1.1", 200)
        lg.info('%s - "%s %s HTTP/%s" %d', "127.0.0.1:5000", "GET", "/api/health", "1.1", 200)
    finally:
        lg.removeHandler(h)
        lg.setLevel(old)
    assert records[0] == '127.0.0.1:5000 - "GET /api/sunday/b/kirana/memory?<query> HTTP/1.1" 200'
    assert "secret" not in records[0] and records[1].endswith('"GET /api/health HTTP/1.1" 200')


def test_unrelated_log_records_keep_their_arguments():
    install_safe_logging()
    rec = logging.getLogger("secondseat.test").makeRecord("secondseat.test", logging.INFO, __file__, 1, "%s %s %s %s %s",
                                                          ("a", "b", "/x?q=1", "d", "e"), None)
    assert rec.getMessage() == "a b /x?q=1 d e"


# ───────────── meetings: forms of address and weekdays are not owners ─────────────

def _actions(lines):
    import datetime as dt
    out = extract([{"id": i + 1, "speaker": sp, "text": t} for i, (sp, t) in enumerate(lines)], dt.date(2026, 11, 16))
    return [(a["owner"], a["due"]) for a in out["action_items"]]


@pytest.mark.parametrize("line", ["Send me the report by Friday, Sir.", "Finish the deck by Friday, Boss.",
                                  "Update the size chart by Wednesday, Monday.", "Check the numbers before Friday, Madam.",
                                  "Sir, please send the report by Friday."])
def test_a_trailing_form_of_address_or_weekday_is_never_an_owner(line):
    got = _actions([("Priya", line)])
    assert got and all(owner is None for owner, _ in got), got


def test_a_named_addressee_still_owns_the_imperative():
    assert _actions([("Priya", "Send the samples to the Delhi store by Friday, Kabir.")]) == [("Kabir", "2026-11-20")]
    assert _actions([("Priya", "Kabir, take them off the site by Friday.")]) == [("Kabir", "2026-11-20")]


# ───────────── lang: common English words are never Hindi / Telugu ─────────────

ENGLISH = ["Is the ghee selling well?", "How well did the silk-blend saree sell this week?", "Did the gate sale do well?",
           "Is the warm shawl selling?", "Any orders from the park store?", "Which products tend to sell on Sundays?",
           "How big is the stack of unsold kurtas?", "What did we decide about the bench display?", "Show me the shell sales",
           "How many orders came in today?", "What should I reorder and why?", "How many mangoes did we sell?"]


@pytest.mark.parametrize("q", ENGLISH)
def test_english_questions_are_left_unchanged(q):
    n = NL.normalise(q)
    assert not n.indic and n.text == " ".join(q.lower().split())


def test_hinglish_price_and_sales_words_still_recognised():
    assert "price" in NL.normalise("ghee ka bhav kya hai").text
    assert "price" in NL.normalise("ghee vela entha").text
    assert NL.normalise("kal kitna bika").text.startswith("yesterday")


def test_normalise_stays_fast_on_long_adversarial_input():
    worst = 0.0
    for q in ["kal " * 1250, "aaj kal " * 600, "क" * 5000, "కా" * 2500, "kitna kitna " * 400, "a a " * 1250]:
        t0 = time.perf_counter()
        NL.normalise(q[:5000])
        worst = max(worst, time.perf_counter() - t0)
    assert worst < 2.0, worst


# ───────────── negotiation: distributive quantities never misfire on ordinary sentences ─────────────

def _run(*pairs, ended=False):
    return analyse([Utt(i + 1, r, t) for i, (r, t) in enumerate(pairs)], CAT, ended=ended)


@pytest.mark.parametrize("pairs", [
    [(C, "ek ek karke batao, aloo aur pyaaz kitne ka hai")],
    [(C, "do do baar bola, aloo 2 kilo do")],
    [(C, "aloo aur pyaaz"), (S, "5 minute ruko")],
])
def test_repeated_numbers_without_a_unit_are_not_distributive(pairs):
    a = _run(*pairs, ended=True)
    assert not any("each" in " ".join(t.uncertainty) for t in a.transactions)
    assert not any(t.qty_milli and t.product_id == SKU["VEG-ONI"] for t in a.transactions)


@seeded
def test_revision_after_the_sale_was_confirmed_changes_nothing_recorded(app):
    """A confirmed sale is final: a later "tomato 40 now" opens no second decision and the order and stock stay as recorded."""
    c = login(app, RAVI)
    tom = pid(c, "Tomatoes")
    base = "/api/sunday/b/kirana/conversations"
    cid = c.post(base, json={"kind": "counter", "consent": True}).json()["id"]

    def say(role, t):
        r = c.post(f"{base}/{cid}/utterances", json={"text": t, "speaker_role": role, "client_key": k(), "speaker_confidence": 1.0})
        assert r.status_code == 200, r.text
    for role, line in [(C, "1 kg tomato"), (S, "35"), (C, "ok")]:
        say(role, line)
    [d] = open_decisions(c, cid)
    out = c.post(f"/api/sunday/b/kirana/decisions/{d['id']}/confirm", json={"idempotency_key": k(), "expected_version": d["version"]})
    assert out.status_code == 200, out.text
    s1, r1 = stock(tom["id"]), revenue()
    for role, line in [(S, "wait, tomato 40 now"), (C, "ok fine")]:
        say(role, line)
    assert open_decisions(c, cid) == []
    assert stock(tom["id"]) == s1 and revenue() == r1
    with psycopg.connect(OWNER_URL) as o:
        n = o.execute("select count(*) from sd.decisions where conversation_id = %s", (cid,)).fetchone()[0]
        st = o.execute("select state from sd.counter_transactions where conversation_id = %s", (cid,)).fetchall()
    assert n == 1 and [x[0] for x in st] == ["COMPLETED"]


# ───────────── meetings: migration 0031 tenant isolation, kinds kept out of memory and Ask ─────────────

def test_ref_utterance_of_another_business_is_refused_by_the_database():
    """Migration 0031: ref_utterance_id has a composite (business_id, id) foreign key, and the kind check admits only the
    listed kinds. Rows are created and rolled back inside one transaction."""
    with psycopg.connect(OWNER_URL) as o:
        user = o.execute("select id from ss.app_users limit 1").fetchone()[0]
        conv = {}
        for b in ("kirana", "wovenwhale"):
            conv[b] = o.execute("""insert into sd.conversations(business_id, kind, consent, started_by) values (%s, 'meeting', true, %s)
                                   returning id""", (b, user)).fetchone()[0]
        utt = o.execute("""insert into sd.utterances(conversation_id, business_id, speaker_role, text, transcript_origin, idempotency_key)
                           values (%s, 'kirana', 'participant', 'synthetic', 'typed', %s) returning id""", (conv["kirana"], k())).fetchone()[0]
        o.execute("savepoint s")
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            o.execute("""insert into sd.meeting_outputs(business_id, conversation_id, kind, text, ref_utterance_id)
                         values ('wovenwhale', %s, 'withdrawn_decision', 'x', %s)""", (conv["wovenwhale"], utt))
        o.execute("rollback to savepoint s")
        with pytest.raises(psycopg.errors.CheckViolation):
            o.execute("""insert into sd.meeting_outputs(business_id, conversation_id, kind, text)
                         values ('kirana', %s, 'proposal_draft', 'x')""", (conv["kirana"],))
        o.execute("rollback to savepoint s")
        o.execute("""insert into sd.meeting_outputs(business_id, conversation_id, kind, text, ref_utterance_id)
                     values ('kirana', %s, 'proposal', 'x', %s)""", (conv["kirana"], utt))  # same business: accepted
        o.rollback()


@seeded
def test_proposals_and_withdrawn_decisions_stay_out_of_memory_ask_and_actions(app):
    c = login(app, ANANYA)
    base = "/api/sunday/b/wovenwhale/conversations"
    cid = c.post(base, json={"kind": "meeting", "consent": True, "title": "QA pricing sync"}).json()["id"]
    lines = [("Priya", "Maybe we could move the zebrafinch launch to March."),
             ("Kabir", "Sounds good."),
             ("Priya", "We decided to ship the quokka capsule through Delhivery."),
             ("Kabir", "Forget that, we're switching to Bluedart for the quokka capsule."),
             ("Priya", "Kabir, send the Bluedart contract by Friday.")]
    for sp, t in lines:
        r = c.post(f"{base}/{cid}/utterances", json={"text": t, "speaker_role": "participant", "speaker_label": sp,
                                                    "client_key": k(), "speaker_confidence": 1.0})
        assert r.status_code == 200, r.text
    r = c.post(f"{base}/{cid}/analyse")
    if r.status_code == 404:
        r = c.post(f"{base}/{cid}/end")
    assert r.status_code == 200, r.text
    ins = c.get(f"{base}/{cid}/insights").json()
    assert [p["text"] for p in ins["proposals"]] == ["Maybe we could move the zebrafinch launch to March."]
    assert [w["text"] for w in ins["withdrawn_decisions"]] == ["We decided to ship the quokka capsule through Delhivery."]
    assert ins["withdrawn_decisions"][0]["withdrawn_by_utterance_id"] is not None
    assert all("zebrafinch" not in d["text"] and "Delhivery" not in d["text"] for d in ins["decisions"])
    acts = c.get("/api/sunday/b/wovenwhale/actions/open").json()["items"]
    assert not any("zebrafinch" in a["text"] or "Delhivery" in a["text"] for a in acts)
    for q in ("What did we decide about zebrafinch?", "What did we decide about the quokka capsule?"):
        ans = c.post("/api/sunday/b/wovenwhale/ask", json={"question": q}).json()
        decided = [ln for ln in ans["answer"].splitlines() if "zebrafinch" in ln.lower() or "delhivery" in ln.lower()]
        assert not any(ln.lstrip("• ").lower().startswith(("decision", "decided")) for ln in decided), ans["answer"]
    from secondseat.db import get_engine
    from secondseat.sunday import memory_engine as _ME
    from conftest import scoped
    with get_engine().connect() as conn:  # what the memory.extract_meeting job runs
        scoped(_ME).extract_from_meeting(conn, "wovenwhale", cid)
        conn.commit()
    with psycopg.connect(OWNER_URL) as o:
        n_dec = o.execute("""select count(*) from sd.memories where business_id = 'wovenwhale' and content ilike '%%bluedart%%'""").fetchone()[0]
        mem = o.execute("""select count(*) from sd.memories where business_id = 'wovenwhale'
                           and (content ilike '%%zebrafinch%%' or content ilike '%%delhivery%%')""").fetchone()[0]
    assert mem == 0 and n_dec >= 1  # the replacement decision is remembered, the withdrawn one and the proposal are not


# ───────────── reorder: the three surfaces still agree after a confirmed sale and a restock ─────────────

def _three_surfaces_agree(app, biz, user):
    from test_sunday_h2_reorder import ask_qty, expected_qty, flagged, insights_qty, proactive_qty, rate_of, sold_14_ist
    c = login(app, user)
    data = sold_14_ist(biz)  # rate = sold ÷ the product's days of history in the 14-day window (owner decision 3)
    want = {pid: expected_qty(t[2], t[3], rate_of(t), t[1]) for pid, t in data.items() if flagged(t[2], t[3], rate_of(t))}
    _ins, by_ins = insights_qty(c, biz)
    _ask, by_ask = ask_qty(c, biz)
    by_pro = proactive_qty(biz, set(want))
    for pid, exp in want.items():
        name = data[pid][0]
        assert by_ins.get(pid) == exp, ("insights", name, by_ins.get(pid), exp)
        assert by_pro.get(pid, exp) == exp or exp == 0, ("proactive", name, by_pro.get(pid), exp)
        if name in by_ask:
            assert by_ask[name] == exp, ("ask", name, by_ask[name], exp)
    return want, data


@seeded
def test_reorder_surfaces_agree_after_a_confirmed_sale_and_a_restock(app):
    c = login(app, RAVI)
    ghee = pid(c, "Ghee")
    base = "/api/sunday/b/kirana/conversations"
    with psycopg.connect(OWNER_URL) as o:
        s0, low0 = o.execute("select stock_milli, low_stock_milli from sd.products where id = %s", (ghee["id"],)).fetchone()
        o.execute("update sd.products set stock_milli = %s where id = %s", (low0 + 500, ghee["id"]))  # near its level
        o.commit()
    try:
        before, _ = _three_surfaces_agree(app, "kirana", RAVI)
        cid = c.post(base, json={"kind": "counter", "consent": True}).json()["id"]
        for role, line in [(C, "1 litre ghee"), (S, "620"), (C, "ok")]:
            r = c.post(f"{base}/{cid}/utterances", json={"text": line, "speaker_role": role, "client_key": k(), "speaker_confidence": 1.0})
            assert r.status_code == 200, r.text
        [d] = open_decisions(c, cid)
        assert c.post(f"/api/sunday/b/kirana/decisions/{d['id']}/confirm",
                      json={"idempotency_key": k(), "expected_version": d["version"]}).status_code == 200
        after_sale, data = _three_surfaces_agree(app, "kirana", RAVI)
        assert ghee["id"] in after_sale and data[ghee["id"]][2] == low0 - 500  # the sale moved stock below the level
        with psycopg.connect(OWNER_URL) as o:  # a delivery arrives
            o.execute("update sd.products set stock_milli = stock_milli + %s where id = %s", (10 * low0, ghee["id"]))
            o.commit()
        after_restock, _ = _three_surfaces_agree(app, "kirana", RAVI)
        assert after_restock.get(ghee["id"]) != after_sale[ghee["id"]]
    finally:
        with psycopg.connect(OWNER_URL) as o:
            o.execute("update sd.products set stock_milli = %s where id = %s", (s0, ghee["id"]))
            o.commit()


@seeded
def test_reorder_surfaces_agree_for_wovenwhale_after_a_stock_change(app):
    with psycopg.connect(OWNER_URL) as o:
        pid_, s0, low = o.execute("""select id, stock_milli, low_stock_milli from sd.products where business_id = 'wovenwhale' and active
                                     and low_stock_milli > 0 order by id limit 1""").fetchone()
        o.execute("update sd.products set stock_milli = %s where id = %s", (low, pid_))
        o.commit()
    try:
        want, _ = _three_surfaces_agree(app, "wovenwhale", ANANYA)
        assert pid_ in want
    finally:
        with psycopg.connect(OWNER_URL) as o:
            o.execute("update sd.products set stock_milli = %s where id = %s", (s0, pid_))
            o.commit()

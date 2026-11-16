"""Integration fixes found while merging the H2 workstreams.

A stored job error (sd.jobs.last_error, action errors) must not carry a database error's own message: Postgres quotes the
offending value ("invalid input syntax for type integer: "<transcript>""), and the engine's hide_parameters cannot hide
that. jobs.sanitise keeps only the exception type and SQLSTATE for database errors."""
import os

import psycopg
import pytest
from sqlalchemy import create_engine, text

from secondseat.sunday.jobs import sanitise

TRANSCRIPT = "do kilo pyaaz assi rupaye customer Meera phone 98480 22334"


def _url() -> str:
    return os.environ["DATABASE_URL"]


def _reachable() -> bool:
    try:
        with psycopg.connect(_url(), connect_timeout=3):
            return True
    except Exception:
        return False


needs_db = pytest.mark.skipif(not _reachable(), reason="database not reachable")


@needs_db
def test_driver_error_quoting_a_transcript_is_stored_as_type_and_sqlstate_only():
    with psycopg.connect(_url()) as c, pytest.raises(psycopg.Error) as e:
        c.execute("select %s::integer", (TRANSCRIPT,))
    assert "pyaaz" in str(e.value)  # Postgres itself quotes the value
    out = sanitise(e.value)
    assert "pyaaz" not in out and "98480" not in out and "Meera" not in out
    assert "InvalidTextRepresentation" in out and "22P02" in out


@needs_db
def test_sqlalchemy_error_with_parameters_is_stored_without_message_or_parameters():
    eng = create_engine(_url().replace("postgresql://", "postgresql+psycopg://", 1))  # parameters NOT hidden
    try:
        with eng.connect() as c, pytest.raises(Exception) as e:
            c.execute(text("select cast(:t as integer)"), {"t": TRANSCRIPT})
    finally:
        eng.dispose()
    assert "pyaaz" in str(e.value)
    out = sanitise(e.value)
    assert "pyaaz" not in out and "[parameters" not in out and "[SQL" not in out
    assert "DataError" in out and "22P02" in out


def test_non_database_errors_keep_their_redacted_first_line():
    out = sanitise(RuntimeError("report builder failed: password=hunter2 for day 2026-11-15"))
    assert out.startswith("RuntimeError: report builder failed") and "hunter2" not in out


# ───────────── five meeting kinds stored and shown apart (migration 0031) ─────────────

from test_sunday_api import ANANYA, login, seeded  # noqa: E402
from test_sunday_meetings_intel import CREATED, analyse, make  # noqa: E402,F401
from test_sunday_meetings_intel import _cleanup  # noqa: E402,F401  autouse: removes the meetings it creates

FIVE = [("Ananya", "Maybe we could try a festive discount on the cotton kurtas."),
        ("Rohit", "We decided to move the silk sarees to the front shelf."),
        ("Meera", "Forget that, we are switching to the window display for the silk sarees."),
        ("Ananya", "Let's launch the linen dupattas next month."),
        ("Priya", "I agree, let's do it."),
        ("Rohit", "Can we get the indigo samples before Diwali?")]


@seeded
def test_proposals_and_withdrawn_decisions_are_stored_shown_apart_and_never_become_decisions_or_facts(app):
    c = login(app, ANANYA)
    from datetime import datetime, timezone
    cid = make(c, "wovenwhale", "Five kinds", FIVE, datetime.now(timezone.utc).isoformat())  # the latest meeting
    out = analyse(c, "wovenwhale", cid)
    utt = {u["text"]: u["id"] for u in c.get(f"/api/sunday/b/wovenwhale/conversations/{cid}").json()["utterances"]}
    ins = c.get(f"/api/sunday/b/wovenwhale/conversations/{cid}/insights").json()
    assert ins == out
    dec = {d["text"]: d for d in ins["decisions"]}
    assert set(dec) == {FIVE[2][1], FIVE[3][1]}
    assert dec[FIVE[3][1]]["ratified_by_utterance_id"] == utt[FIVE[4][1]]       # agreed by Priya: her line is the evidence
    assert dec[FIVE[2][1]]["ratified_by_utterance_id"] is None
    assert [p["text"] for p in ins["proposals"]] == [FIVE[0][1]] and ins["proposals"][0]["utterance_id"] == utt[FIVE[0][1]]
    assert [(w["text"], w["utterance_id"], w["withdrawn_by_utterance_id"]) for w in ins["withdrawn_decisions"]] == \
        [(FIVE[1][1], utt[FIVE[1][1]], utt[FIVE[2][1]])]
    assert [q["text"] for q in ins["open_questions"]] == [FIVE[5][1]]
    # no statement appears under two kinds
    kinds = [d["utterance_id"] for d in ins["decisions"]] + [p["utterance_id"] for p in ins["proposals"]] + \
        [w["utterance_id"] for w in ins["withdrawn_decisions"]] + [q["utterance_id"] for q in ins["open_questions"]] + \
        [a["utterance_id"] for a in ins["action_items"]]
    assert len(kinds) == len(set(kinds))

    # memory and history search: the proposal and the withdrawn decision are never remembered or found as decisions
    assert c.post("/api/sunday/b/wovenwhale/memories/extract").status_code == 200
    mem = c.get("/api/sunday/b/wovenwhale/memories", params={"q": "kurtas"}).json()["items"]
    assert not any("festive discount" in m["content"] for m in mem), mem
    mem = c.get("/api/sunday/b/wovenwhale/memories", params={"q": "front shelf"}).json()["items"]
    assert not any("front shelf" in m["content"] and m["status"] != "outdated" for m in mem), mem
    hits = c.get("/api/sunday/b/wovenwhale/memory", params={"q": "front shelf"}).json()
    assert not any(h.get("kind") in ("proposal", "withdrawn_decision") for h in hits.get("items", hits if isinstance(hits, list) else [])), hits

    # the assistant's "what did we decide" answer cites only real decisions
    r = c.post("/api/sunday/b/wovenwhale/ask", json={"question": "What did we decide in the previous meeting?"}).json()
    assert "window display" in r["answer"] and "front shelf" not in r["answer"] and "festive discount" not in r["answer"], r["answer"]

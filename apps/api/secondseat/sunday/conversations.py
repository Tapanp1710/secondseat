"""Conversations: counter (Kirana) and meeting (WovenWhale). Utterances are append-only and idempotent per client key.

Counter pipeline, on every new utterance: the whole conversation is re-analysed by the deterministic negotiation
extractor (negotiation.analyse), negotiation rows are upserted by the extractor's stable key, and every negotiation that
needs a human decision (agreed, or unclear at the end) gets an open decision in the queue. Nothing here changes stock or
revenue: only decisions.confirm does, on an explicit human action. Spoken commands ("not now") come only from the
shopkeeper role with confident speaker identification; a weak match never acts.
"""
from __future__ import annotations

import json
from datetime import date

from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError

from ..db import one, rows, scalar
from ..errors import ApiError
from . import decisions as D
from .core import Member

COMMAND_MIN_CONFIDENCE = 0.6
MAX_COUNTER_UTTERANCES = 200    # a counter conversation is a few exchanges; longer ones must be split (bounded analysis)
ANALYSE_CHARS = 300             # each statement is analysed on at most this many characters (security review: CPU bound)
MAX_PRICE_PAISE = 10_000_000    # ₹1,00,000 per unit: anything above is not a counter price and is ignored as implausible
MAX_QTY_MILLI = 1_000_000       # 1,000 units


def create(conn: Connection, m: Member, kind: str, title: str | None, consent: bool, source: str = "typed") -> dict:
    if not consent:
        raise ApiError(422, "consent_required", "Confirm that everyone who will be heard has been told Sunday is listening.")
    if kind == "counter" and m.kind != "kirana":
        raise ApiError(422, "invalid_request", "Counter conversations are for a shop.")
    cid = conn.execute(text("""insert into sd.conversations(business_id, kind, title, consent, source, started_by)
                               values (:b, :k, :t, true, :s, cast(:u as uuid)) returning id"""),
                       {"b": m.business_id, "k": kind, "t": (title or ("Counter" if kind == "counter" else "Meeting"))[:200], "s": source,
                        "u": m.user_id}).scalar()
    conn.commit()
    return get(conn, m, str(cid))


def _conv(conn: Connection, m: Member, cid: str, lock: bool = False) -> dict:
    try:
        c = one(conn, "select * from sd.conversations where business_id = :b and id = cast(:c as uuid)" + (" for update" if lock else ""),
                b=m.business_id, c=cid)
    except Exception:
        conn.rollback()
        c = None
    if not c:
        raise ApiError(404, "not_found", "Conversation not found.")
    return c


def _shape_conv(c: dict) -> dict:
    return {"id": str(c["id"]), "kind": c["kind"], "title": c["title"], "status": c["status"], "state": c["state"], "source": c["source"],
            "started_at": c["started_at"], "ended_at": c["ended_at"]}


def listing(conn: Connection, m: Member, kind: str | None) -> list[dict]:
    rs = rows(conn, """select c.*, (select count(*) from sd.utterances u where u.conversation_id = c.id)::int n_utterances
                       from sd.conversations c where c.business_id = :b and (cast(:k as text) is null or c.kind = :k)
                       order by c.started_at desc limit 100""", b=m.business_id, k=kind)
    return [{**_shape_conv(c), "utterances": c["n_utterances"]} for c in rs]


def _utterances(conn, cid) -> list[dict]:
    return [{**u, "speaker_confidence": float(u["speaker_confidence"]),
             "stt_confidence": float(u["stt_confidence"]) if u["stt_confidence"] is not None else None}
            for u in rows(conn, """select id, speaker_role, speaker_label, speaker_confidence, text, start_ms, end_ms, transcript_origin,
                                          stt_confidence, created_at from sd.utterances where conversation_id = cast(:c as uuid) order by id""", c=cid)]


def _txns(conn, cid) -> list[dict]:
    return [{**t, "confidence": float(t["confidence"])}
            for t in rows(conn, """select t.id, t.key, t.state, t.product_id, p.name product_name, p.unit, t.qty_milli, t.agreed_price_paise,
                                          t.agreed_total_paise, t.offers, t.confidence, t.uncertainty, t.evidence, t.updated_at
                                   from sd.counter_transactions t join sd.products p on p.business_id = t.business_id and p.id = t.product_id
                                   where t.conversation_id = cast(:c as uuid) order by t.id""", c=cid)]


def get(conn: Connection, m: Member, cid: str) -> dict:
    c = _conv(conn, m, cid)
    ds = [D.get(conn, m, r["id"]) for r in rows(conn, "select id from sd.decisions where business_id = :b and conversation_id = cast(:c as uuid) order by id",
                                                 b=m.business_id, c=cid)]
    return {**_shape_conv(c), "utterances": _utterances(conn, cid), "transactions": _txns(conn, cid), "decisions": ds}


def end(conn: Connection, m: Member, cid: str) -> dict:
    c = _conv(conn, m, cid, lock=True)
    if c["status"] == "active":
        conn.execute(text("update sd.conversations set status = 'ended', ended_at = now(), state = 'CONVERSATION_ENDED' where id = :c"),
                     {"c": c["id"]})
        if c["kind"] == "counter":
            _reanalyse(conn, m, c, ended=True)
        conn.commit()
    try:
        from .live import stop_for_conversation  # live capture never outlives its conversation
        stop_for_conversation(cid)
    except ImportError:
        pass
    return get(conn, m, cid)


def add_utterance(conn: Connection, m: Member, cid: str, text_: str, speaker_role: str, client_key: str, origin: str = "typed",
                  speaker_confidence: float = 1.0, speaker_label: str | None = None, start_ms: int | None = None, end_ms: int | None = None,
                  stt_confidence: float | None = None) -> dict:
    c = _conv(conn, m, cid, lock=True)  # serialises analysis per conversation
    if c["status"] != "active":
        conn.rollback()
        raise ApiError(409, "not_active", "This conversation has ended.")
    t = (text_ or "").strip()
    if not t:
        conn.rollback()
        raise ApiError(422, "invalid_request", "Empty statement.")
    if c["kind"] == "counter" and scalar(conn, "select count(*) from sd.utterances where conversation_id = :c", c=c["id"]) >= MAX_COUNTER_UTTERANCES:
        conn.rollback()
        raise ApiError(409, "conversation_full", "This counter conversation is long; end it and start a new one for the next customer.")
    try:
        uid = conn.execute(text("""insert into sd.utterances(conversation_id, business_id, speaker_role, speaker_label, speaker_confidence, text,
                                   start_ms, end_ms, transcript_origin, stt_confidence, idempotency_key)
                                   values (:c, :b, :r, :l, :sc, :t, :s0, :s1, :o, :stc, :k)
                                   on conflict (conversation_id, idempotency_key) do nothing returning id"""),
                           {"c": c["id"], "b": m.business_id, "r": speaker_role, "l": (speaker_label or speaker_role.title())[:120],
                            "sc": round(max(0.0, min(1.0, speaker_confidence)), 2), "t": t[:4000], "s0": start_ms, "s1": end_ms, "o": origin,
                            "stc": stt_confidence, "k": client_key[:120]}).scalar()
        duplicate = uid is None
        if duplicate:
            uid = scalar(conn, "select id from sd.utterances where conversation_id = :c and idempotency_key = :k", c=c["id"], k=client_key[:120])
        analysis = {"conversation_state": c["state"], "commands": []}
        if not duplicate and c["kind"] == "counter":
            analysis = _reanalyse(conn, m, c, ended=False, latest_uid=uid)
        conn.commit()
    except IntegrityError:
        conn.rollback()
        raise
    except Exception:
        conn.rollback()
        raise
    full = get(conn, m, cid)
    utt = next(u for u in full["utterances"] if u["id"] == uid)
    return {"utterance": utt, "duplicate": duplicate, "transactions": full["transactions"], "decisions": full["decisions"],
            "conversation_state": full["state"], "commands": analysis.get("commands", [])}


def _catalogue(conn, m: Member):
    from .negotiation import CatalogueItem
    return [CatalogueItem(product_id=p["id"], name=p["name"], aliases=list(p["aliases"] or []), unit=p["unit"], price_paise=p["price_paise"])
            for p in rows(conn, "select id, name, aliases, unit, price_paise from sd.products where business_id = :b and active order by id",
                          b=m.business_id)]


def _reanalyse(conn: Connection, m: Member, c: dict, ended: bool, latest_uid: int | None = None) -> dict:
    from .negotiation import Utt, analyse
    us = rows(conn, "select id, speaker_role, text, speaker_confidence from sd.utterances where conversation_id = :c order by id", c=c["id"])
    a = analyse([Utt(id=u["id"], speaker_role=u["speaker_role"], text=u["text"][:ANALYSE_CHARS], speaker_confidence=float(u["speaker_confidence"]))
                 for u in us],
                _catalogue(conn, m), ended=ended)
    by_id = {u["id"]: u for u in us}
    state = a.conversation_state if not ended else "CONVERSATION_ENDED"
    conn.execute(text("update sd.conversations set state = :s where id = :c"), {"s": state, "c": c["id"]})
    for t in a.transactions:
        _plausible(t)
        offers = [{"by": o.by, "price_paise": o.price_paise, "basis": o.basis, "utterance_id": o.utterance_id} for o in t.offers]
        row = one(conn, "select id, state from sd.counter_transactions where conversation_id = :c and key = :k for update", c=c["id"], k=t.key)
        tid, cur_state = (row["id"], row["state"]) if row else (None, None)
        new_state = cur_state if cur_state in ("COMPLETED", "REJECTED") else t.state  # human outcomes are never overwritten
        vals = {"s": new_state, "q": t.qty_milli, "ap": t.agreed_price_paise, "at": t.agreed_total_paise, "o": json.dumps(offers),
                "cf": round(t.confidence, 2), "u": list(t.uncertainty), "e": list(t.evidence), "p": t.product_id}
        if tid:
            conn.execute(text("""update sd.counter_transactions set state = case when state in ('COMPLETED', 'REJECTED') then state else :s end,
                                 qty_milli = :q, agreed_price_paise = :ap, agreed_total_paise = :at,
                                 offers = cast(:o as jsonb), confidence = :cf, uncertainty = :u, evidence = :e, product_id = :p, updated_at = now()
                                 where id = :t"""), {**vals, "t": tid})
        else:
            tid = conn.execute(text("""insert into sd.counter_transactions(business_id, conversation_id, key, product_id, state, qty_milli,
                                       agreed_price_paise, agreed_total_paise, offers, confidence, uncertainty, evidence)
                                       values (:b, :c, :k, :p, :s, :q, :ap, :at, cast(:o as jsonb), :cf, :u, :e) returning id"""),
                               {**vals, "b": m.business_id, "c": c["id"], "k": t.key}).scalar()
        if t.needs_decision and new_state not in ("COMPLETED", "REJECTED", "CANCELLED"):
            _propose(conn, m, c, tid, t, by_id)
    for cmd in a.commands:  # spoken commands: only from a confidently identified shopkeeper, never an execution
        u = by_id.get(cmd.get("utterance_id"))
        if cmd.get("type") == "defer" and u and u["speaker_role"] == "shopkeeper" and float(u["speaker_confidence"]) >= COMMAND_MIN_CONFIDENCE \
                and cmd.get("utterance_id") == latest_uid:
            for d in rows(conn, """select id from sd.decisions where conversation_id = :c and status in ('pending', 'needs_clarification')
                                   order by id for update""", c=c["id"]):
                n = conn.execute(text("""update sd.decisions set status = 'deferred' where id = :d
                                         and status in ('pending', 'needs_clarification')"""), {"d": d["id"]}).rowcount
                if n:  # a decision confirmed or rejected meanwhile is left alone
                    D._event(conn, m.business_id, d["id"], "deferred", m.user_id, None, {"by_voice": True, "utterance_id": u["id"]})
    return {"conversation_state": state, "commands": a.commands}


def _plausible(t) -> None:
    """Values outside counter ranges (a mis-heard '999999999999 rupees', '5000 kg') are dropped with a stated uncertainty,
    so they can never overflow a column or become a proposal."""
    bad = [o for o in t.offers if not 0 < o.price_paise <= MAX_PRICE_PAISE * max(1, (t.qty_milli or 1000) // 1000)]
    if bad:
        t.offers = [o for o in t.offers if o not in bad]
        t.uncertainty = list(t.uncertainty) + ["an implausible price was heard and ignored"]
    if t.agreed_price_paise is not None and not 0 < t.agreed_price_paise <= MAX_PRICE_PAISE:
        t.agreed_price_paise, t.agreed_total_paise = None, None
        t.state = "NEGOTIATING" if t.state == "AGREED" else t.state
        t.uncertainty = list(t.uncertainty) + ["the agreed price is implausible and was ignored"]
    if t.qty_milli is not None and not 0 < t.qty_milli <= MAX_QTY_MILLI:
        t.qty_milli, t.agreed_total_paise = None, None
        t.uncertainty = list(t.uncertainty) + ["an implausible quantity was heard and ignored"]
    if t.agreed_total_paise is not None and not 0 < t.agreed_total_paise <= MAX_PRICE_PAISE * 1000:
        t.agreed_total_paise = None


def _propose(conn, m: Member, c: dict, tid: int, t, by_id: dict) -> None:
    p = one(conn, "select id, name, unit, price_paise from sd.products where business_id = :b and id = :p", b=m.business_id, p=t.product_id)
    uncertainty = list(t.uncertainty)
    qty = t.qty_milli
    if not qty or qty <= 0:
        qty = 1000
        if not any("quantity" in x for x in uncertainty):
            uncertainty.append("quantity not stated, assumed 1 unit")
    price = t.agreed_price_paise
    total = t.agreed_total_paise if t.agreed_price_paise and t.qty_milli == qty else None  # the agreed amount, unrounded
    if not price:  # no agreed price: propose the last offer on the table, else the list price, and say so
        last = t.offers[-1] if t.offers else None
        if last:
            price = last.price_paise if last.basis == "per_unit" else max(1, (last.price_paise * 1000 + qty // 2) // qty)
            total = last.price_paise if last.basis == "total" else None
            uncertainty.append(f"final price was not agreed; proposed the last offer (₹{price / 100:g}/{p['unit']})")
        else:
            price = p["price_paise"]
            uncertainty.append(f"no price was discussed; proposed the list price (₹{price / 100:g}/{p['unit']})")
    evidence = [{"utterance_id": i, "speaker_role": by_id[i]["speaker_role"], "text": by_id[i]["text"][:300]} for i in t.evidence if i in by_id]
    D.propose(conn, m.business_id, str(c["id"]), tid, p, int(qty), int(price), round(float(t.confidence), 2), uncertainty, evidence,
              total_paise=int(total) if total else None)


# ───────────── meetings (WovenWhale) ─────────────

def analyse_meeting(conn: Connection, m: Member, cid: str) -> dict:
    from .meeting_extract import analyse_meeting as extract
    c = _conv(conn, m, cid, lock=True)
    if c["kind"] != "meeting":
        raise ApiError(422, "invalid_request", "Only meetings can be analysed.")
    us = _utterances(conn, cid)
    out = extract([{"id": u["id"], "speaker": u["speaker_label"] or u["speaker_role"], "text": u["text"]} for u in us], date.today())
    gen = (scalar(conn, "select max(generation) from sd.meeting_outputs where conversation_id = :c", c=c["id"]) or 0) + 1
    conn.execute(text("delete from sd.meeting_outputs where conversation_id = :c"), {"c": c["id"]})
    def ins(kind, text_, speaker=None, owner=None, due=None, uid=None):
        conn.execute(text("""insert into sd.meeting_outputs(business_id, conversation_id, kind, text, speaker, owner, due_on, utterance_id, generation)
                             values (:b, :c, :k, :t, :s, :o, :d, :u, :g)"""),
                     {"b": m.business_id, "c": c["id"], "k": kind, "t": text_[:2000], "s": speaker, "o": owner, "d": due, "u": uid, "g": gen})
    for s in out.get("summary", []):
        ins("summary", s)
    for d in out.get("decisions", []):
        ins("decision", d["text"], d.get("speaker"), uid=d.get("utterance_id"))
    for a in out.get("action_items", []):
        ins("action_item", a["text"], owner=a.get("owner"), due=a.get("due"), uid=a.get("utterance_id"))
    for q in out.get("open_questions", []):
        ins("open_question", q["text"], q.get("speaker"), uid=q.get("utterance_id"))
    for tp in out.get("topics", []):
        ins("topic", tp)
    conn.commit()
    return insights(conn, m, cid)


def insights(conn: Connection, m: Member, cid: str) -> dict:
    _conv(conn, m, cid)
    rs = rows(conn, """select kind, text, speaker, owner, due_on, utterance_id, generation from sd.meeting_outputs
                       where business_id = :b and conversation_id = cast(:c as uuid) order by id""", b=m.business_id, c=cid)
    pick = lambda k: [r for r in rs if r["kind"] == k]
    return {"summary": [r["text"] for r in pick("summary")],
            "decisions": [{"text": r["text"], "speaker": r["speaker"], "utterance_id": r["utterance_id"]} for r in pick("decision")],
            "action_items": [{"text": r["text"], "owner": r["owner"], "due": r["due_on"].isoformat() if r["due_on"] else None,
                              "utterance_id": r["utterance_id"], "status": "open"} for r in pick("action_item")],
            "open_questions": [{"text": r["text"], "speaker": r["speaker"], "utterance_id": r["utterance_id"]} for r in pick("open_question")],
            "topics": [r["text"] for r in pick("topic")], "analysed": bool(rs), "method": "rule-based-v1 (deterministic, no LLM)"}


def memory(conn: Connection, m: Member, q: str) -> list[dict]:
    q = (q or "").strip()[:100]
    if len(q) < 2:
        return []
    like = f"%{q}%"
    out = rows(conn, """select o.conversation_id::text conversation_id, c.title, o.kind, o.text, o.created_at at from sd.meeting_outputs o
                        join sd.conversations c on c.id = o.conversation_id where o.business_id = :b and o.text ilike :q and o.kind <> 'topic'
                        order by o.created_at desc limit 30""", b=m.business_id, q=like)
    out += rows(conn, """select u.conversation_id::text conversation_id, c.title, 'utterance' as kind, u.speaker_label || ': ' || u.text as text,
                         u.created_at at from sd.utterances u join sd.conversations c on c.id = u.conversation_id
                         where u.business_id = :b and u.text ilike :q order by u.created_at desc limit 30""", b=m.business_id, q=like)
    return out[:50]

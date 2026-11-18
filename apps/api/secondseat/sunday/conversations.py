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
from .core import Member, _event_hook, ist_date

COMMAND_MIN_CONFIDENCE = 0.6
MAX_COUNTER_UTTERANCES = 200    # a counter conversation is a few exchanges; longer ones must be split (bounded analysis)
ANALYSE_CHARS = 300             # each statement is analysed on at most this many characters (security review: CPU bound)
MAX_PRICE_PAISE = 10_000_000    # ₹1,00,000 per unit: anything above is not a counter price and is ignored as implausible
MAX_QTY_MILLI = 1_000_000       # 1,000 units


def create(conn: Connection, m: Member, kind: str, title: str | None, consent: bool, source: str = "typed") -> dict:
    if not consent:
        raise ApiError(422, "consent_required", "Confirm that everyone who will be heard has been told Kaira is listening.")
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
            "started_at": c["started_at"], "ended_at": c["ended_at"], "redacted_at": c.get("redacted_at")}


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
        _event_hook(conn, m.business_id, "conversation_ended", c["id"])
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
            "conversation_state": full["state"], "commands": analysis.get("commands", []),
            "unresolved": analysis.get("unresolved", [])}


def _catalogue(conn, m: Member):
    from .negotiation import CatalogueItem
    return [CatalogueItem(product_id=p["id"], name=p["name"], aliases=list(p["aliases"] or []), unit=p["unit"], price_paise=p["price_paise"])
            for p in rows(conn, "select id, name, aliases, unit, price_paise from sd.products where business_id = :b and active order by id",
                          b=m.business_id)]


def _reanalyse(conn: Connection, m: Member, c: dict, ended: bool, latest_uid: int | None = None) -> dict:
    from .negotiation import Utt, analyse
    us = rows(conn, "select id, speaker_role, text, speaker_confidence, start_ms from sd.utterances where conversation_id = :c order by id", c=c["id"])
    a = analyse([Utt(id=u["id"], speaker_role=u["speaker_role"], text=u["text"][:ANALYSE_CHARS], speaker_confidence=float(u["speaker_confidence"]))
                 for u in us],
                _catalogue(conn, m), ended=ended)
    by_id = {u["id"]: u for u in us}
    state = a.conversation_state if not ended else "CONVERSATION_ENDED"
    conn.execute(text("update sd.conversations set state = :s where id = :c"), {"s": state, "c": c["id"]})
    _bundle_shares(a.transactions, {ci.product_id: ci.price_paise for ci in _catalogue(conn, m)})
    post_completion: list[dict] = []
    for t in a.transactions:
        _plausible(t)
        if getattr(t, "cancel_reason", None):
            t.uncertainty = list(t.uncertainty) + [f"cancelled: {CANCEL_TEXT.get(t.cancel_reason, t.cancel_reason)}"]
        offers = [{"by": o.by, "price_paise": o.price_paise, "basis": o.basis, "utterance_id": o.utterance_id} for o in t.offers]
        row = one(conn, "select id, state from sd.counter_transactions where conversation_id = :c and key = :k for update", c=c["id"], k=t.key)
        tid, cur_state = (row["id"], row["state"]) if row else (None, None)
        new_state = cur_state if cur_state in ("COMPLETED", "REJECTED") else t.state  # human outcomes are never overwritten
        vals = {"s": new_state, "q": t.qty_milli, "ap": t.agreed_price_paise, "at": t.agreed_total_paise, "o": json.dumps(offers),
                "cf": round(t.confidence, 2), "u": list(t.uncertainty), "e": list(t.evidence), "p": t.product_id}
        if cur_state == "COMPLETED":
            # The sale is recorded: its terms are history. A revision heard afterwards never rewrites them (nor stock,
            # revenue or the order); it becomes a clarification item on the confirmed decision instead.
            for rev in getattr(t, "revisions", []) or []:
                if D.record_revision_after_completion(conn, m.business_id, tid, rev, (by_id.get(rev.get("utterance_id")) or {}).get("text")):
                    post_completion.append({"utterance_id": rev.get("utterance_id"), "price_paise": rev.get("to_price_paise"),
                                            "reason": "price revised after the sale was recorded; nothing was changed",
                                            "text": ((by_id.get(rev.get("utterance_id")) or {}).get("text") or "")[:120]})
            conn.execute(text("""update sd.counter_transactions set offers = cast(:o as jsonb), uncertainty = :u, evidence = :e,
                                 updated_at = now() where id = :t"""),
                         {"o": vals["o"], "u": vals["u"], "e": vals["e"], "t": tid})
            continue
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
        elif new_state == "CANCELLED":
            # withdrawn after agreeing, or the customer left during a revision: a decision already proposed for this
            # negotiation is never left confirmable as if agreed; it goes back to the owner as "Not agreed"
            D.withdraw(conn, m.business_id, tid, CANCEL_TEXT.get(t.cancel_reason, t.cancel_reason or "cancelled"),
                       t.evidence[-1] if t.evidence else None)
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
    return {"conversation_state": state, "commands": a.commands,
            "unresolved": list(getattr(a, "unresolved", []) or []) + post_completion}


CANCEL_TEXT = {"out_of_stock": "the shopkeeper said it is not available", "customer_left": "the customer left",
               "customer_declined": "the customer declined", "customer_withdrew": "the customer withdrew after agreeing"}


def _bundle_shares(txns, list_price: dict) -> None:
    """A price said for several products together ("1 kg potatoes and 2 kg onions for 150") has no stated split. Sunday
    proposes one split proportional to list price × quantity, in whole paise summing exactly to the bundle price, and
    says so on every decision; the shopkeeper confirms or edits each one. Nothing is presented as agreed per product."""
    groups: dict[str, list] = {}
    for t in txns:
        if getattr(t, "bundle_id", None) and getattr(t, "bundle_total_paise", None) and t.qty_milli:
            groups.setdefault(t.bundle_id, []).append(t)
    for members in groups.values():
        total = members[0].bundle_total_paise
        weights = [list_price.get(t.product_id, 1) * t.qty_milli for t in members]
        wsum = sum(weights) or 1
        shares = [total * w // wsum for w in weights]
        shares[-1] += total - sum(shares)  # remainder to the last line: shares sum exactly to the bundle price
        for t, share in zip(members, shares):
            t.bundle_share_paise = share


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
    share = getattr(t, "bundle_share_paise", None)
    if not price and share:
        total = share
        price = max(1, (share * 1000 + qty // 2) // qty)
        uncertainty.append(f"bundle price ₹{t.bundle_total_paise / 100:g} for several products; this line's share (₹{share / 100:g}) "
                           "is proposed in proportion to list prices: check it before confirming")
    agreement = getattr(t, "agreement", None) or ("agreed" if t.agreed_price_paise else "not_agreed")
    revisions = list(getattr(t, "revisions", []) or [])
    if not price and not share:  # no agreed price: propose the last offer on the table, else the list price, and say so
        last = t.offers[-1] if t.offers else None
        if last:
            price = last.price_paise if last.basis == "per_unit" else max(1, (last.price_paise * 1000 + qty // 2) // qty)
            total = last.price_paise if last.basis == "total" else None
            if agreement != "revised_unaccepted":
                uncertainty.append(f"final price was not agreed; proposed the last offer (₹{price / 100:g}/{p['unit']})")
        else:
            price = p["price_paise"]
            uncertainty.append(f"no price was discussed; proposed the list price (₹{price / 100:g}/{p['unit']})")
    # A unit price far from the list price usually means a misheard quantity or unit ("kill a gram" -> 1 g at ₹55,000/kg):
    # flag it for the owner and lower the confidence; nothing is blocked, the owner still confirms the exact terms.
    conf = round(float(t.confidence), 2)
    lp = p["price_paise"]
    if lp and price and (price > 3 * lp or price * 3 < lp):
        uncertainty.append(f"unit price ₹{price / 100:,.2f}/{p['unit']} is far from the list price ₹{lp / 100:,.2f}/{p['unit']}: "
                           "check the quantity and unit (the speech may have been misheard)")
        conf = min(conf, 0.5)
    # Owner decisions 1 and 2: the label a person reads first, and the machine-readable `agreement` on the decision.
    if agreement == "not_agreed":
        uncertainty.insert(0, "Not agreed: the customer did not accept a final price; nothing is recorded until you confirm "
                              "the exact terms")
    elif agreement == "revised_unaccepted":
        r = revisions[-1] if revisions else {}
        was, now = r.get("from_price_paise"), r.get("to_price_paise")
        change = f" (₹{was / 100:g} → ₹{now / 100:g})" if was and now else ""
        uncertainty.insert(0, f"Not agreed: the price was revised after the agreement{change}; the earlier approval no longer "
                              "applies and the new price needs the customer's acceptance")
    # start_ms (None for typed lines) lets the decision card show when each line was said.
    evidence = [{"utterance_id": i, "speaker_role": by_id[i]["speaker_role"], "text": by_id[i]["text"][:300],
                 "start_ms": by_id[i].get("start_ms")} for i in t.evidence if i in by_id]
    D.propose(conn, m.business_id, str(c["id"]), tid, p, int(qty), int(price), conf, uncertainty, evidence,
              total_paise=int(total) if total else None, agreement=agreement, revisions=revisions)


# ───────────── meetings (WovenWhale) ─────────────

UNKNOWN_SPEAKER = "Unknown speaker"
RELATED_MIN_SHARED = 2
RELATED_MIN_SCORE = 1.8
RELATED_POOL = 3000


def analyse_meeting(conn: Connection, m: Member, cid: str, llm=None) -> dict:
    """Rule-based extraction (the source of decisions, actions and owners), deadlines resolved against the meeting's
    own start date. `llm` (a provider; None -> the configured one, if any) may only rewrite the summary wording."""
    from . import llm as L
    from .meeting_extract import analyse_meeting as extract
    c = _conv(conn, m, cid, lock=True)
    if c["kind"] != "meeting":
        raise ApiError(422, "invalid_request", "Only meetings can be analysed.")
    if c.get("redacted_at"):  # its words were removed (consent withdrawn): re-analysis would rebuild nothing but markers
        conn.rollback()
        raise ApiError(409, "redacted", "This conversation was removed at the owner's request; it cannot be analysed again.")
    us = _utterances(conn, cid)
    out = extract([{"id": u["id"], "speaker": u["speaker_label"] if u["speaker_label"] and u["speaker_role"] == "participant" else UNKNOWN_SPEAKER,
                    "text": u["text"]} for u in us], ist_date(c["started_at"]))
    items = out.get("summary_items") or []
    lines, s_method = L.rewrite_summary(out.get("summary", []), llm if llm is not None else L.get_provider())
    gen = (scalar(conn, "select max(generation) from sd.meeting_outputs where conversation_id = :c", c=c["id"]) or 0) + 1
    conn.execute(text("delete from sd.meeting_outputs where conversation_id = :c"), {"c": c["id"]})
    # links from the outputs just deleted to earlier meetings are undone first (the earlier decisions are current again
    # unless this analysis supersedes them again, below)
    _reconcile_across(conn, m.business_id)
    _reconcile_conditionals(conn, m.business_id)

    def ins(kind, text_, speaker=None, owner=None, due=None, uid=None, method=L.RULE_METHOD, ev=None, ref=None, status=None,
            evidence=None, supersedes=None, superseded_by=None, condition=None, cond_ev=None, resolved_by=None, depends_on=None,
            clarification=None, due_text=None):
        conn.execute(text("""insert into sd.meeting_outputs(business_id, conversation_id, kind, text, speaker, owner, due_on, utterance_id, generation,
                                                            method, owner_evidence, ref_utterance_id, status, evidence_utterance_ids,
                                                            supersedes_utterance_id, superseded_by_utterance_id, condition_text,
                                                            condition_evidence_utterance_id, resolved_by_utterance_id,
                                                            depends_on_utterance_id, clarification, due_text)
                             values (:b, :c, :k, :t, :s, :o, :d, :u, :g, :me, :ev, :ref, :st, cast(:evi as bigint[]), :sup, :supby,
                                     :cond, :cev, :rby, :dep, :clar, :dt)"""),
                     {"b": m.business_id, "c": c["id"], "k": kind, "t": text_[:2000], "s": speaker, "o": owner, "d": due, "u": uid, "g": gen,
                      "me": method, "ev": ev, "ref": ref, "st": status, "evi": list(evidence or ([uid] if uid else [])),
                      "sup": supersedes, "supby": superseded_by, "cond": condition[:2000] if condition else None, "cev": cond_ev,
                      "rby": resolved_by, "dep": depends_on, "clar": clarification[:300] if clarification else None,
                      "dt": due_text[:200] if due_text and not due else None})
    rid = lambda x: (x or {}).get("utterance_id")
    if s_method == L.RULE_METHOD:
        for it in items:
            ins("summary", f"{it['text']} ({it['speaker']})", it["speaker"], uid=it["utterance_id"])
    else:  # reworded: the bullets no longer map one-to-one to utterances, so no per-line attribution is claimed
        for ln in lines:
            ins("summary", ln, method=s_method)
    across = _link_across(conn, m, c, out)
    for d in out.get("decisions", []):  # accepted and current; a ratified decision keeps the agreeing line as ref_utterance_id
        cm = d.get("condition_met") or {}  # a conditional decision whose condition was confirmed in this meeting
        ins("decision", d["text"], d.get("speaker"), uid=d.get("utterance_id"), ref=rid(d.get("ratified_by")), status="accepted",
            evidence=d.get("evidence"), supersedes=rid(d.get("supersedes")) or across.get(d.get("utterance_id")),
            condition=cm.get("condition"), cond_ev=rid(cm.get("condition_evidence")), resolved_by=rid(cm.get("confirmed_by")))
    for k in out.get("conditional_decisions", []):  # conditional: never a current decision on its own (migration 0038)
        ins("conditional_decision", k["text"], k.get("speaker"), uid=k.get("utterance_id"), ref=rid(k.get("ratified_by")),
            status=k["status"], evidence=k.get("evidence"), condition=k["condition"], cond_ev=rid(k.get("condition_evidence")),
            resolved_by=rid(k.get("resolved_by")), clarification=k.get("clarification"))
    for a in out.get("action_items", []):  # open, blocked (a conditional decision or a blocker), or cancelled with its decision
        # R6: a vague deadline is kept as due_text with no date (migration 0039); a task a blocker holds depends on that line
        dep = a.get("depends_on") or a.get("blocked_by")
        ins("action_item", a["text"], a.get("speaker"), owner=a.get("owner"), due=a.get("due"), uid=a.get("utterance_id"),
            ev=a.get("owner_evidence") if a.get("owner") else None, status=a.get("status") or "open", ref=rid(a.get("cancelled_by")),
            depends_on=rid(dep), condition=(dep or {}).get("condition") or (dep or {}).get("waits_on"),
            due_text=a.get("due_text"))
    for b in out.get("blockers", []):  # R6: what a task or decision waits on (migration 0039); ref = what it blocks
        ins("blocker", b["text"], b.get("speaker"), uid=b.get("utterance_id"), ref=rid(b.get("blocks")), condition=b.get("waits_on"))
    for q in out.get("open_questions", []):
        ins("open_question", q["text"], q.get("speaker"), uid=q.get("utterance_id"))
    for p in out.get("proposals", []):  # suggested (or a correction awaiting confirmation), not agreed: never a fact
        ins("proposal", p["text"], p.get("speaker"), uid=p.get("utterance_id"), status=p.get("status") or "proposed",
            ref=rid(p.get("rejected_by")), supersedes=rid(p.get("corrects")))
    for w in out.get("reversed_decisions", []):  # decided, then withdrawn or superseded in this meeting: history
        ins("withdrawn_decision", w["text"], w.get("speaker"), uid=w.get("utterance_id"), ref=rid(w.get("reversed_by")),
            status=w.get("status") or "withdrawn", evidence=w.get("evidence"),
            superseded_by=rid(w.get("superseded_by")) or rid(w.get("reversed_by")))
    for x in out.get("disputed_decisions", []):  # agreed terms corrected by someone else, not confirmed: not current
        ins("disputed_decision", x["text"], x.get("speaker"), uid=x.get("utterance_id"), ref=rid(x.get("disputed_by")),
            status="needs_clarification", evidence=x.get("evidence"), superseded_by=rid(x.get("disputed_by")))
    for w in across.get("_withdrawals", []):  # this meeting's lines that withdraw an earlier meeting's decision
        ins("withdrawal", w["text"], w.get("speaker"), uid=w["utterance_id"], supersedes=w["target"], status="withdrawn")
    for x in across.get("_extra", []):  # R7: an earlier restated copy of the decision this meeting's decision replaces
        ins("withdrawal", x["text"], x.get("speaker"), uid=x["utterance_id"], supersedes=x["target"], status="superseded")
    for q in across.get("_clarify", []):  # R7: names no single earlier decision: a clarification item, nothing changes
        ins("withdrawal", q["text"], q.get("speaker"), uid=q["utterance_id"], status="needs_clarification",
            evidence=[q["utterance_id"], *q["candidates"]],
            clarification=CLARIFY_TEXT[q["effect"]].format(n=len(q["candidates"])))
    taken = {w["utterance_id"] for w in across.get("_withdrawals", []) + across.get("_clarify", [])}
    for r in _link_conditionals_across(conn, m, c, us, out, taken):  # lines settling an earlier meeting's conditional decision
        ins("condition_resolution", r["text"], r.get("speaker"), uid=r["utterance_id"], supersedes=r["target"], status=r["status"],
            evidence=r["evidence"], cond_ev=r.get("condition_evidence"), resolved_by=r["utterance_id"],
            clarification=r.get("clarification"))
    for tp in out.get("topics", []):
        ins("topic", tp)
    _reconcile_across(conn, m.business_id)
    _reconcile_conditionals(conn, m.business_id)
    _event_hook(conn, m.business_id, "meeting_analysed", c["id"], version=gen)  # each analysis generation is extracted again
    conn.commit()
    return insights(conn, m, cid)


CROSS_MIN_SHARED = 2  # topic words a later meeting's change must share with the earlier decision it supersedes or withdraws
CLARIFY_TEXT = {"withdraw": "This may withdraw a decision of an earlier meeting, but {n} earlier decisions match equally; "
                            "which one is meant was not said, so none was changed.",
                "revise": "This may replace a decision of an earlier meeting, but {n} earlier decisions match equally; "
                          "which one is meant was not said, so none was changed."}


def _link_across(conn: Connection, m: Member, c: dict, out: dict) -> dict:
    """Later meetings supersede earlier ones only explicitly. A decision of this meeting that states a change ("we're
    switching Bangalore orders to Shiprocket instead of Delhivery") supersedes the latest CURRENT decision of an EARLIER
    meeting of the same business that shares at least CROSS_MIN_SHARED topic words; a withdrawal with no target in this
    meeting ("we're dropping the loyalty card") withdraws such a decision. A later decision that merely differs (no change
    or withdrawal wording) does not: both stay current and Ask lists them with their dates. Returns {decision utterance id:
    superseded utterance id, "_withdrawals": [...]}."""
    from .meeting_extract import _topic
    earlier = rows(conn, """select o.utterance_id, o.text from sd.meeting_outputs o
                            join sd.conversations k on k.business_id = o.business_id and k.id = o.conversation_id
                            where o.business_id = :b and o.kind = 'decision' and o.utterance_id is not null and k.id <> :c
                              and k.redacted_at is null
                              and k.kind = 'meeting' and (k.started_at < :st or (k.started_at = :st and k.id < :c))
                            order by k.started_at desc, o.id desc limit 500""", b=m.business_id, c=c["id"], st=c["started_at"])
    pool = [(e["utterance_id"], _topic(e["text"])) for e in earlier]
    taken: set = set()

    def match(txt):
        """(targets, ambiguous candidates). R7: the earlier decision sharing the MOST topic words (at least
        CROSS_MIN_SHARED) is the target only when no other earlier current decision shares as many. Tied decisions that are
        restatements of one another (their topic words nested: "we'll ship dugong orders with Delhivery" then "... with
        Delhivery, as planned") are one decision said twice, and all of them are the target. Any other tie ("we're
        dropping the wombat discount" after "the wombat discount at the Jaipur store" and "... at the Surat store") names
        no single decision: nothing is changed and the candidates are returned for a needs_clarification item (round 6
        silently took the latest one, leaving a restated copy current or changing the wrong sibling)."""
        t = _topic(txt)
        scored = [(len(t & et), uid, et) for uid, et in pool if uid not in taken]  # pool: latest first
        scored = [x for x in scored if x[0] >= CROSS_MIN_SHARED]
        if not scored:
            return [], []
        best = max(x[0] for x in scored)
        tops = [(uid, et) for n, uid, et in scored if n == best]
        nested = all(e1 <= e2 or e2 <= e1 for i, (_, e1) in enumerate(tops) for _, e2 in tops[i + 1:])
        if nested:
            taken.update(uid for uid, _ in tops)
            return [uid for uid, _ in tops], []
        return [], [uid for uid, _ in tops]
    res: dict = {"_clarify": [], "_extra": []}
    for d in out.get("decisions", []):
        if d.get("change") and not d.get("supersedes"):
            uids, amb = match(d["text"])
            if uids:
                res[d["utterance_id"]] = uids[0]  # the latest; restated copies get their own link rows (_extra)
                res["_extra"] += [{**d, "target": u} for u in uids[1:]]
            elif amb:
                res["_clarify"].append({**d, "candidates": amb, "effect": "revise"})
    res["_withdrawals"] = []
    for w in out.get("external_withdrawals", []):
        uids, amb = match(w["text"])
        res["_withdrawals"] += [{**w, "target": u} for u in uids]
        if amb:
            res["_clarify"].append({**w, "candidates": amb, "effect": "withdraw"})
    return res


def _reconcile_across(conn: Connection, business_id: str) -> None:
    """Re-derive the cross-meeting lifecycle from the stored links (idempotent; nothing is deleted): an earlier meeting's
    decision that a later meeting's decision supersedes (or whose withdrawal line withdraws it) becomes a
    withdrawn_decision with status superseded / withdrawn and superseded_by_utterance_id = the later line; one whose link
    disappeared (the later meeting was re-analysed) is current again."""
    links = rows(conn, """select o.kind, o.status, o.utterance_id src, o.supersedes_utterance_id tgt from sd.meeting_outputs o
                          join sd.utterances u on u.business_id = o.business_id and u.id = o.supersedes_utterance_id
                          where o.business_id = :b and o.kind in ('decision', 'withdrawal') and o.supersedes_utterance_id is not null
                            and u.conversation_id <> o.conversation_id order by o.id""", b=business_id)
    want: dict = {}
    for ln in links:
        want.setdefault(ln["tgt"], ("superseded" if ln["kind"] == "decision" or ln["status"] == "superseded" else "withdrawn",
                                    ln["src"]))
    # A meeting removed at the owner's request (consent withdrawn) keeps the lifecycle it had when it was redacted: its
    # words are gone, so a later meeting's re-analysis can no longer find the link (_link_across skips it), and that must
    # never bring its superseded / withdrawn decision back as current.
    cur = rows(conn, """select o.id, o.utterance_id, o.status, o.superseded_by_utterance_id by_uid from sd.meeting_outputs o
                        join sd.utterances u on u.business_id = o.business_id and u.id = o.superseded_by_utterance_id
                        join sd.conversations k on k.business_id = o.business_id and k.id = o.conversation_id
                        where o.business_id = :b and o.kind = 'withdrawn_decision' and u.conversation_id <> o.conversation_id
                          and k.redacted_at is null""",
               b=business_id)
    for r in cur:
        if want.get(r["utterance_id"]) != (r["status"], r["by_uid"]):
            conn.execute(text("""update sd.meeting_outputs set kind = 'decision', status = 'accepted', superseded_by_utterance_id = null
                                 where id = :i and business_id = :b"""), {"i": r["id"], "b": business_id})
    for tgt, (status, src) in want.items():
        conn.execute(text("""update sd.meeting_outputs set kind = 'withdrawn_decision', status = :st, superseded_by_utterance_id = :src
                             where business_id = :b and kind = 'decision' and utterance_id = :t"""),
                     {"st": status, "src": src, "b": business_id, "t": tgt})


def _link_conditionals_across(conn: Connection, m: Member, c: dict, us: list[dict], out: dict, taken: set) -> list[dict]:
    """A later meeting settles an EARLIER meeting's conditional decision only with evidence, under the same rule as cross-meeting
    supersession: the lines used (the condition stated met / failed, and the go-ahead) share at least CROSS_MIN_SHARED topic
    words with the conditional line, and the condition's own subject (conditional.resolve_stored). A withdrawal line of this
    meeting that withdraws no earlier decision may withdraw an earlier conditional decision sharing CROSS_MIN_SHARED topic words.
    Time passing, silence or a bare "okay" never settle anything. Returns rows to store as kind 'condition_resolution'."""
    from . import conditional as K
    earlier = rows(conn, """select o.utterance_id, o.text, o.condition_text, o.speaker from sd.meeting_outputs o
                            join sd.conversations k on k.business_id = o.business_id and k.id = o.conversation_id
                            where o.business_id = :b and o.kind = 'conditional_decision' and o.utterance_id is not null
                              and o.status in ('conditional', 'needs_clarification') and k.id <> :c and k.redacted_at is null
                              and k.kind = 'meeting' and (k.started_at < :st or (k.started_at = :st and k.id < :c))
                            order by k.started_at desc, o.id desc limit 200""", b=m.business_id, c=c["id"], st=c["started_at"])
    if not earlier:
        return []
    sents = K.sentences([{"id": u["id"], "text": u["text"],
                          "speaker": u["speaker_label"] if u["speaker_label"] and u["speaker_role"] == "participant" else UNKNOWN_SPEAKER}
                         for u in us])
    found, used = [], set()
    for row in earlier:  # latest first
        res = K.resolve_stored(row, sents)
        if res is None:
            continue
        by, cev = res["resolved_by"], res["condition_evidence"]
        if by["uid"] in used:
            continue
        used.add(by["uid"])
        found.append({"text": by["text"], "speaker": by["spk"], "utterance_id": by["uid"], "target": row["utterance_id"],
                      "status": res["status"], "condition_evidence": cev["uid"] if cev else None,
                      "evidence": sorted({x["uid"] for x in (cev, by) if x}), "clarification": res.get("clarification")})
    settled = {f["target"] for f in found}
    for w in out.get("external_withdrawals", []):
        if w["utterance_id"] in taken or w["utterance_id"] in used:
            continue
        wt = K.topic(w["text"])
        # R7: as for decisions (_link_across), only the single best-matching earlier conditional decision is withdrawn; a
        # tie names none of them and withdraws nothing (it is left conditional; the withdrawal line stays in the transcript)
        scored = [(len(wt & K.topic(row["text"])), row) for row in earlier if row["utterance_id"] not in settled]
        scored = [x for x in scored if x[0] >= K.CROSS_MIN_SHARED]
        if not scored:
            continue
        best = max(n for n, _ in scored)
        tops = [row for n, row in scored if n == best]
        if len(tops) != 1:
            continue
        row = tops[0]
        found.append({"text": w["text"], "speaker": w.get("speaker"), "utterance_id": w["utterance_id"],
                      "target": row["utterance_id"], "status": "withdrawn", "condition_evidence": None,
                      "evidence": [w["utterance_id"]], "clarification": None})
        settled.add(row["utterance_id"])
    return found


def _reconcile_conditionals(conn: Connection, business_id: str) -> None:
    """Re-derive the cross-meeting lifecycle of conditional decisions from the stored 'condition_resolution' links (idempotent;
    nothing is deleted): the latest link wins; a row whose cross-meeting link disappeared (the later meeting was re-analysed) is
    conditional again. A meeting removed at the owner's request keeps the state it had. A link from a meeting removed at the
    owner's request is no evidence any more (its words are gone): the conditional decision it settled is conditional again
    (QA round 5: a redacted confirming meeting must not leave the decision accepted). Then every blocked action follows its
    conditional decision: open once confirmed, cancelled when the condition failed or it was withdrawn, blocked otherwise."""
    links = rows(conn, """select o.status, o.utterance_id src, o.supersedes_utterance_id tgt, o.condition_evidence_utterance_id cev,
                                 o.clarification
                          from sd.meeting_outputs o
                          join sd.utterances u on u.business_id = o.business_id and u.id = o.supersedes_utterance_id
                          join sd.conversations sc on sc.business_id = o.business_id and sc.id = o.conversation_id
                          where o.business_id = :b and o.kind = 'condition_resolution' and u.conversation_id <> o.conversation_id
                            and sc.redacted_at is null
                          order by o.utterance_id""", b=business_id)
    want = {ln["tgt"]: ln for ln in links}
    conds = rows(conn, """select o.id, o.utterance_id, o.status, o.resolved_by_utterance_id rby, u.conversation_id rconv,
                                 o.conversation_id conv
                          from sd.meeting_outputs o
                          join sd.conversations k on k.business_id = o.business_id and k.id = o.conversation_id
                          left join sd.utterances u on u.business_id = o.business_id and u.id = o.resolved_by_utterance_id
                          where o.business_id = :b and o.kind = 'conditional_decision' and k.redacted_at is null""", b=business_id)
    for r in conds:
        ln = want.get(r["utterance_id"])
        cross = r["rby"] is not None and str(r["rconv"]) != str(r["conv"])  # settled by another meeting's line
        if ln is not None and (r["status"] in ("conditional", "needs_clarification") or cross):
            if (r["status"], r["rby"]) != (ln["status"], ln["src"]):
                conn.execute(text("""update sd.meeting_outputs set status = :st, resolved_by_utterance_id = :src,
                                            condition_evidence_utterance_id = :cev, clarification = :cl
                                     where id = :i and business_id = :b"""),
                             {"st": ln["status"], "src": ln["src"], "cev": ln["cev"], "cl": ln["clarification"], "i": r["id"],
                              "b": business_id})
        elif ln is None and cross:
            conn.execute(text("""update sd.meeting_outputs set status = 'conditional', resolved_by_utterance_id = null,
                                        condition_evidence_utterance_id = null, clarification = null
                                 where id = :i and business_id = :b"""), {"i": r["id"], "b": business_id})
    # blocked actions follow their conditional decision (its meeting's latest analysis)
    conn.execute(text("""update sd.meeting_outputs a set
                            status = case k.status when 'accepted' then 'open' when 'condition_failed' then 'cancelled'
                                                   when 'withdrawn' then 'cancelled' else 'blocked' end,
                            ref_utterance_id = case when k.status in ('condition_failed', 'withdrawn') then k.resolved_by_utterance_id
                                                    else null end
                         from sd.meeting_outputs k
                         join sd.conversations kc on kc.business_id = k.business_id and kc.id = k.conversation_id
                         where a.business_id = :b and k.business_id = :b and a.kind = 'action_item' and k.kind = 'conditional_decision'
                           and a.depends_on_utterance_id = k.utterance_id and kc.redacted_at is null
                           and (a.status is distinct from case k.status when 'accepted' then 'open' when 'condition_failed' then 'cancelled'
                                                      when 'withdrawn' then 'cancelled' else 'blocked' end)"""), {"b": business_id})


def _related(conn: Connection, m: Member, c: dict, texts: list[str], own_names: set[str]) -> list[list[dict]]:
    """For each text, up to 3 utterances from EARLIER meetings of the SAME business that share topic words."""
    import math
    from .meeting_extract import _content
    if not texts:
        return []
    pool = rows(conn, """select u.id, u.conversation_id::text conversation_id, k.title, u.text, u.speaker_label, u.created_at
                         from sd.utterances u join sd.conversations k on k.business_id = u.business_id and k.id = u.conversation_id
                         where u.business_id = :b and k.kind = 'meeting' and k.id <> :c and k.redacted_at is null
                           and (k.started_at < :st or (k.started_at = :st and k.id < :c))
                         order by u.id desc limit :n""", b=m.business_id, c=c["id"], st=c["started_at"], n=RELATED_POOL)
    toks = [(u, set(_content(u["text"])) - own_names) for u in pool]
    df: dict[str, int] = {}
    for _, t in toks:
        for w in t:
            df[w] = df.get(w, 0) + 1
    n = max(len(toks), 1)
    result = []
    for tx in texts:
        q = set(_content(tx)) - own_names
        best: dict[str, tuple] = {}
        for u, t in toks:
            shared = q & t
            if len(shared) < RELATED_MIN_SHARED:
                continue
            score = sum(math.log(1 + n / df[w]) for w in shared)
            if score >= RELATED_MIN_SCORE and (u["conversation_id"] not in best or score > best[u["conversation_id"]][0]):
                best[u["conversation_id"]] = (score, u, sorted(shared))
        top = sorted(best.values(), key=lambda x: -x[0])[:3]
        result.append([{"conversation_id": u["conversation_id"], "title": u["title"], "utterance_id": u["id"], "text": u["text"],
                        "speaker": u["speaker_label"], "at": u["created_at"].isoformat(), "shared_topics": sh} for _, u, sh in top])
    return result


def _lines(conn: Connection, business_id: str, ids) -> dict:
    """Transcript lines by id, of this business only (a relationship never shows another business's words)."""
    ids = sorted({int(i) for i in ids if i is not None})
    if not ids:
        return {}
    rs = rows(conn, """select u.id, u.conversation_id::text conversation_id, k.title, k.started_at, u.text, u.speaker_label, u.speaker_role,
                              u.start_ms, u.created_at
                       from sd.utterances u join sd.conversations k on k.business_id = u.business_id and k.id = u.conversation_id
                       where u.business_id = :b and u.id = any(cast(:ids as bigint[]))""", b=business_id, ids=ids)
    return {r["id"]: r for r in rs}


def _line_ref(line: dict | None, cid: str, uid=None) -> dict | None:
    """A relationship target: the line, its meeting, and whether it is in this meeting. Speakers only when the line was
    attributed to a participant (never invented)."""
    if line is None:
        return None if uid is None else {"utterance_id": uid, "conversation_id": None, "same_meeting": None}
    return {"utterance_id": line["id"], "conversation_id": line["conversation_id"], "meeting_title": line["title"],
            "meeting_at": line["started_at"].isoformat(), "same_meeting": line["conversation_id"] == str(cid), "text": line["text"],
            "speaker": line["speaker_label"] if line["speaker_label"] and line["speaker_role"] == "participant" else None}


def _evidence_lines(lines: dict, ids) -> list[dict]:
    """Evidence utterance ids with their timestamps when known (offset in the recording, and when the line was stored)."""
    out = []
    for i in ids or []:
        ln = lines.get(i)
        out.append({"utterance_id": i, "start_ms": ln["start_ms"] if ln else None, "at": ln["created_at"].isoformat() if ln else None,
                    "speaker": (ln["speaker_label"] if ln and ln["speaker_label"] and ln["speaker_role"] == "participant" else None)})
    return out


def insights(conn: Connection, m: Member, cid: str) -> dict:
    """The latest analysis of one meeting. Decision lifecycle: `decisions` are accepted and current; `withdrawn_decisions`
    (withdrawn or superseded, in this meeting or by a later one), `disputed_decisions` (needs_clarification) and
    `proposals` (proposed or rejected) are history, never facts; `decision_history` lists them all in meeting order."""
    import re
    c = _conv(conn, m, cid)
    rs = rows(conn, """select kind, text, speaker, owner, due_on, utterance_id, generation, method, owner_evidence, ref_utterance_id,
                              status, evidence_utterance_ids, supersedes_utterance_id, superseded_by_utterance_id, condition_text,
                              condition_evidence_utterance_id, resolved_by_utterance_id, depends_on_utterance_id, clarification,
                              due_text
                       from sd.meeting_outputs where business_id = :b and conversation_id = cast(:c as uuid) order by id""",
              b=m.business_id, c=cid)
    pick = lambda k: [r for r in rs if r["kind"] == k]
    dec, act = pick("decision"), pick("action_item")
    lines = _lines(conn, m.business_id, [i for r in rs for i in [r["utterance_id"], r["ref_utterance_id"], r["supersedes_utterance_id"],
                                                                    r["superseded_by_utterance_id"], r["condition_evidence_utterance_id"],
                                                                    r["resolved_by_utterance_id"], r["depends_on_utterance_id"],
                                                                    *(r["evidence_utterance_ids"] or [])]])
    names = {t for r in rows(conn, "select distinct speaker_label from sd.utterances where conversation_id = cast(:c as uuid)", c=cid)
             for t in re.findall(r"[a-z0-9]+", (r["speaker_label"] or "").lower())}
    rel = _related(conn, m, c, [r["text"] for r in dec] + [r["text"] for r in act], names) if rs else []
    rel_d, rel_a = rel[:len(dec)], rel[len(dec):]
    ref = lambda uid: _line_ref(lines.get(uid), cid, uid) if uid is not None else None
    ev = lambda r: _evidence_lines(lines, r["evidence_utterance_ids"] or ([r["utterance_id"]] if r["utterance_id"] else []))

    def withdrawn(r):
        by = ref(r["superseded_by_utterance_id"])
        cross = by is not None and by.get("same_meeting") is False  # replaced or dropped by a later meeting
        return {"text": r["text"], "speaker": r["speaker"], "utterance_id": r["utterance_id"], "status": r["status"] or "withdrawn",
                "withdrawn_by_utterance_id": r["superseded_by_utterance_id"] if cross or r["ref_utterance_id"] is None else r["ref_utterance_id"],
                "superseded_by": by if (r["status"] == "superseded" or cross) else None, "by_later_meeting": cross,
                "evidence": ev(r)}
    decisions = [{"text": r["text"], "speaker": r["speaker"], "utterance_id": r["utterance_id"], "related": rel_d[i],
                  "ratified_by_utterance_id": r["ref_utterance_id"], "status": r["status"] or "accepted", "current": True,
                  "evidence": ev(r), "supersedes": ref(r["supersedes_utterance_id"]),
                  # a conditional decision whose condition was confirmed (migration 0038): what it depended on, and the lines
                  "condition_met": {"condition": r["condition_text"], "condition_evidence": ref(r["condition_evidence_utterance_id"]),
                                    "confirmed_by": ref(r["resolved_by_utterance_id"])} if r["condition_text"] else None}
                 for i, r in enumerate(dec)]
    from .conditional import parse as _cparse

    def conditional(r):
        by = ref(r["resolved_by_utterance_id"])
        parts = _cparse(r["text"]) or {}
        return {"text": r["text"], "speaker": r["speaker"], "utterance_id": r["utterance_id"], "status": r["status"],
                "condition": r["condition_text"], "consequence": parts.get("consequence"), "alternative": parts.get("alternative"),
                "current": False, "evidence": ev(r), "ratified_by_utterance_id": r["ref_utterance_id"],
                "condition_evidence": ref(r["condition_evidence_utterance_id"]), "resolved_by": by,
                "by_later_meeting": by is not None and by.get("same_meeting") is False, "clarification": r["clarification"],
                "blocked_actions": [a["utterance_id"] for a in act if a["depends_on_utterance_id"] == r["utterance_id"]]}
    conds = [conditional(r) for r in pick("conditional_decision")]
    cond_by_uid = {r["utterance_id"]: r["condition_text"] for r in pick("conditional_decision")}
    blocker_rows = pick("blocker")
    blocker_by_uid = {r["utterance_id"]: r for r in blocker_rows}
    blockers = [{"text": r["text"], "speaker": r["speaker"], "utterance_id": r["utterance_id"], "waits_on": r["condition_text"],
                 "blocks": ref(r["ref_utterance_id"]), "evidence": ev(r)} for r in blocker_rows]
    resolutions = [{"text": r["text"], "speaker": r["speaker"], "utterance_id": r["utterance_id"], "status": r["status"],
                    "settles": ref(r["supersedes_utterance_id"]), "condition_evidence": ref(r["condition_evidence_utterance_id"]),
                    "clarification": r["clarification"]} for r in pick("condition_resolution")]
    wd = [withdrawn(r) for r in pick("withdrawn_decision")]
    disputed = [{"text": r["text"], "speaker": r["speaker"], "utterance_id": r["utterance_id"], "status": "needs_clarification",
                 "disputed_by_utterance_id": r["ref_utterance_id"], "evidence": ev(r)} for r in pick("disputed_decision")]
    props = [{"text": r["text"], "speaker": r["speaker"], "utterance_id": r["utterance_id"], "status": r["status"] or "proposed",
              "rejected_by_utterance_id": r["ref_utterance_id"] if r["status"] == "rejected" else None,
              "corrects_utterance_id": r["supersedes_utterance_id"], "evidence": ev(r)} for r in pick("proposal")]
    # a later-meeting line that withdraws an earlier meeting's decision (status withdrawn, `withdraws` = the target), or,
    # R7, one that matches several earlier decisions equally (status needs_clarification, `withdraws` None, `candidates`)
    withdrawals = [{"text": r["text"], "speaker": r["speaker"], "utterance_id": r["utterance_id"],
                    "status": r["status"] or "withdrawn", "withdraws": ref(r["supersedes_utterance_id"]),
                    "clarification": r["clarification"],
                    "candidates": [ref(i) for i in (r["evidence_utterance_ids"] or []) if i != r["utterance_id"]]
                    if r["status"] == "needs_clarification" else []} for r in pick("withdrawal")]
    history = sorted([{**d, "kind": "decision"} for d in decisions] + [{**w, "kind": "withdrawn_decision"} for w in wd]
                     + [{**x, "kind": "disputed_decision"} for x in disputed] + [{**p, "kind": "proposal"} for p in props]
                     + [{**k, "kind": "conditional_decision"} for k in conds],
                     key=lambda h: h["utterance_id"] or 0)
    summ = pick("summary")
    return {"summary": [r["text"] for r in summ],
            "summary_items": [{"text": r["text"], "speaker": r["speaker"], "utterance_id": r["utterance_id"]} for r in summ],
            "decisions": decisions,
            "action_items": [{"text": r["text"], "owner": r["owner"], "owner_evidence": r["owner_evidence"], "speaker": r["speaker"],
                              "due": r["due_on"].isoformat() if r["due_on"] else None, "utterance_id": r["utterance_id"],
                              # R6: a vague deadline as said ("next week"); never a date and never overdue (migration 0039)
                              "due_text": r["due_text"],
                              # R6: held by a blocker / dependency line (status 'blocked': never open or overdue)
                              "blocked_by": {**(ref(r["depends_on_utterance_id"]) or {}),
                                             "waits_on": blocker_by_uid[r["depends_on_utterance_id"]]["condition_text"]}
                              if r["depends_on_utterance_id"] in blocker_by_uid else None,
                              "status": r["status"] or "open", "cancelled_by_utterance_id": r["ref_utterance_id"] if r["status"] == "cancelled" else None,
                              # blocked until the conditional decision it depends on is confirmed (never open or overdue before)
                              "depends_on": {**(ref(r["depends_on_utterance_id"]) or {}),
                                             "condition": cond_by_uid.get(r["depends_on_utterance_id"]) or r["condition_text"]}
                              if r["depends_on_utterance_id"] and r["depends_on_utterance_id"] not in blocker_by_uid else None,
                              "related": rel_a[i]} for i, r in enumerate(act)],
            "open_questions": [{"text": r["text"], "speaker": r["speaker"], "utterance_id": r["utterance_id"]} for r in pick("open_question")],
            "proposals": props, "withdrawn_decisions": wd, "disputed_decisions": disputed, "withdrawals": withdrawals,
            "conditional_decisions": conds, "condition_resolutions": resolutions, "blockers": blockers,
            "decision_history": history,
            "topics": [r["text"] for r in pick("topic")], "analysed": bool(rs),
            "method": summ[0]["method"] if summ else "rule-based-v2", "decisions_method": "rule-based-v2"}


_KIND_WEIGHT = {"decision": 3.0, "conditional_decision": 2.8, "action_item": 2.5, "open_question": 1.5, "summary": 1.2, "utterance": 1.0}


def _esc(w: str) -> str:
    return w.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def memory(conn: Connection, m: Member, q: str) -> list[dict]:
    """Ranked search over this business's meeting decisions, actions, summaries and utterances (ILIKE candidates, then scored
    by kind, share of query words matched, exact phrase and recency). Strictly business-scoped."""
    import re
    q = (q or "").strip()[:100]
    if len(q) < 2:
        return []
    # an ISO date in the query ("2026-11-16") restricts the search to meetings held on that IST date
    day = None
    dm = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", q)
    if dm:
        try:
            day = date(int(dm.group(1)), int(dm.group(2)), int(dm.group(3)))
            q = (q[:dm.start()] + " " + q[dm.end():]).strip()
        except ValueError:
            day = None
    words = list(dict.fromkeys(w for w in re.findall(r"\w+", q.lower()) if len(w) >= 2))[:6] or ([q.lower()] if q else [])
    if not words and day is None:
        return []
    # a word matches the text, or the person (owner / speaker label): "Priya" finds what Priya said or owns
    cond = lambda *cols: "(" + (" or ".join(f"{col} ilike :w{i} escape '\\'" for i in range(len(words)) for col in cols) or "true") + ")"
    pr = {f"w{i}": f"%{_esc(w)}%" for i, w in enumerate(words)}
    on_day = "and (c.started_at at time zone 'Asia/Kolkata')::date = cast(:day as date)" if day else ""
    if day:
        pr["day"] = day.isoformat()
    outs = rows(conn, f"""select o.conversation_id::text conversation_id, c.title, o.kind, o.text, o.speaker, o.owner, o.due_on, o.utterance_id,
                                 coalesce(u.created_at, c.started_at) at, o.status, o.condition_text,
                                 ru.conversation_id::text rconv, o.resolved_by_utterance_id rby, o.condition_evidence_utterance_id cev
                          from sd.meeting_outputs o join sd.conversations c on c.id = o.conversation_id
                          left join sd.utterances u on u.id = o.utterance_id
                          left join sd.utterances ru on ru.business_id = o.business_id and ru.id = o.resolved_by_utterance_id
                          where o.business_id = :b and o.kind in ('summary', 'decision', 'action_item', 'open_question', 'conditional_decision')
                            and c.redacted_at is null
                            and coalesce(o.status, '') not in ('cancelled', 'blocked')
                            and not (o.kind = 'conditional_decision' and o.status in ('condition_failed', 'withdrawn'))
                            -- accepted in its own meeting: that meeting also stores it as a decision row (listed once, as that)
                            and not (o.kind = 'conditional_decision' and o.status = 'accepted'
                                     and ru.conversation_id is not distinct from o.conversation_id)
                            and {cond('o.text', 'o.owner', 'o.speaker')} {on_day}
                          order by o.id desc limit 200""", b=m.business_id, **pr)
    for o in outs:  # a conditional decision is never a fact: it is labelled with its condition (migration 0038)
        st, ct = o.pop("status"), o.pop("condition_text")
        rconv, rby, cev = o.pop("rconv"), o.pop("rby"), o.pop("cev")
        if o["kind"] == "conditional_decision" and st == "accepted":
            # R7: its condition was confirmed by a LATER meeting (no decision row exists for it): a current decision,
            # labelled with the condition and the confirming lines (round 6 left it out of search entirely)
            o["kind"] = "decision"
            o["condition_met"] = {"condition": ct, "condition_evidence_utterance_id": cev, "confirmed_by_utterance_id": rby,
                                  "resolved_by_conversation_id": rconv}
        elif o["kind"] == "conditional_decision":
            o["condition"], o["conditional_status"] = ct, st
    covered = {(o["conversation_id"], o["utterance_id"]) for o in outs
               if o["utterance_id"] and o["kind"] in ("decision", "action_item", "conditional_decision")}
    uts = rows(conn, f"""select u.conversation_id::text conversation_id, c.title, 'utterance' as kind, u.speaker_label || ': ' || u.text as text,
                                u.speaker_label as speaker, null::text as owner, null::date as due_on, u.id utterance_id, u.created_at at
                         from sd.utterances u join sd.conversations c on c.id = u.conversation_id
                         where u.business_id = :b and c.redacted_at is null and {cond('u.text', 'u.speaker_label')} {on_day}
                         order by u.id desc limit 200""", b=m.business_id, **pr)
    items = [o for o in outs if o["kind"] in ("decision", "action_item", "conditional_decision")
             or (o["conversation_id"], o["utterance_id"]) not in covered]
    taken = {(o["conversation_id"], o["utterance_id"]) for o in items if o["utterance_id"]}  # one hit per utterance
    items += [u for u in uts if (u["conversation_id"], u["utterance_id"]) not in taken]
    newest = max((i["at"] for i in items if i["at"]), default=None)
    ranked = []
    for i in items:
        low = " ".join(x for x in (i["text"], i.get("owner"), i.get("speaker")) if x).lower()
        hit = sum(1 for w in words if w in low) / len(words) if words else 0.0
        score = _KIND_WEIGHT.get(i["kind"], 1.0) + 4 * hit + (3 if q and q.lower() in low else 0)
        if newest and i["at"]:
            score += 0.5 * max(0.0, 1 - (newest - i["at"]).total_seconds() / (30 * 86400))
        due = i.pop("due_on")
        ranked.append({**i, "score": round(score, 3), "due": due.isoformat() if due else None})
    ranked.sort(key=lambda r: (-r["score"], -(r["at"].timestamp() if r["at"] else 0)))
    for r in ranked:
        r["at"] = r["at"].isoformat() if r["at"] else None
    return ranked[:50]


def open_actions(conn: Connection, m: Member, today: date | None = None) -> list[dict]:
    """Action items across this business's analysed meetings (always the latest analysis of each). Overdue first, then by
    due date, then undated. There is no completion tracking yet, so every listed item is open; an action cancelled with
    the decision it served (withdrawn in the same meeting) is not listed, and neither is one blocked by a conditional decision
    whose condition has not been confirmed (migration 0038): it is not a current commitment and never overdue."""
    today = today or ist_date()
    rs = rows(conn, """select o.id, o.conversation_id::text conversation_id, c.title, c.started_at, o.text, o.owner, o.owner_evidence, o.due_on,
                              o.utterance_id, o.speaker, o.due_text
                       from sd.meeting_outputs o join sd.conversations c on c.id = o.conversation_id
                       where o.business_id = :b and o.kind = 'action_item' and coalesce(o.status, 'open') = 'open'
                         and c.redacted_at is null  -- consent withdrawn: its items are no longer listed (like the follow-up detector)
                       order by o.id""", b=m.business_id)
    items = [{"id": r["id"], "text": r["text"], "owner": r["owner"], "owner_evidence": r["owner_evidence"],
              "due": r["due_on"].isoformat() if r["due_on"] else None, "due_text": r["due_text"],
              # only a stated date can be passed: a vague deadline ("next week", due_text) is never overdue
              "overdue": bool(r["due_on"] and r["due_on"] < today),
              "days_overdue": (today - r["due_on"]).days if r["due_on"] and r["due_on"] < today else 0,
              "source": {"conversation_id": r["conversation_id"], "title": r["title"], "utterance_id": r["utterance_id"],
                         "speaker": r["speaker"], "meeting_at": r["started_at"].isoformat()}} for r in rs]
    items.sort(key=lambda i: (not i["overdue"], i["due"] is None, i["due"] or "", i["id"]))
    return items

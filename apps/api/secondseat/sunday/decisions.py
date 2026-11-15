"""Pending decisions queue: the only path from a conversation to a stock or revenue change.

Rules that never bend:
* An agreed price is not a sale. A decision is executed only by an explicit human `confirm`; nothing here is automatic.
* Execution is atomic: the decision and the product rows are locked (decision first, then product), stock is checked and
  decremented with a conditional update, the sale order, order line, stock movement, decision status and audit event
  are written in one transaction, or nothing is.
* Every action carries an idempotency key, recorded on its append-only sd.decision_events row (unique per business).
  Replaying a key returns the original outcome; a second confirm with a different key is refused (409 already_applied).
* `expected_version` guards against confirming something different from what the person saw (edits bump the version).
* A decision older than STALE_AFTER, or whose product is inactive or short of stock, becomes `stale` instead of executing.
* The LLM, the transcript and the extractor never decide anything here: they only propose.
"""
from __future__ import annotations

import json
from datetime import timedelta

from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError

from ..db import one, rows, scalar
from ..errors import ApiError
from .core import Member, _order, _sell, line_total

OPEN = ("pending", "deferred", "needs_clarification")
STALE_AFTER = timedelta(hours=48)

_FIELDS = """d.id, d.kind, d.status, d.version, d.product_id, p.name product_name, p.unit, d.qty_milli, d.unit_price_paise, d.total_paise,
             d.confidence, d.uncertainty, d.question, d.evidence, d.note, d.conversation_id, d.transaction_id, d.created_at,
             du.display_name decided_by, d.decided_at, d.applied_order_id"""


def _shape(conn: Connection, r: dict, history: bool = True) -> dict:
    out = {**{k: r[k] for k in ("id", "kind", "status", "version", "confidence", "uncertainty", "question", "evidence", "note",
                                "created_at", "decided_by", "decided_at", "applied_order_id", "transaction_id")},
           "confidence": float(r["confidence"]), "conversation_id": str(r["conversation_id"]) if r["conversation_id"] else None,
           "proposal": {"product_id": r["product_id"], "product_name": r["product_name"], "unit": r["unit"], "qty_milli": r["qty_milli"],
                        "unit_price_paise": r["unit_price_paise"], "total_paise": r["total_paise"]}}
    if history:
        out["history"] = rows(conn, """select e.action, e.detail, e.at, u.display_name actor from sd.decision_events e
                                       left join ss.app_users u on u.id = e.actor where e.decision_id = :d order by e.id""", d=r["id"])
    return out


def get(conn: Connection, m: Member, did: int) -> dict:
    r = one(conn, f"""select {_FIELDS} from sd.decisions d join sd.products p on p.business_id = d.business_id and p.id = d.product_id
                      left join ss.app_users du on du.id = d.decided_by where d.business_id = :b and d.id = :d""", b=m.business_id, d=did)
    if not r:
        raise ApiError(404, "not_found", "Decision not found.")
    return _shape(conn, r)


def listing(conn: Connection, m: Member, status: str = "open") -> list[dict]:
    if status == "open":
        cond, params = "d.status = any(:s)", {"s": list(OPEN)}
    elif status == "all":
        cond, params = "true", {}
    else:
        cond, params = "d.status = :s", {"s": status}
    rs = rows(conn, f"""select {_FIELDS} from sd.decisions d join sd.products p on p.business_id = d.business_id and p.id = d.product_id
                        left join ss.app_users du on du.id = d.decided_by where d.business_id = :b and {cond}
                        order by case when d.status = any(:open) then 0 else 1 end, d.created_at desc, d.id desc limit 200""",
              b=m.business_id, open=list(OPEN), **params)
    return [_shape(conn, r) for r in rs]


def question_for(name: str, unit: str, qty_milli: int, unit_price_paise: int, total_paise: int) -> str:
    q = f"{qty_milli / 1000:g} {unit}"
    return f"Should I record this sale: {q} of {name} at ₹{unit_price_paise / 100:g}/{unit} = ₹{total_paise / 100:g}?"


def propose(conn: Connection, business_id: str, conversation_id: str | None, transaction_id: int | None, product: dict,
            qty_milli: int, unit_price_paise: int, confidence: float, uncertainty: list[str], evidence: list[dict],
            total_paise: int | None = None) -> dict | None:
    """Create or refresh the open decision for a negotiation. A transaction that was already confirmed or rejected never gets
    a new decision. Called inside the caller's transaction (no commit here)."""
    if transaction_id is not None and scalar(conn, """select 1 from sd.decisions where transaction_id = :t and status in ('confirmed', 'rejected')""",
                                             t=transaction_id):
        return None
    # An agreed total ("3 soap for ₹100") is kept exactly; the per-unit price is only its rounded description.
    total = total_paise if total_paise and _consistent(total_paise, unit_price_paise, qty_milli) else line_total(unit_price_paise, qty_milli)
    question = question_for(product["name"], product["unit"], qty_milli, unit_price_paise, total)
    cur = one(conn, """select id, version, product_id, qty_milli, unit_price_paise, total_paise from sd.decisions
                       where transaction_id = :t and status = any(:s) for update""", t=transaction_id, s=list(OPEN)) if transaction_id else None
    if cur:
        if (cur["product_id"], cur["qty_milli"], cur["unit_price_paise"], cur["total_paise"]) == (product["id"], qty_milli, unit_price_paise, total):
            conn.execute(text("""update sd.decisions set confidence = :c, uncertainty = :u, evidence = cast(:e as jsonb) where id = :d"""),
                         {"c": confidence, "u": uncertainty, "e": json.dumps(evidence), "d": cur["id"]})
            return {"id": cur["id"], "changed": False}
        # the conversation changed what is on the table: new version, so an old approval can never apply to new terms
        conn.execute(text("""update sd.decisions set version = version + 1, product_id = :p, qty_milli = :q, unit_price_paise = :pr,
                             total_paise = :t, confidence = :c, uncertainty = :u, question = :qq, evidence = cast(:e as jsonb) where id = :d"""),
                     {"p": product["id"], "q": qty_milli, "pr": unit_price_paise, "t": total, "c": confidence, "u": uncertainty,
                      "qq": question, "e": json.dumps(evidence), "d": cur["id"]})
        _event(conn, business_id, cur["id"], "updated_by_conversation", None, None,
               {"from": {"product_id": cur["product_id"], "qty_milli": cur["qty_milli"], "unit_price_paise": cur["unit_price_paise"]},
                "to": {"product_id": product["id"], "qty_milli": qty_milli, "unit_price_paise": unit_price_paise}})
        return {"id": cur["id"], "changed": True}
    did = conn.execute(text("""insert into sd.decisions(business_id, conversation_id, transaction_id, kind, product_id, qty_milli, unit_price_paise,
                               total_paise, confidence, uncertainty, question, evidence)
                               values (:b, cast(:c as uuid), :t, 'record_sale', :p, :q, :pr, :tt, :cf, :u, :qq, cast(:e as jsonb)) returning id"""),
                       {"b": business_id, "c": conversation_id, "t": transaction_id, "p": product["id"], "q": qty_milli, "pr": unit_price_paise,
                        "tt": total, "cf": confidence, "u": uncertainty, "qq": question, "e": json.dumps(evidence)}).scalar()
    _event(conn, business_id, did, "created", None, None, {"confidence": confidence, "uncertainty": uncertainty})
    return {"id": did, "changed": True}


def _consistent(total: int, unit_price: int, qty_milli: int) -> bool:
    """A stated total matches its per-unit description within the rounding of the per-unit price (≤ 1 paisa per unit)."""
    return abs(total - line_total(unit_price, qty_milli)) <= max(1, (qty_milli + 999) // 1000)


def _event(conn, business_id, did, action, actor, key, detail) -> None:
    conn.execute(text("""insert into sd.decision_events(decision_id, business_id, action, actor, idempotency_key, detail)
                         values (:d, :b, :a, cast(:u as uuid), :k, cast(:x as jsonb))"""),
                 {"d": did, "b": business_id, "a": action, "u": actor, "k": key, "x": json.dumps(detail, default=str)})


def _replay(conn: Connection, m: Member, did: int, key: str, action: str) -> dict | None:
    """The same idempotency key again: return the original outcome. The same key for a different decision or action is an error."""
    e = one(conn, "select decision_id, action from sd.decision_events where business_id = :b and idempotency_key = :k", b=m.business_id, k=key)
    if not e:
        return None
    if e["decision_id"] != did or e["action"] != action:
        raise ApiError(409, "key_reused", "This idempotency key was already used for a different action.")
    d = get(conn, m, did)
    return {"decision": d, "order": _order(conn, m, d["applied_order_id"]) if d["applied_order_id"] else None, "replayed": True}


def _lock_open(conn: Connection, m: Member, did: int, expected_version: int | None) -> dict:
    d = one(conn, "select * from sd.decisions where business_id = :b and id = :d for update", b=m.business_id, d=did)
    if not d:
        raise ApiError(404, "not_found", "Decision not found.")
    if d["status"] == "confirmed":
        raise ApiError(409, "already_applied", f"Already recorded as order #{d['applied_order_id']}.")
    if d["status"] not in OPEN:
        raise ApiError(409, "not_open", f"This decision is {d['status']}.")
    if expected_version is not None and expected_version != d["version"]:
        raise ApiError(409, "version_mismatch", "This decision changed since you looked at it. Review it again.")
    return d


def _mark_stale(conn: Connection, m: Member, d: dict, reason: str, detail: dict) -> None:
    conn.execute(text("update sd.decisions set status = 'stale', note = :n where id = :d"), {"n": reason, "d": d["id"]})
    _event(conn, m.business_id, d["id"], "stale", m.user_id, None, {"reason": reason, **detail})
    conn.commit()


def confirm(conn: Connection, m: Member, did: int, key: str, expected_version: int) -> dict:
    prior = _replay(conn, m, did, key, "confirmed")
    if prior:
        return prior
    try:
        d = _lock_open(conn, m, did, expected_version)
        if scalar(conn, "select now() - :c > :s", c=d["created_at"], s=STALE_AFTER):
            _mark_stale(conn, m, d, "older than 48 hours: review and record it again if it is still right", {})
            raise ApiError(409, "stale", "This decision is too old to record now.")
        p = one(conn, "select * from sd.products where business_id = :b and id = :p for update", b=m.business_id, p=d["product_id"])
        if not p or not p["active"]:
            _mark_stale(conn, m, d, "product is no longer available", {})
            raise ApiError(409, "stale", "The product is no longer available.")
        if p["stock_milli"] < d["qty_milli"]:
            _mark_stale(conn, m, d, "not enough stock", {"stock_milli": p["stock_milli"], "qty_milli": d["qty_milli"]})
            raise ApiError(409, "stale", f"Only {p['stock_milli'] / 1000:g} {p['unit']} of {p['name']} in stock.")
        total = d["total_paise"]
        if not _consistent(total, d["unit_price_paise"], d["qty_milli"]):
            raise ApiError(409, "invalid_total", "The decision's total does not match its quantity and price.")
        oid = conn.execute(text("""insert into sd.orders(business_id, channel, status, customer_name, total_paise, idempotency_key, decision_id, created_by)
                                   values (:b, 'counter', 'completed', 'Counter customer', :t, :k, :d, cast(:u as uuid)) returning id"""),
                           {"b": m.business_id, "t": total, "k": f"decision:{did}", "d": did, "u": m.user_id}).scalar()
        _sell(conn, m, oid, d["product_id"], d["qty_milli"], d["unit_price_paise"], total, "counter_sale")
        n = conn.execute(text("""update sd.decisions set status = 'confirmed', decided_by = cast(:u as uuid), decided_at = now(), applied_order_id = :o
                                 where id = :d and status = any(:s) and version = :v"""),
                         {"u": m.user_id, "o": oid, "d": did, "s": list(OPEN), "v": expected_version}).rowcount
        if n != 1:
            raise ApiError(409, "conflict", "The decision changed while it was being recorded.")
        if d["transaction_id"]:
            conn.execute(text("update sd.counter_transactions set state = 'COMPLETED', updated_at = now() where id = :t"), {"t": d["transaction_id"]})
        _event(conn, m.business_id, did, "confirmed", m.user_id, key,
               {"order_id": oid, "version": expected_version, "qty_milli": d["qty_milli"], "unit_price_paise": d["unit_price_paise"],
                "total_paise": total})
        conn.commit()
    except IntegrityError:
        conn.rollback()  # a concurrent identical request recorded it first
        prior = _replay(conn, m, did, key, "confirmed")
        if prior:
            return prior
        raise ApiError(409, "already_applied", "This decision was already recorded.")
    except Exception:
        conn.rollback()
        raise
    d = get(conn, m, did)
    return {"decision": d, "order": _order(conn, m, d["applied_order_id"]), "replayed": False}


def _simple(conn: Connection, m: Member, did: int, key: str, action: str, status: str, detail: dict, note: str | None = None) -> dict:
    prior = _replay(conn, m, did, key, action)
    if prior:
        return prior
    try:
        d = _lock_open(conn, m, did, None)
        conn.execute(text("""update sd.decisions set status = :s, note = coalesce(:n, note),
                             decided_by = case when :s = 'rejected' then cast(:u as uuid) else decided_by end,
                             decided_at = case when :s = 'rejected' then now() else decided_at end where id = :d"""),
                     {"s": status, "n": note, "u": m.user_id, "d": did})
        if status == "rejected" and d["transaction_id"]:
            conn.execute(text("update sd.counter_transactions set state = 'REJECTED', updated_at = now() where id = :t"), {"t": d["transaction_id"]})
        _event(conn, m.business_id, did, action, m.user_id, key, detail)
        conn.commit()
    except IntegrityError:
        conn.rollback()
        prior = _replay(conn, m, did, key, action)
        if prior:
            return prior
        raise
    except Exception:
        conn.rollback()
        raise
    return {"decision": get(conn, m, did), "order": None, "replayed": False}


def reject(conn, m, did, key, reason=None):
    return _simple(conn, m, did, key, "rejected", "rejected", {"reason": (reason or "")[:300]}, note=(reason or None))


def defer(conn, m, did, key):
    return _simple(conn, m, did, key, "deferred", "deferred", {})


def clarify(conn, m, did, key, note):
    return _simple(conn, m, did, key, "clarification_requested", "needs_clarification", {"note": note[:500]}, note=note[:500])


def edit(conn: Connection, m: Member, did: int, key: str, expected_version: int, product_id: int | None, qty_milli: int | None,
         unit_price_paise: int | None) -> dict:
    """A correction by the person: a new version, still pending. It must be confirmed separately."""
    prior = _replay(conn, m, did, key, "edited")
    if prior:
        return prior
    try:
        d = _lock_open(conn, m, did, expected_version)
        pid = product_id or d["product_id"]
        p = one(conn, "select id, name, unit, active from sd.products where business_id = :b and id = :p", b=m.business_id, p=pid)
        if not p or not p["active"]:
            raise ApiError(422, "invalid_product", "Choose an available product of this business.")
        q = qty_milli or d["qty_milli"]
        pr = unit_price_paise or d["unit_price_paise"]
        if q <= 0 or pr <= 0:
            raise ApiError(422, "invalid_request", "Quantity and price must be positive.")
        total = line_total(pr, q)
        conn.execute(text("""update sd.decisions set version = version + 1, status = 'pending', product_id = :p, qty_milli = :q,
                             unit_price_paise = :pr, total_paise = :t, confidence = 1.0, uncertainty = '{}', question = :qq,
                             note = 'corrected by the owner' where id = :d"""),
                     {"p": pid, "q": q, "pr": pr, "t": total, "qq": question_for(p["name"], p["unit"], q, pr, total), "d": did})
        _event(conn, m.business_id, did, "edited", m.user_id, key,
               {"from": {"product_id": d["product_id"], "qty_milli": d["qty_milli"], "unit_price_paise": d["unit_price_paise"], "version": d["version"]},
                "to": {"product_id": pid, "qty_milli": q, "unit_price_paise": pr, "version": d["version"] + 1}})
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return {"decision": get(conn, m, did), "order": None, "replayed": False}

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
* Lock order everywhere is negotiation row (sd.counter_transactions) → decision → product, the same order the conversation
  re-analysis uses (conversation → negotiation → decision), so a confirm racing new speech can neither deadlock nor leave
  a second open decision behind for a sale that was just recorded.
* The idempotency key is re-checked after the lock is taken, so a retry that raced its own original returns the original
  outcome instead of a 409.
* The product's list price is snapshotted whenever terms are proposed or edited; if it changed before confirmation the
  decision becomes `stale` (it never silently executes against a catalogue the person did not see).
"""
from __future__ import annotations

import json
from datetime import timedelta

from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError

from ..db import one, rows, scalar
from ..errors import ApiError
from .core import Member, _event_hook, _order, _sell, line_total

OPEN = ("pending", "deferred", "needs_clarification")
STALE_AFTER = timedelta(hours=48)

_FIELDS = """d.id, d.kind, d.status, d.version, d.product_id, p.name product_name, p.unit, d.qty_milli, d.unit_price_paise, d.total_paise,
             d.confidence, d.uncertainty, d.question, d.evidence, d.note, d.conversation_id, d.transaction_id, d.created_at,
             du.display_name decided_by, d.decided_at, d.applied_order_id,
             (d.status = any(array['pending', 'deferred', 'needs_clarification']) and now() - d.created_at > interval '48 hours') expired"""


def _shape(conn: Connection, r: dict, history: bool = True) -> dict:
    out = {**{k: r[k] for k in ("id", "kind", "status", "version", "confidence", "uncertainty", "question", "evidence", "note",
                                "created_at", "decided_by", "decided_at", "applied_order_id", "transaction_id")},
           "confidence": float(r["confidence"]), "conversation_id": str(r["conversation_id"]) if r["conversation_id"] else None,
           "proposal": {"product_id": r["product_id"], "product_name": r["product_name"], "unit": r["unit"], "qty_milli": r["qty_milli"],
                        "unit_price_paise": r["unit_price_paise"], "total_paise": r["total_paise"]}}
    # stale is visible with a reason: a stale decision carries its reason; an open one past 48 h says it can no longer be recorded
    out["stale_reason"] = r["note"] if r["status"] == "stale" else ("older than 48 hours" if r.get("expired") else None)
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


def _num(n: int, scale: int) -> str:
    """An exact decimal of an integer amount (paise → rupees, milli-units → units): never rounded, never exponent notation."""
    whole, frac = divmod(abs(int(n)), scale)
    width = len(str(scale)) - 1
    return f"{'-' if n < 0 else ''}{whole}" + (f".{frac:0{width}d}".rstrip("0") if frac else "")


def question_for(name: str, unit: str, qty_milli: int, unit_price_paise: int, total_paise: int) -> str:
    q = f"{_num(qty_milli, 1000)} {unit}"
    return f"Should I record this sale: {q} of {name} at ₹{_num(unit_price_paise, 100)}/{unit} = ₹{_num(total_paise, 100)}?"


def propose(conn: Connection, business_id: str, conversation_id: str | None, transaction_id: int | None, product: dict,
            qty_milli: int, unit_price_paise: int, confidence: float, uncertainty: list[str], evidence: list[dict],
            total_paise: int | None = None) -> dict | None:
    """Create or refresh the open decision for a negotiation. A transaction that was already confirmed or rejected never gets
    a new decision. Called inside the caller's transaction (no commit here)."""
    cur = None
    if transaction_id is not None:
        # Lock every decision of this negotiation and decide on what is committed *after* the lock: a confirm or reject that
        # was in flight when this re-analysis started is seen here, so a recorded sale never grows a second open decision.
        mine = rows(conn, """select id, status, version, product_id, qty_milli, unit_price_paise, total_paise from sd.decisions
                              where transaction_id = :t order by id for update""", t=transaction_id)
        if any(x["status"] in ("confirmed", "rejected") for x in mine):
            return None
        cur = next((x for x in mine if x["status"] in OPEN), None)
    # An agreed total ("3 soap for ₹100") is kept exactly; the per-unit price is only its rounded description.
    total = total_paise if total_paise and _consistent(total_paise, unit_price_paise, qty_milli) else line_total(unit_price_paise, qty_milli)
    question = question_for(product["name"], product["unit"], qty_milli, unit_price_paise, total)
    if cur:
        last_terms = scalar(conn, """select action from sd.decision_events where decision_id = :d
                                     and action in ('created', 'updated_by_conversation', 'edited') order by id desc limit 1""", d=cur["id"])
        if last_terms == "edited" and (cur["product_id"], cur["qty_milli"], cur["unit_price_paise"], cur["total_paise"]) != (
                product["id"], qty_milli, unit_price_paise, total):
            # The owner corrected this decision; later speech never overwrites a human correction. It is noted instead.
            note = (f"after your correction the conversation suggested {_num(qty_milli, 1000)} {product['unit']} of {product['name']} "
                    f"at ₹{_num(unit_price_paise, 100)}/{product['unit']}; your corrected terms are kept")
            conn.execute(text("""update sd.decisions set evidence = cast(:e as jsonb),
                                 uncertainty = case when :n = any(uncertainty) then uncertainty else array_append(uncertainty, :n) end
                                 where id = :d"""), {"e": json.dumps(evidence), "n": note, "d": cur["id"]})
            return {"id": cur["id"], "changed": False}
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
               {"from": {"product_id": cur["product_id"], "qty_milli": cur["qty_milli"], "unit_price_paise": cur["unit_price_paise"],
                         "total_paise": cur["total_paise"], "version": cur["version"]},
                "to": {"product_id": product["id"], "qty_milli": qty_milli, "unit_price_paise": unit_price_paise, "total_paise": total,
                       "version": cur["version"] + 1},
                "list_price_paise": _list_price(conn, business_id, product)})
        return {"id": cur["id"], "changed": True}
    did = conn.execute(text("""insert into sd.decisions(business_id, conversation_id, transaction_id, kind, product_id, qty_milli, unit_price_paise,
                               total_paise, confidence, uncertainty, question, evidence)
                               values (:b, cast(:c as uuid), :t, 'record_sale', :p, :q, :pr, :tt, :cf, :u, :qq, cast(:e as jsonb)) returning id"""),
                       {"b": business_id, "c": conversation_id, "t": transaction_id, "p": product["id"], "q": qty_milli, "pr": unit_price_paise,
                        "tt": total, "cf": confidence, "u": uncertainty, "qq": question, "e": json.dumps(evidence)}).scalar()
    _event(conn, business_id, did, "created", None, None, {"confidence": confidence, "uncertainty": uncertainty,
                                                           "list_price_paise": _list_price(conn, business_id, product)})
    _event_hook(conn, business_id, "decision_created", did)
    return {"id": did, "changed": True}


def _list_price(conn: Connection, business_id: str, product: dict) -> int | None:
    if product.get("price_paise") is not None:
        return int(product["price_paise"])
    return scalar(conn, "select price_paise from sd.products where business_id = :b and id = :p", b=business_id, p=product["id"])


def _price_snapshot(conn: Connection, did: int) -> int | None:
    """The product's list price when the current terms were proposed or edited (None for decisions made before snapshots)."""
    v = scalar(conn, """select (detail->>'list_price_paise')::int from sd.decision_events where decision_id = :d
                        and action in ('created', 'updated_by_conversation', 'edited') order by id desc limit 1""", d=did)
    return v


def _consistent(total: int, unit_price: int, qty_milli: int) -> bool:
    """A stated total matches its per-unit description within the rounding of the per-unit price (≤ 1 paisa per unit)."""
    return abs(total - line_total(unit_price, qty_milli)) <= max(1, (qty_milli + 999) // 1000)


def _event(conn, business_id, did, action, actor, key, detail) -> None:
    conn.execute(text("""insert into sd.decision_events(decision_id, business_id, action, actor, idempotency_key, detail)
                         values (:d, :b, :a, cast(:u as uuid), :k, cast(:x as jsonb))"""),
                 {"d": did, "b": business_id, "a": action, "u": actor, "k": key, "x": json.dumps(detail, default=str)})


def _replay(conn: Connection, m: Member, did: int, key: str, action: str) -> dict | None:
    """The same idempotency key again: return the original outcome. The same key for a different decision or action is an error.
    Keys are scoped to the caller's business: a key from another business is simply unknown here (never its outcome)."""
    e = one(conn, "select decision_id, action, detail from sd.decision_events where business_id = :b and idempotency_key = :k",
            b=m.business_id, k=key)
    if not e:
        return None
    if e["decision_id"] == did and action == "confirmed" and e["action"] == "stale":
        # a retried confirm whose original found the decision stale gets the same refusal, not a different error
        raise ApiError(409, "stale", f"This decision could not be recorded: {(e['detail'] or {}).get('reason', 'it is stale')}.")
    if e["decision_id"] != did or e["action"] != action:
        raise ApiError(409, "key_reused", "This idempotency key was already used for a different action.")
    d = get(conn, m, did)
    return {"decision": d, "order": _order(conn, m, d["applied_order_id"]) if d["applied_order_id"] else None, "replayed": True}


def _lock(conn: Connection, m: Member, did: int) -> dict:
    """Lock a decision in the global order: its negotiation row first (the re-analysis takes that lock before touching the
    decision), then the decision itself. transaction_id never changes, so reading it unlocked first is safe."""
    tid = scalar(conn, "select transaction_id from sd.decisions where business_id = :b and id = :d", b=m.business_id, d=did)
    if tid:
        conn.execute(text("select 1 from sd.counter_transactions where business_id = :b and id = :t for update"), {"b": m.business_id, "t": tid})
    d = one(conn, "select *, now() - created_at > :s as too_old from sd.decisions where business_id = :b and id = :d for update",
            b=m.business_id, d=did, s=STALE_AFTER)
    if not d:
        raise ApiError(404, "not_found", "Decision not found.")
    return d


def _check_open(d: dict, expected_version: int | None) -> None:
    if d["status"] == "confirmed":
        raise ApiError(409, "already_applied", f"Already recorded as order #{d['applied_order_id']}.")
    if d["status"] not in OPEN:
        extra = f" ({d['note']})" if d["status"] == "stale" and d["note"] else ""
        raise ApiError(409, "not_open", f"This decision is {d['status']}.{extra}")
    if expected_version is not None and expected_version != d["version"]:
        raise ApiError(409, "version_mismatch", "This decision changed since you looked at it. Review it again.")


def _mark_stale(conn: Connection, m: Member, d: dict, reason: str, detail: dict, key: str | None) -> None:
    """Commit the decision as stale with its reason (visible in the queue and its history). The refused request's key is kept
    on the event, so a retry of the same request gets the same refusal. Nothing else is written."""
    conn.execute(text("update sd.decisions set status = 'stale', note = :n where id = :d"), {"n": reason, "d": d["id"]})
    _event(conn, m.business_id, d["id"], "stale", m.user_id, key, {"reason": reason, "version": d["version"], **detail})
    _event_hook(conn, m.business_id, "decision_closed", d["id"])  # memory of the outcome (in the same transaction)
    conn.commit()


def _stale_reason(conn: Connection, d: dict, p: dict | None) -> tuple[str, dict] | None:
    if d["too_old"]:
        return "older than 48 hours: review and record it again if it is still right", {}
    if not p or not p["active"]:
        return "product is no longer available", {}
    snap = _price_snapshot(conn, d["id"])
    if snap is not None and snap != p["price_paise"]:
        return "the product's list price changed since this was proposed", {"list_price_was": snap, "list_price_now": p["price_paise"]}
    if p["stock_milli"] < d["qty_milli"]:
        return "not enough stock", {"stock_milli": p["stock_milli"], "qty_milli": d["qty_milli"]}
    return None


def confirm(conn: Connection, m: Member, did: int, key: str, expected_version: int, *, expected_product_id: int | None = None,
            expected_qty_milli: int | None = None, expected_unit_price_paise: int | None = None,
            expected_total_paise: int | None = None) -> dict:
    """Record the sale exactly as displayed. `expected_version` is required; the optional expected_* values bind the approval to
    the terms the person saw (any mismatch is refused and nothing changes)."""
    prior = _replay(conn, m, did, key, "confirmed")
    if prior:
        return prior
    try:
        d = _lock(conn, m, did)
        prior = _replay(conn, m, did, key, "confirmed")  # our own original may have committed while we waited for the lock
        if prior:
            conn.rollback()
            return prior
        _check_open(d, expected_version)
        shown = {"product_id": expected_product_id, "qty_milli": expected_qty_milli, "unit_price_paise": expected_unit_price_paise,
                 "total_paise": expected_total_paise}
        if any(v is not None and v != d[f] for f, v in shown.items()):
            raise ApiError(409, "terms_mismatch", "What you approved is not what this decision says. Review it again.")
        p = one(conn, "select * from sd.products where business_id = :b and id = :p for update", b=m.business_id, p=d["product_id"])
        why = _stale_reason(conn, d, p)
        if why:
            _mark_stale(conn, m, d, why[0], why[1], key)
            raise ApiError(409, "stale", f"This decision could not be recorded: {why[0]}.")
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
               {"order_id": oid, "version": expected_version, "product_id": d["product_id"], "qty_milli": d["qty_milli"],
                "unit_price_paise": d["unit_price_paise"], "total_paise": total, "list_price_paise": p["price_paise"]})
        _event_hook(conn, m.business_id, "decision_confirmed", did)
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
        d = _lock(conn, m, did)
        prior = _replay(conn, m, did, key, action)
        if prior:
            conn.rollback()
            return prior
        _check_open(d, None)
        conn.execute(text("""update sd.decisions set status = :s, note = coalesce(:n, note),
                             decided_by = case when :s = 'rejected' then cast(:u as uuid) else decided_by end,
                             decided_at = case when :s = 'rejected' then now() else decided_at end where id = :d"""),
                     {"s": status, "n": note, "u": m.user_id, "d": did})
        if status == "rejected" and d["transaction_id"]:
            conn.execute(text("update sd.counter_transactions set state = 'REJECTED', updated_at = now() where id = :t"), {"t": d["transaction_id"]})
        _event(conn, m.business_id, did, action, m.user_id, key, {**detail, "version": d["version"], "from_status": d["status"]})
        if status == "rejected":  # a closed decision: its outcome becomes memory (deferred / clarification stay open)
            _event_hook(conn, m.business_id, "decision_closed", did)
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
    """A correction by the person: a new version, still pending. It must be confirmed separately. A decision past its 48 h
    window cannot be revived by an edit: it becomes stale (with its reason), as a confirm would make it."""
    prior = _replay(conn, m, did, key, "edited")
    if prior:
        return prior
    try:
        d = _lock(conn, m, did)
        prior = _replay(conn, m, did, key, "edited")
        if prior:
            conn.rollback()
            return prior
        _check_open(d, expected_version)
        if d["too_old"]:
            _mark_stale(conn, m, d, "older than 48 hours: review and record it again if it is still right", {}, None)
            raise ApiError(409, "stale", "This decision is too old to change; record the sale again if it is still right.")
        pid = product_id or d["product_id"]
        p = one(conn, "select id, name, unit, active, price_paise from sd.products where business_id = :b and id = :p", b=m.business_id, p=pid)
        if not p or not p["active"]:
            raise ApiError(422, "invalid_product", "Choose an available product of this business.")
        q = qty_milli or d["qty_milli"]
        pr = unit_price_paise or d["unit_price_paise"]
        if q <= 0 or pr <= 0:
            raise ApiError(422, "invalid_request", "Quantity and price must be positive.")
        total = line_total(pr, q)
        if total <= 0:  # 1 g at ₹0.01/kg rounds to nothing; a zero sale would violate the total > 0 check
            raise ApiError(422, "invalid_request", "The total must be at least one paisa.")
        conn.execute(text("""update sd.decisions set version = version + 1, status = 'pending', product_id = :p, qty_milli = :q,
                             unit_price_paise = :pr, total_paise = :t, confidence = 1.0, uncertainty = '{}', question = :qq,
                             note = 'corrected by the owner' where id = :d"""),
                     {"p": pid, "q": q, "pr": pr, "t": total, "qq": question_for(p["name"], p["unit"], q, pr, total), "d": did})
        _event(conn, m.business_id, did, "edited", m.user_id, key,
               {"from": {"product_id": d["product_id"], "qty_milli": d["qty_milli"], "unit_price_paise": d["unit_price_paise"],
                         "total_paise": d["total_paise"], "version": d["version"]},
                "to": {"product_id": pid, "qty_milli": q, "unit_price_paise": pr, "total_paise": total, "version": d["version"] + 1},
                "list_price_paise": p["price_paise"]})
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return {"decision": get(conn, m, did), "order": None, "replayed": False}

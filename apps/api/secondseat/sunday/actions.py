"""Autonomous Action Engine: OBSERVE → UNDERSTAND → RECOMMEND → APPROVE → EXECUTE → VERIFY → RECORD.

Rules that never bend (docs/sunday/OPERATIONS_ENGINE.md):
* Proposals come only from deterministic detectors (proactive.py), the scheduler, or an explicit user request. The LLM is
  never involved in proposing terms or executing anything.
* Nothing executes without an owner's approval, except the scheduled daily report (a read-only computation stored as a
  report row: the "policy" approval is recorded as such in the history).
* Approval needs `expected_version`, an `idempotency_key` (unique per business, recorded on the append-only
  sd.action_events row) and the `expected_payload_hash` of the exact terms shown; any mismatch is 409 and nothing changes.
* Execution is deterministic code per kind, idempotent per action (every effect is keyed by the action id), and is
  verified by re-reading the effect in the same transaction before it commits. A failed execution rolls its effect back
  and is recorded as `failed` with a sanitised reason.
* Purchase orders are stored DRAFT documents: never sent to anyone, never a stock change. Supplier messages are drafts
  only. Stock changes only through the append-only ledger with a conditional update (never below zero).
* Lock order: action row, then product rows in id order.

The pipeline, stage by stage (docs/sunday/OPERATIONS_ENGINE.md §2):
  interpretation    proactive.py detectors / the scheduler / an explicit owner request (`request`) / a model's suggestion
                    (`propose_from_model`, validated by llm.validate_tool_call); never the model's own terms
  evidence          each proposal carries `evidence` [{type, id, label}] pointing at this business's rows
  validation        `normalise`: every id is looked up in THIS business, prices/names/units come from the database
  business decision `propose`: exact terms + `payload_hash`; new terms = new version
  approval          `approve`: owner role, expected version + hash, idempotency key, expiry, and `revalidate` (the underlying
                    condition and the terms are recomputed now; stale -> 409 `stale`, the proposal becomes `expired`)
  execution         `run`: deterministic executor per kind, effect keyed by the action id (a retry never applies twice);
                    a transient database error leaves it approved/executing for a retry (TransientExecError), a defect -> `failed`
  persisted outcome `executed` + verified result and the append-only sd.action_events history
"""
from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError

from ..db import one, rows, scalar
from ..errors import ApiError
from .core import Member, line_total
from .faults import fault

KINDS = ("purchase_order_draft", "inventory_adjustment", "daily_report", "price_flag", "supplier_message_draft", "reminder", "follow_up")
USER_KINDS = ("daily_report", "purchase_order_draft", "reminder", "inventory_adjustment", "supplier_message_draft")
OPEN = ("proposed", "approved", "executing")
IST = ZoneInfo("Asia/Kolkata")  # no DST: the same instants as UTC+05:30
TZ = "Asia/Kolkata"
DRAFT_LABEL = "DRAFT: not sent. Sunday never sends messages or orders to suppliers."


class ExecError(Exception):
    """An execution failure whose message is safe to show and store."""


class TransientExecError(Exception):
    """Execution was interrupted by a transient database error (dropped connection, failover, serialisation failure or
    deadlock). Nothing was committed by the interrupted step; the action stays approved/executing and is retried."""


_TRANSIENT_SQLSTATES = ("40001", "40P01", "57P01", "57P02", "57P03", "08000", "08001", "08003", "08004", "08006")


def _transient(e: BaseException) -> bool:
    from sqlalchemy.exc import DBAPIError, InterfaceError, OperationalError
    if isinstance(e, (OperationalError, InterfaceError)):
        return True
    if isinstance(e, DBAPIError):
        if getattr(e, "connection_invalidated", False):
            return True
        return getattr(getattr(e, "orig", None), "sqlstate", None) in _TRANSIENT_SQLSTATES
    return False


def payload_hash(kind: str, payload: dict) -> str:
    return hashlib.sha256(json.dumps({"kind": kind, "payload": payload}, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False).encode()).hexdigest()


def _ts(v) -> datetime | None:
    """An aware datetime. A naive value (from JSON "2026-11-20T09:00:00" or a parsed datetime) is IST wall-clock time."""
    if v is None:
        return None
    if isinstance(v, datetime):
        return v if v.tzinfo else v.replace(tzinfo=IST)
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        raise ApiError(422, "invalid_request", "Use an ISO date-time such as 2026-11-20T09:00:00+05:30.") from None
    return d if d.tzinfo else d.replace(tzinfo=IST)


# ───────────── payload validation (exact terms, every id checked against this business) ─────────────

def _product(conn: Connection, business_id: str, pid, active: bool = True) -> dict:
    if not isinstance(pid, int) or isinstance(pid, bool):
        raise ApiError(422, "invalid_request", "product_id must be an integer.")
    p = one(conn, """select id, name, unit, price_paise, stock_milli, low_stock_milli, active, supplier_id from sd.products
                     where business_id = :b and id = :p""", b=business_id, p=pid)
    if not p:
        raise ApiError(404, "not_found", "Product not found.")
    if active and not p["active"]:
        raise ApiError(422, "invalid_product", f"{p['name']} is not active.")
    return p


def _supplier(conn: Connection, business_id: str, sid) -> dict | None:
    if sid is None:
        return None
    if not isinstance(sid, int) or isinstance(sid, bool):
        raise ApiError(422, "invalid_request", "supplier_id must be an integer.")
    s = one(conn, "select id, name, synthetic from sd.suppliers where business_id = :b and id = :s", b=business_id, s=sid)
    if not s:
        raise ApiError(404, "not_found", "Supplier not found.")
    return s


def _po_lines(conn: Connection, business_id: str, lines) -> tuple[list[dict], int]:
    if not isinstance(lines, list) or not 1 <= len(lines) <= 50:
        raise ApiError(422, "invalid_request", "A purchase order needs 1 to 50 lines.")
    merged: dict[int, int] = {}
    for ln in lines:
        q = ln.get("qty_milli") if isinstance(ln, dict) else None
        if not isinstance(q, int) or isinstance(q, bool) or not 0 < q <= 100_000_000:
            raise ApiError(422, "invalid_request", "Each line needs a positive qty_milli.")
        pid = ln.get("product_id")
        _product(conn, business_id, pid, active=False)
        merged[pid] = merged.get(pid, 0) + q
    out = []
    for pid in sorted(merged):
        p = _product(conn, business_id, pid, active=False)
        out.append({"product_id": pid, "name": p["name"], "unit": p["unit"], "qty_milli": merged[pid],
                    "est_unit_price_paise": p["price_paise"], "est_line_paise": line_total(p["price_paise"], merged[pid])})
    return out, sum(x["est_line_paise"] for x in out)


def normalise(conn: Connection, business_id: str, kind: str, params: dict) -> tuple[dict, str, str, list[dict], datetime | None]:
    """Validate and expand a request into exact terms. Returns (payload, title, rationale, evidence, due_at)."""
    if kind == "purchase_order_draft":
        from . import analytics as AN
        filled = not params.get("lines")
        if filled:  # no lines given: fill from the deterministic low-stock reorder rule
            from . import proactive as P
            sug = P._low_stock(conn, business_id, P.settings(conn, business_id))
            params = {**params, "lines": [{"product_id": f["product"]["id"], "qty_milli": f["qty"]} for f in sug if f["qty"] > 0][:50]}
            if not params["lines"]:
                raise ApiError(422, "nothing_to_reorder", "No product is below its reorder rule right now; add lines yourself.")
        lines, total = _po_lines(conn, business_id, params.get("lines"))
        # Every line carries the shared reorder calculation for its product, computed HERE from the database (never taken
        # from the request): the inputs, the rule and the suggested quantity. A requested quantity is kept as asked;
        # qty_source says whether it is the rule's suggestion or the owner's own figure.
        plan = {r["product_id"]: r["reorder"] for r in AN.reorder_plan(conn, business_id)}
        for x in lines:
            calc = plan.get(x["product_id"])
            x["reorder"] = calc
            x["qty_source"] = "reorder_rule" if calc and calc["suggested_qty_milli"] == x["qty_milli"] else "requested"
        sup = _supplier(conn, business_id, params.get("supplier_id"))
        payload = {"supplier_id": sup["id"] if sup else None, "supplier_name": sup["name"] if sup else None, "lines": lines,
                   "est_total_paise": total, "note": (params.get("note") or "")[:500], "draft_only": True}
        title = f"Draft purchase order: {', '.join(x['name'] for x in lines[:3])}{'…' if len(lines) > 3 else ''}"[:200]
        why = " ".join(f"{x['name']}: {x['reorder']['explanation']}" for x in lines if x["reorder"] and x["qty_source"] == "reorder_rule")
        rationale = ("Filled from the reorder rule. " if filled else "Requested by the owner. ") +             "A stored draft only: nothing is sent and stock does not change." + (f" {why}" if why else "")
        return payload, title, rationale[:2000], [{"type": "product", "id": x["product_id"], "label": x["name"]} for x in lines], None
    if kind == "inventory_adjustment":
        p = _product(conn, business_id, params.get("product_id"), active=False)
        d = params.get("delta_milli")
        if not isinstance(d, int) or isinstance(d, bool) or d == 0 or abs(d) > 100_000_000:
            raise ApiError(422, "invalid_request", "delta_milli must be a non-zero integer.")
        reason = (params.get("reason") or "").strip()
        if len(reason) < 3:
            raise ApiError(422, "invalid_request", "An adjustment needs a reason.")
        payload = {"product_id": p["id"], "name": p["name"], "unit": p["unit"], "delta_milli": d, "reason": reason[:200]}
        return payload, f"Adjust stock of {p['name']} by {d / 1000:+g} {p['unit']}"[:200], reason[:200], \
            [{"type": "product", "id": p["id"], "label": p["name"]}], None
    if kind == "daily_report":
        raw = params.get("date")
        try:
            d = date.fromisoformat(raw) if raw else datetime.now(IST).date()
        except (TypeError, ValueError):
            raise ApiError(422, "invalid_request", "date must be YYYY-MM-DD.") from None
        if d > datetime.now(IST).date() or d < datetime.now(IST).date() - timedelta(days=366):
            raise ApiError(422, "invalid_request", "Choose a date within the last year.")
        return {"date": d.isoformat(), "timezone": TZ}, f"Daily report for {d.isoformat()}", "Computed from recorded orders, stock and decisions.", [], None
    if kind in ("reminder", "follow_up"):
        txt = (params.get("text") or "").strip()
        if not 1 <= len(txt) <= 500:
            raise ApiError(422, "invalid_request", "A reminder needs text (up to 500 characters).")
        due = _ts(params.get("due_at")) or datetime.now(timezone.utc)
        if due > datetime.now(timezone.utc) + timedelta(days=366):
            raise ApiError(422, "invalid_request", "A reminder must be due within a year.")
        payload = {"text": txt, "due_at": due.astimezone(timezone.utc).isoformat()}
        for k in ("owner", "source"):
            if params.get(k) is not None:
                payload[k] = params[k]
        return payload, f"{'Reminder' if kind == 'reminder' else 'Follow up'}: {txt}"[:200], params.get("rationale") or "Requested by the owner.", \
            params.get("evidence") or [], due
    if kind == "supplier_message_draft":
        sup = _supplier(conn, business_id, params.get("supplier_id"))
        if not sup:
            raise ApiError(422, "invalid_request", "Choose a supplier.")
        lines, total = _po_lines(conn, business_id, params.get("lines"))
        body = "\n".join(f"- {x['name']}: {x['qty_milli'] / 1000:g} {x['unit']}" for x in lines)
        draft = f"Hello {sup['name']},\nPlease share availability and price for:\n{body}\nThank you."
        payload = {"supplier_id": sup["id"], "supplier_name": sup["name"], "lines": lines, "draft_text": draft, "draft_only": True}
        return payload, f"Draft message to {sup['name']}"[:200], "A text draft only: Sunday never sends it.", \
            [{"type": "supplier", "id": sup["id"], "label": sup["name"]}], None
    if kind == "price_flag":
        return params, params.get("title", "Price flag"), params.get("rationale", ""), params.get("evidence", []), None
    raise ApiError(422, "invalid_request", "Unknown action kind.")


# ───────────── events / shaping ─────────────

def _event(conn: Connection, business_id: str, aid: int, event: str, actor: str | None, label: str, key: str | None, detail: dict) -> None:
    conn.execute(text("""insert into sd.action_events(action_id, business_id, event, actor, actor_label, idempotency_key, detail)
                         values (:a, :b, :e, cast(:u as uuid), :l, :k, cast(:d as jsonb))"""),
                 {"a": aid, "b": business_id, "e": event, "u": actor, "l": label, "k": key, "d": json.dumps(detail, default=str)})


_COLS = """a.id, a.kind, a.status, a.title, a.rationale, a.evidence, a.payload, a.payload_hash, a.version, a.source, a.detector,
           a.created_by, au.display_name approved_by, a.approved_at, a.result, a.verified, a.error, a.due_at, a.expires_at,
           a.executed_at, a.created_at, a.updated_at"""


def _get(conn: Connection, business_id: str, aid: int, events: bool = True) -> dict:
    r = one(conn, f"""select {_COLS} from sd.actions a left join ss.app_users au on au.id = a.approved_by
                      where a.business_id = :b and a.id = :a""", b=business_id, a=aid)
    if not r:
        raise ApiError(404, "not_found", "Action not found.")
    if r["created_by"] != "sunday":
        r["created_by"] = "user"
    if events:
        r["events"] = rows(conn, """select e.event, e.actor_label, u.display_name actor, e.detail, e.at from sd.action_events e
                                    left join ss.app_users u on u.id = e.actor where e.business_id = :b and e.action_id = :a order by e.id""",
                           b=business_id, a=aid)
    return r


def get(conn: Connection, m: Member, aid: int) -> dict:
    return _get(conn, m.business_id, aid)


def listing(conn: Connection, m: Member, status: str = "open") -> list[dict]:
    if status == "open":
        cond, p = "a.status = any(:s)", {"s": list(OPEN)}
    elif status == "all":
        cond, p = "true", {}
    else:
        cond, p = "a.status = :s", {"s": status}
    return rows(conn, f"""select {_COLS} from sd.actions a left join ss.app_users au on au.id = a.approved_by
                          where a.business_id = :b and {cond} order by a.created_at desc, a.id desc limit 200""", b=m.business_id, **p)


# ───────────── propose ─────────────

def propose(conn: Connection, business_id: str, kind: str, title: str, rationale: str, evidence: list[dict], payload: dict, *,
            source: str = "detector", detector: str | None = None, dedupe_key: str | None = None, created_by: str = "sunday",
            due_at: datetime | None = None, ttl_hours: int | None = None, key: str | None = None,
            quiet_after_close_hours: int | None = None) -> dict:
    """Create a proposal, or refresh the open one with the same dedupe key (new terms → new version and hash, so an approval
    of the old terms can never apply). No commit."""
    if kind not in KINDS:
        raise ValueError(kind)
    from ..config import get_settings
    ttl = ttl_hours if ttl_hours is not None else get_settings().sunday_proposal_ttl_hours
    h = payload_hash(kind, payload)
    if dedupe_key:
        conn.execute(text("select pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"sd.actions:{business_id}:{dedupe_key}"})
        cur = one(conn, """select id, payload_hash, status, version from sd.actions where business_id = :b and dedupe_key = :d
                           and status = any(:s) for update""", b=business_id, d=dedupe_key, s=list(OPEN))
        if cur:
            if cur["payload_hash"] == h or cur["status"] != "proposed":
                conn.execute(text("update sd.actions set evidence = cast(:e as jsonb), updated_at = now() where id = :a and status = 'proposed'"),
                             {"e": json.dumps(evidence, default=str), "a": cur["id"]})
                return {"id": cur["id"], "created": False, "updated": False}
            conn.execute(text("""update sd.actions set payload = cast(:p as jsonb), payload_hash = :h, version = version + 1, title = :t,
                                 rationale = :r, evidence = cast(:e as jsonb), updated_at = now(),
                                 expires_at = now() + make_interval(hours => :ttl) where id = :a"""),
                         {"p": json.dumps(payload, default=str), "h": h, "t": title[:200], "r": rationale[:2000],
                          "e": json.dumps(evidence, default=str), "a": cur["id"], "ttl": ttl})
            _event(conn, business_id, cur["id"], "updated", None, "sunday", None,
                   {"from_version": cur["version"], "to_version": cur["version"] + 1, "payload_hash": h})
            return {"id": cur["id"], "created": False, "updated": True}
        if quiet_after_close_hours:
            # the owner rejected/cancelled (or Sunday executed) this recently: do not nag again inside the quiet window
            closed = scalar(conn, """select id from sd.actions where business_id = :b and dedupe_key = :d and status <> all(:s)
                                     and updated_at > now() - make_interval(hours => :h) order by id desc limit 1""",
                            b=business_id, d=dedupe_key, s=list(OPEN), h=quiet_after_close_hours)
            if closed:
                return {"id": closed, "created": False, "updated": False}
    aid = conn.execute(text("""insert into sd.actions(business_id, kind, title, rationale, evidence, payload, payload_hash, source, detector,
                               dedupe_key, created_by, due_at, expires_at)
                               values (:b, :k, :t, :r, cast(:e as jsonb), cast(:p as jsonb), :h, :s, :det, :d, :c, :due,
                                       now() + make_interval(hours => :ttl)) returning id"""),
                       {"b": business_id, "k": kind, "t": title[:200], "r": rationale[:2000], "e": json.dumps(evidence, default=str),
                        "p": json.dumps(payload, default=str), "h": h, "s": source, "det": detector, "d": dedupe_key, "c": created_by,
                        "due": due_at, "ttl": ttl}).scalar()
    _event(conn, business_id, aid, "proposed", None if created_by == "sunday" else created_by,
           "sunday" if created_by == "sunday" else "user", key, {"payload_hash": h, "source": source, "detector": detector})
    return {"id": aid, "created": True, "updated": False}


def request(conn: Connection, m: Member, kind: str, params: dict, key: str) -> dict:
    """An explicit user request becomes a proposal (it still needs the owner's approval to execute). Replaying the key
    returns the same proposal."""
    if kind not in USER_KINDS:
        raise ApiError(422, "invalid_request", "This kind of action cannot be requested directly.")
    prior = one(conn, "select action_id, event from sd.action_events where business_id = :b and idempotency_key = :k", b=m.business_id, k=key)
    if prior:
        if prior["event"] != "proposed" or scalar(conn, "select kind from sd.actions where id = :a", a=prior["action_id"]) != kind:
            raise ApiError(409, "key_reused", "This idempotency key was already used for a different action.")
        return {"action": _get(conn, m.business_id, prior["action_id"]), "replayed": True}
    try:
        payload, title, rationale, evidence, due = normalise(conn, m.business_id, kind, params)
        res = propose(conn, m.business_id, kind, title, rationale, evidence, payload, source="user", created_by=m.user_id,
                      due_at=due, key=key)
        conn.commit()
    except IntegrityError:
        conn.rollback()
        prior = scalar(conn, "select action_id from sd.action_events where business_id = :b and idempotency_key = :k", b=m.business_id, k=key)
        if not prior:
            raise
        return {"action": _get(conn, m.business_id, prior), "replayed": True}
    except Exception:
        conn.rollback()
        raise
    return {"action": _get(conn, m.business_id, res["id"]), "replayed": False}


# ───────────── approve / reject / cancel ─────────────

def _replay(conn: Connection, m: Member, aid: int, key: str, event: str) -> dict | None:
    e = one(conn, "select action_id, event from sd.action_events where business_id = :b and idempotency_key = :k", b=m.business_id, k=key)
    if not e:
        return None
    if e["action_id"] != aid or e["event"] != event:
        raise ApiError(409, "key_reused", "This idempotency key was already used for a different action.")
    return {"action": _get(conn, m.business_id, aid), "replayed": True}


def _lock(conn: Connection, business_id: str, aid: int) -> dict:
    a = one(conn, """select *, (expires_at is not null and expires_at < now()) as too_old from sd.actions
                     where business_id = :b and id = :a for update""", b=business_id, a=aid)
    if not a:
        raise ApiError(404, "not_found", "Action not found.")
    return a


def _expire(conn: Connection, a: dict, reason: str | None = None) -> None:
    conn.execute(text("update sd.actions set status = 'expired', updated_at = now() where id = :a and status = 'proposed'"), {"a": a["id"]})
    _event(conn, a["business_id"], a["id"], "expired", None, "sunday", None,
           {"version": a["version"], **({"reason": reason[:300], "stale": True} if reason else {})})


def _params_from(kind: str, p: dict) -> dict:
    """The request that would produce these terms (so `normalise` can recompute them from today's data)."""
    lines = [{"product_id": x.get("product_id"), "qty_milli": x.get("qty_milli")} for x in (p.get("lines") or [])]
    if kind == "purchase_order_draft":
        return {"supplier_id": p.get("supplier_id"), "lines": lines, "note": p.get("note") or ""}
    if kind == "supplier_message_draft":
        return {"supplier_id": p.get("supplier_id"), "lines": lines}
    if kind == "inventory_adjustment":
        return {"product_id": p.get("product_id"), "delta_milli": p.get("delta_milli"), "reason": p.get("reason")}
    if kind == "daily_report":
        return {"date": p.get("date")}
    if kind in ("reminder", "follow_up"):
        return {k: p[k] for k in ("text", "due_at", "owner", "source") if k in p}
    return dict(p)


def revalidate(conn: Connection, business_id: str, a: dict) -> str | None:
    """Re-check, at approval time, that the reason for a proposal still holds and that its exact terms are still what today's
    data gives. Returns why it is stale, or None. Read-only.
    * detector proposals: the detector's condition is evaluated again for that subject (low stock still below the shared
      reorder rule with the same quantity; the price deviation still there with the same prices; the meeting action item
      still open and overdue);
    * every user-requestable kind: `normalise` recomputes the terms (ids must still exist in this business; names, units,
      list prices and supplier are re-read) and the hash must be identical."""
    from . import proactive as P
    kind, p, det = a["kind"], a["payload"] or {}, a.get("detector")
    try:
        if det == "low_stock" and kind == "purchase_order_draft":
            pid = (p.get("lines") or [{}])[0].get("product_id")
            f = next((f for f in P._low_stock(conn, business_id, P.settings(conn, business_id)) if f["product"]["id"] == pid), None)
            if f is None or f["qty"] <= 0:
                return "the product is no longer below its reorder level"
            params = {"supplier_id": f["product"]["supplier_id"], "lines": [{"product_id": pid, "qty_milli": f["qty"]}],
                      "note": p.get("note") or ""}
        elif det == "price_anomaly" and kind == "price_flag":
            f = next((f for f in P._price_anomaly(conn, business_id, P.settings(conn, business_id))
                      if f["decision"]["id"] == p.get("decision_id")), None)
            if f is None:
                return "the flagged price no longer deviates from the list price (or the decision was rejected or superseded)"
            d = f["decision"]
            now = {"decision_id": d["id"], "product_id": d["product_id"], "product_name": d["name"],
                   "agreed_unit_price_paise": d["unit_price_paise"], "list_price_paise": f["list_price"], "deviation_pct": f["deviation"]}
            return None if payload_hash(kind, now) == a["payload_hash"] else "the prices behind this flag changed"
        elif det == "follow_up" and kind == "follow_up":
            if a.get("dedupe_key") not in {f["key"] for f in P._follow_ups(conn, business_id, P.settings(conn, business_id))}:
                return "the meeting action item is no longer open and overdue"
            return None
        elif kind not in USER_KINDS:
            return None
        else:
            params = _params_from(kind, p)
        payload = normalise(conn, business_id, kind, params)[0]
    except ApiError as e:
        d = e.detail if isinstance(e.detail, dict) else {}
        return str(d.get("message") or "its terms are no longer valid").rstrip(".")[:200]
    if payload_hash(kind, payload) != a["payload_hash"]:
        return "its terms no longer match the current records (prices, names, quantities or supplier changed)"
    return None


def approve(conn: Connection, m: Member, aid: int, key: str, expected_version: int, expected_payload_hash: str) -> dict:
    prior = _replay(conn, m, aid, key, "approved")
    if prior:
        return prior
    try:
        a = _lock(conn, m.business_id, aid)
        prior = _replay(conn, m, aid, key, "approved")  # our own original may have committed while we waited
        if prior:
            conn.rollback()
            return prior
        if a["status"] != "proposed":
            raise ApiError(409, "not_open", f"This action is {a['status']}.")
        if a["too_old"]:
            _expire(conn, a)
            conn.commit()
            raise ApiError(409, "expired", "This proposal expired. Ask Sunday to look again.")
        if expected_version != a["version"]:
            raise ApiError(409, "version_mismatch", "This proposal changed since you looked at it. Review it again.")
        if expected_payload_hash != a["payload_hash"] or payload_hash(a["kind"], a["payload"]) != a["payload_hash"]:
            raise ApiError(409, "terms_mismatch", "What you approved is not what this proposal says. Review it again.")
        stale = revalidate(conn, m.business_id, a)
        if stale:  # never approve terms computed from data that has changed since: the owner must look again
            _expire(conn, a, stale)
            conn.commit()
            raise ApiError(409, "stale", f"This proposal is out of date: {stale}. Ask Sunday to look again.")
        n = conn.execute(text("""update sd.actions set status = 'approved', approved_by = cast(:u as uuid), approved_at = now(), updated_at = now()
                                 where id = :a and status = 'proposed' and version = :v and payload_hash = :h"""),
                         {"u": m.user_id, "a": aid, "v": expected_version, "h": expected_payload_hash}).rowcount
        if n != 1:
            raise ApiError(409, "conflict", "The proposal changed while it was being approved.")
        _event(conn, m.business_id, aid, "approved", m.user_id, "user", key, {"version": expected_version, "payload_hash": expected_payload_hash})
        due = a["due_at"]
        if due and due > datetime.now(timezone.utc):
            from . import jobs
            jobs.enqueue(conn, "action.execute", m.business_id, {"action_id": aid}, dedupe_key=f"action.execute:{aid}",
                         delay_s=(due - datetime.now(timezone.utc)).total_seconds())
        conn.commit()
    except IntegrityError:
        conn.rollback()
        prior = _replay(conn, m, aid, key, "approved")
        if prior:
            return prior
        raise ApiError(409, "conflict", "This action was already approved.")
    except Exception:
        conn.rollback()
        raise
    if not due or due <= datetime.now(timezone.utc):
        try:
            run(conn, m.business_id, aid)
        except TransientExecError:
            # the approval is committed; execution is handed to the worker (the actions sweep also picks it up)
            try:
                conn.rollback()
                from . import jobs
                jobs.enqueue(conn, "action.execute", m.business_id, {"action_id": aid}, dedupe_key=f"action.execute:{aid}")
                conn.commit()
            except Exception:  # noqa: BLE001
                try:
                    conn.rollback()
                except Exception:  # noqa: BLE001
                    pass
    return {"action": _get(conn, m.business_id, aid), "replayed": False}


def _close(conn: Connection, m: Member, aid: int, key: str, event: str, status: str, allowed: tuple, reason: str | None) -> dict:
    prior = _replay(conn, m, aid, key, event)
    if prior:
        return prior
    try:
        a = _lock(conn, m.business_id, aid)
        prior = _replay(conn, m, aid, key, event)
        if prior:
            conn.rollback()
            return prior
        if a["status"] not in allowed:
            raise ApiError(409, "not_open", f"This action is {a['status']}.")
        conn.execute(text("update sd.actions set status = :s, updated_at = now() where id = :a"), {"s": status, "a": aid})
        _event(conn, m.business_id, aid, event, m.user_id, "user", key, {"from_status": a["status"], "reason": (reason or "")[:300]})
        conn.commit()
    except IntegrityError:
        conn.rollback()
        prior = _replay(conn, m, aid, key, event)
        if prior:
            return prior
        raise
    except Exception:
        conn.rollback()
        raise
    return {"action": _get(conn, m.business_id, aid), "replayed": False}


def reject(conn, m, aid, key, reason=None):
    return _close(conn, m, aid, key, "rejected", "rejected", ("proposed",), reason)


def cancel(conn, m, aid, key, reason=None):
    return _close(conn, m, aid, key, "cancelled", "cancelled", ("proposed", "approved"), reason)


def expire_stale(conn: Connection) -> int:
    """Proposals past their expiry become `expired` (with a history event). No commit."""
    from ..db import acting_for, business_ids
    n = 0
    for b in business_ids(conn):  # row-level security (0029): one business at a time
        with acting_for(conn, b):
            for a in rows(conn, """select id, business_id, version from sd.actions where business_id = :b and status = 'proposed'
                                   and expires_at < now() order by id for update skip locked limit 500""", b=b):
                _expire(conn, a)
                n += 1
    return n


# ───────────── execute → verify → record ─────────────

def run(conn: Connection, business_id: str, aid: int) -> dict:
    """Execute an approved action (idempotent; safe to retry or to run from several workers). Manages its own transactions."""
    try:
        a = _lock(conn, business_id, aid)
        if a["status"] not in ("approved", "executing"):
            conn.rollback()
            return {"status": a["status"], "ran": False}
        if a["due_at"] and a["due_at"] > datetime.now(timezone.utc):
            conn.rollback()
            return {"status": a["status"], "ran": False, "reason": "not due"}
        if a["status"] == "approved":
            conn.execute(text("update sd.actions set status = 'executing', updated_at = now() where id = :a"), {"a": aid})
            _event(conn, business_id, aid, "executing", None, "worker", None, {"version": a["version"]})
            conn.commit()
            a = _lock(conn, business_id, aid)
            if a["status"] != "executing":
                conn.rollback()
                return {"status": a["status"], "ran": False}
        result = EXECUTORS[a["kind"]](conn, business_id, a)
        fault("mid_write")
        ok, check = VERIFIERS[a["kind"]](conn, business_id, a, result)
        if not ok:
            raise ExecError(f"verification failed: {check}")
        conn.execute(text("""update sd.actions set status = 'executed', result = cast(:r as jsonb), verified = true, executed_at = now(),
                             error = null, updated_at = now() where id = :a and status = 'executing'"""),
                     {"r": json.dumps(result, default=str), "a": aid})
        _event(conn, business_id, aid, "executed", None, "worker", None, {"result": result})
        _event(conn, business_id, aid, "verified", None, "worker", None, {"verified": True, "check": check})
        fault("commit")
        conn.commit()
        return {"status": "executed", "ran": True, "result": result}
    except ApiError:
        conn.rollback()
        raise
    except Exception as e:  # noqa: BLE001
        try:
            conn.rollback()
        except Exception:  # noqa: BLE001 - a dead connection: the server rolled the transaction back already
            if _transient(e):
                raise TransientExecError("transient database error during execution; it will be retried") from None
            raise
        if _transient(e):  # nothing of this step committed: leave the action approved/executing for a retry
            from ..request_safety import safe_summary
            raise TransientExecError(f"transient database error during execution ({safe_summary(e)[:120]}); it will be retried") from None
        msg = str(e)[:300] if isinstance(e, ExecError) else f"{type(e).__name__}: execution error"
        a = one(conn, "select status, version from sd.actions where business_id = :b and id = :a for update", b=business_id, a=aid)
        if a and a["status"] in ("approved", "executing"):
            conn.execute(text("""update sd.actions set status = 'failed', verified = false, error = :e, updated_at = now() where id = :a"""),
                         {"e": msg, "a": aid})
            _event(conn, business_id, aid, "failed", None, "worker", None, {"error": msg, "verified": False})
        conn.commit()
        return {"status": "failed", "ran": True, "error": msg}


def mark_failed(conn: Connection, business_id: str, aid: int, msg: str) -> None:
    """Record a terminal execution failure (e.g. transient errors on every attempt). Commits."""
    try:
        conn.rollback()
        a = one(conn, "select status from sd.actions where business_id = :b and id = :a for update", b=business_id, a=aid)
        if a and a["status"] in ("approved", "executing"):
            conn.execute(text("update sd.actions set status = 'failed', verified = false, error = :e, updated_at = now() where id = :a"),
                         {"e": msg[:500], "a": aid})
            _event(conn, business_id, aid, "failed", None, "worker", None, {"error": msg[:300], "verified": False, "dead_lettered": True})
        conn.commit()
    except Exception:  # noqa: BLE001 - the database is still unreachable: the sweep will find it executing
        try:
            conn.rollback()
        except Exception:  # noqa: BLE001
            pass


def _exec_po(conn: Connection, b: str, a: dict) -> dict:
    p = a["payload"]
    existing = one(conn, "select id from sd.purchase_orders where business_id = :b and action_id = :a", b=b, a=a["id"])
    if existing:
        return {"purchase_order_id": existing["id"], "status": "draft", "sent": False, "label": DRAFT_LABEL}
    if p.get("supplier_id") is not None:
        _supplier(conn, b, p["supplier_id"])
    for ln in p["lines"]:
        _product(conn, b, ln["product_id"], active=False)
    poid = conn.execute(text("""insert into sd.purchase_orders(business_id, action_id, supplier_id, note, total_paise)
                                values (:b, :a, :s, :n, :t) returning id"""),
                        {"b": b, "a": a["id"], "s": p.get("supplier_id"), "n": ("DRAFT: not sent to any supplier. " + (p.get("note") or ""))[:1000],
                         "t": p["est_total_paise"]}).scalar()
    for ln in p["lines"]:
        conn.execute(text("""insert into sd.purchase_order_lines(purchase_order_id, business_id, product_id, qty_milli, est_unit_price_paise, line_paise)
                             values (:o, :b, :p, :q, :u, :l)"""),
                     {"o": poid, "b": b, "p": ln["product_id"], "q": ln["qty_milli"], "u": ln["est_unit_price_paise"], "l": ln["est_line_paise"]})
    return {"purchase_order_id": poid, "status": "draft", "sent": False, "label": DRAFT_LABEL}


def _verify_po(conn, b, a, r):
    po = one(conn, "select id, total_paise from sd.purchase_orders where business_id = :b and action_id = :a", b=b, a=a["id"])
    n = scalar(conn, "select count(*) from sd.purchase_order_lines where business_id = :b and purchase_order_id = :o", b=b, o=po["id"]) if po else 0
    moved = scalar(conn, "select count(*) from sd.inventory_movements where business_id = :b and ref = :r", b=b, r=f"action:{a['id']}")
    ok = bool(po) and n == len(a["payload"]["lines"]) and moved == 0
    return ok, {"purchase_order": bool(po), "lines": n, "stock_movements": moved}


def _exec_adjust(conn: Connection, b: str, a: dict) -> dict:
    p = a["payload"]
    ref = f"action:{a['id']}"
    prod = _product(conn, b, p["product_id"], active=False)
    prod = one(conn, "select id, stock_milli from sd.products where business_id = :b and id = :p for update", b=b, p=prod["id"])
    mv = one(conn, "select id, delta_milli from sd.inventory_movements where business_id = :b and ref = :r", b=b, r=ref)
    if mv:  # already applied (a retry): never twice
        return {"product_id": prod["id"], "movement_id": mv["id"], "delta_milli": mv["delta_milli"], "stock_after_milli": prod["stock_milli"],
                "stock_before_milli": prod["stock_milli"] - mv["delta_milli"]}
    n = conn.execute(text("""update sd.products set stock_milli = stock_milli + :d, updated_at = now()
                             where business_id = :b and id = :p and stock_milli + :d >= 0"""), {"d": p["delta_milli"], "b": b, "p": prod["id"]}).rowcount
    if n != 1:
        raise ExecError(f"stock cannot go below zero (stock {prod['stock_milli'] / 1000:g}, change {p['delta_milli'] / 1000:+g})")
    mid = conn.execute(text("""insert into sd.inventory_movements(business_id, product_id, delta_milli, reason, ref, actor)
                               values (:b, :p, :d, 'adjustment', :r, :u) returning id"""),
                       {"b": b, "p": prod["id"], "d": p["delta_milli"], "r": ref, "u": a["approved_by"]}).scalar()
    return {"product_id": prod["id"], "movement_id": mid, "delta_milli": p["delta_milli"], "stock_before_milli": prod["stock_milli"],
            "stock_after_milli": prod["stock_milli"] + p["delta_milli"], "reason": p["reason"]}


def _verify_adjust(conn, b, a, r):
    mv = one(conn, "select delta_milli from sd.inventory_movements where business_id = :b and ref = :r", b=b, r=f"action:{a['id']}")
    st = scalar(conn, "select stock_milli from sd.products where business_id = :b and id = :p", b=b, p=r["product_id"])
    ok = bool(mv) and mv["delta_milli"] == a["payload"]["delta_milli"] and st == r["stock_after_milli"] and st >= 0
    return ok, {"ledger_row": bool(mv), "stock_milli": st, "expected_stock_milli": r["stock_after_milli"]}


def daily_report_data(conn: Connection, b: str, d: date) -> dict:
    """Every figure is SQL over recorded data for one IST day."""
    tot = one(conn, f"""select count(*)::int orders, coalesce(sum(total_paise), 0)::bigint revenue_paise,
                               count(*) filter (where channel = 'counter')::int counter_orders,
                               count(*) filter (where channel = 'storefront')::int storefront_orders
                        from sd.orders where business_id = :b and status = 'completed' and (created_at at time zone '{TZ}')::date = :d""", b=b, d=d)
    trail = scalar(conn, f"""select coalesce(sum(total_paise), 0)::bigint from sd.orders where business_id = :b and status = 'completed'
                             and (created_at at time zone '{TZ}')::date between :d0 and :d1""", b=b, d0=d - timedelta(days=7), d1=d - timedelta(days=1))
    top = rows(conn, f"""select i.product_id, p.name, p.unit, sum(i.qty_milli)::bigint qty_milli, sum(i.line_paise)::bigint revenue_paise
                         from sd.order_items i join sd.orders o on o.id = i.order_id
                         join sd.products p on p.business_id = i.business_id and p.id = i.product_id
                         where i.business_id = :b and o.status = 'completed' and (o.created_at at time zone '{TZ}')::date = :d
                         group by 1, 2, 3 order by revenue_paise desc, i.product_id limit 5""", b=b, d=d)
    low = rows(conn, """select id product_id, name, unit, stock_milli, low_stock_milli from sd.products where business_id = :b and active
                        and stock_milli <= low_stock_milli order by name limit 20""", b=b)
    mv = one(conn, f"""select coalesce(sum(-delta_milli) filter (where reason in ('storefront_order', 'counter_sale')), 0)::bigint sold_milli,
                              coalesce(sum(delta_milli) filter (where reason = 'restock'), 0)::bigint restocked_milli,
                              count(*) filter (where reason = 'adjustment')::int adjustments
                       from sd.inventory_movements where business_id = :b and (at at time zone '{TZ}')::date = :d""", b=b, d=d)
    dec = one(conn, f"""select count(*) filter (where status = 'confirmed' and (decided_at at time zone '{TZ}')::date = :d)::int confirmed,
                               count(*) filter (where status = 'rejected' and (decided_at at time zone '{TZ}')::date = :d)::int rejected,
                               count(*) filter (where status in ('pending', 'deferred', 'needs_clarification'))::int open_now
                        from sd.decisions where business_id = :b""", b=b, d=d)
    avg = int(trail) // 7
    return {"date": d.isoformat(), "timezone": TZ, "orders": tot["orders"], "revenue_paise": int(tot["revenue_paise"]),
            "counter_orders": tot["counter_orders"], "storefront_orders": tot["storefront_orders"],
            "trailing_7d_avg_revenue_paise": avg,
            "change_vs_avg_pct": (round((int(tot["revenue_paise"]) - avg) * 100 / avg) if avg else None),
            "top_products": top, "low_stock": low, "stock": mv, "decisions": dec,
            "basis": "computed from recorded orders, stock ledger and decisions (SQL only)"}


def _exec_report(conn: Connection, b: str, a: dict) -> dict:
    existing = scalar(conn, "select id from sd.reports where business_id = :b and action_id = :a", b=b, a=a["id"])
    if existing:
        return {"report_id": existing}
    d = date.fromisoformat(a["payload"]["date"])
    data = daily_report_data(conn, b, d)
    rid = conn.execute(text("""insert into sd.reports(business_id, kind, report_date, action_id, data) values (:b, 'daily', :d, :a, cast(:x as jsonb))
                               returning id"""), {"b": b, "d": d, "a": a["id"], "x": json.dumps(data, default=str)}).scalar()
    return {"report_id": rid, "revenue_paise": data["revenue_paise"], "orders": data["orders"]}


def _verify_report(conn, b, a, r):
    ok = bool(scalar(conn, "select 1 from sd.reports where business_id = :b and id = :r and action_id = :a", b=b, r=r["report_id"], a=a["id"]))
    return ok, {"report_row": ok}


def _notify_for(conn: Connection, b: str, a: dict, kind: str, severity: str, title: str, body: str) -> int:
    nid = scalar(conn, "select id from sd.notifications where action_id = :a", a=a["id"])
    if nid:
        return nid
    fault("notification")
    return conn.execute(text("""insert into sd.notifications(business_id, kind, severity, title, body, link, dedupe_key, evidence, action_id)
                                values (:b, :k, :s, :t, :body, :l, :d, cast(:e as jsonb), :a) returning id"""),
                        {"b": b, "k": kind, "s": severity, "t": title[:200], "body": body[:2000], "l": f"/operations/{a['id']}",
                         "d": f"action:{a['id']}", "e": json.dumps(a["evidence"] or [], default=str), "a": a["id"]}).scalar()


def _exec_price_flag(conn: Connection, b: str, a: dict) -> dict:
    p = a["payload"]
    nid = _notify_for(conn, b, a, "price_flag", "warning", a["title"], a["rationale"])
    record = {"type": "price_flag", "product_id": p.get("product_id"), "agreed_unit_price_paise": p.get("agreed_unit_price_paise"),
              "list_price_paise": p.get("list_price_paise"), "deviation_pct": p.get("deviation_pct"), "decision_id": p.get("decision_id")}
    return {"notification_id": nid, "memory_record": record}


def _exec_draft(conn: Connection, b: str, a: dict) -> dict:
    return {"draft_text": a["payload"]["draft_text"], "sent": False, "label": DRAFT_LABEL}


def _exec_reminder(conn: Connection, b: str, a: dict) -> dict:
    nid = _notify_for(conn, b, a, a["kind"], "info", a["title"], a["payload"].get("text", ""))
    return {"notification_id": nid}


def _verify_notified(conn, b, a, r):
    ok = bool(scalar(conn, "select 1 from sd.notifications where business_id = :b and id = :n and action_id = :a", b=b, n=r["notification_id"], a=a["id"]))
    return ok, {"notification": ok}


def _verify_draft(conn, b, a, r):
    return (r.get("sent") is False and bool(r.get("draft_text"))), {"sent": False}


EXECUTORS = {"purchase_order_draft": _exec_po, "inventory_adjustment": _exec_adjust, "daily_report": _exec_report,
             "price_flag": _exec_price_flag, "supplier_message_draft": _exec_draft, "reminder": _exec_reminder, "follow_up": _exec_reminder}
VERIFIERS = {"purchase_order_draft": _verify_po, "inventory_adjustment": _verify_adjust, "daily_report": _verify_report,
             "price_flag": _verify_notified, "supplier_message_draft": _verify_draft, "reminder": _verify_notified, "follow_up": _verify_notified}


def scheduled_daily_report(conn: Connection, business_id: str, d: str | None, *, attempt: int | None = None,
                           max_attempts: int | None = None) -> dict:
    """The scheduled daily report: a read-only computation, executed under the recorded "policy" approval (no owner click).
    Called by the job handler inside its transaction; commits through run().

    Exactly one scheduled report per business and IST day, whatever retries, duplicate jobs, racing workers or recovered
    leases do: every run of a business-day first takes the same advisory lock as `propose` (until its first commit) and
    then continues the day's latest scheduled action instead of creating another one:
    * executed → nothing to do (a re-run after success is a no-op);
    * approved / executing → an interrupted or concurrent run: `run()` locks the row and re-runs or skips it (the report row
      is keyed by the action, so it is never written twice);
    * failed → retried in place (back to approved, history `approved` by `policy` with `retry: true`).
    A failed run raises JobError so the job queue retries it with backoff; on the job's last attempt (`attempt >=
    max_attempts`) the action also records that it was dead-lettered."""
    from .jobs import JobError, set_business_context
    day = d or datetime.now(IST).date().isoformat()
    dk = f"daily_report:{day}"
    conn.execute(text("select pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"sd.actions:{business_id}:{dk}"})
    cur = one(conn, """select id, status, error from sd.actions where business_id = :b and kind = 'daily_report' and source = 'schedule'
                       and payload->>'date' = :d and status not in ('cancelled', 'rejected', 'expired')
                       order by (status = 'executed') desc, id desc limit 1 for update""", b=business_id, d=day)
    if cur and cur["status"] == "executed":
        conn.commit()
        return {"action_id": cur["id"], "created": False, "status": "executed", "ran": False}
    created = cur is None
    if created:
        payload = {"date": day, "timezone": TZ}
        res = propose(conn, business_id, "daily_report", f"Daily report for {day}", "Scheduled daily report, computed from recorded data.",
                      [], payload, source="schedule", detector="schedule.daily_report", dedupe_key=dk)
        aid = res["id"]
        conn.execute(text("update sd.actions set status = 'approved', approved_at = now(), updated_at = now() where id = :a and status = 'proposed'"),
                     {"a": aid})
        _event(conn, business_id, aid, "approved", None, "policy", None, {"policy": "scheduled read-only report"})
    else:
        aid = cur["id"]
        if cur["status"] in ("failed", "proposed"):
            conn.execute(text("""update sd.actions set status = 'approved', approved_at = now(), error = null, verified = null, updated_at = now()
                                 where id = :a and status in ('failed', 'proposed')"""), {"a": aid})
            _event(conn, business_id, aid, "approved", None, "policy", None,
                   {"policy": "scheduled read-only report", "retry": True, "attempt": attempt, "previous_error": cur["error"]})
    conn.commit()
    set_business_context(conn, business_id)
    try:
        out = run(conn, business_id, aid)
    except TransientExecError as e:
        if attempt is None or max_attempts is None or attempt < max_attempts:
            raise JobError(f"daily report {day}: {e}") from None
        mark_failed(conn, business_id, aid, str(e))  # the last attempt: a terminal, recorded failure
        out = {"status": "failed", "error": str(e)}
    if out["status"] != "executed":
        err = out.get("error") or f"the report is {out['status']}"
        if attempt is not None and max_attempts is not None and attempt >= max_attempts:
            n = conn.execute(text("""update sd.actions set error = :e, updated_at = now() where business_id = :b and id = :a and status = 'failed'"""),
                             {"e": f"{err} (dead-lettered after {attempt} attempts)"[:500], "b": business_id, "a": aid}).rowcount
            if n:
                _event(conn, business_id, aid, "failed", None, "worker", None, {"dead_lettered": True, "attempts": attempt, "error": err})
            conn.commit()
        raise JobError(f"daily report {day} failed: {err}")
    return {"action_id": aid, "created": created, **out}


# ───────────── a model's suggestion → at most a proposal ─────────────

def _model_tools() -> dict:
    from pydantic import BaseModel, ConfigDict

    class Line(BaseModel):
        model_config = ConfigDict(extra="forbid")
        product_id: int
        qty_milli: int

    class PurchaseOrder(BaseModel):
        model_config = ConfigDict(extra="forbid")
        lines: list[Line]
        supplier_id: int | None = None
        business_id: str | None = None

    class Reminder(BaseModel):
        model_config = ConfigDict(extra="forbid")
        text: str
        business_id: str | None = None
    return {"propose_purchase_order": ("purchase_order_draft", PurchaseOrder), "propose_reminder": ("reminder", Reminder)}


MODEL_TOOLS = _model_tools()


def propose_from_model(conn: Connection, business_id: str, raw, facts) -> dict | None:
    """The only door from a model's output to the action engine, and it opens onto a PROPOSAL. The reply is validated by
    llm.validate_tool_call (known tool, strict types, this business only, numbers grounded in `facts`); the terms are then
    recomputed by `normalise` from this business's records (names, units, prices, supplier); the proposal must still be
    approved by the owner with its version and payload hash (and is revalidated at approval). Never executes, never commits.
    A repeat of the same suggestion returns the same open proposal (dedupe on the payload hash). None = rejected."""
    from . import llm as L
    call = L.validate_tool_call(raw, {k: v[1] for k, v in MODEL_TOOLS.items()}, business_id=business_id, facts=facts)
    if call is None:
        return None
    kind = MODEL_TOOLS[call["tool"]][0]
    params = {k: v for k, v in call["args"].items() if k != "business_id"}
    if kind == "purchase_order_draft":
        params["note"] = "Suggested by the assistant; quantities and prices recomputed from your records."
    try:
        payload, title, _r, evidence, due = normalise(conn, business_id, kind, params)
    except ApiError:
        L.note_rejected()
        return None
    return propose(conn, business_id, kind, title, "Suggested by the assistant. Nothing happens until you approve these exact terms.",
                   evidence, payload, source="detector", detector="assistant", dedupe_key=f"assistant:{payload_hash(kind, payload)[:32]}",
                   due_at=due)


# ───────────── read models ─────────────

def reports(conn: Connection, m: Member, kind: str = "daily") -> list[dict]:
    return rows(conn, """select id, kind, report_date, action_id, created_at, data->'revenue_paise' revenue_paise, data->'orders' orders
                         from sd.reports where business_id = :b and kind = :k order by report_date desc, id desc limit 100""", b=m.business_id, k=kind)


def report(conn: Connection, m: Member, rid: int) -> dict:
    r = one(conn, "select id, kind, report_date, action_id, data, created_at from sd.reports where business_id = :b and id = :r", b=m.business_id, r=rid)
    if not r:
        raise ApiError(404, "not_found", "Report not found.")
    return r


def purchase_orders(conn: Connection, m: Member) -> list[dict]:
    pos = rows(conn, """select o.id, o.action_id, o.status, o.note, o.total_paise, o.created_at, o.supplier_id, s.name supplier_name,
                               s.synthetic supplier_synthetic
                        from sd.purchase_orders o left join sd.suppliers s on s.business_id = o.business_id and s.id = o.supplier_id
                        where o.business_id = :b order by o.created_at desc, o.id desc limit 100""", b=m.business_id)
    for po in pos:
        po["sent"] = False
        po["label"] = DRAFT_LABEL
        po["lines"] = rows(conn, """select l.product_id, p.name, p.unit, l.qty_milli, l.est_unit_price_paise, l.line_paise
                                    from sd.purchase_order_lines l join sd.products p on p.business_id = l.business_id and p.id = l.product_id
                                    where l.business_id = :b and l.purchase_order_id = :o order by l.id""", b=m.business_id, o=po["id"])
    return pos

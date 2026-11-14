"""User-contributed organisational memory.

Append-only. A correction is a new note that ``supersedes`` the old one (or retracts it);
nothing is edited in place, so provenance is preserved. Epistemic status is set by the
author and never upgraded automatically: "observed" requires evidence that resolves to
real records, and every citation is checked before the note is stored.
"""
from __future__ import annotations

import hashlib
import json

from sqlalchemy import exc
from sqlalchemy.engine import Connection

from ..auth import ROLE_RANK
from ..db import one, scalar
from ..errors import ApiError
from .memory import _roles, search_memory

NOTE_SQL = """select n.*, u.display_name as author, u.email as author_email,
                     exists (select 1 from ss.memory_notes s where s.supersedes = n.id) as superseded
              from ss.memory_notes n join ss.app_users u on u.id = n.author_id"""

# Evidence a note may cite → (table, key expression). Anything else is rejected.
EVIDENCE_TABLES = {
    "memory_items": ("ss.memory_items", "id"), "decisions": ("ss.decisions", "id::text"),
    "meetings": ("ss.meetings", "id::text"), "commitments": ("ss.commitments", "id::text"),
    "purchase_orders": ("ss.purchase_orders", "po_no"), "products": ("ss.products", "sku"),
    "suppliers": ("ss.suppliers", "code"), "orders": ("ss.orders", "id::text"),
    "predictions": ("ss.predictions", "id::text"), "decision_reviews": ("ss.decision_reviews", "id::text"),
    "alerts": ("ss.alerts", "id::text"), "support_tickets": ("ss.support_tickets", "id::text"),
}


def note_item(r: dict) -> dict:
    return {
        "id": f"note:{r['id']}", "kind": "note", "occurred_at": r["created_at"].isoformat(),
        "department": r["department"] or "General", "title": r["title"], "description": r["body"],
        "entities": r["entities"], "evidence": r["evidence"], "outcome": None,
        "source_table": "memory_notes", "source_id": str(r["id"]), "category": r["category"],
        "epistemic_status": r["epistemic_status"], "confidence": float(r["confidence"]),
        "author": r["author"], "source": r["source"], "source_ref": r["source_id"],
        "valid_from": r["valid_from"].isoformat() if r["valid_from"] else None,
        "valid_until": r["valid_until"].isoformat() if r["valid_until"] else None,
        "min_role": r["min_role"], "supersedes": f"note:{r['supersedes']}" if r["supersedes"] else None,
        "retracted": r["retracted"], "superseded": bool(r.get("superseded")),
    }


def content_hash(title: str, body: str) -> str:
    return hashlib.sha256(" ".join((title + "\n" + body).lower().split()).encode()).hexdigest()


def verify_evidence(conn: Connection, evidence: list[dict]) -> list[str]:
    """Problems with the citations; empty means every one resolves to a real record."""
    problems = []
    for e in evidence:
        t, i = e.get("table"), e.get("id")
        if t not in EVIDENCE_TABLES or i is None:
            problems.append(f"unsupported citation {t!r}")
            continue
        tbl, key = EVIDENCE_TABLES[t]
        try:
            ok = scalar(conn, f"select exists(select 1 from {tbl} where {key} = :i)", i=str(i))
        except exc.DBAPIError:
            conn.rollback()
            ok = False
        if not ok:
            problems.append(f"{t} {i} does not exist")
    return problems


def _get(conn: Connection, where: str, **p) -> dict | None:
    return one(conn, NOTE_SQL + " where " + where, **p)


def note_detail(conn: Connection, note_id: str, role: str = "viewer") -> dict | None:
    try:
        r = _get(conn, "n.id = cast(:i as uuid)", i=note_id)
    except exc.DBAPIError:
        conn.rollback()
        return None
    if not r or r["min_role"] not in _roles(role):
        return None
    chain = [r]
    while chain[0]["supersedes"]:
        prev = _get(conn, "n.id = :i", i=chain[0]["supersedes"])
        if not prev:
            break
        chain.insert(0, prev)
    while (nxt := _get(conn, "n.supersedes = :i", i=chain[-1]["id"])):
        chain.append(nxt)
    linked, seen = [], {f"note:{r['id']}"}
    for e in (r["entities"] or [])[:3]:
        for x in search_memory(conn, entity=(e.get("type"), e.get("id")), limit=5, role=role)["items"]:
            if x["id"] not in seen:
                seen.add(x["id"]); linked.append(x)
    return {"item": note_item(r), "history": [note_item(x) for x in chain], "linked": linked[:12],
            "current_id": f"note:{chain[-1]['id']}"}


def possible_conflicts(conn: Connection, title: str, entities: list[dict], role: str, exclude: str) -> list[dict]:
    """Current memory about the same entities with overlapping wording: surfaced for a human, never auto-resolved."""
    out: list[dict] = []
    words = [w for w in title.split() if len(w) > 3][:5]
    for e in entities[:3]:
        hits = search_memory(conn, entity=(e.get("type"), e.get("id")), q=" or ".join(words) if words else None, limit=5, role=role)
        for x in hits["items"]:
            if x["id"] != exclude and x["id"] not in {o["id"] for o in out}:
                out.append({"id": x["id"], "title": x["title"], "kind": x["kind"], "epistemic_status": x.get("epistemic_status")})
    return out[:5]


def create_note(conn: Connection, user: dict, data: dict, supersedes: str | None = None, retract: bool = False) -> dict:
    if data.get("min_role", "viewer") not in _roles(user["role"]):
        raise ApiError(422, "invalid_request", "You cannot restrict a note above your own role.")
    evidence = data.get("evidence") or []
    problems = verify_evidence(conn, evidence)
    if problems:
        raise ApiError(422, "invalid_request", "Evidence must cite existing records: " + "; ".join(problems))
    if data["epistemic_status"] == "observed" and not evidence:
        raise ApiError(422, "invalid_request", "An 'observed' note must cite at least one record as evidence.")
    h = content_hash(data["title"], data["body"])
    if not retract:
        dup = one(conn, """select n.id, n.min_role = any(cast(:roles as text[])) visible from ss.memory_notes n
                           where n.content_hash = :h and not n.retracted
                             and not exists (select 1 from ss.memory_notes s where s.supersedes = n.id)""",
                  h=h, roles=list(_roles(user["role"])))
        if dup:
            # Never reveal the id (or existence detail) of a note above the caller's role.
            raise ApiError(409, "duplicate", f"An identical current note already exists (note:{dup['id']})." if dup["visible"]
                           else "An identical note already exists.")
    try:
        r = one(conn, """insert into ss.memory_notes(author_id, category, epistemic_status, confidence, title, body, department,
                             entities, evidence, source, source_id, valid_from, valid_until, min_role, supersedes, retracted, content_hash)
                         values (cast(:u as uuid), :cat, :eps, :conf, :t, :b, :dept, cast(:ent as jsonb), cast(:ev as jsonb), :src, :sid,
                                 :vf, :vu, :mr, cast(:sup as uuid), :ret, :h) returning id""",
                u=user["id"], cat=data["category"], eps=data["epistemic_status"], conf=data.get("confidence", 0.5),
                t=data["title"], b=data["body"], dept=data.get("department"), ent=json.dumps(data.get("entities") or []),
                ev=json.dumps(evidence), src=data.get("source", "user"), sid=data.get("source_id"),
                vf=data.get("valid_from"), vu=data.get("valid_until"), mr=data.get("min_role", "viewer"),
                sup=supersedes, ret=retract, h=h)
    except exc.IntegrityError as e:
        conn.rollback()
        if "supersedes" in str(e.orig):
            raise ApiError(409, "conflict", "That note has already been corrected; correct the current version instead.")
        raise ApiError(422, "invalid_request", "The note violates a data rule (check dates and evidence).")
    detail = note_detail(conn, str(r["id"]), user["role"])
    detail["possible_conflicts"] = [] if retract else possible_conflicts(
        conn, data["title"], data.get("entities") or [], user["role"], exclude=f"note:{r['id']}")
    return detail


def correct_note(conn: Connection, user: dict, note_id: str, changes: dict, retract: bool, reason: str) -> dict:
    cur = note_detail(conn, note_id, user["role"])
    if not cur:
        raise ApiError(404, "not_found", "Memory note not found.")
    it = cur["item"]
    if it["superseded"] or it["retracted"]:
        raise ApiError(409, "conflict", f"This note is not the current version; correct {cur['current_id']} instead.")
    author = one(conn, "select author_id from ss.memory_notes where id = cast(:i as uuid)", i=note_id)
    if str(author["author_id"]) != user["id"] and ROLE_RANK[user["role"]] < ROLE_RANK["manager"]:
        raise ApiError(403, "forbidden", "Only the author or a manager can correct this note.")
    base = {"category": it["category"], "epistemic_status": it["epistemic_status"], "confidence": it["confidence"],
            "title": it["title"], "body": it["description"], "department": it["department"], "entities": it["entities"],
            "evidence": it["evidence"], "valid_from": it["valid_from"], "valid_until": it["valid_until"], "min_role": it["min_role"]}
    if retract:
        base["body"] = f"Retracted: {reason}"
    else:
        base.update({k: v for k, v in changes.items() if v is not None})
    base["source"], base["source_id"] = "user", f"correction of note:{note_id}: {reason}"[:200]
    return create_note(conn, user, base, supersedes=note_id, retract=retract)

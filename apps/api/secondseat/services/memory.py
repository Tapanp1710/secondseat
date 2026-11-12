"""Organisational memory: retrieval only. SecondSeat never writes invented history.

Search combines Postgres full-text ranking with a trigram-free ILIKE fallback so
short entity names ("Kaveri") still match. Every item carries its source table/id.
"""
import json
from datetime import date

from sqlalchemy.engine import Connection

from ..db import one, rows, scalar

COLS = "id, kind, occurred_at, department, title, description, entities, evidence, outcome, source_table, source_id"


def _item(r: dict) -> dict:
    return {**r, "occurred_at": r["occurred_at"].isoformat()}


def search_memory(conn: Connection, q: str | None = None, kind: str | None = None, department: str | None = None,
                  date_from: date | None = None, date_to: date | None = None, entity: tuple[str, int] | None = None,
                  limit: int = 50, offset: int = 0) -> dict:
    cond, params = ["true"], {"lim": min(max(limit, 1), 200), "off": max(offset, 0)}
    order = "occurred_at desc"
    if q and q.strip():
        params["q"] = q.strip()
        params["like"] = f"%{q.strip()}%"
        cond.append("(search @@ websearch_to_tsquery('english', :q) or title ilike :like or description ilike :like)")
        order = "ts_rank(search, websearch_to_tsquery('english', :q)) desc, occurred_at desc"
    if kind:
        cond.append("kind = :kind"); params["kind"] = kind
    if department:
        cond.append("department = :dept"); params["dept"] = department
    if date_from:
        cond.append("occurred_at >= :df"); params["df"] = date_from
    if date_to:
        cond.append("occurred_at < cast(:dt as date) + 1"); params["dt"] = date_to
    if entity:
        cond.append("entities @> cast(:ent as jsonb)"); params["ent"] = json.dumps([{"type": entity[0], "id": entity[1]}])
    where = " and ".join(cond)
    total = scalar(conn, f"select count(*) from ss.memory_items where {where}", **params)
    items = [_item(r) for r in rows(conn, f"select {COLS} from ss.memory_items where {where} order by {order} limit :lim offset :off", **params)]
    return {"items": items, "total": total}


def memory_detail(conn: Connection, item_id: str) -> dict | None:
    r = one(conn, f"select {COLS} from ss.memory_items where id = :id", id=item_id)
    if not r:
        return None
    linked: list[dict] = []
    src, sid = r["source_table"], r["source_id"]
    # Structural links: decision <-> meeting <-> commitments.
    if src == "decisions":
        d = one(conn, "select meeting_id from ss.decisions where id = cast(:i as int)", i=sid)
        ids = [f"commitment:{c['id']}" for c in rows(conn, "select id from ss.commitments where decision_id = cast(:i as int)", i=sid)]
        if d and d["meeting_id"]:
            ids.append(f"meeting:{d['meeting_id']}")
    elif src == "meetings":
        ids = [f"decision:{x['id']}" for x in rows(conn, "select id from ss.decisions where meeting_id = cast(:i as int)", i=sid)]
        ids += [f"commitment:{x['id']}" for x in rows(conn, "select id from ss.commitments where meeting_id = cast(:i as int)", i=sid)]
    elif src == "commitments":
        c = one(conn, "select decision_id, meeting_id from ss.commitments where id = cast(:i as int)", i=sid)
        ids = [x for x in ([f"decision:{c['decision_id']}"] if c and c["decision_id"] else []) +
               ([f"meeting:{c['meeting_id']}"] if c and c["meeting_id"] else [])]
    else:
        ids = []
    if ids:
        linked = [_item(x) for x in rows(conn, f"select {COLS} from ss.memory_items where id = any(:ids)", ids=ids)]
    # Entity links: other items that mention the same entities.
    ents = r["entities"] or []
    if ents and len(linked) < 8:
        seen = {x["id"] for x in linked} | {r["id"]}
        for e in ents[:3]:
            for x in rows(conn, f"select {COLS} from ss.memory_items where entities @> cast(:e as jsonb) and id <> :id "
                                f"order by occurred_at desc limit 5",
                          e=json.dumps([{"type": e.get("type"), "id": e.get("id")}]), id=r["id"]):
                if x["id"] not in seen:
                    seen.add(x["id"]); linked.append(_item(x))
    return {"item": _item(r), "linked": linked[:12]}


def commitments(conn: Connection, status: str | None = None) -> list[dict]:
    a = scalar(conn, "select value::date from ss.org_settings where key='sim_as_of'")
    cond = "where c.status = :st" if status else ""
    return [{
        "id": r["id"], "made_at": r["made_at"].isoformat(),
        "owner": {"id": r["owner_id"], "name": r["owner_name"], "title": r["owner_title"]},
        "department": r["department"], "description": r["description"], "due_on": r["due_on"].isoformat(),
        "status": r["status"], "resolved_at": r["resolved_at"].isoformat() if r["resolved_at"] else None,
        "overdue_days": (a - r["due_on"]).days if r["status"] == "open" and a and r["due_on"] < a else 0,
        "decision_id": r["decision_id"], "meeting_id": r["meeting_id"], "entities": r["entities"],
    } for r in rows(conn, f"""
        select c.*, e.name owner_name, e.title owner_title from ss.commitments c join ss.employees e on e.id=c.owner_id
        {cond} order by (c.status='open') desc, c.due_on asc""", st=status)]


def decisions(conn: Connection, limit: int = 200) -> list[dict]:
    return [{
        "id": r["id"], "decided_at": r["decided_at"].isoformat(), "title": r["title"], "department": r["department"],
        "owner": {"id": r["owner_id"], "name": r["owner_name"], "title": r["owner_title"]},
        "rationale": r["rationale"], "alternatives": r["alternatives"], "expected_outcome": r["expected_outcome"],
        "actual_outcome": r["actual_outcome"], "outcome_status": r["outcome_status"], "meeting_id": r["meeting_id"],
        "entities": r["entities"], "source_ref": r["source_ref"],
    } for r in rows(conn, """
        select d.*, e.name owner_name, e.title owner_title from ss.decisions d join ss.employees e on e.id=d.owner_id
        order by d.decided_at desc limit :l""", l=limit)]

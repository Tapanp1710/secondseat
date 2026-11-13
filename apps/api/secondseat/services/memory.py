"""Organisational memory: retrieval only. SecondSeat never writes invented history.

Search combines Postgres full-text ranking with a trigram-free ILIKE fallback so
short entity names ("Kaveri") still match. Every item carries its source table/id.
"""
import json
from datetime import date

from sqlalchemy.engine import Connection

from ..db import one, rows, scalar

COLS = "id, kind, occurred_at, department, title, description, entities, evidence, outcome, source_table, source_id"


ROLE_ORDER = ["viewer", "analyst", "manager", "executive"]

# Seeded memory items are records of what happened (observed); user notes carry their own status.
_UNION = """
  select id, kind, occurred_at, department, title, description, entities, evidence, outcome, source_table, source_id, search,
         case kind when 'decision' then 'decision' when 'commitment' then 'commitment' when 'supplier_commitment' then 'commitment'
                   when 'objective' then 'policy' else 'event' end as category,
         'observed'::text as epistemic_status, null::float8 as confidence, null::text as author, null::date as valid_until,
         null::text as supersedes
  from ss.memory_items
  union all
  select 'note:' || n.id, 'note', n.created_at, coalesce(n.department, 'General'), n.title, n.body, n.entities, n.evidence, null,
         'memory_notes', n.id::text, n.search, n.category, n.epistemic_status, n.confidence::float8, u.display_name, n.valid_until,
         n.supersedes::text
  from ss.memory_notes n join ss.app_users u on u.id = n.author_id
  where not n.retracted
    and not exists (select 1 from ss.memory_notes s where s.supersedes = n.id)
    and n.min_role = any(:roles)
    and (:stale or n.valid_until is null or n.valid_until >= :asof)
"""
OUT_COLS = COLS + ", category, epistemic_status, confidence, author, valid_until, supersedes"


def _roles(role: str) -> list[str]:
    return ROLE_ORDER[: ROLE_ORDER.index(role) + 1] if role in ROLE_ORDER else ["viewer"]


def _item(r: dict) -> dict:
    out = {**r, "occurred_at": r["occurred_at"].isoformat()}
    if out.get("valid_until") is not None:
        out["valid_until"] = out["valid_until"].isoformat()
    return out


def search_memory(conn: Connection, q: str | None = None, kind: str | None = None, department: str | None = None,
                  date_from: date | None = None, date_to: date | None = None, entity: tuple[str, int] | None = None,
                  limit: int = 50, offset: int = 0, role: str = "viewer", include_stale: bool = False,
                  category: str | None = None, epistemic_status: str | None = None) -> dict:
    """Permission-aware search over recorded memory and current (non-superseded) user notes.

    ``role`` limits which notes are visible (notes carry a minimum role). Callers without a
    user context get viewer-level visibility only.
    """
    cond, params = ["true"], {"lim": min(max(limit, 1), 200), "off": max(offset, 0), "roles": _roles(role),
                              "stale": include_stale, "asof": scalar(conn, "select value::date from ss.org_settings where key='sim_as_of'")}
    order = "occurred_at desc"
    if q and q.strip():
        params["q"] = q.strip()
        params["like"] = f"%{q.strip()}%"
        cond.append("(search @@ websearch_to_tsquery('english', :q) or title ilike :like or description ilike :like)")
        order = "ts_rank(search, websearch_to_tsquery('english', :q)) desc, occurred_at desc"
    if kind:
        cond.append("kind = :kind"); params["kind"] = kind
    if category:
        cond.append("category = :cat"); params["cat"] = category
    if epistemic_status:
        cond.append("epistemic_status = :eps"); params["eps"] = epistemic_status
    if department:
        cond.append("department = :dept"); params["dept"] = department
    if date_from:
        cond.append("occurred_at >= :df"); params["df"] = date_from
    if date_to:
        cond.append("occurred_at < cast(:dt as date) + 1"); params["dt"] = date_to
    if entity:
        cond.append("entities @> cast(:ent as jsonb)"); params["ent"] = json.dumps([{"type": entity[0], "id": entity[1]}])
    where = " and ".join(cond)
    total = scalar(conn, f"with m as ({_UNION}) select count(*) from m where {where}", **params)
    items = [_item(r) for r in rows(conn, f"with m as ({_UNION}) select {OUT_COLS} from m where {where} "
                                          f"order by {order} limit :lim offset :off", **params)]
    return {"items": items, "total": total}


def fetch_items(conn: Connection, ids: list[str]) -> list[dict]:
    """Resolve stored memory references (seeded ids and 'note:<uuid>') regardless of current status."""
    seeded = [i for i in ids if not i.startswith("note:")]
    notes = [i[5:] for i in ids if i.startswith("note:")]
    out = [_item(r) for r in rows(conn, f"select {COLS} from ss.memory_items where id = any(:ids)", ids=seeded)] if seeded else []
    if notes:
        from .memory_notes import NOTE_SQL, note_item
        out += [note_item(r) for r in rows(conn, NOTE_SQL + " where n.id::text = any(:ids)", ids=notes)]
    order = {v: k for k, v in enumerate(ids)}
    return sorted(out, key=lambda x: order.get(x["id"], 1e9))


def memory_detail(conn: Connection, item_id: str, role: str = "viewer") -> dict | None:
    if item_id.startswith("note:"):
        from .memory_notes import note_detail
        return note_detail(conn, item_id[5:], role)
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

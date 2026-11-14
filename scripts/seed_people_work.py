"""Deterministic, idempotent people / projects / clients / work-journal seed for the default synthetic organisation
("Saanjh Threads (Simulated)"). Inserts only (ON CONFLICT DO NOTHING); never updates or deletes existing business rows,
except setting reporting lines and identity mappings for the demo employees/accounts it owns.

Safety: refuses non-localhost hosts unless --allow-remote-host names the exact host, and refuses any database whose
organisation is not the Saanjh synthetic org (so it can never touch WovenWhale or a real organisation). It is not part
of any production procedure.

Usage: SEED_DATABASE_URL=postgresql://ss_seeder:...@localhost:54330/<db> DEMO_USER_PASSWORD=... python scripts/seed_people_work.py
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, datetime, time, timedelta, timezone
from urllib.parse import urlsplit

import psycopg

IST = timezone(timedelta(hours=5, minutes=30))
ORG = "Saanjh Threads Pvt. Ltd. (Simulated)"

# Reporting lines over the existing synthetic employees (ids from database/seed/generate.py).
MANAGER = {2: 1, 3: 1, 25: 1, 15: 1, 4: 2, 8: 2, 12: 2, 19: 2, 5: 4, 6: 4, 7: 4, 9: 8, 10: 8, 11: 8, 13: 12, 14: 12,
           16: 15, 17: 15, 18: 15, 20: 19, 21: 19, 22: 3, 23: 3, 24: 3}
TEAMS = [(1, "Merchandising", "Merchandising", 4, [4, 5, 6, 7]), (2, "Supply Chain", "Supply Chain", 8, [8, 9, 10, 11, 7]),
         (3, "Marketing", "Marketing", 15, [15, 16, 17, 18]), (4, "Customer Experience", "Customer Experience", 19, [19, 20, 21]),
         (5, "Operations", "Operations", 12, [12, 13, 14])]
# Workspace demo accounts linked to employees. The four original demo accounts stay unmapped on purpose.
ACCOUNTS = [("priya.nambiar@demo.secondseat.app", "Priya Nambiar (Merchandiser)", "analyst", 5),
            ("rohan.mehta@demo.secondseat.app", "Rohan Mehta (Head of Merchandising)", "manager", 4),
            ("kabir.ahluwalia@demo.secondseat.app", "Kabir Ahluwalia (Merchandiser)", "analyst", 6),
            ("arjun.pillai@demo.secondseat.app", "Arjun Pillai (Head of Supply Chain)", "manager", 8),
            ("vikram.sethi@demo.secondseat.app", "Vikram Sethi (COO)", "manager", 2)]


def d(s: str) -> date:
    return date.fromisoformat(s)


def ts(s: str, h: int = 11) -> datetime:
    return datetime.combine(d(s), time(h, 0), IST)


PROJECTS = [  # id, code, name, description, status, owner, team, start, due
    (1, "FEST26", "Festive 2026 collection launch", "Launch the Navratri/Diwali 2026 range online: assortment, imagery, size charts, product pages and stock allocation.", "active", 4, 1, "2026-09-15", "2026-11-25"),
    (2, "LINEN-DS", "Linen supplier diversification", "Qualify a second linen shirting supplier to reduce dependence on one mill.", "active", 8, 2, "2026-10-01", "2026-12-15"),
    (3, "B2B-COASTAL", "Wholesale programme: Coastal Retail Co", "Deliver the first wholesale order for Coastal Retail Co under the approved scope.", "active", 2, None, "2026-10-20", "2026-11-28"),
    (4, "CX-RETURNS", "Returns process redesign", "Shorten refund time by redesigning the returns flow.", "on_hold", 19, 4, "2026-08-01", None),
]
MEMBERS = [(1, 4, "owner", "2026-09-15"), (1, 5, "contributor", "2026-09-15"), (1, 6, "contributor", "2026-09-15"), (1, 7, "contributor", "2026-09-20"),
           (1, 16, "contributor", "2026-10-01"), (1, 17, "contributor", "2026-10-01"), (1, 9, "reviewer", "2026-10-05"),
           (2, 8, "owner", "2026-10-01"), (2, 9, "contributor", "2026-10-01"), (2, 11, "contributor", "2026-10-01"), (2, 5, "reviewer", "2026-10-10"),
           (3, 2, "owner", "2026-10-20"), (3, 5, "contributor", "2026-10-20"), (3, 13, "contributor", "2026-10-20"), (3, 14, "contributor", "2026-10-20"),
           (3, 23, "contributor", "2026-10-22"),
           (4, 19, "owner", "2026-08-01"), (4, 20, "contributor", "2026-08-01"), (4, 21, "contributor", "2026-08-01")]
TASKS = [  # id, project, title, description, assignee, status, priority, created, due, completed
    (1, 1, "Finalise festive assortment", "Lock the 48-SKU festive range with category leads.", 5, "done", "high", "2026-09-16", "2026-10-20", "2026-10-19"),
    (2, 1, "Festive photoshoot", "Studio and on-model imagery for the range.", 17, "done", "normal", "2026-09-25", "2026-10-30", "2026-10-28"),
    (3, 1, "Publish festive product pages", "Product pages with copy, imagery and size charts.", 16, "in_progress", "high", "2026-10-21", "2026-11-14", None),
    (4, 1, "Kurta size charts", "Re-measure and publish size charts for the kurta range.", 6, "blocked", "high", "2026-10-21", "2026-11-12", None),
    (5, 2, "Fit and quality samples from Narmada Textiles", "Receive and approve fit samples from the alternate mill.", 11, "in_progress", "high", "2026-10-15", "2026-11-11", None),
    (6, 1, "Festive stock allocation plan", "Allocate festive stock across web and marketplace.", 7, "todo", "normal", "2026-10-25", "2026-11-18", None),
    (7, 2, "Shortlist alternate linen mills", "Shortlist three mills on price, lead time and quality.", 9, "done", "normal", "2026-10-02", "2026-10-15", "2026-10-14"),
    (8, 2, "Negotiate terms with the shortlisted mill", "Commercial terms after samples are approved.", 8, "todo", "normal", "2026-10-15", "2026-11-25", None),
    (9, 3, "Confirm allocation for the 200-unit Coastal order", "Reserve 200 units of the Indigo Slub Linen Shirt for Coastal Retail Co.", 5, "in_progress", "urgent", "2026-11-04", "2026-11-13", None),
    (10, 3, "Pricing sheet for Coastal Retail Co", "Wholesale price list for the approved scope.", 23, "done", "normal", "2026-10-22", "2026-11-03", "2026-11-03"),
    (11, 3, "Confirm warehouse stock for the Coastal order", "Physical count and quality check of the reserved units.", 14, "blocked", "urgent", "2026-11-05", "2026-11-12", None),
    (12, 3, "Coastal delivery schedule", "Book the carrier and agree the delivery slot.", 13, "todo", "high", "2026-11-05", "2026-11-20", None),
    (13, 4, "Map the current returns flow", "Document every step from request to refund.", 21, "done", "normal", "2026-08-02", "2026-08-20", "2026-08-19"),
    (14, 4, "Returns pilot", "Pilot the redesigned flow with one category.", 20, "cancelled", "low", "2026-08-21", "2026-09-30", None),
]
DEPS = [(3, 2, "blocks"), (3, 4, "blocks"), (4, 5, "blocks"), (8, 5, "blocks"), (9, 11, "blocks"), (12, 9, "blocks"), (6, 1, "relates")]
CLIENTS = [(1, "Coastal Retail Co", "active"), (2, "Urban Loom Stores", "prospect")]
CLIENT_PROJECTS = [(1, 3)]
REQUESTS = [  # id, client, project, description, requested, source_type, source_ref, status, approval, approved_by, approved_at, owner
    (1, 1, 3, "Supply 200 units of the Indigo Slub Linen Shirt, delivered by 28 Nov 2026.", "2026-10-30", "meeting", "client-call/2026-10-30", "accepted", "approved", 2, "2026-11-04", 5),
    (2, 1, 3, "Add custom private-label tags to every unit.", "2026-11-06", "email", "email/coastal/2026-11-06", "open", "unapproved", None, None, 5),
    (3, 1, 3, "Bring delivery forward to 25 Nov 2026.", "2026-11-08", "call", "client-call/2026-11-08", "in_review", "unapproved", None, None, 2),
    (4, 1, 3, "10% additional volume discount.", "2026-11-02", "email", "email/coastal/2026-11-02", "rejected", "rejected", None, None, 23),
]
SCOPE = [  # id, project, description, approved_by, approved_at, source_ref, request, supersedes
    (1, 3, "Supply 150 units of the Indigo Slub Linen Shirt, delivery by 30 Nov 2026.", 2, "2026-10-28", "sow/coastal/v1", None, None),
    (2, 3, "Supply 200 units of the Indigo Slub Linen Shirt, delivery by 28 Nov 2026.", 2, "2026-11-04", "sow/coastal/v2", 1, 1),
]
DISCLOSURES = [("project_scope_items", "2", 1, 2, "2026-11-04", "Agreed scope may be confirmed to the client.")]


def guard(url: str, allow_host: str | None) -> None:
    host = urlsplit(url).hostname or ""
    if host not in ("localhost", "127.0.0.1", "::1") and host != allow_host:
        raise SystemExit(f"refusing to seed non-local host {host!r}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--database-url", default=os.environ.get("SEED_DATABASE_URL"))
    ap.add_argument("--allow-remote-host")
    a = ap.parse_args()
    if not a.database_url:
        raise SystemExit("SEED_DATABASE_URL or --database-url is required")
    guard(a.database_url, a.allow_remote_host)
    pw = os.environ.get("DEMO_USER_PASSWORD")
    with psycopg.connect(a.database_url) as c:
        org = c.execute("select value from ss.org_settings where key = 'org_name'").fetchone()
        if not org or org[0] != ORG:
            raise SystemExit(f"refusing: this database's organisation is {org[0] if org else None!r}, not {ORG!r}")
        x = c.execute
        for eid, mid in MANAGER.items():
            x("update ss.employees set manager_id = %s where id = %s and manager_id is distinct from %s", (mid, eid, mid))
        for tid, name, dept, lead, members in TEAMS:
            x("insert into ss.teams(id,name,department,lead_id) values (%s,%s,%s,%s) on conflict do nothing", (tid, name, dept, lead))
            for m in members:
                x("insert into ss.team_members(team_id,employee_id,role) values (%s,%s,%s) on conflict do nothing",
                  (tid, m, "lead" if m == lead else "member"))
        for p in PROJECTS:
            x("""insert into ss.projects(id,code,name,description,status,owner_id,team_id,starts_on,due_on)
                 values (%s,%s,%s,%s,%s,%s,%s,%s,%s) on conflict do nothing""", (*p[:7], d(p[7]), d(p[8]) if p[8] else None))
        for pid, eid, role, since in MEMBERS:
            x("insert into ss.project_members values (%s,%s,%s,%s) on conflict do nothing", (pid, eid, role, d(since)))
        for t in TASKS:
            x("""insert into ss.tasks(id,project_id,title,description,assignee_id,status,priority,created_at,due_on,completed_at)
                 values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) on conflict do nothing""",
              (*t[:7], ts(t[7], 10), d(t[8]) if t[8] else None, ts(t[9], 17) if t[9] else None))
        for dep in DEPS:
            x("insert into ss.task_dependencies values (%s,%s,%s) on conflict do nothing", dep)
        for cl in CLIENTS:
            x("insert into ss.clients values (%s,%s,%s) on conflict do nothing", cl)
        for cp in CLIENT_PROJECTS:
            x("insert into ss.client_projects values (%s,%s) on conflict do nothing", cp)
        for r in REQUESTS:
            x("""insert into ss.client_requests(id,client_id,project_id,description,requested_at,source_type,source_ref,status,
                 approval_status,approved_by,approved_at,owner_id) values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) on conflict do nothing""",
              (*r[:4], ts(r[4]), *r[5:9], r[9], ts(r[10], 15) if r[10] else None, r[11]))
        for s in SCOPE:
            x("""insert into ss.project_scope_items(id,project_id,description,approved_by,approved_at,source_ref,request_id,supersedes)
                 values (%s,%s,%s,%s,%s,%s,%s,%s) on conflict do nothing""", (*s[:4], ts(s[4], 15), *s[5:]))
        for tbl, sid, cid, by, at, note in DISCLOSURES:
            x("""insert into ss.disclosure_approvals(source_table,source_id,client_id,approved_by,approved_at,note)
                 values (%s,%s,%s,%s,%s,%s) on conflict do nothing""", (tbl, sid, cid, by, ts(at, 16), note))
        n = journal(c)
        if pw:
            import bcrypt
            h = bcrypt.hashpw(pw.encode(), bcrypt.gensalt(rounds=12)).decode()
            for email, name, role, eid in ACCOUNTS:
                x("""insert into ss.app_users(email, display_name, role, employee_id, password_hash) values (%s,%s,%s,%s,%s)
                     on conflict (email) do nothing""", (email, name, role, eid, h))
        c.commit()
    print(json.dumps({"organisation": ORG, "projects": len(PROJECTS), "tasks": len(TASKS), "dependencies": len(DEPS),
                      "client_requests": len(REQUESTS), "scope_items": len(SCOPE), "journal_entries_inserted": n,
                      "workspace_accounts": [a[0] for a in ACCOUNTS] if pw else "skipped (no DEMO_USER_PASSWORD)"}))
    return 0


def journal(c) -> int:
    """Journal entries derived from authoritative records (tasks, commitments, meetings), each citing its source, plus a
    few employee-authored notes. Idempotent by idempotency_key."""
    out = []
    for (tid, pid, title, _desc, who, status, _prio, created, due, done) in TASKS:
        if who is None:
            continue
        out.append((who, "task_assigned", ts(created, 10), f"Assigned: {title}", "task", tid, "observed", "project", pid, f"task:{tid}:assigned"))
        if status == "done":
            out.append((who, "task_completed", ts(done, 17), f"Completed: {title}", "task", tid, "observed", "project", pid, f"task:{tid}:done"))
        elif status == "in_progress":
            out.append((who, "task_started", ts(created, 12), f"Started: {title}", "task", tid, "observed", "project", pid, f"task:{tid}:started"))
        elif status == "blocked":
            out.append((who, "task_blocked", ts("2026-11-07", 15), f"Blocked: {title}", "task", tid, "observed", "project", pid, f"task:{tid}:blocked"))
    ids = sorted({w for w in [t[4] for t in TASKS] if w})
    for cid, made, owner, desc, due, status in c.execute(
            """select id, made_at, owner_id, description, due_on, status from ss.commitments
               where owner_id = any(%s) and made_at >= timestamptz '2026-09-01' order by id""", (ids,)).fetchall():
        out.append((owner, "commitment_made", made, f"Committed: {desc[:300]} (due {due:%d %b %Y})", "commitment", cid, "observed", "team", None,
                    f"commitment:{cid}:made"))
    for mid, held, title, att in c.execute(
            "select id, held_at, title, attendees from ss.meetings where held_at >= timestamptz '2026-10-01' and attendees && %s::int[] order by id",
            (ids,)).fetchall():
        for e in att:
            if e in ids:
                out.append((e, "meeting_attended", held, f"Attended: {title}", "meeting", mid, "observed", "team", None, f"meeting:{mid}:{e}"))
    notes = [  # employee-authored statements (stated), one private, one inferred risk
        (5, "note", ts("2026-11-06", 18), "Coastal asked about private-label tags; told them I'd check whether that is in scope.", "note", "n-5-1", "stated", "project", 3, "note:5:1"),
        (5, "note", ts("2026-11-07", 19), "Personal: need to discuss my leave in December with Rohan.", "note", "n-5-2", "stated", "private", None, "note:5:2"),
        (6, "note", ts("2026-11-08", 12), "Kurta size charts can't be finalised until the Narmada fit samples arrive; likely to slip past 12 Nov.", "note", "n-6-1",
         "inferred", "project", 1, "note:6:1"),
        (6, "note", ts("2026-11-08", 20), "Personal: interview with another company next week.", "note", "n-6-2", "stated", "private", None, "note:6:2"),
    ]
    out += notes
    n = 0
    for (emp, ev, at, summary, stype, sid, epi, priv, pid, key) in out:
        evidence = [] if stype == "note" else [{"table": {"task": "tasks", "commitment": "commitments", "meeting": "meetings"}[stype], "id": sid}]
        client = 1 if pid == 3 else None
        cur = c.execute("""insert into ss.work_journal(employee_id,event_type,occurred_at,summary,source_type,source_id,evidence,
                             epistemic_status,privacy,project_id,client_id,idempotency_key)
                           values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) on conflict (idempotency_key) do nothing""",
                        (emp, ev, at, summary, stype, str(sid), json.dumps(evidence), epi, priv, pid, client, key))
        n += cur.rowcount
    return n


if __name__ == "__main__":
    sys.exit(main())

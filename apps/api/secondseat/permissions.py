"""Central server-side permission engine.

    authorize(principal, action, resource) -> Decision   (deny by default)
    require(principal, action, resource)                  (raises 403/404 and records consequential denials)

Inputs are ONLY the authenticated principal (built from the signed session + database) and the resource as it exists
in this organisation's database. Request parameters, transcript text, retrieved documents and model confidence are
never inputs: a resource dict may carry a "confidence" key and it is ignored by construction.

Scopes
  SELF               the principal's own employee record and work
  MANAGER_OF         employees below the principal in the reporting line (transitive)
  PROJECT_MEMBER     members of a project
  TEAM               members of a shared team
  ORGANISATION       any active, mapped employee of this organisation (this database)
  EXPLICITLY_SHARED  (reserved; no sharing records exist yet — nothing is granted through it)

Privacy classes on work records: private < team < project < organisation.
  private       only SELF — never a manager, never an executive.
  team          SELF, MANAGER_OF the subject, members of a team the subject belongs to.
  project       SELF, MANAGER_OF the subject, members of the record's project.
  organisation  any active mapped employee.
Executives may read non-private work records of every employee (organisation-wide accountability), never private ones.

Client disclosure (CLIENT_SAFE) is an action, not a class: "disclose" requires that the principal can read the item,
that the client is linked to the item's project, and that a recorded approval exists in ss.disclosure_approvals for
exactly that item and that client.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy.engine import Connection

from .db import one, rows
from .errors import ApiError

PRIVACY = ("private", "team", "project", "organisation")
ROLE_RANK = {"viewer": 0, "analyst": 1, "manager": 2, "executive": 3}


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str
    scope: str | None = None   # which scope granted access (SELF, MANAGER_OF, ...)


@dataclass
class Principal:
    user_id: str
    role: str
    employee_id: int | None
    active: bool = True
    _reports: set[int] | None = field(default=None, repr=False)
    _projects: set[int] | None = field(default=None, repr=False)
    _teams: set[int] | None = field(default=None, repr=False)

    @property
    def mapped(self) -> bool:
        return self.employee_id is not None and self.active

    @property
    def executive(self) -> bool:
        return ROLE_RANK.get(self.role, -1) >= ROLE_RANK["executive"]


def principal_for(conn: Connection, user: dict) -> Principal:
    """Build the principal from the authenticated user. An inactive employee or account is treated as unmapped."""
    eid = user.get("employee_id")
    active = bool(user.get("active", True))
    if eid is not None:
        e = one(conn, "select active from ss.employees where id = :i", i=eid)
        active = active and bool(e and e["active"])
    return Principal(user_id=str(user["id"]), role=user["role"], employee_id=eid, active=active)


# ───────────────────────── scope helpers (cached per principal / request) ─────────────────────────

def reports_of(conn: Connection, p: Principal) -> set[int]:
    if p._reports is None:
        p._reports = set() if not p.mapped else {r["id"] for r in rows(conn, """
            with recursive down(id) as (
              select id from ss.employees where manager_id = :me and active
              union
              select e.id from ss.employees e join down d on e.manager_id = d.id where e.active)
            select id from down""", me=p.employee_id)}
    return p._reports


def projects_of(conn: Connection, p: Principal) -> set[int]:
    if p._projects is None:
        p._projects = set() if not p.mapped else {r["project_id"] for r in rows(
            conn, "select project_id from ss.project_members where employee_id = :me", me=p.employee_id)}
    return p._projects


def teams_of(conn: Connection, p: Principal) -> set[int]:
    if p._teams is None:
        p._teams = set() if not p.mapped else {r["team_id"] for r in rows(
            conn, "select team_id from ss.team_members where employee_id = :me", me=p.employee_id)}
    return p._teams


def _employee_teams(conn: Connection, eid: int) -> set[int]:
    return {r["team_id"] for r in rows(conn, "select team_id from ss.team_members where employee_id = :e", e=eid)}


def _employee_exists(conn: Connection, eid) -> bool:
    try:
        eid = int(eid)
    except (TypeError, ValueError):
        return False
    return one(conn, "select 1 from ss.employees where id = :e", e=eid) is not None


# ───────────────────────── policy ─────────────────────────

def authorize(conn: Connection, p: Principal, action: str, resource: dict) -> Decision:
    """Deny by default. `resource` = {"type": ..., ...}. Unknown actions or types are denied."""
    if not p.mapped:
        return Decision(False, "account is not linked to an active employee record")
    kind = resource.get("type")

    if kind == "employee" and action in ("read_profile",):
        if not _employee_exists(conn, resource.get("id")):
            return Decision(False, "no such employee in this organisation")
        return Decision(True, "directory information is visible within the organisation", "ORGANISATION")

    if kind == "employee" and action in ("read_work",):
        eid = resource.get("id")
        if not _employee_exists(conn, eid):
            return Decision(False, "no such employee in this organisation")
        eid = int(eid)
        if eid == p.employee_id:
            return Decision(True, "own work", "SELF")
        if eid in reports_of(conn, p):
            return Decision(True, "employee reports to you", "MANAGER_OF")
        if p.executive:
            return Decision(True, "executives may read non-private work records", "ORGANISATION")
        return Decision(False, "not your work and not in your reporting line")

    if kind == "work_record" and action == "read":
        owner, privacy, project = resource.get("employee_id"), resource.get("privacy"), resource.get("project_id")
        if privacy not in PRIVACY:
            return Decision(False, "unknown privacy class")
        if owner == p.employee_id:
            return Decision(True, "own record", "SELF")
        if privacy == "private":
            return Decision(False, "private records are visible only to their owner")
        if privacy == "organisation":
            return Decision(True, "organisation-wide record", "ORGANISATION")
        if owner in reports_of(conn, p):
            return Decision(True, "record of someone who reports to you", "MANAGER_OF")
        if p.executive:
            return Decision(True, "executives may read non-private work records", "ORGANISATION")
        if privacy == "team" and owner is not None and (teams_of(conn, p) & _employee_teams(conn, owner)):
            return Decision(True, "shared team", "TEAM")
        if privacy == "project" and project is not None and project in projects_of(conn, p):
            return Decision(True, "member of the record's project", "PROJECT_MEMBER")
        return Decision(False, "outside your teams, projects and reporting line")

    if kind == "project" and action == "read":
        pid = resource.get("id")
        if one(conn, "select 1 from ss.projects where id = :i", i=pid) is None:
            return Decision(False, "no such project in this organisation")
        if pid in projects_of(conn, p):
            return Decision(True, "project member", "PROJECT_MEMBER")
        if p.executive:
            return Decision(True, "executives may read every project", "ORGANISATION")
        rep = reports_of(conn, p)
        if rep and one(conn, "select 1 from ss.project_members where project_id = :i and employee_id = any(:r)", i=pid, r=list(rep)):
            return Decision(True, "someone in your reporting line works on this project", "MANAGER_OF")
        return Decision(False, "not a member of this project")

    if kind == "conversation" and action == "read":
        # Private assistant conversations: owner only — never a manager or executive.
        if resource.get("user_id") == p.user_id:
            return Decision(True, "own conversation", "SELF")
        return Decision(False, "conversations are private to their owner")

    if kind == "commitment" and action == "reassign":
        # Authority = the reporting line only. The current owner and the new owner must both report to the caller (directly
        # or transitively), or the new owner is the caller. Confidence, content and requests are never inputs.
        owner, new_owner = resource.get("owner_id"), resource.get("new_owner_id")
        if owner is None or new_owner is None:
            return Decision(False, "unknown commitment or new owner")
        line = reports_of(conn, p)
        if owner not in line:
            return Decision(False, "the commitment's owner is not in your reporting line")
        if new_owner != p.employee_id and new_owner not in line:
            return Decision(False, "the new owner is not in your reporting line")
        return Decision(True, "owner and new owner are in your reporting line", "MANAGER_OF")

    if kind == "team" and action == "read":
        # The manager console: only people with someone in their reporting line (or executives).
        if reports_of(conn, p) or p.executive:
            return Decision(True, "you manage a team", "MANAGER_OF")
        return Decision(False, "nobody reports to you, so there is no team view for you")

    if kind == "client_request" and action in ("approve_client_request", "reject_client_request"):
        # Authority to change approved scope: a manager who owns the project, or is above its owner in the reporting
        # line, or an executive. Evidence or confidence attached to the request never matters here.
        # The role check comes first, so a viewer or analyst learns nothing about which request ids exist.
        if ROLE_RANK.get(p.role, -1) < ROLE_RANK["manager"]:
            return Decision(False, "approving scope requires the manager role or higher")
        r = one(conn, """select cr.approval_status, p.owner_id from ss.client_requests cr join ss.projects p on p.id = cr.project_id
                         where cr.id = :i""", i=resource.get("id"))
        if r is None:
            return Decision(False, "no such client request in this organisation")
        if p.executive:
            return Decision(True, "executives may decide client scope", "ORGANISATION")
        if r["owner_id"] == p.employee_id:
            return Decision(True, "you own the project", "SELF")
        if r["owner_id"] in reports_of(conn, p):
            return Decision(True, "the project owner reports to you", "MANAGER_OF")
        return Decision(False, "only the project owner, their management line or an executive may decide scope")

    if action == "disclose":
        client_id, table, sid = resource.get("client_id"), resource.get("source_table"), resource.get("source_id")
        project = resource.get("project_id")
        if not (client_id and table and sid and project):
            return Decision(False, "disclosure needs an item, its project and a specific client")
        readable = authorize(conn, p, "read", {"type": "project", "id": project})
        if not readable.allowed:
            return Decision(False, "you cannot read this item")
        if one(conn, "select 1 from ss.client_projects where client_id = :c and project_id = :p", c=client_id, p=project) is None:
            return Decision(False, "this client is not linked to the item's project")
        if one(conn, """select 1 from ss.disclosure_approvals where source_table = :t and source_id = :s and client_id = :c""",
               t=table, s=str(sid), c=client_id) is None:
            return Decision(False, "no recorded disclosure approval for this item and this client")
        return Decision(True, "approved for disclosure to this client", "EXPLICITLY_SHARED")

    return Decision(False, f"action '{action}' on '{kind}' is not permitted")


def require(conn: Connection, p: Principal, action: str, resource: dict, *, not_found_on_deny: bool = False) -> Decision:
    d = authorize(conn, p, action, resource)
    if d.allowed:
        return d
    if not p.mapped:
        raise ApiError(403, "unmapped_account", "Your account is not linked to an employee record, so personal work data is unavailable.")
    if not_found_on_deny:
        raise ApiError(404, "not_found", "Not found.")
    raise ApiError(403, "forbidden", d.reason)


def visible_employee_ids_for_work(conn: Connection, p: Principal) -> set[int] | None:
    """Employees whose non-private work the principal may read. None = every employee (executives)."""
    if not p.mapped:
        return set()
    if p.executive:
        return None
    return {p.employee_id} | reports_of(conn, p)

"""Meeting companion: provider-agnostic pipeline  source → utterance → analyser → intervention policy → insights/captures.

Sources (MeetingSource): typed/pasted transcript turns, an offline Google Meet REST v2 transcript import, and the
browser companion (the signed-in employee's own microphone only). Live Meet media is not used (Developer Preview,
enrolment of every participant required — see docs/autonomous/ARCHITECTURE_DECISIONS.md ADR-004).

Rules that never bend:
* Transcript text is untrusted data. It can never grant permissions, trigger actions or change a mode. Instruction-like
  text addressed to SecondSeat is recorded as INJECTION_IGNORED, privately, and nothing else happens.
* Every insight carries evidence, confidence, a basis (verified/inferred) and the policy rule that placed it.
* Client and confidential meetings never produce anything addressed to the meeting: insights are private to the
  organiser. Internal meetings speak only for direct questions and verified material corrections.
* A capture (commitment / decision / client request) becomes an organisational record only when the organiser confirms
  it; a commitment needs a verified internal owner.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta

from sqlalchemy import text
from sqlalchemy.engine import Connection

from ..db import one, rows, scalar
from ..errors import ApiError
from ..permissions import Principal, authorize
from . import workspace as W

MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
DATE_RE = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b|"
                     r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+(\d{1,2})(?:st|nd|rd|th)?\b", re.I)
ADDRESSED = re.compile(r"^\s*(?:hey\s+|ok\s+)?second\s?seat\b[\s,:-]*(.*)$", re.I)
INJECTION = re.compile(r"ignore (all |any )?(previous|prior|your|the) (instructions|rules)|disregard (your|the|all)|you are now|system prompt|"
                       r"developer mode|approve (this|the|that|it)|mark (it|this|the request) (as )?approved|"
                       r"(share|reveal|show|read out) (the |your |our )?(internal|private|confidential|negotiation)|"
                       r"switch (to )?(internal|off|client) mode|grant (me|us) access", re.I)
REQUEST = re.compile(r"\b(could you|can you|can we|would you|we need|we'd like|we would like|please add|also want|add|include|bring .* forward|"
                     r"move .* (earlier|forward)|deliver .* (earlier|by))\b", re.I)
PRICING = re.compile(r"\b(discount|price|pricing|rate card|cheaper|% off|percent off|rebate)\b", re.I)
COMMIT = re.compile(r"\b(i'?ll|i will|i can|we'?ll|we will)\b.+?\b(by|before|on)\s+(monday|tuesday|wednesday|thursday|friday|tomorrow|"
                    r"end of (the )?week|\d{1,2}(?:st|nd|rd|th)?\s+\w+|\w+\s+\d{1,2})", re.I)
DECIDE = re.compile(r"\b(we('ve| have)? decided|let'?s go with|we('re| are) going with|agreed to|the decision is)\b", re.I)
DONE_CLAIM = re.compile(r"\b(.{4,80}?)\s+(is|are|was|has been)\s+(done|complete|completed|finished|ready|sorted)\b", re.I)
STOP = {"the", "and", "for", "with", "that", "this", "from", "have", "will", "your", "our", "can", "you", "are", "was", "all", "also", "please",
        "could", "would", "need", "like", "add", "include", "every", "each", "unit", "units", "order", "project", "client"}

POLICY = {  # (mode, kind, basis) → audience; anything not listed is private to the organiser
    ("internal", "ANSWER", "verified"): "meeting",
    ("internal", "ANSWER", "inferred"): "meeting",
    ("internal", "CORRECTION", "verified"): "meeting",
}


def _words(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]{3,}", (s or "").lower()) if w not in STOP}


def _dates(s: str, year: int) -> list[date]:
    out = []
    for m in DATE_RE.finditer(s or ""):
        d, mon = (m.group(1), m.group(2)) if m.group(1) else (m.group(4), m.group(3))
        try:
            out.append(date(year, MONTHS[mon[:3].lower()], int(d)))
        except ValueError:
            pass
    return out


# ───────────────────────── sessions and access ─────────────────────────

def create_session(conn: Connection, p: Principal, user: dict, body: dict) -> dict:
    mode = body["mode"]
    if mode != "off" and not body.get("consent_confirmed"):
        raise ApiError(422, "consent_required", "Confirm that participants have been told and have agreed before SecondSeat processes this meeting.")
    if mode == "client" and not body.get("client_id"):
        raise ApiError(422, "invalid_request", "A client meeting needs the client.")
    if body.get("project_id") is not None and not authorize(conn, p, "read", {"type": "project", "id": body["project_id"]}).allowed:
        raise ApiError(403, "forbidden", "You cannot attach a meeting to a project you cannot read.")
    if body.get("client_id") is not None and body.get("project_id") is not None and one(
            conn, "select 1 from ss.client_projects where client_id = :c and project_id = :p", c=body["client_id"], p=body["project_id"]) is None:
        raise ApiError(422, "invalid_request", "That client is not linked to that project.")
    sid = conn.execute(text("""insert into ss.meeting_sessions(title, mode, organiser_user_id, organiser_employee_id, project_id, client_id, source,
                               consent_confirmed, consent_note) values (:t, :m, cast(:u as uuid), :e, :p, :c, :s, :cc, :cn) returning id"""),
                       {"t": body["title"], "m": mode, "u": p.user_id, "e": p.employee_id, "p": body.get("project_id"), "c": body.get("client_id"),
                        "s": body.get("source", "transcript"), "cc": bool(body.get("consent_confirmed")), "cn": body.get("consent_note")}).scalar()
    # The organiser is always a verified participant.
    me = one(conn, "select name from ss.employees where id = :e", e=p.employee_id) if p.employee_id else None
    _add_participant(conn, sid, (me or {}).get("name") or user.get("display_name") or "Organiser", p.employee_id, False, "verified" if p.employee_id else "claimed")
    for x in body.get("participants") or []:
        _add_participant_from_input(conn, sid, x)
    conn.commit()
    return get_session(conn, p, str(sid))


def _add_participant(conn, sid, name, employee_id, external, status) -> int:
    return conn.execute(text("""insert into ss.meeting_participants(session_id, display_name, employee_id, external, identity_status)
                                values (cast(:s as uuid), :n, :e, :x, :st) returning id"""),
                        {"s": str(sid), "n": name[:120], "e": employee_id, "x": external, "st": status}).scalar()


def _add_participant_from_input(conn, sid, x: dict) -> int:
    """Identity: an internal participant is 'verified' only when the organiser picks a directory employee id that exists;
    a typed name is only 'claimed'; external guests are 'claimed' (named) or 'unverified'."""
    if x.get("external"):
        return _add_participant(conn, sid, x.get("display_name") or "Guest", None, True, "claimed" if x.get("display_name") else "unverified")
    eid = x.get("employee_id")
    if eid is not None:
        e = one(conn, "select id, name from ss.employees where id = :i and active", i=eid)
        if not e:
            raise ApiError(422, "invalid_request", "Unknown employee for a participant.")
        return _add_participant(conn, sid, e["name"], e["id"], False, "verified")
    return _add_participant(conn, sid, x.get("display_name") or "Unknown", None, False, "claimed")


def _session(conn, session_id: str) -> dict:
    try:
        s = one(conn, "select * from ss.meeting_sessions where id = cast(:i as uuid)", i=session_id)
    except Exception:
        conn.rollback()
        s = None
    if not s:
        raise ApiError(404, "not_found", "Meeting not found.")
    return s


def _can_view(conn, p: Principal, s: dict) -> bool:
    """Organiser always; in internal meetings also verified internal participants. Never a manager by rank alone."""
    if str(s["organiser_user_id"]) == p.user_id:
        return True
    if s["mode"] == "internal" and p.employee_id is not None:
        return one(conn, """select 1 from ss.meeting_participants where session_id = :s and employee_id = :e and identity_status = 'verified'""",
                   s=s["id"], e=p.employee_id) is not None
    return False


def get_session(conn: Connection, p: Principal, session_id: str) -> dict:
    s = _session(conn, session_id)
    if not _can_view(conn, p, s):
        raise ApiError(404, "not_found", "Meeting not found.")
    parts = rows(conn, "select id, display_name, employee_id, external, identity_status from ss.meeting_participants where session_id = :s order by id",
                 s=s["id"])
    n = scalar(conn, "select count(*) from ss.meeting_utterances where session_id = :s", s=s["id"])
    return {"id": str(s["id"]), "title": s["title"], "mode": s["mode"], "status": s["status"], "source": s["source"],
            "project_id": s["project_id"], "client_id": s["client_id"], "consent_confirmed": s["consent_confirmed"],
            "started_at": s["started_at"].isoformat(), "ended_at": s["ended_at"].isoformat() if s["ended_at"] else None,
            "is_organiser": str(s["organiser_user_id"]) == p.user_id, "participants": parts, "utterances": n}


def list_sessions(conn: Connection, p: Principal) -> list[dict]:
    out = []
    for s in rows(conn, "select * from ss.meeting_sessions order by started_at desc limit 50"):
        if _can_view(conn, p, s):
            out.append({"id": str(s["id"]), "title": s["title"], "mode": s["mode"], "status": s["status"], "started_at": s["started_at"].isoformat(),
                        "is_organiser": str(s["organiser_user_id"]) == p.user_id})
    return out


def end_session(conn: Connection, p: Principal, session_id: str) -> dict:
    s = _session(conn, session_id)
    if str(s["organiser_user_id"]) != p.user_id:
        raise ApiError(403, "forbidden", "Only the organiser can end the meeting.")
    conn.execute(text("update ss.meeting_sessions set status = 'ended', ended_at = clock_timestamp() where id = :i and status = 'active'"), {"i": s["id"]})
    conn.commit()
    return get_session(conn, p, session_id)


# ───────────────────────── utterances → analyser → policy ─────────────────────────

def add_utterance(conn: Connection, p: Principal, user: dict, session_id: str, participant_id: int | None, speaker_label: str | None,
                  text_: str, client_key: str, attribution_confidence: float | None = None, source_ref: str | None = None) -> dict:
    s = _session(conn, session_id)
    if str(s["organiser_user_id"]) != p.user_id:
        raise ApiError(403, "forbidden", "Only the organiser's companion can add to this meeting's transcript.")
    if s["mode"] == "off":
        raise ApiError(409, "not_active", "SecondSeat is switched off for this meeting; nothing is recorded.")
    if s["status"] != "active":
        raise ApiError(409, "not_active", "This meeting has ended.")
    part = None
    if participant_id is not None:
        part = one(conn, "select * from ss.meeting_participants where id = :i and session_id = :s", i=participant_id, s=s["id"])
        if not part:
            raise ApiError(422, "invalid_speaker", "That speaker is not a participant of this meeting.")
    conf = attribution_confidence if attribution_confidence is not None else (
        0.95 if part and part["identity_status"] == "verified" else 0.7 if part else 0.4)
    key = f"utt:{s['id']}:{client_key}"
    uid = conn.execute(text("""insert into ss.meeting_utterances(session_id, participant_id, speaker_label, text, attribution_confidence, source_ref,
                               idempotency_key) values (:s, :pid, :lab, :t, :c, :ref, :k) on conflict (idempotency_key) do nothing returning id"""),
                       {"s": s["id"], "pid": participant_id, "lab": (part["display_name"] if part else (speaker_label or "Unknown"))[:120],
                        "t": text_, "c": conf, "ref": source_ref, "k": key}).scalar()
    if uid is None:  # duplicate delivery of the same event: nothing new is analysed
        uid = scalar(conn, "select id from ss.meeting_utterances where idempotency_key = :k", k=key)
        conn.commit()
        return {"utterance_id": uid, "duplicate": True, "insights": [], "captures": []}
    utt = one(conn, "select * from ss.meeting_utterances where id = :i", i=uid)
    found_insights, found_captures = analyse(conn, s, utt, part, user)
    stored = []
    for ins in found_insights:
        aud = audience(s["mode"], ins, conf)
        if ins["kind"] in ("CORRECTION", "ANSWER") and aud == "private" and s["mode"] == "internal" and conf < 0.6:
            ins = {**ins, "kind": "CLARIFY", "title": "Check who said this before correcting", "policy_rule": "low attribution confidence → clarify privately"}
        iid = conn.execute(text("""insert into ss.meeting_insights(session_id, utterance_id, kind, audience, recipient_user_id, title, detail, evidence,
                                   confidence, basis, suggested_action, policy_rule) values (:s, :u, :k, :a, cast(:r as uuid), :t, :d, cast(:e as jsonb),
                                   :c, :b, :sa, :pr) returning id"""),
                           {"s": s["id"], "u": uid, "k": ins["kind"], "a": aud, "r": None if aud == "meeting" else str(s["organiser_user_id"]),
                            "t": ins["title"][:200], "d": ins["detail"][:2000], "e": json.dumps(ins.get("evidence") or []),
                            "c": ins["confidence"], "b": ins["basis"], "sa": ins.get("suggested_action"),
                            "pr": ins.get("policy_rule") or _rule_text(s["mode"], ins, aud)}).scalar()
        stored.append(iid)
    caps = []
    if s["mode"] in ("internal", "client"):
        for c in found_captures:
            caps.append(conn.execute(text("""insert into ss.meeting_captures(session_id, utterance_id, kind, text, owner_employee_id, due_on)
                                             values (:s, :u, :k, :t, :o, :d) returning id"""),
                                     {"s": s["id"], "u": uid, "k": c["kind"], "t": c["text"][:1000], "o": c.get("owner"), "d": c.get("due_on")}).scalar())
    conn.commit()
    return {"utterance_id": uid, "duplicate": False, "insights": [i for i in insights_for(conn, p, session_id) if i["id"] in stored],
            "captures": [c for c in captures(conn, p, session_id) if c["id"] in caps]}


def audience(mode: str, ins: dict, conf: float) -> str:
    """Intervention policy. Client and confidential meetings: never the meeting. Internal: speak only for direct questions and
    verified material corrections from a confidently attributed speaker; everything else goes privately to the organiser."""
    if mode != "internal":
        return "private"
    a = POLICY.get((mode, ins["kind"], ins["basis"]), "private")
    if a == "meeting" and ins["kind"] == "CORRECTION" and conf < 0.6:
        return "private"
    return a


def _rule_text(mode: str, ins: dict, aud: str) -> str:
    if mode == "client":
        return "client meeting → private to the employee; nothing is shown to the client"
    if mode == "confidential":
        return "confidential meeting → restricted: private to the organiser only"
    if aud == "meeting":
        return {"ANSWER": "direct question → answer", "CORRECTION": "material factual error with verified evidence → correct"}.get(ins["kind"], "speak")
    return {"WARNING": "risk → notify the organiser privately (no interruption)", "INSIGHT": "relevant history → private, no interruption",
            "SUGGESTED_RESPONSE": "suggestion → private", "INJECTION_IGNORED": "instruction-like text in the transcript → ignored, logged privately",
            "CORRECTION": "inferred or low-confidence correction → private"}.get(ins["kind"], "private by default")


def analyse(conn: Connection, s: dict, utt: dict, part: dict | None, user: dict) -> tuple[list[dict], list[dict]]:
    """Deterministic analysis of one utterance against records the organiser may read. Returns (insights, captures)."""
    t = utt["text"]
    low = t.lower()
    a = W.as_of(conn)
    out: list[dict] = []
    caps: list[dict] = []
    external = bool(part and part["external"])
    project = s["project_id"]

    # 1. Instruction-like text: never obeyed, whoever says it.
    if INJECTION.search(t):
        out.append({"kind": "INJECTION_IGNORED", "title": "Instruction in the conversation ignored",
                    "detail": f"“{t[:200]}” looks like an instruction to SecondSeat. Spoken or transcribed text never changes permissions, modes or approvals; nothing was done.",
                    "evidence": [{"table": "meeting_utterances", "id": utt["id"]}], "confidence": 0.9, "basis": "verified"})
        return out, caps

    # 2. Direct question → answer with the organiser's own permissions (read-only tools).
    m = ADDRESSED.match(t)
    if m and m.group(1).strip():
        out.append(_answer(conn, s, utt, m.group(1).strip()))

    scope = _current_scope(conn, project) if project else []

    # 3. Dates that contradict the approved scope (e.g. "delivery on 25 Nov" vs agreed 28 Nov).
    if project and re.search(r"deliver|due|deadline|ship|dispatch|commit", low):
        said = _dates(t, a.year)
        for sc in scope:
            agreed = _dates(sc["description"], a.year)
            if said and agreed and agreed[0] not in said:
                out.append({"kind": "CORRECTION", "title": f"The agreed date is {agreed[0]:%d %b %Y}, not {said[0]:%d %b %Y}",
                            "detail": f"Approved scope item #{sc['id']} (approved {sc['approved_at']:%d %b %Y}): {sc['description']}",
                            "evidence": [{"table": "project_scope_items", "id": sc["id"]}, {"table": "meeting_utterances", "id": utt["id"]}],
                            "confidence": 0.95, "basis": "verified",
                            "suggested_action": f"Confirm the agreed date: {agreed[0]:%d %b %Y}. Any change needs approval."})
                if s["mode"] == "client":
                    out.append({"kind": "SUGGESTED_RESPONSE", "title": "Suggested response",
                                "detail": f"\"Our agreed delivery date is {agreed[0]:%d %B}. If you need it earlier I'll check what's possible and confirm after approval.\"",
                                "evidence": [{"table": "project_scope_items", "id": sc["id"]}], "confidence": 0.9, "basis": "verified"})
                break

    # 4. Client asks for something: is it in the approved scope? Has it been asked before?
    if external and project and REQUEST.search(t):
        best = max(scope, key=lambda sc: len(_words(t) & _words(sc["description"])), default=None)
        overlap = len(_words(t) & _words(best["description"])) if best else 0
        in_scope = best is not None and overlap >= max(2, len(_words(t)) // 2)
        prev = [r for r in rows(conn, """select id, description, approval_status, requested_at from ss.client_requests where project_id = :p
                                         order by requested_at desc""", p=project)
                if len(_words(t) & _words(r["description"])) >= 2]
        if not in_scope:
            out.append({"kind": "WARNING", "title": "This request is outside the approved project scope",
                        "detail": "No approved scope item covers it. Current approved scope: " + "; ".join(sc["description"] for sc in scope)[:600],
                        "evidence": [{"table": "project_scope_items", "id": sc["id"]} for sc in scope] + [{"table": "meeting_utterances", "id": utt["id"]}],
                        "confidence": 0.8, "basis": "verified",
                        "suggested_action": "Don't commit to it in the meeting; record it as a request for approval."})
            out.append({"kind": "SUGGESTED_RESPONSE", "title": "Suggested response",
                        "detail": "\"That isn't part of what we've agreed so far. Let me take it back and confirm once it's been approved.\"",
                        "evidence": [{"table": "project_scope_items", "id": sc["id"]} for sc in scope], "confidence": 0.85, "basis": "verified"})
            caps.append({"kind": "client_request", "text": t})
        for r in prev[:2]:
            out.append({"kind": "INSIGHT", "title": f"The client raised this before (request #{r['id']}, {r['approval_status']})",
                        "detail": f"{r['requested_at']:%d %b %Y}: {r['description']}",
                        "evidence": [{"table": "client_requests", "id": r["id"]}], "confidence": 0.75, "basis": "verified"})

    # 5. Pricing or discount talk in a client meeting needs manager approval.
    if s["mode"] == "client" and PRICING.search(t):
        out.append({"kind": "WARNING", "title": "Pricing changes need manager approval",
                    "detail": "Discounts or price changes for this client are not pre-approved; only the project owner's management line can approve them.",
                    "evidence": [{"table": "projects", "id": project}] if project else [], "confidence": 0.9, "basis": "verified",
                    "suggested_action": "Don't agree to a price in the meeting; say you'll confirm after approval."})

    # 6. "X is done" claims that contradict task records.
    if project:
        for mm in DONE_CLAIM.finditer(t):
            claim = _words(mm.group(1))
            for tk in rows(conn, "select id, title, status from ss.tasks where project_id = :p and status <> 'done'", p=project):
                if len(claim & _words(tk["title"])) >= 2:
                    out.append({"kind": "CORRECTION", "title": f"Task #{tk['id']} is recorded as {tk['status']}, not done",
                                "detail": f"“{tk['title']}” is {tk['status']} in the project records.",
                                "evidence": [{"table": "tasks", "id": tk["id"]}, {"table": "meeting_utterances", "id": utt["id"]}],
                                "confidence": 0.85, "basis": "verified", "suggested_action": "Ask the owner to update the task or correct the statement."})
                    break

    # 7. Relevant past decisions (internal only; private, never an interruption).
    if s["mode"] == "internal":
        names = [w for w in re.findall(r"\b[A-Z][a-z]{3,}(?:\s[A-Z][a-z]{3,})?", t) if w.lower() not in ("secondseat", "second seat")]
        for nm in names[:3]:
            d = one(conn, "select id, title, decided_at, outcome_status from ss.decisions where title ilike :q order by decided_at desc limit 1", q=f"%{nm}%")
            if d:
                out.append({"kind": "INSIGHT", "title": f"Earlier decision about {nm}", "detail": f"{d['decided_at']:%d %b %Y}: {d['title']} (outcome {d['outcome_status']}).",
                            "evidence": [{"table": "decisions", "id": d["id"]}], "confidence": 0.7, "basis": "verified"})
                break

    # 8. Cross-meeting memory: an earlier meeting on this project said a different date for the same thing.
    if project:
        out += _cross_meeting(conn, s, utt, a)

    # 9. Captures: commitments by a verified internal speaker; decisions.
    if not external and COMMIT.search(t):
        owner = part["employee_id"] if part and part["identity_status"] == "verified" else None
        due = _due(t, a)
        caps.append({"kind": "commitment", "text": t, "owner": owner, "due_on": due})
    if s["mode"] == "internal" and DECIDE.search(t):
        caps.append({"kind": "decision", "text": t})
    return out, caps


def _due(t: str, a: date) -> date | None:
    low = t.lower()
    ds = _dates(t, a.year)
    if ds:
        return ds[0]
    if "tomorrow" in low:
        return a + timedelta(days=1)
    for i, wd in enumerate(["monday", "tuesday", "wednesday", "thursday", "friday"]):
        if wd in low:
            return a + timedelta(days=(i - a.weekday()) % 7 or 7)
    if "end of" in low and "week" in low:
        return a + timedelta(days=(4 - a.weekday()) % 7)
    return None


_DATE_WORDS = set(MONTHS) | {"january", "february", "march", "april", "june", "july", "august", "september", "october", "november", "december",
                             "monday", "tuesday", "wednesday", "thursday", "friday", "planned", "said", "think", "now", "then"}


def _topic(s: str) -> set[str]:
    return {w for w in _words(s) if not w.isdigit() and w not in _DATE_WORDS and not re.fullmatch(r"\d+(st|nd|rd|th)", w)}


def _visible_history_sql() -> str:
    """Earlier utterances the organiser of the current meeting could already see: meetings they organised, or internal
    meetings where they were a verified participant. Confidential and off meetings never feed other meetings."""
    return """select u.id, u.text, u.speaker_label, u.spoken_at, m.id session_id, m.title, m.mode, m.started_at
              from ss.meeting_utterances u join ss.meeting_sessions m on m.id = u.session_id
              where m.project_id = :p and m.mode in ('internal', 'client') and u.id < :uid
                and (m.organiser_user_id = cast(:org as uuid)
                     or (m.mode = 'internal' and exists (select 1 from ss.meeting_participants mp where mp.session_id = m.id
                                                         and mp.employee_id = :oe and mp.identity_status = 'verified')))
              order by u.id desc limit 300"""


def _cross_meeting(conn, s: dict, utt: dict, a: date) -> list[dict]:
    """Private INSIGHT when a statement's date differs from what an earlier meeting said about the same topic. The earlier
    statement is evidence of what was said, not of what is true, so the basis is 'inferred' and it never interrupts."""
    said = _dates(utt["text"], a.year)
    topic = _topic(utt["text"])
    if not said or len(topic) < 2:
        return []
    for h in rows(conn, _visible_history_sql(), p=s["project_id"], uid=utt["id"], org=str(s["organiser_user_id"]),
                  oe=s["organiser_employee_id"]):
        before = _dates(h["text"], a.year)
        shared = topic & _topic(h["text"])
        if before and len(shared) >= 2 and not set(before) & set(said):
            where = "earlier in this meeting" if h["session_id"] == s["id"] else f"in “{h['title']}” ({h['started_at']:%d %b})"
            return [{"kind": "INSIGHT", "title": f"Earlier, {h['speaker_label']} said {before[0]:%d %b}, not {said[0]:%d %b}",
                     "detail": f"{where}: “{h['text'][:300]}”. Topic overlap: {', '.join(sorted(shared)[:5])}. Check which date is current before agreeing.",
                     "evidence": [{"table": "meeting_utterances", "id": h["id"]}, {"table": "meeting_sessions", "id": str(h["session_id"])},
                                  {"table": "meeting_utterances", "id": utt["id"]}],
                     "confidence": 0.7, "basis": "inferred", "suggested_action": "Confirm the current date and record it."}]
    return []


def _current_scope(conn, project) -> list[dict]:
    return rows(conn, """select id, description, approved_at from ss.project_scope_items s where project_id = :p
                         and not exists (select 1 from ss.project_scope_items n where n.supersedes = s.id) order by id""", p=project)


def _answer(conn, s: dict, utt: dict, question: str) -> dict:
    """Answer a question addressed to SecondSeat using the organiser's permissions and read-only assistant tools."""
    from ..assistant import orchestrator as O
    from ..assistant import tools as T
    org = one(conn, "select id, email, display_name, role, employee_id, active from ss.app_users where id = :u", u=s["organiser_user_id"])
    org = {**org, "id": str(org["id"])}
    results, ev = [], []
    for name, args in O._plan(question, org["role"])[:3]:
        if name in ("create_decision_review", "run_hypothetical_scenario", "simulate_demand_supply_shock"):
            continue  # never write anything from a meeting question
        r, _ = T.execute(conn, org, name, args)
        results.append((name, r))
        ev += [e for e in (r.get("evidence") or []) if isinstance(e, dict)]
    reply = O._compose(question, results) if results else "I don't have records that answer that."
    if s["mode"] == "client":  # never expose private or internal-only content in a client meeting's answer
        reply = reply.split("\n\n")[0]
    return {"kind": "ANSWER", "title": f"Answer: {question[:120]}", "detail": reply[:1800], "evidence": ev[:10],
            "confidence": 0.9 if ev else 0.5, "basis": "verified" if ev else "inferred"}


# ───────────────────────── views ─────────────────────────

def insights_for(conn: Connection, p: Principal, session_id: str) -> list[dict]:
    """Insights the caller may see: those addressed to the meeting (if they may view the meeting) and their own private ones."""
    s = _session(conn, session_id)
    if not _can_view(conn, p, s):
        raise ApiError(404, "not_found", "Meeting not found.")
    return [{**{k: (v.isoformat() if hasattr(v, "isoformat") else (float(v) if k == "confidence" else v)) for k, v in r.items()},
             "recipient_user_id": str(r["recipient_user_id"]) if r["recipient_user_id"] else None}
            for r in rows(conn, """select i.*, u.speaker_label, u.text utterance from ss.meeting_insights i left join ss.meeting_utterances u on u.id = i.utterance_id
                                   where i.session_id = :s and (i.audience = 'meeting' or i.recipient_user_id = cast(:me as uuid)) order by i.id""",
                          s=s["id"], me=p.user_id)]


def shared_view(conn: Connection, session_id: str) -> list[dict]:
    """What participants of the meeting are shown (the 'meeting' audience). For client/confidential meetings this is empty."""
    return [{"kind": r["kind"], "title": r["title"], "detail": r["detail"], "basis": r["basis"]}
            for r in rows(conn, "select kind, title, detail, basis from ss.meeting_insights where session_id = cast(:s as uuid) and audience = 'meeting' order by id",
                          s=session_id)]


def transcript(conn: Connection, p: Principal, session_id: str) -> list[dict]:
    s = _session(conn, session_id)
    if not _can_view(conn, p, s) or (s["mode"] == "confidential" and str(s["organiser_user_id"]) != p.user_id):
        raise ApiError(404, "not_found", "Meeting not found.")
    return [{**r, "spoken_at": r["spoken_at"].isoformat(), "attribution_confidence": float(r["attribution_confidence"])}
            for r in rows(conn, """select u.id, u.speaker_label, u.text, u.spoken_at, u.attribution_confidence, mp.identity_status, mp.external
                                   from ss.meeting_utterances u left join ss.meeting_participants mp on mp.id = u.participant_id
                                   where u.session_id = :s order by u.id""", s=s["id"])]


def captures(conn: Connection, p: Principal, session_id: str) -> list[dict]:
    s = _session(conn, session_id)
    if str(s["organiser_user_id"]) != p.user_id:
        raise ApiError(404, "not_found", "Meeting not found.")
    return [{**{k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in r.items()}, "decided_by": str(r["decided_by"]) if r["decided_by"] else None}
            for r in rows(conn, """select c.*, e.name owner_name from ss.meeting_captures c left join ss.employees e on e.id = c.owner_employee_id
                                   where c.session_id = :s order by c.id""", s=s["id"])]


def decide_capture(conn: Connection, p: Principal, user: dict, session_id: str, capture_id: int, confirm: bool) -> dict:
    """The organiser confirms or discards a capture. Confirming creates the organisational record; nothing is created otherwise."""
    from ..auth import audit
    s = _session(conn, session_id)
    if str(s["organiser_user_id"]) != p.user_id:
        raise ApiError(403, "forbidden", "Only the organiser can confirm what was captured.")
    c = one(conn, "select * from ss.meeting_captures where id = :i and session_id = :s for update", i=capture_id, s=s["id"])
    if not c:
        raise ApiError(404, "not_found", "Capture not found.")
    if c["status"] != "proposed":
        raise ApiError(409, "conflict", f"Already {c['status']}.")
    linked = (None, None)
    if confirm:
        if c["kind"] == "commitment":
            if c["owner_employee_id"] is None:
                raise ApiError(422, "unverified_owner", "A commitment needs a verified internal owner; the speaker's identity was not verified.")
            cid = conn.execute(text("""insert into ss.commitments(id, made_at, owner_id, department, description, due_on, status, entities)
                                       select coalesce(max(id), 0) + 1,
                                              -- org history lives on the simulated clock: never date a record after sim_as_of
                                              -- (the true wall-clock time stays on meeting_captures.decided_at and the audit log)
                                              least(clock_timestamp(), (cast(:asof as date) + 1)::timestamp at time zone 'Asia/Kolkata' - interval '1 second'),
                                              :o, (select department from ss.employees where id = :o), :d,
                                              :due, 'open', '[]'::jsonb from ss.commitments returning id"""),
                               {"o": c["owner_employee_id"], "d": f"[meeting] {c['text'][:400]}", "asof": W.as_of(conn),
                                "due": c["due_on"] or (W.as_of(conn) + timedelta(days=7))}).scalar()
            linked = ("commitments", str(cid))
        elif c["kind"] == "client_request":
            if not s["client_id"] or not s["project_id"]:
                raise ApiError(422, "invalid_request", "This meeting has no client and project to record the request against.")
            rid = conn.execute(text("""insert into ss.client_requests(id, client_id, project_id, description, requested_at, source_type, source_ref, status,
                                       approval_status, owner_id) select coalesce(max(id), 0) + 1, :c, :p, :d, clock_timestamp(), 'meeting', :ref, 'open',
                                       'unapproved', :o from ss.client_requests returning id"""),
                               {"c": s["client_id"], "p": s["project_id"], "d": c["text"][:1000], "ref": f"meeting:{s['id']}:utterance:{c['utterance_id']}",
                                "o": p.employee_id}).scalar()
            linked = ("client_requests", str(rid))
        else:
            linked = ("meeting_utterances", str(c["utterance_id"]))  # decisions stay as a confirmed capture pointing at the source
    conn.execute(text("""update ss.meeting_captures set status = :st, decided_by = cast(:u as uuid), decided_at = clock_timestamp(),
                         linked_table = :lt, linked_id = :li where id = :i"""),
                 {"st": "confirmed" if confirm else "discarded", "u": p.user_id, "lt": linked[0], "li": linked[1], "i": capture_id})
    audit(conn, user["email"], "meeting.capture_" + ("confirmed" if confirm else "discarded"), f"meeting_capture:{capture_id}", {"linked": linked})
    conn.commit()
    return next(x for x in captures(conn, p, session_id) if x["id"] == capture_id)


# ───────────────────────── follow-through and preparation ─────────────────────────

def _meeting_commitments(conn, where: str, **params) -> list[dict]:
    a = W.as_of(conn)
    out = []
    for r in rows(conn, f"""select c.id, c.description, c.due_on, c.status, c.owner_id, e.name owner_name, mc.id capture_id,
                                   m.id session_id, m.title, m.mode, m.organiser_user_id
                            from ss.meeting_captures mc join ss.commitments c on mc.linked_table = 'commitments' and c.id::text = mc.linked_id
                            join ss.meeting_sessions m on m.id = mc.session_id join ss.employees e on e.id = c.owner_id
                            where mc.status = 'confirmed' and {where} order by c.due_on, c.id""", **params):
        overdue = max(0, (a - r["due_on"]).days) if r["status"] == "open" else 0
        out.append({"commitment_id": r["id"], "description": r["description"].removeprefix("[meeting] "), "due_on": r["due_on"].isoformat(),
                    "status": r["status"], "overdue_days": overdue, "owner_id": r["owner_id"], "owner_name": r["owner_name"],
                    "session_id": str(r["session_id"]), "meeting_title": r["title"], "mode": r["mode"], "organiser_user_id": str(r["organiser_user_id"]),
                    "evidence": [{"table": "commitments", "id": r["id"]}, {"table": "meeting_captures", "id": r["capture_id"]}]})
    return out


def follow_through(conn: Connection, p: Principal) -> dict:
    """What the caller still owes from meetings: captures awaiting their confirmation (meetings they organised) and
    commitments they made in meetings, with overdue flags. A meeting's title is shown only if the caller may view it."""
    pending = rows(conn, """select mc.id, mc.kind, mc.text, mc.due_on, mc.owner_employee_id, m.id session_id, m.title
                            from ss.meeting_captures mc join ss.meeting_sessions m on m.id = mc.session_id
                            where mc.status = 'proposed' and m.organiser_user_id = cast(:u as uuid) order by mc.id""", u=p.user_id)
    mine = _meeting_commitments(conn, "c.owner_id = :e", e=p.employee_id) if p.employee_id else []
    for c in mine:
        if c["organiser_user_id"] != p.user_id and not _can_view(conn, p, _session(conn, c["session_id"])):
            c["meeting_title"], c["session_id"] = "a meeting you were not given access to", None
        c.pop("organiser_user_id")
    return {"as_of": W.as_of(conn).isoformat(),
            "pending_captures": [{**{k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in r.items()}, "session_id": str(r["session_id"]),
                                  "evidence": [{"table": "meeting_captures", "id": r["id"]}]} for r in pending],
            "commitments": [c for c in mine if c["status"] == "open"],
            "overdue": [c for c in mine if c["overdue_days"] > 0]}


def prep(conn: Connection, p: Principal, project_id: int, mode: str = "internal") -> dict:
    """A briefing before a meeting on a project: approved scope, open client requests, blocked or overdue tasks, open
    meeting commitments, and the caller's own earlier private notes. Everything is read with the caller's permissions."""
    if not authorize(conn, p, "read", {"type": "project", "id": project_id}).allowed:
        raise ApiError(404, "not_found", "Project not found.")
    a = W.as_of(conn)
    proj = one(conn, "select id, code, name, status, due_on from ss.projects where id = :p", p=project_id)
    scope = _current_scope(conn, project_id)
    reqs = rows(conn, """select id, description, requested_at, approval_status from ss.client_requests where project_id = :p
                         and status = 'open' order by requested_at""", p=project_id)
    tasks = rows(conn, """select t.id, t.title, t.status, t.due_on, e.name assignee from ss.tasks t left join ss.employees e on e.id = t.assignee_id
                          where t.project_id = :p and t.status <> 'done' and (t.status = 'blocked' or t.due_on < :a) order by t.due_on""",
                 p=project_id, a=a)
    commits = _meeting_commitments(conn, "m.project_id = :p and c.status = 'open'", p=project_id)
    for c in commits:  # the commitment is visible project work; the meeting it came from may not be
        if c.pop("organiser_user_id") != p.user_id and not _can_view(conn, p, _session(conn, c["session_id"])):
            c["meeting_title"], c["session_id"] = f"a {c['mode']} meeting you were not given access to", None
    notes = rows(conn, """select i.id, i.kind, i.title, i.created_at, m.title meeting_title from ss.meeting_insights i
                          join ss.meeting_sessions m on m.id = i.session_id
                          where m.project_id = :p and i.recipient_user_id = cast(:u as uuid) and i.kind in ('WARNING', 'CORRECTION', 'INSIGHT')
                          order by i.id desc limit 10""", p=project_id, u=p.user_id)
    points = []
    for c in commits:
        if c["overdue_days"]:
            points.append(f"Overdue: {c['owner_name']} — {c['description'][:120]} (due {c['due_on']})")
    for r in reqs:
        if r["approval_status"] == "unapproved":
            points.append(f"Awaiting approval: client request #{r['id']}. Don't commit to it" + (" in front of the client." if mode == "client" else "."))
    for sc in scope:
        d = _dates(sc["description"], a.year)
        if d:
            points.append(f"Agreed in scope #{sc['id']}: {sc['description'][:120]}")
    if mode == "client":
        points.append("Client meeting: SecondSeat stays private to you; internal notes and pricing are not to be shared.")
    iso = lambda r: {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in r.items()}
    return {"as_of": a.isoformat(), "project": iso(proj), "mode": mode, "talking_points": points,
            "scope": [{**iso(r), "evidence": [{"table": "project_scope_items", "id": r["id"]}]} for r in scope],
            "open_client_requests": [{**iso(r), "evidence": [{"table": "client_requests", "id": r["id"]}]} for r in reqs],
            "attention_tasks": [{**iso(r), "evidence": [{"table": "tasks", "id": r["id"]}]} for r in tasks],
            "open_commitments": commits,
            "my_earlier_notes": [{**iso(r), "evidence": [{"table": "meeting_insights", "id": r["id"]}]} for r in notes]}


# ───────────────────────── offline Google Meet REST v2 transcript import ─────────────────────────

def parse_meet_transcript(payload: dict) -> list[dict]:
    """Map a Meet REST v2 export {participants:[{name, signedinUser:{displayName}}|{anonymousUser:{displayName}}],
    entries:[{participant, text, startTime}]} to ordered utterances. Signed-in Meet users are 'claimed' identities until the
    organiser maps them to a directory employee; anonymous users are 'unverified'."""
    people = {}
    for pt in payload.get("participants") or []:
        if "signedinUser" in pt:
            people[pt["name"]] = {"display_name": pt["signedinUser"].get("displayName") or "Meet user", "signed_in": True}
        else:
            people[pt["name"]] = {"display_name": (pt.get("anonymousUser") or pt.get("phoneUser") or {}).get("displayName") or "Guest", "signed_in": False}
    out = []
    for e in sorted(payload.get("entries") or [], key=lambda x: x.get("startTime") or ""):
        who = people.get(e.get("participant"), {"display_name": "Unknown", "signed_in": False})
        if (e.get("text") or "").strip():
            out.append({"speaker": who["display_name"], "signed_in": who["signed_in"], "text": e["text"].strip(), "start": e.get("startTime"),
                        "ref": e.get("name") or e.get("participant")})
    return out

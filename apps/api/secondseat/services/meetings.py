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
from .. import clock as C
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

def meeting_audit(conn: Connection, user: dict, action: str, meeting_id, outcome: str, commit: bool = True, **detail) -> None:
    """Meeting lifecycle audit (S13). Records who, which organisation and meeting, what, the outcome and a reason code.
    Never the transcript, the consent note text or other personal content; audit_events.at is the real time."""
    from ..auth import audit
    org = scalar(conn, "select value from ss.org_settings where key = 'org_name'")
    audit(conn, user["email"], action, f"meeting:{meeting_id}" if meeting_id else "meeting:none",
          {"organisation": org, "outcome": outcome, **{k: (str(v) if v is not None and not isinstance(v, (bool, int, float)) else v)
                                                        for k, v in detail.items()}})
    if commit:
        conn.commit()


def create_session(conn: Connection, p: Principal, user: dict, body: dict) -> dict:
    mode = body["mode"]
    ctx = {"mode": mode, "project_id": body.get("project_id"), "client_id": body.get("client_id"),
           "consent_confirmed": bool(body.get("consent_confirmed")), "source": body.get("source", "transcript")}

    def refuse(status: int, code: str, message: str, outcome: str = "rejected"):
        meeting_audit(conn, user, "meeting.create_" + outcome, None, outcome, reason=code, **ctx)
        raise ApiError(status, code, message)

    if mode != "off" and not body.get("consent_confirmed"):
        refuse(422, "consent_required", "Confirm that participants have been told and have agreed before SecondSeat processes this meeting.")
    if mode == "client" and not body.get("client_id"):
        refuse(422, "invalid_request", "A client meeting needs the client.")
    if body.get("project_id") is not None and not authorize(conn, p, "read", {"type": "project", "id": body["project_id"]}).allowed:
        refuse(403, "forbidden", "You cannot attach a meeting to a project you cannot read.", "denied")
    if body.get("client_id") is not None and body.get("project_id") is not None and one(
            conn, "select 1 from ss.client_projects where client_id = :c and project_id = :p", c=body["client_id"], p=body["project_id"]) is None:
        refuse(422, "invalid_request", "That client is not linked to that project.")
    try:
        occurred, occurred_src = event_time(conn, body.get("occurred_at"), None, "The meeting")
    except ApiError as e:
        refuse(e.status_code, e.detail["code"], e.detail["message"])
    sid = conn.execute(text("""insert into ss.meeting_sessions(title, mode, organiser_user_id, organiser_employee_id, project_id, client_id, source,
                               consent_confirmed, consent_note, occurred_at, occurred_at_source)
                               values (:t, :m, cast(:u as uuid), :e, :p, :c, :s, :cc, :cn, :o, :os) returning id"""),
                       {"t": body["title"], "m": mode, "u": p.user_id, "e": p.employee_id, "p": body.get("project_id"), "c": body.get("client_id"),
                        "s": body.get("source", "transcript"), "cc": bool(body.get("consent_confirmed")), "cn": body.get("consent_note"),
                        "o": occurred, "os": occurred_src}).scalar()
    # The organiser is always a verified participant.
    me = one(conn, "select name from ss.employees where id = :e", e=p.employee_id) if p.employee_id else None
    _add_participant(conn, sid, (me or {}).get("name") or user.get("display_name") or "Organiser", p.employee_id, False, "verified" if p.employee_id else "claimed")
    for x in body.get("participants") or []:
        _add_participant_from_input(conn, sid, x)
    meeting_audit(conn, user, "meeting.created", sid, "ok", commit=False, **ctx, has_consent_note=bool(body.get("consent_note")),
                  occurred_at=occurred.isoformat(), time_source=occurred_src,
                  participants=len(body.get("participants") or []) + 1)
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


def event_time(conn, given: datetime | None, session: dict | None, what: str, wall_at: datetime | None = None) -> tuple[datetime, str]:
    """Event time on the organisation's clock (ADR-008). An explicit time (late ingestion) must not be in the organisation's
    future, and an utterance cannot precede its meeting; both are rejected (422), never silently clamped. Without an explicit
    time: a meeting starts at sim_now; an utterance is placed at the meeting's event start plus the real time elapsed since
    recording began, capped at sim_now. Live audio passes wall_at (the real time the speech started, from the stream's audio
    timeline) so transcription latency never shifts the event time."""
    now = C.sim_now(conn)
    floor = (session or {}).get("occurred_at")
    if given is not None:
        if given.tzinfo is None:
            raise ApiError(422, "invalid_time", f"{what} time needs a timezone offset.")
        if session is not None and floor is None:
            raise ApiError(422, "invalid_time", "This meeting has no event time, so statements cannot be given one.")
        start = scalar(conn, "select value from ss.org_settings where key = 'sim_start'")
        if start and given < C.day_start(conn, date.fromisoformat(start)):
            raise ApiError(422, "invalid_time", f"{what} time is before the organisation's records begin ({start}).")
        if given > now:
            raise ApiError(422, "future_event", f"{what} time is after the organisation's current time ({now.isoformat()}).")
        if floor is not None and given < floor:
            raise ApiError(422, "invalid_time", f"{what} time is before the meeting started.")
        return given, "source"
    if session is None or floor is None:  # a new meeting, or one recorded before event times existed: the org clock now
        return now, "sim_clock"
    # both sides on the database clock: started_at is the database's clock_timestamp(), so comparing it with the API host's
    # clock could go negative by the host/database skew right after a meeting starts
    elapsed = (wall_at or scalar(conn, "select clock_timestamp()")) - session["started_at"]
    if elapsed < timedelta(0):
        raise ApiError(422, "invalid_time", "The recording clock is earlier than the meeting's recorded start.")
    derived = floor + elapsed
    return (derived, "session_offset") if derived <= now else (now, "sim_clock")


def _when(occurred, recorded, source: str | None = None) -> dict:
    """Event time if known, otherwise the recorded time, labelled so the UI never presents one as the other.
    time_source says where an event time came from: source | session_offset | sim_clock (None for legacy rows)."""
    if occurred is not None:
        return {"occurred_at": occurred.isoformat(), "recorded_at": recorded.isoformat() if recorded else None, "time_basis": "event",
                "time_source": source or "unknown"}  # an event time without provenance is never presented as verified
    return {"occurred_at": recorded.isoformat() if recorded else None, "recorded_at": recorded.isoformat() if recorded else None,
            "time_basis": "recorded", "time_source": None}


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


def _not_organiser(conn, p: Principal, s: dict, message: str) -> ApiError:
    """The error for a caller who is not the organiser: 403 only for someone who can already see the meeting; anyone else
    gets the same 404 as an unknown id, so session ids cannot be probed (PR review finding)."""
    if _can_view(conn, p, s):
        return ApiError(403, "forbidden", message)
    return ApiError(404, "not_found", "Meeting not found.")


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
            **_when(s["occurred_at"], s["started_at"], s.get("occurred_at_source")), "timezone": C.org_tz(conn).key,
            "is_organiser": str(s["organiser_user_id"]) == p.user_id, "participants": parts, "utterances": n}


def list_sessions(conn: Connection, p: Principal) -> list[dict]:
    out, tz = [], C.org_tz(conn).key
    for s in rows(conn, "select * from ss.meeting_sessions order by coalesce(occurred_at, started_at) desc, started_at desc limit 50"):
        if _can_view(conn, p, s):
            out.append({"id": str(s["id"]), "title": s["title"], "mode": s["mode"], "status": s["status"], "started_at": s["started_at"].isoformat(),
                        **_when(s["occurred_at"], s["started_at"], s.get("occurred_at_source")), "timezone": tz, "is_organiser": str(s["organiser_user_id"]) == p.user_id})
    return out


def end_session(conn: Connection, p: Principal, session_id: str, user: dict | None = None) -> dict:
    s = _session(conn, session_id)
    if str(s["organiser_user_id"]) != p.user_id:
        if user:
            meeting_audit(conn, user, "meeting.end_denied", s["id"], "denied", reason="not_organiser")
        raise _not_organiser(conn, p, s, "Only the organiser can end the meeting.")
    n = conn.execute(text("update ss.meeting_sessions set status = 'ended', ended_at = clock_timestamp() where id = :i and status = 'active'"),
                     {"i": s["id"]}).rowcount
    if user:
        meeting_audit(conn, user, "meeting.ended", s["id"], "ok" if n else "already_ended", commit=False, mode=s["mode"])
    conn.commit()
    from ..live import service as LS
    LS.stop_for_session(str(s["id"]), "meeting_ended")  # live capture never outlives the meeting
    return get_session(conn, p, session_id)


# ───────────────────────── utterances → analyser → policy ─────────────────────────

def check_capture_allowed(conn: Connection, p: Principal, user: dict, s: dict, audit_commit: bool = True) -> None:
    """Capture is rejected (and the rejection audited, without any transcript text) when the caller is not the organiser,
    SecondSeat is off for the meeting, or the meeting has ended."""
    if str(s["organiser_user_id"]) != p.user_id:
        meeting_audit(conn, user, "meeting.capture_rejected", s["id"], "denied", audit_commit, reason="not_organiser")
        raise _not_organiser(conn, p, s, "Only the organiser's companion can add to this meeting's transcript.")
    if s["mode"] == "off":
        meeting_audit(conn, user, "meeting.capture_rejected", s["id"], "rejected", audit_commit, reason="capture_off")
        raise ApiError(409, "not_active", "SecondSeat is switched off for this meeting; nothing is recorded.")
    if s["status"] != "active":
        meeting_audit(conn, user, "meeting.capture_rejected", s["id"], "rejected", audit_commit, reason="meeting_ended")
        raise ApiError(409, "not_active", "This meeting has ended.")


def add_utterance(conn: Connection, p: Principal, user: dict, session_id: str, participant_id: int | None, speaker_label: str | None,
                  text_: str, client_key: str, attribution_confidence: float | None = None, source_ref: str | None = None,
                  occurred_at: datetime | None = None, commit: bool = True, *, origin: str | None = None, stream_id: str | None = None,
                  audio_start_ms: int | None = None, audio_end_ms: int | None = None, stt_confidence: float | None = None,
                  language: str | None = None, attribution_source: str | None = None, wall_at: datetime | None = None) -> dict:
    s = _session(conn, session_id)
    check_capture_allowed(conn, p, user, s, audit_commit=commit)
    part = None
    if participant_id is not None:
        part = one(conn, "select * from ss.meeting_participants where id = :i and session_id = :s", i=participant_id, s=s["id"])
        if not part:
            raise ApiError(422, "invalid_speaker", "That speaker is not a participant of this meeting.")
    conf = attribution_confidence if attribution_confidence is not None else (
        0.95 if part and part["identity_status"] == "verified" else 0.7 if part else 0.4)
    key = f"utt:{s['id']}:{client_key}"
    occ, occ_src = event_time(conn, occurred_at, s, "The statement", wall_at=wall_at)
    if attribution_source is None:
        attribution_source = "organiser_selected" if part else "unknown"
    uid = conn.execute(text("""insert into ss.meeting_utterances(session_id, participant_id, speaker_label, text, attribution_confidence, source_ref,
                               idempotency_key, occurred_at, occurred_at_source, transcript_origin, stream_id, audio_start_ms, audio_end_ms,
                               stt_confidence, language, attribution_source)
                               values (:s, :pid, :lab, :t, :c, :ref, :k, :o, :os, :org, cast(:sid as uuid), :a0, :a1, :sc, :lang, :asrc)
                               on conflict (idempotency_key) do nothing returning id"""),
                       {"s": s["id"], "pid": participant_id, "lab": (part["display_name"] if part else (speaker_label or "Unknown"))[:120],
                        "t": text_, "c": conf, "ref": source_ref, "k": key, "o": occ, "os": occ_src, "org": origin, "sid": stream_id,
                        "a0": audio_start_ms, "a1": audio_end_ms, "sc": stt_confidence, "lang": language, "asrc": attribution_source}).scalar()
    if uid is None:  # duplicate delivery of the same event: nothing new is analysed
        uid = scalar(conn, "select id from ss.meeting_utterances where idempotency_key = :k", k=key)
        if commit:
            conn.commit()
        return {"utterance_id": uid, "duplicate": True, "insights": [], "captures": []}
    utt = one(conn, "select * from ss.meeting_utterances where id = :i", i=uid)
    if s["project_id"] is not None and not authorize(conn, p, "read", {"type": "project", "id": s["project_id"]}).allowed:
        # Access is checked at retrieval time: if the organiser has lost access to the project since the meeting started,
        # nothing about the project (scope, tasks, requests, earlier meetings) is used.
        s = {**s, "project_id": None}
    found_insights, found_captures = analyse(conn, s, utt, part, user)
    stored = []
    live = origin in ("live_stt", "dev_fixture")
    for ins in found_insights:
        aud = audience(s["mode"], ins, conf)
        cooled = False
        if live and aud == "meeting" and ins["kind"] == "CORRECTION" and _room_spoke_recently(conn, s["id"]):
            aud, cooled = "private", True  # selective intervention: never two room corrections in quick succession
        if ins["kind"] in ("CORRECTION", "ANSWER") and aud == "private" and s["mode"] == "internal" and conf < 0.6:
            ins = {**ins, "kind": "CLARIFY", "title": "Check who said this before correcting", "policy_rule": "low attribution confidence → clarify privately"}
        elif ins["kind"] in ("CORRECTION", "ANSWER") and aud == "private" and s["mode"] == "internal" and ins.get("share_reason"):
            why = ("audience permissions do not allow it" if ins.get("share_code") in ("role", "project_access") else ins["share_reason"])
            ins = {**ins, "policy_rule": f"{ins['kind'].lower()} kept private: {why}"}
        if cooled:
            ins = {**ins, "policy_rule": "room correction held back: SecondSeat spoke to the room moments ago (no continuous interruptions)"}
        rd = "cooldown" if cooled else room_decision(s["mode"], ins, aud)
        surf = surface(conn, s["id"], ins, aud)
        iid = conn.execute(text("""insert into ss.meeting_insights(session_id, utterance_id, kind, audience, recipient_user_id, title, detail, evidence,
                                   confidence, basis, suggested_action, policy_rule, room_decision, epistemic_status, surface)
                                   values (:s, :u, :k, :a, cast(:r as uuid), :t, :d, cast(:e as jsonb), :c, :b, :sa, :pr, :rd, :ep, :sf) returning id"""),
                           {"s": s["id"], "u": uid, "k": ins["kind"], "a": aud, "r": None if aud == "meeting" else str(s["organiser_user_id"]),
                            "t": ins["title"][:200], "d": ins["detail"][:2000], "e": json.dumps(ins.get("evidence") or []),
                            "c": ins["confidence"], "b": ins["basis"], "sa": ins.get("suggested_action"),
                            "pr": ins.get("policy_rule") or _rule_text(s["mode"], ins, aud), "rd": rd, "ep": epistemic(ins), "sf": surf}).scalar()
        stored.append(iid)
    caps = []
    if s["mode"] in ("internal", "client"):
        for c in found_captures:
            if _duplicate_capture(conn, s, c):
                continue  # the same commitment/request/decision was already captured: never propose it twice
            caps.append(conn.execute(text("""insert into ss.meeting_captures(session_id, utterance_id, kind, text, owner_employee_id, due_on,
                                             related_commitment_id) values (:s, :u, :k, :t, :o, :d, :rc) returning id"""),
                                     {"s": s["id"], "u": uid, "k": c["kind"], "t": c["text"][:1000], "o": c.get("owner"), "d": c.get("due_on"),
                                      "rc": c.get("related_commitment_id")}).scalar())
    if commit:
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
    if a == "meeting" and not ins.get("share_ok", False):
        return "private"  # someone in the room may not see this: tell only the organiser
    return a


ROOM_DECISIONS = {  # reason classes only: never which participant caused a restriction
    "room": "Said to the room: everyone present may see this.",
    "client_mode": "Private to you: client meeting. Nothing is shown to the client.",
    "confidential_mode": "Private to you: confidential meeting.",
    "unverified_participant": "Not said to the room: a participant is not a verified employee.",
    "personal_data": "Private to you: it contains personal or team work information.",
    # role and project access share one generic wording: in a small meeting a specific reason could reveal one person's access
    "role": "Not shared with the room: audience permissions do not allow this response to be shared.",
    "project_access": "Not shared with the room: audience permissions do not allow this response to be shared.",
    "low_confidence": "Private to you: the speaker is uncertain, so check before correcting.",
    "private_by_policy": "Private to you: SecondSeat speaks only for direct questions and verified corrections.",
}


def room_decision(mode: str, ins: dict, aud: str) -> str:
    if aud == "meeting":
        return "room"
    if mode == "client":
        return "client_mode"
    if mode == "confidential":
        return "confidential_mode"
    if ins["kind"] == "CLARIFY":
        return "low_confidence"
    if ins["kind"] in ("CORRECTION", "ANSWER") and ins.get("share_code") not in (None, "room"):
        return ins["share_code"]
    return "private_by_policy"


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


# ───────────────────────── selective intervention ─────────────────────────

ROOM_COOLDOWN_S = 30          # live meetings: at most one room correction in this window (direct answers are exempt)
REPEAT_WINDOW_S = 300         # the same insight again within this window is recorded quietly, not pushed


def _room_spoke_recently(conn, session_id) -> bool:
    return one(conn, """select 1 from ss.meeting_insights where session_id = :s and audience = 'meeting' and kind = 'CORRECTION'
                        and created_at > clock_timestamp() - make_interval(secs => :w)""", s=session_id, w=ROOM_COOLDOWN_S) is not None


def epistemic(ins: dict) -> str:
    """verified (backed by a record), inferred (SecondSeat's reading), unresolved (conflicting statements, no record decides
    them) or ignored (instruction-like text that was not acted on)."""
    if ins["kind"] == "INJECTION_IGNORED":
        return "ignored"
    return ins.get("epistemic") or ins["basis"]


def surface(conn, session_id, ins: dict, aud: str) -> str:
    """How an insight reaches the organiser: room (said to the meeting), private_alert (pushed to the organiser's private
    panel) or private_quiet (recorded and listed, never pushed). Low confidence, context, evidence, ignored instructions and
    repeats stay quiet; direct answers, corrections, warnings, suggested responses and unresolved contradictions alert."""
    if aud == "meeting":
        return "room"
    if ins["kind"] in ("EVIDENCE", "INJECTION_IGNORED") or float(ins["confidence"]) < 0.6:
        return "private_quiet"
    if one(conn, """select 1 from ss.meeting_insights where session_id = :s and kind = :k and title = :t
                    and created_at > clock_timestamp() - make_interval(secs => :w)""",
           s=session_id, k=ins["kind"], t=ins["title"][:200], w=REPEAT_WINDOW_S):
        return "private_quiet"
    if ins["kind"] in ("CORRECTION", "WARNING", "SUGGESTED_RESPONSE", "ANSWER", "CLARIFY"):
        return "private_alert"
    if ins["kind"] == "INSIGHT" and (epistemic(ins) == "unresolved" or ins.get("alert")):
        return "private_alert"
    return "private_quiet"


def _jaccard(a: str, b: str) -> float:
    x, y = _words(a), _words(b)
    return len(x & y) / len(x | y) if x and y else 0.0


def _duplicate_capture(conn, s: dict, c: dict) -> bool:
    """A capture duplicates one already proposed or confirmed in this meeting (same kind, near-identical wording, same
    due date), or - for a commitment - an open commitment of the same owner with the same due date and wording."""
    for x in rows(conn, """select text, due_on from ss.meeting_captures where session_id = :s and kind = :k and status <> 'discarded'""",
                  s=s["id"], k=c["kind"]):
        if _jaccard(x["text"], c["text"]) >= 0.8 and (c["kind"] != "commitment" or x["due_on"] == c.get("due_on")):
            return True
    return False


def _matching_open_commitment(conn, s: dict, owner, due, t: str) -> dict | None:
    """An open commitment of the same owner, due the same day, with near-identical wording, recorded from a meeting this
    organiser ran (nothing outside the organiser's own meeting records is revealed)."""
    if owner is None or due is None:
        return None
    for x in rows(conn, """select c.id, c.description from ss.commitments c
                           join ss.meeting_captures mc on mc.linked_table = 'commitments' and mc.linked_id = c.id::text
                           join ss.meeting_sessions m on m.id = mc.session_id
                           where c.owner_id = :o and c.due_on = :d and c.status = 'open' and m.organiser_user_id = :org
                           order by c.id""", o=owner, d=due, org=s["organiser_user_id"]):
        if _jaccard(x["description"].removeprefix("[meeting] "), t) >= 0.8:
            return x
    return None


def analyse(conn: Connection, s: dict, utt: dict, part: dict | None, user: dict) -> tuple[list[dict], list[dict]]:
    """Deterministic analysis of one utterance against records the organiser may read. Returns (insights, captures)."""
    t = utt["text"]
    low = t.lower()
    a = W.as_of(conn)
    out: list[dict] = []
    caps: list[dict] = []
    external = bool(part and part["external"])
    # an unattributed speaker (live tab audio, an unknown voice) may be the client: requests are still noticed, privately
    possibly_external = external or (part is None and s["mode"] == "client")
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

    # 2b. A question put to the organiser (by name, or "you" from someone else): a private prompt, with the agreed date
    # from the approved scope as a suggested answer when the question is about timing.
    if not (m and m.group(1).strip()) and "?" in t and QUESTION.search(t) and not REQUEST.search(t):
        q = _question_for_organiser(conn, s, part, t, utt["id"])
        if q:
            out.append(q)
            timing = re.search(r"when|date|deliver|ship|ready", low)
            sc = next((x for x in scope if _dates(x["description"], a.year)), None) if timing else None
            if sc:
                agreed = _dates(sc["description"], a.year)[0]
                out.append({"kind": "SUGGESTED_RESPONSE", "title": "Suggested answer from the approved scope",
                            "detail": f"\"The agreed date is {agreed:%d %B}, per the approved scope.\" (scope #{sc['id']}: {sc['description'][:200]})",
                            "evidence": [{"table": "project_scope_items", "id": sc["id"]}, {"table": "meeting_utterances", "id": utt["id"]}],
                            "confidence": 0.85, "basis": "verified"})

    # 3. Dates that contradict the approved scope (e.g. "delivery on 25 Nov" vs agreed 28 Nov).
    if project and re.search(r"deliver|due|deadline|ship|dispatch|commit", low):
        said = _dates(t, a.year)
        for sc in scope:
            agreed = _dates(sc["description"], a.year)
            if said and agreed and agreed[0] not in said:
                ok, why, code = room_may_see(conn, s, project_id=project)
                out.append({"share_ok": ok, "share_reason": why, "share_code": code, "kind": "CORRECTION", "title": f"The agreed date is {agreed[0]:%d %b %Y}, not {said[0]:%d %b %Y}",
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
    if possibly_external and project and REQUEST.search(t):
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
                    ok, why, code = room_may_see(conn, s, project_id=project)
                    out.append({"share_ok": ok, "share_reason": why, "share_code": code, "kind": "CORRECTION", "title": f"Task #{tk['id']} is recorded as {tk['status']}, not done",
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
        same = _matching_open_commitment(conn, s, owner, due, t)
        if same:  # never silently dropped: the organiser decides whether this is the same commitment
            out.append({"kind": "INSIGHT", "title": f"This looks like open commitment #{same['id']}",
                        "detail": f"Already recorded: {same['description'].removeprefix('[meeting] ')[:300]} (due {due:%d %b %Y}). "
                                  "Discard the new capture if it is the same commitment.",
                        "evidence": [{"table": "commitments", "id": same["id"]}, {"table": "meeting_utterances", "id": utt["id"]}],
                        "confidence": 0.8, "basis": "verified", "alert": True})
    if s["mode"] == "internal" and DECIDE.search(t):
        caps.append({"kind": "decision", "text": t})
    if not external and BLOCKER.search(t):
        caps.append({"kind": "blocker", "text": t})
    if FOLLOW_UP.search(t):
        caps.append({"kind": "follow_up", "text": t})
    # 10. A new date for something already committed in an earlier meeting: proposed as a change to that commitment. It is
    # never applied automatically: changing a commitment stays with its owner (or their manager).
    if project and REVISION.search(t) and _dates(t, a.year):
        new_due = _dates(t, a.year)[0]
        for cm in _meeting_commitments(conn, "m.project_id = :p and c.status = 'open'", p=project):
            if len(_topic(t) & _topic(cm["description"])) >= 2 and cm["due_on"] != new_due.isoformat():
                caps = [c for c in caps if c["kind"] != "commitment"]
                caps.append({"kind": "commitment_change", "text": t, "due_on": new_due, "related_commitment_id": cm["commitment_id"]})
                break
    return out, caps


BLOCKER = re.compile(r"\b(is|are|we'?re|i'?m)\s+(blocked|stuck)\b|\bblocked (on|by|until)\b|\bwaiting (on|for)\b|"
                     r"\bcan'?t (start|proceed|ship|move|finish) until\b|\bheld up\b", re.I)
QUESTION = re.compile(r"(^|[.!?]\s+|,\s*)(when|what|where|who|how|why|which|will|would|is|are|do|does|did|have|has|can)\b[^?]*\?", re.I)
FOLLOW_UP = re.compile(r"\b(follow up|follow-up|circle back|get back to (them|you|the)|action item)\b", re.I)


def _question_for_organiser(conn, s: dict, part: dict | None, t: str, utterance_id) -> dict | None:
    """A question addressed to the organiser: their first name in it, or 'you' from someone who isn't them."""
    name = scalar(conn, "select name from ss.employees where id = :e", e=s["organiser_employee_id"]) if s["organiser_employee_id"] else None
    first = name.split()[0].lower() if name else ""
    if part and s["organiser_employee_id"] and part["employee_id"] == s["organiser_employee_id"]:
        return None
    low = t.lower()
    if not ((first and re.search(rf"\b{re.escape(first)}\b", low)) or re.search(r"\byou\b", low)):
        return None
    return {"kind": "INSIGHT", "title": "A question for you", "detail": f"“{t[:300]}”", "alert": True,
            "evidence": [{"table": "meeting_utterances", "id": utterance_id}], "confidence": 0.7, "basis": "inferred",
            "policy_rule": "question directed at the organiser → private prompt"}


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
    """Earlier utterances from meetings the current organiser ran themselves (security review: other people's meetings carry
    their organiser's attribution and dates, so they are not used). Confidential and off meetings never feed other meetings."""
    return """select u.id, u.text, u.speaker_label, u.spoken_at, coalesce(u.occurred_at, u.spoken_at) occurred,
                     case when u.occurred_at is null then 'recorded' else coalesce(u.occurred_at_source, 'unknown') end time_source,
                     m.id session_id, m.title, m.mode, m.started_at
              from ss.meeting_utterances u join ss.meeting_sessions m on m.id = u.session_id
              where m.project_id = :p and m.mode in ('internal', 'client') and u.id <> :uid
                -- earlier than the current statement: by event time when both sides have one, otherwise (mixed or legacy
                -- evidence) by recording time, which both sides always have; never event time against a recording time
                and case when u.occurred_at is not null and cast(:occ_is_event as boolean)
                         then (u.occurred_at, u.spoken_at, u.id) < (cast(:occ as timestamptz), cast(:rec as timestamptz), :uid)
                         else (u.spoken_at, u.id) < (cast(:rec as timestamptz), :uid) end
                -- only meetings the organiser ran: in someone else's meeting, speaker attribution and dates are that
                -- organiser's claims, which must not be able to plant "earlier statements" in this person's memory
                and m.organiser_user_id = cast(:org as uuid)
                -- candidate pool: 'event' (event chronology), 'recorded' (legacy, recording time only) or 'all'
                and case cast(:pool as text) when 'event' then u.occurred_at is not null
                                             when 'recorded' then u.occurred_at is null else true end
              order by case when cast(:pool as text) = 'event' then u.occurred_at end desc nulls last, u.spoken_at desc, u.id desc
              limit 300"""


REVISION = re.compile(r"\b(moved|move it|revised|rescheduled|postponed|pushed|brought forward|changed|new date|now)\b", re.I)


QTY = re.compile(r"\b(\d{1,3}(?:,\d{3})+|\d+)\s*(units?|pieces?|pcs|shirts?|kurtas?|cartons?|boxes|box|metres?|meters?|kgs?|sets?|dozens?)\b", re.I)
QTY_ALT = re.compile(r"(\d{1,3}(?:,\d{3})+|\d+)\s*(?:or|to|and|-|–)\s*$", re.I)
_UNIT = {"pcs": "piece", "box": "box", "boxes": "box", "meter": "metre", "meters": "metre", "kgs": "kg"}
_QTY_WORDS = {"unit", "units", "piece", "pieces", "pcs", "shirt", "shirts", "kurta", "kurtas", "carton", "cartons", "box", "boxes",
              "metre", "metres", "meter", "meters", "kg", "kgs", "set", "sets", "dozen", "dozens"}


def _facts(text_: str, a: date) -> dict[str, set]:
    """Comparable facts in a statement: one 'date' kind and one quantity kind per unit ('qty:unit')."""
    out: dict[str, set] = {}
    for d in _dates(text_, a.year):
        out.setdefault("date", set()).add(d)
    for m in QTY.finditer(text_ or ""):
        unit = m.group(2).lower()
        unit = _UNIT.get(unit, unit[:-1] if unit.endswith("s") and unit not in ("pcs",) else unit)
        vals = out.setdefault(f"qty:{unit}", set())
        vals.add(int(m.group(1).replace(",", "")))
        # "30 or 40 boxes", "30-40 boxes", "30 to 40 boxes": an alternative or range is ambiguous, so record both values
        alt = QTY_ALT.search((text_ or "")[max(0, m.start() - 24):m.start()])
        if alt:
            vals.add(int(alt.group(1).replace(",", "")))
    return out


def _show(kind: str, v) -> str:
    return f"{v:%d %b}" if kind == "date" else f"{v} {kind.split(':', 1)[1]}{'' if v == 1 else 's'}"


def _cross_meeting(conn, s: dict, utt: dict, a: date) -> list[dict]:
    """Cross-meeting memory for dates and quantities (ADR-007, T5). Compares each fact in a statement (one date; one quantity
    per unit) with the most recent earlier comparable statement on the same project about the same topic (>= 2 shared topic
    words) that states exactly one value of the same kind. Classes:

    * consistent  - same value stated in a different meeting: a private note, basis inferred (agreement is not verification);
    * superseded  - a different value that is in the currently approved scope: a verified change, not a discrepancy;
    * unresolved  - a different value with no approved record (a 'revision announced' if the speaker says it changed):
                    basis inferred, confidence 0.6, both statements cited; SecondSeat never picks the authoritative value.

    A statement with several values of one kind is ambiguous for that kind and is never paired on it. Repeating a value in
    the same meeting reports nothing."""
    topic = _topic(utt["text"]) - _QTY_WORDS
    now_facts = {k: next(iter(v)) for k, v in _facts(utt["text"], a).items() if len(v) == 1}
    if not now_facts or len(topic) < 2:
        return []
    # Statements with event chronology are searched first; recording-only (legacy) statements are a separate, labelled
    # fallback pool. The pools are queried separately so a large event-time history can never crowd out the fallback, and
    # event times and recording times are never ranked against each other on one axis.
    is_event = utt["occurred_at"] is not None
    pools = ("event", "recorded") if is_event else ("all",)
    history = (h for pool in pools for h in rows(conn, _visible_history_sql(), p=s["project_id"], uid=utt["id"],
                                                 org=str(s["organiser_user_id"]), oe=s["organiser_employee_id"],
                                                 occ=utt["occurred_at"] or utt["spoken_at"], rec=utt["spoken_at"],
                                                 occ_is_event=is_event, pool=pool))
    pending, out, scope = dict(now_facts), [], None
    for h in history:
        if not pending:
            break
        shared = topic & (_topic(h["text"]) - _QTY_WORDS)
        if len(shared) < 2:
            continue
        their = _facts(h["text"], a)
        for kind in list(pending):
            vals = their.get(kind) or set()
            if len(vals) != 1:
                continue
            new, old = pending.pop(kind), next(iter(vals))
            where = ("earlier in this meeting" if h["session_id"] == s["id"]
                     else f"in “{h['title']}” ({h['occurred'].astimezone(C.org_tz(conn)):%d %b})")
            evidence = [{"table": "meeting_utterances", "id": h["id"], "label": f"{h['speaker_label']} said {_show(kind, old)} ({where}): {h['text'][:120]}"},
                        {"table": "meeting_sessions", "id": str(h["session_id"]), "label": h["title"]},
                        {"table": "meeting_utterances", "id": utt["id"], "label": f"{utt['speaker_label']} said {_show(kind, new)}: {utt['text'][:120]}"}]
            what = "date" if kind == "date" else "quantity"
            if new == old:
                if h["session_id"] != s["id"]:
                    # history, not a notification (review O3r): retrievable with include_evidence, never pushed
                    out.append({"kind": "EVIDENCE", "title": f"Consistent: {h['speaker_label']} also said {_show(kind, new)} {where}",
                                "detail": f"Earlier: “{h['text'][:300]}”. Agreement between statements is not verification. " + _temporal_note(h, utt),
                                "evidence": evidence, "confidence": 0.6, "basis": "inferred",
                                "policy_rule": "consistent with an earlier statement → private note"})
                continue
            if scope is None:
                scope = _current_scope(conn, s["project_id"])
            approved = next((sc for sc in scope if new in (_facts(sc["description"], a).get(kind) or set())), None)
            if approved:
                out.append({"kind": "INSIGHT",
                            "title": f"{what.capitalize()} changed from {_show(kind, old)} to {_show(kind, new)}: matches approved scope #{approved['id']}",
                            "detail": f"{h['speaker_label']} said {_show(kind, old)} {where}. The new {what} is in the currently approved scope "
                                      f"(#{approved['id']}, approved {approved['approved_at']:%d %b %Y}), so this is a recorded change, not a discrepancy.",
                            "evidence": evidence + [{"table": "project_scope_items", "id": approved["id"], "label": approved["description"][:120]}],
                            "confidence": 0.9, "basis": "verified", "policy_rule": "change explained by approved scope → private note"})
                continue
            announced = bool(REVISION.search(utt["text"]))
            out.append({"kind": "INSIGHT",
                        "title": (f"Unresolved: {what} change to {_show(kind, new)} announced with no approved record (earlier {_show(kind, old)})"
                                  if announced else f"Unresolved: {h['speaker_label']} said {_show(kind, old)} earlier; now {_show(kind, new)}"),
                        "detail": f"{where}: “{h['text'][:300]}”. Now: “{utt['text'][:300]}”. Shared topic: {', '.join(sorted(shared)[:5])}. "
                                  f"No approved scope item records either {what}. SecondSeat has not decided which {what} is correct. "
                                  + _temporal_note(h, utt),
                        "evidence": evidence, "confidence": 0.6, "basis": "inferred", "epistemic": "unresolved",
                        "suggested_action": f"Confirm which {what} is current; if it changed, record the change for approval.",
                        "policy_rule": ("announced revision without an approved record → private, inferred, unresolved" if announced
                                        else "unresolved discrepancy between statements → private, inferred, never interrupts")})
    return out


def _temporal_note(h: dict, utt: dict) -> str:
    """How certain the 'earlier' ordering is (ChatGPT review O1r): event times from a source or from live capture are
    comparable; a legacy recorded-time fallback is not, and tied clock times were ordered by recording time."""
    mine = utt.get("occurred_at_source") if utt.get("occurred_at") is not None else "recorded"
    theirs = h["time_source"]
    if "recorded" in (mine, theirs) or "unknown" in (mine, theirs):
        return "Temporal certainty: limited (one statement has only a recording time, so 'earlier' means recorded earlier)."
    if h["occurred"] == utt.get("occurred_at"):
        return "Temporal certainty: limited (both fall at the same organisation time; ordered by when they were recorded)."
    return "Temporal certainty: event times on both statements."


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
    ok, why, code = room_may_see(conn, s, tools=[n for n, _ in results])
    return {"kind": "ANSWER", "title": f"Answer: {question[:120]}", "detail": reply[:1800], "evidence": ev[:10],
            "confidence": 0.9 if ev else 0.5, "basis": "verified" if ev else "inferred", "share_ok": ok, "share_reason": why, "share_code": code}


PERSONAL_TOOLS = {"get_my_work", "get_colleague_work", "get_team_status"}


def _room(conn, s: dict) -> list[Principal] | None:
    """Principals for everyone in the meeting, or None if anyone is external, claimed or unverified."""
    out = []
    for x in rows(conn, "select employee_id, external, identity_status from ss.meeting_participants where session_id = :s", s=s["id"]):
        if x["external"] or x["identity_status"] != "verified" or x["employee_id"] is None:
            return None
        u = one(conn, "select id, role, active from ss.app_users where employee_id = :e order by active desc limit 1", e=x["employee_id"])
        e_active = scalar(conn, "select active from ss.employees where id = :e", e=x["employee_id"])
        if not e_active or (u is not None and not u["active"]):
            return None  # a deactivated employee or account is no longer a verified colleague in the room
        # an employee without an account is treated as the least privileged role
        out.append(Principal(user_id=str(u["id"]) if u else "", role=u["role"] if u else "viewer", employee_id=x["employee_id"],
                             active=bool(e_active) and (u is None or bool(u["active"]))))
    return out


def room_may_see(conn, s: dict, tools: list[str] = (), project_id: int | None = None) -> tuple[bool, str, str]:
    """May everyone in this meeting see this? Something is said to the meeting only if every participant could have seen it
    themselves: all participants are verified internal employees, no personal or team work data is involved, every tool's
    role requirement is met by the least privileged participant, and everyone may read the project."""
    from ..assistant import tools as T
    room = _room(conn, s)
    if room is None:
        return False, "not everyone in the meeting is a verified employee", "unverified_participant"
    if any(t in PERSONAL_TOOLS for t in tools):
        return False, "the answer contains personal or team work data", "personal_data"
    lowest = min(T.ROLE_RANK.get(p.role, 0) for p in room)
    for t in tools:
        if t in T.TOOLS and T.ROLE_RANK[T.TOOLS[t].min_role] > lowest:
            return False, "not everyone in the meeting may see this information", "role"
    if project_id is not None and not all(p.mapped and authorize(conn, p, "read", {"type": "project", "id": project_id}).allowed for p in room):
        return False, "not everyone in the meeting may read this project", "project_access"
    return True, "", "room"


# ───────────────────────── views ─────────────────────────

def insights_for(conn: Connection, p: Principal, session_id: str, include_evidence: bool = False) -> list[dict]:
    """Insights the caller may see: those addressed to the meeting (if they may view the meeting) and their own private ones."""
    s = _session(conn, session_id)
    if not _can_view(conn, p, s):
        raise ApiError(404, "not_found", "Meeting not found.")
    return [{**{k: (v.isoformat() if hasattr(v, "isoformat") else (float(v) if k == "confidence" else v)) for k, v in r.items()},
             "recipient_user_id": str(r["recipient_user_id"]) if r["recipient_user_id"] else None,
             "room_explanation": ROOM_DECISIONS.get(r["room_decision"]) if r["room_decision"] else None}
            for r in rows(conn, """select i.*, u.speaker_label, u.text utterance, coalesce(u.occurred_at, i.created_at) occurred_at,
                                          coalesce(u.transcript_origin, case when u.id is null then null else 'typed' end) transcript_origin,
                                          case when u.occurred_at is null then 'recorded' else 'event' end time_basis
                                   from ss.meeting_insights i left join ss.meeting_utterances u on u.id = i.utterance_id
                                   where i.session_id = :s and (i.audience = 'meeting' or i.recipient_user_id = cast(:me as uuid))
                                     and (i.kind <> 'EVIDENCE' or cast(:ev as boolean)) order by i.id""",
                          s=s["id"], me=p.user_id, ev=include_evidence)]


def shared_view(conn: Connection, session_id: str) -> list[dict]:
    """What participants of the meeting are shown (the 'meeting' audience). For client/confidential meetings this is empty."""
    return [{"kind": r["kind"], "title": r["title"], "detail": r["detail"], "basis": r["basis"]}
            for r in rows(conn, "select kind, title, detail, basis from ss.meeting_insights where session_id = cast(:s as uuid) and audience = 'meeting' order by id",
                          s=session_id)]


def transcript(conn: Connection, p: Principal, session_id: str) -> list[dict]:
    s = _session(conn, session_id)
    if not _can_view(conn, p, s) or (s["mode"] == "confidential" and str(s["organiser_user_id"]) != p.user_id):
        raise ApiError(404, "not_found", "Meeting not found.")
    out = []
    for r in rows(conn, """select u.id, u.speaker_label, u.text, u.spoken_at, u.occurred_at, u.occurred_at_source, u.attribution_confidence,
                                  mp.identity_status, mp.external, u.participant_id,
                                  coalesce(u.transcript_origin, 'typed') transcript_origin, u.stream_id, u.audio_start_ms, u.audio_end_ms,
                                  u.stt_confidence, u.language, coalesce(u.attribution_source, case when u.participant_id is null then 'unknown'
                                  else 'organiser_selected' end) attribution_source,
                                  sm.participant_id mapped_participant_id, mm.display_name mapped_name, mm.identity_status mapped_identity,
                                  mm.external mapped_external
                           from ss.meeting_utterances u left join ss.meeting_participants mp on mp.id = u.participant_id
                           left join lateral (select participant_id from ss.meeting_speaker_mappings x where x.utterance_id = u.id
                                              order by x.id desc limit 1) sm on true
                           left join ss.meeting_participants mm on mm.id = sm.participant_id
                           where u.session_id = :s order by coalesce(u.occurred_at, u.spoken_at), u.id""", s=s["id"]):
        r = {**r, "stream_id": str(r["stream_id"]) if r["stream_id"] else None,
             "stt_confidence": float(r["stt_confidence"]) if r["stt_confidence"] is not None else None}
        if r["mapped_participant_id"] is not None:  # the organiser confirmed who said this
            r.update({"original_speaker_label": r["speaker_label"], "speaker_label": r["mapped_name"], "identity_status": r["mapped_identity"],
                      "external": r["mapped_external"], "participant_id": r["mapped_participant_id"], "attribution_source": "organiser_confirmed"})
        for k in ("mapped_name", "mapped_identity", "mapped_external"):
            r.pop(k)
        out.append({**r, "spoken_at": r["spoken_at"].isoformat(), "attribution_confidence": float(r["attribution_confidence"]),
                    **_when(r.pop("occurred_at"), r["spoken_at"], r.pop("occurred_at_source"))})
    return out


def map_speaker(conn: Connection, p: Principal, user: dict, session_id: str, utterance_id: int, participant_id: int) -> dict:
    """The organiser confirms who said an utterance (priority 2 of the identity model: an explicitly confirmed mapping).
    The mapping is appended (latest wins) and audited without any text. It never changes the participant's identity
    status: mapping a statement to a claimed or unverified participant leaves it claimed or unverified. Only a mapping to a
    verified internal participant makes that employee the owner of a still-proposed commitment from the statement."""
    from ..auth import audit
    s = _session(conn, session_id)
    if str(s["organiser_user_id"]) != p.user_id:
        meeting_audit(conn, user, "meeting.speaker_map_denied", s["id"], "denied", reason="not_organiser")
        raise _not_organiser(conn, p, s, "Only the organiser can say who spoke.")
    if s["mode"] == "off":
        raise ApiError(409, "not_active", "SecondSeat is switched off for this meeting.")
    u = one(conn, "select id from ss.meeting_utterances where id = :u and session_id = :s", u=utterance_id, s=s["id"])
    part = one(conn, "select * from ss.meeting_participants where id = :i and session_id = :s", i=participant_id, s=s["id"])
    if not u or not part:
        raise ApiError(404, "not_found", "Statement or participant not found in this meeting.")
    conn.execute(text("""insert into ss.meeting_speaker_mappings(session_id, utterance_id, participant_id, confirmed_by)
                         values (:s, :u, :p, cast(:by as uuid))"""), {"s": s["id"], "u": utterance_id, "p": participant_id, "by": p.user_id})
    owner = part["employee_id"] if part["identity_status"] == "verified" and not part["external"] else None
    n = conn.execute(text("""update ss.meeting_captures set owner_employee_id = :o where utterance_id = :u and session_id = :s
                             and kind = 'commitment' and status = 'proposed'"""), {"o": owner, "u": utterance_id, "s": s["id"]}).rowcount
    audit(conn, user["email"], "meeting.speaker_mapped", f"meeting:{s['id']}",
          {"utterance_id": utterance_id, "participant_id": participant_id, "identity_status": part["identity_status"],
           "captures_reassigned": n})
    conn.commit()
    return next(x for x in transcript(conn, p, session_id) if x["id"] == utterance_id)


def captures(conn: Connection, p: Principal, session_id: str) -> list[dict]:
    s = _session(conn, session_id)
    if str(s["organiser_user_id"]) != p.user_id:
        raise ApiError(404, "not_found", "Meeting not found.")
    return [{**{k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in r.items()}, "decided_by": str(r["decided_by"]) if r["decided_by"] else None}
            for r in rows(conn, """select c.*, e.name owner_name, coalesce(u.transcript_origin, 'typed') transcript_origin
                                   from ss.meeting_captures c left join ss.employees e on e.id = c.owner_employee_id
                                   left join ss.meeting_utterances u on u.id = c.utterance_id
                                   where c.session_id = :s order by c.id""", s=s["id"])]


def decide_capture(conn: Connection, p: Principal, user: dict, session_id: str, capture_id: int, confirm: bool) -> dict:
    """The organiser confirms or discards a capture. Confirming creates the organisational record; nothing is created otherwise."""
    from ..auth import audit
    s = _session(conn, session_id)
    if str(s["organiser_user_id"]) != p.user_id:
        raise _not_organiser(conn, p, s, "Only the organiser can confirm what was captured.")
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
                                              """ + W.SIM_NOW + """,
                                              :o, (select department from ss.employees where id = :o), :d,
                                              :due, 'open', '[]'::jsonb from ss.commitments returning id"""),
                               {"o": c["owner_employee_id"], "d": f"[meeting] {c['text'][:400]}", "sim_asof": W.as_of(conn),
                                "due": c["due_on"] or (W.as_of(conn) + timedelta(days=7))}).scalar()
            linked = ("commitments", str(cid))
        elif c["kind"] == "client_request":
            if not s["client_id"] or not s["project_id"]:
                raise ApiError(422, "invalid_request", "This meeting has no client and project to record the request against.")
            if not authorize(conn, p, "read", {"type": "project", "id": s["project_id"]}).allowed:
                raise ApiError(403, "forbidden", "You no longer have access to this meeting's project.")
            rid = conn.execute(text("""insert into ss.client_requests(id, client_id, project_id, description, requested_at, source_type, source_ref, status,
                                       approval_status, owner_id) select coalesce(max(id), 0) + 1, :c, :p, :d, """ + W.SIM_NOW + """, 'meeting', :ref, 'open',
                                       'unapproved', :o from ss.client_requests returning id"""),
                               {"c": s["client_id"], "p": s["project_id"], "d": c["text"][:1000], "ref": f"meeting:{s['id']}:utterance:{c['utterance_id']}",
                                "o": p.employee_id, "sim_asof": W.as_of(conn)}).scalar()
            linked = ("client_requests", str(rid))
        elif c["kind"] == "commitment_change":
            # recorded, not applied: the commitment's owner (or their manager, via reassignment) changes the commitment itself
            linked = ("commitments", str(c["related_commitment_id"]))
        else:
            linked = ("meeting_utterances", str(c["utterance_id"]))  # decisions, blockers and follow-ups point at the source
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
            "overdue": [c for c in mine if c["overdue_days"] > 0],
            "closed": [c for c in mine if c["status"] != "open"],
            **_reassignment_notices(conn, p)}


def _reassignment_notices(conn: Connection, p: Principal) -> dict:
    """In-app notices (there is no other notification channel): commitments reassigned to the caller (with acknowledgement
    state) and away from the caller. Manager-authorised; acknowledgement is not agreement."""
    if not p.employee_id:
        return {"reassigned_to_me": [], "reassigned_from_me": []}
    q = """select r.id reassignment_id, r.commitment_id, r.reason, r.created_at, r.from_owner_id, r.to_owner_id, c.description, c.due_on,
                  c.status, a.name actor, fo.name from_owner, tw.name to_owner, (k.reassignment_id is not null) acknowledged
           from ss.commitment_reassignments r join ss.commitments c on c.id = r.commitment_id
           join ss.employees a on a.id = r.actor_employee_id join ss.employees fo on fo.id = r.from_owner_id
           join ss.employees tw on tw.id = r.to_owner_id left join ss.commitment_reassignment_acks k on k.reassignment_id = r.id
           where {cond} order by r.id desc limit 20"""
    iso = lambda r: {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in r.items()}
    to_me = [{**iso(r), "authorised_by": "manager", "evidence": [{"table": "commitment_reassignments", "id": r["reassignment_id"]}]}
             for r in rows(conn, q.format(cond="r.to_owner_id = :e and c.owner_id = :e"), e=p.employee_id)]
    from_me = [{**iso(r), "authorised_by": "manager", "evidence": [{"table": "commitment_reassignments", "id": r["reassignment_id"]}]}
               for r in rows(conn, q.format(cond="r.from_owner_id = :e"), e=p.employee_id)]
    return {"reassigned_to_me": to_me, "reassigned_from_me": from_me}


def prep(conn: Connection, p: Principal, project_id: int, mode: str = "internal") -> dict:
    """A briefing before a meeting on a project: approved scope, open client requests, blocked or overdue tasks, open
    meeting commitments, and the caller's own earlier private notes. Everything is read with the caller's permissions."""
    if not authorize(conn, p, "read", {"type": "project", "id": project_id}).allowed:
        raise ApiError(404, "not_found", "Project not found.")
    a = W.as_of(conn)
    proj = one(conn, "select id, code, name, status, due_on from ss.projects where id = :p", p=project_id)
    scope = _current_scope(conn, project_id)
    reqs = rows(conn, """select id, description, requested_at, approval_status, status from ss.client_requests where project_id = :p
                         and status in ('open', 'in_review') order by requested_at""", p=project_id)
    tasks = []
    for t in rows(conn, """select t.id, t.title, t.status, t.due_on, e.name assignee from ss.tasks t left join ss.employees e on e.id = t.assignee_id
                           where t.project_id = :p and t.status not in ('done', 'cancelled') order by t.due_on nulls last, t.id""", p=project_id):
        waiting = rows(conn, """select d.depends_on_task_id id, t2.title, t2.status from ss.task_dependencies d join ss.tasks t2 on t2.id = d.depends_on_task_id
                                where d.task_id = :t and d.kind = 'blocks' and t2.status <> 'done' order by 1""", t=t["id"])
        overdue = t["due_on"] is not None and t["due_on"] < a
        if t["status"] == "blocked" or waiting or overdue:
            tasks.append({**t, "overdue": overdue, "waiting_on": waiting,
                          "reason": "; ".join(x for x in ["blocked" if t["status"] == "blocked" else "", "overdue" if overdue else "",
                                                          ("waiting on " + ", ".join(f"#{w['id']} {w['title']} ({w['status']})" for w in waiting)) if waiting else ""] if x)})
    commits = _meeting_commitments(conn, "m.project_id = :p and c.status = 'open'", p=project_id)
    for c in commits:  # the commitment is visible project work; the meeting it came from may not be
        if c.pop("organiser_user_id") != p.user_id and not _can_view(conn, p, _session(conn, c["session_id"])):
            c["meeting_title"], c["session_id"] = f"a {c['mode']} meeting you were not given access to", None
    notes = rows(conn, """select i.id, i.kind, i.title, i.basis, i.created_at, m.title meeting_title,
                                 coalesce(u.occurred_at, i.created_at) occurred_at,
                                 case when u.occurred_at is null then 'recorded' else 'event' end time_basis
                          from ss.meeting_insights i join ss.meeting_sessions m on m.id = i.session_id
                          left join ss.meeting_utterances u on u.id = i.utterance_id
                          where m.project_id = :p and i.recipient_user_id = cast(:u as uuid) and i.kind in ('WARNING', 'CORRECTION', 'INSIGHT')
                          order by i.id desc limit 10""", p=project_id, u=p.user_id)
    points = []  # each point cites its record; the client-meeting reminder is a policy, labelled as such
    for c in commits:
        if c["overdue_days"]:
            points.append({"text": f"Overdue: {c['owner_name']} - {c['description'][:120]} (due {c['due_on']})", "basis": "record", "evidence": c["evidence"]})
    for r in reqs:
        if r["approval_status"] == "unapproved":
            points.append({"text": f"Awaiting approval: client request #{r['id']} ({r['description'][:80]}). Don't commit to it"
                                   + (" in front of the client." if mode == "client" else "."),
                           "basis": "record", "evidence": [{"table": "client_requests", "id": r["id"]}]})
    for t in tasks:
        points.append({"text": f"Task #{t['id']} {t['title']}: {t['reason']}", "basis": "record", "evidence": [{"table": "tasks", "id": t["id"]}]})
    for sc in scope:
        if _dates(sc["description"], a.year):
            points.append({"text": f"Agreed in scope #{sc['id']}: {sc['description'][:120]}", "basis": "record",
                           "evidence": [{"table": "project_scope_items", "id": sc["id"]}]})
    if mode == "client":
        points.append({"text": "Client meeting: SecondSeat stays private to you; internal notes, pricing and unapproved requests are not to be shared.",
                       "basis": "policy", "evidence": []})
    iso = lambda r: {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in r.items()}
    return {"as_of": a.isoformat(), "project": iso(proj), "mode": mode, "talking_points": points,
            "scope": [{**iso(r), "evidence": [{"table": "project_scope_items", "id": r["id"]}]} for r in scope],
            "open_client_requests": [{**iso(r), "in_approved_scope": r["approval_status"] == "approved", "evidence": [{"table": "client_requests", "id": r["id"]}]} for r in reqs],
            "attention_tasks": [{**iso(r), "evidence": [{"table": "tasks", "id": r["id"]}]} for r in tasks],
            "open_commitments": commits,
            "my_earlier_notes": [{**iso(r), "evidence": [{"table": "meeting_insights", "id": r["id"]}]} for r in notes]}


# ───────────────────────── offline Google Meet REST v2 transcript import ─────────────────────────

def parse_time(v: str | None) -> datetime | None:
    """RFC 3339 time from a Meet export (e.g. 2026-11-09T10:15:00Z). Unparseable values are rejected, not ignored."""
    if not v:
        return None
    try:
        return datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError:
        raise ApiError(422, "invalid_time", f"Unreadable transcript time: {v[:40]}")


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

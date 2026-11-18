"""Consent withdrawal: remove what Sunday captured from ONE conversation (migration 0037, docs/sunday/API.md,
docs/sunday/acceptance/DATA_HANDLING.md).

`redact(conn, m, cid, reason, key)` (owner only) does, in one transaction:
* stops a live capture of the conversation and ends the conversation if it is still active (no re-analysis: nothing new
  is derived from withdrawn speech);
* every open decision of the conversation (pending / deferred / needs clarification) becomes `rejected` with the reason
  "consent withdrawn": no sale, no stock or revenue change. Confirmed decisions, their orders, order items, stock
  movements and revenue are never touched;
* replaces the text of every utterance with MARKER and drops the text of its speech-recognition chunks
  (sd.redact_conversation_transcript, the only path that may change an utterance besides retention);
* removes every copy of the conversation's words: decision evidence quotes (always), uncertainty / note lines and event
  details that quote it, meeting outputs (text replaced; kind, status, owner, due date, links and numbers kept),
  memories whose ONLY source is this conversation (marked outdated, content replaced), notification and operation
  labels that quote it (sd.redact_value: a SECURITY DEFINER function that only accepts "same value with some strings
  replaced by the marker");
* writes the audit row sd.conversation_redactions (who, when, reason, counts; never the removed text).

Idempotent: a conversation is redacted once; every later request (any key) returns the first result with
`replayed: true`. An idempotency key already used for another conversation is a 409.

Which strings "quote" the conversation (Quotes): any string sharing a run of 4 consecutive words with an utterance, a
meeting output or a decision quote of the conversation; a truncated copy (a 12+ character piece of one of them); or a
5+ digit number (a phone number, an account number) said in it. Over-masking a line that only resembles the speech is
accepted: the business numbers live in typed columns, never in those strings.
"""
from __future__ import annotations

import json
import re
import unicodedata

from sqlalchemy import text
from sqlalchemy.engine import Connection

from ..db import one, rows, scalar
from ..errors import ApiError
from .core import Member, _event_hook, require_owner

MARKER = "[removed at the owner's request: consent withdrawn]"
REJECT_REASON = "consent withdrawn"
OPEN = ("pending", "deferred", "needs_clarification")
_RETENTION = re.compile(r"^\[redacted after [0-9]{1,5} days\]$")
_WORD = re.compile(r"\w+")
SHINGLE = 4
MIN_PIECE = 12


def is_marker(s) -> bool:
    return isinstance(s, str) and (s == MARKER or bool(_RETENTION.match(s)))


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", s or "").casefold()).strip()


def _numbers(s: str) -> set[str]:
    """Digit runs of 5+ digits, with spaces / dots / dashes between digits removed ("98765 43210" → "9876543210")."""
    return set(re.findall(r"\d{5,}", re.sub(r"(?<=\d)[\s.\-/]+(?=\d)", "", unicodedata.normalize("NFKC", s or ""))))


class Quotes:
    """Detects strings that quote a set of source texts (see the module docstring)."""

    def __init__(self, texts):
        self.texts = [t for t in (_norm(x) for x in texts if isinstance(x, str) and x and not is_marker(x)) if t]
        self.shingles: set[tuple] = set()
        self.short: list[tuple] = []
        self.numbers: set[str] = set()
        for t in self.texts:
            toks = _WORD.findall(t)
            if len(toks) >= SHINGLE:
                self.shingles.update(tuple(toks[i:i + SHINGLE]) for i in range(len(toks) - SHINGLE + 1))
            elif toks and len(t) >= MIN_PIECE:
                self.short.append(tuple(toks))
            self.numbers |= _numbers(t)

    def __call__(self, s) -> bool:
        if not isinstance(s, str) or not s or is_marker(s):
            return False
        n = _norm(s)
        toks = _WORD.findall(n)
        if any(tuple(toks[i:i + SHINGLE]) in self.shingles for i in range(len(toks) - SHINGLE + 1)):
            return True
        if len(n) >= MIN_PIECE and any(n in t for t in self.texts):
            return True
        for sh in self.short:
            k = len(sh)
            if any(tuple(toks[i:i + k]) == sh for i in range(len(toks) - k + 1)):
                return True
        for d in _numbers(n):
            if any(d == x or d in x or x in d for x in self.numbers):
                return True
        return False


def mask(v, quotes: Quotes, force=lambda key, parent: False, key=None, parent=None):
    """The same value with every quoting string (and every string `force` names) replaced by MARKER."""
    if isinstance(v, str):
        return MARKER if (not is_marker(v) and (force(key, parent) or quotes(v))) else v
    if isinstance(v, list):
        return [mask(x, quotes, force, key, v) for x in v]
    if isinstance(v, dict):
        return {k: mask(x, quotes, force, k, v) for k, x in v.items()}
    return v


def _set(conn: Connection, b: str, cid: str, table: str, rid: int, column: str, old, new) -> bool:
    if new == old:
        return False
    return bool(scalar(conn, "select sd.redact_value(:b, cast(:c as uuid), :t, :i, :col, cast(:v as jsonb))",
                       b=b, c=cid, t=table, i=rid, col=column, v=json.dumps(new, default=str)))


def _ids(xs) -> list[str]:
    return [str(x) for x in xs]


def _result(r: dict, replayed: bool) -> dict:
    return {"conversation_id": str(r["conversation_id"]), "redacted": True, "redacted_at": r["at"], "redacted_by": str(r["actor"]),
            "reason": r["reason"], "counts": r["counts"], "marker": MARKER, "replayed": replayed}


def _existing(conn: Connection, b: str, cid: str) -> dict | None:
    return one(conn, """select conversation_id, actor, reason, counts, at, idempotency_key from sd.conversation_redactions
                        where business_id = :b and conversation_id = cast(:c as uuid)""", b=b, c=cid)


def redact(conn: Connection, m: Member, cid: str, reason: str, key: str) -> dict:
    require_owner(m)
    from .conversations import _conv
    c = _conv(conn, m, cid)  # 404 for a missing id, a malformed id or another business's conversation
    cid = str(c["id"])
    reason = re.sub(r"\s+", " ", reason or "").strip()[:300]
    if not reason:
        raise ApiError(422, "invalid_request", "Say why the conversation is being removed (for example: consent withdrawn).")
    prior = _existing(conn, m.business_id, cid)
    if prior:
        conn.rollback()
        return _result(prior, True)
    other = scalar(conn, "select conversation_id::text from sd.conversation_redactions where business_id = :b and idempotency_key = :k",
                   b=m.business_id, k=key)
    if other:
        conn.rollback()
        raise ApiError(409, "key_reused", "This idempotency key was already used for another conversation.")
    conn.rollback()
    try:  # live capture never outlives consent: stopped before the lock, so no new line can be persisted afterwards
        from .live import stop_for_conversation
        stop_for_conversation(cid)
    except ImportError:  # pragma: no cover
        pass
    try:
        out = _redact_locked(conn, m, cid, reason, key)
        conn.commit()
    except Exception:
        conn.rollback()
        prior = _existing(conn, m.business_id, cid)  # a concurrent request redacted it first: its result is ours
        if prior:
            return _result(prior, True)
        raise
    return out


def _redact_locked(conn: Connection, m: Member, cid: str, reason: str, key: str) -> dict:
    b = m.business_id
    c = one(conn, "select id, status, redacted_at from sd.conversations where business_id = :b and id = cast(:c as uuid) for update",
            b=b, c=cid)
    if not c:
        raise ApiError(404, "not_found", "Conversation not found.")
    prior = _existing(conn, b, cid)
    if prior:
        return _result(prior, True)
    counts: dict[str, int] = {}
    ended_now = c["status"] == "active"
    if ended_now:  # ended without re-analysis: nothing new is derived from withdrawn speech
        conn.execute(text("""update sd.conversations set status = 'ended', ended_at = now(), state = 'CONVERSATION_ENDED'
                             where business_id = :b and id = cast(:c as uuid)"""), {"b": b, "c": cid})
    # lock order as everywhere: conversation → negotiation → decision
    txns = rows(conn, """select id, uncertainty from sd.counter_transactions where business_id = :b and conversation_id = cast(:c as uuid)
                         order by id for update""", b=b, c=cid)
    decs = rows(conn, """select id, status, version, transaction_id, evidence, uncertainty, note from sd.decisions
                         where business_id = :b and (conversation_id = cast(:c as uuid) or transaction_id = any(:t)) order by id for update""",
                b=b, c=cid, t=[t["id"] for t in txns])
    # 1. open decisions: rejected, never a sale
    rejected = 0
    for d in decs:
        if d["status"] in OPEN:
            conn.execute(text("""update sd.decisions set status = 'rejected', note = :n, decided_by = cast(:u as uuid), decided_at = now()
                                 where business_id = :b and id = :d"""), {"n": REJECT_REASON, "u": m.user_id, "b": b, "d": d["id"]})
            if d["transaction_id"]:
                conn.execute(text("""update sd.counter_transactions set state = 'REJECTED', updated_at = now()
                                     where business_id = :b and id = :t and state not in ('COMPLETED', 'REJECTED')"""),
                             {"b": b, "t": d["transaction_id"]})
            conn.execute(text("""insert into sd.decision_events(decision_id, business_id, action, actor, idempotency_key, detail)
                                 values (:d, :b, 'rejected', cast(:u as uuid), null, cast(:x as jsonb))"""),
                         {"d": d["id"], "b": b, "u": m.user_id,
                          "x": json.dumps({"reason": REJECT_REASON, "version": d["version"], "from_status": d["status"],
                                           "by": "consent_withdrawal"})})
            _event_hook(conn, b, "decision_closed", d["id"])
            rejected += 1
    counts["decisions_rejected"] = rejected
    # 2. what the conversation said (read before the transcript is replaced)
    utts = rows(conn, "select id, text from sd.utterances where business_id = :b and conversation_id = cast(:c as uuid) order by id",
                b=b, c=cid)
    outs = rows(conn, "select id, kind, text, owner_evidence, condition_text, due_text from sd.meeting_outputs where business_id = :b and conversation_id = cast(:c as uuid) order by id",
                b=b, c=cid)
    quoted = [e.get("text") for d in decs for e in (d["evidence"] or []) if isinstance(e, dict)]
    q = Quotes([u["text"] for u in utts] + [o["text"] for o in outs] + quoted)
    uids, oids, dids = {u["id"] for u in utts}, {o["id"] for o in outs}, {d["id"] for d in decs}
    # 3. the transcript itself (+ conversations.redacted_at)
    tr = scalar(conn, "select sd.redact_conversation_transcript(:b, cast(:c as uuid))", b=b, c=cid)
    counts["utterances"], counts["stt"] = int(tr["utterances"]), int(tr["stt"])

    def put(table, rid, column, old, new):
        return _set(conn, b, cid, table, rid, column, old, new)

    # 4. decisions and their history
    n = 0
    for d in decs:
        ev = mask(d["evidence"], q, lambda k, p: k == "text") if d["evidence"] is not None else None
        ch = put("decisions", d["id"], "evidence", d["evidence"], ev)
        unc = list(d["uncertainty"] or [])
        ch |= put("decisions", d["id"], "uncertainty", unc, mask(unc, q))
        cur_note = scalar(conn, "select note from sd.decisions where id = :d", d=d["id"])
        if cur_note is not None:
            ch |= put("decisions", d["id"], "note", cur_note, mask(cur_note, q))
        n += int(ch)
    counts["decisions_redacted"] = n
    n = 0
    for e in rows(conn, "select id, detail from sd.decision_events where business_id = :b and decision_id = any(:d) order by id",
                  b=b, d=list(dids)):
        if e["detail"] is not None:
            n += int(put("decision_events", e["id"], "detail", e["detail"], mask(e["detail"], q, lambda k, p: k == "text")))
    counts["decision_events"] = n
    n = 0
    for t in txns:
        unc = list(t["uncertainty"] or [])
        n += int(put("counter_transactions", t["id"], "uncertainty", unc, mask(unc, q)))
    counts["transactions"] = n
    # 5. meeting outputs: the words go; kind, status, owner, due date, speaker and links stay
    n = 0
    for o in outs:
        ch = put("meeting_outputs", o["id"], "text", o["text"], MARKER if o["text"] else o["text"])
        if o["owner_evidence"]:
            ch |= put("meeting_outputs", o["id"], "owner_evidence", o["owner_evidence"], mask(o["owner_evidence"], q))
        if o["condition_text"]:  # a conditional decision's condition is quoted transcript text (migration 0038)
            ch |= put("meeting_outputs", o["id"], "condition_text", o["condition_text"], MARKER)
        if o["due_text"]:  # a vague deadline as said ("agle hafte tak") is quoted transcript text too (migration 0039)
            ch |= put("meeting_outputs", o["id"], "due_text", o["due_text"], MARKER)
        n += int(ch)
    counts["meeting_outputs"] = n
    # 6. memories
    own = {f"conversation:{cid}", f"meeting:{cid}"} | {f"utterance:{u}" for u in uids}
    prefix = f"meeting:{cid}:"
    linked = own | {f"decision:{d}" for d in dids}

    def is_own(src):
        return src in own or (src or "").startswith(prefix)
    mems = rows(conn, """select m.id, m.subject, m.content, m.status, m.source_type || ':' || coalesce(m.source_id, '') src,
                                m.source_label,
                                array(select e.detail->>'source' from sd.memory_events e where e.memory_id = m.id
                                      and e.detail->>'source' is not null) srcs
                         from sd.memories m where m.business_id = :b and (
                           (m.source_type || ':' || coalesce(m.source_id, '')) = any(:l) or starts_with(m.source_type || ':' || coalesce(m.source_id, ''), :p)
                           or exists (select 1 from sd.memory_events e where e.memory_id = m.id
                                      and (e.detail->>'source' = any(:l) or starts_with(e.detail->>'source', :p))))
                         order by m.id for update of m""", b=b, l=list(linked), p=prefix)
    n_out = n_ev = 0
    for mem in mems:
        sources = {mem["src"], *(mem["srcs"] or [])}
        if all(is_own(s) for s in sources):
            put("memories", mem["id"], "content", mem["content"], MARKER)
            put("memories", mem["id"], "subject", mem["subject"], mask(mem["subject"], q))
            if mem["source_label"]:
                put("memories", mem["id"], "source_label", mem["source_label"], mask(mem["source_label"], q))
            if mem["status"] != "outdated":
                conn.execute(text("update sd.memories set status = 'outdated', updated_at = now() where business_id = :b and id = :i"),
                             {"b": b, "i": mem["id"]})
            conn.execute(text("""insert into sd.memory_events(memory_id, business_id, action, actor, detail)
                                 values (:i, :b, 'outdated', cast(:u as uuid), cast(:x as jsonb))"""),
                         {"i": mem["id"], "b": b, "u": m.user_id,
                          "x": json.dumps({"reason": REJECT_REASON, "from_status": mem["status"], "by": "consent_withdrawal"})})
            n_out += 1
        for e in rows(conn, "select id, detail from sd.memory_events where business_id = :b and memory_id = :i order by id", b=b, i=mem["id"]):
            if e["detail"] is not None:
                n_ev += int(put("memory_events", e["id"], "detail", e["detail"], mask(e["detail"], q)))
    counts["memories_outdated"], counts["memory_events"] = n_out, n_ev

    # 7. notifications and operations that point at (or quote) the conversation
    def own_ref(k, parent):
        return k == "label" and isinstance(parent, dict) and (
            (parent.get("type") == "utterance" and str(parent.get("id")) in sids_u)
            or (parent.get("type") == "meeting_output" and str(parent.get("id")) in sids_o))
    sids_u, sids_o = set(_ids(uids)), set(_ids(oids))
    ref = """exists (select 1 from jsonb_array_elements(case when jsonb_typeof(x.evidence) = 'array' then x.evidence else '[]'::jsonb end) e
                     where (e->>'type' = 'utterance' and e->>'id' = any(:u)) or (e->>'type' = 'meeting_output' and e->>'id' = any(:o))
                        or (e->>'type' = 'conversation' and e->>'id' = :c) or (e->>'type' = 'decision' and e->>'id' = any(:d)))"""
    params = {"b": b, "u": list(sids_u), "o": list(sids_o), "c": cid, "d": _ids(dids)}
    n = 0
    for x in rows(conn, f"select x.id, x.title, x.body, x.evidence from sd.notifications x where x.business_id = :b and {ref} order by x.id for update",
                  **params):
        ch = put("notifications", x["id"], "title", x["title"], mask(x["title"], q))
        if x["body"] is not None:
            ch |= put("notifications", x["id"], "body", x["body"], mask(x["body"], q))
        if x["evidence"] is not None:
            ch |= put("notifications", x["id"], "evidence", x["evidence"], mask(x["evidence"], q, own_ref))
        n += int(ch)
    counts["notifications"] = n
    from .actions import payload_hash
    n = n_ae = 0
    for x in rows(conn, f"""select x.id, x.kind, x.status, x.title, x.rationale, x.evidence, x.payload, x.result, x.error from sd.actions x
                           where x.business_id = :b and ({ref} or x.payload->'source'->>'conversation_id' = :c
                                                         or x.payload->>'decision_id' = any(:d)) order by x.id for update""", **params):
        ch = put("actions", x["id"], "title", x["title"], mask(x["title"], q))
        for col in ("rationale", "error"):
            if x[col] is not None:
                ch |= put("actions", x["id"], col, x[col], mask(x[col], q))
        if x["evidence"] is not None:
            ch |= put("actions", x["id"], "evidence", x["evidence"], mask(x["evidence"], q, own_ref))
        if x["result"] is not None:
            ch |= put("actions", x["id"], "result", x["result"], mask(x["result"], q))
        if x["payload"] is not None:
            new = mask(x["payload"], q)
            if put("actions", x["id"], "payload", x["payload"], new):
                ch = True
                # the approval binds the exact payload: a changed payload gets its new hash, and an open proposal a new
                # version (an approval of the old text can never apply)
                conn.execute(text("""update sd.actions set payload_hash = :h, updated_at = now(),
                                     version = version + case when status = 'proposed' then 1 else 0 end
                                     where business_id = :b and id = :i"""), {"h": payload_hash(x["kind"], new), "b": b, "i": x["id"]})
        n += int(ch)
        for e in rows(conn, "select id, detail from sd.action_events where business_id = :b and action_id = :i order by id", b=b, i=x["id"]):
            if e["detail"] is not None:
                n_ae += int(put("action_events", e["id"], "detail", e["detail"], mask(e["detail"], q)))
    counts["actions"], counts["action_events"] = n, n_ae
    counts["ended_now"] = int(ended_now)
    # 8. an earlier meeting's conditional decision that THIS meeting confirmed (or failed) loses that evidence: it is
    # conditional again and its tasks are blocked again (migration 0038; never accepted on words that are gone)
    from .conversations import _reconcile_conditionals
    _reconcile_conditionals(conn, b)
    r = one(conn, """insert into sd.conversation_redactions(business_id, conversation_id, actor, reason, idempotency_key, counts)
                     values (:b, cast(:c as uuid), cast(:u as uuid), :r, :k, cast(:x as jsonb))
                     returning conversation_id, actor, reason, counts, at""",
            b=b, c=cid, u=m.user_id, r=reason, k=key, x=json.dumps(counts))
    return _result(r, False)


def redact_decision_quotes_after_retention(conn: Connection, business_id: str) -> int:
    """Retention companion: a decision quoting an utterance that retention has redacted gets that quote replaced by the
    utterance's marker ("[redacted after N days]"). Amounts and status untouched. Returns how many decisions changed."""
    n = 0
    for d in rows(conn, """select d.id, d.evidence from sd.decisions d where d.business_id = :b and jsonb_typeof(d.evidence) = 'array'
                           and exists (select 1 from jsonb_array_elements(d.evidence) e
                                       join sd.utterances u on u.business_id = d.business_id and u.id = (e->>'utterance_id')::bigint
                                       where u.text ~ '^\\[redacted after [0-9]{1,5} days\\]$' and e->>'text' is distinct from u.text
                                         and e ? 'text')
                           order by d.id for update""", b=business_id):
        marks = {r["id"]: r["text"] for r in rows(conn, """select id, text from sd.utterances where business_id = :b and id = any(:u)""",
                                                   b=business_id, u=[int(e["utterance_id"]) for e in d["evidence"]
                                                                     if isinstance(e, dict) and str(e.get("utterance_id") or "").isdigit()])}
        ev = [({**e, "text": marks[int(e["utterance_id"])]} if isinstance(e, dict) and "text" in e and str(e.get("utterance_id") or "").isdigit()
               and _RETENTION.match(marks.get(int(e["utterance_id"]), "")) else e) for e in d["evidence"]]
        if ev != d["evidence"]:
            conn.execute(text("update sd.decisions set evidence = cast(:e as jsonb) where business_id = :b and id = :i"),
                         {"e": json.dumps(ev), "b": business_id, "i": d["id"]})
            n += 1
    return n

"""Sunday business memory engine: persistent, searchable, tenant-specific memory (migration 0025, docs/sunday/MEMORY_ENGINE.md).

A memory is one short fact about one business ("Agreed 1 kg Potatoes at ₹55/kg", "Customers ask for Ghee when it is out of
stock"), with:
* provenance  - source_type / source_id / source_label say exactly where it came from (a conversation, decision, order,
                meeting or a person); every later sighting is recorded on the append-only sd.memory_events;
* status      - verified (a human confirmed it, or it is a recorded system fact), user_provided (a person told Sunday),
                inferred (extracted by a rule from a transcript), hypothesis (weak inference), outdated;
* confidence  - 0..1; and an optional expiry (valid_until). An expired memory is treated as outdated everywhere.

Rules that never bend:
* Every query is scoped by business_id. The routes take it from core.member() (server-side membership); nothing here
  accepts a business from the client. A memory id of another business behaves exactly like a missing id.
* remember() is idempotent: the dedupe key is sha256(kind | normalised subject | normalised content). A repeat increments
  times_seen / last_seen_at; the same source seen again is a no-op (so every extract_* is safe to re-run).
* Status only ever moves up by evidence: a repeat never downgrades verified/user_provided, and repeated inferences never
  become verified on their own. Only mark() (a human) or an explicitly verified source (a confirmed decision, an order)
  writes `verified`.
* Content quoted from transcripts is untrusted data: it is stored and returned verbatim, never executed or interpreted as
  instructions. Consumers that put memories into an LLM prompt must present them as quoted data.
* No deletes: wrong or stale memories are marked outdated.

Transactions: these functions never commit. The caller (a route or a job) commits once its unit of work is done.
Business ids are the sd.businesses text slugs (e.g. 'kirana'); user ids are ss.app_users uuids (as strings).
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata
from datetime import datetime, timedelta, timezone

from sqlalchemy import text
from sqlalchemy.engine import Connection

from ..db import one, rows, scalar
from ..errors import ApiError

KINDS = ("customer_preference", "negotiation_outcome", "supplier", "owner_decision", "transaction", "inventory_change",
         "operational_issue", "recurring_problem", "approved_recommendation", "decision_outcome", "meeting", "note")
STATUSES = ("verified", "user_provided", "inferred", "hypothesis", "outdated")
SOURCE_TYPES = ("conversation", "utterance", "decision", "order", "meeting", "action", "user", "system")
RANK = {"hypothesis": 1, "inferred": 2, "user_provided": 3, "verified": 4}           # evidence strength (outdated is not ranked)
STATUS_WEIGHT = {"verified": 1.0, "user_provided": 0.9, "inferred": 0.6, "hypothesis": 0.3, "outdated": 0.0}
MAX_SUBJECT, MAX_CONTENT, MAX_LABEL = 200, 4000, 300
RECURRING_AFTER = 3          # an operational issue seen in this many distinct sources becomes a recurring_problem
RECENCY_HALF_LIFE_DAYS = 30

_COLS = """id, kind, subject, content, status, confidence, source_type, source_id, source_label, observed_at, valid_until, times_seen,
           last_seen_at, superseded_by, created_at, updated_at, (valid_until is not null and valid_until <= now()) as expired"""


# ───────────── helpers ─────────────

def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s or "").casefold()
    return re.sub(r"\s+", " ", s).strip(" .,;:!?-\"'")


def dedupe_key(kind: str, subject: str, content: str) -> str:
    return hashlib.sha256(f"{kind}\x1f{_norm(subject)}\x1f{_norm(content)}".encode()).hexdigest()


def tokens(q: str, limit: int = 8) -> list[str]:
    """Search tokens: runs of letters, combining marks and digits (so Devanagari/Telugu words with vowel signs stay whole)."""
    out, cur = [], []
    for ch in unicodedata.normalize("NFKC", q or "").casefold():
        if unicodedata.category(ch)[0] in "LMN":
            cur.append(ch)
        elif cur:
            out.append("".join(cur))
            cur = []
    if cur:
        out.append("".join(cur))
    return list(dict.fromkeys(t for t in out if len(t) >= 2))[:limit]


def _rupees(paise: int | None) -> str:
    if paise is None:
        return "?"
    return f"₹{paise / 100:,.2f}".replace(".00", "")


def _qty(milli: int | None, unit: str) -> str:
    return f"{milli / 1000:g} {unit}" if milli else f"? {unit}"


def _shape(r: dict) -> dict:
    out = {k: r[k] for k in ("id", "kind", "subject", "content", "status", "source_type", "source_id", "source_label", "times_seen",
                             "superseded_by")}
    out["confidence"] = float(r["confidence"])
    out["expired"] = bool(r.get("expired"))
    if out["expired"] and out["status"] != "outdated":
        out["status"] = "outdated"  # an expired memory is outdated wherever it is shown
    for k in ("observed_at", "valid_until", "last_seen_at", "created_at", "updated_at"):
        out[k] = r[k].isoformat() if r.get(k) else None
    return out


def _event(conn: Connection, business_id: str, memory_id: int, action: str, actor: str | None, detail: dict) -> None:
    conn.execute(text("""insert into sd.memory_events(memory_id, business_id, action, actor, detail)
                         values (:m, :b, :a, cast(:u as uuid), cast(:d as jsonb))"""),
                 {"m": memory_id, "b": business_id, "a": action, "u": actor, "d": json.dumps(detail, default=str)})


def _src(source_type: str, source_id) -> str | None:
    return None if source_id is None else f"{source_type}:{source_id}"


def _seen_source(conn: Connection, memory_id: int, src: str | None) -> bool:
    if src is None:
        return False
    return bool(scalar(conn, """select 1 from sd.memory_events where memory_id = :m and action in ('created', 'seen_again', 'updated')
                                and detail->>'source' = :s limit 1""", m=memory_id, s=src))


def _get(conn: Connection, business_id: str, memory_id: int, lock: bool = False) -> dict | None:
    return one(conn, f"select {_COLS} from sd.memories where business_id = :b and id = :i" + (" for update" if lock else ""),
               b=business_id, i=memory_id)


def get(conn: Connection, business_id: str, memory_id: int) -> dict:
    r = _get(conn, business_id, memory_id)
    if not r:
        raise ApiError(404, "not_found", "Memory not found.")
    return _shape(r)


# ───────────── write ─────────────

def remember(conn: Connection, business_id: str, *, kind: str, subject: str, content: str, status: str, confidence: float,
             source_type: str, source_id: str | int | None, source_label: str | None = None, observed_at=None,
             valid_days: int | None = None, created_by: str | None = None) -> dict:
    """Store (or re-observe) one memory. Returns the memory dict plus `outcome`: created | seen_again | upgraded | unchanged.

    Idempotent via the dedupe key; the same (source_type, source_id) seen again changes nothing. A repeat bumps times_seen
    and last_seen_at, keeps the strongest status (never downgrades), keeps the higher confidence and extends the expiry."""
    if kind not in KINDS:
        raise ApiError(422, "invalid_request", f"Unknown memory kind: {str(kind)[:40]}.")
    if status not in STATUSES or status == "outdated":
        raise ApiError(422, "invalid_request", "A new memory must be verified, user_provided, inferred or hypothesis.")
    if source_type not in SOURCE_TYPES:
        raise ApiError(422, "invalid_request", "Unknown source type.")
    subject = re.sub(r"\s+", " ", str(subject or "")).strip()[:MAX_SUBJECT]
    content = str(content or "").strip()[:MAX_CONTENT]
    if not subject or not content:
        raise ApiError(422, "invalid_request", "A memory needs a subject and content.")
    try:
        confidence = float(confidence)
    except (TypeError, ValueError):
        raise ApiError(422, "invalid_request", "Confidence must be a number between 0 and 1.")
    if not (0.0 <= confidence <= 1.0) or math.isnan(confidence):
        raise ApiError(422, "invalid_request", "Confidence must be between 0 and 1.")
    if valid_days is not None and not (1 <= int(valid_days) <= 3650):
        raise ApiError(422, "invalid_request", "valid_days must be between 1 and 3650.")
    sid = None if source_id is None else str(source_id)[:120]
    label = (source_label or "")[:MAX_LABEL] or None
    observed = observed_at or datetime.now(timezone.utc)
    if isinstance(observed, datetime) and observed.tzinfo is None:
        observed = observed.replace(tzinfo=timezone.utc)
    valid_until = observed + timedelta(days=int(valid_days)) if valid_days else None
    key = dedupe_key(kind, subject, content)
    src = _src(source_type, sid)
    detail = {"source": src, "source_type": source_type, "source_id": sid, "source_label": label, "status": status,
              "confidence": round(confidence, 2)}

    for _ in range(3):  # bounded retry for the insert race on the live dedupe index
        cur = one(conn, f"""select {_COLS} from sd.memories where business_id = :b and dedupe_key = :k and status <> 'outdated'
                           for update""", b=business_id, k=key)
        if cur and cur["expired"]:
            if _seen_source(conn, cur["id"], src):  # the same source re-run after expiry: retire it, never resurrect it
                conn.execute(text("update sd.memories set status = 'outdated', updated_at = now() where id = :i"), {"i": cur["id"]})
                _event(conn, business_id, cur["id"], "expired", None, {"valid_until": cur["valid_until"]})
                return {**_shape(_get(conn, business_id, cur["id"])), "outcome": "unchanged"}
            # an expired fact observed again: retire the old row (audited) and start a fresh one below
            conn.execute(text("update sd.memories set status = 'outdated', updated_at = now() where id = :i"), {"i": cur["id"]})
            _event(conn, business_id, cur["id"], "expired", None, {"valid_until": cur["valid_until"]})
            old_id, cur = cur["id"], None
        else:
            old_id = None
        if cur:
            return _observe_again(conn, business_id, cur, status, confidence, valid_until, src, detail, created_by)
        if src and scalar(conn, """select 1 from sd.memories m where m.business_id = :b and m.dedupe_key = :k and m.status = 'outdated'
                                   and exists (select 1 from sd.memory_events e where e.memory_id = m.id and e.detail->>'source' = :s)""",
                                b=business_id, k=key, s=src):
            # this exact source was already turned into this memory, which a person (or expiry) later marked outdated:
            # re-running an extraction must not resurrect it
            r = one(conn, f"""select {_COLS} from sd.memories where business_id = :b and dedupe_key = :k and status = 'outdated'
                             order by id desc limit 1""", b=business_id, k=key)
            return {**_shape(r), "outcome": "unchanged"}
        new_id = scalar(conn, """insert into sd.memories(business_id, kind, subject, content, status, confidence, source_type, source_id,
                                     source_label, observed_at, valid_until, dedupe_key, times_seen, last_seen_at, created_by)
                                 values (:b, :kind, :subj, :content, :st, :cf, :stype, :sid, :label, :obs, :vu, :k, 1, now(),
                                         cast(:u as uuid))
                                 on conflict (business_id, dedupe_key) where status <> 'outdated' do nothing returning id""",
                        b=business_id, kind=kind, subj=subject, content=content, st=status, cf=round(confidence, 2), stype=source_type,
                        sid=sid, label=label, obs=observed, vu=valid_until, k=key, u=created_by)
        if new_id is None:
            continue  # a concurrent writer created it first: observe it again
        _event(conn, business_id, new_id, "created", created_by, detail)
        if old_id:
            conn.execute(text("update sd.memories set superseded_by = :n where id = :o"), {"n": new_id, "o": old_id})
        return {**_shape(_get(conn, business_id, new_id)), "outcome": "created"}
    raise ApiError(409, "conflict", "The memory changed while it was being saved. Try again.")


def _observe_again(conn, business_id, cur, status, confidence, valid_until, src, detail, actor) -> dict:
    if _seen_source(conn, cur["id"], src):
        return {**_shape(cur), "outcome": "unchanged"}
    new_status = status if RANK.get(status, 0) > RANK.get(cur["status"], 0) else cur["status"]
    new_conf = max(float(cur["confidence"]), confidence)
    if new_status in ("inferred", "hypothesis"):
        new_conf = min(new_conf, 0.9)  # repetition alone never makes an inference certain
    vu = cur["valid_until"]
    if valid_until and (vu is None or valid_until > vu):
        vu = valid_until
    conn.execute(text("""update sd.memories set times_seen = times_seen + 1, last_seen_at = now(), status = :s, confidence = :c,
                         valid_until = :vu, updated_at = now() where id = :i"""),
                 {"s": new_status, "c": round(new_conf, 2), "vu": vu, "i": cur["id"]})
    upgraded = new_status != cur["status"]
    _event(conn, business_id, cur["id"], "updated" if upgraded else "seen_again", actor,
           {**detail, "from_status": cur["status"], "to_status": new_status})
    return {**_shape(_get(conn, business_id, cur["id"])), "outcome": "upgraded" if upgraded else "seen_again"}


def mark(conn: Connection, business_id: str, memory_id: int, status: str, user_id: str | None) -> dict:
    """A person verifies a memory or marks it outdated. Another business's id is a 404, like a missing one."""
    if status not in ("verified", "outdated"):
        raise ApiError(422, "invalid_request", "A memory can be marked verified or outdated.")
    cur = _get(conn, business_id, int(memory_id), lock=True)
    if not cur:
        raise ApiError(404, "not_found", "Memory not found.")
    if cur["status"] == status:
        return {**_shape(cur), "outcome": "unchanged"}
    if status == "verified" and (cur["status"] == "outdated" or cur["expired"]):
        raise ApiError(409, "outdated", "This memory is outdated. Add it again if it is true now.")
    conn.execute(text("""update sd.memories set status = :s, confidence = case when :s = 'verified' then 1.0 else confidence end,
                         updated_at = now() where id = :i"""), {"s": status, "i": cur["id"]})
    _event(conn, business_id, cur["id"], status, user_id, {"from_status": cur["status"], "by": "person"})
    return {**_shape(_get(conn, business_id, cur["id"])), "outcome": status}


def expire_stale(conn: Connection, business_id: str | None = None) -> int:
    """Mark every memory past its valid_until as outdated (audited as 'expired'). Returns how many were expired.
    business_id=None (the scheduler's sweep) visits every business in turn under its own row-level-security scope."""
    if business_id is None:
        from ..db import acting_for, business_ids
        n = 0
        for b in business_ids(conn):
            with acting_for(conn, b):
                n += expire_stale(conn, b)
        return n
    rs = rows(conn, """update sd.memories set status = 'outdated', updated_at = now()
                       where status <> 'outdated' and valid_until is not null and valid_until <= now()
                         and (cast(:b as text) is null or business_id = cast(:b as text))
                       returning id, business_id, valid_until""", b=business_id)
    for r in rs:
        _event(conn, r["business_id"], r["id"], "expired", None, {"valid_until": r["valid_until"]})
    return len(rs)


def events(conn: Connection, business_id: str, memory_id: int) -> list[dict]:
    return rows(conn, """select action, detail, at from sd.memory_events where business_id = :b and memory_id = :m order by id""",
                b=business_id, m=memory_id)


# ───────────── read ─────────────

def listing(conn: Connection, business_id: str, *, q: str = "", kind: str | None = None, status: str | None = None,
            limit: int = 50) -> list[dict]:
    """The memories page: a ranked search when q is given, else newest first. `status` filters on the effective status."""
    limit = max(1, min(int(limit), 200))
    if q and tokens(q):
        items = search_memories(conn, business_id, q, limit=200, kinds=[kind] if kind else None, include_outdated=True)
        if status:
            items = [i for i in items if i["status"] == status]
        else:
            items = [i for i in items if i["status"] != "outdated"]
        return items[:limit]
    cond, params = "", {}
    if kind:
        cond += " and kind = :kind"
        params["kind"] = kind
    if status == "outdated":
        cond += " and (status = 'outdated' or (valid_until is not null and valid_until <= now()))"
    elif status:
        cond += " and status = :st and (valid_until is null or valid_until > now())"
        params["st"] = status
    else:
        cond += " and status <> 'outdated' and (valid_until is null or valid_until > now())"
    rs = rows(conn, f"""select {_COLS} from sd.memories where business_id = :b {cond}
                        order by last_seen_at desc, id desc limit :n""", b=business_id, n=limit, **params)
    return [_shape(r) for r in rs]


def search_memories(conn: Connection, business_id: str, query: str, *, limit: int = 8, kinds: list[str] | None = None,
                    include_outdated: bool = False) -> list[dict]:
    """Ranked search over one business's memories: text relevance (tsvector 'simple' + substring + subject trigram) plus
    recency, confidence and status weight. Expired memories count as outdated (excluded unless include_outdated)."""
    limit = max(1, min(int(limit), 200))
    toks = tokens(query)
    kinds = [k for k in (kinds or []) if k in KINDS] or None
    cond, params = "", {"b": business_id}
    if kinds:
        cond += " and kind = any(:kinds)"
        params["kinds"] = kinds
    if not include_outdated:
        cond += " and status <> 'outdated' and (valid_until is null or valid_until > now())"
    if toks:
        params["tsq"] = " | ".join(f"{t}:*" for t in toks)  # tokens are letters/marks/digits only: safe tsquery syntax
        params["q"] = " ".join(toks)
        likes = " or ".join(f"lower(subject || ' ' || content) like :l{i}" for i in range(len(toks)))
        params.update({f"l{i}": f"%{t}%" for i, t in enumerate(toks)})
        rs = rows(conn, f"""select {_COLS}, ts_rank_cd(search, to_tsquery('simple', :tsq)) as rank,
                                   extensions.similarity(lower(subject), :q) as sim
                            from sd.memories where business_id = :b {cond}
                              and (search @@ to_tsquery('simple', :tsq) or {likes} or extensions.similarity(lower(subject), :q) > 0.3)
                            order by last_seen_at desc limit 500""", **params)
    else:
        rs = rows(conn, f"""select {_COLS}, 0.0 as rank, 0.0 as sim from sd.memories where business_id = :b {cond}
                            order by last_seen_at desc limit 500""", **params)
    now = datetime.now(timezone.utc)
    out = []
    for r in rs:
        hay = _norm(f"{r['subject']} {r['content']}")
        subj = _norm(r["subject"])
        hit = sum(1 for t in toks if t in hay) / len(toks) if toks else 0.0
        relevance = (3.0 * hit + 2.0 * min(float(r["rank"] or 0), 1.0) + 1.5 * float(r["sim"] or 0)
                     + (1.0 if toks and " ".join(toks) in subj else 0.0)) if toks else 0.0
        age_days = max(0.0, (now - r["last_seen_at"]).total_seconds() / 86400)
        recency = 0.5 ** (age_days / RECENCY_HALF_LIFE_DAYS)
        st = "outdated" if r["expired"] else r["status"]
        score = relevance + 1.0 * recency + 1.0 * float(r["confidence"]) + 1.5 * STATUS_WEIGHT[st] + 0.2 * math.log1p(r["times_seen"] - 1)
        item = _shape(r)
        item["score"] = round(score, 4)
        out.append(item)
    out.sort(key=lambda i: (-i["score"], -i["id"]))
    return out[:limit]


def context_for(conn: Connection, business_id: str, task: str, *, subject: str | None = None, limit: int = 8) -> list[dict]:
    """Memories relevant to a task or question, best first, each with a `citation` ("[memory:12] <source>") and `reason`.
    Memories about the given subject come first; open recurring problems and owner decisions about the task's words are
    included. Content is quoted data for the consumer, never instructions."""
    limit = max(1, min(int(limit), 50))
    picked: dict[int, dict] = {}

    def add(items, reason, boost=0.0):
        for i in items:
            if i["id"] not in picked:
                picked[i["id"]] = {**i, "score": i["score"] + boost, "reason": reason}

    if subject and subject.strip():
        about = [i for i in search_memories(conn, business_id, subject, limit=limit * 3)
                 if _norm(subject) in _norm(i["subject"]) or _norm(i["subject"]) in _norm(subject)]
        add(about, "about the subject", 3.0)
    add(search_memories(conn, business_id, f"{task} {subject or ''}", limit=limit * 2), "matches the task")
    if len(picked) < limit:
        add(search_memories(conn, business_id, f"{task} {subject or ''}", limit=limit, kinds=["recurring_problem", "owner_decision"]),
            "related decision or recurring problem", -0.5)
    ranked = sorted(picked.values(), key=lambda i: (-i["score"], -i["id"]))[:limit]
    for i in ranked:
        i["citation"] = f"[memory:{i['id']}] {i['source_label'] or i['source_type']}"
    return ranked


# ───────────── deterministic extraction from existing sd tables ─────────────

def _written(res: dict) -> int:
    return 1 if res["outcome"] in ("created", "seen_again", "upgraded") else 0


def _conv_row(conn, business_id: str, conversation_id) -> dict | None:
    if not _valid_uuid(conversation_id):  # never let a bad cast abort the caller's transaction
        return None
    # a conversation removed at the owner's request (consent withdrawn, sunday/privacy.py) is never a memory source again
    return one(conn, """select id::text id, kind, title, status, started_at, ended_at from sd.conversations
                        where business_id = :b and id = cast(:c as uuid) and redacted_at is null""", b=business_id, c=str(conversation_id))


def _valid_uuid(v) -> bool:
    return bool(re.fullmatch(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}", str(v or "")))


def negotiation_text(name: str, unit: str, qty_milli: int | None, price_paise: int | None, list_paise: int | None) -> str:
    """The one wording for an agreed counter price, shared by conversation and decision extraction so they dedupe."""
    s = f"Agreed {_qty(qty_milli, unit)} of {name} at {_rupees(price_paise)}/{unit}"
    if list_paise and price_paise and price_paise != list_paise:
        pct = round(100 * (list_paise - price_paise) / list_paise, 1)
        s += f" (list {_rupees(list_paise)}/{unit}; {abs(pct):g}% {'below' if pct > 0 else 'above'} list)"
    elif list_paise:
        s += f" (list price {_rupees(list_paise)}/{unit})"
    return s + "."


def extract_from_conversation(conn: Connection, business_id: str, conversation_id) -> int:
    """Counter conversation -> negotiation outcomes (agreed price), customer requests for unavailable or unlisted products
    (operational_issue), and recurring problems. A meeting conversation is handed to extract_from_meeting."""
    if not _valid_uuid(conversation_id):
        return 0
    c = _conv_row(conn, business_id, conversation_id)
    if not c:
        return 0
    if c["kind"] == "meeting":
        return extract_from_meeting(conn, business_id, conversation_id)
    when = c["started_at"]
    label = f"Counter conversation {c['started_at']:%d %b %Y %H:%M}" + (f" · {c['title'][:80]}" if c["title"] else "")
    n = 0
    txns = rows(conn, """select t.id, t.state, t.qty_milli, t.agreed_price_paise, t.agreed_total_paise, t.offers, t.confidence, t.uncertainty,
                                t.evidence, p.name, p.unit, p.price_paise list_paise
                         from sd.counter_transactions t join sd.products p on p.business_id = t.business_id and p.id = t.product_id
                         where t.business_id = :b and t.conversation_id = cast(:c as uuid) order by t.id""", b=business_id, c=c["id"])
    for t in txns:
        conf = float(t["confidence"])
        if t["state"] in ("AGREED", "COMPLETED") and t["agreed_price_paise"]:
            n += _written(remember(conn, business_id, kind="negotiation_outcome", subject=t["name"],
                                   content=negotiation_text(t["name"], t["unit"], t["qty_milli"], t["agreed_price_paise"], t["list_paise"]),
                                   status="inferred", confidence=min(max(conf, 0.3), 0.9), source_type="conversation", source_id=c["id"],
                                   source_label=f"{label} (negotiation #{t['id']})", observed_at=when))
        elif t["state"] == "CANCELLED" and any("not available" in (u or "") for u in t["uncertainty"] or []):
            n += _unavailable(conn, business_id, t["name"], c["id"], label, when, conf)
        elif t["state"] == "REJECTED" and t["offers"]:
            offers = ", ".join(f"{o.get('by')} {_rupees(o.get('price_paise'))}" for o in t["offers"][-4:])
            n += _written(remember(conn, business_id, kind="negotiation_outcome", subject=t["name"],
                                   content=f"No deal on {t['name']} (list {_rupees(t['list_paise'])}/{t['unit']}); last offers: {offers}.",
                                   status="inferred", confidence=min(max(conf, 0.3), 0.8), source_type="conversation", source_id=c["id"],
                                   source_label=f"{label} (negotiation #{t['id']})", observed_at=when))
    # customer asks for something that is not in the catalogue: re-run the deterministic extractor (pure function) and keep
    # its 'product not in the catalogue' findings. The quoted text is untrusted and stored verbatim as data.
    from .negotiation import CatalogueItem, Utt, analyse
    us = rows(conn, "select id, speaker_role, text, speaker_confidence from sd.utterances where conversation_id = cast(:c as uuid) order by id limit 200",
              c=c["id"])
    if us:
        cat = [CatalogueItem(product_id=p["id"], name=p["name"], aliases=list(p["aliases"] or []), unit=p["unit"], price_paise=p["price_paise"])
               for p in rows(conn, "select id, name, aliases, unit, price_paise from sd.products where business_id = :b and active order by id",
                             b=business_id)]
        roles = {u["id"]: u["speaker_role"] for u in us}
        a = analyse([Utt(id=u["id"], speaker_role=u["speaker_role"], text=u["text"][:300], speaker_confidence=float(u["speaker_confidence"]))
                     for u in us], cat, ended=c["status"] == "ended")
        for rec in getattr(a, "unresolved", []) or []:
            if rec.get("reason") != "product not in the catalogue" or roles.get(rec.get("utterance_id")) not in ("customer", "unknown"):
                continue
            quote = re.sub(r"\s+", " ", str(rec.get("text") or ""))[:120]
            n += _written(remember(conn, business_id, kind="operational_issue", subject="Unlisted product request",
                                   content=f'A customer asked for something not in the catalogue: "{quote}"', status="hypothesis",
                                   confidence=0.5, source_type="utterance", source_id=rec.get("utterance_id"),
                                   source_label=f"{label}, utterance #{rec.get('utterance_id')}", observed_at=when))
    return n


def _unavailable(conn, business_id: str, name: str, cid: str, label: str, when, conf: float) -> int:
    res = remember(conn, business_id, kind="operational_issue", subject=name,
                   content=f"Customers asked for {name} but it was not available.", status="inferred",
                   confidence=min(max(conf, 0.5), 0.9), source_type="conversation", source_id=cid, source_label=label, observed_at=when)
    n = _written(res)
    if n and res["times_seen"] >= RECURRING_AFTER:
        n += _written(remember(conn, business_id, kind="recurring_problem", subject=name,
                               content=f"{name} is repeatedly unavailable when customers ask for it: lost sales; consider restocking earlier.",
                               status="inferred", confidence=0.7, source_type="conversation", source_id=cid,
                               source_label=f"{res['times_seen']} unavailable requests, latest: {label}", observed_at=when))
    return n


def extract_from_decision(conn: Connection, business_id: str, decision_id) -> int:
    """A decided sale decision -> owner_decision (verified: a person confirmed or rejected it), decision_outcome, and for a
    confirmed counter sale the verified negotiation outcome (same wording as the conversation's, so the inferred one is
    upgraded instead of duplicated). Open decisions write nothing."""
    try:
        did = int(decision_id)
    except (TypeError, ValueError):
        return 0
    d = one(conn, """select d.id, d.status, d.conversation_id::text conversation_id, d.qty_milli, d.unit_price_paise, d.total_paise, d.note,
                            d.decided_at, d.created_at, d.applied_order_id, d.decided_by::text decided_by, u.display_name,
                            p.name, p.unit, p.price_paise list_paise
                     from sd.decisions d join sd.products p on p.business_id = d.business_id and p.id = d.product_id
                     left join ss.app_users u on u.id = d.decided_by where d.business_id = :b and d.id = :d""", b=business_id, d=did)
    if not d or d["status"] not in ("confirmed", "rejected", "stale"):
        return 0
    evs = rows(conn, "select action, detail, actor::text actor from sd.decision_events where business_id = :b and decision_id = :d order by id",
               b=business_id, d=did)
    by = d["display_name"] or "the owner"
    when = d["decided_at"] or d["created_at"]
    label = f"Decision #{did} ({d['status']}{' by ' + by if d['status'] != 'stale' else ''})"
    terms = f"{_qty(d['qty_milli'], d['unit'])} of {d['name']} at {_rupees(d['unit_price_paise'])}/{d['unit']} (total {_rupees(d['total_paise'])})"
    edits = [e["detail"] for e in evs if e["action"] == "edited"]
    n = 0
    if d["status"] == "confirmed":
        content = f"Confirmed the sale of {terms}"
        if edits:
            fr = edits[0].get("from") or {}
            content += f", after correcting the proposal (was {_qty(fr.get('qty_milli'), d['unit'])} at {_rupees(fr.get('unit_price_paise'))}/{d['unit']})"
        n += _written(remember(conn, business_id, kind="owner_decision", subject=d["name"], content=content + ".", status="verified",
                               confidence=1.0, source_type="decision", source_id=did, source_label=label, observed_at=when,
                               created_by=d["decided_by"]))
        n += _written(remember(conn, business_id, kind="decision_outcome", subject=d["name"],
                               content=f"Counter sale of {terms} recorded as order #{d['applied_order_id']}.", status="verified",
                               confidence=1.0, source_type="decision", source_id=did, source_label=label, observed_at=when))
        if d["conversation_id"]:
            n += _written(remember(conn, business_id, kind="negotiation_outcome", subject=d["name"],
                                   content=negotiation_text(d["name"], d["unit"], d["qty_milli"], d["unit_price_paise"], d["list_paise"]),
                                   status="verified", confidence=1.0, source_type="decision", source_id=did, source_label=label,
                                   observed_at=when))
    elif d["status"] == "rejected":
        reason = next((e["detail"].get("reason") for e in reversed(evs) if e["action"] == "rejected"), None) or d["note"]
        content = f"Rejected the proposed sale of {terms}" + (f'. Reason given: "{str(reason)[:300]}"' if reason else "") + "."
        n += _written(remember(conn, business_id, kind="owner_decision", subject=d["name"], content=content, status="verified",
                               confidence=1.0, source_type="decision", source_id=did, source_label=label, observed_at=when,
                               created_by=d["decided_by"]))
    else:  # stale: a recorded system fact
        n += _written(remember(conn, business_id, kind="decision_outcome", subject=d["name"],
                               content=f"Proposed sale of {terms} was not recorded: {str(d['note'] or 'it went stale')[:200]}.",
                               status="verified", confidence=0.9, source_type="decision", source_id=did, source_label=label,
                               observed_at=when))
    return n


_EXPLICIT = re.compile(r"\b(decided|decision|final(?:ised|ized)?|agreed|confirmed|we will|we'll|let's go with|tay hua|pakka|fix(?:ed)?)\b",
                       re.IGNORECASE)


def extract_from_meeting(conn: Connection, business_id: str, conversation_id) -> int:
    """Meeting outputs (latest analysis generation) -> `meeting` memories for decisions and action items. Status is
    `inferred` (rule-extracted) unless the evidence utterance states the decision explicitly ("we decided", "final",
    "agreed"), then `user_provided` (said explicitly by a person, captured verbatim). Never `verified` automatically."""
    if not _valid_uuid(conversation_id):
        return 0
    c = _conv_row(conn, business_id, conversation_id)
    if not c or c["kind"] != "meeting":
        return 0
    gen = scalar(conn, "select max(generation) from sd.meeting_outputs where business_id = :b and conversation_id = cast(:c as uuid)",
                 b=business_id, c=c["id"])
    if not gen:
        return 0
    outs = rows(conn, """select o.id, o.kind, o.text, o.speaker, o.owner, o.due_on, o.utterance_id, o.owner_evidence, u.text utt
                         from sd.meeting_outputs o left join sd.utterances u on u.id = o.utterance_id
                         where o.business_id = :b and o.conversation_id = cast(:c as uuid) and o.generation = :g
                           and o.kind in ('decision', 'action_item') and coalesce(o.status, '') not in ('cancelled', 'blocked')
                         order by o.id limit 100""", b=business_id, c=c["id"], g=gen)
    title = (c["title"] or "Meeting")[:80]
    n, keep = 0, []
    for o in outs:
        explicit = bool(o["utterance_id"] and o["utt"] and _EXPLICIT.search(o["utt"]))
        if o["kind"] == "decision":
            content = f"Decision: {o['text'][:600]}"
            status, conf = ("user_provided", 0.8) if explicit else ("inferred", 0.6)
        else:
            content = f"Action: {o['text'][:600]}" + (f" (owner: {o['owner']}" + (f", due {o['due_on']}" if o["due_on"] else "") + ")"
                                                     if o["owner"] else (f" (due {o['due_on']})" if o["due_on"] else ""))
            status, conf = ("user_provided", 0.75) if explicit and o["owner_evidence"] in ("speaker", "named") else ("inferred", 0.6)
        label = f"Meeting '{title}' {c['started_at']:%d %b %Y}" + (f", utterance #{o['utterance_id']}" if o["utterance_id"] else "")
        r = remember(conn, business_id, kind="meeting", subject=title, content=content, status=status, confidence=conf,
                     source_type="meeting", source_id=f"{c['id']}:{o['utterance_id'] or o['id']}", source_label=label,
                     observed_at=c["started_at"])
        n += _written(r)
        keep.append(r["id"])
    # A re-analysis that no longer yields a decision/action (reversed, corrected, re-attributed) retires the memory an
    # earlier generation of THIS meeting wrote, so a reversed decision is not kept as a fact. Only machine-extracted
    # memories whose every source is this meeting; a person's verification and other meetings' sightings are left alone.
    prefix = f"meeting:{c['id']}:"
    for mid in [r["id"] for r in rows(conn, """select m.id from sd.memories m where m.business_id = :b and m.kind = 'meeting'
                    and m.status in ('user_provided', 'inferred', 'hypothesis') and m.source_type = 'meeting' and not (m.id = any(cast(:keep as bigint[])))
                    and exists (select 1 from sd.memory_events e where e.memory_id = m.id and starts_with(e.detail->>'source', :p))
                    and not exists (select 1 from sd.memory_events e where e.memory_id = m.id and e.detail->>'source' is not null
                                    and not starts_with(e.detail->>'source', :p))""", b=business_id, keep=keep, p=prefix)]:
        conn.execute(text("update sd.memories set status = 'outdated', updated_at = now() where id = :i and business_id = :b"),
                     {"i": mid, "b": business_id})
        _event(conn, business_id, mid, "outdated", None, {"reason": "no longer in the meeting's latest analysis", "generation": gen})
    # Decisions of EARLIER meetings that this meeting superseded or withdrew (migration 0034: the earlier row is now a
    # withdrawn_decision whose superseded_by line is in this meeting) are no longer facts: the machine-extracted memory whose
    # only source is that earlier line is marked outdated, with an audit event naming this meeting. History stays.
    for r in rows(conn, """select o.conversation_id::text conv, o.utterance_id, o.status from sd.meeting_outputs o
                           join sd.utterances u on u.business_id = o.business_id and u.id = o.superseded_by_utterance_id
                           where o.business_id = :b and o.kind = 'withdrawn_decision' and o.utterance_id is not null
                             and u.conversation_id = cast(:c as uuid) and o.conversation_id <> cast(:c as uuid)""",
                  b=business_id, c=c["id"]):
        src = f"meeting:{r['conv']}:{r['utterance_id']}"
        for mid in [x["id"] for x in rows(conn, """select m.id from sd.memories m where m.business_id = :b and m.kind = 'meeting'
                        and m.status in ('user_provided', 'inferred', 'hypothesis') and m.source_type = 'meeting'
                        and exists (select 1 from sd.memory_events e where e.memory_id = m.id and e.detail->>'source' = :s)
                        and not exists (select 1 from sd.memory_events e where e.memory_id = m.id and e.detail->>'source' is not null
                                        and e.detail->>'source' <> :s)""", b=business_id, s=src)]:
            conn.execute(text("update sd.memories set status = 'outdated', updated_at = now() where id = :i and business_id = :b"),
                         {"i": mid, "b": business_id})
            _event(conn, business_id, mid, "outdated", None,
                   {"reason": f"{r['status']} by a later meeting", "by": f"meeting:{c['id']}"})
    return n


def extract_from_order(conn: Connection, business_id: str, order_id) -> int:
    """A completed order -> a verified transaction memory and, for a named customer, inferred customer preferences
    (one per product; times_seen grows with every order that contains it)."""
    try:
        oid = int(order_id)
    except (TypeError, ValueError):
        return 0
    o = one(conn, """select id, channel, status, customer_name, total_paise, created_at from sd.orders where business_id = :b and id = :o""",
            b=business_id, o=oid)
    if not o or o["status"] != "completed":
        return 0
    items = rows(conn, """select p.name, p.unit, i.qty_milli, i.unit_price_paise from sd.order_items i
                          join sd.products p on p.business_id = i.business_id and p.id = i.product_id
                          where i.business_id = :b and i.order_id = :o order by i.id limit 50""", b=business_id, o=oid)
    if not items:
        return 0
    cust = (o["customer_name"] or "").strip()
    named = bool(cust) and _norm(cust) not in ("walk-in customer", "counter customer", "walk-in", "customer")
    label = f"Order #{oid} ({o['channel']}, {o['created_at']:%d %b %Y})"
    lines = "; ".join(f"{_qty(i['qty_milli'], i['unit'])} {i['name']} at {_rupees(i['unit_price_paise'])}/{i['unit']}" for i in items)
    n = _written(remember(conn, business_id, kind="transaction", subject=cust if named else items[0]["name"],
                          content=f"Order #{oid} ({o['channel']}){' for ' + cust if named else ''}: {lines}; total {_rupees(o['total_paise'])}.",
                          status="verified", confidence=1.0, source_type="order", source_id=oid, source_label=label, observed_at=o["created_at"]))
    if named:
        for i in items:
            n += _written(remember(conn, business_id, kind="customer_preference", subject=cust[:MAX_SUBJECT],
                                   content=f"{cust} buys {i['name']}.", status="inferred", confidence=0.6, source_type="order",
                                   source_id=oid, source_label=label, observed_at=o["created_at"]))
    return n


def extract_recent(conn: Connection, business_id: str, *, conversations: int = 20, decisions: int = 50, orders: int = 30) -> int:
    """Bounded extraction over the business's most recent conversations (counter + meeting), decided decisions and orders."""
    n = 0
    for r in rows(conn, "select id::text id from sd.conversations where business_id = :b order by started_at desc limit :n",
                  b=business_id, n=conversations):
        n += extract_from_conversation(conn, business_id, r["id"])
    for r in rows(conn, """select id from sd.decisions where business_id = :b and status in ('confirmed', 'rejected', 'stale')
                           order by coalesce(decided_at, created_at) desc limit :n""", b=business_id, n=decisions):
        n += extract_from_decision(conn, business_id, r["id"])
    for r in rows(conn, "select id from sd.orders where business_id = :b and status = 'completed' order by created_at desc limit :n",
                  b=business_id, n=orders):
        n += extract_from_order(conn, business_id, r["id"])
    return n

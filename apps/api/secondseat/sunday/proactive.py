"""Proactive intelligence: deterministic SQL detectors → notifications (deduplicated, with a cooldown) and, where useful,
an action proposal for the owner to approve. Every finding carries its evidence ([{type, id, label}]). Nothing here
changes stock, revenue or decisions; nothing here sends anything outside Sunday.

Runs from the `proactive.scan` job (scheduled every SUNDAY_SCAN_INTERVAL_MIN, and debounced after events through
jobs.enqueue_after_event). All queries are scoped by the business id the job was given.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.engine import Connection

from ..db import one, rows, scalar
from ..errors import ApiError
from .core import Member
from .faults import fault

TZ = "Asia/Kolkata"
IST = ZoneInfo("Asia/Kolkata")  # no DST: the same instants as UTC+05:30
DETECTORS = ("low_stock", "sales_change", "decision_ageing", "price_anomaly", "unavailable_demand", "follow_up", "reminder")
DEFAULTS = {"enabled_kinds": list(DETECTORS), "low_stock_days_cover": 3, "sales_change_pct": 40, "decision_age_hours": 24,
            "price_deviation_pct": 15, "cooldown_hours": 12,
            # the business-level reorder rule (analytics.reorder_calc): target = max(cover days of demand, multiplier × level)
            "reorder_cover_days": 14, "reorder_level_multiplier": 2.0}
WINDOW_DAYS = 14
UNAVAILABLE_MIN_MENTIONS = 2


# ───────────── settings ─────────────

def settings(conn: Connection, business_id: str) -> dict:
    r = one(conn, """select enabled_kinds, low_stock_days_cover, sales_change_pct, decision_age_hours, price_deviation_pct, cooldown_hours,
                            reorder_cover_days, reorder_level_multiplier, updated_at from sd.alert_settings where business_id = :b""",
            b=business_id)
    if not r:
        return {**DEFAULTS, "enabled_kinds": list(DEFAULTS["enabled_kinds"]), "updated_at": None, "defaults": True}
    return {**r, "enabled_kinds": list(r["enabled_kinds"]), "reorder_level_multiplier": float(r["reorder_level_multiplier"]), "defaults": False}


def save_settings(conn: Connection, m: Member, body: dict) -> dict:
    cur = settings(conn, m.business_id)
    new = {k: (body[k] if body.get(k) is not None else cur[k]) for k in DEFAULTS}
    bad = [k for k in new["enabled_kinds"] if k not in DETECTORS]
    if bad:
        raise ApiError(422, "invalid_request", f"Unknown alert kind(s): {', '.join(bad)}.")
    new["enabled_kinds"] = sorted(set(new["enabled_kinds"]), key=DETECTORS.index)
    mult = Decimal(str(new["reorder_level_multiplier"]))
    if not 1 <= int(new["reorder_cover_days"]) <= 90 or not Decimal(1) <= mult <= Decimal(10) or mult != mult.quantize(Decimal("0.1")):
        raise ApiError(422, "invalid_request", "reorder_cover_days must be 1 to 90 and reorder_level_multiplier 1.0 to 10.0 (one decimal).")
    conn.execute(text("""insert into sd.alert_settings(business_id, enabled_kinds, low_stock_days_cover, sales_change_pct, decision_age_hours,
                                                      price_deviation_pct, cooldown_hours, reorder_cover_days, reorder_level_multiplier, updated_by)
                         values (:b, :ek, :ls, :sc, :da, :pd, :cd, :rc, :rm, cast(:u as uuid))
                         on conflict (business_id) do update set enabled_kinds = excluded.enabled_kinds,
                           low_stock_days_cover = excluded.low_stock_days_cover, sales_change_pct = excluded.sales_change_pct,
                           decision_age_hours = excluded.decision_age_hours, price_deviation_pct = excluded.price_deviation_pct,
                           cooldown_hours = excluded.cooldown_hours, reorder_cover_days = excluded.reorder_cover_days,
                           reorder_level_multiplier = excluded.reorder_level_multiplier, updated_by = excluded.updated_by, updated_at = now()"""),
                 {"b": m.business_id, "ek": new["enabled_kinds"], "ls": new["low_stock_days_cover"], "sc": new["sales_change_pct"],
                  "da": new["decision_age_hours"], "pd": new["price_deviation_pct"], "cd": new["cooldown_hours"],
                  "rc": int(new["reorder_cover_days"]), "rm": str(mult), "u": m.user_id})
    conn.commit()
    return settings(conn, m.business_id)


# ───────────── notifications ─────────────

def notify(conn: Connection, business_id: str, kind: str, severity: str, title: str, body: str, *, dedupe_key: str,
           cooldown_hours: int, link: str | None = None, evidence: list[dict] | None = None) -> int | None:
    """At most one notification per dedupe key per cooldown window (serialised per key with an advisory lock). No commit."""
    conn.execute(text("select pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"sd.notify:{business_id}:{dedupe_key}"})
    if scalar(conn, """select 1 from sd.notifications where business_id = :b and dedupe_key = :d
                       and created_at > now() - make_interval(hours => :h)""", b=business_id, d=dedupe_key, h=cooldown_hours):
        return None
    fault("notification")
    return conn.execute(text("""insert into sd.notifications(business_id, kind, severity, title, body, link, dedupe_key, evidence)
                                values (:b, :k, :s, :t, :body, :l, :d, cast(:e as jsonb)) returning id"""),
                        {"b": business_id, "k": kind, "s": severity, "t": title[:200], "body": body[:2000], "l": link, "d": dedupe_key[:200],
                         "e": json.dumps(evidence or [], default=str)}).scalar()


def notifications(conn: Connection, m: Member, unread: bool = False, limit: int = 100) -> dict:
    items = rows(conn, f"""select id, kind, severity, title, body, link, evidence, action_id, created_at, read_at from sd.notifications
                           where business_id = :b {'and read_at is null' if unread else ''} order by created_at desc, id desc limit :n""",
                 b=m.business_id, n=limit)
    n = scalar(conn, "select count(*) from sd.notifications where business_id = :b and read_at is null", b=m.business_id)
    return {"items": items, "unread_count": int(n)}


def mark_read(conn: Connection, m: Member, nid: int) -> dict:
    r = one(conn, """update sd.notifications set read_at = coalesce(read_at, now()) where business_id = :b and id = :n
                     returning id, read_at""", b=m.business_id, n=nid)
    if not r:
        conn.rollback()
        raise ApiError(404, "not_found", "Notification not found.")
    conn.commit()
    return r


def mark_all_read(conn: Connection, m: Member) -> dict:
    n = conn.execute(text("update sd.notifications set read_at = now() where business_id = :b and read_at is null"), {"b": m.business_id}).rowcount
    conn.commit()
    return {"marked": n}


# ───────────── detectors ─────────────

def _low_stock(conn: Connection, b: str, s: dict) -> list[dict]:
    """Alert when stock is at or below the owner's level or below `low_stock_days_cover` days of cover (the alert policy is this
    detector's own setting). The sales rate, days of cover and the purchase quantity come from analytics.reorder_plan, the one
    reorder rule shared with insights and /ask, so the drafted purchase order matches the quantity those surfaces show."""
    from . import analytics as AN
    out = []
    for r in AN.reorder_plan(conn, b):
        p = {"id": r["product_id"], "name": r["name"], "unit": r["unit"], "stock_milli": r["stock_milli"],
             "low_stock_milli": r["low_stock_milli"], "supplier_id": r["supplier_id"]}
        rate, cover = r["daily_rate_milli"], r["days_of_cover"]
        if not (r["at_or_below_level"] or (rate and r["stock_milli"] < rate * s["low_stock_days_cover"])):
            continue
        qty = r["suggested_qty_milli"]
        cover_txt = f"{cover:.1f} days of cover at {rate / 1000:g} {p['unit']}/day" if cover is not None else "no recent sales rate"
        out.append({"product": p, "rate": rate, "cover": cover, "qty": qty, "reorder": r["reorder"],
                    "qty_rule": f"Suggested order {AN.qty(qty, p['unit'])} (the same reorder rule as Insights and Ask): "
                                f"{r['reorder']['explanation']}",
                    "severity": "critical" if p["stock_milli"] == 0 else "warning",
                    "title": f"Low stock: {p['name']} ({p['stock_milli'] / 1000:g} {p['unit']} left)",
                    "body": f"{cover_txt}; low-stock level {p['low_stock_milli'] / 1000:g} {p['unit']}.",
                    "evidence": [{"type": "product", "id": p["id"], "label": p["name"]}]})
    return out


def _sales_change(conn: Connection, b: str, s: dict) -> list[dict]:
    y = datetime.now(IST).date() - timedelta(days=1)
    r = one(conn, f"""select coalesce(sum(total_paise) filter (where (created_at at time zone '{TZ}')::date = :y), 0)::bigint yday,
                             coalesce(sum(total_paise) filter (where (created_at at time zone '{TZ}')::date between :a and :z), 0)::bigint prior,
                             count(*) filter (where (created_at at time zone '{TZ}')::date between :a and :z)::int prior_orders
                      from sd.orders where business_id = :b and status = 'completed'""",
              b=b, y=y, a=y - timedelta(days=7), z=y - timedelta(days=1))
    avg = int(r["prior"]) // 7
    if not avg or r["prior_orders"] < 3:
        return []
    pct = (int(r["yday"]) - avg) * 100 // avg
    if abs(pct) < s["sales_change_pct"]:
        return []
    word = "up" if pct > 0 else "down"
    return [{"key": f"sales_change:{y.isoformat()}", "severity": "info" if pct > 0 else "warning",
             "title": f"Sales {word} {abs(pct)}% on {y.isoformat()}",
             "body": f"₹{int(r['yday']) / 100:,.0f} vs a 7-day average of ₹{avg / 100:,.0f}.",
             "evidence": [{"type": "day", "id": y.isoformat(), "label": f"revenue {y.isoformat()}"}]}]


def _decision_ageing(conn: Connection, b: str, s: dict) -> list[dict]:
    old = rows(conn, """select d.id, p.name, d.status, d.created_at,
                               (select count(*) from sd.decision_events e where e.decision_id = d.id and e.action = 'deferred')::int deferrals
                        from sd.decisions d join sd.products p on p.business_id = d.business_id and p.id = d.product_id
                        where d.business_id = :b and d.status in ('pending', 'deferred', 'needs_clarification')
                          and (d.created_at < now() - make_interval(hours => :h)
                               or (select count(*) from sd.decision_events e where e.decision_id = d.id and e.action = 'deferred') >= 2)
                        order by d.created_at limit 50""", b=b, h=s["decision_age_hours"])
    if not old:
        return []
    repeated = sum(1 for d in old if d["deferrals"] >= 2)
    return [{"key": "decision_ageing", "severity": "warning",
             "title": f"{len(old)} pending decision(s) need you",
             "body": f"Older than {s['decision_age_hours']} h or deferred repeatedly ({repeated} deferred twice or more).",
             "evidence": [{"type": "decision", "id": d["id"], "label": f"{d['name']} ({d['status']})"} for d in old[:20]]}]


def _price_anomaly(conn: Connection, b: str, s: dict) -> list[dict]:
    rs = rows(conn, """select d.id, d.product_id, p.name, p.unit, d.unit_price_paise, d.status, d.agreement,
                              coalesce((select (e.detail->>'list_price_paise')::int from sd.decision_events e where e.decision_id = d.id
                                        and e.action in ('created', 'updated_by_conversation', 'edited', 'confirmed')
                                        and e.detail ? 'list_price_paise' order by e.id desc limit 1), p.price_paise) list_price
                       from sd.decisions d join sd.products p on p.business_id = d.business_id and p.id = d.product_id
                       where d.business_id = :b and d.created_at > now() - interval '7 days' and d.status not in ('superseded', 'rejected')
                       order by d.id""", b=b)
    out = []
    for r in rs:
        lp = r["list_price"]
        if not lp:
            continue
        dev = (r["unit_price_paise"] - lp) * 100 // lp if r["unit_price_paise"] >= lp else -((lp - r["unit_price_paise"]) * 100 // lp)
        if abs(dev) < s["price_deviation_pct"]:
            continue
        # migration 0032: only a price the customer accepted is "agreed"; a quoted or revised-unaccepted one says so (round 7)
        said = {"not_agreed": "Quoted (not agreed)", "revised_unaccepted": "Revised price, not accepted yet:"}.get(r.get("agreement"), "Agreed")
        out.append({"decision": r, "deviation": dev, "list_price": lp,
                    "title": f"Price {abs(dev)}% {'below' if dev < 0 else 'above'} list: {r['name']}",
                    "body": f"{said} ₹{r['unit_price_paise'] / 100:g}/{r['unit']} vs list ₹{lp / 100:g}/{r['unit']} (decision #{r['id']}, {r['status']}).",
                    "evidence": [{"type": "decision", "id": r["id"], "label": f"decision #{r['id']}"},
                                 {"type": "product", "id": r["product_id"], "label": r["name"]}]})
    return out


# Word characters for product mentions: \w plus Devanagari/Telugu letters AND combining vowel signs (Python's \b breaks
# after a vowel sign, so r"\b(घी)\b" never matched "मुझे घी चाहिए").
_WCH = r"\wऀ-ॿఀ-౿"


def _mention_rx(terms: list) -> re.Pattern | None:
    """Whole-word pattern for a product's name/aliases. ASCII terms need >= 3 chars; Devanagari/Telugu terms >= 2
    (a vowel sign is a char: "घी"). None when no term is usable."""
    words = {w.strip().lower() for w in terms if isinstance(w, str) and w.strip()}
    words = {w for w in words if len(w) >= (3 if w.isascii() else 2)}
    if not words:
        return None
    alt = "|".join(re.escape(w) for w in sorted(words, key=len, reverse=True))
    return re.compile(rf"(?<![{_WCH}])(?:{alt})(?![{_WCH}])", re.I)


def _unavailable_demand(conn: Connection, b: str, s: dict) -> list[dict]:
    cands = rows(conn, """select id, name, aliases, stock_milli, active from sd.products where business_id = :b and (stock_milli = 0 or not active)""", b=b)
    if not cands:
        return []
    utts = rows(conn, """select u.id, u.text from sd.utterances u join sd.conversations c on c.business_id = u.business_id and c.id = u.conversation_id
                         where u.business_id = :b and c.kind = 'counter' and u.speaker_role in ('customer', 'unknown')
                           and u.created_at > now() - make_interval(days => :w) order by u.id desc limit 3000""", b=b, w=WINDOW_DAYS)
    out = []
    for p in cands:
        rx = _mention_rx([p["name"], *(p["aliases"] or [])])
        if rx is None:
            continue  # no usable name/alias: never match every utterance
        hits = [u for u in utts if rx.search(u["text"])]
        if len(hits) < UNAVAILABLE_MIN_MENTIONS:
            continue
        why = "out of stock" if p["active"] else "not in the active catalogue"
        out.append({"key": f"unavailable:{p['id']}", "severity": "warning",
                    "title": f"Customers keep asking for {p['name']} ({why})",
                    "body": f"Mentioned in {len(hits)} customer line(s) in the last {WINDOW_DAYS} days.",
                    "evidence": [{"type": "product", "id": p["id"], "label": p["name"]}] +
                                [{"type": "utterance", "id": u["id"], "label": u["text"][:80]} for u in hits[:10]]})
    return out


def _follow_ups(conn: Connection, b: str, s: dict) -> list[dict]:
    from . import conversations as C
    biz = one(conn, "select id, kind, name from sd.businesses where id = :b", b=b)
    items = C.open_actions(conn, Member(biz["id"], biz["kind"], biz["name"], "system", ""))  # read-only
    out = []
    from .privacy import is_marker
    for i in items:
        if not i["overdue"] or is_marker(i["text"]):  # words removed (consent withdrawn / retention): nothing to chase
            continue
        h = hashlib.sha256(i["text"].encode()).hexdigest()[:12]
        out.append({"key": f"follow_up:{i['source']['conversation_id']}:{h}", "item": i, "severity": "warning" if i["days_overdue"] < 7 else "critical",
                    "title": f"Overdue follow-up: {i['text']}"[:200],
                    "body": f"Due {i['due']} ({i['days_overdue']} day(s) ago), owner {i['owner'] or 'unassigned'}, from \"{i['source']['title'] or 'meeting'}\".",
                    "evidence": [{"type": "meeting_output", "id": i["id"], "label": i["text"][:80]},
                                 {"type": "conversation", "id": i["source"]["conversation_id"], "label": i["source"]["title"] or "meeting"}]})
    return out


def scan(conn: Connection, business_id: str) -> dict:
    """Run every enabled detector for ONE business. No commit (the job commits). Returns counts only."""
    from . import actions as A
    from . import jobs
    s = settings(conn, business_id)
    on = set(s["enabled_kinds"])
    cd = s["cooldown_hours"]
    out = {"notifications": 0, "proposals": 0}

    def note(*a, **kw):
        if notify(conn, business_id, *a, cooldown_hours=cd, **kw):
            out["notifications"] += 1

    def proposed(res):
        if res["created"] or res["updated"]:
            out["proposals"] += 1

    if "low_stock" in on:
        found = _low_stock(conn, business_id, s)
        _expire_resolved(conn, business_id, "low_stock", [f"low_stock:{f['product']['id']}" for f in found])
        for f in found:
            p = f["product"]
            note("low_stock", f["severity"], f["title"], f["body"], dedupe_key=f"low_stock:{p['id']}", evidence=f["evidence"],
                 link=f"/products/{p['id']}")
            if f["qty"] > 0:
                payload, _t, _r, ev, _d = A.normalise(conn, business_id, "purchase_order_draft",
                                                      {"supplier_id": p["supplier_id"], "lines": [{"product_id": p["id"], "qty_milli": f["qty"]}],
                                                       "note": "Suggested by Kaira from the low-stock rule."})
                proposed(A.propose(conn, business_id, "purchase_order_draft", f"Restock {p['name']}: draft purchase order",
                                   f"{f['body']} {f['qty_rule']} Draft only: never sent.",
                                   f["evidence"], payload, detector="low_stock", dedupe_key=f"low_stock:{p['id']}", quiet_after_close_hours=cd))
    if "sales_change" in on:
        for f in _sales_change(conn, business_id, s):
            note("sales_change", f["severity"], f["title"], f["body"], dedupe_key=f["key"], evidence=f["evidence"])
    if "decision_ageing" in on:
        for f in _decision_ageing(conn, business_id, s):
            note("decision_ageing", f["severity"], f["title"], f["body"], dedupe_key=f["key"], evidence=f["evidence"], link="/decisions")
    if "price_anomaly" in on:
        found = _price_anomaly(conn, business_id, s)
        _expire_resolved(conn, business_id, "price_anomaly", [f"price:decision:{f['decision']['id']}" for f in found])
        for f in found:
            d = f["decision"]
            note("price_anomaly", "warning", f["title"], f["body"], dedupe_key=f"price:decision:{d['id']}", evidence=f["evidence"],
                 link=f"/decisions/{d['id']}")
            payload = {"decision_id": d["id"], "product_id": d["product_id"], "product_name": d["name"],
                       "agreed_unit_price_paise": d["unit_price_paise"], "list_price_paise": f["list_price"], "deviation_pct": f["deviation"]}
            proposed(A.propose(conn, business_id, "price_flag", f["title"], f["body"], f["evidence"], payload,
                               detector="price_anomaly", dedupe_key=f"price:decision:{d['id']}", quiet_after_close_hours=24 * 365))
    if "unavailable_demand" in on:
        for f in _unavailable_demand(conn, business_id, s):
            note("unavailable_demand", f["severity"], f["title"], f["body"], dedupe_key=f["key"], evidence=f["evidence"])
    if "follow_up" in on:
        for f in _follow_ups(conn, business_id, s):
            note("follow_up", f["severity"], f["title"], f["body"], dedupe_key=f["key"], evidence=f["evidence"])
            i = f["item"]
            payload, title, _r, _e, due = A.normalise(conn, business_id, "follow_up",
                                                      {"text": i["text"][:500], "owner": i["owner"],
                                                       "source": {"conversation_id": i["source"]["conversation_id"]}})
            # an open follow-up proposal is kept as it is (its due time is fixed when proposed); once closed, it is not re-proposed
            if not _open(conn, business_id, f["key"]):
                proposed(A.propose(conn, business_id, "follow_up", title, f["body"], f["evidence"], payload, detector="follow_up",
                                   dedupe_key=f["key"], due_at=due, quiet_after_close_hours=24 * 365))
    if "reminder" in on:
        for a in rows(conn, """select id from sd.actions where business_id = :b and kind in ('reminder', 'follow_up') and status = 'approved'
                               and due_at <= now() order by id limit 100""", b=business_id):
            jobs.enqueue(conn, "action.execute", business_id, {"action_id": a["id"]}, dedupe_key=f"action.execute:{a['id']}")
    return out


def _expire_resolved(conn: Connection, b: str, detector: str, still: list[str]) -> int:
    """A detector's open proposal whose condition no longer holds (the product was restocked) is expired, so the old terms
    can never be approved and executed on stale data. Only proposals this detector made; never a user's request."""
    from . import actions as A
    n = 0
    for a in rows(conn, """select id, business_id, version from sd.actions where business_id = :b and detector = :d and status = 'proposed'
                           and not (dedupe_key = any(cast(:k as text[]))) order by id for update skip locked""", b=b, d=detector, k=still):
        A._expire(conn, a)
        n += 1
    return n


def _open(conn: Connection, b: str, key: str) -> bool:
    return bool(scalar(conn, "select 1 from sd.actions where business_id = :b and dedupe_key = :k and status in ('proposed', 'approved', 'executing')",
                       b=b, k=key))


def on_event(conn: Connection, business_id: str, event: str, ref_id, *, commit: bool = False) -> list[int]:
    """Event hook (same as jobs.enqueue_after_event): queues memory extraction and a debounced proactive scan."""
    from .jobs import enqueue_after_event
    return enqueue_after_event(conn, business_id, event, ref_id, commit=commit)

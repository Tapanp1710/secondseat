"""Deterministic, rule-based meeting intelligence for Sunday (no LLM, no network).

analyse_meeting(utterances, today) -> summary, decisions, action items,
open questions and topics.

Conventions: weekday names resolve to the next occurrence strictly after
``today``; "next <weekday>" is that weekday of next calendar week; "end of
week" is the coming Friday (today if Friday); "next week" is today + 7 days.
"""
from __future__ import annotations

import calendar
import datetime as _dt
import re
from collections import Counter

METHOD = "rule-based-v1"
ANSWER_WINDOW = 3

_STOP = set("""
a about above after again all also am an and any are aren't as at be because been before being below between both but by
can can't could couldn't did didn't do does doesn't doing don't down during each few for from further get got had has
have haven't having he her here hers him his how i i'd i'll i'm i've if in into is isn't it it's its just let let's like
may me more most my no nor not now of off okay ok on once only or other our ours out over own really same she should so
some such than that that's the their theirs them then there there's these they this those through to too under until up
very was wasn't we we'd we'll we're we've were weren't what when where which while who whom why will with won't would
yeah yes sure great thanks thank right well going think need want know make made one two still even much many via per
yet next last today tomorrow week around please everyone
""".split())

_MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_name) if m}
_MONTHS.update({m.lower(): i for i, m in enumerate(calendar.month_abbr) if m})
_MON = "|".join(sorted(_MONTHS, key=len, reverse=True))
_WD = {n.lower(): i for i, n in enumerate(calendar.day_name)}
_WD_RE = "|".join(_WD)

_DAY_MONTH = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?({_MON})\b\.?(?:,?\s+(\d{{4}}))?", re.I)
_MONTH_DAY = re.compile(rf"\b({_MON})\b\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?\b(?:,?\s+(\d{{4}}))?", re.I)
_WEEKDAY = re.compile(rf"\b(next\s+)?({_WD_RE})\b", re.I)
_TOMORROW = re.compile(r"\btomorrow\b", re.I)
_TODAY = re.compile(r"\b(today|tonight)\b", re.I)
_EOW = re.compile(r"\b(end of (?:the )?week|eow)\b", re.I)
_EOM = re.compile(r"\b(end of (?:the )?month|eom)\b", re.I)
_NEXTWEEK = re.compile(r"\bnext week\b", re.I)
_PREP = re.compile(r"\b(by|before|on|until|due|for)\s+(?:the\s+)?$", re.I)

_DECIDE = re.compile(
    r"\b(we(?:'ve| have)? decided|decided to|let's go with|we(?:'re| are) going with|"
    r"final call|the decision is|approved)\b|(?<!dis)(?<!not )\bagreed\b", re.I)
_NEG_DECIDE = re.compile(r"\b(not|n't|never|yet to|haven't|hasn't)\s+(?:yet\s+)?(?:been\s+)?(?:agreed|approved|decided)\b", re.I)
_COMMIT = re.compile(r"\b(i'll|i will|we'll|we will|i'm going to|let me)\b", re.I)
_NOT_COMMIT = re.compile(r"\b(i'll|we'll|i will|we will|let me)\s+(be honest|see|say|admit|think|be)\b", re.I)
_REQUEST = re.compile(r"\b(can|could|would|will) you\b|\bplease\b|\baction item\b|\bfollow[- ]?up\b|\bto[- ]do\b", re.I)
_DEADLINE = re.compile(r"\b(by|before|due)\s+(?:the\s+)?(?:end of|next|tomorrow|today|\d|" + _MON + "|" + _WD_RE + r")\b", re.I)
_VOCATIVE = re.compile(r"^\s*([A-Z][a-z]+)\s*,\s*(?:can|could|would|will|please)\b")
_ACTION_ITEM = re.compile(r"\baction item\b\s*[:\-]?\s*([A-Z][a-z]+)\s+(?:to|will|should)\b", re.I)
_NOT_NAMES = {"We", "I", "It", "They", "That", "This", "He", "She", "You", "There", "Yes", "No", "Okay", "Sure",
              "Great", "Thanks", "Also", "So", "And", "But", "Please", "Maybe", "Well", "Right", "Next"}
_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9₹\"'(])")
_TOK = re.compile(r"[a-z0-9]+")


def _norm(s: str) -> str:
    return s.replace("’", "'").replace("‘", "'")


def _stem(w: str) -> str:
    return w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w


def _content(s: str) -> list[str]:
    return [_stem(w) for w in _TOK.findall(_norm(s).lower()) if len(w) >= 3 and w not in _STOP]


def _sentences(text: str) -> list[str]:
    return [p.strip() for p in _SPLIT.split(" ".join(text.split())) if p.strip()]


def _mk(y: int, m: int, d: int):
    try:
        return _dt.date(y, m, d)
    except ValueError:
        return None


def _candidates(s: str, today: _dt.date):
    c = []
    for rx, md in ((_DAY_MONTH, False), (_MONTH_DAY, True)):
        for m in rx.finditer(s):
            if md:
                mon, day, yr = _MONTHS[m.group(1).lower()], int(m.group(2)), m.group(3)
            else:
                day, mon, yr = int(m.group(1)), _MONTHS[m.group(2).lower()], m.group(3)
            if yr:
                d = _mk(int(yr), mon, day)
            else:
                d = _mk(today.year, mon, day)
                if d and d < today:
                    d = _mk(today.year + 1, mon, day)
            if d:
                c.append((m.start(), d))
    for m in _WEEKDAY.finditer(s):
        wd = _WD[m.group(2).lower()]
        if m.group(1):
            d = today + _dt.timedelta(days=7 - today.weekday() + wd)
        else:
            d = today + _dt.timedelta(days=((wd - today.weekday()) % 7) or 7)
        c.append((m.start(), d))
    for m in _TOMORROW.finditer(s):
        c.append((m.start(), today + _dt.timedelta(days=1)))
    for m in _TODAY.finditer(s):
        c.append((m.start(), today))
    for m in _EOW.finditer(s):
        c.append((m.start(), today + _dt.timedelta(days=(4 - today.weekday()) % 7)))
    for m in _EOM.finditer(s):
        c.append((m.start(), _dt.date(today.year, today.month, calendar.monthrange(today.year, today.month)[1])))
    for m in _NEXTWEEK.finditer(s):
        c.append((m.start(), today + _dt.timedelta(days=7)))
    return c


def _due(s: str, today: _dt.date):
    ns = _norm(s)
    c = _candidates(ns, today)
    if not c:
        return None
    pref = [x for x in c if _PREP.search(ns[max(0, x[0] - 14):x[0]])]
    return min(pref or c, key=lambda x: x[0])[1].isoformat()


def _first(name: str) -> str:
    parts = re.sub(r"\(.*?\)", "", name or "").split()
    return parts[0] if parts else ""


def analyse_meeting(utterances: list[dict], today: _dt.date) -> dict:
    utts = []
    for i, u in enumerate(utterances or []):
        if not isinstance(u, dict):
            continue
        text = u.get("text")
        text = text if isinstance(text, str) else ""
        if not text.strip():
            continue
        spk = u.get("speaker")
        utts.append({"id": u.get("id", i), "speaker": str(spk).strip() if spk else "Unknown", "text": text})

    # participant names (speakers + vocatives) for "X will ..." attribution
    names = {_first(u["speaker"]) for u in utts} - {""}
    for u in utts:
        m = _VOCATIVE.match(u["text"])
        if m and m.group(1) not in _NOT_NAMES:
            names.add(m.group(1))
    alt = "|".join(map(re.escape, sorted(names)))
    name_will = re.compile(r"\b(" + alt + r")\s+(?:will|to)\s+[a-z]{3,}") if names else None
    name_req = re.compile(r"\b(" + alt + r"),?\s+(?:can|could|would|will|please)\b") if names else None

    sents = []
    for pos, u in enumerate(utts):
        for s in _sentences(u["text"]):
            n = _norm(s)
            sents.append({"text": s, "n": n, "q": n.rstrip().endswith("?"), "u": pos, "uid": u["id"],
                          "spk": u["speaker"], "toks": _content(s), "nwords": len(_TOK.findall(n.lower()))})

    decisions, actions, questions = [], [], []
    for s in sents:
        n, spk = s["n"], s["spk"]
        s["dec"] = s["act"] = False
        if not s["q"] and _DECIDE.search(n) and not _NEG_DECIDE.search(n):
            s["dec"] = True
            decisions.append({"text": s["text"], "utterance_id": s["uid"], "speaker": spk})
        owner, is_act = None, False
        m = _VOCATIVE.match(s["text"]) or _ACTION_ITEM.search(n)
        mm = None
        if m and m.group(1) not in _NOT_NAMES:
            owner, is_act = m.group(1), True
        elif name_req and (mm := name_req.search(n)):
            owner, is_act = mm.group(1), True
        elif _COMMIT.search(n) and not _NOT_COMMIT.search(n) and not s["q"]:
            owner, is_act = spk, True
        elif name_will and not s["q"] and (mm := name_will.search(n)):
            owner, is_act = mm.group(1), True
        elif _REQUEST.search(n) or _DEADLINE.search(n):
            is_act = True
        if is_act and s["nwords"] >= 3:
            s["act"] = True
            actions.append({"text": s["text"], "owner": owner, "due": _due(s["text"], today), "utterance_id": s["uid"]})
        if s["q"] and not s["act"] and s["nwords"] >= 3:
            questions.append(s)

    open_q = []
    for q in questions:
        qw = set(q["toks"])
        answered = False
        for v in utts[q["u"] + 1: q["u"] + 1 + ANSWER_WINDOW]:
            if v["speaker"] == q["spk"] or v["text"].strip().endswith("?"):
                continue
            if len(qw & set(_content(v["text"]))) >= 2:
                answered = True
                break
        if not answered:
            open_q.append({"text": q["text"], "utterance_id": q["uid"], "speaker": q["spk"]})

    spk_tokens = {_stem(t) for n in names for t in _TOK.findall(n.lower())}
    freq, first_seen = Counter(), {}
    for i, s in enumerate(sents):
        for w in s["toks"]:
            if w in spk_tokens:
                continue
            freq[w] += 1
            first_seen.setdefault(w, i)
    topics = [w for w, _ in sorted(freq.items(), key=lambda kv: (-kv[1], first_seen[kv[0]]))[:6]]

    def score(s):
        ws = set(s["toks"])
        return sum(freq[w] for w in ws) / (len(ws) ** 0.5) if ws else 0.0

    cand = [(i, s) for i, s in enumerate(sents) if not s["q"] and 4 <= s["nwords"] <= 45]
    picked, seen = [], set()

    def take(pool, limit):
        n = 0
        for _, s in pool:
            if len(picked) >= 5 or n >= limit:
                break
            key = " ".join(_TOK.findall(s["n"].lower()))
            if key in seen:
                continue
            seen.add(key)
            picked.append(s)
            n += 1

    take([c for c in cand if c[1]["dec"]], 3)
    take([c for c in cand if c[1]["act"]], 2)
    take(sorted((c for c in cand if not c[1]["dec"] and not c[1]["act"]), key=lambda c: (-score(c[1]), c[0])), 5)
    summary = [f"{s['text'].rstrip(' .!;:,')}. ({s['spk']})" for s in picked]

    return {"summary": summary, "decisions": decisions, "action_items": actions,
            "open_questions": open_q, "topics": topics, "method": METHOD}

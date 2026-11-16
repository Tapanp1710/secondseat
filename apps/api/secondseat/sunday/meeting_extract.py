"""Deterministic, rule-based meeting intelligence for Sunday (no LLM, no network).

analyse_meeting(utterances, today) -> summary, decisions, action items,
open questions and topics.

Conventions: weekday names resolve to the next occurrence strictly after
``today``; "next <weekday>" is that weekday of next calendar week; "end of
week" is the coming Friday (today if Friday); "next week" is today + 7 days;
"the 3rd" is the next such day of a month on or after today; "in N days" and
"day after tomorrow" count from today. Romanised Hindi/Telugu: "kal tak" /
"repu" = tomorrow, "parso" / "ellundi" = day after tomorrow, "<day> tak" /
"<day> lopala" = by <day>.

Owners are only ever stated ones: the speaker of a first-person singular
commitment ("I'll", "main ... karunga", "nenu ... chestanu"), the person a
request is addressed to by name, or a named participant ("Rohit will ...").
"We'll ..." names no single owner. Questions are not tasks unless they are
requests ("can you ...?"). Proposals, hedged or past-tense references, and
decisions later reversed in the same meeting ("scrap that", "decided not to
...") are not reported as decisions; reversed ones are listed separately.
"""
from __future__ import annotations

import calendar
import datetime as _dt
import re
from collections import Counter

METHOD = "rule-based-v2"
UNKNOWN = "Unknown speaker"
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
_TOMORROW = re.compile(r"\b(?<!after )(?:tomorrow|kal tak|repu)\b", re.I)
_DAY_AFTER = re.compile(r"\b(?:day after tomorrow|parso|parson|ellundi)\b", re.I)
_IN_DAYS = re.compile(r"\bin\s+(\d{1,2}|a|one|two|three|four|five|six|seven|ten)\s+(days?|weeks?)\b", re.I)
_NUMS = {"a": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "ten": 10}
_ORDINAL = re.compile(r"\b(?:by|before|on|due|until)\s+the\s+(\d{1,2})(?:st|nd|rd|th)\b(?!\s+(?:of\s+)?(?:" + _MON + r")\b)", re.I)
_TODAY = re.compile(r"\b(today|tonight)\b", re.I)
_EOW = re.compile(r"\b(end of (?:the )?week|eow)\b", re.I)
_EOM = re.compile(r"\b(end of (?:the )?month|eom)\b", re.I)
_NEXTWEEK = re.compile(r"\b(?:next week|agle hafte|vachhe vaaram)\b", re.I)
_PREP = re.compile(r"\b(by|before|on|until|due|for)\s+(?:the\s+)?$", re.I)
_POSTP = re.compile(r"^\s*(?:tak|lopala|lopu|varaku)\b", re.I)  # Hindi/Telugu postpositions: "Friday tak" = by Friday

_DECIDE = re.compile(
    r"\b(we(?:'ve| have)? decided|decided to|let's go with|we(?:'re| are) going with|"
    r"final call|the decision is|approved)\b|(?<!dis)(?<!not )\bagreed\b", re.I)
_DECIDE_XL = re.compile(r"\b(?:decide (?:kiya|kar liya|ho gaya)|faisl[ae]|tay (?:kiya|hua|ho gaya)|decide chesa(?:m|mu)|"
                        r"nirnayam (?:teesukunnam|tisukunnam))\b", re.I)  # romanised Hindi / Telugu
_STRONG_DECIDE = re.compile(r"\b(let's go with|we(?:'re| are) going with|final call|the decision is)\b", re.I)
_NEG_DECIDE = re.compile(r"\b(not|n't|never|yet to|haven't|hasn't)\s+(?:yet\s+)?(?:been\s+)?(?:agreed|approved|decided)\b|"
                         r"\b(?:decide|faisl[ae]|final|tay)\s+(?:\w+\s+){0,2}(?:nahi|nahin|ledu)\b", re.I)
# a requirement ("must be approved"), a hedge or proposal, or a reference to an earlier meeting is not a decision taken now
_MODAL_DECIDE = re.compile(r"\b(?:to|must|should|will|would|could|can|may|might|need|needs)\s+(?:not\s+)?(?:be|get)\s+"
                           r"(?:approved|agreed|decided)\b", re.I)
_HEDGE = re.compile(r"\b(maybe|perhaps|might|possibly|probably|not sure|unsure|what if|how about|i suggest|i propose|we could|"
                    r"shayad|bahusa)\b", re.I)
_PAST_REF = re.compile(r"\b(last (?:week|month|meeting|time|quarter)|previous meeting|previously|earlier|yesterday|"
                       r"as (?:we )?(?:agreed|decided) (?:before|earlier))\b", re.I)
# a later statement withdrawing a decision: anaphoric ("scrap that") withdraws the latest decision; a negated choice
# ("let's not go with red", "decided not to open in Kochi") withdraws the latest earlier decision sharing a topic word
_REVERSE_ANA = re.compile(r"\b(scrap that|scratch that|cancel that|forget that|on second thought|change of plan|ignore that|"
                          r"we(?:'re| are) reversing|reverse (?:that|the decision))\b", re.I)
_REVERSE_NEG = re.compile(r"\b(let's not|let us not|decided not to|we(?:'re| are) not going with|not going ahead with|"
                          r"no longer going (?:with|to))\b", re.I)
_COMMIT = re.compile(r"\b(i'll|i will|we'll|we will|i'm going to|i am going to|let me)\b", re.I)
_COMMIT_XL = re.compile(r"\bmain\b.*\b(?:kar dunga|kar dungi|karunga|karungi|karoonga|karoongi|dunga|dungi|lunga|lungi|bhejunga|"
                        r"bhejungi)\b|\bnenu\b.*\b\w+(?:stanu|sthanu|tanu|thanu)\b", re.I)  # Hindi / Telugu first person future
_WE = re.compile(r"\b(we'll|we will)\b", re.I)
_NOT_COMMIT = re.compile(r"\b(i'll|we'll|i will|we will|let me)\s+(be honest|see|say|admit|think|be|know)\b|"
                         r"\b(i'm|i am|we're|we are) going to be\b", re.I)
_REQUEST = re.compile(r"\b(can|could|would|will) you\b|\bplease\b|\baction item\b|\bfollow[- ]?up\b|\bto[- ]do\b", re.I)
_YOU_REQ = re.compile(r"\b(can|could|would|will) you\b|\bplease\b", re.I)  # a question that is really a request
_REQ_XL = re.compile(r"\bkya (?:aap|tum)\b.*\b(?:sakte|sakti|sakoge|sakogi|karenge|karengi|karoge|karogi)\b|"
                     r"\b(?:dena|dijiye|dijiyega)\b|\b\w+(?:galava|galara|galaru)\b|\b(?:cheyandi|cheyyi|pampandi)\b", re.I)
_OBLIGE = re.compile(r"\b(needs? to|has to|have to|must|is due|are due|deadline)\b", re.I)  # "X needs to be filed by Friday"
# "Zed will order the samples by Friday": a named person's commitment is a task even when the person is not a participant
# (it then has no owner: the name is not verified as someone in the meeting)
_NAMED_WILL = re.compile(r"\b(?!(?:The|It|They|This|That|There|We|He|She|You|What|Who|Which)\b)[A-Z][a-z]+ will [a-z]{3,}")
_VOCATIVE = re.compile(r"^\s*([A-Z][a-z]+)\s*,\s*(?:(?:can|could|would|will)\s+you\b|please\b)")
_VOC_NAME = re.compile(r"^\s*([A-Z][a-z]+)\s*,")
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


def _key(s: str) -> str:
    return " ".join(_TOK.findall(_norm(s).lower()))


def _sentences(text: str) -> list[str]:
    return [p.strip() for p in _SPLIT.split(" ".join(text.split())) if p.strip()]


def _mk(y: int, m: int, d: int):
    try:
        return _dt.date(y, m, d)
    except ValueError:
        return None


def _candidates(s: str, today: _dt.date):
    """[(start, end, date)] for every date expression in s."""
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
                c.append((m.start(), m.end(), d))
    for m in _WEEKDAY.finditer(s):
        wd = _WD[m.group(2).lower()]
        if m.group(1):
            d = today + _dt.timedelta(days=7 - today.weekday() + wd)
        else:
            d = today + _dt.timedelta(days=((wd - today.weekday()) % 7) or 7)
        c.append((m.start(), m.end(), d))
    for m in _TOMORROW.finditer(s):
        c.append((m.start(), m.end(), today + _dt.timedelta(days=1)))
    for m in _DAY_AFTER.finditer(s):
        c.append((m.start(), m.end(), today + _dt.timedelta(days=2)))
    for m in _IN_DAYS.finditer(s):
        n = int(m.group(1)) if m.group(1).isdigit() else _NUMS[m.group(1).lower()]
        c.append((m.start(), m.end(), today + _dt.timedelta(days=n * (7 if m.group(2).lower().startswith("week") else 1))))
    for m in _ORDINAL.finditer(s):
        day, y, mo = int(m.group(1)), today.year, today.month
        d = _mk(y, mo, day)
        if d is None or d < today:
            y, mo = (y + 1, 1) if mo == 12 else (y, mo + 1)
            d = _mk(y, mo, day)
        if d:
            c.append((m.start(1), m.end(), d))
    for m in _TODAY.finditer(s):
        c.append((m.start(), m.end(), today))
    for m in _EOW.finditer(s):
        c.append((m.start(), m.end(), today + _dt.timedelta(days=(4 - today.weekday()) % 7)))
    for m in _EOM.finditer(s):
        c.append((m.start(), m.end(), _dt.date(today.year, today.month, calendar.monthrange(today.year, today.month)[1])))
    for m in _NEXTWEEK.finditer(s):
        c.append((m.start(), m.end(), today + _dt.timedelta(days=7)))
    return c


def _due(s: str, today: _dt.date):
    ns = _norm(s)
    c = _candidates(ns, today)
    if not c:
        return None
    pref = [x for x in c if _PREP.search(ns[max(0, x[0] - 14):x[0]]) or _POSTP.match(ns[x[1]:x[1] + 10])]
    return min(pref or c, key=lambda x: x[0])[2].isoformat()


def is_unknown(name) -> bool:
    n = (name or "").strip().lower()
    return n in ("", "unknown", "participant", "speaker", "unidentified") or n.startswith("unknown")


def _first(name: str) -> str:
    parts = re.sub(r"\(.*?\)", "", name or "").split()
    return parts[0] if parts else ""


_CUE_WORDS = {"decided", "decide", "agreed", "approved", "going", "actually", "instead"}
REVERSAL_WINDOW = 6  # utterances: "scrap that" withdraws a decision taken just before, not one from much earlier


def _addressee(text: str) -> str | None:
    """The name a request is addressed to ("Rohit, can you ...", "Meera, kya aap ... kar sakti hain?"), else None.
    A vocative question that is not a request ("Rohit, will the shipment arrive?") has no addressee-owner."""
    m = _VOC_NAME.match(_norm(text))
    if not m or m.group(1) in _NOT_NAMES:
        return None
    return m.group(1) if (_VOCATIVE.match(_norm(text)) or _REQ_XL.search(_norm(text))) else None


def _is_decision(s: dict) -> bool:
    n = s["n"]
    if s["q"]:
        return False
    cue = _DECIDE.search(n) or _DECIDE_XL.search(n)
    if not cue or _NEG_DECIDE.search(n) or _MODAL_DECIDE.search(n):
        return False
    h = _HEDGE.search(n)
    if h and h.start() < cue.end():  # "maybe we should ...", "I'm not sure it's approved"
        return False
    if _PAST_REF.search(n) and not _STRONG_DECIDE.search(n):  # "last week we agreed to ..." restates, it does not decide
        return False
    return True


def _withdraw(s: dict, decisions: list[dict], reversed_: list[dict]) -> None:
    """A later statement in the same meeting withdraws an earlier decision: it is moved to `reversed_` with the evidence."""
    n, target = s["n"], None
    earlier = [d for d in decisions if d["_s"]["u"] < s["u"] or (d["_s"]["u"] == s["u"] and d["_s"] is not s)]
    if _REVERSE_ANA.search(n):
        recent = [d for d in earlier if s["u"] - d["_s"]["u"] <= REVERSAL_WINDOW]
        target = recent[-1] if recent else None
    elif _REVERSE_NEG.search(n):
        mine = set(s["toks"]) - _CUE_WORDS
        target = next((d for d in reversed(earlier) if mine & (set(d["_s"]["toks"]) - _CUE_WORDS)), None)
    if target is not None:
        decisions.remove(target)
        target["_s"]["dec"], target["_s"]["rev"] = False, True
        reversed_.append({"text": target["text"], "utterance_id": target["utterance_id"], "speaker": target["speaker"],
                          "reversed_by": {"text": s["text"], "utterance_id": s["uid"], "speaker": s["spk"]}})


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
        spk = str(spk).strip() if spk else ""
        utts.append({"id": u.get("id", i), "speaker": UNKNOWN if is_unknown(spk) else spk, "text": text})

    # participant names (speakers + vocatives) for "X will ..." attribution
    names = {_first(u["speaker"]) for u in utts if not is_unknown(u["speaker"])} - {""}
    for u in utts:
        v = _addressee(u["text"])
        if v:
            names.add(v)
    alt = "|".join(map(re.escape, sorted(names)))
    name_will = re.compile(r"\b(" + alt + r")\s+(?:will|to)\s+[a-z]{3,}") if names else None
    name_req = re.compile(r"\b(" + alt + r"),?\s+(?:(?:can|could|would|will)\s+you|please)\b") if names else None

    sents = []
    for pos, u in enumerate(utts):
        for s in _sentences(u["text"]):
            n = _norm(s)
            sents.append({"text": s, "n": n, "q": n.rstrip().endswith("?"), "u": pos, "uid": u["id"],
                          "spk": u["speaker"], "toks": _content(s), "nwords": len(_TOK.findall(n.lower()))})

    decisions, actions, questions, reversed_ = [], [], [], []
    for s in sents:
        n, spk = s["n"], s["spk"]
        s["dec"] = s["act"] = s["rev"] = False
        if not s["q"]:
            _withdraw(s, decisions, reversed_)
        if _is_decision(s):
            s["dec"] = True
            if not any(_key(d["text"]) == _key(s["text"]) and d["speaker"] == spk for d in decisions):
                decisions.append({"text": s["text"], "utterance_id": s["uid"], "speaker": spk, "_s": s})
        owner, is_act, ev = None, False, None
        voc = _addressee(s["text"])
        m = _ACTION_ITEM.search(n)
        mm = None
        if voc:
            owner, is_act, ev = voc, True, "addressed"
        elif m and m.group(1) not in _NOT_NAMES:
            owner, is_act, ev = m.group(1), True, "addressed"
        elif name_req and (mm := name_req.search(n)):
            owner, is_act, ev = mm.group(1), True, "addressed"
        elif (_COMMIT.search(n) or _COMMIT_XL.search(n)) and not _NOT_COMMIT.search(n) and not s["q"]:
            # a first-person singular commitment is owned by its speaker, only when the speaker is a named participant;
            # "we'll ..." is a task with no single stated owner
            singular = _COMMIT_XL.search(n) or any(not _WE.fullmatch(x.group(0)) for x in _COMMIT.finditer(n))
            owner, is_act = (None, True) if is_unknown(spk) or not singular else (spk, True)
            ev = None if owner is None else "speaker"
        elif name_will and not s["q"] and (mm := name_will.search(n)):
            owner, is_act, ev = mm.group(1), True, "named"
        elif (_REQUEST.search(n) or _REQ_XL.search(n)) and (not s["q"] or _YOU_REQ.search(n) or _REQ_XL.search(n)):
            is_act = True
        elif not s["q"] and (_OBLIGE.search(n) or _NAMED_WILL.search(n)) and _due(s["text"], today):
            is_act = True  # a deadline counts only with an obligation ("needs to be filed by Friday"), never a status
        if is_act and s["nwords"] >= 3:
            s["act"] = True
            if not any(_key(a["text"]) == _key(s["text"]) and a["owner"] == owner for a in actions):
                actions.append({"text": s["text"], "owner": owner, "owner_evidence": ev, "due": _due(s["text"], today),
                                "utterance_id": s["uid"], "speaker": spk})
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

    cand = [(i, s) for i, s in enumerate(sents) if not s["q"] and not s["rev"] and 4 <= s["nwords"] <= 45]
    picked, seen_keys, covered = [], [], set()

    def near_dup(s):
        a = set(s["toks"])
        for b in seen_keys:
            if s["key"] == b[0] or (a and b[1] and len(a & b[1]) / len(a | b[1]) >= 0.6):
                return True
        return False

    def take(pool, limit):
        n = 0
        for _, s in pool:
            if len(picked) >= 5 or n >= limit:
                break
            s["key"] = _key(s["n"])
            if near_dup(s):
                continue
            seen_keys.append((s["key"], set(s["toks"])))
            covered.update(s["toks"])
            picked.append(s)
            n += 1

    take([c for c in cand if c[1]["dec"]], 3)
    take([c for c in cand if c[1]["act"]], 2)
    # topic grouping: each further bullet must add the most not-yet-covered topic words (diverse, not repetitive)
    rest = [c for c in cand if not c[1]["dec"] and not c[1]["act"]]
    while len(picked) < 5 and rest:
        def gain(c):
            ws = set(c[1]["toks"])
            new = ws - covered
            return (sum(freq[w] for w in new) + 0.25 * sum(freq[w] for w in ws & covered)) / (len(ws) ** 0.5) if ws else 0.0
        best = max(rest, key=lambda c: (gain(c), -c[0]))
        rest.remove(best)
        before = len(picked)
        take([best], 1)
        if len(picked) == before:
            continue
    picked.sort(key=lambda s: (not s["dec"], not s["act"]))  # decisions, then actions, then context (stable: meeting order)
    summary_items = [{"text": f"{s['text'].rstrip(' .!;:,')}.", "speaker": s["spk"], "utterance_id": s["uid"]} for s in picked]
    summary = [f"{x['text']} ({x['speaker']})" for x in summary_items]

    decisions = [{k: v for k, v in d.items() if k != "_s"} for d in decisions]
    return {"summary": summary, "summary_items": summary_items, "decisions": decisions, "action_items": actions,
            "open_questions": open_q, "topics": topics, "reversed_decisions": reversed_, "method": METHOD}

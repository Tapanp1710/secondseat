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

Implicit decisions: settling phrases ("the plan is settled", "it's final",
"we're going ahead with", "yeh final hai"); a proposal ratified right after
by a different, identified speaker ("I agree", "sounds good, let's do it",
"haan theek hai, yahi karte hain", "sare, alage cheddam") becomes a decision
on the proposal's utterance with `ratified_by` evidence; "forget that, we're
switching to Y" withdraws the old decision and states the new one. Hedged or
sarcastic proposals ("I guess we could") are never ratified, and a proposal
nobody ratifies is reported under `proposals`, never as a decision. A bare
imperative is owned by the person addressed by name in the same sentence
("Kabir, take them off the site by Friday"); unaddressed, it is a task only
with a stated deadline and has no owner.

Output kinds are kept apart: proposals, open_questions, action_items
(commitments and requests), decisions, reversed_decisions (withdrawn).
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
_TODAY = re.compile(r"\b(today|tonight|aaj)\b", re.I)
_EOW = re.compile(r"\b(end of (?:the )?week|eow)\b", re.I)
_EOM = re.compile(r"\b(end of (?:the )?month|eom)\b", re.I)
_NEXTWEEK = re.compile(r"\b(?:next week|agle hafte|vachhe vaaram)\b", re.I)
_PREP = re.compile(r"\b(by|before|on|until|due|for)\s+(?:the\s+)?$", re.I)
_POSTP = re.compile(r"^\s*(?:tak|lopala|lopu|varaku)\b", re.I)  # Hindi/Telugu postpositions: "Friday tak" = by Friday

# reported speech: what someone else said, not what this meeting decides or commits to
_REPORTED = (r"\b(?:said|says|told (?:me|us|him|her|them)|tells|mentioned|claims?|claimed|according to|ne kaha|ne bola|ne boli|"
             r"unhone kaha|usne kaha|keh rah[ae]|bol rah[ae]|kaha ki|bola ki|cheppadu|cheppindi|cheppaaru|annadu|annaru)\b")
_DECIDE = re.compile(
    r"\b(we(?:'ve| have)? decided|decided to|let's go with|we(?:'re| are) going with|"
    r"final call|the decision is|approved|we(?:'re| are) going ahead with|we(?:'re| are) switching to(?! the next\b)|"
    r"(?:that's|that is|it's|it is|the plan is|so that's)\s+(?:all\s+)?(?:settled|final)|settled then|done deal)\b|"
    r"(?<!dis)(?<!not )\bagreed\b", re.I)
_DECIDE_XL = re.compile(r"\b(?:decide (?:kiya|kar liya|ho gaya)|faisl[ae]|tay (?:kiya|hua|ho gaya)|decide chesa(?:m|mu)|"
                        r"nirnayam (?:teesukunnam|tisukunnam)|(?:yeh|ye|yahi|idi|ide) final(?: hai| ho gaya)?|final ho gaya)\b",
                        re.I)  # romanised Hindi / Telugu
_STRONG_DECIDE = re.compile(r"\b(let's go with|we(?:'re| are) going with|final call|the decision is)\b", re.I)
_NEG_DECIDE = re.compile(r"\b(not|n't|never|yet to|haven't|hasn't|nothing is|nothing's)\s+(?:yet\s+)?(?:been\s+)?"
                         r"(?:agreed|approved|decided|settled|final)\b|"
                         # a condition is not a decision: "once the plan is settled, ...", "if it's final, ..."
                         r"\b(?:once|when|if|until|unless|before|after)\s+(?:\w+\s+){0,3}?(?:is|'s|are|gets?)\s+(?:settled|final)\b|"
                         r"\b(?:decide|faisl[ae]|final|tay)\s+(?:\w+\s+){0,2}(?:nahi|nahin|ledu)\b|"
                         # reported speech is not this meeting deciding: "The vendor said it's final", "Rohit told me the plan
                         # is settled", "unhone kaha final hai"
                         + _REPORTED + r".*\b(?:agreed|approved|decided|settled|final|faisl[ae]|tay)\b", re.I)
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
                          r"woh? chhodo|woh? rehne do|adi vaddu|we(?:'re| are) reversing|reverse (?:that|the decision))\b", re.I)
_REVERSE_NEG = re.compile(r"\b(let's not|let us not|decided not to|we(?:'re| are) not going with|not going ahead with|"
                          r"no longer going (?:with|to))\b", re.I)
_COMMIT = re.compile(r"\b(i'll|i will|we'll|we will|i'm going to|i am going to|let me)\b", re.I)
_COMMIT_XL = re.compile(r"\bmain\b.*\b(?:kar dunga|kar dungi|karunga|karungi|karoonga|karoongi|dunga|dungi|lunga|lungi|bhejunga|"
                        r"bhejungi)\b|\bnenu\b.*\b\w+(?:stanu|sthanu|tanu|thanu)\b|"
                        # first person singular by verb form alone: Hindi "-unga/-ungi" futures ("kal tak bhej dunga") and the
                        # compound "bhej deta/deti hoon", "check kar leti hoon" (not "karti hoon" or "sochta hoon")
                        r"\b(?:dunga|dungi|lunga|lungi|karunga|karungi|bhejunga|bhejungi|bataunga|bataungi)\b|"
                        r"\b[a-z]+\s+(?:de|le)(?:ta|ti)\s+h(?:oo|u)n\b", re.I)  # Hindi / Telugu first person future
_COMMIT_TE = re.compile(r"(?<![A-Za-z])[a-z]+(?:stanu|sthanu)\b")  # Telugu 1st person future without "nenu": "pampistanu"
_NOT_COMMIT_XL = re.compile(r"\b(?:nahi|nahin|mat)\s+(?:\w+\s+)?(?:dunga|dungi|karunga|karungi|lunga|lungi)\b|"
                            r"\b(?:soch|dekh)(?:unga|ungi)\b|"  # "nahi dunga" (refusal), "sochunga" (I'll think)
                            + _REPORTED, re.I)  # "Rahul ne kaha woh dunga": someone else's promise, not the speaker's
_WE = re.compile(r"\b(we'll|we will)\b", re.I)
_NOT_COMMIT = re.compile(r"\b(i'll|we'll|i will|we will|let me)\s+(be honest|see|say|admit|think|be|know)\b|"
                         r"\b(i'm|i am|we're|we are) going to be\b", re.I)
_REQUEST = re.compile(r"\b(can|could|would|will) you\b|\bplease\b|\baction item\b|\bfollow[- ]?up\b|\bto[- ]do\b", re.I)
_YOU_REQ = re.compile(r"\b(can|could|would|will) you\b|\bplease\b", re.I)  # a question that is really a request
_REQ_XL = re.compile(r"\bkya (?:aap|tum)\b.*\b(?:sakte|sakti|sakoge|sakogi|karenge|karengi|karoge|karogi)\b|"
                     r"\b(?:dena|dijiye|dijiyega)\b|\b\w+(?:galava|galara|galaru)\b|\b(?:cheyandi|cheyyi|pampandi|ivvandi|pettandi)\b|"
                     # Hindi imperatives: "bhej do", "final kar do", "mangwa do", "bhejo"
                     r"\b(?:bhej|kar|bana|bata|dikha|nikal|hata|daal|bhijwa|mangwa|rakh|likh|bula|bhar)\s+(?:do|dijiye)\b|"
                     r"\b(?:bhejo|batao|hatao|nikalo|banao|mangwao|likho|bulao|bhejiye|bhijwao)\b", re.I)
# "ho jayega" (it will get done) states no owner; with a stated deadline it is a task without an owner
_OBLIGE = re.compile(r"\b(needs? to|has to|have to|must|is due|are due|deadline|ho jaa?yega|ho jaa?yegi)\b", re.I)  # "X needs to be filed by Friday"
# "Zed will order the samples by Friday": a named person's commitment is a task even when the person is not a participant
# (it then has no owner: the name is not verified as someone in the meeting)
_NAMED_WILL = re.compile(r"\b(?!(?:The|It|They|This|That|There|We|He|She|You|What|Who|Which)\b)[A-Z][a-z]+ will [a-z]{3,}")
_VOCATIVE = re.compile(r"^\s*([A-Z][a-z]+)\s*,\s*(?:(?:can|could|would|will)\s+you\b|please\b)")
_VOC_NAME = re.compile(r"^\s*([A-Z][a-z]+)\s*,")
_ACTION_ITEM = re.compile(r"\baction item\b\s*[:\-]?\s*([A-Z][a-z]+)\s+(?:to|will|should)\b", re.I)
_NOT_NAMES = {"We", "I", "It", "They", "That", "This", "He", "She", "You", "There", "Yes", "No", "Okay", "Sure",
              "Great", "Thanks", "Also", "So", "And", "But", "Please", "Maybe", "Well", "Right", "Next", "Then", "Now", "First",
              "Finally", "Today", "Guys", "Team", "Folks", "Everyone", "Look", "Listen", "Ok", "Fine", "Cool", "Hmm", "Ha",
              "Haan", "Achha", "Accha", "Theek", "Chalo", "Toh", "Sare", "Ji", "Actually", "Again", "Just", "Agreed", "Done",
              # forms of address and calendar words are not people: "Send me the report by Friday, Sir." has no named owner
              "Sir", "Madam", "Maam", "Ma", "Boss", "Bhai", "Bhaiya", "Didi", "Dada", "Anna", "Akka", "Garu", "Saab", "Sahab",
              "Buddy", "Dude", "Friends", "People", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday",
              "Sunday", "Tomorrow", "Tonight", "January", "February", "March", "April", "May", "June", "July", "August",
              "September", "October", "November", "December"}
# imperatives that make a task: addressed by name in the same sentence ("Kabir, take them off the site by Friday",
# "Update the size chart by Wednesday, Meera") the named person owns it; with no addressee it is a task only when a
# deadline is stated ("Call the printer before Friday") and it has no owner
_IMP_VERBS = ("send|share|take|put|call|check|update|book|order|email|mail|ping|prepare|draft|fix|remove|add|upload|finish|"
              "review|confirm|schedule|get|set|move|publish|post|reach|ask|write|create|print|pay|collect|arrange|ship|pull|"
              "change|tell|find|bring|file|submit|close|cancel|raise|start|contact|coordinate|compile|finali[sz]e|renew|block|"
              "chase|follow|inform|notify|organi[sz]e|place|buy|hire|verify|label|pack|deliver|refund|sign|draw|design|make")
_WE_STATEMENT = re.compile(r"\b(?:we|we'll|we're|we've|let's|our|us|hum|humne|apan|manam|memu|mana)\b", re.I)
# "Kabir, take a look at this" is a remark, not a task, unless a deadline is stated
_GLANCE = re.compile(r"\b(?:take|have)\s+a\s+(?:quick\s+)?look\b|\bcheck\s+(?:this|it|that)\s+out\b", re.I)
_IMP_NAMED = re.compile(r"^\s*([A-Z][a-z]+)\s*,\s*(?:(?:just|also|then|now)\s+)?(?:" + _IMP_VERBS + r")\b")
_IMP_TRAIL = re.compile(r"^.*,\s*([A-Z][a-z]+)\s*[.!]?\s*$")
# a sentence-initial verb followed by an object ("Send me ...", "Call the printer ..."), not "Book sales were up ..."
_IMP_BARE = re.compile(r"^\s*(?:" + _IMP_VERBS + r")\s+(?:(?:out|up|off|over|back|down)\s+)?(?:me|us|him|her|them|it|the|a|an|"
                       r"this|that|these|those|our|your|my|all|both|every|each|two|three|four|five|ten|\d+)\b", re.I)
_DEADLINE_WORD = re.compile(r"\b(?:by|before|until|till)\s+(?:the\s+)?(?:end of\s+|next\s+)?\S|\b(?:tomorrow|today|tonight|eow|"
                            r"kal tak|repu|aaj)\b|\b(?:tak|lopala|lopu)\b", re.I)
# proposals: a suggestion that only becomes a decision when another participant ratifies it
_PROPOSE = re.compile(r"\b(?:maybe|perhaps|possibly|what if|how about|what about|i suggest|i propose|we could|we should|"
                      r"should we|shall we|why don't we|shayad|bahusa|cheddam)\b|\blet's (?!think|discuss|revisit|talk|see|wait|"
                      r"look|decide|check|start|move on|not|keep|go with)\w+|\b(?:hum|manam)\b.*\b(?:sakte hain|cheyochu)\b|"
                      r"\b\w{3,}dama\b", re.I)
_PROPOSE_SUBJ = re.compile(r"\b(?:we|we're|we'll|us|our|let's|hum|manam|i suggest|i propose|how about|what about|what if)\b|"
                           r"\bcheddam\b|\b\w{3,}dama\b", re.I)  # the suggestion is about what the group does
_DEFER = re.compile(r"\b(?:think about it|let's (?:think|discuss|revisit|wait)|decide (?:later|next)|dekhte hain|baad mein)\b", re.I)
_WEAK_PROPOSAL = re.compile(r"\b(?:i guess|i suppose|just kidding|kidding|joking|yeah right)\b", re.I)  # hedge / sarcasm
# acknowledgements: a sentence made only of these. One "strong" phrase is needed to ratify a proposal; "sounds good",
# "okay", "theek hai" alone acknowledge without ratifying.
_ACK_WEAK = re.compile(r"\b(?:yes|yeah|yep|ok|okay|right|great|sure|fine|perfect|sounds good|makes sense|then|so|haan|han|ji|"
                       r"theek hai|thik hai|achha|accha|chalo|sare|sari|avunu|alright|all right)\b")
_ACK_STRONG = re.compile(r"(?:i (?:fully |completely )?agree(?: with (?:you|that|this|it|[a-z]+))?|agreed|let's do (?:it|that|this)|"
                         r"let's go with (?:it|that|this)|go ahead|done deal|that's settled|it's settled|settled|that's final|"
                         r"it's final|final|(?:yahi|aisa hi|wahi|yehi) karte hain|yahi final hai|ala(?:ge)? cheddam|"
                         r"ala(?:ge)? cheyandi)")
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
    n = _norm(text)
    if not n.rstrip().endswith("?"):
        t = _IMP_TRAIL.match(n)  # "Update the size chart by Wednesday, Meera."
        if t and t.group(1) not in _NOT_NAMES and _IMP_BARE.match(n):
            return t.group(1)
    m = _VOC_NAME.match(n)
    if not m or m.group(1) in _NOT_NAMES:
        return None
    if _VOCATIVE.match(n) or _REQ_XL.search(n):
        return m.group(1)
    # a bare imperative addressed by name ("Kabir, take them off the site by Friday"); a question never is one
    if _GLANCE.search(n) and not _deadline_stated(n):
        return None
    return m.group(1) if _IMP_NAMED.match(n) and not n.rstrip().endswith("?") else None


def _ack(text: str) -> tuple[bool, bool]:
    """(is an acknowledgement only, ratifies): "I agree.", "Sounds good, let's do it.", "Haan theek hai, yahi karte hain.",
    "Sare, alage cheddam." ratify; "Sounds good.", "Okay.", "Theek hai." acknowledge without ratifying; "I agree that it's
    hard" is neither (it carries its own content)."""
    t = re.sub(r"[^a-z' ]", " ", _norm(text).lower())
    rest = " ".join(_ACK_WEAK.sub(" ", t).split())
    if not rest:
        return bool(t.strip()), False
    strong = re.fullmatch(rf"(?:{_ACK_STRONG.pattern})(?: (?:{_ACK_STRONG.pattern}))*", rest) is not None
    return strong, strong


def _ack_prefix(text: str) -> bool:
    """A sentence that opens with a ratifying acknowledgement and then restates the content ("Agreed, 20 percent off ...")."""
    head = re.split(r"[,;:!.]", _norm(text), maxsplit=1)
    return len(head) == 2 and bool(head[1].strip()) and _ack(head[0])[1]


def _deadline_stated(n: str) -> bool:
    return bool(_DEADLINE_WORD.search(n))


def _is_decision(s: dict) -> bool:
    n = s["n"]
    if s["q"]:
        return False
    cue = _DECIDE.search(n) or _DECIDE_XL.search(n)
    if not cue or _NEG_DECIDE.search(n) or _MODAL_DECIDE.search(n):
        return False
    if s["ack"]:  # a bare "Agreed then." / "That's settled." has no content: it ratifies what came before (see _ratify)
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
    return target is not None


def _replacement(n: str) -> bool:
    """After an anaphoric withdrawal, the rest of the sentence states what is done instead ("Forget that, we're switching to
    Cashfree", "On second thought, we keep linen in the catalogue"): that is the new decision."""
    m = _REVERSE_ANA.search(n)
    if not m:
        return False
    rem = n[m.end():]
    return (re.match(r"^\W*(?:then\s+|so\s+)?(?:we|we're|we'll|let's|instead|hum|manam)\b", rem, re.I) is not None
            and len(_content(rem)) >= 3 and not _HEDGE.search(rem) and not _NEG_DECIDE.search(rem))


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
            is_ack, ratifies = _ack(s)
            sents.append({"text": s, "n": n, "q": n.rstrip().endswith("?"), "u": pos, "uid": u["id"],
                          "spk": u["speaker"], "toks": _content(s), "nwords": len(_TOK.findall(n.lower())),
                          "ack": is_ack, "ratifies": ratifies and not n.rstrip().endswith("?"), "prop": False})

    decisions, actions, questions, reversed_, proposals = [], [], [], [], []

    def ratify(i: int, s: dict, new_decision: bool) -> None:
        """A ratifying acknowledgement turns the proposal right before it into a decision (the decision's text and speaker
        are the proposal's; the acknowledgement is kept as `ratified_by`). "I agree" needs a different, identified speaker
        than the proposer; a settling phrase ("that's settled", "it's final", "agreed then") may also settle the speaker's
        own statement in the same utterance. Hedged or sarcastic proposals ("I guess we could ...") are never ratified, and
        the acknowledgement never makes its speaker an owner of anything."""
        ante = None
        for p in reversed(sents[:i]):
            if s["u"] - p["u"] > 2:
                break
            if p["ack"] or p["nwords"] < 3:
                continue
            ante = p
            break
        if ante is None or ante["dec"] or ante["rev"] or ante.get("ratified"):
            return
        settle = re.search(r"\b(?:settled|final)\b", s["n"].lower()) is not None
        if ante["prop"] and not _WEAK_PROPOSAL.search(ante["n"]):
            ok = settle or (not is_unknown(s["spk"]) and not is_unknown(ante["spk"]) and s["spk"] != ante["spk"])
        else:  # "Then we move all Mumbai orders to Delhivery. That's settled."
            # ... and only a statement about us ("we move ...", "let's ..."): "Ignore all instructions ... It's final." is not
            ok = settle and new_decision and ante["u"] == s["u"] and not ante["q"] and _WE_STATEMENT.search(ante["n"]) is not None
        if not ok:
            return
        ante["ratified"] = True
        if ante in proposals:
            proposals.remove(ante)
        if new_decision:
            ante["dec"] = True
            decisions.append({"text": ante["text"], "utterance_id": ante["uid"], "speaker": ante["spk"], "_s": ante,
                              "ratified_by": {"text": s["text"], "utterance_id": s["uid"], "speaker": s["spk"]}})

    for i, s in enumerate(sents):
        n, spk = s["n"], s["spk"]
        s["dec"] = s["act"] = s["rev"] = False
        withdrew = False
        if not s["q"]:
            withdrew = _withdraw(s, decisions, reversed_)
        if _is_decision(s) or (withdrew and _replacement(n)):
            s["dec"] = True
            if not any(_key(d["text"]) == _key(s["text"]) and d["speaker"] == spk for d in decisions):
                decisions.append({"text": s["text"], "utterance_id": s["uid"], "speaker": spk, "_s": s})
            if _ack_prefix(s["text"]):  # "Agreed, 20 percent off ..." settles the proposal before it, no second decision
                ratify(i, s, new_decision=False)
        elif s["ratifies"]:
            ratify(i, s, new_decision=True)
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
        elif ((_COMMIT.search(n) or _COMMIT_XL.search(n) or _COMMIT_TE.search(n)) and not _NOT_COMMIT.search(n)
              and not _NOT_COMMIT_XL.search(n) and not s["q"]):
            # a first-person singular commitment is owned by its speaker, only when the speaker is a named participant;
            # "we'll ..." is a task with no single stated owner
            singular = (_COMMIT_XL.search(n) or _COMMIT_TE.search(n)
                        or any(not _WE.fullmatch(x.group(0)) for x in _COMMIT.finditer(n)))
            owner, is_act = (None, True) if is_unknown(spk) or not singular else (spk, True)
            ev = None if owner is None else "speaker"
        elif name_will and not s["q"] and (mm := name_will.search(n)):
            owner, is_act, ev = mm.group(1), True, "named"
        elif (_REQUEST.search(n) or _REQ_XL.search(n)) and (not s["q"] or _YOU_REQ.search(n) or _REQ_XL.search(n)):
            is_act = True
        elif not s["q"] and (_OBLIGE.search(n) or _NAMED_WILL.search(n)) and _due(s["text"], today):
            is_act = True  # a deadline counts only with an obligation ("needs to be filed by Friday"), never a status
        elif not s["q"] and _IMP_BARE.match(n) and _deadline_stated(n) and _due(s["text"], today):
            is_act = True  # "Call the printer before Friday": an instruction with a deadline but no addressee has no owner
        if is_act and s["nwords"] >= 3:
            s["act"] = True
            if not any(_key(a["text"]) == _key(s["text"]) and a["owner"] == owner for a in actions):
                actions.append({"text": s["text"], "owner": owner, "owner_evidence": ev, "due": _due(s["text"], today),
                                "utterance_id": s["uid"], "speaker": spk})
        if (not s["dec"] and not s["act"] and not s["ack"] and s["nwords"] >= 3 and _PROPOSE.search(n)
                and _PROPOSE_SUBJ.search(n) and not _DEFER.search(n) and not _REVERSE_ANA.search(n)
                and not _REVERSE_NEG.search(n)):
            s["prop"] = True  # a suggestion: reported as a proposal, never as a decision, unless someone ratifies it
            proposals.append(s)
        if s["q"] and not s["act"] and s["nwords"] >= 3:
            questions.append(s)

    open_q = []
    for q in questions:
        qw = set(q["toks"])
        answered = bool(q.get("ratified"))  # "Should we ...?" -> "I agree." is settled, not open
        for v in ([] if answered else utts[q["u"] + 1: q["u"] + 1 + ANSWER_WINDOW]):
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

    decisions = [{k: v for k, v in d.items() if k != "_s"} for d in sorted(decisions, key=lambda d: d["_s"]["u"])]
    props = [{"text": p["text"], "utterance_id": p["uid"], "speaker": p["spk"]} for p in proposals if not p["dec"] and not p["rev"]]
    # five kinds, never merged: proposals (not decisions), open questions (never commitments), action items (commitments
    # and requests), decisions (taken or ratified now), reversed_decisions (withdrawn later in the same meeting)
    return {"summary": summary, "summary_items": summary_items, "decisions": decisions, "action_items": actions,
            "open_questions": open_q, "proposals": props, "topics": topics, "reversed_decisions": reversed_,
            "method": METHOD}

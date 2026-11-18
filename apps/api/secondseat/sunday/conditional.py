"""Conditional decisions in WovenWhale meetings (owner-approved policy, round 5). Deterministic rules, no model, no network.

"If the samples look good, we're going with Jaipur." is recorded as a CONDITIONAL decision: the condition is kept verbatim
(`condition`, a substring of the evidence line), with the consequence, any stated alternative ("otherwise we slide to the
23rd", "warna olive", "lekapothe studio lo"), the evidence utterance and the speaker. It is never an accepted decision on its
own, and the tasks that depend on it are `blocked` (never open, never overdue, never a current commitment).

Lifecycle (`status`):
  conditional          the condition has not been confirmed (the default; time passing, silence or a bare "okay" change nothing)
  accepted             a later line states that the condition is met AND someone commits to the consequence ("Samples came in
                       great, so Jaipur it is", or "orders already 2150" followed by "then yes, temp helper for November"):
                       `condition_evidence` is the line stating the condition, `resolved_by` the committing line
  condition_failed     a later line states that the condition is not met ("the samples were bad", "orders are only 1,400 for a
                       2,000 condition"); `condition_evidence` = `resolved_by` = that line
  withdrawn            the proposal is dropped ("forget the Jaipur plan", "scrap that"); `resolved_by` = that line
  needs_clarification  the evidence is ambiguous: the condition is reported met but nobody re-commits, the consequence is
                       restated without the condition being confirmed, or the condition is negated / not checkable by rule
Nothing is inferred: only a line about the CONDITION's own subject counts (a different subject - "the Surat samples passed"
for "if the Guntur samples pass" - or someone else's unrelated good news does not), and a future, hedged, hypothetical or
question form ("the samples should come Thursday", "what if they're late?") is not evidence.

Detection (`parse`): English "if / unless / once / provided / as long as / in case X, (then) Y" and "Y if X" (postposed, only
when Y is the sentence's main clause: "Let's ask for 45, but we'll accept 30 if they insist" is the decision to ask for 45);
Hindi "agar / jab X (toh / tab) Y" in romanised or Devanagari script and "Y tabhi ... agar X"; Telugu conditional verb forms
("-te / -the / -ithe / vasthe / unte / cheste / -kapothe") and "okavela X". Y must commit the group: a first person plural
plan or hortative ("we'll place the order", "we move shirts to Guntur", "karenge / denge / kar dete hain", "cheddam /
istham / pampiddam"). A conditional proposal ("..., we should / could / maybe ...") is a proposal unless another identified
speaker agrees with it; hypotheticals ("what if", "suppose", "imagine"), concessives ("even if", "chahe") and questions are
never conditional decisions; vague conditions ("if needed", "if possible", "if so") leave the sentence to the normal rules.
A first person singular conditional commitment ("If the samples pass, I'll raise the PO") is a blocked action, not a decision.
"""
from __future__ import annotations

import re
from functools import lru_cache

from . import meeting_extract as X

STATUSES = ("conditional", "accepted", "condition_failed", "withdrawn", "needs_clarification")
CONFIRM_WINDOW = 3   # utterances: the committing line follows the line stating the condition this closely
DEPEND_WINDOW = 2    # utterances: an untagged task right after a conditional decision about its consequence depends on it
CROSS_MIN_SHARED = 2  # topic words a later meeting's lines must share with the conditional line (as for supersession)

_PUNCT_END = ",;:"
_DISCOURSE = set("""ok okay so and but fine then right alright also well yes yeah haan han ji achha accha acha chalo theek thik
hai sare sarey avunu ante ayite on that basis now hmm um uh good great sure aur toh to phir to bas actually see look listen""".split())
_EN_OPEN = {"if", "unless", "once", "provided", "providing", "assuming"}
_HI_OPEN = {"agar", "agara", "agr", "yadi", "jab", "jaba"}
_TE_OPEN = {"okavela", "okavelaa", "okkavela"}
_EN_BI = {("in", "case"), ("as", "long"), ("so", "long"), ("only", "if")}
_HI_THEN = {"toh", "to", "tab", "taba", "tabhi", "tho"}
_ALT = re.compile(r"^(?:otherwise|else|warna|varna|varana|lekapothe|lekapote|lekapoyina|lekunte|kakapothe|kaakapothe)$")
_ALT_BI = {("or", "else"), ("nahi", "toh"), ("nahin", "toh"), ("nahi", "to"), ("nahin", "to"), ("if", "not"), ("ledante", "")}
_TE_COND = re.compile(r"^(?:\w{2,}(?:sthe|ste|kunte|pothe|pote)|\w*(?:vasthe|vaste|vachhe\w*|unte|umte|untey)|ayithe|ayite|aithe|"
                      r"aite|ithe|ite)$")
_TE_COND_NOT = {"paste", "waste", "taste", "haste", "caste", "chaste", "baste", "compote", "ite", "vachhe", "vache"}
_TE_DEMONSTRATIVE = {"ala", "alaa", "ala", "adi", "ade", "idi", "ide", "appudu", "aa", "ee", "aite", "ayite", "ayithe", "aithe",
                     "ithe", "sare", "ok", "okay", "kani", "mari", "inka"}
_VAGUE = re.compile(r"^(?:if|agar)\s+(?:so|yes|not|needed|need be|necessary|required|possible|any|anything|you ask me|i may|"
                    r"i'm honest|i recall|i remember|memory serves|i'm not mistaken|i am not mistaken|people are comfortable|"
                    r"you like|you want|that's okay|that is okay|ok|okay|zaroorat|zarurat|zaroori|chahiye|hua toh|ho sake)\b", re.I)
_HYPO = re.compile(r"\b(?:what if|suppose|supposing|imagine|hypothetically|let's say|just thinking|just a thought|devil's advocate|"
                   r"kya hoga agar|agar maan lo|maan lo|socho agar|anukondi|anukundam|even if|even though|chahe|jo bhi ho|"
                   r"in theory|would have|would've|had we|if only)\b", re.I)
_HEDGE_C = re.compile(r"\b(?:maybe|perhaps|might|possibly|probably|should|could|would|i think|i feel|we can|can we|shayad|"
                      r"sakte|sakti|sakta|cheyochu|cheyyochu|avvochu|ivvochu|pettochu|bahusa|not sure|i guess|i suppose|i'd say|i would say|"
                      r"i'd suggest|i suggest|i propose|my suggestion|suggestion|mera suggestion|na suggestion|i'd recommend|"
                      r"i recommend|my recommendation)\b", re.I)
_DEFER_C = re.compile(r"\b(?:we(?:'ll| will)?\s+(?:see|think|discuss|decide|talk|revisit|look|check|wait|figure)|"
                      r"(?:dekhenge|sochenge|soch lenge|dekh lenge|decide karenge|baat karenge|discuss karenge|charcha karenge|"
                      r"alochiddam|aalochiddam|chuddam|chuddham|matladudam|matladukundam|decide cheddam))\b", re.I)
_THIRD = re.compile(r"^\W*(?:they|they'll|they'd|he|she|he'll|she'll|it|it'll|vallu|vaallu|atanu|aame|woh|wo|ve|unhone|usne|"
                    r"the (?:supplier|vendor|mill|landlord|courier|agency|customer|customers)|supplier|vendor)\b", re.I)
_NOT_PLAN_VERB = (r"need|see|think|discuss|decide|talk|revisit|look|check|wait|have to|hope|might|could|should|would|can|may|"
                  r"don't|do not|won't|are|were|was|had|get|got|know|want|feel|lose|fall|miss|end up|run out|be")
# a first person plural future or hortative ("we'll place the order", "let's go with Jaipur") ...
_GROUP_EN = re.compile(r"\b(?:we(?:'ll| will| shall|'re going to| are going to)|let's|let us)\s+(?:also\s+|just\s+|only\s+|then\s+|"
                       r"definitely\s+|still\s+|now\s+)?(?!(?:" + _NOT_PLAN_VERB + r")\b)[a-z][a-z-]+|"
                       # ... or a first person plural present with a verb of business choice ("we move shirts to Guntur", "we take a
                       # temp helper", "we launch on the twentieth"); "we fall out of the price band" states a consequence
                       r"\bwe\s+(?:also\s+|just\s+|only\s+|then\s+|still\s+|now\s+)?(?:" + X._DV +
                       r"|take|place|go|book|buy|sign|renew|reorder|choose|pick|slide|push|accept|launch)\b", re.I)
# work verbs: "we'll update the store locator page once ..." is the group's (ownerless) task, not a decision
_WORK_VERB = re.compile(r"\b(?:we(?:'ll| will)|let's|let us)\s+(?:also\s+|just\s+|then\s+)?(?:update|send|share|email|mail|ping|call|"
                        r"prepare|draft|upload|finish|review|write|inform|tell|follow up|circulate|post|publish|check|test|"
                        r"brief|remind|notify|confirm|let \w+ know)\b", re.I)
_GROUP_XL = re.compile(r"\b(?!(?:dekhenge|sochenge|sakenge|jaayenge|jayenge|aayenge|honge|milenge|rahenge|ho jayenge)\b)\w+(?:enge|engi)\b|"
                       r"\b(?!(?:sakte|rehte|hote|dekhte|sochte|lagte|chalte|karte)\b)\w{2,}te hain\b|\bkar (?:dete|lete) hain\b|"
                       + X._HORTATIVE_TE + r"|\b(?!(?:avtham|avutham|avutam|avtam|untam|untham|potham|pothamu|vastham|vastam|chustam|chustham|"
                       r"telustam|anukuntam|anukuntunnam)\b)\w{2,}(?:stam|stamu|stham|thamu|tham|stunnam|isdam|iddam|eddam)\b", re.I)
_IT_IS_C = re.compile(r"\b(?:it is|go ahead|going ahead|we(?:'re| are) going with|final|done|locked|lock it|confirmed|pakka)\b", re.I)
_PERSONAL = re.compile(r"\b(?:i'll|i will|i'm going to|i am going to|let me)\b|\bmain\b.*\b\w+(?:unga|ungi|oonga|oongi)\b|"
                       r"\b\w+(?:stanu|sthanu|tanu|thanu)\b|\b(?:chesta|chestha|pampista|chepta|cheptha|isthanu|istanu)\b", re.I)
_CHECK_VERB = re.compile(r"\b(?:check|ask|confirm|find out|call|verify|test|puchh|pooch|adug|kanukko|chusi|count|follow up|"
                         r"request|requesting|get (?:the )?samples?)\b", re.I)
_DEPEND_CUE = re.compile(r"\b(?:then|in that case|if so|if yes|once (?:that|it|this|they|we)|after that|uske baad|tab|phir|toh phir|"
                         r"appudu|aa tarvata|aa taruvatha|ala ayithe|alaa aithe)\b", re.I)
# evidence that the condition held or failed
_FUTURE = re.compile(r"\b(?:will|'ll|shall|going to|should|would|could|might|may|hope|hoping|expect|expected|hopefully|by the|"
                     r"supposed to|plan to|aayega|aayenge|aayegi|jayega|jayegi|ho jayega|bhejega|bhejenge|denge|karenge|"
                     r"vastundi|vastayi|vastaru|avutundi|chestaru|pamputaru|istaru)\b|"
                     # Hindi future (romanised or transliterated: "dunga", "karuungaa", "bhejenge", "aayegi") and Telugu first
                     # person future / intention ("chesta", "adugutha", "cheptha", "pampistanu", "chestanu")
                     r"\b\w+(?:unga|ungi|uunga|uungaa|uungi|uungii|oonga|oongi|umga|uumgaa|enge|emge|egaa|ega|egi|ogi|oge)\b|"
                     r"\b\w+(?:stanu|sthanu|tanu|thanu|ista|istha|esta|estha|epta|eptha|utha|unta)\b", re.I)
_NEG = re.compile(r"\b(?:not|no|never|nahi|nahin|nai|na|ledu|kaadu|kadu|ledhu|without|bina)\b|n't\b|"
                  r"\b\w+(?:kapothe|kapote|aledu|aaledu|avvaledu|yaledu)\b", re.I)
_FAIL = re.compile(r"\b(?:bad|poor|terrible|awful|failed|fails|fail|failing|rejected|reject|refused|declined|denied|delayed|"
                   r"fell through|fell short|short of|no good|not good|not okay|not ok|kharab|bekar|bekaar|ghatiya|"
                   r"mana kar|reject kar|fail ho|raledu|raaledu|baaledu|bagaledu|baagaledu|baga ledu|ravatledu|"
                   r"cancel(?:led|ed)?|messed up|didn't|did not|won't|can't|cannot|couldn't|wasn't|weren't|isn't|aren't|"
                   r"nahi aaya|nahi aaye|nahi aayi|nahi maana|nahi maane|nahi mila|nahi hua|nahi hui)\b", re.I)
_MET = re.compile(r"\b(?:good|great|fine|excellent|perfect|passed|pass|passes|cleared|clear|approved|agreed|accepted|confirmed|"
                  r"met|achieved|crossed|cross|exceeded|worked|works|success|successful|came through|came in|came back|"
                  r"arrived|received|got it|signed|okay|ok|achha|accha|badhiya|sahi|theek|thik|maan gaye|maan gaya|maan gayi|"
                  r"haan bol|ho gaya|ho gayi|aa gaya|aa gaye|aa gayi|mil gaya|mil gayi|bagundi|baagundi|bagunnayi|vachindi|"
                  r"vacchindi|vachayi|vachesindi|ayindi|ayyindi|oppukunnaru|ok annaru|already)\b", re.I)
_UP = re.compile(r"\b(?:cross(?:es|ed)?|above|over|more than|exceed(?:s|ed)?|at least|beyond|se zyada|se jyada|se upar|"
                 r"kanna ekkuva|kante ekkuva|paina|minimum)\b", re.I)
_DOWN = re.compile(r"\b(?:below|under|less than|fewer than|se kam|kanna takkuva|kante takkuva|at most|maximum|within)\b", re.I)
_EVAL_WORDS = set("""good great fine look looks pass passed passes come came back clear cleared okay test tested approve approved
agree agreed accept accepted confirm confirmed cross crossed work worked arrive arrived receive received sign signed bad poor
fail failed reject rejected come comes coming theek achha badhiya bagundi ayindi vachindi vasthe unte cheste ithe ayithe aithe
nikla nikle nikli nikalaa nikla thiika thik sahi time""".split())


# a line that opens with "then / in that case" (or Hindi "toh / tab", Telugu "appudu / ayithe") refers back to the condition
_ANAPHORIC_THEN = re.compile(r"^\W*(?:(?:ok|okay|haan|han|achha|sare|yes|right|so)\W+)?(?:then|in that case|toh|to phir|toh phir|tab|"
                             r"appudu|ayithe|aithe|ala ayithe|alaa aithe)\b", re.I)
_REGARDLESS = re.compile(r"\b(?:regardless|anyway|anyhow|either way|no matter|irrespective|whatever happens|in any case|chahe jo|"
                         r"kuch bhi ho|emaina|edemaina)\b", re.I)


_PUNCT_STRIP = re.compile(r"^[\"'(\[“‘]+|[.,;:!?\"')\]”’…।]+$")


@lru_cache(maxsize=16384)
def _keyw(w: str) -> str:
    # strip punctuation only (Devanagari / Telugu vowel signs are not \w and must stay); Indic script in plain Latin letters
    w = _PUNCT_STRIP.sub("", w)
    if w.isascii():
        return w.lower()
    from .lang import translit  # imported only for Devanagari / Telugu text (its lexicons take a while to build)
    # long vowels as romanised text writes them: "చేద్దాం" -> "cheddaam" -> "cheddam", "ఇస్తాం" -> "istam"
    return re.sub(r"([aiu])\1", r"\1", translit(w).lower())


@lru_cache(maxsize=4096)
def _translit_text(text: str) -> str:
    """The sentence with Devanagari / Telugu words in plain Latin letters (Latin words unchanged, lower-cased)."""
    return " ".join(_keyw(w) or w.lower() for w in text.split())


def topic(text: str) -> frozenset:
    return X._topic(_translit_text(text))


_NOT_NAME = _DISCOURSE | _EN_OPEN | _HI_OPEN | _TE_OPEN | X._GENERIC | {"abhi", "unka", "unki", "unke", "humara", "hamara"}


def _is_name(w: str) -> bool:
    lw = w.lower()
    return lw not in X._STOP and lw not in _NOT_NAME and lw not in X._MONTHS and lw not in X._WD


def _names(text: str) -> set:
    """Capitalised words after the first word that are not common words (a rough proper-noun test)."""
    ws = re.findall(r"\b[A-Za-z][a-z]+\b", text)
    return {w.lower() for w in ws[1:] if w[0].isupper() and len(w) >= 3 and _is_name(w)}


def _other_subject(cond: str, text: str) -> bool:
    """The line names a different proper noun in the place of the condition's ("Surat samples passed" for "if the Guntur
    samples pass", "the samples from Surat came in great")."""
    cn = _names(cond)
    if not cn:
        return False
    ct = set(X._content(_translit_text(cond)))
    for a, b in re.findall(r"\b([A-Z][a-z]{2,})(?:'s)?\s+(?=([A-Za-z][\w-]*))", text):
        if a.lower() not in cn and _is_name(a) and X._stem(b.lower()) in ct:
            return True
    for a, b in re.findall(r"\b([A-Za-z][\w-]*)\s+(?=(?:from|of|by|at|se|ka|ki|ke|nunchi)\s+([A-Z][a-z]{2,}))", text):
        if b.lower() not in cn and _is_name(b) and X._stem(a.lower()) in ct:
            return True
    return False


def _join(words, a, b) -> str:
    return " ".join(w for w, _ in words[a:b]).strip(" ,;:.!?—-")


def commit_kind(consequence: str) -> str | None:
    """'group' (the group commits: a decision), 'personal' (one person commits: a task), 'proposal' (suggested), or None."""
    n = _translit_text(X._norm(consequence))
    if not n.strip() or _DEFER_C.search(n) or X._DEFER.search(n) or X._MEETING_META.search(n):
        return None
    if _WORK_VERB.search(n):
        return "personal"  # a conditional task of the group (blocked), not a decision
    group = _GROUP_EN.search(n) or _GROUP_XL.search(n) or X._DECIDE.search(n) or (X._it_is(n) and len(n.split()) <= 8)
    personal = _PERSONAL.search(n)
    if _THIRD.match(n) and not re.search(r"\b(?:we|we'll|let's|hum|manam|memu)\b", n):
        return None  # "..., they'll ship by Friday": someone else's action
    if _HEDGE_C.search(n):
        return "proposal" if (group or personal or re.search(r"\b(?:we|let's|hum)\b", n)) else None
    if group:
        return "group"
    if personal:
        return "personal"
    return None


@lru_cache(maxsize=4096)
def parse(text: str) -> dict | None:
    """Split one sentence into {condition, consequence, alternative, kind, order} or None when it states no condition with a
    commitment (see the module docstring). `condition` is verbatim from the sentence."""
    t = " ".join(X._norm(text).split())
    if not t or t.rstrip().endswith("?") or _HYPO.search(_translit_text(t)) or X._DEFER.search(t):
        return None
    words = [(w, _keyw(w)) for w in t.split()]
    keys = [k for _, k in words]
    ends = [w[-1] in _PUNCT_END if w else False for w, _ in words]
    nw = len(words)
    # the condition marker: an English / Hindi / Telugu opener, else a Telugu conditional verb
    mi, lang = None, None
    for i, k in enumerate(keys):
        nxt = keys[i + 1] if i + 1 < nw else ""
        if (k, nxt) in _EN_BI:
            mi, lang = i, "en"
            break
        if k in _EN_OPEN and not (k == "once" and nxt in ("again", "more", "a", "in", "upon", "every")):
            mi, lang = i, "en"
            break
        if k in _HI_OPEN and not (k in ("jab", "jaba") and nxt == "tak"):
            mi, lang = i, "hi"
            break
        if k in _TE_OPEN:
            mi, lang = i, "te-open"
            break
    ti = None
    if mi is None or lang == "te-open":
        for i, k in enumerate(keys):
            if (mi is None or i > mi) and _TE_COND.match(k) and k not in _TE_COND_NOT and not _ALT.match(k):
                ti = i
                break
        if ti is None:
            return None
    if mi is not None and _VAGUE.match(" ".join(keys[mi:mi + 4])):
        return None

    def alt_split(a, b):
        """Cut the consequence words [a, b) at an 'otherwise' marker: (consequence end, alternative text or None)."""
        for j in range(a, b):
            if _ALT.match(keys[j]) or (j + 1 < b and (keys[j], keys[j + 1]) in _ALT_BI):
                return j, _join(words, j, b) or None
            if words[j][0].endswith(";") and j + 1 < b:
                rest = _join(words, j + 1, b)
                return j + 1, rest or None
        return b, None

    if ti is not None:  # Telugu: [clause start .. conditional verb] [consequence]
        start = 0
        if mi is not None:
            start = mi
        else:
            # the clause holding the verb, after leading acknowledgements ("Sare, December twentieth ki ... unte, ...")
            for j in range(ti - 1, -1, -1):
                if ends[j]:
                    start = j + 1
                    break
            while start < ti and keys[start] in _DISCOURSE | _TE_DEMONSTRATIVE:
                start += 1
        cond_words = [k for k in keys[start:ti] if k not in _TE_DEMONSTRATIVE]
        if not cond_words or not X._content(" ".join(cond_words) + " " + keys[ti]):
            return None  # "Ayithe fifty each cheddam", "Alaa aithe ...": a sequence marker ("then"), not a condition
        head = _join(words, 0, start)
        if head and commit_kind(head) in ("group", "personal"):
            return None  # the main clause came first; a trailing Telugu condition is rare and left to the normal rules
        b, alt = alt_split(ti + 1, nw)
        cons = _join(words, ti + 1, b)
        cond = _join(words, start, ti + 1)
        kind = commit_kind(cons)
        return {"condition": cond, "consequence": cons, "alternative": alt, "kind": kind, "order": "pre"} if kind else None

    # English / Hindi opener at mi. Pre-posed when nothing but discourse words come before it in its sentence.
    before = [k for k in keys[:mi] if k]
    pre = all(k in _DISCOURSE for k in before) or not commit_kind(_join(words, 0, mi))
    if pre:
        # the condition runs to the clause boundary (comma / semicolon), Hindi "toh / tab", or the subject of the consequence
        b = None
        for j in range(mi + 1, nw):
            if lang == "hi" and keys[j] in _HI_THEN and j > mi + 1:
                b = j
                cstart = j + 1
                break
            if lang == "en" and j > mi + 1 and keys[j] in ("then", "we", "we'll", "let's", "weve", "we're") and not ends[j - 1]:
                b = j
                cstart = j + (1 if keys[j] == "then" else 0)
                break
            if ends[j]:
                b = j + 1
                cstart = j + 1
                if cstart < nw and keys[cstart] in ("then", "toh", "to", "tab"):
                    cstart += 1
                break
        if b is None or cstart >= nw:
            return None
        cond = _join(words, mi, b)
        bb, alt = alt_split(cstart, nw)
        cons = _join(words, cstart, bb)
        if len(X._content(_translit_text(cond))) < 1:
            return None
        kind = commit_kind(cons)
        return {"condition": cond, "consequence": cons, "alternative": alt, "kind": kind, "order": "pre"} if kind else None
    # postposed ("We'll go with Jaipur if the samples look good", "Teal tabhi lenge agar ..."): the consequence must be the
    # sentence's first clause
    if any(ends[j] and any(k not in _DISCOURSE for k in keys[:j + 1]) for j in range(mi)):
        return None
    end = nw
    for j in range(mi + 1, nw):
        if ends[j] or _ALT.match(keys[j]):
            end = j + 1 if ends[j] else j
            break
    cond = _join(words, mi, end)
    cons = _join(words, 0, mi)
    alt = _join(words, end, nw) or None
    kind = commit_kind(cons)
    if len(X._content(_translit_text(cond))) < 1:
        return None
    return {"condition": cond, "consequence": cons, "alternative": alt, "kind": kind, "order": "post"} if kind else None


def detect(s: dict) -> dict | None:
    """The conditional structure of one analysed sentence (the meeting_extract sentence dict), or None. Questions, reported
    speech and injected text are never conditional decisions."""
    if s["q"] or re.search(X._REPORTED, s["n"], re.I) or X._INJECTED.search(s["n"]):
        return None
    return parse(s["text"])


# ───────────── resolution: did a later line confirm, fail or withdraw the condition? ─────────────

def _cond_value(cond: str):
    vals = sorted(X._slot_values(X._values(X._norm(cond))), key=lambda v: -len(v))
    nums = []
    for v in vals:
        try:
            nums.append(float(v))
        except ValueError:
            pass
    return nums[0] if nums else None


def _about(rec: dict, s: dict) -> bool:
    """The line talks about the condition's own subject: a shared topic word that is not an evaluative / predicate word, and
    no different proper noun in place of the condition's (Surat samples are not the Guntur samples)."""
    ct = rec["_ctopic"] - _EVAL_WORDS
    st = topic(s["text"])
    if not (ct & st):
        return False
    return not _other_subject(rec["condition"], s["text"])


def polarity(rec: dict, s: dict) -> str | None:
    """'met' | 'failed' | 'unclear' when the line states something about the condition, else None (not evidence)."""
    # R6 (speed, same result): the cheap subject test first; a line about something else is never evidence
    if s["q"] or not _about(rec, s):
        return None
    n = _translit_text(s["n"])
    if _HYPO.search(n) or X._HEDGE.search(n) or X._TENTATIVE.search(n) or X._HOPE_JOKE.search(n):
        return None
    if parse(s["text"]) is not None or re.search(r"\b(?:if|agar|unless|jab)\b", n):
        return None  # another conditional (a restatement or a different condition) states no outcome
    if _FUTURE.search(n) and not re.search(r"\b(?:already|abhi|just|ippude)\b", n):
        return None  # "the samples should come Thursday", "I'll get samples by the 25th": not an outcome yet
    if rec["_negated"]:
        return "unclear"  # "if the landlord doesn't agree": polarity is not decided by a word list
    cv = _cond_value(rec["condition"])
    up, down = _UP.search(_translit_text(rec["condition"])), _DOWN.search(_translit_text(rec["condition"]))
    if cv is not None and (up or down):
        # a number of the same kind: a percentage for a percentage condition, never a date ("30 Nov", "the 25th")
        pct = bool(re.search(r"\d\s*(?:%|percent|pc)", _translit_text(rec["condition"])))
        mon = X._MON + r"|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec"
        dates = {m.group(1) for m in re.finditer(r"\b(\d{1,2})(?:st|nd|rd|th)?\s*(?:of\s+)?(?:" + mon + r")\b", n, re.I)}
        dates |= {m.group(1) for m in re.finditer(r"\b(?:" + mon + r")\s+(\d{1,2})\b", n, re.I)}
        dates |= {m.group(1) for m in re.finditer(r"\b(\d{1,2})(?:st|nd|rd|th)\b", n, re.I)}
        nums = {v for v in X._slot_values(s["vals"]) if v not in dates
                and (not pct or re.search(re.escape(v) + r"\s*(?:%|percent|pc)", n))}
        for v in sorted(nums):
            try:
                x = float(v)
            except ValueError:
                continue
            if x == cv and not re.search(r"\b(?:cross|crossed|above|over|exceed|exceeded|below|under)\b", n):
                continue
            if x != cv or re.search(r"\b(?:cross|crossed|above|over|exceed|exceeded|below|under)\b", n):
                ok = (x > cv) if up else (x < cv)
                if x == cv:
                    ok = not _NEG.search(n)
                return "failed" if not ok or _NEG.search(n) else "met"
    if _FAIL.search(n) or _NEG.search(n):
        return "failed"
    # the condition's own predicate restated ("orders crossed 2000", "permission vachindi") or an evaluative yes
    pred = set(X._content(_translit_text(rec["condition"]))) & _EVAL_WORDS
    if cv is not None and (up or down):
        # a threshold ("if orders cross 2000") is met by a number past it or its own predicate ("orders crossed"), never by a
        # vague "orders look good" / "orders are okay" (QA round 5: that inferred the threshold)
        said = set(X._content(n))
        return "met" if any(w == p or (w.startswith(p) and len(w) - len(p) <= 3) for p in pred for w in said) else "unclear"
    if _MET.search(n) or (pred & set(X._content(n))):
        return "met"
    if len((rec["_ctopic"] - _EVAL_WORDS) & topic(s["text"])) >= 2:
        return "unclear"
    return None


def commits(rec: dict, s: dict, anaphoric_ok: bool) -> bool:
    """The line commits to the conditional's consequence: a commitment form that names the consequence (a topic word of the
    consequence that is not one of the condition), or, right after the condition was stated, an anaphoric go-ahead."""
    n = _translit_text(s["n"])
    # R6 (speed, same result): without a consequence word, only an anaphoric go-ahead can commit; test that first
    if not (rec["_xtopic"] & topic(s["text"])) and not (
            anaphoric_ok and re.search(r"\b(?:then|so|toh|it|that|this|go ahead|ade|adi|wahi|yahi|appudu)\b", n)):
        return False
    if s["q"] or _HYPO.search(n) or X._HEDGE.search(n) or X._TENTATIVE.search(n) or _DEFER_C.search(n):
        return False
    if parse(s["text"]) is not None:
        return False
    form = commit_kind(n) in ("group",) or _IT_IS_C.search(n) or (s.get("cand") or {}).get("status") == "accepted" or X._ANA_RATIFY.search(n) \
        or re.search(r"\b(?:then yes|so yes|toh haan|haan toh|go ahead|aage badho|cheseddam|cheddam|kar do|kar dete hain)\b", n)
    if not form:
        return False
    shared = rec["_xtopic"] & topic(s["text"])
    if shared:
        return True
    return anaphoric_ok and bool(re.search(r"\b(?:then|so|toh|it|that|this|go ahead|ade|adi|wahi|yahi|appudu)\b", n))


def _negated_condition(cond: str) -> bool:
    n = _translit_text(cond)
    return bool(re.search(r"\bunless\b", n, re.I) or _NEG.search(n))


def new_record(text: str, uid, spk, info: dict, u: int | None = None) -> dict:
    cond = info["condition"]
    ct = topic(cond)
    return {"text": text, "utterance_id": uid, "speaker": spk, "status": "conditional", "condition": cond,
            "consequence": info["consequence"], "alternative": info.get("alternative"), "evidence": [uid],
            "ratified_by": None, "resolved_by": None, "condition_evidence": None, "resolution": None, "clarification": None,
            "_ctopic": ct, "_xtopic": topic(info["consequence"]) - ct, "_ktopic": topic(info["consequence"]),
            "_negated": _negated_condition(cond), "_u": u}


def _cross_subject(rec: dict, s: dict) -> bool:
    """Cross-meeting: the line about the condition names the condition's own subject (CROSS_MIN_SHARED of its non-evaluative
    topic words, or all of them when it has fewer): "the axolotl stickers came in great" is not "if the axolotl samples look
    good" in a meeting days later, even though both talk about axolotls."""
    subj = rec["_ctopic"] - _EVAL_WORDS
    return not subj or len(subj & topic(s["text"])) >= min(CROSS_MIN_SHARED, len(subj))


def _cross_consequence(rec: dict, text_: str) -> bool:
    """Cross-meeting: the go-ahead names the consequence itself (CROSS_MIN_SHARED of its own topic words, or all of them):
    "we're going with the quokka stall" does not commit to "we're going with the quokka printer"."""
    x = rec["_xtopic"]
    return not x or len(x & topic(text_)) >= min(CROSS_MIN_SHARED, len(x))


def resolve(rec: dict, later: list[dict], cross: bool = False) -> dict:
    """Scan the later sentences (same meeting after the conditional, or a later meeting) and return the outcome:
    {status, condition_evidence (sentence), resolved_by (sentence), clarification}. `cross` applies the cross-meeting evidence
    rule: the lines used must share at least CROSS_MIN_SHARED topic words with the conditional line."""
    met = None
    pending_unclear = None
    restated = None
    all_topic = rec["_ctopic"] | rec["_xtopic"]
    for k, s in enumerate(later):
        if s.get("injected") or s.get("act_kind") == "injected":
            continue
        p = polarity(rec, s)
        if cross and p is not None and not _cross_subject(rec, s):
            p = None  # a later meeting's line about something else that shares a word with the condition
        if p == "failed":
            if cross and len(all_topic & topic(s["text"])) < 1:
                continue
            return {"status": "condition_failed", "condition_evidence": s, "resolved_by": s, "clarification": None}
        if p == "met":
            # the same line may also commit ("Samples came in great, so Jaipur it is")
            tail = re.split(r"\b(?:so|toh|then|ante|kabatti)\b", s["n"], maxsplit=1)
            same = len(tail) == 2 and commits(rec, {**s, "n": "so " + tail[1], "text": tail[1], "cand": None}, anaphoric_ok=True)
            if same and (not cross or (len(all_topic & topic(s["text"])) >= CROSS_MIN_SHARED and _cross_consequence(rec, tail[1]))):
                return {"status": "accepted", "condition_evidence": met or s, "resolved_by": s, "clarification": None}
            if met is None:
                met = s
                continue
        if p == "unclear" and pending_unclear is None:
            pending_unclear = s
        if met is not None and s["u"] - met["u"] <= CONFIRM_WINDOW and commits(rec, s, anaphoric_ok=s["u"] - met["u"] <= 1):
            if not cross or (len(all_topic & (topic(s["text"]) | topic(met["text"]))) >= CROSS_MIN_SHARED
                             and _cross_consequence(rec, s["text"])):
                return {"status": "accepted", "condition_evidence": met, "resolved_by": s, "clarification": None}
        if restated is None and met is None and commits(rec, s, anaphoric_ok=False) \
                and len(rec["_xtopic"] & topic(s["text"])) >= min(2, len(rec["_xtopic"]) or 2):
            restated = s
    if met is not None:
        return {"status": "needs_clarification", "condition_evidence": met, "resolved_by": met,
                "clarification": "The condition was reported as met, but nobody confirmed going ahead."}
    if pending_unclear is not None:
        return {"status": "needs_clarification", "condition_evidence": pending_unclear, "resolved_by": pending_unclear,
                "clarification": "A later line talks about the condition, but whether it was met is unclear."}
    if restated is not None:
        return {"status": "needs_clarification", "condition_evidence": None, "resolved_by": restated,
                "clarification": "The consequence was restated without the condition being confirmed."}
    return {"status": "conditional", "condition_evidence": None, "resolved_by": None, "clarification": None}


# ───────────── meeting-level pass (called by meeting_extract.analyse_meeting after the decision tracker) ─────────────

def _ref(s):
    return None if s is None else {"text": s["text"], "utterance_id": s["uid"], "speaker": s["spk"]}


def finish(tracker, sents: list[dict], actions: list[dict]) -> list[dict]:
    """Conditional records for one meeting: the tracker's conditional candidates, conditional proposals another speaker
    agreed to, their in-meeting lifecycle, and the actions that depend on them (blocked / open / cancelled)."""
    recs = []
    for c in tracker.cands:
        p = c["primary"]
        info = p.get("cond")
        if c["kind"] == "conditional" and info:
            pass
        elif info and info.get("kind") == "proposal" and c["status"] == "accepted":
            # a conditional proposal another identified speaker agreed to: a conditional decision, never an accepted one
            c["status"], c["kind"], c["was_accepted"] = "conditional", "conditional", False
        else:
            continue
        rec = new_record(p["text"], p["uid"], p["spk"], info, p["u"])
        rec["_cand"] = c
        rec["evidence"] = X._evidence(c)
        if c["ratified_by"] is not None and c["ratified_by"]["uid"] != p["uid"]:
            rec["ratified_by"] = _ref(c["ratified_by"])
        if c["status"] == "withdrawn" or (c["status"] not in ("conditional",) and c["ended_by"] is not None):
            rec["status"], rec["resolution"], rec["resolved_by"] = "withdrawn", "withdrawn", _ref(c["ended_by"])
        else:
            later = [s for s in sents if s["i"] > max(x["i"] for x in c["sents"]) and s["act_kind"] not in ("injected",)]
            out = resolve(rec, later)
            rec["status"] = out["status"]
            rec["condition_evidence"] = _ref(out["condition_evidence"])
            rec["resolved_by"] = _ref(out["resolved_by"])
            rec["clarification"] = out["clarification"]
            rec["resolution"] = {"accepted": "confirmed", "condition_failed": "failed",
                                 "needs_clarification": "ambiguous"}.get(out["status"])
            if out["status"] == "accepted":
                by = out["resolved_by"]
                bc = by.get("cand")
                if bc is not None and bc is not c and bc["status"] == "accepted":
                    bc["confirms"] = rec  # the committing line is already a decision: it now carries the condition met
                else:
                    # the conditional itself becomes the current decision, with the lines that confirmed it as evidence
                    for x in (out["condition_evidence"], by):
                        if x is not None and x not in c["sents"]:
                            c["sents"].append(x)
                    c["status"], c["kind"], c["was_accepted"] = "accepted", "decision", True
                    c["ratified_by"] = by
                    c["confirms"] = rec
                rec["evidence"] = sorted(set(rec["evidence"]) | {x["uid"] for x in (out["condition_evidence"], by) if x})
            elif c["status"] == "conditional":
                c["status"] = rec["status"] if rec["status"] != "needs_clarification" else "conditional"
            if out["status"] == "needs_clarification":
                # "Then we're going with Jaipur" after a question, a forecast, a hedge or an unclear report about the condition:
                # the consequence restated "then" (in that case) is still the conditional, not an accepted decision of its own
                # (QA round 5: it was listed as a current decision next to the conditional that needs clarification)
                for s in later:
                    bc = s.get("cand")
                    if bc is None or bc is c or bc["status"] != "accepted" or bc["primary"] is not s:
                        continue
                    n = _translit_text(s["n"])
                    if _ANAPHORIC_THEN.match(n) and not _REGARDLESS.search(n) and commits(rec, s, anaphoric_ok=False) \
                            and len(rec["_xtopic"] & topic(s["text"])) >= min(2, len(rec["_xtopic"]) or 2):
                        bc["status"], bc["kind"], bc["was_accepted"] = "conditional", "conditional", False
                        rec["evidence"] = sorted(set(rec["evidence"]) | {s["uid"]})
        recs.append(rec)
    # dependent actions
    for a in actions:
        s = a["_s"]
        own = s.get("cond")
        if own and own.get("kind") in ("personal", "group", "proposal") and a.get("status", "open") == "open":
            # the task is stated inside the condition's consequence ("If the samples pass, I'll raise the PO")
            rec = next((r for r in recs if r["utterance_id"] == s["uid"] and r["text"] == s["text"]), None)
            a["status"], s["blocked"] = "blocked", True
            a["depends_on"] = {"text": s["text"], "utterance_id": s["uid"], "speaker": s["spk"], "condition": own["condition"]}
            if rec is not None:
                _apply_dep(a, rec)
            continue
        if a.get("status", "open") != "open":
            continue
        for rec in reversed(recs):
            if rec["_u"] is None or not (0 < s["u"] - rec["_u"] <= 4) or s["i"] <= rec["_cand"]["primary"]["i"]:
                continue
            st = topic(s["text"])
            # about the consequence ("send the PO to Jaipur"), not about what only the condition names ("get the samples
            # checked" for "if the Jaipur samples look good, we go with Jaipur": a prerequisite, still open)
            xs, cs = rec["_ktopic"] & st, (rec["_ctopic"] - rec["_ktopic"] - _EVAL_WORDS) & st
            if not xs or cs or _CHECK_VERB.search(s["n"]):
                continue  # about checking the condition (a prerequisite), or about something else
            if _DEPEND_CUE.search(s["n"]) or s["u"] - rec["_u"] <= DEPEND_WINDOW:
                a["status"], s["blocked"] = "blocked", True
                a["depends_on"] = {"text": rec["text"], "utterance_id": rec["utterance_id"], "speaker": rec["speaker"],
                                   "condition": rec["condition"]}
                _apply_dep(a, rec)
                break
    return recs


def _apply_dep(a: dict, rec: dict) -> None:
    """A blocked action follows the conditional: open once confirmed, cancelled when the condition fails or it is withdrawn."""
    if rec["status"] == "accepted":
        a["status"] = "open"
    elif rec["status"] in ("condition_failed", "withdrawn"):
        a["status"], a["cancelled_by"] = "cancelled", rec["resolved_by"]


def public(rec: dict) -> dict:
    """The output shape (no private keys)."""
    return {k: v for k, v in rec.items() if not k.startswith("_")}


# ───────────── cross-meeting: sentences of a later meeting, for resolve(..., cross=True) ─────────────

def sentences(utterances: list[dict]) -> list[dict]:
    """Minimal sentence dicts for resolve(): one per sentence of the given utterances, in order."""
    out = []
    for pos, u in enumerate(utterances):
        for s in X._sentences(u.get("text") or ""):
            n = X._norm(s)
            out.append({"i": len(out), "text": s, "n": n, "q": n.rstrip().endswith("?"), "u": pos, "uid": u["id"],
                        "spk": u.get("speaker") or X.UNKNOWN, "vals": X._values(n), "dec": False,
                        "injected": bool(X._INJECTED.search(n))})
    return out


def resolve_stored(row: dict, sents: list[dict]) -> dict | None:
    """An earlier meeting's stored conditional (text, condition_text) against a later meeting's sentences: the outcome, or
    None when the later meeting says nothing that settles or questions it."""
    if not row.get("condition_text") or not row.get("text"):
        return None
    info = parse(row["text"]) or {"consequence": row["text"].replace(row["condition_text"], " "), "condition": row["condition_text"]}
    info = {**info, "condition": row["condition_text"]}
    rec = new_record(row["text"], row["utterance_id"], row.get("speaker"), info)
    out = resolve(rec, sents, cross=True)
    if out["status"] == "conditional":
        return None
    # the cross-meeting evidence rule: the deciding lines together share CROSS_MIN_SHARED topic words with the conditional line
    lines = [x for x in (out["condition_evidence"], out["resolved_by"]) if x is not None]
    shared = (rec["_ctopic"] | rec["_xtopic"]) & frozenset().union(*(topic(x["text"]) for x in lines))
    if len(shared) < CROSS_MIN_SHARED:
        return None
    return out

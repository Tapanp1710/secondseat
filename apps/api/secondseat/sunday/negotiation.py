"""Deterministic negotiation extractor for "Sunday" (kirana shop counter).

Pure Python, no I/O, no LLM.  ``analyse`` is re-run over the whole
conversation whenever an utterance arrives, so it is a pure function of its
arguments and transaction keys (``"{product_id}:{n}"``, n = 1.. per product in
order of creation) are stable under appended utterances.

Pipeline per utterance: normalise -> tokenise -> merge number words (English
up to 999, Hindi 1-100 incl. compounds, fractions such as "aadha"/"dhai") ->
find product mentions (name/aliases, simple plurals) -> split into one clause
per product -> classify numbers in each clause as quantity or price
(explicit markers, per-unit cues, bare numbers in a price turn) -> run the
negotiation state machine on the product's open transaction.

Negotiation rules (summary)
  * Offers are stored in order with basis ``total`` (price for the stated
    quantity) or ``per_unit``.  A bare price keeps the basis of the previous
    offer; the first bare price is ``total`` when a quantity is known.
  * Acceptance = the OTHER party accepts the last standing (non rejected)
    offer.  A price restated by the accepting party counts only if it equals
    an offer by the other party on the table; otherwise it is treated as a
    counteroffer (and flagged if the accepting word was a strong one).
  * Rejection keeps negotiating; a customer walk-away -> CANCELLED.
  * State is never COMPLETED; only the backend completes after human OK.

Extra rules (scenario hardening)
  * Bundle: several products and ONE total price ("1 kg potatoes and 2 kg onions for 150") -> one Txn per product,
    state NEGOTIATING (never AGREED: no per-product price is invented), ``bundle_total_paise``/``bundle_id`` set,
    uncertainty "bundle price, split not stated"; ``needs_decision`` once the bundle price is accepted.
  * Correction after agreement ("ok 55 ... sorry, 58 is the lowest", "earlier potatoes were 2 kg not 1"): a price
    correction reopens the txn (NEGOTIATING, agreed only if the other party accepts the new price); a quantity
    correction updates the txn in place, keeps its key and notes "quantity corrected later".
  * Stock: a shopkeeper turn without digits saying "not available"/"stock nahi hai" -> CANCELLED, cancel_reason
    out_of_stock.  A customer walk-away ("bye", "chalta hu", "leave it", "nahi chahiye") -> CANCELLED (customer_left /
    customer_declined).  Silence at ``ended=True`` -> NEGOTIATING + "final price was not agreed" + needs_decision.
  * Discount requests without a number never create an offer.  "fifty or sixty" -> no offer, "price unclear".
  * Unknown product / "that one" / "woh wala" -> no Txn; reported in ``Analysis.unresolved``.
  * English "do" ("can you do a little less?") is a verb, not the Hindi number 2.

Confidence (0..1, rounded to 2 dp)
  AGREED     start 0.90; -0.15 quantity not stated (assumed 1 unit);
             -0.10 quantity changed during negotiation; -0.25 agreed total was
             offered for a different quantity; -0.15 restated price differed
             from the standing offer; -0.20 quantity unit does not match
             catalogue unit.
  CANCELLED  start 0.80.
  NEGOTIATING start 0.45 with offers / 0.30 without; -0.10 qty missing,
             -0.05 qty changed, -0.10 unit mismatch, -0.10 non-comparable
             totals.
  PENDING    0.20.
  Speaker uncertainty on a decisive turn (accepting turn, final offer or
  cancel) caps the result at 0.50.  Floor 0.05.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from fractions import Fraction

__all__ = ["Utt", "CatalogueItem", "Offer", "Txn", "Analysis", "analyse"]


# --------------------------------------------------------------------------- #
# Public data model
# --------------------------------------------------------------------------- #
@dataclass
class Utt:
    id: int
    speaker_role: str  # 'shopkeeper' | 'customer' | 'unknown'
    text: str
    speaker_confidence: float = 1.0


@dataclass
class CatalogueItem:
    product_id: int
    name: str
    aliases: list[str]
    unit: str  # 'kg','g','l','ml','piece','pack'
    price_paise: int  # list price per 1 unit


@dataclass
class Offer:
    by: str
    price_paise: int
    basis: str  # 'per_unit' | 'total'
    utterance_id: int


@dataclass
class Txn:
    key: str
    product_id: int
    product_name: str
    unit: str
    qty_milli: int | None
    state: str  # PENDING|NEGOTIATING|AGREED|REJECTED|CANCELLED
    offers: list[Offer] = field(default_factory=list)
    agreed_price_paise: int | None = None  # per-unit price
    agreed_total_paise: int | None = None
    confidence: float = 0.0
    uncertainty: list[str] = field(default_factory=list)
    evidence: list[int] = field(default_factory=list)
    needs_decision: bool = False
    # --- optional additions (defaults keep existing callers working) ---
    cancel_reason: str | None = None  # CANCELLED only: customer_declined | customer_left | out_of_stock
    bundle_total_paise: int | None = None  # price said for several products together (split NOT stated)
    bundle_id: str | None = None  # same value on every Txn that shares one bundle price


@dataclass
class Analysis:
    conversation_state: str
    transactions: list[Txn] = field(default_factory=list)
    commands: list[dict] = field(default_factory=list)
    # Mentions that carry a quantity/price but no identifiable product ("that one", a product not in the
    # catalogue, a price with nothing to attach to).  Each: {utterance_id, reason, text, qty_milli?, price_paise?}.
    # No Txn is ever invented for these; a UI may show them so a human can resolve them.
    unresolved: list[dict] = field(default_factory=list)


# --------------------------------------------------------------------------- #
# Lexicon
# --------------------------------------------------------------------------- #
_EN_ONES = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
    "seventeen": 17, "eighteen": 18, "nineteen": 19,
}
_EN_TENS = {
    "twenty": 20, "thirty": 30, "forty": 40, "fourty": 40, "fifty": 50,
    "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
}


def _hi_table() -> dict[str, int]:
    rows = [
        # 1-10
        "ek|do|teen|char,chaar|paanch,panch,pach|chhe,chhah,che,chhey|saat|aath,ath|nau|das,dus",
        # 11-20
        "gyarah,gyaarah|barah,baarah|terah,tairah|chaudah,chaudaha|pandrah,pandra"
        "|solah,sola|satrah,satra|atharah,athara|unnis,unnees,unees|bees",
        # 21-30
        "ikkis,ikkees|baais,bais|teis,tais|chaubis,chaubees|pachchis,pacchis,pachis"
        "|chhabbis,chabbis|sattais|atthais,athais|untis,unatees|tees",
        # 31-40
        "ikattis,iktis|battis,batees|tentis,taintis,tettis|chautis,chauntis|paintis"
        "|chhattis,chattis|saintis|adtis,artis|untalis|chalees,chaalis,chalis",
        # 41-50
        "iktalis|byalis,bayalis|tentalis,taintalis|chauntalis,chavalis,chauwalis"
        "|paitalis|chhiyalis,chiyalis|saitalis|adtalis|unchas|pachaas,pachas,pacchas,pachass",
        # 51-60
        "ikyavan,ikawan|baavan,bawan,bavan|tirpan,trepan|chauvan,chauwan,chaavan"
        "|pachpan,pachpaan|chhappan,chappan|sattavan,satavan|atthavan,athavan|unsath|saath",
        # 61-70
        "iksath,ikasath|baasath,basath|tirsath,trisath|chausath|painsath,paisath"
        "|chhiyasath|sarsath,sadsath|adsath|unhattar|sattar",
        # 71-80
        "ikhattar|bahattar|tihattar|chauhattar|pachhattar,pachattar|chhihattar"
        "|satattar|athattar|unasi,unnasi|assi",
        # 81-90
        "ikyasi|bayasi|tirasi|chaurasi|pachasi|chhiyasi|sattasi|athasi|nawasi,navasi|nabbe",
        # 91-99
        "ikyanve|baanve,banve|tiranve|chauranve|pachanve|chhiyanve|sattanve|atthanve|ninyanve,ninaanve",
    ]
    out: dict[str, int] = {}
    n = 0
    for row in rows:
        for group in row.split("|"):
            n += 1
            for w in group.split(","):
                out[w] = n
    return out


_HI = _hi_table()
_HI_100 = {"sau"}

_FRACTIONS = {
    "half": Fraction(1, 2), "aadha": Fraction(1, 2), "adha": Fraction(1, 2),
    "aadhaa": Fraction(1, 2), "aadhe": Fraction(1, 2), "adhaa": Fraction(1, 2),
    "dhai": Fraction(5, 2), "dhaai": Fraction(5, 2), "dedh": Fraction(3, 2),
    "derh": Fraction(3, 2), "sawa": Fraction(5, 4), "sava": Fraction(5, 4),
    "pauna": Fraction(3, 4), "paune": Fraction(3, 4),
}

_UNITS = {
    "kg": "kg", "kgs": "kg", "kilo": "kg", "kilos": "kg", "kilogram": "kg",
    "kilograms": "kg", "kilogm": "kg",
    "g": "g", "gm": "g", "gms": "g", "gram": "g", "grams": "g", "grm": "g", "gr": "g",
    "l": "l", "lt": "l", "ltr": "l", "ltrs": "l", "litre": "l", "litres": "l",
    "liter": "l", "liters": "l",
    "ml": "ml", "millilitre": "ml", "millilitres": "ml", "milliliter": "ml",
    "piece": "piece", "pieces": "piece", "pc": "piece", "pcs": "piece",
    "dana": "piece", "nag": "piece",
    "pack": "pack", "packs": "pack", "packet": "pack", "packets": "pack",
    "pkt": "pack", "pkts": "pack", "pouch": "pack",
}
# unit -> (family, size relative to family base)
_FAMILY = {
    "kg": ("mass", 1000), "g": ("mass", 1),
    "l": ("vol", 1000), "ml": ("vol", 1),
    "piece": ("piece", 1), "pack": ("pack", 1),
}

_PRICE_WORDS = {"rupees", "rupee", "rupaye", "rupaya", "rupaiya", "rupay", "rupiya",
                "rupya", "ruppe", "rupe", "rs", "inr"}
_PRE_MARK = {"rs", "inr", "rupees"}
_AFTER_PRICE = {"mein", "me", "men", "tak"}
_BEFORE_PRICE = {"for", "at", "only", "just"}
_PER_CUES = {"per", "ka", "ki", "ke", "a", "an", "/", "pe"}
_QTY_FIRST_EXCLUDE = {"de", "kar", "karo", "le", "dijiye", "denge", "mat", "discount", "kam", "chhoot",
                      "chhut", "thoda", "zara", "rebate", "bhav", "bhaav", "rate", "dam", "daam", "kuch",
                      "paise", "price", "sasta", "bhi", "offer", "ghatao"}
# Words that are both a Hindi number and an English word: a number only outside English context.
_AMBIG_NUM = {"do", "char", "das", "dus"}
_ENG_PREV = {"you", "i", "we", "they", "can", "could", "will", "would", "to", "please", "did", "didn", "not",
             "what", "how", "does", "dont", "don", "should", "shall", "may", "might", "must", "he", "she",
             "who", "just", "the"}
_ENG_NEXT = {"you", "i", "we", "a", "an", "the", "it", "that", "this", "little", "bit", "some", "any", "more",
             "less", "something", "anything", "me", "us", "they", "he", "she", "your", "my", "have", "want",
             "need", "know", "think", "like", "sell", "stock", "mind", "so", "not", "with", "without"}
_CONNECTORS = {"and", "aur", ",", "&", "+", "also", "plus"}

_CANCEL_RE = re.compile(
    r"\b(nahi chahiye|nahin chahiye|nahi chahie|leave it|rehne do|rahne do|rehnedo|"
    r"cancel|forget it|chhod do|chod do|chhodo|no thanks|never mind|nevermind|mat do|"
    r"not buying|don t want|dont want|do not want|don t need)\b")
_REJECT_RE = re.compile(
    r"\b(no|nahi|nahin|nai|nope|not possible|itna nahi|too much|too high|too expensive|"
    r"too costly|bahut zyada|zyada|mehnga|mahanga|costly|expensive)\b")
_STRONG_RE = re.compile(
    r"\b(okay|ok|okey|theek hai|thik hai|theek|thik|done|deal|agreed|fine)\b")
_WEAK_RE = re.compile(
    r"\b(haan|han|haa|yes|yeah|sure|chalo|chalega|le lo|lelo|de do|dedo|manzoor)\b")
_DEFER_RE = re.compile(r"\b(not now|baad mein|baad me|baad main|later|abhi nahi|abhi nahin)\b")
_CONFIRM_RE = re.compile(
    r"\b(yes record it|yes record|record it|haan likh lo|han likh lo|likh lo|likh do)\b")

_OOS_RE = re.compile(
    r"\b(not available|unavailable|out of stock|no stock|not in stock|stock nahi|stock nahin|stock khatam|"
    r"stock finish|khatam ho gaya|khatam ho gayi|khatam hai|khatam|finished|nahi hai|nahin hai|nai hai|"
    r"nahi milega|nahi milegi|available nahi|available nahin)\b")
_LEAVE_RE = re.compile(
    r"\b(bye|goodbye|chalta hu|chalta hun|chalta hoon|chalti hu|chalti hoon|i will go|i ll go|i am leaving|"
    r"i m leaving|going now|ja raha|jaa raha|ja rahi|jaa rahi|kahin aur|kahi aur|dusri dukan|other shop|"
    r"another shop|elsewhere)\b")
_DISC_RE = re.compile(
    r"\b(discount|thoda kam|kuch kam|kam kar|kam do|rate kam|price kam|bargain|reduce|cheaper|sasta|"
    r"chhoot|chhut|a little less|bit less|little less|ghatao|less karo)\b")
_CORR_RE = re.compile(
    r"\b(sorry|oops|my bad|galti|i mean|no wait|wait no|correction|matlab|maaf|nahi nahi|actually)\b")
_EARLIER_RE = re.compile(r"\b(earlier|previous|previously|pehle|pichle|pichhle|pehla|last time)\b")
_DEMO_RE = re.compile(
    r"\b((that|this|those|these) ones?|(woh|wo|yeh|ye|wahi|vo|vah|yah) (wala|wali|wale)|same one|wahi)\b")
_STOP = frozenset("""for of kar karo kardo do de dena dedo dijiye chahiye chahie chaiye please only at in mein me ka ki ke
se to and aur also the a an rs rupees rupee rupaye is hai it that this ok okay bhi hi total each per pe lagega lagenge
wala wali will would be make kitna how much or ya then tak kuch more extra less but so are was were hain hoon ho
yes no haan han nahi nahin na not too very just now abhi baad later one two""".split())
_TOKEN_RE = re.compile(r"[0-9]+(?:\.[0-9]+)?|[a-z]+|[?/,&+]")
_OPEN = ("PENDING", "NEGOTIATING")
_ROLES = ("shopkeeper", "customer")


# --------------------------------------------------------------------------- #
# Tokenising
# --------------------------------------------------------------------------- #
@dataclass
class _Tok:
    text: str
    val: Fraction | None = None
    qty_only: bool = False


def _normalise(text: str) -> list[str]:
    s = text.lower().replace("₹", " rs ")
    s = re.sub(r"(?<=[0-9]),(?=[0-9]{3}(?![0-9]))", "", s)
    s = re.sub(r"(?<=[0-9])\s*[-\u2013]\s*(?=[0-9])", " or ", s)
    s = s.replace("-", " ").replace("–", " ")
    return _TOKEN_RE.findall(s)


def _parse_en(raw: list[str], i: int):
    n = len(raw)
    val, j, last = 0, i, "start"
    while j < n:
        w = raw[j]
        if w in _EN_ONES:
            v = _EN_ONES[w]
            if last in ("start", "hundred"):
                val += v
                last = "ones" if v < 10 else "teen"
            elif last == "tens" and v < 10:
                val += v
                last = "ones"
            else:
                break
        elif w in _EN_TENS:
            if last in ("start", "hundred"):
                val += _EN_TENS[w]
                last = "tens"
            else:
                break
        elif w == "hundred":
            if last == "start":
                val = 100
            elif last == "ones" and val < 10:
                val *= 100
            else:
                break
            last = "hundred"
        elif w == "and" and last == "hundred" and j + 1 < n and (
                raw[j + 1] in _EN_ONES or raw[j + 1] in _EN_TENS):
            pass
        else:
            break
        j += 1
    return (val, j) if j > i and last != "start" else None


def _parse_hi(raw: list[str], i: int):
    n = len(raw)
    w = raw[i]
    if w == "sau":
        val, j = 100, i + 1
    elif w in _HI:
        val, j = _HI[w], i + 1
        if j < n and raw[j] == "sau":
            val *= 100
            j += 1
        else:
            return val, j
    else:
        return None
    if j < n and raw[j] in _HI:
        val += _HI[raw[j]]
        j += 1
    return val, j


def _merge_numbers(raw: list[str]) -> list[_Tok]:
    out: list[_Tok] = []
    i, n = 0, len(raw)
    while i < n:
        w = raw[i]
        if w[0].isdigit():
            if (i + 3 < n and raw[i + 1] == "/" and raw[i + 2][0].isdigit()
                    and raw[i + 3] in _UNITS and "." not in w + raw[i + 2]
                    and int(raw[i + 2]) != 0):
                out.append(_Tok(f"{w}/{raw[i + 2]}", Fraction(int(w), int(raw[i + 2])), True))
                i += 3
                continue
            out.append(_Tok(w, Fraction(w)))
            i += 1
            continue
        if w in _FRACTIONS:
            out.append(_Tok(w, _FRACTIONS[w], True))
            i += 1
            continue
        if w in _AMBIG_NUM and (
                (w == "do" and i > 0 and raw[i - 1] in _QTY_FIRST_EXCLUDE)
                or (i > 0 and raw[i - 1] in _ENG_PREV)
                or (i + 1 < n and raw[i + 1] in _ENG_NEXT)):
            out.append(_Tok(w))
            i += 1
            continue
        res = _parse_en(raw, i) or _parse_hi(raw, i)
        if res:
            val, j = res
            out.append(_Tok(" ".join(raw[i:j]), Fraction(val)))
            i = j
            continue
        out.append(_Tok(w))
        i += 1
    return out


# --------------------------------------------------------------------------- #
# Product matching
# --------------------------------------------------------------------------- #
def _word_eq(t: str, a: str) -> bool:
    if t == a or t == a + "s" or t == a + "es":
        return True
    return a.endswith("y") and t == a[:-1] + "ies"


@dataclass
class _Entry:
    item: CatalogueItem
    words: list[str]


def _build_index(catalogue: list[CatalogueItem]) -> list[_Entry]:
    entries: list[_Entry] = []
    for item in catalogue:
        seen: set[tuple[str, ...]] = set()
        for name in [item.name] + list(item.aliases or []):
            words = _normalise(name) if isinstance(name, str) else []
            if words and tuple(words) not in seen:
                seen.add(tuple(words))
                entries.append(_Entry(item, words))
    return entries


def _find_products(toks: list[_Tok], index: list[_Entry]):
    """Return [(start, end, item)] non-overlapping, longest-first, in order."""
    cands = []
    for ei, e in enumerate(index):
        k = len(e.words)
        for s in range(len(toks) - k + 1):
            if all(toks[s + x].val is None and _word_eq(toks[s + x].text, e.words[x])
                   for x in range(k)):
                cands.append((s, s + k, ei))
    cands.sort(key=lambda c: (-(c[1] - c[0]), c[0], c[2]))
    taken: set[int] = set()
    chosen = []
    for s, e, ei in cands:
        if any(p in taken for p in range(s, e)):
            continue
        taken.update(range(s, e))
        chosen.append((s, e, index[ei].item))
    chosen.sort(key=lambda c: c[0])
    return chosen


@dataclass
class _Clause:
    toks: list[_Tok]
    item: CatalogueItem | None
    prod_starts: set[int]


def _split_clauses(toks: list[_Tok], mentions) -> list[_Clause]:
    if not mentions:
        return [_Clause(toks, None, set())]
    # collapse consecutive mentions of the same product
    runs: list[list] = []
    for m in mentions:
        if runs and runs[-1][0][2].product_id == m[2].product_id:
            runs[-1].append(m)
        else:
            runs.append([m])
    bounds = [0]
    for a, b in zip(runs, runs[1:]):
        a_end, b_start = a[-1][1], b[0][0]
        cut = None
        for k in range(b_start - 1, a_end - 1, -1):
            if toks[k].text in _CONNECTORS and toks[k].val is None:
                cut = k + 1
                break
        if cut is None:
            cut = b_start
            while cut > a_end and (toks[cut - 1].val is not None
                                   or toks[cut - 1].text in _UNITS
                                   or toks[cut - 1].text in ("a", "an", "of")):
                cut -= 1
        bounds.append(cut)
    bounds.append(len(toks))
    clauses = []
    for idx, run in enumerate(runs):
        lo, hi = bounds[idx], bounds[idx + 1]
        starts = {m[0] - lo for m in run if lo <= m[0] < hi}
        clauses.append(_Clause(toks[lo:hi], run[0][2], starts))
    return clauses


# --------------------------------------------------------------------------- #
# Clause scanning (quantity / price / flags)
# --------------------------------------------------------------------------- #
@dataclass
class _Info:
    qty: tuple[Fraction, str | None] | None = None
    price: Fraction | None = None
    per_unit: bool = False
    accept: str | None = None  # 'strong' | 'weak'
    reject: bool = False
    cancel: bool = False
    oos: bool = False
    discount: bool = False
    corr: bool = False
    earlier: bool = False
    demo: bool = False
    unclear: str | None = None  # 'price' | 'quantity'


def _is_unit(toks: list[_Tok], k: int) -> bool:
    return 0 <= k < len(toks) and toks[k].val is None and toks[k].text in _UNITS


def _per_cue(toks, j, used, allow_ek, direct):
    n = len(toks)
    if j < n and not used[j]:
        t = toks[j]
        if t.val is None and t.text in _PER_CUES and _is_unit(toks, j + 1) and not used[j + 1]:
            used[j] = used[j + 1] = True
            return True
        if t.val is None and t.text == "each":
            used[j] = True
            return True
        if allow_ek and t.val is not None and t.text == "ek" and _is_unit(toks, j + 1):
            used[j] = used[j + 1] = True
            return True
        if direct and _is_unit(toks, j):
            used[j] = True
            return True
    return False


def _last_pos(rx: re.Pattern, s: str) -> int:
    pos = -1
    for m in rx.finditer(s):
        pos = m.start()
    return pos


def _scan(toks: list[_Tok], prod_starts: set[int]) -> _Info:
    n = len(toks)
    used = [False] * n
    qtys: list[tuple[int, Fraction, str | None]] = []
    prices: list[tuple[int, Fraction, bool]] = []
    info = _Info()

    # pass 0: negated numbers ("2 kg not 1") and ambiguous alternatives ("fifty or sixty", "2 or 3 kg")
    for i in range(n - 1):
        if toks[i].val is None and toks[i].text in ("not", "nahi", "nahin") and toks[i + 1].val is not None:
            used[i + 1] = True
            if _is_unit(toks, i + 2):
                used[i + 2] = True
    for i in range(n - 1):  # "1 nahi", "1 kilo nahi" (number negated after it)
        if toks[i].val is not None and not used[i]:
            j = i + 2 if _is_unit(toks, i + 1) else i + 1
            if j < n and toks[j].val is None and toks[j].text in ("nahi", "nahin") and (
                    j + 1 >= n or toks[j + 1].text not in ("chahiye", "chahie", "chalega", "milega")):
                used[i] = True
                if j == i + 2:
                    used[i + 1] = True
    for i in range(n - 2):
        if used[i] or toks[i].val is None:
            continue
        j = i + 1
        if _is_unit(toks, j):
            j += 1
        if (j + 1 < n and toks[j].val is None and toks[j].text in ("or", "ya")
                and toks[j + 1].val is not None and not used[j + 1]):
            k = j + 2
            has_unit = _is_unit(toks, k) or j > i + 1
            for x in range(i, min(k, n)):
                used[x] = True
            if _is_unit(toks, k):
                used[k] = True
            info.unclear = "quantity" if has_unit else "price"

    # pass 1: explicit price markers and per-unit cues
    for i in range(n):
        t = toks[i]
        if t.val is None or t.qty_only or used[i]:
            continue
        prv = toks[i - 1].text if i > 0 and not used[i - 1] and toks[i - 1].val is None else ""
        nxt = toks[i + 1].text if i + 1 < n and toks[i + 1].val is None else ""
        if nxt in _PRICE_WORDS or prv in _PRE_MARK:
            used[i] = True
            j = i + 1
            if nxt in _PRICE_WORDS:
                used[j] = True
                j += 1
            else:
                used[i - 1] = True
            per = _per_cue(toks, j, used, True, True)
            prices.append((i, t.val, per))
            continue
        if _per_cue(toks, i + 1, used, False, False):
            used[i] = True
            prices.append((i, t.val, True))
            continue
        if nxt in _AFTER_PRICE and not _is_unit(toks, i + 2):
            used[i] = used[i + 1] = True
            prices.append((i, t.val, False))
            continue
        if prv in _BEFORE_PRICE and not _is_unit(toks, i + 1):
            used[i] = True
            prices.append((i, t.val, False))
    # pass 2: "per kilo 55", "kilo 55" (unit before a bare number)
    for i in range(n):
        if used[i] or not _is_unit(toks, i):
            continue
        p = toks[i - 1] if i > 0 else None
        if p is not None and (p.val is not None or p.text in ("a", "an")):
            continue
        j = i + 1
        while j < n and toks[j].val is None and toks[j].text in (
                "ka", "ke", "ki", "rate", "hai", "is", "at", "for"):
            j += 1
        if (j < n and toks[j].val is not None and not used[j] and not toks[j].qty_only
                and not _is_unit(toks, j + 1)):
            used[i] = used[j] = True
            prices.append((j, toks[j].val, True))
    # pass 3: quantities (number + unit)
    for i in range(n):
        if used[i]:
            continue
        t = toks[i]
        if t.val is not None:
            j = i + 1
            if t.qty_only and j < n and toks[j].text in ("a", "an"):
                j += 1
            if _is_unit(toks, j) and not used[j]:
                unit = _UNITS[toks[j].text]
                if not t.qty_only and unit in ("kg", "l") and t.val > 25:
                    prices.append((i, t.val, True))  # "55 kilo" -> per-unit price
                else:
                    qtys.append((i, t.val, unit))
                used[i] = used[j] = True
        elif t.text in ("a", "an") and _is_unit(toks, i + 1) and not used[i + 1]:
            qtys.append((i, Fraction(1), _UNITS[toks[i + 1].text]))
            used[i] = used[i + 1] = True
    # pass 4: leftover bare numbers
    for i in range(n):
        t = toks[i]
        if used[i] or t.val is None or t.qty_only or t.val <= 0:
            continue
        nxt = toks[i + 1].text if i + 1 < n else ""
        make = any(toks[k].text == "make" for k in range(max(0, i - 3), i))
        if (make or nxt in ("kar", "karo", "kardo")) and t.val <= 20:
            qtys.append((i, t.val, None))
        elif (i + 1) in prod_starts and t.val <= 25:
            qtys.append((i, t.val, None))
        else:
            prices.append((i, t.val, False))
        used[i] = True

    qtys = [q for q in qtys if q[1] > 0]
    if qtys:
        _, v, u = max(qtys, key=lambda q: q[0])
        info.qty = (v, u)
    prices = [p for p in prices if p[1] > 0]
    if prices:
        _, v, per = max(prices, key=lambda p: p[0])
        info.price, info.per_unit = v, per

    s = " ".join(t.text for t in toks)
    info.corr = bool(_CORR_RE.search(s))
    info.earlier = bool(_EARLIER_RE.search(s) and re.search(
        r"\b(was|were|tha|thi|thay|the|not|nahi|nahin|galat|wrong|mistake)\b", s))
    info.discount = bool(_DISC_RE.search(s))
    info.demo = bool(_DEMO_RE.search(s))
    if _OOS_RE.search(s) and not re.search(r"[0-9]", s) and info.price is None:
        info.oos = True
        return info
    if _CANCEL_RE.search(s):
        info.cancel = True
        return info
    strong, weak = _last_pos(_STRONG_RE, s), _last_pos(_WEAK_RE, s)
    acc_pos = max(strong, weak)
    rej_pos = _last_pos(_REJECT_RE, s)
    if acc_pos >= 0 and acc_pos > rej_pos:
        info.accept = "strong" if strong >= 0 else "weak"
    elif rej_pos >= 0:
        info.reject = True
    if info.unclear == "price":
        info.accept = None
    return info


def _unknown_product(toks: list[_Tok]) -> bool:
    """True for "<number> <unit> [of] <word>" where <word> is not a known product/function word."""
    n = len(toks)
    for i in range(n):
        if toks[i].val is None or not _is_unit(toks, i + 1):
            continue
        j = i + 2
        if j < n and toks[j].text in ("of", "ka", "ke", "ki"):
            j += 1
        if (j < n and toks[j].val is None and toks[j].text.isalpha() and len(toks[j].text) >= 3
                and toks[j].text not in _STOP and toks[j].text not in _UNITS):
            return True
    return False


# --------------------------------------------------------------------------- #
# Transaction state
# --------------------------------------------------------------------------- #
@dataclass
class _O:
    by: str
    eff: str
    price: int
    basis: str
    uid: int
    oq: int | None
    rejected: bool = False


@dataclass
class _B:
    members: list = field(default_factory=list)
    offers: list = field(default_factory=list)
    status: str = "open"  # open | accepted | cancelled
    accept_eff: str | None = None


@dataclass
class _T:
    item: CatalogueItem
    key: str
    state: str = "PENDING"
    qty: int | None = None
    offers: list[_O] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    evidence: list[int] = field(default_factory=list)
    qty_changed: bool = False
    unit_mismatch: bool = False
    restated: bool = False
    agreed_idx: int | None = None
    accept_eff: str | None = None
    cancel_eff: str | None = None
    cancel_reason: str | None = None
    bundle: _B | None = None

    def note(self, s: str) -> None:
        if s not in self.notes:
            self.notes.append(s)

    def ev(self, uid: int) -> None:
        if uid not in self.evidence:
            self.evidence.append(uid)


def _round_half_up(x: Fraction) -> int:
    return int((x + Fraction(1, 2)) // 1)


def _paise(v: Fraction) -> int:
    return _round_half_up(v * 100)


def _role(u: Utt) -> str:
    r = str(getattr(u, "speaker_role", "") or "").strip().lower()
    return r if r in _ROLES else "unknown"


def _eff(u: Utt) -> str:
    try:
        c = float(u.speaker_confidence)
    except (TypeError, ValueError):
        c = 0.0
    r = _role(u)
    return r if r in _ROLES and c >= 0.6 else "unknown"


def _to_milli(v: Fraction, unit: str | None, target: str):
    """Quantity -> milli-units of ``target``; second value True on unit mismatch."""
    if unit is None or unit == target:
        return _round_half_up(v * 1000), False
    fu, ft = _FAMILY.get(unit), _FAMILY.get(target)
    if fu and ft and fu[0] == ft[0]:
        return _round_half_up(v * 1000 * Fraction(fu[1], ft[1])), False
    return _round_half_up(v * 1000), True


def _other(o: _O, eff: str) -> bool:
    return eff == "unknown" or o.eff == "unknown" or o.eff != eff


def _unit_price(price: int, basis: str, oq: int | None):
    if basis == "per_unit":
        return Fraction(price)
    if oq:
        return Fraction(price * 1000, oq)
    return None


def _same_price(o: _O, price: int, basis: str, qty: int | None) -> bool:
    if o.price == price:
        return True
    a, b = _unit_price(o.price, o.basis, o.oq), _unit_price(price, basis, qty)
    return a is not None and b is not None and a == b


def _standing(t: _T) -> int | None:
    if t.offers and not t.offers[-1].rejected:
        return len(t.offers) - 1
    return None


def _try_accept(t: _T, eff: str, uid: int, price: int | None, basis: str) -> bool:
    st = _standing(t)
    if st is None or not _other(t.offers[st], eff):
        return False
    k = None
    if price is None or _same_price(t.offers[st], price, basis, t.qty):
        k = st
    else:
        for idx in range(len(t.offers) - 1, -1, -1):
            o = t.offers[idx]
            if _other(o, eff) and _same_price(o, price, basis, t.qty):
                k = idx
                t.restated = True
                t.note("restated price differs from the last standing offer")
                break
    if k is None:
        return False
    t.state, t.agreed_idx, t.accept_eff = "AGREED", k, eff
    t.ev(uid)
    t.ev(t.offers[k].uid)
    return True


# --------------------------------------------------------------------------- #
# Finalisation
# --------------------------------------------------------------------------- #
def _finalise(t: _T, ended: bool) -> Txn:
    notes = list(t.notes)
    uncertain = False
    pen = 0.0
    unit = t.item.unit
    qty = t.qty
    offers = [Offer(o.by, o.price, o.basis, o.uid) for o in t.offers]
    agreed_pu = agreed_total = None

    if t.state == "AGREED":
        o = t.offers[t.agreed_idx]
        if qty is None:
            qty = 1000
            notes.append("quantity not stated, assumed 1 unit")
            pen += 0.15
        if o.basis == "per_unit":
            pu = Fraction(o.price)
            agreed_total = _round_half_up(pu * qty / 1000)
        else:
            oq = o.oq if o.oq else qty
            pu = Fraction(o.price * 1000, oq)
            if oq == qty:
                agreed_total = o.price
            else:
                agreed_total = _round_half_up(pu * qty / 1000)
                notes.append("quantity changed after the total price was offered; "
                             "price not re-confirmed for the new quantity")
                pen += 0.25
        agreed_pu = _round_half_up(pu)
        decisive = [t.accept_eff, o.eff]
        base = 0.9
        if t.qty_changed:
            pen += 0.10
        if t.restated:
            pen += 0.15
        if t.unit_mismatch:
            pen += 0.20
    elif t.state == "CANCELLED":
        decisive = [t.cancel_eff]
        base = 0.8
    else:
        b = t.bundle
        has_offers = bool(t.offers) or bool(b and b.offers)
        if b and b.status == "accepted":
            decisive = [b.accept_eff, b.offers[-1].eff]
        elif b and b.offers and (not t.offers or b.offers[-1].uid >= t.offers[-1].uid):
            decisive = [b.offers[-1].eff]
        else:
            decisive = [t.offers[-1].eff] if t.offers else []
        if t.state == "PENDING":
            base = 0.2
        else:
            base = 0.45 if has_offers else 0.30
            if b:
                notes.append("bundle price, split not stated")
                pen += 0.10
                if b.status == "accepted":
                    base = 0.5
            if qty is None:
                pen += 0.10
            if t.qty_changed:
                pen += 0.05
            if t.unit_mismatch:
                pen += 0.10
            if qty is not None and any(
                    o.basis == "total" and o.oq is not None and o.oq != qty for o in t.offers):
                notes.append("quantity changed after total-price offers; "
                             "earlier totals are not comparable")
                pen += 0.10
        if ended:
            if qty is None and t.state == "NEGOTIATING":
                notes.append("quantity not stated")
            if t.state == "PENDING":
                notes.append("no quantity or price was discussed")
            else:
                if not has_offers:
                    notes.append("no price was stated")
                notes.append("final price was not agreed")
    if any(d == "unknown" for d in decisive):
        uncertain = True
        notes.append("speaker of the decisive turn is uncertain")
    conf = max(0.05, base - pen)
    if uncertain:
        conf = min(conf, 0.5)
    bnd = t.bundle if t.state != "CANCELLED" else None
    needs = t.state == "AGREED" or (
        ended and t.state == "NEGOTIATING" and bool(t.offers or t.qty is not None or (bnd and bnd.offers))
    ) or bool(bnd and bnd.status == "accepted" and t.state == "NEGOTIATING")
    seen: list[str] = []
    for s in notes:
        if s not in seen:
            seen.append(s)
    return Txn(
        key=t.key, product_id=t.item.product_id, product_name=t.item.name, unit=unit,
        qty_milli=qty if t.state == "AGREED" else t.qty, state=t.state, offers=offers,
        agreed_price_paise=agreed_pu, agreed_total_paise=agreed_total,
        confidence=round(min(1.0, conf), 2), uncertainty=seen, evidence=list(t.evidence),
        needs_decision=needs, cancel_reason=t.cancel_reason if t.state == "CANCELLED" else None,
        bundle_total_paise=(bnd.offers[-1].price if bnd and bnd.offers else None),
        bundle_id=("+".join(m.key for m in bnd.members) if bnd else None),
    )


# --------------------------------------------------------------------------- #
# Main entry
# --------------------------------------------------------------------------- #
def analyse(utterances: list[Utt], catalogue: list[CatalogueItem], ended: bool = False) -> Analysis:
    index = _build_index(list(catalogue or []))
    txns: list[_T] = []
    counts: dict[int, int] = {}
    touched: list[_T] = []
    commands: list[dict] = []
    unresolved: list[dict] = []
    spoke: set[str] = set()
    last_decisive: str | None = None
    last_eff: str | None = None

    def open_for(pid: int) -> _T | None:
        for t in reversed(txns):
            if t.item.product_id == pid and t.state in _OPEN:
                return t
        return None

    def latest_open() -> _T | None:
        for t in reversed(touched):
            if t.state in _OPEN:
                return t
        return None

    def n_open() -> int:
        return sum(1 for x in txns if x.state in _OPEN)

    def latest_closed(pid: int) -> _T | None:
        for x in reversed(txns):
            if x.item.product_id == pid and x.state not in _OPEN:
                return x
        return None

    def cancel(t: _T, eff: str, reason: str, note: str | None, uid: int) -> None:
        group = list(t.bundle.members) if t.bundle else [t]
        if t.bundle:
            t.bundle.status = "cancelled"
        for m in group:
            if m.state in _OPEN:
                m.state, m.cancel_eff, m.cancel_reason = "CANCELLED", eff, reason
                if note:
                    m.note(note)
                m.ev(uid)

    def correct(t: _T, info: _Info, eff: str, role: str, uid: int) -> None:
        """Later correction of an earlier (usually agreed) transaction; key stays stable."""
        t.ev(uid)
        if info.qty is not None:
            q, _m = _to_milli(info.qty[0], info.qty[1], t.item.unit)
            if q > 0 and q != t.qty:
                t.qty, t.qty_changed = q, True
                t.note("quantity corrected later in the conversation")
        if info.price is not None and t.state == "AGREED" and t.agreed_idx is not None:
            price = _paise(info.price)
            cur = t.offers[t.agreed_idx]
            basis = "per_unit" if info.per_unit else cur.basis
            if not _same_price(cur, price, basis, t.qty):
                t.state, t.agreed_idx, t.accept_eff = "NEGOTIATING", None, None
                t.offers.append(_O(role, eff, price, basis, uid, t.qty))
                t.note(f"price corrected after agreement (was Rs {cur.price / 100:g})")
        if t in touched:
            touched.remove(t)
        touched.append(t)

    def bundle_step(t: _T, info: _Info, eff: str, role: str, uid: int) -> bool:
        bd = t.bundle
        acted = False
        if info.cancel and eff in ("customer", "unknown"):
            cancel(t, eff, "customer_declined", None, uid)
            return True
        price = _paise(info.price) if info.price is not None else None
        last = bd.offers[-1] if bd.offers else None
        standing = last is not None and not last.rejected
        if info.accept and standing and _other(last, eff) and (price is None or price == last.price):
            bd.status, bd.accept_eff = "accepted", eff
            acted = True
        else:
            if info.reject and standing and _other(last, eff):
                last.rejected = True
                bd.status = "open"
                acted = True
            if price is not None:
                if last is not None and last.eff == eff and last.price == price:
                    last.rejected = False
                else:
                    bd.offers.append(_O(role, eff, price, "total", uid, None))
                bd.status, bd.accept_eff = "open", None
                acted = True
        if acted:
            for m in bd.members:
                m.ev(uid)
        return acted

    for u in list(utterances or []):
        text = u.text if isinstance(getattr(u, "text", None), str) else ""
        raw = _normalise(text)
        if not raw:
            continue
        uid = u.id
        eff = _eff(u)
        spoke.add(eff)
        last_eff = eff
        toks = _merge_numbers(raw)
        joined = " ".join(t.text for t in toks)

        # A command is a short turn with no numbers ("not now", "baad mein", "record it"). Inside a longer or priced turn
        # ("ok deal, pay later") the words are part of the negotiation, never a command that swallows an acceptance.
        is_command_turn = len(joined.split()) <= 5 and not re.search(r"\d", joined) and not _STRONG_RE.search(joined)
        if _role(u) == "shopkeeper" and is_command_turn:
            hit = False
            if _DEFER_RE.search(joined):
                commands.append({"type": "defer", "utterance_id": uid})
                hit = True
            if _CONFIRM_RE.search(joined):
                commands.append({"type": "confirm_request_ack", "utterance_id": uid})
                hit = True
            if hit:
                continue

        clauses = _split_clauses(toks, _find_products(toks, index))
        infos = [_scan(c.toks, c.prod_starts) for c in clauses]
        role = _role(u)

        # explicit walk-away by the customer cancels everything still open
        if (role != "shopkeeper" and _LEAVE_RE.search(joined) and not any(i.accept for i in infos)):
            opened = [x for x in txns if x.state in _OPEN]
            for x in opened:
                cancel(x, eff, "customer_left", "customer left without completing", uid)
            if opened:
                last_decisive = eff
                continue

        # several products + exactly one (total) price in the last product clause -> bundle price
        bundle_price = None
        pcs = [k for k, c in enumerate(clauses) if c.item is not None]
        if len({clauses[k].item.product_id for k in pcs}) >= 2:
            allp = [k for k, i in enumerate(infos) if i.price is not None]
            if (len(allp) == 1 and allp[0] == pcs[-1] and not infos[allp[0]].per_unit
                    and infos[allp[0]].unclear is None):
                bundle_price = _paise(infos[allp[0]].price)
                infos[allp[0]].price = None
        bundle_ts: list[_T] = []

        for k, clause in enumerate(clauses):
            info = infos[k]
            has_num = info.qty is not None or info.price is not None
            if clause.item is not None:
                pid = clause.item.product_id
                if (info.earlier or info.corr) and has_num:
                    ct = latest_closed(pid)
                    if ct is not None and (info.earlier or open_for(pid) is None):
                        correct(ct, info, eff, role, uid)
                        last_decisive = eff
                        continue
                t = open_for(pid)
                if t is None:
                    counts[pid] = counts.get(pid, 0) + 1
                    t = _T(item=clause.item, key=f"{pid}:{counts[pid]}")
                    txns.append(t)
                if bundle_price is not None:
                    bundle_ts.append(t)
            else:
                t = latest_open()
                if t is None and (info.earlier or info.corr) and has_num and touched \
                        and touched[-1].state == "AGREED":
                    correct(touched[-1], info, eff, role, uid)
                    last_decisive = eff
                    continue
                unk = _unknown_product(clause.toks)
                if (has_num or unk or info.demo) and (
                        t is None or unk or (info.demo and n_open() > 1)):
                    rec = {"utterance_id": uid, "text": text[:120],
                           "reason": ("product not in the catalogue" if unk else
                                      "product not identified" if info.demo or info.qty is not None
                                      else "price stated but product not identified")}
                    if info.qty is not None:
                        rec["qty_milli"] = _round_half_up(info.qty[0] * 1000)
                    if info.price is not None:
                        rec["price_paise"] = _paise(info.price)
                    unresolved.append(rec)
                    continue
                if t is None:
                    continue
                if info.demo:
                    t.note("product not named; assumed the product under discussion")
            if t in touched:
                touched.remove(t)
            touched.append(t)

            if clause.item is None and t.bundle is not None and t.bundle.status != "cancelled":
                if bundle_step(t, info, eff, role, uid):
                    last_decisive = eff
                continue

            if (clause.item is not None or has_num or info.accept or info.reject or info.cancel
                    or info.oos or info.unclear or info.discount):
                t.ev(uid)
            acted = False

            if info.oos:
                if role != "customer":
                    cancel(t, eff, "out_of_stock", "shopkeeper said the item is not available", uid)
                    last_decisive = eff
                continue

            if info.cancel:
                if eff in ("customer", "unknown"):
                    cancel(t, eff, "customer_declined", None, uid)
                    acted = True
                if acted:
                    last_decisive = eff
                continue

            if info.qty is not None:
                q, mism = _to_milli(info.qty[0], info.qty[1], t.item.unit)
                if mism:
                    t.unit_mismatch = True
                    t.note(f"quantity unit '{info.qty[1]}' does not match catalogue unit "
                           f"'{t.item.unit}'")
                if q > 0:
                    if t.qty is not None and q != t.qty:
                        t.qty_changed = True
                        acted = True
                    t.qty = q

            if info.unclear:
                t.note(f"{info.unclear} unclear: two alternatives were mentioned, none confirmed")
            if info.discount and info.price is None and role != "shopkeeper":
                t.note("customer asked for a discount; no new price was stated")

            price = None
            basis = "total"
            if info.price is not None:
                price = _paise(info.price)
                if info.per_unit:
                    basis = "per_unit"
                elif info.qty is not None:
                    basis = "total"
                elif t.offers:
                    basis = t.offers[-1].basis
                else:
                    basis = "total" if t.qty is not None else "per_unit"

            agreed = False
            if info.accept:
                agreed = _try_accept(t, eff, uid, price, basis)
                acted = acted or agreed
            if not agreed:
                st = _standing(t)
                if info.reject and st is not None and _other(t.offers[st], eff):
                    t.offers[st].rejected = True
                    acted = True
                if price is not None:
                    if (info.accept == "strong" and st is not None
                            and _other(t.offers[st], eff)
                            and not _same_price(t.offers[st], price, basis, t.qty)):
                        t.note("price corrected in the same turn after accepting" if info.corr else
                               "accepting turn restated a different price "
                               "(treated as a counteroffer)")
                    last = t.offers[-1] if t.offers else None
                    if (last is not None and last.eff == eff and last.price == price
                            and last.basis == basis):
                        last.rejected = False
                    else:
                        t.offers.append(_O(role, eff, price, basis, uid, t.qty))
                    acted = True
            if t.state == "PENDING" and (t.qty is not None or t.offers):
                t.state = "NEGOTIATING"
            if acted:
                last_decisive = eff

        if bundle_price is not None:
            members: list[_T] = []
            for x in bundle_ts:
                if x not in members:
                    members.append(x)
            if len(members) >= 2:
                bd = _B(members=members)
                bd.offers.append(_O(role, eff, bundle_price, "total", uid, None))
                for x in members:
                    x.bundle = bd
                    x.ev(uid)
                    if x.state == "PENDING":
                        x.state = "NEGOTIATING"
                last_decisive = eff

    finals = [_finalise(t, ended) for t in txns]

    if not spoke:
        state = "IDLE"
    elif ended:
        state = "CONVERSATION_ENDED"
    else:
        decider = last_decisive if last_decisive is not None else last_eff
        if decider == "unknown":
            state = "UNCERTAIN"
        elif "shopkeeper" in spoke and "customer" in spoke and finals:
            state = "CONVERSATION_ACTIVE"
        elif "shopkeeper" in spoke:
            state = "SHOPKEEPER_DETECTED"
        else:
            state = "CUSTOMER_SPEAKING"
    return Analysis(conversation_state=state, transactions=finals, commands=commands, unresolved=unresolved)

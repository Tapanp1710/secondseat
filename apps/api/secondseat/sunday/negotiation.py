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


@dataclass
class Analysis:
    conversation_state: str
    transactions: list[Txn] = field(default_factory=list)
    commands: list[dict] = field(default_factory=list)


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
_QTY_FIRST_EXCLUDE = {"de", "kar", "karo", "le", "dijiye", "denge", "mat"}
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
        if w == "do" and i > 0 and raw[i - 1] in _QTY_FIRST_EXCLUDE:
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

    info = _Info()
    qtys = [q for q in qtys if q[1] > 0]
    if qtys:
        _, v, u = max(qtys, key=lambda q: q[0])
        info.qty = (v, u)
    prices = [p for p in prices if p[1] > 0]
    if prices:
        _, v, per = max(prices, key=lambda p: p[0])
        info.price, info.per_unit = v, per

    s = " ".join(t.text for t in toks)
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
    return info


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
        decisive = [t.offers[-1].eff] if t.offers else []
        if t.state == "PENDING":
            base = 0.2
        else:
            base = 0.45 if t.offers else 0.30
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
                if not t.offers:
                    notes.append("no price was stated")
                notes.append("final price was not agreed")
    if any(d == "unknown" for d in decisive):
        uncertain = True
        notes.append("speaker of the decisive turn is uncertain")
    conf = max(0.05, base - pen)
    if uncertain:
        conf = min(conf, 0.5)
    needs = t.state == "AGREED" or (
        ended and t.state == "NEGOTIATING" and bool(t.offers or t.qty is not None))
    seen: list[str] = []
    for s in notes:
        if s not in seen:
            seen.append(s)
    return Txn(
        key=t.key, product_id=t.item.product_id, product_name=t.item.name, unit=unit,
        qty_milli=qty if t.state == "AGREED" else t.qty, state=t.state, offers=offers,
        agreed_price_paise=agreed_pu, agreed_total_paise=agreed_total,
        confidence=round(min(1.0, conf), 2), uncertainty=seen, evidence=list(t.evidence),
        needs_decision=needs,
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

        for clause in _split_clauses(toks, _find_products(toks, index)):
            if clause.item is not None:
                t = open_for(clause.item.product_id)
                if t is None:
                    pid = clause.item.product_id
                    counts[pid] = counts.get(pid, 0) + 1
                    t = _T(item=clause.item, key=f"{pid}:{counts[pid]}")
                    txns.append(t)
            else:
                t = latest_open()
                if t is None:
                    continue
            if t in touched:
                touched.remove(t)
            touched.append(t)

            info = _scan(clause.toks, clause.prod_starts)
            if (clause.item is not None or info.qty or info.price is not None
                    or info.accept or info.reject or info.cancel):
                t.ev(uid)
            acted = False

            if info.cancel:
                if eff in ("customer", "unknown"):
                    t.state, t.cancel_eff = "CANCELLED", eff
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
                        t.note("accepting turn restated a different price "
                               "(treated as a counteroffer)")
                    last = t.offers[-1] if t.offers else None
                    if (last is not None and last.eff == eff and last.price == price
                            and last.basis == basis):
                        last.rejected = False
                    else:
                        t.offers.append(_O(_role(u), eff, price, basis, uid, t.qty))
                    acted = True
            if t.state == "PENDING" and (t.qty is not None or t.offers):
                t.state = "NEGOTIATING"
            if acted:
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
    return Analysis(conversation_state=state, transactions=finals, commands=commands)

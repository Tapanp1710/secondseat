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
  * Rejection keeps negotiating; a customer walk-away -> CANCELLED.  The standing offer is the latest one not
    rejected, so after a refused counter the refusing party's own earlier offer stands again.
  * A bare price with a known quantity other than one unit is read per unit or as the total, whichever gives a unit
    price closer to the previous offer's (or the list) price ("2 kilo" ... "88" = Rs 88 total at Rs 44/kg).
  * "No, two kilo" (a reject word with a new quantity and no price) corrects the quantity; the price stands.
  * A bare acceptance after several products were priced in ONE turn accepts each of those offers.
  * State is never COMPLETED; only the backend completes after human OK.

Extra rules (scenario hardening)
  * Bundle: several products and ONE total price ("1 kg potatoes and 2 kg onions for 150") -> one Txn per product,
    state NEGOTIATING (never AGREED: no per-product price is invented), ``bundle_total_paise``/``bundle_id`` set,
    uncertainty "bundle price, split not stated"; ``needs_decision`` once the bundle price is accepted.
  * Bundle in a later turn: a single bare total price in the turn after several products were named together, before
    any of them had a price ("two packets of milk and one bread" ... "hundred"), is a bundle price for those products.
  * Distributive quantity: "aadha aadha kilo aloo aur pyaaz", "ek ek kilo", "do do packet", "1 kg each", Telugu
    "ara kilo choppuna" give that quantity to every product of the turn without its own quantity.
  * Correction after agreement ("ok 55 ... sorry, 58 is the lowest", "earlier potatoes were 2 kg not 1", and the agreed
    product named again with a price and no quantity: "wait, tomato 40 now"): a price correction reopens the SAME txn
    (NEGOTIATING, agreed only if the other party accepts the new price; ``needs_decision`` stays set so a decision
    proposed for the old terms is refreshed, never left at the superseded price); a quantity correction updates the txn
    in place, keeps its key and notes "quantity corrected later".
  * Stock: a shopkeeper turn without digits saying "not available"/"stock nahi hai" -> CANCELLED, cancel_reason
    out_of_stock.  Generic "nahi hai"/"nahi milega"/"khatam" is a stock-out only before any offer and without
    price/discount words; "discount nahi hai", "usse kam nahi milega" refuse a discount (the price stands).
  * Time: a number followed by a time word ("paanch minute", "rendu nimishalu", "5 baje") is neither price nor
    quantity; a final Hindi "do" ("aloo ek kilo do") is the verb "give".  A customer walk-away ("bye", "chalta hu", "leave it", "nahi chahiye") -> CANCELLED (customer_left /
    customer_declined).  Silence at ``ended=True`` -> NEGOTIATING + "final price was not agreed" + needs_decision.
  * Discount requests without a number never create an offer.  "fifty or sixty" -> no offer, "price unclear".
  * Unknown product / "that one" / "woh wala" -> no Txn; reported in ``Analysis.unresolved``.
  * English "do" ("can you do a little less?") is a verb, not the Hindi number 2.

Multilingual (Telugu, Hindi, English and code-switching between them)
  * Devanagari and Telugu script are tokenised; known native words (numbers, units, rupees, accept/reject/stock words) are
    mapped word-by-word to the romanised lexicon, so "యాభై ఐదు" and "yabhai aidu" both read as 55 and "साठ रुपये" as Rs 60.
    Native digits (०-९, ౦-౯) become ASCII digits. Unmapped native words stay as they are (product aliases match natively).
  * Telugu numbers 1-100 (romanised and script), tens+ones compounds written apart or fused ("yabhai aidu",
    "yabhaiaidu"), and hundreds ("vanda", "rendu vandalu", "nuta yabhai" = 150). "oka"/"okka" (one / a) only count as
    a number before a unit or a hundred word, so "oka nimisham" is not a price of Rs 1.
  * Telugu product names are added inside this module for the seeded Kirana products (``_EXTRA_ALIASES``, keyed by an
    English alias the catalogue already has), plus Telugu plurals ("-lu"). Unknown names still create nothing.
  * Telugu "ledu"/"levu" (there is none / no): from the shopkeeper BEFORE any price was stated it means "not available"
    (CANCELLED, out_of_stock); once offers exist it is a rejection, never a stock-out.
  * "leda" (Telugu "or") marks two alternatives like "or"/"ya": no confident price.
  * Round 3c (unseen phrasing): Indian-English hundreds ("one forty" = 140, "two eighty" = 280); a bare word "one" is
    never a price ("a fresh one came"); romanised Hindi/Telugu number spellings are vowel-folded onto the tables
    ("pachaanve" = 95); "paav kilo"/"quarter kilo" = 250 g ("pav" alone stays bread); egg "trays" are packs; "do" after
    a verb stem ("rehne do", "taul do") is "give", not 2; "rehne dijiye"/"nahi lena" withdraw; "alright", "kattandi"
    accept; "naya rate"/"new price"/"kotha rate" are revision cues (still product-less only with one product in
    context); numbers next to "change"/"chhutta"/"chillara" are money changing hands, not prices; an agreed product
    named again without numbers is the same sale, not a second transaction. Local-script product names are catalogue
    data (scripts/seed_sunday.py LOCAL_ALIASES), not code.
  * Round 4: ONE per-unit price with "both"/"each"/"all"/"dono"/"rendu kuda"/"రెండూ"/"दोनों" ("both 45 a kilo") is offered
    for each product named together (same turn, or the latest product turn); "both" with a number of products other than
    two is unresolved; a TOTAL with such words stays a bundle. In a turn with several prices, products named without a
    price followed by a product with a total price form a bundle ("milk aur bread together 100, eggs 48"). A bare
    acceptance accepts every standing offer made in the same turn, bundles included (the bundle is accepted, its
    products stay NEGOTIATING). A known party's refusal with a new price after an agreement ("no no, 130 only") is a
    revision (reopens one agreed sale; several -> unresolved; an unidentified voice never reopens). A short acceptance
    said before the products of a turn ("ok, and 1 kg salt", "sare, kani potatoes vaddu") accepts the standing offers of
    products not named in that turn, and a named product with a bare "no" in such a turn is declined.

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
import unicodedata
from dataclasses import dataclass, field, replace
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
    # Owner decisions 1 and 2. "agreed": the other party accepted these terms; "not_agreed": a price is on the table
    # but nobody accepted it; "revised_unaccepted": the price was revised after an earlier agreement and the new price
    # has not been accepted (or only by an unidentified speaker).
    agreement: str = "not_agreed"
    # Every price revision after an agreement, in order: {from_price_paise, from_basis, from_utterance_id,
    # to_price_paise, to_basis, utterance_id, by, accepted_utterance_id?}. Never rewritten, only appended.
    revisions: list[dict] = field(default_factory=list)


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
        "|paitalis,paintalis,pentalis|chhiyalis,chiyalis|saitalis,sentalis|adtalis,artalis|unchas|pachaas,pachas,pacchas,pachass",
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
_SAADE = {"saade", "sade", "saadhe", "sadhe", "saadey"}  # "and a half" before a number: "saade teen" = 3.5

_FRACTIONS = {
    "half": Fraction(1, 2), "aadha": Fraction(1, 2), "adha": Fraction(1, 2),
    "aadhaa": Fraction(1, 2), "aadhe": Fraction(1, 2), "adhaa": Fraction(1, 2),
    "dhai": Fraction(5, 2), "dhaai": Fraction(5, 2), "dedh": Fraction(3, 2),
    "derh": Fraction(3, 2), "sawa": Fraction(5, 4), "sava": Fraction(5, 4),
    "pauna": Fraction(3, 4), "paune": Fraction(3, 4),
    # Telugu: "ara kilo" = half a kilo, "pavu kilo" = a quarter kilo
    "ara": Fraction(1, 2), "arra": Fraction(1, 2), "pavu": Fraction(1, 4), "paavu": Fraction(1, 4),
    "quarter": Fraction(1, 4),
}
# Hindi "paav" (a quarter): a fraction only right before a unit ("paav kilo"), since "pav" is also bread.
_PAAV = {"paav", "pao", "paao", "pau", "paaw", "paw"}

# Telugu numbers (romanised; the Telugu-script forms are mapped onto these in ``_NATIVE``).
_TE_ONES = {
    "okati": 1, "okkati": 1, "oka": 1, "okka": 1, "rendu": 2, "rendo": 2, "moodu": 3, "mudu": 3, "naalugu": 4,
    "nalugu": 4, "naalgu": 4, "aidu": 5, "ayidu": 5, "aydu": 5, "aaru": 6, "aru": 6, "edu": 7, "eedu": 7, "yedu": 7,
    "enimidi": 8, "enmidi": 8, "yenimidi": 8, "tommidi": 9, "thommidi": 9,
}
_TE_ONE_ARTICLE = {"oka", "okka"}  # also the article "a": a number only before a unit or a hundred word
_TE_TEENS = {
    "padi": 10, "padhi": 10, "padakondu": 11, "padakonda": 11, "pannendu": 12, "panneddu": 12, "padamoodu": 13,
    "padamudu": 13, "padnalugu": 14, "padhnalugu": 14, "padunalugu": 14, "padihenu": 15, "padhihenu": 15,
    "padaharu": 16, "padhaharu": 16, "padahaaru": 16, "padihedu": 17, "padhihedu": 17, "paddenimidi": 18,
    "padhenimidi": 18, "pandommidi": 19, "panthommidi": 19,
}
_TE_TENS = {
    "iravai": 20, "iravay": 20, "iruvai": 20, "muppai": 30, "muppay": 30, "nalabhai": 40, "nalabai": 40,
    "nalabhay": 40, "yabhai": 50, "yabai": 50, "yaabhai": 50, "yabhay": 50, "aravai": 60, "aravay": 60,
    "debbai": 70, "debbhai": 70, "debbay": 70, "enabhai": 80, "enabai": 80, "enabhay": 80, "tombhai": 90,
    "thombhai": 90, "tombai": 90, "thombai": 90,
}
_TE_HUNDRED = {"vanda": 100, "vandha": 100, "nooru": 100, "nuru": 100, "munnooru": 300, "munnuru": 300,
               "nannooru": 400, "nannuru": 400, "ainooru": 500, "ainuru": 500}
_TE_HUNDREDS_PL = {"vandalu", "vandala", "vandhalu", "vandhala"}  # "rendu vandalu" = 200
_TE_HUNDRED_PREFIX = {"nuta", "nuuta", "noota"}  # combining form: "nuta yabhai" = 150


def _te_fused() -> dict[str, int]:
    out = dict(_TE_TEENS)
    for t, tv in _TE_TENS.items():
        out[t] = tv
        for o, ov in _TE_ONES.items():
            if o not in _TE_ONE_ARTICLE:
                out[t + o] = tv + ov  # "yabhaiaidu" written as one word
    return out


_TE_SMALL = _te_fused()
_TE_WORDS = set(_TE_ONES) | set(_TE_SMALL) | set(_TE_HUNDRED) | _TE_HUNDREDS_PL | _TE_HUNDRED_PREFIX

_UNITS = {
    "kg": "kg", "kgs": "kg", "kilo": "kg", "kilos": "kg", "kilogram": "kg", "kilu": "kg",
    "kilograms": "kg", "kilogm": "kg",
    "g": "g", "gm": "g", "gms": "g", "gram": "g", "grams": "g", "grm": "g", "gr": "g", "graam": "g",
    "l": "l", "lt": "l", "ltr": "l", "ltrs": "l", "litre": "l", "litres": "l",
    "liter": "l", "liters": "l",
    "ml": "ml", "millilitre": "ml", "millilitres": "ml", "milliliter": "ml",
    "piece": "piece", "pieces": "piece", "pc": "piece", "pcs": "piece",
    "dana": "piece", "nag": "piece",
    "pack": "pack", "packs": "pack", "packet": "pack", "packets": "pack",
    "pkt": "pack", "pkts": "pack", "pouch": "pack", "paket": "pack", "pakit": "pack", "packit": "pack",
    "tray": "pack", "trays": "pack",  # eggs are sold by the tray (catalogue unit pack)
    "litar": "l", "leetar": "l",
    "dozen": "dozen", "dozens": "dozen", "darjan": "dozen", "darjen": "dozen", "dajan": "dozen", "dajanu": "dozen",
    "dazan": "dozen", "dazanu": "dozen", "dozenlu": "dozen",
    # Telugu inflections ("rendu kilolu", "aidu vandala gramulu", "packetlu")
    "kilolu": "kg", "kilola": "kg", "keji": "kg", "kejilu": "kg", "kejeelu": "kg", "gramulu": "g", "gramu": "g",
    "litaru": "l", "leetaru": "l", "litarlu": "l", "leetarlu": "l", "packetlu": "pack",
    "paketlu": "pack", "paketu": "pack", "pakettu": "pack",
}
# unit -> (family, size relative to family base)
_FAMILY = {
    "kg": ("mass", 1000), "g": ("mass", 1),
    "l": ("vol", 1000), "ml": ("vol", 1),
    "piece": ("piece", 1), "pack": ("pack", 1), "dozen": ("piece", 12),
}

_PRICE_WORDS = {"rupees", "rupee", "rupaye", "rupaya", "rupaiya", "rupay", "rupiya",
                "rupya", "ruppe", "rupe", "rs", "inr",
                # Telugu: "aravai rupayalu", "yabhai rupayala ki"
                "rupayalu", "rupayala", "rupaayalu", "roopayalu", "rupailu", "rupayi", "rupai", "rupaylu"}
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
# Right after a quantity ("1 kg each", Telugu "ara kilo choppuna" = half a kilo each) the quantity is distributive: it
# applies to every product named in the turn without its own quantity. A repeated number before a unit ("aadha aadha kilo",
# "ek ek kilo", "do do packet") means the same (see ``_merge_numbers``).
_DIST_AFTER = {"each", "choppuna", "chopuna"}
# "Both" / "each" / "all of them": ONE per-unit price said for several products applies to each of them ("both 45 a kilo",
# "dono 40 kilo", "rendu kuda kilo 40", "35 each"). ``_SHARED_TWO`` words mean exactly two products. A TOTAL said with
# these words ("68 for both", "milake 100") stays a bundle price: the split per product is never invented.
_SHARED_TWO = {"both", "dono", "donon", "donno", "rendu_both", "rendintiki", "rendinitiki", "rendinti"}
_SHARED_ANY = _SHARED_TWO | {"each", "all", "sab", "sabhi", "saare", "teeno", "tino", "anni", "annitiki", "annintiki",
                             "choppuna", "chopuna"}
# Telugu "rendu" is both the number 2 and "both": it is "both" only with two or more products in context, right before
# "kuda"/"kooda" ("rendu kuda" = both of them) or right before a price (a number above 25 that is not a quantity).
# Where the leading acceptance of a turn ends ("ok, but no potatoes", "sare, kani ...", "ok and 1 kg salt")
_LEAD_STOP = {",", "?", "but", "kani", "kaani", "kaanee", "lekin", "par", "magar", "and", "aur", "also", "plus", "inka"}
_SHARED_EACH = {"each", "choppuna", "chopuna"}
_LEAD_NEG_RE = re.compile(r"\b(not|no|nahi|nahin|is|are|kya)\b")
_PRICE_COMPLAINT_RE = re.compile(
    r"\b(too much|too high|too expensive|too costly|bahut zyada|zyada|mehnga|mahanga|costly|expensive|itna nahi|"
    r"not possible|nahi hoga|nahin hoga|ekkuva|kudaradu|kudharadu|avvadu|avvadhu)\b")
_ASKING_RE = re.compile(r"\b(what about|how much|how many|kitna|kitne|kitni|kya rate|rate kya|entha|enta|enti|evvala)\b")
_RENDU = {"rendu", "rendo"}
_RENDU_BOTH_NEXT = {"kuda", "kooda", "kudaa"}
# A number directly followed by one of these is a duration / clock time, never a price or quantity
# ("paanch minute ruko", "rendu nimishalu aagandi", "do din", "5 baje"); "o clock" is checked as a pair.
_TIME_WORDS = {unicodedata.normalize("NFC", w).replace("़", "").replace("ँ", "ं") for w in (
    "minute minutes minut minat mins min sec secs second seconds hour hours hr hrs ghanta ghante ghanton gante "
    "din dino dinon day days baje bajje oclock nimisham nimishalu nimishallo nimishaalu nimishamlo nimisam "
    "nimishala ganta gantalu gantallo gantalo gantaku roju rojulu rojullo rojulo "
    "मिनट मिनिट घंटे घंटा घंटों दिन दिनों बजे सेकंड "
    "నిమిషం నిమిషాలు నిమిషాల్లో నిమిషంలో గంట గంటలు గంటల్లో రోజు రోజులు రోజుల్లో").split()}
# Trailing particles after a final Hindi "do" (= "give"): "aloo ek kilo do", "ek kilo do na", "do bhai".
_DO_TAIL = {"na", "naa", "bhai", "bhaiya", "ji", "please", "jaldi", "yaar", "?", ","}
# Hindi "do" right after a verb stem is the imperative "give / let" ("rehne do", "taul do", "chhod do", "jaane do",
# "pack kar do"), never the number 2.
_DO_VERB_PREV = {"rehne", "rahne", "chhod", "chod", "jaane", "jane", "hone", "taul", "tol", "dikha", "bata", "pack",
                 "bandh", "baandh", "nikal", "nikaal", "rakh", "bhej", "laga"}


# "aur aloo", "one more", Telugu "inka"/"innoka": asking for more of a product already agreed (a new transaction)
_MORE_WORDS = {"aur", "and", "also", "bhi", "more", "another", "extra", "inka", "inko", "innoka", "marokati", "kuda",
               "kooda", "plus", "+", "&"}
_CHANGE_WORDS = {"change", "chhutta", "chhutte", "chutta", "chutte", "khulla", "khulle", "chillara", "chilara"}
_CHANGE_GLUE = {"for", "of", "ka", "ke", "ki", "a", "the", "rs", "rupees", "rupaye", "note", "notes", "ku"}


def _vowel_fold(w: str) -> str:
    """Romanised spelling fold: long vowels written doubled or single ("pachaanve" / "pachanve", "naalugu" / "nalugu")."""
    return re.sub(r"(aa|ee|ii|oo|uu)", lambda m: m.group(0)[0] if m.group(0) != "ee" else "i", w)

_CANCEL_RE = re.compile(
    r"\b(nahi chahiye|nahin chahiye|nahi chahie|leave it|rehne do|rahne do|rehnedo|rehne dijiye|rehne dijie|"
    r"rahne dijiye|rehne de|rahne de|chhod dijiye|chod dijiye|jaane do|jane do|nahi lena|nahin lena|nahi lunga|"
    r"nahi lungi|nahi lenge|let it be|skip it|"
    r"cancel|forget it|chhod do|chod do|chhodo|no thanks|never mind|nevermind|mat do|"
    r"not buying|don t want|dont want|do not want|don t need|"
    # Telugu: "vaddu" (don't want), "akkarledu" / "avasaram ledu" (not needed)
    r"vaddu|vaddhu|vaddandi|akkarledu|akkaraledu|akkarla|avasaram ledu)\b")
_REJECT_RE = re.compile(
    r"\b(no|nahi|nahin|nai|nope|not possible|itna nahi|too much|too high|too expensive|"
    r"too costly|bahut zyada|zyada|mehnga|mahanga|costly|expensive|nahi hoga|nahin hoga|"
    # Telugu: "kaadu" (no / not so), "ledu"/"levu" (no), "ekkuva" (too much), "kudaradu"/"avvadu" (not possible)
    r"kaadu|kadu|ledu|levu|ekkuva|chala ekkuva|kudaradu|kudharadu|kudaledu|avvadu|avvadhu)\b")
_STRONG_RE = re.compile(
    r"\b(okay|ok|okey|theek hai|thik hai|theek|thik|done|deal|agreed|fine|pakka|alright|all right|sahi hai|"
    # Telugu "sare"/"sari"/"saru"/"alage" (okay, fine)
    r"sare|sari|saru|alage|alaage)\b")
_WEAK_RE = re.compile(
    r"\b(haan|han|haa|yes|yeah|sure|chalo|chalega|le lo|lelo|de do|dedo|manzoor|"
    # Telugu "avunu" (yes), "teesukunta(nu)" (I'll take it), "istanu" (I'll give it)
    r"avunu|teesukunta|teesukuntanu|tiskunta|tiskuntanu|thisukunta|istanu|isthanu|istha|ista|"
    # "pack it", "de dijiye", Telugu "kattandi" (pack it)
    r"pack it|pack kar do|de dijiye|de dijie|kattandi|kattu)\b")
_NOT_ACCEPT_RE = re.compile(r"\bnot (okay|ok|okey|fine|done|agreed|alright|all right|acceptable)\b")
_DEFER_RE = re.compile(r"\b(not now|baad mein|baad me|baad main|later|abhi nahi|abhi nahin)\b")
_CONFIRM_RE = re.compile(
    r"\b(yes record it|yes record|record it|haan likh lo|han likh lo|likh lo|likh do)\b")

_OOS_RE = re.compile(
    r"\b(not available|unavailable|out of stock|no stock|not in stock|stock nahi|stock nahin|stock khatam|"
    r"stock finish|khatam ho gaya|khatam ho gayi|khatam hai|khatam|finished|nahi hai|nahin hai|nai hai|"
    r"nahi milega|nahi milegi|available nahi|available nahin|"
    # Telugu: "stock ledu", "ayipoyindi" (it's finished), "dorakadu" (not to be had)
    r"stock ledu|stock levu|ayipoyindi|aipoyindi|ayipoyayi|aipoyayi|dorakadu|dorakavu|available ledu)\b")
# ``_OOS_RE`` alone ("nahi hai", "nahi milega", "khatam", "finished") is a stock-out only from the shopkeeper before any
# offer and without price/discount words; afterwards it refuses a discount ("discount nahi hai", "usse kam nahi
# milega"). Explicit stock phrases below are a stock-out even once prices are on the table.
_OOS_STOCK_RE = re.compile(
    r"\b(out of stock|no stock|not in stock|stock nahi|stock nahin|stock khatam|stock finish|stock ledu|stock levu|"
    r"khatam ho gaya|khatam ho gayi|maal nahi|maal nahin|maal khatam|nahi hai abhi stock|nahin hai abhi stock|"
    r"sold out|ayipoyindi|aipoyindi|ayipoyayi|aipoyayi|dorakadu|dorakavu)\b")
# "Available" phrases: a stock-out unless the turn is about the price ("discount not available").
_OOS_AVAIL_RE = re.compile(
    r"\b(not available|unavailable|available nahi|available nahin|available ledu|we don t have|we dont have|"
    r"we do not have)\b")
_PRICE_CTX_RE = re.compile(
    r"\b(kam|kum|discount|rate|price|daam|dam|bhav|bhaav|usse|isse|isase|usase|ekkuva|takkuva|thakkuva|"
    r"tagginchu\w*|thagginchu\w*|last price|lowest|final price|cheaper|less|rupees|rupaye|rs)\b")
# Telugu "ledu"/"levu" alone: "not available" only from the shopkeeper before any price was stated (see analyse).
_OOS_WEAK_RE = re.compile(r"\b(ledu|levu)\b")
_LEAVE_RE = re.compile(
    r"\b(bye|goodbye|chalta hu|chalta hun|chalta hoon|chalti hu|chalti hoon|i will go|i ll go|i am leaving|"
    r"i m leaving|going now|ja raha|jaa raha|ja rahi|jaa rahi|kahin aur|kahi aur|dusri dukan|other shop|"
    r"another shop|elsewhere|"
    # Telugu: "veltanu" (I'm going), "vere shop/kottu/dukanam" (another shop)
    r"veltanu|velthanu|veltunna|velthunna|vellostanu|vellosta|vere shop|vere kottu|vere dukanam|vere dukan)\b")
_DISC_RE = re.compile(
    r"\b(discount|thoda kam|kuch kam|kam kar|kam do|rate kam|price kam|bargain|reduce|cheaper|sasta|"
    r"chhoot|chhut|a little less|bit less|little less|ghatao|less karo|"
    # Telugu: "takkuva" (less), "tagginchandi" (reduce it)
    r"takkuva|thakkuva|tagginchandi|thagginchandi|taggistara|thaggistara|tagginchu|konchem takkuva)\b")
_CORR_RE = re.compile(
    r"\b(sorry|oops|my bad|galti|i mean|no wait|wait no|correction|matlab|maaf|nahi nahi|actually)\b")
# "Wait, 40 now" / "ruko, ab 40" / "aagandi, ippudu 40": a revision cue. With no product named it never guesses: the
# price applies only if exactly one product is under discussion (see analyse).
_WAIT_RE = re.compile(
    r"\b(wait|hold on|one sec|one second|ek second|ruko|rukiye|rukie|ruk jao|thahro|"
    r"aagandi|agandi|aagandee|aagu|aapandi|"
    # "the rate went up": "naya rate", "rate badh gaya", "new price", Telugu "kotha rate"
    r"naya rate|nayi rate|naya bhav|rate badh gaya|rate badha|new rate|new price|kotha rate|kottha rate|kotha dhara)\b")
_EARLIER_RE = re.compile(r"\b(earlier|previous|previously|pehle|pichle|pichhle|pehla|last time)\b")
_DEMO_RE = re.compile(
    r"\b((that|this|those|these) ones?|(woh|wo|yeh|ye|wahi|vo|vah|yah) (wala|wali|wale)|same one|wahi)\b")
_STOP = frozenset("""for of kar karo kardo do de dena dedo dijiye chahiye chahie chaiye please only at in mein me ka ki ke
se to and aur also the a an rs rupees rupee rupaye is hai it that this ok okay bhi hi total each per pe lagega lagenge
wala wali will would be make kitna how much or ya then tak kuch more extra less but so are was were hain hoon ho
yes no haan han nahi nahin na not too very just now abhi baad later one two
ivvandi ivvu ivva kavali kaavali andi ku entha enta istara istava cheyandi kosam leda choppuna chopuna""".split())
_OR_WORDS = ("or", "ya", "leda", "ledha")
# Devanagari (minus the dandas and digits) and Telugu (minus digits) words are tokens too.
_TOKEN_RE = re.compile(r"[0-9]+(?:\.[0-9]+)?|[a-z]+|[ऀ-ॣॱ-ॿ]+|[ఀ-౥౰-౿]+|[?/,&+]")
_NATIVE_DIGITS = str.maketrans({**{chr(0x966 + i): str(i) for i in range(10)},
                                **{chr(0xC66 + i): str(i) for i in range(10)}})


def _fold(s: str) -> str:
    """NFC, then drop the Devanagari nukta and fold chandrabindu into anusvara (ज़ = ज, पाँच = पांच)."""
    return unicodedata.normalize("NFC", s).replace("़", "").replace("ँ", "ं")


_DEVANAGARI_NUMS = (
    "एक दो तीन चार पांच छह सात आठ नौ दस ग्यारह बारह तेरह चौदह पंद्रह सोलह सत्रह अठारह उन्नीस बीस "
    "इक्कीस बाईस तेईस चौबीस पच्चीस छब्बीस सत्ताईस अट्ठाईस उनतीस तीस इकतीस बत्तीस तैंतीस चौंतीस पैंतीस छत्तीस सैंतीस "
    "अड़तीस उनतालीस चालीस इकतालीस बयालीस तैंतालीस चवालीस पैंतालीस छियालीस सैंतालीस अड़तालीस उनचास पचास "
    "इक्यावन बावन तिरपन चौवन पचपन छप्पन सत्तावन अट्ठावन उनसठ साठ इकसठ बासठ तिरसठ चौंसठ पैंसठ छियासठ सड़सठ "
    "अड़सठ उनहत्तर सत्तर इकहत्तर बहत्तर तिहत्तर चौहत्तर पचहत्तर छिहत्तर सतहत्तर अठहत्तर उन्यासी अस्सी इक्यासी "
    "बयासी तिरासी चौरासी पचासी छियासी सत्तासी अट्ठासी नवासी नब्बे इक्यानवे बानवे तिरानवे चौरानवे पचानवे छियानवे "
    "सत्तानवे अट्ठानवे निन्यानवे").split()
_TELUGU_NUMS = {
    "ఒకటి": "okati", "ఒక": "oka", "ఒక్క": "okka", "రెండు": "rendu", "మూడు": "moodu", "నాలుగు": "naalugu",
    "ఐదు": "aidu", "అయిదు": "aidu", "ఆరు": "aaru", "ఏడు": "edu", "ఎనిమిది": "enimidi", "తొమ్మిది": "tommidi",
    "పది": "padi", "పదకొండు": "padakondu", "పన్నెండు": "pannendu", "పదమూడు": "padamoodu", "పద్నాలుగు": "padnalugu",
    "పదిహేను": "padihenu", "పదహారు": "padaharu", "పదిహేడు": "padihedu", "పద్దెనిమిది": "paddenimidi",
    "పందొమ్మిది": "pandommidi", "ఇరవై": "iravai", "ముప్పై": "muppai", "నలభై": "nalabhai", "యాభై": "yabhai",
    "అరవై": "aravai", "డెబ్బై": "debbai", "ఎనభై": "enabhai", "తొంభై": "tombhai", "వంద": "vanda", "నూరు": "nooru",
    "వందలు": "vandalu", "వందల": "vandala", "నూట": "nuta", "మున్నూరు": "munnooru", "నన్నూరు": "nannooru",
    "ఐనూరు": "ainooru",
    # common alternative spellings
    "డెబ్భై": "debbai", "డెబ్బయి": "debbai", "తొంబై": "tombhai", "తొంభయి": "tombhai", "ఎనబై": "enabhai",
    "నలబై": "nalabhai", "ముప్పయి": "muppai", "ఇరవయి": "iravai", "యాబై": "yabhai", "అరవయి": "aravai",
    "నాల్గు": "naalugu",
}
_NATIVE_WORDS = {
    # Hindi (Devanagari)
    "सौ": "sau", "है": "hai", "हैं": "hain", "नहीं": "nahi", "नही": "nahi", "हां": "haan", "ठीक": "theek",
    "चलेगा": "chalega", "चलो": "chalo", "किलो": "kilo", "केजी": "kg", "ग्राम": "gram", "लीटर": "litre", "पैकेट": "packet",
    "दर्जन": "darjan", "रुपये": "rupaye", "रुपए": "rupaye", "रुपया": "rupaya", "रु": "rs", "में": "mein",
    "का": "ka", "की": "ki", "के": "ke", "कम": "kam", "करो": "karo", "कर": "kar", "थोड़ा": "thoda", "दीजिए": "dijiye",
    "दीजिये": "dijiye", "चाहिए": "chahiye", "चाहिये": "chahiye", "डील": "deal", "ओके": "ok", "डन": "done",
    "बहुत": "bahut", "ज़्यादा": "zyada", "ज्यादा": "zyada", "महंगा": "mehnga", "स्टॉक": "stock", "खत्म": "khatam",
    "ख़त्म": "khatam", "बाय": "bye", "चलता": "chalta", "हूं": "hu", "हूँ": "hu", "आधा": "aadha", "डेढ़": "dedh",
    "ढाई": "dhai", "साढ़े": "saade", "साढे": "saade", "मत": "mat", "दे": "de", "दो": "do", "या": "ya", "पक्का": "pakka", "रहने": "rehne", "भैया": "bhaiya",
    "जी": "ji", "और": "aur", "लो": "lo", "ले": "le", "सस्ता": "sasta", "मिलेगा": "milega", "कहीं": "kahin",
    "जा": "ja", "रहा": "raha", "प्रति": "per", "रुको": "ruko", "रुकिए": "rukiye", "रुकिये": "rukiye", "अब": "ab",
    "पाव": "paav", "तौल": "taul", "तोल": "taul", "छोड़ो": "chhodo", "छोड़": "chhod", "लेना": "lena",
    "लूंगा": "lunga", "लूंगी": "lungi", "लेंगे": "lenge", "सही": "sahi", "लिटर": "litre", "किग्रा": "kg", "ट्रे": "tray",
    "जाने": "jaane", "पैक": "pack", "पॅकेट": "packet",
    # Telugu
    "సరే": "sare", "సరి": "sari", "ఓకే": "ok", "ఓకె": "ok", "డీల్": "deal", "డన్": "done", "కిలో": "kilo",
    "కిలోలు": "kilolu", "కిలోల": "kilola", "కేజీ": "kg", "కేజీలు": "kg", "గ్రాములు": "gram", "గ్రాము": "gram",
    "గ్రాముల": "gram", "లీటర్": "litre", "లీటరు": "litre", "లీటర్లు": "litre", "ప్యాకెట్": "packet",
    "ప్యాకెట్లు": "packet", "డజను": "dozen", "డజన్": "dozen", "రూపాయలు": "rupayalu", "రూపాయి": "rupayi",
    "రూపాయల": "rupayala", "రూ": "rs", "లేదు": "ledu", "లేవు": "levu", "కాదు": "kaadu", "వద్దు": "vaddu",
    "ఎక్కువ": "ekkuva", "తక్కువ": "takkuva", "చాలా": "chala", "అయిపోయింది": "ayipoyindi", "అయిపోయాయి": "ayipoyayi",
    "స్టాక్": "stock", "అర": "ara", "పావు": "pavu", "అండి": "andi", "ఇవ్వండి": "ivvandi", "కి": "ki", "కు": "ku",
    "తీసుకుంటాను": "teesukuntanu", "తీసుకుంటా": "teesukunta", "అవును": "avunu", "వెళ్తాను": "veltanu",
    "వెళ్తున్నా": "veltunna", "వేరే": "vere", "షాప్": "shop", "కొట్టు": "kottu", "ఇస్తాను": "istanu",
    "ఇస్తా": "ista", "లేదా": "leda", "అలాగే": "alage", "కావాలి": "kavali", "తగ్గించండి": "tagginchandi",
    "కుదరదు": "kudaradu", "అవ్వదు": "avvadu", "దొరకదు": "dorakadu", "ఎంత": "entha", "కిలోకి": "kilo ki",
    "చొప్పున": "choppuna", "ఆగండి": "aagandi", "ఆగు": "aagu", "ఇప్పుడు": "ippudu",
    "కట్టండి": "kattandi", "కట్టు": "kattu", "ట్రే": "tray", "ట్రేలు": "trays",
    "రెండూ": "rendu_both", "రెండింటికీ": "rendintiki", "రెండింటికి": "rendintiki", "అన్నీ": "anni", "అన్నిటికీ": "annitiki",
    "కలిపి": "kalipi", "కూడా": "kuda",
    # Hindi "both / all / together"
    "दोनों": "dono", "दोनो": "dono", "तीनों": "teeno", "सब": "sab", "सभी": "sabhi", "मिलाकर": "milakar",
    "मिलाके": "milake",
}


def _native_table() -> dict[str, str]:
    rev: dict[int, str] = {}
    for w, v in _HI.items():
        rev.setdefault(v, w)  # first (canonical) romanisation of each value
    out = {_fold(w): rev[i + 1] for i, w in enumerate(_DEVANAGARI_NUMS)}
    out.update({_fold("छः"): "chhe", _fold("छ"): "chhe", _fold("पाँच"): "paanch"})
    # common alternative spellings (single vs double consonant) of Devanagari number words
    out.update({_fold(k): v for k, v in {"अठासी": "athasi", "अठाईस": "athais", "अठावन": "athavan", "अठहत्तर": "athattar",
                                          "उनासी": "unasi", "चौसठ": "chausath", "अड़तालिस": "adtalis"}.items()})
    out.update({_fold(k): v for k, v in _TELUGU_NUMS.items()})
    # fused Telugu tens+ones in script ("యాభైఐదు")
    tens = {k: v for k, v in _TELUGU_NUMS.items() if v in _TE_TENS}
    ones = {k: v for k, v in _TELUGU_NUMS.items() if v in _TE_ONES and v not in _TE_ONE_ARTICLE}
    for tk, tv in tens.items():
        for ok_, ov in ones.items():
            out[_fold(tk + ok_)] = f"{tv} {ov}"
    out.update({_fold(k): v for k, v in _NATIVE_WORDS.items()})
    return out


_NATIVE = _native_table()


def _num_canon_table() -> dict[str, str]:
    """Vowel-folded spelling -> a canonical romanised Hindi/Telugu number word, for spellings the tables lack
    ("pachaanve" -> 95, "nalgu" -> 4). Folded forms that are ordinary words ("sath" = with, "noru" = mouth, "tin") are
    excluded, and so is any fold shared by two different values."""
    vals: dict[str, set[int]] = {}
    canon: dict[str, str] = {}
    for tab in (_HI, _TE_ONES, _TE_SMALL, _TE_HUNDRED):
        for w, v in tab.items():
            f = _vowel_fold(w)
            vals.setdefault(f, set()).add(v)
            canon.setdefault(f, w)
    block = {"sat", "sath", "tin", "idu", "noru", "modu"}
    return {f: w for f, w in canon.items() if len(vals[f]) == 1 and f not in block}


_NUM_CANON = _num_canon_table()
_NUM_KNOWN = set(_HI) | _TE_WORDS | set(_EN_ONES) | set(_EN_TENS) | set(_UNITS) | set(_FRACTIONS) | {"sau", "hundred"}


def _canon_num(w: str) -> str:
    if w in _NUM_KNOWN or not w.isascii() or not w.isalpha():
        return w
    return _NUM_CANON.get(_vowel_fold(w), w)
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
    dist: bool = False  # a repeated number before a unit ("aadha aadha kilo"): that quantity of EACH product


def _normalise(text: str) -> list[str]:
    s = _fold(text).lower().replace("₹", " rs ").translate(_NATIVE_DIGITS)
    s = re.sub(r"(?<=[0-9]),(?=[0-9]{3}(?![0-9]))", "", s)
    s = re.sub(r"(?<=[0-9])\s*[-\u2013]\s*(?=[0-9])", " or ", s)
    s = s.replace("-", " ").replace("–", " ")
    out: list[str] = []
    for w in _TOKEN_RE.findall(s):
        if w[0] >= "\u0900":  # Devanagari / Telugu word: map known words onto the romanised lexicon
            r = _NATIVE.get(w)
            if r is None and w.endswith("లు") and _NATIVE.get(w[:-2]) in _UNITS:
                r = _NATIVE[w[:-2]]  # Telugu plural of a unit word
            out.extend(r.split() if r else [w])
        else:
            out.append(w)
    return out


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
            elif last == "ones" and j == i + 1 and v >= 10:
                val = val * 100 + v  # Indian English price: "one fifteen" = 115
                last = "teen"
            else:
                break
        elif w in _EN_TENS:
            if last in ("start", "hundred"):
                val += _EN_TENS[w]
                last = "tens"
            elif last == "ones" and j == i + 1:
                val = val * 100 + _EN_TENS[w]  # "one forty" = 140, "two eighty" = 280, "six twenty five" = 625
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


def _te_small(raw: list[str], i: int):
    n = len(raw)
    w = raw[i]
    if w in _TE_TENS:
        if i + 1 < n and raw[i + 1] in _TE_ONES and raw[i + 1] not in _TE_ONE_ARTICLE:
            return _TE_TENS[w] + _TE_ONES[raw[i + 1]], i + 2  # "yabhai aidu" = 55
        return _TE_TENS[w], i + 1
    if w in _TE_SMALL:
        return _TE_SMALL[w], i + 1
    if w in _TE_ONES:
        return _TE_ONES[w], i + 1
    return None


def _parse_te(raw: list[str], i: int):
    """Telugu number words (romanised): 1-99 incl. fused/split tens+ones, hundreds ("vanda", "rendu vandalu",
    "nuta yabhai" = 150, "rendu vandala yabhai" = 250)."""
    n = len(raw)
    w = raw[i]
    if w not in _TE_WORDS:
        return None
    nxt = raw[i + 1] if i + 1 < n else ""
    if w in _TE_ONE_ARTICLE and not (nxt in _UNITS or nxt in _TE_HUNDRED or nxt in _TE_HUNDREDS_PL):
        return None  # "oka nimisham" (one minute) / "oka mata" is not the number 1
    val = None
    if w in _TE_HUNDRED:
        val, j = _TE_HUNDRED[w], i + 1
    elif w in _TE_HUNDRED_PREFIX:
        rest = _te_small(raw, i + 1) if i + 1 < n else None
        return (100 + rest[0], rest[1]) if rest else None
    elif w in _TE_ONES and (nxt in _TE_HUNDREDS_PL or (nxt in ("vanda", "vandha") and _TE_ONES[w] == 1)):
        val, j = _TE_ONES[w] * 100, i + 2
    if val is not None:
        rest = _te_small(raw, j) if j < n else None
        if rest and not (raw[j] in _TE_ONE_ARTICLE):
            return val + rest[0], rest[1]
        return val, j
    if w in _TE_HUNDREDS_PL:
        return None
    return _te_small(raw, i)


def _merge_numbers(raw: list[str]) -> list[_Tok]:
    raw = [_canon_num(w) for w in raw]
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
        if w in _FRACTIONS and i + 1 < n and raw[i + 1] == "sau" and _FRACTIONS[w] > 1:
            out.append(_Tok(f"{w} sau", _FRACTIONS[w] * 100))  # "dedh sau" = 150, "dhai sau" = 250
            i += 2
            continue
        if w in _PAAV and i + 1 < n and raw[i + 1] in _UNITS:
            out.append(_Tok(w, Fraction(1, 4), True))  # "paav kilo" = a quarter kilo
            i += 1
            continue
        if w in _FRACTIONS:
            out.append(_Tok(w, _FRACTIONS[w], True))
            i += 1
            continue
        if w in _SAADE and i + 1 < n:
            res = _parse_en(raw, i + 1) or _parse_hi(raw, i + 1)
            if res:  # "saade teen sau" = 350, "saade teen kilo" = 3.5 kilo
                val, j = res
                if raw[j - 1] == "sau" and val % 100 == 0:
                    v = Fraction(val + 50)
                elif j < n and raw[j] == "sau":
                    v, j = (Fraction(val) + Fraction(1, 2)) * 100, j + 1
                else:
                    v = Fraction(val) + Fraction(1, 2)
                out.append(_Tok(" ".join(raw[i:j]), v))
                i = j
                continue
        if w in _AMBIG_NUM and (
                (w == "do" and i > 0 and (raw[i - 1] in _QTY_FIRST_EXCLUDE or raw[i - 1] in _DO_VERB_PREV))
                # a final "do" with no unit/price word after it is the verb "give" ("aloo ek kilo do")
                or (w == "do" and i > 0 and all(x in _DO_TAIL for x in raw[i + 1:]))
                or (i > 0 and raw[i - 1] in _ENG_PREV)
                or (i + 1 < n and raw[i + 1] in _ENG_NEXT)):
            out.append(_Tok(w))
            i += 1
            continue
        res = _parse_en(raw, i) or _parse_hi(raw, i) or _parse_te(raw, i)
        if res:
            val, j = res
            out.append(_Tok(" ".join(raw[i:j]), Fraction(val)))
            i = j
            continue
        out.append(_Tok(w))
        i += 1
    # a number followed by a time word is a duration / clock time: neither price nor quantity
    for k in range(len(out) - 1):
        nx = out[k + 1]
        if out[k].val is not None and nx.val is None and (
                nx.text in _TIME_WORDS
                or (nx.text == "o" and k + 2 < len(out) and out[k + 2].text == "clock")):
            out[k] = _Tok(out[k].text)
    # a number said twice before a unit is distributive: "aadha aadha kilo aloo aur pyaaz" = half a kilo of each,
    # "ek ek kilo", "do do packet". The pair becomes one quantity marked ``dist``.
    k = 0
    while k + 2 < len(out):
        a, b = out[k], out[k + 1]
        if (a.val is not None and b.val is not None and a.text == b.text and a.val == b.val
                and out[k + 2].val is None and out[k + 2].text in _UNITS):
            out[k:k + 2] = [_Tok(b.text, b.val, b.qty_only, True)]
        k += 1
    return out


# --------------------------------------------------------------------------- #
# Product matching
# --------------------------------------------------------------------------- #
def _word_eq(t: str, a: str) -> bool:
    if t == a or t == a + "s" or t == a + "es" or t == a + "lu" or t == a + "లు":  # English and Telugu plurals
        return True
    return a.endswith("y") and t == a[:-1] + "ies"


@dataclass
class _Entry:
    item: CatalogueItem
    words: list[str]


# Telugu (romanised + script) names for the seeded Kirana products, keyed by an English alias the catalogue item
# already has. Added only to an item that has that alias, so nothing matches a product the shop lacks.
# Hindi (Devanagari) product names are NOT added here: they belong in the catalogue aliases (sd.products.aliases);
# Devanagari numbers, units and accept/reject words ARE understood (``_NATIVE``).
_EXTRA_ALIASES: dict[str, list[str]] = {
    "potato": ["bangala dumpa", "bangaladumpa", "alugadda", "aalugadda", "alu gadda",
               "బంగాళాదుంప", "బంగాళదుంప", "బంగాళా దుంప", "ఆలుగడ్డ"],
    "onion": ["ullipaya", "ullipaaya", "ulligadda", "ullipayalu", "ఉల్లిపాయ", "ఉల్లిగడ్డ"],
    "tomato": ["tamata", "tamaata", "tamatalu", "టమాటా", "టమాట", "టొమాటో"],
    "ginger": ["allam", "అల్లం"],
    "garlic": ["vellulli", "vellulli payalu", "వెల్లుల్లి"],
    "chilli": ["pachimirchi", "pachi mirchi", "pachimirapakaya", "mirapakaya", "పచ్చిమిర్చి", "మిరపకాయ"],
    "coriander": ["kothimeera", "kottimeera", "kotthimeera", "కొత్తిమీర"],
    "banana": ["aratipandu", "arati pandu", "aratipandlu", "arati pandlu", "అరటిపండు", "అరటి పండు", "అరటిపండ్లు"],
    "apple": ["ఆపిల్"],
    "rice": ["biyyam", "బియ్యం"],
    "atta": ["godhuma pindi", "godhumapindi", "గోధుమ పిండి", "గోధుమపిండి"],
    "toor dal": ["kandi pappu", "kandipappu", "pappu", "కందిపప్పు", "కంది పప్పు", "పప్పు"],
    "moong dal": ["pesara pappu", "pesarapappu", "పెసరపప్పు", "పెసర పప్పు"],
    "chana dal": ["senaga pappu", "senagapappu", "sanaga pappu", "శనగపప్పు", "శనగ పప్పు"],
    "sunflower oil": ["nune", "nuune", "నూనె"],
    "mustard oil": ["ava nune", "aavala nune", "ఆవ నూనె"],
    "ghee": ["neyyi", "nei", "నెయ్యి"],
    "sugar": ["panchadara", "chakkera", "పంచదార", "చక్కెర"],
    "salt": ["uppu", "ఉప్పు"],
    "turmeric": ["pasupu", "పసుపు"],
    "red chilli powder": ["karam", "kaaram", "karam podi", "కారం"],
    "milk": ["paalu", "palu", "పాలు"],
    "curd": ["perugu", "పెరుగు"],
    "paneer": ["పనీర్"],
    "eggs": ["gudlu", "guddu", "kodi gudlu", "kodiguddu", "గుడ్లు", "గుడ్డు"],
    "tea": ["tea podi", "teapodi", "టీ పొడి"],
    "soap": ["sabbu", "సబ్బు"],
}


def _build_index(catalogue: list[CatalogueItem]) -> list[_Entry]:
    entries: list[_Entry] = []
    for item in catalogue:
        seen: set[tuple[str, ...]] = set()
        names = [item.name] + list(item.aliases or [])
        keys = {" ".join(_normalise(x)) for x in names if isinstance(x, str)}
        for k, extra in _EXTRA_ALIASES.items():
            if k in keys:
                names += extra
        for name in names:
            words = _normalise(name) if isinstance(name, str) else []
            if words and tuple(words) not in seen:
                seen.add(tuple(words))
                entries.append(_Entry(item, words))
    return entries


# Hindi first-person auxiliaries: a one-word "product" right before one is a verb participle ("aata hu", "aata hoon").
_FIRST_PERSON = {"hu", "hun", "hoon", "hoo"}


def _find_products(toks: list[_Tok], index: list[_Entry]):
    """Return [(start, end, item)] non-overlapping, longest-first, in order."""
    cands = []
    for ei, e in enumerate(index):
        k = len(e.words)
        for s in range(len(toks) - k + 1):
            if k == 1 and s + 1 < len(toks) and toks[s + 1].text in _FIRST_PERSON:
                continue  # "aata hu" (I'll come) is a verb, not the product "aata"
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
    revise: bool = False  # "wait" / "ruko" / "aagandi": the speaker is changing something already said
    earlier: bool = False
    demo: bool = False
    unclear: str | None = None  # 'price' | 'quantity'
    oos_weak: bool = False  # Telugu "ledu"/"levu" with no number: out of stock only if no price was stated yet
    oos_soft: bool = False  # "nahi hai"/"nahi milega"/"khatam", no price words: out of stock only before any offer
    oos_any: bool = False  # any generic stock phrase (a customer turn with one is ignored, as before)
    dist: bool = False  # the quantity is "each" (distributive): it applies to every product of the turn without one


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
    dist_at: set[int] = set()  # positions of quantities that are distributive ("ek ek kilo", "1 kg each")
    prices: list[tuple[int, Fraction, bool]] = []
    info = _Info()

    # pass 0: money changed hands, not a price: "change for five hundred", "500 ka chhutta", "vanda ki chillara"
    for i in range(n):
        if toks[i].val is None and toks[i].text in _CHANGE_WORDS:
            for d in (-3, -2, -1, 1, 2, 3):
                k = i + d
                if 0 <= k < n and toks[k].val is not None and all(
                        toks[x].val is None and toks[x].text in _CHANGE_GLUE for x in range(min(i, k) + 1, max(i, k))):
                    used[k] = True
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
        if (j + 1 < n and toks[j].val is None and toks[j].text in _OR_WORDS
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
                    if t.dist or (j + 1 < n and toks[j + 1].val is None and toks[j + 1].text in _DIST_AFTER):
                        dist_at.add(i)
                        if j + 1 < n and toks[j + 1].text in _DIST_AFTER:
                            used[j + 1] = True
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
        prv = toks[i - 1].text if i > 0 and toks[i - 1].val is None else ""
        if (make or nxt in ("kar", "karo", "kardo") or prv in ("all", "sab", "sabhi", "saare", "saaron")) and t.val <= 20:
            # "make it 2", "do kar do", "100 for all three": a count of items, not a price
            qtys.append((i, t.val, None))
        elif (i + 1) in prod_starts and t.val <= 25:
            qtys.append((i, t.val, None))
        elif t.val == 1 and t.text in ("one", "ek", "okati", "okkati"):
            pass  # a bare word "one" is a pronoun / article ("a fresh one came"), never a price of Rs 1
        else:
            prices.append((i, t.val, False))
        used[i] = True

    qtys = [q for q in qtys if q[1] > 0]
    if qtys:
        pos, v, u = max(qtys, key=lambda q: q[0])
        info.qty = (v, u)
        info.dist = pos in dist_at
    prices = [p for p in prices if p[1] > 0]
    if prices:
        _, v, per = max(prices, key=lambda p: p[0])
        info.price, info.per_unit = v, per

    s = " ".join(t.text for t in toks)
    info.corr = bool(_CORR_RE.search(s))
    info.revise = bool(_WAIT_RE.search(s))
    info.earlier = bool(_EARLIER_RE.search(s) and re.search(
        r"\b(was|were|tha|thi|thay|the|not|nahi|nahin|galat|wrong|mistake)\b", s))
    info.discount = bool(_DISC_RE.search(s))
    info.demo = bool(_DEMO_RE.search(s))
    if not re.search(r"[0-9]", s) and info.price is None:
        price_ctx = bool(_PRICE_CTX_RE.search(s))
        if _OOS_STOCK_RE.search(s) or (_OOS_AVAIL_RE.search(s) and not price_ctx):
            info.oos = True
            return info
        # generic "nahi hai" / "nahi milega" / "khatam": decided in analyse (stock-out only before any offer)
        info.oos_soft = bool(_OOS_RE.search(s)) and not price_ctx
        info.oos_any = bool(_OOS_RE.search(s))
    # "skip" alone declines only a product it names ("skip the potatoes"), never "skip the bag" / "skip the receipt"
    if _CANCEL_RE.search(s) or any(
            toks[i].text == "skip" and ((i + 1) in prod_starts or (
                i + 2 < n and toks[i + 1].text in ("the", "those", "these") and (i + 2) in prod_starts))
            for i in range(n)):
        info.cancel = True
        return info
    info.oos_weak = bool(_OOS_WEAK_RE.search(s) and not re.search(r"[0-9]", s) and info.price is None
                         and info.qty is None)
    # "not ok" / "not fine" / "not done" is a refusal, never an acceptance
    s = _NOT_ACCEPT_RE.sub("no", s)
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
    reopened: bool = False  # was AGREED, then a different price was put on the table; not accepted again (yet)
    accept_uid: int | None = None
    revisions: list[dict] = field(default_factory=list)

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


def _ref_unit_price(t: _T) -> Fraction | None:
    """Per-unit price of the latest offer whose unit price is known, else the catalogue list price."""
    for o in reversed(t.offers):
        up = _unit_price(o.price, o.basis, o.oq)
        if up:
            return up
    return Fraction(t.item.price_paise) if t.item.price_paise else None


def _bare_basis(price: int, qty: int | None, ref: Fraction | None, default: str) -> str:
    """Basis of a bare price ("88" after "2 kilo"): with a known quantity other than one unit, the reading (per unit or
    total for the quantity) whose unit price is closer to the reference unit price; otherwise ``default``."""
    if not qty or qty == 1000 or not ref or ref <= 0 or price <= 0:
        return default
    per_unit, total = Fraction(price) / ref, Fraction(price * 1000, qty) / ref
    d_pu, d_tot = max(per_unit, 1 / per_unit), max(total, 1 / total)
    if d_pu == d_tot:
        return default
    return "per_unit" if d_pu < d_tot else "total"


def _same_price(o: _O, price: int, basis: str, qty: int | None) -> bool:
    if o.price == price:
        return True
    a, b = _unit_price(o.price, o.basis, o.oq), _unit_price(price, basis, qty)
    return a is not None and b is not None and a == b


def _standing(t: _T) -> int | None:
    """The latest offer not rejected. Once a counteroffer is refused ("40" / "35?" / "nahi"), the refusing party's own
    earlier offer is what stands again, so a following "ok" accepts it."""
    for k in range(len(t.offers) - 1, -1, -1):
        if not t.offers[k].rejected:
            return k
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
    t.state, t.agreed_idx, t.accept_eff, t.accept_uid = "AGREED", k, eff, uid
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
    # A transaction that was agreed and then reopened by a new price keeps asking for a decision, so the decision proposed
    # for the old terms is refreshed to what is on the table now (never left confirmable at the superseded price).
    needs = t.state == "AGREED" or (
        ended and t.state == "NEGOTIATING" and bool(t.offers or t.qty is not None or (bnd and bnd.offers))
    ) or bool(bnd and bnd.status == "accepted" and t.state == "NEGOTIATING") or (t.reopened and t.state == "NEGOTIATING")
    if t.reopened and t.state == "NEGOTIATING":
        notes.append("price changed after agreement; the new price is not agreed yet")
    revisions = [dict(r) for r in t.revisions]
    if t.state == "AGREED":
        agreement = "agreed"
        if revisions:
            revisions[-1]["accepted_utterance_id"] = t.accept_uid
            if t.accept_eff == "unknown":
                # a revised price must be accepted by the customer explicitly; an unidentified voice is not enough
                agreement = "revised_unaccepted"
                notes.append("the revised price was accepted by an unidentified speaker; confirm it with the customer")
    elif bnd is not None and bnd.status == "accepted" and t.state == "NEGOTIATING":
        agreement = "agreed"  # the bundle total was accepted; only its split per product is unstated
    elif t.reopened and t.state == "NEGOTIATING":
        agreement = "revised_unaccepted"
    else:
        agreement = "not_agreed"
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
        agreement=agreement, revisions=revisions,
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
    last_listed: list[_T] = []  # transactions named in the latest turn that named products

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

    def unpriced(pid: int) -> bool:
        """No price has been said for this product yet in the conversation (and no sale of it was closed)."""
        o = open_for(pid)
        return latest_closed(pid) is None and (o is None or (not o.offers and o.bundle is None))

    def accept_same_turn(src: int, eff: str, uid: int, done: list[_T]) -> None:
        """A bare acceptance of one offer also accepts every other standing offer made in the same turn ``src``: separate
        product prices (AGREED each) and bundle totals (bundle accepted; its products stay NEGOTIATING, split unstated).
        Offers made in other turns are never touched."""
        covered: list[_T] = []
        seen: list[_B] = [m.bundle for m in done if m.bundle is not None]
        for x in txns:
            if x in done or x.state not in _OPEN:
                continue
            if x.bundle is None:
                sx = _standing(x)
                if sx is not None and x.offers[sx].uid == src and _try_accept(x, eff, uid, None, x.offers[sx].basis):
                    covered.append(x)
                continue
            b = x.bundle
            if any(b is y for y in seen):
                continue
            seen.append(b)
            last = b.offers[-1] if b.offers else None
            if b.status == "open" and last is not None and last.uid == src and not last.rejected and _other(last, eff):
                b.status, b.accept_eff = "accepted", eff
                for m in b.members:
                    m.ev(uid)
                    covered.append(m)
        if covered:
            for y in [d for d in done if d.state == "AGREED" or (d.bundle is not None and d.bundle.status == "accepted")] + covered:
                y.note("one acceptance covered several products priced in the same turn")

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

    def withdraw(t: _T, eff: str, uid: int) -> None:
        """The customer takes back an agreement ("rehne do", "vaddu", "leave it" after "ok"): the same transaction is
        cancelled (never a second, separate cancelled line); a decision proposed for it goes back to the owner."""
        t.state, t.cancel_eff, t.cancel_reason = "CANCELLED", eff, "customer_withdrew"
        t.agreed_idx = None
        t.note("customer withdrew after agreeing")
        t.ev(uid)
        if t in touched:
            touched.remove(t)
        touched.append(t)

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
            if info.per_unit:
                basis = "per_unit"
            elif info.qty is not None:
                basis = "total"
            else:  # a bare price: per unit or the total, whichever fits the agreed unit price ("2 kg ... 80 ok ... 45 now")
                basis = _bare_basis(price, t.qty, _ref_unit_price(t), cur.basis)
            if not _same_price(cur, price, basis, t.qty):
                t.revisions.append({"from_price_paise": cur.price, "from_basis": cur.basis, "from_utterance_id": cur.uid,
                                    "to_price_paise": price, "to_basis": basis, "utterance_id": uid, "by": role})
                t.state, t.agreed_idx, t.accept_eff, t.accept_uid = "NEGOTIATING", None, None, None
                t.reopened = True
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

        mentions = _find_products(toks, index)
        ctx_pids = {m[2].product_id for m in mentions} | {x.item.product_id for x in last_listed if x.state in _OPEN}
        if len(ctx_pids) >= 2:
            # Telugu "rendu" = "both" (not the number 2) before "kuda" or right before a price, with 2+ products in context
            for i in range(len(toks) - 1):
                a, b = toks[i], toks[i + 1]
                if a.text in _RENDU and a.val == 2 and (
                        (b.val is None and b.text in _RENDU_BOTH_NEXT)
                        or (b.val is not None and b.val > 25 and not b.qty_only and not _is_unit(toks, i + 2))):
                    toks[i] = _Tok("rendu_both")
        clauses = _split_clauses(toks, mentions)
        infos = [_scan(c.toks, c.prod_starts) for c in clauses]
        # A short acceptance said BEFORE any product is named ("ok, and 1 kg salt", "sare, kani potatoes vaddu", "theek hai,
        # lekin pyaaz nahi chahiye", "okay, but no potatoes") accepts the standing offers of products NOT named in the
        # turn; a named product with a bare "no" and no number is declined.
        # Never an acceptance: a lead that is itself a question ("is that ok? and 1 kg salt"), a negated one ("not ok, and
        # salt"), a price complaint before the products ("ok but too costly, 1 kg salt"), or a turn that asks about the
        # products rather than ordering them ("okay, and what about rice?", "ok, and rice?").
        pre = toks[:mentions[0][0]] if mentions else []
        lead_toks = []
        for x in pre:
            if x.val is None and x.text in _LEAD_STOP:
                break
            lead_toks.append(x)
        lead = " ".join(x.text for x in lead_toks)
        after_lead = " ".join(x.text for x in pre[len(lead_toks):])
        lead_accept = (0 < len(lead_toks) <= 4 and all(x.val is None for x in lead_toks)
                       and max(_last_pos(_STRONG_RE, lead), _last_pos(_WEAK_RE, lead)) > _last_pos(_REJECT_RE, lead)
                       and not (len(pre) > len(lead_toks) and pre[len(lead_toks)].text == "?")
                       and not _LEAD_NEG_RE.search(lead) and not _PRICE_COMPLAINT_RE.search(after_lead)
                       and not _ASKING_RE.search(joined)
                       and not (joined.rstrip().endswith("?") and all(
                           i.qty is None and i.price is None for c, i in zip(clauses, infos) if c.item is not None)))
        if lead_accept:
            for k, c in enumerate(clauses):
                i = infos[k]
                if (c.item is not None and i.reject and not i.accept and i.price is None and i.qty is None
                        and i.unclear is None):
                    i.cancel, i.reject = True, False
        role = _role(u)
        words = {x.text for x in toks if x.val is None}
        shared_cue = words & _SHARED_ANY

        # ONE per-unit price for several products, no product named ("both 45 a kilo", "dono 40 kilo", "35 each"): that
        # price is offered for each product named together in the latest product turn (or, failing that, each open
        # product). "Both" needs exactly two such products; with a different number nothing is guessed.
        if (len(clauses) == 1 and clauses[0].item is None and shared_cue and infos[0].price is not None
                and infos[0].per_unit and infos[0].qty is None and infos[0].unclear is None and not infos[0].demo
                and not infos[0].cancel and not infos[0].oos and not _unknown_product(clauses[0].toks)):
            # "each"/"choppuna" alone only spreads over products named together; "both"/"all" may mean the open ones
            pools = (last_listed,) if shared_cue <= _SHARED_EACH else (last_listed, txns)
            cand: list[_T] = []
            for pool in pools:
                cand = []
                for x in pool:
                    if x.state in _OPEN and x.bundle is None and all(y.item.product_id != x.item.product_id for y in cand):
                        cand.append(x)
                if len(cand) >= 2:
                    break
            if len(cand) >= 2 and shared_cue <= _SHARED_TWO and len(cand) != 2:
                # "both" with three products under discussion: which two is not guessed
                unresolved.append({"utterance_id": uid, "text": text[:120], "price_paise": _paise(infos[0].price),
                                   "reason": "one price for 'both' but more than two products are under discussion"})
                continue
            if len(cand) >= 2:
                clauses = [_Clause(clauses[0].toks, x.item, set()) for x in cand]
                infos = [replace(infos[0]) for _ in cand]
                for x in cand:
                    x.note("one per-unit price was said for several products")

        # one distributive quantity ("aadha aadha kilo aloo aur pyaaz", "1 kg each of X and Y", "ara kilo choppuna")
        # applies to every product of the turn that has no quantity of its own
        pks = [k for k, c in enumerate(clauses) if c.item is not None]
        dks = [k for k in pks if infos[k].dist and infos[k].qty is not None]
        dist_k: set[int] = set()
        if len(dks) == 1 and len({clauses[k].item.product_id for k in pks}) >= 2:
            for k in pks:
                if infos[k].qty is None:
                    infos[k].qty = infos[dks[0]].qty
                    dist_k.add(k)
            if dist_k:
                dist_k.add(dks[0])

        # a single bare total price in the turn after several products were named together, before any of them had a
        # price ("two packets of milk and one bread" ... "hundred"), is one price for all of them: a bundle, never a
        # price for the last product alone. A per-unit price ("50 a kilo") or a named product keeps the usual rules.
        if (len(clauses) == 1 and clauses[0].item is None and infos[0].price is not None and not infos[0].per_unit
                and infos[0].qty is None and infos[0].unclear is None and not infos[0].demo and not infos[0].cancel
                and not infos[0].oos and not _unknown_product(clauses[0].toks)
                and len({x.item.product_id for x in last_listed}) >= 2
                and all(x.state in _OPEN and not x.offers and x.bundle is None for x in last_listed)
                and not (role != "shopkeeper" and _LEAVE_RE.search(joined))):
            bd = _B(members=list(last_listed))
            bd.offers.append(_O(role, eff, _paise(infos[0].price), "total", uid, None))
            for x in bd.members:
                x.bundle = bd
                x.ev(uid)
                if x.state == "PENDING":
                    x.state = "NEGOTIATING"
                if x in touched:
                    touched.remove(x)
                touched.append(x)
            last_decisive = eff
            last_listed = []
            continue

        # explicit walk-away by the customer cancels everything still open
        if (role != "shopkeeper" and _LEAVE_RE.search(joined) and not any(i.accept for i in infos)):
            opened = [x for x in txns if x.state in _OPEN]
            for x in opened:
                cancel(x, eff, "customer_left", "customer left without completing", uid)
            if opened:
                last_decisive = eff
                continue

        # Several products in one turn. Products named without a price of their own, followed by a product WITH a total
        # price, share that price: a bundle ("1 kg potatoes and 2 kg onions for 150"; "milk aur bread together 100, eggs
        # 48" = milk+bread for 100, eggs 48). No per-product split is invented. With a per-unit price and "both"/"each"/
        # "dono"/"rendu kuda" ("ginger and garlic, both 200 per kilo") the per-unit price applies to each of them.
        groups: list[tuple[list[int], int]] = []  # (clause indices, bundle total in paise)
        grp_of: dict[int, int] = {}
        pcs = [k for k, c in enumerate(clauses) if c.item is not None]
        if len({clauses[k].item.product_id for k in pcs}) >= 2:
            allp = [k for k, i in enumerate(infos) if i.price is not None]
            run: list[int] = []
            for k in pcs:
                i = infos[k]
                if i.price is None:
                    run.append(k)
                    continue
                if run and i.unclear is None:
                    if i.per_unit:
                        if shared_cue:
                            for r in run:
                                infos[r].price, infos[r].per_unit = i.price, True
                                note_t = open_for(clauses[r].item.product_id)
                                if note_t is not None:
                                    note_t.note("one per-unit price was said for several products")
                    elif (allp == [k] and k == pcs[-1]) or (
                            len(allp) >= 2 and all(unpriced(clauses[r].item.product_id) for r in run)):
                        if len({clauses[r].item.product_id for r in run + [k]}) >= 2:
                            for r in run + [k]:
                                grp_of[r] = len(groups)
                            groups.append((run + [k], _paise(i.price)))
                            i.price = None
                run = []
        grp_ts: list[list[_T]] = [[] for _ in groups]
        listed: list[_T] = []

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
                ct = latest_closed(pid) if open_for(pid) is None and k not in grp_of else None
                if (ct is not None and ct.state == "AGREED" and info.cancel and not has_num
                        and eff in ("customer", "unknown")):
                    withdraw(ct, eff, uid)  # "aloo rehne do" after agreeing on aloo
                    last_decisive = eff
                    continue
                if (ct is not None and ct.state == "AGREED" and not has_num and k not in grp_of
                        and not (info.cancel or info.oos or info.reject or info.discount or info.unclear)
                        and not any(x.text in _MORE_WORDS for x in clause.toks)):
                    # the agreed product named again without numbers ("sugar le leta hoon", "onions, pack them"): a
                    # reference to the same sale, never a second (empty) transaction. "aur aloo" / "one more" asks
                    # for more and still opens a new transaction.
                    continue
                if (ct is not None and ct.state == "AGREED" and ct.bundle is None and info.price is not None
                        and info.qty is None and not (info.cancel or info.oos or info.oos_any or info.reject
                                                      or info.unclear or info.discount)):
                    # the agreed product named again with a price and no new quantity ("wait, tomato 40 now"): a revision
                    # of the same sale, not a second one. A different price reopens the agreement (never a silent price
                    # change; it counts only once the other party accepts it); the same price changes nothing.
                    correct(ct, info, eff, role, uid)
                    last_decisive = eff
                    continue
                t = open_for(pid)
                if t is None:
                    counts[pid] = counts.get(pid, 0) + 1
                    t = _T(item=clause.item, key=f"{pid}:{counts[pid]}")
                    txns.append(t)
                if k in grp_of:
                    grp_ts[grp_of[k]].append(t)
                if t not in listed:
                    listed.append(t)
                if k in dist_k:
                    t.note("one quantity was said for several products (each)")
            else:
                t = latest_open()
                if t is None and info.cancel and not has_num and eff in ("customer", "unknown"):
                    # "rehne do" / "vaddu" / "leave it" after an agreement, no product named: withdraws the one agreed
                    # sale under discussion; with several agreed sales it is not guessed (unresolved).
                    agreed_now = [x for x in txns if x.state == "AGREED"]
                    if len(agreed_now) == 1:
                        withdraw(agreed_now[0], eff, uid)
                        last_decisive = eff
                    elif agreed_now:
                        unresolved.append({"utterance_id": uid, "text": text[:120],
                                           "reason": "the customer withdrew but several agreed products are under discussion"})
                    continue
                # A refusal with a new price by a known party when nothing is open any more ("no no, 130 only", "ledu ledu,
                # 140 ey", "nahi bhai, 44 hi lagega" after an "ok") takes back the agreement: the same revision rule
                # applies (one product in context -> reopened; several -> unresolved). An unidentified voice saying
                # "no, 20" is not enough to reopen a sale.
                # The new price must be a plausible restatement of an agreed price (within half to double of it): "no,
                # here is 500" after agreeing 45 is cash offered, not a revision.
                retract = (info.reject and info.price is not None and t is None and eff != "unknown" and any(
                    x.state == "AGREED" and x.agreed_idx is not None
                    and x.offers[x.agreed_idx].price <= 2 * _paise(info.price) <= 4 * x.offers[x.agreed_idx].price
                    for x in txns))
                if has_num and (info.earlier or info.corr or info.revise or retract) and not (
                        info.cancel or info.oos or info.unclear or info.demo or _unknown_product(clause.toks)):
                    # A correction or revision that names no product ("wait, 40 now", "ruko, ab 40", "aagandi, ippudu
                    # 40", "sorry, 58"): it applies only when exactly one product context is plausible (one agreed sale,
                    # or one open negotiation, or one bundle). Several or none: never guessed, recorded as unresolved.
                    ctx: list = []
                    for x in txns:
                        if x.state == "AGREED" or x.state in _OPEN:
                            g = x.bundle if (x.bundle is not None and x.bundle.status != "cancelled") else x
                            if not any(g is y for y in ctx):
                                ctx.append(g)
                    if len(ctx) != 1:
                        rec = {"utterance_id": uid, "text": text[:120],
                               "reason": ("a correction names no product and several products are under discussion"
                                          if ctx else "a correction names no product and no product is under discussion")}
                        if info.qty is not None:
                            rec["qty_milli"] = _round_half_up(info.qty[0] * 1000)
                        if info.price is not None:
                            rec["price_paise"] = _paise(info.price)
                        unresolved.append(rec)
                        continue
                    one = ctx[0]
                    if isinstance(one, _T) and one.state == "AGREED":
                        correct(one, info, eff, role, uid)
                        last_decisive = eff
                        continue
                    if isinstance(one, _B):
                        t = next((m for m in reversed(touched) if m.bundle is one), one.members[-1])
                    else:
                        t = one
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
                was = t.bundle.status
                if bundle_step(t, info, eff, role, uid):
                    last_decisive = eff
                    if (was != "accepted" and t.bundle.status == "accepted" and info.price is None and info.qty is None
                            and len(clauses) == 1):
                        # a bare "ok" also accepts the other offers made in the bundle's turn ("together 100, eggs 48")
                        accept_same_turn(t.bundle.offers[-1].uid, eff, uid, list(t.bundle.members))
                continue

            if (clause.item is not None or has_num or info.accept or info.reject or info.cancel
                    or info.oos or info.unclear or info.discount):
                t.ev(uid)
            acted = False

            if (info.oos_weak and role != "customer" and not t.offers and not (t.bundle and t.bundle.offers)
                    and not info.accept):
                info.oos = True  # "ledu" before any price: the item is not available (afterwards it is a "no")
            if (info.oos_soft and role != "customer" and not t.offers and not (t.bundle and t.bundle.offers)
                    and not info.accept):
                info.oos = True  # "nahi hai" before any price; once offers exist it refuses a discount
            if info.oos_any and role == "customer":
                continue  # "mere paas paise nahi hai": never a stock-out, never a counter move (unchanged)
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

            qty_now = False  # this turn changed the quantity
            if info.qty is not None:
                q, mism = _to_milli(info.qty[0], info.qty[1], t.item.unit)
                if mism:
                    t.unit_mismatch = True
                    t.note(f"quantity unit '{info.qty[1]}' does not match catalogue unit "
                           f"'{t.item.unit}'")
                if q > 0:
                    if t.qty is not None and q != t.qty:
                        t.qty_changed = True
                        qty_now = True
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
                    basis = _bare_basis(price, t.qty, _ref_unit_price(t), t.offers[-1].basis)
                else:
                    basis = _bare_basis(price, t.qty, Fraction(t.item.price_paise or 0),
                                        "total" if t.qty is not None else "per_unit")

            agreed = False
            if info.accept:
                agreed = _try_accept(t, eff, uid, price, basis)
                acted = acted or agreed
                if agreed and clause.item is None and price is None and info.qty is None and len(clauses) == 1:
                    # a bare "ok" after several products were priced in ONE turn accepts each of those offers
                    accept_same_turn(t.offers[t.agreed_idx].uid, eff, uid, [t])
            if not agreed:
                st = _standing(t)
                # "no, two kilo": the "no" corrects the quantity; it does not refuse the price on the table
                if info.reject and st is not None and _other(t.offers[st], eff) and not (qty_now and price is None):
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

        if lead_accept:
            named = {c.item.product_id for c in clauses if c.item is not None}
            rest = [x for x in txns if x.state in _OPEN and x.item.product_id not in named and x.bundle is None
                    and _standing(x) is not None]
            if rest:
                src = max(x.offers[_standing(x)].uid for x in rest)
                accept_same_turn(src, eff, uid, [x for x in txns if x.item.product_id in named])
                last_decisive = eff

        if any(c.item is not None for c in clauses):
            last_listed = listed

        for (_ks, gprice), gts in zip(groups, grp_ts):
            members: list[_T] = []
            for x in gts:
                if x not in members:
                    members.append(x)
            if len(members) >= 2:
                bd = _B(members=members)
                bd.offers.append(_O(role, eff, gprice, "total", uid, None))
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

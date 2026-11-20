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
  * Round 5 (failure categories of blind4 negotiations, dev10, dev11; tests/test_sunday_r5_kirana.py):
    - price: a bare price said WITH a quantity is the total for it unless that reading is implausible (unit price off by
      2x or more from the reference) and the per-unit one is closer ("paanch kilo le rahe ho toh 52"); "total/kul/mottam
      N" after item prices is a sum, ignored; the bill total repeated with no product equal to the sum of the standing
      prices accepts those items (with an acceptance word), otherwise changes nothing; "ninety for two" = 90 for 2.
    - words: Hindi "do" after a price postposition ("50 mein do") or a Devanagari verb/particle ("लगा दो", "दो ना") is
      "give"; Telugu emphatic "-e" numbers and oblique "-la" nouns; durations in years/months; "never mind" followed by a
      new price is not a cancellation; "paav bhar" / "pav kilo" / "pachimirchi pav" / "pav ka 95" (another product under
      discussion, bread not) are a quarter kilo; "pav" alone stays bread.
    - products: one word of a multi-word name refers to the product already in the conversation whose name contains it
      ("mirch" after "lal mirch"), never guessed between two; a product named only in the reason for declining another
      ("... from milk") opens no transaction; the agreed product named again with the same quantity is the same sale.
    - quantities: "rendu rendu", "do do" (no unit) = that many of each product of the latest product turn; a small bare
      number (<= 25) that is a third or less of the reference unit price both per unit and as a total is a count.
    - lifecycle: leading product-less sentences of a turn ("chalo 43. aloo rehne do") are processed as their own move;
      "leave/drop/remove the X" declines X; choosing one product while declining another ("sirf", "matram", "just")
      accepts the chosen product's standing offer; "ivvandi"/"ivvu" accept like "de do"; a "both"/"together" total after
      separate quotes is a bundle; declining one bundle member withdraws the bundle price and leaves the others open
      without a price; the customer may take back a product they withdrew only by accepting again at the agreed terms
      (same transaction, never a second); a customer deferral ("sochta hoon", "let me think", "repu chustanu") ends the
      negotiation unagreed: open priced products ask for a "Not agreed" decision; a product with its own answer in a
      multi-product turn never joins the next product's bundle.
    - voices / ambiguity: a voice with NO speaker role saying a different price or quantity never displaces a known
      party's standing offer (recorded in ``unresolved``; conversation UNCERTAIN); a known role heard with low confidence
      is still an offer, capped as before. A product-less price while the latest product turn listed several open,
      priced products is unresolved unless it repeats exactly one of their standing prices.

  * Round 6 (owner policies; dev12/dev13 failure categories; tests/test_sunday_r6_kirana.py):
    - an unidentified speaker (no speaker role) can never establish acceptance: the product stays NEGOTIATING / "not
      agreed" with a pending decision (``needs_decision``, even while live) and the "yes" is recorded in ``unresolved``;
      a known role heard with low confidence still accepts, capped as before (except a revised price, below);
    - a generic "ok"/"theek hai"/"sare" (no product, no number), or one leading a turn, accepts only the standing offers
      of the products the other party's latest turn addressed; earlier-priced products are never swept in;
    - a price revised after an agreement counts only once an identified CUSTOMER accepts it (or it is the customer's own
      new offer accepted by the shopkeeper); revision history is kept as before;
    - an accepted bundle price withdrawn by dropping a member, an unverified "yes", a cut-off acceptance ("theek...
      nah—"), and a product-less price that cannot be tied to one of several open products each leave the open product(s)
      with a pending "not agreed" decision (``_T.checks``), never an agreement;
    - "[...]" transcript annotations are not speech; after "[phone]" the words up to the next pause are said to someone
      else; "I'll come back" with "other shop" is a deferral, not a walk-away; "X wala uncle" is a person, not an order;
    - prices: an old price said after the new one ("155 now, the 145 was old"), the bill sum after item prices with no
      "total" word, "for 38" with a quantity read like an unmarked price, "52 it is, give five" (count), "N kar do" a
      count only when implausible as a price; numbers "nooti", "ektalis", "three-oh-five", doubled aspirates, "paav N";
      units "gaddi"/"katta" (bunch).

  * Round 6.1 (dev14 failure categories and round-6 QA leftovers; tests/test_sunday_r61_kirana.py):
    - asides: "[talking to someone else]" / "[किसी और से ...]" drops the words up to the next pause (like "[phone]");
      after "[phone ringing]" the words after the first pause are said into the phone and dropped;
    - clauses: a sentence end between two products is the clause boundary ("Salt one kilo, okay. Soap... skip"); a product
      named first and then "skip"/"drop" on its own ("ginger I have at home, skip") declines it;
    - counts: in a turn naming several products a small bare number that cannot be the product's price is a count, read
      before bundles are formed ("సబ్బు రెండు", "sabun 4"); "one"/"ek"/"okati" right after a product and Telugu
      "oka"/"okka" right before one are one of it; "okkati" next to a price is the price of one ("28 ఒక్కటి"); the
      shopkeeper's "<price> tray/packet" for a product whose count is known is the pack price ("Eggs 48 tray");
    - "N mein" is soft-marked like "for N": with a quantity it is per unit when the total reading is implausible;
    - a customer's decline over price followed in the shopkeeper's very next turn by a LOWER price reopens the same
      transaction as an offer only (never agreed without the customer's explicit acceptance; walk-aways are not revived);
    - a quantity said right after a per-unit price was agreed without one completes that single sale;
    - an "[inaudible]" reply by a known party to the other party's standing offer adds a pending-decision check;
    - "pehle wala" / "the earlier one" / "ముందుది" after a revision is not an explicit acceptance of the revised price;
    - a product-less price above Rs 25 that is off by more than 2x (per unit and as the total) from the one open product's
      latest offer is not applied to it (unresolved, pending decision).
    - after the dev15 first-sight score (categories seen there, own test phrasings): products in separate sentences never
      form a bundle and a bundle counter's "de do" accepts no single price; a word connector ("and", "aur") beats a comma
      as the clause boundary and "..." is a pause, not a sentence end; an aside marker that closes a turn ("[दूसरे ग्राहक
      से]") drops the words before it; "(...)" without digits is an annotation; Telugu revision cues ("రేటు మారింది",
      "కొత్త స్టాక్", "ఒక్క నిమిషం"); "nakko" declines; an acceptance verb after "<qty> <unit>" is not an unknown product.

  * Round 8 (guidelines R8.1, AUTHOR_ADDENDUM_R8.md rules 11-18; tests/test_sunday_r8_kirana.py; steps and numbers in
    the round-8 STEPS record):
    - number roles: every number gets a role with evidence (``Analysis.number_roles``: utterance id, exact source text,
      normalised reading, value, role, product); a proposed price is reported as a price only when the engine bound it;
    - quantity corrections ("Aloo 3 kaadu, 4 kilo", "do nahi teen packet", "3 kg not 2") are ``qty_rejected`` and correct
      the same sale in place, never a price or a second sale; a product correction ("Tamata kaadu, ullipaya") opens no
      line for the rejected product; restated agreed terms are the same sale;
    - payment / change ("ye lo 100", "ఇదిగో 300, చిల్లర", "12 wapas"), durations, bulk-condition quantities ("5 kilo
      teesukunte 42"), "paav ka 20", "dedh sau hi do", "one and a half", Telugu dative hundreds, "pack kar do";
    - a "both/together" price after item prices is a bundle; the shopkeeper's product-less new price after the single
      agreement reopens it; a yes said into the phone, an "ok" to a carry-bag question, a decline of "the delivery" /
      "cover" touch no product; a bystander's product takes no terms from the customer;
    - decisions: product only named -> PENDING (rule 11); quantity without a price asks for a decision only when both
      parties committed to the goods (rules 12/13, never a price invented); a live contested price that stalls asks for a
      "Not agreed" decision.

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

__all__ = ["Utt", "CatalogueItem", "Offer", "Txn", "Analysis", "NumberRole", "NUMBER_ROLES", "analyse"]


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


# Round 8 (guidelines R8.1, AUTHOR_ADDENDUM_R8.md section A): the role a number plays in the conversation. Only
# ``unit_price``, ``total_price`` and ``counter`` are prices the engine put on the table; every other role is never an
# offer. ``price_rejected``: a price said only to be withdrawn or negated ("the 145 was old"); ``unclear``: the number
# could not be tied to a role or a product (abstention: it changes nothing).
NUMBER_ROLES = ("qty", "qty_rejected", "unit_price", "total_price", "price_rejected", "counter", "change_due", "payment",
                "time", "other", "unclear")
PRICE_ROLES = frozenset({"unit_price", "total_price", "counter"})


@dataclass
class NumberRole:
    """Evidence for one number said in the conversation (output schema; extraction never mutates records).

    ``text`` is the exact substring of the utterance the number was read from when it can be located (``exact`` True);
    otherwise the source words joined by spaces (``exact`` False). ``norm`` is the normalised (romanised) reading,
    ``value`` its numeric value as a string (a fraction for "dhai" etc.: "5/2"). ``product_id`` is the product whose
    terms the number set (None when it set none). ``reason`` says why the role was chosen."""
    utterance_id: int
    text: str
    norm: str
    value: str
    role: str  # one of NUMBER_ROLES
    product_id: int | None = None
    exact: bool = False
    reason: str = ""


@dataclass
class Analysis:
    conversation_state: str
    transactions: list[Txn] = field(default_factory=list)
    commands: list[dict] = field(default_factory=list)
    # Mentions that carry a quantity/price but no identifiable product ("that one", a product not in the
    # catalogue, a price with nothing to attach to).  Each: {utterance_id, reason, text, qty_milli?, price_paise?}.
    # No Txn is ever invented for these; a UI may show them so a human can resolve them.
    unresolved: list[dict] = field(default_factory=list)
    # Round 8: one entry per number said (in utterance order), with its role and evidence (see ``NumberRole``).
    number_roles: list[NumberRole] = field(default_factory=list)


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
        "iktalis,ektalis,ikatalis,iktalees|byalis,bayalis|tentalis,taintalis|chauntalis,chavalis,chauwalis,chawalis,chawaalis"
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
_TE_EACH = {"okkati", "okkokati", "okkokkati"}  # "one (item)" next to a price: the price of one item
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
_TE_HUNDRED_PREFIX = {"nuta", "nuuta", "noota", "nooti", "nuti", "nuuti"}  # combining form: "nuta yabhai" = 150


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
    # a bunch of greens (coriander is sold by the bunch, catalogue unit pack): "do gaddi dhaniya", "rendu kattalu"
    "gaddi": "pack", "gaddiyan": "pack", "gaddiya": "pack", "gadi": "pack", "bunch": "pack", "bunches": "pack",
    "katta": "pack", "kattalu": "pack",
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
_WORD_CONNECTORS = {"and", "aur", "also", "plus"}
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
_RENDU_BOTH_NEXT = {"kuda", "kooda", "kudaa", "kalipi", "kalipe", "ki", "ku"}
# A number directly followed by one of these is a duration / clock time, never a price or quantity
# ("paanch minute ruko", "rendu nimishalu aagandi", "do din", "5 baje"); "o clock" is checked as a pair.
_TIME_WORDS = {unicodedata.normalize("NFC", w).replace("़", "").replace("ँ", "ं") for w in (
    "minute minutes minut minat mins min sec secs second seconds hour hours hr hrs ghanta ghante ghanton gante "
    # years / months / weeks ("coming for twenty years", "barson se", "padi samvatsaralu")
    "year years yrs saal sal baras barson barason varsham varshalu samvatsaram samvatsaralu month months mahina mahine "
    "nela nelalu week weeks hafta hafte "
    "साल बरस बरसों महीने महीना हफ्ते సంవత్సరాలు సంవత్సరం నెలలు "
    "din dino dinon day days baje bajje oclock nimisham nimishalu nimishallo nimishaalu nimishamlo nimisam "
    "nimishala ganta gantalu gantallo gantalo gantaku roju rojulu rojullo rojulo "
    "मिनट मिनिट घंटे घंटा घंटों दिन दिनों बजे सेकंड "
    "నిమిషం నిమిషాలు నిమిషాల్లో నిమిషంలో గంట గంటలు గంటల్లో రోజు రోజులు రోజుల్లో").split()}
# Trailing particles after a final Hindi "do" (= "give"): "aloo ek kilo do", "ek kilo do na", "do bhai".
_DO_TAIL = {"na", "naa", "bhai", "bhaiya", "ji", "please", "jaldi", "yaar", "?", ","}
# Hindi "do" right after a verb stem is the imperative "give / let" ("rehne do", "taul do", "chhod do", "jaane do",
# "pack kar do"), never the number 2.
# after a unit-less repeated count ("rendu rendu ivvandi", "do do de do"); "ek ek karke", "do do baar" are not counts
_DIST_NEXT = {"ivvandi", "ivvu", "ivvandee", "de", "do", "dena", "dedo", "dijiye", "give", "please", "kavali", "kaavali",
              "chahiye", "chahie", ",", "each", "packet", "pack"}
_PAST_WORDS = {"was", "were", "tha", "thi", "old", "purana", "purani", "earlier", "pehle", "previous", "undedi", "undi"}
_NOW_WORDS = {"now", "ab", "abhi", "ippudu", "ipudu", "today", "aaj"}
_COST_TAIL = {"hai", "hain", "he", "padega", "padta", "lagega", "milega", "pada", "tha", ",", "?", "ek", "only", "bas"}
# Round 8: the quantity just said is the condition of a (bulk) price: "5 kilo lete ho toh 42", "ఐదు కిలోలు తీసుకుంటే 42",
# "if you take 5 kg"
_COND_AFTER = {"teesukunte", "teeskunte", "tisukunte", "theesukunte", "konte", "kontey", "lete", "loge", "logi", "lenge",
               "lijiye", "lo", "take", "taking", "buy"}
_DO_PRICE_POST = {"mein", "me", "men", "mai", "ka", "ki", "ke", "main"}
_DO_VERB_PREV = {"rehne", "rahne", "chhod", "chod", "jaane", "jane", "hone", "taul", "tol", "dikha", "bata", "pack",
                 "bandh", "baandh", "nikal", "nikaal", "rakh", "bhej", "laga"}


# "aur aloo", "one more", Telugu "inka"/"innoka": asking for more of a product already agreed (a new transaction)
_MORE_WORDS = {"aur", "and", "also", "bhi", "more", "another", "extra", "inka", "inko", "innoka", "marokati", "kuda",
               "kooda", "plus", "+", "&"}
_TOGETHER = {"together", "kalipi", "kalipe", "milake", "milakar", "milaake", "mila", "combined"}
_TOTAL_WORDS = {"total", "kul", "mottam", "motham", "mottham", "totalu", "tottal"}
_ONLY_WORDS = {"sirf", "sirif", "keval", "bas", "only", "just", "matram", "matrame", "maatram", "maatrame", "mathram"}
_DISCOURSE_CANCEL = {"never mind", "nevermind", "forget it", "chhodo", "chhod do", "chod do", "jaane do", "jane do",
                     "let it be"}
_REQUEST_WORDS = {"give", "want", "need", "instead", "also", "plus", "and", "aur", "bhi", "kuda", "kooda", "de", "dena",
                  "dedo", "dijiye", "do", "ivvu", "ivvandi", "kavali", "kaavali", "chahiye", "chahie", "lunga", "lungi",
                  "lenge", "le", "lo", "take", "teesukunta", "teesukuntanu", "pack", "add", "?"}
_DROP_VERBS = {"skip", "leave", "drop", "remove", "minus", "cancel"}
_CHANGE_WORDS = {"change", "chhutta", "chhutte", "chutta", "chutte", "khulla", "khulle", "chillara", "chilara",
                 "wapas", "vapas", "vaapas"}
_CHANGE_GLUE = {"for", "of", "ka", "ke", "ki", "a", "the", "rs", "rupees", "rupaye", "note", "notes", "ku",
                # Round 8: "idigo 300, chillara ivvandi", "here is 100, give change", "12 wapas"
                ",", "give", "return", "de", "do", "dena", "ivvandi", "ivvu"}
_CHANGE_ASK = {"give", "de", "do", "dena", "dijiye", "ivvandi", "ivvu", "hai", "milega", "?"}


def _vowel_fold(w: str) -> str:
    """Romanised spelling fold: long vowels written doubled or single ("pachaanve" / "pachanve", "naalugu" / "nalugu")."""
    w = re.sub(r"(aa|ee|ii|oo|uu)", lambda m: m.group(0)[0] if m.group(0) != "ee" else "i", w)
    # doubled consonants and doubled aspirates ("athhattar" / "athattar", "pachhattar" / "pachattar")
    return re.sub(r"([bcdfgjklmnpqrstvwxyz])h?\1(h?)", r"\1\2", w.replace("hh", "h"))

_CANCEL_RE = re.compile(
    r"\b(nahi chahiye|nahin chahiye|nahi chahie|leave it|rehne do|rahne do|rehnedo|rehne dijiye|rehne dijie|"
    r"rahne dijiye|rehne de|rahne de|chhod dijiye|chod dijiye|jaane do|jane do|nahi lena|nahin lena|nahi lunga|"
    r"nahi lungi|nahi lenge|let it be|skip it|"
    r"cancel|forget it|chhod do|chod do|chhodo|no thanks|never mind|nevermind|mat do|"
    r"not buying|don t want|dont want|do not want|don t need|"
    # Telugu: "vaddu" (don't want), "akkarledu" / "avasaram ledu" (not needed)
    r"nakko|vaddu|vaddhu|vaddandi|vaddule|vaddhule|vaddanu|akkarledu|akkaraledu|akkarla|avasaram ledu)\b")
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
    r"avunu|teesukunta|teesukuntanu|teesko|teesuko|tisko|theesko|teesukondi|tiskunta|tiskuntanu|thisukunta|"
    r"istanu|isthanu|istha|ista|"
    # "pack it", "de dijiye", Telugu "kattandi" (pack it)
    r"pack it|pack kar do|de dijiye|de dijie|kattandi|kattu|pakdo|pakadiye|pakdiye|ye lo|yeh lo|here you go|idigo|"
    # Telugu "ivvandi" / "ivvu" (give it): like "de do", it takes the price on the table when said without a new price
    r"ivvandi|ivvandee|ivvu)\b")
_NOT_ACCEPT_RE = re.compile(r"\bnot (okay|ok|okey|fine|done|agreed|alright|all right|acceptable)\b")
# A request to bring the price down is a counter move, never an acceptance of the price on the table, even with a "give"
# verb in it (QA round 5: "konchem tagginchi ivvandi" / "thoda kam karke de do" = "reduce it a little and give" was read
# as accepting the quoted price). Only an acceptance word AFTER it ("thoda kam karo... chalo theek hai") still accepts.
_DISCOUNT_ASK_RE = re.compile(
    r"\b(kam karo|kam kar do|kam kardo|kam karke|kam kar ke|kam kijiye|kam kijie|kam kariye|kam karna|kam lagao|kam lagaiye|"
    r"kam laga do|kam ho sakta|kam hoga|thoda kam|thodi kam|kuch kam|"
    r"tagginchi|tagginchu|tagginchandi|tagginchandee|taggincha|taggichandi|taggistara|taggistava|taggiste|taggandi|"
    r"takkuva cheyyandi|takkuva cheyandi|takkuva chey|takkuva ki|takkuva ivvandi|takkuvaki|"
    r"discount|reduce|lower it|lower the price|come down|bit less|little less|less please|"
    # a question for the last / best / final price ("ok, last price?", "theek hai, aakhri kitna?") asks for less
    r"(?:last|best|final|lowest|aakhri|akhri|aakhiri|chivari) (?:price |rate |daam |dam |bhav )?"
    r"(?:kya |kitna |kitne |entha |enta |batao |bolo |cheppandi )?\?)(?=\s|$)")
# The customer puts the decision off. Thinking / "I'll see" words end the negotiation without agreement even after an "ok"
# ("sare, repu chustanu", "theek hai, sochta hoon"); "come back later" alone could be a pickup, so it counts only without
# an acceptance.
_CUST_THINK_RE = re.compile(
    r"\b(sochta|sochti|sochte|sochenge|sochunga|sochungi|soch ke|soch kar|sochke|dekhta hoon|dekhta hu|dekhti hoon|"
    r"dekhti hu|dekhte hain|dekhenge|think about it|let me think|i ll think|will think|need to think|chustanu|chusta|"
    r"let me check|chuddam|chuddaam|"
    r"choostanu|choosta|alochistanu|alochista|aalochistanu|aalochista|alochinchi|aalochinchi)\b")
_CUST_LATER_RE = re.compile(
    r"\b(come back later|i ll come back|will come back|baad mein aata|baad mein aati|baad mein aaunga|"
    r"baad mein aaungi|baad me aata|baad me aati|malli vasta|malli vastanu|tarvata vasta|tarvata vastanu)\b")
# Round 8 (R8.1 rule 13): the shopkeeper committing to hand the goods over ("chana bhi de deta hoon", "I'll give",
# "ఇస్తాను"): a commitment to the goods, never an acceptance of any price
_GIVE_RE = re.compile(r"\b(de deta|de deti|de dunga|de dungi|de denge|deta hoon|deti hoon|dunga|dungi|i ll give|"
                      r"i will give|will give|istanu|isthanu|istha|ista|ichhesta|ichestha|ichhestanu|ichestanu|"
                      # an acknowledgement of an order ("do kilo chawal" / "accha"), never of a price
                      r"accha|achha|acha|achchha)\b")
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
    r"\b(sorry|oops|ayyo|my bad|galti|i mean|no wait|wait no|correction|matlab|maaf|nahi nahi|actually)\b")
# "Wait, 40 now" / "ruko, ab 40" / "aagandi, ippudu 40": a revision cue. With no product named it never guesses: the
# price applies only if exactly one product is under discussion (see analyse).
_WAIT_RE = re.compile(
    r"\b(wait|hold on|one sec|one second|ek second|ruko|rukiye|rukie|ruk jao|thahro|"
    r"aagandi|agandi|aagandee|aagu|aapandi|ippudu|ipudu|now|"
    # "the rate went up": "naya rate", "rate badh gaya", "new price", Telugu "kotha rate"
    r"naya rate|nayi rate|naya bhav|rate badh gaya|rate badha|new rate|new price|kotha rate|kottha rate|kotha dhara|"
    # Round 6.1: Telugu "rate maarindi" (the rate changed), "kotha stock/brand" (new stock/brand), "okka nimisham" (one
    # minute), Hindi/English "new stock"
    r"rate maarindi|rate marindi|kotha stock|kotha brand|new stock|naya stock|naya maal|okka nimisham|oka nimisham)\b")
_EARLIER_RE = re.compile(r"\b(earlier|previous|previously|pehle|pichle|pichhle|pehla|last time)\b")
# Round 6.1: "the earlier one" said as the answer to a revised price ("haan, pehle wala hi", "yes, the earlier one", "సరే,
# ముందుది", "पुराना वाला"): it refers to the superseded terms, so it is never an explicit acceptance of the new price
_PRIOR_REF_RE = re.compile(
    r"\b(pehle (?:wala|wali|wale|vala|vali|vale|jaisa|wala hi|ka|ki|ke)|pehlewala|purana (?:wala|wali|rate|bhav|price)|"
    r"purane (?:wala|wale|rate|bhav)|pichla (?:wala|rate|bhav)|pichhla (?:wala|rate|bhav)|"
    r"(?:the )?earlier (?:one|price|rate)|(?:the )?old (?:one|price|rate)|(?:the )?previous (?:one|price|rate)|"
    r"same as before|as before|mundudi|mundhudi|mundu di|mundu rate|mundu dhara|paata rate|paatha rate|patha rate|"
    r"paata dhara|paatha dhara)\b")
_DEMO_RE = re.compile(
    r"\b((that|this|those|these) ones?|(woh|wo|yeh|ye|wahi|vo|vah|yah) (wala|wali|wale)|same one|wahi)\b")
_STOP = frozenset("""for of kar karo kardo do de dena dedo dijiye chahiye chahie chaiye please only at in mein me ka ki ke
se to and aur also the a an rs rupees rupee rupaye is hai it that this ok okay bhi hi total each per pe lagega lagenge
wala wali will would be make kitna how much or ya then tak kuch more extra less but so are was were hain hoon ho
yes no haan han nahi nahin na not too very just now abhi baad later one two
ivvandi ivvu ivva kavali kaavali andi ku entha enta istara istava cheyandi kosam leda choppuna chopuna""".split())
_OR_WORDS = ("or", "ya", "leda", "ledha")
# Round 8: a negation said right after a number ("3 kaadu", "do nahi", "రెండు కాదు", "तीन नहीं"): with a unit on either side
# the number is a quantity taken back (R8.1 rule 15)
_QTY_NEG_AFTER = {"nahi", "nahin", "kaadu", "kadu", "kaadhu", "kadhu"}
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
    "ఒకటి": "okati", "ఒక": "oka", "ఒక్క": "okka", "ఒక్కటి": "okkati", "ఒక్కొక్కటి": "okkati", "రెండు": "rendu", "మూడు": "moodu", "నాలుగు": "naalugu",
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
    "जाने": "jaane", "पैक": "pack", "पॅकेट": "packet", "लगा": "laga", "लगाओ": "lagao", "लगाइए": "lagaiye",
    "लगाइये": "lagaiye", "रख": "rakh", "भेज": "bhej", "निकाल": "nikal", "दिखा": "dikha", "बता": "bata", "बांध": "bandh",
    # Round 5: particles and words whose absence left a final "दो" (give) read as the number 2 ("55 दो ना"), plus
    # order-total, "only" and deferral words
    "माफ": "maaf", "माफी": "maafi", "सॉरी": "sorry", "सोचते": "sochte", "भर": "bhar", "देखता": "dekhta", "देखती": "dekhti",
    "ना": "na", "भाई": "bhai", "यार": "yaar", "कुल": "kul", "टोटल": "total", "सिर्फ": "sirf", "केवल": "keval",
    "गड्डी": "gaddi", "आती": "aati", "आता": "aata", "आऊंगा": "aaunga", "आऊंगी": "aaungi",
    "सोचता": "sochta", "सोचती": "sochti", "सोचेंगे": "sochenge", "सोचूंगा": "sochunga", "बाद": "baad",
    # Telugu
    "సరే": "sare", "ఇదిగో": "idigo", "ఇదిగోండి": "idigo", "पकड़ो": "pakdo", "पकड़िए": "pakadiye", "కట్ట": "katta", "కట్టలు": "kattalu", "చూద్దాం": "chuddam", "వస్తా": "vasta",
    "వస్తాను": "vastanu", "సరి": "sari", "ఓకే": "ok", "ఓకె": "ok", "డీల్": "deal", "డన్": "done", "కిలో": "kilo",
    "కిలోలు": "kilolu", "కిలోల": "kilola", "కేజీ": "kg", "కేజీలు": "kg", "గ్రాములు": "gram", "గ్రాము": "gram",
    "గ్రాముల": "gram", "లీటర్": "litre", "లీటరు": "litre", "లీటర్లు": "litre", "ప్యాకెట్": "packet",
    "ప్యాకెట్లు": "packet", "డజను": "dozen", "డజన్": "dozen", "రూపాయలు": "rupayalu", "రూపాయి": "rupayi",
    "రూపాయల": "rupayala", "రూ": "rs", "చిల్లర": "chillara", "లేదు": "ledu", "లేవు": "levu", "కాదు": "kaadu", "వద్దు": "vaddu",
    "ఎక్కువ": "ekkuva", "తక్కువ": "takkuva", "చాలా": "chala", "అయిపోయింది": "ayipoyindi", "అయిపోయాయి": "ayipoyayi",
    "స్టాక్": "stock", "అర": "ara", "పావు": "pavu", "అండి": "andi", "ఇవ్వండి": "ivvandi", "కి": "ki", "కు": "ku",
    "తీసుకుంటాను": "teesukuntanu", "తీసుకుంటా": "teesukunta", "అవును": "avunu", "వెళ్తాను": "veltanu",
    "వెళ్తున్నా": "veltunna", "వేరే": "vere", "షాప్": "shop", "కొట్టు": "kottu", "ఇస్తాను": "istanu",
    "ఇస్తా": "ista", "లేదా": "leda", "అలాగే": "alage", "కావాలి": "kavali", "తగ్గించండి": "tagginchandi",
    "కుదరదు": "kudaradu", "అవ్వదు": "avvadu", "దొరకదు": "dorakadu", "ఎంత": "entha", "కిలోకి": "kilo ki",
    "రేటు": "rate", "రేట్": "rate", "మారింది": "maarindi", "కొత్త": "kotha", "బ్రాండ్": "brand", "అయ్యో": "ayyo",
    "నిమిషం": "nimisham",
    "చొప్పున": "choppuna", "ఆగండి": "aagandi", "ఆగు": "aagu", "ఇప్పుడు": "ippudu",
    "కట్టండి": "kattandi", "కట్టు": "kattu", "ట్రే": "tray", "ట్రేలు": "trays",
    "రెండూ": "rendu_both", "రెండింటికీ": "rendintiki", "రెండింటికి": "rendintiki", "అన్నీ": "anni", "అన్నిటికీ": "annitiki",
    "కలిపి": "kalipi", "కూడా": "kuda",
    "క్షమించండి": "sorry", "క్షమించు": "sorry", "సారీ": "sorry", "తీసుకో": "teesko", "తీసుకోండి": "teesukondi",
    "వద్దులే": "vaddule", "చూస్తాను": "chustanu", "చూస్తా": "chusta", "రేపు": "repu",
    "మాత్రం": "matram", "మాత్రమే": "matrame", "ఇవ్వు": "ivvu", "ఇవ్వండీ": "ivvandi", "మొత్తం": "mottam",
    "ఆలోచిస్తాను": "alochistanu", "ఆలోచిస్తా": "alochista", "తర్వాత": "tarvata",
    # Hindi "both / all / together"
    "दोनों": "dono", "दोनो": "dono", "तीनों": "teeno", "सब": "sab", "सभी": "sabhi", "मिलाकर": "milakar",
    "मिलाके": "milake",
    # Round 6.1: "the earlier one" (पहले वाला / पुराना / ముందుది / పాత)
    "पहले": "pehle", "वाला": "wala", "वाली": "wali", "वाले": "wale", "पुराना": "purana", "पुरानी": "purani",
    "पुराने": "purane", "ముందుది": "mundudi", "పాత": "paata",
    # Round 8: Telugu dative hundreds ("ఐదు వందలకు ఇవ్వు" = give it for five hundred) and Hindi "तो" (then)
    "తీసుకుంటే": "teesukunte", "लोगे": "loge", "लोगी": "logi", "लेंगे": "lenge",
    "వందలకు": "vandala ki", "వందలకి": "vandala ki", "వందకు": "vanda ki", "వందకి": "vanda ki", "तो": "to",
}
# Round 8: romanised Telugu dative hundreds, split like the script forms above
_ASCII_SPLIT = {"vandalaku": "vandala ki", "vandalaki": "vandala ki", "vandaku": "vanda ki", "vandaki": "vanda ki"}


_NON_GOODS_NATIVE = {"डिलीवरी": "delivery", "थैली": "thaili", "थैला": "thaila", "कवर": "cover", "डिलिवरी": "delivery",
                     "డెలివరీ": "delivery", "కవర్": "cover", "సంచి": "thaili"}


def _native_table() -> dict[str, str]:
    rev: dict[int, str] = {}
    for w, v in _HI.items():
        rev.setdefault(v, w)  # first (canonical) romanisation of each value
    out = {_fold(w): rev[i + 1] for i, w in enumerate(_DEVANAGARI_NUMS)}
    out.update({_fold("छः"): "chhe", _fold("छ"): "chhe", _fold("पाँच"): "paanch"})
    # common alternative spellings (single vs double consonant) of Devanagari number words
    out.update({_fold(k): v for k, v in {"अठासी": "athasi", "अठाईस": "athais", "अठावन": "athavan", "अठहत्तर": "athattar",
                                          "उनासी": "unasi", "चौसठ": "chausath", "चौवालीस": "chauntalis", "चव्वालीस": "chauntalis", "अड़तालिस": "adtalis"}.items()})
    out.update({_fold(k): v for k, v in _TELUGU_NUMS.items()})
    # fused Telugu tens+ones in script ("యాభైఐదు")
    tens = {k: v for k, v in _TELUGU_NUMS.items() if v in _TE_TENS}
    ones = {k: v for k, v in _TELUGU_NUMS.items() if v in _TE_ONES and v not in _TE_ONE_ARTICLE}
    for tk, tv in tens.items():
        for ok_, ov in ones.items():
            out[_fold(tk + ok_)] = f"{tv} {ov}"
    out.update({_fold(k): v for k, v in _NATIVE_WORDS.items()})
    out.update({_fold(k): v for k, v in _NON_GOODS_NATIVE.items()})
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
    if len(w) > 4 and w.endswith("e") and (w[:-1] + "u") in _TE_WORDS:
        return w[:-1] + "u"  # Telugu emphatic "-e": "naaluge" = "naalugu"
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
    # Round 8: the source words the token was read from (the utterance's own spelling: ASCII lower-cased, native script
    # as written), so every number role keeps a link to the original text; and the value of a number that was read as a
    # duration / clock time ("10 minute"), which is never a price or a quantity (``val`` is None for it)
    src: tuple = ()
    time_val: Fraction | None = None


def _normalise(text: str) -> list[str]:
    return [w for w, _src in _normalise_pairs(text)]


def _normalise_pairs(text: str) -> list[tuple[str, str]]:
    """(normalised word, source word) pairs; one native word may give several normalised words (same source)."""
    s = _fold(text).lower().replace("₹", " rs ").translate(_NATIVE_DIGITS)
    s = re.sub(r"(?<=[0-9]),(?=[0-9]{3}(?![0-9]))", "", s)
    s = re.sub(r"(?<=[0-9])\s*[-\u2013]\s*(?=[0-9])", " or ", s)
    s = s.replace("-", " ").replace("–", " ")
    out: list[str] = []
    for w in _TOKEN_RE.findall(s):
        if w[0] >= "\u0900":  # Devanagari / Telugu word: map known words onto the romanised lexicon
            r = _NATIVE.get(w)
            if r is None and "ं" in w:
                # Round 8: a Devanagari number spelt with an extra nasal ("पंचानवे" for "पचानवे" = 95): read only when the
                # plain spelling is a number word
                v = _NATIVE.get(w.replace("ं", ""))
                if v is not None and all(x in _HI for x in v.split()):
                    r = v
            if r is None and w.endswith("లు") and _NATIVE.get(w[:-2]) in _UNITS:
                r = _NATIVE[w[:-2]]  # Telugu plural of a unit word
            if r is None and w.endswith("ే"):
                # emphatic "-e" on a Telugu number ("నలభై నాలుగే" = forty-four, that's all)
                for base in (w[:-1] + "ు", w[:-1] + "ి", w[:-1]):
                    v = _NATIVE.get(base)
                    if v is not None and all(x in _TE_WORDS for x in v.split()):
                        r = v
                        break
            out.extend((x, w) for x in (r.split() if r else [w]))
        elif w in _ASCII_SPLIT:
            out.extend((x, w) for x in _ASCII_SPLIT[w].split())
        else:
            out.append((w, w))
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
        elif (w in ("oh", "o") and last == "ones" and j == i + 1 and val < 10 and j + 1 < n
              and raw[j + 1] in _EN_ONES and _EN_ONES[raw[j + 1]] < 10):
            val = val * 100 + _EN_ONES[raw[j + 1]]  # Indian English price: "three oh five" = 305
            last = "teen"
            j += 2
            continue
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


def _merge_numbers(raw: list[str], src: list[str] | None = None) -> list[_Tok]:
    raw = [_canon_num(w) for w in raw]
    if src is None or len(src) != len(raw):
        src = list(raw)

    def sp(a: int, b: int) -> tuple:
        """Distinct source words of raw[a:b], in order (a native word split into several romanised words counts once)."""
        out_: list = []
        for x in src[a:b]:
            if not out_ or out_[-1] != x:
                out_.append(x)
        return tuple(out_)

    out: list[_Tok] = []
    i, n = 0, len(raw)
    while i < n:
        w = raw[i]
        if w[0].isdigit():
            if (i + 3 < n and raw[i + 1] == "/" and raw[i + 2][0].isdigit()
                    and raw[i + 3] in _UNITS and "." not in w + raw[i + 2]
                    and int(raw[i + 2]) != 0):
                out.append(_Tok(f"{w}/{raw[i + 2]}", Fraction(int(w), int(raw[i + 2])), True, src=sp(i, i + 3)))
                i += 3
                continue
            out.append(_Tok(w, Fraction(w), src=sp(i, i + 1)))
            i += 1
            continue
        if w in _FRACTIONS and i + 1 < n and raw[i + 1] == "sau" and _FRACTIONS[w] > 1:
            out.append(_Tok(f"{w} sau", _FRACTIONS[w] * 100, src=sp(i, i + 2)))  # "dedh sau" = 150, "dhai sau" = 250
            i += 2
            continue
        if (w in _PAAV or w == "pav") and i + 1 < n and raw[i + 1] in _UNITS:
            out.append(_Tok(w, Fraction(1, 4), True, src=sp(i, i + 1)))  # "paav kilo" / "pav kilo" = a quarter kilo
            i += 1
            continue
        if w in _PAAV and i + 1 < n and (raw[i + 1][0].isdigit() or _parse_en(raw, i + 1) or _parse_hi(raw, i + 1)
                                          or _parse_te(raw, i + 1)):
            out.append(_Tok(w, Fraction(1, 4), True, src=sp(i, i + 1)))  # "mirchi assi kilo, paav bees": a quarter (kilo) for 20
            i += 1
            continue
        if w in _PAAV and i + 2 < n and raw[i + 1] in ("ka", "ki", "ke") and (
                raw[i + 2][0].isdigit() or _parse_en(raw, i + 2) or _parse_hi(raw, i + 2) or _parse_te(raw, i + 2)):
            # Round 8: "mirchi assi kilo, paav ka bees": a quarter (kilo) for 20, never a count of 20
            out.append(_Tok(w, Fraction(1, 4), True, src=sp(i, i + 1)))
            i += 1
            continue
        if (w in _PAAV or w == "pav") and i + 1 < n and raw[i + 1] == "bhar":
            out += [_Tok(w, Fraction(1, 4), True, src=sp(i, i + 2)), _Tok("kilo")]  # "paav bhar" = a quarter (kilo)
            i += 2
            continue
        if w in _FRACTIONS:
            out.append(_Tok(w, _FRACTIONS[w], True, src=sp(i, i + 1)))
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
                out.append(_Tok(" ".join(raw[i:j]), v, src=sp(i, j)))
                i = j
                continue
        if w in _AMBIG_NUM and (
                (w == "do" and i > 0 and (raw[i - 1] in _QTY_FIRST_EXCLUDE or raw[i - 1] in _DO_VERB_PREV))
                # "50 mein do", "40 ka do": give (it) for that price; "ka do kilo" keeps the number
                or (w == "do" and i > 1 and raw[i - 1] in _DO_PRICE_POST and raw[i - 2][0].isdigit()
                    and not (i + 1 < n and raw[i + 1] in _UNITS))
                # Round 8: "dedh sau hi do" (give it for just that), "ek sau das do to" (give it for that, then ...)
                or (w == "do" and i > 1 and raw[i - 1] in ("hi", "hee") and (
                    raw[i - 2][0].isdigit() or raw[i - 2] == "sau" or _canon_num(raw[i - 2]) in _NUM_KNOWN)
                    and raw[i - 2] not in _UNITS and not (i + 1 < n and raw[i + 1] in _UNITS))
                or (w == "do" and i > 0 and i + 1 < n and raw[i + 1] in ("to", "toh", "tho") and (
                    raw[i - 1][0].isdigit() or raw[i - 1] == "sau" or _canon_num(raw[i - 1]) in _NUM_KNOWN)
                    and raw[i - 1] not in _UNITS)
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
            v = Fraction(val)
            if j + 1 < n and raw[j] == "and" and (raw[j + 1] == "half" or (
                    raw[j + 1] == "a" and j + 2 < n and raw[j + 2] == "half")):
                # Round 8: "one and a half (kg)" = 1.5, never "one" plus a stray "half"
                j += 2 if raw[j + 1] == "half" else 3
                v += Fraction(1, 2)
            out.append(_Tok(" ".join(raw[i:j]), v, src=sp(i, j)))
            i = j
            continue
        out.append(_Tok(w))
        i += 1
    # the same small count said twice with no unit after it ("rendu rendu ivvandi", "do do de do", "two two") is that
    # many of EACH product (a distributive count, never a price)
    k = 0
    while k + 1 < len(out):
        a, b = out[k], out[k + 1]
        if (a.val is not None and b.val is not None and a.text == b.text and a.val == b.val and a.val.denominator == 1
                and 0 < a.val <= 10 and (k + 2 >= len(out) or out[k + 2].text in _DIST_NEXT)):
            out[k:k + 2] = [_Tok(b.text, b.val, True, True, src=a.src + b.src)]
        k += 1
    # a number followed by a time word is a duration / clock time: neither price nor quantity
    for k in range(len(out) - 1):
        nx = out[k + 1]
        if out[k].val is not None and nx.val is None and (
                nx.text in _TIME_WORDS
                or (nx.text == "o" and k + 2 < len(out) and out[k + 2].text == "clock")):
            out[k] = _Tok(out[k].text, src=out[k].src, time_val=out[k].val)
    # a number said twice before a unit is distributive: "aadha aadha kilo aloo aur pyaaz" = half a kilo of each,
    # "ek ek kilo", "do do packet". The pair becomes one quantity marked ``dist``.
    k = 0
    while k + 2 < len(out):
        a, b = out[k], out[k + 1]
        if (a.val is not None and b.val is not None and a.text == b.text and a.val == b.val
                and out[k + 2].val is None and out[k + 2].text in _UNITS):
            out[k:k + 2] = [_Tok(b.text, b.val, b.qty_only, True, src=a.src + b.src)]
        k += 1
    return out


# --------------------------------------------------------------------------- #
# Product matching
# --------------------------------------------------------------------------- #
def _word_forms(a: str) -> set[str]:
    """The spellings a product-name word matches: itself, English and Telugu plurals, and the Telugu oblique form of a
    "-lu" noun ("paala" / "పాల" = of milk)."""
    forms = {a, a + "s", a + "es", a + "lu", a + "లు"}
    if a.endswith("y"):
        forms.add(a[:-1] + "ies")
    if a.endswith("lu") and len(a) > 4:
        forms.add(a[:-2] + "la")
    if a.endswith("లు") and len(a) > 2:
        forms.add(a[:-1])
    return forms


def _word_eq(t: str, a: str) -> bool:
    return t in _word_forms(a)


class _Index(list):
    """Catalogue entries plus a lookup from every spelling of an entry's first word to the entries starting with it."""
    first: dict[str, list[int]]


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
    "apple": ["ఆపిల్", "ఆపిల్స్", "యాపిల్", "యాపిల్స్"],  # (Round 8: plural / alternative Telugu spellings)
    "rice": ["biyyam", "బియ్యం"],
    "basmati": ["బాస్మతి", "బాస్మతి బియ్యం", "basmati biyyam"],  # Round 8: "బాస్మతి బియ్యం" is basmati, not plain rice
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
    "soap": ["sabbu", "సబ్బు", "saabun"],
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
    idx = _Index(entries)
    idx.first = {}
    for ei, e in enumerate(idx):
        for f in _word_forms(e.words[0]):
            idx.first.setdefault(f, []).append(ei)
    return idx


# Hindi first-person auxiliaries: a one-word "product" right before one is a verb participle ("aata hu", "aata hoon").
_FIRST_PERSON = {"hu", "hun", "hoon", "hoo"}


def _find_products(toks: list[_Tok], index: list[_Entry]):
    """Return [(start, end, item)] non-overlapping, longest-first, in order."""
    cands = []
    first = getattr(index, "first", None)
    if first is None:  # a plain list of entries (not built by _build_index): index its first words here
        first = {}
        for ei, e in enumerate(index):
            for f in _word_forms(e.words[0]):
                first.setdefault(f, []).append(ei)
    for s, tk in enumerate(toks):
        if tk.val is not None:
            continue
        for ei in first.get(tk.text, ()):
            e = index[ei]
            k = len(e.words)
            if s + k > len(toks):
                continue
            if k == 1 and s + 1 < len(toks) and toks[s + 1].text in _FIRST_PERSON:
                continue  # "aata hu" (I'll come) is a verb, not the product "aata"
            if k == 1 and tk.text in ("daal", "dal", "daala") and s + 1 < len(toks) and toks[s + 1].text in (
                    "doon", "dun", "du", "dunga", "dungi", "diya", "diye", "di", "dijiye", "deta", "deti", "dete"):
                continue  # Round 8: "daal doon" (shall I put it in) is the verb "daalna", not the product dal
            if all(toks[s + x].val is None and _word_eq(toks[s + x].text, e.words[x])
                   for x in range(1, k)):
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


_PAAV_ALL = _PAAV | {"pav"}


def _paav_measure(toks: list[_Tok], mentions, txns: list) -> list:
    """Hindi "paav" (a quarter) and "pav" (bread) are spelt alike. A "pav" product mention is the quarter measure when it
    directly follows another product ("pachimirchi pav bees rupaye") or comes before a price ("pav ka ninety-five") while
    another product is being discussed and bread is not: then it is a quantity of a quarter kilo, never a bread order."""
    out = []
    for k, (s0, e0, item) in enumerate(mentions):
        tk = toks[s0]
        if e0 - s0 == 1 and tk.text in _PAAV_ALL and tk.val is None:
            after_prod = k > 0 and mentions[k - 1][1] == s0 and mentions[k - 1][2].product_id != item.product_id
            nxt = toks[s0 + 1] if s0 + 1 < len(toks) else None
            nxt2 = toks[s0 + 2] if s0 + 2 < len(toks) else None
            # a price follows ("pav 90", "pav ka 95"); "pav 2" is still two breads
            before_price = nxt is not None and ((nxt.val is not None and nxt.val > 25) or (
                nxt.text in ("ka", "ki", "ke") and nxt2 is not None and nxt2.val is not None))
            others = any(x.item.product_id != item.product_id for x in txns) or any(
                m[2].product_id != item.product_id for m in mentions)
            bread_open = any(x.item.product_id == item.product_id for x in txns)
            if (after_prod or before_price) and others and not bread_open:
                toks[s0] = _Tok(tk.text, Fraction(1, 4), True)
                continue
        out.append((s0, e0, item))
    return out


def _short_forms(index: list[_Entry]) -> dict[str, set[int]]:
    """Every spelling (with the plural / oblique forms ``_word_eq`` accepts) of each word of a multi-word product name ->
    the products whose names contain it. Built once per analysis."""
    owners: dict[str, set[int]] = {}
    for e in index:
        if len(e.words) < 2:
            continue
        for w in e.words:
            if (w not in _STOP and w not in _UNITS and w not in _NUM_KNOWN and w not in _SHARED_ANY
                    and (len(w) >= 3 or not w.isascii()) and not w[0].isdigit()):
                forms = _word_forms(w)
                for f in forms:
                    owners.setdefault(f, set()).add(e.item.product_id)
    return owners


def _context_mentions(toks: list[_Tok], mentions, owners: dict[str, set[int]], ctx_items: list[CatalogueItem]):
    """A short form of a product already named in the conversation: one word of a multi-word name ("mirch" after "lal
    mirch", "मिर्च" after "हरी मिर्च", "arhar" after "arhar dal") refers to that product when exactly one product in the
    conversation has a name containing it. Never resolved against the whole catalogue, never guessed between two."""
    ctx = {i.product_id: i for i in ctx_items}
    taken = {p for s, e, _ in mentions for p in range(s, e)}
    extra = []
    for k, tk in enumerate(toks):
        if k in taken or tk.val is not None:
            continue
        pids = {p for p in owners.get(tk.text, ()) if p in ctx}
        if len(pids) == 1:
            extra.append((k, k + 1, ctx[pids.pop()]))
    return sorted(mentions + extra, key=lambda m: m[0]) if extra else mentions


_SENT_END_RE = re.compile(r"[.!।|]+(?:\s+|$)")  # not "?": a question is never split off as a move


def _lead_split(text: str, index: list[_Entry]) -> list[str]:
    """Sentences said before the first product of a turn are their own move ("fine 42 for you. salt 25 only, no less",
    "chalo 43. aloo rehne do", "sare 43. tamata vaddu"): they answer the product already under discussion and must not be
    read as part of the product named afterwards. Only a leading run of product-less sentences followed by a sentence
    that names a product is split off; everything else stays one piece."""
    parts, last = [], 0
    for m in _SENT_END_RE.finditer(text):
        parts.append(text[last:m.end()])
        last = m.end()
    if last < len(text):
        parts.append(text[last:])
    if len(parts) < 2:
        return [text]
    for k, part in enumerate(parts):
        toks = _merge_numbers(_normalise(part))
        if _find_products(toks, index):
            if k == 0:
                return [text]
            lead = "".join(parts[:k]).strip()
            lead_toks = [x.text for x in _merge_numbers(_normalise(lead))]
            if not lead_toks or lead_toks[-1] in _PRE_MARK:
                return [text]
            return [lead, "".join(parts[k:]).strip()]
    return [text]


_CUT_OFF_RE = re.compile(r"[—–]\s*$|\w-\s*$")  # a turn that breaks off mid-word ("nah—", "le-")
# square brackets, and parentheses holding no digits ("(फ़ोन पर)", "(laughs)"), are transcript annotations
_BRACKET_RE = re.compile(r"\[[^\]]*\]|\([^)0-9]*\)")
_PHONE_RE = re.compile(r"phone|फोन|फ़ोन|ఫోన్|call|कॉल|కాల్")
_PHONE_EVENT_RE = re.compile(r"ring|बज|మోగ")
_ASIDE_END_RE = re.compile(r"\.\.+|…|[.!।]")
# Round 6.1: an annotation that the speaker is talking to someone else ("[किसी और से बात करते हुए]", "[to her son]",
# "[aside]", "[వేరే వాళ్ళతో]"): the words up to the next pause are not said to the counter, like a phone aside.
_ASIDE_RE = re.compile(r"someone else|somebody else|to someone|aside|(?:another|other|next) customer|दूसरे ग्राहक|"
                       r"dusre grahak|vere customer|వేరే కస్టమర్|ఇంకో కస్టమర్|to (?:her|his|their) |kisi aur|kisi se|dusre se|"
                       r"vere vall|evaritho|किसी और|किसी से|दूसरे से|"
                       r"వేరే వాళ్ళ|వేరే వారి|ఎవరితో|ఇంకొకరితో")
_LEAD_PUNCT_RE = re.compile(r"[\s.…,!।|-]*")
_PAUSE_RE = re.compile(r"\.\.+|…")
# Round 6.1: the transcript says a known party's words were not heard ("[inaudible]", "[अस्पष्ट]", "[వినిపించలేదు]")
_INAUDIBLE_RE = re.compile(r"\[[^\]]*(inaudible|unclear|garbled|unintelligible|अस्पष्ट|सुनाई नहीं|వినిపించ|అస్పష్ట)[^\]]*\]",
                           re.IGNORECASE)


def _accept_after_aside(text) -> bool:
    """Round 8: the turn carries a phone / talking-to-someone-else annotation and an acceptance word follows it while
    none precedes it ("(phone lo) haa amma... sare sare, vachestunna"). An "ok" said before the marker was said to the
    counter and still counts."""
    if not isinstance(text, str):
        return False
    for m in _BRACKET_RE.finditer(text):
        low = _fold(m.group(0).lower())  # (nukta folded: "फ़ोन" = "फोन")
        # (a ringing phone too: "[phone rings] Haan bolo..." answers the phone)
        if _PHONE_RE.search(low) or _ASIDE_RE.search(low):
            pre = " ".join(_normalise(_BRACKET_RE.sub(" ", text[:m.start()])))
            post_toks = _merge_numbers(_normalise(_BRACKET_RE.sub(" ", text[m.end():])))
            post = " ".join(x.text for x in post_toks)
            # an "ok" that repeats the price ("[on phone] wait... forty-five? Okay, give") is back at the counter
            return not (_STRONG_RE.search(pre) or _WEAK_RE.search(pre)) and not any(
                x.val is not None for x in post_toks) and bool(_STRONG_RE.search(post) or _WEAK_RE.search(post))
    return False


# Round 8 (R8.1 rule 14): things that are not goods of the shop: a delivery, a carry bag / cover. A decline, a price or
# an "ok" about them never touches a product ("cancel the delivery", "Cover vaddu", "Want a carry bag? Two rupees").
# ("bag" alone is not one: "the new bag is 140" is the product's own stock; a "carry bag" is)
_NON_GOODS = {"delivery", "deliver", "delivering", "carry", "carrybag", "cover", "covers", "thaili", "thaila", "theli",
              "polythene", "polithin", "receipt"}


def _non_goods_object(toks: list, cm_start: int, cm_end: int) -> bool:
    """Round 8: the word right before a postposed decline ("cover vaddu", "delivery cancel") or within three words after
    a leading one ("cancel the delivery", "cancel my milk delivery") is a non-goods thing."""
    words = [x.text for x in toks]
    pos, acc = [], 0
    for k, w in enumerate(words):
        pos.append(acc)
        acc += len(w) + 1
    before = [k for k in range(len(words)) if pos[k] < cm_start][-1:]
    after = [k for k in range(len(words)) if pos[k] >= cm_end][:3]
    return any(toks[k].val is None and toks[k].text in _NON_GOODS for k in before + after)


# Round 8: a hold phrase that opens a turn ("okka nimisham", "ek minute", "one minute", "ruko")
_HOLD_RE = re.compile(r"(ek minute|ek min|one minute|one min|just a minute|ek second|one sec|one second|hold on|"
                      r"oka nimisham|okka nimisham|ruko|rukiye|aagandi|aagu)\b")


_WALA = {"wala", "wali", "wale", "vala", "vali", "vale", "valla", "vaallu"}
_PERSON = {"uncle", "aunty", "auntie", "bhaiya", "bhai", "didi", "aadmi", "ladka", "ladki", "dukan", "dukaan", "shop",
           "seth", "sethji", "anna", "akka", "amma", "garu", "kottu", "customer", "log", "sahab", "saab", "ji"}


def _person_descriptor(toks: list, end: int) -> bool:
    """"sugar wala uncle", "doodh wale bhaiya", "aloo wali aunty": a product name describing a person or another shop is not
    an order of that product."""
    return (end + 1 < len(toks) and toks[end].val is None and toks[end].text in _WALA
            and toks[end + 1].val is None and toks[end + 1].text in _PERSON)


def _strip_asides(text: str) -> str:
    """Transcript annotations in square brackets ("[inaudible]", "[coins]", "[शोर]", "[customer's phone rings]") are not
    speech and are dropped (missing speech is never filled in). After a marker that the speaker is on the phone
    ("[phone]", "[फ़ोन पे]"), the words up to the next pause or sentence end are said to someone else ("[फ़ोन पे] हाँ हाँ आ
    रही हूँ... भैया बाद में आती हूँ"): they are dropped too, so a "haan" said into the phone never accepts a price."""
    out, last = [], 0
    for m in _BRACKET_RE.finditer(text):
        out.append(text[last:m.start()])
        last = m.end()
        inner = m.group(0)
        low = inner.lower()
        if ((_PHONE_RE.search(low) and not _PHONE_EVENT_RE.search(low)) or _ASIDE_RE.search(low)) and not text[
                m.end():].strip(" .…,!?।|-"):
            # the marker closes the turn ("हाँ जी, आपको क्या चाहिए? [दूसरे ग्राहक से]"): the words since the last sentence end
            # were said to someone else
            seg = out.pop()
            ends = list(_SENT_END_RE.finditer(seg))
            out.append(seg[:ends[-1].end()] if ends and seg[ends[-1].end():].strip() else "")
            last = len(text)
            break
        if (_PHONE_RE.search(low) and not _PHONE_EVENT_RE.search(low)) or _ASIDE_RE.search(low):
            # skip the pause right after the marker ("[talking to someone else] ...haan haan, aa rahi hoon")
            e = _ASIDE_END_RE.search(text, _LEAD_PUNCT_RE.match(text, last).end())
            last = e.end() if e else len(text)
        elif _PHONE_RE.search(low):
            # a phone starts ringing ("[phone ringing] ek minute... haan mummy?"): what is said to the counter comes first
            # ("ek minute"); after the next pause the speaker is answering the phone, so the rest of the turn is dropped
            # (a "haan" said into the phone never accepts a price)
            st = _LEAD_PUNCT_RE.match(text, last).end()
            e = _PAUSE_RE.search(text, st)
            if e and text[e.end():].strip():
                out.append(text[last:e.end()])
                last = len(text)
                break
        out.append(" ")
    out.append(text[last:])
    return re.sub(r"\s+", " ", "".join(out)).strip()


@dataclass
class _Clause:
    toks: list[_Tok]
    item: CatalogueItem | None
    prod_starts: set[int]
    prod_ends: set[int] = field(default_factory=set)  # index just after each product mention of the clause
    sent: int = 0  # index of the sentence (within the piece) the clause starts in


_FULL_STOP_RE = re.compile(r"(?<![.…])[.!।|](?![.…])\s+")


def _sentence_breaks(text: str, toks: list[_Tok]) -> set[int]:
    """Token indices at which a new sentence starts inside one piece of a turn ("Salt one kilo, okay. Soap... nah, skip").
    Empty when the per-sentence tokens do not line up with ``toks`` (a number read across a sentence end)."""
    parts, last = [], 0
    for m in _FULL_STOP_RE.finditer(text):  # a full stop, not a trailing-off pause ("a dozen... no, one tray")
        parts.append(text[last:m.end()])
        last = m.end()
    if last < len(text):
        parts.append(text[last:])
    if len(parts) < 2:
        return set()
    out, pos = set(), 0
    for part in parts:
        pt = _merge_numbers(_normalise(part))
        if [x.text for x in pt] != [x.text for x in toks[pos:pos + len(pt)]]:
            return set()
        pos += len(pt)
        out.add(pos)
    return out if pos == len(toks) else set()


def _split_clauses(toks: list[_Tok], mentions, breaks: set[int] = frozenset()) -> list[_Clause]:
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
        # Round 6.1: a sentence end between the two products is the boundary ("Salt one kilo, okay. Soap... skip"): the
        # "okay" closes the first product's sentence, it does not open the next one
        sb = [k for k in breaks if a_end < k <= b_start]
        if sb:
            cut = max(sb)
        # a word connector ("and", "aur") is preferred over a comma: in "half kg paneer and a dozen... no, one tray of
        # eggs" everything after "and" is about the eggs
        if cut is None:
            words_at = [k for k in range(a_end, b_start) if toks[k].val is None and toks[k].text in _WORD_CONNECTORS]
            if words_at:
                cut = words_at[0] + 1
        for k in range(b_start - 1, a_end - 1, -1) if cut is None else ():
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
        ends = {m[1] - lo for m in run if lo <= m[0] < hi}
        clauses.append(_Clause(toks[lo:hi], run[0][2], starts, ends, sum(1 for b in breaks if b <= lo)))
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
    bare: bool = False  # the price is a leftover bare number (no price word, no unit, no per-unit cue)
    unmarked: bool = False  # the chosen price has no price word / marker ("52", not "for 50 rupees")
    prev_price: tuple | None = None  # (value, per_unit) of the price said before the chosen one in the same clause
    soft_marked: bool = False  # the chosen price is marked only by "for"/"at" ("give for 38"), not by a rupee word
    as_count: bool = False  # a small bare number was read as a count of the product, not its price
    prior_ref: bool = False  # "pehle wala" / "the earlier one": refers to earlier (superseded) terms
    # Round 8: the role the scan gave each number token of the clause (token index -> NUMBER_ROLES value or "price",
    # resolved to unit/total/counter once the engine binds it), and the token positions of the chosen price / quantity
    roles: dict = field(default_factory=dict)
    price_at: int | None = None
    qty_at: int | None = None
    prev_at: int | None = None
    cond: bool = False  # Round 8: the quantity is the condition of the price ("ఐదు కిలోలు తీసుకుంటే 42", "if you take 5 kg")
    qty_corr: bool = False  # Round 8: the clause takes a quantity back and states the new one ("3 kaadu, 4 kilo")

    def relabel(self, idx: int | None, role: str) -> None:
        if idx is not None:
            self.roles[idx] = role


# Round 8: "pack kar do", "pack it" use "pack" as the verb (put it in a bag), never the unit: "do sau. Pack kar do" is Rs 200
# and "pack it", not 200 packs
_PACK_VERB_NEXT = {"kar", "karo", "kardo", "karna", "karke", "kariye", "kijiye", "it", "them", "this", "that", "cheyyi",
                   "cheyandi", "cheyyandi", "chey", "chesi", "up"}


def _is_unit(toks: list[_Tok], k: int) -> bool:
    if not (0 <= k < len(toks) and toks[k].val is None and toks[k].text in _UNITS):
        return False
    return not (toks[k].text in ("pack", "packet") and k + 1 < len(toks) and toks[k + 1].val is None
                and toks[k + 1].text in _PACK_VERB_NEXT)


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


def _scan(toks: list[_Tok], prod_starts: set[int], prod_ends: set[int] = frozenset()) -> _Info:
    n = len(toks)
    used = [False] * n
    qtys: list[tuple[int, Fraction, str | None]] = []
    dist_at: set[int] = set()  # positions of quantities that are distributive ("ek ek kilo", "1 kg each")
    prices: list[tuple[int, Fraction, bool]] = []
    bare_at: set[int] = set()
    soft_at: set[int] = set()
    info = _Info()

    # pass 0: money changed hands, not a price: "change for five hundred", "500 ka chhutta", "vanda ki chillara"
    for i in range(n):
        if toks[i].val is None and toks[i].text in _CHANGE_WORDS:
            for d in (-3, -2, -1, 1, 2, 3):
                k = i + d
                if 0 <= k < n and toks[k].val is not None and all(
                        toks[x].val is None and toks[x].text in _CHANGE_GLUE for x in range(min(i, k) + 1, max(i, k))):
                    used[k] = True
                    # Round 8: "12 wapas" / "55 change" (the number right before a change word, nothing asked for after
                    # it) is the change returned; "100 ka chhutta", "here is 100, change do" is the cash handed over
                    asked = any(toks[x].val is None and toks[x].text in _CHANGE_ASK for x in range(i + 1, min(n, i + 3)))
                    info.roles.setdefault(k, "change_due" if (d == -1 and not asked) else "payment")
    # Round 8: cash handed over: "ye lo 100", "here is 500", "ఇదిగో 300" (a number with no unit right after the handing
    # word) is a payment, never a price or a counteroffer
    for i in range(n - 1):
        if toks[i].val is None and toks[i + 1].val is not None and not used[i + 1] and not _is_unit(toks, i + 2) and (
                toks[i].text in ("idigo", "here", "heres") or (toks[i].text == "is" and i > 0 and toks[i - 1].text == "here")
                or (toks[i].text == "lo" and i > 0 and toks[i - 1].text in ("ye", "yeh", "yah", "yeah"))):
            used[i + 1] = True
            info.roles[i + 1] = "payment"
    # pass 0: negated numbers ("2 kg not 1") and ambiguous alternatives ("fifty or sixty", "2 or 3 kg")
    def neg_role(k: int, unit_after: bool) -> str:
        """Role of a negated number: a quantity taken back when it or the number replacing it carries a unit."""
        nxt_num = next((x for x in range(k + 1, n) if toks[x].val is not None), None)
        prv_num = next((x for x in range(k - 1, -1, -1) if toks[x].val is not None), None)
        if unit_after or any(x is not None and (_is_unit(toks, x + 1) or toks[x].qty_only) for x in (nxt_num, prv_num)):
            return "qty_rejected"
        return "unclear"

    neg_words: set[int] = set()  # Round 8: negation words that only take a quantity back ("3 kaadu, 4 kilo")
    for i in range(n - 1):
        if toks[i].val is None and toks[i].text in ("not",) and toks[i + 1].val is not None:
            used[i + 1] = True
            info.roles[i + 1] = neg_role(i + 1, _is_unit(toks, i + 2))
            if info.roles[i + 1] == "qty_rejected":
                neg_words.add(i)
            if _is_unit(toks, i + 2):
                used[i + 2] = True
    for i in range(n - 1):  # "1 nahi", "1 kilo nahi" (number negated after it)
        if toks[i].val is not None and not used[i]:
            j = i + 2 if _is_unit(toks, i + 1) else i + 1
            if j < n and toks[j].val is None and toks[j].text in _QTY_NEG_AFTER and (
                    j + 1 >= n or toks[j + 1].text not in ("chahiye", "chahie", "chalega", "milega")):
                role = neg_role(i, j == i + 2)
                if toks[j].text not in ("nahi", "nahin") and role != "qty_rejected":
                    continue  # Round 8: "40 kaadu, 38" (a price said wrong) keeps the round-7 reading
                used[i] = True
                info.roles[i] = role
                if role == "qty_rejected":
                    neg_words.add(j)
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
                if toks[x].val is not None:
                    info.roles[x] = "unclear"
            info.roles[j + 1] = "unclear"
            if _is_unit(toks, k):
                used[k] = True
            info.unclear = "quantity" if has_unit else "price"

    # pass 1: explicit price markers and per-unit cues
    for i in range(n):
        t = toks[i]
        if t.val is None or t.qty_only or used[i]:
            continue
        # Round 6.1: Telugu "okkati" (one, each) right next to a price ("సబ్బు ఒక్కటి 35", "పాలు 28 ఒక్కటి") gives the price
        # of one item, like "35 ka ek": a per-unit price, never a quantity of one
        if t.val > 25 and t.val.denominator == 1 and any(
                0 <= k < n and not used[k] and toks[k].val == 1 and toks[k].text in _TE_EACH for k in (i - 1, i + 1)):
            k = i - 1 if (i > 0 and not used[i - 1] and toks[i - 1].val == 1 and toks[i - 1].text in _TE_EACH) else i + 1
            used[i] = used[k] = True
            prices.append((i, t.val, True))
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
            # Round 6.1: "40 mein" is marked like "for 40" (no rupee word): with a quantity it is read per unit when the
            # total reading is implausible ("5 किलो, 40 में?" after "42 a kilo" = Rs 40 a kilo, not Rs 40 for 5 kg)
            soft_at.add(i)
            prices.append((i, t.val, False))
            continue
        if (nxt in ("ka", "ki", "ke") and (i + 2 >= n or (toks[i + 2].val is None and toks[i + 2].text in _COST_TAIL))
                and t.val.denominator == 1):
            used[i] = used[i + 1] = True  # "bais ka hai", "chalees ka": costs that much
            prices.append((i, t.val, False))
            continue
        if prv in _BEFORE_PRICE and not _is_unit(toks, i + 1):
            used[i] = True
            soft_at.add(i)
            # (Round 8: also a fraction: "ninety for one and a half")
            if (prv == "for" and t.val <= 25 and i >= 2 and toks[i - 2].val is not None
                    and toks[i - 2].val > t.val and nxt not in _PRICE_WORDS):
                qtys.append((i, t.val, None))  # "ninety for two": a total for that many, not a price of Rs 2
                continue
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
        if t.val is not None and t.qty_only and t.text in _PAAV_ALL and not _is_unit(toks, i + 1):
            qtys.append((i, t.val, "kg"))  # "pachimirchi pav", "pav ka 95": a quarter kilo
            used[i] = True
        elif t.val is not None and t.qty_only and t.dist and not _is_unit(toks, i + 1):
            qtys.append((i, t.val, None))  # "rendu rendu": a count of each product
            dist_at.add(i)
            used[i] = True
        elif t.val is not None:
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
        if t.val is None and t.text in _TE_ONE_ARTICLE and (i + 1) in prod_starts and not used[i]:
            # Round 6.1: Telugu "oka"/"okka" (a / one) right before the product ("ఒక బ్రెడ్", "okka sabbu") is one of it,
            # like "ek bread" / "one bread"; elsewhere it stays the article ("oka nimisham")
            qtys.append((i, Fraction(1), None))
            used[i] = True
            continue
        if used[i] or t.val is None or t.qty_only or t.val <= 0:
            continue
        nxt = toks[i + 1].text if i + 1 < n else ""
        make = any(toks[k].text == "make" for k in range(max(0, i - 3), i))
        prv = toks[i - 1].text if i > 0 and toks[i - 1].val is None else ""
        if prv in ("all", "sab", "sabhi", "saare", "saaron") and t.val <= 20:
            qtys.append((i, t.val, None))  # "100 for all three": a count of items, not a price
        elif (make or nxt in ("kar", "karo", "kardo")) and t.val <= 20:
            # "make it 2", "do kar do": a count of items, unless it is a plausible price ("pandrah kar do mirchi" for a
            # quarter kilo): left as a bare price for the small-number rule in analyse, which reads it as a count when
            # it is implausible as a price
            prices.append((i, t.val, False))
            bare_at.add(i)
        elif (i + 1) in prod_starts and t.val <= 25:
            qtys.append((i, t.val, None))
        elif t.val == 1 and t.text in ("one", "ek", "okati", "okkati"):
            if i in prod_ends:
                qtys.append((i, t.val, None))  # "పెరుగు ఒకటి", "curd one": one of the product just named
            # otherwise a bare word "one" is a pronoun / article ("a fresh one came"), never a price of Rs 1
        else:
            prices.append((i, t.val, False))
            bare_at.add(i)
        used[i] = True

    for q in qtys:
        info.roles.setdefault(q[0], "qty")
    for p_ in prices:
        info.roles.setdefault(p_[0], "price")
    for k in range(n):
        if toks[k].time_val is not None:
            info.roles[k] = "time"
    if len(prices) >= 2:
        past = {p[0] for p in prices if any(
            toks[k].val is None and toks[k].text in _PAST_WORDS for k in range(p[0] + 1, min(n, p[0] + 3)))}
        if past and any(p[0] not in past for p in prices):
            for k in past:
                info.roles[k] = "price_rejected"
            prices = [p for p in prices if p[0] not in past]
        now = [p for p in prices if any(toks[k].val is None and toks[k].text in _NOW_WORDS
                                        for k in range(max(0, p[0] - 2), min(n, p[0] + 2)) if k != p[0])]
        if len(now) == 1:
            prices = now
    qtys = [q for q in qtys if q[1] > 0]
    if qtys:
        pos, v, u = max(qtys, key=lambda q: q[0])
        info.qty = (v, u)
        info.qty_at = pos
        after_ = [toks[k].text for k in range(pos + 1, min(n, pos + 5)) if toks[k].val is None]
        before_ = [toks[k].text for k in range(max(0, pos - 3), pos) if toks[k].val is None]
        info.cond = bool(set(after_) & _COND_AFTER and ({"toh", "to", "tho"} & set(after_) or set(after_) & {
            "teesukunte", "teeskunte", "tisukunte", "theesukunte", "konte", "kontey"})) or "if" in before_
        info.dist = pos in dist_at
    prices = [p for p in prices if p[1] > 0]
    # "dahi 40 ka, kul 96", "eggs 48. total 138", "perugu 40, mottam 96": an order total said after a product's own price
    # sums the order; it is not a new price for the last product. Alone ("2 kilo, total 88") it is the price as before.
    summary = {i + 1 for i in range(n - 1) if toks[i].val is None and toks[i].text in _TOTAL_WORDS}
    if any(p[0] not in summary for p in prices):
        for p_ in prices:
            if p_[0] in summary:
                info.roles[p_[0]] = "total_price"  # the order total (a sum), never an offer for one product
        prices = [p for p in prices if p[0] not in summary]
    price_at = None
    if prices:
        pos, v, per = max(prices, key=lambda p: p[0])
        info.price, info.per_unit = v, per
        info.price_at = pos
        price_at = len(" ".join(t.text for t in toks[:pos]))
        info.bare = pos in bare_at and len(prices) == 1
        info.unmarked = pos in bare_at
        info.soft_marked = pos in soft_at
        if len(prices) >= 2:
            ppos, pv, pper = sorted(prices, key=lambda p: p[0])[-2]
            info.prev_price = (pv, pper)
            info.prev_at = ppos

    s = " ".join(t.text for t in toks)
    info.corr = bool(_CORR_RE.search(s))
    info.revise = bool(_WAIT_RE.search(s))
    info.earlier = bool(_EARLIER_RE.search(s) and re.search(
        r"\b(was|were|tha|thi|thay|the|not|nahi|nahin|galat|wrong|mistake)\b", s))
    info.discount = bool(_DISC_RE.search(s))
    info.demo = bool(_DEMO_RE.search(s))
    info.prior_ref = bool(_PRIOR_REF_RE.search(s))
    if not re.search(r"[0-9]", s) and info.price is None:
        price_ctx = bool(_PRICE_CTX_RE.search(s))
        if _OOS_STOCK_RE.search(s) or (_OOS_AVAIL_RE.search(s) and not price_ctx):
            info.oos = True
            return info
        # generic "nahi hai" / "nahi milega" / "khatam": decided in analyse (stock-out only before any offer)
        info.oos_soft = bool(_OOS_RE.search(s)) and not price_ctx
        info.oos_any = bool(_OOS_RE.search(s))
    # "skip" / "leave" / "drop" / "remove" alone decline only a product they name ("skip the potatoes", "leave the ghee"),
    # never "skip the bag" / "leave the receipt"
    cm = _CANCEL_RE.search(s)
    if cm and cm.group(0) in _DISCOURSE_CANCEL and price_at is not None and cm.end() <= price_at:
        # "in my days it was... never mind. Make it fifty-two": "never mind" drops what was being said, not the purchase,
        # when a new price follows it in the same breath
        cm = None
    if cm and _non_goods_object(toks, cm.start(), cm.end()):
        cm = None  # Round 8: "cancel the delivery", "Cover vaddu": the decline is about that thing, not the goods
    if cm or any(
            toks[i].text in _DROP_VERBS and ((i + 1) in prod_starts or (
                i + 2 < n and toks[i + 1].text in ("the", "those", "these") and (i + 2) in prod_starts) or (
                # Round 6.1: the product named first in its own clause, then "skip" / "drop" on its own ("ginger I have at
                # home, skip", "soap... nah, skip, I'll order online"): that product is declined. "skip the bag" is not.
                prod_starts and min(prod_starts) < i and toks[i].text in ("skip", "drop", "cancel")
                and (i + 1 >= n or toks[i + 1].text in (",", "it", "that", "this", "please"))
                and not any(toks[k].val is not None for k in range(n))))
            for i in range(n)):
        info.cancel = True
        return info
    info.oos_weak = bool(_OOS_WEAK_RE.search(s) and not re.search(r"[0-9]", s) and info.price is None
                         and info.qty is None)
    if neg_words and info.qty is not None:
        # Round 8 (R8.1 rule 15): a quantity correction ("Aloo 3 kaadu, 4 kilo", "do nahi teen packet", "3 kg not 2"): the
        # negated number is a quantity taken back (never a price, never a second sale) and its "no" refuses nothing
        info.qty_corr = True
        s = " ".join(t.text for k, t in enumerate(toks) if k not in neg_words)
    # "not ok" / "not fine" / "not done" is a refusal, never an acceptance
    s = _NOT_ACCEPT_RE.sub("no", s)
    strong, weak = _last_pos(_STRONG_RE, s), _last_pos(_WEAK_RE, s)
    acc_pos = max(strong, weak)
    rej_pos = _last_pos(_REJECT_RE, s)
    disc_pos = _last_pos(_DISCOUNT_ASK_RE, s)
    if disc_pos >= 0 and strong <= disc_pos and info.price is None:
        # "konchem tagginchi ivvandi": asks for less and accepts nothing (as before for a bare "thoda kam karo", which is
        # not a refusal either: the customer may still accept the price that stands)
        info.reject = rej_pos >= 0
    elif acc_pos >= 0 and acc_pos > rej_pos:
        info.accept = "strong" if strong >= 0 else "weak"
    elif rej_pos >= 0:
        info.reject = True
    if info.unclear == "price":
        info.accept = None
    return info


# Round 6: conditional / bulk and "all together" words after "<number> <unit>" ("das kilo lete ho toh", "two kilo sab
# milake", "aidu kilolu teesukunte") are not an unknown product name.
_NOT_A_PRODUCT = _STOP | _TOGETHER | _SHARED_ANY | _TOTAL_WORDS | _ONLY_WORDS | _REQUEST_WORDS | frozenset("""
lete leta leti loge logi lenge liya liye lijiye lena lun loon lu toh to agar if you take taking buy buying teesukunte
teeskunte tisukunte teesukunta teesukuntanu kontanu konte konnaa konna istara istaru iste ichina ivvali
milake milakar total final last fixed rate bhav daam
bag bags bori bora sack pouch means mean will would comes costs cost becomes""".split())  # Round 8: packaging / verbs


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
                and toks[j].text not in _NOT_A_PRODUCT and toks[j].text not in _UNITS
                and not _STRONG_RE.fullmatch(toks[j].text) and not _WEAK_RE.fullmatch(toks[j].text)):
            return True  # ("ఐదు కిలోలు కట్టు": "kattu" = pack it, not a product)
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
    cond: bool = False  # Round 8: offered only for the quantity ``oq`` (a bulk condition), not for the quantity asked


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
    deferred: bool = False  # the customer put the decision off ("sochta hoon", "let me think"): open, not agreed
    withdrawn_idx: int | None = None  # the agreed offer a customer withdrew from (kept so the same customer can take it back)
    accept_uid: int | None = None
    revisions: list[dict] = field(default_factory=list)
    # Round 6: reasons an open (unagreed) product still needs the owner's review: an unidentified voice said yes, an
    # accepted bundle price was withdrawn, a later price could not be tied to one product. Each forces a pending decision
    # labelled not agreed; none of them ever makes the product agreed.
    checks: list[str] = field(default_factory=list)
    rev_from: int = 0  # index of the first offer made after the latest price revision (older offers were withdrawn)
    # Round 8 (R8.1 rules 12/13): the identified parties who said yes to the goods while no price was on the table
    commit: set = field(default_factory=set)
    by_unknown: bool = False  # Round 8: first named by an unidentified voice (maybe a bystander, not the customer)
    price_unclear: bool = False  # Round 8: a price was said for it but as two alternatives ("fifty or sixty")

    def check(self, s: str) -> None:
        if s not in self.checks:
            self.checks.append(s)

    def note(self, s: str) -> None:
        if s not in self.notes:
            self.notes.append(s)

    def ev(self, uid: int) -> None:
        if uid not in self.evidence:
            self.evidence.append(uid)


def _small_count(price: Fraction, ref: Fraction | None, qty: int | None) -> bool:
    """A small bare number (<= 25 rupees) that cannot be a price for the product: a third or less of the reference unit
    price (latest offer, else the list price) both per unit and as the total for the quantity on the table."""
    if price.denominator != 1 or price > 25 or price <= 0:
        return False
    p = Fraction(_paise(price))
    return bool(ref and ref > 0 and max(p / ref, ref / p) >= 3 and (
        not qty or max(p * 1000 / qty / ref, ref * qty / 1000 / p) >= 3))


def _misfit_price(t: "_T", info: "_Info") -> bool:
    """Round 6.1: a price said WITHOUT naming the product that does not fit the one product under discussion: above Rs 25
    and off by more than 2x from its reference unit price (the latest offer said for it) per unit AND as the total for the
    quantity on the table ("150" after "rice 55 a kilo", 1 kg). Such a number is never tied to that product (it may be
    cash handed over, another item, or a mishearing); it is recorded for a human instead."""
    if info.price is None or info.qty is not None or info.price <= 25 or not t.offers:
        return False  # the first price said for a product is never second-guessed against the list price
    ref = _ref_unit_price(t)
    if not ref or ref <= 0:
        return False
    p = Fraction(_paise(info.price))
    reads = [p] if (info.per_unit or not t.qty) else [p, p * 1000 / t.qty]
    return all(max(r / ref, ref / r) > 2 for r in reads)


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


def _qty_price_basis(price: int, qty: int | None, ref: Fraction | None) -> str:
    """Basis of a bare price said together with a quantity. The total for that quantity, unless the total reading puts the
    unit price at less than half (or more than double) the reference unit price while the per-unit reading is closer."""
    if not qty or qty == 1000 or not ref or ref <= 0 or price <= 0:
        return "total"
    per_unit, total = Fraction(price) / ref, Fraction(price * 1000, qty) / ref
    d_pu, d_tot = max(per_unit, 1 / per_unit), max(total, 1 / total)
    return "per_unit" if d_tot >= 2 and d_pu < d_tot else "total"


def _same_price(o: _O, price: int, basis: str, qty: int | None) -> bool:
    if o.price == price:
        return True
    a, b = _unit_price(o.price, o.basis, o.oq), _unit_price(price, basis, qty)
    return a is not None and b is not None and a == b


def _restates(o: _O, price: int, qty: int | None) -> bool:
    """Round 8: ``price`` is the offer ``o`` said again (the same amount, or the same per-unit price / the same total for
    the quantity ``qty``)."""
    return o.price == price or _same_price(o, price, "per_unit", qty) or _same_price(o, price, "total", qty)


def _standing(t: _T) -> int | None:
    """The latest offer not rejected. Once a counteroffer is refused ("40" / "35?" / "nahi"), the refusing party's own
    earlier offer is what stands again, so a following "ok" accepts it."""
    for k in range(len(t.offers) - 1, -1, -1):
        o = t.offers[k]
        if not o.rejected and not (o.cond and t.qty is not None and o.oq != t.qty):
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
    if t.reopened and k < t.rev_from:
        # owner decision 2: a price from before the revision was withdrawn; "150 ok" after "155 now" is the customer's
        # counteroffer at the old price, never an acceptance of it (and never of the new price)
        return False
    if t.offers[k].by == "unknown" and eff != "customer":
        # round-6 owner policy: an unidentified voice can never stand in for the customer. Terms put forward only by an
        # unidentified voice ("42 do" from nobody known) and then accepted by anyone but the identified customer are not an
        # agreement; the product stays not agreed, pending the owner's decision. (The identified customer accepting an
        # unidentified voice's quote still agrees, capped as before.)
        t.check("the price was proposed by an unidentified speaker; the customer's agreement was not established")
        return False
    if t.reopened and not ("customer" in (eff, t.offers[k].eff) and "unknown" not in (eff, t.offers[k].eff)):
        # owner decision 2: a price revised after an agreement counts only once the CUSTOMER explicitly accepts it (or
        # it is the customer's own new offer); the shopkeeper's "ok" to their own new price, or an unclear voice, is not
        t.note("the revised price has not been accepted by the customer")
        return False
    t.state, t.agreed_idx, t.accept_eff, t.accept_uid = "AGREED", k, eff, uid
    t.ev(uid)
    t.ev(t.offers[k].uid)
    return True


# --------------------------------------------------------------------------- #
# Finalisation
# --------------------------------------------------------------------------- #
def _finalise(t: _T, ended: bool, last_uid: int | None = None, last_marked: bool = False) -> Txn:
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
    # Round 8 (R8.1 rules 12/13): a quantity with no price ever quoted asks for a decision only when BOTH parties
    # committed to the goods ("chana bhi de do" / "haan, de deta hoon"): the owner must set the price (never zero, never
    # the list price, never agreed). An inquiry with a quantity and no commitment leaves nothing to approve.
    priced = bool(t.offers or (bnd and bnd.offers) or t.price_unclear)
    committed = {"customer", "shopkeeper"} <= t.commit
    if t.state == "NEGOTIATING" and not priced and committed:
        notes.append("goods committed by both sides but no price was stated; the owner must set the price")
    needs = t.state == "AGREED" or (
        ended and t.state == "NEGOTIATING" and (priced or (t.qty is not None and committed))
    ) or bool(bnd and bnd.status == "accepted" and t.state == "NEGOTIATING") or (t.reopened and t.state == "NEGOTIATING") or (
        t.deferred and t.state == "NEGOTIATING")
    if t.checks and t.state in _OPEN:
        needs = True
        notes.extend(t.checks)
    # Round 8: a live negotiation whose price is contested (the customer countered or asked for less and the shopkeeper
    # answered with a price, or both parties put prices on the table) and that nobody has accepted is a "Not agreed"
    # pending decision even before the conversation ends (owner decision 1); an uncontested live quote is not, and
    # neither is a haggle whose latest turn put a new price on the table (still going on: "350?" / "No, 380 only").
    by_ = {o.eff for o in t.offers if o.eff in _ROLES and not o.rejected} | {o.eff for o in t.offers if o.eff in _ROLES}
    # ("contested" = offers from both parties -- at least three (a full counter round), or two followed by an annotated
    # interruption ("[phone]") -- or a discount request the shopkeeper answered followed by such an interruption; one
    # offer each and a "hmm" is not yet a stall)
    if (not ended and t.state == "NEGOTIATING" and t.offers and t.offers[-1].uid != last_uid and (
            (len(by_) == 2 and (len(t.offers) >= 3 or last_marked)) or (
            "customer asked for a discount; no new price was stated" in t.notes and "shopkeeper" in by_
            and last_marked))):
        needs = True
        notes.append("the price was contested and not agreed")
    if t.by_unknown and t.state == "NEGOTIATING" and (t.offers or (bnd and bnd.offers)):
        needs = True
        notes.append("the product was asked for by an unidentified speaker; a price was quoted but not agreed")
    if t.deferred and t.state == "NEGOTIATING":
        notes.append("customer deferred the decision; the price on the table was not agreed")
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
    short_forms = _short_forms(index)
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

    def cancel(t: _T, eff: str, reason: str, note: str | None, uid: int, only: bool = False) -> None:
        """Cancel ``t`` (and, unless ``only``, every product sharing its bundle price). ``only``: ONE named product of a
        bundle is declined or out of stock ("chai patti rehne do" after "dono milake 160"): the bundle price is withdrawn,
        the other products stay open with no price (the split was never stated, so none is invented)."""
        if only and t.bundle is not None and len(t.bundle.members) > 1:
            b = t.bundle
            was_accepted = b.status == "accepted"
            b.status = "cancelled"
            for m in b.members:
                m.bundle = None
                if m is not t and m.state in _OPEN:
                    m.note(f"the price for several products together was withdrawn when {t.item.name} was dropped")
                    if was_accepted:
                        m.check("an accepted price for several products together was withdrawn; this product has no "
                                "agreed price now")
                    m.ev(uid)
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
        t.withdrawn_idx, t.agreed_idx = t.agreed_idx, None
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
                basis = _qty_price_basis(price, t.qty, _ref_unit_price(t)) if info.unmarked else "total"
            else:  # a bare price: per unit or the total, whichever fits the agreed unit price ("2 kg ... 80 ok ... 45 now")
                basis = _bare_basis(price, t.qty, _ref_unit_price(t), cur.basis)
            if not _same_price(cur, price, basis, t.qty):
                t.revisions.append({"from_price_paise": cur.price, "from_basis": cur.basis, "from_utterance_id": cur.uid,
                                    "to_price_paise": price, "to_basis": basis, "utterance_id": uid, "by": role})
                t.state, t.agreed_idx, t.accept_eff, t.accept_uid = "NEGOTIATING", None, None, None
                t.reopened = True
                t.rev_from = len(t.offers)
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
        if info.accept and unident_now[0]:
            if standing and last.uid != uid:
                unverified(list(bd.members), uid, text_now[0])
            return True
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

    turn_text: dict[int, str] = {}  # Round 8: raw text of each turn of a known party
    nongoods_turns: set[int] = set()  # Round 8: turns that spoke only about a non-goods thing (bag, delivery)
    num_log: list[tuple] = []  # Round 8: (utterance, clauses, infos) of every scanned piece, for the number roles
    bundles_all: list[_B] = []
    unident_now = [False]  # the current piece was said by a voice with no speaker role
    text_now = [""]
    turn_log: list[tuple[int, str]] = []  # (utterance id, role) of each non-empty turn, in order

    def unverified(ts: list[_T], uid: int, text: str) -> None:
        """An unidentified voice said yes to terms a known party offered: never an acceptance (round-6 owner policy).
        The products stay unagreed with a pending decision and the mention is recorded as unresolved."""
        for x in ts:
            x.check("an unidentified speaker said yes; the customer's acceptance was not established")
            x.ev(uid)
        unresolved.append({"utterance_id": uid, "text": text[:120],
                           "reason": "acceptance by an unidentified speaker is not counted"})

    def misfit(t: _T, uid: int, text: str, info: _Info) -> None:
        """A product-less price that does not fit the one product under discussion (``_misfit_price``): not applied."""
        t.ev(uid)
        if t.state in _OPEN:
            t.check("a later price named no product and does not fit this product; it was not applied")
        else:
            t.note("a later price named no product and does not fit this product; it was not applied")
        unresolved.append({"utterance_id": uid, "text": text[:120], "price_paise": _paise(info.price),
                           "reason": "a price names no product and does not fit the product under discussion"})

    def answered_offers(uid: int, role: str, eff: str) -> list[_T]:
        """The products whose standing offer a generic "ok"/"theek hai"/"sare" (no product, no number) accepts: those the
        other party's latest turn addressed (round-6 owner policy: it accepts only the offer(s) of the turn it directly
        answers, never products priced or pending in earlier turns)."""
        other = "shopkeeper" if role == "customer" else "customer"
        ans = next((i for i, r in reversed(turn_log) if i != uid and r == other), None)
        if ans is None:
            return []
        out: list[_T] = []
        for x in txns:
            if x.state not in _OPEN or ans not in x.evidence:
                continue
            if x.bundle is not None:
                b = x.bundle
                lo = b.offers[-1] if b.offers else None
                if b.status == "open" and lo is not None and not lo.rejected and _other(lo, eff):
                    out.append(x)
                continue
            st = _standing(x)
            if st is not None and _other(x.offers[st], eff) and x.offers[st].eff != "unknown":
                out.append(x)
        return out

    def revived(pid: int | None, info: _Info, role: str, uid: int) -> _T | None:
        """Round 6.1: the customer declined a product over its price ("रहने दो, महंगे हैं") and the shopkeeper's very next
        turn offers it for less ("अच्छा 55 ले लो"): the same negotiation is open again with the lower price on the table
        (never a second transaction). It is only an offer: the customer must still accept it explicitly. A walk-away
        ("bye", "other shop") or a withdrawal after agreeing is never revived this way; several declined products are
        not guessed between."""
        if role != "shopkeeper" or info.price is None or (info.cancel or info.oos or info.unclear or info.demo) or len(
                turn_log) < 2 or turn_log[-2][1] != "customer":
            return None
        prev = turn_log[-2][0]
        cand = [x for x in txns if x.state == "CANCELLED" and x.cancel_reason == "customer_declined"
                and x.cancel_eff == "customer" and x.evidence and x.evidence[-1] == prev and x.offers
                and (pid is None or x.item.product_id == pid)]
        if len(cand) != 1 or (pid is None and n_open() > 0):
            return None
        x = cand[0]
        st = _standing(x)
        ref = _unit_price(x.offers[st].price, x.offers[st].basis, x.offers[st].oq) if st is not None else None
        pz = _paise(info.price)
        new_up = Fraction(pz) if info.per_unit or not x.qty else Fraction(pz * 1000, x.qty)
        if ref is None or not (Fraction(pz) < ref or new_up < ref):
            return None
        x.state, x.cancel_eff, x.cancel_reason = "NEGOTIATING", None, None
        x.note("the customer declined, then the shopkeeper offered a lower price; not agreed unless the customer accepts")
        return x

    pieces = []
    for u in list(utterances or []):
        text = _strip_asides(u.text) if isinstance(getattr(u, "text", None), str) else ""
        pieces += [(u, seg) for seg in _lead_split(text, index)]
    heard_gap: set[int] = set()
    for u, text in pieces:
        if (u.id not in heard_gap and isinstance(getattr(u, "text", None), str) and _INAUDIBLE_RE.search(u.text)
                and _role(u) in _ROLES):
            # Round 6.1: a known party's reply was not heard while the other party's offer stands ("make it 140" ...
            # "[inaudible]"): whatever was said is never filled in (no acceptance, no refusal), but the product cannot be
            # left as a plain live quote either: it asks for the owner's decision, not agreed
            heard_gap.add(u.id)
            lo = latest_open()
            st = _standing(lo) if lo is not None else None
            if st is not None and lo.offers[st].eff in _ROLES and lo.offers[st].eff != _role(u):
                lo.check("a reply to the offer on the table was not heard; confirm it with the customer")
                lo.ev(u.id)
        pairs = _normalise_pairs(text)
        raw = [w for w, _src in pairs]
        if not raw:
            continue
        uid = u.id
        eff = _eff(u)
        unident_now[0], text_now[0] = _role(u) == "unknown", text
        if _role(u) in _ROLES and (not turn_log or turn_log[-1][0] != uid):
            turn_log.append((uid, _role(u)))
            turn_text[uid] = u.text if isinstance(u.text, str) else ""
        spoke.add(eff)
        last_eff = eff
        toks = _merge_numbers(raw, [x for _w, x in pairs])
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

        mentions = [m for m in _find_products(toks, index) if not _person_descriptor(toks, m[1]) and not (
            # Round 8 (R8.1 rule 14): "my milk delivery", "doodh ki delivery": a service, not an order of the product
            m[1] < len(toks) and toks[m[1]].val is None and toks[m[1]].text in ("delivery", "deliveries"))]
        if txns:
            mentions = _context_mentions(toks, mentions, short_forms, [x.item for x in txns])
        mentions = _paav_measure(toks, mentions, txns)
        ctx_pids = {m[2].product_id for m in mentions} | {x.item.product_id for x in last_listed if x.state in _OPEN} | {
            x.item.product_id for x in txns if x.state in _OPEN and x.bundle is not None and x.bundle.status != "cancelled"}
        if len(ctx_pids) >= 2:
            # Telugu "rendu" = "both" (not the number 2) before "kuda" or right before a price, with 2+ products in context
            for i in range(len(toks) - 1):
                a, b = toks[i], toks[i + 1]
                if a.text in _RENDU and a.val == 2 and (
                        (b.val is None and b.text in _RENDU_BOTH_NEXT)
                        or (b.val is not None and b.val > 25 and not b.qty_only and not _is_unit(toks, i + 2))):
                    toks[i] = _Tok("rendu_both")
        clauses = _split_clauses(toks, mentions, _sentence_breaks(text, toks))
        infos = [_scan(c.toks, c.prod_starts, c.prod_ends) for c in clauses]
        num_log.append((u, clauses, infos))
        if any(i.accept for i in infos) and _accept_after_aside(u.text):
            # Round 8: the "ok" was said after a marker that the speaker is on the phone / talking to someone else
            # ("(phone lo) Haa amma cheppu... sare sare, vachestunna"): it is not said to the counter, so it accepts
            # nothing; the product under discussion asks for the owner's decision instead
            for i in infos:
                i.accept = None
            lo = latest_open()
            if lo is not None and (lo.offers or (lo.bundle is not None and lo.bundle.offers)):
                lo.check("a yes was said during a phone call or to someone else; confirm it with the customer")
        if _CUT_OFF_RE.search(text) and any(i.accept for i in infos):
            # the turn breaks off mid-word ("theek... nah—"): what followed the "ok" was never heard, so it is not an
            # acceptance (missing speech is never filled in); the product under discussion asks for a decision instead
            for i in infos:
                i.accept = None
            lo = latest_open()
            if lo is not None and lo.offers:
                lo.check("the acceptance was cut off; confirm it with the customer")
        # Item prices followed by their sum with no "total" word ("bread forty-five, perugu forty, eighty-five"): the
        # last number is the bill, not a new price for the last product.
        pk = [k for k, c in enumerate(clauses) if c.item is not None and infos[k].price is not None]
        if len(pk) >= 2 and infos[pk[-1]].prev_price is not None and not infos[pk[-1]].per_unit:
            li, bill = infos[pk[-1]], Fraction(0)
            for k in pk:
                v, per = li.prev_price if k == pk[-1] else (infos[k].price, infos[k].per_unit)
                if per:
                    ot = open_for(clauses[k].item.product_id)
                    q = (_to_milli(infos[k].qty[0], infos[k].qty[1], clauses[k].item.unit)[0] if infos[k].qty
                         else (ot.qty if ot is not None and ot.qty else 1000))
                    v = v * q / 1000
                bill += v
            if bill == li.price:
                li.price, li.per_unit = li.prev_price
                li.bare = li.unmarked = False
                li.relabel(li.price_at, "total_price")  # the bill (a sum of the item prices), not an offer
                li.price_at = li.prev_at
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
        lead_accept = (0 < len(lead_toks) <= 4 and all(x.val is None for x in lead_toks) and _role(u) in _ROLES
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
        # Choosing one product while declining another in the same customer turn ("nune vaddu, panchadara matram
        # ivvandi", "basmati vaddu, sirf dhaniya", "leave the ghee, just the dal") takes the chosen product at the price on
        # the table: an acceptance of its standing offer (never of a price nobody offered).
        if _role(u) == "customer" and any(i.cancel for c, i in zip(clauses, infos) if c.item is not None):
            for c, i in zip(clauses, infos):
                if (c.item is not None and not (i.cancel or i.reject or i.accept or i.unclear) and i.price is None
                        and i.qty is None and any(x.text in _ONLY_WORDS for x in c.toks)):
                    i.accept = "weak"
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

        # The order total repeated with no product named ("ठीक है, दोनों दे दो। एक सौ पैंसठ हुए ना?", "theek hai, ek sau
        # baavan, le lo", "sare, nuta padihenu, teesko", "forty theek hai"): when it equals the sum of the prices standing for
        # the products named together (each for its quantity) it is a check of the bill, not a new price or a bundle. With an
        # acceptance it accepts each of those standing offers; otherwise it changes nothing.
        if (len(clauses) == 1 and clauses[0].item is None and infos[0].price is not None and not infos[0].per_unit
                and infos[0].qty is None and not (infos[0].cancel or infos[0].oos or infos[0].unclear or infos[0].demo)):
            cand = []
            for x in last_listed:
                if x.state in _OPEN and x.bundle is None and all(y is not x for y in cand):
                    cand.append(x)
            sum_ok = len(cand) >= 2
            bill = 0
            for x in cand if sum_ok else []:
                st = _standing(x)
                o = x.offers[st] if st is not None else None
                up = _unit_price(o.price, o.basis, o.oq) if o is not None else None
                if up is None:
                    sum_ok = False
                    break
                q = x.qty or 1000
                bill += o.price if (o.basis == "total" and o.oq == q) else _round_half_up(up * q / 1000)
            if sum_ok and bill == _paise(infos[0].price):
                if infos[0].accept and eff != "unknown":
                    for x in cand:
                        if _try_accept(x, eff, uid, None, "total"):
                            x.note("the order total was repeated and accepted")
                    last_decisive = eff
                continue
        # a distributive quantity with no product named ("rendu rendu ivvandi", "do do de do" after two products were
        # priced together) applies to each product named together in the latest product turn
        if (len(clauses) == 1 and clauses[0].item is None and infos[0].dist and infos[0].qty is not None
                and infos[0].price is None and not (infos[0].cancel or infos[0].oos or infos[0].unclear)):
            cand = []
            for x in last_listed:
                if x.state in _OPEN and x.bundle is None and all(y.item.product_id != x.item.product_id for y in cand):
                    cand.append(x)
            if len(cand) >= 2:
                clauses = [_Clause(clauses[0].toks, x.item, set()) for x in cand]
                infos = [replace(infos[0]) for _ in cand]
                for x in cand:
                    x.note("one quantity was said for several products (each)")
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
        # The same holds after the products were priced one by one when the total is said for "both" / "together"
        # ("दोनों का 190 कर दो", "rendu kalipi 90 ivvandi", "both for 80?"): a bundle counteroffer, split never invented;
        # "both" needs exactly two products, and an unidentified voice never turns known offers into a bundle.
        together = bool((shared_cue - _SHARED_EACH) or (words & _TOGETHER))
        n_listed = len({x.item.product_id for x in last_listed})
        if (len(clauses) == 1 and clauses[0].item is None and infos[0].price is not None and not infos[0].per_unit
                and infos[0].qty is None and infos[0].unclear is None and not infos[0].demo and not infos[0].cancel
                and not infos[0].oos and not _unknown_product(clauses[0].toks)
                and n_listed >= 2
                and all(x.state in _OPEN and x.bundle is None for x in last_listed)
                and (all(not x.offers for x in last_listed) or (
                    together and eff != "unknown" and not (shared_cue and shared_cue <= _SHARED_TWO and n_listed != 2)))
                and not (role != "shopkeeper" and _LEAVE_RE.search(joined))):
            bd = _B(members=list(last_listed))
            bundles_all.append(bd)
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

        # The customer puts the decision off ("sochta hoon... aur kuch dekhta hoon pehle", "let me think about it",
        # "alochistanu"): the negotiation is over for now without agreement. Open products with a price on the table get
        # a pending decision labelled not agreed (owner decision 1), never a sale and never a cancellation.
        if (role == "customer" and (not _LEAVE_RE.search(joined) or _CUST_LATER_RE.search(joined)) and (_CUST_THINK_RE.search(joined) or (
                _CUST_LATER_RE.search(joined) and not any(i.accept for i in infos)))
                and all(i.price is None and i.qty is None for i in infos)):
            # Round 8: the same turn may decline another product by name ("Chai patti baad mein dekhenge. Aur surf rehne
            # do"): that product is declined (an agreed one is withdrawn, same transaction); only the rest is deferred
            declined = {c.item.product_id for c, i in zip(clauses, infos) if c.item is not None and i.cancel}
            for pid_ in declined:
                ag_ = next((x for x in reversed(txns) if x.item.product_id == pid_ and x.state == "AGREED"), None)
                if ag_ is not None:
                    withdraw(ag_, eff, uid)
                elif open_for(pid_) is not None:
                    cancel(open_for(pid_), eff, "customer_declined", None, uid, only=True)
            for x in txns:
                if x.item.product_id in declined:
                    continue
                if x.state in _OPEN and (x.offers or (x.bundle is not None and x.bundle.offers)):
                    x.deferred = True
                    x.ev(uid)
            continue
        # explicit walk-away by the customer cancels everything still open
        if (role != "shopkeeper" and _LEAVE_RE.search(joined) and not any(i.accept for i in infos)
                and not (role == "customer" and _CUST_LATER_RE.search(joined))):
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
        # Round 6.1: in a turn naming several products, a small bare number after a product that cannot be its price is a
        # count ("సబ్బు రెండు", "sabun 4", "పాలు రెండు" in an order list): never a price, and never a price shared by the
        # products named before it (which would make the whole order a "bundle" of Rs 2)
        if len({c.item.product_id for c in clauses if c.item is not None}) >= 2:
            for c, i in zip(clauses, infos):
                if (c.item is not None and i.bare and i.qty is None and i.price is not None and not i.unclear
                        and not i.per_unit):
                    ot = open_for(c.item.product_id)
                    ref = _ref_unit_price(ot) if ot is not None else (
                        Fraction(c.item.price_paise) if c.item.price_paise else None)
                    if _small_count(i.price, ref, ot.qty if ot is not None else None):
                        i.qty, i.price, i.bare, i.unmarked, i.as_count = (i.price, None), None, False, False, True
                        i.relabel(i.price_at, "qty")
                        i.qty_at, i.price_at = i.price_at, None
        # Round 6.1: the shopkeeper's "Eggs 48 tray" / "bread 45 packet" is the price of one pack, not an order of 48 packs:
        # a count-unit "quantity" over 25 said by the shopkeeper for a product whose quantity is already known, within
        # half to double of its list (or latest) unit price, is read as that per-unit price
        if _role(u) == "shopkeeper":
            for c, i in zip(clauses, infos):
                if c.item is None or i.qty is None or i.price is not None or i.unclear or i.dist:
                    continue
                v, unit = i.qty
                fam = _FAMILY.get(unit) if unit else None
                ot = open_for(c.item.product_id)
                if (unit is None or (fam and fam[0] in ("mass", "vol")) or _FAMILY.get(c.item.unit, (None,))[0] in ("mass", "vol")
                        or v.denominator != 1 or v <= 25 or ot is None or ot.qty is None or ot.qty == v * 1000):
                    continue
                ref = _ref_unit_price(ot)
                pz = Fraction(_paise(v))
                if ref and ref > 0 and max(pz / ref, ref / pz) <= 2:
                    i.qty, i.price, i.per_unit = None, v, True
                    i.relabel(i.qty_at, "price")
                    i.price_at, i.qty_at = i.qty_at, None
                    ot.note("a number with a pack unit was read as the price of one pack")
        groups: list[tuple[list[int], int]] = []  # (clause indices, bundle total in paise)
        grp_of: dict[int, int] = {}
        pcs = [k for k, c in enumerate(clauses) if c.item is not None]
        if len({clauses[k].item.product_id for k in pcs}) >= 2:
            allp = [k for k, i in enumerate(infos) if i.price is not None]
            run: list[int] = []
            for k in pcs:
                i = infos[k]
                if i.price is None:
                    # a product with its own answer ("kandipappu sare, pesara pappu 120 ki ivvandi") is not part of the
                    # next product's price
                    run = [] if (i.accept or i.reject or i.cancel or i.oos) else run + [k]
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
                        if (len({clauses[r].item.product_id for r in run + [k]}) >= 2
                                and len({clauses[r].sent for r in run + [k]}) == 1):
                            # (never across a sentence end: "Apple nakko. Kele 55 mein dedo." is two moves)
                            infos[k].accept = None  # "aloo aur pyaaz 150 mein de do": the "de do" goes with the bundle
                            for r in run + [k]:
                                grp_of[r] = len(groups)
                            groups.append((run + [k], _paise(i.price)))
                            i.price = None
                run = []
            # Round 8: item prices followed in the SAME turn by one price for "both" / "together" / "kalipi" ("Bread
            # forty-five, eggs forty-eight... take both for ninety", "Pasupu 35, karam 45. Rendu kalipi 75 ki istha"):
            # the last price is one combined offer for the products of the turn (a bundle, split never invented); each
            # product keeps its own item price. Accepting the combined price never agrees a single product.
            lk = pcs[-1]
            li = infos[lk]
            if (not groups and eff != "unknown" and li.price is not None and li.prev_at is not None
                    and li.price_at is not None and not li.per_unit and li.unclear is None
                    and all(infos[k].price is not None or k == lk for k in pcs)
                    and any(x.val is None and (x.text in (_SHARED_TWO | _TOGETHER) or x.text == "rendu_both")
                            for x in clauses[lk].toks[li.prev_at + 1:li.price_at + 1])):
                ids = {clauses[k].item.product_id for k in pcs}
                if len(ids) >= 2 and not (ids and len(ids) != 2 and not (words & _TOGETHER)):
                    total = _paise(li.price)
                    li.relabel(li.price_at, "price")
                    li.price, li.per_unit = li.prev_price
                    li.price_at = li.prev_at
                    li.accept = None
                    for k in pcs:
                        grp_of[k] = 0
                    groups.append((list(pcs), total))
        grp_ts: list[list[_T]] = [[] for _ in groups]
        listed: list[_T] = []

        for k, clause in enumerate(clauses):
            info = infos[k]
            has_num = info.qty is not None or info.price is not None
            if clause.item is not None:
                pid = clause.item.product_id
                wt = latest_closed(pid) if open_for(pid) is None else None
                if (wt is not None and wt.state == "CANCELLED" and wt.cancel_reason == "customer_withdrew"
                        and wt.withdrawn_idx is not None and wt.cancel_eff == "customer" and eff == "customer"
                        and info.accept and not (info.cancel or info.reject or info.oos or info.unclear)):
                    # The customer takes back a product they had just withdrawn ("basmati vaddu actually" ... "no wait,
                    # basmati kuda ivvandi, 115 ok"): the same sale at the terms both sides had agreed, only when the
                    # customer says so explicitly and repeats no other price or quantity. Never a second transaction.
                    o = wt.offers[wt.withdrawn_idx]
                    pz = _paise(info.price) if info.price is not None else None
                    q = _to_milli(info.qty[0], info.qty[1], wt.item.unit)[0] if info.qty is not None else None
                    if (pz is None or o.price == pz or _same_price(o, pz, "per_unit", wt.qty)
                            or _same_price(o, pz, "total", wt.qty)) and (q is None or q == wt.qty):
                        wt.state, wt.agreed_idx, wt.accept_eff, wt.accept_uid = "AGREED", wt.withdrawn_idx, eff, uid
                        wt.withdrawn_idx, wt.cancel_eff, wt.cancel_reason = None, None, None
                        wt.notes = [x for x in wt.notes if x != "customer withdrew after agreeing"]
                        wt.note("customer withdrew, then took the product back at the agreed price")
                        wt.ev(uid)
                        if wt in touched:
                            touched.remove(wt)
                        touched.append(wt)
                        last_decisive = eff
                        continue
                if info.qty_corr and open_for(pid) is None and k not in grp_of:
                    # Round 8 (R8.1 rule 15): "Aloo 3 kaadu, 4 kilo" after aloo was agreed corrects the quantity of THAT
                    # sale in place (same key, per-unit terms kept, a total re-checked downstream); never a second sale.
                    # An unidentified voice never changes agreed terms (recorded for a human instead).
                    ct = latest_closed(pid)
                    if ct is not None and ct.state == "AGREED":
                        if eff == "unknown":
                            unresolved.append({"utterance_id": uid, "text": text[:120],
                                               "reason": "an unidentified speaker corrected the quantity of an agreed sale",
                                               "qty_milli": _round_half_up(info.qty[0] * 1000)})
                        else:
                            correct(ct, info, eff, role, uid)
                        last_decisive = eff
                        continue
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
                same_qty = (info.qty is not None and info.price is None and ct is not None and ct.qty is not None
                            and _to_milli(info.qty[0], info.qty[1], ct.item.unit)[0] == ct.qty)
                # Round 8: the agreed terms restated with the product ("Fine, forty-two, pack two kilo onions" after
                # forty-two was agreed for two kilo): the same price (per unit or as the total for the agreed quantity)
                # and no other quantity is the same sale, never a second transaction
                same_terms = (ct is not None and ct.state == "AGREED" and ct.agreed_idx is not None
                              and info.price is not None and not info.unclear
                              and (info.qty is None or (ct.qty is not None and _to_milli(
                                  info.qty[0], info.qty[1], ct.item.unit)[0] == ct.qty))
                              and _restates(ct.offers[ct.agreed_idx], _paise(info.price), ct.qty))
                if (same_terms and k not in grp_of and not (info.cancel or info.oos or info.reject or info.discount)
                        and not any(x.text in _MORE_WORDS for x in clause.toks)):
                    ct.ev(uid)
                    continue
                if (ct is not None and ct.state == "AGREED" and (not has_num or same_qty) and k not in grp_of
                        and not (info.cancel or info.oos or info.reject or info.discount or info.unclear)
                        and not any(x.text in _MORE_WORDS for x in clause.toks)):
                    # the agreed product named again without numbers ("sugar le leta hoon", "onions, pack them"): a
                    # reference to the same sale, never a second (empty) transaction. "aur aloo" / "one more" asks
                    # for more and still opens a new transaction. The same quantity repeated ("done, two bread") is the
                    # same sale too.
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
                if (t is None and latest_closed(pid) is None and not has_num and eff in _ROLES
                        and k + 1 < len(clauses) and clauses[k + 1].item is not None
                        and clauses[k + 1].item.product_id != pid
                        and [x.text for x in clause.toks if x.val is None and x.text not in (",", ".", "...")][
                            -1:] in (["kaadu"], ["kadu"], ["nahi"], ["nahin"], ["not"], ["no"])
                        and len([x for x in clause.toks if x.val is None]) <= 4):
                    # Round 8 (R8.1 rule 15): a product correction ("Tamata kaadu, ullipaya 2 kilo", "पनीर नहीं, घी",
                    # "పనీర్ కాదు, నెయ్యి"): the terms go to the corrected product; the rejected one gets no transaction
                    continue
                if (t is None and latest_closed(pid) is None and role == "customer" and not has_num
                        and any(i2.cancel for c2, i2 in zip(clauses, infos) if c2.item is not None and c2 is not clause)
                        and not (info.accept or info.reject or info.cancel or info.oos or info.unclear or info.discount)
                        and len(clause.toks) >= 5 and not any(x.text in _REQUEST_WORDS for x in clause.toks)):
                    # a product named only as part of the reason for declining another ("leave it, my daughter-in-law
                    # will make it at home from milk") is not asked for: no transaction
                    continue
                if t is None:
                    t = revived(pid, info, role, uid)
                if t is None:
                    counts[pid] = counts.get(pid, 0) + 1
                    t = _T(item=clause.item, key=f"{pid}:{counts[pid]}")
                    txns.append(t)
                    if _role(u) == "unknown":
                        # Round 8: a product first asked about by an unidentified voice is recorded for a human; it gets a
                        # line only if a known party takes it up (and then asks for a decision, never silently agreed)
                        t.by_unknown = True
                        unresolved.append({"utterance_id": uid, "text": text[:120],
                                           "reason": "a product asked about by an unidentified speaker"})
                if k in grp_of:
                    grp_ts[grp_of[k]].append(t)
                if t not in listed:
                    listed.append(t)
                if k in dist_k:
                    t.note("one quantity was said for several products (each)")
            else:
                if any(x.val is None and x.text in _NON_GOODS for x in clause.toks) and not info.cancel:
                    # Round 8 (R8.1 rule 14): "Want a carry bag? Two rupees." -- a price or quantity about a non-goods
                    # thing is never a term of a product; a following generic "ok" answers it and accepts nothing
                    for k2 in list(info.roles):
                        if info.roles[k2] in ("price", "qty"):
                            info.roles[k2] = "other"
                    nongoods_turns.add(uid)
                    continue
                last_t = touched[-1] if touched else None
                if (last_t is not None and last_t.state == "AGREED" and last_t.agreed_idx is not None and has_num
                        and eff != "unknown" and len(clauses) == 1
                        and (info.price is None or _restates(last_t.offers[last_t.agreed_idx], _paise(info.price),
                                                             last_t.qty))
                        and (info.qty is None or (last_t.qty is not None and _to_milli(
                            info.qty[0], info.qty[1], last_t.item.unit)[0] == last_t.qty))
                        and not (info.cancel or info.oos or info.reject or info.unclear or info.discount or info.demo
                                 or info.corr or info.earlier or info.revise or info.qty_corr)
                        and not _unknown_product(clause.toks)):
                    # Round 8: a product-less turn that restates the terms of the sale just agreed ("Haan 4 kilo, 38
                    # wala" right after potatoes were settled at 4 kilo for 38) confirms THAT sale; it is never an offer
                    # for another product still open
                    last_t.ev(uid)
                    continue
                t = latest_open()
                skip_unknown = (role == "customer" or (role in _ROLES and bool(_HOLD_RE.match(joined)))) and any(
                    x.state in _OPEN and not x.by_unknown for x in txns)
                if t is not None and t.by_unknown and skip_unknown:
                    # Round 8: "Okka nimisham amma. Bag 1300." -- the shopkeeper puts the unidentified voice's question on
                    # hold ("one minute") and goes on with the customer: the numbers are not for the product that voice
                    # asked about, but for the customer's own open product
                    t = next(x for x in reversed(touched) if x.state in _OPEN and not x.by_unknown)
                elif t is not None and t.by_unknown and role == "customer":
                    t = None  # the customer's product-less words are never about the product a bystander asked for
                if t is None and info.qty_corr and not (info.cancel or info.oos or info.unclear or info.demo):
                    # Round 8 (R8.1 rule 15): a product-less quantity correction after an agreement ("2 kaadu, 3 kilo")
                    # corrects the one agreed sale; with several agreed sales it is not guessed (unresolved)
                    ags = [x for x in txns if x.state == "AGREED"]
                    if len(ags) == 1 and eff != "unknown":
                        correct(ags[0], info, eff, role, uid)
                        last_decisive = eff
                        continue
                    if ags:
                        unresolved.append({"utterance_id": uid, "text": text[:120], "qty_milli": _round_half_up(
                            info.qty[0] * 1000), "reason": "a quantity correction names no product and several agreed "
                                                          "products (or an unidentified speaker) are involved"})
                        continue
                if t is None and has_num:
                    t = revived(None, info, role, uid)
                if (t is None and info.qty is not None and info.price is None and eff != "unknown" and len(clauses) == 1
                        and not (info.cancel or info.oos or info.unclear or info.demo or info.reject or info.dist
                                 or info.earlier or info.corr or _unknown_product(clause.toks))):
                    # Round 6.1: the quantity said right after a per-unit price was agreed without one ("Okay, forty-two
                    # for you. How much?" ... "Two kilo."): it completes that sale (the agreed per-unit price is unchanged).
                    # Only for the one agreed sale that was touched last and has no quantity yet; anything else is not
                    # guessed (recorded below as an unidentified quantity).
                    ag = next((x for x in reversed(touched)), None)
                    if (ag is not None and ag.state == "AGREED" and ag.qty is None and ag.agreed_idx is not None
                            and ag.offers[ag.agreed_idx].basis == "per_unit"
                            and sum(1 for x in txns if x.state == "AGREED" and x.qty is None) == 1):
                        q, mism = _to_milli(info.qty[0], info.qty[1], ag.item.unit)
                        if q > 0 and not mism:
                            ag.qty = q
                            ag.note("quantity stated after the per-unit price was agreed")
                            ag.ev(uid)
                            last_decisive = eff
                            continue
                if (info.accept and not has_num and len(clauses) == 1 and _role(u) in _ROLES
                        and not (info.cancel or info.reject or info.oos or info.unclear or info.discount or info.demo)):
                    other_ = "shopkeeper" if _role(u) == "customer" else "customer"
                    ans_ = next((i_ for i_, r_ in reversed(turn_log) if i_ != uid and r_ == other_), None)
                    if ans_ in nongoods_turns:
                        continue  # Round 8: the "ok" answers the bag / delivery question, not a price
                    cover = answered_offers(uid, _role(u), eff)
                    if info.prior_ref:
                        for x in [x for x in cover if x.reopened]:
                            x.check("after the price was revised the customer referred to the earlier price; the new "
                                    "price is not explicitly accepted")
                            x.ev(uid)
                        cover = [x for x in cover if not x.reopened]
                    if cover:
                        done_b: list = []
                        hit: list[_T] = []
                        for x in cover:
                            if x.bundle is not None:
                                if any(x.bundle is y for y in done_b):
                                    continue
                                done_b.append(x.bundle)
                                x.bundle.status, x.bundle.accept_eff = "accepted", eff
                                for m in x.bundle.members:
                                    m.ev(uid)
                                hit.append(x)
                            elif _try_accept(x, eff, uid, None, x.offers[_standing(x)].basis):
                                hit.append(x)
                        if len(hit) >= 2:
                            for x in hit:
                                x.note("one acceptance covered several products priced in the same turn")
                        for x in hit:
                            if x in touched:
                                touched.remove(x)
                            touched.append(x)
                        if hit:
                            last_decisive = eff
                            continue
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
                # Round 8 (owner decision 2): the shopkeeper's product-less DIFFERENT price after the one sale was agreed
                # and nothing else is open ("ye wala bada hai, pachaas lagega", "కిలో నూట ఇరవై ఐదు అవుతుంది"): a revision of
                # that sale, even without a "wait"/"new rate" cue. It must be a plausible price for it (per unit or as the
                # total, within half to double of the agreed unit price); anything else is not tied to it.
                s_rev = False
                if (t is None and role == "shopkeeper" and eff == "shopkeeper" and info.price is not None
                        and info.qty is None and not (info.cancel or info.oos or info.unclear or info.accept
                                                      or info.discount) and n_open() == 0):
                    # ("ye wala" is allowed: with one sale in the conversation "this one" can only be it)
                    ags = [x for x in txns if x.state == "AGREED" and x.agreed_idx is not None]
                    if len(ags) == 1 and ags[0].bundle is None:
                        o = ags[0].offers[ags[0].agreed_idx]
                        up = _unit_price(o.price, o.basis, o.oq or ags[0].qty)
                        pz = _paise(info.price)
                        reads = [Fraction(pz)] if (info.per_unit or not ags[0].qty) else [
                            Fraction(pz), Fraction(pz * 1000, ags[0].qty)]
                        s_rev = bool(up) and not _restates(o, pz, ags[0].qty) and any(
                            Fraction(1, 2) <= r / up <= 2 for r in reads)
                # ("this one" is allowed here: it is resolved only when exactly one product is in context, below)
                if has_num and (info.earlier or info.corr or info.revise or retract or s_rev) and not (
                        info.cancel or info.oos or info.unclear or _unknown_product(clause.toks)):
                    # A correction or revision that names no product ("wait, 40 now", "ruko, ab 40", "aagandi, ippudu
                    # 40", "sorry, 58"): it applies only when exactly one product context is plausible (one agreed sale,
                    # or one open negotiation, or one bundle). Several or none: never guessed, recorded as unresolved.
                    ctx: list = []
                    for x in txns:
                        if skip_unknown and x.by_unknown:
                            continue  # (Round 8: not the bystander's product, see above)
                        if x.state == "AGREED" or x.state in _OPEN:
                            g = x.bundle if (x.bundle is not None and x.bundle.status != "cancelled") else x
                            if not any(g is y for y in ctx):
                                ctx.append(g)
                    if len(ctx) != 1:
                        for g in ctx:
                            for x in (g.members if isinstance(g, _B) else [g]):
                                if x.state in _OPEN:
                                    x.check("a later price change named no product and could not be tied to this one")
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
                    if isinstance(one, _T) and _misfit_price(one, info):
                        misfit(one, uid, text, info)
                        continue
                    if isinstance(one, _T) and one.state == "AGREED":
                        correct(one, info, eff, role, uid)
                        last_decisive = eff
                        continue
                    if isinstance(one, _B):
                        t = next((m for m in reversed(touched) if m.bundle is one), one.members[-1])
                    else:
                        t = one
                if (t is not None and info.price is not None and not (info.cancel or info.oos or info.demo)
                        and not (info.earlier or info.corr or info.revise or retract)):
                    # A price with no product named while the latest product turn listed several products that are all
                    # still open ("tamatar paintees, pyaaz paintalis" ... "kuch kam karo" ... "chalis kar diya"): which
                    # product it is for is not guessed. Exception: it repeats the standing price of exactly one of them.
                    amb = []
                    for x in last_listed:
                        if x.state in _OPEN and x.bundle is None and all(y.item.product_id != x.item.product_id for y in amb):
                            amb.append(x)
                    if len(amb) >= 2 and all(x.offers for x in amb):
                        pz = _paise(info.price)
                        hit = [x for x in amb if _standing(x) is not None and x.offers[_standing(x)].price == pz]
                        if len(hit) == 1:
                            t = hit[0]
                        else:
                            for x in amb:
                                x.check("a later price named no product and could not be tied to this one")
                            unresolved.append({"utterance_id": uid, "text": text[:120], "price_paise": pz,
                                               "reason": "a price names no product and several products are under "
                                                         "discussion"})
                            continue
                if (t is not None and t.bundle is None and _misfit_price(t, info)
                        and not (info.cancel or info.oos or info.demo or info.unclear)):
                    misfit(t, uid, text, info)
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
                    if info.accept and _role(u) == "unknown" and txns:
                        unresolved.append({"utterance_id": uid, "text": text[:120],
                                           "reason": "acceptance by an unidentified speaker is not counted"})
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
                    cancel(t, eff, "out_of_stock", "shopkeeper said the item is not available", uid,
                           only=clause.item is not None)
                    last_decisive = eff
                continue

            if info.cancel:
                if eff in ("customer", "unknown"):
                    cancel(t, eff, "customer_declined", None, uid, only=clause.item is not None)
                    acted = True
                if acted:
                    last_decisive = eff
                continue

            if _role(u) == "unknown" and (info.price is not None or info.qty is not None):
                # An unidentified voice (no speaker role at all; a known role heard with low confidence is still an
                # offer, capped) saying a different price or quantity ("30 में दो", "50 అయితే ఇస్తా", "India 3
                # wickets down") never displaces the terms a known party put on the table: it may be a bystander, another
                # customer or chatter. It is recorded for a human. Repeating the standing price while accepting it is
                # still an (uncertain, capped) acceptance; with no known offer standing an unidentified quote is still an
                # offer, as before.
                st = _standing(t)
                if st is not None and t.offers[st].eff != "unknown":
                    o, pz = t.offers[st], (_paise(info.price) if info.price is not None else None)
                    same = pz is not None and (o.price == pz or _same_price(o, pz, "per_unit", t.qty)
                                               or _same_price(o, pz, "total", t.qty))
                    if not (info.accept and info.qty is None and same):
                        rec = {"utterance_id": uid, "text": text[:120],
                               "reason": "terms said by an unidentified speaker while a known party's offer stands"}
                        if pz is not None:
                            rec["price_paise"] = pz
                        if info.qty is not None:
                            rec["qty_milli"] = _round_half_up(info.qty[0] * 1000)
                        unresolved.append(rec)
                        last_decisive = eff  # the conversation is UNCERTAIN until a known party speaks again
                        continue
            if (info.bare and info.qty is None and info.price is not None and info.price.denominator == 1
                    and info.price <= 25 and not info.unclear):
                # A small bare number that cannot be a price for this product is a count: "sabbu nalugu" (soap, four),
                # "theek hai do de do" (eggs: ok, give two). Implausible = a third or less of the reference unit price
                # (latest offer, else the list price) both per unit and as the total for the quantity on the table.
                if _small_count(info.price, _ref_unit_price(t), t.qty):
                    info.qty, info.price = (info.price, None), None
                    info.relabel(info.price_at, "qty")
                    info.qty_at, info.price_at = info.price_at, None
                    t.note("a small number was read as a count, not a price")
            elif (info.unmarked and info.prev_price is not None and info.qty is None and info.price is not None
                  and info.price.denominator == 1 and info.price <= 25 and info.prev_price[0] > 25 and not info.unclear):
                ref = _ref_unit_price(t)
                p = Fraction(_paise(info.price))
                if ref and ref > 0 and max(p / ref, ref / p) >= 3:
                    info.qty, (info.price, info.per_unit) = (info.price, None), info.prev_price
                    info.relabel(info.price_at, "qty")
                    info.qty_at, info.price_at = info.price_at, info.prev_at
                    t.note("a small number was read as a count, not a price")
            if info.as_count:
                t.note("a small number was read as a count, not a price")
            qty_now = False  # this turn changed the quantity
            cond_q = None
            if info.qty is not None and info.cond and info.price is not None and t.qty is not None:
                q_, _m = _to_milli(info.qty[0], info.qty[1], t.item.unit)
                if q_ > 0 and q_ != t.qty:
                    # Round 8: "kilo 44. ఐదు కిలోలు తీసుకుంటే 42" after the customer asked for 3 kg: Rs 42 is offered only for
                    # 5 kg (a bulk condition); the quantity asked stays and the standing offer for it is Rs 44
                    cond_q = q_
                    t.note("a lower price was offered only for a different (bulk) quantity")
            if info.qty is not None and cond_q is None:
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
                t.price_unclear = t.price_unclear or info.unclear == "price"
            if (role == "customer" and eff == "customer" and clause.item is not None and info.qty is not None
                    and not t.offers and t.bundle is None and not (info.reject or info.cancel or info.oos)
                    and not str(getattr(u, "text", "")).rstrip().endswith("?")):
                t.commit.add(eff)  # Round 8: an order with a quantity ("do kilo chawal"), not a question, commits to it
            if info.discount and info.price is None and role != "shopkeeper":
                t.note("customer asked for a discount; no new price was stated")

            price = None
            basis = "total"
            if info.price is not None:
                price = _paise(info.price)
                if info.per_unit:
                    basis = "per_unit"
                elif info.qty is not None:
                    # A quantity said with a bare price is the total for that quantity ("2 kilo 88") unless that reading
                    # is implausible and the per-unit one is not: "paanch kilo le rahe ho toh 52 laga dunga", "give 2
                    # kilo. 38 na", "दस किलो ले रहा हूँ, 43 लगाओ" are Rs 52 / 38 / 43 a kilo (the quantity is a condition).
                    # (only for an unmarked number: "1 gram ... for 50 rupees" keeps the said terms, flagged downstream)
                    basis = (_qty_price_basis(price, cond_q or t.qty, _ref_unit_price(t))
                             if info.unmarked or info.soft_marked else "total")
                elif t.offers:
                    basis = _bare_basis(price, t.qty, _ref_unit_price(t), t.offers[-1].basis)
                else:
                    basis = _bare_basis(price, t.qty, Fraction(t.item.price_paise or 0),
                                        "total" if t.qty is not None else "per_unit")

            agreed = False
            if info.accept and _role(u) == "unknown":
                st = _standing(t)
                if st is not None and t.offers[st].uid != uid:
                    src = t.offers[st].uid
                    same = [x for x in txns if x.state in _OPEN and x.bundle is None and _standing(x) is not None
                            and x.offers[_standing(x)].uid == src]
                    unverified(same or [t], uid, text)
                    last_decisive = eff
                    continue
                info.accept = None
            if info.accept and info.prior_ref and t.reopened:
                # owner rule "revised terms require explicit customer acceptance": "haan, pehle wala hi" after a revision
                # names the superseded terms; it accepts neither price
                t.check("after the price was revised the customer referred to the earlier price; the new price is not "
                        "explicitly accepted")
                info.accept = None
            if info.accept:
                agreed = _try_accept(t, eff, uid, price, basis)
                acted = acted or agreed
                prev_q = next((turn_text.get(i_, "") for i_, r_ in reversed(turn_log) if i_ != uid and r_ != role), "")
                if (not agreed and price is None and not t.offers and t.bundle is None and eff in _ROLES
                        and t.state in _OPEN and not prev_q.rstrip().endswith("?")):
                    # (a "yes" answering a question -- "do you have ghee?" / "haan hai" -- is about availability, not a
                    # commitment to hand the goods over)
                    t.commit.add(eff)  # yes to the goods with no price on the table (R8.1 rules 12/13)
                if agreed and clause.item is None and price is None and info.qty is None and len(clauses) == 1:
                    # a bare "ok" after several products were priced in ONE turn accepts each of those offers
                    accept_same_turn(t.offers[t.agreed_idx].uid, eff, uid, [t])
            if (role == "shopkeeper" and eff == "shopkeeper" and price is None and not t.offers and t.bundle is None
                    and t.state in _OPEN and not (info.reject or info.cancel or info.oos)
                    and _GIVE_RE.search(" ".join(x.text for x in clause.toks))):
                t.commit.add(eff)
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
                    elif cond_q is not None:
                        if info.prev_price is not None:
                            # "kilo 44. 5 kilo teesukunte 42": the plain price said first stands for the quantity asked
                            pv, pper = info.prev_price
                            t.offers.append(_O(role, eff, _paise(pv), "per_unit" if pper else _bare_basis(
                                _paise(pv), t.qty, _ref_unit_price(t), "per_unit"), uid, t.qty))
                        t.offers.append(_O(role, eff, price, basis, uid, cond_q, cond=True))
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
            ans = answered_offers(uid, _role(u), eff) if _role(u) in _ROLES else []
            if ans or turn_log[:-1]:
                # round-6 owner policy: the leading "ok" answers the other party's latest turn; products priced in earlier
                # turns ("onion 42" two turns before "ok, one kilo tomato") are not accepted by it
                rest = [x for x in rest if x in ans]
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
                bundles_all.append(bd)
                bd.offers.append(_O(role, eff, gprice, "total", uid, None))
                for x in members:
                    x.bundle = bd
                    x.ev(uid)
                    if x.state == "PENDING":
                        x.state = "NEGOTIATING"
                last_decisive = eff

    # Round 8: a product only an unidentified voice asked about, never taken up by a known party, is no line (it stays in
    # ``unresolved``)
    known = {x.id for x in utterances or [] if _role(x) in _ROLES}
    txns = [t for t in txns if not (t.by_unknown and t.state == "PENDING" and not (set(t.evidence) & known))]
    last_uid = max((x.id for x in utterances or [] if isinstance(getattr(x, "id", None), int)), default=None)
    last_u = next((x for x in utterances or [] if getattr(x, "id", None) == last_uid), None)
    last_marked = bool(last_u is not None and isinstance(last_u.text, str) and _BRACKET_RE.search(last_u.text))
    finals = [_finalise(t, ended, last_uid, last_marked) for t in txns]
    roles = _number_roles(num_log, txns, bundles_all)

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
    return Analysis(conversation_state=state, transactions=finals, commands=commands, unresolved=unresolved,
                    number_roles=roles)


_ROLE_REASON = {"qty": "number bound to a unit or a count", "qty_rejected": "quantity negated and replaced",
                "payment": "cash handed over / change asked for", "change_due": "change returned",
                "time": "duration or clock time", "price_rejected": "price said to be old or withdrawn",
                "total_price": "order total (a sum)", "unclear": "role could not be established"}


def _locate(text: str, src: tuple, start: int) -> tuple[str, bool, int]:
    """The exact substring of ``text`` the source words were read from (searched from ``start``, then from 0)."""
    words = [w for w in src if w]
    if not words or not isinstance(text, str):
        return " ".join(str(w) for w in src), False, start
    rx = re.compile(r"[\s\-\u2013,]*".join(re.escape(w) for w in words), re.IGNORECASE)
    m = rx.search(text, start) or rx.search(text)
    if m:
        return m.group(0), True, m.end()
    return " ".join(words), False, start


def _number_roles(num_log: list, txns: list, bundles: list) -> list[NumberRole]:
    """Round 8: the role of every number, resolved from what the engine actually did with it (evidence validation).

    The scan proposes a role per number (quantity, negated quantity, payment, duration, alternatives, price); a proposed
    price is reported as ``unit_price`` / ``total_price`` / ``counter`` ONLY when an offer (or a bundle price) from that
    utterance carries exactly that amount, or the utterance restates an offer already on the table for a product it
    touches; otherwise it is ``unclear`` (said, but tied to nothing). Deterministic; never raises on odd input."""
    out: list[NumberRole] = []
    cursor: dict[int, int] = {}
    for u, clauses, infos in num_log:
        uid = u.id
        touched_by = [t for t in txns if uid in t.evidence]
        for c, info in zip(clauses, infos):
            for idx, tok in enumerate(c.toks):
                val = tok.val if tok.val is not None else tok.time_val
                if val is None:
                    continue
                role = info.roles.get(idx)
                if role is None:
                    # "28 ka ek", "ఒక్కటి 28": the "one" of a per-unit price is a count of one unit; anything else unseen
                    role = "qty" if val == 1 and tok.text in ("ek", "okkati", "okati", "one", "a") else "unclear"
                pid = c.item.product_id if c.item is not None else None
                reason = _ROLE_REASON.get(role, "")
                if role == "price":
                    pz = _paise(val)
                    hit = next(((t, k, o) for t in txns for k, o in enumerate(t.offers) if o.uid == uid and o.price == pz),
                               None)
                    if hit is not None:
                        t, k, o = hit
                        prev = t.offers[k - 1] if k > 0 else None
                        role = ("counter" if prev is not None and prev.by != o.by and prev.price != o.price
                                else "unit_price" if o.basis == "per_unit" else "total_price")
                        pid, reason = t.item.product_id, "offer put on the table"
                    elif any(o.uid == uid and o.price == pz for b in bundles for o in b.offers):
                        role, pid, reason = "total_price", None, "one price for several products (split not stated)"
                    else:
                        own = [t for t in touched_by if pid is not None and t.item.product_id == pid]
                        rest = [(t, o) for t in (own or touched_by) for o in t.offers if o.price == pz]
                        if idx != info.price_at:
                            # another price of the same clause was the one taken: this one stands only if it is the
                            # per-unit form of an offer for the clause's product ("35 ka ek, teen ka 105")
                            rest = [(t, o) for t, o in rest if t in own]
                        if rest:
                            t, o = rest[0]
                            role = "unit_price" if o.basis == "per_unit" else "total_price"
                            pid, reason = t.item.product_id, "restates a price already on the table"
                        else:
                            role, pid, reason = "unclear", None, "said as a price but tied to no product"
                elif role == "qty" and pid is None:
                    one = {t.item.product_id for t in touched_by}
                    pid = one.pop() if len(one) == 1 else None
                elif role not in ("qty", "qty_rejected"):
                    pid = None
                txt, exact, end = _locate(getattr(u, "text", ""), tok.src or (tok.text,), cursor.get(uid, 0))
                if exact:
                    cursor[uid] = end
                out.append(NumberRole(uid, txt, tok.text, str(val), role, pid, exact, reason))
    return out

"""Ask Sunday intent classification: a PURE step (no database access, no business tools, no LLM).

`classify(n, catalogue)` reads only the normalised question (lang.normalise) and the business's catalogue NAMES (id, name,
unit, aliases; loaded by the caller) and returns a Verdict: {intent, confidence, scope (business | out_of_scope |
ambiguous), reason, language, options, product, source}. Only reasoning.ask, for a business-scope verdict, ever calls a
retrieval tool; out-of-scope and ambiguous verdicts are answered without any figure and without any tool call.

Two layers (docs/sunday/INTELLIGENCE_AND_REASONING.md, "Round 5", has the option comparison that chose this):
  * rules (rounds 1-4, moved here unchanged from reasoning.py): keyword cues, Hindi / Telugu weighting rules, out-of-scope
    topics, references without an antecedent, two joined topics;
  * an optional learned layer (a locally built artifact `ask_intent.<encoder>.npz`, see models/store.py; never in git) over
    the local sentence encoder (encoder.py). It only proposes; the
    combination in `classify` decides when it may change the rules' verdict. With the encoder unavailable (SUNDAY_EMBED=off,
    files missing) the rules verdict is returned unchanged.
"""
from __future__ import annotations

import json
import re
import zlib
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import lang as NL

INTENTS = ("sales_change", "unavailable_demand", "reorder", "negotiators", "past_decisions", "recurring_problems", "attention_today",
           "product_question", "meeting_question", "unknown", "clarify")
BUSINESS_INTENTS = INTENTS[:9]

# Keyword cues per intent (English, romanised Hindi, romanised Telugu). Scored by number of distinct cue hits.
_CUES: dict[str, list[str]] = {
    "sales_change": [r"sales?", r"sell", r"sold", r"revenue", r"income", r"earning", r"turnover", r"declin\w*", r"drop\w*", r"fell", r"fall\w*", r"down",
                     r"increas\w*", r"grow\w*", r"bikri", r"bikree", r"becha", r"kamai", r"dhanda", r"dhandha", r"kam kyun", r"kam kyu",
                     r"ghat\w*", r"badh(?!iya)\w*", r"ammakalu", r"ammakam", r"vyaparam", r"taggindi", r"perigindi", r"business kaisa",
                     r"chang(?:e|ed|es)", r"compar\w*", r"vs\.? last week", r"top[- ]selling", r"best[- ]sell\w*",
                     r"sell(?:s|ing)? (?:the )?best", r"best sellers?", r"earn\w* (?:the )?most", r"most (?:revenue|money|sales)",
                     r"how did (?:we|i|the (?:shop|store|business)) do", r"versus",
                     # plain-English ways of asking about money coming in
                     r"(?:making|made|make|bring(?:ing)? in|brought in) (?:\w+ ){0,2}(?:money|cash)", r"(?:took|take|taken|taking) in(?! (?:stock|delivery|deliveries|goods|supplies))", r"takings", r"profits?", r"cash", r"quiet\w*", r"slow(?:er)?", r"busy",
                     r"(?:biggest|top|best|fastest|slowest|worst) sell\w*", r"(?:miss(?:ed)?|hit|meet|met|achiev\w*) (?:the |our |sales |monthly )?targets?", r"targets? (?:\w+ ){0,3}miss\w*", r"(?:made|earned|brought in|makes|earns) (?:us )?(?:the )?most",
                     r"(?:at|in) the till", r"slow day", r"how (?:the |our )?(?:shop|store|business) (?:did|is doing|was doing|has done)",
                     r"how much (?:did|have) (?:we|i) (?:make|made|earn|take|do)", r"(?:making|earning|doing|selling) (?:more|less|better|worse)", r"earn(?:ed|t)?",
                     r"how(?:'s| is| has| was)? (?:the |our )?business", r"business (?:been|going|doing)", r"busier|quieter"],
    "unavailable_demand": [r"not available", r"unavailable", r"out of stock", r"stock ?out", r"didn'?t have", r"did not have",
                           # "asked for a discount" is bargaining, not demand for an item we did not have
                           r"asked for(?! (?:(?:a |any |more |the )?discounts?|money off|(?:a |the )?(?:lower|better|cheaper) (?:prices?|rates?)))", r"requested",
                           r"couldn'?t (?:sell|serve)", r"lost (?:sale|demand)", r"lost (?:\w+ ){1,2}(?:sales?|demand|customers)|lost (?:sales|customers)", r"demand", r"nahi tha",
                           r"nahi mila", r"nahin mila", r"khatam", r"stock nahi", r"maang", r"ledu", r"dorakaledu", r"adigaru",
                           r"asking for(?! (?:(?:a |any |more |the )?discounts?|money off|(?:a |the )?(?:lower|better|cheaper) (?:prices?|rates?)))", r"(?:didn'?t|did not|don'?t|do not) (?:stock|carry)",
                           r"turn(?:ed)? (?:\w+ ){0,2}away", r"went away",
                           r"(?:people|customers|anyone|shoppers|they|buyers) ask(?:ed)? for(?! (?:(?:a |any |more |the )?discounts?|money off|(?:a |the )?(?:lower|better|cheaper) (?:prices?|rates?)))",
                           r"walk(?:ed)? out", r"miss(?:ed)? (?:\w+ )?sales? (?:\w+ ){0,3}(?:no|out of) stock", r"no stock", r"empty[- ]handed", r"khali haath", r"(?:un|not )fulfil\w*", r"sold out", r"had to (?:say|said) no|(?:say|said) no(?! to)",
                           r"(?:not|n'?t) on the shel(?:f|ves)", r"(?<!today )(?<!week )(?<!things )looking for(?! the shop)", r"empty shel\w*", r"(?:shelf|shelves) (?:was|were) empty", r"(?:we were|we are|we're) out",
                           r"(?:could ?n'?t|could not|can'?t|cannot|did ?n'?t|unable to) (?:\w+ ){0,2}(?:fill|meet|fulfil\w*)",
                           r"(?:could ?n'?t|could not|can'?t|cannot|did ?n'?t|did not|were unable to|was unable to) "
                           r"(?:give|supply|provide|serve|offer)"],
    "reorder": [r"re-?order", r"restock", r"order more", r"buy more", r"run(?:ning)? out", r"replenish", r"how much (?:to|should i) (?:buy|order)",
                r"stock up", r"mangana", r"mangwa\w*", r"mangau", r"kharid\w*", r"stock la\w*", r"konali", r"teppinchali", r"order cheyali",
                r"running low", r"low stock", r"low on(?! (?:mon|tues|wednes|thurs|fri|satur|sun)days?| weekends?)", r"stock kam", r"kam stock", r"stock takkuva", r"takkuva stock",
                r"wholesaler", r"top(?:ping)? up", r"run(?:s|ning)? short", r"going to run (?:out|short)", r"should i (?:order|buy)",
                r"(?:need|have) to (?:buy|order)", r"refill\w*", r"below (?:\w+ ){0,2}(?:minimum|min|threshold|reorder level)",
                r"minimum (?:level|stock)", r"purchase list", r"shopping list", r"buy(?:ing)? list", r"finishing",
                r"(?:nearly|almost|about to be) (?:finished|gone|over|empty|out)", r"next order", r"order (?:karna|karni|karne|pettali|pettaali|cheyyali|for tomorrow|kitna|list|me|mein)", r"what (?:do|should|shall|must) i order", r"(?:tomorrow|tomorrow's) order", r"run(?:s|ning)? dry", r"due for (?:a )?(?:re-?stock|re-?order|refill)"],
    "negotiators": [r"negotiat\w*", r"bargain\w*", r"haggl\w*", r"discount\w*", r"mol ?bhav", r"bhav", r"kam karo", r"kam kar",
                    r"beram\w*", r"tagginchu\w*", r"who asks? for less", r"(?:lower|cheaper|better) (?:rates?|prices?)",
                    r"knock\w* (?:the )?(?:price|rate)", r"beat (?:me |us )?down", r"rate cut",
                    r"argu\w* (?:over|about|on) (?:the )?(?:price|rate)s?", r"money off",
                    r"(?:\d+%?|some|a bit|something|rupees) off", r"(?:want\w*|ask\w*) (?:for )?a deal", r"push\w* (?:\w+ ){0,2}(?:on|for) (?:the )?(?:price|rate)"],
    "past_decisions": [r"decisions?", r"decided", r"approv\w*", r"confirm\w*", r"reject\w*", r"what did i (?:do|decide)", r"faisl[ae]",
                       r"nirnay\w*", r"nirnayam\w*", r"tirmanam", r"pending",
                       # approving or rejecting a discount is a decision the owner took, not a question about who bargains
                       r"(?:approv\w*|reject\w*|accept(?:ed)?|allow(?:ed)?|sign(?:ed)? off on|okay(?:ed)?) (?:\w+ ){0,3}discounts?",
                       r"discounts? (?:\w+ ){0,3}(?:approv\w*|reject\w*|accepted|allowed|signed off|okayed|passed|pass ki\w*)", r"sign(?:ed)? off",
                       r"pass ki(?:ye|ya|e|a)", r"\bi said no to", r"(?:sales?|deals?|orders?|offers?|prices?) (?:did )?i (?:turn(?:ed)? down|reject\w*|refuse\w*|decline\w*)", r"(?:did )?i (?:agree|agreed|finali[sz]e\w*)(?! on)", r"final kiya",
                       r"agree kiya", r"prices? (?:did )?i (?:agree|accept)\w*",
                       r"turn(?:ed)? down", r"deals", r"(?:did|have) i (?:ok|okay)\w*", r"i (?:ok|okay)(?:ed|'d)", r"wait\w* on me"],
    "recurring_problems": [r"recurring", r"repeat\w*", r"again and again", r"keeps? happening", r"problems?", r"issues?", r"pattern",
                           r"baar baar", r"har baar", r"dikkat", r"samasya", r"pareshani", r"malli malli", r"marala", r"ibbandi", r"complaints?",
                           # put off again and again; something that keeps going wrong
                           r"defer\w*", r"postpon\w*", r"put off", r"pushed back", r"keeps? (?:on )?(?:getting|being|running|going|cropping)",
                           r"(?:week|day|month|time) after (?:week|day|month|time)", r"time and again", r"over and over", r"crop\w* up",
                           r"go(?:es)? wrong", r"headaches?", r"hassles?", r"troubles?"],
    "attention_today": [r"today", r"attention", r"focus", r"priorit\w*", r"urgent", r"what should i", r"to ?do", r"aaj", r"abhi kya",
                        r"kya karna", r"ivala", r"ee roju", r"eeroju", r"emi cheyali", r"morning brief", r"right away", r"deal with",
                        r"before opening", r"before (?:i |we )?open\w*", r"first thing", r"on my plate", r"pressing",
                        r"where (?:should|do) i (?:start|begin)", r"needs? doing", r"top of my list",
                        r"before (?:lunch|noon|closing)"],
    "product_question": [r"price of", r"how much is", r"stock of", r"how is .* selling", r"kitne ka", r"kitna hai", r"daam", r"dhara",
                         r"enta", r"selling price", r"how much \w+(?: \w+)? do we have"],
    "meeting_question": [r"meetings?", r"action items?", r"follow[- ]?ups?", r"open questions?", r"who owns", r"owner", r"deadline",
                         r"assigned", r"discussed", r"baithak", r"charcha", r"samavesham", r"meeting lo", r"tasks?", r"overdue",
                         r"responsible for", r"(?:review|sync|stand-?up|huddle|catch-?up) (?:mein|me|lo|in|meeting|call)", r"agreed? on", r"agreed to", r"promised", r"volunteer\w*", r"took on", r"discuss\w*", r"asked to (?:send|do|share|prepare|finish|draft|call|check)"],
}
_CUE_RX = {k: [re.compile(rf"\b{p}\b") for p in v] for k, v in _CUES.items()}
# Everyday words that are business cues only when the question is about the business ("was the shop busy?", "why was
# Saturday so quiet?", "which counter deals are waiting?"), never on their own ("my phone is slow", "how busy is the
# traffic", "how much cash is in my bank account", "deals on Amazon", "who is responsible for global warming").
_CONTEXT_CUES = {r"cash", r"quiet\w*", r"slow(?:er)?", r"busy", r"busier|quieter", r"profits?", r"earn(?:ed|t)?", r"deals",
                 r"troubles?", r"headaches?", r"hassles?", r"responsible for", r"(?<!today )(?<!week )(?<!things )looking for(?! the shop)", r"finishing", r"go(?:es)? wrong"}
_BUSINESS_ANCHOR = re.compile(
    r"\b(?:shop|shops|store|business|dukaan|dukan|kottu|angadi|till|counter|customers?|sales?|stock|items?|products?|orders?"
    r"|suppliers?|vendors?|meetings?|follow[- ]?ups?|clients?|team|staff|we|our|ours|us|week|weeks|weekend|month|months|year|yesterday"
    r"|lately|recently|monday|tuesday|wednesday|thursday|friday|saturday|sunday|mondays|tuesdays|wednesdays|thursdays|fridays"
    r"|saturdays|sundays|kal|hafte|mahine|vaaram|nela)\b")
_CTX_IDX = {k: [p in _CONTEXT_CUES for p in v] for k, v in _CUES.items()}
_PRIORITY = ["meeting_question", "unavailable_demand", "reorder", "negotiators", "past_decisions", "recurring_problems",
             "sales_change", "attention_today", "product_question"]


@lru_cache(maxsize=8192)
def _name_keys(name: str) -> tuple[list[str], list[str]]:
    return NL.word_keys(name), NL.words(name)


def match_product(prods: list[dict], q: str, fuzzy: bool = False) -> dict | None:
    """The catalogue product named in `q` (name or alias, longest wins). With `fuzzy` (Hindi / Telugu questions only), a name
    also matches when its words have the same spelling skeleton (lang.skeleton) as consecutive words of the question, so
    "घी" = "ghee", "pyaj" = "pyaaz", "నెయ్యి" = "neyyi" (script and spelling variants of a catalogue name or alias)."""
    best = None
    for p in prods:
        for name in [p["name"], *(p["aliases"] or [])]:
            n = name.lower().strip()
            # an English plural of the name counts too ("Nehru jackets" = Nehru jacket)
            plural = r"(?:s|es)?" if n.isascii() and n[-1:].isalpha() else ""
            if len(n) >= 3 and re.search(rf"(?<![a-z0-9]){re.escape(n)}{plural}(?![a-z0-9])", q) and (best is None or len(n) > best[0]):
                best = (len(n), p)
    if best or not fuzzy:
        return best[1] if best else None
    keys, words = NL.word_keys(q, skip_function_words=True), NL.words(q)
    # an English word is never a spelling variant of a product name ("shop" is not "soap", "daily" is not "dal"): only the
    # exact name / alias matches above count for it
    keys = ["" if w.isascii() and w in NL.EN_LEX else k for k, w in zip(keys, words)]
    # oblique forms of a one-word name: Telugu -lu -> -la (పాల ప్యాకెట్లు "paala" = పాలు, గుడ్ల ట్రే "gudla" = గుడ్లు) and Hindi
    # -aa -> -e (आटे का भाव = आटा, कुर्ते = कुर्ता)
    oblique = {k for k, w in zip(keys, words) if k and NL.translit(w).endswith("la")}
    oblique_e = {k for k, w in zip(keys, words) if k and len(k) >= 3 and NL.translit(w).endswith("e")}
    for p in prods:
        for name in [p["name"], *(p["aliases"] or [])]:
            nk, nw = _name_keys(name)
            # short names collide too easily to match by skeleton ("दी" gave = "दही" curd): only their exact words count
            hay, needle = (keys, nk) if sum(map(len, nk)) >= 3 else (words, nw) if not name.isascii() else (None, None)
            if not needle:
                continue
            for i in range(len(hay) - len(needle) + 1):
                if hay[i:i + len(needle)] == needle and (best is None or sum(map(len, nk)) > best[0]):
                    best = (sum(map(len, nk)), p)
            tl = NL.translit(nw[0]) if len(nw) == 1 else ""
            if tl and (tl.endswith("lu") and nk[0][:-1] in oblique or tl.endswith("aa") and nk[0] + "e" in oblique_e
                       or len(nk[0]) >= 3 and nk[0] + "lu" in keys) \
                    and len(nk[0]) >= 2 and (best is None or len(nk[0]) > best[0]):
                best = (len(nk[0]), p)  # the -lu form is the Telugu plural: ullipayalu = ullipaya
            # a two-word name written as one compound word ("కందిపప్పు" = "kandi pappu")
            joined = NL.skeleton(NL.translit("".join(nw))) if len(nw) > 1 else ""
            if len(joined) >= 4 and joined in keys and (best is None or len(joined) > best[0]):
                best = (len(joined), p)
    return best[1] if best else None


# ───────────── routing: scores, confidence, clarification ─────────────
# English questions are scored exactly as before (one point per distinct cue hit, ties broken by _PRIORITY). Hindi / Telugu
# questions (lang.identify: not confidently English) are scored on their gloss with the same cues PLUS the weighted rules
# below, which encode what the head of a Hindi / Telugu question is when two cue families meet ("who asked for a discount" is
# negotiation, not unavailable demand; "which discounts did I approve" is a decision; "most important work" is today's
# attention, not meeting tasks). A Hindi / Telugu question whose best intents tie (outside the pairs below whose order is
# reliable), that joins two topics ("stock and sales"), or that only names a broad topic ("orders?", "goods?") gets a
# clarification with the likely options instead of a guess.
_INDIC_RULES: list[tuple[str, str, float]] = [
    ("negotiators", r"\bwho\b.*\b(?:discounts?|negotiat\w*|bargain\w*)\b|\b(?:discounts?|negotiat\w*)\b.*\bwho\b", 2),
    ("negotiators", r"\b(?:asked for|ask for)\b.{0,25}\bdiscounts?\b|\bdiscounts?\b.{0,25}\b(?:asked for|ask for)\b", 1),
    ("past_decisions", r"\b(?:approved|pending approval|rejected)\b", 2),
    ("attention_today", r"\b(?:urgent|important|priority|priorities)\b.{0,12}\btasks\b|\bmost (?:urgent|important)\b", 3),
    ("attention_today", r"\b(?:important|priorities)\b", 1),
    ("attention_today", r"\bfirst\b.{0,30}\bwhat should i\b|\b(?:today|now)\b.{0,30}\bfirst\b|\bfirst\b.{0,30}\btoday\b", 2),
    ("unavailable_demand", r"\b(?:missed|lost|went away)\b", 2),
    ("unavailable_demand", r"\bnot available\b.{0,40}\b(?:orders?|customers|sales?)\b|\b(?:orders?|customers)\b.{0,40}\bnot available\b", 1),
    ("reorder", r"\babout to run out\b|\bsoon\b.{0,20}\b(?:running low|out of stock|run out)\b", 2),
    ("recurring_problems", r"\bagain and again\b.{0,40}\b(?:out of stock|not available|running low)\b"
                           r"|\b(?:out of stock|not available)\b.{0,40}\bagain and again\b", 2),
    ("meeting_question", r"\bmeetings?\b", 1),
    ("past_decisions", r"\bdeals\b", 1),  # "which deals did I approve / are stuck" (sauda / beram)
    ("negotiators", r"\bwho\b.{0,40}\b(?:price of|rate)\b|\b(?:price of|rate)\b.{0,40}\bwho\b", 1),
    ("attention_today", r"\b(?:urgent|now)\b.{0,30}\bwhat should i\b|\bwhat should i\b.{0,30}\b(?:urgent|now)\b", 1),
]
_INDIC_RX = [(k, re.compile(p), w) for k, p, w in _INDIC_RULES]
_MEETING_WORDS = re.compile(r"\bmeetings?\b")
_DECISION_WORDS = re.compile(r"\b(?:decided|decisions?|approved|rejected|pending approval)\b")
_PRODUCT_DETAIL = re.compile(r"\b(?:left|kg|how many|how much|stock|price of|stock of|how is it selling)\b")
# a broad topic named on its own: the intents it could mean
_BROAD = {"order": ("reorder", "sales_change", "unavailable_demand"), "orders": ("reorder", "sales_change", "unavailable_demand"),
          "products": ("sales_change", "reorder"), "items": ("sales_change", "reorder"), "stock": ("reorder", "unavailable_demand"),
          "sales": ("sales_change",), "sold": ("sales_change",), "discount": ("negotiators", "past_decisions"),
          "decisions": ("past_decisions", "meeting_question"), "customers": ("negotiators", "unavailable_demand")}
_TOPIC = r"(order|orders|products|items|stock|sales|sold|discount|decisions|customers)"
_JOINED = re.compile(rf"\b{_TOPIC}\b\s*(?:,|and|aur|और|mariyu|మరియు|&)\s*\b{_TOPIC}\b")
# tied pairs whose order (_PRIORITY) is reliable: the first-listed intent is the more specific reading of the same question
_RELIABLE_TIES = {frozenset(p) for p in [
    ("meeting_question", "past_decisions"), ("meeting_question", "attention_today"), ("meeting_question", "sales_change"),
    ("unavailable_demand", "sales_change"), ("reorder", "sales_change"), ("reorder", "attention_today"),
    ("negotiators", "sales_change"), ("past_decisions", "attention_today"), ("recurring_problems", "sales_change"),
    ("recurring_problems", "attention_today"), ("sales_change", "attention_today"), ("sales_change", "product_question"),
    ("past_decisions", "product_question"), ("unavailable_demand", "attention_today"), ("negotiators", "attention_today"),
    ("reorder", "product_question"), ("meeting_question", "reorder"), ("meeting_question", "recurring_problems"),
    ("negotiators", "recurring_problems"), ("unavailable_demand", "product_question"), ("negotiators", "product_question"),
    ("recurring_problems", "product_question")]}
# topics outside the business (weather, cricket, school fees ...): a question naming one, with no more than one weak business
# cue and no product, is not routed to a business intent ("aaj mausam kaisa hai" names "today" but is not about today's work)
_OUT_OF_SCOPE = re.compile(
    r"(?<![\w\u0900-\u097f\u0c00-\u0c7f])(?:weather|rain\w*|temperature|cricket|ipl|football|match|movies?|films?|cinema|songs?"
    r"|jokes?|news|politics|elections?|school|college|fees?|exams?|homework|doctor|hospital|medicine|train|flight|bus|recipe"
    r"|horoscope|aqi|pollution|global warming|climate change|inflation|unemployment|electricity|bijli|mausam|baarish|barish|varsham|vaana|vatavaranam|vaatavaranam|khabar|samachar|vartalu|sinima"
    r"|gaana|paata|मौसम|बारिश|क्रिकेट|मैच|फ़िल्म|फिल्म|स्कूल|फीस|फ़ीस|ख़बर|खबर|बिजली|चुनाव"
    r"|వర్షం|వాతావరణం|క్రికెట్|మ్యాచ్|సినిమా|పాట|స్కూల్|ఫీజు|వార్తలు|కరెంట్|ఎన్నికలు"
    # the owner's personal finances and general knowledge: no business record answers them ("mera income tax kitna banega",
    # "gold rate today", "India ka GDP")
    r"|tax|taxes|income tax|gst|itr|salary|salaries|tankhwah|jeetham|loan|loans|interest rate|insurance|bima|pension|mutual funds?"
    r"|invest\w*|shares?|sensex|nifty|stock market|share market|bank balance|bank accounts?|amazon|flipkart|petrol|diesel|gold|silver|sona|sone|chandi|bangaram"
    r"|vendi|exchange rate|dollar|gdp|capital|prime minister|pradhan ?mantri|chief minister|mukhya ?mantri|president|electrician"
    r"|plumber|टैक्स|सैलरी|तनख्वाह|लोन|पेट्रोल|डीज़ल|डीजल|सोना|सोने|चांदी|चाँदी|प्रधानमंत्री|मुख्यमंत्री|राष्ट्रपति|राजधानी"
    r"|టాక్స్|ట్యాక్స్|పన్ను|జీతం|లోన్|పెట్రోల్|డీజిల్|బంగారం|వెండి|ప్రధానమంత్రి|ముఖ్యమంత్రి|రాజధాని|ఇన్‌కమ్"
    r")(?![\w\u0900-\u097f\u0c00-\u0c7f])")


_W0 = r"(?<![\wऀ-ॿఀ-౿])"
_W1 = r"(?![\wऀ-ॿఀ-౿])"
# Questions no business record answers, whatever product or business word they contain. Checked BEFORE the catalogue match
# and the cues, so a product name cannot pull them into a business answer ("Recipe for dal makhani?" names the "dal" of Toor
# dal but asks for a recipe; "Is it healthy to eat eggs every day?" is about health, not the eggs in stock; "What's my
# personal income?" / "mera credit card bill" are the owner's own money, never this shop's sales).
_COOK = (r"recipes?|rec[ie]pi|cook(?:ing|ed)?|boil(?:ing|ed)?|fry(?:ing)?|fried|bake|baking|roast(?:ing)?|grill(?:ing)?"
         r"|marinate|knead|calories?|nutrition\w*|nutrients?|protein|vitamins?|healthy|unhealthy|diet|lose weight"
         r"|vidhi|banane ki vidhi|ubal\w*|tadka|achaa?r|pachh?adi|vanta|vandali|vandaali|vandadam"
         r"|रेसिपी|विधि|उबाल[ऀ-ॿ]*|पकाने|पकाएं|पकाते|तड़का|अचार|కూర వండ|వంట|వండాలి|వండటం|పచ్చడి|రెసిపీ")
_DISH = (r"makhani|paratha|parathas|biryani|halwa|kheer|curry|sambar|dosa|idli|chutney|sabzi|pakoras?|samosas?|ladoos?"
         r"|pulihora|pulihoura|upma|pongal|rasam|khichdi|khichri|poha|pulao|raita|payasam|vada|bajji|పులిహోర|ఉప్మా|పొంగల్|రసం"
         r"|खिचड़ी|पोहा|पुलाव|रायता|उपमा"
         r"|masala chai|chai|tea|pickle|मखनी|पराठा|बिरयानी|हलवा|खीर|चाय|సాంబార్|దోశ|ఇడ్లీ|బిర్యానీ|మఖనీ|టీ|ఛాయ్")
_HOWTO = (r"how (?:do|to|can|should|would) (?:i |you |we |one )?(?:make|cook|prepare)|how long (?:should|do|does|to)"
          r"|kaise (?:banate|banaate|banaye|banayen|banaen|banau|banaun|banti|banta|banega|pakate|pakaye)|banane ka tarika"
          r"|कैसे (?:बनाते|बनाएं|बनाये|बनाएँ|बनता|बनती|पकाते)|बनाने (?:की|का)"
          r"|ela (?:cheyali|cheyyali|chestaru|chesthaaru|vandali)|ఎలా (?:చేయాలి|చేస్తారు|వండాలి)")
_PERSONAL = (r"(?:my|mera|meri|mere|naa|naaku|maa|मेरा|मेरी|मेरे|मुझे|నా|నాకు)\s+(?:\w+\s+){0,2}?"
             r"(?:personal|salary|jeetham|tankhwah|home loan|loan|emi|credit card|savings?|bank|pf|provident fund|insurance|bima"
             r"|pension|investments?|fees|electricity bill|current bill|bijli|phone bill|mobile bill|rent|income tax|taxes"
             r"|सैलरी|तनख्वाह|लोन|होम लोन|किस्त|बिल|बिजली|बीमा|पेंशन|టాక్స్|జీతం|లోన్|హోమ్ లోన్|బిల్|కరెంట్ బిల్)")
_GENERAL = (r"stock market|share market|sensex|nifty|mutual funds?|credit card|savings account|provident fund|home loan"
            r"|poem|poetry|shayari|translate|translation|book (?:a |me a )?(?:cab|taxi|ticket|flight|train)|phone'?s? battery"
            r"|capital of|calculate|percent of|\d+ ?% of|what is \d+|joke|pan card|aadhaa?r|passport|driving licen[cs]e|voter id"
            r"|पैन कार्ड|आधार|पासपोर्ट|పాన్ కార్డ్|ఆధార్|పాస్‌పోర్ట్")
# Another business or a third party (QA round 5): this business's records never answer for a neighbour's / competitor's /
# relative's shop, a retail chain, a market or "international" price, or a government body. Before this rule "How much did
# my neighbour's shop sell yesterday?", "padosi ki dukaan ki bikri", "pakka kottu sales", "How much rice did DMart sell?" and
# "sugar ka international price" were answered with THIS shop's own figures, as if they were the other party's.
_OTHER_PARTY = (r"(?:neighbou?r(?:ing|'?s)?|competitor(?:'?s|s')?|rival(?:'?s|s')?|brother'?s|sister'?s|friend'?s|cousin'?s"
                r"|uncle'?s|father'?s|relative'?s|someone else'?s|his|her|their)\s+(?:\w+\s+)?"
                r"(?:shops?|stores?|business(?:es)?|dukaa?n\w*|kottu\w*|company|companies|outlets?)"
                r"|competitor'?s|competitors'|competition'?s|(?:competitor|competitors|rival|rivals) (?:sales|prices?|rates?|revenue)"
                r"|padosi\w*|pados ki|पड़ोसी|पडोसी|दूसरी दुकान|dusr\w* (?:ki |ka |ke )?dukaa?n\w*"
                r"|pakka kottu|pakkana kottu|pakka (?:shop|store)|pakkinti|vere kottu|vere (?:shop|store)|పక్క కొట్టు|పక్క షాప\w*"
                r"|reliance(?: fresh| smart| retail| mart)?|d-?mart|big ?bazaa?r|big ?basket|blinkit|zepto|instamart|jio ?mart"
                r"|spencer'?s|walmart|more supermarket"
                r"|(?:international|global|world|mandi|wholesale market) (?:price|prices|rate|rates|bhav|dhar)"
                r"|cabinet|parliament|lok sabha|rajya sabha|supreme court|high court"
                r"|\w+(?:'s|s') (?:wife|husband|girlfriend|boyfriend)")
_NON_BUSINESS = re.compile(rf"{_W0}(?:{_COOK}|{_GENERAL}){_W1}|{_W0}(?:{_PERSONAL}){_W1}|{_W0}(?:{_OTHER_PARTY}){_W1}")
_HOWTO_RX = re.compile(rf"{_W0}(?:{_HOWTO}){_W1}")
_DISH_RX = re.compile(rf"{_W0}(?:{_DISH}){_W1}")
# business words that keep a "how do I make ..." question in scope ("how do I make more sales", "order ela cheyali")
_HOWTO_BUSINESS = re.compile(r"\b(?:sales?|money|profit|revenue|business|customers?|orders?|order|stock|discounts?|decisions?|meeting)\b")


def _non_business(n: NL.Normalised, product: dict | None) -> bool:
    """A question about cooking / health / the owner's own money / a general-assistant task (see _NON_BUSINESS)."""
    o = " ".join(n.original.lower().split())
    if _NON_BUSINESS.search(o) or _NON_BUSINESS.search(n.text):
        return True
    # "how do I make masala chai", "aloo paratha kaise banaye", "టమాటా పచ్చడి ఎలా చేయాలి": a how-to about a food or a dish
    howto = _HOWTO_RX.search(o) or _HOWTO_RX.search(n.text)
    return bool(howto and (product or _DISH_RX.search(o)) and not _HOWTO_BUSINESS.search(n.text))


_B = r"(?<![\wऀ-ॿఀ-౿])"  # word boundaries that also hold for Devanagari / Telugu letters
_E = r"(?![\wऀ-ॿఀ-౿])"
# A reference with nothing to refer to: Ask has no conversation history, so "that one", "woh wala", "iska", "అది", "daani" name
# no product, person or record. With no product named and no clear topic of its own, the question gets a clarification.
_ANAPHOR = re.compile(
    _B + r"(?:"
    r"(?:that|this|those|these|the other|the same) (?:one|ones|thing|things|item|items|stuff|guy|lady|person|product)"
    r"|(?:of|about|with|to|for|on|is|sell|order|buy|check) it(?=[?.!]*$)|him|her|he|she"
    r"|usne|isne|unhone|उसने|इसने|उन्होंने|వాడు|ఆమె"
    r"|(?:woh|wo|vo|voh|yeh|is|us) (?:wala|wali|wale|waala|waali|waale|cheez|chiz|cheezein|item|items|saamaan|saman|samaan|maal"
    r"|product|baat|din wali|din wala)"
    r"|iska|iski|iske|isko|uska|uski|uske|usko|unka|unki|unke|unko"
    r"|adi|idi|daani|dani|dhaani|daaniki|danni|vaadi|vaadu|aame|aayana"
    r"|aa (?:vastuvu|item|saruku|product|order|vishayam|pani|manishi|customer)"
    r"|(?:वो|वह|यह|ये|उस|इस) (?:वाला|वाली|वाले|चीज़|चीज|सामान|माल|बात|आइटम)|इसका|इसकी|इसके|इसको|उसका|उसकी|उसके|उसको|उनका|उनकी|उनके"
    r"|అది|ఇది|దాని|దీని|దానికి|దీనికి|దాన్ని|దీన్ని|వాడి|వాడు|ఆమె|ఆయన|ఆ (?:వస్తువు|సరుకు|ఐటమ్|ఆర్డర్|విషయం|పని|కస్టమర్)"
    r")" + _E)
# a relative clause gives the pronoun its antecedent in the same question ("jin cheezon ka stock khatam hai unka order")
_RELATIVE = re.compile(_B + r"(?:jo|jis|jin|jinka|jinki|jinke|jiska|jiski|jiske|जो|जिस|जिन|जिनका|जिसका)" + _E)
# Rules scored for every language (English included), on the glossed text:
#  * recurrence + a problem: "har hafte ... out of stock", "keep getting deferred", "prathi vaaram ... aipotundi" is a
#    recurring problem, not unavailable demand / reorder / a past decision ("every week" alone is not: "har hafte kitna becha");
#  * a deadline + a task + a person (or "who"): "Meera ko Friday tak kya karna tha?", "What was Kabir asked to send by
#    Wednesday?" asks about an assigned meeting action, not today's attention.
_RECUR_MARK = (r"(?:again and again|every (?:single )?(?:week|day|days|month|time|morning|evening|meeting)|each (?:week|day|month|time|meeting)"
               r"|keeps?|kept|the same (?:products?|items?|things?)|same (?:products?|items?|things?)"
               r"|repeatedly|always|often|frequently|regularly|time and again|over and over|(?:week|day|month|meeting) after (?:week|day|month|meeting))")
_RECUR_EVENT = (r"(?:postpon\w*|defer\w*|put off|pushed back|pushed|getting pushed|out of stock|run(?:s|ning)? (?:out|short)|ran out|running low|short(?:age)?"
                r"|late|delay\w*|missing|pending|not available|unavailable|complain\w*|problems?|issues?|overdue|stock ?outs?|went away|missed"
                r"|goes wrong|go wrong|piling up|pile up|piled up)")
_RECURRENCE = re.compile(rf"\b{_RECUR_MARK}\b.*\b{_RECUR_EVENT}\b|\b{_RECUR_EVENT}\b.*\b{_RECUR_MARK}\b")
_RECUR_MARK_INDIC = r"(?:ఒకే|రోజూ|ప్రతి రోజూ|रोज़|रोज|हर रोज़|एक ही)"
_RECUR_DISCOUNT_INDIC = re.compile(rf"{_RECUR_MARK_INDIC}.*\bdiscount\w*|\bdiscount\w*.*{_RECUR_MARK_INDIC}")
# discount given (how much was knocked off): "ఎంత తగ్గించి ఇచ్చాం", "kitna kam karke diya", "कितनी छूट दी"
_DISCOUNT_GIVEN = re.compile(r"తగ్గించి ఇచ్చ|tagginchi ich|kam karke di|कम करके दि|chhoot di|छूट दी|discount di(?:ya|ye|e)\b")
_RECUR_DISCOUNT = re.compile(rf"\b{_RECUR_MARK}\b.*\bdiscount\w*|\bdiscount\w*.*\b{_RECUR_MARK}\b")
_DAY = (r"(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|tomorrow|day after tomorrow|next week|month end"
        r"|end of (?:the )?(?:day|week|month)|\d{1,2}(?:st|nd|rd|th)?)")
_DEADLINE = re.compile(
    rf"\b(?:by|before|till|until|due(?: on| by| this| next)?|tak|lopala|lopu|lopa|loga|logaa|varaku) (?:this |next )?{_DAY}\b"
    rf"|\b{_DAY}(?:'s)? (?:tak|lopala|lopu|lopa|loga|logaa|varaku|deadline|ki deadline|ka deadline|wala|wali)\b"
    rf"|\b{_DAY} ?(?:तक|లోపల|లోపు|లోగా|వరకు)|\bby when\b|\bkab tak\b|कब तक|\beppati ?lo(?:pu|ga)\b|ఎప్పటిలోపు|ఎప్పటిలోగా"
    rf"|\b(?:which|what) date\b"
    rf"|\b(?:due|deadline)\b")
_TASK = re.compile(
    r"\b(?:do|send|submit|finish|complete|share|prepare|deliver|draft|call|check|follow up|supposed to|has to|had to|have to|needs? to"
    r"|asked to|due|deadline|tasks?|karna|karni|karne|bhejna|bhejni|bhejne|dena|deni|pura|poora|pampali|pampaali|pampinchali"
    r"|cheyali|cheyyali|ivvali|ivvaali|pampu|what should i)\b|भेज|करना|करनी|देना|पूरा|సబ్మిట్|పంపాలి|చేయాలి|ఇవ్వాలి|పంపించాలి")
_WHO = re.compile(r"\b(?:who|whom|kaun|kisko|kisne|kiska|kiski|evaru|evariki)\b|कौन|किसको|किसने|किसे|ఎవరు|ఎవరికి")
# who is meant to do something ("Who is supposed to send the fabric samples?"): an assigned meeting action
_ASSIGNED = re.compile(r"\b(?:supposed to|meant to|has to|have to|needs? to|asked to|responsible for|assigned to|in charge of)\b")
# how a named product is selling ("eggs kaisa sell ho raha hai", "paneer ela ammudu avtondi"): that product's figures
_HOW_SELLING = re.compile(r"\b(?:how|kaisa|kaise|kaisi|ela|elaa)\b.{0,25}\b(?:sell\w*|sold|moving|bik\w*)\b")


class Route:
    """How a question was routed: intent ("clarify" when Sunday will not guess), subject product, the per-intent scores, the
    winning margin and a 0..1 confidence, the options offered for a clarification, and the language identification."""

    def __init__(self, intent: str, product: dict | None, scores: dict, n: NL.Normalised, options: list[str] | None = None,
                 reason: str = ""):
        self.intent, self.product, self.scores, self.n = intent, product, scores, n
        self.options = options or []
        self.reason = reason
        ranked = sorted(scores.values(), reverse=True) + [0, 0]
        self.margin = ranked[0] - ranked[1]
        self.confidence = 0.0 if intent in ("clarify", "unknown") or not ranked[0] else round(min(1.0, self.margin / ranked[0] + 0.5), 2)
        self.source = "rules"  # "rules", or "model" when the learned layer changed the rules' verdict (see classify)
        self.model: dict | None = None  # the learned layer's class probabilities, when it ran

    @property
    def scope(self) -> str:
        """business (a retrieval intent), out_of_scope (unknown: nothing in the records answers it) or ambiguous (clarify)."""
        return "business" if self.intent in BUSINESS_INTENTS else "out_of_scope" if self.intent == "unknown" else "ambiguous"

    @property
    def language(self) -> str:
        lid = self.n.lang
        return "en" if lid is None else lid.lang

    def verdict(self) -> dict:
        """The classification result as data (no figures, no records)."""
        return {"intent": self.intent, "confidence": self.confidence, "scope": self.scope, "reason": self.reason,
                "language": self.language, "options": list(self.options), "source": self.source,
                "product": {"id": self.product["id"], "name": self.product["name"]} if self.product else None}


def _scores(q: str, product: dict | None, indic: bool) -> dict[str, float]:
    anchored = bool(_BUSINESS_ANCHOR.search(q))
    scores: dict[str, float] = {k: sum(1 for rx, ctx in zip(v, _CTX_IDX[k]) if rx.search(q) and (anchored or not ctx))
                                for k, v in _CUE_RX.items()}
    if product:
        scores["product_question"] += 1
        if re.search(r"\b(?:rate|price|daam|dhara|bhav)\b", q) and not scores["negotiators"] and not scores["past_decisions"] \
                and not _MEETING_WORDS.search(q):
            scores["product_question"] += 1  # "toor dal rate today", "mulmul dupatta ka price abhi kya hai"
        if _HOW_SELLING.search(q) and not re.search(r"\b(?:best|most|top|which|kaunsa|kaun sa)\b", q):
            scores["product_question"] += 1
        if scores["reorder"]:
            # "how much sugar should I order", "atta kitna aur mangwaun", "biyyam entha order cheyali": ordering the named
            # product is a reorder question (with the product as its subject), not a price / stock lookup
            scores["reorder"] += 1
    if indic:
        for k, rx, w in _INDIC_RX:
            if rx.search(q):
                scores[k] += w
        if _DECISION_WORDS.search(q) and not _MEETING_WORDS.search(q):
            # the decision is the head of the question ("what did I decide about potato price"); a decision taken IN a
            # meeting stays a meeting question
            scores["past_decisions"] += 1
            if product:
                scores["past_decisions"] += 1
        if product and _PRODUCT_DETAIL.search(q) and not _DECISION_WORDS.search(q):
            scores["product_question"] += 1  # "how many kg of rice are left": a question about that product
    return scores


# decisions over a period or across meetings ("decisions taken in our meetings over the past fortnight", "pichhle mahine
# meetings mein kya decide hua") are the owner's past decisions; one meeting's outcome ("what did we decide in the last
# meeting") stays a meeting question
_PERIOD = re.compile(r"\b(?:(?:last|past|previous|this) (?:\w+ )?(?:fortnight|weeks?|months?|days|quarter)|over the past|fortnight)\b")
_DECISION_HEAD = re.compile(r"\b(?:decid\w*|decisions?|reversed|overturned)\b")
# overdue work that has accumulated ("overdue tasks piling up", "kitne kaam overdue pade hain", "గడువు దాటిన పనులు ఎన్ని
# పేరుకుపోయాయి") is a recurring problem; "which tasks are overdue?" stays a meeting question
_OVERDUE_PILE = re.compile(r"\boverdue\b.*(?:\b(?:piling|pile|piled|pade|padi|pending|still|how many|kitne|kitni|enni|accumulat\w*)\b"
                           r"|పేరుకుపో|పెండింగ్|अधूरे|पड़े)|(?:\b(?:how many|kitne|enni)\b|ఎన్ని).*\boverdue\b")


def _all_language_rules(n: NL.Normalised, scores: dict[str, float]) -> None:
    """The rules every question gets, English included (see _RECURRENCE / _DEADLINE / _PERIOD / _OVERDUE_PILE above)."""
    q = n.text
    if _RECURRENCE.search(q):
        scores["recurring_problems"] += 2
    elif (_RECUR_DISCOUNT.search(q) or _RECUR_DISCOUNT_INDIC.search(q)) and not re.search(r"\b(?:who|whom|customers?|buyers?)\b", q):
        # discounting the same items again and again is a recurring problem; WHO keeps asking for discounts is negotiation
        scores["recurring_problems"] += 2
    if _DECISION_HEAD.search(q) and (re.search(r"\bmeetings\b", q) or _MEETING_WORDS.search(q) and _PERIOD.search(q)):
        scores["past_decisions"] += 2
    if _DISCOUNT_GIVEN.search(n.original.lower()) and not _RECUR_DISCOUNT_INDIC.search(q):
        scores["negotiators"] += 2
    if _OVERDUE_PILE.search(q):
        scores["recurring_problems"] += 3
    if _PENDING.search(q + " " + n.original) and (_NOW.search(q) or _FOR_ME.search(q) or _FOR_ME.search(n.original)):
        scores["attention_today"] += 2
    if _WHO.search(q) and _ASSIGNED.search(q) and _TASK.search(q) and not _DEADLINE.search(q):
        scores["meeting_question"] += 2
    names = [x for x in n.names if x.lower() not in _BUSINESS_NAMES]
    if _DEADLINE.search(q) and _TASK.search(q) and (names or _WHO.search(q) or _WHO.search(n.original)):
        scores["meeting_question"] += 2


# something waiting for the owner today / "for me" ("aaj mere liye kya pending hai", "pending approvals for me today",
# "pending lo naa kosam emaina unda") is today's attention; "which decisions are still pending" stays a past decision
_PENDING = re.compile(r"\bpending\b|बाकी|पेंडिंग|పెండింగ్")
_FOR_ME = re.compile(r"\b(?:for me|on me|mere liye|mere liya|naa kosam|naaku)\b|मेरे लिए|నా కోసం|నాకు")
_NOW = re.compile(r"\b(?:today|now|right now|this morning)\b")
# A team (WovenWhale) question about who does what, or by when ("tote sale post ఎవరు చేస్తున్నారు", "Bagru trial का PO किसके
# ज़िम्मे है", "Meera designs ఎప్పటికి ready చేయాలి", "EOSS ka kya plan bana"): an assigned meeting action / plan
_TEAM_WHO = re.compile(r"\b(?:who|whom|whose|kisko|kiske|kiska|kiski|evaru|evariki|evari|evaridi|evarivi)\b|\bkaun\b(?![- ]?s[aei]\b)"
                       r"|कौन(?![- ]?स)|किसको|किसके|किसका|किसकी|ఎవరు|ఎవరికి|ఎవరి")
_TEAM_WHEN = re.compile(r"\b(?:by when|kab tak|eppatiki|eppatilopu|which date|what date)\b|कब तक|किस तारीख़ तक|किस तारीख तक|ఎప్పటికి|ఎప్పటిలోపు")
_TEAM_OWNS = re.compile(r"\b(?:responsible|in charge|owns?|handling|zimme|zimma|baadhyata)\b|ज़िम्मे|जिम्मे|ज़िम्मा|బాధ్యత")
_TEAM_PLAN = re.compile(r"\b(?:plan|plans)\b.{0,20}\b(?:bana|banaya|bani|made|decided|final|tay|ready|chesam|chesaru)\b")
_BUSINESS_NAMES = {"wovenwhale", "woven", "whale", "kirana"}
_TEAM_OWES = re.compile(r"\b(?:owes?|owed|supposed to|meant to|working on|on (?:his|her) plate)\b")
_CUSTOMER = re.compile(r"\b(?:customers?|buyers?|discounts?|bargain\w*|negotiat\w*|haggl\w*)\b|ग्राहक|కస్టమర్")


def _team_rules(n: NL.Normalised, scores: dict[str, float], product: dict | None) -> None:
    """WovenWhale only: who / by when / who is responsible for a task, or what plan was made, is a meeting question."""
    q, o = n.text, n.original
    if _CUSTOMER.search(q) or _CUSTOMER.search(o) or _OUT_OF_SCOPE.search(q) or _OUT_OF_SCOPE.search(o) or _unresolved_reference(n):
        return  # customers are not the team; "who won the match" is out of scope; "isko kab tak karna hai?" names nothing
    if scores["reorder"] or scores["unavailable_demand"]:
        return  # "Palazzo ka restock kitna karna chahiye?" is about stock, not a person's task
    names = [x for x in n.names if x.lower() not in _BUSINESS_NAMES]
    if (_TEAM_WHO.search(q) or _TEAM_WHO.search(o) or _TEAM_WHEN.search(q) or _TEAM_WHEN.search(o)
            or _TEAM_OWNS.search(q) or _TEAM_OWNS.search(o) or _TEAM_PLAN.search(q)
            or names and not product and (_TASK.search(q) or _TEAM_OWES.search(q))) and not _OVERDUE_PILE.search(q):
        scores["meeting_question"] += 2


def _unresolved_reference(n: NL.Normalised) -> bool:
    """The question points at something ("that one", "woh wala", "అది") it never names, with no relative clause naming it."""
    return bool(_ANAPHOR.search(n.original) or _ANAPHOR.search(n.text)) and not _RELATIVE.search(n.original)


def rules_route(n: NL.Normalised, prods: list[dict], business: str | None = None) -> Route:
    """The deterministic rules router (rounds 1-4): pure, reads only the question and the catalogue names it is given."""
    r = _route(n, prods, business)
    if r.intent == "product_question" and not r.product and n.indic and not NL.unknown_words(n.original):
        # a Hindi / Telugu price / stock question that names nothing at all ("kitne ka hai bhai?", "ఎంత?"): ask which product.
        # A question with an unrecognised word may name a product in a spelling the catalogue lacks, and an English one keeps
        # its cue routing: their answer says plainly that no catalogue product matched (never a price or stock).
        return Route("clarify", None, r.scores, n, [], "no product named")
    return r


def _route(n: NL.Normalised, prods: list[dict], business: str | None = None) -> Route:
    q = n.text  # the question with recognised Hindi / Telugu words glossed into English (unchanged for English questions)
    product = match_product(prods, n.original, fuzzy=n.indic)
    scores = _scores(q, product, n.indic)
    _all_language_rules(n, scores)
    if business == "wovenwhale":
        _team_rules(n, scores, product)
    top = max(scores.values())
    if _non_business(n, product):
        return Route("unknown", None, scores, n, reason="outside the business")  # the product, if any, does not override this
    if top <= 1 and not product and (_OUT_OF_SCOPE.search(q) or _OUT_OF_SCOPE.search(n.original)):
        return Route("unknown", None, scores, n, reason="outside the business")
    tied = [k for k in _PRIORITY if scores[k] == top and top > 0]
    if not product and _unresolved_reference(n) and (top <= 1 or tied[0] == "product_question"):
        # "woh wala kitne ka hai?", "daani sangathi enti?", "how much is that one?": which one? Ask, never guess a product
        return Route("clarify", None, scores, n, [k for k in tied if k != "product_question"][:3], "reference without antecedent")
    joined = _JOINED.search(q)
    if not n.indic:  # English: cue routing (ties by _PRIORITY), plus the rules above and two joined topics
        if top == 0:
            return Route("unknown", None, scores, n)
        if joined and joined.group(1) != joined.group(2):
            opts = list(dict.fromkeys(_BROAD[joined.group(1)][:2] + _BROAD[joined.group(2)][:2]))
            if len(opts) > 1 and top <= 1:
                return Route("clarify", product, scores, n, opts[:3], "two topics joined")
        return Route(tied[0], product, scores, n)
    if joined and joined.group(1) != joined.group(2):
        opts = list(dict.fromkeys(_BROAD[joined.group(1)][:2] + _BROAD[joined.group(2)][:2]))
        # two topics joined ("stock and sales") are two questions, unless one clear head outside them wins by 2+
        clear_head = bool(tied) and tied[0] not in opts and top - max(scores[o] for o in opts) >= 2
        if len(opts) > 1 and not clear_head:
            return Route("clarify", product, scores, n, opts[:3], "two topics joined")
    if top == 0:
        broad = [w for w in re.findall(r"[a-z]+", q) if w in _BROAD]
        if not broad:
            return Route("unknown", None, scores, n)
        opts = list(dict.fromkeys(o for w in broad for o in _BROAD[w]))
        if product:
            opts = ["product_question", *opts]
        if len(opts) == 1:
            return Route(opts[0], product, scores, n)
        return Route("clarify", product, scores, n, opts[:3], "only a broad topic")
    if len(tied) > 1 and not all(frozenset((tied[0], t)) in _RELIABLE_TIES for t in tied[1:]):
        return Route("clarify", product, scores, n, tied[:3], "tie")
    ranked = sorted((k for k in _PRIORITY if scores[k] > 0), key=lambda k: -scores[k])
    if n.lang is not None and n.lang.strong == 0 and top < 2 and len(ranked) > 1:
        # only fuzzy Hindi / Telugu evidence (unlisted spellings) and a weak, contested intent: ask instead of guessing
        return Route("clarify", product, scores, n, ranked[:3], "low language confidence")
    return Route(tied[0], product, scores, n)


# ───────────── learned layer (optional): char n-grams + sentence-encoder vectors -> softmax heads ─────────────
# Trained by scripts/train_ask_intent.py (fixed seed, development data only) into the local, git-ignored artifact store
# (models/store.py: SUNDAY_MODEL_DIR or apps/api/.kaira-models, `ask_intent.<encoder>.npz` + manifest; build with
# `python scripts/build_kaira_models.py`). The model PROPOSES an intent (or "none": not a business question / not answerable
# without a clarification); `classify` decides. It is used only when the local encoder is available (encoder.available())
# and a verified artifact for that encoder exists; otherwise (missing, corrupt, built for another encoder or script
# version: logged once) the rules verdict is returned unchanged.
MODEL_CLASSES = (*BUSINESS_INTENTS, "none")
MODEL_KIND = "ask_intent"
MODEL_SCRIPT_VERSION = "ask-intent/2"
NGRAM_DIM = 1 << 14
_model_state: dict = {}
# rules abstentions that are high-precision by construction and always stand, whatever the model proposes
# Round 6: "two topics joined" added. The question names two topics ("discount aur stock batao"); the model can only pick
# one of them, which silently drops the other. With the round-6 retrained heads it answered that question as negotiators
# (test_sunday_r3_lang.test_ties_between_unrelated_intents_clarify_instead_of_guessing), so the rules' clarification
# offering both readings now always stands.
_RULES_FINAL = ("outside the business", "reference without antecedent", "no product named", "two topics joined")


def ngram_features(n: NL.Normalised) -> np.ndarray:
    """Hashed character 2-5-grams (within words, with boundary spaces) of the question as written plus its gloss, log(1+tf)."""
    text = " ".join(n.original.lower().split()) + " | " + n.text
    v = np.zeros(NGRAM_DIM, np.float32)
    for w in text.split():
        w = f" {w} "
        for k in (2, 3, 4, 5):
            for i in range(len(w) - k + 1):
                v[zlib.crc32(w[i:i + k].encode("utf-8")) & (NGRAM_DIM - 1)] += 1
    return np.log1p(v)


def encoder_texts(n: NL.Normalised) -> list[str]:
    """The two texts the encoder embeds: the question as written and its English gloss."""
    return [" ".join(n.original.split()), n.text]


def _softmax(z: np.ndarray) -> np.ndarray:
    z = z - z.max(-1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(-1, keepdims=True)


def model_path() -> Path:
    """Where the artifact for the configured encoder is looked up (it may not exist)."""
    from . import encoder
    from .models import store
    return store.paths(MODEL_KIND, encoder.key() or "unknown")[0]


def _load_model() -> dict | None:
    """The verified artifact for the configured encoder, or None (rules only). Loaded once per encoder and process."""
    from . import encoder
    from .models import store
    s = encoder.spec()
    k = s.get("key") or "unknown"
    if k not in _model_state:
        m = None
        try:
            arrays, meta = store.load(MODEL_KIND, k, script_version=MODEL_SCRIPT_VERSION,
                                      encoder={"repo": s.get("repo"), "revision": s.get("revision"), "file": s.get("file")})
            m = dict(arrays, meta=meta)
            ok = (tuple(meta.get("classes", ())) == MODEL_CLASSES and m["ng_W"].shape == (NGRAM_DIM, len(MODEL_CLASSES))
                  and m["ng_idf"].shape == (NGRAM_DIM,)
                  and m["enc_W"].shape == (2 * int(s.get("dim", 0)), len(MODEL_CLASSES))
                  and 0 <= float(meta["rules_weight"]) <= 1 and 0 <= float(meta["margin"]) <= 0.5)
            if not ok:
                store._log_once(f"ask-shape-{k}", f"kaira ask_intent.{k}: weights do not match this code; using rules only")
                m = None
        except Exception:  # missing / unreadable / mismatched artifact: rules only (store logs the reason once)
            m = None
        _model_state[k] = m
    return _model_state[k]


def model_available() -> bool:
    from . import encoder
    return encoder.available() and _load_model() is not None


def model_status() -> dict:
    """Diagnostics: whether the learned layer is in use, and why not."""
    from . import encoder
    from .models import store
    s = encoder.spec()
    st = store.status(MODEL_KIND, s.get("key") or "unknown", script_version=MODEL_SCRIPT_VERSION,
                      encoder={"repo": s.get("repo"), "revision": s.get("revision"), "file": s.get("file")})
    return {"in_use": model_available(), "encoder": encoder.status(), "artifact": st}


def model_proba(n: NL.Normalised) -> np.ndarray | None:
    """The learned layer's class probabilities (MODEL_CLASSES order), or None when it is unavailable."""
    if not model_available():
        return None
    from . import encoder
    m = _load_model()
    try:
        x = ngram_features(n) * m["ng_idf"]
        x /= max(float(np.linalg.norm(x)), 1e-9)
        p_ng = _softmax(x @ m["ng_W"].astype(np.float32) + m["ng_b"])
        e = encoder.embed(encoder_texts(n)).reshape(-1)
        e /= max(float(np.linalg.norm(e)), 1e-9)
        p_enc = _softmax(e @ m["enc_W"].astype(np.float32) + m["enc_b"])
    except Exception:  # an encoder failure mid-run is never fatal: the rules verdict stands
        return None
    return (p_ng + p_enc) / 2


def combine(rules: Route, p: np.ndarray, w: float, margin: float) -> Route:
    """Rules first; the model resolves only what the rules leave open.
      * a rules business intent stands (the model never overrides it, and never turns it into a figure-free answer);
      * a high-precision rules abstention (_RULES_FINAL: outside the business, a reference without antecedent, no product
        named, two topics joined (round 6)) stands;
      * any other rules abstention (no cue at all, a tie, only a broad topic, weak Hindi / Telugu evidence) goes to a vote: model probability, + w for "none" (the rules' abstention). The winner must lead by `margin`
        and be a business intent; otherwise the rules' unknown / clarification stands. The rules' product stays the subject.
    Chosen over a full rules + model vote after model selection: with the round-5 rules the vote let the model overturn
    correct rules answers (see docs/sunday/INTELLIGENCE_AND_REASONING.md, Round 5)."""
    n = rules.n
    probs = {c: round(float(x), 3) for c, x in zip(MODEL_CLASSES, p)}
    if rules.intent in BUSINESS_INTENTS or rules.reason in _RULES_FINAL:
        rules.model = probs
        return rules
    s = p.copy()
    s[MODEL_CLASSES.index("none")] += w
    order = np.argsort(-s, kind="stable")
    k = MODEL_CLASSES[order[0]]
    if k == "none" or s[order[0]] - s[order[1]] < margin:
        rules.model = probs
        return rules
    if k == "product_question" and not rules.product and n.indic and not NL.unknown_words(n.original):
        # a product question naming no product is a clarification anyway: keep the rules' own verdict (QA round 5: "bikri aur
        # stock" lost the rules' three "which did you mean?" readings to an option-less "which product?" from the model)
        rules.model = probs
        return rules
    out = Route(k, rules.product, rules.scores, n)
    if out.intent in BUSINESS_INTENTS:
        out.confidence = round(float(min(1.0, p[order[0]])), 2)
    out.source, out.model = "model", probs
    return out


def classify(n: NL.Normalised, prods: list[dict], business: str | None = None) -> Route:
    """The pure classification step: the question + the catalogue names in, a Route (verdict) out. No database, no business
    tool, no LLM. Rules always run; the learned layer joins only when the local encoder and the weights are available."""
    r = rules_route(n, prods, business)
    p = model_proba(n)
    if p is None:
        return r
    meta = _load_model()["meta"]
    return combine(r, p, float(meta["rules_weight"]), float(meta["margin"]))

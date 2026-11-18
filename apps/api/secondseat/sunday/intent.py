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
                     r"how(?:'s| is| has| was)? (?:the |our )?business", r"business (?:been|going|doing)", r"busier|quieter",
                     r"money (?:did|does|has|have) (?:the |our |my )?(?:shop|store|business|we|i) (?:make|made|earn\w*|take|bring)"],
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
    "reorder": [r"re-?order", r"restock\w*", r"order more", r"(?:dobara|phir se|fir se|malli) (?:banwa\w*|banva\w*|cheyinchali)",
                r"make more|produce more|remake", r"buy more", r"run(?:ning)? out", r"replenish", r"how much (?:to|should i) (?:buy|order)",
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
            # a name of two or more words whose every word has the same consonants as consecutive words of the question
            # ("नेहरू जैकेट" = "Nehru jacket": जैकेट -> "jeket", jacket -> "jket"). Single words are too short to match this way.
            if len(nw) > 1 and best is None:
                cn = [_consonants(k) for k in nk]
                if all(len(c) >= 2 for c in cn) and sum(map(len, cn)) >= 5:
                    ck = [_consonants(k) if k else "" for k in keys]
                    for i in range(len(ck) - len(cn) + 1):
                        if ck[i:i + len(cn)] == cn:
                            best = (sum(map(len, cn)), p)
                            break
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
_HOWTO = (r"how (?:do|to|can|should|would) (?:i |you |we |one )?(?:make|cook|prepare|store|keep|preserve|clean|wash)"
          r"|how long (?:should|do|does|to)|(?:best|right|correct|proper) way to (?:make|cook|prepare|store|keep|preserve|clean|wash|eat)"
          r"|banane (?:ka|ki|ke) (?:\w+ )?(?:tarika|tareeka|tarike|vidhi|recipe|process)|बनाने (?:का|की) (?:\w+ )?(?:तरीका|विधि)"
          r"|kaise (?:banate|banaate|banaye|banayen|banaen|banau|banaun|banti|banta|banega|pakate|pakaye)|banane ka tarika"
          r"|कैसे (?:बनाते|बनाएं|बनाये|बनाएँ|बनता|बनती|पकाते)|बनाने (?:की|का)"
          r"|ela (?:cheyali|cheyyali|chestaru|chesthaaru|vandali)|ఎలా (?:చేయాలి|చేస్తారు|వండాలి)")
def _consonants(k: str) -> str:
    return re.sub(r"[aeiou]", "", k)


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
    return scope_of(n, product) is not None


# ───────────── scope (round 6): which kind of question is this, before any intent or data access ─────────────
# Every question is first given a SCOPE with a reason:
#   business        one of this business's own records answers it (an intent below);
#   general         general knowledge, news, weather, sport, recipes, health, maths (Kaira has no general-knowledge source);
#   personal        the owner's personal life or money (income tax, a personal / home loan, a credit card, family matters);
#   other_business  another shop / company / brand / market's figures ("the shop next door", "DMart", "Fabindia");
#   other_entity    another person or organisation unrelated to these records (a minister, the GST council, a union);
#   ambiguous       nothing identifiable to refer to ("how much is that one?", "did he agree?") or two readings (clarify);
#   unsupported     a request Kaira cannot do: an action ("send a WhatsApp", "change the price of sugar to 50", "book a
#                   ticket") — Ask is read-only and never changes a record — or a topic Kaira keeps no records of.
# Only "business" ever reaches a retrieval tool (reasoning.ask). The non-business scopes are decided from the words alone, so
# reasoning.route can decide them BEFORE it reads even the catalogue names (prescope); a product name never overrides them
# ("dal makhani recipe" names the dal of Toor dal but is a recipe).
SCOPES = ("business", "general", "personal", "other_business", "other_entity", "ambiguous", "unsupported")
SCOPE_REASONS = {
    "general": "general knowledge, not this business's records",
    "personal": "the owner's personal life or money, not this business's records",
    "other_business": "another shop or company, not this business",
    "other_entity": "another person or organisation, not this business's records",
    "unsupported_action": "a request to do something; Kaira only answers questions and never changes records",
    "unsupported_topic": "a topic this business's records do not cover",
    "no_topic": "no business topic recognised",
}
_X = r"[\wऀ-ॿఀ-౿]"  # a letter of any of the three scripts
_FIRST_PERSON_OWN = re.compile(
    r"\b(?:should (?:i|we)|do (?:i|we) need|did (?:i|we)|have (?:i|we)|can (?:i|we)|are we|were we|our|ours|we|us|kya (?:main|hum)|mujhe|maine"
    r"|humne|hamne|hamara|hamari|hamare|mana|manam|memu|nenu)\b|मैंने|हमने|हमारा|हमारी|हमारे|मुझे|మనం|మేము|నేను|మన ")
# another shop, company, brand or market (the owner's own business is never one of these)
_OTHER_SHOP_NOUN = (r"(?:shops?|stores?|boutiques?|business(?:es)?|dukaa?n\w*|kottu\w*|compan(?:y|ies)|outlets?|brands?|showrooms?|malls?"
                    r"|supermarkets?|kirana|దుకాణం|దుకాణ\w*|కొట్టు\w*|షాప\w*|బ్రాండ్\w*|బుటీక\w*"
                    r"|दुकान\w*|बुटीक\w*|ब्रांड\w*|स्टोर\w*|शॉप\w*)")
_OTHER_SHOP_QUAL = (r"(?:neighbou?r(?:ing|'?s)?|next[- ]door|nearby|opposite|across the (?:road|street)|other|another|rival(?:'?s)?"
                    r"|competitor(?:'?s|s')?|competing|someone else'?s|brother'?s|sister'?s|friend'?s|cousin'?s|uncle'?s|father'?s"
                    r"|relative'?s|bagal(?: wal[aie])?|bagal ki|bagal ke|pados(?:\w*)?(?: wal[aie])?|padosi\w*|saamne(?: wal[aie])?"
                    r"|samne(?: wal[aie])?|dusr\w*|doosr\w*|pakka(?:na)?|pakkana|pakkinti|vere|edurugaa?|eduru"
                    r"|बगल(?: वाल[ाीे])?|पड़ोस\w*(?: वाल[ाीे])?|पडोस\w*(?: वाल[ाीे])?|पड़ोसी|सामने(?: वाल[ाीे])?|दूसर[ाीे]"
                    r"|పక్క|పక్కన|పక్కనున్న|వేరే|ఎదురు|ఎదురుగా|pakkanunna|pakkanunde)")
_OTHER_BUSINESS = re.compile(
    rf"(?<!{_X})(?:{_OTHER_SHOP_QUAL}\s+(?:{_X}+\s+){{0,2}}?{_OTHER_SHOP_NOUN}"
    rf"|{_OTHER_SHOP_NOUN}\s+(?:opposite|next door|nearby|across the (?:road|street)|down the (?:road|street)|round the corner"
    r"|on the corner|in the next lane)"
    r"|shop next door|store next door|next door|competitor'?s|competitors'?|competition'?s"
    r"|padosi\w*|pados ki|पड़ोसी|पडोसी|pakka kottu|pakkana kottu|pakkinti|పక్క కొట్టు|పక్క షాప\w*"
    # retail chains, marketplaces and well-known apparel / textile brands: never this business's records
    r"|reliance(?: fresh| smart| retail| mart| trends)?|d-?mart|big ?bazaa?r|big ?basket|blinkit|zepto|instamart|swiggy|jio ?mart"
    r"|(?:general|provision|departmental|kirana) stores?|super ?markets?|जनरल स्टोर|प्रोविजन स्टोर|सुपर ?मार्केट|సూపర్ ?మార్కెట్\w*"
    r"|spencer'?s|walmart|more (?:supermarket|retail)|ratnadeep|vijetha|star bazaa?r|amazon|flipkart|meesho|myntra|ajio|nykaa"
    r"|fab ?india|biba|manyavar|taneira|nalli|pothys|raymond|max fashion|pantaloons|westside|go ?colou?rs|w for woman"
    r"|डीमार्ट|रिलायंस|अमेज़न|अमेजन|फ्लिपकार्ट|ఫ్యాబ్ఇండియా|డీమార్ట్|రిలయన్స్|అమెజాన్"
    r"|(?:international|global|world|mandi|wholesale market|market) (?:price|prices|rate|rates|bhav|dhar|dhara)"
    rf")(?!{_X})")
# another person or organisation: government, elected officials, councils, boards, unions, courts
_OTHER_ENTITY = re.compile(
    rf"(?<!{_X})(?:ministers?|ministry|ministries|mantri\w*|mla|mlas|mp|mps|corporator|councillor|councilor|collector|tahsildar|tehsildar"
    r"|sarpanch|mayor|commissioner|municipal\w*|municipality|panchayat|government|govt|sarkar\w*|prabhutvam|council|cabinet|parliament"
    r"|committee|kameti|samiti|cm garu|cm sahab|the cm|bijli board|electricity board|water board|housing board|temple trust|mandir trust"
    r"|कमेटी|कमिटी|समिति|सीएम|కమిటీ|సీఎం|సమితి|ట్రస్ట్"
    r"|lok sabha|rajya sabha|assembly|supreme court|high court|court|police|rbi|reserve bank|election commission|prime minister"
    r"|pradhan ?mantri|chief minister|mukhya ?mantri|president|pm modi|modi|unions?|association|federation|sangham|sangh"
    r"|(?:handloom|textile|khadi|state|central|cotton|silk|tea|coffee|spices|electricity|water|cbse|tax|income tax|gst) "
    r"(?:board|department|dept|vibhag|shaakha)"
    r"|मंत्री\w*|मंत्रालय|सरकार\w*|विधायक|सांसद|पार्षद|कलेक्टर|नगर निगम|नगरपालिका|पंचायत|सरपंच|प्रधानमंत्री|मुख्यमंत्री|राष्ट्रपति"
    r"|संघ|यूनियन|बोर्ड|विभाग|अदालत|पुलिस|మంత్రి\w*|ప్రభుత్వ\w*|ఎమ్మెల్యే|కలెక్టర్\w*|మున్సిపాలిటీ|పంచాయతీ|సర్పంచ్|సంఘం\w*"
    r"|యూనియన్\w*|బోర్డు\w*|శాఖ\w*|ప్రధానమంత్రి|ముఖ్యమంత్రి|కోర్టు|పోలీస్\w*"
    rf")(?!{_X})")
# the owner's personal life or money
_FAMILY = (r"(?:wife|husband|son|daughter|kids?|children|child|mother|father|mom|mum|dad|sister|brother|in-laws?|family|beti|beta|bete"
           r"|bachch\w*|bacch\w*|biwi|biwi|patni|pati|bhai|behen|bahen|maa|papa|ammayi|abbayi|koduku|kuthuru|kooturu|pillalu|pilla"
           r"|bhaarya|bharya|amma|nanna|akka|chelli|anna|thammudu"
           r"|बेटी|बेटा|बेटे|बच्च\w*|पत्नी|बीवी|पति|भाई|बहन|माँ|मां|पापा|परिवार"
           r"|కూతురు|కొడుకు|అమ్మాయి|అబ్బాయి|పిల్లల\w*|భార్య|భర్త|అమ్మ|నాన్న|అక్క|చెల్లి|అన్న|తమ్ముడు)")
_PERSONAL_TOPIC = (r"(?:wedding|marriage|shaadi|shadi|pelli|school|college|fees?|tuition|birthday|anniversary|health|hospital|doctor"
                   r"|exams?|admission|loan|gift|surgery|medicine|शादी|स्कूल|फीस|फ़ीस|कॉलेज|अस्पताल|डॉक्टर|जन्मदिन|लोन"
                   r"|పెళ్లి|పెళ్ళి|స్కూల్|ఫీజు|కాలేజీ|కాలేజ్|ఆసుపత్రి|డాక్టర్|పుట్టినరోజు|లోన్)")
_PERSONAL_MONEY = (r"(?:personal (?:loan|income|finances?|expenses?|account|savings|tax|money)|income tax|tax return|itr|credit cards?"
                   r"|home loan|house loan|car loan|gold loan|education loan|insurance premium|life insurance|health insurance"
                   r"|term insurance|pension|provident fund|ppf|pf|savings account|fixed deposits?|fd|emis|my (?:own )?(?:salary|savings|taxes"
                   r"|bank|investments?|health|bp|blood pressure|sugar level|diabetes|weight)|blood sugar|sugar level|blood pressure"
                   r"|(?:ghar|makaan) (?:ka|ke) (?:loan|lon)|(?:loan|lon) (?:ki |ka |ke )?emi|emi (?:kitn\w+|bach\w+|baaki|entha|due)|personal|vyaktigat|vyaktigata"
                   r"|इनकम टैक्स|आयकर|क्रेडिट कार्ड|होम लोन|घर के लोन|पर्सनल|व्यक्तिगत|ईएमआई|बीमा|पेंशन"
                   r"|ఇన్‌కమ్ ట్యాక్స్|ఇన్కమ్ టాక్స్|క్రెడిట్ కార్డ్|క్రెడిట్ కార్డు|హోమ్ లోన్|పర్సనల్|వ్యక్తిగత|ఈఎంఐ|బీమా|పెన్షన్)")
_PERSONAL_RX = re.compile(rf"(?<!{_X})(?:{_PERSONAL}|{_PERSONAL_MONEY})(?!{_X})")
# a family member's matter ("my sister's wedding", "beti ki school fees", "మా అబ్బాయి కాలేజీ ఫీజు"): personal unless the
# question also asks a clear business question ("before I go to my daughter's school, what needs attention today?")
_FAMILY_TOPIC_RX = re.compile(
    rf"(?<!{_X})(?:{_FAMILY}(?:'s|ki|ke|ka|కి|కు|के|की|का)?\s+(?:{_X}+\s+){{0,3}}?{_PERSONAL_TOPIC}"
    rf"|{_PERSONAL_TOPIC}\s+(?:{_X}+\s+){{0,3}}?{_FAMILY})(?!{_X})")
# general knowledge / everyday topics the records never answer
_GENERAL_RX = re.compile(
    rf"(?<!{_X})(?:{_COOK}|{_GENERAL}|weather|forecast for (?:rain|tomorrow)|rain(?:s|ing|fall)?|will it rain|temperature|cricket"
    r"|ipl|world cup|football|match score|score|movies?|films?|cinema|songs?|jokes?|news|headlines|horoscope|rashifal|aqi|pollution"
    r"|global warming|climate change|gdp|exchange rate|dollar rate|capital of|who invented|who won"
    r"|square root|divided by|mausam|baarish|barish|varsham|vaana|vatavaranam|vaatavaranam|padutunda|kurustunda"
    r"|sinima|gaana|paata|banane (?:ka|ki|ke) (?:\w+ )?(?:tarika|tareeka|vidhi|recipe|process)|kaise bana\w*|ela chey(?:y)?ali"
    r"|मौसम|बारिश|क्रिकेट|मैच|स्कोर|फ़िल्म|फिल्म|ख़बर|खबर|वర్షం|వర్షం|వాతావరణం|క్రికెట్|మ్యాచ్|స్కోర్|సినిమా|పాట|వార్తలు"
    rf")(?!{_X})")
# "how much basmati goes into a biryani", "biryani lo basmati entha veyyali": a quantity for a dish is cooking
_DISH_AMOUNT = re.compile(
    rf"(?<!{_X})(?:veyyali|veyali|vesukovali|veyyaali|daalna|daalun|daalein|daale|dalna|dalein|goes? into|go in|put in|add to"
    rf"|needed for (?:a |the )?(?:{_DISH})|for (?:a |the |one |\d+ )?(?:{_DISH})|వేయాలి|వెయ్యాలి|डालना|डालें|डालूं)(?!{_X})")
# a request to DO something: send / message / call / remind, change / set / update a price or record, book / cancel /
# delete / approve. Ask is read-only: these are refused, never executed (English imperative at the start, after "please",
# "can you", ...; Hindi / Telugu imperative verb forms anywhere).
_ACTION_EN = re.compile(
    r"^(?:(?:please|pls|plz|kindly|can you|could you|will you|would you|can u|pls just|just|now|ok|okay|go ahead and|i want you to"
    r"|i need you to|i want to|i'd like to|i would like to|can we|could we|let's|lets|let us)\s+)*"
    r"(?:send|message|text|whatsapp|sms|email|e-mail|mail|call|ring|phone|remind|notify|ping|forward|reply to|write to|tell (?:all|every\w*|my|the) "
    r"|change|update|set|increase|decrease|raise|lower|reduce|put|mark|delete|remove|cancel|add|book|reserve|place|pay|transfer|refund"
    r"|approve|reject|confirm|accept|decline|post|publish|schedule|create|edit|block|unblock|assign|reassign|move|rename|withdraw"
    r"|record (?=a |an |the |this |that |\d)|log (?=a |an |the |this |that |\d))\b(?! me (?:which|what|who|how|when|where|of|about))")
# Hindi / Telugu imperatives. STRONG verbs always ask Kaira to act (send, change, increase, cancel, book ...); the generic
# "do it" verbs (kar do, karo, cheyyi, pettu ...) only with something to change or send in the question (a price, a number,
# a message, a booking: "aloo ka rate 35 kar do", "sabko SMS kar do") -- never a read request ("online tho compare chey").
_ACTION_STRONG = re.compile(
    rf"(?<!{_X})(?:bhej\s*do|bhejo|bhej\s*dena|bhej\s*dijiye|bhejiye|bhijwa\s*do|badal\s*do|badlo|hata\s*do|book\s*karo"
    r"|book\s*kar\s*do|cancel\s*karo|cancel\s*kar\s*do|badha\s*do|badhao|badhaa\s*do|ghata\s*do|ghatao|band\s*kar\s*do"
    r"|pampu|pampandi|pampinchu|pampinchandi|pampey|pampeyi|marchu|marchandi|maarchu|maarchandi|teeseyyi|teeseyi|teeseyandi"
    r"|penchu|penchandi|tagginchu(?:\s+cheyyi)?|book\s*cheyyi|cancel\s*cheyyi"
    r"|भेज\s*दो|भेजो|भेज\s*दीजिए|भेज\s*दें|बदल\s*दो|बदलो|हटा\s*दो|बुक\s*करो|बढ़ा\s*दो|घटा\s*दो|बंद\s*कर\s*दो"
    r"|పంపు|పంపండి|పంపించు|పంపించండి|పంపేయి|మార్చు|మార్చండి|తీసేయి|తీసేయండి|పెంచు|పెంచండి"
    r"|हटाओ|हटा\s*दीजिए|मिटा\s*दो|मिटाओ|डिलीट\s*करो|डिलीट\s*कर\s*दो|रद्द\s*करो|रद्द\s*कर\s*दो|कैंसल\s*करो|कैंसल\s*कर\s*दो"
    r"|मंज़ूर\s*करो|मंजूर\s*करो|मंज़ूर\s*कर\s*दो|मंजूर\s*कर\s*दो|अप्रूव\s*करो|अप्रूव\s*कर\s*दो"
    r"|tolaginchu|tolaginchandi|aamodinchu|aamodinchandi|amodinchu|amodinchandi|raddu\s*cheyyi|raddu\s*cheyandi"
    r"|తొలగించు|తొలగించండి|ఆమోదించు|ఆమోదించండి|రద్దు\s*చేయి|రద్దు\s*చేయండి|రద్దు\s*చెయ్యి|డిలీట్\s*చేయి|డిలీట్\s*చేయండి"
    rf")(?!{_X})")
_ACTION_WEAK = re.compile(
    rf"(?<!{_X})(?:kar\s*do|kardo|kar\s*dena|kar\s*dijiye|kar\s*dijie|karwa\s*do|laga\s*do|lagao|daal\s*do|likh\s*do"
    r"|कर\s*दो|कर\s*दीजिए|कर\s*दें|लगा\s*दो"
    rf")(?!{_X})"
    rf"|(?<!{_X})(?:cheyyi|cheyi|cheyandi|cheyyandi|chey|pettu|pettandi|pettey|करो|చేయి|చెయ్యి|చేయండి|చెయ్యండి|పెట్టు|పెట్టండి)"
    rf"(?:\s+(?:please|plz|pls|jaldi|abhi|ippude|ventane|now|system\s*(?:mein|lo)))?[\s?.!।]*$")
_READ_VERB = re.compile(rf"(?<!{_X})(?:dikhao|dikhaiye|dikha do|batao|bataiye|bata do|bolo|chupinchu|chupinchandi|chupi|cheppu|cheppandi"
                        r"|kiye|kiya|ki|hue|hua|chesina|chesam|chesaru|दिखाओ|बताओ|बताइए|చూపించు|చెప్పు|చెప్పండి)(?!" + _X + ")")
_MUTATION_CONTEXT = re.compile(

    rf"(?<!{_X})(?:\d+|price|prices|rate|rates|daam|dhara|bhav|mrp|sms|message|msg|whatsapp|dm|reminder|reminders|mail|email|call"
    r"|cancel|delete|approve|reject|confirm|book|booking|update|change|set|salary|stock|entry|offer|post|ticket|instagram|status"
    r"|band|close|open|discount|paanch|das|bees|pachaas|sau|yaabhai|vanda"
    r"|दाम|रेट|भाव|मैसेज|स्टॉक|ఎస్ఎంఎస్|ధర|రేటు|మెసేజ్|వాట్సాప్|టికెట్|బుక్|స్టాక్|పచ్చాస్|పది|యాభై|వంద"
    rf"|పచాస|पचास|दस|बीस|सौ)(?!{_X})")


def scope_of(n: NL.Normalised, product: dict | None = None, scores: dict | None = None) -> tuple[str, str] | None:
    """(scope, reason) for a question that is NOT a business question, or None. Pure: the question's words (and, for the how-to
    rule only, the catalogue product it names) decide; nothing else is read. Order: an action request, another business,
    another person / organisation, the owner's personal matters, general knowledge."""
    o = " ".join(n.original.lower().split())
    t = n.text
    # (an English imperative counts in a mixed question too -- "send a whatsapp to all my udhaar customers" -- unless a Hindi /
    # Telugu READ verb makes it a request to show something: "reject kiye hue deals dikhao")
    if (_ACTION_EN.search(o) and not (n.indic and _READ_VERB.search(o))) or _ACTION_STRONG.search(o) \
            or (_ACTION_WEAK.search(o) and _MUTATION_CONTEXT.search(o)):
        return "unsupported", SCOPE_REASONS["unsupported_action"]
    own = _FIRST_PERSON_OWN.search(o) and not re.search(r"\b(?:compar\w*|vs|versus|than (?:we|us|me|mine|ours))\b", o)
    if (_OTHER_BUSINESS.search(o) or _OTHER_BUSINESS.search(t)) and not own:
        return "other_business", SCOPE_REASONS["other_business"]
    if (_OTHER_ENTITY.search(o) or _OTHER_ENTITY.search(t)) and not own:
        return "other_entity", SCOPE_REASONS["other_entity"]
    if _PERSONAL_RX.search(o) or _PERSONAL_RX.search(t):
        return "personal", SCOPE_REASONS["personal"]
    if scores is not None and max(scores.values()) <= 1 and (_FAMILY_TOPIC_RX.search(o) or _FAMILY_TOPIC_RX.search(t)):
        return "personal", SCOPE_REASONS["personal"]
    if _NON_BUSINESS.search(o) or _NON_BUSINESS.search(t):
        return ("other_business" if re.search(_OTHER_PARTY, o) else "general"), SCOPE_REASONS["general"]
    howto = _HOWTO_RX.search(o) or _HOWTO_RX.search(t)
    dish = _DISH_RX.search(o)
    if (howto and (product or dish) or dish and _DISH_AMOUNT.search(o)) and not _HOWTO_BUSINESS.search(t):
        # "how do I make masala chai", "aloo paratha kaise banaye", "టమాటా పచ్చడి ఎలా చేయాలి": a how-to about a food or a dish
        return "general", SCOPE_REASONS["general"]
    return None


_B = r"(?<![\wऀ-ॿఀ-౿])"  # word boundaries that also hold for Devanagari / Telugu letters
_E = r"(?![\wऀ-ॿఀ-౿])"
# A reference with nothing to refer to: Ask has no conversation history, so "that one", "woh wala", "iska", "అది", "daani" name
# no product, person or record. With no product named and no clear topic of its own, the question gets a clarification.
_ANAPHOR = re.compile(
    _B + r"(?:"
    r"(?:that|this|those|these|the other|the same) (?:one|ones|thing|things|item|items|stuff|guy|lady|person|product)"
    r"|(?:of|about|with|to|for|on|is|sell|order|buy|check) it(?=[?.!]*$)|him|her|he|she|they|them"
    r"|(?:is|was|has) it (?:been )?(?:done|finished|ready|over|sorted|fixed|paid|sent|delivered|confirmed|approved|settled)"

    r"|usne|isne|unhone|उसने|इसने|उन्होंने|వాడు|ఆమె"
    r"|(?:woh|wo|vo|voh|yeh|is|us) (?:wala|wali|wale|waala|waali|waale|cheez|chiz|cheezein|item|items|saamaan|saman|samaan|maal"
    r"|product|baat|din wali|din wala)"
    r"|iska|iski|iske|isko|uska|uski|uske|usko|unka|unki|unke|unko"
    r"|adi|idi|daani|dani|dhaani|daaniki|danni|vaadi|vaadu|aame|aayana"
    r"|aa (?:vastuvu|item|saruku|product|order|vishayam|pani|manishi|customer|okkati|okati|okkatii)|atanu|athanu|aavida"
    r"|(?:वो|वह|यह|ये|उस|इस) (?:वाला|वाली|वाले|चीज़|चीज|सामान|माल|बात|आइटम)|इसका|इसकी|इसके|इसको|उसका|उसकी|उसके|उसको|उनका|उनकी|उनके"
    r"|అది|ఇది|దాని|దీని|దానికి|దీనికి|దాన్ని|దీన్ని|వాడి|వాడు|ఆమె|ఆయన|అతను|ఆవిడ|ఆ (?:వస్తువు|సరుకు|ఐటమ్|ఆర్డర్|విషయం|పని|కస్టమర్|ఒక్కటి)"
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
_RECUR_EVENT_RX = re.compile(rf"\b{_RECUR_EVENT}\b")
# recurrence in Hindi / Telugu words (glossing leaves these as written) and "how many times"
_RECUR_ANY_MARK = re.compile(
    r"\b(?:every (?:evening|night|morning|weekend|sunday|saturday|monday|festival|season)|har (?:shaam|sham|subah|raat|din|roz|week|hafte"
    r"|mahine|month|baar|bar|saal)|roz(?:ana)?|rozaana|prati (?:roju|rooju|vaaram|varam|week|nela|month|saari|sari|saayantram"
    r"|sayantram|saayankalam|udayam|raatri|sunday|aadivaaram)|prathi (?:roju|vaaram|nela|saari|saayantram)|how many times|kitni (?:baar|bar|dafa)"
    r"|enni (?:saarlu|sarlu|saarlu)|ennisaarlu|ennisarlu|malli malli|pade pade|again and again|regular(?:ly| ga| gaa)|every time"
    r"|each time|prathisaari|pratisaari|har baar)\b|ఎన్నిసార్లు|ప్రతిసారి|ప్రతి సారి"

    r"|हर (?:शाम|सुबह|रात|दिन|हफ्ते|हफ़्ते|महीने|बार)|रोज़|रोज|कितनी बार|బార్ బార్|ప్రతి|ఎన్ని సార్లు|పదే పదే|మళ్ళీ మళ్ళీ")
_RECUR_ANY_EVENT = re.compile(
    r"\b(?:spoil\w*|rott\w*|go(?:es|ing)? bad|wast\w*|damag\w*|kharab\w*|kharaab\w*|sad (?:ja|jaa)\w*|paadai\w*|padai\w*|break\w*|broke"
    r"|repairs?|repair\w*|breakdowns?|reject\w*|defects?|fault\w*|leak\w*|short|late|delay\w*|out of stock|running low|run(?:s|ning)? out"
    r"|ran out|finish\w*|khatam|aipot\w*|ayipot\w*|deri|der se|late ga|paadav\w*|padav\w*|left over|leftover|unsold|bach ja\w*"
    r"|migili\w*|complain\w*|returns?)\b|देरी|देर से|बच जा\w*|ఆలస్య\w*|మిగిలిపో\w*|పాడవ\w*"
    r"|ख़राब|खराब|सड़|टूट|रिपेयर|ఖరాబ్|పాడై\w*|రిపేర్\w*|రిపేరు\w*|విరిగ\w*|అయిపోతు\w*|అయిపో\w*")
# who decided: the owner's business ("we") is a past decision; a meeting / the team / "it was decided" is a meeting question
_WE_DECIDED = re.compile(r"\b(?:did we decide|have we decided|we decided|we've decided|decide chesam\w*|decide chesaam\w*|nirnayincham\w*"
                         r"|nirnayinchaam\w*|humne kya (?:decide|tay)\w*|hamne kya (?:decide|tay)\w*)\b|నిర్ణయించాం|నిర్ణయించాము"
                         r"|నిర్ణయించుకున్నాం|హమ్నే|हमने क्या (?:तय|फैसला|डिसाइड)")
_I_DECIDED = re.compile(r"\b(?:did i decide|have i decided|i decided|maine kya (?:decide|tay|faisla)\w*|nenu emi decide chesa\w*)\b"
                        r"|मैंने क्या (?:तय|फैसला|डिसाइड)|నేను ఏం నిర్ణయించ")
_THEY_DECIDED = re.compile(
r"\b(?:decide chesaru|decide chesaaru|decide chesindi|decide ayyind\w*|decide aindi|nirnayincharu|nirnayinchaaru"
                           r"|nirnayam ayyind\w*|teermaaninchaaru|teermanincharu|did they decide|they decided|was it decided"
                           r"|has it been decided)\b|నిర్ణయించారు|తీర్మానించారు|నిర్ణయం అయ్యింది|డిసైడ్ చేశారు|డిసైడ్ అయ్యింది")

_RECUR_MARK_INDIC = r"(?:ఒకే|రోజూ|ప్రతి రోజూ|रोज़|रोज|हर रोज़|एक ही)"
_RECUR_DISCOUNT_INDIC = re.compile(rf"{_RECUR_MARK_INDIC}.*\bdiscount\w*|\bdiscount\w*.*{_RECUR_MARK_INDIC}")
# discount given (how much was knocked off): "ఎంత తగ్గించి ఇచ్చాం", "kitna kam karke diya", "कितनी छूट दी"
_DISCOUNT_GIVEN = re.compile(r"తగ్గించి ఇచ్చ|tagginchi ich|kam karke di|कम करके दि|chhoot di|छूट दी|discount di(?:ya|ye|e)\b"
                             r"|tagginchamu|tagginchaamu|tagginchaam|tagginchaanu|తగ్గించాము|తగ్గించాం|తగ్గించాను")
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
                 reason: str = "", scope: str | None = None):
        self.intent, self.product, self.scores, self.n = intent, product, scores, n
        self._scope = scope if intent == "unknown" else None  # set by the scope step (scope_of) for a non-business question
        self.options = options or []
        self.reason = reason
        ranked = sorted(scores.values(), reverse=True) + [0, 0]
        self.margin = ranked[0] - ranked[1]
        self.confidence = 0.0 if intent in ("clarify", "unknown") or not ranked[0] else round(min(1.0, self.margin / ranked[0] + 0.5), 2)
        self.source = "rules"  # "rules", or "model" when the learned layer changed the rules' verdict (see classify)
        self.model: dict | None = None  # the learned layer's class probabilities, when it ran

    @property
    def scope(self) -> str:
        """One of SCOPES: business (a retrieval intent), ambiguous (a clarification), or the non-business scope the scope step
        found (general / personal / other_business / other_entity / unsupported). An unknown with no scope rule is "general"
        (no business topic recognised)."""
        if self.intent in BUSINESS_INTENTS:
            return "business"
        if self.intent == "clarify":
            return "ambiguous"
        return self._scope or "general"

    @property
    def in_scope(self) -> bool:
        """True only for a business question: the only scope that may read business records."""
        return self.scope == "business"

    @property
    def language(self) -> str:
        lid = self.n.lang
        return "en" if lid is None else lid.lang

    def verdict(self) -> dict:
        """The classification result as data (no figures, no records)."""
        return {"intent": self.intent, "confidence": self.confidence, "scope": self.scope, "reason": self.reason,
                "scope_reason": scope_reason(self),
                "language": self.language, "options": list(self.options), "source": self.source,
                "product": {"id": self.product["id"], "name": self.product["name"]} if self.product else None}


# getting more of a named product: "should I get", "do I need", "kitne aur", "kavali", "मँगाने चाहिए"
_NEED_MORE = re.compile(r"\b(?:should|do|shall|must) (?:i|we) (?:get|buy|need|order|bring|stock|pick up)\b|\bneed (?:more|to get)\b"
                        r"|\b(?:kitn[aei]|kitne) aur\b|\baur (?:chahiye|lana|lena|mangwa\w*)\b|कितन[ाेी] और|और चाहिए")
_NEED_QTY = re.compile(r"\b(?:how much|how many|kitn[aei]|entha|enni)\b|कितन[ाेी]|ఎంత|ఎన్ని")
_NEED_VERB = re.compile(r"\b(?:kavali|kaavali|kaavaali|chahiye|order more|order|teppinch\w*|mangw\w*)\b|కావాలి|చాలు|चाहिए|ऑर्डर")
_ORDER_HOW_MANY = re.compile(r"\border (?:kar(?:e|ein|en|un|u|oon|na|ni|ne)|cheyy?ali|cheyy?aali|pettali|dena|deni|dein|den)\b"
                             r"|(?:ऑर्डर|order) (?:करें|करूँ|करूं|करना|देना|दें)|(?:ఆర్డర్|order) (?:చేయాలి|చెయ్యాలి|పెట్టాలి)")
_WHAT_WHICH = re.compile(r"\b(?:what|which|kya|kaunsa|kaunse|kaun sa|kaun se|emi|em|enti|evi|ye)\b|क्या|कौन सा|कौनसा|कौन से|ఏమి|ఏం|ఏవి|ఏ ")

# a named period: month names, last / this week / month / year, yesterday
_PERIOD_NAMED = re.compile(r"\b(?:january|february|march|april|june|july|august|september|october|november|december|jan|feb"
                           r"|apr|jun|jul|aug|sep|sept|oct|nov|dec|(?:last|this|previous|past) (?:week|month|year|fortnight)"
                           r"|yesterday|day before yesterday)\b")


def _scores(q: str, product: dict | None, indic: bool, orig: str = "") -> dict[str, float]:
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
        if _NEED_MORE.search(q) or _NEED_MORE.search(orig) or _NEED_QTY.search(q) and _NEED_VERB.search(q + " " + orig):
            # "how much sugar should I get", "do I need onions for tomorrow", "tote bag kitne aur chahiye", "ullipayalu repu
            # entha kavali", "दुपट्टे कितने और मँगाने चाहिए": how much of a named product to get is a reorder question
            scores["reorder"] += 2
        if re.search(r"\d+\s*(?:rs|rupees?|₹|/-)?\s*(?:a|per|/)\s*(?:kg|kilo|litre|liter|l|packet|pack|piece|dozen)\b|₹\s*\d+|\brs\.?\s*\d+", q) \
                and not scores["reorder"]:
            scores["product_question"] += 2  # "is mustard oil 170 a litre still or did it change?": a named product's price
        if scores["sales_change"] and _PERIOD_NAMED.search(q) and not scores["reorder"]:

            # "October lo kurta ammakalu entha", "linen kurta sales last month": the product's sales over a period
            scores["sales_change"] += 2
        if scores["reorder"]:
            # "how much sugar should I order", "atta kitna aur mangwaun", "biyyam entha order cheyali": ordering the named
            # product is a reorder question (with the product as its subject), not a price / stock lookup
            scores["reorder"] += 1
    if (_NEED_QTY.search(q + " " + orig) or _WHAT_WHICH.search(q + " " + orig)) and _ORDER_HOW_MANY.search(q + " " + orig):
        scores["reorder"] += 2  # "ऊनी स्टोल कितने ऑर्डर करें?", "రేపు ఏమి ఆర్డర్ పెట్టాలి": what / how many to order
    if indic:
        demand = re.search(r"\basked for\b|\bmaang\w*", q)
        for k, rx, w in _INDIC_RX:
            if rx.search(q) and not (k == "recurring_problems" and (demand or _NOT_KEPT.search(orig))):
                # (what customers keep asking for that we do not have is unavailable demand, not a recurring problem)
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
_DECISION_HEAD = re.compile(r"\b(?:decid\w*|decisions?|reversed|overturned|reject\w*|approv\w*)\b")
# overdue work that has accumulated ("overdue tasks piling up", "kitne kaam overdue pade hain", "గడువు దాటిన పనులు ఎన్ని
# పేరుకుపోయాయి") is a recurring problem; "which tasks are overdue?" stays a meeting question
_LATE_WORK = re.compile(r"\boverdue\b|\bdeadline (?:cross\w*|daat\w*|nikal\w*|miss\w*|paar)|\bpast (?:its |the |their )?deadlines?"
                        r"|\bbehind schedule\b|samay se peeche|समय से पीछे|डेडलाइन (?:निकल|पार|क्रॉस)|గడువు దాటి\w*|గడువు మించి\w*")
# "is anything / any one piece of work late" (singular or existential), as opposed to a list of tasks
_ANY_ONE = re.compile(r"\b(?:anything|any work|any task|kuch|kaunsa kaam|kaun sa kaam|koi kaam|edaina|edainaa|what'?s overdue)\b"
                      r"|कौन सा काम|कोई काम|ఏదైనా|ఏ పని")
_LATE_WORK_ELSEWHERE = re.compile(r"\b(?:meetings?|action items?|whose|kiska|kiske|kiski|evarivi|evaridi|owners?|team)\b|ఎవరివి|किसके|किसका")
_NOW_IND = re.compile(r"\b(?:abhi|ippudu|ippude)\b|अभी|ఇప్పుడు")
_WAITING_ME = re.compile(r"\bapprovals\b|\bpending approval|\bwait\w* (?:for|on) me\b|\b(?:mere|meri|naa|my) (?:approval|manzoori|aamodam)"
                         r"|मंज़ूरी के लिए|मंजूरी के लिए|ఆమోదం కోసం|approve cheyy?alsina|\bruke\b|रुके|ఆగిన|\baagina\b")
# the decisions TAKEN in a meeting, listed ("कौन-कौन से फ़ैसले हुए", "kya kya decisions liye", "తీసుకున్న నిర్ణయాలు")
_DECISION_LIST = re.compile(r"\b(?:kya kya|kaun-?kaun se|which all) (?:\w+ )?decisions?\b|\bdecisions (?:liye|taken|teesukunna\w*)\b"
                            r"|తీసుకున్న నిర్ణయాలు|कौन-कौन से फ|क्या-क्या फ")

_YES_NO = re.compile(r"\b(?:yes or no|haan ya na(?:a|hi)?|avunu leda kaadu)\b|\bfinal kya hua\b|\bfinal (?:chesam\w*|chesaam\w*|chesaamu)\b"
                     r"|फ़ाइनल क्या हुआ|फाइनल क्या हुआ")
_NOT_KEPT = re.compile(r"\b(?:rakhte|rakhta|rakhti) (?:hi )?nahi|\bnahi rakhte\b|रखते (?:ही )?नहीं|नहीं रखते|\b(?:we|i) (?:don'?t|do not|never) "
                       r"(?:keep|sell|carry|stock)\b|\bmanam ammam\b|మనం అమ్మని|మనం అమ్మం|అమ్మని వస్తువు|\bammani\b"
                       r"|[\"'“]?nahi hai[\"'”]? bol\w*|[\"'“]?ledu[\"'”]? ani cheppa\w*|\bmanam ammam\w*")
_PEOPLE_WANTED = re.compile(r"\b(?:log|people|customers?|grahak|buyers)\b.{0,40}\b(?:chahte|chahti|wanted|want\w*|order more|maang\w*|asked)\b")
_OVERDUE_PILE = re.compile(r"\boverdue\b.*(?:\b(?:piling|pile|piled|pade|padi|pending|still|how many|kitne|kitni|enni|accumulat\w*)\b"
                           r"|పేరుకుపో|పెండింగ్|अधूरे|पड़े)|(?:\b(?:how many|kitne|enni)\b|ఎన్ని).*\boverdue\b")


def _all_language_rules(n: NL.Normalised, scores: dict[str, float]) -> None:
    """The rules every question gets, English included (see _RECURRENCE / _DEADLINE / _PERIOD / _OVERDUE_PILE above)."""
    q = n.text
    o = " ".join(n.original.lower().split())
    if _RECURRENCE.search(q) or _RECUR_ANY_MARK.search(q + " " + o) and (_RECUR_ANY_EVENT.search(q + " " + o)
                                                                        or _RECUR_EVENT_RX.search(q)):
        # the same problem again and again: "milk running out every evening", "har shaam tamatar khatam", "prati saayantram
        # paalu aipotunnaya", "ప్రతి వారం టమాటాలు పాడైపోతున్నాయా", "లూమ్ రిపేర్లు ఎన్ని సార్లు వచ్చాయి" -- unless the head is what
        # customers asked for that we did not have ("kaunsi cheez baar baar maangi ja rahi hai jo stock mein nahi")
        if not (scores["unavailable_demand"] and re.search(r"\basked for\b|\bask(?:ed|ing)? for\b|\bmaang\w*", q)):
            scores["recurring_problems"] += 3 if scores["reorder"] else 2
    elif (_RECUR_DISCOUNT.search(q) or _RECUR_DISCOUNT_INDIC.search(q)) and not re.search(r"\b(?:who|whom|customers?|buyers?)\b", q):
        # discounting the same items again and again is a recurring problem; WHO keeps asking for discounts is negotiation
        scores["recurring_problems"] += 2
    if _DECISION_HEAD.search(q) and (re.search(r"\bmeetings\b", q) or _MEETING_WORDS.search(q) and _PERIOD.search(q)):
        scores["past_decisions"] += 2
    if _DISCOUNT_GIVEN.search(n.original.lower()) and not _RECUR_DISCOUNT_INDIC.search(q):
        scores["negotiators"] += 2
    if _OVERDUE_PILE.search(q):
        scores["recurring_problems"] += 3
    elif (_LATE_WORK.search(q) or _LATE_WORK.search(o)) and not _LATE_WORK_ELSEWHERE.search(q + " " + o) \
            and (_NOW.search(q) or _NOW_IND.search(o) or _ANY_ONE.search(q + " " + o)) \
            and not [x for x in n.names if x.lower() not in _BUSINESS_NAMES and not _ANAPHOR.fullmatch(x.lower())]:
        # work past its deadline, asked about as a whole ("What's overdue right now?", "Kaunsa kaam deadline cross kar chuka
        # hai?", "గడువు దాటిన పని ఏదైనా ఉందా?", "कौन सा काम समय से पीछे चल रहा है?") is what needs attention; overdue items of a
        # meeting / a person / "whose" stay meeting questions, and so does a list of them ("which tasks are overdue?",
        # "kaunse kaam overdue hain?", "గడువు దాటిన పనులు ఏవి?")
        scores["attention_today"] += 3
    if (_NOW.search(q) or _NOW_IND.search(o)) and (_WAITING_ME.search(q) or _WAITING_ME.search(o)) \
            and not re.search(r"\b(?:baaki|baki|still|abhi tak)\b|बाकी|बाक़ी", o):  # "abhi approve hone baaki": still pending

        # "आज कौन से सौदे मेरी मंज़ूरी के लिए रुके हैं?", "Pending approvals kitne hain abhi?", "Ivvala approve cheyyalsina deals enni?":
        # what waits for the owner today
        scores["attention_today"] = max(v for k, v in scores.items() if k != "attention_today") + 1
    elif _NOW.search(q) and re.search(r"\b(?:due|deadline)\b", q) and re.search(r"\btasks?\b", q):
        scores["attention_today"] += 2  # "Today kaunse tasks due hain?"
    if (_DECISION_LIST.search(q) or _DECISION_LIST.search(o)) and _MEETING_WORDS.search(q) and not _THEY_DECIDED.search(o) \
            and not _RECURRENCE.search(q):

        scores["past_decisions"] += 3  # the list of decisions taken ("Last meeting lo decisions emiti?", "कौन-कौन से फ़ैसले हुए")
    if _YES_NO.search(o):
        scores["past_decisions"] += 2  # "Did we finally say yes or no to the lehenga line?", "Lehenga line pe final kya hua?"
    if _NOT_KEPT.search(o) or _NOT_KEPT.search(q) or (_PEOPLE_WANTED.search(q) and re.search(r"\b(?:out of stock|not available)\b", q)):
        # what people asked for that we do not keep / sell / have ("jo hum rakhte hi nahi", "manam ammani vastuvu", "'nahi hai'
        # bolna pada", "out of stock the jab log order karna chahte the")
        scores["unavailable_demand"] = max(scores["unavailable_demand"] + 3, max(scores.values()) + 1)
    if re.search(r"(?:दोबारा|फिर से|फिरसे) (?:बनवा|मँगवा|मंगवा)|\b(?:dobara|phir se|fir se) (?:banwa|banva|mangwa)", o):
        scores["reorder"] += 2  # "कौन से कुर्ते दोबारा बनवाने पड़ेंगे?": make / order a product again
    if _PENDING.search(q + " " + n.original) and (_NOW.search(q) or _FOR_ME.search(q) or _FOR_ME.search(n.original)):
        scores["attention_today"] += 3 if _NOW.search(q) else 2  # "aaj ke pending decisions", "ivvala pending decisions enni"
    elif _NOW.search(q) and re.search(r"\boverdue\b", q):
        scores["attention_today"] += 2  # "kaunse kaam aaj overdue ho gaye", "today overdue tasks emaina unnaya"
    meeting = _MEETING_WORDS.search(q) or re.search(r"బైఠక్|बैठक|సమావేశ|మీటింగ్|मीटिंग", o)
    if (_WE_DECIDED.search(o) or _I_DECIDED.search(o)) and not meeting:
        # what WE (the owner's business) decided about something: "what did we decide on saree pricing", "decide chesam"
        # ("what did we decide in the last meeting" stays a question about that meeting)
        scores["past_decisions"] += 2
    elif _THEY_DECIDED.search(o) and not re.search(r"\b(?:decisions|meetings)\b", q) and not _PERIOD.search(q):

        scores["meeting_question"] += 2  # what a meeting / the team decided: "decide chesaru", "నిర్ణయించారు", "decide ayyinda"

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
_TEAM_WHO = re.compile(r"\b(?:who|whom|whose|kisko|kiske|kiska|kiski|kisne|evaru|evariki|evari|evaridi|evarivi|evarini|evarito)\b"
                       r"|\bkaun\b(?![- ]?s[aei]\b)|कौन(?![- ]?स)|किसको|किसके|किसका|किसकी|किसने|ఎవరు|ఎవరికి|ఎవరి|ఎవరిని|ఎవరితో")
_TEAM_WHEN = re.compile(r"\b(?:by when|kab tak|eppatiki|eppatilopu|eppatiloga|eppatilogaa|which date|what date)\b|कब तक|किस तारीख़ तक"
                        r"|किस तारीख तक|ఎప్పటికి|ఎప్పటిలోపు|ఎప్పటిలోగా")
_TEAM_FINAL = re.compile(r"\b(?:did|have|has) (?:we|they|the team) (?:finali[sz]\w*|fix\w*|lock\w*|settle\w*|book\w*)\b"
                         r"|\b(?:\w+ )?team (?:agree\w*|decid\w*)\b|\bcondition\w*\b|\bshart\b|शर्त|షరతు")
# a person as the subject ("who must bring the cash"), not a possessive ("दोबारा ऑर्डर किसका करना है?" = of which product)
_WHO_SUBJECT = re.compile(r"\b(?:who|kaun|kisne|evaru)\b|कौन|किसने|ఎవరు")
# what became of a named plan / trial / task ("Kanchi yarn trial em ayyindi", "Indiranagar pop-up ka kya hua")
_TEAM_STATUS = re.compile(r"\b(?:em ayyindi|emayyindi|emaindi|em aindi|ka kya hua|ki kya hua|ke kya hua|what happened (?:to|with|about)"
                          r"|what(?:'s| is) the status of|status of)\b|ఏమైంది|ఏం అయ్యింది|ఏమయ్యింది|का क्या हुआ|की क्या हुआ")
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
    if (scores["reorder"] or scores["unavailable_demand"]) and not (_WHO_SUBJECT.search(q) or _WHO_SUBJECT.search(o)):
        return  # "Palazzo ka restock kitna karna chahiye?" is about stock, not a person's task ("who must bring the cash" is)
    names = [x for x in n.names if x.lower() not in _BUSINESS_NAMES]
    if _TEAM_FINAL.search(q):
        scores["meeting_question"] += 2  # "did we finalise the Mysore mela stall or not": the outcome of a team plan
    if (_TEAM_WHO.search(q) or _TEAM_WHO.search(o) or _TEAM_WHEN.search(q) or _TEAM_WHEN.search(o)
            or _TEAM_OWNS.search(q) or _TEAM_OWNS.search(o) or _TEAM_PLAN.search(q) or _TEAM_STATUS.search(q) or _TEAM_STATUS.search(o)

            or names and not product and (_TASK.search(q) or _TEAM_OWES.search(q))) and not _OVERDUE_PILE.search(q):
        scores["meeting_question"] += 2


def _unresolved_reference(n: NL.Normalised) -> bool:
    """The question points at something ("that one", "woh wala", "అది") it never names, with no relative clause naming it."""
    if _RELATIVE.search(n.original):
        return False
    hits = [m.group(0) for t in (n.original, n.text) for m in _ANAPHOR.finditer(t)]
    if hits and all(h in ("they", "them") for h in hits) and _PEOPLE.search(n.text):
        return False  # "What did people want that we couldn't give them?": "them" are the people named
    return bool(hits)


_PEOPLE = re.compile(r"\b(?:people|customers|buyers|shoppers|staff|team|suppliers|vendors|weavers|workers|everyone|log|clients)\b")



# topic words the weak out-of-scope rule maps to the owner's personal money / an outside body (everything else: general)
_TOPIC_PERSONAL = re.compile(r"(?<![\wऀ-ॿఀ-౿])(?:tax|taxes|income tax|itr|salary|salaries|tankhwah|jeetham|loan|loans|interest rate|insurance|bima"
                             r"|pension|bank balance|bank accounts?|टैक्स|सैलरी|तनख्वाह|लोन|టాక్స్|ట్యాక్స్|పన్ను|జీతం|లోన్|ఇన్‌కమ్)(?![\wऀ-ॿఀ-౿])")


def _topic_scope(n: NL.Normalised) -> str:
    o = n.original.lower()
    if _TOPIC_PERSONAL.search(o) or _TOPIC_PERSONAL.search(n.text):
        return "personal"
    if _OTHER_ENTITY.search(o):
        return "other_entity"
    return "general"


def _no_topic(n: NL.Normalised, scores: dict) -> "Route":
    """No business cue at all: a topic Kaira keeps no records of (credit, expenses), or nothing recognisable."""
    if n.unsupported:
        return Route("unknown", None, scores, n, reason=SCOPE_REASONS["unsupported_topic"], scope="unsupported")
    return Route("unknown", None, scores, n, reason=SCOPE_REASONS["no_topic"], scope="general")


# what a question with a pronoun and no name could still be about on its own ("did he agree?" has nothing; "which tasks did he
# finish this week" names tasks and a period)
_TOPIC_NOUN = re.compile(r"\b(?:sales?|sold|revenue|income|takings|stock|re-?order|restock|orders?|customers?|discounts?|decisions?|deals?"
                         r"|meetings?|tasks?|action items?|problems?|issues?|returns?|today|week|month|yesterday|suppliers?|products?"
                         r"|items?|stuff|things?|discount\w*|takings)\b")


def _no_topic_reference(n: NL.Normalised) -> bool:
    names = [x for x in n.names if x.lower() not in _BUSINESS_NAMES and not _ANAPHOR.fullmatch(x.lower())]

    return not names and not _TOPIC_NOUN.search(n.text)


def scope_reason(r: "Route") -> str:
    """Why the question has its scope (the verdict's explanation)."""
    if r.scope == "business":
        return f"a question about this business's records ({r.intent.replace('_', ' ')})"
    if r.scope == "ambiguous":
        return r.reason or "more than one reading"
    return r.reason or SCOPE_REASONS["no_topic"]


def prescope(n: NL.Normalised) -> "Route | None":
    """The scope step on the words alone, before ANY data (even the catalogue names) is read: a non-business verdict
    (general / personal / other_business / other_entity / unsupported) as a final Route, or None (read the catalogue and
    classify). The how-to-with-a-product rule needs the catalogue and is applied by classify."""
    sc = scope_of(n, None)
    if sc is None:
        # a weather / sport / news ... topic with no business cue at all ("Kaira, will it rain tomorrow?")
        scores = _scores(n.text, None, n.indic, " ".join(n.original.lower().split()))
        _all_language_rules(n, scores)
        if max(scores.values()) == 0 and not re.search(r"\b(?:rates?|prices?|daam|dhara|bhav|stock|sell\w*|sold|left|kitn\w+ ka)\b", n.text) \
                and (_OUT_OF_SCOPE.search(n.text) or _OUT_OF_SCOPE.search(n.original)

                                          or _GENERAL_RX.search(n.original) or _GENERAL_RX.search(n.text)):
            sc = _topic_scope(n)
            return Route("unknown", None, scores, n, reason=SCOPE_REASONS[sc], scope=sc)
        return None
    return Route("unknown", None, {k: 0 for k in _CUES}, n, reason=sc[1], scope=sc[0])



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
    scores = _scores(q, product, n.indic, " ".join(n.original.lower().split()))
    _all_language_rules(n, scores)
    if business == "wovenwhale":
        _team_rules(n, scores, product)
    top = max(scores.values())
    sc = scope_of(n, product, scores)
    if sc:  # the scope step: a non-business question whatever product or business word it names
        return Route("unknown", None, scores, n, reason=sc[1], scope=sc[0])
    own_cue = top >= 1 and re.search(r"\b(?:we|our|us|hum|humara|hamara|hamari|humari|mana|manam|memu)\b|हमार|हमने|మన", q)
    if top <= 1 and not product and not own_cue and (_OUT_OF_SCOPE.search(q) or _OUT_OF_SCOPE.search(n.original)
                                                     or _GENERAL_RX.search(n.original) or _GENERAL_RX.search(q)):
        sc = _topic_scope(n)
        return Route("unknown", None, scores, n, reason=SCOPE_REASONS[sc], scope=sc)
    tied = [k for k in _PRIORITY if scores[k] == top and top > 0]
    if not product and _unresolved_reference(n) and (top <= 1 or tied[0] == "product_question" or _no_topic_reference(n)):
        # "woh wala kitne ka hai?", "daani sangathi enti?", "how much is that one?": which one? Ask, never guess a product
        return Route("clarify", None, scores, n, [k for k in tied if k != "product_question"][:3], "reference without antecedent")
    joined = _JOINED.search(q)
    if not n.indic:  # English: cue routing (ties by _PRIORITY), plus the rules above and two joined topics
        if top == 0:
            return _no_topic(n, scores)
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
            return _no_topic(n, scores)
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
# (and every scope-step verdict: general / personal / other business / other entity / unsupported, except "no business topic
# recognised", which the model may still resolve)
# Round 6: "two topics joined" added. The question names two topics ("discount aur stock batao"); the model can only pick
# one of them, which silently drops the other. With the round-6 retrained heads it answered that question as negotiators
# (test_sunday_r3_lang.test_ties_between_unrelated_intents_clarify_instead_of_guessing), so the rules' clarification
# offering both readings now always stands.
_RULES_FINAL = ("outside the business", "reference without antecedent", "no product named", "two topics joined",
                *(v for k, v in SCOPE_REASONS.items() if k != "no_topic"))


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
    # the (small) head first: without it the encoder is useless here, and loading the ONNX session costs ~1.5 s and ~400 MB
    # (round 7 measurement); same boolean either way
    return _load_model() is not None and encoder.available()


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
    pre = prescope(n)
    if pre is not None:
        return pre  # a non-business scope is final: the learned layer is not consulted
    r = rules_route(n, prods, business)
    p = model_proba(n)
    if p is None:
        return r
    meta = _load_model()["meta"]
    return combine(r, p, float(meta["rules_weight"]), float(meta["margin"]))

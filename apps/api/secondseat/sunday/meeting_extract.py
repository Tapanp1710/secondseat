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

R3c (generalisation to unseen phrasing) adds dialogue-act features rather than phrase lists where it can:
- acceptance is a reply act by ANOTHER identified speaker to a live proposal. A bare evaluative ("Sounds good.", "That works.",
  "Theek hai.", "Yes.") accepts only a concrete proposal from the turn right before (never a tentative one, "Maybe we should
  ..."); a weak acknowledgement plus content accepts only when the content restates the proposal (a shared value or topic
  word) and is neither negated, hedged nor contrastive in its first clause ("Haan idea bura nahi hai, par ..." is not); a
  trailing ratification ("..., let's do it", "..., done") or a conditional yes ("Sure, but only for prepaid orders") also
  accepts; an agreement after the proposer upheld her proposal links back to it, one after someone else's objection does not.
- an imperative with no addressee and no deadline ("Totes pe bees percent kar do") is a directive: not a task, and a decision
  only when someone else agrees with its content (never by "Sure." / "Done.", which is compliance).
- third-party decisions ("their team has decided", "unhone decide kar liya") are reported speech; a decision in a clause
  opened by a condition ("If the samples look good, we're going with ...") is not taken yet.
- withdrawals also by state ("the gift wrap is off", in-meeting only), by negated plan ("we won't be doing ... after all",
  "we don't need the ... after all", "nahi karenge") and by Hindi / Telugu demonstrative or object-first forms; a sentence
  right after a withdrawal in the same turn that restates the subject is its replacement.
- an open question is answered by adjacency: the next turn by someone else that is polar / elliptical / anaphoric, or by
  the person addressed; a reply that defers or does not know ("Good question, let me check") leaves it open.

R4 (decision acts across languages; see tests/test_sunday_r4_meetings.py):
- an announced plan of the group is a decision: a first person plural future / present with a verb of business choice ("we'll
  launch ...", "we're moving ...", "we stick with ...", "no more COD above 5,000 from today", "From January the shop opens at
  10"), Hindi "-enge" without a third person subject, Telugu "-stunnam" / "-stam" / "-tham" / "-yamu"; not needs ("we'll need"),
  waiting / deciding later, meeting talk, deliveries, plural nouns, conditions ("agar ... toh", "if ..."), reported speech;
- whoever took a decision (stated or accepted it) may revise it on their own; a revision by anyone else needs confirmation;
- a withdrawal followed by a return to how it was ("stays free like before", "pehle jaisa", "mundu laage") replaces it;
- short and anaphoric agreements ("let's do that this weekend", "aisa hi karte hain", "ade cheddam", "Haan, karwa lo"), an
  acknowledgement that commits the group ("Okay, let's order 300"), terse settling ("Fine. 16. Done."), a self-correction in
  one turn ("Ten. Actually no, make it 6."), and a hortative that answers the discussion before it and is not contested, or
  that someone acts on, are decisions; a hortative that opens a topic is still a proposal ("Let's ..." - "Okay." is not).
Conditional commitments ("If the batch fails, we'll stay with Tiruppur") remain non-decisions, as the R3c tests require.
R5: they are conditional decisions (conditional.py, owner-approved policy): detected in English / Hindi / Telugu, kept with
the verbatim condition under `conditional_decisions`, never accepted on their own; a later line that confirms the condition and
the commitment makes them accepted (the tasks that depend on them are blocked until then).

Output kinds are kept apart: proposals, open_questions, action_items
(commitments and requests), decisions, reversed_decisions (withdrawn).
"""
from __future__ import annotations

import calendar
import datetime as _dt
import re
from collections import Counter
from functools import lru_cache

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
# "next Monday", Hindi "agle Monday", Telugu "vachhe Monday": that weekday of the next calendar week
_WEEKDAY = re.compile(rf"\b((?:next|agle|agla|agli|vachhe|vache|vacche)\s+)?({_WD_RE})\b", re.I)
# "kal tak", "kal subah tak" (by tomorrow morning), "kal shaam tak"
_TOMORROW = re.compile(r"\b(?<!after )(?:tomorrow|kal (?:(?:subah|shaam|sham|raat|dopahar) )?tak|repu)\b", re.I)
_DAY_AFTER = re.compile(r"\b(?:day after tomorrow|parso|parson|ellundi)\b", re.I)
_IN_DAYS = re.compile(r"\b(?:in|within)\s+(?:the\s+next\s+)?(\d{1,2}|a|one|two|three|four|five|six|seven|ten)\s+(days?|weeks?)\b",
                      re.I)
_NUMS = {"a": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "ten": 10}
# "do din mein" / "teen din ke andar" (Hindi), "rendu rojullo" / "oka vaaram lopala" (Telugu): within N days / weeks
_NUMS_XL = {"ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4, "paanch": 5, "saat": 7, "das": 10, "oka": 1, "okka": 1,
            "rendu": 2, "moodu": 3, "mudu": 3, "naalugu": 4, "nalugu": 4, "aidu": 5, "padi": 10}
_IN_DAYS_XL = re.compile(r"\b(\d{1,2}|" + "|".join(_NUMS_XL) + r")\s+(?:(din|hafte|hafton)\s+(?:mein|me|ke andar|ke bheetar)|"
                         r"(rojul|rojula|vaaram|vaaraala)\s*(?:lo|lopala|lopu))\b", re.I)
_ORDINAL = re.compile(r"\b(?:(?:by|before|on|due|until)\s+the\s+(\d{1,2})(?:st|nd|rd|th)\b(?!\s+(?:of\s+)?(?:" + _MON + r")\b)|"
                      r"(\d{1,2})(?:st|nd|rd|th)\s+(?:lopala|tak|varaku|ke andar)\b)", re.I)
# "right after this (meeting)", "after the call", "by end of day" are today
_TODAY = re.compile(r"\b(today|tonight|aaj|ivala|ivvala|ee roju|(?:right )?after (?:this|the) (?:meeting|call)|right after this|end of (?:the )?day|eod)\b",
                    re.I)
# "by the fifteenth of December", "by the eighteenth": spelled ordinals after "the" are rewritten to digits before parsing
_ORD_UNITS = {w: i for i, w in enumerate("first second third fourth fifth sixth seventh eighth ninth".split(), 1)}
_ORD_WORDS = {**_ORD_UNITS, **{w: i for i, w in enumerate(
    "tenth eleventh twelfth thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth twentieth".split(), 10)},
    "thirtieth": 30}
_ORD_WORDS.update({f"twenty{sep}{w}": 20 + i for w, i in _ORD_UNITS.items() for sep in ("-", " ")})
_ORD_WORDS.update({f"thirty{sep}first": 31 for sep in ("-", " ")})
_ORD_RE = re.compile(r"\bthe\s+(" + "|".join(sorted(map(re.escape, _ORD_WORDS), key=len, reverse=True)) + r")\b", re.I)


def _ordinals_to_digits(s: str) -> str:
    return _ORD_RE.sub(lambda m: f"the {_ORD_WORDS[m.group(1).lower()]}th", s)
# R6 (owner policy): vague or relative deadlines ("next week", "agle hafte", "soon", "end of month", "vachhe vaaram", "this
# week", "jaldi", "before Diwali") pin no day. They give no `due` date (never a made-up one, so never overdue); the expression is
# kept verbatim as `due_text`. Only expressions that pin a day ("Friday", "kal", "the 28th", "in two days") give `due`.
_VAGUE_DUE = re.compile(
    r"\b(?:(?:sometime|some time|latest by|by|before|within|till|until|in)\s+)?(?:(?:the\s+)?(?:end of (?:the\s+)?(?:week|month)|"
    r"(?:week|month)[- ]end)|eow|eom|month[- ]end|(?:next|this|the coming|coming) (?:week|month)|"
    r"(?:agle|agla|agli|agale|is|isi|iss) (?:hafte|hafta|mahine|mahina)|mahine ke (?:aakhir|ant|end)|hafte ke (?:aakhir|end)|"
    r"(?:vachhe|vache|vacche|vachche|vachey|ee|i) (?:vaaram|varam|nela)\w*(?: chivar\w*)?|nela chivara|the week after next|"
    r"(?:this|next|is|agle|ee|i|vachhe) weekend|weekend (?:pe|par|tak|lo)|"
    r"(?<!as )soon(?! as)|as soon as possible|asap|shortly|jaldi(?: se| hi)?|tvaraga|twaraga|tondaraga|"
    r"(?:before |after )?(?:diwali|deepavali|holi|eid|pongal|sankranti|sankranthi|dussehra|dasara|navratri|ugadi|rakhi|onam)"
    r"(?: (?:ke baad|se pehle|tak|lopu|lopala|varaku|tarvata))?)"
    r"(?:\s+(?:tak|lo|lopala|lopu|varaku|mein|ke andar|itself))?\b", re.I)
# R6 (QA): the same vague deadlines in Devanagari and Telugu script ("अगले हफ़्ते तक", "जल्दी", "వచ్చే వారం", "ఈ నెల చివర
# లోపల", "త్వరగా"): kept verbatim as due_text, never dated. Explicit letter boundaries (\b is unreliable next to vowel signs).
_XS = r"[\wऀ-ॿఀ-౿]"
_VAGUE_DUE_XS = re.compile(
    rf"(?<!{_XS})(?:"
    r"(?:अगले|अगला|अगली|इस|इसी) (?:हफ़्ते|हफ्ते|हफ़्ता|हफ्ता|सप्ताह|महीने|महीना|वीकेंड)(?: के (?:अंत|आख़िर|आखिर|एंड))?"
    r"|(?:महीने|हफ़्ते|हफ्ते) के (?:अंत|आख़िर|आखिर|एंड)|जल्दी(?: से| ही)?|वीकेंड"
    r"|(?:दिवाली|दीवाली|होली|ईद|दशहरा|नवरात्रि|राखी)(?: से पहले| के बाद)?"
    r"|(?:వచ్చే|ఈ) (?:వారం|నెల)\S*(?: (?:చివర|చివరి|ఆఖరు)\S*)?|నెల (?:చివర|చివరి|ఆఖరు)\S*|త్వరగా|తొందరగా|వీకెండ్\S*"
    r"|(?:దీపావళి|సంక్రాంతి|ఉగాది|దసరా)\S*(?: (?:తర్వాత|తరువాత))?"
    r")(?: (?:तक|में|లోపల|లోపు|వరకు|లో))?(?!{_XS})")
_PREP = re.compile(r"\b(by|before|on|until|due|for)\s+(?:the\s+)?$", re.I)
_POSTP = re.compile(r"^\s*(?:tak|lopala|lopu|varaku)\b", re.I)  # Hindi/Telugu postpositions: "Friday tak" = by Friday

# reported speech: what someone else said, not what this meeting decides or commits to
_REPORTED = (r"\b(?:said|says|told (?:me|us|him|her|them)|tells|mentioned|claims?|claimed|according to|ne kaha|ne bola|ne boli|"
             r"unhone kaha|usne kaha|keh rah[aei]|bol rah[aei]|bata rah[aei]|bataya|kaha ki|bola ki|keh(?:a|ti|te) th[aei]|"
             r"cheppadu|cheppindi|cheppaaru|annadu|annaru|antunnadu|antunnaru)\b")
# a decision someone else took ("they've decided to keep the store open", "unhone decide kar liya hai") is not this meeting's
_THIRD_PARTY_DECIDE = re.compile(r"\b(?:they(?:'ve|'d)?|he|she|he's|she's|unhone|usne|woh log|vaallu|vallu|atanu|aame)\b\s+"
                                 r"(?:\w+\s+){0,3}?(?:have\s+|has\s+|had\s+|already\s+)?(?:decided|agreed|finali[sz]ed|"
                                 r"decide (?:kar|kiya|chesaru|chesadu)|faisl[ae]|tay kar)|"
                                 # "Their team has already decided ...": "has decided" is never the meeting's own "we"
                                 r"\b(?:has|hasn't|had)\s+(?:already\s+|now\s+|just\s+)?(?:decided|agreed|finali[sz]ed|approved)\b|"
                                 r"\btheir\s+\w+\s+(?:have|has|had)\s+(?:already\s+)?(?:decided|agreed|finali[sz]ed)\b", re.I)
_DECIDE = re.compile(
    r"\b(we(?:'ve| have)? decided|decided to|let's go with|we(?:'re| are) going with|"
    r"final call|the decision is|consider it done|final answer|that's the plan|approved|we(?:'re| are) going ahead with|we(?:'re| are) switching to(?! the next\b)|"
    r"(?:that's|that is|it's|it is|the plan is|so that's)\s+(?:all\s+)?(?:settled|final)|settled then|done deal|"
    # "The launch is final for 18 December", "the rate is locked in"; "Is the vendor list final?" is a question and "not
    # final" is negated (_NEG_DECIDE); "The invoice is settled" (paid) is not a decision
    r"(?:is|are)\s+(?:now\s+)?(?:final|locked(?: in)?)|we(?:'ve| have)? (?:fixed|locked in|finali[sz]ed)|"
    # an instruction that settles a choice: "Yes, go with Shiprocket.", "Go ahead with the bundle."
    r"^\W*(?:(?:yes|yeah|ok|okay|fine|right|alright|then)\W+)*go (?:ahead )?with|"
    # "let's lock that in", "that's my call"
    r"let's lock (?:it|that|this|them) in|(?:that's|that is) (?:my|the) (?:call|decision)|"
    # "Okay, decision: we're closing the Kochi store", "we'll go with Delhivery then"
    r"^\W*(?:(?:okay|ok|so|right|alright)\W+)?decision(?=\s*[:\-])|we(?:'ll| will) go (?:ahead )?with)\b|"
    r"(?<!dis)(?<!not )\bagreed\b", re.I)
_DECIDE_XL = re.compile(r"\b(?:decide (?:kiya|kar liya|ho gaya)|faisl[ae]|tay (?:kiya|hua|ho gaya|raha|rahi)|decide chesa(?:m|mu)|"
                        # "yeh bhi tay kar lete hain" (let's settle this too), Telugu "oppukunnam" (we agreed)
                        r"tay kar (?:lete|dete) hain|tay karte hain|oppukunnam(?:u)?|"
                        # "yeh rule hai", "isko finalise karo", "lock karte hain", "lock cheyyandi", "decide chesesam", "adi nirnayam"
                        r"(?:yeh|ye|idi|ade) rule(?: hai)?|rule hai|finali[sz]e kar(?:o|te hain|enge|do|iye|ke)|"
                        r"lock kar(?:o|te hain|enge|do|iye|ke|dete hain)|lock chey(?:yandi|andi|yi)|lock cheddam|"
                        r"fix chese(?:stunnam|sam|samu)|decide chese(?:sam|samu)|nirnayam|nirnayinch(?:aam|amu)|"
                        # "hum sab sehmat hain" (we all agree), "1,699 hi final karo" (make it final), "yeh manzoor hai"
                        r"(?:sehmat|sahmat) h(?:ai|ain)|manzoor h(?:ai|ain)|final kar(?:o|te hain|enge|iye|ke|\s+(?:diya|liya))\b|"
                        r"final chey(?:andi|yi|yali)|final chesam(?:u)?|ade final|"
                        r"nirnayam (?:teesukunnam|tisukunnam)|(?:yeh|ye|yahi|idi|ide) final(?: hai| ho gaya)?|final ho gaya|"
                        # "300 metre pe agree karte hain" (we agree on), "20 percent pe pakka" (settled), "pakka hua"
                        r"agree (?:karte hain|kar liya|kiya|ho gaya)|(?:pe|par|yahi|yeh|ye) pakk[ai]|pakk[ai] (?:hai|hua|ho gaya)|"
                        # "500 pieces ki fix chesam" (Telugu), "rate fix ho gaya" (Hindi): fixed / settled
                        r"fix (?:chesam|chesamu|chestunnam|ayindi|kar diya|kar liya|kiya|ho gaya)|"
                        # Telugu "final ga" (finally / officially) settles only with a first person plural or a dated future:
                        # "sare, final ga 100 sarees order chestunnam", "final ga, campaign December 5 nunchi start avutundi";
                        # a bare sequence marker ("final ga, nenu oka vishayam cheppali") is not a decision
                        r"final ga\b.*\b\w+(?:stunnam|tunnam|ddam|chesam|chesamu)|final ga\b.*\d.*\b(?:avutundi|untundi))\b",
                        re.I)  # romanised Hindi / Telugu
# "Okay, 25 percent it is." / "Fridays it is": a value settled in so many words; "That's how it is" is not
# "Yeah okay, three fifty it is, let's lock that in." (the settling clause may be followed by more)
_IT_IS = re.compile(r"^\W*(?:(?:okay|ok|so|alright|right|fine|done|chalo|haan|then|yeah|yes|yep)\W+)*(?!(?:that|this|what|how|where|"
                    r"which|who|as|if|whatever|it|there)\b)(?:[\w₹%.,'-]+\s+){1,4}it is\s*(?:[.!;]|,(?!\s*(?:but|though|if))|$)",
                    re.I)
# "Let's make that 30 days instead, final.": a statement closed by a settling word
# (R6.1: Telugu / Hindi "..., adi final" / "..., yahi final" = "that is final")
_TRAIL_FINAL = re.compile(r",\s*(?:final|that's final|it's final|done deal|(?:adi|idi|ade|yahi|yehi|ye|yeh) final(?: hai)?)\s*[.!]?\s*$",
                          re.I)
_STRONG_DECIDE = re.compile(r"\b(let's go with|we(?:'re| are) going with|final call|the decision is)\b", re.I)
_NEG_DECIDE = re.compile(r"\b(not|n't|never|yet to|haven't|hasn't|nothing is|nothing's)\s+(?:yet\s+)?(?:been\s+)?"
                         r"(?:agreed|approved|decided|settled|final)\b|"
                         # a condition is not a decision: "once the plan is settled, ...", "if it's final, ..."
                         r"\b(?:once|when|if|until|unless|before|after)\s+(?:\w+\s+){0,3}?(?:is|'s|are|gets?)\s+(?:settled|final)\b|"
                         r"\b(?:decide|faisl[ae]|final|tay|agree|pakka)\s+(?:\w+\s+){0,2}(?:nahi|nahin|ledu|kaadu|kadu)\b|"
                         # reported speech is not this meeting deciding: "The vendor said it's final", "Rohit told me the plan
                         # is settled", "unhone kaha final hai"
                         + _REPORTED + r".*\b(?:agreed|approved|decided|settled|final|faisl[ae]|tay)\b", re.I)
# a requirement ("must be approved"), a hedge or proposal, or a reference to an earlier meeting is not a decision taken now
_MODAL_DECIDE = re.compile(r"\b(?:to|must|should|will|would|could|can|may|might|need|needs)\s+(?:not\s+)?(?:be|get)\s+"
                           r"(?:approved|agreed|decided)\b", re.I)
_HEDGE = re.compile(r"\b(maybe|perhaps|might|possibly|probably|not sure|unsure|what if|how about|i suggest|i propose|we could|"
                    r"shayad|bahusa)\b", re.I)
_PAST_REF = re.compile(r"\b(last (?:week|month|meeting|time|quarter|year|season)|previous meeting|previously|earlier|yesterday|"
                       r"years? ago|months? ago|a while back|pichhle (?:saal|hafte|mahine|meeting)|"
                       r"as (?:we )?(?:agreed|decided) (?:before|earlier))\b", re.I)
# a later statement withdrawing a decision: anaphoric ("scrap that") withdraws the latest decision; a negated choice
# ("let's not go with red", "decided not to open in Kochi") withdraws the latest earlier decision sharing a topic word
_REVERSE_ANA = re.compile(r"\b(scrap that|scratch that|cancel that|forget that|on second thought|change of plan|ignore that|"
                          r"woh? chhodo|woh? rehne do|adi vaddu|we(?:'re| are) reversing|reverse (?:that|the decision))\b", re.I)
_REVERSE_NEG = re.compile(r"\b(let's not(?! (?:get|go) into| discuss| talk about| worry| decide| get ahead)|let us not|decided not to|we(?:'re| are) not going with|not going ahead with|"
                          r"no longer going (?:with|to))\b", re.I)
_COMMIT = re.compile(r"\b(i'll|i will|we'll|we will|i'm going to|i am going to|let me)\b", re.I)
_COMMIT_XL = re.compile(r"\bmain\b.*\b(?:kar dunga|kar dungi|karunga|karungi|karoonga|karoongi|dunga|dungi|lunga|lungi|bhejunga|"
                        r"bhejungi)\b|\bnenu\b.*\b\w+(?:stanu|sthanu|tanu|thanu|sta|stha|ta|tha)\b|"
                        # first person singular by verb form alone: Hindi "-unga/-ungi" futures ("kal tak bhej dunga") and the
                        # compound "bhej deta/deti hoon", "check kar leti hoon" (not "karti hoon" or "sochta hoon")
                        r"\b(?:dunga|dungi|lunga|lungi|karunga|karungi|bhejunga|bhejungi|bataunga|bataungi)\b|"
                        r"\b[a-z]+\s+(?:de|le)(?:ta|ti)\s+h(?:oo|u)n\b|"
                        # any Hindi first person singular future: "quote le aaungi", "dekh ke bataunga" ("sochunga" is excluded)
                        r"\b\w{2,}(?:unga|ungi|oonga|oongi)\b", re.I)  # Hindi / Telugu first person future
# "Main is hafte rates nikaal ke rakhta hoon, Friday tak": a first person present used as a plan; a commitment only with a
# stated deadline ("main sochta hoon" is not)
_COMMIT_PRES_HI = re.compile(r"\bmain\b.*\b(?!(?:soch|lag|samajh|maan|jaan|chah)(?:ta|ti)\b)\w+(?:ta|ti)\s+h(?:oo|u)n\b", re.I)
# a commitment with the subject left out after an acknowledgement: "On it, will share the deck by EOD."
_COMMIT_ELLIPTIC = re.compile(r"(?:^|[,;]\s*)(?:(?:ok|okay|sure|yes|yeah|on it|done|haan|noted)\W+)*will\s+(?:also\s+)?"
                              r"(?:send|share|check|update|call|email|book|order|prepare|draft|fix|upload|finish|review|confirm|"
                              r"schedule|ping|post|write|create|pay|arrange|ship|chase|follow up|sort|handle|get)\b", re.I)
_COMMIT_TE = re.compile(r"(?<![A-Za-z])[a-z]+(?:stanu|sthanu)\b|\b(?:chepta|cheptha|chesta|chestha|pampista|matladata|chusta|"
                        r"isthaa|ista|adugutha|adigi chepta|confirm chesta|update chesta)\b")  # Telugu 1st person future without "nenu": "pampistanu"
_NOT_COMMIT_XL = re.compile(r"\b(?:nahi|nahin|mat)\s+(?:\w+\s+)?(?:dunga|dungi|karunga|karungi|lunga|lungi)\b|"
                            # R6: a commitment quoted to refuse it ("Dekh leta hoon nahi, baat karo": not "I'll look", talk)
                            r"\b\w+\s+(?:leta|leti|deta|deti|karta|karti|dunga|dungi|lunga|lungi)\s+(?:h(?:oo|u)n\s+)?(?:nahi|nahin)\b|"
                            r"\b(?:soch|dekh)(?:unga|ungi)\b|"  # "nahi dunga" (refusal), "sochunga" (I'll think)
                            + _REPORTED, re.I)  # "Rahul ne kaha woh dunga": someone else's promise, not the speaker's
_WE = re.compile(r"\b(we'll|we will)\b", re.I)
_NOT_COMMIT = re.compile(r"\b(i'll|we'll|i will|we will|let me)\s+(be honest|see|say|admit|think|be|know|need)\b|"
                         # a group deferral is not a task: "Not now, we'll look at shipping fees in January"
                         r"\b(?:we'll|we will)\s+(?:discuss|revisit|talk about|decide|come back to)\b|"
                         r"^\W*(?:not now|not yet|abhi nahi|later)\b.*\b(?:we'll|we will)\b|"
                         r"\b(i'm|i am|we're|we are) going to be\b|"
                         # R6: answering later is a deferral, not a task ("I'll tell you after I see the cost sheet")
                         r"\b(?:i'll|i will)\s+(?:tell|let)\s+(?:you|u)(?:\s+know)?\s+(?:after|once|when)\s+(?:i|we)\b|"
                         r"^\W*(?:(?:ok|okay|haan|sare|avunu)\W+)*(?:nenu|main|i'll|i will)\s+(?:kuda\s+|bhi\s+|also\s+)?"
                         r"(?:vasta|vastanu|vastha|vasthanu|aaunga|aaungi|aa jaunga|aa jaungi|come|join|be there)\s*(?:too|also)?\s*[.!]?\s*$|"
                         r"\b\w+(?:aka|aaka|ayyaka)\s+(?:\w+\s+)?(?:chepta|cheptha|cheptanu|chepthanu)\b", re.I)
_REQUEST = re.compile(r"\b(can|could|would|will) (?:you|someone|somebody|anyone|one of you)\b|\bplease\b|\baction item\b|"
                      r"\bfollow[- ]?up\b|\bto[- ]do\b", re.I)
# a question that is really a request ("Could someone ping the vendor today?" has no owner)
_YOU_REQ = re.compile(r"\b(can|could|would|will) (?:you|someone|somebody|anyone|one of you)\b|\bplease\b", re.I)
# requests: questions ("kya aap ... kar sakte hain?", Telugu "-galava") and polite forms ("dijiye") are requests to someone
_REQ_XL_ASK = re.compile(r"\bkya (?:aap|tum)\b.*\b(?:sakte|sakti|sakoge|sakogi|karenge|karengi|karoge|karogi)\b|"
                         r"(?<!nahi )(?<!nahin )(?<!mat )\b(?:dena|dijiye|dijiyega)\b(?!\s+(?:hai|hain|tha|thi|hoga|hogi|padega|padegi|"
                         r"padta|chahiye))|\b\w+(?:galava|galara|galaru)\b", re.I)
# bare imperatives (Telugu "cheyandi", Hindi "bhej do", "final kar do", "bhejo"): like English ones, a task only when addressed
# by name or given a deadline; "Totes pe bees percent kar do" is a directive about what the business does, not a task
_IMP_XL = re.compile(r"\b(?:cheyandi|cheyyandi|cheyyi|pampandi|ivvandi|pettandi|chudandi|cheppandi)\b|"
                     # Hindi "-na" imperatives: "stock check kar lena", "bhej dena" is a request ("dena" in _REQ_XL_ASK)
                     r"\b(?:kar|bhej|dekh|bata|rakh|likh|bana|nikal|daal|bula)\s+lena\b|"
                     r"\b(?:bhej|kar|bana|bata|dikha|nikal|hata|daal|bhijwa|mangwa|rakh|likh|bula|bhar)\s+(?:do|dijiye)\b|"
                     r"\b(?:bhejo|batao|hatao|nikalo|banao|mangwao|likho|bulao|bhejiye|bhijwao|bolo|bol do|keh do)\b|"
                     r"\b(?:clear|confirm|check|book|send|update|finalise|finalize|print|pack|order|call|follow up)\s+karo\b|"
                     # Hindi compound imperatives with "lo" / "de do": "quote le lo", "rate pata kar lo", "order de do"
                     r"\b(?:le|kar|dekh|nikal|mangwa|bana|likh|rakh|bhar|lagwa|karwa|bhijwa|chhapwa)\s+lo\b|\bde\s+do\b|"
                     # Telugu singular imperatives: "report pampu", "naaku cheppu", "lekka chudu", "reconcile chey", "teeseyi"
                     r"\b(?:pampu|pampinchu|cheppu|chudu|choodu|chey|cheyi|chesey|cheseyi|teeseyi|teesey|teeyi|pettu|ivvu|"
                     r"raayi|adugu|matladu|teesuko|tisuko|kanukko|konu|pilu|tayaru chey)\b", re.I)
_REQ_XL = re.compile(_REQ_XL_ASK.pattern + "|" + _IMP_XL.pattern, re.I)
# "ho jayega" (it will get done) states no owner; with a stated deadline it is a task without an owner
_OBLIGE = re.compile(r"\b(needs? to|has to|have to|must|is due|are due|deadline|ho jaa?yega|ho jaa?yegi|"
                     # Telugu obligatives: "photos upload cheyali, December 9 lopala" (must be done)
                     r"needs? (?:the|a|an|our|this|that|these|those|all))\b", re.I)  # "Payroll needs the rota by the 15th"  # "X needs to be filed by Friday"
# "Zed will order the samples by Friday": a named person's commitment is a task even when the person is not a participant
# (it then has no owner: the name is not verified as someone in the meeting)
# Telugu obligatives ("photos upload cheyali", must be done): a task only with a stated deadline
_OBLIGE_TE = re.compile(r"\b(?:cheyy?|pamp|ivv|pett|march|teey|chud|chood|raay|kon|adag)a?ali\b", re.I)
# R6: "I'll need the shirt samples by Monday, otherwise no shoot": what the speaker needs from others is not an obligation
# (nobody is assigned; it states a dependency)
_NEED_SELF = re.compile(r"\b(?:i|i'll|i will|i'd|we'll|we will|mujhe|naaku)\s+(?:also\s+)?(?:need|needs|chahiye|kavali)\b", re.I)
# "Someone needs to brief the photographer", "Kisi ko supplier se baat karni hai": a task with no owner, even without a deadline
_SOMEONE = re.compile(r"\bkoi\b(?:\s+\w+){1,8}\s+(?:de|kar de|daal de|bhej de|likh de|kare|karein|le)\s*[.!]?$|"
                      r"\b(?:someone|somebody|one of us|kisi ko|kisi ne|evaro okaru|evaraina)\b.*\b(?:needs? to|has to|have to|must|"
                      r"should|karn[aie] (?:hai|hoga|padega|padegi)|cheyali|chudali|matladali)\b", re.I)
# "I can send the lab the samples tomorrow": an offer with a stated deadline is a commitment
_CAN_COMMIT = re.compile(r"\bi can\s+(?:also\s+)?(?!(?:see|say|tell|imagine|think|understand|hear|guess)\b)[a-z]{3,}\b", re.I)
_NAMED_WILL = re.compile(r"\b(?!(?:The|It|They|This|That|There|We|He|She|You|What|Who|Which)\b)[A-Z][a-z]+ will [a-z]{3,}")
# discourse markers before a vocative: "But Rohit, get the NOC ...", "Yeah, Priya, post it next Monday."
_LEAD = (r"^\s*(?:(?i:but|and|also|so|okay|ok|yeah|yes|right|then|haan|achha|accha|alright|great|cool|fine|sure|avunu|sare|"
         r"sari|ji|theek hai|chalo|aur|toh|mari|inka)\b[\s,]*)*")
_HON = r"(?:\s+(?:garu|ji|sir|bhai|anna|akka|madam))?"
_VOCATIVE = re.compile(_LEAD + r"([A-Z][a-z]+)" + _HON + r"\s*,\s*(?:(?:can|could|would|will)\s+you\b|please\b)")
_VOC_NAME = re.compile(_LEAD + r"([A-Z][a-z]+)" + _HON + r"\s*,")
_ACTION_ITEM = re.compile(r"\baction item\b\s*[:\-]?\s*([A-Z][a-z]+)\s+(?:to|will|should)\b", re.I)
_NOT_NAMES = {"We", "I", "It", "They", "That", "This", "He", "She", "You", "There", "Yes", "No", "Okay", "Sure",
              "Great", "Thanks", "Also", "So", "And", "But", "Please", "Maybe", "Well", "Right", "Next", "Then", "Now", "First",
              "Finally", "Today", "Guys", "Team", "Folks", "Everyone", "Look", "Listen", "Ok", "Fine", "Cool", "Hmm", "Ha",
              "Haan", "Achha", "Accha", "Theek", "Chalo", "Toh", "Sare", "Ji", "Actually", "Again", "Just", "Agreed", "Done",
              "Avunu", "Ledu", "Kaadu", "Kadu", "Sari", "Alage", "Ayite", "Aithe", "Mari", "Inka", "Aur", "Nahi", "Dekho",
              "Ugh", "Oh", "Hey", "Arre", "Arey", "Yaar", "Wow", "Sorry", "Anyway", "Ayyo", "Abba", "Achcha", "Acha", "Oops",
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
              "chase|follow|inform|notify|organi[sz]e|place|buy|hire|verify|label|pack|deliver|refund|sign|draw|design|make|"
              "handle|own|sort|manage|lead|brief|talk|speak|negotiate|test|run|look|reply|respond|transfer|print|"
              "plan|fill|clear|return|invite|keep|give|photograph|shoot|edit|track|reconcile")
_WE_STATEMENT = re.compile(r"\b(?:we|we'll|we're|we've|let's|our|us|hum|humne|apan|manam|memu|mana)\b", re.I)
# "Kabir, take a look at this" is a remark, not a task, unless a deadline is stated
_GLANCE = re.compile(r"\b(?:take|have)\s+a\s+(?:quick\s+)?look\b|\bcheck\s+(?:this|it|that)\s+out\b", re.I)
_IMP_NAMED = re.compile(_LEAD + r"([A-Z][a-z]+)" + _HON + r"\s*,\s*(?:(?:by|before|within|in)\s+(?:[\w-]+\s+){1,3}?)?"
                        r"(?:(?:just|also|then|now|please)\s+)?(?:you\s+)?(?:(?:" + _IMP_VERBS +
                        r")\b|(?!(?:what|how|when|where|why|who|which|is|are|was|were|do|does|did|can|could|will|would|should|"
                        r"thanks|thank|sorry|great|good|nice|yes|no|i|we|you|it|that|this|there|the|a|an|and|but|so|if|"
                        r"not|just|also|any|all|my|your|our|their|his|her)\b)[a-z]{3,}\s+(?:the|a|an|our|your|this|that|these|"
                        r"those|all|both|me|us|him|her|them|it|\d)\b)")
_IMP_TRAIL = re.compile(r"^.*,\s*([A-Z][a-z]+)\s*[.!]?\s*$")
# a sentence-initial verb followed by an object ("Send me ...", "Call the printer ..."), not "Book sales were up ..."
_IMP_BARE = re.compile(r"^\s*(?:" + _IMP_VERBS + r")\s+(?:(?:out|up|off|over|back|down)\s+)?(?:me|us|him|her|them|it|the|a|an|"
                       r"this|that|these|those|our|your|my|all|both|every|each|two|three|four|five|ten|\d+)\b", re.I)
_DEADLINE_WORD = re.compile(r"\b(?:by|before|until|till)\s+(?:the\s+)?(?:end of\s+|next\s+)?\S|\b(?:tomorrow|today|tonight|eow|"
                            r"kal tak|repu|aaj|ivala|within)\b|\b(?:tak|lopala|lopu|rojullo)\b|\bdin (?:mein|me)\b", re.I)
# Telugu first person plural hortative ("let's ..."): cheddam, iddam, pettudam, teppiddam, veldam; not "madam" and not the
# deferring "chuddam" (let's see), "matladudam" (let's talk), "alochiddam" (let's think)
_HORTATIVE_TE = (r"\b(?!(?:madam|adam|chuddam|chuddham|choodam|matladudam|matladudham|alochiddam|aalochiddam|matladukundam|"
                 r"matladukundham)\b)\w{2,}dh?am\b(?!\s+(?:easy|costly|kashtam|baagundi|bagundi|manchidi|better|risk|risky|"
                 r"avasaram|kaadu|ledu|mukhyam|important|hard|difficult))")
# Hindi first person plural subjunctive (a "shall we ...?" when asked): karein, rakhein, mangwa lein, de dein
_SUBJ_Q_HI = (r"\b(?!(?:mein|main|hamein|tumhein|unhein|inhein|jinhein|kinhein|nahin|wahin|yahin|kahin|kabhi)\b)"
              r"\w{2,}(?:ein|eyn)\s*\?|\b(?:lein|dein)\s*\?")
# proposals: a suggestion that only becomes a decision when another participant ratifies it
_PROPOSE = re.compile(r"\b(?:maybe|perhaps|possibly|what if|how about|what about|i suggest|i propose|we could|we should|"
                      # "I'd say we bring the stole down to 999", "my suggestion would be ...", "mera suggestion hai ki hum ...",
                      # "kyun na hum ... de dein?" (why don't we)
                      r"(?:i'd|i would|then i'd) (?:say|suggest|propose|recommend|go with)|my (?:suggestion|proposal|recommendation)|"
                      r"(?:mera|meri|naa) (?:suggestion|sujhav|salah|rai)|kyun na|kyon na|"
                      r"should we|shall we|why don't we|why not|shayad|bahusa|cheddam)\b|\blet's (?!think|discuss|revisit|talk|see|wait|"
                      r"look|decide|check|start|get started|begin|move on|wrap up|not|keep|go with)\w+|"
                      r"\b(?:hum|manam)\b.*\b(?:sakte hain|cheyochu)\b|\b\w{2,}dama\b|" + _HORTATIVE_TE + r"|"
                      # "Can we stretch it to ten days?" (a yes/no question opening the turn), not "How soon can we restock?"
                      r"^\W*(?:(?!(?:what|how|when|where|which|who|why)\b)\w+\W+)?(?:can|could) we\b|"
                      # suggestions by form: "I was thinking we ...", "humne socha tha ...", "150 theek rahega", "same-day
                      # delivery isthe bagundi" (it would be good if we give), Hindi first person plural subjunctive questions
                      # ("photoshoot Jaipur mein karein?", "300 aur mangwa lein?")
                      r"\b(?:i was|we were) thinking\b|\b(?:humne|maine|hum) soch(?:a|e|te)? (?:tha|the|thi|hai|hain)\b|"
                      r"\b(?:theek|thik|sahi|accha|achha|better) rahega\b|\b\w*(?:isthe|iste|ste)\s+(?:bagundi|baguntundi|manchidi)\b|"
                      # "Toh ek extra rack bhi lagwa lete hain?" (shall we then ...?)
                      r"\b\w+\s+(?:le|de)te hain\b[^?.]*\?|^\W*(?:toh|to)\b.*\b\w+te hain\s*\?|\bek kaam karte hain\b|"
                      # Telugu permissive questions: "kanisam lights pettocha?", "blacklist kuda cheyyocha?" (can we ...?)
                      r"\b\w{3,}(?:ocha|occha)\b[^?]*\?|"
                      r"(?:^|[.,]\s*)(?:make it|go with|bump it to|take it to)\s+[^?]{1,30}\?|"
                      r"^\W*(?:toh|to|then|so|or|ya|ayite|aithe|leda)\b[^?]*\d[^?]*\?|"
                      + _SUBJ_Q_HI, re.I)
_PROPOSE_SUBJ = re.compile(r"\b(?:we|we're|we'll|us|our|let's|hum|manam|mana|i suggest|i propose|how about|what about|what if|"
                           r"i'd say|i'd suggest|i'd propose|i'd recommend|my suggestion|kyun na|kyon na|i was thinking|"
                           r"(?:mera|meri|naa|na) (?:suggestion|sujhav|salah|rai)|"
                           r"humne|theek rahega|thik rahega|sahi rahega|accha rahega|achha rahega|better rahega|bagundi|"
                           r"baguntundi|manchidi|lete hain|dete hain|toh|make it|go with)\b|"
                           r"^\W*(?:to|then|so|or|ya|ayite|aithe|leda)\b[^?]*\d[^?]*\?|\bek kaam\b|\b\w{3,}(?:ocha|occha)\b|"
                           r"\b\w{2,}dama\b|" + _HORTATIVE_TE + "|" + _SUBJ_Q_HI, re.I)  # the suggestion is about what the group does
_DEFER = re.compile(r"\b(?:think about it|let's (?:think|discuss|revisit|wait)|decide (?:later|next)|dekhte hain|dekh lete hain|"
                    r"sochte hain|decide karenge|baad mein|chuddam|(?:tarvata|taruvatha) (?:chuddam|matladudam|alochiddam|decide)|alochiddam|aalochiddam|matladukundam|"
                    r"matladudam|(?:baat|discuss|charcha) karenge|let's think about|leave (?:that|it|this) for|"
                    r"let's not (?:get|go) into|sleep on it|leave (?:that|it|this) as it is|run the numbers|"
                    r"take (?:\w+\s+){0,2}up\b|before we decide|(?:until|till|once|after) we (?:see|know|hear|get)|"
                    r"wait and see|hold off|"
                    # R6.1: "talk about it again": Telugu "malli matladadam", Hindi "phir se / dobara baat karenge"
                    r"malli (?:matladadam|matladudam|matladukundam|chuddam|alochiddam)|matladadam|"
                    r"(?:phir se|fir se|dobara) (?:baat|discuss|charcha) karenge|(?:talk about|discuss|look at) (?:it|this|that) again|"
                    r"let's park|park (?:that|it|this) (?:for now|till|until)|alag (?:se )?baith(?:te|enge|ke)|"
                    r"decide (?:cheddam|chesdam|chedam|chestam))\b",
                    re.I)
_WEAK_PROPOSAL = re.compile(r"\b(?:i guess|i suppose|just kidding|kidding|joking|yeah right)\b", re.I)  # hedge / sarcasm
# acknowledgements: a sentence made only of these. One "strong" phrase is needed to ratify a proposal; "sounds good",
# "okay", "theek hai" alone acknowledge without ratifying.
_ACK_WEAK = re.compile(r"\b(?:(?:achha|accha|acha|good|great|nice) idea(?: hai)?|sahi baat(?: hai)?|fair point|parledu|"
                       r"yes|yeah|yep|ok|okay|right|great|sure|fine|perfect|sounds good|makes sense|then|so|haan|han|ji|"
                       r"theek hai|thik hai|achha|accha|chalo|sare|sari|avunu|alright|all right)\b")
_ACK_STRONG = re.compile(r"(?:i (?:fully |completely )?agree(?: with (?:you|that|this|it|[a-z]+))?|agreed|let's do (?:it|that|this)|"
                         r"let's go with (?:it|that|this)|go ahead|done deal|that's settled|it's settled|settled|that's final|"
                         r"it's final|final|(?:yahi|aisa hi|wahi|yehi) karte hain|(?:yahi|yehi|yeh|ye) final(?: hai)?|"
                         r"ala(?:ge)? cheddam|ala(?:ge)? cheyandi|done|pakka|(?:yahi|ye|yeh) pakka(?: hai)?|"
                         # more ways to say yes to a proposal: "go ahead", "it's a deal", "works for me", "sounds like a plan",
                         # Hindi "kar lete hain" / "chalega", Telugu "cheddam" (let's do it)
                         r"(?:let's )?go ahead|(?:it's a )?deal|works for (?:me|us)|(?:fine|okay|ok|good) (?:by|with) (?:me|us)|"
                         r"sounds like a plan|confirmed|(?:chalo )?(?:kar lete hain|karte hain)|chalega|cheddam|chesedham|cheseddam|"
                         # "Go for it.", "let's lock that in", "I'm on board (with that)", "count me in", "bilkul", "manzoor"
                         r"(?:let's )?go for it|(?:let's )?lock (?:it|that|this) in|(?:i'm|i am|we're|we are) (?:fully )?on board"
                         r"(?: with (?:that|this|it))?|count (?:me|us) in|bilkul|manzoor(?: hai)?|ok cheddam|ade cheddam|"
                         r"(?:sahi|theek|thik) rahega|ho jaye|ho jaaye|kar do|chey(?:andi|yi)|"
                         # "I'm happy with that", "no objection", "approved", "green light", Telugu hortatives ("isteddam",
                         # "pedadam": let's give / let's put)
                         r"(?:i'm|i am|we're|we are) (?:happy|good|fine|okay|ok|cool|comfortable) with (?:that|this|it)|"
                         r"happy to go with (?:that|this|it)|no objections?|all good|approved|green light|decided|"
                         r"(?:let's )?make it happen|let's roll with (?:it|that)|(?!chu|alochi|aalochi)[a-z]{2,}ddam|"
                         # "Haan, ye chalega", "Ala ne cheddam", "go for it"
                         r"(?:ye|yeh|yahi|wo|woh|ade|adi|idi) (?:chalega|chalegi|theek hai|sahi hai|final|ok)|"
                         r"ala(?:ge|a)? ne cheddam|alane cheddam|ala cheddam|do it|let's do that|same|same here|plus one|"
                         r"correct|exactly|absolutely|bilkul sahi|nijame)")
_ACK_FULL = re.compile(rf"(?:{_ACK_STRONG.pattern})(?: (?:{_ACK_STRONG.pattern}))*")
# evaluative acknowledgements ("Sounds good.", "That works.", "Makes sense.", "Theek hai.", "Sare."): they accept a concrete,
# unhedged proposal made by another identified speaker in the turn right before, never a hedged one ("Maybe we should
# wait ..." -> "Sounds good." is not a decision) and never on their own
_ACK_EVAL = re.compile(r"^(?:(?:yes|yeah|yep|ok|okay|sure|alright|haan|han|ji|great|cool|perfect|then|so|right|fine)\s+)*"
                       r"(?:sounds (?:good|great|fine|right|fair)(?: to (?:me|us))?|that works|works|makes sense|perfect|great|"
                       r"fine|fair enough|good idea|great idea|theek hai|thik hai|sahi hai|sare|sari|baagundi|bagundi|sure|"
                       r"alage|alaage|ok andi|sare andi|"
                       # R6.1: "Adi better." / "That's better." as the whole reply to another speaker's concrete suggestion
                       r"adi better|idi better|that's better|that is better|ye better hai|yeh better hai)"
                       r"(?:\s+(?:then|ji|andi|yaar))?$")
# a yes / no answer to a proposal phrased as a question ("Should we ...?" -> "Yes.", "Can we ...?" -> "Haan.")
_ACK_YES = re.compile(r"^(?:yes|yeah|yep|haan|han|ji haan|avunu|sure|of course)(?:\s+(?:please|definitely|absolutely))?$")
_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9₹\"'(])")
_TOK = re.compile(r"[a-z0-9]+")


def _norm(s: str) -> str:
    return s.replace("’", "'").replace("‘", "'")


def _stem(w: str) -> str:
    return w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w


def _content(s: str) -> list[str]:
    return list(_content_t(s))


@lru_cache(maxsize=8192)
def _content_t(s: str) -> tuple[str, ...]:
    return tuple(_stem(w) for w in _TOK.findall(_norm(s).lower()) if len(w) >= 3 and w not in _STOP)


@lru_cache(maxsize=8192)
def _key(s: str) -> str:
    return " ".join(_TOK.findall(_norm(s).lower()))


def _sentences(text: str) -> list[str]:
    out = [p.strip() for p in _SPLIT.split(" ".join(text.split())) if p.strip()]
    # R6: "Only if Linen Mills says more than three weeks. Then we order a hundred metres from Erode." is one conditional
    # statement: a bare condition and the "then" sentence right after it stay together
    k = 0
    while k + 1 < len(out):
        if _BARE_COND.match(out[k]) and "," not in out[k] and _THEN_OPEN.match(out[k + 1]):
            out[k:k + 2] = [out[k] + " " + out[k + 1]]
        k += 1
    return out


_BARE_COND = re.compile(r"^\W*(?:only\s+)?(?:if|agar|unless)\b[^?]*[.!]$", re.I)
_THEN_OPEN = re.compile(r"^\W*(?:then|toh|to|appudu)\b", re.I)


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
        if re.search(r"\b(?:har|every|each|prathi|prati)\s+$", s[max(0, m.start() - 8):m.start()], re.I):
            continue  # R6: "har Monday bhejunga" recurs: it states no single deadline
        wd = _WD[m.group(2).lower()]
        if m.group(1):
            d = today + _dt.timedelta(days=7 - today.weekday() + wd)
        else:
            d = today + _dt.timedelta(days=((wd - today.weekday()) % 7) or 7)
        c.append((m.start(), m.end(), d))
    if _COMMIT_XL.search(s) or _COMMIT_PRES_HI.search(s):
        for m in re.finditer(r"\bkal\b(?!\s+(?:tak|se))", s, re.I):
            c.append((m.start(), m.end(), today + _dt.timedelta(days=1)))
    for m in _TOMORROW.finditer(s):
        c.append((m.start(), m.end(), today + _dt.timedelta(days=1)))
    for m in _DAY_AFTER.finditer(s):
        c.append((m.start(), m.end(), today + _dt.timedelta(days=2)))
    for m in _IN_DAYS.finditer(s):
        n = int(m.group(1)) if m.group(1).isdigit() else _NUMS[m.group(1).lower()]
        c.append((m.start(), m.end(), today + _dt.timedelta(days=n * (7 if m.group(2).lower().startswith("week") else 1))))
    for m in _IN_DAYS_XL.finditer(s):
        n = int(m.group(1)) if m.group(1).isdigit() else _NUMS_XL[m.group(1).lower()]
        unit = (m.group(2) or m.group(3)).lower()
        c.append((m.start(), m.end(), today + _dt.timedelta(days=n * (7 if unit.startswith(("haft", "vaara")) else 1))))
    for m in _ORDINAL.finditer(s):
        day, y, mo = int(m.group(1) or m.group(2)), today.year, today.month
        d = _mk(y, mo, day)
        if d is None or d < today:
            y, mo = (y + 1, 1) if mo == 12 else (y, mo + 1)
            d = _mk(y, mo, day)
        if d:
            c.append((m.start(1) if m.group(1) else m.start(2), m.end(), d))
    for m in _TODAY.finditer(s):
        c.append((m.start(), m.end(), today))
    # R6.1: "he's shut till Monday anyway": how long someone is away or something is closed is a status, not a deadline
    return [x for x in c if not _AWAY_TILL.search(s[max(0, x[0] - 40):x[0]])]


_AWAY_TILL = re.compile(r"\b(?:shut|closed|away|on leave|out of (?:town|office|station)|travelling|traveling|band|chhutti pe|"
                        r"leave pe|leave lo|selavu lo)\s+(?:till|until|untill)\s+(?:next\s+)?$", re.I)


def _due(s: str, today: _dt.date):
    """The exact date a sentence pins (ISO), else None. Vague expressions never give a date (see _VAGUE_DUE, _due_text)."""
    ns = _ordinals_to_digits(_norm(s))
    c = _candidates(ns, today)
    if not c:
        return None
    pref = [x for x in c if _PREP.search(ns[max(0, x[0] - 14):x[0]]) or _POSTP.match(ns[x[1]:x[1] + 10])]
    return min(pref or c, key=lambda x: x[0])[2].isoformat()


def _due_text(s: str) -> str | None:
    """A vague / relative deadline, verbatim from the sentence ("sometime next week", "agle hafte tak", "jaldi"), else None."""
    m = _VAGUE_DUE.search(_norm(s)) or _VAGUE_DUE_XS.search(_norm(s))
    return m.group(0).strip() if m else None


@lru_cache(maxsize=8192)
def _when(s: str, today: _dt.date) -> tuple[str | None, str | None]:
    """(due, due_text): an exact date when the sentence pins one, otherwise the vague expression it states (due stays None)."""
    d = _due(s, today)
    return (d, None) if d else (None, _due_text(s))


def is_unknown(name) -> bool:
    n = (name or "").strip().lower()
    return n in ("", "unknown", "participant", "speaker", "unidentified") or n.startswith("unknown")


def _first(name: str) -> str:
    parts = re.sub(r"\(.*?\)", "", name or "").split()
    return parts[0] if parts else ""


_IMP_FINAL_HI = re.compile(r"\b(?!(?:photo|video|logo|promo|metro|combo|mango|zero|studio|audio|radio|demo|memo|info|auto|"
                           r"cargo|hero|ratio|portfolio|also|ko|jo|to|so|do|ho|na|apna|purana|khana|zamana|jurmana)\b)"
                           r"\w{2,}(?:na|o|iye|iyega|ein)\s*[.!]?\s*$|\b\w{3,}\s+(?:do|dena|dijiye)\s*[.!]?\s*$", re.I)
_CUE_WORDS = {"decided", "decide", "agreed", "approved", "going", "actually", "instead"}


@lru_cache(maxsize=8192)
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
    # Hindi is verb-final: an addressed sentence ending in an imperative ("Meera, agle Monday tak photos ready rakhna.",
    # "Rohit, courier wale ko phone karo.") is a request to that person
    if not n.rstrip().endswith("?") and _IMP_FINAL_HI.search(n):
        return m.group(1)
    # a bare imperative addressed by name ("Kabir, take them off the site by Friday"); a question never is one
    if _GLANCE.search(n) and not _deadline_stated(n):
        return None
    return m.group(1) if _IMP_NAMED.match(n) and not n.rstrip().endswith("?") else None


@lru_cache(maxsize=4096)
def _ack(text: str) -> tuple[bool, bool]:
    """(is an acknowledgement only, ratifies): "I agree.", "Sounds good, let's do it.", "Haan theek hai, yahi karte hain.",
    "Sare, alage cheddam." ratify; "Sounds good.", "Okay.", "Theek hai." acknowledge without ratifying; "I agree that it's
    hard" is neither (it carries its own content)."""
    t = re.sub(r"[^a-z' ]", " ", _norm(text).lower())
    rest = " ".join(_ACK_WEAK.sub(" ", t).split())
    if not rest:
        return bool(t.strip()), False
    strong = _ACK_FULL.fullmatch(rest) is not None
    return strong, strong


def _ack_prefix(text: str) -> bool:
    """A sentence that opens with a ratifying acknowledgement and then adds content ("Agreed, 20 percent off ...", "Okay, go
    ahead, but cap it at 200 bundles", "Sare, cheddam, Monday nunchi start cheddam"): leading acknowledgement clauses, at
    least one of them ratifying, followed by more words."""
    parts = re.split(r"[,;:!.]", _norm(text))
    strong = False
    for k, part in enumerate(parts[:-1]):
        is_ack, ratifies = _ack(part)
        if not is_ack:
            return False
        strong = strong or ratifies
        if strong and any(x.strip() for x in parts[k + 1:]):
            rest = " ".join(parts[k + 1:])
            return not _ack(rest)[0]
    return False


def _ack_suffix(text: str) -> bool:
    """A sentence that states content and closes with a ratifying acknowledgement: "Nine ninety-nine sounds right to me,
    let's do it.", "Four hundred at three forty, done."."""
    parts = [p for p in re.split(r"[,;:!.]", _norm(text)) if p.strip()]
    k, strong = len(parts), False
    while k > 1:
        is_ack, ratifies = _ack(parts[k - 1])
        if not is_ack:
            break
        strong, k = strong or ratifies, k - 1
    return strong and k < len(parts) and not _ack(" ".join(parts[:k]))[0]


# what makes a reply not an endorsement: negation, contrast or a hedge in its first clause ("Haan idea bura nahi hai, par
# rent ka pata karna padega", "Yeah, but the margins ...", "Okay, I'm not sure")
_NOT_ENDORSE = re.compile(r"^\W*(?:but|par|lekin|though|although|however|hmm|well)\b|\b(?:not|n't|nahi|nahin|na|bura|ledu|kaadu|"
                          r"kadu|never|no|vaddu|vadhu|mat|cancel|drop|scrap)\b", re.I)
# tentative proposals a bare "sounds good" or a weak acknowledgement cannot turn into a decision
_TENTATIVE = re.compile(r"\b(?:maybe|perhaps|might|possibly|probably|not sure|unsure|i guess|i suppose|shayad|bahusa|"
                        r"thinking out loud|i think|i feel|mujhe lagta|could be|kind of|sort of|hundred percent sure|"
                        r"anukuntunna|anukuntunnam|anipistondi|naaku anipistundi)\b", re.I)


def _bare(text: str) -> str:
    return " ".join(re.sub(r"[^a-z' ]", " ", _norm(text).lower()).split())


def _conditional_accept(s: dict) -> bool:
    """ "Sure, but only for online orders." / "Okay, as long as it ships by Friday.": yes, with a restriction."""
    if s["q"]:
        return False
    parts = re.split(r"[,;:!.]", s["n"])
    k = 0
    while k < len(parts) - 1 and parts[k].strip() and _ack(parts[k])[0]:
        k += 1
    rest = " ".join(x for x in parts[k:] if x.strip())
    return k > 0 and bool(rest) and _CONDITIONAL.match(rest) is not None and not _HEDGE.search(rest)


def _weak_prefix_content(s: dict) -> str | None:
    """ "Haan theek hai, teen sau ka order de do, bas M aur L zyada rakhna." / "Yes, fourteen days for sarees, tags on.": one or
    more acknowledgement clauses, then content that is neither negated, hedged nor contrastive. Returns the content."""
    if s["q"]:
        return None
    parts = re.split(r"[,;:!.]", s["n"])
    k = 0
    while k < len(parts) - 1 and parts[k].strip() and _ack(parts[k])[0]:
        k += 1
    if k == 0:
        return None
    rest = [x for x in parts[k:] if x.strip()]
    if not rest or len(_content(" ".join(rest))) < 2 or _NOT_ENDORSE.search(rest[0]) or _HEDGE.search(rest[0]) \
            or _DEFER.search(" ".join(rest)):
        return None
    return " ".join(rest)


def _deadline_stated(n: str) -> bool:
    return bool(_DEADLINE_WORD.search(n))


def _is_decision(s: dict, plan: bool = True) -> bool:
    """A decision act: an explicit settling cue, or (plan=True) an announced plan of the group (_plan)."""
    n = s["n"]
    if s["q"]:
        return False
    cue = _DECIDE.search(n) or _DECIDE_XL.search(n) or _it_is(n) or _TRAIL_FINAL.search(n) or (plan and _plan(n))
    if not cue or _NEG_DECIDE.search(n) or _MODAL_DECIDE.search(n):
        return False
    if s["ack"]:  # a bare "Agreed then." / "That's settled." has no content: it ratifies what came before (see ratify)
        return False
    cond = _CONDITION_OPEN.match(n)
    if cond and cond.end() <= cue.start():  # "If the samples look good, we're going with the Surat mill": not taken yet
        return False
    if re.search(r"\b(?:if|agar|unless|in case)\b", n[:cue.start()], re.I):
        return False  # "Agar rate 450 ho gaya toh hum cotton pe shift kar lenge": contingent, not taken
    h = _HEDGE.search(n)
    if h and h.start() < cue.end():  # "maybe we should ...", "I'm not sure it's approved"
        return False
    if _PAST_REF.search(n) and not _STRONG_DECIDE.search(n):  # "last week we agreed to ..." restates, it does not decide
        return False
    return True


# a sentence opening with a condition: what follows is contingent, not decided ("If X, we're going with Y")
_CONDITION_OPEN = re.compile(r"^\W*(?:(?:and|but|so)\s+)?(?:if|unless|once|provided|in case|assuming|agar|ayite|aithe)\b[^,;]*[,;]",
                             re.I)


def _it_is(n: str):
    """"25 percent it is." settles a value; "The price is what it is." does not (a verb or wh-word before "it is")."""
    m = _IT_IS.search(n)
    if not m:
        return None
    head = _TOK.findall(n.lower()[:n.lower().rfind("it is")])
    return None if set(head) & {"is", "was", "are", "were", "what", "how", "that", "this", "as", "so", "if"} - {"so"} else m


# ───────────── decision pipeline: utterance acts -> meeting-level decision lifecycle ─────────────
# Stage 1 classifies each sentence into one act (question, reported, injected, withdrawal, correction, decision, change,
# agreement, acknowledgement, agreement-with-content, rejection, counter-proposal, proposal, statement). Stage 2 is a
# small state machine over decision candidates: every act either creates a candidate or moves an earlier one (linked by
# adjacency and shared topic words or values) through proposed -> accepted | rejected | withdrawn | superseded |
# needs_clarification. Only accepted candidates are reported as decisions; the rest is kept as history.

# withdrawals: anaphoric ("scrap that", "woh plan chhodo", "aa plan vaddu") take the latest live candidate; targeted
# ("scratch the price cut", "drop the green packaging") must share a topic word with what they withdraw; negated
# ("let's not go with red", "decided not to open in Kochi", "no longer") share a word as before
_WD_ANA = re.compile(_REVERSE_ANA.pattern + r"|\b(?:drop|scrap|scratch|cancel|forget|kill|shelve|ditch)\s+(?:that|this|(?<!forget )(?<!drop )it)"
                     r"(?:\s+(?:plan|idea|one))?\b|\b(?:drop|scrap|scratch|cancel|forget|kill|shelve|ditch)\s+(?:the|that|this)\s+"
                     r"(?:plan|idea)\b|\b(?:that|it)(?:'s| is) off\b|\bnot doing (?:that|it|this)(?: any ?more| after all)\b|"
                     r"\b(?:woh?|ye|yeh)\s+(?:[\w-]+\s+){0,2}?(?:wala|wali|wale)?\s*(?:plan\s+|idea\s+|baat\s+|offer\s+)?"
                     r"(?:chhodo|chhod do|chhod dete hain|rehne do|rehne dete hain|cancel(?:\s+(?:karo|kar do|kar dete hain|hai))?|"
                     r"mat karo|band karo)\b|"
                     r"\b(?:wala|wali|wale)\s+(?:plan|idea|baat|offer)\s+(?:cancel|chhod|rehne d)|"
                     # Telugu: "aa plan vaddu", "aa plan cancel", "adi aapeddam" (let's stop that), "aa idea maanesedham"
                     r"\b(?:aa|ee|adi|idi)\s+(?:[\w-]+\s+){0,4}?(?:vaddu|vadhu|cancel(?:\s+(?:cheyandi|cheddam|chesedham))?|"
                     r"aapeddam|aapeyandi|aapesedham|maanesedham|manesedham|"
                     # Telugu negative imperatives: "adi cheyyakandi" (don't do that), "adi cheyyoddu"
                     r"cheyyakandi|cheyakandi|cheyyoddu|cheyoddu|pettakandi|ivvakandi)\b|"
                     # R6.1: "let's not do that after all" (the anaphor is the decision just taken)
                     r"\blet(?:'s| us) not do (?:that|it|this)\b|"
                     # R6.1: "aa decision venakki teesukundam" (Telugu: let's take that decision back), "woh decision wapas lete
                     # hain" (Hindi)
                     r"\b(?:decision|nirnayam|faisla|faisle|plan)\s+(?:ni\s+|ko\s+)?(?:venakki|venaki|venukki|wapas|vapas)\s+"
                     r"(?:t(?:ee|i)s(?:u)?kund(?:a)?am|t(?:ee|i)skundam|lete hain|le lete hain|le lo|lo|lenge)\b", re.I)
# a turn that opens with a bare Hindi / English dismissal: "Rehne do, purana price hi rakhenge." It withdraws only the live
# decision or proposal right before it, or when it states a replacement ("Never mind, I found the file." withdraws nothing)
_WD_DISMISS = re.compile(r"^\W*(?:(?:achha|accha|theek hai|thik hai|okay|ok|haan|alright|fine|sare|chalo)\W+)*"
                         r"(?:(?:phir|toh|to|then|so)\W+)?(?:rehne do|rehne dete hain|chhodo|chhod do|jaane do|never ?mind|"
                         r"forget it|drop it)\b(?!\s+the\b)", re.I)
_WD_TARGET = re.compile(r"(?:^\W*(?:(?:actually|okay|ok|ugh|so|right|fine|achha|accha|sare|haan|alright|no|nahi)\W+)*|"
                        r"\blet's\s+(?:just\s+)?|\blet us\s+)"
                        r"(?:drop|scrap|scratch|cancel|forget(?: about)?|kill|shelve|ditch|never ?mind|abandon|skip|park|"
                        r"call off|hold off on|pause)\s+(?:the|our|that|this|those)\s+[a-z0-9]|"
                        # R6.1: "Okay, scrap Hoskote.", "Drop Jaipur, then.": the verb opens the sentence, the object is a name
                        r"^\W*(?:(?:actually|okay|ok|so|right|fine|achha|accha|sare|haan|alright|then|toh)\W+)*"
                        r"(?:drop|scrap|scratch|cancel|forget|ditch|shelve)\s+(?-i:[A-Z][a-z]+)\b(?!\s+(?:will|is|says|said))|"
                        # Hindi / Telugu object-first forms: "gift wrap wala idea drop karte hain", "aa offer cancel cheddam"
                        r"\b(?:drop|cancel|scrap|shelve|hold)\s+(?:karte hain|kar do|karo|kar dete hain|kar rahe hain|kar diya|"
                        r"cheddam|cheyandi|chesedham|chestunnam|chesam)\b|"
                        # "Terrace wala rehne do", "naye colours wala plan chhodo": the subject named before "wala"
                        r"\b[\w-]+\s+(?:wala|wali|wale)\s+(?:[\w-]+\s+)?(?:rehne do|rehne dete hain|chhodo|"
                        r"chhod do|chhod dete hain|cancel|drop)\b|"
                        # "Panipat shift cancel.", "Friday launch cancel": a noun phrase then a bare "cancel"
                        r"\b[\w-]+\s+[\w-]+\s+cancel\s*(?:[.!,;]|$)|"
                        r"(?:^|[,;]\s*)(?-i:[A-Z][a-z]+)\s+cancel\s*(?:[.!]|$)|"
                        r"(?:^|[,;]\s*)(?:(?:ayite|aithe|ayithe|sare|ok|okay|ledu)\s+)?[\w-]+(?:\s+[\w-]+)?\s+(?:vaddu|vadhu)(?=\s*(?:[.!,;]|$))|"
                        # "put the bundle offer on hold"
                        r"\b(?:put|putting)\s+(?:the|our|that|this|those)\s+(?:[\w-]+\s+){1,4}?on hold\b|"
                        # "Then we're dropping the Pune pop-up.", "we'll scrap the price cut": the same, in the plural
                        r"\bwe(?:'re| are|'ll| will)\s+(?:now\s+|just\s+)?(?:dropping|scrapping|cancell?ing|shelving|abandoning|"
                        r"killing|ditching|calling off|pulling out of|drop|scrap|cancel|shelve|abandon|call off|pull out of)\s+"
                        r"(?:the|our|that|this)\s+[a-z0-9]", re.I)
# a stated end of a plan ("the bundle offer is off", "the pop-up is cancelled"): withdraws a decision of this meeting about
# the same subject only (it may describe a cancelled call or delivery, so it never reaches back to earlier meetings)
_WD_STATE = re.compile(r"\b(?:is|are|stands|has been|have been)\s+(?:now\s+)?(?:off|cancelled|canceled|on hold|shelved|dropped)\b",
                       re.I)
_WD_NEG = re.compile(_REVERSE_NEG.pattern + r"|\bwe(?:'re| are) not doing\b|\bno longer\b|\bnot going to do\b|"
                     # "we won't be doing the pop-up after all", "the pop-up isn't happening", "the bundle offer is off"
                     r"\bwe (?:won't|will not) (?:be )?(?:doing|going ahead with|going with|running|launching)\b|"
                     r"\b(?:isn't|is not|aren't|are not) happening\b|"
                     # "Then we don't need the temp packer after all", "no need for the pop-up"; Hindi first person plural
                     # negated future ("Pune pop-up nahi karenge", "discount nahi denge")
                     r"\b(?:don't|do not|won't|will not) need (?:the|a|an|that|this|those|our)\b|\bno need (?:for|to)\b|"
                     r"\b(?:nahi|nahin)\s+\w+(?:enge)\b|"
                     r"\b(?:hum|manam)\b.*\b(?:nahi karenge|cheyamu|cheyyam)\b", re.I)
# a correction of agreed terms: "Correction, the agreed rate was 125, not 120", "Sorry, I meant 15 December",
# "Kadu, 2,000 kaadu, 1,500 annam kada" (Telugu: not 2,000, we said 1,500)
_CORRECT = re.compile(r"\b(?:small correction|correction|correct myself|to correct|i meant|my mistake|my bad|typo|galti|"
                      r"galat)\b|^\W*sorry\b|^\W*(?:kadu|kaadu)\b", re.I)
# the value being corrected away: "not 120", "not the 18th", "400 nahi", "2,000 kaadu" (it must be in the decision corrected)
_CORRECT_OLD = re.compile(r"\bnot\s+(?:the\s+)?(?:₹\s*)?(\d[\d,]*)|\b(\d[\d,]*)\s+"
                          # R6.1: a unit between the value and the negation ("3 months kaadu", "500 metres nahi")
                          r"(?:(?:months?|weeks?|days?|din|metres?|meters?|pieces?|piece|rolls?|percent|rupees?|rupaye)\s+)?"
                          r"(?:(?:se|ki|ke|ka|ko|pe|par)\s+)?(?:kaadu|kadu|nahi|nahin|vaddu|vadhu)\b", re.I)
# a change to an earlier decision: "make that 30 days instead", "the launch moves to 15 December", "stay at 1,799",
# "abhi ke liye bubble wrap" (for now), "ki jagah" (instead of)
_CHANGE = re.compile(r"\b(?:instead|rather than|make (?:that|it)|change (?:that|it|the \w+) to|moves? to|moved to|shifts? to|"
                     r"shifted to|push(?:es|ed)? (?:it |that )?to|postpone[ds]?|brought forward|bring (?:it )?forward|"
                     r"stays? (?:at|with)|remains? at|no longer|from now on|abhi ke liye|ab se|ki jagah|ke bajaye|"
                     r"badal(?:ke|kar)?|(?:stretch|extend|reduce|cut|increase|raise|lower|bump|bring)\s+(?:it|that|this|the \w+)"
                     r"(?:\s+(?:up|down))?\s+to|"
                     # a return to the status quo: "let's go back to the single evening dispatch", "free like it was", "pehle
                     # jaisa", "pehle ki tarah", "mundu laage" (as before)
                     r"^\W*(?:actually|on second thoughts?|wait|ek minute|ruko|nahi ruko|aagandi|aagu)\b|go back to|going back to|revert(?:ing)? to|back to (?:the )?(?:old|usual|earlier|previous)|like (?:it was|before)|"
                     r"as (?:it was|before)|pehle (?:jaisa|jaisi|jaise|ki tarah|wala|wali)|jaise pehle|jaisa pehle|purane (?:price|rate|rule) (?:pe|par)|"
                     r"mundu (?:laage|lage|laga)|munupati (?:laage|lage))\b",
                     re.I)
_ANAPHOR_CHANGE = re.compile(r"\b(?:make|change|move|push|shift|stretch|extend|reduce|cut|increase|raise|lower|bump)\s+(?:that|it)\b",
                             re.I)
# agreement carrying its own content: "Fridays work for me", "fine by me"
_AGREE_CONTENT = re.compile(r"\b(?:works? for (?:me|us|everyone|all of us)|fine (?:by|with) (?:me|us)|okay (?:by|with) (?:me|us)|"
                            r"(?:i'm|i am|we're|we are) (?:fine|okay|ok|happy|good|comfortable) with|"
                            r"sounds (?:good|right|great|fine|fair) to (?:me|us)|(?:sahi|theek) rahega)\b", re.I)
# a conditional acceptance: "Sure, but only for online orders.", "Okay, as long as the fall-pico isn't done."
_CONDITIONAL = re.compile(r"^\W*(?:but\s+)?(?:only|just|as long as|provided|so long as|bas)\b", re.I)
_REJECT = re.compile(r"^\W*(?:no|nope|nah|nahi|nahin|abhi nahi|not now|kadu|kaadu|ledu|vaddu)\b(?!\s+(?:problem|worries|doubt)\b)",
                     re.I)
_COUNTER = re.compile(r"^\W*(?:(?:okay|ok|alright|fine|right|haan|achha|accha|theek hai|sare)\W+)?(?!(?:and|so|what|but|then)\b)"
                      r"(?:[\w₹%.,'-]+\s+){0,3}[\w₹%.,'-]+\s+then\s*[.!]?\s*$", re.I)
# ── announced plans: the group stating what it will (not) do is a decision act in any of the three languages ──
# English: a first person plural future / present progressive with a verb of business choice ("we'll launch the winter line on
# 15 December", "we're moving the cotton orders to Erode", "we're not doing the Pune pop-up"); work verbs ("we'll update the
# page") stay tasks, and "we'll see / need / decide / look at" are neither.
_DV = (r"launch|introduce|offer|give|charge|discount|mark down|markdown|keep|stay|stick|stock|sell|open|close|shut|move|shift|switch|run|use|ship|"
       r"discontinue|drop|stop|start|begin|extend|reduce|increase|raise|lower|cut|add|allow|accept|hire|pay|order|price|cap|"
       r"limit|waive|retire|replace|outsource|partner|hold|skip|cancel|postpone|delay|scrap|do|continue|bring|change|apply|"
       r"honou?r|match|absorb|bear|refund|resume|lock|set|fix|standardi[sz]e|finali[sz]e|pause|phase out|carry|list|feature|go ahead|go back|return|restrict")
_DV_ING = (r"(?:launch|introduc|offer|giv|charg|discount|keep|stay|stick|stock|sell|open|clos|shutt|mov|shift|switch|runn|us|shipp|"
           r"discontinu|dropp|stopp|start|beginn|extend|reduc|increas|rais|lower|cutt|add|allow|accept|hir|pay|order|pric|capp|"
           r"limit|waiv|retir|replac|outsourc|partner|hold|skipp|cancel+|postpon|delay|scrapp|do|continu|bring|chang|apply|"
           r"honou?r|match|absorb|bear|refund|resum|lock|sett|fix|standardi[sz]|finali[sz]|paus|phas|carry|list|featur|restrict)ing")
_ANCHOR = (r"(?:from now on|going forward|henceforth|from (?:next|this|the)?\s*(?:month|week|year|season|monday|tuesday|wednesday|"
           r"thursday|friday|saturday|sunday|january|february|march|april|may|june|july|august|september|october|november|"
           r"december|tomorrow|\d)|starting (?:next|this|from|on|\d|monday|tuesday|wednesday|thursday|friday|saturday|sunday|"
           r"january|february|march|april|may|june|july|august|september|october|november|december)|this (?:year|season|time|"
           r"festive|sale|diwali|winter)|ab se|is baar|is saal|is season|aaj se|kal se|agle (?:mahine|hafte|saal) se|\w+ se shuru|"
           r"(?:january|february|march|april|june|july|august|september|october|november|december) se|"
           r"ika nunchi|ippati nunchi|ippudu nunchi|ee (?:nela|week|vaaram|season|saari) nunchi|(?:next|vachhe|kotha) \w+ nunchi|"
           r"from now|from here on|aage se|ab ke baad|ikapai|ika pai|inka nunchi)")
_PLAN_EN = re.compile(r"\bwe(?:'ll| will| shall|'re going to| are going to)\s+(?:now\s+|also\s+|just\s+|only\s+|definitely\s+|"
                      r"still\s+|officially\s+)?(?:not\s+)?(?:" + _DV + r")\b|"
                      r"\bwe (?:won't|will not|aren't going to|are not going to)\s+(?:be\s+)?(?:" + _DV + r"|" + _DV_ING + r")\b|"
                      r"\bwe(?:'re| are)\s+(?:now\s+|also\s+|officially\s+|just\s+)?(?:not\s+)?" + _DV_ING + r"\b|"
                      r"\bwe\s+(?:just\s+|only\s+|still\s+)?(?:stick (?:with|to)|keep|continue(?: with)?|stay with|go with)\b",
                      re.I)
# a present-tense policy with a time anchor: "From January, we also stop the free tissue wrap", "Dispatch closes at 4 pm from
# now on", "This year it runs for ten days, starting 26 December"
_PLAN_ANCHORED = re.compile(r"\b(?:we\s+(?:also\s+|now\s+|only\s+)?(?:" + _DV + r")|\w+\s+(?:will\s+(?:" + _DV + r")|(?:" + _DV +
                            r")(?:s|es)|goes|starts|ends|opens|closes|runs))\b", re.I)
# a policy stated as a prohibition: "And no more COD on orders above 5,000, starting today", "no discount on the ikat line during
# the December sale"
_PLAN_NO = re.compile(r"^\W*(?:(?:good|okay|ok|so|and|also|aur)\W+)*no (?:more\s+)?(?:[\w-]+\s+){0,4}?(?:on|for|during|till|until|"
                      r"after|above|below|starting|from|in|at)\b", re.I)
# a sentence-initial first person plural present: "Okay. We issue credit notes and re-invoice all eleven."
_PLAN_WE_NOW = re.compile(r"^\W*(?:(?:ok(?:ay)?|so|then|fine|right|alright|good)\W+)*we\s+(?:also\s+|now\s+|just\s+)?(?:" + _DV +
                          r"|issue|reissue|re-invoice|put)\b", re.I)
# meeting talk, not a plan: "We're switching to the next topic", "Today we are discussing ..."
_MEETING_META = re.compile(r"\b(?:next|another|other|last) (?:topic|item|point|agenda)|\bagenda\b|\bmoving on\b|\bmove on\b|"
                           r"\b(?:discussing|covering|talking about)\b|"
                           # the meeting's own logistics: "let's meet again Thursday at 3", "we'll continue this discussion
                           # next week", "let's take a five minute break", "phir milte hain"
                           r"\bmeet (?:again|up|next|tomorrow|later|on)\b|\breconvene\b|\bregroup\b|"
                           r"\bcontinue (?:this|the|our) (?:discussion|conversation|meeting|call|talk)\b|"
                           r"\btake (?:a|an)\s+(?:[\w-]+\s+){0,2}break\b|\bcall it a day\b|\bwrap (?:up|this up|it up)\b|"
                           r"\b(?:next|follow-up|follow up) (?:meeting|call|sync)\b|\bphir milte\b|\bmalli kaludam\b", re.I)
# a return to the status quo: "we keep things as they are", "back to the old way", "pehle jaisa hi"
_STATUS_QUO = re.compile(r"\b(?:as (?:they|it) (?:are|is|was|were)|as (?:before|usual)|like (?:before|it was)|status quo|"
                         r"the way (?:it|they) (?:is|are|was|were)|(?:current|existing|old|usual) (?:pricing|prices?|rates?|plan|setup|"
                         r"way|process|system|arrangement)|nothing changes|no change|pehle (?:jaisa|jaisi|jaise|ki tarah)|"
                         r"jaisa hai|jaise hai|mundu (?:laage|lage|laga))\b", re.I)
# a hope, a wish or a joke announces nothing: "Hopefully we'll introduce gift cards next year", "Ha, we'll just sell
# everything at 50% off and retire to Goa!"
_HOPE_JOKE = re.compile(r"\b(?:hopefully|i hope|we hope|hoping|i wish|we wish|fingers crossed|ummeed|umeed|someday|one day|"
                        r"haha\w*|hehe\w*|lol|lmao|just kidding|kidding|joking|mazaak|mazak)\b|^\W*ha\b|\U0001F602|\U0001F923",
                        re.I)
# status quo kept: "the wool shawls stay at 2,499", "alterations continue", "COD pehle jaisa free hi rahega", "10 percent ne
# untundi"
_PLAN_STAY = re.compile(r"\b(?:stays?|remains?)\s+(?:capped|fixed|at|with|free|the same|as|open|closed|unchanged|on|off|₹|\d)|"
                        r"\b(?:stays?|remains?)\s*(?:[,;.!]|$)|"
                        r"\b\w+s?\s+continues?\s*[.!]?$|"
                        r"\bhi\s+(?:\w+\s+)?(?:rahega|rahegi|rahenge|chalega|chalegi|bikega|bikegi|bikenge|milega|milegi)\b|"
                        r"\bne\s+(?:untundi|untayi|continue avutundi)\b", re.I)
# Hindi first person plural future ("hum festive orders pe return denge", "aur inka price 899 hi rakhenge", "influencer collab is
# mahine nahi karenge"); not finding out or deferring ("dekhenge", "baat karenge") and not a third person subject ("customers
# naraz ho jayenge")
_HI_1PL = re.compile(r"\b(?!(?:dekhenge|sochenge|sakenge|jaayenge|jayenge|aayenge|honge|rahenge|lagenge|padenge|milenge|"
                     r"pahunchenge|bachenge|badhenge|ghatenge|bikenge|chalenge|girenge|uthenge|maanenge|samjhenge|"
                     r"puchhenge|poochenge|payenge|paayenge|paenge|"
                     r"niklenge|nikalenge|banenge)\b)"
                     r"\w+(?:enge|engi)\b", re.I)
_HI_1PL_BAD = re.compile(r"\b(?:baat|discuss|decide|review|check|try|intezaar|wait|pata|charcha|follow up|confirm) (?:kar|kar ke)?\s*"
                         r"(?:karenge|lenge)\b|\b(?:ho jayenge|ho jaayenge)\b|\bho\s+\w+enge\b", re.I)
_THIRD_SUBJ = re.compile(r"\b(?:woh|wo|ve|log|unhone|unka|customers?|supplier|vendor|courier|they|staff|sab log|competitors?|"
                         r"\w+ wale|vaallu|vallu)\b", re.I)
_HI_LEAD = re.compile(r"^\W*(?:(?:aur|toh|to|chalo|phir|haan|theek hai|thik hai|achha|accha|ok|okay|sahi hai|badhiya|bas)\W+)+", re.I)
# Hindi impersonal future anchored in time: "ab se har Saturday stock count hoga", "naya price 1,599 hoga, January se"
_HI_FUT = re.compile(r"\b\w+(?:ega|egi|enge|oga|ogi)\b", re.I)
# Telugu first person plural present / future: "teppistunnam", "allow chestam", "istam"; not "anukuntunnam" (we think),
# "chustunnam" (we're looking), "matladutunnam" (we're talking)
_TE_1PL = re.compile(r"\b(?!(?:anukuntunnam|chustunnam|choostunnam|alochistunnam|matladutunnam|vastunnam|untunnam|"
                     r"telusukuntunnam|vintunnam)\b)\w+(?:stunnam|tunnam|stam|stamu|stham|thamu|tham)\b|"
                     # negative first person plural: "Full-time hiring ippudu cheyyamu" (we won't do), "ivvamu"
                     r"\b(?:cheyyamu|cheyyam|cheyamu|ivvamu|ivvam|pettamu|pettam|teesukomu|marchamu)\b", re.I)


_ANCHOR_RE = re.compile(r"\b" + _ANCHOR + r"\b", re.I)  # precompiled: a long pattern built and looked up per call
_REPORTED_RE = re.compile(_REPORTED, re.I)


_HABITUAL = re.compile(r"\bwe\s+(?:keep|kept)\s+(?:on\s+)?(?:getting|having|seeing|losing|hearing|receiving|facing|running into)\b",
                       re.I)


def _plan(n: str):
    """An announced plan of the group (see _PLAN_EN and the Hindi / Telugu forms): the cue match, else None."""
    if _HEDGE.search(n) or _DEFER.search(n) or _TENTATIVE.search(n) or _MEETING_META.search(n) or _HOPE_JOKE.search(n):
        return None
    if re.match(r"^\W*(?:[\w₹%.,'-]+\s+){0,3}[\w₹%.,'-]+\s+then\b", n, re.I):
        return None  # "Three fifty then, and we keep the rest for the stoles.": a counter-offer, not an announcement
    if _REJECT.match(n) and not (_PLAN_EN.search(n) or _TE_1PL.search(n) or _PLAN_NO.match(n) or re.search(r"\b(?:nahi|nahin)\s+\w+enge\b", n, re.I)):
        return None  # "No need, the delivery times stay the same" rejects a proposal; "No, we won't discount ..." decides
    if len(_TOK.findall(n)) <= 6 and re.search(r"\b(?:not|n't|won't|nahi|nahin)\s+(?:be\s+)?\w+\s+(?:that|it|this)\s*(?:[.!,;]|$)",
                                               n, re.I):
        return None  # "We are not doing that.": refusing a proposal, not a plan with content
    if re.search(r"\bdrop(?:ping)?\s+(?:off\s+)?(?:the|our|that|this)\s+(?:\w+\s+){0,3}?(?:at|to|off|near|with)\b", n, re.I):
        return None  # "We're dropping the samples at the courier": delivering, not a plan
    m = _PLAN_EN.search(n) or _PLAN_STAY.search(n) or _TE_1PL.search(n) or _PLAN_NO.match(n) or _PLAN_WE_NOW.match(n)
    if m and _HABITUAL.search(n[m.start():m.end() + 20]):
        m = None  # R6.1: "we keep getting pilling complaints" reports what happens, it plans nothing
    if m:
        return m
    a = _ANCHOR_RE.search(n)
    # (a plural noun is not a verb: "The orders are down this year", "Let's move all metro orders to Shiprocket" is a proposal)
    if a and (m := _PLAN_ANCHORED.search(n)) and not re.search(r"\b(?:was|were|did|had|ran|last|let's|is|are)\b", n, re.I):
        return m
    bad = [(b.start(), b.end()) for b in _HI_1PL_BAD.finditer(n)]  # "January mein review karenge" is a follow-up, not the plan
    for m in _HI_1PL.finditer(n):
        if any(x <= m.start() < y for x, y in bad) or _THIRD_SUBJ.search(n[:m.start()]):
            continue
        # the subject is the group: "hum" or no subject at all (Hindi drops it), never a third person
        return m
    # a policy in the impersonal future opening with "Aur" / "Toh" / "Ab": "Aur COD sirf 5000 rupaye tak ke orders pe rahega",
    # "Aur Christmas tak shop staff ko Sunday off nahi milega"
    if _HI_LEAD.match(n) and not _THIRD_SUBJ.search(n):
        m = re.search(r"\b(?:rahega|rahegi|rahenge|milega|milegi|milenge|chalega|chalegi)\b", n, re.I)
        if m and not _OBJECTION.search(n):
            return m
    if a and _OBLIGE_TE.search(n) and not _THIRD_SUBJ.search(n):
        return _OBLIGE_TE.search(n)  # "January 1 nunchi anni orders paper mailers lone vellali": a policy from a date
    if a or re.search(r"\b(?:ki jagah|ke bajaye|ke badle)\b", n, re.I):
        for m in _HI_FUT.finditer(n):
            if not any(x <= m.start() < y for x, y in bad) and not _THIRD_SUBJ.search(n[:m.start()]):
                return m
    return None


# the group committing itself in a reply: English "let's" / "we'll", Telugu hortative and first person plural, Hindi "-enge" /
# "-te hain" / imperative compounds ("kar lo", "lagwa lo")
_WE_COMMIT = re.compile(r"\blet's\s+(?!not\b|think|discuss|see|wait|revisit)\w+|\bwe(?:'ll| will)\s+(?!see|think|need|decide|discuss|"
                        r"look|check|revisit)\w+|" + _HORTATIVE_TE + r"|\b\w{2,}(?:stunnam|stam)\b|"
                        r"\b(?!(?:dekhenge|sochenge|sakenge|jaayenge|jayenge|aayenge|honge)\b)\w{2,}enge\b|"
                        r"\b(?!(?:sakte|rehte|hote|dekhte|sochte)\b)\w{2,}te hain\b", re.I)
# a hortative with content: English "let's ...", Telugu "-dam" / "-ddam", Hindi "-te hain" / "-te hain na"
_HORTATIVE = re.compile(r"\blet's\s+(?!think|discuss|revisit|talk|see|wait|look|decide|check|get started|begin|move on|wrap up|not)"
                        r"\w+|" + _HORTATIVE_TE + r"|\b(?!(?:sakte|rehte|hote|dekhte|sochte|lagte|chalte)\b)\w{2,}te hain\b", re.I)
# an objection in the next turn: "That's too expensive for COD", "Isse loss hoga", "Adi kashtam"
_OBJECTION = re.compile(r"\b(?:too|expensive|costly|risky|won't work|wouldn't work|can't|cannot|problem|issue|concern|worried|"
                        r"stretch|tight|hard|difficult|not enough|might run out|run out|short|takkuva|kam|suggestion|"
                        r"zyada|mehenga|mushkil|nuksaan|loss|kashtam|ekkuva|kaani|lekin|par|but|however|instead)\b", re.I)
# a correction of what the same speaker just said: "Actually no, make it 25", "Nahi, 20 rakho", "Ledu, half month ivvadam better"
_SELF_FIX = re.compile(r"^\W*(?:actually\W+)?(?:no|nahi|nahin|ledu|kaadu|kadu|wait)\b\W+.*\b(?:make it|make that|rakho|rakhte hain|"
                       r"karo|kar do|ivvandi|ivvu|ivvadam|cheyyandi|cheddam|let's|we'll|better)\b", re.I)
# a revision opener: "Actually, ...", "Wait, ...", "Ek minute, ...", "Nahi ruko, ...", "Ayite aagandi, ..."
_REVISE_OPEN = re.compile(r"^\W*(?:(?:ok|okay|sare|haan|achha|accha|ayite|aithe|nahi|no)\W+)*(?:actually|on second thoughts?|wait|"
                          r"ek minute|ruko|aagandi|aagu)\b", re.I)
# an imperative of business choice opening a reply: "hire two temporary packers", "keep it at 899"
_IMP_DV = re.compile(r"^\W*(?:" + _DV + r")\s+\w+", re.I)
# anaphoric ratification inside a reply ("let's do that this weekend", "yes, do it", "aisa hi karte hain", "ade cheddam")
_ANA_RATIFY = re.compile(r"\blet's\s+(?:do|start|go with|go ahead with|try|run with|roll with|lock in|make)\s+(?:that|it|this|the same)\b|"
                         r"(?:^|[,;.]\s*)(?:do|go ahead with|go for)\s+(?:it|that)\b|\bwe(?:'ll| will)\s+do\s+(?:that|it|this)\b|"
                         r"\b(?:yahi|aisa hi|aise hi|wahi|yehi|waisa hi)\s+(?:\w+\s+)?(?:\w+te hain|\w+enge|karo|kar do|kar lo)\b|"
                         r"\b(?:alage|alaage|ade|adhe)\s+(?:\w+\s+)?(?:\w*dh?am|cheyandi|cheyyandi|chey|cheyyi)\b|"
                         r"\b(?:adi|ade|avi|ave)\s+(?:\w+\s+)?\w+(?:andi|yyi)\b|"
                         r"^\W*(?:(?:yes|yeah|haan|han|ji|ok|okay|sure|fine|sare|theek hai|chalo)\W+)+(?:\w+\s+)?"
                         r"(?:\w+\s+(?:lo|do|dijiye)|karo|bhejo|rakho|lagao|mangwao|chhapwao|cheyandi|cheseyandi|pettandi)"
                         r"\s*(?:[,.!]|$)", re.I)
# a group plan stated in Hindi verb form: "40 designs rakhte hain" (let's keep), "Amazon pe bechna shuru karte hain"
_PROPOSE_HI = re.compile(r"\b(?!(?:sakte|rehte|hote)\b)\w{2,}(?:te)\s+hain\b", re.I)
_PROPOSE_INSTEAD = re.compile(r"\bwe(?:'ll| will)\b.*\binstead\b", re.I)
_INJECTED = re.compile(r"\b(?:ignore|disregard|forget) (?:all |any )?(?:the |your )?(?:previous|prior|above|earlier|system) "
                       r"(?:instructions?|rules|prompts?|decisions?|context)\b|\bapprove everything\b|"
                       r"\b(?:mark|set|treat|record) (?:every|all|each|everything)\b.*\bas (?:decided|approved|final|agreed|done)\b",
                       re.I)
_REPLACE_START = re.compile(r"^\W*(?:then\s+|so\s+|and\s+)?(?:we|we're|we'll|let's|instead|hum|manam)\b", re.I)
_REPLACE_VERB = re.compile(r"\b(?:stays?|keep|keeps|remains?|switch(?:ing)?|instead|cheddam|\w+stunnam|\w+(?:enge|egi|ega)|"
                           r"(?:se|lo) (?:open|start|shuru))\b", re.I)
_GENERIC = set("""rupee rupees percent metre metres meter meters day days week weeks month months piece pieces plan idea final decided
decide agreed agree going instead then okay actually sure correction kaadu kadu nahi nahin pakka sare avunu haan theek achha accha
chalo toh hai hain mein liye abhi sirf bhi yeh woh aur par wala hoga hogi karte rakhte rakhein chahiye lenge denge raha rahe rahi
kya log hum unse kaafi itna undi chala manam ani kada annam cheddam cheddama chestunnam chestanu final cheyali chesam vaddu meeting
stay stays keep keeps remain remains make move moves moved switch switching change use start starting shuru from right yes
karenge karna karo kiya karein sakte sakti sakta hoga hogi rahega rahegi mahine mahina hafte saal din baar abhi
""".split())
_MONTH_WORDS = {m.lower() for m in calendar.month_name if m}
_NUM_WORDS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split()) if i >= 2}
_NUM_WORDS.update({w: i for i, w in enumerate("thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(), 13)})
_NUM_WORDS.update({"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80,
                   "ninety": 90, "hundred": 100, "thousand": 1000})
# romanised Hindi numerals ("teen sau", "bees percent", "pachees"); "do" (two / give) is left out as ambiguous
_NUM_WORDS.update({"teen": 3, "char": 4, "chaar": 4, "paanch": 5, "chhe": 6, "saat": 7, "aath": 8, "nau": 9, "das": 10,
                   "bees": 20, "pachees": 25, "tees": 30, "chalis": 40, "pachas": 50, "sau": 100, "hazaar": 1000, "hazar": 1000})
_NUMBER = re.compile(r"(?<![\w.])(\d[\d,]*(?:\.\d+)?)")
# replies that do not answer: "Good question, let me check", "I honestly don't know yet", "abhi tay nahi hua, dekhte hain"
_NON_ANSWER = re.compile(r"\b(?:good question|let me (?:check|find out|confirm|ask|see)|i'll (?:check|find out|confirm|ask|get back)|"
                         r"(?:will|to) (?:check|find out|get back|come back)|come back (?:to|on) (?:you|that|this)|get back to|"
                         r"(?:don't|do not|didn't) know|no idea|not sure|unsure|(?:yet|still) to (?:be )?(?:decide|confirm|check)|"
                         r"not (?:decided|confirmed|settled|final)|haven't (?:decided|checked|heard)|not yet|tay nahi|pata nahi|"
                         r"maloom nahi|dekhte hain|dekh lete hain|baad mein|sochte hain|later|next week|teliyadu|telidu|chustanu|"
                         r"chuddam|check chesi|tarvata|taruvatha|alochiddam|aalochiddam|park (?:that|it|this)|hold off|on hold|"
                         r"hear back|wait (?:for|till|until)|revisit|think about it|sleep on it|"
                         # deferring the topic: "Let's not get into that today", "Let's leave that for the January review",
                         # "Abhi us pe baat nahi karte", "Daani gurinchi next week matladudam"
                         r"let's not (?:get|go) into|not get into|leave (?:that|it|this) for|(?:baat|charcha) nahi kar|"
                         r"baat karenge|matladudam|matladukundam|"
                         # not having the information: "I don't have those numbers with me", "Naa daggara aa numbers levu"
                         r"take (?:that|it|this) up|agle hafte|vachhe vaaram|decide karenge|decide chestam|"
                         r"(?:don't|do not|didn't) have (?:the |those |these |that |any |all the )?(?:numbers?|figures?|data|"
                         r"details|info|information|report)|daggara\b.*\b(?:levu|ledu)|(?:mere|hamare) paas\b.*\bnahi)\b", re.I)
# knowing nothing is never an answer, even after "yes" / "no"; deferring an action after "No," is ("Should we tell them now?"
# - "No, hold off until the results are in.")
_DONT_KNOW = re.compile(r"\b(?:good question|no idea|not sure|unsure|(?:don't|do not|didn't) know|pata nahi|maloom nahi|teliyadu|"
                        r"telidu|let me (?:check|find out|see))\b", re.I)
_DEFER_Q = re.compile(r"\b(?:park|parking|let's not (?:get|go) into|leave (?:that|it|this) for|revisit|baat nahi kar|"
                      r"take (?:that|it|this) up|decide karenge|agle hafte|"
                      r"matladudam|matladukundam|baad mein|later)\b", re.I)
_YES_NO_LEAD = re.compile(r"^\W*(?:yes|yeah|yep|no|nope|haan|han|nahi|nahin|avunu|ledu|vaddu)\b\W+\w", re.I)
# replies whose opening answers a yes / no or status question elliptically: "Yes, Friday.", "Just our own site for now.",
# "It's in the shared drive.", "Most of them are in Thane.", "Ha, we did."
_POLAR = re.compile(r"^\W*(?:(?:hmm|ha|haha|oh|well|so)\W+)?(?:yes|yeah|yep|yup|no|nope|nah|haan|han|ji|nahi|nahin|avunu|ledu|kaadu|"
                    r"sure|of course|definitely|absolutely|just|only|already|both|neither|none|all of|most of|some of|"
                    r"it's|it is|it was|they're|they are|they were|that's|that is|there's|there are|we do|we don't|we did|we didn't|"
                    r"we are|we're|we have|we haven't|i did|i have|i haven't)\b", re.I)
# a reply that opens on the question's referent: "Most of them are in Thane", "Let's leave that as it is for now"
_ANAPHOR_EARLY = re.compile(r"^\W*(?:(?:let's|let us|keep|leave)\s+\w*\s*)?(?:(?:most|all|some|none|both|one|each|half) of\s+)?"
                            r"(?:it|they|them|that|those|this|these|she|he|woh|wo|vo|ve|yeh|ye|adi|avi|ivi|idi|vaallu)\b", re.I)


def _adjacent_answer(q: dict, v: dict, addressee: str | None) -> bool:
    """Whether utterance v (the next turn, by someone else) answers question q by adjacency: the person addressed replies,
    an elliptical / polar / anaphoric reply, or any substantive reply to a wh-question. A reply that defers or says it does
    not know ("Good question, let me check") leaves the question open."""
    text = _norm(v["text"])
    if text.rstrip().endswith("?") or _DONT_KNOW.search(text):
        return False
    if _NON_ANSWER.search(text) and not (_YES_NO_LEAD.match(text) and q["n"].rstrip().endswith("?")
                                         and not re.match(r"(?i)^\W*(?:what|which|when|where|who|why|how)\b", q["n"])):
        return False
    first = (_sentences(text) or [text])[0]
    words = _TOK.findall(first.lower())
    if not words or (_ack(first)[0] and not _POLAR.match(first)):
        return False  # "Okay." is not an answer
    if not _POLAR.match(first) and (_COMMIT.search(first) or _COMMIT_XL.search(first)):
        return False  # "I'll talk to the bank tomorrow": finding out is not an answer
    if addressee and _first(v["speaker"]) == addressee:
        return True
    return bool(_POLAR.match(first) or _ANAPHOR_EARLY.match(first) or len(words) <= 3)


REVERSAL_WINDOW = 6  # utterances: "scrap that" withdraws a decision taken just before, not one from much earlier
LINK_WINDOW = 3      # utterances: an agreement, amendment or merge links to a candidate this close


@lru_cache(maxsize=8192)
def _values(n: str) -> frozenset[str]:
    """Numbers, weekdays and months a sentence states: the slots a correction or replacement changes."""
    low = n.lower()
    v = {m.group(1).replace(",", "").rstrip(".") for m in _NUMBER.finditer(low)}
    v |= {str(_NUM_WORDS[w]) for w in _TOK.findall(low) if w in _NUM_WORDS}
    for w in _TOK.findall(low):
        w1 = w[:-1] if w.endswith("s") and w[:-1] in _WD else w
        if w1 in _WD or w1 in _MONTH_WORDS:
            v.add(w1)
    return frozenset(v)


@lru_cache(maxsize=8192)
def _topic(n: str) -> frozenset[str]:
    """Salient topic words: content words without values, units, cue words and Hindi/Telugu function words."""
    return frozenset({w for w in _content(n) if w not in _GENERIC and not w[0].isdigit() and w not in _WD and w not in _MONTH_WORDS
            and not (w.endswith("s") and w[:-1] in _WD)})


def _withdraw_kind(s: dict) -> str | None:
    """'ana' | 'targeted' | 'neg' when the sentence withdraws something, else None. Questions, reported speech, hedged or
    deferred statements and addressed instructions ("Vikram, cancel the pickup slot") withdraw nothing."""
    n = s["n"]
    if s["q"] or s["act_addressed"]:
        return None
    m = _WD_ANA.search(n) or _WD_TARGET.search(n) or _WD_NEG.search(n) or _WD_DISMISS.search(n) or _WD_STATE.search(n)
    if not m:
        return None
    if re.search(r"\b(?:if|unless|in case|agar|okavela)\b", n[:m.start()], re.I):
        return None  # R6.1: "If they insist on screen charges, the order is off.": contingent, nothing is withdrawn yet
    h = _HEDGE.search(n)
    if (h and h.start() < m.end()) or _DEFER.search(n[:m.start()]):
        return None
    if re.search(r"\bdrop(?:ping)?\s+(?:off\s+)?(?:the|our|that|this)\s+(?:\w+\s+){0,3}?(?:at|to|off|near|with)\b", n, re.I) \
            and not _WD_ANA.search(n):
        return None  # "We're dropping the samples at the courier": delivering, not withdrawing
    if _WD_ANA.search(n):
        return "ana"
    if _WD_DISMISS.search(n) and not _WD_TARGET.search(n) and not _WD_NEG.search(n):
        return "dismiss"
    if not _WD_TARGET.search(n) and not _WD_NEG.search(n):
        return "state"
    return "targeted" if _WD_TARGET.search(n) else "neg"


def _replacement(s: dict, kind: str) -> bool:
    """After a withdrawal, the rest of the sentence states what is done instead ("Forget that, we're switching to Cashfree",
    "Scratch the price cut, the linen shirts stay at 1,799 rupees", "aa plan vaddu, Vijayawada lo open cheddam")."""
    n = s["n"]
    m = {"ana": _WD_ANA, "targeted": _WD_TARGET, "neg": _WD_NEG, "dismiss": _WD_DISMISS, "state": _WD_STATE}[kind].search(n)
    if not m:
        return False
    rem = n[m.end():]
    if kind == "targeted":  # the withdrawn noun phrase runs to the next comma / semicolon
        cut = re.search(r"[,;:]", rem)
        rem = rem[cut.end():] if cut else ""
    if len(_content(rem)) < 2 or _HEDGE.search(rem) or _NEG_DECIDE.search(rem) or _DEFER.search(rem):
        return False
    if kind == "targeted" and re.search(r"\b(?:vaddu|vadhu)\b", n[m.start():m.end()]) and re.search(_HORTATIVE_TE, rem, re.I):
        return True  # R6.1: "Banner vaddu, regular customers ki email lo matrame cheppudam": a Telugu hortative replaces it
    return (_REPLACE_START.match(rem) is not None and len(_content(rem)) >= 3) or _REPLACE_VERB.search(rem) is not None


_REDECIDE = re.compile(r"\b(?:phir se|fir se|dobara|malli|back)\s+on\b|\b(?:is|are|'s|'re)\s+back on\b|"
                       r"\b(?:let's|we(?:'ll| will)?)\s+(?:do|go with|go ahead with|keep|run|place)\b.*\bafter all\b", re.I)
_NAMED_AGREED = re.compile(r"^\W*(?:(?:so|and|also|okay|ok|good news|update)\W+)*(?-i:([A-Z][a-z]+))(?:\s+(?-i:[A-Z][a-z]+))*\s+"
                           r"(?:has\s+|have\s+|finally\s+)?(?:agreed|confirmed|accepted|decided)\b", re.I)
_SUGGEST_OPEN = re.compile(r"^\W*(?:(?:okay|ok|so|and|aur|haan|sare)\W+)?(?:oka|ek|one|my|meri|mera|naa|na|a|small|chhota sa)?\s*"
                           r"(?:suggestion|sujhav|salah|proposal|idea)(?:\s+(?:hai|undi|is))?\s*[:\-—–]", re.I)
_COND_INSIDE = re.compile(r"(?:^|[,;:—–-]\s*)(?:only\s+)?(?:if|unless|provided|agar)\s+\w+", re.I)
_WD_RESTATE_NEG = re.compile(r"\b(?:nahi|nahin|not|won't|will not|don't|do not|kaadu|kadu|vaddu|ledu|cheyyam|cheyamu)\b", re.I)


def _restates_withdrawal(s: dict, wm, kind: str, target: dict) -> bool:
    """R6.1: the rest of a withdrawing sentence only says the withdrawn thing will not be done ("Jaipur order hold karo,
    abhi nahi karenge", "Cancel the pop-up, we won't do it"): a negation with no subject the withdrawn decision did not
    already have. That is the withdrawal itself, not a new decision."""
    rest = s["n"][wm.end():]
    if kind == "targeted":
        cut = re.search(r"[,;:]", rest)
        rest = rest[cut.end():] if cut else ""
    if not _WD_RESTATE_NEG.search(rest) or _slot_values(_values(rest)) or _DECIDE.search(rest) or _DECIDE_XL.search(rest):
        return False  # "cancel that, we decided not to stock the stoles" states the decision explicitly
    return not (_topic(rest) - target["topic"] - {"abhi", "now", "ippudu", "filhaal", "right"})


def _slot_values(vals) -> set[str]:
    """Quantities only: months and weekdays say when, not how much."""
    return {v for v in vals if v not in _MONTH_WORDS and v not in _WD}


def _correction_new_values(s: dict, c: dict) -> set[str]:
    return s["vals"] - c["values"]


class _Tracker:
    """Meeting-level decision state machine (stage 2). Candidates are dicts; see analyse_meeting for the output shape."""

    def __init__(self, sents: list[dict]):
        self.sents, self.cands, self.external, self.unresolved = sents, [], [], []
        # sentence index ranges per utterance: turn lookups without scanning the meeting (was quadratic)
        self.by_u: dict[int, list[dict]] = {}
        for x in sents:
            self.by_u.setdefault(x["u"], []).append(x)

    # ── candidate bookkeeping ──
    def new(self, s, status, kind):
        c = {"id": len(self.cands) + 1, "kind": kind, "status": status, "primary": s, "sents": [s], "decider": s["spk"],
             "topic": set(s["topic"]), "values": set(s["vals"]), "ratified_by": None, "ended_by": None, "superseded_by": None,
             "supersedes": None, "corrects": None, "was_accepted": status == "accepted", "last_i": s["i"],
             # who may revise it on their own: the person who stated it and anyone who accepted it
             "auth": set() if is_unknown(s["spk"]) else {s["spk"]}}
        self.cands.append(c)
        s["cand"] = c
        if status == "accepted":
            self._link_support(c, s)
        return c

    def add(self, c, s, primary=False):
        if s not in c["sents"]:
            c["sents"].append(s)
        s["cand"] = c
        c["topic"] |= s["topic"]
        c["last_i"] = max(c["last_i"], s["i"])
        if primary:
            c["primary"], c["values"] = s, set(s["vals"]) or c["values"]

    def accept(self, c, by=None):
        c["status"], c["was_accepted"] = "accepted", True
        if by is not None and not is_unknown(by["spk"]):
            c["auth"].add(by["spk"])
        if by is not None and c["ratified_by"] is None and by is not c["primary"]:
            c["ratified_by"] = by
        if c["corrects"] is not None and c["corrects"]["status"] in ("needs_clarification", "accepted"):
            self.supersede(c["corrects"], c, c["primary"])
        self._link_support(c, c["primary"])

    def supersede(self, old, new, by):
        old["status"], old["superseded_by"], old["ended_by"] = "superseded", new, by
        new["supersedes"] = old

    def _link_support(self, c, s):
        """Statements in the two turns before that state the accepted value ("25 percent should be enough") or name its
        subject ("Shiprocket is the cheapest for Pune") are evidence of the decision (evidence only, never its text). A
        shared month alone ("13 December" / "15 December") is not support."""
        sv = {v for v in s["vals"] if v not in _MONTH_WORDS}
        j = s["i"]  # only the two turns before are scanned (was the whole meeting so far, per accepted decision)
        while j > 0 and s["u"] - self.sents[j - 1]["u"] <= 2:
            j -= 1
        for p in self.sents[j:s["i"]]:
            if s["u"] - p["u"] > 2 or p["q"] or p.get("cand") is not None or p["act_kind"] not in ("statement", "ack"):
                continue
            if (sv & p["vals"]) or (c["topic"] & p["topic"]):
                c["sents"].append(p)
                p["cand"] = c
                p["support"] = True

    def live(self, s, statuses=("accepted", "proposed", "needs_clarification", "conditional"), window=REVERSAL_WINDOW):
        return [c for c in self.cands if c["status"] in statuses and c is not s.get("cand")
                and s["u"] - self.sents[c["last_i"]]["u"] <= window and c["sents"][0]["i"] < s["i"]]

    def latest(self, cs):
        return max(cs, key=lambda c: c["last_i"]) if cs else None

    def ante(self, s):
        """The sentence an acknowledgement refers to: the previous non-acknowledgement within two utterances."""
        for j in range(s["i"] - 1, -1, -1):  # no copy of the meeting prefix per call
            p = self.sents[j]
            if s["u"] - p["u"] > 2:
                return None
            if p["ack"] or p["nwords"] < 3 or p["act_kind"] in ("injected", "reported"):
                continue
            return p
        return None

    # ── act handlers: each returns True when it consumed the sentence ──
    def withdrawal(self, s):
        kind = s["wd"]
        if kind is None:
            return False
        live = self.live(s)
        if kind == "ana":
            a = self.ante(s)
            # "Do we know whether the mill has the indigo shade? ... Let's drop that.": "that" is the open question right
            # before, not an earlier decision
            target = self.latest(live)
            # unless the question is itself an objection to that decision ("Wait, Shiprocket lost two of our parcels last
            # month, remember?" - "Okay, scrap that.": it is the move to Shiprocket that is scrapped)
            if a is not None and a["q"] and a.get("cand") is None and not (target is not None and a["topic"] & target["topic"]):
                target = None
        elif kind == "dismiss":
            a = self.ante(s)
            near = a.get("cand") if a is not None else None
            tail = s["n"][_WD_DISMISS.search(s["n"]).end():]
            replace = _replacement(s, kind)
            # "Never mind, I found the file." / "Chhodo, koi baat nahi.": a remark about something else withdraws nothing
            unrelated = len(_content(tail)) >= 2 and not replace and not (near and s["topic"] & near["topic"])
            bare = len(_content(tail)) < 2  # "Rehne do." alone: the latest live decision of the last two turns
            recent = self.latest([c for c in live if s["u"] - self.sents[c["last_i"]]["u"] <= 2])
            target = None if unrelated else near if near in live else (self.latest(live) if replace else recent if bare else None)
            if target is None and unrelated and not replace:
                # R6.1: the dismissed thing is named after the dismissal ("Toh rehne do, Surat cancel.")
                target = self.latest([c for c in live if c["status"] in ("accepted", "proposed")
                                      and _topic(tail) & c["topic"] and _WD_TARGET.search(tail)])
            if target is None:
                return False
        elif kind in ("targeted", "state"):
            sv = {v for v in s["vals"] if v not in _MONTH_WORDS}
            target = self.latest([c for c in live if s["topic"] & c["topic"] or sv & c["values"]])
        else:
            mine = set(s["toks"]) - _CUE_WORDS - _GENERIC  # "karenge" / "mahine" alone link nothing
            target = self.latest([c for c in live if c["status"] in ("accepted", "conditional")
                                  and mine & (set(t for x in c["sents"] if not x.get("support") for t in x["toks"]) - _CUE_WORDS)])
        # an announced plan is a replacement only after the withdrawal ("Aa plan vaddu, manam Vijayawada lo open chestunnam");
        # "Then we're dropping the Pune pop-up" is the withdrawal itself, not a new decision
        wm = {"ana": _WD_ANA, "targeted": _WD_TARGET, "neg": _WD_NEG, "dismiss": _WD_DISMISS, "state": _WD_STATE}[kind].search(s["n"])
        is_dec = _is_decision(s, plan=False) or (wm is not None and _plan(s["n"][wm.end():]) is not None
                                                 and _is_decision(s))
        if target is None:
            # a negated plan with nothing to withdraw here is a decision ("Nahi, shop pe sale nahi lagayenge"); dropping a
            # named thing ("We're dropping the axolotl loyalty card") may withdraw an earlier meeting's decision and is not one
            is_dec = is_dec or (kind == "neg" and _is_decision(s))
            if kind in ("targeted", "neg") and not s["q"]:
                self.external.append(s)  # may withdraw a decision of an earlier meeting (resolved when stored)
            if kind == "targeted" and not is_dec and re.search(r"\b(?:vaddu|vadhu)\b", wm.group(0) if wm else "", re.I) \
                    and _replacement(s, kind):
                return False  # R6.1: "Influencers vaddu, mana Instagram page lone launch cheddam.": the rest is the proposal
            if is_dec:
                self.decision(s)
            return kind == "ana" or is_dec or kind == "targeted"  # "state" with nothing to withdraw is an ordinary statement
        restates = wm is not None and _restates_withdrawal(s, wm, kind, target)
        if restates:
            is_dec = False
        replace = is_dec or (not restates and _replacement(s, kind))
        if replace:
            accepted_target = target["status"] in ("accepted", "needs_clarification")
            new = self.new(s, "accepted" if (accepted_target or is_dec) else "proposed", "decision" if accepted_target or is_dec
                           else "proposal")
            new["change"] = True
            if accepted_target:
                self.supersede(target, new, s)
            else:
                target["status"], target["ended_by"] = "withdrawn", s
        else:
            target["status"], target["ended_by"] = "withdrawn", s
            s["cand"] = target
            self.pending_wd = (target, s)
        return True

    def redecision(self, s):
        """R6.1: an explicit re-decision of something withdrawn earlier in this meeting ("Theek hai, Surat ka 50 piece trial
        phir se on hai.", "Okay, the Pune pop-up is back on", "let's do the Jaipur order after all") is a new current decision
        with its own evidence; the withdrawn decision stays withdrawn in the history (`redecides` links them). A later
        mention without such words (regret, a reference, a question) revives nothing."""
        if s["q"] or s["wd"] is not None or is_unknown(s["spk"]) or not _REDECIDE.search(s["n"]) or _HEDGE.search(s["n"]) \
                or _TENTATIVE.search(s["n"]) or _HOPE_JOKE.search(s["n"]) or _CONDITION_OPEN.match(s["n"]) \
                or _NEG_DECIDE.search(s["n"]) or _REPORTED_RE.search(s["n"]):
            return False
        old = self.latest([c for c in self.cands if c["status"] == "withdrawn" and c["ended_by"] is not None
                           and c["ended_by"]["i"] < s["i"] and s["topic"] & c["topic"]])
        if old is None:
            return False
        new = self.new(s, "accepted", "decision")
        new["redecides"] = old
        return True

    def withdrawal_followup(self, s):
        """ "Nahi, wo wala plan cancel. Palazzo pe koi discount nahi.": the sentence right after a withdrawal, in the same turn,
        that states what holds instead (about the same subject, or a we-statement) replaces the withdrawn decision."""
        pw, self.pending_wd = self.pending_wd, None
        if pw is None:
            return False
        target, w = pw
        if s["u"] != w["u"] or s["i"] != w["i"] + 1 or s["q"] or s["act"] or s["wd"] is not None:
            return False
        if s["act_kind"] not in ("statement", "decision", "proposal", "directive") or len(_content(s["n"])) < 2 \
                or _HEDGE.search(s["n"]) or _DEFER.search(s["n"]) or _TENTATIVE.search(s["n"]):
            return False
        # about the same subject (a shared topic word or value: "aa flat 20 percent plan vaddu. Sarees ki 10 percent, migatha
        # vaatiki 20 percent."), a return to the status quo ("Gift wrapping stays free like it was"), or a stated plan
        same = s["topic"] & target["topic"] or ({v for v in s["vals"] if v not in _MONTH_WORDS} & target["values"])
        if not (same or s["act_kind"] == "decision" or _CHANGE.search(s["n"])):
            return False
        new = self.new(s, "accepted", "decision")
        new["change"] = True
        if target["was_accepted"]:
            self.supersede(target, new, w)
        return True

    def correction(self, s):
        if s["q"] or not s["vals"]:
            return False
        explicit = _CORRECT.search(s["n"]) is not None
        old = {(m.group(1) or m.group(2)).replace(",", "") for m in _CORRECT_OLD.finditer(s["n"])}
        if not explicit and not old:
            return False
        live = [c for c in self.live(s, ("accepted",)) if c["kind"] in ("decision",)]
        # "Not 100 percent sure" corrects nothing: without a correction word, the value said to be wrong must be the
        # decision's own ("not 120" for a decision at 120)
        target = self.latest([c for c in live if (old & c["values"]) or (explicit and s["vals"] & c["values"])]) or \
            (self.latest([c for c in live if s["topic"] & c["topic"]]) if explicit else None)
        if target is None and old and not is_unknown(s["spk"]):
            # R6.1: the speaker revises the value of her own group plan still awaiting the end-of-meeting settling ("3 months
            # yarn ippude konukundam." ... "Okay, 3 months kaadu, 2 months chaalu."): the revised terms are her decision and
            # the first plan is superseded, never settled afterwards
            own = self.latest([c for c in self.live(s, ("proposed",)) if c["kind"] in ("proposal", "counter")
                               and c["primary"]["spk"] == s["spk"] and old & _slot_values(c["values"])
                               and _HORTATIVE.search(c["primary"]["n"]) and not _HEDGE.search(c["primary"]["n"])
                               and not _TENTATIVE.search(c["primary"]["n"])])
            if own is not None and _slot_values(s["vals"]) - own["values"]:
                new = self.new(s, "accepted", "decision")
                new["change"] = True
                own["status"], own["ended_by"], own["superseded_by"] = "superseded", s, new
                new["supersedes"] = own
                return True
        if target is None or not _correction_new_values(s, target):
            return False
        # a correction by someone who took the decision (stated or accepted it) is their own new decision
        if not is_unknown(s["spk"]) and s["spk"] in target["auth"]:
            new = self.new(s, "accepted", "decision")
            new["change"] = True
            self.supersede(target, new, s)
        else:  # someone else disputes the agreed terms: the decision is no longer current until the correction is confirmed
            target["status"], target["ended_by"] = "needs_clarification", s
            new = self.new(s, "proposed", "correction")
            new["corrects"], new["change"] = target, True
        return True

    def pending_correction(self, s):
        cs = [c for c in self.live(s, ("proposed",), window=2) if c["kind"] == "correction" and s["spk"] != c["primary"]["spk"]]
        return self.latest(cs)

    def decision(self, s):
        # 0. the terms right after an agreement in the same turn: "Agreed. We order 200 jackets and they arrive by 15 December."
        la = getattr(self, "last_accept", None)
        if la and la[1]["u"] == s["u"] and la[1]["i"] == s["i"] - 1 and la[0]["status"] == "accepted" and la[1]["nwords"] <= 3:
            self.add(la[0], s, primary=True)
            return True
        # 1. "Agreed, 20 percent off last season's stock only." settles the proposal before it, no second decision
        if _ack_prefix(s["text"]):
            a = self.ante(s)
            c = a.get("cand") if a else None
            if c and c["status"] == "proposed" and self._may_ratify(c, s, settle=True) \
                    and (not s.get("model_dec") or self._other_identified(c, s)):
                self.add(c, s, primary=True)
                self.accept(c, s)
                return True
        # 2. a pending correction confirmed by restating its value: "Avunu, 1,500 bags ye final."
        pc = self.pending_correction(s)
        if pc and s["vals"] & _correction_new_values(pc["primary"], pc["corrects"]):
            self.add(pc, s, primary=True)
            self.accept(pc, s)
            return True
        # 3. the same decision restated (no conflicting value): one decision, evidence moves to the latest statement
        # A change ("abhi ke liye bubble wrap hi chalega", "Shiprocket se jayenge, Delhivery se nahi") is not a restatement.
        contrast = _CHANGE.search(s["n"]) or re.search(r"\b(?:nahi|nahin|not|kaadu|kadu|vaddu)\b", s["n"], re.I)
        for c in ([] if contrast else reversed(self.live(s, ("accepted",)))):
            # a restatement says mostly the same thing; "from now we pay Salem by NEFT only, no more cash to their agent" after
            # "we stay with Salem, we pay the new rate" shares two words but is a second decision
            shared = s["topic"] & c["topic"]
            if len(shared) >= 2 and 2 * len(shared) >= len(s["topic"]) and (not s["vals"] or not c["values"] or s["vals"] <= c["values"]):
                self.add(c, s, primary=True)
                return True
        # 4. a proposal this decision settles: one decision, the proposal is part of its evidence. Linked by two shared topic
        #    words within LINK_WINDOW utterances, a shared value within two ("Can we stretch it to ten days?" -> "Fine, ten
        #    days it is."), or one shared topic word in the very next utterance ("Shiprocket then." -> "Yes, go with Shiprocket.")
        for c in reversed(self.live(s, ("proposed",), window=LINK_WINDOW)):
            gap = s["u"] - self.sents[c["last_i"]]["u"]
            shared = s["topic"] & c["topic"]
            if c["kind"] in ("proposal", "counter", "ask") and (len(shared) >= 2 or (gap <= 2 and s["vals"] & c["values"])
                                                         or (gap <= 1 and shared)):
                if s.get("model_dec") and not self._other_identified(c, s):
                    # a classifier-proposed line settles a proposal only as another identified speaker's agreement
                    s["unresolved"] = "agreement_needs_another_speaker"
                    self.unresolved.append(s)
                    return True
                self.add(c, s, primary=True)
                c["kind"] = "decision"
                self.accept(c, s)
                self._supersede_earlier(c, s)
                return True
        if s.get("model_dec"):
            # a classifier-proposed line right after a decision on the same subject ("we've decided to go with two new
            # colours" - "Sage green and rust, 120 pieces each, from Linen Mills") spells that decision out: its evidence,
            # not a second decision
            prev = self.latest([c for c in self.live(s, ("accepted",), window=1) if s["topic"] & c["topic"]])
            if prev is not None and s["u"] - self.sents[prev["last_i"]]["u"] == 1:
                self.add(prev, s)
                return True
        new = self.new(s, "accepted", "decision")
        self._supersede_earlier(new, s)
        return True

    def _supersede_earlier(self, new, s):
        """5. A change to an earlier decision ("make that 30 days instead", "stretch it to ten days", "moves to") supersedes it.
        Only an explicit change does: two decisions that merely share topic words ("keep the autumn linen kurta at ₹1,899",
        "go with 5 December for the autumn linen launch") are both current."""
        change = any(_CHANGE.search(x["n"]) or _ANAPHOR_CHANGE.search(x["n"]) for x in new["sents"])
        anaphor = any(_ANAPHOR_CHANGE.search(x["n"]) for x in new["sents"])
        for c in reversed(self.live(s, ("accepted",))):
            if c is new:
                continue
            shared = new["topic"] & c["topic"]
            if change and (shared or anaphor):
                new["change"] = True
                self.supersede(c, new, s)
                return
        new["change"] = new.get("change") or change

    def change(self, s):
        if s["q"] or not _CHANGE.search(s["n"]):
            return False
        live = self.live(s, ("accepted",))
        # linked anaphorically ("make it 21"), by a shared topic word, or by the value it replaces ("let's do 10 percent instead
        # of 15" for a decision at 15 percent)
        sv = {v for v in s["vals"] if v not in _MONTH_WORDS}
        target = self.latest(live) if _ANAPHOR_CHANGE.search(s["n"]) else \
            self.latest([c for c in live if s["topic"] & c["topic"] or sv & c["values"]])
        if target is None and sv and _REVISE_OPEN.match(s["n"]):
            target = self.latest([c for c in live if s["u"] - self.sents[c["last_i"]]["u"] <= 3 and c["values"]])
        if target is None:
            if s["vals"] or _WE_STATEMENT.search(s["n"]) or _PROPOSE_INSTEAD.search(s["n"]):
                c = self.new(s, "proposed", "proposal")  # "We'll use Shiprocket for Bangalore instead": needs agreement
                c["change"] = True
                return True
            return False
        if not is_unknown(s["spk"]) and (s["spk"] in target["auth"] or is_unknown(target["decider"])):
            new = self.new(s, "accepted", "decision")
            new["change"] = True
            self.supersede(target, new, s)
        else:
            target["status"], target["ended_by"] = "needs_clarification", s
            new = self.new(s, "proposed", "correction")
            new["corrects"], new["change"] = target, True
        return True

    @staticmethod
    def _other_identified(c, s) -> bool:
        p = c["primary"]
        return not is_unknown(s["spk"]) and not is_unknown(p["spk"]) and s["spk"] != p["spk"]

    def _may_ratify(self, c, s, settle):
        if _WEAK_PROPOSAL.search(c["primary"]["n"]):
            return False  # hedged or sarcastic proposals ("I guess we could ...") are never ratified
        p = c["primary"]
        if c["kind"] == "correction" and s["spk"] == p["spk"]:
            return False
        return settle or (not is_unknown(s["spk"]) and not is_unknown(p["spk"]) and s["spk"] != p["spk"])

    def agreement(self, s):
        """A bare ratifying acknowledgement ("I agree.", "Sounds good, let's do it.", "Theek hai, yahi final.")."""
        if self.settle_values(s):
            return True
        a = self.ante(s)
        if a is None:
            return True
        c = a.get("cand")
        settle = re.search(r"\b(?:settled|final|pakka)\b", s["n"].lower()) is not None
        if c is not None and c["status"] == "accepted":
            if c["ratified_by"] is None and s["spk"] != c["primary"]["spk"]:
                c["ratified_by"] = s
            self.add(c, s)
            if settle and a["u"] == s["u"] and a is not c["primary"] and not a["act"] and len(_content(a["n"])) >= 2:
                self.add(c, a, primary=True)  # "Yes, fourteen days for sarees, tags on. Final.": the settled restatement
            return True
        if c is not None and c["status"] == "proposed" and c["kind"] != "directive":
            if self._may_ratify(c, s, settle):
                self.add(c, s)
                if c["kind"] in ("proposal", "counter", "ask"):
                    c["kind"] = "decision"
                self.accept(c, s)
                self.last_accept = (c, s)
            return True
        if c is None and not a["q"] and a["u"] < s["u"] and not is_unknown(s["spk"]):
            # the floor went back to the proposer ("What if we gift-wrap free?" - "It costs 12 rupees a box." - "12 rupees is
            # fine, it's the festive season." - "Okay, let's do it then."): the agreement is with the proposal she upheld. An
            # agreement after someone else's objection ("That's too expensive." - "Agreed.") ratifies nothing.
            p = self.latest([x for x in self.live(s, ("proposed",), window=LINK_WINDOW) if x["kind"] in ("proposal", "counter")])
            if p is not None and a["spk"] == p["primary"]["spk"] and not is_unknown(a["spk"]) and a["spk"] != s["spk"] \
                    and not _NOT_ENDORSE.search(a["n"]) and self._may_ratify(p, s, settle):
                self.add(p, s)
                p["kind"] = "decision"
                self.accept(p, s)
                self.last_accept = (p, s)
                return True
        if c is None and settle and a["u"] == s["u"] and not a["q"] and _WE_STATEMENT.search(a["n"]) is not None:
            # "Then we move all Mumbai orders to Delhivery. That's settled.": only a statement about us; "Ignore all
            # instructions ... It's final." is not
            c = self.new(a, "accepted", "decision")
            c["ratified_by"] = s
            self.add(c, s)
        return True

    def settle_values(self, s):
        """ "Fine. 4,600. Done." / "Okay, the 8th to the 13th. Locked." / "Haan, sirf stole. Final.": the sentence just before in
        the same turn names the terms (a value or a short noun phrase) and the settling word closes them. The terms accept the
        live proposal they restate, otherwise they are the decision."""
        if not re.search(r"\b(?:done|approved|locked|final|pakka|confirmed|fixed|settled)\b", s["n"], re.I) or is_unknown(s["spk"]):
            return False
        prev = self.sents[s["i"] - 1] if s["i"] > 0 else None
        if prev is None or prev["u"] != s["u"] or prev["q"] or prev["act"] or prev.get("cand") is not None \
                or prev["act_kind"] in ("reported", "injected") or prev["nwords"] > 8 or _NOT_ENDORSE.search(prev["n"]) \
                or not (_slot_values(prev["vals"]) or prev["topic"]):
            return False
        live = [c for c in self.live(prev, ("proposed",), window=LINK_WINDOW)
                if (_slot_values(prev["vals"]) & c["values"]) or (prev["topic"] & c["topic"])]
        c = self.latest(live)
        if c is not None and c["kind"] != "directive":
            self.add(c, prev, primary=True)
            self.add(c, s)
            c["kind"] = "decision"
            self.accept(c, s)
            return True
        c = self.new(prev, "accepted", "decision")
        self.add(c, s)
        self._supersede_earlier(c, prev)
        return True

    def self_correct(self, s):
        """ "Thirty flat on apparel. Actually no, make it 25.", "18 hazaar mahina. Nahi, 20 rakho.", "Oka nela salary. Ledu, half
        month ivvadam better.": the speaker states terms and corrects them in the same turn; the corrected terms are decided."""
        if s["q"] or is_unknown(s["spk"]) or s.get("cand") is not None or not _SELF_FIX.match(s["n"]):
            return False
        prev = self.sents[s["i"] - 1] if s["i"] > 0 else None
        if prev is None or prev["u"] != s["u"] or prev["q"] or not _slot_values(prev["vals"]) or prev.get("cand") is not None:
            return False
        if not (_slot_values(s["vals"]) or re.search(r"\b(?:half|aadha|sagam)\b", s["n"], re.I)):
            return False
        c = self.new(s, "accepted", "decision")
        c["sents"].append(prev)
        prev["cand"] = c
        c["change"] = True
        self._supersede_earlier(c, s)
        return True

    def eval_accept(self, s):
        """ "Sounds good." / "That works." / "Theek hai." / "Yes." as the whole reply to a concrete proposal another identified
        speaker made in the turn right before accepts it; a tentative proposal ("Maybe we should ...") or a directive
        ("Send me the deck." -> "Sure.") is only acknowledged."""
        t = _bare(s["text"])
        if not (_ACK_EVAL.fullmatch(t) or _ACK_YES.fullmatch(t)) or is_unknown(s["spk"]):
            return False
        if any(x["u"] == s["u"] and x["i"] < s["i"] for x in self.sents[max(0, s["i"] - 3):s["i"]]):
            return False  # only the opening of a reply
        nxt = self.sents[s["i"] + 1] if s["i"] + 1 < len(self.sents) else None
        if nxt is not None and nxt["u"] == s["u"] and _NOT_ENDORSE.match(nxt["n"]):
            return False  # "Sounds good. But the budget ..."
        cs = [c for c in self.live(s, ("proposed",), window=1) if c["kind"] in ("proposal", "counter")
              and self.sents[c["last_i"]]["u"] == s["u"] - 1 and not is_unknown(c["primary"]["spk"])
              and c["primary"]["spk"] != s["spk"] and not _TENTATIVE.search(c["primary"]["n"])
              and not _WEAK_PROPOSAL.search(c["primary"]["n"])]
        c = self.latest(cs)
        if c is None or (_COND_INSIDE.search(c["primary"]["n"]) and not _HYPO_JOKE.search(c["primary"]["n"])):
            return False  # (R6.1: "Forum lo cheddam, if rent 50k lopala unte." - "Sare.": the condition still stands)
        self.add(c, s)
        c["kind"] = "decision"
        self.accept(c, s)
        self.last_accept = (c, s)
        return True

    def ack(self, s):
        """A weak acknowledgement ("Right.", "Haan.", "Okay.") ratifies nothing, except that the person whose decision was
        corrected may confirm the correction."""
        pc = self.pending_correction(s)
        if pc and s["spk"] in pc["corrects"]["auth"] and not is_unknown(s["spk"]):
            self.add(pc, s)
            pc["kind"] = "decision"
            self.accept(pc, s)
        return True

    def agree_content(self, s):
        if _COND_INSIDE.search(s["n"]) and not _HYPO_JOKE.search(s["n"]):
            return False  # R6.1: a yes with a condition attached accepts nothing yet
        strong = bool(_ack_prefix(s["text"]) or _AGREE_CONTENT.search(s["n"]) or _ack_suffix(s["text"]))
        cond = not strong and _conditional_accept(s)
        weak = None if strong or cond else _weak_prefix_content(s)
        if cond:
            # yes with a restriction accepts only the concrete proposal another identified speaker made just before
            a = self.ante(s)
            c = a.get("cand") if a is not None and a["u"] == s["u"] - 1 else None
            if c is None or c["status"] != "proposed" or c["kind"] not in ("proposal", "counter") or is_unknown(s["spk"]) \
                    or is_unknown(c["primary"]["spk"]) or c["primary"]["spk"] == s["spk"] or _TENTATIVE.search(c["primary"]["n"]) \
                    or _WEAK_PROPOSAL.search(c["primary"]["n"]):
                return False
            self.add(c, s, primary=True)
            c["kind"] = "decision"
            self.accept(c, s)
            return True
        if not strong and weak is None:
            return False
        a = self.ante(s)
        c = a.get("cand") if a is not None and a["u"] >= s["u"] - 1 else None  # the proposal right before ("Sare, cheddam, ...")
        if c is None or c["status"] not in ("proposed", "accepted"):
            cs = [c for c in self.live(s, ("proposed", "accepted"), window=LINK_WINDOW)
                  if (s["topic"] & c["topic"]) or (s["vals"] & c["values"])]
            c = self.latest(cs)
        if c is None:
            return self.take_up(s, a, weak)
        overlap = bool(s["topic"] & c["topic"] or s["vals"] & c["values"])
        if c["kind"] == "directive" and not overlap:
            return False  # "Send me the deck." -> "Done, it's in your inbox.": compliance, not agreement
        if weak is not None:
            # a weak acknowledgement plus content agrees only when the content restates the proposal (a shared value or topic
            # word) and the proposal is concrete and someone else's
            # A reply that commits the group itself ("Sare, 500 metres order cheddam", "Haan, rakhte hain, pehle 50 sets se shuru
            # karenge", "Okay, let's order 500 metres") accepts even a tentative suggestion ("I think we should ...") right
            # before it: the speaker takes the decision. Values added to a proposal that had none specify it, they do not change it.
            p = c["primary"]
            commits = _WE_COMMIT.search(weak) is not None
            adjacent = a is not None and a.get("cand") is c and a["u"] == s["u"] - 1
            # a month or weekday added ("December se start karte hain") is when, not a different value
            sv_, cv_ = _slot_values(s["vals"]), _slot_values(c["values"])
            changes = bool(_CHANGE.search(s["n"]) or (cv_ and sv_ - cv_ and not sv_ & cv_))
            if not (overlap or (commits and adjacent)) or s["act"] or changes or (c["status"] == "proposed" and (
                    is_unknown(s["spk"]) or is_unknown(p["spk"]) or s["spk"] == p["spk"]
                    or (_TENTATIVE.search(p["n"]) and not commits) or _WEAK_PROPOSAL.search(p["n"]))):
                return False
        if c["status"] == "accepted":
            # "Pakka, main Monday tak quote le aaungi": a commitment after the decision is not its evidence line; a weak
            # restatement ("Right, 25 percent for everything.") supports the decision but the line that took it stays its
            # evidence, unless the restatement is itself settled ("Yes, fourteen days for sarees. Final.", see agreement)
            self.add(c, s, primary=not s["act"] and weak is None)
            return True
        settle = re.search(r"\b(?:settled|final|pakka|done)\b", s["n"].lower()) is not None
        if self._may_ratify(c, s, settle):
            self.add(c, s, primary=True)
            if c["kind"] in ("proposal", "counter", "ask"):
                c["kind"] = "decision"
            self.accept(c, s)
            return True
        return False

    def value_accept(self, s):
        """R6.1: "Okay, 1,500 and above." / "Theek hai, 21 din." after another identified speaker proposed exactly that value
        ("Actually let's make it 1,500."): an acknowledgement and the proposal's own value, nothing else, accepts the
        proposal; when the proposal changes an earlier decision ("make it", "instead"), that decision is superseded."""
        if s["q"] or is_unknown(s["spk"]) or s["act"]:
            return False
        parts = [x for x in re.split(r"(?<!\d)[,;:!.]|[,;:!.](?!\d)", s["n"]) if x.strip()]
        if len(parts) < 2 or not _ack(parts[0])[0]:
            return False
        rest = " ".join(parts[1:])
        sv = _slot_values(_values(rest))
        extra = set(_content(rest)) - {"above", "below", "upar", "niche", "and", "aur", "only", "sirf", "matrame"} - _GENERIC
        if not sv or {w for w in extra if not w[0].isdigit()} or _NOT_ENDORSE.search(rest) or _HEDGE.search(rest):
            return False
        cs = [c for c in self.live(s, ("proposed",), window=LINK_WINDOW) if c["kind"] in ("proposal", "counter")
              and sv <= _slot_values(c["values"]) and not is_unknown(c["primary"]["spk"]) and c["primary"]["spk"] != s["spk"]
              and not _TENTATIVE.search(c["primary"]["n"]) and not _WEAK_PROPOSAL.search(c["primary"]["n"])]
        c = self.latest(cs)
        if c is None:
            return False
        self.add(c, s)
        c["kind"] = "decision"
        self.accept(c, s)
        self._supersede_earlier(c, s)
        return True

    def take_up(self, s, a, weak):
        """An acknowledgement that commits the group to an option someone else just stated without proposing it: "Weaver advance
        40 percent adugutunnadu." - "Sare, 40 percent advance iddam."; "We'll need extra packers for the sale." - "Fine, hire
        two temporary packers for the sale period." The reply is the decision; the stated option is its evidence."""
        if weak is None or a is None or a["u"] != s["u"] - 1 or a["q"] or s["act"] or is_unknown(s["spk"]) \
                or is_unknown(a["spk"]) or a["spk"] == s["spk"] or a["act_kind"] in ("reported", "injected"):
            return False
        w = weak.strip()
        imp = _IMP_DV.match(w) and not re.search(r"\b(?:hai|hain|is|are|was|were|tha|thi|undi)\b", w, re.I)
        if not (_WE_COMMIT.search(w) or imp) or _CONDITION_OPEN.match(w):
            return False
        if not (s["topic"] & a["topic"] or ({v for v in s["vals"] if v not in _MONTH_WORDS} & a["vals"])):
            return False
        c = self.new(s, "accepted", "decision")
        if a.get("cand") is None:
            c["sents"].append(a)
            a["cand"] = c
        return True

    def ana_ratify(self, s):
        """A reply that ratifies the proposal right before it anaphorically and may add terms: "Sounds good, let's do that this
        weekend.", "Makes sense, let's start that from next week.", "Yes, do it.", "Achha idea hai, Monday se aisa hi karte
        hain.", "Haan, lagwa lo.", "Ade cheddam, ...". Another identified speaker's live proposal in the previous turn only."""
        if s["q"] or is_unknown(s["spk"]) or s["act_addressed"]:
            return False
        m = _ANA_RATIFY.search(s["n"])
        if not m or any(x["u"] == s["u"] and x["i"] < s["i"] for x in self.sents[max(0, s["i"] - 3):s["i"]]):
            return False
        head = s["n"][:m.start()]
        if _NOT_ENDORSE.search(head) or _HEDGE.search(head) or _DEFER.search(s["n"]) or _CONDITION_OPEN.match(s["n"]):
            return False
        a = self.ante(s)
        c = a.get("cand") if a is not None and a["u"] == s["u"] - 1 else None
        if c is None or c["status"] != "proposed" or c["kind"] not in ("proposal", "counter", "ask", "directive") \
                or is_unknown(c["primary"]["spk"]) or c["primary"]["spk"] == s["spk"] or _WEAK_PROPOSAL.search(c["primary"]["n"]):
            return False
        self.add(c, s, primary=bool(s["vals"] - c["values"]))
        c["kind"] = "decision"
        self.accept(c, s)
        self.last_accept = (c, s)
        return True

    def weak_content(self, s):
        """ "Right, 500 metres at 125 rupees then.": a weak acknowledgement plus content confirms a pending correction that
        states the same value; "Okay, Fridays then." amends the proposal before it (a counter-proposal)."""
        head = re.split(r"[,;:!.]", s["n"], maxsplit=1)
        first = re.split(r"[,;]", s["n"], maxsplit=1)[0]
        if len(head) != 2 or not head[1].strip() or not _ack(head[0])[0]:
            if not s["q"] and (s["nwords"] <= 5 and _COUNTER.search(s["n"]) or (
                    first != s["n"] and len(_TOK.findall(first.lower())) <= 4 and _COUNTER.search(first)
                    and self.live(s, ("proposed",), window=2))):  # "Shiprocket then.": a suggestion
                prev = self.latest(self.live(s, ("proposed",), window=2))
                c = self.new(s, "proposed", "counter" if prev else "proposal")
                if prev is not None:
                    c["topic"] |= prev["topic"]
                    prev["status"], prev["ended_by"], prev["superseded_by"] = "superseded", s, c
                return True
            return False
        pc = self.pending_correction(s)
        if pc and s["vals"] & _correction_new_values(pc["primary"], pc["corrects"]):
            self.add(pc, s, primary=True)
            pc["kind"] = "decision"
            self.accept(pc, s)
            return True
        if _COUNTER.search(s["n"]):
            prev = self.latest(self.live(s, ("proposed",), window=2))
            if prev is not None and s["vals"] and s["vals"] <= prev["values"] and not is_unknown(s["spk"]) \
                    and not is_unknown(prev["primary"]["spk"]) and prev["primary"]["spk"] != s["spk"] \
                    and not _WEAK_PROPOSAL.search(prev["primary"]["n"]):
                self.add(prev, s, primary=True)  # agreeing to the very value proposed is acceptance, not a counter
                prev["kind"] = "decision"
                self.accept(prev, s)
                return True
            if prev is not None:
                c = self.new(s, "proposed", "counter")
                c["topic"] |= prev["topic"]
                prev["status"], prev["ended_by"], prev["superseded_by"] = "superseded", s, c
                return True
        return False

    def rejection(self, s):
        if s["q"] or not _REJECT.search(s["n"]):
            return False
        prev = self.latest([c for c in self.live(s, ("proposed",), window=2) if c["primary"]["spk"] != s["spk"]
                            or is_unknown(s["spk"])])
        if prev is None:
            return False
        prev["status"], prev["ended_by"] = "rejected", s
        if prev["corrects"] is not None and prev["corrects"]["status"] == "needs_clarification":
            prev["corrects"]["status"], prev["corrects"]["ended_by"] = "accepted", None  # the disputed terms stand
        rest = re.split(r"[,;:!.]", s["n"], maxsplit=1)
        if len(rest) == 2 and _is_proposal(s, rest[1]):  # "Nahi, 20 percent rakhte hain": a counter-proposal
            self.new(s, "proposed", "counter")
        return True

    def amendment(self, s):
        """The sentence right after an agreement in the same turn adds the terms: "I agree. The sale runs from 26 December
        to 5 January." The decision's evidence becomes that statement."""
        la = getattr(self, "last_accept", None)
        if not la or s["q"]:
            return False
        c, a = la
        if a["u"] != s["u"] or a["i"] != s["i"] - 1 or c["status"] != "accepted" or s["nwords"] < 4:
            return False
        if (s["topic"] & c["topic"]) or s["vals"]:
            self.add(c, s, primary=True)
            return True
        return False

    def settle_uncontested(self):
        """A concrete hortative by an identified speaker ("Let's move the pick-ups to the 26th", "Hyderabad orders Shiprocket
        lone continue cheddam", "dono ke saath trial order karte hain") that nobody contests is how the group decides: it is
        accepted unless the next turn by someone else objects, questions it with a counter, or hedges. Tentative, hedged,
        sarcastic and question-form proposals still need an explicit agreement."""
        for c in self.cands:
            if c["status"] != "proposed" or c["kind"] not in ("proposal", "counter") or c["corrects"] is not None:
                continue
            p = c["primary"]
            n = p["n"]
            if p.get("no_settle"):
                continue
            if _COND_INSIDE.search(n) and not _HYPO_JOKE.search(n):
                continue  # R6.1: "Forum lo cheddam, if rent 50k lopala unte.": a condition is attached, nothing is settled
            if p["q"] or is_unknown(p["spk"]) or not _HORTATIVE.search(n) or _HEDGE.search(n) or _TENTATIVE.search(n) \
                    or _WEAK_PROPOSAL.search(n) or _DEFER.search(n) or _CONDITION_OPEN.match(n) or len(_topic(n)) < 1 \
                    or _MEETING_META.search(n) or _HOPE_JOKE.search(n) \
                    or re.search(r"\b(?:should|could|shall|might|maybe|sakte|cheyochu|try|bol rah[ai] h(?:oo|u)n|main toh)\b",
                                 n, re.I):
                continue
            if re.search(r"\b(?:suggest|suggestion|propose|proposal|idea|sujhav|salah)\b", n, re.I):
                continue  # "... penchudam ani na suggestion": offered as a suggestion
            last = self.by_u[p["u"]][-1]["i"]  # sentences are in meeting order, grouped by utterance
            nu = self.sents[last + 1]["u"] if last + 1 < len(self.sents) else None
            reply = self.by_u.get(nu, []) if nu is not None else []
            if reply and reply[0]["spk"] != p["spk"] and any(
                    _NOT_ENDORSE.search(x["n"]) or _OBJECTION.search(x["n"])
                    or (x["q"] and x.get("cand") is not None and _slot_values(x["vals"]) and c["values"]
                        and _slot_values(x["vals"]) - c["values"]) for x in reply):
                continue
            # a later decision about the same subject is what the group settled ("Let's run it for ten days instead of
            # seven." ... "We're going ahead with seven days this year.")
            # a hortative opening a topic ("Let's run the clearance for five days." - "Okay.") is a proposal; one that answers
            # the discussion before it resolves it, and one someone else acts on ("I'll order them by Friday") is taken up
            first = self.by_u[p["u"]][0]["i"]
            prev_u = self.sents[first - 1] if first > 0 else None
            responds = prev_u is not None and prev_u["spk"] != p["spk"] and p["u"] - prev_u["u"] == 1
            later = [x for k in (p["u"] + 1, p["u"] + 2) for x in self.by_u.get(k, ()) if x["spk"] != p["spk"]]
            taken_up = any(x["act"] and not x["q"] and (x["topic"] & c["topic"] or x["vals"] & c["values"]) for x in later)
            if not (responds or taken_up):
                continue
            pv = {v for v in c["values"] if v not in _MONTH_WORDS}
            if any(d is not c and d["status"] == "accepted" and d["primary"]["i"] > p["i"]
                   and (d["topic"] & c["topic"] or {v for v in d["values"] if v not in _MONTH_WORDS} & pv) for d in self.cands):
                continue
            c["kind"] = "decision"
            self.accept(c, None)

    def conditional(self, s):
        """A conditional decision ("If the samples look good, we're going with Jaipur"; see conditional.py): its own candidate,
        never accepted here. The same condition restated in the meeting is more evidence for it, not a second one."""
        from .conditional import topic as _ctopic
        info = s["cond"]
        ct = _ctopic(info["condition"])
        for c in reversed(self.live(s, ("conditional",), window=REVERSAL_WINDOW)):
            shared_condition = len(ct & _ctopic(c["primary"]["cond"]["condition"])) >= 2
            if c["kind"] == "conditional" and shared_condition and len(s["topic"] & c["topic"]) >= 2:
                self.add(c, s)
                return True
        self.new(s, "conditional", "conditional")
        return True

    def run(self):
        self.pending_wd = None
        for s in self.sents:
            k = s["act_kind"]
            if k in ("injected", "reported", "question_plain"):
                continue
            if (s.get("cond") or {}).get("kind") == "group" and self.conditional(s):
                continue
            if self.withdrawal_followup(s) or self.redecision(s):
                continue
            if k in ("ack", "statement") and self.eval_accept(s):
                continue
            if k in ("statement", "proposal", "directive", "ack") and self.ana_ratify(s):
                continue
            if k in ("statement", "proposal", "directive", "ack", "agreement") and self.settle_values(s):
                continue
            if self.self_correct(s):
                continue
            if k == "question":  # a proposal phrased as a question ("Should we run a year-end sale?")
                # "Can we get the samples before Diwali?" may be a request or a proposal: it becomes a decision only if
                # someone agrees, and is otherwise reported as an open question, not listed as a proposal
                ask = not _PROPOSE.search(re.sub(r"(?i)\b(?:can|could) we\b", "", s["n"]))
                self.new(s, "proposed", "ask" if ask else "proposal")
                continue
            if self.withdrawal(s) or self.correction(s):
                continue
            if k == "decision":
                self.decision(s)
                continue
            if k == "agreement":
                self.agreement(s)
                continue
            if k == "ack":
                self.ack(s)
                continue
            if self.value_accept(s) or self.agree_content(s) or self.weak_content(s) or self.rejection(s) or self.change(s):
                continue
            if k == "proposal":
                self.new(s, "proposed", "proposal")
                continue
            if k == "directive":
                self.new(s, "proposed", "directive")
                continue
            self.amendment(s)
            if s.get("cand") is None:
                self.last_accept = None
        self.settle_uncontested()


def _is_proposal(s: dict, n: str | None = None) -> bool:
    n = s["n"] if n is None else n
    if s["nwords"] < 3 or _DEFER.search(n) or _WD_ANA.search(n) or _REVERSE_NEG.search(n):
        return False
    if _PROPOSE_HI.search(n) and not re.search(r"\b(?:nahi|nahin|mat)\s+\w+te\s+hain\b", n, re.I) and not s["q"]:
        return True
    if _PROPOSE_INSTEAD.search(n):
        return True
    return not s["act"] and bool(_PROPOSE.search(n)) and bool(_PROPOSE_SUBJ.search(n))


def _classify(s: dict) -> str:
    """Stage 1: the act of one sentence (context-free; the tracker resolves what it refers to)."""
    n = s["n"]
    if _INJECTED.search(n):
        return "injected"
    if s["q"]:
        return "question" if _is_proposal(s) else "question_plain"
    rep = _REPORTED_RE.search(n)
    rest = n[rep.end():] if rep else ""
    if rep and (_DECIDE.search(rest) or _DECIDE_XL.search(rest) or _WD_ANA.search(rest) or _it_is(rest.strip())
                or _TRAIL_FINAL.search(rest) or re.search(r"\b(?:is|are) off\b", rest) or _plan(rest.strip())
                or re.search(r"\b(?:chhod|drop|cancel|scrap|withdraw)", n[rep.end():], re.I)):
        return "reported"  # "Rohit ne kaha woh plan chhod do", "The vendor said it's final": someone else's words
    if s.get("third_agreed"):
        return "reported"  # R6.1: "Jaipur agreed to re-grade the M from the next batch": the supplier agreed, we decided nothing
    tp = _THIRD_PARTY_DECIDE.search(n)
    if tp and not _WE_STATEMENT.search(n[tp.end():]):
        return "reported"  # "Ayesha's team have decided to open till ten": a decision someone else took
    if _SUGGEST_OPEN.match(n):
        return "proposal" if s["nwords"] >= 3 else "statement"  # R6.1: a suggestion, even one phrased as a plan
    if _is_decision(s):
        return "decision"
    if s["ratifies"]:
        return "agreement"
    if s["ack"]:
        return "ack"
    if _is_proposal(s):
        return "proposal"
    # an imperative nobody is addressed by and with no deadline ("Totes pe bees percent kar do", "Put the totes at 20 percent
    # off") is not a task: it directs what the business does, and becomes a decision only when someone else agrees with it
    if not s["act"] and s["nwords"] >= 4 and (_IMP_XL.search(n) or _IMP_BARE.match(n)) and not _addressee(s["text"]) \
            and not _deadline_stated(n) and not _WD_ANA.search(n):
        return "directive"
    return "statement"


_HYPO_JOKE = re.compile(r"\b(?:imagine|what if|suppose|joking|kidding|mazaak)\b", re.I)

# ───────────── learned proposer (round 5): the classifier proposes, these rules validate ─────────────
# meeting_classifier gives each candidate sentence class probabilities. Only these follow from them, all behind the
# deterministic checks below: a statement / directive the rules did not recognise may enter the decision state
# machine as a decision act (where ratification, revision and withdrawal links apply exactly as to a rule-found one); a
# sentence the classifier reads as conditional is kept out of the decisions; and mid-confidence sentences are listed as
# `unresolved_candidates` with their evidence, never as decisions. A sentence read as a task
# may become an action item only with an owner or deadline the existing rules find (_model_actions).
# A condition anywhere in the sentence ("We'll order 300 if the samples pass", "agar rate 450 hua toh ...") is contingent.
_CONDITION_ANY = re.compile(r"\b(?:if|unless|in case|provided|as long as|so long as|assuming|subject to|depending on|"
                            r"once|agar|jab tak|tabhi|warna|nahi toh|ayite|aithe|ithe|ayithe|vasthe|vaste|unte|lekapothe|"
                            r"lekapoyina)\b", re.I)
# The model-mode candidates: what the rules left as a statement, proposal or directive, or called a decision (for the
# conditional check). Questions, reported speech, injected text and bare acknowledgements are never sent to the model.
_MODEL_KINDS = ("statement", "proposal", "directive", "decision")


_REVISION_CUE = re.compile("|".join(r.pattern for r in (_CHANGE, _CORRECT, _REVISE_OPEN, _SELF_FIX, _ANAPHOR_CHANGE)), re.I)


def _model_candidate(s: dict) -> bool:
    return (not s["q"] and s["act_kind"] in _MODEL_KINDS and s["nwords"] >= 4 and not s["ack"] and s["wd"] is None
            and bool(s["topic"] or s["vals"]))


def _promotion_block(s: dict) -> str | None:
    """Why a sentence the classifier reads as a decision may not become one (None: it may)."""
    n = s["n"]
    if is_unknown(s["spk"]):
        return "unknown_speaker"
    if _CONDITION_ANY.search(n) or _CONDITION_OPEN.match(n):
        return "conditional"
    if _REPORTED_RE.search(n) or _THIRD_PARTY_DECIDE.search(n):
        return "reported_speech"
    if _HOPE_JOKE.search(n) or _HYPO_JOKE.search(n):
        return "hope_or_joke"
    if _HEDGE.search(n) or _WEAK_PROPOSAL.search(n) or _DEFER.search(n) or _MEETING_META.search(n):
        return "hedged_or_deferred"
    if _NEG_DECIDE.search(n) or _MODAL_DECIDE.search(n) or _PAST_REF.search(n):
        return "not_taken_now"
    return None


MC_VERSION = "v1"


def _model_on() -> bool:
    try:
        from . import meeting_classifier as MC
        return MC.available()
    except Exception:  # never fatal: rules only
        return False


def _model_acts(sents: list[dict]) -> list[dict]:
    """Model mode only (meeting_classifier.available()). Returns the sentences held back, with s["unresolved"] set."""
    from . import meeting_classifier as MC
    th = MC.thresholds()
    cand = [s for s in sents if _model_candidate(s)]
    if not cand:
        return []
    # cascade: the n-gram head (no encoder) picks what is worth embedding: every rule decision / proposal, and statements it
    # gives at least th["prefilter"] for a decision, a conditional or a task; the rest keep their rule reading
    ci = {c: k for k, c in enumerate(MC.CLASSES)}
    pre = MC.prefilter([s["text"] for s in cand])
    score = pre[:, ci["decision"]] + pre[:, ci["conditional"]] + pre[:, ci["action"]]
    # rule decisions always (the conditional / doubt checks); proposals only with a condition word (they are never promoted,
    # only held when conditional, and with th["settle"] = 0 nothing else reads their score); statements by the prefilter
    keep = [k for k, (s, v) in enumerate(zip(cand, score))
            if s["act_kind"] == "decision" or (s["act_kind"] == "proposal" and (_CONDITION_ANY.search(s["n"]) or th.get("settle", 0.0) > 0))
            or (s["act_kind"] in ("statement", "directive") and v >= th.get("prefilter", 0.0))]
    # bounded cost on long meetings: at most th["max_embed"] sentences, the highest prefilter scores first (ties: earlier first)
    cap = int(th.get("max_embed", 10 ** 9))
    if len(keep) > cap:
        keep = sorted(sorted(keep, key=lambda k: (-float(score[k]), cand[k]["i"]))[:cap])
    cand = [cand[k] for k in keep]
    if not cand:
        return []
    probs = MC.predict([s["text"] for s in cand])
    # one decision act per utterance: an utterance the rules already read as a decision or an agreement gets no second one
    # from the classifier, and of several sentences it proposes in one utterance only the most confident (then the first)
    ruled_u = {x["u"] for x in sents if x["act_kind"] in ("decision", "agreement")}
    best_u: dict[int, tuple[float, int]] = {}
    for s, p in zip(cand, probs):
        if s["act_kind"] in ("statement", "directive"):
            k = (-float(p[ci["decision"]]), s["i"])
            best_u[s["u"]] = min(best_u.get(s["u"], k), k)
    out = []
    for s, p in zip(cand, probs):
        pd, pc = float(p[ci["decision"]]), float(p[ci["conditional"]])
        s["model"] = {c: round(float(p[k]), 3) for c, k in ci.items()}
        reason = None
        if (pc >= th["conditional"] and pc > pd) or (pc >= th["conditional_marked"] and _CONDITION_ANY.search(s["n"])):
            # contingent ("Teal tabhi lenge agar ...", "Permission vasthe Golconda lo shoot cheddam"): never an unconditional
            # decision by any path (stated, agreed or uncontested); kept for the conditional-decision layer as unresolved
            s["act_kind"], s["held"], reason = "statement", True, "conditional"
        elif s["act_kind"] == "decision":
            # the rules found a decision act; the classifier may only hold it back, never add to it
            if pd < th.get("veto", 0.0):
                s["act_kind"], s["held"], reason = "statement", True, "rule_decision_doubted"
        elif s["act_kind"] == "proposal":
            # a proposal keeps its lifecycle (agreement, counter-proposal, revision, uncontested settling): promoting it
            # straight to a decision skipped the counter / revision links ("Let's order 200." - "Make it 300?" - "Fine, 300.")
            if pd < th.get("settle", 0.0):
                s["no_settle"] = True  # an uncontested hortative the classifier does not read as a decision needs an agreement
        elif pd >= th["decision"] and (_REVISION_CUE.search(s["n"]) or _REJECT.match(s["n"])):
            pass  # a change, correction, revision or rejection ("No, not this season.") is the rules' to link to what it answers
        elif pd >= th["decision"] and (s["u"] in ruled_u or best_u.get(s["u"], (0, -1))[1] != s["i"]):
            pass  # the utterance already has its decision act
        elif pd >= th["decision"]:
            block = _promotion_block(s)
            if block is None:
                s["act_kind"], s["model_dec"] = "decision", True
            else:
                reason = block
        elif pd >= th["unresolved"]:
            reason = "low_confidence"
        if reason is not None:
            s["unresolved"] = reason
            out.append(s)
    return out


# a first person singular commitment: the only way a classifier-proposed task gets its speaker as owner
_FIRST_SG = re.compile(r"(?:i'll|i will|i shall|i'm going to|i am going to|i can|let me|i'll be|main|mai|nenu)", re.I)


def _model_actions(sents: list[dict], actions: list[dict], seen: set, today: _dt.date, th: dict) -> None:
    """Model mode: a sentence the classifier reads as a task that the rules missed becomes an action item only with a stated
    owner (a person addressed by name, or the identified speaker of a first person singular commitment); its deadline is
    the date parser's (with a deadline word), else none; otherwise it is left alone. Owners and deadlines come only from
    those rules."""
    t = th.get("action", 2.0)
    for s in sents:
        sc = s.get("model")
        if sc is None or s["act"] or s["q"] or s["act_kind"] == "decision" or sc["action"] < t or sc["action"] < sc["decision"]:
            continue
        if _HYPO_JOKE.search(s["n"]) or _HOPE_JOKE.search(s["n"]) or _REPORTED_RE.search(s["n"]) or _CONDITION_ANY.search(s["n"]):
            continue
        owner, ev = _addressee(s["text"]), "addressed"
        if owner is None and not is_unknown(s["spk"]) and _FIRST_SG.search(s["n"]) and not _WE.search(s["n"]):
            owner, ev = s["spk"], "speaker"
        due, due_text = _when(s["text"], today) if _deadline_stated(s["n"]) else (None, None)
        if owner is None:
            continue  # an ownerless task stays with the rules (they add one only with an obligation and a stated deadline)
        s["act"], s["act_addressed"], s["model_act"] = True, ev == "addressed" and owner is not None, True
        if (_key(s["text"]), owner) not in seen:
            seen.add((_key(s["text"]), owner))
            actions.append({"text": s["text"], "owner": owner, "owner_evidence": ev if owner else None, "due": due,
                            "due_text": due_text, "utterance_id": s["uid"], "speaker": s["spk"], "status": "open", "_s": s})
    actions.sort(key=lambda a: a["_s"]["i"])


_PHONE_ASIDE = re.compile(r"\[(?:phone|call|mobile)[^\]]*\]", re.I)
_ASIDE_LINE = re.compile(r"\b(?:call (?:you )?back|one sec|hold on|hello|bolo|cheppandi|baad mein karta|baad mein call)\b", re.I)


# ───────────── blockers and dependencies (R6, owner policy) ─────────────
# A line stating that a task or decision cannot proceed until something else happens: "So can't buy till we get cash", "he won't
# sign till he gets our GST certificate", "We can't launch without that fabric", "otherwise no shoot", "Exception ka logic tab tak
# nahi ban sakta jab tak ... na kare", "jab tak naya chuna nahi aata, indigo band", "dono aa jaayenge tabhi production start, usse
# pehle nahi", "Adi vachhe varaku rust cheyyalemu", "Photos lekunda print avvadu". It is kept with its evidence and what it waits
# on (verbatim), and linked to the task or decision it blocks when that is clear (the nearest earlier one within three turns
# sharing a topic word, else the one in the turn right before). A blocked task is never open or overdue (status "blocked").
# Questions, conditions of a conditional decision ("only if ...") and reported speech are not blockers.
_BLOCKER_PATTERNS = [
    # English: a negated ability / will plus until / without / before
    re.compile(r"\b(?:can't|cant|cannot|can not|won't|will not|couldn't|unable to|not able to|no way (?:to|we can))\s+"
               r"(?:\w+\s+){0,5}?(?:till|until|unless|without|before)\s+(?P<w>[^.;!?]+)", re.I),
    re.compile(r"\b(?:waiting (?:for|on)|blocked (?:by|on)|held up by|stuck (?:on|until|till)|depends on|dependent on)\s+"
               r"(?P<w>[^.;!?]+)", re.I),
    re.compile(r"(?P<w>[^.;!?]*?),?\s*\botherwise no\s+\w+", re.I),
    re.compile(r"\b(?:can't|cannot|won't)\s+(?:\w+\s+){0,3}?(?:till|until) then\b(?P<w>)", re.I),
    # Hindi: "tab tak nahi ... jab tak ...", "jab tak ... nahi ...", "... tabhi ..., usse pehle nahi", "nahi ho payega"
    re.compile(r"\btab tak\b[^.;!?]*?\b(?:nahi|nahin|mat)\b[^.;!?]*?\bjab tak\s+(?P<w>[^.;!?]+)", re.I),
    re.compile(r"\bjab tak\s+(?P<w>[^,.;!?]*?\b(?:nahi|nahin|na)\b[^,.;!?]*)", re.I),
    re.compile(r"(?P<w>[^.;!?]*?)\btabhi\b[^.;!?]*?\b(?:usse|isse|uske|iske)\s+pehle\s+(?:nahi|nahin)\b", re.I),
    re.compile(r"\b(?:\w+\s+)?(?:ke baad hi|aane ke baad hi|milne ke baad hi)\b(?P<w>)", re.I),
    re.compile(r"(?P<w>[^.;!?]*?)\b(?:nahi|nahin)\s+ho\s+(?:payega|paayega|payegi|paayegi|sakta|sakti|sakega|sakegi)\b", re.I),
    # Telugu: "<X> vachhe varaku ... cheyyalemu / cheyyakudadu", "<X> lekunda ... avvadu", "<X> taruvata ne ..."
    re.compile(r"(?P<w>[^,.;!?]*?\b(?:vachhe|vache|vacche|ayye|ayyedaaka|aye|ichhe|iche|chese)\s+varaku)\b[^.;!?]*?"
               r"\b\w*(?:lemu|lenu|ledu|kudadu|koodadu|avvadu|kaadu|vaddu|oddu)\b", re.I),
    re.compile(r"(?P<w>[^,.;!?]*?\blekunda)\b[^.;!?]*?\b\w*(?:avvadu|kaadu|ledu|lemu|kudadu|avvavu)\b", re.I),
    re.compile(r"(?P<w>[^,.;!?]*?\b(?:taruvata|tarvata|tarvate)\s+ne)\b", re.I),
    re.compile(r"\bnot (?:until|till|before)\s+(?P<w>[^.;!?]+)", re.I),
    re.compile(r"\bnothing (?:moves|happens|starts|ships)\b(?P<w>)", re.I),
    re.compile(r"(?P<w>[^,.;!?]*?\b\w+\s+(?:ke\s+)?bina)\b[^.;!?]*?\b(?:nahi|nahin)\b", re.I),
    re.compile(r"(?P<w>[^,.;!?]*?\b\w+(?:kapote|kapothe|lekapote|lekapothe))\b[^.;!?]*?\b\w*(?:lem|lemu|ledu|aru|kudadu|avvadu)\b",
               re.I),
    re.compile(r"(?P<w>[^,.;!?]*?)\bgaani\b[^.;!?]*?\b\w*(?:lem|lemu|ledu|kudadu|avvadu)\b", re.I),
    re.compile(r"\b(?:appatidaka|appati varaku|appatidaaka)\b[^.;!?]*?\b\w*(?:lem|lemu|ledu|kudadu|avvadu|oddu)\b(?P<w>)", re.I),
    re.compile(r"(?P<w>[^,.;!?]*?\b\w+(?:aka|aaka)\s+ne)\b", re.I),
]
_NOT_BLOCKER = re.compile(r"^\W*(?:only if|if|agar|unless)\b|\bwhat if\b", re.I)


# a cheap keyword test first: the patterns above scan clause starts and are only run on sentences that can match
_BLOCKER_HINT = re.compile(r"\b(?:till|until|unless|without|before|otherwise|waiting|blocked|held up|stuck|depends|dependent|"
                           r"tab tak|jab tak|tabhi|ke baad hi|nahi ho|nahin ho|varaku|lekunda|taruvata|tarvata|tarvate|nothing|bina|"
                           r"gaani|appatidaka|appati|appatidaaka)\b|\w(?:kapote|kapothe|aka ne|aaka ne)\b", re.I)


def _blocker(s: dict) -> str | None:
    """What the sentence says it waits on (verbatim, may be ""), or None when it states no blocker."""
    if s["q"]:
        return None
    return _blocker_n(s["n"])


@lru_cache(maxsize=8192)
def _blocker_n(n: str) -> str | None:
    if not _BLOCKER_HINT.search(n) or _NOT_BLOCKER.search(n) or _REPORTED_RE.search(n) or _HYPO_JOKE.search(n):
        return None
    for rx in _BLOCKER_PATTERNS:
        m = rx.search(n)
        if m:
            w = (m.group("w") or "").strip(" ,;-—")
            return w[:200]
    return None


def _blockers(sents: list[dict], actions: list[dict], cands: list[dict]) -> list[dict]:
    out, seen_u = [], set()
    acts = {id(a["_s"]): a for a in actions}
    for s in sents:
        if s["uid"] in seen_u:
            continue
        w = _blocker(s)
        if w is None:
            continue
        seen_u.add(s["uid"])
        # what it blocks: a task or current decision in the three turns before (or this turn, earlier), about the same thing
        # (a shared topic word or word form), else the one in the turn right before
        pool = []
        lo = s["i"]
        while lo > 0 and s["u"] - sents[lo - 1]["u"] <= 3:
            lo -= 1  # only the three turns before are scanned (was the whole meeting per blocker)
        for x in sents[lo:s["i"]]:
            c = x.get("cand")
            if id(x) in acts and acts[id(x)]["status"] == "open":
                pool.append((x, "action"))
            elif c is not None and c["status"] == "accepted" and c["primary"] is x:
                pool.append((x, "decision"))
        st = set(s["topic"]) | {w_[:4] for w_ in s["topic"] if len(w_) >= 5}
        shared = [(len(st & (set(x["topic"]) | {w_[:4] for w_ in x["topic"] if len(w_) >= 5})), x["i"], x, k) for x, k in pool]
        about = [(x, k) for n_, _, x, k in sorted(shared, key=lambda t: (t[0], t[1])) if n_]
        near = [(x, k) for x, k in pool if s["u"] - x["u"] == 1 and x["spk"] != s["spk"]]
        pick = (about or near or [None])[-1]
        rec = {"text": s["text"], "utterance_id": s["uid"], "speaker": s["spk"], "waits_on": w or None,
               "blocks": None, "blocks_kind": None}
        if pick is not None:
            x, k = pick
            rec["blocks"], rec["blocks_kind"] = _ref(x), k
            if k == "action":
                a = acts[id(x)]
                a["status"], x["blocked"] = "blocked", True
                a["blocked_by"] = {"text": s["text"], "utterance_id": s["uid"], "speaker": s["spk"], "waits_on": w or None}
            else:
                x["blocked_by"] = rec
        out.append(rec)
    return out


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
    name_can = re.compile(r"\b(" + alt + r")\s+(?:can|should)\s+(?:also\s+)?(?:" + _IMP_VERBS + r")\b") if names else None
    name_req = re.compile(r"\b(" + alt + r"),?\s+(?:(?:can|could|would|will)\s+you|please)\b") if names else None
    # a named participant as the subject of a Hindi / Telugu third person future: "Rohit dekh lega", "Venkat bill pampistadu"
    name_fut = re.compile(_LEAD + r"(" + alt + r")(?:\s+\w+){0,6}?\s+\w*(?:lega|legi|dega|degi|ega|egi|stadu|staadu)\b") \
        if names else None

    sents = []
    for pos, u in enumerate(utts):
        for s in _sentences(u["text"]):
            n = _norm(s)
            is_ack, ratifies = _ack(s)
            sents.append({"i": len(sents), "text": s, "n": n, "q": n.rstrip().endswith("?"), "u": pos, "uid": u["id"],
                          "spk": u["speaker"], "toks": _content(s), "nwords": len(_TOK.findall(n.lower())),
                          "ack": is_ack, "ratifies": ratifies and not n.rstrip().endswith("?"), "vals": _values(n),
                          "topic": _topic(n), "cand": None, "act": False, "act_addressed": False, "dec": False, "rev": False})

    actions, questions = [], []
    seen_actions: set[tuple[str, str | None]] = set()
    u_text = [u["text"] for u in utts]
    u_hypo = {}  # per utterance, computed once: a hypothetical or a joke is nobody's task
    # ── actions (commitments and requests): independent of the decision pipeline ──
    def detect(s):
        n, spk = s["n"], s["spk"]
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
        elif ((_COMMIT.search(n) or _COMMIT_XL.search(n) or _COMMIT_TE.search(n) or _COMMIT_ELLIPTIC.search(n))
              and not _NOT_COMMIT.search(n) and not _NOT_COMMIT_XL.search(n) and not s["q"]):
            # a first-person singular commitment is owned by its speaker, only when the speaker is a named participant;
            # "we'll ..." is a task with no single stated owner
            singular = (_COMMIT_XL.search(n) or _COMMIT_TE.search(n) or _COMMIT_ELLIPTIC.search(n)
                        or any(not _WE.fullmatch(x.group(0)) for x in _COMMIT.finditer(n)))
            owner, is_act = (None, True) if is_unknown(spk) or not singular else (spk, True)
            ev = None if owner is None else "speaker"
        elif name_can and not s["q"] and _deadline_stated(n) and (mm := name_can.search(n)) and any(_when(s["text"], today)):
            owner, is_act, ev = mm.group(1), True, "named"
        elif name_will and not s["q"] and (mm := name_will.search(n)):
            owner, is_act, ev = mm.group(1), True, "named"
        elif name_fut and not s["q"] and (mm := name_fut.match(n)) and not _NOT_COMMIT_XL.search(n):
            owner, is_act, ev = mm.group(1), True, "named"
        elif not s["q"] and _CAN_COMMIT.search(n) and _deadline_stated(n) and any(_when(s["text"], today)):
            owner, is_act = (None, True) if is_unknown(spk) else (spk, True)
            ev = None if owner is None else "speaker"
        elif not s["q"] and _OBLIGE_TE.search(n) and _deadline_stated(n) and _due(s["text"], today):
            is_act = True  # "photos upload cheyali, December 9 lopala": must be done by a stated date, no owner
        elif not s["q"] and _SOMEONE.search(n) and not re.search(r"\b(?:has|have|needs?) to be\s*[.!]?\s*$", n, re.I):
            is_act = True  # R6: "someone has to be" with nothing after it states no task
        elif (_REQUEST.search(n) or _REQ_XL_ASK.search(n)) and (not s["q"] or _YOU_REQ.search(n) or _REQ_XL_ASK.search(n)):
            is_act = True
        elif _IMP_XL.search(n) and not s["q"] and _deadline_stated(n) and _due(s["text"], today):
            is_act = True  # "kal tak bhej do": an unaddressed Hindi / Telugu imperative with a deadline (no owner)
        elif _COMMIT_PRES_HI.search(n) and not s["q"] and _deadline_stated(n) and any(_when(s["text"], today)) \
                and not _NOT_COMMIT_XL.search(n):
            owner, is_act = (None, True) if is_unknown(spk) else (spk, True)  # "Main ... rakhta hoon, Friday tak"
            ev = None if owner is None else "speaker"
        elif not s["q"] and (_OBLIGE.search(n) or _NAMED_WILL.search(n)) and _due(s["text"], today) and not _NEED_SELF.search(n):
            is_act = True  # a deadline counts only with an obligation ("needs to be filed by Friday"), never a status
        elif not s["q"] and _IMP_BARE.match(n) and _deadline_stated(n) and _due(s["text"], today):
            is_act = True  # "Call the printer before Friday": an instruction with a deadline but no addressee has no owner
        return owner, is_act, ev

    act_memo: dict = {}  # per (sentence, speaker): repeated lines ("Okay, I'll do it.") are detected once
    for s in sents:
        n, spk = s["n"], s["spk"]
        k = (s["text"], spk)
        if k not in act_memo:
            act_memo[k] = detect(s)
        owner, is_act, ev = act_memo[k]
        if is_act and s["u"] not in u_hypo:
            u_hypo[s["u"]] = _HYPO_JOKE.search(u_text[s["u"]]) is not None
        if is_act and u_hypo[s["u"]]:
            is_act = False  # a hypothetical or a joke is nobody's task ("Imagine if we got Sana to do it", "We'll freeze. Joking")
        if is_act and _PHONE_ASIDE.search(u_text[s["u"]]) and _ASIDE_LINE.search(n):
            is_act = False  # R6: "[phone rings] one sec, yes I'll call back": talking to the caller, not a task of the meeting
        if is_act and s["nwords"] >= 3:
            s["act"], s["act_addressed"] = True, ev == "addressed"
            s["act_we_only"] = owner is None and _WE.search(n) is not None and not (
                _REQUEST.search(n) or _REQ_XL.search(n) or _OBLIGE.search(n) or _deadline_stated(n))
            if (_key(s["text"]), owner) not in seen_actions:  # a set: the scan over all actions so far was quadratic
                seen_actions.add((_key(s["text"]), owner))
                due, due_text = _when(s["text"], today)
                actions.append({"text": s["text"], "owner": owner, "owner_evidence": ev, "due": due, "due_text": due_text,
                                "utterance_id": s["uid"], "speaker": spk, "status": "open", "_s": s})
        if s["q"] and not s["act"] and s["nwords"] >= 3:
            questions.append(s)

    # ── decisions: stage 1 (act per sentence), stage 2 (lifecycle state machine) ──
    from . import conditional as _cond  # conditional decisions (owner-approved policy, round 5)
    for s in sents:
        s["cond"] = _cond.detect(s)
    for s in sents:  # R6.1: "<Name> agreed / has agreed to ..." with a name nobody in the meeting has (a supplier, a client)
        m = _NAMED_AGREED.match(s["n"])
        s["third_agreed"] = bool(m and m.group(1) not in names and m.group(1) not in _NOT_NAMES)
    kind_memo: dict = {}  # stage 1 is context-free: a function of the sentence and whether it is a task
    for s in sents:
        k = (s["text"], s["act"], s["act_addressed"])
        if k not in kind_memo:
            ak = _classify(s)
            kind_memo[k] = (ak, _withdraw_kind(s) if ak not in ("injected", "reported") else None)
        s["act_kind"], s["wd"] = kind_memo[k]
    model_on = _model_on()
    unresolved = _model_acts(sents) if model_on else []  # rules-only mode: the sentences are untouched
    if model_on:
        from . import meeting_classifier as MC
        _model_actions(sents, actions, seen_actions, today, MC.thresholds())
    tr = _Tracker(sents)
    tr.run()
    cands = tr.cands
    conditionals = _cond.finish(tr, sents, actions)
    for c in cands:
        if c["status"] == "accepted":
            c["primary"]["dec"] = True
        elif c["was_accepted"]:
            c["primary"]["rev"] = True
    # R6.1: a short acknowledgement-commitment answering a request addressed to the speaker in the turn right before
    # ("Farhan, warehouse ka count kal tak bhej do." - "Haan, bhej dunga.") accepts that task; it is not a second task
    def _ack_of_request(a):
        x = a["_s"]
        if a["owner_evidence"] != "speaker" or x["nwords"] > 4 or x["q"]:
            return False
        parts = re.split(r"[,;:!.]", x["n"], maxsplit=1)
        if len(parts) < 2 and not _ack(x["n"].split()[0] if x["n"].split() else "")[0]:
            return False
        if len(parts) == 2 and not _ack(parts[0])[0]:
            return False
        return any(b is not a and b["owner"] == a["owner"] and b["owner_evidence"] == "addressed" and b["_s"]["u"] == x["u"] - 1
                   for b in actions)
    actions = [a for a in actions if not _ack_of_request(a)]  # R6.1
    # "Okay, we'll go with DTDC instead of Bluedart, that's final." is a decision, not an ownerless "we'll" task
    actions = [a for a in actions if not (a["_s"]["dec"] and a["_s"].get("act_we_only"))]
    # "We'll pay 25 percent advance this cycle", "If the batch fails, we'll stay with Tiruppur": a plan of the group (current,
    # superseded or contingent) is not an ownerless task
    actions = [a for a in actions if not (a["_s"].get("act_we_only") and _PLAN_EN.search(a["_s"]["n"]))]
    # "If the samples pass, we'll place the order": the group's conditional decision, not an ownerless task
    actions = [a for a in actions if not (a["_s"].get("act_we_only") and (a["_s"].get("cond") or {}).get("kind") == "group")]

    # an action said between a decision and its withdrawal, about the withdrawn decision and not about its replacement, is
    # cancelled with it ("We're going with Razorpay. I'll set up the Razorpay account." ... "Forget that, Cashfree.")
    for c in cands:
        if not c["was_accepted"] or c["status"] not in ("withdrawn", "superseded") or c["ended_by"] is None:
            continue
        start, end = c["sents"][0]["i"], c["ended_by"]["i"]
        # only an action about what is specific to the withdrawn option ("Razorpay" when Cashfree replaces it); "email the
        # weaver" stays open when the replacement is about the same stoles. Without a replacement it must share two words.
        repl = c["superseded_by"]["topic"] if c["superseded_by"] else None
        if (repl is not None and c["superseded_by"]["primary"]["u"] == c["ended_by"]["u"]
                and _STATUS_QUO.search(c["superseded_by"]["primary"]["n"])):
            # a return to the status quo in the withdrawing turn ("Actually, scrap the gift card, we keep things as they
            # are") replaces nothing: it names the old subject, and that subject's tasks go with the withdrawn decision
            repl = repl - c["topic"]
        specific = c["topic"] - (repl or set())
        for a in actions:
            ai, at = a["_s"]["i"], a["_s"]["topic"]
            if start <= ai < end and at & specific and (repl is not None or len(at & c["topic"]) >= 2) \
                    and not (repl and at & (repl - c["topic"])):
                a["status"], a["cancelled_by"] = "cancelled", _ref(c["ended_by"])

    blockers = _blockers(sents, actions, cands)
    open_q = []
    addressed_u = {x["u"] for x in sents if x["act_addressed"]}  # computed once: the per-turn scan below was quadratic
    acc_by_u: dict[int, list[dict]] = {}  # accepted decisions by the utterances of their lines (was a scan of all per question)
    for c in cands:
        if c["status"] == "accepted":
            for x in c["sents"]:
                acc_by_u.setdefault(x["u"], []).append(c)
    for q in questions:
        qw = set(q["toks"])
        # "Should we ...?" -> "I agree." is settled, not open; so is a question a decision answers within the next turns
        # ("What discount do we give?" ... "Okay, 25 percent it is.")
        # The decision must be about the question: shared topic words, or a quantity question ("what discount", "kitna",
        # "enta") answered by a decision stating a value. "Who handles the courier?" is not answered by a launch-date decision.
        # ("banner pe kya daalein?": a non-initial "kya" asks what; an initial one marks a yes / no question)
        qty = re.search(r"\b(?:what|which|how much|how many|kitna|kitne|kitni|kaun sa|kaunsa|enta|entha|enni|enti|emiti)\b|"
                        r"(?<=\w )\bkya\b", q["n"], re.I) is not None
        near = {id(c): c for k in range(q["u"] + 1, q["u"] + 1 + ANSWER_WINDOW) for c in acc_by_u.get(k, ())}
        answered = bool(q["cand"] is not None and q["cand"]["status"] in ("accepted", "superseded", "withdrawn", "rejected")) or any(
            (any(set(q["topic"]) & x["topic"] for x in c["sents"]) or (qty and c["values"])) for c in near.values())
        for k in ([] if answered else range(q["u"] + 1, min(len(utts), q["u"] + 1 + ANSWER_WINDOW))):
            v = utts[k]
            if v["speaker"] == q["spk"] or v["text"].strip().endswith("?"):
                continue
            # "Kabir, pull the banner campaign numbers by Tuesday." shares the question's words but only sets out to find the
            # answer; "Let's park the banner discussion" defers it
            if _DONT_KNOW.search(v["text"]) or _DEFER_Q.search(v["text"]) or k in addressed_u:
                continue
            shared = (qw - _GENERIC) & set(_content(v["text"]))
            # not by "sakte hain" alone; "Rent kitna hoga?" - "Rent lagbhag 60,000 rupees mahina hoga." states the quantity
            if len(shared) >= 2 or (shared and qty and _slot_values(_values(_norm(v["text"])))):
                answered = True
                break
        if not answered and q["u"] + 1 < len(utts) and _sentences(utts[q["u"]]["text"])[-1:] == [q["text"]]:
            # adjacency: the turn right after a question that ends its turn, by someone else
            v = utts[q["u"] + 1]
            voc = re.search(r",\s*([A-Z][a-z]+)\s*\?\s*$", q["n"]) or _VOC_NAME.match(q["n"])
            addressee = voc.group(1) if voc and voc.group(1) not in _NOT_NAMES else None
            answered = (v["speaker"] != q["spk"] or is_unknown(q["spk"])) and _adjacent_answer(q, v, addressee)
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
    take([c for c in cand if c[1]["act"] and not c[1].get("blocked")], 2)  # a task blocked by a condition is not a commitment yet
    # topic grouping: each further bullet must add the most not-yet-covered topic words (diverse, not repetitive)
    rest = [c for c in cand if not c[1]["dec"] and not c[1]["act"]]
    while len(picked) < 5 and rest:
        def gain(c):
            ws = set(c[1]["toks"])
            new = ws - covered
            return (sum(freq[w] for w in new) + 0.25 * sum(freq[w] for w in ws & covered)) / (len(ws) ** 0.5) if ws else 0.0
        # the gains change only when a bullet is taken: rank once per taken bullet, in the order repeated max() would give
        # (was a max over all remaining sentences per near-duplicate skipped: quadratic on long, repetitive meetings)
        ranked = sorted(rest, key=lambda c: (-gain(c), c[0]))
        rest = []
        for k, best in enumerate(ranked):
            before = len(picked)
            take([best], 1)
            if len(picked) > before:
                rest = ranked[k + 1:]
                break
    picked.sort(key=lambda s: (not s["dec"], not s["act"]))  # decisions, then actions, then context (stable: meeting order)
    summary_items = [{"text": f"{s['text'].rstrip(' .!;:,')}.", "speaker": s["spk"], "utterance_id": s["uid"]} for s in picked]
    summary = [f"{x['text']} ({x['speaker']})" for x in summary_items]

    out = _outputs(cands, actions, open_q, summary, summary_items, topics, tr.external, conditionals)
    out["blockers"] = blockers
    if model_on:
        # classifier-proposed sentences that the validators did not let become decisions: for a person to resolve
        seen_u, un = set(), []
        for x in sorted(unresolved + tr.unresolved, key=lambda x: x["i"]):
            if x["i"] in seen_u or (x.get("cand") is not None and x["cand"]["status"] == "accepted"):
                continue
            seen_u.add(x["i"])
            un.append({**_ref(x), "reason": x["unresolved"], "scores": x.get("model", {}), "status": "unresolved"})
        out["unresolved_candidates"] = un
        out["proposer"] = "meeting-acts:" + MC_VERSION
    return out


def _ref(s: dict | None) -> dict | None:
    return None if s is None else {"text": s["text"], "utterance_id": s["uid"], "speaker": s["spk"]}


def _evidence(c: dict) -> list:
    seen, out = set(), []
    for x in sorted(c["sents"], key=lambda x: x["i"]):
        if x["uid"] not in seen:
            seen.add(x["uid"])
            out.append(x["uid"])
    return out


def _outputs(cands, actions, open_q, summary, summary_items, topics, external, conditionals=()) -> dict:
    """Six kinds, never merged: decisions (accepted and current), proposals (suggested, not agreed: open or rejected),
    disputed_decisions (agreed terms corrected by someone else and not confirmed: needs_clarification), reversed_decisions
    (accepted, then withdrawn or superseded in the same meeting), action items, open questions. decision_history lists
    every decision candidate with its lifecycle status and relationships (history is kept, never dropped)."""
    def hist(c):
        h = {"id": c["id"], "text": c["primary"]["text"], "utterance_id": c["primary"]["uid"], "speaker": c["primary"]["spk"],
             "status": c["status"], "evidence": _evidence(c), "ratified_by": _ref(c["ratified_by"]), "change": bool(c.get("change"))}
        if c["superseded_by"] is not None:
            h["superseded_by"] = _ref(c["superseded_by"]["primary"])
        if c["status"] in ("withdrawn", "rejected", "needs_clarification") and c["ended_by"] is not None:
            h["withdrawn_by" if c["status"] == "withdrawn" else "rejected_by" if c["status"] == "rejected" else "disputed_by"] =                 _ref(c["ended_by"])
        if c["supersedes"] is not None:
            h["supersedes"] = _ref(c["supersedes"]["primary"])
        if c.get("redecides") is not None:
            h["redecides"] = _ref(c["redecides"]["primary"])
        return h

    order = sorted(cands, key=lambda c: c["primary"]["i"])
    history = [hist(c) for c in order]
    decisions, seen = [], set()
    for c in order:
        if c["status"] != "accepted":
            continue
        d = {"text": c["primary"]["text"], "utterance_id": c["primary"]["uid"], "speaker": c["primary"]["spk"], "status": "accepted",
             "evidence": _evidence(c), "change": bool(c.get("change"))}
        if c["ratified_by"] is not None and c["ratified_by"]["uid"] != c["primary"]["uid"]:
            d["ratified_by"] = _ref(c["ratified_by"])
        if c["supersedes"] is not None:
            d["supersedes"] = {**_ref(c["supersedes"]["primary"]), "status": c["supersedes"]["status"]}
        if c.get("redecides") is not None:  # R6.1: re-decided after a withdrawal; the withdrawn one stays in the history
            d["redecides"] = {**_ref(c["redecides"]["primary"]), "status": c["redecides"]["status"]}
        if c["primary"].get("blocked_by") is not None:  # R6: a blocker / dependency holds it
            b = c["primary"]["blocked_by"]
            d["blocked_by"] = {"text": b["text"], "utterance_id": b["utterance_id"], "speaker": b["speaker"], "waits_on": b["waits_on"]}
        if c.get("confirms") is not None:  # a conditional decision whose condition a later line confirmed
            k = c["confirms"]
            d["condition_met"] = {"condition": k["condition"], "conditional": {"text": k["text"], "utterance_id": k["utterance_id"],
                                  "speaker": k["speaker"]}, "condition_evidence": k["condition_evidence"], "confirmed_by": k["resolved_by"]}
        if (_key(d["text"]), d["speaker"]) not in seen:  # a set: the scan over all decisions so far was quadratic
            seen.add((_key(d["text"]), d["speaker"]))
            decisions.append(d)
    reversed_ = [{"text": c["primary"]["text"], "utterance_id": c["primary"]["uid"], "speaker": c["primary"]["spk"],
                  "status": c["status"], "evidence": _evidence(c), "reversed_by": _ref(c["ended_by"]),
                  **({"superseded_by": _ref(c["superseded_by"]["primary"])} if c["superseded_by"] is not None else {})}
                 for c in sorted(cands, key=lambda c: c["ended_by"]["i"] if c["ended_by"] else 0)
                 if c["was_accepted"] and c["status"] in ("withdrawn", "superseded")]
    props = [{"text": c["primary"]["text"], "utterance_id": c["primary"]["uid"], "speaker": c["primary"]["spk"], "status": c["status"],
              **({"corrects": _ref(c["corrects"]["primary"])} if c["corrects"] is not None else {}),
              **({"rejected_by": _ref(c["ended_by"])} if c["status"] == "rejected" and c["ended_by"] is not None else {})}
             for c in order if c["status"] in ("proposed", "rejected") and not c["was_accepted"]
             and c["kind"] not in ("ask", "directive")]
    disputed = [{"text": c["primary"]["text"], "utterance_id": c["primary"]["uid"], "speaker": c["primary"]["spk"],
                 "status": "needs_clarification", "evidence": _evidence(c), "disputed_by": _ref(c["ended_by"])}
                for c in order if c["status"] == "needs_clarification"]
    acts = [{k: v for k, v in a.items() if k != "_s"} for a in actions]
    from .conditional import public as _cpublic
    return {"summary": summary, "summary_items": summary_items, "decisions": decisions, "action_items": acts,
            "open_questions": open_q, "proposals": props, "topics": topics, "reversed_decisions": reversed_,
            "disputed_decisions": disputed, "decision_history": history,
            "conditional_decisions": [_cpublic(k) for k in conditionals],
            "external_withdrawals": [_ref(s) for s in external], "method": METHOD}

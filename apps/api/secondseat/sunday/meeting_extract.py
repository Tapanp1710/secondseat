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
_WEEKDAY = re.compile(rf"\b(next\s+)?({_WD_RE})\b", re.I)
# "kal tak", "kal subah tak" (by tomorrow morning), "kal shaam tak"
_TOMORROW = re.compile(r"\b(?<!after )(?:tomorrow|kal (?:(?:subah|shaam|sham|raat|dopahar) )?tak|repu)\b", re.I)
_DAY_AFTER = re.compile(r"\b(?:day after tomorrow|parso|parson|ellundi)\b", re.I)
_IN_DAYS = re.compile(r"\bin\s+(\d{1,2}|a|one|two|three|four|five|six|seven|ten)\s+(days?|weeks?)\b", re.I)
_NUMS = {"a": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "ten": 10}
_ORDINAL = re.compile(r"\b(?:by|before|on|due|until)\s+the\s+(\d{1,2})(?:st|nd|rd|th)\b(?!\s+(?:of\s+)?(?:" + _MON + r")\b)", re.I)
# "right after this (meeting)", "after the call", "by end of day" are today
_TODAY = re.compile(r"\b(today|tonight|aaj|(?:right )?after (?:this|the) (?:meeting|call)|right after this|end of (?:the )?day|eod)\b",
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
_EOW = re.compile(r"\b(end of (?:the )?week|eow)\b", re.I)
_EOM = re.compile(r"\b(end of (?:the )?month|eom)\b", re.I)
_NEXTWEEK = re.compile(r"\b(?:next week|agle hafte|vachhe vaaram)\b", re.I)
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
    r"final call|the decision is|approved|we(?:'re| are) going ahead with|we(?:'re| are) switching to(?! the next\b)|"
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
_TRAIL_FINAL = re.compile(r",\s*(?:final|that's final|it's final|done deal)\s*[.!]?\s*$", re.I)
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
_REVERSE_NEG = re.compile(r"\b(let's not|let us not|decided not to|we(?:'re| are) not going with|not going ahead with|"
                          r"no longer going (?:with|to))\b", re.I)
_COMMIT = re.compile(r"\b(i'll|i will|we'll|we will|i'm going to|i am going to|let me)\b", re.I)
_COMMIT_XL = re.compile(r"\bmain\b.*\b(?:kar dunga|kar dungi|karunga|karungi|karoonga|karoongi|dunga|dungi|lunga|lungi|bhejunga|"
                        r"bhejungi)\b|\bnenu\b.*\b\w+(?:stanu|sthanu|tanu|thanu)\b|"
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
_COMMIT_TE = re.compile(r"(?<![A-Za-z])[a-z]+(?:stanu|sthanu)\b")  # Telugu 1st person future without "nenu": "pampistanu"
_NOT_COMMIT_XL = re.compile(r"\b(?:nahi|nahin|mat)\s+(?:\w+\s+)?(?:dunga|dungi|karunga|karungi|lunga|lungi)\b|"
                            r"\b(?:soch|dekh)(?:unga|ungi)\b|"  # "nahi dunga" (refusal), "sochunga" (I'll think)
                            + _REPORTED, re.I)  # "Rahul ne kaha woh dunga": someone else's promise, not the speaker's
_WE = re.compile(r"\b(we'll|we will)\b", re.I)
_NOT_COMMIT = re.compile(r"\b(i'll|we'll|i will|we will|let me)\s+(be honest|see|say|admit|think|be|know|need)\b|"
                         r"\b(i'm|i am|we're|we are) going to be\b", re.I)
_REQUEST = re.compile(r"\b(can|could|would|will) (?:you|someone|somebody|anyone|one of you)\b|\bplease\b|\baction item\b|"
                      r"\bfollow[- ]?up\b|\bto[- ]do\b", re.I)
# a question that is really a request ("Could someone ping the vendor today?" has no owner)
_YOU_REQ = re.compile(r"\b(can|could|would|will) (?:you|someone|somebody|anyone|one of you)\b|\bplease\b", re.I)
# requests: questions ("kya aap ... kar sakte hain?", Telugu "-galava") and polite forms ("dijiye") are requests to someone
_REQ_XL_ASK = re.compile(r"\bkya (?:aap|tum)\b.*\b(?:sakte|sakti|sakoge|sakogi|karenge|karengi|karoge|karogi)\b|"
                         r"\b(?:dena|dijiye|dijiyega)\b|\b\w+(?:galava|galara|galaru)\b", re.I)
# bare imperatives (Telugu "cheyandi", Hindi "bhej do", "final kar do", "bhejo"): like English ones, a task only when addressed
# by name or given a deadline; "Totes pe bees percent kar do" is a directive about what the business does, not a task
_IMP_XL = re.compile(r"\b(?:cheyandi|cheyyandi|cheyyi|pampandi|ivvandi|pettandi|chudandi|cheppandi)\b|"
                     # Hindi "-na" imperatives: "stock check kar lena", "bhej dena" is a request ("dena" in _REQ_XL_ASK)
                     r"\b(?:kar|bhej|dekh|bata|rakh|likh|bana|nikal|daal|bula)\s+lena\b|"
                     r"\b(?:bhej|kar|bana|bata|dikha|nikal|hata|daal|bhijwa|mangwa|rakh|likh|bula|bhar)\s+(?:do|dijiye)\b|"
                     r"\b(?:bhejo|batao|hatao|nikalo|banao|mangwao|likho|bulao|bhejiye|bhijwao)\b", re.I)
_REQ_XL = re.compile(_REQ_XL_ASK.pattern + "|" + _IMP_XL.pattern, re.I)
# "ho jayega" (it will get done) states no owner; with a stated deadline it is a task without an owner
_OBLIGE = re.compile(r"\b(needs? to|has to|have to|must|is due|are due|deadline|ho jaa?yega|ho jaa?yegi|"
                     r"needs? (?:the|a|an|our|this|that|these|those|all))\b", re.I)  # "Payroll needs the rota by the 15th"  # "X needs to be filed by Friday"
# "Zed will order the samples by Friday": a named person's commitment is a task even when the person is not a participant
# (it then has no owner: the name is not verified as someone in the meeting)
_NAMED_WILL = re.compile(r"\b(?!(?:The|It|They|This|That|There|We|He|She|You|What|Who|Which)\b)[A-Z][a-z]+ will [a-z]{3,}")
# discourse markers before a vocative: "But Rohit, get the NOC ...", "Yeah, Priya, post it next Monday."
_LEAD = r"^\s*(?:(?i:but|and|also|so|okay|ok|yeah|yes|right|then|haan|achha|accha|alright|great|cool|fine|sure)\b[\s,]*)*"
_HON = r"(?:\s+(?:garu|ji|sir|bhai|anna|akka|madam))?"
_VOCATIVE = re.compile(_LEAD + r"([A-Z][a-z]+)" + _HON + r"\s*,\s*(?:(?:can|could|would|will)\s+you\b|please\b)")
_VOC_NAME = re.compile(_LEAD + r"([A-Z][a-z]+)" + _HON + r"\s*,")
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
_IMP_NAMED = re.compile(_LEAD + r"([A-Z][a-z]+)" + _HON + r"\s*,\s*(?:(?:just|also|then|now)\s+)?(?:you\s+)?(?:" + _IMP_VERBS + r")\b")
_IMP_TRAIL = re.compile(r"^.*,\s*([A-Z][a-z]+)\s*[.!]?\s*$")
# a sentence-initial verb followed by an object ("Send me ...", "Call the printer ..."), not "Book sales were up ..."
_IMP_BARE = re.compile(r"^\s*(?:" + _IMP_VERBS + r")\s+(?:(?:out|up|off|over|back|down)\s+)?(?:me|us|him|her|them|it|the|a|an|"
                       r"this|that|these|those|our|your|my|all|both|every|each|two|three|four|five|ten|\d+)\b", re.I)
_DEADLINE_WORD = re.compile(r"\b(?:by|before|until|till)\s+(?:the\s+)?(?:end of\s+|next\s+)?\S|\b(?:tomorrow|today|tonight|eow|"
                            r"kal tak|repu|aaj)\b|\b(?:tak|lopala|lopu)\b", re.I)
# proposals: a suggestion that only becomes a decision when another participant ratifies it
_PROPOSE = re.compile(r"\b(?:maybe|perhaps|possibly|what if|how about|what about|i suggest|i propose|we could|we should|"
                      # "I'd say we bring the stole down to 999", "my suggestion would be ...", "mera suggestion hai ki hum ...",
                      # "kyun na hum ... de dein?" (why don't we)
                      r"(?:i'd|i would|then i'd) (?:say|suggest|propose|recommend|go with)|my (?:suggestion|proposal|recommendation)|"
                      r"(?:mera|meri|naa) (?:suggestion|sujhav|salah|rai)|kyun na|kyon na|"
                      r"should we|shall we|why don't we|why not|shayad|bahusa|cheddam)\b|\blet's (?!think|discuss|revisit|talk|see|wait|"
                      r"look|decide|check|start|get started|begin|move on|wrap up|not|keep|go with)\w+|"
                      r"\b(?:hum|manam)\b.*\b(?:sakte hain|cheyochu)\b|\b\w{3,}dama\b|"
                      # "Can we stretch it to ten days?" (a yes/no question opening the turn), not "How soon can we restock?"
                      r"^\W*(?:(?!(?:what|how|when|where|which|who|why)\b)\w+\W+)?(?:can|could) we\b", re.I)
_PROPOSE_SUBJ = re.compile(r"\b(?:we|we're|we'll|us|our|let's|hum|manam|i suggest|i propose|how about|what about|what if|"
                           r"i'd say|i'd suggest|i'd propose|i'd recommend|my suggestion|kyun na|kyon na)\b|"
                           r"\bcheddam\b|\b\w{3,}dama\b", re.I)  # the suggestion is about what the group does
_DEFER = re.compile(r"\b(?:think about it|let's (?:think|discuss|revisit|wait)|decide (?:later|next)|dekhte hain|dekh lete hain|"
                    r"sochte hain|decide karenge|baad mein|chuddam|tarvata|taruvatha|alochiddam|aalochiddam|matladukundam)\b",
                    re.I)
_WEAK_PROPOSAL = re.compile(r"\b(?:i guess|i suppose|just kidding|kidding|joking|yeah right)\b", re.I)  # hedge / sarcasm
# acknowledgements: a sentence made only of these. One "strong" phrase is needed to ratify a proposal; "sounds good",
# "okay", "theek hai" alone acknowledge without ratifying.
_ACK_WEAK = re.compile(r"\b(?:yes|yeah|yep|ok|okay|right|great|sure|fine|perfect|sounds good|makes sense|then|so|haan|han|ji|"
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
                         r"(?:let's )?make it happen|let's roll with (?:it|that)|(?!chu|alochi|aalochi)[a-z]{2,}ddam)")
_ACK_FULL = re.compile(rf"(?:{_ACK_STRONG.pattern})(?: (?:{_ACK_STRONG.pattern}))*")
# evaluative acknowledgements ("Sounds good.", "That works.", "Makes sense.", "Theek hai.", "Sare."): they accept a concrete,
# unhedged proposal made by another identified speaker in the turn right before, never a hedged one ("Maybe we should
# wait ..." -> "Sounds good." is not a decision) and never on their own
_ACK_EVAL = re.compile(r"^(?:(?:yes|yeah|yep|ok|okay|sure|alright|haan|han|ji|great|cool|perfect|then|so|right|fine)\s+)*"
                       r"(?:sounds (?:good|great|fine|right|fair)(?: to (?:me|us))?|that works|works|makes sense|perfect|great|"
                       r"fine|fair enough|good idea|great idea|theek hai|thik hai|sahi hai|sare|sari|baagundi|bagundi|sure|"
                       r"alage|alaage|ok andi|sare andi)"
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
    ns = _ordinals_to_digits(_norm(s))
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
                        r"thinking out loud|i think|i feel|mujhe lagta|could be|kind of|sort of|hundred percent sure)\b", re.I)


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


def _is_decision(s: dict) -> bool:
    n = s["n"]
    if s["q"]:
        return False
    cue = _DECIDE.search(n) or _DECIDE_XL.search(n) or _it_is(n) or _TRAIL_FINAL.search(n)
    if not cue or _NEG_DECIDE.search(n) or _MODAL_DECIDE.search(n):
        return False
    if s["ack"]:  # a bare "Agreed then." / "That's settled." has no content: it ratifies what came before (see ratify)
        return False
    cond = _CONDITION_OPEN.match(n)
    if cond and cond.end() <= cue.start():  # "If the samples look good, we're going with the Surat mill": not taken yet
        return False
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
                     r"\b(?:aa|ee|adi|idi)\s+(?:[\w-]+\s+){0,2}?(?:vaddu|vadhu|cancel(?:\s+(?:cheyandi|cheddam|chesedham))?|"
                     r"aapeddam|aapeyandi|aapesedham|maanesedham|manesedham)\b", re.I)
# a turn that opens with a bare Hindi / English dismissal: "Rehne do, purana price hi rakhenge." It withdraws only the live
# decision or proposal right before it, or when it states a replacement ("Never mind, I found the file." withdraws nothing)
_WD_DISMISS = re.compile(r"^\W*(?:(?:achha|accha|theek hai|okay|ok|haan)\W+)?(?:rehne do|chhodo|chhod do|jaane do|never ?mind|"
                         r"forget it|drop it)\b(?!\s+the\b)", re.I)
_WD_TARGET = re.compile(r"(?:^\W*(?:(?:actually|okay|ok|ugh|so|right|fine|achha|accha|sare|haan|alright|no|nahi)\W+)*|"
                        r"\blet's\s+(?:just\s+)?|\blet us\s+)"
                        r"(?:drop|scrap|scratch|cancel|forget(?: about)?|kill|shelve|ditch|never ?mind|abandon|skip|park|"
                        r"call off|hold off on|pause)\s+(?:the|our|that|this|those)\s+[a-z0-9]|"
                        # Hindi / Telugu object-first forms: "gift wrap wala idea drop karte hain", "aa offer cancel cheddam"
                        r"\b(?:drop|cancel|scrap|shelve|hold)\s+(?:karte hain|kar do|karo|kar dete hain|kar rahe hain|kar diya|"
                        r"cheddam|cheyandi|chesedham|chestunnam|chesam)\b|"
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
_CORRECT_OLD = re.compile(r"\bnot\s+(?:the\s+)?(?:₹\s*)?(\d[\d,]*)|\b(\d[\d,]*)\s+(?:kaadu|kadu|nahi|nahin)\b", re.I)
# a change to an earlier decision: "make that 30 days instead", "the launch moves to 15 December", "stay at 1,799",
# "abhi ke liye bubble wrap" (for now), "ki jagah" (instead of)
_CHANGE = re.compile(r"\b(?:instead|rather than|make (?:that|it)|change (?:that|it|the \w+) to|moves? to|moved to|shifts? to|"
                     r"shifted to|push(?:es|ed)? (?:it |that )?to|postpone[ds]?|brought forward|bring (?:it )?forward|"
                     r"stays? (?:at|with)|remains? at|no longer|from now on|abhi ke liye|ab se|ki jagah|ke bajaye|"
                     r"badal(?:ke|kar)?|(?:stretch|extend|reduce|cut|increase|raise|lower|bump|bring)\s+(?:it|that|this|the \w+)"
                     r"(?:\s+(?:up|down))?\s+to)\b",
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
                         r"hear back|wait (?:for|till|until)|revisit|think about it|sleep on it)\b", re.I)
# replies whose opening answers a yes / no or status question elliptically: "Yes, Friday.", "Just our own site for now.",
# "It's in the shared drive.", "Most of them are in Thane.", "Ha, we did."
_POLAR = re.compile(r"^\W*(?:(?:hmm|ha|haha|oh|well|so)\W+)?(?:yes|yeah|yep|yup|no|nope|nah|haan|han|ji|nahi|nahin|avunu|ledu|kaadu|"
                    r"sure|of course|definitely|absolutely|just|only|already|both|neither|none|all of|most of|some of|"
                    r"it's|it is|it was|they're|they are|they were|that's|that is|there's|there are|we do|we don't|we did|we didn't|"
                    r"we are|we're|we have|we haven't|i did|i have|i haven't)\b", re.I)
# a reply that opens on the question's referent: "Most of them are in Thane", "Let's leave that as it is for now"
_ANAPHOR_EARLY = re.compile(r"^\W*(?:(?:let's|let us|keep|leave)\s+\w*\s*)?(?:(?:most|all|some|none|both|one|each|half) of\s+)?"
                            r"(?:it|they|them|that|those|this|these|she|he)\b", re.I)


def _adjacent_answer(q: dict, v: dict, addressee: str | None) -> bool:
    """Whether utterance v (the next turn, by someone else) answers question q by adjacency: the person addressed replies,
    an elliptical / polar / anaphoric reply, or any substantive reply to a wh-question. A reply that defers or says it does
    not know ("Good question, let me check") leaves the question open."""
    text = _norm(v["text"])
    if text.rstrip().endswith("?") or _NON_ANSWER.search(text):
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
    return (_REPLACE_START.match(rem) is not None and len(_content(rem)) >= 3) or _REPLACE_VERB.search(rem) is not None


def _correction_new_values(s: dict, c: dict) -> set[str]:
    return s["vals"] - c["values"]


class _Tracker:
    """Meeting-level decision state machine (stage 2). Candidates are dicts; see analyse_meeting for the output shape."""

    def __init__(self, sents: list[dict]):
        self.sents, self.cands, self.external = sents, [], []

    # ── candidate bookkeeping ──
    def new(self, s, status, kind):
        c = {"id": len(self.cands) + 1, "kind": kind, "status": status, "primary": s, "sents": [s], "decider": s["spk"],
             "topic": set(s["topic"]), "values": set(s["vals"]), "ratified_by": None, "ended_by": None, "superseded_by": None,
             "supersedes": None, "corrects": None, "was_accepted": status == "accepted", "last_i": s["i"]}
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
        for p in self.sents[:s["i"]]:
            if s["u"] - p["u"] > 2 or p["q"] or p.get("cand") is not None or p["act_kind"] not in ("statement", "ack"):
                continue
            if (sv & p["vals"]) or (c["topic"] & p["topic"]):
                c["sents"].append(p)
                p["cand"] = c

    def live(self, s, statuses=("accepted", "proposed", "needs_clarification"), window=REVERSAL_WINDOW):
        return [c for c in self.cands if c["status"] in statuses and c is not s.get("cand")
                and s["u"] - self.sents[c["last_i"]]["u"] <= window and c["sents"][0]["i"] < s["i"]]

    def latest(self, cs):
        return max(cs, key=lambda c: c["last_i"]) if cs else None

    def ante(self, s):
        """The sentence an acknowledgement refers to: the previous non-acknowledgement within two utterances."""
        for p in reversed(self.sents[:s["i"]]):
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
            target = None if a is not None and a["q"] and a.get("cand") is None else self.latest(live)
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
            if target is None:
                return False
        elif kind in ("targeted", "state"):
            target = self.latest([c for c in live if s["topic"] & c["topic"]])
        else:
            mine = set(s["toks"]) - _CUE_WORDS
            target = self.latest([c for c in live if c["status"] == "accepted"
                                  and mine & (set(t for x in c["sents"] for t in x["toks"]) - _CUE_WORDS)])
        is_dec = _is_decision(s)
        if target is None:
            if kind in ("targeted", "neg") and not s["q"]:
                self.external.append(s)  # may withdraw a decision of an earlier meeting (resolved when stored)
            if is_dec:
                self.decision(s)
            return kind == "ana" or is_dec or kind == "targeted"  # "state" with nothing to withdraw is an ordinary statement
        replace = is_dec or _replacement(s, kind)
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
        if not (s["topic"] & target["topic"] or (_REPLACE_START.match(s["n"]) and s["act_kind"] == "decision")):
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
        if target is None or not _correction_new_values(s, target):
            return False
        if not is_unknown(s["spk"]) and s["spk"] == target["decider"]:  # a self-correction is the decider's own new decision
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
        # 1. "Agreed, 20 percent off last season's stock only." settles the proposal before it, no second decision
        if _ack_prefix(s["text"]):
            a = self.ante(s)
            c = a.get("cand") if a else None
            if c and c["status"] == "proposed" and self._may_ratify(c, s, settle=True):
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
        for c in reversed(self.live(s, ("accepted",))):
            if len(s["topic"] & c["topic"]) >= 2 and (not s["vals"] or not c["values"] or s["vals"] <= c["values"]):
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
                self.add(c, s, primary=True)
                c["kind"] = "decision"
                self.accept(c, s)
                self._supersede_earlier(c, s)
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
        target = self.latest(live) if _ANAPHOR_CHANGE.search(s["n"]) else self.latest([c for c in live if s["topic"] & c["topic"]])
        if target is None:
            if s["vals"] or _WE_STATEMENT.search(s["n"]) or _PROPOSE_INSTEAD.search(s["n"]):
                c = self.new(s, "proposed", "proposal")  # "We'll use Shiprocket for Bangalore instead": needs agreement
                c["change"] = True
                return True
            return False
        if not is_unknown(s["spk"]) and (s["spk"] == target["decider"] or is_unknown(target["decider"])):
            new = self.new(s, "accepted", "decision")
            new["change"] = True
            self.supersede(target, new, s)
        else:
            target["status"], target["ended_by"] = "needs_clarification", s
            new = self.new(s, "proposed", "correction")
            new["corrects"], new["change"] = target, True
        return True

    def _may_ratify(self, c, s, settle):
        if _WEAK_PROPOSAL.search(c["primary"]["n"]):
            return False  # hedged or sarcastic proposals ("I guess we could ...") are never ratified
        p = c["primary"]
        if c["kind"] == "correction" and s["spk"] == p["spk"]:
            return False
        return settle or (not is_unknown(s["spk"]) and not is_unknown(p["spk"]) and s["spk"] != p["spk"])

    def agreement(self, s):
        """A bare ratifying acknowledgement ("I agree.", "Sounds good, let's do it.", "Theek hai, yahi final.")."""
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
        if c is None:
            return False
        self.add(c, s)
        c["kind"] = "decision"
        self.accept(c, s)
        self.last_accept = (c, s)
        return True

    def ack(self, s):
        """A weak acknowledgement ("Right.", "Haan.", "Okay.") ratifies nothing, except that the person whose decision was
        corrected may confirm the correction."""
        pc = self.pending_correction(s)
        if pc and s["spk"] == pc["corrects"]["decider"] and not is_unknown(s["spk"]):
            self.add(pc, s)
            pc["kind"] = "decision"
            self.accept(pc, s)
        return True

    def agree_content(self, s):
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
            return False
        overlap = bool(s["topic"] & c["topic"] or s["vals"] & c["values"])
        if c["kind"] == "directive" and not overlap:
            return False  # "Send me the deck." -> "Done, it's in your inbox.": compliance, not agreement
        if weak is not None:
            # a weak acknowledgement plus content agrees only when the content restates the proposal (a shared value or topic
            # word) and the proposal is concrete and someone else's
            p = c["primary"]
            changes = bool(_CHANGE.search(s["n"]) or (s["vals"] - c["values"] and not s["vals"] & c["values"]))
            if not overlap or s["act"] or changes or (c["status"] == "proposed" and (
                    is_unknown(s["spk"]) or is_unknown(p["spk"]) or s["spk"] == p["spk"] or _TENTATIVE.search(p["n"])
                    or _WEAK_PROPOSAL.search(p["n"]))):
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

    def run(self):
        self.pending_wd = None
        for s in self.sents:
            k = s["act_kind"]
            if k in ("injected", "reported", "question_plain"):
                continue
            if self.withdrawal_followup(s):
                continue
            if k in ("ack", "statement") and self.eval_accept(s):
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
            if self.agree_content(s) or self.weak_content(s) or self.rejection(s) or self.change(s):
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
    rep = re.search(_REPORTED, n, re.I)
    rest = n[rep.end():] if rep else ""
    if rep and (_DECIDE.search(rest) or _DECIDE_XL.search(rest) or _WD_ANA.search(rest) or _it_is(rest.strip())
                or _TRAIL_FINAL.search(rest) or re.search(r"\b(?:is|are) off\b", rest)
                or re.search(r"\b(?:chhod|drop|cancel|scrap|withdraw)", n[rep.end():], re.I)):
        return "reported"  # "Rohit ne kaha woh plan chhod do", "The vendor said it's final": someone else's words
    tp = _THIRD_PARTY_DECIDE.search(n)
    if tp and not _WE_STATEMENT.search(n[tp.end():]):
        return "reported"  # "Ayesha's team have decided to open till ten": a decision someone else took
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
            sents.append({"i": len(sents), "text": s, "n": n, "q": n.rstrip().endswith("?"), "u": pos, "uid": u["id"],
                          "spk": u["speaker"], "toks": _content(s), "nwords": len(_TOK.findall(n.lower())),
                          "ack": is_ack, "ratifies": ratifies and not n.rstrip().endswith("?"), "vals": _values(n),
                          "topic": _topic(n), "cand": None, "act": False, "act_addressed": False, "dec": False, "rev": False})

    actions, questions = [], []
    # ── actions (commitments and requests): independent of the decision pipeline ──
    for s in sents:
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
        elif name_will and not s["q"] and (mm := name_will.search(n)):
            owner, is_act, ev = mm.group(1), True, "named"
        elif (_REQUEST.search(n) or _REQ_XL_ASK.search(n)) and (not s["q"] or _YOU_REQ.search(n) or _REQ_XL_ASK.search(n)):
            is_act = True
        elif _IMP_XL.search(n) and not s["q"] and _deadline_stated(n) and _due(s["text"], today):
            is_act = True  # "kal tak bhej do": an unaddressed Hindi / Telugu imperative with a deadline (no owner)
        elif _COMMIT_PRES_HI.search(n) and not s["q"] and _deadline_stated(n) and _due(s["text"], today) \
                and not _NOT_COMMIT_XL.search(n):
            owner, is_act = (None, True) if is_unknown(spk) else (spk, True)  # "Main ... rakhta hoon, Friday tak"
            ev = None if owner is None else "speaker"
        elif not s["q"] and (_OBLIGE.search(n) or _NAMED_WILL.search(n)) and _due(s["text"], today):
            is_act = True  # a deadline counts only with an obligation ("needs to be filed by Friday"), never a status
        elif not s["q"] and _IMP_BARE.match(n) and _deadline_stated(n) and _due(s["text"], today):
            is_act = True  # "Call the printer before Friday": an instruction with a deadline but no addressee has no owner
        if is_act and s["nwords"] >= 3:
            s["act"], s["act_addressed"] = True, ev == "addressed"
            s["act_we_only"] = owner is None and _WE.search(n) is not None and not (
                _REQUEST.search(n) or _REQ_XL.search(n) or _OBLIGE.search(n) or _deadline_stated(n))
            if not any(_key(a["text"]) == _key(s["text"]) and a["owner"] == owner for a in actions):
                actions.append({"text": s["text"], "owner": owner, "owner_evidence": ev, "due": _due(s["text"], today),
                                "utterance_id": s["uid"], "speaker": spk, "status": "open", "_s": s})
        if s["q"] and not s["act"] and s["nwords"] >= 3:
            questions.append(s)

    # ── decisions: stage 1 (act per sentence), stage 2 (lifecycle state machine) ──
    for s in sents:
        s["act_kind"] = _classify(s)
        s["wd"] = _withdraw_kind(s) if s["act_kind"] not in ("injected", "reported") else None
    tr = _Tracker(sents)
    tr.run()
    cands = tr.cands
    for c in cands:
        if c["status"] == "accepted":
            c["primary"]["dec"] = True
        elif c["was_accepted"]:
            c["primary"]["rev"] = True
    # "Okay, we'll go with DTDC instead of Bluedart, that's final." is a decision, not an ownerless "we'll" task
    actions = [a for a in actions if not (a["_s"]["dec"] and a["_s"].get("act_we_only"))]

    # an action said between a decision and its withdrawal, about the withdrawn decision and not about its replacement, is
    # cancelled with it ("We're going with Razorpay. I'll set up the Razorpay account." ... "Forget that, Cashfree.")
    for c in cands:
        if not c["was_accepted"] or c["status"] not in ("withdrawn", "superseded") or c["ended_by"] is None:
            continue
        start, end = c["sents"][0]["i"], c["ended_by"]["i"]
        # only an action about what is specific to the withdrawn option ("Razorpay" when Cashfree replaces it); "email the
        # weaver" stays open when the replacement is about the same stoles. Without a replacement it must share two words.
        repl = c["superseded_by"]["topic"] if c["superseded_by"] else None
        specific = c["topic"] - (repl or set())
        for a in actions:
            ai, at = a["_s"]["i"], a["_s"]["topic"]
            if start <= ai < end and at & specific and (repl is not None or len(at & c["topic"]) >= 2) \
                    and not (repl and at & (repl - c["topic"])):
                a["status"], a["cancelled_by"] = "cancelled", _ref(c["ended_by"])

    open_q = []
    for q in questions:
        qw = set(q["toks"])
        # "Should we ...?" -> "I agree." is settled, not open; so is a question a decision answers within the next turns
        # ("What discount do we give?" ... "Okay, 25 percent it is.")
        # The decision must be about the question: shared topic words, or a quantity question ("what discount", "kitna",
        # "enta") answered by a decision stating a value. "Who handles the courier?" is not answered by a launch-date decision.
        # ("banner pe kya daalein?": a non-initial "kya" asks what; an initial one marks a yes / no question)
        qty = re.search(r"\b(?:what|which|how much|how many|kitna|kitne|kitni|kaun sa|kaunsa|enta|entha|enni|enti|emiti)\b|"
                        r"(?<=\w )\bkya\b", q["n"], re.I) is not None
        answered = bool(q["cand"] is not None and q["cand"]["status"] in ("accepted", "superseded", "withdrawn")) or any(
            c["status"] == "accepted" and any(q["u"] < x["u"] <= q["u"] + ANSWER_WINDOW for x in c["sents"])
            and (any(set(q["topic"]) & x["topic"] for x in c["sents"]) or (qty and c["values"])) for c in cands)
        for v in ([] if answered else utts[q["u"] + 1: q["u"] + 1 + ANSWER_WINDOW]):
            if v["speaker"] == q["spk"] or v["text"].strip().endswith("?"):
                continue
            if len(qw & set(_content(v["text"]))) >= 2:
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

    return _outputs(cands, actions, open_q, summary, summary_items, topics, tr.external)


def _ref(s: dict | None) -> dict | None:
    return None if s is None else {"text": s["text"], "utterance_id": s["uid"], "speaker": s["spk"]}


def _evidence(c: dict) -> list:
    seen, out = set(), []
    for x in sorted(c["sents"], key=lambda x: x["i"]):
        if x["uid"] not in seen:
            seen.add(x["uid"])
            out.append(x["uid"])
    return out


def _outputs(cands, actions, open_q, summary, summary_items, topics, external) -> dict:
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
        return h

    order = sorted(cands, key=lambda c: c["primary"]["i"])
    history = [hist(c) for c in order]
    decisions = []
    for c in order:
        if c["status"] != "accepted":
            continue
        d = {"text": c["primary"]["text"], "utterance_id": c["primary"]["uid"], "speaker": c["primary"]["spk"], "status": "accepted",
             "evidence": _evidence(c), "change": bool(c.get("change"))}
        if c["ratified_by"] is not None and c["ratified_by"]["uid"] != c["primary"]["uid"]:
            d["ratified_by"] = _ref(c["ratified_by"])
        if c["supersedes"] is not None:
            d["supersedes"] = {**_ref(c["supersedes"]["primary"]), "status": c["supersedes"]["status"]}
        if not any(_key(x["text"]) == _key(d["text"]) and x["speaker"] == d["speaker"] for x in decisions):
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
    return {"summary": summary, "summary_items": summary_items, "decisions": decisions, "action_items": acts,
            "open_questions": open_q, "proposals": props, "topics": topics, "reversed_decisions": reversed_,
            "disputed_decisions": disputed, "decision_history": history,
            "external_withdrawals": [_ref(s) for s in external], "method": METHOD}

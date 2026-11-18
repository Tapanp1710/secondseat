"""Light Hindi / Telugu normalisation for Ask Sunday's deterministic intent router.

`normalise(question)` returns a gloss of the question: the lower-cased text in which recognised Hindi and Telugu words and
phrases (Devanagari, Telugu script, or romanised in any common spelling) are replaced by the English words the router's
English cues already understand ("बिक्री" / "bikree" / "అమ్మకాలు" / "ammakaalu" -> "sales"). Everything else is kept
verbatim, so an English question comes back unchanged.

Matching is transliteration-insensitive for a curated vocabulary only (no general translation):
  * Devanagari and Telugu script are transliterated to plain Latin letters (no diacritics);
  * every word is reduced to a skeleton: aspiration dropped (kh->k, chh->c, bh->b), common vowel spellings unified
    (ee->i, oo->u, ai->e, au->o), non-initial 'a' dropped (so schwa / long-a spelling differences vanish: "kitna" =
    "kitanaa" = "कितना"), w->v, z->j, f->p, q->k, c->k (except "ch"), doubled letters collapsed;
  * the vocabulary (VOCAB) is indexed by the same skeletons, so one entry covers the script form and its spellings.
Romanised words that are also common English words are only matched exactly (never fuzzily), and a gloss is applied only
when a Hindi/Telugu word was actually recognised, which keeps English questions byte-for-byte unchanged.

Time words set windows: aaj / ivala / ee roju -> today; ninna -> yesterday; repu -> tomorrow; is hafte / ee vaaram -> this
week; pichhle hafte / gatha vaaram -> last week; number words + unit ("do hafte", "రెండు వారాలు") -> "2 weeks". "kal" means
both yesterday and tomorrow in Hindi: it is resolved from the tense of the verbs in the question (becha / hua / tha ->
yesterday; hoga / karna / chahiye -> tomorrow); with no tense cue it is read as yesterday and `kal_ambiguous` is set, so the
answer can say which day it used.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

# ───────────── script -> Latin ─────────────

_DEVA_VOWELS = {"अ": "a", "आ": "aa", "इ": "i", "ई": "ii", "उ": "u", "ऊ": "uu", "ऋ": "ri", "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au",
                "ऑ": "o", "ऍ": "e", "ऎ": "e", "ऒ": "o"}
_DEVA_SIGNS = {"ा": "aa", "ि": "i", "ी": "ii", "ु": "u", "ू": "uu", "ृ": "ri", "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "ॉ": "o",
               "ॅ": "e", "ॆ": "e", "ॊ": "o"}
_DEVA_CONS = {"क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n", "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "n", "ट": "t",
              "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n", "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n", "प": "p", "फ": "ph",
              "ब": "b", "भ": "bh", "म": "m", "य": "y", "र": "r", "ल": "l", "ळ": "l", "व": "v", "श": "sh", "ष": "sh", "स": "s", "ह": "h",
              "क़": "k", "ख़": "kh", "ग़": "g", "ज़": "z", "फ़": "f", "ड़": "r", "ढ़": "dh", "य़": "y"}
_DEVA_CONS = {unicodedata.normalize("NFC", k): v for k, v in _DEVA_CONS.items()}  # nukta letters decompose
_DEVA = dict(vowels=_DEVA_VOWELS, signs=_DEVA_SIGNS, cons=_DEVA_CONS, virama="्", nasal={"ं", "ँ"}, visarga="ः",
             nukta="़", final_nasal="n", nasal_letter="n")

_TELU_VOWELS = {"అ": "a", "ఆ": "aa", "ఇ": "i", "ఈ": "ii", "ఉ": "u", "ఊ": "uu", "ఋ": "ru", "ఎ": "e", "ఏ": "e", "ఐ": "ai", "ఒ": "o",
                "ఓ": "o", "ఔ": "au"}
_TELU_SIGNS = {"ా": "aa", "ి": "i", "ీ": "ii", "ు": "u", "ూ": "uu", "ృ": "ru", "ె": "e", "ే": "e", "ై": "ai", "ొ": "o", "ో": "o",
               "ౌ": "au"}
_TELU_CONS = {"క": "k", "ఖ": "kh", "గ": "g", "ఘ": "gh", "ఙ": "n", "చ": "ch", "ఛ": "chh", "జ": "j", "ఝ": "jh", "ఞ": "n", "ట": "t",
              "ఠ": "th", "డ": "d", "ఢ": "dh", "ణ": "n", "త": "t", "థ": "th", "ద": "d", "ధ": "dh", "న": "n", "ప": "p", "ఫ": "ph",
              "బ": "b", "భ": "bh", "మ": "m", "య": "y", "ర": "r", "ఱ": "r", "ల": "l", "ళ": "l", "వ": "v", "శ": "sh", "ష": "sh", "స": "s",
              "హ": "h"}
_TELU = dict(vowels=_TELU_VOWELS, signs=_TELU_SIGNS, cons=_TELU_CONS, virama="్", nasal={"ం", "ఁ"}, visarga="ః", nukta="",
             final_nasal="m", nasal_letter="m")
_DIGITS = {**{chr(0x0966 + i): str(i) for i in range(10)}, **{chr(0x0C66 + i): str(i) for i in range(10)}}
_ZW = dict.fromkeys(map(ord, "‌‍­"), None)


def _script(ch: str) -> str:
    o = ord(ch)
    return "deva" if 0x0900 <= o <= 0x097F else "telu" if 0x0C00 <= o <= 0x0C7F else "latin"


def translit(word: str) -> str:
    """Devanagari / Telugu word -> plain Latin letters (inherent 'a' written; Latin text is returned lower-cased)."""
    word = unicodedata.normalize("NFC", word).translate(_ZW)
    out, i, n = [], 0, len(word)
    while i < n:
        ch = word[i]
        if ch in _DIGITS:
            out.append(_DIGITS[ch])
            i += 1
            continue
        sc = _script(ch)
        if sc == "latin":
            out.append(ch.lower())
            i += 1
            continue
        t = _DEVA if sc == "deva" else _TELU
        nxt = word[i + 1] if i + 1 < n else ""
        if ch in t["cons"]:
            c = t["cons"][ch]
            j = i + 1
            if t["nukta"] and nxt == t["nukta"]:
                c = t["cons"].get(ch + t["nukta"], c)
                j += 1
            sign = word[j] if j < n else ""
            if sign == t["virama"]:
                out.append(c)
                j += 1
            elif sign in t["signs"]:
                out.append(c + t["signs"][sign])
                j += 1
            else:
                out.append(c + "a")
            i = j
        elif ch in t["vowels"]:
            out.append(t["vowels"][ch])
            i += 1
        elif ch in t["signs"]:  # a stray vowel sign
            out.append(t["signs"][ch])
            i += 1
        elif ch in t["nasal"]:
            out.append(t["final_nasal"] if i == n - 1 else t["nasal_letter"])
            i += 1
        elif ch == t["visarga"]:
            out.append("h")
            i += 1
        else:  # nukta, avagraha, length marks, punctuation inside the block
            i += 1
    return "".join(out)


_VOWEL_DIGRAPHS = (("ee", "i"), ("ii", "i"), ("oo", "u"), ("uu", "u"), ("ai", "e"), ("ei", "e"), ("ay", "e"), ("au", "o"), ("ou", "o"))


def skeleton(latin: str) -> str:
    """Spelling-insensitive key of a romanised word (see module docstring)."""
    s = re.sub(r"[^a-z0-9]", "", latin.lower())
    if not s or s.isdigit():
        return s
    s = s.replace("ch", "\x01").replace("ck", "k").replace("c", "k").replace("\x01", "c")
    s = s.replace("w", "v").replace("z", "j").replace("f", "p").replace("q", "k").replace("x", "ks")
    s = re.sub(r"(?<=[bcdgjklmnprstvy])h", "", s)  # aspiration / digraph h: kh, gh, chh, th, dh, ph, bh, sh
    for a, b in _VOWEL_DIGRAPHS:
        s = s.replace(a, b)
    s = re.sub(r"(?<=[aeiou])[nm](?=[bcdgjkpt])", "", s)  # a nasal before a stop is often not written: मंगाना = मगाना
    s = s[0] + s[1:].replace("a", "") if len(s) > 1 else s
    return re.sub(r"(.)\1+", r"\1", s)


_TOKEN = re.compile(r"[a-z0-9'ऀ-ॣ०-ॿఀ-౿‌‍]+")


def _tokens(text: str) -> list[tuple[int, int, str]]:
    return [(m.start(), m.end(), m.group(0).replace("'", "")) for m in _TOKEN.finditer(text)]


def is_indic_script(text: str) -> bool:
    return any(_script(ch) != "latin" for ch in text)


# ───────────── vocabulary ─────────────
# gloss -> spellings (any script; multi-word allowed). Glosses are the English words the router's cues already know.
VOCAB: dict[str, list[str]] = {
    # time
    "today": ["aaj", "aj", "आज", "ivala", "ivvala", "ivaala", "ఇవాళ", "ఇవ్వాళ", "ee roju", "ee rooju", "eeroju", "ii roju", "ఈ రోజు",
              "ఈరోజు", "ee dinam", "ఈ దినం", "aaj ke din", "आज के दिन"],
    "yesterday": ["ninna", "ninnaa", "నిన్న", "beeta kal", "बीता कल"],
    "tomorrow": ["repu", "రేపు", "aane wala kal", "आने वाला कल", "tmrw", "tmr", "tomo", "tommorow", "tomorow"],
    "day before yesterday": ["monna", "monnaa", "మొన్న", "monna roju", "మొన్న రోజు"],
    "day after tomorrow": ["ellundi", "ఎల్లుండి"],
    "next week": ["agle hafte", "agle hafta", "अगले हफ्ते", "अगले हफ़्ते", "agle saptah", "vache vaaram", "vachhe vaaram", "vache varam",
                  "వచ్చే వారం", "vache vaaraniki", "vachhe vaaraniki", "వచ్చే వారానికి", "agle week", "next vaaram"],
    "last time": ["pichhli baar", "pichli baar", "pichhli bar", "pichli bar", "पिछली बार", "pichhli dafa", "पिछली दफा", "पिछली दफ़ा",
                  "gatha saari", "gata sari", "గత సారి", "gatasari", "poyina saari", "పోయిన సారి", "pothasari"],
    "first": ["sabse pehle", "sabse pahle", "सबसे पहले", "munduga", "mundhuga", "ముందుగా", "modata", "మొదట"],
    "soon": ["jaldi", "jldi", "जल्दी", "tvaralo", "twaralo", "త్వరలో", "tondaraga", "తొందరగా"],
    "this week": ["is hafte", "iss hafte", "is hafta", "is haftay", "इस हफ्ते", "इस हफ़्ते", "इस सप्ताह", "is saptah", "ee vaaram",
                  "ee varam", "ee vaaramu", "ఈ వారం", "ee week", "ఈ వీక్"],
    "last week": ["pichhle hafte", "pichle hafte", "pichhla hafta", "pichla hafta", "pichhle hafta", "पिछले हफ्ते", "पिछले हफ़्ते",
                  "पिछला हफ्ता", "पिछले सप्ताह", "gaye hafte", "गए हफ्ते", "pichhle week", "pichle week", "gatha vaaram", "gata vaaram",
                  "gatha varam", "గత వారం", "poyina vaaram", "poina vaaram", "పోయిన వారం", "mundati vaaram", "ముందటి వారం",
                  "gatha week", "poyina week", "last vaaram", "last hafte"],
    "this month": ["is mahine", "iss mahine", "is mahina", "इस महीने", "ee nela", "ఈ నెల", "ee masam", "ఈ మాసం"],
    "last month": ["pichhle mahine", "pichle mahine", "pichhla mahina", "पिछले महीने", "पिछला महीना", "gatha nela", "gata nela", "గత నెల",
                   "poyina nela", "పోయిన నెల", "pichhle month", "last nela"],
    "week": ["hafte", "hafta", "hafton", "हफ्ते", "हफ़्ते", "हफ्ता", "हफ़्ता", "सप्ताह", "saptah", "vaaram", "varam", "వారం", "vaaralu",
             "varalu", "వారాలు", "vaaraallo", "varallo", "vaaralalo", "వారాల్లో", "వారాలలో"],
    "month": ["mahina", "mahine", "mahino", "महीना", "महीने", "महीनों", "nela", "నెల", "nelalu", "నెలలు", "nelallo", "నెలల్లో", "masam", "మాసం"],
    "year": ["saal", "साल", "varsh", "वर्ष", "samvatsaram", "సంవత్సరం"],
    "days": ["din", "dinon", "dino", "दिन", "दिनों", "rojulu", "roojulu", "రోజులు", "rojullo", "రోజుల్లో"],
    "last": ["pichhle", "pichle", "pichhli", "pichli", "pichhla", "pichla", "पिछले", "पिछली", "पिछला", "gatha", "gata", "గత", "poyina",
             "పోయిన", "aakhri", "akhri", "aakhiri", "आख़िरी", "आखिरी", "chivari", "చివరి", "mundati", "ముందటి"],
    # sales
    "sales": ["bohni", "boni", "bohani", "बोहनी", "girakee", "giraki", "గిరాకీ", "munafa", "munaafa", "मुनाफ़ा", "मुनाफा", "nafa", "नफ़ा", "labham", "laabham", "లాభం", "business", "बिज़नेस", "बिजनेस", "బిజినెస్", "hisaab", "hisab", "हिसाब", "bikri", "bikree", "bikari", "बिक्री", "बिकरी", "सेल", "सेल्स", "dhandha", "dhanda", "धंधा", "ammakalu", "ammakaalu",
              "ammakam", "అమ్మకాలు", "అమ్మకం", "సేల్స్", "vikrayam", "విక్రయం", "vikray", "विक्रय", "vyaparam", "vyaapaaram", "వ్యాపారం"],
    "sold": ["utha", "uthta", "uth raha", "उठा", "उठता", "उठ रहा", "nikal raha", "निकल रहा", "khapat", "खपत", "nikla", "nikle", "nikli", "निकला", "निकले", "निकली", "bik rha", "bik raha", "bik rahe", "bik rahi", "बिक रहा", "बिक रहे", "बिक रही", "ammudu avutunna", "ammudavutunna", "అమ్ముడవుతున్న", "becha", "bechaa", "beche", "bechi", "bechna", "bechte", "bechenge", "बेचा", "बेचे", "बेची", "बेचना", "बेचते", "bik", "bika",
             "bikaa", "biki", "bikey", "बिका", "बिकी", "बिके", "bikta", "bikte", "bikti", "बिकता", "बिकते", "बिकती", "bikega", "bikenge",
             "बिकेगा", "बिकेंगे", "ammanu", "ammaanu", "ammamu", "ammam", "ammaamu", "ammindi", "ammina", "ammaru", "ammudupoyindi",
             "ammudu poyindi", "ammudaindi", "ammudayyindi", "ammudupoyina", "ammudupoyinavi", "ammudavutundi", "ammutunnayi",
             "ammutundi", "ammudu", "అమ్మాను", "అమ్మాము", "అమ్మాం", "అమ్మింది", "అమ్మిన", "అమ్మారు", "అమ్ముడుపోయింది", "అమ్ముడైంది",
             "అమ్ముడయ్యింది", "అమ్ముడుపోయిన", "అమ్ముడుపోయినవి", "అమ్ముడవుతోంది", "అమ్ముడవుతున్నాయి", "అమ్ముతున్నాయి", "అమ్ముడు"],
    "earning": ["kamai", "kamaai", "kamaayi", "कमाई", "kamaya", "kamaaya", "कमाया", "kamate", "kamaate", "कमाते", "kamata", "kamaata",
                "कमाता", "kamati", "kamaati", "कमाती", "sampadana", "sampaadana", "సంపాదన", "sampadinchindi", "సంపాదించింది",
                "sampadistayi", "సంపాదిస్తాయి"],
    "tell me": ["batao", "bataiye", "bataen", "bataye", "dikhao", "dikhaiye", "बताओ", "बताइए", "बताइये", "बताएं", "बताएँ",
                "दिखाओ", "दिखाइए", "cheppandi", "cheppu", "chepandi", "చెప్పండి", "చెప్పు", "chupinchu", "chupinchandi", "చూపించు",
                "చూపించండి"],
    "income": ["galle", "गल्ले", "galla mein", "गल्ले में", "gallalo", "గల్లాలో", "galla", "kitna aaya", "कितना आया", "kitne aaye", "कितने आए", "kitni aamdani", "entha vachindi", "ఎంత వచ్చింది", "entha padindi", "ఎంత పడింది", "paisa", "paise", "पैसा", "पैसे", "dabbu", "డబ్బు", "dabbulu", "డబ్బులు", "collection", "कलेक्शन", "కలెక్షన్",
               "aamdani", "amdani", "aamdni", "आमदनी", "aadayam", "adayam", "aadaayam", "ఆదాయం", "galla", "गल्ला"],
    "revenue": ["रेवेन्यू", "రెవెన్యూ"],
    "changed": ["badla", "badli", "badle", "badlav", "badlaav", "बदला", "बदली", "बदले", "बदलाव", "farak", "fark", "farq", "फर्क", "फ़र्क",
                "फरक", "antar", "अंतर", "maarindi", "marindi", "మారింది", "maarpu", "marpu", "మార్పు", "maarpulu", "మార్పులు", "teda",
                "tedaa", "theda", "thedaa", "తేడా", "vyatyasam", "వ్యత్యాసం", "maarayi", "మారాయి"],
    "compared": ["mukable", "muqable", "mukabale", "मुकाबले", "tulna", "तुलना", "polisthe", "poliste", "polchithe", "పోలిస్తే",
                 "పోల్చితే", "polchi", "పోల్చి", "kante", "kanna", "కంటే", "కన్నా"],
    "declined": ["neeche gayi", "neeche gaya", "नीचे गई", "नीचे गया", "thandha", "thanda", "ठंडा", "ठंडी", "mandi", "मंदी", "manda", "मंदा", "thagginchaya", "tagginaya", "తగ్గాయా", "dheema", "धीमा", "ghat gaya", "ghat gayi", "ghat gaye", "घट गया", "घट गई", "घट गए", "ghati", "ghate", "घटी", "घटे", "giravat", "girawat", "गिरावट", "gira", "giri", "गिरा", "गिरी",
                 "kam hui", "kam hua", "kam ho gayi", "kam ho gaya", "कम हुई", "कम हुआ", "कम हो गई", "कम हो गया", "taggindi", "తగ్గింది",
                 "taggayi", "taggaayi", "తగ్గాయి", "taggudala", "తగ్గుదల", "padipoyindi", "పడిపోయింది", "padipoyayi", "పడిపోయాయి"],
    "increased": ["upar gayi", "upar gaya", "upar gaye", "ऊपर गई", "ऊपर गया", "penchaya", "perigaya", "పెరిగాయా", "badh gaya", "badh gayi", "badh gaye", "badh raha", "badh rahi", "badh rahe", "बढ़ गया", "बढ़ गई", "बढ़ गए",
                  "बढ़ रहा", "बढ़ रही", "badhot", "badhotri", "बढ़ोतरी", "perigindi", "పెరిగింది", "perigayi",
                  "perigaayi", "పెరిగాయి", "perugudala", "పెరుగుదల"],
    "why": ["kyun", "kyu", "kyon", "kyoon", "kiyon", "kyoun", "क्यों", "क्यूं", "क्यूँ", "क्यू", "enduku", "endhuku", "ఎందుకు",
            "kis wajah", "kis vajah", "किस वजह", "kaaranam", "karanam", "కారణం"],
    "important": ["ahem", "aham", "अहम", "mahatvapurn", "mahatvapoorn", "महत्वपूर्ण"],
    "most": ["sabse zyada", "sabse jyada", "sabse jada", "sabse zyaada", "sabse adhik", "सबसे ज़्यादा", "सबसे ज्यादा", "सबसे अधिक", "sabse",
             "सबसे", "ekkuva", "ekkuvaga", "ఎక్కువ", "ఎక్కువగా", "atyadhika", "atyadhikam", "అత్యధిక", "అత్యధికం", "annitikante ekkuva",
             "annitikanna ekkuva", "అన్నిటికంటే ఎక్కువ", "అన్నింటికంటే ఎక్కువ"],
    "products": ["cheez", "cheezon", "chizon", "cheezo", "चीज़", "चीज", "चीज़ों", "चीजों", "saamaanu", "samanu", "సామాను", "saamanu", "vastuvulu", "itemlu", "aitamlu", "ఐటమ్లు", "saamaan", "saman", "samaan", "सामान", "maal", "माल", "cheezein", "cheezen", "chizen", "चीज़ें", "चीजें", "प्रोडक्ट",
                 "प्रोडक्ट्स", "उत्पाद", "vastuvulu", "వస్తువులు", "utpattulu", "ఉత్పత్తులు", "sarukulu", "సరుకులు", "ప్రొడక్ట్స్", "ప్రొడక్ట్",
                 "productlu", "itemlu", "ఐటమ్స్", "saruku", "సరుకు", "vastuvu", "వస్తువు",
                 "vastuvula", "వస్తువుల", "battalu", "battala", "బట్టలు", "బట్టల", "kapde", "kapda", "कपड़े", "कपड़ा"],
    "customers": ["grahak", "graahak", "grahakon", "ग्राहक", "ग्राहकों", "कस्टमर", "कस्टमर्स", "కస్టమర్లు", "కస్టమర్", "customerlu",
                  "vinyogadarulu", "vinimayogadarulu", "వినియోగదారులు"],
    # unavailable demand
    "not available": ["maal nahi tha", "माल नहीं था", "dorakani", "దొరకని", "lekunda poyindi", "లేకుండా పోయింది", "khaali tha", "खाली था", "paas nahi", "paas nahin", "पास नहीं", "tha hi nahi", "thi hi nahi", "the hi nahi", "था ही नहीं", "थी ही नहीं", "थीं ही नहीं", "थे ही नहीं", "paas tha hi nahi", "daggara ledu", "daggara levu", "దగ్గర లేదు", "దగ్గర లేవు", "daggara leni", "దగ్గర లేని", "na hone ki", "न होने की", "nahi hone ki", "nahi tha", "nahin tha", "nahi thi", "nahin thi", "nahi the", "nahin the", "नहीं था", "नहीं थी", "नहीं थे",
                      "upalabdh nahi", "उपलब्ध नहीं", "available nahi", "available nahin", "nahi mila", "nahin mila", "nahi mile",
                      "नहीं मिला", "नहीं मिले", "dorakaledu", "దొరకలేదు", "ledu", "లేదు", "levu", "లేవు", "lenidi", "lenivi", "లేనివి",
                      "లేనిది", "andubatulo ledu", "andubaatulo ledu", "andubatulo levu", "అందుబాటులో లేదు", "అందుబాటులో లేవు", "leka", "లేక",
                      "lekapovadam", "lekapovadam valla", "లేకపోవడం", "లేకపోవడం వల్ల", "lenanduvalla", "lenanduna", "లేనందువల్ల",
                      "లేనందున", "leni", "లేని", "dorakaka", "దొరకక", "na hone", "na hone se", "न होने", "न होने से",
                      "nahi hone", "नहीं होने", "mila nahi", "mili nahi", "मिला नहीं", "मिली नहीं", "nahin thin", "नहीं थीं",
                      "nahi mili", "nahin mili", "नहीं मिली", "नहीं मिलीं", "nahin mile", "ledani", "ledhani", "లేదని", "levani", "లేవని",
                      "fulfil nahi", "fulfill nahi"],
    "missed": ["chhooti", "chhuti", "chhute", "chhooti", "छूटी", "छूटे", "miss ayyam", "miss ayyamu", "miss ayina", "miss ayyayi", "miss aindi", "మిస్ అయ్యాం", "మిస్ అయ్యాము", "మిస్ అయిన",
               "మిస్ అయ్యాయి", "miss hue", "miss hua", "miss ho gaye", "मिस हुए", "मिस हो गए", "chhoot gaye", "chhut gaye",
               "chhoot gaya", "छूट गए", "छूट गया", "chhoot gayi", "छूट गई"],
    "lost": ["poyayi", "poyaayi", "పోయాయి", "pogottukunnam", "పోగొట్టుకున్నాం"],
    "went away": ["wapas bhejna", "wapas bheja", "vapas bhejna", "vapas bheja", "वापस भेजना", "वापस भेजा", "lauta diya", "लौटा दिया", "mana karna pada", "manaa karna pada", "मना करना पड़ा", "mana karna padta", "मना करना पड़ता", "chale gaye", "चले गए", "chale jaate", "चले जाते", "lautana pada", "लौटाना पड़ा", "tirigi pampinchamu", "తిరిగి పంపించాం", "vellipoyina", "వెళ్ళిపోయిన", "wapas gaye", "vapas gaye", "wapas chale gaye", "वापस गए", "वापस चले गए", "laute", "लौटे", "laut gaye", "लौट गए",
                  "khali haath", "खाली हाथ", "vellipoyaru", "వెళ్ళిపోయారు", "venakki vellaru", "venakki vellaaru",
                  "వెనక్కి వెళ్ళారు", "venakki vellipoyaru", "వెనక్కి వెళ్ళిపోయారు"],
    "out of stock": ["khatam hone se", "khatm hone se", "ख़त्म होने से", "खत्म होने से", "khatam hone ki wajah", "खत्म होने की वजह", "stock nahi", "stock nahin", "स्टॉक नहीं", "stock mein nahi", "स्टॉक में नहीं", "khatam", "khatm", "khattam", "ख़त्म", "खत्म", "khatam ho gaya", "khatam ho gaye", "khatam ho gayi", "ख़त्म हो गया",
                     "खत्म हो गया", "खत्म हो गए", "aipoyindi", "ayipoyindi", "aipoyinavi", "ayipoyinavi", "అయిపోయింది", "అయిపోయినవి",
                     "అయిపోయాయి", "aipoyayi"],
    "asked for": ["poochha", "puchha", "poocha", "pucha", "puchhi", "poochhi", "poochhe", "puchhe", "पूछा", "पूछी", "पूछीं", "पूछे", "maangne", "mangne", "मांगने", "माँगने", "puchh ke", "poochh ke", "पूछ के", "पूछकर", "adige", "అడిగే", "adigina vallu", "maang", "मांग", "माँग", "maanga", "manga", "maangi", "mangi", "maange", "मांगा", "माँगा", "मांगी", "माँगी", "मांगे", "माँगे",
                  "adigaru", "adigaaru", "అడిగారు", "adigina", "అడిగిన", "adiginavi", "అడిగినవి"],
    "ask for": ["maang rahe", "माँग रहे", "मांग रहे", "maangte", "mangte", "maangta", "mangta", "मांगते", "माँगते", "मांगता", "माँगता",
                "adugutunnaru", "అడుగుతున్నారు", "adugutaru", "adugutaaru", "అడుగుతారు", "adigite", "అడిగితే"],
    "demand": ["డిమాండ్", "डिमांड"],
    # reorder / low stock
    "reorder": ["dobara order", "dubara order", "phir se order", "fir se order", "दोबारा ऑर्डर", "फिर से ऑर्डर", "री ऑर्डर", "रीऑर्डर",
                "malli order", "మళ్ళీ ఆర్డర్", "మళ్లీ ఆర్డర్", "రీఆర్డర్", "రీ ఆర్డర్"],
    "run out": ["kitne din chalega", "kitne din chalegi", "कितने दिन चलेगा", "कितने दिन चलेगी", "stock kitne din chalega",
                "स्टॉक कितने दिन चलेगा", "enni rojulu vastundi", "ఎన్ని రోజులు వస్తుంది", "stock enni rojulu", "స్టాక్ ఎన్ని రోజులు"],
    "order more": ["order bhejna", "order bhejni", "ऑर्डर भेजना", "order pampali", "order pampaali", "teppinchalsina", "teppinchaalsina", "తెప్పించాల్సిన", "teppinchalsinavi", "తెప్పించాల్సినవి", "mangwana padega", "मंगवाना पड़ेगा", "order dena hai", "ऑर्डर देना है", "order cheyala", "order cheyyala", "ఆర్డర్ చేయాలా", "ఆర్డర్ చెయ్యాలా", "teppinchala", "తెప్పించాలా", "mangana", "mangaana", "mangwana", "mangvana", "mangwaana", "mangau", "mangaun", "mangaoon", "mangwau", "mangwaun",
                   "mangwaoon", "mangwa", "mangwaye", "मंगाना", "मँगाना", "मंगवाना", "मँगवाना", "मंगाऊं", "मंगाऊँ", "मंगवाऊं",
                   "मंगवाऊँ", "मंगवा", "मंगाएं", "मंगवाएं", "order karna", "order karun", "order karu", "order karoon", "order dena",
                   "order doon", "order du", "ऑर्डर करना", "ऑर्डर करूं", "ऑर्डर करूँ", "ऑर्डर दूं", "ऑर्डर देना", "teppinchali",
                   "teppinchaali", "తెప్పించాలి", "teppinchu", "తెప్పించు", "order cheyali", "order cheyyali", "ఆర్డర్ చేయాలి",
                   "ఆర్డర్ చెయ్యాలి", "order ivvali", "ఆర్డర్ ఇవ్వాలి"],
    "wholesaler": ["thok wale", "thok wala", "thok vale", "थोक वाले", "थोक वाला", "थोक विक्रेता", "wholesale vadiki", "wholesale vaadiki"],
    "buy more": ["kharidari", "khareedari", "ख़रीदारी", "खरीदारी", "konugolu", "కొనుగోలు", "techukovali", "తెచ్చుకోవాలి", "tevali", "తేవాలి", "le aana", "ले आना", "laana padega", "लाना पड़ेगा", "lana hai", "लाना है", "konala", "konaala", "కొనాలా", "kharidna", "kharidun", "kharidoon", "kharidu", "kharide", "kharid", "khareedna", "khareedun", "खरीदना", "खरीदूं",
                 "खरीदूँ", "ख़रीदना", "ख़रीदूं", "खरीदें", "konali", "konaali", "కొనాలి", "konalsinavi", "కొనాల్సినవి", "konukovali",
                 "కొనుక్కోవాలి", "konalsindi", "కొనాల్సింది", "teesukuravali", "teesukuraavali", "tisukuravali", "తీసుకురావాలి",
                 "techchali", "techali", "తెచ్చాలి"],
    "stock up": ["dobara bharna", "dubara bharna", "दोबारा भरना", "phir se bharna", "फिर से भरना", "bharna padega", "भरना पड़ेगा", "bharwana", "भरवाना", "रीफिल", "రీఫిల్", "nimpali", "నింపాలి", "stock lana", "stock laana", "स्टॉक लाना", "stock bharna", "स्टॉक भरना", "stock nimpali", "స్టాక్ నింపాలి"],
    "running low": ["tali par", "तली पर", "tale par", "तले पर", "neeche aa gaya", "नीचे आ गया", "low chal raha", "low chal rahe", "लो चल रहा", "kam chal raha", "कम चल रहा", "thoda bacha", "थोड़ा बचा", "thoda hi bacha", "थोड़ा ही बचा", "takkuva unna", "తక్కువ ఉన్న", "thakkuva unna", "takkuvaga unna", "తక్కువగా ఉన్న", "konchame undi", "కొంచెమే ఉంది", "saripodu", "సరిపోదు", "khatam ho jayega", "khatam ho jaega", "khatam ho jayenge", "khatam ho jaenge", "खत्म हो जाएगा", "ख़त्म हो जाएगा",
                    "खत्म हो जाएंगे", "ख़त्म हो जाएँगे", "kam ho raha", "kam ho rahe", "kam ho rahi", "kam pad raha", "kam pad rahe", "kam padne wala", "kam padne wale",
                    "कम हो रहा", "कम हो रहे", "कम हो रही", "कम पड़ रहा", "कम पड़ रहे", "कम पड़ने वाला", "khatam ho raha", "khatam ho rahe",
                    "khatam ho rahi", "khatam hone wala", "khatam hone wale", "khatam hone vala", "khatam hone wali", "ख़त्म हो रहा",
                    "खत्म हो रहा", "खत्म हो रहे", "ख़त्म होने वाला", "खत्म होने वाले", "खत्म होने वाला", "खत्म होने वाली", "aipotunnayi",
                    "aipotunnai", "ayipotunnayi", "aipotundi", "ayipotundi", "aipothundi", "అయిపోతున్నాయి", "అయిపోతుంది", "aipotondi", "aipothondi", "ayipotondi", "అయిపోతోంది",
                    "aipovachu", "aipovachchu", "అయిపోవచ్చు", "takkuvaga unnayi", "takkuva unnayi", "takkuvaga unnavi",
                    "takkuvaga undi", "తక్కువగా ఉన్నాయి", "తక్కువ ఉన్నాయి", "తక్కువగా ఉన్నవి", "తక్కువగా ఉంది", "stock takkuva",
                    "takkuva stock", "stock kam", "kam stock", "stock low", "स्टॉक कम", "कम स्टॉक", "స్టాక్ తక్కువ", "తక్కువ స్టాక్", "aipotayi", "ayipotayi", "అయిపోతాయి"],
    "about to run out": ["khatam hone", "ख़त्म होने", "खत्म होने", "kagaar", "kagar", "कगार", "daggaralo", "దగ్గరలో", "khatm hone", "aipovadaniki daggaraga", "ayipovadaniki daggaraga", "అయిపోవడానికి దగ్గరగా", "aipovadaniki", "అయిపోవడానికి",
                         "khatam hone ko", "ख़त्म होने को", "खत्म होने को"],
    # negotiation
    "negotiate": ["kichkich", "kich kich", "किचकिच", "किच किच", "chikchik", "chik chik", "चिकचिक", "jhikjhik", "झिकझिक", "बार्गेन", "బార్గెన్", "rate kam karwate", "rate kam karwana", "rate kam", "रेट कम", "rate tagginchamani", "rate thagginchamani", "రేట్ తగ్గించమని", "ప్రెషర్ పెట్టే", "mol bhav", "molbhav", "mol bhaav", "मोल भाव", "मोलभाव", "bhav tav", "bhaav taav", "भाव ताव", "beram", "beraalu",
                  "beralu", "బేరం", "బేరాలు", "beram aadu", "beramaadu", "beramaade", "beramadu", "beramade", "beramaadutaru",
                  "beramaadevaru", "బేరమాడే", "బేరమాడతారు", "బేరమాడుతారు", "బేరమాడేవారు", "beram chestaru", "beram chese",
                  "బేరం చేస్తారు", "బేరం చేసే", "bera aade", "bera aadu", "bera aadutaru", "bera aadevaru", "bera aadevallu",
                  "bera chese", "bera chestaru", "beram aade", "behas", "bahas", "behes", "बहस", "hujjat", "हुज्जत", "vaadinchedi", "vaadistaru", "vadistaru",
                  "వాదించేది", "వాదిస్తారు", "vaadana", "వాదన"],
    "discount": ["sasta", "saste", "sasti", "सस्ता", "सस्ते", "सस्ती", "kam daam", "कम दाम", "kam paise", "कम पैसे", "takkuva dharaku", "తక్కువ ధరకు", "dhara tagginchamani", "ధర తగ్గించమని", "chhoot", "chhut", "choot", "छूट", "kam karo", "kam kar", "kam karne", "kam karwa", "kam karwate", "kam karvate",
                 "kam karwana", "कम करो", "कम कर", "कम करने", "कम करवाते", "daam kam", "दाम कम", "डिस्काउंट", "taggimpu", "తగ్గింపు",
                 "tagginchu", "tagginchandi", "tagginchamani", "తగ్గించమని", "తగ్గించండి", "takkuva cheyyandi", "డిస్కౌంట్"],
    "about": ["baare mein", "bare mein", "baare me", "bare me", "बारे में", "gurinchi", "గురించి"],
    "which": ["edi", "ఏది", "yedi", "ediga", "kaun se", "kaun sa", "kaun si", "kon se", "kon sa", "kon si", "कौन से", "कौन सा", "कौन सी", "kaunse", "kaunsa", "kaunsi",
              "konse", "konsa", "konsi", "कौनसे", "कौनसा", "कौनसी", "kis", "किस", "kin", "किन", "ఏ", "evi", "ఏవి"],
    "who": ["kaun", "kon", "koun", "कौन", "kisne", "किसने", "evaru", "evvaru", "ఎవరు", "ఎవ్వరు", "evarevaru", "ఎవరెవరు", "kaun kaun",
            "कौन कौन", "kis kis ne", "किस किस ने"],
    "who owns": ["kiske paas", "किसके पास", "kiski zimmedari", "किसकी ज़िम्मेदारी", "किसकी जिम्मेदारी", "kaun karega", "कौन करेगा",
                 "kaun dekhega", "कौन देखेगा", "evaru chestaru", "ఎవరు చేస్తారు", "evari baadhyata", "evari badhyata", "ఎవరి బాధ్యత"],
    # decisions
    "decisions": ["faisla", "faisle", "faislon", "faisala", "फैसला", "फ़ैसला", "फैसले", "फ़ैसले", "फैसलों", "फ़ैसलों", "nirnay", "nirnaya",
                  "निर्णय", "निर्णयों", "डिसीजन", "डिसिशन", "nirnayam", "nirnayalu", "నిర్ణయం", "నిర్ణయాలు", "tirmanam", "theermanam",
                  "తీర్మానం", "తీర్మానాలు", "decisionlu", "డెసిషన్", "డెసిషన్లు", "డిసిషన్", "డిసిషన్లు"],
    "decided": ["tay kiya", "tay kiye", "tay hua", "tay hue", "tai kiya", "tai hua", "तय किया", "तय किए", "तय किये", "तय हुआ", "तय हुए",
                "decide kiya", "decide kiye", "decide hua", "decide hue", "faisla kiya", "faisla liya", "faisle liye", "फैसला किया",
                "फैसला लिया", "फ़ैसला लिया", "फैसले लिए", "फ़ैसले लिए", "nirnayinchamu", "nirnayinchaam", "nirnayinchindi",
                "nirnayincharu", "nirnayinchaaru", "నిర్ణయించాం", "నిర్ణయించాము", "నిర్ణయించింది", "నిర్ణయించారు", "decide chesam",
                "decide chesamu", "decide chesaamu", "decide chesaru", "decide chesindi", "తీర్మానించాం", "తీర్మానించారు",
                "nirnayam teesukunnam", "nirnayam tisukunnam", "నిర్ణయం తీసుకున్నాం", "నిర్ణయాలు తీసుకున్నాం"],
    "approved": ["पास किए", "पास किया", "pakka kiya", "pakka kiye", "पक्का किया", "पक्के किए", "kharaaru chesina", "ఖరారు చేసిన", "sammatinchanu", "సమ్మతించాను", "ok ayina", "ఓకే అయిన", "hari jhandi", "हरी झंडी", "okay kiye", "okay kiya", "ok kiye", "ok kiya", "okay ki", "ok ki", "ओके किया", "ओके किए", "ओके की", "haan bola", "हाँ बोला", "हां बोला", "ok chesina", "okay chesina", "ok chesanu", "okay chesanu", "ఓకే చేసిన", "ఓకే చేశాను", "ఓకే చేసాను", "sweekar kiya", "स्वीकार किया", "sammati", "सहमति", "manzoori", "manjuri", "मंज़ूरी", "मंजूरी", "manzooriyan", "मंज़ूरियाँ", "मंजूरियां", "मंज़ूरियां", "amodam", "ఆమోదం", "approve kiye", "approve kiya", "approve ki", "manzoor", "manjoor", "मंज़ूर", "मंजूर", "manzoor kiya",
                 "manzoor kiye", "मंज़ूर किया", "मंज़ूर किए", "मंज़ूर की", "मंजूर की", "oppukunnanu", "oppukunna", "oppukunnam", "ఒప్పుకున్నాను",
                 "ఒప్పుకున్నా", "ఒప్పుకున్న", "ఒప్పుకున్నాం", "okay cheppanu", "ok cheppanu", "okay chepanu", "okay chesanu", "ఓకే చెప్పాను",
                 "amodinchanu", "aamodinchanu", "ఆమోదించాను", "amodinchina", "ఆమోదించిన", "haan kaha", "हाँ कहा", "हां कहा",
                 "approve chesanu", "approve chesina"],
    "pending approval": ["oppukoni", "ఒప్పుకోని", "oppukoledu", "ఒప్పుకోలేదు", "manzoor nahi", "मंज़ूर नहीं", "मंजूर नहीं",
                         "approve nahi", "amodinchani", "ఆమోదించని", "amodinchalsina", "aamodinchalsina", "ఆమోదించాల్సిన",
                         "approve cheyalsina", "approve cheyyalsina", "manzoor hone", "मंज़ूर होने", "मंजूर होने", "approve hone"],
    "rejected": ["తిరస్కరించాము", "తిరస్కరించాం", "తిరస్కరించిన", "tiraskarinchamu", "tiraskarinchaamu", "tiraskarinchina", "khaarij", "kharij",
 "ख़ारिज", "खारिज", "naamanzoor", "namanzoor", "नामंज़ूर", "नामंजूर", "tiraskarana", "తిరస్కరణ", "radd", "रद्द", "radd kiye", "radd kiya", "रद्द किए", "रद्द किया", "reject kiye", "reject kiya", "mana kiya", "manaa kiya",
                 "मना किया", "tiraskarinchina", "తిరస్కరించిన", "tiraskarinchanu", "తిరస్కరించాను", "reject chesina", "reject chesanu",
                 "vaddannanu", "వద్దన్నాను",
                 # refused / turned down (a price, a proposal): "bhaav mana kiye", "vaddanna dharalu", "प्रस्ताव ठुकराए"
                 "mana kiye", "manaa kiye", "मना किए", "मना किये", "mana kar diye", "mana kar diya", "मना कर दिए", "मना कर दिया",
                 "thukraya", "thukraye", "thukra diya", "thukra diye", "ठुकराया", "ठुकराए", "ठुकराये", "ठुकरा दिया", "ठुकरा दिए",
                 "kaadanna", "కాదన్న", "తిరస్కరించారు"],
    "deals": ["saude", "sauda", "saudon", "सौदे", "सौदा", "सौदों"],
    "left": ["bacha", "bachi", "bache", "बचा", "बची", "बचे"],
    "pending": ["latki", "latke", "latka", "लटकी", "लटके", "लटका", "atke pade", "अटके पड़े", "ruka hua", "ruke hue", "रुका हुआ", "रुके हुए", "aagipoyinavi", "ఆగిపోయినవి", "aagi unnavi", "ఆగి ఉన్నవి", "lambit", "लंबित", "atke hue", "atka hua", "atke", "अटके हुए", "अटका हुआ", "अटके", "पेंडिंग", "పెండింగ్", "pendinglo",
                "aagipoyina", "ఆగిపోయిన"],
    "still": ["abhi tak", "ab tak", "अभी तक", "अब तक", "abhi bhi", "अभी भी", "inka", "inkaa", "ఇంకా"],
    # recurring problems
    "again and again": ["roz roz", "रोज़ रोज़", "रोज रोज", "phir se wahi", "फिर से वही", "roju roju", "రోజు రోజు", "prati roju", "ప్రతి రోజు", "eppudu choosina", "ఎప్పుడు చూసినా", "tarachuga", "taruchuga", "తరచుగా", "tarachu", "తరచు", "aksar", "अक्सर", "prathi saari", "prati saari", "ప్రతి సారి", "ప్రతిసారి", "har dafa", "हर दफा", "हर दफ़ा", "baar baar", "bar bar", "बार बार", "har baar", "हर बार", "baarambaar", "barambar", "बारंबार", "hamesha",
                        "हमेशा", "malli malli", "మళ్ళీ మళ్ళీ", "మళ్లీ మళ్లీ", "pade pade", "పదే పదే", "tirigi tirigi", "marala marala",
                        "మరల మరల"],
    # a recurrence marker on its own is not a problem ("har hafte kitna becha" is sales); with a problem it is recurring
    "every week": ["har hafte", "har hafta", "har haftay", "har week", "हर हफ्ते", "हर हफ़्ते", "हर सप्ताह", "prathi vaaram", "prati vaaram",
                   "prathi varam", "prati varam", "prathi week", "prati week", "ప్రతి వారం", "ప్రతివారం"],
    "every day": ["har din", "har roz", "har roj", "हर दिन", "हर रोज़", "हर रोज", "prathi dinam", "ప్రతి దినం"],
    "every meeting": ["har meeting", "हर meeting", "हर मीटिंग", "prathi meeting", "prati meeting", "ప్రతి meeting", "ప్రతి మీటింగ్",
                      "ప్రతి మీటింగ్‌లో", "prathi meeting lo", "har baithak", "हर बैठक"],
    "every month": ["har mahine", "har mahina", "har month", "हर महीने", "हर महीना", "prathi nela", "prati nela", "ప్రతి నెల", "prathi month"],
    # a decision put off / postponed (taal-na, vaayida)
    "postponed": ["taal diye", "taal diya", "taal di", "taal dete", "taal rahe", "taal raha", "taal rahi", "taalte", "taalna", "taal dena",
                  "taale gaye", "taala gaya", "taali gayi", "टाल दिए", "टाल दिया", "टाल दी", "टाल देते", "टाल रहे", "टाल रहा", "टालते",
                  "टालना", "टाले गए", "टाला गया", "टाली गई", "taal matol", "taalmatol", "टालमटोल", "aage khisak", "aage khiska",
                  "aage khisakte", "aage khiske", "आगे खिसक", "आगे खिसका", "आगे खिसके", "aage badha diye", "aage badha diya", "tal jaate", "tal jate", "tal jaata", "tal gaye", "tal gaya", "टल जाते",
                  "टल जाता", "टल जाती", "टल गए", "टल गया", "टल रहे", "vayida padutunna", "vaayida padutunna", "వాయిదా పడుతున్న",
                  "आगे बढ़ा दिए", "आगे बढ़ा दिया", "vaayida", "vayida", "vaaida", "vaayidaa", "వాయిదా", "vayida vesam", "vaayida vesina",
                  "వాయిదా వేసిన"],
    "recurring": ["punaravrutam", "punaravritam", "పునరావృతం", "punaravriti", "पुनरावृत्ति"],
    "problems": ["masla", "masle", "maslaa", "मसला", "मसले", "thappu", "tappu", "తప్పు", "tappulu", "thappulu", "తప్పులు", "galti", "galati", "गलती", "ग़लती", "galtiyan", "गलतियाँ", "गलतियां", "shikayat", "shikaayat", "शिकायत", "शिकायतें", "phiryadu", "ఫిర్యాదు", "ఫిర్యాదులు", "lafda", "लफड़ा", "jhanjhat", "झंझट", "jhamela", "झमेला", "dikkat", "dikkatein", "dikkaten", "दिक्कत", "दिक्कतें", "samasya", "samasyayen", "samasyaen", "समस्या", "समस्याएं",
                 "समस्याएँ", "pareshani", "pareshaani", "परेशानी", "परेशानियां", "mushkil", "मुश्किल", "gadbad", "garbad", "गड़बड़",
                 "प्रॉब्लम", "प्रॉब्लम्स", "इश्यू", "samasyalu", "సమస్యలు", "సమస్య", "ibbandi", "ibbandulu", "ఇబ్బంది", "ఇబ్బందులు",
                 "problemlu", "ప్రాబ్లమ్స్", "ప్రాబ్లమ్", "ప్రాబ్లంలు", "issuelu", "ఇష్యూలు"],
    # attention
    "focus": ["drushti", "drishti", "దృష్టి", "दृष्टि"],
    "attention": ["dhyan", "dhyaan", "ध्यान", "gaur", "ग़ौर", "gamaninchali", "gamaninchaali", "గమనించాలి", "dhyasa", "ధ్యాస",
                  "shraddha", "శ్రద్ధ", "pattinchukovali", "పట్టించుకోవాలి", "chusukovali", "choosukovali", "చూసుకోవాలి"],
    "urgent": ["tatkaal", "tatkal", "तत्काल", "fatafat", "फटाफट", "ventane", "వెంటనే", "fauran", "फ़ौरन", "फौरन", "atyavasaramaina", "అత్యవసరమైన", "jaldi se", "abhi ke abhi", "अभी के अभी", "ippatikippudu", "ఇప్పటికిప్పుడు", "zaruri", "zaroori", "jaruri", "jaroori", "जरूरी", "ज़रूरी", "turant", "तुरंत", "avasaram", "avasaramaina", "అవసరమైన",
               "atyavasaram", "అత్యవసరం", "urgentga"],
    "priority": ["mukhyamaina", "ముఖ్యమైన", "mukhyam", "ముఖ్యం", "pradhanyata", "प्राथमिकता", "prathamikta", "प्राथमिकताएँ",
                 "प्राथमिकताएं", "prathamiktayen", "pradhanyatalu", "ప్రాధాన్యతలు", "ప్రాధాన్యత"],
    "before opening": ["dukaan kholne se pehle", "dukan kholne se pehle", "dukaan kholne se pahle", "kholne se pehle", "kholne se pahle",
                       "खोलने से पहले", "dukaan kholte hi", "kholte hi", "खोलते ही", "shuru karne se pehle", "शुरू करने से पहले",
                       "open karne se pehle", "terichey mundu", "teriche mundu", "terache mundu", "terichemundu", "తెరిచే ముందు",
                       "teravadaniki mundu", "తెరవడానికి ముందు", "modalupettadaniki mundu", "మొదలుపెట్టడానికి ముందు"],
    "first thing in the morning": ["subah subah", "सुबह सुबह", "subah sabse pehle", "सुबह सबसे पहले", "poddunne", "poddhune", "పొద్దున్నే"],
    "deal with": ["sambhalna", "sambhaalna", "संभालना", "सँभालना"],
    "what should i": ["dekh lena chahiye", "देख लेना चाहिए", "dekh loon", "dekh lun", "देख लूं", "देख लूँ", "check karun", "check karu",
                      "check karoon", "check karna hai", "check karna chahiye", "चेक करूं", "चेक करना है", "chudalsindi", "choodalsindi", "చూడాల్సింది", "chudalsinavi", "చూడాల్సినవి", "cheyalsindi", "cheyyalsindi", "చేయాల్సింది", "చెయ్యాల్సింది", "dekhna hai", "देखना है", "kya dekhna hai", "क्या देखना है", "karna chahiye", "करना चाहिए", "kya karun", "kya karu", "kya karoon", "kya karna chahiye", "kya karna hai", "क्या करूं", "क्या करूँ",
                      "क्या करना चाहिए", "क्या करना है", "emi cheyali", "em cheyali", "enti cheyali", "emi cheyyali", "em cheyyali",
                      "ఏమి చేయాలి", "ఏం చేయాలి", "ఏమి చెయ్యాలి", "ఏం చెయ్యాలి", "emi chudali", "em chudali", "ఏమి చూడాలి", "ఏం చూడాలి", "kya dekhna chahiye", "क्या देखना चाहिए", "dekhna chahiye",
                      "देखना चाहिए", "kya dekhun", "क्या देखूं", "chudali", "choodali", "చూడాలి"],
    # product questions
    "price of": ["रेट", "రేట్", "daam pe", "दाम पर", "daam", "dam", "दाम", "keemat", "kimat", "qeemat", "कीमत", "क़ीमत", "bhav", "bhaav", "भाव", "kitne ka", "kitne ki",
                 "कितने का", "कितने की", "dhara", "ధర", "dharalu", "ధరలు", "vela", "వెల"],
    "how much": ["entha", "enta", "ఎంత"],
    "how many": ["enni", "ఎన్ని"],
    "stock of": ["stock kitna", "kitna stock", "stock kitne", "स्टॉक कितना", "कितना स्टॉक", "stock entha", "entha stock", "stock enta",
                 "స్టాక్ ఎంత", "ఎంత స్టాక్", "enni unnayi", "ఎన్ని ఉన్నాయి", "kitna bacha", "kitne bache", "कितना बचा", "कितने बचे"],
    "how is it selling": ["kaisa bik raha", "kaise bik rahe", "kaisi bik rahi", "कैसा बिक रहा", "कैसे बिक रहे", "कैसी बिक रही",
                          "ela ammudupotundi", "ela ammudavutondi", "ela ammudavutundi", "ela ammutundi", "ela ammutunnayi", "ela ammudavutunnayi", "ela ammudupotunnayi",
                          "ఎలా అమ్ముడవుతోంది", "ఎలా అమ్ముడుపోతోంది", "ఎలా అమ్ముడవుతున్నాయి", "ఎలా అమ్ముతోంది"],
    # meetings
    "meeting": ["baithak", "baithaq", "बैठक", "बैठकों", "मीटिंग", "मीटिंगों", "samavesham", "samavesam", "సమావేశం", "మీటింగ్"],
    "tasks": ["kamkaaj", "कामकाज", "टास्क", "टास्क्स", "panulu", "పనులు", "pani", "పని", "taskulu", "టాస్క్‌లు", "టాస్క్స్",
              "టాస్క్"],
    "overdue": ["der se", "देर से", "der ho gayi", "देर हो गई", "late ho gaye", "late ho gaya", "लेट", "deadline nikal gayi",
                "deadline nikal gaya", "deadline nikal gaye", "डेडलाइन निकल गई", "डेडलाइन निकल गयी", "samay seema paar", "समय सीमा पार",
                "ओवरड्यू", "aalasyam", "alasyam", "ఆలస్యం", "aalasyamaina", "alasyamaina", "ఆలస్యమైన", "gaduvu daatina",
                "gaduvu dhatina", "గడువు దాటిన", "gaduvu daatinavi", "గడువు దాటినవి", "gaduvu daatayi", "gaduvu datayi", "గడువు దాటాయి", "gaduvu mugisina", "గడువు ముగిసిన",
                "deadline daatina", "late ayina", "లేట్ అయిన", "ఓవర్‌డ్యూ", "deadline nikalne ke baad", "डेडलाइन निकलने के बाद",
                "deadline निकलने के बाद", "deadline nikalne ke baad bhi", "deadline निकलने के बाद भी"],
    "deadline": ["डेडलाइन क्रॉस", "samay seema", "समय सीमा", "समयसीमा", "डेडलाइन", "gaduvu", "గడువు", "డెడ్‌లైన్"],
    "discussed": ["charcha", "चर्चा", "baat hui", "बात हुई", "charchinchamu", "charchinchaam", "చర్చించాం", "చర్చించాము", "charcha",
                  "చర్చ", "matladukunnam", "మాట్లాడుకున్నాం", "matladam", "మాట్లాడాం"],
    # a deadline day: "Meera ko शुक्रवार tak", "మీరా శుక్రవారం లోపు" (who has to do what by when is a meeting question)
    "monday": ["somvar", "somvaar", "सोमवार", "somavaram", "somavaaram", "సోమవారం"],
    "tuesday": ["mangalvar", "mangalvaar", "मंगलवार", "mangalavaram", "mangalavaaram", "మంగళవారం"],
    "wednesday": ["budhvar", "budhvaar", "बुधवार", "budhavaram", "budhavaaram", "బుధవారం"],
    "thursday": ["guruvar", "guruvaar", "गुरुवार", "brihaspativar", "बृहस्पतिवार", "guruvaram", "guruvaaram", "గురువారం"],
    "friday": ["shukravar", "shukravaar", "sukravar", "शुक्रवार", "sukravaram", "shukravaram", "sukravaaram", "శుక్రవారం"],
    "saturday": ["shanivar", "shanivaar", "शनिवार", "shanivaram", "sanivaram", "sanivaaram", "శనివారం"],
    "sunday": ["ravivar", "ravivaar", "रविवार", "itvaar", "itwar", "इतवार", "aadivaram", "adivaram", "aadivaaram", "ఆదివారం"],
    "owner": ["zimmedar", "zimmedaar", "ज़िम्मेदार", "जिम्मेदार", "baadhyata", "badhyata", "బాధ్యత"],
    # topics Sunday keeps no records of (answered as such, never guessed)
    "credit": ["udhaar", "udhar", "udhaari", "udhari", "उधार", "उधारी", "appu", "అప్పు", "appulu", "అప్పులు"],
    "expenses": ["kharcha", "kharch", "kharche", "kharchaa", "खर्चा", "खर्च", "खर्चे", "kharchu", "kharchulu", "ఖర్చు", "ఖర్చులు"],
    # vague "how are things" words: a question with nothing more specific gets a clarification, not a guess
    "status": ["haal", "हाल", "haal chaal", "हाल चाल", "scene", "सीन", "paristhiti", "paristiti", "పరిస్థితి", "sangathi", "sangati",
               "సంగతి", "vishayam", "విషయం"],
    "kg": ["kilolu", "కిలోలు", "kilo", "किलो"],
    # loanwords written in script
    "stock": ["स्टॉक", "స్టాక్"],
    "confirmed": ["कन्फर्म", "కన్ఫర్మ్"],
    "order": ["ऑर्डर", "आर्डर", "ఆర్డర్", "aadar", "ordarlu", "ఆర్డర్లు", "orderlu", "ऑर्डरों", "ఆర్డర్ల", "ordarla", "orderla"],
}
# number words: only read as numbers right before a unit word ("do hafte", "saat din", "రెండు వారాలు")
NUMBERS: dict[int, list[str]] = {
    1: ["ek", "एक", "okati", "oka", "ఒకటి", "ఒక"], 2: ["do", "दो", "rendu", "రెండు"], 3: ["teen", "तीन", "moodu", "mudu", "మూడు"],
    4: ["chaar", "char", "चार", "naalugu", "nalugu", "నాలుగు"], 5: ["paanch", "panch", "पांच", "पाँच", "aidu", "ayidu", "ఐదు"],
    6: ["chhe", "chhah", "छह", "छः", "aaru", "ఆరు"], 7: ["saat", "सात", "edu", "eedu", "ఏడు"], 8: ["aath", "आठ", "enimidi", "ఎనిమిది"], 9: ["nau", "नौ", "tommidi", "తొమ్మిది"],
    10: ["das", "दस", "padi", "పది"], 20: ["bees", "बीस", "iravai", "iruvai", "ఇరవై"],
    14: ["chaudah", "chaudha", "चौदह", "padhnalugu", "padnalugu", "పద్నాలుగు"], 15: ["pandrah", "पंद्रह", "padihenu", "పదిహేను"],
    30: ["tees", "तीस", "muppai", "muppay", "ముప్పై", "ముప్ఫై"],
}
_UNITS = {"days": "days", "week": "weeks", "month": "months"}
# words told apart from other words only by vowel length or a dot, which skeletons ignore: matched by exact spelling only
# ("kaam" = work / tasks, but "kam" = less; "बढ़ा" = increased, but "bada" = big and "baad" = after)
EXACT_ONLY: dict[str, str] = {"kaam": "tasks", "काम": "tasks", "kaamon": "tasks", "कामों": "tasks", "kamon": "tasks",
                              # "to order" (मँगाना) and "to ask for" (माँगना) share a spelling skeleton: the exact forms decide
                              **{unicodedata.normalize("NFC", w): "order more" for w in (
                                  "मँगाने", "मंगाने", "मँगवाने", "मंगवाने", "mangaane", "mangane", "mangwaane", "mangwane", "mangvane")},

                              **{unicodedata.normalize("NFC", w): "increased" for w in ("बढ़ा", "बढ़ी", "बढ़े", "बढा", "बढी", "बढे")}}

# Telugu postpositions / plural endings and Hindi plural endings, stripped from a word that is otherwise unknown
# ("meetinglo" -> "meeting", "decisionlu" -> "decision", "మీటింగ్‌లో" -> "మీటింగ్").
_SUFFIXES = ("loni", "lonu", "ulu", "ulo", "lu", "lo", "ki", "ku", "ni", "nu", "tho", "to", "on")
_ROMAN_SUFFIXES = ("loni", "lonu", "ulu", "ulo", "lu", "lo", "tho", "to")  # romanised Telugu endings ("vaaramlo", "nelalo")
# English words that Hinglish / Tenglish speakers inflect with those suffixes
LOANWORDS = {"meeting", "meetings", "pending", "stock", "order", "orders", "decision", "decisions", "task", "tasks", "sale", "sales",
             "product", "products", "week", "month", "customer", "customers", "discount", "problem", "problems", "deadline", "item",
             "items", "revenue", "issue", "issues", "action"}

# kal: tense of the other words decides the day
_PAST = ["tha", "thi", "the", "hua", "hui", "hue", "huye", "kiya", "kiye", "liya", "liye", "becha", "beche", "bechi", "bika", "biki",
         "bike", "mila", "mili", "mile", "aaya", "aayi", "aaye", "gaya", "gayi", "gaye", "maanga", "थे", "था", "थी", "हुआ", "हुई",
         "हुए", "किया", "किए", "लिया", "लिए", "बेचा", "बेचे", "बेची", "बिका", "बिकी", "बिके", "मिला", "मिली", "मिले", "आया", "आई",
         "आए", "गया", "गई", "गए", "मांगा"]
_FUTURE = ["hoga", "hogi", "honge", "karna", "karni", "karne", "karenge", "karunga", "karungi", "karoon", "karun", "chahiye", "lana",
           "mangana", "mangwana", "padega", "padegi", "padenge", "पड़ेगा", "पड़ेगी", "aayega", "aayegi", "bikega", "bikegi", "bikenge", "jayega", "jaega", "dena", "होगा", "होगी", "होंगे",
           "करना", "करनी", "करने", "करेंगे", "करूंगा", "करूं", "चाहिए", "लाना", "मंगाना", "मंगवाना", "आएगा", "आएगी", "बिकेगा",
           "बिकेगी", "बिकेंगे", "जाएगा", "देना"]
_KAL = {"kal", "kall", "kl", "कल"}
_PARSO = {"parso", "parson", "parsoon", "परसों", "परसो"}
_KAM = {"kam", "कम", "takkuva", "thakkuva", "takkuvaga", "తక్కువ", "తక్కువగా"}
_BAAKI = {"baaki", "baki", "baqi", "बाकी", "बाक़ी", "baaqi"}
_SALES_GLOSSES = {"sales", "sold", "earning", "income", "revenue"}
_NEGOTIATION_GLOSSES = {"asked for", "ask for", "negotiate", "price of"}
_DECISION_GLOSSES = {"decisions", "decided", "approved", "pending approval", "rejected", "deals", "negotiate"}
_UNSUPPORTED = {"credit", "expenses"}
_CONTEXT_WORDS = _KAL | _PARSO | _KAM | _BAAKI

# ───────────── language identification lexicons ─────────────
# English lexicon (language identification): common English function words, question words, business / shop vocabulary and
# frequent verbs. A Latin-script question is identified as English from token-level evidence (see `identify`), not by
# excluding words one by one; inside a Hindi / Telugu question the same lexicon stops an English word from being matched
# fuzzily to a Hindi / Telugu spelling ("well" is never Telugu "vela" = price).
EN_LEX = set("""a about above across after again against all almost along already also although always am among amount an and
another any anyone anything are around as ask asked asking asks at available average away back bad based be became because
become been before being below best better between big bigger biggest both bought bring brought but buy buying by call called
came can cannot cant could couldnt day days did didnt do does doesnt doing done dont down during each early either else enough
even ever every everything fall fell few find first for from full gave get gets getting give given go goes going gone good got
had hadnt has hasnt have havent having he hello help her here high higher highest him his how however i if in into is isnt it
its itself just keep keeps kept know last late later least left less let like little long look looking lot lots low lower made
main make makes making many may maybe me might mine more most much must my need needed needs never new next no none nor not
nothing now of off often old on once one only open or other others our out over own part past per please put quite rather
really right same saw say said see seem seen several shall she should show showed shown since so some someone something soon
still such sure take taken tell than thank thanks that the their them then there these they thing things think this those
though through till to today told too took top total under until up upon us use used very want wanted was wasnt way we well
went were what whats when where whether which while who whole whom whose why will with within without won wont would yes yet
you your yours yesterday tomorrow week weeks month months year years hour hours morning evening night time times date
monday tuesday wednesday thursday friday saturday sunday january february march april june july august september october
november december
sale sales sell sells selling sold seller revenue income earning earnings turnover profit profits margin margins money cash
price prices pricing cost costs costly cheap expensive discount discounts offer offers deal deals bargain bargains negotiate
negotiates negotiated negotiation negotiations haggle customer customers buyer buyers client clients supplier suppliers vendor
store shop shops counter market product products item items goods stock stocks inventory order orders reorder restock
replenish purchase purchases quantity unit units pack packs piece pieces kg litre litres liter metre meter packet tray
decision decisions decide decided approve approved approval reject rejected confirm confirmed pending cancel cancelled
problem problems issue issues trouble recurring repeat repeated repeatedly again pattern patterns attention focus priority
priorities urgent important today task tasks action actions meeting meetings deadline deadlines overdue owner owners owns
assigned discussed follow followup question questions answer report summary note notes record records memory change changed
changes compare compared comparison increase increased decrease decreased drop dropped grow grew growth rise rose declined
decline running run runs ran unavailable demand requested request requests asked
business businesses company team staff employee employees manager owner shopkeeper delivery courier contract payment
payments paid pay credit expense expenses bill bills invoice weather joke cricket match win play game news movie song
hi hey bye ok okay yeah sir madam bro boss miss missed scene pad bar dam sari mat tab thin char earn list rate collection
gate gates park warm shell shells stack stacks bench tend tends well dice mango mangoes cons conn dict big small
""".split())
ENGLISH_COMMON = EN_LEX  # (older name)
_EN_SUFFIX = re.compile(r"[a-z]{3,}(?:ing|ed|tion|tions|sion|ness|ment|ments|ly|ies|ers|est|able|ful|less|ous|ive)$")

# Romanised Hindi and Telugu: frequent function words and question words (the strongest per-token evidence); every
# romanised spelling in VOCAB / NUMBERS is added to these lexicons at import (tagged Hindi or Telugu when the vocabulary
# lists a Devanagari or Telugu-script word with the same skeleton, otherwise counted as "Hindi or Telugu").
HI_WORDS = set("""kya kyaa kaun kaunsa kaunse kaunsi kitna kitne kitni kab kahan kaise kaisa kaisi hai hain hun hoon ho tha thi
the thin hua hui hue mein mai main mujhe mujhko hume humein humne hamne maine meine aap aapne aapko tum tumne kripya zara aur bhi
abhi kuch koi raha rahe rahi rha karna karo kiya kiye kiyi liya liye diya diye hona hoga hogi honge chahiye sakta sakte sakti
yeh ye woh wo kis kisi kisko kiska kiski sab sabhi saare saara ka ki ke ko se par pe jo jab tab ne na nahi nahin mat bhai yaar
ji wala wale wali waale gaya gaye gayi apna apni apne mera meri mere hamara hamare humare hamari unka unki unke aaj kal parso
ab toh bas sirf wahi yahi kaam batana batao bataiye dikhao aaya aayi aaye jaata jaati jaate aati aata aate chal chalo dena
lena leke dekhna dekho karte karta karti hota hoti hote bahut zyada jyada kam kitna
ktna ktne ktni kia kyu kb kese nhi nai hy hn mko mujhko humko hamko hum pada padega padta chahie chaiye
zara jara thoda thodi bata batado dikha dikhado wo vo jo jis jiske jinke jinki log logon logo""".split())
TE_WORDS = set("""enti emiti emi em ela elaa enni entha enta evaru evari evariki evarini eppudu ekkada edi evi ee aa lo ki ku
nenu naaku naku na meeru mee manam mana memu maaku undi unnayi unnadi unna unnai unnaya unnara unnaru ayindi ayina ayyindi
jarigindi jarigayi chesam chesamu chesaru chesina chesanu cheppandi cheppu cheppanu gurinchi kosam kuda kooda inka inkaa ippudu
anni emaina emanna kaani kani ledu levu leni valla daggara meeda mundu ade adi idi prathi prati andi garu cheyali cheyyali
cheyalsina cheyalsinavi vachayi vacchayi vastundi vastunnayi vastondi ivala ninna monna repu ellundi deni dheeni dhaniki
emo kada kadaa avunu ledha leda undha unda anna migili migilayi migilindi migilina migilunnayi migilipoyayi
daani dani dhaani daaniki daniki deeniki dheeniki danni daanni deenni vaadi vaadu vaadiki aame aameki aayana""".split())
# Romanised Hindi / Telugu function words: never meaningful as a meeting-search topic.
FUNCTION_WORDS = set("""kya kaun kaunsa kaunse kaunsi kitna kitne kitni kab kahan kaise kaisa kaisi hai hain tha thi the hua hui
hue mein main mai mujhe hume humne hamne maine aap aapne please kripya zara batao bataiye bataye bataen dikhao par aur bhi abhi
kuch koi wala wale wali raha rahe rahi karna karo kiya kiye liya liye diya hona hoga chahiye sakta sakte yeh woh kis kisi sab
sabhi saare baare bare unka unki mera meri hamara hamari apna apni kal kab enti emiti emi ela enni entha evaru eppudu ekkada edi
evi lo mana manam nenu naaku naku meeru mee cheppandi cheppu dayachesi andi garu undi unnayi unnadi unna ayindi jarigindi chesam
chesamu chesaru chesina gurinchi kosam kuda kooda inka ippudu anni emaina emanna""".split())


@dataclass
class LangID:
    """Language identification of a question: script, the language read from token-level evidence, and how sure."""
    script: str                    # latin | devanagari | telugu | mixed
    lang: str                      # en | hi | te | indic (Hindi or Telugu, undecided)
    english: bool                  # confidently English: the question is read as English, untouched
    confidence: float              # share of the winning side (English vs Hindi / Telugu) in the token evidence, 0..1
    scores: dict = field(default_factory=dict)  # {"en", "hi", "te", "indic"} evidence weights
    strong: float = 0.0            # Hindi / Telugu evidence from exact lexicon words or script (not fuzzy)
    fuzzy: float = 0.0             # Hindi / Telugu evidence from fuzzy (skeleton / suffix / stem) matches only

    @property
    def family(self) -> str:
        """Language family for replies: hi / te / en."""
        return self.lang if self.lang in ("hi", "te", "en") else "hi" if self.scores.get("hi", 0) >= self.scores.get("te", 0) else "te"


@dataclass
class Normalised:
    text: str                       # the gloss (the original lower-cased text when nothing was recognised)
    original: str = ""              # the question, lower-cased, whitespace collapsed
    indic: bool = False             # Hindi / Telugu recognised (script or vocabulary)
    script: str = "latin"           # latin | devanagari | telugu | mixed
    kal: str | None = None          # "yesterday" / "tomorrow" when the question said "kal"
    kal_ambiguous: bool = False     # "kal" with no tense cue (read as yesterday)
    glosses: list[str] = field(default_factory=list)
    lang: LangID | None = None      # language identification (see identify)
    parso: str | None = None        # "day before yesterday" / "day after tomorrow" when the question said "parso" (Hindi)
    parso_ambiguous: bool = False
    unsupported: list[str] = field(default_factory=list)  # topics Sunday keeps no records of ("credit", "expenses")
    names: list[str] = field(default_factory=list)  # words that look like a person's name (see person_names)


def _light(tok: str) -> str:
    return unicodedata.normalize("NFC", tok.lower()).translate(_ZW)


def _key(tok: str) -> str:
    return skeleton(translit(_light(tok)))


def _build():
    phrases: dict[tuple, str] = {}
    exact: dict[tuple, set] = {}
    for gloss, variants in VOCAB.items():
        for v in variants:
            toks = [t for _, _, t in _tokens(_light(v))]
            key = tuple(_key(t) for t in toks)
            if not all(key):
                raise ValueError(f"empty skeleton in vocabulary entry {v!r}")
            if phrases.get(key, gloss) != gloss:
                raise ValueError(f"vocabulary clash: {v!r} -> {gloss!r} and {phrases[key]!r}")
            phrases[key] = gloss
            exact.setdefault(key, set()).add(tuple(_light(t) for t in toks))
    numbers = {}
    for n, vs in NUMBERS.items():
        for v in vs:
            numbers[_key(v)] = n
    return phrases, exact, numbers, max(len(k) for k in phrases)


_PHRASES, _EXACT, _NUMBER_KEYS, _MAXLEN = _build()
_PHRASE_WORD_KEYS = {k for key in _PHRASES for k in key}
_SET = lambda words: {_key(w) for w in words}
_PAST_KEYS, _FUTURE_KEYS = map(_SET, (_PAST, _FUTURE))


def _lexicons():
    """Romanised Hindi / Telugu lexicons from HI_WORDS / TE_WORDS plus every romanised VOCAB / NUMBERS spelling, and the
    skeleton keys of all Hindi / Telugu words (any script) for fuzzy evidence."""
    lex: dict[str, set] = {}
    for w in HI_WORDS:
        lex.setdefault(w, set()).add("hi")
    for w in TE_WORDS:
        lex.setdefault(w, set()).add("te")
    keys: dict[str, set] = {}
    groups = [*VOCAB.values(), *NUMBERS.values()]
    for variants in groups:
        tagged = {"hi": set(), "te": set()}
        for v in variants:
            if not v.isascii():
                tag = "hi" if any(_script(c) == "deva" for c in v) else "te"
                ks = tuple(_key(t) for _, _, t in _tokens(_light(v)))
                tagged[tag].add(ks)
                for k in ks:
                    keys.setdefault(k, set()).add(tag)
        for v in variants:
            if not v.isascii():
                continue
            toks = [t for _, _, t in _tokens(v.lower())]
            ks = tuple(_key(t) for t in toks)
            tag = {t for t in ("hi", "te") if ks in tagged[t]} or {"indic"}
            for t, k in zip(toks, ks):
                lex.setdefault(t, set()).update(tag)
                if len(k) >= 3:
                    keys.setdefault(k, set()).update(tag)
    for w in list(HI_WORDS) + list(TE_WORDS):
        if len(skeleton(w)) >= 3:
            keys.setdefault(skeleton(w), set()).update(lex[w])
    return lex, keys


def _english_like(tok: str) -> bool:
    if tok in EN_LEX:
        return True
    if _EN_SUFFIX.fullmatch(tok):
        return True
    for suf in ("es", "s", "'s"):
        if tok.endswith(suf) and tok[: -len(suf)] in EN_LEX:
            return True
    return False


def identify(question: str) -> LangID:
    """Script detection, then token-level language evidence:
      * a Devanagari / Telugu word is Hindi / Telugu evidence (1 each);
      * a Latin word in the English lexicon only (or English-shaped: -ing, -tion, a plural of a lexicon word ...) is English
        evidence (1); a word in a romanised Hindi / Telugu lexicon only is strong Hindi / Telugu evidence (1); a word in both
        ("is", "the", "main", "do") counts half to each side and never makes a question Hindi / Telugu by itself;
      * an unknown Latin word whose skeleton (or Telugu ending / verb stem) matches a Hindi / Telugu word is fuzzy evidence.
    A question without Indian script is English unless it carries strong Hindi / Telugu evidence, or fuzzy evidence that the
    English words do not outweigh (one fuzzy word in a sentence of three or more English words stays English)."""
    text = " ".join((question or "").lower().split())
    toks = [_light(t) for _, _, t in _tokens(text)]
    sc = {"en": 0.0, "hi": 0.0, "te": 0.0, "indic": 0.0}
    strong = fuzzy = 0.0
    scripts = set()

    def add(tags, w):
        tags = tags or {"indic"}
        for t in tags:
            sc[t] += w / len(tags)

    for t in toks:
        if not t.isascii():
            tag = "hi" if any(_script(c) == "deva" for c in t) else "te" if any(_script(c) == "telu" for c in t) else None
            if tag:
                scripts.add(tag)
                sc[tag] += 1
                strong += 1
            continue
        if t.isdigit():
            continue
        indic_tags = _LEX.get(t)
        english = _english_like(t)
        if indic_tags and english:
            sc["en"] += 0.5
            add(indic_tags, 0.5)
        elif indic_tags:
            add(indic_tags, 1.0)
            strong += 1
        elif english:
            sc["en"] += 1
        else:
            k = skeleton(t)
            tags = _FUZZY_KEYS.get(k) if len(k) >= 3 else None
            if not tags and (_suffix_match(t) or _stem_match(t)):
                tags = {"indic"}
            if tags:
                add(tags, 0.5)
                fuzzy += 1
    script = "mixed" if len(scripts) > 1 else "devanagari" if "hi" in scripts else "telugu" if "te" in scripts else "latin"
    indic_total = sc["hi"] + sc["te"] + sc["indic"]
    english = not scripts and (strong == 0 and (fuzzy == 0 or (fuzzy <= 1 and sc["en"] >= 3)))
    if english:
        lang = "en"
    elif sc["hi"] > sc["te"]:
        lang = "hi"
    elif sc["te"] > sc["hi"]:
        lang = "te"
    else:
        lang = "indic"
    total = sc["en"] + indic_total
    conf = 1.0 if total == 0 else round((sc["en"] if english else indic_total) / total, 3)
    return LangID(script=script, lang=lang, english=english, confidence=conf, scores={k: round(v, 2) for k, v in sc.items()},
                  strong=strong, fuzzy=fuzzy)


def _allowed(raw: list[str], key: tuple) -> bool:
    """Romanised (ASCII) words match exactly as listed, or fuzzily only when at least one of them is not a common English word."""
    if not all(t.isascii() for t in raw):
        return True
    if tuple(raw) in _EXACT.get(key, ()):
        return True
    if len(raw) == 1 and len(key[0]) < 3:
        return False  # a two-letter skeleton ("gt", "bd") is too unspecific to match a spelling that is not listed
    return any(t not in ENGLISH_COMMON and len(t) >= (3 if len(raw) > 1 else 4) for t in raw)


def _suffix_match(raw: str) -> tuple[str, bool] | None:
    """'meetinglo' -> 'meeting'; 'మీటింగ్‌లో' / 'vaaramtho' -> the gloss of మీటింగ్ / vaaram; 'decisionlu' -> 'decision'."""
    low = translit(_light(raw))
    for suf in _SUFFIXES:
        if not low.endswith(suf) or len(low) - len(suf) < 3:
            continue
        base = low[: -len(suf)]
        if raw.isascii() and base in LOANWORDS:
            return base, False  # an English loanword with a Telugu / Hindi ending alone does not make a question Hindi / Telugu
        if raw.isascii() and (base in ENGLISH_COMMON or suf not in _ROMAN_SUFFIXES):
            continue
        if len(skeleton(base)) < 2:
            continue
        g = _PHRASES.get((skeleton(base),))
        if g:
            return g, True
    return None


# Stems of inflected Hindi / Telugu verbs and nouns (a word starting with one, in its plain Latin transliteration, gets the gloss
# when nothing else matched it): ammudupoyaayi / అమ్ముడుపోయాయి -> sold, bikne -> sold, beramaadevaallu -> negotiate.
STEMS: dict[str, str] = {"amm": "sold", "bik": "sold", "bech": "sold", "kharid": "buy more", "khareed": "buy more",
                         "teppinch": "order more", "beram": "negotiate", "vaadinch": "negotiate", "nirnay": "decisions", "faisl": "decisions",
                         "samasy": "problems", "ibband": "problems", "dikkat": "problems", "perig": "increased", "adig": "asked for",
                         "adug": "ask for", "aalasy": "overdue", "alasy": "overdue", "charchinch": "discussed"}


def _stem_match(raw: str) -> str | None:
    if raw.isascii() and (raw in ENGLISH_COMMON or len(raw) < 5):
        return None
    low = translit(_light(raw))
    low = re.sub(r"m(?=[cjtdkg])", "n", low)  # Telugu anusvara before a consonant: "teppimchaalsina" = "teppinchaalsina"
    low = re.sub(r"(.)\1+", r"\1\1", low.replace("ee", "i").replace("aa", "a"))
    for stem, g in sorted(STEMS.items(), key=lambda x: -len(x[0])):
        st = stem.replace("ee", "i").replace("aa", "a")
        if low.startswith(st) and len(low) >= len(st) + 2:
            return g
    return None


_LEX, _FUZZY_KEYS = _lexicons()
_FUNCTION_LEX = HI_WORDS | TE_WORDS
# Hindi plural / oblique endings and Telugu final vowels, on the skeleton (where non-initial 'a' is already gone):
# "cheezon" -> "cheez", "dikkaton" -> "dikkat", "मंज़ूरियाँ" -> "manzoor-", "saamaanu" -> "saamaan".
_INFLECTIONS = ("iyon", "iyn", "yon", "yn", "on", "en", "in", "e", "i", "o", "u")
_SINGLE = {k[0]: g for k, g in _PHRASES.items() if len(k) == 1}


def _consonants(k: str) -> str:
    """Consonant frame of a skeleton: the first letter, then the consonants (a nasal before a stop dropped, as in skeleton)."""
    return k[0] + re.sub(r"[nm](?=[bcdgjkpt])", "", re.sub(r"[aeiouy]", "", k[1:])) if k else k


def _cons_index() -> dict[str, str]:
    """Vowel-dropped (SMS) spellings: "ktna", "bkri" -> the consonant frame of a listed romanised word; only frames of three
    or more consonants that belong to exactly one gloss are used."""
    idx: dict[str, set] = {}
    for g, vs in VOCAB.items():
        for v in vs:
            if v.isascii() and " " not in v and v not in ENGLISH_COMMON:
                c = _consonants(skeleton(v))
                if len(re.sub(r"[aeiouy]", "", c)) >= 3:
                    idx.setdefault(c, set()).add(g)
    return {c: next(iter(g)) for c, g in idx.items() if len(g) == 1}


_CONS = _cons_index()


def _inflection_match(raw: str) -> str | None:
    """An unknown Hindi / Telugu word whose skeleton, without a plural / oblique ending or final vowel, is a listed word; or a
    vowel-dropped romanised spelling of one."""
    if raw.isascii() and (raw in ENGLISH_COMMON or _english_like(raw) or len(raw) < 4):
        return None
    if translit(raw) in _FUNCTION_LEX:
        return None
    k = _key(raw)
    for suf in _INFLECTIONS:
        if k.endswith(suf) and len(k) - len(suf) >= 3:
            base = k[: -len(suf)]
            for cand in (base, base + "i", base + "e", base + "u"):
                if cand != k and cand in _SINGLE:
                    return _SINGLE[cand]
    frame = _consonants(k)
    if raw.isascii() and (not re.search(r"[aeiou].*[aeiou]", raw[1:]) or len(frame) >= 4):
        return _CONS.get(frame)
    return None


# The assistant's own name used to address it ("Kaira, ...", "Kaira ji ...", "ఓ Kaira", "hey Kaira", "..., Kaira?"): a question
# addressed to the assistant is routed exactly as if the name were absent (it is never a person, product or topic).
_ADDRESS = re.compile(
    r"(?<![\wऀ-ॿఀ-౿])(?:(?:hey|hi|hello|ok|okay|o|oh|oye|arey|arre|are|ey|ae|ఓ|ఏయ్|ఏమ్మా|ओ|अरे|ए|हे|ऐ)[\s,]+)?"
    r"(?:kaira|kayra|kaaira|kairaa|कायरा|काइरा|कैरा|కైరా|కాయిరా|కైర)"
    r"(?:\s+(?:ji|jee|garu|gaaru|amma|జీ|గారు|అమ్మా|जी))?(?![\wऀ-ॿఀ-౿])\s*[,.!:;\-–—]*", re.I)


def strip_address(question: str) -> str:
    """The question without the assistant's name / vocative ("Kaira ji, aaj kya karna hai?" -> "aaj kya karna hai?")."""
    out = " ".join(_ADDRESS.sub(" ", question or "").split())
    out = re.sub(r"^[\s,.!:;\-–—]+", "", out)
    out = re.sub(r"\s+([?.!,])", r"\1", out)
    out = re.sub(r",+([?.!]|$)", r"\1", out).strip()
    return out or (question or "")



def normalise(question: str) -> Normalised:
    """Language identification first (identify); a confidently English question is returned unchanged. Otherwise the
    Hindi / Telugu words are glossed (vocabulary, number words + units, Telugu endings, verb stems) and the context words
    resolved: kal / parso (tense), kam / takkuva (declined / running low / discount), baaki / migil- (pending / left /
    outstanding). The assistant's name used as an address ("Kaira, ...") is removed first (strip_address)."""
    question = strip_address(question)
    text = " ".join((question or "").lower().split())

    lid = identify(text)
    names = person_names(question or "")
    if lid.english:
        return Normalised(text=text, original=text, script=lid.script, lang=lid, names=names)
    toks = _tokens(text)
    raws = [_light(t) for _, _, t in toks]
    keys = [skeleton(translit(r)) for r in raws]
    script = lid.script
    reps: list[tuple[int, int, str, bool]] = []  # (start, end, gloss, is a Hindi / Telugu word)
    i = 0
    while i < len(toks):
        # number word / digits + a Hindi / Telugu unit word: "do hafte" -> "2 weeks", "pichhle 30 din" -> "last 30 days"
        if i + 1 < len(toks) and (keys[i] in _NUMBER_KEYS or keys[i].isdigit()) and (keys[i + 1],) in _PHRASES \
                and _PHRASES[(keys[i + 1],)] in _UNITS and raws[i + 1] not in ENGLISH_COMMON:
            n = int(keys[i]) if keys[i].isdigit() else _NUMBER_KEYS[keys[i]]
            unit = _PHRASES[(keys[i + 1],)]
            reps.append((toks[i][0], toks[i + 1][1], f"{n} {_UNITS[unit] if n != 1 else unit}", True))
            i += 2
            continue
        if raws[i] in EXACT_ONLY:
            reps.append((toks[i][0], toks[i][1], EXACT_ONLY[raws[i]], True))
            i += 1
            continue
        for L in range(min(_MAXLEN, len(toks) - i), 0, -1):
            key = tuple(keys[i:i + L])
            if key in _PHRASES and _allowed(raws[i:i + L], key):
                # an all-English phrase ("stock low") is applied only when something else shows the question is Hindi / Telugu
                native = not all(t.isascii() and t in ENGLISH_COMMON for t in raws[i:i + L])
                reps.append((toks[i][0], toks[i + L - 1][1], _PHRASES[key], native))
                i += L
                break
        else:
            if raws[i] not in _CONTEXT_WORDS and not translit(raws[i]).startswith("migil"):
                g = _suffix_match(raws[i])
                if g:
                    reps.append((toks[i][0], toks[i][1], *g))
                elif (g := _stem_match(raws[i])):
                    reps.append((toks[i][0], toks[i][1], g, True))
                elif (g := _inflection_match(raws[i])):
                    reps.append((toks[i][0], toks[i][1], g, True))
            i += 1
    glosses = [r[2] for r in reps]
    gset = set(glosses)
    out = Normalised(text=text, original=text, script=script, glosses=glosses, lang=lid, indic=True, names=names)
    # context words: kal / parso (yesterday / tomorrow by tense), kam / takkuva (declined / running low / discount),
    # baaki / migil- (pending / left / outstanding)
    taken = {j for j, (s, e, _) in enumerate(toks) if any(r[0] <= s and e <= r[1] for r in reps)}
    past = any(x in _PAST_KEYS for x in keys)
    future = any(x in _FUTURE_KEYS for x in keys)
    for j, k in enumerate(keys):
        if j in taken:
            continue
        s, e = toks[j][0], toks[j][1]
        if raws[j] in _KAL:
            out.kal = "tomorrow" if future and not past else "yesterday"
            out.kal_ambiguous = past == future
            reps.append((s, e, out.kal, True))
        elif raws[j] in _PARSO:
            out.parso = "day after tomorrow" if future and not past else "day before yesterday"
            out.parso_ambiguous = past == future
            reps.append((s, e, out.parso, True))
        elif raws[j] in _KAM:
            g = ("discount" if _NEGOTIATION_GLOSSES & gset or re.search(r"\b(?:discounts?|rates?|prices?)\b", text)
                 else "declined" if _SALES_GLOSSES & gset or re.search(r"\b(?:sales?|revenue|income|earnings?)\b", text)
                 else "running low")
            reps.append((s, e, g, True))
        elif raws[j] in _BAAKI or translit(raws[j]).startswith("migil"):
            g = ("outstanding" if _UNSUPPORTED & gset else "pending" if _DECISION_GLOSSES & gset
                 else "left" if {"stock", "stock of", "kg", "how many", "how much"} & gset or "stock" in text
                 else "pending" if raws[j] in _BAAKI else "left")
            reps.append((s, e, g, True))
    out.unsupported = sorted(_UNSUPPORTED & gset)
    reps.sort()
    parts, pos = [], 0
    for s, e, g, _ in reps:
        parts.append(text[pos:s] + g)
        pos = e
    parts.append(text[pos:])
    out.text = "".join(parts).translate(str.maketrans(_DIGITS))
    out.glosses = [r[2] for r in reps]
    return out


_CASE_MARKERS = {"ko", "ne", "ka", "ki", "ke", "se", "garu", "gaaru", "ku", "ni", "tho", "को", "ने", "का", "की", "के", "से", "గారు", "కి",
                 "కు", "ని", "తో"}
_NAME_TOKEN = re.compile(r"[A-Za-z0-9'ऀ-ॣ०-ॿఀ-౿‌‍]+")


def _known_word(low: str) -> bool:
    """A word some lexicon knows: English, romanised Hindi / Telugu, a vocabulary spelling (any script, alone or inside a
    phrase), or a Hindi / Telugu word recognised by its ending or stem."""
    if low.isdigit() or _english_like(low) or low in _LEX or translit(low) in _FUNCTION_LEX:
        return True
    k = _key(low)
    if (k,) in _PHRASES or k in _FUZZY_KEYS or k in _PHRASE_WORD_KEYS:
        return True
    return bool(_suffix_match(low) or _stem_match(low) or _inflection_match(low))


def unknown_words(question: str) -> list[str]:
    """Words (3+ letters) no lexicon knows: a product, person or topic name Sunday did not recognise."""
    return [w for w in (_light(m.group(0).replace("'", "")) for m in _NAME_TOKEN.finditer(question)) if len(w) >= 3 and not _known_word(w)]


def person_names(question: str) -> list[str]:
    """Words that look like a person's name: in no lexicon, and capitalised (Latin script), or followed by a Hindi / Telugu
    case marker ("rohit ne", "मीरा को"), or the first word of a Devanagari / Telugu question. Routing uses them only together
    with other evidence (a deadline and a task: "Meera ko Friday tak kya karna tha?"); they are never answered as facts."""
    toks = [m.group(0).replace("'", "") for m in _NAME_TOKEN.finditer(" ".join(question.split()))]
    out = []
    for i, t in enumerate(toks):
        low = _light(t)
        if len(low) < 3 or _known_word(low):
            continue
        nxt = _light(toks[i + 1]) if i + 1 < len(toks) else ""
        if t.isascii():
            if (t[0].isupper() and not t.isupper()) or nxt in _CASE_MARKERS:
                out.append(low)
        elif nxt in _CASE_MARKERS or i == 0:
            out.append(low)
    return out


def word_keys(text: str, skip_function_words: bool = False) -> list[str]:
    """Skeleton of every word of `text` (any script), for transliteration-insensitive name matching. With
    `skip_function_words`, a Hindi / Telugu function word ("అదే" = "ade", the same) gets an empty key, so it can never match a
    product name by skeleton ("ande" = eggs)."""
    toks = [t for _, _, t in _tokens(" ".join(text.lower().split()))]
    # the romanised function words are dental: a script word with a retroflex ट / ఠ is not one of them, although it
    # transliterates the same ("आटे" atta, oblique, is not "आते" come)
    return ["" if skip_function_words and translit(_light(t)) in _FUNCTION_LEX and not _RETROFLEX_T.search(t) else _key(t)
            for t in toks]


_RETROFLEX_T = re.compile("[टठటఠ]")


# Gloss words that are time / question / function words, not meeting topics (a Hindi / Telugu question's meeting search
# skips them, as the English stop list skips "what", "last", "previous" ...).
_TOPIC_GLOSSES = {"price", "discount", "stock", "sales", "revenue", "customers", "products", "problems", "deadline", "income"}
GLOSS_FUNCTION_WORDS = {w for g in VOCAB for w in g.split()} - _TOPIC_GLOSSES | {"declined", "running", "low", "left", "pending",
                                                                                 "weeks", "months"}


def words(text: str) -> list[str]:
    """The words of `text` (any script), lower-cased, without zero-width joiners: exact matching of short names."""
    return [_light(t) for _, _, t in _tokens(" ".join(text.lower().split()))]

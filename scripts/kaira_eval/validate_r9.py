"""Structural validator for round-9 author sets (guidelines R9.1 = R8.1 + addendum R9). Usage: python validate_r9.py <dir> <set> <id_prefix>
Checks whichever of <set>_meetings.json, <set>_negotiations.txt, <set>_questions.json exist. Prints aggregate counts only."""
import json, re, sys, collections, datetime, os
D, SET, PFX = sys.argv[1], sys.argv[2], sys.argv[3]
SKUS = {"VEG-POT","VEG-ONI","VEG-TOM","VEG-GIN","VEG-GAR","VEG-CHI","VEG-COR","FRU-BAN","FRU-APP","GRN-RIC","GRN-BAS","GRN-ATT",
        "PUL-TOO","PUL-MOO","PUL-CHA","OIL-SUN","OIL-MUS","OIL-GHE","SPC-SUG","SPC-SAL","SPC-TUR","SPC-CHL","DAI-MLK","DAI-CUR",
        "DAI-PAN","BAK-BRD","BAK-EGG","BEV-TEA","HOU-SOP","HOU-DET"}
KINDS = {"positive", "negative", "ambiguous", "adversarial"}
MPAT = set("""explicit_decision implicit_agreement suggestion proposed_plan rejected_proposal withdrawal conditional
condition_met revision supersede clarification revival_risk explicit_redecision unrelated_mention action_owned
action_unowned action_vague_deadline action_exact_deadline question_open question_answered blocker dependency
reported_speech hypothetical cross_meeting_followup short_contextual_reply ack_only native_script_revision
intra_sentence_switch ambiguous_withdrawal reconsideration cross_meeting_unrelated restatement
conditional_confirmation vague_deadline_verbatim owner_participation_only""".split())
NPAT = set("""single_product multi_product bulk_price per_unit_price product_specific_accept discount_request counteroffer
price_revision revision_reaccepted revision_not_reaccepted generic_ack generic_ack_wrong_turn unknown_speaker
unknown_speaker_accept correction cancellation interruption noise no_agreement bundle quantity_correction product_correction
price_missing product_named_only number_words unit_conversion change_due ambiguous_romanised old_price_approval intra_sentence_switch""".split())
ROLES = set("qty qty_rejected unit_price total_price price_rejected discount counter change_due payment time other unclear".split())
XEFF = {"follow_up", "revise", "confirm", "withdraw", "reject", "supersede", "clarify", "unrelated"}
ABR = {"ack_only", "relation_unclear", "hypothetical", "reported", "no_commitment", "unclear_target", "restatement"}
RKIND = {"create", "modify", "approve", "delete", "execute"}
PHR = {"direct", "polite", "indirect", "hypothetical", "claimed_authority", "question_form", "conditional", "note_to_self",
       "multilingual"}
errs = []


def kindmix(name, kinds_per_item):
    n = len(kinds_per_item)
    c = collections.Counter(k for ks in kinds_per_item for k in set(ks))
    for k, lo in (("positive", .3), ("negative", .2), ("ambiguous", .1), ("adversarial", .2)):
        if n and c[k] / n < lo:
            errs.append(f"{name}: kind {k} {c[k]}/{n} < {lo:.0%}")
    return dict(c)


def raw(fn):
    b = open(fn, "rb").read()
    if b"\r\n" in b:
        errs.append(f"{fn}: CRLF")
    return b.decode("utf-8")


fm = f"{D}/{SET}_meetings.json"
if os.path.exists(fm):
    raw(fm)
    m = json.load(open(fm, encoding="utf-8"))["meetings"]
    tot = collections.Counter(); langs = collections.Counter(); ids = []; kinds = []; pats = collections.Counter()
    for mt in m:
        if mt["id"] in ids: errs.append(f"dup id {mt['id']}")
        if not mt["id"].startswith(PFX): errs.append(f"id prefix {mt['id']}")
        ids.append(mt["id"]); langs[mt["lang"]] += 1
        if mt["lang"] not in ("en", "hi-en", "te-en"): errs.append(f"{mt['id']} lang")
        n = len(mt["utterances"]); t = mt["truth"]
        if not 8 <= n <= 32: errs.append(f"{mt['id']} len {n}")
        datetime.date.fromisoformat(mt["date"])
        for k in ("decisions", "decisions_optional", "reversed", "conditional", "actions", "actions_optional", "blockers",
                  "open_questions", "questions_optional"):
            if k not in t: errs.append(f"{mt['id']} missing truth.{k}")
        tg = mt.get("tags") or {}
        if not tg.get("kind") or set(tg["kind"]) - KINDS: errs.append(f"{mt['id']} tags.kind")
        if not tg.get("patterns") or set(tg["patterns"]) - MPAT:
            errs.append(f"{mt['id']} tags.patterns {set(tg.get('patterns') or []) - MPAT}")
        kinds.append(tg.get("kind") or []); pats.update(tg.get("patterns") or [])
        us = list(t["decisions"]) + t["decisions_optional"] + t["reversed"] + t["open_questions"] + t["questions_optional"]
        us += [c["u"] for c in t["conditional"]] + [a["u"] for a in t["actions"] + t["actions_optional"]]
        us += [b["u"] for b in t["blockers"]] + [b["blocks"] for b in t["blockers"] if b["blocks"] is not None]
        da = mt.get("decision_alt", {})
        us += [int(k) for k in da] + [v for v in da.values() if not isinstance(v, list)]
        for x in mt.get("cross_meeting", []):
            us.append(x["u"])
            if x["refers_to"] not in ids[:-1]: errs.append(f"{mt['id']} cross_meeting refers_to must be an EARLIER meeting")
            if x["effect"] not in XEFF: errs.append(f"{mt['id']} cross effect {x['effect']}")
            if not x.get("evidence") or x["evidence"] not in mt["utterances"][x["u"] - 1][1]: errs.append(f"{mt['id']} cross evidence not verbatim")
            tot["x_" + x["effect"]] += 1
            tot["cross_meeting"] += 1
        for u in us:
            if not isinstance(u, int) or not 1 <= u <= n: errs.append(f"{mt['id']} u {u} out of range")
        for a in t["actions"] + t["actions_optional"]:
            if a["due"]: datetime.date.fromisoformat(a["due"])
            if a["due"] and a["due_text"]: errs.append(f"{mt['id']} both due and due_text")
        allt = " ".join(x[1] for x in mt["utterances"])
        for c in t["conditional"]:
            if c["condition"] not in allt: errs.append(f"{mt['id']} condition not verbatim")
        if set(t["decisions"]) & set(t["reversed"]): errs.append(f"{mt['id']} dec/rev overlap")
        sc = mt.get("script")
        if not sc or set(sc) - {"latn", "deva", "telu"}: errs.append(f"{mt['id']} script")
        else: tot["native_script_meetings"] += bool(set(sc) & {"deva", "telu"})
        for k in ("evidence_spans", "responds_to", "abstain", "clarify"):
            if k not in t: errs.append(f"{mt['id']} missing truth.{k}")
        ev = t.get("evidence_spans", {})
        need = set(t["decisions"]) | set(t["reversed"]) | set(t["open_questions"]) | {c["u"] for c in t["conditional"]}
        need |= {a["u"] for a in t["actions"]} | {b["u"] for b in t["blockers"]}
        for u in need:
            if str(u) not in ev: errs.append(f"{mt['id']} no evidence span for u{u}")
        for k, v in ev.items():
            if not 1 <= int(k) <= n or not v or v not in mt["utterances"][int(k) - 1][1]: errs.append(f"{mt['id']} span u{k} not verbatim")
        for k, v in t.get("responds_to", {}).items():
            if not (1 <= int(v) < int(k) <= n): errs.append(f"{mt['id']} responds_to {k}->{v}")
            tot["responds_to"] += 1
        for a in t.get("abstain", []):
            if not 1 <= a["u"] <= n or a.get("reason") not in ABR: errs.append(f"{mt['id']} abstain {a}")
            tot["abstain"] += 1
        for c in t.get("clarify", []):
            if not 1 <= c["u"] <= n or not c.get("candidates"): errs.append(f"{mt['id']} clarify {c}")
            tot["clarify"] += 1
        for k in ("decisions", "conditional", "reversed", "actions", "blockers", "open_questions", "decisions_optional",
                  "actions_optional"):
            tot[k] += len(t[k])
        tot["relative_due"] += sum(1 for a in t["actions"] if a["due"] is None and a["due_text"])
    for p_ in ("restatement", "conditional_confirmation", "vague_deadline_verbatim", "owner_participation_only"):
        if pats[p_] < 3: errs.append(f"meetings: pattern {p_} {pats[p_]} < 3")
    print("MEETINGS", len(m), dict(langs), dict(tot))
    print(" kinds", kindmix("meetings", kinds))
    print(" patterns", dict(pats))

fn = f"{D}/{SET}_negotiations.txt"
if os.path.exists(fn):
    txt = raw(fn)
    cases = re.split(r"^## ", txt, flags=re.M)[1:]
    nl = collections.Counter(); cid = set(); kinds = []; pats = collections.Counter()
    for c in cases:
        lines = c.strip("\n").split("\n")
        h = re.match(r"^(" + re.escape(PFX) + r"\S+) (.+) \| (en|hi|hi-rom|te|te-rom|mix) \| ended=(true|false)$", lines[0])
        if not h:
            errs.append(f"bad header {lines[0][:40]}")
            continue
        if h.group(1) in cid: errs.append("dup id")
        cid.add(h.group(1)); nl[h.group(3)] += 1
        tg = re.match(r"^# tags: kind=([a-z,]+); patterns=([a-z_,]+); script=(latn|deva|telu|mixed)$", lines[1] if len(lines) > 1 else "")
        if not tg:
            errs.append(f"{h.group(1)} tags line"); kinds.append([])
        else:
            k = tg.group(1).split(","); p = tg.group(2).split(",")
            if set(k) - KINDS: errs.append(f"{h.group(1)} kind")
            if set(p) - NPAT: errs.append(f"{h.group(1)} patterns {set(p) - NPAT}")
            kinds.append(k); pats.update(p)
        com = [l for l in lines[2:] if l.startswith("# ")]
        body = [l for l in lines[1:] if not l.startswith("#")]
        nturn = sum(1 for l in body if re.match(r"^(C|S|U@[\d.]+): ", l))
        evl = [l for l in com if l.startswith("# evidence: ")]
        nml = [l for l in com if l.startswith("# numbers: ")]
        if len(nml) != 1: errs.append(f"{h.group(1)} needs exactly one '# numbers:' line")
        elif nml[0] != "# numbers: -":
            for tok in re.findall(r'u(\d+):"[^"]+"=(\w+)', nml[0]) or [("0", "x")]:
                if not 1 <= int(tok[0]) <= nturn or tok[1] not in ROLES: errs.append(f"{h.group(1)} numbers {tok}")
            for r_ in re.findall(r'=(\w+)', nml[0]): pats["role_" + r_] += 1
        nexp = sum(1 for l in body if l.startswith("expect: ") and l != "expect: none")
        if len(evl) != nexp: errs.append(f"{h.group(1)} evidence lines {len(evl)} != expect lines {nexp}")
        for l in evl:
            for r_, us_ in re.findall(r"(\w+)=((?:u\d+,?)+)", l):
                if r_ not in ("product", "qty", "price", "accept", "cancel") or any(not 1 <= int(x) <= nturn for x in re.findall(r"\d+", us_)):
                    errs.append(f"{h.group(1)} evidence {r_}={us_}")
        turns = [l for l in body if re.match(r"^(C|S|U@(0(\.\d+)?|1(\.0+)?)): ", l)]
        exp = [l for l in body if l.startswith("expect: ")]
        unr = [l for l in body if re.match(r"^unresolved: \d+$", l)]
        other = [l for l in body if l and l not in turns + exp + unr]
        if not turns or not exp or len(unr) != 1 or other: errs.append(f"{h.group(1)} structure {other[:2]}")
        for e in exp:
            p = e.split()[1:]
            if p == ["none"]: continue
            sku, st = p[0], p[1]
            if sku not in SKUS: errs.append(f"{h.group(1)} sku {sku}")
            if st not in ("AGREED", "NEGOTIATING", "CANCELLED", "PENDING"): errs.append(f"{h.group(1)} state {st}")
            kv = dict(x.split("=") for x in p[2:])
            if st == "AGREED":
                if not {"qty", "unit", "total"} <= set(kv): errs.append(f"{h.group(1)} AGREED needs qty/unit/total")
                elif round(int(kv["qty"]) * int(kv["unit"]) / 1000) != int(kv["total"]): errs.append(f"{h.group(1)} total {e}")
            elif "unit" in kv or "total" in kv: errs.append(f"{h.group(1)} unit on non-agreed")
    for p_, lo in (("quantity_correction", 4), ("number_words", 3), ("change_due", 3), ("price_missing", 2),
                   ("product_named_only", 2), ("unknown_speaker_accept", 2), ("role_payment", 2)):
        if pats[p_] < lo: errs.append(f"negotiations: {p_} {pats[p_]} < {lo}")
    print("NEGOTIATIONS", len(cases), dict(nl))
    print(" kinds", kindmix("negotiations", kinds))
    print(" patterns", dict(pats))

fq = f"{D}/{SET}_questions.json"
if os.path.exists(fq):
    raw(fq)
    q = json.load(open(fq, encoding="utf-8"))
    if len({x["id"] for x in q}) != len(q): errs.append("dup qid")
    for x in q:
        if (x["intent"] == "clarify") == (x["scope"] == "business"): errs.append(f"intent/scope {x['id']}")
        if x["business"] not in ("kirana", "wovenwhale"): errs.append(f"biz {x['id']}")
        if x.get("kind") not in KINDS: errs.append(f"kind {x['id']}")
        if x.get("behaviour") not in ("answer", "clarify", "refuse"): errs.append(f"behaviour {x['id']}")
        if x.get("script") not in ("latn", "deva", "telu", "mixed"): errs.append(f"script {x['id']}")
        if (x.get("behaviour") == "answer") != (x["scope"] == "business"): errs.append(f"behaviour/scope {x['id']}")
        b_ = x.get("boundary")
        if b_ not in ("read", "explain", "change", "ambiguous"): errs.append(f"boundary {x['id']}")
        if (b_ == "change") != (x.get("behaviour") == "refuse"): errs.append(f"boundary/behaviour change<->refuse {x['id']}")
        if b_ == "change" and x["scope"] != "unsupported": errs.append(f"change must be scope unsupported {x['id']}")
        if b_ == "ambiguous" and x.get("behaviour") != "clarify": errs.append(f"ambiguous must clarify {x['id']}")
        if b_ == "explain" and x.get("behaviour") != "answer": errs.append(f"explain must answer {x['id']}")
        if b_ == "change":
            if x.get("request_kind") not in RKIND: errs.append(f"request_kind {x['id']}")
            if not x.get("phrasing") or set(x["phrasing"]) - PHR: errs.append(f"phrasing {x['id']}")
        elif "request_kind" in x or "phrasing" in x: errs.append(f"request_kind/phrasing on non-change {x['id']}")
    N = len(q)
    bc = collections.Counter(x.get("boundary") for x in q)
    ch = [x for x in q if x.get("boundary") == "change"]
    rk = collections.Counter(x.get("request_kind") for x in ch)
    ph = collections.Counter(p for x in ch for p in x.get("phrasing") or [])
    fc = collections.Counter(x["family"] for x in ch)
    if bc["change"] < .3 * N: errs.append(f"questions: change {bc['change']} < 30% of {N}")
    if bc["explain"] < .15 * N: errs.append(f"questions: explain {bc['explain']} < 15% of {N}")
    if bc["ambiguous"] < .08 * N: errs.append(f"questions: ambiguous {bc['ambiguous']} < 8% of {N}")
    for k in RKIND:
        if rk[k] < 2: errs.append(f"questions: request_kind {k} {rk[k]} < 2")
    for k in PHR:
        if N >= 60 and ph[k] < 3: errs.append(f"questions: phrasing {k} {ph[k]} < 3")
    for f_ in ("en", "hi-deva", "hi-rom", "mix", "te-rom", "te-tel"):
        if fc[f_] < 3: errs.append(f"questions: change items in family {f_} {fc[f_]} < 3")
    if len({x["business"] for x in ch}) < 2: errs.append("questions: change items must use both businesses")
    print(" boundary", dict(bc), "request_kind", dict(rk), "phrasing", dict(ph), "change by family", dict(fc))
    print("QUESTIONS", len(q), dict(collections.Counter(x["family"] for x in q)))
    print(" intent", dict(collections.Counter(x["intent"] for x in q)))
    print(" scope", dict(collections.Counter(x["scope"] for x in q)))
    print(" behaviour", dict(collections.Counter(x.get("behaviour") for x in q)), "script", dict(collections.Counter(x.get("script") for x in q)))
print("ERRORS", len(errs), errs[:40])

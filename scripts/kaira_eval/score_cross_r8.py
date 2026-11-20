"""Round-8 cross-meeting lifecycle scorer (derived from life7_dev18_cross.py). Aggregate output only.
Usage: python score_cross_r8.py <repo> <meetings.json> <out.json>   (env: DATABASE_URL, TEST_OWNER_URL of a throwaway DB)
Every meeting of the file is stored in date order through the real API for wovenwhale (title prefix "r8x "), analysed, and
removed afterwards. Links the pipeline made across meetings:
  - decision / withdrawal rows whose supersedes_utterance_id is a line of ANOTHER meeting (deactivating link),
  - condition_resolution rows across meetings (status accepted -> confirm; withdrawn / condition_failed -> deactivating),
  - withdrawal rows with status needs_clarification (clarification item).
Scoring (pre-registered in PROTOCOL_R8.md):
  SUPPORTED   a link (later u -> earlier u) that matches a truth entry of a state-changing type: withdraw / revise /
              supersede (any deactivating link) or confirm (an accepted condition resolution).
  UNSUPPORTED every other link made: no truth entry, an entry of type follow_up / reject / clarify / unrelated, the wrong
              earlier line, or the wrong kind (a confirm for a withdrawal or vice versa).
  withdrawn_still_current: withdraw/revise/supersede entries whose earlier line is still an accepted current decision.
  clarify_ok: clarify entries with a needs_clarification item on the later line and no link from it.
"""
import json
import os
import sys
import time
import uuid

REPO, FILE, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
sys.path.insert(0, os.path.join(REPO, "apps/api"))
sys.path.insert(0, os.path.join(REPO, "apps/api/tests"))
os.environ.setdefault("JWT_SECRET", "x" * 40)
os.environ.setdefault("LLM_PROVIDER", "none")
import conftest  # noqa: E402,F401
import psycopg  # noqa: E402

from secondseat.main import app as _app  # noqa: E402
from test_sunday_api import ANANYA, OWNER_URL, login  # noqa: E402
from test_sunday_meetings_intel import purge  # noqa: E402
from secondseat.auth import limiter  # noqa: E402


def wilson(k, n, z=1.96):
    import math
    if n == 0:
        return (None, None)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (round(c - h, 3), round(c + h, 3))


d = json.load(open(FILE, encoding="utf-8"))
ms = sorted(d["meetings"], key=lambda m: (m["date"], m["id"]))
c = login(_app, ANANYA)
B = "wovenwhale"
cids, uid_of = {}, {}
t_an = []
res = {}
try:
    for m in ms:
        r = c.post(f"/api/sunday/b/{B}/conversations", json={"kind": "meeting", "title": "r8x " + m["id"], "consent": True}).json()
        cid = r["id"]
        cids[m["id"]] = cid
        for i, (spk, text) in enumerate(m["utterances"], 1):
            limiter.hits.clear()
            x = c.post(f"/api/sunday/b/{B}/conversations/{cid}/utterances",
                       json={"text": text, "speaker_role": "participant", "speaker_label": spk, "client_key": uuid.uuid4().hex}).json()
            uid_of[(m["id"], i)] = x["utterance"]["id"]
        with psycopg.connect(OWNER_URL) as o:
            o.execute("update sd.conversations set started_at = %s where id = %s", (m["date"] + "T05:00:00+00:00", cid))
        t0 = time.perf_counter()
        assert c.post(f"/api/sunday/b/{B}/conversations/{cid}/analyse").status_code == 200
        t_an.append(time.perf_counter() - t0)
    conv = list(cids.values())
    with psycopg.connect(OWNER_URL) as o:
        deact = o.execute("""select o.utterance_id, o.supersedes_utterance_id from sd.meeting_outputs o
                             join sd.utterances u on u.id = o.supersedes_utterance_id
                             where o.conversation_id = any(%s::uuid[]) and o.kind in ('decision', 'withdrawal')
                               and coalesce(o.status, '') <> 'needs_clarification' and u.conversation_id <> o.conversation_id""",
                          (conv,)).fetchall()
        cond = o.execute("""select o.utterance_id, o.supersedes_utterance_id, o.status from sd.meeting_outputs o
                            join sd.utterances u on u.id = o.supersedes_utterance_id
                            where o.conversation_id = any(%s::uuid[]) and o.kind = 'condition_resolution'
                              and u.conversation_id <> o.conversation_id""", (conv,)).fetchall()
        clar = {r[0] for r in o.execute("""select o.utterance_id from sd.meeting_outputs o where o.conversation_id = any(%s::uuid[])
                                           and o.kind = 'withdrawal' and o.status = 'needs_clarification'""", (conv,)).fetchall()}
        cur = {r[0] for r in o.execute("""select o.utterance_id from sd.meeting_outputs o where o.conversation_id = any(%s::uuid[])
                                          and o.kind = 'decision' and coalesce(o.status, 'accepted') = 'accepted'""", (conv,)).fetchall()}
        extracted = {r[0] for r in o.execute("""select o.utterance_id from sd.meeting_outputs o where o.conversation_id = any(%s::uuid[])
                                                and o.kind in ('decision', 'withdrawn_decision', 'conditional_decision')""", (conv,)).fetchall()}
    links = [(s, t, "deactivate") for s, t in deact]
    links += [(s, t, "confirm" if st == "accepted" else ("deactivate" if st in ("withdrawn", "condition_failed") else "other"))
              for s, t, st in cond]
    entries = []
    for m in ms:
        for x in m.get("cross_meeting") or []:
            entries.append((uid_of[(m["id"], x["u"])], uid_of[(x["refers_to"], x["earlier_u"])], x["effect"]))
    want = {"withdraw": "deactivate", "revise": "deactivate", "supersede": "deactivate", "confirm": "confirm"}
    truth = {(lu, eu): eff for lu, eu, eff in entries}
    supported = unsupported = 0
    unsup_by = {}
    matched = set()
    for s, t, kind in links:
        eff = truth.get((s, t))
        if eff is not None and want.get(eff) == kind:
            supported += 1
            matched.add((s, t))
        else:
            unsupported += 1
            why = f"entry:{eff}" if eff else ("wrong_line_or_no_entry")
            unsup_by[why] = unsup_by.get(why, 0) + 1
    by_eff = {}
    wsc = clar_ok = clar_n = not_extracted = 0
    for lu, eu, eff in entries:
        v = by_eff.setdefault(eff, [0, 0])
        v[1] += 1
        if eff in want:
            v[0] += (lu, eu) in matched
            if eff != "confirm":
                if eu in cur:
                    wsc += 1
                if eu not in extracted:
                    not_extracted += 1
        elif eff == "clarify":
            clar_n += 1
            ok = lu in clar and not any(s == lu for s, _, _ in links)
            clar_ok += ok
            v[0] += ok
        else:  # follow_up, reject, unrelated: correct when no link touches this earlier line from this later line
            v[0] += not any(s == lu and t == eu for s, t, _ in links)
    changing = sum(1 for _, _, e in entries if e in want)
    res = {"meetings": len(ms), "entries": len(entries), "entries_by_effect": {k: f"{v[0]}/{v[1]} correct" for k, v in sorted(by_eff.items())},
           "links_made": len(links), "supported_links": supported, "unsupported_links": unsupported, "unsupported_by_reason": unsup_by,
           "state_changing_entries": changing, "link_recall": f"{supported}/{changing}", "link_recall_ci95": wilson(supported, changing),
           "link_precision": f"{supported}/{len(links)}" if links else "0/0", "link_precision_ci95": wilson(supported, len(links)),
           "withdrawn_still_current": wsc, "earlier_line_never_extracted": not_extracted,
           "clarify_ok": f"{clar_ok}/{clar_n}", "clarification_items_total": len(clar)}
    t_an.sort()
    res["analyse_ms_median"] = round(t_an[len(t_an) // 2] * 1000, 1)
    res["analyse_ms_p95"] = round(t_an[max(0, int(len(t_an) * 0.95) - 1)] * 1000, 1)
finally:
    purge(*cids.values())
open(OUT, "w", encoding="utf-8").write(json.dumps(res, indent=1))
print(json.dumps(res, indent=1))

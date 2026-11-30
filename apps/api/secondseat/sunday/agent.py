"""KAIRA voice agent: the always-listening counter.

The agent page sends every line it hears to the normal counter pipeline (conversations.add_utterance) with
`agent=True`. After the deterministic negotiation engine has analysed the line, this module:

1. Guesses who spoke when the browser cannot tell (`guess_role`): a request or a "how much" is the customer, a quoted price
   is the shopkeeper, an "ok" answers the other party, otherwise turns alternate.
2. Records agreed sales on its own (`auto_apply`): a pending decision whose price was agreed by both sides, with
   confidence >= AUTO_MIN_CONFIDENCE and nothing uncertain, is confirmed through `decisions.confirm`, the same exactly-once
   path an owner's click uses (order key `decision:{id}`, unique index, version check, stock check, audit event). The
   confirmation's idempotency key `agent-auto-{id}-v{version}` marks it as applied by the agent in the audit trail.
3. Says what happened, or asks: anything it could not settle (no agreed price, a guessed quantity, an unmatched price, a
   stale decision, not enough stock) becomes a short spoken question for the shopkeeper instead of a silent guess.

Nothing here invents numbers: every figure spoken comes from the decision or the product row.
"""
from __future__ import annotations

import base64
import re

from sqlalchemy.engine import Connection

from ..errors import ApiError
from . import decisions as D
from .core import Member, one, rows

AUTO_MIN_CONFIDENCE = 0.6

_CUSTOMER = re.compile(r"(ఇవ్వండి|ఇవ్వు|ఎంత|కావాలి|ivvandi|ivvu|enta|kavali|dijiye|dijie|dena|dedo|de do|chahiye|chaiye|kitna|kitne|"
                       r"kitni|kitne ka|give me|how much|i want|i need|देना|दीजिए|दे दो|चाहिए|कितना|कितने)", re.I)
_PRICE = re.compile(r"(రూపాయ|rupay|rupee|rupaye|rupees|\brs\.?\b|₹|रुपये|रुपया|रुपए)", re.I)
_ACCEPT = re.compile(r"^\s*(సరే|sare|ok|okay|theek hai|thik hai|ठीक है|हाँ|हां|haan|han|avunu|అవును|done|fine|deal)\b", re.I)


def guess_role(text: str, previous: list[str]) -> str:
    """customer | shopkeeper for a line whose speaker the microphone cannot tell apart."""
    t = text.strip()
    last = previous[-1] if previous else None
    other = {"customer": "shopkeeper", "shopkeeper": "customer"}
    if _CUSTOMER.search(t):
        return "customer"
    if _ACCEPT.search(t) and last in other:
        return other[last]
    if _PRICE.search(t):
        return "shopkeeper"
    if last in other:
        return other[last]
    return "customer"


def _num(x: float) -> str:
    return f"{x:g}"


def _qty(milli: int, unit: str) -> str:
    q = milli / 1000
    word = {"kg": "kilo", "g": "gram", "l": "litre", "ml": "millilitre", "piece": "piece", "pack": "pack"}.get(unit, unit)
    return f"{_num(q)} {word}{'s' if q != 1 and word in ('kilo', 'gram', 'litre', 'piece', 'pack') else ''}"


def _rupees(paise: int) -> str:
    return f"{_num(paise / 100)} rupees"


def _open(conn: Connection, m: Member, cid: str) -> list[dict]:
    return rows(conn, f"""select {D._FIELDS} from sd.decisions d join sd.products p on p.business_id = d.business_id and p.id = d.product_id
                          left join ss.app_users du on du.id = d.decided_by
                          where d.business_id = :b and d.conversation_id = cast(:c as uuid)
                            and d.status = any(array['pending', 'needs_clarification']) order by d.id""", b=m.business_id, c=cid)


def _question(d: dict) -> str:
    name, unc = d["product_name"], list(d["uncertainty"] or [])
    if d["agreement"] != "agreed":
        return f"I heard {_qty(d['qty_milli'], d['unit'])} of {name}, but the final price is not clear. What price did you agree?"
    if any("quantity not stated" in u for u in unc):
        return f"How much {name} did the customer take?"
    if any("list price" in u for u in unc):
        return f"The price for {name} sounds unusual: {_rupees(d['unit_price_paise'])} per {d['unit']}. Please say the quantity and price again."
    if float(d["confidence"]) < AUTO_MIN_CONFIDENCE:
        return f"I'm not sure about the {name} sale. Please repeat the quantity and the price."
    return f"Please check the {name} sale: {unc[0]}" if unc else f"Please confirm the {name} sale."


def auto_apply(conn: Connection, m: Member, cid: str, unresolved: list[dict] | None = None) -> dict:
    """Record every confidently agreed sale of this conversation; return what to say and what was done."""
    applied, asks = [], []
    for d in _open(conn, m, cid):
        unc = list(d["uncertainty"] or [])
        sure = (d["status"] == "pending" and d["agreement"] == "agreed" and float(d["confidence"]) >= AUTO_MIN_CONFIDENCE and not unc)
        if not sure:
            asks.append({"decision_id": d["id"], "version": d["version"], "say": _question(d)})
            continue
        try:
            out = D.confirm(conn, m, d["id"], f"agent-auto-{d['id']}-v{d['version']}", d["version"],
                            expected_product_id=d["product_id"], expected_qty_milli=d["qty_milli"],
                            expected_unit_price_paise=d["unit_price_paise"], expected_total_paise=d["total_paise"])
        except ApiError as e:
            asks.append({"decision_id": d["id"], "version": d["version"],
                         "say": f"I could not record the {d['product_name']} sale: {(e.detail or {}).get('message', '')} Please check it."})
            continue
        p = one(conn, "select stock_milli, unit, name from sd.products where business_id = :b and id = :p", b=m.business_id, p=d["product_id"])
        say = (f"Recorded: {_qty(d['qty_milli'], d['unit'])} of {d['product_name']} at {_rupees(d['unit_price_paise'])} "
               f"per {d['unit']}, total {_rupees(d['total_paise'])}. {p['name']} stock is now {_qty(p['stock_milli'], p['unit'])}.")
        applied.append({"decision_id": d["id"], "order_id": out["order"]["id"] if out.get("order") else None, "product": d["product_name"],
                        "qty_milli": d["qty_milli"], "unit": d["unit"], "unit_price_paise": d["unit_price_paise"],
                        "total_paise": d["total_paise"], "stock_milli": p["stock_milli"], "say": say})
    for u in unresolved or []:
        if u.get("reason"):
            asks.append({"utterance_id": u.get("utterance_id"), "say": f"I didn't understand \"{u.get('text', '')[:60]}\". Which product and price was that?"})
    return {"applied": applied, "asks": asks}


def speak(text_: str, lang: str = "en-IN") -> bytes:
    """Sarvam AI text-to-speech (bulbul:v3) for KAIRA's voice. Raises ApiError(503) when no key is configured, so the
    browser falls back to its own speech synthesis. The key is read on the server only."""
    import httpx

    from ..config import get_settings
    s = get_settings()
    key = s.sarvam_api_key
    if not key:
        raise ApiError(503, "tts_unavailable", "Server voice is not configured.")
    lang = lang if lang in ("en-IN", "hi-IN", "te-IN") else "en-IN"
    body = {"text": text_[:1500], "target_language_code": lang, "speaker": s.sarvam_tts_speaker, "model": s.sarvam_tts_model,
            "speech_sample_rate": 24000}
    try:
        r = httpx.post(f"{s.sarvam_base_url}/text-to-speech", json=body, headers={"api-subscription-key": key}, timeout=30)
    except httpx.HTTPError as e:
        raise ApiError(502, "tts_failed", f"The voice service did not respond ({type(e).__name__}).") from e
    if r.status_code != 200:
        raise ApiError(502, "tts_failed", f"The voice service refused the request ({r.status_code}).")
    return base64.b64decode("".join(r.json().get("audios") or []))

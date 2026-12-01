"""Sunday API (/api/sunday/*). Contract: docs/sunday/API.md. Every route resolves the caller's membership of {biz} on the
server (core.member); nothing in a request selects a business, user or role."""
from __future__ import annotations

from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.engine import Connection

from ..auth import current_user, limiter
from ..db import get_conn, get_engine
from ..errors import ApiError
from ..sunday import agent as A
from ..sunday import analytics as AN
from ..sunday import conversations as C
from ..sunday import core
from ..sunday import decisions as D
from ..sunday import live as L

router = APIRouter(prefix="/api/sunday")
Key = Field(..., min_length=8, max_length=80, pattern=r"^[A-Za-z0-9_.:-]+$")


def _m(conn, user, biz):
    return core.member(conn, user, biz)


async def _body(request: Request, limit: int) -> bytes:
    if request.headers.get("content-type", "").split(";")[0].strip() not in ("application/octet-stream", "audio/wav", "audio/x-wav", "audio/wave"):
        raise ApiError(415, "unsupported_media_type", "Send audio as application/octet-stream.")
    try:
        if int(request.headers.get("content-length", "0")) > limit:
            raise ApiError(413, "too_large", "The audio is too large.")
    except ValueError:
        pass
    buf = bytearray()
    async for part in request.stream():
        buf += part
        if len(buf) > limit:
            raise ApiError(413, "too_large", "The audio is too large.")
    return bytes(buf)


@router.get("/businesses")
def businesses(conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return {"items": core.businesses(conn, user)}


@router.get("/b/{biz}/summary")
def summary(biz: str, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return core.summary(conn, _m(conn, user, biz))


@router.get("/b/{biz}/insights")
def biz_insights(biz: str, window_days: int = Query(14, ge=7, le=90), conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    from ..sunday import insights as I
    return I.insights(conn, _m(conn, user, biz), window_days)


@router.get("/b/{biz}/categories")
def categories(biz: str, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return {"items": core.categories(conn, _m(conn, user, biz))}


@router.get("/b/{biz}/products")
def products(biz: str, q: str | None = Query(None, max_length=80), category: str | None = Query(None, max_length=80),
             conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return {"items": core.products(conn, _m(conn, user, biz), q, category)}


@router.get("/b/{biz}/products/{pid}")
def product(biz: str, pid: int, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    m = _m(conn, user, biz)
    p = core.product(conn, m, pid)
    return {**p, **AN.product_reorder_rule(conn, m.business_id, pid)}


class ProductPatch(BaseModel):
    price_paise: int | None = Field(None, gt=0, le=10_000_000)
    low_stock_milli: int | None = Field(None, ge=0, le=10_000_000_000)
    active: bool | None = None
    reason: str | None = Field(None, max_length=300)  # recorded in the price/availability audit
    # reorder overrides (owner decision 3; analytics.reorder_calc). Send null to clear an override (back to the business rule).
    reorder_cover_days: int | None = Field(None, ge=1, le=90)
    reorder_level_multiplier: Decimal | None = Field(None, ge=1, le=10, max_digits=3, decimal_places=1)
    pack_size_milli: int | None = Field(None, gt=0, le=10_000_000_000)   # purchasing unit in the product's unit (5000 = 5 kg)


@router.patch("/b/{biz}/products/{pid}")
def patch_product(biz: str, pid: int, body: ProductPatch, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    m = _m(conn, user, biz)
    sent = {k: getattr(body, k) for k in AN.REORDER_PRODUCT_FIELDS if k in body.model_fields_set}
    if sent:
        core.require_owner(m)
        try:
            AN.set_product_reorder_rule(conn, m.business_id, pid, sent)  # same transaction: update_product commits both
        except Exception:
            conn.rollback()
            raise
    p = core.update_product(conn, m, pid, body.model_dump())
    return {**p, **AN.product_reorder_rule(conn, m.business_id, pid)}


@router.get("/b/{biz}/products/{pid}/history")
def product_history(biz: str, pid: int, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    """Owner only: who changed this product's price, low-stock threshold or availability, when, old → new, and why."""
    return core.product_history(conn, _m(conn, user, biz), pid)


class Restock(BaseModel):
    qty_milli: int = Field(..., gt=0, le=10_000_000)
    idempotency_key: str = Key


@router.post("/b/{biz}/products/{pid}/restock")
def restock(biz: str, pid: int, body: Restock, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return core.restock(conn, _m(conn, user, biz), pid, body.qty_milli, body.idempotency_key)


class Line(BaseModel):
    product_id: int
    qty_milli: int = Field(..., gt=0, le=1_000_000)


class OrderIn(BaseModel):
    items: list[Line] = Field(..., min_length=1, max_length=50)
    idempotency_key: str = Key
    customer_name: str | None = Field(None, max_length=120)


@router.post("/b/{biz}/orders")
def create_order(biz: str, body: OrderIn, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    limiter.check(f"sunday-order:{user['id']}", 60)
    return core.create_order(conn, _m(conn, user, biz), [i.model_dump() for i in body.items], body.idempotency_key, body.customer_name)


@router.get("/b/{biz}/orders")
def orders(biz: str, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return {"items": core.orders(conn, _m(conn, user, biz))}


@router.get("/b/{biz}/inventory/movements")
def movements(biz: str, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return {"items": core.movements(conn, _m(conn, user, biz))}


# ───────────── conversations ─────────────

class ConvIn(BaseModel):
    kind: Literal["counter", "meeting"]
    title: str | None = Field(None, max_length=200)
    consent: bool = False


@router.post("/b/{biz}/conversations")
def create_conv(biz: str, body: ConvIn, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return C.create(conn, _m(conn, user, biz), body.kind, body.title, body.consent)


@router.get("/b/{biz}/conversations")
def list_conv(biz: str, kind: Literal["counter", "meeting"] | None = None, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return {"items": C.listing(conn, _m(conn, user, biz), kind)}


@router.get("/b/{biz}/conversations/{cid}")
def get_conv(biz: str, cid: str, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return C.get(conn, _m(conn, user, biz), cid)


class UttIn(BaseModel):
    text: str = Field(..., min_length=1, max_length=4000)
    speaker_role: Literal["shopkeeper", "customer", "unknown", "participant"]
    client_key: str = Key
    speaker_label: str | None = Field(None, max_length=120)
    speaker_confidence: float = Field(1.0, ge=0, le=1)
    origin: Literal["typed", "demo_script"] = "typed"
    # KAIRA voice agent (always-listening counter): guess the speaker when it is "unknown", then record confidently agreed
    # sales on their own and return what KAIRA should say (sunday/agent.py). Off by default: the counter page is unchanged.
    agent: bool = False


@router.post("/b/{biz}/conversations/{cid}/utterances")
def add_utt(biz: str, cid: str, body: UttIn, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    limiter.check(f"sunday-utt:{user['id']}", 240)
    m = _m(conn, user, biz)
    role, conf = body.speaker_role, body.speaker_confidence
    if body.agent and role == "unknown":
        prev = [r["speaker_role"] for r in core.rows(conn, """select speaker_role from sd.utterances where business_id = :b
                                                              and conversation_id = cast(:c as uuid) order by id""", b=m.business_id, c=cid)]
        role, conf = A.guess_role(body.text, prev), 0.7
    out = C.add_utterance(conn, m, cid, body.text, role, body.client_key, origin=body.origin,
                          speaker_confidence=conf, speaker_label=body.speaker_label)
    if body.agent and not out.get("duplicate"):
        out["agent"] = A.auto_apply(conn, m, cid, out.get("unresolved"))
    return out


@router.post("/b/{biz}/conversations/{cid}/end")
def end_conv(biz: str, cid: str, agent: bool = False, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    m = _m(conn, user, biz)
    out = C.end(conn, m, cid)
    if agent:
        out = {**out, "agent": A.auto_apply(conn, m, cid)}
    return out


class SpeakIn(BaseModel):
    text: str = Field(..., min_length=1, max_length=1500)
    lang: Literal["en-IN", "hi-IN", "te-IN"] = "en-IN"


@router.post("/b/{biz}/transcribe")
async def transcribe(biz: str, request: Request, lang: Literal["hi-IN", "te-IN", "en-IN", "auto"] = "auto",
                     conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    """One spoken question (16 kHz mono PCM16, at most 30 s) to text with the server's speech provider (Sarvam on the
    demo). Used by Ask KAIRA's hands-free conversation; nothing is stored. 503 when server listening is not configured."""
    _m(conn, user, biz)
    limiter.check(f"sunday-transcribe:{user['id']}", 120)
    from starlette.concurrency import run_in_threadpool

    from ..config import get_settings
    from ..live.stt import TranscriptionError, audio_problem, get_provider
    pcm = await _body(request, 30 * 16000 * 2)
    prov = get_provider(get_settings())
    if prov is None or not prov.ready()[0]:
        raise ApiError(503, "stt_unavailable", "Server listening is not configured.")
    why = audio_problem(pcm, max_seconds=30)
    if why:
        return {"text": "", "language": None, "skipped": why}
    try:
        tr = await run_in_threadpool(prov.transcribe, pcm, None if lang == "auto" else lang, True)
    except TranscriptionError as e:
        raise ApiError(502, "stt_failed", str(e)) from e
    return {"text": (tr.text or "").strip(), "language": tr.language}


@router.post("/b/{biz}/speak")
def speak(biz: str, body: SpeakIn, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    """KAIRA's spoken reply as WAV (Sarvam text-to-speech, key on the server only); 503 when not configured."""
    _m(conn, user, biz)
    limiter.check(f"sunday-speak:{user['id']}", 120)
    return Response(content=A.speak(body.text, body.lang), media_type="audio/wav")


class RedactIn(BaseModel):
    reason: str = Field(..., min_length=1, max_length=300)
    idempotency_key: str = Key
    confirm: bool = False


@router.post("/b/{biz}/conversations/{cid}/redact")
def redact_conv(biz: str, cid: str, body: RedactIn, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    """Consent withdrawn: remove this conversation's words everywhere Kaira copied them (owner only; sunday/privacy.py)."""
    from ..sunday import privacy as P
    m = _m(conn, user, biz)
    core.require_owner(m)
    if body.confirm is not True:
        raise ApiError(422, "confirmation_required", "Confirm that this conversation's words should be removed. This cannot be undone.")
    limiter.check(f"sunday-redact:{user['id']}", 20)
    return P.redact(conn, m, cid, body.reason, body.idempotency_key)


@router.post("/b/{biz}/conversations/{cid}/analyse")
def analyse(biz: str, cid: str, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    m = _m(conn, user, biz)
    limiter.check(f"sunday-analyse:{user['id']}", 20)  # re-runs extraction (and the optional LLM rewrite) on the whole meeting
    return C.analyse_meeting(conn, m, cid)


@router.get("/b/{biz}/conversations/{cid}/insights")
def insights(biz: str, cid: str, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return C.insights(conn, _m(conn, user, biz), cid)


@router.post("/b/{biz}/conversations/{cid}/upload")
async def upload(biz: str, cid: str, request: Request, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    limiter.check(f"sunday-upload:{user['id']}", 10)
    from starlette.concurrency import run_in_threadpool
    m = await run_in_threadpool(lambda: _m(conn, user, biz))  # a non-member is refused before 25 MB is read
    data = await _body(request, 25 * 1024 * 1024)
    return await run_in_threadpool(lambda: L.upload(conn, m, cid, data))


@router.get("/b/{biz}/actions/open")
def open_actions(biz: str, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return {"items": C.open_actions(conn, _m(conn, user, biz))}


@router.get("/b/{biz}/memory")
def memory(biz: str, q: str = Query("", max_length=100), conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return {"items": C.memory(conn, _m(conn, user, biz), q)}


# ───────────── live audio ─────────────

class LiveIn(BaseModel):
    consent: bool = False


@router.get("/live/provider")
def live_provider(user: dict = Depends(current_user)):
    return L.provider_info()


@router.post("/b/{biz}/conversations/{cid}/live")
def live_start(biz: str, cid: str, body: LiveIn, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return L.start(conn, _m(conn, user, biz), cid, body.consent)


@router.post("/b/{biz}/conversations/{cid}/live/{sid}/chunks")
async def live_chunk(biz: str, cid: str, sid: str, request: Request, seq: int = Query(..., ge=0, le=10_000_000),
                     offset_ms: int = Query(..., ge=0, le=86_400_000), after: int = Query(0, ge=0),
                     conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    limiter.check(f"sunday-live:{user['id']}", 600)
    from ..live.streams import MAX_CHUNK_BYTES
    data = await _body(request, MAX_CHUNK_BYTES)
    from starlette.concurrency import run_in_threadpool

    def go():
        st = L.stream(_m(conn, user, biz), cid, sid)
        ack = L.MANAGER.receive(st, seq, offset_ms, data)
        return {"ack": ack, "expected_seq": st.expected_seq, "state": st.state, "events": L.MANAGER.events_after(st, after)}
    return await run_in_threadpool(go)


@router.get("/b/{biz}/conversations/{cid}/live/{sid}/events")
def live_events(biz: str, cid: str, sid: str, request: Request, after: int = Query(0, ge=0), wait_ms: int = Query(0, ge=0, le=10000)):
    with get_engine().connect() as conn:  # no pooled connection is held during the long-poll
        user = current_user(request, conn)
        st = L.stream(_m(conn, user, biz), cid, sid)
    evs = L.MANAGER.events_after(st, after, wait_ms)
    return {"events": evs, **L.MANAGER.status(st)}


@router.post("/b/{biz}/conversations/{cid}/live/{sid}/stop")
def live_stop(biz: str, cid: str, sid: str, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    st = L.stream(_m(conn, user, biz), cid, sid)
    L.MANAGER.stop(st, reason="organiser")
    return L.MANAGER.status(st)


# ───────────── shopkeeper voice ─────────────

@router.get("/b/{biz}/speaker")
def speaker(biz: str, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return L.speaker_status(conn, _m(conn, user, biz))


@router.post("/b/{biz}/speaker/enrol")
async def speaker_enrol(biz: str, request: Request, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    data = await _body(request, 64000 * 30)
    return L.enrol(conn, _m(conn, user, biz), data)


@router.post("/b/{biz}/speaker/verify")
async def speaker_verify(biz: str, request: Request, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    limiter.check(f"sunday-verify:{user['id']}", 10)  # a score oracle must not be searchable at speed
    data = await _body(request, 64000 * 30)
    return L.verify(conn, _m(conn, user, biz), data)


# ───────────── decisions ─────────────

class KeyIn(BaseModel):
    idempotency_key: str = Key


class ConfirmIn(KeyIn):
    expected_version: int = Field(..., ge=1)
    # Bind the confirmation to exactly the terms the person saw (409 terms_mismatch otherwise). Optional for an agreed
    # decision; REQUIRED (all four, 422 terms_required otherwise) when the decision's `agreement` is not "agreed"
    # ("Not agreed" quote at the end of a conversation, or a price revised after agreement and not yet accepted).
    expected_product_id: int | None = None
    expected_qty_milli: int | None = Field(None, gt=0)
    expected_unit_price_paise: int | None = Field(None, gt=0)
    expected_total_paise: int | None = Field(None, gt=0)


class RejectIn(KeyIn):
    reason: str | None = Field(None, max_length=300)


class ClarifyIn(KeyIn):
    note: str = Field(..., min_length=1, max_length=500)


class EditIn(KeyIn):
    expected_version: int = Field(..., ge=1)
    product_id: int | None = None
    qty_milli: int | None = Field(None, gt=0, le=1_000_000)
    unit_price_paise: int | None = Field(None, gt=0, le=10_000_000)


@router.get("/b/{biz}/decisions")
def decisions(biz: str, status: Literal["open", "pending", "deferred", "needs_clarification", "confirmed", "rejected", "stale", "all"] = "open",
              conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return {"items": D.listing(conn, _m(conn, user, biz), status)}


@router.get("/b/{biz}/decisions/{did}")
def decision(biz: str, did: int, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return D.get(conn, _m(conn, user, biz), did)


@router.post("/b/{biz}/decisions/{did}/confirm")
def confirm(biz: str, did: int, body: ConfirmIn, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return D.confirm(conn, _m(conn, user, biz), did, body.idempotency_key, body.expected_version,
                     expected_product_id=body.expected_product_id, expected_qty_milli=body.expected_qty_milli,
                     expected_unit_price_paise=body.expected_unit_price_paise, expected_total_paise=body.expected_total_paise)


@router.post("/b/{biz}/decisions/{did}/reject")
def reject(biz: str, did: int, body: RejectIn, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return D.reject(conn, _m(conn, user, biz), did, body.idempotency_key, body.reason)


@router.post("/b/{biz}/decisions/{did}/defer")
def defer(biz: str, did: int, body: KeyIn, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return D.defer(conn, _m(conn, user, biz), did, body.idempotency_key)


@router.post("/b/{biz}/decisions/{did}/clarify")
def clarify(biz: str, did: int, body: ClarifyIn, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return D.clarify(conn, _m(conn, user, biz), did, body.idempotency_key, body.note)


@router.post("/b/{biz}/decisions/{did}/edit")
def edit(biz: str, did: int, body: EditIn, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return D.edit(conn, _m(conn, user, biz), did, body.idempotency_key, body.expected_version, body.product_id, body.qty_milli, body.unit_price_paise)

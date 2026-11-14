"""HTTP routes. Contract: docs/API_CONTRACT.md."""
from datetime import date, datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, File, Query, Request, Response, UploadFile
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy.engine import Connection

from .. import __version__
from ..assistant import orchestrator
from ..assistant.providers import llm_info
from .. import orgs
from ..auth import (audit, clear_session, client_key, current_user, issue_session, limiter, require_role, user_key,
                    verify_password)
from ..config import get_settings
from ..db import connect, get_conn, one, rows, scalar
from ..errors import ApiError, not_found
from ..services import alerts, decision_room, memory, memory_notes, ops, root_cause, scenarios
from .business import router as business_router

router = APIRouter(prefix="/api")
# Business routes first: /memory/discussions must be matched before /memory/{item_id}.
router.include_router(business_router)
ALLOWED_DAYS = (7, 14, 30, 60, 90, 180)


def days_param(days: int = Query(30, description="Look-back window: 7, 14, 30, 60, 90 or 180")) -> int:
    if days not in ALLOWED_DAYS:
        raise ApiError(422, "invalid_request", f"days must be one of {list(ALLOWED_DAYS)}.")
    return days


# ───────────────────────── system ─────────────────────────

@router.get("/health")
def health(conn: Connection = Depends(get_conn)):
    try:
        scalar(conn, "select 1")
        db = "ok"
    except Exception:
        db = "error"
    return {"status": "ok" if db == "ok" else "degraded", "database": db, "version": __version__}


@router.get("/meta")
def meta(conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    s = ops.sim(conn)
    stt = get_settings().stt_provider
    # The org is the caller's signed session org; there is no client-supplied org on authenticated routes.
    return {"org": {"key": user["org"], "name": s["org_name"], "tagline": s["org_tagline"], "synthetic": True, "banner": s["banner"]},
            "orgs": orgs.listing(),
            "sim_start": s["sim_start"].isoformat() if s["sim_start"] else None, "sim_as_of": s["sim_as_of"].isoformat(),
            "llm": llm_info(),
            "stt": {"provider": "browser" if stt in ("auto", "browser") else stt},
            "tts": {"provider": "browser"}}


# ───────────────────────── auth ─────────────────────────

class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=1, max_length=200)
    org: str | None = Field(None, max_length=40, description="Organisation key (default: saanjh)")


@router.post("/auth/login")
def login(body: LoginIn, request: Request, response: Response):
    limiter.check(f"login:{client_key(request)}", get_settings().login_rate_limit_per_minute)
    org = orgs.resolve(body.org)  # unknown/unconfigured → 404 before any database is touched
    with connect(org) as conn:
        return _login(body, org, request, response, conn)


def _login(body: LoginIn, org: str, request: Request, response: Response, conn: Connection) -> dict:
    u = one(conn, "select id, email, display_name, role, password_hash from ss.app_users where lower(email) = lower(:e)", e=body.email)
    if not u or not verify_password(body.password, u["password_hash"]):
        audit(conn, body.email, "auth.login_failed", None, {"ip": client_key(request)}); conn.commit()
        raise ApiError(401, "invalid_credentials", "Email or password is incorrect.")
    user = {"id": str(u["id"]), "email": u["email"], "display_name": u["display_name"], "role": u["role"]}
    issue_session(response, user, org)
    audit(conn, u["email"], "auth.login", None, {"ip": client_key(request)}); conn.commit()
    return {"user": user, "org": org}


@router.post("/auth/logout")
def logout(response: Response):
    clear_session(response)
    return {"ok": True}


@router.get("/auth/me")
def me(user: dict = Depends(current_user)):
    return {"user": {k: user[k] for k in ("id", "email", "display_name", "role")}, "org": user["org"]}


@router.get("/auth/orgs")
def auth_orgs():
    """Public: the organisations this deployment serves (keys + display names only)."""
    return {"default": orgs.DEFAULT_ORG, "orgs": orgs.listing()}


@router.get("/auth/demo-accounts")
def demo_accounts(org: str | None = Query(None, max_length=40)):
    with connect(orgs.resolve(org)) as conn:
        return [{"email": r["email"], "role": r["role"], "display_name": r["display_name"]}
                for r in rows(conn, "select email, role, display_name from ss.app_users where email like '%@demo.secondseat.app' or email like '%.demo.secondseat.app' "
                                    "order by case role when 'executive' then 0 when 'manager' then 1 when 'analyst' then 2 else 3 end")]


# ───────────────────────── overview ─────────────────────────

@router.get("/overview")
def overview(conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    from ..forecasting import summary as fsum
    s = ops.sim(conn)
    a = s["sim_as_of"]
    cur = ops.sales_window(conn, a - timedelta(days=29), a)
    prev = ops.sales_window(conn, a - timedelta(days=59), a - timedelta(days=30))
    inv = ops.inventory(conn, None, None, None)
    sups = ops.suppliers(conn)
    ful = ops.fulfilment(conn, 30)
    risk = ops.risks(conn)
    alerts = [{
        "prediction_id": str(r["id"]), "domain": r["domain"], "entity": {"type": r["entity_type"], "id": r["entity_id"], "name": r["entity_name"]},
        "summary": (f"{r['predicted_prob']*100:.0f}% probability of stockout between {r['target_start']} and {r['target_end']}" if r["domain"] == "stockout"
                    else f"{r['predicted_prob']*100:.0f}% probability this PO arrives late (target {r['target_end']})" if r["domain"] == "supplier_delay"
                    else f"Forecast revenue \u20b9{float(r['predicted_value']):,.0f} {r['target_start']}–{r['target_end']}" if r["domain"] == "revenue"
                    else f"Forecast demand {float(r['predicted_value']):.0f} units {r['target_start']}–{r['target_end']}"),
        "target_start": r["target_start"].isoformat(), "target_end": r["target_end"].isoformat(),
        "predicted_value": float(r["predicted_value"]) if r["predicted_value"] is not None else None,
        "predicted_prob": float(r["predicted_prob"]) if r["predicted_prob"] is not None else None,
    } for r in rows(conn, """
        select p.*, coalesce(pr.name, po.po_no, case when p.entity_type = 'organisation' then 'Whole company' end, p.entity_id) entity_name
        from ss.predictions p
        left join ss.products pr on p.entity_type='product' and pr.id::text = p.entity_id
        left join ss.purchase_orders po on p.entity_type='purchase_order' and po.id::text = p.entity_id
        where p.target_end > cast(:a as date) and p.domain in ('stockout','supplier_delay') and p.predicted_prob >= 0.5
          and p.model_version not like 'human:%'
          and not exists (select 1 from ss.predictions n where n.supersedes = p.id)
        order by p.predicted_prob desc limit 8""", a=a)]
    observations = []
    late_sup = [x for x in sups if x["trend"] == "deteriorating"]
    for x in late_sup[:2]:
        observations.append({"text": f"{x['name']}'s on-time rate fell from {x['on_time_prior_90d']}% in the previous 90 days to {x['on_time_rate_90d']}% in the last 90 days; "
                                     f"{x['revenue_dependency_pct']}% of 90-day revenue depends on its SKUs.",
                             "evidence": [{"table": "purchase_orders", "label": f"{x['name']} POs due in the last 90 days", "value": x["on_time_rate_90d"]}]})
    if cur["revenue"] and prev["revenue"]:
        observations.append({"text": f"Revenue over the last 30 days was ₹{cur['revenue']:,.0f}, {ops.pct(cur['revenue'], prev['revenue']):+}% vs the prior 30 days; "
                                     f"gross margin {cur['gross_margin_pct']}% (prior {prev['gross_margin_pct']}%).",
                             "evidence": [{"table": "orders", "label": "Revenue 30d", "value": cur["revenue"]}, {"table": "orders", "label": "Revenue prior 30d", "value": prev["revenue"]}]})
    od = [c for c in memory.commitments(conn, "open") if c["overdue_days"] > 0]
    if od:
        observations.append({"text": f"{len(od)} open commitments are overdue; the oldest is “{od[0]['description'][:110]}” ({od[0]['owner']['name']}, {od[0]['overdue_days']} days overdue).",
                             "evidence": [{"table": "commitments", "id": c["id"], "label": c["description"][:60]} for c in od[:3]]})
    try:
        led = fsum.domain_summary(conn).get("ledger", {})
        if led.get("predictions"):
            observations.append({"text": f"The prediction ledger holds {led['predictions']} predictions and {led['evaluations']} independent evaluations; "
                                         f"hash chain {'verified' if led.get('chain_verified') else 'NOT verified'}.",
                                 "evidence": [{"table": "predictions", "label": "ledger size", "value": led["predictions"]}]})
    except Exception:
        conn.rollback()
    return {
        "as_of": a.isoformat(),
        "kpis": {"revenue_30d": cur["revenue"], "revenue_prev_30d": prev["revenue"], "orders_30d": cur["orders"], "orders_prev_30d": prev["orders"],
                 "aov_30d": cur["aov"], "aov_prev_30d": prev["aov"], "gross_margin_pct_30d": cur["gross_margin_pct"], "gross_margin_pct_prev_30d": prev["gross_margin_pct"],
                 "return_rate_30d": cur["return_rate"], "return_rate_prev_30d": prev["return_rate"],
                 "late_delivery_rate_30d": ful["late_rate"], "stockout_skus": inv["summary"]["stockout_skus"],
                 "at_risk_skus": inv["summary"]["at_risk_skus"], "open_pos_delayed": sum(x["pos_late_open"] for x in sups)},
        "revenue_series": ops.daily_series(conn, a - timedelta(days=89), a),
        "risks": [r for r in risk if r["category"] != "supplier"][:6],
        "supplier_risks": [r for r in risk if r["category"] == "supplier"][:4],
        "recent_decisions": memory.decisions(conn, 6),
        "forecast_alerts": alerts,
        "observations": observations,
    }


# ───────────────────────── operations ─────────────────────────

@router.get("/ops/sales")
def ops_sales(days: int = Depends(days_param), conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return ops.sales(conn, days)


@router.get("/ops/inventory")
def ops_inventory(q: str | None = Query(None, max_length=100), category: str | None = Query(None, max_length=60),
                  status: Literal["stockout", "at_risk", "healthy", "excess"] | None = None,
                  conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return ops.inventory(conn, q, category, status)


@router.get("/ops/inventory/{product_id}")
def ops_inventory_item(product_id: int, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    d = ops.product_detail(conn, product_id)
    if not d:
        raise not_found("Product")
    return d


@router.get("/ops/suppliers")
def ops_suppliers(conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return {"items": ops.suppliers(conn)}


@router.get("/ops/suppliers/{supplier_id}")
def ops_supplier(supplier_id: int, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    d = ops.supplier_detail(conn, supplier_id)
    if not d:
        raise not_found("Supplier")
    return d


@router.get("/ops/fulfilment")
def ops_fulfilment(days: int = Depends(days_param), conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return ops.fulfilment(conn, days)


@router.get("/ops/risks")
def ops_risks(conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return {"items": ops.risks(conn)}


@router.get("/insights/root-cause/{product_id}")
def insights_root_cause(product_id: int, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    d = root_cause.analyse_product(conn, product_id)
    if not d:
        raise not_found("Product")
    return d


# ───────────────────────── memory ─────────────────────────

@router.get("/memory")
def memory_search(q: str | None = Query(None, max_length=200), kind: str | None = Query(None, max_length=40),
                  department: str | None = Query(None, max_length=60), date_from: date | None = Query(None, alias="from"),
                  date_to: date | None = Query(None, alias="to"), limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
                  category: str | None = Query(None, max_length=40),
                  epistemic_status: Literal["stated", "observed", "inferred", "unverified"] | None = None,
                  include_stale: bool = False,
                  conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return memory.search_memory(conn, q, kind, department, date_from, date_to, None, limit, offset, role=user["role"],
                                include_stale=include_stale, category=category, epistemic_status=epistemic_status)


@router.get("/memory/commitments")
def memory_commitments(status: Literal["open", "done", "missed"] | None = None, conn: Connection = Depends(get_conn),
                       user: dict = Depends(current_user)):
    return {"items": memory.commitments(conn, status)}


@router.get("/memory/decisions")
def memory_decisions(conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return {"items": memory.decisions(conn)}


@router.get("/memory/facets")
def memory_facets(conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return {"kinds": [r["kind"] for r in rows(conn, "select distinct kind from ss.memory_items order by 1")] + ["note"],
            "categories": list(NOTE_CATEGORIES), "epistemic_statuses": ["stated", "observed", "inferred", "unverified"],
            "departments": [r["department"] for r in rows(conn, "select distinct department from ss.memory_items order by 1")]}


@router.get("/memory/{item_id}")
def memory_item(item_id: str, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    d = memory.memory_detail(conn, item_id, user["role"])
    if not d:
        raise not_found("Memory item")
    return d


NOTE_CATEGORIES = ("fact", "decision", "preference", "commitment", "responsibility", "event", "lesson", "policy",
                   "relationship", "pattern", "question")


class EvidenceRef(BaseModel):
    table: str = Field(..., max_length=40)
    id: str | int
    label: str | None = Field(None, max_length=200)


class EntityRef(BaseModel):
    type: Literal["product", "supplier", "department", "employee", "customer", "purchase_order"]
    id: str | int
    name: str | None = Field(None, max_length=200)


class NoteIn(BaseModel):
    category: Literal[NOTE_CATEGORIES]  # type: ignore[valid-type]
    epistemic_status: Literal["stated", "observed", "inferred", "unverified"] = "stated"
    confidence: float = Field(0.5, ge=0, le=1)
    title: str = Field(..., min_length=3, max_length=200)
    body: str = Field(..., min_length=1, max_length=4000)
    department: str | None = Field(None, max_length=60)
    entities: list[EntityRef] = Field(default_factory=list, max_length=10)
    evidence: list[EvidenceRef] = Field(default_factory=list, max_length=20)
    valid_from: date | None = None
    valid_until: date | None = None
    min_role: Literal["viewer", "analyst", "manager", "executive"] = "viewer"
    # Set when the note is saved from an assistant conversation (must be the caller's own).
    conversation_id: str | None = Field(None, max_length=40)


class NoteCorrectIn(BaseModel):
    reason: str = Field(..., min_length=3, max_length=500)
    title: str | None = Field(None, min_length=3, max_length=200)
    body: str | None = Field(None, min_length=1, max_length=4000)
    epistemic_status: Literal["stated", "observed", "inferred", "unverified"] | None = None
    confidence: float | None = Field(None, ge=0, le=1)
    evidence: list[EvidenceRef] | None = Field(None, max_length=20)
    valid_until: date | None = None


class RetractIn(BaseModel):
    reason: str = Field(..., min_length=3, max_length=500)


def _note_data(m: BaseModel) -> dict:
    d = m.model_dump(exclude_none=True)
    for k in ("valid_from", "valid_until"):
        if k in d:
            d[k] = d[k].isoformat()
    return d


@router.post("/memory/notes")
def memory_note_create(body: NoteIn, conn: Connection = Depends(get_conn), user: dict = Depends(require_role("analyst"))):
    limiter.check(f"note:{user_key(user)}", 30)
    data = {**_note_data(body), "source": "user"}
    cid = data.pop("conversation_id", None)
    if cid:
        try:
            import uuid; uuid.UUID(cid)
        except ValueError:
            raise not_found("Conversation")
        c = one(conn, "select user_id from ss.conversations where id = cast(:i as uuid)", i=cid)
        if not c or str(c["user_id"]) != user["id"]:
            raise not_found("Conversation")
        data.update(source="conversation", source_id=cid)
    d = memory_notes.create_note(conn, user, data)
    audit(conn, user["email"], "memory.note_create", d["item"]["id"], {"category": body.category, "epistemic_status": body.epistemic_status})
    conn.commit()
    return d


@router.post("/memory/notes/{note_id}/correct")
def memory_note_correct(note_id: str, body: NoteCorrectIn, conn: Connection = Depends(get_conn),
                        user: dict = Depends(require_role("analyst"))):
    limiter.check(f"note:{user_key(user)}", 30)
    changes = _note_data(body)
    reason = changes.pop("reason")
    d = memory_notes.correct_note(conn, user, note_id, changes, retract=False, reason=reason)
    audit(conn, user["email"], "memory.note_correct", d["item"]["id"], {"supersedes": f"note:{note_id}"})
    conn.commit()
    return d


@router.post("/memory/notes/{note_id}/retract")
def memory_note_retract(note_id: str, body: RetractIn, conn: Connection = Depends(get_conn),
                        user: dict = Depends(require_role("analyst"))):
    limiter.check(f"note:{user_key(user)}", 30)
    d = memory_notes.correct_note(conn, user, note_id, {}, retract=True, reason=body.reason)
    audit(conn, user["email"], "memory.note_retract", d["item"]["id"], {"supersedes": f"note:{note_id}"})
    conn.commit()
    return d


# ───────────────────────── early-warning alerts ─────────────────────────

def _uuid_or_404(v: str, what: str) -> None:
    import uuid
    try:
        uuid.UUID(v)
    except ValueError:
        raise not_found(what)


@router.get("/alerts")
def alerts_list(status: Literal["active", "open", "acknowledged", "resolved", "all"] = "active",
                min_severity: Literal["low", "medium", "high"] = "medium",
                domain: str | None = Query(None, max_length=30),
                conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    alerts.ensure_scanned(conn)
    return alerts.list_alerts(conn, status, min_severity, domain)


@router.post("/alerts/scan")
def alerts_scan(conn: Connection = Depends(get_conn), user: dict = Depends(require_role("manager"))):
    res = alerts.scan(conn, actor="secondseat")
    audit(conn, user["email"], "alerts.scan", None, res)
    conn.commit()
    return res


@router.post("/internal/alerts/scan")
def alerts_scan_scheduled(request: Request):
    """For an external scheduler. Disabled (404) unless ALERT_SCAN_TOKEN is set; the token is compared
    in constant time and never logged. Uses the same idempotent, lock-protected scan as managers."""
    import hmac
    token = get_settings().alert_scan_token
    if not token:
        raise not_found("Route")
    limiter.check(f"scan:{client_key(request)}", 12)
    given = request.headers.get("x-scan-token", "")
    if not hmac.compare_digest(given.encode(), token.encode()):
        raise ApiError(401, "unauthenticated", "Invalid scheduler token.")
    # Every configured organisation is scanned in its own database (and audited there). The default org's
    # result stays at the top level for backward compatibility; `orgs` has one entry per organisation.
    per_org: dict[str, dict] = {}
    for key in orgs.available():
        try:
            with connect(key) as conn:
                r = alerts.scan(conn, actor="scheduler")
                audit(conn, "scheduler", "alerts.scan_scheduled", None, r)
                conn.commit()
            per_org[key] = r
        except Exception as e:  # one unreachable org must not block the others
            per_org[key] = {"error": type(e).__name__}
    return {**per_org.get(orgs.DEFAULT_ORG, {}), "orgs": per_org}


@router.get("/alerts/{alert_id}")
def alerts_get(alert_id: str, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    _uuid_or_404(alert_id, "Alert")
    a = alerts.get_alert(conn, alert_id)
    if not a:
        raise not_found("Alert")
    return a


class AlertActionIn(BaseModel):
    note: str | None = Field(None, max_length=2000)


def _alert_action(alert_id: str, action: str, body: AlertActionIn, conn: Connection, user: dict) -> dict:
    _uuid_or_404(alert_id, "Alert")
    a = alerts.transition(conn, alert_id, user["email"], action, (body.note or "").strip() or None)
    if not a:
        raise not_found("Alert")
    audit(conn, user["email"], f"alert.{action}", alert_id, {})
    conn.commit()
    return a


@router.post("/alerts/{alert_id}/acknowledge")
def alerts_ack(alert_id: str, body: AlertActionIn, conn: Connection = Depends(get_conn), user: dict = Depends(require_role("analyst"))):
    return _alert_action(alert_id, "acknowledge", body, conn, user)


@router.post("/alerts/{alert_id}/note")
def alerts_note(alert_id: str, body: AlertActionIn, conn: Connection = Depends(get_conn), user: dict = Depends(require_role("analyst"))):
    return _alert_action(alert_id, "note", body, conn, user)


@router.post("/alerts/{alert_id}/resolve")
def alerts_resolve(alert_id: str, body: AlertActionIn, conn: Connection = Depends(get_conn), user: dict = Depends(require_role("manager"))):
    return _alert_action(alert_id, "resolve", body, conn, user)


@router.post("/alerts/{alert_id}/reopen")
def alerts_reopen(alert_id: str, body: AlertActionIn, conn: Connection = Depends(get_conn), user: dict = Depends(require_role("manager"))):
    return _alert_action(alert_id, "reopen", body, conn, user)


# ───────────────────────── predictions ─────────────────────────

PRED_COLS = """p.id, p.seq, p.domain, p.entity_type, p.entity_id, p.origin, p.issued_as_of, p.data_cutoff, p.target_start, p.target_end,
               p.model_version, p.predicted_value, p.predicted_prob, p.interval_low, p.interval_high, p.interval_level, p.baselines,
               p.evidence, p.supersedes, p.evaluation_status, p.actual_value, p.actual_outcome, p.metrics, p.hash, p.prev_hash, p.recorded_at,
               p.evaluated_at, coalesce(pr.name, po.po_no || ' · ' || ppo.name, case when p.entity_type = 'organisation' then 'Whole company' end, p.entity_id) entity_name"""
PRED_FROM = """ss.prediction_status p
               left join ss.products pr on p.entity_type='product' and pr.id::text = p.entity_id
               left join ss.purchase_orders po on p.entity_type='purchase_order' and po.id::text = p.entity_id
               left join ss.products ppo on ppo.id = po.product_id"""


def _pred(r: dict) -> dict:
    out = {k: (v.isoformat() if isinstance(v, (date, datetime)) else v) for k, v in r.items()}
    for k in ("id", "supersedes"):
        out[k] = str(r[k]) if r[k] else None
    for k in ("predicted_value", "predicted_prob", "interval_low", "interval_high", "interval_level", "actual_value"):
        out[k] = float(r[k]) if r[k] is not None else None
    out["entity"] = {"type": r["entity_type"], "id": r["entity_id"], "name": r["entity_name"]}
    return out


@router.get("/predictions/summary")
def predictions_summary(conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    from ..forecasting import summary as fsum
    return fsum.domain_summary(conn)


@router.get("/predictions/verify")
def predictions_verify(conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    probs = rows(conn, "select * from ss.verify_ledger()")
    return {"verified": not probs, "problems": probs, "verified_at": datetime.now(timezone.utc).isoformat(),
            "predictions": scalar(conn, "select count(*) from ss.predictions"),
            "evaluations": scalar(conn, "select count(*) from ss.prediction_evaluations")}


@router.get("/predictions")
def predictions_list(domain: Literal["demand", "stockout", "supplier_delay", "revenue"] | None = None,
                     status: Literal["evaluated", "awaiting_outcome", "awaiting_evaluation"] | None = None,
                     entity_id: str | None = Query(None, max_length=40), origin: Literal["historical_replay", "live"] | None = None,
                     limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
                     conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    cond, params = ["true"], {"l": limit, "o": offset}
    for k, v in (("domain", domain), ("evaluation_status", status), ("entity_id", entity_id), ("origin", origin)):
        if v:
            cond.append(f"p.{k} = :{k}"); params[k] = v
    w = " and ".join(cond)
    total = scalar(conn, f"select count(*) from ss.prediction_status p where {w}", **params)
    items = [_pred(r) for r in rows(conn, f"select {PRED_COLS} from {PRED_FROM} where {w} order by p.seq desc limit :l offset :o", **params)]
    return {"items": items, "total": total}


@router.get("/predictions/{prediction_id}")
def prediction_detail(prediction_id: str, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    try:
        import uuid; uuid.UUID(prediction_id)
    except ValueError:
        raise not_found("Prediction")
    r = one(conn, f"select {PRED_COLS} from {PRED_FROM} where p.id = cast(:i as uuid)", i=prediction_id)
    if not r:
        raise not_found("Prediction")
    p = _pred(r)
    sup = one(conn, f"select {PRED_COLS} from {PRED_FROM} where p.id = cast(:i as uuid)", i=p["supersedes"]) if p["supersedes"] else None
    by = rows(conn, f"select {PRED_COLS} from {PRED_FROM} where p.supersedes = cast(:i as uuid) order by p.seq", i=prediction_id)
    return {"prediction": p, "evidence": r["evidence"], "supersedes": _pred(sup) if sup else None, "superseded_by": [_pred(x) for x in by]}


class ChallengeIn(BaseModel):
    predicted_value: float | None = Field(None, ge=0, le=1_000_000)
    predicted_prob: float | None = Field(None, ge=0, le=1)
    rationale: str = Field(..., min_length=5, max_length=500)


@router.post("/predictions/{prediction_id}/challenge")
def prediction_challenge(prediction_id: str, body: ChallengeIn, conn: Connection = Depends(get_conn),
                         user: dict = Depends(require_role("manager"))):
    """Record a human forecast against an open live model forecast (prediction tournament)."""
    from ..forecasting import human
    try:
        import uuid; uuid.UUID(prediction_id)
    except ValueError:
        raise not_found("Prediction")
    limiter.check(f"challenge:{user_key(user)}", 20)
    try:
        res = human.challenge(conn, user, prediction_id, predicted_value=body.predicted_value,
                              predicted_prob=body.predicted_prob, rationale=body.rationale.strip())
    except human.ChallengeError as e:
        conn.rollback()
        raise ApiError(409 if "already" in str(e) else 422, "invalid_request" if "already" not in str(e) else "conflict", str(e))
    audit(conn, user["email"], "prediction.human_challenge", res["id"], {"challenges": prediction_id})
    conn.commit()
    return {"id": res["id"], "seq": res["seq"], "hash": res["hash"], "challenges": prediction_id}


class RunIn(BaseModel):
    domain: Literal["demand", "stockout", "supplier_delay", "revenue"] | None = None


@router.post("/predictions/run")
def predictions_run(body: RunIn, conn: Connection = Depends(get_conn), user: dict = Depends(require_role("executive"))):
    from ..forecasting import replay
    a = ops.sim(conn)["sim_as_of"]
    res = replay.issue_live_forecasts(conn, a, [body.domain] if body.domain else None)
    audit(conn, user["email"], "predictions.run_live", body.domain, res if isinstance(res, dict) else {"result": str(res)})
    conn.commit()
    return res if isinstance(res, dict) else {"created": res}


# ───────────────────────── decision room ─────────────────────────

class ReviewIn(BaseModel):
    proposal: str = Field(..., min_length=5, max_length=2000)


class FinalIn(BaseModel):
    final_decision: Literal["accepted", "modified", "rejected"]
    note: str | None = Field(None, max_length=2000)


class OutcomeIn(BaseModel):
    outcome: str = Field(..., min_length=2, max_length=2000)


@router.post("/decisions/review")
def decisions_review(body: ReviewIn, request: Request, conn: Connection = Depends(get_conn), user: dict = Depends(require_role("manager"))):
    limiter.check(f"review:{user_key(user)}", 20)
    res = decision_room.create_review(conn, user, body.proposal.strip())
    audit(conn, user["email"], "decision_review.create", res["id"], {"verdict": res["verdict"]})
    conn.commit()
    return res


@router.get("/decisions/reviews")
def decisions_reviews(conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return {"items": decision_room.list_reviews(conn)}


@router.get("/decisions/reviews/{review_id}")
def decisions_review_get(review_id: str, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    try:
        import uuid; uuid.UUID(review_id)
    except ValueError:
        raise not_found("Review")
    r = decision_room.get_review(conn, review_id)
    if not r:
        raise not_found("Review")
    return r


@router.post("/decisions/reviews/{review_id}/final")
def decisions_final(review_id: str, body: FinalIn, conn: Connection = Depends(get_conn), user: dict = Depends(require_role("manager"))):
    r = decisions_review_get(review_id, conn, user)
    if r["final_decision"]:
        raise ApiError(409, "conflict", "A final decision has already been recorded for this review.")
    decision_room.record_final(conn, review_id, user, body.final_decision, body.note)
    audit(conn, user["email"], "decision_review.final", review_id, {"final_decision": body.final_decision})
    conn.commit()
    return decision_room.get_review(conn, review_id)


@router.post("/decisions/reviews/{review_id}/outcome")
def decisions_outcome(review_id: str, body: OutcomeIn, conn: Connection = Depends(get_conn), user: dict = Depends(require_role("manager"))):
    r = decisions_review_get(review_id, conn, user)
    if not r["final_decision"]:
        raise ApiError(409, "conflict", "Record the management decision before its outcome.")
    decision_room.record_outcome(conn, review_id, body.outcome, user)
    audit(conn, user["email"], "decision_review.outcome", review_id, {})
    conn.commit()
    return decision_room.get_review(conn, review_id)


class ReviewNoteIn(BaseModel):
    kind: Literal["lesson", "follow_up", "note"]
    body: str = Field(..., min_length=1, max_length=4000)
    follow_up_on: date | None = None


@router.post("/decisions/reviews/{review_id}/notes")
def decisions_note(review_id: str, body: ReviewNoteIn, conn: Connection = Depends(get_conn), user: dict = Depends(require_role("manager"))):
    decisions_review_get(review_id, conn, user)
    if body.kind == "follow_up" and not body.follow_up_on:
        raise ApiError(422, "invalid_request", "follow_up_on is required for a follow-up.")
    decision_room.add_note(conn, review_id, user, body.kind, body.body.strip(), body.follow_up_on)
    audit(conn, user["email"], f"decision_review.{body.kind}", review_id, {})
    conn.commit()
    return decision_room.get_review(conn, review_id)


@router.get("/decisions/follow-ups")
def decisions_follow_ups(conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return {"items": decision_room.follow_ups_due(conn)}


# ───────────────────────── scenarios ─────────────────────────

ScenarioKind = Literal["order_quantity", "promotion", "supplier_change", "reorder_point", "delivery_commitment",
                       "demand_supply_shock", "price_change", "order_cancellation", "supplier_outage"]


def _small_inputs(v: dict) -> dict:
    import json as _json
    if len(_json.dumps(v, default=str)) > 2048:
        raise ValueError("inputs must be at most 2 KB")
    return v


class ScenarioIn(BaseModel):
    kind: ScenarioKind
    inputs: dict

    @field_validator("inputs")
    @classmethod
    def _cap(cls, v: dict) -> dict:
        return _small_inputs(v)


class ScenarioVariant(BaseModel):
    label: str | None = Field(None, max_length=60)
    inputs: dict

    @field_validator("inputs")
    @classmethod
    def _cap(cls, v: dict) -> dict:
        return _small_inputs(v)


class ScenarioCompareIn(BaseModel):
    kind: ScenarioKind
    variants: list[ScenarioVariant] = Field(..., min_length=2, max_length=4)


@router.post("/scenarios/compare")
def scenarios_compare(body: ScenarioCompareIn, conn: Connection = Depends(get_conn), user: dict = Depends(require_role("analyst"))):
    for _ in body.variants:   # each variant is a full simulation run
        limiter.check(f"scenario:{user_key(user)}", 30)
    res = scenarios.compare(conn, user, body.kind, [v.model_dump() for v in body.variants])
    conn.commit()
    return res


@router.post("/scenarios/run")
def scenarios_run(body: ScenarioIn, conn: Connection = Depends(get_conn), user: dict = Depends(require_role("analyst"))):
    limiter.check(f"scenario:{user_key(user)}", 30)
    res = scenarios.run(conn, user, body.kind, body.inputs)
    conn.commit()
    return res


@router.get("/scenarios")
def scenarios_list(conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return {"items": scenarios.history(conn)}


# ───────────────────────── assistant & voice ─────────────────────────

class ChatIn(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    conversation_id: str | None = Field(None, max_length=40)
    channel: Literal["text", "voice"] = "text"


@router.post("/assistant/chat")
def assistant_chat(body: ChatIn, conn: Connection = Depends(get_conn), user: dict = Depends(require_role("analyst"))):
    limiter.check(f"chat:{user_key(user)}", get_settings().rate_limit_per_minute)
    s = ops.sim(conn)
    return orchestrator.chat(conn, user, body.message.strip(), body.conversation_id, body.channel, s["org_name"], s["sim_as_of"].isoformat())


@router.get("/assistant/conversations")
def assistant_conversations(limit: int = Query(20, ge=1, le=100), conn: Connection = Depends(get_conn),
                            user: dict = Depends(current_user)):
    """The caller's own recent conversations (never anyone else's), newest first."""
    return {"items": [{"id": str(r["id"]), "channel": r["channel"], "created_at": r["created_at"].isoformat(),
                       "last_at": r["last_at"].isoformat() if r["last_at"] else None, "messages": r["n"],
                       "title": (r["first"] or "")[:90]}
                      for r in rows(conn, """
            select c.id, c.channel, c.created_at, max(m.created_at) last_at, count(m.id) n,
                   (select content from ss.messages f where f.conversation_id = c.id and f.role = 'user' order by f.id limit 1) first
            from ss.conversations c left join ss.messages m on m.conversation_id = c.id
            where c.user_id = cast(:u as uuid) group by c.id having count(m.id) > 0
            order by max(m.created_at) desc limit :l""", u=user["id"], l=limit)]}


@router.get("/assistant/conversations/{conversation_id}")
def assistant_conversation(conversation_id: str, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    try:
        import uuid; uuid.UUID(conversation_id)
    except ValueError:
        raise not_found("Conversation")
    c = one(conn, "select user_id from ss.conversations where id = cast(:i as uuid)", i=conversation_id)
    if not c or str(c["user_id"]) != user["id"]:
        raise not_found("Conversation")
    return {"messages": [{**m, "created_at": m["created_at"].isoformat()} for m in rows(conn,
            "select role, content, created_at, tool_trace, provider from ss.messages where conversation_id = cast(:i as uuid) order by id", i=conversation_id)]}


@router.post("/voice/transcribe")
async def voice_transcribe(audio: UploadFile = File(...), user: dict = Depends(require_role("analyst"))):
    # No server-side STT provider is configured in this deployment; the client falls
    # back to the browser's Web Speech API. The adapter seam is kept here.
    raise ApiError(501, "stt_unavailable", "Server speech-to-text is not configured; use the browser speech recognition fallback.")


class SpeakIn(BaseModel):
    text: str = Field(..., min_length=1, max_length=4000)


@router.post("/voice/speak")
def voice_speak(body: SpeakIn, user: dict = Depends(require_role("analyst"))):
    raise ApiError(501, "tts_unavailable", "Server text-to-speech is not configured; use the browser speech synthesis fallback.")


# ───────────────────────── admin ─────────────────────────

@router.get("/admin/audit")
def admin_audit(limit: int = Query(100, ge=1, le=500), conn: Connection = Depends(get_conn), user: dict = Depends(require_role("executive"))):
    return {"items": [{**r, "at": r["at"].isoformat()} for r in rows(conn, "select * from ss.audit_events order by id desc limit :l", l=limit)]}


@router.get("/admin/tool-calls")
def admin_tool_calls(limit: int = Query(100, ge=1, le=500), conn: Connection = Depends(get_conn), user: dict = Depends(require_role("executive"))):
    out = []
    for r in rows(conn, """select m.id, m.created_at, m.provider, m.tool_trace, u.email, c.channel
                           from ss.messages m join ss.conversations c on c.id=m.conversation_id join ss.app_users u on u.id=c.user_id
                           where m.role='assistant' order by m.id desc limit :l""", l=limit):
        for t in r["tool_trace"] or []:
            out.append({"message_id": r["id"], "at": r["created_at"].isoformat(), "user": r["email"], "channel": r["channel"],
                        "provider": r["provider"], **t})
    return {"items": out}

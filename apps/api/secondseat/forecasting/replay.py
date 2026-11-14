"""Walk-forward historical replay and live forecast issuance.

At each cutoff the replay builds a point-in-time :class:`~.features.Snapshot` (nothing
after the cutoff is readable), runs the models and baselines, and appends the forecasts
to the ledger with ``data_cutoff = issued_as_of = cutoff (23:59:59 IST)``. Forecast
targets always start the day after the cutoff (also enforced by a CHECK constraint).
"""
from __future__ import annotations

import time as _time
import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta

import numpy as np
from sqlalchemy import text
from sqlalchemy.engine import Connection

from . import MODEL_VERSIONS
from .evaluation import evaluate_due
from .features import HERO_SKU, Snapshot, build_snapshot, cutoff_date, cutoff_for
from .ledger import record_predictions
from .models import (DEMAND_BASELINES, INTERVAL_LEVEL, InboundPO, PORecord, ReorderPolicy, cover_rule,
                     damped_ets_forecast, fit_platt, forecast_demand_hist_avg, platt_apply, forecast_revenue_baseline, revenue_baselines,
                     fit_supplier_delay, forecast_demand, stockout_climatology, stockout_probability)

DOMAINS = ("demand", "stockout", "supplier_delay", "revenue")
DEMAND_HORIZON = 7
STOCKOUT_HORIZON = 14
TOP_DEMAND_SKUS = 60
TOP_STOCKOUT_SKUS = 40
REVISION_THRESHOLD = 0.15   # issue a superseding supplier-delay forecast when P(late) moves this much
MIN_ACTIVE_DAYS = 14


def _r(x, n=4):
    return None if x is None else round(float(x), n)


def _base_row(snap: Snapshot, origin: str, domain: str, entity_type: str, entity_id, start: date, end: date):
    return {"id": str(uuid.uuid4()), "domain": domain, "entity_type": entity_type, "entity_id": str(entity_id),
            "origin": origin, "issued_as_of": snap.cutoff, "data_cutoff": snap.cutoff,
            "target_start": start, "target_end": end, "model_version": MODEL_VERSIONS[domain]}


class _Context:
    """Per-snapshot derived quantities shared by the three domains."""

    def __init__(self, snap: Snapshot):
        self.snap = snap
        dh = snap.demand
        self.cd = snap.cutoff_date
        self.idx = dh.index
        self.active_days = dh.active.sum(1)
        self.units28 = (dh.units * dh.active)[:, -28:].sum(1)
        self.units7 = (dh.units * dh.active)[:, -7:].sum(1)
        self.avg28 = self.units28 / np.maximum(dh.active[:, -28:].sum(1), 1)
        self.rev28 = (dh.revenue * dh.active)[:, -28:].sum(1)
        self.demand_targets = self._select_demand_targets()
        self._demand = None
        self._sup = None

    def _select_demand_targets(self, top_n: int = TOP_DEMAND_SKUS) -> list[int]:
        """Row indices: top SKUs by trailing-28-day revenue at the cutoff, plus the hero SKU."""
        eligible = np.nonzero(self.active_days >= MIN_ACTIVE_DAYS)[0]
        order = eligible[np.argsort(-self.rev28[eligible], kind="stable")]
        chosen = [int(i) for i in order[:top_n] if self.rev28[i] > 0]
        hero = next((p for p in self.snap.products if p["sku"] == HERO_SKU), None)
        if hero and hero["id"] in self.idx:
            h = self.idx[hero["id"]]
            if h not in chosen and self.active_days[h] >= 7:
                chosen.append(h)
        return chosen

    @property
    def demand(self):
        if self._demand is None:
            dh = self.snap.demand
            pool = np.zeros(len(dh.product_ids), bool)
            pool[self.demand_targets] = True
            self._demand = forecast_demand(dh.units, dh.active, dh.dows, DEMAND_HORIZON, pool=pool)
        return self._demand

    @property
    def supplier_model(self):
        if self._sup is None:
            hist = []
            for po in self.snap.purchase_orders:
                s = self.snap.suppliers.get(po.supplier_id)
                hist.append(PORecord(po.supplier_id, po.ordered_on.toordinal(), po.promised_on.toordinal(),
                                     po.received_on.toordinal() if po.received_on else None,
                                     s["base_lead_days"] if s else 14))
            self._sup = (fit_supplier_delay(hist, self.cd.toordinal()), hist)
        return self._sup[0]

    def supplier_track_record(self, supplier_id: int) -> tuple[int, int]:
        """(resolved POs, on-time POs) for a supplier, as known at the cutoff."""
        self.supplier_model
        n = ok = 0
        cdo = self.cd.toordinal()
        for r in self._sup[1]:
            if r.supplier_id != supplier_id or r.promised_ord > cdo:
                continue
            n += 1
            ok += int(r.received_ord is not None and r.received_ord <= r.promised_ord)
        return n, ok


# ───────────────────────── per-domain forecast builders ─────────────────────────

def demand_forecasts(ctx: _Context, origin: str) -> list[dict]:
    snap, dh = ctx.snap, ctx.snap.demand
    chosen = ctx.demand_targets
    if not chosen:
        return []
    challenger = ctx.demand          # damped-ETS 1.1: kept for the stockout domain and as a recorded challenger
    pool = np.zeros(len(dh.product_ids), bool)
    pool[chosen] = True
    res = forecast_demand_hist_avg(dh.units, dh.active, DEMAND_HORIZON, pool=pool)
    # The production method is the historical average, so it is not also listed as a baseline; the retired
    # model is, so the ledger keeps measuring whether the switch was right.
    base = {name: fn(dh.units, dh.active, DEMAND_HORIZON) for name, fn in DEMAND_BASELINES.items() if name != "historical_average"}
    base["damped_ets_challenger"] = challenger.total
    start, end = ctx.cd + timedelta(days=1), ctx.cd + timedelta(days=DEMAND_HORIZON)
    rows = []
    for i in chosen:
        pid = int(dh.product_ids[i])
        prod = snap.product_by_id[pid]
        inv = snap.inventory.latest.get(pid)
        row = _base_row(snap, origin, "demand", "product", pid, start, end)
        row.update(
            predicted_value=_r(res["total"][i], 3), interval_low=_r(res["low"][i], 3), interval_high=_r(res["high"][i], 3),
            interval_level=INTERVAL_LEVEL,
            baselines={k: {"value": _r(v[i], 3)} for k, v in base.items()},
            evidence=[
                {"table": "products", "id": pid, "label": "SKU", "value": prod["sku"]},
                {"table": "order_items", "label": "Units ordered, trailing 28 days", "value": int(ctx.units28[i])},
                {"table": "order_items", "label": "Units ordered, last 7 days", "value": int(ctx.units7[i])},
                {"table": "order_items", "label": "Revenue, trailing 28 days (INR)", "value": round(float(ctx.rev28[i]), 2)},
                {"table": "inventory_snapshots", "label": "Available at cutoff",
                 "value": None if inv is None else int(inv["available"])},
                {"table": "model", "label": "Method", "value": "historical average of active days (beat damped ETS on chronological validation)"},
                {"table": "model", "label": "Nominal 80% interval: residual quantiles q10/q90 (n). Measured coverage in validation ~77%",
                 "value": f"{res['q_low']:.2f}/{res['q_high']:.2f} (n={res['n_residuals']})"},
            ])
        rows.append(row)
    return rows


def _inbound_for(ctx: _Context, pid: int) -> tuple[list[InboundPO], list[dict]]:
    sm = ctx.supplier_model
    out, ev = [], []
    for po in ctx.snap.purchase_orders:
        if po.product_id != pid or not po.open:
            continue
        s = ctx.snap.suppliers.get(po.supplier_id, {"base_lead_days": 14})
        p_late, d_late = sm.predict(po.supplier_id, po.ordered_on.toordinal(), po.promised_on.toordinal(),
                                    s["base_lead_days"])
        out.append(InboundPO(po.qty, (po.promised_on - ctx.cd).days, p_late, d_late))
        ev.append({"table": "purchase_orders", "id": po.id, "label": f"Open PO {po.po_no} promised {po.promised_on}",
                   "value": f"qty {po.qty}, P(late)={p_late:.2f}"})
    return out, ev


def _reorder_policy(ctx: _Context, pid: int, recent: int = 3):
    """Median trigger position / qty / promised lead of the SKU's last few POs before the cutoff."""
    hist = [r for r in ctx.snap.reorder_history.get(pid, []) if r["position"] is not None][-recent:]
    if not hist:
        return None, None
    prod = ctx.snap.product_by_id[pid]
    s = ctx.snap.suppliers.get(prod["supplier_id"], {"base_lead_days": 14})
    lead = int(np.median([r["promised_lead"] for r in hist]))
    o = ctx.cd.toordinal()
    p_late, d_late = ctx.supplier_model.predict(prod["supplier_id"], o, o + lead, s["base_lead_days"])
    pol = ReorderPolicy(float(np.median([r["position"] for r in hist])), float(np.median([r["qty"] for r in hist])),
                        lead, p_late, d_late)
    ev = {"table": "purchase_orders", "label": f"Learned reorder policy (last {len(hist)} POs)",
          "value": f"reorder below position {pol.trigger_position:.0f}, qty {pol.qty:.0f}, lead {lead}d"}
    return pol, ev


def stockout_forecasts(ctx: _Context, origin: str, *, top_n: int = TOP_STOCKOUT_SKUS) -> list[dict]:
    snap, dh = ctx.snap, ctx.snap.demand
    cands = []
    for pid, inv in snap.inventory.latest.items():
        i = ctx.idx.get(pid)
        if i is None or inv["available"] <= 0 or ctx.active_days[i] < MIN_ACTIVE_DAYS:
            continue
        if (ctx.cd - inv["snapshot_date"]).days > 3:
            continue  # stale stock position; not forecastable
        cover = inv["available"] / max(ctx.avg28[i], 0.01)
        cands.append((cover, pid, i))
    cands.sort()
    cands = cands[:top_n]
    if not cands:
        return []
    alpha = ctx.demand.alpha
    fc14 = damped_ets_forecast(dh.units, dh.active, dh.dows, STOCKOUT_HORIZON, alpha=alpha).daily
    pids = [c[1] for c in cands]
    inbound, inbound_ev = zip(*[_inbound_for(ctx, pid) for pid in pids])
    avail = np.array([snap.inventory.latest[pid]["available"] for pid in pids], float)
    rows_i = [c[2] for c in cands]
    policies = [_reorder_policy(ctx, pid) for pid in pids]
    raw = stockout_probability(avail, fc14[rows_i], list(inbound), nb_size=ctx.demand.nb_size,
                               seed=int(ctx.cd.toordinal()), reorder=[p[0] for p in policies])
    # 1.2: Platt recalibration fitted on this org's earlier stockout forecasts whose windows ended by the cutoff
    # (scripts/study_forecast_credibility.py). Too few pairs -> the raw Monte Carlo probability, as in 1.1.
    pairs = snap.stockout_calibration
    coef = fit_platt([c.p_raw for c in pairs], [c.outcome for c in pairs])
    probs = platt_apply(raw, coef)
    cal_ev = {"table": "model", "label": "Recalibration (Platt on earlier forecasts whose outcome was known at the cutoff)",
              "value": (f"p = expit({coef[0]:.3f} + {coef[1]:.3f}*logit(p_raw)); {len(pairs)} pairs, "
                        f"{sum(c.outcome for c in pairs)} stock-outs") if coef else
                       f"not applied: {len(pairs)} pairs is too little history; raw Monte Carlo probability used"}
    clim, per = stockout_climatology(snap.inventory.stockout_days, snap.inventory.first_day,
                                     snap.inventory.last_day, horizon=STOCKOUT_HORIZON, product_ids=pids)
    rule = cover_rule(avail, ctx.avg28[rows_i], STOCKOUT_HORIZON)
    start, end = ctx.cd + timedelta(days=1), ctx.cd + timedelta(days=STOCKOUT_HORIZON)
    rows = []
    for k, (cover, pid, i) in enumerate(cands):
        prod = snap.product_by_id[pid]
        row = _base_row(snap, origin, "stockout", "product", pid, start, end)
        row.update(
            predicted_prob=_r(probs[k]),
            baselines={"climatology": {"prob": _r(clim)}, "historical_base_rate": {"prob": _r(per[pid])},
                       "cover_rule": {"prob": float(rule[k])}, "mc_uncalibrated": {"prob": _r(raw[k])}},
            evidence=[
                {"table": "products", "id": pid, "label": "SKU", "value": prod["sku"]},
                {"table": "inventory_snapshots", "label": f"Available on {snap.inventory.latest[pid]['snapshot_date']}",
                 "value": int(avail[k])},
                {"table": "order_items", "label": "Avg daily units, trailing 28 days", "value": _r(ctx.avg28[i], 2)},
                {"table": "derived", "label": "Days of cover", "value": _r(cover, 1)},
                {"table": "model", "label": f"Expected units next {STOCKOUT_HORIZON} days",
                 "value": _r(fc14[i].sum(), 1)},
                *inbound_ev[k],
                *([policies[k][1]] if policies[k][1] else []),
                {"table": "model", "label": "Monte Carlo probability before recalibration", "value": _r(raw[k])},
                cal_ev,
            ])
        rows.append(row)
    return rows


def supplier_delay_forecasts(ctx: _Context, origin: str, *, latest: dict, until: date | None = None,
                             revise_threshold: float | None = REVISION_THRESHOLD) -> list[dict]:
    """One forecast per open PO whose promised date is after the cutoff.

    ``latest`` maps PO id -> (prediction id, prob) of the newest earlier forecast. If one
    exists, a new forecast is issued only when P(late) moved by >= ``revise_threshold``
    (``None`` = always re-issue), and it references the earlier one via ``supersedes``.
    """
    snap, sm = ctx.snap, ctx.supplier_model
    rows = []
    for po in snap.purchase_orders:
        if not po.open or po.promised_on <= ctx.cd:
            continue
        if until is not None and po.promised_on > until:
            continue
        s = snap.suppliers.get(po.supplier_id)
        if s is None:
            continue
        p, d_late = sm.predict(po.supplier_id, po.ordered_on.toordinal(), po.promised_on.toordinal(),
                               s["base_lead_days"])
        prev = latest.get(po.id)
        if prev is not None and revise_threshold is not None and abs(p - prev[1]) < revise_threshold:
            continue
        n, ok = ctx.supplier_track_record(po.supplier_id)
        row = _base_row(snap, origin, "supplier_delay", "purchase_order", po.id, ctx.cd + timedelta(days=1),
                        po.promised_on)
        row.update(
            predicted_prob=_r(p), predicted_value=_r(p * d_late, 2), supersedes=prev[0] if prev else None,
            baselines=sm.baseline(),
            evidence=[
                {"table": "purchase_orders", "id": po.id, "label": f"PO {po.po_no}",
                 "value": f"qty {po.qty}, ordered {po.ordered_on}, promised {po.promised_on}"},
                {"table": "suppliers", "id": po.supplier_id, "label": f"Supplier {s['code']} on-time rate before cutoff",
                 "value": f"{ok}/{n}" + (f" ({ok / n:.0%})" if n else "")},
                {"table": "suppliers", "id": po.supplier_id, "label": "Promised lead vs base lead (days)",
                 "value": f"{(po.promised_on - po.ordered_on).days} vs {s['base_lead_days']}"},
                {"table": "model", "label": "Expected delay if late (days)", "value": _r(d_late, 1)},
                {"table": "model", "label": "Pooled late rate before cutoff (recency-weighted)",
                 "value": _r(sm.global_rate, 3)},
            ])
        rows.append(row)
        latest[po.id] = (row["id"], p)
    return rows


def revenue_forecasts(ctx: _Context, origin: str) -> list[dict]:
    """One company-wide forecast of revenue (order line totals, all orders placed) for the next 7 days."""
    snap, dh = ctx.snap, ctx.snap.demand
    R = dh.revenue.sum(0)
    if R.size < 35 or R[-28:].sum() <= 0:
        return []
    res = forecast_revenue_baseline(R, dh.dows, DEMAND_HORIZON)
    base = revenue_baselines(R, DEMAND_HORIZON)
    start, end = ctx.cd + timedelta(days=1), ctx.cd + timedelta(days=DEMAND_HORIZON)
    row = _base_row(snap, origin, "revenue", "organisation", "company", start, end)
    row.update(
        predicted_value=_r(res["total"], 2), interval_low=_r(res["low"], 2), interval_high=_r(res["high"], 2),
        interval_level=INTERVAL_LEVEL,
        baselines={k: {"value": _r(v, 2)} for k, v in base.items()},
        evidence=[
            {"table": "order_items", "label": "Revenue, last 7 days (INR)", "value": round(float(R[-7:].sum()), 2)},
            {"table": "order_items", "label": "Revenue, trailing 28 days (INR)", "value": round(float(R[-28:].sum()), 2)},
            {"table": "model", "label": "Method", "value": "28-day moving average (beat damped ETS in the offline backtest)"},
            {"table": "model", "label": "Nominal 80% interval (not a coverage guarantee)",
             "value": f"{res['interval']}; ±{(np.exp(res['log_halfwidth']) - 1) * 100:.0f}%. In the offline backtest this method's "
                      "adaptive-conformal intervals contained the actual 64% / 71% of the time (dev / test, 117 daily origins), "
                      "i.e. they under-cover; "
                      "see the scorecard's measured coverage."},
        ])
    return [row]


def backfill_domain(conn: Connection, domain: str, *, commit: bool = True, log=None) -> dict:
    """Issue historical-replay forecasts for a newly added domain at every replay cutoff that already
    exists in the ledger but has none for this domain. Each forecast uses only the point-in-time
    snapshot at its cutoff (same anti-leakage boundary as the original replay); recorded_at is the
    real insertion time, so the ledger shows when the backfill happened."""
    if domain != "revenue":
        raise ValueError("only the revenue domain supports backfill")
    have = {cutoff_date(r[0]) for r in conn.execute(text(
        "select distinct data_cutoff from ss.predictions where origin = 'historical_replay' and domain = :d"), {"d": domain})}
    cutoffs = sorted({cutoff_date(r[0]) for r in conn.execute(text(
        "select distinct data_cutoff from ss.predictions where origin = 'historical_replay'"))} - have)
    created = 0
    for cd in cutoffs:
        rows = revenue_forecasts(_Context(build_snapshot(conn, cutoff_for(cd))), "historical_replay")
        record_predictions(conn, rows)
        created += len(rows)
        if commit:
            conn.commit()
        if log:
            log(f"cutoff {cd}: {len(rows)} revenue forecast(s)")
    return {"domain": domain, "cutoffs": len(cutoffs), "created": created}


# ───────────────────────── orchestration ─────────────────────────

def _latest_supplier_predictions(conn: Connection) -> dict:
    latest = {}
    for eid, pid, prob in conn.execute(text(
            "select entity_id, id, predicted_prob::float8 from ss.predictions "
            "where domain = 'supplier_delay' order by seq")):
        latest[int(eid)] = (str(pid), prob)
    return latest


def run_historical_replay(conn: Connection, start: date, end: date, *, cadence_days: int = 7,
                          commit: bool = True, evaluate: bool = True, log=None) -> dict:
    """Issue origin='historical_replay' forecasts at cutoffs start, start+cadence, ... and score them.

    Only targets ending on/before ``end`` are issued, so every replay forecast becomes
    scoreable at ``end``. Cutoffs already present in the ledger are skipped (resumable).
    With ``commit=True`` each cutoff is committed in its own transaction.
    """
    t0 = _time.perf_counter()
    done = {cutoff_date(r[0]) for r in conn.execute(text(
        "select distinct data_cutoff from ss.predictions where origin = 'historical_replay'"))}
    latest = _latest_supplier_predictions(conn)
    created = defaultdict(int)
    cutoffs = []
    c = start
    while c + timedelta(days=DEMAND_HORIZON) <= end:
        cutoffs.append(c)
        c += timedelta(days=cadence_days)
    skipped = 0
    for cd in cutoffs:
        if cd in done:
            skipped += 1
            continue
        t1 = _time.perf_counter()
        snap = build_snapshot(conn, cutoff_for(cd))
        ctx = _Context(snap)
        rows = demand_forecasts(ctx, "historical_replay")
        if cd + timedelta(days=STOCKOUT_HORIZON) <= end:
            rows += stockout_forecasts(ctx, "historical_replay")
        rows += supplier_delay_forecasts(ctx, "historical_replay", latest=latest, until=end)
        rows += revenue_forecasts(ctx, "historical_replay")
        record_predictions(conn, rows)
        if commit:
            conn.commit()
        for r in rows:
            created[r["domain"]] += 1
        if log:
            log(f"cutoff {cd}: {len(rows)} predictions ({_time.perf_counter() - t1:.1f}s)")
    evaluated = 0
    if evaluate:
        evaluated = evaluate_due(conn, end)
        if commit:
            conn.commit()
    return {"cutoffs": len(cutoffs), "cutoffs_skipped": skipped, "created": dict(created),
            "created_total": sum(created.values()), "evaluated": evaluated,
            "seconds": round(_time.perf_counter() - t0, 1)}


def issue_live_forecasts(conn: Connection, as_of: date | datetime, domains=None) -> dict:
    """Issue origin='live' forecasts as of ``as_of`` (targets start the next day; they stay
    awaiting_outcome until data beyond as_of exists). Idempotent per (domain, entity, cutoff).
    Does not commit."""
    cd = as_of if isinstance(as_of, date) and not isinstance(as_of, datetime) else cutoff_date(as_of)
    domains = tuple(domains or DOMAINS)
    bad = set(domains) - set(DOMAINS)
    if bad:
        raise ValueError(f"unknown domains {sorted(bad)}")
    cutoff = cutoff_for(cd)
    existing = {(d, e) for d, e in conn.execute(text(
        "select domain, entity_id from ss.predictions where origin = 'live' and data_cutoff = :c"), {"c": cutoff})}
    snap = build_snapshot(conn, cutoff)
    ctx = _Context(snap)
    rows = []
    if "demand" in domains:
        rows += demand_forecasts(ctx, "live")
    if "stockout" in domains:
        rows += stockout_forecasts(ctx, "live")
    if "supplier_delay" in domains:
        latest = _latest_supplier_predictions(conn)
        rows += supplier_delay_forecasts(ctx, "live", latest=latest, revise_threshold=None)
    if "revenue" in domains:
        rows += revenue_forecasts(ctx, "live")
    rows = [r for r in rows if (r["domain"], r["entity_id"]) not in existing]
    record_predictions(conn, rows)
    by = defaultdict(int)
    for r in rows:
        by[r["domain"]] += 1
    return {"created": len(rows), "by_domain": dict(by), "as_of": cd.isoformat()}

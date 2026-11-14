"""Forecast credibility study: walk-forward diagnosis and pre-registered challengers, per domain and per org.

READ-ONLY and offline. The session is opened with ``SET TRANSACTION READ ONLY``; nothing is written to the ledger
(``ss.predictions`` / ``ss.prediction_evaluations``) or anywhere else. All data is SYNTHETIC.

Usage:
  python scripts/study_forecast_credibility.py \
      --database-url postgresql://ss_api:localdev@localhost:54330/wovenwhale \
      --database-url postgresql://ss_api:localdev@localhost:54330/postgres [--out study.json]

Information set (no future data)
- Weekly cutoffs exactly as the historical replay: sim_start+21d, then every 7 days while the target fits before
  sim_as_of (demand / revenue / supplier: 7-day targets; stockout: 14-day targets).
- At each cutoff every forecast, baseline and candidate feature is built from
  ``features.build_snapshot(conn, cutoff_for(cutoff))`` only (the same cutoff-bounded builder production uses), via the
  production helpers in ``forecasting/replay.py`` and ``forecasting/models.py``.
- Outcomes are computed separately, with the evaluator's definitions (forecasting/evaluation.py), from data after the
  cutoff; they are never passed to a forecaster.

PRE-REGISTRATION (fixed before any test-half result was computed; do not edit after running)
- Split: per org and per domain, cutoffs sorted chronologically; development = first floor(n/2) cutoffs,
  test = the rest. Revenue daily-origin study: development = first half of the origins.
- "Best baseline" in a half = the baseline with the lowest primary metric in that half (the ledger's choice rule).
  Demand baselines: seasonal_naive, moving_average_28d, damped_ets_challenger. Stockout: climatology,
  historical_base_rate, cover_rule. Supplier delay: historical_base_rate, promised_date. Revenue: seasonal_naive,
  historical_average (moving_average_28d is the production model).
- Candidates (<= 3 per domain):
  demand   D1 hist-avg excluding stock-out (censored) days, i.e. days with available <= 0 in the snapshot history
           D2 28-day moving average excluding stock-out days
           D3 fixed blend 0.25 * damped-ETS + 0.75 * hist-avg (flagged for re-test in the earlier report)
  stockout S1 Platt recalibration of the production Monte Carlo probability: logistic on logit(p)
           S2 shrink towards the per-SKU historical base rate: w * p_mc + (1 - w) * p_hbr, w on a 0.1 grid (Brier)
           S3 logistic days-of-cover model on 5 cutoff features: log1p(cover days), log1p(inbound promised within 14d /
              (avg28*14+1)), demand CV over 28d, supplier on-time rate before the cutoff, log1p(avg7/avg28)
           Fitted per org on development cutoffs only (L2 1.0 on standardised features). Their development metric is
           leave-one-cutoff-out within development (so it is out-of-sample too); test uses the fit on all development.
  supplier P1 unweighted per-supplier late rate shrunk to the pooled rate (strength 5); no recency, no tight adj.
           P2 logistic on [logit(P1 rate), tight-promise flag, log promised lead, log qty], fit as stockout S3.
  revenue  R1 seasonal naive (= sum of the last 7 days) instead of the 28-day moving average.
- Decision rule: adopt a candidate only if, on BOTH orgs, it is strictly better than the current model AND the best
  baseline on development, and on test its primary metric is no worse than the best baseline's by more than 2%
  (skill >= -0.02, the ledger's "no material difference" band). Several passing -> the one with the larger mean
  development improvement over the current model. Otherwise keep the current model.
  Revenue: R1 is itself a baseline, so the rule is: adopt only if R1 beats MA28 on development AND test on both orgs in
  the daily-origin study; the 20 weekly ledger-style origins are reported with block-bootstrap intervals only.
- Primary metrics: demand / revenue MAE; stockout / supplier Brier (also log loss and ECE reported).

Operationalisation check (added after the decision above, reported separately, not used to choose): production cannot
use a one-off development fit, so the adopted S1 is re-run as an expanding-window refit — at each cutoff, Platt is fit
(``models.fit_platt``) on every earlier stockout forecast whose 14-day window ended on/before that cutoff, falling back
to the raw probability with < 100 pairs or < 5 events. This is exactly what stockout-mc-platt-1.2 does live.

Disclosure: the diagnosis that motivated these candidates looked at the full ledger history (both halves), so the test
half is out-of-sample for the fitted parameters but not for the choice of candidate families.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "api"))

import sqlalchemy as sa  # noqa: E402

from secondseat.forecasting.features import build_snapshot, cutoff_for  # noqa: E402
from secondseat.forecasting.models import (fit_platt, forecast_demand_hist_avg, historical_average,  # noqa: E402
                                           moving_average, platt_apply, seasonal_naive, calibration_bins)
from secondseat.forecasting.replay import (DEMAND_HORIZON, STOCKOUT_HORIZON, _Context,  # noqa: E402
                                           stockout_forecasts, supplier_delay_forecasts)
from secondseat.forecasting.summary import expected_calibration_error, log_loss  # noqa: E402

DEV_FRACTION_RULE = "first floor(n/2) cutoffs"
NOT_WORSE = 0.02
SEED = 20261114

# ───────────────────────── outcome data (evaluation side only) ─────────────────────────
Q_UNITS = sa.text("""select oi.product_id, (o.placed_at at time zone 'Asia/Kolkata')::date d, sum(oi.qty)::float8
                     from ss.orders o join ss.order_items oi on oi.order_id = o.id group by 1, 2""")
Q_REV = sa.text("""select (o.placed_at at time zone 'Asia/Kolkata')::date d, sum(oi.line_total)::float8
                   from ss.orders o join ss.order_items oi on oi.order_id = o.id group by 1 order by 1""")
Q_SNAP = sa.text("select product_id, snapshot_date, available from ss.inventory_snapshots")
Q_PO = sa.text("select id, promised_on, received_on from ss.purchase_orders")
Q_PROMO = sa.text("select starts_on, ends_on, scope_category from ss.promotions")


def _sa(u):
    return u.replace("postgresql://", "postgresql+psycopg://", 1) if u.startswith("postgresql://") else u


def _sigmoid(x):
    return 1 / (1 + np.exp(-np.clip(x, -30, 30)))


def _logit(p):
    p = np.clip(np.asarray(p, float), 0.005, 0.995)
    return np.log(p / (1 - p))


def fit_logistic(X, y, l2=1.0, iters=50):
    """Newton-IRLS logistic regression on standardised X with an unpenalised intercept. Returns a predict fn."""
    X = np.asarray(X, float)
    mu, sd = X.mean(0), X.std(0)
    sd[sd == 0] = 1
    Z = np.column_stack([np.ones(len(X)), (X - mu) / sd])
    w = np.zeros(Z.shape[1])
    pen = np.full(Z.shape[1], l2)
    pen[0] = 0
    for _ in range(iters):
        p = _sigmoid(Z @ w)
        g = Z.T @ (p - y) + pen * w
        H = (Z * (p * (1 - p))[:, None]).T @ Z + np.diag(pen) + 1e-9 * np.eye(len(w))
        step = np.linalg.solve(H, g)
        w -= step
        if np.abs(step).max() < 1e-8:
            break
    return lambda Xn: _sigmoid(np.column_stack([np.ones(len(Xn)), (np.asarray(Xn, float) - mu) / sd]) @ w)


def prob_metrics(p, y):
    p, y = np.asarray(p, float), np.asarray(y, float)
    if not len(p):
        return None
    bins = calibration_bins(p, y, 10)
    return {"n": int(len(p)), "events": int(y.sum()), "brier": float(np.mean((p - y) ** 2)),
            "log_loss": log_loss(list(p), list(y)), "ece": expected_calibration_error(bins), "mean_p": float(p.mean()),
            "observed_rate": float(y.mean())}


def block_bootstrap_ci(d, block, reps=5000, seed=SEED):
    """Moving-block bootstrap 95% CI of mean(d)."""
    d = np.asarray(d, float)
    n = len(d)
    if n < 2:
        return None
    block = max(1, min(block, n))
    rng = np.random.default_rng(seed)
    starts = np.arange(n - block + 1)
    k = int(np.ceil(n / block))
    means = np.empty(reps)
    for r in range(reps):
        s = rng.choice(starts, k)
        idx = (s[:, None] + np.arange(block)[None, :]).ravel()[:n]
        means[r] = d[idx].mean()
    return [float(np.quantile(means, 0.025)), float(np.quantile(means, 0.975))]


# ───────────────────────── collection (one pass over cutoffs) ─────────────────────────

def collect(url: str, log) -> dict:
    eng = sa.create_engine(_sa(url))
    with eng.connect() as conn:
        conn.execute(sa.text("set transaction read only"))
        st = dict(conn.execute(sa.text("select key, value from ss.org_settings")).all())
        start, as_of = date.fromisoformat(st["sim_start"]), date.fromisoformat(st["sim_as_of"])
        units = defaultdict(float)
        for pid, d, u in conn.execute(Q_UNITS):
            units[(pid, d)] += u
        rev = dict(conn.execute(Q_REV).all())
        avail = {(pid, d): a for pid, d, a in conn.execute(Q_SNAP)}
        pos = {i: (pr, rc) for i, pr, rc in conn.execute(Q_PO)}
        promos = list(conn.execute(Q_PROMO).all())
        sku_of = dict(conn.execute(sa.text("select id, sku from ss.products")).all())
        cutoffs = []
        c = start + timedelta(days=21)
        while c + timedelta(days=DEMAND_HORIZON) <= as_of:
            cutoffs.append(c)
            c += timedelta(days=7)
        out = {"org": st.get("org_name"), "sim_start": start.isoformat(), "sim_as_of": as_of.isoformat(),
               "cutoffs": [x.isoformat() for x in cutoffs], "demand": [], "stockout": [], "supplier": [], "revenue": []}
        latest_sup: dict = {}

        def promo_overlap(cat, a, b):
            return any(s <= b and e >= a and (sc is None or sc == cat) for s, e, sc in promos)

        for cd in cutoffs:
            snap = build_snapshot(conn, cutoff_for(cd))
            ctx = _Context(snap)
            dh = snap.demand
            T = dh.units.shape[1]
            # stock-out (censored) day mask from the snapshot's own inventory history (<= cutoff)
            so_mask = np.zeros_like(dh.active)
            start_ord = dh.start.toordinal()
            for pid, days in snap.inventory.stockout_days.items():
                i = ctx.idx.get(pid)
                if i is None:
                    continue
                for o in days:
                    j = o - start_ord
                    if 0 <= j < T:
                        so_mask[i, j] = True
            act_unc = dh.active & ~so_mask
            # ── demand
            tg = ctx.demand_targets
            if tg:
                pool = np.zeros(len(dh.product_ids), bool)
                pool[tg] = True
                cur = forecast_demand_hist_avg(dh.units, dh.active, DEMAND_HORIZON, pool=pool)["total"]
                ets = ctx.demand.total
                ma28 = moving_average(dh.units, dh.active, DEMAND_HORIZON, 28)
                sn = seasonal_naive(dh.units, dh.active, DEMAND_HORIZON)
                d1 = historical_average(dh.units, act_unc, DEMAND_HORIZON)
                d2 = moving_average(dh.units, act_unc, DEMAND_HORIZON, 28)
                t0, t1 = cd + timedelta(days=1), cd + timedelta(days=DEMAND_HORIZON)
                for i in tg:
                    pid = int(dh.product_ids[i])
                    cat = snap.product_by_id[pid]["category"]
                    actual = sum(units.get((pid, t0 + timedelta(days=k)), 0.0) for k in range(DEMAND_HORIZON))
                    tavail = [avail.get((pid, t0 + timedelta(days=k))) for k in range(DEMAND_HORIZON)]
                    inv = snap.inventory.latest.get(pid)
                    out["demand"].append({
                        "cutoff": cd.isoformat(), "pid": pid, "actual": actual,
                        "current": float(cur[i]), "damped_ets_challenger": float(ets[i]), "moving_average_28d": float(ma28[i]),
                        "seasonal_naive": float(sn[i]), "D1": float(d1[i]), "D2": float(d2[i]),
                        "D3": float(0.25 * ets[i] + 0.75 * cur[i]),
                        "avg28": float(ctx.avg28[i]),
                        "stockout_days_28": int(so_mask[i, -28:].sum()),
                        "stockout_at_cutoff": bool(inv is not None and inv["available"] <= 0),
                        "target_censored": any(a is not None and a <= 0 for a in tavail),
                        "promo_in_target": promo_overlap(cat, t0, t1),
                        "promo_prev_week": promo_overlap(cat, cd - timedelta(days=6), cd)})
            # ── stockout (14-day)
            if cd + timedelta(days=STOCKOUT_HORIZON) <= as_of:
                rows = stockout_forecasts(ctx, "study")
                for r in rows:
                    pid = int(r["entity_id"])
                    i = ctx.idx[pid]
                    t0 = cd + timedelta(days=1)
                    vals = [avail[(pid, t0 + timedelta(days=k))] for k in range(STOCKOUT_HORIZON)
                            if (pid, t0 + timedelta(days=k)) in avail]
                    if len(vals) < STOCKOUT_HORIZON // 2:
                        continue
                    a = float(snap.inventory.latest[pid]["available"])
                    avg28, avg7 = float(ctx.avg28[i]), float(ctx.units7[i] / 7)
                    y28 = (dh.units[i] * dh.active[i])[-28:]
                    cv = float(np.clip(y28.std() / max(y28.mean(), 1e-6), 0, 5))
                    inb14 = sum(po.qty for po in snap.purchase_orders
                                if po.product_id == pid and po.open and (po.promised_on - cd).days <= STOCKOUT_HORIZON)
                    open_qty = sum(po.qty for po in snap.purchase_orders if po.product_id == pid and po.open)
                    sup = snap.product_by_id[pid]["supplier_id"]
                    n_s, ok_s = ctx.supplier_track_record(sup)
                    cover = a / max(avg28, 0.01)
                    out["stockout"].append({
                        "cutoff": cd.isoformat(), "pid": pid, "sku": sku_of.get(pid), "y": float(min(vals) <= 0),
                        "p_mc": float(r["baselines"]["mc_uncalibrated"]["prob"]),  # the 1.1 Monte Carlo probability
                        "climatology": r["baselines"]["climatology"]["prob"],
                        "historical_base_rate": r["baselines"]["historical_base_rate"]["prob"],
                        "cover_rule": r["baselines"]["cover_rule"]["prob"],
                        "available": a, "avg28": avg28, "avg7": avg7, "cover": cover, "inbound14": float(inb14),
                        "open_qty": float(open_qty), "has_policy": bool(ctx.snap.reorder_history.get(pid)),
                        "x": [float(np.log1p(cover)), float(np.log1p(inb14 / (avg28 * 14 + 1))), cv,
                              (ok_s / n_s) if n_s else 0.85, float(np.log1p(avg7 / max(avg28, 0.01)))]})
            # ── supplier delay (as the replay issues them: first sight + revisions >= 0.15)
            srows = supplier_delay_forecasts(ctx, "study", latest=latest_sup, until=as_of)
            hist = ctx._sup[1]
            g_late = [(r.received_ord is None or r.received_ord > r.promised_ord) for r in hist if r.promised_ord <= cd.toordinal()]
            g = (sum(g_late) + 1) / (len(g_late) + 2)
            per = defaultdict(lambda: [0, 0])
            for r in hist:
                if r.promised_ord <= cd.toordinal():
                    per[r.supplier_id][0] += int(r.received_ord is None or r.received_ord > r.promised_ord)
                    per[r.supplier_id][1] += 1
            po_by_id = {po.id: po for po in snap.purchase_orders}
            for r in srows:
                po = po_by_id[int(r["entity_id"])]
                promised, received = pos[po.id]
                if promised > as_of:
                    continue
                late = received is None or received > promised
                lt, nn = per.get(po.supplier_id, [0, 0])
                p1 = (lt + 5 * g) / (nn + 5)
                base = snap.suppliers[po.supplier_id]["base_lead_days"]
                lead = (po.promised_on - po.ordered_on).days
                out["supplier"].append({
                    "cutoff": cd.isoformat(), "po": po.id, "y": float(late), "p_model": float(r["predicted_prob"]),
                    "historical_base_rate": r["baselines"]["historical_base_rate"]["prob"],
                    "promised_date": 0.0, "P1": float(p1),
                    "x": [float(_logit(p1)), float(lead < 0.9 * base), float(np.log(max(lead, 1))), float(np.log(max(po.qty, 1)))]})
            # ── revenue (company, 7-day)
            R = dh.revenue.sum(0)
            if R.size >= 35 and R[-28:].sum() > 0:
                t0 = cd + timedelta(days=1)
                Y, A = R[None, :], np.ones((1, R.size), bool)
                out["revenue"].append({
                    "cutoff": cd.isoformat(), "actual": sum(rev.get(t0 + timedelta(days=k), 0.0) for k in range(7)),
                    "current": float(moving_average(Y, A, 7, 28)[0]), "seasonal_naive": float(seasonal_naive(Y, A, 7)[0]),
                    "historical_average": float(historical_average(Y, A, 7)[0])})
            log(f"{out['org']} {cd}: demand {len(tg)}, stockout so far {len(out['stockout'])}, supplier {len(out['supplier'])}")
            del snap, ctx
        days = [start + timedelta(i) for i in range((as_of - start).days + 1)]
        out["daily_revenue"] = [rev.get(d, 0.0) for d in days]
        conn.rollback()
    eng.dispose()
    return out


# ───────────────────────── analysis ─────────────────────────

def split(cutoffs):
    cs = sorted(set(cutoffs))
    h = len(cs) // 2
    return set(cs[:h]), set(cs[h:])


def mae(rows, k):
    return float(np.mean([abs(r["actual"] - r[k]) for r in rows])) if rows else None


def analyse_demand(rows):
    dev_c, test_c = split(r["cutoff"] for r in rows)
    bases = ("seasonal_naive", "moving_average_28d", "damped_ets_challenger")
    keys = ("current",) + bases + ("D1", "D2", "D3")
    res = {"n": len(rows), "dev_cutoffs": len(dev_c), "test_cutoffs": len(test_c)}
    for part, cs in (("dev", dev_c), ("test", test_c)):
        sub = [r for r in rows if r["cutoff"] in cs]
        m = {k: mae(sub, k) for k in keys}
        best = min(bases, key=lambda k: m[k])
        res[part] = {"n": len(sub), "mae": m, "best_baseline": best}
        # cutoff-block bootstrap of (candidate - best baseline) MAE difference
        res[part]["ci_vs_best"] = {}
        bycut = defaultdict(list)
        for r in sub:
            bycut[r["cutoff"]].append(r)
        for k in ("current", "D1", "D2", "D3"):
            d = [np.mean([abs(r["actual"] - r[k]) - abs(r["actual"] - r[best]) for r in bycut[c]]) for c in sorted(bycut)]
            res[part]["ci_vs_best"][k] = block_bootstrap_ci(d, 1)
    # diagnosis slices (whole period)
    tiers = np.quantile([r["avg28"] for r in rows], [1 / 3, 2 / 3])
    sl = {"low_volume": lambda r: r["avg28"] <= tiers[0], "mid_volume": lambda r: tiers[0] < r["avg28"] <= tiers[1],
          "high_volume": lambda r: r["avg28"] > tiers[1], "stockout_at_cutoff": lambda r: r["stockout_at_cutoff"],
          "stockout_days_in_last_28": lambda r: r["stockout_days_28"] > 0, "target_window_censored": lambda r: r["target_censored"],
          "promo_in_target": lambda r: r["promo_in_target"], "promo_prev_week_not_target": lambda r: r["promo_prev_week"] and not r["promo_in_target"],
          "no_promo_no_stockout": lambda r: not r["promo_in_target"] and not r["promo_prev_week"] and not r["target_censored"]}
    res["slices"] = {}
    for name, f in sl.items():
        sub = [r for r in rows if f(r)]
        if sub:
            res["slices"][name] = {"n": len(sub), **{k: round(mae(sub, k), 3) for k in ("current", "moving_average_28d", "damped_ets_challenger", "D1", "D2", "D3")},
                                   "bias_current": round(float(np.mean([r["actual"] - r["current"] for r in sub])), 3)}
    months = sorted({r["cutoff"][:7] for r in rows})
    res["by_month"] = {m: {k: round(mae([r for r in rows if r["cutoff"][:7] == m], k), 3) for k in ("current", "moving_average_28d", "damped_ets_challenger")}
                       for m in months}
    return res


def _loco(rows, fit_predict):
    """Leave-one-cutoff-out predictions within ``rows``."""
    out = np.zeros(len(rows))
    cs = sorted({r["cutoff"] for r in rows})
    for c in cs:
        tr = [r for r in rows if r["cutoff"] != c]
        te_idx = [i for i, r in enumerate(rows) if r["cutoff"] == c]
        pred = fit_predict(tr, [rows[i] for i in te_idx])
        out[te_idx] = pred
    return out


def _platt(tr, te, key):
    y = np.array([r["y"] for r in tr])
    if y.sum() == 0:
        return np.full(len(te), 0.5 / (len(tr) + 1))
    f = fit_logistic(_logit([r[key] for r in tr])[:, None], y, l2=1e-3)
    return f(_logit([r[key] for r in te])[:, None])


def _shrink(tr, te):
    y = np.array([r["y"] for r in tr])
    pm, pb = np.array([r["p_mc"] for r in tr]), np.array([r["historical_base_rate"] for r in tr])
    ws = np.round(np.arange(0, 1.01, 0.1), 2)
    w = min(ws, key=lambda w: (np.mean((w * pm + (1 - w) * pb - y) ** 2), -w))
    return np.array([w * r["p_mc"] + (1 - w) * r["historical_base_rate"] for r in te])


def _logreg(tr, te):
    y = np.array([r["y"] for r in tr])
    if y.sum() == 0:
        return np.full(len(te), 0.5 / (len(tr) + 1))
    f = fit_logistic(np.array([r["x"] for r in tr]), y, l2=1.0)
    return f(np.array([r["x"] for r in te]))


def analyse_prob(rows, current, bases, cands):
    dev_c, test_c = split(r["cutoff"] for r in rows)
    dev = [r for r in rows if r["cutoff"] in dev_c]
    test = [r for r in rows if r["cutoff"] in test_c]
    res = {"n": len(rows), "dev_cutoffs": len(dev_c), "test_cutoffs": len(test_c)}
    for part, sub in (("dev", dev), ("test", test)):
        y = np.array([r["y"] for r in sub])
        m = {"current": prob_metrics([r[current] for r in sub], y)}
        for b in bases:
            m[b] = prob_metrics([r[b] for r in sub], y)
        for name, fp in cands.items():
            p = _loco(dev, fp) if part == "dev" else fp(dev, test)
            m[name] = prob_metrics(p, y)
        best = min(bases, key=lambda b: m[b]["brier"])
        res[part] = {"metrics": m, "best_baseline": best,
                     "skill_vs_best": {k: (1 - v["brier"] / m[best]["brier"]) if m[best]["brier"] else None for k, v in m.items()}}
    # operationalisation check for stockout S1 (see module docstring): expanding-window refit at each cutoff
    if current == "p_mc":
        exp = np.zeros(len(rows))
        n_fallback = 0
        for c in sorted({r["cutoff"] for r in rows}):
            cdate = date.fromisoformat(c)
            tr = [r for r in rows if date.fromisoformat(r["cutoff"]) + timedelta(days=STOCKOUT_HORIZON) <= cdate]
            coef = fit_platt([r["p_mc"] for r in tr], [r["y"] for r in tr])
            idx = [i for i, r in enumerate(rows) if r["cutoff"] == c]
            n_fallback += len(idx) * (coef is None)
            exp[idx] = platt_apply([rows[i]["p_mc"] for i in idx], coef)
        res["S1_expanding_check"] = {"rows_using_raw_fallback": int(n_fallback)}
        for part, cs in (("dev", dev_c), ("test", test_c)):
            idx = [i for i, r in enumerate(rows) if r["cutoff"] in cs]
            m = prob_metrics(exp[idx], [rows[i]["y"] for i in idx])
            best = res[part]["best_baseline"]
            m["skill_vs_best"] = 1 - m["brier"] / res[part]["metrics"][best]["brier"]
            res["S1_expanding_check"][part] = m
    # AUC of the current model (discrimination), whole period
    y = np.array([r["y"] for r in rows])
    p = np.array([r[current] for r in rows])
    if 0 < y.sum() < len(y):
        pos, neg = p[y == 1], p[y == 0]
        res["auc_current"] = float(((pos[:, None] > neg[None, :]).mean() + 0.5 * (pos[:, None] == neg[None, :]).mean()))
    return res


def stockout_slices(rows):
    def s(f):
        sub = [r for r in rows if f(r)]
        if not sub:
            return None
        return {"n": len(sub), "events": int(sum(r["y"] for r in sub)), "mean_p_mc": round(float(np.mean([r["p_mc"] for r in sub])), 3),
                "observed": round(float(np.mean([r["y"] for r in sub])), 3),
                "mean_climatology": round(float(np.mean([r["climatology"] for r in sub])), 3)}
    out = {"cover_lt_7d": s(lambda r: r["cover"] < 7), "cover_7_14d": s(lambda r: 7 <= r["cover"] < 14),
           "cover_14_28d": s(lambda r: 14 <= r["cover"] < 28), "cover_ge_28d": s(lambda r: r["cover"] >= 28),
           "p_mc_ge_0.7": s(lambda r: r["p_mc"] >= 0.7), "p_mc_lt_0.05": s(lambda r: r["p_mc"] < 0.05),
           "inbound_within_14d": s(lambda r: r["inbound14"] > 0), "no_open_po": s(lambda r: r["open_qty"] == 0),
           "no_reorder_history": s(lambda r: not r["has_policy"]),
           "recent_acceleration_avg7_gt_1.3x_avg28": s(lambda r: r["avg7"] > 1.3 * r["avg28"])}
    hi = [r for r in rows if r["p_mc"] >= 0.7]
    if hi:
        out["p_mc_ge_0.7_details"] = {"median_cover_days": round(float(np.median([r["cover"] for r in hi])), 1),
                                      "share_with_inbound_14d": round(float(np.mean([r["inbound14"] > 0 for r in hi])), 3),
                                      "share_without_open_po": round(float(np.mean([r["open_qty"] == 0 for r in hi])), 3)}
    return out


def analyse_revenue(rows, daily):
    res = {"weekly": {"n": len(rows)}}
    dev_c, test_c = split(r["cutoff"] for r in rows)
    for part, cs in (("dev", dev_c), ("test", test_c), ("all", dev_c | test_c)):
        sub = sorted([r for r in rows if r["cutoff"] in cs], key=lambda r: r["cutoff"])
        d = [abs(r["actual"] - r["current"]) - abs(r["actual"] - r["seasonal_naive"]) for r in sub]
        res["weekly"][part] = {"n": len(sub), "mae_ma28": mae(sub, "current"), "mae_seasonal_naive": mae(sub, "seasonal_naive"),
                               "mae_historical_average": mae(sub, "historical_average"),
                               "mean_diff_ma28_minus_sn": float(np.mean(d)) if d else None,
                               "ci95_block4": block_bootstrap_ci(d, 4),
                               "ma28_wins": int(sum(x < 0 for x in d))}
    # offline daily-origin study (same protocol as scripts/evaluate_revenue_models.py): origins from day 56
    Y = np.asarray(daily, float)
    rr = []
    for t in range(56, len(Y) - 7):
        a = Y[t:t + 7].sum()
        rr.append({"t": t, "actual": a, "current": Y[t - 28:t].mean() * 7, "R1": Y[t - 7:t].sum(), "historical_average": Y[:t].mean() * 7})
    h = len(rr) // 2
    res["daily"] = {"n_origins": len(rr), "note": "offline study, overlapping 7-day targets (effective n ~ n/7); not ledger rows"}
    for part, sub in (("dev", rr[:h]), ("test", rr[h:])):
        d = [abs(r["actual"] - r["current"]) - abs(r["actual"] - r["R1"]) for r in sub]
        res["daily"][part] = {"n": len(sub), "mae_ma28": mae(sub, "current"), "mae_R1_seasonal_naive": mae(sub, "R1"),
                              "mae_historical_average": mae(sub, "historical_average"),
                              "mean_diff_ma28_minus_R1": float(np.mean(d)), "ci95_block14": block_bootstrap_ci(d, 14)}
    return res


def decide(per_org, domain, cands, lower_better=True):
    """Apply the pre-registered rule; per_org[org] = analysis dict with dev/test metric getters."""
    verdicts = {}
    for c in cands:
        ok, why = True, []
        gain = []
        for org, (get, best_dev, best_test) in per_org.items():
            cd_, cur_d, bd = get("dev", c), get("dev", "current"), get("dev", best_dev)
            ct, bt = get("test", c), get("test", best_test)
            dev_ok = cd_ < cur_d and cd_ < bd
            test_ok = (1 - ct / bt) >= -NOT_WORSE if bt else False
            gain.append(1 - cd_ / cur_d)
            why.append(f"{org}: dev {cd_:.4g} vs current {cur_d:.4g} / best baseline {best_dev} {bd:.4g} -> {'pass' if dev_ok else 'FAIL'}; "
                       f"test {ct:.4g} vs best baseline {best_test} {bt:.4g} (skill {1 - ct / bt:+.1%}) -> {'pass' if test_ok else 'FAIL'}")
            ok &= dev_ok and test_ok
        verdicts[c] = {"passes": bool(ok), "mean_dev_gain_vs_current": float(np.mean(gain)), "detail": why}
    passing = [c for c, v in verdicts.items() if v["passes"]]
    adopt = max(passing, key=lambda c: verdicts[c]["mean_dev_gain_vs_current"]) if passing else None
    return {"domain": domain, "candidates": verdicts, "adopt": adopt}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--database-url", action="append", required=True)
    ap.add_argument("--out")
    ap.add_argument("--cache", help="optional JSON cache of the collected walk-forward rows (read if present, else written)")
    a = ap.parse_args()
    log = lambda m: print(m, file=sys.stderr)  # noqa: E731
    data = None
    if a.cache and Path(a.cache).exists():
        data = json.loads(Path(a.cache).read_text())
    if data is None:
        data = [collect(u, log) for u in a.database_url]
        if a.cache:
            Path(a.cache).write_text(json.dumps(data))
    report = {"synthetic": True, "split_rule": DEV_FRACTION_RULE, "not_worse_tolerance": NOT_WORSE, "orgs": {}}
    dem_get, so_get, sup_get = {}, {}, {}
    for d in data:
        org = d["org"]
        dm = analyse_demand(d["demand"])
        so = analyse_prob(d["stockout"], "p_mc", ("climatology", "historical_base_rate", "cover_rule"),
                          {"S1": lambda tr, te: _platt(tr, te, "p_mc"), "S2": _shrink, "S3": _logreg})
        so["slices"] = stockout_slices(d["stockout"])
        ikt = [r for r in d["stockout"] if (r["sku"] or "").startswith("SH-IKT-001")]
        so["SH-IKT-001"] = [{k: r[k] for k in ("cutoff", "p_mc", "y", "available", "avg28", "avg7", "cover", "inbound14", "historical_base_rate")}
                            for r in ikt if "2026-06-20" <= r["cutoff"] <= "2026-08-10"]
        sp = analyse_prob(d["supplier"], "p_model", ("historical_base_rate", "promised_date"),
                          {"P1": lambda tr, te: np.array([r["P1"] for r in te]), "P2": _logreg})
        rv = analyse_revenue(d["revenue"], d["daily_revenue"])
        report["orgs"][org] = {"cutoffs": [d["cutoffs"][0], d["cutoffs"][-1], len(d["cutoffs"])],
                               "demand": dm, "stockout": so, "supplier_delay": sp, "revenue": rv}
        dem_get[org] = (lambda part, k, dm=dm: dm[part]["mae"][k], dm["dev"]["best_baseline"], dm["test"]["best_baseline"])
        so_get[org] = (lambda part, k, so=so: so[part]["metrics"][k]["brier"], so["dev"]["best_baseline"], so["test"]["best_baseline"])
        sup_get[org] = (lambda part, k, sp=sp: sp[part]["metrics"][k]["brier"], sp["dev"]["best_baseline"], sp["test"]["best_baseline"])
    rev_dec = {}
    for org, o in report["orgs"].items():
        dd = o["revenue"]["daily"]
        rev_dec[org] = {"dev_R1_better": dd["dev"]["mae_R1_seasonal_naive"] < dd["dev"]["mae_ma28"],
                        "test_R1_better": dd["test"]["mae_R1_seasonal_naive"] < dd["test"]["mae_ma28"]}
    report["decisions"] = {
        "demand": decide(dem_get, "demand", ("D1", "D2", "D3")),
        "stockout": decide(so_get, "stockout", ("S1", "S2", "S3")),
        "supplier_delay": decide(sup_get, "supplier_delay", ("P1", "P2")),
        "revenue": {"rule": "adopt R1 only if it beats MA28 on daily-origin dev AND test on both orgs", "per_org": rev_dec,
                    "adopt": "R1" if all(v["dev_R1_better"] and v["test_R1_better"] for v in rev_dec.values()) else None},
    }
    txt = json.dumps(report, indent=1, default=lambda x: float(x) if isinstance(x, np.floating) else str(x))
    if a.out:
        Path(a.out).write_text(txt)
    print(txt)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

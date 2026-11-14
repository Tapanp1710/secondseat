"""Chronological evaluation of company-revenue forecasters and interval calibrations. Read-only.

Usage:
  python scripts/evaluate_revenue_models.py --database-url postgresql+psycopg://ss_api:...@host/db [--step 1]

Protocol
- Forecast origins every ``--step`` days from sim_start+56 to sim_as_of-7; horizon = next 7 days.
- At each origin only revenue recorded on/before the origin is used (same daily series as the ledger's
  point-in-time snapshot: sum of order line totals by IST day, all orders placed).
- Origins are split chronologically: development = first half, test = second half. Every choice (method,
  window, calibration variant) is made on development; test is reported once.
- With step=1 the 7-day targets of neighbouring origins overlap, so test errors are correlated; the
  effective sample is closer to n/7. Both n and that caveat are reported.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "api"))

import sqlalchemy as sa  # noqa: E402

from secondseat.forecasting.models import damped_ets_forecast  # noqa: E402

DAILY = sa.text("""
    select (o.placed_at at time zone 'Asia/Kolkata')::date d, sum(oi.line_total)::float8
    from ss.orders o join ss.order_items oi on oi.order_id = o.id group by 1 order by 1""")
H = 7
LEVEL = 0.80


def _sa(u):
    return u.replace("postgresql://", "postgresql+psycopg://", 1) if u.startswith("postgresql://") else u


# ───────── point forecasters: f(history array, dows array) -> 7-day total ─────────
def ma(w):
    return lambda y, d: float(y[-w:].mean() * H)


def naive_week(y, d):
    return float(y[-7:].sum())


def hist_avg(y, d):
    return float(y.mean() * H)




def ets(alpha):
    def f(y, d):
        Y = y[None, :]
        return float(damped_ets_forecast(Y, np.ones_like(Y, bool), d, H, alpha=alpha).total[0])
    return f


BASE = {"naive_last_week": naive_week, "ma7": ma(7), "ma14": ma(14), "ma28": ma(28), "ma56": ma(56),
        "historical_average": hist_avg, "damped_ets_a0.1": ets(0.1), "damped_ets_a0.3": ets(0.3)}
ENSEMBLE = ("ma14", "ma28", "damped_ets_a0.1")   # fixed a priori: short, medium and trend-aware


def ensemble(y, d):
    return float(np.mean([BASE[m](y, d) for m in ENSEMBLE]))


def recent_best(lookback=28):
    """At each origin use the base method with the lowest MAE over the last `lookback` origins whose
    7-day targets are fully observed before the origin (pre-origin data only)."""
    def f(y, d):
        T = len(y)
        errs = {m: [] for m in BASE}
        for t in range(max(28, T - H - lookback + 1), T - H + 1):
            a = y[t:t + H].sum()
            for m, fn in BASE.items():
                errs[m].append(abs(a - fn(y[:t], d[:t])))
        if not errs["ma28"]:
            return BASE["ma28"](y, d)
        m = min(errs, key=lambda k: np.mean(errs[k]))
        return BASE[m](y, d)
    return f


METHODS = dict(BASE)
METHODS["ensemble_ma14_ma28_ets"] = ensemble
METHODS["recent_best_28"] = recent_best(28)


def interval(y, d, f, method, window, kind):
    """Calibrate an interval for ``method`` from pre-origin backtest errors only.
    kind='sym': symmetric |log ratio| conformal; 'asym': separate lower/upper quantiles of the signed log ratio."""
    errs = []
    T = len(y)
    for t in range(max(28, T - H - window + 1), T - H + 1):
        p = METHODS[method](y[:t], d[:t])
        a = y[t:t + H].sum()
        if p > 0 and a > 0:
            errs.append(np.log(a / p))
    e = np.array(errs)
    n = e.size
    if n < 10:
        return f * 0.75, f * 1.25, n
    if kind == "sym":
        s = np.sort(np.abs(e))
        q = s[min(n - 1, int(np.ceil((n + 1) * LEVEL)) - 1)]
        return f * np.exp(-q), f * np.exp(q), n
    lo = np.quantile(e, (1 - LEVEL) / 2 * n / (n + 1))
    hi = np.quantile(e, min(1.0, (1 - (1 - LEVEL) / 2) * (n + 1) / n))
    return f * np.exp(lo), f * np.exp(hi), n


def aci_interval(y, d, method, window=120, gamma=0.05):
    """Adaptive conformal inference (Gibbs & Candes 2021): walk the last `window` pre-origin origins whose
    targets are observed, and raise/lower the miscoverage level after each miss/hit, so the interval widens
    after a run of misses (distribution shift) and narrows when it over-covers. Pre-origin data only."""
    T = len(y)
    alpha = 1 - LEVEL
    scores = []
    for t in range(max(28, T - H - window + 1), T - H + 1):
        p = METHODS[method](y[:t], d[:t]); a = y[t:t + H].sum()
        if p <= 0 or a <= 0:
            continue
        s = abs(np.log(a / p))
        if len(scores) >= 10:
            q = np.quantile(scores, min(1.0, max(0.0, 1 - alpha)))
            err = 1.0 if s > q else 0.0
            alpha = alpha + gamma * ((1 - LEVEL) - err)
        scores.append(s)
    f = METHODS[method](y, d)
    if len(scores) < 10:
        return f * 0.75, f * 1.25
    q = float(np.quantile(scores, min(1.0, max(0.0, 1 - alpha)))) if alpha > 0 else float(max(scores) * 1.25)
    return f * np.exp(-q), f * np.exp(q)


def summarise(rows, key):
    a = np.array([r["actual"] for r in rows])
    f = np.array([r[key] for r in rows])
    e = a - f
    return {"mae": float(np.abs(e).mean()), "rmse": float(np.sqrt((e ** 2).mean())), "wape": float(np.abs(e).sum() / a.sum()),
            "bias_pct": float(e.sum() / a.sum() * 100)}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--database-url", default=os.environ.get("DATABASE_URL"))
    ap.add_argument("--step", type=int, default=1)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--calibrate", default="ma28", help="method whose interval variants are compared (production: ma28)")
    a = ap.parse_args()
    eng = sa.create_engine(_sa(a.database_url))
    with eng.connect() as c:
        st = dict(c.execute(sa.text("select key, value from ss.org_settings")).all())
        series = dict(c.execute(DAILY).all())
    start, end = date.fromisoformat(st["sim_start"]), date.fromisoformat(st["sim_as_of"])
    days = [start + timedelta(i) for i in range((end - start).days + 1)]
    Y = np.array([series.get(d, 0.0) for d in days])
    D = np.array([d.weekday() for d in days])
    origins = list(range(56, len(days) - H, a.step))   # index of first target day
    rows = []
    for t in origins:
        y, d = Y[:t], D[:t]
        r = {"origin": days[t - 1].isoformat(), "actual": float(Y[t:t + H].sum())}
        for m, fn in METHODS.items():
            r[m] = fn(y, d)
        rows.append(r)
    half = len(rows) // 2
    dev, test = rows[:half], rows[half:]
    out = {"n_origins": len(rows), "dev": [dev[0]["origin"], dev[-1]["origin"], len(dev)],
           "test": [test[0]["origin"], test[-1]["origin"], len(test)], "point": {}}
    for m in METHODS:
        out["point"][m] = {"dev": summarise(dev, m), "test": summarise(test, m)}
    best = min(METHODS, key=lambda m: out["point"][m]["dev"]["mae"])
    out["chosen_on_dev"] = best
    cal_m = a.calibrate or best   # intervals are evaluated for the production method unless told otherwise
    # calibration variants for the chosen method, chosen on dev coverage closest to 80% (ties: narrower)
    cal = {}
    for kind in ("sym", "asym"):
        for window in (56, 120, 365):
            cov = {"dev": [], "test": []}
            width = {"dev": [], "test": []}
            for part, rs in (("dev", dev), ("test", test)):
                for r in rs:
                    t = days.index(date.fromisoformat(r["origin"])) + 1
                    lo, hi, n = interval(Y[:t], D[:t], r[cal_m], cal_m, window, kind)
                    cov[part].append(lo <= r["actual"] <= hi)
                    width[part].append((hi - lo) / max(r[cal_m], 1))
            cal[f"{kind}_w{window}"] = {p: {"coverage": float(np.mean(cov[p])), "rel_width": float(np.mean(width[p]))} for p in cov}
    for m in (best, "ma28", "ensemble_ma14_ma28_ets"):
        cov, width = {"dev": [], "test": []}, {"dev": [], "test": []}
        for part, rs in (("dev", dev), ("test", test)):
            for r in rs:
                t = days.index(date.fromisoformat(r["origin"])) + 1
                lo, hi = aci_interval(Y[:t], D[:t], m)
                cov[part].append(lo <= r["actual"] <= hi)
                width[part].append((hi - lo) / max(r[m], 1))
        cal[f"aci_w120 [{m}]"] = {p: {"coverage": float(np.mean(cov[p])), "rel_width": float(np.mean(width[p]))} for p in cov}
    chosen_cal = min(cal, key=lambda k: (abs(cal[k]["dev"]["coverage"] - LEVEL), cal[k]["dev"]["rel_width"]))
    out["calibration"] = cal
    out["calibration_chosen_on_dev"] = chosen_cal
    if a.json:
        print(json.dumps(out, indent=1))
        return 0
    print(f"origins {len(rows)} (step {a.step}d, horizon {H}d); dev {out['dev']}; test {out['test']}")
    print("| method | dev MAE | test MAE | test RMSE | test WAPE | test bias |\n|---|---:|---:|---:|---:|---:|")
    for m in sorted(METHODS, key=lambda m: out["point"][m]["dev"]["mae"]):
        p = out["point"][m]
        print(f"| {m}{' (chosen on dev)' if m == best else ''} | {p['dev']['mae']:,.0f} | {p['test']['mae']:,.0f} | "
              f"{p['test']['rmse']:,.0f} | {p['test']['wape']:.1%} | {p['test']['bias_pct']:+.1f}% |")
    print(f"\ncalibration of {cal_m} (target {LEVEL:.0%}):\n| variant | dev cov | dev width | test cov | test width |\n|---|---:|---:|---:|---:|")
    for k, v in cal.items():
        print(f"| {k}{' (chosen on dev)' if k == chosen_cal else ''} | {v['dev']['coverage']:.0%} | ±{v['dev']['rel_width'] / 2:.0%} | "
              f"{v['test']['coverage']:.0%} | ±{v['test']['rel_width'] / 2:.0%} |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

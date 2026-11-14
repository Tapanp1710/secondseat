"""Pure forecasting functions (numpy only, no I/O).

Conventions
-----------
* Demand history is a matrix ``Y`` of shape (P, T): daily units for P products over T
  consecutive days, the last column being the cutoff day. ``active`` (P, T) marks days on
  which the product existed (on/after launch); inactive days are ignored by every model.
* ``dows`` (T,) holds the weekday (Mon=0) of each column.
* Nothing in this module can see data after the cutoff: it only receives arrays that
  ``forecasting.features`` built from rows recorded on or before the cutoff.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

INTERVAL_LEVEL = 0.80
_Z80 = 1.2815515655446004  # standard normal 90th percentile (fallback only)


# ───────────────────────────── demand ─────────────────────────────

def dow_factors(Y: np.ndarray, active: np.ndarray, dows: np.ndarray, *, window: int = 56,
                shrink_units: float = 20.0) -> np.ndarray:
    """Multiplicative day-of-week factors (P, 7), mean 1 per product.

    Product-level factors from the trailing ``window`` days are shrunk towards the pooled
    profile of all products with weight units/(units + shrink_units), so slow movers
    borrow the portfolio's weekly shape instead of fitting noise.
    """
    Y = np.asarray(Y, float)
    P = Y.shape[0]
    w = min(window, Y.shape[1])
    Yw, Aw, Dw = Y[:, -w:] * active[:, -w:], active[:, -w:], dows[-w:]
    c = np.zeros((P, 7))
    n = np.zeros((P, 7))
    for d in range(7):
        sel = Dw == d
        c[:, d] = Yw[:, sel].sum(1)
        n[:, d] = Aw[:, sel].sum(1)
    g_rate = c.sum(0) / np.maximum(n.sum(0), 1)
    g = g_rate / g_rate.mean() if g_rate.mean() > 0 else np.ones(7)
    rate = c / np.maximum(n, 1)
    m = c.sum(1) / np.maximum(n.sum(1), 1)
    raw = np.where(m[:, None] > 0, rate / np.where(m[:, None] > 0, m[:, None], 1), g[None, :])
    # weekdays never observed for a product fall back to the pooled shape
    raw = np.where(n > 0, raw, g[None, :])
    wt = (c.sum(1) / (c.sum(1) + shrink_units))[:, None]
    f = wt * raw + (1 - wt) * g[None, :]
    f = np.clip(f, 0.15, None)
    return f / f.mean(1, keepdims=True)


@dataclass
class DemandForecast:
    daily: np.ndarray            # (P, H) expected units per day
    total: np.ndarray            # (P,) expected units over the horizon
    level: np.ndarray            # (P,) final deseasonalised level
    trend: np.ndarray            # (P,) final trend
    params: dict = field(default_factory=dict)


def damped_ets_forecast(Y: np.ndarray, active: np.ndarray, dows: np.ndarray, horizon: int = 7, *,
                        alpha: float = 0.2, beta: float = 0.05, phi: float = 0.9,
                        factors: np.ndarray | None = None) -> DemandForecast:
    """Day-of-week-adjusted additive damped-trend exponential smoothing (Holt-Gardner).

    The series is deseasonalised by the weekday factors, smoothed with level/trend
    recursions (only on active days), then reseasonalised for each future weekday.
    """
    Y = np.asarray(Y, float)
    active = np.asarray(active, bool)
    P, T = Y.shape
    f = dow_factors(Y, active, dows) if factors is None else factors
    X = Y / f[:, dows]
    # initial level: mean of each product's first 14 active days (0 if never active)
    level = np.zeros(P)
    first = np.argmax(active, axis=1)
    has = active.any(1)
    for p in np.nonzero(has)[0]:
        a = np.nonzero(active[p])[0][:14]
        level[p] = X[p, a].mean()
    trend = np.zeros(P)
    started = np.zeros(P, bool)
    for t in range(T):
        on = active[:, t]
        if not on.any():
            continue
        # skip the update on a product's very first day; its level was initialised from it
        upd = on & (started | (first != t))
        x = X[:, t]
        new_l = alpha * x + (1 - alpha) * (level + phi * trend)
        new_b = beta * (new_l - level) + (1 - beta) * phi * trend
        level = np.where(upd, new_l, level)
        trend = np.where(upd, new_b, trend)
        started |= on
    last_dow = int(dows[-1])
    fut_dows = (last_dow + 1 + np.arange(horizon)) % 7
    damp = np.cumsum(phi ** np.arange(1, horizon + 1))
    base = np.maximum(level[:, None] + damp[None, :] * trend[:, None], 0.0)
    daily = base * f[:, fut_dows]
    daily = np.where(has[:, None], daily, 0.0)
    return DemandForecast(daily=daily, total=daily.sum(1), level=level, trend=trend,
                          params={"alpha": alpha, "beta": beta, "phi": phi})


def seasonal_naive(Y: np.ndarray, active: np.ndarray, horizon: int = 7) -> np.ndarray:
    """Same weekday last week, summed over the horizon (horizon<=7 → last ``horizon`` same-weekday days)."""
    Y = np.asarray(Y, float) * active
    T = Y.shape[1]
    idx = [T - 7 + (h % 7) for h in range(horizon)]
    idx = [i for i in idx if i >= 0]
    return Y[:, idx].sum(1) if idx else np.zeros(Y.shape[0])


def moving_average(Y: np.ndarray, active: np.ndarray, horizon: int = 7, window: int = 28) -> np.ndarray:
    """Mean daily units over the trailing ``window`` active days × horizon."""
    Yw, Aw = (np.asarray(Y, float) * active)[:, -window:], active[:, -window:]
    return Yw.sum(1) / np.maximum(Aw.sum(1), 1) * horizon


def moving_average_28d(Y, active, horizon: int = 7) -> np.ndarray:
    return moving_average(Y, active, horizon, 28)


def historical_average(Y: np.ndarray, active: np.ndarray, horizon: int = 7) -> np.ndarray:
    """Mean daily units over all active history up to the cutoff × horizon."""
    Ya = np.asarray(Y, float) * active
    return Ya.sum(1) / np.maximum(active.sum(1), 1) * horizon


DEMAND_BASELINES = {
    "seasonal_naive": seasonal_naive,
    "moving_average_28d": moving_average_28d,
    "historical_average": historical_average,
}


@dataclass
class DemandModelResult:
    total: np.ndarray        # (P,) point forecast for the horizon
    low: np.ndarray          # (P,) 80% interval lower bound
    high: np.ndarray         # (P,) 80% interval upper bound
    daily: np.ndarray        # (P, H) daily expected path
    alpha: float
    q_low: float
    q_high: float
    n_residuals: int
    nb_size: float           # pooled negative-binomial size for daily counts (used by stockout)


def _std_resid(actual, fcst):
    return (actual - fcst) / np.sqrt(fcst + 1.0)


def backtest_residuals(Y, active, dows, horizon: int, alpha: float, origins: int = 6,
                       step: int = 7, min_history: int = 21, pool: np.ndarray | None = None) -> tuple[np.ndarray, float]:
    """Rolling-origin backtest strictly inside the supplied history.

    Returns standardised horizon-sum residuals (A-F)/sqrt(F+1) pooled over products that
    were active through each window, and the pooled mean absolute error.
    """
    T = Y.shape[1]
    res, abs_err = [], []
    for k in range(1, origins + 1):
        t = T - horizon - (k - 1) * step  # forecast origin = column index t-1, target t..t+h-1
        if t < min_history:
            break
        fc = damped_ets_forecast(Y[:, :t], active[:, :t], dows[:t], horizon, alpha=alpha).total
        ok = active[:, t:t + horizon].all(1) & (active[:, :t].sum(1) >= 14)
        if pool is not None:
            ok &= pool
        act = Y[:, t:t + horizon].sum(1)
        res.append(_std_resid(act[ok], fc[ok]))
        abs_err.append(np.abs(act[ok] - fc[ok]))
    if not res:
        return np.zeros(0), np.inf
    r = np.concatenate(res)
    e = np.concatenate(abs_err)
    return r, (float(e.mean()) if e.size else np.inf)


def estimate_nb_size(Y, active, window: int = 28) -> float:
    """Pooled method-of-moments negative-binomial size k (var = m + m²/k) for daily counts."""
    Yw, Aw = Y[:, -window:], active[:, -window:]
    ks = []
    for p in range(Y.shape[0]):
        y = Yw[p, Aw[p]]
        if y.size < 14:
            continue
        m, v = y.mean(), y.var(ddof=1)
        if m > 0.2 and v > m:
            ks.append(m * m / (v - m))
    if not ks:
        return 10.0
    return float(np.clip(np.median(ks), 0.3, 50.0))


def forecast_demand(Y: np.ndarray, active: np.ndarray, dows: np.ndarray, horizon: int = 7, *,
                    alpha_grid=(0.05, 0.1, 0.2, 0.3), level: float = INTERVAL_LEVEL,
                    pool: np.ndarray | None = None) -> DemandModelResult:
    """SecondSeat demand model.

    1. choose the smoothing constant from ``alpha_grid`` by a rolling-origin backtest
       *inside* the history (pre-cutoff only);
    2. point forecast = DOW-adjusted damped-trend ETS;
    3. 80% interval from pooled empirical quantiles of standardised backtest residuals
       (A-F)/sqrt(F+1): [F + q10·sqrt(F+1), F + q90·sqrt(F+1)], clipped at 0.

    ``pool`` (P,) bool restricts the backtest (alpha choice and residual quantiles) to the
    products that will actually be forecast, so the interval width matches their volume
    (v1 pooled every product and under-covered high-volume SKUs). Falls back to all
    products if the pool yields fewer than 30 residuals.
    """
    Y = np.asarray(Y, float)
    active = np.asarray(active, bool)
    best = None
    for a in alpha_grid:
        r, mae = backtest_residuals(Y, active, dows, horizon, a, pool=pool)
        if pool is not None and r.size < 30:
            r, mae = backtest_residuals(Y, active, dows, horizon, a)
        if best is None or mae < best[1]:
            best = (a, mae, r)
    alpha, _, r = best
    fc = damped_ets_forecast(Y, active, dows, horizon, alpha=alpha)
    tail = (1 - level) / 2
    if r.size >= 30:
        ql, qh = float(np.quantile(r, tail)), float(np.quantile(r, 1 - tail))
    else:  # too little history to be empirical: Poisson-like fallback
        ql, qh = -_Z80 * 1.2, _Z80 * 1.2
    s = np.sqrt(fc.total + 1.0)
    low = np.maximum(fc.total + ql * s, 0.0)
    high = np.maximum(fc.total + qh * s, low)
    return DemandModelResult(total=fc.total, low=low, high=high, daily=fc.daily, alpha=alpha,
                             q_low=ql, q_high=qh, n_residuals=int(r.size),
                             nb_size=estimate_nb_size(Y, active))


def forecast_demand_hist_avg(Y: np.ndarray, active: np.ndarray, horizon: int = 7, *, level: float = INTERVAL_LEVEL,
                             origins: int = 6, step: int = 7, min_history: int = 21,
                             pool: np.ndarray | None = None) -> dict:
    """Demand v1.2 (production): mean daily units over all active history x horizon.

    Chosen because it beat the damped-ETS model and other simple methods on the development half of a
    walk-forward study, and nothing beat it materially on the held-out half. 80% interval from pooled
    standardised residuals (A-F)/sqrt(F+1) of this same method at ``origins`` weekly pre-cutoff origins
    (products active through the window with >= 14 active days, restricted to ``pool``)."""
    Y = np.asarray(Y, float)
    active = np.asarray(active, bool)
    T = Y.shape[1]
    res = []
    for k in range(1, origins + 1):
        t = T - horizon - (k - 1) * step
        if t < min_history:
            break
        f = historical_average(Y[:, :t], active[:, :t], horizon)
        ok = active[:, t:t + horizon].all(1) & (active[:, :t].sum(1) >= 14)
        if pool is not None:
            ok &= pool
        res.append((Y[:, t:t + horizon].sum(1)[ok] - f[ok]) / np.sqrt(f[ok] + 1.0))
    r = np.concatenate(res) if res else np.zeros(0)
    tail = (1 - level) / 2
    if r.size >= 30:
        ql, qh = float(np.quantile(r, tail)), float(np.quantile(r, 1 - tail))
    else:
        ql, qh = -_Z80 * 1.2, _Z80 * 1.2
    F = historical_average(Y, active, horizon)
    s = np.sqrt(F + 1.0)
    low = np.maximum(F + ql * s, 0.0)
    high = np.maximum(F + qh * s, low)
    return {"total": F, "low": low, "high": high, "q_low": ql, "q_high": qh, "n_residuals": int(r.size)}


# ───────────────────────────── revenue ─────────────────────────────

def forecast_revenue(R: np.ndarray, dows: np.ndarray, horizon: int = 7, *, alpha_grid=(0.05, 0.1, 0.2, 0.3),
                     level: float = INTERVAL_LEVEL, origins: int = 12, min_history: int = 28) -> dict:
    """Company-wide revenue over the next ``horizon`` days.

    Point forecast: DOW-adjusted damped-trend ETS on the daily revenue series, smoothing
    constant chosen by a rolling-origin backtest strictly inside the history. The 80% interval
    multiplies the point forecast by empirical quantiles of actual/forecast ratios from that
    backtest (at least 6 origins), else ±20%.
    """
    Y = np.asarray(R, float)[None, :]
    act = np.ones_like(Y, bool)
    T = Y.shape[1]
    best = None
    for a in alpha_grid:
        ratios, errs = [], []
        for k in range(1, origins + 1):
            t = T - horizon - (k - 1) * 7
            if t < min_history:
                break
            fc = float(damped_ets_forecast(Y[:, :t], act[:, :t], dows[:t], horizon, alpha=a).total[0])
            A = float(Y[0, t:t + horizon].sum())
            if fc > 0:
                ratios.append(A / fc)
                errs.append(abs(A - fc))
        mae = float(np.mean(errs)) if errs else np.inf
        if best is None or mae < best[1]:
            best = (a, mae, ratios)
    alpha, _, ratios = best
    F = float(damped_ets_forecast(Y, act, dows, horizon, alpha=alpha).total[0]) if T else 0.0
    tail = (1 - level) / 2
    if len(ratios) >= 6:
        lo_r, hi_r = float(np.quantile(ratios, tail)), float(np.quantile(ratios, 1 - tail))
    else:
        lo_r, hi_r = 0.8, 1.2
    lo_r, hi_r = min(lo_r, 1.0), max(hi_r, 1.0)
    return {"total": max(F, 0.0), "low": max(F * lo_r, 0.0), "high": max(F * hi_r, 0.0), "alpha": alpha,
            "n_backtest": len(ratios), "ratio_q": (lo_r, hi_r)}


REVENUE_CANDIDATES = ("damped_ets_a0.1", "damped_ets_a0.3", "moving_average_28d", "moving_average_7d", "seasonal_naive")


def _revenue_candidate(name: str, Y: np.ndarray, act: np.ndarray, dows: np.ndarray, horizon: int) -> float:
    if name.startswith("damped_ets_a"):
        return float(damped_ets_forecast(Y, act, dows, horizon, alpha=float(name[len("damped_ets_a"):])).total[0])
    if name == "moving_average_28d":
        return float(moving_average(Y, act, horizon, 28)[0])
    if name == "moving_average_7d":
        return float(moving_average(Y, act, horizon, 7)[0])
    if name == "seasonal_naive":
        return float(seasonal_naive(Y, act, horizon)[0])
    raise ValueError(name)


def forecast_revenue_selected(R: np.ndarray, dows: np.ndarray, horizon: int = 7, *, origins: int = 56,
                              min_history: int = 28, level: float = INTERVAL_LEVEL) -> dict:
    """Revenue v1.1: choose the method, then size the interval, using only pre-cutoff history.

    1. Rolling-origin backtest over the last ``origins`` daily origins inside the history: every
       candidate (two damped-ETS settings and three simple baselines) forecasts the next ``horizon``
       days from data before that origin.
    2. The candidate with the lowest backtest MAE is used — a simple baseline wins whenever it is better.
    3. Split-conformal interval: the ``level`` quantile (finite-sample corrected) of |log(actual/forecast)|
       of the chosen method across those origins, applied symmetrically in log space.
    The evaluation of the issued forecast (after the cutoff) is never used for any of these choices.
    """
    Y = np.asarray(R, float)[None, :]
    act = np.ones_like(Y, bool)
    T = Y.shape[1]
    errs = {n: [] for n in REVENUE_CANDIDATES}
    logr = {n: [] for n in REVENUE_CANDIDATES}
    for t in range(max(min_history, T - horizon - origins + 1), T - horizon + 1):
        A = float(Y[0, t:t + horizon].sum())
        for n in REVENUE_CANDIDATES:
            f = _revenue_candidate(n, Y[:, :t], act[:, :t], dows[:t], horizon)
            errs[n].append(abs(A - f))
            if f > 0 and A > 0:
                logr[n].append(abs(np.log(A / f)))
    scores = {n: float(np.mean(e)) for n, e in errs.items() if e}
    if not scores:
        F = float(moving_average(Y, act, horizon, 28)[0]) if T else 0.0
        return {"total": F, "low": F * 0.75, "high": F * 1.25, "method": "moving_average_28d", "backtest_mae": {},
                "n_backtest": 0, "log_halfwidth": float(np.log(1.25)), "interval": "fallback ±25% (too little history)"}
    chosen = min(scores, key=scores.get)
    F = max(_revenue_candidate(chosen, Y, act, dows, horizon), 0.0)
    s = np.sort(np.array(logr[chosen]))
    n = s.size
    if n >= 10:
        k = min(n - 1, int(np.ceil((n + 1) * level)) - 1)
        q = float(s[k])
        how = f"split-conformal on {n} backtest origins"
    else:
        q, how = float(np.log(1.25)), "fallback ±25% (too few backtest origins)"
    return {"total": F, "low": F * float(np.exp(-q)), "high": F * float(np.exp(q)), "method": chosen,
            "backtest_mae": {k: round(v, 2) for k, v in scores.items()}, "n_backtest": n, "log_halfwidth": q, "interval": how}


def forecast_revenue_baseline(R: np.ndarray, dows: np.ndarray, horizon: int = 7, *, origins: int = 120,
                              min_history: int = 28, level: float = INTERVAL_LEVEL, gamma: float = 0.05) -> dict:
    """Revenue v1.3 (production): the 28-day moving average (no alternative beat it reliably on chronological
    validation; scripts/evaluate_revenue_models.py) with an adaptive conformal 80% interval. v1.2 used a static
    split-conformal interval, which covered 53% / 66% (dev / test) on daily origins; ACI covered 64% / 71%.
    Both are below the nominal 80%, and the forecast evidence says so."""
    Y = np.asarray(R, float)[None, :]
    act = np.ones_like(Y, bool)
    T = Y.shape[1]
    F = max(float(moving_average(Y, act, horizon, 28)[0]), 0.0) if T else 0.0
    q, n, alpha = aci_log_halfwidth(
        [(float(Y[0, t:t + horizon].sum()), float(moving_average(Y[:, :t], act[:, :t], horizon, 28)[0]))
         for t in range(max(min_history, T - horizon - origins + 1), T - horizon + 1)], level=level, gamma=gamma)
    how = (f"adaptive conformal on {n} pre-cutoff origins (effective level {1 - alpha:.0%})" if n >= 10
           else "fallback ±25% (too few backtest origins)")
    return {"total": F, "low": F * float(np.exp(-q)), "high": F * float(np.exp(q)), "method": "moving_average_28d",
            "backtest_mae": {}, "n_backtest": n, "log_halfwidth": q, "interval": how}


def aci_log_halfwidth(pairs: list[tuple[float, float]], *, level: float = INTERVAL_LEVEL, gamma: float = 0.05) -> tuple[float, int, float]:
    """Adaptive conformal inference (Gibbs & Candes, 2021) on |log(actual/forecast)| scores.

    ``pairs`` are (actual, forecast) for consecutive pre-cutoff origins, oldest first. Walking forward, the
    miscoverage level alpha is raised after a hit and lowered after a miss (alpha += gamma*(target - miss)),
    so the interval widens after a run of misses (a shift in the series) and narrows when it over-covers.
    Returns (log half-width, number of scores, final alpha). Uses only data before the cutoff."""
    target = 1 - level
    alpha = target
    scores: list[float] = []
    for a, f in pairs:
        if f <= 0 or a <= 0:
            continue
        s = abs(float(np.log(a / f)))
        if len(scores) >= 10:
            qq = float(np.quantile(scores, min(1.0, max(0.0, 1 - alpha))))
            alpha += gamma * (target - (1.0 if s > qq else 0.0))
        scores.append(s)
    if len(scores) < 10:
        return float(np.log(1.25)), len(scores), alpha
    if alpha <= 0:
        return float(max(scores)) * 1.25, len(scores), alpha
    return float(np.quantile(scores, min(1.0, 1 - alpha))), len(scores), alpha


def revenue_baselines(R: np.ndarray, horizon: int = 7) -> dict:
    Y = np.asarray(R, float)[None, :]
    act = np.ones_like(Y, bool)
    return {name: float(fn(Y, act, horizon)[0]) for name, fn in DEMAND_BASELINES.items()}


# ───────────────────────────── stockout ─────────────────────────────

@dataclass
class InboundPO:
    qty: float
    days_until_promised: int       # promised_on - cutoff_date (<=0 means already overdue)
    p_late: float                  # probability the PO misses its promised date
    mean_delay_late: float         # expected delay days given it is late (>=1)


@dataclass
class ReorderPolicy:
    """Replenishment behaviour learned from a SKU's own PO history before the cutoff."""
    trigger_position: float        # available + inbound at which past POs were raised (median of recent POs)
    qty: float                     # typical order quantity
    lead_days: int                 # typical promised lead time
    p_late: float = 0.0
    mean_delay_late: float = 1.0


def stockout_probability(available: np.ndarray, daily_mean: np.ndarray, inbound: list[list[InboundPO]], *,
                         nb_size: float = 5.0, sims: int = 4000, seed: int = 7,
                         reorder: list[ReorderPolicy | None] | None = None) -> np.ndarray:
    """P(available stock reaches <= 0 on some day in the horizon), Monte Carlo.

    Daily demand ~ NegBin(mean = daily_mean[p, d], size = nb_size). Each open PO arrives
    on its promised day, or — with probability p_late — 1 + Geometric extra days later
    (mean ``mean_delay_late``); POs already overdue at the cutoff arrive after a fresh
    geometric wait. Stock at end of day d = available + arrivals(<=d) - demand(<=d).

    If a :class:`ReorderPolicy` is given, a new PO is raised at the end of the first day
    the inventory position (available + all open PO qty - demand so far) drops below its
    trigger, and arrives ``lead_days`` later (plus a supplier delay with prob ``p_late``).
    At most one simulated reorder per path (a second could not land inside 14 days).
    """
    available = np.asarray(available, float)
    daily_mean = np.asarray(daily_mean, float)
    P, H = daily_mean.shape
    rng = np.random.default_rng(seed)
    out = np.zeros(P)
    k = max(nb_size, 1e-3)
    for p in range(P):
        mu = np.maximum(daily_mean[p], 1e-9)
        dem = rng.negative_binomial(k, k / (k + mu), size=(sims, H))
        arr = np.zeros((sims, H))
        for po in inbound[p] if inbound else []:
            g = rng.geometric(1.0 / max(po.mean_delay_late, 1.0), size=sims)
            if po.days_until_promised <= 0:
                day = g  # overdue: arrives after a fresh wait (memoryless)
            else:
                late = rng.random(sims) < po.p_late
                day = po.days_until_promised + np.where(late, g, 0)
            hit = (day >= 1) & (day <= H)
            np.add.at(arr, (np.nonzero(hit)[0], day[hit] - 1), po.qty)
        cdem = np.cumsum(dem, 1)
        pol = reorder[p] if reorder else None
        if pol is not None:
            open_qty = sum(po.qty for po in (inbound[p] if inbound else []))
            position = available[p] + open_qty - cdem              # (sims, H) end-of-day position
            below = position < pol.trigger_position
            trig = np.where(below.any(1), below.argmax(1) + 1, H + 1)  # 1-based order day
            late = rng.random(sims) < pol.p_late
            extra = np.where(late, rng.geometric(1.0 / max(pol.mean_delay_late, 1.0), size=sims), 0)
            day = trig + pol.lead_days + extra
            hit = day <= H
            np.add.at(arr, (np.nonzero(hit)[0], day[hit] - 1), pol.qty)
        stock = available[p] + np.cumsum(arr, 1) - cdem
        out[p] = (stock <= 0).any(1).mean()
    return out


def stockout_climatology(stockout_days: dict, first_day: dict, last_day: dict, *, horizon: int = 14,
                         product_ids=None, shrink: float = 10.0):
    """Historical frequency of 'stockout within the next ``horizon`` days'.

    ``stockout_days[p]``: sorted day ordinals (int) on which available <= 0;
    ``first_day[p]``/``last_day[p]``: first/last snapshot ordinals (all <= cutoff).
    Windows are only counted when fully observed before the cutoff and starting from a
    day with stock. Returns (pooled_rate, {p: product rate shrunk to pooled}).
    """
    ids = list(product_ids if product_ids is not None else first_day.keys())
    ev, n = {}, {}
    for p in ids:
        if p not in first_day:
            ev[p], n[p] = 0, 0
            continue
        f, l = first_day[p], last_day[p]
        days = np.arange(f, l - horizon + 1)
        if days.size == 0:
            ev[p], n[p] = 0, 0
            continue
        so = np.zeros(l - f + 1, bool)
        for d in stockout_days.get(p, ()):
            if f <= d <= l:
                so[d - f] = True
        start_ok = ~so[: days.size]
        csum = np.concatenate([[0], np.cumsum(so)])
        # events in (s, s+horizon]
        i = days - f
        cnt = csum[np.minimum(i + horizon + 1, so.size)] - csum[i + 1]
        ev[p] = int(((cnt > 0) & start_ok).sum())
        n[p] = int(start_ok.sum())
    tot_n = sum(n.values())
    pooled = (sum(ev.values()) + 0.5) / (tot_n + 1.0) if tot_n else 0.1
    per = {p: (ev[p] + shrink * pooled) / (n[p] + shrink) for p in ids}
    return float(pooled), per


PLATT_CLIP = 0.005
PLATT_MIN_PAIRS = 100
PLATT_MIN_EVENTS = 5


def fit_platt(p_raw, outcome, *, min_pairs: int = PLATT_MIN_PAIRS, min_events: int = PLATT_MIN_EVENTS,
              l2: float = 1e-3, iters: int = 50) -> tuple[float, float] | None:
    """Platt recalibration (stockout 1.2): logistic regression of the outcome on logit(p_raw).

    Returns (a, b) so that the recalibrated probability is expit(a + b * logit(p_raw)), or ``None`` when there are
    fewer than ``min_pairs`` pairs or ``min_events`` events/non-events (then the raw probability is used unchanged).
    The pairs must be past forecasts whose outcome window ended on/before the cutoff (see
    ``features.load_stockout_calibration``); this function only sees what it is given.
    Newton-IRLS on the standardised feature with a tiny ridge on the slope (deterministic, numpy only)."""
    p = np.clip(np.asarray(p_raw, float), PLATT_CLIP, 1 - PLATT_CLIP)
    y = np.asarray(outcome, float)
    if p.size < min_pairs or y.sum() < min_events or (y.size - y.sum()) < min_events:
        return None
    x = np.log(p / (1 - p))
    mu, sd = float(x.mean()), float(x.std())
    if sd <= 0:
        return None
    Z = np.column_stack([np.ones_like(x), (x - mu) / sd])
    w = np.zeros(2)
    pen = np.array([0.0, l2])
    for _ in range(iters):
        q = 1 / (1 + np.exp(-np.clip(Z @ w, -30, 30)))
        g = Z.T @ (q - y) + pen * w
        H = (Z * (q * (1 - q))[:, None]).T @ Z + np.diag(pen) + 1e-9 * np.eye(2)
        step = np.linalg.solve(H, g)
        w -= step
        if np.abs(step).max() < 1e-10:
            break
    b = float(w[1] / sd)
    return float(w[0] - b * mu), b


def platt_apply(p_raw, coef: tuple[float, float] | None) -> np.ndarray:
    """Apply :func:`fit_platt` coefficients; ``None`` returns the raw probabilities unchanged."""
    p = np.asarray(p_raw, float)
    if coef is None:
        return p.copy()
    pc = np.clip(p, PLATT_CLIP, 1 - PLATT_CLIP)
    return 1 / (1 + np.exp(-np.clip(coef[0] + coef[1] * np.log(pc / (1 - pc)), -30, 30)))


def cover_rule(available: np.ndarray, avg_daily: np.ndarray, horizon: int = 14) -> np.ndarray:
    """Planner rule of thumb: stockout (p=1) iff days of cover < horizon, else 0."""
    cover = np.asarray(available, float) / np.maximum(np.asarray(avg_daily, float), 1e-9)
    return (cover < horizon).astype(float)


# ───────────────────────────── supplier delay ─────────────────────────────

@dataclass
class PORecord:
    supplier_id: int
    ordered_ord: int          # date ordinals
    promised_ord: int
    received_ord: int | None  # None = not received as of the cutoff
    base_lead_days: int


@dataclass
class SupplierDelayModel:
    global_rate: float
    global_rate_unweighted: float
    global_delay_late: float
    supplier_rate: dict
    supplier_delay_late: dict
    supplier_n: dict
    tight_log_or: float
    n_history: int

    def predict(self, supplier_id: int, ordered_ord: int, promised_ord: int, base_lead_days: int):
        p = self.supplier_rate.get(supplier_id, self.global_rate)
        if _is_tight(ordered_ord, promised_ord, base_lead_days):
            p = _expit(_logit(p) + self.tight_log_or)
        d = self.supplier_delay_late.get(supplier_id, self.global_delay_late)
        return float(np.clip(p, 0.01, 0.99)), float(d)

    def baseline(self):
        p0 = self.global_rate_unweighted
        return {"historical_base_rate": {"prob": round(p0, 4), "value": round(p0 * self.global_delay_late, 3)},
                "promised_date": {"prob": 0.0, "value": 0.0}}


def _logit(p):
    p = np.clip(p, 1e-4, 1 - 1e-4)
    return float(np.log(p / (1 - p)))


def _expit(x):
    return float(1 / (1 + np.exp(-x)))


def _is_tight(ordered_ord, promised_ord, base_lead_days):
    return (promised_ord - ordered_ord) < 0.9 * base_lead_days


def po_outcome_as_of(rec: PORecord, as_of_ord: int):
    """(late, delay_days, censored) for a PO whose promised date is <= as_of; None if unresolved."""
    if rec.promised_ord > as_of_ord:
        return None
    if rec.received_ord is not None and rec.received_ord <= as_of_ord:
        d = rec.received_ord - rec.promised_ord
        return d > 0, max(d, 0), False
    return True, as_of_ord - rec.promised_ord, True  # not arrived by promise; delay is a lower bound


def fit_supplier_delay(history: list[PORecord], as_of_ord: int, *, half_life_days: float = 90.0,
                       prior_strength: float = 5.0, delay_prior_strength: float = 3.0) -> SupplierDelayModel:
    """Recency-weighted Beta-Binomial late-delivery rates per supplier, shrunk to the pooled rate.

    Uses only POs whose promised date is on/before the cutoff (their on-time outcome is
    known then). Weight = 0.5^(age/half_life). A pooled odds ratio for 'tight' promises
    (promised lead < 90% of the supplier's base lead time) is shrunk by n/(n+20).
    """
    rows = []
    for r in history:
        o = po_outcome_as_of(r, as_of_ord)
        if o is None:
            continue
        w = 0.5 ** ((as_of_ord - r.promised_ord) / half_life_days)
        rows.append((r, o[0], o[1], w))
    n = len(rows)
    if n == 0:
        return SupplierDelayModel(0.25, 0.25, 4.0, {}, {}, {}, 0.0, 0)
    late = np.array([x[1] for x in rows], float)
    dly = np.array([x[2] for x in rows], float)
    w = np.array([x[3] for x in rows])
    g = float((w * late).sum() + 1) / float(w.sum() + 2)
    g_unw = float((late.sum() + 1) / (n + 2))
    gd = float(dly[late > 0].mean()) if (late > 0).any() else 4.0
    gd = max(gd, 1.0)
    sr, sd, sn = {}, {}, {}
    sup = np.array([x[0].supplier_id for x in rows])
    for s in np.unique(sup):
        m = sup == s
        ws, ls = w[m], late[m]
        sr[int(s)] = float(((ws * ls).sum() + prior_strength * g) / (ws.sum() + prior_strength))
        lm = m & (late > 0)
        wl = w[lm]
        sd[int(s)] = float(((wl * dly[lm]).sum() + delay_prior_strength * gd) / (wl.sum() + delay_prior_strength))
        sn[int(s)] = int(m.sum())
    tight = np.array([_is_tight(x[0].ordered_ord, x[0].promised_ord, x[0].base_lead_days) for x in rows])
    lor = 0.0
    if tight.any() and (~tight).any():
        a = (late[tight].sum() + 0.5) / (tight.sum() - late[tight].sum() + 0.5)
        b = (late[~tight].sum() + 0.5) / ((~tight).sum() - late[~tight].sum() + 0.5)
        nt = tight.sum()
        lor = float(np.log(a / b) * nt / (nt + 20))
        # the supplier rate already includes its tight POs; apply only half the contrast
        lor *= 0.5
    return SupplierDelayModel(g, g_unw, gd, sr, sd, sn, lor, n)


# ───────────────────────────── scoring rules ─────────────────────────────

def brier(p, y) -> float:
    p, y = np.asarray(p, float), np.asarray(y, float)
    return float(np.mean((p - y) ** 2))


def interval_score(low, high, y, alpha: float = 1 - INTERVAL_LEVEL):
    """Gneiting & Raftery (2007) interval score for the central (1-alpha) interval. Lower is better."""
    low, high, y = (np.asarray(v, float) for v in (low, high, y))
    s = (high - low) + (2 / alpha) * (low - y) * (y < low) + (2 / alpha) * (y - high) * (y > high)
    return s if s.ndim else float(s)


def wape(actual, forecast) -> float:
    a, f = np.asarray(actual, float), np.asarray(forecast, float)
    den = np.abs(a).sum()
    return float(np.abs(a - f).sum() / den) if den > 0 else float("nan")


def calibration_bins(p, y, bins: int = 10):
    p, y = np.asarray(p, float), np.asarray(y, float)
    out = []
    idx = np.minimum((p * bins).astype(int), bins - 1)
    for b in range(bins):
        m = idx == b
        if m.any():
            out.append({"bin_low": b / bins, "bin_high": (b + 1) / bins,
                        "mean_predicted": round(float(p[m].mean()), 4),
                        "observed_rate": round(float(y[m].mean()), 4), "n": int(m.sum())})
    return out

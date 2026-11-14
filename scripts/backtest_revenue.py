"""Offline walk-forward backtest of the revenue forecasters. Read-only: nothing is written to the ledger.

Usage:
  python scripts/backtest_revenue.py --database-url postgresql+psycopg://ss_api:...@host/db [--cadence 7]

At each weekly cutoff a point-in-time snapshot is built (the same anti-leakage loader the ledger uses),
every forecaster predicts the next 7 days of company revenue, and the forecast is scored against the
revenue actually recorded for those days. Cutoffs are split chronologically:
  development  = first half of the cutoffs (where the v1.1 design was checked)
  test         = second half (reported once, not used for any choice)
Within each cutoff, v1.1 chooses its method and interval width only from data before the cutoff.
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "api"))

import sqlalchemy as sa  # noqa: E402

from secondseat.forecasting.features import build_snapshot, cutoff_for  # noqa: E402
from secondseat.forecasting.models import (forecast_revenue, forecast_revenue_baseline,  # noqa: E402
                                           forecast_revenue_selected, revenue_baselines)

ACTUAL = sa.text("""
    select coalesce(sum(oi.line_total), 0)::float8 from ss.orders o join ss.order_items oi on oi.order_id = o.id
    where (o.placed_at at time zone 'Asia/Kolkata')::date between :s and :e""")


def _sa_url(u: str) -> str:
    return u.replace("postgresql://", "postgresql+psycopg://", 1) if u.startswith("postgresql://") else u


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--database-url", default=os.environ.get("DATABASE_URL"))
    ap.add_argument("--cadence", type=int, default=7)
    a = ap.parse_args()
    eng = sa.create_engine(_sa_url(a.database_url))
    rows = []
    with eng.connect() as conn:
        st = dict(conn.execute(sa.text("select key, value from ss.org_settings")).all())
        start = date.fromisoformat(st["sim_start"]) + timedelta(days=42)
        end = date.fromisoformat(st["sim_as_of"]) - timedelta(days=7)
        cd = start
        while cd <= end:
            snap = build_snapshot(conn, cutoff_for(cd))
            R, dows = snap.demand.revenue.sum(0), snap.demand.dows
            actual = conn.execute(ACTUAL, {"s": cd + timedelta(days=1), "e": cd + timedelta(days=7)}).scalar()
            v10 = forecast_revenue(R, dows, 7)
            v11 = forecast_revenue_selected(R, dows, 7)
            v12 = forecast_revenue_baseline(R, dows, 7)
            base = revenue_baselines(R, 7)
            rows.append({"cutoff": cd, "actual": actual, "v1.0": (v10["total"], v10["low"], v10["high"]),
                         "v1.1": (v11["total"], v11["low"], v11["high"]), "method": v11["method"],
                         "v1.2": (v12["total"], v12["low"], v12["high"]),
                         **{k: (v, None, None) for k, v in base.items()}})
            cd += timedelta(days=a.cadence)
    half = len(rows) // 2
    names = ["v1.0", "v1.1", "v1.2", "moving_average_28d", "seasonal_naive", "historical_average"]
    for label, part in (("development", rows[:half]), ("test", rows[half:])):
        act = np.array([r["actual"] for r in part])
        print(f"\n## {label}: {len(part)} cutoffs, {part[0]['cutoff']} .. {part[-1]['cutoff']}")
        print("| forecaster | MAE (INR) | WAPE | 80% coverage |\n|---|---:|---:|---:|")
        for n in names:
            f = np.array([r[n][0] for r in part])
            ae = np.abs(act - f)
            cov = ([r[n][1] <= r["actual"] <= r[n][2] for r in part] if part[0][n][1] is not None else None)
            print(f"| {n} | {ae.mean():,.0f} | {ae.sum() / act.sum():.1%} | {'—' if cov is None else f'{np.mean(cov):.0%}'} |")
        meth = {}
        for r in part:
            meth[r["method"]] = meth.get(r["method"], 0) + 1
        print("v1.1 methods chosen:", meth)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

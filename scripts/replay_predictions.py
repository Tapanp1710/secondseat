"""Run SecondSeat's walk-forward historical replay, score it, and print the scorecard.

Usage:
  python scripts/replay_predictions.py --database-url postgresql+psycopg://ss_api:...@host/db
      [--start YYYY-MM-DD] [--end YYYY-MM-DD] [--cadence 7] [--live] [--backfill-domain revenue]
      [--wipe-local-ledger --owner-url postgresql://postgres:...@localhost:54330/postgres]

Defaults: start = sim_start + 21 days (enough history for the 28-day features to be
meaningful), end = sim_as_of (both from ss.org_settings). Re-running is resumable:
cutoffs already in the ledger are skipped.

--backfill-domain revenue issues forecasts for a domain added after the original replay at
every existing replay cutoff (point-in-time snapshots, append-only; nothing is rewritten),
then evaluates whatever has become due.

--wipe-local-ledger deletes the ledger, which the application can never do. It needs the
database OWNER (who can disable the append-only triggers) and refuses to run unless the
owner URL points at localhost. Never use it against a shared database.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "api"))

import sqlalchemy as sa  # noqa: E402

from secondseat.forecasting.evaluation import evaluate_due  # noqa: E402
from secondseat.forecasting.replay import backfill_domain, issue_live_forecasts, run_historical_replay  # noqa: E402
from secondseat.forecasting.summary import domain_summary  # noqa: E402

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def _sa_url(url: str) -> str:
    if url.startswith("postgresql://") or url.startswith("postgres://"):
        return "postgresql+psycopg://" + url.split("://", 1)[1]
    return url


def wipe_local_ledger(owner_url: str) -> None:
    host = urlsplit(owner_url).hostname
    if host not in LOCAL_HOSTS:
        raise SystemExit(f"refusing to wipe the ledger on non-local host {host!r}")
    eng = sa.create_engine(_sa_url(owner_url))
    with eng.begin() as c:
        for t in ("ss.prediction_evaluations", "ss.predictions"):
            c.execute(sa.text(f"alter table {t} disable trigger user"))
            c.execute(sa.text(f"delete from {t}"))
            c.execute(sa.text(f"alter table {t} enable trigger user"))
    eng.dispose()
    print(f"local ledger wiped on {host}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--database-url", default=os.environ.get("DATABASE_URL"))
    ap.add_argument("--start", type=date.fromisoformat)
    ap.add_argument("--end", type=date.fromisoformat)
    ap.add_argument("--cadence", type=int, default=7)
    ap.add_argument("--live", action="store_true", help="also issue live forecasts as of sim_as_of")
    ap.add_argument("--wipe-local-ledger", action="store_true")
    ap.add_argument("--owner-url")
    ap.add_argument("--json", action="store_true", help="print the full summary JSON")
    ap.add_argument("--backfill-domain", choices=["revenue"])
    a = ap.parse_args()
    if not a.database_url:
        ap.error("--database-url (or DATABASE_URL) is required")
    if a.wipe_local_ledger:
        if not a.owner_url:
            ap.error("--wipe-local-ledger requires --owner-url")
        if urlsplit(a.database_url).hostname not in LOCAL_HOSTS:
            raise SystemExit("refusing: --wipe-local-ledger is only allowed when --database-url is local too")
        wipe_local_ledger(a.owner_url)

    eng = sa.create_engine(_sa_url(a.database_url))
    t0 = time.perf_counter()
    with eng.connect() as conn:
        settings = dict(conn.execute(sa.text("select key, value from ss.org_settings")).all())
        conn.commit()
        if "sim_as_of" not in settings and not a.end:
            raise SystemExit("ss.org_settings has no sim_as_of; is the database seeded?")
        end = a.end or date.fromisoformat(settings["sim_as_of"])
        start = a.start or (date.fromisoformat(settings["sim_start"]) + timedelta(days=21))
        print(f"replay {start} .. {end}, cadence {a.cadence}d")
        res = run_historical_replay(conn, start, end, cadence_days=a.cadence, log=print)
        print(json.dumps(res, indent=2))
        if a.backfill_domain:
            print("backfill:", json.dumps(backfill_domain(conn, a.backfill_domain, log=print)))
            print("evaluated:", evaluate_due(conn, end))
            conn.commit()
        if a.live:
            live = issue_live_forecasts(conn, end)
            conn.commit()
            print("live:", json.dumps(live))
        summ = domain_summary(conn)
        conn.commit()
    total = time.perf_counter() - t0
    if a.json:
        print(json.dumps(summ, indent=2, default=str))
    for d in summ["domains"]:
        print(f"\n== {d['label']} ({d['domain']}): {d['predictions']} predictions, {d['evaluated']} evaluated, "
              f"{d['awaiting_outcome']} awaiting outcome, {d['awaiting_evaluation']} awaiting evaluation; "
              f"period {d['evaluation_period']['from']}..{d['evaluation_period']['to']}")
        print(f"   model     {d['model']}")
        for k, v in d["baselines"].items():
            print(f"   {k:<22}{v}")
        if d.get("calibration"):
            print("   calibration", [(c["bin_low"], c["mean_predicted"], c["observed_rate"], c["n"]) for c in d["calibration"]])
    print(f"\nledger: {summ['ledger']}")
    print(f"total runtime {total:.1f}s")
    return 0 if summ["ledger"]["chain_verified"] else 1


if __name__ == "__main__":
    sys.exit(main())

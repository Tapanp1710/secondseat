"""Machine-readable data-quality report for a generated organisation database (read-only).

Combines: generator seed/configuration and per-table manifest (rows + sha256) from ss.org_settings, a dataset
fingerprint, the recorded date range, live row counts (and any difference from the manifest), and every validator
check (scripts/validate_dataset.py --json).

Usage: python scripts/wovenwhale_quality_report.py --database-url postgresql://ss_api:localdev@localhost:54330/wovenwhale \
           --out docs/wovenwhale_data_quality.json
"""
import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--database-url", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    with psycopg.connect(a.database_url) as c:
        settings = dict(c.execute("select key, value from ss.org_settings").fetchall())
        manifest = json.loads(settings.pop("dataset_manifest", "{}") or "{}")
        tables = manifest.get("tables", {})
        live = {t: c.execute(f"select count(*) from ss.{t}").fetchone()[0] for t in tables}
        rng = c.execute("select min(placed_at)::date::text, max(placed_at)::date::text from ss.orders").fetchone()
        ledger = c.execute("select (select count(*) from ss.predictions), (select count(*) from ss.prediction_evaluations)").fetchone()
        app_rows = {t: c.execute(f"select count(*) from ss.{t}").fetchone()[0]
                    for t in ("app_users", "conversations", "messages", "decision_reviews", "scenario_runs", "alerts", "audit_events")}
    v = subprocess.run([sys.executable, str(ROOT / "scripts" / "validate_dataset.py"), "--database-url", a.database_url, "--json"],
                       capture_output=True, text=True, encoding="utf-8")
    val = json.loads(v.stdout)
    fp = hashlib.sha256(json.dumps({k: tables[k]["sha256"] for k in sorted(tables)}, sort_keys=True).encode()).hexdigest()
    rep = {
        "organisation": settings.get("org_name"),
        "generator": {"version": settings.get("generator_version"), "seed": settings.get("generator_seed"),
                      "scale": manifest.get("scale"), "sim_start": settings.get("sim_start"), "sim_as_of": settings.get("sim_as_of"),
                      "command": "python -m database.seed.wovenwhale --database-url <local seeder url> --reset "
                                 f"--seed {settings.get('generator_seed')} --start {settings.get('sim_start')} --as-of {settings.get('sim_as_of')}"},
        "dataset_fingerprint_sha256": fp,
        "order_date_range": {"first": rng[0], "last": rng[1]},
        "records_generated": {t: tables[t]["rows"] for t in sorted(tables)},
        "records_generated_total": sum(t["rows"] for t in tables.values()),
        "table_sha256": {t: tables[t]["sha256"] for t in sorted(tables)},
        "live_vs_manifest_differences": {t: {"manifest": tables[t]["rows"], "live": live[t]} for t in tables if live[t] != tables[t]["rows"]},
        "prediction_ledger": {"predictions": ledger[0], "evaluations": ledger[1],
                              "note": "Written by scripts/replay_predictions.py --live (point-in-time replay); append-only, hash-chained."},
        "application_records": app_rows,
        "validator": val["summary"],
        "checks": val["results"],
        "unresolved": [r for r in val["results"] if r["status"] in ("FAIL", "WARN")],
    }
    Path(a.out).write_text(json.dumps(rep, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: rep[k] for k in ("organisation", "dataset_fingerprint_sha256", "records_generated_total", "validator",
                                          "live_vs_manifest_differences")}))
    return 0 if val["summary"].get("FAIL", 0) == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

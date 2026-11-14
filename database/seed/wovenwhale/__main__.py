"""CLI: python -m database.seed.wovenwhale --database-url URL [--reset] [--seed N] [--scale F] [--dry-run] [--out-dir DIR]"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import time

from . import config as C
from .load import LOAD_ORDER, GuardError, load, manifest, write_out_dir
from .operations import simulate
from .records import assemble
from .story import build
from .world import build_world


def generate_all(seed: int = C.DEFAULT_SEED, start: dt.date = C.DEFAULT_START, as_of: dt.date = C.DEFAULT_AS_OF,
                 scale: float = 1.0, log=print) -> dict:
    t0 = time.time()
    W = build_world(seed, start, as_of, scale)
    S = simulate(W)
    log(f"simulated {len(S.orders):,} orders in {time.time() - t0:.1f}s")
    R = assemble(W, S)
    build(W, S, R)
    man = manifest(R)
    R["manifest"] = man
    R["settings"] = [("org_name", C.ORG_NAME), ("org_tagline", C.ORG_TAGLINE), ("sim_start", start.isoformat()),
                     ("sim_as_of", as_of.isoformat()), ("synthetic_banner", C.BANNER), ("generator_seed", str(seed)),
                     ("generator_version", C.GENERATOR_VERSION),
                     ("dataset_manifest", json.dumps({"scale": scale, "tables": man}, sort_keys=True)),
                     ("web_events_sampling", "Full funnel for every web/app order and for checkout and cart sessions; "
                                             "browse-only sessions (session_id prefix B) are a ~1-in-20 sample.")]
    R["W"], R["S"] = W, S
    log(f"generated all rows in {time.time() - t0:.1f}s")
    return R


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="WovenWhale (Simulated) synthetic data generator. All data is fictional.")
    ap.add_argument("--database-url", default=os.environ.get("SEED_DATABASE_URL"))
    ap.add_argument("--seed", type=int, default=C.DEFAULT_SEED)
    ap.add_argument("--start", default=C.DEFAULT_START.isoformat())
    ap.add_argument("--as-of", default=C.DEFAULT_AS_OF.isoformat())
    ap.add_argument("--scale", type=float, default=1.0, help="multiplies customer and order volumes")
    ap.add_argument("--reset", action="store_true", help="delete the WovenWhale-owned operational tables first")
    ap.add_argument("--dry-run", action="store_true", help="generate in memory; do not touch any database")
    ap.add_argument("--out-dir", help="write manifest.json and counts.csv here")
    ap.add_argument("--allow-remote-host", help="exact hostname of an isolated remote database to allow")
    a = ap.parse_args(argv)
    start, as_of = dt.date.fromisoformat(a.start), dt.date.fromisoformat(a.as_of)
    t0 = time.time()
    R = generate_all(a.seed, start, as_of, a.scale)
    if a.out_dir:
        write_out_dir(R, R["manifest"], a.out_dir)
    for tb in ["employees"] + LOAD_ORDER:
        print(f"  {tb:22s} {len(R[tb]):>8,}")
    if a.dry_run or not a.database_url:
        if not a.dry_run:
            print("no --database-url / SEED_DATABASE_URL given; dry run only")
        return 0
    try:
        load(R, a.database_url, a.reset, a.allow_remote_host)
    except GuardError as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 3
    print(f"loaded {C.ORG_NAME} in {time.time() - t0:.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())

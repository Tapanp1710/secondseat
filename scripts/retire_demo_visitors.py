"""Retire one batch of public-demo visitor logins (the tenant-scoped demo reset).

Deactivates the accounts `visitor-<batch>-NN-<random>@demo.sunday.app` that are owners of the matching synthetic shops
`v_<batch>_NN` (scripts/provision_demo_visitors.py). An inactive account is refused on its very next request
(auth.current_user re-reads `active`), so existing sessions end immediately. Nothing is deleted: the shops, their
ledger and the audit trail stay for review. No other account or business can match. Then provision a new batch.

Needs the database owner connection (MIGRATE_DATABASE_URL): the application and seeder roles cannot change accounts.

Usage: MIGRATE_DATABASE_URL=... python scripts/retire_demo_visitors.py --batch a [--allow-remote-host HOST] [--dry-run]
"""
import argparse
import os
import re
import sys
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parent))
from seed_sunday import guard  # noqa: E402

SQL_MATCH = r"""from ss.app_users u
  join sd.business_members m on m.user_id = u.id and m.role = 'owner'
 where u.email ~ ('^visitor-' || %(b)s || '-[0-9]{2}-[0-9a-f]{8}@demo\.sunday\.app$')
   and m.business_id ~ ('^v_' || %(b)s || '_[0-9]{2}$')
   and m.business_id = 'v_' || %(b)s || '_' || substring(u.email from '-([0-9]{2})-[0-9a-f]{8}@')"""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Deactivate one batch of public-demo visitor logins")
    ap.add_argument("--batch", required=True)
    ap.add_argument("--allow-remote-host")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    if not re.fullmatch(r"[a-z0-9]{1,8}", a.batch):
        print("--batch must be 1-8 lowercase letters/digits", file=sys.stderr)
        return 2
    url = os.environ.get("MIGRATE_DATABASE_URL")
    if not url:
        print("MIGRATE_DATABASE_URL (database owner) is required", file=sys.stderr)
        return 2
    guard(url, a.allow_remote_host)
    with psycopg.connect(url) as conn:
        rows = conn.execute(f"select u.email, m.business_id, u.active {SQL_MATCH} order by u.email", {"b": a.batch}).fetchall()
        for email, bid, active in rows:
            print(f"{bid}\t{email}\t{'active' if active else 'already retired'}")
        if a.dry_run:
            print(f"dry run: {sum(1 for r in rows if r[2])} would be retired")
            return 0
        n = conn.execute(f"update ss.app_users set active = false where active and id in (select u.id {SQL_MATCH})",
                         {"b": a.batch}).rowcount
        conn.commit()
    print(f"retired {n} visitor login(s) of batch {a.batch}; shops, ledger and audit trail kept")
    return 0


if __name__ == "__main__":
    sys.exit(main())

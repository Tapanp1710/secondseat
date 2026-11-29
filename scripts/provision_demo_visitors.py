"""Provision isolated SYNTHETIC demo shops for a public Kaira demo: one shop and one owner login per visitor.

A public demo must not hand every visitor the same owner password (anyone could then act in the one shared shop, and
one visitor's failed sign-ins could lock out the rest). Instead each visitor (judge, reviewer) gets their own shop
`v_<batch>_<nn>` with the synthetic kirana catalogue, opening stock, a week of demo sales and synthetic suppliers, and
their own account `visitor-<batch>-<nn>-<random>@demo.sunday.app` with a unique random password. Row-level security keeps every
shop separate (a visitor is a member of their own shop only); the account's SecondSeat role is `viewer`, the lowest.

Runs with the ss_seeder role (it can insert, never update or delete). Idempotent: an existing shop or account is left
alone and its password is NOT shown again. Passwords are generated here, stored only as bcrypt hashes, and written once
to --out (a new file outside the repository; never printed, never logged).

Reset: retire a batch with scripts/retire_demo_visitors.py (deactivates its logins; nothing is deleted, the audit trail
stays) and provision a new batch.

Usage:
  SEED_DATABASE_URL=postgresql://ss_seeder:...@host:port/db \
  python scripts/provision_demo_visitors.py --batch a --count 10 --out ../visitors-a.txt [--allow-remote-host HOST]
"""
import argparse
import os
import random
import re
import secrets
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import bcrypt
import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parent))
from seed_sunday import KIRANA, SUPPLIERS, SUPPLIER_NOTE, guard  # noqa: E402  (same synthetic catalogue as the local demo)

DOMAIN = "demo.sunday.app"
REPO = Path(__file__).resolve().parents[1]


def shop_id(batch: str, n: int) -> str:
    return f"v_{batch}_{n:02d}"


def visitor_email(batch: str, n: int) -> str:
    """Random suffix: a visitor's sign-in name cannot be guessed from the batch, so nobody can lock visitors out with
    deliberate failed sign-ins (the per-account limit) without first being given a login."""
    return f"visitor-{batch}-{n:02d}-{secrets.token_hex(4)}@{DOMAIN}"


def seed_shop(conn, bid: str, name: str, owner_id, rnd: random.Random) -> int:
    """Catalogue, opening stock, seven days of demo storefront sales and synthetic suppliers for one new shop."""
    conn.execute("insert into sd.businesses(id, name, kind, tagline) values (%s, %s, 'kirana', %s)",
                 (bid, name, "Synthetic demo kirana shop for one visitor"))
    conn.execute("insert into sd.business_members(business_id, user_id, role) values (%s, %s, 'owner')", (bid, owner_id))
    ids = []
    for sku, pname, cat, unit, price, stock, low, aliases in KIRANA:
        pid = conn.execute("""insert into sd.products(business_id, sku, name, category, unit, price_paise, stock_milli,
                              low_stock_milli, aliases, description) values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) returning id""",
                           (bid, sku, pname, cat, unit, price * 100, stock * 1000, low * 1000, aliases,
                            f"{pname} (demo catalogue)")).fetchone()[0]
        conn.execute("""insert into sd.inventory_movements(business_id, product_id, delta_milli, reason, ref)
                        values (%s, %s, %s, 'seed', 'opening stock (demo)')""", (bid, pid, stock * 1000))
        ids.append((pid, unit, price * 100))
    now, n = datetime.now(timezone.utc), 0
    for day in range(7, 0, -1):
        for _ in range(rnd.randint(4, 9)):
            picked = rnd.sample(ids, rnd.randint(1, 3))
            at = now - timedelta(days=day, hours=rnd.randint(0, 10), minutes=rnd.randint(0, 59))
            lines = []
            for pid, unit, price in picked:
                q = rnd.choice([500, 1000, 2000]) if unit in ("kg", "l") else rnd.choice([1000, 2000])
                lines.append((pid, q, price, price * q // 1000))
            n += 1
            oid = conn.execute("""insert into sd.orders(business_id, channel, status, customer_name, total_paise, idempotency_key,
                                  created_by, created_at) values (%s, 'storefront', 'completed', 'Demo customer', %s, %s, %s, %s)
                                  returning id""", (bid, sum(x[3] for x in lines), f"seed-{bid}-{n}", owner_id, at)).fetchone()[0]
            for pid, q, price, line in lines:
                conn.execute("""insert into sd.order_items(order_id, business_id, product_id, qty_milli, unit_price_paise, line_paise)
                                values (%s,%s,%s,%s,%s,%s)""", (oid, bid, pid, q, price, line))
                conn.execute("update sd.products set stock_milli = stock_milli - %s where id = %s", (q, pid))
                conn.execute("""insert into sd.inventory_movements(business_id, product_id, delta_milli, reason, ref, at)
                                values (%s, %s, %s, 'storefront_order', %s, %s)""", (bid, pid, -q, f"order:{oid}", at))
    if conn.execute("select to_regclass('sd.suppliers')").fetchone()[0]:
        for sname, phone, email, cats in SUPPLIERS["kirana"]:
            sid = conn.execute("""insert into sd.suppliers(business_id, name, phone, email, notes, synthetic)
                                  values (%s, %s, %s, %s, %s, true) returning id""",
                               (bid, sname, phone, email, SUPPLIER_NOTE)).fetchone()[0]
            conn.execute("update sd.products set supplier_id = %s where business_id = %s and supplier_id is null and category = any(%s)",
                         (sid, bid, cats))
    return n


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Provision isolated synthetic demo shops, one owner login per visitor")
    ap.add_argument("--batch", required=True, help="batch label, 1-8 lowercase letters/digits (e.g. a, judges1)")
    ap.add_argument("--count", type=int, required=True, help="number of visitor shops (1-50)")
    ap.add_argument("--out", required=True, help="NEW file, outside the repository, that receives the logins once")
    ap.add_argument("--allow-remote-host", help="the exact non-local database host you deliberately want to seed")
    a = ap.parse_args(argv)
    if not re.fullmatch(r"[a-z0-9]{1,8}", a.batch) or not 1 <= a.count <= 50:
        print("--batch must be 1-8 lowercase letters/digits and --count 1-50", file=sys.stderr)
        return 2
    out = Path(a.out).resolve()
    if out.exists():
        print(f"refusing to overwrite {out}", file=sys.stderr)
        return 2
    if out.is_relative_to(REPO):
        print("refusing to write visitor logins inside the repository", file=sys.stderr)
        return 2
    url = os.environ.get("SEED_DATABASE_URL")
    if not url:
        print("SEED_DATABASE_URL is required", file=sys.stderr)
        return 2
    guard(url, a.allow_remote_host)
    created = []
    with psycopg.connect(url) as conn:
        for n in range(1, a.count + 1):
            bid, email = shop_id(a.batch, n), visitor_email(a.batch, n)
            if conn.execute("select 1 from sd.businesses where id = %s", (bid,)).fetchone():
                print(f"{bid}: exists, left unchanged (password not shown again)")
                continue
            pw = secrets.token_urlsafe(15)
            h = bcrypt.hashpw(pw.encode(), bcrypt.gensalt(rounds=12)).decode()
            uid = conn.execute("""insert into ss.app_users(email, display_name, role, password_hash)
                                  values (%s, %s, 'viewer', %s) returning id""",
                               (email, f"Demo visitor {a.batch}-{n:02d}", h)).fetchone()[0]
            # same generator, seed and draw order as scripts/seed_sunday.py: every visitor shop starts exactly like the
            # local demo shop (e.g. potatoes 55.5 kg), so the documented demo script works unchanged
            orders = seed_shop(conn, bid, f"Demo Kirana {a.batch.upper()}-{n:02d} (synthetic)", uid, random.Random(20261116))
            created.append((bid, email, pw))
            print(f"{bid}: shop, catalogue ({len(KIRANA)} products), {orders} demo orders, owner {email}")
        conn.commit()  # all shops of the run, or none
    if created:
        out.parent.mkdir(parents=True, exist_ok=True)
        # created exclusively and readable by the owner only (POSIX; on Windows the folder's ACL applies)
        with os.fdopen(os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
            f.write("# Kaira public demo logins (synthetic shops). One line per visitor; hand each out privately.\n")
            for bid, email, pw in created:
                f.write(f"{bid}\t{email}\t{pw}\n")
        print(f"{len(created)} visitor logins written to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

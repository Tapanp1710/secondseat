"""Create a REAL (non-demo) Sunday business and its owner, for real-world validation. Idempotent; never changes demo data.

    SEED_DATABASE_URL=<ss_seeder url> OWNER_PASSWORD=<12+ chars> \
      python scripts/create_sunday_business.py --id ravi_stores --name "Ravi Stores" --kind kirana \
        --owner-email owner@example.com --owner-name "Ravi" [--staff-email a@b.c ...] [--catalogue products.csv]

* The business is created with demo_data = false, so analytics and answers are labelled as live data (not synthetic).
* The owner account is created only if the email does not exist yet (an existing account is just added as owner).
  Staff accounts (optional) get the same initial password and must change it with the owner's help (no e-mail flow).
* --catalogue: optional CSV with header  sku,name,category,unit,price_rupees,stock,low_stock,aliases
  (unit: kg|g|l|ml|pack|piece|dozen; aliases separated by '|', e.g. "aloo|आलू|bangaladumpa"). Opening stock is written to
  the append-only stock ledger. Existing SKUs are left unchanged.
* Uses the ss_seeder role (the API role cannot create businesses or memberships, by design).
Passwords are read from the environment only and never printed.
"""
from __future__ import annotations

import argparse
import csv
import os
import re
import sys
from decimal import Decimal, InvalidOperation

import bcrypt
import psycopg

UNITS = {"kg", "g", "l", "ml", "pack", "piece", "dozen"}
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _user(conn, email: str, name: str, pw_hash: str) -> tuple[str, bool]:
    row = conn.execute("select id from ss.app_users where lower(email) = lower(%s)", (email,)).fetchone()
    if row:
        return str(row[0]), False
    row = conn.execute("""insert into ss.app_users(email, display_name, role, password_hash) values (%s, %s, 'viewer', %s)
                          returning id""", (email.lower(), name[:80], pw_hash)).fetchone()
    return str(row[0]), True


def _catalogue(conn, biz: str, path: str) -> int:
    n = 0
    with open(path, newline="", encoding="utf-8-sig") as f:
        for i, r in enumerate(csv.DictReader(f), start=2):
            try:
                sku, name = r["sku"].strip(), r["name"].strip()
                unit = r["unit"].strip().lower()
                price = int((Decimal(r["price_rupees"]) * 100).to_integral_value())
                stock = int((Decimal(r.get("stock") or "0") * 1000).to_integral_value())
                low = int((Decimal(r.get("low_stock") or "0") * 1000).to_integral_value())
            except (KeyError, InvalidOperation, ValueError) as e:
                raise SystemExit(f"{path}:{i}: invalid row ({e.__class__.__name__})") from None
            if not sku or not name or unit not in UNITS or price <= 0 or stock < 0 or low < 0:
                raise SystemExit(f"{path}:{i}: sku, name, a unit in {sorted(UNITS)}, price > 0 and non-negative stock are required")
            aliases = [a.strip() for a in (r.get("aliases") or "").split("|") if a.strip()]
            aliases = list(dict.fromkeys([name.lower(), *aliases]))
            if conn.execute("select 1 from sd.products where business_id = %s and sku = %s", (biz, sku)).fetchone():
                continue
            pid = conn.execute("""insert into sd.products(business_id, sku, name, category, unit, price_paise, stock_milli, low_stock_milli,
                                  aliases, description) values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) returning id""",
                               (biz, sku, name, (r.get("category") or "General").strip()[:60], unit, price, stock, low, aliases, None)).fetchone()[0]
            if stock:
                conn.execute("""insert into sd.inventory_movements(business_id, product_id, delta_milli, reason, ref)
                                values (%s, %s, %s, 'seed', 'opening stock')""", (biz, pid, stock))
            n += 1
    return n


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--id", required=True, help="lowercase id, e.g. ravi_stores")
    ap.add_argument("--name", required=True)
    ap.add_argument("--kind", required=True, choices=["kirana", "fashion"])
    ap.add_argument("--tagline", default=None)
    ap.add_argument("--owner-email", required=True)
    ap.add_argument("--owner-name", required=True)
    ap.add_argument("--staff-email", action="append", default=[])
    ap.add_argument("--catalogue")
    a = ap.parse_args(argv)
    url, pw = os.environ.get("SEED_DATABASE_URL"), os.environ.get("OWNER_PASSWORD")
    if not url or not pw or len(pw) < 12:
        print("SEED_DATABASE_URL and OWNER_PASSWORD (12+ characters) are required.", file=sys.stderr)
        return 2
    if not re.fullmatch(r"[a-z][a-z0-9_]{1,30}", a.id) or a.id in ("kirana", "wovenwhale"):
        print("--id must match [a-z][a-z0-9_]{1,30} and must not be a demo business id.", file=sys.stderr)
        return 2
    for e in [a.owner_email, *a.staff_email]:
        try:  # the same validator the API's sign-in uses, so every account created here can sign in
            from email_validator import EmailNotValidError, validate_email
            validate_email(e, check_deliverability=False)
        except ImportError:
            if not EMAIL.match(e):
                print(f"invalid e-mail: {e}", file=sys.stderr)
                return 2
        except EmailNotValidError as err:
            print(f"invalid e-mail {e}: {err}", file=sys.stderr)
            return 2
    h = bcrypt.hashpw(pw.encode(), bcrypt.gensalt(rounds=12)).decode()
    with psycopg.connect(url) as conn:
        existing = conn.execute("select demo_data from sd.businesses where id = %s", (a.id,)).fetchone()
        if existing and existing[0]:
            print(f"{a.id} exists and is a DEMO business; refusing to treat it as real.", file=sys.stderr)
            return 3
        if not existing:
            conn.execute("insert into sd.businesses(id, name, kind, tagline, demo_data) values (%s, %s, %s, %s, false)",
                         (a.id, a.name[:120], a.kind, a.tagline))
            print(f"created business {a.id} ({a.kind}, live data)")
        else:
            print(f"business {a.id} exists (live data); memberships checked")
        for email, name, role in [(a.owner_email, a.owner_name, "owner"), *[(s, s.split("@")[0], "staff") for s in a.staff_email]]:
            uid, created = _user(conn, email, name, h)
            conn.execute("""insert into sd.business_members(business_id, user_id, role) values (%s, %s, %s)
                            on conflict (business_id, user_id) do nothing""", (a.id, uid, role))
            print(f"{role}: {email} ({'new account' if created else 'existing account'})")
        if a.catalogue:
            print(f"catalogue: {_catalogue(conn, a.id, a.catalogue)} product(s) added")
        conn.commit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

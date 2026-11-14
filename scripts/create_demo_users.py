"""Create (or replace) the four demo accounts, one per role.

Usage: SEED_DATABASE_URL=... DEMO_USER_PASSWORD=... python scripts/create_demo_users.py [--org wovenwhale]
The password is read from the environment and only its bcrypt hash is stored.
--org selects the user list (default: the original demo organisation; unchanged behaviour).
"""
import argparse
import os
import sys

import bcrypt
import psycopg

USERS = [
    ("asha.rao@demo.secondseat.app", "Asha Rao (CEO)", "executive"),
    ("vikram.menon@demo.secondseat.app", "Vikram Menon (Ops Manager)", "manager"),
    ("neha.kapoor@demo.secondseat.app", "Neha Kapoor (Analyst)", "analyst"),
    ("guest.viewer@demo.secondseat.app", "Guest Viewer", "viewer"),
]
# WovenWhale (Simulated): (email, display name, role, employee id in that organisation's ss.employees)
WOVENWHALE_USERS = [
    ("ceo@wovenwhale.demo.secondseat.app", "Ritika Banerjee (CEO)", "executive", 1),
    ("ops@wovenwhale.demo.secondseat.app", "Aravind Krishnamurthy (COO)", "manager", 2),
    ("analyst@wovenwhale.demo.secondseat.app", "Lavanya Reddy (Business Analyst)", "analyst", 4),
    ("viewer@wovenwhale.demo.secondseat.app", "Guest Viewer", "viewer", None),
]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Create the demo accounts.")
    ap.add_argument("--org", choices=["default", "wovenwhale"], default="default")
    a = ap.parse_args(argv)
    url, pw = os.environ.get("SEED_DATABASE_URL"), os.environ.get("DEMO_USER_PASSWORD")
    if not url or not pw or len(pw) < 12:
        print("SEED_DATABASE_URL and DEMO_USER_PASSWORD (12+ chars) are required", file=sys.stderr)
        return 2
    h = bcrypt.hashpw(pw.encode(), bcrypt.gensalt(rounds=12)).decode()
    users = [(e, n, r, None) for e, n, r in USERS] if a.org == "default" else WOVENWHALE_USERS
    with psycopg.connect(url) as conn:
        if a.org == "wovenwhale":
            org = conn.execute("select value from ss.org_settings where key='org_name'").fetchone()
            if not org or not org[0].startswith("WovenWhale"):
                print(f"refusing: target database organisation is {org[0] if org else None!r}, not WovenWhale", file=sys.stderr)
                return 3
        for email, name, role, emp in users:
            exists = conn.execute("select 1 from ss.app_users where email=%s", (email,)).fetchone()
            if exists:
                print(f"exists: {email} ({role})")
                continue
            if emp is not None and not conn.execute("select 1 from ss.employees where id=%s", (emp,)).fetchone():
                emp = None
            conn.execute("insert into ss.app_users(email, display_name, role, employee_id, password_hash) values (%s,%s,%s,%s,%s)",
                         (email, name, role, emp, h))
            print(f"created: {email} ({role})")
    return 0


if __name__ == "__main__":
    sys.exit(main())

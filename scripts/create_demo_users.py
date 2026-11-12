"""Create (or replace) the four demo accounts, one per role.

Usage: SEED_DATABASE_URL=... DEMO_USER_PASSWORD=... python scripts/create_demo_users.py
The password is read from the environment and only its bcrypt hash is stored.
"""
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


def main() -> int:
    url, pw = os.environ.get("SEED_DATABASE_URL"), os.environ.get("DEMO_USER_PASSWORD")
    if not url or not pw or len(pw) < 12:
        print("SEED_DATABASE_URL and DEMO_USER_PASSWORD (12+ chars) are required", file=sys.stderr)
        return 2
    h = bcrypt.hashpw(pw.encode(), bcrypt.gensalt(rounds=12)).decode()
    with psycopg.connect(url) as conn:
        for email, name, role in USERS:
            exists = conn.execute("select 1 from ss.app_users where email=%s", (email,)).fetchone()
            if exists:
                print(f"exists: {email} ({role})")
                continue
            conn.execute("insert into ss.app_users(email, display_name, role, password_hash) values (%s,%s,%s,%s)", (email, name, role, h))
            print(f"created: {email} ({role})")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Set ss_api / ss_seeder passwords from a local env file, as the migration owner.

Only SCRAM verifiers are sent to the server; the plaintext stays on this machine.
Usage: MIGRATE_DATABASE_URL=... python scripts/set_role_passwords.py .secrets/local.env
"""
import os
import sys

import psycopg
from psycopg import sql

sys.path.insert(0, os.path.dirname(__file__))
from scram_verifier import verifier  # noqa: E402

env = dict(l.strip().split("=", 1) for l in open(sys.argv[1]) if "=" in l)
with psycopg.connect(os.environ["MIGRATE_DATABASE_URL"], autocommit=True) as conn:
    for role, key in (("ss_api", "SS_API_PASSWORD"), ("ss_seeder", "SS_SEEDER_PASSWORD")):
        conn.execute(sql.SQL("alter role {} password {}").format(sql.Identifier(role), sql.Literal(verifier(env[key]))))
        print(f"password set for {role}")

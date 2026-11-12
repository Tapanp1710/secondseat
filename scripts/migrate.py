"""Apply database/migrations/*.sql in order, once each.

Usage: MIGRATE_DATABASE_URL=postgresql://... python scripts/migrate.py
The URL must belong to a role that owns the `ss` schema (locally: postgres).
Applied files are tracked in ss_admin.schema_migrations with their SHA-256 so an
edited, already-applied migration is detected instead of silently skipped.
"""
import hashlib, os, pathlib, sys
import psycopg

ROOT = pathlib.Path(__file__).resolve().parents[1]
MIGRATIONS = sorted((ROOT / "database" / "migrations").glob("*.sql"))

def main() -> int:
    url = os.environ.get("MIGRATE_DATABASE_URL")
    if not url:
        print("MIGRATE_DATABASE_URL is required", file=sys.stderr); return 2
    with psycopg.connect(url, autocommit=False) as conn:
        conn.execute("create schema if not exists ss_admin")
        conn.execute("""create table if not exists ss_admin.schema_migrations (
            name text primary key, sha256 text not null, applied_at timestamptz not null default now())""")
        conn.execute("revoke all on schema ss_admin from public")
        conn.commit()
        applied = dict(conn.execute("select name, sha256 from ss_admin.schema_migrations").fetchall())
        for path in MIGRATIONS:
            sql = path.read_text(encoding="utf-8")
            digest = hashlib.sha256(sql.encode()).hexdigest()
            if path.name in applied:
                if applied[path.name] != digest:
                    print(f"!! {path.name} changed after being applied; write a new migration instead", file=sys.stderr)
                    return 1
                continue
            print(f"-> applying {path.name}")
            conn.execute(sql)
            conn.execute("insert into ss_admin.schema_migrations(name, sha256) values (%s, %s)", (path.name, digest))
            conn.commit()
    print("migrations up to date")
    return 0

if __name__ == "__main__":
    sys.exit(main())

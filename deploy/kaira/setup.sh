#!/bin/sh
# One-shot database setup for the local Kaira demo, run by the `setup` service before the API starts:
#  1. apply the numbered migrations (scripts/migrate.py; checksummed, never edits an applied migration),
#  2. set the passwords of the two application roles (SCRAM verifiers only),
#  3. create the synthetic demo accounts and seed the synthetic demo shop (both idempotent).
# Safe to run on every `docker compose up`: applied migrations and existing rows are left alone.
set -e
cd /app
: "${MIGRATE_DATABASE_URL:?MIGRATE_DATABASE_URL is required}"
: "${SS_API_PASSWORD:?SS_API_PASSWORD is required}"
: "${SS_SEEDER_PASSWORD:?SS_SEEDER_PASSWORD is required}"
: "${DEMO_USER_PASSWORD:?DEMO_USER_PASSWORD is required}"
: "${SEED_DATABASE_URL:?SEED_DATABASE_URL is required}"

echo "setup: migrations"
python scripts/migrate.py

echo "setup: application role passwords"
ROLES="$(mktemp)"
printf 'SS_API_PASSWORD=%s\nSS_SEEDER_PASSWORD=%s\n' "$SS_API_PASSWORD" "$SS_SEEDER_PASSWORD" > "$ROLES"
python scripts/set_role_passwords.py "$ROLES"
rm -f "$ROLES"

echo "setup: synthetic demo accounts and shop"
python scripts/create_demo_users.py
python scripts/seed_sunday.py --allow-remote-host "${SEED_DB_HOST:-db}"
echo "setup: done"

#!/bin/sh
# One-shot database setup for the local Kaira demo, run by the `setup` service before the API starts:
#  1. apply the numbered migrations (scripts/migrate.py; checksummed, never edits an applied migration),
#  2. set the passwords of the two application roles (SCRAM verifiers only),
#  3. create the synthetic demo accounts and seed the synthetic demo shop (both idempotent).
# Safe to run on every `docker compose up`: applied migrations and existing rows are left alone.
# KAIRA_PUBLIC_DEMO=1 (a publicly reachable demo): step 3 is skipped. No shared login is created; each visitor gets an
# isolated shop and their own login from scripts/provision_demo_visitors.py, run by the operator (docs/hackathon/
# DEPLOYMENT_RUNBOOK.md), so no password ever appears in these logs.
set -e
cd /app
: "${MIGRATE_DATABASE_URL:?MIGRATE_DATABASE_URL is required}"
: "${SS_API_PASSWORD:?SS_API_PASSWORD is required}"
: "${SS_SEEDER_PASSWORD:?SS_SEEDER_PASSWORD is required}"
if [ "${KAIRA_PUBLIC_DEMO:-0}" != "1" ]; then
  : "${DEMO_USER_PASSWORD:?DEMO_USER_PASSWORD is required}"
  : "${SEED_DATABASE_URL:?SEED_DATABASE_URL is required}"
fi

echo "setup: migrations"
python scripts/migrate.py

echo "setup: application role passwords"
ROLES="$(mktemp)"
printf 'SS_API_PASSWORD=%s\nSS_SEEDER_PASSWORD=%s\n' "$SS_API_PASSWORD" "$SS_SEEDER_PASSWORD" > "$ROLES"
python scripts/set_role_passwords.py "$ROLES"
rm -f "$ROLES"

if [ "${KAIRA_PUBLIC_DEMO:-0}" = "1" ]; then
  echo "setup: public demo mode: no shared demo logins; provision visitor shops with scripts/provision_demo_visitors.py"
  echo "setup: done"
  exit 0
fi
echo "setup: synthetic demo accounts and shop"
python scripts/create_demo_users.py
python scripts/seed_sunday.py --allow-remote-host "${SEED_DB_HOST:-db}"
echo "setup: done"

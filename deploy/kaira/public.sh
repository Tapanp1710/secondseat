#!/bin/sh
# Start the public Kaira demo container: the API on 127.0.0.1:8010 (private), then the web server on 0.0.0.0:$PORT.
# If either process exits, the container exits, so the host restarts it.
#
# Required environment (see docs/hackathon/DEPLOYMENT_RUNBOOK.md): APP_ENV=production, DATABASE_URL (ss_api role),
# JWT_SECRET, ALLOWED_ORIGINS=https://<public host>. Set by this script unless overridden: TRUSTED_PROXY_HOPS=1 (only the
# hosting edge appends X-Forwarded-For before the request reaches this container; the Next.js proxy never appends) and
# ALLOWED_HOSTS=127.0.0.1 (the only Host the API ever receives: the in-container proxy). Never set TRUSTED_PROXY_HOPS=1
# when running this image WITHOUT an edge proxy in front (then the left entry is client-chosen; use 0).
set -e
: "${DATABASE_URL:?DATABASE_URL is required}"
: "${JWT_SECRET:?JWT_SECRET is required (>= 32 characters)}"
export TRUSTED_PROXY_HOPS="${TRUSTED_PROXY_HOPS:-1}"
export ALLOWED_HOSTS="${ALLOWED_HOSTS:-127.0.0.1}"
WEB_PORT="${PORT:-3200}"

cd /app/apps/api
env -u PORT uvicorn secondseat.main:app --host 127.0.0.1 --port 8010 &
API=$!

i=0
until python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8010/api/health', timeout=2)" 2>/dev/null; do
  i=$((i + 1))
  if [ "$i" -gt 60 ] || ! kill -0 "$API" 2>/dev/null; then
    echo "public: the API did not become healthy" >&2
    exit 1
  fi
  sleep 1
done
echo "public: API healthy on 127.0.0.1:8010 (not published)"

cd /app/web
node node_modules/next/dist/bin/next start -p "$WEB_PORT" -H 0.0.0.0 &
WEB=$!
# exit as soon as either process ends
while kill -0 "$API" 2>/dev/null && kill -0 "$WEB" 2>/dev/null; do sleep 5; done
echo "public: a process exited; stopping" >&2
kill "$API" "$WEB" 2>/dev/null || true
exit 1

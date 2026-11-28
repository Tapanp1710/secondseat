#!/bin/sh
# Start the Kaira API. Without JWT_SECRET a random signing key is made for this container run (local demo: sessions end
# when the container restarts). Set JWT_SECRET (>= 32 characters) to keep sessions across restarts.
set -e
if [ -z "$JWT_SECRET" ]; then
  JWT_SECRET="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
  export JWT_SECRET
  echo "api: no JWT_SECRET given; generated a random one for this run"
fi
exec uvicorn secondseat.main:app --host 0.0.0.0 --port "${PORT:-8010}" --proxy-headers

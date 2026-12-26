#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
docker compose config --quiet
origin=$(docker compose config --format json | python3 -c "import json,sys; print(json.load(sys.stdin)[\"services\"][\"app\"][\"environment\"][\"WORKFLOW_PUBLIC_ORIGIN\"])")
docker build --target test -t workbench:test .
docker run --rm --read-only --cap-drop ALL --security-opt no-new-privileges \
    --tmpfs /tmp:rw,nosuid,size=134217728,mode=1777 workbench:test
node --check workflow_app/static/app.js
node --check workflow_app/static/login.js
for service in app; do
    container=$(docker compose ps -q "$service")
    test -n "$container"
    status=$(docker inspect --format '{{.State.Health.Status}}' "$container")
    test "$status" = healthy
    printf '%s: healthy\n' "$service"
done
curl --fail --silent --show-error --max-time 20 "$origin/api/health"
printf '\n'
for path in /api/entries /api/collections /api/export /static/app.js /assets/unknown.webp; do
    code=$(curl --silent --show-error --max-time 20 --output /dev/null --write-out '%{http_code}' "$origin$path")
    test "$code" = 401
    printf '%s: anonymous HTTP 401\n' "$path"
done
printf '%s\n' 'Container and public privacy checks passed.'

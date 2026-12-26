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
test "$(docker inspect --format '{{.State.Health.Status}}' "$(docker compose ps -q app)")" = healthy
for service in $(docker compose config --services); do
    test "$(docker inspect --format '{{.State.Status}}' "$(docker compose ps -q "$service")")" = running
    printf '%s: running\n' "$service"
done
curl --fail --silent --show-error --max-time 20 "$origin/api/health"
printf '\n'
for path in /api/entries /api/collections /api/export /static/app.js /assets/unknown.webp; do
    code=$(curl --silent --show-error --max-time 20 --output /dev/null --write-out '%{http_code}' "$origin$path")
    test "$code" = 401
    printf '%s: anonymous HTTP 401\n' "$path"
done
printf '%s\n' 'Container and public privacy checks passed.'

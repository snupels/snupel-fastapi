#!/usr/bin/env bash
set -euo pipefail

uv="$HOME/.local/bin/uv"
test "$(id -un)" = snupel
test "$PWD" = /home/snupel/snupel-fastapi
test -s .env

python3 scripts/update_oauth_env.py
"$uv" sync --frozen --no-dev
"$uv" run --no-sync --env-file .env python -m scripts.repair_alembic_heads
"$uv" run --no-sync --env-file .env alembic upgrade head

sudo -n /usr/bin/systemctl restart snupel-fastapi.service
curl -fsS --retry 12 --retry-connrefused --retry-delay 2 --max-time 5 http://127.0.0.1:8001/api/health

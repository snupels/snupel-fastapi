#!/usr/bin/env bash
set -euo pipefail

uv="$HOME/.local/bin/uv"
site=api.sportspassport.kr.conf
test -s .env
sudo test -s /etc/ssl/cloudflare/api.sportspassport.kr.pem
sudo test -s /etc/ssl/cloudflare/api.sportspassport.kr.key

python3 scripts/update_oauth_env.py
"$uv" sync --frozen --no-dev
"$uv" run --no-sync --env-file .env python -m scripts.repair_alembic_heads
"$uv" run --no-sync --env-file .env alembic upgrade head

sudo install -m 644 "deploy/nginx/$site" "/etc/nginx/sites-available/$site"
sudo ln -sfn "/etc/nginx/sites-available/$site" "/etc/nginx/sites-enabled/$site"
sudo nginx -t

sudo install -m 644 deploy/snupel-fastapi.service deploy/snupel-tourism-sync.service \
  deploy/snupel-tourism-sync.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable snupel-fastapi snupel-tourism-sync.timer
sudo systemctl restart snupel-fastapi snupel-tourism-sync.timer
curl -fsS --retry 4 --retry-connrefused --max-time 5 http://127.0.0.1:8000/api/health
sudo systemctl reload nginx

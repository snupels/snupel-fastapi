#!/usr/bin/env bash
# One-time setup for a fresh OCI Compute instance (Canonical Ubuntu 24.04, user "ubuntu").
# Run on the instance:  bash bootstrap.sh
# Afterwards, put .env in /home/ubuntu/snupel-fastapi and the Cloudflare Origin CA
# certificate in /etc/ssl/cloudflare/, then run the GitHub "Deploy" workflow.
set -euo pipefail

APP_DIR=/home/ubuntu/snupel-fastapi

sudo apt-get update
sudo env DEBIAN_FRONTEND=noninteractive apt-get install -y \
  nginx rsync python3 curl ca-certificates mysql-client iptables-persistent

# OCI Ubuntu images ship iptables rules that reject everything except SSH.
# Open HTTP/HTTPS before the default REJECT rule and keep it across reboots.
for port in 443 80; do
  if ! sudo iptables -C INPUT -p tcp -m state --state NEW --dport "$port" -j ACCEPT 2>/dev/null; then
    sudo iptables -I INPUT -p tcp -m state --state NEW --dport "$port" -j ACCEPT
  fi
done
sudo netfilter-persistent save

# uv is what the deploy workflow calls (~/.local/bin/uv).
if ! test -x "$HOME/.local/bin/uv"; then
  curl -LsSf https://astral.sh/uv/install.sh | sh
fi

mkdir -p "$APP_DIR"
chmod 700 "$APP_DIR"
sudo install -d -m 700 /etc/ssl/cloudflare

# Trust the visitor IP header only from Cloudflare's published networks.
real_ip_conf="$(mktemp)"
trap 'rm -f "$real_ip_conf"' EXIT
for version in 4 6; do
  curl -fsSL "https://www.cloudflare.com/ips-v${version}/" |
    awk 'NF { print "set_real_ip_from " $1 ";" }' >> "$real_ip_conf"
done
printf '%s\n' 'real_ip_header CF-Connecting-IP;' >> "$real_ip_conf"
sudo install -m 644 "$real_ip_conf" /etc/nginx/conf.d/cloudflare-real-ip.conf

# The Deploy workflow installs the API site after the certificate is present.
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t
sudo systemctl reload nginx

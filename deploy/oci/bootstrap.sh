#!/usr/bin/env bash
# One-time host setup for a fresh OCI Ubuntu 24.04 instance. Shared hosts use their
# administrator's existing package, firewall, and nginx setup.
# Put .env under /home/snupel/snupel-fastapi, then install the units and API site
# as an administrator before running the GitHub "Deploy" workflow.
set -euo pipefail

APP_USER=snupel
APP_DIR=/home/snupel/snupel-fastapi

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

if ! id "$APP_USER" >/dev/null 2>&1; then
  sudo useradd --create-home --user-group --shell /bin/bash "$APP_USER"
fi
if ! sudo -u "$APP_USER" test -x /home/snupel/.local/bin/uv; then
  curl -LsSf https://astral.sh/uv/install.sh | sudo -H -u "$APP_USER" sh
fi

sudo install -d -m 700 -o "$APP_USER" -g "$APP_USER" "$APP_DIR"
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

sudo nginx -t
sudo systemctl reload nginx

#!/usr/bin/env bash
set -euo pipefail

# Installs systemd service so it starts on boot
# Usage:
#   sudo ./scripts/setup_systemd.sh /absolute/path/to/config.json

if [[ ${EUID:-$(id -u)} -ne 0 ]]; then
  echo "Please run with sudo" >&2
  exit 1
fi

CONFIG_PATH="${1:-}"
if [[ -z "$CONFIG_PATH" ]]; then
  echo "Usage: sudo $0 /absolute/path/to/config.json" >&2
  exit 2
fi
if [[ ! -f "$CONFIG_PATH" ]]; then
  echo "Config file not found: $CONFIG_PATH" >&2
  exit 3
fi

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SERVICE_PATH="/etc/systemd/system/roombot.service"

cat > "$SERVICE_PATH" <<EOF
[Unit]
Description=Room occupancy Discord bot
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=$ROOT_DIR
Environment=ROOMBOT_CONFIG=$CONFIG_PATH
ExecStart=$ROOT_DIR/.venv/bin/python $ROOT_DIR/bot.py
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable --now roombot.service
systemctl status --no-pager roombot.service || true

echo "OK: systemd service installed and started"

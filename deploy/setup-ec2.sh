#!/usr/bin/env bash
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUN_USER="${USER}"
SERVICE_NAME="discord-bot"

echo "==> Installing system packages (git, python3, venv, tzdata)..."
if command -v apt-get >/dev/null 2>&1; then
  sudo apt-get update -y
  sudo apt-get install -y git python3 python3-venv python3-pip tzdata
elif command -v dnf >/dev/null 2>&1; then
  sudo dnf install -y git python3 python3-pip tzdata
else
  echo "Unsupported package manager. Install git, python3, python3-venv manually."
  exit 1
fi

echo "==> Setting up Python virtual environment in ${APP_DIR}/.venv..."
cd "${APP_DIR}"
if [ ! -d ".venv" ]; then
  python3 -m venv .venv
fi
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt

if [ ! -f "${APP_DIR}/.env" ] && [ -f "${APP_DIR}/.env.example" ]; then
  cp "${APP_DIR}/.env.example" "${APP_DIR}/.env"
  chmod 600 "${APP_DIR}/.env"
  echo "==> Created ${APP_DIR}/.env from .env.example — paste your DISCORD_TOKEN there!"
fi

echo "==> Installing systemd service (/etc/systemd/system/${SERVICE_NAME}.service)..."
sudo tee "/etc/systemd/system/${SERVICE_NAME}.service" >/dev/null <<EOF
[Unit]
Description=Discord Yap Leaderboard Bot
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=${RUN_USER}
WorkingDirectory=${APP_DIR}
ExecStart=${APP_DIR}/.venv/bin/python ${APP_DIR}/bot.py
Restart=always
RestartSec=5
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable "${SERVICE_NAME}"

if grep -q '^DISCORD_TOKEN=.\+' "${APP_DIR}/.env" 2>/dev/null; then
  sudo systemctl restart "${SERVICE_NAME}"
  echo "==> Service started! Check logs with: journalctl -u ${SERVICE_NAME} -f"
else
  echo "==> Setup complete! Add DISCORD_TOKEN to ${APP_DIR}/.env and run:"
  echo "    sudo systemctl start ${SERVICE_NAME}"
fi


#!/usr/bin/env bash
# One-time server setup for Recomp Coach on a Debian/Ubuntu VM (e.g. Google Cloud e2-micro).
# Run from the bot folder:   bash deploy/setup.sh
set -euo pipefail
cd "$(dirname "$0")/.."
BOT_DIR="$(pwd)"
BOT_USER="$(whoami)"

echo "==> Installing Python tools"
sudo apt-get update -y
sudo apt-get install -y python3 python3-venv python3-pip unzip

if [ "$(swapon --show | wc -l)" -eq 0 ]; then
  echo "==> Adding 1 GB swap (the e2-micro has only 1 GB RAM)"
  sudo fallocate -l 1G /swapfile
  sudo chmod 600 /swapfile
  sudo mkswap /swapfile
  sudo swapon /swapfile
  echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi

echo "==> Fixing Windows line endings in .env (if any)"
[ -f .env ] && sed -i 's/\r$//' .env || { echo "!! .env is missing — upload it and run this again"; exit 1; }

echo "==> Creating virtual environment and installing packages (takes a few minutes)"
rm -rf .venv
python3 -m venv .venv
.venv/bin/pip install --upgrade pip -q
.venv/bin/pip install -r requirements.txt -q

echo "==> Installing the background service"
sudo tee /etc/systemd/system/recomp-bot.service >/dev/null <<UNIT
[Unit]
Description=Recomp Coach Telegram bot
After=network-online.target
Wants=network-online.target

[Service]
User=${BOT_USER}
WorkingDirectory=${BOT_DIR}
ExecStart=${BOT_DIR}/.venv/bin/python bot.py
Restart=always
RestartSec=10
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
UNIT

sudo systemctl daemon-reload
sudo systemctl enable --now recomp-bot
sleep 5
sudo systemctl --no-pager status recomp-bot | head -15
echo
echo "✅ Done. The bot now runs 24/7 and restarts by itself after crashes or reboots."
echo "   Live logs:  journalctl -u recomp-bot -f      Restart:  sudo systemctl restart recomp-bot"

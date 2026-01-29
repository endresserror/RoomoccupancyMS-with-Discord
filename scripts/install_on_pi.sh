#!/usr/bin/env bash
set -euo pipefail

# Installs OS + Python deps and creates venv
# Usage: ./scripts/install_on_pi.sh

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

sudo apt update
sudo apt install -y python3 python3-venv python3-pip libusb-1.0-0

python3 -m venv .venv
# shellcheck disable=SC1091
. .venv/bin/activate

pip install -U pip
pip install -r requirements.txt

echo "OK: deps installed"

#!/usr/bin/env bash
# Run from the extracted Linux package as the regular Ubuntu VM user.
set -euo pipefail
cd "$(dirname "$0")/.."
test -s frontend/dist/index.html || { echo "Build the full frontend first."; exit 1; }
test -s backend/app/cloud_check.py
if [ "$(id -u)" = 0 ]; then echo "Run as your regular user with sudo access."; exit 1; fi
if [ -e /opt/firmscope ]; then
  echo "Existing installation found. Use the update instructions in deploy/README.md."
  exit 1
fi
sudo apt-get update
sudo apt-get install -y python3-venv
sudo install -d -m 755 /opt/firmscope/{backend,frontend}
sudo cp -R backend/{app,alembic,alembic.ini,requirements.txt} /opt/firmscope/backend/
sudo cp -R config /opt/firmscope/
sudo cp -R frontend/dist /opt/firmscope/frontend/
sudo chmod -R a+rX /opt/firmscope
sudo python3 -m venv /opt/firmscope/.venv
sudo /opt/firmscope/.venv/bin/python -m pip install -r /opt/firmscope/backend/requirements.txt
sudo install -m 644 deploy/firmscope.service /etc/systemd/system/firmscope.service
sudo install -m 644 deploy/firmscope-data.service /etc/systemd/system/firmscope-data.service
if ! sudo test -e /etc/firmscope.env; then
  sudo install -m 600 /dev/null /etc/firmscope.env
  python3 - <<'PY' | sudo tee /etc/firmscope.env >/dev/null
import secrets
print('SEC_USER_AGENT=""')
print("FIRMSCOPE_PASSWORD=" + secrets.token_urlsafe(32))
for name in ["ANTHROPIC_API_KEY", "ALPHAVANTAGE_API_KEY", "FMP_API_KEY", "FRED_API_KEY"]:
    print(name + "=")
PY
fi
sudo systemctl daemon-reload
echo "Edit /etc/firmscope.env privately, then follow deploy/README.md to start FirmScope."

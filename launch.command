#!/bin/zsh
set -euo pipefail

SCRIPT_DIR=${0:A:h}
cd "$SCRIPT_DIR"

if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3.11 or newer is required. Install Python, then run this file again."
  read -k 1 "?Press any key to close..."
  exit 1
fi

if ! python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)'; then
  echo "Python 3.11 or newer is required. Update Python, then run this file again."
  read -k 1 "?Press any key to close..."
  exit 1
fi

if [[ ! -x .venv/bin/python ]]; then
  echo "Creating the local Lumos environment..."
  python3 -m venv .venv
elif ! .venv/bin/python -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)'; then
  echo "Recreating the local Lumos environment with Python 3.11 or newer..."
  python3 -m venv --clear .venv
fi

needs_install=false
if ! .venv/bin/python -m pip --version >/dev/null 2>&1; then
  echo "Restoring pip in the local Lumos environment..."
  .venv/bin/python -m ensurepip --upgrade
  needs_install=true
fi

if [[ "$needs_install" == true ]] || [[ ! -f .venv/.requirements.snapshot ]] || ! cmp -s requirements.txt .venv/.requirements.snapshot; then
  echo "Installing or updating Lumos dependencies..."
  .venv/bin/python -m pip install --upgrade pip
  .venv/bin/python -m pip install -r requirements.txt
  cp requirements.txt .venv/.requirements.snapshot
fi

if [[ ! -f .env ]]; then
  cp .env.example .env
fi

.venv/bin/python scripts/bootstrap_demo_data.py

echo "Starting KOL Workbench at http://localhost:8501"
exec .venv/bin/python -m streamlit run influencer_marketing_system/app.py \
  --server.address 127.0.0.1 \
  --server.headless false

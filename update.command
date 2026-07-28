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

echo "Checking GitHub for KOL Workbench updates..."
if ! python3 scripts/update_workbench.py; then
  echo "No files were overwritten. Resolve the message above, then try again."
  read -k 1 "?Press any key to close..."
  exit 1
fi

echo "Update complete. Starting KOL Workbench..."
exec "$SCRIPT_DIR/launch.command"

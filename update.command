#!/bin/zsh
set -euo pipefail

SCRIPT_DIR=${0:A:h}
cd "$SCRIPT_DIR"

if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3.11 or newer is required. Install Python, then run this file again."
  read -k 1 "?Press any key to close..."
  exit 1
fi

echo "Checking GitHub for Lumos KOL Workbench updates..."
if ! python3 scripts/update_workbench.py; then
  echo "No files were overwritten. Resolve the message above, then try again."
  read -k 1 "?Press any key to close..."
  exit 1
fi

echo "Update complete. Starting Lumos KOL Workbench..."
exec "$SCRIPT_DIR/launch.command"

#!/bin/zsh
set -euo pipefail

SCRIPT_DIR=${0:A:h}
cd "$SCRIPT_DIR"

# Compatibility entrypoint: launch.command now handles setup, repair, and loopback binding.
exec "$SCRIPT_DIR/launch.command"

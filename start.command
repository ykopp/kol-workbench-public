#!/bin/zsh
set -euo pipefail

SCRIPT_DIR=${0:A:h}
cd "$SCRIPT_DIR"

if [[ ! -x .venv/bin/python ]]; then
  echo "尚未安装环境，先运行 bootstrap.command。"
  read -k 1 "?按任意键关闭..."
  exit 1
fi

exec .venv/bin/python -m streamlit run influencer_marketing_system/app.py

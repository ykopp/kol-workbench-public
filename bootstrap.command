#!/bin/zsh
set -euo pipefail

SCRIPT_DIR=${0:A:h}
cd "$SCRIPT_DIR"

python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt
cp requirements.txt .venv/.requirements.snapshot

if [[ ! -f .env ]]; then
  cp .env.example .env
fi

.venv/bin/python scripts/bootstrap_demo_data.py

echo ""
echo "安装完成。演示数据均为虚构内容；以后双击 launch.command 或 start.command 启动。"
read -k 1 "?按任意键关闭..."

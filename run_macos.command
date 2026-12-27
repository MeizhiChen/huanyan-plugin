#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

VENV_DIR=".venv_macos"
if [ -x "$VENV_DIR/bin/python" ]; then
  exec "$VENV_DIR/bin/python" huanyan_desktop.py
fi

if ! command -v python3 >/dev/null 2>&1; then
  echo "[错误] 未检测到 python3，请先安装 Python 3.10+。"
  exit 1
fi

if ! python3 -c "import pystray, PIL" >/dev/null 2>&1; then
  echo "[提示] 首次启动，正在准备虚拟环境与菜单栏依赖..."
  python3 -m venv "$VENV_DIR"
  "$VENV_DIR/bin/python" -m pip install --upgrade pip >/dev/null
  "$VENV_DIR/bin/python" -m pip install -r requirements.txt
  exec "$VENV_DIR/bin/python" huanyan_desktop.py
fi

exec python3 huanyan_desktop.py

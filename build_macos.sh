#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

echo "========================================"
echo "  焕眼小插件 - macOS (.app) 一键打包脚本"
echo "========================================"
echo

if ! command -v python3 >/dev/null 2>&1; then
  echo "[错误] 未检测到 python3，请先安装 Python 3.10+（推荐从 python.org 下载官方安装包，自带完整 Tk）。"
  exit 1
fi

if ! python3 -c "import tkinter" >/dev/null 2>&1; then
  echo "[错误] 当前 python3 缺少 tkinter 组件。"
  echo "      若使用 Homebrew Python，请执行：brew install python-tk"
  echo "      或直接安装 python.org 官方 macOS Python 安装包。"
  exit 1
fi

# 使用本地虚拟环境，规避 macOS Homebrew Python 的 PEP 668 限制
VENV_DIR=".venv_macos"
if [ ! -d "$VENV_DIR" ]; then
  echo "[提示] 正在创建独立虚拟环境 $VENV_DIR ..."
  python3 -m venv "$VENV_DIR"
fi

# shellcheck disable=SC1091
source "$VENV_DIR/bin/activate"

echo "[提示] 正在安装 macOS 菜单栏依赖与 PyInstaller..."
python -m pip install --upgrade pip >/dev/null
python -m pip install --upgrade -r requirements.txt pyinstaller

# 使用 macOS 内置 sips + iconutil 将 huanyan_icon.png 转为多尺寸 .icns 图标
if [ -f "huanyan_icon.png" ] && command -v sips >/dev/null 2>&1 && command -v iconutil >/dev/null 2>&1; then
  echo "[提示] 正在生成 macOS .icns 应用图标..."
  ICONSET_DIR="huanyan_icon.iconset"
  rm -rf "$ICONSET_DIR"
  mkdir -p "$ICONSET_DIR"
  for sz in 16 32 64 128 256 512; do
    sips -z "$sz" "$sz" "huanyan_icon.png" --out "$ICONSET_DIR/icon_${sz}x${sz}.png" >/dev/null
  done
  cp "$ICONSET_DIR/icon_32x32.png" "$ICONSET_DIR/icon_16x16@2x.png"
  cp "$ICONSET_DIR/icon_64x64.png" "$ICONSET_DIR/icon_32x32@2x.png"
  cp "$ICONSET_DIR/icon_256x256.png" "$ICONSET_DIR/icon_128x128@2x.png"
  cp "$ICONSET_DIR/icon_512x512.png" "$ICONSET_DIR/icon_256x256@2x.png"
  cp "huanyan_icon.png" "$ICONSET_DIR/icon_512x512@2x.png"
  iconutil -c icns "$ICONSET_DIR" -o "huanyan_icon.icns"
  rm -rf "$ICONSET_DIR"
fi

echo "[提示] 开始打包原生 macOS 应用..."
python -m PyInstaller --clean --noconfirm huanyan_plugin_macos.spec

echo
echo "[完成] macOS 应用已生成："
echo "  $(pwd)/dist/焕眼小插件.app"
echo
echo "可直接双击打开，或拖入「应用程序（Applications）」文件夹使用。"

#!/usr/bin/env bash
# Milky弹幕姬 - 打包脚本（macOS / Linux）
set -e
cd "$(dirname "$0")"

echo "==> 安装依赖 / Installing dependencies"
python3 -m pip install -r requirements.txt
python3 -m pip install pyinstaller

echo "==> 生成图标 / Generating icon"
python3 tools/make_icon.py

echo "==> 打包 / Building"
python3 -m PyInstaller --noconfirm --clean milky_danmaku.spec

echo "==> 完成 / Done: dist/MilkyDanmaku/"

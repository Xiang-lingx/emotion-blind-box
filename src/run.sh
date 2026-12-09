#!/usr/bin/env bash
# 情绪盲盒 · 一键启动（macOS / Linux）
set -e
cd "$(dirname "$0")"

echo "============================================================"
echo "  情绪盲盒 · Emotion Blind Box"
echo "============================================================"

PY=python3
command -v $PY >/dev/null 2>&1 || PY=python
if ! command -v $PY >/dev/null 2>&1; then
  echo "[错误] 没有找到 python3，请先安装 Python 3.9 或更高版本。"
  exit 1
fi

echo "  正在启动服务：http://127.0.0.1:8000"
echo "  按 Ctrl+C 停止"
echo
exec $PY server.py

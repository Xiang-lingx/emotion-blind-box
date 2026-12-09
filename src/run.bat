@echo off
chcp 65001 >nul
title 情绪盲盒 · Emotion Blind Box
cd /d "%~dp0"

echo ============================================================
echo   情绪盲盒 · Emotion Blind Box
echo ============================================================
echo.

where python >nul 2>nul
if errorlevel 1 (
  echo [错误] 没有找到 python，请先安装 Python 3.9 或更高版本。
  echo 下载地址：https://www.python.org/downloads/
  pause
  exit /b 1
)

echo   正在启动服务，浏览器将自动打开...
echo   按 Ctrl+C 停止
echo.

start "" http://127.0.0.1:8000
python server.py
pause

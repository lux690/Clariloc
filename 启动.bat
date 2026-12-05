@echo off
chcp 936 >nul
cd /d "%~dp0"
title 大白话说明助手

powershell -NoProfile -Command "$c=Get-NetTCPConnection -LocalPort 8713 -State Listen -ErrorAction SilentlyContinue; if($c){exit 1}else{exit 0}" >nul 2>&1
if errorlevel 1 (
  echo.
  echo   8713 端口已经有程序在跑了，不用重复启动。
  echo   直接用浏览器打开：http://127.0.0.1:8713
  echo.
  pause
  exit /b
)

start "" powershell -NoProfile -WindowStyle Hidden -Command "Start-Sleep -Seconds 3; Start-Process 'http://127.0.0.1:8713'"

echo.
echo   大白话说明助手 正在启动
echo   浏览器会在 3 秒后自动打开 http://127.0.0.1:8713
echo.
echo   要关闭程序：在这个窗口按 Ctrl+C，然后关掉窗口
echo   ------------------------------------------
echo.

".venv\Scripts\python.exe" service.py

echo.
echo   程序已停止。按任意键关掉这个窗口。
pause >nul

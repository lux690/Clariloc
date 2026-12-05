@echo off
chcp 936 >nul
title 关闭大白话说明助手

set FOUND=0
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":8713" ^| findstr "LISTENING"') do (
  set FOUND=1
  echo 正在关闭 PID %%a ...
  taskkill /PID %%a /T /F >nul 2>&1
)

if "%FOUND%"=="0" (
  echo 8713 端口上没有程序在跑，本来就是关着的。
) else (
  echo 已关闭。
)
ping -n 3 127.0.0.1 >nul

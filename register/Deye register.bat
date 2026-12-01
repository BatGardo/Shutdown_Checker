@echo off
chcp 65001 >nul
title Deye registration for Shutdown_Checker
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0deye_register.ps1"
echo.
pause

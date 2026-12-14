@echo off
setlocal
title Iniciar Puente Xbox Wireless Headset 2024
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\Manage-XboxHeadsetBridge.ps1" -Action Start
echo.
pause

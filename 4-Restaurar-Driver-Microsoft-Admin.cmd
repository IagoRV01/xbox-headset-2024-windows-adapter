@echo off
setlocal
title Restaurar Driver Original Microsoft (mt7612US)
net session >nul 2>&1
if %errorlevel% neq 0 (
    echo Solicitando permisos de Administrador...
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)
echo Restaurando el controlador original de Microsoft y eliminando autoarranque...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\Manage-XboxHeadsetBridge.ps1" -Action Restore
echo.
pause

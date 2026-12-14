@echo off
setlocal
title Instalar Puente Xbox Wireless Headset 2024 (Reversible)
net session >nul 2>&1
if %errorlevel% neq 0 (
    echo Solicitando permisos de Administrador...
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)
echo ========================================================================
echo  Instalacion 100%% REVERSIBLE - Xbox Wireless Headset 2024 + Adaptador
echo ========================================================================
echo  - Hace copia de seguridad del driver original de Microsoft (mt7612US)
echo  - Instala usbip-win2 firmado (sin desactivar Secure Boot)
echo  - Extrae localmente el firmware RAM oficial (nunca flashea flash)
echo  - Enlaza el adaptador USB a WinUSB
echo ========================================================================
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\Manage-XboxHeadsetBridge.ps1" -Action Setup
if %errorlevel% neq 0 (
    echo.
    echo [ERROR] La instalacion fallo. Revisa el mensaje anterior.
    pause
    exit /b 1
)
echo.
set /p AUTOSTART="Deseas que el puente arranque automaticamente al iniciar sesion en Windows? (S/N): "
if /I "%AUTOSTART%"=="S" (
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\Manage-XboxHeadsetBridge.ps1" -Action InstallAutoStart
)
echo.
echo Instalacion completada.
echo Si Windows lo indico, desconecta y vuelve a conectar el adaptador USB (5 s)
echo y despues ejecuta "2-Iniciar-Puente.cmd".
echo.
pause

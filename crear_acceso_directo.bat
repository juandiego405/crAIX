@echo off
chcp 65001 >nul
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "scripts\crear_acceso_directo.ps1"
if errorlevel 1 (
    echo [ERROR] No se pudo crear el acceso directo.
) else (
    echo.
    echo Listo: busque el icono crAIX en el Escritorio o escriba "crAIX" en el menu Inicio.
)
pause

@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
title crAIX - servidor con consola (cierre esta ventana para apagar crAIX)

if not exist ".venv\Scripts\python.exe" (
    powershell -NoProfile -Command "Add-Type -AssemblyName PresentationFramework; [System.Windows.MessageBox]::Show('crAIX aun no esta instalado en este equipo.' + [Environment]::NewLine + 'Ejecute instalar.bat en la carpeta de crAIX.', 'crAIX', 'OK', 'Warning')" >nul
    exit /b 1
)

set "PYTHONPATH=%~dp0src"
echo crAIX esta corriendo y se abrio en su navegador (modo con consola, para ver mensajes).
echo El acceso directo normal abre crAIX sin esta ventana.
echo Para apagar crAIX, cierre esta ventana.
echo.
".venv\Scripts\python.exe" -m craix %*
if errorlevel 1 (
    powershell -NoProfile -Command "Add-Type -AssemblyName PresentationFramework; [System.Windows.MessageBox]::Show('crAIX no pudo iniciar.' + [Environment]::NewLine + 'Abra la ventana de crAIX en la barra de tareas para ver el detalle.', 'crAIX', 'OK', 'Error')" >nul
    pause
)

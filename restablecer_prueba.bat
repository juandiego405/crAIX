@echo off
chcp 65001 >nul
cd /d "%~dp0"
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" scripts\restablecer_prueba.py
) else (
    start "" pyw -3 scripts\restablecer_prueba.py
)

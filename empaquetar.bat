@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
title crAIX - Empaquetar para entregar

rem El empaquetado se hace FUERA de OneDrive: son 4-5 GB que OneDrive intentaria sincronizar mientras se escriben.
if not defined DIST set "DIST=%USERPROFILE%\crAIX_entrega"
set "WORK=%LOCALAPPDATA%\crAIX_build"
rem Version de SpeciesNet que se entrega: debe coincidir con species.model_dir de config\settings.yaml
set "SPECIESNET=v4.0.3a"

echo ==========================================================
echo   crAIX - Genera el programa para entregar (sin codigo)
echo   Resultado en: %DIST%
echo ==========================================================
echo.

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] Primero ejecute instalar.bat
    pause & exit /b 1
)
if not exist "models\md_v5a.0.0.pt" (
    echo [ERROR] Falta el modelo models\md_v5a.0.0.pt
    pause & exit /b 1
)
if not exist "models\speciesnet\%SPECIESNET%\info.json" (
    echo [ERROR] Falta SpeciesNet en models\speciesnet\%SPECIESNET%
    pause & exit /b 1
)
findstr /c:"models/speciesnet/%SPECIESNET%" "config\settings.yaml" >nul
if not "%errorlevel%"=="0" (
    echo [ERROR] config\settings.yaml no usa SpeciesNet %SPECIESNET%. Ajuste SPECIESNET en este archivo.
    pause & exit /b 1
)

echo [1/5] Preparando herramientas de empaquetado...
".venv\Scripts\python.exe" -m pip install --quiet pyinstaller platformdirs jaraco.text jaraco.functools jaraco.context
if not "%errorlevel%"=="0" ( echo [ERROR] No se pudo instalar PyInstaller. & pause & exit /b 1 )

echo [2/5] Limpiando empaquetados anteriores...
if exist "%DIST%\crAIX" rmdir /s /q "%DIST%\crAIX"
if exist "%DIST%\instalador" rmdir /s /q "%DIST%\instalador"
if exist "%WORK%" rmdir /s /q "%WORK%"
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist

echo [3/5] Empaquetando (tarda 10-20 minutos; PyTorch con CUDA pesa varios GB)...
echo       El detalle queda en empaquetado.log
".venv\Scripts\python.exe" packaging\build.py "%DIST%" "%WORK%"
if not exist "%DIST%\crAIX\crAIX.exe" (
    echo.
    echo [ERROR] No se creo crAIX.exe. Envie el archivo empaquetado.log para revisarlo.
    pause & exit /b 1
)

echo [4/5] Copiando configuracion, modelos e instrucciones junto al programa...
mkdir "%DIST%\crAIX\config" 2>nul
mkdir "%DIST%\crAIX\models" 2>nul
rem Configuracion del equipo. NO se copia config\campanas.json: es el registro de campanas de ESTE equipo
rem (rutas de carpetas que en otro PC no existen).
for %%F in (settings.yaml nombres_locales.csv especies_agregadas.csv catalogos.json linea_base_manual.json rasgos_confusos.yaml) do (
    if exist "config\%%F" copy /y "config\%%F" "%DIST%\crAIX\config\" >nul
)
rem Plantilla oficial del SiB ya cargada y lista MADS descargada (para no tener que volver a cargarlas)
if exist "config\plantillas_sib" xcopy /e /i /y /q "config\plantillas_sib" "%DIST%\crAIX\config\plantillas_sib" >nul
if exist "config\fuentes" xcopy /e /i /y /q "config\fuentes" "%DIST%\crAIX\config\fuentes" >nul
copy /y "models\md_v5a.0.0.pt" "%DIST%\crAIX\models\" >nul
rem Solo la version de SpeciesNet en uso (las anteriores quedan en este equipo para volver atras)
xcopy /e /i /y /q "models\speciesnet\%SPECIESNET%" "%DIST%\crAIX\models\speciesnet\%SPECIESNET%" >nul
copy /y "packaging\LEEME.txt" "%DIST%\crAIX\" >nul
copy /y "LICENSE" "%DIST%\crAIX\LICENSE.txt" >nul
if not exist "%DIST%\crAIX\models\speciesnet\%SPECIESNET%\info.json" (
    echo [ERROR] No se copio SpeciesNet. & pause & exit /b 1
)

echo [5/5] Verificando que el programa empaquetado funcione (modelos, selector de carpetas, mapas, videos)...
"%DIST%\crAIX\crAIX.exe" --verificar > "%TEMP%\craix_verificar.txt" 2>&1
set "VERIF=%errorlevel%"
type "%TEMP%\craix_verificar.txt" >> empaquetado.log
findstr /b /l /c:"[OK]" /c:"[ERROR]" /c:"[AVISO]" "%TEMP%\craix_verificar.txt"
if not "%VERIF%"=="0" (
    echo.
    echo [ERROR] El programa empaquetado no paso la verificacion. No lo entregue todavia.
    echo         Envie el archivo empaquetado.log para revisarlo.
    pause & exit /b 1
)
echo       [OK] El programa empaquetado paso todas las pruebas.

echo.
set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if exist "%ISCC%" (
    echo Creando instalador con Inno Setup ^(puede tardar varios minutos^)...
    "%ISCC%" /Q "/DDistDir=%DIST%" "packaging\crAIX_setup.iss"
    if not "%errorlevel%"=="0" ( echo [AVISO] No se pudo crear el instalador; la carpeta del programa igual sirve. )
) else (
    echo [AVISO] Inno Setup no esta instalado: no se crea crAIX_Setup.exe.
    echo         Puede entregar la carpeta %DIST%\crAIX completa, o instalar Inno Setup 6
    echo         ^(https://jrsoftware.org/isinfo.php^) y volver a ejecutar este archivo.
)

echo.
echo ==========================================================
echo   Listo.
echo   - Programa:    %DIST%\crAIX\   ^(entregar la carpeta completa^)
if exist "%DIST%\instalador" echo   - Instalador:  %DIST%\instalador\   ^(entregar todos los archivos^)
echo ==========================================================
explorer "%DIST%"
pause

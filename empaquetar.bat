@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
title crAIX - Empaquetar para entregar

rem El empaquetado se hace FUERA de OneDrive: son 4-5 GB que OneDrive intentaria sincronizar mientras se escriben.
for /f "tokens=2 delims== " %%V in ('findstr /b /c:"version = " pyproject.toml') do set "VER=%%~V"
set "DIST=%USERPROFILE%\crAIX_entrega_%VER%"
rem Otra carpeta de salida: definir CRAIX_DIST antes de ejecutar este archivo.
if defined CRAIX_DIST set "DIST=%CRAIX_DIST%"
for %%I in ("%DIST%") do set "DIST=%%~fI"
if exist "%DIST%\crAIX\src\craix" (
    echo [ERROR] %DIST%\crAIX es la carpeta del proyecto, no una entrega. No se borra nada.
    exit /b 1
)
if exist "%DIST%\crAIX" if not exist "%DIST%\crAIX\crAIX.exe" (
    echo [ERROR] %DIST%\crAIX no es una entrega de crAIX. No se borra nada.
    exit /b 1
)
rem Se arma y se prueba aqui; solo si pasa reemplaza a la entrega anterior.
set "STAGE=%DIST%\en_preparacion"
if exist "%STAGE%" if not exist "%STAGE%\crAIX_empaquetado.txt" (
    echo [ERROR] %STAGE% no la creo este programa. No se borra nada.
    exit /b 1
)
set "WORK=%LOCALAPPDATA%\crAIX_build"
rem Version de SpeciesNet que se entrega: debe coincidir con species.model_dir de config\settings.yaml
set "SPECIESNET=v4.0.3a"
if not "%CRAIX_LIGERO%"=="1" (
    if not exist "models\comportamiento\Qwen3.5-4B-Q4_K_M.gguf" (
        echo [ERROR] Falta el modelo de comportamiento. Abra crAIX, Resumen, Analizar comportamiento, y descarguelo una vez en este equipo.
        exit /b 1
    )
    if not exist "models\whisper\turbo\model.bin" if not exist "models\whisper\small\model.bin" (
        echo [ERROR] Falta el modelo de dictado. Abra crAIX, INGA, pulse el microfono, y descarguelo una vez en este equipo.
        exit /b 1
    )
)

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
if exist "%STAGE%" rmdir /s /q "%STAGE%"
mkdir "%STAGE%"
echo Carpeta temporal de empaquetar.bat: se puede borrar.> "%STAGE%\crAIX_empaquetado.txt"
if exist "%WORK%" rmdir /s /q "%WORK%"
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist

echo [3/5] Empaquetando (tarda 10-20 minutos; PyTorch con CUDA pesa varios GB)...
echo       El detalle queda en empaquetado.log
".venv\Scripts\python.exe" packaging\build.py "%STAGE%" "%WORK%"
if not exist "%STAGE%\crAIX\crAIX.exe" (
    echo.
    echo [ERROR] No se creo crAIX.exe. Envie el archivo empaquetado.log para revisarlo.
    pause & exit /b 1
)

echo [4/5] Copiando configuracion, modelos e instrucciones junto al programa...
mkdir "%STAGE%\crAIX\config" 2>nul
mkdir "%STAGE%\crAIX\models" 2>nul
rem Configuracion del equipo. NO se copia config\campanas.json: es el registro de campanas de ESTE equipo
rem (rutas de carpetas que en otro PC no existen).
for %%F in (settings.yaml nombres_locales.csv especies_agregadas.csv catalogos.json linea_base_manual.json rasgos_confusos.yaml) do (
    if exist "config\%%F" copy /y "config\%%F" "%STAGE%\crAIX\config\" >nul
)
rem Plantilla oficial del SiB ya cargada y lista MADS descargada (para no tener que volver a cargarlas)
if exist "config\plantillas_sib" xcopy /e /i /y /q "config\plantillas_sib" "%STAGE%\crAIX\config\plantillas_sib" >nul
if exist "config\fuentes" xcopy /e /i /y /q "config\fuentes" "%STAGE%\crAIX\config\fuentes" >nul
copy /y "models\md_v5a.0.0.pt" "%STAGE%\crAIX\models\" >nul
rem Solo la version de SpeciesNet en uso (las anteriores quedan en este equipo para volver atras)
xcopy /e /i /y /q "models\speciesnet\%SPECIESNET%" "%STAGE%\crAIX\models\speciesnet\%SPECIESNET%" >nul
rem La entrega lleva todos los modelos: quien la recibe abre y usa, sin descargar nada. Sin estos dos (unos 5 GB menos): set CRAIX_LIGERO=1.
if not "%CRAIX_LIGERO%"=="1" (
    for %%M in (comportamiento whisper) do (
        if exist "models\%%M" ( xcopy /e /i /y /q "models\%%M" "%STAGE%\crAIX\models\%%M" >nul )
    )
    del /q "%STAGE%\crAIX\models\comportamiento\motor.log" 2>nul
)
copy /y "packaging\LEEME.txt" "%STAGE%\crAIX\" >nul
copy /y "LICENSE" "%STAGE%\crAIX\LICENSE.txt" >nul
if not exist "%STAGE%\crAIX\models\speciesnet\%SPECIESNET%\info.json" (
    echo [ERROR] No se copio SpeciesNet. & pause & exit /b 1
)

echo [5/5] Verificando que el programa empaquetado funcione (modelos, selector de carpetas, mapas, videos)...
"%STAGE%\crAIX\crAIX.exe" --verificar > "%TEMP%\craix_verificar.txt" 2>&1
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

if exist "%DIST%\crAIX" rmdir /s /q "%DIST%\crAIX"
move "%STAGE%\crAIX" "%DIST%\crAIX" >nul
if not exist "%DIST%\crAIX\crAIX.exe" (
    echo [ERROR] No se pudo pasar a %DIST%\crAIX ^(esta abierto?^). El programa nuevo quedo en %STAGE%\crAIX
    pause & exit /b 1
)
rmdir /s /q "%STAGE%"
if exist "%DIST%\instalador" del /q "%DIST%\instalador\crAIX_Setup*"

echo.
set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if exist "%ISCC%" (
    echo Creando instalador con Inno Setup ^(puede tardar varios minutos^)...
    "%ISCC%" /Q "/DDistDir=%DIST%" "packaging\crAIX_setup.iss"
    if errorlevel 1 ( echo [AVISO] No se pudo crear el instalador; la carpeta del programa igual sirve. )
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

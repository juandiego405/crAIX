@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
title crAIX - Instalacion

echo ============================================
echo   crAIX - Instalacion del entorno (una vez)
echo ============================================
echo.

if exist ".venv\Scripts\python.exe" (
    echo [OK] Ya existe el entorno .venv
    goto deps
)

echo Creando entorno virtual con Python 3.10...
py -3.10 -m venv .venv 2>nul
if not exist ".venv\Scripts\python.exe" py -3 -m venv .venv 2>nul
if not exist ".venv\Scripts\python.exe" python -m venv .venv
if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] No se encontro Python. Instale Python 3.10 desde python.org y vuelva a intentar.
    pause
    exit /b 1
)

:deps
echo.
echo Instalando dependencias (la primera vez puede tardar varios minutos: PyTorch pesa ~3 GB)...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
    echo [ERROR] Fallo la instalacion de dependencias. Revise la conexion a internet o el proxy.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -m pip install -e . --no-deps

echo.
if not exist "models\md_v5a.0.0.pt" (
    echo [AVISO] Falta el modelo: copie md_v5a.0.0.pt en la carpeta models\
) else (
    echo [OK] Modelo MegaDetector encontrado.
)
if not exist "models\speciesnet\v4.0.3a\info.json" (
    echo [AVISO] Falta el modelo de SpeciesNet ^(Etapa 3^): copie la carpeta en models\speciesnet\v4.0.3a
) else (
    echo [OK] Modelo SpeciesNet encontrado.
)
".venv\Scripts\python.exe" -c "import torch; print('[OK] GPU:', torch.cuda.get_device_name(0)) if torch.cuda.is_available() else print('[AVISO] Sin GPU: crAIX funcionara en CPU (mas lento).')"

echo.
echo Creando accesos directos...
powershell -NoProfile -ExecutionPolicy Bypass -File "scripts\crear_acceso_directo.ps1"

echo.
if "%CRAIX_LIGERO%"=="1" (
    echo [AVISO] Sin el modelo de comportamiento, porque CRAIX_LIGERO=1. Se puede descargar despues en Resumen, Analizar comportamiento.
    goto fin
)
echo Instalando el modelo que analiza el comportamiento en videos ^(Qwen3.5 4B, 3,4 GB, una sola vez^)...
echo crAIX ya se puede abrir con su icono mientras termina. Si se corta, ejecute instalar.bat otra vez: sigue donde iba.
".venv\Scripts\python.exe" -m craix.comportamiento
if errorlevel 1 echo [AVISO] Lo demas de crAIX funciona igual. Para intentarlo de nuevo: instalar.bat, o Resumen, Analizar comportamiento.

:fin

echo.
echo ============================================
echo   Instalacion terminada.
echo   Abra crAIX con el icono del Escritorio o
echo   escribiendo "crAIX" en el menu Inicio.
echo ============================================
pause

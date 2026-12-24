# -*- mode: python ; coding: utf-8 -*-
"""
Receta de PyInstaller para crAIX (modo carpeta: arranca rapido, no se descomprime en cada uso).

Uso (desde la raiz del proyecto, con el entorno .venv activo):
    pyinstaller packaging/crAIX.spec --noconfirm

Resultado: dist/crAIX/crAIX.exe + dist/crAIX/_internal/ (Python, PyTorch, MegaDetector, interfaz).
empaquetar.bat copia ademas config/ y models/ junto al .exe para que se puedan editar sin reempaquetar.
No se incluye el codigo fuente (.py): solo bytecode dentro del ejecutable.
"""

import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_submodules

sys.setrecursionlimit(max(sys.getrecursionlimit(), 5000))

ROOT = Path(SPECPATH).resolve().parent          # noqa: F821 (SPECPATH lo define PyInstaller)
SRC = ROOT / "src"

datas = [(str(SRC / "craix" / "api" / "static"), "craix/api/static"),   # interfaz web
         (str(SRC / "craix" / "species" / "paises.json"), "craix/species"),   # paises para la geocerca
         (str(SRC / "craix" / "ecology" / "data"), "craix/ecology/data")]     # municipios DIVIPOLA (Analitica)
binaries = []
hiddenimports = (
    collect_submodules("craix")
    + collect_submodules("uvicorn")              # uvicorn carga protocolos y bucles de forma dinamica
    + ["multipart", "pytest"]
    # pkg_resources (lo usa YOLOv5) carga estos paquetes al arrancar; PyInstaller no los detecta solo.
    + ["platformdirs", "jaraco.text", "jaraco.functools", "jaraco.context", "packaging", "packaging.version"]
    # El selector de carpetas («Examinar») corre tkinter desde un texto ejecutado aparte: PyInstaller no lo ve solo.
    + ["tkinter", "tkinter.filedialog"]
    # Zonas horarias (Windows no trae la base IANA), coordenadas (PROJ), plantillas SiB y videos con recuadros:
    # sus hooks agregan proj.db, la base de zonas y el ffmpeg.exe cuando el paquete entra al analisis.
    + ["tzdata", "pyproj", "openpyxl", "imageio_ffmpeg"]
)

# MegaDetector importa YOLOv5 de forma dinamica y el modelo .pt referencia sus modulos internos;
# pymediainfo necesita su DLL (MediaInfo.dll) para leer la fecha de los videos.
# onnx2torch: el clasificador de SpeciesNet esta guardado con sus capas (deben poder importarse al cargarlo).
for package in ("megadetector", "yolov5", "pymediainfo", "torchvision", "onnx2torch", "onnx"):
    d, b, h = collect_all(package)
    datas += d
    binaries += b
    hiddenimports += h

# PyTorch: el hook oficial de PyInstaller ya recoge sus DLL de CUDA.
d, b, h = collect_all("torch")
datas += d
binaries += b
hiddenimports += h

a = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(SRC)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    # Cosas que no se usan y solo agregan tamano.
    # Ojo: NO excluir pytest; megadetector/utils/url_utils.py lo importa al cargar el modelo.
    excludes=["matplotlib.tests", "numpy.tests", "IPython", "jupyter", "notebook",
              "tensorboard", "torch.utils.tensorboard"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="crAIX",
    icon=str(ROOT / "assets" / "craix.ico"),
    console=False,                # sin ventana de consola: crAIX se cierra con el boton «Cerrar crAIX» o solo,
                                  # cuando no queda ninguna pestaña abierta; registro en %LOCALAPPDATA%\\crAIX\\logs
    debug=False,
    strip=False,
    upx=False,                    # UPX rompe DLL de CUDA
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="crAIX",
)

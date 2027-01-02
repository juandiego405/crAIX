"""
Que crAIX es este: version, codigo del que salio, fecha y modelos. Sirve para saber que tiene instalado quien reporta un problema.

packaging/build.py deja build_info.json junto al programa; desde la carpeta del proyecto se lee de Git.
"""

from __future__ import annotations

import datetime as dt
import functools
import hashlib
import json
import subprocess
import sys
from pathlib import Path

from . import __version__
from .paths import project_root

FILE = "build_info.json"


def _git(root: Path, *args: str) -> str:
    try:
        out = subprocess.run(["git", *args], cwd=root, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", timeout=10,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return out.stdout.strip() if out.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def fingerprint(root: Path) -> str:
    """Huella del codigo: es la misma si el codigo es el mismo, este o no guardado en Git."""
    h, base = hashlib.sha256(), root / "src" / "craix"
    for f in sorted(p for p in base.rglob("*") if p.is_file() and "__pycache__" not in p.parts):
        h.update(f.relative_to(base).as_posix().encode())
        h.update(f.read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()[:12]


def collect(root: Path) -> dict:
    """Lo que se guarda al empaquetar."""
    from importlib.metadata import PackageNotFoundError, version
    packages = {}
    for name in ("torch", "torchvision", "megadetector", "numpy", "pyproj", "fastapi", "faster-whisper"):
        try:
            packages[name] = version(name)
        except PackageNotFoundError:
            pass
    import cv2                                           # hay tres paquetes que instalan cv2: cuenta el que de verdad se usa
    packages["opencv (en uso)"] = cv2.__version__
    return {"version": __version__, "codigo": _git(root, "rev-parse", "--short", "HEAD"),
            "sin_guardar": bool(_git(root, "status", "--porcelain", "--", "src", "packaging")), "huella": fingerprint(root),
            "fecha": dt.datetime.now().isoformat(timespec="minutes"), "python": sys.version.split()[0], "paquetes": packages}


@functools.lru_cache(maxsize=1)
def info() -> dict:
    root = project_root()
    if getattr(sys, "frozen", False):
        try:
            return json.loads((root / FILE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"version": __version__}
    return {"version": __version__, "codigo": _git(root, "rev-parse", "--short", "HEAD")}


def label() -> str:
    i = info()
    return " · ".join(x for x in (f"v{i['version']}", i.get("codigo", "") + ("+" if i.get("sin_guardar") else ""), (i.get("fecha") or "")[:10]) if x)

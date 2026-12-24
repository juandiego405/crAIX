"""Resolucion de rutas del proyecto, tanto en desarrollo como empaquetado con PyInstaller."""

from __future__ import annotations

import sys
from pathlib import Path


def project_root() -> Path:
    """Carpeta raiz del proyecto (donde viven config/ y models/)."""
    if getattr(sys, "frozen", False):
        # En un .exe (onedir) la raiz es la carpeta del ejecutable.
        return Path(sys.executable).resolve().parent
    # src/craix/paths.py -> raiz = dos niveles arriba de src/
    return Path(__file__).resolve().parents[2]


def resolve(path_value: str | Path) -> Path:
    """Convierte una ruta de la configuracion en absoluta respecto a la raiz del proyecto."""
    p = Path(path_value).expanduser()
    return p if p.is_absolute() else (project_root() / p).resolve()

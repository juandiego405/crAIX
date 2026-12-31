"""
Huellas de los modelos que usa crAIX. Un .pt puede ejecutar codigo al abrirse: antes de cargarlo se comprueba que sea el publicado.

MegaDetector: coincide con la que publica el paquete megadetector (MD5 ec1d7603…). SpeciesNet: la del clasificador v4.0.1a / v4.0.3a.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from .logging_setup import get_logger

KNOWN = {
    "md_v5a.0.0.pt": "94e88fe97c8050f2e3d0cc4cb4f64729d639d74312dcbe2f74f8eecd3b01b276",
    "always_crop_99710272_22x8_v12_epoch_00148.pt": "d099632044e92a0446869e06e5eb282e24706d5266b4acf5b42f5f23e2b50ade",
}


def check(path: str | Path) -> str:
    """Huella del modelo. Error si tiene el nombre de uno conocido y no es el mismo archivo; uno propio se deja usar y queda en el registro."""
    path, h = Path(path), hashlib.sha256()
    with open(path, "rb") as fh:
        while block := fh.read(1 << 20):
            h.update(block)
    found, known = h.hexdigest(), KNOWN.get(path.name)
    if known and found != known:
        raise RuntimeError(f"{path.name} no es el modelo original: está incompleto o fue cambiado. Vuelva a copiarlo en {path.parent}.")
    if not known:
        get_logger(__name__).warning(f"{path.name} no es uno de los modelos conocidos por crAIX (huella {found[:16]}). Úselo solo si confía en su origen.")
    return found

"""
Huellas de los modelos que usa crAIX. Un .pt puede ejecutar codigo al abrirse: antes de cargarlo se comprueba que sea el publicado.

MegaDetector: coincide con la que publica el paquete megadetector (MD5 ec1d7603…). SpeciesNet: la del clasificador v4.0.1a / v4.0.3a.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

KNOWN = {
    "md_v5a.0.0.pt": "94e88fe97c8050f2e3d0cc4cb4f64729d639d74312dcbe2f74f8eecd3b01b276",
    "always_crop_99710272_22x8_v12_epoch_00148.pt": "d099632044e92a0446869e06e5eb282e24706d5266b4acf5b42f5f23e2b50ade",
}

# Archivos que acompañan a SpeciesNet 4.0.3a: con una taxonomia de otra version, un modelo bueno da nombres equivocados.
COMPANIONS = {
    "always_crop_99710272_22x8_v12_epoch_00148.labels_spanish.txt": "c38d8d19c6f093e54f0c607900c693bd2989c0c19f6f55f6ba60c992381f225b",
    "taxonomy_release_spanish.txt": "809e7f2bea016356a6461df606f6960b9e8d4bdfbe6994e7f34210a682f867ef",
    "geofence_release.2026.11.15.json": "4e5a6831b391cee6f3da8290dc5a0d41e6cd4cbbaa0ee187f12a0f82af1c395b",
}


def companions(folder: Path, info: dict) -> list[str]:
    """Los archivos de texto del modelo que no son los originales. No impide usarlos: alguien pudo corregir un nombre en español."""
    return [name for name in (info.get(k) or "" for k in ("classifier_labels", "taxonomy", "geofence"))
            if name in COMPANIONS and hashlib.sha256((Path(folder) / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest() != COMPANIONS[name]]


# El clasificador responde «la clase numero 812»: el nombre sale de la linea 812. Se pueden corregir los nombres en español, no el orden.
ORDER = {"always_crop_99710272_22x8_v12_epoch_00148.pt": "19c80c579842c436426efca97ed343443ee9a74a0aa514e7826b82639fa0ebbd"}


def label_order(labels: list[str], info: dict) -> None:
    """Error si las etiquetas no van en el orden de ese modelo: todas las especies saldrian con el nombre de otra."""
    want = ORDER.get(info.get("classifier"))
    if want and hashlib.sha256("\n".join(x.split(";")[0].strip() for x in labels).encode()).hexdigest() != want:
        raise RuntimeError(f"{info.get('classifier_labels')} no tiene las especies en el orden de SpeciesNet {info.get('version', '')}: "
                           "daría nombres equivocados. Vuelva a copiar el archivo original.")


def check(path: str | Path, allowed=()) -> str:
    """Huella del modelo. Error si no es uno conocido por crAIX ni uno propio autorizado (modelos_autorizados en la configuracion)."""
    path, h = Path(path), hashlib.sha256()
    with open(path, "rb") as fh:
        while block := fh.read(1 << 20):
            h.update(block)
    found = h.hexdigest()
    if found in KNOWN.values() or found in [str(x).strip().lower() for x in ([allowed] if isinstance(allowed, str) else allowed or [])]:
        return found
    if path.name in KNOWN:
        raise RuntimeError(f"{path.name} no es el modelo original: está incompleto o fue cambiado. Vuelva a copiarlo en {path.parent}.")
    raise RuntimeError(f"crAIX no conoce el modelo {path.name} y no lo abrió, por seguridad. Si confía en su origen, deje esta línea en "
                       f'config/settings.yaml:  modelos_autorizados: ["{found}"]')

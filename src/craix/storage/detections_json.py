"""Lectura y escritura segura de video_detections.json (el contrato con la Etapa 2 / SpeciesNet)."""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

_lock = threading.Lock()
on_save: list = []              # avisos tras guardar: fn(ruta). El lector local copia de ahi las especies confirmadas


def _norm(path: str | Path) -> str:
    return os.path.normcase(os.path.normpath(str(path)))


def load(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    return data if isinstance(data, list) else []


def swap(tmp: Path, path: Path) -> None:
    """Cambia el archivo por el nuevo. En Windows falla si alguien lo lee en ese instante (la pantalla, OneDrive, el antivirus): se reintenta."""
    for wait in (0.01, 0.02, 0.05, 0.1, 0.2, 0.4, 0.8, 1.5):
        try:
            return tmp.replace(path)
        except PermissionError:
            time.sleep(wait)
    tmp.replace(path)


def save(path: Path, records: list[dict]) -> None:
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(records, fh, indent=4, ensure_ascii=False)
    swap(tmp, path)
    for fn in on_save:
        fn(path)


def find(records: list[dict], media_path: str | Path) -> int | None:
    target = _norm(media_path)
    for i, rec in enumerate(records):
        if _norm(rec.get("video_filepath", "")) == target:
            return i
    return None


def update(path: Path, fn) -> object:
    """Aplica fn(records) -> resultado con el archivo bloqueado y lo guarda de forma atomica."""
    with _lock:
        records = load(path)
        result = fn(records)
        save(path, records)
        return result

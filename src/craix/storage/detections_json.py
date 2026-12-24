"""Lectura y escritura segura de video_detections.json (el contrato con la Etapa 2 / SpeciesNet)."""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path

_lock = threading.Lock()


def _norm(path: str | Path) -> str:
    return os.path.normcase(os.path.normpath(str(path)))


def load(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    return data if isinstance(data, list) else []


def save(path: Path, records: list[dict]) -> None:
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(records, fh, indent=4, ensure_ascii=False)
    tmp.replace(path)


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

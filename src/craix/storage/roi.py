"""Recorte y guardado de la region de interes (ROI) del animal."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np


def expanded_crop(frame: np.ndarray, bbox_rel: list[float], scale: float = 1.5) -> np.ndarray:
    """
    Recorta la caja de MegaDetector (x, y, w, h relativos) ampliada por `scale`
    alrededor de su centro, sin salirse de la imagen.
    """
    height, width = frame.shape[:2]
    x_rel, y_rel, w_rel, h_rel = bbox_rel
    x1, y1 = int(x_rel * width), int(y_rel * height)
    box_w, box_h = int(w_rel * width), int(h_rel * height)

    cx, cy = x1 + box_w / 2, y1 + box_h / 2
    new_w, new_h = box_w * scale, box_h * scale

    nx1, ny1 = max(0, int(cx - new_w / 2)), max(0, int(cy - new_h / 2))
    nx2, ny2 = min(width, int(cx + new_w / 2)), min(height, int(cy + new_h / 2))
    return frame[ny1:ny2, nx1:nx2]


def save_roi(image: np.ndarray, folder: Path, filename: str) -> Path | None:
    if image.size == 0:
        return None
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / filename
    # imencode + tofile soporta rutas con tildes/espacios en Windows (cv2.imwrite no siempre).
    ok, buf = cv2.imencode(".jpg", image)
    if not ok:
        return None
    buf.tofile(str(path))
    return path


def read_image(path: Path) -> np.ndarray | None:
    """Lee imagenes con rutas que tengan tildes o espacios (cv2.imread falla en Windows)."""
    try:
        return cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)
    except Exception:
        return None

"""Lectura de la fecha/hora de captura de videos e imagenes."""

from __future__ import annotations

import datetime as dt
import os
from pathlib import Path

from ..logging_setup import get_logger

logger = get_logger(__name__)

_DATE_FORMATS = ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M:%S.%f", "%Y:%m:%d %H:%M:%S")


def _parse(value: str) -> dt.datetime | None:
    clean = str(value).replace("UTC", "").replace("T", " ").strip()
    for fmt in _DATE_FORMATS:
        try:
            return dt.datetime.strptime(clean, fmt)
        except ValueError:
            continue
    return None


def _video_timestamp(path: Path) -> dt.datetime | None:
    try:
        from pymediainfo import MediaInfo
        info = MediaInfo.parse(str(path))
        for track in info.tracks:
            for attr in ("encoded_date", "tagged_date", "recorded_date"):
                value = getattr(track, attr, None)
                if value:
                    parsed = _parse(value)
                    if parsed:
                        return parsed
    except Exception as exc:  # pymediainfo/libmediainfo ausente o archivo raro
        logger.debug(f"MediaInfo no pudo leer {path.name}: {exc}")
    return None


def _image_timestamp(path: Path) -> dt.datetime | None:
    try:
        from PIL import Image
        with Image.open(path) as im:
            exif = im.getexif()
            value = exif.get(36867) or exif.get_ifd(0x8769).get(36867) or exif.get(306)
            if value:
                return _parse(value)
    except Exception as exc:
        logger.debug(f"EXIF no disponible para {path.name}: {exc}")
    return None


def capture_timestamp(path: Path, kind: str) -> tuple[dt.datetime, str]:
    """
    Devuelve (fecha, fuente). Para video usa la metadata del contenedor (encoded_date);
    para imagen usa EXIF. Si no hay metadata, usa la fecha de modificacion del archivo.
    """
    ts = _video_timestamp(path) if kind == "video" else _image_timestamp(path)
    if ts:
        return ts, "metadata"
    logger.warning(f"Sin fecha en metadata para {path.name}; se usa la fecha de modificacion.")
    return dt.datetime.fromtimestamp(os.path.getmtime(path)), "file_mtime"


def media_details(path: Path) -> dict:
    """
    Datos tecnicos del archivo original para el reporte: duracion, cuadros por segundo, resolucion y, en
    imagenes, marca y modelo de la camara (EXIF). Lo que no este disponible queda vacio.
    """
    out = {"duracion_s": "", "fps": "", "ancho": "", "alto": "", "marca_camara": "", "modelo_camara": ""}
    path = Path(path)
    if not path.exists():
        return out
    try:
        from pymediainfo import MediaInfo
        for track in MediaInfo.parse(str(path)).tracks:
            if track.track_type == "General" and track.duration:
                out["duracion_s"] = round(float(track.duration) / 1000, 2)
            if track.track_type in ("Video", "Image"):
                out["ancho"] = track.width or out["ancho"]
                out["alto"] = track.height or out["alto"]
                if getattr(track, "frame_rate", None):
                    out["fps"] = round(float(track.frame_rate), 3)
    except Exception as exc:
        logger.debug(f"MediaInfo no pudo leer {path.name}: {exc}")
    if path.suffix.lower() in (".jpg", ".jpeg", ".png"):
        try:
            from PIL import Image
            with Image.open(path) as im:
                exif = im.getexif()
                out["marca_camara"] = str(exif.get(271, "") or "").strip("\x00 ")
                out["modelo_camara"] = str(exif.get(272, "") or "").strip("\x00 ")
                out["ancho"], out["alto"] = out["ancho"] or im.width, out["alto"] or im.height
        except Exception as exc:
            logger.debug(f"EXIF no disponible para {path.name}: {exc}")
    return out

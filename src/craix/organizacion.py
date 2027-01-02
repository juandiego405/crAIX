"""Logo de la organizacion que usa este equipo: se sube en la configuracion y reemplaza al de la cabecera. Queda en config/, nunca en la campaña."""

from __future__ import annotations

import base64
import binascii
import io
import json
import os
import threading

import cv2
import numpy as np
from PIL import Image, ImageChops, ImageOps

from .paths import resolve

MAX_BYTES, MAX_PIXELS = 8 * 1024 ** 2, 40_000_000
BOX = (960, 240)                         # se ve a 54 px de alto: alcanza de sobra para pantallas de alta resolucion
HEADER = (12, 58, 67)                    # color de la cabecera
CONTRAST = 3.6                           # lo minimo para leerse a ese tamaño
RECIPE = 2                               # al mejorar la limpieza, los logos ya subidos se rehacen solos desde su original
_lock = threading.RLock()


class LogoError(ValueError):
    """Mensaje listo para mostrar a la persona."""


def _path(name: str):
    return resolve("config/organizacion") / name


def current() -> dict:
    """{propio, nombre, limpio, fondo, v}. Sin logo propio (o si se dañó el archivo) se ve el de siempre."""
    try:
        with _lock:
            d = json.loads(_path("organizacion.json").read_text(encoding="utf-8"))
            if d.get("receta") != RECIPE:
                if "limpio" not in d:                    # subido antes de que crAIX quitara el fondo
                    _path("original.png").write_bytes(_path("logo.png").read_bytes())
                d = _build(str(d["nombre"]), bool(d.get("limpio", True)))
            return {"propio": True, **{k: d[k] for k in ("nombre", "limpio", "fondo")}, "v": _path("logo.png").stat().st_mtime_ns}
    except (OSError, ValueError, KeyError, TypeError):
        return {"propio": False, "nombre": "Mineros Colombia", "limpio": False, "fondo": False, "v": 0}


def label() -> str:
    """Como se nombra la organizacion en los informes. Con logo propio y sin nombre escrito no se pone ninguno."""
    return current()["nombre"]


def src(o: dict) -> str:
    return f"/api/organizacion/logo.png?v={o['v']}" if o["propio"] else "/static/mineros_logo.png"


def _light(rgb: np.ndarray) -> np.ndarray:
    f = rgb / 255
    return np.where(f <= 0.04045, f / 12.92, ((f + 0.055) / 1.055) ** 2.4) @ np.array([0.2126, 0.7152, 0.0722])


def _contrast(rgb: np.ndarray) -> np.ndarray:
    return (_light(rgb) + 0.05) / (_light(np.array(HEADER)) + 0.05)


def _image(rgb: np.ndarray, alpha: np.ndarray) -> Image.Image:
    return Image.fromarray(np.dstack([rgb, alpha]).clip(0, 255).round().astype(np.uint8))


def without_background(img: Image.Image) -> Image.Image:
    """Quita el fondo si es de un solo color, tambien dentro de las letras. El borde queda suave, sin halo del color que tenia detras."""
    a = np.asarray(img, dtype=np.float32)
    rgb, alpha = a[..., :3], a[..., 3]
    edge = np.concatenate([a[0], a[-1], a[:, 0], a[:, -1]])
    if (edge[:, 3] < 250).mean() > 0.02:
        return img                                       # ya viene sin fondo
    # El color que mas se repite en el borde: las letras pueden llegar hasta el filo, incluso a las esquinas.
    kinds, n = np.unique(edge[:, :3] // 16, axis=0, return_counts=True)
    back = kinds[n.argmax()] * 16 + 8
    back = np.median(edge[np.abs(edge[:, :3] - back).max(1) < 24][:, :3], axis=0)
    if (np.abs(edge[:, :3] - back).max(1) < 22).mean() < 0.4:
        return img                                       # una foto o un degradado: no se adivina
    far = np.abs(rgb - back).max(2)
    around = np.ones((7, 7), np.uint8)
    near = cv2.dilate((far < 20).astype(np.uint8), around) > 0
    top = cv2.dilate(far, around)                        # el color pleno mas cercano: dice cuanto de cada pixel del borde es logo
    k = np.where(near, np.clip(far / np.maximum(top, 1), 0, 1), 1)
    k = np.where((top < 30) | (far < 9), 0, k)[..., None]
    return _image(np.where(k > 0.05, (rgb - (1 - k) * back) / np.maximum(k, 0.05), rgb), k[..., 0] * alpha)


def readable(img: Image.Image) -> Image.Image:
    """Aclara lo que se perderia sobre la cabecera: negro y gris pasan a blanco; los colores conservan su tono. Lo demas no cambia."""
    a = np.asarray(img, dtype=np.float32)
    rgb = a[..., :3]
    full = rgb / np.maximum(rgb.max(2, keepdims=True), 1) * 255

    def lighter(m):                                      # primero mas intenso, despues hacia el blanco
        return np.where(m < 0.5, rgb + (full - rgb) * m * 2, full + (255 - full) * (m - 0.5) * 2)
    lo, hi = np.zeros((*rgb.shape[:2], 1)), np.ones((*rgb.shape[:2], 1))
    for _ in range(12):
        m = (lo + hi) / 2
        ok = (_contrast(lighter(m)) >= CONTRAST)[..., None]
        lo, hi = np.where(ok, lo, m), np.where(ok, m, hi)
    gray = 1 - np.clip((rgb.max(2, keepdims=True) - rgb.min(2, keepdims=True) - 28) / 40, 0, 1)
    short = np.clip(CONTRAST - _contrast(rgb), 0, 1)[..., None]
    return _image(rgb + (lighter(hi) * (1 - gray) + 255 * gray - rgb) * np.where(gray > 0.5, short, short > 0), a[..., 3])


def _seen(img: Image.Image) -> np.ndarray:
    return np.asarray(img.getchannel("A")) > 128


def needs_plate(img: Image.Image) -> bool:
    """¿Se perderia sobre la cabecera oscura? Si: una parte visible contrasta poco, o la imagen ya trae fondo blanco."""
    a = np.asarray(img, dtype=np.float32)
    seen = _seen(img)
    if seen.mean() > 0.97:
        return bool((np.concatenate([a[0], a[-1]])[:, :3].min(1) > 235).mean() > 0.6)
    return bool((_contrast(a[..., :3])[seen] < 2.5).mean() > 0.15)


def clean(data: bytes) -> Image.Image:
    """Comprueba que sea una imagen y le quita los bordes vacios. Se guarda siempre como PNG nuevo, nunca el archivo recibido."""
    try:
        img = Image.open(io.BytesIO(data), formats=("PNG", "JPEG", "WEBP", "GIF", "BMP"))
        if img.width * img.height > MAX_PIXELS:
            raise LogoError("La imagen es demasiado grande. Use una de menos de 6000 píxeles de lado.")
        img = ImageOps.exif_transpose(img).convert("RGBA")
    except LogoError:
        raise
    except Exception as exc:                             # noqa: BLE001 - Pillow falla de muchas formas con un archivo dañado
        raise LogoError("Ese archivo no es una imagen que se pueda usar. Suba un PNG, JPG, WEBP o SVG.") from exc
    flat = Image.alpha_composite(Image.new("RGBA", img.size, "white"), img).convert("RGB")
    solid = img.getchannel("A").getextrema()[0] > 250
    box = (ImageChops.difference(flat, Image.new("RGB", img.size, "white")).convert("L").point(lambda v: 255 if v > 12 else 0) if solid
           else img.getchannel("A").point(lambda v: 255 if v > 8 else 0)).getbbox()
    if box is None:
        raise LogoError("La imagen está vacía.")
    img = img.crop(box)
    img.thumbnail(BOX, Image.LANCZOS)
    return img


def save(image: str, name: str = "", tidy: bool = True) -> dict:
    """`image`: la imagen en base64. `tidy`: sin fondo y con lo oscuro aclarado; si no, tal como viene (con fondo blanco si hace falta)."""
    if len(image) > MAX_BYTES * 4 / 3 + 4:
        raise LogoError("La imagen pesa más de 8 MB. Use una más pequeña.")
    try:
        data = base64.b64decode(image, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise LogoError("La imagen llegó incompleta. Súbala otra vez.") from exc
    img = clean(data)
    with _lock:
        _write("original.png", _png(img))
        _build(name, tidy)
        return current()


def change(name: str, tidy: bool) -> dict:
    with _lock:
        if not current()["propio"]:
            raise LogoError("Primero suba un logo.")
        _build(name, tidy)
        return current()


def remove() -> dict:
    with _lock:
        for f in ("organizacion.json", "logo.png", "original.png"):
            _path(f).unlink(missing_ok=True)
        return current()


def _png(img: Image.Image) -> bytes:
    out = io.BytesIO()
    img.save(out, "PNG", optimize=True)
    return out.getvalue()


def _build(name: str, tidy: bool) -> dict:
    """El logo que se muestra sale siempre del original: se puede cambiar de idea sin volver a subirlo."""
    img = Image.open(_path("original.png")).convert("RGBA")
    if tidy:
        img = without_background(img)
        if _seen(img).mean() <= 0.97:                    # si el fondo se quedo, aclarar las letras las borraria
            img = readable(img)
        img = img.crop(img.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox())
    d = {"nombre": " ".join(name.split())[:80], "limpio": tidy, "fondo": needs_plate(img), "receta": RECIPE}
    _write("logo.png", _png(img))
    _write("organizacion.json", json.dumps(d, ensure_ascii=False).encode("utf-8"))
    return d


def _write(name: str, data: bytes) -> None:
    p = _path(name)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, p)

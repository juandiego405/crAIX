"""Dibujo de cajas y preparacion del frame para la vista en vivo de la interfaz.

El estilo es el mismo del Resumen (Etapa 4): recuadro de esquinas redondeadas con el color del individuo y una
etiqueta tipo pastilla, con texto blanco en negrilla («Animal 2 · 94 %»). Cada trayectoria conserva su color
mientras dura el video, asi se ve a quien sigue el modelo.
"""

from __future__ import annotations

from functools import lru_cache

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .megadetector import ANIMAL, PERSON

# Misma paleta que el Resumen (RGB). La persona va siempre en ambar para distinguirla de los animales.
PALETTE = [(47, 168, 102), (59, 130, 196), (232, 131, 58), (155, 89, 182), (214, 69, 80), (20, 163, 163),
           (201, 162, 39), (91, 110, 225), (224, 95, 160), (122, 139, 58), (141, 110, 99), (15, 124, 156)]
PERSON_RGB = (214, 150, 20)
# Compatibilidad con codigo que importe COLORS (BGR).
COLORS = {ANIMAL: PALETTE[0][::-1], PERSON: PERSON_RGB[::-1]}

_FONT_NAMES = ("segoeuib.ttf", "seguisb.ttf", "arialbd.ttf", "Inter-SemiBold.otf", "Inter-Bold.otf",
               "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf")


@lru_cache(maxsize=16)
def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for name in _FONT_NAMES:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # Pillow antiguo
        return ImageFont.load_default()


def _label(det: dict, index: int) -> tuple[str, tuple[int, int, int]]:
    cls = det["category"]
    conf = f"{det['conf'] * 100:.0f} %"
    if cls == PERSON:
        return f"Persona · {conf}", PERSON_RGB
    track = det.get("track")
    n = int(track) if track is not None else index + 1
    return f"Animal {n} · {conf}", PALETTE[(n - 1) % len(PALETTE)]


def draw_boxes(frame: np.ndarray, detections: list[dict]) -> np.ndarray:
    """Dibuja sobre `frame` (BGR) y lo devuelve. Los tamanos se escalan con el ancho del cuadro."""
    shown = [d for d in detections if d["category"] in (ANIMAL, PERSON)]
    if not shown:
        return frame
    h, w = frame.shape[:2]
    s = max(w / 960, 0.5)
    line = max(2, round(2.6 * s))
    radius = max(3, round(5 * s))
    pad_x, pad_y = round(8 * s), round(4 * s)
    font = _font(max(10, round(14 * s)))

    img = Image.fromarray(frame[:, :, ::-1])
    draw = ImageDraw.Draw(img)
    boxes = []
    n_animal = 0
    for det in shown:
        text, color = _label(det, n_animal)
        if det["category"] == ANIMAL:
            n_animal += 1
        x, y, bw, bh = det["bbox"]
        x1, y1 = int(round(x * w)), int(round(y * h))
        x2, y2 = int(round((x + bw) * w)), int(round((y + bh) * h))
        x2, y2 = max(x2, x1 + 2 * radius + 1), max(y2, y1 + 2 * radius + 1)
        draw.rounded_rectangle((x1, y1, x2, y2), radius=radius, outline=color, width=line)
        boxes.append((x1, y1, x2, y2, text, color))

    # Etiquetas al final, encima de todos los recuadros, sin pisarse entre ellas.
    placed: list[tuple[int, int, int, int]] = []

    def free(r):
        return not any(r[0] < p[2] and p[0] < r[2] and r[1] < p[3] and p[1] < r[3] for p in placed)

    for x1, y1, x2, y2, text, color in boxes:
        left, top, right, bottom = draw.textbbox((0, 0), text, font=font)
        tw, th = right - left + 2 * pad_x, bottom - top + 2 * pad_y
        lx = min(max(x1, 0), max(w - tw, 0))
        tries = [y1 - th - 3, y1 + line + 2, y2 + 3] + [y1 - th - 3 - k * (th + 2) for k in range(1, 6)]
        ly = next((t for t in tries if t >= 0 and t + th <= h and free((lx, t, lx + tw, t + th))), max(0, y1 - th - 3))
        placed.append((lx, ly, lx + tw, ly + th))
        draw.rounded_rectangle((lx, ly, lx + tw, ly + th), radius=round(th / 2.6), fill=color)
        draw.text((lx + pad_x - left, ly + pad_y - top), text, font=font, fill=(255, 255, 255))

    frame[:] = np.asarray(img)[:, :, ::-1]
    return frame


def encode_preview(frame: np.ndarray, max_width: int = 960, quality: int = 75) -> bytes | None:
    h, w = frame.shape[:2]
    if w > max_width:
        frame = cv2.resize(frame, (max_width, int(h * max_width / w)), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    return buf.tobytes() if ok else None

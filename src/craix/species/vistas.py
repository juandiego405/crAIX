"""
Varias miradas de cada animal para SpeciesNet: el recorte de siempre y, ademas, el animal ajustado a su recuadro en varios momentos del video.

Un solo cuadro puede salir movido, tapado o de espaldas. Medido con 235 encuentros confirmados: junto con no aceptar «en blanco» en un animal ya
confirmado y el umbral en 0,5, los errores bajaron de 14 % a 6 % sin perder aciertos hasta especie.
"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from ..logging_setup import get_logger
from ..storage.roi import expanded_crop, read_image

logger = get_logger(__name__)
MIN_SIDE = 8


def moments(animal: dict, n: int) -> list[tuple[int, list[float]]]:
    """Cuadro y recuadro de las mejores `n` tomas, repartidas en el tiempo que se ve el animal."""
    track = animal.get("trayectoria") or []
    if n < 2 or len(track) < 2:
        box, frame = animal.get("megadetector_bbox"), animal.get("frame_number")
        return [(int(frame), box)] if box and frame is not None else []
    best = sorted(track, key=lambda b: -(b[5] if len(b) > 5 else 1) * (b[3] * b[4]) ** 0.5)[:max(n, len(track) // 2)]
    best.sort(key=lambda b: b[0])
    picks = sorted({round(k * (len(best) - 1) / (n - 1)) for k in range(n)})
    return [(int(best[i][0]), best[i][1:5]) for i in picks]


def crops(media: Path, video: bool, animals: dict[str, dict], n: int) -> dict[str, list[np.ndarray]]:
    """{clave: recortes BGR ajustados al animal}. Abre el archivo una sola vez para todos sus animales; si no se puede leer, no hay vistas
    adicionales y la identificacion sigue con el recorte guardado."""
    want = {k: moments(a, n if video else 1) for k, a in animals.items()}
    out: dict[str, list[np.ndarray]] = {k: [] for k in animals}

    def add(number: int, frame: np.ndarray) -> None:
        for k, shots in want.items():
            for at, box in shots:
                if at == number:
                    c = expanded_crop(frame, box, 1.0)
                    if c.size and min(c.shape[:2]) >= MIN_SIDE:
                        out[k].append(c.copy())
    try:
        if not video:
            frame = read_image(media)
            for number in {at for shots in want.values() for at, _ in shots} if frame is not None else ():
                add(number, frame)
            return out
        numbers = sorted({at for shots in want.values() for at, _ in shots if at > 0})
        cap, pos = cv2.VideoCapture(str(media), cv2.CAP_FFMPEG), 0
        try:
            for number in numbers:
                while pos < number and cap.grab():
                    pos += 1
                if pos < number:
                    break
                ok, frame = cap.retrieve()
                if ok:
                    add(number, frame)
        finally:
            cap.release()
    except (cv2.error, OSError, ValueError, IndexError) as exc:
        logger.warning(f"{Path(media).name}: solo se usa el recorte guardado ({exc}).")
    return out

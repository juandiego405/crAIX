"""Envoltorio de MegaDetector: carga unica del modelo e inferencia por frame/imagen."""

from __future__ import annotations

import contextlib
import threading
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

from ..logging_setup import get_logger

logger = get_logger(__name__)

ANIMAL = "1"
PERSON = "2"
VEHICLE = "3"
CATEGORY_NAMES = {ANIMAL: "animal", PERSON: "persona", VEHICLE: "vehiculo"}


@dataclass
class FrameResult:
    detections: list[dict]

    @property
    def has_animal(self) -> bool:
        return any(d["category"] == ANIMAL for d in self.detections)

    @property
    def has_person(self) -> bool:
        return any(d["category"] == PERSON for d in self.detections)

    def split(self, threshold: float) -> "FrameResult":
        """Solo lo que supera `threshold`: lo mismo que habria devuelto el modelo con ese umbral."""
        return FrameResult([d for d in self.detections if d["conf"] >= threshold])

    def animals(self) -> list[dict]:
        return [d for d in self.detections if d["category"] == ANIMAL]

    def people(self) -> list[dict]:
        return [d for d in self.detections if d["category"] == PERSON]

    def animals_apart_from_people(self, inside: float = 0.5) -> list[dict]:
        """Animales que no son parte de una persona: MegaDetector a veces marca como «animal» un trozo de la
        persona (la mochila, el perro de la mano no). Se descarta la caja que cae casi toda dentro de una persona."""
        from .tracking import contained
        people = [p["bbox"] for p in self.people()]
        return [a for a in self.animals() if not any(contained(a["bbox"], p) >= inside for p in people)]


class Detector:
    """Carga MegaDetector una sola vez y lo reutiliza durante toda la sesion (un frame a la vez)."""

    def __init__(self, model_path: Path, confidence_threshold: float = 0.5, force_cpu: bool = False, half: bool = False, allowed=()):
        if not Path(model_path).exists():
            raise FileNotFoundError(
                f"No se encontro el modelo en {model_path}. Copie md_v5a.0.0.pt en la carpeta models/."
            )
        import torch
        from megadetector.detection.run_detector import load_detector
        from ..modelos import check

        self.model_path = Path(model_path)
        self.threshold = confidence_threshold
        # Un cuadro a la vez: la Etapa 1, los recorridos y la revision con agente comparten este modelo.
        self._infer_lock = threading.Lock()
        self.device_name = "CPU"
        if torch.cuda.is_available() and not force_cpu:
            self.device_name = f"GPU: {torch.cuda.get_device_name(0)}"

        logger.info(f"Cargando MegaDetector ({self.model_path.name}) en {self.device_name}...")
        check(self.model_path, allowed)
        self.model = load_detector(str(self.model_path), force_cpu=force_cpu)
        self.half = bool(half) and str(getattr(self.model, "device", "")).startswith("cuda") and self._half_works()
        logger.info(f"Modelo cargado. Dispositivo de inferencia: {getattr(self.model, 'device', '?')}{' (FP16)' if self.half else ''}")

    def _half_works(self) -> bool:
        """FP16 ve lo mismo en menos tiempo, pero algunas tarjetas (serie GTX 16) devuelven valores vacios sin dar error, y todo saldria
        «sin animales». Se compara una vez con la precision normal; ante cualquier duda, se usa la normal."""
        import torch
        try:
            net = self.model.model
            x = torch.rand(1, 3, 640, 640, generator=torch.Generator().manual_seed(1)).to(self.model.device)
            with torch.no_grad():
                full = net(x)[0].float()
                with torch.autocast("cuda", dtype=torch.float16):
                    fast = net(x)[0].float()
            ok = bool(torch.isfinite(fast).all()) and float((full[..., 4:] - fast[..., 4:]).abs().max()) < 0.05 \
                and float((full[..., :4] - fast[..., :4]).abs().max()) < 8         # recuadros, en pixeles de 1280 (lo normal: menos de 1)
        except Exception as exc:                         # noqa: BLE001
            logger.warning(f"No se pudo comprobar FP16: {exc}")
            ok = False
        if not ok:
            logger.warning("Esta tarjeta no da el mismo resultado con FP16: MegaDetector usa la precisión normal.")
        return ok

    def _precision(self):
        if not self.half:
            return contextlib.nullcontext()
        import torch
        return torch.autocast("cuda", dtype=torch.float16)

    def detect(self, image_rgb: Image.Image | np.ndarray, image_id: str = "frame",
               threshold: float | None = None) -> FrameResult:
        """`threshold`: umbral solo para esta consulta (revision de omitidos); por defecto, el configurado."""
        with self._infer_lock, self._precision():
            result = self.model.generate_detections_one_image(
                image_rgb, image_id, detection_threshold=self.threshold if threshold is None else threshold
            )
        return FrameResult(detections=result.get("detections", []) or [])

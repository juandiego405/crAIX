"""Envoltorio de MegaDetector: carga unica del modelo e inferencia por frame/imagen."""

from __future__ import annotations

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

    def __init__(self, model_path: Path, confidence_threshold: float = 0.5, force_cpu: bool = False):
        if not Path(model_path).exists():
            raise FileNotFoundError(
                f"No se encontro el modelo en {model_path}. Copie md_v5a.0.0.pt en la carpeta models/."
            )
        import torch
        from megadetector.detection.run_detector import load_detector

        self.model_path = Path(model_path)
        self.threshold = confidence_threshold
        # Un cuadro a la vez: la Etapa 1, los recorridos y la revision con agente comparten este modelo.
        self._infer_lock = threading.Lock()
        self.device_name = "CPU"
        if torch.cuda.is_available() and not force_cpu:
            self.device_name = f"GPU: {torch.cuda.get_device_name(0)}"

        logger.info(f"Cargando MegaDetector ({self.model_path.name}) en {self.device_name}...")
        self.model = load_detector(str(self.model_path), force_cpu=force_cpu)
        logger.info(f"Modelo cargado. Dispositivo de inferencia: {getattr(self.model, 'device', '?')}")

    def detect(self, image_rgb: Image.Image | np.ndarray, image_id: str = "frame",
               threshold: float | None = None) -> FrameResult:
        """`threshold`: umbral solo para esta consulta (revision de omitidos); por defecto, el configurado."""
        with self._infer_lock:
            result = self.model.generate_detections_one_image(
                image_rgb, image_id, detection_threshold=self.threshold if threshold is None else threshold
            )
        return FrameResult(detections=result.get("detections", []) or [])

"""
Clasificador de especies SpeciesNet (modelo "always_crop") sobre los recortes de la Etapa 1.

El preprocesamiento replica el de Google SpeciesNet (speciesnet/classifier.py, Apache 2.0): imagen a
480x480 sin antialias y valores 0-1. Como el recorte ya es el animal, no se vuelve a pasar MegaDetector
(el flujo anterior lo hacia sobre cada recorte y, cuando no lo encontraba, salia "en blanco").
"""

from __future__ import annotations

import time
from pathlib import Path

import numpy as np
from PIL import Image

from ..logging_setup import get_logger
from ..modelos import check, companions, label_order

logger = get_logger(__name__)

IMG_SIZE = 480
EMBEDDING = "SpeciesNet/efficientnetv2-m/avg_pool/Mean_Squeeze__3825"       # 1280 valores, justo antes de la capa final


class SpeciesClassifier:
    def __init__(self, model_dir: Path, info: dict, force_cpu: bool = False, allowed=()):
        import torch
        try:
            import onnx2torch  # noqa: F401  el modelo guardado usa sus capas: debe estar importado para cargarlo
        except ImportError as exc:
            raise RuntimeError("Falta el paquete onnx2torch que necesita SpeciesNet. Ejecute instalar.bat una vez "
                               "(solo agrega lo que falta) y vuelva a abrir crAIX.") from exc

        self.torch = torch
        self.device = "cuda" if torch.cuda.is_available() and not force_cpu else "cpu"
        self.device_name = (f"GPU: {torch.cuda.get_device_name(0)}" if self.device == "cuda" else "CPU")
        t0 = time.time()
        lines = (Path(model_dir) / info["classifier_labels"]).read_text(encoding="utf-8").splitlines()
        self.labels = [ln.strip() for ln in lines if ln.strip()]
        label_order(self.labels, info)
        check(Path(model_dir) / info["classifier"], allowed)          # weights_only=False ejecuta lo que traiga el archivo
        self.model = torch.load(Path(model_dir) / info["classifier"], map_location=self.device,
                                weights_only=False)
        self.model.eval()
        for p in self.model.parameters():
            p.requires_grad = False
        if changed := companions(Path(model_dir), info):
            logger.warning(f"SpeciesNet usa archivos distintos de los originales: {', '.join(changed)}.")
        logger.info(f"SpeciesNet {info.get('version', '')} cargado en {self.device_name} ({time.time() - t0:.1f} s).")

    @staticmethod
    def preprocess(path: Path) -> np.ndarray | None:
        import torch
        import torchvision.transforms.functional as F
        try:
            img = Image.open(path).convert("RGB")
        except Exception as exc:
            logger.warning(f"No se pudo leer el recorte {path.name}: {exc}")
            return None
        x = F.convert_image_dtype(F.pil_to_tensor(img), torch.float32)
        x = F.resize(x, [IMG_SIZE, IMG_SIZE], antialias=False)
        x = F.convert_image_dtype(x, torch.uint8).permute(1, 2, 0).numpy()
        return x.astype(np.float32) / 255.0

    def predict(self, arrays: list[np.ndarray]) -> list[tuple[list[str], list[float]]]:
        """Top 5 (etiquetas, probabilidades) de cada recorte."""
        return self.predict_full(arrays)[0]

    def predict_full(self, arrays: list[np.ndarray]) -> tuple[list[tuple[list[str], list[float]]], np.ndarray | None]:
        """El top 5 y, de la misma pasada, el embedding que lee la capa final (None si el modelo no tiene esa capa). El gancho solo
        copia ese valor: la prediccion es la misma."""
        torch, seen = self.torch, []
        batch = torch.from_numpy(np.stack(arrays, axis=0)).to(self.device)
        layer = dict(self.model.named_modules()).get(EMBEDDING)
        hook = layer.register_forward_hook(lambda m, i, out: seen.append(out.detach().float().cpu().numpy())) if layer is not None else None
        try:
            with torch.no_grad():
                probs = torch.softmax(self.model(batch).float().cpu(), dim=-1)
        finally:
            if hook:
                hook.remove()
        if probs.shape[-1] != len(self.labels):          # corridas una fila, todas las especies saldrian con otro nombre
            raise RuntimeError(f"Las etiquetas de SpeciesNet no son las de este modelo: {len(self.labels)} nombres para {probs.shape[-1]} especies.")
        scores, idx = torch.topk(probs, k=5, dim=-1)
        return ([([self.labels[i] for i in row_i], [round(float(s), 6) for s in row_s])
                 for row_s, row_i in zip(scores.numpy(), idx.numpy())], seen[0] if seen else None)

"""
Evidencia visual para un agente: cuadros, mosaicos y recortes en JPEG, recuadros y MegaDetector a pedido.

Los cuadros se numeran desde 1, igual que en la Etapa 1 (segundo = (cuadro - 1) / fps). Los recuadros internos son
siempre los de MegaDetector: [x, y, ancho, alto] relativos (0-1) al cuadro original completo.
"""

from __future__ import annotations

import math
import threading
from collections import OrderedDict
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from ..config import Settings
from ..detection.megadetector import ANIMAL, PERSON
from ..detection.tracking import Tracker, dedupe, iou
from ..exports.annotate import _bgr, box_at, color
from ..pipeline.tracks import match_tracks
from ..review.service import IMAGE_EXT, VIDEO_EXT, ReviewService
from ..storage import detections_json
from ..storage.roi import expanded_crop, read_image
from .policy import AgentError

FORMATS = ("relativo", "pixeles", "esquinas_relativas", "esquinas_pixeles")
NEW_BGR = (0, 190, 255)          # recuadro propuesto: ambar, distinto de los individuos ya registrados


def to_relative(bbox: list[float], fmt: str = "relativo", width: float | None = None, height: float | None = None,
                region: list[float] | None = None) -> list[float]:
    """
    Convierte las coordenadas que propone un modelo a [x, y, ancho, alto] relativos al cuadro original.
    width/height: tamaño de la imagen QUE VIO el modelo (si dio pixeles). region: si esa imagen era un acercamiento,
    la region mostrada [x, y, ancho, alto] relativa al cuadro.
    """
    if fmt not in FORMATS:
        raise AgentError(f"Formato de recuadro no valido; use uno de: {', '.join(FORMATS)}.")
    try:
        a, b, c, d = (float(v) for v in bbox)
    except (TypeError, ValueError):
        raise AgentError("El recuadro debe tener 4 numeros.")
    if not all(math.isfinite(v) for v in (a, b, c, d)):
        raise AgentError("El recuadro tiene valores no validos.")
    if fmt.endswith("pixeles"):
        if not width or not height or width <= 0 or height <= 0:
            raise AgentError("Con pixeles indique el ancho y el alto de la imagen que vio (vienen en la respuesta).")
        a, b, c, d = a / width, b / height, c / width, d / height
    if fmt.startswith("esquinas"):
        a, b, c, d = min(a, c), min(b, d), abs(c - a), abs(d - b)
    if max(abs(a), abs(b), abs(c), abs(d)) > 1.05:
        raise AgentError("El recuadro se sale de la imagen: revise el formato y el tamaño de referencia.")
    if region:
        rx, ry, rw, rh = check_region(region)
        a, b, c, d = rx + a * rw, ry + b * rh, c * rw, d * rh
    x1, y1, x2, y2 = max(0.0, a), max(0.0, b), min(1.0, a + c), min(1.0, b + d)
    out = [x1, y1, x2 - x1, y2 - y1]
    if out[2] < 0.005 or out[3] < 0.005:
        raise AgentError("El recuadro es demasiado pequeño o queda fuera del cuadro.")
    return [round(v, 4) for v in out]


def check_region(region: list[float]) -> list[float]:
    try:
        x, y, w, h = (float(v) for v in region)
    except (TypeError, ValueError):
        raise AgentError("La region debe ser [x, y, ancho, alto] relativa (0-1).")
    if not (0 <= x < 1 and 0 <= y < 1 and w >= 0.02 and h >= 0.02 and x + w <= 1.001 and y + h <= 1.001):
        raise AgentError("Region no valida: [x, y, ancho, alto] relativos dentro de 0-1.")
    return [x, y, w, h]


def encode(img: np.ndarray, max_width: int, quality: int) -> tuple[bytes, int, int]:
    h, w = img.shape[:2]
    scale = min(1.0, max_width / max(w, h))
    if scale < 1:
        img = cv2.resize(img, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise AgentError("No se pudo codificar la imagen.")
    return buf.tobytes(), img.shape[1], img.shape[0]


def _text(img: np.ndarray, text: str, x: int, y: int, bg: tuple, scale: float) -> None:
    thick = max(1, round(scale * 2))
    (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, thick)
    y = max(th + 6, y)
    x = min(max(0, x), max(0, img.shape[1] - tw - 6))
    cv2.rectangle(img, (x, y - th - 6), (x + tw + 6, y + 2), bg, -1)
    cv2.putText(img, text, (x + 3, y - 3), cv2.FONT_HERSHEY_SIMPLEX, scale, (255, 255, 255), thick, cv2.LINE_AA)


def draw(img: np.ndarray, boxes: list[tuple[list[float], str, tuple]]) -> np.ndarray:
    out = img.copy()
    h, w = out.shape[:2]
    t = max(2, round(w / 500))
    for (x, y, bw, bh), label, bgr in boxes:
        p1, p2 = (int(x * w), int(y * h)), (int((x + bw) * w), int((y + bh) * h))
        cv2.rectangle(out, p1, p2, bgr, t)
        _text(out, label, p1[0], p1[1], bgr, max(0.45, w / 1800))
    return out


def grid(img: np.ndarray) -> np.ndarray:
    """Regla cada 0,1 para que un modelo multimodal ubique mejor las coordenadas."""
    out = img.copy()
    h, w = out.shape[:2]
    for i in range(1, 10):
        x, y = int(w * i / 10), int(h * i / 10)
        cv2.line(out, (x, 0), (x, h), (200, 200, 200), 1)
        cv2.line(out, (0, y), (w, y), (200, 200, 200), 1)
        _text(out, f".{i}", x, 0, (90, 90, 90), max(0.4, w / 2400))
        _text(out, f".{i}", 0, y, (90, 90, 90), max(0.4, w / 2400))
    return out


def mosaic(tiles: list[tuple[np.ndarray, str]], cols: int, tile_w: int, tile_h: int) -> np.ndarray:
    rows = math.ceil(len(tiles) / cols)
    sheet = np.full((rows * tile_h, cols * tile_w, 3), 32, np.uint8)
    for i, (img, label) in enumerate(tiles):
        h, w = img.shape[:2]
        s = min((tile_w - 4) / w, (tile_h - 4) / h)
        t = cv2.resize(img, (max(1, int(w * s)), max(1, int(h * s))),
                       interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)
        y0, x0 = (i // cols) * tile_h, (i % cols) * tile_w
        oy, ox = y0 + (tile_h - t.shape[0]) // 2, x0 + (tile_w - t.shape[1]) // 2
        sheet[oy:oy + t.shape[0], ox:ox + t.shape[1]] = t
        if label:
            _text(sheet[y0:y0 + tile_h, x0:x0 + tile_w], label, 2, tile_h - 4, (60, 60, 60), 0.5)
    return sheet


def unregistered(animals: list[dict], tracks: list[list[list[float]]], image: bool, fps: float, tol: int) -> dict:
    """Trayectorias de MegaDetector con umbral bajo que no corresponden a ningun individuo registrado."""
    matched = set()
    if image:
        for i, t in enumerate(tracks):
            if any(a.get("megadetector_bbox") and iou(a["megadetector_bbox"], t[0][1:5]) >= 0.25 for a in animals):
                matched.add(i)
    else:
        matched = set(match_tracks(animals, tracks, tol_frames=tol).values())
        for i, t in enumerate(tracks):          # partes de una trayectoria ya registrada
            for a in animals:
                known = [(b, box_at(a, b[0], fps, None)) for b in t]
                if any(k and iou(k, b[1:5]) >= 0.25 for b, k in known):
                    matched.add(i)
    new = []
    for i, t in enumerate(tracks):
        if i not in matched:
            best = max(t, key=lambda b: b[5] * b[3] * b[4])
            new.append({"cuadro": best[0], "segundo": None if image else round((max(best[0], 1) - 1) / (fps or 30), 3), "recuadro": best[1:5],
                        "confianza_max": max(b[5] for b in t), "cuadros_visto": len(t)})
    per_frame: dict[int, int] = {}
    for t in tracks:
        for b in t:
            per_frame[b[0]] = per_frame.get(b[0], 0) + 1
    return {"maximo_simultaneo": max(per_frame.values(), default=0), "registrados": len(animals),
            "sin_registrar": sorted(new, key=lambda d: -d["confianza_max"])[:12]}


class Evidence:
    def __init__(self, settings: Settings, review: ReviewService, jobs, stage3):
        self.settings, self.review, self.jobs, self.stage3 = settings, review, jobs, stage3
        o = settings.output
        self.media_dirs = set(review.category_dirs)
        self.crop_dirs = {o["roi_images"], o["rejected_roi"]}
        self._cache: OrderedDict = OrderedDict()
        self._cache_lock = threading.Lock()

    @property
    def cfg(self) -> dict:
        return self.settings.section("agente")

    # ------------------------------------------------------------------ archivos
    def path(self, folder: Path, item_id: str, crop: bool = False) -> Path:
        """Solo fotos y videos ya procesados, o recortes: nunca otros archivos de la carpeta."""
        p = self.review.resolve(folder, item_id)
        if p.parent.name not in (self.crop_dirs if crop else self.media_dirs) \
                or p.suffix.lower() not in VIDEO_EXT | IMAGE_EXT or p.parents[2] != folder.resolve():
            raise AgentError("Ese id no es " + ("un recorte" if crop else "un archivo procesado") + " de crAIX.")
        return p

    def record(self, folder: Path, path: Path) -> dict | None:
        recs = detections_json.load(folder / self.settings.output["detections_json"])
        i = detections_json.find(recs, path)
        return recs[i] if i is not None else None

    @staticmethod
    def info(path: Path) -> dict:
        if path.suffix.lower() in IMAGE_EXT:
            img = read_image(path)
            if img is None:
                raise AgentError("No se pudo leer la imagen.")
            return {"tipo": "imagen", "ancho": img.shape[1], "alto": img.shape[0], "cuadros": 1, "fps": None,
                    "duracion_s": None}
        cap = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG)
        try:
            if not cap.isOpened():
                raise AgentError("No se pudo abrir el video.")
            fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
            n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            return {"tipo": "video", "ancho": int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
                    "alto": int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)), "cuadros": n, "fps": round(fps, 3),
                    "duracion_s": round(n / fps, 2)}
        finally:
            cap.release()

    @staticmethod
    def frame_of(info: dict, second: float | None) -> int:
        """Cuadro (desde 1) que se ve en ese segundo."""
        if info["tipo"] == "imagen":
            return 0
        s = info["duracion_s"] / 2 if second is None else float(second)
        return max(1, min(int(round(max(0.0, s) * info["fps"])) + 1, max(info["cuadros"], 1)))

    @staticmethod
    def second_of(info: dict, frame: int) -> float | None:
        return None if info["tipo"] == "imagen" else round((max(frame, 1) - 1) / info["fps"], 3)

    def frames(self, path: Path, numbers: list[int]) -> dict[int, np.ndarray]:
        if path.suffix.lower() in IMAGE_EXT:
            img = read_image(path)
            if img is None:
                raise AgentError("No se pudo leer la imagen.")
            return {n: img for n in numbers}
        stamp, out, missing = path.stat().st_mtime, {}, []
        with self._cache_lock:
            for n in sorted(set(numbers)):
                hit = self._cache.get((str(path), stamp, n))
                if hit is not None:
                    out[n] = hit
                else:
                    missing.append(n)
        if missing:
            cap = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG)
            try:
                for n in missing:
                    cap.set(cv2.CAP_PROP_POS_FRAMES, n - 1)
                    ok, fr = cap.read()
                    if ok and fr is not None:
                        out[n] = fr
            finally:
                cap.release()
            with self._cache_lock:
                for n in missing:
                    if n in out:
                        self._cache[(str(path), stamp, n)] = out[n]
                while len(self._cache) > 12:
                    self._cache.popitem(last=False)
        if not out:
            raise AgentError("No se pudo leer ese cuadro del video.")
        return out

    # ------------------------------------------------------------------ privacidad
    def protect(self, path: Path, rec: dict | None, frame: np.ndarray, flagged: bool = False) -> np.ndarray:
        """Aplica agente.personas antes de que una imagen salga hacia un modelo externo."""
        rule = str(self.cfg.get("personas", "proteger"))
        if rule == "permitir":
            return frame
        in_people = path.parent.name in self.review.people_dirs
        if in_people and rule != "difuminar":
            raise AgentError("Archivo con personas: crAIX no lo entrega al agente (agente.personas: proteger). "
                             "Debe revisarlo una persona en la interfaz.")
        if not (in_people or flagged or ((rec or {}).get("conteo") or {}).get("con_persona")):
            return frame
        self.require_idle("Difuminar personas")
        out = frame.copy()
        h, w = out.shape[:2]
        for d in self._detect(frame, 0.1):
            if d["category"] != PERSON:
                continue
            x, y, bw, bh = d["bbox"]
            x1, y1 = max(0, int((x - 0.05 * bw) * w)), max(0, int((y - 0.05 * bh) * h))
            x2, y2 = min(w, int((x + 1.05 * bw) * w) + 1), min(h, int((y + 1.05 * bh) * h) + 1)
            sub = out[y1:y2, x1:x2]
            tiny = cv2.resize(sub, (6, 6), interpolation=cv2.INTER_AREA)
            out[y1:y2, x1:x2] = cv2.resize(tiny, (x2 - x1, y2 - y1), interpolation=cv2.INTER_NEAREST)
        return out

    # ------------------------------------------------------------------ MegaDetector a pedido
    def require_idle(self, what: str) -> None:
        if self.jobs.is_running() or self.stage3.is_running():
            raise AgentError(f"{what} usa la GPU y crAIX esta procesando; intente cuando termine.")

    def _detect(self, bgr: np.ndarray, threshold: float) -> list[dict]:
        rgb = Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
        return self.jobs.detector().detect(rgb, "agente", threshold=threshold).detections

    def detect_animals(self, frame: np.ndarray, threshold: float, region: list[float] | None = None,
                       tiled: bool = False) -> list[dict]:
        """
        MegaDetector con otra configuracion: umbral bajo, solo una region (acercamiento) o por teselas 2x2 con
        traslape, que ayuda con animales pequeños. Devuelve recuadros relativos al cuadro completo.
        """
        base = check_region(region) if region else [0.0, 0.0, 1.0, 1.0]
        views = [base]
        if tiled:
            x, y, w, h = base
            views += [[x + i * 0.4 * w, y + j * 0.4 * h, 0.6 * w, 0.6 * h] for i in (0, 1) for j in (0, 1)]
        fh, fw = frame.shape[:2]
        found = []
        for vx, vy, vw, vh in views:
            sub = frame[int(vy * fh):int((vy + vh) * fh), int(vx * fw):int((vx + vw) * fw)]
            if min(sub.shape[:2]) < 8:
                continue
            for d in self._detect(sub, threshold):
                if d["category"] == ANIMAL:
                    x, y, w, h = d["bbox"]
                    found.append({"category": ANIMAL, "conf": round(float(d["conf"]), 4),
                                  "bbox": [round(v, 4) for v in (vx + x * vw, vy + y * vh, w * vw, h * vh)]})
        kept: list[dict] = []
        for d in dedupe(found, 0.9):               # ya viene de mayor a menor confianza
            if all(iou(d["bbox"], k["bbox"]) < 0.5 for k in kept):
                kept.append(d)
        return kept

    def snap(self, frame: np.ndarray, bbox: list[float]) -> dict | None:
        """Busca con MegaDetector, cerca del recuadro propuesto, la caja que mejor le corresponde."""
        x, y, w, h = bbox
        rx, ry = max(0.0, x - w / 2), max(0.0, y - h / 2)
        region = [rx, ry, max(0.02, min(1 - rx, 2 * w)), max(0.02, min(1 - ry, 2 * h))]
        best = max(self.detect_animals(frame, 0.05, region), key=lambda d: iou(d["bbox"], bbox), default=None)
        return best if best and iou(best["bbox"], bbox) >= 0.3 else None

    def reanalyze(self, folder: Path, item_id: str, threshold: float, max_frames: int, stop=lambda: False,
                  on_frame=lambda frame, dets, fraction: None) -> dict | None:
        """
        Segunda pasada de MegaDetector con umbral bajo: trayectorias que no corresponden a ningun individuo ya
        registrado. No modifica nada. Devuelve None si `stop()` pide soltar la GPU.
        """
        path = self.path(folder, item_id)
        rec = self.record(folder, path)
        info = self.info(path)
        containment = float(self.settings.section("video").get("dedupe_containment", 0.9))
        person = 0.0
        if info["tipo"] == "imagen":
            frame = self.frames(path, [0])[0]
            dets = self._detect(frame, threshold)
            tracks = [[[0, *d["bbox"], d["conf"]]] for d in dedupe([d for d in dets if d["category"] == ANIMAL], containment)]
            person = max([d["conf"] for d in dets if d["category"] == PERSON], default=0.0)
            step, analyzed = 1, 1
            on_frame(frame, dets, 1.0)
        else:
            fps = info["fps"]
            step = max(1, math.ceil(info["cuadros"] / max(1, max_frames)))
            gap = float(self.settings.section("video").get("track_max_gap_seconds", 1.5)) * fps
            tracker = Tracker(max_gap_frames=max(int(gap), step * 3), min_hits=2)
            cap = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG)
            n = analyzed = 0
            try:
                while cap.grab():
                    n += 1
                    if (n - 1) % step:
                        continue
                    if stop():
                        return None
                    ok, frame = cap.retrieve()
                    if not ok:
                        break
                    dets = self._detect(frame, threshold)
                    analyzed += 1
                    on_frame(frame, dets, n / max(info["cuadros"], 1))
                    person = max([person] + [d["conf"] for d in dets if d["category"] == PERSON])
                    tracker.update(dedupe([d for d in dets if d["category"] == ANIMAL], containment), n)
            finally:
                cap.release()
            tracks = [t.boxes for t in tracker.confirmed()]
        return {"umbral": threshold, "cuadros_analizados": analyzed, "paso": step,
                **unregistered(ReviewService.animals_of(rec), tracks, info["tipo"] == "imagen", info["fps"], step * 2),
                "persona": round(person, 3)}

    def analyze_loose(self, path: Path, threshold: float, max_frames: int, engine=None) -> dict:
        """Archivo suelto (adjunto): deteccion, conteo y especie en este equipo, sin moverlo ni registrarlo."""
        self.require_idle("Analizar el adjunto")
        if path.suffix.lower() not in VIDEO_EXT | IMAGE_EXT:
            raise AgentError("Solo fotos y videos. Para tablas y textos use read_generated_file.")
        info = self.info(path)
        numbers = [0] if info["tipo"] == "imagen" else \
            list(range(1, max(info["cuadros"], 1) + 1, max(1, math.ceil(info["cuadros"] / max(1, max_frames)))))
        best, most, people, seen = None, 0, 0.0, 0
        cap = None if info["tipo"] == "imagen" else cv2.VideoCapture(str(path), cv2.CAP_FFMPEG)
        try:
            pos = 0
            for n in numbers:
                if cap is None:
                    frame = self.frames(path, [0])[0]
                else:
                    while pos < n and cap.grab():
                        pos += 1
                    ok, frame = cap.retrieve()
                    if pos < n or not ok:
                        break
                seen += 1
                dets = self._detect(frame, threshold)
                people = max([people] + [d["conf"] for d in dets if d["category"] == PERSON])
                animals = dedupe([d for d in dets if d["category"] == ANIMAL], 0.9)
                most = max(most, len(animals))
                for d in animals:
                    score = d["conf"] * d["bbox"][2] * d["bbox"][3]
                    if best is None or score > best[0]:
                        best = (score, n, d, self.new_crop(frame, d["bbox"]).copy())
        finally:
            if cap is not None:
                cap.release()
        out = {**info, "cuadros_analizados": seen, "maximo_simultaneo": most, "persona": round(float(people), 3),
               "mejor": None if best is None else {"cuadro": best[1], "segundo": self.second_of(info, best[1]),
                                                   "confianza": round(float(best[2]["conf"]), 3), "recuadro": [round(float(v), 4) for v in best[2]["bbox"]]}}
        if best is not None and engine is not None:
            import tempfile
            from ..species.classifier import SpeciesClassifier
            with tempfile.TemporaryDirectory(prefix="craix_") as tmp:
                crop = Path(tmp) / "recorte.jpg"
                crop.write_bytes(encode(best[3], 4096, 95)[0])
                labels, scores = engine.classifier().predict([SpeciesClassifier.preprocess(crop)])[0]
            tax = engine.taxonomy()
            out["especie_top5"] = [{"nombre_comun": tax.taxon(c).nombre_comun, "nombre_cientifico": tax.taxon(c).nombre_cientifico,
                                    "puntaje": round(float(s), 3)} for c, s in zip(labels, scores)]
        return out

    # ------------------------------------------------------------------ imagenes para el agente
    def known_boxes(self, rec: dict | None, info: dict, frame_no: int) -> list[tuple[int, list[float]]]:
        """Recuadro de cada individuo registrado en ese cuadro (id, recuadro)."""
        out = []
        gap = float(self.settings.section("video").get("track_max_gap_seconds", 1.5))
        for k, a in enumerate(ReviewService.animals_of(rec)):
            b = a.get("megadetector_bbox") if info["tipo"] == "imagen" else \
                box_at(a, frame_no, info["fps"], gap * info["fps"])
            if b:
                out.append((a.get("animal_id", k + 1), list(b)))
        return out

    def view(self, folder: Path, item_id: str, frames: list[int], boxes: bool = True, with_grid: bool = False,
             region: list[float] | None = None, extra: list[tuple[list[float], str, tuple]] | None = None,
             flagged: bool = False) -> list[dict]:
        path = self.path(folder, item_id)
        rec, info = self.record(folder, path), self.info(path)
        got = self.frames(path, frames)
        out = []
        for n in frames:
            if n not in got:
                continue
            img = self.protect(path, rec, got[n], flagged)
            marks = [(b, f"a{i}", _bgr(color(i))) for i, b in self.known_boxes(rec, info, n)] if boxes else []
            img = draw(img, marks + (extra or []))
            if region:
                x, y, w, h = check_region(region)
                H, W = img.shape[:2]
                img = img[int(y * H):int((y + h) * H), int(x * W):int((x + w) * W)]
            if with_grid:
                img = grid(img)
            jpeg, w_, h_ = encode(img, int(self.cfg["imagen_max"]), int(self.cfg["jpeg_calidad"]))
            out.append({"cuadro": n, "segundo": self.second_of(info, n), "ancho": w_, "alto": h_, "jpeg": jpeg,
                        **({"region": region} if region else {})})
        return out

    def contact_sheet(self, folder: Path, item_id: str, count: int, start: float | None, end: float | None,
                      boxes: bool, flagged: bool = False) -> tuple[bytes, dict]:
        path = self.path(folder, item_id)
        rec, info = self.record(folder, path), self.info(path)
        if info["tipo"] != "video":
            raise AgentError("El mosaico es para videos; para una foto use get_original_image.")
        count = max(2, min(int(count), 25))
        s0 = max(0.0, float(start or 0))
        s1 = min(info["duracion_s"], float(end) if end is not None else info["duracion_s"])
        if s1 <= s0:
            raise AgentError("El intervalo del mosaico no es valido.")
        nums = sorted({self.frame_of(info, s0 + (s1 - s0) * (i + 0.5) / count) for i in range(count)})
        got = self.frames(path, nums)
        tiles = []
        for n in nums:
            if n in got:
                img = self.protect(path, rec, got[n], flagged)
                if boxes:
                    img = draw(img, [(b, f"a{i}", _bgr(color(i))) for i, b in self.known_boxes(rec, info, n)])
                tiles.append((img, f"c{n} {self.second_of(info, n):.1f}s"))
        cols = math.ceil(math.sqrt(len(tiles)))
        tw = int(self.cfg["imagen_max"]) // cols
        sheet = mosaic(tiles, cols, tw, max(40, round(tw * info["alto"] / max(info["ancho"], 1))))
        jpeg, w, h = encode(sheet, int(self.cfg["imagen_max"]), int(self.cfg["jpeg_calidad"]))
        return jpeg, {**info, "id": item_id, "cuadros_mostrados": nums, "ancho_mosaico": w, "alto_mosaico": h}

    def crop(self, folder: Path, crop_id: str, rec: dict | None = None, flagged: bool = False) -> np.ndarray:
        path = self.path(folder, crop_id, crop=True)
        img = read_image(path)
        if img is None:
            raise AgentError("No se pudo leer el recorte.")
        return self.protect(path, rec, img, flagged)

    def new_crop(self, frame: np.ndarray, bbox: list[float]) -> np.ndarray:
        """Mismo recorte que la Etapa 1 (margen roi.scale_factor)."""
        c = expanded_crop(frame, bbox, float(self.settings.section("roi")["scale_factor"]))
        if c.size == 0 or min(c.shape[:2]) < 8:
            raise AgentError("El recorte resulta demasiado pequeño.")
        return c

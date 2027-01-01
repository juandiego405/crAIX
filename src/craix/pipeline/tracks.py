"""
Recorrido detallado de cada animal para el resumen (Etapa 4).

En la Etapa 1 MegaDetector analiza un cuadro de cada 3 a 15 (salto adaptable) porque lo importante es
separar y contar rapido. Para ver el recuadro siguiendo al animal "como en vivo", cuando la persona abre
un video en «Resumen» crAIX vuelve a pasar MegaDetector sobre ese video, ahora cada 2 cuadros (cada 4 en
CPU), sigue a cada animal con el mismo tracker y empareja cada trayectoria con los animales ya guardados
(por solapamiento con su recuadro en el cuadro de su recorte). El resultado se guarda en
video_detections.json ("trayectoria" de cada animal y "recorrido" del registro) y no se vuelve a calcular.
No cambia especies, conteos ni revisiones.
"""

from __future__ import annotations

import datetime as dt
import threading
import time
from pathlib import Path

import cv2
from PIL import Image

from ..config import Settings
from ..detection.megadetector import ANIMAL
from ..detection.tracking import Tracker, dedupe, iou
from ..logging_setup import get_logger
from ..review.service import ReviewService
from ..storage import detections_json
from ..storage.escritor import claim

logger = get_logger(__name__)
VERSION = 1


class _Interrupted(Exception):
    """La Etapa 1 arranco mientras se calculaba un recorrido: se suelta la GPU y se reintenta despues."""


class _Left(Exception):
    """La persona paso a otro video."""


WAIT_S = 2.5          # cuanto debe quedarse en un video antes de calcular su recorrido


def _key(data_folder: Path, vid: str) -> str:
    return f"{detections_json._norm(data_folder)}|{vid}"


def match_tracks(animals: list[dict], tracks: list[list[list[float]]], tol_frames: int) -> dict[int, int]:
    """
    Empareja cada animal guardado (cuadro y recuadro de su recorte) con la trayectoria nueva que mas se
    solapa con ese recuadro cerca de ese cuadro. Devuelve {indice_animal: indice_trayectoria}.
    """
    pairs = []
    for ai, a in enumerate(animals):
        bbox, fr = a.get("megadetector_bbox"), a.get("frame_number")
        if not bbox or fr is None:
            continue
        for ti, boxes in enumerate(tracks):
            near = [b for b in boxes if abs(b[0] - fr) <= tol_frames]
            if not near:
                continue
            best = max(iou(b[1:5], bbox) for b in near)
            if best >= 0.25:
                pairs.append((best, ai, ti))
    pairs.sort(reverse=True)
    used_a, used_t, out = set(), set(), {}
    for _, ai, ti in pairs:
        if ai in used_a or ti in used_t:
            continue
        used_a.add(ai)
        used_t.add(ti)
        out[ai] = ti
    return out


class TrackRefiner:
    def __init__(self, settings: Settings, jobs):
        self.settings = settings
        self.jobs = jobs                      # JobManager: comparte MegaDetector con la Etapa 1
        self._lock = threading.Lock()
        self._queue: list[tuple[Path, str]] = []
        self._wanted: list[str] = []
        self._asked = 0.0
        self._status: dict[str, dict] = {}
        self._thread: threading.Thread | None = None
        self._wake = threading.Event()
        self.hold = lambda: False             # el analisis de comportamiento ocupa la tarjeta grafica

    # ------------------------------------------------------------------ cola
    def request(self, data_folder: Path, vids: list[str]) -> dict:
        """Pide el recorrido de uno o varios videos, en ese orden. Lo pedido antes se olvida: la persona ya paso a otro video, y al aprobar
        muchos seguidos la tarjeta grafica se quedaba minutos calculando recorridos que nadie estaba mirando."""
        with self._lock:
            for old in self._queue:
                self._status.pop(_key(*old), None)
            self._queue, self._wanted, self._asked = [], [_key(data_folder, v) for v in vids], time.monotonic()
            for vid in vids:
                k = _key(data_folder, vid)
                if (self._status.get(k) or {}).get("status") in ("listo", "procesando"):
                    continue
                self._queue.append((data_folder, vid))
                self._status[k] = {"status": "en_cola", "progress": 0.0}
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._loop, name="craix-recorridos", daemon=True)
                self._thread.start()
        self._wake.set()
        return self.status(data_folder, vids[0]) if vids else {}

    def release(self) -> None:
        """Suelta el video que se este leyendo: se va a mover de carpeta."""
        with self._lock:
            for old in self._queue:
                self._status.pop(_key(*old), None)
            self._queue, self._wanted = [], [""]

    def busy(self) -> bool:
        with self._lock:
            return bool(self._queue) or any(v.get("status") == "procesando" for v in self._status.values())

    def status(self, data_folder: Path, vid: str) -> dict:
        with self._lock:
            return dict(self._status.get(_key(data_folder, vid), {"status": "sin_pedir", "progress": 0.0}))

    def _loop(self) -> None:
        while True:
            with self._lock:
                rest = WAIT_S - (time.monotonic() - self._asked) if self._queue else 0
                item = self._queue.pop(0) if self._queue and rest <= 0 else None
                if item:
                    self._status.setdefault(_key(*item), {})["status"] = "procesando"
            if rest > 0:                                 # solo si se queda en el video: al pasar rapido no vale la pena empezar
                time.sleep(min(rest, 0.2))
                continue
            if item is None:
                self._wake.clear()
                if not self._wake.wait(timeout=60):
                    return
                continue
            # No compite por la GPU ni por los archivos con la Etapa 1.
            while self.jobs.is_running() or self.hold():
                self._set(item, status="esperando")
                time.sleep(1.0)
            self._set(item, status="procesando", progress=0.0)
            try:
                self.refine(*item)
                self._set(item, status="listo", progress=1.0)
            except _Left:
                with self._lock:
                    self._status.pop(_key(*item), None)
                    if _key(*item) in self._wanted:      # volvio a el mientras se soltaba
                        self._queue.insert(0, item)
            except _Interrupted:
                with self._lock:
                    self._queue.append(item)
                self._set(item, status="esperando", progress=0.0)
            except Exception as exc:     # el video queda con su recorrido anterior
                logger.warning(f"No se pudo calcular el recorrido de {item[1]}: {exc}")
                self._set(item, status="error", message=str(exc))

    def _set(self, item, **kw) -> None:
        with self._lock:
            self._status.setdefault(_key(*item), {}).update(kw)

    # ------------------------------------------------------------------ calculo
    def step_for(self, device_name: str) -> int:
        cfg = self.settings.section("video")
        return int(cfg.get("summary_track_step_cpu" if "CPU" in device_name.upper() else "summary_track_step", 2 if "CPU" not in device_name.upper() else 4))

    def refine(self, data_folder: Path, vid: str) -> int:
        json_path = data_folder / self.settings.output["detections_json"]
        video = detections_json._norm(data_folder / vid)
        rec = next((r for r in detections_json.load(json_path)
                    if detections_json._norm(r.get("video_filepath", "")) == video), None)
        if rec is None or rec.get("media_type", "video") != "video":
            raise ValueError("Ese archivo no es un video con animales.")
        if (rec.get("recorrido") or {}).get("version") == VERSION:
            return 0
        claim(data_folder)                       # antes de calcular lo que no se podria guardar

        detector = self.jobs.detector()
        step = max(1, self.step_for(getattr(detector, "device_name", "CPU")))
        cap = cv2.VideoCapture(str(data_folder / vid), cv2.CAP_FFMPEG)
        if not cap.isOpened():
            raise ValueError("No se pudo abrir el video.")
        fps = cap.get(cv2.CAP_PROP_FPS) or 20.0
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        vcfg = self.settings.section("video")
        tracker = Tracker(max_gap_frames=int(float(vcfg.get("track_max_gap_seconds", 1.5)) * fps),
                          min_hits=int(vcfg.get("track_min_hits", 2)))
        containment = float(vcfg.get("dedupe_containment", 0.9))
        counter = 0
        t0 = time.time()
        try:
            while cap.grab():
                counter += 1                         # mismo numero de cuadro que la Etapa 1 (desde 1)
                if counter % step:
                    continue
                if self.jobs.is_running():
                    raise _Interrupted()
                if self._wanted and _key(data_folder, vid) not in self._wanted:
                    raise _Left()
                ok, frame = cap.retrieve()
                if not ok:
                    break
                rgb = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
                det = detector.detect(rgb, Path(vid).name)
                animals = dedupe([d for d in det.detections if d["category"] == ANIMAL], containment)
                tracker.update(animals, counter)
                if total:
                    self._set((data_folder, vid), progress=min(counter / total, 0.99))
        finally:
            cap.release()

        tracks = [t.boxes for t in tracker.confirmed()]
        stamp = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        def fn(records):
            for r in records:
                if detections_json._norm(r.get("video_filepath", "")) != video:
                    continue
                animals = ReviewService.animals_of(r)
                matched = match_tracks(animals, tracks, tol_frames=max(step * 2, int(fps * 0.25)))
                for ai, ti in matched.items():
                    animals[ai]["trayectoria"] = tracks[ti]
                r["recorrido"] = {"version": VERSION, "paso": step, "fecha": stamp,
                                  "emparejados": len(matched), "trayectorias": len(tracks)}
                return len(matched)
            return 0

        n = detections_json.update(json_path, fn, files=[data_folder / vid])
        logger.info(f"Recorrido de {Path(vid).name}: {len(tracks)} trayectorias, {n} emparejadas con los "
                    f"animales guardados (1 de cada {step} cuadros, {time.time() - t0:.1f} s).")
        return n

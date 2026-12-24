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

logger = get_logger(__name__)
VERSION = 1


class _Interrupted(Exception):
    """La Etapa 1 arranco mientras se calculaba un recorrido: se suelta la GPU y se reintenta despues."""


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
        self._status: dict[str, dict] = {}
        self._thread: threading.Thread | None = None
        self._wake = threading.Event()

    # ------------------------------------------------------------------ cola
    def request(self, data_folder: Path, vids: list[str]) -> dict:
        """Pide el recorrido de uno o varios videos; el primero pasa al frente de la cola."""
        with self._lock:
            for i, vid in enumerate(vids):
                k = _key(data_folder, vid)
                st = self._status.get(k)
                if st and st["status"] in ("listo", "procesando"):
                    continue
                item = (data_folder, vid)
                if item in self._queue:
                    self._queue.remove(item)
                if i == 0:
                    self._queue.insert(0, item)
                else:
                    self._queue.append(item)
                self._status[k] = {"status": "en_cola", "progress": 0.0}
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._loop, name="craix-recorridos", daemon=True)
                self._thread.start()
        self._wake.set()
        return self.status(data_folder, vids[0]) if vids else {}

    def busy(self) -> bool:
        with self._lock:
            return bool(self._queue) or any(v.get("status") == "procesando" for v in self._status.values())

    def status(self, data_folder: Path, vid: str) -> dict:
        with self._lock:
            return dict(self._status.get(_key(data_folder, vid), {"status": "sin_pedir", "progress": 0.0}))

    def _loop(self) -> None:
        while True:
            with self._lock:
                item = self._queue.pop(0) if self._queue else None
            if item is None:
                self._wake.clear()
                if not self._wake.wait(timeout=60):
                    return
                continue
            # No compite por la GPU ni por los archivos con la Etapa 1.
            while self.jobs.is_running():
                self._set(item, status="esperando")
                time.sleep(1.0)
            self._set(item, status="procesando", progress=0.0)
            try:
                self.refine(*item)
                self._set(item, status="listo", progress=1.0)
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

        n = detections_json.update(json_path, fn)
        logger.info(f"Recorrido de {Path(vid).name}: {len(tracks)} trayectorias, {n} emparejadas con los "
                    f"animales guardados (1 de cada {step} cuadros, {time.time() - t0:.1f} s).")
        return n

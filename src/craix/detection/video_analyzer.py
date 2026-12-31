"""
Analisis de un video con MegaDetector.

Es la misma logica que ya estaba en produccion (Testing_model/scripts/utils/video_classifier.py):
  * un hilo lee frames en segundo plano y salta frames de forma dinamica;
  * el salto aumenta cuando no hay animales (videos largos vacios terminan rapido)
    y vuelve al valor inicial cuando aparece un animal;
  * se requieren N detecciones de animal para confirmar el video;
  * tras confirmar, se sigue buscando durante un periodo de gracia el mejor ROI
    (score = confianza x area relativa de la caja);
  * si aparece una persona (en dos cuadros) se detiene el analisis; si aun no habia un animal confirmado, no cuenta como fauna.
Conteo de individuos (video.count_individuals, activo por defecto): en vez de parar tras el periodo de
gracia se recorre el video completo, se sigue a cada animal entre cuadros (tracking.py) y se guarda el
mejor recorte de cada uno; el conteo es el maximo de animales vistos a la vez.
La unica diferencia es que, en vez de abrir una ventana de OpenCV, el frame anotado
se entrega a un callback para mostrarlo dentro de la interfaz.
"""

from __future__ import annotations

import queue
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import cv2
import numpy as np
from PIL import Image

from ..logging_setup import get_logger
from ..pipeline.rendimiento import Performance
from .drawing import draw_boxes
from .megadetector import ANIMAL, Detector, FrameResult
from .tracking import Track, Tracker, dedupe, max_simultaneous

logger = get_logger(__name__)

FrameCallback = Callable[[np.ndarray, list[dict], int, int], None]  # frame, detecciones, n_frame, total


PERSON_FRAMES = 2          # lo mismo que se le pide a un animal
READ_ENOUGH = 0.9          # la camara puede anunciar algun cuadro de mas; por debajo de esto el archivo esta cortado o dañado


@dataclass
class BestDetection:
    frame: np.ndarray | None = None
    detection: dict | None = None
    frame_number: int = -1
    score: float = 0.0


@dataclass
class VideoAnalysis:
    opened: bool
    has_animals: bool = False
    animal_detections: int = 0
    human_detections: int = 0
    frames_analyzed: int = 0
    total_frames: int = 0
    best: BestDetection = field(default_factory=BestDetection)
    cancelled: bool = False
    # conteo de individuos
    animals: list[Track] = field(default_factory=list)   # una trayectoria por animal, mejor recorte primero
    counts: list[int] = field(default_factory=list)      # animales por cuadro analizado
    max_simultaneous: int = 0
    frame_max_simultaneous: int = -1
    fps: float = 0.0
    # senales debiles (bajo el umbral): no deciden nada, solo avisan de posibles omitidos
    faint_tracks: list[list[list[float]]] = field(default_factory=list)
    faint_person: float = 0.0
    max_gap: int = 0
    frames_read: int = 0            # hasta que cuadro se pudo leer
    incomplete: bool = False        # el archivo se corto antes de su final: no ver animales ahi no significa que no haya


def _reader(cap, frames: queue.Queue, stop: threading.Event, first_skip: int, plan: list[int], max_queue: int, read: list[int], perf: Performance) -> None:
    """
    Lee frames en segundo plano y conserva el numero real de cada frame.
    Los frames que se saltan solo se avanzan con grab() (sin convertirlos a imagen), y la conversion
    a RGB/PIL se hace aqui, en paralelo con la inferencia, igual que en la version original.

    Que cuadros se analizan no depende de la velocidad del equipo: `plan[i]` es el salto que se decidio al analizar el cuadro i, y se
    aplica siempre `max_queue + 1` cuadros despues. Es lo mas pronto que se puede sin que el modelo espere (es lo que ya va leido con la
    cola llena). Antes se aplicaba «apenas se viera», y un equipo mas lento leyendo analizaba otros cuadros del mismo video.
    """
    skip, taken = first_skip, 0
    counter, spent = 0, 0.0                              # solo lo que cuesta leer, no lo que espera a que haya campo
    while not stop.is_set():
        if frames.qsize() >= max_queue:
            time.sleep(0.005)
            continue
        t0 = time.perf_counter()
        if not cap.grab():
            break
        counter += 1
        read[0] = counter
        if counter % skip != 0:
            spent += time.perf_counter() - t0
            continue
        ok, frame = cap.retrieve()
        if not ok:
            read[0] = counter - 1
            break
        rgb = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        perf.add("lectura", t0 - spent)
        spent = 0.0
        frames.put((frame, rgb, counter))
        taken += 1
        due = taken - (max_queue + 1)
        while due >= len(plan) and not stop.is_set():    # casi nunca espera: con la cola llena ya esta decidido
            time.sleep(0.001)
        if 0 <= due < len(plan):
            skip = plan[due]
    stop.set()


class VideoAnalyzer:
    def __init__(self, detector: Detector, video_cfg: dict, perf: Performance | None = None):
        self.detector = detector
        self.perf = perf or Performance()
        self.initial_skip = int(video_cfg["initial_skip_rate"])
        self.max_skip = int(video_cfg["max_skip_rate"])
        self.frames_to_increase = int(video_cfg["frames_to_increase_skip"])
        self.detections_to_confirm = int(video_cfg["detections_to_confirm"])
        self.grace_seconds = float(video_cfg["grace_period_seconds"])
        self.queue_size = int(video_cfg["queue_size"])
        self.count_individuals = bool(video_cfg.get("count_individuals", True))
        self.track_gap_seconds = float(video_cfg.get("track_max_gap_seconds", 1.5))
        self.track_min_hits = int(video_cfg.get("track_min_hits", 2))
        self.count_min_frames = int(video_cfg.get("count_min_frames", 2))
        self.dedupe_containment = float(video_cfg.get("dedupe_containment", 0.9))
        # Mientras el numero de animales no cambia, el salto crece (un animal quieto 30 s no necesita
        # analizarse 1 de cada 3 cuadros); vuelve al inicial apenas cambia el conteo o entra un animal.
        self.count_max_skip = int(video_cfg.get("count_max_skip_rate", 15))
        self.count_stable_frames = int(video_cfg.get("count_stable_frames", 5))

    def analyze(self, video_path: Path, on_frame: FrameCallback | None = None,
                cancel: threading.Event | None = None, faint: float | None = None) -> VideoAnalysis:
        """`faint`: umbral bajo para anotar, con la misma inferencia, lo que MegaDetector vio con poca confianza."""
        cap = cv2.VideoCapture(str(video_path), cv2.CAP_FFMPEG)
        if not cap.isOpened():
            logger.error(f"No se pudo abrir el video: {video_path.name}")
            return VideoAnalysis(opened=False)

        fps = cap.get(cv2.CAP_PROP_FPS) or 30
        result = VideoAnalysis(opened=True, total_frames=int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0), fps=fps)
        grace_frames = int(self.grace_seconds * fps)
        tracker = Tracker(max_gap_frames=int(self.track_gap_seconds * fps), min_hits=self.track_min_hits)
        weak = Tracker(max_gap_frames=max(tracker.max_gap, self.max_skip * 3), min_hits=2)
        last_seen = 0
        lone = None                 # el cuadro mas claro con animal: si no alcanza a confirmar el video, queda como senal
        frame_numbers: list[int] = []
        last_count, stable = -1, 0

        skip_rate = [self.initial_skip]
        empty_streak = 0
        confirmed_at = -1

        read, to_the_end = [0], False
        plan: list[int] = []        # el salto decidido tras cada cuadro analizado (ver _reader)
        perf = self.perf
        # La cola no se achica para ahorrar memoria: cuantos cuadros van por adelantado decide cuales se analizan despues de cambiar el
        # salto, y con ella el conteo (con 4 en vez de 16, un video real paso de 5 animales a 4).
        perf.queue = self.queue_size
        frames: queue.Queue = queue.Queue(maxsize=self.queue_size)
        stop = threading.Event()
        reader = threading.Thread(target=_reader, args=(cap, frames, stop, self.initial_skip, plan, self.queue_size, read, perf), daemon=True)
        reader.start()

        try:
            while reader.is_alive() or not frames.empty():
                if cancel is not None and cancel.is_set():
                    result.cancelled = True
                    break
                perf.seen(frames.qsize())
                t0 = time.perf_counter()
                try:
                    frame, rgb, frame_no = frames.get(timeout=1)
                except queue.Empty:
                    continue
                t0 = perf.add("espera", t0)

                if (not self.count_individuals and confirmed_at != -1
                        and frame_no > confirmed_at + grace_frames):
                    break

                if faint is None:
                    det = self.detector.detect(rgb, video_path.name)
                    t0 = perf.add("modelo", t0)
                else:
                    low = self.detector.detect(rgb, video_path.name, threshold=min(faint, self.detector.threshold))
                    t0 = perf.add("modelo", t0)
                    det = low.split(self.detector.threshold)
                if det.has_person:                       # la mochila o el brazo de la persona no son fauna, como en las fotos
                    det = FrameResult([d for d in det.detections if d["category"] != ANIMAL] + det.animals_apart_from_people())
                if faint is not None:
                    weak.update(dedupe(low.animals(), self.dedupe_containment), frame_no)
                    result.faint_person = max([result.faint_person] + [d["conf"] for d in low.people()])
                    result.max_gap, last_seen = max(result.max_gap, frame_no - last_seen), frame_no
                result.frames_analyzed += 1
                shown = det.detections
                if self.count_individuals:
                    animals = dedupe(det.animals(), self.dedupe_containment)
                    result.counts.append(len(animals))
                    frame_numbers.append(frame_no)
                    pairs = tracker.update(animals, frame_no, frame)
                    labelled = [{**d, "track": t.id} for d, t in pairs]
                    shown = labelled + [d for d in det.detections if d["category"] != ANIMAL]
                    new_animal = any(t.hits == 1 for _, t in pairs)
                    n = len(animals)
                    if n and n == last_count and not new_animal:
                        stable += 1
                        if stable >= self.count_stable_frames:
                            skip_rate[0] = min(skip_rate[0] + self.initial_skip, self.count_max_skip)
                            stable = 0
                    elif n:
                        skip_rate[0] = self.initial_skip
                        stable = 0
                    last_count = n

                if det.has_animal:
                    result.animal_detections += 1
                    top = max(det.animals(), key=lambda d: d["conf"])
                    if lone is None or top["conf"] > lone[5]:
                        lone = [frame_no, *top["bbox"], top["conf"]]
                    if not self.count_individuals:   # en modo conteo el salto lo maneja el bloque de arriba
                        skip_rate[0] = self.initial_skip
                    empty_streak = 0

                    if result.animal_detections >= self.detections_to_confirm and confirmed_at == -1:
                        confirmed_at = frame_no
                        logger.debug(f"Animal confirmado en frame ~{frame_no}; periodo de gracia.")

                    if confirmed_at != -1:
                        for d in det.animals():
                            _, _, w_rel, h_rel = d["bbox"]
                            score = d["conf"] * (w_rel * h_rel)
                            if score > result.best.score:
                                result.best = BestDetection(frame=frame, detection=d,
                                                            frame_number=frame_no, score=score)
                else:
                    empty_streak += 1
                    if empty_streak >= self.frames_to_increase:
                        skip_rate[0] = min(skip_rate[0] + 1, self.max_skip)
                        empty_streak = 0

                plan.append(skip_rate[0])
                perf.add("seguimiento", t0)
                if on_frame is not None:
                    on_frame(frame, shown, frame_no, result.total_frames)

                if det.has_person:
                    result.human_detections += 1
                    if result.human_detections < PERSON_FRAMES:
                        continue                         # un solo cuadro puede ser un error: no se pierde el animal que venga despues
                    if confirmed_at == -1:
                        # la persona aparece antes de confirmar un animal: es un video de personas
                        result.animal_detections = 0
                        logger.info(f"Persona detectada en {video_path.name} (frame ~{frame_no}); se detiene el analisis.")
                    else:
                        # el animal ya estaba confirmado: el video sigue siendo de fauna (marcado con persona)
                        logger.info(f"Persona detectada en {video_path.name} (frame ~{frame_no}) despues de confirmar "
                                    "un animal; se detiene el analisis y el video queda con animales.")
                    break
            else:
                to_the_end = True
        finally:
            stop.set()
            reader.join(timeout=5)
            cap.release()

        result.frames_read = read[0]
        result.incomplete = to_the_end and (result.frames_analyzed == 0 or read[0] < READ_ENOUGH * result.total_frames)
        result.faint_tracks = [t.boxes for t in weak.confirmed()]
        result.has_animals = (result.animal_detections >= self.detections_to_confirm and not result.cancelled)
        if faint is not None and lone and not result.has_animals and not any(b[0] == lone[0] for t in result.faint_tracks for b in t):
            result.faint_tracks.append([lone])
        if self.count_individuals and result.has_animals:
            self._finish_count(result, tracker, frame_numbers)
        return result

    def _finish_count(self, result: VideoAnalysis, tracker: Tracker, frame_numbers: list[int]) -> None:
        tracks = tracker.confirmed()
        if not tracks:  # animal confirmado pero sin trayectoria estable: se usa la mejor caja vista
            tracks = sorted((t for t in tracker.tracks if t.best_detection is not None),
                            key=lambda t: -t.best_score)[:1]
        tracks.sort(key=lambda t: -t.best_score)  # a1 = mejor recorte del video (como antes)
        result.animals = tracks
        result.max_simultaneous = max(1, max_simultaneous(result.counts, self.count_min_frames))
        for n, frame_no in zip(result.counts, frame_numbers):
            if n >= result.max_simultaneous:
                result.frame_max_simultaneous = frame_no
                break
        best = tracks[0]
        result.best = BestDetection(frame=best.best_image, detection=best.best_detection,
                                    frame_number=best.best_frame_number, score=best.best_score)


def annotate(frame: np.ndarray, detections: list[dict]) -> np.ndarray:
    return draw_boxes(frame.copy(), detections)

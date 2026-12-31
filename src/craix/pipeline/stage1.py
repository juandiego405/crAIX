"""
Etapa 1: deteccion y separacion.

Recorre las camaras (subcarpetas) de la carpeta madre, clasifica cada video e imagen
con MegaDetector, los mueve a detected_* / no_animals_*, guarda el ROI del animal y
escribe video_detections.json (el contrato que consume la Etapa 2 / SpeciesNet).
"""

from __future__ import annotations

import csv
import threading
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from ..config import Settings
from ..detection.drawing import draw_boxes, encode_preview
from ..detection.megadetector import Detector
from ..detection.tracking import dedupe
from ..detection.video_analyzer import VideoAnalyzer
from ..logging_setup import get_logger
from ..storage import detections_json
from ..storage.folders import CameraFolder, FolderManager
from ..storage.metadata import capture_timestamp
from ..storage.roi import expanded_crop, save_roi
from .rendimiento import Performance
from .state import CameraProgress, JobState

logger = get_logger(__name__)


def _read_image(path: Path) -> np.ndarray | None:
    """Lee imagenes con rutas que tengan tildes o espacios (cv2.imread falla en Windows). Una foto cortada se abre con la parte que falta
    en gris: se descarta, porque ahi podria estar el animal."""
    try:
        data = np.fromfile(str(path), dtype=np.uint8)
        raw = data.tobytes()
        if raw[:2] == b"\xff\xd8" and raw.rfind(b"\xff\xd9") < len(raw) // 2:     # la ultima mitad debe traer el cierre del JPEG
            return None
        return cv2.imdecode(data, cv2.IMREAD_COLOR)
    except Exception:
        return None


class Stage1Runner:
    def __init__(self, settings: Settings, detector: Detector, state: JobState,
                 cancel: threading.Event, show_preview: bool = True):
        self.settings = settings
        self.detector = detector
        self.state = state
        self.cancel = cancel
        self.show_preview = show_preview
        self.folders = FolderManager(settings)
        self.perf = state.perf = Performance()
        self.video_analyzer = VideoAnalyzer(detector, settings.section("video"), self.perf)
        # Lo que MegaDetector ve con poca confianza se anota en la misma pasada (posibles omitidos): sin inferencia extra.
        self.faint = float(settings.section("agente").get("umbral_reanalisis", 0.15))
        self._signals: dict[str, dict] = {}
        self._signals_at = time.monotonic()
        self.roi_scale = float(settings.section("roi")["scale_factor"])
        self.image_roi = bool(settings.section("image")["save_roi"])
        video_cfg = settings.section("video")
        self.count_individuals = bool(video_cfg.get("count_individuals", True))
        self.dedupe_containment = float(video_cfg.get("dedupe_containment", 0.9))
        prev = settings.section("preview")
        self._preview_width = int(prev["max_width"])
        self._preview_quality = int(prev["jpeg_quality"])
        self._json_path: Path | None = None

    # ------------------------------------------------------------------ vista en vivo
    # El hilo de inferencia solo deja una referencia al ultimo frame (costo ~0). Otro hilo lo
    # dibuja, lo reduce y lo codifica a JPEG, asi la vista en vivo no frena al modelo.
    def _push_preview(self, frame: np.ndarray, detections: list[dict], force: bool = False) -> None:
        if not self.show_preview:
            return
        with self._preview_lock:
            self.perf.dropped += self._pending_preview is not None        # el modelo va mas rapido que la pantalla: se ve el mas nuevo
            self._pending_preview = (frame, detections, time.perf_counter(), f"{self.state.current_camera}/{self.state.current_file}")
        self._preview_event.set()

    def _preview_loop(self) -> None:
        while not self._preview_stop.is_set():
            if not self._preview_event.wait(timeout=0.5):
                continue
            self._preview_event.clear()
            with self._preview_lock:
                item, self._pending_preview = self._pending_preview, None
            if item is None:
                continue
            frame, detections, since, media = item
            t0 = time.perf_counter()
            h, w = frame.shape[:2]
            if w > self._preview_width:  # reducir primero y dibujar despues: mucho mas barato
                frame = cv2.resize(frame, (self._preview_width, int(h * self._preview_width / w)),
                                   interpolation=cv2.INTER_AREA)
            else:
                frame = frame.copy()
            jpeg = encode_preview(draw_boxes(frame, detections), self._preview_width, self._preview_quality)
            if jpeg:
                self.state.set_frame(jpeg, since)
                self.perf.add("vista", t0)
                self.perf.shown(since, media)

    def _start_preview(self) -> None:
        self._preview_lock = threading.Lock()
        self._preview_event = threading.Event()
        self._preview_stop = threading.Event()
        self._pending_preview = None
        if self.show_preview:
            self._preview_thread = threading.Thread(target=self._preview_loop, name="craix-preview", daemon=True)
            self._preview_thread.start()

    def _stop_preview(self) -> None:
        self._preview_stop.set()
        self._preview_event.set()
        t = getattr(self, "_preview_thread", None)
        if t:
            t.join(timeout=2)
        # Ultimo frame pendiente (por ejemplo, el mejor ROI del ultimo video).
        if self._pending_preview is not None:
            frame, detections, *_ = self._pending_preview
            jpeg = encode_preview(draw_boxes(frame.copy(), detections), self._preview_width, self._preview_quality)
            if jpeg:
                self.state.set_frame(jpeg)

    # ------------------------------------------------------------------ JSON incremental
    def _load_json(self, data_folder: Path) -> None:
        """Termina lo que un apagon dejo a medias y verifica que los registros se puedan leer; si el JSON esta danado lo aparta y empieza uno nuevo."""
        self._json_path = data_folder / self.settings.output["detections_json"]
        if self._json_path.exists() or detections_json.database(self._json_path).exists():
            try:
                detections_json.recover(self._json_path)
                n = len(detections_json.load(self._json_path))
                logger.info(f"Se conservan {n} registros previos de {self._json_path.name}.")
            except ValueError as exc:                        # solo un JSON ilegible: si la base esta ocupada, no se empieza de cero
                backup = self._json_path.with_suffix(f".corrupto_{int(time.time())}.json")
                self._json_path.rename(backup)
                logger.warning(f"{self._json_path.name} no se pudo leer ({exc}); se respaldo como {backup.name}.")

    def _finish(self, path: Path, kind: str, has_animals: bool, has_person: bool, animals: list[dict], count: dict) -> Path:
        """Mueve el archivo a su carpeta y, si tiene animales, guarda su registro en la misma operacion."""
        t0 = time.perf_counter()
        new = self.folders.move(path, kind, has_animals, has_person, log=self._json_path,
                                 record=(lambda dest: self._media_record(kind, path, dest, animals, count)) if animals else None)
        self.perf.add("guardar", t0)
        return new

    def _unreadable(self, path: Path, reason: str, read: int = 0, total: int = 0) -> None:
        """Se queda donde esta y se anota aparte: un archivo que no se pudo ver no es un archivo sin animales."""
        detections_json.note_unreadable(self._json_path, path, reason, read, total)
        logger.error(f"{path.name}: {reason}. No se cuenta como «sin animales»; queda en su carpeta.")

    # ------------------------------------------------------------------ ROI
    def _save_roi(self, frame: np.ndarray, detection: dict, media_path: Path, kind: str,
                  frame_number: int, animal_id: int = 1, ts_info: tuple | None = None) -> dict | None:
        ts, ts_source = ts_info or capture_timestamp(media_path, kind)
        crop = expanded_crop(frame, detection["bbox"], self.roi_scale)
        name = f"{media_path.stem}_f{frame_number}_a{animal_id}_{ts.strftime('%Y%m%d_%H%M%S')}.jpg"
        roi_path = save_roi(crop, self.folders.roi_folder(media_path), name)
        if roi_path is None:
            logger.warning(f"Region de interes vacia en {media_path.name} (animal {animal_id}); no se guardo recorte.")
            return None
        self.state.last_roi = str(roi_path)
        return {
            "root_folder": media_path.parent.name,
            "roi_filepath": str(roi_path),
            "original_media_path": str(media_path),
            "timestamp": ts.isoformat(),
            "timestamp_source": ts_source,
            "frame_number": frame_number,
            "megadetector_confidence": detection["conf"],
            "megadetector_bbox": detection["bbox"],
            "animal_id": animal_id,
        }

    def _save_animals(self, media_path: Path, kind: str, animals: list[tuple[np.ndarray, dict, int, dict]]
                      ) -> list[dict]:
        """
        Guarda un recorte por animal (a1, a2, ...). `animals` = [(cuadro, deteccion, n_cuadro, extra)],
        ordenados con el mejor recorte primero: a1 sigue siendo el recorte principal, como antes.
        """
        t0 = time.perf_counter()
        ts_info = capture_timestamp(media_path, kind)
        saved = []
        for i, (frame, det, frame_no, extra) in enumerate(animals, start=1):
            rec = self._save_roi(frame, det, media_path, kind, frame_no, animal_id=i, ts_info=ts_info)
            if rec:
                rec.update(extra)
                saved.append(rec)
        self.perf.add("recortes", t0)
        return saved

    @staticmethod
    def _media_record(kind: str, media_path: Path, new_path: Path, animals: list[dict], count: dict) -> dict:
        main = {k: v for k, v in animals[0].items() if k not in ("frames", "trayectoria")}
        return {
            "media_type": kind,
            "original_name": media_path.name,
            "video_filepath": str(new_path),
            # Recorte principal (a1): mismo esquema de siempre para la Etapa 2.
            "roi_detection": main,
            # Todos los animales detectados, cada uno con su recorte.
            "animales": [{**a, "roi_filepath": a["roi_filepath"]} for a in animals],
            "conteo": count,
        }

    # ------------------------------------------------------------------ posibles omitidos
    def _note_faint(self, new_path: Path, animals: list[dict], tracks: list, image: bool, person: float,
                    fps: float = 0.0, frames: int = 1, gap: int = 1) -> None:
        """No cambia ninguna decision de la etapa: deja la misma señal que el reanalisis, en _craix_agente/senales.json."""
        from ..agent.evidence import unregistered
        from ..agent.store import now
        try:
            root = self._json_path.parent
            self._signals[new_path.relative_to(root).as_posix()] = {
                "umbral": self.faint, "cuadros_analizados": frames, "paso": gap, "origen": "primera_pasada",
                **unregistered(animals, tracks, image, fps, gap * 2), "persona": round(person, 3), "fecha": now()}
            if time.monotonic() - self._signals_at > 10:         # lo mas que se perderia en un apagon
                self._flush_signals()
        except Exception as exc:                        # es un aviso adicional: nunca detiene la deteccion
            logger.warning(f"No se anotaron las señales debiles de {new_path.name}: {exc}")

    def _flush_signals(self) -> None:
        from ..agent.store import AgentStore
        if self._signals:
            AgentStore(self._json_path.parent).update_table("senales", self._signals)
            self._signals = {}
        self._signals_at = time.monotonic()

    # ------------------------------------------------------------------ actividad
    def _begin(self, name: str, kind: str) -> None:
        self.state.current_file, self.state.current_kind = name, kind
        self.state.current_file_progress = 0.0

    @staticmethod
    def _count(cam: CameraProgress, **increments: int) -> None:
        for key, value in increments.items():
            setattr(cam, key, getattr(cam, key) + value)

    # ------------------------------------------------------------------ video
    def _process_video(self, video: Path, cam: CameraProgress) -> None:
        self._begin(video.name, "video")

        self.state.current_count = 0
        self.state.current_max_count = 0

        last = [time.time()]

        def on_frame(frame, detections, frame_no, total):
            now = time.time()
            dt_ = now - last[0]
            last[0] = now
            if 0 < dt_ < 5:
                inst = 1.0 / dt_
                self.state.inference_fps = inst if not self.state.inference_fps else 0.9 * self.state.inference_fps + 0.1 * inst
            if total:
                self.state.current_file_progress = min(1.0, frame_no / total)
            n = sum(1 for d in detections if d.get("track") is not None)
            self.state.current_count = n
            self.state.current_max_count = max(self.state.current_max_count, n)
            self._push_preview(frame, detections)

        t0 = time.time()
        analysis = self.video_analyzer.analyze(video, on_frame=on_frame, cancel=self.cancel, faint=self.faint)
        elapsed = max(time.time() - t0, 1e-6)
        self.perf.file_done(analysis.frames_read / (analysis.fps or 30), elapsed)
        if analysis.cancelled:
            logger.info(f"Analisis cancelado en {video.name}; el archivo queda sin mover.")
            return
        if not analysis.opened:
            self._unreadable(video, "no se pudo abrir: está dañado o no es un video")
            self._count(cam, errors=1, videos_done=1)
            return

        if analysis.incomplete and not analysis.has_animals:
            self._unreadable(video, f"se cortó en el cuadro {analysis.frames_read} de {analysis.total_frames}", analysis.frames_read, analysis.total_frames)
            self._count(cam, errors=1, videos_done=1)
            return

        animals: list[dict] = []
        if analysis.has_animals and analysis.animals:
            best = analysis.animals[0]
            self._push_preview(best.best_image, [{**best.best_detection, "track": best.id}], force=True)
            animals = self._save_animals(video, "video", [
                (t.best_image, t.best_detection, t.best_frame_number,
                 {"track_id": t.id, **{k: v for k, v in t.summary().items() if k != "id"}})
                for t in analysis.animals])
        elif analysis.has_animals and analysis.best.frame is not None:   # count_individuals: false
            self._push_preview(analysis.best.frame, [analysis.best.detection], force=True)
            animals = self._save_animals(video, "video", [
                (analysis.best.frame, analysis.best.detection, analysis.best.frame_number, {})])

        has_person, count = analysis.human_detections > 0, {}
        if animals:
            self._count(cam, rois=len(animals))
            count = {
                "individuos_modelo": analysis.max_simultaneous or 1,
                "metodo": "max_simultaneo" if analysis.animals else "sin_conteo",
                "frame_max_simultaneo": analysis.frame_max_simultaneous,
                "recortes": len(animals),
                "fps": round(analysis.fps, 3),
            }
            if has_person:
                count["con_persona"] = True
            if analysis.incomplete:
                count["incompleto"] = {"leidos": analysis.frames_read, "total": analysis.total_frames}
                logger.warning(f"{video.name} se cortó en el cuadro {analysis.frames_read} de {analysis.total_frames}: puede haber más animales de los contados.")
        new_path = self._finish(video, "video", analysis.has_animals, has_person, animals, count)
        if analysis.has_animals or not has_person:
            self._note_faint(new_path, animals, analysis.faint_tracks, False, analysis.faint_person,
                             analysis.fps, analysis.frames_analyzed, max(1, analysis.max_gap))

        self._count(cam, videos_done=1, videos_animals=int(analysis.has_animals),
                    people=int(analysis.human_detections > 0))
        label = "ANIMAL" if analysis.has_animals else ("PERSONA" if analysis.human_detections else "sin animales")
        if analysis.has_animals and has_person:
            label = "ANIMAL y persona"
        if animals and analysis.animals:
            label += f" ({analysis.max_simultaneous} individuo(s) a la vez, {len(animals)} recorte(s))"
        logger.info(f"[{cam.name}] {video.name} -> {label} "
                    f"({analysis.frames_analyzed} frames analizados de {analysis.total_frames}, "
                    f"{elapsed:.1f} s, {analysis.frames_analyzed / elapsed:.1f} fps de inferencia)")

    # ------------------------------------------------------------------ imagen
    def _process_image(self, image_path: Path, cam: CameraProgress) -> None:
        self._begin(image_path.name, "imagen")
        t0 = time.perf_counter()
        frame = _read_image(image_path)
        self.perf.add("espera", t0)
        if frame is None:
            self._unreadable(image_path, "no se pudo leer completa: está dañada o cortada")
            self._count(cam, errors=1, images_done=1)
            return

        t0 = time.perf_counter()
        low = self.detector.detect(Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)), image_path.name,
                                   threshold=min(self.faint, self.detector.threshold))
        self.perf.add("modelo", t0)
        self.perf.file_done()
        det = low.split(self.detector.threshold)
        self._push_preview(frame, det.detections, force=True)
        # una foto con animal y persona sigue siendo de fauna; las de solo personas van a su propia carpeta
        real_animals = det.animals_apart_from_people()
        has_animals = bool(real_animals)

        animals: list[dict] = []
        found = dedupe(real_animals, self.dedupe_containment) if has_animals else []
        if found and self.image_roi:
            found.sort(key=lambda d: -(d["conf"] * d["bbox"][2] * d["bbox"][3]))
            if not self.count_individuals:
                found = found[:1]
            animals = self._save_animals(image_path, "image", [(frame, d, 0, {}) for d in found])

        count: dict = {}
        if animals:
            self._count(cam, rois=len(animals))
            # Mismo esquema que los videos para que la Etapa 2 lo consuma sin cambios.
            count = {"individuos_modelo": len(found), "metodo": "cajas_en_imagen",
                     "frame_max_simultaneo": 0, "recortes": len(animals)}
            if det.has_person:
                count["con_persona"] = True
        new_path = self._finish(image_path, "image", has_animals, det.has_person, animals, count)
        if has_animals or not det.has_person:
            self._note_faint(new_path, animals, [[[0, *d["bbox"], d["conf"]]] for d in dedupe(low.animals(), self.dedupe_containment)],
                             True, max([d["conf"] for d in low.people()], default=0.0))

        self._count(cam, images_done=1, images_animals=int(has_animals), people=int(det.has_person))
        self.state.current_file_progress = 1.0
        label = "ANIMAL" if has_animals else ("PERSONA" if det.has_person else "sin animales")
        if has_animals and det.has_person:
            label = "ANIMAL y persona"
        logger.info(f"[{cam.name}] {image_path.name} -> {label}")

    # ------------------------------------------------------------------ resumen
    def _write_summary(self, data_folder: Path) -> Path:
        path = data_folder / self.settings.output["summary_csv"]
        new_file = not path.exists()
        with open(path, "a", newline="", encoding="utf-8-sig") as fh:
            writer = csv.writer(fh, delimiter=";")
            if new_file:
                writer.writerow(["fecha_ejecucion", "camara", "videos_procesados", "videos_con_animales",
                                 "imagenes_procesadas", "imagenes_con_animales", "con_personas",
                                 "recortes_roi", "errores", "estado"])
            stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self.state.started_at))
            for c in self.state.cameras:
                writer.writerow([stamp, c.name, c.videos_done, c.videos_animals, c.images_done,
                                 c.images_animals, c.people, c.rois, c.errors, c.status])
        return path

    # ------------------------------------------------------------------ ejecucion
    def _run_items(self, items: list[Path], cam: CameraProgress, fn, done_key: str) -> None:
        """Procesa los videos o imagenes de una camara, uno a la vez."""
        for item in items:
            if self.cancel.is_set():
                break
            try:
                fn(item, cam)
            except Exception as exc:
                self._count(cam, errors=1, **{done_key: 1})
                logger.exception(f"Error procesando {item.name}: {exc}")
            self.state.performance = self.perf.summary()

    # ------------------------------------------------------------------ principal
    def run(self, data_folder: Path, cameras: list[CameraFolder]) -> None:
        from ..lector import parecidos
        parecidos.release()
        self._load_json(data_folder)
        self._start_preview()
        self.perf.start()
        try:
            self.state.cameras = [CameraProgress(name=c.name, videos_total=len(c.pending_videos),
                                                 images_total=len(c.pending_images)) for c in cameras]
            self.state.status = "procesando"

            for cam_folder, cam in zip(cameras, self.state.cameras):
                if self.cancel.is_set():
                    break
                cam.status = "procesando"
                self.state.current_camera = cam.name
                self.folders.ensure_output_folders(cam_folder.path)
                logger.info(f"Camara {cam.name}: {cam.videos_total} videos y {cam.images_total} imagenes pendientes.")
                stray = self.folders.stray_crops(cam_folder.path)
                if stray:
                    logger.warning(f"Camara {cam.name}: se ignoran {len(stray)} recortes sueltos entre las fotos "
                                   f"(p. ej. {stray[0].name}); no son capturas de la camara.")

                self._run_items(cam_folder.pending_videos, cam, self._process_video, "videos_done")
                self._run_items(cam_folder.pending_images, cam, self._process_image, "images_done")

                cam.status = "cancelada" if self.cancel.is_set() else "terminada"

        finally:
            self._stop_preview()
            self.perf.stop()
            try:
                self._flush_signals()
            except Exception as exc:
                logger.warning(f"No se guardaron las señales debiles: {exc}")
        t = self.state.totals()
        elapsed = max(time.time() - self.state.started_at, 1e-6)
        if t["videos_done"]:
            logger.info(f"Rendimiento: {t['videos_done']} videos y {t['images_done']} imagenes en {elapsed / 60:.1f} min "
                        f"({t['videos_done'] / elapsed * 60:.1f} videos/min)")
        self.state.current_file = ""
        summary = self._write_summary(data_folder)
        self.state.outputs = {
            "detections_json": str(self._json_path) if self._json_path else None,
            "summary_csv": str(summary),
        }

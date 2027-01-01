"""Ejecuta un trabajo de la Etapa 1 en segundo plano (uno a la vez) y guarda el modelo en memoria."""

from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from pathlib import Path

from ..config import Settings
from ..detection.megadetector import Detector
from ..logging_setup import CallbackHandler, add_file_handler, get_logger, remove_handler
from ..storage.escritor import claim
from ..storage.folders import FolderManager
from .resources import ResourceMonitor
from .stage1 import Stage1Runner
from .state import CameraProgress, JobState

logger = get_logger(__name__)


class JobBusyError(RuntimeError):
    pass


class JobManager:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._detector: Detector | None = None
        self._detector_lock = threading.Lock()
        self._job: JobState | None = None
        self._thread: threading.Thread | None = None
        self._cancel = threading.Event()

    # ------------------------------------------------------------------ modelo
    def detector(self) -> Detector:
        with self._detector_lock:
            if self._detector is None:
                det_cfg = self.settings.section("detector")
                self._detector = Detector(self.settings.model_path, float(det_cfg["confidence_threshold"]),
                                          bool(det_cfg["force_cpu"]), bool(det_cfg.get("fp16", True)),
                                          self.settings.raw.get("modelos_autorizados") or ())
            return self._detector

    def preload(self) -> None:
        """
        Carga MegaDetector al abrir crAIX y hace una deteccion de prueba (la primera en GPU es la mas lenta),
        asi «Iniciar deteccion» arranca de inmediato. Si un procesamiento pide el modelo mientras tanto, espera.
        """
        import numpy as np
        from PIL import Image
        self.preload_state = "cargando"
        try:
            with self._detector_lock:
                if self._detector is None:
                    det_cfg = self.settings.section("detector")
                    self._detector = Detector(self.settings.model_path, float(det_cfg["confidence_threshold"]),
                                              bool(det_cfg["force_cpu"]), bool(det_cfg.get("fp16", True)),
                                          self.settings.raw.get("modelos_autorizados") or ())
                self._detector.detect(Image.fromarray(np.zeros((640, 640, 3), dtype=np.uint8)), "precarga")
            self.preload_state = "listo"
        except Exception as exc:
            self.preload_state = f"error: {exc}"

    def release(self) -> None:
        """Suelta la memoria de MegaDetector; vuelve a cargarse solo cuando haga falta."""
        with self._detector_lock:
            if self._detector is None or self.is_running():
                return
            self._detector = None
        import gc
        gc.collect()
        try:
            import torch
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except ImportError:
            pass

    preload_state = "sin_cargar"

    @property
    def model_loaded(self) -> bool:
        return self._detector is not None

    def device_name(self) -> str:
        return getattr(self._detector, "device_name", "") if self._detector else ""

    # ------------------------------------------------------------------ lo que se ve en «Procesar»
    # El reanalisis de un agente no es un trabajo de la Etapa 1, pero la persona lo sigue en la misma pantalla.
    _shown: JobState | None = None
    _shown_cancel = None

    def show(self, state: JobState, cancel) -> JobState:
        self._shown, self._shown_cancel = state, cancel
        return state

    def unshow(self, state: JobState) -> None:
        if self._shown is state:
            self._shown = self._shown_cancel = None

    @property
    def visible(self) -> JobState | None:
        return self._job if self.is_running() or self._shown is None else self._shown

    def cancel_visible(self) -> bool:
        if not self.is_running() and self._shown_cancel:
            self._shown_cancel()
            return True
        return self.cancel()

    # ------------------------------------------------------------------ trabajos
    @property
    def current(self) -> JobState | None:
        return self._job

    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self, data_folder: str, cameras: list[str] | None, show_preview: bool = True) -> JobState:
        if self.is_running():
            raise JobBusyError("Ya hay un procesamiento en curso.")

        folder = Path(data_folder).expanduser()
        all_cams = FolderManager(self.settings).scan(folder)
        selected = [c for c in all_cams if not cameras or c.name in set(cameras)]
        selected = [c for c in selected if c.pending_videos or c.pending_images]
        if not selected:
            raise ValueError("No hay videos ni imagenes pendientes en las camaras seleccionadas.")
        claim(folder)

        self._cancel = threading.Event()
        self._job = JobState(job_id=uuid.uuid4().hex[:8], data_folder=str(folder))
        # Las camaras se saben desde ya: cargar el modelo puede tardar un minuto y la pantalla debe marcar las correctas.
        self._job.cameras = [CameraProgress(name=c.name, videos_total=len(c.pending_videos), images_total=len(c.pending_images)) for c in selected]
        job, cancel = self._job, self._cancel

        def worker():
            ui_handler = CallbackHandler(job.log)
            logging.getLogger("craix").addHandler(ui_handler)
            log_dir = folder / self.settings.output["logs_folder"]
            file_handler = add_file_handler(log_dir / f"etapa1_{time.strftime('%Y%m%d_%H%M%S')}_{job.job_id}.log")
            monitor = None
            try:
                job.status = "cargando_modelo"
                job.message = "Cargando MegaDetector..."
                detector = self.detector()
                job.device = detector.device_name
                job.message = ""
                if self.settings.section("monitoring")["resources"]:
                    monitor = ResourceMonitor(log_dir / f"recursos_{job.job_id}.txt")
                    monitor.start()
                Stage1Runner(self.settings, detector, job, cancel, show_preview).run(folder, selected)
                job.status = "cancelado" if cancel.is_set() else "terminado"
                logger.info("Procesamiento cancelado por el usuario." if cancel.is_set()
                            else "Etapa 1 finalizada.")
            except Exception as exc:
                job.status = "error"
                job.message = str(exc)
                logger.exception(f"Error en la Etapa 1: {exc}")
            finally:
                try:
                    if monitor:
                        monitor.stop()
                    job.finished_at = time.time()
                    # Tiempo de procesamiento automatico (no es trabajo humano) para la analitica de ahorro.
                    from ..analytics import human_time
                    t = job.totals()
                    human_time.record_run(folder, "Etapa 1 · MegaDetector", job.started_at, job.finished_at,
                                          t["videos_done"] + t["images_done"], [c.name for c in selected], job.status,
                                          getattr(job, "device", "") or "")
                    if job.performance:
                        from .. import compilacion
                        (log_dir / f"rendimiento_{time.strftime('%Y%m%d_%H%M%S')}_{job.job_id}.json").write_text(json.dumps(
                            {"crAIX": compilacion.label(), "equipo": job.device, **job.performance}, ensure_ascii=False, indent=1), encoding="utf-8")
                except Exception as exc:          # nunca debe impedir cerrar el registro de la corrida
                    logger.warning(f"No se pudo registrar el tiempo de la corrida: {exc}")
                finally:
                    # Siempre se sueltan los registros de esta corrida (si no, el archivo .log seguiria
                    # recibiendo todo lo que pasa en crAIX durante horas).
                    logging.getLogger("craix").removeHandler(ui_handler)
                    remove_handler(file_handler)

        self._thread = threading.Thread(target=worker, name=f"craix-job-{job.job_id}", daemon=True)
        self._thread.start()
        return job

    def cancel(self) -> bool:
        if self.is_running():
            self._cancel.set()
            return True
        return False

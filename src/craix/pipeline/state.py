"""Estado observable de un trabajo: lo que la interfaz consulta para mostrar el progreso."""

from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass, field


@dataclass
class CameraProgress:
    name: str
    videos_total: int = 0
    images_total: int = 0
    videos_done: int = 0
    images_done: int = 0
    videos_animals: int = 0
    images_animals: int = 0
    people: int = 0
    rois: int = 0
    errors: int = 0
    status: str = "pendiente"  # pendiente | procesando | terminada | cancelada

    def to_dict(self) -> dict:
        return self.__dict__.copy()


@dataclass
class JobState:
    job_id: str
    data_folder: str
    status: str = "en_cola"  # en_cola | cargando_modelo | procesando | terminado | cancelado | error
    message: str = ""
    title: str = ""         # nombre del trabajo si no es la deteccion normal (p. ej. la segunda pasada)
    device: str = ""
    cameras: list[CameraProgress] = field(default_factory=list)
    current_camera: str = ""
    current_file: str = ""
    current_kind: str = ""
    current_file_progress: float = 0.0
    current_count: int = 0          # animales en el cuadro que se esta mostrando
    current_max_count: int = 0      # maximo visto a la vez en el archivo actual
    inference_fps: float = 0.0      # cuadros analizados por segundo (promedio movil), para ver el rendimiento
    started_at: float = field(default_factory=time.time)
    finished_at: float | None = None
    last_roi: str | None = None
    outputs: dict = field(default_factory=dict)
    performance: dict = field(default_factory=dict)     # ver rendimiento.py; se actualiza al terminar cada archivo
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    _logs: deque = field(default_factory=lambda: deque(maxlen=400), repr=False)
    _log_seq: int = 0
    _frame: bytes | None = field(default=None, repr=False)
    _frame_seq: int = 0
    frame_since: float = 0.0
    perf: object = field(default=None, repr=False)

    # --- logs ----------------------------------------------------------------
    def log(self, level: str, message: str) -> None:
        with self._lock:
            self._log_seq += 1
            self._logs.append({"seq": self._log_seq, "t": time.strftime("%H:%M:%S"),
                               "level": level, "msg": message})

    def logs_since(self, seq: int) -> list[dict]:
        with self._lock:
            return [entry for entry in self._logs if entry["seq"] > seq]

    # --- vista en vivo ------------------------------------------------------
    def set_frame(self, jpeg: bytes, since: float = 0.0) -> None:
        """`since`: cuando lo entrego el modelo, para medir cuanto tarda en salir hacia la pagina."""
        with self._lock:
            self._frame, self.frame_since = jpeg, since
            self._frame_seq += 1

    def get_frame(self) -> tuple[int, bytes | None]:
        with self._lock:
            return self._frame_seq, self._frame

    # --- resumen ----------------------------------------------------------------
    def totals(self) -> dict:
        keys = ("videos_total", "images_total", "videos_done", "images_done",
                "videos_animals", "images_animals", "people", "rois", "errors")
        return {k: sum(getattr(c, k) for c in self.cameras) for k in keys}

    def to_dict(self, log_since: int = 0) -> dict:
        totals = self.totals()
        total_files = totals["videos_total"] + totals["images_total"]
        done_files = totals["videos_done"] + totals["images_done"]
        end = self.finished_at or time.time()
        elapsed = end - self.started_at
        eta = None
        if done_files and total_files > done_files and self.status == "procesando":
            eta = elapsed / done_files * (total_files - done_files)
        return {
            "job_id": self.job_id,
            "data_folder": self.data_folder,
            "status": self.status,
            "message": self.message,
            "title": self.title,
            "device": self.device,
            "current_camera": self.current_camera,
            "current_file": self.current_file,
            "current_kind": self.current_kind,
            "current_file_progress": round(self.current_file_progress, 3),
            "current_count": self.current_count,
            "current_max_count": self.current_max_count,
            "inference_fps": round(self.inference_fps, 1),
            "cameras": [c.to_dict() for c in self.cameras],
            "totals": totals,
            "progress": min(1.0, (done_files + (self.current_file_progress if self.current_file else 0.0))
                            / total_files) if total_files else 0.0,
            "frame_seq": self._frame_seq,
            "elapsed_s": round(elapsed, 1),
            "eta_s": round(eta, 1) if eta is not None else None,
            "last_roi": self.last_roi,
            "outputs": self.outputs,
            "performance": self.performance,
            "logs": self.logs_since(log_since),
        }

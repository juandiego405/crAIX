"""
Dictado del chat: la voz se pasa a texto en este equipo con Whisper (faster-whisper). El audio llega en memoria, no se guarda y no sale
del equipo. Internet solo hace falta una vez, para bajar el modelo a models/whisper, y solo si la persona lo acepta.
"""

from __future__ import annotations

import csv
import gc
import hashlib
import io
import os
import threading
import time
from pathlib import Path

from .. import idioma
from ..logging_setup import get_logger
from ..paths import resolve

logger = get_logger(__name__)

ROOT = resolve("models/whisper")
IDLE_S = 300                                             # sin dictar este tiempo, se libera la memoria de la tarjeta
MAX_AUDIO = 25 * 1024 ** 2
# Version exacta de cada modelo y la huella de su archivo principal: lo que se baje debe ser justo eso.
MODELS = {
    "turbo": ("mobiuslabsgmbh/faster-whisper-large-v3-turbo", "0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf", 1_621_668_947,
              "e76620f83d5f5b69efd3d87e3dc180c1bd21df9fbebacfd4335e5e1efcc018da"),
    "small": ("Systran/faster-whisper-small", "536b0662742c02347bc0e980a01041f333bce120", 486_215_847,
              "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671"),
}
BASE = "Campaña de cámaras trampa en crAIX, con MegaDetector y SpeciesNet."
SPECIES = "guagua, ñeque, agutí, paujil, pecarí de collar, chigüiro, tigrillo, ocelote, Leopardus pardalis"


class VoiceError(RuntimeError):
    pass


def _gpu() -> bool:
    try:
        import torch                                     # trae las DLL de CUDA que usa el motor de voz
        return torch.cuda.is_available()
    except Exception:                                    # noqa: BLE001
        return False


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while chunk := fh.read(1 << 22):
            h.update(chunk)
    return h.hexdigest()


class Voice:
    def __init__(self, model: str = ""):
        self.wanted = model if model in MODELS else ""
        self._lock, self._starting = threading.Lock(), threading.Lock()
        self._model, self._timer = None, None
        self._thread: threading.Thread | None = None
        self._error = ""

    # ---- modelo
    @property
    def name(self) -> str:
        """El grande tarda medio segundo con tarjeta grafica y se equivoca menos; sin ella, el pequeño responde en unos 2 s."""
        if not self.wanted:
            best, other = ("turbo", "small") if _gpu() else ("small", "turbo")
            here = lambda n: (ROOT / n / "model.bin").is_file()                                     # noqa: E731
            self.wanted = other if here(other) and not here(best) else best                         # el que ya esta: nada que descargar
        return self.wanted

    def ready(self) -> bool:
        return (ROOT / self.name / "model.bin").is_file()

    def state(self) -> dict:
        total, busy = MODELS[self.name][2], bool(self._thread and self._thread.is_alive())
        got = 0
        if busy:
            for p in self._partial().rglob("*"):
                try:
                    got += p.stat().st_size if p.is_file() else 0
                except OSError:                          # el archivo temporal acaba de cambiar de nombre
                    pass
        return {"listo": self.ready(), "bajando": busy, "avance": round(min(got / total, 1), 3), "mb": round(total / 1e6), "error": self._error}

    def _partial(self) -> Path:
        return ROOT / f".{self.name}"

    def download(self) -> dict:
        with self._starting:
            if not self.ready() and not (self._thread and self._thread.is_alive()):
                self._error = ""
                self._thread = threading.Thread(target=self._download, name="craix-voz", daemon=True)
                self._thread.start()
        return self.state()

    def _download(self) -> None:
        repo, revision, _, sha = MODELS[self.name]
        tmp = self._partial()
        try:
            os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
            from huggingface_hub import snapshot_download
            snapshot_download(repo, revision=revision, local_dir=tmp)       # si se corta, la proxima vez sigue donde iba
            if _sha(tmp / "model.bin") != sha:
                (tmp / "model.bin").unlink()
                raise VoiceError("el archivo llegó dañado")
            tmp.rename(ROOT / self.name)
            logger.info(f"Modelo de voz «{self.name}» listo en {ROOT}.")
        except Exception as exc:                         # noqa: BLE001 - se le dice a la persona, que puede reintentar
            logger.warning(f"No se pudo bajar el modelo de voz: {exc}")
            self._error = "No se pudo descargar el reconocimiento de voz. Revise la conexión a internet y vuelva a intentar."

    # ---- voz a texto
    def _load(self, device: str = ""):
        if self._model is None:
            try:
                from faster_whisper import WhisperModel
            except ImportError:
                raise VoiceError("Falta el paquete de voz: cierre crAIX y ejecute instalar.bat.")
            where, t = str(ROOT / self.name), time.monotonic()
            if device != "cpu" and _gpu():
                try:
                    self._model = WhisperModel(where, device="cuda", compute_type="int8_float16")
                except Exception as exc:                 # noqa: BLE001 - sin memoria en la tarjeta: se usa el procesador
                    logger.warning(f"La voz no pudo usar la tarjeta gráfica ({exc}); se usa el procesador.")
            if self._model is None:
                self._model = WhisperModel(where, device="cpu", compute_type="int8", cpu_threads=max(2, min(8, (os.cpu_count() or 4) // 2)))
            logger.info(f"Reconocimiento de voz cargado en {time.monotonic() - t:.1f} s.")
        return self._model

    def _free(self) -> None:
        with self._lock:
            self._model = None
            gc.collect()

    def _later(self) -> None:
        if self._timer:
            self._timer.cancel()
        self._timer = threading.Timer(IDLE_S, self._free)
        self._timer.daemon = True
        self._timer.start()

    def warm(self) -> None:
        """Lo carga mientras la persona habla: la primera vez tarda unos segundos."""
        with self._lock:
            if self.ready():
                self._load()
                self._later()

    def text(self, audio: bytes, cameras: list[str] = ()) -> str:
        if not self.ready():
            raise VoiceError("Falta descargar el reconocimiento de voz.")
        with self._lock:
            try:
                try:
                    return self._run(audio, cameras)
                except RuntimeError as exc:
                    if isinstance(exc, VoiceError):
                        raise
                    logger.warning(f"Falló la voz en la tarjeta gráfica ({exc}); se repite con el procesador.")
                    self._model = None
                    self._load("cpu")
                    return self._run(audio, cameras)
            finally:
                self._later()

    def _run(self, audio: bytes, cameras) -> str:
        model = self._load()
        import av
        try:
            parts, _ = model.transcribe(io.BytesIO(audio), language=idioma.current(), beam_size=5, vad_filter=True, condition_on_previous_text=False,
                                        hotwords=vocabulary(cameras))
            return " ".join(p.text.strip() for p in parts).strip()
        except (av.error.FFmpegError, IndexError):       # vacio o no es audio
            raise VoiceError("No se pudo leer la grabación. Vuelva a intentarlo.")


def vocabulary(cameras: list[str] = ()) -> str:
    """Palabras que Whisper no conoce y aqui se dicen a diario: sin ellas escribe «tatáoro» por tatabro y «pugil» por paujil."""
    names = []
    try:
        with open(resolve("config/nombres_locales.csv"), encoding="utf-8-sig", newline="") as fh:
            names = [r["nombre_local"].strip() for r in csv.DictReader(fh, delimiter=";") if r.get("nombre_local")]
    except (OSError, KeyError, csv.Error, UnicodeDecodeError):
        pass
    cams = f" Cámaras {', '.join(list(cameras)[:3])}." if cameras else ""
    species = ", ".join(dict.fromkeys([*names[:30], *SPECIES.split(", ")]))
    return f"{BASE}{cams} Especies: {species}."

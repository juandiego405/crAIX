"""
Motor local para mirar videos: Qwen3.5 4B servido por llama.cpp (Vulkan: NVIDIA, AMD o Intel), sin instalar nada mas.

Los archivos (3,4 GB) vienen con el programa que se entrega. Si crAIX se instalo desde el codigo, instalar.bat los baja una vez a
models/comportamiento (menos con CRAIX_LIGERO=1); tambien se pueden bajar despues desde la pagina. Siempre se comprueba su huella. Las imagenes no salen del equipo.

El servidor escucha solo en 127.0.0.1, en un puerto libre y con una clave de un solo uso; se cierra al terminar y tambien si crAIX se cae.
"""

from __future__ import annotations

import atexit
import hashlib
import json
import os
import secrets
import shutil
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.request
import zipfile
import zlib
from pathlib import Path

import psutil

from ..logging_setup import get_logger
from ..paths import resolve

log = get_logger(__name__)
ROOT = resolve("models/comportamiento")
MODEL = "Qwen3.5 4B"
_HF = "https://huggingface.co/ggml-org/Qwen3.5-4B-GGUF/resolve/8d43d974efc48399cb58957ad49c8b26bf5a109c/"
_GH = "https://github.com/ggml-org/llama.cpp/releases/download/b13870/"
# Version exacta de cada archivo: (nombre, direccion, tamaño, huella SHA-256)
FILES = (
    ("llama-b13870-bin-win-vulkan-x64.zip", _GH + "llama-b13870-bin-win-vulkan-x64.zip", 0,
     "ce28eebea560b5de814cd3903dda94706b51c78361637384a6e1835f89f674ff"),
    ("mmproj-Qwen3.5-4B-Q8_0.gguf", _HF + "mmproj-Qwen3.5-4B-Q8_0.gguf", 366_894_560,
     "5a5ba634d46f9888599963bfc52194eadf099e1efdbee46d71957d911cf62654"),
    ("Qwen3.5-4B-Q4_K_M.gguf", _HF + "Qwen3.5-4B-Q4_K_M.gguf", 3_032_091_584,
     "217002fa8008ef4fc6d548353a3aebef055a96e6ff8e0e2c0953ef8254a89c14"),
)
TOTAL = 3_432_000_000
SPARE = 2 * 1024 ** 3               # disco que siempre se deja libre
RAM_START, RAM_STOP = 5.0, 1.2      # GB libres para empezar y para seguir, si el modelo va en la RAM
# Si cabe en la tarjeta, la RAM solo hace falta para abrir. Medido con una RTX 5060: baja 1,1 GB unos segundos al abrir
# (con 1,2 libres quedaban 0,2), despues Windows recupera casi todo, y ocupa 4,1 GB de la tarjeta.
CARD_START, CARD_STOP, CARD_FREE = 1.4, 0.4, 5.2
CONTEXT = 11264
START_S, ANSWER_S = 180, 600
_NET = urllib.request.build_opener()
_DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))      # 127.0.0.1 nunca por el proxy corporativo


class EngineError(RuntimeError):
    """Mensaje listo para mostrar a la persona."""


class Stopped(Exception):
    pass


def free_ram() -> float:
    return psutil.virtual_memory().available / 1024 ** 3


def gpu() -> bool:
    """¿Hay tarjeta grafica dedicada? Sin ella funciona, pero mucho mas lento."""
    try:
        import torch
        return torch.cuda.is_available()
    except Exception:                                    # noqa: BLE001
        return False


def _gb(n: float) -> str:
    return f"{round(n, 1):g}".replace(".", ",")


def card_free() -> float:
    """GB libres en la tarjeta NVIDIA (0 si no hay)."""
    try:
        import torch
        return torch.cuda.mem_get_info()[0] / 1024 ** 3 if torch.cuda.is_available() else 0.0
    except Exception:                                    # noqa: BLE001
        return 0.0


def limits() -> tuple[float, float]:
    """RAM libre (GB) para empezar y para seguir: mucho menos si el modelo cabe entero en la tarjeta."""
    return (CARD_START, CARD_STOP) if card_free() >= CARD_FREE else (RAM_START, RAM_STOP)


def _sha(path: Path, stop: threading.Event | None = None) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while chunk := fh.read(1 << 22):
            if stop and stop.is_set():
                raise Stopped
            h.update(chunk)
    return h.hexdigest()


class Files:
    """Descarga y comprobacion de los archivos del motor."""

    def __init__(self):
        self._lock, self._halt = threading.Lock(), threading.Event()
        self._thread: threading.Thread | None = None
        self._error, self._step = "", ""
        self._seen: dict | None = None
        self._checked = False

    def _good(self, name: str, sha: str) -> bool:
        """Comprobado antes y sin cambios desde entonces: leer 3 GB en cada arranque no hace falta."""
        try:
            s = (ROOT / name).stat()
            return json.loads((ROOT / "comprobados.json").read_text(encoding="utf-8")).get(name) == [sha, s.st_size, s.st_mtime_ns]
        except (OSError, ValueError, AttributeError):
            return False

    def _remember(self, name: str, sha: str) -> None:
        p, s = ROOT / "comprobados.json", (ROOT / name).stat()
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        p.write_text(json.dumps({**data, name: [sha, s.st_size, s.st_mtime_ns]}), encoding="utf-8")

    def server(self) -> Path:
        return ROOT / FILES[0][0].removesuffix(".zip") / "llama-server.exe"

    def ready(self) -> bool:
        return self.server().is_file() and all(self._good(n, sha) for n, _, _, sha in FILES)

    def intact(self) -> bool:
        """El programa extraido es exactamente el del .zip, cuya huella ya se comprobo: ni cambiado, ni con archivos de mas o de menos."""
        out = self.server().parent
        try:
            with zipfile.ZipFile(ROOT / FILES[0][0]) as z:
                want = {i.filename: i for i in z.infolist() if not i.is_dir()}
            have = {p.relative_to(out).as_posix(): p for p in out.rglob("*") if p.is_file()}
            sign = {n: (p.stat().st_size, p.stat().st_mtime_ns) for n, p in have.items()}
            if sign and sign == self._seen:              # ya comprobado en esta sesion y sin cambios
                return True
            good = have.keys() == want.keys() and all(p.stat().st_size == want[n].file_size and zlib.crc32(p.read_bytes()) == want[n].CRC for n, p in have.items())
            self._seen = sign if good else None
            return good
        except (OSError, zipfile.BadZipFile):
            return False

    def busy(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def _adopt(self) -> None:
        """Los archivos ya estan (venian con el programa o se copiaron a mano): se comprueban solos, sin internet y sin pedirle nada a la persona."""
        with self._lock:
            if self._checked or self.busy() or not all((ROOT / n).is_file() and (not size or (ROOT / n).stat().st_size == size) for n, _, size, _ in FILES):
                return
            self._checked = True
            self._error, self._step = "", "Comprobando"
            self._halt.clear()
            self._thread = threading.Thread(target=self._check, name="craix-comportamiento-archivos", daemon=True)
            self._thread.start()

    def _check(self) -> None:
        try:
            for name, _, _, sha in FILES:
                if not self._good(name, sha):
                    if _sha(ROOT / name, self._halt) != sha:
                        raise EngineError("El análisis en este equipo llegó dañado. Descárguelo de nuevo.")
                    self._remember(name, sha)
            self.unpack()
        except Stopped:
            self._checked = False
        except EngineError as exc:
            self._error = str(exc)
        except (OSError, zipfile.BadZipFile) as exc:
            log.warning(f"No se pudo comprobar el motor de comportamiento: {exc}")
            self._error = "No se pudo preparar el análisis en este equipo."
        finally:
            self._step = ""

    def state(self) -> dict:
        if not self.ready():
            self._adopt()
        got = 0
        for name, *_ in FILES:
            for p in (ROOT / name, ROOT / (name + ".parte")):
                try:
                    got += p.stat().st_size
                except OSError:
                    pass
        ready = self.ready()
        return {"listo": ready, "bajando": self.busy(), "paso": self._step, "avance": 1.0 if ready else round(min(got / TOTAL, 0.999), 3),
                "gb": round(TOTAL / 1e9, 1), "error": self._error, "carpeta": str(ROOT)}

    def download(self) -> dict:
        with self._lock:
            if not self.ready() and not self.busy():
                self._error, self._step = "", "Descargando"
                self._halt.clear()
                self._thread = threading.Thread(target=self._run, name="craix-comportamiento-archivos", daemon=True)
                self._thread.start()
        return self.state()

    def cancel(self) -> None:
        self._halt.set()                                 # lo bajado se conserva: la proxima vez sigue donde iba

    def _run(self) -> None:
        try:
            ROOT.mkdir(parents=True, exist_ok=True)
            for name, url, size, sha in FILES:
                if not self._good(name, sha):
                    self._get(name, url, size, sha)
            self.unpack()
        except Stopped:
            self._error = "Descarga detenida. Puede continuarla cuando quiera."
        except EngineError as exc:
            self._error = str(exc)
        except (OSError, zipfile.BadZipFile) as exc:
            log.warning(f"No se pudo bajar el motor de comportamiento: {exc}")
            self._error = "No se pudo descargar. Revise la conexión a internet y vuelva a intentar: sigue donde iba."
        finally:
            self._step = ""

    def _get(self, name: str, url: str, size: int, sha: str) -> None:
        dest, part = ROOT / name, ROOT / (name + ".parte")
        if dest.exists():                                # copiado a mano, o de una descarga anterior
            self._step = "Comprobando"
            if _sha(dest, self._halt) == sha:
                return self._remember(name, sha)
            dest.unlink()
        have = part.stat().st_size if part.exists() else 0
        if shutil.disk_usage(ROOT).free < size - have + SPARE:
            raise EngineError(f"No hay espacio en el disco: hacen falta {(size - have + SPARE) / 1e9:.0f} GB libres.")
        self._step, fails = "Descargando", 0
        while True:
            have = part.stat().st_size if part.exists() else 0
            if size and have >= size:
                break
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "crAIX", **({"Range": f"bytes={have}-"} if have else {})})
                with _NET.open(req, timeout=30) as r, open(part, "ab" if have and r.status == 206 else "wb") as fh:
                    left = r.headers.get("Content-Length")
                    left = int(left) if left else None
                    while chunk := r.read(1 << 20):
                        if self._halt.is_set():
                            raise Stopped
                        fh.write(chunk)
                        fails = 0
                        left = left and left - len(chunk)
                if not left:
                    break
            except urllib.error.HTTPError as exc:
                if exc.code == 416:                      # ya estaba completo
                    break
                raise
            except OSError:
                fails += 1
                if fails > 5:
                    raise
                if self._halt.wait(2 * fails):
                    raise Stopped
        self._step = "Comprobando"
        if _sha(part, self._halt) != sha:
            part.unlink()
            raise EngineError("El archivo llegó dañado y se borró. Vuelva a intentar.")
        part.replace(dest)
        self._remember(name, sha)

    def unpack(self) -> None:
        out = self.server().parent
        if self.intact():
            return
        self._step = "Preparando"
        tmp = out.with_name(out.name + ".tmp")
        shutil.rmtree(tmp, ignore_errors=True)
        with zipfile.ZipFile(ROOT / FILES[0][0]) as z:
            z.extractall(tmp)
        if not (tmp / "llama-server.exe").is_file():
            raise EngineError("El motor descargado no tiene el programa esperado.")
        shutil.rmtree(out, ignore_errors=True)
        tmp.rename(out)


def _die_with_us(proc: subprocess.Popen):
    """Si crAIX se cierra de golpe, Windows cierra tambien el motor: si no, quedarian 5 GB ocupados."""
    try:
        import win32job
        job = win32job.CreateJobObject(None, "")
        info = win32job.QueryInformationJobObject(job, win32job.JobObjectExtendedLimitInformation)
        info["BasicLimitInformation"]["LimitFlags"] |= win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        win32job.SetInformationJobObject(job, win32job.JobObjectExtendedLimitInformation, info)
        win32job.AssignProcessToJobObject(job, int(proc._handle))
        return job
    except Exception as exc:                             # noqa: BLE001 - queda el cierre normal (atexit)
        log.warning(f"El motor de comportamiento no quedó atado a crAIX: {exc}")
        return None


class Engine:
    def __init__(self, files: Files):
        self.files = files
        self._proc: subprocess.Popen | None = None
        self._job = None
        self._lock = threading.RLock()
        self._url = self._key = ""
        self._floor = RAM_STOP
        atexit.register(self.stop)

    def alive(self) -> bool:
        return bool(self._proc and self._proc.poll() is None)

    def start(self, halt=lambda: False) -> None:
        with self._lock:
            if self.alive():
                return
            if not self.files.ready():
                raise EngineError("Falta descargar el análisis en este equipo.")
            try:
                self.files.unpack()                      # si algo cambio, se vuelve a extraer del .zip comprobado
            except (OSError, zipfile.BadZipFile) as exc:
                raise EngineError(f"El motor de análisis tiene archivos cambiados y no se pudo reparar: {exc}") from exc
            need, self._floor = limits()                 # antes de abrir: despues la tarjeta ya esta ocupada
            if (free := free_ram()) < need:
                raise EngineError(f"Hay poca memoria libre ({_gb(free)} GB; hacen falta {_gb(need)}). Cierre otros programas o pestañas del "
                                  "navegador y vuelva a intentar, o use una IA en la nube.")
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                port = s.getsockname()[1]
            self._url, self._key = f"http://127.0.0.1:{port}", secrets.token_urlsafe(24)
            exe = self.files.server()
            # La clave va en el entorno y no en la linea de comandos, que otros programas pueden leer. Sin cache de consultas: llenaba la RAM.
            # load-mode none: pasa el modelo a la tarjeta por partes; con mmap (lo normal) ocupaba antes 3 GB de RAM.
            # Las capas que no quepan en la tarjeta van al procesador (lo decide llama.cpp).
            self._log = open(ROOT / "motor.log", "w", encoding="utf-8", errors="replace")
            self._proc = subprocess.Popen(
                [str(exe), "-m", str(ROOT / FILES[2][0]), "--mmproj", str(ROOT / FILES[1][0]), "--host", "127.0.0.1", "--port", str(port),
                 "-c", str(CONTEXT), "-np", "1", "--cache-ram", "0", "--ctx-checkpoints", "0",
                 "--load-mode", "none", "--no-webui", "--offline"],
                cwd=exe.parent, stdin=subprocess.DEVNULL, stdout=self._log, stderr=self._log, env={**os.environ, "LLAMA_API_KEY": self._key},
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            self._job = _die_with_us(self._proc)
        end = time.monotonic() + START_S
        while time.monotonic() < end:
            if halt():
                self.stop()
                raise Stopped
            if not self.alive():
                self.stop()
                raise EngineError("El motor de análisis no pudo abrir en este equipo. Actualice el controlador de la tarjeta gráfica o use una IA en la nube.")
            try:
                with _DIRECT.open(self._url + "/health", timeout=2):
                    return
            except OSError:
                time.sleep(0.4)
        self.stop()
        raise EngineError("El motor de análisis tardó demasiado en abrir.")

    def stop(self) -> None:
        with self._lock:
            proc, self._proc = self._proc, None
            if proc is None:
                return
            if proc.poll() is None:
                proc.kill()
                try:
                    proc.wait(10)
                except subprocess.TimeoutExpired:
                    pass
            self._log.close()
            self._job = None

    def ask(self, text: str, images: list[str], schema: dict, halt=lambda: False) -> tuple[str, int]:
        """Una consulta sin historial. Devuelve el texto y los tokens. Al detener o faltar memoria se cierra el motor: suelta todo enseguida."""
        body = {"messages": [{"role": "user", "content": [{"type": "text", "text": text}] + [
                    {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b}} for b in images]}],
                "temperature": 0, "max_tokens": 700, "repeat_penalty": 1.1, "chat_template_kwargs": {"enable_thinking": False},
                "response_format": {"type": "json_schema", "json_schema": {"name": "comportamiento", "schema": schema}}}
        req = urllib.request.Request(self._url + "/v1/chat/completions", json.dumps(body).encode(),
                                     {"Content-Type": "application/json", "Authorization": "Bearer " + self._key})
        out: dict = {}

        def call():
            try:
                with _DIRECT.open(req, timeout=ANSWER_S) as r:
                    out["r"] = json.load(r)
            except Exception as exc:                     # noqa: BLE001 - lo decide quien espera
                out["e"] = exc
        t = threading.Thread(target=call, name="craix-comportamiento-consulta", daemon=True)
        t.start()
        while t.is_alive():
            t.join(0.25)
            if halt():
                self.stop()
                raise Stopped
            if free_ram() < self._floor:
                self.stop()
                raise EngineError("El equipo se quedó con muy poca memoria y el análisis se detuvo para no trabarlo. Lo ya analizado se conserva.")
        if "e" in out:
            raise OSError(f"El motor no respondió: {out['e']}")
        return out["r"]["choices"][0]["message"]["content"] or "", int((out["r"].get("usage") or {}).get("total_tokens") or 0)

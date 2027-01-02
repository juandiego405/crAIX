"""Dialogo nativo para elegir la carpeta madre (corre en el mismo equipo que el servidor local)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from pathlib import Path

_lock = threading.Lock()
_STATE_FILE = Path.home() / ".craix" / "estado.json"


# El diálogo corre en un PROCESO aparte. Tkinter no admite crearse desde hilos distintos del servidor: la
# segunda o tercera vez fallaba («main thread is not in main loop» / Tcl_AsyncDelete) y crAIX mostraba
# «No se pudo abrir el selector». Un proceso nuevo por cada clic siempre empieza limpio.
_DIALOG = r"""
import json, os, sys
import tkinter as tk
from tkinter import filedialog
init = sys.argv[1] if len(sys.argv) > 1 else ""
out = sys.argv[2] if len(sys.argv) > 2 else ""
root = tk.Tk()
root.withdraw()
root.attributes("-topmost", True)
root.update()
files = os.path.basename(out).startswith("craix_archivos_")
try:
    if files:
        p = filedialog.askopenfilenames(parent=root, initialdir=init or os.path.expanduser("~"), title="crAIX - Adjuntar archivos",
                                        filetypes=[("Fotos, videos, tablas y textos", "*.jpg *.jpeg *.png *.mp4 *.mov *.avi *.csv *.xlsx *.md *.txt *.html *.json")])
    else:
        p = filedialog.askdirectory(parent=root, initialdir=init if init and os.path.isdir(init) else os.path.expanduser("~"),
                                    title="crAIX - Seleccione la carpeta madre con las camaras trampa", mustexist=True)
finally:
    root.destroy()
res = json.dumps({"path": [os.path.normpath(x) for x in p] if files else os.path.normpath(p) if p else None})
if out:                       # a un archivo: el ejecutable empaquetado no tiene consola (sys.stdout es None)
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(res)
else:
    sys.stdout.write(res)
"""
DIALOG_FLAG = "--elegir-carpeta"


def run_dialog_here(initial: str = "", out: str = "") -> None:
    """Para el ejecutable empaquetado: `crAIX.exe --elegir-carpeta <inicial> <salida>` abre el diálogo."""
    sys.argv = ["dialogo", initial, out]
    exec(compile(_DIALOG, "dialogo_carpeta", "exec"), {"__name__": "__main__"})


class PickerError(RuntimeError):
    pass


def pick_folder(initial: str | None = None) -> str | None:
    """Abre el selector de carpetas. Devuelve la ruta, o None si la persona cancela."""
    return _pick(initial, "craix_carpeta_")


def pick_files(initial: str | None = None) -> list[str]:
    """Selector de archivos para adjuntar al chat: devuelve rutas, no copia nada."""
    return _pick(initial, "craix_archivos_") or []


def _pick(initial: str | None, prefix: str):
    import tempfile
    init = initial if initial and os.path.isdir(initial) else ""
    fd, tmp = tempfile.mkstemp(prefix=prefix, suffix=".json")
    os.close(fd)
    if getattr(sys, "frozen", False):
        cmd = [sys.executable, DIALOG_FLAG, init, tmp]
    else:
        cmd = [sys.executable, "-I", "-c", _DIALOG, init, tmp]
    try:
        with _lock:
            try:
                res = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=3600,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise PickerError(f"No se pudo abrir el selector de carpetas: {exc}") from exc
        if res.returncode != 0:
            err = ((res.stderr or "").strip().splitlines() or [f"código {res.returncode}"])[-1]
            raise PickerError(f"No se pudo abrir el selector de carpetas: {err[:200]}")
        try:
            return json.loads(Path(tmp).read_text(encoding="utf-8"))["path"]
        except (OSError, ValueError, KeyError):
            raise PickerError("No se pudo abrir el selector de carpetas: sin respuesta del diálogo.")
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def open_in_explorer(path: str) -> None:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(path)
    if sys.platform.startswith("win"):
        os.startfile(str(p))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(p)])
    else:
        subprocess.Popen(["xdg-open", str(p)])


def load_last_folder() -> str | None:
    try:
        return json.loads(_STATE_FILE.read_text(encoding="utf-8")).get("last_data_folder")
    except Exception:
        return None


def save_last_folder(path: str) -> None:
    try:
        _STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        _STATE_FILE.write_text(json.dumps({"last_data_folder": path}, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass

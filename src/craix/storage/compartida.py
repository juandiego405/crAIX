"""
Dos computadores sobre la misma carpeta (OneDrive, Google Drive, servidor o NAS).

Un bloqueo del sistema no pasa de un equipo a otro, asi que cada crAIX deja un aviso pequeño dentro de la campaña mientras la edita:
_craix_en_uso/<equipo>.json. Cada equipo escribe solo el suyo, para que la sincronizacion no cree copias en conflicto. Quien llega despues ve el
aviso y solo puede mirar. Si los dos entraron a la vez, sigue el que empezo primero. Un aviso que lleva LIMIT sin renovarse no cuenta: ese equipo
se apago sin cerrar crAIX.

Cubre hasta donde la carpeta llegue: en un servidor el aviso se ve en segundos; en OneDrive, cuando sincroniza, y sin internet no se ve.
En una carpeta del propio equipo no hace nada: alli basta escritor.py.
"""

from __future__ import annotations

import getpass
import hashlib
import json
import os
import platform
import time
from pathlib import Path

from ..logging_setup import get_logger

FOLDER = "_craix_en_uso"
EVERY, LIMIT = 45, 600                                   # segundos: cada cuanto se renueva y desde cuando ya no cuenta
SYNCED = ("onedrive", "google drive", "googledrive", "my drive", "mi unidad", "dropbox", "nextcloud", "icloud drive", "sharepoint")
logger = get_logger(__name__)


def me() -> tuple[str, str]:
    """(identificador de este equipo y usuario, nombre que ve la otra persona)."""
    pc = platform.node() or "equipo"
    try:
        user = getpass.getuser()
    except Exception:                                    # noqa: BLE001 - sin usuario en el entorno
        user = ""
    return hashlib.sha1(f"{pc}|{user}".lower().encode()).hexdigest()[:12], pc


def shared(folder: str | Path) -> bool:
    """La carpeta la puede abrir otro equipo: de red o de un programa que sincroniza."""
    try:
        path = os.path.realpath(str(folder))             # una union (junction) hacia OneDrive tambien cuenta
    except OSError:                                      # servidor apagado
        path = os.path.abspath(str(folder))
    if path.startswith(("\\\\", "//")):
        return True
    if any(part.startswith(SYNCED) for part in path.replace("\\", "/").lower().split("/")):
        return True
    if os.name != "nt":
        return False
    import ctypes
    return ctypes.windll.kernel32.GetDriveTypeW(os.path.splitdrive(path)[0] + "\\") == 4          # unidad de red


def _read(folder: Path, now: float) -> list[dict]:
    out = []
    for f in (Path(folder) / FOLDER).glob("*.json"):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            # un reloj adelantado unos minutos tambien cuenta; uno muy distinto no deja la campaña cerrada para siempre
            if abs(now - float(d["visto"])) < LIMIT:
                out.append({"id": str(d["id"]), "equipo": str(d.get("equipo") or "otro equipo"), "desde": float(d["desde"]), "visto": float(d["visto"])})
        except (OSError, ValueError, KeyError, TypeError):      # a medio sincronizar
            continue
    return out


def other(folder: str | Path, since: float | None = None) -> str | None:
    """Nombre del equipo que la edita, o None. since: desde cuando la edita este; gana el que empezo primero."""
    mine = me()[0]
    for d in sorted(_read(Path(folder), time.time()), key=lambda d: (d["desde"], d["id"])):
        if d["id"] != mine and (since is None or (d["desde"], d["id"]) < (since, mine)):
            return d["equipo"]
    return None


def note(folder: str | Path, since: float) -> bool:
    """Deja o renueva el aviso. False: no se pudo escribir."""
    ident, pc = me()
    d = Path(folder) / FOLDER
    try:
        d.mkdir(exist_ok=True)
        tmp = d / f"{ident}.tmp"
        tmp.write_text(json.dumps({"id": ident, "equipo": pc, "desde": since, "visto": time.time()}, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, d / f"{ident}.json")
        return True
    except OSError as exc:
        logger.warning("No se pudo dejar el aviso de edicion en %s: %s", folder, exc)
        return False


def clear(folder: str | Path) -> None:
    d = Path(folder) / FOLDER
    try:
        (d / f"{me()[0]}.json").unlink(missing_ok=True)
        d.rmdir()                                        # solo si no queda el aviso de nadie mas
    except OSError:
        pass

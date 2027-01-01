"""
Un solo crAIX edita cada campaña en este equipo.

Los registros estan en SQLite, que pone en fila a dos procesos; pero la revision (CSV), la ficha de Analitica y los datos del agente son archivos
sueltos, y dos crAIX abiertos se pisarian. El primero que edita se queda con la campaña hasta cerrarse; al segundo se le dice antes de cambiar
nada. Mirar siempre se puede. Si crAIX se cierra de golpe, Windows suelta el bloqueo solo.

Es un byte por campaña en ~/.craix/edicion.lock, fuera de la campaña para poder moverla con crAIX abierto. Por eso no protege entre equipos ni
entre usuarios de Windows: una carpeta de OneDrive o de red no comparte bloqueos.
"""

from __future__ import annotations

import errno
import hashlib
import os
import threading
from pathlib import Path

from ..logging_setup import get_logger

FILE = Path.home() / ".craix" / "edicion.lock"
logger = get_logger(__name__)
_guard = threading.Lock()
_fd: int | None = None
_mine: dict[str, int] = {}                               # carpeta -> byte


class StoreError(ValueError):
    """No se guardo nada y la persona debe saberlo."""


class CannotEdit(StoreError):
    """Aqui no se puede editar la campaña; mirarla si."""


class InUse(CannotEdit):
    """Otro crAIX de este equipo la esta editando."""


class LockUnavailable(CannotEdit):
    """No se pudo comprobar si otro crAIX la edita (permisos, disco lleno): sin esa certeza no se escribe. Se vuelve a comprobar en cada intento."""


class Busy(StoreError):
    """La base siguio ocupada despues de esperar."""


class Conflict(StoreError):
    """Lo que se iba a guardar parte de una version que ya cambio."""


class Stale(Conflict):
    """La pantalla mostraba una decision que otra persona (u otra pestaña, o la IA) ya cambio. `info` es lo que la pantalla necesita para preguntar."""

    def __init__(self, info: dict):
        super().__init__("Este registro cambió mientras lo miraba. No se guardó nada.")
        self.info = info


def _lock(fd: int, at: int, on: bool) -> None:
    if os.name == "nt":
        import msvcrt
        os.lseek(fd, at, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_NBLCK if on else msvcrt.LK_UNLCK, 1)
    else:
        import fcntl
        fcntl.lockf(fd, (fcntl.LOCK_EX | fcntl.LOCK_NB) if on else fcntl.LOCK_UN, 1, at)


def _byte(key: str) -> int:
    return int.from_bytes(hashlib.sha1(key.encode("utf-8")).digest()[:4], "big") & 0x3FFFFFFF


def _key(folder: str | Path) -> str:
    return os.path.normcase(os.path.realpath(str(folder)))


def claim(folder: str | Path) -> None:
    """Se llama antes de editar. Si la campaña ya es de este proceso no hace nada."""
    global _fd
    if str(folder) in _mine:
        return
    with _guard:
        key = _key(folder)
        at = _byte(key)
        if at not in _mine.values():
            try:
                if _fd is None:
                    FILE.parent.mkdir(parents=True, exist_ok=True)
                    _fd = os.open(FILE, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOINHERIT", 0))
                _lock(_fd, at, True)
            except OSError as exc:
                if _fd is None or exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                    logger.error(f"No se pudo comprobar si otro crAIX edita la campaña: {exc}")
                    raise LockUnavailable("crAIX no puede comprobar si otra ventana está editando esta campaña, así que no cambió nada. Puede seguir "
                                          f"mirándola. Revise que su usuario pueda escribir en {FILE.parent} y vuelva a intentarlo.") from exc
                raise InUse(f"Otra ventana de crAIX en este equipo está editando «{Path(folder).name}». Ciérrela y vuelva a intentarlo; aquí no se cambió nada.") from None
        _mine[str(folder)] = at


def release(folder: str | Path) -> None:
    """La suelta sin cerrar el programa."""
    with _guard:
        at = _byte(_key(folder))
        if at in _mine.values():
            for k in [k for k, v in _mine.items() if v == at]:
                del _mine[k]
            _lock(_fd, at, False)

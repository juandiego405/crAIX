"""
Rutas de una campaña sin preguntarle al disco por cada archivo.

Una pantalla recorre cientos de recortes, y Path.resolve() y Path.exists() van al disco una vez por cada uno: con 1500 videos eran
varios segundos por aprobacion. Aqui las rutas se calculan como texto y cada carpeta se lee una sola vez.
"""

from __future__ import annotations

import functools
import os
import threading
from contextlib import contextmanager
from pathlib import Path


def rel(folder: str | Path, path: str | Path) -> str | None:
    """La ruta dentro de la campaña, con «/»; None si esta por fuera. No sirve como permiso: para abrir lo que pide la pagina, resolve()."""
    base, p = os.path.normpath(str(folder)), os.path.normpath(str(path))
    a, b = os.path.normcase(base).rstrip("\\/") + os.sep, os.path.normcase(p)
    if os.path.isabs(p) and b.startswith(a) and len(b) > len(a):
        return p[len(a):].replace("\\", "/")
    try:                                                 # otra forma de escribirla: enlace, nombre corto o ruta relativa
        return Path(path).resolve().relative_to(Path(folder).resolve()).as_posix()
    except (ValueError, OSError):
        return None


class Present:
    """¿Existe el archivo? Se crea uno por consulta: recuerda lo que habia en cada carpeta mientras se arma una respuesta."""

    def __init__(self):
        self._seen: dict[str, set[str]] = {}

    def __call__(self, path: str | Path) -> bool:
        head, name = os.path.split(os.path.normcase(os.path.normpath(str(path))))
        if head not in self._seen:
            try:
                with os.scandir(head) as entries:
                    self._seen[head] = {os.path.normcase(e.name) for e in entries}
            except OSError:
                self._seen[head] = set()
        return name in self._seen[head]


_local = threading.local()


@contextmanager
def once():
    """Mientras dura, cada lista (`shared`) se arma una sola vez en este hilo. Solo para armar una respuesta: adentro no se guarda nada."""
    if getattr(_local, "memo", None) is not None:
        yield
        return
    _local.memo = {}
    try:
        yield
    finally:
        _local.memo = None


def shared(fn):
    @functools.wraps(fn)
    def inner(self, folder, *args):
        memo = getattr(_local, "memo", None)
        if memo is None:
            return fn(self, folder, *args)
        key = (fn.__qualname__, os.path.normcase(str(folder)), args)
        if key not in memo:
            memo[key] = fn(self, folder, *args)
        return memo[key]
    return inner

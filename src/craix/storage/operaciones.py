"""
Diario de una decision: lo que mueve archivos, cambia registros y se anota en la trazabilidad queda completo o no queda.

Antes de cada paso se escribe en <campaña>/_craix_operacion.jsonl lo que se va a hacer. El registro se guarda con el numero de la operacion en la
misma transaccion, asi que al volver de un corte se sabe de que lado quedo:
  * el registro no se guardo: los archivos vuelven a su sitio;
  * se guardo: se completa la trazabilidad. El diario guarda los bytes exactos que se iban a anotar y donde empezaban, asi que una fila a medias
    se reemplaza por la completa sin comparar contenidos: dos decisiones iguales son dos filas, cada una con su `operacion`.
Las rutas van relativas a la campaña, que puede cambiar de carpeta. Un solo crAIX y una decision a la vez (escritor, one_at_a_time): un diario basta.
"""

from __future__ import annotations

import base64
import csv
import io
import json
import os
import shutil
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from ..logging_setup import get_logger
from . import detections_json as D
from .escritor import StoreError

FILE = "_craix_operacion.jsonl"
ID = "operacion"                                         # columna de la trazabilidad: operacion-fila
BOM = b"\xef\xbb\xbf"
logger = get_logger(__name__)
csv_lock = threading.RLock()                             # quien lee la trazabilidad no ve una fila a medias


class Unwritten(StoreError):
    """La decision quedo guardada y falta su linea en la trazabilidad: el diario la conserva."""


class Operation:
    def __init__(self, json_path: Path):
        self.json, self.folder, self.id = Path(json_path), Path(json_path).parent, uuid.uuid4().hex
        self.path, self.begun, self.line = self.folder / FILE, False, None

    def _add(self, **line) -> None:
        with open(self.path, "a" if self.begun else "w", encoding="utf-8") as fh:
            if not self.begun:
                fh.write(json.dumps({"id": self.id}) + "\n")
            fh.write(json.dumps(line, ensure_ascii=False) + "\n")
            fh.flush()
            os.fsync(fh.fileno())                        # en el disco antes de mover nada
        self.begun = True

    def _rel(self, p: Path) -> str:
        try:
            return Path(p).relative_to(self.folder).as_posix()
        except ValueError:
            return str(p)

    def move(self, src: Path, dest: Path, how=None) -> None:
        self._add(de=self._rel(src), a=self._rel(dest))
        how(src, dest) if how else Path(src).replace(dest)

    def made(self, path: Path) -> None:
        """Un archivo nuevo de esta decision: si no se guarda, sobra."""
        self._add(a=self._rel(path))

    def note(self, trace: Path, *rows: dict) -> None:
        """Lo que se va a anotar en la trazabilidad (al salir de `operation`). Vale la ultima llamada."""
        if not rows:
            return
        with csv_lock:
            columns = _columns(self.json, trace, list(rows[0]))
            size, text = trace.stat().st_size if trace.exists() else 0, io.StringIO(newline="")
            w = csv.DictWriter(text, fieldnames=columns, delimiter=";", restval="")
            if not size:
                w.writeheader()
            elif not _ends_line(trace):
                text.write("\r\n")                       # una fila sin terminar de antes: la nueva no se le pega
            w.writerows({**r, ID: f"{self.id[:12]}-{n}"} for n, r in enumerate(rows, 1))
        data = (b"" if size else BOM) + text.getvalue().encode("utf-8")
        self.line = {"anota": self._rel(trace), "desde": size, "texto": base64.b64encode(data).decode(), "columnas": columns}
        self._add(**self.line)

    def record(self) -> None:
        if self.line:
            _write_down(self.json, [self.line])

    def update(self, fn, **kw):
        return D.update(self.json, fn, operation=self.id, **kw)

    def commit(self) -> None:
        """Para una decision que no cambia registros."""
        if self.begun:
            self._add(hecho=True)


@contextmanager
def operation(json_path: Path):
    op = Operation(json_path)
    try:
        yield op
        op.record()
    except BaseException as failed:
        try:
            saved = settle(json_path, told=False)
        except Exception as exc:                         # noqa: BLE001 - el diario queda: se termina antes de la proxima decision
            logger.error(f"Una decisión quedó a medias y se terminará después: {exc}")
            if _saved(json_path, op.id):
                raise Unwritten("La decisión se guardó, pero falta su línea en la trazabilidad "
                                f"({failed}). crAIX la escribirá antes de la próxima decisión: no la repita.") from failed
            raise failed
        if saved and isinstance(failed, OSError):        # solo fallaba anotarla, y ya quedo
            return
        raise
    if op.begun:
        _forget(op.path)


def _forget(path: Path) -> None:
    for wait in (0.01, 0.05, 0.2, 0):
        try:
            return path.unlink(missing_ok=True)
        except PermissionError:                          # OneDrive o el antivirus; si se queda, repetir lo que dice no cambia nada
            time.sleep(wait)


def pending(folder: Path) -> bool:
    return (Path(folder) / FILE).exists()


def _lines(path: Path) -> list[dict]:
    lines = []
    for raw in path.read_bytes().splitlines():
        try:
            lines.append(json.loads(raw.decode("utf-8")))
        except ValueError:                               # la ultima, cortada al escribirla: su paso no alcanzo a empezar
            break
    return lines


def _saved(json_path: Path, op: str) -> bool:
    path = Path(json_path).parent / FILE
    return D.last_operation(json_path) == op or (path.exists() and any(s.get("hecho") for s in _lines(path)[1:]))


def settle(json_path: Path, told: bool = True) -> bool:
    """Termina o deshace la decision que se corto, y dice si quedo guardada. Repetirlo no hace daño. Si un archivo esta en uso lanza OSError y el
    diario se conserva."""
    json_path = Path(json_path)
    path = json_path.parent / FILE
    if not path.exists():
        return False
    lines = _lines(path)
    steps, saved = lines[1:], False
    if steps:
        saved = _saved(json_path, lines[0]["id"])
        if saved:
            _write_down(json_path, steps)
        else:
            _undo(json_path, steps)
        if told:
            files = [Path(s["a"]).name for s in steps if s.get("de")]
            text = (f"Una corrección se cortó a la mitad{' (' + files[0] + ')' if files else ''}. " +
                    ("Ya estaba guardada y quedó completa." if saved else "Todo volvió a como estaba: repítala si hace falta."))
            logger.warning(text)
            D.add_notice(json_path, text)
    _forget(path)
    return saved


def _undo(json_path: Path, steps: list[dict]) -> None:
    folder = json_path.parent
    for s in reversed(steps):
        if "a" not in s:
            continue
        dest, src = folder / s["a"], folder / s["de"] if s.get("de") else None
        if src is None:
            dest.unlink(missing_ok=True)
        elif not dest.exists():
            if not src.exists():
                logger.error(f"No se encuentran {src} ni {dest}: una corrección se cortó mientras se movía.")
        elif src.exists():                               # copia a medias: vale el original
            aside = D._backup(json_path, "copia_a_medias")
            dest.replace(aside.with_name(f"{aside.name}_{dest.name}"))
        else:
            src.parent.mkdir(parents=True, exist_ok=True)
            dest.replace(src)


# ------------------------------------------------------------------ la trazabilidad
def _header(trace: Path) -> list[str]:
    with open(trace, newline="", encoding="utf-8-sig") as fh:
        return next(csv.reader(fh, delimiter=";"), [])


def _columns(json_path: Path, trace: Path, wanted: list[str]) -> list[str]:
    """Las columnas del CSV, en su orden. Si es de una version anterior se le agregan las que falten sin quitar ninguna."""
    wanted = [c for c in wanted if c != ID] + [ID]
    if not trace.exists() or not trace.stat().st_size:
        return wanted
    have = _header(trace)
    if not set(have) & set(wanted):
        raise StoreError(f"«{trace.name}» tiene otro formato (¿se guardó desde Excel separado por comas?). Guárdelo separado por punto y coma o muévalo "
                         "a otra carpeta. No se cambió nada.")
    lack = [c for c in wanted if c not in have]
    if lack:
        keep, tmp = _copy(json_path, trace), trace.with_suffix(".tmp")
        with open(keep, newline="", encoding="utf-8-sig") as src, open(tmp, "w", newline="", encoding="utf-8-sig") as out:
            rows = csv.reader(src, delimiter=";")
            w = csv.writer(out, delimiter=";")
            w.writerow(next(rows) + lack)
            w.writerows(r[:len(have)] + [""] * (len(have) - len(r)) + [""] * len(lack) for r in rows if r)
            out.flush()
            os.fsync(out.fileno())
        D.swap(tmp, trace)
    return have + lack


def _copy(json_path: Path, trace: Path) -> Path:
    keep = D._backup(json_path, trace.stem).with_suffix(".csv")
    shutil.copy2(trace, keep)
    return keep


def _ends_line(path: Path) -> bool:
    with open(path, "rb") as fh:
        fh.seek(-1, os.SEEK_END)
        return fh.read(1) in b"\r\n"


def _write(trace: Path, size: int, data: bytes) -> None:
    """Deja el CSV terminado exactamente en `data` a partir de `size`, y lo comprueba leyendolo."""
    with csv_lock:
        with open(trace, "r+b" if trace.exists() else "w+b") as fh:
            fh.seek(size)
            fh.truncate()
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
            fh.seek(size)
            if fh.read() != data:
                raise OSError(f"no se pudo comprobar lo escrito en {trace.name}")


def _write_down(json_path: Path, steps: list[dict]) -> None:
    last = next((s for s in reversed(steps) if "anota" in s), None)
    if not last:
        return
    trace = json_path.parent / last["anota"]
    if "texto" not in last:                              # diario de la version anterior: no dice donde empezaba
        columns = _columns(json_path, trace, list(last["filas"][0]))
        return _amend(json_path, trace, columns, [[r.get(c, "") for c in columns] for r in last["filas"]], "")
    data, size = base64.b64decode(last["texto"]), last["desde"]
    now = trace.stat().st_size if trace.exists() else 0
    if size <= now <= size + len(data):
        tail = b""
        if now:
            with open(trace, "rb") as fh:
                fh.seek(size)
                tail = fh.read()
        if data.startswith(tail):                        # nada, una parte (aunque corte una letra) o todo
            return _write(trace, size, data) if tail != data else None
    # Alguien cambio el CSV despues del corte (Excel, otra copia): se busca cada fila por su identificador.
    rows = list(csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), delimiter=";"))
    rows = [r for r in rows if r and r != last["columnas"]]
    _amend(json_path, trace, last["columnas"], rows, ID)


def _amend(json_path: Path, trace: Path, columns: list[str], rows: list[list[str]], key: str) -> None:
    """Agrega las filas que falten al final de un CSV que no es el que dejo el corte. Antes se guarda una copia; lo que tenga no se toca."""
    have, found = columns, set()
    if trace.exists() and trace.stat().st_size:
        _copy(json_path, trace)
        have = _columns(json_path, trace, columns)
        with open(trace, newline="", encoding="utf-8-sig") as fh:
            for r in csv.DictReader(fh, delimiter=";"):  # fila por fila: el historial no se carga en memoria
                found.add(r.get(key) if key else None)
                if not key:
                    found.update(n for n, x in enumerate(rows) if all((r.get(c) or "") == v for c, v in zip(columns, x)))
    lack = [dict(zip(columns, x)) for n, x in enumerate(rows) if (dict(zip(columns, x))[key] if key else n) not in found]
    if not lack:
        return
    size, text = trace.stat().st_size if trace.exists() else 0, io.StringIO(newline="")
    w = csv.DictWriter(text, fieldnames=have, delimiter=";", restval="", extrasaction="ignore")
    if not size:
        w.writeheader()
    elif not _ends_line(trace):
        text.write("\r\n")
    w.writerows(lack)
    _write(trace, size, (b"" if size else BOM) + text.getvalue().encode("utf-8"))

"""
Diario de una decision: lo que mueve archivos, cambia registros y se anota en la trazabilidad queda completo o no queda.

Antes de cada paso se escribe en <campaña>/_craix_operacion.jsonl lo que se va a hacer. El registro se guarda con el numero de la operacion en la
misma transaccion, asi que al volver de un corte se sabe de que lado quedo:
  * el registro no se guardo: los archivos vuelven a su sitio;
  * se guardo: se anota en la trazabilidad lo que faltara.
Las rutas van relativas a la campaña, que puede cambiar de carpeta. Un solo crAIX y una decision a la vez (escritor, one_at_a_time): un diario basta.
"""

from __future__ import annotations

import csv
import json
import os
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from ..logging_setup import get_logger
from . import detections_json as D

FILE = "_craix_operacion.jsonl"
logger = get_logger(__name__)


class Operation:
    def __init__(self, json_path: Path):
        self.json, self.folder, self.id = Path(json_path), Path(json_path).parent, uuid.uuid4().hex
        self.path, self.begun = self.folder / FILE, False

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
        """Lo que se va a anotar en la trazabilidad. Vale la ultima llamada."""
        self._add(anota=self._rel(trace), filas=[{k: "" if v is None else str(v) for k, v in r.items()} for r in rows])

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
    except BaseException:
        try:
            settle(json_path, told=False)
        except Exception as exc:                         # noqa: BLE001 - el diario queda: se termina antes de la proxima decision
            logger.error(f"Una decisión quedó a medias y se terminará después: {exc}")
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


def settle(json_path: Path, told: bool = True) -> None:
    """Termina o deshace la decision que se corto. Repetirlo no hace daño. Si un archivo esta en uso lanza OSError y el diario se conserva."""
    json_path = Path(json_path)
    folder, path = json_path.parent, json_path.parent / FILE
    if not path.exists():
        return
    lines = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        try:
            lines.append(json.loads(raw))
        except ValueError:                               # la ultima, cortada al escribirla: su paso no alcanzo a empezar
            break
    steps = lines[1:]
    if steps:
        saved = any(s.get("hecho") for s in steps) or D.last_operation(json_path) == lines[0]["id"]
        if saved:
            _write_down(folder, steps)
        else:
            _undo(json_path, steps)
        if told:
            files = [Path(s["a"]).name for s in steps if s.get("de")]
            text = (f"Una corrección se cortó a la mitad{' (' + files[0] + ')' if files else ''}. " +
                    ("Ya estaba guardada y quedó completa." if saved else "Todo volvió a como estaba: repítala si hace falta."))
            logger.warning(text)
            D.add_notice(json_path, text)
    _forget(path)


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


def _write_down(folder: Path, steps: list[dict]) -> None:
    last = next((s for s in reversed(steps) if "anota" in s), None)
    if not last or not last["filas"]:
        return
    trace, rows = folder / last["anota"], last["filas"]
    columns = list(rows[0])
    have: list[dict] = []
    if trace.exists():
        with open(trace, newline="", encoding="utf-8-sig") as fh:
            reader = csv.DictReader(fh, delimiter=";")
            have, columns = list(reader), list(reader.fieldnames or columns)
    short = [{c: r.get(c, "") for c in columns} for r in rows]
    missing = [r for r in short if r not in have]
    if missing:
        new = not trace.exists()
        with open(trace, "a", newline="", encoding="utf-8-sig") as fh:
            w = csv.DictWriter(fh, fieldnames=columns, delimiter=";")
            if new:
                w.writeheader()
            w.writerows(missing)

"""
Registros de una campaña: lo que MegaDetector encontro, los recortes, las especies y las correcciones.

Se guardan en _craix_datos.db (SQLite), dentro de la carpeta de la campaña: cada cambio escribe solo los registros que cambiaron y, si
se va la luz, queda como estaba antes o como quedo despues, nunca a medias. Quien llama sigue trabajando con la lista de registros.

video_detections.json es la copia para otros programas (y el respaldo): se actualiza sola unos segundos despues de cada cambio. Si otro
programa la modifica, o la campaña viene de una version anterior, se vuelve a leer de ahi.

Las rutas dentro de la carpeta se guardan relativas a ella: la campaña se puede mover de carpeta, de disco o de equipo.
"""

from __future__ import annotations

import atexit
import datetime as dt
import hashlib
import json
import random
import os
import re
import sqlite3
import threading
import time
from contextlib import closing
from pathlib import Path

try:
    import orjson
except ImportError:                                      # sin el paquete funciona igual, mas lento
    orjson = None

from ..logging_setup import get_logger
from .escritor import Busy, CannotEdit, Conflict, StoreError, claim
from .importacion import lost

logger = get_logger(__name__)

DB_NAME, BACKUPS = "_craix_datos.db", "_craix_respaldos"
WAIT_S = 10.0                                             # lo que se espera si otro programa tiene ocupada la base
MIRROR_S = 8.0                                            # cada cuanto, como mucho, se actualiza la copia en JSON mientras hay cambios
HOME = b'"@craix/'                                        # una ruta dentro de la campaña
SCHEMA = """
CREATE TABLE IF NOT EXISTS registros (pos INTEGER PRIMARY KEY, archivo TEXT, datos TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS registros_archivo ON registros (archivo);
CREATE TABLE IF NOT EXISTS traslados (origen TEXT PRIMARY KEY, destino TEXT NOT NULL, con_registro INTEGER NOT NULL, fecha TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS ilegibles (archivo TEXT PRIMARY KEY, motivo TEXT NOT NULL, leidos INTEGER, total INTEGER, fecha TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS estado (clave TEXT PRIMARY KEY, valor TEXT NOT NULL);
"""

_lock = threading.RLock()
_timers: dict[str, threading.Timer] = {}
on_save: list = []              # avisos tras guardar: fn(ruta). El lector local copia de ahi las especies confirmadas


def _norm(path: str | Path) -> str:
    return os.path.normcase(os.path.normpath(str(path)))


def _now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


# ------------------------------------------------------------------ texto de un registro
def _dumps(value) -> bytes:
    if orjson is not None:
        try:
            return orjson.dumps(value)
        except TypeError:                                # claves que no son texto, numeros de numpy…
            pass
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _loads(raw: bytes | str):
    return orjson.loads(raw) if orjson is not None else json.loads(raw)


def _pattern(folder: str | Path) -> re.Pattern:
    """Una cadena JSON que es una ruta dentro de `folder`, este escrita con \\ o con / y con cualquier mayuscula."""
    parts = [re.escape(json.dumps(p, ensure_ascii=False)[1:-1].encode()) for p in re.split(r"[\\/]+", str(folder).rstrip("\\/"))]
    return re.compile(rb'"' + rb"(?:\\\\|/)+".join(parts) + rb'(?:\\\\|/)([^"]*)"', re.IGNORECASE)


def _pack(raw: bytes, inside: re.Pattern) -> bytes:
    return inside.sub(lambda m: HOME + m[1].replace(b"\\\\", b"/") + b'"', raw)


_PACKED = re.compile(re.escape(HOME) + rb'([^"]*)"')


def _unpack(raw: bytes, folder: Path) -> bytes:
    base, sep = json.dumps(str(folder), ensure_ascii=False)[1:-1].encode(), b"\\\\" if os.sep == "\\" else b"/"
    if not base.endswith(sep):
        base += sep
    return _PACKED.sub(lambda m: b'"' + base + m[1].replace(b"/", sep) + b'"', raw)


def _rel(folder: Path, path: str | Path) -> str:
    """La ruta dentro de la campaña, igual aunque cambien las mayusculas o la barra."""
    try:
        return Path(os.path.relpath(str(path), str(folder))).as_posix()
    except ValueError:                                   # otro disco
        return str(path)


def _moved(raw: bytes, records: list[dict], folder: Path) -> bytes:
    """Un JSON escrito cuando la campaña estaba en otra carpeta: sus rutas pasan a la de ahora, si los archivos estan aqui."""
    here, seen = _norm(folder), set()
    for r in records:
        parents = Path(str(r.get("video_filepath") or "")).parents
        if len(parents) < 4 or _norm(parents[2]) == here or str(parents[2]) in seen:
            continue
        if (folder / Path(r["video_filepath"]).relative_to(parents[2])).is_file():
            seen.add(str(parents[2]))
    for old in seen:
        raw = _unpack(_pack(raw, _pattern(old)), folder)
        logger.info(f"La campaña estaba en {old}: sus registros pasan a {folder}.")
    return raw


# ------------------------------------------------------------------ archivo JSON
def _insist(fn):
    """En Windows no se puede reemplazar un archivo que alguien lee en ese instante (la pantalla, OneDrive, el antivirus), ni leerlo mientras se
    reemplaza. Muchos intentos cortos y desiguales: con esperas largas se puede coincidir siempre con el otro."""
    end = time.monotonic() + 3
    while True:
        try:
            return fn()
        except PermissionError:
            if time.monotonic() > end:
                raise
            time.sleep(random.uniform(0.001, 0.02))


def swap(tmp: Path, path: Path) -> None:
    """Cambia el archivo por el nuevo."""
    _insist(lambda: tmp.replace(path))


def read_steady(path: Path) -> str:
    """Lee un archivo que otro crAIX puede estar cambiando con `swap`."""
    return _insist(lambda: path.read_text(encoding="utf-8"))


def _read_json(path: Path) -> tuple[list[dict], bytes]:
    raw = path.read_bytes()
    raw = raw.removeprefix(b"\xef\xbb\xbf")
    data = json.loads(raw)                               # no orjson: aqui puede venir NaN de otro programa
    if not isinstance(data, list) or not all(isinstance(r, dict) and isinstance(r.get("video_filepath") or "", str) for r in data):
        raise ValueError("no tiene la estructura de los registros de crAIX")
    fixed = _moved(raw, data, path.parent)
    return (data if fixed is raw else json.loads(fixed)), raw


def _sign(path: Path) -> str:
    try:
        st = path.stat()
        return f"{st.st_mtime_ns}:{st.st_size}"
    except OSError:
        return ""


# ------------------------------------------------------------------ base de datos
def database(path: str | Path) -> Path:
    return Path(path).with_name(DB_NAME)


def _open(path: Path) -> sqlite3.Connection:
    """Una conexion por operacion: entre una y otra el archivo queda libre para moverlo, copiarlo o sincronizarlo. Sin WAL: funciona tambien
    en OneDrive y en carpetas de red, y no deja archivos sueltos al lado."""
    return sqlite3.connect(database(path), timeout=WAIT_S, isolation_level=None)


def _state(con, key: str, value: str | None = None) -> str:
    if value is not None:
        con.execute("INSERT INTO estado VALUES (?, ?) ON CONFLICT (clave) DO UPDATE SET valor = excluded.valor", (key, value))
        return value
    row = con.execute("SELECT valor FROM estado WHERE clave = ?", (key,)).fetchone()
    return row[0] if row else ""


def _backup(path: Path, name: str) -> Path:
    folder = path.parent / BACKUPS
    folder.mkdir(exist_ok=True)
    return folder / f"{name}_{dt.datetime.now():%Y%m%d_%H%M%S_%f}"


def _write(con, path: Path, records: list[dict]) -> int:
    """Deja en la base exactamente `records`, tocando solo las filas que cambian. Devuelve cuantas."""
    inside = _pattern(path.parent)
    new = [_pack(_dumps(r), inside).decode("utf-8") for r in records]
    old = con.execute("SELECT pos, datos FROM registros ORDER BY pos").fetchall()
    a = 0
    while a < min(len(old), len(new)) and old[a][1] == new[a]:
        a += 1
    z = 0
    while z < min(len(old), len(new)) - a and old[-1 - z][1] == new[-1 - z]:
        z += 1
    if len(new) > len(old) and z:                        # entro uno en medio: lo que sigue se vuelve a numerar
        z = 0
    was, now = old[a:len(old) - z], list(range(a, len(new) - z))
    name = lambda k: _rel(path.parent, records[k].get("video_filepath") or "") if isinstance(records[k], dict) else ""    # noqa: E731
    for (pos, text), k in zip(was, now):
        if text != new[k]:
            con.execute("UPDATE registros SET archivo = ?, datos = ? WHERE pos = ?", (name(k), new[k], pos))
    con.executemany("DELETE FROM registros WHERE pos = ?", [(pos,) for pos, _ in was[len(now):]])
    con.executemany("INSERT INTO registros (archivo, datos) VALUES (?, ?)", [(name(k), new[k]) for k in now[len(was):]])
    return max(len(was), len(now))


def _touch(con) -> None:
    _state(con, "cambio", str(int(_state(con, "cambio") or 0) + 1))


def _import(con, path: Path, first: bool) -> None:
    """Pasa el JSON a la base. Antes guarda una copia de lo que hubiera, y despues comprueba que quedo lo mismo."""
    records, raw = _read_json(path)
    rows = [] if first else _rows(con, path)
    if not first and (why := lost(rows, records, path.parent)):
        raise ValueError(why)
    if first and records:
        _backup(path, "video_detections_original").with_suffix(".json").write_bytes(raw)
    elif not first and rows != records:
        _backup(path, "video_detections_anterior").with_suffix(".json").write_bytes(_lines(rows))
    _write(con, path, records)
    inside = _pattern(path.parent)                       # sus rutas pueden venir con «/»: aqui quedan todas igual
    if _rows(con, path) != _loads(_unpack(_pack(_dumps(records), inside), path.parent)):
        raise ValueError("Los registros no quedaron iguales al pasarlos a la base de datos.")
    _touch(con)
    _state(con, "copia", _state(con, "cambio"))
    _state(con, "json", _sign(path))
    _state(con, "huella", hashlib.sha1(raw).hexdigest())
    if records:
        logger.info(f"{len(records)} registros de {path.name} pasaron a {DB_NAME}.")


def _texts(con) -> list[str]:
    return [t for t, in con.execute("SELECT datos FROM registros ORDER BY pos")]


def _rows(con, path: Path) -> list[dict]:
    return _parse(_texts(con), path)


def _parse(texts: list[str], path: Path) -> list[dict]:
    texts = [t.encode("utf-8") for t in texts]
    return _loads(_unpack(b"[" + b",".join(texts) + b"]", path.parent))


def _stale(con, path: Path) -> bool:
    """¿El JSON lo cambio otro programa? Moverlo o sincronizarlo cambia su fecha, no su contenido."""
    sign = _sign(path)
    return bool(sign) and sign != _state(con, "json") and hashlib.sha1(path.read_bytes()).hexdigest() != _state(con, "huella")


def _notice(con, text: str, file: Path | None = None) -> None:
    """Algo que la persona debe saber: se ve en Procesar hasta que lo cierre."""
    old = json.loads(_state(con, "avisos") or "[]")
    _state(con, "avisos", json.dumps([*old, {"fecha": _now(), "texto": text, "archivo": f"{BACKUPS}/{file.name}" if file else ""}][-20:], ensure_ascii=False))


def notices(path: Path) -> list[dict]:
    if not database(path).exists():
        return []
    try:
        with closing(_open(path)) as con:
            return json.loads(_state(con, "avisos") or "[]")
    except sqlite3.DatabaseError:
        return []


def add_notice(path: Path, text: str) -> None:
    if database(path).exists():
        _run(path, lambda con: _notice(con, text))


def clear_notices(path: Path, seen: list[dict]) -> list[dict]:
    """Quita los que la persona vio en pantalla. Devuelve los que quedan: pudo llegar otro mientras los leia."""
    def fn(con):
        left = [n for n in json.loads(_state(con, "avisos") or "[]") if n not in seen]
        _state(con, "avisos", json.dumps(left, ensure_ascii=False))
        return left
    return _run(path, fn) if database(path).exists() else []


def _aside(path: Path) -> Path:
    copy = _backup(path, "video_detections_de_otro_programa").with_suffix(".json")
    copy.write_bytes(path.read_bytes())
    return copy


def _begin(con, path: Path) -> None:
    """Abre una transaccion con la base creada y al dia con el JSON."""
    con.execute("PRAGMA synchronous=FULL")               # cada cambio queda en el disco antes de seguir
    con.execute("BEGIN IMMEDIATE")
    fresh = not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'estado'").fetchone()
    if fresh:
        for sql in SCHEMA.split(";"):
            con.execute(sql)
        _state(con, "version", "1")
    if fresh and path.exists():
        _import(con, path, first=True)
    elif not fresh and _stale(con, path):
        if _state(con, "cambio") != _state(con, "copia"):        # los dos cambiaron: manda la base y lo ajeno se guarda aparte
            aside = _aside(path)
            logger.warning(f"Otro programa cambió {path.name} a la vez que crAIX. Su versión quedó en {BACKUPS}/{aside.name}.")
            _state(con, "json", _sign(path))
            _state(con, "huella", hashlib.sha1(path.read_bytes()).hexdigest())
            _notice(con, f"Otro programa cambió {path.name} al mismo tiempo que crAIX. Se conservó lo de crAIX.", aside)
            return
        con.execute("SAVEPOINT importar")
        try:
            _import(con, path, first=False)
        except ValueError as exc:                        # a medio escribir o dañado: la base sigue mandando y lo reescribe
            con.execute("ROLLBACK TO importar")              # nada de lo ajeno queda a medias
            aside = _aside(path)
            logger.warning(f"{path.name} no se usó: {exc}. Se conserva lo guardado en {DB_NAME} y ese archivo queda en {BACKUPS}/{aside.name}.")
            _notice(con, f"Otro programa cambió {path.name} y no se usó: {'está dañado o a medio escribir' if isinstance(exc, json.JSONDecodeError) else exc}. "
                         "Sus registros siguen como estaban.", aside)
            _state(con, "json", _sign(path))
            _state(con, "huella", hashlib.sha1(path.read_bytes()).hexdigest())
            _touch(con)


def _locked(exc: BaseException) -> bool:
    return isinstance(exc, sqlite3.OperationalError) and ("locked" in str(exc) or "busy" in str(exc))


_BUSY = "Otro programa tiene ocupados los datos de la campaña. No se guardó el cambio: espere un momento y vuelva a intentarlo."


def _run(path: Path, fn, once=lambda: False):
    """fn(con) dentro de una transaccion. Si la base esta dañada se aparta, se rehace con el JSON y se intenta otra vez; no, si `once()` dice que
    ya se ejecuto lo que no se puede repetir (mover un recorte, decidir con lo que habia)."""
    path = Path(path)
    with _lock:
        for again in (False, True):
            with closing(_open(path)) as con:
                try:
                    _begin(con, path)
                    out = fn(con)
                    con.execute("COMMIT")
                    return out
                except BaseException as exc:
                    if con.in_transaction:
                        con.execute("ROLLBACK")
                    broken = isinstance(exc, sqlite3.DatabaseError) and not isinstance(exc, (sqlite3.OperationalError, sqlite3.IntegrityError, sqlite3.ProgrammingError))
                    if _locked(exc):
                        raise Busy(_BUSY) from exc
                    if again or not broken or once():
                        raise
                    logger.error(f"{DB_NAME} está dañada ({exc}): se aparta y se rehace con {path.name}.")
            swap(database(path), _backup(path, "craix_datos_danada").with_suffix(".db"))


# ------------------------------------------------------------------ copia en JSON
def _lines(records: list) -> bytes:
    """Un registro por linea: compacto, y se puede leer y comparar."""
    return b"[\n" + b",\n".join(_dumps(r) for r in records) + b"\n]\n" if records else b"[]\n"


def mirror(path: str | Path) -> None:
    """Escribe video_detections.json con lo que hay en la base. Lo lento (armar y escribir el archivo) va sin bloquear: mientras tanto se
    puede seguir procesando y corrigiendo. Si cambia algo en medio, la copia queda como estaba al empezar y se programa otra."""
    path = Path(path)
    with _lock:
        if t := _timers.pop(str(path), None):
            t.cancel()
        if not database(path).exists():
            return

        def look(con):
            state = [_state(con, k) for k in ("cambio", "copia", "json")]
            return None if path.exists() and state[0] == state[1] else (state, _texts(con))
        todo = _run(path, look)
    if todo is None:
        return
    (version, copied, signed), texts = todo
    raw, tmp = _lines(_parse(texts, path)), path.with_name(f"{path.stem}.{threading.get_ident()}.tmp")

    def publish(con):
        if [_state(con, "copia"), _state(con, "json")] != [copied, signed]:      # otro programa u otra copia llegaron antes
            return False
        swap(tmp, path)
        _state(con, "copia", version)
        _state(con, "json", _sign(path))
        _state(con, "huella", hashlib.sha1(raw).hexdigest())
        return _state(con, "cambio") == version
    try:
        tmp.write_bytes(raw)
        with _lock:
            if not _run(path, publish):
                _later(path)
    finally:
        tmp.unlink(missing_ok=True)


def _late(path: Path) -> None:
    try:
        mirror(path)
    except Exception as exc:                             # noqa: BLE001 - la base ya esta guardada: se reintenta con el proximo cambio
        logger.warning(f"No se actualizó {path.name}: {exc}")


def _later(path: Path) -> None:
    if str(path) not in _timers:
        t = _timers[str(path)] = threading.Timer(max(MIRROR_S, 0), _late, args=(path,))
        t.daemon = True
        t.start()


def _saved(path: Path) -> None:
    if MIRROR_S <= 0 or not path.exists():
        _late(path)
    else:
        _later(path)
    for fn in on_save:
        fn(path)


def flush() -> None:
    """Al cerrar crAIX, o antes de que otro programa lea las campañas."""
    for key in list(_timers):
        _late(Path(key))


atexit.register(flush)


# ------------------------------------------------------------------ lo que usa el resto de crAIX
def load(path: str | Path) -> list[dict]:
    path = Path(path)
    if database(path).exists():
        with _lock:
            try:
                with closing(_open(path)) as con:
                    if con.execute("SELECT 1 FROM sqlite_master WHERE name = 'estado'").fetchone() and not _stale(con, path):
                        if not path.exists() or _state(con, "copia") != _state(con, "cambio"):     # se cerro antes de actualizar la copia
                            _later(path)
                        return _rows(con, path)
            except sqlite3.OperationalError as exc:
                if _locked(exc):
                    raise Busy(_BUSY) from exc
                raise
            except sqlite3.DatabaseError:
                pass                                     # dañada: _run la rehace
            return _run(path, lambda con: _rows(con, path))
    return _read_json(path)[0] if path.exists() else []  # una campaña que solo se mira no se convierte


def read(path: str | Path) -> list[dict]:
    """Como load, pero si no se puede leer lo dice: una campaña que no se pudo abrir no es una campaña vacía."""
    try:
        return load(path)
    except StoreError:
        raise
    except Exception as exc:                             # noqa: BLE001
        logger.warning("No se pudieron leer los registros de %s: %s", path, exc)
        raise StoreError("No se pudieron leer los registros de la campaña. No se cambió nada: cierre los programas que estén usando la carpeta y vuelva a intentarlo.") from exc


def versioned(path: str | Path) -> tuple[list[dict], str]:
    """Los registros y su version, leidos a la vez. Para lo que tarda entre leer y guardar: save(..., expected=version)."""
    path = Path(path)
    claim(path.parent)
    return _run(path, lambda con: (_rows(con, path), _state(con, "cambio")))


def save(path: str | Path, records: list[dict], expected: str | None = None) -> None:
    """Deja exactamente `records`. Con `expected`, solo si nadie guardo nada desde esa version; si no, Conflict y no se cambia nada.
    Para modificar lo que hay, `update`."""
    path = Path(path)
    claim(path.parent)

    def fn(con):
        if expected is not None and _state(con, "cambio") != expected:
            raise Conflict("Los registros de la campaña cambiaron mientras tanto. No se guardó nada: vuelva a abrirlos y repita el cambio.")
        _write(con, path, records)
        _touch(con)
    with _lock:
        _run(path, fn)
        _saved(path)


def find(records: list[dict], media_path: str | Path) -> int | None:
    target = _norm(media_path)
    for i, rec in enumerate(records):
        if _norm(rec.get("video_filepath", "")) == target:
            return i
    return None


def last_operation(path: Path) -> str:
    """La ultima decision guardada con su diario (ver operaciones)."""
    return _run(path, lambda con: _state(con, "operacion")) if database(path).exists() else ""


def update(path: Path, fn, files=(), crops=(), operation: str = "") -> object:
    """Aplica fn(records) -> resultado y guarda lo que cambio, todo o nada. Leer, cambiar y guardar son una sola transaccion: si otro proceso
    edita a la vez espera su turno y parte de lo que este dejo. fn se ejecuta una sola vez, debe ser breve y no puede volver a leer ni guardar
    registros. Los avisos (`on_save`) salen cuando ya quedo guardado, nunca si falla.

    `files` o `crops` (rutas) dicen que registros va a cambiar: solo se leen y escriben esos. fn recibe entonces una lista mas corta, en la
    que no puede agregar ni quitar. Si alguno no aparece, se trabaja con la campaña entera, como siempre."""
    path, done = Path(path), []
    claim(path.parent)

    def mine(records):
        done.append(True)
        return fn(records)

    def both(con):
        if operation:
            _state(con, "operacion", operation)          # se guarda con el cambio, o ninguno de los dos
        if files or crops:
            hit, result = _some(con, path, mine, files, crops)
            if hit:
                return result
        records = _rows(con, path)
        result = mine(records)
        _write(con, path, records)
        _touch(con)
        return result
    with _lock:
        result = _run(path, both, once=lambda: bool(done))
        _saved(path)
        return result


def _some(con, path: Path, fn, files, crops) -> tuple[bool, object]:
    rows = {}
    for f in {_rel(path.parent, f) for f in files}:
        found = con.execute("SELECT pos, datos FROM registros WHERE archivo = ?", (f,)).fetchall()
        if not found:
            return False, None
        rows.update(found)
    for c in crops:
        text = _pack(_dumps(str(c)), _pattern(path.parent)).decode("utf-8")
        found = con.execute("SELECT pos, datos FROM registros WHERE instr(datos, ?)", (text,)).fetchall()
        if not found:
            return False, None
        rows.update(found)
    order = sorted(rows)
    records = _parse([rows[p] for p in order], path)
    result = fn(records)
    if len(records) != len(order):
        raise ValueError("Con files o crops no se pueden agregar ni quitar registros.")
    inside, changed = _pattern(path.parent), False
    for pos, r in zip(order, records):
        text = _pack(_dumps(r), inside).decode("utf-8")
        if text != rows[pos]:
            con.execute("UPDATE registros SET archivo = ?, datos = ? WHERE pos = ?", (_rel(path.parent, r.get("video_filepath") or ""), text, pos))
            changed = True
    if changed:
        _touch(con)
    return True, result


# ------------------------------------------------------------------ mover un archivo con su registro
def add_and_move(path: Path, source: Path, target: Path, record: dict | None, move) -> None:
    """Guarda el registro y mueve el archivo como una sola cosa: si se corta en medio, `recover` lo termina."""
    folder = path.parent
    claim(folder)
    key = _rel(folder, source)

    def before(con):
        if record is not None:
            con.execute("INSERT INTO registros (archivo, datos) VALUES (?, ?)", (_rel(folder, target), _pack(_dumps(record), _pattern(folder)).decode("utf-8")))
            _touch(con)
        con.execute("INSERT OR REPLACE INTO traslados VALUES (?, ?, ?, ?)", (key, _rel(folder, target), int(record is not None), _now()))

    def after(con):
        con.execute("DELETE FROM traslados WHERE origen = ?", (key,))

    def undo(con):
        _undo(con, key, _rel(folder, target), record is not None)
    with _lock:
        _run(path, before)
        try:
            move(source, target)
        except BaseException:
            _run(path, undo)
            raise
        _run(path, after)
        if record is not None:
            _saved(path)


def _undo(con, key: str, target: str, recorded: bool) -> None:
    con.execute("DELETE FROM traslados WHERE origen = ?", (key,))
    if recorded:
        con.execute("DELETE FROM registros WHERE pos = (SELECT max(pos) FROM registros WHERE archivo = ?)", (target,))
        _touch(con)


def recover(path: Path) -> list[str]:
    """Traslados que un apagon dejo a medias. Si el archivo no alcanzo a moverse queda pendiente, como si no se hubiera procesado."""
    if not database(path).exists():
        return []
    try:
        claim(path.parent)
    except CannotEdit:                                   # no se corto: otro crAIX los puede estar moviendo ahora mismo
        return []

    def fn(con):
        back, lost, told = [], [], json.loads(_state(con, "perdidos") or "[]")
        for key, target, recorded in con.execute("SELECT origen, destino, con_registro FROM traslados").fetchall():
            src, dest = path.parent / key, path.parent / target
            if src.is_file():
                if dest.is_file():                       # copia a medias (o completa, sin borrar el original): vale el original
                    half = _backup(path, "copia_a_medias")
                    half = half.with_name(f"{half.name}_{dest.name}")
                    dest.replace(half)
                    _notice(con, f"{key} se estaba moviendo cuando se cortó el procesamiento. Se conservó el original y la copia se apartó.", half)
                _undo(con, key, target, bool(recorded))
            elif dest.is_file() or not con.execute("SELECT 1 FROM registros WHERE archivo = ?", (target,)).fetchone():
                con.execute("DELETE FROM traslados WHERE origen = ?", (key,))        # llego, o despues se paso a otra carpeta
            else:                                        # no esta en ninguna parte (disco o nube sin conectar): no se borra su registro
                lost.append(key)
                if key not in told:                      # una sola vez, aunque la persona ya haya cerrado el aviso
                    _notice(con, f"No se encuentra {key}: se estaba moviendo cuando se cortó el procesamiento. Su registro se conserva; "
                                 "conecte el disco o la nube donde estaba.")
                continue
            back.append(key)
        if lost != told:
            _state(con, "perdidos", json.dumps(lost, ensure_ascii=False))
        return back, lost
    back, lost = _run(path, fn)
    if lost:
        logger.error(f"No se encuentran {', '.join(lost)}: se estaban moviendo cuando se cortó el procesamiento. Sus registros se conservan.")
    if back:
        _saved(path)
        logger.warning(f"El procesamiento anterior se cortó mientras guardaba {', '.join(back)}: quedó recuperado.")
    return back


# ------------------------------------------------------------------ archivos que no se pudieron leer
def unreadable(path: Path) -> dict[str, dict]:
    """{ruta relativa: motivo, leidos, total, fecha}. No cuentan como pendientes ni como «sin animales»."""
    if not database(path).exists():
        return {}
    try:
        with closing(_open(path)) as con:
            return {a: {"motivo": m, "leidos": n, "total": t, "fecha": f} for a, m, n, t, f in con.execute("SELECT archivo, motivo, leidos, total, fecha FROM ilegibles")}
    except sqlite3.DatabaseError:
        return {}


def note_unreadable(path: Path, file: Path, reason: str, read: int = 0, total: int = 0) -> None:
    _run(path, lambda con: con.execute("INSERT OR REPLACE INTO ilegibles VALUES (?, ?, ?, ?, ?)", (_rel(path.parent, file), reason, read, total, _now())))


def retry_unreadable(path: Path, files: list[str] | None = None) -> int:
    """Vuelven a quedar pendientes (todos, o los que se digan)."""
    known = [f for f in unreadable(path) if files is None or f in files]
    if known:
        _run(path, lambda con: con.executemany("DELETE FROM ilegibles WHERE archivo = ?", [(f,) for f in known]))
    return len(known)

"""
«Se parece a…»: los recortes que una persona ya confirmo y mas se parecen a uno nuevo.

SpeciesNet no cambia y nada se decide aqui: solo se sugiere. Se compara el embedding del recorte con los de la memoria del lector que
sirven (especie confirmada por una persona mirando el recorte; nunca lo que acepto la IA ni lo aprobado en bloque).

Nunca se sugiere a partir del mismo animal: se dejan por fuera el mismo recorte, el mismo video (aunque este copiado en otra campaña) y lo
de esa camara a menos de 30 minutos. Asi, volver a procesar un lote ya revisado no «recuerda» las respuestas y lo que se mide es de verdad.

Memoria: hasta PER_SPECIES recortes por especie, de encuentros variados (5 KB cada uno; lo que pase de FAST_MB, la mitad). Se cargan al usarse y se
sueltan al empezar a procesar.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from pathlib import Path

import numpy as np

from ..logging_setup import get_logger
from . import memoria

VERY, NEAR = 0.25, 0.35            # distancia coseno: «muy parecido» y el limite para sugerir (medidos entre camaras distintas)
PER_SPECIES, SHOWN, CHUNK = 500, 3, 4096
FAST_MB = 256                       # hasta aqui, precision completa (compara mucho mas rapido); solo lo que no quepa, en media
FIELDS = ("rowid AS n, campana, recorte, huella, camara, archivo, momento, pais, prediccion, estado, etiqueta, via, revisor, fecha, "
          "CASE WHEN vector IS NULL THEN NULL ELSE 1 END AS vector")
log = get_logger(__name__)
_book: Book | None = None


def _video(name: str | None) -> str:
    """«05160010_r4.MOV» es 05160010.MOV renombrado al copiarlo."""
    return re.sub(r"_r\d+(?=\.\w+$)", "", Path(name or "").name.lower())


def _time(text: str | None) -> float:
    try:
        return dt.datetime.fromisoformat(text).timestamp() if text else np.nan
    except ValueError:
        return np.nan


def _varied(rows: list[dict]) -> list[dict]:
    """Hasta PER_SPECIES por especie: uno de cada encuentro por turnos, primero los mas recientes."""
    out, by = [], defaultdict(lambda: defaultdict(list))
    for r in sorted(rows, key=lambda r: r["momento"] or "", reverse=True):
        by[r["especie"]][r["encuentro"]].append(r)
    for groups in by.values():
        turns = sorted(((k, i, r) for i, g in enumerate(groups.values()) for k, r in enumerate(g)), key=lambda x: x[:2])
        out += [r for *_, r in turns[:PER_SPECIES]]
    return out


class Book:
    """Las referencias en memoria. `stamp` cambia cuando cambia el archivo de la memoria."""

    def __init__(self, tax, stamp, old: Book | None = None):
        self.stamp, self.version = stamp, tax.version
        with memoria._lock, closing(memoria._open()) as db:
            found = [dict(r) for r in db.execute(
                f"SELECT {FIELDS} FROM recortes WHERE vector IS NOT NULL AND version_speciesnet=? AND estado != 'sin_etiqueta' "
                "AND coalesce(etiqueta, '') != '' AND coalesce(via, '') != 'aceptacion_en_bloque' AND coalesce(revisor, '') NOT LIKE 'IA ·%'",
                (tax.version,))]
            self.rows = _varied([r for r in memoria.classify(found, tax) if r["sirve"]])
            have = {(r["n"], r["huella"]): i for i, r in enumerate(old.rows)} if old and old.version == tax.version else {}
            self.fast = self.compact = np.empty((0, 0), "f4")
            for i, r in enumerate(self.rows):
                at = have.get((r["n"], r["huella"]))
                v = old.vector(at) if at is not None else _unit(db.execute("SELECT vector FROM recortes WHERE rowid=?", (r["n"],)).fetchone()[0])
                if i == 0:
                    n = min(len(self.rows), int(FAST_MB * 2 ** 20 // (len(v) * 4)))
                    self.fast, self.compact = np.empty((n, len(v)), "f4"), np.empty((len(self.rows) - n, len(v)), "f2")
                if i < len(self.fast):
                    self.fast[i] = v
                else:
                    self.compact[i - len(self.fast)] = v
        self.species = np.array([r["especie"] for r in self.rows])
        self.camera = np.array([(r["camara"] or "").lower() for r in self.rows])
        self.video = np.array([_video(r["archivo"]) for r in self.rows])
        self.time = np.array([_time(r["momento"]) for r in self.rows], "f8")
        self.mark = np.array([r["huella"] for r in self.rows])

    def others(self, row: dict) -> np.ndarray:
        """Referencias que no son el mismo animal en el mismo momento."""
        when, cam = _time(row["momento"]), self.camera == (row["camara"] or "").lower()
        apart = np.abs(self.time - when)
        same = (self.mark == row["huella"]) | (self.video == _video(row["archivo"])) & ((apart < 1) | (cam & np.isnan(apart)))
        return ~(same | cam & (apart <= memoria.ENCOUNTER_MIN * 60))

    def vector(self, i: int) -> np.ndarray:
        n = len(self.fast)
        return self.fast[i] if i < n else self.compact[i - n].astype("f4")

    def distance(self, v: np.ndarray) -> np.ndarray:
        n, out = len(self.fast), np.empty(len(self.rows), "f4")
        if n:
            out[:n] = self.fast @ v
        for i in range(0, len(self.compact), CHUNK):
            out[n + i:n + i + CHUNK] = self.compact[i:i + CHUNK].astype("f4") @ v
        return 1 - out

    def nearest(self, row: dict, v: np.ndarray, limit: float = NEAR) -> list[tuple[str, list[tuple[float, dict]]]]:
        """Por especie, de la mas a la menos parecida, con sus recortes en orden."""
        if not self.rows:
            return []
        d = self.distance(v)
        good = np.where(self.others(row) & (d <= limit))[0]
        by: dict[str, list] = {}
        for i in good[np.argsort(d[good])]:
            by.setdefault(self.rows[i]["especie"], []).append((float(d[i]), self.rows[i]))
        return list(by.items())


def _unit(blob: bytes) -> np.ndarray:
    v = np.frombuffer(blob, "<f4")
    return v / (np.linalg.norm(v) or 1)


def book(tax) -> Book:
    global _book
    with memoria._lock:
        s = (memoria.ROOT / "memoria.db").stat()
        stamp = (str(memoria.ROOT), s.st_mtime_ns, s.st_size, tax.version)
        if _book is None or _book.stamp != stamp:
            _book = Book(tax, stamp, _book if _book and _book.stamp[0] == stamp[0] else None)
        return _book


def release() -> None:
    """Al empezar a procesar, esa memoria hace mas falta alla."""
    global _book
    with memoria._lock:
        _book = None


def _row(folder: Path, crop: str, version: str) -> tuple[dict, np.ndarray] | None:
    if not (memoria.ROOT / "memoria.db").exists():
        return None
    with memoria._lock, closing(memoria._open()) as db:
        r = db.execute("SELECT * FROM recortes WHERE campana=? AND recorte=? AND vector IS NOT NULL AND version_speciesnet=?",
                       (memoria._key(folder), crop, version)).fetchone()
    return (dict(r), _unit(r["vector"])) if r else None


def _file(r: dict) -> Path:
    return Path(r["campana"]) / r["recorte"]


def find(tax, folder: Path, crop: str) -> list[dict]:
    """Hasta tres especies a las que se parece, cada una con su recorte mas parecido que todavia exista. El parecido
    que se anuncia es siempre el de la foto que se muestra. Vacio si nada se parece."""
    mine = _row(folder, crop, tax.version)
    if not mine:
        return []
    row, v = mine
    out = []
    for _, hits in book(tax).nearest(row, v):
        t = tax.taxon(hits[0][1]["etiqueta"])
        if t is None or tax.geofenced(t.label, row["pais"]):
            continue
        near, best = next(((d, r) for d, r in hits if _file(r).is_file()), (hits[0][0], None))
        out.append({**t.as_dict(), "en_pais": True, "parecido": "alto" if near <= VERY else "medio", "distancia": round(near, 3), "confirmados": len(hits),
                    "foto": best["n"] if best else None, "camara": (best or hits[0][1])["camara"], "campana": Path((best or hits[0][1])["campana"]).name,
                    "revisor": (best or hits[0][1])["revisor"] or ""})
    return sorted(out, key=lambda x: x["distancia"])[:SHOWN]


def photo(ref: int) -> Path | None:
    """El recorte de una referencia. Solo sirve archivos anotados en la memoria."""
    if not (memoria.ROOT / "memoria.db").exists():
        return None
    with memoria._lock, closing(memoria._open()) as db:
        r = db.execute("SELECT campana, recorte FROM recortes WHERE rowid=? AND estado != 'sin_etiqueta'", (ref,)).fetchone()
    return p if r and (p := _file(r)).is_file() else None


# ------------------------------------------------------------------ ¿acierta?
def _told() -> sqlite3.Connection:
    """Lo que la persona tenia a la vista cuando identifico cada recorte a mano. `puesto`: 1 a 3; 0, no estaba. Va aparte de memoria.db:
    anotar no obliga a cargar otra vez las referencias."""
    db = sqlite3.connect(memoria.ROOT / "sugerencias.db", timeout=20)
    db.execute("CREATE TABLE IF NOT EXISTS vistas (campana TEXT, recorte TEXT, fecha TEXT, sugeridas TEXT, elegida TEXT, puesto INTEGER, "
               "speciesnet INTEGER, PRIMARY KEY (campana, recorte))")
    return db


def decided(tax, folder: Path, crop: str, label: str | None, seen: list[str] | None = None) -> None:
    """Una persona identifico el recorte a mano: se anota si lo que vio sugerido era correcto. `seen`: las etiquetas que tenia en pantalla;
    None, no se sabe o corrige algo ya verificado: vale lo que se anoto la primera vez. Sin `label`, lo reabrio."""
    if not (memoria.ROOT / "memoria.db").exists():
        return
    t = tax.taxon(label) if label else None
    mine = _row(folder, crop, tax.version)
    key = (memoria._key(folder), crop)
    with memoria._lock, closing(_told()) as db, db:
        old = db.execute("SELECT sugeridas FROM vistas WHERE campana=? AND recorte=?", key).fetchone()
        told = [x.nombre_cientifico for x in map(tax.taxon, seen[:SHOWN]) if x] if seen is not None else json.loads(old[0]) if old else None
        db.execute("DELETE FROM vistas WHERE campana=? AND recorte=?", key)
        if told is not None and mine and t and t.nivel == "especie":
            p = tax.taxon(mine[0]["prediccion"]) if mine[0]["prediccion"] else None
            db.execute("INSERT INTO vistas VALUES (?,?,?,?,?,?,?)",
                       (*key, dt.datetime.now().isoformat(timespec="seconds"), json.dumps(told, ensure_ascii=False), t.nombre_cientifico,
                        told.index(t.nombre_cientifico) + 1 if t.nombre_cientifico in told else 0, int(bool(p and p.nombre_cientifico == t.nombre_cientifico))))


def record() -> list[dict]:
    """Por campaña: recortes identificados a mano, en cuantos la persona vio una sugerencia y en cuantos la primera o alguna era la correcta."""
    if not (memoria.ROOT / "sugerencias.db").exists():
        return []
    with memoria._lock, closing(_told()) as db:
        found = db.execute("SELECT campana, count(*), sum(sugeridas != '[]'), sum(puesto = 1), sum(puesto > 0), sum(speciesnet), min(fecha) AS f "
                           "FROM vistas GROUP BY campana ORDER BY f").fetchall()
    return [dict(zip(("campana", "recortes", "con_sugerencia", "primera", "alguna", "speciesnet"), (Path(r[0]).name, *r[1:6]))) for r in found]


def measure(tax, limit: int = 2000) -> dict:
    """Con lo confirmado hoy: si cada recorte llegara nuevo, desde otra camara, ¿lo reconoceria? Por encuentro, para que un grupo grande
    no pese mas. No hace falta volver a procesar nada."""
    b = book(tax)
    pick = np.random.default_rng(0).permutation(len(b.rows))[:limit]
    by = defaultdict(list)
    for i in pick:
        r = b.rows[i]
        told = [s for s, _ in _apart(b, r, i)][:SHOWN]
        by[(r["especie"], r["encuentro"])].append((bool(told), bool(told) and told[0] == r["especie"], r["especie"] in told))
    rate = lambda keys, c: sum(sum(x[c] for x in by[k]) / len(by[k]) for k in keys)          # noqa: E731
    names = {r["especie"]: r["nombre"] for r in b.rows}
    total = {"encuentros": len(by), **{k: round(rate(by, c), 1) for c, k in enumerate(("con_sugerencia", "primera", "alguna"))}}
    rows = []
    for s in names:
        mine = [k for k in by if k[0] == s]
        if mine:
            rows.append({"especie": s, "nombre": names[s], "encuentros": len(mine), **{k: round(rate(mine, c), 1) for c, k in enumerate(("con_sugerencia", "primera", "alguna"))}})
    return {**total, "especies": sorted(rows, key=lambda r: -r["encuentros"])}


def _apart(b: Book, r: dict, i: int):
    """Como `nearest`, pero ademas sin nada de esa misma camara: mide si reconoce al animal, no al fondo."""
    d = b.distance(b.vector(i))
    good = np.where(b.others(r) & (b.camera != (r["camara"] or "").lower()) & (d <= NEAR))[0]
    by: dict[str, list] = {}
    for k in good[np.argsort(d[good])]:
        by.setdefault(b.rows[k]["especie"], []).append(k)
    return list(by.items())

"""
Memoria del lector local: por cada recorte, el embedding de SpeciesNet y la especie que confirmo una persona.

Esta en ~/.craix/lector/memoria.db, fuera de las campañas: reiniciar una campaña borra sus registros, pero no lo que ya se
aprendio de ella. Las etiquetas se copian de video_detections.json cada vez que cambia (aprobar, corregir, deshacer, quitar un
individuo): nunca se escriben a mano ni salen de una prediccion.

Estados de una fila:
  vigente      la persona la tiene confirmada ahora
  archivada    se confirmo, pero la campaña se reinicio o el archivo se aparto; sirve mientras nadie confirme otra cosa
  sin_etiqueta sin confirmar, deshecha o retirada: no se usa
Repetidos, encuentros y etiquetas dudosas se calculan al leer (`resumen`), con los datos completos.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import sqlite3
import threading
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path

import numpy as np

from ..logging_setup import get_logger
from ..review.service import ReviewService

ROOT = Path.home() / ".craix" / "lector"
ENCOUNTER_MIN = 30
SYNC_S = 15
log = get_logger(__name__)
_lock = threading.RLock()
_timers: dict[str, threading.Timer] = {}

_TABLE = """CREATE TABLE IF NOT EXISTS recortes (
    campana TEXT, recorte TEXT, huella TEXT, camara TEXT, archivo TEXT, momento TEXT, pais TEXT,
    vector BLOB, version_speciesnet TEXT, corrida TEXT, prediccion TEXT,
    estado TEXT DEFAULT 'sin_etiqueta', etiqueta TEXT, origen TEXT, via TEXT, revisor TEXT, fecha TEXT,
    PRIMARY KEY (campana, recorte))"""


def _open() -> sqlite3.Connection:
    ROOT.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(ROOT / "memoria.db", timeout=20)
    db.row_factory = sqlite3.Row
    db.execute(_TABLE)
    return db


def _key(folder: Path) -> str:
    return str(Path(folder)).rstrip("\\/")


def _rel(folder: Path, path: str) -> str | None:
    try:
        return Path(path).relative_to(folder).as_posix()
    except ValueError:
        return None


# ------------------------------------------------------------------ guardar
def add_vectors(folder: Path, paths: list[str], vectors: np.ndarray, version: str) -> int:
    """Embeddings recien calculados. La etiqueta llega despues, de video_detections.json."""
    rows = []
    for p, v in zip(paths, vectors):
        rel = _rel(folder, p)
        if rel:
            rows.append((_key(folder), rel, hashlib.md5(Path(p).read_bytes()).hexdigest(), rel.split("/")[0],
                         np.asarray(v, "<f4").tobytes(), version))
    with _lock, closing(_open()) as db, db:
        db.executemany("""INSERT INTO recortes (campana, recorte, huella, camara, vector, version_speciesnet) VALUES (?,?,?,?,?,?)
            ON CONFLICT (campana, recorte) DO UPDATE SET
            estado=CASE WHEN huella=excluded.huella OR huella LIKE 'vector:%' THEN estado ELSE 'sin_etiqueta' END,          -- otro recorte con el mismo nombre
            etiqueta=CASE WHEN huella=excluded.huella OR huella LIKE 'vector:%' THEN etiqueta END, huella=excluded.huella, vector=excluded.vector,
            version_speciesnet=excluded.version_speciesnet""", rows)
    return len(rows)


def missing(folder: Path, records: list[dict]) -> list[str]:
    """Recortes ya clasificados de los que falta el embedding (campañas anteriores al lector)."""
    with _lock, closing(_open()) as db:
        have = {r[0] for r in db.execute("SELECT recorte FROM recortes WHERE campana=? AND vector IS NOT NULL", (_key(folder),))}
    return [a["roi_filepath"] for rec in records for a in ReviewService.animals_of(rec)
            if ((a.get("identificacion") or {}).get("modelo") or {}).get("top5") and a.get("roi_filepath")
            and _rel(folder, a["roi_filepath"]) not in have and Path(a["roi_filepath"]).exists()]


def _origin(review: dict, animal: dict) -> str:
    if animal.get("origen") == "revision_humana":
        return "agregada"
    return "aprobada" if review.get("decision") == "aceptado" else "corregida"


def sync(folder: Path, records: list[dict]) -> dict:
    """Iguala las etiquetas con lo que hay confirmado ahora en la campaña."""
    folder, now, videos = Path(folder), {}, set()
    for rec in records:
        videos.add(_rel(folder, rec.get("video_filepath", "")))
        for a in ReviewService.animals_of(rec):
            rel = _rel(folder, a.get("roi_filepath") or "")
            if rel:
                now[rel] = (rec, a)
    tally: Counter = Counter()
    with _lock, closing(_open()) as db, db:
        old = {r["recorte"]: r for r in db.execute(
            "SELECT recorte, camara, archivo, corrida, estado, etiqueta, origen, via, revisor, fecha FROM recortes WHERE campana=?", (_key(folder),))}
        if not old:
            return {}
        runs = defaultdict(set)                          # corridas de SpeciesNet que siguen a la vista, por archivo
        for rec, a in now.values():
            runs[_rel(folder, rec["video_filepath"])].add((((a.get("identificacion") or {}).get("modelo") or {}).get("top5") or {}).get("fecha"))
        dates = [dt.datetime.fromisoformat(r) for group in runs.values() for r in group if r]
        for rel, row in old.items():
            # Reiniciada: todo lo que hay ahora se clasifico despues que esta fila. Lo que falte no lo quito la persona.
            again = not dates or (bool(row["corrida"]) and min(dates) > dt.datetime.fromisoformat(row["corrida"]) + dt.timedelta(minutes=10))
            rec, a = now.get(rel, (None, None))
            ident = (a or {}).get("identificacion") or {}
            model, review = ident.get("modelo") or {}, ident.get("revision")
            run = (model.get("top5") or {}).get("fecha")
            if review and review.get("etiqueta"):
                state, via = "vigente", review.get("origen") or ""
                values = (state, review["etiqueta"], _origin(review, a), via, review.get("revisor", ""), review.get("fecha", ""))
            elif row["estado"] == "sin_etiqueta":
                values = None
            elif a is not None:                          # sin confirmar: deshecha, salvo que sea otra corrida (campaña reiniciada)
                values = _kept(row) if run != row["corrida"] else _LOST
            else:                                        # ya no esta: retirada por la persona, o campaña reiniciada
                name, camera = Path(row["archivo"] or "").name, folder / row["camara"]
                empty = not again and any((camera / f"no_animals_{k}" / name).exists() for k in ("videos", "images")) if name else False
                values = _LOST if empty or row["corrida"] in runs.get(row["archivo"], ()) else _kept(row)
            if a is not None and (values is None or values[0] != "archivada"):
                db.execute("UPDATE recortes SET archivo=?, momento=?, pais=?, corrida=?, prediccion=? WHERE campana=? AND recorte=?",
                           (_rel(folder, rec["video_filepath"]), a.get("timestamp") or rec.get("timestamp"), model.get("pais"), run,
                            model.get("etiqueta"), _key(folder), rel))
            if values:
                db.execute("UPDATE recortes SET estado=?, etiqueta=?, origen=?, via=?, revisor=?, fecha=? WHERE campana=? AND recorte=?",
                           (*values, _key(folder), rel))
            tally[values[0] if values else "sin_etiqueta"] += 1
    return dict(tally)


_LOST = ("sin_etiqueta", None, None, None, None, None)


def _kept(row) -> tuple:
    return ("archivada", row["etiqueta"], row["origen"], row["via"], row["revisor"], row["fecha"])


# ------------------------------------------------------------------ al cambiar una campaña
def changed(path: Path) -> None:
    """video_detections.json cambio: se iguala un poco despues, una sola vez aunque haya muchas decisiones seguidas."""
    if not (ROOT / "memoria.db").exists():
        return
    key = str(path)
    with _lock:
        if key in _timers:
            return
        t = _timers[key] = threading.Timer(SYNC_S, _later, args=(Path(path),))
        t.daemon = True
        t.start()


def _later(path: Path) -> None:
    from ..storage import detections_json
    with _lock:
        _timers.pop(str(path), None)
    try:
        sync(path.parent, detections_json.load(path))
    except Exception:                                    # noqa: BLE001 - nunca debe estorbar la revision
        log.exception("Lector: no se pudieron copiar las etiquetas")


def sync_known(file_name: str) -> None:
    """Al abrir crAIX: lo que cambio justo antes de cerrarlo."""
    if not (ROOT / "memoria.db").exists():
        return
    with _lock, closing(_open()) as db:
        folders = [r[0] for r in db.execute("SELECT DISTINCT campana FROM recortes")]
    for f in folders:
        p = Path(f) / file_name
        if p.exists():
            _later(p)


# ------------------------------------------------------------------ leer
def rows() -> list[dict]:
    with _lock, closing(_open()) as db:
        return [dict(r) for r in db.execute("SELECT * FROM recortes ORDER BY campana, camara, momento, recorte")]


def known_species(tax, skip=frozenset()) -> list[str]:
    """Especies que una persona confirmo mirandolas, en cualquier campaña de este equipo; las mas vistas primero.
    `skip`: pares (campaña, recorte) que no se tienen en cuenta."""
    if not (ROOT / "memoria.db").exists():
        return []
    with _lock, closing(_open()) as db:
        found = db.execute("SELECT etiqueta, pais, campana, recorte FROM recortes WHERE estado != 'sin_etiqueta' AND etiqueta != '' "
                           "AND coalesce(via, '') != 'aceptacion_en_bloque' AND coalesce(revisor, '') NOT LIKE 'IA ·%'").fetchall()
    out, tally = {}, Counter((label, country) for label, country, folder, crop in found if (folder, crop) not in skip)
    for (label, country), _ in tally.most_common():
        t = tax.taxon(label)
        if t and t.nivel == "especie" and not tax.geofenced(t.label, country):
            out[f"{t.nombre_comun} ({t.nombre_cientifico})"] = 1
    return list(out)


def vector(row: dict) -> np.ndarray:
    return np.frombuffer(row["vector"], "<f4")


def classify(data: list[dict], tax) -> list[dict]:
    """Agrega a cada fila `encuentro`, `repetido_de` y `duda`. Sirve para entrenar solo lo que no tiene ninguna de las dos ultimas."""
    order = {"vigente": 0, "archivada": 1, "sin_etiqueta": 2}
    first: dict[str, dict] = {}
    for r in sorted(data, key=lambda r: r["fecha"] or "", reverse=True):
        k = first.get(r["huella"])
        if k is None or order[r["estado"]] < order[k["estado"]]:
            first[r["huella"]] = r
    last: dict[tuple, tuple] = {}
    n = 0
    for r in sorted(data, key=lambda r: (r["campana"], r["camara"] or "", r["momento"] or "", r["recorte"])):
        rep = first[r["huella"]]
        r["repetido_de"] = "" if rep is r else f"{Path(rep['campana']).name}/{rep['recorte']}"
        when = dt.datetime.fromisoformat(r["momento"]) if r["momento"] else None
        key = (r["campana"], r["camara"])
        prev = last.get(key)
        if prev is None or when is None or prev[1] is None or (when - prev[1]).total_seconds() > ENCOUNTER_MIN * 60:
            n += 1
            last[key] = (n, when)
        else:
            last[key] = (prev[0], when)
        r["encuentro"] = last[key][0]
        taxon = tax.taxon(r["etiqueta"]) if r["etiqueta"] else None
        r["duda"] = ("" if r["estado"] == "sin_etiqueta" else
                     "no_llega_a_especie" if taxon is None or taxon.nivel != "especie" else
                     "no_vive_en_el_pais" if tax.geofenced(taxon.label, r["pais"]) else
                     "aceptada_por_ia" if (r["revisor"] or "").startswith("IA ·") else        # nunca se entrena con ella
                     "aceptada_en_bloque" if r["via"] == "aceptacion_en_bloque" else
                     "por_confirmar" if r["via"] == "recuperada" else "")
        r["especie"] = taxon.nombre_cientifico if taxon else ""
        r["nombre"] = taxon.nombre_comun if taxon else ""
        r["sirve"] = r["estado"] != "sin_etiqueta" and not r["duda"] and not r["repetido_de"] and r["vector"] is not None
    return data


def resumen(tax) -> dict:
    data = classify(rows(), tax)
    known = [r for r in data if r["estado"] != "sin_etiqueta"]
    by = defaultdict(list)
    for r in data:
        if r["sirve"]:
            by[r["especie"]].append(r)
    twins = Counter()
    where = defaultdict(set)
    for r in data:
        where[r["huella"]].add((Path(r["campana"]).name, r["camara"]))
    for places in where.values():
        if len(places) > 1:
            twins[tuple(sorted("/".join(p) for p in places))] += 1
    return {"recortes": len(data), "confirmados": len(known), "sirven": sum(r["sirve"] for r in data),
            "repetidos": sum(bool(r["repetido_de"]) for r in known), "dudas": dict(Counter(r["duda"] for r in known if r["duda"])),
            "camaras_con_lo_mismo": [{"donde": list(k), "recortes": v} for k, v in twins.most_common()],
            "especies": [{"especie": s, "nombre": x[0]["nombre"], "recortes": len(x), "encuentros": len({r["encuentro"] for r in x}),
                          "camaras": len({(r["campana"], r["camara"]) for r in x})} for s, x in sorted(by.items(), key=lambda i: -len(i[1]))]}



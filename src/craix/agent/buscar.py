"""
Buscar una especie en todas las campañas autorizadas, solo con los datos guardados (find_species).

La IA recibe texto: campaña, camara, archivo, fecha y quien lo confirmo. Las fotos van a un mosaico que ve la persona y que
nunca se le envia al modelo. Una campaña sin autorizar no se consulta: solo se dice cuantas quedaron sin revisar.
"""

from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

import cv2
import numpy as np

from ..ecology import registry
from ..review.service import ReviewError
from ..species.taxonomy import _fold
from .evidence import mosaic
from .policy import AI_PREFIX, AgentError, _config_dir, _key, is_authorized
from .store import AgentStore

LINKING = {"de", "del", "la", "el", "los", "las", "y"}
TILES, TILE = 16, 380
BACKED = {"persona": 0, "IA": 1, "modelo": 2}


def _words(text: str) -> list[str]:
    return [w for w in re.findall(r"\w+", _fold(text or "")) if w not in LINKING]


def _forms(word: str) -> set[str]:
    """«paujiles» tambien encuentra «paujil»; «venados», «venado»."""
    return {word} | {word[:-len(end)] for end in ("es", "s") if word.endswith(end) and len(word) - len(end) >= 3}


def matcher(text: str):
    asked = [_forms(w) for w in _words(text)]
    if not asked or max(len(w) for forms in asked for w in forms) < 3:
        raise AgentError("Escriba la especie, el genero o la familia (minimo 3 letras).")

    def fits(taxon: dict) -> bool:
        have = _words(" ".join(str(taxon.get(k) or "") for k in ("nombre_comun", "nombre_cientifico", "clase", "orden", "familia", "genero")))
        return all(any(h.startswith(f) for h in have for f in forms) for forms in asked)
    return fits


def campaigns(folder: Path) -> list[tuple[str, Path]]:
    """La abierta primero y las registradas, cada carpeta una vez."""
    known = [c for c in registry.load(_config_dir())["campanas"] if c.get("carpeta")]
    names = {_key(c["carpeta"]): c.get("nombre") for c in known}
    out = {_key(folder): (names.get(_key(folder)) or folder.name, folder)}
    for c in known:
        out.setdefault(_key(c["carpeta"]), (names[_key(c["carpeta"])] or Path(c["carpeta"]).name, Path(c["carpeta"])))
    return list(out.values())


def _hits(svc, folder: Path, fits, only_people: bool) -> list[dict]:
    """Una fila por archivo y especie, con el recorte mejor respaldado."""
    rows: dict[tuple, dict] = {}
    for i in svc.species.list_items(folder)["items"]:
        taxon = i["final"] or i["prediction"]
        if not taxon or not fits(taxon):
            continue
        by = "modelo" if not i["final"] else "IA" if (i["reviewer"] or "").startswith(AI_PREFIX) else "persona"
        if only_people and by != "persona":
            continue
        name = taxon.get("nombre_comun") or taxon.get("nombre_cientifico") or ""
        rank = (BACKED[by], -(i["score"] or 0))
        r = rows.setdefault((i["video_id"], name), {"camara": i["camera"], "archivo": i["video"], "fecha": str(i["timestamp"] or "")[:16],
                                                    "especie": name, "cientifico": taxon.get("nombre_cientifico") or "", "recortes": 0, "_rank": None, "_archivo": (str(folder), i["video_id"]), "_momento": str(i["timestamp"] or "")})
        r["recortes"] += 1
        if r["_rank"] is None or rank < r["_rank"]:
            r.update(segun=by, _rank=rank, _crop=folder / i["crop"])
    return list(rows.values())


def _sheet(folder: Path, rows: list[dict]) -> tuple[str, int]:
    """Mosaico para la persona. Cada casilla lleva el numero de su fila."""
    tiles = []
    for r in rows:
        if len(tiles) == TILES:
            break
        try:
            img = cv2.imdecode(np.fromfile(str(r["_crop"]), np.uint8), cv2.IMREAD_COLOR)
        except (OSError, cv2.error):
            continue
        if img is not None:
            tiles.append((img, _fold(f"{r['n']}  {r['camara']}  {r['fecha'][:10]}").upper()))
    if not tiles:
        return "", 0
    ok, png = cv2.imencode(".png", mosaic(tiles, min(len(tiles), 2 if len(tiles) <= 4 else 4), TILE, TILE))
    if not ok:
        return "", 0
    path = AgentStore(folder).root / "graficas" / f"especie_{dt.datetime.now():%Y%m%d_%H%M%S_%f}.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png.tobytes())
    return str(path), len(tiles)


def find(svc, folder: Path, text: str, only_people: bool = False, sheet: bool = True, limit: int = 20, start: int = 0) -> dict:
    fits, rows, found, missing, looked, locked = matcher(text), [], [], [], 0, 0
    for name, where in campaigns(folder):
        try:
            if not where.is_dir():
                missing.append(name)
                continue
            if not is_authorized(where):                   # sin mirar que hay: ni siquiera se dice si tiene la especie
                locked += 1
                continue
            mine = _hits(svc, where, fits, only_people)
        except (ReviewError, OSError, ValueError):         # una campaña dañada u ocupada no impide buscar en las demas
            missing.append(name)
            continue
        looked += 1
        if mine:
            found.append({"campana": name, "archivos": len({r["_archivo"] for r in mine}), **{f"segun_{k}": sum(r["segun"] == k for r in mine) for k in BACKED},
                          "camaras": len({r["camara"] for r in mine})})
            rows += [{"campana": name, **r} for r in mine]
    seen: dict[tuple, dict] = {}                           # el mismo video copiado en otra campaña no es otro registro
    for r in rows:
        plain = re.sub(r"_r\d+(?=\.\w+$)", "", r["archivo"]).lower()      # «05160010_r4.MOV» es 05160010.MOV renombrado
        first = seen.setdefault((r["camara"], plain, r["_momento"], r["especie"]), r)
        if first["_archivo"][0] != r["_archivo"][0]:       # la carpeta: dos campañas pueden llamarse igual
            r["copia_de" if r["_momento"] else "posible_copia_de"] = first["campana"]        # sin fecha no hay prueba: se cuenta y se avisa
    rows.sort(key=lambda r: ("copia_de" in r, *r["_rank"]))
    for n, r in enumerate(rows, 1):
        r["n"] = n
    files = {r["_archivo"] for r in rows if "copia_de" not in r}
    copies = {r["_archivo"] for r in rows} - files
    limit, start = min(max(1, int(limit)), 100), max(0, int(start))
    page = rows[start:start + limit]
    out = {"busqueda": text, "campanas_revisadas": looked, "archivos": len(files), "copias": len(copies),
           "por_campana": found, "registros": [{"n": r["n"], **{k: v for k, v in r.items() if k != "n" and not k.startswith("_")}} for r in page]}
    if len(rows) > start + len(page):
        out["siguiente_desde"] = start + len(page)
    if locked:
        out["sin_autorizar"] = {"campanas": locked, "nota": "No se revisaron: no se sabe si tienen registros. Digaselo a la persona: una campaña se autoriza al abrirla en crAIX."}
    if missing:
        out["no_disponibles"] = missing
    if not rows:
        try:
            near = svc.engine.taxonomy().search(text, svc.engine.cfg.get("country", "COL"), limit=5)
        except (OSError, ValueError, RuntimeError):
            near = []
        out["nota"] = "No hay registros guardados con ese nombre. No revise archivos ni imagenes por su cuenta: digalo, o pruebe otro nombre."
        if near:
            out["nombres_parecidos"] = [f"{t.get('nombre_comun')} ({t.get('nombre_cientifico')})" for t in near]
        return out
    out["nota"] = "segun: persona = confirmado; IA o modelo = sugerencia sin confirmar, digalo asi. Al nombrar un archivo escriba campaña y CAMARA/archivo."
    if len(rows) > len(files) + len(copies):
        out["nota"] += " Un archivo con varias especies sale en una fila por especie: para contar archivos use `archivos`, no las filas."
    if any("posible_copia_de" in r for r in rows):
        out["nota"] += " posible_copia_de: igual camara y nombre en otra campaña, pero sin fecha para comprobarlo; se cuentan como archivos distintos, digalo."
    if sheet:
        path, shown = _sheet(folder, [r for r in page if "copia_de" not in r] or page)
        if path:
            out.update(archivo=path, mosaico=f"La persona ya ve {shown} foto(s), con el numero `n` de cada registro. Usted no las recibe ni necesita abrirlas.")
    return out

"""
Que se puede aceptar de un video_detections.json que cambio otro programa.

Regla: puede agregar informacion (especies, campos nuevos, archivos), pero no quitar nada de lo que la campaña ya tiene ni cambiar lo que
hizo una persona. Si lo intenta, no se usa: la campaña sigue igual, su archivo queda aparte y se dice que habria hecho.
"""

from __future__ import annotations

import math
import os
from pathlib import Path

PATHS = ("video_filepath", "roi_filepath", "original_media_path")
BY_HAND = ("seleccion_manual", "cuadro_completo")
OBJECTS, LISTS = ("roi_detection", "conteo", "identificacion", "modelo", "revision", "recorrido", "eliminado"), ("animales", "animales_eliminados")

WHOLE, COUNTS = ("animal_id", "track_id", "frame_number", "frame_max_simultaneo"), ("individuos_modelo", "individuos_revisado")


def _number(v, low: float, high: float = math.inf) -> bool:
    """Un numero de verdad: para Python «true» es igual a 1, y para el conteo no."""
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and low <= v <= high


def _name(folder: Path, path) -> str:
    """La ruta dentro de la campaña, igual aunque cambien las mayusculas o la barra."""
    path = path if isinstance(path, str) else ""
    try:
        path = os.path.relpath(path, folder) if path else ""
    except ValueError:                                   # otro disco
        pass
    return os.path.normcase(os.path.normpath(path)) if path else ""


def valid(r) -> bool:
    """Un registro completo y con cada dato de su tipo: un «animales: false» no es una lista vacia. Solo se exige para reemplazar lo que ya
    hay: una campaña antigua con alguno incompleto se sigue abriendo."""
    return isinstance(r, dict) and isinstance(r.get("video_filepath"), str) and bool(r["video_filepath"].strip()) and _typed(r)


def _typed(d: dict) -> bool:
    for k, v in d.items():
        if v is None:
            continue
        if k in OBJECTS and not (isinstance(v, dict) and _typed(v)):
            return False
        if k in LISTS and not (isinstance(v, list) and all(isinstance(a, dict) and _typed(a) for a in v)):
            return False
        if k in PATHS and not isinstance(v, str):
            return False
        if k in WHOLE and not (_number(v, -1) and v == int(v)) or k in COUNTS and not (_number(v, 0) and v == int(v)):
            return False
        if k == "megadetector_confidence" and not _number(v, 0, 1):
            return False
        if k == "megadetector_bbox" and not (isinstance(v, list) and len(v) == 4 and all(_number(x, -0.01, 1.01) for x in v)):
            return False
    return True


def _dict(v) -> dict:
    return v if isinstance(v, dict) else {}


def _crops(r: dict, key: str, folder: Path) -> dict:
    found = r.get(key) if isinstance(r.get(key), list) else []
    if key == "animales" and not found:                  # campañas de antes del conteo: un solo recorte
        found = [r.get("roi_detection")]
    found = [a for a in found if isinstance(a, dict) and a]
    return {_name(folder, a.get("roi_filepath")) or f"#{a.get('animal_id', i)}": a for i, a in enumerate(found)}


def _repeated(rows: list[dict], folder: Path) -> int:
    """Animales anotados dos veces: el mismo recorte (en un archivo, en dos, o activo y retirado a la vez) o el mismo numero en un archivo."""
    crops, seen, extra = set(), set(), 0
    for i, r in enumerate(rows):
        for a in (a for k in LISTS for a in (r.get(k) if isinstance(r.get(k), list) else []) if isinstance(a, dict)):
            crop, number = _name(folder, a.get("roi_filepath")), (i, str(a.get("animal_id")))
            extra += (bool(crop) and crop in crops) or (a.get("animal_id") is not None and number in seen)
            crops.add(crop)
            seen.add(number)
    return extra


def _empty(v) -> bool:
    return v is None or v == "" or v == [] or v == {}


def _less(mine, theirs) -> bool:
    """¿Falta algo de lo que habia? Un valor distinto no es menos; uno vacio o una lista mas corta, si."""
    if _empty(mine):
        return False
    if _empty(theirs):
        return True
    if isinstance(mine, bool) != isinstance(theirs, bool):
        return True
    if isinstance(mine, dict):
        # «modelo» son las predicciones: otra version puede cambiarlas enteras, pero no dejarlas vacias
        return not isinstance(theirs, dict) or any(_empty(theirs.get(k)) if k == "modelo" and not _empty(v) else _less(v, theirs.get(k)) for k, v in mine.items())
    return isinstance(mine, list) and (not isinstance(theirs, list) or len(theirs) < len(mine))


def _by_person(r: dict, folder: Path) -> dict:
    """Todo lo que hizo una persona en ese registro: especies y conteo revisados, recortes a mano y animales retirados."""
    plain = lambda a: {k: _name(folder, v) if k in PATHS else v for k, v in a.items() if k != "identificacion" and not _empty(v)}    # noqa: E731
    out = {}
    for name, a in _crops(r, "animales", folder).items():
        if review := _dict(a.get("identificacion")).get("revision"):
            out["especie", name] = review
        if a.get("origen") == "revision_humana" or a.get("recorte") in BY_HAND:
            out["recorte", name] = plain(a)
    for name, a in _crops(r, "animales_eliminados", folder).items():
        out["retirado", name] = plain(a)
        if review := _dict(a.get("identificacion")).get("revision"):      # vuelve con el si alguien lo restaura
            out["especie retirada", name] = review
    count = _dict(r.get("conteo"))
    if count.get("individuos_revisado") is not None:
        out["conteo", ""] = (count["individuos_revisado"], count.get("revisor"))
    return out


def _kept(mine, theirs) -> bool:
    """Lo de una persona sigue igual; el otro programa pudo agregarle campos."""
    if isinstance(mine, dict) and isinstance(theirs, dict):
        return all(_kept(v, theirs.get(k)) for k, v in mine.items())
    if isinstance(mine, list) and isinstance(theirs, list):
        return len(mine) == len(theirs) and all(map(_kept, mine, theirs))
    return mine == theirs and isinstance(mine, bool) == isinstance(theirs, bool)


def lost(mine: list[dict], other: list[dict], folder: Path) -> str:
    """Que se perderia al cambiar los registros de la campaña por los de otro archivo. Vacio: nada."""
    if sum(not valid(r) for r in other) > sum(not valid(r) for r in mine):
        return "tiene registros incompletos o con datos de otro tipo"
    have, new = ({_name(folder, r.get("video_filepath")): r for r in rows} for rows in (mine, other))
    gone = sum(k not in new for k in have)
    if gone:
        return f"le faltan {gone} de los {len(have)} archivos de la campaña"
    if len(other) - len(new) > len(mine) - len(have):
        return "tiene archivos repetidos"
    if (extra := _repeated(other, folder) - _repeated(mine, folder)) > 0:
        return f"repite {extra} {'animal' if extra == 1 else 'animales'}"
    people = crops = data = 0
    for k, r in have.items():
        if r == new[k]:
            continue
        was, now = _by_person(r, folder), _by_person(new[k], folder)
        people += any(not _kept(v, now.get(c)) for c, v in was.items())
        a, b = _crops(r, "animales", folder), _crops(new[k], "animales", folder)
        missing = sum(c not in b for c in a)
        crops += missing
        gone_a, gone_b = _crops(r, "animales_eliminados", folder), _crops(new[k], "animales_eliminados", folder)
        data += not missing and (any(_less(v, gone_b.get(c)) for c, v in gone_a.items()) or any(_less(v, b[c]) for c, v in a.items())
                                 or (_empty(new[k].get("animales")) and not _empty(r.get("animales")))
                                 or _less({c: v for c, v in r.items() if c not in LISTS}, new[k]))
    s = lambda n, one, many: f"{n} {one if n == 1 else many}"                                                          # noqa: E731
    out = [f"borra o cambia lo que una persona revisó en {s(people, 'archivo', 'archivos')}"] if people else []
    out += [f"quita {s(crops, 'animal detectado', 'animales detectados')}"] if crops else []
    out += [f"borra datos de {s(data, 'archivo', 'archivos')}"] if data else []
    return " y ".join([", ".join(out[:-1]), out[-1]] if len(out) > 1 else out)

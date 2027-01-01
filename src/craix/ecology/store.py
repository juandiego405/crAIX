"""
Ficha del proyecto de muestreo: proyecto, campañas, estaciones, equipos, despliegues, fallas, georreferencias y
politicas de analisis. Vive en <carpeta madre>/_craix_analitica/proyecto.json.

Reglas:
  * Identificadores estables (EST-..., EQ-..., DSP-...) generados una vez; no se derivan del nombre de la carpeta
    (la carpeta de cada camara queda como un atributo del equipo).
  * Cada guardado deja una copia de seguridad del archivo anterior en _craix_analitica/respaldos/ y una entrada en
    el historial. Restaurar un respaldo es copiarlo de vuelta (operacion reversible).
  * Un despliegue es equipo + estacion + intervalo. Mover una camara crea OTRO despliegue; nunca se reescribe la
    ubicacion ni las fechas de uno anterior.
  * Las fechas de instalacion y retiro solo las escribe una persona. crAIX no las infiere de la primera y la
    ultima foto: sin ellas el esfuerzo queda «No calculable».
  * La zona horaria es la del proyecto/despliegue (IANA, p. ej. America/Bogota) y debe configurarse; no se toma la
    del computador.
"""

from __future__ import annotations

import copy
import datetime as dt
import json
import shutil
import threading
import uuid
from contextlib import contextmanager
from pathlib import Path

from ..storage.detections_json import read_steady, swap
from ..storage.escritor import CannotEdit, Conflict, claim
from . import SCHEMA_VERSION

FOLDER = "_craix_analitica"
FILE = "proyecto.json"
BACKUPS = "respaldos"
KEEP_BACKUPS = 40
_lock = threading.RLock()

EPISODE_DEFAULT = {"version": 1, "umbral_min": 30, "modo": "encadenado", "sensibilidad": [15, 30, 60],
                   "integrar_pareadas": False}
POLICY_DEFAULT = {
    "episodio": EPISODE_DEFAULT,
    "ocasion": {"version": 1, "dias": 1, "inicio": None, "horas_minimas": 12},
    "actividad": {"version": 1, "seleccion": "episodios", "crepusculo_grados": -6.0, "usar_franjas": False,
                  "franjas_declaradas": {"diurno": [6, 18], "crepuscular": [[5, 6], [18, 19]]}},
    "revision": {"version": 1, "exigir_especies_verificadas": True},
    "conteo": {"version": 1, "grupo": "maximo_simultaneo_revisado"},
}


def _now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10].upper()}"


def empty() -> dict:
    return {
        "revision": 0,                       # sube en cada guardado: lo leido antes de otro cambio no lo pisa
        "version_esquema": SCHEMA_VERSION,
        "creado": _now(),
        # «proyecto» es la ficha de la CAMPAÑA de esta carpeta madre (su id es el identificador permanente de la
        # campaña). «proyecto_red» agrupa campañas de distintos periodos sin mezclar sus registros.
        "proyecto": {"id": new_id("PRY"), "nombre": "", "nombre_carpeta": "", "proyecto_red": "", "institucion": "",
                     "sigla_institucion": "", "nit_institucion": "",
                     "zona_horaria": None, "zona_horaria_predeterminada": False, "pais": "CO",
                     "responsables_campo": [], "licencia": "", "metodologia": "", "descripcion": "",
                     "periodo_inicio": None, "periodo_fin": None},
        "campanas": [],
        "estaciones": [],
        "equipos": [],
        "despliegues": [],
        "fallas": [],
        "georreferencias": [],
        "politicas": copy.deepcopy(POLICY_DEFAULT),
        "historial": [],
    }


def folder(data_folder: Path) -> Path:
    return Path(data_folder) / FOLDER


def path_of(data_folder: Path) -> Path:
    return folder(data_folder) / FILE


def _migrate(data: dict) -> dict:
    """Lleva un proyecto guardado con un esquema anterior al actual sin perder campos desconocidos."""
    base = empty()
    for key, value in base.items():
        data.setdefault(key, value)
    for key, value in base["proyecto"].items():
        if key != "id":
            data["proyecto"].setdefault(key, copy.deepcopy(value))
    pol = data.setdefault("politicas", {})
    for key, value in POLICY_DEFAULT.items():
        cur = pol.setdefault(key, copy.deepcopy(value))
        for k, v in value.items():
            cur.setdefault(k, copy.deepcopy(v))
    data["version_esquema"] = SCHEMA_VERSION
    return data


def load(data_folder: Path) -> dict:
    p = path_of(data_folder)
    if not p.exists():
        return empty()
    try:
        return _migrate(json.loads(read_steady(p)))
    except (OSError, ValueError) as exc:
        raise ValueError(f"No se pudo leer {p.name}: {exc}. Restaure un respaldo de {FOLDER}/{BACKUPS}.")


@contextmanager
def editing():
    """Leer, cambiar y guardar sin que otra peticion se meta en medio. Solo para cambios breves."""
    with _lock:
        yield


def _revision(p: Path) -> int:
    try:
        return int(json.loads(read_steady(p)).get("revision") or 0) if p.exists() else 0
    except (ValueError, AttributeError):
        return 0                             # dañado: load ya lo dice, y restaurar un respaldo debe poder


def save(data_folder: Path, data: dict, change: str, author: str = "") -> dict:
    """Guarda de forma atomica, con respaldo del archivo anterior y entrada en el historial. Si `data` se leyo antes de otro cambio no guarda
    nada: Conflict."""
    claim(data_folder)
    with _lock:
        now = _revision(path_of(data_folder))
        if int(data.get("revision") or 0) != now:
            raise Conflict("La ficha de la campaña cambió mientras tanto. No se guardó nada: vuelva a abrirla y repita el cambio.")
        d = folder(data_folder)
        d.mkdir(parents=True, exist_ok=True)
        p = path_of(data_folder)
        if p.exists():
            b = d / BACKUPS
            b.mkdir(exist_ok=True)
            stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            shutil.copy2(p, b / f"proyecto_{stamp}.json")
            old = sorted(b.glob("proyecto_*.json"))
            for f in old[:-KEEP_BACKUPS]:
                try:
                    f.unlink()
                except OSError:
                    pass
        data = _migrate(data)
        data["revision"] = now + 1
        data["historial"] = (data.get("historial") or [])[-500:] + [{"fecha": _now(), "cambio": change, "autor": author}]
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        swap(tmp, p)
        return data


def save_found(data_folder: Path, data: dict, change: str) -> dict:
    """Lo que crAIX completa solo al abrir (camaras nuevas, GPS). Si otra ventana edita la campaña se muestra sin guardarlo: mirar siempre se puede."""
    try:
        return save(data_folder, data, change, "crAIX")
    except CannotEdit:
        return data


def backups(data_folder: Path) -> list[str]:
    b = folder(data_folder) / BACKUPS
    return sorted((f.name for f in b.glob("proyecto_*.json")), reverse=True) if b.exists() else []


def restore(data_folder: Path, name: str, author: str = "") -> dict:
    src = folder(data_folder) / BACKUPS / Path(name).name
    if not src.exists():
        raise ValueError("Ese respaldo no existe.")
    data = json.loads(src.read_text(encoding="utf-8"))
    with editing():
        data["revision"] = _revision(path_of(data_folder))       # se reemplaza a proposito
        return save(data_folder, data, f"Restaurado el respaldo {src.name}", author)


# Carpetas que genera crAIX: nunca son camaras (aunque queden en la carpeta madre).
RESULT_DIRS = {"detected_videos", "no_animals_videos", "detected_images", "no_animals_images", "people_videos",
               "people_images", "ROI_animal_images",
               "ROI_descartados", "exportaciones", "reportes"}
DEFAULT_TZ = "America/Bogota"


def camera_folders(data_folder: Path, skip: set | None = None) -> list[str]:
    """Carpetas de camara (mismo criterio que Procesar y Revisar): se excluyen las ocultas, las que empiezan por
    «_» (_craix_logs, _craix_analitica) y las carpetas de resultados de crAIX."""
    data_folder = Path(data_folder)
    if not data_folder.is_dir():
        return []
    skip = RESULT_DIRS | set(skip or ())
    return sorted(p.name for p in data_folder.iterdir()
                  if p.is_dir() and not p.name.startswith((".", "_")) and p.name not in skip)


def ensure_campaign(data_folder: Path, data: dict) -> bool:
    """La campaña nace con la carpeta madre: su nombre predeterminado es el de la carpeta (se puede editar sin
    renombrar la carpeta en disco) y la zona horaria predeterminada es America/Bogota (editable). El
    identificador permanente queda guardado en <carpeta madre>/_craix_analitica/proyecto.json."""
    p, changed = data["proyecto"], False
    name = Path(data_folder).name
    if not p.get("nombre_carpeta"):
        p["nombre_carpeta"], changed = name, True
    current = (p.get("nombre") or "").strip()
    stations = {(s.get("nombre") or "").strip().lower() for s in data.get("estaciones", [])}
    if not current or (not p.get("nombre_confirmado") and current.lower() in stations):
        # sin nombre, o con el nombre de una estacion escrito por error en la ficha anterior del proyecto:
        # la campaña toma el nombre de la carpeta madre
        p["nombre"], changed = name, True
    if not p.get("nombre_confirmado"):
        p["nombre_confirmado"], changed = True, True
    if p.get("zona_horaria") is None and not p.get("zona_horaria_inicializada"):
        p["zona_horaria"], p["zona_horaria_predeterminada"], changed = DEFAULT_TZ, True, True
    if not p.get("zona_horaria_inicializada"):
        p["zona_horaria_inicializada"], changed = True, True
    return changed


def ensure_equipment(data_folder: Path, data: dict) -> bool:
    """Crea un equipo (sin estacion ni fechas) por cada carpeta de camara nueva. No crea despliegues con fechas
    inventadas: el despliegue provisional queda con instalacion y retiro vacios hasta que alguien los escriba."""
    known = {e.get("carpeta") for e in data["equipos"]}
    changed = False
    for name in camera_folders(data_folder):
        if name in known:
            continue
        eq = {"id": new_id("EQ"), "nombre": name, "carpeta": name, "marca": "", "modelo": "", "serie": "", "notas": ""}
        data["equipos"].append(eq)
        data["despliegues"].append(new_deployment(eq["id"], provisional=True))
        changed = True
    return changed


def new_deployment(equipment_id: str, provisional: bool = False, **kw) -> dict:
    dep = {"id": new_id("DSP"), "equipo_id": equipment_id, "estacion_id": None, "campana_id": None,
           "instalacion": None, "retiro": None, "zona_horaria": None, "offset_reloj_s": 0,
           "altura_m": None, "orientacion_grados": None, "cebo": None, "habitat": "", "configuracion": "",
           "horario_activo": "", "observaciones": "", "provisional": provisional}
    dep.update({k: v for k, v in kw.items() if k in dep})
    return dep


ENTITY_KEYS = {"campanas": "CMP", "estaciones": "EST", "equipos": "EQ", "despliegues": "DSP", "fallas": "FLL",
               "georreferencias": "GEO"}

# Campos que se pueden editar desde la interfaz, por entidad
EDITABLE = {
    "proyecto": ["nombre", "proyecto_red", "institucion", "sigla_institucion", "nit_institucion", "zona_horaria", "pais", "responsables_campo", "licencia",
                 "metodologia", "descripcion", "periodo_inicio", "periodo_fin", "capa_propia"],
    "campanas": ["nombre", "inicio", "fin", "protocolo", "notas"],
    "estaciones": ["nombre", "localidad", "municipio", "departamento", "divipola", "notas", "pareada_con", "integrar_pareadas"],
    "equipos": ["nombre", "marca", "modelo", "serie", "notas"],
    "despliegues": ["equipo_id", "estacion_id", "campana_id", "instalacion", "retiro", "zona_horaria",
                    "offset_reloj_s", "altura_m", "orientacion_grados", "cebo", "habitat", "configuracion",
                    "horario_activo", "observaciones"],
    "fallas": ["despliegue_id", "inicio", "fin", "tipo", "nota"],
}


def _choice(values: dict, current: dict, key: str, allowed: list, label: str) -> None:
    """Un campo de lista: solo valores del catalogo (o el que ya tenia, para no romper datos anteriores)."""
    if key not in values or values[key] in (None, "") or values[key] == current.get(key):
        return
    if values[key] not in allowed:
        raise ValueError(f"{label}: elija una opción de la lista.")


def _standard_project(values: dict, current: dict) -> dict:
    from . import catalogs as C
    v = dict(values)
    for k in ("nombre", "institucion", "proyecto_red", "licencia", "metodologia", "descripcion"):
        if isinstance(v.get(k), str):
            v[k] = C.clean(v[k]) if k != "descripcion" else v[k].strip()
    if "responsables_campo" in v:
        seen, out = set(), []
        for x in v["responsables_campo"] or []:
            x = C.clean(x)
            if x and x.lower() not in seen:
                seen.add(x.lower())
                out.append(x)
        v["responsables_campo"] = out
    if v.get("pais"):
        v["pais"] = str(v["pais"]).strip().upper()
        if not C.valid_country(v["pais"]):
            raise ValueError("País: elija uno de la lista (código ISO de 2 letras).")
    if v.get("licencia") and not C.valid_license(v["licencia"]) and v["licencia"] != current.get("licencia"):
        raise ValueError("Licencia: elija CC0 1.0, CC BY 4.0 o CC BY-NC 4.0 (las que aceptan GBIF y el SiB).")
    _choice(v, current, "metodologia", C.PROTOCOLS, "Protocolo de muestreo")
    if isinstance(v.get("sigla_institucion"), str):
        v["sigla_institucion"] = C.clean(v["sigla_institucion"]).strip("() ")
        if len(v["sigla_institucion"]) > 20:
            raise ValueError("Sigla de la institución: escriba solo el acrónimo (por ejemplo, MINEROS).")
    if isinstance(v.get("nit_institucion"), str) and v["nit_institucion"].strip():
        v["nit_institucion"] = normalize_nit(v["nit_institucion"])
    return v


def normalize_nit(value: str) -> str:
    """NIT colombiano con el formato que pide el SiB: 890.105.528-3 (nueve dígitos y dígito de verificación)."""
    import re
    digits = re.sub(r"\D", "", value or "")
    if len(digits) != 10:
        raise ValueError("NIT de la institución: escriba los 9 dígitos y el dígito de verificación (p. ej. 890.105.528-3).")
    body, dv = digits[:9], digits[9]
    weights = [41, 37, 29, 23, 19, 17, 13, 7, 3]
    r = sum(int(d) * w for d, w in zip(body, weights)) % 11
    expected = r if r in (0, 1) else 11 - r
    if int(dv) != expected:
        raise ValueError(f"NIT de la institución: el dígito de verificación no coincide (para {body} debería ser {expected}).")
    return f"{body[:3]}.{body[3:6]}.{body[6:]}-{dv}"


def _standard_entity(kind: str, values: dict, current: dict) -> dict:
    from . import catalogs as C
    v = dict(values)
    for k, val in list(v.items()):
        if isinstance(val, str) and k not in ("notas", "observaciones", "configuracion", "nota"):
            v[k] = C.clean(val)
    if kind == "despliegues":
        _choice(v, current, "habitat", C.HABITATS, "Hábitat")
        if "cebo" in v and v["cebo"] not in (None, "", True, False) and v["cebo"] != current.get("cebo"):
            if v["cebo"] not in [b["valor"] for b in C.BAIT]:
                raise ValueError("Cebo: elija una opción de la lista.")
    elif kind == "fallas":
        _choice(v, current, "tipo", C.FAILURES, "Causa de la falla")
    elif kind == "equipos":
        if v.get("marca"):
            v["marca"] = next((b for b in C.BRANDS if b.lower() == str(v["marca"]).lower()), v["marca"])
        _choice(v, current, "marca", C.BRANDS, "Marca")
    elif kind == "estaciones":
        dv = C.divipola()
        if v.get("departamento") and v["departamento"] != current.get("departamento") and \
                v["departamento"] not in [d["nombre"] for d in dv["departamentos"]]:
            raise ValueError("Departamento: elija uno de la lista (DIVIPOLA).")
        if v.get("municipio") and v["municipio"] != current.get("municipio"):
            m = next((m for m in dv["municipios"] if m["nombre"] == v["municipio"]
                      and (not v.get("departamento") or m["departamento"] == v["departamento"])), None)
            if m is None:
                raise ValueError("Municipio: elija uno de la lista del departamento (DIVIPOLA).")
            v["divipola"], v["departamento"] = m["codigo"], m["departamento"]
    return v


def validate_deployment(data: dict, dep: dict) -> list[str]:
    """Errores que impiden guardar un despliegue (no corrige nada por su cuenta)."""
    errs = []
    from .timeutil import parse_local, valid_tz
    ins, ret = parse_local(dep.get("instalacion")), parse_local(dep.get("retiro"))
    if dep.get("instalacion") and ins is None:
        errs.append("Fecha de instalación no válida (use AAAA-MM-DD HH:MM).")
    if dep.get("retiro") and ret is None:
        errs.append("Fecha de retiro no válida (use AAAA-MM-DD HH:MM).")
    if ins and ret and ret <= ins:
        errs.append("El retiro debe ser posterior a la instalación.")
    if dep.get("zona_horaria") and not valid_tz(dep["zona_horaria"]):
        errs.append(f"Zona horaria desconocida: {dep['zona_horaria']} (use un nombre IANA, p. ej. America/Bogota).")
    # el mismo equipo no puede estar en dos despliegues a la vez
    if ins:
        for other in data["despliegues"]:
            if other["id"] == dep["id"] or other.get("equipo_id") != dep.get("equipo_id"):
                continue
            oi, orr = parse_local(other.get("instalacion")), parse_local(other.get("retiro"))
            if oi and (ret is None or oi < ret) and (orr is None or ins < orr):
                errs.append(f"Se cruza con el despliegue {other['id']} del mismo equipo.")
    return errs


def upsert(data: dict, kind: str, values: dict) -> dict:
    """Crea o actualiza una entidad. Los campos no editables se ignoran."""
    if kind == "proyecto":
        if "capa_propia" in values:
            values = {**values, "capa_propia": clean_layer(values["capa_propia"])}
        from .timeutil import parse_local, valid_tz
        if values.get("zona_horaria") and not valid_tz(values["zona_horaria"]):
            raise ValueError(f"Zona horaria desconocida: {values['zona_horaria']} (use un nombre IANA, p. ej. America/Bogota).")
        for k in ("periodo_inicio", "periodo_fin"):
            if values.get(k) and parse_local(values[k]) is None:
                raise ValueError("Fecha del periodo declarado no válida (use AAAA-MM-DD).")
        if values.get("periodo_inicio") and values.get("periodo_fin") and values["periodo_fin"] < values["periodo_inicio"]:
            raise ValueError("El fin del periodo declarado debe ser posterior al inicio.")
        if "nombre" in values and not str(values["nombre"] or "").strip():
            raise ValueError("La campaña necesita un nombre.")
        values = _standard_project(values, data["proyecto"])
        if "nombre" in values and values["nombre"] != data["proyecto"].get("nombre"):
            data["proyecto"]["nombre_confirmado"] = True     # lo cambió una persona: no se vuelve a cambiar
        if "zona_horaria" in values and values["zona_horaria"] != data["proyecto"].get("zona_horaria"):
            data["proyecto"]["zona_horaria_predeterminada"] = False
        for k in EDITABLE["proyecto"]:
            if k in values:
                data["proyecto"][k] = values[k]
        return data["proyecto"]
    if kind not in EDITABLE:
        raise ValueError(f"Entidad desconocida: {kind}")
    items = data[kind]
    current = next((x for x in items if x["id"] == values.get("id")), None) if values.get("id") else None
    if current is None:
        current = new_deployment(values.get("equipo_id")) if kind == "despliegues" else {"id": new_id(ENTITY_KEYS[kind])}
        current["provisional"] = False if kind == "despliegues" else current.get("provisional")
        if kind != "despliegues":
            current.pop("provisional", None)
        items.append(current)
    values = _standard_entity(kind, values, current)
    for k in EDITABLE[kind]:
        if k in values:
            current[k] = values[k]
    if kind == "despliegues":
        current["provisional"] = not (current.get("instalacion") and current.get("estacion_id"))
        errs = validate_deployment(data, current)
        if errs:
            raise ValueError(" ".join(errs))
    return current


def delete(data: dict, kind: str, item_id: str) -> None:
    if kind not in ENTITY_KEYS:
        raise ValueError(f"Entidad desconocida: {kind}")
    if kind == "estaciones" and any(d.get("estacion_id") == item_id for d in data["despliegues"]):
        raise ValueError("La estación tiene despliegues: quítelos o muévalos primero.")
    if kind == "equipos" and any(d.get("equipo_id") == item_id and not d.get("provisional")
                                 for d in data["despliegues"]):
        raise ValueError("El equipo tiene despliegues con fechas: no se puede borrar.")
    data[kind] = [x for x in data[kind] if x["id"] != item_id]
    if kind == "despliegues":
        data["fallas"] = [f for f in data["fallas"] if f.get("despliegue_id") != item_id]


def clean_layer(v: dict | None) -> dict | None:
    """Capa base propia (ortofoto de dron, IGAC u otro servicio que la persona tenga derecho a usar).
    XYZ: https://.../{z}/{x}/{y}.png · WMS: URL del servicio + nombre de las capas."""
    if not v or not str((v or {}).get("url") or "").strip():
        return None
    url = str(v["url"]).strip()
    if not url.lower().startswith(("https://", "http://")):
        raise ValueError("La dirección de la capa debe empezar por https:// o http://.")
    tipo = (v.get("tipo") or "xyz").lower()
    if tipo not in ("xyz", "wms"):
        raise ValueError("Tipo de capa: XYZ (teselas) o WMS.")
    if tipo == "xyz" and not all(t in url for t in ("{z}", "{x}", "{y}")):
        raise ValueError("Una capa XYZ debe tener {z}, {x} y {y} en la dirección.")
    if tipo == "wms" and not str(v.get("capas") or "").strip():
        raise ValueError("Indique el nombre de la capa WMS (parámetro «layers»).")
    try:
        mz = int(v.get("max_zoom") or 20)
    except (TypeError, ValueError):
        mz = 20
    return {"nombre": str(v.get("nombre") or "Capa propia").strip()[:60], "tipo": tipo, "url": url,
            "capas": str(v.get("capas") or "").strip(), "atribucion": str(v.get("atribucion") or "").strip()[:300],
            "licencia": str(v.get("licencia") or "").strip()[:80], "fecha_imagen": str(v.get("fecha_imagen") or "").strip()[:40],
            "max_zoom": max(10, min(mz, 22))}

"""
Catalogos para que los datos de la campaña sean estandar (se eligen de una lista, no se escriben a mano):

  paises        ISO 3166-1 alfa-2 (tabla iso3166.tab de tzdata). El nombre en español lo pone el navegador.
  zonas         zonas horarias IANA de tzdata, con los paises a los que pertenecen y su desfase actual.
  licencias     las tres que aceptan GBIF y el SiB Colombia para publicar datos (CC0, CC BY, CC BY-NC).
  protocolos    diseños de fototrampeo habituales (samplingProtocol).
  habitats      Clasificación de Hábitats de la UICN v3.1, nivel 1.
  cebos         vocabulario baitUse de Camtrap DP 1.0.
  fallas        causas habituales de una interrupción.
  marcas        fabricantes de cámaras trampa (la marca y el modelo también se leen de los metadatos).
  divipola      departamentos y municipios de Colombia (DIVIPOLA, DANE; CC BY-SA 4.0).

Instituciones, proyectos o redes y responsables de campo son listas propias del equipo: se guardan en
config/catalogos.json (fuera de la carpeta de datos) para reutilizarlas en todas las campañas sin variantes de
escritura («Mineros aluvial SAS » y «Mineros Aluvial SAS» son el mismo valor).
"""

from __future__ import annotations

import datetime as dt
import json
import threading
import unicodedata
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).with_name("data")
_lock = threading.Lock()

LICENSES = [
    {"valor": "CC0 1.0", "nombre": "CC0 1.0 · dominio público", "url": "https://creativecommons.org/publicdomain/zero/1.0/",
     "nota": "Sin restricciones: cualquiera puede usar los datos."},
    {"valor": "CC BY 4.0", "nombre": "CC BY 4.0 · atribución", "url": "https://creativecommons.org/licenses/by/4.0/",
     "nota": "Se pueden usar citando a la institución."},
    {"valor": "CC BY-NC 4.0", "nombre": "CC BY-NC 4.0 · atribución, sin uso comercial",
     "url": "https://creativecommons.org/licenses/by-nc/4.0/", "nota": "Citando a la institución y sin fines comerciales."},
]

PROTOCOLS = [
    "Fototrampeo sin cebo · cámaras individuales",
    "Fototrampeo sin cebo · estaciones con cámaras pareadas",
    "Fototrampeo con cebo o atrayente",
    "Fototrampeo en senderos o caminos de fauna",
    "Fototrampeo en fuentes de agua o salados",
    "Fototrampeo arbóreo (dosel)",
    "Fototrampeo en madrigueras o refugios",
    "Fototrampeo en pasos de fauna (alcantarillas, puentes)",
]

HABITATS = [  # UICN, Habitats Classification Scheme v3.1, nivel 1 (terrestres y de agua dulce)
    "Bosque", "Sabana", "Matorral", "Pastizal", "Humedal (aguas continentales)", "Área rocosa",
    "Cueva o hábitat subterráneo", "Desierto", "Área artificial terrestre (plantación, pastos, zona minera o rehabilitada)",
    "Área artificial acuática (embalse, estanque, canal)", "Vegetación introducida",
]

BAIT = [  # Camtrap DP 1.0 · baitUse
    {"valor": "none", "nombre": "Sin cebo"}, {"valor": "scent", "nombre": "Olor (atrayente)"},
    {"valor": "food", "nombre": "Alimento"}, {"valor": "visual", "nombre": "Visual"},
    {"valor": "acoustic", "nombre": "Acústico"}, {"valor": "other", "nombre": "Otro"},
]

FAILURES = ["Batería agotada", "Tarjeta de memoria llena", "Cámara dañada o mojada", "Lente obstruido o empañado",
            "Cámara movida o caída", "Robo o vandalismo", "Inundación", "Error de configuración", "Otra causa"]

BRANDS = ["Browning", "Bushnell", "Campark", "Cuddeback", "GardePro", "Moultrie", "Reconyx", "Spypoint",
          "Stealth Cam", "Wildgame Innovations", "Wosports", "Otra"]

USER_LISTS = ("instituciones", "redes", "responsables")


def _tz_file(name: str) -> Path | None:
    try:
        from importlib.resources import files
        p = Path(str(files("tzdata").joinpath("zoneinfo", name)))
        return p if p.exists() else None
    except Exception:
        return None


@lru_cache(maxsize=1)
def countries() -> list[dict]:
    """Codigos ISO 3166-1 alfa-2 con su nombre en ingles (el nombre en español lo pone el navegador)."""
    p = _tz_file("iso3166.tab")
    out = []
    if p:
        for line in p.read_text(encoding="utf-8").splitlines():
            if line and not line.startswith("#"):
                code, name = line.split("\t")[:2]
                out.append({"codigo": code.strip().upper(), "nombre_en": name.strip()})
    if not any(c["codigo"] == "CO" for c in out):
        out.append({"codigo": "CO", "nombre_en": "Colombia"})
    return sorted(out, key=lambda c: c["codigo"])


@lru_cache(maxsize=1)
def zones() -> list[dict]:
    """Zonas horarias IANA disponibles, con los paises que las usan y su desfase actual respecto a UTC."""
    from zoneinfo import ZoneInfo, available_timezones
    by_zone: dict[str, set] = {}
    for name in ("zone1970.tab", "zone.tab"):
        p = _tz_file(name)
        if not p:
            continue
        for line in p.read_text(encoding="utf-8").splitlines():
            if line and not line.startswith("#"):
                parts = line.split("\t")
                if len(parts) >= 3:
                    by_zone.setdefault(parts[2], set()).update(c.strip().upper() for c in parts[0].split(","))
    names = set(by_zone) | {"UTC"}
    if not by_zone:                              # sin las tablas: todas las zonas conocidas por el sistema
        names |= {z for z in available_timezones() if "/" in z and not z.startswith(("Etc/", "posix", "right", "SystemV"))}
    now = dt.datetime.now(dt.timezone.utc)
    out = []
    for z in sorted(names):
        try:
            off = now.astimezone(ZoneInfo(z)).utcoffset()
        except Exception:
            continue
        mins = int(off.total_seconds() // 60)
        sign = "+" if mins >= 0 else "−"
        out.append({"zona": z, "paises": sorted(by_zone.get(z, [])), "utc": f"UTC{sign}{abs(mins) // 60:02d}:{abs(mins) % 60:02d}",
                    "minutos": mins})
    return out


@lru_cache(maxsize=1)
def divipola() -> dict:
    p = DATA / "divipola.json"
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"fuente": "", "departamentos": [], "municipios": []}


def nearest_municipality(lat: float, lon: float) -> dict | None:
    """Municipio cuya cabecera esta mas cerca (solo una sugerencia: los limites municipales no son circulos)."""
    from .geo import distance_m
    best = None
    for m in divipola()["municipios"]:
        if m.get("lat") is None:
            continue
        d = distance_m((lat, lon), (m["lat"], m["lon"]))
        if best is None or d < best[0]:
            best = (d, m)
    return {**best[1], "distancia_km": round(best[0] / 1000, 1)} if best else None


# --------------------------------------------------------------------------------------- listas del equipo
def _norm(text: str) -> str:
    t = " ".join(str(text or "").split())
    return "".join(c for c in unicodedata.normalize("NFD", t.lower()) if unicodedata.category(c) != "Mn")


def clean(text) -> str:
    """Un valor de catalogo: sin espacios de mas."""
    return " ".join(str(text or "").split())


def _user_path(config_dir: Path) -> Path:
    return Path(config_dir) / "catalogos.json"


def user_lists(config_dir: Path) -> dict:
    try:
        d = json.loads(_user_path(config_dir).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    return {k: list(d.get(k) or []) for k in USER_LISTS}


def canonical(config_dir: Path, kind: str, value: str) -> str:
    """Si ya existe un valor igual (sin importar mayusculas, tildes ni espacios) se usa el existente."""
    v = clean(value)
    for x in user_lists(config_dir).get(kind, []):
        if _norm(x) == _norm(v):
            return x
    return v


def add(config_dir: Path, kind: str, value: str) -> str:
    if kind not in USER_LISTS:
        raise ValueError("Lista desconocida.")
    v = clean(value)
    if not v:
        raise ValueError("Escriba un valor.")
    if len(v) > 160:
        raise ValueError("El valor es demasiado largo.")
    with _lock:
        d = user_lists(config_dir)
        for x in d[kind]:
            if _norm(x) == _norm(v):
                return x
        d[kind] = sorted(d[kind] + [v], key=_norm)
        p = _user_path(config_dir)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(p)
        return v


def remember(config_dir: Path, project: dict) -> None:
    """Los valores que ya usa una campaña entran a las listas del equipo (para elegirlos en las siguientes)."""
    p = project.get("proyecto", {})
    for kind, vals in (("instituciones", [p.get("institucion")]), ("redes", [p.get("proyecto_red")]),
                       ("responsables", p.get("responsables_campo") or [])):
        for v in vals:
            if clean(v):
                try:
                    add(config_dir, kind, v)
                except (OSError, ValueError):
                    pass


def all_catalogs(config_dir: Path) -> dict:
    dv = divipola()
    return {"paises": countries(), "zonas": zones(), "licencias": LICENSES, "protocolos": PROTOCOLS,
            "habitats": HABITATS, "cebos": BAIT, "fallas": FAILURES, "marcas": BRANDS,
            "departamentos": dv["departamentos"],
            "municipios": [{"codigo": m["codigo"], "nombre": m["nombre"], "departamento": m["departamento"]} for m in dv["municipios"]],
            "divipola_fuente": dv.get("fuente", ""), **user_lists(config_dir)}


def valid_country(code: str) -> bool:
    return any(c["codigo"] == str(code or "").upper() for c in countries())


def valid_license(v: str) -> bool:
    return any(x["valor"] == v for x in LICENSES)


def license_info(v: str) -> dict | None:
    return next((x for x in LICENSES if x["valor"] == v), None)

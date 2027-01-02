"""
Lo que la persona hace con los botones de crAIX, al alcance del agente.

Cada accion llama a la MISMA ruta que usa la pantalla (mismas validaciones, mismo historial). Lo que solo mira, crea un archivo o
cambia la vista se hace de una vez; lo que cambia datos queda como propuesta que una persona aprueba, y se puede deshacer.

Quedan fuera a proposito: claves y cuentas, autorizar carpetas, el modo de autonomia, los limites del propio agente, aprobar
propuestas y borrar fotos o videos. Las coordenadas guardadas nunca se devuelven al modelo.
"""

from __future__ import annotations

import base64
import copy
import inspect
import json
import os
import re
import typing
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from fastapi import HTTPException
from pydantic import BaseModel, ValidationError

from ..ecology import store as eco_store
from ..storage.escritor import claim
from ..species.taxonomy import _fold
from . import files
from .campaign import FINAL, PLAN, REVIEW
from .policy import AI_PREFIX, HIDDEN, AgentError, authorized_folders
from .policy import without_places as _public
from .store import AgentStore

LOOK, NOW, ASK = "consulta", "directa", "propuesta"
LOCATIONS = "ubicaciones"
TOOLS = {"run_app_action", "set_camera_locations"}      # herramientas que pueden dejar una propuesta de este tipo


@dataclass
class Action:
    does: str                                      # que hace, para el modelo
    level: str
    path: str = ""                                 # ruta de la interfaz; vacia si `run` lo resuelve
    params: dict[str, str] = field(default_factory=dict)          # nombre -> explicacion; con «*» es obligatorio
    fixed: dict = field(default_factory=dict)
    build: Callable | None = None                  # (ctx, folder, datos) -> cuerpo de la ruta; tambien valida
    run: Callable | None = None                    # (ctx, folder, datos, quien) -> resultado, en vez de una sola ruta
    keeps: str = ""                                # archivo que cambia: ficha | tiempos | referencia | taxones (para deshacer)
    inverse: Callable | None = None                # (ctx, folder, datos, resultado) -> (accion, datos) que lo revierte
    before: Callable | None = None                 # valores actuales, para mostrar «antes → despues»
    care: str = ""                                 # alerta que la persona ve antes de aprobar
    title: str = ""


# ------------------------------------------------------------------ referencias comodas: la persona dice «la 47», no un codigo interno
def camera(data: dict, text) -> dict:
    """El equipo que la persona nombra: el nombre completo o solo su numero, si no hay dos iguales."""
    name = str(text or "").strip()
    names = {id(e): {str(e.get("nombre") or "").lower(), str(e.get("carpeta") or "").lower()} for e in data["equipos"]}
    found = [e for e in data["equipos"] if name.lower() in names[id(e)]]
    if not found and (digits := re.sub(r"\D", "", name)):
        found = [e for e in data["equipos"] if (m := re.search(r"(\d+)\D*$", e.get("carpeta") or e.get("nombre") or "")) and int(m[1]) == int(digits)]
    if len(found) != 1 or not name:
        every = ", ".join(sorted(e.get("carpeta") or e.get("nombre") or "" for e in data["equipos"])[:60])
        raise AgentError(f"{'Hay varias camaras' if found else 'No hay una camara'} «{name}». Camaras: {every}.")
    return found[0]


def _project(folder: Path) -> dict:
    data = eco_store.load(folder)
    eco_store.ensure_equipment(folder, data)       # en memoria: aqui no se guarda
    return data


def _deployment(data: dict, eq: dict, wanted: str = "") -> dict | None:
    deps = [d for d in data["despliegues"] if d.get("equipo_id") == eq["id"]]
    if wanted:
        if not (one := next((d for d in deps if d["id"] == wanted), None)):
            raise AgentError(f"{eq.get('nombre')} no tiene la instalacion {wanted}: vea ver_datos_campana.")
        return one
    return max(deps, key=lambda d: (d.get("retiro") is None, d.get("instalacion") or "")) if deps else None


def _entity(kind: str, folder: Path, values: dict) -> dict:
    """Cuerpo de /api/eco/entity, comprobado antes sobre una copia: los errores salen al proponer, no al aprobar."""
    if not values or set(values) <= {"id", "equipo_id", "despliegue_id"}:
        raise AgentError("Indique al menos un dato para cambiar.")
    eco_store.upsert(copy.deepcopy(_project(folder)), kind, values)
    return {"tipo": kind, "valores": values}


def _campaign(ctx, folder, d):
    return _entity("proyecto", folder, d)


def _equipment(ctx, folder, d):
    d = dict(d)
    return _entity("equipos", folder, {"id": camera(_project(folder), d.pop("camara"))["id"], **d})


def _installation(ctx, folder, d):
    d, data = dict(d), _project(folder)
    eq, new = camera(data, d.pop("camara")), d.pop("nueva", False)
    dep = None if new else _deployment(data, eq, d.pop("instalacion_id", ""))
    d.pop("instalacion_id", None)
    base = {"id": dep["id"]} if dep else {}
    return _entity("despliegues", folder, {**base, "equipo_id": eq["id"], **d})


def _site(ctx, folder, d):
    d, data = dict(d), _project(folder)
    eq = camera(data, d.pop("camara"))
    dep = _deployment(data, eq, d.pop("instalacion_id", ""))
    if not dep or not dep.get("estacion_id"):
        raise AgentError(f"{eq.get('nombre')} aun no tiene un sitio: guardelo primero con set_camera_locations (sirve sin coordenada).")
    if d.get("pareada_con"):
        other = _deployment(data, camera(data, d["pareada_con"]))
        d["pareada_con"] = (other or {}).get("estacion_id")
    return _entity("estaciones", folder, {"id": dep["estacion_id"], **d})


def _old_installation(ctx, folder, d) -> dict:
    data = _project(folder)
    return {} if d.get("nueva") else _deployment(data, camera(data, d["camara"]), d.get("instalacion_id", "")) or {}


def _old_site(ctx, folder, d) -> dict:
    data, here = _project(folder), _old_installation(ctx, folder, d).get("estacion_id")
    return next((s for s in data["estaciones"] if s["id"] == here), {})


def _failure(ctx, folder, d):
    d, data = dict(d), _project(folder)
    eq = camera(data, d.pop("camara"))
    dep = _deployment(data, eq, d.pop("instalacion_id", ""))
    if not dep:
        raise AgentError(f"{eq.get('nombre')} no tiene una instalacion registrada: guarde primero sus fechas.")
    return _entity("fallas", folder, {"despliegue_id": dep["id"], **d})


def _delete(ctx, folder, d):
    kinds = {"instalacion": "despliegues", "sitio": "estaciones", "falla": "fallas", "camara": "equipos"}
    if d["tipo"] not in kinds:
        raise AgentError("tipo: instalacion, sitio, falla o camara.")
    kind, data = kinds[d["tipo"]], _project(folder)
    if not any(x["id"] == d["id"] for x in data[kind]):
        raise AgentError(f"No existe {d['id']}: vea ver_datos_campana.")
    eco_store.delete(copy.deepcopy(data), kind, d["id"])
    return {"tipo": kind, "id": d["id"]}


def _rule(ctx, folder, d):
    data = _project(folder)
    if d["regla"] not in data["politicas"] or not isinstance(d["valores"], dict):
        raise AgentError(f"regla: {', '.join(data['politicas'])}. `valores` es un objeto con los campos que cambian.")
    known = set(data["politicas"][d["regla"]]) - {"version"}
    if bad := set(d["valores"]) - known:
        raise AgentError(f"Campos que no existen en «{d['regla']}»: {', '.join(bad)}. Existen: {', '.join(sorted(known))}.")
    return {"nombre": d["regla"], "valores": d["valores"]}


def _move(ctx, folder, d):
    eq = camera(_project(folder), d["camara"])
    if not isinstance(d["sitios"], list) or len(d["sitios"]) != 2 or not all(isinstance(s, dict) and s.get("lat") not in (None, "") and s.get("lon") not in (None, "") for s in d["sitios"]):
        raise AgentError("sitios: [{nombre, lat, lon}, {nombre, lat, lon}], primero el anterior y despues el nuevo.")
    return {"id": eq["id"], "fecha": d["fecha"], "filas": d["sitios"]}


def _georef(ctx, folder, d):
    if d["accion"] not in ("confirmar", "descartar"):
        raise AgentError("accion: confirmar o descartar.")
    if not any(g["id"] == d["id"] for g in _project(folder)["georreferencias"]):
        raise AgentError(f"No existe la coordenada {d['id']}: vea ver_datos_campana.")
    return d


def _file(ctx, folder, d):
    d = dict(d)
    path = Path(files.attachment(folder, d.pop("adjunto"))["ruta"])
    return {**d, "nombre": path.name, "archivo_b64": base64.b64encode(path.read_bytes()).decode()}


def _label(ctx, value: str) -> str:
    t = ctx.svc.engine.taxonomy().taxon(value)
    return t.nombre_comun if t else value


# ------------------------------------------------------------------ ubicaciones de las camaras
def _rows(ctx, folder: Path, d: dict) -> tuple[list[dict], str, list[str]]:
    """Filas listas para la tabla «Completar ubicaciones», con los avisos que daria la pantalla."""
    crs, data = str(d.get("sistema") or "4326"), _project(folder)
    rows = [{k: v for k, v in r.items() if v not in (None, "")} for r in d.get("ubicaciones") or []]
    if d.get("adjunto"):
        a = files.attachment(folder, d["adjunto"])
        got = ctx.svc.eco.parse_locations_file(folder, Path(a["ruta"]).read_bytes(), a["nombre"])
        rows += [{k: v for k, v in r.items() if v not in (None, "") and k != "aviso"} for r in got["filas"] if any(r.get(k) not in (None, "") for k in ("este", "norte", "lat", "lon", "sitio", "instalacion", "retiro"))]
        crs = str(got.get("crs") or crs)
        if got.get("geograficas"):
            crs = "4326"
    if crs not in ctx.svc.eco.LOC_CRS:
        raise AgentError("sistema: " + "; ".join(f"{k} = {v[0]}" for k, v in ctx.svc.eco.LOC_CRS.items()) + ".")
    if not rows:
        raise AgentError("No hay ubicaciones para guardar.")
    if d.get("adjunto"):                           # un archivo puede traer camaras de otra campaña
        rows = [r for r in rows if _known(data, r.get("camara"))]
        if not rows:
            raise AgentError("Ninguna fila del archivo corresponde a una camara de esta campaña.")
    for r in rows:
        r["camara"] = (eq := camera(data, r.get("camara"))).get("carpeta") or eq.get("nombre")
    seen, bad, notes = ctx.svc.eco.preview_locations(rows, crs, folder), [], []
    for r, s in zip(rows, seen):
        if not s["ok"]:
            bad.append(f"{r['camara']}: {s['error']}")
        elif s["vacia"] and set(r) <= {"camara"}:
            bad.append(f"{r['camara']}: no trae ningun dato.")
        else:
            notes += [f"{r['camara']}: {n}" for n in s["avisos"]]
            if not s["vacia"]:
                r["_punto"] = [round(s["lat"], 6), round(s["lon"], 6)]
    if bad:
        raise AgentError(" ".join(bad))
    placed = {c["camara"] for c in ctx.svc.eco._camera_rows(data, []) if c["lat"] is not None}
    names = {e.get("carpeta"): e.get("nombre") or e.get("carpeta") for e in data["equipos"]}
    again = [r["camara"] for r in rows if "_punto" in r and names.get(r["camara"]) in placed]
    if again:
        notes.append(f"{', '.join(again)} ya {'tenía' if len(again) == 1 else 'tenían'} ubicación: se reemplaza y la anterior queda en el historial.")
    return rows, crs, notes


def _known(data, name) -> bool:
    try:
        return bool(camera(data, name))
    except AgentError:
        return False


def _save_rows(ctx, folder, d, who):
    rows = [{k: v for k, v in r.items() if k != "_punto"} for r in d["filas"]]
    out = ctx.post("/api/eco/locations/save", folder, {"filas": rows, "crs": d["sistema"], "reemplazar": True}, who)
    if bad := [f"{r['camara']}: {r.get('error')}" for r in out["filas"] if not r["ok"]]:
        if not out["guardadas"]:
            raise AgentError(" ".join(bad))
    return {"guardadas": out["guardadas"], "camaras": [r["camara"] for r in out["filas"] if r["ok"]], "con_error": bad}


# ------------------------------------------------------------------ varias rutas en un solo gesto
def _country(ctx, folder, d, who):
    """Como en «Identificar especies»: guarda el pais y el umbral y recalcula los nombres sin volver a correr el modelo."""
    v = {**_prefs(ctx, folder), **{k: d[k] for k in ("pais", "umbral") if d.get(k) not in (None, "")}}
    if ctx.svc.stage3.is_running():
        raise AgentError("Espere a que termine la identificacion en curso.")
    new = ctx.post("/api/species/preferencias", folder, {"country": v["pais"], "threshold": v["umbral"]}, who)
    out = ctx.post("/api/species/apply", folder, {"country": new["country"], "threshold": new["threshold"], "cameras": None}, who)
    return {"pais": new["country"], "umbral": new["threshold"], "recalculados": out["updated"]}


def _prefs(ctx, folder, d=None):
    s = ctx.svc.settings.section("species")
    return {"pais": s.get("country", "COL"), "umbral": s.get("threshold")}


def _restore_custom(ctx, folder, d, who):
    """Deshace «quitar del diccionario» con el mismo codigo, para que nada quede sin nombre."""
    from ..species import taxonomy as T
    tax = ctx.svc.engine.taxonomy()
    with T._custom_lock:
        T._register_custom(tax, d["fila"])
        T._save_custom(tax)
    return {"agregada": d["fila"]["nombre_comun"]}


def _forget_custom(ctx, folder, d, who):
    row = dict(ctx.svc.engine.taxonomy().custom.get(d["uuid"]) or {})
    return {**ctx.post("/api/species/dictionary/delete", folder, {"uuid": d["uuid"]}, who), "_fila": row}


SHORT = {"deteccion": "detectar", "ia_deteccion": "INGA revisa detecciones", "revision": "usted revisa", "aprobar_deteccion": "aprobar detecciones", "especies": "identificar especies",
         "ia_especies": "INGA revisa especies", "revision_especies": "usted confirma especies", "aprobar_especies": "aprobar especies", "reporte": "informe"}


def _plan(ctx, folder: Path, agent: dict, d: dict) -> tuple[dict, list, list[str], str]:
    """(datos, resumen, alertas, titulo) de un plan: lo que la persona pidio encadenar, comprobado antes de mostrarselo."""
    steps = d["pasos"] if isinstance(d["pasos"], list) else [x.strip() for x in str(d["pasos"]).split(",")]
    if bad := [s for s in steps if s not in PLAN]:
        raise AgentError(f"No existe el paso {', '.join(map(str, bad))}. Pasos: {', '.join(PLAN)}.")
    if len(set(steps)) != len(steps):
        raise AgentError("Hay pasos repetidos.")
    if steps != sorted(steps, key=list(PLAN).index):
        raise AgentError("El orden no funciona. El orden posible es: " + ", ".join(s for s in PLAN if s in steps) + ".")
    where = folder
    if name := str(d.get("campana") or "").strip():
        known = [Path(f) for f in authorized_folders() if Path(f).is_dir()]
        found = [f for f in known if _fold(f.name) == _fold(Path(name).name) and (len(Path(name).parts) < 2 or f == Path(name))]
        if len(found) != 1:
            raise AgentError(f"{'Hay varias campañas' if found else 'No encontré la campaña'} «{name}». Pida a la persona su dirección o que la abra una vez en crAIX.")
        where = found[0]
    have = [c.name for c in ctx.svc.folders.scan(where)]
    if lost := [c for c in d.get("camaras") or [] if c not in have]:
        raise AgentError(f"No existen esas camaras: {', '.join(lost)}. Hay: {', '.join(have)}")
    chat, ai = getattr(ctx.svc, "chat", None), None
    if looks := [s for s in steps if s in REVIEW]:
        talk = next((c for c in list(chat.open_convs.values()) if c.running and c.folder == str(folder)), None) if chat else None
        ai = [talk.provider, talk.model] if talk else None
        term = getattr(chat, "terminal", None)
        if not ai and steps[-1] != looks[0] and not (term and term.alive and term.session):       # desde la app de Claude, crAIX no sabe cuando termina de mirar
            raise AgentError("En esta modalidad la revisión de INGA debe ser el último paso del plan. Deje lo demás para cuando la persona decida las sugerencias.")
    rows = [[f"Paso {k}", PLAN[s]] for k, s in enumerate(steps, 1)]
    rows += [["Campaña", where.name], ["Cámaras", ", ".join(d.get("camaras") or []) or "todas"], ["Empieza", "cuando termine lo que esté en curso"]]
    care = ["aprueba a su nombre sin que usted lo vea antes; lo que tenga alerta queda para usted"] if {"aprobar_deteccion", "aprobar_especies"} & set(steps) else []
    return {"pasos": steps, "camaras": d.get("camaras") or [], "carpeta": str(where), "ia": ai}, rows, care, f"Plan en «{where.name}»: " + " → ".join(SHORT[s] for s in steps)


def _run_plan(ctx, folder, d, who):
    job = ctx.svc.orch.start(ctx.svc.policy.folder(d["carpeta"]), "plan", d["camaras"] or None, {}, pasos=d["pasos"], ia=d["ia"], persona=who, algunas=bool(d["camaras"]))
    return {"trabajo": job["id"], "carpeta_plan": d["carpeta"]}


def _stop_plan(ctx, folder, d, who):
    job = ctx.svc.orch.get(Path(d["carpeta"]), d["trabajo"])
    if job["estado"] not in FINAL:
        ctx.svc.orch.signal(Path(d["carpeta"]), d["trabajo"], "cancelar")
    return {"detenido": d["trabajo"]}


def _template(ctx, folder, d, who):
    crs = str(d.get("sistema") or "9377")
    name, blob = ctx.svc.eco.locations_template(folder, crs)
    out = AgentStore(folder).root / files.OUT
    out.mkdir(parents=True, exist_ok=True)
    (out / name).write_bytes(blob)
    return {"archivo": str(out / name)}


def _open(ctx, folder, d, who):
    p = (folder / str(d.get("carpeta") or "")).resolve()
    if not p.is_dir() or (p != folder.resolve() and folder.resolve() not in p.parents):
        raise AgentError("Solo se abren carpetas de esta campaña, con su ruta desde la carpeta madre.")
    ctx.post("/api/open", folder, {"path": str(p)}, who)
    return {"abierta": d.get("carpeta") or folder.name}


VIEWS = {"procesar": "viewProcess", "revisar": "viewReview", "especies": "viewSpecies", "resumen": "viewSummary", "analitica": "viewEco"}


def _show(ctx, folder, d, who):
    if d["pantalla"] not in VIEWS:
        raise AgentError("pantalla: " + ", ".join(VIEWS) + ".")
    ctx.svc.activity.note("ver", folder, vista=VIEWS[d["pantalla"]])
    return {"pantalla": d["pantalla"]}


def _theme(ctx, folder, d, who):
    if d["tema"] not in ("claro", "oscuro"):
        raise AgentError("tema: claro u oscuro.")
    ctx.svc.activity.note("tema", folder, tema="dark" if d["tema"] == "oscuro" else "light")
    return {"tema": d["tema"]}


def _language(ctx, folder, d, who):
    from .. import idioma
    try:
        v = idioma.save(d["idioma"])
    except idioma.LanguageError as exc:
        raise AgentError(str(exc)) from exc
    ctx.svc.activity.note("idioma", folder, idioma=v)
    return {"idioma": idioma.NAMES[v], "nota": "La pantalla se recarga sola en ese idioma; la conversacion sigue. Nombre los botones como se leen ahora."}


def _look(ctx, folder, d, who):
    from .. import estilo
    now = estilo.resolved()
    return {**{k: now[k] for k in ("estilo", "lema", "pie")}, "colores": now["usa"], "elegidos_por_la_persona": bool(now["principal"] or now["acento"]), "colores_del_logo": now["del_logo"]}


def _restyle(ctx, folder, d, who):
    """Solo cambia el aspecto y se deshace igual de facil: no espera aprobacion."""
    from .. import estilo
    new = {"estilo": d.get("estilo"), "principal": d.get("color"), "acento": d.get("acento"), "lema": d.get("lema"), "pie": d.get("pie")}
    if d.get("colores_del_logo"):
        new.update(principal="", acento="")
    if all(v is None for v in new.values()):
        raise AgentError("Diga que cambiar: estilo, color, acento, lema, pie o colores_del_logo.")
    try:
        estilo.save(new)
    except estilo.StyleError as exc:
        raise AgentError(str(exc)) from exc
    ctx.svc.activity.note("plantilla", folder)
    return {**_look(ctx, folder, d, who), "nota": "Vale para los informes nuevos. Para rehacer el ultimo: create_report con sobre_el_anterior=true."}


def _data(ctx, folder, d, who):
    """La ficha de la campaña. De cada camara dice si tiene ubicacion, no cual es."""
    data = _project(folder)
    names = {e["id"]: e.get("nombre") or e.get("carpeta") for e in data["equipos"]}
    where = {s["id"]: s for s in data["estaciones"]}
    open_ = [g for g in data["georreferencias"] if g.get("estado") in ("conflicto", "sugerida")]
    drop = lambda x, *ks: {k: v for k, v in x.items() if v not in (None, "", []) and k not in ks}                # noqa: E731
    return {"campana": drop(data["proyecto"], "capa_propia"),
            "camaras": [{"camara": c["camara"], "ubicacion": c["estado"], "sitio": c["localidad"] or c["estacion"], "instalaciones": [
                {**drop(x, "equipo_id", "estacion_id", "campana_id"), "sitio": where.get(x.get("estacion_id"), {}).get("nombre", "")}
                for x in data["despliegues"] if x.get("equipo_id") == c["equipo_id"]]} for c in ctx.svc.eco._camera_rows(data, [])],
            "sitios": [drop(s) for s in data["estaciones"]], "equipos": [drop(e) for e in data["equipos"]],
            "fallas": [{**drop(f), "camara": names.get(next((x["equipo_id"] for x in data["despliegues"] if x["id"] == f.get("despliegue_id")), ""), "")} for f in data["fallas"]],
            "coordenadas_por_confirmar": [{"id": g["id"], "sitio": where.get(g["estacion_id"], {}).get("nombre", ""), "estado": g["estado"], "fuente": g.get("fuente"),
                                           "distancia_m": g.get("distancia_m")} for g in open_],
            "reglas": data["politicas"]}


def _options(ctx, folder, d, who):
    """Listas que aceptan los formularios (protocolos, licencias, habitats, municipios…)."""
    cats, q = ctx.svc.eco.catalogs(), _fold(str(d.get("buscar") or ""))
    out: dict = {}

    def walk(name, v):
        if isinstance(v, dict):
            for k, x in v.items():
                walk(k, x)
        elif isinstance(v, list) and v:
            hits = [x for x in v if not q or q in _fold(name) or q in _fold(json.dumps(x, ensure_ascii=False))]
            if hits:
                out[name] = hits[:20] if q else (hits if len(hits) <= 20 else {"cantidad": len(hits), "nota": "use `buscar`"})
    walk("listas", cats)
    return out


def _history(ctx, folder, d, who):
    data = eco_store.load(folder)
    return {"cambios": list(reversed(data.get("historial") or []))[:30], "respaldos": eco_store.backups(folder)[:15], **ctx.svc.eco.history(folder)}


def _time_view(ctx, folder, d, who):
    return ctx.get("/api/time", data_folder=str(folder))


def _time(action):
    def run(ctx, folder, d, who):
        got = ctx.get("/api/time", data_folder=str(folder))
        if action != "start" and not d.get("id"):
            live = [s["id"] for s in _sessions(got) if s.get("estado") != "terminada" and s.get("estado") != "finalizada"]
            if len(live) != 1:
                raise AgentError("Indique el id de la sesion: vea ver_tiempos.")
            d = {**d, "id": live[0]}
        ctx.post("/api/time/{action}", folder, {**d, "editor": who}, who, action=action)
        return {"hecho": True}
    return run


def _sessions(view) -> list[dict]:
    if isinstance(view, dict):
        if isinstance(view.get("sesiones"), list):
            return view["sesiones"]
        return next((x for x in map(_sessions, view.values()) if x), [])
    return []


def _custom(ctx, folder, d, who):
    return {"agregadas": [{k: t.get(k) for k in ("uuid", "nombre_comun", "nombre_cientifico", "nivel", "agregada_por", "fecha")}
                          for t in ctx.svc.engine.taxonomy().dictionary("", "agregada")["items"]]}


def _reference(ctx, folder, d, who):
    b = ctx.get("/api/analytics/baseline")["linea_base"]
    return {k: v for k, v in b.items() if k != "historial"}


FILTERS = "{especies, camaras, desde, hasta, identificacion: persona (solo especies confirmadas por una persona)…}; vacio: toda la campaña"
ACTIONS: dict[str, Action] = {
    # ---- mirar
    "ver_datos_campana": Action("Ficha de la campaña: camaras y si tienen ubicacion, sitios, instalaciones, fallas y reglas de analisis, con sus id", LOOK, run=_data),
    "ver_opciones": Action("Valores que aceptan los formularios: protocolos, licencias, habitats, cebos, marcas, causas de falla, municipios", LOOK, run=_options, params={"buscar": "texto"}),
    "ver_historial": Action("Cambios, entregas, reportes y respaldos de la campaña", LOOK, run=_history),
    "ver_tiempos": Action("Tiempo de trabajo de las personas y actividades validas", LOOK, run=_time_view),
    "ver_tiempos_de_referencia": Action("Tiempos manuales con que se calcula el ahorro: categorias, tareas y mediciones", LOOK, run=_reference),
    "ver_especies_agregadas": Action("Especies que se agregaron a mano al diccionario", LOOK, run=_custom),
    # ---- pantalla
    "mostrar_pantalla": Action("Abre una pestaña de crAIX", NOW, run=_show, params={"pantalla*": "procesar, revisar, especies, resumen o analitica"}),
    "cambiar_tema": Action("Modo claro u oscuro", NOW, run=_theme, params={"tema*": "claro u oscuro"}),
    "cambiar_idioma": Action("Cambia el idioma de la pantalla, la ayuda y los informes de crAIX", NOW, run=_language, params={"idioma*": "español, ingles, portugues o frances"}),
    "ver_plantilla_informe": Action("Estilo, colores, lema y pie con que salen los informes, y los colores del logo", LOOK, run=_look),
    "cambiar_plantilla_informe": Action("Cambia como salen los informes: colores de la organizacion, estilo, lema o pie", NOW, run=_restyle, params={
        "estilo": "corporativa (con los colores de la organizacion) o cientifica (sobria, numerada, con metodos y referencias)", "color": "el principal, como #1F6F5C", "acento": "el segundo color, como #F2A600",
        "colores_del_logo": "true para volver a los que crAIX toma del logo", "lema": "frase junto al logo; vacio la quita", "pie": "texto propio al pie; vacio lo quita"}),
    "abrir_carpeta": Action("Abre en el explorador la carpeta de la campaña o una de adentro", NOW, run=_open, params={"carpeta": "ruta desde la carpeta madre"}),
    # ---- archivos y entregas
    "exportar_entrega": Action("Entrega para el SiB Colombia, Darwin Core o Camtrap DP", NOW, "/api/eco/export", {
        "tipo*": "sib, dwca o camtrap", "filtros": FILTERS, "grano": "agregado (encuentros) o archivo", "generalizar": "grados para reducir la precision de las coordenadas"}),
    "exportar_tablas_analisis": Action("Excel para R: registros con su evento independiente, esfuerzo, IAR, matriz de deteccion 1/0/NA para ocupacion, sitios y curva de "
                                       "especies", NOW, "/api/eco/tables", {"filtros": FILTERS, "unidad": "camara o estacion"}),
    "crear_reporte_analitica": Action("Reporte de Analitica (web y tablas)", NOW, "/api/eco/report", {"filtros": FILTERS, "unidad": "camara o estacion"}),
    "exportar_timelapse": Action("Archivo para abrir la campaña en Timelapse", NOW, "/api/export/timelapse"),
    "crear_informe_ahorro": Action("Informe del tiempo ahorrado", NOW, "/api/analytics/report", {"camara": "", "desde": "AAAA-MM-DD", "hasta": "AAAA-MM-DD"}),
    "descargar_medios": Action("Prepara un .zip con fotos y videos; el avance y la descarga quedan en Analitica", NOW, "/api/media/zip", {
        "filtros": FILTERS, "grupo": "animales (predeterminado) u otro", "cajas": "true: con recuadros", "nombres": "true: con nombres"}),
    "plantilla_ubicaciones": Action("Excel con las camaras de la campaña para llenar sus ubicaciones", NOW, run=_template, params={"sistema": "9377, 4326, 32618 o 3116"}),
    "actualizar_conservacion": Action("Consulta de nuevo el estado de conservacion de las especies en las fuentes de crAIX", NOW, "/api/eco/sources/refresh"),
    # ---- cronometro
    "iniciar_tiempo": Action("Empieza a contar el tiempo de una persona", NOW, run=_time("start"), params={"persona*": "", "actividad*": "ver ver_tiempos"}),
    "pausar_tiempo": Action("Pausa el cronometro", NOW, run=_time("pause"), params={"id": ""}),
    "seguir_tiempo": Action("Reanuda el cronometro", NOW, run=_time("resume"), params={"id": ""}),
    "terminar_tiempo": Action("Termina el cronometro", NOW, run=_time("finish"), params={"id": ""}),
    "agregar_tiempo": Action("Registra trabajo ya hecho", ASK, run=_time("manual"), keeps="tiempos", title="Registrar tiempo de trabajo",
                             params={"persona*": "", "actividad*": "ver ver_tiempos", "inicio*": "AAAA-MM-DD HH:MM", "fin*": "AAAA-MM-DD HH:MM", "nota": ""}),
    "corregir_tiempo": Action("Corrige una sesion de trabajo", ASK, run=_time("edit"), keeps="tiempos", title="Corregir tiempo de trabajo",
                              params={"id*": "", "persona": "", "actividad": "", "intervalos": "[[inicio, fin]…]", "nota": ""}),
    "borrar_tiempo": Action("Borra una sesion de trabajo", ASK, run=_time("delete"), keeps="tiempos", title="Borrar tiempo de trabajo", params={"id*": ""}, care="borra un registro de tiempo"),
    # ---- datos de la campaña
    "editar_campana": Action("Datos generales de la campaña", ASK, "/api/eco/entity", {
        "nombre": "", "proyecto_red": "", "institucion": "", "sigla_institucion": "", "nit_institucion": "", "zona_horaria": "p. ej. America/Bogota", "pais": "codigo de 2 letras",
        "responsables_campo": "lista de nombres", "licencia": "", "metodologia": "protocolo", "descripcion": "", "periodo_inicio": "AAAA-MM-DD", "periodo_fin": "AAAA-MM-DD"},
        build=_campaign, keeps="ficha", before=lambda c, f, d: _project(f)["proyecto"], title="Cambiar datos de la campaña"),
    "editar_camara": Action("Nombre, marca, modelo, serie o notas de una camara", ASK, "/api/eco/entity", {"camara*": "", "nombre": "", "marca": "", "modelo": "", "serie": "", "notas": ""},
                            build=_equipment, keeps="ficha", before=lambda c, f, d: camera(_project(f), d["camara"]), title="Cambiar datos de una cámara"),
    "editar_instalacion": Action("Fechas y condiciones de una instalacion", ASK, "/api/eco/entity", {
        "camara*": "", "instalacion_id": "si tiene varias", "nueva": "true: agrega otra", "instalacion": "AAAA-MM-DD HH:MM", "retiro": "AAAA-MM-DD HH:MM", "zona_horaria": "", "offset_reloj_s": "segundos que se corrige el reloj",
        "altura_m": "", "orientacion_grados": "", "cebo": "", "habitat": "", "configuracion": "", "horario_activo": "", "observaciones": ""}, build=_installation, keeps="ficha",
        before=_old_installation, title="Cambiar una instalación"),
    "editar_sitio": Action("Sitio de una camara (sin coordenada): localidad, municipio, notas, camara pareada", ASK, "/api/eco/entity", {
        "camara*": "", "instalacion_id": "", "nombre": "", "localidad": "", "municipio": "", "departamento": "", "notas": "", "pareada_con": "otra camara", "integrar_pareadas": "true o false"},
        build=_site, keeps="ficha", before=_old_site,
        title="Cambiar un sitio"),
    "registrar_falla": Action("Periodo en que una camara no funciono", ASK, "/api/eco/entity", {"camara*": "", "instalacion_id": "", "inicio*": "AAAA-MM-DD HH:MM", "fin*": "AAAA-MM-DD HH:MM", "tipo": "causa", "nota": ""},
                              build=_failure, keeps="ficha", title="Registrar una falla de cámara"),
    "borrar_dato": Action("Borra una instalacion, un sitio, una falla o una camara de la ficha (no sus fotos ni videos)", ASK, "/api/eco/entity/delete", {"tipo*": "instalacion, sitio, falla o camara", "id*": ""},
                          build=_delete, keeps="ficha", title="Borrar un dato de la ficha", care="borra un dato de la ficha de la campaña"),
    "confirmar_traslado": Action("Una camara cambio de sitio durante la campaña", ASK, "/api/eco/move", {"camara*": "", "fecha*": "AAAA-MM-DD HH:MM", "sitios*": "[{nombre, lat, lon} anterior, {nombre, lat, lon} nuevo]"},
                                 build=_move, keeps="ficha", title="Confirmar un traslado de cámara"),
    "resolver_coordenada": Action("Confirma o descarta una coordenada en conflicto o sugerida", ASK, "/api/eco/georef/resolve", {"id*": "de coordenadas_por_confirmar", "accion*": "confirmar o descartar"},
                                  build=_georef, keeps="ficha", title="Resolver una coordenada"),
    "cambiar_regla_analisis": Action("Reglas de Analitica: minutos entre encuentros, franjas horarias, exigir especies verificadas", ASK, "/api/eco/policy", {
        "regla*": "episodio, ocasion, actividad, revision o conteo", "valores*": "campos que cambian; vea ver_datos_campana"}, build=_rule, keeps="ficha",
        before=lambda c, f, d: {"valores": {k: (_project(f)["politicas"].get(d["regla"]) or {}).get(k) for k in d["valores"]}} if isinstance(d.get("valores"), dict) else {},
        title="Cambiar una regla de análisis", care="cambia cómo se calculan las estadísticas"),
    "restaurar_ficha": Action("Vuelve la ficha de la campaña a un respaldo", ASK, "/api/eco/restore", {"nombre*": "de ver_historial, respaldos"}, keeps="ficha", title="Restaurar un respaldo de la ficha",
                              care="reemplaza toda la ficha de la campaña por la del respaldo"),
    "resolver_taxon": Action("Decide un nombre ambiguo en conservacion", ASK, "/api/eco/taxa/decide", {"id*": "clave del taxon", "valores*": ""}, keeps="taxones", title="Resolver el nombre de un taxón"),
    "quitar_campana_del_registro": Action("Quita una campaña de la lista de recientes; no toca su carpeta", ASK, "/api/eco/campaigns/remove", {"id*": ""}, title="Quitar una campaña de la lista"),
    "agregar_a_lista": Action("Agrega una institucion, red o responsable a las listas del equipo", ASK, "/api/eco/catalogs/add", {"tipo*": "instituciones, redes o responsables", "nombre*": ""}, title="Agregar a una lista"),
    "cargar_plantilla_sib": Action("Usa un Excel adjunto como plantilla oficial del SiB", ASK, "/api/eco/template", {"adjunto*": "A-…", "tipo*": "registros o eventos"}, build=_file, title="Cargar la plantilla del SiB"),
    "cargar_lista_amenazadas": Action("Usa un archivo adjunto como lista nacional de especies amenazadas", ASK, "/api/eco/sources/mads", {"adjunto*": "A-…"}, build=_file, title="Cargar la lista de especies amenazadas"),
    "programar_proceso": Action("Encadena varios pasos, SOLO cuando la persona pida que sigan solos («cuando termine X empiece con Y, apruebe todo e identifique», «haga todo hasta las sugerencias»). Ella lo aprueba una vez y corre solo. "
                                "Registrelo ANTES de iniciar nada, UNO solo con TODOS los pasos y exactamente las camaras que pidio; no lo reparta en procesos sueltos. "
                                "Espera primero lo que este en curso", ASK, run=_run_plan, title="Plan", params={
                                    "pasos*": "lista, en este orden y solo lo que pidio: " + "; ".join(f"{k} = {v}" for k, v in PLAN.items()),
                                    "camaras": "vacio: todas", "campana": "nombre o direccion, si es otra"},
                                inverse=lambda c, f, d, r: ("_detener_plan", {"trabajo": r["trabajo"], "carpeta": r["carpeta_plan"]})),
    # ---- revision y especies
    "deshacer_ultima_decision": Action("Deshace la ultima decision de la persona en «Revisar»", ASK, "/api/review/undo", inverse=lambda c, f, d, r: ("rehacer_decision", {}), title="Deshacer la última decisión"),
    "rehacer_decision": Action("Rehace lo que la persona acaba de deshacer en «Revisar»", ASK, "/api/review/redo", inverse=lambda c, f, d, r: ("deshacer_ultima_decision", {}), title="Rehacer la decisión"),
    "reabrir_especie": Action("Vuelve a dejar pendiente la especie de un recorte", ASK, "/api/species/decision", {"id*": "recorte"}, {"action": "reabrir"}, title="Volver a dejar pendiente una especie",
                              care="retira una identificación confirmada"),
    "recuperar_individuo": Action("Recupera un individuo que se habia quitado de un archivo", ASK, "/api/species/restore-animal", {"video_id*": "archivo", "animal*": "numero"}, title="Recuperar un individuo"),
    "quitar_del_diccionario": Action("Quita una especie agregada a mano que nadie use", ASK, run=_forget_custom, params={"uuid*": "de ver_especies_agregadas"}, title="Quitar una especie del diccionario",
                                     inverse=lambda c, f, d, r: ("_restaurar_especie", {"fila": r["_fila"]}), before=lambda c, f, d: {"uuid": _label(c, d["uuid"])}),
    "cambiar_pais_o_umbral": Action("Pais y puntaje minimo de SpeciesNet; recalcula lo que no esta confirmado", ASK, run=_country, params={"pais": "COL…", "umbral": "0.05 a 0.99"}, before=_prefs,
                                    title="Cambiar el país o el umbral de especies", care="cambia los nombres que propone SpeciesNet en lo que aún no está confirmado"),
    "cambiar_sensibilidad": Action("Puntaje minimo de MegaDetector para los proximos procesamientos", ASK, "/api/settings/detector", {"confidence_threshold*": "0.05 a 0.95"},
                                   before=lambda c, f, d: {"confidence_threshold": c.svc.settings.section("detector")["confidence_threshold"]}, title="Cambiar la sensibilidad de detección",
                                   care="cambia cuántos animales se detectan en los próximos procesamientos"),
    # ---- tiempos de referencia
    "agregar_medicion": Action("Mide cuanto tarda una persona sin crAIX", ASK, "/api/analytics/measurement", {"categoria*": "", "segundos*": "", "archivos*": "", "tarea": "", "persona": "", "herramienta": "", "fecha": "",
                               "experiencia": "", "nota": ""}, keeps="referencia", title="Agregar una medición de tiempo"),
    "borrar_medicion": Action("Borra una medicion", ASK, "/api/analytics/measurement/delete", {"id*": ""}, keeps="referencia", title="Borrar una medición de tiempo", care="borra una medición"),
    "calibrar_referencia": Action("Usa el promedio medido de una categoria", ASK, "/api/analytics/calibrate", {"id*": "categoria"}, keeps="referencia", title="Calibrar un tiempo de referencia", care="cambia el cálculo del tiempo ahorrado"),
    "cambiar_referencia": Action("Cambia los tiempos manuales de referencia", ASK, "/api/analytics/baseline", {"categorias": "lista completa", "tareas_lote": "", "escenarios": "", "alcance_tareas": "", "cambio*": "por que"},
                                 keeps="referencia", title="Cambiar los tiempos de referencia", care="cambia el cálculo del tiempo ahorrado"),
    "referencia_estandar": Action("Vuelve a los tiempos de referencia de crAIX", ASK, "/api/analytics/baseline/standard", keeps="referencia", title="Volver a los tiempos de referencia de crAIX", care="cambia el cálculo del tiempo ahorrado"),
    # ---- internas: no se listan
    LOCATIONS: Action("", ASK, run=_save_rows, keeps="ficha", title="Guardar ubicaciones de cámaras"),
    "_restaurar_especie": Action("", ASK, run=_restore_custom),
    "_detener_plan": Action("", ASK, run=_stop_plan),
}
INTERNAL = {LOCATIONS, "_restaurar_especie", "_detener_plan"}
NEVER = ("claves, cuentas e inicio de sesion; autorizar carpetas; el modo de autonomia y los limites del agente; aprobar propuestas; borrar fotos o videos; "
         "cambiar de campaña (la elige la persona arriba)")


# ------------------------------------------------------------------ que cambio, para poder deshacerlo
def _delta(a: dict, b: dict) -> dict:
    """Solo lo que cambio, por registro: al deshacer no se pierde lo que se haya editado despues en otra parte."""
    out = {}
    for k in (set(a) | set(b)) - {"historial", "revision"} if "georreferencias" in b else set(a) | set(b):
        x, y = a.get(k), b.get(k)
        if x is None and isinstance(y, (list, dict)):
            x = type(y)()                          # el archivo aun no existia
        if x == y:
            continue
        if all(isinstance(v, list) and all(isinstance(i, dict) and "id" in i for i in v) for v in (x, y)):
            xs, ys = {i["id"]: i for i in x}, {i["id"]: i for i in y}
            out[k] = {"por": "id", "cambios": {i: [xs.get(i), ys.get(i)] for i in [*xs, *(j for j in ys if j not in xs)] if xs.get(i) != ys.get(i)}}
        elif isinstance(x, dict) and isinstance(y, dict):
            out[k] = {"por": "clave", "cambios": {i: [x.get(i), y.get(i)] for i in {*x, *y} if x.get(i) != y.get(i)}}
        else:
            out[k] = {"por": "todo", "cambios": [x, y]}
    return out


def _revert(data: dict, delta: dict) -> dict:
    data = copy.deepcopy(data)
    clash = AgentError("Ese dato cambió después: ya no se puede deshacer solo. Corríjalo en pantalla o pida el cambio que necesita.")
    for k, c in delta.items():
        if c["por"] == "todo":
            if data.get(k) != c["cambios"][1]:
                raise clash
            data[k] = c["cambios"][0]
            continue
        now = {i["id"]: i for i in data.get(k) or []} if c["por"] == "id" else dict(data.get(k) or {})
        for i, (old, new) in c["cambios"].items():
            if now.get(i) != new:
                raise clash
            now.pop(i, None) if old is None else now.__setitem__(i, old)
        data[k] = list(now.values()) if c["por"] == "id" else now
    return data


def masked(p: dict) -> dict:
    """Una propuesta de este tipo, como la puede ver un agente."""
    if p.get("tipo") != "accion":
        return p
    d = p["datos"]
    clean = {**d, "datos": _public(d["datos"]), "resumen": [[k, HIDDEN if d["accion"] in (LOCATIONS, "confirmar_traslado") else v] for k, v in d["resumen"]]}
    if d["accion"] == LOCATIONS:
        clean["datos"] = {"camaras": [r["camara"] for r in d["datos"]["filas"]]}
        clean["resumen"] = [[r["camara"], (str(r.get("sitio") or "") + (" · con coordenada" if "_punto" in r else "")).strip(" ·")] for r in d["datos"]["filas"]]
    out = {**p, "datos": clean}
    if isinstance(p.get("resultado"), dict):
        out["resultado"] = _public({k: v for k, v in p["resultado"].items() if k not in ("antes", "inverso")})
    return out


NAMES = {"confidence_threshold": "Puntaje mínimo", "video_id": "Archivo", "uuid": "Especie", "camara": "Cámara", "instalacion": "Instalación", "pais": "País", "umbral": "Umbral", "zona_horaria": "Zona horaria",
         "responsables_campo": "Responsables", "metodologia": "Protocolo", "proyecto_red": "Proyecto o red", "institucion": "Institución", "descripcion": "Descripción", "habitat": "Hábitat", "orientacion_grados": "Orientación (°)",
         "altura_m": "Altura (m)", "offset_reloj_s": "Corrección del reloj (s)", "categoria": "Categoría", "nit_institucion": "NIT", "sigla_institucion": "Sigla"}


def _say(v) -> str:
    if v in (None, "", []):
        return "vacío"
    if isinstance(v, bool):
        return "sí" if v else "no"
    if isinstance(v, dict):
        return " · ".join(f"{k}: {_say(x)}" for k, x in v.items())
    if isinstance(v, list):
        return "; ".join(_say(x) for x in v)[:400]
    return str(v)[:400]


class Actions:
    def __init__(self, app, svc):
        self.app, self.svc = app, svc

    # ---- las rutas de la interfaz, sin pasar por la red
    def _route(self, path: str, method: str):
        fn = next((r.endpoint for r in self.app.routes if getattr(r, "path", "") == path and method in (getattr(r, "methods", None) or ())), None)
        if fn is None:
            raise AgentError(f"Esta version de crAIX no tiene {path}.")
        return fn

    def _call(self, fn, *args, **kw):
        try:
            return fn(*args, **kw)
        except HTTPException as exc:
            raise AgentError(str(exc.detail))

    def get(self, path: str, **kw):
        return self._call(self._route(path, "GET"), **kw)

    def post(self, path: str, folder: Path, body: dict, who: str, **kw):
        fn = self._route(path, "POST")
        hints = typing.get_type_hints(fn)
        name = next((n for n in inspect.signature(fn).parameters if inspect.isclass(hints.get(n)) and issubclass(hints[n], BaseModel)), None)
        if name:
            model = hints[name]
            extra = {"data_folder": str(folder), "autor": who, "reviewer": who, "editor": who}
            try:
                kw[name] = model(**{k: v for k, v in extra.items() if k in model.model_fields}, **{k: v for k, v in body.items() if k not in extra})
            except ValidationError as exc:
                raise AgentError("; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()[:4]))
        return self._call(fn, **kw)

    # ---- catalogo
    def listing(self, text: str = "") -> dict:
        words = [w[:5] for w in _fold(text or "").split() if len(w) > 2]
        rows = []
        for name, a in ACTIONS.items():
            if name in INTERNAL:
                continue
            hay = _fold(f"{name} {a.does} {' '.join(a.params)}")
            if not words or any(w in hay for w in words):
                rows.append({"accion": name, "hace": a.does, **({"datos": a.params} if a.params else {}), "aprueba_la_persona": a.level == ASK})
        if not rows:
            return self.listing()
        return {"acciones": rows, "nota": "* es obligatorio. Use run_app_action. Ubicaciones de camaras: set_camera_locations. Lo demas (procesar, revisar, especies, tablas) tiene su propia herramienta.",
                "solo_la_persona": NEVER}

    def _check(self, name: str, given: dict | None) -> tuple[Action, dict]:
        a = ACTIONS.get(name)
        if a is None or name in INTERNAL:
            raise AgentError(f"No existe la accion «{name}». Consulte list_app_actions.")
        known = {k.rstrip("*"): k.endswith("*") for k in a.params}
        d = dict(given or {})
        if bad := [k for k in d if k not in known]:
            raise AgentError(f"{name} no recibe: {', '.join(bad)}. Recibe: {', '.join(a.params) or 'nada'}.")
        if missing := [k for k, must in known.items() if must and d.get(k) in (None, "", [])]:
            raise AgentError(f"Falta: {', '.join(missing)} ({'; '.join(k + ': ' + a.params[k + '*'] for k in missing if a.params[k + '*'])}).")
        if name == "cambiar_pais_o_umbral" and not d:
            raise AgentError("Indique el pais o el umbral.")
        return a, d

    # ---- ejecutar
    def _keeper(self, kind: str, folder: Path) -> tuple[Path, Callable]:
        def plain(path):
            def save(data, why, who):
                tmp = path.with_suffix(".tmp")
                tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
                os.replace(tmp, path)
            return path, save
        if kind == "ficha":
            return eco_store.path_of(folder), lambda data, why, who: eco_store.save(folder, data, why, who)
        if kind == "tiempos":
            from ..analytics import human_time
            return plain(human_time._path(folder))
        if kind == "taxones":
            return plain(eco_store.folder(folder) / "taxonomia_conservacion.json")
        return plain(self._baseline())

    def _baseline(self) -> Path:
        from ..analytics.baseline import Baseline
        fn = self._route("/api/analytics/baseline/standard", "POST")
        found = next((c.cell_contents for c in fn.__closure__ or () if isinstance(c.cell_contents, Baseline)), None)
        return (found or Baseline()).path

    @staticmethod
    def _read(path: Path) -> dict:
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def execute(self, folder: Path, name: str, d: dict, who: str) -> dict:
        """La hace. `antes` guarda lo necesario para deshacerla; nunca se le muestra al modelo."""
        a = ACTIONS[name]
        path = self._keeper(a.keeps, folder)[0] if a.keeps else None
        if a.keeps == "ficha" and not path.exists():
            self.svc.eco.campaign(folder)          # la crea, como al abrir la campaña en pantalla
        first = self._read(path) if path else {}
        now = a.before(self, folder, d) if a.before and not a.keeps and not a.inverse else None
        out = a.run(self, folder, d, who) if a.run else self.post(a.path, folder, {**a.fixed, **(a.build(self, folder, d) if a.build else d)}, who)
        out = out if isinstance(out, dict) else {"resultado": out}
        if path:
            out = {**out, "antes": {"guarda": a.keeps, "cambios": _delta(first, self._read(path))}}
        elif a.inverse:
            out = {**out, "inverso": list(a.inverse(self, folder, d, out))}
        elif now:                                  # preferencias: deshacer es volver a poner lo que habia
            out = {**out, "inverso": [name, {k: now[k] for k in d if k in now}]}
        return out

    def undo(self, folder: Path, result: dict, who: str, why: str) -> None:
        if back := result.get("inverso"):
            self.execute(folder, back[0], back[1], who)
        elif (kept := result.get("antes")) and kept["cambios"]:
            claim(folder)
            path, save = self._keeper(kept["guarda"], folder)
            with eco_store.editing():
                save(_revert(self._read(path), kept["cambios"]), why, who)
        else:
            raise AgentError("Esta acción no se puede deshacer sola: hágalo en la pantalla o pida la acción contraria.")

    # ---- pedir
    def _files(self, folder: Path, out: dict) -> dict:
        """Lo que se creo, con su ruta dentro de la campaña, para que salga con el boton «Descargar»."""
        base = Path(out["carpeta"]) if out.get("carpeta") else None
        if base and not base.is_absolute():
            base = next((b for b in (eco_store.folder(folder) / k / base for k in ("exportaciones", "reportes", "informes")) if b.is_dir()), None)
        names = [Path(out[k]) for k in ("archivo", "path", "ruta") if isinstance(out.get(k), str)]
        names += [base / n for n in (out.get("archivos") if isinstance(out.get("archivos"), list) else []) if base and isinstance(n, str)]
        rels = [p.resolve().relative_to(folder.resolve()).as_posix() for p in names if p.is_file() and folder.resolve() in p.resolve().parents]
        good = [r for r in rels if Path(r).suffix.lower() in {".xlsx", ".csv", ".zip", ".html", ".pdf", ".docx"} and "vacia" not in r and "manifiesto" not in r]
        return {"archivo": (good or rels)[0], "otros_archivos": good[1:4]} if rels else {}

    def run(self, folder: Path, agent: dict, name: str, given: dict | None, reason: str) -> dict:
        a, d = self._check(name, given)
        if a.level == LOOK:
            return _public(a.run(self, folder, d, ""))
        if a.level == ASK:
            return self.propose(folder, agent, name, d, reason)
        self.svc.policy.require("propuesta", "Usar crAIX")
        who = AI_PREFIX + (agent.get("modelo") or "agente")
        out = self.execute(folder, name, d, who)
        AgentStore(folder).log("accion", who, accion=name, datos=d)
        made = self._files(folder, out)
        small = {k: v for k, v in out.items() if not isinstance(v, (list, dict)) and k not in ("archivo", "path", "ruta", "carpeta")}
        return {"hecho": True, "accion": name, **_public(small), **made}

    def propose(self, folder: Path, agent: dict, name: str, d: dict, reason: str) -> dict:
        a = ACTIONS[name]
        if name == "programar_proceso":
            d, rows, care, title = _plan(self, folder, agent, d)
            return self._register(folder, agent, name, d, rows, reason, "", care, title=title)
        if a.build:
            a.build(self, folder, d)               # valida ahora; al aprobar se vuelve a armar con el estado de ese momento
        old = a.before(self, folder, d) if a.before else {}
        rows = []
        for k, v in d.items():
            if k == "valores" and isinstance(v, dict):
                was = old.get("valores") or {}
                rows += [[x, f"{_say(was.get(x))} → {_say(y)}"] for x, y in v.items()]
            elif name == "quitar_del_diccionario":
                rows.append(["Especie", old["uuid"]])
            else:
                rows.append([NAMES.get(k, k.replace("_", " ").capitalize()), f"{_say(old.get(k))} → {_say(v)}" if k in old and k != "camara" else _say(v)])
        cam = str(d.get("camara") or "")
        if cam:
            cam = (e := camera(_project(folder), cam)).get("nombre") or e.get("carpeta") or ""
        return self._register(folder, agent, name, d, rows, reason, cam, [a.care] if a.care else [])

    def locations(self, folder: Path, agent: dict, d: dict, reason: str) -> dict:
        self.svc.policy.require("propuesta", "Guardar ubicaciones")
        rows, crs, notes = _rows(self, folder, d)
        shown = []
        for r in rows:
            bits = [r.get("sitio"), "{}, {}".format(*r["_punto"]) if "_punto" in r else "", f"instalada {r['instalacion']}" if r.get("instalacion") else "", f"retirada {r['retiro']}" if r.get("retiro") else ""]
            shown.append([r["camara"], " · ".join(str(b) for b in bits if b)])
        title = f"Guardar la ubicación de {len(rows)} {'cámara' if len(rows) == 1 else 'cámaras'}"
        return self._register(folder, agent, LOCATIONS, {"filas": rows, "sistema": crs}, shown, reason, rows[0]["camara"] if len(rows) == 1 else "", [], notes, title)

    def _register(self, folder, agent, name, d, rows, reason, cam, care, notes=(), title=""):
        title = title or ACTIONS[name].title or name
        reason = (reason or "").strip()
        return self.svc.props._create(folder, "accion", agent, reason if len(reason) >= 10 else "Lo pidió la persona en la conversación.", item="", camera=cam,
                                      data={"accion": name, "datos": d, "resumen": rows}, original={}, state=None, critical=care, warnings=notes, title=title)


def install(app, svc) -> Actions:
    svc.actions = svc.props.actions = Actions(app, svc)
    return svc.actions




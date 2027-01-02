"""
Datos de la Analitica, de lo crudo a lo agregado, sin perder la procedencia:

  manifiesto   todos los archivos originales de cada camara (con y sin animales, personas, errores, sin procesar).
               Los recortes NO son originales y no entran aqui.
  recortes     una fila por recorte de animal (identificacion_especies.csv). El campo «animal» es el numero del
               recorrido (track) dentro del archivo: sirve para separar recortes, NO es una identidad biologica ni
               un seguimiento fiable (el conteo automatico puede tener duplicados o cambios de recorrido).
  observaciones un archivo x un taxon, solo con recortes aceptados o corregidos (`verificacion` dice si por una persona o por la IA). Guarda por separado
               recortes, recorridos, el conteo revisado del archivo (individuos_video) y el maximo de recorridos
               solapados del taxon. Un video con varias especies NO asigna su conteo total a cada taxon.

Los identificadores son estables: MED- (camara/archivo), REC- (archivo/animal/recorte), OBS- (archivo/taxon).
"""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import re
from dataclasses import dataclass, field, replace
from pathlib import Path

from . import store
from .timeutil import iso, localize, parse_local

VIDEO_EXT = {".mp4", ".mov", ".avi"}
IMAGE_EXT = {".jpg", ".jpeg", ".png"}
RANKS = {"especie": "species", "subespecie": "subspecies", "genero": "genus", "género": "genus",
         "familia": "family", "orden": "order", "clase": "class", "filo": "phylum", "reino": "kingdom"}
VERIFIED = ("aceptado", "corregido")
AI = "IA ·"                       # asi empieza el revisor cuando lo acepto la IA
_LOG_LINE = re.compile(r"\[(?P<cam>[^\]]+)\]\s+(?P<name>.+?)\s+->\s+(?P<res>ANIMAL|PERSONA|sin animales|ERROR)\b")
_DUP = re.compile(r"_dup\d+(?=\.[^.]+$)")


def _h(text: str, n: int = 12) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:n].upper()


def media_id(camera: str, name: str) -> str:
    return "MED-" + _h(f"{camera}/{name}".lower())


def crop_id(mid: str, animal, crop: str) -> str:
    return "REC-" + _h(f"{mid}/{animal}/{Path(str(crop)).name}".lower())


def obs_id(mid: str, taxon_key: str) -> str:
    return "OBS-" + _h(f"{mid}/{taxon_key}".lower())


def _f(v):
    try:
        return float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        return None


def _i(v):
    f = _f(v)
    return int(f) if f is not None else None


@dataclass
class Dataset:
    fuente: str                      # "carpeta" (datos vivos) o "csv" (importacion de solo lectura)
    universo_completo: bool          # False: solo se conocen los archivos con recortes
    project: dict
    media: list[dict] = field(default_factory=list)
    crops: list[dict] = field(default_factory=list)
    observations: list[dict] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)

    def media_by_id(self) -> dict:
        return {m["id"]: m for m in self.media}


# ---------------------------------------------------------------------------------------------- manifiesto
def _stage1_results(data_folder: Path, logs_folder: str) -> dict:
    """Resultado de la Etapa 1 por archivo, leido de los registros (la ultima corrida manda)."""
    out = {}
    d = Path(data_folder) / logs_folder
    if not d.exists():
        return out
    for log in sorted(d.glob("etapa1_*.log")):
        try:
            for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
                m = _LOG_LINE.search(line)
                if m:
                    out[(m["cam"], m["name"].strip())] = m["res"]
        except OSError:
            continue
    return out


def _cache_path(data_folder: Path) -> Path:
    return store.folder(data_folder) / "manifiesto_cache.json"


def build_manifest(data_folder: Path, settings, review_items: list[dict] | None = None,
                   facts=None) -> tuple[list[dict], list[str]]:
    """Todos los archivos originales de la carpeta madre. `facts(path, kind)` devuelve fecha/fuente/duracion
    (se inyecta para pruebas); por defecto usa los metadatos del archivo, con cache por tamaño y fecha."""
    data_folder = Path(data_folder)
    o = settings.output
    state_dirs = {o["detected_videos"]: "con_animales", o["detected_images"]: "con_animales",
                  o["no_animals_videos"]: "sin_animales", o["no_animals_images"]: "sin_animales",
                  # solo personas: para la analítica es un archivo sin fauna, marcado como persona
                  o.get("people_videos", "people_videos"): "sin_animales", o.get("people_images", "people_images"): "sin_animales"}
    people_dirs = {o.get("people_videos", "people_videos"), o.get("people_images", "people_images")}
    results = _stage1_results(data_folder, o.get("logs_folder", "_craix_logs"))
    status = {(i.get("camera"), i.get("name")): i for i in (review_items or [])}
    cache_file = _cache_path(data_folder)
    try:
        cache = json.loads(cache_file.read_text(encoding="utf-8")) if cache_file.exists() else {}
    except (OSError, ValueError):
        cache = {}
    dirty = False
    media, avisos, seen = [], [], {}
    for cam in store.camera_folders(data_folder, set(state_dirs) | {o.get("roi_images"), o.get("rejected_roi")}):
        base = data_folder / cam
        places = [(base, "sin_procesar")] + [(base / n, s) for n, s in state_dirs.items() if (base / n).is_dir()]
        for folder, state in places:
            in_people = folder.name in people_dirs and folder != base
            for f in sorted(p for p in folder.iterdir() if p.is_file()):
                ext = f.suffix.lower()
                if ext not in VIDEO_EXT | IMAGE_EXT:
                    continue
                kind = "video" if ext in VIDEO_EXT else "imagen"
                try:
                    st = f.stat()
                except OSError:
                    continue
                rel = f.relative_to(data_folder).as_posix()
                key = f"{rel}|{st.st_size}|{int(st.st_mtime)}"
                info = cache.get(key)
                if info is None:
                    info = (facts or _facts)(f, kind)
                    cache[key] = info
                    dirty = True
                res = results.get((cam, f.name), "")
                if state == "sin_procesar":
                    result = "sin procesar"
                elif in_people:
                    result = "PERSONA"
                elif not res:
                    result = "ANIMAL" if state == "con_animales" else "sin animales"
                else:
                    result = res
                rv = status.get((cam, f.name)) or {}
                mid = media_id(cam, f.name)
                dup_of = seen.get((cam, _DUP.sub("", f.name).lower(), st.st_size))
                m = {"id": mid, "camara": cam, "archivo": f.name, "tipo": kind, "estado_carpeta": state,
                     "resultado_etapa1": result, "persona": result == "PERSONA", "error": result == "ERROR",
                     "ruta": rel, "tamano": st.st_size, "fecha_camara": info.get("fecha") or "",
                     "fuente_fecha": info.get("fuente") or "", "duracion_s": info.get("duracion"),
                     "revisor_archivo": rv.get("reviewer") or "",
                     "revision": rv.get("status") or ("pendiente" if state != "sin_procesar" else "sin_procesar"),
                     "duplicado_de": dup_of, "legible": bool(info.get("legible", True))}
                if dup_of is None:
                    seen[(cam, _DUP.sub("", f.name).lower(), st.st_size)] = mid
                media.append(m)
    if dirty:
        try:
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            cache_file.write_text(json.dumps(cache), encoding="utf-8")
        except OSError:
            pass
    dups = sum(1 for m in media if m["duplicado_de"])
    if dups:
        avisos.append(f"{dups} archivo(s) parecen copias de otro (mismo nombre base y tamaño): no se cuentan dos veces.")
    return media, avisos


def _facts(path: Path, kind: str) -> dict:
    from ..storage.metadata import capture_timestamp, media_details
    out = {"legible": True}
    try:
        ts, src = capture_timestamp(path, "video" if kind == "video" else "image")
        out["fecha"], out["fuente"] = ts.isoformat(timespec="seconds"), src
    except Exception:
        out["legible"] = False
    if kind == "video":
        d = media_details(path)
        out["duracion"] = _f(d.get("duracion_s"))
        if out["duracion"] is None:
            out["legible"] = False
    return out


# ---------------------------------------------------------------------------------------------- recortes
def read_crops_csv(path: Path) -> list[dict]:
    """Lee identificacion_especies.csv sin modificarlo (solo lectura)."""
    with open(path, "r", encoding="utf-8-sig", newline="") as fh:
        sample = fh.read(4096)
        fh.seek(0)
        delim = ";" if sample.count(";") >= sample.count(",") else ","
        return list(csv.DictReader(fh, delimiter=delim))


def _taxon(row: dict) -> tuple[str, str, str]:
    """(clave, nombre a mostrar, rango DwC). Sin nombre cientifico queda al rango que se alcanzo."""
    sci = (row.get("nombre_cientifico") or "").strip()
    nivel = (row.get("nivel") or "").strip().lower()
    rank = RANKS.get(nivel, nivel or "")
    if sci:
        return sci.lower(), sci, rank
    name = (row.get("nombre_comun") or row.get("prediccion_modelo") or "sin identificar").strip()
    return f"{rank or 'sin_rango'}:{name.lower()}", name, rank


def crops_from_rows(rows: list[dict]) -> list[dict]:
    out = []
    for r in rows:
        cam, video = (r.get("camara") or "").strip(), (r.get("video") or "").strip()
        mid = media_id(cam, video)
        key, name, rank = _taxon(r)
        estado = (r.get("estado") or "").strip()
        out.append({
            "id": crop_id(mid, r.get("animal"), r.get("recorte") or ""), "media_id": mid, "camara": cam,
            "archivo": video, "tipo": "video" if (r.get("tipo") or "video") == "video" else "imagen",
            "ruta": r.get("ruta_video") or "", "recorte": r.get("recorte") or "",
            "animal": _i(r.get("animal")), "cuadro": _i(r.get("cuadro")), "segundo": _f(r.get("segundo")),
            "fecha_camara": r.get("fecha_hora_captura") or "", "fuente_fecha": r.get("fuente_fecha") or "",
            "duracion_s": _f(r.get("duracion_s")), "fps": _f(r.get("fps") or r.get("_fps")),
            "individuos_video": _i(r.get("individuos_video")),
            "conteo_revisado": r.get("_conteo_revisado") if "_conteo_revisado" in r else None,
            "primer_cuadro": _i(r.get("_primer_cuadro")), "ultimo_cuadro": _i(r.get("_ultimo_cuadro")),
            "estado": estado, "verificado": estado in VERIFIED,
            "taxon_clave": key, "taxon": name, "rango": rank, "nivel": (r.get("nivel") or "").strip(),
            "nombre_cientifico": (r.get("nombre_cientifico") or "").strip(),
            "nombre_comun": (r.get("nombre_comun") or "").strip(),
            "clase": r.get("clase") or "", "orden": r.get("orden") or "", "familia": r.get("familia") or "",
            "genero": r.get("genero") or "", "epiteto": r.get("especie") or "",
            "prediccion_modelo": r.get("prediccion_modelo") or "", "puntaje_modelo": _f(r.get("puntaje_modelo")),
            "nivel_modelo": r.get("nivel_modelo") or "", "version_modelo": r.get("version_modelo") or "",
            "revisor": r.get("revisor") or "", "fecha_revision": r.get("fecha_revision") or "",
            "pais": r.get("pais") or "", "marca_camara": r.get("marca_camara") or "",
            "modelo_camara": r.get("modelo_camara") or "",
        })
    return out


# ---------------------------------------------------------------------------------------------- despliegues
def assign_deployment(project: dict, camera: str, naive: dt.datetime | None) -> dict | None:
    """Despliegue del equipo de esa carpeta cuyo intervalo contiene la hora corregida. Si el equipo tiene un
    solo despliegue sin fechas, se usa ese (provisional). Si hay varios y ninguno coincide: None."""
    eq = next((e for e in project["equipos"] if e.get("carpeta") == camera), None)
    if eq is None:
        return None
    deps = [d for d in project["despliegues"] if d.get("equipo_id") == eq["id"]]
    if naive is not None:
        for d in deps:
            ins, ret = parse_local(d.get("instalacion")), parse_local(d.get("retiro"))
            t = naive + dt.timedelta(seconds=float(d.get("offset_reloj_s") or 0))
            # un periodo puede estar abierto por un lado (p. ej. antes de un traslado solo se conoce el retiro)
            if (ins or ret) and (ins is None or t >= ins) and (ret is None or t <= ret):
                return d
    undated = [d for d in deps if not d.get("instalacion")]
    if len(deps) == 1 and undated:
        return deps[0]
    return None


def _when(project: dict, dep: dict | None, camera_time: str, duration):
    """(inicio, fin, zona_ok, hora_corregida_sin_zona). La hora de camara se corrige con el desfase del reloj
    del despliegue y se une a su zona horaria (o a la del proyecto). Sin zona no se adivina."""
    naive = parse_local(camera_time)
    if naive is None:
        return None, None, False, None
    off = float((dep or {}).get("offset_reloj_s") or 0)
    corrected = naive + dt.timedelta(seconds=off)
    tz = (dep or {}).get("zona_horaria") or project["proyecto"].get("zona_horaria")
    aware = localize(corrected, tz)
    start = aware or corrected
    end = start + dt.timedelta(seconds=float(duration or 0))
    return start, end, aware is not None, corrected


def build(data_folder: Path, settings, crop_rows: list[dict], review_items=None, csv_source: Path | None = None,
          facts=None, project: dict | None = None) -> Dataset:
    data_folder = Path(data_folder)
    project = project or store.load(data_folder)
    if csv_source is None:
        with store.editing():
            changed = store.ensure_campaign(data_folder, project)
            changed = store.ensure_equipment(data_folder, project) or changed
            if changed:                                  # se completa lo que haya ahora, no lo que se leyo antes
                project = store.load(data_folder)
                store.ensure_campaign(data_folder, project)
                store.ensure_equipment(data_folder, project)
                project = store.save_found(data_folder, project, "Campaña y cámaras detectadas en la carpeta madre")
    crops = crops_from_rows(crop_rows)
    ds = Dataset(fuente="csv" if csv_source else "carpeta", universo_completo=csv_source is None, project=project,
                 crops=crops)
    if csv_source is None:
        ds.media, av = build_manifest(data_folder, settings, review_items, facts)
        ds.avisos += av
    else:
        ds.avisos.append("Importación de solo lectura de un CSV de recortes: solo se conocen los archivos con "
                         "animales; el universo de archivos (vacíos, personas, errores) y el esfuerzo no se pueden "
                         "deducir de él.")
    by_id = {m["id"]: m for m in ds.media}
    # archivos que solo aparecen en los recortes (p. ej. importacion CSV)
    for c in crops:
        if c["media_id"] not in by_id:
            m = {"id": c["media_id"], "camara": c["camara"], "archivo": c["archivo"], "tipo": c["tipo"],
                 "estado_carpeta": "con_animales", "resultado_etapa1": "ANIMAL", "persona": False, "error": False,
                 "ruta": c["ruta"], "tamano": None, "fecha_camara": c["fecha_camara"],
                 "fuente_fecha": c["fuente_fecha"], "duracion_s": c["duracion_s"], "revision": "desconocida",
                 "duplicado_de": None, "legible": True}
            ds.media.append(m)
            by_id[m["id"]] = m
        else:
            m = by_id[c["media_id"]]
            if not m.get("fecha_camara") and c["fecha_camara"]:
                m["fecha_camara"], m["fuente_fecha"] = c["fecha_camara"], c["fuente_fecha"]
            if m.get("duracion_s") is None and c["duracion_s"] is not None:
                m["duracion_s"] = c["duracion_s"]
    # despliegue, estacion y tiempo corregido de cada archivo
    stations = {s["id"]: s for s in project["estaciones"]}
    for m in ds.media:
        naive = parse_local(m.get("fecha_camara"))
        dep = assign_deployment(project, m["camara"], naive)
        start, end, tz_ok, corrected = _when(project, dep, m.get("fecha_camara"), m.get("duracion_s"))
        m.update({"id_campana": project["proyecto"].get("id"), "despliegue_id": dep["id"] if dep else None,
                  "estacion_id": (dep or {}).get("estacion_id"),
                  "campana_id": (dep or {}).get("campana_id"),
                  "estacion": (stations.get((dep or {}).get("estacion_id")) or {}).get("nombre", ""),
                  "inicio": iso(start), "fin": iso(end), "zona_ok": tz_ok,
                  "fecha_corregida": corrected.isoformat(timespec="seconds") if corrected else "",
                  "fecha_estimada": m.get("fuente_fecha") not in ("metadata", "exif", "manual"),
                  "_inicio": start, "_fin": end})
    ds.observations = observations(ds)
    return ds


def unverified_files(ds: Dataset) -> set[str]:
    """Archivos con animales cuya especie falta por verificar, aunque la deteccion ya este aprobada."""
    known = {c["media_id"] for c in ds.crops}
    return ({c["media_id"] for c in ds.crops if not c["verificado"]} |
            {m["id"] for m in ds.media if m.get("estado_carpeta") == "con_animales" and m["id"] not in known and not m.get("persona")})


def _max_overlap(intervals: list[tuple[int, int]]) -> int | None:
    pts = []
    for a, b in intervals:
        if a is None or b is None:
            return None
        pts += [(a, 1), (b + 1, -1)]
    best = cur = 0
    for _, d in sorted(pts):
        cur += d
        best = max(best, cur)
    return best


def origin(reviewer: str) -> str:
    """Quien decidio: persona, ia o sin_nombre (no consta: nunca se supone que fue una persona)."""
    who = (reviewer or "").strip()
    return "ia" if who.startswith(AI) else "persona" if who else "sin_nombre"


def together(origins) -> str:
    """Lo mismo para varias decisiones juntas, sin importar su orden: persona, persona_e_ia, ia o sin_nombre."""
    s = set(origins)
    if s & {"persona", "persona_e_ia"}:
        return "persona" if s == {"persona"} else "persona_e_ia"
    return "ia" if "ia" in s else "sin_nombre"


def scope(ds: Dataset, filters: dict | None) -> Dataset:
    """Con identificacion = «persona», lo que no confirmo una persona queda como pendiente. Asi no cuenta como deteccion y
    tampoco como ausencia en la matriz (queda NA)."""
    if (filters or {}).get("identificacion") != "persona":
        return ds
    out = replace(ds, crops=[{**c, "verificado": c["verificado"] and origin(c["revisor"]) == "persona"} for c in ds.crops])
    out.observations = observations(out)
    return out


def observations(ds: Dataset) -> list[dict]:
    """Un registro por archivo y taxon, solo con recortes verificados. Si el archivo tiene recortes pendientes
    la observacion queda marcada «revision_incompleta» (la especie confirmada cuenta;
    de las demas no se concluye nada)."""
    media = ds.media_by_id()
    by_file: dict[str, list[dict]] = {}
    for c in ds.crops:
        by_file.setdefault(c["media_id"], []).append(c)
    out = []
    for mid, crops in by_file.items():
        m = media.get(mid) or {}
        verified = [c for c in crops if c["verificado"]]
        pending = len(crops) - len(verified)
        taxa: dict[str, list[dict]] = {}
        for c in verified:
            taxa.setdefault(c["taxon_clave"], []).append(c)
        single = len(taxa) == 1
        for key, cs in taxa.items():
            c0 = cs[0]
            by = together(origin(c["revisor"]) for c in cs)
            signed = [c for c in cs if origin(c["revisor"]) == "persona"] or [c for c in cs if c["revisor"]] or cs
            video_count = next((c["individuos_video"] for c in cs if c["individuos_video"] is not None), None)
            if single and pending == 0 and video_count is not None:
                rev = next((c.get("conteo_revisado") for c in cs if c.get("conteo_revisado") not in (None, "")), None)
                count = video_count
                source = "revisado" if rev is not None else ("csv (sin constancia de revisión)" if ds.fuente == "csv"
                                                             else "modelo")
                why = ""
            else:
                count, source = None, ""
                why = ("Archivo con varias especies: el conteo del archivo no se reparte entre taxones."
                       if not single else "Faltan recortes por verificar en el archivo." if pending else
                       "Sin conteo del archivo.")
            out.append({
                "id": obs_id(mid, key), "media_id": mid, "camara": m.get("camara") or c0["camara"],
                "archivo": m.get("archivo") or c0["archivo"], "tipo": m.get("tipo") or c0["tipo"],
                "despliegue_id": m.get("despliegue_id"), "estacion_id": m.get("estacion_id"),
                "campana_id": m.get("campana_id"), "estacion": m.get("estacion", ""),
                "taxon_clave": key, "taxon": c0["taxon"], "rango": c0["rango"],
                "nombre_cientifico": c0["nombre_cientifico"], "nombre_comun": c0["nombre_comun"],
                "clase": c0["clase"], "orden": c0["orden"], "familia": c0["familia"], "genero": c0["genero"],
                "epiteto": c0["epiteto"],
                "recortes": len(cs), "recorridos": len({c["animal"] for c in cs}),
                "conteo_archivo": video_count, "conteo_taxon": count, "conteo_fuente": source,
                "conteo_motivo": why,
                "recorridos_solapados": _max_overlap([(c["primer_cuadro"], c["ultimo_cuadro"]) for c in cs]),
                "multiespecie": not single, "revision_incompleta": pending > 0,
                "inicio": m.get("inicio", ""), "fin": m.get("fin", ""), "_inicio": m.get("_inicio"),
                "_fin": m.get("_fin"), "zona_ok": m.get("zona_ok", False),
                "fecha_estimada": m.get("fecha_estimada", False),
                "revisor": "; ".join(sorted({c["revisor"] for c in signed if c["revisor"]})),
                "fecha_revision": max(c["fecha_revision"] for c in signed),      # de quien firma, no de otro
                "verificacion": by, "recortes_ia": sum(origin(c["revisor"]) == "ia" for c in cs),
                "decision": "corregido" if any(c["estado"] == "corregido" for c in cs) else "aceptado",
                "pais": c0["pais"], "recortes_ids": [c["id"] for c in cs],
            })
    return out

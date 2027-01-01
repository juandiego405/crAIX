"""
Taxonomia y conservacion, en tres operaciones separadas:
  1. identificacion visual revisada (la hace una persona en «Identificar especies»; aqui no se toca);
  2. resolucion del NOMBRE a un concepto taxonomico de una fuente documentada (GBIF, API v2 de coincidencia de
     especies; por defecto usa la lista que GBIF tenga como predeterminada y se guarda su clave). Una coincidencia
     de nombre no confirma que el animal de la foto sea esa especie;
  3. consulta de evaluaciones externas: UICN (global), lista nacional oficial de Colombia (MADS, Res. 0126 de
     2024, publicada por el SiB) y, aparte, CITES/Species+ (regulacion del comercio, no categoria de amenaza).

Reglas que no se rompen:
  * Coincidencias difusas, homonimos, coincidencias a rango superior o cambios de rango van a una cola de
    ambiguedades; nunca se aceptan solas. Familia o genero no se convierten en especie.
  * «No encontrada en la version consultada» de una lista NO es LC. Un error de red o una fuente sin configurar
    NO es NE ni «no amenazada». No se asigna una categoria de especie a un registro resuelto solo a familia.
  * UICN amenazadas = VU, EN, CR. DD, NE, NT y LC son categorias distintas entre si y distintas de «sin dato».
  * UICN (API v4) exige credencial y sus terminos restringen el uso comercial: el proveedor queda deshabilitado
    hasta configurar una credencial y confirmar una licencia valida (p. ej. IBAT). Sin scraping.
Las consultas solo envian el nombre cientifico; nunca medios ni coordenadas.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import io
import json
import os
import re
import threading
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from ..storage.detections_json import swap
from ..storage.escritor import claim
from . import store

THREATENED = {"VU", "EN", "CR"}
IUCN_CATEGORIES = {"EX": "Extinta", "EW": "Extinta en estado silvestre", "CR": "En peligro crítico",
                   "EN": "En peligro", "VU": "Vulnerable", "NT": "Casi amenazada", "LC": "Preocupación menor",
                   "DD": "Datos insuficientes", "NE": "No evaluada"}
GBIF_MATCH = "https://api.gbif.org/v2/species/match"
GBIF_META = "https://api.gbif.org/v2/species/match/metadata"
MADS_PAGE = "https://ipt.biodiversidad.co/sib/resource?r=especies-amenazadas-mads-2024"
MADS_ARCHIVE = "https://ipt.biodiversidad.co/sib/archive.do?r=especies-amenazadas-mads-2024"
IUCN_BASE = "https://api.iucnredlist.org/api/v4"
SPP_BASE = "https://api.speciesplus.net/api/v1"
TIMEOUT = 20
_lock = threading.Lock()


def _now():
    return dt.datetime.now().isoformat(timespec="seconds")


def _file(data_folder: Path) -> Path:
    return store.folder(data_folder) / "taxonomia_conservacion.json"


def load(data_folder: Path) -> dict:
    p = _file(data_folder)
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    return {"version": 1, "taxones": {}, "cola": [], "consultas": []}


def save(data_folder: Path, data: dict) -> None:
    claim(data_folder)
    with _lock:
        p = _file(data_folder)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        swap(tmp, p)


def _get_json(url: str, headers: dict | None = None):
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "crAIX/0.3",
                                               **(headers or {})})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read().decode("utf-8"))


def canonical(name: str) -> str:
    """Binomio o trinomio sin autoria (para comparar nombres)."""
    words = re.findall(r"[A-Za-z][a-z\-]+", name or "")
    if not words:
        return ""
    out = [words[0].capitalize()] + [w.lower() for w in words[1:3] if w.islower() or w[0].islower()]
    return " ".join(out[:3])


# ------------------------------------------------------------------------------------------- GBIF
def gbif_match(name: str, rank: str, hints: dict, fetch=_get_json, checklist: str | None = None) -> dict:
    """Consulta GBIF v2 y clasifica el resultado: «resuelto», «ambiguo» (a la cola) o «error»."""
    q = {"scientificName": name, "taxonRank": (rank or "").upper(), "kingdom": "Animalia",
         "class": hints.get("clase", ""), "order": hints.get("orden", ""), "family": hints.get("familia", ""),
         "verbose": "true"}
    if checklist:
        q["checklistKey"] = checklist
    url = GBIF_MATCH + "?" + urllib.parse.urlencode({k: v for k, v in q.items() if v})
    base = {"fuente": "GBIF species match v2", "consultado": _now(), "consulta": url, "verbatim": name}
    try:
        r = fetch(url)
    except Exception as exc:
        return {**base, "estado": "error", "error": f"{type(exc).__name__}: {exc}"}
    diag = r.get("diagnostics") or {}
    usage = r.get("usage") or {}
    acc = r.get("acceptedUsage") or {}
    mt = (diag.get("matchType") or "NONE").upper()
    res = {**base, "match": mt, "confianza": diag.get("confidence"), "estado_taxonomico": usage.get("status"),
           "taxonID": usage.get("key"), "nombre": usage.get("name") or usage.get("canonicalName"),
           "canonico": usage.get("canonicalName"), "autoria": usage.get("authorship"),
           "rango": (usage.get("rank") or "").lower(), "sinonimo": bool(r.get("synonym") or acc),
           "aceptado": {"taxonID": acc.get("key"), "nombre": acc.get("name") or acc.get("canonicalName"),
                        "canonico": acc.get("canonicalName"), "rango": (acc.get("rank") or "").lower()} if acc else None,
           "clasificacion": {(c.get("rank") or "").lower(): c.get("name") for c in r.get("classification") or []},
           "alternativas": [{"nombre": a.get("usage", {}).get("name"), "taxonID": a.get("usage", {}).get("key"),
                             "match": (a.get("diagnostics") or {}).get("matchType")}
                            for a in (diag.get("alternatives") or [])][:8],
           "checklistKey": checklist or r.get("checklistKey") or "predeterminada de GBIF"}
    want = (rank or "").lower()
    homonyms = [a for a in res["alternativas"] if a.get("nombre") and canonical(a["nombre"]) == canonical(name)
                and a.get("taxonID") != res["taxonID"]]
    reasons = []
    if mt != "EXACT":
        reasons.append({"FUZZY": "coincidencia difusa", "HIGHERRANK": "solo coincide a rango superior",
                        "NONE": "sin coincidencia"}.get(mt, f"tipo de coincidencia {mt}"))
    if want and res["rango"] and res["rango"] != want:
        reasons.append(f"rango distinto ({res['rango']} en vez de {want})")
    if homonyms:
        reasons.append("posible homónimo")
    res["estado"] = "ambiguo" if reasons else "resuelto"
    res["motivos"] = reasons
    return res


def gbif_metadata(fetch=_get_json) -> dict:
    try:
        return fetch(GBIF_META)
    except Exception as exc:
        return {"error": str(exc)}


# ------------------------------------------------------------------------------------------- lista MADS
def _mads_dir() -> Path:
    from ..config import resolve
    return resolve("config/fuentes/mads")


def parse_dwca_checklist(blob: bytes, source_url: str = "") -> dict:
    """Lee un DwC-A de lista de chequeo (nucleo Taxon + extension Distribution) y devuelve
    {nombre canonico -> {categoria, taxonID, nombre}}. Usa meta.xml para ubicar columnas: no supone posiciones."""
    z = zipfile.ZipFile(io.BytesIO(blob))
    meta = ET.fromstring(z.read("meta.xml"))
    ns = lambda el: el.tag.split("}")[-1]

    def table(el):
        loc = next(x.text for x in el.iter() if ns(x) == "location")
        delim = (el.get("fieldsTerminatedBy") or "\t").encode().decode("unicode_escape")
        skip = int(el.get("ignoreHeaderLines") or 0)
        fields = {int(f.get("index")): f.get("term").rsplit("/", 1)[-1] for f in el.iter() if ns(f) == "field"
                  and f.get("index") is not None}
        idx = next((int(x.get("index")) for x in el if ns(x) in ("id", "coreid")), 0)
        text = z.read(loc).decode("utf-8-sig", errors="replace")
        rows = []
        for line in text.splitlines()[skip:]:
            if not line.strip():
                continue
            cols = line.split(delim)
            rows.append(({fields[i]: cols[i] for i in fields if i < len(cols)}, cols[idx] if idx < len(cols) else ""))
        return rows

    core = next(el for el in meta if ns(el) == "core")
    taxa = {rid: r for r, rid in table(core)}
    status = {}
    for ext in (el for el in meta if ns(el) == "extension"):
        for r, rid in table(ext):
            if r.get("threatStatus"):
                status[rid] = r["threatStatus"].strip()
    for rid, r in taxa.items():
        if rid not in status and r.get("threatStatus"):
            status[rid] = r["threatStatus"].strip()
    if not status:
        raise ValueError("El archivo no tiene un campo threatStatus reconocible: no parece la lista de especies "
                         "amenazadas. No se usó.")
    out = {}
    for rid, r in taxa.items():
        name = canonical(r.get("scientificName", ""))
        if name and rid in status:
            cat = status[rid].upper()
            m = re.search(r"\b(CR|EN|VU)\b", cat)
            out[name.lower()] = {"categoria": m.group(1) if m else status[rid], "taxonID": r.get("taxonID") or rid,
                                 "nombre": r.get("scientificName", "")}
    eml = {}
    if "eml.xml" in z.namelist():
        root = ET.fromstring(z.read("eml.xml"))
        eml = {"packageId": root.get("packageId", ""),
               "pubDate": next((x.text for x in root.iter() if ns(x) == "pubDate"), ""),
               "titulo": next((x.text for x in root.iter() if ns(x) == "title"), "")}
    return {"fuente": "Lista oficial de especies amenazadas de Colombia (MADS)", "norma": "Resolución 0126 de 2024",
            "alcance": "Colombia (nacional)", "url": source_url or MADS_PAGE, "eml": eml,
            "version": (re.search(r"[?&]v=([\d.]+)", source_url or "") or [None, ""])[1] or eml.get("packageId", ""),
            "sha256": hashlib.sha256(blob).hexdigest(), "importado": _now(), "registros": out}


def mads_install(blob: bytes, source_url: str = "") -> dict:
    snap = parse_dwca_checklist(blob, source_url)
    d = _mads_dir()
    d.mkdir(parents=True, exist_ok=True)
    name = f"mads_{snap['sha256'][:10]}.json"
    (d / name).write_text(json.dumps(snap, ensure_ascii=False), encoding="utf-8")
    (d / "vigente.json").write_text(json.dumps({"archivo": name, "instalado": _now()}), encoding="utf-8")
    return {k: v for k, v in snap.items() if k != "registros"} | {"taxones": len(snap["registros"])}


def mads_download(fetch_bytes=None) -> dict:
    """Descarga el DwC-A publicado en el IPT del SiB (solo cuando la persona lo pide)."""
    def _fetch(url):
        req = urllib.request.Request(url, headers={"User-Agent": "crAIX/0.3"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.read(), r.geturl()
    blob, final = (fetch_bytes or _fetch)(MADS_ARCHIVE)
    return mads_install(blob, final)


def mads_current() -> dict | None:
    d = _mads_dir()
    try:
        ptr = json.loads((d / "vigente.json").read_text(encoding="utf-8"))
        return json.loads((d / ptr["archivo"]).read_text(encoding="utf-8"))
    except (OSError, ValueError, KeyError):
        return None


# ------------------------------------------------------------------------------------------- UICN / CITES
def provider_status(settings) -> dict:
    cfg = settings.section("analitica") if hasattr(settings, "section") else {}
    iu = (cfg.get("uicn") or {})
    sp = (cfg.get("species_plus") or {})
    iu_token = os.environ.get(iu.get("variable_token") or "IUCN_API_TOKEN", "")
    sp_token = os.environ.get(sp.get("variable_token") or "SPECIESPLUS_TOKEN", "")
    mads = mads_current()
    return {
        "gbif": {"estado": "disponible", "nota": "Pública (sin credencial). Solo se envía el nombre científico."},
        "mads": {"estado": "instalada" if mads else "no instalada",
                 "version": (mads or {}).get("version"), "importado": (mads or {}).get("importado"),
                 "sha256": (mads or {}).get("sha256"), "url": MADS_PAGE,
                 "nota": "Descárguela desde el IPT del SiB o cargue el DwC-A. Verifique que no haya una norma posterior."},
        "uicn": {"estado": ("configurada" if iu_token and iu.get("licencia_confirmada") else
                            "falta licencia" if iu_token else "no configurada"),
                 "nota": "Requiere credencial de la API v4 y una licencia válida para uso empresarial (p. ej. IBAT). "
                         "Configure la variable de entorno y confirme la licencia en settings.yaml.",
                 "cache_permitida": bool(iu.get("permite_cache"))},
        "species_plus": {"estado": "configurada" if sp_token else "no configurada",
                         "nota": "CITES regula el comercio internacional; no es una categoría de amenaza."},
    }


def iucn_lookup(sci: str, settings, fetch=_get_json) -> dict:
    cfg = (settings.section("analitica") or {}).get("uicn") or {}
    token = os.environ.get(cfg.get("variable_token") or "IUCN_API_TOKEN", "")
    base = {"fuente": "UICN Lista Roja (API v4)", "alcance": "Global", "consultado": _now()}
    if not token or not cfg.get("licencia_confirmada"):
        return {**base, "estado": "fuente no configurada"}
    parts = canonical(sci).split()
    if len(parts) < 2:
        return {**base, "estado": "no aplica", "nota": "Registro no resuelto a especie."}
    url = f"{IUCN_BASE}/taxa/scientific_name?" + urllib.parse.urlencode({"genus_name": parts[0], "species_name": parts[1]})
    try:
        r = fetch(url, {"Authorization": (cfg.get("formato_cabecera") or "{token}").format(token=token)})
    except Exception as exc:
        return {**base, "estado": "error", "error": f"{type(exc).__name__}: {exc}"}
    assessments = r.get("assessments") or []
    glob = [a for a in assessments if any(str(s.get("code")) == "1" for s in a.get("scopes") or [])]
    latest = [a for a in glob if a.get("latest")] or sorted(glob, key=lambda a: str(a.get("year_published")))[-1:]
    if not latest:
        return {**base, "estado": "sin evaluación global", "nota": "No hay evaluación de alcance global."}
    a = latest[0]
    code = a.get("red_list_category_code") or ""
    return {**base, "estado": "vigente", "categoria": code, "categoria_nombre": IUCN_CATEGORIES.get(code, code),
            "id_evaluacion": a.get("assessment_id"), "fecha_publicacion": a.get("year_published"),
            "url": a.get("url"), "amenazada": code in THREATENED}


def species_plus_lookup(sci: str, settings, fetch=_get_json) -> dict:
    cfg = (settings.section("analitica") or {}).get("species_plus") or {}
    token = os.environ.get(cfg.get("variable_token") or "SPECIESPLUS_TOKEN", "")
    base = {"fuente": "Species+ / CITES", "alcance": "Comercio internacional", "consultado": _now()}
    if not token:
        return {**base, "estado": "fuente no configurada"}
    url = f"{SPP_BASE}/taxon_concepts?" + urllib.parse.urlencode({"name": canonical(sci)})
    try:
        r = fetch(url, {"X-Authentication-Token": token})
    except Exception as exc:
        return {**base, "estado": "error", "error": f"{type(exc).__name__}: {exc}"}
    tcs = r.get("taxon_concepts") or []
    if not tcs:
        return {**base, "estado": "no encontrada en la versión consultada"}
    tc = tcs[0]
    return {**base, "estado": "vigente", "apendice": tc.get("cites_listing") or "sin apéndice",
            "id": tc.get("id"), "url": f"https://speciesplus.net/species#/taxon_concepts/{tc.get('id')}/legal"}


def mads_lookup(names: list[str]) -> dict:
    snap = mads_current()
    base = {"fuente": "Lista nacional MADS", "alcance": "Colombia", "consultado": _now()}
    if not snap:
        return {**base, "estado": "fuente no configurada"}
    base.update({"version": snap.get("version"), "url": snap.get("url"), "norma": snap.get("norma"),
                 "sha256": snap.get("sha256")})
    for n in names:
        hit = snap["registros"].get(canonical(n).lower())
        if hit:
            return {**base, "estado": "vigente", "categoria": hit["categoria"], "taxonID": hit["taxonID"],
                    "nombre_en_lista": hit["nombre"], "amenazada": hit["categoria"] in THREATENED}
    return {**base, "estado": "no encontrada en la versión consultada",
            "nota": "No figura en la versión consultada de la lista; esto no equivale a LC."}


# ------------------------------------------------------------------------------------------- orquestacion
def refresh(data_folder: Path, taxa: list[dict], settings, fetch=_get_json, only_changed: bool = True) -> dict:
    """Resuelve nombres (GBIF) y consulta evaluaciones para cada taxon unico. Conserva el historial."""
    data = load(data_folder)
    meta = gbif_metadata(fetch)
    for t in taxa:
        key = t["taxon_clave"]
        rec = data["taxones"].setdefault(key, {"verbatim": t["taxon"], "rango": t["rango"], "historial": []})
        if only_changed and rec.get("verbatim") == t["taxon"] and rec.get("resolucion") and \
                rec["resolucion"].get("estado") in ("resuelto", "decidido"):
            res = rec["resolucion"]
        else:
            res = gbif_match(t["taxon"] if t["nombre_cientifico"] else "", t["rango"],
                             {"clase": t.get("clase"), "orden": t.get("orden"), "familia": t.get("familia")}, fetch) \
                if t["nombre_cientifico"] else {"estado": "no aplica", "nota": "Sin nombre científico."}
            res["metadata_lista"] = meta if isinstance(meta, dict) else {}
            if rec.get("resolucion"):
                rec["historial"].append(rec["resolucion"])
            rec["resolucion"] = res
            rec["verbatim"] = t["taxon"]
        if res.get("estado") == "ambiguo" and key not in data["cola"]:
            data["cola"].append(key)
        if res.get("estado") == "resuelto" and key in data["cola"]:
            data["cola"].remove(key)
        is_species = t["rango"] in ("species", "subspecies")
        accepted = ((res.get("aceptado") or {}).get("canonico") or res.get("canonico")) if res.get("estado") in (
            "resuelto", "decidido") else None
        names = [n for n in (accepted, t["taxon"]) if n]
        evals = []
        if is_species and t["nombre_cientifico"]:
            evals.append(iucn_lookup(accepted or t["taxon"], settings, fetch))
            evals.append(mads_lookup(names))
            evals.append(species_plus_lookup(accepted or t["taxon"], settings, fetch))
        else:
            evals.append({"fuente": "todas", "estado": "no aplica",
                          "nota": "Registro resuelto solo a un rango superior: no se le asigna categoría de especie."})
        iu_cfg = (settings.section("analitica") or {}).get("uicn") or {}
        stored = [e for e in evals if not (e["fuente"].startswith("UICN") and not iu_cfg.get("permite_cache"))]
        if rec.get("evaluaciones"):
            rec["historial"].append({"evaluaciones": rec["evaluaciones"], "reemplazado": _now()})
        rec["evaluaciones"] = stored
        rec["evaluaciones_sesion"] = evals
        rec["actualizado"] = _now()
    data["consultas"].append({"fecha": _now(), "taxones": len(taxa), "gbif_meta": meta})
    data["consultas"] = data["consultas"][-50:]
    save(data_folder, data)
    return data


def decide(data_folder: Path, key: str, choice: dict, author: str) -> dict:
    """Una persona resuelve una ambiguedad: acepta una alternativa o deja el taxon sin resolver."""
    data = load(data_folder)
    rec = data["taxones"].get(key)
    if not rec:
        raise ValueError("Taxón desconocido.")
    if rec.get("resolucion"):
        rec["historial"].append(rec["resolucion"])
    rec["resolucion"] = {**(rec.get("resolucion") or {}), **choice, "estado": choice.get("estado", "decidido"),
                         "decidido_por": author, "fecha_decision": _now()}
    if key in data["cola"]:
        data["cola"].remove(key)
    save(data_folder, data)
    return rec


def cache_state(rec: dict, max_days: int = 30, now: dt.datetime | None = None) -> str:
    """vigente / caché desactualizada / versión cambió / pendiente (nunca se consultó)."""
    if not rec or not rec.get("actualizado"):
        return "pendiente"
    snap = mads_current()
    for e in rec.get("evaluaciones") or []:
        if e.get("fuente") == "Lista nacional MADS" and snap and e.get("version") and e["version"] != snap.get("version"):
            return "versión cambió"
    age = ((now or dt.datetime.now()) - dt.datetime.fromisoformat(rec["actualizado"])).days
    return "caché desactualizada" if age > max_days else "vigente"


def conservation_summary(data: dict, observations: list[dict], episodes: list[dict], max_days: int = 30) -> dict:
    """Especies confirmadas por categoria y fuente; eventos y estaciones con especies amenazadas."""
    rows, threatened = [], set()
    obs_by = {}
    for o in observations:
        obs_by.setdefault(o["taxon_clave"], []).append(o)
    for key, os_ in obs_by.items():
        rec = data["taxones"].get(key) or {}
        evals = rec.get("evaluaciones_sesion") or rec.get("evaluaciones") or []
        r = {"taxon_clave": key, "taxon": os_[0]["taxon"], "rango": os_[0]["rango"],
             "resolucion": (rec.get("resolucion") or {}).get("estado", "sin consultar"),
             "nombre_aceptado": ((rec.get("resolucion") or {}).get("aceptado") or {}).get("nombre")
             or (rec.get("resolucion") or {}).get("nombre"),
             "evaluaciones": evals or [{"fuente": "todas", "estado": "sin consultar"}],
             "estado_cache": cache_state(rec, max_days)}
        if any(e.get("amenazada") for e in evals):
            threatened.add(key)
        rows.append(r)
    ev = [e for e in episodes if e["taxon_clave"] in threatened]
    return {"especies": sorted(rows, key=lambda r: r["taxon"]), "amenazadas": sorted(threatened),
            "eventos_amenazadas": len(ev), "estaciones_amenazadas": sorted({e.get("estacion_id") or e["camaras"][0]
                                                                          for e in ev}),
            "ids_eventos_amenazadas": [e["id"] for e in ev],
            "pendientes_identificacion": sum(1 for o in observations if o["rango"] not in ("species", "subspecies")),
            "cola": data.get("cola", [])}

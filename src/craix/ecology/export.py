"""
Exportacion de datos: SiB Colombia (plantillas Darwin Core), Darwin Core Archive y Camtrap DP.

Definiciones (auditables, guardadas en el perfil de cada exportacion):
  * Evento de muestreo (dwc:eventID) = un DESPLIEGUE (equipo en una estacion durante un intervalo). Su padre
    (parentEventID) es la campaña. El episodio analitico de 30 min NO se convierte en eventID.
  * Ocurrencia, perfil «agregado» (por defecto) = un taxon en un episodio independiente; individualCount = maximo
    simultaneo revisado por taxon (si no se puede deducir queda vacio y se avisa). Perfil «por archivo» = un taxon
    en un archivo; ese grano se declara y NO se presenta como evento independiente.
  * basisOfRecord = MachineObservation (captura por camara) aunque la identificacion sea humana.
  * Las rutas locales (C:\\...) nunca van como associatedMedia: el manifiesto de medios queda en un archivo local.
Las plantillas oficiales del SiB se cargan desde el archivo descargado del portal: crAIX lee sus hojas y
encabezados reales y solo llena las columnas que existen en ella. Sin plantilla, el resultado es un BORRADOR con
terminos Darwin Core estandar. La validacion local nunca equivale a la aceptacion oficial del SiB.
"""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import io
import json
import re
import shutil
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

from .. import __version__
from ..storage.tables import to_csv, to_xlsx_book
from . import dataset as D
from . import store

DWC = "http://rs.tdwg.org/dwc/terms/"
DCT = "http://purl.org/dc/terms/"
CAMTRAP_VERSION = "1.0.2"
CAMTRAP_BASE = f"https://raw.githubusercontent.com/tdwg/camtrap-dp/{CAMTRAP_VERSION}"
COUNTRY = {"COL": ("CO", "Colombia"), "CO": ("CO", "Colombia")}

OCC_TERMS = ["occurrenceID", "eventID", "basisOfRecord", "type", "institutionCode", "institutionID", "rightsHolder",
             "language", "occurrenceStatus", "eventDate", "eventTime",
             "scientificName", "verbatimIdentification", "taxonRank", "kingdom", "phylum", "class", "order", "family",
             "genus", "specificEpithet", "vernacularName", "individualCount", "identifiedBy", "dateIdentified",
             "identificationVerificationStatus", "identificationRemarks", "recordedBy", "samplingProtocol",
             "country", "countryCode", "stateProvince", "county", "locality", "locationID", "decimalLatitude",
             "decimalLongitude", "geodeticDatum", "coordinateUncertaintyInMeters", "dataGeneralizations",
             "informationWithheld", "occurrenceRemarks", "taxonID"]
EVENT_TERMS = ["eventID", "parentEventID", "eventDate", "samplingProtocol", "sampleSizeValue", "sampleSizeUnit",
               "samplingEffort", "habitat", "locationID", "country", "countryCode", "stateProvince", "county",
               "locality", "decimalLatitude", "decimalLongitude", "geodeticDatum", "coordinateUncertaintyInMeters",
               "eventRemarks"]
# Obligatorios segun GBIF para conjuntos de datos de ocurrencias y de eventos de muestreo. Los terminos muy
# recomendados son advertencias (no bloquean). Los obligatorios propios de cada plantilla del SiB se confirman en
# la plantilla oficial cargada (sus encabezados reales).
REQUIRED_OCC = ["occurrenceID", "basisOfRecord", "scientificName", "eventDate"]
# Obligatorios de la plantilla de registros biológicos del SiB (v4.1, columna «Eventos de muestreo»)
REQUIRED_SIB_OCC = REQUIRED_OCC + ["type", "institutionCode", "institutionID", "country", "taxonRank", "eventID"]
RECOMMENDED_OCC = ["countryCode", "taxonRank", "kingdom", "decimalLatitude", "decimalLongitude", "geodeticDatum",
                   "coordinateUncertaintyInMeters", "individualCount", "recordedBy"]
REQUIRED_EVENT = ["eventID", "eventDate", "samplingProtocol", "sampleSizeValue", "sampleSizeUnit"]
RECOMMENDED_EVENT = ["countryCode", "decimalLatitude", "decimalLongitude", "geodeticDatum"]
# a que dato del proyecto corresponde cada termino faltante (para la revision previa)
FIX = {"eventDate": ("zona", "Zona horaria y fecha de captura"), "eventTime": ("zona", "Zona horaria y fecha de captura"),
       "recordedBy": ("proyecto", "Responsables de campo del proyecto"),
       "samplingProtocol": ("proyecto", "Metodología o protocolo de muestreo"),
       "decimalLatitude": ("ubicacion", "Ubicación de las estaciones"), "decimalLongitude": ("ubicacion", "Ubicación de las estaciones"),
       "geodeticDatum": ("ubicacion", "Ubicación de las estaciones"),
       "coordinateUncertaintyInMeters": ("ubicacion", "Incertidumbre de las coordenadas"),
       "countryCode": ("proyecto", "País del proyecto"), "kingdom": ("taxonomia", "Reino (se completa al consultar nombres)"),
       "individualCount": ("conteo", "Conteo por especie en archivos con varias especies"),
       "taxonRank": ("taxonomia", "Rango taxonómico"), "scientificName": ("taxonomia", "Nombre científico"),
       "sampleSizeValue": ("despliegues", "Fechas de instalación y retiro de los despliegues"),
       "sampleSizeUnit": ("despliegues", "Fechas de instalación y retiro de los despliegues"),
       "eventID": ("despliegues", "Despliegues"), "occurrenceID": ("interno", "Identificador"),
       "basisOfRecord": ("interno", "Base del registro"),
       "institutionCode": ("proyecto", "Institución y su sigla"),
       "institutionID": ("proyecto", "NIT de la institución"),
       "country": ("proyecto", "País del proyecto"), "type": ("interno", "Tipo de evidencia (foto o video)")}
# Clases de vertebrados que identifica SpeciesNet: su reino y filo son fijos (no dependen de una consulta).
VERTEBRATE_CLASSES = {"mammalia", "aves", "reptilia", "amphibia", "actinopterygii", "chondrichthyes", "squamata",
                      "testudines", "crocodylia"}


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:].lower() if s else ""


def _station_geo(project: dict, station_id: str | None, when: dt.datetime | None = None) -> dict | None:
    best = None
    for g in project.get("georreferencias", []):
        if g.get("estacion_id") != station_id or g.get("estado") != "confirmada":
            continue
        a, b = g.get("vigente_desde"), g.get("vigente_hasta")
        if when is not None:
            w = when.replace(tzinfo=None).isoformat()
            if (a and w < a) or (b and w > b):
                continue
        if best is None or (g.get("vigente_desde") or "") >= (best.get("vigente_desde") or ""):
            best = g
    return best


def _location(project: dict, station_id, when, generalize: float | None) -> dict:
    st = next((s for s in project["estaciones"] if s["id"] == station_id), {}) if station_id else {}
    g = _station_geo(project, station_id, when)
    cc, country = COUNTRY.get((project["proyecto"].get("pais") or "CO").upper(), (project["proyecto"].get("pais"), ""))
    out = {"locationID": station_id or "", "country": country, "countryCode": cc,
           "stateProvince": st.get("departamento", ""), "county": st.get("municipio", ""),
           "locality": st.get("localidad", "") or st.get("nombre", "")}
    if g:
        lat, lon = float(g["lat"]), float(g["lon"])
        unc = g.get("incertidumbre_m")
        if generalize:
            lat, lon = round(lat / generalize) * generalize, round(lon / generalize) * generalize
            out["dataGeneralizations"] = f"Coordenadas redondeadas a {generalize} grados para publicación."
            out["informationWithheld"] = "Coordenadas exactas disponibles a solicitud del publicador."
            unc = None
        out.update({"decimalLatitude": round(lat, 6), "decimalLongitude": round(lon, 6), "geodeticDatum": "WGS84",
                    "coordinateUncertaintyInMeters": unc if unc not in (None, "") else ""})
    return out


def _taxon_fields(o: dict, tax: dict) -> dict:
    rec = (tax.get("taxones") or {}).get(o["taxon_clave"]) or {}
    res = rec.get("resolucion") or {}
    ok = res.get("estado") in ("resuelto", "decidido")
    acc = (res.get("aceptado") or {}) if ok else {}
    cls = res.get("clasificacion") or {} if ok else {}
    rank = o["rango"]
    higher = {"genus": o.get("genero"), "family": o.get("familia"), "order": o.get("orden"),
              "class": o.get("clase")}.get(rank)
    name = acc.get("nombre") or (res.get("nombre") if ok else None) or o["nombre_cientifico"] or _cap(higher or "") \
        or o["taxon"]
    return {"scientificName": name,
            "verbatimIdentification": o["nombre_cientifico"] or o["taxon"],
            "taxonRank": rank,
            "kingdom": cls.get("kingdom") or ("Animalia" if (o.get("clase") or "").lower() in VERTEBRATE_CLASSES else ""),
            "phylum": cls.get("phylum") or ("Chordata" if (o.get("clase") or "").lower() in VERTEBRATE_CLASSES else ""),
            "class": _cap(o.get("clase", "")), "order": _cap(o.get("orden", "")), "family": _cap(o.get("familia", "")),
            "genus": _cap(o.get("genero", "")),
            "specificEpithet": (o.get("epiteto") or "").lower() if rank in ("species", "subspecies") else "",
            "vernacularName": o.get("nombre_comun", ""),
            "taxonID": str(acc.get("taxonID") or res.get("taxonID") or "") if ok else ""}


def occurrences(analysis_ds, observations, episodes, project, tax, grain="agregado", generalize=None) -> list[dict]:
    obs_by = {o["id"]: o for o in observations}
    rows = []
    who = "; ".join(project["proyecto"].get("responsables_campo") or [])
    camp = {c["id"]: c for c in project.get("campanas", [])}
    units = episodes if grain == "agregado" else observations
    pr = project["proyecto"]
    inst = (pr.get("institucion") or "").strip()
    sigla = (pr.get("sigla_institucion") or "").strip()
    owner = {"institutionCode": f"{inst} ({sigla})" if inst and sigla else inst,
             "institutionID": pr.get("nit_institucion") or "", "rightsHolder": inst, "language": "es"}
    media_type = {m["id"]: m.get("tipo") for m in analysis_ds.media} if analysis_ds is not None else {}
    for u in units:
        members = [obs_by[i] for i in u["miembros"]] if grain == "agregado" else [u]
        o = members[0]
        ver = D.together(m["verificacion"] for m in members)
        signed = [m for m in members if m["verificacion"] in ("persona", "persona_e_ia")] or members
        start = u["_inicio"]
        tz_ok = start is not None and start.tzinfo is not None
        dep = (u.get("despliegues") or [o.get("despliegue_id")])[0]
        count = u.get("grupo_max_revisado") if grain == "agregado" else o.get("conteo_taxon")
        cmp_ = camp.get(o.get("campana_id")) or {}
        r = {"occurrenceID": f"urn:craix:{project['proyecto']['id']}:{u['id']}",
             "eventID": dep or "", "basisOfRecord": "MachineObservation",
             # tipo de evidencia: video si alguno de los archivos del encuentro es video (vocabulario del SiB)
             "type": "MovingImage" if any(media_type.get(m["media_id"]) == "video" for m in members) else "StillImage",
             **owner, "occurrenceStatus": "present",
             "eventDate": start.isoformat(timespec="seconds") if tz_ok else "",
             "eventTime": start.strftime("%H:%M:%S%z") if tz_ok else "",
             **_taxon_fields(o, tax),
             "individualCount": count if count is not None else "",
             "identifiedBy": "; ".join(sorted({n for m in signed for n in (m.get("revisor") or "").split("; ") if n})),
             "dateIdentified": max((m.get("fecha_revision") or "") for m in signed).replace(" ", "T"),
             "identificationVerificationStatus": VERIFIED_BY[ver],
             "identificationRemarks": f"Propuesta automática SpeciesNet, {REMARK[ver]} (" +
                                      ", ".join(sorted({m["decision"] for m in members})) + ").",
             "_ver": ver,
             "recordedBy": who, "samplingProtocol": cmp_.get("protocolo") or project["proyecto"].get("metodologia") or "",
             **_location(project, o.get("estacion_id"), start, generalize),
             "occurrenceRemarks": (f"Grano: {'episodio independiente' if grain == 'agregado' else 'archivo'}; "
                                   f"archivos={len(members)}; recortes={sum(m['recortes'] for m in members)}; "
                                   f"recorridos={sum(m['recorridos'] for m in members)}."),
             "_media": [m["media_id"] for m in members], "_obs": [m["id"] for m in members]}
        rows.append(r)
    return rows


def events(project: dict, eff_summary: dict, generalize=None) -> list[dict]:
    from .timeutil import localize, parse_local
    rows = []
    for c in project.get("campanas", []):
        rows.append({"eventID": c["id"], "parentEventID": "",
                     "eventDate": "/".join(x for x in (c.get("inicio") or "", c.get("fin") or "") if x),
                     "samplingProtocol": c.get("protocolo") or project["proyecto"].get("metodologia") or "",
                     "sampleSizeValue": "", "sampleSizeUnit": "", "samplingEffort": "",
                     "eventRemarks": f"Campaña {c.get('nombre', '')}", "countryCode": "CO", "country": "Colombia"})
    hours = eff_summary.get("horas_despliegue") or {}
    for d in project["despliegues"]:
        if d["id"] not in hours:
            continue
        tz = d.get("zona_horaria") or project["proyecto"].get("zona_horaria")
        a = localize(parse_local(d.get("instalacion")), tz)
        b = localize(parse_local(d.get("retiro")), tz)
        days = round(hours[d["id"]] / 24, 3)
        eq = next((e for e in project["equipos"] if e["id"] == d.get("equipo_id")), {})
        cmp_ = next((c for c in project.get("campanas", []) if c["id"] == d.get("campana_id")), {})
        rows.append({"eventID": d["id"], "parentEventID": d.get("campana_id") or "",
                     "eventDate": f"{a.isoformat(timespec='seconds')}/{b.isoformat(timespec='seconds')}" if a and b else "",
                     "samplingProtocol": cmp_.get("protocolo") or project["proyecto"].get("metodologia") or "",
                     "sampleSizeValue": days, "sampleSizeUnit": "días-cámara",
                     "samplingEffort": f"{days} días-cámara efectivos (sin fallas registradas)",
                     "habitat": d.get("habitat", ""),
                     **_location(project, d.get("estacion_id"), a, generalize),
                     "eventRemarks": "; ".join(x for x in (f"cámara {eq.get('nombre', '')} {eq.get('marca', '')} {eq.get('modelo', '')}".strip(),
                                                           f"altura {d['altura_m']} m" if d.get("altura_m") else "",
                                                           f"cebo: {'sí' if d.get('cebo') else 'no'}" if d.get("cebo") is not None else "",
                                                           d.get("observaciones", "")) if x)})
    return rows


def validate(rows: list[dict], required: list[str], key: str, kind: str) -> dict:
    """Bloqueantes = obligatorios GBIF del tipo de dato; advertencias = muy recomendados y rango superior."""
    recommended = RECOMMENDED_OCC if kind == "occ" else RECOMMENDED_EVENT
    errors, warnings, seen = [], [], set()
    for i, r in enumerate(rows, 1):
        rid = r.get(key) or f"fila {i}"
        miss = [t for t in required if r.get(t) in (None, "")]
        if miss:
            errors.append({"registro": rid, "faltan": miss})
        if r.get(key) in seen:
            errors.append({"registro": rid, "faltan": [f"{key} duplicado"]})
        seen.add(r.get(key))
        w = [t for t in recommended if r.get(t) in (None, "")]
        if kind == "occ" and r.get("taxonRank") not in ("species", "subspecies"):
            w.append("taxonRank superior a especie")
        if w:
            warnings.append({"registro": rid, "avisos": w})
    return {"errores": errors, "advertencias": warnings, "filas": len(rows),
            "estado": "borrador con errores" if errors else "validado localmente (obligatorios GBIF)"}


def fix_groups(validation: dict) -> list[dict]:
    """Agrupa los faltantes por el dato del proyecto que los resuelve (para la revision previa)."""
    groups: dict[str, dict] = {}
    for kind, lst in (("bloqueante", validation["errores"]), ("advertencia", validation["advertencias"])):
        for e in lst:
            for t in e.get("faltan") or e.get("avisos") or []:
                term = t.split(" ")[0]
                key, label = FIX.get(term, ("otro", term))
                g = groups.setdefault(key + label, {"accion": key, "dato": label, "terminos": set(), "registros": set(),
                                                    "nivel": kind})
                g["terminos"].add(term)
                g["registros"].add(e["registro"])
                if kind == "bloqueante":
                    g["nivel"] = "bloqueante"
    out = [{**g, "terminos": sorted(g["terminos"]), "registros": len(g["registros"])} for g in groups.values()]
    return sorted(out, key=lambda g: (g["nivel"] != "bloqueante", -g["registros"]))


# ------------------------------------------------------------------------------------- plantilla oficial
def _xlsx_strings(z) -> list[str]:
    if "xl/sharedStrings.xml" not in z.namelist():
        return []
    root = ET.fromstring(z.read("xl/sharedStrings.xml"))
    out = []
    for si in root:
        out.append("".join(t.text or "" for t in si.iter() if t.tag.endswith("}t")))
    return out


def read_template(blob: bytes, filename: str) -> dict:
    """Hojas y encabezados reales de una plantilla .xlsx del SiB: en cada hoja busca la fila (de las primeras 15)
    con mas terminos Darwin Core y guarda columna -> termino."""
    known = set(OCC_TERMS + EVENT_TERMS + ["type", "modified", "language", "license", "rightsHolder",
                                            "institutionCode", "collectionCode", "datasetName", "catalogNumber",
                                            "occurrenceRemarks", "organismQuantity", "organismQuantityType",
                                            "sex", "lifeStage", "behavior", "associatedMedia", "municipality",
                                            "verbatimElevation", "minimumElevationInMeters", "parentEventID",
                                            "samplingEffort", "eventTime", "year", "month", "day",
                                            "higherGeography", "continent", "taxonRemarks", "scientificNameAuthorship"])
    z = zipfile.ZipFile(io.BytesIO(blob))
    strings = _xlsx_strings(z)
    wb = ET.fromstring(z.read("xl/workbook.xml"))
    rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
    target = {r.get("Id"): r.get("Target") for r in rels}
    sheets = {}
    for sh in wb.iter():
        if not sh.tag.endswith("}sheet"):
            continue
        rid = sh.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
        path = "xl/" + target[rid].lstrip("/").replace("xl/", "")
        root = ET.fromstring(z.read(path))
        best = (0, None, {})
        for row in root.iter():
            if not row.tag.endswith("}row"):
                continue
            n = int(row.get("r") or 0)
            if n > 15:
                break
            cells = {}
            for c in row:
                v = c.find("{*}v")
                text = ""
                if c.get("t") == "s" and v is not None:
                    text = strings[int(v.text)]
                elif c.get("t") == "inlineStr":
                    text = "".join(t.text or "" for t in c.iter() if t.tag.endswith("}t"))
                elif v is not None:
                    text = v.text or ""
                col = re.match(r"[A-Z]+", c.get("r") or "")
                if col:
                    cells[col.group(0)] = text.strip()
            hits = sum(1 for t in cells.values() if t in known)
            if hits > best[0]:
                best = (hits, n, cells)
        if best[0] >= 3:
            sheets[sh.get("name")] = {"fila_encabezado": best[1],
                                      "columnas": {k: v for k, v in best[2].items() if v}}
    if not sheets:
        raise ValueError("No se encontró ninguna hoja con encabezados Darwin Core: ¿es una plantilla del SiB?")
    return {"archivo": filename, "sha256": hashlib.sha256(blob).hexdigest(), "cargada": dt.datetime.now()
            .isoformat(timespec="seconds"), "hojas": sheets}


def _templates_dir() -> Path:
    from ..config import resolve
    return resolve("config/plantillas_sib")


def install_template(blob: bytes, filename: str, kind: str) -> dict:
    prof = read_template(blob, filename)
    prof["tipo"] = kind
    d = _templates_dir()
    d.mkdir(parents=True, exist_ok=True)
    stem = f"{kind}_{prof['sha256'][:10]}"
    (d / f"{stem}.xlsx").write_bytes(blob)
    (d / f"{stem}.json").write_text(json.dumps(prof, ensure_ascii=False, indent=1), encoding="utf-8")
    return prof


def templates() -> dict:
    d = _templates_dir()
    out = {}
    if d.exists():
        for j in sorted(d.glob("*.json")):
            p = json.loads(j.read_text(encoding="utf-8"))
            out[p["tipo"]] = {**p, "_xlsx": str(j.with_suffix(".xlsx"))}     # la ultima cargada de cada tipo manda
    return out


def fill_template(prof: dict, sheet_rows: dict[str, list[dict]]) -> tuple[bytes, str]:
    """Llena la plantilla oficial conservando su formato (openpyxl). Sin openpyxl: libro con los mismos
    encabezados y orden, rotulado como copia (no la plantilla original)."""
    try:
        import openpyxl
    except ImportError:
        openpyxl = None
    if openpyxl is not None:
        wb = openpyxl.load_workbook(prof["_xlsx"])
        for name, rows in sheet_rows.items():
            info = prof["hojas"][name]
            ws = wb[name]
            start = info["fila_encabezado"] + 1
            for i, r in enumerate(rows):
                for col, term in info["columnas"].items():
                    if term in r and r[term] not in (None, ""):
                        ws[f"{col}{start + i}"] = r[term]
        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue(), "plantilla oficial diligenciada"
    sheets = []
    for name, rows in sheet_rows.items():
        cols = list(prof["hojas"][name]["columnas"].values())
        sheets.append((name, cols, [[r.get(c, "") for c in cols] for r in rows]))
    sheets.append(("LEAME", ["aviso"], [["Copia con los encabezados de la plantilla oficial (falta openpyxl para "
                                         "llenar el archivo original con su formato). Pegue estos datos en la plantilla."]]))
    return to_xlsx_book(sheets), "copia con encabezados oficiales (falta openpyxl)"


def match_sheet(prof: dict, kind: str) -> str | None:
    """Hoja de la plantilla que corresponde a ocurrencias o a eventos, por sus terminos."""
    want = "occurrenceID" if kind == "occ" else "eventID"
    other = "occurrenceID" if kind == "event" else None
    for name, info in prof["hojas"].items():
        terms = set(info["columnas"].values())
        if want in terms and (other is None or other not in terms):
            return name
    for name, info in prof["hojas"].items():
        if want in set(info["columnas"].values()):
            return name
    return None


# ------------------------------------------------------------------------------------- DwC-A
def _meta_xml(core: str, core_terms: list[str], ext: str | None, ext_terms: list[str] | None) -> str:
    def block(tag, row_type, loc, terms, id_tag):
        fields = "".join(f'<field index="{i}" term="{DWC}{t}"/>' for i, t in enumerate(terms) if i > 0)
        return (f'<{tag} encoding="UTF-8" fieldsTerminatedBy="\\t" linesTerminatedBy="\\n" fieldsEnclosedBy="" '
                f'ignoreHeaderLines="1" rowType="{row_type}"><files><location>{loc}</location></files>'
                f'<{id_tag} index="0"/>{fields}</{tag}>')
    rt = {"event": DWC + "Event", "occurrence": DWC + "Occurrence"}
    x = '<?xml version="1.0" encoding="UTF-8"?><archive xmlns="http://rs.tdwg.org/dwc/text/" metadata="eml.xml">'
    x += block("core", rt[core], f"{core}.txt", core_terms, "id")
    if ext:
        x += block("extension", rt[ext], f"{ext}.txt", ext_terms, "coreid")
    return x + "</archive>"


def _tsv(terms: list[str], rows: list[dict], id_term: str | None = None) -> str:
    def clean(v):
        return re.sub(r"[\t\r\n]+", " ", "" if v is None else str(v))
    head = terms
    lines = ["\t".join(head)]
    for r in rows:
        lines.append("\t".join(clean(r.get(t)) for t in terms))
    return "\n".join(lines) + "\n"


def eml_xml(project: dict, meta: dict, temporal: tuple, coverage_note: str) -> str:
    p = project["proyecto"]
    pid = p["id"]
    creators = "".join(f"<creator><individualName><surName>{escape(n)}</surName></individualName></creator>"
                       for n in (p.get("responsables_campo") or [])) or \
        f"<creator><organizationName>{escape(p.get('institucion') or 'Sin institución')}</organizationName></creator>"
    return ('<?xml version="1.0" encoding="UTF-8"?>'
            '<eml:eml xmlns:eml="https://eml.ecoinformatics.org/eml-2.2.0" '
            f'packageId="{escape(pid)}/{meta["version_datos"]}" system="crAIX" scope="system" xml:lang="spa">'
            f'<dataset><title xml:lang="spa">{escape(p.get("nombre") or "Fototrampeo crAIX")}</title>{creators}'
            f'<pubDate>{dt.date.today().isoformat()}</pubDate><language>spa</language>'
            f'<abstract><para>{escape(p.get("descripcion") or "Registros de fototrampeo procesados con crAIX.")}</para>'
            f'<para>{escape(coverage_note)}</para></abstract>'
            f'<intellectualRights><para>{escape(p.get("licencia") or "Licencia pendiente de definir")}</para></intellectualRights>'
            f'<coverage><temporalCoverage><rangeOfDates><beginDate><calendarDate>{temporal[0]}</calendarDate></beginDate>'
            f'<endDate><calendarDate>{temporal[1]}</calendarDate></endDate></rangeOfDates></temporalCoverage></coverage>'
            f'<methods><methodStep><description><para>{escape(p.get("metodologia") or "Metodología pendiente")}</para>'
            f'<para>Software: crAIX {__version__}. Política de episodios: {escape(json.dumps(meta["politica"], ensure_ascii=False))}</para>'
            '</description></methodStep></methods>'
            f'<contact><organizationName>{escape(p.get("institucion") or "Sin institución")}</organizationName></contact>'
            '</dataset></eml:eml>')


def build_dwca(event_rows, occ_rows, project, meta) -> bytes:
    has_events = bool(event_rows)
    occ_terms = ["id"] + [t for t in OCC_TERMS]
    ev_terms = ["id"] + EVENT_TERMS
    for r in occ_rows:
        r["id"] = r["eventID"] if has_events else r["occurrenceID"]
    for r in event_rows:
        r["id"] = r["eventID"]
    buf = io.BytesIO()
    dates = sorted(r["eventDate"][:10] for r in occ_rows if r.get("eventDate")) or [dt.date.today().isoformat()]
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        if has_events:
            z.writestr("meta.xml", _meta_xml("event", ev_terms, "occurrence", occ_terms))
            z.writestr("event.txt", _tsv(ev_terms, event_rows))
        else:
            z.writestr("meta.xml", _meta_xml("occurrence", occ_terms, None, None))
        z.writestr("occurrence.txt", _tsv(occ_terms, occ_rows))
        z.writestr("eml.xml", eml_xml(project, meta, (dates[0], dates[-1]), meta.get("nota", "")))
    return buf.getvalue()


def verify_dwca(blob: bytes) -> dict:
    """Reabre el archivo: meta.xml bien formado, cada fila con el numero de columnas declarado, ids unicos en el
    nucleo y cada coreid de la extension presente en el nucleo. Es una verificacion estructural local, no el
    validador oficial de GBIF/SiB."""
    z = zipfile.ZipFile(io.BytesIO(blob))
    problems = []
    meta = ET.fromstring(z.read("meta.xml"))
    ET.fromstring(z.read("eml.xml"))
    ids = None
    for el in meta:
        tag = el.tag.split("}")[-1]
        loc = next(x.text for x in el.iter() if x.tag.endswith("location"))
        n = len([f for f in el.iter() if f.tag.endswith("field")]) + 1
        lines = z.read(loc).decode("utf-8").rstrip("\n").split("\n")
        header, body = lines[0].split("\t"), [l.split("\t") for l in lines[1:]]
        if len(header) != n:
            problems.append(f"{loc}: el encabezado tiene {len(header)} columnas y meta.xml declara {n}.")
        bad = [i for i, r in enumerate(body, 2) if len(r) != len(header)]
        if bad:
            problems.append(f"{loc}: filas con columnas de más o de menos: {bad[:5]}")
        col0 = [r[0] for r in body]
        if tag == "core":
            if len(set(col0)) != len(col0):
                problems.append(f"{loc}: ids repetidos en el núcleo.")
            ids = set(col0)
        elif ids is not None:
            missing = sorted(set(col0) - ids)
            if missing:
                problems.append(f"{loc}: {len(missing)} coreid sin registro en el núcleo.")
    return {"ok": not problems, "problemas": problems,
            "validador": "verificación estructural local de crAIX (no es el validador oficial de GBIF/SiB)"}


# ------------------------------------------------------------------------------------- Camtrap DP
# Camtrap DP solo admite human o machine. Si una persona confirmo la especie en el registro, es human; si no consta quien, va vacio.
VERIFIED_BY = {"persona": "verificado por persona", "persona_e_ia": "verificado por persona", "ia": "aceptado por IA, sin verificación de una persona",
               "sin_nombre": "aceptado, sin constancia de quién"}
REMARK = {"persona": "revisada por una persona", "persona_e_ia": "revisada por una persona; otros recortes del registro los aceptó la IA",
          "ia": "aceptada por la IA sin revisión de una persona", "sin_nombre": "aceptada sin constancia de quién la revisó"}
METHOD = {"persona": "human", "persona_e_ia": "human", "ia": "machine", "sin_nombre": ""}


def camtrap_dp(ds, observations, episodes, project, eff_summary, tax) -> tuple[bytes, dict]:
    from .timeutil import localize, parse_local
    errors = []
    deps, dep_ok = [], set()
    for d in project["despliegues"]:
        tz = d.get("zona_horaria") or project["proyecto"].get("zona_horaria")
        a, b = localize(parse_local(d.get("instalacion")), tz), localize(parse_local(d.get("retiro")), tz)
        g = _station_geo(project, d.get("estacion_id"), a)
        miss = [k for k, v in (("deploymentStart (instalación con zona horaria)", a), ("deploymentEnd", b),
                               ("latitude/longitude (georreferencia confirmada)", g)) if not v]
        if miss:
            errors.append({"despliegue": d["id"], "faltan": miss})
            continue
        eq = next((e for e in project["equipos"] if e["id"] == d.get("equipo_id")), {})
        st = next((s for s in project["estaciones"] if s["id"] == d.get("estacion_id")), {})
        dep_ok.add(d["id"])
        deps.append({"deploymentID": d["id"], "locationID": d.get("estacion_id") or "", "locationName": st.get("nombre", ""),
                     "latitude": g["lat"], "longitude": g["lon"],
                     "coordinateUncertainty": int(float(g["incertidumbre_m"])) if g.get("incertidumbre_m") else "",
                     "deploymentStart": a.isoformat(timespec="seconds"), "deploymentEnd": b.isoformat(timespec="seconds"),
                     "cameraID": eq.get("serie") or eq.get("id"),
                     "cameraModel": "-".join(x for x in (eq.get("marca"), eq.get("modelo")) if x),
                     "cameraHeight": d.get("altura_m") if d.get("altura_m") not in (None, "") else "",
                     "baitUse": "" if d.get("cebo") is None else str(bool(d["cebo"])).lower(),
                     "habitat": d.get("habitat", ""), "deploymentGroups": d.get("campana_id") or "",
                     "deploymentComments": d.get("observaciones", "")})
    media, obs_rows = [], []
    by_media = {}
    for o in observations:
        by_media.setdefault(o["media_id"], []).append(o)
    for m in ds.media:
        if m.get("despliegue_id") not in dep_ok or m.get("duplicado_de") or m.get("_inicio") is None or \
                m["_inicio"].tzinfo is None:
            continue
        ext = Path(m["archivo"]).suffix.lower().lstrip(".")
        mt = {"mov": "video/quicktime", "mp4": "video/mp4", "avi": "video/x-msvideo", "jpg": "image/jpeg",
              "jpeg": "image/jpeg", "png": "image/png"}.get(ext, "application/octet-stream")
        media.append({"mediaID": m["id"], "deploymentID": m["despliegue_id"], "captureMethod": "activityDetection",
                      "timestamp": m["_inicio"].isoformat(timespec="seconds"), "filePath": m["ruta"],
                      "filePublic": "false", "fileName": m["archivo"], "fileMediatype": mt})
        start, end = m["_inicio"].isoformat(timespec="seconds"), (m["_fin"] or m["_inicio"]).isoformat(timespec="seconds")
        if m["id"] in by_media:
            for o in by_media[m["id"]]:
                tf = _taxon_fields(o, tax)
                obs_rows.append({"observationID": o["id"], "deploymentID": m["despliegue_id"], "mediaID": m["id"],
                                 "eventID": "", "eventStart": start, "eventEnd": end, "observationLevel": "media",
                                 "observationType": "animal", "scientificName": tf["scientificName"],
                                 "count": o["conteo_taxon"] if o.get("conteo_taxon") else "",
                                 "classificationMethod": METHOD[o["verificacion"]],
                                 "classifiedBy": o.get("revisor", ""),
                                 "classificationTimestamp": "", "observationComments":
                                     f"recortes={o['recortes']}; recorridos={o['recorridos']}; aceptados_por_ia={o['recortes_ia']}"})
        elif m.get("revision") in ("aprobado", "corregido"):
            obs_rows.append({"observationID": "OBS-" + m["id"][4:], "deploymentID": m["despliegue_id"],
                             "mediaID": m["id"], "eventID": "", "eventStart": start, "eventEnd": end,
                             "observationLevel": "media",
                             "observationType": "human" if m.get("persona") else "blank",
                             "classificationMethod": METHOD[D.origin(m.get("revisor_archivo"))],
                             "classifiedBy": m.get("revisor_archivo") or ""})
    for e in episodes:
        dep = e["despliegues"][0]
        if dep not in dep_ok or e["_inicio"].tzinfo is None:
            continue
        tf = _taxon_fields({**e, "clase": "", "orden": "", "familia": "", "genero": "", "epiteto": ""}, tax)
        obs_rows.append({"observationID": e["id"], "deploymentID": dep, "mediaID": "", "eventID": e["id"],
                         "eventStart": e["_inicio"].isoformat(timespec="seconds"),
                         "eventEnd": e["_fin"].isoformat(timespec="seconds"), "observationLevel": "event",
                         "observationType": "animal", "scientificName": tf["scientificName"],
                         "count": e["grupo_max_revisado"] or "", "classificationMethod": METHOD[e["verificacion"]],
                         "classifiedBy": e["revisor"],
                         "observationComments": "Evento independiente de crAIX; count = máximo simultáneo" + (" revisado." if e["grupo_max_fuente"] == "revisado" else ", sin constancia de revisión.")})
    dcols = ["deploymentID", "locationID", "locationName", "latitude", "longitude", "coordinateUncertainty",
             "deploymentStart", "deploymentEnd", "cameraID", "cameraModel", "cameraHeight", "baitUse", "habitat",
             "deploymentGroups", "deploymentComments"]
    mcols = ["mediaID", "deploymentID", "captureMethod", "timestamp", "filePath", "filePublic", "fileName", "fileMediatype"]
    ocols = ["observationID", "deploymentID", "mediaID", "eventID", "eventStart", "eventEnd", "observationLevel",
             "observationType", "scientificName", "count", "classificationMethod", "classifiedBy",
             "classificationTimestamp", "observationComments"]
    p = project["proyecto"]
    times = [d["deploymentStart"] for d in deps] + [d["deploymentEnd"] for d in deps]
    pkg = {
        "profile": f"{CAMTRAP_BASE}/camtrap-dp-profile.json",
        "name": re.sub(r"[^a-z0-9\-_.]", "-", (p.get("nombre") or "craix").lower()) or "craix",
        "id": p["id"], "created": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "title": p.get("nombre") or "Fototrampeo crAIX",
        "contributors": [{"title": n, "role": "contributor"} for n in p.get("responsables_campo") or []] or
                        [{"title": p.get("institucion") or "Sin responsable", "role": "contact"}],
        "project": {"title": p.get("nombre") or "Sin título", "samplingDesign": "targeted",
                    "captureMethod": ["activityDetection"], "individualAnimals": False,
                    "observationLevel": ["media", "event"]},
        "spatial": {"type": "MultiPoint", "coordinates": [[d["longitude"], d["latitude"]] for d in deps]},
        "temporal": {"start": min(times)[:10] if times else "", "end": max(times)[:10] if times else ""},
        "taxonomic": [{"scientificName": n} for n in sorted({o["scientificName"] for o in obs_rows
                                                              if o.get("scientificName")})],
        "sources": [{"title": "crAIX", "version": __version__}],
        "resources": [{"name": n, "path": f"{n}.csv", "profile": "tabular-data-resource", "format": "csv",
                       "mediatype": "text/csv", "encoding": "utf-8",
                       "schema": f"{CAMTRAP_BASE}/{n}-table-schema.json"} for n in ("deployments", "media", "observations")],
    }
    problems = list(errors)
    if not deps:
        problems.append({"despliegue": "todos", "faltan": ["ningún despliegue con fechas, zona horaria y coordenadas"]})
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("datapackage.json", json.dumps(pkg, ensure_ascii=False, indent=1))
        for name, cols, rows in (("deployments", dcols, deps), ("media", mcols, media), ("observations", ocols, obs_rows)):
            s = io.StringIO()
            w = csv.DictWriter(s, fieldnames=cols, extrasaction="ignore", lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
            z.writestr(f"{name}.csv", s.getvalue())
    return buf.getvalue(), {"version": CAMTRAP_VERSION, "despliegues": len(deps), "medios": len(media),
                            "observaciones": len(obs_rows), "bloqueantes": problems,
                            "aviso": "samplingDesign se dejó como «targeted»: ajústelo al diseño real del proyecto. "
                                     "filePublic=false: los medios no son públicos."}


def verify_camtrap(blob: bytes) -> dict:
    z = zipfile.ZipFile(io.BytesIO(blob))
    pkg = json.loads(z.read("datapackage.json"))
    problems = []
    for k in ("profile", "created", "contributors", "project", "spatial", "temporal", "taxonomic", "resources"):
        if k not in pkg:
            problems.append(f"datapackage.json sin {k}")
    req = {"deployments": ["deploymentID", "latitude", "longitude", "deploymentStart", "deploymentEnd"],
           "media": ["mediaID", "deploymentID", "timestamp", "filePath", "filePublic", "fileMediatype"],
           "observations": ["observationID", "deploymentID", "eventStart", "eventEnd", "observationLevel", "observationType"]}
    tables = {}
    for name, cols in req.items():
        rows = list(csv.DictReader(io.StringIO(z.read(f"{name}.csv").decode("utf-8"))))
        tables[name] = rows
        for i, r in enumerate(rows, 2):
            miss = [c for c in cols if not r.get(c)]
            if miss:
                problems.append(f"{name}.csv fila {i}: faltan {miss}")
                break
    dep_ids = {r["deploymentID"] for r in tables["deployments"]}
    med_ids = {r["mediaID"] for r in tables["media"]}
    if any(r["deploymentID"] not in dep_ids for r in tables["media"]):
        problems.append("media.csv con deploymentID inexistente")
    if any(r.get("mediaID") and r["mediaID"] not in med_ids for r in tables["observations"]):
        problems.append("observations.csv con mediaID inexistente")
    if any(re.match(r"^([./~]|\.\.)", r["filePath"]) for r in tables["media"]):
        problems.append("filePath debe ser relativo sin ./, / ni ~")
    return {"ok": not problems, "problemas": problems,
            "validador": "verificación local de campos obligatorios y relaciones de Camtrap DP (no es frictionless)"}

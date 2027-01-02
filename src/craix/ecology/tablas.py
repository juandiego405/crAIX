"""
Tablas listas para analizar en R o Excel: registros con su evento independiente, esfuerzo, IAR, matriz de deteccion y curva de especies.
Salen de los mismos calculos que se ven en Analitica; aqui no se calcula nada distinto.
"""

from __future__ import annotations

from . import effort as E
from . import metrics as M
from .timeutil import parse_local

NAME = "tablas_analisis.xlsx"


def _hour(text: str):
    t = parse_local(str(text or "")[:19])
    return round(t.hour + t.minute / 60 + t.second / 3600, 4) if t else None


def book(ds, obs: list[dict], a: dict) -> list[tuple[str, list[str], list[list]]]:
    """obs: registros con los filtros puestos. a: resultado de metrics.analyze con esos mismos filtros."""
    p = ds.project
    cams = {e["id"]: e.get("nombre") or e.get("carpeta") or e["id"] for e in p["equipos"]}
    sites = {s["id"]: s.get("nombre") or s["id"] for s in p["estaciones"]}
    names = {o["taxon_clave"]: o["taxon"] for o in ds.observations}
    eps, hist, rt, com = a["episodios"]["lista"], a["historia"], a["tasas"], a["comunidad"]
    event = {m: e["id"] for e in eps for m in e["miembros"]}
    media = {m["id"]: m for m in ds.media}
    deps = {d["id"]: d for d in p["despliegues"]}
    pol, crit = a["episodios"]["politica"], hist["criterio"]

    records = [[o["id"], event.get(o["id"], ""), o["camara"], o["estacion"], o["archivo"], o["nombre_cientifico"], o["nombre_comun"], o["rango"],
                o["conteo_taxon"], (media.get(o["media_id"]) or {}).get("fecha_camara", ""), o["inicio"], "si" if o["fecha_estimada"] else "no", o["revisor"], o["verificacion"]]
               for o in obs]
    events = [[e["id"], e["nombre_cientifico"], e["nombre_comun"], e["rango"], ", ".join(e["camaras"]), e.get("estacion") or "", e["inicio"], e["fin"],
               _hour(e["inicio"]), e["duracion_min"], e["n_archivos"], e["grupo_max_revisado"], e["grupo_max_fuente"], e["verificacion"]] for e in eps]

    hours, effort = a["esfuerzo"]["horas_despliegue"], []
    for d in p["despliegues"]:
        h = hours.get(d["id"])
        effort.append([d["id"], cams.get(d.get("equipo_id"), ""), sites.get(d.get("estacion_id"), ""), d.get("instalacion"), d.get("retiro"),
                       d.get("offset_reloj_s") or 0, h, round(h / 24, 3) if h is not None else None])

    # IAR de toda la campaña y de cada sitio. Por sitio solo cuentan los eventos ocurridos con la camara funcionando, igual que en el total.
    counted = {i for r in rt.get("filas", []) for i in r["ids"]}
    by_site: dict[tuple, int] = {}
    for e in eps:
        if e["id"] in counted and e.get("estacion_id"):
            by_site[(e["estacion_id"], e["taxon_clave"])] = by_site.get((e["estacion_id"], e["taxon_clave"]), 0) + 1
    days = {d: 0.0 for d in a["esfuerzo"]["horas_estacion"]}
    if rt.get("unidad") == "estacion":
        days = {s: h / 24 for s, h in a["esfuerzo"]["horas_estacion"].items()}
    else:
        for i, h in hours.items():
            st = (deps.get(i) or {}).get("estacion_id")
            days[st] = days.get(st, 0.0) + h / 24
    rai = [["Toda la campaña", r["taxon"], r["rango"], r["eventos"], round(rt["dias"], 3), r["tasa"]] for r in rt.get("filas", [])]
    for st in sorted(days, key=lambda s: sites.get(s, "")):
        for r in rt.get("filas", []):
            n = by_site.get((st, r["taxon_clave"]), 0)
            rai.append([sites.get(st, st), r["taxon"], r["rango"], n, round(days[st], 3), E.detection_rate(n, days[st])])

    occ = [o["n"] for o in hist["ocasiones"]]
    cell = {(c["taxon_clave"], c["estacion_id"], c["ocasion"]): c for c in hist["celdas"]}
    pairs = sorted({k[:2] for k in cell}, key=lambda k: (names.get(k[0], k[0]), sites.get(k[1], k[1])))
    heads = [f"o{n}" for n in occ]

    def row(t, s, f):
        return [f(cell[(t, s, n)]) if (t, s, n) in cell else "NA" for n in occ]
    matrix = [[names.get(t, t), sites.get(s, s), *row(t, s, lambda c: "NA" if c["valor"] is None else c["valor"])] for t, s in pairs]
    seen, work = set(), []
    for t, s in pairs:                                   # el esfuerzo es el mismo para todas las especies de un sitio
        if s not in seen:
            seen.add(s)
            work.append([sites.get(s, s), *row(t, s, lambda c: c["horas_esfuerzo"])])
    work.sort(key=lambda r: r[0])

    coords = M.coords_of(p)
    places = []
    for s in p["estaciones"]:
        own = [d for d in p["despliegues"] if d.get("estacion_id") == s["id"]]
        xy = coords.get(s["id"]) or (None, None)
        say = lambda k: "; ".join(sorted({str(d[k]) for d in own if d.get(k) not in (None, "")}))      # noqa: E731
        places.append([sites[s["id"]], s.get("localidad") or "", s.get("municipio") or "", xy[0], xy[1], say("altura_m"), say("habitat"), say("cebo")])

    curve = [[r["t"], r["S"]] for r in com.get("rarefaccion") or []]
    rate = f"Eventos por 100 días-{'cámara' if rt.get('unidad', 'camara') == 'camara' else 'estación'}"
    guide = [
        ["Registros", "Una fila por especie en cada archivo verificado. La columna evento dice a qué evento independiente pertenece; vacía: quedó por fuera (sin "
         "hora, fuera de la instalación o con la cámara en falla). verificacion: quién aceptó la especie (persona, persona_e_ia, ia o sin_nombre)."],
        ["Eventos", f"Eventos independientes: misma especie y cámara con {pol['umbral_min']:g} minutos o más de separación son eventos distintos. hora_decimal sirve "
         "para patrones de actividad. Se cambia en Analítica, Encuentros."],
        ["Esfuerzo", "Horas y días-cámara de cada instalación, sin las fallas. Vacío: faltan fechas."],
        ["IAR", f"{rate} (índice de abundancia relativa o RAI), de la campaña y de cada sitio." + ("" if rt.get("calculable") else " No calculable: " + rt.get("falta", ""))],
        ["Matriz", f"Historia de detección por especie y sitio, para modelos de ocupación. 1: detectada. 0: la cámara funcionó al menos {crit['horas_minimas']:g} h por "
         f"día, todo está revisado y no apareció. NA: no se sabe. Cada columna: {crit['dias']} día(s)."],
        ["Esfuerzo por ocasión", "Horas activas de cada sitio en cada columna de la matriz: covariable de detección."],
        ["Ocasiones", "Fechas de cada columna de la matriz."],
        ["Sitios", "Coordenadas y covariables de cada sitio. Son exactas: cuídelas si hay especies sensibles."],
        ["Curva de especies", "Rarefacción: especies esperadas según las unidades de muestreo (sitio × ocasión)." + ("" if curve else " " + com.get("falta", ""))],
    ]
    return [("Léame", ["hoja", "qué trae"], guide),
            ("Registros", ["registro", "evento", "camara", "sitio", "archivo", "nombre_cientifico", "nombre_comun", "rango", "individuos", "hora_camara",
                           "hora_corregida", "fecha_estimada", "revisor", "verificacion"], records),
            ("Eventos", ["evento", "nombre_cientifico", "nombre_comun", "rango", "camaras", "sitio", "inicio", "fin", "hora_decimal", "duracion_min", "archivos",
                         "grupo_max", "grupo_max_fuente", "verificacion"], events),
            ("Esfuerzo", ["instalacion_id", "camara", "sitio", "instalacion", "retiro", "correccion_reloj_s", "horas_activas", "dias_camara"], effort),
            ("IAR", ["sitio", "taxon", "rango", "eventos", "dias", "eventos_100_dias"], rai),
            ("Matriz", ["taxon", "sitio", *heads], matrix),
            ("Esfuerzo por ocasión", ["sitio", *heads], work),
            ("Ocasiones", ["ocasion", "inicio", "fin"], [[f"o{o['n']}", o["inicio"], o["fin"]] for o in hist["ocasiones"]]),
            ("Sitios", ["sitio", "localidad", "municipio", "latitud", "longitud", "altura_m", "habitat", "cebo"], places),
            ("Curva de especies", ["unidades", "especies_esperadas"], curve)]

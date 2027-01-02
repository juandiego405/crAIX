"""
Metricas de la Analitica. Cada resultado trae su unidad, su n, el universo que cuenta y los IDs de los registros
que lo originan (para abrirlos desde la grafica). Si faltan datos para un calculo se devuelve
{"calculable": False, "falta": ...}: nunca un cero ni un valor inventado. El diccionario FORMULAS documenta
cada calculo y se muestra en la interfaz.
"""

from __future__ import annotations

import collections
import datetime as dt
import statistics
import math

from . import dataset as dat
from . import effort as eff
from . import episodes as epi
from . import solar
from .timeutil import parse_local

SPECIES_RANKS = {"species", "subspecies"}
MIN_ACTIVITY_N = 10          # por debajo no se muestran porcentajes ni curvas de actividad

FORMULAS = [
    {"id": "inventario", "nombre": "Inventario",
     "formula": "Conteos directos de entidades y archivos originales; especies confirmadas = taxones distintos a rango especie, aceptados o corregidos.",
     "requisitos": "Archivos de la carpeta madre (o del CSV importado, con universo incompleto).",
     "denominador": "No aplica.",
     "limites": "Los recortes no son individuos. Familia, género u orden no suman especies adicionales."},
    {"id": "esfuerzo", "nombre": "Esfuerzo (días-cámara y días-estación)",
     "formula": "días-cámara = Σ horas activas válidas por despliegue / 24 · días-estación = horas de la unión de despliegues por estación / 24",
     "requisitos": "Instalación, retiro y estación escritas por una persona; fallas registradas.",
     "denominador": "Mismo filtro de fechas, estaciones y campaña que el numerador.",
     "limites": "No se infiere de la primera/última foto. Sin fechas: «No calculable». Las cámaras pareadas no duplican días-estación."},
    {"id": "episodios", "nombre": "Eventos independientes",
     "formula": "Encadenado: nuevo evento si inicio(siguiente) − fin(evento) ≥ umbral; fin = máximo fin observado. Anclado: si inicio(siguiente) − inicio(primero) ≥ umbral.",
     "requisitos": "Observaciones revisadas con hora y despliegue; umbral (30 min por defecto) y modo versionados.",
     "denominador": "No aplica (conteo).",
     "limites": "No entran los registros hechos cuando la cámara figura sin funcionar. Misma especie y misma estación/despliegue. Otra especie intermedia no cierra el evento. El encadenado puede dar eventos largos."},
    {"id": "tasa", "nombre": "Eventos por 100 días-cámara (o días-estación)",
     "formula": "100 × eventos independientes del taxón / días de esfuerzo válidos",
     "requisitos": "Esfuerzo calculable para las mismas estaciones y fechas de los eventos.",
     "denominador": "días-cámara o días-estación según la unidad elegida.",
     "limites": "Índice de abundancia relativa (IAR/RAI): no es densidad ni abundancia absoluta, y no compara especies sin considerar su detectabilidad."},
    {"id": "ocupacion_ingenua", "nombre": "Uso observado (ocupación ingenua)",
     "formula": "estaciones con detección / estaciones con al menos una ocasión con dato (1 o 0)",
     "requisitos": "Historia de detección. 1 = detectada; 0 = la cámara funcionó el mínimo de horas (12 por día, ajustable) y todo está revisado; NA = no se sabe.",
     "denominador": "Estaciones adecuadamente muestreadas para ese periodo.",
     "limites": "No es ocupación estimada: no corrige por detectabilidad. Un 0 no prueba ausencia biológica."},
    {"id": "grupos", "nombre": "Tamaño de grupo observado",
     "formula": "Por evento: máximo del conteo revisado por taxón entre sus archivos.",
     "requisitos": "Conteo revisado por archivo y archivo de un solo taxón.",
     "denominador": "Eventos con conteo disponible.",
     "limites": "Medida conservadora del grupo visto a la vez; no es tamaño poblacional. Los máximos de varios archivos no se suman."},
    {"id": "actividad", "nombre": "Actividad horaria",
     "formula": "Histograma por hora local de inicio de cada evento (o de cada archivo, según la política). Fase con la altura del sol (NOAA) en la estación.",
     "requisitos": "Hora con zona horaria y, para la fase solar, coordenadas de la estación.",
     "denominador": f"Eventos u observaciones seleccionados; menos de {MIN_ACTIVITY_N} no muestran porcentajes.",
     "limites": "Sin coordenadas se usan franjas declaradas (aproximación). Muestras pequeñas no permiten conclusiones."},
    {"id": "comunidad", "nombre": "Riqueza, cobertura y números de Hill (incidencia)",
     "formula": "q=0: S obs · q=1: exp(−Σ p ln p) · q=2: 1/Σ p², con p = Yᵢ/ΣY (Yᵢ = unidades con el taxón). Cobertura Ĉ = 1 − (Q₁/U)·[(T−1)Q₁/((T−1)Q₁+2Q₂)]. Rarefacción: S(t) = Σ[1 − C(T−Yᵢ,t)/C(T,t)].",
     "requisitos": "≥ 2 unidades de muestreo completas (estación × ocasión con las horas mínimas y todo revisado) y taxones a rango especie.",
     "denominador": "T unidades de muestreo completas.",
     "limites": "Basado en incidencias de detección, no en abundancias de fotos. No es diversidad poblacional absoluta (Chao et al. 2014)."},
    {"id": "conservacion", "nombre": "Conservación",
     "formula": "Especies confirmadas por categoría y fuente (UICN global, lista nacional MADS, CITES por separado).",
     "requisitos": "Fuente configurada y consultada; taxón resuelto a especie.",
     "denominador": "Especies confirmadas.",
     "limites": "No encontrada en una lista ≠ LC. Sin consulta o con error ≠ NE. CITES regula comercio, no es categoría de amenaza."},
    {"id": "calidad", "nombre": "Calidad",
     "formula": "Porcentajes sobre archivos originales y recortes: revisado, aceptado/corregido, sin identificar, rango superior, fechas dudosas, georreferencias pendientes.",
     "requisitos": "Manifiesto de archivos.",
     "denominador": "Archivos originales o recortes, según el indicador.",
     "limites": "La tasa de corrección no es exactitud ni exhaustividad del modelo: para eso se necesita un conjunto de validación independiente con archivos negativos."},
]


# --------------------------------------------------------------------------------------------- filtros
def apply_filters(ds, f: dict) -> tuple[list[dict], list[dict], dict]:
    f = f or {}
    lo, hi = parse_local(f.get("desde")), parse_local(f.get("hasta"))
    if hi and len(str(f.get("hasta"))) <= 10:
        hi = hi + dt.timedelta(days=1)
    stations = set(f.get("estaciones") or []) or None
    cams = set(f.get("camaras") or []) or None
    camp, dep, taxon, rev = f.get("campana"), f.get("despliegue"), f.get("taxon"), f.get("revision")

    def keep_time(x):
        t = x.get("_inicio")
        if t is None:
            return not (lo or hi)
        t = t.replace(tzinfo=None)
        return (lo is None or t >= lo) and (hi is None or t < hi)

    def keep(x):
        return ((stations is None or x.get("estacion_id") in stations) and (cams is None or x.get("camara") in cams)
                and (not camp or x.get("campana_id") == camp)
                and (not dep or x.get("despliegue_id") == dep) and keep_time(x))

    media = [m for m in ds.media if keep(m) and (not rev or m.get("revision") == rev)]
    mids = {m["id"] for m in media}
    obs = [o for o in ds.observations if o["media_id"] in mids and (not taxon or o["taxon_clave"] == taxon)]
    tz = ds.project["proyecto"].get("zona_horaria")
    from .timeutil import localize
    equipment = ({e["id"] for e in ds.project["equipos"] if e.get("carpeta") in cams} if cams else None)
    filt = {"desde": (localize(lo, tz) or lo) if lo else None, "hasta": (localize(hi, tz) or hi) if hi else None,
            "stations": stations, "campaign": camp, "equipment": equipment, "deployment": dep}
    return media, obs, filt


# --------------------------------------------------------------------------------------------- calculos
def inventory(ds, media, obs) -> dict:
    kinds = collections.Counter(m["tipo"] for m in media if not m.get("duplicado_de"))
    # taxones UNICOS por rango (cada taxon una vez); las observaciones archivo x taxon se cuentan aparte
    ranks = collections.Counter(r or "sin rango" for r in {o["taxon_clave"]: o["rango"] for o in obs}.values())
    obs_ranks = collections.Counter(o["rango"] or "sin rango" for o in obs)
    species = sorted({o["nombre_cientifico"] for o in obs if o["rango"] in SPECIES_RANKS and o["nombre_cientifico"]})
    mids = {m["id"] for m in media}
    crops = [c for c in ds.crops if c["media_id"] in mids]
    p = ds.project
    return {
        "estaciones": len(p["estaciones"]), "equipos": len(p["equipos"]),
        "despliegues": len([d for d in p["despliegues"] if not d.get("provisional")]),
        "despliegues_provisionales": len([d for d in p["despliegues"] if d.get("provisional")]),
        "archivos": sum(kinds.values()), "archivos_por_tipo": dict(kinds),
        "archivos_verificados": sum(1 for m in media if not m.get("duplicado_de") and m.get("revision") in ("aprobado", "corregido")),
        "sin_procesar": sum(1 for m in media if not m.get("duplicado_de") and m.get("estado_carpeta") == "sin_procesar"),
        "archivos_con_animales": len({o["media_id"] for o in obs}),
        "recortes": len(crops), "recortes_verificados": sum(c["verificado"] for c in crops),
        "observaciones": len(obs), "taxones_por_rango": dict(ranks), "observaciones_por_rango": dict(obs_ranks),
        "especies_confirmadas": species, "n_especies": len(species),
        "universo_completo": ds.universo_completo,
    }


def rates(episodes: list[dict], eff_summary: dict, unit: str = "camara") -> dict:
    act = eff_summary["_act"]["despliegues"]
    days = eff_summary["dias_camara"] if unit == "camara" else eff_summary["dias_estacion"]
    if not act or not days:
        return {"calculable": False, "unidad": unit,
                "falta": "Esfuerzo: escriba instalación, retiro y estación de cada despliegue.",
                "pendientes": eff_summary["pendientes"], "filas": []}

    def inside(e):
        return any(eff.working(eff_summary["_act"], d, e["_inicio"]) for d in e["despliegues"])

    by = collections.defaultdict(list)
    outside = 0
    for e in episodes:
        if inside(e):
            by[e["taxon_clave"]].append(e)
        else:
            outside += 1
    rows = [{"taxon_clave": k, "taxon": v[0]["taxon"], "rango": v[0]["rango"], "eventos": len(v),
             "tasa": eff.detection_rate(len(v), days), "ids": [e["id"] for e in v]}
            for k, v in by.items()]
    rows.sort(key=lambda r: -r["eventos"])
    return {"calculable": True, "unidad": unit, "dias": days, "parcial": eff_summary["parcial"],
            "eventos_fuera_de_esfuerzo": outside, "pendientes": eff_summary["pendientes"], "filas": rows,
            "nombre": f"Eventos / 100 días-{'cámara' if unit == 'camara' else 'estación'}"}


def naive_occupancy(history: dict, taxa_names: dict) -> list[dict]:
    out, doubt = [], {tuple(x) for x in history["por_corregir"]}
    by_taxon = collections.defaultdict(lambda: collections.defaultdict(list))
    for c in history["celdas"]:
        by_taxon[c["taxon_clave"]][c["estacion_id"]].append(c["valor"])
    for tx, stations in by_taxon.items():
        # un sitio cuyo unico registro tiene fechas por corregir no cuenta ni a favor ni en contra
        sampled = [s for s, vals in stations.items() if any(v is not None for v in vals) and (1 in vals or (s, tx) not in doubt)]
        det = [s for s, vals in stations.items() if any(v == 1 for v in vals)]
        out.append({"taxon_clave": tx, "taxon": taxa_names.get(tx, tx), "estaciones_con_deteccion": len(det),
                    "estaciones_muestreadas": len(sampled),
                    "uso_observado": round(len(det) / len(sampled), 3) if sampled else None,
                    "estaciones": det})
    return sorted(out, key=lambda r: r["taxon"])


def groups(episodes: list[dict]) -> list[dict]:
    by = collections.defaultdict(list)
    for e in episodes:
        by[e["taxon_clave"]].append(e)
    out = []
    for k, es in by.items():
        vals = [e["grupo_max_revisado"] for e in es if e["grupo_max_revisado"] is not None]
        out.append({"taxon_clave": k, "taxon": es[0]["taxon"], "eventos": len(es), "eventos_con_conteo": len(vals),
                    "distribucion": dict(sorted(collections.Counter(vals).items())),
                    "maximo": max(vals) if vals else None,
                    "mediana": statistics.median(vals) if vals else None,
                    "sin_conteo": len(es) - len(vals),
                    "ids": [e["id"] for e in es]})
    return sorted(out, key=lambda r: -r["eventos"])


def activity(project: dict, episodes: list[dict], obs: list[dict], coords: dict, taxon: str | None = None) -> dict:
    pol = project["politicas"]["actividad"]
    use_eps = pol.get("seleccion", "episodios") == "episodios"
    items = [e for e in (episodes if use_eps else obs) if not taxon or e["taxon_clave"] == taxon]
    items = [x for x in items if x.get("_inicio") is not None]
    hours = [0] * 24
    heat = collections.Counter()
    cal = collections.Counter()
    phases = collections.Counter()
    phase_method = set()
    ids_by_hour = collections.defaultdict(list)
    for x in items:
        t = x["_inicio"]
        hours[t.hour] += 1
        ids_by_hour[t.hour].append(x["id"])
        cal[t.date().isoformat()] += 1
        heat[(t.date().isoformat(), t.hour)] += 1
        c = coords.get(x.get("estacion_id"))
        if c and t.tzinfo is not None:
            phases[solar.phase(t, c[0], c[1], float(pol.get("crepusculo_grados", -6)))] += 1
            phase_method.add("solar")
        elif pol.get("usar_franjas") and pol.get("franjas_declaradas"):
            phases[solar.phase_by_declared_bands(t.hour + t.minute / 60, pol["franjas_declaradas"])] += 1
            phase_method.add("franjas")
    n = len(items)
    tz_missing = sum(1 for x in items if x["_inicio"].tzinfo is None)
    no_coords = sum(1 for x in items if x.get("estacion_id") not in coords)
    pending_phase = n - sum(phases.values())
    return {
        "seleccion": "eventos independientes" if use_eps else "observaciones por archivo",
        "n": n, "horas": hours, "ids_por_hora": dict(ids_by_hour),
        "calendario": dict(sorted(cal.items())),
        "calor": [{"fecha": d, "hora": h, "n": v} for (d, h), v in sorted(heat.items())],
        "fases": dict(phases), "metodo_fase": sorted(phase_method),
        "porcentajes": ({k: round(100 * v / n, 1) for k, v in phases.items()} if n >= MIN_ACTIVITY_N else None),
        "fase_pendiente": pending_phase, "sin_zona_horaria": tz_missing, "sin_coordenadas": no_coords,
        "hora_tipo": "registrada por la cámara (sin zona horaria)" if tz_missing else "local del despliegue",
        "registros": [{"id": x["id"], "taxon": x["taxon"], "inicio": x["_inicio"].isoformat(timespec="minutes"),
                       "estacion": x.get("estacion") or ", ".join(x.get("camaras") or [x.get("camara", "")])}
                      for x in sorted(items, key=lambda x: x["_inicio"].replace(tzinfo=None))],
        "minimo_orientativo": MIN_ACTIVITY_N,
        "aviso": (f"Muestra pequeña: {n} registros. Se muestran conteos, no porcentajes ni curvas "
                  f"(criterio orientativo de crAIX: {MIN_ACTIVITY_N} o más)." if n < MIN_ACTIVITY_N else "") +
                 (" Fase por franjas horarias declaradas (aproximación): faltan coordenadas o zona horaria."
                  if "franjas" in phase_method else "") +
                 (f" {tz_missing} registro(s) sin zona horaria configurada." if tz_missing else ""),
    }


def _comb(n, k):
    return math.comb(n, k) if 0 <= k <= n else 0


def community(history: dict, taxa_ranks: dict, taxa_names: dict) -> dict:
    units = collections.defaultdict(set)
    # solo unidades completas: en una a medias no se sabe que otras especies hubo, y no es comparable
    sampled = {tuple(u) for u in history["completas"]}
    found = set()
    for c in history["celdas"]:
        key = (c["estacion_id"], c["ocasion"])
        if c["valor"] == 1 and taxa_ranks.get(c["taxon_clave"]) in SPECIES_RANKS:
            found.add(c["taxon_clave"])
            if key in sampled:
                units[c["taxon_clave"]].add(key)
    T = len(sampled)
    unresolved = sorted(taxa_names.get(k, k) for k, r in taxa_ranks.items() if r not in SPECIES_RANKS)
    in_records = sorted({taxa_names.get(k, k) for k, r in taxa_ranks.items() if r in SPECIES_RANKS})
    left = sorted(taxa_names.get(k, k) for k in found - set(units))
    if T < 2 or not units:
        return {"calculable": False, "T": T, "falta": "Se necesitan al menos 2 unidades de muestreo comparables "
                "(estación × ocasión con las horas mínimas y revisión completa) con alguna especie.",
                "fuera_de_unidades": left,
                "riqueza_observada": None, "especies_en_registros": in_records, "no_resueltos": unresolved,
                "poblacion": "unidades de muestreo completas (estación × ocasión)"}
    Y = {k: len(v) for k, v in units.items()}
    U = sum(Y.values())
    S = len(Y)
    q1 = sum(1 for v in Y.values() if v == 1)
    q2 = sum(1 for v in Y.values() if v == 2)
    cov = None
    if U:
        cov = 1 - (q1 / U) * (((T - 1) * q1) / ((T - 1) * q1 + 2 * q2) if q1 else 0)
    hill = None
    if U:
        p = [v / U for v in Y.values()]
        hill = {"q0": S, "q1": round(math.exp(-sum(x * math.log(x) for x in p)), 3),
                "q2": round(1 / sum(x * x for x in p), 3)}
    rare = [{"t": t, "S": round(sum(1 - _comb(T - y, t) / _comb(T, t) for y in Y.values()), 3)}
            for t in range(1, T + 1)]
    # acumulacion observada por ocasion (orden temporal)
    by_occ = collections.defaultdict(set)
    for k, us in units.items():
        for st, oc in us:
            by_occ[oc].add(k)
    acc, seen = [], set()
    for oc in sorted({oc for _, oc in sampled}):
        seen |= by_occ.get(oc, set())
        acc.append({"ocasion": oc, "S": len(seen)})
    return {"calculable": True, "base": "incidencia (estación × ocasión)", "T": T, "U": U, "fuera_de_unidades": left,
            "especies_en_registros": in_records, "poblacion": "unidades de muestreo completas (estación × ocasión)",
            "riqueza_observada": S, "Q1": q1, "Q2": q2, "cobertura": round(cov, 3) if cov is not None else None,
            "hill": hill, "rarefaccion": rare, "acumulacion": acc,
            "frecuencias": {taxa_names.get(k, k): v for k, v in sorted(Y.items())},
            "no_resueltos": unresolved,
            "aviso": "Índices derivados de detecciones (incidencia), no diversidad poblacional absoluta."}


def odd_clocks(media: list[dict], now: dt.datetime | None = None) -> list[str]:
    """Camaras cuya fecha no puede ser o no va con las demas: reloj sin poner (2000, 2010...) o adelantado. Solo avisa; no corrige nada."""
    now = now or dt.datetime.now()
    by: dict[str, list[dt.datetime]] = collections.defaultdict(list)
    for m in media:
        t = parse_local(str(m.get("fecha_corregida") or "")[:19])
        if t and not m.get("fecha_estimada") and not m.get("duplicado_de"):
            by[m["camara"]].append(t)
    mid = {c: sorted(v)[len(v) // 2] for c, v in by.items()}
    usual = sorted(mid.values())[len(mid) // 2] if len(mid) >= 3 else None
    return sorted(c for c, v in by.items() if max(v) > now + dt.timedelta(days=1) or min(v).year < 2005
                  or (usual and abs(mid[c] - usual) > dt.timedelta(days=300)))


def quality(ds, media, obs, taxa_queue: list | None = None) -> dict:
    n = len(media)
    mids = {m["id"] for m in media}
    crops = [c for c in ds.crops if c["media_id"] in mids]
    reviewed = sum(1 for m in media if m.get("revision") in ("aprobado", "corregido"))
    pct = (lambda a, b: round(100 * a / b, 1) if b else None)
    stations = ds.project["estaciones"]
    geos = {g["estacion_id"] for g in ds.project.get("georreferencias", []) if g.get("estado") == "confirmada"}
    items = {
        "archivos": n,
        "revisados_pct": pct(reviewed, n),
        "pendientes_revision": [m["id"] for m in media if m.get("revision") in ("pendiente",)],
        "sin_procesar": [m["id"] for m in media if m.get("estado_carpeta") == "sin_procesar"],
        "recortes": len(crops),
        "aceptados": sum(c["estado"] == "aceptado" for c in crops),
        "corregidos": sum(c["estado"] == "corregido" for c in crops),
        "recortes_pendientes": [c["id"] for c in crops if not c["verificado"]],
        "sin_identificacion": [c["id"] for c in crops if c["verificado"] and not c["nombre_cientifico"]],
        "solo_ia": [o["id"] for o in obs if o["verificacion"] == "ia"],
        "sin_revisor": [o["id"] for o in obs if o["verificacion"] == "sin_nombre"],
        "rango_superior": [o["id"] for o in obs if o["rango"] not in SPECIES_RANKS],
        "fechas_estimadas": [m["id"] for m in media if m.get("fecha_estimada") and m.get("fecha_camara")],
        "sin_fecha": [m["id"] for m in media if not m.get("fecha_camara")],
        "reloj_dudoso": odd_clocks(media),
        "sin_zona_horaria": [m["id"] for m in media if m.get("fecha_camara") and not m.get("zona_ok")],
        "fuera_de_despliegue": [m["id"] for m in media if not m.get("despliegue_id")],
        "estaciones_sin_georreferencia": [s["id"] for s in stations if s["id"] not in geos],
        "taxones_ambiguos": list(taxa_queue or []),
        "ilegibles": [m["id"] for m in media if not m.get("legible", True)],
        "personas": [m["id"] for m in media if m.get("persona")],
        "errores": [m["id"] for m in media if m.get("error")],
        "duplicados": [m["id"] for m in media if m.get("duplicado_de")],
        "multiespecie_sin_conteo_por_taxon": [o["id"] for o in obs if o["multiespecie"]],
    }
    items["aceptados_pct"] = pct(items["aceptados"], items["aceptados"] + items["corregidos"])
    items["corregidos_pct"] = pct(items["corregidos"], items["aceptados"] + items["corregidos"])
    items["aviso_ia"] = ("La tasa de corrección no equivale a exactitud ni exhaustividad (recall) del modelo: "
                         "para evaluar la IA se necesita un conjunto de validación independiente que incluya "
                         "archivos negativos, con métricas por clase y su soporte.")
    return items


def coords_of(project: dict, when: dt.datetime | None = None) -> dict:
    """Coordenada confirmada vigente de cada estacion (la mas reciente si no se da fecha)."""
    out = {}
    for g in project.get("georreferencias", []):
        if g.get("estado") != "confirmada" or g.get("lat") is None or g.get("lon") is None:
            continue
        a, b = parse_local(g.get("vigente_desde")), parse_local(g.get("vigente_hasta"))
        if when is not None:
            w = when.replace(tzinfo=None)
            if (a and w < a) or (b and w > b):
                continue
        prev = out.get(g["estacion_id"])
        if prev is None or (g.get("vigente_desde") or "") >= prev[2]:
            out[g["estacion_id"]] = (float(g["lat"]), float(g["lon"]), g.get("vigente_desde") or "")
    return {k: (v[0], v[1]) for k, v in out.items()}


def analyze(ds, filters: dict | None = None, unit: str = "camara", taxa_queue=None, conservation=None) -> dict:
    media, obs, f = apply_filters(ds, filters or {})
    project = ds.project
    ep = epi.build(obs, project)
    es = eff.summary(project, desde=f["desde"], hasta=f["hasta"], stations=f["stations"], campaign=f["campaign"],
                     equipment=f["equipment"], deployment=f["deployment"])
    taxa = sorted({o["taxon_clave"] for o in obs})
    names = {o["taxon_clave"]: o["taxon"] for o in obs}
    ranks = {o["taxon_clave"]: o["rango"] for o in obs}
    scope_media, scope_obs, _ = apply_filters(ds, {**(filters or {}), "revision": None})
    hist = eff.detection_history(project, es["_act"], scope_obs, scope_media, taxa,
                                 unverified=dat.unverified_files(ds), complete=ds.universo_completo)
    fails = eff.failures(project)
    coords = coords_of(project)
    events_tbl = collections.Counter((e["taxon"], e.get("estacion") or e["camaras"][0]) for e in ep["episodios"])
    result = {
        "filtros": {k: v for k, v in (filters or {}).items() if v},
        "fuente": ds.fuente, "avisos": ds.avisos,
        "inventario": inventory(ds, media, obs),
        "esfuerzo": {k: v for k, v in es.items() if k != "_act"},
        "episodios": {"politica": ep["politica"], "excluidas": ep["excluidas"],
                      "lista": [{k: v for k, v in e.items() if not k.startswith("_")} for e in ep["episodios"]],
                      "tabla": [{"taxon": t, "estacion": s, "eventos": n} for (t, s), n in sorted(events_tbl.items())],
                      "sensibilidad": epi.sensitivity(obs, project)},
        "tasas": rates(ep["episodios"], es, unit),
        "historia": hist,
        "uso_observado": naive_occupancy(hist, names),
        "grupos": groups(ep["episodios"]),
        "actividad": activity(project, ep["episodios"], [o for o in obs if not eff.in_failure(fails, o)], coords),
        "comunidad": community(hist, ranks, names),
        "calidad": quality(ds, media, obs, taxa_queue),
        "formulas": FORMULAS,
    }
    if conservation is not None:
        result["conservacion"] = conservation
    return result

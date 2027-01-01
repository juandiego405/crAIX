"""
Esfuerzo de muestreo y ocasiones de ocupacion.

  horas activas validas de un despliegue = [instalacion, retiro] - fallas confirmadas (y recortado al filtro)
  dias-camara  = suma de horas activas validas de cada despliegue / 24
  dias-estacion = horas de la UNION de los despliegues activos de una estacion / 24 (camaras pareadas no
                  duplican el esfuerzo)
Solo se usan fechas escritas por una persona. Un despliegue sin instalacion o sin retiro no aporta esfuerzo y
se lista como dato pendiente: el resultado es «No calculable», nunca cero.

Ocasiones (para la historia de deteccion): intervalos repetidos de N dias desde el inicio configurado (o desde la
primera instalacion). Celda estacion x ocasion x taxon:
  1  hay una observacion verificada del taxon mientras la camara figura funcionando, aunque falten otras por revisar;
  0  la estacion funciono el minimo de horas (12 por dia, ajustable) y todos los archivos y especies de ese periodo
     estan revisados, sin el taxon. No significa ausencia biologica;
  NA menos horas que el minimo, revision pendiente, o un registro del taxon en un momento en que la camara figura
     sin funcionar (fechas por corregir).
La revision pendiente se busca en todos los archivos del alcance, sin el filtro de revision: ocultarla no la termina.
"""

from __future__ import annotations

import bisect
import datetime as dt

from .timeutil import localize, parse_local


def _bounds(dep: dict, project: dict, key: str):
    v = parse_local(dep.get(key))
    if v is None:
        return None
    tz = dep.get("zona_horaria") or project["proyecto"].get("zona_horaria")
    return localize(v, tz) or v


def _norm(d, naive_mode: bool):
    if d is None:
        return None
    return d.replace(tzinfo=None) if naive_mode and d.tzinfo else d


def _subtract(intervals, cuts):
    out = []
    for a, b in intervals:
        pieces = [(a, b)]
        for c, d in cuts:
            nxt = []
            for x, y in pieces:
                if d <= x or c >= y:
                    nxt.append((x, y))
                    continue
                if c > x:
                    nxt.append((x, c))
                if d < y:
                    nxt.append((d, y))
            pieces = nxt
        out += pieces
    return out


def _union(intervals):
    out = []
    for a, b in sorted(intervals):
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def _clip(intervals, lo, hi):
    out = []
    for a, b in intervals:
        a2, b2 = max(a, lo) if lo else a, min(b, hi) if hi else b
        if b2 > a2:
            out.append((a2, b2))
    return out


def _hours(intervals) -> float:
    return sum((b - a).total_seconds() for a, b in intervals) / 3600


def active_intervals(project: dict, desde=None, hasta=None, stations=None, campaign=None, equipment=None,
                     deployment=None) -> dict:
    """Intervalos activos por despliegue (ya sin fallas y recortados al filtro) + datos pendientes."""
    deps = project["despliegues"]
    tz_set = {bool(d.get("zona_horaria") or project["proyecto"].get("zona_horaria")) for d in deps if d.get("instalacion")}
    naive_mode = tz_set != {True}
    lo = _norm(desde, naive_mode)
    hi = _norm(hasta, naive_mode)
    out, pending = {}, []
    for d in deps:
        if stations and d.get("estacion_id") not in stations:
            continue
        if campaign and d.get("campana_id") != campaign:
            continue
        if equipment and d.get("equipo_id") not in equipment:
            continue
        if deployment and d["id"] != deployment:
            continue
        ins, ret = _norm(_bounds(d, project, "instalacion"), naive_mode), _norm(_bounds(d, project, "retiro"), naive_mode)
        missing = [k for k, v in (("instalación", ins), ("retiro", ret), ("estación", d.get("estacion_id"))) if not v]
        if missing:
            pending.append({"despliegue_id": d["id"], "equipo_id": d.get("equipo_id"), "faltan": missing})
            continue
        cuts = []
        for f in project.get("fallas", []):
            if f.get("despliegue_id") != d["id"]:
                continue
            a, b = parse_local(f.get("inicio")), parse_local(f.get("fin"))
            if a and b:
                tz = d.get("zona_horaria") or project["proyecto"].get("zona_horaria")
                cuts.append((_norm(localize(a, tz) or a, naive_mode), _norm(localize(b, tz) or b, naive_mode)))
        out[d["id"]] = {"estacion_id": d["estacion_id"], "campana_id": d.get("campana_id"),
                        "bruto": _clip([(ins, ret)], lo, hi),
                        "activo": _clip(_subtract([(ins, ret)], cuts), lo, hi)}
    return {"despliegues": out, "pendientes": pending, "sin_zona_horaria": naive_mode}


def failures(project: dict) -> dict[str, list[tuple]]:
    """Fallas con inicio y fin, por despliegue, en la hora local del despliegue."""
    out: dict[str, list[tuple]] = {}
    for f in project.get("fallas", []):
        a, b = parse_local(f.get("inicio")), parse_local(f.get("fin"))
        if a and b:
            out.setdefault(f.get("despliegue_id"), []).append((a, b))
    return out


def in_failure(fails: dict, o: dict) -> bool:
    """La camara figura sin funcionar en ese momento. El instante exacto del corte cuenta como funcionando."""
    t = o.get("_inicio")
    return t is not None and any(a < t.replace(tzinfo=None) < b for a, b in fails.get(o.get("despliegue_id"), ()))


def _contains(intervals, t) -> bool:
    if intervals and intervals[0][0].tzinfo is None:
        t = t.replace(tzinfo=None)
    return any(a <= t <= b for a, b in intervals)


def working(act: dict, deployment: str, t) -> bool:
    """El despliegue tiene esfuerzo documentado en ese momento."""
    return _contains((act["despliegues"].get(deployment) or {}).get("activo", []), t)


def summary(project: dict, **filt) -> dict:
    act = active_intervals(project, **filt)
    per_dep = {k: round(_hours(v["activo"]), 2) for k, v in act["despliegues"].items()}
    by_station: dict[str, list] = {}
    for v in act["despliegues"].values():
        by_station.setdefault(v["estacion_id"], []).extend(v["activo"])
    per_station = {k: round(_hours(_union(v)), 2) for k, v in by_station.items()}
    calculable = bool(per_dep) and not act["pendientes"]
    return {
        "horas_despliegue": per_dep, "horas_estacion": per_station,
        "dias_camara": round(sum(per_dep.values()) / 24, 3) if per_dep else None,
        "dias_estacion": round(sum(per_station.values()) / 24, 3) if per_station else None,
        "calculable": calculable, "parcial": bool(per_dep) and bool(act["pendientes"]),
        "pendientes": act["pendientes"], "sin_zona_horaria": act["sin_zona_horaria"],
        "fallas_abiertas": [f["id"] for f in project.get("fallas", []) if not (parse_local(f.get("inicio")) and parse_local(f.get("fin")))],
        "_act": act,
    }


def detection_rate(events: int, days: float | None) -> float | None:
    """Eventos independientes por 100 dias de esfuerzo. Sin esfuerzo valido no se calcula."""
    if not days or days <= 0:
        return None
    return round(100.0 * events / days, 3)


def occasions(project: dict, act: dict, days: int | None = None, start=None) -> list[tuple]:
    pol = project["politicas"]["ocasion"]
    days = int(days or pol.get("dias") or 1)
    ivs = [iv for v in act["despliegues"].values() for iv in v["activo"]]
    if not ivs:
        return []
    first = min(a for a, _ in ivs)
    last = max(b for _, b in ivs)
    s0 = parse_local(start or pol.get("inicio"))
    if s0 is not None and first.tzinfo is not None:
        s0 = s0.replace(tzinfo=first.tzinfo)
    origin = s0 or first.replace(hour=0, minute=0, second=0, microsecond=0)
    out, t, i = [], origin, 0
    while t < last and i < 5000:
        out.append((i + 1, t, t + dt.timedelta(days=days)))
        t += dt.timedelta(days=days)
        i += 1
    return out


def detection_history(project: dict, act: dict, observations: list[dict], media: list[dict], taxa: list[str],
                      days: int | None = None, unverified=(), complete: bool = True) -> dict:
    """observations y media: todo el alcance (fechas, camaras...), sin filtrar por revision. unverified: ids de archivos con
    animales sin verificar. complete=False: no se conocen todos los archivos, asi que nunca hay ceros."""
    pol = project["politicas"]["ocasion"]
    occ = occasions(project, act, days)
    span = int(days or pol.get("dias") or 1)
    per_day = float(pol["horas_minimas"] if pol.get("horas_minimas") is not None else 12)
    need = per_day * span
    by_station: dict[str, list] = {}
    for v in act["despliegues"].values():
        by_station.setdefault(v["estacion_id"], []).extend(v["activo"])
    by_station = {st: _union(ivs) for st, ivs in by_station.items()}
    naive_mode = act["sin_zona_horaria"]
    starts = [a for _, a, _ in occ]

    def cell(x):
        """(estacion, ocasion) del archivo u observacion; None si no cae en ninguna."""
        t, st = x.get("_inicio"), x.get("estacion_id")
        if t is None or st not in by_station or not occ:
            return None
        t = _norm(t, naive_mode)
        if t.tzinfo is None and starts[0].tzinfo is not None:
            t = t.replace(tzinfo=starts[0].tzinfo)
        i = bisect.bisect_right(starts, t) - 1
        return (st, occ[i][0]) if i >= 0 and t < occ[i][2] else None

    unverified = set(unverified)
    files, species, unplaced = set(), set(), 0
    for m in media:
        raw, crops = m.get("revision") in ("pendiente", "sin_procesar"), m.get("id") in unverified
        if raw or crops:
            c = cell(m)
            if c:
                (files if raw else species).add(c)
            elif m.get("_inicio") is None or not m.get("estacion_id"):
                unplaced += 1
    species |= {cell(o) for o in observations if o.get("revision_incompleta")}
    hits, stray = set(), set()
    for o in observations:
        c = cell(o)
        if c:
            on = (working(act, o["despliegue_id"], o["_inicio"]) if o.get("despliegue_id")
                  else _contains(by_station[c[0]], o["_inicio"]))
            (hits if on else stray).add(c + (o["taxon_clave"],))

    rows, whole = [], []
    for st, ivs in sorted(by_station.items()):
        for n, a, b in occ:
            eff = _hours(_clip(ivs, a, b))
            key = (st, n)
            if eff <= 0:
                lack = "sin esfuerzo operativo documentado"
            elif eff + 1e-6 < need:
                lack = f"funcionó {eff:.1f} h de las {need:g} h mínimas"
            elif key in files:
                lack = "archivos pendientes de revisión"
            elif key in species:
                lack = "especies sin verificar"
            elif not complete:
                lack = "no se conocen todos los archivos de la cámara"
            else:
                lack = ""
                whole.append([st, n])
            for tx in taxa:
                if key + (tx,) in hits:
                    val, why = 1, ""
                elif key + (tx,) in stray:
                    val, why = None, "hay un registro cuando la cámara figura sin funcionar: corrija las fechas"
                else:
                    val, why = (None, lack) if lack else (0, "")
                rows.append({"estacion_id": st, "ocasion": n, "inicio": a.isoformat(timespec="seconds"),
                             "fin": b.isoformat(timespec="seconds"), "taxon_clave": tx, "valor": val,
                             "motivo_na": why, "horas_esfuerzo": round(eff, 2)})
    return {"ocasiones": [{"n": n, "inicio": a.isoformat(timespec="seconds"), "fin": b.isoformat(timespec="seconds")}
                          for n, a, b in occ], "celdas": rows, "completas": whole,
            "por_corregir": sorted({(st, tx) for st, _, tx in stray}), "pendientes_sin_ubicar": unplaced,
            "criterio": {"dias": span, "horas_minimas": per_day, "inicio": pol.get("inicio"), "version": pol.get("version", 1)}}

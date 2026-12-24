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
  1  hay al menos una observacion revisada del taxon en la estacion durante la ocasion;
  0  la estacion estuvo operativa en la ocasion (esfuerzo documentado > 0) y todos sus archivos de ese periodo
     estan revisados, sin el taxon. No significa ausencia biologica;
  NA sin esfuerzo conocido, falla que cubre toda la ocasion, archivos pendientes de revision o datos incompletos.
"""

from __future__ import annotations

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


def detection_history(project: dict, act: dict, observations: list[dict], media: list[dict],
                      taxa: list[str], days: int | None = None) -> dict:
    occ = occasions(project, act, days)
    by_station: dict[str, list] = {}
    for v in act["despliegues"].values():
        by_station.setdefault(v["estacion_id"], []).extend(v["activo"])
    naive_mode = act["sin_zona_horaria"]

    def t(d):
        return _norm(d, naive_mode)

    pend_media = [m for m in media if m.get("estacion_id") and m.get("_inicio") is not None and
                  m.get("revision") in ("pendiente", "sin_procesar")]
    pend_obs = [o for o in observations if o.get("revision_incompleta") and o.get("_inicio") is not None]
    rows = []
    for st, ivs in sorted(by_station.items()):
        ivs = _union(ivs)
        for n, a, b in occ:
            eff = _hours(_clip(ivs, a, b))
            pending = any(m["estacion_id"] == st and a <= t(m["_inicio"]) < b for m in pend_media) or \
                any(o.get("estacion_id") == st and a <= t(o["_inicio"]) < b for o in pend_obs)
            for tx in taxa:
                hit = any(o.get("estacion_id") == st and o["taxon_clave"] == tx and o.get("_inicio") is not None and
                          a <= t(o["_inicio"]) < b for o in observations)
                if hit:
                    val, why = 1, ""
                elif eff <= 0:
                    val, why = None, "sin esfuerzo operativo documentado"
                elif pending:
                    val, why = None, "archivos pendientes de revisión"
                else:
                    val, why = 0, ""
                rows.append({"estacion_id": st, "ocasion": n, "inicio": a.isoformat(timespec="seconds"),
                             "fin": b.isoformat(timespec="seconds"), "taxon_clave": tx, "valor": val,
                             "motivo_na": why, "horas_esfuerzo": round(eff, 2)})
    return {"ocasiones": [{"n": n, "inicio": a.isoformat(timespec="seconds"), "fin": b.isoformat(timespec="seconds")}
                          for n, a, b in occ], "celdas": rows}

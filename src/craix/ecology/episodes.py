"""
Episodios independientes (registros independientes) por estacion y taxon.

Politica (versionada en proyecto.json -> politicas.episodio):
  * Se agrupan observaciones revisadas del MISMO taxon y la MISMA estacion (o despliegue, si la estacion no
    integra camaras pareadas). Nunca se mezclan especies ni estaciones distintas, ni despliegues de campañas
    diferentes. Otra especie que aparezca en medio NO cierra el episodio.
  * modo «encadenado» (por defecto): empieza un episodio nuevo cuando
        inicio(siguiente observacion) - fin(episodio en curso) >= umbral
    y el fin del episodio pasa a ser el maximo fin observado. Encadenar registros consecutivos puede producir
    episodios largos (p. ej. 10:00, 10:20, 10:40 con 30 min es UN episodio de 40 min).
  * modo «anclado»: empieza uno nuevo cuando inicio(siguiente) - inicio(primera del episodio) >= umbral
    (10:00, 10:20, 10:40 con 30 min son DOS episodios).
  * Una falla confirmada del despliegue entre dos observaciones corta el episodio.
  * Observaciones sin hora, fuera de un despliegue o dentro de una falla no entran (se informan).
No se suman maximos de varios archivos como animales unicos: el grupo de un episodio es el MAXIMO del conteo
revisado por taxon entre sus archivos (medida conservadora del grupo observado, no tamaño de poblacion).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json

from .dataset import origin, together
from .effort import failures, in_failure


def policy_hash(policy: dict) -> str:
    return hashlib.sha1(json.dumps(policy, sort_keys=True).encode()).hexdigest()[:8]


def _naive(d):
    return d.replace(tzinfo=None) if isinstance(d, dt.datetime) and d.tzinfo else d


def build(observations: list[dict], project: dict, threshold_min: float | None = None,
          mode: str | None = None) -> dict:
    pol = dict(project["politicas"]["episodio"])
    if threshold_min is not None:
        pol["umbral_min"] = threshold_min
    if mode:
        pol["modo"] = mode
    thr = dt.timedelta(minutes=float(pol["umbral_min"]))
    anchored = pol["modo"] == "anclado"
    stations = {s["id"]: s for s in project.get("estaciones", [])}
    fails = failures(project)
    groups: dict[tuple, list[dict]] = {}
    excluded = {"sin_hora": 0, "sin_despliegue": 0, "en_falla": 0}
    for o in observations:
        if o.get("_inicio") is None:
            excluded["sin_hora"] += 1
            continue
        if not o.get("despliegue_id"):
            excluded["sin_despliegue"] += 1
            continue
        if in_failure(fails, o):
            excluded["en_falla"] += 1
            continue
        st = stations.get(o.get("estacion_id")) or {}
        pair = bool(o.get("estacion_id")) and (st.get("integrar_pareadas") or pol.get("integrar_pareadas"))
        unit = ("EST", o["estacion_id"], o.get("campana_id")) if pair else ("DSP", o["despliegue_id"], None)
        groups.setdefault(unit + (o["taxon_clave"],), []).append(o)

    h = policy_hash({k: pol[k] for k in ("umbral_min", "modo", "integrar_pareadas")})
    episodes = []
    for key, obs in groups.items():
        mixed = len({o["_inicio"].tzinfo is None for o in obs}) > 1     # despliegues con y sin zona horaria
        norm = _naive if mixed else (lambda d: d)
        obs.sort(key=lambda o: (norm(o["_inicio"]), o["id"]))
        cur = None
        for o in obs:
            start, end = norm(o["_inicio"]), norm(o["_fin"] or o["_inicio"])
            new = cur is None
            if cur is not None:
                ref = cur["_first"] if anchored else cur["_end"]
                gap = start - ref
                broken = any(_naive(cur["_end"]) <= b and a <= _naive(start)
                             for a, b in fails.get(o["despliegue_id"], []))
                new = gap >= thr or broken
            if new:
                cur = {"_first": start, "_end": end, "miembros": [], "_obs": []}
                episodes.append((key, cur))
            cur["_end"] = max(cur["_end"], end)
            cur["miembros"].append(o["id"])
            cur["_obs"].append(o)
    out = []
    for key, e in episodes:
        obs = e["_obs"]
        counts = [o["conteo_taxon"] for o in obs if o.get("conteo_taxon") is not None]
        overl = [o["recorridos_solapados"] for o in obs if o.get("recorridos_solapados") is not None]
        top = {o.get("conteo_fuente") for o in obs if counts and o.get("conteo_taxon") == max(counts)}
        names = {n for o in obs for n in (o.get("revisor") or "").split("; ") if n}
        o0 = obs[0]
        eid = "EPI-" + hashlib.sha1(f"{h}|{'|'.join(str(k) for k in key)}|{o0['id']}".encode()).hexdigest()[:10].upper()
        out.append({
            "id": eid, "unidad": key[0], "estacion_id": o0.get("estacion_id"), "estacion": o0.get("estacion", ""),
            "despliegues": sorted({o["despliegue_id"] for o in obs}), "camaras": sorted({o["camara"] for o in obs}),
            "campana_id": o0.get("campana_id"),
            "taxon_clave": key[-1], "taxon": o0["taxon"], "rango": o0["rango"],
            "nombre_cientifico": o0["nombre_cientifico"], "nombre_comun": o0["nombre_comun"],
            "inicio": e["_first"].isoformat(timespec="seconds"), "fin": e["_end"].isoformat(timespec="seconds"),
            "duracion_min": round((e["_end"] - e["_first"]).total_seconds() / 60, 1),
            "_inicio": e["_first"], "_fin": e["_end"],
            "miembros": e["miembros"], "archivos": [o["media_id"] for o in obs], "n_archivos": len(obs),
            "recortes": sum(o["recortes"] for o in obs), "recorridos": sum(o["recorridos"] for o in obs),
            "grupo_max_revisado": max(counts) if counts else None,
            "grupo_max_fuente": "" if not top else "revisado" if "revisado" in top else sorted(top)[0],
            "grupo_archivos_con_conteo": len(counts),
            "verificacion": together(o.get("verificacion") or "sin_nombre" for o in obs),
            "revisor": "; ".join(sorted({n for n in names if origin(n) == "persona"} or names)),
            "recorridos_solapados_max": max(overl) if overl else None,
            "fecha_estimada": any(o.get("fecha_estimada") for o in obs),
        })
    out.sort(key=lambda e: (e["_inicio"].replace(tzinfo=None), e["id"]))
    return {"politica": {**pol, "hash": h}, "episodios": out, "excluidas": excluded}


def sensitivity(observations: list[dict], project: dict) -> list[dict]:
    """Eventos por taxon con cada umbral de sensibilidad (15/30/60 min por defecto)."""
    pol = project["politicas"]["episodio"]
    rows = {}
    for thr in pol.get("sensibilidad") or [15, 30, 60]:
        res = build(observations, project, threshold_min=thr)
        for e in res["episodios"]:
            r = rows.setdefault(e["taxon_clave"], {"taxon": e["taxon"], "rango": e["rango"]})
            r[str(thr)] = r.get(str(thr), 0) + 1
    return sorted(rows.values(), key=lambda r: r["taxon"])

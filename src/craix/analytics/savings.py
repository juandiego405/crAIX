"""
Ahorro estimado de trabajo humano.

    T_manual = SUMA(N_categoria x segundos_categoria) + tiempo manual adicional del lote (tareas por lote)
    Horas manuales equivalentes = T_manual / 3600
    Horas-persona ahorradas = horas manuales equivalentes - horas humanas registradas con crAIX
    Porcentaje de ahorro = horas-persona ahorradas / horas manuales equivalentes x 100

* La unidad es el ARCHIVO ORIGINAL unico (video o imagen); recortes, cuadros, trayectorias e individuos no se
  cuentan como archivos. La categoria del archivo con animales ya incluye identificar y contar.
* «Ahorro del trabajo completado» solo incluye archivos con el flujo terminado y verificado: sin animales =
  revision confirmada; con animales = revision confirmada y todos sus individuos con la especie verificada.
* El «trabajo manual equivalente del lote completo» (con pendientes) se muestra aparte: es potencial, no ahorro.
* Sin sesiones de tiempo humano no hay ahorro neto («Tiempo humano no registrado»); nunca se asume cero.
* Se conservan los resultados negativos; con denominador cero el porcentaje es «No calculable».
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from ..review.service import WITH, ReviewService
from ..storage import detections_json
from . import human_time
from .baseline import UNITS, match
from .references import PROVENANCE

H = 3600.0


def _n(x: float, d: int = 0) -> str:
    """Numero con miles «.» y decimales «,» (como se escribe en Colombia)."""
    s = f"{x:,.{d}f}"
    return s.replace(",", "§").replace(".", ",").replace("§", ".")


def _duration(path: Path) -> float | None:
    try:
        import cv2
        cap = cv2.VideoCapture(str(path))
        n, fps = cap.get(cv2.CAP_PROP_FRAME_COUNT), cap.get(cv2.CAP_PROP_FPS)
        cap.release()
        if n and fps and n > 0 and fps > 0:
            return round(n / fps, 2)
    except Exception:
        pass
    try:
        from ..storage.metadata import media_details
        d = media_details(path).get("duracion_s")
        return float(d) if d not in ("", None) else None
    except Exception:
        return None


def _file_facts(folder: Path, items: list[dict], records: dict, cache: dict) -> bool:
    """Duracion (videos) y fecha de captura de cada archivo, con cache por camara/nombre."""
    changed = False
    for it in items:
        f = folder / it["id"]
        key = f"{it['camera']}/{it['name']}"
        try:
            st = f.stat()
            sig = [st.st_size, int(st.st_mtime)]
        except OSError:
            sig = None
        c = cache.get(key)
        if not c or c.get("sig") != sig:
            rec = records.get(detections_json._norm(f))
            ts = next((a.get("timestamp") for a in ReviewService.animals_of(rec) if a.get("timestamp")), None)
            if not ts and sig:
                try:
                    from ..storage.metadata import capture_timestamp
                    ts = capture_timestamp(f, it["kind"])[0].isoformat(timespec="seconds")
                except Exception:
                    ts = dt.datetime.fromtimestamp(sig[1]).isoformat(timespec="seconds")
            c = {"sig": sig, "dur": _duration(f) if it["kind"] == "video" and sig else None, "fecha": ts}
            cache[key] = c
            changed = True
        it["_dur"], it["_fecha"] = c.get("dur"), c.get("fecha")
    return changed


def compute(review: ReviewService, species, folder: Path, baseline: dict, filters: dict | None = None,
            now: float | None = None) -> dict:
    filters = {k: v for k, v in (filters or {}).items() if v}
    # corridas de la Etapa 1 anteriores al registro de tiempos: se recuperan de _craix_logs
    human_time.backfill_runs(folder, review.settings.output.get("logs_folder", "_craix_logs"))
    tdata = human_time.current(folder)

    # ---- archivos originales unicos
    seen, items = set(), []
    for it in review.list_items(folder)["items"]:
        if it["id"] in seen:
            continue
        seen.add(it["id"])
        items.append(it)
    path = folder / review.settings.output["detections_json"]
    records = {detections_json._norm(r.get("video_filepath", "")): r
               for r in (detections_json.load(path) if path.exists() else [])}
    if _file_facts(folder, items, records, tdata.setdefault("duraciones", {})):
        try:
            human_time.save(folder, {**human_time.load(folder), "duraciones": tdata["duraciones"]})
        except Exception:
            pass

    sp_items = species.list_items(folder)["items"]
    by_file: dict[str, list] = {}
    for s in sp_items:
        by_file.setdefault(s["video_id"], []).append(s)

    cats = baseline["categorias"]
    rows = []
    for it in items:
        tipo = "video" if it["kind"] == "video" else "imagen"
        fecha = (it.get("_fecha") or "")[:10]
        if filters.get("camara") and it["camera"] != filters["camara"]:
            continue
        if filters.get("desde") and (not fecha or fecha < filters["desde"]):
            continue
        if filters.get("hasta") and (not fecha or fecha > filters["hasta"]):
            continue
        animales = it["category"] == WITH
        reviewed = it["status"] != "pendiente"
        rec = records.get(detections_json._norm(folder / it["id"]))
        crops = sum(1 for a in ReviewService.animals_of(rec) if a.get("roi_filepath") and Path(a["roi_filepath"]).exists())
        sp = by_file.get(it["id"], [])
        crops = max(crops, len(sp))          # recortes del archivo (cada uno es un individuo, no otro archivo)
        if not reviewed:
            done, why = False, "Pendiente de revisión"
        elif not animales:
            done, why = True, ""
        elif not crops:
            done, why = False, "Con animales pero sin recortes para identificar"
        elif len(sp) < crops:
            done, why = False, "Especie sin identificar"
        elif any(s["status"] == "pendiente" for s in sp):
            done, why = False, "Especie sin verificar"
        else:
            done, why = True, ""
        individuos = it.get("count_final") or it.get("count_model")
        cat = match(cats, tipo, animales, it.get("_dur"), individuos)
        taxa = {(s.get("final") or s.get("prediction") or {}).get("etiqueta") for s in sp} - {None}
        rows.append({"id": it["id"], "camara": it["camera"], "nombre": it["name"], "tipo": tipo,
                     "duracion": it.get("_dur"), "animales": animales, "individuos": individuos,
                     "fecha": it.get("_fecha"), "categoria": cat["id"] if cat else None,
                     "categoria_nombre": cat["nombre"] if cat else "Sin categoría",
                     "segundos": float(cat["segundos"]) if cat else None,
                     "completo": done, "motivo": why, "taxa": sorted(taxa),
                     "fuente_categoria": "revisión humana" if reviewed else "modelo (sin revisar)"})

    filtered = bool(filters)

    def block(sel: list[dict], all_done: bool) -> dict:
        per_cat = []
        for c in cats:
            n = sum(1 for r in sel if r["categoria"] == c["id"])
            if n:
                per_cat.append({"id": c["id"], "nombre": c["nombre"], "archivos": n, "segundos": float(c["segundos"]),
                                "subtotal": n * float(c["segundos"]), "procedencia": c["procedencia"],
                                "procedencia_txt": PROVENANCE.get(c["procedencia"], c["procedencia"]),
                                "referencia": c.get("referencia"), "seccion": c.get("seccion", "")})
        files_s = sum(p["subtotal"] for p in per_cat)
        species_n = len({t for r in sel for t in r["taxa"]})
        cams_n = len({r["camara"] for r in sel})
        tasks = []
        for t in baseline.get("tareas_lote") or []:
            unit = t["unidad"]
            times = {"lote": 1 if sel else 0, "especie": species_n, "camara": cams_n}[unit]
            ok, why = True, ""
            if unit == "lote" and filtered:
                ok, why = False, "Tarea de todo el lote: no se puede atribuir al subconjunto filtrado."
            elif unit == "lote" and not all_done:
                ok, why = False, "Se cuenta cuando todo el lote esté completado."
            sub = times * float(t["segundos"]) if ok else 0.0
            tasks.append({"nombre": t["nombre"], "unidad": unit, "unidad_txt": UNITS[unit], "veces": times,
                          "segundos": float(t["segundos"]), "subtotal": sub, "incluida": ok, "motivo": why,
                          "procedencia": t.get("procedencia", "supuesto")})
        tasks_s = sum(t["subtotal"] for t in tasks)
        total = files_s + tasks_s
        return {"archivos": len(sel), "sin_categoria": sum(1 for r in sel if r["categoria"] is None),
                "por_categoria": per_cat, "segundos_archivos": files_s, "tareas": tasks, "segundos_tareas": tasks_s,
                "t_manual": total, "horas_manual": total / H, "especies": species_n, "camaras": cams_n}

    completed = [r for r in rows if r["completo"]]
    all_done = bool(rows) and len(completed) == len(rows)
    done_block = block(completed, all_done)
    lot_block = block(rows, True)
    lot_block["pendientes"] = len(rows) - len(completed)

    # ---- tiempo humano (horas-persona) y procesamiento automatico
    tot = human_time.totals(tdata, now)
    human_s = tot["total_s"]
    registered = tot["sesiones"] > 0 and human_s > 0
    runs = tdata.get("procesamiento") or []
    proc_s = human_time.processing_seconds(runs)
    starts = [x for x in [tot["inicio"]] + [r["inicio"] for r in runs] if x]
    ends = [x for x in [tot["fin"]] + [r["fin"] for r in runs] if x]
    elapsed = (max(ends) - min(starts)) if starts and ends else None

    # ---- ahorro
    hm = done_block["horas_manual"]
    hh = human_s / H
    saving = {"calculable": False, "horas": None, "porcentaje": None, "motivo": ""}
    if not registered:
        saving["motivo"] = "Tiempo humano no registrado: no se puede afirmar un ahorro neto."
    elif filtered:
        saving["motivo"] = ("El tiempo humano está registrado para toda la carpeta y no se puede atribuir al "
                            "subconjunto filtrado.")
    else:
        saving.update(calculable=True, horas=hm - hh)
        if hm > 0:
            saving["porcentaje"] = (hm - hh) / hm * 100
        else:
            saving["motivo"] = "No calculable: no hay trabajo manual equivalente completado (denominador cero)."

    scenarios = []
    for e in baseline.get("escenarios") or []:
        f = float(e["factor"])
        m = hm * f
        s_h = (m - hh) if saving["calculable"] else None
        scenarios.append({"nombre": e["nombre"], "factor": f, "horas_manual": m, "ahorro_horas": s_h,
                          "porcentaje": (s_h / m * 100) if s_h is not None and m > 0 else None})

    used = {c["id"] for c in done_block["por_categoria"]} or {c["id"] for c in cats}
    prov = {c["procedencia"] for c in cats if c["id"] in used}
    state = "calibrada" if prov == {"medicion"} else ("mixta" if "medicion" in prov else "supuesta")
    title = ("Comparación con línea base manual medida" if state == "calibrada"
             else "Ahorro estimado bajo supuestos configurables")

    warnings = []
    unk = [r for r in rows if r["categoria"] is None]
    if unk:
        nodur = sum(1 for r in unk if r["tipo"] == "video" and r["duracion"] is None)
        warnings.append(f"{len(unk)} archivo(s) no encajan en ninguna categoría de la línea base y no se suman "
                        f"(por ejemplo, videos más largos que los rangos definidos)"
                        + (f"; {nodur} sin duración legible" if nodur else "") + ". Agregue una categoría para incluirlos.")
    if not registered:
        warnings.append("Tiempo humano no registrado: use «Tiempo humano» (arriba) para cronometrar o registrar las sesiones.")
    if filtered:
        warnings.append("Con filtros, el tiempo humano, el procesamiento y las tareas de todo el lote no se pueden "
                        "atribuir al subconjunto: se muestran sin calcular el ahorro.")
    if lot_block["pendientes"]:
        warnings.append(f"{lot_block['pendientes']} archivo(s) siguen pendientes: no entran en el ahorro conseguido.")
    if registered and lot_block["pendientes"]:
        warnings.append("El tiempo humano registrado incluye trabajo sobre archivos aún pendientes, así que el ahorro "
                        "del trabajo completado puede quedar subestimado.")
    if state != "calibrada":
        warnings.append("Línea base sin calibrar: los tiempos por archivo son supuestos operativos configurables, "
                        "no promedios científicos.")

    formula = [
        "T_manual = SUMA(N_categoría × segundos_categoría) + tiempo manual adicional del lote",
        "T_manual = " + (" + ".join(f"{p['archivos']} × {_n(p['segundos'], 2)} s" for p in done_block["por_categoria"]) or "0")
        + (f" + {_n(done_block['segundos_tareas'])} s de tareas por lote" if done_block["segundos_tareas"] else "")
        + f" = {_n(done_block['t_manual'])} s",
        f"Horas manuales equivalentes = {_n(done_block['t_manual'])} s / 3600 = {_n(hm, 2)} h",
        "Horas-persona ahorradas = horas manuales equivalentes − horas humanas registradas"
        + (f" = {_n(hm, 2)} − {_n(hh, 2)} = {_n(hm - hh, 2)} h" if saving["calculable"] else ": no calculable"),
        "Porcentaje de ahorro = horas-persona ahorradas / horas manuales equivalentes × 100"
        + (f" = {_n(saving['porcentaje'], 2)} %" if saving["porcentaje"] is not None else ": no calculable"),
    ]

    return {
        "titulo": title, "estado_linea_base": state,
        "linea_base": {"version": baseline.get("version"), "fecha": baseline.get("fecha"),
                       "cambio": baseline.get("cambio"), "alcance": baseline.get("alcance_tareas")},
        "filtros": filters, "filtrado": filtered,
        "completado": done_block, "lote": lot_block,
        "humano": {"registrado": registered, "segundos": human_s, "horas": hh, "atribuible": not filtered,
                   "por_persona": tot["por_persona"], "por_actividad": tot["por_actividad"],
                   "actividades": human_time.ACTIVITIES, "solapado_s": tot["solapado_s"], "sesiones": tot["sesiones"]},
        "ahorro": saving, "escenarios": scenarios,
        "procesamiento": {"segundos": proc_s, "corridas": len(runs), "atribuible": not filtered,
                          "detalle": [{"etapa": r.get("etapa"), "inicio": r.get("inicio"), "segundos": r.get("segundos"),
                                       "archivos": r.get("archivos"), "camaras": r.get("camaras") or [],
                                       "estado": r.get("estado"), "dispositivo": r.get("dispositivo") or "",
                                       "origen": r.get("origen") or "registrado al terminar"} for r in runs]},
        "transcurrido": {"segundos": elapsed, "inicio": min(starts) if starts else None, "fin": max(ends) if ends else None},
        "avisos": warnings, "formula": formula, "archivos": rows,
        # los mismos numeros, para escribir la formula como ecuacion en la interfaz
        "formula_valores": {"terminos": [[p["archivos"], p["segundos"]] for p in done_block["por_categoria"]],
                            "tareas_s": done_block["segundos_tareas"], "t_manual": done_block["t_manual"],
                            "h_manual": hm, "h_humano": hh if registered else None,
                            "h_ahorro": (hm - hh) if saving["calculable"] else None,
                            "porcentaje": saving["porcentaje"]},
        "camaras": sorted({it["camera"] for it in items}),
    }

"""
Reporte del ahorro de trabajo humano: instantanea (JSON) y libro de Excel descargable.

Cada reporte guarda una copia de la linea base usada (version, tiempos, procedencias), de los archivos incluidos
con su categoria, de las sesiones de tiempo humano y de las corridas automaticas, mas las referencias y la
formula, para que cualquier persona pueda reconstruir el calculo. Se guardan en <carpeta>/_craix_reportes/.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

from ..storage.tables import to_xlsx_book
from . import human_time
from .baseline import UNITS
from .references import PROVENANCE, REFERENCES, RULES

FOLDER = "_craix_reportes"


def _ts(x):
    return dt.datetime.fromtimestamp(x).isoformat(sep=" ", timespec="seconds") if x else ""


def _r(x, d=2):
    return None if x is None else round(float(x), d)


def save(folder: Path, result: dict, baseline: dict) -> dict:
    out = Path(folder) / FOLDER
    out.mkdir(exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    name = f"ahorro_trabajo_{stamp}"
    snapshot = {
        "generado": dt.datetime.now().isoformat(timespec="seconds"),
        "carpeta": str(folder),
        "resultado": result,
        "linea_base": {k: v for k, v in baseline.items() if k != "historial"},
        "tiempo_humano": human_time.current(folder),
        "referencias": REFERENCES, "reglas": RULES,
    }
    (out / f"{name}.json").write_text(json.dumps(snapshot, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    (out / f"{name}.xlsx").write_bytes(workbook(snapshot))
    return {"nombre": name, "carpeta": str(out)}


def list_reports(folder: Path) -> list[dict]:
    out = Path(folder) / FOLDER
    if not out.is_dir():
        return []
    return [{"nombre": p.stem, "fecha": dt.datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec="seconds")}
            for p in sorted(out.glob("ahorro_trabajo_*.xlsx"), reverse=True)]


def path_of(folder: Path, name: str) -> Path:
    if not re.fullmatch(r"ahorro_trabajo_\d{8}_\d{6}", name or ""):
        raise ValueError("Reporte no válido.")
    p = Path(folder) / FOLDER / f"{name}.xlsx"
    if not p.exists():
        raise FileNotFoundError("El reporte ya no existe.")
    return p


def workbook(snap: dict) -> bytes:
    r, lb = snap["resultado"], snap["linea_base"]
    done, lot, hum, sav = r["completado"], r["lote"], r["humano"], r["ahorro"]
    acts = human_time.ACTIVITIES
    resumen = [
        ["Título", r["titulo"], "", ""],
        ["Carpeta madre (campaña)", snap["carpeta"], "", ""],
        ["Filtros", ", ".join(f"{k}: {v}" for k, v in r["filtros"].items()) or "Ninguno", "", ""],
        ["Generado", snap["generado"], "", ""],
        ["Línea base", f"versión {lb.get('version')} · {lb.get('fecha')}", "",
         f"Estado: {r['estado_linea_base']} · {lb.get('cambio')}"],
        ["Alcance de tareas comparado", lb.get("alcance_tareas"), "", ""],
        ["Archivos completados (flujo terminado y verificado)", done["archivos"], "archivos", ""],
        ["Archivos completados sin categoría (no sumados)", done["sin_categoria"], "archivos", ""],
        ["Trabajo manual equivalente estimado (completado)", _r(done["t_manual"], 0), "s", f"{_r(done['horas_manual'])} h"],
        ["Tiempo humano registrado con crAIX", _r(hum["segundos"], 0) if hum["registrado"] else "No registrado",
         "s", f"{_r(hum['horas'])} h" if hum["registrado"] else ""],
        ["Horas-persona ahorradas", _r(sav["horas"]) if sav["horas"] is not None else "No calculable", "h", sav["motivo"]],
        ["Porcentaje de ahorro", _r(sav["porcentaje"]) if sav["porcentaje"] is not None else "No calculable", "%", ""],
        ["Procesamiento automático (no es trabajo humano)", _r(r["procesamiento"]["segundos"], 0), "s",
         f"{r['procesamiento']['corridas']} corridas"],
        ["Tiempo total transcurrido", _r(r["transcurrido"]["segundos"], 0) if r["transcurrido"]["segundos"] else "",
         "s", f"{_ts(r['transcurrido']['inicio'])} → {_ts(r['transcurrido']['fin'])}"],
        ["Trabajo manual equivalente del lote completo (incluye pendientes; potencial, no conseguido)",
         _r(lot["t_manual"], 0), "s", f"{lot['archivos']} archivos, {lot['pendientes']} pendientes"],
    ] + [["Aviso", w, "", ""] for w in r["avisos"]]
    sheets = [("Resumen", ["Concepto", "Valor", "Unidad", "Nota"], resumen)]

    sheets.append(("Fórmula", ["Paso"], [[f] for f in r["formula"]]))

    cat_rows = []
    for name, blk in (("Completado", done), ("Lote completo", lot)):
        for p in blk["por_categoria"]:
            cat_rows.append([name, p["nombre"], p["archivos"], p["segundos"], p["subtotal"], p["procedencia_txt"],
                             p.get("referencia") or "", p.get("seccion") or ""])
        for t in blk["tareas"]:
            cat_rows.append([name, f"Tarea por lote: {t['nombre']} ({t['unidad_txt']})", t["veces"], t["segundos"],
                             t["subtotal"], PROVENANCE.get(t["procedencia"], t["procedencia"]),
                             "" if t["incluida"] else f"No incluida: {t['motivo']}", ""])
    sheets.append(("Desglose", ["Alcance", "Categoría o tarea", "Cantidad", "s por unidad", "Subtotal s",
                                "Procedencia", "Referencia / nota", "Sección"], cat_rows))

    sheets.append(("Escenarios", ["Escenario", "Factor", "Horas manuales", "Horas-persona ahorradas", "Porcentaje"],
                   [[e["nombre"], e["factor"], _r(e["horas_manual"]), _r(e["ahorro_horas"]), _r(e["porcentaje"])]
                    for e in r["escenarios"]]))

    sheets.append(("Archivos incluidos", ["Archivo", "Cámara", "Tipo", "Duración s", "Con animales", "Individuos",
                                          "Fecha", "Categoría", "s por archivo", "Completado", "Motivo", "Fuente de la categoría"],
                   [[a["id"], a["camara"], a["tipo"], a["duracion"], "sí" if a["animales"] else "no", a["individuos"],
                     a["fecha"], a["categoria_nombre"], a["segundos"], "sí" if a["completo"] else "no", a["motivo"],
                     a["fuente_categoria"]] for a in r["archivos"]]))

    sheets.append(("Línea base", ["Orden", "Id", "Categoría", "Tipo", "Con animales", "Duración mín s", "Duración máx s",
                                  "Individuos mín", "s por archivo", "Procedencia", "Referencia", "Sección",
                                  "Tareas incluidas", "Tareas excluidas", "Herramienta", "Medición (fecha, n, experiencia)"],
                   [[i + 1, c["id"], c["nombre"], c["tipo"], "sí" if c["animales"] else "no", c.get("dur_min"),
                     c.get("dur_max"), c.get("ind_min"), c["segundos"], PROVENANCE.get(c["procedencia"]),
                     c.get("referencia") or "", c.get("seccion") or "", c.get("tareas_incluidas"),
                     c.get("tareas_excluidas"), c.get("herramienta"),
                     (f"{c['medicion'].get('fecha')} · n={c['medicion'].get('n')} · {c['medicion'].get('archivos')} archivos · "
                      f"{c['medicion'].get('experiencia', '')}") if c.get("medicion") else ""]
                    for i, c in enumerate(lb["categorias"])]))

    sheets.append(("Tareas por lote", ["Tarea", "s por vez", "Unidad", "Procedencia", "Nota"],
                   [[t["nombre"], t["segundos"], UNITS.get(t["unidad"], t["unidad"]),
                     PROVENANCE.get(t.get("procedencia", "supuesto")), t.get("nota", "")] for t in lb.get("tareas_lote") or []]))

    sheets.append(("Mediciones", ["Categoría", "Tarea", "Persona", "Duración s", "Archivos", "s por archivo",
                                  "Herramienta", "Fecha", "Experiencia", "Nota"],
                   [[m["categoria"], m["tarea"], m["persona"], m["segundos"], m["archivos"],
                     _r(m["segundos"] / m["archivos"]), m["herramienta"], m["fecha"], m["experiencia"], m["nota"]]
                    for m in lb.get("mediciones") or []]))

    t = snap["tiempo_humano"]
    sheets.append(("Tiempo humano", ["Persona", "Actividad", "Inicio", "Fin", "Segundos", "Origen", "Estado", "Nota"],
                   [[s["persona"], acts.get(s["actividad"], s["actividad"]), _ts(a), _ts(b) if b else "(abierto)",
                     _r((b or s.get("ultimo_aviso") or a) - a, 0), "fuera de la app" if s["origen"] == "manual" else "cronómetro",
                     s["estado"], s.get("nota", "")] for s in t.get("sesiones", []) for a, b in s["intervalos"]]))

    sheets.append(("Procesamiento", ["Etapa", "Inicio", "Fin", "Segundos", "Archivos", "Cámaras", "Estado", "Dispositivo"],
                   [[p["etapa"], _ts(p["inicio"]), _ts(p["fin"]), p["segundos"], p["archivos"], ", ".join(p["camaras"]),
                     p["estado"], p.get("dispositivo", "")] for p in t.get("procesamiento", [])]))

    sheets.append(("Referencias", ["Id", "Cita", "DOI", "Sección", "Qué reporta", "Uso en crAIX"],
                   [[x["id"], x["cita"], x["doi"], x["seccion"], x["reporta"], x["uso"]] for x in REFERENCES]
                   + [["Regla", f"{i + 1}. {rule}", "", "", "", ""] for i, rule in enumerate(RULES)]))
    return to_xlsx_book(sheets)

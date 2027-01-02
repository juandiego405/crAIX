"""Estadisticas y graficas para el agente. Reutiliza impact, summary y la Analitica; nunca devuelve coordenadas."""

from __future__ import annotations

import collections
import datetime as dt
import io
from pathlib import Path

from ..ecology import metrics
from ..review import impact
from .policy import AgentError
from .store import AgentStore

KINDS = ("procesamiento", "especies", "actividad", "revision", "rendimiento")
INK, MUTED, GRID, BAR = "#0f1c22", "#61727a", "#e1e8eb", "#2b7254"      # colores de la interfaz de crAIX


def species(svc, folder: Path) -> list[dict]:
    out = []
    for e in svc.species.summary(folder)["species"]:
        t = e["species"] or {}
        out.append({"nombre_comun": t.get("nombre_comun") or "sin identificar", "nombre_cientifico": t.get("nombre_cientifico", ""),
                    "nivel": t.get("nivel"), "clase": t.get("clase"), "archivos": e["files"],
                    "individuos_registrados": e["individuals"], "verificados": e["verified"]})
    return out


def compute(svc, folder: Path, kind: str) -> dict:
    if kind == "procesamiento":
        cams = {c["camara"]: c for c in svc.stage3.cameras_status(folder)}
        return {"etapas": svc.progress(folder),
                "camaras": [{**{k: v for k, v in c.to_dict().items() if k != "path"}, **cams.get(c.name, {})}
                            for c in svc.folders.scan(folder)]}
    if kind == "especies":
        return {"especies": species(svc, folder),
                "nota": "individuos_registrados suma recortes por archivo: no es abundancia (un animal puede repetirse)."}
    if kind == "actividad":
        ds = svc.eco.dataset(folder)
        a = metrics.analyze(ds)
        act = a["actividad"]
        return {"seleccion": act["seleccion"], "n": act["n"], "horas": act["horas"], "fases": act["fases"],
                "calendario": act["calendario"], "aviso": act["aviso"], "hora_tipo": act["hora_tipo"],
                "eventos_por_especie": [{"taxon": t, "estacion": s["estacion"], "eventos": s["eventos"]}
                                        for s in a["episodios"]["tabla"] for t in [s["taxon"]]]}
    if kind == "revision":
        ps = list(AgentStore(folder).proposals().values())
        closed = [p for p in ps if p["estado"] in ("aplicada", "rechazada", "deshecha", "aprobada")]
        ok = sum(p["estado"] in ("aplicada", "aprobada") and not p.get("propuesta_ia") for p in closed)      # la especie la puso la persona
        return {"propuestas": len(ps), "por_estado": dict(collections.Counter(p["estado"] for p in ps)),
                "por_tipo": dict(collections.Counter(p["tipo"] for p in ps)),
                "criticas_pendientes": sum(p["critica"] and p["estado"] == "pendiente" for p in ps),
                "aceptacion_pct": round(100 * ok / len(closed), 1) if closed else None,
                "por_modelo": dict(collections.Counter(p["agente"]["modelo"] for p in ps)),
                "revisados_sin_hallazgos": len(AgentStore(folder).table("revisados"))}
    if kind == "rendimiento":
        return impact.compute(svc.review, svc.species, folder)
    raise AgentError(f"Tipo no valido: use {', '.join(KINDS)}.")


def _bars(title: str, note: str, rows: list[tuple[str, float]], horizontal: bool, color: str = "") -> bytes:
    from matplotlib.backends.backend_agg import FigureCanvasAgg      # sin pyplot: seguro entre hilos
    from matplotlib.figure import Figure
    n = len(rows)
    fig = Figure(figsize=(9, max(2.6, 0.38 * n + 1.5) if horizontal else 4.6), dpi=130, facecolor="white",
                 layout="constrained")
    FigureCanvasAgg(fig)
    ax = fig.add_subplot()
    names, vals = [r[0] for r in rows], [r[1] for r in rows]
    if horizontal:
        bars = ax.barh(names, vals, color=color or BAR, height=0.62)
        ax.invert_yaxis()
        ax.xaxis.grid(True, color=GRID, linewidth=0.8)
    else:
        bars = ax.bar(names, vals, color=color or BAR, width=0.8)
        ax.yaxis.grid(True, color=GRID, linewidth=0.8)
    ax.bar_label(bars, labels=[f"{v:g}" if v else "" for v in vals], padding=3, color=INK, fontsize=9)
    ax.set_axisbelow(True)
    from matplotlib.ticker import MaxNLocator
    (ax.xaxis if horizontal else ax.yaxis).set_major_locator(MaxNLocator(nbins=6, integer=True))    # son conteos
    if horizontal and n < 4:
        ax.set_ylim(3.5, -0.5)          # con una o dos filas las barras no se vuelven bloques
    for s in ("top", "right", "bottom" if horizontal else "left"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(GRID)
    ax.tick_params(colors=MUTED, length=0, labelsize=9)
    ax.set_title(title, loc="left", color=INK, fontsize=13, fontweight="bold")
    fig.supxlabel(note, color=MUTED, fontsize=8.5, x=0.01, ha="left")
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    return buf.getvalue()


def chart(svc, folder: Path, kind: str, shape: str = "") -> tuple[bytes, list, str]:
    horizontal = True
    if kind == "especies":
        rows = [(s["nombre_comun"], s["archivos"]) for s in species(svc, folder)]
        rows.sort(key=lambda r: -r[1])
        if len(rows) > 20:
            rows = rows[:20] + [(f"otras {len(rows) - 20}", sum(r[1] for r in rows[20:]))]
        title, note = "Archivos por especie", "Archivos con al menos un individuo. Incluye predicciones sin verificar."
    elif kind == "actividad":
        act = compute(svc, folder, "actividad")
        rows, horizontal = [(f"{h:02d}", v) for h, v in enumerate(act["horas"])], False
        title, note = f"Actividad por hora del día (n = {act['n']})", f"{act['seleccion']}. {act['aviso']}".strip()
    elif kind == "camaras":
        n = collections.Counter(i["camera"] for i in svc.review.list_items(folder)["items"] if i["category"] == "con_animales")
        rows, title, note = n.most_common(30), "Archivos con animales por cámara", "Hasta 30 cámaras."
    elif kind == "errores":
        r = compute(svc, folder, "rendimiento")
        d, i, s = r["detection"], r["individuals"], r["species"]
        rows = [("Falsos positivos", d["false_positive"]), ("Falsos negativos", d["false_negative"]),
                ("Individuos repetidos", i["removed"]), ("Individuos omitidos", i["manual"]),
                ("Especie precisada", s["refined"]), ("Especie sin identificar", s["unidentified"]),
                ("Especie equivocada", s["wrong"])]
        title, note = "Correcciones a los modelos", "Frente a lo que quedó registrado en la revisión."
    else:
        raise AgentError("Grafica no valida: especies, actividad, camaras o errores.")
    if not rows or not any(v for _, v in rows):
        raise AgentError("Todavia no hay datos para esa grafica.")
    if shape in ("torta", "linea"):
        from .plantilla import figure
        png = figure(title, rows, shape)
    else:
        png = _bars(title, note, rows, shape == "barras" if shape else horizontal)
    d = AgentStore(folder).root / "graficas"
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"{kind}_{dt.datetime.now():%Y%m%d_%H%M%S}.png"
    path.write_bytes(png)
    return png, rows, str(path)


def compare(svc, a: Path, b: Path) -> dict:
    """Composicion de especies de dos campañas, solo a nivel de especie."""
    def table(f):
        return {s["nombre_cientifico"]: s for s in species(svc, f) if s["nivel"] == "especie"}
    ta, tb = table(a), table(b)
    shared = sorted(set(ta) & set(tb))
    union = len(set(ta) | set(tb))
    return {"campana_a": a.name, "campana_b": b.name, "riqueza_a": len(ta), "riqueza_b": len(tb),
            "compartidas": shared, "solo_a": sorted(set(ta) - set(tb)), "solo_b": sorted(set(tb) - set(ta)),
            "jaccard": round(len(shared) / union, 3) if union else None,
            "archivos": [{"especie": k, "a": ta.get(k, {}).get("archivos", 0), "b": tb.get(k, {}).get("archivos", 0)}
                         for k in sorted(set(ta) | set(tb))],
            "sin_verificar_a": sum(s["individuos_registrados"] - s["verificados"] for s in ta.values()),
            "sin_verificar_b": sum(s["individuos_registrados"] - s["verificados"] for s in tb.values()),
            "nota": "Conteos crudos: no estan corregidos por esfuerzo de muestreo (camaras y dias activos)."}

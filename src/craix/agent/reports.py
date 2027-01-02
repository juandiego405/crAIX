"""
Consultas sobre los datos de la campaña y documentos a la medida (Excel, Word, PDF, pagina web o CSV).

La IA describe que quiere (fuente, filtros, grupos, calculos) y crAIX pone los datos: asi las cifras salen de los registros y no
de lo que el modelo recuerde, y no se gasta un token en copiar filas. Todo queda en _craix_agente/exportados.
"""

from __future__ import annotations

import base64
import csv
import datetime as dt
import html
import io
import logging
import os
import re
import subprocess
import tempfile
import zipfile
from pathlib import Path

from .files import OUT, Table, _num, _test, locate
from .policy import AI_PREFIX, AgentError
from .store import AgentStore

log = logging.getLogger("craix.agent.reports")

SOURCES = {
    "archivos": "una fila por foto o video procesado; `individuos` es el conteo vigente del archivo",
    "identificaciones": "una fila por recorte (un animal en un archivo), con su especie y quien la confirmo",
    "especies": "una fila por especie",
    "camaras": "una fila por camara",
    "decisiones": "propuestas de INGA y que decidio la persona",
}
FORMATS = ("xlsx", "docx", "pdf", "html", "csv")
CALC = ("contar", "distintos", "suma", "promedio", "minimo", "maximo")
MAX_DOC_ROWS, MAX_PHOTOS = 500, 24
HOUR = "hora"


# ------------------------------------------------------------------ fuentes
def _moment(stamp) -> dict:
    try:
        t = dt.datetime.fromisoformat(str(stamp))
        return {"fecha": t.strftime("%Y-%m-%d"), HOUR: t.hour, "mes": t.strftime("%Y-%m"), "fecha_hora": t.strftime("%Y-%m-%d %H:%M:%S")}
    except ValueError:
        return {"fecha": "", HOUR: "", "mes": "", "fecha_hora": ""}


def _by(who: str | None) -> str:
    return "" if not who else "IA" if who.startswith(AI_PREFIX) else "persona"


def _identifications(svc, folder: Path) -> list[dict]:
    out = []
    for r in svc.species.export_rows(folder):
        crop = str(r.get("recorte") or "")
        try:
            crop = Path(crop).relative_to(folder).as_posix()
        except ValueError:
            crop = Path(crop).name
        keep = {k: v for k, v in r.items() if k not in ("ruta_video", "recorte", "video", "fecha_hora_captura") and not re.fullmatch(r"(top|p)[2-5]", k)}
        out.append({"camara": r["camara"], "archivo": r["video"], **_moment(r.get("fecha_hora_captura")), "nombre_comun": "", "nombre_cientifico": "", "nivel": "",
                    **keep, "confirmado_por": _by(r.get("revisor")), "recorte": crop})
    return out


def _files(svc, folder: Path, species: set | None = None) -> list[dict]:
    kinds: dict[str, list] = {}
    exact: set[str] = set()
    for i in svc.species.list_items(folder)["items"]:
        t = i["final"] or i["prediction"] or {}
        name = t.get("nombre_comun") or "sin identificar"
        if t.get("nivel") == "especie":
            exact.add(name)
        kinds.setdefault(i["video_id"], [])
        if name not in kinds[i["video_id"]]:
            kinds[i["video_id"]].append(name)
    if species is not None:
        species |= exact
    label = {"con_animales": "con animales", "sin_animales": "sin animales"}
    return [{"camara": i["camera"], "archivo": i["id"].rsplit("/", 1)[-1], "tipo": i["kind"], "clasificacion": label.get(i["category"], i["category"]),
             "individuos": (i["count_final"] or i["count_model"] or 1) if i["category"] == "con_animales" else 0, "individuos_crAIX": i["count_model"] or "",
             "especies": ", ".join(kinds.get(i["id"], [])), **_moment(i["timestamp"]), "estado": i["status"], "revisor": i["reviewer"] or "",
             "revisado_por": _by(i["reviewer"]), "recortes": len(i["animals"]), "confianza": i["confidence"], "con_personas": "si" if i["persona"] else "no", "id": i["id"]}
            for i in svc.review.list_items(folder)["items"]]


def _cameras(svc, folder: Path) -> list[dict]:
    exact: set[str] = set()                                  # «animal» o «familia Gato» no son especies
    files, out = _files(svc, folder, exact), []
    for c in svc.folders.scan(folder):
        mine = [f for f in files if f["camara"] == c.name]
        dates = sorted(f["fecha_hora"] for f in mine if f["fecha_hora"])
        names = sorted({s for f in mine for s in f["especies"].split(", ") if s in exact})
        out.append({"camara": c.name, "sin_procesar": len(c.pending_videos) + len(c.pending_images), "procesados": len(mine),
                    "con_animales": sum(f["clasificacion"] == "con animales" for f in mine), "sin_animales": sum(f["clasificacion"] == "sin animales" for f in mine),
                    "por_revisar": sum(f["estado"] == "pendiente" for f in mine), "suma_individuos": sum(f["individuos"] for f in mine),
                    "maximo_a_la_vez": max((f["individuos"] for f in mine), default=0), "especies": len(names), "lista_especies": ", ".join(names),
                    "primera_captura": dates[0] if dates else "", "ultima_captura": dates[-1] if dates else ""})
    return out


def _decisions(folder: Path) -> list[dict]:
    out = []
    for p in AgentStore(folder).proposals().values():
        v = p.get("validacion") or {}
        out.append({"propuesta": p["id"], "tipo": p["tipo"], "titulo": p["titulo"], "camara": p["camara"] or "", "archivo": (p["archivo"] or "").rsplit("/", 1)[-1],
                    "estado": p["estado"], "nombre_comun": p["datos"].get("nombre_comun") or "", "conteo_propuesto": p["datos"].get("conteo_propuesto", ""),
                    "confianza": p["confianza"], "justificacion": p["justificacion"], "decidio": v.get("responsable") or "", "creada": p["creada"]})
    return out


def _load(svc, folder: Path, source: str) -> tuple[list[str], list[dict]]:
    if source not in SOURCES:                                # una tabla ya generada o un adjunto de la persona
        try:
            path = locate(folder, source)
        except AgentError:
            raise AgentError(f"fuente: {', '.join(SOURCES)}; o un archivo de list_generated_files o un adjunto (A-…).")
        t = Table(path)
        return t.cols, [dict(zip(t.cols, r)) for r in t.rows]
    if source == "especies":
        from . import stats
        rows = stats.species(svc, folder)
    else:
        rows = {"archivos": lambda: _files(svc, folder), "identificaciones": lambda: _identifications(svc, folder), "camaras": lambda: _cameras(svc, folder),
                "decisiones": lambda: _decisions(folder)}[source]()
    return list(dict.fromkeys(k for r in rows for k in r)), rows


# ------------------------------------------------------------------ consulta
def query(svc, folder: Path, spec: dict, cache: dict | None = None) -> tuple[list[str], list[list]]:
    """fuente + filtros + (columnas | agrupar_por + calculos) + ordenar_por + limite."""
    source = spec.get("fuente") or ""
    cache = {} if cache is None else cache
    if source not in cache:
        cache[source] = _load(svc, folder, source)
    cols, rows = cache[source]
    low = {c.lower(): c for c in cols}

    def col(name, among=None):
        found = (among or low).get(str(name or "").strip().lower())
        if found is None:
            raise AgentError(f"No hay una columna «{name}» en {source}. Hay: {', '.join((among or low).values()) or 'ninguna, todavia no hay datos'}.")
        return found
    if not rows:
        return list(spec.get("columnas") or cols or ["sin datos"]), []
    for f in spec.get("filtros") or []:
        k = col(f.get("columna"))
        rows = [r for r in rows if _test(r.get(k, ""), f.get("condicion") or "igual", f.get("valor") if f.get("valor") is not None else "")]
    group, calc = [col(c) for c in spec.get("agrupar_por") or []], spec.get("calculos") or []
    if group or calc:
        calc = calc or [{"funcion": "contar"}]
        head, bags = list(group), {}
        for r in rows:
            bags.setdefault(tuple(str(r.get(g, "")) for g in group), []).append(r)
        if not group and not bags:
            bags[()] = []
        out = [[bag[0].get(g, "") for g in group] if bag else [] for bag in bags.values()]
        for c in calc:
            fn, k = c.get("funcion"), col(c["columna"]) if c.get("columna") else None
            if fn not in CALC or (fn != "contar" and k is None):
                raise AgentError(f"calculos: funcion ({', '.join(CALC)}) y, salvo contar, su columna.")
            head.append(c.get("nombre") or (f"{fn}_{k}" if k else "registros"))
            for line, bag in zip(out, bags.values()):
                vals = [r.get(k, "") for r in bag] if k else bag
                vals = [v for v in vals if v is not None and str(v) != ""] if k else vals
                nums = [n for n in map(_num, vals) if n is not None] if k else []
                if fn in ("suma", "promedio") and vals and not nums:
                    raise AgentError(f"«{k}» no tiene numeros para calcular {fn}.")
                low_high = nums if len(nums) == len(vals) else [str(v) for v in vals]
                v = len(vals) if fn == "contar" else len({str(v) for v in vals}) if fn == "distintos" else sum(nums) if fn == "suma" \
                    else round(sum(nums) / len(nums), 2) if fn == "promedio" and nums else (min if fn == "minimo" else max)(low_high) if low_high and fn != "promedio" else ""
                line.append(int(v) if isinstance(v, float) and v.is_integer() else v)
    else:
        head = [col(c) for c in spec.get("columnas") or cols]
        out = [[r.get(c, "") for c in head] for r in rows]
    if spec.get("ordenar_por"):
        k = head.index(col(spec["ordenar_por"], {h.lower(): h for h in head}))
        key = lambda r: (_num(r[k]) or 0, "") if _num(r[k]) is not None else (0, str(r[k]).lower())                            # noqa: E731
        full, blank = [r for r in out if str(r[k]) != "" and r[k] is not None], [r for r in out if str(r[k]) == "" or r[k] is None]
        out = sorted(full, key=key, reverse=bool(spec.get("descendente"))) + blank
    if spec.get("limite"):
        out = out[:max(1, int(spec["limite"]))]
    return head, [["" if v is None else v for v in r] for r in out]


def answer(svc, folder: Path, spec: dict) -> dict:
    """Para contestar preguntas: pocas filas y el total."""
    want = min(int(spec.get("limite") or 50), 200)
    head, rows = query(svc, folder, {**spec, "limite": None})
    return {"fuente": spec.get("fuente"), "que_es": SOURCES.get(spec.get("fuente"), "archivo"), "filas": len(rows), "columnas": head,
            "datos": [[str(v)[:160] if isinstance(v, str) else v for v in r] for r in rows[:want]],
            **({"nota": f"Se muestran {want} de {len(rows)}. Agrupe o filtre; para entregarlas todas use create_document."} if len(rows) > want else {})}


# ------------------------------------------------------------------ documento
def title_of(name: str) -> str:
    fixed = {"camara": "Cámara", "clasificacion": "Clasificación", "nombre_comun": "Nombre común", "nombre_cientifico": "Nombre científico", "fecha_hora": "Fecha y hora",
             "suma_individuos": "Suma de individuos", "maximo_a_la_vez": "Máximo a la vez", "ultima_captura": "Última captura", "justificacion": "Justificación", "decidio": "Decidió",
             "genero": "Género", "id": "Identificador", "individuos_crAIX": "Individuos según crAIX", "duracion_s": "Duración (s)"}
    return fixed.get(name) or (name[:1].upper() + name[1:]).replace("_", " ")


def _parts(svc, folder: Path, parts: list[dict], cache: dict | None = None) -> list[dict]:
    cache, out = {} if cache is None else cache, []
    for n, p in enumerate(parts, 1):
        kind, head = p.get("tipo"), str(p.get("titulo") or "").strip()
        if kind == "texto":
            out.append({"tipo": kind, "titulo": head, "texto": str(p.get("texto") or "").strip()})
        elif kind in ("tabla", "grafico"):
            cols, rows = query(svc, folder, p, cache)
            if kind == "grafico":
                if len(cols) < 2:
                    raise AgentError(f"Parte {n}: un grafico necesita agrupar_por y un calculo.")
                if any(_num(r[-1]) is None for r in rows):
                    raise AgentError(f"Parte {n}: la ultima columna del grafico debe ser un numero.")
                if len(cols) > 2:
                    cols, rows = ["grupo", cols[-1]], [[" · ".join(str(v) for v in r[:-1]), r[-1]] for r in rows]
                rows = rows[:500 if p.get("forma") == "torta" else 30]
            out.append({"tipo": kind, **({"forma": p["forma"]} if p.get("forma") else {}), "titulo": head or title_of(p.get("fuente") or "datos"), "columnas": [title_of(c) for c in cols], "filas": rows})
        elif kind == "fotos":
            cols, rows = query(svc, folder, {"columnas": ["recorte", "nombre_comun", "camara", "archivo"], **{k: p[k] for k in ("filtros", "limite") if p.get(k)}, "fuente": "identificaciones"}, cache)
            pics = []
            for crop, name, cam, video in rows[:MAX_PHOTOS]:
                try:
                    from .evidence import encode
                    pics.append((encode(svc.ev.crop(folder, crop), 480, 82)[0], f"{name or 'sin identificar'} · {cam} · {video}"))
                except (AgentError, FileNotFoundError):
                    continue                                 # personas o recorte borrado
            out.append({"tipo": kind, "titulo": head or "Fotos", "fotos": pics})
        else:
            raise AgentError("partes: cada una es texto, tabla, grafico o fotos.")
    return out


def _png(part: dict) -> bytes:
    from .stats import _bars
    rows, shape = [(str(r[0])[:40] or "sin dato", _num(r[1]) or 0) for r in part["filas"]], part.get("forma")
    if shape in ("torta", "linea"):
        from .plantilla import figure
        return figure(part["titulo"], rows, shape)
    return _bars(part["titulo"], part["columnas"][-1], rows, shape == "barras" if shape else len(rows) != 24)


def _xlsx(title: str, about: str, parts: list[dict], out: Path, brand: bool = False) -> None:
    from openpyxl import Workbook
    from openpyxl.chart import BarChart, PieChart, Reference
    from openpyxl.chart.label import DataLabelList
    from openpyxl.drawing.image import Image
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb, used = Workbook(), set()
    first = wb.active
    first.title, line = "Resumen", 1
    used.add("resumen")

    def put(ws, r, c, v, **font):
        if isinstance(v, str):
            v = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", v)[:32000]
        x = ws.cell(r, c, v)
        if isinstance(v, str):
            x.data_type = "s"                                # texto, nunca una formula
        if font:
            x.font = Font(**font)
        return x

    def sheet(name):
        base = re.sub(r"[\[\]:*?/\\']", " ", name).strip()[:28] or "Datos"
        n, k = base, 2
        while n.lower() in used:
            n, k = f"{base[:26]} {k}", k + 1
        used.add(n.lower())
        return wb.create_sheet(n)
    put(first, 1, 1, title, bold=True, size=16)
    put(first, 2, 1, about, color="667077")
    if brand:
        from ..estilo import C                               # los colores de la plantilla (plantilla.py)
        for r, tall in ((1, 40), (2, 22)):
            put(first, r, 1, first.cell(r, 1).value, bold=r == 1, size=20 if r == 1 else 10, color="FFFFFF").fill = PatternFill("solid", fgColor=C.DARK[1:])
            first.cell(r, 1).alignment, first.row_dimensions[r].height = Alignment(vertical="center", indent=1), tall
        first.sheet_view.showGridLines, first.sheet_properties.tabColor = False, C.LIGHT[1:]
    first.column_dimensions["A"].width = 110
    line = 4
    for p in parts:
        if p["tipo"] == "texto":
            if p["titulo"]:
                put(first, line, 1, p["titulo"], bold=True, size=12)
                line += 1
            for t in p["texto"].split("\n"):
                put(first, line, 1, t).alignment = Alignment(wrap_text=True, vertical="top")
                line += 1
            line += 1
            continue
        ws = sheet(p["titulo"])
        if p["tipo"] == "fotos":
            for k, (jpeg, text) in enumerate(p["fotos"]):
                r, c = 1 + (k // 3) * 16, 1 + (k % 3) * 4
                im = Image(io.BytesIO(jpeg))
                scale = p.get("ancho", 220) / max(im.width, im.height)
                im.width, im.height = im.width * scale, im.height * scale
                put(ws, r, c, text, bold=True)
                ws.add_image(im, f"{get_column_letter(c)}{r + 1}")
            continue
        for j, h in enumerate(p["columnas"], 1):
            put(ws, 1, j, h, bold=True, color="FFFFFF").fill = PatternFill("solid", fgColor="0E3B43")
            wide = max([len(str(h))] + [len(str(r[j - 1])) for r in p["filas"][:200]])
            ws.column_dimensions[get_column_letter(j)].width = min(60, max(10, wide + 3))
        for i, r in enumerate(p["filas"], 2):
            for j, v in enumerate(r, 1):
                put(ws, i, j, v)
        ws.freeze_panes = "A2"
        if p["filas"]:
            ws.auto_filter.ref = f"A1:{get_column_letter(len(p['columnas']))}{len(p['filas']) + 1}"
        if p["tipo"] == "grafico" and p["filas"]:
            if p.get("forma") == "torta":
                ch = PieChart()
                ch.title, ch.width, ch.height = p["titulo"], 18, 10
                ch.add_data(Reference(ws, min_col=2, min_row=1, max_row=len(p["filas"]) + 1), titles_from_data=True)
                ch.set_categories(Reference(ws, min_col=1, min_row=2, max_row=len(p["filas"]) + 1))
                ch.dataLabels = DataLabelList(showPercent=True, showVal=False, showSerName=False, showCatName=False, showLegendKey=False)
                ws.add_chart(ch, "E2")
                continue
            ch = BarChart()
            ch.type, ch.style, ch.title, ch.legend = "bar" if len(p["filas"]) != 24 else "col", 10, p["titulo"], None
            ch.add_data(Reference(ws, min_col=2, min_row=1, max_row=len(p["filas"]) + 1), titles_from_data=True)
            ch.set_categories(Reference(ws, min_col=1, min_row=2, max_row=len(p["filas"]) + 1))
            ch.width, ch.height = 22, max(8, min(24, 0.7 * len(p["filas"]) + 4))
            ch.x_axis.delete = ch.y_axis.delete = False
            ch.y_axis.numFmt, ch.y_axis.majorGridlines, ch.varyColors, ch.gapWidth = "General", None, False, 60
            ch.title.overlay = False
            ch.series[0].graphicalProperties.solidFill = "2B7254"
            ch.dataLabels = DataLabelList(showVal=True, showSerName=False, showCatName=False, showLegendKey=False, showPercent=False)
            if ch.type == "bar":
                ch.x_axis.scaling.orientation = "maxMin"
            ws.add_chart(ch, "E2")
    wb.save(out)


def _html(title: str, about: str, parts: list[dict]) -> str:
    e, body = lambda v: html.escape(str(v)), []                                                                             # noqa: E731
    img = lambda raw, kind: f"data:image/{kind};base64,{base64.b64encode(raw).decode()}"                                    # noqa: E731
    for p in parts:
        body.append(f"<h2>{e(p['titulo'])}</h2>" if p["titulo"] and (p["tipo"] != "grafico" or not p["filas"]) else "")
        if p["tipo"] == "texto":
            body += [f"<p>{e(t)}</p>" for t in p["texto"].split("\n") if t.strip()]
        elif p["tipo"] == "fotos":
            body.append('<div class="f">' + "".join(f'<figure><img src="{img(j, "jpeg")}" alt=""><figcaption>{e(t)}</figcaption></figure>' for j, t in p["fotos"]) + "</div>"
                        if p["fotos"] else "<p>No hay fotos para mostrar.</p>")
        elif not p["filas"]:
            body.append("<p>No hay datos.</p>")
        elif p["tipo"] == "grafico":
            body.append(f'<img class="g" src="{img(_png(p), "png")}" alt="{e(p["titulo"])}">')
        else:
            num = [all(_num(r[k]) is not None or r[k] == "" for r in p["filas"]) for k in range(len(p["columnas"]))]
            cell = lambda tag, v, k: f'<{tag}{" class=n" if num[k] else ""}>{e(v)}</{tag}>'                                  # noqa: E731
            body.append("<table><thead><tr>" + "".join(cell("th", h, k) for k, h in enumerate(p["columnas"])) + "</tr></thead><tbody>"
                        + "".join("<tr>" + "".join(cell("td", v, k) for k, v in enumerate(r)) + "</tr>" for r in p["filas"][:MAX_DOC_ROWS]) + "</tbody></table>")
            if len(p["filas"]) > MAX_DOC_ROWS:
                body.append(f"<p>Se muestran {MAX_DOC_ROWS} de {len(p['filas'])} filas. Pida la versión en Excel para tenerlas todas.</p>")
    return ('<!doctype html><html lang="es"><meta charset="utf-8"><title>' + e(title) + "</title><style>body{font:15px/1.5 Segoe UI,Arial,sans-serif;color:#17323a;max-width:1000px;"
            "margin:32px auto;padding:0 20px}h1{margin:0;font-size:26px}h2{margin:28px 0 8px;font-size:18px;color:#0e3b43}.s{color:#667077}table{border-collapse:collapse;width:100%;font-size:12.5px}"
            "th{background:#0e3b43;color:#fff;text-align:left}th,td{padding:5px 8px;border-bottom:1px solid #dde5e6;overflow-wrap:break-word}.n{text-align:right}tr{break-inside:avoid}.g{max-width:100%}"
            ".f{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}figure{margin:0;break-inside:avoid}figure img{width:100%;border-radius:6px}figcaption{font-size:12px;color:#667077}"
            "@page{size:A4" + (" landscape" if any(len(p.get("columnas") or []) > 7 for p in parts if p["tipo"] == "tabla") else "") + ";margin:14mm}@media print{body{margin:0;max-width:none;padding:0;-webkit-print-color-adjust:exact}h2{break-after:avoid}}</style>"
            f'<h1>{e(title)}</h1><p class="s">{e(about)}</p>' + "".join(body) + "</html>")


def browser(page: str, kind: str, *more: str) -> bytes:
    """PDF o imagen de una pagina, con el navegador de Windows, sin abrir ventana ni usar internet. Si Edge falla, se prueba con Chrome."""
    roots = [os.environ.get(k) for k in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
    found = [p for name in ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe") for r in roots if r and (p := Path(r) / name).is_file()]
    if not found:
        raise AgentError(f"No encontré Edge ni Chrome para crear el {kind.upper()}. Use formato docx o html.")
    for exe in found:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            src, made = Path(tmp) / "informe.html", Path(tmp) / f"informe.{kind}"
            src.write_text(page, encoding="utf-8")
            try:                                         # stdin: sin el, Windows rechaza el arranque cuando crAIX (sin consola) tiene una entrada que ya no vale
                end = subprocess.run([str(exe), "--headless=new", "--disable-gpu", "--no-first-run", "--disable-extensions", "--no-pdf-header-footer",
                                      f"--user-data-dir={Path(tmp) / 'perfil'}", *more, f"--{'print-to-pdf' if kind == 'pdf' else 'screenshot'}={made}", src.as_uri()],
                                     timeout=90, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                why = f"terminó con código {end.returncode}"
            except (OSError, subprocess.TimeoutExpired) as exc:
                why = repr(exc)
            if made.is_file() and made.stat().st_size:
                return made.read_bytes()
        log.warning(f"{exe.name} no creó el {kind.upper()}: {why}")
    raise AgentError(f"No se pudo crear el {kind.upper()} esta vez; crAIX sí lo admite. Hágalo con esta misma herramienta en formato docx, que queda con el botón Descargar. "
                     "No lo fabrique por fuera de crAIX. Si la persona necesita el PDF, que cierre y abra crAIX y lo pida otra vez.")


def _pdf(page: str, out: Path) -> None:
    out.write_bytes(browser(page, "pdf"))


def xml(v) -> str:
    return html.escape(re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(v)))


def picture(pics: list, raw: bytes, ext: str, cm: float) -> str:
    from PIL import Image
    w, h = Image.open(io.BytesIO(raw)).size
    n = len(pics) + 1
    pics.append((f"imagen{n}.{ext}", raw))
    cx, cy = int(cm * 360000), int(cm * 360000 * h / w)
    return (f'<w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="{cx}" cy="{cy}"/><wp:docPr id="{n}" name="Imagen {n}"/><a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
            f'<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:nvPicPr><pic:cNvPr id="{n}" name="Imagen {n}"/><pic:cNvPicPr/></pic:nvPicPr>'
            f'<pic:blipFill><a:blip r:embed="img{n}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill><pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr>'
            '</pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing>')


def _docx(title: str, about: str, parts: list[dict], out: Path) -> None:
    """Word a mano (es un zip con XML): evita otra dependencia en el instalador."""
    esc = xml
    pics: list[tuple[str, bytes]] = []

    def para(text, size=22, bold=False, color="", after=120, keep=False):
        look = f'<w:rPr>{"<w:b/>" if bold else ""}{f"""<w:color w:val="{color}"/>""" if color else ""}<w:sz w:val="{size}"/></w:rPr>'
        return f'<w:p><w:pPr>{"<w:keepNext/>" if keep else ""}<w:spacing w:after="{after}"/></w:pPr><w:r>{look}<w:t xml:space="preserve">{esc(text)}</w:t></w:r></w:p>'

    def cell(inner, fill=""):
        return f'<w:tc><w:tcPr><w:tcW w:w="0" w:type="auto"/>{f"""<w:shd w:val="clear" w:color="auto" w:fill="{fill}"/>""" if fill else ""}</w:tcPr>{inner}</w:tc>'

    def table(rows, border=True):
        line = "".join(f'<w:{s} w:val="{"single" if border else "nil"}" w:sz="4" w:color="C9D5D7"/>' for s in ("top", "left", "bottom", "right", "insideH", "insideV"))
        return f'<w:tbl><w:tblPr><w:tblW w:w="5000" w:type="pct"/><w:tblBorders>{line}</w:tblBorders></w:tblPr>{"".join(rows)}</w:tbl>' + para("", 12)
    body = [para(title, 36, True, "0E3B43", 40), para(about, 18, color="667077", after=240)]
    for p in parts:
        if p["titulo"] and (p["tipo"] != "grafico" or not p["filas"]):       # la grafica ya trae su titulo
            body.append(para(p["titulo"], 26, True, "0E3B43", 100, True))
        if p["tipo"] == "texto":
            body += [para(t) for t in p["texto"].split("\n") if t.strip()]
        elif p["tipo"] == "fotos":
            cells = [cell(f'<w:p><w:r>{picture(pics, j, "jpeg", 5.2)}</w:r></w:p>' + para(t, 16, color="667077", after=60)) for j, t in p["fotos"]]
            cells += [cell(para(""))] * (-len(cells) % 3)
            body.append(table([f'<w:tr><w:trPr><w:cantSplit/></w:trPr>{"".join(cells[k:k + 3])}</w:tr>' for k in range(0, len(cells), 3)], False) if cells else para("No hay fotos para mostrar."))
        elif not p["filas"]:
            body.append(para("No hay datos."))
        elif p["tipo"] == "grafico":
            body.append(f'<w:p><w:r>{picture(pics, _png(p), "png", 16.5)}</w:r></w:p>')
        else:
            size = 18 if len(p["columnas"]) <= 6 else 14
            rows = [f'<w:tr><w:trPr><w:cantSplit/><w:tblHeader/></w:trPr>{"".join(cell(para(h, size, True, "FFFFFF", 0), "0E3B43") for h in p["columnas"])}</w:tr>']
            rows += [f'<w:tr><w:trPr><w:cantSplit/></w:trPr>{"".join(cell(para(v, size, after=0)) for v in r)}</w:tr>' for r in p["filas"][:MAX_DOC_ROWS]]
            body.append(table(rows))
            if len(p["filas"]) > MAX_DOC_ROWS:
                body.append(para(f"Se muestran {MAX_DOC_ROWS} de {len(p['filas'])} filas. Pida la versión en Excel para tenerlas todas."))
    wide = any(len(p.get("columnas") or []) > 7 for p in parts if p["tipo"] == "tabla")
    page = '<w:pgSz w:w="16838" w:h="11906" w:orient="landscape"/>' if wide else '<w:pgSz w:w="11906" w:h="16838"/>'
    pack_docx(out, "".join(body), pics, page)


def pack_docx(out: Path, body: str, pics: list, page: str = '<w:pgSz w:w="11906" w:h="16838"/>', head: tuple | None = None, foot: tuple | None = None) -> None:
    """`head`: encabezado de la primera hoja y sus imagenes. `foot`: pie de todas."""
    extra = [(n, k, f) for n, k, f in (("header", "hdr", head), ("footer", "ftr", foot)) if f]
    top, rel = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>', "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    kind = "application/vnd.openxmlformats-officedocument.wordprocessingml"
    space = f'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:r="{rel}" xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"'
    links = lambda files, where, more="": (top + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'                                  # noqa: E731
                                          + "".join(f'<Relationship Id="img{n}" Type="{rel}/image" Target="media/{where}{name}"/>' for n, (name, _) in enumerate(files, 1)) + more + "</Relationships>")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", top + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   f'<Default Extension="png" ContentType="image/png"/><Default Extension="jpeg" ContentType="image/jpeg"/><Override PartName="/word/document.xml" ContentType="{kind}.document.main+xml"/>'
                   + "".join(f'<Override PartName="/word/{n}1.xml" ContentType="{kind}.{n}+xml"/>' for n, _, _ in extra) + "</Types>")
        z.writestr("_rels/.rels", top + f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="d" Type="{rel}/officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr("word/_rels/document.xml.rels", links(pics, "", "".join(f'<Relationship Id="{n}1" Type="{rel}/{n}" Target="{n}1.xml"/>' for n, _, _ in extra)))
        for n, k, (inner, files) in extra:
            z.writestr(f"word/{n}1.xml", top + f"<w:{k} {space}>{inner}</w:{k}>")
            z.writestr(f"word/_rels/{n}1.xml.rels", links(files, n[0] + "_"))
        z.writestr("word/document.xml", top + f'<w:document {space}><w:body>{body}<w:sectPr>{"".join(f"""<w:{n}Reference w:type="{t}" r:id="{n}1"/>""" for n, _, _ in extra for t in (("first",) if n == "header" else ("default", "first")))}{page}'
                   f'<w:pgMar w:top="1000" w:right="1000" w:bottom="1000" w:left="1000" w:header="500" w:footer="400" w:gutter="0"/>{"<w:titlePg/>" if head else ""}</w:sectPr></w:body></w:document>')
        for where, files in (("", pics), *((n[0] + "_", f[1]) for n, _, f in extra)):
            for name, raw in files:
                z.writestr(f"word/media/{where}{name}", raw)


def free_name(folder: Path, title: str, fmt: str) -> Path:
    d = AgentStore(folder).root / OUT
    d.mkdir(parents=True, exist_ok=True)
    stem, n = re.sub(r"\s+", "_", re.sub(r'[<>:"/\\|?*\x00-\x1f.]', "", title)).strip("_")[:60] or "informe", 1
    while (out := d / f"{stem}{'' if n == 1 else f'_{n}'}.{fmt}").exists():
        n += 1
    return out


def create(svc, folder: Path, title: str, fmt: str, parts: list[dict], who: str) -> dict:
    fmt = {"excel": "xlsx", "word": "docx"}.get(str(fmt or "xlsx").lower().strip("."), str(fmt or "xlsx").lower().strip("."))
    if fmt not in FORMATS:
        raise AgentError(f"formato: {', '.join(FORMATS)}.")
    title = str(title or "").strip()[:120] or f"Informe de {folder.name}"
    if not parts:
        raise AgentError("Indique al menos una parte: texto, tabla, grafico o fotos.")
    # Lo que se lee como un informe sale siempre con la plantilla de crAIX, aunque la IA haya pedido un documento suelto.
    styled = fmt in ("pdf", "docx", "html") and bool(svc.review.list_items(folder)["items"])
    ready = _parts(svc, folder, [{**p, "limite": 1} if styled and p.get("tipo") == "fotos" else p for p in parts])
    tables = [p for p in ready if p["tipo"] in ("tabla", "grafico")]
    if fmt == "csv" and len(tables) != 1:
        raise AgentError("Un CSV lleva una sola tabla. Para varias use xlsx.")
    if not any(p.get("filas") or p.get("fotos") or p.get("texto") for p in ready):
        raise AgentError("Todavia no hay datos para ese documento: revise la fuente y los filtros.")
    if styled:
        from . import plantilla
        every = [{"columna": "recorte", "condicion": "distinto", "valor": ""}]          # sin filtros van todas, no una por especie
        parts = [{**p, "filtros": p.get("filtros") or every} if p.get("tipo") == "fotos" else p for p in parts]
        doc = plantilla.create(svc, folder, {"titulo": title, "formato": fmt, "secciones": parts}, {"modelo": who.removeprefix(AI_PREFIX)})
        return {k: doc[k] for k in ("archivo", "bloques", "avisos", "nota") if k in doc}
    out = free_name(folder, title, fmt)
    about = f"Campaña {folder.name} · {dt.datetime.now():%Y-%m-%d %H:%M} · crAIX"
    if fmt == "xlsx":
        _xlsx(title, about, ready, out)
    elif fmt == "docx":
        _docx(title, about, ready, out)
    elif fmt == "csv":
        with open(out, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh, delimiter=";")
            w.writerow(tables[0]["columnas"])
            w.writerows(tables[0]["filas"])
    else:
        page = _html(title, about, ready)
        out.write_text(page, encoding="utf-8") if fmt == "html" else _pdf(page, out)
    rel = out.relative_to(folder).as_posix()
    AgentStore(folder).log("documento_creado", who, archivo=rel)
    return {"archivo": rel, "contenido": [{"titulo": p["titulo"], "tipo": p["tipo"], "filas": len(p.get("filas") or p.get("fotos") or [])} for p in ready],
            "nota": "La persona ya lo ve en crAIX con el boton Descargar. No le de rutas."}


def campaign_parts(svc, folder: Path, notes: list[str]) -> list[dict]:
    """El informe general, cuando no piden nada en particular."""
    return [{"tipo": "texto", "titulo": "Estado de la campaña", "texto": "\n".join(notes)},
            {"tipo": "tabla", "titulo": "Especies", "fuente": "especies", "ordenar_por": "archivos", "descendente": True},
            {"tipo": "grafico", "titulo": "Archivos por especie", "fuente": "identificaciones", "agrupar_por": ["nombre_comun"],
             "calculos": [{"funcion": "distintos", "columna": "archivo", "nombre": "Archivos"}], "ordenar_por": "Archivos", "descendente": True},
            {"tipo": "tabla", "titulo": "Cámaras", "fuente": "camaras",
             "columnas": ["camara", "sin_procesar", "con_animales", "sin_animales", "maximo_a_la_vez", "especies", "lista_especies"]},
            {"tipo": "tabla", "titulo": "Archivos con animales", "fuente": "archivos", "filtros": [{"columna": "clasificacion", "condicion": "igual", "valor": "con animales"}],
             "columnas": ["camara", "archivo", "fecha_hora", "especies", "individuos", "estado", "revisor"], "ordenar_por": "fecha_hora"}]

"""
Archivos que el agente puede traer y modificar: resultados que genero crAIX y lo que la persona adjunto.

Nunca se cambia el original: cada edicion crea una version nueva en _craix_agente/exportados. Los adjuntos «por ruta»
solo guardan la ruta: el archivo se procesa en este equipo y su contenido no se envia completo al modelo.
"""

from __future__ import annotations

import csv
import io
import json
import re
import uuid
from pathlib import Path

from .policy import HIDDEN, SECRET, AgentError, without_places
from .store import AgentStore, now

TABLES, TEXTS = {".csv", ".xlsx"}, {".md", ".txt", ".html", ".json"}
MEDIA = {".jpg", ".jpeg", ".png", ".mp4", ".mov", ".avi"}
OUT = "exportados"
MAX_READ = 100


# ------------------------------------------------------------------ adjuntos de la persona
def attach(folder: Path, path: Path, mode: str, name: str = "") -> dict:
    """mode: imagen (el modelo la ve) | ruta (solo procesamiento local). Lo llama una persona, nunca el agente."""
    path = Path(path).expanduser()
    if not path.is_file():
        raise AgentError(f"El archivo no existe: {path}")
    if path.suffix.lower() not in TABLES | TEXTS | MEDIA:
        raise AgentError(f"Tipo de archivo no admitido: {path.suffix or 'sin extension'}. Sirven fotos, videos, CSV, Excel y texto.")
    a = {"id": f"A-{uuid.uuid4().hex[:6]}", "nombre": name or path.name, "ruta": str(path.resolve()), "modo": mode,
         "mb": round(path.stat().st_size / 1e6, 2), "fecha": now()}
    AgentStore(folder).update_table("adjuntos", {a["id"]: a})
    return a


def attachment(folder: Path, aid: str) -> dict:
    a = AgentStore(folder).table("adjuntos").get(aid)
    if not a:
        raise AgentError(f"No existe el adjunto {aid}.")
    if not Path(a["ruta"]).is_file():
        raise AgentError(f"{a['nombre']} ya no esta en {a['ruta']}.")
    return a


# ------------------------------------------------------------------ que archivos hay
def _roots(folder: Path) -> list[Path]:
    agent = AgentStore(folder).root
    return [folder, agent / OUT, agent / "informes", agent / "graficas", folder / "_craix_analitica"]


def listing(folder: Path) -> list[dict]:
    out = []
    for root in _roots(folder):
        if not root.is_dir():
            continue
        found = root.iterdir() if root == folder else root.rglob("*")
        for p in found:
            if p.is_file() and p.suffix.lower() in {".csv", ".xlsx", ".md", ".html", ".png", ".docx", ".pdf"} and not p.name.startswith("~$"):
                st = p.stat()
                out.append({"archivo": p.relative_to(folder).as_posix(), "kb": round(st.st_size / 1024, 1), "_t": st.st_mtime})
    out.sort(key=lambda r: -r["_t"])
    return [{k: v for k, v in r.items() if k != "_t"} for r in out[:60]]


MAKERS = {"run_app_action", "export_results", "edit_generated_file", "create_document", "create_report", "generate_campaign_report", "generate_chart", "find_species"}


def made_by(name: str, data: dict) -> str:
    """Archivo que acaba de crear una operacion, relativo a la campaña: se ofrece para descargar."""
    path = str((data or {}).get("archivo") or "").replace("\\", "/") if name in MAKERS else ""
    return path[path.index("_craix_agente/"):] if "_craix_agente/" in path else path


def locate(folder: Path, name: str) -> Path:
    """Solo resultados de esta campaña o un adjunto: ninguna otra ruta del equipo."""
    if re.fullmatch(r"A-[0-9a-f]{6}", name or ""):
        return Path(attachment(folder, name)["ruta"])
    p = (folder / (name or "")).resolve()
    roots = [r.resolve() for r in _roots(folder)]
    ok = p.is_file() and "respaldos" not in p.parts and p.suffix.lower() in TABLES | TEXTS | {".png", ".docx", ".pdf", ".zip"} and (
        p.parent == roots[0] or any(r in p.parents for r in roots[1:]))
    if not ok or p.name in ("video_detections.json", "tiempos_craix.json", "proyecto.json"):
        raise AgentError(f"No es un archivo generado por crAIX en esta campaña: {name}. Vea list_generated_files.")
    return p


# ------------------------------------------------------------------ tablas
class Table:
    def __init__(self, path: Path, sheet: str | None = None):
        self.path, self.sheet, self.sheets, self.delimiter = path, sheet, [], ";"
        if path.suffix.lower() == ".xlsx":
            from openpyxl import load_workbook
            wb = load_workbook(path, read_only=True, data_only=True)
            try:
                self.sheets = wb.sheetnames
                self.sheet = sheet or self.sheets[0]
                if self.sheet not in self.sheets:
                    raise AgentError(f"No hay una hoja «{sheet}». Hay: {', '.join(self.sheets)}")
                rows = [["" if v is None else v for v in r] for r in wb[self.sheet].iter_rows(values_only=True)]
            finally:
                wb.close()
        else:
            raw = path.read_bytes()
            try:
                text = raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = raw.decode("cp1252", "replace")
            first = text.split("\n", 1)[0]
            self.delimiter = max(";,\t", key=first.count)
            rows = [list(r) for r in csv.reader(io.StringIO(text), delimiter=self.delimiter)]
        rows = [r for r in rows if any(str(v).strip() for v in r)]
        if not rows:
            raise AgentError("La tabla esta vacia.")
        self.cols = [str(c) for c in rows[0]]
        w = len(self.cols)
        self.rows = [(r + [""] * w)[:w] for r in rows[1:]]

    def col(self, name: str) -> int:
        low = {c.strip().lower(): i for i, c in enumerate(self.cols)}
        if str(name).strip().lower() not in low:
            raise AgentError(f"No hay una columna «{name}». Hay: {', '.join(self.cols)}")
        return low[str(name).strip().lower()]


def _num(v):
    try:
        return float(str(v).replace(",", "."))
    except ValueError:
        return None


def _test(value, op: str, want) -> bool:
    a, b = str(value).strip().lower(), str(want).strip().lower()
    x, y = _num(value), _num(want)
    if op == "igual":
        return a == b or (x is not None and x == y)
    if op == "distinto":
        return not _test(value, "igual", want)
    if op == "contiene":
        return b in a
    if op == "vacio":
        return not a
    if op in ("mayor", "menor"):
        if x is None or y is None:
            return a != "" and (a > b if op == "mayor" else a < b)
        return x > y if op == "mayor" else x < y
    raise AgentError("condicion: igual, distinto, contiene, vacio, mayor o menor.")


def read(folder: Path, name: str, sheet=None, columns=None, column=None, condition="contiene", value=None, limit=30, offset=0) -> dict:
    p = locate(folder, name)
    limit = max(1, min(int(limit), MAX_READ))
    if p.suffix.lower() in TEXTS:
        text = re.sub(r"data:image/[^\"']+", "(imagen)", p.read_text(encoding="utf-8", errors="replace"))      # el mapa de las camaras es para la persona
        if p.suffix.lower() == ".json":
            try:
                text = json.dumps(without_places(json.loads(text)), ensure_ascii=False, indent=1)
            except ValueError:
                pass
        lines = text.splitlines()
        return {"archivo": name, "lineas": len(lines), "desde": offset, "texto": "\n".join(lines[offset:offset + limit * 4])[:12000]}
    if p.suffix.lower() not in TABLES:
        return {"archivo": name, "nota": "Es una imagen o un video: la persona puede abrirlo desde la tarjeta del archivo."}
    t = Table(p, sheet)
    rows = [(n, r) for n, r in enumerate(t.rows, 1)
            if column is None or _test(r[t.col(column)], condition, value if value is not None else "")]
    keep = [t.col(c) for c in columns] if columns else range(len(t.cols))
    secret = lambda v: bool(SECRET.match(str(v).split(" (")[0].strip()))                                         # noqa: E731
    hide = {k for k in range(len(t.cols)) if secret(t.cols[k]) or any(secret(r[k]) for r in t.rows[:4])}      # el encabezado puede no ser la primera fila
    return {"archivo": name, "hojas": t.sheets or None, "hoja": t.sheet, "columnas": t.cols, "filas": len(t.rows),
            "coinciden": len(rows), "desde": offset, "siguiente": offset + limit if offset + limit < len(rows) else None,
            "datos": [{"fila": n, **{t.cols[k]: HIDDEN if k in hide else str(r[k])[:200] for k in keep if str(r[k]) != ""}}
                      for n, r in rows[offset:offset + limit]]}


def _apply(t: Table, op: dict) -> str:
    kind = op.get("accion")
    if kind in ("quitar_filas", "dejar_filas"):
        before = len(t.rows)
        if op.get("filas"):
            chosen = {int(n) for n in op["filas"]}
            hit = [n in chosen for n in range(1, before + 1)]
        else:
            k = t.col(op.get("columna"))
            hit = [_test(r[k], op.get("condicion", "igual"), op.get("valor", "")) for r in t.rows]
        t.rows = [r for r, h in zip(t.rows, hit) if h == (kind == "dejar_filas")]
        return f"{kind}: quedan {len(t.rows)} de {before}"
    if kind == "agregar_filas":
        new = op.get("datos") or []
        for d in new:
            row = [""] * len(t.cols)
            for c, v in d.items():
                row[t.col(c)] = v
            t.rows.append(row)
        return f"agregar_filas: {len(new)}"
    if kind in ("quitar_columnas", "dejar_columnas"):
        named = [t.col(c) for c in op.get("columnas") or []]
        keep = named if kind == "dejar_columnas" else [i for i in range(len(t.cols)) if i not in named]
        if not keep:
            raise AgentError("La tabla se quedaria sin columnas.")
        t.cols, t.rows = [t.cols[i] for i in keep], [[r[i] for i in keep] for r in t.rows]
        return f"{kind}: {len(t.cols)} columnas"
    if kind == "agregar_columna":
        name, tpl = str(op.get("columna") or "").strip(), str(op.get("valor", ""))
        if not name or name.lower() in {c.lower() for c in t.cols}:
            raise AgentError(f"Nombre de columna vacio o repetido: «{name}».")
        used = {m: t.col(m) for m in re.findall(r"\{([^{}]+)\}", tpl)}
        t.rows = [r + [re.sub(r"\{([^{}]+)\}", lambda m: str(r[used[m.group(1)]]), tpl)] for r in t.rows]
        t.cols.append(name)
        return f"agregar_columna: {name}"
    if kind == "renombrar_columna":
        t.cols[t.col(op.get("columna"))] = str(op.get("valor"))
        return f"renombrar_columna: {op.get('valor')}"
    if kind == "cambiar_valor":
        k, n = t.col(op.get("columna")), 0
        chosen = {int(x) for x in op.get("filas") or []}
        for i, r in enumerate(t.rows, 1):
            if (i in chosen) if chosen else _test(r[k], op.get("condicion", "igual"), op.get("buscar", "")):
                r[k], n = op.get("valor", ""), n + 1
        return f"cambiar_valor: {n} celdas"
    if kind == "ordenar":
        k = t.col(op.get("columna"))
        t.rows.sort(key=lambda r: (_num(r[k]) is None, _num(r[k]) or 0, str(r[k]).lower()), reverse=bool(op.get("descendente")))
        return f"ordenar: {t.cols[k]}"
    raise AgentError("accion: quitar_filas, dejar_filas, agregar_filas, quitar_columnas, dejar_columnas, agregar_columna, "
                     "renombrar_columna, cambiar_valor u ordenar (texto: agregar_texto o reemplazar_texto).")


def _target(folder: Path, source: Path, name: str | None) -> Path:
    d = AgentStore(folder).root / OUT
    d.mkdir(parents=True, exist_ok=True)
    wanted = Path(re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name or "")).name or source.name
    stem = re.sub(r"_v\d+$", "", Path(wanted).stem) or "archivo"
    ext = Path(wanted).suffix.lower() or source.suffix.lower()
    same_kind = {ext, source.suffix.lower()} <= TABLES or ext == source.suffix.lower()
    if not same_kind:
        raise AgentError(f"No se puede convertir {source.suffix} en {ext}: use .csv o .xlsx para tablas.")
    n = 1
    while (d / f"{stem}_v{n}{ext}").exists():
        n += 1
    return d / f"{stem}_v{n}{ext}"


def _write(t: Table, out: Path) -> None:
    if out.suffix == ".csv":
        with open(out, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh, delimiter=t.delimiter)
            w.writerow(t.cols)
            w.writerows(t.rows)
        return
    from openpyxl import Workbook, load_workbook
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter
    if t.path.suffix.lower() == ".xlsx":         # las demas hojas y el formato se conservan
        wb = load_workbook(t.path)
        ws = wb[t.sheet]
        ws.delete_rows(1, ws.max_row)
    else:
        wb = Workbook()
        ws = wb.active
        ws.title = "Datos"
    for i, row in enumerate([t.cols, *t.rows], 1):
        for j, v in enumerate(row, 1):
            if t.path.suffix.lower() == ".csv" and isinstance(v, str) and re.fullmatch(r"-?(0|[1-9]\d*)(\.\d+)?", v):
                v = float(v) if "." in v else int(v)
            c = ws.cell(i, j, v)
            if isinstance(v, str) and v.startswith("="):
                c.data_type = "s"                # texto, nunca una formula
            if i == 1:
                c.font = Font(bold=True)
    if not t.sheets:
        ws.freeze_panes = "A2"
        for j, name in enumerate(t.cols, 1):
            ws.column_dimensions[get_column_letter(j)].width = min(40, max(10, len(name) + 2))
    wb.save(out)


def edit(folder: Path, name: str, operations: list[dict], new_name: str | None, who: str, sheet=None) -> dict:
    src = locate(folder, name)
    if src.suffix.lower() in TEXTS:
        text, done = src.read_text(encoding="utf-8", errors="replace"), []
        for op in operations:
            if op.get("accion") == "agregar_texto":
                text = text.rstrip("\n") + "\n\n" + str(op.get("valor", "")) + "\n"
            elif op.get("accion") == "reemplazar_texto":
                if not op.get("buscar") or op["buscar"] not in text:
                    raise AgentError(f"No encuentro ese texto: «{str(op.get('buscar'))[:80]}».")
                text = text.replace(op["buscar"], str(op.get("valor", "")))
            else:
                raise AgentError("En archivos de texto: agregar_texto o reemplazar_texto.")
            done.append(op["accion"])
        out = _target(folder, src, new_name)
        out.write_text(text, encoding="utf-8")
        extra = {}
    elif src.suffix.lower() in TABLES:
        t = Table(src, sheet)
        done = [_apply(t, op) for op in operations]
        out = _target(folder, src, new_name)
        _write(t, out)
        extra = {"filas": len(t.rows), "columnas": t.cols}
    else:
        raise AgentError("Solo se editan tablas (CSV, Excel) y textos.")
    rel = out.relative_to(folder).as_posix()
    AgentStore(folder).log("archivo_editado", who, origen=name, archivo=rel, cambios=done)
    return {"archivo": rel, "origen": name, "cambios": done, **extra, "nota": "Version nueva; el original no cambio."}

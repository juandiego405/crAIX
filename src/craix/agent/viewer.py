"""Documentos convertidos a pagina para leerlos dentro de crAIX: Excel, CSV, Word, texto y paginas web. El PDF lo muestra el navegador."""

from __future__ import annotations

import base64
import html
import io
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree

from .files import Table, _num
from .policy import AgentError

# Sin programas ni conexiones: el documento solo se ve, aunque traiga codigo.
POLICY = "sandbox; default-src 'none'; img-src data:; style-src 'unsafe-inline'; font-src data:"
ROWS, COLS, MAX_MB = 1000, 60, 60
CSS = """body{font:14px/1.5 "Segoe UI",Arial,sans-serif;color:#17323a;background:#fff;margin:0;padding:16px 18px}h1{font-size:21px;margin:0 0 4px}h2{font-size:16px;color:#0e3b43;margin:22px 0 8px}
h3{font-size:14.5px;margin:16px 0 6px}p{margin:0 0 9px;overflow-wrap:anywhere}.t{overflow-x:auto;margin:0 0 14px}table{border-collapse:collapse;font-size:12.5px;min-width:100%}
td,th{border-bottom:1px solid #dde5e6;padding:5px 9px;text-align:left;vertical-align:top;max-width:340px;overflow-wrap:break-word}thead td,thead th{background:#0e3b43;color:#fff;font-weight:600}
.n{text-align:right}.m{color:#667077}img{max-width:100%;height:auto;border-radius:6px}.f{display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));gap:10px}pre{white-space:pre-wrap;overflow-wrap:anywhere;font:13px/1.5 Consolas,monospace}
nav{display:flex;flex-wrap:wrap;gap:6px;margin:0 0 10px}nav a{border:1px solid #cbd8da;border-radius:14px;padding:3px 11px;color:#0e3b43;text-decoration:none;font-size:13px}"""
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _e(v) -> str:
    return html.escape("" if v is None else str(v))


def _img(raw: bytes, kind: str) -> str:
    return f'<img alt="" src="data:image/{"jpeg" if kind == "jpg" else kind};base64,{base64.b64encode(raw).decode()}">'


def _table(rows: list[list], head: bool = True) -> str:
    rows = [r[:COLS] for r in rows]
    if not rows:
        return '<p class="m">Sin datos.</p>'
    num = lambda v: ' class="n"' if v not in (None, "") and _num(v) is not None else ""                                     # noqa: E731
    line = lambda r, tag: "<tr>" + "".join(f"<{tag}{num(v) if tag == 'td' else ''}>{_e(v)}</{tag}>" for v in r) + "</tr>"   # noqa: E731
    more = f'<p class="m">Se ven {ROWS} de {len(rows) - 1} filas. Descárguelo para tenerlas todas.</p>' if len(rows) - 1 > ROWS else ""
    top = f"<thead>{line(rows[0], 'th')}</thead>" if head else ""
    return f'<div class="t"><table>{top}<tbody>{"".join(line(r, "td") for r in rows[1 if head else 0:ROWS + 1])}</tbody></table></div>{more}'


def _xlsx(path: Path) -> str:
    from openpyxl import load_workbook
    from .plantilla import figure
    from .stats import _bars
    wb, out = load_workbook(path, data_only=True), []
    for k, ws in enumerate(wb.worksheets):
        rows = [list(r) for r in ws.iter_rows(max_col=COLS, values_only=True)]
        rows = [r for r in rows if any(v is not None for v in r)]
        wide = max((j + 1 for r in rows for j, v in enumerate(r) if v is not None), default=0)
        rows = [r[:wide] for r in rows]
        out.append(f'<h2 id="h{k}">{_e(ws.title)}</h2>')
        for ch in ws._charts:                                # openpyxl no dibuja: se rehace con las dos primeras columnas
            data = [(str(r[0])[:40], _num(r[1])) for r in rows[1:31] if len(r) > 1 and _num(r[1]) is not None]
            if data:
                out.append(_img(figure(ws.title, data, "torta") if type(ch).__name__ == "PieChart" else _bars(ws.title, str(rows[0][1] or ""), data, len(data) != 24), "png"))
        if ws._images:                                       # hoja de fotos: el texto de cada una esta en la celda de encima
            text = {(c.row, c.column): c.value for r in ws.iter_rows() for c in r if c.value is not None}
            at = lambda im: (im.anchor._from.row + 1, im.anchor._from.col + 1)                                              # noqa: E731
            out.append('<div class="f">' + "".join(f'<div>{_img(im._data(), im.format)}<div class="m">{_e(text.get((at(im)[0] - 1, at(im)[1]), ""))}</div></div>' for im in ws._images) + "</div>")
        elif wide == 1:
            out += [f"<p>{_e(r[0])}</p>" for r in rows]
        else:
            out.append(_table(rows))
    tabs = "".join(f'<a href="#h{k}">{_e(ws.title)}</a>' for k, ws in enumerate(wb.worksheets))
    return (f"<nav>{tabs}</nav>" if len(wb.worksheets) > 1 else "") + "".join(out)


def _docx(path: Path) -> str:
    with zipfile.ZipFile(path) as z:
        if sum(i.file_size for i in z.infolist()) > MAX_MB * 4e6:
            raise AgentError("El documento es muy grande para verlo aquí: descárguelo.")
        parts = []                                           # el encabezado de la primera hoja y el cuerpo, cada uno con sus imagenes
        for name in ("header1", "document"):
            if f"word/{name}.xml" in z.namelist():
                links = f"word/_rels/{name}.xml.rels"
                parts.append((ElementTree.fromstring(z.read(f"word/{name}.xml")), {r.get("Id"): r.get("Target") for r in ElementTree.fromstring(z.read(links))} if links in z.namelist() else {}))
        media = {n: z.read(n) for n in z.namelist() if n.startswith("word/media/")}

    hue = lambda v: v if re.fullmatch(r"[0-9A-Fa-f]{6}", v or "") else ""                                                  # noqa: E731

    def para(p) -> str:
        style = p.find(f"{W}pPr/{W}pStyle")
        size = max([int(s.get(f"{W}val")) for s in p.iter(f"{W}sz") if (s.get(f"{W}val") or "").isdigit()], default=22)
        text = ""
        for r in p.iter(f"{W}r"):
            t = "".join("<br>" if x.tag == f"{W}br" else "&emsp;" if x.tag == f"{W}tab" else _e(x.text) for x in r if x.tag in (f"{W}t", f"{W}br", f"{W}tab"))
            look, box = r.find(f"{W}rPr/{W}color"), r.find(f"{W}rPr/{W}sz")
            css = (f"color:#{c};" if (c := hue(look.get(f"{W}val")) if look is not None else "") else "") + (f"font-size:{int(box.get(f'{W}val')) / 1.6:.0f}px" if box is not None and (box.get(f"{W}val") or "").isdigit() else "")
            t = f'<span style="{css}">{t}</span>' if t and css else t
            text += f"<b>{t}</b>" if t and r.find(f"{W}rPr/{W}b") is not None else t
            for b in r.iter("{http://schemas.openxmlformats.org/drawingml/2006/main}blip"):
                name = "word/" + str(rels.get(b.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed")))
                ext = name.rsplit(".", 1)[-1].lower()
                if name in media and ext in ("png", "jpg", "jpeg", "gif"):
                    size = next((int(x.get("cx") or 0) // 9525 for x in r.iter("{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}extent")), 0)
                    text += _img(media[name], ext).replace("<img ", f'<img style="width:{size}px" ', 1) if size else _img(media[name], ext)
        title = style is not None and re.match(r"(?i)heading|t[ií]tul|title", style.get(f"{W}val") or "")
        tag = "h1" if size >= 32 else "h2" if size >= 26 or title else "p"
        side = p.find(f"{W}pPr/{W}jc")
        side = f' style="text-align:{side.get(f"{W}val")}"' if side is not None and side.get(f"{W}val") in ("center", "right") else ""
        return f"<{tag}{side}>{re.sub('</?b>', '', text) if tag != 'p' else text}</{tag}>" if text else ""

    def shade(c) -> str:
        s, w = c.find(f"{W}tcPr/{W}shd"), c.find(f"{W}tcPr/{W}tcW")
        css = (f"background:#{f};" if (f := hue(s.get(f"{W}fill")) if s is not None else "") else "") + (
            f"width:{int(w.get(f'{W}w')) // 15}px" if w is not None and w.get(f"{W}type") == "dxa" and (w.get(f"{W}w") or "").isdigit() else "")
        return f' style="{css}"' if css else ""

    def block(parent) -> str:
        out = ""
        for x in parent:
            if x.tag == f"{W}p":
                out += para(x)
            elif x.tag == f"{W}tbl":
                rows = ["<tr>" + "".join(f"<td{shade(c)}>{block(c)}</td>" for c in r.findall(f"{W}tc")) + "</tr>" for r in x.findall(f"{W}tr")]
                first = x.find(f"{W}tr/{W}trPr/{W}tblHeader") is not None
                out += f'<div class="t"><table>{"<thead>" + rows[0] + "</thead>" if first else ""}<tbody>{"".join(rows[1 if first else 0:])}</tbody></table></div>'
        return out
    out = ""
    for root, rels in parts:
        body = root.find(f"{W}body")
        out += block(root if body is None else body)
    return "<style>td p{margin:0 0 3px}td img{border-radius:3px}</style>" + out


def _md(text: str) -> str:
    rich = lambda s: re.sub(r"`([^`]+)`", r"<code>\1</code>", re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", _e(s)))                # noqa: E731
    out, rows = [], []
    for line in [*text.splitlines(), ""]:
        if line.lstrip().startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if not all(re.fullmatch(r":?-+:?", c) for c in cells):
                rows.append(cells)
            continue
        if rows:
            out.append(_table(rows))
            rows = []
        if m := re.match(r"(#+)\s+(.*)", line):
            out.append(f"<h{min(3, len(m[1]))}>{rich(m[2])}</h{min(3, len(m[1]))}>")
        elif m := re.match(r"\s*[-*]\s+(.*)", line):
            out.append(f"<p>• {rich(m[1])}</p>")
        elif line.strip():
            out.append(f"<p>{rich(line)}</p>")
    return "".join(out)


def page(path: Path) -> str:
    kind = path.suffix.lower()
    if path.stat().st_size > MAX_MB * 1e6:
        raise AgentError("El documento es muy grande para verlo aquí: descárguelo.")
    try:
        if kind == ".html":
            return path.read_text(encoding="utf-8", errors="replace")
        if kind == ".xlsx":
            body = _xlsx(path)
        elif kind == ".csv":
            t = Table(path)
            body = _table([t.cols, *t.rows])
        elif kind == ".docx":
            body = _docx(path)
        elif kind == ".md":
            body = _md(path.read_text(encoding="utf-8", errors="replace"))
        elif kind in (".txt", ".json"):
            body = f"<pre>{_e(path.read_text(encoding='utf-8', errors='replace')[:500_000])}</pre>"
        elif kind in (".png", ".jpg", ".jpeg"):
            body = _img(path.read_bytes(), kind[1:])
        else:
            raise AgentError("Ese tipo de archivo no se puede ver aquí: descárguelo.")
    except (OSError, ValueError, KeyError, zipfile.BadZipFile, ElementTree.ParseError):
        raise AgentError("No se pudo abrir el documento aquí: descárguelo.")
    return f'<!doctype html><html lang="es"><meta charset="utf-8"><title>{_e(path.name)}</title><style>{CSS}</style>{body}</html>'

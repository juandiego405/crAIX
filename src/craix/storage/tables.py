"""
Tablas de registro de crAIX para ver en pantalla y descargar como Excel (.xlsx) o CSV.

El .xlsx se arma a mano (es un .zip con unos pocos XML) para no depender de openpyxl: una hoja, encabezado en
negrita, fila de titulos fija y filtros automaticos. Los numeros se guardan como numeros.
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

_NUM = re.compile(r"^-?\d+([.,]\d+)?$")


def read_csv(path: Path) -> tuple[list[str], list[list[str]]]:
    """Lee un CSV de crAIX (separado por ; y con BOM). Devuelve (columnas, filas)."""
    if not path.exists():
        return [], []
    with open(path, "r", newline="", encoding="utf-8-sig") as fh:
        sample = fh.read(4096)
        fh.seek(0)
        delim = ";" if sample.count(";") >= sample.count(",") else ","
        rows = list(csv.reader(fh, delimiter=delim))
    if not rows:
        return [], []
    return rows[0], rows[1:]


def to_csv(columns: list[str], rows: list[list]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(columns)
    w.writerows(["" if v is None else v for v in r] for r in rows)
    return ("﻿" + buf.getvalue()).encode("utf-8")      # con BOM: Excel lo abre con tildes


def _col(n: int) -> str:
    s = ""
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def _cell(ref: str, value, style: int = 0) -> str:
    if value is None or value == "":
        return ""
    text = str(value)
    st = f' s="{style}"' if style else ""
    if not style and _NUM.match(text) and not (len(text) > 1 and text.startswith("0") and text[1] not in ".,"):
        return f'<c r="{ref}"{st}><v>{text.replace(",", ".")}</v></c>'
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
    return f'<c r="{ref}" t="inlineStr"{st}><is><t xml:space="preserve">{escape(text)}</t></is></c>'


def to_xlsx(columns: list[str], rows: list[list], sheet: str = "Datos") -> bytes:
    return to_xlsx_book([(sheet, columns, rows)])


def _sheet_xml(columns: list[str], rows: list[list]) -> str:
    widths = [min(70, max(8, len(str(c)) + 2, *(len(str(r[i])) + 2 if i < len(r) and r[i] is not None else 0
                                                   for r in rows[:500]))) for i, c in enumerate(columns)]
    xml_rows = ['<row r="1">' + "".join(_cell(f"{_col(i)}1", c, 1) for i, c in enumerate(columns)) + "</row>"]
    for n, r in enumerate(rows, start=2):
        xml_rows.append(f'<row r="{n}">' + "".join(_cell(f"{_col(i)}{n}", v) for i, v in enumerate(r)) + "</row>")
    last = f"{_col(max(len(columns) - 1, 0))}{len(rows) + 1}"
    cols = "".join(f'<col min="{i + 1}" max="{i + 1}" width="{w}" customWidth="1"/>' for i, w in enumerate(widths))
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
        '</sheetView></sheetViews>'
        + (f'<cols>{cols}</cols>' if cols else "") + f'<sheetData>{"".join(xml_rows)}</sheetData>'
        + (f'<autoFilter ref="A1:{last}"/>' if columns and rows else "") +
        '</worksheet>')


def to_xlsx_book(sheets: list[tuple[str, list[str], list[list]]]) -> bytes:
    """Libro de Excel con varias hojas: [(nombre, columnas, filas), ...]."""
    names, used = [], set()
    for name, _, _ in sheets:
        n = re.sub(r"[\[\]\*\?/\\:]", " ", name)[:31] or "Hoja"
        base, k = n, 2
        while n.lower() in used:
            n = f"{base[:28]}_{k}"
            k += 1
        used.add(n.lower())
        names.append(n)
    overrides = "".join(
        f'<Override PartName="/xl/worksheets/sheet{i + 1}.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        for i in range(len(sheets)))
    rels = "".join(
        f'<Relationship Id="rId{i + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        f'Target="worksheets/sheet{i + 1}.xml"/>' for i in range(len(sheets)))
    defined = "".join(
        f'<definedName name="_xlnm._FilterDatabase" localSheetId="{i}" hidden="1">'
        f"'{escape(names[i])}'!$A$1:${_col(max(len(cols) - 1, 0))}${len(rows) + 1}</definedName>"
        for i, (_, cols, rows) in enumerate(sheets) if cols and rows)
    files = {
        "[Content_Types].xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            + overrides +
            '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            '</Types>'),
        "_rels/.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            '</Relationships>'),
        "xl/workbook.xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sheets>' + "".join(f'<sheet name="{escape(n)}" sheetId="{i + 1}" r:id="rId{i + 1}"/>' for i, n in enumerate(names))
            + '</sheets>' + (f'<definedNames>{defined}</definedNames>' if defined else "") + '</workbook>'),
        "xl/_rels/workbook.xml.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + rels +
            f'<Relationship Id="rId{len(sheets) + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
            '</Relationships>'),
        "xl/styles.xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>'
            '<font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font></fonts>'
            '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
            '<fill><patternFill patternType="solid"><fgColor rgb="FF0D3B44"/><bgColor indexed="64"/></patternFill></fill></fills>'
            '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
            '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
            '<cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
            '<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/></cellXfs>'
            '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
            '</styleSheet>'),
    }
    for i, (_, cols, rows) in enumerate(sheets):
        files[f"xl/worksheets/sheet{i + 1}.xml"] = _sheet_xml(cols, rows)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()

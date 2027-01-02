"""Consultas y documentos a la medida (agent/reports.py): cifras de los registros, en el formato pedido y con su descarga."""
import io
import json
import zipfile
from pathlib import Path
from xml.dom import minidom

import pytest
from openpyxl import load_workbook
from test_agent import AGENT, env  # noqa: F401
from test_chat import Script, of, talk
from test_species import model_dir  # noqa: F401

from craix.agent import reports

TABLE = {"tipo": "tabla", "titulo": "Con animales", "fuente": "archivos", "columnas": ["camara", "archivo", "individuos"],
         "filtros": [{"columna": "clasificacion", "condicion": "igual", "valor": "con animales"}], "ordenar_por": "individuos", "descendente": True}
CHART = {"tipo": "grafico", "titulo": "Por especie", "fuente": "identificaciones", "agrupar_por": ["nombre_comun"], "calculos": [{"funcion": "contar"}]}


def get(env, name):  # noqa: F811
    return env.http.get("/api/agent/archivo", params={"carpeta": str(env.data), "nombre": name})


def test_the_agent_can_answer_from_the_data(env):  # noqa: F811
    env.to_species()
    r = env.op("query_campaign_data", fuente="archivos", agrupar_por=["clasificacion"], calculos=[{"funcion": "contar", "nombre": "n"}, {"funcion": "suma", "columna": "individuos", "nombre": "suma"}])
    assert {tuple(x) for x in r["datos"]} == {("con animales", 2, 3), ("sin animales", 2, 0)} and r["columnas"] == ["clasificacion", "n", "suma"]
    r = env.op("query_campaign_data", fuente="identificaciones", columnas=["archivo", "nombre_comun"], filtros=[{"columna": "archivo", "condicion": "contiene", "valor": "dos.jpg"}], limite=1)
    assert r["filas"] == 2 and len(r["datos"]) == 1 and "1 de 2" in r["nota"]
    total = env.op("query_campaign_data", fuente="archivos", calculos=[{"funcion": "maximo", "columna": "individuos", "nombre": "m"}])
    assert total["datos"] == [[2]]
    assert "Hay: camara" in env.op("query_campaign_data", ok=False, fuente="archivos", columnas=["especia"])
    assert "fuente:" in env.op("query_campaign_data", ok=False, fuente="../../secreto.csv")
    for s in ("especies", "camaras", "decisiones"):
        env.op("query_campaign_data", fuente=s)


def test_excel_with_only_what_was_asked(env):  # noqa: F811
    env.to_species()
    r = env.op("create_document", titulo="Informe: cámaras/mayo", formato="xlsx", partes=[{"tipo": "texto", "titulo": "Nota", "texto": "=1+1"}, TABLE, CHART, {"tipo": "fotos"}], agente=AGENT)
    assert r["archivo"].endswith(".xlsx") and "mayo" in r["archivo"]
    wb = load_workbook(io.BytesIO(get(env, r["archivo"]).content))
    assert wb.sheetnames == ["Resumen", "Con animales", "Por especie", "Fotos"]
    rows = list(wb["Con animales"].iter_rows(values_only=True))
    assert rows[0] == ("Cámara", "Archivo", "Individuos") and [x[2] for x in rows[1:]] == [2, 1]
    assert wb["Resumen"]["A5"].value == "=1+1" and wb["Resumen"]["A5"].data_type == "s" or wb["Resumen"]["A5"].quotePrefix is not None    # texto, no formula
    assert len(wb["Por especie"]._charts) == 1 and len(wb["Fotos"]._images) == 3


def test_word_web_and_csv(env):  # noqa: F811
    env.to_species()
    parts = [{"tipo": "texto", "titulo": "A & B", "texto": "uno <b>\ndos"}, TABLE, CHART, {"tipo": "fotos", "limite": 2}]
    z = zipfile.ZipFile(io.BytesIO(get(env, env.op("create_document", titulo="Word", formato="docx", partes=parts, agente=AGENT)["archivo"]).content))
    for n in z.namelist():
        if n.endswith((".xml", ".rels")):
            minidom.parseString(z.read(n))
    assert "uno &lt;b&gt;" in z.read("word/document.xml").decode() and sum(n.startswith("word/media/") for n in z.namelist()) == 5                # con el logo y el sello del pie
    page = get(env, env.op("create_document", titulo="Web", formato="html", partes=parts, agente=AGENT)["archivo"]).text
    assert "uno &lt;b&gt;" in page and "<script" not in page and page.count("<img") == 4
    raw = get(env, env.op("create_document", titulo="Tabla", formato="csv", partes=[TABLE], agente=AGENT)["archivo"]).content.decode("utf-8-sig")
    assert raw.splitlines()[0] == "Cámara;Archivo;Individuos" and len(raw.splitlines()) == 3
    assert "una sola tabla" in env.op("create_document", ok=False, titulo="x", formato="csv", partes=[TABLE, TABLE], agente=AGENT)
    a, b = (env.op("create_document", titulo="Igual", formato="csv", partes=[TABLE], agente=AGENT)["archivo"] for _ in range(2))
    assert a != b                                                                                                # nunca pisa el anterior


def test_pdf_uses_the_browser_of_the_computer(env, monkeypatch):  # noqa: F811
    monkeypatch.setattr(reports, "_pdf", lambda page, out: out.write_bytes(b"%PDF-" + str(len(page)).encode()))
    r = env.op("create_document", titulo="P", formato="pdf", partes=[TABLE], agente=AGENT)
    assert get(env, r["archivo"]).content.startswith(b"%PDF-")


@pytest.mark.parametrize("fmt", ["xlsx", "docx"])
def test_the_general_report_is_offered_in_the_format_asked(env, fmt):  # noqa: F811
    env.to_species()
    ev = talk(env, Script([("generate_campaign_report", {"formato": fmt})], "listo"))
    assert [e["nombre"].rsplit(".", 1)[1] for e in of(ev, "archivo")] == [fmt, "csv"]                                   # antes salia el .md


def test_a_document_made_in_the_chat_or_from_claude_is_offered_to_download(env):  # noqa: F811
    ev = talk(env, Script([("create_document", {"titulo": "Mío", "formato": "xlsx", "partes": [TABLE]})], "listo"))
    name = of(ev, "archivo")[0]["nombre"]
    assert name.endswith("Mío.xlsx") and get(env, name).status_code == 200
    made = env.http.get("/api/agent/pendientes", params={"carpeta": str(env.data)}).json()["archivos"]           # lo que muestra el panel con Claude
    assert made == [name]


def test_nothing_invented_when_there_is_no_data(env):  # noqa: F811
    none = {**TABLE, "filtros": [{"columna": "camara", "condicion": "igual", "valor": "CAM99"}]}
    assert "no hay datos" in env.op("create_document", ok=False, titulo="x", partes=[none], agente=AGENT)
    assert json.dumps(env.op("query_campaign_data", fuente="archivos", filtros=none["filtros"])["datos"]) == "[]"


def test_a_loose_report_still_comes_out_with_the_template(env):  # noqa: F811
    from craix.mcp_server import server
    env.to_species()
    r = env.op("create_document", titulo="Informe del águila", formato="html", partes=[{"tipo": "texto", "titulo": "Resumen", "texto": "uno"}, TABLE], agente=AGENT)
    page = get(env, r["archivo"]).text
    assert "Informe realizado mediante" in page and "INFORME AUTOMATIZADO" not in page and "Informe del águila" in page
    assert "SIEMPRE create_report" in server.INSTRUCTIONS and "Informe o tabla que pidan: create_document" not in server.INSTRUCTIONS


def test_the_browser_starts_without_a_valid_input_and_chrome_is_the_second_chance(tmp_path, monkeypatch):
    """crAIX corre sin consola: con la entrada heredada, Windows rechazaba el arranque y el PDF fallaba siempre."""
    for p in ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe"):
        (tmp_path / p).parent.mkdir(parents=True)
        (tmp_path / p).write_bytes(b"x")
    monkeypatch.setenv("ProgramFiles(x86)", str(tmp_path))
    monkeypatch.setenv("ProgramFiles", "")
    monkeypatch.setenv("LOCALAPPDATA", "")
    used, works = [], [True]

    def run(cmd, **k):
        assert k["stdin"] == reports.subprocess.DEVNULL
        used.append(Path(cmd[0]).name)
        if used[-1] == "msedge.exe" or not works[0]:
            raise OSError(6, "Controlador no válido")
        Path(next(c for c in cmd if c.startswith("--print-to-pdf=")).split("=", 1)[1]).write_bytes(b"%PDF-1")
        return reports.subprocess.CompletedProcess(cmd, 0)
    monkeypatch.setattr(reports.subprocess, "run", run)
    assert reports.browser("<p>a</p>", "pdf") == b"%PDF-1" and used == ["msedge.exe", "chrome.exe"]
    works[0] = False
    with pytest.raises(reports.AgentError, match="crAIX sí lo admite"):
        reports.browser("<p>a</p>", "pdf")


def test_no_program_is_started_with_the_inherited_input():
    import ast
    import craix
    for f in Path(craix.__file__).parent.rglob("*.py"):
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and getattr(n.func.value, "id", "") == "subprocess" and n.func.attr in ("run", "Popen"):
                keys = {k.arg for k in n.keywords}
                assert not keys & {"stdout", "stderr", "capture_output"} or "stdin" in keys or None in keys, f"{f.name}:{n.lineno}"

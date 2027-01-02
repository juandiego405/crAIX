"""Informe con la plantilla de crAIX (agent/plantilla.py): lo pedido, con datos reales, en cada formato."""
import io
import json
import re
import zipfile
from xml.dom import minidom

import pytest
from openpyxl import load_workbook
from PIL import Image
from test_agent import AGENT, env  # noqa: F401
from test_chat import Script, of, talk
from test_documentos import CHART, get
from test_species import model_dir  # noqa: F401

from craix.agent import mapa, plantilla, reports, viewer
from craix.chat import tools


def report(env, ok=True, **o):  # noqa: F811
    return env.op("create_report", ok=ok, agente=AGENT, **o)


def text(env, **o):  # noqa: F811
    r = report(env, formato="html", **o)
    return get(env, r["archivo"]).text, r


@pytest.fixture()
def full(env):  # noqa: F811
    env.to_species()
    return env


def test_the_page_carries_the_real_numbers_and_never_runs_code(full):
    page, r = text(full, analisis="Dos <b>especies</b>.")
    assert r["cifras"]["archivos"] == 4 and r["cifras"]["con_animales"] == 2
    assert "Dos &lt;b&gt;especies&lt;/b&gt;." in page and "Análisis de INGA (IA)" in page
    assert "<script" not in page and "http" not in page.replace("http-equiv", "")                      # ni programas ni internet
    assert "modelo-prueba-1" in page and "sin confirmar" in page                                       # el modelo de verdad; las predicciones, aparte
    assert "Resumen de los datos" in text(full)[0]                                                      # sin texto de la IA no se firma como suyo


def test_only_what_was_asked_and_in_that_order(full):
    page, r = text(full, secciones=["camaras", "indicadores"])
    assert r["bloques"] == ["camaras", "indicadores"] and page.index("Registros por cámara") < page.index("Confianza MegaDetector")
    assert "Registro clave" not in page and "Distribución" not in page
    page, r = text(full, secciones=["estatus"], partes=[{**CHART, "titulo": "Mi gráfica"}], fotos=["dos.jpg", "nada.jpg"])
    assert r["bloques"] == ["fotos", "grafico: Mi gráfica", "estatus"]
    assert "Mi gráfica" in page and page.count("<figure>") == 1 and "nada.jpg" in r["avisos"][0]
    assert "No hay un bloque" in report(full, ok=False, secciones=["portada"])


def test_filters_reach_every_figure(full):
    everything = text(full)[1]["cifras"]
    name = everything["principales"][0][0]
    page, r = text(full, especies=[name], partes=[CHART])
    assert [p[0] for p in r["cifras"]["principales"]] == [name] and f"Especies: {name}" in page
    part = page[page.index("Por especie"):]
    assert all(other[0] not in part[:part.index("</main>")] for other in everything["principales"][1:])
    assert "No hay registros de dragón" in report(full, ok=False, especies=["dragón"])
    assert "No hay una camara" in report(full, ok=False, camaras=["999"])
    assert "No hay archivos" in report(full, ok=False, desde="1990-01-01", hasta="1990-02-01")
    assert "AAAA-MM-DD" in report(full, ok=False, desde="ayer")


def test_word_image_and_excel(full, monkeypatch):
    z = zipfile.ZipFile(io.BytesIO(get(full, (d := report(full, formato="docx", secciones=list(plantilla.SECTIONS), partes=[CHART]))["archivo"]).content))
    for n in z.namelist():
        if n.endswith((".xml", ".rels")):
            minidom.parseString(z.read(n))
    links = set(re.findall(r'r:(?:embed|id)="(\w+)"', z.read("word/document.xml").decode()))
    assert links <= set(re.findall(r'Id="(\w+)"', z.read("word/_rels/document.xml.rels").decode()))
    shown = viewer.page(full.data / d["archivo"])
    assert "color:#0D3B33" in shown and "crAIX" in shown                                           # en el chat se ve con su encabezado

    def shot(page, kind, *more):
        im = Image.new("RGB", (900, 3200), "#ff00ff")
        im.paste((10, 60, 50), (0, 0, 900, 700))
        im.save(out := io.BytesIO(), "PNG")
        return out.getvalue()
    monkeypatch.setattr(reports, "browser", shot)
    assert Image.open(io.BytesIO(get(full, report(full, formato="png")["archivo"]).content)).size == (900, 700)       # recortada donde termina
    wb = load_workbook(io.BytesIO(get(full, report(full, formato="xlsx", secciones=["indicadores", "especies", "actividad", "registros"])["archivo"]).content))
    assert wb.sheetnames == ["Resumen", "Registros por especie", "Especies", "Actividad por hora del día"[:28], "Listado de registros"]


def test_pdf_goes_through_the_same_design(full, monkeypatch):
    seen = []
    monkeypatch.setattr(reports, "_pdf", lambda page, out: (seen.append(page), out.write_bytes(b"%PDF-")))
    report(full, formato="pdf")
    assert "Reporte de monitoreo" in seen[0] and "<details" not in seen[0]


def test_people_never_enter_the_report(full, monkeypatch):
    monkeypatch.setattr(type(full.app.state.agent.props), "_has_person", lambda self, folder, item: True)
    page, r = text(full, foto_clave="dos.jpg")
    assert "data:image/jpeg" not in page and "personas" in r["avisos"][0]


def test_conservation_status_only_from_the_official_list(full, monkeypatch):
    monkeypatch.setattr(plantilla.taxa, "mads_lookup", lambda names: {"estado": "no encontrada en la versión consultada"})
    assert 'class="pill"' not in text(full)[0]
    monkeypatch.setattr(plantilla.taxa, "mads_lookup", lambda names: {"estado": "vigente", "categoria": "VU"})
    page = text(full, secciones=["especies"])[0]
    assert ('class="pill">VU • Vulnerable' in page) == any(g["nivel"] == "especie" for g in plantilla.gather(full.app.state.agent, full.data, {}, {})["especies"])


def test_a_chart_is_shown_once_and_can_be_made_to_measure(full):
    ev = talk(full, Script([("generate_chart", {"a_medida": {**CHART, "titulo": "Por especie"}})], "listo"))
    assert [e["nombre"].rsplit(".", 1)[1] for e in of(ev, "archivo")] == ["png"] and of(ev, "resultado")[0]["imagenes"] == []


PIE = {"tipo": "grafico", "forma": "torta", "titulo": "Torta", "fuente": "identificaciones", "agrupar_por": ["nombre_comun"], "calculos": [{"funcion": "contar"}]}


def test_changing_the_last_report_keeps_the_rest(full):
    first = text(full, titulo="Mi informe", camaras=["CAM1"], partes=[{**CHART, "titulo": "Por especie"}])[1]
    page, r = text(full, sobre_el_anterior=True, quitar=["estado", "confianza", "obs"], agregar=[PIE, "mapa", {"tipo": "fotos", "tamano": "grande"}], tamano_fotos="grande")
    assert "estatus" in first["bloques"] and "estatus" not in r["bloques"]
    assert [b for b in r["bloques"] if b in first["bloques"]] == [b for b in first["bloques"] if b != "estatus"]              # lo demas sigue igual y en su orden
    assert "Mi informe" in page and "Cámaras: CAM1" in page and "Confianza MegaDetector" not in page and " obs</div>" not in page
    assert 'class="pie"' in page and 'class="ph p2x"' in page and page.count("<figure>") >= 1
    again = text(full, sobre_el_anterior=True, quitar=["torta"], agregar=[{"tipo": "especies", "forma": "torta"}])
    assert "grafico: Torta" not in again[1]["bloques"] and again[1]["bloques"].count("especies") == 1 and "mapa" in again[1]["bloques"]
    assert "No había «portada»" in text(full, sobre_el_anterior=True, quitar=["portada"])[1]["avisos"][0]
    assert "vacío" in report(full, ok=False, secciones=["estatus"], quitar=["estatus"])


def test_a_free_block_cannot_bring_programs_or_links(full):
    bad = '<div style="color:red;background:url(http://x/a)" onclick="x()">Hola<script>alert(1)</script><img src="http://x/i.png"><a href="http://x">ver</a><svg viewBox="0 0 9 9"><circle r="4"/></div>'
    page = text(full, agregar=[{"tipo": "libre", "titulo": "Libre", "html": bad}])[0]
    assert "Hola" in page and "http://x" not in page and "alert(1)" not in page and "onclick" not in page and "<circle" in page and "default-src 'none'" in page
    assert plantilla.clean("<div><b>a</div>b</p>") == "<div><b>a</b></div>b"


@pytest.fixture()
def placed(full, monkeypatch):
    monkeypatch.setattr(mapa, "_tile", lambda url: (_ for _ in ()).throw(OSError("sin internet")))
    p = full.op("set_camera_locations", ubicaciones=[{"camara": "CAM1", "lat": 7.59973, "lon": -74.80764, "sitio": "Parque"}], agente=AGENT)
    full.apply(p["id"])
    return full


def test_the_map_is_for_the_person_and_works_offline(placed):
    page, r = text(placed, secciones=["mapa"])
    assert 'class="map"' in page and "Sin conexión" in r["avisos"][0] and "7.59" not in page and "59973" not in json.dumps(r)
    shown = placed.op("read_generated_file", archivo=r["archivo"], limite=200)
    assert "data:image" not in json.dumps(shown)                                                        # la IA no puede abrirlo por otro lado
    ev = talk(placed, Script([("generate_chart", {"tipo": "mapa"})], "listo"))
    assert of(ev, "archivo")[0]["nombre"].endswith(".png") and of(ev, "resultado")[0]["imagenes"] == []
    made = placed.http.post("/api/agent/op/generate_chart", json={"carpeta": str(placed.data), "args": {"tipo": "mapa"}}).json()
    assert not made.get("imagenes") and "59973" not in json.dumps(made)


def test_the_map_does_not_call_simulated_places_real(placed):
    assert "ubicación real" in text(placed, secciones=["mapa"])[0]
    placed.apply(placed.op("set_camera_locations", ubicaciones=[{"camara": "CAM1", "lat": 7.7, "lon": -74.7, "sitio": "SIMULADA - zona rural"}], agente=AGENT)["id"])
    page, r = text(placed, secciones=["mapa"])
    assert "ubicación real" not in page and "no se midieron en campo" in page and any("simuladas" in a for a in r["avisos"])


def test_without_locations_it_says_so(full):
    page, r = text(full, agregar=["mapa"])
    assert "set_camera_locations" in r["avisos"][0] and "ubicación guardada todavía" in page


def test_the_map_uses_the_background_when_there_is_one(monkeypatch):
    asked = []
    def tile(url):
        asked.append(url)
        Image.new("RGB", (256, 256), "#3355aa").save(b := io.BytesIO(), "PNG")
        return b.getvalue()
    monkeypatch.setattr(mapa, "_tile", tile)
    base = [{"id": "mapa", "url": "https://t/{z}/{x}/{y}.png", "atribucion": "&copy; <a>Fuente</a>", "proveedor": "F", "max_zoom": 19}]
    pts = [{"camara": f"C{k}", "sitio": "Lugar", "lat": 7.6 + k / 900, "lon": -74.8, "valor": k, "texto": f"{k} registros"} for k in range(5)]
    raw, source = mapa.draw(pts, base)
    im = Image.open(io.BytesIO(raw))
    assert source == "© Fuente" and im.size == (mapa.W, mapa.H) and len(asked) < 40 and im.getpixel((5, 300))[2] > 120


@pytest.mark.parametrize("fmt", ["docx", "xlsx"])
def test_every_block_reaches_word_and_excel(placed, monkeypatch, fmt):
    monkeypatch.setattr(plantilla, "_free_image", lambda body: plantilla.figure("", [("a", 1)], "torta"))
    name = report(placed, formato=fmt, agregar=[PIE, "mapa", {"tipo": "fotos", "tamano": "completa"}, {"tipo": "tendencia", "forma": "linea"}, {"tipo": "libre", "html": "<b>x</b>"}])["archivo"]
    raw = get(placed, name).content
    if fmt == "docx":
        z = zipfile.ZipFile(io.BytesIO(raw))
        minidom.parseString(z.read("word/document.xml"))
        assert "Ubicación de las cámaras" in z.read("word/document.xml").decode()
    else:
        wb = load_workbook(io.BytesIO(raw))
        assert type(wb["Torta"]._charts[0]).__name__ == "PieChart" and len(wb["Mapa"]._images) == 1
    assert "crAIX" in viewer.page(placed.data / name)


def test_pie_and_line_charts_in_the_chat(full):
    for shape in ("torta", "linea"):
        assert full.op("generate_chart", tipo="especies", forma=shape)["archivo"].endswith(".png")
    assert plantilla._share([(str(k), k) for k in range(1, 12)])[-1] == ("Otros (5)", 15)


def test_the_chat_offers_the_report_and_old_conversations_get_it(full):
    ev = talk(full, Script([("create_report", {"formato": "html", "secciones": ["especies"]})], "listo"))
    assert of(ev, "archivo")[0]["nombre"].endswith(".html")
    old = [{"name": "generate_chart", "description": "vieja", "schema": {"type": "object", "properties": {}}}]
    box = tools.Toolbox(full.app.state.agent, str(full.data), "m", core=False, specs=json.loads(json.dumps(old)))
    assert "create_report" in box.names and "a_medida" in box.specs[0]["schema"]["properties"]


def test_the_species_table_comes_with_the_report(full, monkeypatch):
    ev = talk(full, Script([("create_report", {"formato": "html"})], "listo"))
    made = of(ev, "archivo")
    assert [e["nombre"] for e in made][1:] == ["identificacion_especies.csv"] and made[1]["anexo"] and not made[0].get("anexo")
    raw = get(full, "identificacion_especies.csv").content.decode("utf-8-sig")
    assert raw.startswith("camara;video;")
    r = report(full, formato="html")
    n = len(raw.strip().splitlines()) - 1
    assert r["tabla_especies"]["registros"] == n and r["tabla_especies"]["sin_revisar"] == raw.count(";pendiente;") + raw.count(";sin_clasificar;") > 0
    assert "otros_archivos" not in report(full, formato="html", sobre_el_anterior=True, tamano_fotos="grande")          # un retoque no repite la misma tabla
    (full.data / "identificacion_especies.csv").write_text("vieja", encoding="utf-8")
    assert report(full, formato="html", sobre_el_anterior=True)["otros_archivos"]

    def busy(folder):
        raise PermissionError(13, "en uso")
    monkeypatch.setattr(full.svc.species, "export_csv", busy)
    r = report(full, formato="html")
    assert r["archivo"] and "otros_archivos" not in r and "Excel" in r["avisos"][-1]


def test_a_finished_campaign_does_not_hide_decisions_left_in_another(full, monkeypatch):
    from craix.agent import cards
    full.human("aprobar_todo", fase="especies")
    monkeypatch.setattr(cards, "_open_files", lambda folder, actions=False: ([], set()))
    monkeypatch.setattr(cards, "rejected", lambda svc, folder: [])
    monkeypatch.setattr(cards, "elsewhere", lambda here, recent=False: [])
    (full.data / "_craix_agente" / "informes").mkdir(parents=True, exist_ok=True)
    (full.data / "_craix_agente" / "informes" / "x.md").write_text("x", encoding="utf-8")
    before = cards.next_step(full.svc, full.data)["mensaje"]
    monkeypatch.setattr(cards, "elsewhere", lambda here, recent=False: [{"carpeta": "C:/otra", "total": 1}])
    after = cards.next_step(full.svc, full.data)["mensaje"]
    assert before == "La campaña está completa. ¿Algo más?" and after == "Esta campaña está completa, pero 1 decisión lo espera en otra."


def test_reports_name_the_organization_of_this_computer(full, monkeypatch):
    from craix import organizacion
    for name, shown in (("Corpo <Norte>", "• Corpo &lt;Norte&gt;</p>"), ("", "</p>")):
        monkeypatch.setattr(organizacion, "current", lambda: {"nombre": name})
        page = text(full, secciones=["especies"])[0]
        assert shown in page.split('class="camp">')[1][:200] and "mineros" not in page.lower()
    assert "Informe realizado mediante" in page.split("<footer>")[1] and "crAIX" not in page.split("<main>")[0].split("</style>")[1]           # crAIX solo firma al pie


@pytest.fixture
def own_look(tmp_path, monkeypatch):
    """Un equipo limpio: sin logo ni plantilla guardados."""
    from craix import organizacion
    monkeypatch.setattr(organizacion, "_path", lambda name: tmp_path / "org" / name)
    from craix import estilo
    monkeypatch.setattr(estilo, "_file", lambda: tmp_path / "org" / "informe.json")
    return estilo


def _flag(*colors):
    import base64
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (600, 200), "white")
    for k, (c, wide) in enumerate(colors):
        ImageDraw.Draw(im).rectangle((20 + 190 * k, 40, 20 + 190 * k + wide, 160), c)
    out = io.BytesIO()
    im.save(out, "PNG")
    return base64.b64encode(out.getvalue()).decode()


def test_the_colors_come_from_the_logo_and_a_person_can_change_them(own_look):
    from craix import organizacion
    assert own_look.resolved()["usa"] == {"principal": "#0D3B33", "acento": "#2BB184"}                         # sin logo propio, la de siempre
    organizacion.save(_flag(("#0057b8", 170), ("#ffb000", 90)), "Reserva Norte")
    auto = own_look.resolved()
    assert own_look.contrast(auto["usa"]["principal"], "#0057B8") < 1.1 and own_look.contrast(auto["usa"]["acento"], "#FFB000") < 1.1 and len(auto["del_logo"]) == 2
    own_look.save({"principal": "#8a1f5c", "lema": "Cuidamos el bosque"})
    page = plantilla.sample()
    assert "#8A1F5C" in page and "Cuidamos el bosque" in page and "#0D3B33" not in page and "#f3f8f5" not in page
    assert own_look.save({"principal": "", "acento": ""})["lema"] == "Cuidamos el bosque" and own_look.resolved()["usa"] == auto["usa"]


@pytest.mark.parametrize("color", ["#FFD100", "#FFFFFF", "#7FE0A0", "#000000", "#E30613"])
def test_white_letters_can_always_be_read_over_the_main_color(own_look, color):
    assert own_look.contrast(own_look.palette(color, "#FF8800")["DARK"]) >= 4.5


def test_a_wrong_color_or_a_damaged_file_does_not_break_the_reports(own_look):
    for bad in ({"principal": "azul"}, {"estilo": "otra"}):
        with pytest.raises(own_look.StyleError):
            own_look.save(bad)
    own_look._file().parent.mkdir(parents=True, exist_ok=True)
    own_look._file().write_text("{roto", encoding="utf-8")
    assert own_look.saved() == own_look.DEFAULT and "<main>" in plantilla.sample()


def test_the_scientific_style_says_how_it_was_done(full, own_look):
    got = full.op("run_app_action", accion="cambiar_plantilla_informe", datos={"estilo": "cientifica"}, agente=AGENT)
    assert "cientifica" in str(got)
    page = text(full)[0]
    assert "Métodos y fuentes" in page and "MegaDetector v5a" in page and "arXiv:1907.06772" in page


def _paper_logo(back, draw):
    import base64
    from PIL import Image, ImageDraw
    from craix import estilo, organizacion
    im = Image.new("RGBA", (600, 200), back)
    draw(ImageDraw.Draw(im))
    out = io.BytesIO()
    im.save(out, "PNG")
    organizacion.save(base64.b64encode(out.getvalue()).decode())
    return Image.open(io.BytesIO(estilo.logo())).convert("RGBA")


@pytest.mark.parametrize("back", ["#0057b8", "white", "black"])
def test_only_the_symbol_of_the_logo_reaches_the_report(own_look, back):
    def draw(d):
        d.ellipse((30, 30, 170, 170), "#e07b00")
        d.rectangle((260, 60, 560, 140), "#333333" if back == "white" else "white")
    im = _paper_logo(back, draw)
    assert im.getpixel((0, 0))[3] == 0 and im.getpixel((180, 70))[3] == 0                                      # sin fondo
    assert im.getpixel((70, 70)) == (224, 123, 0, 255)                                                         # el símbolo, con su color
    r, g, b, a = im.getpixel((400, 70))
    assert a == 255 and own_look.contrast(f"#{r:02X}{g:02X}{b:02X}") >= 4.5                                    # las letras se leen en la hoja


def test_the_white_inside_the_drawing_keeps_its_color(own_look):
    def draw(d):
        d.ellipse((30, 30, 170, 170), "#1b7a3a")
        d.rectangle((80, 80, 120, 120), "white")
    assert _paper_logo((0, 0, 0, 0), draw).getpixel((70, 70)) == (255, 255, 255, 255)

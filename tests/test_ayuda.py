"""La ayuda «?» y la que usa el agente: nada de lo que dice puede ser inventado."""
from __future__ import annotations

import json
import re
import shutil
import subprocess

import pytest

from craix.agent import acciones, ayuda
from craix.chat.tools import Toolbox
from craix.comportamiento import analisis as A
from test_agent import env, model_dir  # noqa: F401

STATIC = ayuda.GUIDE.parent
PLACES = json.loads((STATIC / "ayuda_lugares.json").read_text(encoding="utf-8"))
PAGE = (STATIC / "index.html").read_text(encoding="utf-8")
CODE = "\n".join(p.read_text(encoding="utf-8") for p in STATIC.glob("*.js") if not p.name.startswith("ayuda"))
HELP = (STATIC / "ayuda.js").read_text(encoding="utf-8")
IDS = {t["id"] for t in ayuda.topics() + ayuda.articles()}
split = lambda t: [x.strip() for x in t.split(",") if x.strip()]                        # noqa: E731


@pytest.mark.parametrize("t", ayuda.topics(), ids=lambda t: t["id"])
def test_everything_the_guide_names_exists(t):
    for name in re.findall(r"#([\w-]+)", t["sel"]):
        assert f'id="{name}"' in PAGE + CODE, f"No existe #{name}"
    for attr in re.findall(r"\[([\w-]+=\"[^\"]+\")\]", t["sel"]):
        key, value = attr.split("=")
        assert attr in PAGE + CODE or (key == "data-rsub" and f"[{value}," in CODE), f"No existe {attr}"
    for name in re.findall(r"\.([\w-]+)", t["sel"]):
        assert name in PAGE + CODE
    if "vista" in t:
        assert f'data-view="{t["vista"]}"' in PAGE
    if "eco" in t:
        assert f'data-v="{t["eco"]}"' in PAGE
    for label in re.findall(r"«([^»]+)»", " ".join(t["pasos"])):
        assert label in PAGE + CODE, f"Ese texto no está en la pantalla: {label}"


@pytest.mark.parametrize("a", ayuda.articles(), ids=lambda a: a["id"])
def test_articles_only_name_what_exists(a):
    assert a["busca"] and a["cuerpo"] and f'"{a["seccion"]}"' in HELP, "la sección no está en el menú"
    assert set(split(a["ver"])) <= IDS - {a["id"]}
    for view in split(a["vista"]):
        assert f'data-view="{view}"' in PAGE
    for sim in re.findall(r"\{\{(\w+)\}\}", a["cuerpo"]):
        assert f"    {sim}(el) {{" in HELP
    for label in re.findall(r"«([^»]+)»", a["cuerpo"]):
        assert label.lower() in (PAGE + CODE).lower(), f"Ese texto no está en la pantalla: {label}"


@pytest.mark.parametrize("name", PLACES)
def test_every_linked_name_leads_somewhere(name):
    p = PLACES[name]
    assert name in PAGE + CODE and len({"tema", "abre", "sel"} & set(p)) == 1 and p.get("tema", "gpu") in IDS and p.get("abre", "diagnostico") == "diagnostico"
    for part in re.findall(r"#([\w-]+)", p.get("sel", "")) + ([p["vista"]] if "vista" in p else []):
        assert f'id="{part}"' in PAGE or f'data-view="{part}"' in PAGE
    for attr in re.findall(r"\[([^\]]+)\]", p.get("sel", "")) + ([f'data-v="{p["eco"]}"'] if "eco" in p else []):
        assert attr in PAGE


def test_help_links_and_tour_are_whole():
    assert len(IDS) == len(ayuda.topics()) + len(ayuda.articles()), "hay un tema repetido"
    asked = re.findall(r'"([\w-]+)"', re.search(r"const ASKED = .*", HELP)[0]) + re.findall(r'data-ayuda="([^"]+)"', PAGE)
    assert len(asked) > 10 and set(asked) <= IDS
    for step in json.loads((STATIC / "ayuda_recorrido.json").read_text(encoding="utf-8")):
        for name in re.findall(r"#([\w-]+)", step["sel"]):
            assert f'id="{name}"' in PAGE
        for part in re.findall(r"\[([^\]]+)\]|\.([\w-]+)", step["sel"]):
            assert "".join(part) in PAGE
        for label in re.findall(r"«([^»]+)»", step["texto"]):
            assert label in PAGE


@pytest.mark.skipif(not shutil.which("node"), reason="el buscador del navegador se prueba con Node")
def test_the_offline_search_understands_people():
    cases = {"No reconoce la gráfica": "gpu-no", "Videos negros": "danados", "Se cierra el programa": "apagon", "No encuentra animales": "no-detecta", "Se demora mucho": "lento",
             "Jaguar": "mapa-especies", "Cambiar especie": "corregir-especie", "Sacar Excel": "tabla-especies", "Mover proyecto": "mover-campana", "No tengo internet": "sin-internet",
             "megadetctor": "umbral", "ubicasion camaras": "ubicaciones", "rai": "abundancia", "comportamiento": "comportamiento", "se parece a": "se-parece", "sin internet": "sin-internet", "varias vistas": "vistas", "recortes duplicados": "quitar-repetido", "animal caminando": "comportamiento",
             "revisión masiva": "aprobar-bloque", "exportar video": "descargar-archivo", "exportar al SiB": "sib", "comportamiento sin internet": "sin-internet", "gpu": "gpu", "cambiar baterias": None, "dron bluetooth": None}
    script = """const L = require(process.argv[1]), fs = require("fs"), dir = process.argv[2], r = (f) => fs.readFileSync(dir + "/" + f, "utf8");
      const docs = [...JSON.parse(r("ayuda.json")), ...L.parse(r("ayuda_articulos.md"))];
      console.log(JSON.stringify({ found: JSON.parse(process.argv[3]).map((q) => L.search(docs, q).slice(0, 4).map((d) => d.id)), n: docs.length,
        ev: [L.events([0, 20, 40, 100], 30, true).length, L.events([0, 20, 40, 100], 30, false).length], safe: L.html("<img src=x> **a** «X»") }));"""
    out = subprocess.run(["node", "-e", script, str(STATIC / "ayuda_texto.js"), str(STATIC), json.dumps(list(cases))], capture_output=True, encoding="utf-8", timeout=60)
    assert out.returncode == 0, out.stderr
    r = json.loads(out.stdout)
    for (ask, want), found in zip(cases.items(), r["found"]):
        assert found[:1] == ([want] if want else []), (ask, found)
    assert r["n"] == len(IDS) and r["ev"] == [2, 3] and r["safe"] == "<p>&lt;img src=x&gt; <b>a</b> <b class=\"hp-ui\">X</b></p>"


def test_the_agent_can_do_what_the_guide_says(env):  # noqa: F811
    names = Toolbox(env.svc, str(env.data), "m", core=False).names
    for t in ayuda.topics():
        tool, _, action = t.get("agente", "get_app_help").partition(": ")
        assert tool in names and (not action or action in acciones.ACTIONS), t["id"]


@pytest.mark.parametrize("ask, topic", [
    ("¿Dónde puedo agregar la ubicación de las cámaras trampa?", "ubicaciones"), ("como descargo la tabla en excel", "tabla-especies"),
    ("¿crAIX está usando la tarjeta gráfica?", "gpu"), ("quiero agregar una especie que no aparece", "agregar-especie"), ("¿cómo genero un informe?", "informe"),
    ("me equivoqué, cómo deshago", "deshacer")])
def test_questions_find_their_function(env, ask, topic):  # noqa: F811
    first = env.op("get_app_help", pregunta=ask)["temas"][0]
    assert first["enlace"].endswith(f"(craix:ayuda/{topic})") and first["pasos"] and "«" not in str(first["pasos"])


def test_what_does_not_exist_is_said(env):  # noqa: F811
    r = env.op("get_app_help", pregunta="¿Cómo conecto un dron por bluetooth?")
    assert r["temas"] == [] and "No invente" in r["nota"] and len(r["titulos_que_existen"]) == len(IDS)
    r = env.op("get_app_help", pregunta="¿qué es un evento independiente?")
    assert r["explicacion"]["enlace"].endswith("(craix:ayuda/eventos)") and "30 minutos" in r["explicacion"]["texto"]


@pytest.mark.parametrize("said, shown", [
    ("Un jaguarundi camina de noche.", "El jaguarundi camina de noche."), ("Se observa el cuerpo de un jaguarundi.", "Se observa el cuerpo del jaguarundi."),
    ("Una paloma picotea; lleva una rama.", "La paloma picotea; lleva una rama."), ("Un colibrí vuela hacia un jaguarundi.", "El colibrí vuela hacia el jaguarundi."),
    ("El jaguarundi lleva un ave en la boca.", "El jaguarundi lleva un ave en la boca."), ("Un ave camina.", "El ave camina.")])
def test_the_animal_is_named_with_its_article(said, shown):
    r = {"que_se_ve": said, "especie": "Jaguarundi, Paloma de Punta Blanca, Especie de Colibri", "conductas": []}
    assert A.shown(r) == shown
    assert A.shown({**r, "conductas": ["varios_animales"]}) == said and A.shown({**r, "descripcion_ia": "Otra"}) == said

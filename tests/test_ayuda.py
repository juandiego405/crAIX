"""La ayuda «?» y la que usa el agente: nada de lo que dice puede ser inventado."""
from __future__ import annotations

import re

import pytest

from craix.agent import acciones, ayuda
from craix.chat.tools import Toolbox
from craix.comportamiento import analisis as A
from test_agent import env, model_dir  # noqa: F401

STATIC = ayuda.GUIDE.parent
PAGE = (STATIC / "index.html").read_text(encoding="utf-8")
CODE = "\n".join(p.read_text(encoding="utf-8") for p in STATIC.glob("*.js") if p.name != "ayuda.js")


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
    assert first["enlace"].endswith(f"(craix:ayuda/{topic})") and first["pasos"]


def test_what_does_not_exist_is_said(env):  # noqa: F811
    r = env.op("get_app_help", pregunta="¿Cómo conecto un dron por bluetooth?")
    assert r["temas"] == [] and "No invente" in r["nota"] and len(r["titulos_que_existen"]) == len(ayuda.topics())


@pytest.mark.parametrize("said, shown", [
    ("Un jaguarundi camina de noche.", "El jaguarundi camina de noche."), ("Se observa el cuerpo de un jaguarundi.", "Se observa el cuerpo del jaguarundi."),
    ("Una paloma picotea; lleva una rama.", "La paloma picotea; lleva una rama."), ("Un colibrí vuela hacia un jaguarundi.", "El colibrí vuela hacia el jaguarundi."),
    ("El jaguarundi lleva un ave en la boca.", "El jaguarundi lleva un ave en la boca."), ("Un ave camina.", "El ave camina.")])
def test_the_animal_is_named_with_its_article(said, shown):
    r = {"que_se_ve": said, "especie": "Jaguarundi, Paloma de Punta Blanca, Especie de Colibri", "conductas": []}
    assert A.shown(r) == shown
    assert A.shown({**r, "conductas": ["varios_animales"]}) == said and A.shown({**r, "descripcion_ia": "Otra"}) == said

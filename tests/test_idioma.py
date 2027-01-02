"""Idiomas: los textos cuadran con sus huecos, nada se pierde al traducir, la pantalla y el servidor dicen lo mismo, e INGA lo puede cambiar."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from craix import idioma
from craix.agent import plantilla

OTHERS = ("en", "pt", "fr")
HOLE = re.compile(r"\{(\d+)\}")
STATIC = Path(idioma.__file__).parent / "api" / "static"
SAY = ["Etapa 4 · Resumen", "36 archivos", "Archivo 1 de 36", "3 mar – 28 abr 2026", "46 registros (50,0 %)", "1 · Pecarí de Collar ✓", "5 recortes son Jaguar", "Identificar especies (12 recortes)",
       "✓ Usted ya decidió 1. Faltan 7 de esta sugerencia.", "ESPECIES IDENTIFICADAS", "Campaña: Campaña de ejemplo • Mineros Colombia", "93,4 %", "Se procesaron 128 archivos de 3 cámaras: 92 con animales. La especie con más registros es Pecarí de collar (46 registros, 50,0 %).", "8 recortes son mamífero", "y 1 más",
       "0011_cam.jpg", "Una frase que nadie ha traducido todavía, con 3 archivos"]


@pytest.mark.parametrize("lang", OTHERS)
def test_every_text_keeps_its_holes(lang):
    for k, v in idioma.dictionary(lang).items():
        asked, given = HOLE.findall(k), HOLE.findall(v)
        assert v.strip() and set(given) <= set(asked), (k, v)
        for n in set(asked) - set(given):                     # solo puede faltar una terminacion: archivo{2}
            assert re.search(r"[^\W\d_]{2}\{" + n + r"\}(?![^\W\d_])", k), (k, v)


@pytest.mark.parametrize("lang", OTHERS)
def test_the_main_screens_are_translated(lang):
    """Las etapas y los botones de siempre, en los tres idiomas."""
    with idioma.use(lang):
        for s in ("Procesar", "Revisar", "Identificar especies", "Resumen", "Trazabilidad", "Aprobar", "Deshacer", "Guardar corrección", "Sin animales", "Con animales", "Plantilla de informes"):
            assert s in idioma.dictionary(), s
        assert idioma.t("Identificar especies") != "Identificar especies"
        page = (STATIC / "index.html").read_text(encoding="utf-8")
        shown = {" ".join(x.split()) for x in re.findall(r">([^<>]*[a-záéíóú]{3}[^<>]*)<", re.sub(r"(?s)<(script|style).*?</\1>", "", page))}
        left = [x for x in shown if idioma.t(x) == x and " " in x]
        assert len(left) <= len(shown) * .03, left


def test_translating_never_loses_what_it_does_not_know():
    with idioma.use("en"):
        assert idioma.t("archivo_raro_77.jpg") == "archivo_raro_77.jpg" and idioma.t("  36 archivos ") == "  36 files "
        out = idioma.t("121 aprobados • 7 corregidos • 0 pendientes de revisión humana. 3 cámaras • 56 días con archivos.")
        assert re.findall(r"\d+", out) == ["121", "7", "0", "3", "56"]
    assert idioma.t("36 archivos") == "36 archivos"


@pytest.mark.parametrize("lang", OTHERS)
def test_species_names_follow_the_language(lang):
    names = idioma.species(lang)
    if not names:
        pytest.skip("sin el modelo de especies")
    assert len(names) > 3000
    with idioma.use(lang):
        assert idioma.t("Pecarí de Collar") == {"en": "Collared peccary", "pt": "Cateto", "fr": "Pécari à collier"}[lang]


@pytest.mark.skipif(not shutil.which("node"), reason="sin node")
@pytest.mark.parametrize("lang", OTHERS)
def test_the_screen_and_the_server_say_the_same(lang, tmp_path):
    with idioma.use(lang):
        want, source = [idioma.t(x) for x in SAY], idioma.script()
    stub = "const window=globalThis;globalThis.confirm=globalThis.alert=()=>{};globalThis.NodeFilter={};globalThis.MutationObserver=class{observe(){}};globalThis.document={documentElement:{},addEventListener(){}};"
    f = tmp_path / "x.js"
    f.write_text(f"{stub}\n{source}\nprocess.stdout.write(JSON.stringify({json.dumps(SAY)}.map(window.T)));", encoding="utf-8")
    got = json.loads(subprocess.run(["node", str(f)], capture_output=True, check=True, timeout=60).stdout.decode("utf-8"))
    assert got == want


@pytest.mark.parametrize("lang", OTHERS)
def test_the_help_keeps_its_structure(lang):
    plain = json.loads(idioma.help_file("ayuda.json"))
    with idioma.use(lang):
        rows, text = json.loads(idioma.help_file("ayuda.json")), idioma.help_file("ayuda_articulos.md")
        places, tour = json.loads(idioma.help_file("ayuda_lugares.json")), json.loads(idioma.help_file("ayuda_recorrido.json"))
    assert [(r["id"], r["grupo"], len(r["pasos"])) for r in rows] == [(r["id"], r["grupo"], len(r["pasos"])) for r in plain]
    heads = lambda s: [(h.split("|")[0], h.split("|")[2]) for h in re.findall(r"^# (.*)$", s, re.M) if h.count("|") > 1]      # noqa: E731
    assert heads(text) == heads(idioma.help_file("ayuda_articulos.md"))
    assert [t["sel"] for t in tour] == [t["sel"] for t in json.loads(idioma.help_file("ayuda_recorrido.json"))]
    assert sorted(places.values(), key=str) == sorted(json.loads(idioma.help_file("ayuda_lugares.json")).values(), key=str)


def test_the_report_comes_out_in_the_language_asked():
    with idioma.use("en"):
        html = plantilla.sample({"estilo": "cientifica"})
    assert 'lang="en"' in html and "Report produced with" in html and "Collared" in html and "Informe realizado" not in html
    assert "Pecari tajacu" in html and "Leopardus pardalis" in html               # el nombre cientifico nunca cambia
    assert "Informe realizado mediante" in plantilla.sample({})


def test_the_language_is_saved_and_a_wrong_one_is_refused():
    assert idioma.current() == "es" and idioma.save("inglés") == "en" and idioma.current() == "en"
    with idioma.use("fr"):
        assert idioma.current() == "fr"
    with pytest.raises(idioma.LanguageError):
        idioma.save("klingon")
    idioma._file().write_text("{roto", encoding="utf-8")
    assert idioma.current() == "es"

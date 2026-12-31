"""find_species: buscar una especie en todas las campañas con los datos guardados, sin enviar fotos al modelo."""
import json
import shutil

import pytest
from test_agent import env  # noqa: F401
from test_species import PECARI, model_dir  # noqa: F401

from craix.agent import buscar, policy
from craix.ecology import registry


@pytest.fixture
def two(env, tmp_path, monkeypatch):  # noqa: F811
    """La campaña abierta y otra igual, registradas en un registro de prueba."""
    env.to_species()
    conf = tmp_path / "conf"
    conf.mkdir()
    other = tmp_path / "otra"
    shutil.copytree(env.data, other)
    js = other / "video_detections.json"
    js.write_text(js.read_text(encoding="utf-8").replace(json.dumps(str(env.data))[1:-1], json.dumps(str(other))[1:-1]), encoding="utf-8")
    for db in other.rglob("*.sqlite*"):
        db.unlink()
    rows = [{"id": "PRY-1", "nombre": "Primera", "carpeta": str(env.data), "estado_registro": "activa"},
            {"id": "PRY-2", "nombre": "Segunda", "carpeta": str(other), "estado_registro": "activa"},
            {"id": "PRY-3", "nombre": "Perdida", "carpeta": str(tmp_path / "no_esta"), "estado_registro": "activa"}]
    monkeypatch.setattr(buscar, "_config_dir", lambda: conf)
    monkeypatch.setattr(registry, "load", lambda _d: {"campanas": rows})
    crop = env.svc.species.list_items(env.data)["items"][0]["id"]
    env.svc.species.decide(env.data, crop, "corregir", "Luis", PECARI.split(";")[0])
    env.name = env.svc.species.list_items(env.data)["items"][0]["final"]["nombre_comun"]
    env.other, env.rows = other, rows
    return env


def test_finds_in_every_campaign_and_sends_no_picture(two):
    r = two.http.post("/api/agent/op/find_species", json={"carpeta": str(two.data), "args": {"texto": "tayassuidae"}}).json()
    assert not r.get("imagenes")
    d = r["datos"]
    assert d["campanas_revisadas"] == 2 and d["no_disponibles"] == ["Perdida"]
    assert {c["campana"] for c in d["por_campana"]} == {"Primera", "Segunda"} and d["registros"][0]["segun"] == "persona"
    assert d["copias"] and all(x["copia_de"] == "Primera" for x in d["registros"] if x["campana"] == "Segunda" and "copia_de" in x)
    assert not any(k.startswith("_") for x in d["registros"] for k in x)
    png = two.http.get("/api/agent/archivo", params={"carpeta": str(two.data), "nombre": d["archivo"].replace("\\", "/").split("/data/")[-1]})
    assert png.status_code == 200 and png.content[:4] == b"\x89PNG"
    only = two.op("find_species", texto="tayassuidae", solo_confirmadas=True, mosaico=False)
    assert {x["segun"] for x in only["registros"]} == {"persona"} and "archivo" not in only


def test_a_campaign_without_permission_is_only_named(two, monkeypatch):
    monkeypatch.setattr(buscar, "is_authorized", lambda f: policy._key(f) != policy._key(two.other))
    d = two.op("find_species", texto="tayassuidae")
    assert d["sin_autorizar"]["campanas"] == ["Segunda"] and {x["campana"] for x in d["registros"]} == {"Primera"}
    assert str(two.other) not in json.dumps(d)
    assert "sin_autorizar" not in two.op("find_species", texto="crax alberti")


def test_words_plurals_and_nothing_found(two):
    fits = buscar.matcher("Paujiles de pico azul")
    assert fits({"nombre_comun": "Paujil de pico azul"}) and not fits({"nombre_comun": "Pava"})
    assert buscar.matcher("crax alberti")({"nombre_cientifico": "Crax alberti"})
    d = two.op("find_species", texto="crax alberti")
    assert d["archivos"] == 0 and d["registros"] == [] and "archivo" not in d
    assert "minimo" in two.op("find_species", ok=False, texto=" de ")
    p = two.op("find_species", texto="tayassuidae", limite=1)
    assert len(p["registros"]) == 1 and p["siguiente_desde"] == 1

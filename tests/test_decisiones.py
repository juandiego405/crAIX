"""Decisiones agrupadas, manada y archivos vacios: lo que la persona ve al final del chat."""
import numpy as np
import pytest
import json
from test_agent import AGENT, CIERVO, PECARI, WHY, env  # noqa: F401
from test_species import FAM_PEC, TATABRO, model_dir  # noqa: F401
from test_directo import go  # noqa: F401

from craix.agent import mosaics

NAME = PECARI.split(";")[0]


def get(env, name):  # noqa: F811
    return env.http.get(f"/api/agent/{name}", params={"carpeta": str(env.data)}).json()


def species(env):  # noqa: F811
    return env.svc.species.list_items(env.data)["items"]


def herd(env, monkeypatch, n=2):  # noqa: F811
    """Todos los recortes como si salieran a la vez en un mismo video."""
    real = env.svc.species.list_items

    def same(folder, *a):
        d = real(folder, *a)
        for i in d["items"]:
            i.update(video_id="CAM1/detected_videos/manada.mp4", count=n)
        return d
    monkeypatch.setattr(env.svc.species, "list_items", same)
    monkeypatch.setattr(mosaics.Mosaics, "_near_block", lambda s, folder, e, listed: np.zeros((mosaics.NEAR, mosaics.NEAR, 3), np.uint8))
    monkeypatch.setattr(type(env.svc.props), "_has_person", lambda s, folder, item: False)


def test_an_empty_file_is_never_approved_by_the_ai(env, go):  # noqa: F811
    """El colibri: ni MegaDetector ni la IA lo vieron, y quedo aprobado como «sin animales» sin que nadie lo mirara."""
    empty = env.fid("vacio.mp4")
    env.settings.raw["agente"]["muestreo_aleatorio"] = 1.0
    none = lambda ai, d: {str(n): {"respuesta": "vacio", "confianza": 0.9} for n in range(1, 17)}  # noqa: E731
    r = go(none, etapas=["deteccion"])
    left = {i["id"]: i for i in env.svc.review.list_items(env.data)["items"]}
    assert left[empty]["status"] == "pendiente" and r["coinciden"] == 0 and r["para_la_persona"] >= 1, r
    assert go(none, etapas=["deteccion"])["imagenes"] == 0                             # y no se gasta otra imagen en lo mismo
    p = env.svc.props.approve_detections(env.data, AGENT, [empty], WHY)
    assert env.svc.props.agree(env.data, p["id"]) is False                                       # ni una propuesta vieja lo cierra sola
    bulk = next(a for a in get(env, "siguiente")["acciones"] if a.get("hacer") == "todo")
    assert any("sin animales" in x for x in bulk["detalle"])


def test_the_same_species_is_one_decision(env):  # noqa: F811
    env.to_species()
    crops = [i["id"] for i in species(env)]
    made = [env.op("propose_species_correction", recorte=c, etiqueta=PECARI, justificacion=WHY, confianza=0.9, agente=AGENT)["id"] for c in crops]
    t, p = get(env, "bandeja"), get(env, "pendientes")
    rows = t["claras"] + t["dudosas"]
    assert len(rows) == p["total"] == 1 and rows[0]["ids"] == made and len(rows[0]["partes"]) == len(crops)
    assert rows[0]["datos"]["recortes"] == crops and set(p["propuesto"]) == set(crops)
    env.human("aprobar", propuestas=rows[0]["ids"], aplicar=True, con_alertas=True)
    assert {i["final"]["etiqueta"] for i in species(env)} == {PECARI} and get(env, "pendientes")["total"] == 0


def test_the_person_names_the_species_the_ai_could_not(env):  # noqa: F811
    env.to_species()
    crops = [i["id"] for i in species(env)]
    ask = lambda **k: env.http.get("/api/agent/especies", params={"carpeta": str(env.data), **k}).json()          # noqa: E731
    assert {t["etiqueta"] for t in ask(cerca=FAM_PEC)} == {PECARI, TATABRO} and ask(cerca=FAM_PEC)[0]["en_pais"]     # sin escribir nada
    assert ask(q="tajacu")[0]["etiqueta"] == PECARI and ask() == []
    pid = env.op("propose_species_correction", recorte=crops[0], etiqueta=FAM_PEC, justificacion=WHY, confianza=0.9, agente=AGENT)["id"]
    before = species(env)[0]["final"]
    env.human("aprobar", ok=False, propuestas=[pid], aplicar=True, etiqueta="no existe")
    env.human("aprobar", ok=False, propuestas=[pid], aplicar=True, etiqueta=PECARI, persona="")
    assert env.svc.props.get(env.data, pid)["estado"] == "pendiente"
    r = env.human("aprobar", propuestas=[pid], aplicar=True, con_alertas=True, etiqueta=PECARI)
    it, p = species(env)[0], env.svc.props.get(env.data, pid)
    assert not r["fallidas"] and it["final"]["etiqueta"] == PECARI and it["origin"] == "manual"
    assert p["propuesta_ia"]["etiqueta"] == FAM_PEC and p["validacion"]["responsable"] == "Ana"
    assert ask(cerca=FAM_PEC)[0] | {"ya_vista": True} == ask(cerca=FAM_PEC)[0]
    env.human("deshacer", propuestas=[pid])
    assert species(env)[0]["final"] == before


def test_a_species_missing_in_the_dictionary_is_added_from_the_card(env):  # noqa: F811
    env.to_species()
    crop = species(env)[0]["id"]
    pid = env.op("propose_species_correction", recorte=crop, etiqueta=FAM_PEC, justificacion=WHY, agente=AGENT)["id"]
    new = env.op("propose_new_species", clase="mammalia", orden="cetartiodactyla", familia="tayassuidae", genero="catagonus", especie="wagneri",
                 nombre_comun="Taguá", recortes=[crop], justificacion=WHY, agente=AGENT)["id"]
    ask = lambda **k: env.http.get("/api/agent/especies", params={"carpeta": str(env.data), **k}).json()          # noqa: E731
    assert ask(cerca=FAM_PEC)[0]["nueva"] and ask(q="tagu")[0]["nombre_cientifico"] == "Catagonus wagneri"
    add = lambda sci, near=FAM_PEC, **k: env.human("agregar_especie", nombre_comun="Taguá", nombre_cientifico=sci, etiqueta=near, **k)     # noqa: E731
    add("Catagonus", ok=False)
    add("Rarus rarus", near="", ok=False)
    t = add("Catagonus wagneri")
    assert t["familia"] == "tayassuidae" and add("Pecari maximus", near="")["familia"] == "tayassuidae"           # del genero, sin la IA
    env.human("aprobar", propuestas=[pid], aplicar=True, con_alertas=True, etiqueta=t["etiqueta"])
    assert species(env)[0]["final"]["etiqueta"] == t["etiqueta"] and env.svc.props.get(env.data, new)["estado"] == "retirada"


def test_many_approvals_are_saved_once_and_shown_once(env, monkeypatch):  # noqa: F811
    from craix.storage import detections_json
    env.to_species()
    crops, real, writes = [i["id"] for i in species(env)], detections_json._touch, []
    ids = [env.svc.props.species_batch(env.data, AGENT, [c], PECARI, WHY)["id"] for c in crops]
    late = env.svc.props.species_batch(env.data, AGENT, crops, TATABRO, WHY)["id"]                 # sobre los mismos: gana la primera
    monkeypatch.setattr(detections_json, "_touch", lambda *a: (writes.append(1), real(*a))[1])
    seq = env.svc.activity.seq
    r = env.human("aprobar", propuestas=[*ids, late], aplicar=True, con_alertas=True)
    assert len(crops) > 1 and len(writes) == 1 and not r["fallidas"] and [x["id"] for x in r["aplicadas"]] == [*ids, late]
    assert {i["final"]["etiqueta"] for i in species(env)} == {PECARI} and r["aplicadas"][-1]["resultado"]["omitidos_por_cambios"] == len(crops)
    told = [e for e in env.svc.activity.since(seq) if e["tipo"] == "cambio"]
    assert told[0]["total"] == len(crops) and told[0]["ids"] == [crops[-1]]
    env.human("deshacer", propuestas=ids)
    assert {i["status"] for i in species(env)} == {"pendiente"}


def test_undoing_a_group_is_all_or_nothing(env):  # noqa: F811
    env.to_species()
    crops = [i["id"] for i in species(env)]
    pid = env.svc.props.species_batch(env.data, AGENT, crops, PECARI, WHY)["id"]
    env.human("aprobar", propuestas=[pid], aplicar=True, con_alertas=True)
    env.svc.species.decide(env.data, crops[-1], "corregir", "Ana", TATABRO)
    assert "posterior" in env.human("deshacer", ok=False, propuestas=[pid])
    assert [i["status"] for i in species(env)].count("pendiente") == 0


def test_naming_works_in_groups_and_when_the_ai_agreed_with_craix(env):  # noqa: F811
    env.to_species()
    crops = [i["id"] for i in species(env)]
    pid = env.op("propose_species_acceptance", recortes=crops, justificacion=WHY, agente=AGENT)["id"]
    if len(env.svc.props.get(env.data, pid)["datos"]["especies"]) > 1:
        return env.human("aprobar", ok=False, propuestas=[pid], aplicar=True, con_alertas=True, etiqueta=TATABRO)
    env.human("aprobar", propuestas=[pid], aplicar=True, con_alertas=True, etiqueta=TATABRO)
    assert {i["final"]["etiqueta"] for i in species(env)} == {TATABRO} and {i["origin"] for i in species(env)} == {"propuesta_agente"}
    env.human("deshacer", propuestas=[pid])
    assert {i["status"] for i in species(env)} == {"pendiente"}


def test_one_species_for_the_whole_video(env, monkeypatch):  # noqa: F811
    env.to_species()
    herd(env, monkeypatch, 3)
    crops = [i["id"] for i in species(env)]
    env.svc.species.decide(env.data, crops[1], "aceptar", "Ana")                                 # uno ya verificado con otro nombre
    a = env.op("propose_species_correction", recorte=crops[0], etiqueta=PECARI, justificacion=WHY, agente=AGENT)
    t = get(env, "bandeja")
    assert (t["claras"] + t["dudosas"])[0]["video_otros"] == len(crops) - 1
    r = env.human("aprobar", propuestas=[a["id"]], aplicar=True, todo_el_video=True)
    assert not r["fallidas"] and {i["final"]["etiqueta"] for i in species(env)} == {PECARI}
    env.human("deshacer", propuestas=[x["id"] for x in r["aplicadas"]])
    assert [i["status"] for i in species(env)].count("pendiente") == len(crops) - 1               # y vuelve como estaba


def test_the_ai_knows_who_goes_together(env, monkeypatch):  # noqa: F811
    env.to_species()
    herd(env, monkeypatch)
    listed = {i["id"]: i for i in species(env)}
    one = next(iter(listed.values()))
    clue = env.svc.mosaics.clues(env.data, one, listed, True)["mismo_video"]
    assert clue["animales_a_la_vez"] == 2 and sum(clue["speciesnet_dijo_de_los_demas"].values()) == len(listed) - 1
    assert "mismo_video" not in env.svc.mosaics.clues(env.data, one, listed, False)              # SpeciesNet los llamo igual: no hace falta decirlo
    env.settings.raw["agente"]["manada_misma_especie"] = False
    assert "mismo_video" not in env.svc.mosaics.clues(env.data, one, listed, True)


def near(env, go, monkeypatch, said):  # noqa: F811
    env.to_species()
    herd(env, monkeypatch)
    monkeypatch.setattr(mosaics, "group_events", lambda items, minutes: [[i] for i in items])
    return go(lambda ai, d: {n: {"respuesta": said[int(n) - 1], "confianza": 0.8, "rasgos": "x"} for n in d["detalle"]}, etapas=["especies"])


def test_an_unclear_one_follows_its_herd_but_the_person_decides(env, go, monkeypatch):  # noqa: F811
    r = near(env, go, monkeypatch, [NAME, "?", NAME, "?"])
    assert len(r["propuestas"]) == 1 and r["para_la_persona"] == 0, r
    p = env.op("get_review_proposal", propuesta=r["propuestas"][0])
    assert len(p["datos"]["recortes"]) == len(species(env)) and "a la vez con los demas" in p["justificacion"] and p["estado"] == "pendiente"


@pytest.mark.parametrize("other", [CIERVO.split(";")[0], "Unicornio azul"])
def test_the_herd_does_not_hide_a_different_animal(env, go, monkeypatch, other):  # noqa: F811
    r = near(env, go, monkeypatch, [NAME, other, "?", "?"])
    found = [env.op("get_review_proposal", propuesta=p) for p in r["propuestas"]]
    assert r["estado"] == "terminado" and r["para_la_persona"] >= 1, r
    mine = [p for p in found if p["datos"]["etiqueta"] == PECARI]
    if other == "Unicornio azul":                                                                # solo la que no se ve sigue a la manada
        assert len(mine[0]["datos"]["recortes"]) == len(species(env)) - 1
    else:
        assert all("a la vez con los demas" not in p["justificacion"] for p in found)


def test_the_first_model_is_not_the_one_that_costs_the_most(env):  # noqa: F811
    chat = env.svc.chat
    got = chat._prefer([{"id": "gpt-6.2-astra"}, {"id": "gpt-6.2-sol"}])
    assert [m["preferido"] for m in got] == [False, True]
    assert not any(m["preferido"] for m in chat._prefer([{"id": "otro"}]))


def test_rejected_cases_come_back_for_a_manual_review(env):  # noqa: F811
    env.to_species()
    get = lambda what: env.http.get("/api/agent/" + what, params={"carpeta": str(env.data)}).json()       # noqa: E731
    crops = [i["id"] for i in species(env)]
    no = env.svc.props.species_batch(env.data, AGENT, crops[:1], PECARI, WHY)["id"]
    other = env.svc.props.species_batch(env.data, AGENT, crops[1:], PECARI, WHY)["id"]
    env.human("rechazar", propuestas=[no])
    assert [c["id"] for c in get("rechazados")["casos"]] == crops[:1]
    assert not [a for a in get("siguiente")["acciones"] if a.get("hacer") == "repaso"]                     # primero, lo que falta por decidir
    env.human("aprobar", propuestas=[other], aplicar=True, con_alertas=True)
    assert [a["texto"] for a in get("siguiente")["acciones"] if a.get("hacer") == "repaso" and not a.get("todo")] == ["Revisar los rechazados (1)"]
    assert get("bandeja")["rechazados"] == 1
    env.svc.species.decide(env.data, crops[0], "corregir", "Ana", TATABRO)
    row = next(i for i in species(env) if i["id"] == crops[0])
    p = json.loads((env.data / "_craix_agente/propuestas.json").read_text("utf8"))
    p[no]["cierre"]["fecha"] = "2020-01-01 00:00:00"                                                       # se decidió después de rechazar
    (env.data / "_craix_agente/propuestas.json").write_text(json.dumps(p), "utf8")
    assert row["status"] == "corregido" and get("rechazados")["casos"] == []
    assert any(a.get("todo") for a in get("siguiente")["acciones"])

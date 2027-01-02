"""La persona decide en la pantalla de crAIX: la sugerencia de INGA sobre lo mismo se va sola, sin quedar como rechazada, y vuelve al deshacer."""

from __future__ import annotations

import pytest
from test_agent import AGENT, WHY, env, model_dir  # noqa: F401
from test_species import CIERVO, PECARI


@pytest.fixture()
def ui(env):  # noqa: F811
    env.to_species()

    def post(path, **body):
        r = env.http.post("/api/" + path, json={"data_folder": str(env.data), "reviewer": "Ana", **body})
        assert r.status_code == 200, r.text
        return r.json()
    env.post = post
    env.get = lambda what: env.http.get("/api/agent/" + what, params={"carpeta": str(env.data)}).json()
    env.p = lambda pid: env.svc.props.get(env.data, pid)
    return env


def _crops(env):  # noqa: F811
    return [i["id"] for i in env.svc.species.list_items(env.data)["items"]]


def test_a_correction_on_screen_closes_the_suggestion_without_rejecting_it(ui):
    c = _crops(ui)
    one = ui.op("propose_species_correction", recorte=c[0], etiqueta=PECARI, justificacion=WHY, agente=AGENT)["id"]
    other = ui.op("propose_species_correction", recorte=c[1], etiqueta=PECARI, justificacion=WHY, agente=AGENT)["id"]
    ui.post("species/decision", id=c[0], action="corregir", label=CIERVO, origin="busqueda")
    assert ui.p(one)["estado"] == "retirada" and ui.p(one)["cierre"]["quien"] == "crAIX" and ui.p(other)["estado"] == "pendiente"
    assert ui.get("pendientes")["ids"] == [other] and ui.get("rechazados")["casos"] == []
    ui.post("species/decision", id=c[0], action="reabrir", restoring=True)                       # Ctrl+Z
    assert ui.p(one)["estado"] == "pendiente" and "cierre" not in ui.p(one)
    ui.post("species/decision", id=c[0], action="corregir", label=CIERVO, origin="busqueda")     # Ctrl+Y
    assert ui.p(one)["estado"] == "retirada"


def test_a_batch_only_loses_what_the_person_decided(ui):
    c = _crops(ui)
    pid = ui.svc.props.species_batch(ui.data, AGENT, c[:3], PECARI, WHY)["id"]
    full = ui.p(pid)
    ui.post("species/decision", id=c[1], action="corregir", label=CIERVO, origin="busqueda")
    p = ui.p(pid)
    assert p["estado"] == "pendiente" and p["datos"]["recortes"] == [c[0], c[2]] and p["evidencia"] == {}
    assert sum(p["prediccion_original"]["especies"].values()) == 2
    ui.post("species/decision", id=c[1], action="reabrir", restoring=True)
    assert ui.p(pid) == full
    ui.post("species/approve-many", ids=c[:3])
    assert ui.p(pid)["estado"] == "retirada"
    for i in c[:3]:
        ui.post("species/decision", id=i, action="reabrir", restoring=True)
    assert ui.p(pid) == full
    ui.human("aprobar", propuestas=[pid], aplicar=True, con_alertas=True)
    assert ui.p(pid)["resultado"]["asignados"] and set(ui.p(pid)["resultado"]["asignados"]) == set(c[:3])


def test_the_whole_video_closes_what_was_suggested_for_all_its_animals(ui):
    a, b = ui.crops("dos.jpg")
    ids = [ui.op("propose_species_correction", recorte=x, etiqueta=PECARI, justificacion=WHY, agente=AGENT)["id"] for x in (a, b)]
    ui.post("species/decision", id=a, action="corregir", label=CIERVO, origin="busqueda", all_in_file=True, override=True)
    assert [ui.p(i)["estado"] for i in ids] == ["retirada"] * 2


def test_removing_an_animal_or_its_file_and_undoing_it(ui):
    fid, (_, b) = ui.fid("dos.jpg"), ui.crops("dos.jpg")
    pid = ui.op("propose_species_correction", recorte=b, etiqueta=PECARI, justificacion=WHY, agente=AGENT)["id"]
    ui.post("species/remove-animal", id=b)
    assert ui.p(pid)["estado"] == "retirada"
    ui.post("species/restore-animal", video_id=fid, animal=2)
    assert ui.p(pid)["estado"] == "pendiente"
    out = ui.post("species/discard-file", id=fid)["id"]
    assert ui.p(pid)["estado"] == "retirada"
    ui.post("species/restore-file", id=out)
    assert ui.p(pid)["estado"] == "pendiente"


def test_detections_follow_the_screen_too(env):  # noqa: F811
    ids = [i["id"] for i in env.svc.review.list_items(env.data)["items"]][:3]
    pid = env.op("propose_detection_approval", ids=ids, justificacion=WHY, agente=AGENT)["id"]
    body = {"data_folder": str(env.data), "reviewer": "Ana"}
    assert env.http.post("/api/review/decision", json={**body, "id": ids[0], "action": "aprobar"}).status_code == 200
    p = env.svc.props.get(env.data, pid)
    assert p["estado"] == "pendiente" and p["datos"]["archivos"] == ids[1:]
    assert env.http.post("/api/review/undo", json=body).status_code == 200
    assert env.svc.props.get(env.data, pid)["datos"]["archivos"] == ids
    env.http.post("/api/review/approve-many", json={**body, "ids": ids})
    assert env.svc.props.get(env.data, pid)["estado"] == "retirada"


def test_rejecting_after_having_corrected_does_not_ask_again(ui):
    """Lo que ya habia pasado: corregido en pantalla, rechazada despues la sugerencia, y volvia en «Revisar los rechazados»."""
    c = _crops(ui)[0]
    pid = ui.svc.props.species_batch(ui.data, AGENT, [c], PECARI, WHY)["id"]
    p = ui.p(pid)
    p["creada"] = "2020-01-01 00:00:00"
    from craix.agent.store import AgentStore
    AgentStore(ui.data).save_proposal(p)
    ui.svc.species.decide(ui.data, c, "corregir", "Ana", CIERVO)
    ui.human("rechazar", propuestas=[pid])
    assert ui.get("rechazados")["casos"] == []

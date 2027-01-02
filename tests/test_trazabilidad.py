"""Linea de tiempo: junta los registros sin cambiarlos, y dice quien hizo que, en bloque o de a uno, y que se deshizo."""

from __future__ import annotations

import csv
import time

import cv2
import numpy as np
import pytest
from test_agent import AGENT, WHY, env, model_dir  # noqa: F401

from craix.agent import policy as P
from craix.agent.historia import Historia
from craix.ecology import store as eco_store
from craix.agent.store import AgentStore

URL = "/api/agent/trazabilidad"


@pytest.fixture()
def line(env):  # noqa: F811
    def ask(path="", ok=200, **q):
        r = env.http.get(URL + path, params={"carpeta": str(env.data), **q})
        assert r.status_code == ok, r.text
        return r.json() if r.headers["content-type"].startswith("application/json") else r.content
    return ask


def _ids(env):  # noqa: F811
    return [i["id"] for i in env.svc.review.list_items(env.data)["items"]]


def test_a_bulk_approval_is_one_fact_with_all_its_files_and_its_undo(env, line):  # noqa: F811
    ids = _ids(env)
    env.svc.review.approve_many(env.data, ids, "Ana")
    before = (env.data / "revision_humana.csv").read_bytes()
    e = line(fase="deteccion")["hechos"][0]
    assert e["bloque"] and e["quien"] == "Ana" and e["total"] == len(ids) and e["titulo"] == f"Aprobó {len(ids)} archivos" and e["minis"]
    d = line("/hecho", id=e["id"], limite=1)
    assert d["total"] == len(ids) and d["siguiente"] == 1 and len(d["items"]) == 1
    every = line("/hecho", id=e["id"])["items"]
    assert {i["id"] for i in every} == set(ids) and {i["estado"] for i in every} == {"vigente"}
    assert line()["resumen"] == {"vigentes": len(ids), "en_bloque": len(ids), "deshechas": 0}

    env.svc.review.undo(env.data, "Ana")
    assert (env.data / "revision_humana.csv").read_bytes().startswith(before)                 # el registro solo crece; aqui nadie lo reescribe
    undo, bulk = line(fase="deteccion")["hechos"][:2]
    assert undo["accion"] == "deshacer" and undo["relacionados"][0]["id"] == bulk["id"] and bulk["relacionados"][0]["como"] == "deshecho_en"
    assert bulk["id"] == e["id"] and bulk["deshechos"] == len(ids) and line()["resumen"]["vigentes"] == 0
    assert len(line(deshecho=True)["hechos"]) == 2


def test_one_by_one_decisions_are_not_shown_as_bulk(env, line):  # noqa: F811
    for i in _ids(env)[:2]:
        env.svc.review.decide(env.data, i, "aprobar", "Ana")
    env.svc.review.decide(env.data, _ids(env)[2], "aprobar", "Luis")
    luis, ana = line(fase="deteccion")["hechos"]
    assert (ana["total"], ana["bloque"], luis["total"], luis["quien"]) == (2, False, 1, "Luis")
    assert not line(bloque=True)["hechos"] and [p["nombre"] for p in line()["personas"]][-1] == "crAIX"


def test_what_the_ai_proposed_and_who_decided_are_linked(env, line):  # noqa: F811
    pid = env.op("propose_detection_approval", ids=_ids(env)[:2], justificacion=WHY, agente=AGENT)["id"]
    waiting = line(fase="propuestas")["hechos"][0]
    assert waiting["total"] == 2 and "pendiente" in line("/hecho", id=waiting["id"])["items"][0]["detalle"]
    env.apply(pid)
    asked = line(fase="propuestas")["hechos"]
    made = line(fase="deteccion")["hechos"][0]
    assert made["quien"] == "Ana" and made["propuestas"] == [pid]
    assert [e["quien"] for e in asked] == ["INGA"] and asked[0]["relacionados"][0] == {**asked[0]["relacionados"][0], "id": made["id"], "como": "decidida_en"}
    assert line(buscar=pid)["total"] == 2


def test_filters_reach_every_file_of_a_fact(env, line):  # noqa: F811
    ids = _ids(env)
    env.svc.review.approve_many(env.data, ids, "Ana")
    one = line(archivo=ids[0])["hechos"][0]
    assert one["total"] == len(ids) and one["coinciden"] == 1
    assert line("/hecho", id=one["id"], archivo=ids[0])["total"] == 1
    assert line(camara="CAM1", fase="deteccion")["total"] == 1 and line(camara="OTRA")["total"] == 0
    assert line(persona="ana")["total"] == 1 and line(desde="2999-01-01")["total"] == 0 and line(hasta="2000-01-01")["total"] == 0
    line(fase="inventada", ok=400)
    line("/hecho", id="D999", ok=400)


def test_species_rows_from_older_campaigns_are_grouped_and_superseded(env, line):  # noqa: F811
    cols = ["fecha_hora", "revisor", "camara", "video", "animal", "recorte", "prediccion_modelo", "puntaje_modelo", "nivel_modelo", "decision",
            "etiqueta_final", "nombre_comun", "nombre_cientifico", "nivel_final", "origen", "comentario"]
    row = lambda when, who, n, decision, name, origin="", note="": dict(zip(cols, [when, who, "CAM1", f"v{n}.mp4", 1, f"ROI_{n}.jpg", "Venado", "0.91", "especie",      # noqa: E731
                                                                                   decision, "x", name, "", "especie", origin, note]))
    rows = [row("2026-01-05 10:00:00", "Ana", n, "aceptado", "Venado", "aceptacion_en_bloque") for n in range(5)]
    rows += [row("2026-01-05 11:00:00", "Luis", 0, "corregido", "Puma", "manual"), row("2026-01-05 11:02:00", "Luis", 1, "corregido", "Puma", "manual"),
             row("2026-01-05 11:03:00", "Luis", 2, "reabierto", "")]
    with open(env.data / "revision_especies.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, cols, delimiter=";")
        w.writeheader()
        w.writerows(rows)
    reopened, fixed, bulk = line(fase="especies")["hechos"]
    assert bulk["bloque"] and (bulk["total"], bulk["cambiados"], bulk["deshechos"]) == (5, 2, 1) and bulk["especies"] == {"Venado": 5}
    assert fixed["titulo"] == "Corrigió 2 recortes a Puma" and not fixed["bloque"] and reopened["relacionados"][0]["id"] == bulk["id"]
    it = line("/hecho", id=fixed["id"])["items"][0]
    assert (it["antes"], it["despues"], it["confianza"], it["estado"]) == ("Venado", "Puma", .91, "vigente")
    assert line(buscar="puma")["total"] == 1 and line(persona="Luis", fase="especies")["resumen"]["vigentes"] == 2


def test_the_rest_of_the_history_is_there(env, line):  # noqa: F811
    st = AgentStore(env.data)
    st.log("comportamiento_revisado", "Ana", archivo=_ids(env)[0], estado="confirmado", conductas=["forrajeo"])
    st.log("documento_creado", "IA · m", archivo="archivos/informe.pdf")
    st.log("evento_que_no_existe", "x")
    eco_store.save(env.data, eco_store.load(env.data), "Campaña: nombre actualizado", "Ana")
    t = line()
    kinds = {e["fase"]: e["titulo"] for e in t["hechos"]}
    assert kinds["comportamiento"] == "Confirmó el comportamiento de 1 video" and "informe.pdf" in kinds["documentos"] and kinds["campana"] == "Cambió los datos de la campaña"
    assert any(e["modelo"] == "MegaDetector" and "Buscó animales en 4 archivos" == e["titulo"] for e in t["hechos"]) and sum(h[1] + h[2] + h[3] for h in t["horas"]) == t["total"]


def test_thumbnails_stay_inside_the_campaign(env, line, tmp_path):  # noqa: F811
    for i in _ids(env):                                 # fotos y videos
        img = cv2.imdecode(np.frombuffer(line("/mini", id=i), np.uint8), 1)
        assert max(img.shape[:2]) <= 220
    cv2.imwrite(str(tmp_path / "fuera.jpg"), img)
    line("/mini", id="../fuera.jpg", ok=404)
    line("/mini", id="revision_humana.csv", ok=404)
    other = tmp_path / "ajena"
    other.mkdir()
    for path, q in (("", {}), ("/hecho", {"id": "D1"}), ("/mini", {"id": "a.jpg"})):
        assert env.http.get(URL + path, params={"carpeta": str(other), **q}).status_code in (400, 404)
    assert env.http.get(URL, params={"carpeta": str(env.data)}, headers={"host": "malo.com"}).status_code == 403


def test_inga_answers_who_did_what_with_a_link(env):  # noqa: F811
    env.svc.review.approve_many(env.data, _ids(env), "Ana")
    r = env.op("get_traceability", persona="Ana", solo_en_bloque=True)
    e = r["hechos"][0]
    assert r["resumen"]["en_bloque"] == 4 and e["en_bloque"] and e["enlace"] == f"[Aprobó 4 archivos](craix:trazabilidad/{e['id']})" and "minis" not in e
    assert len(env.op("get_traceability", evento=e["id"])["archivos"]) == 4
    from craix.chat import tools
    assert "get_traceability" in tools.CORE & tools.LATER


def test_a_large_campaign_opens_quickly_and_is_remembered(env):  # noqa: F811
    from craix.review.trace import ReviewEntry
    cols = list(ReviewEntry.__dataclass_fields__)
    with open(env.data / "revision_humana.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(cols)
        for n in range(20000):
            d = dict.fromkeys(cols, "") | {"fecha_hora": f"2026-01-{n // 2000 + 1:02d} 10:00:00", "revisor": "Ana", "camara": "CAM1", "archivo": f"v{n}.mp4", "tipo": "video",
                                            "clasificacion_modelo": "con_animales", "decision": "aprobado", "clasificacion_final": "con_animales", "lote": f"L{n // 2000}",
                                            "ruta_anterior": f"{env.data}/CAM1/Videos_con_animales/v{n}.mp4", "ruta_nueva": f"{env.data}/CAM1/Videos_con_animales/v{n}.mp4"}
            w.writerow(d.values())
    h: Historia = env.svc.history
    t0 = time.perf_counter()
    r = h.timeline(P.Path(env.data), fase="deteccion")
    first, t0 = time.perf_counter() - t0, time.perf_counter()
    h.timeline(P.Path(env.data), fase="deteccion")
    print(f"primera {first:.2f} s, despues {time.perf_counter() - t0:.2f} s")
    assert r["total"] == 10 and r["hechos"][0]["total"] == 2000 and first < 15

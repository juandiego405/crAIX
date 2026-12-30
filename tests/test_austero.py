"""Revision austera, especie nueva, archivos del agente y vista en vivo. Sin GPU ni modelos."""

import csv
import time

from craix.agent import files, mosaics
from craix.agent.store import AgentStore
from craix.species.taxonomy import Taxonomy

from test_agent import AGENT, WHY, env, model_dir  # noqa: F401
from test_species import CIERVO, FAM_PEC, JABALI, PECARI


def item(k, cam="C1", label=PECARI, at="2026-01-01 10:00:00"):
    return {"id": f"{cam}/{k}", "camera": cam, "prediction": {"etiqueta": label}, "timestamp": at}


# ------------------------------------------------------------------ eventos y respuestas
def test_events_group_by_camera_prediction_and_time():
    rows = [item(1), item(2, at="2026-01-01 10:20:00"), item(3, at="2026-01-01 10:45:00"), item(4, at="2026-01-01 11:30:00"),
            item(5, label=JABALI), item(6, cam="C2"), item(7, at=None), item(8, at=None)]
    groups = sorted(sorted(i["id"][-1] for i in g) for g in mosaics.group_events(rows, 30))
    assert groups == [["1", "2", "3"], ["4"], ["5"], ["6"], ["7"], ["8"]]


def test_the_answer_is_compared_by_rank(model_dir):  # noqa: F811
    tax = Taxonomy(model_dir)
    t = lambda x: mosaics.match_taxon(tax, x)      # noqa: E731
    assert t("no existe") is None and t("Tayassuidae").label == FAM_PEC
    assert mosaics.relation(t(PECARI), t(PECARI)) == "igual"
    assert mosaics.relation(t(FAM_PEC), t(PECARI)) == "agente_general"
    assert mosaics.relation(t(PECARI), t(FAM_PEC)) == "agente_preciso"
    assert mosaics.relation(t(CIERVO), t(PECARI)) == "distinto"


def test_species_mosaic_needs_one_image_and_makes_the_proposals(env):  # noqa: F811
    env.to_species()
    plan = env.op("plan_review", fase="especies")
    assert plan["recortes"] == 3 and plan["mosaicos"] == 1 and plan["ahorro_estimado_pct"] > 0
    m = env.op("get_review_mosaic", fase="especies")
    assert m["representan"] == 3 and "pecar" not in str(m["no_mostrados"]).lower()
    detail = env.op("resolve_review_mosaic", ok=False, mosaico=m["mosaico"], respuestas={"1": "unicornio"}, agente=AGENT)
    assert "No reconozco" in detail and env.op("list_review_proposals")["total"] == 0
    n = m["casillas"]
    answers = {str(k): PECARI.split(";")[0] for k in range(1, n + 1)}
    if n > 1:
        answers["1"] = "?"
    r = env.op("resolve_review_mosaic", mosaico=m["mosaico"], respuestas=answers, agente=AGENT)
    assert len(r["mirar_de_cerca"]) == (n > 1) and r["aceptados"] + r["corregidos"] + sum(x["representa"] for x in r["mirar_de_cerca"]) == 3
    assert not r["errores"] and "ya se resolvio" in env.op("resolve_review_mosaic", ok=False, mosaico=m["mosaico"], respuestas={}, agente=AGENT)
    env.apply(r["propuestas"][0])
    assert sum(i["estado"] == "aceptado" for i in env.op("get_species_predictions", ids=env.crops("dos.jpg") + env.crops("uno_de_dos.mp4"))) == r["aceptados"]


def test_what_is_not_a_species_gets_a_second_closer_look(env, monkeypatch):  # noqa: F811
    env.to_species()
    monkeypatch.setattr(mosaics.Mosaics, "_sure", lambda s, i: True)                                      # primera vuelta: claras
    m = env.op("get_review_mosaic", fase="especies")
    every = lambda word, k: {str(i): word for i in range(1, k + 1)}                                    # noqa: E731
    r = env.op("resolve_review_mosaic", mosaico=m["mosaico"], respuestas=every("mammalia", m["casillas"]), agente=AGENT)
    assert r["propuestas"] == [] and len(r["mirar_de_cerca"]) == m["casillas"]                          # «mamifero» no se propone
    assert env.op("plan_review", fase="especies")["segunda_mirada"] == m["casillas"]
    seen = 0
    while (near := env.op("get_review_mosaic", fase="especies"))["mosaico"]:
        assert near["segunda_mirada"] and near["casillas"] <= 4 and set(near["detalle"]["1"]) >= {"speciesnet", "primera_respuesta"}
        k = near["casillas"]
        said = every("mammalia", k) if not seen else every(PECARI, k)
        r = env.op("resolve_review_mosaic", mosaico=near["mosaico"], respuestas=said, rasgos=every("collar claro", k), confianza=every(0.8, k), agente=AGENT)
        assert not r["errores"] and (r["para_la_persona"] > 0 and not r["propuestas"] if not seen else r["propuestas"])
        seen += 1
    assert seen


def test_the_person_can_ask_to_reach_the_species(env):  # noqa: F811
    env.to_species()
    crops = [i["id"] for i in env.svc.species.list_items(env.data)["items"]]
    old = env.op("propose_species_batch", recortes=crops, etiqueta=FAM_PEC, justificacion=WHY, agente=AGENT)
    nxt = env.http.get("/api/agent/siguiente", params={"carpeta": str(env.data)}).json()
    assert nxt["acciones"][0]["hacer"] == "afinar"
    r = env.http.post("/api/agent/persona/afinar", json={"carpeta": str(env.data)}).json()["datos"]
    assert r == {"propuestas": 1, "recortes": len(crops)} and env.op("get_review_proposal", propuesta=old["id"])["estado"] == "rechazada"
    near = env.op("get_review_mosaic", fase="especies")
    assert near["segunda_mirada"] and near["detalle"]["1"]["primera_respuesta"] == "Tayassuidae"
    r = env.op("resolve_review_mosaic", mosaico=near["mosaico"], respuestas={"1": PECARI}, rasgos={"1": "collar claro en el cuello"},
               confianza={"1": 0.7}, agente=AGENT)
    p = env.op("get_review_proposal", propuesta=r["propuestas"][0])
    assert p["datos"]["de_cerca"] and p["confianza"] == 0.7 and "collar claro" in str(p)
    assert env.svc.mosaics.vague(env.data) == []


def test_a_different_opinion_is_never_applied_to_the_event(env, monkeypatch):  # noqa: F811
    env.to_species()
    monkeypatch.setattr(mosaics.Mosaics, "_sure", lambda s, i: True)                                      # primera vuelta: claras
    m = env.op("get_review_mosaic", fase="especies")
    r = env.op("resolve_review_mosaic", mosaico=m["mosaico"], respuestas={str(k): CIERVO for k in range(1, m["casillas"] + 1)}, agente=AGENT)
    assert r["propuestas"] == [] and len(r["mirar_de_cerca"]) == m["casillas"]
    p = env.op("propose_species_batch", mosaico=m["mosaico"], casillas=[1], etiqueta=PECARI, justificacion=WHY, agente=AGENT)
    env.apply(p["id"])
    done = [i for i in env.op("get_species_predictions", ids=p["datos"]["recortes"])]
    assert {i["estado"] for i in done} == {"corregido"}
    env.human("deshacer", propuestas=[p["id"]])
    assert {i["estado"] for i in env.op("get_species_predictions", ids=p["datos"]["recortes"])} == {"pendiente"}


def test_detection_mosaic(env):  # noqa: F811
    env.wait(env.op("start_recheck", agente=AGENT)["id"], "terminado")
    plan = env.op("plan_review", fase="deteccion")
    assert plan["en_mosaico"] == 1 and plan["mirar_de_cerca"] == 0 and plan["contar_individuos"] == 0 and plan["claros"] == 3
    m = env.op("get_review_mosaic", fase="deteccion")
    r = env.op("resolve_review_mosaic", mosaico=m["mosaico"], respuestas={"1": "animal"}, agente=AGENT)
    p = env.op("get_review_proposal", propuesta=r["propuestas"][0])
    assert p["tipo"] == "individuo_faltante" and p["archivo"].endswith("omitido.mp4")


def test_only_doubts_unless_the_person_allows_everything(env):  # noqa: F811
    cfg = env.settings.raw["agente"]
    plan = lambda: env.op("plan_review", fase="deteccion")                                              # noqa: E731
    assert plan()["alcance"] == "solo lo dudoso" and plan()["claros"] == 3 and plan()["vacios_sin_reanalisis"] == 0
    cfg.update(dudas_max=0, cerca_max=1)
    less = plan()
    assert less["en_mosaico"] <= 1 and less["contar_individuos"] == 0 and env.op("plan_review", fase="conteo")["contar_individuos"] == 2        # contar: solo si se pide
    ids = [i["id"] for i in env.op("list_processed_files")["items"] if i["id"].endswith(".mp4")]
    env.op("get_video_contact_sheet", id=ids[0])
    env.op("get_video_contact_sheet", id=ids[0])                                                       # repetir el mismo no cuenta
    assert "Revisión completa" in env.op("get_video_contact_sheet", ok=False, id=ids[1])
    nxt = lambda: env.http.get("/api/agent/siguiente", params={"carpeta": str(env.data)}).json()["acciones"]     # noqa: E731
    warn = [a for a in nxt() if a.get("hacer") == "completa"][0]
    assert "Alto gasto" in warn["titulo"] and any("tokens" in d for d in warn["detalle"])
    on = {"carpeta": str(env.data)}
    assert env.http.post("/api/agent/persona/revision_completa", json=on).json()["datos"] == {"activa": True}
    assert plan()["alcance"] == "completa" and plan()["claros"] == 0 and plan()["fuera_del_tope"] == 0
    env.op("get_video_contact_sheet", id=ids[1])
    env.http.post("/api/agent/persona/revision_completa", json={**on, "modo": "no"})
    assert plan()["alcance"] == "solo lo dudoso"


def test_one_file_per_repeated_spot_and_the_rest_only_if_it_was_false():
    from types import SimpleNamespace as N
    row = lambda k, box, cam="C1": {"id": str(k), "camera": cam, "confidence": 0.9, "category": "con_animales", "animals": [{"bbox": box}]}   # noqa: E731
    spot, other = [0.1, 0.6, 0.1, 0.2], [0.6, 0.1, 0.2, 0.2]
    rows = [row(k, spot) for k in range(5)] + [row(8, other), row(9, spot, "C2")]
    told = lambda word: N(table=lambda n: {"M": {"fase": "deteccion", "resuelto": "x", "respuestas": {"1": word},                      # noqa: E731
                                               "entradas": {"1": {"camara": "C1", "caja": spot}}}} if word else {})
    ids = lambda word: [i["id"] for _, i in mosaics.Mosaics._spots(rows, told(word))]                   # noqa: E731
    assert ids("") == ["0"] and ids("animal") == [] and ids("vacio") == ["0", "1", "2", "3", "4"]


def test_weak_detections_go_before_signals_in_empty_files(env, monkeypatch):  # noqa: F811
    rows = env.svc.review.list_items(env.data)["items"]
    weak = next(i for i in rows if i["id"].endswith("dos.jpg"))
    weak.update(confidence=0.55, count_model=1, animals=weak["animals"][:1], timestamp=None)
    monkeypatch.setattr(env.svc.review, "list_items", lambda f: {"items": rows})
    sheet, _, _ = env.svc.mosaics._detection(env.data, None)
    assert sheet[0]["id"] == weak["id"] and any(i.get("_nuevo") for i in sheet[1:])


def test_rule_only_for_species_a_person_verified(env, monkeypatch):  # noqa: F811
    env.to_species()
    assert "regla" in env.op("propose_rule_acceptance", ok=False, agente=AGENT)
    it = env.svc.species.list_items(env.data)["items"][0]
    tax = env.svc.engine.taxonomy()
    good = {**it, "prediction": tax.taxon(PECARI).as_dict(), "score": 0.95, "animals_in_file": 1, "source": "clasificador"}
    uuid = PECARI.split(";")[0]
    assert env.svc.mosaics.by_rule(good, {uuid})
    assert not env.svc.mosaics.by_rule(good, set())
    for bad in ({"score": 0.85}, {"animals_in_file": 2}, {"source": "geocerca"}, {"prediction": tax.taxon(JABALI).as_dict()}):
        assert not env.svc.mosaics.by_rule({**good, **bad}, {uuid, JABALI.split(";")[0]}), bad


# ------------------------------------------------------------------ especie que no esta en el diccionario
def test_new_species_waits_for_a_person_and_can_be_undone(env, tmp_path):  # noqa: F811
    env.to_species()
    tax = env.svc.engine.taxonomy()
    tax.custom_path = tmp_path / "especies.json"
    crop = env.crops("dos.jpg")[0]
    env.settings.raw["agente"].update(modo="ejecucion", auto_aprobar=["especie_nueva", "especie"])
    new = dict(nombre_comun="Conejo de prueba", clase="Mammalia", orden="Lagomorpha", familia="Leporidae", genero="Sylvilagus", especie="probandus")
    p = env.op("propose_new_species", **new, justificacion=WHY, recortes=[crop], agente=AGENT)
    assert p["critica"] and p["estado"] == "pendiente" and p["datos"]["nombre_cientifico"] == "Sylvilagus probandus"
    assert env.op("search_species_taxonomy", texto="conejo de prueba") in ([], {"items": []}) or not tax.search("conejo de prueba")
    assert "Ya hay una propuesta" in env.op("propose_new_species", ok=False, **new, justificacion=WHY, agente=AGENT)
    env.apply(p["id"])
    assert tax.search("conejo de prueba")
    assert env.op("get_species_predictions", ids=[crop])[0]["estado"] == "corregido"
    env.human("deshacer", propuestas=[p["id"]])
    assert not tax.search("conejo de prueba") and env.op("get_species_predictions", ids=[crop])[0]["estado"] == "pendiente"


# ------------------------------------------------------------------ archivos
def test_edit_makes_a_new_version_and_keeps_the_original(env):  # noqa: F811
    env.to_species()
    name = env.op("export_results")["archivo"]
    before = (env.data / name).read_bytes()
    t = env.op("read_generated_file", archivo=name)
    col = t["columnas"][0]
    assert t["filas"] == 3 and name in {f["archivo"] for f in env.op("list_generated_files")}
    ops = [{"accion": "quitar_filas", "filas": [1]}, {"accion": "agregar_filas", "datos": [{col: "nueva"}]},
           {"accion": "agregar_columna", "columna": "Doble", "valor": "{%s}!" % col}, {"accion": "quitar_columnas", "columnas": [t["columnas"][1]]}]
    a = env.op("edit_generated_file", archivo=name, operaciones=ops, agente=AGENT)
    assert (env.data / name).read_bytes() == before and a["filas"] == 3 and a["archivo"].endswith("_v1.csv")
    r = env.op("read_generated_file", archivo=a["archivo"], columna="Doble", condicion="igual", valor="nueva!")
    assert r["coinciden"] == 1 and t["columnas"][1] not in r["columnas"]
    b = env.op("edit_generated_file", archivo=a["archivo"], operaciones=[], nombre="final.xlsx", agente=AGENT)
    c = env.op("edit_generated_file", archivo=b["archivo"], operaciones=[{"accion": "ordenar", "columna": col}], agente=AGENT)
    assert c["archivo"].endswith("final_v2.xlsx") and env.op("read_generated_file", archivo=c["archivo"])["filas"] == 3
    for bad in ("../estado.json", "video_detections.json", "CAM1", "C:/Windows/win.ini"):
        env.op("read_generated_file", ok=False, archivo=bad)
    assert "No hay una columna" in env.op("edit_generated_file", ok=False, archivo=name, operaciones=[{"accion": "ordenar", "columna": "zz"}], agente=AGENT)
    env.settings.raw["agente"]["modo"] = "consulta"
    env.op("edit_generated_file", ok=False, archivo=name, operaciones=ops, agente=AGENT)


def test_formulas_stay_as_text(env):  # noqa: F811
    from openpyxl import load_workbook
    with open(env.data / "tabla.csv", "w", newline="", encoding="utf-8") as fh:
        csv.writer(fh, delimiter=";").writerows([["a"], ["=1+1"], ["007"], ["12"]])
    out = files.edit(env.data, "tabla.csv", [], "t.xlsx", "x")
    ws = load_workbook(env.data / out["archivo"]).active
    assert [ws.cell(r, 1).value for r in (2, 3, 4)] == ["=1+1", "007", 12] and ws.cell(2, 1).data_type == "s"


# ------------------------------------------------------------------ lo que ve la persona
def test_the_interface_sees_what_the_agent_does(env):  # noqa: F811
    start = env.http.get("/api/actividad").json()
    assert start["eventos"] == [] and start["deteccion"] is None
    env.op("view_media", id=env.fid("dos.jpg"))
    p = env.missing()
    env.apply(p["id"])
    kinds = [e["tipo"] for e in env.http.get("/api/actividad", params={"desde": start["seq"]}).json()["eventos"]]
    assert kinds == ["archivo", "propuesta", "cambio"]


def test_recheck_is_visible_live(env):  # noqa: F811
    slow = env.svc.jobs._detector.detect

    def detect(*a, **k):
        time.sleep(0.03)
        return slow(*a, **k)
    env.svc.jobs._detector.detect = detect
    j = env.op("start_recheck", repetir=True, agente=AGENT)
    seen = None
    for _ in range(200):
        a = env.http.get("/api/actividad").json()["deteccion"]
        job = env.http.get("/api/jobs/current").json()
        if a and a["id"] == j["id"] and job["current_file"] and env.svc.jobs.visible.get_frame()[0]:
            seen = job
            break
        time.sleep(0.02)
    assert seen and seen["status"] == "procesando" and seen["cameras"][0]["name"] == "CAM1"
    assert env.wait(j["id"], "terminado", "error")["estado"] == "terminado"
    assert env.http.get("/api/actividad").json()["deteccion"] is None
    assert len(AgentStore(env.data).table("senales")) == 4


def test_saving_a_setting_keeps_the_file_valid(tmp_path):
    from craix.config import load_settings, save_value
    f = tmp_path / "s.yaml"
    f.write_text('chat:\n  modo:            # vacio (x) | y\n  limite_usd: 2.0     # gasto\n', encoding="utf-8")
    s = load_settings(f)
    for v in ("api", "local"):
        save_value(s, "chat", "modo", v)
        assert load_settings(f).section("chat")["modo"] == v
    save_value(s, "chat", "limite_usd", 3)
    assert load_settings(f).section("chat")["limite_usd"] == 3 and "# vacio" in f.read_text(encoding="utf-8")


def test_no_image_limit_by_default():
    from craix.config import DEFAULTS, load_settings
    assert DEFAULTS["agente"]["max_imagenes"] == 0 and load_settings().section("agente")["max_imagenes"] == 0


def _count_all(env, answers, conf=None):  # noqa: F811
    """Contesta los conteos por archivo; devuelve las hojas vistas y las respuestas."""
    seen, out = [], []
    while (m := env.op("get_review_mosaic", fase="conteo"))["mosaico"]:
        if not m.get("conteo"):
            env.op("resolve_review_mosaic", mosaico=m["mosaico"], respuestas={str(n): "?" for n in range(1, m["casillas"] + 1)}, agente=AGENT)
            continue
        name = m["detalle"]["1"]["id"].split("/")[-1]
        seen.append(name)
        n = answers[name][min(seen.count(name), len(answers[name])) - 1]
        out.append(env.op("resolve_review_mosaic", mosaico=m["mosaico"], respuestas={"1": n}, rasgos={"1": "momento 1: " + n}, agente=AGENT, **({"confianza": {"1": conf}} if conf else {})))
    return seen, out


def test_counting_is_blind_and_one_file_per_image(env):  # noqa: F811
    env.op("resolve_review_mosaic", mosaico=env.op("get_review_mosaic", fase="deteccion")["mosaico"], respuestas={"1": "vacio"}, agente=AGENT)
    assert env.op("get_review_mosaic", fase="deteccion")["mosaico"] is None                                     # si no se pide, no se cuenta
    m = env.op("get_review_mosaic", fase="conteo")
    assert m["conteo"] and m["casillas"] == 1 and set(m["detalle"]["1"]) <= {"id", "momentos"}                  # no se le dice cuantos conto crAIX
    assert "contados" not in str(m) and "individuos a la vez" not in str(m)
    assert "cuantos animales" in env.op("resolve_review_mosaic", ok=False, mosaico=m["mosaico"], respuestas={"1": "tres"}, agente=AGENT)


def test_a_count_that_agrees_blindly_is_accepted_and_a_different_one_is_looked_at_twice(env):  # noqa: F811
    seen, out = _count_all(env, {"dos.jpg": ["2"], "uno_de_dos.mp4": ["2", "3"]})
    assert seen.count("dos.jpg") == 1 and seen.count("uno_de_dos.mp4") == 2                                      # otros momentos antes de proponer
    assert sum(r["coinciden"] for r in out) == 1
    made = [env.op("get_review_proposal", propuesta=p) for r in out for p in r["propuestas"]]
    assert [(p["tipo"], p["datos"]["conteo_propuesto"]) for p in made] == [("conteo", 3)]                       # vale el mayor: es el maximo a la vez
    assert "sin conocer ese número" in made[0]["justificacion"] and "2 y 3" in made[0]["justificacion"]
    assert env.op("get_review_mosaic", fase="conteo")["mosaico"] is None                                        # no se cuenta otra vez


def test_a_second_look_that_agrees_or_cannot_tell(env):  # noqa: F811
    seen, out = _count_all(env, {"dos.jpg": ["?"], "uno_de_dos.mp4": ["?", "1"]})
    assert seen.count("uno_de_dos.mp4") == 2 and sum(r["coinciden"] for r in out) == 1
    assert sum(r["para_la_persona"] for r in out) == 1 and not any(r["propuestas"] for r in out)


def test_counts_that_only_the_ai_accepted_are_counted_again_but_not_a_persons(env):  # noqa: F811
    svc = env.svc
    svc.review.decide(env.data, env.fid("dos.jpg"), "aprobar", "IA · otro modelo", "")
    svc.review.decide(env.data, env.fid("uno_de_dos.mp4"), "aprobar", "Ana", "", count=1)
    assert [i["id"].split("/")[-1] for i in svc.mosaics._groups(env.data, None)] == ["dos.jpg"]
    seen, out = _count_all(env, {"dos.jpg": ["3"]})
    pid = next(p for r in out for p in r["propuestas"])
    env.apply(pid)
    assert next(i for i in svc.review.list_items(env.data)["items"] if i["id"].endswith("dos.jpg"))["count_final"] == 3


def test_a_rejected_count_can_be_looked_at_again(env):  # noqa: F811
    _, out = _count_all(env, {"dos.jpg": ["4"], "uno_de_dos.mp4": ["1"]})
    pid = next(p for r in out for p in r["propuestas"])
    assert env.human("detalle", propuestas=[pid], motivo="son dos")["por_mirar"] == 1
    m = env.op("get_review_mosaic", fase="deteccion", solo_pedido=True)
    assert m["conteo"] and m["detalle"]["1"]["indicacion"] == "son dos"


def test_the_herd_is_counted_in_the_videos_around_it(env, monkeypatch):  # noqa: F811
    real = env.svc.review.list_items(env.data)
    base = next(i for i in real["items"] if i["id"].endswith("uno_de_dos.mp4"))
    row = lambda name, when, n: {**base, "id": f"CAM1/detected_videos/{name}", "timestamp": when, "count_model": n, "animals": base["animals"][:1] * n}   # noqa: E731
    rows = [row("manada.mp4", "2025-05-25T10:58:00", 5), row("cerca.mp4", "2025-05-25T11:10:00", 1), row("lejos.mp4", "2025-05-27T10:58:00", 1),
            {**row("otra.mp4", "2025-05-25T10:59:00", 1), "camera": "CAM9"}]
    monkeypatch.setattr(env.svc.review, "list_items", lambda folder: {**real, "items": rows})
    assert {i["id"].split("/")[-1] for i in env.svc.mosaics._groups(env.data, None)} == {"manada.mp4", "cerca.mp4"}


def test_the_guide_follows_the_cameras_already_processed(env):  # noqa: F811
    import shutil
    (env.data / "CAM2").mkdir()
    shutil.copy(next(env.data.glob("CAM1/detected_images/dos.jpg")), env.data / "CAM2" / "otra.jpg")
    r = env.http.get("/api/agent/siguiente", params={"carpeta": str(env.data)}).json()
    assert "es dudoso" in r["mensaje"] and r["pasos"][1]["estado"] == "actual" and r["pasos"][0]["faltan"] == 1
    assert r["acciones"][-1] == {"texto": "Procesar las otras cámaras (1)", "hacer": "op", "op": "start_detection", "enlace": True}

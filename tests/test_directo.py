"""Revision directa: el recorrido fijo, con una IA de mentira. Comprueba que se le envia y que se hace con lo que contesta."""

import json

import pytest

pytest.importorskip("mcp")
from craix.agent import mosaics  # noqa: E402
from craix.agent.store import AgentStore  # noqa: E402
from craix.chat import direct  # noqa: E402
from craix.chat.providers import Call, Step  # noqa: E402

from test_agent import AGENT, env, model_dir  # noqa: E402,F401
from test_species import CIERVO, PECARI  # noqa: E402

API = "/api/agent/chat/directo"


class AI:
    """Cada instancia es una consulta nueva: guarda lo que recibio y contesta con la funcion dada."""
    asked: list = []

    def __init__(self, answer, tools):
        self.answer, self.tools, self.texts, self.images = answer, tools, [], []

    def user(self, text, images=()):
        self.texts.append(text)
        self.images += images
        if len(self.texts) == 1 and images:
            AI.asked.append(self)

    def step(self, on_text, cancelled):
        text = self.texts[0]
        r = self.answer(self, json.loads(text.split("\nDatos: ")[1]))
        on_text(r if isinstance(r, str) else json.dumps({"casillas": r}))
        return Step(usd=0.01, tokens_in=3000, tokens_out=50)


@pytest.fixture()
def go(env):  # noqa: F811
    def run(answer, ok=True, wait=True, **body):
        AI.asked = []
        env.svc.chat._provider = lambda provider, model, tools, system: AI(answer, tools)
        r = env.http.post(f"{API}/iniciar", json={"carpeta": str(env.data), "proveedor": "claude", "modelo": "m", **body})
        assert (r.status_code == 200) == ok, r.text
        if not ok:
            return r.json()["detail"]
        if wait:
            env.svc.chat.direct.thread.join(60)
            assert not env.svc.chat.direct.running()
        return env.http.get(API, params={"carpeta": str(env.data)}).json()["datos"]["revision"]
    return run


def every(word, **more):
    return lambda ai, d: {n: {"respuesta": word, "confianza": 0.8, "rasgos": "collar claro", **more} for n in d["detalle"]}


def test_doubtful_species_are_looked_at_without_leading_the_answer(env, go):  # noqa: F811
    env.to_species()
    r = go(every(PECARI.split(";")[0]), etapas=["especies"], zona="  Bajo Cauca,  Antioquia ", indicaciones="mire las patas")
    assert r["estado"] == "terminado" and r["propuestas"] and not r["mensaje"], r
    assert len(AI.asked) == r["imagenes"] == 1 and AI.asked[0].tools == [] and len(AI.asked[0].images) == 1     # sin historial ni herramientas
    text = AI.asked[0].texts[0]
    d = json.loads(text.split("\nDatos: ")[1])
    assert d["zona"] == "Bajo Cauca, Antioquia" and "mire las patas" in text and "falla hasta de familia" in text
    assert set(d) == {"zona", "detalle"}                                                                        # sin lista de especies de la region
    assert all(c["speciesnet"] and not {"candidatas", "fecha", "camara"} & set(c) for c in d["detalle"].values())        # ni la hora: el reloj puede estar mal
    p = env.op("get_review_proposal", propuesta=r["propuestas"][0])
    assert p["agente"]["cliente"] == "Revisión directa de crAIX" and p["confianza"] == 0.8 and "collar claro" in str(p) and p["estado"] == "pendiente"
    assert env.http.get(API, params={"carpeta": str(env.data)}).json()["datos"]["zona"] == "Bajo Cauca, Antioquia"


def test_clear_ones_go_first_in_the_big_sheet(env, go, monkeypatch):  # noqa: F811
    env.to_species()
    first = env.crops("dos.jpg")
    monkeypatch.setattr(mosaics, "group_events", lambda items, minutes: [[i] for i in items])
    monkeypatch.setattr(mosaics.Mosaics, "_sure", lambda s, i: i["id"] in first)
    r = go(every(PECARI.split(";")[0]), etapas=["especies"])
    assert r["estado"] == "terminado" and ["buena confianza" in a.texts[0] for a in AI.asked] == [True, False]
    assert all("speciesnet" in c for c in json.loads(AI.asked[0].texts[0].split("\nDatos: ")[1])["detalle"].values())


def test_only_what_differs_in_detections_is_asked(env, go):  # noqa: F811
    def answer(ai, d):
        if "¿Hay un animal?" in ai.texts[0]:
            return {"1": {"respuesta": "animal", "confianza": 0.9}}
        assert "contados" not in ai.texts[0] and "UN solo archivo" in ai.texts[0]
        return {"1": {"rasgos": "momento 1: 2", "respuesta": "2", "confianza": 0.9}}
    r = go(answer, etapas=["deteccion", "conteo"])
    kinds = sorted(env.op("get_review_proposal", propuesta=p)["tipo"] for p in r["propuestas"])
    assert r["estado"] == "terminado" and not r["mensaje"] and r["coinciden"] == 1 and "individuo_faltante" in kinds, r
    items = env.svc.review.list_items(env.data)["items"]
    assert all((i["reviewer"] or "").startswith("IA · ") for i in items if i["status"] != "pendiente")
    assert sum(i["status"] != "pendiente" for i in items) == r["coinciden"]                                     # la diferencia sigue esperando


def test_a_wrong_answer_is_asked_once_more_and_never_guessed(env, go):  # noqa: F811
    env.to_species()
    r = go(lambda ai, d: "No sé" if len(ai.texts) == 1 else every("unicornio")(ai, d), etapas=["especies"])
    assert r["estado"] == "terminado" and not r["propuestas"] and r["para_la_persona"] == 3
    assert [len(a.texts) for a in AI.asked] == [2]                                                              # un solo reintento


def test_what_the_person_rejects_is_not_proposed_again(env, go):  # noqa: F811
    env.to_species()
    keep = [c for c in env.crops("uno_de_dos.mp4")]
    env.svc.species.approve_many(env.data, keep, "Ana")                                                         # queda un solo archivo por decidir
    r = go(every(CIERVO.split(";")[0]), etapas=["especies"])
    pid = r["propuestas"][0]
    crops = env.op("get_review_proposal", propuesta=pid)["datos"]["recortes"]
    env.human("rechazar", propuestas=r["propuestas"])
    assert go(every(CIERVO.split(";")[0]), etapas=["especies"])["imagenes"] == 0                                # no gasta por su cuenta
    out = env.http.post("/api/agent/persona/aprobar_todo", json={"carpeta": str(env.data), "persona": "Ana", "fase": "especies"}).json()["datos"]
    assert out["aprobados"] == 0 and out["quedan"] == len(crops)                                                         # ni se acepta en bloque
    deep = env.http.post("/api/agent/persona/detalle", json={"carpeta": str(env.data), "persona": "Ana", "propuestas": [pid], "motivo": "tiene collar"})
    n = deep.json()["datos"]["por_mirar"]
    assert n >= 1 and env.op("plan_review", fase="especies")["a_fondo"] == n
    r = go(every(CIERVO.split(";")[0]), etapas=["especies"], solo_pedido=True)                                  # insiste: no vale
    assert r["imagenes"] == n and not r["propuestas"] and r["para_la_persona"] == len(crops)
    d = json.loads(AI.asked[0].texts[0].split("\nDatos: ")[1])["detalle"]["1"]
    assert d["la_persona_ya_descarto"] and d["la_persona_dice"] == "tiene collar" and "UN solo caso" in AI.asked[0].texts[0]
    env.http.post("/api/agent/persona/detalle", json={"carpeta": str(env.data), "persona": "Ana", "propuestas": [pid]})
    assert go(every(PECARI.split(";")[0]), etapas=["especies"], solo_pedido=True)["propuestas"]                 # se puede volver a pedir


def test_a_rejected_detection_can_be_looked_at_again(env, go):  # noqa: F811
    p = env.op("propose_individual_count", id=env.fid("uno_de_dos.mp4"), conteo=3, justificacion="Se ven tres animales a la vez.", agente=AGENT)
    r = env.http.post("/api/agent/persona/detalle", json={"carpeta": str(env.data), "persona": "Ana", "propuestas": [p["id"]], "motivo": "son dos"})
    assert r.json()["datos"] == {"por_mirar": 1, "especies": 0, "detecciones": 1}
    r = go(lambda ai, d: {"1": {"respuesta": "2"}}, etapas=["deteccion"], solo_pedido=True)
    assert r["imagenes"] == 2 and "son dos" in AI.asked[0].texts[0] and len(r["propuestas"]) == 1                # no coincide con crAIX: dos miradas


def test_it_can_be_stopped_and_the_limit_is_respected(env, go):  # noqa: F811
    env.to_species()

    def stop(ai, d):
        env.svc.chat.direct.stop()
        return every(PECARI.split(";")[0])(ai, d)
    assert go(stop, etapas=["especies"])["estado"] == "detenido"
    assert "Elija qué revisar" in go(stop, ok=False, etapas=[])
    assert "No existen esas cámaras" in go(stop, ok=False, etapas=["especies"], camaras=["CAM9"])
    assert env.http.post(f"{API}/iniciar", json={"carpeta": str(env.data), "proveedor": "claude"}, headers={"origin": "http://otra.com"}).status_code == 403


def test_the_chat_starts_it_with_one_tool(env, go):  # noqa: F811
    from craix.chat.tools import REPLACED, Toolbox
    env.to_species()
    env.svc.chat._provider = lambda *a: AI(every(PECARI.split(";")[0]), [])
    box = Toolbox(env.svc, str(env.data), "m", core=False, provider="claude")
    assert "start_agent_review" in box.names and not REPLACED & box.names
    assert not box.run(Call("1", "start_agent_review", {"etapas": ["especies"], "camaras": ["CAM1"]})).error
    env.svc.chat.direct.thread.join(60)
    assert env.svc.chat.direct.run["propuestas"] and env.svc.chat.direct.run["camaras"] == ["CAM1"]
    assert box.run(Call("2", "start_agent_review", {"etapas": ["especies"], "camaras": ["otra"]})).error


def test_the_answer_is_read_even_with_text_around():
    r = direct.parse('Claro:\n```json\n{"casillas": {"1": {"respuesta": "Puma concolor", "confianza": "0,9"}, "2": "vacio"}}\n```', 3)
    assert [r[k]["respuesta"] for k in "123"] == ["Puma concolor", "vacio", "?"] and r["1"]["confianza"] is None
    for bad in ("nada", '{"casillas": {}}', '{"x": 1'):
        with pytest.raises(mosaics.AgentError):
            direct.parse(bad, 2)


def test_same_event_and_store_keep_working(env):  # noqa: F811
    env.to_species()
    listed = {i["id"]: i for i in env.svc.species.list_items(env.data)["items"]}
    a, b = env.crops("dos.jpg")[:2]
    env.svc.species.approve_many(env.data, [b], "Ana")
    listed = {i["id"]: i for i in env.svc.species.list_items(env.data)["items"]}
    told = env.svc.mosaics.clues(env.data, listed[a], listed, True)
    assert sum(told["la_persona_confirmo_en_este_evento"].values()) >= 1 and AgentStore(env.data).table("descartadas") == {}


def test_the_zone_can_be_saved_from_the_terminal_and_the_job_knows_its_cameras(env):  # noqa: F811
    assert env.op("set_campaign_zone", zona=" Nechí ")["zona"] == "Nechí" == env.svc.mosaics.zone(env.data)
    import threading
    gate = threading.Event()
    env.svc.jobs.detector = lambda: gate.wait(20) and None                     # el modelo aun carga
    extra = env.data / "CAM9"
    extra.mkdir()
    (extra / "a.jpg").write_bytes(next(p for p in env.data.rglob("*.jpg")).read_bytes())
    job = env.svc.jobs.start(str(env.data), ["CAM9"])
    assert [c["name"] for c in job.to_dict()["cameras"]] == ["CAM9"]
    gate.set()
    env.svc.jobs._thread.join(20)


def test_requests_without_tools_do_not_mention_them(monkeypatch):
    from craix.chat import chatgpt, providers
    fixed = providers.ClaudeProvider("claude-opus-5-6", "s", [], key="x").fixed
    assert not {"tools", "context_management", "cache_control"} & set(fixed) and "context-management-2025-06-27" not in fixed["betas"]
    sent = {}

    class Account:
        def token(self):
            return "t"

    def stream(method, url, json=None, **kw):
        sent.update(json)
        raise RuntimeError("hasta aqui")
    monkeypatch.setattr(chatgpt._http(), "stream", stream)
    ai = chatgpt.ChatGPTProvider("m", "s", [], Account())
    ai.user("hola", [("image/jpeg", "AA==")])
    with pytest.raises(RuntimeError):
        ai.step(lambda t: None, lambda: False)
    assert "tools" not in sent and sent["input"]


# ------------------------------------------------------------------ lo que coincide no es una propuesta
def test_what_agrees_is_accepted_and_never_asked(env, go):  # noqa: F811
    env.to_species()
    pred = {i["id"]: i["prediction"]["etiqueta"] for i in env.svc.species.list_items(env.data)["items"]}
    assert len(set(pred.values())) == 1
    label = next(iter(pred.values())).split(";")[0]
    r = go(every(label), etapas=["especies"])
    assert r["coinciden"] == 3 and r["propuestas"] == [] and r["para_la_persona"] == 0, r
    items = env.svc.species.list_items(env.data)["items"]
    assert {i["status"] for i in items} == {"aceptado"} and all(i["reviewer"].startswith("IA · ") for i in items)    # nunca parece una persona
    assert env.svc.props._verified_uuids(env.data) == set()
    done = env.http.get("/api/agent/bandeja", params={"carpeta": str(env.data)})
    p = next(p for p in AgentStore(env.data).proposals().values() if (p["validacion"] or {}).get("medio") == "coincidencia")
    assert p["estado"] == "aplicada" and p["validacion"]["humana"] is False and done is not None
    env.human("deshacer", propuestas=[p["id"]])                                                  # la persona no esta de acuerdo
    assert "pendiente" in {i["status"] for i in env.svc.species.list_items(env.data)["items"]}
    assert go(every(label), etapas=["especies"])["imagenes"] == 0                                # y no se vuelve a aceptar solo


def test_threatened_unsure_or_switched_off_still_goes_to_the_person(env, go, monkeypatch):  # noqa: F811
    env.to_species()
    label = env.svc.species.list_items(env.data)["items"][0]["prediction"]["etiqueta"].split(";")[0]
    monkeypatch.setattr(type(env.svc.props), "alone", lambda s, f, c: True)
    r = go(every(label), etapas=["especies"])
    assert r["coinciden"] == 0 and len(r["propuestas"]) == 1
    assert {i["status"] for i in env.svc.species.list_items(env.data)["items"]} == {"pendiente"}


def test_an_unsure_agreement_is_not_a_proposal(env, go):  # noqa: F811
    env.to_species()
    label = env.svc.species.list_items(env.data)["items"][0]["prediction"]["etiqueta"].split(";")[0]
    r = go(every(label, confianza=0.4), etapas=["especies"])
    assert r["coinciden"] == 0 and r["propuestas"] == [] and r["para_la_persona"] == 3 and r["imagenes"] == 1, r     # queda sin verificar
    assert {i["status"] for i in env.svc.species.list_items(env.data)["items"]} == {"pendiente"}


def test_only_the_genus_of_what_crAIX_said_is_not_a_proposal(env, go, monkeypatch):  # noqa: F811
    env.to_species()
    label = env.svc.species.list_items(env.data)["items"][0]["prediction"]["etiqueta"].split(";")[0]
    monkeypatch.setattr(mosaics, "relation", lambda agent, model: "agente_general")                          # crAIX: fuliginosa; la IA: Dasyprocta
    r = go(every(label), etapas=["especies"])
    assert r["coinciden"] == 0 and r["propuestas"] == [] and r["para_la_persona"] == 3, r
    assert {i["status"] for i in env.svc.species.list_items(env.data)["items"]} == {"pendiente"}               # nadie confirmo la especie


def test_old_match_cards_are_withdrawn_except_the_threatened(env, monkeypatch):  # noqa: F811
    env.to_species()
    ids = [i["id"] for i in env.svc.species.list_items(env.data)["items"]]
    why = "Mirado de cerca en M-0014, con la escena y otros momentos. Coincide con SpeciesNet. Lomo arqueado."
    old = env.svc.props.accept_species(env.data, AGENT, ids[:1], why, 0.88, True)
    own = env.svc.props.accept_species(env.data, AGENT, ids[1:2], "La persona me pidio aceptarla.")
    monkeypatch.setattr(type(env.svc.props), "alone", lambda s, f, c: True)
    assert env.svc.mosaics.settle(env.data) == 0
    monkeypatch.setattr(type(env.svc.props), "alone", lambda s, f, c: False)
    assert env.svc.mosaics.settle(env.data) == 1 and env.svc.mosaics.settle(env.data) == 0
    state = {k: p["estado"] for k, p in AgentStore(env.data).proposals().items()}
    assert state[old["id"]] == "retirada" and state[own["id"]] == "pendiente"
    assert env.svc.mosaics.plan(env.data, "especies")["recortes"] == len(ids) - 2                              # tampoco gasta otra mirada


def test_not_an_animal_seen_while_naming_the_species_is_proposed(env, go):  # noqa: F811
    env.to_species()
    r = go(every("vacio"), etapas=["especies"])
    kinds = [env.op("get_review_proposal", propuesta=p) for p in r["propuestas"]]
    assert {k["tipo"] for k in kinds} <= {"falso_positivo", "no_es_animal"} and kinds and r["coinciden"] == 0
    for k in kinds:
        assert env.apply(k["id"])                                                                # y al aprobarla el archivo pasa a «sin animales»
    for k in reversed(kinds):
        env.human("deshacer", propuestas=[k["id"]])


def test_an_animal_crAIX_missed_is_recovered(env, monkeypatch):  # noqa: F811
    st = AgentStore(env.data)
    empty = next(i for i in env.svc.review.list_items(env.data)["items"] if i["category"] == mosaics.WITHOUT and i["kind"] == "video")
    entry = lambda: {"1": {"ids": [empty["id"]], "camara": empty["camera"], "visto": empty["id"], "cuadro": 1, "recuadro": None, "caja": None}}  # noqa: E731
    say = lambda mid: env.svc.mosaics._resolve_look(env.data, mid, entry(), {"1": "1"}, AGENT)                                               # noqa: E731
    monkeypatch.setattr(env.svc.ev, "detect_animals", lambda *a, **k: [])
    r = say("M-8001")
    assert r["propuestas"] == [] and r["para_la_persona"] == 1                                    # no aparece donde: no se pierde
    env.human("aprobar_todo", fase="deteccion")
    left = {i["id"]: i["status"] for i in env.svc.review.list_items(env.data)["items"]}
    assert left[empty["id"]] == "pendiente"                                                       # ni se aprueba en bloque como vacio
    monkeypatch.setattr(env.svc.ev, "detect_animals", lambda *a, **k: [{"conf": 0.08, "bbox": [0.3, 0.3, 0.2, 0.2]}])
    st.update_table("revisados", {f"deteccion|{empty['id']}": None})
    r = say("M-8002")
    p = env.op("get_review_proposal", propuesta=r["propuestas"][0])
    assert p["tipo"] == "individuo_faltante" and p["estado"] == "pendiente" and not r["errores"]


def test_old_agreements_stop_waiting_for_the_person(env):  # noqa: F811
    ids = [i["id"] for i in env.svc.review.list_items(env.data)["items"]][:2]
    old = env.svc.props.approve_detections(env.data, AGENT, ids[:1], "La IA miro de cerca estos archivos y coincide con el conteo de crAIX (M-0002).")
    own = env.svc.props.approve_detections(env.data, AGENT, ids[1:], "Los abrí de a uno y me parecen bien.")
    assert env.svc.mosaics.settle(env.data) == 1 and env.svc.mosaics.settle(env.data) == 0
    state = {k: p["estado"] for k, p in AgentStore(env.data).proposals().items()}
    assert state[old["id"]] == "aplicada" and state[own["id"]] == "pendiente"


def test_saving_waits_when_someone_is_reading_the_file(tmp_path):
    import threading
    from craix.storage import detections_json
    f = tmp_path / "video_detections.json"
    detections_json.save(f, [])
    reader = open(f, encoding="utf-8")                                            # como OneDrive o el antivirus
    threading.Timer(0.3, reader.close).start()
    detections_json.save(f, [{"a": 1}])
    assert detections_json.load(f) == [{"a": 1}]


# ------------------------------------------------------------------ lo que hacia fallar las especies
def test_a_country_by_name_does_not_turn_everything_into_animal(env):  # noqa: F811
    from craix.species.taxonomy import country_code
    assert [country_code(x) for x in ("Colombia", "COLOMBIA", "co", "col", "Perú", "peru")] == ["COL"] * 4 + ["PER"] * 2
    ids = [i["id"] for i in env.svc.review.list_items(env.data)["items"]]
    env.svc.review.approve_many(env.data, ids, "Ana")
    assert "No reconozco el país" in env.op("start_species_classification", ok=False, pais="Macondo", agente=AGENT)
    j = env.op("start_species_classification", pais="Colombia", agente=AGENT)
    assert env.wait(j["id"], "terminado", "error")["estado"] == "terminado"
    items = env.svc.species.list_items(env.data)["items"]
    assert {i["country"] for i in items} == {"COL"}
    good = {i["id"]: i["prediction"]["etiqueta"] for i in items}
    seen = f"especies|{items[0]['id']}"                                                          # una campaña hecha con el error
    from craix.storage import detections_json
    from craix.review.service import ReviewService

    def spoil(records):
        for r in records:
            for a in ReviewService.animals_of(r):
                a["identificacion"]["modelo"] |= {"pais": "COLOMBIA", "etiqueta": "1f689929-883d-4dae-958c-3d57ab5b6c16;;;;;;animal", "puntaje": None}
    detections_json.update(env.data / "video_detections.json", spoil)
    AgentStore(env.data).update_table("revisados", {seen: {"fecha": "x"}})
    st = env.http.post("/api/species/status", json={"data_folder": str(env.data)})
    assert st.status_code == 200
    assert {i["id"]: i["prediction"]["etiqueta"] for i in env.svc.species.list_items(env.data)["items"]} == good
    assert not AgentStore(env.data).table("revisados")[seen] and env.svc.mosaics.repair(env.data) == 0


def test_a_blank_crop_is_never_taken_for_the_animal_beside_it(env, go, monkeypatch):  # noqa: F811
    env.to_species()
    leaf = env.crops("dos.jpg")[1]
    monkeypatch.setattr(mosaics.Mosaics, "_blank", staticmethod(lambda i: i["id"] == leaf))
    groups = env.svc.mosaics._species(env.data, None)
    assert [leaf] in [[i["id"] for i in g] for g in groups[1]] and all(leaf not in e["ids"] for e in groups[2])

    def answer(ai, d):
        return {n: {"rasgos": "x", "respuesta": "vacio" if "buena confianza" in ai.texts[0] else PECARI.split(";")[0], "confianza": 0.9} for n in d["detalle"]}
    r = go(answer, etapas=["especies"])
    made = [env.op("get_review_proposal", propuesta=p) for p in r["propuestas"]]
    gone = [p for p in made if p["tipo"] == "no_es_animal"]
    assert len(gone) == 1 and gone[0]["datos"]["recorte"] == leaf
    env.apply(gone[0]["id"])
    assert leaf not in {i["id"] for i in env.svc.species.list_items(env.data)["items"]}
    env.human("deshacer", propuestas=[gone[0]["id"]])
    assert leaf in {i["id"] for i in env.svc.species.list_items(env.data)["items"]}


def test_the_screen_is_told_what_changed_and_where(env, go):  # noqa: F811
    env.to_species()
    seq = env.svc.activity.seq
    r = go(every(CIERVO.split(";")[0]), etapas=["especies"])
    rows = env.svc.activity.since(seq)
    sheet = next(e for e in rows if e["tipo"] == "mosaico")
    assert sheet["fase"] == "especies" and sheet["ids"]
    seq = env.svc.activity.seq
    p = env.op("get_review_proposal", propuesta=r["propuestas"][0])
    env.apply(p["id"])
    e = next(e for e in env.svc.activity.since(seq) if e["tipo"] == "cambio")
    assert set(e["ids"]) == set(p["datos"]["recortes"]) and e["persona"] and e["fase"] == "especies" and e["nombre"]


def test_the_agent_uses_the_country_and_threshold_on_screen(env):  # noqa: F811
    from craix.chat.tools import Toolbox
    box = Toolbox(env.svc, str(env.data), "m", core=False, provider="claude")
    for t in box.specs:
        if t["name"].startswith("start_"):
            assert not {"pais", "umbral"} & set(t["schema"]["properties"]), t["name"]
    assert env.http.post("/api/species/preferencias", json={"country": "Macondo", "threshold": 0.4}).status_code == 400


def test_a_plan_can_end_with_the_ai_leaving_suggestions(env, monkeypatch):  # noqa: F811
    """«…identifique las especies y luego revise para yo aprobar»: la revision corre sola, pero no aprueba."""
    from types import SimpleNamespace
    chat = env.svc.chat
    ask = lambda ok=True, **d: env.op("run_app_action", ok, accion="programar_proceso", datos=d, agente=AGENT)                    # noqa: E731
    env.op("set_campaign_zone", zona="Bajo Cauca")
    assert "último paso" in ask(ok=False, pasos=["ia_especies", "aprobar_especies"])                       # con Claude Code no se sabe cuando termina
    steps = ["aprobar_deteccion", "especies", "ia_especies"]
    said = []
    monkeypatch.setattr(chat.terminal, "say", lambda text, *a: said.append(text))
    monkeypatch.setitem(chat.open_convs, "x", SimpleNamespace(id="x", running=True, folder=str(env.data), provider="claude", model="m", thread=None))
    AI.asked = []
    chat._provider = lambda provider, model, tools, system: AI(every("?"), tools)
    p = ask(pasos=steps)
    chat.open_convs.pop("x")
    env.apply(p["id"])
    j = env.wait(env.op("get_job_status")[-1]["id"], "terminado", "error")
    assert j["estado"] == "terminado" and AI.asked and not said, j
    assert all(i["status"] == "pendiente" for i in env.svc.species.list_items(env.data)["items"])
    env.apply(ask(pasos=["ia_especies"])["id"])                                                            # plan de Claude: se escribe en su conversacion
    assert env.wait(env.op("get_job_status")[-1]["id"], "terminado", "error")["estado"] == "terminado"
    assert len(said) == 1 and "especies por confirmar" in said[0] and "No inicie nada más" in said[0]

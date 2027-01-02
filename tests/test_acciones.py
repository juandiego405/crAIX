"""El agente puede hacer lo que la persona hace con los botones: catalogo de acciones, ubicaciones, deshacer y consumo de tokens."""

import json

import pytest

pytest.importorskip("mcp")
from craix.agent.acciones import ACTIONS, ASK, INTERNAL  # noqa: E402
from craix.agent.policy import HIDDEN  # noqa: E402
from craix.chat import consumo  # noqa: E402
from craix.chat.providers import Call, Step  # noqa: E402
from craix.chat.tools import Toolbox, files_of, proposals_of  # noqa: E402
from craix.ecology import store  # noqa: E402
from test_agent import AGENT, env, model_dir  # noqa: E402,F401

PLACE = {"camara": "1", "lat": "7.59973", "lon": "-74.80764", "sitio": "Parque Principal"}


def act(env, accion, ok=True, **datos):  # noqa: F811
    return env.op("run_app_action", ok, accion=accion, datos=datos, agente=AGENT)


def rows(env):  # noqa: F811
    return {c["camara"]: c for c in env.svc.eco._camera_rows(store.load(env.data), [])}


def test_locations_are_proposed_saved_and_undone(env):  # noqa: F811
    p = env.op("set_camera_locations", ubicaciones=[PLACE], agente=AGENT)
    assert p["tipo"] == "accion" and p["estado"] == "pendiente" and p["titulo"] == "Guardar la ubicación de 1 cámara"
    assert p["campana"] == env.data.name and env.data.name in p["para_aprobar"] and "http" not in p["para_aprobar"]
    assert not store.path_of(env.data).exists() or rows(env)["CAM1"]["lat"] is None                      # nada cambia sin la persona
    card = env.http.get("/api/agent/bandeja", params={"carpeta": str(env.data)}).json()["claras"][0]
    assert card["datos"]["resumen"] == [["CAM1", "Parque Principal · 7.59973, -74.80764"]]               # ella si ve la coordenada
    env.apply(p["id"])
    got = rows(env)["CAM1"]
    assert (round(got["lat"], 5), round(got["lon"], 5), got["localidad"]) == (7.59973, -74.80764, "Parque Principal")
    assert store.load(env.data)["historial"][-1]["autor"] == "Ana"
    env.human("deshacer", propuestas=[p["id"]])
    assert rows(env)["CAM1"]["lat"] is None


def test_saved_coordinates_never_go_back_to_the_model(env):  # noqa: F811
    p = env.op("set_camera_locations", ubicaciones=[PLACE], agente=AGENT)
    env.apply(p["id"])
    said = [p, env.op("get_review_proposal", propuesta=p["id"]), env.op("list_review_proposals"), act(env, "ver_datos_campana"), act(env, "ver_historial"),
            env.op("list_generated_files")]
    made = act(env, "plantilla_ubicaciones", sistema="4326")
    said.append(env.op("read_generated_file", archivo=made["archivo"]))
    assert "59973" not in json.dumps(said) and "80764" not in json.dumps(said)
    assert act(env, "ver_datos_campana")["camaras"][0]["ubicacion"] == "ubicada"
    t = env.data / "tabla.csv"
    t.write_text("camara;decimalLatitude\nCAM1;7.59973\n", encoding="utf-8")
    assert env.op("read_generated_file", archivo="tabla.csv")["datos"][0]["decimalLatitude"] == HIDDEN


def test_bad_locations_are_explained_before_asking_the_person(env):  # noqa: F811
    for bad, why in (({**PLACE, "camara": "99"}, "CAM1"), ({**PLACE, "lat": "95"}, "CAM1"), ({"camara": "1"}, "ningun dato")):
        assert why in env.op("set_camera_locations", ok=False, ubicaciones=[bad], agente=AGENT)
    assert not env.op("list_review_proposals")["items"]


def test_undo_keeps_what_was_edited_elsewhere_and_refuses_to_overwrite(env):  # noqa: F811
    p = act(env, "editar_campana", nombre="Prueba del agente")
    q = act(env, "editar_campana", descripcion="Otra cosa")
    for x in (p, q):
        env.apply(x["id"])
    env.human("deshacer", propuestas=[p["id"]])
    pr = store.load(env.data)["proyecto"]
    assert pr["descripcion"] == "Otra cosa" and pr["nombre"] != "Prueba del agente"
    env.svc.eco.save_entity(env.data, "proyecto", {"descripcion": "Escrito a mano"}, "Ana")
    assert "cambió después" in env.human("deshacer", ok=False, propuestas=[q["id"]])
    assert store.load(env.data)["proyecto"]["descripcion"] == "Escrito a mano"


def test_installation_site_failure_and_rule(env):  # noqa: F811
    env.apply(env.op("set_camera_locations", ubicaciones=[PLACE], agente=AGENT)["id"])
    assert "Fecha" in act(env, "editar_instalacion", ok=False, camara="1", instalacion="ayer")
    for name, d in (("editar_instalacion", dict(camara="1", instalacion="2025-05-01 08:00", retiro="2025-06-01 08:00")), ("editar_camara", dict(camara="CAM1", serie="X-9")),
                    ("editar_sitio", dict(camara="1", notas="Junto al río")), ("registrar_falla", dict(camara="1", inicio="2025-05-10 00:00", fin="2025-05-12 00:00", nota="sin pila")),
                    ("cambiar_regla_analisis", dict(regla="episodio", valores={"umbral_min": 45}))):
        p = act(env, name, **d)
        assert p["estado"] == "pendiente", p
        env.apply(p["id"])
    data = store.load(env.data)
    assert data["despliegues"][0]["instalacion"].startswith("2025-05-01") and data["equipos"][0]["serie"] == "X-9" and data["estaciones"][0]["notas"] == "Junto al río"
    assert data["fallas"][0]["nota"] == "sin pila" and data["politicas"]["episodio"]["umbral_min"] == 45
    assert p["critica"] and p["datos"]["resumen"][1:] == [["umbral_min", "30 → 45"]]
    gone = act(env, "borrar_dato", tipo="falla", id=data["fallas"][0]["id"])
    env.apply(gone["id"])
    assert not store.load(env.data)["fallas"]
    env.human("deshacer", propuestas=[gone["id"]])
    assert store.load(env.data)["fallas"][0]["nota"] == "sin pila"


def test_thresholds_change_only_with_the_person_and_come_back(env):  # noqa: F811
    p = act(env, "cambiar_sensibilidad", confidence_threshold=0.3)
    before = env.settings.section("detector")["confidence_threshold"]
    assert p["critica"] and env.settings.section("detector")["confidence_threshold"] == before
    env.apply(p["id"])
    assert env.settings.section("detector")["confidence_threshold"] == 0.3
    env.human("deshacer", propuestas=[p["id"]])
    assert env.settings.section("detector")["confidence_threshold"] == before
    env.to_species()
    q = act(env, "cambiar_pais_o_umbral", umbral=0.4)
    env.apply(q["id"])
    assert env.settings.section("species")["threshold"] == 0.4 and env.settings.section("species")["country"] == "COL"
    env.human("deshacer", propuestas=[q["id"]])
    assert env.settings.section("species")["threshold"] == 0.65


def test_harmless_actions_happen_at_once(env):  # noqa: F811
    assert act(env, "mostrar_pantalla", pantalla="analitica")["hecho"]
    assert any(e["tipo"] == "ver" and e["vista"] == "viewEco" for e in env.svc.activity.since(0))
    made = act(env, "plantilla_ubicaciones")
    assert (env.data / made["archivo"]).is_file()
    assert env.http.get("/api/agent/archivo", params={"carpeta": str(env.data), "nombre": made["archivo"]}).status_code == 200
    act(env, "iniciar_tiempo", persona="Ana", actividad="revision")
    act(env, "terminar_tiempo")
    assert "Solo se abren" in act(env, "abrir_carpeta", ok=False, carpeta="../..")
    env.to_species()
    env.svc.species.approve_many(env.data, [i["id"] for i in env.svc.species.list_items(env.data)["items"]], "Ana")
    for name in ("exportar_timelapse", "crear_reporte_analitica", "crear_informe_ahorro"):
        assert act(env, name)["hecho"], name
    assert act(env, "crear_reporte_analitica")["archivo"].endswith(".html")


def test_undo_and_redo_of_the_person(env):  # noqa: F811
    env.svc.review.approve_many(env.data, [env.fid("dos.jpg")], "Ana")
    left = lambda: sum(i["status"] == "pendiente" for i in env.svc.review.list_items(env.data)["items"])       # noqa: E731
    n = left()
    p = act(env, "deshacer_ultima_decision")
    env.apply(p["id"])
    assert left() == n + 1
    env.human("deshacer", propuestas=[p["id"]])
    assert left() == n


def test_every_action_exists_in_the_interface_and_is_validated(env):  # noqa: F811
    paths = {r.path for r in env.app.routes if hasattr(r, "path")}
    for name, a in ACTIONS.items():
        assert a.run or a.path in paths, name
        assert name in INTERNAL or (a.does and (a.level != ASK or a.title)), name
        if a.level == ASK and not a.run:
            env.svc.actions._route(a.path, "POST")
    assert "No existe" in act(env, "ubicaciones", ok=False)                                                     # las internas no se piden
    assert "no recibe" in act(env, "editar_camara", ok=False, camara="1", clave="x") and "Falta" in act(env, "editar_camara", ok=False)
    listed = env.op("list_app_actions")
    assert not INTERNAL & {a["accion"] for a in listed["acciones"]} and "claves" in listed["solo_la_persona"]
    assert {a["accion"] for a in env.op("list_app_actions", buscar="falla de una camara")["acciones"]} >= {"registrar_falla"}


def test_only_the_person_approves_and_consult_mode_changes_nothing(env):  # noqa: F811
    p = act(env, "editar_campana", nombre="Otra")
    assert env.svc.props.get(env.data, p["id"])["estado"] == "pendiente"
    env.svc.policy.set_mode("consulta")
    for name, d in (("editar_campana", {"nombre": "X"}), ("mostrar_pantalla", {"pantalla": "revisar"})):
        assert "modo" in act(env, name, ok=False, **d)
    assert act(env, "ver_datos_campana")["camaras"]


def test_approve_all_files_does_not_drag_campaign_changes(env):  # noqa: F811
    p = act(env, "editar_campana", nombre="Otra")
    env.human("aprobar_todo", fase="deteccion")
    assert env.svc.props.get(env.data, p["id"])["estado"] == "pendiente"


def test_the_chat_has_them_also_in_old_conversations(env):  # noqa: F811
    box = Toolbox(env.svc, str(env.data), "m", core=False)
    old = [t for t in box.specs if t["name"] not in ("set_camera_locations", "list_app_actions", "run_app_action")]
    again = Toolbox(env.svc, str(env.data), "m", core=False, specs=old)
    assert again.specs[:len(old)] == old and again.names == box.names
    r = again.run(Call("1", "set_camera_locations", {"ubicaciones": [PLACE]}))
    assert not r.error and len(proposals_of(r)) == 1, r.text
    f = again.run(Call("2", "run_app_action", {"accion": "plantilla_ubicaciones"}))
    assert files_of(f) and files_of(f)[0].endswith(".xlsx")
    told = env.svc.chat._told("sistema de antes")
    assert "list_app_actions" in told and "create_report" in told and env.svc.chat._told(told) == told      # una sola vez


def test_locations_from_an_attached_table(env, tmp_path):  # noqa: F811
    from craix.agent import files
    t = tmp_path / "ubicaciones.csv"
    t.write_text("Cámara;Latitud;Longitud;Sitio\nCAM1;7.6;-74.8;Finca\nOTRA;7.1;-74.1;Otra\n", encoding="utf-8")
    a = files.attach(env.data, t, "ruta")
    p = env.op("set_camera_locations", adjunto=a["id"], agente=AGENT)
    env.apply(p["id"])
    assert rows(env)["CAM1"]["lat"] == pytest.approx(7.6)


def test_tokens_are_counted_by_model():
    consumo.add("chatgpt", "gpt-6.2-sol", Step(tokens_in=1000, tokens_out=50, tokens_cached=600))
    consumo.add("chatgpt", "gpt-6.2-sol", Step(tokens_in=2000, tokens_out=50))
    consumo.add("claude", "otro", Step(tokens_in=10, tokens_out=1, usd=0.5))
    today = consumo.summary()["hoy"]
    assert today[0] == {"proveedor": "chatgpt", "modelo": "gpt-6.2-sol", "entrada": 3000, "cache": 600, "salida": 100, "consultas": 2, "usd": 0}
    assert today[1]["usd"] == 0.5
    consumo.FILE.write_text("dañado", encoding="utf-8")
    assert consumo.summary()["hoy"] == []


def test_inga_changes_the_language(env, monkeypatch):  # noqa: F811
    from craix import idioma
    monkeypatch.setattr(idioma, "_file", lambda f=env.data / "_idioma.json": f)
    out = act(env, "cambiar_idioma", idioma="inglés")
    assert "English" in json.dumps(out, ensure_ascii=False) and idioma.current() == "en"
    assert env.svc.activity.since(0)[-1]["tipo"] == "idioma" and env.svc.activity.since(0)[-1]["idioma"] == "en"
    assert env.http.get("/api/idioma").json()["idioma"] == "en" and 'CRAIX_IDIOMA={"codigo": "en"' in env.http.get("/api/idioma.js").text
    assert "Getting started" in env.http.get("/static/ayuda_articulos.md").text or env.http.get("/static/ayuda_articulos.md").status_code == 200
    assert act(env, "cambiar_idioma", ok=False, idioma="klingon")
    assert env.http.post("/api/idioma", json={"idioma": "es"}).json()["idioma"] == "es"
    assert env.http.post("/api/idioma", json={"idioma": "xx"}).status_code == 400

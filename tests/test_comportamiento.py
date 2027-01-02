"""«Analizar comportamiento»: solo especies confirmadas por una persona, todo es sugerencia, y el motor local o la nube son de mentira."""

import json
import threading
import time
from pathlib import Path

import pytest

pytest.importorskip("mcp")
pytest.importorskip("anthropic")
from craix.chat.providers import ProviderError, Step  # noqa: E402
from craix.comportamiento import analisis as A  # noqa: E402
from craix.comportamiento import nombres
from craix.comportamiento import motor as M  # noqa: E402

from test_agent import env, model_dir  # noqa: E402,F401
from test_chat import vault  # noqa: E402,F401
from test_species import CIERVO  # noqa: E402

API = "/api/comportamiento"


def said(**yes):
    return json.dumps({"que_se_ve": "Camina con el hocico en el suelo.", **{k: "no" for k in A.ASK}, **yes, "prueba": "hocico en las hojas"})


def web(env, path, ok=True, **body):  # noqa: F811
    r = env.http.post(f"{API}/{path}", json={"carpeta": str(env.data), **body}) if path in ("iniciar", "detener", "decidir", "eliminar", "deshacer", "rehacer", "descargar") else \
        env.http.get(f"{API}/{path}", params={"carpeta": str(env.data)})
    assert (r.status_code == 200) == ok, r.text
    return r.json()["datos"] if ok else r.json()["detail"]


def finish(env):  # noqa: F811
    env.svc.behavior.thread.join(30)
    assert not env.svc.behavior.running()
    return web(env, "avance")["corrida"]


@pytest.fixture()
def ready(env, monkeypatch):  # noqa: F811
    """Campaña identificada, con el video confirmado por Ana, y un motor local que contesta al instante."""
    for i in env.svc.review.list_items(env.data)["items"]:
        env.svc.review.decide(env.data, i["id"], "aprobar", "Ana")
    env.svc.stage3.start(env.data, ["CAM1"], "COL", 0.5)
    env.svc.stage3._thread.join(60)
    b = env.svc.behavior
    env.asked = []
    monkeypatch.setattr(b.files, "ready", lambda: True)
    monkeypatch.setattr(b, "account", lambda: {"listo": False, "plan": ""})          # nunca se consulta el Claude Code de este equipo
    monkeypatch.setattr(b.engine, "alive", lambda: True)

    def ask(text, images, schema, halt=lambda: False):
        env.asked.append((text, images))
        return env.answer(), 900
    env.answer = lambda: said(cabeza_al_suelo="si", lleva_algo_en_la_boca="si")
    monkeypatch.setattr(b.engine, "ask", ask)
    return env


def confirm(env, name="uno_de_dos.mp4", who="Ana"):  # noqa: F811
    for c in env.crops(name):
        env.svc.species.decide(env.data, c, "aceptar", who, None, "")


def test_only_species_confirmed_by_a_person_are_analyzed(ready):
    o = web(ready, "opciones")
    assert o["pendientes"] == [] and o["sin_confirmar"] == 1 and o["fotos"] == 1
    assert "confirmada por una persona" in web(ready, "iniciar", ok=False, opcion="local")
    confirm(ready, who="IA · modelo")
    assert web(ready, "opciones")["pendientes"] == []                   # lo que acepto la IA no basta
    confirm(ready)
    assert web(ready, "opciones")["pendientes"] == [ready.fid("uno_de_dos.mp4")]


def test_local_run_suggests_and_the_person_decides(ready):
    confirm(ready)
    vid = ready.fid("uno_de_dos.mp4")
    web(ready, "iniciar", opcion="local")
    run = finish(ready)
    assert (run["estado"], run["hechos"], run["importantes"], run["tokens"], run["usd"]) == ("terminado", 1, 1, 0, 0)
    text, images = ready.asked[0]
    assert "ya está confirmada" in text and 2 <= len(images) <= A.FRAMES + 1
    r = web(ready, "resultados")["videos"][vid]
    assert r["estado"] == "sugerido" and r["conductas"][0] == "lleva_algo_en_la_boca" and "firma" not in r
    assert web(ready, "opciones")["pendientes"] == []                   # no se vuelve a pagar por lo mismo

    assert "nombre" in web(ready, "decidir", ok=False, id=vid, persona="")
    assert "nombre" in web(ready, "decidir", ok=False, id=vid, persona="IA · x")
    fixed = web(ready, "decidir", id=vid, persona="Ana", conductas=["cabeza_al_suelo", "inventada"])
    assert (fixed["estado"], fixed["conductas"], fixed["persona"]) == ("corregido", ["cabeza_al_suelo"], "Ana")
    assert web(ready, "decidir", id=vid, persona="Ana", conductas=fixed["sugeridas"])["estado"] == "confirmado"

    csv = ready.http.get(f"{API}/tabla.csv", params={"carpeta": str(ready.data)}).content.decode("utf-8-sig")
    assert csv.count("\r\n") == 2 and "uno_de_dos.mp4" in csv and "confirmado" in csv
    b = ready.op("get_behavior_results")
    assert b["total"] == 1 and "Busca en el suelo" in b["videos"][0]["conductas"]


def test_the_person_corrects_the_text_or_deletes_the_analysis(ready):
    confirm(ready)
    vid = ready.fid("uno_de_dos.mp4")
    web(ready, "iniciar", opcion="local")
    finish(ready)
    first = web(ready, "resultados")["videos"][vid]
    fixed = web(ready, "decidir", id=vid, persona="Ana", conductas=[], descripcion="  Está\nquieto. ")
    assert (fixed["estado"], fixed["conductas"], fixed["que_se_ve"], fixed["descripcion_ia"]) == ("corregido", [], "Está quieto.", first["que_se_ve"])
    back = web(ready, "decidir", id=vid, persona="Ana", conductas=first["conductas"], descripcion=first["que_se_ve"])
    assert back["estado"] == "confirmado"

    assert "nombre" in web(ready, "eliminar", ok=False, id=vid, persona="IA · x")
    web(ready, "eliminar", id=vid, persona="Ana")
    assert web(ready, "resultados")["videos"] == {} and web(ready, "opciones")["pendientes"] == [vid]
    assert "todavía no tiene" in web(ready, "eliminar", ok=False, id=vid, persona="Ana")
    from craix.agent.store import AgentStore
    last = AgentStore(ready.data).history()[-1]
    assert (last["evento"], last["quien"], last["analisis"]["que_se_ve"]) == ("comportamiento_eliminado", "Ana", first["que_se_ve"])


def test_undo_and_redo_of_a_persons_decisions(ready):
    confirm(ready)
    vid = ready.fid("uno_de_dos.mp4")
    web(ready, "iniciar", opcion="local")
    finish(ready)
    now = lambda: web(ready, "resultados")["videos"].get(vid)                                                          # noqa: E731
    first = now()
    fixed = web(ready, "decidir", id=vid, persona="Ana", conductas=["corre"])
    web(ready, "eliminar", id=vid, persona="Ana")
    assert "nada que deshacer" in web(ready, "deshacer", ok=False, persona="Luis")                # cada quien deshace lo suyo
    assert web(ready, "deshacer", persona="Ana")["video"] == fixed == now()
    assert web(ready, "deshacer", persona="Ana")["video"] == first == now()
    assert "nada que deshacer" in web(ready, "deshacer", ok=False, persona="Ana")
    web(ready, "rehacer", persona="Ana")
    assert now() == fixed
    assert web(ready, "rehacer", persona="Ana")["video"] is None and now() is None
    web(ready, "deshacer", persona="Ana")
    web(ready, "decidir", id=vid, persona="Luis", conductas=["vuela"])
    assert "cambió después" in web(ready, "deshacer", ok=False, persona="Ana") and now()["conductas"] == ["vuela"]


def test_an_outdated_tab_does_not_replace_a_behavior(ready):
    confirm(ready)
    web(ready, "iniciar", opcion="local")
    finish(ready)
    vid = ready.fid("uno_de_dos.mp4")
    first = web(ready, "resultados")["videos"][vid]
    web(ready, "decidir", id=vid, persona="Ana", conductas=["vuela"], seen=first["version"])
    for path in ("decidir", "eliminar"):
        r = ready.http.post(f"/api/comportamiento/{path}", json={"carpeta": str(ready.data), "id": vid, "persona": "Luis", "conductas": [], "seen": first["version"]})
        assert r.status_code == 409 and r.json()["conflicto"]["cambios"][0]["quien"] == "Ana"
        assert web(ready, "resultados")["videos"][vid]["conductas"] == ["vuela"]
    web(ready, "decidir", id=vid, persona="Luis", conductas=[], seen=r.json()["conflicto"]["version"])


def test_a_changed_species_asks_for_a_new_analysis(ready):
    confirm(ready)
    web(ready, "iniciar", opcion="local")
    finish(ready)
    assert web(ready, "opciones")["pendientes"] == []
    for c in ready.crops("uno_de_dos.mp4"):
        ready.svc.species.decide(ready.data, c, "corregir", "Ana", CIERVO, "")
    assert web(ready, "opciones")["pendientes"] == [ready.fid("uno_de_dos.mp4")]


def test_a_bad_answer_skips_that_video_and_says_so(ready):
    confirm(ready)
    ready.answer = lambda: "no sé"
    web(ready, "iniciar", opcion="local")
    run = finish(ready)
    assert run["estado"] == "terminado" and run["omitidos"] == 1 and "no se pudieron" in run["mensaje"]
    assert web(ready, "resultados")["videos"] == {}


def test_processing_goes_first_and_stop_keeps_what_is_done(ready, monkeypatch):
    confirm(ready)
    b, busy = ready.svc.behavior, threading.Event()
    monkeypatch.setattr(b, "processing", busy.is_set)
    real = b._videos
    monkeypatch.setattr(b, "_videos", lambda folder: ((lambda r: ([r[0][0], {**r[0][0], "id": r[0][0]["id"]}], *r[1:]))(real(folder))))
    answer = ready.answer

    def once():
        busy.set()                                                      # empieza un procesamiento despues del primer video
        return answer()
    ready.answer = once
    web(ready, "iniciar", opcion="local")
    for _ in range(200):
        if (web(ready, "avance")["corrida"]["titulo"] or "").startswith("En pausa"):
            break
        time.sleep(0.02)
    assert ready.svc.busy() and web(ready, "avance")["corrida"]["hechos"] == 1
    web(ready, "detener")
    run = finish(ready)
    assert run["estado"] == "detenido" and len(web(ready, "resultados")["videos"]) == 1
    assert "procesando" in web(ready, "iniciar", ok=False, opcion="local")


class Cloud:
    def __init__(self, *texts, usd=0.01):
        self.texts, self.usd, self.said = list(texts), usd, []

    def user(self, text, images=()):
        self.said.append((text, list(images)))

    def step(self, on_text, cancelled):
        t = self.texts.pop(0)
        if isinstance(t, Exception):
            raise t
        on_text(t)
        return Step(usd=self.usd, tokens_in=7000, tokens_out=400)


def test_cloud_repeats_a_bad_answer_once_and_counts_what_it_costs(ready, vault):  # noqa: F811
    vault["claude"] = "x"
    confirm(ready)
    ai = Cloud("perdón", said(come_o_bebe="si"))
    ready.svc.chat._provider = lambda *a: ai
    web(ready, "iniciar", opcion="claude", modelo="claude-opus-5-6")
    run = finish(ready)
    assert run["estado"] == "terminado", run
    assert run["hechos"] == 1 and run["tokens"] == 14800 and run["usd"] == 0.02 and len(ai.said) == 2 and ai.said[0][1][0][0] == "image/jpeg"


def test_cloud_error_reaches_the_person(ready, vault):  # noqa: F811
    vault["claude"] = "x"
    confirm(ready)
    ready.svc.chat._provider = lambda *a: Cloud(ProviderError("Clave no válida."), ProviderError("Clave no válida."))
    ready.svc.behavior.halt.wait = lambda s: False
    web(ready, "iniciar", opcion="claude", modelo="claude-opus-5-6")
    assert finish(ready)["mensaje"] == "Clave no válida."


def test_without_a_key_nothing_starts_and_other_pages_cannot_ask(ready):
    confirm(ready)
    for ai in ("claude", "chatgpt"):
        assert "Primero conecte" in web(ready, "iniciar", ok=False, opcion=ai)
    assert ready.http.post(f"{API}/iniciar", json={"carpeta": str(ready.data), "opcion": "local"}, headers={"Origin": "http://otra.com"}).status_code == 403


# ------------------------------------------------------------------ archivos y movimiento
def test_download_resumes_and_a_damaged_file_is_deleted(tmp_path, monkeypatch):
    import hashlib
    import io
    data = b"modelo" * 1000
    asked = []

    class Reply(io.BytesIO):
        def __init__(self, body, status):
            super().__init__(body)
            self.status, self.headers = status, {"Content-Length": str(len(body))}

    def open_(req, timeout=0):
        have = int((req.get_header("Range") or "bytes=0-")[6:-1])
        asked.append(have)
        return Reply(data[have:], 206 if have else 200)
    monkeypatch.setattr(M, "ROOT", tmp_path)
    monkeypatch.setattr(M._NET, "open", open_)
    monkeypatch.setattr(M, "SPARE", 0)
    (tmp_path / "a.gguf.parte").write_bytes(data[:2500])
    f = M.Files()
    f._get("a.gguf", "http://x/a", len(data), hashlib.sha256(data).hexdigest())
    assert asked == [2500] and (tmp_path / "a.gguf").read_bytes() == data and f._good("a.gguf", hashlib.sha256(data).hexdigest())
    with pytest.raises(M.EngineError, match="dañado"):
        f._get("b.gguf", "http://x/b", len(data), "0" * 64)
    assert not list(tmp_path.glob("b.gguf*"))


def test_movement_is_measured_by_craix_not_by_the_ai():
    still = [[n, 0.4, 0.4, 0.2, 0.2, 0.9] for n in range(0, 100, 5)]
    walk = [[n, 0.1 + n * 0.006, 0.4, 0.2, 0.2, 0.9] for n in range(0, 100, 5)]
    f = lambda t: {"animals": [{"id": "a", "trajectory": t, "species": None, "confidence": 0.9}], "fps": 20, "count": 1}             # noqa: E731
    data = json.loads(said(cambia_de_lugar="si"))
    assert "cambia_de_lugar" not in A.result(f(still), data)["conductas"] and "cambia_de_lugar" in A.result(f(walk), json.loads(said()))["conductas"]
    assert A.choose(f(walk), 100) == sorted(set(A.choose(f(walk), 100))) and len(A.choose(f(walk), 100)) == A.FRAMES


def test_a_changed_engine_is_extracted_again(monkeypatch, tmp_path):
    import zipfile
    monkeypatch.setattr(M, "ROOT", tmp_path)
    with zipfile.ZipFile(tmp_path / M.FILES[0][0], "w") as z:
        z.writestr("llama-server.exe", b"bueno")
        z.writestr("ggml.dll", b"tambien")
    f = M.Files()
    assert not f.intact()
    f.unpack()
    out = f.server().parent
    assert f.intact()
    for change in (lambda: (out / "ggml.dll").write_bytes(b"cambiad"), lambda: (out / "extra.dll").write_bytes(b"x"), lambda: (out / "ggml.dll").unlink()):
        change()
        assert not f.intact()
        f.unpack()
        assert f.intact() and sorted(p.name for p in out.iterdir()) == ["ggml.dll", "llama-server.exe"] and (out / "ggml.dll").read_bytes() == b"tambien"


def test_the_model_on_the_card_needs_little_ram(monkeypatch):
    """Con 1,6 GB libres y sitio en la tarjeta tiene que arrancar; sin tarjeta, o con ella llena, siguen haciendo falta 5."""
    class Ready:
        ready = staticmethod(lambda: True)
        unpack = staticmethod(lambda: None)
    monkeypatch.setattr(M, "free_ram", lambda: 1.6)
    monkeypatch.setattr(M, "card_free", lambda: 6.0)
    assert M.limits() == (M.CARD_START, M.CARD_STOP) and M.CARD_START < 1.6
    for card in (0.0, 3.0):
        monkeypatch.setattr(M, "card_free", lambda card=card: card)
        assert M.limits() == (M.RAM_START, M.RAM_STOP)
        with pytest.raises(M.EngineError, match="1,6 GB; hacen falta 5\\)"):
            M.Engine(Ready()).start()


# ------------------------------------------------------------------ con el plan de Claude
@pytest.fixture()
def plan(ready, monkeypatch):
    from types import SimpleNamespace
    term = SimpleNamespace(alive=False, session="", sent=[], stopped=0, status=lambda: {})

    def open_(mode, folder, text="", apart=False):
        term.alive, term.session = True, f"s{len(term.sent)}"
        term.sent.append(text)
        return {"sesion": term.session, "enviado": True}
    term.open, term.interrupt = open_, lambda: setattr(term, "stopped", term.stopped + 1)
    monkeypatch.setattr(ready.svc.chat, "terminal", term)
    monkeypatch.setattr(ready.svc.behavior, "account", lambda: {"listo": True, "plan": "max"})
    confirm(ready)
    ready.term = term
    return ready


def test_the_plan_starts_alone_and_saves_suggestions(plan):
    o = next(x for x in web(plan, "opciones")["opciones"] if x["id"] == "claude_plan")
    assert o["listo"] and o["plan"] == "max" and o["video"]["s"] > 0
    web(plan, "iniciar", opcion="claude_plan")
    assert "revisor-comportamiento 1 veces" in plan.term.sent[0] and plan.svc.behavior.running()
    got = plan.op("get_behavior_videos")
    assert list(got["videos"]) == ["V1"] and "cabeza_al_suelo" in got["como"]
    assert plan.op("get_behavior_videos")["videos"] == {}      # otro agente no recibe el mismo
    assert "no existen" in plan.op("save_behavior", ok=False, respuestas={"V1": {"que_se_ve": "Camina.", "si": ["baila"]}})
    assert "no están reservados" in plan.op("save_behavior", ok=False, respuestas={"V9": {"que_se_ve": "Camina."}})
    assert "terminado" in plan.op("save_behavior", respuestas={"V1": {"que_se_ve": "El venado huele el suelo.", "si": ["cabeza_al_suelo"]}})["nota"]
    run = web(plan, "avance")
    assert run["corrida"]["estado"] == "terminado" and run["corrida"]["hechos"] == 1 and not run["corriendo"]
    (r,) = web(plan, "resultados")["videos"].values()
    assert r["estado"] == "sugerido" and r["proveedor"] == "claude_plan" and "cabeza_al_suelo" in r["conductas"]


def test_the_plan_does_not_close_a_conversation_without_asking(plan):
    plan.term.alive, plan.term.session = True, "de la persona"
    assert "CONVERSACION_ABIERTA" in web(plan, "iniciar", ok=False, opcion="claude_plan")
    assert not plan.term.sent and not plan.svc.behavior.running()
    web(plan, "iniciar", opcion="claude_plan", cerrar=True)
    assert len(plan.term.sent) == 1
    web(plan, "detener")
    assert plan.term.stopped == 1 and web(plan, "avance")["corrida"]["estado"] == "detenido"
    assert plan.op("get_behavior_videos")["videos"] == {}
    web(plan, "iniciar", opcion="claude_plan")                                       # la que abrio el analisis si se reemplaza sola


def test_the_plan_notices_when_claude_closes_or_goes_quiet(plan, monkeypatch):
    from craix.comportamiento import servicio
    b, at = plan.svc.behavior, [1000.0]
    monkeypatch.setattr(servicio.time, "monotonic", lambda: at[0])
    web(plan, "iniciar", opcion="claude_plan")
    at[0] += 80
    assert "aún no empieza" in web(plan, "avance")["corrida"]["titulo"]
    plan.op("get_behavior_videos")
    at[0] += servicio.LEASE_S + 1
    assert list(plan.op("get_behavior_videos")["videos"]) == ["V2"]                    # el agente anterior fallo: vuelve a repartirse
    at[0] += servicio.QUIET_S + 1
    assert web(plan, "avance")["corrida"]["estado"] == "error" and not b.running()
    web(plan, "iniciar", opcion="claude_plan")
    at[0] += 11
    plan.term.alive = False
    assert web(plan, "avance")["corrida"]["estado"] == "detenido"


def test_the_plan_needs_an_account(plan, monkeypatch):
    monkeypatch.setattr(plan.svc.behavior, "account", lambda: {"listo": False, "plan": ""})
    assert "conecte su cuenta" in web(plan, "iniciar", ok=False, opcion="claude_plan") and not plan.term.sent


# ------------------------------------------------------------------ analisis detallado del agente
def deep(env, ok=True, **more):  # noqa: F811
    return env.op("propose_behavior", ok=ok, **{"id": env.fid("uno_de_dos.mp4"), "que_se_ve": "El venado olfatea el suelo.", "si": ["cabeza_al_suelo"],
                                                "detalle": "0–2 s:  entra\n\n3 s: olfatea (dudoso)", **more})


def test_the_agents_detailed_analysis_waits_in_the_card_for_the_person(ready):
    vid = ready.fid("uno_de_dos.mp4")
    assert "especie verificada" in deep(ready, ok=False)
    confirm(ready, who="IA · modelo")                                   # la pantalla dice «Verificado»: el analisis que pide la persona se guarda
    assert deep(ready)["guardado"] == vid and web(ready, "opciones")["pendientes"] == []
    confirm(ready)
    assert "no existen" in deep(ready, ok=False, si=["baila"]) and "300" in deep(ready, ok=False, que_se_ve="x" * 301)
    assert "2000" in deep(ready, ok=False, detalle="x" * 2001) and "Falta" in deep(ready, ok=False, que_se_ve=" ")
    assert "aprueba" in deep(ready)["nota"]
    r = web(ready, "resultados")["videos"][vid]
    assert (r["estado"], r["proveedor"], r["detalle"]) == ("sugerido", "agente", "0–2 s: entra\n3 s: olfatea (dudoso)")
    assert "cabeza_al_suelo" in r["conductas"] and web(ready, "opciones")["pendientes"] == []
    assert [e["id"] for e in ready.svc.activity.since(0) if e["tipo"] == "comportamiento"] == [vid, vid]
    fixed = web(ready, "decidir", id=vid, persona="Ana", detalle="3 s: come")
    assert (fixed["estado"], fixed["detalle"], fixed["que_se_ve"]) == ("corregido", "3 s: come", r["que_se_ve"])
    assert web(ready, "decidir", id=vid, persona="Ana", detalle=r["detalle"])["estado"] == "confirmado"
    assert ready.op("get_behavior_results")["videos"][0]["detalle"] == r["detalle"]
    assert "olfatea (dudoso)" in ready.http.get(f"{API}/tabla.csv", params={"carpeta": str(ready.data)}).content.decode("utf-8-sig")


def test_a_detailed_analysis_replaces_a_suggestion_but_never_a_persons_decision(ready):
    confirm(ready)
    vid = ready.fid("uno_de_dos.mp4")
    web(ready, "iniciar", opcion="local")
    finish(ready)
    deep(ready)
    now = lambda: web(ready, "resultados")["videos"][vid]                                                              # noqa: E731
    assert now()["proveedor"] == "agente" and "nueva" not in now()
    from craix.agent.store import AgentStore
    assert AgentStore(ready.data).history()[-1]["reemplaza"]["proveedor"] == "local"
    mine = web(ready, "decidir", id=vid, persona="Ana", conductas=["corre"], descripcion="Corre.")
    deep(ready)
    both = now()
    assert (both["que_se_ve"], both["estado"], both["nueva"]["que_se_ve"]) == ("Corre.", "corregido", "El venado olfatea el suelo.")
    old_tab = ready.http.post(f"{API}/elegir", json={"carpeta": str(ready.data), "id": vid, "persona": "Ana", "usar": True, "seen": mine["version"]})
    assert old_tab.status_code == 409 and now() == both
    choose = lambda use: ready.http.post(f"{API}/elegir", json={"carpeta": str(ready.data), "id": vid, "persona": "Ana", "usar": use, "seen": now()["version"]})   # noqa: E731
    assert choose(False).json()["datos"] == mine == now()
    assert web(ready, "deshacer", persona="Ana")["video"] == both
    used = choose(True).json()["datos"]
    assert (used["estado"], used["persona"], used["que_se_ve"], "nueva" in used) == ("confirmado", "Ana", "El venado olfatea el suelo.", False)
    assert choose(True).status_code == 400
    assert web(ready, "deshacer", persona="Ana")["video"] == both


def test_one_video_from_its_card_never_replaces_what_a_person_reviewed(ready):
    vid = ready.fid("uno_de_dos.mp4")
    one = lambda ok=True: web(ready, "iniciar", ok=ok, opcion="local", video=vid)                                     # noqa: E731
    now = lambda: web(ready, "resultados")["videos"][vid]                                                             # noqa: E731
    assert "especie verificada" in one(ok=False)
    confirm(ready, who="IA · modelo")                                   # basta que diga «Verificado»
    one()
    run = finish(ready)
    assert (run["estado"], run["total"], run["video"]) == ("terminado", 1, vid) and now()["estado"] == "sugerido"
    one()                                                               # otra vez: reemplaza la sugerencia
    finish(ready)
    assert "nueva" not in now()
    mine = web(ready, "decidir", id=vid, persona="Ana", conductas=["corre"], descripcion="Corre.")
    one()
    finish(ready)
    assert (now()["que_se_ve"], now()["estado"], now()["nueva"]["proveedor"]) == ("Corre.", "corregido", "local")
    assert "por elegir" in one(ok=False)
    r = ready.http.post(f"{API}/elegir", json={"carpeta": str(ready.data), "id": vid, "persona": "Ana", "usar": False, "seen": now()["version"]})
    assert r.json()["datos"] == mine == now()
    web(ready, "eliminar", id=vid, persona="Ana")
    deep(ready)
    assert "de INGA por confirmar" in one(ok=False) and now()["proveedor"] == "agente"


def test_the_bar_of_one_video_moves_and_only_the_end_is_full(ready, monkeypatch):
    b, clock = ready.svc.behavior, [1000.0]
    monkeypatch.setattr("craix.comportamiento.servicio.time.monotonic", lambda: clock[0])
    run, seen = {"id": "r", "video": "v", "estado": "en_curso", "titulo": "Abriendo el análisis", "hechos": 0, "omitidos": 0, "total": 1}, []
    for title, waits in (("Abriendo el análisis", (0, 5, 20, 300)), ("Mirando los videos", (0, 2, 5, 600))):
        run["titulo"] = title
        for w in waits:
            clock[0] += w
            seen.append(b._share(run))
    assert seen[0] == 0 and seen == sorted(seen) and len(set(seen)) >= 7 and seen[-2] < 0.99
    assert b._share({**run, "estado": "terminado"}) == 1 and b._share({"hechos": 3, "omitidos": 1, "total": 8}) == 0.5


def test_the_models_that_come_with_the_program_need_no_download(monkeypatch, tmp_path):
    import hashlib
    import zipfile
    name = M.FILES[0][0]
    with zipfile.ZipFile(tmp_path / name, "w") as z:
        z.writestr("llama-server.exe", b"bueno")
    (tmp_path / "m.gguf").write_bytes(b"modelo")
    sha = lambda p: hashlib.sha256((tmp_path / p).read_bytes()).hexdigest()                                                         # noqa: E731
    monkeypatch.setattr(M, "ROOT", tmp_path)
    monkeypatch.setattr(M._NET, "open", lambda *a, **k: pytest.fail("no debe usar internet"))

    def settle(f):
        f.state()
        f._thread.join(10)
        return f.state()
    monkeypatch.setattr(M, "FILES", ((name, "", 0, sha(name)), ("m.gguf", "", 6, sha("m.gguf"))))
    assert settle(M.Files())["listo"]
    (tmp_path / "comprobados.json").unlink()
    (tmp_path / "m.gguf").write_bytes("dañad".encode())
    monkeypatch.setattr(M, "FILES", ((name, "", 0, sha(name)), ("m.gguf", "", len("dañad".encode()), "0" * 64)))
    s = settle(M.Files())
    assert not s["listo"] and "dañado" in s["error"] and not s["bajando"] and (tmp_path / "m.gguf").exists()                       # avisa una vez, no repite ni borra


def test_the_installer_leaves_the_model_ready(monkeypatch, tmp_path, capsys):
    import hashlib
    import io
    import zipfile
    from craix.comportamiento import __main__ as installer
    zipped = io.BytesIO()
    with zipfile.ZipFile(zipped, "w") as z:
        z.writestr("llama-server.exe", b"bueno")
    web = {"http://x/motor.zip": zipped.getvalue(), "http://x/m.gguf": b"modelo"}

    class Reply(io.BytesIO):
        status, headers = 200, {}
    monkeypatch.setattr(M, "ROOT", tmp_path / "comportamiento")
    monkeypatch.setattr(M, "SPARE", 0)
    monkeypatch.setattr(M, "FILES", tuple((u.rsplit("/", 1)[1], u, 0, hashlib.sha256(b).hexdigest()) for u, b in web.items()))
    monkeypatch.setattr(installer.sys, "platform", "win32")
    monkeypatch.setattr(M._NET, "open", lambda *a, **k: (_ for _ in ()).throw(M.urllib.error.HTTPError("http://x", 503, "", {}, None)))
    assert installer.main(.01) == 1 and "no quedó instalado" in capsys.readouterr().out                     # sin internet: avisa y sigue
    monkeypatch.setattr(M._NET, "open", lambda req, timeout=0: Reply(web[req.full_url]))
    assert installer.main(.01) == 0 and M.Files().ready()
    monkeypatch.setattr(M._NET, "open", lambda *a, **k: pytest.fail("ya estaba"))
    assert installer.main(.01) == 0
    bat = (Path(__file__).resolve().parents[1] / "instalar.bat").read_text(encoding="utf-8")
    assert "-m craix.comportamiento" in bat and bat.index("crear_acceso_directo") < bat.index("-m craix.comportamiento")


# ---------------------------------------------------------------- el nombre, la direccion y el idioma los pone crAIX
def taxon(name, sci, level="especie", group="mammalia"):
    return {"nombre_comun": name, "nombre_cientifico": sci, "nivel": level, "clase": group, "etiqueta": sci}


@pytest.mark.parametrize("name, sci, level, group, shown", [
    ("Agutí Centroamericano", "Dasyprocta punctata", "especie", "mammalia", "El agutí centroamericano"),
    ("Zarigüeya Común", "Didelphis marsupialis", "especie", "mammalia", "La zarigüeya común"),
    ("Marmosa de Robinson", "Marmosa robinsoni", "especie", "mammalia", "La marmosa de Robinson"),
    ("Puma", "Puma concolor", "especie", "mammalia", "El puma"), ("Perdiz Roja", "Alectoris rufa", "especie", "aves", "La perdiz roja"),
    ("Especie de Penelope", "Penelope", "genero", "aves", "El ave (Penelope)"), ("Ave", "Aves", "clase", "aves", "El ave")])
def test_the_subject_is_the_confirmed_species(name, sci, level, group, shown):
    assert nombres.subject(taxon(name, sci, level, group)) == shown


def test_the_subject_in_other_languages(monkeypatch):
    names = {"en": "Ocelot", "pt": "Jaguatirica", "fr": "Ocelot"}
    monkeypatch.setattr(nombres.idioma, "species", lambda lang: {"Ocelote": names[lang]})
    t = taxon("Ocelote", "Leopardus pardalis")
    assert [nombres.subject(t, x) for x in names] == ["The ocelot", "A jaguatirica", "L'ocelot"]
    assert nombres.subject(taxon("Otro", "Felis rara"), "fr") == "Le mammifère (Felis rara)"


def test_the_side_comes_from_the_measured_path():
    path = lambda *xs: [[n, x, 0.5, 0.1, 0.1, 0.9] for n, x in enumerate(xs)]                                            # noqa: E731
    assert nombres.side(path(0.8, 0.6, 0.5, 0.3, 0.1)) == "Va hacia la izquierda."
    assert nombres.side(path(0.1, 0.3, 0.5, 0.6, 0.8), "en") == "It moves to the right."
    assert nombres.side(path(0.1, 0.5, 0.8, 0.5, 0.15)) == "" == nombres.side(path(0.5, 0.51, 0.5, 0.52, 0.5))        # va y vuelve, o no se mueve
    for said, left in (("El agutí camina hacia la derecha del encuadre.", "El agutí camina."), ("The agouti walks to the left.", "The agouti walks."),
                       ("El agutí camina de derecha a izquierda, despacio.", "El agutí camina, despacio.")):
        assert nombres.TOLD.sub("", said) == left


def test_what_the_small_model_invents_is_not_suggested(ready):
    f = next(f for f in ready.svc.species.summary(ready.data)["files"] if f["kind"] == "video")
    f = {**f, "count": 1, "animals": [{**f["animals"][0], "trajectory": [[n * 10, 0.8 - n * 0.1, 0.5, 0.1, 0.1, 0.9] for n in range(8)]}], "fps": 10}
    said = {"que_se_ve": "El venado camina hacia la derecha.", "crias": "si", "varios_animales": "si", "corre": "si"}
    r = A.result(f, said, "es", "local")
    assert r["que_se_ve"] == "El venado camina. Va hacia la izquierda." and r["conductas"] == ["corre", "cambia_de_lugar"]
    assert {"crias", "varios_animales"} <= set(A.result(f, said, "es", "claude")["conductas"])                            # una IA grande si puede ver una cria sin contar
    assert A.result(f, said, "es", "agente")["que_se_ve"] == said["que_se_ve"]
    assert "jaguarundi" not in (A.question(f) + A.how()).lower() and A.subject(f) in A.question(f)
    assert A.schema(f)["properties"]["que_se_ve"]["pattern"].startswith("^" + A.subject(f).split(" (")[0])


def test_the_analysis_is_written_in_the_language_of_the_screen(ready, monkeypatch):
    vid, lang = ready.fid("uno_de_dos.mp4"), ["es"]
    monkeypatch.setattr("craix.comportamiento.servicio.idioma.current", lambda: lang[0])
    confirm(ready)
    web(ready, "iniciar", opcion="local")
    finish(ready)
    assert web(ready, "opciones")["pendientes"] == [] and "inglés" not in ready.asked[-1][0]
    lang[0] = "en"                                       # lo que nadie ha confirmado se puede volver a mirar en el otro idioma
    assert web(ready, "opciones")["pendientes"] == [vid]
    web(ready, "iniciar", opcion="local")
    finish(ready)
    assert "en inglés" in ready.asked[-1][0] and "«The " in ready.asked[-1][0]
    r = web(ready, "resultados")["videos"][vid]
    assert r["idioma"] == "en" and web(ready, "opciones")["pendientes"] == []
    web(ready, "decidir", id=vid, persona="Ana")
    lang[0] = "fr"                                       # lo confirmado por una persona no se vuelve a pedir
    assert web(ready, "opciones")["pendientes"] == []


def test_behaviors_are_decided_from_the_chat_together_or_one_by_one(ready):
    vid, deal = ready.fid("uno_de_dos.mp4"), ready.svc.behavior
    wait = lambda: ready.http.get("/api/agent/pendientes", params={"carpeta": str(ready.data)}).json()["comportamiento"]  # noqa: E731
    rows = lambda: web(ready, "por_confirmar")                                                                            # noqa: E731

    def many(yes, seen, person="Ana"):
        return ready.http.post(f"{API}/decidir_varios", json={"carpeta": str(ready.data), "persona": person, "aprobar": yes, "videos": seen})
    assert wait() == {"total": 0, "clave": ""} and rows() == []
    confirm(ready)
    web(ready, "iniciar", opcion="local")
    finish(ready)
    (row,), key = rows(), wait()["clave"]
    assert wait()["total"] == 1 and row["id"] == vid and row["destacado"] and "Lleva algo en la boca" in row["conductas"] and row["foto"]
    assert many(True, {vid: row["version"]}, "IA · x").status_code == 400                                                 # solo una persona
    assert "cambió" in many(True, {vid: "otra"}).json()["datos"]["fallidas"][0]["error"] and wait()["clave"] == key
    assert many(False, {vid: row["version"]}).json()["datos"]["hechos"] == [vid] and wait()["total"] == 0                # rechazar: vuelve a quedar por analizar
    assert web(ready, "opciones")["pendientes"] == [vid]
    web(ready, "deshacer", persona="Ana")
    assert many(True, {vid: rows()[0]["version"], "no/existe.mp4": "x"}).json()["datos"] == {"hechos": [vid], "fallidas": [{"id": "no/existe.mp4", "error": "existe.mp4: ya estaba decidido."}]}
    assert web(ready, "resultados")["videos"][vid]["estado"] == "confirmado" and wait()["total"] == 0
    deep(ready)                                                                                                           # otro analisis de uno ya revisado
    (row,) = rows()
    assert row["reemplaza"] and row["se_ve"] == "El venado olfatea el suelo."
    many(False, {vid: row["version"]})
    assert web(ready, "resultados")["videos"][vid]["que_se_ve"] != row["se_ve"] and deal.waiting(ready.data)["total"] == 0

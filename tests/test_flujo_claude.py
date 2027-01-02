"""Lo que la persona pide con precision se hace completo, sin consola y sin que un pedido viejo se atraviese."""
import json
import threading
import time

import pytest

from craix.agent import campaign, cards
from craix.agent.mosaics import match_taxon
from craix.agent.store import AgentStore
from craix.mcp_server import server as mcp

from test_agent import AGENT, WHY, env, frame, video  # noqa: F401
from test_species import model_dir  # noqa: F401
from test_chat import SID, asks, says, written  # noqa: F401

TEXT = lambda t: {"type": "text", "text": t}                                                              # noqa: E731


@pytest.fixture
def claude(env, written, monkeypatch):  # noqa: F811
    """Claude Code de mentira con la conversacion abierta: `answer` decide que contesta a lo que crAIX le escribe."""
    put, _ = written
    term, box = env.svc.chat.terminal, {"said": [], "answer": "fin"}
    monkeypatch.setattr(term, "pty", type("P", (), {"isalive": lambda s: True, "write": lambda s, x: None})())
    monkeypatch.setattr(term, "mode", "claude")
    monkeypatch.setattr(term, "session", SID)
    monkeypatch.setattr(campaign.Orchestrator, "QUIET", 0.3)
    monkeypatch.setattr(campaign.Orchestrator, "HEARD", 1.5)
    put(asks("u0", None, "haga todo"), says("a0", "u0", TEXT("Listo"), stop="end_turn"))

    def say(text, session=""):
        n = len(box["said"]) + 1
        box["said"].append(text)
        if box["answer"] == "sordo":
            return
        put(asks(f"u{n}", f"a{n - 1}", text))

        def reply():
            time.sleep(0.4)
            box["antes"] = env.svc.orch.load(env.data)[-1]["paso"]
            if box["answer"] == "detenido":
                put(asks(f"a{n}", f"u{n}", [TEXT("[Request interrupted by user]")]))
            else:
                put(says(f"a{n}", f"u{n}", TEXT("Ya miré"), stop="end_turn"))
        threading.Thread(target=reply, daemon=True).start()
    monkeypatch.setattr(term, "say", say)
    return box


def plan(env, **d):  # noqa: F811
    p = env.op("run_app_action", accion="programar_proceso", datos=d, agente=AGENT)
    env.apply(p["id"])
    return env.op("get_job_status")[-1]["id"]


FULL = ["deteccion", "ia_deteccion", "aprobar_deteccion", "especies", "ia_especies"]


def test_the_whole_flow_runs_with_claude_and_waits_for_each_review(env, claude):  # noqa: F811
    env.op("set_campaign_zone", zona="Bajo Cauca")
    video(env.data / "CAM1" / "nuevo.mp4", frame(("izq", 255)))
    j = env.wait(plan(env, pasos=FULL), "terminado", "error", "pausado")
    assert j["estado"] == "terminado" and j["paso"] == 6, j
    assert len(claude["said"]) == 2 and "detecciones dudosas" in claude["said"][0] and "especies" in claude["said"][1]
    assert all(i["status"] != "pendiente" for i in env.svc.review.list_items(env.data)["items"])
    assert all(i["status"] == "pendiente" for i in env.svc.species.list_items(env.data)["items"])           # las sugerencias esperan a la persona


@pytest.mark.parametrize("how, why", [("detenido", "no terminó"), ("sordo", "no recibió")])
def test_an_unfinished_review_never_approves(env, claude, how, why):  # noqa: F811
    claude["answer"] = how
    j = env.wait(plan(env, pasos=["ia_deteccion", "aprobar_deteccion"]), "terminado", "error", "pausado")
    assert j["estado"] == "pausado" and why in j["mensaje"]
    assert any(i["status"] == "pendiente" for i in env.svc.review.list_items(env.data)["items"])
    claude["answer"] = "fin"
    env.op("resume_processing", trabajo=j["id"])
    assert env.wait(j["id"], "terminado", "error")["estado"] == "terminado"


def test_an_old_paused_process_does_not_get_in_the_way(env):  # noqa: F811
    old = {**env.svc.orch.load(env.data)[-1], "id": "T-viejo", "tipo": "deteccion", "estado": "pausado", "creado": "2020-01-01 00:00:00"}
    env.svc.orch._save(env.data, old)
    env.wait(plan(env, pasos=["aprobar_deteccion"]), "terminado", "error")
    assert env.op("get_job_status", trabajo="T-viejo")["estado"] == "cancelado"
    assert not any(a["hacer"] == "reanudar" for a in cards.next_step(env.svc, env.data)["acciones"] if "hacer" in a)


def test_a_file_with_an_alert_is_told_and_does_not_stop_the_plan(env):  # noqa: F811
    p, st = env.missing("uno_de_dos.mp4"), AgentStore(env.data)
    st.save_proposal({**st.proposals()[p["id"]], "critica": True, "motivos_criticos": ["prueba"]})
    j = env.wait(plan(env, pasos=["aprobar_deteccion", "especies"]), "terminado", "error")
    assert j["estado"] == "terminado" and "su decisión" in j["avisos"][0]


def test_common_slips_of_the_ai_are_understood(env):  # noqa: F811
    fid = env.fid("uno_de_dos.mp4")
    cam, folder, name = fid.split("/")
    assert env.op("view_media", id=f"{cam}/{name}")["id"] == fid
    v = env.op("view_media", id=fid, cuadros=[1, 9999], region=[0.6, 0.4, 0.9, 0.8])
    assert len(v["vistas"]) == 1 and len(v["avisos"]) == 2
    assert env.op("view_media", id=fid, cuadros=[9999])["vistas"]
    env.op("view_media", False, id="../otra/x.jpg")                       # fuera de la campaña sigue sin abrirse
    tax = env.svc.engine.taxonomy()
    assert match_taxon(tax, "no existe este bicho") is None


def test_names_are_found_in_the_real_dictionary():
    from craix.config import load_settings
    from craix.pipeline.stage3 import SpeciesEngine
    engine = SpeciesEngine(load_settings())
    if not engine.available:
        pytest.skip("sin el modelo de especies")
    tax = engine.taxonomy()
    assert match_taxon(tax, "Ave").nombre_cientifico == "Aves" and match_taxon(tax, "mamifero").nombre_cientifico == "Mammalia"
    assert match_taxon(tax, "Humano").uuid == match_taxon(tax, "homo sapiens").uuid
    assert match_taxon(tax, "dasyprocta punctata").especie == "punctata" and match_taxon(tax, "ardilla con alas") is None


def test_the_identity_survives_a_reopened_conversation(env, claude, written):  # noqa: F811
    put, _ = written
    ask = lambda ok=True, **who: env.op("propose_individual_count", ok, id=env.fid("uno_de_dos.mp4"), conteo=2, justificacion=WHY, agente={"modelo": "", "cliente": "claude-code", **who})  # noqa: E731
    assert "identidad" in ask(False)                                      # otro programa: sigue teniendo que decir quien es
    row = says("a1", "a0", TEXT("x"), stop="end_turn")
    row["message"]["model"] = "claude-opus-5-6"
    put(row)
    assert ask(panel=True)["agente"]["modelo"] == "claude-opus-5-6"


def test_inside_crAIX_the_person_is_never_asked_in_the_console(monkeypatch):
    import anyio
    monkeypatch.setattr(mcp, "PANEL", True)
    assert anyio.run(mcp._ask, None, "¿Autoriza?", mcp.Authorize) is None           # ni siquiera mira el cliente

    async def call(name, *a, **k):
        return [json.dumps({"id": "P-0001", "titulo": "t", "archivo": "", "tipo": "otro", "datos": {}, "advertencias": [], "justificacion": "", "critica": False,
                            "motivos_criticos": [], "prediccion_original": {}})]
    monkeypatch.setattr(mcp, "_call", call)
    assert "panel de crAIX" in anyio.run(mcp.request_human_approval, ["P-0001"], None)[0]

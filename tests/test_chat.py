"""Chat integrado: turnos, herramientas, permisos y adaptadores. Las IA son servidores HTTP falsos en este equipo."""

import json
import sys
import threading

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

pytest.importorskip("mcp")
pytest.importorskip("anthropic")
from craix.chat import keys  # noqa: E402
from craix.chat.providers import Call, ClaudeProvider, OllamaProvider, ProviderError, Result, Step, claude_cost  # noqa: E402

from test_agent import WHY, env, model_dir  # noqa: E402,F401

API = "/api/agent/chat"


@pytest.fixture(autouse=True)
def vault(monkeypatch):
    """Nunca se toca el Administrador de credenciales real."""
    box = {}
    monkeypatch.setattr(keys, "load", lambda p: box.get(p, ""))
    monkeypatch.setattr(keys, "save", box.__setitem__)
    monkeypatch.setattr(keys, "delete", lambda p: box.pop(p, None))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    return box


class Script:
    """IA de mentira: cada paso es una funcion que recibe los resultados anteriores."""

    def __init__(self, *steps):
        self.steps, self.said, self.got = list(steps), [], []

    def user(self, text):
        self.said.append(text)

    def results(self, items):
        self.got.append(items)

    def step(self, on_text, cancelled):
        r = self.steps.pop(0)
        r = r(self) if callable(r) else r
        if isinstance(r, str):
            on_text(r)
            return Step(usd=0.01)
        return Step(calls=[Call(f"t{i}", n, a) for i, (n, a) in enumerate(r)], usd=0.01)


def talk(env, ai, text="hola", ok=True, **over):  # noqa: F811
    env.svc.chat._provider = lambda *a: ai
    body = {"carpeta": str(env.data), "proveedor": "claude", "modelo": "claude-opus-5-6", "texto": text, **over}
    r = env.http.post(f"{API}/mensaje", json=body)
    if not ok:
        assert r.status_code == 400, r.text
        return r.json()["detail"]
    assert r.status_code == 200, r.text
    c = env.svc.chat.conv
    c.thread.join(20)
    assert not c.running
    return [e for e in c.events]


def of(events, kind):
    return [e for e in events if e["tipo"] == kind]


# ------------------------------------------------------------------ conversacion
def test_editing_a_message_continues_from_there(env):  # noqa: F811
    from craix.chat.providers import Rewind

    class Memory(Script, Rewind):
        def __init__(self, *steps):
            super().__init__(*steps)
            self.messages = []

        def user(self, text):
            super().user(text)
            self.messages.append({"role": "user", "content": text})

        def results(self, items):
            super().results(items)
            self.messages.append({"role": "user", "content": [{"type": "tool_result"}]})

        def step(self, on_text, cancelled):
            s = super().step(on_text, cancelled)
            self.messages.append({"role": "assistant", "content": "x"})
            return s

    fid = env.fid("uno_de_dos.mp4")
    fix = {"id": fid, "recuadros": [[0.62, 0.37, 0.19, 0.19]], "segundo": 1.0, "justificacion": WHY}
    ai = Memory("primera", [("propose_missing_individual", fix)], "segunda", "tercera", "de nuevo", "desde cero")
    talk(env, ai, "uno")
    chat = env.svc.chat
    c = chat.conv
    talk(env, ai, "dos con herror", conversacion=c.id)
    talk(env, ai, "tres", conversacion=c.id)
    assert ai.asked() == [e["ia"] for e in of(c.events, "persona")]
    boot, made = c.boot, of(c.events, "propuesta")[0]["id"]
    ev = talk(env, ai, "dos sin error", conversacion=c.id, editar=1)
    assert [e["texto"] for e in of(ev, "persona")] == ["uno", "dos sin error"] and c.boot != boot
    sent = [m["content"] for m in ai.messages if m["role"] == "user"]
    assert len(sent) == 2 and "herror" not in str(sent) and made in sent[1]                 # sabe lo que ya quedo registrado
    assert env.op("get_review_proposal", propuesta=made)["estado"] == "pendiente"
    assert "no está" in talk(env, ai, ok=False, conversacion=c.id, editar=7) and len(of(c.events, "persona")) == 2
    talk(env, ai, "uno mejor", conversacion=c.id, editar=0)
    assert len(ai.messages) == 2 and ai.messages[0]["content"].startswith("[crAIX: proyecto abierto") and c.title == "uno mejor"


def test_old_conversations_find_their_messages():
    from craix.chat.chatgpt import ChatGPTProvider
    g = ChatGPTProvider("m", "s", [])
    g.user("a")
    g.items += [{"type": "function_call"}, {"type": "function_call_output"}, {"type": "message", "role": "assistant", "content": []}]
    g.user("b", [("image/jpeg", "QQ==")])
    assert g.asked() == [0, 4]
    g.cut(4)
    assert g.mark() == 4
    o = OllamaProvider("m", "s", [], url="http://127.0.0.1:1", context=1, vision=True)
    o.user("a")
    o.results([Result(Call("1", "n", {}), "t", [("image/jpeg", "QQ==")])])
    o.user("b")
    assert o.asked() == [1, 4]


def test_a_message_never_leaves_without_a_model(env, monkeypatch):  # noqa: F811
    from craix.chat import chatgpt
    monkeypatch.setattr(chatgpt.ACCOUNT, "models", lambda: [{"id": "gpt-a"}, {"id": "gpt-b"}])
    talk(env, Script("bien", "sigue"), proveedor="chatgpt", modelo="")                   # la lista aun no habia cargado
    c = env.svc.chat.conv
    assert c.model == "gpt-a"
    c.model = c.ai.model = ""                                                            # guardada asi por una version anterior
    ev = talk(env, c.ai, "continua", proveedor="chatgpt", modelo="gpt-b", conversacion=c.id)
    assert env.svc.chat.conv is c and c.model == c.ai.model == "gpt-b" and not of(ev, "error")
    monkeypatch.setattr(chatgpt.ACCOUNT, "models", lambda: [])
    assert "modelos" in talk(env, Script(), ok=False, proveedor="chatgpt", modelo="", conversacion="nueva")


def test_images_and_proposal_reach_the_person_who_approves(env):  # noqa: F811
    fid = env.fid("uno_de_dos.mp4")
    ai = Script([("get_video_contact_sheet", {"id": fid})],
                [("propose_missing_individual", {"id": fid, "recuadros": [[0.62, 0.37, 0.19, 0.19]], "segundo": 1.0, "justificacion": WHY})],
                "Falta **un** animal.")
    ev = talk(env, ai, "¿falta alguno?")
    assert "¿falta alguno?" in ai.said[0] and "proyecto abierto" in ai.said[0]
    assert [e["error"] for e in of(ev, "resultado")] == ["", ""]
    assert ai.got[0][0].images
    n = of(ev, "resultado")[0]["imagenes"][0]
    img = env.http.get(f"{API}/imagen/{env.svc.chat.conv.id}/{n}")
    assert img.status_code == 200 and img.content[:2] == b"\xff\xd8"
    pid = of(ev, "propuesta")[0]["id"]
    p = env.op("get_review_proposal", propuesta=pid)
    assert p["estado"] == "pendiente"
    assert p["agente"]["modelo"] == "claude-opus-5-6" and p["agente"]["cliente"] == "Chat de crAIX"
    env.human("aprobar", propuestas=[pid], aplicar=True, medio="chat")
    p = env.op("get_review_proposal", propuesta=pid)
    assert p["estado"] == "aplicada" and p["validacion"]["medio"] == "chat" and p["validacion"]["responsable"] == "Ana"
    assert ev[-1] == {"tipo": "fin", "estado": "listo"}


def test_the_model_cannot_approve_or_change_folder(env):  # noqa: F811
    ai = Script([("request_human_approval", {"propuestas": ["P-0001"]}), ("open_project", {"carpeta": "C:/", "modelo": "x"}),
                 ("apply_review_batch", {}), ("get_animal_crop", {"mal": 1})], "listo")
    ev = talk(env, ai)
    errors = [r.error for r in ai.got[0]]
    assert errors == [True] * 4 and "ejecucion" in ai.got[0][2].text
    assert ev[-1]["estado"] == "listo"
    names = env.svc.chat.conv.tools.names
    assert not names & {"request_human_approval", "open_project"} and len(names) > 40


def test_jobs_do_not_ask_for_console_commands(env):  # noqa: F811
    ai = Script([("start_detection", {})], "ok")
    talk(env, ai)
    r = ai.got[0][0]
    assert not r.error and "esperar_con" not in r.text and json.loads(r.text)["id"].startswith("T-")
    env.wait(json.loads(r.text)["id"], "terminado")


def test_spending_limit_pauses_and_can_be_extended(env):  # noqa: F811
    env.settings.raw["chat"]["limite_usd"] = 0.015
    ai = Script(*[[("list_cameras", {})]] * 2, "fin")
    ev = talk(env, ai)
    assert of(ev, "limite") and len(ai.got) == 2
    env.http.post(f"{API}/ampliar")
    assert of(talk(env, ai, "siga"), "texto")[-1]["texto"] == "fin"


def test_image_budget_is_the_one_of_the_agent(env):  # noqa: F811
    env.settings.raw["agente"]["max_imagenes"] = 1
    call = [("get_original_image", {"id": env.fid("dos.jpg")})]
    ai = Script(call, call, "ok")
    talk(env, ai)
    assert not ai.got[0][0].error and "Presupuesto de imagenes" in ai.got[1][0].text


def test_stop_leaves_every_call_answered(env):  # noqa: F811
    def slow(ai):
        env.http.post(f"{API}/detener")
        return [("list_cameras", {}), ("list_cameras", {})]
    ai = Script(slow, "seguimos")
    ev = talk(env, ai)
    assert len(ai.got[0]) == 2 and all(r.error for r in ai.got[0])
    assert "Detenido" in of(ev, "aviso")[0]["texto"]
    assert of(talk(env, ai, "siga"), "texto")


def test_folder_authorization_new_conversation_and_errors(env, tmp_path):  # noqa: F811
    other = tmp_path / "otra"
    other.mkdir()
    assert "CARPETA_NO_AUTORIZADA" in talk(env, Script(), ok=False, carpeta=str(other))
    assert env.svc.chat.conv is None

    def fail(ai):
        raise ProviderError("sin saldo")
    ev = talk(env, Script(fail))
    assert of(ev, "error")[0]["texto"] == "sin saldo" and ev[-1]["estado"] == "error"
    old = env.svc.chat.conv.id
    assert "conversación nueva" in talk(env, Script(), ok=False, modelo="claude-haiku-5-5")
    assert env.http.post(f"{API}/nueva").status_code == 200 and env.svc.chat.conv is None
    assert [c["id"] for c in env.http.get(f"{API}/conversaciones").json()["datos"]] == [old]


def test_event_stream_replays_and_resumes(env):  # noqa: F811
    talk(env, Script("hola"))
    c = env.svc.chat.conv
    threading.Timer(0.6, lambda: setattr(c, "closed", True)).start()
    body = env.http.get(f"{API}/eventos").text
    assert body.count("\ndata: ") == len(c.events) + 1 and "event: vacia" in body      # +1: el cierre
    again = env.http.get(f"{API}/eventos", headers={"Last-Event-ID": f"{c.id}.{c.boot}:{len(c.events) - 2}"}).text
    assert again.count("id: ") <= 1


def test_only_craix_pages_and_the_key_is_never_returned(env, vault, monkeypatch):  # noqa: F811
    from craix.chat import service
    key, checked = "sk-ant-prueba-0123456789", []

    def check(k):
        checked.append(k)
        if "mala" in k:
            raise ProviderError("Claude no aceptó esta clave: no se guardó.")
        return ["claude-opus-5-6"]
    monkeypatch.setattr(service, "check_claude_key", check)
    assert env.http.post(f"{API}/clave", json={"clave": "sk-ant-mala-0123456789"}).status_code == 400 and vault == {}
    assert env.http.post(f"{API}/clave", json={"clave": key}, headers={"Origin": "http://127.0.0.1:9999"}).status_code == 403
    assert env.http.post(f"{API}/clave", json={"clave": key}, headers={"Origin": "https://malo.example"}).status_code == 403
    assert env.http.get(f"{API}/estado", headers={"Host": "malo.example"}).status_code == 403
    assert env.http.post(f"{API}/clave", json={"clave": "corta"}).status_code == 400
    env.settings.raw["chat"]["ollama_url"] = "http://127.0.0.1:9"
    r = env.http.post(f"{API}/clave", json={"clave": key})
    assert r.json()["datos"] == {"clave": "guardada", "modelos": ["claude-opus-5-6"]} and vault == {"claude": key}
    st = env.http.get(f"{API}/estado")
    assert key not in st.text and st.json()["datos"]["proveedores"][-1]["aviso"]
    env.http.post(f"{API}/clave", json={"clave": ""})
    assert vault == {}


def test_pages_exist(env):  # noqa: F811
    assert "chat.js" in env.http.get("/chat").text and "propuesta.js" in env.http.get("/agente").text
    assert 'id="chatBtn"' in env.http.get("/").text


# ------------------------------------------------------------------ adaptadores contra HTTP real
@pytest.fixture()
def http():
    seen, replies = [], []

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            seen.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
            status, ctype, body = replies.pop(0)
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}", seen, replies
    srv.shutdown()


def sse(*blocks, stop="end_turn"):
    ev = [{"type": "message_start", "message": {"id": "m1", "type": "message", "role": "assistant", "model": "claude-opus-5-6", "content": [],
           "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 100, "output_tokens": 1,
           "cache_creation_input_tokens": 1000, "cache_read_input_tokens": 5000}}}]
    for i, b in enumerate(blocks):
        start = {"type": "text", "text": ""} if b["type"] == "text" else {**b, "input": {}}
        delta = {"type": "text_delta", "text": b["text"]} if b["type"] == "text" else {"type": "input_json_delta", "partial_json": json.dumps(b["input"])}
        ev += [{"type": "content_block_start", "index": i, "content_block": start}, {"type": "content_block_delta", "index": i, "delta": delta},
               {"type": "content_block_stop", "index": i}]
    ev += [{"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None}, "usage": {"output_tokens": 50}}, {"type": "message_stop"}]
    return 200, "text/event-stream", "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in ev).encode()


TOOLS = [{"name": "ver", "description": "Ve", "schema": {"type": "object", "properties": {}}}]
USE = {"type": "tool_use", "id": "tu1", "name": "ver", "input": {"id": "a/b"}}


def test_claude_loop_cost_and_append_only_history(http):
    url, seen, replies = http
    ai = ClaudeProvider("claude-opus-5-6", "sis", TOOLS, key="sk-prueba", base_url=url)
    replies += [sse({"type": "text", "text": "Miro"}, USE, stop="tool_use"), sse({"type": "text", "text": "Dos"}),
                sse(stop="refusal"), sse(USE, stop="max_tokens"), sse({"type": "text", "text": "ok"})]
    text = []
    ai.user("¿cuántos?")
    s = ai.step(text.append, lambda: False)
    assert text == ["Miro"] and s.calls == [Call("tu1", "ver", {"id": "a/b"})] and s.tokens_in == 6100
    assert s.usd == pytest.approx((100 * 4 + 1000 * 5 + 5000 * 0.2 + 50 * 20) / 1e6)
    ai.results([Result(s.calls[0], "{}", [("image/jpeg", "QUJD")])])
    assert not ai.step(text.append, lambda: False).calls
    a, b = seen[0][1], seen[1][1]
    assert b["messages"][: len(a["messages"])] == a["messages"] and (a["system"], a["tools"]) == (b["system"], b["tools"])
    assert b["messages"][1]["content"][1]["input"] == {"id": "a/b"}
    res = b["messages"][2]["content"][0]
    assert res["tool_use_id"] == "tu1" and res["content"][1]["source"] == {"type": "base64", "media_type": "image/jpeg", "data": "QUJD"}
    before = len(ai.messages)
    ai.user("x")
    assert "declinó" in ai.step(text.append, lambda: False).note and len(ai.messages) == before
    ai.user("y")
    s = ai.step(text.append, lambda: False)         # llamada cortada: no se ejecuta ni queda en el historial
    assert s.note and not s.calls and ai.messages[-1]["role"] == "user"
    ai.user("z")
    ai.step(text.append, lambda: False)


def test_claude_errors_are_readable(http):
    url, _, replies = http

    def err(status, kind, msg):
        return status, "application/json", json.dumps({"type": "error", "error": {"type": kind, "message": msg}}).encode()
    ai = ClaudeProvider("claude-haiku-5-5", "s", TOOLS, key="sk-prueba", base_url=url)
    ai.user("hola")
    for reply, want in ((err(401, "authentication_error", "invalid"), "clave"),
                        (err(400, "invalid_request_error", "Your credit balance is too low"), "saldo")):
        replies.append(reply)
        with pytest.raises(ProviderError, match=want):
            ai.step(print, lambda: False)


@pytest.mark.parametrize("extra", [(), ("ANTHROPIC_CONFIG_DIR",)])
def test_claude_without_key_says_so(tmp_path, monkeypatch, extra):
    for v in ("APPDATA", "USERPROFILE", "HOME", *extra):
        monkeypatch.setenv(v, str(tmp_path))
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    with pytest.raises(ProviderError, match="Falta la clave"):
        ai = ClaudeProvider("claude-opus-5-6", "s", TOOLS)
        ai.user("hola")
        ai.step(print, lambda: False)


def test_haiku_long_prompts_cost_more():
    assert claude_cost("claude-haiku-5-5", 200_000, 0, 0, 0) == pytest.approx(0.1)


def test_ollama_tools_images_and_memory(http):
    url, seen, replies = http

    def nd(*rows):
        return 200, "application/x-ndjson", "\n".join(json.dumps(r) for r in rows).encode()
    call = {"message": {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "ver", "arguments": {"id": "a"}}}]}, "done": False}
    done = {"message": {"role": "assistant", "content": ""}, "done": True, "done_reason": "stop", "prompt_eval_count": 9, "eval_count": 2}
    ai = OllamaProvider("qwen3-vl", "s", TOOLS, url=url, context=8192, vision=True)
    ai.user("hola")
    for i in range(3):
        replies.append(nd(call, done))
        s = ai.step(print, lambda: False)
        assert s.calls[0].args == {"id": "a"} and s.tokens_in == 9
        ai.results([Result(s.calls[0], "{}", [("image/jpeg", f"{i}{k}") for k in range(2)])])
    kept = [b for m in ai.messages for b in m.get("images", [])]
    assert kept == ["10", "11", "20", "21"]
    assert seen[0][1]["options"]["num_ctx"] == 8192 and seen[1][1]["messages"][3]["role"] == "tool"
    blind = OllamaProvider("ciego", "s", TOOLS, url=url, context=8192, vision=False)
    blind.results([Result(s.calls[0], "{}", [("image/jpeg", "x")])])
    assert "no puede ver" in blind.messages[-1]["content"] and "images" not in blind.messages[-1]
    with pytest.raises(ProviderError, match="Ollama"):
        dead = OllamaProvider("m", "s", TOOLS, url="http://127.0.0.1:9", context=1, vision=False)
        dead.step(print, lambda: False)


# ------------------------------------------------------------------ historial, adjuntos, modalidades y terminal
def test_a_saved_conversation_continues_after_restarting(env, http, monkeypatch):  # noqa: F811
    """Se reenvia exactamente lo mismo (instrucciones, herramientas, mensajes): de eso dependen los bloques firmados."""
    from craix.chat import history, service
    url, seen, replies = http
    monkeypatch.setattr(service, "ClaudeProvider", lambda *a, **k: ClaudeProvider(*a, **{**k, "key": "sk-prueba", "base_url": url}))
    body = {"carpeta": str(env.data), "proveedor": "claude", "modelo": "claude-opus-5-6"}

    def turn(text, conv, *answers):
        replies.extend(answers)
        cid = env.http.post(f"{API}/mensaje", json={**body, "texto": text, "conversacion": conv}).json()["datos"]["conversacion"]
        env.svc.chat.open_convs[cid].thread.join(20)
        return cid
    use = {"type": "tool_use", "id": "tu1", "name": "get_original_image", "input": {"id": env.fid("dos.jpg")}}
    cid = turn("mira la foto", "nueva", sse(use, stop="tool_use"), sse({"type": "text", "text": "Dos animales"}))
    other = turn("otra cosa", "nueva", sse({"type": "text", "text": "ok"}))
    env.http.post(f"{API}/renombrar", json={"id": cid, "titulo": "Los dos"})
    env.svc.chat.open_convs.clear()                         # como si crAIX se hubiera cerrado
    env.svc.chat.conv = None
    rows = {c["id"]: c for c in env.http.get(f"{API}/conversaciones").json()["datos"]}
    assert set(rows) == {cid, other} and rows[cid]["titulo"] == "Los dos" and rows[cid]["usd"] > 0
    assert turn("sigue", cid, sse({"type": "text", "text": "Listo"})) == cid
    a, b = seen[1][1], seen[-1][1]
    assert b["messages"][:len(a["messages"])] == a["messages"] and (a["system"], a["tools"]) == (b["system"], b["tools"])
    assert env.http.get(f"{API}/imagen/{cid}/0").content[:2] == b"\xff\xd8"
    c = env.svc.chat.open_convs[cid]
    assert [e["texto"] for e in c.events if e["tipo"] == "persona"] == ["mira la foto", "sigue"]
    assert "sk-prueba" not in "".join(p.read_text("utf-8", "replace") for p in history.folder(cid).glob("*.json"))
    env.http.post(f"{API}/borrar", json={"id": cid})
    assert not history.folder(cid).exists() and history.folder(other).exists()
    assert env.http.post(f"{API}/borrar", json={"id": "../../x"}).status_code == 400


def test_old_tool_results_are_cleared_by_the_server(http):
    url, seen, replies = http
    for model in ("claude-opus-5-6", "claude-haiku-5-5"):
        ai = ClaudeProvider(model, "s", TOOLS, key="sk-prueba", base_url=url)
        replies.append(sse({"type": "text", "text": "ok"}))
        ai.user("hola")
        ai.step(print, lambda: False)
        assert seen[-1][1]["context_management"]["edits"][0]["type"] == "clear_tool_uses_20250919"


def test_attachments_seen_by_the_model_or_only_local(env):  # noqa: F811
    img = (env.data / "suelta.png")
    import cv2
    import numpy as np
    cv2.imwrite(str(img), np.full((160, 160, 3), 255, np.uint8))
    q = {"carpeta": str(env.data), "nombre": "../../pegada.png", "modo": "imagen"}
    a = env.http.post(f"{API}/adjuntar", params=q, content=img.read_bytes()).json()["datos"]
    assert a["modo"] == "imagen" and "_craix_agente" in a["ruta"] and a["nombre"].endswith("pegada.png")
    b = env.http.post(f"{API}/elegir", json={"carpeta": str(env.data), "ruta": str(img), "modo": "ruta"}).json()["datos"][0]
    assert b["ruta"] == str(img.resolve())
    assert env.http.post(f"{API}/adjuntar", params={**q, "nombre": "malo.exe"}, content=b"MZ").status_code == 400
    sent = []

    class Seeing(Script):
        def user(self, text, images=()):
            sent.append((text, images))
    ai = Seeing([("analyze_local_file", {"adjunto": b["id"], "especies": False})], "ok")
    ev = talk(env, ai, "¿qué hay?", adjuntos=[a["id"], b["id"]])
    text, images = sent[0]
    assert len(images) == 1 and "solo local" in text and str(img) not in text
    assert [x["modo"] for x in of(ev, "persona")[0]["adjuntos"]] == ["imagen", "ruta"]
    r = json.loads(ai.got[0][0].text)
    assert r["maximo_simultaneo"] == 1 and not ai.got[0][0].images


def test_the_mode_only_changes_when_the_person_chooses(env):  # noqa: F811
    env.settings.raw["chat"]["modo"] = ""
    assert env.http.get(f"{API}/estado").json()["datos"]["modo"] == ""
    assert env.http.post(f"{API}/modo", json={"modo": "gratis"}).status_code == 400
    env.http.post(f"{API}/modo", json={"modo": "suscripcion"})
    assert env.http.get(f"{API}/estado").json()["datos"]["modo"] == "suscripcion"
    assert "modo: suscripcion" in env.settings.source.read_text(encoding="utf-8")


def test_files_the_agent_creates_can_be_downloaded_and_edited(env):  # noqa: F811
    env.to_species()
    ai = Script([("export_results", {})], lambda ai: [("edit_generated_file", {
        "archivo": json.loads(ai.got[0][0].text)["archivo"], "nombre": "corta.xlsx",
        "operaciones": [{"accion": "agregar_columna", "columna": "Nota", "valor": "x"}]})], "listo")
    ev = talk(env, ai)
    names = [e["nombre"] for e in of(ev, "archivo")]
    assert len(names) == 2 and names[1].endswith("corta_v1.xlsx")
    r = env.http.get("/api/agent/archivo", params={"carpeta": str(env.data), "nombre": names[1]})
    assert r.status_code == 200 and r.content[:2] == b"PK" and "attachment" in r.headers["content-disposition"]
    assert env.http.get("/api/agent/archivo", params={"carpeta": str(env.data), "nombre": "../estado.json"}).status_code == 404


def test_claude_code_runs_without_paid_credentials(monkeypatch):
    from craix.chat import claude_cli
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-x")
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "x")
    env_ = claude_cli.environment({"CRAIX_PROYECTO": "D:/x"})
    assert not set(claude_cli.PAID_ENV) & set(env_) and env_["CRAIX_PROYECTO"] == "D:/x" and "PATH" in {k.upper() for k in env_}


def test_mcp_list_is_read_without_showing_secrets():
    from craix.chat.claude_cli import parse_servers
    rows = parse_servers("Checking MCP server health…\n\ncrAIX: C:\\py\\python.exe -m craix.mcp_server - ✔ Connected\n"
                         "claude.ai Docs: https://x.example/mcp?key=secreto - ! Needs authentication\n"
                         "local: C:\\py\\python.exe -m otro - - Not checked (folder not trusted; run `claude` here)\n"
                         "otro: node s.js --token secreto - ✘ Failed to connect\n")
    assert [(r["nombre"], r["estado"]) for r in rows] == [("crAIX", "conectado"), ("claude.ai Docs", "requiere_sesion"),
                                                        ("local", "sin_comprobar"), ("otro", "error")]
    assert "secreto" not in json.dumps(rows)


def test_the_page_works_even_if_the_browser_changes_origin(env):  # noqa: F811
    """Paso en un equipo real: una extension cambiaba Origin y crAIX rechazaba a su propia pagina."""
    import re
    odd = {"Origin": "https://extension.example"}
    assert env.http.get(f"{API}/estado", headers=odd).status_code == 403
    page = env.http.get("/chat")
    key = re.search(r'name="pase" content="([^"]{20,})"', page.text).group(1)
    assert "access-control-allow-origin" not in page.headers and page.headers["cache-control"] == "no-store"
    assert env.http.get(f"{API}/estado", headers={**odd, "X-Craix-Pase": key}).status_code == 200
    assert env.http.get(f"{API}/estado?pase={key}", headers=odd).status_code == 200
    assert env.http.get(f"{API}/estado", headers={**odd, "X-Craix-Pase": "otro"}).status_code == 403
    assert env.http.get(f"{API}/estado", headers={"X-Craix-Pase": key, "Host": "malo.example"}).status_code == 403
    with env.http.websocket_connect(f"/api/agent/terminal?pase={key}", headers={"origin": "https://extension.example"}) as ws:
        assert json.loads(ws.receive_text())["t"] == "estado"


def test_the_first_instruction_opens_claude_code_with_it(env, monkeypatch, tmp_path):  # noqa: F811
    winpty = pytest.importorskip("winpty")
    from craix.chat import claude_cli
    seen = []

    class Pty:
        def isalive(self): return False
        def read(self, n): raise EOFError
    monkeypatch.setattr(winpty.PtyProcess, "spawn", classmethod(lambda c, argv, **k: seen.append(argv) or Pty()))
    monkeypatch.setattr(claude_cli, "workspace", lambda: tmp_path)
    ask = {"modo": "claude", "carpeta": str(env.data), "texto": "--dangerously-skip-permissions", "sin_mcp": ["otro"]}
    monkeypatch.setattr(claude_cli, "executable", lambda: "C:/x/claude.exe")
    assert env.http.post(f"{API}/terminal", json=ask).json()["datos"]["enviado"] is True
    assert seen[-1][1] == " --dangerously-skip-permissions" and seen[-1][2] == "--disallowedTools"
    monkeypatch.setattr(claude_cli, "executable", lambda: "C:/x/claude.cmd")
    assert env.http.post(f"{API}/terminal", json=ask).json()["datos"]["enviado"] is False
    assert not any("dangerously" in a for a in seen[-1])


def test_terminal_only_opens_claude_code_and_only_for_craix(env):  # noqa: F811
    from starlette.websockets import WebSocketDisconnect
    from craix.chat import claude_cli
    assert env.http.post(f"{API}/terminal", json={"modo": "cmd"}).status_code == 400
    assert "no está instalado" in env.http.post(f"{API}/terminal", json={"modo": "claude"}).json()["detail"]
    for headers in ({}, {"origin": "https://malo.example"}, {"origin": "http://127.0.0.1:1"}):
        with pytest.raises(WebSocketDisconnect):
            with env.http.websocket_connect("/api/agent/terminal", headers=headers) as ws:
                ws.receive_text()
    assert claude_cli.executable() is None


@pytest.mark.skipif(sys.platform != "win32", reason="ConPTY es de Windows")
def test_terminal_carries_keys_and_screen(env, monkeypatch, tmp_path):  # noqa: F811
    """Consola real (ConPTY) con un programa cualquiera en lugar de Claude Code."""
    pytest.importorskip("winpty")
    from craix.chat import claude_cli, terminal
    prog = tmp_path / "eco.cmd"
    prog.write_text("@echo off\r\necho PROYECTO=%CRAIX_PROYECTO% CLAVE=[%ANTHROPIC_API_KEY%]\r\nset /p X=\r\necho DIJO=%X%\r\n", encoding="ascii")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-secreta")
    monkeypatch.setattr(claude_cli, "executable", lambda: str(prog))
    monkeypatch.setattr(claude_cli, "workspace", lambda: tmp_path)
    monkeypatch.setitem(terminal.MODES, "claude", [])
    with env.http.websocket_connect("/api/agent/terminal", headers={"host": "127.0.0.1:8765", "origin": "http://127.0.0.1:8765"}) as ws:
        assert json.loads(ws.receive_text())["t"] == "estado"
        r = env.http.post(f"{API}/terminal", json={"modo": "claude", "carpeta": str(env.data), "columnas": 200})
        assert r.status_code == 200, r.text
        out, done = "", False
        while not done:
            m = json.loads(ws.receive_text())
            out += m.get("d", "")
            if "CLAVE=[" in out and "hola" not in out:
                ws.send_text(json.dumps({"t": "e", "d": "hola\r"}))
            done = m["t"] == "fin"
    assert "DIJO=hola" in out and "CLAVE=[]" in out and env.data.name in out


def test_monitor_and_activity_are_local(env):  # noqa: F811
    d = env.http.get(f"{API}/equipo").json()["datos"]
    assert d["ram_total_gb"] > 0 and d["tareas"] == []


def test_claude_code_conversations_stay_in_history(env, monkeypatch, tmp_path):  # noqa: F811
    winpty = pytest.importorskip("winpty")
    import re
    from craix.chat import claude_cli
    seen = []

    class Pty:
        def isalive(self): return False
        def read(self, n): raise EOFError
    monkeypatch.setattr(winpty.PtyProcess, "spawn", classmethod(lambda c, argv, **k: seen.append(argv) or Pty()))
    work = tmp_path / "trabajo"
    monkeypatch.setattr(claude_cli, "workspace", lambda: work)
    monkeypatch.setattr(claude_cli, "executable", lambda: "C:/x/claude.exe")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "cfg"))
    saved = tmp_path / "cfg" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(work))
    saved.mkdir(parents=True)
    rows = lambda: env.http.get(f"{API}/conversaciones").json()["datos"]                                # noqa: E731
    env.http.post(f"{API}/terminal", json={"modo": "claude", "carpeta": str(env.data), "texto": "Revise   los pumas"})
    sid = seen[-1][seen[-1].index("--session-id") + 1]
    assert rows() == []                                                          # Claude Code aun no guardo nada
    (saved / f"{sid}.jsonl").write_text("contenido que crAIX no entiende", encoding="utf-8")
    assert [(r["id"], r["titulo"], r["proveedor"]) for r in rows()] == [(sid, "Revise los pumas", "claude_code")]
    assert rows()[0]["carpeta"] == str(env.data)
    env.http.post(f"{API}/terminal", json={"modo": "continuar", "sesion": sid})
    assert seen[-1][1:3] == ["--resume", sid]
    assert env.http.post(f"{API}/terminal", json={"modo": "continuar", "sesion": "--otra"}).status_code == 400
    env.http.post(f"{API}/renombrar", json={"id": sid, "titulo": "Pumas"})
    assert rows()[0]["titulo"] == "Pumas" and rows()[0]["carpeta"] == str(env.data)
    env.http.post(f"{API}/borrar", json={"id": sid})
    assert rows() == [] and (saved / f"{sid}.jsonl").exists()                     # solo se quita de la lista


# ------------------------------------------------------------------ Claude Code dibujado como chat
SID = "11111111-2222-4333-8444-555555555555"


@pytest.fixture
def written(env, monkeypatch, tmp_path):  # noqa: F811
    """Registro de Claude Code de mentira: devuelve con que agregarle renglones y con que leer lo que veria el panel."""
    import re
    from craix.chat import claude_cli, sessions
    work = tmp_path / "trabajo"
    monkeypatch.setattr(claude_cli, "workspace", lambda: work)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "cfg"))
    place = tmp_path / "cfg" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(work))
    place.mkdir(parents=True)
    monkeypatch.setattr(env.svc.chat, "shown", None)
    sessions.note(SID, titulo="Prueba", carpeta=str(env.data))

    def put(*rows):
        with open(place / f"{SID}.jsonl", "a", encoding="utf-8", newline="\n") as fh:
            for r in rows:
                fh.write(r if isinstance(r, str) else json.dumps(r, ensure_ascii=False) + "\n")

    def read(alive=True):
        t = env.svc.chat.transcript(SID)
        t.terminal = type("T", (), {"alive": alive, "session": SID, "moved": lambda s: ""})()
        t.refresh()
        return t.events
    return put, read


def asks(uid, parent, text, **over):
    return {"type": "user", "uuid": uid, "parentUuid": parent, "message": {"role": "user", "content": text}, **over}


def says(uid, parent, *blocks, stop="tool_use"):
    return {"type": "assistant", "uuid": uid, "parentUuid": parent, "message": {"role": "assistant", "content": list(blocks), "stop_reason": stop}}


def test_claude_code_is_drawn_like_the_chat(env, written):  # noqa: F811
    import base64
    put, read = written
    jpg = b"\xff\xd8foto"
    img = {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": base64.b64encode(jpg).decode()}}
    crop = json.dumps({"recortes": [{"archivo": "C1/detected_images/a.JPG", "cuadro": 0}]})
    use = lambda i, n, a: {"type": "tool_use", "id": i, "name": n, "input": a}                           # noqa: E731
    done = lambda i, c, **k: {"type": "tool_result", "tool_use_id": i, "content": c, **k}                 # noqa: E731
    photo = env.data / "C1" / "x.jpg"
    put({"type": "mode"}, "renglon dañado\n", asks("u0", None, "interno", isMeta=True),
        asks("u1", "u0", 'mira "C:\\fotos\\puma.jpg"'),
        says("a1", "u1", {"type": "thinking", "thinking": "secreto"}, {"type": "text", "text": "Voy a mirar."}, use("t0", "ToolSearch", {}), use("t1", "mcp__crAIX__get_animal_crop", {"ids": ["a"]})),
        asks("r1", "a1", [done("t0", "x"), done("t1", [{"type": "text", "text": crop}, img])]),
        says("a2", "r1", use("t2", "mcp__crAIX__propose_species_correction", {}), use("t3", "Bash", {}), use("t4", "SendUserFile", {"files": [str(photo), "C:/otra/y.jpg"]})),
        asks("r2", "a2", [done("t2", [{"type": "text", "text": json.dumps({"id": "P-0001"})}]), done("t3", "falló", is_error=True), done("t4", "ok")]))
    ev = read()
    assert [e["tipo"] for e in ev] == ["inicio", "persona", "texto", "herramienta", "resultado", "herramienta", "herramienta", "herramienta",
                                       "resultado", "propuesta", "resultado", "resultado"]
    assert ev[0]["carpeta"] == str(env.data) and ev[1]["texto"] == "mira" and ev[1]["adjuntos"] == [{"nombre": "puma.jpg", "vista": True}]
    assert ev[3]["nombre"] == "get_animal_crop" and ev[4]["imagenes"] == [0] and ev[4]["lugares"] == [{"id": "C1/detected_images/a.JPG", "cuadro": 0}]
    assert ev[9]["id"] == "P-0001" and ev[10]["error"] == "falló" and ev[11]["fotos"] == ["C1/x.jpg"]
    assert "secreto" not in json.dumps(ev)
    r = env.http.get(f"{API}/imagen/{SID}/0")
    assert r.content == jpg and env.http.get(f"{API}/imagen/{SID}/9").status_code == 404
    last = json.dumps(says("a3", "r2", {"type": "text", "text": "Listo."}, stop="end_turn")) + "\n"
    put(last[:20])
    assert read()[-1]["tipo"] == "resultado"                                     # a medio escribir: se espera
    put(last[20:])
    assert [e["tipo"] for e in read()[-2:]] == ["texto", "fin"]


def test_claude_code_rewind_stop_and_close(env, written):  # noqa: F811
    put, read = written
    text = lambda t: {"type": "text", "text": t}                                                         # noqa: E731
    put(asks("u1", None, "uno"), says("a1", "u1", text("1"), stop="end_turn"), asks("u2", "a1", "dos"), says("a2", "u2", text("2"), stop="end_turn"))
    boot = (read(), env.svc.chat.shown.boot)[1]
    put(asks("u3", "a1", "dos mejor"))                                           # volvio despues de «uno»
    assert [e["texto"] for e in read() if e["tipo"] == "persona"] == ["uno", "dos mejor"] and env.svc.chat.shown.boot != boot
    put(asks("i1", "u3", [text("[Request interrupted by user]")]))
    assert [e["tipo"] for e in read()[-2:]] == ["aviso", "fin"]
    put(asks("u4", "i1", "otra"))
    read()
    env.svc.chat.shown.halt = 0.001                                              # se detuvo y Claude Code no lo anoto
    assert [e["tipo"] for e in read()[-3:]] == ["persona", "aviso", "fin"]
    put(asks("n1", "u4", "<task-notification>x</task-notification>"))
    assert read()[-1]["tipo"] == "pensando" and read(alive=False)[-1]["tipo"] == "fin"


def test_claude_code_tokens_are_counted_once_per_answer(env, written):  # noqa: F811
    import datetime as dt
    put, read = written
    now = dt.datetime.now(dt.timezone.utc).isoformat().replace("+00:00", "Z")

    def row(uid, parent, mid, out, stop="tool_use", **over):
        r = says(uid, parent, {"type": "text", "text": uid}, stop=stop)
        r["message"].update(id=mid, model="claude-opus-5-6", usage={"input_tokens": 2, "cache_creation_input_tokens": 98, "cache_read_input_tokens": 900, "output_tokens": out})
        return {**r, "timestamp": now, **over}
    put(asks("u1", None, "uno"), row("a1", "u1", "m1", 10), row("a2", "a1", "m1", 10), row("a3", "a2", "m2", 30, stop="end_turn"))
    uses = [e["consumo"] for e in read() if e["tipo"] == "uso"]
    assert len(uses) == 2 and uses[-1] == {"entrada": 2000, "cache": 1800, "salida": 40, "consultas": 2, "usd": 0}
    today = lambda: env.http.get(f"{API}/consumo").json()["datos"]["hoy"]                                # noqa: E731
    assert today() == [{"proveedor": "claude_code", "modelo": "claude-opus-5-6", **uses[-1]}]
    put(asks("u2", None, "otra"), row("a4", "u2", "m3", 5, stop="end_turn"), asks("u3", "a3", "sigue"))
    assert today()[0]["consultas"] == 3                                          # solo lee lo nuevo
    assert [e for e in read() if e["tipo"] == "uso"][-1]["consumo"]["consultas"] == 3      # volver atras no devuelve lo gastado


def test_a_summarized_conversation_says_its_new_size(env, written):  # noqa: F811
    put, read = written
    r = says("a1", "u1", {"type": "text", "text": "1"}, stop="end_turn")
    r["message"].update(id="m1", model="claude-opus-5-6", usage={"input_tokens": 0, "cache_read_input_tokens": 200_000, "output_tokens": 100})
    put(asks("u1", None, "uno"), r)
    assert [e for e in read() if e["tipo"] == "uso"][-1]["tamano"] == 200_100
    put({"type": "system", "subtype": "compact_boundary", "uuid": "c1", "parentUuid": None, "logicalParentUuid": "a1", "compactMetadata": {"trigger": "manual", "preTokens": 200_100, "postTokens": 42_000}})
    ev = read()
    note = next(e for e in ev if e.get("compacto"))
    assert "de 200 mil a 42 mil" in note["texto"] and ev[-1]["tipo"] == "uso" and ev[-1]["tamano"] == 42_000 and ev[-1]["consumo"]["consultas"] == 1
    assert [e["texto"] for e in ev if e["tipo"] == "persona"] == ["uno"]            # en pantalla no se pierde nada


def test_a_campaign_written_in_the_message_is_opened(env, tmp_path):  # noqa: F811
    from craix.agent import policy
    from craix.api import folder_picker
    new = tmp_path / "Camaras trampa" / "Campamento tercer cambio sin procesar"
    (new / "CAM 9").mkdir(parents=True)
    (new / "CAM 9" / "a.jpg").write_bytes(b"x")
    (tmp_path / "Camaras").mkdir()
    (tmp_path / "vacia").mkdir()
    ask = lambda text, **k: env.http.post(f"{API}/carpeta", json={"texto": text, "carpeta": str(env.data), **k}).json()["datos"]    # noqa: E731
    assert ask(f"compara esta campaña con {new}")["clara"] is False and not policy.is_authorized(new)
    assert ask(f"no proceses {new}")["clara"] is False
    assert "abierta" not in ask(f"{new} o {tmp_path / 'vacia'}") and not policy.is_authorized(new)
    assert "No encuentro" in ask(f"procesa {tmp_path}\\Camaras trampa\\Campamento terc")["aviso"]
    assert "una sola cámara" in ask(f"procesa {new / 'CAM 9'}")["aviso"]
    assert "no hay cámaras" in ask(f"procesa {tmp_path / 'vacia'}")["aviso"]
    assert "disco" in ask(f"procesa {tmp_path.anchor}")["aviso"]
    assert ask(f"sigue con {env.data}") == {} and ask("procesa todo") == {}
    assert ask(f"mira {new / 'CAM 9' / 'a.jpg'}") == {}
    for text in (f"quiero procesar esta campaña {new} y que lo haga sin dar tantas vueltas", f'Procesa "{new}".', f"abre {new.as_posix()}, por favor", str(new)):
        r = ask(text)
        assert r["abierta"] and r["carpeta"] == str(new.resolve()) and (r["camaras"], r["pendientes"]) == (1, 1), text
    assert policy.is_authorized(new) and folder_picker.load_last_folder() == str(new.resolve())
    assert ask(f"compara con {new}", abrir=True)["abierta"]


def test_cards_only_belong_to_the_campaign_on_screen(env, written, tmp_path):  # noqa: F811
    put, read = written
    use = lambda i, n, a: {"type": "tool_use", "id": i, "name": "mcp__crAIX__" + n, "input": a}          # noqa: E731
    put(asks("u1", None, "x"), says("a1", "u1", use("t1", "open_project", {"carpeta": str(tmp_path / "otra")}), use("t2", "propose_species_correction", {})),
        asks("r1", "a1", [{"type": "tool_result", "tool_use_id": "t2", "content": json.dumps({"id": "P-0001"})}]))
    assert "propuesta" not in [e["tipo"] for e in read()]


def test_what_is_written_in_the_panel_is_typed_in_claude_code(env, monkeypatch):  # noqa: F811
    from craix.chat import terminal
    t, typed = env.svc.chat.terminal, []
    monkeypatch.setattr(terminal.time, "sleep", lambda s: None)
    monkeypatch.setattr(t, "pty", type("P", (), {"isalive": lambda s: True, "write": lambda s, x: typed.append(x)})())
    monkeypatch.setattr(t, "mode", "claude")
    monkeypatch.setattr(t, "session", SID)
    assert env.http.post(f"{API}/terminal/mensaje", json={"texto": "!del\x1b[201~\r\nfin", "sesion": SID}).status_code == 200
    assert typed == ["\x15" * 40, "\x1b[200~ !del[201~\nfin\x1b[201~", "\r"]
    assert env.http.post(f"{API}/terminal/mensaje", json={"texto": "a", "sesion": "otra"}).status_code == 400
    env.http.post(f"{API}/terminal/detener")
    assert typed[-1] == "\x1b"
    monkeypatch.setattr(t, "mode", "entrar")
    assert env.http.post(f"{API}/terminal/mensaje", json={"texto": "a"}).status_code == 400

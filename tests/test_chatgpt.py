"""ChatGPT con el plan de la persona: sesion, almacenamiento, renovacion, conversacion y errores (OpenAI simulado)."""
import json
import time

import httpx
import pytest
from openai_falso import OpenAIFalso

from craix.chat import chatgpt
from craix.chat.providers import Call, ProviderError, Result


@pytest.fixture()
def ai(monkeypatch, tmp_path):
    f = OpenAIFalso()
    f.connect(chatgpt, monkeypatch.setattr)
    monkeypatch.setattr(chatgpt, "FILE", tmp_path / "chatgpt.dat")
    yield f
    f.srv.shutdown()


def visit(url):
    return httpx.get(url, follow_redirects=True, timeout=20)


def enter(acc, **k):
    acc.login(browser=lambda u: setattr(acc, "page", visit(u)), **k)
    return acc.page


def provider(acc):
    return chatgpt.ChatGPTProvider("gpt-6.2-sol", "sistema", [{"name": "ver", "description": "d", "schema": {"type": "object", "properties": {}}}], acc)


def run(p):
    out = []
    return p.step(out.append, lambda: False), "".join(out)


def test_login_store_and_logout(ai):
    acc = chatgpt.Account()
    assert "Listo" in enter(acc).text and acc.status()["sesion"] and not acc.status()["esperando"]
    q = ai.auth[0]
    assert q["client_id"] == "dynamic_agent_client" and q["agent_name_hint"] == "crAIX" and q["redirect_uri"].startswith("http://127.0.0.1:")
    assert chatgpt.PLAN in q["scope"] and q["code_challenge_method"] == "S256" and q["ext_agent_host_id"].startswith("urn:uuid:")
    disk = chatgpt.FILE.read_bytes()
    assert b"renovar" not in disk and b"acceso" not in disk                       # cifrado, no en texto plano
    assert not {"access_token", "refresh_token", "id_token"} & set(acc.status())
    assert [m["id"] for m in acc.models()] == ["gpt-6.2-sol"]
    assert acc.logout() and ai.revoked[0]["token"] == "renovar-1" and not acc.status()["sesion"]
    enter(acc)                                                                    # vuelve con el mismo registro y el mismo equipo
    assert ai.auth[1]["client_id"] == "oaiapp_1" and "agent_name_hint" not in ai.auth[1]
    assert ai.auth[1]["ext_agent_host_id"] == q["ext_agent_host_id"]


@pytest.mark.parametrize("bad", ["deny", "scope", "nonce", "state"])
def test_login_rejected(ai, bad):
    acc = chatgpt.Account()
    ai.deny, ai.scope, ai.nonce = bad == "deny", "openid" if bad == "scope" else None, "otro" if bad == "nonce" else None
    if bad == "state":
        acc.login(browser=lambda u: None)
        visit(acc._pending["redirect"] + "?code=c1&state=robado&client_id=x")
        assert acc.status()["esperando"]                      # un intento ajeno no corta ni completa el de la persona
        acc.cancel()
    else:
        enter(acc)
        assert acc.status()["problema"]
    assert not acc.status()["sesion"] and not acc.status()["esperando"]


def test_refresh_rotates_and_dead_session(ai):
    acc = chatgpt.Account()
    enter(acc)
    acc._write({**acc._read(), "expires": time.time() + 5})
    assert acc.token() == "acceso-2" and acc._read()["refresh_token"] == "renovar-2"
    ai.refresh_error = "temporarily_unavailable"
    with pytest.raises(ProviderError):
        acc.token(force=True)
    assert acc.status()["sesion"]                             # un fallo pasajero no cierra la sesion
    ai.refresh_error = "refresh_token_invalidated"
    with pytest.raises(ProviderError, match="Inicie sesión"):
        acc.token(force=True)
    assert not acc.status()["sesion"]


def test_conversation_with_tools_images_and_saving(ai):
    acc = chatgpt.Account()
    enter(acc)
    p = provider(acc)
    p.user("hola", [("image/jpeg", "QUJD")])
    ai.replies = [ai.tool("ver", a=1), ai.text("Hay un puma")]
    step, _ = run(p)
    assert step.calls == [Call("call_1", "ver", {"a": 1})]
    p.results([Result(step.calls[0], "visto", [("image/jpeg", "QUJD")])])
    step, text = run(p)
    assert text.strip() == "Hay un puma" and not step.calls and step.usd == 0
    first, second = ai.requests
    assert first["store"] is False and first["stream"] is True and first["tools"][0]["type"] == "namespace"
    assert not {"max_output_tokens", "temperature", "metadata", "previous_response_id", "truncation"} & set(first)
    assert [i["type"] for i in second["input"]] == ["message", "reasoning", "function_call", "function_call_output"]
    assert second["input"][-1]["output"][1]["image_url"] == "data:image/jpeg;base64,QUJD"
    q = provider(acc)
    q.load(json.loads(json.dumps(p.dump())))
    assert q.items == p.items


def test_errors_say_what_to_do(ai):
    acc = chatgpt.Account()
    enter(acc)
    p = provider(acc)
    p.user("x")
    limit = {"code": "subscription_sharing_usage_limit_exceeded", "message": "m"}
    ai.replies = [(429, {"error": limit}), [{"type": "response.failed", "response": {"error": limit}}], ai.text("a")[:1], (401, {"detail": "no"}), ai.text("bien")]
    for _ in range(2):                                        # antes de empezar y con la respuesta ya empezada
        with pytest.raises(ProviderError, match="límite") as e:
            run(p)
        assert e.value.link == chatgpt.USAGE
    with pytest.raises(ProviderError, match="cortó"):
        run(p)
    assert run(p)[1].strip() == "bien" and ai.n == 2          # 401: renueva una vez y sigue


def test_claude_app_file_and_which_claude_counts(tmp_path, monkeypatch):
    import zipfile
    from types import SimpleNamespace as N
    from craix.chat import claude_app
    seen = []
    monkeypatch.setattr(claude_app, "bundle", lambda real=claude_app.bundle: real(tmp_path))
    monkeypatch.setattr(claude_app, "_start", seen.append)
    monkeypatch.setattr(claude_app, "_reveal", seen.append)
    claude_app.install()
    assert seen == ["claude://", tmp_path / "crAIX.mcpb"]                # nunca se «abre» el .mcpb
    with zipfile.ZipFile(tmp_path / "crAIX.mcpb") as z:
        m = json.loads(z.read("manifest.json"))
        assert m["server"]["entry_point"] in z.namelist() and m["icon"] in z.namelist() and m["server"]["mcp_config"]["command"]
    app = lambda path: claude_app._is_app(N(exe=lambda: path))            # noqa: E731
    assert app(r"C:\Program Files\WindowsApps\Claude_20.1_x64__pzs8\app\claude.exe")
    assert not app(r"C:\Users\x\.local\bin\claude.exe") and not claude_app._is_app(None)

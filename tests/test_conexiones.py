"""crAIX se agrega solo a las IA del equipo, sin tocar lo que la persona ya tenia."""

from __future__ import annotations

import json

import pytest

from craix.agent.policy import AgentError
from craix.chat import claude_cli, conexiones as C


@pytest.fixture()
def pc(tmp_path, monkeypatch):
    claude, codex = tmp_path / "Claude", tmp_path / "codex"
    claude.mkdir()
    codex.mkdir()
    monkeypatch.setattr(C, "claude_dirs", lambda: [claude])
    monkeypatch.setattr(C, "codex_dir", lambda: codex)
    monkeypatch.setattr(claude_cli, "craix_command", lambda: [r"C:\Mis programas\crAIX\crAIX-MCP.exe"])
    return claude / "claude_desktop_config.json", codex / "config.toml"


def test_claude_keeps_what_it_had(pc):
    path, _ = pc
    assert not C.claude_added()
    path.write_text(json.dumps({"preferences": {"tema": "ñ"}, "mcpServers": {"otro": {"command": "x"}}}), encoding="utf-8")
    C.connect("claude")
    d = json.loads(path.read_text(encoding="utf-8"))
    assert d["preferences"] == {"tema": "ñ"} and set(d["mcpServers"]) == {"otro", "crAIX"} and C.claude_added()
    assert "crAIX" not in path.with_name(path.name + ".antes_de_craix").read_text(encoding="utf-8")
    before = path.stat().st_mtime_ns
    C.connect("claude")
    assert path.stat().st_mtime_ns == before                     # ya estaba: no se vuelve a escribir


def test_an_unreadable_file_is_left_alone(pc):
    path, _ = pc
    path.write_text("{ esto no es json", encoding="utf-8")
    with pytest.raises(AgentError, match="no la cambió"):
        C.connect("claude")
    assert path.read_text(encoding="utf-8") == "{ esto no es json" and not C.claude_added()


def test_claude_with_the_extension_is_not_connected_twice(pc):
    path, _ = pc
    ext = path.parent / "Claude Extensions" / "local.craix"
    ext.mkdir(parents=True)
    (ext / "manifest.json").write_text(json.dumps({"name": "craix"}), encoding="utf-8")
    C.connect("claude")
    assert C.claude_added() and not path.exists()


def test_chatgpt_gets_its_block_and_a_moved_program_is_fixed(pc):
    _, path = pc
    path.write_bytes(b'model = "x"\r\n\r\n[mcp_servers.otro]\r\ncommand = "y"\r\n')
    C.connect("chatgpt")
    text = path.read_bytes().decode()
    assert text.startswith('model = "x"\r\n\r\n[mcp_servers.otro]\r\ncommand = "y"\r\n') and C.chatgpt_added() and "\n" not in text.replace("\r\n", "")
    path.write_bytes(text.replace("Mis programas", "Otra carpeta").encode() + b'\r\n[perfil]\r\na = 1\r\n')
    assert not C.chatgpt_added()
    C.connect("chatgpt")
    text = path.read_bytes().decode()
    assert C.chatgpt_added() and text.count("[mcp_servers.crAIX]") == 1 and "Otra carpeta" not in text and text.endswith("[perfil]\r\na = 1\r\n")


def test_a_missing_program_says_what_to_do(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "claude_dirs", lambda: [])
    monkeypatch.setattr(C, "codex_dir", lambda: tmp_path / "nada")
    for app in ("claude", "chatgpt"):
        with pytest.raises(AgentError, match="una vez"):
            C.connect(app)

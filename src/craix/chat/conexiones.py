"""
Conectar crAIX con las IA de escritorio de este equipo sin que la persona escriba comandos: se agrega el servidor de crAIX a la lista
que cada programa ya tiene. Lo demas del archivo no se toca, queda una copia al lado y, si no se entiende, no se escribe.
Solo sirve para programas de este computador: crAIX no se abre a internet.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from ..agent.policy import AgentError
from . import claude_app, claude_cli

NAME = "crAIX"
CODEX = re.compile(r"(?ms)^\[mcp_servers\.\"?crAIX\"?\][^\n]*\n.*?(?=^\[|\Z)")


def claude_dirs() -> list[Path]:
    """Donde lee su configuracion la app de Claude: la instalada aparte, y la de la tienda de Windows, que usa su propia carpeta."""
    spots = [Path(os.environ["APPDATA"]) / "Claude"] if os.environ.get("APPDATA") else []
    if os.environ.get("LOCALAPPDATA"):
        spots += (Path(os.environ["LOCALAPPDATA"]) / "Packages").glob("Claude_*/LocalCache/Roaming/Claude")
    return [d for d in spots if d.is_dir()]


def codex_dir() -> Path:
    return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")


def _save(path: Path, text: str) -> None:
    try:
        if path.exists():
            shutil.copy2(path, path.with_name(path.name + ".antes_de_craix"))
        tmp = path.with_name(path.name + ".tmp_craix")
        tmp.write_text(text, encoding="utf-8", newline="")
        os.replace(tmp, path)
    except OSError:
        raise AgentError("No se pudo guardar la conexión. Cierre ese programa por completo e intente de nuevo.")


def _read(path: Path) -> dict:
    try:
        d = json.loads(path.read_text(encoding="utf-8-sig") or "{}") if path.exists() else {}
    except (OSError, ValueError):
        d = None
    if not isinstance(d, dict) or not isinstance(d.get("mcpServers", {}), dict):
        raise AgentError("crAIX no entiende la configuración de Claude en este equipo y no la cambió. Use el archivo de crAIX.")
    return d


def _wanted() -> dict:
    command, *args = claude_cli.craix_command()
    return {"command": command, "args": args}


def _extension(d: Path) -> bool:
    """crAIX ya se agrego con su archivo .mcpb: no se pone dos veces."""
    for m in d.glob("Claude Extensions/*/manifest.json"):
        try:
            if json.loads(m.read_text(encoding="utf-8")).get("name") == "craix":
                return True
        except (OSError, ValueError, AttributeError):
            continue
    return False


def claude_added() -> bool:
    try:
        return any(_extension(d) or _read(d / "claude_desktop_config.json").get("mcpServers", {}).get(NAME) == _wanted() for d in claude_dirs())
    except AgentError:
        return False


def add_claude() -> None:
    found = claude_dirs()
    if not found:
        raise AgentError("Abra la app de Claude una vez, entre con su cuenta y vuelva aquí.")
    for d in found:
        if _extension(d):
            continue
        path = d / "claude_desktop_config.json"
        data = _read(path)
        if data.get("mcpServers", {}).get(NAME) != _wanted():
            data.setdefault("mcpServers", {})[NAME] = _wanted()
            _save(path, json.dumps(data, ensure_ascii=False, indent=2))


def _codex_block() -> str:
    w = _wanted()                                            # las cadenas de JSON valen tambien en TOML
    return (f"[mcp_servers.{NAME}]\ncommand = {json.dumps(w['command'], ensure_ascii=False)}\nargs = {json.dumps(w['args'])}\n"
            "startup_timeout_sec = 60\ntool_timeout_sec = 300\n")


def _codex_text() -> str:
    path = codex_dir() / "config.toml"
    try:
        return path.read_bytes().decode("utf-8-sig") if path.exists() else ""
    except (OSError, ValueError):
        raise AgentError("crAIX no pudo leer la configuración de ChatGPT en este equipo y no la cambió.")


def chatgpt_added() -> bool:
    try:
        m = CODEX.search(_codex_text().replace("\r\n", "\n"))
    except AgentError:
        return False
    return bool(m) and any(q in m[0] for q in (json.dumps(_wanted()["command"], ensure_ascii=False), f"'{_wanted()['command']}'"))


def add_chatgpt() -> None:
    if not codex_dir().is_dir():
        raise AgentError("Abra la app de ChatGPT en este computador una vez, entre con su cuenta y vuelva aquí.")
    if chatgpt_added():
        return
    text = _codex_text()
    nl = "\r\n" if "\r\n" in text else "\n"
    text = text.replace("\r\n", "\n")
    text = CODEX.sub(lambda m: _codex_block() + "\n", text, count=1) if CODEX.search(text) else (text.rstrip("\n") + "\n\n" if text.strip() else "") + _codex_block()
    _save(codex_dir() / "config.toml", text.replace("\n", nl))


def command() -> str:
    return subprocess.list2cmdline(claude_cli.craix_command())


def state() -> dict:
    code = bool(claude_cli.executable())
    return {"comando": command(), "apps": [
        {"id": "claude", "nombre": "Claude (app de escritorio)", "instalada": claude_app.installed(), "lista": claude_added() or claude_app.connected()},
        {"id": "claude_code", "nombre": "Claude Code", "instalada": code, "lista": code and any(s["nombre"] == NAME for s in claude_cli.servers())},
        {"id": "chatgpt", "nombre": "ChatGPT (app de escritorio y Codex)", "instalada": codex_dir().is_dir(), "lista": chatgpt_added()}]}


def connect(app: str) -> dict:
    todo = {"claude": add_claude, "claude_code": lambda: claude_cli.add_server(NAME, ""), "chatgpt": add_chatgpt}.get(app)
    if not todo:
        raise AgentError("crAIX no conoce ese programa. Use «Copiar el comando».")
    todo()
    return {"ok": True}

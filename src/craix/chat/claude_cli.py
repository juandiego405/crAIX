"""
Claude Code instalado en este equipo: estado de la sesion y servidores MCP, siempre con sus comandos oficiales.

crAIX no lee, copia ni reutiliza los tokens de Claude Code, no usa `claude -p` para su propio chat y no modifica el
programa. La suscripcion personal solo se usa dentro del propio Claude Code, en la terminal integrada (terminal.py); el panel solo la dibuja (transcript.py).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from ..agent.policy import AgentError

# Variables que harian que Claude Code cobrara por uso en vez de usar la sesion iniciada. Se quitan solo del proceso hijo.
PAID_ENV = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY")
NAME = re.compile(r"[A-Za-z0-9_-]{1,64}")
_STATES = {"✔": "conectado", "✓": "conectado", "!": "requiere_sesion", "✘": "error", "✗": "error", "⏸": "por_aprobar", "⊘": "desactivado",
           "-": "sin_comprobar"}      # la carpeta de trabajo aun no se acepto como confiable en la terminal
_cache: dict[str, tuple[float, object]] = {}
_lock = threading.Lock()


def executable() -> str | None:
    found = shutil.which("claude")
    if found:
        return found
    for p in (Path.home() / ".local" / "bin" / "claude.exe", Path.home() / ".local" / "bin" / "claude"):
        if p.exists():
            return str(p)
    return None


def environment(extra: dict | None = None) -> dict:
    env = {k: v for k, v in os.environ.items() if k.upper() not in PAID_ENV}
    return {**env, **(extra or {})}


def workspace() -> Path:
    """Carpeta de trabajo neutra: Claude Code no arranca dentro de los datos de la campaña ni del programa."""
    d = Path.home() / ".craix" / "claude"
    d.mkdir(parents=True, exist_ok=True)
    return d


def run(args: list[str], timeout: float = 60) -> subprocess.CompletedProcess:
    exe = executable()
    if not exe:
        raise AgentError("Claude Code no está instalado en este equipo.")
    try:
        return subprocess.run([exe, *args], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                              env=environment(), cwd=workspace(), stdin=subprocess.DEVNULL,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise AgentError("Claude Code tardó demasiado en responder.")


def _cached(key: str, seconds: float, fresh: bool, fn):
    with _lock:
        at, value = _cache.get(key, (0.0, None))
        if fresh or not at or time.monotonic() - at > seconds:
            value = fn()
            _cache[key] = (time.monotonic(), value)
        return value


def session(fresh: bool = False) -> dict:
    """Solo lo necesario para la pantalla: ni correo, ni organizacion, ni tokens."""
    def ask():
        if not executable():
            return {"instalado": False, "sesion": False, "plan": "", "por_uso": False, "version": ""}
        version = run(["--version"], 20).stdout.strip().split(" ")[0]
        try:
            d = json.loads(run(["auth", "status"], 30).stdout)
        except ValueError:
            d = {}
        logged, method = bool(d.get("loggedIn")), d.get("authMethod") or ""
        return {"instalado": True, "sesion": logged, "plan": d.get("subscriptionType") or "",
                "por_uso": logged and method != "claude.ai", "version": version}
    return _cached("sesion", 300, fresh, ask)


# ------------------------------------------------------------------ servidores MCP de Claude Code
def parse_servers(text: str) -> list[dict]:
    out = []
    for line in text.splitlines():
        m = re.match(r"^(.+?): (.*) - ([✔✓!✘✗⏸⊘-])(?: (.*))?$", line.strip())
        if m and m.group(3) in _STATES:
            out.append({"nombre": m.group(1), "destino": _hide(m.group(2)), "estado": _STATES[m.group(3)], "detalle": (m.group(4) or "")[:160]})
    return out


def _hide(target: str) -> str:
    """Un comando o una direccion pueden llevar una clave: solo se muestra el programa o el servidor."""
    if re.match(r"https?://", target):
        return re.sub(r"[?#].*$", "", target.split(" ")[0])[:120]
    return Path(target.split(" -")[0].strip('"')).name[:80]


def servers(fresh: bool = False) -> list[dict]:
    return _cached("mcp", 60, fresh, lambda: parse_servers(run(["mcp", "list"], 90).stdout))


def craix_command() -> list[str]:
    exe = Path(sys.executable)
    if getattr(sys, "frozen", False):
        return [str(exe.with_name("crAIX-MCP.exe"))]
    return [str(exe.with_name("python.exe") if exe.name.lower() == "pythonw.exe" else exe), "-m", "craix.mcp_server"]


def _done(res: subprocess.CompletedProcess) -> None:
    _cache.pop("mcp", None)
    if res.returncode:
        raise AgentError((res.stderr or res.stdout).strip()[-300:] or "Claude Code no aceptó el cambio.")


def add_server(name: str, target: str) -> None:
    if not NAME.fullmatch(name):
        raise AgentError("El nombre solo lleva letras, números, guion y guion bajo.")
    target = target.strip()
    if name == "crAIX" and not target:
        return _done(run(["mcp", "add", "--scope", "user", name, "--", *craix_command()]))
    if re.match(r"https://|http://(127\.0\.0\.1|localhost)[:/]", target):
        return _done(run(["mcp", "add", "--scope", "user", "--transport", "http", name, target]))
    if not target or re.match(r"https?://", target):
        raise AgentError("Escriba el comando del servidor o su dirección https://…")
    import shlex
    parts = [p.strip('"') for p in shlex.split(target, posix=False)]
    _done(run(["mcp", "add", "--scope", "user", name, "--", *parts]))


def remove_server(name: str) -> None:
    if not NAME.fullmatch(name):
        raise AgentError("Ese servidor se administra desde claude.ai, no desde aquí.")
    _done(run(["mcp", "remove", "--scope", "user", name]))

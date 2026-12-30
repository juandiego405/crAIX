"""Conexion con el proceso de crAIX. Si esta cerrado, lo abre desligado de esta consola."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

from ..config import load_settings
from ..paths import project_root

# Sin proxy: 127.0.0.1 nunca debe salir por el proxy corporativo.
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class CraixError(RuntimeError):
    pass


class CraixClient:
    def __init__(self, autostart: bool = True):
        srv = load_settings().section("server")
        self.host, self.port, self.autostart = srv["host"], int(srv["port"]), autostart
        self.base: str | None = None

    # ------------------------------------------------------------------ http
    def _open(self, url: str, body: dict | None = None, timeout: float = 10):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"},
                                     method="GET" if body is None else "POST")
        with _OPENER.open(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))

    def _find(self) -> str | None:
        """crAIX usa el puerto configurado o el siguiente libre."""
        import socket
        for port in range(self.port, self.port + 20):
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.settimeout(0.3)
                if s.connect_ex((self.host, port)) != 0:
                    if port == self.port:
                        continue
                    break
            base = f"http://{self.host}:{port}"
            try:
                if self._open(base + "/api/ping", timeout=5).get("app") != "craix":
                    continue
            except (OSError, ValueError):
                continue
            try:
                self._open(base + "/api/agent/ping", timeout=10)
                return base
            except urllib.error.HTTPError as exc:
                if exc.code == 404:
                    raise CraixError("El crAIX que esta abierto es de una version sin soporte para agentes. Cierrelo (boton "
                                     "de apagado) y vuelva a intentar.")
                raise
        return None

    @staticmethod
    def _launch() -> None:
        """
        Proceso propio, sin consola y sin parentesco con el cliente MCP: cmd /c start termina enseguida, asi que
        cerrar Claude Code (que mata su arbol de procesos) no detiene el procesamiento.
        """
        if getattr(sys, "frozen", False):
            cmd = [str(project_root() / "crAIX.exe"), "--agente"]
        else:
            exe = sys.executable
            if os.name == "nt":
                win = os.path.join(os.path.dirname(exe), "pythonw.exe")
                exe = win if os.path.exists(win) else exe
            cmd = [exe, "-m", "craix", "--agente"]
        null = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL,
                "cwd": str(project_root()), "close_fds": True}
        if os.name != "nt":
            subprocess.Popen(cmd, start_new_session=True, **null)
            return
        line = 'cmd.exe /d /c start "" /b ' + subprocess.list2cmdline(cmd)
        flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
        try:
            subprocess.Popen(line, creationflags=flags | subprocess.CREATE_BREAKAWAY_FROM_JOB, **null)
        except OSError:                      # el cliente no permite salir de su grupo de procesos
            subprocess.Popen(line, creationflags=flags, **null)

    def connect(self) -> str:
        if self.base:
            try:
                self._open(self.base + "/api/agent/ping", timeout=10)
                return self.base
            except (OSError, ValueError):
                self.base = None
        self.base = self._find()
        if self.base is None and self.autostart:
            self._launch()
            for _ in range(120):
                time.sleep(0.5)
                self.base = self._find()
                if self.base:
                    break
        if self.base is None:
            raise CraixError("crAIX no esta abierto y no se pudo abrir. Abralo desde su icono y vuelva a intentar.")
        return self.base

    def _call(self, path: str, body: dict | None, timeout: float) -> dict:
        base = self.connect()
        try:
            return self._open(base + path, body, timeout)
        except urllib.error.HTTPError as exc:
            try:
                detail = json.loads(exc.read().decode("utf-8")).get("detail")
            except (ValueError, OSError):
                detail = None
            raise CraixError(str(detail or f"crAIX respondio {exc.code}")) from None
        except TimeoutError:
            raise CraixError("crAIX tardo demasiado en responder; la operacion puede seguir en curso.") from None
        except OSError as exc:
            raise CraixError(f"Se perdio la conexion con crAIX: {exc}") from None

    def ping(self) -> dict:
        return self._call("/api/agent/ping", None, 10)

    def op(self, name: str, folder: str, timeout: float = 300, **args) -> dict:
        return self._call(f"/api/agent/op/{name}", {"carpeta": folder, "args": args}, timeout)

    def human(self, action: str, **body) -> dict:
        return self._call(f"/api/agent/persona/{action}", body, 300)

"""
Terminal integrada: ejecuta el Claude Code oficial, sin modificar, en una consola real de Windows (ConPTY).

Es el modo «suscripcion»: la persona inicia sesion y conversa en el propio Claude Code. crAIX solo transporta teclas y
pantalla, no ve la contraseña (se escribe en el navegador) ni los tokens. El panel dibuja la conversacion leyendo el registro que
Claude Code guarda en este equipo (transcript.py); lo que la persona escribe alli se teclea aqui. Solo se pueden abrir los
programas de MODES; no es una consola general. El proceso sigue aunque se recargue la pagina.
"""

from __future__ import annotations

import asyncio
import json
import re
import threading
import time

from ..agent.policy import AgentError
from . import claude_cli, revisor, sessions

MODES = {"claude": [], "continuar": ["--continue"], "entrar": ["auth", "login"], "salir": ["auth", "logout"]}
KEEP = 400_000              # caracteres que se repiten al volver a abrir la pagina


class Terminal:
    def __init__(self):
        self.pty = None
        self.mode = ""
        self.session = ""           # identificador de la conversacion de Claude Code abierta
        self.buffer = ""
        self.known: set[str] = set()        # conversaciones que ya existian al abrir esta
        self._looked = 0.0
        self.listeners: set[tuple[asyncio.AbstractEventLoop, asyncio.Queue]] = set()
        self._lock = threading.Lock()

    @property
    def alive(self) -> bool:
        return bool(self.pty and self.pty.isalive())

    def status(self) -> dict:
        try:
            import winpty  # noqa: F401
            import websockets  # noqa: F401
            problem = ""
        except ImportError:
            problem = "Faltan componentes de la terminal. Ejecute instalar.bat para actualizar crAIX."
        return {"abierta": self.alive, "modo": self.mode if self.alive else "", "sesion": self.session if self.alive else "", "problema": problem}

    def open(self, mode: str, folder: str = "", model: str = "", off: list[str] = (), cols: int = 100, rows: int = 30,
             text: str = "", session: str = "", compact: int = 0, apart: bool = False) -> dict:
        """text: lo que la persona pidio en el panel; `claude "texto"` es la forma oficial de abrirlo con una instruccion.
        apart: los mosaicos los miran subagentes y no llenan la conversacion (revisor.py)."""
        if mode not in MODES:
            raise AgentError("Modo de terminal no válido.")
        problem = self.status()["problema"]
        exe = claude_cli.executable()
        if problem or not exe:
            raise AgentError(problem or "Claude Code no está instalado en este equipo.")
        if session and not sessions.valid(session):
            raise AgentError("Conversación no válida.")
        args = list(MODES[mode])
        if mode == "continuar":
            session = session or next((c["id"] for c in sessions.listing()), "")
            args = ["--resume", session] if session else args
        text = text.strip()[:8000]
        # Con un lanzador .cmd, los simbolos del texto pasarian por la consola de Windows: ahi se copia despues de abrir.
        started = bool(text) and mode in ("claude", "continuar") and claude_cli.Path(exe).suffix.lower() not in (".cmd", ".bat")
        if started:
            args.append(" " + text if text.startswith("-") else text)      # antes de las opciones: --disallowedTools toma varios valores
        if mode in ("claude", "continuar"):
            if model:
                if not claude_cli.re.fullmatch(r"[a-z0-9.-]{3,60}", model):
                    raise AgentError("Modelo no válido.")
                args += ["--model", model]
            names = ["mcp__" + claude_cli.re.sub(r"[^A-Za-z0-9_-]", "_", n) for n in off]
            # Lo que Claude quiera preguntar lo escribe en la conversacion: su cuestionario solo existe en la consola, que no se muestra.
            args += ["--disallowedTools", ",".join(["AskUserQuestion", *names])]
        if mode == "claude":
            session = sessions.new(folder, text, model)
            args += ["--session-id", session]
        elif mode == "continuar" and session:
            sessions.note(session, oculta=False, **({"carpeta": folder} if folder else {}))
        self.known = set(sessions.transcripts())
        from winpty import PtyProcess
        env = claude_cli.environment({"CRAIX_PROYECTO": folder, "CRAIX_AGENTE_MODELO": model} if folder else {})
        if compact and mode in ("claude", "continuar"):          # cada consulta reenvia la conversacion: resumirla antes gasta menos
            env.setdefault("CLAUDE_CODE_AUTO_COMPACT_WINDOW", str(max(100_000, compact)))
        if mode in ("claude", "continuar"):
            env.update(revisor.prepare(apart), CRAIX_PANEL="1")     # las autorizaciones y aprobaciones son botones del panel (mcp_server)
        with self._lock:
            self.close()
            self.buffer, self.mode, self.session = "", mode, session if mode in ("claude", "continuar") else ""
            self.pty = PtyProcess.spawn([exe, *args], cwd=str(claude_cli.workspace()), env=env,
                                        dimensions=(max(5, min(rows, 200)), max(20, min(cols, 400))))
            threading.Thread(target=self._read, args=(self.pty,), name="craix-terminal", daemon=True).start()
        self._send({"t": "nueva"})
        return {"enviado": started, "sesion": self.session}

    def _read(self, pty) -> None:
        while True:
            try:
                text = pty.read(8192)
            except (EOFError, OSError):
                break
            if pty is self.pty and text:
                self.buffer = (self.buffer + text)[-KEEP:]
                self._send({"t": "s", "d": text})
        if pty is self.pty:
            claude_cli._cache.pop("sesion", None)
            self._send({"t": "fin", "modo": self.mode})

    def _send(self, msg: dict) -> None:
        for loop, q in list(self.listeners):
            try:
                loop.call_soon_threadsafe(q.put_nowait, msg)
            except RuntimeError:
                self.listeners.discard((loop, q))

    def write(self, text: str) -> None:
        if self.alive:
            self.pty.write(text)

    def say(self, text: str, session: str = "") -> None:
        """Escribe un mensaje en el cuadro de Claude Code y lo envia, como si se pegara y se pulsara Intro."""
        if not self.alive or self.mode not in ("claude", "continuar") or (session and session != self.session):
            raise AgentError("Esa conversación con Claude está cerrada.")
        text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]", "", text.replace("\r\n", "\n").replace("\r", "\n")).strip()[:50_000]
        if not text:
            return
        if text.startswith("!"):                    # en Claude Code, «!» al comienzo ejecuta un comando del equipo
            text = " " + text
        with self._lock:
            self.write("\x15" * 40)                 # Ctrl+U: quita lo que hubiera quedado escrito a medias
            time.sleep(0.15)
            self.write(f"\x1b[200~{text}\x1b[201~")
            time.sleep(0.5)                         # Claude Code recibe lo pegado (y lee las imagenes) antes del Intro
            self.write("\r")

    def ai(self) -> str:
        """Modelo que esta respondiendo en la conversacion abierta, segun el registro de Claude Code. Vacio si no se sabe."""
        try:
            with open(sessions.path(self.session), "rb") as fh:
                fh.seek(max(0, fh.seek(0, 2) - 400_000))
                found = re.findall(rb'"model":\s*"(claude-[a-z0-9.-]{3,60})"', fh.read())
        except (OSError, ValueError):
            return ""
        return found[-1].decode() if found else ""

    def interrupt(self) -> None:
        self.write("\x1b")

    def moved(self) -> str:
        """`/clear` hace que Claude Code siga en una conversacion nueva, con otro identificador: devuelve cual, una vez."""
        if time.monotonic() - self._looked < 2:
            return ""
        self._looked, now = time.monotonic(), sessions.transcripts()
        new = [s for s, at in now.items() if s not in self.known and s != self.session and at > now.get(self.session, 0)]
        if not new or self.session not in now:
            return ""
        old, sid = self.session, max(new, key=now.get)
        self.known.add(old)
        self.session = sid
        note = sessions.info(old)
        sessions.note(sid, titulo="", carpeta=note.get("carpeta", ""), modelo=note.get("modelo", ""))
        return sid

    def resize(self, cols: int, rows: int) -> None:
        if self.alive:
            self.pty.setwinsize(max(5, min(int(rows), 200)), max(20, min(int(cols), 400)))

    def close(self) -> None:
        """Cierra solo el proceso que abrio esta terminal."""
        pty, self.pty = self.pty, None
        if pty and pty.isalive():
            pty.terminate(force=True)

    async def attach(self, ws) -> None:
        me = (asyncio.get_running_loop(), asyncio.Queue())
        self.listeners.add(me)
        await ws.send_text(json.dumps({"t": "estado", "abierta": self.alive, "modo": self.mode, "sesion": self.session, "d": self.buffer}))

        async def pump():
            while True:
                await ws.send_text(json.dumps(await me[1].get()))
        task = asyncio.create_task(pump())
        try:
            while True:
                m = json.loads(await ws.receive_text())
                if m.get("t") == "e":
                    await asyncio.to_thread(self.write, str(m.get("d", ""))[:200_000])
                elif m.get("t") == "r":
                    self.resize(m.get("c", 100), m.get("f", 30))
        finally:
            task.cancel()
            self.listeners.discard(me)

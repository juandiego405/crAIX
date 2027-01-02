"""
La conversacion de Claude Code, dibujada como la del chat.

Claude Code sigue siendo el programa oficial en su consola (terminal.py). Aqui solo se lee, en este equipo, el registro que
el mismo guarda de cada conversacion y se convierte en los mismos eventos del chat (service.py): mensajes, pasos, imagenes,
propuestas y archivos. No se envia a ninguna parte, no se copia y no se tocan credenciales.

El formato del registro es interno de Claude Code y puede cambiar: lo que no se reconoce se omite, y la terminal siempre queda
disponible.
"""

from __future__ import annotations

import base64
import json
import re
import secrets
import threading
import time
from pathlib import Path

from ..agent.policy import _key
from . import consumo, sessions
from .providers import Call, Result
from .tools import files_of, places_of, proposals_of

OWN = "mcp__crAIX__"
SILENT = {"ToolSearch", "TodoWrite", "TaskCreate", "TaskUpdate", "TaskList", "TaskGet"}      # organizacion interna de Claude
PATH = re.compile(r'"([A-Za-z]:\\[^"\n]+\.\w{2,5})"')
SEEN = re.compile(r"\[Image #\d+\]\s*|\[Image: source: [^\]]*\]\s*")
STOPPED = "[Request interrupted by user"


class Transcript:
    """Tiene la misma forma que una Conversation para poder transmitirla con Chat.stream."""

    closed = False
    running = False

    def __init__(self, sid: str, terminal, follow: bool = True):
        self.id, self.terminal, self.follow = sid, terminal, follow      # follow: es el que se ve en pantalla y sigue a Claude si cambia de conversacion
        self.edge, self._lock = threading.Lock(), threading.Lock()
        self._reset()

    def _reset(self) -> None:
        self.boot = secrets.token_hex(3)
        self.folder = sessions.info(self.id).get("carpeta", "")
        self.project = self.folder                  # campaña que Claude tiene abierta: puede ser otra
        self.offset = 0
        self.busy = False
        self.halt = 0.0                             # cuando la persona pulso «Detener»
        self.calls: dict[str, Call] = {}
        self.parents: dict[str, str] = {}
        self.asked: list[tuple[str, int]] = []      # mensajes de la persona: identificador y en que evento estan
        self.pictures: list[tuple[int, int, int]] = []     # donde esta cada imagen en el registro; no se copian
        self.used: dict[str, dict] = {}             # tokens de cada respuesta
        self.size = 0                               # tamaño de la conversacion: lo que se reenvia en cada consulta
        self.events: list[dict] = []
        self.emit("inicio", id=self.id, carpeta=self.folder, proveedor="claude_code", modelo="")

    def emit(self, kind: str, **data) -> None:
        self.events.append({"tipo": kind, **data})

    # ------------------------------------------------------------------ lectura
    def refresh(self) -> None:
        """Lee lo nuevo. Se llama varias veces por segundo: si no hay nada, solo mira el tamaño del archivo."""
        with self._lock, self.edge:
            path = sessions.path(self.id)
            size = path.stat().st_size if path.exists() else 0
            if size < self.offset:
                self._reset()
            if size > self.offset:
                self._read(path)
            mine = self.terminal.alive and self.terminal.session == self.id
            # Si se detiene antes de que Claude escriba algo, el registro no lo dice.
            if self.busy and self.halt and time.monotonic() - self.halt > 1.5:
                self.emit("aviso", texto="Detenido. Lo que ya quedó registrado se conserva.")
                self._end()
            if self.busy and not mine:              # se cerro a mitad de una respuesta
                self._end()
            if mine and self.follow and (new := self.terminal.moved()):
                self.emit("sigue", id=new)

    def _read(self, path: Path) -> None:
        with open(path, "rb") as fh:
            fh.seek(self.offset)
            for line in fh:
                if not line.endswith(b"\n"):        # Claude Code la esta escribiendo
                    break
                at, self.offset = self.offset, self.offset + len(line)
                try:
                    row = json.loads(line)
                    if isinstance(row, dict):
                        self._row(row, at)
                except (ValueError, TypeError, AttributeError, KeyError):
                    continue

    def image(self, n: int) -> bytes:
        if not 0 <= n < len(self.pictures):
            raise ValueError("Imagen no encontrada")
        at, i, j = self.pictures[n]
        with open(sessions.path(self.id), "rb") as fh:
            fh.seek(at)
            block = json.loads(fh.readline())["message"]["content"][i]
        return base64.b64decode((block if j < 0 else block["content"][j])["source"]["data"])

    # ------------------------------------------------------------------ cada renglon del registro
    def _row(self, row: dict, at: int) -> None:
        if row.get("uuid"):
            self.parents[row["uuid"]] = row.get("parentUuid") or row.get("logicalParentUuid") or ""
        if row.get("type") == "assistant":
            self._spend(row.get("message") or {}, not row.get("isSidechain"))
        if row.get("isSidechain") or row.get("isMeta"):
            return
        kind, content = row.get("type"), (row.get("message") or {}).get("content")
        if kind == "system":
            if row.get("subtype") == "turn_duration":
                self._end()
            elif row.get("subtype") == "compact_boundary":
                m = row.get("compactMetadata") or {}
                was, self.size = int(m.get("preTokens") or 0), int(m.get("postTokens") or 0)
                mil = lambda n: f"{round(n / 1000)} mil"                                                     # noqa: E731
                self.emit("aviso", compacto=True, texto="Claude resumió lo anterior" + (f": de {mil(was)} a {mil(self.size)} tokens." if was and self.size else ".")
                          + " Aquí sigue viendo todo; las decisiones están guardadas en crAIX.")
                self._total()
        elif kind == "attachment":
            a = row.get("attachment") or {}
            if a.get("type") == "queued_command" and (a.get("origin") or {}).get("kind", "human") == "human":
                self._said(row, at, a.get("prompt"))
        elif kind == "assistant":
            self._answer(row, content)
        elif kind == "user" and not row.get("isCompactSummary"):
            blocks = content if isinstance(content, list) else []
            results = [(i, b) for i, b in enumerate(blocks) if isinstance(b, dict) and b.get("type") == "tool_result"]
            for i, b in results:
                self._result(b, i, at)
            if not results:
                self._said(row, at, content)

    def _said(self, row: dict, at: int, content) -> None:
        blocks = content if isinstance(content, list) else [{"type": "text", "text": content or ""}]
        text = "\n".join(b.get("text") or "" for b in blocks if b.get("type") == "text").strip()
        if text.startswith(STOPPED):
            if self.busy:
                self.emit("aviso", texto="Detenido. Lo que ya quedó registrado se conserva.")
            return self._end()
        if (row.get("origin") or {}).get("kind", "human") != "human" or text.startswith("<"):
            if text.startswith("<task-notification"):       # termino algo en segundo plano y Claude sigue solo
                self.busy = True
                self.emit("pensando")
            return
        files = [{"nombre": Path(p).name, "vista": True} for p in PATH.findall(text)]
        for i, b in enumerate(blocks):
            if b.get("type") == "image" and row.get("type") == "user":
                files.append({"nombre": "Imagen", "imagen": self._picture(at, i, -1)})
        text = SEEN.sub("", PATH.sub("", text)).strip()
        if not text and not files:
            return
        self._cut(row.get("uuid", ""))
        self.asked.append((row.get("uuid", ""), len(self.events)))
        self.busy = True
        self.emit("persona", texto=text, **({"adjuntos": files} if files else {}))

    def _cut(self, uid: str) -> None:
        """Si la persona volvio a un mensaje anterior (/rewind), lo que seguia ya no es parte de la conversacion."""
        line, x = set(), self.parents.get(uid, "")
        while x and x not in line:
            line.add(x)
            x = self.parents.get(x, "")
        if not line:
            return
        for n, (old, start) in enumerate(self.asked):
            if old not in line:
                self.asked, self.events, self.boot = self.asked[:n], self.events[:start], secrets.token_hex(3)
                self._total()                       # lo gastado ya se gasto
                return

    def _spend(self, msg: dict, main: bool = True) -> None:
        """Una respuesta ocupa varios renglones y todos repiten la misma cifra: cuenta una vez."""
        used, mid = consumo.claude_code(msg), msg.get("id")
        if used and mid and self.used.get(mid) != used:
            self.used[mid] = used
            if main:
                self.size = used["entrada"] + used["salida"]
            self._total()

    def _total(self) -> None:
        if self.used:
            self.emit("uso", usd=0, tamano=self.size, consumo={k: sum(u[k] for u in self.used.values()) for k in consumo.FIELDS})

    def _answer(self, row: dict, content) -> None:
        msg = row["message"]
        for b in content if isinstance(content, list) else []:
            if b.get("type") == "text" and (b.get("text") or "").strip():
                if row.get("isApiErrorMessage"):
                    self.emit("error", texto=b["text"])
                    self._end()
                    continue
                self._work()
                self.emit("texto", texto=b["text"].strip() + "\n\n")
                if msg.get("stop_reason") in ("end_turn", "stop_sequence", "max_tokens", "refusal"):
                    self._end()
            elif b.get("type") == "tool_use" and b.get("name") not in SILENT:
                self._work()
                name, args = b["name"].removeprefix(OWN), b.get("input") or {}
                self.calls[b["id"]] = Call(b["id"], name, args)
                if name == "open_project" and args.get("carpeta"):
                    self.project = str(args["carpeta"])
                brief = json.dumps(args, ensure_ascii=False)
                self.emit("herramienta", id=b["id"], nombre=name, argumentos=args if len(brief) < 3000 else {"resumen": brief[:3000] + "…"})

    def _result(self, b: dict, i: int, at: int) -> None:
        call = self.calls.pop(b.get("tool_use_id"), None)
        if call is None:
            return
        body = b.get("content")
        parts = body if isinstance(body, list) else [{"type": "text", "text": body or ""}]
        text = next((p.get("text") or "" for p in parts if p.get("type") == "text"), "")
        r = Result(call, text, error=bool(b.get("is_error")))
        here = bool(self.folder) and _key(self.project) == _key(self.folder)
        made = files_of(r) if here else []
        shown = [] if any(n.endswith(".png") for n in made) else [
            self._picture(at, i, j) for j, p in enumerate(parts) if p.get("type") == "image"]
        self.emit("resultado", id=call.id, error=text[:400] if r.error else "", imagenes=shown,
                  lugares=places_of(r) if here else [], **({"fotos": self._sent(call)} if call.name == "SendUserFile" and not r.error else {}))
        for pid in proposals_of(r) if here else []:
            self.emit("propuesta", id=pid)
        for name in made:
            self.emit("archivo", nombre=name, **({"anexo": True} if name != made[0] and name.endswith(".csv") else {}))

    def _sent(self, call: Call) -> list[str]:
        """Fotos de la campaña que Claude le muestra a la persona: las sirve crAIX, por su ruta dentro de la carpeta."""
        out = []
        for f in call.args.get("files") or []:
            try:
                p = Path(str(f)).resolve().relative_to(Path(self.folder).resolve())
            except ValueError:
                continue
            if self.folder and p.suffix.lower() in (".jpg", ".jpeg", ".png"):
                out.append(p.as_posix())
        return out

    def _picture(self, at: int, i: int, j: int) -> int:
        self.pictures.append((at, i, j))
        return len(self.pictures) - 1

    def _work(self) -> None:
        if not self.busy:
            self.busy = True
            self.emit("pensando")

    def _end(self) -> None:
        self.halt = 0.0
        if self.busy:
            self.busy = False
            self.emit("fin", estado="listo")

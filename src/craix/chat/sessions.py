"""
Historial de las conversaciones con Claude Code (la terminal integrada).

Las conversaciones las guarda el propio Claude Code; crAIX solo anota el identificador que le asigna al abrirlas
(`claude --session-id`), con titulo y campaña, y las reabre con `claude --resume`. Su contenido solo se lee, en este equipo,
para dibujar la conversacion que la persona abre (transcript.py).
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import threading
import uuid
from pathlib import Path

from . import claude_cli, consumo, history

ID = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")
_lock = threading.Lock()
_read: dict[Path, tuple[int, dict]] = {}        # hasta donde se leyo cada registro y que gasto cada respuesta


def valid(sid: str) -> bool:
    return bool(ID.fullmatch(sid or ""))


def _file() -> Path:
    return history.ROOT.parent / "claude_sesiones.json"


def _notes() -> dict:
    try:
        return json.loads(_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def note(sid: str, **data) -> None:
    with _lock:
        notes = _notes()
        notes[sid] = {**notes.get(sid, {}), **data}
        history._write(_file(), history._dump(notes))


def new(folder: str, text: str, model: str) -> str:
    sid = str(uuid.uuid4())
    note(sid, titulo=" ".join(text.split())[:80], carpeta=folder, modelo=model, creada=dt.datetime.now().isoformat(timespec="seconds"))
    return sid


def info(sid: str) -> dict:
    return _notes().get(sid, {})


def _place() -> Path:
    base = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"
    return base / re.sub(r"[^A-Za-z0-9]", "-", str(claude_cli.workspace()))


def path(sid: str) -> Path:
    if not valid(sid):
        raise ValueError("Conversación no válida.")
    return _place() / f"{sid}.jsonl"


def transcripts() -> dict[str, float]:
    return {f.stem: f.stat().st_mtime for f in _place().glob("*.jsonl") if valid(f.stem)}


def _spent_in(path: Path) -> dict[str, tuple[str, str, dict]]:
    """Respuesta -> (dia, modelo, tokens). Solo lee lo nuevo. Una respuesta ocupa varios renglones con la misma cifra."""
    offset, found = _read.get(path, (0, {}))
    if path.stat().st_size < offset:
        offset, found = 0, {}
    with open(path, "rb") as fh:
        fh.seek(offset)
        for line in fh:
            if not line.endswith(b"\n"):
                break
            offset += len(line)
            if b'"usage"' not in line or b'"assistant"' not in line:
                continue
            try:
                row = json.loads(line)
                msg = row["message"]
                if row["type"] == "assistant" and (used := consumo.claude_code(msg)):
                    day = dt.datetime.fromisoformat(row["timestamp"].replace("Z", "+00:00")).astimezone().date().isoformat()
                    found[msg["id"]] = (day, msg.get("model") or "", used)
            except (ValueError, TypeError, AttributeError, KeyError):
                continue
    _read[path] = (offset, found)
    return found


def spent(days: int = 30) -> dict[str, dict]:
    """Tokens de Claude Code dentro de crAIX, por dia y modelo, con los de las tareas que encarga a otros agentes."""
    since, seen, out = dt.datetime.now().timestamp() - (days + 1) * 86400, {}, {}
    with _lock:
        for f in _place().rglob("*.jsonl"):
            try:
                if f.stat().st_mtime >= since:
                    seen.update(_spent_in(f))          # una conversacion bifurcada repite respuestas: cuentan una vez
            except OSError:
                continue
    for day, model, used in seen.values():
        rows = out.setdefault(day, {})
        rows[f"claude_code|{model}"] = consumo.plus(rows.get(f"claude_code|{model}"), used)
    return out


def listing(active: str = "") -> list[dict]:
    """Tambien las que se abrieron sin que crAIX les diera identificador (versiones anteriores, /clear)."""
    if not claude_cli.executable():
        return []
    notes, out = _notes(), []
    for sid, at in transcripts().items():
        n, when = notes.get(sid, {}), dt.datetime.fromtimestamp(at)
        if n.get("oculta") and sid != active:
            continue
        out.append({"id": sid, "titulo": n.get("titulo") or f"Del {when:%d/%m, %H:%M}", "carpeta": n.get("carpeta", ""),
                    "proveedor": "claude_code", "modelo": n.get("modelo", ""), "en_curso": sid == active,
                    "actualizada": when.isoformat(timespec="seconds")})
    return sorted(out, key=lambda c: c["actualizada"], reverse=True)

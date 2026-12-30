"""
Conversaciones guardadas en este equipo (~/.craix/chats), una carpeta por conversacion:
  ficha.json     titulo, campaña, IA, gasto
  eventos.json   lo que se ve en pantalla
  ia.json.gz     historial en el formato del proveedor, con las instrucciones y herramientas con que empezo: para
                 continuarla hay que reenviar exactamente lo mismo
  imagenes/      lo que miro la IA

No contiene claves. Borrar una conversacion borra su carpeta; las propuestas registradas en la campaña se conservan.
"""

from __future__ import annotations

import gzip
import json
import logging
import re
import shutil
from pathlib import Path

ROOT = Path.home() / ".craix" / "chats"
log = logging.getLogger("craix.chat")


def folder(cid: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{8}", cid or ""):
        raise ValueError("Conversación no válida.")
    return ROOT / cid


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)


def _dump(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=False).encode("utf-8")


def compact(events: list[dict]) -> list[dict]:
    """Une los pedazos de texto seguidos: la transmision llega palabra por palabra."""
    out: list[dict] = []
    for e in events:
        if e["tipo"] == "texto" and out and out[-1]["tipo"] == "texto":
            out[-1] = {**out[-1], "texto": out[-1]["texto"] + e["texto"]}
        elif e["tipo"] == "uso" and out and out[-1]["tipo"] == "uso":
            out[-1] = e
        else:
            out.append(e)
    return out


def save_card(cid: str, card: dict) -> None:
    _write(folder(cid) / "ficha.json", _dump(card))


def save(cid: str, card: dict, events: list[dict], ai: dict | None) -> None:
    save_card(cid, card)
    _write(folder(cid) / "eventos.json", _dump(compact(events)))
    if ai is not None:
        _write(folder(cid) / "ia.json.gz", gzip.compress(_dump(ai), 5))


def cards() -> list[dict]:
    out = []
    for f in ROOT.glob("*/ficha.json"):
        try:
            out.append(json.loads(f.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            log.warning("Conversación ilegible: %s", f.parent.name)
    return sorted(out, key=lambda c: c.get("actualizada", ""), reverse=True)


def card(cid: str) -> dict:
    return json.loads((folder(cid) / "ficha.json").read_text(encoding="utf-8"))


def events(cid: str) -> list[dict]:
    return json.loads((folder(cid) / "eventos.json").read_text(encoding="utf-8"))


def ai_state(cid: str) -> dict | None:
    p = folder(cid) / "ia.json.gz"
    return json.loads(gzip.decompress(p.read_bytes())) if p.exists() else None


def add_image(cid: str, n: int, data: bytes) -> None:
    _write(folder(cid) / "imagenes" / str(n), data)


def image(cid: str, n: int) -> bytes:
    return (folder(cid) / "imagenes" / str(int(n))).read_bytes()


def delete(cid: str) -> None:
    d = folder(cid)
    if (d / "ficha.json").exists():
        shutil.rmtree(d)

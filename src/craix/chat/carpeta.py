"""
«Quiero procesar esta campaña C:\\...»: la direccion que la persona escribe en el chat se abre como carpeta madre antes de que
la IA lea el mensaje, sin gastar consultas.

Abrirla la autoriza, como «Examinar»: por eso solo cuenta lo que la persona escribio en el cuadro, nunca lo que diga la IA. Si no es
claro que quiera cambiar de campaña, la pantalla se lo pregunta.
"""

from __future__ import annotations

import re
from pathlib import Path

from ..agent import policy

START = re.compile(r"(?<![\w/\\])[A-Za-z]:[\\/]")           # sin rutas de red: abrirlas envia la cuenta de Windows al otro equipo
QUOTES = {'"': '"', "'": "'", "«": "»", "“": "”", "`": "`"}
TAIL = " \t.,;:!?)»”'\"`"
WANT = re.compile(r"\b(proces|abr[aeií]|trabaj|us[aeá]|cambi|pas[aeá]|pon|coloc|carg|seleccion|revis|identific|analiz|campañ|campan|carpeta|"
                  r"empe[zc]|empie[zc]|inici|continu|sig[ua])", re.I)
OTHER = re.compile(r"\b(compar|guard|export|adjunt|copi|muev|mover|descarg|busca)|\bno\s+(l[ao]s?\s+)?(quier|proces|abr|us|toqu|cambi|trabaj|revis)", re.I)


def _is_dir(p: str) -> bool:
    try:
        return Path(p).is_dir()
    except (OSError, ValueError):
        return False


def _exists(text: str) -> tuple[str, int]:
    """La carpeta con que empieza `text` y donde termina. Los nombres llevan espacios: se prueba de lo mas largo a lo mas corto."""
    sep = text[2]
    ends = [m.start() for m in re.finditer(r"(?=[\s.,;:!?)»”'\"`])", text) if m.start() > 2] + [len(text)]
    for end in reversed(ends):
        rest = text[end:]
        if rest.startswith(sep) or (sep == "\\" and sep in rest):     # se quedaria con una carpeta de mas arriba
            continue
        if text[:end] == text[:end].rstrip(" .") and _is_dir(text[:end]):
            return text[:end], end
    return "", 0


def find(text: str) -> tuple[list[str], list[str], str]:
    """Carpetas que existen, direcciones que no, y el mensaje sin ellas."""
    found, missing, rest, at = [], [], "", 0
    while m := START.search(text, at):
        i = m.start()
        rest += text[at:i]
        line = re.split(r"[\r\n]", text[i:i + 600], maxsplit=1)[0]
        close = line.find(QUOTES[text[i - 1]]) if i and text[i - 1] in QUOTES else -1
        if close > 0:
            line = line[:close]
        elif nxt := START.search(line, 3):
            line = line[:nxt.start()]
        path, end = (line, len(line)) if close > 0 and _is_dir(line) else _exists(line)
        if path:
            found.append(path)
        else:
            missing.append(line.rstrip(TAIL))
            end = len(line)
        at = i + max(end, 3)
    return found, missing, rest + text[at:]


def look(svc, text: str, current: str = "") -> dict:
    """Que campaña nombra el mensaje. `clara`: se abre de una vez. `aviso`: por que no se puede."""
    found, missing, rest = find(text)
    clear = not OTHER.search(rest) and (bool(WANT.search(rest)) or not re.search(r"\w", rest))
    here = policy._key(current) if current else None
    found = list({policy._key(f): f for f in found}.values())
    if any(policy._key(f) == here for f in found) or len(found) > 1:
        return {}                                               # ya esta abierta, o nombra varias: lo resuelve la conversacion
    if not found:
        lost = [p for p in missing if not re.search(r"\.\w{2,5}\b", p)]
        return {"aviso": f"No encuentro esta carpeta: {lost[0]}. Revise la dirección."} if clear and lost else {}
    path = Path(found[0])
    if path == Path(path.anchor) or policy._key(path) == policy._key(Path.home()):
        return {"aviso": "Esa dirección es un disco completo o su carpeta de usuario. Escriba la de la campaña."} if clear else {}
    media = lambda c: len(c.pending_videos) + len(c.pending_images) + c.processed_videos + c.processed_images      # noqa: E731
    try:
        cams = [c for c in svc.folders.scan(path) if media(c)]
        loose = bool(svc.folders.list_videos(path) or svc.folders.list_images(path))
    except OSError:
        return {"aviso": f"No se puede leer la carpeta {path}."} if clear else {}
    if not cams:
        why = f"«{path.name}» es una sola cámara. Escriba la dirección de la carpeta que la contiene: {path.parent}" if loose else \
            f"En «{path.name}» no hay cámaras con fotos o videos. Escriba la carpeta madre, la que tiene una subcarpeta por cámara."
        return {"aviso": why} if clear else {}
    return {"carpeta": str(path), "nombre": path.name, "clara": clear, "camaras": len(cams),
            "pendientes": sum(len(c.pending_videos) + len(c.pending_images) for c in cams)}


def go(svc, text: str, current: str = "", sure: bool = False) -> dict:
    from ..api.folder_picker import save_last_folder
    r = look(svc, text, current)
    if r.get("carpeta") and (r["clara"] or sure):
        r["carpeta"] = policy.authorize(r["carpeta"])
        save_last_folder(r["carpeta"])                          # si crAIX no esta a la vista, se abre en esta campaña
        r["abierta"] = True
    return r

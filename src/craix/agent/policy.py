"""
Permisos del agente: modo de autonomia, carpetas autorizadas y que decisiones exigen siempre a una persona.

Las carpetas autorizadas quedan en config/agente_carpetas.json. Una carpeta que la persona ya abrio en la interfaz
(ultima carpeta o campaña registrada) cuenta como autorizada; cualquier otra la autoriza una persona, nunca el agente.
"""

from __future__ import annotations

import json
import os
import re
import threading
from pathlib import Path

from ..config import Settings
from ..review.service import ReviewError

MODES = ("consulta", "propuesta", "ejecucion")
FILE = "agente_carpetas.json"
AI_PREFIX = "IA · "
_lock = threading.Lock()
# Donde esta exactamente cada camara no sale del equipo: ni en respuestas ni al leer un archivo ya exportado.
SECRET = re.compile(r"^(lat|lon|latitud|longitud|latitude|longitude|este|norte|x|y|original|punto|puntos|centro|coordenadas?|.*coordinates?|"
                    r"decimal(latitude|longitude)|verbatim.*(latitude|longitude)|footprintwkt|evidencia|conflictos|sitios_gps)$", re.I)
HIDDEN = "[oculta: solo se ve en crAIX]"


def without_places(value):
    """Lo que se le devuelve al modelo: sin coordenadas y sin listas enormes."""
    if isinstance(value, dict):
        return {k: HIDDEN if SECRET.match(str(k)) and v not in (None, "", []) else without_places(v) for k, v in value.items() if not str(k).startswith("_")}
    if isinstance(value, (list, tuple)):
        rows = [without_places(v) for v in value[:60]]
        return rows + [f"… y {len(value) - 60} mas"] if len(value) > 60 else rows
    return value[:600] if isinstance(value, str) else value


class AgentError(ReviewError):
    pass


def _config_dir() -> Path:
    from ..ecology.service import EcologyService
    return EcologyService.config_dir()


def _key(p: Path | str) -> Path:
    return Path(os.path.normcase(str(Path(p).expanduser().resolve())))


# ------------------------------------------------------------------ carpetas
def _own_list() -> list[str]:
    try:
        return list(json.loads((_config_dir() / FILE).read_text(encoding="utf-8")).get("carpetas") or [])
    except (OSError, ValueError):
        return []


def authorized_folders() -> list[str]:
    from ..api.folder_picker import load_last_folder
    from ..ecology import registry
    out = _own_list()
    out += [c["carpeta"] for c in registry.load(_config_dir())["campanas"]
            if c.get("carpeta") and c.get("estado_registro", "activa") == "activa"]
    last = load_last_folder()
    if last:
        out.append(last)
    return list(dict.fromkeys(out))


def is_authorized(folder: Path) -> bool:
    f = _key(folder)
    for a in authorized_folders():
        base = _key(a)
        if f == base or base in f.parents:
            return True
    return False


def authorize(folder: str) -> str:
    """Solo la llama una persona (interfaz, consola o confirmacion en el cliente MCP)."""
    p = Path(folder.strip().strip('"')).expanduser()
    if not p.is_dir():
        raise AgentError(f"La carpeta no existe: {p}")
    p = p.resolve()
    if p == Path(p.anchor) or p == Path.home().resolve():
        raise AgentError("Autorice la carpeta de las camaras trampa, no un disco completo ni la carpeta de usuario.")
    with _lock:
        items = _own_list()
        if _key(p) not in {_key(i) for i in items}:
            items.append(str(p))
            path = _config_dir() / FILE
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"carpetas": items}, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(path)
    return str(p)


# ------------------------------------------------------------------ autonomia
class Policy:
    def __init__(self, settings: Settings):
        self.settings = settings

    @property
    def cfg(self) -> dict:
        return self.settings.section("agente")

    @property
    def mode(self) -> str:
        m = str(self.cfg.get("modo", "propuesta")).strip().lower()
        return m if m in MODES else "consulta"        # un valor mal escrito nunca da mas permisos

    def set_mode(self, mode: str) -> str:
        if mode not in MODES:
            raise AgentError("Modo no valido: consulta, propuesta o ejecucion.")
        from ..config import save_value
        save_value(self.settings, "agente", "modo", mode)
        return mode

    def require(self, level: str, what: str) -> None:
        if MODES.index(self.mode) < MODES.index(level):
            raise AgentError(f"{what} requiere el modo «{level}» y crAIX esta en modo «{self.mode}». Lo cambia una "
                             "persona en http://127.0.0.1:8765/agente o en config/settings.yaml (agente.modo).")

    def folder(self, value: str) -> Path:
        if not (value or "").strip():
            raise AgentError("Falta la carpeta del proyecto: abra uno con open_project.")
        p = Path(value.strip().strip('"')).expanduser()
        if not p.is_dir():
            raise AgentError(f"La carpeta no existe o no es accesible: {p}")
        if not is_authorized(p):
            raise AgentError(f"CARPETA_NO_AUTORIZADA: una persona debe autorizar {p} (en "
                             "http://127.0.0.1:8765/agente, o abriendola una vez en crAIX).")
        return p

    def auto_approves(self, kind: str, critical: bool) -> bool:
        return self.mode == "ejecucion" and not critical and kind in (self.cfg.get("auto_aprobar") or [])


def conservation_reasons(taxon) -> list[str]:
    """Por que un taxon necesita validacion humana segun la lista nacional de especies amenazadas (MADS)."""
    from ..ecology.taxa import mads_lookup
    if taxon is None or taxon.nivel != "especie":
        return []
    hit = mads_lookup([taxon.nombre_cientifico])
    if hit.get("amenazada"):
        return [f"especie amenazada ({hit['categoria']}, lista MADS): {taxon.nombre_cientifico}"]
    if hit.get("estado") == "fuente no configurada":
        return ["sin lista de especies amenazadas cargada: no se puede descartar interes de conservacion"]
    return []

"""
La app de Claude (escritorio) conectada a crAIX: la persona conversa en la app oficial con su propio plan y crAIX muestra en
vivo lo que hace. crAIX solo le entrega una extension (.mcpb, formato oficial) que ella acepta en la propia app.
"""

from __future__ import annotations

import json
import os
import subprocess
import zipfile
from pathlib import Path

from .. import __version__
from ..agent.policy import AgentError
from .claude_cli import craix_command


def installed() -> bool:
    if os.name != "nt":
        return False
    import winreg
    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, "claude"))
        return True
    except OSError:
        return False


def connected() -> bool:
    """La app tiene abierto ahora el servidor de crAIX. Claude Code (la terminal) tambien se llama claude.exe: no cuenta."""
    import psutil
    for p in psutil.process_iter(["name"]):
        if not (p.info["name"] or "").lower().startswith(("python", "craix-mcp")):
            continue
        try:
            line = " ".join(p.cmdline()).lower()
            if ("craix.mcp_server" in line or "craix-mcp" in line) and _is_app(p.parent()):
                return True
        except (psutil.Error, OSError):
            continue
    return False


def _is_app(p) -> bool:
    path = p.exe().replace("/", "\\").lower() if p else ""
    return path.endswith("\\claude.exe") and ("\\windowsapps\\claude_" in path or "\\anthropicclaude\\" in path)


def bundle(folder: Path | None = None) -> Path:
    command, *args = craix_command()
    out = (folder or Path.home() / ".craix") / "crAIX.mcpb"
    out.parent.mkdir(parents=True, exist_ok=True)
    manifest = {
        "manifest_version": "0.3", "name": "craix", "display_name": "crAIX", "version": __version__,
        "description": "Consultar, revisar y procesar campañas de cámaras trampa en crAIX.", "author": {"name": "crAIX"}, "icon": "icon.png",
        "server": {"type": "binary", "entry_point": "server/LEEME.txt", "mcp_config": {"command": command, "args": args, "env": {}}},
        "compatibility": {"platforms": ["win32"]}}
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        z.writestr("server/LEEME.txt", "Esta extension usa el crAIX instalado en este equipo.\n")
        z.write(Path(__file__).resolve().parents[1] / "api" / "static" / "icono_256.png", "icon.png")
    return out


def _start(target: str) -> None:
    try:
        os.startfile(target)                                      # noqa: S606 - ruta y enlace fijos
    except (OSError, AttributeError):
        raise AgentError("No se pudo abrir la app de Claude. Compruebe que esté instalada.")


def _reveal(path: Path) -> None:
    subprocess.Popen(f'explorer /select,"{path}"')                 # noqa: S603, S607 - ruta propia


def install() -> None:
    """La app de la tienda de Windows no registra los .mcpb (se abririan con otro programa): la persona arrastra el archivo."""
    path = bundle()
    show()
    _reveal(path)


def show() -> None:
    _start("claude://")

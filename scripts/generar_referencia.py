"""Escribe docs/referencia.md con las herramientas y acciones que hay en el codigo. Uso: .venv\\Scripts\\python scripts\\generar_referencia.py"""
import asyncio
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def _first(text: str) -> str:
    """La primera frase: lo demas son instrucciones para el modelo."""
    text = re.sub(r"\s+", " ", text or "").strip()
    return re.split(r"(?<=[.])\s|: (?=\{)", text, maxsplit=1)[0].rstrip(".:").replace("|", "/")


def text() -> str:
    from craix.agent.acciones import ACTIONS, INTERNAL, NOW
    from craix.agent.acciones import LOOK
    from craix.mcp_server import server
    tools = asyncio.run(server.mcp.list_tools())
    acts = {k: a for k, a in ACTIONS.items() if k not in INTERNAL}
    how = lambda a: "Consulta" if a.level == LOOK else "De una vez" if a.level == NOW else "Con aprobación"       # noqa: E731
    out = ["# Referencia: herramientas de crAIX para otras IA", "",
           "Generado del código con `scripts/generar_referencia.py`; no se edita a mano. Las descripciones son las que lee la IA, resumidas. Cómo conectarse y "
           "qué permisos hay: [mcp.md](mcp.md).", "", f"## Herramientas MCP ({len(tools)})", "", "| Herramienta | Qué hace |", "|---|---|"]
    out += [f"| `{t.name}` | {_first(t.description)} |" for t in tools]
    out += ["", f"## Acciones de la aplicación ({len(acts)})", "", "Se usan con `run_app_action`. «Con aprobación»: queda como propuesta hasta que una persona la acepta.", "",
            "| Acción | Qué hace | Cómo se aplica |", "|---|---|---|"]
    out += [f"| `{k}` | {_first(a.does)} | {how(a)} |" for k, a in acts.items()]
    out += ["", "## API local", "", "Con crAIX abierto, todas las rutas HTTP están en http://127.0.0.1:8765/api/docs. Solo responde en el mismo computador.", ""]
    return "\n".join(out)


if __name__ == "__main__":
    (ROOT / "docs" / "referencia.md").write_text(text(), encoding="utf-8")

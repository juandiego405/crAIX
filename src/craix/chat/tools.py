"""
Herramientas del chat: las mismas del servidor MCP (mcp_server/server.py), ejecutadas dentro de crAIX. Asi las reglas,
los permisos y los limites son uno solo.

No se ofrecen open_project (la carpeta la elige la persona en pantalla) ni request_human_approval (aqui se aprueba con los
botones de cada propuesta). Ninguna herramienta llega a las rutas /persona/.
"""

from __future__ import annotations

import json

import anyio

from ..agent.acciones import TOOLS
from ..mcp_server.client import CraixError
from ..review.service import ReviewError
from .providers import Call, ProviderError, Result

HIDDEN = {"open_project", "request_human_approval"}
# Lo que hace la revision directa (direct.py). En el chat solo sumarian tokens: la lista de herramientas se reenvia en cada consulta.
REPLACED = {"plan_review", "get_review_mosaic", "resolve_review_mosaic", "propose_rule_acceptance", "get_review_candidates",
            "start_audit", "answer_audit"}
# El pais y el umbral son los que la persona eligio en pantalla: el modelo no los decide.
FIXED = {"pais", "umbral"}
REVIEW = {"name": "start_agent_review", "description": "Revisa con la IA, en segundo plano y agrupando imagenes, las detecciones dudosas y/o las especies "
          "pendientes. Deja propuestas en «Decisiones». Llamela una vez y termine su turno.", "schema": {"type": "object", "properties": {
              "etapas": {"type": "array", "items": {"type": "string", "enum": ["deteccion", "especies", "conteo"]}, "description": "conteo SOLO si la persona pide contar individuos con la IA"},
              "camaras": {"type": "array", "items": {"type": "string"}, "description": "vacio: todas"},
              "indicaciones": {"type": "string", "description": "lo que la persona pidio tener en cuenta"}}, "required": ["etapas"]}}
# Un modelo local tiene poca memoria de contexto: recibe solo lo necesario para consultar y revisar.
CORE = {"get_pipeline_status", "list_cameras", "get_detection_results", "get_original_image",
        "get_video_contact_sheet", "get_video_frames", "get_animal_crop", "get_species_predictions",
        "search_species_taxonomy", "preview_bounding_box", "propose_missing_individual", "propose_duplicate_removal",
        "propose_detection_correction", "propose_species_correction", "propose_species_acceptance", "mark_reviewed", "set_campaign_zone",
        "list_review_proposals", "get_statistics", "start_campaign_processing", "get_job_status",
        "propose_species_batch", "propose_new_species", "export_results",
        "list_generated_files", "read_generated_file", "edit_generated_file", "analyze_local_file",
        "query_campaign_data", "get_traceability", "get_review_index", "get_behavior_results", "propose_behavior", "find_species", "create_document", "create_report", "set_camera_locations", "list_app_actions", "run_app_action", "get_app_help"}
# Una conversacion guardada antes de que existieran tambien las recibe.
LATER = {"get_app_help", "get_traceability", "get_review_index", "get_behavior_results", "propose_behavior", "find_species", "create_report", "set_camera_locations", "list_app_actions", "run_app_action"}


class _Local:
    """Reemplaza al cliente HTTP del servidor MCP: llama a las operaciones en este mismo proceso."""
    base = None

    def __init__(self, svc):
        self.svc = svc

    def ping(self) -> dict:
        return self.svc.policy.cfg

    def op(self, name: str, folder: str, **args) -> dict:
        try:
            return self.svc.operate(name, folder, args)
        except (ReviewError, OSError, ValueError, RuntimeError) as exc:
            raise CraixError(str(exc))

    def human(self, action: str, **body):
        raise CraixError("Esa decisión solo la toma una persona, con los botones del chat o en /agente.")


class Toolbox:
    """Herramientas de una conversacion. crAIX atiende una conversacion a la vez, y la sesion del modulo es de ella."""

    def __init__(self, svc, folder: str, model: str, *, core: bool, specs: list[dict] | None = None, provider: str = ""):
        from ..mcp_server import server
        self.server, self.svc, self.provider = server, svc, provider
        s = server.S = server.Session()
        s.folder, s.model, s.client = folder, model, "Chat de crAIX"
        self.session = s
        found = anyio.run(server.mcp.list_tools)
        # Una conversacion guardada sigue con sus herramientas, al dia; las nuevas van al final.
        every = [{"name": t.name, "description": t.description or "", "schema": t.inputSchema} for t in found]
        have = {t["name"] for t in specs or []}
        now = {t["name"]: t for t in every}
        self.specs = [*(now.get(t["name"], t) for t in specs), *(t for t in every if t["name"] in LATER - have)] if specs else [
            t for t in every if t["name"] not in HIDDEN | REPLACED and (not core or t["name"] in CORE)] + [REVIEW]
        for t in self.specs:
            if t["name"].startswith("start_") and FIXED & set(t["schema"].get("properties") or {}):
                t["schema"] = {**t["schema"], "properties": {k: v for k, v in t["schema"]["properties"].items() if k not in FIXED}}
        self.names = {t["name"] for t in self.specs}

    def run(self, call: Call) -> Result:
        if call.name not in self.names:
            return Result(call, f"No existe la herramienta {call.name}.", error=True)
        if call.name == REVIEW["name"]:
            try:
                self.svc.chat.direct.start(self.session.folder, self.provider, self.session.model, call.args.get("etapas") or [],
                                           call.args.get("camaras"), None, str(call.args.get("indicaciones") or ""))
            except (ReviewError, ProviderError, OSError, ValueError) as exc:
                return Result(call, str(exc), error=True)
            return Result(call, '{"iniciada":true,"nota":"La persona ve el avance en pantalla. No la consulte: termine su turno."}')
        if call.name.startswith("start_"):
            call = Call(call.id, call.name, {k: v for k, v in call.args.items() if k not in FIXED})
        self.server.client, self.server.S = _Local(self.svc), self.session
        self.session.limits = None                      # los limites pueden cambiar en settings durante la conversacion
        try:
            blocks = anyio.run(self.server.mcp.call_tool, call.name, call.args)
        except Exception as exc:                        # noqa: BLE001 - el modelo debe conocer el error y seguir
            return Result(call, str(exc).removeprefix(f"Error executing tool {call.name}: "), error=True)
        out = Result(call, "\n".join(b.text for b in blocks if b.type == "text"),
                     [(b.mimeType, b.data) for b in blocks if b.type == "image"])
        out.text = _without_wait_hint(out.text)
        return out


def _without_wait_hint(text: str) -> str:
    """`esperar_con` es un comando de consola: aqui el avance del trabajo se ve en pantalla."""
    if '"esperar_con"' not in text:
        return text
    data = json.loads(text)
    data.pop("esperar_con", None)
    data["nota"] = "El trabajo sigue solo y su avance se ve en el chat. No lo consulte en bucle: termine su turno."
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def _data(result: Result) -> dict:
    try:
        data = json.loads(result.text)
    except ValueError:
        return {}
    return data if isinstance(data, dict) and not result.error else {}


def proposals_of(result: Result) -> list[str]:
    """Propuestas que acaba de registrar una herramienta."""
    data, name = _data(result), result.call.name
    if name == "resolve_review_mosaic":
        return data.get("propuestas") or []
    return [data["id"]] if (name.startswith("propose_") or name in TOOLS) and str(data.get("id", "")).startswith("P-") else []


def places_of(result: Result) -> list[dict]:
    """Archivo e instante de lo que muestran las imagenes de una herramienta: el panel los convierte en enlaces."""
    data, name = _data(result), result.call.name
    if name == "get_video_contact_sheet" and data.get("id"):
        fps = data.get("fps") or 0
        return [{"id": data["id"], "segundo": round((n - 1) / fps, 2) if fps else None} for n in data.get("cuadros_mostrados") or []]
    if name in ("get_video_frames", "get_original_image") and data.get("id"):
        return [{"id": data["id"], "segundo": v.get("segundo")} for v in data.get("vistas") or [{}]]
    if name == "get_animal_crop":
        return [{"id": r["archivo"], "cuadro": r.get("cuadro")} for r in data.get("recortes") or [] if r.get("archivo")]
    return []


def files_of(result: Result) -> list[str]:
    """Archivos que acaba de crear (rutas relativas a la campaña): el chat muestra una tarjeta para abrirlos."""
    from ..agent.files import made_by
    data = _data(result)
    made = made_by(result.call.name, data)
    return [made, *(data.get("otros_archivos") or [])] if made else []

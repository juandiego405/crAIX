"""
Adaptadores de IA. Cada uno guarda la conversacion en el formato de su proveedor y sabe tres cosas: agregar lo que dice la
persona (user), pedir una respuesta (step) y agregar los resultados de las herramientas (results).

Para sumar otra IA basta con otra clase con esos metodos y registrarla en service.py.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Callable
from urllib.parse import urlparse


class ProviderError(RuntimeError):
    """Mensaje listo para mostrar a la persona."""


class Cancelled(Exception):
    pass


@dataclass
class Call:
    id: str
    name: str
    args: dict


@dataclass
class Result:
    call: Call
    text: str
    images: list[tuple[str, str]] = field(default_factory=list)      # (mime, base64)
    error: bool = False


@dataclass
class Step:
    calls: list[Call] = field(default_factory=list)
    usd: float = 0.0
    tokens_in: int = 0
    tokens_out: int = 0
    tokens_cached: int = 0     # parte de tokens_in que el proveedor ya tenia
    note: str = ""              # aviso para la persona (respuesta cortada, rechazo…)


class Rewind:
    """Volver a un mensaje de la persona para corregirlo: lo posterior deja de existir para la IA. El historial solo crece por el
    final, asi que basta con recordar en que posicion estaba cada mensaje."""
    LOG = "messages"

    def mark(self) -> int:
        return len(getattr(self, self.LOG))

    def cut(self, position: int) -> None:
        del getattr(self, self.LOG)[position:]

    def asked(self) -> list[int]:
        """Posiciones de los mensajes de la persona, para conversaciones guardadas antes de recordarlas."""
        return [i for i, m in enumerate(getattr(self, self.LOG)) if m.get("role") == "user" and self._from_person(m)]

    @staticmethod
    def _from_person(m: dict) -> bool:
        return isinstance(m["content"], str) or not any(
            (b.get("type") if isinstance(b, dict) else b.type) == "tool_result" for b in m["content"])


# ====================================================================== Claude
@dataclass(frozen=True)
class ClaudeModel:
    name: str
    usd_in: float               # USD por millon de tokens
    usd_out: float
    usd_cached: float
    fallback: bool = True       # el servidor puede reintentar con otro modelo si este declina


CLAUDE_MODELS = {
    "claude-opus-5-6": ClaudeModel("Claude Opus 5.6", 4.0, 20.0, 0.20),
    "claude-sonnet-5-6": ClaudeModel("Claude Sonnet 5.6 (más económico)", 2.0, 10.0, 0.10),
    "claude-haiku-5-5": ClaudeModel("Claude Haiku 5.5 (el más económico)", 0.10, 0.50, 0.01, fallback=False),
}


def claude_cost(model: str, fresh: int, written: int, cached: int, out: int) -> float:
    """Costo aproximado con precios de lista (diciembre de 2026). La cifra oficial es la de la consola del proveedor."""
    m = CLAUDE_MODELS[model]
    k = 5 if model == "claude-haiku-5-5" and fresh + written + cached > 100_000 else 1
    return k * (fresh * m.usd_in + written * m.usd_in * 1.25 + cached * m.usd_cached + out * m.usd_out) / 1e6


class ClaudeProvider(Rewind):
    MAX_TOKENS = 16000
    CLEAR_FROM = 50_000          # tokens de contexto

    def __init__(self, model: str, system: str, tools: list[dict], *, key: str = "", effort: str = "medium",
                 base_url: str | None = None):
        try:
            import anthropic
        except ImportError:
            raise ProviderError('Falta el paquete «anthropic». Ejecute instalar.bat para actualizar crAIX.')
        if model not in CLAUDE_MODELS:
            raise ProviderError(f"Modelo de Claude no disponible: {model}")
        self.api = anthropic
        self.model = model
        # Sin clave guardada, el SDK busca la del entorno o el inicio de sesion de la consola de Anthropic.
        try:
            self.client = anthropic.Anthropic(**({"api_key": key} if key else {}), **({"base_url": base_url} if base_url else {}))
        except anthropic.AnthropicError as exc:
            raise ProviderError(f"Falta la clave de API de Claude. Agréguela en «Ajustes». ({exc})")
        self.messages: list[dict] = []
        # system y tools no cambian durante la conversacion: de eso dependen la cache y los bloques de razonamiento.
        self.fixed = {
            "model": model, "max_tokens": self.MAX_TOKENS, "system": system,
            "tools": [{"name": t["name"], "description": t["description"], "input_schema": t["schema"]} for t in tools],
            "output_config": {"effort": effort}, "cache_control": {"type": "ephemeral"},
        }
        # El servidor retira los resultados viejos (texto e imagenes ya vistas) cuando el contexto crece. Cada retiro
        # rompe la cache, por eso exige quitar bastante de una vez.
        betas = ["context-management-2025-06-27"]
        self.fixed["context_management"] = {"edits": [{
            "type": "clear_tool_uses_20250919", "trigger": {"type": "input_tokens", "value": self.CLEAR_FROM},
            "keep": {"type": "tool_uses", "value": 6}, "clear_at_least": {"type": "input_tokens", "value": 15000}}]}
        if CLAUDE_MODELS[model].fallback:
            betas.append("server-side-fallback-2026-07-01")
            self.fixed["fallbacks"] = "default"
        if not tools:                           # una sola consulta, sin herramientas que retirar
            betas.remove("context-management-2025-06-27")
            del self.fixed["tools"], self.fixed["context_management"], self.fixed["cache_control"]      # nada se vuelve a leer: la cache solo costaria
        self.fixed["betas"] = betas

    def user(self, text: str, images: list[tuple[str, str]] = ()) -> None:
        self.turn_start = len(self.messages)
        self.messages.append({"role": "user", "content": text if not images else [
            *({"type": "image", "source": {"type": "base64", "media_type": m, "data": b}} for m, b in images),
            {"type": "text", "text": text}]})

    def dump(self) -> dict:
        """Para guardar la conversacion: cada bloque tal como llego (los de razonamiento van firmados)."""
        return {"sistema": self.fixed["system"], "mensajes": [
            {"role": m["role"], "content": m["content"] if isinstance(m["content"], str) else
             [b if isinstance(b, dict) else b.to_dict() for b in m["content"]]} for m in self.messages]}

    def load(self, state: dict) -> None:
        self.messages = state["mensajes"]
        self.turn_start = len(self.messages)

    def results(self, items: list[Result]) -> None:
        self.messages.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": r.call.id, "is_error": r.error,
             "content": [{"type": "text", "text": r.text or "(sin datos)"}]
             + [{"type": "image", "source": {"type": "base64", "media_type": m, "data": b}} for m, b in r.images]}
            for r in items]})

    def step(self, on_text: Callable[[str], None], cancelled: Callable[[], bool]) -> Step:
        a = self.api
        try:
            with self.client.beta.messages.stream(messages=self.messages, **self.fixed) as stream:
                for ev in stream:
                    if cancelled():
                        raise Cancelled
                    if ev.type == "text":
                        on_text(ev.text)
                msg = stream.get_final_message()
        except a.AuthenticationError:
            raise ProviderError("Claude no aceptó la clave de API. Revísela en «Ajustes».")
        except a.PermissionDeniedError as exc:
            raise ProviderError(f"La clave no tiene permiso para usar este modelo. {exc.message}")
        except a.NotFoundError:
            raise ProviderError(f"El modelo {self.model} no está disponible para esta cuenta.")
        except a.RateLimitError:
            raise ProviderError("Claude está limitando las solicitudes de esta cuenta. Espere un momento y vuelva a intentar.")
        except a.APIStatusError as exc:
            if "credit balance" in str(exc.message).lower():
                raise ProviderError("La cuenta de la API no tiene saldo. Cárguelo en platform.claude.com, sección Billing.")
            raise ProviderError(f"Claude respondió con un error ({exc.status_code}): {exc.message}")
        except a.APIConnectionError:
            raise ProviderError("No hay conexión con Claude. Revise internet o el proxy de la red.")
        except (a.AnthropicError, TypeError) as exc:
            if not self.client.api_key and not self.client.auth_token:
                raise ProviderError("Falta la clave de API de Claude. Agréguela en «Ajustes».")
            raise ProviderError(f"No se pudo consultar a Claude: {exc}")

        u = msg.usage
        written, cached = u.cache_creation_input_tokens or 0, u.cache_read_input_tokens or 0
        step = Step(usd=claude_cost(self.model, u.input_tokens, written, cached, u.output_tokens),
                    tokens_in=u.input_tokens + written + cached, tokens_out=u.output_tokens, tokens_cached=cached)
        uses = [b for b in msg.content if b.type == "tool_use"]
        if msg.stop_reason == "tool_use":
            step.calls = [Call(b.id, b.name, dict(b.input)) for b in uses]
        elif msg.stop_reason == "refusal":
            # El turno rechazado se retira completo: reenviarlo volveria a producir el rechazo.
            del self.messages[self.turn_start:]
            step.note = "Claude declinó responder a este mensaje. Reformúlelo; lo anterior de la conversación se conserva."
            return step
        elif msg.stop_reason == "max_tokens":
            step.note = "La respuesta se cortó por longitud. Escriba «continúe» si le hace falta el resto."
            if uses:                            # una llamada cortada no se puede ejecutar ni dejar sin respuesta
                return step
        if msg.content:
            self.messages.append({"role": "assistant", "content": msg.content})
        return step


def check_claude_key(key: str) -> list[str]:
    """Comprueba una clave con la lista de modelos, que no consume tokens. Devuelve los que puede usar en el chat."""
    import anthropic
    try:
        found = {m.id for m in anthropic.Anthropic(api_key=key, max_retries=1, timeout=20).models.list(limit=100)}
    except anthropic.AuthenticationError:
        raise ProviderError("Claude no aceptó esta clave: no se guardó.")
    except anthropic.APIConnectionError:
        raise ProviderError("No hay conexión con Claude para comprobar la clave. Revise internet o el proxy de la red.")
    except anthropic.APIStatusError as exc:
        raise ProviderError(f"No se pudo comprobar la clave ({exc.status_code}): {exc.message}")
    return [m for m in CLAUDE_MODELS if m in found]


# ====================================================================== Ollama
_DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))      # 127.0.0.1 nunca por el proxy corporativo


def is_local(url: str) -> bool:
    return (urlparse(url).hostname or "") in ("127.0.0.1", "localhost", "::1")


def _ollama(url: str, path: str, body: dict | None = None, timeout: float = 3):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url.rstrip("/") + path, data=data, headers={"Content-Type": "application/json"})
    return _DIRECT.open(req, timeout=timeout)


def ollama_models(url: str) -> list[dict]:
    """Modelos instalados que saben usar herramientas; `vision` dice si ademas ven imagenes."""
    out = []
    with _ollama(url, "/api/tags") as r:
        names = [m["name"] for m in json.load(r).get("models") or []]
    for name in names:
        with _ollama(url, "/api/show", {"model": name}) as r:
            caps = json.load(r).get("capabilities") or []
        if "tools" in caps:
            out.append({"id": name, "nombre": name, "vision": "vision" in caps, "piensa": "thinking" in caps})
    return out


class OllamaProvider(Rewind):
    KEEP_IMAGES = 4             # la memoria de contexto local es corta: solo se conservan las ultimas imagenes

    def __init__(self, model: str, system: str, tools: list[dict], *, url: str, context: int, vision: bool,
                 thinks: bool = False):
        self.model, self.url, self.context, self.vision = model, url, context, vision
        self.messages: list[dict] = [{"role": "system", "content": system}]
        self.tools = [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                                        "parameters": t["schema"]}} for t in tools]
        # En un equipo sin mucha GPU, razonar antes de cada paso tarda minutos. Algunos modelos lo hacen de todos modos.
        self.extra = {"think": False} if thinks else {}
        self.count = 0

    def user(self, text: str, images: list[tuple[str, str]] = ()) -> None:
        if images and not self.vision:
            text += "\n(Este modelo no puede ver las imágenes adjuntas: dígalo.)"
        extra = {"images": [b for _, b in images]} if images and self.vision else {}
        self.messages.append({"role": "user", "content": text, **extra})

    def dump(self) -> dict:
        return {"sistema": self.messages[0]["content"], "mensajes": self.messages[1:]}

    def load(self, state: dict) -> None:
        self.messages = self.messages[:1] + state["mensajes"]

    @staticmethod
    def _from_person(m: dict) -> bool:
        return not m["content"].startswith(("Imágenes que devolvieron las herramientas", "(Imágenes anteriores retiradas"))

    def results(self, items: list[Result]) -> None:
        for r in items:
            text = ("ERROR: " if r.error else "") + r.text
            if r.images and not self.vision:
                text += "\n(Este modelo no puede ver las imágenes: no describa su contenido.)"
            self.messages.append({"role": "tool", "content": text})
        images = [b for r in items for _, b in r.images] if self.vision else []
        if images:                      # no todos los modelos leen imagenes en un mensaje de herramienta
            self.messages.append({"role": "user", "content": "Imágenes que devolvieron las herramientas, en orden:",
                                  "images": images[-self.KEEP_IMAGES:]})
            left = self.KEEP_IMAGES
            for m in reversed(self.messages):
                if m.get("images"):
                    keep = m["images"][-left:] if left else []
                    left -= len(keep)
                    if keep:
                        m["images"] = keep
                    else:
                        del m["images"]
                        m["content"] = "(Imágenes anteriores retiradas: vuelva a pedirlas si las necesita.)"

    def step(self, on_text: Callable[[str], None], cancelled: Callable[[], bool]) -> Step:
        body = {"model": self.model, "messages": self.messages, "tools": self.tools, "stream": True,
                "options": {"num_ctx": self.context}, "keep_alive": "5m", **self.extra}
        text, calls, last = [], [], {}
        try:
            with _ollama(self.url, "/api/chat", body, timeout=600) as r:
                for line in r:
                    if cancelled():
                        raise Cancelled
                    ev = json.loads(line)
                    if ev.get("error"):
                        raise ProviderError(f"Ollama: {ev['error']}")
                    m = ev.get("message") or {}
                    if m.get("content"):
                        text.append(m["content"])
                        on_text(m["content"])
                    calls += m.get("tool_calls") or []
                    if ev.get("done"):
                        last = ev
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:300]
            raise ProviderError(f"Ollama respondió con un error ({exc.code}): {detail}")
        except (OSError, ValueError) as exc:
            raise ProviderError(f"Se perdió la conexión con Ollama ({exc}). Verifique que esté abierto.")
        step = Step(tokens_in=last.get("prompt_eval_count") or 0, tokens_out=last.get("eval_count") or 0)
        if last.get("done_reason") == "length":
            step.note = "El modelo local llegó al límite de su memoria de contexto. Empiece una conversación nueva."
            calls = []
        msg = {"role": "assistant", "content": "".join(text)}
        if calls:
            msg["tool_calls"] = calls
            for c in calls:
                f, self.count = c["function"], self.count + 1
                args = f.get("arguments")
                step.calls.append(Call(f"local-{self.count}", f["name"], args if isinstance(args, dict) else {}))
        self.messages.append(msg)
        return step

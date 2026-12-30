"""
Cuantos tokens gasta cada modelo, por dia, en este equipo (~/.craix/consumo.json). Son las cifras que devuelve el proveedor en cada
respuesta; no hay mensajes ni nombres de campaña. Lo que queda del plan solo lo sabe el proveedor.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import threading
from pathlib import Path

FILE = Path.home() / ".craix" / "consumo.json"
KEEP_DAYS = 120
log = logging.getLogger("craix.chat")
_lock = threading.Lock()
FIELDS = ("entrada", "cache", "salida", "consultas", "usd")


def _load() -> dict:
    try:
        data = json.loads(FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def of(step) -> dict:
    """`entrada` incluye lo repetido (`cache`): en cada consulta se vuelve a enviar la conversacion."""
    return {"entrada": step.tokens_in, "cache": step.tokens_cached, "salida": step.tokens_out, "consultas": 1, "usd": step.usd}


def claude_code(message: dict) -> dict:
    """Lo que anota Claude Code en cada respuesta. Va con el plan: sin precio."""
    u = message.get("usage") or {}
    n = lambda k: int(u.get(k) or 0)                                                                     # noqa: E731
    cached = n("cache_read_input_tokens")
    out = {"entrada": n("input_tokens") + n("cache_creation_input_tokens") + cached, "cache": cached, "salida": n("output_tokens"), "consultas": 1, "usd": 0}
    return out if out["entrada"] or out["salida"] else {}


def plus(a: dict | None, b: dict) -> dict:
    return {k: round((a or {}).get(k, 0) + b.get(k, 0), 6) for k in FIELDS}


def add(provider: str, model: str, step) -> None:
    """Un fallo al anotar nunca interrumpe el trabajo."""
    try:
        with _lock:
            data, today = _load(), dt.date.today()
            day = data.setdefault(today.isoformat(), {})
            day[f"{provider}|{model}"] = plus(day.get(f"{provider}|{model}"), of(step))
            old = (today - dt.timedelta(days=KEEP_DAYS)).isoformat()
            FILE.parent.mkdir(parents=True, exist_ok=True)
            tmp = FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps({k: v for k, v in data.items() if k >= old}, ensure_ascii=False), encoding="utf-8")
            tmp.replace(FILE)
    except (OSError, TypeError, AttributeError, ValueError):
        log.exception("No se pudo anotar el consumo")


def summary(more: dict | None = None) -> dict:
    """Hoy, ultimos 7 y ultimos 30 dias, por modelo. `more`: otra cuenta por dia (la de Claude Code, sessions.spent)."""
    data, today = _load(), dt.date.today()
    for day, rows in (more or {}).items():
        data[day] = {**data.get(day, {}), **rows}
    out = {}
    for name, days in (("hoy", 1), ("semana", 7), ("mes", 30)):
        since, models = (today - dt.timedelta(days=days - 1)).isoformat(), {}
        for day, rows in data.items():
            if day >= since:
                for k, v in rows.items():
                    models[k] = plus(models.get(k), v)
        out[name] = sorted(({"proveedor": k.split("|", 1)[0], "modelo": k.split("|", 1)[1], **v} for k, v in models.items()), key=lambda r: -r["entrada"] - r["salida"])
    return {**out, "desde": min(data, default="")}

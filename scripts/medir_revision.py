"""
Mide lo que gastaron las conversaciones de Claude Code abiertas desde crAIX, con sus revisores. Solo lee los registros de este equipo:
no consulta a ninguna IA ni muestra mensajes.

    .venv\\Scripts\\python.exe scripts\\medir_revision.py            las que resolvieron mosaicos
    .venv\\Scripts\\python.exe scripts\\medir_revision.py 03a5a3ad    una, por el comienzo de su identificador
"""

import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from craix.chat import sessions  # noqa: E402
from craix.chat.providers import CLAUDE_MODELS  # noqa: E402


def read(path: Path) -> dict:
    """Respuestas (una por identificador: ocupan varios renglones), mosaicos pedidos y resueltos, y errores al resolver."""
    replies, calls, times, out = {}, {}, [], {"mosaicos": 0, "errores": 0, "latencias": []}
    for line in path.open(encoding="utf-8", errors="replace"):
        try:
            row = json.loads(line)
        except ValueError:
            continue
        at, msg = row.get("timestamp"), row.get("message") or {}
        if not at or not isinstance(msg, dict):
            continue
        at = dt.datetime.fromisoformat(at.replace("Z", "+00:00"))
        times.append(at)
        if row.get("type") == "assistant" and msg.get("usage"):
            replies[msg["id"]] = (msg.get("model") or "", msg["usage"])
        for b in msg["content"] if isinstance(msg.get("content"), list) else []:
            if b.get("type") == "tool_use":
                calls[b["id"]] = b["name"].rsplit("__", 1)[-1]
            elif b.get("type") == "tool_result":
                name = calls.get(b.get("tool_use_id"))
                if name in ("get_review_mosaic", "resolve_review_mosaic"):
                    if name == "resolve_review_mosaic":
                        out["errores" if b.get("is_error") else "mosaicos"] += 1
                        if out.get("visto"):
                            out["latencias"].append((at - out["visto"]).total_seconds())
                    out["visto"] = at
    return {**out, "respuestas": replies, "horas": times}


def measure(sid: str) -> dict:
    main = sessions.path(sid)
    parts = [read(p) for p in [main, *sorted((main.parent / sid).rglob("*.jsonl"))]]
    replies = {k: v for p in parts for k, v in p["respuestas"].items()}
    t = {"nuevos": 0, "guardados": 0, "releidos": 0, "salida": 0}
    usd = 0.0
    for model, u in replies.values():
        n = lambda k, d=u: int(d.get(k) or 0)                                                             # noqa: E731
        fresh, written, cached, said = n("input_tokens"), n("cache_creation_input_tokens"), n("cache_read_input_tokens"), n("output_tokens")
        hour = int((u.get("cache_creation") or {}).get("ephemeral_1h_input_tokens") or 0)
        for k, v in zip(t, (fresh, written, cached, said)):
            t[k] += v
        if m := CLAUDE_MODELS.get(model):
            usd += (fresh * m.usd_in + (written - hour) * m.usd_in * 1.25 + hour * m.usd_in * 2 + cached * m.usd_cached + said * m.usd_out) / 1e6
    first = next(iter(parts[0]["respuestas"].values()), ("", {}))[1]
    times, waits = parts[0]["horas"], sorted(x for p in parts for x in p["latencias"])
    done = sum(p["mosaicos"] for p in parts)
    total = sum(t.values())
    return {"id": sid[:8], "modo": "aparte" if len(parts) > 1 else "conversación", "consultas": len(replies), "revisores": len(parts) - 1,
            "mosaicos": done, "errores": sum(p["errores"] for p in parts), **t, "total": total, "por_mosaico": round(total / done) if done else None,
            "fijo_al_abrir": sum(int(first.get(k) or 0) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")),
            "usd_lista": round(usd, 2), "minutos": round((times[-1] - times[0]).total_seconds() / 60, 1) if times else 0,
            "s_por_mosaico": round(waits[len(waits) // 2], 1) if waits else None}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    want = sys.argv[1] if len(sys.argv) > 1 else ""
    rows = [measure(s) for s in sessions.transcripts() if s.startswith(want)]
    rows = [r for r in rows if want or r["mosaicos"]]
    for r in sorted(rows, key=lambda r: -r["mosaicos"]):
        print(json.dumps(r, ensure_ascii=False))
    print("usd_lista: lo que valdría por la API a precio de lista. Con suscripción no se cobra: cuenta para el cupo del plan. s_por_mosaico: mediana. "
          "Las horas incluyen las pausas de la persona.")

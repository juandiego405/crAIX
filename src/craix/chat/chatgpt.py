"""
ChatGPT con el plan de la persona, por la via oficial «Sign in with ChatGPT» para aplicaciones locales
(developers.openai.com/siwc/token-sharing-open-source): OAuth con PKCE en el navegador y la API publica de Responses.

La contraseña se escribe solo en la pagina de OpenAI. Los tokens son los que OpenAI emite para crAIX (no se usan los de
otras aplicaciones), se guardan cifrados para el usuario de Windows y nunca llegan a la pagina ni a los registros.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import threading
import time
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable
from urllib.parse import parse_qs, urlencode, urlparse

from .providers import Call, Cancelled, ProviderError, Result, Rewind, Step

ISSUER = "https://auth.openai.com"
AUTHORIZE = ISSUER + "/api/accounts/authorize"
TOKEN = ISSUER + "/api/accounts/oauth/token"
REVOKE = ISSUER + "/api/accounts/oauth/revoke"
JWKS = ISSUER + "/.well-known/jwks.json"
API = "https://api.openai.com/v1"
RESOURCE = "https://api.openai.com/v1"
USAGE = "https://chatgpt.com/settings/usage"
PLAN = "chatgpt.tokens.use.direct"
SCOPE = f"openid profile email offline_access resource.invoke {PLAN}"
CALLBACK = "/auth/callback"
FILE = Path.home() / ".craix" / "chatgpt.dat"
WAIT_S = 600
DEAD = {"invalid_grant", "invalid_refresh_token", "token_expired", "refresh_token_expired", "refresh_token_invalidated", "refresh_token_reused"}
PAGE = """<!doctype html><html lang="es"><meta charset="utf-8"><title>crAIX</title><body style="font:17px 'Segoe UI',sans-serif;
display:grid;place-items:center;height:95vh;background:#eef3f5;color:#0f1c22"><div style="text-align:center"><h2>{}</h2><p>{}</p></div>"""


# ------------------------------------------------------------------ almacen cifrado
def _seal(data: bytes) -> bytes:
    if os.name != "nt":
        return data
    import win32crypt
    return win32crypt.CryptProtectData(data, "crAIX", None, None, None, 0)


def _unseal(data: bytes) -> bytes:
    if os.name != "nt":
        return data
    import win32crypt
    return win32crypt.CryptUnprotectData(data, None, None, None, 0)[1]


def _http():
    import httpx
    return httpx


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False         # en Windows, otro programa podria compartir el puerto


class Account:
    """Una cuenta por usuario de Windows."""

    def __init__(self):
        self._lock = threading.RLock()
        self._pending: dict | None = None
        self.problem = ""
        self._models: tuple[float, list[dict]] = (0.0, [])

    # -------------------------------------------------------------- disco
    def _read(self) -> dict:
        try:
            return json.loads(_unseal(FILE.read_bytes()))
        except FileNotFoundError:
            return {}
        except Exception:                          # noqa: BLE001 - archivo de otro usuario o dañado: se vuelve a entrar
            return {}

    def _write(self, d: dict) -> None:
        FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = FILE.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(_seal(json.dumps(d).encode()))
        tmp.replace(FILE)

    # -------------------------------------------------------------- estado
    def status(self) -> dict:
        d = self._read()
        on = bool(d.get("refresh_token"))
        return {"sesion": on, "correo": d.get("email", "") if on else "", "esperando": self._pending is not None, "problema": self.problem,
                "modelos": self._models[1] if on else []}

    # -------------------------------------------------------------- entrar
    def login(self, other: bool = False, browser: Callable[[str], object] = webbrowser.open) -> None:
        self.cancel()
        with self._lock:
            d = self._read()
            d.setdefault("host", f"urn:uuid:{uuid.uuid4()}")          # un identificador opaco por equipo, no de la persona
            self._write(d)
            p = {"state": secrets.token_urlsafe(32), "nonce": secrets.token_urlsafe(32), "verifier": secrets.token_urlsafe(64),
                 "client": "" if other else d.get("client_id", ""), "sub": "" if other else d.get("sub", "")}
            account = self

            class Handler(BaseHTTPRequestHandler):
                def do_GET(self):                                                  # noqa: N802
                    u = urlparse(self.path)
                    if u.path != CALLBACK:
                        self.send_error(404)
                        return
                    title, text = account._callback(p, {k: v[0] for k, v in parse_qs(u.query).items()})
                    body = PAGE.format(title, text).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)

                def log_message(self, *a):                       # la direccion lleva el codigo: no se registra
                    pass
            srv = _Server(("127.0.0.1", 0), Handler)
            p.update(server=srv, redirect=f"http://127.0.0.1:{srv.server_port}{CALLBACK}")
            self._pending, self.problem = p, ""
        threading.Thread(target=srv.serve_forever, name="craix-chatgpt", daemon=True).start()
        timer = threading.Timer(WAIT_S, lambda: self._finish(p, "Se venció el tiempo para iniciar sesión."))
        timer.daemon = True
        timer.start()
        q = {"client_id": p["client"] or "dynamic_agent_client", "ext_agent_host_id": d["host"], "response_type": "code",
             "redirect_uri": p["redirect"], "scope": SCOPE, "resource": RESOURCE, "state": p["state"], "nonce": p["nonce"],
             "code_challenge_method": "S256",
             "code_challenge": base64.urlsafe_b64encode(hashlib.sha256(p["verifier"].encode()).digest()).rstrip(b"=").decode()}
        if not p["client"]:
            q["agent_name_hint"] = "crAIX"
        elif d.get("id_token"):
            q["id_token_hint"] = d["id_token"]
        browser(f"{AUTHORIZE}?{urlencode(q)}")

    def cancel(self) -> None:
        if self._pending:
            self._finish(self._pending, "")

    def _finish(self, p: dict, problem: str) -> None:
        with self._lock:
            if self._pending is not p:
                return
            self._pending, self.problem = None, problem
        threading.Thread(target=p["server"].shutdown, daemon=True).start()
        threading.Timer(2, p["server"].server_close).start()

    def _callback(self, p: dict, q: dict) -> tuple[str, str]:
        if self._pending is not p or not secrets.compare_digest(q.get("state", "").encode(), p["state"].encode()):
            return "Este enlace ya no sirve", "Vuelva a crAIX e inicie sesión de nuevo."
        try:
            if q.get("error"):
                raise ProviderError("No se dio el permiso para usar su plan de ChatGPT." if q["error"] == "access_denied"
                                    else "ChatGPT no pudo iniciar la sesión. Intente de nuevo.")
            client = q.get("client_id") or p["client"]
            if not client or client == "dynamic_agent_client" or (p["client"] and client != p["client"]) or not q.get("code"):
                raise ProviderError("ChatGPT no completó el registro. Intente de nuevo.")
            t = self._token({"grant_type": "authorization_code", "client_id": client, "code": q["code"], "code_verifier": p["verifier"],
                             "redirect_uri": p["redirect"], "resource": RESOURCE})
            who = self._identity(t["id_token"], client, p["nonce"])
            if p["sub"] and who["sub"] != p["sub"]:
                raise ProviderError("Entró con otra cuenta. Use «Cambiar de cuenta».")
            if PLAN not in t.get("scope", "").split():
                raise ProviderError("Falta el permiso para usar su plan de ChatGPT. Inicie sesión de nuevo y acéptelo.")
            with self._lock:
                self._write({"host": self._read()["host"], "client_id": client, "sub": who["sub"], "email": who.get("email", ""), **self._kept(t)})
                self._models = (0.0, [])
        except ProviderError as exc:
            self._finish(p, str(exc))
            return "No se pudo conectar", str(exc)
        except Exception:                                      # noqa: BLE001 - sin detalles: podrian llevar datos de la sesion
            self._finish(p, "No se pudo comprobar la respuesta de ChatGPT. Intente de nuevo.")
            return "No se pudo conectar", "Vuelva a crAIX e intente de nuevo."
        self._finish(p, "")
        return "Listo", "Ya puede cerrar esta pestaña y volver a crAIX."

    @staticmethod
    def _kept(t: dict) -> dict:
        return {k: t[k] for k in ("access_token", "refresh_token", "id_token", "scope") if t.get(k)} | {
            "expires": time.time() + float(t.get("expires_in") or 3600)}

    @staticmethod
    def _identity(token: str, client: str, nonce: str) -> dict:
        import jwt
        key = jwt.PyJWKClient(JWKS, timeout=20).get_signing_key_from_jwt(token).key
        who = jwt.decode(token, key, algorithms=["RS256"], audience=client, issuer=ISSUER, leeway=60, options={"require": ["exp", "sub", "aud", "iss"]})
        if not secrets.compare_digest(str(who.get("nonce", "")), nonce):
            raise ProviderError("La respuesta de ChatGPT no corresponde a este intento.")
        return who

    @staticmethod
    def _token(form: dict) -> dict:
        httpx = _http()
        try:
            r = httpx.post(TOKEN, data=form, timeout=30)
        except httpx.HTTPError:
            raise ProviderError("No hay conexión con ChatGPT. Revise internet o el proxy de la red.")
        if r.status_code == 200:
            return r.json()
        try:
            code = r.json().get("error")
            code = code.get("code") if isinstance(code, dict) else code
        except ValueError:
            code = ""
        exc = ProviderError("ChatGPT no pudo renovar la sesión. Intente en un momento.")
        exc.code = code or ""
        raise exc

    # -------------------------------------------------------------- usar
    def token(self, force: bool = False) -> str:
        with self._lock:                               # el token de renovacion cambia en cada uso: nunca dos a la vez
            d = self._read()
            if not d.get("refresh_token"):
                raise ProviderError("Inicie sesión en ChatGPT para seguir.")
            if force or d.get("expires", 0) - time.time() < 120:
                try:
                    t = self._token({"grant_type": "refresh_token", "client_id": d["client_id"], "refresh_token": d["refresh_token"], "resource": RESOURCE})
                except ProviderError as exc:
                    if getattr(exc, "code", "") in DEAD:
                        self._forget(d)
                        raise ProviderError("La sesión de ChatGPT se cerró. Inicie sesión de nuevo.")
                    raise
                d = {**d, **self._kept(t)}
                self._write(d)
            return d["access_token"]

    def _forget(self, d: dict) -> None:
        self._write({k: d[k] for k in ("host", "client_id", "sub", "email") if k in d})
        self._models = (0.0, [])

    def logout(self) -> bool:
        """True si OpenAI confirmo el cierre; en este equipo se cierra siempre."""
        httpx = _http()
        with self._lock:
            d, ok = self._read(), False
            if d.get("refresh_token"):
                try:
                    ok = httpx.post(REVOKE, data={"token": d["refresh_token"], "token_type_hint": "refresh_token", "client_id": d["client_id"]},
                                    timeout=15).status_code == 200
                except httpx.HTTPError:
                    ok = False
            self._forget(d)
        return ok

    def models(self) -> list[dict]:
        at, found = self._models
        if found and time.monotonic() - at < 900:
            return found
        httpx = _http()
        try:
            r = httpx.get(API + "/models", headers={"Authorization": f"Bearer {self.token()}"}, timeout=30)
        except httpx.HTTPError:
            raise ProviderError("No hay conexión con ChatGPT. Revise internet o el proxy de la red.")
        if r.status_code != 200:
            raise failure(r.status_code, r.text)
        found = [{"id": m["slug"], "nombre": m.get("display_name") or m["slug"], "vision": "image" in (m.get("input_modalities") or ["image"])}
                 for m in r.json().get("models") or [] if m.get("visibility") == "list"]
        self._models = (time.monotonic(), found)
        return found


ACCOUNT = Account()


# ------------------------------------------------------------------ conversacion
def failure(status: int, body: str) -> ProviderError:
    try:
        d = json.loads(body)
        e = d.get("error") if isinstance(d.get("error"), dict) else {}
        code, detail = e.get("code") or "", e.get("message") or (d.get("detail") if isinstance(d.get("detail"), str) else "")
    except (ValueError, AttributeError):
        code, detail = "", ""
    text = {"subscription_sharing_usage_limit_exceeded": "Llegó al límite de uso de ChatGPT.",
            "subscription_sharing_user_not_eligible": "Su cuenta de ChatGPT no permite usar el plan en otras aplicaciones.",
            "subscription_sharing_invalid_user": "ChatGPT no reconoció la sesión. Inicie sesión de nuevo.",
            "context_length_exceeded": "La conversación es muy larga. Empiece una nueva."}.get(code)
    if not text:
        text = ("ChatGPT no reconoció la sesión. Inicie sesión de nuevo." if status == 401 else
                "ChatGPT está ocupado. Intente en un momento." if status in (429, 500, 502, 503, 504) else
                f"ChatGPT no aceptó la solicitud ({status}{', ' + code if code else ''}). {str(detail)[:200]}".strip())
    exc = ProviderError(text)
    exc.code = code
    exc.link = USAGE if code == "subscription_sharing_usage_limit_exceeded" else ""
    return exc


class ChatGPTProvider(Rewind):
    LOG = "items"
    CLEAR_FROM, KEEP = 60_000, 6            # al crecer el contexto se retiran resultados viejos: gastan cupo en cada paso
    GONE = "(Resultado anterior retirado: vuelva a pedirlo si lo necesita.)"

    def __init__(self, model: str, system: str, tools: list[dict], account: Account = ACCOUNT):
        self.model, self.system, self.account = model, system, account
        self.items: list[dict] = []
        self.size = 0
        self.tools = [{"type": "namespace", "name": "craix", "description": "Herramientas de crAIX sobre la campaña abierta.", "tools": [
            {"type": "function", "name": t["name"], "description": t["description"], "parameters": t["schema"], "strict": False} for t in tools]}] if tools else []

    def user(self, text: str, images: list[tuple[str, str]] = ()) -> None:
        self.items.append({"type": "message", "role": "user", "content": [{"type": "input_text", "text": text}, *self._images(images)]})

    @staticmethod
    def _images(images) -> list[dict]:
        return [{"type": "input_image", "image_url": f"data:{m};base64,{b}", "detail": "auto"} for m, b in images]

    def results(self, results: list[Result]) -> None:
        for r in results:
            text = ("ERROR: " if r.error else "") + (r.text or "(sin datos)")
            self.items.append({"type": "function_call_output", "call_id": r.call.id,
                               "output": [{"type": "input_text", "text": text}, *self._images(r.images)] if r.images else text})
        if self.size > self.CLEAR_FROM:
            for it in [i for i in self.items if i["type"] == "function_call_output"][:-self.KEEP]:
                it["output"] = self.GONE

    def dump(self) -> dict:
        return {"sistema": self.system, "mensajes": self.items}

    def load(self, state: dict) -> None:
        self.items = state["mensajes"]

    def step(self, on_text: Callable[[str], None], cancelled: Callable[[], bool]) -> Step:
        try:
            return self._step(on_text, cancelled)
        except ProviderError as exc:
            if getattr(exc, "status", 0) != 401:
                raise
            self.account.token(force=True)             # el permiso vencio antes de tiempo: se renueva una sola vez
            return self._step(on_text, cancelled)

    def _step(self, on_text, cancelled) -> Step:
        httpx = _http()
        body = {"model": self.model, "instructions": self.system, "input": self.items, "tools": self.tools, "store": False, "stream": True,
                "include": ["reasoning.encrypted_content"]}
        if not self.tools:
            del body["tools"]
        items, final = [], None
        try:
            with httpx.stream("POST", API + "/responses", json=body, headers={"Authorization": f"Bearer {self.account.token()}"},
                              timeout=httpx.Timeout(30, read=300)) as r:
                if r.status_code != 200:
                    exc = failure(r.status_code, r.read().decode("utf-8", "replace"))
                    exc.status = r.status_code
                    raise exc
                for line in r.iter_lines():
                    if cancelled():
                        raise Cancelled
                    if not line.startswith("data:") or line[5:].strip() in ("", "[DONE]"):
                        continue
                    ev = json.loads(line[5:])
                    kind = ev.get("type")
                    if kind == "response.output_text.delta":
                        on_text(ev["delta"])
                    elif kind == "response.output_item.done":
                        items.append(ev["item"])
                    elif kind in ("response.completed", "response.incomplete"):
                        final = ev["response"]
                    elif kind == "response.failed":
                        raise failure(0, json.dumps({"error": ev["response"].get("error") or {}}))
                    elif kind == "error":
                        raise failure(0, json.dumps({"error": ev.get("error") or {"code": ev.get("code"), "message": ev.get("message")}}))
        except httpx.HTTPError:
            raise ProviderError("Se perdió la conexión con ChatGPT. Intente de nuevo.")
        if final is None:
            raise ProviderError("La respuesta de ChatGPT se cortó. Intente de nuevo.")
        items = items or final.get("output") or []
        usage = final.get("usage") or {}
        self.size = usage.get("input_tokens") or 0
        step = Step(tokens_in=self.size, tokens_out=usage.get("output_tokens") or 0,
                    tokens_cached=(usage.get("input_tokens_details") or {}).get("cached_tokens") or 0)
        if final.get("status") == "incomplete":
            step.note = "La respuesta se cortó. Escriba «continúe» si le hace falta el resto."
            items = [i for i in items if i.get("type") == "message"]
        # Sin almacenamiento en OpenAI, el razonamiento solo se puede reenviar si llego cifrado.
        self.items += [i for i in items if i.get("type") != "reasoning" or i.get("encrypted_content")]
        for i in items:
            if i.get("type") == "function_call":
                try:
                    args = json.loads(i.get("arguments") or "{}")
                except ValueError:
                    args = {}
                step.calls.append(Call(i["call_id"], i["name"], args if isinstance(args, dict) else {}))
        return step

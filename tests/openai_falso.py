"""Imita a OpenAI para probar «Continuar con ChatGPT»: registro, tokens que rotan, modelos y respuestas por partes."""
import base64, hashlib, json, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode, urlparse

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa


class OpenAIFalso:
    def __init__(self):
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.codes, self.requests, self.auth, self.revoked = {}, [], [], []
        self.refresh, self.n, self.scope, self.replies, self.nonce, self.refresh_error, self.deny = "", 0, None, [], None, "", False
        me = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def out(self, code, body, kind="application/json", **headers):
                body = body if isinstance(body, bytes) else json.dumps(body).encode()
                self.send_response(code)
                for k, v in {"Content-Type": kind, "Content-Length": str(len(body)), **headers}.items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

            def bearer(self):
                return self.headers.get("Authorization") == f"Bearer acceso-{me.n}"

            def do_GET(self):
                u = urlparse(self.path)
                q = {k: v[0] for k, v in parse_qs(u.query).items()}
                if u.path == "/authorize":
                    me.auth.append(q)
                    if me.deny:
                        back = {"error": "access_denied", "state": q["state"]}
                    else:
                        client = "oaiapp_1" if q["client_id"] == "dynamic_agent_client" else q["client_id"]
                        me.codes["c1"] = {**q, "client": client}
                        back = {"code": "c1", "state": q["state"], "client_id": client}
                    return self.out(302, b"", Location=q["redirect_uri"] + "?" + urlencode(back))
                if u.path == "/jwks":
                    k = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(me.key.public_key()))
                    return self.out(200, {"keys": [{**k, "kid": "k1", "alg": "RS256", "use": "sig"}]})
                if u.path == "/v1/models":
                    return self.out(200, {"models": [{"slug": "gpt-6.2-sol", "display_name": "GPT-6.2 Sol", "visibility": "list"},
                                                     {"slug": "oculto", "display_name": "x", "visibility": "hide"}]}) if self.bearer() else self.out(401, {"detail": "no"})
                self.out(404, {})

            def do_POST(self):
                raw = self.rfile.read(int(self.headers["Content-Length"]))
                if self.path == "/v1/responses":
                    if not self.bearer():
                        return self.out(401, {"detail": "no"})
                    me.requests.append(json.loads(raw))
                    r = me.replies.pop(0) if me.replies else me.answer(me.requests[-1])
                    if isinstance(r, tuple):
                        return self.out(*r)
                    return self.out(200, "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in r).encode(), "text/event-stream")
                q = {k: v[0] for k, v in parse_qs(raw.decode()).items()}
                if self.path == "/revoke":
                    me.revoked.append(q)
                    return self.out(200, b"")
                if q["grant_type"] == "refresh_token":
                    if me.refresh_error or q["refresh_token"] != me.refresh:
                        return self.out(400, {"error": me.refresh_error or "refresh_token_reused"})
                    return self.out(200, me.tokens(q["client_id"], ""))
                c = me.codes.pop(q["code"], None)
                good = c and base64.urlsafe_b64encode(hashlib.sha256(q["code_verifier"].encode()).digest()).rstrip(b"=").decode() == c["code_challenge"]
                if not good or q["client_id"] != c["client"] or q["redirect_uri"] != c["redirect_uri"]:
                    return self.out(400, {"error": "invalid_grant"})
                self.out(200, me.tokens(c["client"], me.nonce or c["nonce"], me.scope or c["scope"]))
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.srv.daemon_threads = True
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_port}"

    def tokens(self, client, nonce, scope=""):
        self.n += 1
        self.refresh = f"renovar-{self.n}"
        idt = jwt.encode({"iss": self.url, "aud": client, "sub": "u1", "email": "bio@example.com", "nonce": nonce, "exp": time.time() + 600},
                         self.key, algorithm="RS256", headers={"kid": "k1"})
        return {"access_token": f"acceso-{self.n}", "refresh_token": self.refresh, "id_token": idt, "expires_in": 3600, "scope": scope}

    @staticmethod
    def text(t):
        item = {"type": "message", "id": "m1", "role": "assistant", "status": "completed", "content": [{"type": "output_text", "text": t, "annotations": []}]}
        return [*({"type": "response.output_text.delta", "delta": w + " "} for w in t.split()), {"type": "response.output_item.done", "item": item},
                {"type": "response.completed", "response": {"status": "completed", "output": [item], "usage": {"input_tokens": 100, "output_tokens": 9}}}]

    @staticmethod
    def tool(name, **args):
        items = [{"type": "reasoning", "id": "r1", "summary": [], "encrypted_content": "xx"},
                 {"type": "function_call", "id": "f1", "call_id": "call_1", "namespace": "craix", "name": name, "arguments": json.dumps(args), "status": "completed"}]
        return [*({"type": "response.output_item.done", "item": i} for i in items),
                {"type": "response.completed", "response": {"status": "completed", "output": items, "usage": {"input_tokens": 50, "output_tokens": 5}}}]

    def answer(self, body):
        """Sin guion: consulta el estado una vez y responde."""
        return self.text("Listo. La campaña está al día.") if body["input"][-1]["type"] == "function_call_output" else self.tool("get_pipeline_status")

    def connect(self, module, setattr_=setattr):
        for k, v in {"ISSUER": self.url, "AUTHORIZE": self.url + "/authorize", "TOKEN": self.url + "/token", "REVOKE": self.url + "/revoke",
                     "JWKS": self.url + "/jwks", "API": self.url + "/v1"}.items():
            setattr_(module, k, v)

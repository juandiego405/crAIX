"""
Recorre los videos con especie confirmada y guarda una sugerencia de comportamiento por video, en este equipo o con la IA que la persona elija.

Lo que se guarda (_craix_agente/comportamiento.json) es una sugerencia hasta que una persona la confirma, y queda al terminar cada video: si se
detiene, la proxima vez sigue con lo que falta. El procesamiento de crAIX tiene prioridad: si empieza, el motor local se cierra y espera.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
import queue
import threading
import time
import uuid
from pathlib import Path

from .. import idioma
from ..agent.policy import AI_PREFIX, AgentError, _config_dir
from ..agent.store import AgentStore, now
from ..chat import claude_cli, consumo, revisor
from ..chat.providers import CLAUDE_MODELS, Cancelled, ProviderError
from ..review.service import ReviewError
from ..storage.escritor import Stale, claim
from . import analisis as A
from . import motor as M

log = logging.getLogger("craix.comportamiento")
TABLE = "comportamiento"
CLOUD = ("claude", "chatgpt")
PLAN = "claude_plan"                 # con la suscripcion: lo hace Claude Code, abierto por crAIX, con subagentes (chat/revisor.py)
BATCH, LEASE_S, QUIET_S = 4, 300, 400
# Primera estimacion por video, hasta tener las cifras de este equipo: local, medida con una RTX 5060 de portatil; nube, por el tamaño de las imagenes.
FIRST = {"local": {"s": 7.5, "tokens": 0, "entrada": 0, "salida": 0}, PLAN: {"s": 6.0, "tokens": 0, "entrada": 0, "salida": 0},
         "nube": {"s": 3.0, "tokens": 8300, "entrada": 7800, "salida": 500}}
OPEN_S = 25
SHORT, LONG = 300, 2000                # letras de la descripcion y del detalle por momentos
_lock = threading.Lock()


class _Skip(Exception):
    """Ese video no se puede analizar; los demas siguen."""


def _pace_file() -> Path:
    return _config_dir() / "comportamiento.json"


def _pace() -> dict:
    try:
        d = json.loads(_pace_file().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _learn(key: str, n: int, seconds: float, tokens_in: int, tokens_out: int) -> None:
    """Ritmo real de este equipo: con el se calculan las proximas estimaciones. Pesa mas lo reciente."""
    if n < 3:
        return
    try:
        with _lock:
            d = _pace()
            new, old = {"s": seconds / n, "entrada": tokens_in / n, "salida": tokens_out / n}, d.get(key)
            if old:
                new = {k: 0.4 * old.get(k, v) + 0.6 * v for k, v in new.items()}
            d[key] = {**{k: round(v, 2) for k, v in new.items()}, "n": (old or {}).get("n", 0) + n}
            _pace_file().parent.mkdir(parents=True, exist_ok=True)
            tmp = _pace_file().with_suffix(".tmp")
            tmp.write_text(json.dumps(d), encoding="utf-8")
            tmp.replace(_pace_file())
    except OSError as exc:
        log.warning(f"No se guardó el ritmo del análisis: {exc}")


def confirmed(f: dict) -> bool:
    """Todas las especies del video las decidio una persona (lo que acepto la IA no basta)."""
    return all(a["status"] in ("aceptado", "corregido") and a["species"] and not str(a["reviewer"] or "").startswith(AI_PREFIX) for a in f["animals"])


def verified(f: dict) -> bool:
    """Como lo muestra la pantalla: «Verificado», lo haya aceptado una persona o la IA."""
    return all(a["status"] in ("aceptado", "corregido") and a["species"] for a in f["animals"])


def _wild(f: dict) -> bool:
    """Nada de personas ni de archivos en blanco."""
    return bool(A.species(f)) and not any((t.get("genero") or "").lower() == "homo" or t.get("nivel") in ("ninguno", None) for t in A.species(f))


def _current(r: dict | None, f: dict, lang: str) -> bool:
    """Ese analisis sirve: es de estos animales y, si nadie lo ha confirmado, esta en el idioma de la pantalla."""
    return bool(r) and r.get("firma") == A.signature(f) and (r["estado"] != "sugerido" or r.get("proveedor") == "agente" or r.get("idioma") == lang)


def _version(r: dict) -> str:
    """Huella de lo que la pantalla muestra de un analisis."""
    seen = [r.get(k) for k in ("conductas", "que_se_ve", "estado", "persona", "revisado")]
    if r.get("detalle") or r.get("nueva"):
        seen += [r.get("detalle"), r.get("nueva")]
    return hashlib.sha1(json.dumps(seen).encode()).hexdigest()[:12]


def _public(r: dict) -> dict:
    out = {**{k: v for k, v in r.items() if k != "firma"}, "que_se_ve": A.shown(r), "version": _version(r)}
    if r.get("nueva"):
        out["nueva"] = {**{k: v for k, v in r["nueva"].items() if k != "firma"}, "que_se_ve": A.shown(r["nueva"])}
    return out


def _lines(text: str | None) -> str:
    """El detalle conserva un renglon por momento."""
    return "\n".join(x for x in (" ".join(ln.split()) for ln in str(text or "").splitlines()) if x)


def _same(r: dict, seen: str | None, vid: str, mine: str) -> None:
    if seen is None or seen == _version(r):
        return
    names = ", ".join(A.NAMES[k] for k in r["conductas"] if k in A.NAMES) or "sin conductas"
    raise Stale({"archivo": Path(vid).name, "suya": mine, "version": _version(r),
                 "cambios": [{"actual": f"{names}. {A.shown(r)}", "quien": r.get("persona") or "", "cuando": str(r.get("revisado") or "").replace("T", " ")}]})


class Behavior:
    def __init__(self, svc):
        self.svc = svc
        self.files = M.Files()
        self.engine = M.Engine(self.files)
        self.run: dict | None = None
        self.thread: threading.Thread | None = None
        self.halt = threading.Event()
        self.plan: dict | None = None                                     # lo que falta repartir entre los agentes de Claude Code
        self._turn = threading.RLock()
        self.talk = ""                                                    # la conversacion de Claude Code que abrio este analisis
        self._start = threading.Lock()
        self._phase: tuple = ((), 0.0)                                    # en que va el analisis de un solo video, y desde cuando
        self._past: dict[tuple[str, str], tuple[list, list]] = {}         # (carpeta, persona) -> (deshacer, rehacer); mientras crAIX siga abierto

    # ------------------------------------------------------------------ que hay
    def running(self) -> bool:
        return bool(self.plan or self.thread and self.thread.is_alive())

    def busy(self) -> bool:
        return self.running() or self.files.busy()

    def local(self) -> bool:
        return self.running() and self.run["opcion"] == "local"

    def account(self) -> dict:
        """Claude Code con la sesion del plan iniciada. Si cobra por uso no es el plan."""
        s = claude_cli.session()
        return {"listo": bool(s["sesion"] and not s["por_uso"]), "plan": s["plan"]}

    def processing(self) -> bool:
        return self.svc.jobs.is_running() or self.svc.stage3.is_running() or self.svc.orch.busy()

    def _videos(self, folder: Path) -> tuple[list[dict], int, int]:
        """(se pueden analizar, videos que esperan a que una persona confirme la especie, fotos)"""
        files = [f for f in self.svc.species.summary(folder)["files"] if not all(a["status"] == "sin_identificar" for a in f["animals"])]
        videos = [f for f in files if f["kind"] == "video"]
        ok = [f for f in videos if confirmed(f)]
        return [f for f in ok if _wild(f)], len(videos) - len(ok), len(files) - len(videos)

    def options(self, folder: str) -> dict:
        """Todo lo que la pantalla necesita para elegir. No consulta a ninguna IA."""
        folder = self.svc.policy.folder(folder)
        ready, waiting, photos = self._videos(folder)
        done = AgentStore(folder).table(TABLE)
        lang = idioma.current()
        todo = [f["id"] for f in ready if not _current(done.get(f["id"]), f, lang)]
        pace, gpu = _pace(), M.gpu()
        st = self.svc.chat.status(False)
        by = {p["id"]: p for p in st["proveedores"]}

        def each(key: str, kind: str) -> dict:
            p = {**FIRST[kind], **pace.get(key, {})}
            return {"s": p["s"], "tokens": round(p["entrada"] + p["salida"]) if kind == "nube" else 0, "medido": key in pace,
                    "entrada": p["entrada"], "salida": p["salida"]}
        local = {"id": "local", "listo": self.files.ready(), "motor": self.files.state(), "gpu": gpu, "abrir_s": OPEN_S, "modelo": M.MODEL,
                 "video": each("local", "local") if gpu or "local" in pace else None,
                 "memoria": round(M.free_ram(), 1), "memoria_minima": M.CARD_START if self.engine.alive() else M.limits()[0]}
        cost = lambda m, e: round((e["entrada"] * m["usd_entrada"] + e["salida"] * m["usd_salida"]) / 1e6, 5)            # noqa: E731
        claude = [{"id": m["id"], "nombre": m["nombre"], "video": (e := each("claude|" + m["id"], "nube")), "usd": cost(m, e)} for m in by["claude"]["modelos"]]
        gpt = []
        if by["chatgpt"].get("sesion"):
            found = by["chatgpt"]["modelos"]
            if not found:
                try:
                    from ..chat import chatgpt
                    found = self.svc.chat._prefer(chatgpt.ACCOUNT.models())
                except (ProviderError, OSError, ValueError):
                    found = []
            gpt = [{"id": m["id"], "nombre": m["nombre"], "video": each("chatgpt|" + m["id"], "nube"), "preferido": m.get("preferido", False)}
                   for m in found if m.get("vision", True)]
        limit = float(st["limite_usd"] or 0)
        return {"pendientes": todo, "analizados": len(ready) - len(todo), "sin_confirmar": waiting, "fotos": photos,
                "opciones": [local, {"id": "claude", "listo": bool(by["claude"]["clave"]), "modelos": claude, "limite_usd": limit},
                             {"id": "chatgpt", "listo": bool(gpt), "sesion": bool(by["chatgpt"].get("sesion")), "modelos": gpt},
                             {"id": PLAN, **self.account(), "video": each(PLAN, PLAN)}]}

    def progress(self, folder: str) -> dict:
        """Liviano: la pantalla lo consulta mientras algo corre."""
        self._check()
        run = self.run if self.run and self.run["carpeta"] == str(self.svc.policy.folder(folder)) else None
        return {"corrida": {**run, "avance": self._share(run)} if run else None, "corriendo": self.running(), "motor": self.files.state()}

    def _share(self, run: dict) -> float:
        """De 0 a 1. Con un solo video no hay cuenta que mostrar: se estima por lo que tarda en este equipo, sin llegar nunca al final antes de tiempo."""
        if not run.get("video"):
            return round((run["hechos"] + run["omitidos"]) / max(1, run["total"]), 3)
        if run["estado"] != "en_curso":
            return 1.0
        if self._phase[0] != (run["id"], run["titulo"]):
            self._phase = ((run["id"], run["titulo"]), time.monotonic())
        each = _pace().get("local", FIRST["local"])["s"]
        opening, gone = OPEN_S / (OPEN_S + each), time.monotonic() - self._phase[1]
        share = lambda length: 1 - 0.5 ** (2.5 * gone / max(1, length))          # si tarda mas de lo esperado, sigue avanzando cada vez mas lento # noqa: E731
        return round(opening + (1 - opening) * share(each) if run["titulo"].startswith("Mirando") else opening * share(OPEN_S), 3)

    def results(self, folder: str) -> dict:
        folder = self.svc.policy.folder(folder)
        return {"videos": {k: _public(v) for k, v in AgentStore(folder).table(TABLE).items()},
                "nombres": A.NAMES, "importantes": A.KEY}

    # ------------------------------------------------------------------ analizar
    def start(self, folder: str, option: str, model: str = "", ids: list[str] | None = None, replace: bool = False,
              video: str = "") -> dict:
        """`video`: solo ese, pedido desde su tarjeta. Basta que su especie diga «Verificado», y lo ya revisado por una persona no se pierde."""
        folder = self.svc.policy.folder(folder)
        self._check()
        if option not in ("local", PLAN, *CLOUD):
            raise AgentError("Elija con qué analizar.")
        claim(folder)                            # antes de gastar: al terminar ya no habria donde guardarlo
        with self._start:
            if self.running():
                raise AgentError("Ya hay un análisis en curso.")
            if option == "local":
                if not self.files.ready():
                    raise AgentError("Primero descargue el análisis en este equipo.")
                if self.processing():
                    raise AgentError("crAIX está procesando y usa la tarjeta gráfica. Inicie el análisis cuando termine.")
                model = M.MODEL
            elif option == PLAN:
                self.svc.policy.require("propuesta", "Analizar con una IA en la nube")
                if not self.account()["listo"]:
                    raise AgentError("Primero conecte su cuenta de Claude en los ajustes de INGA.")
                term = self.svc.chat.terminal
                if term.alive and term.session != self.talk and not replace:
                    raise AgentError("CONVERSACION_ABIERTA: hay una conversación con Claude abierta en INGA.")
                model = "Claude Code"
            else:
                self.svc.policy.require("propuesta", "Analizar con una IA en la nube")
                who = next(p for p in self.svc.chat.status(False)["proveedores"] if p["id"] == option)
                if not (who["clave"] if option == "claude" else who.get("sesion")):
                    raise AgentError(f"Primero conecte {'Claude' if option == 'claude' else 'ChatGPT'} en los ajustes de INGA.")
                model = model or self.svc.chat._default_model(option)
                if option == "claude" and model not in CLAUDE_MODELS:
                    raise AgentError("Ese modelo de Claude no está disponible.")
                self.svc.chat._provider(option, model, [], A.SYSTEM)                        # lo que falle, aqui y no a mitad de camino
            done = AgentStore(folder).table(TABLE)
            ready = [] if video else self._videos(folder)[0]
            if video:
                todo = [self._one(folder, video)]
                if (old := done.get(video)) and (old.get("nueva") or old["estado"] == "sugerido" and old.get("proveedor") == "agente"):
                    raise AgentError("Ese video tiene un análisis de INGA por confirmar. Confírmelo o elimínelo antes de pedir otro." if not old.get("nueva")
                                     else "Ese video ya tiene otro análisis por elegir.")
            elif ids is None:
                todo = [f for f in ready if not _current(done.get(f["id"]), f, idioma.current())]
            else:
                want = set(ids)
                todo = [f for f in ready if f["id"] in want]                                # pedido a proposito: se vuelve a mirar
            if not todo:
                raise AgentError("No hay videos por analizar. Se analizan los que tienen la especie confirmada por una persona.")
            self.halt.clear()
            self.run = {"id": uuid.uuid4().hex[:8], "carpeta": str(folder), "opcion": option, "modelo": model, "estado": "en_curso",
                        "titulo": "Abriendo el análisis" if option == "local" else "Preparando", "total": len(todo), "hechos": 0, "omitidos": 0,
                        "importantes": 0, "tokens": 0, "usd": 0.0, "faltan_s": None, "mensaje": "", "video": video, "idioma": idioma.current()}
            if option == PLAN:
                self._open(folder, self.run, todo)
                return self.run
            self.thread = threading.Thread(target=self._work, args=(folder, self.run, todo), name="craix-comportamiento", daemon=True)
            self.thread.start()
        return self.run

    def stop(self) -> None:
        self.halt.set()
        with self._turn:
            if self.plan:
                self._end("detenido", "Detenido. Lo ya analizado se conserva.")
                term = self.svc.chat.terminal
                if term.alive and term.session == self.talk:
                    term.interrupt()

    # ---- con el plan de Claude: Claude Code pide los videos y guarda lo que ve; crAIX reparte, comprueba y lleva la cuenta
    def _open(self, folder: Path, run: dict, todo: list[dict]) -> None:
        run["titulo"] = "Abriendo Claude"
        t = time.monotonic()
        self.plan = {"folder": folder, "run": run, "todo": list(todo), "held": {}, "began": t, "last": t, "calls": 0, "n": 0, "t": {"s": 0.0, "in": 0, "out": 0}}
        try:
            got = self.svc.chat.terminal.open("claude", str(folder), text=revisor.ask_behavior(len(todo), BATCH),
                                              apart=bool(self.svc.chat.cfg.get("revision_aparte", True)))
            if not got.get("enviado"):
                raise AgentError("Esta instalación de Claude Code no permite empezar sola. Actualícela desde claude.com/claude-code.")
            self.talk = got["sesion"]
        except Exception:
            self.plan = self.run = None
            raise

    def _end(self, state: str, message: str = "") -> None:
        p, self.plan = self.plan, None
        run = p["run"]
        run.update(estado=state, mensaje=message, titulo="", faltan_s=None)
        if state == "terminado" and run["omitidos"]:
            run["mensaje"] = f"{run['omitidos']} video(s) no se pudieron analizar."
        _learn(PLAN, run["hechos"], p["t"]["s"], 0, 0)
        try:
            AgentStore(p["folder"]).log("comportamiento", run["modelo"], **{k: run[k] for k in ("estado", "hechos", "omitidos", "mensaje")})
        except OSError as exc:
            log.warning(f"No se anotó el análisis en la bitácora: {exc}")

    def _check(self) -> None:
        """Claude Code no avisa si termina antes, se cierra o se queda esperando una respuesta: se nota aqui."""
        with self._turn:
            p = self.plan
            if not p:
                return
            t, term = time.monotonic(), self.svc.chat.terminal
            if not p["todo"] and not p["held"]:
                self._end("terminado")
            elif t - p["began"] > 10 and not (term.alive and term.session == self.talk):
                self._end("detenido", "La conversación con Claude se cerró. Lo ya analizado se conserva; pulse Analizar para seguir.")
            elif t - p["last"] > QUIET_S:
                self._end("error", "Claude dejó de avanzar. Abra INGA para ver el motivo. Lo ya analizado se conserva.")
            elif not p["calls"] and t - p["began"] > 75:
                p["run"]["titulo"] = "Claude aún no empieza. Abra INGA por si pregunta algo"

    def batch(self, folder: Path) -> tuple[dict, list[str]]:
        """Los siguientes videos para un agente, reservados: dos agentes no reciben el mismo."""
        over = {"videos": {}, "nota": "No queda nada: responda «terminado»."}
        with self._turn:
            p = self.plan
            if not p or str(p["folder"]) != str(folder):
                return over, []
            t = time.monotonic()
            for k in [k for k, (_, until) in p["held"].items() if until < t]:
                p["todo"].append(p["held"].pop(k)[0])
            p["last"], p["calls"], p["run"]["titulo"] = t, p["calls"] + 1, "Mirando los videos"
            mine = {}
            for f in p["todo"][:BATCH]:
                p["n"] += 1
                mine[f"V{p['n']}"] = f
                p["held"][f"V{p['n']}"] = (f, t + LEASE_S)
            del p["todo"][:BATCH]
        told, shots = {}, []
        for k, f in mine.items():
            try:
                shots.append(A.sheet(self.svc.ev, folder, f))
                told[k] = A.subject(f, p["run"]["idioma"])
            except (ReviewError, FileNotFoundError, ValueError) as exc:
                with self._turn:
                    if p["held"].pop(k, None):
                        self._skip(p["run"], f, exc)
        if mine and not told:
            return self.batch(folder)
        return ({"videos": told, "como": A.how(p["run"]["idioma"]), "siga": "Las imágenes van en el mismo orden. Responda todos con save_behavior."}, shots) if told else (over, [])

    def save(self, folder: Path, answers: dict, model: str = "") -> dict:
        with self._turn:
            p = self.plan
            if not p or str(p["folder"]) != str(folder):
                raise AgentError("Ese análisis ya no está en curso. Responda «terminado».")
            lost = [k for k in answers if k not in p["held"]]
            if lost or not answers:
                raise AgentError(f"Esos videos no están reservados: {', '.join(lost) or 'ninguno'}. Use las claves que le dio get_behavior_videos.")
            for k, a in answers.items():
                odd = [c for c in a.get("si") or [] if c not in A.ASK]
                if odd or not str(a.get("que_se_ve") or "").strip():
                    raise AgentError(f"{k}: " + (f"claves que no existen: {', '.join(odd)}." if odd else "falta que_se_ve."))
            t = time.monotonic()
            each, p["last"] = (t - p["last_done"] if "last_done" in p else t - p["began"]) / len(answers), t
            p["last_done"] = t
            p["run"]["modelo"] = model or p["run"]["modelo"]
            for k, a in answers.items():
                f, _ = p["held"][k]
                self._done(folder, p["run"], f, {**a, **{c: "si" for c in a.get("si") or []}}, p["t"], each)
                del p["held"][k]
            left = len(p["todo"])
            self._check()
        return {"guardados": len(answers), "quedan": left, "nota": "Responda «siga»." if left else "Responda «terminado»."}

    def _work(self, folder: Path, run: dict, todo: list[dict]) -> None:
        t = {"s": 0.0, "in": 0, "out": 0}
        try:
            (self._local if run["opcion"] == "local" else self._cloud)(folder, run, todo, t)
            run["estado"] = "terminado"
            if run["omitidos"]:
                run["mensaje"] = f"{run['omitidos']} video(s) no se pudieron analizar."
        except (M.Stopped, Cancelled):
            run["estado"], run["mensaje"] = "detenido", "Detenido. Lo ya analizado se conserva."
        except (M.EngineError, ProviderError, ReviewError, OSError) as exc:
            run["estado"], run["mensaje"] = "error", str(exc)
        except Exception as exc:                         # noqa: BLE001 - la persona debe ver que fallo
            log.exception("Falló el análisis de comportamiento")
            run["estado"], run["mensaje"] = "error", f"Error inesperado: {exc}"
        finally:
            self.engine.stop()
            run["titulo"], run["faltan_s"] = "", None
            _learn("local" if run["opcion"] == "local" else f"{run['opcion']}|{run['modelo']}", run["hechos"], t["s"], t["in"], t["out"])
            try:
                AgentStore(folder).log("comportamiento", run["modelo"], **{k: run[k] for k in ("estado", "hechos", "omitidos", "tokens", "usd", "mensaje")})
            except OSError as exc:
                log.warning(f"No se anotó el análisis en la bitácora: {exc}")

    def propose(self, folder: Path, vid: str, text: str, yes: list[str], detail: str = "", proof: str = "", model: str = "") -> dict:
        """El analisis detallado que hizo el agente en la conversacion: queda como sugerencia en la tarjeta del video. Lo que ya reviso una
        persona no se toca: el nuevo queda a su lado, hasta que ella elija."""
        text, detail = " ".join(str(text or "").split()), _lines(detail)
        if odd := [c for c in yes if c not in A.ASK]:
            raise AgentError(f"Claves que no existen: {', '.join(odd)}. Existen: {', '.join(A.ASK)}.")
        if not text:
            raise AgentError("Falta que_se_ve.")
        for name, t, top in (("que_se_ve", text, SHORT), ("detalle", detail, LONG)):
            if len(t) > top:
                raise AgentError(f"{name} tiene {len(t)} letras y caben {top}: resúmalo y guárdelo otra vez.")
        try:
            f = self._one(folder, vid)
        except AgentError:
            raise AgentError("No se guardó: solo se guarda el comportamiento de videos con la especie verificada. Use el id exacto del video; "
                             "si es ese, pídale a la persona que verifique la especie en «Identificar especies» y que después le pida guardarlo.") from None
        claim(folder)
        r = {**self._row(f, {"que_se_ve": text, "prueba": proof, **{c: "si" for c in yes}}, model or "agente", "agente"), "detalle": detail}
        kept = self._suggest(folder, vid, r, model or "agente")
        return {"guardado": vid, "nombre": Path(vid).name, "nota": "Quedó como sugerencia. Le sale a la persona aquí mismo, encima de donde escribe, con el botón «Aprobar» o «Aprobar todos»: ahí la aprueba o la rechaza, "
                "uno por uno o todos juntos. Para corregir el texto, se abre el video en Resumen."
                + (" Ya había un análisis revisado por una persona: no se cambió; ella elige cuál deja." if kept else "")}

    def _one(self, folder: Path, vid: str) -> dict:
        f = next((x for x in self.svc.species.summary(folder)["files"] if x["id"] == vid and x["kind"] == "video" and verified(x) and _wild(x)), None)
        if f is None:
            raise AgentError("Ese video no se puede analizar: necesita la especie verificada de un animal.")
        return f

    def _suggest(self, folder: Path, vid: str, r: dict, model: str) -> bool:
        """Guarda una sugerencia para un video. Cierto si una persona ya lo habia revisado: lo suyo sigue igual y el nuevo queda a su lado."""
        st = AgentStore(folder)
        with st.lock:
            old = st.table(TABLE).get(vid)
            kept = bool(old and old["estado"] != "sugerido")
            st.update_table(TABLE, {vid: {**old, "nueva": r} if kept else r})
        st.log("comportamiento_propuesto", AI_PREFIX + model, archivo=vid, conductas=r["conductas"], reemplaza=None if kept else old)
        return kept

    @staticmethod
    def _row(f: dict, said: dict, model: str, source: str, lang: str = "") -> dict:
        return {**A.result(f, said, lang or idioma.current(), source), "especie": ", ".join(x["nombre_comun"] or x["nombre_cientifico"] for x in A.species(f)), "estado": "sugerido", "modelo": model,
                "proveedor": source, "fecha": now()}

    def _done(self, folder: Path, run: dict, f: dict, said: dict, t: dict, took: float) -> None:
        r = self._row(f, said, run["modelo"], run["opcion"], run["idioma"])
        if run.get("video"):
            self._suggest(folder, f["id"], r, run["modelo"])
        else:
            AgentStore(folder).update_table(TABLE, {f["id"]: r})
        run["hechos"] += 1
        run["importantes"] += any(k in r["conductas"] for k in A.KEY)
        t["s"] += took
        run["faltan_s"] = round(t["s"] / run["hechos"] * (run["total"] - run["hechos"] - run["omitidos"]))

    def _skip(self, run: dict, f: dict, exc: Exception) -> None:
        run["omitidos"] += 1
        log.warning(f"Comportamiento: se omitió {f['id']}: {exc}")

    # ---- en este equipo
    def _local(self, folder: Path, run: dict, todo: list[dict], t: dict) -> None:
        cut = lambda: self.halt.is_set() or self.processing()                                                          # noqa: E731
        todo, broke = list(todo), 0
        while todo:
            if self.halt.is_set():
                raise M.Stopped
            if self.processing():                        # MegaDetector y SpeciesNet tienen prioridad en la tarjeta grafica
                self.engine.stop()
                run["titulo"] = "En pausa: crAIX está procesando"
                self.halt.wait(1)
                continue
            f = todo[0]
            try:
                if not self.engine.alive():
                    run["titulo"] = "Abriendo el análisis"
                    self.svc.jobs.release()
                    self.engine.start(cut)
                run["titulo"] = "Mirando los videos"
                began = time.monotonic()
                shots = A.images(self.svc.ev, folder, f, cloud=False)
                text, tokens = self.engine.ask(A.question(f, run["idioma"], short=True), shots, A.schema(f, run["idioma"]), cut)
                self._done(folder, run, f, A.parse(text), t, time.monotonic() - began)
                broke = 0
            except M.Stopped:
                if self.halt.is_set():
                    raise
                continue                                 # empezo un procesamiento: este video se repite despues
            except (ReviewError, FileNotFoundError, ValueError) as exc:
                self._skip(run, f, exc)
            except OSError as exc:
                broke += 1
                self.engine.stop()
                if broke > 2:
                    raise M.EngineError("El análisis en este equipo falló varias veces seguidas. Pruebe cerrar otros programas o use una IA en la nube.") from exc
                if broke == 1:
                    continue                             # el motor se cerro: se abre otra vez y se repite el video
                self._skip(run, f, exc)
            todo.pop(0)

    # ---- con una IA en la nube: varios videos a la vez
    def _cloud(self, folder: Path, run: dict, todo: list[dict], t: dict) -> None:
        run["titulo"] = "Mirando los videos"
        limit = float(self.svc.chat.cfg.get("limite_usd") or 0)
        width = min(len(todo), max(1, int(self.svc.chat.cfg.get("consultas_a_la_vez", 4))))
        work: queue.Queue = queue.Queue()
        for f in todo:
            work.put(f)
        fail: list[Exception] = []
        mine = threading.Lock()
        quit_ = lambda: self.halt.is_set() or bool(fail)                                                               # noqa: E731

        def one(f: dict, wait: bool = True) -> None:
            began = time.monotonic()
            ai = self.svc.chat._provider(run["opcion"], run["modelo"], [], A.SYSTEM)
            ai.user(A.question(f, run["idioma"]), [("image/jpeg", b) for b in A.images(self.svc.ev, folder, f, cloud=True)])
            for last in (False, True):
                said: list[str] = []
                try:
                    step = ai.step(said.append, quit_)
                except ProviderError:                    # quizas fueron muchas a la vez: una sola repeticion, con calma
                    if not wait or quit_():
                        raise
                    self.halt.wait(6)
                    return one(f, False)
                with mine:
                    run["tokens"] += step.tokens_in + step.tokens_out
                    run["usd"] = round(run["usd"] + step.usd, 4)
                    t["in"] += step.tokens_in
                    t["out"] += step.tokens_out
                consumo.add(run["opcion"], run["modelo"], step)
                try:
                    data = A.parse("".join(said))
                    break
                except ValueError as exc:
                    if last:
                        raise _Skip(str(exc))
                    ai.user("No es el JSON pedido. Conteste otra vez, solo con el objeto JSON completo.")
            with mine:
                self._done(folder, run, f, data, t, (time.monotonic() - began) / width)

        def worker() -> None:
            while not quit_():
                try:
                    f = work.get_nowait()
                except queue.Empty:
                    return
                if limit and run["usd"] >= limit:
                    fail.append(ProviderError(f"Se llegó al límite de gasto (US$ {limit:g}). Lo ya analizado se conserva; puede subirlo en Ajustes de INGA."))
                    return
                try:
                    one(f)
                except (_Skip, ReviewError, FileNotFoundError, ValueError) as exc:
                    with mine:
                        self._skip(run, f, exc)
                except Exception as exc:                 # noqa: BLE001 - lo informa _work
                    fail.append(exc)
        crew = [threading.Thread(target=worker, name=f"craix-comportamiento-{i}", daemon=True) for i in range(width)]
        for c in crew:
            c.start()
        for c in crew:
            c.join()
        if self.halt.is_set():
            raise Cancelled
        if fail:
            raise fail[0]

    # ------------------------------------------------------------------ la persona decide
    def decide(self, folder: str, vid: str, person: str, behaviors: list[str] | None, text: str | None = None,
               seen: str | None = None, detail: str | None = None) -> dict:
        """Confirma lo sugerido o lo corrige (behaviors, text y detail: lo que la persona deja). seen: la version que mostraba la pantalla."""
        folder, person = self.svc.policy.folder(folder), self._person(person)
        st = AgentStore(folder)
        with st.lock:
            r = st.table(TABLE).get(vid)
            if not r:
                raise AgentError("Ese video todavía no tiene análisis.")
            _same(r, seen, vid, "confirmar lo que mostraba la pantalla" if behaviors is None and text is None and detail is None else
                  (", ".join(A.NAMES[k] for k in A.NAMES if k in (behaviors or [])) or "sin conductas") + (f". {' '.join(text.split())}" if text else ""))
            said, told = r.get("sugeridas", r["conductas"]), A.shown({**r, "que_se_ve": r.get("descripcion_ia", r["que_se_ve"])})
            seen = A.shown(r) if text is None else " ".join(text.split())[:SHORT]
            more, first = r.get("detalle", "") if detail is None else _lines(detail)[:LONG], r.get("detalle_ia", r.get("detalle", ""))
            keep = [k for k in A.NAMES if k in (r["conductas"] if behaviors is None else behaviors)]
            old, r = r, {**r, "sugeridas": said, "conductas": keep, "descripcion_ia": told, "que_se_ve": seen,
                 "estado": "confirmado" if set(keep) == set(said) and seen == told and more == first else "corregido", "persona": person,
                 "revisado": now(), **({"detalle": more, "detalle_ia": first} if more or first else {})}
            st.update_table(TABLE, {vid: r})
            self._remember(folder, person, vid, old, r)
        st.log("comportamiento_revisado", person, archivo=vid, estado=r["estado"], conductas=keep)
        return _public(r)

    def choose(self, folder: str, vid: str, person: str, use: bool, seen: str | None = None) -> dict:
        """La IA analizo otra vez un video ya revisado: la persona deja el nuevo (queda confirmado por ella) o conserva el suyo."""
        folder, person = self.svc.policy.folder(folder), self._person(person)
        st = AgentStore(folder)
        with st.lock:
            old = st.table(TABLE).get(vid)
            if not old or not old.get("nueva"):
                raise AgentError("Ese video no tiene otro análisis por elegir.")
            _same(old, seen, vid, "usar el análisis nuevo" if use else "conservar el anterior")
            r = {**old["nueva"], "estado": "confirmado", "persona": person, "revisado": now()} if use else {k: v for k, v in old.items() if k != "nueva"}
            st.update_table(TABLE, {vid: r})
            self._remember(folder, person, vid, old, r)
        st.log("comportamiento_elegido", person, archivo=vid, elige="nuevo" if use else "anterior", deja=old if use else old["nueva"])
        return _public(r)

    # ---- lo mismo, desde las decisiones de INGA: varios a la vez o uno por uno
    def waiting(self, folder: Path) -> dict:
        """Cuantos analisis esperan a la persona, y una huella para saber si la lista cambio. Liviano: el chat lo consulta cada pocos segundos."""
        rows = sorted((k, _version(r)) for k, r in AgentStore(folder).table(TABLE).items() if r["estado"] == "sugerido" or r.get("nueva"))
        return {"total": len(rows), "clave": hashlib.sha1(json.dumps(rows).encode()).hexdigest()[:12] if rows else ""}

    def to_decide(self, folder: str) -> list[dict]:
        """Los analisis por confirmar, lo mas llamativo primero."""
        folder = self.svc.policy.folder(folder)
        info = {f["id"]: f for f in self.svc.species.summary(folder)["files"]}
        out = []
        for k, r in AgentStore(folder).table(TABLE).items():
            if (r["estado"] == "sugerido" or r.get("nueva")) and (f := info.get(k)):
                new = r.get("nueva") or r
                out.append({"id": k, "nombre": f["name"], "camara": f["camera"], "especie": new["especie"], "conductas": [A.NAMES[c] for c in new["conductas"] if c in A.NAMES],
                            "se_ve": A.shown(new), "version": _version(r), "reemplaza": bool(r.get("nueva")), "foto": A.main_animal(f)["crop"] if f["animals"] else "",
                            "destacado": any(c in A.KEY for c in new["conductas"])})
        return sorted(out, key=lambda x: (not x["destacado"], x["id"]))

    def decide_many(self, folder: str, seen: dict[str, str], person: str, yes: bool) -> dict:
        """Aprueba o rechaza los que la persona tenia a la vista. Uno que cambio entretanto no se toca y se dice cual; los demas siguen."""
        where, person = self.svc.policy.folder(folder), self._person(person)
        done, failed = [], []
        for vid, version in seen.items():
            try:
                r = AgentStore(where).table(TABLE).get(vid) or {}
                if r.get("nueva"):
                    self.choose(folder, vid, person, yes, version)
                elif r.get("estado") != "sugerido":
                    raise AgentError("ya estaba decidido.")
                elif yes:
                    self.decide(folder, vid, person, None, seen=version)
                else:
                    self.remove(folder, vid, person, version)
                done.append(vid)
            except Stale:
                failed.append({"id": vid, "error": f"{Path(vid).name}: cambió mientras lo miraba. Revíselo otra vez."})
            except AgentError as exc:
                failed.append({"id": vid, "error": f"{Path(vid).name}: {exc}"})
        return {"hechos": done, "fallidas": failed}

    def remove(self, folder: str, vid: str, person: str, seen: str | None = None) -> dict:
        """Borra el analisis de un video, que vuelve a quedar por analizar. Lo borrado queda en la bitacora."""
        folder, person = self.svc.policy.folder(folder), self._person(person)
        st = AgentStore(folder)
        with st.lock:
            if here := st.table(TABLE).get(vid):
                _same(here, seen, vid, "eliminar el análisis")
            old = st.drop_row(TABLE, vid)
            if not old:
                raise AgentError("Ese video todavía no tiene análisis.")
            self._remember(folder, person, vid, old, None)
        st.log("comportamiento_eliminado", person, archivo=vid, analisis=old)
        return {"id": vid}

    def _remember(self, folder: Path, person: str, vid: str, old: dict, new: dict | None) -> None:
        past, ahead = self._past.setdefault((str(folder), person), ([], []))
        past.append((vid, old, new))
        del past[:-100]
        ahead.clear()

    def undo(self, folder: str, person: str, again: bool = False) -> dict:
        """Deshace la ultima decision de esa persona en esa carpeta; con `again`, la rehace."""
        folder, person = self.svc.policy.folder(folder), self._person(person)
        st = AgentStore(folder)
        with st.lock:
            past, ahead = self._past.get((str(folder), person), ([], []))
            source, target = (ahead, past) if again else (past, ahead)
            if not source:
                raise AgentError(f"No hay nada que {'rehacer' if again else 'deshacer'} en Comportamiento.")
            vid, old, new = source[-1]
            here, back = (old, new) if again else (new, old)
            if st.table(TABLE).get(vid) != here:         # otra persona o un analisis nuevo lo cambio: no se pisa
                source.pop()
                raise AgentError("Ese video cambió después; no se modificó.")
            if back is None:
                st.drop_row(TABLE, vid)
            else:
                st.update_table(TABLE, {vid: back})
            target.append(source.pop())
        st.log("comportamiento_rehecho" if again else "comportamiento_deshecho", person, archivo=vid, estado=back["estado"] if back else "eliminado")
        return {"id": vid, "video": _public(back) if back else None}

    @staticmethod
    def _person(name: str) -> str:
        name = (name or "").strip()
        if not name or name.startswith(AI_PREFIX):
            raise AgentError("Escriba su nombre para registrar la revisión.")
        return name

    def table(self, folder: str) -> str:
        """CSV para Excel: una fila por video y una columna por conducta."""
        folder = self.svc.policy.folder(folder)
        done = AgentStore(folder).table(TABLE)
        info = {f["id"]: f for f in self.svc.species.summary(folder)["files"]}
        safe = lambda v: "'" + v if isinstance(v, str) and v[:1] in "=+-@\t\r" else v                                 # noqa: E731
        out = io.StringIO()
        w = csv.writer(out, delimiter=";", lineterminator="\r\n")
        w.writerow(["Cámara", "Archivo", "Fecha y hora", "Especie", *A.NAMES.values(), "Segundos a la vista", "Descripción", "Detalle", "Estado", "Revisó", "Modelo"])
        for k, r in sorted(done.items()):
            f = info.get(k)
            if not f:
                continue
            w.writerow([safe(x) for x in (f["camera"], f["name"], f["timestamp"] or "", r["especie"], *("sí" if c in r["conductas"] else "no" for c in A.NAMES),
                        str((r.get("movimiento") or {}).get("segundos", "")).replace(".", ","), A.shown(r), r.get("detalle", ""), r["estado"], r.get("persona", ""), r["modelo"])])
        return "\ufeff" + out.getvalue()

    def brief(self, folder: Path, species: str = "") -> dict:
        """Lo que se le entrega al agente si la persona le pregunta: solo texto, sin imagenes."""
        done = AgentStore(folder).table(TABLE)
        rows = [(k, r) for k, r in done.items() if species.strip().lower() in r["especie"].lower()]
        tally: dict[str, dict] = {}
        for _, r in rows:
            e = tally.setdefault(r["especie"], {"videos": 0, "revisados_por_persona": 0, "conductas": {}})
            e["videos"] += 1
            e["revisados_por_persona"] += r["estado"] != "sugerido"
            for c in r["conductas"]:
                e["conductas"][A.NAMES[c]] = e["conductas"].get(A.NAMES[c], 0) + 1
        rows.sort(key=lambda x: not any(c in x[1]["conductas"] for c in A.KEY))
        return {"por_especie": tally, "videos": [{"id": k, "especie": r["especie"], "conductas": [A.NAMES[c] for c in r["conductas"]], "se_ve": A.shown(r),
                                                  **({"detalle": r["detalle"]} if r.get("detalle") else {}),
                                                  "estado": r["estado"]} for k, r in rows[:40]], "total": len(rows),
                "nota": "«sugerido» lo propuso una IA y nadie lo ha confirmado: dígalo. Si no hay videos, la persona lo inicia en Resumen → Analizar comportamiento."}

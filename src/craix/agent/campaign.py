"""
Trabajos de larga duracion pedidos por un agente. Corren en hilos de crAIX, no del cliente MCP: siguen aunque se
cierre la consola. Las etapas las ejecutan JobManager y Stage3Runner, los mismos de la interfaz; aqui solo se
encadenan, se guarda el avance (_craix_agente/trabajos.json) y se espera a las personas donde el flujo lo exige.

  tipos: deteccion | reanalisis | especies | campana (deteccion -> reanalisis -> revision -> especies -> revision -> reporte)
         plan: los pasos que la persona pidio, en su orden; lo aprueba una vez (accion «programar_proceso») y corre solo
  estados: en_cola | en_curso | esperando_revision | pausado | interrumpido | terminado | cancelado | error
"""

from __future__ import annotations

import threading
import time
import uuid
from pathlib import Path

import cv2

from ..detection.drawing import draw_boxes, encode_preview
from ..storage import detections_json
from ..detection.megadetector import ANIMAL
from ..logging_setup import get_logger
from ..pipeline.state import CameraProgress, JobState
from ..review.service import WITHOUT
from .policy import AgentError
from .store import AgentStore, now

logger = get_logger(__name__)
# Pasos de un plan -> como se le muestran a la persona. «espera» va siempre primero.
PLAN = {"deteccion": "Buscar los animales (MegaDetector)", "ia_deteccion": "INGA revisa las detecciones dudosas", "revision": "Esperar a que usted revise las detecciones",
        "aprobar_deteccion": "Aprobar las detecciones a su nombre", "especies": "Identificar las especies (SpeciesNet)", "ia_especies": "INGA revisa las especies y deja sugerencias",
        "revision_especies": "Esperar a que usted confirme las especies", "aprobar_especies": "Aprobar las especies a su nombre", "reporte": "Hacer el informe"}
REVIEW = {"ia_deteccion": "deteccion", "ia_especies": "especies"}
STEPS = {"deteccion": ["deteccion"], "reanalisis": ["reanalisis"], "especies": ["revision", "especies"],
         "campana": ["deteccion", "reanalisis", "revision", "especies", "revision_especies", "reporte"]}
WORKING = ("en_cola", "en_curso")
WAITING = "esperando_revision"                          # ya proceso: solo mira si la persona termino, y no bloquea a los demas
FINAL = ("terminado", "cancelado", "error")


BUSY = "crAIX todavía está procesando esta campaña. Espere a que termine, o deténgalo para empezar otro."
STOPPED = "La persona lo detuvo en crAIX. No lo retome sin que ella lo pida (resume_processing)."


class _Stop(Exception):
    """El trabajo se detuvo (pausa, cancelacion o detenido desde la interfaz)."""


class Orchestrator:
    HEARD, QUIET = 120, 20                              # segundos: para que Claude reciba un pedido, y de calma para darlo por terminado

    def __init__(self, svc):
        self.svc = svc                                  # AgentService
        self.poll = 1.0
        self._lock = threading.RLock()
        self._work = threading.Lock()                   # un trabajo del agente usa la GPU a la vez
        self._live: dict[str, tuple[Path, dict, threading.Thread]] = {}
        self._signal: dict[str, str] = {}               # id -> pausar | cancelar

    # ------------------------------------------------------------------ estado
    def busy(self) -> bool:
        """Trabajando de verdad (esperar a una persona no mantiene crAIX abierto)."""
        with self._lock:
            return any(t.is_alive() and j["estado"] in WORKING for _, j, t in self._live.values())

    def active(self, folder: Path) -> bool:
        """Hay un trabajo del agente vivo en esta carpeta, tambien si espera una revision."""
        with self._lock:
            return any(f == folder and t.is_alive() for f, _, t in self._live.values())

    def covered(self, folder: Path) -> set[str]:
        """Camaras cuyas especies ya identificara un trabajo vivo cuando la persona termine de revisarlas."""
        with self._lock:
            return {c for f, j, t in self._live.values() if f == folder and t.is_alive() and "especies" in j["pasos"][j["paso"]:] for c in j["camaras"]}

    def _save(self, folder: Path, job: dict) -> None:
        job["actualizado"] = now()
        AgentStore(folder).update_table("trabajos", {job["id"]: job})

    def load(self, folder: Path) -> list[dict]:
        """Trabajos de la carpeta. Los que estaban corriendo cuando crAIX se cerro quedan «interrumpido»."""
        with self._lock:
            return self._load(folder)

    def _load(self, folder: Path) -> list[dict]:
        out = []
        for jid, job in AgentStore(folder).table("trabajos").items():
            live = self._live.get(jid)
            if live and live[2].is_alive():
                job = live[1]
            elif job["estado"] == WAITING and job["tipo"] != "plan":
                self._launch(folder, job)               # solo mira si la revision ya termino
            elif job["estado"] in (*WORKING, WAITING):   # un plan no arranca solo otro dia: ofrece continuar
                job["estado"], job["mensaje"] = "interrumpido", "crAIX se cerro durante el trabajo; use resume_processing."
                self._save(folder, job)
            out.append(job)
        return sorted(out, key=lambda j: j["creado"])

    def get(self, folder: Path, jid: str) -> dict:
        job = next((j for j in self.load(folder) if j["id"] == jid), None)
        if not job:
            raise AgentError(f"No existe el trabajo {jid}.")
        return job

    # ------------------------------------------------------------------ control
    def start(self, folder: Path, kind: str, cameras: list[str] | None, agent: dict, **options) -> dict:
        with self._lock:
            before = self.load(folder)
            if kind != "plan" and any(j["estado"] in WORKING for j in before):      # un plan espera su turno
                raise AgentError(BUSY)
            cams = [c.name for c in self.svc.folders.scan(folder)]
            unknown = set(cameras or []) - set(cams)
            if unknown:
                raise AgentError(f"No existen esas camaras: {', '.join(sorted(unknown))}. Hay: {', '.join(cams)}")
            job = {"id": f"T-{uuid.uuid4().hex[:8]}", "tipo": kind, "estado": "en_cola", "camaras": cameras or cams,
                   "opciones": options, "pasos": ["espera", *options["pasos"]] if kind == "plan" else [s for s in STEPS[kind] if s not in options.get("omitir", [])],
                   "paso": 0, "etapa": "", "mensaje": "", "terminado": None, "progreso": {}, "por_camara": [], "errores": [], "fallidos": [],
                   "resultados": {}, "agente": agent, "creado": now()}
            for j in before:                            # lo que quedo en pausa no se atraviesa en lo que la persona acaba de pedir
                if j["estado"] in ("pausado", "interrumpido") and (kind == "plan" or j["tipo"] in ("deteccion", "especies")):
                    self.signal(folder, j["id"], "cancelar")
            for j in before:                            # el que esperaba y queda cubierto por este se cierra: no se hace dos veces
                if j["estado"] != WAITING or (j["tipo"] == "plan" and kind != "plan"):
                    continue
                if kind == "plan" or set(j["camaras"]) <= set(job["camaras"]) and set(j["pasos"][j["paso"]:]) <= set(job["pasos"]):
                    self.signal(folder, j["id"], "cancelar")
            self._save(folder, job)
            AgentStore(folder).log("trabajo", agent.get("modelo") or "agente", trabajo=job["id"], tipo=kind,
                                   camaras=job["camaras"], opciones=options)
            self._launch(folder, job)
        return job

    def _launch(self, folder: Path, job: dict) -> None:
        with self._lock:
            self._signal.pop(job["id"], None)
            t = threading.Thread(target=self._run, args=(folder, job), name=f"craix-agente-{job['id']}", daemon=True)
            self._live[job["id"]] = (folder, job, t)
            t.start()

    def signal(self, folder: Path, jid: str, what: str) -> dict:
        job = self.get(folder, jid)
        live = self._live.get(jid)
        if live and live[2].is_alive():
            self._signal[jid] = what
            live[2].join(timeout=8)                     # el archivo en curso no se mueve; suele parar enseguida
            job = live[1]
        elif what == "cancelar" and job["estado"] not in FINAL:
            job["estado"] = "cancelado"
            self._save(folder, job)
        else:
            raise AgentError(f"El trabajo esta «{job['estado']}».")
        return job

    def resume(self, folder: Path, jid: str) -> dict:
        with self._lock:
            job = self.get(folder, jid)
            if job["estado"] not in ("pausado", "interrumpido", "error"):
                raise AgentError(f"El trabajo esta «{job['estado']}»: no hay nada que retomar.")
            if any(j["estado"] in WORKING for j in self.load(folder)):
                raise AgentError(BUSY)
            job["estado"], job["mensaje"] = "en_cola", ""
            self._save(folder, job)
            self._launch(folder, job)
        return job

    # ------------------------------------------------------------------ ejecucion
    def _check(self, job: dict) -> None:
        if job["id"] in self._signal:
            raise _Stop(self._signal[job["id"]])

    def _sleep(self, job: dict, seconds: float | None = None) -> None:
        end = time.monotonic() + (self.poll if seconds is None else seconds)
        while time.monotonic() < end:
            self._check(job)
            time.sleep(min(0.2, self.poll))

    def _run(self, folder: Path, job: dict) -> None:
        try:
            while job["paso"] < len(job["pasos"]):
                self._check(job)
                step = job["pasos"][job["paso"]]
                if job["tipo"] == "plan" and step in ("deteccion", "especies"):
                    self.svc.activity.note("inicio", folder, trabajo=job["id"], clase=step)       # la pantalla sigue cada paso
                if step == "espera":
                    self._wait_turn(folder, job)
                elif step in REVIEW:
                    self._step_ia(folder, job, step)
                elif step.startswith("revision"):
                    getattr(self, "_wait_" + step)(folder, job)
                else:
                    while not self._work.acquire(timeout=self.poll):
                        self._check(job)
                    try:
                        job["estado"], job["etapa"], job["mensaje"], job["progreso"] = "en_curso", step, "", {}
                        self._save(folder, job)
                        getattr(self, "_step_" + step)(folder, job)
                    finally:
                        self._work.release()
                job["paso"] += 1
                self._save(folder, job)
            job["estado"], job["mensaje"] = "terminado", ""
        except _Stop as exc:
            job["estado"] = "cancelado" if str(exc) == "cancelar" else "pausado"
            job["mensaje"] = "" if str(exc) in ("cancelar", "pausar") else str(exc)
        except Exception as exc:                        # noqa: BLE001 - queda en el trabajo, para consultarlo
            job["estado"], job["mensaje"] = "error", str(exc)
            logger.exception(f"Trabajo del agente {job['id']}: {exc}")
        job["terminado"] = now()
        try:
            self._save(folder, job)
            AgentStore(folder).log("trabajo_" + job["estado"], "crAIX", trabajo=job["id"], mensaje=job["mensaje"] or None)
        except OSError as exc:
            logger.warning(f"No se pudo guardar el trabajo {job['id']}: {exc}")

    def _idle(self, job: dict) -> None:
        while self.svc.jobs.is_running() or self.svc.stage3.is_running():
            job["mensaje"] = "esperando a que termine otro procesamiento de crAIX"
            self._sleep(job)
        job["mensaje"] = ""

    # ---- etapa 1
    def _pending(self, folder: Path, cams: list[str]) -> dict[str, set[str]]:
        return {c.name: {p.name for p in c.pending_videos + c.pending_images}
                for c in self.svc.folders.scan(folder) if c.name in cams}

    def _step_deteccion(self, folder: Path, job: dict) -> None:
        from ..pipeline.jobs import JobBusyError
        before = self._pending(folder, job["camaras"])
        if not any(before.values()):
            job["resultados"]["deteccion"] = "sin archivos pendientes"
            return
        while True:
            self._idle(job)
            try:
                run = self.svc.jobs.start(str(folder), job["camaras"], True)
                break
            except JobBusyError:                        # la interfaz arranco otro justo antes
                self._sleep(job)
        seq, saved = 0, 0.0
        try:
            while self.svc.jobs.is_running():
                seq = self._mirror(job, run, seq)
                if time.monotonic() - saved > 5:
                    self._save(folder, job)
                    saved = time.monotonic()
                self._sleep(job)
        except _Stop:
            if self.svc.jobs.current is run:
                self.svc.jobs.cancel()
                while self.svc.jobs.is_running():
                    time.sleep(0.1)
            self._mirror(job, run, seq)
            raise
        self._mirror(job, run, seq)
        after = self._pending(folder, job["camaras"])
        if run.status == "error":
            raise RuntimeError(run.message or "Fallo la deteccion.")
        if run.status == "cancelado":
            raise _Stop(STOPPED)
        lost = detections_json.unreadable(folder / self.svc.settings.output["detections_json"])
        job["fallidos"] = [{"camara": c, "archivo": f} for c, names in before.items() for f in sorted(names)
                           if f in after.get(c, set()) or f"{c}/{f}" in lost]
        job["resultados"]["deteccion"] = run.totals()

    @staticmethod
    def _mirror(job: dict, run, seq: int) -> int:
        d = run.to_dict(log_since=seq)
        job["progreso"] = {"fraccion": round(d["progress"], 3), "eta_s": d["eta_s"], "transcurrido_s": d["elapsed_s"],
                           "camara": d["current_camera"], "archivo": d["current_file"], "equipo": d["device"],
                           "estado": d["status"], **d["totals"]}
        job["por_camara"] = d["cameras"]
        for e in d["logs"]:
            seq = e["seq"]
            if e["level"] in ("ERROR", "CRITICAL"):
                job["errores"] = (job["errores"] + [f"{e['t']} {e['msg']}"[:400]])[-100:]
        return seq

    # ---- segunda pasada de MegaDetector
    def _step_reanalisis(self, folder: Path, job: dict) -> None:
        cfg, opt, st = self.svc.policy.cfg, job["opciones"], AgentStore(folder)
        done = st.table("senales")
        ids = set(opt.get("archivos") or [])
        scope = [i for i in self.svc.review.list_items(folder)["items"]
                 if (i["id"] in ids if ids else i["camera"] in job["camaras"]) and not i["persona"]
                 and (ids or i["status"] == "pendiente" or opt.get("incluir_revisados"))
                 and (ids or i["category"] == WITHOUT or opt.get("con_animales", True))
                 ]
        # Lo que la deteccion ya anoto no se vuelve a pasar por el modelo; un archivo pedido por su nombre si se mira a fondo.
        items = [i for i in scope if i["id"] not in done or opt.get("repetir")
                 or (ids and done[i["id"]].get("origen") == "primera_pasada")]
        thr = float(opt.get("umbral") or cfg["umbral_reanalisis"])
        running = lambda: self.svc.jobs.is_running() or self.svc.stage3.is_running()   # noqa: E731
        live = self.svc.jobs.show(JobState(job_id=job["id"], data_folder=str(folder), status="procesando", title="Buscando omitidos"),
                                  cancel=lambda: self._signal.__setitem__(job["id"], STOPPED))
        try:
            self._recheck_all(folder, job, items, live, running, thr, cfg, st)
        finally:
            self.svc.jobs.unshow(live)
        job["resultados"]["reanalisis"] = {
            "archivos": len(items), "ya_mirados_en_la_deteccion": len(scope) - len(items),
            "con_posibles_omitidos": sum(bool((st.table("senales").get(i["id"]) or {}).get("sin_registrar")) for i in scope)}

    def _recheck_all(self, folder, job, items, live, running, thr, cfg, st) -> int:
        """Igual que la Etapa 1, cada cuadro analizado se ve en «Procesar» (JobState): la persona sigue el trabajo en vivo."""
        prev, found, shown = self.svc.settings.section("preview"), 0, [0.0]
        cams = {}
        for it in items:
            c = cams.setdefault(it["camera"], CameraProgress(it["camera"]))
            if it["kind"] == "video":
                c.videos_total += 1
            else:
                c.images_total += 1
        live.cameras = list(cams.values())
        live.device = self.svc.jobs.device_name()

        def on_frame(frame, dets, fraction):
            live.current_file_progress = fraction
            live.current_count = sum(d["category"] == ANIMAL for d in dets)
            live.current_max_count = max(live.current_max_count, live.current_count)
            if time.monotonic() - shown[0] < 0.08:           # hasta 12 cuadros por segundo: no frena a MegaDetector
                return
            shown[0] = time.monotonic()
            w = int(prev["max_width"])
            small = cv2.resize(frame, (w, round(frame.shape[0] * w / frame.shape[1]))) if frame.shape[1] > w else frame.copy()
            jpeg = encode_preview(draw_boxes(small, dets), w, int(prev["jpeg_quality"]))
            if jpeg:
                live.set_frame(jpeg)

        for k, it in enumerate(items):
            res = None
            cam = cams[it["camera"]]
            cam.status = "procesando"
            live.current_camera, live.current_file, live.current_kind = it["camera"], it["name"], it["kind"]
            live.current_file_progress = live.current_max_count = 0
            while res is None:                          # la interfaz tiene prioridad sobre la GPU
                self._idle(job)
                self._check(job)
                try:
                    res = self.svc.ev.reanalyze(folder, it["id"], thr, int(cfg["cuadros_reanalisis"]),
                                                stop=lambda: running() or job["id"] in self._signal, on_frame=on_frame)
                except Exception as exc:                # noqa: BLE001 - un archivo malo no detiene el lote
                    job["errores"] = (job["errores"] + [f"{it['id']}: {exc}"[:400]])[-100:]
                    break
            if res:
                st.update_table("senales", {it["id"]: {**res, "fecha": now()}})
                found += bool(res["sin_registrar"])
                if res["sin_registrar"]:
                    live.log("INFO", f"{it['id']}: posible animal omitido ({res['sin_registrar'][0]['confianza_max']:.2f})")
                    if it["kind"] == "video":
                        cam.videos_animals += 1
                    else:
                        cam.images_animals += 1
            if it["kind"] == "video":
                cam.videos_done += 1
            else:
                cam.images_done += 1
            if cam.videos_done + cam.images_done == cam.videos_total + cam.images_total:
                cam.status = "terminada"
            live.current_file = ""
            job["progreso"] = {"fraccion": round((k + 1) / len(items), 3), "hechos": k + 1, "total": len(items),
                               "con_posibles_omitidos": found, "archivo": it["id"]}
            if k % 10 == 0:
                self._save(folder, job)
        return found

    # ---- pasos propios de un plan
    def _wait_turn(self, folder: Path, job: dict) -> None:
        """«Cuando termine lo que esta en curso»: en esta campaña o en otra."""
        direct = lambda: (c := getattr(self.svc, "chat", None)) and c.direct.running()                                 # noqa: E731
        job["estado"], job["etapa"], job["mensaje"] = WAITING, "espera", "esperando a que termine lo que está en curso"
        self._save(folder, job)
        while self.busy() or self.svc.jobs.is_running() or self.svc.stage3.is_running() or direct():
            self._sleep(job)

    def _step_ia(self, folder: Path, job: dict, step: str) -> None:
        """INGA revisa y deja sugerencias; no aprueba. Con el plan de Claude, el pedido de la persona se escribe en su conversacion abierta."""
        job["estado"], job["etapa"], job["mensaje"], job["progreso"] = "en_curso", step, "", {}
        self._save(folder, job)
        chat, ai = self.svc.chat, job["opciones"].get("ia")
        cams = job["camaras"] if job["opciones"].get("algunas") else []
        if not ai:
            what = "las detecciones dudosas" if step == "ia_deteccion" else "las especies por confirmar"
            self._ask_claude(folder, job, step, f"Siguiente paso del plan que aprobé en crAIX para la campaña {folder}: revise {what}"
                             + (f" de {', '.join(cams)}" if cams else "") + " y deje las sugerencias en Decisiones. No inicie nada más.")
            return
        run = chat.direct.start(str(folder), ai[0], ai[1], [REVIEW[step]], cams)
        try:
            while chat.direct.running():
                self._sleep(job)
        except _Stop:
            if chat.direct.run is run:
                chat.direct.stop()
            raise
        if run["estado"] == "error":
            raise RuntimeError(run["mensaje"])
        if run["estado"] == "detenido":
            raise _Stop(STOPPED)

    def _ask_claude(self, folder: Path, job: dict, step: str, text: str) -> None:
        """Escribe el pedido en la conversacion con Claude Code. Si el plan sigue despues, espera a que termine de mirar: se sabe por su registro."""
        from ..chat.transcript import Transcript
        term = self.svc.chat.terminal
        sid = term.session if term.alive else ""
        if not sid:
            return term.say(text)
        talk = Transcript(sid, term, follow=False)

        def look() -> bool:
            if not term.alive or term.session != sid:
                raise _Stop("La conversación con INGA se cerró. Ábrala y pulse «Continuar».")
            talk.refresh()
            return talk.busy
        job["mensaje"] = "esperando a que INGA termine lo anterior"
        while look():                                   # escribir a mitad de un permiso seria contestarlo
            self._sleep(job)
        job["mensaje"], before = "", talk.asked[-1:]
        term.say(text)
        limit = time.monotonic() + self.HEARD
        while talk.asked[-1:] == before:
            look()
            if time.monotonic() > limit:
                raise _Stop("INGA no recibió el pedido. Pulse «Continuar» para intentarlo otra vez.")
            self._sleep(job)
        at = talk.asked[-1][1] if talk.asked else 0
        if job["pasos"][-1] == step:                        # era lo ultimo: lo que sigue se ve en la conversacion
            return
        quiet = time.monotonic()
        while time.monotonic() - quiet < self.QUIET:        # entre una tanda de revisores y otra, su turno se ve terminado
            self._sleep(job)
            if look() or self.svc.mosaics._held(folder):
                quiet = time.monotonic()
            for e in talk.events[at:]:
                if e["tipo"] == "error" or (e["tipo"] == "aviso" and e["texto"].startswith("Detenido")):       # a medias no se aprueba nada
                    raise _Stop("INGA no terminó de revisar. Pulse «Continuar» para que siga.")

    def _left(self, folder: Path, job: dict) -> None:
        """Lo que un plan no puede hacer solo no lo detiene: sigue con lo demas y lo deja dicho."""
        for c in self.svc.stage3.cameras_status(folder):
            if c["camara"] in job["camaras"] and c["pendientes_revision"]:
                n = c["pendientes_revision"]
                job.setdefault("avisos", []).append(f"{c['camara']}: {n} {'archivo espera' if n == 1 else 'archivos esperan'} su decisión; sus especies se identifican después.")

    def _approve(self, folder: Path, job: dict, phase: str) -> None:
        from . import cards
        out = cards.approve_all(self.svc, folder, phase, job["opciones"]["persona"], "plan", self.svc.apply_many, planned=job["camaras"])
        job["resultados"]["aprobar_" + phase] = {k: out[k] for k in ("propuestas", "aprobados", "quedan")}
        self.svc.activity.note("cambio", folder, persona=True)

    def _step_aprobar_deteccion(self, folder: Path, job: dict) -> None:
        self._approve(folder, job, "deteccion")
        if "especies" in job["pasos"]:
            self._left(folder, job)

    def _step_aprobar_especies(self, folder: Path, job: dict) -> None:
        self._approve(folder, job, "especies")

    # ---- esperas humanas
    def _wait(self, folder: Path, job: dict, step: str, names: list[str], pending) -> None:
        stamp = None
        while True:
            now_ = [p.stat().st_mtime_ns if p.exists() else 0 for p in (folder / n for n in names)]
            if now_ != stamp:                           # solo se recalcula si alguien decidio algo
                stamp, n = now_, pending()
                if not n:
                    return
                job["estado"], job["etapa"] = "esperando_revision", step
                job["mensaje"] = f"{n} por revisar o aprobar antes de continuar"
                job["progreso"] = {"pendientes": n}
                self._save(folder, job)
            self._sleep(job, max(self.poll, 5 * self.poll))

    def _wait_revision(self, folder: Path, job: dict) -> None:
        o = self.svc.settings.output

        def pending() -> int:
            n = sum(i["status"] == "pendiente" and i["camera"] in job["camaras"] for i in self.svc.review.list_items(folder)["items"])
            if n and "especies" in job["pasos"] and self.svc.engine.available and self._ready(folder, job):
                self._ahead(folder, job)
            return n
        self._wait(folder, job, "revision", [o["review_log"]], pending)

    def _ready(self, folder: Path, job: dict) -> list[str]:
        return [c["camara"] for c in self.svc.stage3.cameras_status(folder)
                if c["camara"] in job["camaras"] and c["lista"] and c["recortes"] > c["identificados"]]

    def _ahead(self, folder: Path, job: dict) -> None:
        """Las camaras ya revisadas no esperan a las demas: SpeciesNet las adelanta y el trabajo vuelve a esperar."""
        while not self._work.acquire(timeout=self.poll):
            self._check(job)
        try:
            job["estado"], job["etapa"], job["mensaje"], job["progreso"] = "en_curso", "especies", "", {}
            self._save(folder, job)
            self._step_especies(folder, job)
        finally:
            self._work.release()

    def _wait_revision_especies(self, folder: Path, job: dict) -> None:
        name = self.svc.settings.section("species").get("review_log", "revision_especies.csv")
        self._wait(folder, job, "revision_especies", [name], lambda: sum(
            i["status"] == "pendiente" and i["camera"] in job["camaras"] for i in self.svc.species.list_items(folder)["items"]))

    # ---- etapa 3
    def _step_especies(self, folder: Path, job: dict) -> None:
        cfg, opt = self.svc.settings.section("species"), job["opciones"]
        todo = self._ready(folder, job)
        if not todo:
            job["resultados"]["especies"] = "sin recortes nuevos por identificar"
            return
        if not self.svc.engine.available:
            raise RuntimeError(f"No se encontro el modelo de SpeciesNet en {self.svc.engine.model_dir}.")
        self._idle(job)
        run = self.svc.stage3.start(folder, todo, opt.get("pais") or cfg.get("country", "COL"),
                                    float(opt.get("umbral_especies") or cfg.get("threshold", 0.65)))
        try:
            while self.svc.stage3.is_running():
                d = run.to_dict()
                job["progreso"] = {"fraccion": round(d["done"] / d["total"], 3) if d["total"] else 0, **d}
                self._sleep(job)
        except _Stop:
            if self.svc.stage3.current is run:
                self.svc.stage3.cancel()
                while self.svc.stage3.is_running():
                    time.sleep(0.1)
            raise
        if run.status == "error":
            raise RuntimeError(run.message or "Fallo la identificacion.")
        if run.status == "cancelado":
            raise _Stop(STOPPED)
        job["progreso"] = {"fraccion": 1.0, "clasificados": run.classified, "errores": run.errors}
        job["resultados"]["especies"] = {"camaras": todo, "clasificados": run.classified, "errores": run.errors}

    def _step_reporte(self, folder: Path, job: dict) -> None:
        job["resultados"]["reporte"] = self.svc.campaign_report(folder, job["agente"])["datos"]

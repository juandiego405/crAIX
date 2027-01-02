"""API local (FastAPI) que sirve la interfaz y controla la Etapa 1."""

from __future__ import annotations

import asyncio
import html as _html
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .. import __version__, compilacion, estilo, idioma, organizacion
from ..paths import project_root
from ..config import Settings
from ..pipeline.jobs import JobBusyError, JobManager
from ..review.service import ReviewError, ReviewService
from ..review.species_review import SpeciesReview
from ..pipeline.tracks import TrackRefiner
from ..pipeline.stage3 import SpeciesEngine, Stage3Runner
from ..storage.escritor import Stale, StoreError
from ..storage.folders import FolderManager
from ..storage import rutas
from ..storage import tables
from . import folder_picker
from ..logging_setup import get_logger

STATIC_DIR = Path(__file__).resolve().parent / "static"


class FolderRequest(BaseModel):
    data_folder: str


class StartRequest(BaseModel):
    data_folder: str
    cameras: list[str] | None = None
    show_preview: bool = True


class PathRequest(BaseModel):
    path: str


class ReviewDecision(BaseModel):
    data_folder: str
    id: str
    action: str                      # aprobar | mover
    reviewer: str
    comment: str = ""
    video_second: float | None = None
    bbox: list[float] | None = None          # recuadro dibujado [x, y, ancho, alto] relativo (0-1)
    crop_jpeg: str | None = None             # recorte tomado en el navegador (JPEG en base64)
    count: int | None = None                 # individuos confirmados por la persona
    crops: list[dict] | None = None          # varios recuadros dibujados: [{bbox, crop_jpeg}, ...]
    seen: str | None = None                  # version que mostraba la pantalla: 409 si otra persona ya lo cambio


class ReviewerRequest(BaseModel):
    data_folder: str
    reviewer: str = ""


class SpeciesPrefs(BaseModel):
    country: str
    threshold: float
    views: int | None = None         # momentos del video por animal; None: no se cambia


class SpeciesRun(BaseModel):
    data_folder: str
    cameras: list[str] | None = None
    country: str = "COL"
    threshold: float = 0.5
    redo: bool = False               # repetir lo identificado con otro metodo y sin verificar


class SpeciesDecision(BaseModel):
    data_folder: str
    id: str
    action: str                      # aceptar | corregir | reabrir
    reviewer: str
    label: str | None = None         # etiqueta o uuid elegido (top 5 o busqueda)
    origin: str = ""                 # top5 | busqueda | modelo
    comment: str = ""
    all_in_file: bool = False        # aplica la misma especie a todos los individuos del archivo
    restoring: bool = False          # Ctrl+Z: deja el recorte como estaba, no es una decision nueva
    override: bool = False           # con all_in_file: tambien cambia los ya verificados con otra especie
    suggested: list[str] | None = None   # «Se parece a…»: lo que estaba a la vista al decidir
    seen: dict[str, str] | None = None   # recorte -> version que mostraba la pantalla


class SimilarRequest(BaseModel):
    data_folder: str
    id: str


class FindFile(BaseModel):
    nombre: str
    texto: str = ""
    mensaje: str = ""
    desde: str = ""
    en_pantalla: str = ""


class NoticesSeen(BaseModel):
    data_folder: str
    vistos: list[dict]


class RemoveAnimal(BaseModel):
    data_folder: str
    id: str                          # recorte del individuo
    reviewer: str
    reason: str = ""
    seen: dict[str, str] | None = None


class RestoreAnimal(BaseModel):
    data_folder: str
    video_id: str
    animal: int
    reviewer: str = ""


class Organization(BaseModel):
    imagen: str = ""
    nombre: str = ""
    limpio: bool = True
    quitar: bool = False


class Language(BaseModel):
    idioma: str


class ReportStyle(BaseModel):
    """Lo que no llega queda igual; un color vacio vuelve al del logo."""
    estilo: str | None = None
    principal: str | None = None
    acento: str | None = None
    lema: str | None = None
    pie: str | None = None


class DetectorSettings(BaseModel):
    confidence_threshold: float


class TrackRequest(BaseModel):
    data_folder: str
    ids: list[str]


class NewSpecies(BaseModel):
    clase: str = ""
    orden: str = ""
    familia: str = ""
    genero: str = ""
    especie: str = ""
    nombre_comun: str = ""
    nota: str = ""
    reviewer: str = ""


class DeleteSpecies(BaseModel):
    uuid: str
    data_folder: str = ""
    force: bool = False


class SpeciesMany(BaseModel):
    data_folder: str
    ids: list[str]
    reviewer: str


class TimeAction(BaseModel):
    data_folder: str
    id: str = ""
    persona: str = ""
    actividad: str = ""
    inicio: str | float | None = None
    fin: str | float | None = None
    nota: str | None = None
    intervalos: list | None = None
    editor: str = ""


class AnalyticsRequest(BaseModel):
    data_folder: str
    camara: str = ""
    desde: str = ""
    hasta: str = ""


class BaselineSave(BaseModel):
    categorias: list | None = None
    tareas_lote: list | None = None
    escenarios: list | None = None
    alcance_tareas: str | None = None
    cambio: str = ""


class Measurement(BaseModel):
    categoria: str
    tarea: str = ""
    persona: str = ""
    segundos: float
    archivos: int
    herramienta: str = ""
    fecha: str = ""
    experiencia: str = ""
    nota: str = ""


class IdRequest(BaseModel):
    id: str


class EcoRequest(BaseModel):
    data_folder: str
    filtros: dict | None = None
    unidad: str = "camara"
    csv: str | None = None
    ids: list[str] | None = None
    tipo: str | None = None
    valores: dict | None = None
    id: str | None = None
    autor: str = ""
    estacion_id: str | None = None
    despliegue_id: str | None = None
    accion: str | None = None
    nombre: str | None = None
    archivo_b64: str | None = None
    grano: str = "agregado"
    generalizar: float | None = None
    camara: str | None = None
    descargar: bool = False
    filas: list[dict] | None = None
    seen: dict | None = None             # lo que mostraba el formulario (ecology/cambios.py)
    crs: str = "9377"
    reemplazar: bool = True
    fecha: str | None = None


class MediaZip(BaseModel):
    data_folder: str
    filtros: dict | None = None
    grupo: str = "animales"
    cajas: bool = True
    nombres: bool = True


class ApproveMany(BaseModel):
    data_folder: str
    ids: list[str]
    reviewer: str
    comment: str = ""


MEDIA_TYPES = {".mp4": "video/mp4", ".mov": "video/mp4", ".avi": "video/x-msvideo",
               ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}


def _build_id() -> str:
    """Huella de esta copia de crAIX (version + fecha de sus archivos): cambia con cada actualizacion."""
    import hashlib
    h = hashlib.sha1(__version__.encode())
    pkg = Path(__file__).resolve().parents[1]
    for f in sorted(list(pkg.rglob("*.py")) + list(STATIC_DIR.glob("*"))):
        try:
            h.update(f"{f.name}:{int(f.stat().st_mtime)}".encode())
        except OSError:
            pass
    return h.hexdigest()[:12]


BUILD_ID = _build_id()


def create_app(settings: Settings) -> FastAPI:
    app = FastAPI(title="crAIX", version=__version__, docs_url="/api/docs", redoc_url=None)

    @app.exception_handler(StoreError)
    async def not_saved(request: Request, exc: StoreError):
        return JSONResponse({"detail": str(exc), **({"conflicto": exc.info} if isinstance(exc, Stale) else {})}, status_code=409)
    jobs = JobManager(settings)
    folders = FolderManager(settings)
    review = ReviewService(settings)
    species_engine = SpeciesEngine(settings)
    stage3 = Stage3Runner(settings, species_engine)
    species_review = SpeciesReview(settings, species_engine)
    refiner = TrackRefiner(settings, jobs)
    import threading as _thr

    from ..lector import memoria
    from ..storage import compartida, detections_json, escritor
    if memoria.changed not in detections_json.on_save:
        detections_json.on_save.append(memoria.changed)
    _thr.Thread(target=memoria.sync_known, args=(settings.output["detections_json"],), name="craix-lector", daemon=True).start()

    # Ultima vez que la interfaz hablo con el servidor: sin ventana de consola, crAIX se cierra solo cuando
    # ya no hay ninguna pestaña abierta y no esta trabajando (ver __main__._idle_watchdog).
    import time as _time
    app.state.last_seen = _time.monotonic()
    app.state.seen_page = False
    app.state.agent_until = 0.0        # hasta cuando se mantiene abierto por actividad de un agente (MCP)

    def busy() -> bool:
        # El calculo de recorridos del Resumen no cuenta: se retoma solo la proxima vez. Asi crAIX se puede
        # cerrar (y suelta los videos) aunque este calculando uno.
        agent = getattr(app.state, "agent", None)      # reanalisis y campañas pedidas por un agente (MCP)
        return jobs.is_running() or stage3.is_running() or bool(agent and agent.busy())

    app.state.busy = busy
    app.state.preload = jobs.preload

    @app.middleware("http")
    async def _activity(request, call_next):
        if request.url.path.startswith("/api/agent/"):      # no es una pestaña abierta: tiene su propio plazo
            app.state.agent_until = _time.monotonic() + 60 * float(settings.section("agente")["minutos_inactivo"])
        elif request.url.path.startswith("/api/") and request.url.path != "/api/ping":
            app.state.last_seen = _time.monotonic()
            app.state.seen_page = True
        return await call_next(request)
    import json as _json
    countries = _json.loads((Path(__file__).resolve().parents[1] / "species" / "paises.json").read_text(encoding="utf-8"))

    def _folder(value: str) -> Path:
        return Path(value.strip().strip('"'))

    def _busy_with(folder: Path) -> bool:
        job = jobs.current
        return bool(jobs.is_running() and job and Path(job.data_folder).resolve() == folder.resolve())
    app.state.jobs = jobs

    def _help(name):
        return lambda: Response(idioma.help_file(name), media_type="text/plain; charset=utf-8" if name.endswith(".md") else "application/json")
    for name in ("ayuda.json", "ayuda_articulos.md", "ayuda_recorrido.json", "ayuda_lugares.json"):        # en el idioma de la pantalla
        app.get(f"/static/{name}", include_in_schema=False)(_help(name))
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @app.middleware("http")
    async def no_stale_ui(request, call_next):
        # El navegador debe preguntar siempre si la interfaz cambio: si no, tras una actualizacion de crAIX
        # puede seguir mostrando la version anterior guardada en su cache.
        response = await call_next(request)
        if request.url.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-cache"
        return response

    @app.get("/api/idioma.js", include_in_schema=False)
    def language_script():
        return Response(idioma.script(), media_type="text/javascript; charset=utf-8", headers={"Cache-Control": "no-store"})

    @app.get("/api/idioma")
    def language():
        return {"idioma": idioma.current(), "idiomas": idioma.NAMES}

    @app.post("/api/idioma")
    def language_save(req: Language):
        try:
            return {"idioma": idioma.save(req.idioma)}
        except idioma.LanguageError as exc:
            raise HTTPException(400, str(exc)) from exc
        except OSError as exc:
            raise HTTPException(500, f"No se pudo guardar el idioma: {exc}") from exc

    @app.get("/", include_in_schema=False)
    def index():
        # Cada version de app.js y styles.css lleva su propia marca en la URL, asi nunca se mezcla
        # una pagina nueva con un script viejo.
        html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
        for name in ("tips.js", "overlay.js", "celebrate.js", "app.js", "species.js", "chatdock.js", "agentlive.js", "summary.js", "comportamiento.js", "analytics.js", "plantilla.js", "ecology.js", "styles.css", "dark.css"):
            stamp = int((STATIC_DIR / name).stat().st_mtime)
            html = html.replace(f'/static/{name}"', f'/static/{name}?v={stamp}"')
        own = organizacion.current()              # ya en la pagina: el logo anterior no alcanza a verse
        if own["propio"]:
            html = html.replace('src="/static/mineros_logo.png" alt="Mineros Colombia" class="company-logo"',
                                f'src="{organizacion.src(own)}" alt="{_html.escape(own["nombre"] or "Logo de la organización")}" class="company-logo{" plate" if own["fondo"] else ""}"')
        return HTMLResponse(html, headers={"Cache-Control": "no-cache"})

    # PyTorch tarda en importarse (sobre todo en Windows): se precarga en segundo plano al arrancar,
    # para que la primera consulta de /api/info no haga esperar la interfaz.
    import threading as _threading
    _threading.Thread(target=lambda: __import__("torch"), name="craix-warmup", daemon=True).start()

    @app.get("/api/state")
    def state():
        """Respuesta inmediata para retomar el trabajo: ultima carpeta usada y si hay un procesamiento en curso."""
        return {"last_data_folder": folder_picker.load_last_folder(), "running": jobs.is_running()}

    @app.get("/api/actividad")
    def activity(desde: int = -1):
        """
        Que esta pasando, venga de la persona o de un agente. La interfaz lo consulta cada segundo (todo es local, sin
        IA) para mostrar el trabajo del agente. desde=-1: solo el estado actual, sin repetir lo anterior.
        """
        log = app.state.agent.activity
        job, sp = jobs.visible, stage3.current
        active = job is not None and job.status in ("en_cola", "cargando_modelo", "procesando")
        return {"seq": log.seq, "eventos": log.since(desde) if 0 <= desde <= log.seq else [],
                "deteccion": {"id": job.job_id, "carpeta": job.data_folder} if active else None,
                "especies": {"carpeta": str(sp.data_folder)} if sp and stage3.is_running() else None}

    @app.get("/api/ping")
    def ping():
        """
        Respuesta inmediata (sin cargar PyTorch) para saber si crAIX ya esta abierto, y cual. `pagina_s`: segundos
        desde que la interfaz hablo por ultima vez (None si nunca se abrio una pestaña); la pestaña avisa cada 20 s.
        """
        seen = round(_time.monotonic() - app.state.last_seen) if app.state.seen_page else None
        return {"app": "craix", "version": __version__, "build": BUILD_ID, "folder": str(project_root()),
                "pagina_s": seen}

    @app.get("/api/heartbeat")
    def heartbeat():
        """La pestaña abierta avisa que sigue ahi (ver la ultima actividad arriba)."""
        return {"ok": True, "busy": busy()}

    @app.get("/api/in-use")
    def in_use(data_folder: str):
        """Otro computador esta editando esta campaña (carpeta de OneDrive, servidor o NAS)."""
        path = _folder(data_folder)
        return {"equipo": compartida.other(path) if compartida.shared(path) else None}

    @app.post("/api/shutdown")
    def shutdown():
        """
        Lo llama una copia mas nueva de crAIX al abrirse: cierra esta para que se vea la version actual.
        No se cierra si esta procesando.
        """
        if busy():
            raise HTTPException(409, "crAIX está procesando; espere a que termine para cerrarlo.")
        import os as _os
        detections_json.flush()
        escritor.close()
        _threading.Timer(0.4, lambda: _os._exit(0)).start()
        return {"ok": True}

    @app.get("/api/info")
    def info():
        try:
            import torch
            gpu = torch.cuda.get_device_name(0) if torch.cuda.is_available() else None
        except Exception:
            gpu = None
        return {
            "version": __version__, "compilacion": compilacion.info(), "etiqueta": compilacion.label(),
            "model_path": str(settings.model_path),
            "model_found": settings.model_path.exists(),
            "model_loaded": jobs.model_loaded and jobs.preload_state != "cargando",
            "model_state": jobs.preload_state,
            "gpu": gpu,
            "confidence_threshold": settings.section("detector")["confidence_threshold"],
            "last_data_folder": folder_picker.load_last_folder(),
            "running": jobs.is_running(),
        }

    @app.post("/api/archivos/buscar")
    def find_file(req: FindFile):
        """Un enlace del agente a un archivo que no esta en la campaña abierta: en cual de las registradas esta."""
        from ..ecology import registry
        return {"lugar": registry.find_file(eco.config_dir(), req.nombre, req.texto, req.mensaje, req.desde, req.en_pantalla)}

    @app.post("/api/diagnostico")
    def diagnose():
        """«Estado del sistema»: prueba cada pieza en este equipo. SpeciesNet no se carga (tarda y ocupa la GPU): se revisan sus archivos."""
        import numpy as np
        from PIL import Image
        from .. import diagnostico
        from ..modelos import check

        def megadetector(_):
            d = jobs.detector()
            d.detect(Image.fromarray(np.zeros((640, 640, 3), dtype=np.uint8)), "diagnostico")
            return f"original y funcionando en {d.device_name}"

        def speciesnet(_):
            if not species_engine.available:
                raise diagnostico.Warn(f"no está en {species_engine.model_dir}: se puede detectar, pero no identificar especies")
            check(species_engine.model_dir / species_engine.taxonomy().info["classifier"], settings.raw.get("modelos_autorizados") or ())
            return "original"
        return {"etiqueta": compilacion.label(), "compilacion": compilacion.info(), "internet": diagnostico.online(),
                "pruebas": diagnostico.run(settings, [("MegaDetector", megadetector), ("SpeciesNet", speciesnet)])}

    @app.post("/api/browse")
    async def browse():
        initial = folder_picker.load_last_folder()
        try:
            path = await asyncio.to_thread(folder_picker.pick_folder, initial)
        except folder_picker.PickerError as exc:
            get_logger(__name__).warning(str(exc))
            raise HTTPException(500, str(exc))
        return {"data_folder": path}

    @app.post("/api/scan")
    def scan(req: FolderRequest):
        try:
            detections_json.recover(_folder(req.data_folder) / settings.output["detections_json"])      # si se fue la luz
            review.recover(_folder(req.data_folder))
        except Exception as exc:                         # noqa: BLE001 - se vuelve a intentar al procesar
            get_logger(__name__).warning(f"No se pudo revisar si algo quedó a medias: {exc}")
        try:
            cameras = folders.scan(Path(req.data_folder.strip().strip('"')))
        except FileNotFoundError as exc:
            raise HTTPException(404, str(exc))
        folder_picker.save_last_folder(req.data_folder.strip().strip('"'))
        lost = detections_json.unreadable(_folder(req.data_folder) / settings.output["detections_json"])
        return {"data_folder": req.data_folder, "cameras": [c.to_dict() for c in cameras],
                "avisos": detections_json.notices(_folder(req.data_folder) / settings.output["detections_json"]),
                "ilegibles": [{"archivo": f, **v} for f, v in sorted(lost.items()) if (_folder(req.data_folder) / f).is_file()]}

    @app.post("/api/avisos/cerrar")
    def close_notices(req: NoticesSeen):
        return {"avisos": detections_json.clear_notices(_folder(req.data_folder) / settings.output["detections_json"], req.vistos)}

    @app.post("/api/ilegibles/reintentar")
    def retry_unreadable(req: FolderRequest):
        """Los archivos que no se pudieron leer vuelven a quedar pendientes (p. ej. tras copiarlos otra vez de la tarjeta)."""
        if jobs.is_running():
            raise HTTPException(409, "Espere a que termine el procesamiento.")
        return {"pendientes": detections_json.retry_unreadable(_folder(req.data_folder) / settings.output["detections_json"])}

    @app.post("/api/jobs")
    def start(req: StartRequest):
        if stage3.is_running():
            raise HTTPException(409, "Se estan identificando especies; espere a que termine.")
        try:
            job = jobs.start(req.data_folder.strip().strip('"'), req.cameras, req.show_preview)
        except JobBusyError as exc:
            raise HTTPException(409, str(exc))
        except (ValueError, FileNotFoundError) as exc:
            raise HTTPException(400, str(exc))
        return job.to_dict()

    @app.get("/api/jobs/current")
    def current(log_since: int = 0):
        job = jobs.visible
        if job is None:
            return {"status": "sin_trabajo"}
        return job.to_dict(log_since=log_since)

    @app.post("/api/jobs/current/cancel")
    def cancel():
        return {"cancelled": jobs.cancel_visible()}

    @app.get("/api/jobs/current/frame")
    def last_frame(since: int = 0):
        """Ultimo frame anotado; 204 si no hay uno mas nuevo que `since` (la interfaz lo consulta seguido)."""
        job = jobs.visible
        if job is None:
            return Response(status_code=204)
        seq, frame = job.get_frame()
        if frame is None or seq <= since:
            return Response(status_code=204)
        return Response(frame, media_type="image/jpeg",
                        headers={"Cache-Control": "no-store", "X-Frame-Seq": str(seq)})

    @app.get("/api/jobs/current/stream")
    async def stream():
        """
        Vista en vivo continua (MJPEG): el servidor envia cada frame apenas el modelo lo analiza,
        como hacia la ventana de OpenCV. El navegador lo muestra en un <img> dentro de la interfaz.
        """
        boundary = "craixframe"

        async def frames():
            last_seq, last_job = -1, None
            idle_loops = 0
            while True:
                job = jobs.visible
                if job is not last_job:           # otro trabajo: sus cuadros se numeran desde el principio
                    last_seq, last_job = -1, job
                if job is not None:
                    seq, frame = job.get_frame()
                    if frame is not None and seq != last_seq:
                        last_seq = seq
                        idle_loops = 0
                        yield (b"--" + boundary.encode() + b"\r\nContent-Type: image/jpeg\r\n"
                               + f"Content-Length: {len(frame)}\r\n\r\n".encode() + frame + b"\r\n")
                        if job.perf is not None:         # al volver aqui, el cuadro ya se entrego a la conexion
                            job.perf.sent(seq, job.frame_since if job.get_frame()[0] == seq else 0.0)
                        continue
                idle_loops += 1
                if idle_loops > 400 and not jobs.is_running() and jobs.visible is jobs.current:  # ~4 s sin trabajo: cerrar
                    break
                await asyncio.sleep(0.01)

        return StreamingResponse(frames(), media_type=f"multipart/x-mixed-replace; boundary={boundary}",
                                 headers={"Cache-Control": "no-store"})

    @app.get("/api/roi")
    def roi(path: str):
        """Sirve un recorte ROI generado por el trabajo actual (solo dentro de la carpeta madre)."""
        job = jobs.current
        p = Path(path).resolve()
        if job is None or not str(p).startswith(str(Path(job.data_folder).resolve())) or not p.is_file():
            raise HTTPException(404, "Recorte no disponible")
        return FileResponse(p, media_type="image/jpeg")

    # ------------------------------------------------------------------ revision humana
    @app.post("/api/review/items")
    def review_items(req: FolderRequest):
        try:
            data = review.list_items(_folder(req.data_folder))
        except ReviewError as exc:
            raise HTTPException(404, str(exc))
        data["busy"] = _busy_with(_folder(req.data_folder))
        return data

    def _follow(folder, **what):
        """Lo que la persona decide en pantalla cierra (o, al deshacer, devuelve) lo que INGA sugeria sobre lo mismo."""
        try:
            app.state.agent.props.follow(folder, **what)
        except Exception:                                # noqa: BLE001 - la decision ya quedo: esto solo ordena la bandeja
            get_logger(__name__).exception("No se pudieron actualizar las sugerencias de INGA")

    def _in_video(folder, video: str) -> dict:
        return {i["id"]: i for i in species_review.list_items(folder)["items"] if i["video_id"] == video}

    @app.post("/api/review/decision")
    def review_decision(req: ReviewDecision):
        # Se puede revisar mientras crAIX procesa: la Etapa 1 solo toca archivos sin procesar (raiz de cada
        # camara) y video_detections.json se escribe con un bloqueo compartido.
        folder = _folder(req.data_folder)
        try:
            out = review.decide(folder, req.id, req.action, req.reviewer, req.comment, req.video_second,
                                req.bbox, req.crop_jpeg, req.count, req.crops, req.seen)
        except ReviewError as exc:
            raise HTTPException(400, str(exc))
        _follow(folder, files=True)
        return out

    @app.post("/api/review/approve-many")
    def review_approve_many(req: ApproveMany):
        try:
            out = review.approve_many(_folder(req.data_folder), req.ids, req.reviewer, req.comment)
        except ReviewError as exc:
            raise HTTPException(400, str(exc))
        _follow(_folder(req.data_folder), files=True)
        return out

    @app.post("/api/review/undo-info")
    def review_undo_info(req: ReviewerRequest):
        return {"undo": review.undo_info(_folder(req.data_folder), req.reviewer)}

    @app.post("/api/review/undo")
    def review_undo(req: ReviewerRequest):
        try:
            out = review.undo(_folder(req.data_folder), req.reviewer)
        except ReviewError as exc:
            raise HTTPException(400, str(exc))
        _follow(_folder(req.data_folder), files=True)
        return out

    @app.post("/api/review/redo-info")
    def review_redo_info(req: ReviewerRequest):
        return {"redo": review.redo_info(_folder(req.data_folder), req.reviewer)}

    @app.post("/api/review/redo")
    def review_redo(req: ReviewerRequest):
        try:
            out = review.redo(_folder(req.data_folder), req.reviewer)
        except ReviewError as exc:
            raise HTTPException(400, str(exc))
        _follow(_folder(req.data_folder), files=True)
        return out

    # ------------------------------------------------------------------ tablas de registro
    TABLES = {
        "etapa1": ("Resumen de la Etapa 1", lambda f: f / settings.output["summary_csv"]),
        "revision": ("Trazabilidad de la revisión", lambda f: f / settings.output["review_log"]),
        "revision_especies": ("Trazabilidad de especies",
                              lambda f: f / settings.section("species").get("review_log", "revision_especies.csv")),
        "identificacion": ("Identificación de especies", None),
        "diccionario": ("Diccionario de especies", None),
    }

    def _table(kind: str, data_folder: str | None):
        if kind not in TABLES:
            raise HTTPException(404, "Esa tabla no existe.")
        title, path_of = TABLES[kind]
        if kind == "diccionario":
            d = species_engine.taxonomy().dictionary(limit=100000)
            cols = ["origen", "nombre_comun", "nombre_cientifico", "nivel", "clase", "orden", "familia", "genero",
                    "especie", "agregada_por", "fecha", "nota", "uuid"]
            rows = [[t.get(c, "") for c in cols]
                    for t in d["items"]]
            return title, cols, rows, None
        folder = _folder(data_folder or "")
        path = species_review.export_csv(folder) if kind == "identificacion" else path_of(folder)
        cols, rows = tables.read_csv(path)
        return title, cols, rows, path

    @app.get("/api/table")
    def table(kind: str, data_folder: str = "", limit: int = 3000):
        """Vista previa de una tabla de registro (las primeras `limit` filas, de la mas reciente a la mas vieja)."""
        title, cols, rows, path = _table(kind, data_folder)
        if kind in ("revision", "revision_especies", "etapa1"):
            rows = list(reversed(rows))
        return {"title": title, "columns": cols, "rows": rows[:limit], "total": len(rows),
                "file": path.name if path else None}

    @app.get("/api/table/download")
    def table_download(kind: str, format: str = "xlsx", data_folder: str = ""):
        title, cols, rows, path = _table(kind, data_folder)
        base = (path.stem if path else "diccionario_especies")
        if format == "csv":
            data, media, ext = tables.to_csv(cols, rows), "text/csv; charset=utf-8", "csv"
        else:
            data = tables.to_xlsx(cols, rows, title)
            media, ext = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"
        return Response(data, media_type=media,
                        headers={"Content-Disposition": f'attachment; filename="{base}.{ext}"'})

    @app.get("/api/review/file")
    def review_file(data_folder: str, id: str):
        """Video, imagen o recorte para la revision (con soporte para adelantar el video)."""
        try:
            path = review.resolve(_folder(data_folder), id)
        except ReviewError as exc:
            raise HTTPException(404, str(exc))
        media_type = MEDIA_TYPES.get(path.suffix.lower())
        if media_type is None:
            raise HTTPException(415, "Tipo de archivo no soportado")
        return FileResponse(path, media_type=media_type, headers={"Cache-Control": "no-store"})

    # ------------------------------------------------------------------ Etapa 3: especies
    @app.get("/api/species/config")
    def species_config():
        cfg = settings.section("species")
        return {"countries": countries, "country": cfg.get("country", "COL"),
                "threshold": float(cfg.get("threshold", 0.5)), "model_available": species_engine.available, "views": stage3.views,
                "model_dir": str(species_engine.model_dir)}

    @app.post("/api/species/preferencias")
    def species_preferences(req: SpeciesPrefs):
        """El pais y el umbral que la persona ve en pantalla son los mismos que usa el agente."""
        from ..config import save_value
        from ..species.taxonomy import country_code
        try:
            new = {"country": country_code(req.country), "threshold": round(min(max(float(req.threshold), 0.05), 0.99), 2)}
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        if req.views is not None:
            new["vistas_por_animal"] = min(max(req.views, 0), 10)
        for k, v in new.items():
            if settings.section("species").get(k) != v:
                save_value(settings, "species", k, v)
        return new

    @app.post("/api/species/status")
    def species_status(req: FolderRequest):
        folder = _folder(req.data_folder)
        try:
            app.state.agent.mosaics.repair(folder)
            cams = stage3.cameras_status(folder)
        except ReviewError as exc:
            raise HTTPException(400, str(exc))
        job = stage3.current
        return {"cameras": cams, "job": job.to_dict() if job else None,
                "model_available": species_engine.available}

    @app.post("/api/species/start")
    def species_start(req: SpeciesRun):
        if jobs.is_running():
            raise HTTPException(409, "La Etapa 1 esta procesando; espere a que termine para identificar especies.")
        if not species_engine.available:
            raise HTTPException(400, f"No se encontro el modelo de SpeciesNet en {species_engine.model_dir}.")
        try:
            job = stage3.start(_folder(req.data_folder), req.cameras or [], req.country, req.threshold, req.redo)
        except (RuntimeError, ValueError) as exc:
            raise HTTPException(409, str(exc))
        return job.to_dict()

    @app.get("/api/species/job")
    def species_job():
        job = stage3.current
        return job.to_dict() if job else {"status": "ninguno"}

    @app.post("/api/species/cancel")
    def species_cancel():
        return {"cancelled": stage3.cancel()}

    @app.post("/api/species/apply")
    def species_apply(req: SpeciesRun):
        """Cambia pais o umbral sin volver a correr el modelo."""
        if stage3.is_running():
            raise HTTPException(409, "Espere a que termine la identificacion en curso.")
        n = stage3.apply(_folder(req.data_folder), req.cameras or None, req.country,
                         min(max(float(req.threshold), 0.05), 0.99))
        return {"updated": n}

    @app.post("/api/species/items")
    def species_items(req: FolderRequest):
        try:
            return species_review.list_items(_folder(req.data_folder))
        except FileNotFoundError as exc:
            raise HTTPException(400, str(exc))

    @app.post("/api/tracks/request")
    def tracks_request(req: TrackRequest):
        if not req.ids:
            raise HTTPException(400, "Falta el video.")
        return refiner.request(_folder(req.data_folder), req.ids)

    @app.get("/api/tracks/status")
    def tracks_status(data_folder: str, id: str):
        return refiner.status(_folder(data_folder), id)

    @app.get("/api/organizacion")
    def org():
        o = organizacion.current()
        return {**o, "src": organizacion.src(o)}

    @app.get("/api/organizacion/logo.png")
    def org_logo():
        p = organizacion._path("logo.png")
        if not p.is_file():
            raise HTTPException(404, "Este equipo no tiene un logo propio.")
        return FileResponse(p, media_type="image/png", headers={"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"})

    @app.post("/api/organizacion")
    def org_save(req: Organization):
        """Con `imagen` sube un logo; sin ella cambia el nombre o el aspecto; `quitar` vuelve al de siempre."""
        try:
            o = (organizacion.remove() if req.quitar else organizacion.save(req.imagen, req.nombre, req.limpio) if req.imagen
                 else organizacion.change(req.nombre, req.limpio))
        except organizacion.LogoError as exc:
            raise HTTPException(400, str(exc)) from exc
        except OSError as exc:
            raise HTTPException(500, f"No se pudo guardar el logo: {exc}") from exc
        return {**o, "src": organizacion.src(o)}

    @app.get("/api/informe/plantilla")
    def report_style():
        d = estilo.resolved()
        return {k: v for k, v in d.items() if k != "gama"}

    @app.post("/api/informe/plantilla")
    def report_style_save(req: ReportStyle):
        try:
            estilo.save(req.model_dump())
        except estilo.StyleError as exc:
            raise HTTPException(400, str(exc)) from exc
        except OSError as exc:
            raise HTTPException(500, f"No se pudo guardar la plantilla: {exc}") from exc
        return report_style()

    @app.post("/api/informe/vista")
    def report_style_view(req: ReportStyle):
        """Como quedaria, sin guardar nada."""
        from ..agent.plantilla import sample
        d = {k: v for k, v in req.model_dump().items() if v is not None}
        try:
            look = estilo.resolved(d)
            return {**{k: v for k, v in look.items() if k != "gama"}, "html": sample(d)}
        except estilo.StyleError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post("/api/settings/detector")
    def settings_detector(req: DetectorSettings):
        """Sensibilidad de MegaDetector (umbral de confianza); se guarda en config/settings.yaml."""
        if jobs.is_running():
            raise HTTPException(409, "No se puede cambiar mientras se procesa.")
        th = round(min(0.95, max(0.05, float(req.confidence_threshold))), 2)
        from ..config import save_value
        save_value(settings, "detector", "confidence_threshold", th)
        det = getattr(jobs, "_detector", None)
        if det is not None:
            det.threshold = th
        return {"confidence_threshold": th}

    @app.post("/api/progress")
    def progress(req: FolderRequest):
        with rutas.once():
            return _progress(req)

    def _progress(req: FolderRequest):
        """
        Estado de cada paso para la carpeta. `done`: paso completo (✓ verde en la pestaña). `unlocked`: la
        pestaña se puede abrir. Cada etapa se habilita la primera vez cuando termina la anterior («Revisar» en
        cuanto hay archivos procesados) y, una vez tiene datos, queda abierta aunque se procesen mas camaras.
        """
        folder = _folder(req.data_folder)
        out = {k: {"done": False, "pending": 0, "started": False, "unlocked": k == "process"}
               for k in ("process", "review", "species", "summary")}
        try:
            cams = folders.scan(folder)
        except Exception:
            return out
        running = jobs.is_running()
        pend = sum(len(c.pending_videos) + len(c.pending_images) for c in cams)
        processed = sum(c.processed_videos + c.processed_images for c in cams)
        # Terminado = las camaras que se procesaron no tienen pendientes (las que nunca se tocaron no cuentan).
        touched = [c for c in cams if c.processed_videos + c.processed_images > 0]
        touched_pend = sum(len(c.pending_videos) + len(c.pending_images) for c in touched)
        # «done» (✓ en la pestaña) significa lote completo: ningun archivo de la carpeta queda sin procesar.
        # «tanda_terminada» solo dice que las camaras ya empezadas no tienen pendientes (boton «Continuar»).
        lote = processed > 0 and pend == 0 and not running
        out["process"] = {"done": lote, "tanda_terminada": processed > 0 and touched_pend == 0 and not running,
                          "pending": pend,
                          "started": processed > 0, "unlocked": True,
                          "untouched": sum(1 for c in cams if c not in touched and
                                           len(c.pending_videos) + len(c.pending_images) > 0)}
        try:
            items = review.list_items(folder)["items"]
        except StoreError:                       # no se pudo leer: la pantalla conserva lo que mostraba
            raise
        except Exception:
            items = []
        rpend = sum(i["status"] == "pendiente" for i in items)
        review_done = bool(items) and rpend == 0 and not running
        out["review"] = {"done": review_done and lote, "tanda_terminada": review_done, "pending": rpend,
                         "started": len(items) > rpend,
                         "unlocked": processed > 0, "total": len(items),
                         "aprobado": sum(i["status"] == "aprobado" for i in items),
                         "corregido": sum(i["status"] == "corregido" for i in items)}
        out["process"].update(processed=processed, cameras=len(touched),
                              with_animals=sum(i.get("category") == "con_animales" for i in items))
        try:
            sp = species_review.list_items(folder)["summary"]
            cams3 = stage3.cameras_status(folder)
        except StoreError:
            raise
        except Exception:
            sp, cams3 = {"total": 0, "pendiente": 0}, []
        crops = sum(c["recortes"] for c in cams3)
        ident = sum(c["identificados"] for c in cams3)
        # Una etapa que ya tiene trabajo guardado en disco no se vuelve a bloquear: si luego se procesan mas
        # camaras (o se reabre la revision), Identificar especies y Resumen siguen abiertas con lo ya hecho.
        # Como sale de los archivos de la carpeta, el estado es el mismo al cerrar y volver a abrir crAIX.
        verified = max(sp["total"] - sp["pendiente"], 0)
        species_done = sp["total"] > 0 and sp["pendiente"] == 0 and ident >= crops
        out["species"] = {"done": species_done and review_done and lote, "tanda_terminada": species_done,
                          "pending": sp["pendiente"] + max(crops - ident, 0),
                          "started": sp["total"] > 0, "unlocked": review_done or sp["total"] > 0}
        out["summary"] = {"done": species_done and review_done and lote, "pending": 0, "started": verified > 0,
                          "unlocked": species_done or verified > 0}
        if not running:
            eco.register_stages(folder, out)       # registro de campañas: avance e hitos (solo si cambió)
        return out

    # ------------------------------------------------------------------ analitica: ahorro de trabajo humano
    from ..analytics import human_time
    from ..analytics import report as savings_report
    from ..analytics import savings as savings_calc
    from ..analytics.baseline import STANDARD_NAME, STANDARD_NOTE, UNITS, Baseline, is_standard, measurement_stats
    from ..analytics.references import PROVENANCE, REFERENCES, RULES
    baseline = Baseline()

    def _time_view(folder: Path) -> dict:
        data = human_time.current(folder)
        tot = human_time.totals(data)
        return {"sesiones": data["sesiones"], "procesamiento": data["procesamiento"], "totales": tot,
                "actividades": human_time.ACTIVITIES, "idle_s": human_time.IDLE_S}

    @app.get("/api/time")
    def time_get(data_folder: str):
        folder = _folder(data_folder)
        if not folder.is_dir():
            raise HTTPException(400, "La carpeta no existe.")
        return _time_view(folder)

    @app.post("/api/time/{action}")
    def time_action(action: str, req: TimeAction):
        folder = _folder(req.data_folder)
        if not folder.is_dir():
            raise HTTPException(400, "La carpeta no existe.")
        try:
            if action == "start":
                human_time.start(folder, req.persona, req.actividad)
            elif action in ("pause", "resume", "finish", "ping", "delete"):
                getattr(human_time, action)(folder, req.id)
            elif action == "manual":
                human_time.add_manual(folder, req.persona, req.actividad, req.inicio, req.fin, req.nota or "")
            elif action == "edit":
                human_time.edit(folder, req.id, req.persona or None, req.actividad or None, req.intervalos,
                                req.nota, req.editor)
            else:
                raise HTTPException(404, "Acción no válida.")
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        return _time_view(folder)

    def _baseline_view() -> dict:
        data = baseline.load()
        return {"linea_base": data, "estadisticas": measurement_stats(data), "referencias": REFERENCES,
                "reglas": RULES, "procedencias": PROVENANCE, "unidades": UNITS,
                "estandar": {"activa": is_standard(data), "nombre": STANDARD_NAME, "nota": STANDARD_NOTE}}

    @app.post("/api/analytics/baseline/standard")
    def analytics_baseline_standard():
        """Vuelve a la configuracion estandar (version nueva; el historial y las mediciones se conservan)."""
        baseline.apply_standard()
        return _baseline_view()

    @app.get("/api/analytics/baseline")
    def analytics_baseline():
        return _baseline_view()

    @app.post("/api/analytics/baseline")
    def analytics_baseline_save(req: BaselineSave):
        try:
            baseline.save(req.model_dump(exclude={"cambio"}), req.cambio)
        except (ValueError, TypeError, KeyError) as exc:
            raise HTTPException(400, str(exc))
        return _baseline_view()

    @app.post("/api/analytics/measurement")
    def analytics_measurement(req: Measurement):
        try:
            baseline.add_measurement(req.model_dump())
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        return _baseline_view()

    @app.post("/api/analytics/measurement/delete")
    def analytics_measurement_delete(req: IdRequest):
        baseline.delete_measurement(req.id)
        return _baseline_view()

    @app.post("/api/analytics/calibrate")
    def analytics_calibrate(req: IdRequest):
        try:
            baseline.calibrate(req.id)
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        return _baseline_view()

    def _savings(req: AnalyticsRequest) -> tuple[Path, dict, dict]:
        folder = _folder(req.data_folder)
        if not folder.is_dir():
            raise HTTPException(400, "La carpeta no existe.")
        data = baseline.load()
        try:
            res = savings_calc.compute(review, species_review, folder, data,
                                       {"camara": req.camara, "desde": req.desde, "hasta": req.hasta})
        except ReviewError as exc:
            raise HTTPException(400, str(exc))
        return folder, res, data

    @app.post("/api/analytics/savings")
    def analytics_savings(req: AnalyticsRequest):
        _, res, _ = _savings(req)
        return res

    @app.post("/api/analytics/report")
    def analytics_report(req: AnalyticsRequest):
        folder, res, data = _savings(req)
        return savings_report.save(folder, res, data)

    @app.get("/api/analytics/reports")
    def analytics_reports(data_folder: str):
        return savings_report.list_reports(_folder(data_folder))

    @app.get("/api/analytics/report/download")
    def analytics_report_download(data_folder: str, name: str):
        try:
            p = savings_report.path_of(_folder(data_folder), name)
        except (ValueError, FileNotFoundError) as exc:
            raise HTTPException(404, str(exc))
        return FileResponse(p, filename=p.name,
                            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    @app.get("/api/review/tracks")
    def review_tracks(data_folder: str, id: str):
        try:
            return review.tracks(_folder(data_folder), id)
        except ReviewError as exc:
            raise HTTPException(400, str(exc))

    @app.post("/api/analytics/quick")
    def analytics_quick(req: FolderRequest):
        """Ahorro de tiempo de una persona con crAIX frente a hacerlo a mano (ver analytics/quick.py)."""
        from ..analytics import quick
        try:
            return quick.estimate(review, _folder(req.data_folder), species_review)
        except (FileNotFoundError, ReviewError) as exc:
            raise HTTPException(400, str(exc))

    @app.post("/api/summary/impact")
    def summary_impact(req: FolderRequest):
        """Cuanto acerto la IA y cuanto hubo que corregir en cada fase (ver review/impact.py)."""
        from ..review import impact
        try:
            return impact.compute(review, species_review, _folder(req.data_folder))
        except (FileNotFoundError, ReviewError) as exc:
            raise HTTPException(400, str(exc))

    @app.post("/api/summary/items")
    def summary_items(req: FolderRequest):
        try:
            return species_review.summary(_folder(req.data_folder))
        except FileNotFoundError as exc:
            raise HTTPException(400, str(exc))

    @app.post("/api/species/decision")
    def species_decision(req: SpeciesDecision):
        try:
            folder = _folder(req.data_folder)
            if req.all_in_file and req.action != "reabrir":
                out = species_review.decide_file(folder, req.id, req.action, req.reviewer, req.label, req.origin, req.comment, req.override, req.seen)
            else:
                out = species_review.decide(folder, req.id, req.action, req.reviewer, req.label, req.origin, req.comment, req.seen)
        except ReviewError as exc:
            raise HTTPException(400, str(exc))
        if not req.reviewer.startswith("IA ·") or req.restoring:
            crops = {req.id}
            if req.all_in_file and req.action != "reabrir":
                rows = {i["id"]: i for i in species_review.list_items(folder)["items"]}
                me = rows.get(req.id) or {}
                crops |= {k for k, i in rows.items() if i["video_id"] == me.get("video_id") and i["status"] != "pendiente" and i["final"] == me.get("final")}
            _follow(folder, crops=crops, back=req.restoring or req.action == "reabrir")
        # Solo lo que una persona identifico a mano: ahi no se vio ninguna sugerencia ni se busco la especie.
        if req.origin not in ("confirmacion_rapida", "aceptacion_en_bloque", "recuperada", "propuesta_agente") and not req.reviewer.startswith("IA ·"):
            try:
                from ..lector import parecidos
                parecidos.decided(species_engine.taxonomy(), folder, req.id, None if req.action == "reabrir" else req.label, req.suggested)
            except Exception:                            # noqa: BLE001 - medir nunca estorba la revision
                get_logger(__name__).exception("Se parece a: no se pudo anotar el acierto")
        return out

    @app.post("/api/species/similar")
    def species_similar(req: SimilarRequest):
        """«Se parece a…»: los recortes confirmados por una persona que mas se parecen a este."""
        from ..lector import parecidos
        return {"parecidos": parecidos.find(species_engine.taxonomy(), _folder(req.data_folder), req.id)}

    @app.get("/api/species/similar/foto")
    def species_similar_photo(ref: int):
        from ..lector import parecidos
        if (p := parecidos.photo(ref)) is None:
            raise HTTPException(404, "Ese recorte ya no está.")
        return FileResponse(p, headers={"Cache-Control": "no-store"})

    @app.post("/api/review/add-animals")
    def review_add_animals(req: ReviewDecision):
        """Individuos que el modelo no detectó: la persona los señala con un recuadro (a2, a3...)."""
        folder = _folder(req.data_folder)
        try:
            out = review.add_animals(folder, req.id, req.reviewer, req.crops or [], req.video_second, req.count, req.seen,
                                     species_review.trace_added(folder, req.reviewer, req.comment))
        except ReviewError as exc:
            raise HTTPException(400, str(exc))
        _follow(folder, files=True)
        return out

    @app.post("/api/species/remove-animal")
    def species_remove_animal(req: RemoveAnimal):
        try:
            out = species_review.remove_animal(_folder(req.data_folder), req.id, req.reviewer, req.reason, req.seen)
        except ReviewError as exc:
            raise HTTPException(400, str(exc))
        _follow(_folder(req.data_folder), crops={req.id}, files=True, why="La persona quitó ese individuo.")
        return out

    @app.post("/api/species/discard-file")
    def species_discard_file(req: RemoveAnimal):
        """El video o la foto no tiene animales: pasa a «sin animales» sin borrarse, y sale de especies."""
        folder = _folder(req.data_folder)
        refiner.release()
        try:
            crops = set(_in_video(folder, req.id))
            res = species_review.unless_changed(folder, req.seen, "sacarlo: sin animales",
                                                lambda: review.discard(folder, req.id, req.reviewer, req.reason))
        except ReviewError as exc:
            raise HTTPException(400, str(exc))
        _follow(folder, crops=crops, files=True, why="La persona sacó ese video: no tiene animales.")
        return res

    @app.post("/api/species/restore-file")
    def species_restore_file(req: RemoveAnimal):
        refiner.release()
        try:
            out = review.undo_discard(_folder(req.data_folder), req.id, req.reviewer)
        except ReviewError as exc:
            raise HTTPException(400, str(exc))
        _follow(_folder(req.data_folder), crops=set(_in_video(_folder(req.data_folder), out["id"])), back=True, files=True)
        return out

    @app.post("/api/species/restore-animal")
    def species_restore_animal(req: RestoreAnimal):
        try:
            out = species_review.restore_animal(_folder(req.data_folder), req.video_id, req.animal, req.reviewer)
        except ReviewError as exc:
            raise HTTPException(400, str(exc))
        _follow(_folder(req.data_folder), crops={c for c, i in _in_video(_folder(req.data_folder), req.video_id).items() if i["animal"] == req.animal}, back=True, files=True)
        return out

    @app.post("/api/species/approve-many")
    def species_approve_many(req: SpeciesMany):
        try:
            out = species_review.approve_many(_folder(req.data_folder), req.ids, req.reviewer)
        except ReviewError as exc:
            raise HTTPException(400, str(exc))
        _follow(_folder(req.data_folder), crops=set(req.ids))
        return out

    @app.get("/api/species/search")
    def species_search(q: str, country: str = ""):
        try:
            return species_engine.taxonomy().search(q, country.upper() or None, limit=25)
        except FileNotFoundError as exc:
            raise HTTPException(400, str(exc))

    @app.get("/api/species/dictionary")
    def species_dictionary(q: str = "", origin: str = "todas"):
        return species_engine.taxonomy().dictionary(q, origin if origin in ("todas", "speciesnet", "agregada") else "todas")

    @app.get("/api/species/ranks")
    def species_ranks():
        return species_engine.taxonomy().ranks()

    @app.post("/api/species/dictionary/add")
    def species_add(req: NewSpecies):
        from ..species.taxonomy import CustomSpeciesError, add_custom_species
        try:
            t = add_custom_species(species_engine.taxonomy(), req.model_dump(), req.reviewer, req.nota)
        except CustomSpeciesError as exc:
            raise HTTPException(400, str(exc))
        return {**t.as_dict(), "en_pais": True}

    @app.post("/api/species/dictionary/delete")
    def species_delete(req: DeleteSpecies):
        from ..species.taxonomy import CustomSpeciesError, delete_custom_species
        used = species_review.usage(_folder(req.data_folder), req.uuid) if req.data_folder else 0
        if used and not req.force:
            raise HTTPException(409, f"Esta especie esta asignada a {used} recorte(s) de esta carpeta.")
        try:
            row = delete_custom_species(species_engine.taxonomy(), req.uuid)
        except CustomSpeciesError as exc:
            raise HTTPException(400, str(exc))
        return {"deleted": row.get("nombre_comun"), "used": used}

    @app.post("/api/species/export")
    def species_export(req: FolderRequest):
        return {"path": str(species_review.export_csv(_folder(req.data_folder)))}

    # ------------------------------------------------------------------ Analitica (ecologia)
    from ..ecology.service import EcologyService
    from ..ecology import export as eco_export, taxa as eco_taxa, store as eco_store
    import base64 as _b64
    import tempfile as _tempfile
    eco = EcologyService(settings, review, species_review)
    app.state.eco = eco

    def _eco(fn):
        try:
            return fn()
        except (HTTPException, StoreError):
            raise
        except (ValueError, KeyError, FileNotFoundError) as exc:
            raise HTTPException(400, str(exc))

    def _blob(req: EcoRequest) -> bytes:
        if not req.archivo_b64:
            raise HTTPException(400, "Falta el archivo.")
        try:
            return _b64.b64decode(req.archivo_b64.split(",", 1)[-1])
        except Exception:
            raise HTTPException(400, "Archivo ilegible.")

    def _csv(req: EcoRequest):
        if not req.csv:
            return None
        p = Path(req.csv.strip().strip('"'))
        if not p.is_file():
            raise HTTPException(404, "No existe ese CSV.")
        return p

    @app.post("/api/eco/analyze")
    def eco_analyze(req: EcoRequest):
        return _eco(lambda: eco.analyze(_folder(req.data_folder), req.filtros, req.unidad, _csv(req)))

    @app.post("/api/eco/records")
    def eco_records(req: EcoRequest):
        return _eco(lambda: {"registros": eco.records(_folder(req.data_folder), req.ids or [], _csv(req))})

    @app.post("/api/eco/project")
    def eco_project(req: EcoRequest):
        return _eco(lambda: eco.project(_folder(req.data_folder)))

    @app.post("/api/eco/entity")
    def eco_entity(req: EcoRequest):
        return _eco(lambda: eco.save_entity(_folder(req.data_folder), req.tipo or "", req.valores or {}, req.autor, req.seen))

    @app.post("/api/eco/clock")
    def eco_clock(req: EcoRequest):
        """Corrige la hora de varias camaras. ids: instalaciones; valores: {camara: lo que marcaba, real: la verdadera}."""
        v = req.valores or {}
        return _eco(lambda: eco.fix_clock(_folder(req.data_folder), req.ids or [], str(v.get("camara") or ""), str(v.get("real") or ""), req.autor))

    @app.post("/api/eco/tables")
    def eco_tables(req: EcoRequest):
        return _eco(lambda: eco.analysis_tables(_folder(req.data_folder), req.filtros, req.unidad))

    @app.post("/api/eco/entity/delete")
    def eco_entity_delete(req: EcoRequest):
        return _eco(lambda: eco.delete_entity(_folder(req.data_folder), req.tipo or "", req.id or "", req.autor, req.seen) or {"ok": True})

    @app.post("/api/eco/policy")
    def eco_policy(req: EcoRequest):
        return _eco(lambda: eco.save_policy(_folder(req.data_folder), req.nombre or "", req.valores or {}, req.autor, req.seen))

    @app.post("/api/eco/restore")
    def eco_restore(req: EcoRequest):
        return _eco(lambda: eco_store.restore(_folder(req.data_folder), req.nombre or "", req.autor) and {"ok": True})

    @app.post("/api/eco/georef")
    def eco_georef(req: EcoRequest):
        return _eco(lambda: eco.add_georef(_folder(req.data_folder), req.estacion_id or "", req.valores or {}, req.autor, req.seen))

    @app.post("/api/eco/georef/resolve")
    def eco_georef_resolve(req: EcoRequest):
        return _eco(lambda: eco.resolve_georef(_folder(req.data_folder), req.id or "", req.accion or "", req.autor, req.seen))

    @app.post("/api/eco/georef/import")
    def eco_georef_import(req: EcoRequest):
        blob = _blob(req)
        with _tempfile.TemporaryDirectory() as d:
            p = Path(d) / Path(req.nombre or "puntos.csv").name
            p.write_bytes(blob)
            return _eco(lambda: eco.import_points(_folder(req.data_folder), p, p.name))

    @app.post("/api/eco/place")
    def eco_place(req: EcoRequest):
        return _eco(lambda: eco.place_camera(_folder(req.data_folder), req.id or "", req.nombre or "",
                                             req.valores or {}, req.autor))

    @app.post("/api/eco/campaign")
    def eco_campaign(req: EcoRequest):
        """Campaña de la carpeta madre: se crea al seleccionarla y se recupera al volver a abrirla."""
        return _eco(lambda: eco.campaign(_folder(req.data_folder)))

    @app.get("/api/eco/campaigns")
    def eco_campaigns():
        """Registro de todas las campañas abiertas en este equipo (config/campanas.json)."""
        return _eco(lambda: {"campanas": eco.campaigns()})

    @app.post("/api/eco/campaigns/remove")
    def eco_campaigns_remove(req: EcoRequest):
        """Quita una campaña del registro. No borra ni modifica su carpeta."""
        return _eco(lambda: eco.remove_campaign(req.id or ""))

    @app.post("/api/eco/catalogs")
    def eco_catalogs(req: EcoRequest):
        """Listas estandar (paises, zonas horarias, licencias, protocolos, DIVIPOLA…) y las del equipo."""
        folder = req.data_folder.strip().strip('"')
        return _eco(lambda: eco.catalogs(Path(folder) if folder else None))

    @app.post("/api/eco/catalogs/add")
    def eco_catalogs_add(req: EcoRequest):
        from ..ecology import catalogs as C
        return _eco(lambda: {"valor": C.add(eco.config_dir(), req.tipo or "", req.nombre or "")})

    @app.post("/api/eco/municipality")
    def eco_municipality(req: EcoRequest):
        """Municipio sugerido para una estacion: el de la cabecera mas cercana a su coordenada."""
        from ..ecology import catalogs as C
        v = req.valores or {}
        return _eco(lambda: {"municipio": C.nearest_municipality(float(v["lat"]), float(v["lon"]))})

    @app.post("/api/eco/locations/preview")
    def eco_locations_preview(req: EcoRequest):
        folder = req.data_folder.strip().strip('"')
        return _eco(lambda: {"filas": eco.preview_locations(req.filas or [], req.crs, Path(folder) if folder else None),
                             "columnas": eco.loc_columns(req.crs)})

    @app.post("/api/eco/locations/project")
    def eco_locations_project(req: EcoRequest):
        """Ubicaciones guardadas convertidas al sistema de coordenadas de la tabla."""
        return _eco(lambda: {"puntos": eco.project_points(req.filas or [], req.crs)})

    @app.get("/api/eco/locations/template")
    def eco_locations_template(data_folder: str, crs: str = "9377"):
        """Plantilla de Excel prellenada con la campaña, sus cámaras y lo que ya se sabe de cada una."""
        from urllib.parse import quote
        try:
            name, blob = eco.locations_template(_folder(data_folder), crs)
        except (ValueError, FileNotFoundError) as exc:
            raise HTTPException(400, str(exc))
        return Response(blob, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f"attachment; filename=\"ubicaciones.xlsx\"; filename*=UTF-8''{quote(name)}"})

    @app.post("/api/eco/locations/parse")
    def eco_locations_parse(req: EcoRequest):
        """Lee una plantilla de ubicaciones (Excel o CSV) para la tabla «Completar ubicaciones», sin guardar."""
        return _eco(lambda: eco.parse_locations_file(_folder(req.data_folder), _blob(req), req.nombre or ""))

    @app.post("/api/eco/locations/save")
    def eco_locations_save(req: EcoRequest):
        return _eco(lambda: eco.save_locations(_folder(req.data_folder), req.filas or [], req.crs, req.reemplazar,
                                               req.autor))

    @app.post("/api/eco/move")
    def eco_move(req: EcoRequest):
        return _eco(lambda: eco.confirm_move(_folder(req.data_folder), req.id or "", req.fecha or "",
                                             req.filas or [], req.autor))

    @app.post("/api/eco/export/preview")
    def eco_export_preview(req: EcoRequest):
        return _eco(lambda: eco.export_preview(_folder(req.data_folder), req.tipo or "registros", req.filtros,
                                               req.grano, req.generalizar))

    @app.get("/api/eco/georef/template")
    def eco_georef_template(data_folder: str):
        cols, rows = eco.georef_template(_folder(data_folder))
        return Response(tables.to_csv(cols, rows), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": 'attachment; filename="plantilla_coordenadas_camaras.csv"'})

    @app.post("/api/eco/gps-scan")
    def eco_gps(req: EcoRequest):
        return _eco(lambda: {"puntos": eco.scan_gps(_folder(req.data_folder), req.camara or "")})

    @app.post("/api/eco/map")
    def eco_map(req: EcoRequest):
        return _eco(lambda: eco.map_data(_folder(req.data_folder), req.filtros))

    @app.post("/api/eco/map/detections")
    def eco_map_detections(req: EcoRequest):
        """Detecciones por especie y especies registradas por cámara (lecturas del mapa)."""
        return _eco(lambda: eco.detection_map(_folder(req.data_folder), req.filtros))

    @app.post("/api/eco/location")
    def eco_location(req: EcoRequest):
        return _eco(lambda: eco.location(_folder(req.data_folder), req.estacion_id or "", req.despliegue_id, req.filtros))

    @app.get("/api/eco/media")
    def eco_media(data_folder: str, id: str):
        folder = _folder(data_folder)
        m = next((x for x in eco.dataset(folder).media if x["id"] == id), None)
        if m is None:
            raise HTTPException(404, "Archivo no encontrado")
        path = (folder / m["ruta"]).resolve()
        if not str(path).startswith(str(folder.resolve())) or not path.is_file():
            raise HTTPException(404, "Archivo no encontrado")
        mt = MEDIA_TYPES.get(path.suffix.lower())
        if mt is None:
            raise HTTPException(415, "Tipo de archivo no soportado")
        return FileResponse(path, media_type=mt, headers={"Cache-Control": "no-store"})

    @app.get("/api/eco/media/boxes")
    def eco_media_boxes(data_folder: str, id: str):
        """Recuadros de cada animal de un archivo y la especie con que se rotulan (revisada o prediccion)."""
        folder = _folder(data_folder)
        m = next((x for x in eco.dataset(folder).media if x["id"] == id), None)
        if m is None:
            raise HTTPException(404, "Archivo no encontrado")
        out = {"id": id, "archivo": m["archivo"], "camara": m["camara"], "tipo": m["tipo"], "ruta": m["ruta"],
               "resultado": m.get("resultado_etapa1"), "fecha": m.get("inicio") or m.get("fecha_camara") or "",
               "fps": None, "max_gap_frames": None, "animales": []}
        if m.get("resultado_etapa1") == "sin procesar":
            return out
        try:
            t = review.tracks(folder, m["ruta"])
        except ReviewError:
            return out
        try:
            labels = species_review.file_labels(folder, m["ruta"])
        except Exception:
            labels = {}
        out.update(fps=t["fps"], max_gap_frames=t["max_gap_frames"])
        for a in t["animals"]:
            lab = labels.get(a["id"]) or {"nombre": "Animal", "cientifico": "", "verificado": False,
                                           "estado": "sin identificar"}
            out["animales"].append({**a, **lab})
        return out

    @app.post("/api/eco/sources/refresh")
    def eco_sources(req: EcoRequest):
        return _eco(lambda: eco.refresh_sources(_folder(req.data_folder)))

    @app.post("/api/eco/sources/status")
    def eco_sources_status(req: EcoRequest):
        return {"trabajo": eco.jobs.get(str(_folder(req.data_folder))), "proveedores": eco_taxa.provider_status(settings)}

    @app.post("/api/eco/sources/mads")
    def eco_mads(req: EcoRequest):
        if req.descargar:
            try:
                return eco_taxa.mads_download()
            except Exception as exc:
                raise HTTPException(502, f"No se pudo descargar la lista del SiB ({exc}). Descárguela del portal y cárguela aquí.")
        return _eco(lambda: eco_taxa.mads_install(_blob(req), req.nombre or ""))

    @app.post("/api/eco/taxa/decide")
    def eco_taxa_decide(req: EcoRequest):
        return _eco(lambda: eco_taxa.decide(_folder(req.data_folder), req.id or "", req.valores or {}, req.autor))

    @app.post("/api/eco/template")
    def eco_template(req: EcoRequest):
        if req.tipo not in ("registros", "eventos"):
            raise HTTPException(400, "Tipo de plantilla: registros o eventos.")
        return _eco(lambda: eco_export.install_template(_blob(req), req.nombre or "plantilla.xlsx", req.tipo))

    @app.post("/api/eco/templates")
    def eco_templates(req: EcoRequest):
        return {k: {kk: vv for kk, vv in v.items() if kk != "_xlsx"} for k, v in eco_export.templates().items()}

    @app.post("/api/eco/export")
    def eco_export_run(req: EcoRequest):
        return _eco(lambda: eco.export(_folder(req.data_folder), req.tipo or "sib", req.filtros, req.grano,
                                       req.generalizar, req.autor))

    @app.post("/api/eco/report")
    def eco_report(req: EcoRequest):
        return _eco(lambda: eco.report(_folder(req.data_folder), req.filtros, req.unidad, req.autor))

    @app.post("/api/eco/history")
    def eco_history(req: EcoRequest):
        return _eco(lambda: eco.history(_folder(req.data_folder)))

    @app.post("/api/eco/reports")
    def eco_reports(req: EcoRequest):
        return {"reportes": eco.reports(_folder(req.data_folder))}

    # ------------------------------------------------------------------ exportar para Timelapse y descargas
    from ..exports import annotate as _ann, timelapse as _tl
    import datetime as _dt2
    import threading as _th

    def _taxonomy_or_none():
        try:
            return species_engine.taxonomy()
        except Exception:
            return None

    @app.post("/api/export/timelapse")
    def export_timelapse(req: FolderRequest):
        """Archivo de reconocimiento que Timelapse importa (formato MegaDetector, como AddaxAI). Se guarda en la
        carpeta de la campaña (las rutas son relativas a ella) y una copia en el historial de entregas."""
        folder = _folder(req.data_folder)
        if not folder.is_dir():
            raise HTTPException(400, "La carpeta no existe.")
        tax = _taxonomy_or_none()
        if tax is None:
            raise HTTPException(400, "Falta el modelo de SpeciesNet para nombrar las especies.")
        data = _tl.build(folder, settings, tax, __version__)
        resumen = data.pop("_resumen")
        if not resumen["archivos"]:
            raise HTTPException(400, "No hay archivos procesados en esta carpeta.")
        text = _json.dumps(data, ensure_ascii=False, indent=1)
        (folder / _tl.FILE_NAME).write_text(text, encoding="utf-8")
        out = eco_store.folder(folder) / "exportaciones" / f"{_dt2.datetime.now():%Y%m%d_%H%M%S}_timelapse"
        out.mkdir(parents=True, exist_ok=True)
        (out / _tl.FILE_NAME).write_text(text, encoding="utf-8")
        (out / "perfil_exportacion.json").write_text(_json.dumps({"perfil": {"perfil": "crAIX-timelapse-v1", **resumen}},
                                                                 ensure_ascii=False), encoding="utf-8")
        eco._registry_event(folder, "exportacion", f"Archivo para Timelapse: {resumen['archivos']} archivos, "
                            f"{resumen['recuadros']} recuadros.", carpeta=out.name)
        return {**resumen, "archivo": str(folder / _tl.FILE_NAME), "carpeta": out.name, "nombre": _tl.FILE_NAME}

    def _dl_dir(folder: Path) -> Path:
        d = eco_store.folder(folder) / "descargas_tmp"
        d.mkdir(parents=True, exist_ok=True)
        now = _time.time()
        for old in d.iterdir():                     # copias de descargas anteriores (más de 1 hora)
            try:
                if now - old.stat().st_mtime > 3600:
                    old.unlink()
            except OSError:
                pass
        return d

    @app.get("/api/media/download")
    def media_download(data_folder: str, path: str, cajas: bool = False, nombres: bool = False):
        """Una foto o un video, con o sin recuadros y nombres. El original nunca se modifica."""
        folder = _folder(data_folder)
        try:
            recs = _ann.records(folder, settings) if (cajas or nombres) else {}
            p = _ann.render(folder, settings, path, recs, _taxonomy_or_none(), cajas, nombres, _dl_dir(folder))
        except FileNotFoundError:
            raise HTTPException(404, "Archivo no encontrado")
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        mt = MEDIA_TYPES.get(p.suffix.lower(), "application/octet-stream")
        return FileResponse(p, media_type=mt, filename=p.name)

    media_jobs: dict[str, dict] = {}

    @app.post("/api/media/zip")
    def media_zip(req: MediaZip):
        """Descarga en lote (.zip, una carpeta por cámara) con los filtros de Analítica. Corre en segundo plano."""
        folder = _folder(req.data_folder)
        if any(j["estado"] == "procesando" for j in media_jobs.values()):
            raise HTTPException(409, "Ya se está preparando una descarga.")
        rels = _eco(lambda: eco.media_for_download(folder, req.filtros, req.grupo))
        if not rels:
            raise HTTPException(400, "No hay archivos con estos filtros.")
        stamp = f"{_dt2.datetime.now():%Y%m%d_%H%M%S}"
        out = eco_store.folder(folder) / "exportaciones" / f"{stamp}_medios"
        out.mkdir(parents=True, exist_ok=True)
        tag = ("recuadros_nombres" if req.cajas and req.nombres else "recuadros" if req.cajas
               else "nombres" if req.nombres else "originales")
        name = f"{req.grupo}_{tag}_{stamp}.zip"
        job = {"id": stamp, "estado": "procesando", "hechos": 0, "total": len(rels), "actual": "", "errores": [],
               "carpeta": out.name, "nombre": name, "cancel": _th.Event()}
        media_jobs.clear()
        media_jobs[stamp] = job
        tax = _taxonomy_or_none()

        def run():
            def prog(i, n, rel):
                job["hechos"], job["actual"] = i, Path(rel).name
            try:
                res = _ann.build_zip(folder, settings, rels, tax, req.cajas, req.nombres, out / name, prog, job["cancel"])
                job["errores"] = res["errores"]
                (out / "perfil_exportacion.json").write_text(_json.dumps({"perfil": {
                    "perfil": "crAIX-medios-v1", "grupo": req.grupo, "recuadros": req.cajas, "nombres": req.nombres,
                    "filtros": req.filtros or {}, "archivos": res["archivos"]}}, ensure_ascii=False), encoding="utf-8")
                job["estado"] = "terminado"
            except InterruptedError:
                job["estado"] = "cancelado"
                import shutil as _sh
                _sh.rmtree(out, ignore_errors=True)
            except Exception as exc:                 # noqa: BLE001
                job["estado"], job["mensaje"] = "error", str(exc)
        _th.Thread(target=run, daemon=True).start()
        return {k: v for k, v in job.items() if k != "cancel"}

    @app.get("/api/media/zip/status")
    def media_zip_status(id: str):
        job = media_jobs.get(id)
        if not job:
            raise HTTPException(404, "Descarga no encontrada.")
        return {k: v for k, v in job.items() if k != "cancel"}

    @app.post("/api/media/zip/cancel")
    def media_zip_cancel(req: IdRequest):
        job = media_jobs.get(req.id)
        if job:
            job["cancel"].set()
        return {"ok": True}

    @app.get("/api/eco/file")
    def eco_file(data_folder: str, path: str, inline: bool = False):
        base = eco_store.folder(_folder(data_folder)).resolve()
        p = (base / path).resolve()
        if not str(p).startswith(str(base)) or not p.is_file():
            raise HTTPException(404, "Archivo no encontrado")
        mt = {".html": "text/html; charset=utf-8", ".json": "application/json", ".csv": "text/csv; charset=utf-8",
              ".zip": "application/zip",
              ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}.get(p.suffix.lower(),
                                                                                                "application/octet-stream")
        disp = "inline" if inline else "attachment"
        return FileResponse(p, media_type=mt, headers={"Content-Disposition": f'{disp}; filename="{p.name}"'})

    @app.post("/api/open")
    def open_path(req: PathRequest):
        try:
            folder_picker.open_in_explorer(req.path)
        except FileNotFoundError:
            raise HTTPException(404, "La ruta no existe")
        return {"ok": True}

    # ------------------------------------------------------------------ agentes de IA (MCP): capa opcional
    from ..agent.api import install as _install_agent
    _install_agent(app, settings, jobs=jobs, stage3=stage3, engine=species_engine, folders=folders, review=review,
                   species=species_review, eco=eco,
                   progress=lambda f: progress(FolderRequest(data_folder=str(f))))
    refiner.hold = app.state.agent.behavior.local          # los recorridos esperan: el analisis local ocupa la tarjeta grafica

    return app

"""
/api/agent/*: lo que puede hacer un agente (op/…) y lo que solo decide una persona (persona/…).

Las operaciones del agente son los metodos publicos de AgentOps; cada una valida carpeta y modo. Las imagenes viajan
en base64 en `imagenes`, y el servidor MCP las convierte en contenido de imagen.
"""

from __future__ import annotations

import base64
import collections
import csv
import datetime as dt
import inspect
import io
import itertools
import threading
import time
from pathlib import Path
from types import SimpleNamespace

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, Response
from pydantic import BaseModel

from .. import __version__
from ..review.service import ReviewError
from ..storage import detections_json
from . import acciones, ayuda, buscar, files, historia, plantilla, reports, stats, triage, viewer
from . import policy as P
from .campaign import Orchestrator
from .evidence import FORMATS, Evidence, encode, mosaic, to_relative
from . import cards
from .audit import Audit
from .mosaics import IN_A_ROW, Mosaics
from .policy import AI_PREFIX, AgentError, Policy
from .proposals import BULK, Proposals
from .store import AgentStore, now

LOCAL_HOSTS = {"127.0.0.1", "localhost", "testserver"}
MEDIA = {".jpg", ".jpeg", ".png", ".mp4", ".mov", ".avi"}          # de lo que se hace miniatura


def _img(name: str, jpeg: bytes, mime: str = "image/jpeg") -> dict:
    return {"nombre": name, "mime": mime, "b64": base64.b64encode(jpeg).decode()}


def _page(items: list, limit: int, offset: int) -> dict:
    part = items[offset:offset + limit]
    return {"total": len(items), "desde": offset, "siguiente": offset + limit if offset + limit < len(items) else None,
            "items": part}


DIRECT = "Revisión directa de crAIX"


class Activity:
    """Lo que va haciendo el agente, para que la interfaz lo muestre como si lo hiciera la persona. Solo en memoria."""
    LOOK = {"view_media", "get_video_contact_sheet", "detect_animals_in_frame", "preview_bounding_box", "rerun_detection"}

    def __init__(self):
        self.seq, self.rows, self._lock = 0, collections.deque(maxlen=200), threading.Lock()

    def note(self, kind: str, folder: Path, **data) -> None:
        with self._lock:
            self.seq += 1
            self.rows.append({"n": self.seq, "tipo": kind, "carpeta": str(folder), **data})

    def since(self, n: int) -> list[dict]:
        with self._lock:
            return [r for r in self.rows if r["n"] > n]

    def _sheet(self, folder: Path, d: dict) -> None:
        """La pantalla recorre lo mismo que la IA tiene en la imagen."""
        m = AgentStore(folder).table("mosaicos").get(d["mosaico"]) or {}
        self.note("mosaico", folder, id=d["mosaico"], casillas=d["casillas"], representan=d["representan"], fase=m.get("fase"),
                  ids=[e["visto"] for e in (m.get("entradas") or {}).values()])

    def changed(self, folder: Path, pids: list[str], person: bool = False) -> None:
        """Que cambio y donde. Lo decidido junto es un solo aviso con el total: la pantalla abre unicamente lo ultimo."""
        found, rows = AgentStore(folder).proposals(), []
        for p in (found[i] for i in pids if i in found):
            if p["tipo"] == "accion":
                self.note("cambio", folder, propuesta=p["id"], estado=p["estado"], persona=person, fase="", ids=[], total=0, nombre="", accion=p["titulo"])
                continue
            r, d = p["resultado"] or {}, p["datos"]
            crops = r.get("asignados") or r.get("aceptados") or ([r["recorte"]] if r.get("recorte") else [])
            crops = crops or (d.get("recortes") if isinstance(d.get("recortes"), list) else []) or []
            files = [r["archivo"]] if r.get("archivo") else d.get("archivos") or ([p["archivo"]] if p["archivo"] else [])
            if p["tipo"] == "no_es_animal":                 # el recorte ya no esta: basta actualizar la lista
                crops, files = crops or [""], []
            row = {"propuesta": p["id"], "estado": p["estado"], "persona": person, "fase": "especies" if crops else "deteccion",
                   "ids": [x for x in (crops or files)[-12:] if x], "total": len(crops or files), "nombre": d.get("nombre_comun") or ""}
            if rows and all(rows[-1][k] == row[k] for k in ("estado", "fase", "nombre")):
                row["total"] += rows.pop()["total"]
            rows.append(row)
        for row in rows:
            self.note("cambio", folder, **row)

    def before(self, name: str, folder: Path, args: dict) -> None:
        if name in self.LOOK:
            first = lambda many, one: args[many][0] if isinstance(args.get(many), list) and args[many] else args.get(one)   # noqa: E731
            self.note("archivo", folder, id=args.get("id"), segundo=first("segundos", "segundo"), cuadro=first("cuadros", "cuadro"))
        elif name == "get_animal_crop" and args.get("ids"):
            self.note("recorte", folder, id=args["ids"][0], total=len(args["ids"]))

    def after(self, name: str, folder: Path, res: dict) -> None:
        d = res.get("datos") if isinstance(res.get("datos"), dict) else {}
        if name == "get_review_mosaic" and d.get("mosaico"):
            self._sheet(folder, d)
        elif name == "propose_behavior" and d.get("guardado"):
            self.note("comportamiento", folder, id=d["guardado"], nombre=d["nombre"])
        elif (name.startswith("propose_") or name in acciones.TOOLS) and str(d.get("id", "")).startswith("P-"):
            self.note("propuesta", folder, id=d["id"], titulo=d.get("titulo", ""), archivo=d.get("archivo", ""))
        elif name == "resolve_review_mosaic":
            for p in d.get("propuestas", []):
                self.note("propuesta", folder, id=p, titulo="", archivo="")
            if d.get("acuerdo"):
                self.changed(folder, [d["acuerdo"]])
            if (more := d.get("siguiente") or {}).get("mosaico"):
                self._sheet(folder, more)
        elif name in ("apply_review_batch", "undo_review_decision"):
            self.note("cambio", folder)
        elif made := files.made_by(name, d):
            for one in [made, *(d.get("otros_archivos") or [])]:
                self.note("archivo_creado", folder, nombre=one)


def final_table(svc, folder: Path, notes=None, only_if_changed: bool = False) -> dict:
    """La tabla de especies de siempre (la de «Exportar tabla»), al dia con todas las revisiones, para entregarla con el reporte.
    Es un acompañante: si no se puede escribir, el reporte sale igual y se dice por que."""
    path = Path(folder) / svc.species.cfg.get("export_csv", "identificacion_especies.csv")
    try:
        before = path.read_bytes() if path.is_file() else b""
        path = svc.species.export_csv(folder)
        if only_if_changed and path.read_bytes() == before:  # un retoque al reporte no vuelve a mostrar la misma tabla
            return {}
        with open(path, encoding="utf-8-sig", newline="") as fh:
            states = [r["estado"] for r in csv.DictReader(fh, delimiter=";")]
    except PermissionError:
        return {"avisos": [*(notes or []), f"No se pudo actualizar {path.name}: está abierto en otro programa (Excel). Pida a la persona que lo cierre y use export_results."]}
    except OSError as exc:
        return {"avisos": [*(notes or []), f"No se pudo escribir {path.name}: {exc.strerror or type(exc).__name__}."]}
    if not states:
        return {}
    left = sum(s in ("pendiente", "sin_clasificar") for s in states)
    return {"otros_archivos": [path.name], "tabla_especies": {"registros": len(states), "sin_revisar": left,
            "nota": "La persona ya la ve con su boton Descargar: toda la campaña, una fila por animal registrado, sin los filtros del reporte. Mencionela en una frase"
                    + (" y diga cuantos registros faltan por revisar: todavia no es la version final." if left else "; todos estan revisados.")}}


class AgentService(SimpleNamespace):
    """Servicios de crAIX que comparte la capa de agentes (los mismos objetos de la interfaz)."""

    def busy(self) -> bool:
        chat = getattr(self, "chat", None)
        behavior = getattr(self, "behavior", None)
        return self.orch.busy() or bool(chat and chat.busy()) or bool(behavior and behavior.busy())

    def campaign_report(self, folder: Path, agent: dict, fmt: str = "xlsx") -> dict:
        author = AI_PREFIX + (agent.get("modelo") or "agente")
        st = AgentStore(folder)
        eco = self.eco.report(folder, None, "camara", author)
        sp, rev, perf = stats.species(self, folder), stats.compute(self, folder, "revision"), stats.compute(self, folder, "rendimiento")
        prog = self.progress(folder)
        pend = [p for p in st.proposals().values() if p["estado"] == "pendiente"]
        d, i, s = perf["detection"], perf["individuals"], perf["species"]
        md = [f"# Informe de campaña: {folder.name}", "", f"Generado {now()} · crAIX {__version__} · {author}", "",
              "## Avance", ""]
        md += [f"- {n}: {'completo' if prog[k]['done'] else str(prog[k]['pending']) + ' pendiente(s)'}"
               for k, n in (("process", "Detección"), ("review", "Revisión"), ("species", "Especies"))]
        md += ["", "## Especies", "", "| Especie | Archivos | Registrados | Verificados |", "|---|---:|---:|---:|"]
        md += [f"| {x['nombre_comun']} ({x['nombre_cientifico'] or '—'}) | {x['archivos']} | {x['individuos_registrados']} "
               f"| {x['verificados']} |" for x in sp]
        md += ["", "## Correcciones a los modelos", "",
               f"- Falsos positivos: {d['false_positive']} · falsos negativos: {d['false_negative']}",
               f"- Individuos repetidos quitados: {i['removed']} · omitidos agregados: {i['manual']}",
               f"- Especies corregidas: {s['corrected']} de {s['verified']} verificadas", "", "## Revisión con INGA", "",
               f"- Propuestas: {rev['propuestas']} · {rev['por_estado']}", "", "## Requiere a una persona", ""]
        md += [f"- {p['id']} {p['titulo']}: {p['archivo'] or 'varios archivos'}"
               + (f" (crítica: {'; '.join(p['motivos_criticos'][:2])})" if p["critica"] else "") for p in pend] or ["- Nada pendiente."]
        out = st.root / "informes"
        out.mkdir(parents=True, exist_ok=True)
        path = out / f"informe_{dt.datetime.now():%Y%m%d_%H%M%S}.md"
        path.write_text("\n".join(md) + "\n", encoding="utf-8")
        notes = [f"{n}: {'completo' if prog[k]['done'] else str(prog[k]['pending']) + ' por hacer'}"
                 for k, n in (("process", "Detección"), ("review", "Revisión"), ("species", "Especies"))]
        notes += [f"Decisiones pendientes: {len(pend)}", f"Especies corregidas: {s['corrected']} de {s['verified']} verificadas",
                  "Las especies sin verificar son predicciones. Sumar individuos de varios archivos no da abundancia: un animal puede repetirse."]
        if fmt in ("xlsx", "excel") or not self.review.list_items(folder)["items"]:
            doc = reports.create(self, folder, f"Informe {folder.name}", fmt, reports.campaign_parts(self, folder, notes), author)
        else:
            doc = plantilla.create(self, folder, {"formato": fmt}, agent)
        return {"datos": {"archivo": doc["archivo"], "nota": doc["nota"], "resumen_md": str(path), "analitica": eco["carpeta"], "archivos_analitica": eco["archivos"],
                          "especies": sp, "revision": rev, "propuestas_pendientes": len(pend), **final_table(self, folder)}}


class AgentOps:
    """Un metodo publico = una operacion. Primer argumento: carpeta ya autorizada."""

    def __init__(self, svc: AgentService):
        self.s = svc

    # ------------------------------------------------------------------ util
    @staticmethod
    def _country(value: str | None) -> str | None:
        from ..species.taxonomy import country_code
        try:
            return country_code(value) if value else None
        except ValueError as exc:
            raise AgentError(str(exc))

    def _limit(self, n: int) -> int:
        return max(1, min(int(n), int(self.s.policy.cfg["lote_max"])))

    def _frame(self, folder, item, frame, second) -> tuple[Path, dict, int]:
        path = self.s.ev.path(folder, item)
        info = self.s.ev.info(path)
        if info["tipo"] == "imagen":
            return path, info, 0
        if frame is not None and not 1 <= int(frame) <= max(info["cuadros"], 1):
            raise AgentError(f"El video tiene cuadros de 1 a {info['cuadros']}.")
        return path, info, int(frame) if frame is not None else self.s.ev.frame_of(info, second)

    def _flagged(self, folder, item) -> bool:
        """El reanalisis vio una persona que la Etapa 1 no marco."""
        return (AgentStore(folder).table("senales").get(item) or {}).get("persona", 0) >= 0.3

    def _boxes(self, path, info, frame, boxes, fmt, width, height, region, adjust) -> tuple[list, list]:
        rel, notes = [to_relative(b, fmt, width, height, region) for b in boxes], []
        if adjust:
            self.s.ev.require_idle("Ajustar el recuadro")
            img = self.s.ev.frames(path, [frame])[frame]
            for i, b in enumerate(rel):
                hit = self.s.ev.snap(img, b)
                notes.append({"recuadro_agente": b, "megadetector": hit})
                if hit:
                    rel[i] = hit["bbox"]
        return rel, notes

    # ------------------------------------------------------------------ proyecto y procesamiento
    def open_project(self, folder, agente=None):
        s = self.s
        cams = s.folders.scan(folder)
        problems = []
        if not cams:
            problems.append("No hay subcarpetas: crAIX espera una carpeta por camara.")
        loose = len(s.folders.list_videos(folder)) + len(s.folders.list_images(folder))
        if loose:
            problems.append(f"{loose} archivo(s) sueltos en la raiz: no pertenecen a ninguna camara y no se procesan.")
        problems += [f"Camara {c.name}: sin fotos ni videos en su raiz ni resultados." for c in cams
                     if not (c.pending_videos or c.pending_images or c.processed_videos or c.processed_images)]
        if s.policy.mode != "consulta" and cams:
            s.eco.campaign(folder)              # misma campaña que crea la interfaz al elegir la carpeta
        s.activity.note("proyecto", folder)     # la pantalla abre la misma campaña
        AgentStore(folder).log("proyecto_abierto", (agente or {}).get("modelo") or "agente", agente=agente) \
            if s.policy.mode != "consulta" else None
        return {"proyecto": str(folder), "problemas": problems, **self.get_pipeline_status(folder)}

    def list_cameras(self, folder):
        return stats.compute(self.s, folder, "procesamiento")["camaras"]

    def get_pending_files(self, folder, camara=None, limite=50, desde=0):
        rows = [{"camara": c.name, "archivo": p.name, "mb": round(p.stat().st_size / 1e6, 1)}
                for c in self.s.folders.scan(folder) if not camara or c.name == camara
                for p in c.pending_videos + c.pending_images]
        return _page(rows, self._limit(limite), desde)

    def get_pipeline_status(self, folder):
        s = self.s
        st = AgentStore(folder)
        jobs = s.orch.load(folder)
        gui = s.jobs.current
        return {"modo": s.policy.mode, "etapas": s.progress(folder),
                "camaras": [{k: v for k, v in c.to_dict().items() if k != "path"} for c in s.folders.scan(folder)],
                "trabajos": [{k: j[k] for k in ("id", "tipo", "estado", "etapa", "mensaje")} for j in jobs[-5:]],
                "procesando_en_interfaz": bool(s.jobs.is_running() and gui and Path(gui.data_folder) == folder
                                               and not any(j["estado"] == "en_curso" for j in jobs)),
                "propuestas": stats.compute(s, folder, "revision")["por_estado"], "carpeta_agente": str(st.root)}

    def get_processing_configuration(self, folder):
        s, sp = self.s, self.s.settings.section("species")
        return {"version": __version__, "modo": s.policy.mode, "detector": {
                    "modelo": s.settings.model_path.name, "umbral": s.settings.section("detector")["confidence_threshold"],
                    "disponible": s.settings.model_path.exists()},
                "video": s.settings.section("video"), "especies": {
                    "modelo": Path(sp["model_dir"]).name, "pais": sp["country"], "umbral": sp["threshold"],
                    "disponible": s.engine.available}, "agente": dict(s.policy.cfg)}

    def _start(self, folder, kind, camaras, agente, **opt):
        s = self.s
        s.policy.require("propuesta", "Iniciar procesamientos")
        from ..api.folder_picker import save_last_folder
        job = s.orch.start(folder, kind, camaras, agente or {}, **{k: v for k, v in opt.items() if v is not None})
        save_last_folder(str(folder))           # la interfaz se abre en el mismo proyecto
        if (agente or {}).get("cliente") != DIRECT:      # lo pidio la persona: la pantalla pasa a mostrarlo. En una revision directa no se le interrumpe
            s.activity.note("inicio", folder, trabajo=job["id"], clase=kind)
        return job

    def start_detection(self, folder, camaras=None, agente=None):
        return self._start(folder, "deteccion", camaras, agente)

    def start_recheck(self, folder, camaras=None, archivos=None, umbral=None, incluir_revisados=False,
                      con_animales=True, repetir=False, agente=None):
        for a in archivos or []:
            self.s.ev.path(folder, a)
        return self._start(folder, "reanalisis", camaras, agente, archivos=archivos, umbral=umbral,
                           incluir_revisados=incluir_revisados, con_animales=con_animales, repetir=repetir)

    def start_species_classification(self, folder, camaras=None, pais=None, umbral=None, agente=None):
        return self._start(folder, "especies", camaras, agente, pais=self._country(pais), umbral_especies=umbral)

    def start_campaign_processing(self, folder, camaras=None, hasta="deteccion", reanalizar=False, pais=None, umbral=None,
                                  agente=None):
        steps = ["deteccion", "reanalisis", "revision", "especies", "revision_especies", "reporte"]
        last = {"deteccion": 1, "especies": 3, "reporte": 5}.get(hasta)
        if last is None:
            raise AgentError("hasta: deteccion, especies o reporte.")
        skip = steps[last + 1:] + ([] if reanalizar else ["reanalisis"])
        return self._start(folder, "campana", camaras, agente, omitir=skip, pais=self._country(pais), umbral_especies=umbral)

    def get_job_status(self, folder, trabajo=None):
        if trabajo:
            return self.s.orch.get(folder, trabajo)
        return self.s.orch.load(folder)

    def pause_processing(self, folder, trabajo):
        self.s.policy.require("propuesta", "Pausar")
        return self.s.orch.signal(folder, trabajo, "pausar")

    def cancel_processing(self, folder, trabajo):
        self.s.policy.require("propuesta", "Cancelar")
        return self.s.orch.signal(folder, trabajo, "cancelar")

    def resume_processing(self, folder, trabajo):
        self.s.policy.require("propuesta", "Retomar")
        job = self.s.orch.resume(folder, trabajo)
        self.s.activity.note("inicio", folder, trabajo=job["id"], clase=job["pasos"][job["paso"]])
        return job

    def get_processing_errors(self, folder, trabajo=None):
        jobs = [self.s.orch.get(folder, trabajo)] if trabajo else self.s.orch.load(folder)
        still = {(c.name, p.name) for c in self.s.folders.scan(folder) for p in c.pending_videos + c.pending_images}
        lost = detections_json.unreadable(folder / self.s.settings.output["detections_json"])
        still |= {tuple(f.split("/", 1)) for f in lost if "/" in f and (folder / f).is_file()}
        failed = {(f["camara"], f["archivo"]) for j in jobs for f in j["fallidos"]}
        if not trabajo:                                  # tambien los que se procesaron desde la pantalla
            failed |= {tuple(f.split("/", 1)) for f in lost if "/" in f}
        return {"fallidos": [{"camara": c, "archivo": f} for c, f in sorted(failed & still)],
                "errores": [{"trabajo": j["id"], "error": e} for j in jobs for e in j["errores"]][-50:],
                "trabajos_con_error": [{"id": j["id"], "mensaje": j["mensaje"]} for j in jobs if j["estado"] == "error"]}

    def retry_failed_files(self, folder, agente=None):
        failed = self.get_processing_errors(folder)["fallidos"]
        if not failed:
            raise AgentError("No hay archivos fallidos pendientes.")
        detections_json.retry_unreadable(folder / self.s.settings.output["detections_json"], [f"{f['camara']}/{f['archivo']}" for f in failed])
        return self._start(folder, "deteccion", sorted({f["camara"] for f in failed}), agente)

    def validate_stage_completion(self, folder):
        pr = self.s.progress(folder)
        why = []
        if pr["process"]["pending"]:
            why.append(f"Detección: {pr['process']['pending']} archivo(s) sin procesar.")
        if lost := detections_json.unreadable(folder / self.s.settings.output["detections_json"]):
            why.append(f"{len(lost)} archivo(s) no se pudieron leer: no cuentan como «sin animales» (ver get_processing_errors).")
        if pr["review"]["pending"]:
            why.append(f"Revisión: {pr['review']['pending']} archivo(s) sin confirmar; SpeciesNet espera a que cada cámara "
                       "quede completa.")
        if pr["species"]["pending"]:
            why.append(f"Especies: {pr['species']['pending']} recorte(s) por identificar o verificar.")
        return {"completas": {k: v["done"] for k, v in pr.items()}, "falta": why,
                "propuestas_sin_resolver": sum(p["estado"] in ("pendiente", "aprobada")
                                               for p in AgentStore(folder).proposals().values())}

    def generate_campaign_report(self, folder, comparar_con=None, formato="xlsx", agente=None):
        res = self.s.campaign_report(folder, agente or {}, formato)
        if comparar_con:
            res["datos"]["comparacion"] = stats.compare(self.s, folder, self.s.policy.folder(comparar_con))
        return res

    # ------------------------------------------------------------------ consulta y evidencia
    def list_processed_files(self, folder, camara=None, clasificacion=None, estado=None, min_individuos=None,
                             limite=50, desde=0):
        rows = [{"id": i["id"], "camara": i["camera"], "tipo": i["kind"], "clasificacion": i["category"],
                 "estado": i["status"], "revisor": i["reviewer"], "con_personas": i["persona"],
                 "individuos_modelo": i["count_model"], "individuos_revisado": i["count_final"],
                 "recortes": len(i["animals"]), "confianza": i["confidence"], "fecha": i["timestamp"]}
                for i in self.s.review.list_items(folder)["items"]
                if (not camara or i["camera"] == camara) and (not clasificacion or i["category"] == clasificacion)
                and (not estado or i["status"] == estado)
                and (min_individuos is None or (i["count_final"] or i["count_model"] or 0) >= min_individuos)]
        return _page(rows, self._limit(limite), desde)

    def get_detection_results(self, folder, ids):
        items = {i["id"]: i for i in self.s.review.list_items(folder)["items"]}
        signals, out = AgentStore(folder).table("senales"), []
        for item in ids[:self._limit(len(ids) or 1)]:
            it = items.get(item)
            if not it:
                out.append({"id": item, "error": "no es un archivo procesado"})
                continue
            rec = self.s.ev.record(folder, folder / item)
            fps = ((rec or {}).get("conteo") or {}).get("fps")
            out.append({"id": item, "clasificacion": it["category"], "estado": it["status"], "revisor": it["reviewer"],
                        "comentario": it["comment"], "conteo": (rec or {}).get("conteo"),
                        "individuos": [{
                            "animal": a.get("animal_id", k + 1), "recorte": self.s.review._rel(folder, Path(a["roi_filepath"])),
                            "confianza": a.get("megadetector_confidence"), "cuadro": a.get("frame_number"),
                            "recuadro": a.get("megadetector_bbox"), "origen": a.get("origen", "megadetector"),
                            "propuesto_por": a.get("propuesto_por"), "primer_cuadro": a.get("primer_frame"),
                            "ultimo_cuadro": a.get("ultimo_frame"), "cuadros_visto": a.get("frames_detectado"),
                            "segundos": [round((a[f] - 1) / fps, 1) for f in ("primer_frame", "ultimo_frame")]
                            if fps and a.get("primer_frame") else None}
                            for k, a in enumerate(self.s.review.animals_of(rec)) if a.get("roi_filepath")],
                        "quitados": it["removed_animals"], "reanalisis": signals.get(item)})
        return out

    def _media(self, folder, item: str) -> str:
        """El archivo que se quiere ver, aunque se haya pedido por uno de sus recortes o sin su subcarpeta."""
        parts, ev = Path(item).parts, self.s.ev
        if len(parts) > 2 and parts[-2] in ev.crop_dirs:
            return self.s.props._media_id(folder, self.s.props.find_crop(folder, item)[1])
        if len(parts) >= 2 and ".." not in parts and not (folder / item).is_file():
            found = [f"{parts[0]}/{d}/{parts[-1]}" for d in ev.media_dirs if (folder / parts[0] / d / parts[-1]).is_file()]
            if len(found) == 1:
                return found[0]
        return item

    def view_media(self, folder, id, segundos=None, cuadros=None, recuadros=True, cuadricula=False, region=None):
        id, notes = self._media(folder, id), []
        _, info, first = self._frame(folder, id, None, None)
        if region and len(region) == 4 and (region[0] + region[2] > 1.001 or region[1] + region[3] > 1.001) \
                and max(region) <= 1 and region[2] > region[0] and region[3] > region[1]:
            x, y, right, bottom = region                     # la dio por sus esquinas: aqui solo se mira, no se guarda nada
            region = [x, y, right - x, bottom - y]
            notes.append("La region se leyo como esquinas [x1, y1, x2, y2].")
        if cuadros and info["tipo"] != "imagen" and (last := max(info["cuadros"], 1)):
            inside = [c for c in cuadros if 1 <= int(c) <= last] or [last]
            if len(inside) < len(cuadros):
                notes.append(f"El video tiene cuadros de 1 a {last}: los demas se omitieron.")
            cuadros = inside
        if info["tipo"] == "imagen":
            nums = [0]
        elif cuadros:
            nums = [self._frame(folder, id, c, None)[2] for c in cuadros[:8]]
        else:
            nums = [self.s.ev.frame_of(info, x) for x in (segundos or [None])[:8]]
        views = self.s.ev.view(folder, id, nums, recuadros, cuadricula, region, flagged=self._flagged(folder, id))
        return {"datos": {"id": id, **info, **({"avisos": notes} if notes else {}), "vistas": [{k: v for k, v in w.items() if k != "jpeg"} for w in views]},
                "imagenes": [_img(f"cuadro {w['cuadro']}", w["jpeg"]) for w in views]}

    def get_video_contact_sheet(self, folder, id, cuadros=12, desde_s=None, hasta_s=None, recuadros=True):
        id = self._media(folder, id)
        jpeg, meta = self.s.ev.contact_sheet(folder, id, cuadros, desde_s, hasta_s, recuadros, self._flagged(folder, id))
        return {"datos": meta, "imagenes": [_img("mosaico", jpeg)]}

    def get_animal_crop(self, folder, ids):
        ids, tiles, meta = ids[:16], [], []
        cfg = self.s.policy.cfg
        for n, c in enumerate(ids, 1):
            _, rec, a = self.s.props.find_crop(folder, c)
            img = self.s.ev.crop(folder, c, rec)
            tiles.append((img, f"{n}"))
            meta.append({"n": n, "id": c, "archivo": self.s.props._media_id(folder, rec), "animal": a.get("animal_id", 1),
                         "cuadro": a.get("frame_number"), "ancho": img.shape[1], "alto": img.shape[0], "fecha": a.get("timestamp")})
        if len(tiles) > 1:
            cols = 2 if len(tiles) <= 4 else 4
            img = mosaic(tiles, cols, int(cfg["imagen_max"]) // cols, int(cfg["imagen_max"]) // cols)
        elif tiles:
            img = tiles[0][0]
        else:
            raise AgentError("Indique al menos un recorte.")
        return {"datos": {"recortes": meta, "nota": "Sin predicciones a propósito: identifique primero lo que ve y consulte "
                                                    "luego get_species_predictions."},
                "imagenes": [_img("recortes", encode(img, int(cfg["imagen_max"]), int(cfg["jpeg_calidad"]))[0])]}

    def get_species_predictions(self, folder, ids):
        items = {i["id"]: i for i in self.s.species.list_items(folder)["items"]}
        out = []
        for c in ids[:self._limit(len(ids) or 1)]:
            i = items.get(c)
            out.append({"id": c, "error": "sin prediccion de SpeciesNet"} if not i else {
                "id": c, "prediccion": i["prediction"], "puntaje": i["score"], "nivel": i["level"], "fuente": i["source"],
                "pais": i["country"], "umbral": i["threshold"],
                "top5": [{k: t[k] for k in ("nombre_comun", "nombre_cientifico", "uuid", "puntaje", "en_pais")} for t in i["top5"]],
                "estado": i["status"], "final": i["final"], "revisor": i["reviewer"]})
        return out

    def search_species_taxonomy(self, folder, texto, pais=None, limite=15):
        country = self._country(pais) or self.s.engine.cfg.get("country", "COL")
        return self.s.engine.taxonomy().search(texto, country, limit=self._limit(limite))

    def get_review_candidates(self, folder, fase="deteccion", camaras=None, exhaustiva=False, incluir_verificados=False,
                              incluir_revisados=False, min_individuos=None, taxon="", limite=20, desde=0):
        if fase not in ("deteccion", "especies"):
            raise AgentError("fase: deteccion o especies.")
        rows = triage.candidates(folder, fase, self.s.review, self.s.species, AgentStore(folder), self.s.policy.cfg,
                                 cameras=camaras, exhaustive=exhaustiva, include_verified=incluir_verificados,
                                 include_seen=incluir_revisados, min_count=min_individuos, taxon=taxon)
        return _page(rows, self._limit(limite), desde)

    def get_similar_records(self, folder, etiqueta, limite=8):
        """Recortes ya verificados por una persona con la misma especie (o dentro del mismo grupo)."""
        tax = self.s.engine.taxonomy()
        t = tax.taxon(etiqueta)
        if t is None or etiqueta not in tax.by_uuid and ";" not in etiqueta:
            raise AgentError("Use una etiqueta o uuid de search_species_taxonomy.")
        key = [x for x in (t.clase, t.orden, t.familia, t.genero, t.especie) if x]
        hits = [i for i in self.s.species.list_items(folder)["items"] if i["final"]
                and not (i["reviewer"] or "").startswith(AI_PREFIX) and not self.s.props._has_person(folder, i["video_id"])
                and [i["final"][k] for k in ("clase", "orden", "familia", "genero", "especie")][:len(key)] == key]
        if not hits:
            return {"datos": {"total": 0, "nota": "No hay registros verificados por personas de ese grupo en esta campaña."}}
        res = self.get_animal_crop(folder, [h["id"] for h in hits[:min(int(limite), 16)]])
        for m, h in zip(res["datos"]["recortes"], hits):
            m.update(especie=h["final"]["nombre_comun"], revisor=h["reviewer"])
        res["datos"].update(total=len(hits), nota="Referencias verificadas por personas.")
        return res

    # ------------------------------------------------------------------ deteccion a pedido
    def detect_animals_in_frame(self, folder, id, segundo=None, cuadro=None, umbral=0.15, region=None, teselas=False):
        self.s.ev.require_idle("Detectar en un cuadro")
        path, info, n = self._frame(folder, id, cuadro, segundo)
        rec = self.s.ev.record(folder, path)
        img = self.s.ev.frames(path, [n])[n]
        self.s.ev.protect(path, rec, img, self._flagged(folder, id))
        dets = self.s.ev.detect_animals(img, min(max(float(umbral), 0.05), 0.95), region, teselas)
        from ..detection.tracking import iou
        known = self.s.ev.known_boxes(rec, info, n)
        for d in dets:
            d["ya_registrado"] = next((f"a{i}" for i, b in known if iou(b, d["bbox"]) >= 0.4), None)
        view = self.s.ev.view(folder, id, [n], True, False, None, [
            (d["bbox"], f"{k} {d['conf']:.2f}", (0, 190, 255)) for k, d in enumerate(dets, 1) if not d["ya_registrado"]],
            self._flagged(folder, id))[0]
        return {"datos": {"id": id, "cuadro": n, "segundo": view["segundo"], "umbral": umbral, "detecciones": [
                    {"n": k, "recuadro": d["bbox"], "confianza": d["conf"], "ya_registrado": d["ya_registrado"]}
                    for k, d in enumerate(dets, 1)]}, "imagenes": [_img("detecciones", view["jpeg"])]}

    def rerun_detection(self, folder, id, umbral=None):
        """Todo el archivo con umbral bajo; compara con lo registrado. Se guarda como señal, no cambia el registro."""
        self.s.ev.require_idle("Volver a detectar")
        cfg = self.s.policy.cfg
        res = self.s.ev.reanalyze(folder, id, float(umbral or cfg["umbral_reanalisis"]), int(cfg["cuadros_reanalisis"]),
                                  stop=self.s.jobs.is_running)
        if res is None:
            raise AgentError("crAIX empezo a procesar y se solto la GPU; intente cuando termine.")
        if self.s.policy.mode != "consulta":
            AgentStore(folder).update_table("senales", {id: {**res, "fecha": now()}})
        return res

    def preview_bounding_box(self, folder, id, recuadro, segundo=None, cuadro=None, formato="relativo", ancho=None,
                             alto=None, region=None, ajustar=False):
        path, info, n = self._frame(folder, id, cuadro, segundo)
        rel, notes = self._boxes(path, info, n, [recuadro], formato, ancho, alto, region, ajustar)
        rec, flag = self.s.ev.record(folder, path), self._flagged(folder, id)
        view = self.s.ev.view(folder, id, [n], True, False, None, [(rel[0], "nuevo", (0, 190, 255))], flag)[0]
        crop = self.s.ev.new_crop(self.s.ev.protect(path, rec, self.s.ev.frames(path, [n])[n], flag), rel[0])
        jpeg, w, h = encode(crop, 640, int(self.s.policy.cfg["jpeg_calidad"]))
        x, y, bw, bh = rel[0]
        return {"datos": {"id": id, "cuadro": n, "segundo": view["segundo"], "recuadro": rel[0], "formatos": FORMATS,
                          "pixeles_originales": [round(x * info["ancho"]), round(y * info["alto"]),
                                                 round(bw * info["ancho"]), round(bh * info["alto"])],
                          "ajuste": notes or None, "recorte_px": [crop.shape[1], crop.shape[0]]},
                "imagenes": [_img("contexto", view["jpeg"]), _img("recorte", jpeg)]}

    # ------------------------------------------------------------------ propuestas
    def _view(self, folder, p, images=True):
        st, p = AgentStore(folder), acciones.masked(p)
        out = {"datos": {k: v for k, v in p.items() if k != "huella"}}
        if p["tipo"] == "accion" and p["estado"] == "pendiente":     # la conversacion pudo empezar en otra campaña
            out["datos"] |= {"campana": folder.name, "para_aprobar": f"Diga que es en la campaña «{folder.name}» y que la aprueba en este panel de INGA, en el botón «Decisiones» o «Ver» al final del chat. Sin enlaces."}
        if images:
            keys = [k for k in p["evidencia"] if not (k.startswith("recorte") and "comparacion" in p["evidencia"])]
            out["imagenes"] = []
            for k in keys[:6]:
                from ..storage.roi import read_image
                img = read_image(st.evidence(p["evidencia"][k]))
                out["imagenes"].append(_img(k, encode(img, 900, 80)[0]))
        return out

    def propose_missing_individual(self, folder, id, recuadros, justificacion, segundo=None, cuadro=None,
                                   formato="relativo", ancho=None, alto=None, region=None, ajustar=True, conteo=None,
                                   confianza=None, forzar=False, agente=None):
        self.s.policy.require("propuesta", "Registrar propuestas")
        path, info, n = self._frame(folder, id, cuadro, segundo)
        if ajustar and (self.s.jobs.is_running() or self.s.stage3.is_running()):
            ajustar = False                     # sin GPU libre vale el recuadro del agente, que igual ve una persona
        rel, notes = self._boxes(path, info, n, recuadros, formato, ancho, alto, region, ajustar)
        res = self._view(folder, self.s.props.missing(folder, agente or {}, id, n, rel, justificacion, confianza, conteo, forzar))
        res["datos"]["ajuste"] = notes or None
        return res

    def propose_crop_replacement(self, folder, recorte, recuadro, justificacion, segundo=None, cuadro=None,
                                 formato="relativo", ancho=None, alto=None, region=None, ajustar=True, confianza=None,
                                 agente=None):
        self.s.policy.require("propuesta", "Registrar propuestas")
        item = self.s.props._media_id(folder, self.s.props.find_crop(folder, recorte)[1])
        path, info, n = self._frame(folder, item, cuadro, segundo)
        ajustar = ajustar and not (self.s.jobs.is_running() or self.s.stage3.is_running())
        rel, _ = self._boxes(path, info, n, [recuadro], formato, ancho, alto, region, ajustar)
        return self._view(folder, self.s.props.recrop(folder, agente or {}, recorte, n, rel[0], justificacion, confianza))

    def propose_duplicate_removal(self, folder, recorte, mismo_que, justificacion, confianza=None, agente=None):
        return self._view(folder, self.s.props.duplicate(folder, agente or {}, recorte, mismo_que, justificacion, confianza))

    def propose_individual_count(self, folder, id, conteo, justificacion, segundo=None, confianza=None, agente=None):
        return self._view(folder, self.s.props.count(folder, agente or {}, id, conteo, justificacion, segundo, confianza), False)

    def propose_detection_correction(self, folder, id, justificacion, confianza=None, agente=None):
        return self._view(folder, self.s.props.false_positive(folder, agente or {}, id, justificacion, confianza), False)

    def propose_detection_approval(self, folder, ids, justificacion, confianza=None, agente=None):
        return self._view(folder, self.s.props.approve_detections(folder, agente or {}, ids, justificacion, confianza), False)

    def propose_species_correction(self, folder, recorte, etiqueta, justificacion, rasgos="", confianza=None,
                                   a_ciegas=False, agente=None):
        return self._view(folder, self.s.props.species_fix(folder, agente or {}, recorte, etiqueta, justificacion, rasgos,
                                                           confianza, a_ciegas), False)

    def propose_species_acceptance(self, folder, recortes, justificacion, confianza=None, agente=None):
        return self._view(folder, self.s.props.accept_species(folder, agente or {}, recortes, justificacion, confianza), False)

    def classify_animal_crop(self, folder, propuesta):
        return self.s.props.classify(folder, propuesta)

    def set_campaign_zone(self, folder, zona, agente=None):
        """La zona que dijo la persona. Es una pista para identificar: no cambia ningun resultado."""
        self.s.policy.require("propuesta", "Guardar la zona")
        AgentStore(folder).update_table("contexto", {"zona": " ".join(zona.split())[:120]})
        return {"zona": self.s.mosaics.zone(folder)}

    def mark_reviewed(self, folder, ids, fase, nota="", agente=None):
        """El agente los miro y no encontro nada que corregir. No es una aprobacion."""
        self.s.policy.require("propuesta", "Registrar lo revisado")
        if fase not in ("deteccion", "especies"):
            raise AgentError("fase: deteccion o especies.")
        for i in ids:
            self.s.ev.path(folder, i, crop=fase == "especies")
        st = AgentStore(folder)
        st.update_table("revisados", {f"{fase}|{i}": {"fecha": now(), "agente": agente, "nota": nota} for i in ids})
        st.log("revisado_sin_hallazgos", AI_PREFIX + ((agente or {}).get("modelo") or "agente"), fase=fase, archivos=ids, nota=nota)
        return {"marcados": len(ids), "nota": "No aprueba nada; use propose_detection_approval o propose_species_acceptance."}

    def list_review_proposals(self, folder, estado=None, tipo=None, solo_criticas=False, limite=50, desde=0):
        rows = [{**{k: p[k] for k in ("id", "tipo", "titulo", "estado", "archivo", "datos", "justificacion", "confianza",
                                      "critica", "motivos_criticos", "advertencias", "creada")}, "modelo": p["agente"]["modelo"]}
                for p in map(acciones.masked, AgentStore(folder).proposals().values())
                if (not estado or p["estado"] == estado) and (not tipo or p["tipo"] == tipo)
                and (not solo_criticas or p["critica"])]
        return _page(rows, self._limit(limite), desde)

    def get_review_proposal(self, folder, propuesta):
        return self._view(folder, self.s.props.get(folder, propuesta))

    def apply_review_batch(self, folder, propuestas=None, agente=None):
        self.s.policy.require("ejecucion", "Aplicar correcciones")
        return self.s.apply_many(folder, propuestas, AI_PREFIX + ((agente or {}).get("modelo") or "agente"))

    def reject_review_proposal(self, folder, propuestas, motivo, agente=None):
        self.s.policy.require("propuesta", "Retirar propuestas")
        return {"retiradas": self.s.props.reject(folder, propuestas, AI_PREFIX + ((agente or {}).get("modelo") or "agente"),
                                                 motivo, human=False)}

    def undo_review_decision(self, folder, propuesta, agente=None):
        self.s.policy.require("ejecucion", "Deshacer")
        p = self.s.props.undo(folder, propuesta, AI_PREFIX + ((agente or {}).get("modelo") or "agente"))
        return {"id": p["id"], "estado": p["estado"]}

    def get_review_history(self, folder, propuesta=None, limite=50, desde=0):
        rows = [r for r in reversed(AgentStore(folder).history()) if not propuesta or r.get("propuesta") == propuesta]
        return _page(rows, self._limit(limite), desde)

    def get_traceability(self, folder, evento="", persona="", fase="", camara="", buscar="", archivo="", desde="", hasta="", solo_en_bloque=False,
                         solo_deshecho=False, limite=20, pos=0):
        """La misma linea de tiempo que ve la persona en Trazabilidad (historia.py)."""
        return self.s.history.tell(folder, evento, max(1, min(self._limit(limite), 50)), max(0, pos), persona=persona, fase=fase, camara=camara, buscar=buscar,
                                   archivo=archivo, desde=desde, hasta=hasta, bloque=solo_en_bloque, deshecho=solo_deshecho)

    # ------------------------------------------------------------------ analisis
    def get_statistics(self, folder, tipo="procesamiento"):
        return stats.compute(self.s, folder, tipo)

    def generate_chart(self, folder, tipo="especies", a_medida=None, forma=""):
        if tipo == "mapa" and not a_medida:                  # la persona lo ve como archivo; a la IA no se le muestra donde estan las camaras
            R = plantilla.gather(self.s, folder, {}, {})
            made = plantilla.cameras_map(self.s, folder, R, {})
            if not made["imagen"]:
                raise AgentError(R["notas"][-1])
            path = AgentStore(folder).root / "graficas" / f"mapa_{dt.datetime.now():%Y%m%d_%H%M%S_%f}.png"
            path.parent.mkdir(parents=True, exist_ok=True)
            from PIL import Image
            Image.open(io.BytesIO(made["imagen"])).save(path)
            return {"datos": {"archivo": str(path), "nota": "La persona ya ve el mapa. Usted no recibe la imagen: trae ubicaciones.", **({"avisos": R["notas"]} if R["notas"] else {})}, "imagenes": []}
        if a_medida:
            part = reports._parts(self.s, folder, [{**({"forma": forma} if forma else {}), **a_medida, "tipo": "grafico"}])[0]
            if not part["filas"]:
                raise AgentError("No hay datos para esa grafica: revise la fuente y los filtros.")
            path = AgentStore(folder).root / "graficas" / f"grafica_{dt.datetime.now():%Y%m%d_%H%M%S_%f}.png"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(png := reports._png(part))
            return {"datos": {"archivo": str(path), "valores": part["filas"]}, "imagenes": [_img("grafica", png, "image/png")]}
        png, rows, path = stats.chart(self.s, folder, tipo, forma)
        return {"datos": {"archivo": path, "valores": rows}, "imagenes": [_img(tipo, png, "image/png")]}

    def export_results(self, folder):
        return {"archivo": self.s.species.export_csv(folder).relative_to(folder).as_posix(), "carpeta": str(folder), "separador": ";",
                "nota": "Una fila por recorte. Para entregas SiB use Analítica en la interfaz (generaliza coordenadas sensibles)."}

    # ------------------------------------------------------------------ revision austera (mosaics.py)
    def plan_review(self, folder, fase="especies", camaras=None):
        return self.s.mosaics.plan(folder, self._phase(fase), camaras)

    def get_review_mosaic(self, folder, fase="especies", camaras=None, solo_pedido=False, modelo="", reservar=False):
        meta, jpeg = self.s.mosaics.sheet(folder, self._phase(fase), camaras, solo_pedido, modelo, int(reservar))
        return {"datos": meta, "imagenes": [_img("mosaico", jpeg)] if jpeg else []}

    def resolve_review_mosaic(self, folder, mosaico, respuestas, rasgos=None, confianza=None, agente=None, siguiente=False):
        """`siguiente`: la respuesta trae de una vez el mosaico que sigue. Cada viaje a la IA reenvia todo el contexto.
        Un revisor (mosaico reservado) recibe unos pocos y termina: asi su contexto tampoco crece."""
        turn = self.s.mosaics.reserved(folder, mosaico)
        out = self.s.mosaics.resolve(folder, mosaico, respuestas, agente or {}, rasgos, confianza)
        if not siguiente:
            return out
        if turn >= IN_A_ROW:
            return {**out, "siguiente": {"mosaico": None, "nota": "Hasta aquí llega usted: conteste «siga»."}}
        m = AgentStore(folder).table("mosaicos")[mosaico]
        meta, jpeg = self.s.mosaics.sheet(folder, "conteo" if m.get("conteo") else m["fase"], m.get("camaras"), model=(agente or {}).get("modelo") or "", reserve=turn + 1 if turn else 0)
        return {"datos": {**out, "siguiente": meta}, "imagenes": [_img("mosaico", jpeg)] if jpeg else []}

    def get_review_index(self, folder, mosaico="", busca="", limite=30):
        return self.s.mosaics.index(folder, mosaico.strip(), busca, limite)

    # ------------------------------------------------------------------ auditoria (audit.py)
    def start_audit(self, folder, muestra=None, ayudas="", agente=None):
        return self._audit_sheet(folder, self.s.audit.start(folder, agente or {}, muestra, ayudas)["auditoria"])

    def _audit_sheet(self, folder, auditoria, extra=None):
        meta, jpeg = self.s.audit.sheet(folder, auditoria)
        return {"datos": {**(extra or {}), **meta}, "imagenes": [_img("auditoria", jpeg)] if jpeg else []}

    def answer_audit(self, folder, auditoria, hoja, respuestas, confianza=None, agente=None):
        out = self.s.audit.answer(folder, auditoria, hoja, respuestas, confianza)
        return self._audit_sheet(folder, auditoria, out) if out["faltan"] else out

    def audit_status(self, folder):
        return self.s.audit.status(folder)

    def propose_rule_acceptance(self, folder, camaras=None, agente=None):
        return self._view(folder, self.s.mosaics.rule_acceptance(folder, camaras, agente or {}), False)

    def propose_species_batch(self, folder, etiqueta, justificacion, recortes=None, mosaico=None, casillas=None, rasgos="",
                              confianza=None, a_ciegas=False, agente=None):
        crops = list(recortes or []) + (self.s.mosaics.crops_of(folder, mosaico, casillas or []) if mosaico else [])
        state = {i["id"]: i["status"] for i in self.s.species.list_items(folder)["items"]}
        done = [c for c in crops if state.get(c, "pendiente") != "pendiente"]
        if len(done) < len(crops):                           # lo que ya se confirmo no frena a los demas
            crops = [c for c in crops if c not in done]
        out = self._view(folder, self.s.props.species_batch(folder, agente or {}, crops, etiqueta, justificacion, rasgos,
                                                            confianza, a_ciegas), False)
        if done:
            out["datos"]["ya_confirmados"] = {"recortes": done[:20], "total": len(done), "nota": "No entraron: para cambiar uno use propose_species_correction."}
        return out

    def propose_new_species(self, folder, nombre_comun, clase, justificacion, orden="", familia="", genero="", especie="",
                            recortes=None, confianza=None, agente=None):
        fields = dict(nombre_comun=nombre_comun, clase=clase, orden=orden, familia=familia, genero=genero, especie=especie)
        return self._view(folder, self.s.props.new_species(folder, agente or {}, fields, justificacion, recortes or [], confianza), False)

    @staticmethod
    def _phase(fase):
        if fase not in ("deteccion", "especies", "conteo"):
            raise AgentError("fase: deteccion o especies.")
        return fase

    # ------------------------------------------------------------------ los demas botones de crAIX (acciones.py)
    def get_app_help(self, folder, pregunta):
        return ayuda.search(pregunta or "")

    def list_app_actions(self, folder, buscar=""):
        return self.s.actions.listing(buscar or "")

    def run_app_action(self, folder, accion, datos=None, justificacion="", agente=None):
        out = self.s.actions.run(folder, agente or {}, accion, datos, justificacion)
        return self._view(folder, out, False) if out.get("tipo") == "accion" else out

    def set_camera_locations(self, folder, ubicaciones=None, sistema="4326", adjunto=None, justificacion="", agente=None):
        return self._view(folder, self.s.actions.locations(folder, agente or {}, dict(ubicaciones=ubicaciones, sistema=sistema, adjunto=adjunto), justificacion), False)

    # ------------------------------------------------------------------ archivos (files.py)
    def list_generated_files(self, folder):
        return files.listing(folder)

    def read_generated_file(self, folder, archivo, hoja=None, columnas=None, columna=None, condicion="contiene", valor=None,
                            limite=30, desde=0):
        return files.read(folder, archivo, hoja, columnas, columna, condicion, valor, limite, desde)

    def edit_generated_file(self, folder, archivo, operaciones, nombre=None, hoja=None, agente=None):
        self.s.policy.require("propuesta", "Crear archivos")
        if not operaciones and not nombre:
            raise AgentError("Indique al menos una operacion.")
        return files.edit(folder, archivo, operaciones, nombre, AI_PREFIX + ((agente or {}).get("modelo") or "agente"), hoja)

    def query_campaign_data(self, folder, fuente, columnas=None, filtros=None, agrupar_por=None, calculos=None, ordenar_por=None,
                            descendente=False, limite=50):
        return reports.answer(self.s, folder, dict(fuente=fuente, columnas=columnas, filtros=filtros, agrupar_por=agrupar_por, calculos=calculos,
                                                   ordenar_por=ordenar_por, descendente=descendente, limite=limite))

    def get_behavior_results(self, folder, especie=""):
        return self.s.behavior.brief(folder, especie)

    def get_behavior_videos(self, folder):
        self.s.policy.require("propuesta", "Analizar comportamiento")
        meta, shots = self.s.behavior.batch(folder)
        return {"datos": meta, "imagenes": [{**_img(k, b""), "b64": b} for k, b in zip(meta["videos"], shots)]}

    def save_behavior(self, folder, respuestas, agente=None):
        self.s.policy.require("propuesta", "Analizar comportamiento")
        return self.s.behavior.save(folder, respuestas, (agente or {}).get("modelo") or "")

    def propose_behavior(self, folder, id, que_se_ve, si=None, detalle="", prueba="", agente=None):
        self.s.policy.require("propuesta", "Guardar el comportamiento")
        return self.s.behavior.propose(folder, id, que_se_ve, si or [], detalle, prueba, (agente or {}).get("modelo") or "")

    def create_document(self, folder, titulo, partes, formato="xlsx", agente=None):
        self.s.policy.require("propuesta", "Crear archivos")
        return reports.create(self.s, folder, titulo, formato, partes, AI_PREFIX + ((agente or {}).get("modelo") or "agente"))

    def create_report(self, folder, agente=None, **opciones):
        self.s.policy.require("propuesta", "Crear archivos")
        return {**(r := plantilla.create(self.s, folder, opciones, agente or {})), **final_table(self.s, folder, r.get("avisos"), bool(opciones.get("sobre_el_anterior")))}

    def analyze_local_file(self, folder, adjunto, umbral=None, especies=True):
        """MegaDetector y SpeciesNet sobre un adjunto de la persona. Devuelve texto: el archivo no sale del equipo."""
        path = Path(files.attachment(folder, adjunto)["ruta"])
        return {"adjunto": adjunto, "nombre": path.name, **self.s.ev.analyze_loose(
            path, float(umbral or self.s.settings.section("detector")["confidence_threshold"]),
            int(self.s.policy.cfg["cuadros_reanalisis"]), self.s.engine if especies and self.s.engine.available else None)}

    def find_species(self, folder, texto, solo_confirmadas=False, mosaico=True, limite=20, desde=0):
        return buscar.find(self.s, folder, texto, solo_confirmadas, mosaico, limite, desde)

    def compare_campaigns(self, folder, otra):
        return stats.compare(self.s, folder, self.s.policy.folder(otra))


class OpRequest(BaseModel):
    carpeta: str = ""
    args: dict = {}


class HumanRequest(BaseModel):
    carpeta: str = ""
    persona: str = ""
    propuestas: list[str] = []
    motivo: str = ""
    aplicar: bool = False
    todo_el_video: bool = False          # la misma especie para todos los individuos del video
    con_alertas: bool = False            # la persona vio que hay propuestas con alerta y las aprueba igual
    modo: str = ""
    medio: str = "interfaz"
    fase: str = ""
    nombre_comun: str = ""
    nombre_cientifico: str = ""
    etiqueta: str = ""                   # al aprobar: la especie que eligio la persona en vez de la propuesta


def install(app, settings, *, jobs, stage3, engine, folders, review, species, eco, progress) -> AgentService:
    pol = Policy(settings)
    ev = Evidence(settings, review, jobs, stage3)
    svc = AgentService(settings=settings, policy=pol, ev=ev, jobs=jobs, stage3=stage3, engine=engine, folders=folders,
                       review=review, species=species, eco=eco, progress=progress)
    svc.props = Proposals(pol, ev, review, species, engine)
    svc.mosaics, svc.activity, svc.audit = Mosaics(svc), Activity(), Audit(svc)
    svc.orch = Orchestrator(svc)
    acciones.install(app, svc)
    svc.history = historia.Historia(settings, engine, lambda n: a.title or a.does if (a := acciones.ACTIONS.get(n)) else "Cambió algo en crAIX")

    def apply_many(folder: Path, ids: list[str] | None, actor: str) -> dict:
        if ids is None:
            ids = [p["id"] for p in AgentStore(folder).proposals().values() if p["estado"] == "aprobada"]
        done, failed, every = [], [], AgentStore(folder).proposals()
        busy = "el archivo de la campaña está ocupado por otro programa; intente de nuevo"
        for bulk, some in itertools.groupby(ids, lambda i: (every.get(i) or {}).get("tipo") in BULK):      # en su orden
            some = list(some)
            if bulk and len(some) > 1:
                try:
                    ok, bad = svc.props.apply_bulk(folder, some, actor)
                    done, failed = done + ok, failed + bad
                except (OSError, ReviewError) as exc:
                    failed += [{"id": i, "error": str(exc) if isinstance(exc, (ReviewError, FileNotFoundError)) else busy} for i in some]
            else:
                for pid in some:
                    one(folder, pid, actor, done, failed, busy)
        return {"aplicadas": done, "fallidas": failed}

    svc.apply_many = apply_many

    def one(folder: Path, pid: str, actor: str, done: list, failed: list, busy: str) -> None:
        for last in (False, True):                       # OneDrive o el antivirus pueden tener el archivo ocupado un momento
            try:
                done.append({"id": pid, "resultado": svc.props.apply(folder, pid, actor)["resultado"]})
                break
            except FileNotFoundError as exc:
                failed.append({"id": pid, "error": str(exc)})
                break
            except OSError:
                if last:
                    failed.append({"id": pid, "error": busy})
                else:
                    time.sleep(1)
            except ReviewError as exc:
                failed.append({"id": pid, "error": str(exc)})
                break

    svc.apply_many = apply_many
    app.state.agent = svc

    ops = AgentOps(svc)
    table = {n: f for n, f in inspect.getmembers(ops, inspect.ismethod) if not n.startswith("_")}
    router = APIRouter(prefix="/api/agent")

    def guard(request: Request) -> None:
        # Solo este equipo: evita que una pagina web apunte su dominio a 127.0.0.1 (DNS rebinding).
        if (request.url.hostname or "") not in LOCAL_HOSTS:
            raise HTTPException(403, "Solo se atiende desde este equipo.")

    def shape(res) -> dict:
        return res if isinstance(res, dict) and set(res) <= {"datos", "imagenes"} and "datos" in res else {"datos": res}

    def run(fn):
        try:
            return shape(fn())
        except (ReviewError, FileNotFoundError, ValueError, OSError, RuntimeError) as exc:
            raise HTTPException(400, str(exc))

    def operate(name: str, folder: str, args: dict) -> dict:
        """La misma operacion de /op/{name}, para el chat integrado (corre en este proceso)."""
        where = pol.folder(folder)
        if "agente" in args and (who := args["agente"] or {}).get("panel") and not who.get("modelo") and (chat := getattr(svc, "chat", None)):
            args = {**args, "agente": {**who, "modelo": chat.terminal.ai(), "identidad": "leida por crAIX del registro de Claude Code"}}
        if name in svc.activity.LOOK and pol.mode != "consulta":
            svc.mosaics.glance(where, args.get("id"))
        svc.activity.before(name, where, args)
        res = shape(table[name](where, **args))
        svc.activity.after(name, where, res)
        return res
    svc.operate = operate

    @router.get("/ping")
    def ping(request: Request):
        guard(request)
        return {"app": "craix", "version": __version__, "modo": pol.mode, "operaciones": sorted(table),
                "max_llamadas": pol.cfg["max_llamadas"], "max_imagenes": pol.cfg["max_imagenes"]}

    @router.post("/op/{name}")
    def op(name: str, req: OpRequest, request: Request):
        guard(request)
        fn = table.get(name)
        if fn is None:
            raise HTTPException(404, f"Operacion desconocida: {name}")
        try:
            inspect.signature(fn).bind(None, **req.args)
        except TypeError as exc:
            raise HTTPException(422, f"Argumentos no validos: {exc}")
        return run(lambda: operate(name, req.carpeta, req.args))

    # ------------------------------------------------------------------ solo personas
    @router.post("/persona/{action}")
    def human(action: str, req: HumanRequest, request: Request):
        guard(request)

        def do():
            if action == "autorizar":
                return {"carpeta": P.authorize(req.carpeta)}
            if action == "modo":
                return {"modo": pol.set_mode(req.modo)}
            if action == "estado":
                return {"modo": pol.mode, "carpetas": P.authorized_folders()}
            folder = pol.folder(req.carpeta)
            if action == "revision_completa":                     # gasto alto: solo la activa la persona, para esta campaña
                on = req.modo != "no"
                AgentStore(folder).update_table("permisos", {"revision_completa": now() if on else None})
                AgentStore(folder).log("revision_completa", req.persona.strip() or "persona", activa=on)
                return {"activa": on}
            if action == "afinar":                                # retira lo que no llego a especie; no valida nada
                return svc.mosaics.refine(folder, req.persona.strip() or "persona")
            if not req.persona.strip():
                raise AgentError("Escriba su nombre: queda como responsable de la validación.")
            if action == "ayudas":                                # con que ayudas mira la IA de cerca
                return svc.audit.use_aids(folder, req.modo, req.persona.strip())
            if action == "regla":                                 # apagar o encender una regla aprendida
                return svc.audit.switch(folder, req.motivo, req.modo != "no", req.persona.strip())
            if action == "aprobar":
                found = [svc.props.get(folder, i) for i in req.propuestas]
                if len(found) > 1 and not req.con_alertas and any(p["critica"] for p in found):
                    raise AgentError("Hay propuestas con alerta: confirme que también quiere aprobarlas.")
                if req.etiqueta:
                    svc.props.choose(folder, [p["id"] for p in found if p["estado"] == "pendiente"], req.etiqueta, req.persona)
                if req.todo_el_video:
                    extra = svc.props.whole_video(folder, req.propuestas)
                    req.propuestas = [*req.propuestas, *extra]
                    found += [svc.props.get(folder, i) for i in extra]
                # En bloque, lo que ya se resolvio mientras tanto se salta: una sola no puede frenar a las demas.
                fresh = [p["id"] for p in found if p["estado"] == "pendiente"] if len(found) > 1 else req.propuestas
                svc.props.approve(folder, fresh, req.persona, req.medio)
                ids = [p["id"] for p in found if p["id"] in fresh or p["estado"] == "aprobada"]
                out = apply_many(folder, ids, req.persona) if req.aplicar else {"aprobadas": fresh}
                if req.etiqueta and req.aplicar:
                    svc.props.settle(folder, [r["id"] for r in out["aplicadas"]])
                return out
            if action == "agregar_especie":
                t = svc.props.add_species(folder, req.nombre_comun, req.nombre_cientifico, req.etiqueta, req.persona)
                return {**t.as_dict(), "en_pais": True}
            if action == "aprobar_todo":
                return cards.approve_all(svc, folder, req.fase, req.persona, req.medio, apply_many)
            if action == "aplicar":
                return apply_many(folder, req.propuestas or None, req.persona)
            if action == "rechazar":
                out = svc.props.reject(folder, req.propuestas, req.persona, req.motivo, human=True)
                svc.mosaics.rejected(folder, out)
                return {"rechazadas": out}
            if action == "detalle":                               # rechaza y pide mirarla en varios momentos
                return svc.mosaics.deepen(folder, req.propuestas, req.persona, req.motivo)
            if action == "deshacer":
                done = [svc.props.undo(folder, i, req.persona) for i in req.propuestas]
                # La persona no esta de acuerdo con lo que la IA y crAIX vieron igual: que no se vuelva a aceptar solo.
                svc.mosaics.rejected(folder, [p["id"] for p in done if p["validacion"]["medio"] == "coincidencia"])
                return {"deshechas": [p["id"] for p in done]}
            raise HTTPException(404, "Acción desconocida")
        out = run(do)
        if action in ("aprobar", "aprobar_todo", "aplicar", "deshacer"):
            where = pol.folder(req.carpeta)
            if req.propuestas and action != "aprobar_todo":
                svc.activity.changed(where, req.propuestas, person=True)
            else:
                svc.activity.note("cambio", where, persona=True)
        return out

    @router.get("/archivo")
    def generated(carpeta: str, nombre: str, request: Request):
        guard(request)
        try:
            path = files.locate(pol.folder(carpeta), nombre)
        except (ReviewError, FileNotFoundError) as exc:
            raise HTTPException(404, str(exc))
        return FileResponse(path, filename=path.name)       # siempre como descarga: un .html no se ejecuta aqui

    @router.get("/archivo/ver")
    def preview(carpeta: str, nombre: str, request: Request):
        """El documento para leerlo dentro de crAIX, sin descargarlo ni abrir otro programa."""
        guard(request)
        try:
            path = files.locate(pol.folder(carpeta), nombre)
            if path.suffix.lower() == ".pdf":
                return FileResponse(path, media_type="application/pdf", content_disposition_type="inline", filename=path.name)
            return HTMLResponse(viewer.page(path), headers={"Content-Security-Policy": viewer.POLICY, "Cache-Control": "no-store"})
        except (ReviewError, FileNotFoundError) as exc:
            raise HTTPException(404, str(exc))

    @router.get("/pendientes")
    def pending(carpeta: str, request: Request):
        guard(request)
        try:
            return cards.pending(svc, pol.folder(carpeta))
        except (ReviewError, OSError) as exc:
            raise HTTPException(400, str(exc))

    @router.get("/siguiente")
    def next_step(carpeta: str, request: Request):
        guard(request)
        try:
            return cards.next_step(svc, pol.folder(carpeta))
        except (ReviewError, OSError) as exc:
            raise HTTPException(400, str(exc))

    @router.get("/especies")
    def species_for(carpeta: str, request: Request, q: str = "", cerca: str = ""):
        """Buscador de la tarjeta de una propuesta. Sin escribir nada: las del grupo que propuso la IA (`cerca`)."""
        guard(request)
        try:
            folder, tax, country = pol.folder(carpeta), engine.taxonomy(), engine.cfg.get("country", "COL")
            return svc.props.suggested(folder, cerca, q) + (
                tax.search(q, country, limit=25) if q.strip() else tax.relatives(cerca, country, svc.props._verified_uuids(folder)))
        except (ReviewError, OSError) as exc:
            raise HTTPException(400, str(exc))

    # ---- linea de tiempo: solo lectura
    @router.get("/trazabilidad")
    def timeline(carpeta: str, request: Request, persona: str = "", fase: str = "", camara: str = "", buscar: str = "", archivo: str = "",
                 desde: str = "", hasta: str = "", bloque: bool = False, deshecho: bool = False, hecho: str = "", pos: int = 0, limite: int = 40):
        guard(request)
        try:
            return svc.history.timeline(pol.folder(carpeta), max(1, min(limite, 200)), max(0, pos), persona=persona, fase=fase, camara=camara, buscar=buscar,
                                        archivo=archivo, desde=desde, hasta=hasta, bloque=bloque, deshecho=deshecho, hecho=hecho)
        except (ReviewError, OSError, ValueError) as exc:
            raise HTTPException(400, str(exc))

    @router.get("/trazabilidad/hecho")
    def timeline_event(carpeta: str, id: str, request: Request, camara: str = "", buscar: str = "", archivo: str = "", pos: int = 0, limite: int = 60):
        guard(request)
        try:
            return svc.history.detail(pol.folder(carpeta), id, max(1, min(limite, 200)), max(0, pos), camara, buscar, archivo)
        except (ReviewError, OSError, ValueError) as exc:
            raise HTTPException(400, str(exc))

    @router.get("/trazabilidad/mini")
    def timeline_thumb(carpeta: str, id: str, request: Request):
        guard(request)
        try:
            path = review.resolve(pol.folder(carpeta), id)
            jpg = historia.thumbnail(path) if path.suffix.lower() in MEDIA else None
        except (ReviewError, OSError, ValueError) as exc:
            raise HTTPException(404, str(exc))
        if jpg is None:
            raise HTTPException(404, "Sin imagen.")
        return Response(jpg, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})

    @router.get("/rechazados")
    def rejected(carpeta: str, request: Request):
        guard(request)
        try:
            return {"casos": cards.rejected(svc, pol.folder(carpeta))}
        except (ReviewError, OSError) as exc:
            raise HTTPException(400, str(exc))

    @router.get("/bandeja")
    def tray(carpeta: str, request: Request):
        guard(request)
        try:
            here = pol.folder(carpeta)
            out = cards.tray(svc, here)
            if not out["claras"] and not out["dudosas"]:                 # el agente pudo trabajar en otra campaña
                out["otras"] = cards.elsewhere(here)
                out["rechazados"] = len(cards.rejected(svc, here))
            return out
        except (ReviewError, OSError) as exc:
            raise HTTPException(400, str(exc))

    @router.get("/tarjeta")
    def one_card(carpeta: str, propuesta: str, request: Request):
        guard(request)
        try:
            folder = pol.folder(carpeta)
            return cards.card(svc, folder, svc.props.get(folder, propuesta))
        except (ReviewError, OSError) as exc:
            raise HTTPException(400, str(exc))

    @router.get("/ultima")
    def last(request: Request):
        guard(request)
        from ..api.folder_picker import load_last_folder
        return {"carpeta": load_last_folder()}

    @router.get("/evidencia")
    def evidence(carpeta: str, nombre: str, request: Request):
        guard(request)
        try:
            return FileResponse(AgentStore(pol.folder(carpeta)).evidence(nombre), media_type="image/jpeg")
        except (ReviewError, FileNotFoundError):
            raise HTTPException(404, "Evidencia no encontrada")

    app.include_router(router)

    @app.get("/agente", include_in_schema=False)
    def page():
        html = Path(__file__).resolve().parents[1] / "api" / "static" / "agente.html"
        return HTMLResponse(html.read_text(encoding="utf-8"), headers={"Cache-Control": "no-cache"})

    from ..chat.service import install as install_chat
    chat = install_chat(app, svc, LOCAL_HOSTS)
    from ..comportamiento.api import install as install_behavior
    install_behavior(app, svc, chat.guard)
    return svc

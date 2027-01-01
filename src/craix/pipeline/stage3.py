"""
Etapa 3: identificacion de especies con SpeciesNet.

Solo trabaja sobre camaras cuya revision (Etapa 2) esta completa: cada recorte que llega aqui ya fue
confirmado como animal por una persona. Para cada recorte de cada animal:
  * corre el clasificador una sola vez y guarda sus 5 mejores etiquetas con su probabilidad;
  * aplica el pais (geocerca) y el umbral para decidir la prediccion final y hasta que nivel llega.
Cambiar el pais o el umbral NO vuelve a correr el modelo: solo recalcula la prediccion con las 5
etiquetas guardadas (es instantaneo).

Todo queda dentro de video_detections.json, en cada animal:
  "identificacion": {"modelo": {...}, "revision": {...}}
asi cada prediccion sigue unida a su recorte, su video, su cuadro y su fecha.
"""

from __future__ import annotations

import datetime as dt
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..config import Settings
from ..logging_setup import get_logger
from ..species import vistas
from ..species.classifier import SpeciesClassifier
from ..species.taxonomy import Taxon, Taxonomy, combine, country_code, load_custom_species
from ..storage import detections_json, rutas
from ..storage.escritor import claim
from ..review.service import ReviewService

logger = get_logger(__name__)


def norm(path: str | Path) -> str:
    return detections_json._norm(path)


class SpeciesEngine:
    """Modelo y taxonomia cargados una sola vez (la taxonomia es liviana; el clasificador, no)."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.cfg = settings.section("species")
        self.model_dir = settings.species_model_dir
        self._taxonomy: Taxonomy | None = None
        self._classifier: SpeciesClassifier | None = None
        self._lock = threading.Lock()

    @property
    def available(self) -> bool:
        return (self.model_dir / "info.json").exists()

    def taxonomy(self) -> Taxonomy:
        with self._lock:
            if self._taxonomy is None:
                if not self.available:
                    raise FileNotFoundError(
                        f"No se encontro el modelo de SpeciesNet en {self.model_dir}. Copie ahi info.json, el "
                        "clasificador .pt, las etiquetas, la taxonomia y la geocerca.")
                self._taxonomy = Taxonomy(self.model_dir)
                from ..paths import resolve
                c = load_custom_species(self._taxonomy, resolve(self.cfg.get("custom_species", "config/especies_agregadas.csv")))
                if c:
                    logger.info(f"Especies agregadas a mano: {c}.")
            return self._taxonomy

    def classifier(self) -> SpeciesClassifier:
        tax = self.taxonomy()
        with self._lock:
            if self._classifier is None:
                self._classifier = SpeciesClassifier(self.model_dir, tax.info, bool(self.cfg.get("force_cpu")),
                                                     self.settings.raw.get("modelos_autorizados") or ())
            return self._classifier


def model_result(tax: Taxonomy, top5: dict, country: str, threshold: float) -> dict:
    """Prediccion final (con pais y umbral) a partir de las 5 etiquetas guardadas."""
    label, score, source = combine(tax, top5["clases"], top5["puntajes"], country, threshold)
    if source == "sin_identificar":
        score = None   # ninguna opcion paso el umbral: no hay puntaje que mostrar
    label = tax.taxon(label).label
    return {
        "etiqueta": label,
        "puntaje": None if score is None else round(float(score), 4),
        "fuente": source,
        "nivel": Taxon.parse(label).nivel if source != "sin_identificar" else "ninguno",
        "pais": country,
        "umbral": threshold,
    }


def other_method(rec: dict, ident: dict, views: int) -> bool:
    """¿El modelo lo identifico mirando otra cantidad de momentos que la elegida hoy, y nadie lo ha verificado? En fotos da igual."""
    top5 = (ident.get("modelo") or {}).get("top5")
    if not top5 or ident.get("revision") or rec.get("media_type", "video") != "video":
        return False
    if "protocolo" in top5:
        return top5["protocolo"].get("vistas_pedidas") != views
    return views > 0 and "vistas" not in top5             # antes de anotarlo: solo se sabe de las que miraban un unico recorte


class Stage3Job:
    """Estado observable de una corrida de la Etapa 3 (lo consulta la interfaz)."""

    def __init__(self, data_folder: Path, cameras: list[str], country: str, threshold: float, views: int = 5, redo: bool = False):
        self.data_folder, self.cameras, self.country, self.threshold = data_folder, cameras, country, threshold
        self.views, self.redo = views, redo
        self.status = "en_cola"          # en_cola | cargando_modelo | procesando | terminado | cancelado | error
        self.message = ""
        self.total = self.done = self.classified = self.errors = 0
        self.device = ""
        self.files: dict[str, str] = {}  # recorte -> su foto o video
        self.animals: dict[str, tuple[dict, dict]] = {}      # recorte -> (registro, animal), para buscarle mas vistas
        self.started_at = time.time()
        self.finished_at: float | None = None
        self.cancel = threading.Event()

    def to_dict(self) -> dict:
        return {"status": self.status, "message": self.message, "total": self.total, "done": self.done,
                "classified": self.classified, "errors": self.errors, "device": self.device,
                "country": self.country, "threshold": self.threshold, "vistas": self.views, "cameras": self.cameras,
                "data_folder": str(self.data_folder),
                "elapsed_s": round((self.finished_at or time.time()) - self.started_at, 1)}


class Stage3Runner:
    def __init__(self, settings: Settings, engine: SpeciesEngine):
        self.settings = settings
        self.engine = engine
        self.review = ReviewService(settings)
        self._job: Stage3Job | None = None
        self._thread: threading.Thread | None = None

    @property
    def views(self) -> int:
        """Momentos del video que se miran ademas del recorte. Es parte del metodo: no cambia segun el equipo."""
        return max(0, int(self.engine.cfg.get("vistas_por_animal", 5)))

    # ------------------------------------------------------------------ elegibilidad
    def cameras_status(self, data_folder: Path) -> list[dict]:
        """Por camara: archivos aun sin revisar, recortes listos y cuantos ya tienen especie."""
        items = self.review.list_items(data_folder)["items"]
        records, views = self._records(data_folder), self.views
        cams: dict[str, dict] = {}
        for it in items:
            c = cams.setdefault(it["camera"], {"camara": it["camera"], "pendientes_revision": 0,
                                               "con_animales": 0, "recortes": 0, "identificados": 0,
                                               "especie_revisada": 0, "otro_metodo": 0})
            if it["status"] == "pendiente":
                c["pendientes_revision"] += 1
            if it["category"] == "con_animales":
                c["con_animales"] += 1
        here = rutas.Present()
        for rec in records:
            cam = Path(rec.get("video_filepath", "")).parent.parent.name
            if cam not in cams:
                continue
            for a in ReviewService.animals_of(rec):
                if a.get("roi_filepath") and here(a["roi_filepath"]):
                    cams[cam]["recortes"] += 1
                    ident = a.get("identificacion") or {}
                    cams[cam]["identificados"] += bool((ident.get("modelo") or {}).get("top5"))
                    cams[cam]["especie_revisada"] += bool(ident.get("revision"))
                    cams[cam]["otro_metodo"] += other_method(rec, ident, views)
        for c in cams.values():
            c["lista"] = c["pendientes_revision"] == 0 and c["recortes"] > 0
        return sorted(cams.values(), key=lambda c: c["camara"])

    def _records(self, data_folder: Path) -> list[dict]:
        try:
            return detections_json.load(data_folder / self.settings.output["detections_json"])
        except Exception:
            return []

    # ------------------------------------------------------------------ trabajo
    @property
    def current(self) -> Stage3Job | None:
        return self._job

    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self, data_folder: Path, cameras: list[str], country: str, threshold: float, redo: bool = False) -> Stage3Job:
        """`redo`: repite tambien lo que se identifico con otro metodo y nadie ha verificado."""
        if self.is_running():
            raise RuntimeError("Ya hay una identificacion de especies en curso.")
        country = country_code(country)
        status = self.cameras_status(data_folder)
        ready = {c["camara"] for c in status if c["lista"]}
        # Solo camaras con recortes nuevos: las ya identificadas no se vuelven a procesar (sus verificaciones
        # y correcciones no se tocan).
        pending = {c["camara"] for c in status if c["lista"] and (c["recortes"] > c["identificados"] or redo and c["otro_metodo"])}
        chosen = [c for c in (cameras or sorted(pending)) if c in pending]
        if not chosen:
            if any(c in ready for c in (cameras or ready)):
                raise ValueError("Esas cámaras ya están identificadas: no hay recortes nuevos para SpeciesNet.")
            raise ValueError("Ninguna de las camaras elegidas tiene la revision completa con recortes de animales.")
        claim(data_folder)
        threshold = min(max(float(threshold), 0.05), 0.99)
        job = self._job = Stage3Job(data_folder, chosen, country, threshold, self.views, redo)
        self._thread = threading.Thread(target=self._run, args=(job,), name="craix-etapa3", daemon=True)
        self._thread.start()
        return job

    def cancel(self) -> bool:
        if self.is_running() and self._job:
            self._job.cancel.set()
            return True
        return False

    def _crops(self, job: Stage3Job) -> list[str]:
        """Recortes de las camaras elegidas que aun no pasaron por el modelo."""
        todo = []
        for rec in self._records(job.data_folder):
            if Path(rec.get("video_filepath", "")).parent.parent.name not in job.cameras:
                continue
            for a in ReviewService.animals_of(rec):
                p = a.get("roi_filepath")
                ident = a.get("identificacion") or {}
                if p and Path(p).exists() and (not (ident.get("modelo") or {}).get("top5") or job.redo and other_method(rec, ident, job.views)):
                    todo.append(p)
                    job.files[norm(p)] = rec["video_filepath"]
                    job.animals[norm(p)] = (rec, a)
        return todo

    def _run(self, job: Stage3Job) -> None:
        json_path = job.data_folder / self.settings.output["detections_json"]
        try:
            tax = self.engine.taxonomy()
            todo = self._crops(job)
            job.total = len(todo)
            if todo:
                from ..lector import parecidos
                parecidos.release()
                job.status, job.message = "cargando_modelo", "Cargando SpeciesNet..."
                clf = self.engine.classifier()
                job.device = clf.device_name
                job.status, job.message = "procesando", ""
                batch_size = int(self.engine.cfg.get("batch_size", 16))
                for i in range(0, len(todo), batch_size):
                    if job.cancel.is_set():
                        break
                    paths = todo[i:i + batch_size]
                    arrays = [(p, SpeciesClassifier.preprocess(Path(p))) for p in paths]
                    ok = [(p, a) for p, a in arrays if a is not None]
                    job.errors += len(arrays) - len(ok)
                    results, vectors = self._classify(clf, job, ok) if ok else ([], None)
                    stamp = dt.datetime.now().isoformat(timespec="seconds")
                    found = {norm(p): {**r, "version_modelo": tax.version, "fecha": stamp,
                                         "protocolo": {"nombre": "promedio-v1", "vistas_pedidas": job.views, "precision": "FP32"}} for (p, _), r in zip(ok, results)}
                    self._store_top5(json_path, found, {job.files[k] for k in found})
                    self._remember(job.data_folder, [p for p, _ in ok], vectors, tax.version)
                    job.done += len(paths)
                    job.classified += len(found)
            # Pais y umbral se aplican a todo lo de las camaras elegidas (tambien a lo clasificado antes).
            self.apply(job.data_folder, job.cameras, job.country, job.threshold)
            if todo and not job.cancel.is_set():
                self._complete(job)
            job.status = "cancelado" if job.cancel.is_set() else "terminado"
            logger.info(f"Etapa 3: {job.classified} recortes clasificados con SpeciesNet "
                        f"(pais {job.country}, umbral {job.threshold:.2f}).")
        except Exception as exc:
            job.status, job.message = "error", str(exc)
            logger.exception(f"Error en la Etapa 3: {exc}")
        finally:
            job.finished_at = time.time()
            if job.total:
                from ..analytics import human_time
                human_time.record_run(job.data_folder, "Etapa 3 · SpeciesNet", job.started_at, job.finished_at,
                                      job.done, list(job.cameras), job.status, getattr(job, "device", "") or "")

    def _classify(self, clf, job: Stage3Job, ok: list[tuple[str, object]]) -> tuple[list[dict], object]:
        """Top 5 y embedding de cada recorte. Con SpeciesNet se promedian varias vistas del mismo animal (species/vistas.py)."""
        views = getattr(clf, "predict_views", None)
        if views is None:                                # otro clasificador: solo el recorte
            return [{"clases": c, "puntajes": s} for c, s in clf.predict([a for _, a in ok])], None
        n = job.views
        groups = {norm(p): [a] for p, a in ok}
        if n > 0:
            by: dict[str, dict[str, dict]] = {}
            for k in groups:
                rec, animal = job.animals[k]
                by.setdefault(rec["video_filepath"], {})[k] = animal
            video = {job.animals[k][0]["video_filepath"]: job.animals[k][0].get("media_type", "video") == "video" for k in groups}

            def look(media: str) -> dict:
                return {k: [clf.prepare(c[:, :, ::-1].copy()) for c in shots] for k, shots in vistas.crops(Path(media), video[media], by[media], n).items()}
            with ThreadPoolExecutor(4) as pool:
                for some in pool.map(look, by):
                    for k, arrays in some.items():
                        groups[k] += arrays
        return views(list(groups.values()), int(self.engine.cfg.get("batch_size", 16)))

    @staticmethod
    def _remember(folder: Path, paths: list[str], vectors, version: str) -> None:
        """Guarda los embeddings para el lector local. Si no se puede, la identificacion sigue igual."""
        if vectors is None:
            return
        try:
            from ..lector import memoria
            memoria.add_vectors(folder, paths, vectors, version)
        except Exception:                                # noqa: BLE001
            logger.exception("Lector: no se guardaron los embeddings")

    def _complete(self, job: Stage3Job) -> None:
        """Con el modelo ya cargado, los embeddings que falten de lo clasificado antes en esta campaña."""
        try:
            from ..lector.__main__ import fill
            from ..lector import memoria
            records = self._records(job.data_folder)
            fill(self.engine, job.data_folder, records, job.cancel.is_set)
            memoria.sync(job.data_folder, records)
        except Exception:                                # noqa: BLE001
            logger.exception("Lector: no se completaron los embeddings")

    @staticmethod
    def _store_top5(json_path: Path, found: dict[str, dict], files=()) -> None:
        def fn(records):
            for rec in records:
                for a in ReviewService.animals_of(rec):
                    top5 = found.get(norm(a.get("roi_filepath", "")))
                    ident = a.setdefault("identificacion", {}) if top5 else {}
                    if top5 and not (ident.get("revision") and (ident.get("modelo") or {}).get("top5")):      # la verificaron mientras se repetia: se respeta
                        ident["modelo"] = {"top5": top5}
                # el recorte principal (roi_detection) es una copia del animal 1: se mantiene igual
                if rec.get("animales") and rec.get("roi_detection"):
                    first = rec["animales"][0]
                    if norm(first.get("roi_filepath", "")) == norm(rec["roi_detection"].get("roi_filepath", "")):
                        rec["roi_detection"]["identificacion"] = first.get("identificacion")
        detections_json.update(json_path, fn, files=files)

    def apply(self, data_folder: Path, cameras: list[str] | None, country: str, threshold: float) -> int:
        """Recalcula la prediccion final con otro pais/umbral sin volver a correr el modelo."""
        return self._recalculate(data_folder, cameras, lambda model: (country_code(country), threshold))

    def repair(self, data_folder: Path) -> int:
        """Predicciones hechas con un pais que la geocerca no entiende («COLOMBIA»): todas quedaban como «animal». Se recalculan
        las que no ha verificado nadie; el modelo no vuelve a correr."""
        def fix(model):
            try:
                good = country_code(model.get("pais"))
            except ValueError:
                good = self.engine.cfg.get("country", "COL")
            return (good, model.get("umbral") or self.engine.cfg.get("threshold", 0.5)) if good != model.get("pais") else None
        json_path = data_folder / self.settings.output["detections_json"]
        wrong = any(m.get("top5") and not i.get("revision") and fix(m) for r in detections_json.load(json_path) for a in ReviewService.animals_of(r)
                    for i in [a.get("identificacion") or {}] for m in [i.get("modelo") or {}])
        return self._recalculate(data_folder, None, fix) if wrong and not self.is_running() else 0

    def _recalculate(self, data_folder: Path, cameras: list[str] | None, choose) -> int:
        tax = self.engine.taxonomy()
        json_path = data_folder / self.settings.output["detections_json"]
        changed = [0]

        def fn(records):
            for rec in records:
                if cameras and Path(rec.get("video_filepath", "")).parent.parent.name not in cameras:
                    continue
                for a in ReviewService.animals_of(rec):
                    ident = a.get("identificacion") or {}
                    if ident.get("revision"):
                        continue        # ya verificado por una persona: se conserva lo que el modelo dijo entonces
                    model = ident.get("modelo") or {}
                    if model.get("top5") and (how := choose(model)):
                        model.update(model_result(tax, model["top5"], *how))
                        changed[0] += 1
                if rec.get("animales") and rec.get("roi_detection"):
                    rec["roi_detection"]["identificacion"] = rec["animales"][0].get("identificacion")
        detections_json.update(json_path, fn)
        return changed[0]

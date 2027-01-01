"""
Revision humana (human in the loop) de la Etapa 1.

La persona revisa lo que crAIX dejo en detected_* (con animales) y no_animals_* (sin animales) y:
  * Aprueba: el archivo queda donde esta; solo se registra la decision.
  * Mueve (rectifica): el archivo pasa a la carpeta contraria y se mantiene coherente la Etapa 2:
      - con animales -> sin animales: se quita su registro de video_detections.json y su recorte
        pasa a ROI_descartados (SpeciesNet ya no lo clasifica).
      - sin animales -> con animales: el cuadro elegido por la persona (o la imagen completa) se guarda
        como recorte en ROI_animal_images y se agrega su registro a video_detections.json.
Cada decision queda en revision_humana.csv (ver trace.py).
"""

from __future__ import annotations

import base64
import binascii
import functools
import json
import os
import shutil
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

import cv2
import numpy as np

from ..config import Settings
from ..logging_setup import get_logger
from ..storage import detections_json, rutas
from ..storage.escritor import claim
from ..storage.metadata import capture_timestamp
from ..storage.roi import read_image, save_roi
from .trace import ReviewEntry, ReviewLog

logger = get_logger(__name__)

WITH, WITHOUT = "con_animales", "sin_animales"
# decision registrada -> estado que ve la persona ("reabierto" vuelve a dejar el archivo pendiente)
STATUS_OF = {"aprobado": "aprobado", "corregido": "corregido", "reabierto": "pendiente"}
VIDEO_EXT = {".mp4", ".mov", ".avi"}
IMAGE_EXT = {".jpg", ".jpeg", ".png"}


class ReviewError(Exception):
    pass


_turn = threading.RLock()


def one_at_a_time(fn):
    """Una decision de la persona (o del agente) termina antes de empezar la siguiente: lo que se comprueba sigue siendo cierto al guardar.
    Lo que impediria terminarla se mira antes de mover o cambiar nada."""
    @functools.wraps(fn)
    def run(self, data_folder, *a, **k):
        claim(data_folder)
        with _turn:
            trace = self.trace_file(data_folder)
            try:
                if trace.exists():
                    open(trace, "r+b").close()
            except OSError as exc:
                raise ReviewError(f"No se puede anotar la decisión: «{trace.name}» está abierto en otro programa (¿Excel?). Ciérrelo y vuelva a "
                                  "intentarlo; no se cambió nada.") from exc
            return fn(self, data_folder, *a, **k)
    return run


@contextmanager
def moving():
    """Mueve recortes mientras se guarda su registro (el mismo disco: es instantaneo). Si el registro no se guarda vuelven a su sitio.
    move(None, archivo) anota uno recien creado, para borrarlo en ese caso."""
    done: list[tuple[Path | None, Path]] = []

    def move(src: Path | None, dest: Path) -> None:
        if src is not None:
            src.replace(dest)
        done.append((src, dest))
    try:
        yield move
    except BaseException:
        for src, dest in reversed(done):
            try:
                dest.unlink(missing_ok=True) if src is None else dest.replace(src)
            except OSError as exc:                       # que uno no vuelva no deja a los demas sin volver
                logger.error(f"No se pudo devolver {dest} a su sitio: {exc}")
        raise


def move_media(src: Path, dest: Path, wait: float = 4.0) -> None:
    """Mueve una foto o video. Si se esta reproduciendo, Windows no deja moverlo: se espera un momento y, si sigue ocupado, no se toca nada
    (shutil.move lo copiaria y quedaria repetido en las dos carpetas)."""
    end = time.monotonic() + wait
    while True:
        try:
            os.rename(src, dest)
            return
        except PermissionError:
            if time.monotonic() >= end:
                raise ReviewError(f"{Path(src).name} está abierto en otro programa. Ciérrelo e intente de nuevo.")
            time.sleep(0.1)
        except OSError:
            shutil.move(str(src), str(dest))
            return


class ReviewService:
    def __init__(self, settings: Settings):
        self.settings = settings
        o = settings.output
        # carpeta de salida -> (tipo, clasificacion del modelo)
        self.category_dirs = {
            o["detected_videos"]: ("video", WITH),
            o["no_animals_videos"]: ("video", WITHOUT),
            o["detected_images"]: ("imagen", WITH),
            o["no_animals_images"]: ("imagen", WITHOUT),
        }
        # al pasar un archivo a «sin animales» va a la carpeta de vacíos (no a la de personas)
        self.dir_for = {(kind, cat): name for name, (kind, cat) in self.category_dirs.items()}
        # personas sin animal: se revisan como «sin animales» (se pueden pasar a con animales si hay fauna)
        self.people_dirs = {o.get("people_videos", "people_videos"), o.get("people_images", "people_images")}
        self.category_dirs[o.get("people_videos", "people_videos")] = ("video", WITHOUT)
        self.category_dirs[o.get("people_images", "people_images")] = ("imagen", WITHOUT)

    # ------------------------------------------------------------------ rutas
    def trace_file(self, data_folder: Path) -> Path:
        return Path(data_folder) / self.settings.output["review_log"]

    def _log(self, data_folder: Path) -> ReviewLog:
        return ReviewLog(self.trace_file(data_folder))

    def _json_path(self, data_folder: Path) -> Path:
        return data_folder / self.settings.output["detections_json"]

    def resolve(self, data_folder: Path, item_id: str) -> Path:
        """Convierte el id (ruta relativa) en ruta real, sin permitir salir de la carpeta madre."""
        root = data_folder.resolve()
        path = (root / item_id).resolve()
        if root not in path.parents or not path.is_file():
            raise ReviewError("El archivo no existe o esta fuera de la carpeta madre.")
        return path

    @staticmethod
    def _rel(data_folder: Path, path: Path) -> str:
        out = rutas.rel(data_folder, path)
        if out is None:
            raise ValueError(f"{path} no está en {data_folder}")
        return out

    @staticmethod
    def _unique(dest: Path) -> Path:
        if not dest.exists():
            return dest
        i = 1
        while (candidate := dest.with_name(f"{dest.stem}_dup{i}{dest.suffix}")).exists():
            i += 1
        return candidate

    # ------------------------------------------------------------------ listado
    @rutas.shared
    def list_items(self, data_folder: Path) -> dict:
        if not data_folder.is_dir():
            raise ReviewError(f"La carpeta no existe: {data_folder}")
        records = {detections_json._norm(r.get("video_filepath", "")): r
                   for r in self._safe_json(data_folder)}
        latest = self._log(data_folder).latest_by_file()
        here = rutas.Present()
        items: list[dict] = []
        skip = self.settings.output_dir_names

        for cam in sorted(p for p in data_folder.iterdir() if p.is_dir()):
            if cam.name in skip or cam.name.startswith((".", "_")):
                continue
            for dir_name, (kind, category) in self.category_dirs.items():
                folder = cam / dir_name
                if not folder.is_dir():
                    continue
                exts = VIDEO_EXT if kind == "video" else IMAGE_EXT
                for f in sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in exts):
                    rec = records.get(detections_json._norm(f))
                    roi = (rec or {}).get("roi_detection") or {}
                    count = (rec or {}).get("conteo") or {}
                    roi_path = Path(roi["roi_filepath"]) if roi.get("roi_filepath") else None
                    last = latest.get((cam.name, f.name))
                    items.append({
                        "id": self._rel(data_folder, f),
                        "camera": cam.name,
                        "name": f.name,
                        "kind": kind,
                        "category": category,
                        "persona": dir_name in self.people_dirs,
                        "status": STATUS_OF.get((last or {}).get("decision"), "pendiente"),
                        "last_decision": (last or {}).get("decision"),
                        "reviewer": (last or {}).get("revisor"),
                        "reviewed_at": (last or {}).get("fecha_hora"),
                        "comment": (last or {}).get("comentario"),
                        "roi": rutas.rel(data_folder, roi_path) if roi_path and here(roi_path) else None,
                        "confidence": roi.get("megadetector_confidence"),
                        "frame_number": roi.get("frame_number"),
                        "timestamp": roi.get("timestamp"),
                        "roi_source": roi.get("origen", "crAIX" if roi else None),
                        "animals": self._animal_list(data_folder, rec, here),
                        "removed_animals": self._removed_list(data_folder, rec, here),
                        "count_model": count.get("individuos_modelo"),
                        "count_final": count.get("individuos_revisado"),
                        "count_frame": count.get("frame_max_simultaneo"),
                        "fps": count.get("fps"),
                    })

        summary = {"total": len(items),
                   "pendiente": sum(i["status"] == "pendiente" for i in items),
                   "aprobado": sum(i["status"] == "aprobado" for i in items),
                   "corregido": sum(i["status"] == "corregido" for i in items),
                   WITH: sum(i["category"] == WITH for i in items),
                   WITHOUT: sum(i["category"] == WITHOUT for i in items)}
        log_path = self._log(data_folder).path
        return {"items": items, "summary": summary,
                "review_log": str(log_path) if log_path.exists() else None}

    def _animal_list(self, data_folder: Path, rec: dict | None, here=None) -> list[dict]:
        """Recortes de cada animal del archivo (a1, a2, ...) para mostrarlos en la revision."""
        out, here = [], here or rutas.Present()
        for a in self.animals_of(rec):
            p = Path(a.get("roi_filepath") or "")
            if p.name and here(p) and (crop := rutas.rel(data_folder, p)):
                out.append({"id": a.get("animal_id", len(out) + 1), "roi": crop,
                            "confidence": a.get("megadetector_confidence"),
                            "frame_number": a.get("frame_number"), "bbox": a.get("megadetector_bbox")})
        return out

    def _removed_list(self, data_folder: Path, rec: dict | None, here=None) -> list[dict]:
        """Individuos que se quitaron por repetidos (se pueden restaurar desde Revisar o Especies)."""
        out, here = [], here or rutas.Present()
        for a in (rec or {}).get("animales_eliminados") or []:
            p = Path(a.get("roi_filepath") or "")
            if p.name and here(p) and (crop := rutas.rel(data_folder, p)):
                out.append({"id": a.get("animal_id"), "roi": crop,
                            "by": ((a.get("eliminado") or {}).get("revisor") or "")})
        return out

    def tracks(self, data_folder: Path, item_id: str) -> dict:
        """Trayectoria de cada animal de un archivo (para dibujar sus recuadros en Revisar). Se pide aparte
        para no cargar la lista de archivos con todas las trayectorias."""
        f = (data_folder / item_id).resolve()
        if data_folder.resolve() not in f.parents:
            raise ReviewError("Archivo fuera de la carpeta.")
        rec = {detections_json._norm(r.get("video_filepath", "")): r for r in self._safe_json(data_folder)}.get(
            detections_json._norm(f))
        gap_s = float(self.settings.section("video").get("track_max_gap_seconds", 1.5))
        fps = ((rec or {}).get("conteo") or {}).get("fps")
        return {"fps": fps, "max_gap_frames": round(gap_s * fps) if fps else None,
                "animals": [{"id": a.get("animal_id", k + 1), "bbox": a.get("megadetector_bbox"),
                             "frame_number": a.get("frame_number"), "trajectory": a.get("trayectoria") or []}
                            for k, a in enumerate(self.animals_of(rec))]}

    @staticmethod
    def animals_of(rec: dict | None) -> list[dict]:
        """Lista de animales de un registro; los registros antiguos solo tienen roi_detection."""
        if not rec:
            return []
        if rec.get("animales"):
            return rec["animales"]
        return [rec["roi_detection"]] if rec.get("roi_detection") else []

    def _safe_json(self, data_folder: Path) -> list[dict]:
        try:
            return detections_json.load(self._json_path(data_folder))
        except Exception as exc:
            logger.warning(f"No se pudo leer {self.settings.output['detections_json']}: {exc}")
            return []

    # ------------------------------------------------------------------ decisiones
    @one_at_a_time
    def decide(self, data_folder: Path, item_id: str, action: str, reviewer: str,
               comment: str = "", video_second: float | None = None,
               bbox: list[float] | None = None, crop_jpeg: str | None = None,
               count: int | None = None, crops: list[dict] | None = None) -> dict:
        """
        bbox: recuadro dibujado por la persona [x, y, ancho, alto] relativo (0-1), como MegaDetector.
        crop_jpeg: el recorte tomado en el navegador del mismo cuadro que la persona estaba viendo (base64).
        count: individuos que la persona confirma (solo para archivos que quedan "con animales").
        crops: varios recuadros (uno por animal) [{bbox, crop_jpeg}]; si se envia, reemplaza bbox/crop_jpeg.
        """
        reviewer = (reviewer or "").strip()
        if not reviewer:
            raise ReviewError("Escriba su nombre para registrar la revision.")
        if action not in ("aprobar", "mover", "reabrir"):
            raise ReviewError("Accion no valida.")

        path = self.resolve(data_folder, item_id)
        if path.parent.name not in self.category_dirs:
            raise ReviewError("El archivo no esta en una carpeta de resultados de crAIX.")
        kind, category = self.category_dirs[path.parent.name]
        camera = path.parent.parent

        if crops:
            if len(crops) > 100:
                raise ReviewError("Demasiados recuadros.")
            marks = [(self._valid_bbox(c.get("bbox")),
                      self._decode_crop(c["crop_jpeg"]) if c.get("crop_jpeg") else None) for c in crops]
        else:
            marks = [(self._valid_bbox(bbox), self._decode_crop(crop_jpeg) if crop_jpeg else None)]
        bbox = marks[0][0]
        count = self._valid_count(count)
        new_path, roi_text, second_text = path, "", ""
        count_model, count_final = "", ""
        if action == "aprobar":
            decision, final = "aprobado", category
            roi_text = self._current_roi(data_folder, path)
            if category == WITH:
                count_model, count_final = self._set_count(data_folder, path, count, reviewer)
        elif action == "reabrir":
            # Deshace la aprobacion: vuelve a "pendiente" sin mover nada (queda registrado).
            decision, final = "reabierto", category
            roi_text = self._current_roi(data_folder, path)
        else:
            decision = "corregido"
            final = WITHOUT if category == WITH else WITH
            dest_dir = camera / self.dir_for[(kind, final)]
            dest_dir.mkdir(parents=True, exist_ok=True)
            new_path = self._unique(dest_dir / path.name)
            move_media(path, new_path)
            try:
                if final == WITHOUT:
                    roi_text = self._discard_record(data_folder, path, camera)
                else:
                    roi_text, second = self._add_record(data_folder, path, new_path, camera, kind,
                                                        video_second, reviewer, marks, count or len(marks))
                    second_text = f"{second:.2f}" if second is not None else ""
                    count_final = str(count or len(marks))
            except Exception:
                move_media(new_path, path)  # deshace el movimiento si falla el registro
                raise

        self._log(data_folder).append(ReviewEntry.now(
            revisor=reviewer, camara=camera.name, archivo=new_path.name, tipo=kind,
            clasificacion_modelo=category, decision=decision, clasificacion_final=final,
            ruta_anterior=str(path), ruta_nueva=str(new_path), recorte_roi=roi_text,
            segundo_video=second_text, comentario=(comment or "").strip(),
            recuadro_roi=" | ".join("cuadro_completo" if b is None else ",".join(f"{v:.4f}" for v in b)
                                   for b, _ in marks) if (action == "mover" and final == WITH) else "",
            conteo_modelo=count_model, conteo_final=count_final,
        ))
        logger.info(f"Revision [{reviewer}] {camera.name}/{path.name}: {decision} -> {final}"
                    + (f" ({count_final} individuo(s))" if count_final else ""))
        return {"id": self._rel(data_folder, new_path), "status": decision, "category": final}

    @one_at_a_time
    def add_animals(self, data_folder: Path, item_id: str, reviewer: str, crops: list[dict],
                    video_second: float | None = None, count: int | None = None) -> dict:
        """
        Individuos que MegaDetector no vio (conteo de menos): la persona dibuja un recuadro por cada uno en el
        cuadro donde se ven y quedan como a2, a3... del mismo archivo, con su recorte para la Etapa 2.
        No aprueba el archivo; el conteo revisado sube al menos al número de individuos señalados.
        Se deshace con la ✕ del recorte (queda en «individuos quitados»).
        """
        reviewer = (reviewer or "").strip()
        if not reviewer:
            raise ReviewError("Escriba su nombre para registrar la revision.")
        if not crops:
            raise ReviewError("Dibuje un recuadro alrededor de cada individuo que falta.")
        if len(crops) > 100:
            raise ReviewError("Demasiados recuadros.")
        path = self.resolve(data_folder, item_id)
        if self.category_dirs.get(path.parent.name, (None, None))[1] != WITH:
            raise ReviewError("Solo se agregan individuos a un archivo con animales.")
        kind = self.category_dirs[path.parent.name][0]
        camera = path.parent.parent
        marks = []
        for c in crops:
            bbox = self._valid_bbox(c.get("bbox"))
            if bbox is None or not c.get("crop_jpeg"):
                raise ReviewError("Cada individuo necesita su recuadro.")
            marks.append((bbox, self._decode_crop(c["crop_jpeg"])))
        rec0 = {detections_json._norm(r.get("video_filepath", "")): r for r in self._safe_json(data_folder)}.get(
            detections_json._norm(path))
        if not rec0:
            raise ReviewError("El archivo no tiene registro de detección.")
        frame_number = 0
        if kind == "video" and video_second is not None:
            fps = (rec0.get("conteo") or {}).get("fps")
            if not fps:
                cap = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG)
                try:
                    fps = cap.get(cv2.CAP_PROP_FPS) or 30
                finally:
                    cap.release()
            frame_number = int(round(max(0.0, float(video_second)) * float(fps))) + 1   # como lo cuenta el visor
        base = rec0.get("roi_detection") or {}
        roi_dir = camera / self.settings.output["roi_images"]
        used = [a.get("animal_id", 1) for a in self.animals_of(rec0) + (rec0.get("animales_eliminados") or [])]
        next_id = max(used or [0]) + 1
        stamp = base.get("timestamp") or ""
        tag_ts = stamp.replace("-", "").replace(":", "").replace("T", "_")[:15] or "sin_fecha"
        new, saved = [], []
        try:
            for k, (bbox, crop) in enumerate(marks):
                aid = next_id + k
                roi_path = save_roi(crop, roi_dir, f"{path.stem}_f{frame_number}_revision_a{aid}_{tag_ts}.jpg")
                if roi_path is None:
                    raise ReviewError("No se pudo guardar el recorte.")
                saved.append(roi_path)
                new.append({"root_folder": camera.name, "roi_filepath": str(roi_path),
                            "original_media_path": base.get("original_media_path") or str(path),
                            "timestamp": base.get("timestamp"), "timestamp_source": base.get("timestamp_source"),
                            "frame_number": frame_number, "megadetector_confidence": None,
                            "megadetector_bbox": bbox, "origen": "revision_humana", "recorte": "seleccion_manual",
                            "motivo": "individuo_no_detectado", "revisor": reviewer, "animal_id": aid})

            def fn(records):
                idx = detections_json.find(records, path)
                if idx is None:
                    raise ReviewError("El archivo no tiene registro de detección.")
                rec = records[idx]
                if not rec.get("animales"):
                    rec["animales"] = [dict(rec["roi_detection"])] if rec.get("roi_detection") else []
                rec["animales"].extend(new)
                c = rec.setdefault("conteo", {})
                shown = c.get("individuos_revisado") or c.get("individuos_modelo") or 0
                final = max(int(count or 0), shown, len(rec["animales"]))
                c["individuos_revisado"], c["revisor"] = final, reviewer
                return final
            final = detections_json.update(self._json_path(data_folder), fn)
        except Exception:
            for p in saved:          # sin registro a medias
                p.unlink(missing_ok=True)
            raise
        logger.info(f"Revision [{reviewer}] {camera.name}/{path.name}: {len(new)} individuo(s) agregado(s) "
                    f"a mano (no detectados); conteo {final}")
        return {"added": [a["animal_id"] for a in new], "count": final, "camera": camera.name, "name": path.name,
                "rois": [Path(a["roi_filepath"]).name for a in new]}

    @one_at_a_time
    def approve_many(self, data_folder: Path, ids: list[str], reviewer: str, comment: str = "") -> dict:
        """Aprueba de una vez los archivos indicados que sigan pendientes (los demas se respetan)."""
        reviewer = (reviewer or "").strip()
        if not reviewer:
            raise ReviewError("Escriba su nombre para registrar la revision.")
        latest = self._log(data_folder).latest_by_file()
        records = {detections_json._norm(r.get("video_filepath", "")): r for r in self._safe_json(data_folder)}
        entries, skipped = [], 0
        batch = uuid.uuid4().hex[:8]
        for item_id in ids:
            try:
                path = self.resolve(data_folder, item_id)
            except ReviewError:
                skipped += 1
                continue
            if path.parent.name not in self.category_dirs:
                skipped += 1
                continue
            camera = path.parent.parent
            if STATUS_OF.get((latest.get((camera.name, path.name)) or {}).get("decision"), "pendiente") != "pendiente":
                skipped += 1          # ya tenia una decision: no se pisa
                continue
            kind, category = self.category_dirs[path.parent.name]
            rec = records.get(detections_json._norm(path)) or {}
            roi = (rec.get("roi_detection") or {}).get("roi_filepath", "")
            model_count = (rec.get("conteo") or {}).get("individuos_modelo")
            entries.append(ReviewEntry.now(
                conteo_modelo="" if model_count is None else str(model_count),
                conteo_final="" if model_count is None else str(model_count),
                revisor=reviewer, camara=camera.name, archivo=path.name, tipo=kind,
                clasificacion_modelo=category, decision="aprobado", clasificacion_final=category,
                ruta_anterior=str(path), ruta_nueva=str(path), recorte_roi=roi, segundo_video="",
                comentario=(comment or "aprobacion en bloque").strip(), lote=batch,
            ))
        self._log(data_folder).append_many(entries)
        counted = {detections_json._norm(e.ruta_nueva) for e in entries if e.conteo_final}
        if counted:
            def fn(records):
                for r in records:
                    if detections_json._norm(r.get("video_filepath", "")) in counted:
                        c = r.setdefault("conteo", {})
                        if c.get("individuos_revisado") is None and c.get("individuos_modelo") is not None:
                            c["individuos_revisado"] = c["individuos_modelo"]
                            c["revisor"] = reviewer
            detections_json.update(self._json_path(data_folder), fn)
        logger.info(f"Revision [{reviewer}]: {len(entries)} archivos aprobados en bloque ({skipped} omitidos).")
        return {"approved": len(entries), "skipped": skipped}

    # ------------------------------------------------------------------ deshacer
    @staticmethod
    def _describe(row: dict) -> str:
        if row.get("decision") == "corregido":
            final = "con animales" if row.get("clasificacion_final") == WITH else "sin animales"
            return f"{row['archivo']} pasó a {final}"
        if row.get("decision") == "reabierto":
            return f"{row['archivo']} reabierto"
        return f"{row['archivo']} aprobado"

    def discard(self, data_folder: Path, item_id: str, reviewer: str, comment: str = "") -> dict:
        """Saca de especies un video o foto sin animales: es la misma correccion de «Revisar», asi que el archivo no se borra."""
        if self.category_dirs.get(self.resolve(data_folder, item_id).parent.name, ("", ""))[1] != WITH:
            raise ReviewError("Ese archivo ya no está entre los que tienen animales.")
        return self.decide(data_folder, item_id, "mover", reviewer, comment or "sin animales (sacado desde Identificar especies)")

    @one_at_a_time
    def undo_discard(self, data_folder: Path, item_id: str, reviewer: str) -> dict:
        path = os.path.normcase(str(self.resolve(data_folder, item_id)))
        rows = [(i, r) for i, r in self._log(data_folder).active_rows() if r["decision"] == "corregido" and r["clasificacion_final"] == WITHOUT
                and os.path.normcase(os.path.abspath(r["ruta_nueva"])) == path]
        if not rows:
            raise ReviewError("Ese archivo ya no está donde se dejó; búsquelo en «Revisar».")
        return self.undo(data_folder, reviewer, rows=rows[-1:])

    def undo_info(self, data_folder: Path, reviewer: str) -> dict | None:
        if not (reviewer or "").strip():
            return None
        group = self._log(data_folder).last_group(reviewer)
        if not group:
            return None
        if len(group) > 1:
            return {"label": f"aprobación en bloque de {len(group)} archivos", "count": len(group)}
        return {"label": self._describe(group[0][1]), "count": 1}

    @one_at_a_time
    def undo(self, data_folder: Path, reviewer: str, rows: list[tuple[int, dict]] | None = None) -> dict:
        """
        Revierte la ultima decision vigente de esta persona en la carpeta (o su ultimo bloque).
        rows: decisiones vigentes concretas (numero, fila) a revertir, p. ej. las de una propuesta del agente.
        """
        reviewer = (reviewer or "").strip()
        if not reviewer:
            raise ReviewError("Escriba su nombre de revisor para deshacer sus decisiones.")
        log = self._log(data_folder)
        group = rows if rows is not None else log.last_group(reviewer)
        if not group:
            raise ReviewError("No hay decisiones suyas para deshacer en esta carpeta.")
        latest = log.latest_by_file()
        entries, restored = [], None

        for index, row in group:
            # No se deshace si despues alguien tomo otra decision sobre el mismo archivo.
            current = latest.get((row["camara"], row["archivo"]))
            if current is not row and current != row:
                raise ReviewError(f"{row['archivo']} tiene una decisión posterior; deshaga esa primero.")
            before, after = Path(row["ruta_anterior"]), Path(row["ruta_nueva"])
            back, roi_text = before, row.get("recorte_roi", "")

            if row["decision"] == "corregido":
                if not after.exists():
                    raise ReviewError(f"{row['archivo']} ya no está en {after.parent.name}; no se puede deshacer.")
                back = before if not before.exists() else self._unique(before)
                back.parent.mkdir(parents=True, exist_ok=True)
                move_media(after, back)
                try:
                    if row["clasificacion_final"] == WITHOUT:
                        roi_text = self._restore_record(data_folder, back, row)
                    else:
                        roi_text = self._remove_added_record(data_folder, after, row, back.parent.parent)
                except Exception:
                    move_media(back, after)   # si falla, el archivo vuelve a donde estaba
                    raise

            entries.append(ReviewEntry.now(
                revisor=reviewer, camara=row["camara"], archivo=back.name, tipo=row["tipo"],
                conteo_modelo=row.get("conteo_modelo", ""), conteo_final="",
                clasificacion_modelo=row["clasificacion_final"], decision="deshecho",
                clasificacion_final=row["clasificacion_modelo"], ruta_anterior=str(after),
                ruta_nueva=str(back), recorte_roi=roi_text, segundo_video="",
                comentario=f"deshace: {self._describe(row)} ({row['fecha_hora']})",
                lote=row.get("lote", ""), deshace=str(index),
            ))
            restored = back

        log.append_many(entries)
        for _, row in group:
            if row["decision"] == "aprobado" and row.get("conteo_final"):
                self._recount_after_undo(data_folder, Path(row["ruta_nueva"]), row["camara"], log)
        logger.info(f"Revision [{reviewer}]: se deshicieron {len(entries)} decision(es).")
        return {"undone": len(entries), "label": self._describe(group[-1][1]) if len(group) == 1
                else f"aprobación en bloque de {len(group)} archivos",
                "id": self._rel(data_folder, restored) if restored and restored.exists() else None}

    # ------------------------------------------------------------------ rehacer (Ctrl+Y)
    def _redo_group(self, log: ReviewLog, reviewer: str) -> list[dict]:
        """Lo ultimo que hizo esta persona, si fue deshacer: las filas «deshecho» de esa ultima accion."""
        mine = [r for r in log.read() if r.get("revisor", "").strip() == reviewer.strip()]
        if not mine or mine[-1].get("decision") != "deshecho":
            return []
        last = mine[-1]
        group = []
        for r in reversed(mine):
            if r.get("decision") != "deshecho" or (r.get("lote") or "") != (last.get("lote") or ""):
                break
            group.append(r)
            if not last.get("lote"):
                break
        return list(reversed(group))

    def redo_info(self, data_folder: Path, reviewer: str) -> dict | None:
        if not (reviewer or "").strip():
            return None
        log = self._log(data_folder)
        group = self._redo_group(log, reviewer)
        if not group:
            return None
        rows = log.read()
        originals = [rows[int(u["deshace"].split(",")[0]) - 1] for u in group if u.get("deshace", "").split(",")[0].isdigit()]
        if not originals:
            return None
        if len(originals) > 1:
            return {"label": f"aprobación en bloque de {len(originals)} archivos", "count": len(originals)}
        return {"label": self._describe(originals[0]), "count": 1}

    @one_at_a_time
    def redo(self, data_folder: Path, reviewer: str) -> dict:
        """Vuelve a aplicar lo que la persona acaba de deshacer."""
        reviewer = (reviewer or "").strip()
        if not reviewer:
            raise ReviewError("Escriba su nombre de revisor para rehacer.")
        log = self._log(data_folder)
        group = self._redo_group(log, reviewer)
        if not group:
            raise ReviewError("No hay nada para rehacer.")
        rows = log.read()
        pairs = []
        for u in group:
            first = (u.get("deshace") or "").split(",")[0]
            if first.isdigit():
                pairs.append((u, rows[int(first) - 1]))
        last_id, done = None, 0
        bulk = [(u, o) for u, o in pairs if o.get("decision") == "aprobado" and o.get("lote")]
        if bulk:
            ids = [self._rel(data_folder, Path(u["ruta_nueva"])) for u, _ in bulk]
            r = self.approve_many(data_folder, ids, reviewer, bulk[0][1].get("comentario", ""))
            done += r.get("approved", 0)
            last_id = ids[-1]
        for u, o in pairs:
            if o.get("decision") == "aprobado" and o.get("lote"):
                continue
            path = Path(u["ruta_nueva"])
            if not path.exists():
                raise ReviewError(f"{path.name} ya no está donde se dejó al deshacer; no se puede rehacer.")
            item = self._rel(data_folder, path)
            comment = o.get("comentario", "")
            if o.get("decision") == "aprobado":
                count = o.get("conteo_final", "")
                self.decide(data_folder, item, "aprobar", reviewer, comment,
                            count=int(count) if str(count).isdigit() else None)
            elif o.get("decision") == "corregido" and o.get("clasificacion_final") == WITHOUT:
                self.decide(data_folder, item, "mover", reviewer, comment)
            elif o.get("decision") == "corregido":
                raise ReviewError(f"Para rehacer «{o['archivo']} pasó a con animales» use «Pasar a con animales» "
                                  "y dibuje el recuadro de nuevo.")
            elif o.get("decision") == "reabierto":
                self.decide(data_folder, item, "reabrir", reviewer, comment)
            done += 1
            last_id = item
        logger.info(f"Revision [{reviewer}]: se rehicieron {done} decision(es).")
        return {"redone": done, "id": last_id}

    def _restore_record(self, data_folder: Path, media: Path, row: dict) -> str:
        """Deshace "con -> sin animales": los recortes vuelven a ROI_animal_images y el registro al JSON."""
        discarded = Path(row.get("recorte_roi") or "")
        if not discarded.name or not discarded.exists():
            logger.warning(f"Deshacer {media.name}: no habia recorte guardado; solo se devuelve el archivo.")
            return ""
        camera = media.parent.parent
        roi_dir = camera / self.settings.output["roi_images"]
        roi_dir.mkdir(parents=True, exist_ok=True)
        sidecar = self._sidecar(discarded)
        record = None
        if sidecar.exists():
            with open(sidecar, "r", encoding="utf-8") as fh:
                record = json.load(fh)
        moved = (record or {}).pop("_recortes_descartados", None) or {"": str(discarded)}
        back: dict[str, str] = {}   # ruta original -> ruta restaurada
        with moving() as move:
            for original, now in moved.items():
                now_p = Path(now)
                if now_p.exists():
                    dest = self._unique(roi_dir / now_p.name)
                    move(now_p, dest)
                    back[original] = str(dest)
            return self._put_back(data_folder, media, record, back, sidecar)

    def _put_back(self, data_folder: Path, media: Path, record: dict | None, back: dict[str, str], sidecar: Path) -> str:
        main_back = back.get((record or {}).get("roi_detection", {}).get("roi_filepath", "")) \
            or back.get("") or next(iter(back.values()), "")
        if record:
            record["video_filepath"] = str(media)
            for a in self.animals_of(record):
                if a.get("roi_filepath") in back:
                    a["roi_filepath"] = back[a["roi_filepath"]]
            rd = record.setdefault("roi_detection", {})
            rd["roi_filepath"] = back.get(rd.get("roi_filepath", ""), main_back)
            detections_json.update(self._json_path(data_folder), lambda records: records.append(record))
            try:
                sidecar.unlink()
            except OSError:                              # ya quedo restaurado: la copia sobrante no estorba
                logger.warning(f"No se pudo borrar {sidecar}.")
        else:
            logger.warning(f"Deshacer {media.name}: no se encontro la copia del registro; revise video_detections.json.")
        return main_back

    def _remove_added_record(self, data_folder: Path, media_after: Path, row: dict, camera: Path) -> str:
        """Deshace "sin -> con animales": quita el registro agregado y aparta los recortes dibujados."""
        rejected = camera / self.settings.output["rejected_roi"]

        def fn(records):
            idx = detections_json.find(records, media_after)
            removed = records.pop(idx) if idx is not None else None
            first, seen = "", set()
            for f in [a.get("roi_filepath") for a in self.animals_of(removed)] + [row.get("recorte_roi")]:
                if not f or f in seen:
                    continue
                seen.add(f)
                if Path(f).exists():
                    rejected.mkdir(parents=True, exist_ok=True)
                    dest = self._unique(rejected / Path(f).name)
                    move(Path(f), dest)
                    first = first or str(dest)
            return first

        with moving() as move:
            return detections_json.update(self._json_path(data_folder), fn)

    @staticmethod
    def _valid_count(count) -> int | None:
        if count is None or count == "":
            return None
        try:
            value = int(count)
        except (TypeError, ValueError):
            raise ReviewError("El conteo de individuos debe ser un numero entero.")
        if not 1 <= value <= 500:
            raise ReviewError("El conteo de individuos debe estar entre 1 y 500.")
        return value

    def _set_count(self, data_folder: Path, media: Path, count: int | None, reviewer: str) -> tuple[str, str]:
        """
        Guarda en el registro el conteo confirmado por la persona. Si no envia conteo, se confirma el del
        modelo. Devuelve (conteo del modelo, conteo final) para la trazabilidad.
        """
        def fn(records):
            idx = detections_json.find(records, media)
            if idx is None:
                return None
            c = records[idx].setdefault("conteo", {})
            model = c.get("individuos_modelo")
            final = count if count is not None else (c.get("individuos_revisado") or model)
            if final is not None:
                c["individuos_revisado"] = int(final)
                c["revisor"] = reviewer
            return model, final

        res = detections_json.update(self._json_path(data_folder), fn, files=[media])
        if not res:
            return "", ""
        model, final = res
        return ("" if model is None else str(model)), ("" if final is None else str(final))

    def _recount_after_undo(self, data_folder: Path, media: Path, camera: str, log: ReviewLog) -> None:
        """Tras deshacer, el conteo revisado vuelve al de la ultima decision vigente (o se borra)."""
        last = ""
        for _, row in log.active_rows():
            if row["camara"] == camera and row["archivo"] == media.name and row.get("conteo_final"):
                last = row["conteo_final"]

        def fn(records):
            idx = detections_json.find(records, media)
            if idx is None:
                return
            c = records[idx].setdefault("conteo", {})
            if last:
                c["individuos_revisado"] = int(last)
            else:
                c.pop("individuos_revisado", None)
                c.pop("revisor", None)

        detections_json.update(self._json_path(data_folder), fn, files=[media])

    @staticmethod
    def _valid_bbox(bbox: list[float] | None) -> list[float] | None:
        if bbox is None:
            return None
        try:
            x, y, w, h = (float(v) for v in bbox)
        except (TypeError, ValueError):
            raise ReviewError("Recuadro no valido.")
        if not (0 <= x <= 1 and 0 <= y <= 1 and 0.005 <= w <= 1 and 0.005 <= h <= 1 and x + w <= 1.001 and y + h <= 1.001):
            raise ReviewError("El recuadro es muy pequeno o se sale de la imagen.")
        if w >= 0.999 and h >= 0.999:
            return None  # es el cuadro completo
        return [round(x, 4), round(y, 4), round(w, 4), round(h, 4)]

    @staticmethod
    def _decode_crop(data: str) -> np.ndarray:
        try:
            raw = base64.b64decode(data.split(",")[-1], validate=True)
        except (binascii.Error, ValueError):
            raise ReviewError("El recorte recibido no es valido.")
        if len(raw) > 25 * 1024 * 1024:
            raise ReviewError("El recorte es demasiado grande.")
        img = cv2.imdecode(np.frombuffer(raw, dtype=np.uint8), cv2.IMREAD_COLOR)
        if img is None or img.shape[0] < 8 or img.shape[1] < 8:
            raise ReviewError("El recorte recibido no es una imagen valida.")
        return img

    def _current_roi(self, data_folder: Path, media: Path) -> str:
        records = self._safe_json(data_folder)
        idx = detections_json.find(records, media)
        return ((records[idx].get("roi_detection") or {}).get("roi_filepath", "")) if idx is not None else ""

    def _discard_record(self, data_folder: Path, old_media: Path, camera: Path) -> str:
        """Con animales -> sin animales: quita el registro del JSON y aparta los recortes de todos los animales."""
        rejected = camera / self.settings.output["rejected_roi"]

        def fn(records):
            idx = detections_json.find(records, old_media)
            if idx is None:
                return ""
            removed, moved = records.pop(idx), {}
            for a in self.animals_of(removed) + [removed.get("roi_detection") or {}]:
                src = a.get("roi_filepath") or ""
                if src and src not in moved and Path(src).exists():
                    rejected.mkdir(parents=True, exist_ok=True)
                    dest = self._unique(rejected / Path(src).name)
                    move(Path(src), dest)
                    moved[src] = str(dest)
            if not moved:
                return ""
            main = moved.get((removed.get("roi_detection") or {}).get("roi_filepath", "")) or next(iter(moved.values()))
            # Copia exacta del registro (y de donde quedo cada recorte) para poder deshacer la correccion.
            copy = self._sidecar(Path(main))
            move(None, copy)
            with open(copy, "w", encoding="utf-8") as fh:
                json.dump({**removed, "_recortes_descartados": moved}, fh, indent=2, ensure_ascii=False)
            return main

        with moving() as move:                           # registro, recortes y copia: todo o nada
            return detections_json.update(self._json_path(data_folder), fn)

    @staticmethod
    def _sidecar(roi_path: Path) -> Path:
        return roi_path.with_name(roi_path.stem + ".registro.json")

    def _add_record(self, data_folder: Path, old_media: Path, new_media: Path, camera: Path,
                    kind: str, video_second: float | None, reviewer: str,
                    marks: list[tuple[list[float] | None, np.ndarray | None]], count: int = 1
                    ) -> tuple[str, float | None]:
        """
        Sin animales -> con animales: guarda un recorte por cada recuadro que dibujo la persona en
        ROI_animal_images y agrega el registro a video_detections.json para la Etapa 2.
        marks = [(recuadro, recorte del navegador)]. Si el navegador envio el recorte, se usa tal cual (es
        exactamente lo que la persona vio y marco); si no, se extrae el cuadro del video/imagen.
        """
        frame_number, second, frame = 0, None, None
        need_frame = any(c is None for _, c in marks)
        if kind == "video":
            cap = cv2.VideoCapture(str(new_media), cv2.CAP_FFMPEG)
            try:
                fps = cap.get(cv2.CAP_PROP_FPS) or 30
                total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
                duration = total / fps if total else 0
                second = float(video_second) if video_second is not None else duration / 2
                second = max(0.0, min(second, max(duration - 1 / fps, 0)))
                frame_number = int(second * fps + 1e-6)  # el cuadro que el navegador muestra en ese segundo
                if need_frame:
                    cap.set(cv2.CAP_PROP_POS_FRAMES, frame_number)
                    ok, frame = cap.read()
                    if not ok or frame is None:
                        raise ReviewError("No se pudo leer el cuadro elegido del video.")
            finally:
                cap.release()
        elif need_frame:
            frame = read_image(new_media)
            if frame is None:
                raise ReviewError("No se pudo leer la imagen.")

        ts, ts_source = capture_timestamp(new_media, "video" if kind == "video" else "image")
        roi_dir = camera / self.settings.output["roi_images"]
        animals, saved = [], []
        try:
            for i, (bbox, crop) in enumerate(marks, start=1):
                if crop is None:
                    crop = frame
                    if bbox is not None:
                        h, w = frame.shape[:2]
                        x, y, bw, bh = bbox
                        crop = frame[int(y * h):int((y + bh) * h), int(x * w):int((x + bw) * w)]
                tag = "revision" if len(marks) == 1 else f"revision{i}"
                name = f"{new_media.stem}_f{frame_number}_{tag}_{ts.strftime('%Y%m%d_%H%M%S')}.jpg"
                roi_path = save_roi(crop, roi_dir, name)
                if roi_path is None:
                    raise ReviewError("No se pudo guardar el recorte.")
                saved.append(roi_path)
                animals.append({
                    "root_folder": camera.name,
                    "roi_filepath": str(roi_path),
                    "original_media_path": str(old_media),
                    "timestamp": ts.isoformat(),
                    "timestamp_source": ts_source,
                    "frame_number": frame_number,
                    "megadetector_confidence": None,   # lo marco una persona, no el modelo
                    "megadetector_bbox": bbox,          # recuadro dibujado por la persona (None = cuadro completo)
                    "origen": "revision_humana",
                    "recorte": "seleccion_manual" if bbox is not None else "cuadro_completo",
                    "revisor": reviewer,
                    "animal_id": i,
                })
        except Exception:
            for p in saved:          # sin registro a medias: se borran los recortes ya guardados
                p.unlink(missing_ok=True)
            raise

        record = {
            "media_type": "video" if kind == "video" else "image",
            "original_name": new_media.name,
            "video_filepath": str(new_media),
            "roi_detection": dict(animals[0]),
            "animales": animals,
            "conteo": {"individuos_modelo": None, "individuos_revisado": int(count),
                       "revisor": reviewer, "metodo": "revision_humana", "recortes": len(animals)},
        }
        with moving() as move:
            for p in saved:
                move(None, Path(p))                      # sin registro no quedan recortes sueltos
            detections_json.update(self._json_path(data_folder), lambda records: records.append(record))
        return str(saved[0]), second

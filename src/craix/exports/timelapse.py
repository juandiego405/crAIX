"""
Archivo de reconocimiento para Timelapse (Recognitions › Import recognition data).

Timelapse importa el formato de salida de MegaDetector (el mismo que genera AddaxAI):
https://lila.science/megadetector-output-format
  * `file`: ruta relativa a la carpeta raíz de Timelapse (la que tiene la plantilla .tdb). Aquí, la carpeta de la
    campaña: «OTMIN046/detected_images/IMG_0001.JPG». Por eso el archivo se guarda en esa carpeta.
  * recuadros normalizados [x_min, y_min, ancho, alto] con origen arriba a la izquierda (los de MegaDetector).
  * videos: `frame_rate`, `frames_processed` y `frame_number` de cada detección (contado desde 0).
  * `classifications`: [[id, confianza]] de la especie. Si una persona la verificó, va con confianza 1.

Se incluyen todos los archivos procesados (también los vacíos y los de solo personas, sin recuadros), para que
Timelapse sepa cuáles revisó crAIX. Los individuos quitados en la revisión no se incluyen.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from ..ecology.dataset import origin
from ..review.service import ReviewService
from ..storage import detections_json

VIDEO_EXT = {".mp4", ".mov", ".avi", ".mkv", ".m4v", ".wmv", ".mts"}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp"}
FILE_NAME = "timelapse_reconocimiento_crAIX.json"


def _sure(rev: dict, model: dict) -> float:
    """1 solo si la confirmo una persona. Si la acepto la IA, el puntaje de SpeciesNet para esa especie; sin puntaje, 0.5."""
    if origin(rev.get("revisor")) == "persona":
        return 1.0
    top = model.get("top5") or {}
    score = dict(zip(top.get("clases") or [], top.get("puntajes") or [])).get(rev["etiqueta"])
    if score is None and model.get("etiqueta") == rev["etiqueta"]:
        score = model.get("puntaje")
    return 0.5 if score is None else min(0.99, round(float(score), 3))


def _rel(root: Path, path: Path) -> str | None:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except (ValueError, OSError):
        return None


def build(data_folder: Path, settings, taxonomy, version: str = "") -> dict:
    data_folder = Path(data_folder)
    o = settings.output
    dirs = [o["detected_videos"], o["no_animals_videos"], o["detected_images"], o["no_animals_images"],
            o.get("people_videos", "people_videos"), o.get("people_images", "people_images")]
    path = data_folder / o["detections_json"]
    records = {detections_json._norm(r.get("video_filepath", "")): r
               for r in (detections_json.load(path) if path.exists() else [])}
    cats: dict[str, str] = {}          # etiqueta -> id
    names: dict[str, str] = {}
    descr: dict[str, str] = {}

    def cat_id(label: str) -> str:
        t = taxonomy.taxon(label)
        key = t.uuid if t else label
        if key not in cats:
            cid = str(len(cats) + 1)
            cats[key] = cid
            if t:
                com, sci = (t.nombre_comun or "").strip(), (t.nombre_cientifico or "").strip()
                names[cid] = f"{com} ({sci})" if com and sci and sci.lower() not in com.lower() else (com or sci or "animal")
                descr[cid] = ";".join(t.label.split(";")[1:6])
            else:
                names[cid] = str(label).split(";")[-1] or "animal"
                descr[cid] = ""
        return cats[key]

    images, n_det, n_files = [], 0, 0
    skip = settings.output_dir_names
    for cam in sorted(p for p in data_folder.iterdir() if p.is_dir()):
        if cam.name in skip or cam.name.startswith((".", "_")):
            continue
        for d in dirs:
            folder = cam / d
            if not folder.is_dir():
                continue
            for f in sorted(folder.iterdir()):
                ext = f.suffix.lower()
                if not f.is_file() or ext not in VIDEO_EXT | IMAGE_EXT:
                    continue
                rel = _rel(data_folder, f)
                if rel is None:
                    continue
                n_files += 1
                rec = records.get(detections_json._norm(f)) if d in (o["detected_videos"], o["detected_images"]) else None
                is_video = ext in VIDEO_EXT
                entry: dict = {"file": rel, "detections": []}
                frames = set()
                if rec:
                    fps = (rec.get("conteo") or {}).get("fps")
                    for a in ReviewService.animals_of(rec):
                        bbox = a.get("megadetector_bbox")
                        if not bbox or len(bbox) != 4:
                            continue
                        conf = a.get("megadetector_confidence")
                        det = {"category": "1", "conf": round(float(conf), 3) if conf is not None else 1.0,
                               "bbox": [round(float(v), 4) for v in bbox]}
                        ident = a.get("identificacion") or {}
                        rev, model = ident.get("revision"), ident.get("modelo") or {}
                        if rev and rev.get("etiqueta"):
                            det["classifications"] = [[cat_id(rev["etiqueta"]), _sure(rev, model)]]
                        elif model.get("etiqueta") and model.get("puntaje") is not None:
                            det["classifications"] = [[cat_id(model["etiqueta"]), round(float(model["puntaje"]), 3)]]
                        if is_video:
                            fr = max(0, int(a.get("frame_number") or 1) - 1)     # crAIX cuenta desde 1
                            det["frame_number"] = fr
                            frames.add(fr)
                        entry["detections"].append(det)
                        n_det += 1
                    if is_video:
                        entry["frame_rate"] = float(fps) if fps else 30.0
                if is_video:
                    entry.setdefault("frame_rate", 30.0)
                    entry["frames_processed"] = sorted(frames) or [0]
                entry["max_detection_conf"] = max((x["conf"] for x in entry["detections"]), default=0.0)
                images.append(entry)
    det_cfg = settings.section("detector") if hasattr(settings, "section") else {}
    thr = float((det_cfg or {}).get("confidence_threshold", 0.5))
    now = dt.datetime.now().isoformat(timespec="seconds")
    return {
        "info": {
            "format_version": "1.4",
            "detector": Path(str((det_cfg or {}).get("model_path", "md_v5a.0.0.pt"))).name,
            "detection_completion_time": now,
            "classifier": f"SpeciesNet {taxonomy.version} (crAIX)",
            "classification_completion_time": now,
            "detector_metadata": {"megadetector_version": "v5a.0.0", "typical_detection_threshold": thr,
                                  "conservative_detection_threshold": max(thr, 0.5)},
            "generado_por": f"crAIX {version}".strip(),
            "nota": "Rutas relativas a la carpeta de la campaña: guarde este archivo en esa carpeta e impórtelo "
                    "desde Timelapse. Las especies verificadas por una persona van con confianza 1.",
        },
        "detection_categories": {"1": "animal", "2": "person", "3": "vehicle"},
        "classification_categories": names,
        "classification_category_descriptions": descr,
        "images": images,
        "_resumen": {"archivos": n_files, "recuadros": n_det, "especies": len(names)},
    }

"""
Impacto de la IA: cuanto acerto la maquina y cuanto hubo que corregir en cada fase.

Todo sale de lo que ya esta guardado en la carpeta (revision humana, conteos e identificacion), sin
calcular nada de nuevo:
  * Deteccion (MegaDetector): archivos que la persona aprobo tal cual frente a los que movio de
    «con animales» a «sin animales» (falso positivo) o al reves (falso negativo).
  * Conteo: archivos con animales en los que la persona dejo el mismo numero de individuos simultaneos.
  * Individuos: recortes que se quitaron por repetidos en Identificar especies.
  * Especies (SpeciesNet): aceptadas tal cual frente a corregidas; de las corregidas, cuales solo se
    precisaron (el modelo dijo «orden Cetartiodactyla» y era el pecari de collar, del mismo grupo), cuales
    estaban entre las 5 sugerencias y cuales eran otra cosa.
"""

from __future__ import annotations

from pathlib import Path

from ..storage import detections_json
from .service import WITH, WITHOUT, ReviewService

RANKS = ("clase", "orden", "familia", "genero", "especie")
VAGUE = {None, "ninguno", "reino"}


def _pct(part: int, whole: int) -> float | None:
    return round(100 * part / whole, 1) if whole else None


def _same_lineage(pred: dict, final: dict) -> bool:
    """La especie final cae dentro del grupo que propuso el modelo (solo se precisó)."""
    shared = [r for r in RANKS if pred.get(r)]
    return bool(shared) and all((final.get(r) or "").lower() == pred[r].lower() for r in shared) \
        and sum(1 for r in RANKS if final.get(r)) > len(shared)


def compute(review: ReviewService, species, data_folder: Path) -> dict:
    # ---- Fase 1: deteccion
    items = review.list_items(data_folder)["items"]
    done = [i for i in items if i["status"] != "pendiente"]
    fp = sum(1 for i in done if i["status"] == "corregido" and i["category"] == WITHOUT)
    fn = sum(1 for i in done if i["status"] == "corregido" and i["category"] == WITH)
    ok = sum(1 for i in done if i["status"] == "aprobado")

    def model_cat(i):
        if i["status"] == "corregido":
            return WITHOUT if i["category"] == WITH else WITH
        return i["category"]

    empty_model = sum(1 for i in items if model_cat(i) == WITHOUT)
    detection = {"total": len(items), "reviewed": len(done), "pending": len(items) - len(done),
                 "ok": ok, "false_positive": fp, "false_negative": fn, "ok_pct": _pct(ok, len(done)),
                 "empty_by_model": empty_model, "empty_pct": _pct(empty_model, len(items))}

    # ---- Fase 1b: conteo de individuos simultaneos (archivos con animales aprobados)
    counted = [i for i in done if i["status"] == "aprobado" and i["category"] == WITH
               and i.get("count_model") is not None]
    same = sum(1 for i in counted if i.get("count_final") in (None, i["count_model"]))
    over = sum(1 for i in counted if i.get("count_final") is not None and i["count_final"] < i["count_model"])
    under = sum(1 for i in counted if i.get("count_final") is not None and i["count_final"] > i["count_model"])
    counting = {"files": len(counted), "ok": same, "over": over, "under": under, "ok_pct": _pct(same, len(counted))}

    # ---- Fase 3: especies
    sp_items = species.list_items(data_folder)["items"]
    verified = [i for i in sp_items if i["status"] != "pendiente"]
    accepted = sum(1 for i in verified if i["status"] == "aceptado")
    refined = unidentified = wrong = in_top5 = 0
    for i in verified:
        if i["status"] != "corregido":
            continue
        pred, final = i.get("prediction") or {}, i.get("final") or {}
        if final.get("etiqueta") in {t.get("etiqueta") for t in i.get("top5") or []}:
            in_top5 += 1
        if pred.get("nivel") in VAGUE:
            unidentified += 1
        elif _same_lineage(pred, final):
            refined += 1
        else:
            wrong += 1
    corrected = len(verified) - accepted
    species_out = {"total": len(sp_items), "verified": len(verified), "pending": len(sp_items) - len(verified),
                   "accepted": accepted, "corrected": corrected, "ok_pct": _pct(accepted, len(verified)),
                   "refined": refined, "unidentified": unidentified, "wrong": wrong, "in_top5": in_top5,
                   "accepted_species_level": sum(1 for i in verified if i["status"] == "aceptado"
                                                 and (i.get("final") or i.get("prediction") or {}).get("nivel") == "especie")}

    # ---- Individuos: precision y exhaustividad (recall) de la deteccion de individuos
    # En los archivos que quedaron «con animales» tras la revision:
    #   detectados por el modelo = los que siguio MegaDetector (incluidos los que luego se quitaron)
    #   quitados                 = repetidos o falsos (falsos positivos), en Revisar o en Especies
    #   agregados a mano         = animales que el modelo no vio y una persona marco (falsos negativos)
    #   precision      = correctos / detectados          (de lo que detecto, cuanto era real)
    #   exhaustividad  = correctos / (correctos + agregados a mano)   (de lo real, cuanto detecto)
    path = data_folder / review.settings.output["detections_json"]
    with_ids = {i["id"] for i in done if i["category"] == WITH}
    by_path = {detections_json._norm(r.get("video_filepath", "")): r for r in
               (detections_json.load(path) if path.exists() else [])}
    model_kept = removed = manual = 0
    files_fixed = 0
    for item_id in with_ids:
        rec = by_path.get(detections_json._norm(data_folder / item_id))
        if not rec:
            continue
        animals = ReviewService.animals_of(rec)
        gone = rec.get("animales_eliminados") or []
        is_manual = lambda a: a.get("origen") == "revision_humana"
        k = sum(1 for a in animals if not is_manual(a))
        r = sum(1 for a in gone if not is_manual(a))
        m = sum(1 for a in animals if is_manual(a))
        model_kept, removed, manual = model_kept + k, removed + r, manual + m
        files_fixed += 1 if (r or m) else 0
    detected = model_kept + removed
    individuals = {"detected": detected, "correct": model_kept, "removed": removed, "manual": manual,
                   "files": len(with_ids), "files_fixed": files_fixed,
                   "precision": _pct(model_kept, detected), "recall": _pct(model_kept, model_kept + manual),
                   "ok_pct": _pct(model_kept, detected)}

    # ---- Global: decisiones de la IA que la persona confirmo sin cambios
    # archivos (deteccion) + individuos (cada uno detectado, quitado o agregado) + especies verificadas
    decisions = len(done) + detected + manual + len(verified)
    confirmed = ok + model_kept + accepted
    return {"detection": detection, "counting": counting, "species": species_out, "individuals": individuals,
            "overall": {"decisions": decisions, "confirmed": confirmed, "ok_pct": _pct(confirmed, decisions)}}

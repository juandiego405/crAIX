"""
Que revisar primero. Todo sale de reglas sobre lo ya guardado: sin modelos y sin gastar tokens.
Cada candidato trae sus motivos y un puntaje; los motivos se suman.
"""

from __future__ import annotations

import collections
import hashlib
from pathlib import Path

from ..detection.tracking import iou
from ..review.service import WITH, WITHOUT, ReviewService
from ..storage import detections_json


def sampled(item_id: str, fraction: float) -> bool:
    """Muestra aleatoria estable: el mismo archivo sale siempre elegido (o no)."""
    return int(hashlib.sha1(item_id.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF < fraction


def _edge(b: list[float]) -> bool:
    x, y, w, h = b
    return x <= 0.005 or y <= 0.005 or x + w >= 0.995 or y + h >= 0.995


def detection_reasons(item: dict, rec: dict | None, signal: dict | None, cfg: dict) -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []
    if signal:
        new = signal.get("sin_registrar") or []
        if new:
            best = new[0]
            where = f" en el segundo {best['segundo']}" if best.get("segundo") is not None else ""
            out.append((40 + round(50 * best["confianza_max"]),
                        f"posible animal omitido: {len(new)} trayectoria(s) sin registrar, confianza "
                        f"{best['confianza_max']:.2f}{where}"))
        if item["category"] == WITH and signal["maximo_simultaneo"] > (item["count_final"] or item["count_model"] or 0):
            out.append((35, f"el reanalisis vio {signal['maximo_simultaneo']} a la vez y el conteo es "
                            f"{item['count_final'] or item['count_model']}"))
    if item["category"] == WITHOUT:
        if sampled(item["id"], float(cfg["muestreo_aleatorio"])):
            out.append((5, "muestreo aleatorio de vacios"))
        return out
    animals = ReviewService.animals_of(rec)
    conf = item.get("confidence")
    if conf is not None and conf < 0.65:
        out.append((round(60 * (0.75 - conf)) + 15, f"confianza baja de MegaDetector ({conf:.2f})"))
    model = item.get("count_model")
    if model and len(animals) > model:
        out.append((20 + 5 * min(len(animals) - model, 4),
                    f"{len(animals)} recortes para {model} individuo(s) a la vez: posibles repetidos"))
    if model and len(animals) < (item.get("count_final") or model):
        out.append((20, "menos recortes que individuos contados"))
    if (model or 0) > 3:
        out.append((15, f"grupo de {model} individuos: conteo dificil"))
    boxes = [(a.get("frame_number"), a.get("megadetector_bbox")) for a in animals if a.get("megadetector_bbox")]
    if any(fa == fb and iou(a, b) > 0.45 for i, (fa, a) in enumerate(boxes) for fb, b in boxes[i + 1:]):
        out.append((30, "recuadros muy solapados en el mismo cuadro"))
    if any(_edge(b) for _, b in boxes):
        out.append((10, "animal cortado por el borde del cuadro"))
    if any(b[2] * b[3] < 0.004 for _, b in boxes):
        out.append((15, "recorte muy pequeño"))
    if any(a.get("frames_detectado", 99) <= 2 for a in animals):
        out.append((10, "individuo visto en muy pocos cuadros"))
    if not out and sampled(item["id"], float(cfg["muestreo_aleatorio"])):
        out.append((5, "muestreo aleatorio de detecciones confiables"))
    return out


def species_reasons(item: dict, tally: dict[str, int], orders: set[str], cfg: dict) -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []
    pred, score, top = item.get("prediction") or {}, item.get("score"), item.get("top5") or []
    if pred.get("nivel") in (None, "ninguno", "reino"):
        out.append((50, "SpeciesNet no pudo identificarlo"))
    elif pred.get("nivel") != "especie":
        out.append((35, f"identificacion incompleta: solo hasta {pred['nivel']}"))
    if score is not None and score < 0.8:
        out.append((round(60 * (0.8 - score)) + 5, f"confianza baja ({score:.2f})"))
    if len(top) > 1 and top[0]["puntaje"] - top[1]["puntaje"] < 0.2:
        out.append((20, f"casi empate entre {top[0]['nombre_comun']} y {top[1]['nombre_comun']}"))
    if str(item.get("source") or "").startswith("geocerca") or (top and not top[0]["en_pais"]):
        out.append((25, "la opcion principal no se espera en el pais"))
    if pred.get("nivel") == "especie" and tally.get(pred["etiqueta"], 0) <= 2:
        out.append((20, "especie poco frecuente en la campaña"))
    if len(orders) > 1:
        out.append((25, "individuos del mismo archivo en ordenes distintos: " + ", ".join(sorted(orders))))
    if not out and sampled(item["id"], float(cfg["muestreo_aleatorio"])):
        out.append((5, "muestreo aleatorio de predicciones confiables"))
    return out


def candidates(folder: Path, phase: str, review: ReviewService, species, store, cfg: dict, *, cameras=None,
               exhaustive: bool = False, include_verified: bool = False, include_seen: bool = False,
               min_count: int | None = None, taxon: str = "") -> list[dict]:
    """phase: deteccion | especies. exhaustive: todo, sin filtrar por motivos (el orden de prioridad se conserva)."""
    from ..species.taxonomy import _fold
    live = [p for p in store.proposals().values() if p["estado"] in ("pendiente", "aprobada")]
    seen = store.table("revisados")
    out = []
    if phase == "deteccion":
        busy = {p["archivo"] for p in live if p["tipo"] not in ("especie", "aceptar_especies", "especie_lote", "especie_nueva")}
        busy |= {i for p in live if p["tipo"] == "aprobar_deteccion" for i in p["datos"]["archivos"]}
        recs = {detections_json._norm(r.get("video_filepath", "")): r
                for r in detections_json.load(folder / review.settings.output["detections_json"])}
        signals = store.table("senales")
        for it in review.list_items(folder)["items"]:
            count = it["count_final"] or it["count_model"] or 0
            if (cameras and it["camera"] not in cameras) or it["id"] in busy or it["persona"] \
                    or (min_count is not None and count < min_count) \
                    or (it["status"] != "pendiente" and not include_verified) \
                    or (seen.get(f"deteccion|{it['id']}") and not include_seen):
                continue
            why = detection_reasons(it, recs.get(detections_json._norm(folder / it["id"])), signals.get(it["id"]), cfg)
            if why or exhaustive or min_count is not None:
                out.append({"id": it["id"], "camara": it["camera"], "tipo": it["kind"], "clasificacion": it["category"],
                            "estado": it["status"], "individuos": count, "recortes": len(it["animals"]),
                            "fecha": it["timestamp"], "prioridad": sum(w for w, _ in why), "motivos": [m for _, m in why]})
    else:
        busy = {p["datos"].get("recorte") for p in live if p["tipo"] in ("especie", "duplicado", "recorte", "no_es_animal")}
        busy |= {c for p in live if p["tipo"] in ("aceptar_especies", "especie_lote", "especie_nueva") for c in p["datos"]["recortes"]}
        items = species.list_items(folder)["items"]
        tally = collections.Counter((i["final"] or i["prediction"] or {}).get("etiqueta") for i in items)
        orders = collections.defaultdict(set)
        for i in items:
            t = i["final"] or i["prediction"] or {}
            if t.get("orden"):
                orders[i["video_id"]].add(t["orden"])
        q = _fold(taxon.strip())
        for it in items:
            if (cameras and it["camera"] not in cameras) or it["id"] in busy \
                    or (it["status"] != "pendiente" and not include_verified) \
                    or (seen.get(f"especies|{it['id']}") and not include_seen):
                continue
            if q and not any(q in _fold(" ".join(str(t.get(k) or "") for k in (
                    "clase", "orden", "familia", "genero", "especie", "nombre_comun", "nombre_cientifico")))
                    for t in [it["final"] or {}, it["prediction"] or {}] + it["top5"][:3]):
                continue
            why = species_reasons(it, tally, orders[it["video_id"]], cfg)
            if why or exhaustive or q:
                # sin decir la prediccion: el agente puede identificar a ciegas y consultarla despues
                out.append({"id": it["id"], "archivo": it["video_id"], "camara": it["camera"], "animal": it["animal"],
                            "individuos_en_archivo": it["animals_in_file"], "estado": it["status"],
                            "fecha": it["timestamp"], "prioridad": sum(w for w, _ in why),
                            "motivos": [m for _, m in why]})
    # primero lo prioritario; a igual prioridad, juntos los de la misma camara y momento (se comparan mejor)
    out.sort(key=lambda c: (-c["prioridad"], c["camara"], c["fecha"] or "", c["id"]))
    return out

"""
Verificacion humana de la especie (Etapa 3).

Por cada recorte la persona ve la imagen recortada, la prediccion de SpeciesNet y sus 5 mejores opciones:
  * Aceptar: la prediccion del modelo queda como definitiva.
  * Elegir otra de las 5 opciones, o escribir la especie (con sugerencias de la taxonomia de SpeciesNet
    en espanol): queda como corregida.
  * Reabrir: vuelve a quedar pendiente.
La decision se guarda en el animal dentro de video_detections.json ("identificacion" -> "revision") y cada
decision queda ademas en revision_especies.csv, que solo crece.
"""

from __future__ import annotations

import csv
import datetime as dt
import threading
from pathlib import Path

from ..config import Settings
from ..pipeline.stage3 import SpeciesEngine, norm
from ..species.taxonomy import Taxon, blank_of
from ..storage import detections_json, rutas
from ..storage.metadata import media_details
from ..storage.escritor import Stale
from ..storage.operaciones import operation
from .service import ReviewError, ReviewService, one_at_a_time, version_of

_lock = threading.Lock()
TRACE_COLUMNS = ["fecha_hora", "revisor", "camara", "video", "animal", "recorte", "prediccion_modelo",
                 "puntaje_modelo", "nivel_modelo", "decision", "etiqueta_final", "nombre_comun",
                 "nombre_cientifico", "nivel_final", "origen", "comentario"]
EXPORT_COLUMNS = ["camara", "video", "ruta_video", "tipo", "fecha_hora_captura", "fuente_fecha",
                  "duracion_s", "fps", "ancho", "alto", "marca_camara", "modelo_camara", "cuadro",
                  "segundo", "animal", "recorte", "individuos_video", "pais", "umbral",
                  "prediccion_modelo", "puntaje_modelo", "nivel_modelo", "fuente_modelo",
                  "top1", "p1", "top2", "p2", "top3", "p3", "top4", "p4", "top5", "p5",
                  "estado", "clase", "orden", "familia", "genero", "especie", "nombre_cientifico",
                  "nombre_comun", "nivel", "origen_taxon", "revisor", "fecha_revision", "version_modelo",
                  "vistas_modelo", "modelo_en_blanco"]


class SpeciesReview:
    def __init__(self, settings: Settings, engine: SpeciesEngine):
        self.settings = settings
        self.engine = engine
        self.cfg = settings.section("species")

    def _json(self, data_folder: Path) -> Path:
        return data_folder / self.settings.output["detections_json"]

    def _rel(self, data_folder: Path, path: str) -> str | None:
        return rutas.rel(data_folder, path) if path else None

    # ------------------------------------------------------------------ especie por animal de un archivo
    def file_labels(self, data_folder: Path, rel_path: str) -> dict:
        """Especie de cada animal de un archivo, para rotular sus recuadros (Analitica).
        Usa la revision humana si existe; si no, la prediccion del modelo marcada como sin verificar."""
        path = self._json(data_folder)
        if not path.exists():
            return {}
        target = detections_json._norm(data_folder / rel_path)
        rec = next((r for r in detections_json.load(path)
                    if detections_json._norm(r.get("video_filepath", "")) == target), None)
        if not rec:
            return {}
        try:
            tax = self.engine.taxonomy()
        except Exception:                     # sin modelo instalado: se usa el texto de la etiqueta
            tax = None

        def name(label: str) -> tuple[str, str]:
            if tax is not None:
                t = tax.taxon(label).as_dict()
                if t.get("nivel") in ("ninguno", "reino"):
                    return "Animal sin identificar", ""
                com = (t.get("nombre_comun") or "").strip()
                sci = (t.get("nombre_cientifico") or "").strip()
                return (com[:1].upper() + com[1:]) if com else (sci or "Animal"), sci
            parts = [x for x in str(label).split(";") if x.strip()]
            return (parts[-1].strip().capitalize() if parts else "Animal"), ""

        out = {}
        for k, a in enumerate(ReviewService.animals_of(rec)):
            ident = a.get("identificacion") or {}
            rev, model = ident.get("revision"), ident.get("modelo") or {}
            label = (rev or {}).get("etiqueta") or model.get("etiqueta")
            nom, sci = name(label) if label else ("Animal", "")
            out[a.get("animal_id", k + 1)] = {"nombre": nom, "cientifico": sci, "verificado": bool(rev),
                                              "estado": "verificado" if rev else ("prediccion" if label else "sin identificar")}
        return out

    # ------------------------------------------------------------------ listado
    @rutas.shared
    def list_items(self, data_folder: Path, country: str | None = None) -> dict:
        tax = self.engine.taxonomy()
        records = detections_json.load(self._json(data_folder)) if self._json(data_folder).exists() else []
        gap_s = float(self.settings.section("video").get("track_max_gap_seconds", 1.5))
        items, here = [], rutas.Present()
        for rec in records:
            video = Path(rec.get("video_filepath", ""))
            camera = video.parent.parent.name
            count = rec.get("conteo") or {}
            fps = count.get("fps")
            for a in ReviewService.animals_of(rec):
                ident = a.get("identificacion") or {}
                model = ident.get("modelo") or {}
                if not model.get("top5") or not a.get("roi_filepath"):
                    continue
                crop_rel = self._rel(data_folder, a["roi_filepath"])
                if not crop_rel or not here(a["roi_filepath"]):
                    continue
                pais = model.get("pais") or country
                top5 = [{**tax.taxon(c).as_dict(), "puntaje": round(float(s), 4),
                         "en_pais": not tax.geofenced(c, pais)}
                        for c, s in zip(model["top5"]["clases"], model["top5"]["puntajes"])]
                pred = tax.taxon(model["etiqueta"]).as_dict() if model.get("etiqueta") else None
                rev = ident.get("revision")
                final = tax.taxon(rev["etiqueta"]).as_dict() if rev else None
                frame = a.get("frame_number")
                items.append({
                    "id": crop_rel,
                    "camera": camera,
                    "video": video.name,
                    "video_id": self._rel(data_folder, str(video)),
                    "kind": rec.get("media_type", "video"),
                    "animal": a.get("animal_id", 1),
                    "animals_in_file": len(ReviewService.animals_of(rec)),
                    "count": count.get("individuos_revisado") or count.get("individuos_modelo"),
                    "frame_number": frame,
                    "second": round(frame / fps, 2) if fps and frame else None,
                    "fps": fps,
                    # para dibujar el recuadro del individuo sobre el video o la foto completa
                    "bbox": a.get("megadetector_bbox"),
                    "trajectory": a.get("trayectoria") or [],
                    "max_gap_frames": round(gap_s * fps) if fps else None,
                    "detailed": (rec.get("recorrido") or {}).get("version") is not None,
                    "timestamp": a.get("timestamp"),
                    "crop": crop_rel,
                    "prediction": pred,
                    "score": model.get("puntaje"),
                    "source": model.get("fuente"),
                    "level": model.get("nivel"),
                    "country": model.get("pais"),
                    "threshold": model.get("umbral"),
                    "top5": top5,
                    "blank": blank_of(model["top5"]),
                    "version": version_of(ident),
                    "status": "pendiente" if not rev else ("aceptado" if rev.get("decision") == "aceptado"
                                                           else "corregido"),
                    "final": final,
                    "reviewer": (rev or {}).get("revisor"),
                    "reviewed_at": (rev or {}).get("fecha"),
                    "comment": (rev or {}).get("comentario"),
                    "origin": (rev or {}).get("origen") or "",
                })
        items.sort(key=lambda i: (i["camera"], i["video"], i["animal"]))
        summary = {"total": len(items),
                   "pendiente": sum(i["status"] == "pendiente" for i in items),
                   "aceptado": sum(i["status"] == "aceptado" for i in items),
                   "corregido": sum(i["status"] == "corregido" for i in items)}
        return {"items": items, "summary": summary}

    # ------------------------------------------------------------------ resumen (Etapa 4)
    def summary(self, data_folder: Path) -> dict:
        """
        Un elemento por video o imagen (no por recorte) con cada animal, su especie (la verificada o, si
        falta, la del modelo), su recuadro y, en videos procesados con esta version, la trayectoria del
        recuadro cuadro a cuadro para dibujarla sobre el video. Incluye el conteo por especie.
        """
        tax = self.engine.taxonomy()
        records = detections_json.load(self._json(data_folder)) if self._json(data_folder).exists() else []
        gap_s = float(self.settings.section("video").get("track_max_gap_seconds", 1.5))
        files, tally, here = [], {}, rutas.Present()
        for rec in records:
            video = Path(rec.get("video_filepath", ""))
            vid = self._rel(data_folder, str(video))
            if not vid or not here(video):
                continue
            count = rec.get("conteo") or {}
            fps = count.get("fps")
            animals = []
            for a in ReviewService.animals_of(rec):
                if not a.get("roi_filepath") or not here(a["roi_filepath"]):
                    continue
                ident = a.get("identificacion") or {}
                model, rev = ident.get("modelo") or {}, ident.get("revision")
                label = (rev or {}).get("etiqueta") or model.get("etiqueta")
                taxon = tax.taxon(label).as_dict() if label else None
                frame = a.get("frame_number")
                pais = model.get("pais")
                top5 = [{**tax.taxon(c).as_dict(), "puntaje": round(float(sc), 4),
                         "en_pais": not tax.geofenced(c, pais)}
                        for c, sc in zip((model.get("top5") or {}).get("clases", []),
                                         (model.get("top5") or {}).get("puntajes", []))]
                animals.append({
                    "id": self._rel(data_folder, a["roi_filepath"]),
                    "animal": a.get("animal_id", 1),
                    "crop": self._rel(data_folder, a["roi_filepath"]),
                    "top5": top5,
                    "country": pais,
                    "species": taxon,
                    "version": version_of(ident),
                    "status": "sin_identificar" if not model.get("etiqueta") else
                              "pendiente" if not rev else ("aceptado" if rev.get("decision") == "aceptado" else "corregido"),
                    "score": model.get("puntaje"),
                    "model_species": tax.taxon(model["etiqueta"]).as_dict() if model.get("etiqueta") else None,
                    "reviewer": (rev or {}).get("revisor"),
                    "bbox": a.get("megadetector_bbox"),
                    "confidence": a.get("megadetector_confidence"),
                    "frame_number": frame,
                    "second": round(frame / fps, 2) if fps and frame is not None else None,
                    "first_frame": a.get("primer_frame"),
                    "last_frame": a.get("ultimo_frame"),
                    "trajectory": a.get("trayectoria") or [],
                    "manual": a.get("recorte") in ("seleccion_manual", "cuadro_completo"),
                })
            if not animals:
                continue
            ts = next((a.get("timestamp") for a in ReviewService.animals_of(rec) if a.get("timestamp")), None)
            states = {x["status"] for x in animals}
            files.append({
                "id": vid,
                "name": video.name,
                "camera": video.parent.parent.name,
                "kind": rec.get("media_type", "video"),
                "timestamp": ts,
                "fps": fps,
                "max_gap_frames": round(gap_s * fps) if fps else None,
                "count": count.get("individuos_revisado") or count.get("individuos_modelo") or len(animals),
                "count_frame": count.get("frame_max_simultaneo"),
                "animals": animals,
                "verified": states <= {"aceptado", "corregido"},
                "has_tracks": any(x["trajectory"] for x in animals),
                "detailed": (rec.get("recorrido") or {}).get("version") is not None,
                "removed": [{"animal": x.get("animal_id"), "crop": self._rel(data_folder, x.get("roi_filepath", "")),
                             "species": self._final_taxon(tax, x), "by": (x.get("eliminado") or {}).get("revisor")}
                            for x in rec.get("animales_eliminados") or []],
            })
            for x in animals:
                t = x["species"]
                key = t["etiqueta"] if t else "__sin__"
                e = tally.setdefault(key, {"species": t, "files": set(), "individuals": 0, "verified": 0})
                e["files"].add(vid)
                e["individuals"] += 1
                e["verified"] += x["status"] in ("aceptado", "corregido")
        files.sort(key=lambda f: (f["camera"], f["timestamp"] or "", f["name"]))
        species = sorted(({"species": e["species"], "files": len(e["files"]), "individuals": e["individuals"],
                           "verified": e["verified"]} for e in tally.values()),
                         key=lambda e: (-e["individuals"], (e["species"] or {}).get("nombre_comun") or ""))
        return {"files": files, "species": species,
                "summary": {"files": len(files), "verified_files": sum(f["verified"] for f in files),
                            "animals": sum(len(f["animals"]) for f in files),
                            "cameras": len({f["camera"] for f in files})}}

    # ------------------------------------------------------------------ decisiones
    def _json_path(self, data_folder: Path) -> Path:
        return self._json(data_folder)

    def _same(self, data_folder: Path, records: list[dict], seen: dict[str, str] | None, mine: str, label: str | None = None) -> None:
        """Stale si alguno de los recortes que la pantalla mostraba (`seen`: recorte -> version) tiene ya otra decision. Coincidir en la especie
        no es un conflicto."""
        if not seen:
            return
        tax, now = self.engine.taxonomy(), {}
        for rec in records:
            for a in ReviewService.animals_of(rec):
                now[norm(a.get("roi_filepath", ""))] = (a, Path(rec.get("video_filepath", "")).name)
        changes, versions, name = [], {}, ""
        for crop, version in seen.items():
            a, video = now.get(norm(Path(data_folder) / crop), (None, ""))
            if a is None:
                raise ReviewError("Uno de estos individuos ya no está: otra ventana lo quitó o sacó el archivo. Actualice la lista.")
            ident = a.get("identificacion") or {}
            rev, versions[crop], name = ident.get("revision") or {}, version_of(ident), video
            if versions[crop] == version or (label and rev.get("etiqueta") == label):
                continue
            t = tax.taxon(rev.get("etiqueta") or (ident.get("modelo") or {}).get("etiqueta") or "")
            who = f"{t.nombre_comun} ({t.nombre_cientifico})" if t else "sin identificar"
            changes.append({"actual": who if rev else f"pendiente; el modelo propone {who}", "individuo": a.get("animal_id", 1),
                            "quien": rev.get("revisor") or "", "cuando": rev.get("fecha") or ""})
        if changes:
            t = tax.taxon(label) if label else None
            raise Stale({"archivo": name, "cambios": changes, "suya": f"{t.nombre_comun} ({t.nombre_cientifico})" if t else mine, "version": versions})

    @one_at_a_time
    def unless_changed(self, data_folder: Path, seen: dict[str, str] | None, mine: str, then):
        """then() si nada de lo que mostraba la pantalla cambio."""
        if seen:
            self._same(data_folder, detections_json.load(self._json(data_folder)), seen, mine)
        return then()

    @one_at_a_time
    def decide(self, data_folder: Path, crop_id: str, action: str, reviewer: str,
               label: str | None = None, origin: str = "", comment: str = "", seen: dict[str, str] | None = None) -> dict:
        reviewer = (reviewer or "").strip()
        if not reviewer:
            raise ReviewError("Escriba su nombre para registrar la revision.")
        if action not in ("aceptar", "corregir", "reabrir"):
            raise ReviewError("Accion no valida.")
        tax = self.engine.taxonomy()
        crop_path = norm(Path(data_folder) / crop_id)
        final_taxon = None
        if action == "corregir":
            final_taxon = tax.taxon(label or "")
            if final_taxon is None:
                raise ReviewError("Elija una especie de la lista o de las sugerencias.")
        stamp = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        info: dict = {}

        def fn(records):
            own = {k: v for k, v in (seen or {}).items() if norm(Path(data_folder) / k) == crop_path}
            self._same(data_folder, records, own, "dejarlo pendiente" if action == "reabrir" else "aceptar lo que propone el modelo",
                       final_taxon.label if final_taxon else (tax.taxon(label).label if action == "aceptar" and label and tax.taxon(label) else None))
            for rec in records:
                for a in ReviewService.animals_of(rec):
                    if norm(a.get("roi_filepath", "")) != crop_path:
                        continue
                    ident = a.setdefault("identificacion", {})
                    model = ident.get("modelo") or {}
                    if action == "reabrir":
                        ident.pop("revision", None)
                    else:
                        if action == "aceptar":
                            if not model.get("etiqueta"):
                                raise ReviewError("Este recorte aun no tiene prediccion del modelo.")
                            chosen, decision = model["etiqueta"], "aceptado"
                        else:
                            chosen = final_taxon.label
                            decision = "aceptado" if chosen == model.get("etiqueta") else "corregido"
                        ident["revision"] = {"etiqueta": chosen, "decision": decision, "revisor": reviewer,
                                             "fecha": stamp, "origen": origin or ("modelo" if action == "aceptar" else "manual"),
                                             "comentario": (comment or "").strip()}
                        info["decision"], info["chosen"] = decision, chosen
                    if rec.get("animales") and rec.get("roi_detection") and rec["animales"][0] is a:
                        rec["roi_detection"]["identificacion"] = ident
                    info["row"] = self._row(rec, a, model, info.get("chosen"), info.get("decision", "reabierto"), reviewer, stamp, origin, comment)
                    op.note(self.trace_file(data_folder), info["row"])
                    return True
            raise ReviewError("No se encontro ese recorte en video_detections.json.")

        with operation(self._json(data_folder)) as op:
            op.update(fn, crops=[Path(data_folder) / crop_id])
            self._trace(data_folder, info["row"])
        return {"id": crop_id, "status": info.get("decision", "pendiente")}

    @one_at_a_time
    def decide_file(self, data_folder: Path, crop_id: str, action: str, reviewer: str,
                    label: str | None = None, origin: str = "", comment: str = "", override: bool = False,
                    seen: dict[str, str] | None = None) -> dict:
        """
        La especie elegida para un recorte se aplica a todos los individuos del mismo video o foto (manadas de
        pecaries, grupos de agutis...). Los individuos que ya estaban verificados con otra especie se respetan,
        salvo con `override` (la persona marco «Aplicar a los N individuos» explicitamente, por ejemplo al
        corregir desde el Resumen, donde todo ya esta verificado): entonces tambien se corrigen y queda en la
        trazabilidad.
        """
        crop_path = norm(Path(data_folder) / crop_id)
        records = detections_json.load(self._json(data_folder))
        rec = next((r for r in records if any(norm(a.get("roi_filepath", "")) == crop_path
                                              for a in ReviewService.animals_of(r))), None)
        if rec is None:
            raise ReviewError("No se encontro ese recorte en video_detections.json.")
        clicked = next(a for a in ReviewService.animals_of(rec) if norm(a.get("roi_filepath", "")) == crop_path)
        if action == "aceptar":
            chosen = ((clicked.get("identificacion") or {}).get("modelo") or {}).get("etiqueta")
        else:
            t = self.engine.taxonomy().taxon(label or "")
            chosen = t.label if t else None
        if not chosen:
            raise ReviewError("Elija una especie de la lista o de las sugerencias.")
        self._same(data_folder, records, seen, "", chosen)
        result = self.decide(data_folder, crop_id, action, reviewer, label, origin, comment)
        applied, kept = 1, 0
        for a in ReviewService.animals_of(rec):
            if a is clicked or not a.get("roi_filepath") or not Path(a["roi_filepath"]).exists():
                continue
            ident = a.get("identificacion") or {}
            if not (ident.get("modelo") or {}).get("top5"):
                continue
            rev = ident.get("revision")
            if rev and rev.get("etiqueta") == chosen:
                continue
            if rev and not override:
                kept += 1
                continue
            other = self._rel(data_folder, a["roi_filepath"])
            self.decide(data_folder, other, "corregir", reviewer, label=chosen, origin="todo_el_archivo",
                        comment=comment)
            applied += 1
        return {**result, "applied": applied, "kept": kept}

    @staticmethod
    def _final_taxon(tax, a: dict) -> dict | None:
        ident = a.get("identificacion") or {}
        label = (ident.get("revision") or {}).get("etiqueta") or (ident.get("modelo") or {}).get("etiqueta")
        t = tax.taxon(label) if label else None
        return t.as_dict() if t else None

    # ------------------------------------------------------------------ individuos repetidos
    @one_at_a_time
    def remove_animal(self, data_folder: Path, crop_id: str, reviewer: str, reason: str = "", seen: dict[str, str] | None = None) -> dict:
        """
        Quita un individuo que el modelo conto de mas (el mismo animal seguido como dos o tres). Su recorte
        se aparta en la carpeta de recortes descartados de la camara y el individuo queda en
        "animales_eliminados" del registro, para poder restaurarlo. Nunca quita el ultimo individuo de un
        archivo: eso se hace en «Revisar» marcandolo sin animales.
        """
        reviewer = (reviewer or "").strip()
        if not reviewer:
            raise ReviewError("Escriba su nombre para registrar la revision.")
        crop_path = norm(Path(data_folder) / crop_id)
        stamp = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        info: dict = {}

        def fn(records):
            self._same(data_folder, records, seen, "quitar este individuo")
            for rec in records:
                animals = rec.get("animales") or []
                for idx, a in enumerate(animals):
                    if norm(a.get("roi_filepath", "")) != crop_path:
                        continue
                    if len(animals) <= 1:
                        raise ReviewError("Es el único individuo del archivo. Si no hay ningún animal, "
                                          "márquelo «sin animales» en Revisar.")
                    src = Path(a["roi_filepath"])
                    folder = Path(rec.get("video_filepath", "")).parent.parent / self.settings.output["rejected_roi"]
                    folder.mkdir(parents=True, exist_ok=True)
                    dest = folder / src.name
                    i = 1
                    while dest.exists():
                        dest = folder / f"{src.stem}_dup{i}{src.suffix}"
                        i += 1
                    if src.exists():
                        op.move(src, dest)
                    removed = animals.pop(idx)
                    count = rec.setdefault("conteo", {})
                    before = count.get("individuos_revisado")
                    removed["eliminado"] = {"revisor": reviewer, "fecha": stamp, "motivo": (reason or "").strip(),
                                            "ruta_original": str(src), "conteo_revisado_antes": before}
                    removed["roi_filepath"] = str(dest)
                    rec.setdefault("animales_eliminados", []).append(removed)
                    if norm((rec.get("roi_detection") or {}).get("roi_filepath", "")) == crop_path:
                        rec["roi_detection"] = {k: v for k, v in animals[0].items() if k not in ("frames", "trayectoria")}
                    shown = before or count.get("individuos_modelo") or 1
                    if shown > len(animals):
                        count["individuos_revisado"] = len(animals)
                    video = Path(rec.get("video_filepath", ""))
                    info.update(left=len(animals), row=self._whole_row({
                        "fecha_hora": stamp, "revisor": reviewer, "camara": video.parent.parent.name, "video": video.name,
                        "animal": removed.get("animal_id", 1), "recorte": dest.name, "decision": "individuo_quitado",
                        "comentario": (reason or "").strip()}))
                    op.note(self.trace_file(data_folder), info["row"])
                    return
            raise ReviewError("No se encontro ese individuo en video_detections.json.")

        with operation(self._json(data_folder)) as op:
            op.update(fn)
            self._trace(data_folder, info["row"])
        return {"removed": info["row"]["animal"], "left": info["left"]}

    @staticmethod
    def _whole_row(row: dict) -> dict:
        return {c: row.get(c, "") for c in TRACE_COLUMNS}

    def trace_added(self, data_folder: Path, added: dict, reviewer: str, comment: str = "") -> None:
        """Trazabilidad de los individuos que agrego ReviewService.add_animals (misma que quitar / restaurar)."""
        stamp = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        for aid, roi in zip(added["added"], added["rois"]):
            self._trace(data_folder, {"fecha_hora": stamp, "revisor": reviewer.strip(), "camara": added["camera"],
                                      "video": added["name"], "animal": aid, "recorte": roi,
                                      "decision": "individuo_agregado", "origen": "revision_humana",
                                      "comentario": (comment or "individuo no detectado por el modelo").strip()})

    @one_at_a_time
    def restore_animal(self, data_folder: Path, video_id: str, animal_id: int, reviewer: str) -> dict:
        """Devuelve un individuo quitado por error: su recorte vuelve a su lugar."""
        video = norm(Path(data_folder) / video_id)
        stamp = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        info: dict = {}

        def fn(records):
            for rec in records:
                if norm(rec.get("video_filepath", "")) != video:
                    continue
                gone = rec.get("animales_eliminados") or []
                for idx, a in enumerate(gone):
                    if a.get("animal_id") != animal_id:
                        continue
                    meta = a.pop("eliminado", {}) or {}
                    gone.pop(idx)
                    if not gone:
                        rec.pop("animales_eliminados", None)
                    original = Path(meta.get("ruta_original") or a["roi_filepath"])
                    current = Path(a["roi_filepath"])
                    if current.exists() and current != original:
                        original.parent.mkdir(parents=True, exist_ok=True)
                        op.move(current, original)
                    a["roi_filepath"] = str(original)
                    animals = rec.setdefault("animales", [])
                    animals.append(a)
                    animals.sort(key=lambda x: x.get("animal_id", 0))
                    count = rec.setdefault("conteo", {})
                    if count.get("individuos_revisado") is not None and meta.get("conteo_revisado_antes") is None \
                            and count["individuos_revisado"] < (count.get("individuos_modelo") or 0):
                        count.pop("individuos_revisado", None)
                    elif meta.get("conteo_revisado_antes") is not None:
                        count["individuos_revisado"] = meta["conteo_revisado_antes"]
                    v = Path(rec.get("video_filepath", ""))
                    info["row"] = self._whole_row({
                        "fecha_hora": stamp, "revisor": (reviewer or "").strip(), "camara": v.parent.parent.name, "video": v.name,
                        "animal": a.get("animal_id", 1), "recorte": original.name, "decision": "individuo_restaurado"})
                    op.note(self.trace_file(data_folder), info["row"])
                    return
            raise ReviewError("No se encontro ese individuo quitado.")

        with operation(self._json(data_folder)) as op:
            op.update(fn)
            self._trace(data_folder, info["row"])
        return {"restored": info["row"]["animal"]}

    @one_at_a_time
    def approve_many(self, data_folder: Path, ids: list[str], reviewer: str) -> dict:
        """
        Acepta de una vez la prediccion del modelo en todos los pendientes indicados, tambien los de varios
        individuos y los «sin identificar» (quedan verificados como animal sin identificar).
        """
        pending = {i["id"] for i in self.list_items(data_folder)["items"] if i["status"] == "pendiente" and i.get("prediction")}
        done = self.decide_many(data_folder, [i for i in ids if i in pending], reviewer, origin="aceptacion_en_bloque")
        return {"approved": len(done), "skipped": len(ids) - len(done)}

    def decide_many(self, data_folder: Path, ids: list[str], reviewer: str, label: str | None = None, origin: str = "",
                    comment: str = "") -> list[str]:
        """Acepta la prediccion (o asigna `label`) en todos los recortes sin decidir, con UNA sola escritura: o quedan todos o ninguno."""
        return self.decide_batches(data_folder, [{"ids": ids, "reviewer": reviewer, "label": label, "origin": origin, "comment": comment}])[0]

    @one_at_a_time
    def decide_batches(self, data_folder: Path, batches: list[dict]) -> list[list[str]]:
        """
        Varias decisiones, cada una con sus recortes, especie y comentario, en una sola escritura. Devuelve lo que quedo de cada una.
        El archivo pesa varios MB: guardarlo una vez por decision tardaba mas de 15 s con veinte. Si dos nombran el mismo recorte, vale la primera.
        """
        tax, want = self.engine.taxonomy(), {}
        for n, b in enumerate(batches):
            b["reviewer"] = (b["reviewer"] or "").strip()
            if not b["reviewer"]:
                raise ReviewError("Escriba su nombre para registrar la revision.")
            b["chosen"] = tax.taxon(b["label"]) if b.get("label") else None
            if b.get("label") and b["chosen"] is None:
                raise ReviewError("Elija una especie de la lista o de las sugerencias.")
            for i in b["ids"]:
                want.setdefault(norm(Path(data_folder) / i), (i, n))
        done = [[] for _ in batches]
        if not want:
            return done
        stamp = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        rows, seen = [], set()

        def fn(records):
            for rec in records:
                for a in ReviewService.animals_of(rec):
                    crop, n = want.get(norm(a.get("roi_filepath", "")), (None, 0))
                    ident = a.get("identificacion") or {}
                    model, b = ident.get("modelo") or {}, batches[n]
                    final = b["chosen"].label if b["chosen"] else model.get("etiqueta")
                    if not crop or crop in seen or not final or (ident.get("revision") or {}).get("etiqueta"):
                        continue
                    decision, origin, comment = "aceptado" if final == model.get("etiqueta") else "corregido", b.get("origin", ""), b.get("comment") or ""
                    ident["revision"] = {"etiqueta": final, "decision": decision, "revisor": b["reviewer"], "fecha": stamp, "origen": origin,
                                         "comentario": comment.strip()}
                    a["identificacion"] = ident
                    if rec.get("animales") and rec.get("roi_detection") and rec["animales"][0] is a:
                        rec["roi_detection"]["identificacion"] = ident
                    seen.add(crop)
                    done[n].append(crop)
                    rows.append(self._row(rec, a, model, final, decision, b["reviewer"], stamp, origin, comment))
            op.note(self.trace_file(data_folder), *rows)

        crops = [Path(data_folder) / i for i, _ in want.values()]
        with operation(self._json(data_folder)) as op:
            op.update(fn, crops=crops if len(crops) <= 20 else ())
            self._trace(data_folder, *rows)
        return done

    @one_at_a_time
    def reopen_many(self, data_folder: Path, ids: list[str], reviewer: str, comment: str, check) -> None:
        """Quita la verificacion de varios recortes en una sola escritura. `check(recorte, revision)` lanza un error si alguno no
        se debe tocar, y entonces no cambia ninguno."""
        want = {norm(Path(data_folder) / i): i for i in ids}
        stamp = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        rows, found = [], set()

        def fn(records):
            for rec in records:
                for a in ReviewService.animals_of(rec):
                    key = norm(a.get("roi_filepath", ""))
                    if key not in want or key in found:
                        continue
                    found.add(key)
                    ident = a.get("identificacion") or {}
                    if not ident.get("revision"):
                        continue
                    check(want[key], ident["revision"])
                    ident.pop("revision")
                    if rec.get("animales") and rec.get("roi_detection") and rec["animales"][0] is a:
                        rec["roi_detection"]["identificacion"] = ident
                    rows.append(self._row(rec, a, ident.get("modelo") or {}, None, "reabierto", reviewer, stamp, "", comment))
            if len(found) < len(want):
                raise ReviewError("Ese recorte no corresponde a un individuo vigente.")
            op.note(self.trace_file(data_folder), *rows)

        if want:
            with operation(self._json(data_folder)) as op:
                op.update(fn)
                self._trace(data_folder, *rows)

    def _row(self, rec: dict, a: dict, model: dict, chosen: str | None, decision: str, reviewer: str, stamp: str, origin: str, comment: str) -> dict:
        tax = self.engine.taxonomy()
        pred = tax.taxon(model["etiqueta"]) if model.get("etiqueta") else None
        fin = tax.taxon(chosen) if chosen else None
        video = Path(rec.get("video_filepath", ""))
        return {
            "fecha_hora": stamp, "revisor": reviewer, "camara": video.parent.parent.name, "video": video.name,
            "animal": a.get("animal_id", 1), "recorte": Path(a.get("roi_filepath", "")).name,
            "prediccion_modelo": pred.nombre_comun if pred else "", "puntaje_modelo": model.get("puntaje", ""),
            "nivel_modelo": model.get("nivel", ""), "decision": decision,
            "etiqueta_final": fin.label if fin else "", "nombre_comun": fin.nombre_comun if fin else "",
            "nombre_cientifico": fin.nombre_cientifico if fin else "", "nivel_final": fin.nivel if fin else "",
            "origen": origin, "comentario": (comment or "").strip(),
        }

    def trace_file(self, data_folder: Path) -> Path:
        return Path(data_folder) / self.cfg.get("review_log", "revision_especies.csv")

    def _trace(self, data_folder: Path, *rows: dict) -> None:
        if not rows:
            return
        path = self.trace_file(data_folder)
        with _lock:
            new = not path.exists()
            with open(path, "a", newline="", encoding="utf-8-sig") as fh:
                w = csv.DictWriter(fh, fieldnames=TRACE_COLUMNS, delimiter=";")
                if new:
                    w.writeheader()
                w.writerows(rows)

    def usage(self, data_folder: Path, uuid: str) -> int:
        """Cuantos recortes de la carpeta tienen esa especie como verificacion final."""
        path = self._json(data_folder)
        if not path.exists():
            return 0
        n = 0
        for rec in detections_json.load(path):
            for a in ReviewService.animals_of(rec):
                rev = (a.get("identificacion") or {}).get("revision") or {}
                n += rev.get("etiqueta", "").split(";", 1)[0] == uuid
        return n

    # ------------------------------------------------------------------ exportacion
    def export_csv(self, data_folder: Path) -> Path:
        """Una fila por recorte, unida a su video, cuadro, fecha y conteo: base para el reporte y el SiB."""
        path = data_folder / self.cfg.get("export_csv", "identificacion_especies.csv")
        rows = list(self.export_rows(data_folder))
        with open(path, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.DictWriter(fh, fieldnames=EXPORT_COLUMNS, delimiter=";", extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)
        return path

    def export_rows(self, data_folder: Path, with_tracks: bool = False, details_cache: dict | None = None):
        """Filas de identificacion_especies.csv (una por recorte). Con with_tracks agrega los cuadros en que se
        vio cada animal (_primer_cuadro, _ultimo_cuadro), el conteo del archivo y su metodo, para la Analitica."""
        tax = self.engine.taxonomy()
        records = detections_json.load(self._json(data_folder)) if self._json(data_folder).exists() else []
        for rec in records:
            video = Path(rec.get("video_filepath", ""))
            count = rec.get("conteo") or {}
            if details_cache is not None:
                details = details_cache.get(str(video))
                if details is None:
                    details = details_cache[str(video)] = media_details(video)
            else:
                details = media_details(video)
            fps = count.get("fps") or details.get("fps")
            for a in ReviewService.animals_of(rec):
                ident = a.get("identificacion") or {}
                model = ident.get("modelo") or {}
                rev = ident.get("revision") or {}
                top = list(zip((model.get("top5") or {}).get("clases", []),
                               (model.get("top5") or {}).get("puntajes", [])))
                pred = tax.taxon(model["etiqueta"]) if model.get("etiqueta") else None
                final = tax.taxon(rev["etiqueta"]) if rev.get("etiqueta") else None
                shown = final or pred
                frame = a.get("frame_number")
                row = {
                    **details,
                    "camara": video.parent.parent.name, "video": video.name, "ruta_video": str(video),
                    "tipo": rec.get("media_type", ""), "fecha_hora_captura": a.get("timestamp", ""),
                    "fuente_fecha": a.get("timestamp_source", ""), "cuadro": frame,
                    "segundo": round(frame / fps, 2) if fps and frame else "",
                    "animal": a.get("animal_id", 1), "recorte": a.get("roi_filepath", ""),
                    "individuos_video": count.get("individuos_revisado") or count.get("individuos_modelo") or "",
                    "pais": model.get("pais", ""), "umbral": model.get("umbral", ""),
                    "prediccion_modelo": pred.nombre_comun if pred else "",
                    "puntaje_modelo": model.get("puntaje", ""), "nivel_modelo": model.get("nivel", ""),
                    "fuente_modelo": model.get("fuente", ""),
                    "estado": ("sin_clasificar" if not model.get("top5") else
                               "pendiente" if not rev else rev.get("decision", "")),
                    "revisor": rev.get("revisor", ""), "fecha_revision": rev.get("fecha", ""),
                    "version_modelo": (model.get("top5") or {}).get("version_modelo", ""),
                    "vistas_modelo": (model.get("top5") or {}).get("vistas", 1) if model.get("top5") else "",
                    "modelo_en_blanco": round(blank_of(model["top5"]), 4) if model.get("top5") else "",
                }
                for i, (c, s) in enumerate(top[:5], start=1):
                    row[f"top{i}"] = Taxon.parse(c).nombre_comun
                    row[f"p{i}"] = round(float(s), 4)
                if shown:
                    row.update({"clase": shown.clase, "orden": shown.orden, "familia": shown.familia,
                                "genero": shown.genero, "especie": shown.especie,
                                "nombre_cientifico": shown.nombre_cientifico,
                                "nombre_comun": shown.nombre_comun, "nivel": shown.nivel,
                                "origen_taxon": shown.origen})
                if with_tracks:
                    row.update({"_primer_cuadro": a.get("primer_frame"), "_ultimo_cuadro": a.get("ultimo_frame"),
                                "_conteo_metodo": count.get("metodo", ""),
                                "_conteo_revisado": count.get("individuos_revisado"),
                                "_conteo_modelo": count.get("individuos_modelo"),
                                "_fps": fps, "_bbox": a.get("megadetector_bbox"),
                                "_origen_animal": a.get("origen", "")})
                yield row

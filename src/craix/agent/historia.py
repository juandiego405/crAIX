"""
Linea de tiempo de la campaña: que se hizo, quien lo aprobo, sobre que archivos y que se deshizo.

Solo lee. Junta lo que ya queda escrito en otra parte: revision_humana.csv, revision_especies.csv, la bitacora del agente, el resumen de la
deteccion, la fecha de cada identificacion y el historial de la ficha de Analitica. No guarda nada ni cambia esos registros.
Una aprobacion en bloque es UN hecho con todos sus archivos; las decisiones de a una, seguidas y de la misma persona, tambien se juntan.
"""

from __future__ import annotations

import csv
import datetime as dt
import functools
import os
import re
import threading
import unicodedata
from collections import Counter
from pathlib import Path

import cv2

from ..ecology import store as eco_store
from ..review.service import ReviewService
from ..review.trace import ReviewLog
from ..storage import detections_json as D
from ..storage import rutas
from ..storage.operaciones import csv_lock
from ..storage.roi import read_image
from .campaign import PLAN
from .policy import AI_PREFIX, AgentError
from .proposals import KINDS
from .store import AgentStore

GAP = dt.timedelta(minutes=10)                           # decisiones de a una, seguidas: un solo hecho
PID = re.compile(r"\bP-\d+\b")
WHERE = {"con_animales": "Con animales", "sin_animales": "Sin animales"}
# fase (lo que se filtra) -> nombre en pantalla
PHASES = {"deteccion": "Detecciones", "especies": "Especies", "propuestas": "Propuestas de INGA", "comportamiento": "Comportamiento",
          "proceso": "Procesamiento", "documentos": "Documentos", "campana": "Datos de la campaña"}
JOBS = {"deteccion": "buscar animales", "reanalisis": "volver a mirar los vacíos", "especies": "identificar especies", "campana": "procesar la campaña",
        "plan": "un proceso por pasos"}
PENDING = {"pendiente": "pendiente", "aprobada": "aprobada", "aplicada": "aplicada", "rechazada": "rechazada", "retirada": "retirada", "obsoleta": "sin efecto", "deshecha": "deshecha"}


def _plain(s) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", str(s or "").lower()) if not unicodedata.combining(c))


def _when(s: str) -> dt.datetime:
    try:
        d = dt.datetime.fromisoformat(str(s).strip())
        return d.astimezone().replace(tzinfo=None) if d.tzinfo else d
    except ValueError:
        return dt.datetime.min


def _n(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _name(path) -> str:
    return re.split(r"[\\/]", str(path or ""))[-1]


def _who(name: str, role: str = "") -> dict:
    name = (name or "").strip()
    if role == "ia" or name.startswith(AI_PREFIX):
        return {"quien": "INGA", "rol": "ia", "modelo": name.removeprefix(AI_PREFIX)}
    if role == "craix" or name == "crAIX":
        return {"quien": "crAIX", "rol": "craix", "modelo": ""}
    return {"quien": name or "Sin nombre", "rol": "persona", "modelo": ""}


class _Where:
    """Donde esta hoy cada archivo y cada recorte: los registros guardan la ruta del dia en que se decidio, y los archivos se mueven."""

    def __init__(self, folder: Path, records: list[dict], name_of):
        self.folder, self.files, self.crops, self.at, self.model = folder, {}, {}, {}, []
        for rec in records:
            video = rutas.rel(folder, rec.get("video_filepath") or "x")
            if not video:
                continue
            cam, file, mine = Path(rec["video_filepath"]).parent.parent.name, _name(video), []
            for a in [*ReviewService.animals_of(rec), *(rec.get("animales_eliminados") or [])]:
                crop = rutas.rel(folder, a.get("roi_filepath") or "x")
                if not crop:
                    continue
                ident, model = a.get("identificacion") or {}, (a.get("identificacion") or {}).get("modelo") or {}
                it = {"id": video, "recorte": crop, "nombre": file, "camara": cam, "mini": crop, "animal": a.get("animal_id", 1),
                      "especie": name_of((ident.get("revision") or {}).get("etiqueta") or model.get("etiqueta"))}
                self.crops[cam, _name(crop).lower()] = self.at[crop.lower()] = it
                if "eliminado" not in a:
                    mine.append(it)
                    if when := (model.get("top5") or {}).get("fecha"):
                        self.model.append((_when(when), it, model.get("puntaje"), name_of(model.get("etiqueta"))))
            self.files[cam, file.lower()] = self.at[video.lower()] = {"id": video, "recorte": "", "nombre": file, "camara": cam,
                "mini": mine[0]["mini"] if mine else video, "especie": ", ".join(dict.fromkeys(i["especie"] for i in mine if i["especie"]))}

    def file(self, cam: str, name: str, path: str = "") -> dict:
        if it := self.files.get((cam, name.lower())):
            return dict(it)
        rel = (rutas.rel(self.folder, path) if path else None) or "/".join(re.split(r"[\\/]", path)[-3:])
        return {"id": rel or name, "recorte": "", "nombre": name, "camara": cam, "mini": rel, "especie": ""}

    def crop(self, cam: str, crop: str, video: str) -> dict:
        return dict(self.crops.get((cam, crop.lower())) or {**self.file(cam, video), "recorte": ""})

    def any(self, rel: str) -> dict:
        rel = str(rel or "").replace("\\", "/")
        if it := self.at.get(rel.lower()):
            return dict(it)
        parts = rel.split("/")
        cam = parts[-3] if len(parts) > 2 else parts[0] if len(parts) > 1 else ""
        return dict(self.crops.get((cam, parts[-1].lower())) or self.file(cam, parts[-1], rel))


class _Build:
    def __init__(self, folder: Path, settings, name_of, action_name):
        self.folder, self.action_name, self.out = folder, action_name, []
        out = settings.output
        path = folder / out["detections_json"]
        self.where = _Where(folder, D.load(path) if path.exists() or D.database(path).exists() else [], name_of)
        self.props = AgentStore(folder).proposals()
        self.in_csv: set[str] = set()                    # propuestas cuya decision ya sale de las tablas: no se repiten
        self.of: dict[str, dict] = {}                    # (tabla, fila) -> hecho, para enlazar lo deshecho con lo que deshace
        self.detections(folder / out["review_log"])
        self.species(folder / settings.section("species").get("review_log", "revision_especies.csv"))
        self.runs(folder / out["summary_csv"])
        self.classified()
        self.log()
        self.ficha()
        self.links()
        self.out.sort(key=lambda e: (e["_t"], e["id"]), reverse=True)

    # ------------------------------------------------------------------ piezas
    def event(self, eid: str, when: dt.datetime, who: dict, fase: str, accion: str, **kw) -> dict:
        e = {"id": eid, "_t": when, "_fin": when, **who, "fase": fase, "accion": accion, "bloque": False, "titulo": "", "nota": "", "items": [],
             "relacionados": [], "propuestas": set(), **kw}
        self.out.append(e)
        return e

    def near(self, key: str, when: dt.datetime) -> dict | None:
        """El hecho anterior de la misma fuente, si este es su continuacion."""
        last = self.last if getattr(self, "last", None) else None
        return last[1] if last and last[0] == key and dt.timedelta(0) <= when - last[1]["_fin"] <= GAP else None

    def add(self, key: str, e: dict, when: dt.datetime, join: bool) -> None:
        e["_fin"] = when
        self.last = (key, e) if join else None

    @staticmethod
    def _notes(e: dict, text: str) -> None:
        text = (text or "").strip()
        e["propuestas"].update(PID.findall(text))
        if text and text not in ("aprobacion en bloque",) and text not in e.setdefault("_notas", []):
            e["_notas"].append(text)

    # ------------------------------------------------------------------ Revisar
    def detections(self, path: Path) -> None:
        rows, latest, self.last, groups = ReviewLog(path).read(), {}, None, {}
        for n, r in enumerate(rows, 1):
            when, decision, final = _when(r["fecha_hora"]), r["decision"], r.get("clasificacion_final") or ""
            moved = decision == "corregido" and final != r.get("clasificacion_modelo")
            accion = {"aprobado": "aprobar", "deshecho": "deshacer", "reabierto": "deshacer"}.get(decision, "corregir")
            lote = f"{r['lote']}|{decision}|{r['fecha_hora'] if decision == 'deshecho' else ''}" if r.get("lote") else ""
            key = f"{r['revisor']}|{decision}|{final if moved else ''}|{moved}"
            e = groups.get(lote) if lote else self.near(key, when)
            if e is None:
                e = self.event(f"D{n}", when, _who(r["revisor"]), "deteccion", accion, bloque=bool(lote) and decision == "aprobado", _tipo=(decision, final, moved))
                if lote:
                    groups[lote] = e
            self.add(key, e, when, not lote)
            it = self.where.file(r["camara"], r["archivo"], r.get("ruta_nueva") or "")
            counts = (r.get("conteo_modelo") or "", r.get("conteo_final") or "")
            it |= {"hora": r["fecha_hora"], "estado": "vigente", "comentario": "" if r.get("lote") else r.get("comentario", ""),
                   "antes": WHERE.get(r.get("clasificacion_modelo"), ""), "despues": WHERE.get(final, final),
                   "detalle": f"{counts[0]} → {counts[1]} individuos" if all(counts) and counts[0] != counts[1] else ""}
            e["items"].append(it)
            self._notes(e, r.get("comentario", "") if decision != "deshecho" else "")
            self.of["D", n] = (e, it)
            old, new = (os.path.normcase(os.path.normpath(r.get(k) or r["archivo"])) for k in ("ruta_anterior", "ruta_nueva"))
            if decision == "deshecho":
                for x in (r.get("deshace") or "").split(","):
                    if x.strip().isdigit() and ("D", int(x)) in self.of:
                        was, its = self.of["D", int(x)]
                        its["estado"] = "deshecho"
                        self.link(e, was)
                latest.pop(old, None)
                continue
            if before := latest.pop(old, None):
                before[1]["estado"] = "deshecho" if decision == "reabierto" else "cambiado"
                if decision == "reabierto":
                    self.link(e, before[0])
            latest[new] = (e, it)
        for e in self.out:
            n, (decision, final, moved) = len(e["items"]), e["_tipo"]
            files = _n(n, "archivo", "archivos")
            e["titulo"] = {"aprobado": f"Aprobó {files}", "deshecho": f"Deshizo {_n(n, 'decisión', 'decisiones')} de Revisar",
                           "reabierto": f"Dejó {files} otra vez por revisar"}.get(decision) or (
                f"Movió {files} a «{WHERE.get(final, final)}»" if moved else f"Corrigió el conteo de {files}")

    # ------------------------------------------------------------------ Especies
    def species(self, path: Path) -> None:
        if not path.exists():
            return
        with csv_lock, open(path, newline="", encoding="utf-8-sig") as fh:
            rows = list(csv.DictReader(fh, delimiter=";"))
        ops = Counter(self._op(r) for r in rows)
        latest, self.last, groups, mine = {}, None, {}, []
        for n, r in enumerate(rows, 1):
            when, decision, origin = _when(r["fecha_hora"]), r["decision"], r.get("origen") or ""
            label = r.get("nombre_comun") or r.get("nombre_cientifico") or ""
            many = ops[self._op(r)] > 1
            accion = {"aceptado": "aprobar", "corregido": "corregir", "reabierto": "deshacer", "individuo_quitado": "quitar",
                      "individuo_agregado": "agregar", "individuo_restaurado": "deshacer"}.get(decision, "corregir")
            key = f"{r['revisor']}|{decision}|{label if decision == 'corregido' else ''}"
            group = f"{self._op(r)}|{key}" if many else ""
            e = groups.get(group) if many else self.near(key, when)
            if e is None:
                e = self.event(f"E{n}", when, _who(r["revisor"]), "especies", accion, _tipo=(decision, label),
                               bloque=origin == "aceptacion_en_bloque" or many and origin == "propuesta_agente" and decision in ("aceptado", "corregido"))
                mine.append(e)
                if many:
                    groups[group] = e
            self.add(key, e, when, not many)
            it = self.where.crop(r["camara"], r.get("recorte") or "", r.get("video") or "")
            score = r.get("puntaje_modelo") or ""
            it |= {"hora": r["fecha_hora"], "estado": "vigente", "comentario": r.get("comentario", ""), "animal": r.get("animal") or "",
                   "antes": r.get("prediccion_modelo") or "", "despues": label, "especie": label or it.get("especie") or r.get("prediccion_modelo") or "", "detalle": ""}
            try:
                it["confianza"] = round(float(score), 3)
            except ValueError:
                pass
            e["items"].append(it)
            self._notes(e, r.get("comentario", ""))
            crop = (r["camara"], (r.get("recorte") or f"{r.get('video')}#{r.get('animal')}").lower())
            if before := latest.pop(crop, None):
                before[1]["estado"] = "deshecho" if accion == "deshacer" else "cambiado"
                if accion == "deshacer":
                    self.link(e, before[0])
            if accion != "deshacer":
                latest[crop] = (e, it)
        for e in mine:
            n, (decision, label) = len(e["items"]), e["_tipo"]
            crops, animals = _n(n, "recorte", "recortes"), _n(n, "individuo", "individuos")
            e["titulo"] = {"aceptado": f"Aceptó la especie de {crops}", "corregido": f"Corrigió {crops} a {label}" if label else f"Corrigió la especie de {crops}",
                           "reabierto": f"Quitó la confirmación de {crops}", "individuo_quitado": f"Quitó {animals}",
                           "individuo_agregado": f"Agregó {animals}", "individuo_restaurado": f"Devolvió {animals} que se había quitado"}.get(decision, f"{decision}: {crops}")

    @staticmethod
    def _op(r: dict) -> str:
        """Las filas de una misma escritura. Las campañas anteriores no tenian la columna: misma persona, mismo segundo."""
        op = (r.get("operacion") or "").rpartition("-")[0]
        return op or f"{r['fecha_hora']}|{r['revisor']}"

    # ------------------------------------------------------------------ lo que hizo crAIX
    def runs(self, path: Path) -> None:
        if not path.exists():
            return
        with open(path, newline="", encoding="utf-8-sig") as fh:
            rows = list(csv.DictReader(fh, delimiter=";"))
        by: dict[str, list] = {}
        for r in rows:
            by.setdefault(r.get("fecha_ejecucion") or "", []).append(r)
        num = lambda r, *ks: sum(int(float(r.get(k) or 0)) for k in ks)                                                      # noqa: E731
        for stamp, rs in by.items():
            total, found = sum(num(r, "videos_procesados", "imagenes_procesadas") for r in rs), sum(num(r, "videos_con_animales", "imagenes_con_animales") for r in rs)
            errors = sum(num(r, "errores") for r in rs)
            self.event("R" + re.sub(r"\W", "", stamp), _when(stamp), _who("crAIX") | {"modelo": "MegaDetector"}, "proceso", "proceso", titulo=f"Buscó animales en {_n(total, 'archivo', 'archivos')}",
                       nota=f"{found} con animales" + (f" · {_n(errors, 'error', 'errores')}" if errors else ""), _total=total,
                       items=[{"id": "", "recorte": "", "mini": "", "nombre": r.get("camara", ""), "camara": r.get("camara", ""), "hora": stamp, "estado": "vigente",
                               "detalle": f"{num(r, 'videos_procesados', 'imagenes_procesadas')} archivos · {num(r, 'videos_con_animales', 'imagenes_con_animales')} con animales"} for r in rs])

    def classified(self) -> None:
        self.last = None
        for n, (when, it, score, label) in enumerate(sorted(self.where.model, key=lambda x: x[0]), 1):
            e = self.near("m", when) or self.event(f"M{when:%Y%m%d%H%M%S}", when, _who("crAIX") | {"modelo": "SpeciesNet"}, "proceso", "proceso")
            self.add("m", e, when, True)
            e["items"].append({**it, "hora": f"{when:%Y-%m-%d %H:%M:%S}", "estado": "vigente", "especie": label, "detalle": "", **({"confianza": score} if score is not None else {})})
            e["titulo"] = f"Propuso la especie de {_n(len(e['items']), 'recorte', 'recortes')}"

    # ------------------------------------------------------------------ bitacora del agente
    def log(self) -> None:
        for e in self.out:
            self.in_csv |= e["propuestas"]
        self.last = None
        for n, r in enumerate(AgentStore(self.folder).history(), 1):
            if made := getattr(self, "_ev_" + str(r.get("evento")), None):
                made(f"B{n}", _when(r.get("fecha")), r)

    def _grouped(self, eid: str, when: dt.datetime, r: dict, who: dict, fase: str, accion: str, title, items: list[dict], note: str = "") -> dict:
        key = f"{r['evento']}|{who['quien']}|{who['modelo']}|{note if r['evento'] in ('rechazada', 'retirada') else ''}"
        e = self.near(key, when) or self.event(eid, when, who, fase, accion, _veces=0)
        self.add(key, e, when, True)
        e["_veces"] += 1
        e["items"] += [{"hora": f"{when:%Y-%m-%d %H:%M:%S}", "estado": "vigente", "detalle": "", **i} for i in items]
        e["titulo"] = title(e["_veces"])
        self._notes(e, note)
        return e

    def _of_proposal(self, pid: str) -> list[dict]:
        p = self.props.get(pid) or {}
        d = p.get("datos") or {}
        ids = d.get("recortes") or d.get("archivos") or ([p["archivo"]] if p.get("archivo") else [])
        name = (d.get("nombre_comun") or d.get("especie") or "") if isinstance(d.get("nombre_comun") or d.get("especie") or "", str) else ""
        state = PENDING.get(p.get("estado"), "")
        return [{**self.where.any(i if isinstance(i, str) else ""), "propuesta": pid, "detalle": f"{p.get('titulo') or KINDS.get(p.get('tipo'), '')}{f': {name}' if name else ''} · {state}",
                 "comentario": p.get("justificacion") or ""} for i in ids]

    def _ev_propuesta(self, eid, when, r):
        e = self._grouped(eid, when, r, _who(r["quien"], "ia"), "propuestas", "propuesta", lambda n: f"Dejó {_n(n, 'propuesta', 'propuestas')} para que alguien decida", self._of_proposal(r["propuesta"]))
        e["propuestas"].add(r["propuesta"])

    def _ev_aprobada(self, eid, when, r):
        if r["propuesta"] in self.in_csv:                # ya sale con sus archivos en Detecciones o Especies
            return
        e = self._grouped(eid, when, r, _who(r["quien"]), "propuestas", "aprobar", lambda n: f"Aprobó {_n(n, 'propuesta', 'propuestas')} de INGA", self._of_proposal(r["propuesta"]))
        e["propuestas"].add(r["propuesta"])
        e["bloque"] = e["_veces"] > 1 and when == e["_t"]

    def _ev_rechazada(self, eid, when, r):
        verb = "Retiró" if r["evento"] == "retirada" else "Rechazó"
        e = self._grouped(eid, when, r, _who(r["quien"]), "propuestas", "rechazar", lambda n: f"{verb} {_n(n, 'propuesta', 'propuestas')}", self._of_proposal(r["propuesta"]), r.get("motivo") or "")
        e["propuestas"].add(r["propuesta"])
    _ev_retirada = _ev_rechazada

    def _ev_vuelve(self, eid, when, r):
        e = self._grouped(eid, when, r, _who(r["quien"]), "propuestas", "propuesta", lambda n: f"Devolvió {_n(n, 'propuesta', 'propuestas')} a Decisiones", self._of_proposal(r["propuesta"]))
        e["propuestas"].add(r["propuesta"])

    def _ev_deshecha(self, eid, when, r):
        if r["propuesta"] in self.in_csv:
            return
        e = self._grouped(eid, when, r, _who(r["quien"]), "propuestas", "deshacer", lambda n: f"Deshizo {_n(n, 'propuesta aplicada', 'propuestas aplicadas')}", self._of_proposal(r["propuesta"]))
        e["propuestas"].add(r["propuesta"])

    def _ev_revisado_sin_hallazgos(self, eid, when, r):
        ids = r.get("archivos") or []
        self._grouped(eid, when, r, _who(r["quien"], "ia"), "deteccion", "mirar", lambda n: "Miró archivos y no encontró nada que cambiar", [self.where.any(i) for i in ids], r.get("nota") or "")

    def _ev_trabajo(self, eid, when, r):
        what = JOBS.get(r.get("tipo"), PLAN.get(r.get("tipo"), r.get("tipo") or ""))
        cams = r.get("camaras") or []
        self.event(eid, when, _who(r["quien"], "ia"), "proceso", "proceso", titulo=f"Puso en marcha {what}" if r.get("tipo") == "plan" else f"Pidió {what}",
                   nota=f"{_n(len(cams), 'cámara', 'cámaras')}: {', '.join(map(str, cams[:12]))}" if cams else "", _cams=cams)

    def _ev_trabajo_error(self, eid, when, r):
        self.event(eid, when, _who("crAIX"), "proceso", "aviso", titulo="Un procesamiento no terminó" if r["evento"].endswith("error") else "Se detuvo un procesamiento", nota=r.get("mensaje") or "")
    _ev_trabajo_cancelado = _ev_trabajo_error

    def _ev_revision_directa(self, eid, when, r):
        steps = {"deteccion": "las detecciones", "especies": "las especies"}
        self.event(eid, when, _who(r["quien"], "ia"), "propuestas", "mirar", titulo=f"Revisó {' y '.join(steps.get(s, str(s)) for s in r.get('etapas') or ['la campaña'])}",
                   nota=f"{_n(r.get('imagenes') or 0, 'imagen mirada', 'imágenes miradas')} · {_n(r.get('propuestas') or 0, 'propuesta', 'propuestas')}", _cams=r.get("camaras") or [])

    def _ev_comportamiento(self, eid, when, r):
        done = r.get("hechos")
        done = len(done) if isinstance(done, (list, dict)) else done or 0
        self.event(eid, when, _who(r["quien"], "ia"), "comportamiento", "mirar", titulo=f"Analizó el comportamiento en {_n(done, 'video', 'videos')}", nota=r.get("mensaje") or "")

    def _ev_comportamiento_propuesto(self, eid, when, r):
        self._grouped(eid, when, r, _who(r["quien"], "ia"), "comportamiento", "propuesta", lambda n: f"Describió el comportamiento de {_n(n, 'video', 'videos')}", self._video(r))

    def _video(self, r: dict) -> list[dict]:
        seen = r.get("conductas") or []
        return [{**self.where.any(r.get("archivo")), "detalle": ", ".join(map(str, seen)).replace("_", " ")}]

    def _ev_comportamiento_revisado(self, eid, when, r):
        fixed = r.get("estado") == "corregido"
        verb = "Corrigió" if fixed else "Confirmó"
        e = self._grouped(eid, when, {**r, "evento": r["evento"] + verb}, _who(r["quien"]), "comportamiento", "corregir" if fixed else "aprobar",
                          lambda n: f"{verb} el comportamiento de {_n(n, 'video', 'videos')}", self._video(r))
        e["accion"] = "corregir" if fixed else "aprobar"

    def _ev_comportamiento_elegido(self, eid, when, r):
        self._grouped(eid, when, r, _who(r["quien"]), "comportamiento", "corregir", lambda n: f"Eligió entre dos análisis de {_n(n, 'video', 'videos')}", self._video(r))

    def _ev_comportamiento_eliminado(self, eid, when, r):
        self._grouped(eid, when, r, _who(r["quien"]), "comportamiento", "quitar", lambda n: f"Eliminó el análisis de {_n(n, 'video', 'videos')}", self._video(r))

    def _ev_comportamiento_deshecho(self, eid, when, r):
        verb = "Rehizo" if r["evento"].endswith("rehecho") else "Deshizo"
        self._grouped(eid, when, r, _who(r["quien"]), "comportamiento", "deshacer", lambda n: f"{verb} {_n(n, 'decisión', 'decisiones')} de comportamiento", self._video(r))
    _ev_comportamiento_rehecho = _ev_comportamiento_deshecho

    def _ev_documento_creado(self, eid, when, r):
        file = _name(r.get("archivo"))
        who = _who(r["quien"])
        self.event(eid, when, who, "documentos", "documento", titulo=f"{'Editó' if r['evento'] == 'archivo_editado' else 'Creó'} el archivo {file}", _archivo=r.get("archivo") or "")
    _ev_archivo_editado = _ev_documento_creado

    def _ev_accion(self, eid, when, r):
        self.event(eid, when, _who(r["quien"]), "campana", "ajuste", titulo=self.action_name(r.get("accion") or ""))

    def _ev_auditoria(self, eid, when, r):
        self.event(eid, when, _who(r["quien"], "ia"), "propuestas", "mirar", titulo=f"Hizo un control de calidad con {_n(r.get('muestra') or 0, 'archivo', 'archivos')}")

    def _ev_regla_aprendida(self, eid, when, r):
        what = {"regla_aprendida": "Aprendió una regla", "regla_encendida": "Encendió una regla", "regla_apagada": "Apagó una regla"}[r["evento"]]
        self.event(eid, when, _who(r["quien"]), "propuestas", "ajuste", titulo=what, nota=" → ".join(map(str, r["par"])) if isinstance(r.get("par"), list) else str(r.get("par") or ""))
    _ev_regla_encendida = _ev_regla_apagada = _ev_regla_aprendida

    def _ev_pais_corregido(self, eid, when, r):
        self.event(eid, when, _who("crAIX"), "especies", "ajuste", titulo=f"Recalculó {_n(r.get('recortes') or 0, 'recorte', 'recortes')} con el país correcto")

    def _ev_revision_completa(self, eid, when, r):
        self.event(eid, when, _who(r["quien"]), "propuestas", "ajuste", titulo=f"{'Encendió' if r.get('activa') else 'Apagó'} la revisión completa con IA")

    # ------------------------------------------------------------------ ficha de Analitica
    def ficha(self) -> None:
        try:
            past = eco_store.load(self.folder).get("historial") or []
        except ValueError:
            return
        self.last, seen = None, Counter()
        for h in past:
            stamp, when = str(h.get("fecha") or ""), _when(h.get("fecha") or "")
            seen[stamp] += 1
            who = _who(h.get("autor") or "crAIX")
            e = self.near(who["quien"], when) or self.event("F" + re.sub(r"\W", "", stamp) + f"-{seen[stamp]}", when, who, "campana", "ajuste", _cambios=[])
            self.add(who["quien"], e, when, True)
            e["_cambios"].append(str(h.get("cambio") or ""))
            n = len(e["_cambios"])
            e["titulo"], e["nota"] = ("Cambió los datos de la campaña", e["_cambios"][0]) if n == 1 else (f"Hizo {n} cambios en los datos de la campaña", "")

    # ------------------------------------------------------------------ lo que esta relacionado
    @staticmethod
    def link(a: dict, b: dict) -> None:
        for x, y, how in ((a, b, "deshace"), (b, a, "deshecho_en")):
            if x is not y and not any(r["id"] == y["id"] for r in x["relacionados"]):
                x["relacionados"].append({"id": y["id"], "como": how})

    def links(self) -> None:
        by: dict[str, list[dict]] = {}
        for e in self.out:
            for pid in e["propuestas"]:
                by.setdefault(pid, []).append(e)
        for same in by.values():
            origin = [e for e in same if e["accion"] == "propuesta"]
            for a in origin:
                for b in same:
                    if a is not b and b["accion"] != "propuesta":
                        for x, y, how in ((a, b, "decidida_en"), (b, a, "propuesta_en")):
                            if not any(r["id"] == y["id"] for r in x["relacionados"]):
                                x["relacionados"].append({"id": y["id"], "como": how})


class Historia:
    """Una por crAIX. Recuerda las dos ultimas campañas y las vuelve a leer solo si algun registro cambio."""

    def __init__(self, settings, engine, action_name=lambda n: n):
        self.settings, self.engine, self.action_name = settings, engine, action_name
        self._made: dict[str, tuple] = {}
        self._lock = threading.Lock()

    def _sign(self, folder: Path) -> tuple:
        out = self.settings.output
        js = folder / out["detections_json"]
        files = [js, D.database(js), Path(f"{D.database(js)}-wal"), folder / out["review_log"], folder / out["summary_csv"],
                 folder / self.settings.section("species").get("review_log", "revision_especies.csv"),
                 AgentStore(folder).root / "bitacora.jsonl", AgentStore(folder).root / "propuestas.json", eco_store.path_of(folder)]
        sign = []
        for f in files:
            try:
                st = f.stat()
                sign.append((st.st_mtime_ns, st.st_size))
            except OSError:
                sign.append(None)
        return tuple(sign)

    def _name_of(self, label: str | None) -> str:
        t = self.engine.taxonomy().taxon(label) if label else None
        return (t.nombre_comun or t.nombre_cientifico) if t else ""

    def events(self, folder: Path) -> list[dict]:
        key = os.path.normcase(str(folder))
        with self._lock:
            sign, made = self._sign(folder), self._made.get(key)
            if made and made[0] == sign:
                return made[1]
            out = _Build(folder, self.settings, functools.lru_cache(None)(self._name_of), self.action_name).out
            self._made.pop(key, None)
            self._made[key] = (sign, out)
            while len(self._made) > 2:
                self._made.pop(next(iter(self._made)))
            return out

    # ------------------------------------------------------------------ consultas
    @staticmethod
    def _hit(i: dict, q: str, cam: str, file: str) -> bool:
        if cam and i.get("camara") != cam:
            return False
        if file and file not in (i.get("id", "").lower(), i.get("recorte", "").lower(), i.get("nombre", "").lower()):
            return False
        return not q or q in _plain(" ".join(str(i.get(k) or "") for k in ("nombre", "camara", "especie", "antes", "despues", "propuesta", "comentario", "detalle")))

    def find(self, folder: Path, persona="", fase="", camara="", buscar="", archivo="", desde="", hasta="", bloque=False, deshecho=False, hecho="") -> list[tuple[dict, list[dict]]]:
        """(hecho, sus archivos que cumplen). Un hecho entra si el mismo o alguno de sus archivos cumple todo lo pedido."""
        if fase and fase not in PHASES:
            raise AgentError(f"Fase desconocida: {fase}. Opciones: {', '.join(PHASES)}.")
        q, file, out = _plain(buscar.strip()), archivo.strip().replace("\\", "/").lower(), []
        person = _plain(persona.strip())
        near = {hecho, *(r["id"] for r in self.one(folder, hecho)["relacionados"])} if hecho else None      # un hecho y los que tienen que ver con el
        for e in self.events(folder):
            if near and e["id"] not in near:
                continue
            day = f"{e['_t']:%Y-%m-%d}"
            if person and person != _plain(e["quien"]) or fase and fase != e["fase"] or desde and day < desde or hasta and day > hasta or bloque and not e["bloque"]:
                continue
            if deshecho and e["accion"] != "deshacer" and not any(i["estado"] == "deshecho" for i in e["items"]):
                continue
            own = not file and (not camara or camara in map(str, e.get("_cams", ()))) and (
                not q or q in _plain(f"{e['quien']} {e['modelo']} {e['titulo']} {e['nota']} {' '.join(e['propuestas'])} {' '.join(e.get('_notas', ()))}"))
            hits = e["items"] if own and not camara else [i for i in e["items"] if self._hit(i, q, camara, file)]
            if own and e["items"] and camara and not hits:
                continue
            if hits or own:
                out.append((e, hits))
        return out

    @staticmethod
    def public(e: dict, hits: list[dict], thumbs: int = 6) -> dict:
        items = e["items"]
        states = Counter(i["estado"] for i in items)
        species = Counter(i["despues"] or i.get("especie") or "" for i in items) if e["fase"] == "especies" else Counter()
        species.pop("", None)
        cams = list(dict.fromkeys([i["camara"] for i in items if i.get("camara")] or map(str, e.get("_cams", ()))))
        return {**{k: e[k] for k in ("id", "quien", "rol", "modelo", "fase", "accion", "bloque", "titulo", "relacionados")},
                "fecha": f"{e['_t']:%Y-%m-%d %H:%M:%S}", "fin": f"{e['_fin']:%Y-%m-%d %H:%M:%S}", "total": len(items), "coinciden": len(hits),
                "deshechos": states["deshecho"], "cambiados": states["cambiado"], "camaras": cams[:40], "especies": dict(species.most_common(6)),
                "propuestas": sorted(e["propuestas"])[:40], "nota": e["nota"] or (e.get("_notas") or [""])[0][:400], "cambios": e.get("_cambios", [])[:200] if len(e.get("_cambios", ())) > 1 else [],
                "minis": [{k: i.get(k) or "" for k in ("id", "recorte", "mini", "nombre", "especie")} for i in hits if i.get("mini")][:thumbs]}

    def timeline(self, folder: Path, limite: int = 40, pos: int = 0, **filters) -> dict:
        found, every = self.find(folder, **filters), self.events(folder)
        part = found[pos:pos + limite]
        hours: dict[str, Counter] = {}
        for e, _ in found:
            hours.setdefault(f"{e['_t']:%Y-%m-%dT%H}", Counter())[e["rol"]] += 1
        names = {e["id"]: e for e in every} if any(e["relacionados"] for e, _ in part) else {}
        out = [self.public(e, hits) for e, hits in part]
        for e in out:
            e["relacionados"] = [{**r, "titulo": names[r["id"]]["titulo"], "quien": names[r["id"]]["quien"], "fecha": f"{names[r['id']]['_t']:%Y-%m-%d %H:%M}"}
                                 for r in e["relacionados"][:12]]
        people: dict[str, dict] = {}
        for e in every:
            p = people.setdefault(e["quien"], {"nombre": e["quien"], "rol": e["rol"], "hechos": 0})
            p["hechos"] += 1
        return {"total": len(found), "de": len(every), "siguiente": pos + limite if pos + limite < len(found) else None, "hechos": out,
                "horas": [[h, c["persona"], c["ia"], c["craix"]] for h, c in sorted(hours.items())],
                "personas": sorted(people.values(), key=lambda p: (("persona", "ia", "craix").index(p["rol"]), -p["hechos"])),
                "fases": {k: PHASES[k] for k in PHASES if any(e["fase"] == k for e in every)},
                "camaras": sorted({i["camara"] for e in every for i in e["items"] if i.get("camara")}),
                "resumen": self._summary(found)}

    @staticmethod
    def _summary(found: list) -> dict:
        """Lo aprobado que sigue vigente, contado por archivo y por recorte: decidir dos veces lo mismo no suma dos."""
        ok, bulk, undone = set(), set(), 0
        for e, hits in found:
            if e["fase"] not in ("deteccion", "especies"):
                continue
            undone += sum(i["estado"] == "deshecho" for i in hits)
            if e["accion"] in ("aprobar", "corregir"):
                for i in hits:
                    if i["estado"] == "vigente":
                        (key := (e["fase"], i.get("recorte") or i["id"], i.get("animal", "")))
                        ok.add(key)
                        if e["bloque"]:
                            bulk.add(key)
        return {"vigentes": len(ok), "en_bloque": len(bulk), "deshechas": undone}

    def one(self, folder: Path, eid: str) -> dict:
        e = next((e for e in self.events(folder) if e["id"] == eid), None)
        if e is None:
            raise AgentError("Ese hecho ya no está en la línea de tiempo. Actualícela.")
        return e

    def detail(self, folder: Path, eid: str, limite: int = 60, pos: int = 0, camara="", buscar="", archivo="") -> dict:
        """El listado completo de un hecho, por partes."""
        e, q = self.one(folder, eid), _plain(buscar.strip())
        hits = [i for i in e["items"] if self._hit(i, q, camara, archivo.strip().replace("\\", "/").lower())]
        return {"id": eid, "total": len(hits), "de": len(e["items"]), "siguiente": pos + limite if pos + limite < len(hits) else None, "items": hits[pos:pos + limite]}

    # ------------------------------------------------------------------ para INGA
    def tell(self, folder: Path, evento: str = "", limite: int = 20, pos: int = 0, **filters) -> dict:
        """Lo mismo, en corto: sin imagenes ni rutas repetidas. Cada hecho lleva el enlace que lo abre en la pantalla."""
        def short(e: dict, hits: list) -> dict:
            p = self.public(e, hits, 0)
            keep = {k: p[k] for k in ("id", "fecha", "quien", "modelo", "fase", "titulo", "total", "deshechos", "cambiados", "especies", "propuestas", "nota") if p[k]}
            return {**keep, "en_bloque": p["bloque"], "camaras": p["camaras"][:12], **({"archivos_que_coinciden": p["coinciden"]} if p["coinciden"] != p["total"] else {}),
                    **({"relacionados": [r["id"] for r in p["relacionados"][:8]]} if p["relacionados"] else {}), "enlace": f"[{e['titulo'].replace('[', '(').replace(']', ')')}](craix:trazabilidad/{e['id']})"}
        if evento:
            e = self.one(folder, evento)
            d = self.detail(folder, evento, limite, pos, filters.get("camara", ""), filters.get("buscar", ""), filters.get("archivo", ""))
            return {"hecho": short(e, e["items"]), "total": d["total"], "siguiente": d["siguiente"],
                    "archivos": [{k: i[k] for k in ("id", "recorte", "hora", "estado", "antes", "despues", "confianza", "detalle", "comentario", "propuesta") if i.get(k)} for i in d["items"]]}
        t = self.timeline(folder, limite, pos, **filters)
        found = self.find(folder, **filters)[pos:pos + limite]
        return {"total": t["total"], "siguiente": t["siguiente"], "resumen": t["resumen"], "personas": t["personas"], "hechos": [short(e, h) for e, h in found]}


# ---------------------------------------------------------------------- miniaturas
_video = threading.Semaphore(2)


@functools.lru_cache(maxsize=1500)
def _small(path: str, stamp: int, side: int) -> bytes | None:
    if Path(path).suffix.lower() in (".jpg", ".jpeg", ".png"):
        img = read_image(Path(path))
    else:
        with _video:
            cap = cv2.VideoCapture(path, cv2.CAP_FFMPEG)
            try:
                img = cap.read()[1]
            finally:
                cap.release()
    if img is None:
        return None
    k = side / max(img.shape[:2])
    if k < 1:
        img = cv2.resize(img, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    ok, jpg = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 78])
    return jpg.tobytes() if ok else None


def thumbnail(path: Path, side: int = 220) -> bytes | None:
    """Miniatura en memoria (unos 6 KB cada una): no deja archivos en la campaña."""
    return _small(str(path), path.stat().st_mtime_ns, side)

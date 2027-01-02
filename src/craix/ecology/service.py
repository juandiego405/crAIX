"""
Servicio de la Analitica: arma el conjunto de datos de una carpeta madre (con cache), calcula metricas, sirve el
mapa y el detalle de cada estacion, consulta fuentes externas en segundo plano y genera exportaciones y reportes.
Los calculos corren en hilos del servidor (no en el de video) y no usan la GPU.
"""

from __future__ import annotations

import datetime as dt
import functools
import hashlib
import json
import threading
from pathlib import Path

from .. import __version__
from ..logging_setup import get_logger
from . import dataset as D
from . import cambios as K
from ..storage.escritor import Stale
from . import effort as E
from . import episodes as P
from . import export as X
from ..storage.detections_json import DB_NAME
from . import geo as G
from . import metrics as M
from . import report as R
from . import store
from . import tablas as Tb
from . import taxa as T
from .timeutil import parse_local
from . import catalogs as C
from . import registry as REG

logger = get_logger(__name__)


def _whole(fn):
    """Lee la ficha, la cambia y la guarda sin que otra peticion se meta en medio (dos pestañas, o la pantalla y el agente)."""
    @functools.wraps(fn)
    def run(*a, **k):
        with store.editing():
            return fn(*a, **k)
    return run


def _strip(o):
    if isinstance(o, dict):
        return {k: _strip(v) for k, v in o.items() if not str(k).startswith("_")}
    if isinstance(o, list):
        return [_strip(v) for v in o]
    if isinstance(o, (dt.datetime, dt.date)):
        return o.isoformat()
    if isinstance(o, (set, tuple)):
        return [_strip(v) for v in o]
    return o


def _meters(text: str) -> str:
    """Metros pegados desde Excel en español: «4.930.000,52», «4930000,52» o «4,930,000.52» -> «4930000.52»."""
    t = str(text).strip().replace(" ", "").replace("\u00a0", "")
    if "," in t and "." in t:
        dec = "," if t.rfind(",") > t.rfind(".") else "."
        t = t.replace("." if dec == "," else ",", "").replace(",", ".")
    elif t.count(".") > 1:
        t = t.replace(".", "")
    elif t.count(",") > 1:
        t = t.replace(",", "")
    elif "," in t:
        t = t.replace(",", ".")
    return t


class EcologyService:
    def __init__(self, settings, review, species_review):
        self.settings = settings
        self.review = review
        self.species = species_review
        self._cache: dict = {}
        self._lock = threading.Lock()
        self._details: dict = {}
        self.jobs: dict = {}
        self._makes: dict = {}          # carpeta de camara -> (marca, modelo) leidos de los metadatos

    # ----------------------------------------------------------------------------------- datos
    def _signature(self, folder: Path) -> str:
        parts = []
        o = self.settings.output
        for name in (o["detections_json"], DB_NAME, o.get("review_log", "revision_humana.csv"),
                     self.settings.section("species").get("review_log", "revision_especies.csv"),
                     f"{store.FOLDER}/{store.FILE}"):
            p = folder / name
            try:
                st = p.stat()
                parts.append(f"{name}:{st.st_size}:{int(st.st_mtime)}")
            except OSError:
                parts.append(f"{name}:-")
        for cam in store.camera_folders(folder):
            try:
                parts.append(f"{cam}:{sum(1 for _ in (folder / cam).rglob('*'))}")
            except OSError:
                pass
        return hashlib.sha1("|".join(parts).encode()).hexdigest()[:12]

    def dataset(self, folder: Path, csv_path: Path | None = None) -> D.Dataset:
        folder = Path(folder)
        key = (str(folder), str(csv_path or ""))
        sig = self._signature(folder) + (f":{csv_path.stat().st_mtime}" if csv_path else "")
        with self._lock:
            hit = self._cache.get(key)
            if hit and hit[0] == sig:
                return hit[1]
            if csv_path:
                rows = D.read_crops_csv(csv_path)
                ds = D.build(folder, self.settings, rows, csv_source=csv_path)
            else:
                rows = list(self.species.export_rows(folder, with_tracks=True, details_cache=self._details))
                items = self.review.list_items(folder)["items"] if folder.is_dir() else []
                ds = D.build(folder, self.settings, rows, review_items=items)
            self._cache[key] = (self._signature(folder) + (f":{csv_path.stat().st_mtime}" if csv_path else ""), ds)
            return ds

    def data_version(self, ds: D.Dataset) -> str:
        h = hashlib.sha1()
        proj = {k: v for k, v in ds.project.items() if k != "historial"}
        h.update(json.dumps(proj, sort_keys=True, default=str).encode())
        for c in sorted(ds.crops, key=lambda c: c["id"]):
            h.update(f"{c['id']}{c['estado']}{c['taxon_clave']}{c['individuos_video']}".encode())
        for m in sorted(ds.media, key=lambda m: m["id"]):
            h.update(f"{m['id']}{m.get('revision')}{m.get('fecha_camara')}".encode())
        return h.hexdigest()[:12]

    def _dataset_located(self, folder: Path, csv_path=None) -> tuple[D.Dataset, dict]:
        """Conjunto de datos despues de ubicar automaticamente las camaras con GPS consistente."""
        ds = self.dataset(folder, csv_path)
        gps = {}
        if csv_path is None and ds.fuente == "carpeta" and Path(folder).is_dir():
            try:
                gps = self.auto_locate(folder, ds)
            except Exception as exc:          # el GPS nunca debe impedir abrir la Analitica
                logger.warning("No se pudo leer el GPS de los archivos: %s", exc)
            ds = self.dataset(folder, csv_path)
        return ds, gps

    @staticmethod
    def periods(ds: D.Dataset) -> dict:
        """Tres periodos que no se mezclan: observado en los archivos, operativo de cada camara y declarado."""
        by_cam: dict[str, list] = {}
        for m in ds.media:
            when = m.get("inicio") or m.get("fecha_corregida")
            if when and not m.get("duplicado_de"):
                by_cam.setdefault(m["camara"], []).append((when, bool(m.get("fecha_estimada"))))
        cams, allv = [], []
        for cam, v in sorted(by_cam.items()):
            v.sort()
            allv += v
            cams.append({"camara": cam, "inicio": v[0][0], "fin": v[-1][0], "archivos": len(v),
                         "estimado": v[0][1] or v[-1][1], "fechas_estimadas": sum(1 for _, e in v if e)})
        allv.sort()
        pr = ds.project
        oper = []
        for eq in pr["equipos"]:
            deps = [d for d in pr["despliegues"] if d.get("equipo_id") == eq["id"]]
            st = {s["id"]: s.get("nombre") for s in pr["estaciones"]}
            oper.append({"camara": eq.get("nombre") or eq.get("carpeta"), "equipo_id": eq["id"],
                         "completo": bool(deps) and all(d.get("instalacion") and d.get("retiro") and d.get("estacion_id") for d in deps),
                         "instalaciones": [{"despliegue_id": d["id"], "estacion": st.get(d.get("estacion_id"), ""),
                                            "instalacion": d.get("instalacion"), "retiro": d.get("retiro"),
                                            "desfase_s": d.get("offset_reloj_s") or 0,
                                            "fallas": sum(1 for f in pr["fallas"] if f.get("despliegue_id") == d["id"])}
                                           for d in sorted(deps, key=lambda d: d.get("instalacion") or "")]})
        p = pr["proyecto"]
        return {"observado": {"inicio": allv[0][0] if allv else None, "fin": allv[-1][0] if allv else None,
                              "estimado": bool(allv) and (allv[0][1] or allv[-1][1]),
                              "fechas_estimadas": sum(1 for _, e in allv if e), "por_camara": cams},
                "operativo": oper,
                "declarado": {"inicio": p.get("periodo_inicio"), "fin": p.get("periodo_fin")}}

    @staticmethod
    def coverage(ds: D.Dataset, cams: list[dict], periods: dict) -> dict:
        """Cobertura de cada resultado: cuantas camaras entran en cada calculo (y cuales faltan)."""
        names = [c["camara"] for c in cams]
        eff = [o["camara"] for o in periods["operativo"] if o["completo"]]
        placed = [c["camara"] for c in cams if c["estado"] == "ubicada"]
        with_obs = {o["camara"] for o in ds.observations}
        with_files = {m["camara"] for m in ds.media}
        return {"camaras": len(names),
                "esfuerzo": {"ok": len(eff), "faltan": [n for n in names if n not in eff]},
                "mapa": {"ok": len(placed), "faltan": [n for n in names if n not in placed]},
                "especies": {"ok": len([n for n in names if n in with_files]),
                             "con_observaciones": len([n for n in names if n in with_obs])}}

    # ------------------------------------------------------------------ registro de campañas (config/campanas.json)
    def _register_summary(self, ds: D.Dataset, res: dict) -> None:
        """Resumen de la campaña completa para el registro de campañas. Un fallo aquí nunca afecta el análisis."""
        try:
            inv, per, cov = res["inventario"], res["periodos"], res["cobertura"]
            REG.update_summary(self.config_dir(), ds.project["proyecto"]["id"], {
                "periodo_desde": (per.get("observado") or {}).get("inicio"),
                "periodo_hasta": (per.get("observado") or {}).get("fin"),
                "archivos": inv.get("archivos"), "archivos_con_animales": inv.get("archivos_con_animales"),
                "camaras": cov.get("camaras"), "camaras_ubicadas": (cov.get("mapa") or {}).get("ok"),
                "camaras_con_fechas": (cov.get("esfuerzo") or {}).get("ok"),
                "especies": inv.get("especies_confirmadas") or [], "n_especies": inv.get("n_especies", 0),
                "encuentros": len(res["episodios"]["lista"]),
                "dias_camara": (res.get("esfuerzo") or {}).get("dias_camara"),
                "registros_fuera_de_fechas": sum(r["registros"] for r in res.get("fuera_de_fechas") or []),
                "version_datos": res.get("version_datos")})
        except Exception as exc:  # noqa: BLE001
            logger.warning("Registro de campañas: no se actualizó el resumen (%s)", exc)

    def register_stages(self, folder: Path, progress: dict) -> None:
        """Avance de las etapas (de /api/progress) en el registro. Solo si la carpeta ya es una campaña."""
        try:
            if not store.path_of(folder).exists():
                return
            pid = store.load(folder)["proyecto"].get("id")
            if not pid:
                return
            pr, rv, sp = progress["process"], progress["review"], progress["species"]
            cams = store.camera_folders(folder, self._result_dirs())
            REG.update_stages(self.config_dir(), folder, pid, {
                "deteccion": {"procesados": pr.get("processed", 0), "pendientes": pr.get("pending", 0),
                              "camaras": len(cams), "camaras_procesadas": pr.get("cameras", 0),
                              "estado": "al_dia" if pr.get("done") else "pendiente" if pr.get("started") else "sin_iniciar"},
                "revision": {"pendientes": rv.get("pending", 0), "total": rv.get("total", 0),
                             "estado": "al_dia" if rv.get("tanda_terminada") else "pendiente" if rv.get("total") else "sin_iniciar"},
                "identificacion": {"pendientes": sp.get("pending", 0),
                                   "estado": "al_dia" if sp.get("tanda_terminada") else "pendiente" if sp.get("started") or sp.get("pending") else "sin_iniciar"}})
        except Exception as exc:  # noqa: BLE001
            logger.warning("Registro de campañas: no se actualizó el avance (%s)", exc)

    def campaigns(self) -> list[dict]:
        return REG.listing(self.config_dir())

    def remove_campaign(self, campaign_id: str) -> dict:
        return {"quitada": REG.remove(self.config_dir(), campaign_id)}

    def _registry_event(self, folder: Path, kind: str, text: str, **extra) -> None:
        try:
            pid = store.load(folder)["proyecto"].get("id")
            if pid:
                REG.add_event(self.config_dir(), pid, kind, text, **extra)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Registro de campañas: no se guardó el hito (%s)", exc)

    @staticmethod
    def outside_dates(ds: D.Dataset, obs: list[dict]) -> list[dict]:
        """Registros que no entran a los encuentros porque la fecha del archivo no cae en ninguna instalación de su
        cámara, o cae en una falla. Se informa por cámara con las fechas registradas, para corregirlas."""
        p = ds.project
        media = ds.media_by_id()
        fails = E.failures(p)
        by: dict[tuple, dict] = {}
        for o in obs:
            broken = E.in_failure(fails, o)
            if (o.get("despliegue_id") and not broken) or o.get("_inicio") is None:
                continue
            cam = o.get("camara") or ""
            r = by.setdefault((cam, broken), {"camara": cam, "registros": 0, "archivos": set(), "taxones": set(), "fechas": [], "horas": set()})
            r["registros"] += 1
            if broken:
                r["horas"].add((o["despliegue_id"], o["_inicio"].replace(tzinfo=None)))
            r["archivos"].add(o["media_id"])
            if o.get("nombre_cientifico") or o.get("taxon"):
                r["taxones"].add(o.get("nombre_cientifico") or o.get("taxon"))
            m = media.get(o["media_id"]) or {}
            when = m.get("fecha_corregida") or m.get("fecha_camara")
            if when:
                r["fechas"].append(str(when)[:10])
        out = []
        for (cam, broken), r in sorted(by.items()):
            eq = next((e for e in p["equipos"] if e.get("carpeta") == cam), None)
            deps = [d for d in p["despliegues"] if eq and d.get("equipo_id") == eq["id"]]
            out.append({"camara": cam, "registros": r["registros"], "archivos": len(r["archivos"]),
                        "taxones": sorted(r["taxones"]),
                        "desde": min(r["fechas"]) if r["fechas"] else None, "hasta": max(r["fechas"]) if r["fechas"] else None,
                        "instalaciones": [{"id": d["id"], "instalacion": d.get("instalacion"), "retiro": d.get("retiro")}
                                          for d in deps],
                        **({"fallas": [{"id": f["id"], "inicio": f.get("inicio"), "fin": f.get("fin")} for f in p["fallas"]
                                       if any(E.in_failure(E.failures({"fallas": [f]}), {"despliegue_id": d, "_inicio": t}) for d, t in r["horas"])]} if broken else {}),
                        "motivo": ("en_falla" if broken else "sin_camara" if eq is None else "sin_instalacion" if not deps else "fuera_de_fechas")})
        return out

    def analyze(self, folder: Path, filters: dict | None = None, unit: str = "camara", csv_path=None) -> dict:
        ds, gps = self._dataset_located(folder, csv_path)
        ds = D.scope(ds, filters)
        tax = T.load(folder)
        res = M.analyze(ds, filters, unit, taxa_queue=tax.get("cola"))
        media, obs, _ = M.apply_filters(ds, filters or {})
        ep = P.build(obs, ds.project)["episodios"]
        res["conservacion"] = T.conservation_summary(tax, obs, ep)
        res["fuera_de_fechas"] = self.outside_dates(ds, obs)
        res["fuentes"] = T.provider_status(self.settings)
        cams = self._camera_rows(ds.project, ep, gps)
        res["periodos"] = self.periods(ds)
        res["cobertura"] = self.coverage(ds, cams, res["periodos"])
        res["version_datos"] = self.data_version(ds)
        res["proyecto"] = ds.project["proyecto"]
        res["opciones"] = {"estaciones": [{"id": s["id"], "nombre": s.get("nombre")} for s in ds.project["estaciones"]],
                           "campanas": [{"id": c["id"], "nombre": c.get("nombre")} for c in ds.project["campanas"]],
                           "despliegues": [{"id": d["id"], "equipo_id": d.get("equipo_id"), "estacion_id": d.get("estacion_id"),
                                            "etiqueta": " · ".join(x for x in (
                                                next((e.get("nombre") for e in ds.project["equipos"] if e["id"] == d.get("equipo_id")), ""),
                                                next((st.get("nombre") for st in ds.project["estaciones"] if st["id"] == d.get("estacion_id")), "sin estación"),
                                                (d.get("instalacion") or "")[:10]) if x)}
                                           for d in ds.project["despliegues"]],
                           "camaras": [e.get("carpeta") for e in ds.project["equipos"]],
                           "camaras_estado": {k: sum(1 for c in cams if c["estado"] == v)
                                              for k, v in (("pendientes", "pendiente"), ("conflictos", "conflicto"),
                                                                  ("traslados", "traslado"))},
                           "taxones": sorted({(o["taxon_clave"], o["taxon"]) for o in ds.observations},
                                             key=lambda t: t[1])}
        if csv_path is None and not any(v for v in (filters or {}).values()):
            self._register_summary(ds, res)
        return _strip(res)

    def records(self, folder: Path, ids: list[str], csv_path=None) -> list[dict]:
        """Registros que originan un valor (archivos, observaciones, recortes o eventos) por sus IDs."""
        ds = self.dataset(folder, csv_path)
        want = set(ids)
        out = [dict(m, _kind="archivo") for m in ds.media if m["id"] in want]
        out += [dict(o, _kind="observacion") for o in ds.observations if o["id"] in want]
        out += [dict(c, _kind="recorte") for c in ds.crops if c["id"] in want]
        if any(i.startswith("EPI-") for i in want):
            seen = set()
            for d in (ds, D.scope(ds, {"identificacion": "persona"})):          # el id del evento depende de su primer registro
                for e in P.build(d.observations, d.project)["episodios"]:
                    if e["id"] in want and e["id"] not in seen:
                        seen.add(e["id"])
                        out.append(dict(e, _kind="evento"))
        return [{**_strip(r), "tipo_registro": r["_kind"]} for r in out]

    # ----------------------------------------------------------------------------------- proyecto
    @_whole
    def project(self, folder: Path) -> dict:
        data = store.load(folder)
        if store.ensure_equipment(folder, data):
            data = store.save_found(folder, data, "Equipos detectados en las carpetas de cámara")
        return {"proyecto": data, "respaldos": store.backups(folder),
                "zonas_sugeridas": ["America/Bogota"], "esquema": store.SCHEMA_VERSION}

    @staticmethod
    def config_dir() -> Path:
        from ..config import resolve
        return resolve("config")

    @_whole
    def save_entity(self, folder: Path, kind: str, values: dict, author: str, seen: dict | None = None) -> dict:
        """seen: los datos que mostraba el formulario (ver cambios.py)."""
        data = store.load(folder)
        if kind == "proyecto":
            # mismo valor del catalogo del equipo aunque se escriba con otras mayusculas, tildes o espacios
            values = dict(values)
            cd = self.config_dir()
            for k, lst in (("institucion", "instituciones"), ("proyecto_red", "redes")):
                if values.get(k):
                    values[k] = C.canonical(cd, lst, values[k])
            if values.get("responsables_campo"):
                values["responsables_campo"] = [C.canonical(cd, "responsables", x) for x in values["responsables_campo"]]
        if seen is not None and (kind == "proyecto" or values.get("id")):
            cur = data["proyecto"] if kind == "proyecto" else self._existing(data, kind, values["id"])
            values = {**K.settle(data, cur, {k: v for k, v in values.items() if k != "id"}, seen, self._name(data, kind, cur),
                                 K.last_change(data, "proyecto: " if kind == "proyecto" else cur["id"])), **({"id": cur["id"]} if kind != "proyecto" else {})}
        item = store.upsert(data, kind, values)
        data = store.save(folder, data, f"{kind}: {item.get('id', 'proyecto')} actualizado", author)
        if kind == "proyecto":
            C.remember(self.config_dir(), data)
        return item

    @_whole
    def fix_clock(self, folder: Path, ids: list[str], shown: str, real: str, author: str = "") -> dict:
        """Corrige el reloj de varias instalaciones de una vez. shown: lo que marcaba la camara; real: la hora verdadera en ese momento. Iguales: quita
        la correccion. Los archivos no cambian: la hora original se conserva y los analisis usan la corregida."""
        a, b = parse_local(shown), parse_local(real)
        if not a or not b:
            raise ValueError("Escriba las dos horas: la que marcaba la cámara y la real.")
        if not ids:
            raise ValueError("Elija al menos una cámara.")
        data = store.load(folder)
        sec = int((b - a).total_seconds())
        for i in dict.fromkeys(ids):
            self._existing(data, "despliegues", i)["offset_reloj_s"] = sec
        store.save(folder, data, f"Hora corregida en {len(set(ids))} instalación(es): {sec:+d} s", author)
        return {"desfase_s": sec, "instalaciones": len(set(ids))}

    @staticmethod
    def _existing(data: dict, kind: str, item_id: str) -> dict:
        item = next((x for x in data.get(kind) or [] if x["id"] == item_id), None) if kind in store.EDITABLE else None
        if item is None:
            raise ValueError("Ese registro ya no existe: otra ventana lo eliminó. Actualice la página.")
        return item

    @staticmethod
    def _name(data: dict, kind: str, item: dict) -> str:
        if kind == "proyecto":
            return "los datos de la campaña"
        dep = next((d for d in data["despliegues"] if d["id"] == item.get("despliegue_id")), item) if kind == "fallas" else item
        return item.get("nombre") or next((e.get("nombre") for e in data["equipos"] if e["id"] == dep.get("equipo_id")), None) or item["id"]

    def catalogs(self, folder: Path | None = None) -> dict:
        if folder and Path(folder).is_dir():
            try:
                C.remember(self.config_dir(), store.load(folder))
            except (OSError, ValueError):
                pass
        return C.all_catalogs(self.config_dir())

    @_whole
    def delete_entity(self, folder: Path, kind: str, item_id: str, author: str, seen: dict | None = None) -> None:
        data = store.load(folder)
        if seen is not None:
            cur = self._existing(data, kind, item_id)
            K.untouched(data, cur, store.EDITABLE[kind], seen, self._name(data, kind, cur), "eliminarlo", K.last_change(data, item_id))
        store.delete(data, kind, item_id)
        store.save(folder, data, f"{kind}: {item_id} eliminado", author)

    @_whole
    def save_policy(self, folder: Path, name: str, values: dict, author: str, seen: dict | None = None) -> dict:
        data = store.load(folder)
        pol = data["politicas"].get(name)
        if pol is None:
            raise ValueError("Política desconocida.")
        if name == "ocasion":
            values = self._occasion(values)
        old, values = dict(pol), K.settle(data, pol, values, seen, "el criterio de análisis", K.last_change(data, f"Política {name} "))
        pol.update({k: v for k, v in values.items() if k in pol and k != "version"})
        if pol != old:
            pol["version"] = int(old.get("version", 1)) + 1
            store.save(folder, data, f"Política {name} v{pol['version']}: {json.dumps(values, ensure_ascii=False)}", author)
        return pol

    @staticmethod
    def _occasion(values: dict) -> dict:
        v = dict(values)
        for k, lo, hi, text in (("dias", 1, 365, "Días por ocasión: escriba un número entero entre 1 y 365."),
                                ("horas_minimas", 0, 24, "Horas mínimas por día: escriba un número entre 0 y 24.")):
            if k in v:
                try:
                    n = float(v[k])
                except (TypeError, ValueError):
                    raise ValueError(text) from None
                if not lo <= n <= hi or (k == "dias" and n != int(n)):
                    raise ValueError(text)
                v[k] = int(n) if n == int(n) else n
        if v.get("inicio") and parse_local(v["inicio"]) is None:
            raise ValueError("Inicio de la primera ocasión: use AAAA-MM-DD.")
        return v

    # ----------------------------------------------------------------------------------- georreferencias
    @_whole
    def add_georef(self, folder: Path, station_id: str, payload: dict, author: str, seen: dict | None = None) -> dict:
        data = store.load(folder)
        K.check_point(data, station_id, seen, self._mine(payload))
        rec = self._georef(data, station_id, payload, author)
        store.save(folder, data, f"Georreferencia {rec['id']} ({rec['estado']}) para {station_id}", author)
        return rec

    @staticmethod
    def _mine(p: dict) -> str:
        return str(p.get("par") or ", ".join(str(p[k]) for k in (("x", "y") if p.get("x") not in (None, "") else ("lat", "lon")) if p.get(k)) or "otra ubicación")

    def _georef(self, data: dict, station_id: str, payload: dict, author: str) -> dict:
        """Agrega una coordenada a la ficha en memoria (sin guardar). Ver add_georef."""
        if not any(s["id"] == station_id for s in data["estaciones"]):
            raise ValueError("Estación desconocida.")
        if payload.get("x") not in (None, ""):
            c = G.from_projected(payload["x"], payload["y"], epsg=int(payload["epsg"]) if payload.get("epsg") else None,
                                 utm_zone=int(payload["zona"]) if payload.get("zona") else None,
                                 hemisphere=payload.get("hemisferio"), datum=payload.get("datum"))
            original = f"x={payload['x']} y={payload['y']} epsg={payload.get('epsg') or ''} zona={payload.get('zona') or ''}"
        else:
            lat, lon = (payload.get("lat"), payload.get("lon"))
            if payload.get("par"):
                lat, lon = G.split_pair(payload["par"])
            c = G.from_geographic(lat, lon, int(payload.get("epsg") or 4326))
            original = payload.get("par") or f"{lat} ; {lon}"
        warns = G.check(c["lat"], c["lon"], (data["proyecto"].get("pais") or "CO"))
        rec = G.make_record(station_id, c, original, payload.get("fuente") or "manual", payload.get("incertidumbre_m"),
                            author, payload.get("vigente_desde"), payload.get("vigente_hasta"),
                            "sugerida" if payload.get("fuente") in ("ocr", "exif_sugerida") else "confirmada")
        rec = G.add_to_project(data, rec)
        if payload.get("reemplazar") and rec["estado"] == "conflicto":
            # la persona edito o importo la ubicacion a proposito: todas las coordenadas abiertas de la estacion
            # (la confirmada y las que quedaron en conflicto) pasan al historial como reemplazadas
            for g in data["georreferencias"]:
                if g["estacion_id"] == station_id and g["id"] != rec["id"] and not g.get("vigente_hasta") and \
                        g.get("estado") in ("confirmada", "conflicto", "sugerida"):
                    g["estado"], g["reemplazada_por"] = "reemplazada", rec["id"]
            rec["estado"] = "confirmada"
        if payload.get("evidencia"):
            rec["evidencia"] = payload["evidencia"]
        return {**rec, "avisos": warns}

    @_whole
    def place_camera(self, folder: Path, equipment_id: str, station_name: str, payload: dict, author: str) -> dict:
        """Ubica una camara sin estacion: crea la estacion, la asigna a su despliegue vigente sin estacion y guarda
        la coordenada. No inventa fechas: el despliegue sigue provisional hasta completar instalacion y retiro."""
        data = store.load(folder)
        dep = next((d for d in data["despliegues"] if d.get("equipo_id") == equipment_id and not d.get("estacion_id")), None)
        if dep is None:
            raise ValueError("La cámara ya tiene estación en su despliegue: edite su ubicación.")
        st = store.upsert(data, "estaciones", {"nombre": station_name or "Estación sin nombre"})
        dep["estacion_id"] = st["id"]
        dep["provisional"] = not (dep.get("instalacion") and dep.get("estacion_id"))
        store.save(folder, data, f"Estación {st['id']} creada para el equipo {equipment_id}", author)
        return self.add_georef(folder, st["id"], payload, author)

    # ----------------------------------------------------------------------------------- campaña
    def _result_dirs(self) -> set:
        try:
            return set(self.settings.output_dir_names)
        except Exception:
            return set()

    @_whole
    def campaign(self, folder: Path) -> dict:
        """La campaña de una carpeta madre: se crea al seleccionarla (nombre = carpeta, id permanente) y se
        recupera al volver a abrirla. Las carpetas de resultados de crAIX no cuentan como cámaras."""
        folder = Path(folder)
        if not folder.is_dir():
            raise ValueError(f"La carpeta no existe: {folder}")
        new = not store.path_of(folder).exists()
        data = store.load(folder)
        copy_note = None
        if not new:
            try:
                original = REG.copy_of(self.config_dir(), data["proyecto"]["id"], folder)
            except Exception:  # noqa: BLE001
                original = None
            if original:
                # carpeta copiada con su Analítica: dos carpetas son dos campañas; la copia recibe un id propio
                old = data["proyecto"]["id"]
                data["proyecto"]["id"] = store.new_id("PRY")
                data["proyecto"]["copia_de"] = old
                copy_note = f"Copia de la campaña {old} ({original}): se le asignó el id {data['proyecto']['id']}"
                data = store.save_found(folder, data, copy_note)
        changed = store.ensure_campaign(folder, data)
        changed = store.ensure_equipment(folder, data) or changed
        if changed:
            data = store.save_found(folder, data, "Campaña creada a partir de la carpeta madre" if new
                              else "Campaña: cámaras nuevas incorporadas")
        p = data["proyecto"]
        cams = store.camera_folders(folder, self._result_dirs())
        try:
            REG.register(self.config_dir(), folder, data, len(cams))
            if copy_note:
                REG.add_event(self.config_dir(), data["proyecto"]["id"], "registro", copy_note + ".")
        except Exception as exc:  # noqa: BLE001
            logger.warning("Registro de campañas: no se registró la campaña (%s)", exc)
        return {"id": p["id"], "nombre": p.get("nombre"), "nombre_carpeta": p.get("nombre_carpeta"),
                "proyecto_red": p.get("proyecto_red") or "", "camaras": len(cams), "nombres_camaras": cams,
                "zona_horaria": p.get("zona_horaria"), "zona_predeterminada": bool(p.get("zona_horaria_predeterminada")),
                "nueva": new}

    # ----------------------------------------------------------------------------------- GPS de los archivos
    GPS_RADIUS_M = 150.0

    def gps_fixes(self, folder: Path, ds: D.Dataset) -> dict[str, list[dict]]:
        """Coordenadas GPS que traen los archivos originales, por cámara (con caché por archivo)."""
        cpath = store.folder(folder) / "gps_cache.json"
        try:
            cache = json.loads(cpath.read_text(encoding="utf-8")) if cpath.exists() else {}
        except (OSError, ValueError):
            cache = {}
        dirty, out = False, {}
        for m in ds.media:
            if not m.get("ruta") or m.get("duplicado_de"):
                continue
            key = f"{m['ruta']}|{m.get('tamano')}"
            if key not in cache or (m["tipo"] == "imagen" and not (cache[key] or {}).get("_v2")):
                path = folder / m["ruta"]
                g = G.gps_from_media(path) if path.exists() else None
                mk = G.make_model(path) if path.exists() and m["tipo"] == "imagen" else {}
                cache[key] = {**({"lat": g["lat"], "lon": g["lon"], "fuente": g["fuente"]} if g else {}), **mk, "_v2": True}
                dirty = True
            g = cache[key] or {}
            if g.get("marca") and m["camara"] not in self._makes:
                self._makes[m["camara"]] = (g["marca"], g.get("modelo", ""))
            if g.get("lat") is not None:
                out.setdefault(m["camara"], []).append({
                    "lat": g["lat"], "lon": g["lon"], "fuente": g["fuente"], "archivo": m["archivo"], "media_id": m["id"],
                    "fecha": m.get("fecha_corregida") or m.get("fecha_camara") or "", "estimada": bool(m.get("fecha_estimada"))})
        if dirty:
            try:
                cpath.parent.mkdir(parents=True, exist_ok=True)
                cpath.write_text(json.dumps(cache), encoding="utf-8")
            except OSError:
                pass
        return out

    @classmethod
    def gps_sites(cls, fixes: list[dict]) -> dict:
        """Agrupa los puntos GPS de una cámara en sitios (radio de 150 m), en orden de fecha. Un punto aislado
        (un solo archivo lejos de los demás) se trata como lectura atípica, no como un sitio."""
        sites: list[dict] = []
        for f in sorted(fixes, key=lambda x: x["fecha"] or "9999"):
            best = None
            for st in sites:
                if G.distance_m((st["lat"], st["lon"]), (f["lat"], f["lon"])) <= cls.GPS_RADIUS_M:
                    best = st
                    break
            if best is None:
                best = {"puntos": []}
                sites.append(best)
            best["puntos"].append(f)
            lats = sorted(p["lat"] for p in best["puntos"])
            lons = sorted(p["lon"] for p in best["puntos"])
            best["lat"], best["lon"] = lats[len(lats) // 2], lons[len(lons) // 2]
        real = [st for st in sites if len(st["puntos"]) > 1] or sites[:1]
        out = []
        for st in real:
            pts = st["puntos"]
            dated = [p["fecha"] for p in pts if p["fecha"]]
            first = min(pts, key=lambda p: p["fecha"] or "9999")
            out.append({"lat": round(st["lat"], 7), "lon": round(st["lon"], 7), "archivos": len(pts),
                        "desde": min(dated) if dated else None, "hasta": max(dated) if dated else None,
                        "fechas_estimadas": any(p["estimada"] for p in pts),
                        "dispersion_m": round(max(G.distance_m((st["lat"], st["lon"]), (p["lat"], p["lon"])) for p in pts), 1),
                        "archivo": first["archivo"], "media_id": first["media_id"], "fuente": first["fuente"]})
        out.sort(key=lambda x: x["desde"] or "9999")
        return {"sitios": out, "atipicos": sum(len(st["puntos"]) for st in sites if st not in real)}

    def auto_locate(self, folder: Path, ds: D.Dataset) -> dict:
        """Coloca en el mapa las cámaras cuyas coordenadas GPS son consistentes (un solo sitio) y que aún no tienen
        ninguna ubicación. Nunca reemplaza una ubicación escrita por una persona ni decide un traslado: si el GPS
        indica dos sitios, la cámara queda con «traslado por confirmar»."""
        folder = Path(folder)
        fixes = self.gps_fixes(folder, ds)
        info = {cam: self.gps_sites(f) for cam, f in fixes.items()}
        if ds.fuente != "carpeta" or not (info or self._makes):
            return info
        with store.editing():
            return self._place_found(folder, info)

    def _place_found(self, folder: Path, info: dict) -> dict:
        data = store.load(folder)
        placed = []
        # marca y modelo de cada camara, leidos de los metadatos de sus fotos (si nadie los escribio antes)
        for eq in data["equipos"]:
            mk = self._makes.get(eq.get("carpeta"))
            if mk and not eq.get("marca") and not eq.get("modelo"):
                eq["marca"] = next((b for b in C.BRANDS if b.lower() == mk[0].strip().lower()), mk[0].strip().title())
                eq["modelo"] = mk[1].strip()
                placed.append(f"{eq.get('nombre')} ({eq['marca']} {eq['modelo']})".strip())
        made = list(placed)
        for eq in data["equipos"]:
            gi = info.get(eq.get("carpeta"))
            if not gi or len(gi["sitios"]) != 1:
                continue
            deps = [d for d in data["despliegues"] if d.get("equipo_id") == eq["id"]]
            if len(deps) != 1:
                continue
            dep, site = deps[0], gi["sitios"][0]
            st_id = dep.get("estacion_id")
            if st_id and any(g["estacion_id"] == st_id for g in data["georreferencias"]):
                continue                     # ya tiene (o tuvo y descartó) una ubicación: no se toca
            if not st_id:
                st = store.upsert(data, "estaciones", {"nombre": eq.get("nombre") or eq.get("carpeta")})
                dep["estacion_id"] = st_id = st["id"]
                dep["provisional"] = not (dep.get("instalacion") and dep.get("estacion_id"))
            self._georef(data, st_id, {
                "lat": str(site["lat"]), "lon": str(site["lon"]), "fuente": "gps_archivos",
                "incertidumbre_m": max(10.0, site["dispersion_m"]),
                "evidencia": {"archivos": site["archivos"], "archivo": site["archivo"], "media_id": site["media_id"],
                              "desde": site["desde"], "hasta": site["hasta"], "fechas_estimadas": site["fechas_estimadas"],
                              "lectura": site["fuente"]}}, "crAIX (GPS de los archivos)")
            placed.append(eq.get("nombre") or eq.get("carpeta"))
        located = placed[len(made):]
        if made:
            store.save_found(folder, data, f"Marca y modelo leídos de los metadatos: {', '.join(made)}"
                       + (f"; ubicadas con el GPS de sus archivos: {', '.join(located)}" if located else ""))
        elif located:
            store.save_found(folder, data, f"Ubicadas con el GPS de sus archivos: {', '.join(located)}")
        return info

    # ----------------------------------------------------------------------------------- completar ubicaciones
    @staticmethod
    def _coord_of(row: dict, crs: str) -> dict | None:
        """Convierte la coordenada de una fila (Este/Norte en el CRS elegido o latitud/longitud)."""
        e, n = (str(row.get("este") or "").strip(), str(row.get("norte") or "").strip())
        la, lo = (str(row.get("lat") or "").strip(), str(row.get("lon") or "").strip())
        if not (e or n or la or lo):
            return None
        if crs in ("4326", "EPSG:4326", "wgs84"):
            a, b = (la or e), (lo or n)
            if not (a and b):
                raise ValueError("Falta la latitud o la longitud.")
            return G.from_geographic(a, b, 4326)
        if not (e and n):
            raise ValueError("Falta el Este o el Norte.")
        return G.from_projected(_meters(e), _meters(n), epsg=int(str(crs).split(":")[-1]))

    @staticmethod
    def _uncertainty(value) -> float | None:
        """Incertidumbre en metros: vacía, o un número positivo razonable (coma o punto decimal)."""
        if value in (None, ""):
            return None
        try:
            v = float(_meters(str(value)))
        except ValueError:
            raise ValueError("Incertidumbre: escriba un número de metros (por ejemplo 15).")
        if not 0 < v <= 10000:
            raise ValueError("Incertidumbre: debe estar entre 1 y 10 000 metros.")
        return v

    def _file_ranges(self, folder: Path | None) -> dict:
        """Primera y última fecha de los archivos de cada cámara (para comprobar instalación y retiro)."""
        if folder is None:
            return {}
        try:
            ds = self.dataset(Path(folder))
        except Exception:  # noqa: BLE001
            return {}
        from .timeutil import parse_local
        out: dict[str, list] = {}
        for m in ds.media:
            t = parse_local(m.get("fecha_corregida") or m.get("fecha_camara") or (m.get("inicio") or "")[:19])
            if t is None:
                continue
            r = out.setdefault((m.get("camara") or "").lower(), [t, t, 0])
            r[0], r[1], r[2] = min(r[0], t), max(r[1], t), r[2] + 1
        return out

    def preview_locations(self, rows: list[dict], crs: str = "9377", folder: Path | None = None) -> list[dict]:
        """Revisa cada fila antes de guardar: coordenada (y su conversión), fechas de instalación y retiro (orden,
        futuro, archivos que quedarían por fuera), incertidumbre, cámaras repetidas y puntos repetidos."""
        from .timeutil import parse_local
        ranges = self._file_ranges(folder)
        now = dt.datetime.now()
        seen_cam: dict[str, int] = {}
        out = []
        for i, r in enumerate(rows):
            cam = str(r.get("camara") or "").strip()
            item = {"camara": cam, "ok": True, "vacia": True, "avisos": []}
            errors = []
            if cam.lower() in seen_cam:
                errors.append(f"La cámara {cam} está repetida (fila {seen_cam[cam.lower()] + 1}).")
            seen_cam.setdefault(cam.lower(), i)
            try:
                c = self._coord_of(r, crs)
                if c:
                    item.update({"vacia": False, "lat": c["lat"], "lon": c["lon"]})
                    item["avisos"] += G.check(c["lat"], c["lon"])
            except (G.GeoError, ValueError) as exc:
                msg = str(exc)
                if crs not in ("4326",) and "fuera" in msg.lower():
                    msg += " Revise que Este y Norte no estén invertidos y que el sistema sea el correcto."
                errors.append(msg)
            try:
                self._uncertainty(r.get("incertidumbre_m"))
            except ValueError as exc:
                errors.append(str(exc))
            ins_t, ret_t = (str(r.get("instalacion") or "").strip(), str(r.get("retiro") or "").strip())
            ins, ret = parse_local(ins_t.replace("T", " ")) if ins_t else None, parse_local(ret_t.replace("T", " ")) if ret_t else None
            if ins_t and ins is None:
                errors.append("Instalación: fecha no válida (AAAA-MM-DD HH:MM).")
            if ret_t and ret is None:
                errors.append("Retiro: fecha no válida (AAAA-MM-DD HH:MM).")
            if ins and ret and ret <= ins:
                errors.append("El retiro debe ser posterior a la instalación.")
            for label, t in (("instalación", ins), ("retiro", ret)):
                if t and t > now + dt.timedelta(days=1):
                    errors.append(f"La fecha de {label} está en el futuro.")
            fr = ranges.get(cam.lower())
            if fr and (ins or ret):
                first, last, n = fr
                before = ins is not None and first < ins
                after = ret is not None and last > ret
                if before or after:
                    item["avisos"].append(
                        f"Los archivos de esta cámara van del {first:%Y-%m-%d %H:%M} al {last:%Y-%m-%d %H:%M}: "
                        + ("hay archivos anteriores a la instalación" if before else "")
                        + (" y " if before and after else "")
                        + ("hay archivos posteriores al retiro" if after else "")
                        + ". Esos archivos no contarán como encuentros.")
                item["archivos_desde"], item["archivos_hasta"] = first.isoformat(timespec="minutes"), last.isoformat(timespec="minutes")
            if errors:
                item.update({"ok": False, "error": " ".join(errors)})
            out.append(item)
        # el mismo punto para varias cámaras: suele ser un error al copiar (o cámaras pareadas, que está bien)
        pts: dict[tuple, list[str]] = {}
        for it in out:
            if it.get("ok") and not it.get("vacia"):
                pts.setdefault((round(it["lat"], 5), round(it["lon"], 5)), []).append(it["camara"])
        for cams in pts.values():
            if len(cams) > 1:
                for it in out:
                    if it["camara"] in cams:
                        others = ", ".join(c for c in cams if c != it["camara"])
                        it["avisos"].append(f"Mismo punto que {others}: si no son cámaras pareadas en el mismo punto, revise la coordenada.")
        return out

    def project_points(self, rows: list[dict], crs: str = "9377") -> list[list[float] | None]:
        """Coordenadas ya guardadas (WGS84) expresadas en el sistema elegido, para mostrarlas en la tabla:
        [este, norte] en metros, o [latitud, longitud] si el sistema es geográfico."""
        crs = crs if crs in self.LOC_CRS else "9377"
        out = []
        for r in rows:
            try:
                lat, lon = float(r["lat"]), float(r["lon"])
                out.append([round(lat, 7), round(lon, 7)] if crs == "4326" else list(G.to_projected(lat, lon, int(crs))))
            except (KeyError, TypeError, ValueError, G.GeoError):
                out.append(None)
        return out

    @_whole
    def save_locations(self, folder: Path, rows: list[dict], crs: str = "9377", replace: bool = True,
                       author: str = "", seen: dict | None = None) -> dict:
        """Guarda de una vez lo que se completó en la tabla: sitio, coordenada, instalación y retiro de cada
        cámara (en su despliegue vigente). Cada fila se valida por separado; una fila con error no se guarda.
        seen: {cámara: lo que mostraba su fila}; si otra persona cambió un dato que aquí también cambia, no se guarda nada."""
        folder = Path(folder)
        data = store.load(folder)
        self._rows_unchanged(data, rows, seen)
        store.ensure_equipment(folder, data)
        eqs = {(e.get("carpeta") or "").lower(): e for e in data["equipos"]}
        eqs.update({(e.get("nombre") or "").lower(): e for e in data["equipos"] if e.get("nombre")})
        results, n_ok = [], 0
        for r in rows:
            cam = str(r.get("camara") or "").strip()
            eq = eqs.get(cam.lower())
            res = {"camara": cam, "ok": False}
            if not eq:
                results.append({**res, "error": "No hay una carpeta de cámara con ese nombre."})
                continue
            try:
                coord = self._coord_of(r, crs)
            except (G.GeoError, ValueError) as exc:
                results.append({**res, "error": str(exc)})
                continue
            try:
                unc = self._uncertainty(r.get("incertidumbre_m"))
            except ValueError as exc:
                results.append({**res, "error": str(exc)})
                continue
            # «Sitio» es la localidad (la finca, p. ej. «Natalia»): la comparten varias cámaras, pero cada cámara
            # conserva su propio punto (estación). Por eso nunca une cámaras en una sola ubicación.
            sitio = " ".join(str(r.get("sitio") or "").split())
            ins, ret = (str(r.get("instalacion") or "").strip() or None), (str(r.get("retiro") or "").strip() or None)
            deps = [d for d in data["despliegues"] if d.get("equipo_id") == eq["id"]]
            dep = sorted(deps, key=lambda d: d.get("instalacion") or "", reverse=True)[0] if deps else None
            if dep is None:
                dep = store.new_deployment(eq["id"], provisional=True)
                data["despliegues"].append(dep)
            before = {k: dep.get(k) for k in ("instalacion", "retiro", "estacion_id", "provisional")}
            if ins or ret:
                if ins:
                    dep["instalacion"] = ins.replace("T", " ")
                if ret:
                    dep["retiro"] = ret.replace("T", " ")
                errs = store.validate_deployment(data, dep)
                if errs:
                    dep.update(before)
                    results.append({**res, "error": " ".join(errs)})
                    continue
            st = next((x for x in data["estaciones"] if x["id"] == dep.get("estacion_id")), None)
            if st is None and (coord or sitio):
                st = store.upsert(data, "estaciones", {"nombre": eq.get("nombre") or cam})
                dep["estacion_id"] = st["id"]
            if st is not None and sitio:
                # un sitio escrito con otras mayúsculas, tildes o espacios es el mismo sitio: se usa la forma ya guardada
                known = next((x.get("localidad") for x in data["estaciones"]
                              if x.get("localidad") and C._norm(x["localidad"]) == C._norm(sitio)), None)
                st["localidad"] = known or sitio
            if coord:
                rec = self._georef(data, st["id"], {"lat": str(coord["lat"]), "lon": str(coord["lon"]),
                                                     "fuente": "completar_ubicaciones", "reemplazar": replace,
                                                     "incertidumbre_m": unc}, author)
                if coord.get("crs") and coord["crs"] != "EPSG:4326":
                    g = next(x for x in data["georreferencias"] if x["id"] == rec["id"])
                    g["original"], g["crs"] = f"Este={r.get('este')} Norte={r.get('norte')} ({coord['crs']})", coord["crs"]
                res["estado"] = rec["estado"]
            elif unc is not None and st is not None:
                g = next((x for x in reversed(data["georreferencias"]) if x.get("estacion_id") == st["id"]
                          and x.get("estado") == "confirmada"), None)
                if g:
                    g["incertidumbre_m"] = unc
            dep["provisional"] = not (dep.get("instalacion") and dep.get("estacion_id"))
            results.append({**res, "ok": True})
            n_ok += 1
        if n_ok:
            store.save(folder, data, f"Ubicaciones completadas en tabla: {n_ok} cámara(s)", author)
        return {"filas": results, "guardadas": n_ok}

    def _rows_unchanged(self, data: dict, rows: list[dict], seen: dict | None) -> None:
        if not seen:
            return
        now = {c["camara"]: c for c in self._camera_rows(data, [])}
        changes, mine, version = [], [], {k: dict(v) for k, v in seen.items()}
        for r in rows:
            cam = str(r.get("camara") or "")
            c, was = now.get(cam), seen.get(cam)
            if c is None or was is None:
                continue
            last = (c["periodos"] or [{}])[-1]
            cur = {"sitio": c["localidad"], "instalacion": last.get("instalacion"), "retiro": last.get("retiro"), "incertidumbre_m": c["incertidumbre_m"]}
            for k, v in cur.items():
                if r.get(k) in (None, "") or k not in was:
                    continue
                if k == "incertidumbre_m":               # en la pantalla es texto con coma
                    a, b, m = (str("" if x is None else x).replace(",", ".").removesuffix(".0") for x in (was[k], v, r[k]))
                else:
                    a, b, m = (K._plain((x or "")[:16] if k != "sitio" else x) for x in (was[k], v, r[k]))
                if a != b and m != b:
                    who = K.last_change(data, c["estacion_id"] if k == "sitio" and c["estacion_id"] else c["despliegue_id"] or cam)
                    changes.append({"campo": f"{cam} · {'Sitio' if k == 'sitio' else K.LABELS[k]}", "actual": str(v or "vacío"), "quien": who[0], "cuando": who[1]})
                    mine.append(f"{cam}: {r[k]}")
                    version[cam][k] = v
            g = K.point_of(data, c["estacion_id"])
            if "punto" in was and any(r.get(k) for k in ("este", "norte", "lat", "lon")) and not K.same_point(g, was["punto"]):
                changes.append(K.point_change(g, f"{cam} · Ubicación"))
                mine.append(f"{cam}: " + ", ".join(str(r[k]) for k in ("este", "norte", "lat", "lon") if r.get(k)))
                version[cam]["punto"] = K.pair(g)
        if changes:
            raise Stale({"archivo": "las ubicaciones", "cambios": changes, "suya": " · ".join(mine), "version": version})

    @_whole
    def confirm_move(self, folder: Path, equipment_id: str, move_date: str, sites: list[dict], author: str) -> dict:
        """Una persona confirma un traslado: el despliegue actual termina en la fecha del traslado y empieza otro en
        el sitio nuevo. Cada sitio conserva su ubicación; los archivos anteriores siguen en el primero."""
        from .timeutil import parse_local
        folder = Path(folder)
        if parse_local(move_date) is None:
            raise ValueError("Escriba la fecha del traslado (AAAA-MM-DD HH:MM).")
        if len(sites) != 2:
            raise ValueError("Un traslado tiene dos sitios: el anterior y el nuevo.")
        data = store.load(folder)
        deps = [d for d in data["despliegues"] if d.get("equipo_id") == equipment_id]
        if len(deps) != 1:
            raise ValueError("Esta cámara ya tiene varios despliegues: edítelos en «Datos de la campaña».")
        eq = next(e for e in data["equipos"] if e["id"] == equipment_id)
        a = deps[0]
        old_ret = a.get("retiro")
        b = store.new_deployment(equipment_id, zona_horaria=a.get("zona_horaria"), offset_reloj_s=a.get("offset_reloj_s") or 0,
                                 campana_id=a.get("campana_id"))
        a["retiro"], b["instalacion"], b["retiro"] = move_date.replace("T", " "), move_date.replace("T", " "), old_ret
        data["despliegues"].append(b)
        for dep in (a, b):
            errs = store.validate_deployment(data, dep)
            if errs:
                raise ValueError(" ".join(errs))
        for dep, site, n in ((a, sites[0], 1), (b, sites[1], 2)):
            st = next((x for x in data["estaciones"] if x["id"] == dep.get("estacion_id")), None)
            if st is None:
                st = store.upsert(data, "estaciones", {"nombre": site.get("nombre") or f"{eq.get('nombre')} · sitio {n}"})
                dep["estacion_id"] = st["id"]
            elif site.get("nombre"):
                st["nombre"] = site["nombre"]
            if not any(g["estacion_id"] == st["id"] and g.get("estado") == "confirmada" for g in data["georreferencias"]):
                self._georef(data, st["id"], {"lat": str(site["lat"]), "lon": str(site["lon"]), "fuente": "gps_archivos",
                                               "incertidumbre_m": site.get("incertidumbre_m") or 15,
                                               "evidencia": site.get("evidencia")}, author)
            dep["provisional"] = not (dep.get("instalacion") and dep.get("estacion_id"))
        store.save(folder, data, f"Traslado de {eq.get('nombre')} confirmado el {move_date}", author)
        return {"anterior": a["id"], "nuevo": b["id"]}

    @_whole
    def resolve_georef(self, folder: Path, geo_id: str, action: str, author: str, seen: dict | None = None) -> dict:
        """Una persona confirma, descarta o cierra la vigencia de una georreferencia (nada se sobrescribe solo)."""
        data = store.load(folder)
        g = next((x for x in data["georreferencias"] if x["id"] == geo_id), None)
        if not g:
            raise ValueError("Georreferencia desconocida.")
        if seen is not None:
            if g.get("estado") not in ("conflicto", "sugerida"):
                raise ValueError("Otra ventana ya resolvió esta coordenada. Actualice la página.")
            K.check_point(data, g["estacion_id"], seen, f"{'usar' if action == 'confirmar' else 'descartar'} {g['lat']:.5f}, {g['lon']:.5f}")
        if action == "confirmar":
            for other in data["georreferencias"]:
                if other["estacion_id"] == g["estacion_id"] and other["id"] != g["id"] and \
                        other.get("estado") == "confirmada" and not other.get("vigente_hasta"):
                    other["estado"] = "reemplazada"
                    other["reemplazada_por"] = g["id"]
            g["estado"] = "confirmada"
        elif action == "descartar":
            g["estado"] = "descartada"
        else:
            raise ValueError("Acción desconocida.")
        g["verificador"], g["fecha_verificacion"] = author, dt.datetime.now().isoformat(timespec="seconds")
        store.save(folder, data, f"Georreferencia {geo_id}: {action}", author)
        return g

    def import_points(self, folder: Path, path: Path, name: str) -> dict:
        data = store.load(folder)
        by_name = {(s.get("nombre") or "").strip().lower(): s["id"] for s in data["estaciones"]}
        by_cam = {}
        for d in data["despliegues"]:
            eq = next((e for e in data["equipos"] if e["id"] == d.get("equipo_id")), None)
            if eq and d.get("estacion_id"):
                by_cam[eq.get("carpeta", "").lower()] = d["estacion_id"]
        equipos = {(e.get("carpeta") or "").lower(): e for e in data["equipos"]}
        out = []
        for p in G.read_points(path, name):
            if p.get("lat") in (None, "") and p.get("x") in (None, ""):
                out.append({**p, "ok": False, "error": "Sin coordenadas en esta fila.", "estacion_id": None})
                continue
            r = G.resolve_point(p)
            nm = (p.get("nombre") or "").strip().lower()
            cam = (p.get("camara") or "").strip().lower()
            st_id = by_name.get(nm) or by_cam.get(cam) or by_cam.get(nm)
            eq = equipos.get(cam) or equipos.get(nm)
            item = {**p, **r, "estacion_id": st_id, "punto": K.pair(K.point_of(data, st_id))}
            if st_id:                          # coordenada que ya tiene la estacion, para mostrar el cambio
                cur = [g for g in data["georreferencias"] if g["estacion_id"] == st_id and not g.get("vigente_hasta")
                       and g.get("estado") in ("confirmada", "conflicto", "sugerida")]
                conf = [g for g in cur if g.get("estado") == "confirmada"]
                if conf:
                    item["actual"] = {"lat": conf[-1]["lat"], "lon": conf[-1]["lon"]}
                item["conflictos_abiertos"] = sum(1 for g in cur if g.get("estado") != "confirmada")
                if r.get("ok") and conf and not item["conflictos_abiertos"] and \
                        abs(conf[-1]["lat"] - r["lat"]) < 1e-7 and abs(conf[-1]["lon"] - r["lon"]) < 1e-7:
                    item["sin_cambio"] = True
            if not st_id and eq:
                # camara sin estacion: al guardar se crea la estacion y se asigna a su despliegue
                item.update({"equipo_id": eq["id"], "estacion_nueva": p.get("nombre") or eq.get("nombre")})
            out.append(item)
        return {"puntos": out, "archivo": name}

    @_whole
    def georef_template(self, folder: Path) -> tuple[list[str], list[list]]:
        """Plantilla de coordenadas con una fila por camara (y lo que ya se sepa de cada una)."""
        data = store.load(folder)
        if store.ensure_equipment(folder, data):
            data = store.save_found(folder, data, "Equipos detectados en las carpetas de cámara")
        rows = []
        for c in self._camera_rows(data, []):
            rows.append([c["camara"], c["estacion"], str(c["lat"]).replace(".", ",") if c["lat"] is not None else "",
                         str(c["lon"]).replace(".", ",") if c["lon"] is not None else "",
                         c["incertidumbre_m"] if c["incertidumbre_m"] not in (None, "") else "", ""])
        return ["camara", "estacion", "latitud", "longitud", "incertidumbre_m", "notas"], rows

    # ------------------------------------------------------------------ plantilla de ubicaciones (Excel)
    LOC_CRS = {"9377": ("CTM12 / Origen Nacional (EPSG:9377)", "Este (m)", "Norte (m)"),
               "4326": ("Latitud y longitud WGS84 (EPSG:4326)", "Latitud", "Longitud"),
               "32618": ("UTM 18N WGS84 (EPSG:32618)", "Este (m)", "Norte (m)"),
               "3116": ("MAGNA-SIRGAS / Bogotá (EPSG:3116)", "Este (m)", "Norte (m)")}

    @classmethod
    def loc_columns(cls, crs: str = "9377") -> list[str]:
        """Columnas de «Completar ubicaciones»: las mismas, en el mismo orden, en la tabla y en el Excel."""
        _, ex, ny = cls.LOC_CRS.get(crs, cls.LOC_CRS["9377"])
        return ["Cámara", "Sitio", ex, ny, "Instalación", "Retiro", "Incertidumbre (m)"]

    @_whole
    def locations_template(self, folder: Path, crs: str = "9377") -> tuple[str, bytes]:
        """Plantilla de Excel para completar ubicaciones, prellenada con todo lo que crAIX ya sabe de la campaña:
        su nombre e id, una fila por cámara, el sitio (finca o localidad; si no tiene, el nombre de la campaña),
        la coordenada ya guardada convertida al sistema elegido, la instalación, el retiro y la
        incertidumbre. Las columnas son las mismas de la tabla «Completar ubicaciones»."""
        import io
        import re
        import openpyxl
        from openpyxl.comments import Comment
        from openpyxl.styles import Alignment, Font, PatternFill
        folder = Path(folder)
        crs = crs if crs in self.LOC_CRS else "9377"
        data = store.load(folder)
        if store.ensure_equipment(folder, data):
            data = store.save_found(folder, data, "Equipos detectados en las carpetas de cámara")
        pr = data["proyecto"]
        camp = pr.get("nombre") or pr.get("nombre_carpeta") or folder.name
        label, ex, ny = self.LOC_CRS[crs]
        cols = self.loc_columns(crs)
        rows = []
        for c in self._camera_rows(data, []):
            e = n = ""
            if c["lat"] is not None:
                if crs == "4326":
                    e, n = round(float(c["lat"]), 7), round(float(c["lon"]), 7)
                else:
                    try:
                        e, n = G.to_projected(c["lat"], c["lon"], int(crs))
                    except G.GeoError:
                        e = n = ""
            last = (c.get("periodos") or [{}])[-1]
            # el sitio es la finca o localidad; si aún no tiene, se prellena con el nombre de la campaña
            rows.append([c["camara"], c.get("localidad") or camp, e, n,
                         (last.get("instalacion") or "")[:16], (last.get("retiro") or "")[:16],
                         c["incertidumbre_m"] if c["incertidumbre_m"] not in (None, "") else ""])
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Ubicaciones"
        # fila 1: la campaña (como el título de la tabla en crAIX); fila 2: las mismas columnas de la tabla
        ws.append([f"Campaña: {camp}   ·   Id: {pr['id']}   ·   Sistema: {label}"])
        ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(cols))
        ws.append(cols)
        for r in rows:
            ws.append(r)
        head = PatternFill("solid", fgColor="0D3B44")
        known = PatternFill("solid", fgColor="EEF3F4")
        for cell in ws[1]:
            cell.font = Font(bold=True, color="0D3B44", size=12)
        for cell in ws[2]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = head
            cell.alignment = Alignment(vertical="center")
        notes = {
            "Cámara": "Nombre de la carpeta de la cámara. Ya viene lleno: no lo cambie.",
            "Sitio": "Finca o localidad donde se instalaron las cámaras. Viene con el nombre de la campaña; cámbielo si "
                     "una cámara quedó en otro lugar. Cada cámara conserva su propia coordenada.",
            ex: f"{label}. Si la cámara ya tenía ubicación, viene convertida a este sistema.",
            ny: f"{label}.",
            "Instalación": "Fecha y hora de instalación: AAAA-MM-DD HH:MM (por ejemplo 2025-05-01 09:30).",
            "Retiro": "Fecha y hora de retiro: AAAA-MM-DD HH:MM.",
            "Incertidumbre (m)": "Precisión del GPS en metros (opcional), entre 1 y 10 000."}
        for cell in ws[2]:
            if cell.value in notes:
                cell.comment = Comment(notes[cell.value], "crAIX")
        widths = [14, 26, 16, 16, 19, 19, 18]
        for i, w in enumerate(widths):
            ws.column_dimensions[openpyxl.utils.get_column_letter(i + 1)].width = w
        for row in ws.iter_rows(min_row=3, max_row=len(rows) + 2):
            row[0].fill = known
            row[0].font = Font(color="3E5560")
            for cell in row[4:6]:
                cell.number_format = "@"          # texto: Excel no cambia el formato de la fecha
            for cell in row[2:4]:
                if isinstance(cell.value, float):
                    cell.number_format = "0.0000000" if crs == "4326" else "0.00"
        ws.freeze_panes = "A3"
        info = wb.create_sheet("Instrucciones")
        for line in [["Plantilla de ubicaciones de crAIX"], [], ["Campaña", camp], ["Id de la campaña", pr["id"]],
                     ["Carpeta", pr.get("nombre_carpeta") or folder.name], ["Sistema de coordenadas", label],
                     ["Generada", dt.datetime.now().strftime("%Y-%m-%d %H:%M")], [],
                     ["Cómo usarla", "Complete las celdas vacías (coordenadas, instalación y retiro) en la hoja «Ubicaciones». "
                                     "Lo que ya trae es lo que crAIX tiene guardado. Luego impórtela en «Completar ubicaciones»: "
                                     "verá cada punto en el mapa antes de guardar."],
                     ["Fechas", "AAAA-MM-DD HH:MM. Una fecha sin hora se toma a las 00:00."],
                     ["Decimales", "Coma o punto."]]:
            info.append(line)
        info["A1"].font = Font(bold=True, size=13)
        info.column_dimensions["A"].width = 24
        info.column_dimensions["B"].width = 90
        buf = io.BytesIO()
        wb.save(buf)
        safe = re.sub(r"[^\w\- ]+", "", camp).strip().replace(" ", "_") or "campana"
        return f"ubicaciones_{safe}.xlsx", buf.getvalue()

    def parse_locations_file(self, folder: Path, blob: bytes, name: str) -> dict:
        """Lee una plantilla de ubicaciones (Excel o CSV) y devuelve sus filas con las claves de la tabla
        «Completar ubicaciones». No guarda nada: la tabla muestra cada punto antes de guardar."""
        import csv
        import io
        import re
        import unicodedata
        rows: list[list] = []
        if name.lower().endswith((".xlsx", ".xlsm")):
            import openpyxl
            wb = openpyxl.load_workbook(io.BytesIO(blob), data_only=True, read_only=True)
            ws = wb["Ubicaciones"] if "Ubicaciones" in wb.sheetnames else wb.worksheets[0]
            rows = [list(r) for r in ws.iter_rows(values_only=True)]
        else:
            text = blob.decode("utf-8-sig", errors="replace")
            delim = ";" if text.split("\n", 1)[0].count(";") >= text.split("\n", 1)[0].count(",") else ","
            rows = [r for r in csv.reader(io.StringIO(text), delimiter=delim)]
        rows = [r for r in rows if any(v not in (None, "") for v in r)]
        if not rows:
            raise ValueError("El archivo no tiene filas.")
        title = " ".join(str(v) for v in rows[0] if v not in (None, ""))

        def norm(t):
            t = unicodedata.normalize("NFD", str(t or "")).encode("ascii", "ignore").decode().lower().strip()
            return t

        def key(h):
            t = norm(h)
            if "campa" in t:
                return "campana"
            if "camara" in t or "equipo" in t:
                return "camara"
            if "sitio" in t or "estacion" in t:
                return "sitio"
            if t.startswith("este") or t in ("x", "easting"):
                return "este"
            if t.startswith("norte") or t in ("y", "northing"):
                return "norte"
            if t.startswith("lat"):
                return "lat"
            if t.startswith("lon"):
                return "lon"
            if "instal" in t:
                return "instalacion"
            if "retiro" in t:
                return "retiro"
            if "incert" in t or "precision" in t:
                return "incertidumbre_m"
            return None
        # la fila de encabezados es la primera (de las 6 iniciales) que tiene la columna «Cámara»
        hdr = next((i for i, r in enumerate(rows[:6]) if "camara" in [key(h) for h in r]), None)
        if hdr is None:
            raise ValueError("No se encontró la columna «Cámara» en el archivo.")
        keys = [key(h) for h in rows[hdr]]
        title = " ".join(" ".join(str(v) for v in r if v not in (None, "")) for r in rows[:hdr])
        rows = rows[hdr:]

        def when(v):
            if v in (None, ""):
                return ""
            if isinstance(v, dt.datetime):
                return v.strftime("%Y-%m-%d %H:%M") if (v.hour or v.minute) else v.strftime("%Y-%m-%d")
            if isinstance(v, dt.date):
                return v.isoformat()
            if isinstance(v, (int, float)) and 20000 < float(v) < 80000:      # fecha de Excel como número
                d = dt.datetime(1899, 12, 30) + dt.timedelta(days=float(v))
                return d.strftime("%Y-%m-%d %H:%M") if (d.hour or d.minute) else d.strftime("%Y-%m-%d")
            return str(v).strip()

        def num(v):
            if v in (None, ""):
                return ""
            if isinstance(v, float):
                return repr(v)
            return str(v).strip()
        out, campaigns, dup = [], set(), []
        if title:
            m = re.search(r"Campa[nñ]a:\s*(.+?)(?:\s*·|\s+Id:|\s+Sistema:|$)", title)
            if m:
                campaigns.add(m.group(1).strip())
        crs = next((code for code, (lbl, *_x) in self.LOC_CRS.items() if lbl in title), None)
        for r in rows[1:]:
            item = {}
            for k, v in zip(keys, r):
                if not k:
                    continue
                if k in ("instalacion", "retiro"):
                    item[k] = when(v)
                elif k in ("este", "norte", "lat", "lon", "incertidumbre_m"):
                    item[k] = num(v)
                else:
                    item[k] = str(v).strip() if v not in (None, "") else ""
            if not item.get("camara"):
                continue
            if item.get("campana"):
                campaigns.add(item["campana"])
            if any(norm(x["camara"]) == norm(item["camara"]) for x in out):
                dup.append(item["camara"])
            out.append(item)
        pr = store.load(folder)["proyecto"]
        names = {norm(pr.get("nombre")), norm(pr.get("nombre_carpeta")), norm(pr.get("id"))} - {""}
        other = sorted(c for c in campaigns if norm(c) not in names)
        geographic = any(r.get("lat") or r.get("lon") for r in out) and not any(r.get("este") or r.get("norte") for r in out)
        if geographic:
            crs = "4326"
        avisos = []
        if other:
            avisos.append(f"La plantilla dice ser de otra campaña ({', '.join(other)}), no de «{pr.get('nombre')}». "
                          "Revise que sea el archivo correcto antes de guardar.")
        if dup:
            avisos.append(f"Cámaras repetidas en el archivo: {', '.join(sorted(set(dup)))}. Se usa la última fila de cada una.")
        return {"filas": out, "geograficas": geographic, "crs": crs, "aviso": " ".join(avisos) or None}

    def scan_gps(self, folder: Path, camera: str) -> list[dict]:
        ds = self.dataset(folder)
        out = []
        for m in ds.media:
            if m["camara"] != camera:
                continue
            g = G.gps_from_media(folder / m["ruta"])
            if g:
                out.append({**g, "archivo": m["archivo"], "media_id": m["id"], "despliegue_id": m.get("despliegue_id")})
            if len(out) >= 20:
                break
        return out

    # ----------------------------------------------------------------------------------- mapa
    def map_data(self, folder: Path, filters: dict | None = None) -> dict:
        ds, gps = self._dataset_located(folder)
        ds = D.scope(ds, filters)
        media, obs, _ = M.apply_filters(ds, filters or {})
        ep = P.build(obs, ds.project)["episodios"]
        coords = M.coords_of(ds.project)
        pts, without = [], []
        for s in ds.project["estaciones"]:
            deps = [d for d in ds.project["despliegues"] if d.get("estacion_id") == s["id"]]
            n_ev = sum(1 for e in ep if e.get("estacion_id") == s["id"])
            sp = sorted({e["taxon"] for e in ep if e.get("estacion_id") == s["id"]})
            if s["id"] in coords:
                g = next((g for g in ds.project["georreferencias"] if g["estacion_id"] == s["id"] and g["estado"] == "confirmada"), {})
                pts.append({"id": s["id"], "nombre": s.get("nombre"), "lat": coords[s["id"]][0], "lon": coords[s["id"]][1],
                            "incertidumbre_m": g.get("incertidumbre_m"), "eventos": n_ev, "especies": sp,
                            "despliegues": [d["id"] for d in deps]})
            else:
                without.append({"id": s["id"], "nombre": s.get("nombre"), "eventos": n_ev})
        unassigned = sorted({e["nombre"] for e in ds.project["equipos"]
                             if not any(d.get("equipo_id") == e["id"] and d.get("estacion_id") for d in ds.project["despliegues"])})
        return {"puntos": pts, "sin_coordenadas": without, "equipos_sin_estacion": unassigned,
                "camaras": self._camera_rows(ds.project, ep, gps), "bases": self.base_maps(ds.project),
                "proyecto_incompleto": [k for k, v in (("nombre", ds.project["proyecto"].get("nombre")),
                                                       ("zona horaria", ds.project["proyecto"].get("zona_horaria"))) if not v]}

    def detection_map(self, folder: Path, filters: dict | None = None) -> dict:
        """Lecturas del mapa por cámara: detecciones por especie (encuentros independientes, días activos y tasa por
        100 días‑trampa) y especies registradas por cámara. Cada cámara se muestra en su punto, sin interpolar: lo
        que ocurre entre cámaras no se observó.

        Estados por cámara para una especie:
          * detectada · tasa = encuentros / días activos × 100 (si se conoce el esfuerzo de la cámara);
          * detectada sin tasa: faltan fechas de instalación o retiro (se muestran los encuentros verificados);
          * sin detecciones: cámara con esfuerzo conocido y revisión completa (círculo vacío);
          * sin dato: esfuerzo desconocido o revisión incompleta (gris): la ausencia no se puede afirmar."""
        ds, gps = self._dataset_located(folder)
        ds = D.scope(ds, filters)
        f = filters or {}
        media, obs, mf = M.apply_filters(ds, f)
        ep = P.build(obs, ds.project)["episodios"]
        es = E.summary(ds.project, desde=mf["desde"], hasta=mf["hasta"], stations=mf["stations"], campaign=mf["campaign"],
                       equipment=mf["equipment"], deployment=mf["deployment"])
        rows = self._camera_rows(ds.project, ep, gps)
        hours = es["horas_despliegue"]
        deps_by_eq: dict[str, list[dict]] = {}
        for d in ds.project["despliegues"]:
            deps_by_eq.setdefault(d.get("equipo_id"), []).append(d)
        out_cams = []
        for r in rows:
            eq = next((e for e in ds.project["equipos"] if e["id"] == r["equipo_id"]), {})
            cam = eq.get("carpeta") or r["camara"]
            deps = deps_by_eq.get(r["equipo_id"], [])
            known = [d for d in deps if d["id"] in hours]
            effort_known = bool(deps) and len(known) == len(deps)
            days = round(sum(hours[d["id"]] for d in known) / 24, 2) if known else None
            cm = [m for m in media if m["camara"] == cam]
            pending_review = sum(1 for m in cm if m.get("estado_carpeta") == "sin_procesar" or m.get("revision") == "pendiente")
            pending_species = sum(1 for c in ds.crops if c.get("camara") == cam and not c.get("verificado"))
            fechas = sorted(m["inicio"][:10] for m in cm if m.get("inicio"))
            taxa: dict[str, dict] = {}
            for e in ep:
                if cam not in (e.get("camaras") or []):
                    continue
                t = taxa.setdefault(e["taxon_clave"], {"taxon": e["taxon"], "nombre_comun": e.get("nombre_comun") or "",
                                                       "rango": e.get("rango"), "encuentros": 0, "ids": []})
                t["encuentros"] += 1
                t["ids"].append(e["id"])
            for t in taxa.values():
                t["tasa"] = round(100.0 * t["encuentros"] / days, 2) if effort_known and days else None
            out_cams.append({
                "equipo_id": r["equipo_id"], "camara": r["camara"], "carpeta": cam, "estacion": r["estacion"],
                "estacion_id": r["estacion_id"], "despliegue_id": r["despliegue_id"], "lat": r["lat"], "lon": r["lon"],
                "ubicada": r["lat"] is not None, "dias_activos": days if effort_known else None,
                "dias_parciales": days if not effort_known else None, "esfuerzo_conocido": effort_known,
                "instalacion": min((d.get("instalacion") for d in deps if d.get("instalacion")), default=None),
                "retiro": max((d.get("retiro") for d in deps if d.get("retiro")), default=None),
                "archivos_desde": fechas[0] if fechas else None, "archivos_hasta": fechas[-1] if fechas else None,
                "archivos": len(cm), "pendientes_revision": pending_review, "pendientes_especie": pending_species,
                "revision_completa": bool(cm) and not pending_review and not pending_species,
                "taxones": taxa,
                "especies": sorted(t["taxon"] for t in taxa.values() if t["rango"] in ("species", "subspecies"))})
        species = {}
        for c in out_cams:
            for k, t in c["taxones"].items():
                s = species.setdefault(k, {"taxon_clave": k, "taxon": t["taxon"], "nombre_comun": t["nombre_comun"],
                                           "rango": t["rango"], "encuentros": 0, "camaras": 0})
                s["encuentros"] += t["encuentros"]
                s["camaras"] += 1
        return {"camaras": out_cams,
                "especies": sorted(species.values(), key=lambda s: (s["rango"] not in ("species", "subspecies"), s["taxon"])),
                "criterio": {"umbral_min": ds.project["politicas"]["episodio"]["umbral_min"]}}

    def base_maps(self, project: dict | None = None) -> list[dict]:
        """Mapas base de datos abiertos. Solo se piden teselas al ver el mapa (se envia el area visible, nunca
        medios ni registros). Sin conexion el mapa queda sin fondo y se avisa."""
        out = [
            {"id": "satelital", "nombre": "Satelital", "proveedor": "Sentinel-2 cloudless 2016 (EOX)",
             "url": "https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless_3857/default/g/{z}/{y}/{x}.jpg",
             "atribucion": '<a href="https://s2maps.eu" target="_blank" rel="noopener">Sentinel-2 cloudless - https://s2maps.eu</a> '
                           'by <a href="https://eox.at" target="_blank" rel="noopener">EOX IT Services GmbH</a> '
                           '(Contains modified Copernicus Sentinel data 2016 &amp; 2017)',
             "licencia": "CC BY 4.0", "fecha_imagen": "mosaico 2016–2017", "max_zoom": 18, "max_native_zoom": 14,
             "resolucion_m": 10},
            {"id": "mapa", "nombre": "Mapa", "proveedor": "OpenStreetMap",
             "url": "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
             "atribucion": '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">'
                           'OpenStreetMap</a> contributors',
             "licencia": "ODbL (datos) · CC BY-SA (teselas)", "fecha_imagen": "cartografía actualizada por la comunidad",
             "max_zoom": 19},
        ]
        mcfg = self.settings.section("analitica").get("mapa") or {}
        import os
        key = os.environ.get(mcfg.get("variable_clave") or "", "") if mcfg.get("variable_clave") else ""
        if mcfg.get("url_teselas") and ("{key}" not in mcfg["url_teselas"] or key):
            out.append({"id": "propio", "nombre": mcfg.get("proveedor") or "Proveedor propio",
                        "proveedor": mcfg.get("proveedor") or "", "url": mcfg["url_teselas"].replace("{key}", key),
                        "atribucion": mcfg.get("atribucion") or "", "licencia": "según el proveedor",
                        "fecha_imagen": mcfg.get("fecha_imagen") or "no informada", "max_zoom": mcfg.get("max_zoom") or 19})
        own = ((project or {}).get("proyecto") or {}).get("capa_propia")
        if own and own.get("url"):
            out.insert(0, {"id": "propia", "nombre": own.get("nombre") or "Capa propia", "proveedor": own.get("nombre") or "Capa propia",
                           "tipo": own.get("tipo") or "xyz", "url": own["url"], "capas": own.get("capas") or "",
                           "atribucion": own.get("atribucion") or "", "licencia": own.get("licencia") or "según el proveedor",
                           "fecha_imagen": own.get("fecha_imagen") or "no informada", "max_zoom": own.get("max_zoom") or 20,
                           "propia": True})
        return out

    @staticmethod
    def _camera_rows(project: dict, episodes: list[dict], gps: dict | None = None) -> list[dict]:
        """Una fila por camara (equipo): su despliegue vigente, su estacion, el estado de la ubicacion, de donde
        salio (y que archivo la respalda) y lo que dice el GPS de sus archivos."""
        rows = []
        gps = gps or {}
        for eq in project["equipos"]:
            deps = [d for d in project["despliegues"] if d.get("equipo_id") == eq["id"]]
            # despliegue vigente: el abierto (sin retiro) mas reciente; si todos cerraron, el ultimo instalado
            dep = max(deps, key=lambda d: (d.get("retiro") is None, d.get("instalacion") or "")) if deps else None
            st = next((s for s in project["estaciones"] if dep and s["id"] == dep.get("estacion_id")), None)
            geos = [g for g in project["georreferencias"] if st and g["estacion_id"] == st["id"]]
            conf = [g for g in geos if g.get("estado") == "confirmada" and not g.get("vigente_hasta")]
            conflict = [g for g in geos if g.get("estado") in ("conflicto", "sugerida")]
            state = "conflicto" if conflict else "ubicada" if conf else "pendiente"
            g = conf[-1] if conf else None
            gi = gps.get(eq.get("carpeta")) or {"sitios": [], "atipicos": 0}
            # periodos de instalacion de esta camara, con su sitio (una ubicacion pertenece a un sitio y periodo)
            periods = []
            for d in sorted(deps, key=lambda d: d.get("instalacion") or ""):
                s2 = next((s for s in project["estaciones"] if s["id"] == d.get("estacion_id")), None)
                g2 = next((x for x in reversed(project["georreferencias"]) if s2 and x["estacion_id"] == s2["id"]
                           and x.get("estado") == "confirmada"), None)
                periods.append({"despliegue_id": d["id"], "estacion": (s2 or {}).get("nombre", ""),
                                "instalacion": d.get("instalacion"), "retiro": d.get("retiro"),
                                "lat": g2["lat"] if g2 else None, "lon": g2["lon"] if g2 else None})
            if state != "conflicto" and len(gi["sitios"]) > 1 and len(deps) == 1:
                state = "traslado"
            rows.append({"equipo_id": eq["id"], "camara": eq.get("nombre") or eq.get("carpeta"),
                         "estacion_id": st["id"] if st else None, "estacion": (st or {}).get("nombre", ""),
                         "localidad": (st or {}).get("localidad", ""),
                         "despliegue_id": dep["id"] if dep else None, "despliegues": len(deps),
                         "periodo_completo": bool(dep and dep.get("instalacion") and dep.get("retiro")),
                         "estado": state, "lat": g["lat"] if g else None, "lon": g["lon"] if g else None,
                         "crs_original": g.get("crs") if g else "", "original": g.get("original") if g else "",
                         "fuente": g.get("fuente") if g else "", "incertidumbre_m": g.get("incertidumbre_m") if g else None,
                         "conflictos": [{"id": c["id"], "lat": c["lat"], "lon": c["lon"], "estado": c["estado"],
                                         "distancia_m": c.get("distancia_m"), "fuente": c.get("fuente")} for c in conflict],
                         "origen": ({"fuente": g.get("fuente"), "fecha": g.get("fecha"), "autor": g.get("verificador"),
                                     "evidencia": g.get("evidencia"), "original": g.get("original"),
                                     "vigente_desde": g.get("vigente_desde"), "vigente_hasta": g.get("vigente_hasta")} if g else None),
                         "periodos": periods,
                         "gps": {"sitios": gi["sitios"], "atipicos": gi["atipicos"],
                                 "difiere_m": (round(G.distance_m((g["lat"], g["lon"]), (gi["sitios"][0]["lat"], gi["sitios"][0]["lon"])))
                                               if g and len(gi["sitios"]) == 1 else None)},
                         "encuentros": sum(1 for e in episodes if eq.get("carpeta") in e.get("camaras", []))})
        return rows

    def location(self, folder: Path, station_id: str, deployment_id: str | None = None,
                 filters: dict | None = None) -> dict:
        """Resumen de una estacion/despliegue: solo sus archivos (por despliegue y fechas, nunca por carpeta)."""
        ds = D.scope(self.dataset(folder), filters)
        f = dict(filters or {})
        f["estaciones"] = [station_id]
        if deployment_id:
            f["despliegue"] = deployment_id
        a = self.analyze(folder, f)
        media, obs, _ = M.apply_filters(ds, f)
        taxa: dict[str, list[str]] = {}           # especies verificadas de cada archivo (para la miniatura)
        for o in obs:
            names = taxa.setdefault(o["media_id"], [])
            label = o.get("nombre_comun") or o.get("taxon")
            label = label[:1].upper() + label[1:] if label else label
            if label and label not in names:
                names.append(label)
        return {"estacion": next((s for s in ds.project["estaciones"] if s["id"] == station_id), {}),
                "despliegues": [d for d in ds.project["despliegues"] if d.get("estacion_id") == station_id],
                "esfuerzo": a["esfuerzo"], "eventos": len(a["episodios"]["lista"]),
                "especies": a["inventario"]["especies_confirmadas"], "conservacion": a["conservacion"]["especies"],
                "grupos": a["grupos"], "calidad": {k: (len(v) if isinstance(v, list) else v)
                                                   for k, v in a["calidad"].items()},
                "medios": [{**_strip(m), "especies": taxa.get(m["id"], [])}
                           for m in sorted(media, key=lambda m: m.get("inicio") or "")]}

    # ----------------------------------------------------------------------------------- fuentes externas
    def refresh_sources(self, folder: Path) -> dict:
        key = str(folder)
        job = self.jobs.get(key)
        if job and job.get("estado") == "en curso":
            return job
        ds = self.dataset(folder)
        taxa = {}
        for o in ds.observations:
            taxa.setdefault(o["taxon_clave"], o)
        job = {"estado": "en curso", "inicio": dt.datetime.now().isoformat(timespec="seconds"), "taxones": len(taxa)}
        self.jobs[key] = job

        def run():
            try:
                T.refresh(folder, list(taxa.values()), self.settings)
                job["estado"] = "terminado"
            except Exception as exc:              # el error queda visible; no cambia categorias
                logger.exception("Fuentes externas")
                job.update(estado="error", error=str(exc))
            job["fin"] = dt.datetime.now().isoformat(timespec="seconds")
        threading.Thread(target=run, name="craix-fuentes", daemon=True).start()
        return job

    # ----------------------------------------------------------------------------------- exportacion
    def media_for_download(self, folder: Path, filters: dict | None = None, group: str = "animales") -> list[str]:
        """Archivos (ruta relativa) para descargar en lote, con los mismos filtros de Analítica (cámara, fechas,
        especie...). group: animales | personas | sin_animales | todos (todos = procesados)."""
        ds = D.scope(self.dataset(folder), filters)
        media, obs, _ = M.apply_filters(ds, filters or {})
        if (filters or {}).get("taxon"):
            ids = {o["media_id"] for o in obs}
            media = [m for m in media if m["id"] in ids]
        keep = {"animales": lambda m: m["estado_carpeta"] == "con_animales",
                "personas": lambda m: m["estado_carpeta"] == "sin_animales" and m.get("persona"),
                "sin_animales": lambda m: m["estado_carpeta"] == "sin_animales" and not m.get("persona"),
                "todos": lambda m: m["estado_carpeta"] != "sin_procesar"}.get(group)
        if keep is None:
            raise ValueError("Grupo de archivos no válido.")
        return [m["ruta"] for m in media if keep(m) and not m.get("duplicado_de")]

    def analysis_tables(self, folder: Path, filters: dict | None = None, unit: str = "camara") -> dict:
        """Un Excel con eventos independientes, esfuerzo, IAR, matriz de deteccion y curva de especies (ver tablas.py)."""
        a = self.analyze(folder, filters, unit)
        ds = D.scope(self.dataset(folder), filters)
        obs = M.apply_filters(ds, filters or {})[1]
        if not obs:
            raise ValueError("No hay especies verificadas con estos filtros: no hay nada que llevar a las tablas.")
        out = self._out_dir(folder, "tablas")
        (out / Tb.NAME).write_bytes(X.to_xlsx_book(Tb.book(ds, obs, a)))
        self._registry_event(folder, "exportacion", f"Tablas de análisis: {len(a['episodios']['lista'])} eventos, versión de datos {a['version_datos']}.",
                             carpeta=out.name, version_datos=a["version_datos"])
        return {"carpeta": str(out), "archivos": [Tb.NAME], "registros": len(obs), "eventos": len(a["episodios"]["lista"]),
                "esfuerzo": a["tasas"]["calculable"], "falta": a["tasas"].get("falta", "")}

    def _out_dir(self, folder: Path, kind: str) -> Path:
        d = store.folder(folder) / "exportaciones" / f"{dt.datetime.now():%Y%m%d_%H%M%S}_{kind}"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def export(self, folder: Path, kind: str, filters: dict | None = None, grain: str = "agregado",
               generalize: float | None = None, author: str = "") -> dict:
        ds = D.scope(self.dataset(folder), filters)
        media, obs, f = M.apply_filters(ds, filters or {})
        ep = P.build(obs, ds.project)
        es = E.summary(ds.project, desde=f["desde"], hasta=f["hasta"], stations=f["stations"], campaign=f["campaign"],
                       equipment=f["equipment"], deployment=f["deployment"])
        tax = T.load(folder)
        meta = {"perfil": f"crAIX-{kind}-{grain}-v1", "grano": grain, "version_datos": self.data_version(ds),
                "politica": ep["politica"], "filtros": filters or {}, "software": f"crAIX {__version__}",
                "generalizacion_grados": generalize, "autor": author,
                "fecha": dt.datetime.now().isoformat(timespec="seconds"),
                "campana": {k: ds.project["proyecto"].get(k) for k in ("id", "nombre", "proyecto_red", "institucion")},
                "criterios": ds.project.get("politicas"),
                "nota": "Ocurrencia = taxón en un episodio independiente; evento de muestreo = despliegue."
                if grain == "agregado" else "Ocurrencia = taxón en un archivo (no es evento independiente)."}
        occ = X.occurrences(ds, obs, ep["episodios"], ds.project, tax, grain, generalize)
        if kind in ("sib", "dwca") and obs and not occ:
            # hay registros verificados pero ninguno entra (p. ej. fuera de las fechas de instalación): se explica
            # en vez de escribir una plantilla de registros vacía
            raise ValueError(self._empty_reason(ds, obs))
        out = self._out_dir(folder, kind)
        files, result = [], {"perfil": meta}
        evs = X.events(ds.project, es, generalize)
        if kind in ("sib", "dwca"):
            v_occ = X.validate(occ, X.REQUIRED_SIB_OCC if kind == "sib" else X.REQUIRED_OCC, "occurrenceID", "occ")
            v_ev = X.validate(evs, X.REQUIRED_EVENT, "eventID", "event")
            result["validacion"] = {"registros": v_occ, "eventos": v_ev}
            excluded = [o for o in obs if o["id"] not in {i for r in occ for i in r["_obs"]}]
            result["excluidas"] = len(excluded)
        if kind == "sib":
            tpls = X.templates()
            for tkind, rows, term_kind in (("registros", occ, "occ"), ("eventos", evs, "event")):
                prof = tpls.get(tkind)
                if prof:
                    sheet = X.match_sheet(prof, term_kind)
                    if sheet:
                        blob, how = X.fill_template(prof, {sheet: rows})
                        name = f"SiB_{tkind}_{Path(prof['archivo']).stem}_diligenciada.xlsx"
                        (out / name).write_bytes(blob)
                        files.append(name)
                        shutil_copy = out / f"SiB_{tkind}_plantilla_vacia_{Path(prof['archivo']).name}"
                        shutil_copy.write_bytes(Path(prof["_xlsx"]).read_bytes())
                        files.append(shutil_copy.name)
                        result[f"plantilla_{tkind}"] = {"archivo": prof["archivo"], "sha256": prof["sha256"],
                                                         "hoja": sheet, "modo": how}
                        continue
                terms = X.OCC_TERMS if term_kind == "occ" else X.EVENT_TERMS
                name = f"BORRADOR_SiB_{tkind}_sin_plantilla_oficial.xlsx"
                (out / name).write_bytes(X.to_xlsx_book([(tkind, terms, [[r.get(t, "") for t in terms] for r in rows]),
                                                         ("LEAME", ["aviso"], [["BORRADOR: no se cargó la plantilla oficial del SiB; "
                                                                                "encabezados Darwin Core estándar. No está validado para SiB."]])]))
                files.append(name)
                result[f"plantilla_{tkind}"] = {"modo": "borrador sin plantilla oficial"}
        if kind == "dwca":
            blob = X.build_dwca(evs if es["horas_despliegue"] else [], occ, ds.project, meta)
            (out / "dwca.zip").write_bytes(blob)
            files.append("dwca.zip")
            result["verificacion"] = X.verify_dwca(blob)
        if kind == "camtrap":
            blob, info = X.camtrap_dp(ds, obs, ep["episodios"], ds.project, es, tax)
            (out / "camtrap-dp.zip").write_bytes(blob)
            files.append("camtrap-dp.zip")
            result["camtrap"] = info
            result["verificacion"] = X.verify_camtrap(blob)
        # manifiesto local de evidencias (rutas internas; no son URL publicas)
        man = [[m["id"], m["camara"], m["archivo"], m["ruta"], m.get("despliegue_id") or "", m.get("inicio") or ""]
               for m in media if any(m["id"] in r["_media"] for r in occ)]
        (out / "manifiesto_evidencias_local.csv").write_bytes(
            X.to_csv(["mediaID", "camara", "archivo", "ruta_relativa", "despliegue", "inicio"], man))
        files.append("manifiesto_evidencias_local.csv")
        # que observaciones respaldaban esta entrega (para rastrearla aunque despues se corrija una identificacion)
        result["observaciones_incluidas"] = sorted({i for r in occ for i in r.get("_obs", [])})
        (out / "perfil_exportacion.json").write_text(json.dumps(_strip(result), ensure_ascii=False, indent=1), encoding="utf-8")
        files.append("perfil_exportacion.json")
        result.update({"carpeta": str(out), "archivos": files})
        label = {"sib": "Entrega SiB", "dwca": "Paquete Darwin Core", "camtrap": "Paquete Camtrap DP"}.get(kind, f"Exportación {kind}")
        self._registry_event(folder, "entrega" if kind in ("sib", "dwca", "camtrap") else "exportacion",
                             f"{label}: {len(occ)} registros ({'encuentros' if grain == 'agregado' else 'archivos'}), "
                             f"versión de datos {meta['version_datos']}.", carpeta=out.name, version_datos=meta["version_datos"])
        return _strip(result)

    def _empty_reason(self, ds: D.Dataset, obs: list[dict]) -> str:
        """Por qué una entrega quedaría sin registros (para no escribir una plantilla vacía sin explicarlo)."""
        if not obs:
            return "No hay registros verificados con estos filtros: no se generó la plantilla."
        out = self.outside_dates(ds, obs)
        if out:
            parts = []
            day = lambda t: "/".join(reversed(str(t)[:10].split("-"))) if t else "sin fecha"   # dd/mm/aaaa
            for r in out:
                inst = "; ".join(f"{day(d['instalacion'])} a {day(d['retiro']) if d['retiro'] else 'sin retiro'}" for d in r["instalaciones"])
                if r["motivo"] == "en_falla":
                    inst += "".join(f", y figura sin funcionar del {day(f['inicio'])} al {day(f['fin'])}" for f in r["fallas"])
                parts.append(f"{r['camara']}: archivos del {day(r['desde'])} al {day(r['hasta'])}" + (f", instalación registrada del {inst}" if inst else ", sin instalación registrada"))
            return ("No se generó la plantilla: ningún registro cae dentro de las fechas de instalación y retiro de su cámara, o caen en una falla ("
                    + " · ".join(parts) + "). Corrija las fechas en «Datos de la campaña» → Instalaciones.")
        return "Los registros no tienen hora de captura: no se generó la plantilla."

    def export_preview(self, folder: Path, kind: str = "registros", filters: dict | None = None,
                       grain: str = "agregado", generalize: float | None = None) -> dict:
        """Revision previa de una entrega SiB sin escribir archivos: plantilla, faltantes agrupados y muestra."""
        ds = D.scope(self.dataset(folder), filters)
        media, obs, f = M.apply_filters(ds, filters or {})
        ep = P.build(obs, ds.project)
        es = E.summary(ds.project, desde=f["desde"], hasta=f["hasta"], stations=f["stations"], campaign=f["campaign"],
                       equipment=f["equipment"], deployment=f["deployment"])
        tax = T.load(folder)
        if kind == "eventos":
            rows = X.events(ds.project, es, generalize)
            v = X.validate(rows, X.REQUIRED_EVENT, "eventID", "event")
            terms = X.EVENT_TERMS
        else:
            rows = X.occurrences(ds, obs, ep["episodios"], ds.project, tax, grain, generalize)
            v = X.validate(rows, X.REQUIRED_SIB_OCC, "occurrenceID", "occ")
            terms = X.OCC_TERMS
        tpl = X.templates().get(kind)
        sheet = X.match_sheet(tpl, "event" if kind == "eventos" else "occ") if tpl else None
        tpl_terms = set(tpl["hojas"][sheet]["columnas"].values()) if sheet else set()
        return _strip({
            "tipo": kind, "filas": len(rows), "especies": len({o["nombre_cientifico"] for o in obs if o["nombre_cientifico"]}),
            "encuentros": len(ep["episodios"]), "sin_persona": sum(r.get("_ver") in ("ia", "sin_nombre") for r in rows), "despliegues_con_esfuerzo": len(es["horas_despliegue"]),
            "plantilla": ({"archivo": tpl["archivo"], "hoja": sheet, "columnas": len(tpl_terms),
                           "sin_dato_crAIX": sorted(tpl_terms - set(terms)),
                           "no_en_plantilla": sorted(set(terms) - tpl_terms)} if tpl else None),
            "estado": ("sin registros" if not rows else "borrador" if not sheet else ("con bloqueantes" if v["errores"] else "lista para descargar")),
            "motivo_vacio": self._empty_reason(ds, obs) if not rows and kind != "eventos" else None,
            "fuera_de_fechas": self.outside_dates(ds, obs) if kind != "eventos" else [],
            "bloqueantes": len(v["errores"]), "advertencias": len(v["advertencias"]),
            "grupos": X.fix_groups(v),
            "muestra": {"columnas": terms, "filas": [[r.get(t, "") for t in terms] for r in rows[:25]]},
        })

    # ----------------------------------------------------------------------------------- reporte
    def report(self, folder: Path, filters: dict | None = None, unit: str = "camara", author: str = "") -> dict:
        ds = D.scope(self.dataset(folder), filters)
        a = self.analyze(folder, filters, unit)
        rdir = store.folder(folder) / "reportes"
        rdir.mkdir(parents=True, exist_ok=True)
        stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        tax = T.load(folder)
        snap = {"fecha_corte": dt.datetime.now().isoformat(timespec="seconds"), "version_datos": a["version_datos"],
                "software": f"crAIX {__version__}", "filtros": filters or {}, "unidad": unit, "autor": author,
                "proyecto": ds.project["proyecto"], "politicas": ds.project["politicas"],
                "ids_incluidos": {"archivos": [m["id"] for m in M.apply_filters(ds, filters or {})[0]],
                                  "eventos": [e["id"] for e in a["episodios"]["lista"]]},
                "exclusiones": a["episodios"]["excluidas"], "esfuerzo": a["esfuerzo"],
                "fuentes": {"taxonomia_conservacion": tax.get("consultas", [])[-1:] or [],
                            "proveedores": a["fuentes"]},
                "conservacion": a["conservacion"],
                "resultados": {"tasas": a["tasas"], "grupos": a["grupos"], "inventario": a["inventario"]}}
        prev = sorted(rdir.glob("*/instantanea.json"))
        diff = None
        if prev:
            old = json.loads(prev[-1].read_text(encoding="utf-8"))
            same = (old.get("unidad") == unit and old.get("filtros") == (filters or {}) and
                    (old.get("politicas") or {}).get("episodio", {}).get("umbral_min") ==
                    ds.project["politicas"]["episodio"]["umbral_min"])
            if same:
                o = {r["taxon"]: r["eventos"] for r in ((old.get("resultados") or {}).get("tasas") or {}).get("filas", [])}
                n = {r["taxon"]: r["eventos"] for r in a["tasas"].get("filas", [])}
                diff = {"comparable": True, "eventos": {k: (o.get(k, 0), n.get(k, 0)) for k in sorted(set(o) | set(n))
                                                        if o.get(k, 0) != n.get(k, 0)}}
            else:
                diff = {"comparable": False, "motivo": "El reporte anterior usó otros filtros, unidad o umbral: no se comparan."}
        mp = self.map_data(folder, filters)
        html = R.render(a, snap, diff, R.map_svg(mp["puntos"], [s["nombre"] for s in mp["sin_coordenadas"]]))
        d, k = rdir / stamp, 1
        while d.exists():
            k += 1
            d = rdir / f"{stamp}_{k}"
        d.mkdir()
        (d / "reporte.html").write_text(html, encoding="utf-8")
        (d / "instantanea.json").write_text(json.dumps(_strip(snap), ensure_ascii=False, indent=1), encoding="utf-8")
        (d / "tablas.xlsx").write_bytes(X.to_xlsx_book(Tb.book(ds, M.apply_filters(ds, filters or {})[1], a)))
        self._registry_event(folder, "informe", f"Informe generado: {len(a['episodios']['lista'])} encuentros, "
                             f"{a['inventario'].get('n_especies', 0)} especies, versión de datos {a['version_datos']}.",
                             carpeta=d.name, version_datos=a["version_datos"])
        return {"carpeta": str(d), "archivos": ["reporte.html", "instantanea.json", "tablas.xlsx"], "cambios": diff}

    def history(self, folder: Path) -> dict:
        """Reportes y exportaciones anteriores con fecha legible (la carpeta conserva la marca de tiempo)."""
        base = store.folder(folder)

        def when(name: str) -> str:
            try:
                return dt.datetime.strptime(name[:15], "%Y%m%d_%H%M%S").isoformat(timespec="minutes")
            except ValueError:
                return ""
        out = {"reportes": [], "exportaciones": []}
        for d in sorted((base / "reportes").glob("*/"), reverse=True) if (base / "reportes").exists() else []:
            snap = {}
            try:
                snap = json.loads((d / "instantanea.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass
            out["reportes"].append({"carpeta": d.name, "fecha": when(d.name), "filtros": snap.get("filtros") or {},
                                    "version_datos": snap.get("version_datos"), "archivos": sorted(p.name for p in d.iterdir())})
        for d in sorted((base / "exportaciones").glob("*/"), reverse=True) if (base / "exportaciones").exists() else []:
            perfil = {}
            try:
                perfil = json.loads((d / "perfil_exportacion.json").read_text(encoding="utf-8")).get("perfil", {})
            except (OSError, ValueError):
                pass
            out["exportaciones"].append({"carpeta": d.name, "fecha": when(d.name), "tipo": d.name[16:],
                                         "perfil": perfil.get("perfil"), "grano": perfil.get("grano"),
                                         "archivos": sorted(p.name for p in d.iterdir())})
        return out

    def reports(self, folder: Path) -> list[str]:
        rdir = store.folder(folder) / "reportes"
        return sorted((p.name for p in rdir.iterdir() if p.is_dir()), reverse=True) if rdir.exists() else []

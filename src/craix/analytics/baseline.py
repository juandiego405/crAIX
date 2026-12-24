"""
Linea base manual configurable: cuanto tardaria una persona en hacer A MANO el mismo trabajo que crAIX deja
terminado (revisar presencia/ausencia, identificar y contar cuando corresponde, registrar los datos y completar
la verificacion).

* Categorias EXCLUYENTES y en orden: cada archivo cae en la primera que cumple (tipo, con/sin animales,
  duracion del video y, opcionalmente, un minimo de individuos para los casos dificiles). Un archivo nunca se
  cuenta dos veces. Los videos fuera de los rangos definidos quedan «sin categoria» y no se suman: no reciben
  automaticamente el tiempo de los videos cortos.
* Tareas por lote (organizacion, consultas taxonomicas o de conservacion, tabla final...) se cobran una vez por
  lote, por especie o por camara, nunca por archivo.
* Escenarios: factores configurables sobre la linea base (no son intervalos de confianza).
* Mediciones del equipo para calibrar: promedio por archivo (para estimar el total), mediana, dispersion y
  tamano de muestra.
* Cada cambio guarda una version nueva con fecha y descripcion; las anteriores quedan en el historial.
"""

from __future__ import annotations

import copy
import datetime as dt
import json
import statistics
import threading
import uuid
from pathlib import Path

from ..paths import resolve

FILE = "config/linea_base_manual.json"
SCOPE = ("Resultado equivalente por archivo: revisar presencia/ausencia, identificar la especie y contar los "
         "individuos cuando corresponde, registrar los datos en la tabla y completar la verificación.")
TOOL = "Revisión manual: visor de archivos y hoja de cálculo"
INC_EMPTY = "Abrir y mirar el archivo completo, confirmar que no hay animales y registrarlo en la tabla."
INC_ANIMALS = ("Abrir y mirar el archivo completo, identificar la especie, contar los individuos visibles a la vez "
               "y registrar especie, conteo, fecha y cámara en la tabla.")
EXCLUDED = ("Organización de carpetas, consultas taxonómicas o de conservación compartidas y preparación de la "
            "tabla final (se registran como tareas por lote para no cobrarlas por archivo).")


def _cat(cid, nombre, tipo, animales, segundos, dur=(None, None), ind_min=None):
    return {"id": cid, "nombre": nombre, "tipo": tipo, "animales": animales,
            "dur_min": dur[0], "dur_max": dur[1], "ind_min": ind_min, "segundos": segundos,
            "procedencia": "supuesto", "referencia": None, "seccion": "",
            "tareas_incluidas": INC_ANIMALS if animales else INC_EMPTY, "tareas_excluidas": EXCLUDED,
            "herramienta": TOOL, "medicion": None}


STANDARD_NAME = "Configuración estándar crAIX"
STANDARD_NOTE = ("Supuestos operativos equilibrados para un cálculo aproximado, sin calibrar. Parten de los cuatro "
                 "supuestos iniciales (10 s, 45 s, 20 s y 90 s) y los extienden a otras duraciones, a grupos "
                 "numerosos y a las tareas que se hacen una sola vez. No son promedios científicos: reemplácelos "
                 "por mediciones del equipo cuando las tenga.")
INC_GROUP = ("Lo mismo que un archivo con animales, más volver a mirar para contar un grupo numeroso (5 o más "
             "individuos visibles a la vez).")


def standard_categories() -> list[dict]:
    """Categorias de la configuracion estandar (excluyentes por orden: los grupos numerosos van antes)."""
    cats = [
        # imagenes
        _cat("img_vacia", "Imagen sin animales", "imagen", False, 10),
        _cat("img_grupo", "Imagen con 5 o más individuos", "imagen", True, 75, ind_min=5),
        _cat("img_animales", "Imagen con animales", "imagen", True, 45),
        # videos sin animales: mirarlo completo una vez y registrarlo
        _cat("vid_vacio_0_9", "Video sin animales, menos de 10 s", "video", False, 15, (0, 9)),
        _cat("vid_vacio_10_20", "Video sin animales, 10–20 s", "video", False, 20, (10, 20)),
        _cat("vid_vacio_21_60", "Video sin animales, 21–60 s", "video", False, 50, (21, 60)),
        _cat("vid_vacio_61_120", "Video sin animales, 61–120 s", "video", False, 100, (61, 120)),
        # videos con grupos numerosos: hay que volver a mirarlos para contar
        _cat("vid_grupo_0_20", "Video con 5 o más individuos, hasta 20 s", "video", True, 150, (0, 20), ind_min=5),
        _cat("vid_grupo_21_120", "Video con 5 o más individuos, 21–120 s", "video", True, 300, (21, 120), ind_min=5),
        # videos con animales
        _cat("vid_animales_0_9", "Video con animales, menos de 10 s", "video", True, 70, (0, 9)),
        _cat("vid_animales_10_20", "Video con animales, 10–20 s", "video", True, 90, (10, 20)),
        _cat("vid_animales_21_60", "Video con animales, 21–60 s", "video", True, 150, (21, 60)),
        _cat("vid_animales_61_120", "Video con animales, 61–120 s", "video", True, 240, (61, 120)),
    ]
    for c in cats:
        if c.get("ind_min"):
            c["tareas_incluidas"] = INC_GROUP
    return cats


def initial_categories() -> list[dict]:
    """Los cuatro supuestos iniciales sin calibrar (10 s, 45 s, 20 s y 90 s), tal como se definieron."""
    return [
        _cat("img_vacia", "Imagen sin animales", "imagen", False, 10),
        _cat("img_animales", "Imagen con animales", "imagen", True, 45),
        _cat("vid_vacio_10_20", "Video sin animales, 10–20 s", "video", False, 20, (10, 20)),
        _cat("vid_animales_10_20", "Video con animales, 10–20 s", "video", True, 90, (10, 20)),
    ]


def standard_tasks() -> list[dict]:
    """Tareas que a mano se hacen una sola vez (por lote, especie o camara), nunca por archivo."""
    def t(nombre, segundos, unidad, nota):
        return {"nombre": nombre, "segundos": segundos, "unidad": unidad, "procedencia": "supuesto", "nota": nota}
    return [
        t("Organizar e importar los archivos del lote", 900, "lote",
          "Copiar de las memorias, ordenar por cámara y preparar la hoja de cálculo."),
        t("Revisar fecha, hora y datos de la cámara", 120, "camara",
          "Confirmar que el reloj de la cámara y su código son correctos."),
        t("Consulta taxonómica y de conservación", 180, "especie",
          "Una vez por especie: nombre científico, categoría de amenaza y verificación con la guía."),
        t("Preparar y controlar la tabla final", 1200, "lote",
          "Unificar, revisar errores de digitación y dejar la tabla lista para el informe."),
    ]


def standard_scenarios() -> list[dict]:
    return [{"nombre": "Revisión rápida (× 0,6)", "factor": 0.6}, {"nombre": "Estándar", "factor": 1.0},
            {"nombre": "Revisión detallada (× 1,5)", "factor": 1.5}]


def _signature(data: dict) -> tuple:
    cats = tuple((c.get("id"), c.get("tipo"), bool(c.get("animales")), c.get("dur_min"), c.get("dur_max"),
                  c.get("ind_min"), float(c.get("segundos") or 0), c.get("procedencia")) for c in data.get("categorias") or [])
    tasks = tuple((t.get("nombre"), float(t.get("segundos") or 0), t.get("unidad")) for t in data.get("tareas_lote") or [])
    return cats, tasks


def is_standard(data: dict) -> bool:
    ref = {"categorias": standard_categories(), "tareas_lote": standard_tasks()}
    return _signature(data) == _signature(ref)


def _old_untouched_default(data: dict) -> bool:
    """La primera version (cuatro supuestos, sin cambios del usuario): se pasa sola a la configuracion estandar."""
    ids = [c.get("id") for c in data.get("categorias") or []]
    return (int(data.get("version", 1)) == 1 and not data.get("historial") and not data.get("tareas_lote")
            and not data.get("mediciones")
            and ids == ["img_vacia", "img_animales", "vid_vacio_10_20", "vid_animales_10_20"]
            and [float(c.get("segundos") or 0) for c in data["categorias"]] == [10, 45, 20, 90]
            and all(c.get("procedencia") == "supuesto" for c in data["categorias"]))


def default_baseline() -> dict:
    return {
        "version": 1,
        "fecha": dt.datetime.now().isoformat(timespec="seconds"),
        "cambio": f"{STANDARD_NAME} (supuestos sin calibrar)",
        "alcance_tareas": SCOPE,
        "categorias": standard_categories(),
        "tareas_lote": standard_tasks(),
        "escenarios": standard_scenarios(),
        "mediciones": [],
        "historial": [],
    }


UNITS = {"lote": "una vez por lote", "especie": "una vez por especie", "camara": "una vez por cámara"}


class Baseline:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else resolve(FILE)
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ lectura / escritura
    def load(self) -> dict:
        if self.path.exists():
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                base = default_baseline()
                for k, v in base.items():
                    data.setdefault(k, v)
                if _old_untouched_default(data):
                    return self._upgrade_to_standard(data)
                return data
            except Exception:
                pass
        return default_baseline()

    def _upgrade_to_standard(self, data: dict) -> dict:
        """La version 1 de cuatro supuestos nunca se edito: queda como historial y rige la configuracion estandar."""
        new = default_baseline()
        snap = {k: v for k, v in data.items() if k not in ("historial", "mediciones")}
        new["historial"] = [snap]
        new["version"] = 2
        new["cambio"] = f"{STANDARD_NAME}: amplía los cuatro supuestos iniciales (sin calibrar)"
        try:
            self._write(new)
        except OSError:
            pass
        return new

    def apply_standard(self) -> dict:
        """Vuelve a la configuracion estandar como una version nueva (las mediciones se conservan)."""
        return self.save({"categorias": standard_categories(), "tareas_lote": standard_tasks(),
                          "escenarios": standard_scenarios(), "alcance_tareas": SCOPE},
                         "Se aplicó la configuración estándar crAIX (supuestos sin calibrar)")

    def _write(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    def save(self, changes: dict, cambio: str) -> dict:
        """Guarda una version nueva con los cambios (categorias, tareas por lote, escenarios, alcance)."""
        with self._lock:
            cur = self.load()
            new = copy.deepcopy(cur)
            for key in ("categorias", "tareas_lote", "escenarios", "alcance_tareas"):
                if key in changes and changes[key] is not None:
                    new[key] = changes[key]
            validate(new)
            snap = {k: v for k, v in cur.items() if k not in ("historial", "mediciones")}
            new["historial"] = (cur.get("historial") or []) + [snap]
            new["version"] = int(cur.get("version", 1)) + 1
            new["fecha"] = dt.datetime.now().isoformat(timespec="seconds")
            new["cambio"] = (cambio or "").strip() or "Cambio en la línea base"
            self._write(new)
            return new

    # ------------------------------------------------------------------ mediciones (calibracion)
    def add_measurement(self, m: dict) -> dict:
        with self._lock:
            data = self.load()
            seg, n = float(m.get("segundos") or 0), int(m.get("archivos") or 0)
            if seg <= 0 or n <= 0:
                raise ValueError("La medición necesita una duración y una cantidad de archivos mayores que cero.")
            if not any(c["id"] == m.get("categoria") for c in data["categorias"]):
                raise ValueError("Elija la categoría medida.")
            data["mediciones"].append({
                "id": uuid.uuid4().hex[:8], "categoria": m["categoria"], "tarea": (m.get("tarea") or "").strip(),
                "persona": (m.get("persona") or "").strip(), "segundos": seg, "archivos": n,
                "herramienta": (m.get("herramienta") or "").strip(), "fecha": m.get("fecha") or dt.date.today().isoformat(),
                "experiencia": (m.get("experiencia") or "").strip(), "nota": (m.get("nota") or "").strip()})
            self._write(data)
            return data

    def delete_measurement(self, mid: str) -> dict:
        with self._lock:
            data = self.load()
            data["mediciones"] = [m for m in data["mediciones"] if m["id"] != mid]
            self._write(data)
            return data

    def calibrate(self, category_id: str) -> dict:
        """Sustituye el tiempo de la categoria por el promedio medido (nueva version de la linea base)."""
        data = self.load()
        st = measurement_stats(data).get(category_id)
        if not st or not st["n"]:
            raise ValueError("Esa categoría no tiene mediciones.")
        cats = copy.deepcopy(data["categorias"])
        for c in cats:
            if c["id"] == category_id:
                c["segundos"] = round(st["promedio"], 2)
                c["procedencia"] = "medicion"
                c["referencia"], c["seccion"] = None, ""
                c["herramienta"] = ", ".join(st["herramientas"]) or c.get("herramienta", "")
                c["medicion"] = {"fecha": st["ultima_fecha"], "n": st["n"], "archivos": st["archivos"],
                                 "mediana": st["mediana"], "desviacion": st["desviacion"],
                                 "minimo": st["minimo"], "maximo": st["maximo"],
                                 "experiencia": "; ".join(st["experiencias"]), "personas": st["personas"]}
        return self.save({"categorias": cats}, f"Calibración con mediciones propias: {category_id}")


def validate(data: dict) -> None:
    ids = set()
    for c in data["categorias"]:
        if not c.get("id") or c["id"] in ids:
            raise ValueError("Cada categoría necesita un identificador único.")
        ids.add(c["id"])
        if c.get("tipo") not in ("imagen", "video"):
            raise ValueError(f"Tipo de archivo no válido en «{c.get('nombre')}».")
        if c.get("segundos") is None or float(c["segundos"]) < 0:
            raise ValueError(f"Tiempo no válido en «{c.get('nombre')}».")
        lo, hi = c.get("dur_min"), c.get("dur_max")
        if lo is not None and hi is not None and float(lo) > float(hi):
            raise ValueError(f"Duración mínima mayor que la máxima en «{c.get('nombre')}».")
        if c.get("procedencia") not in ("supuesto", "referencia", "medicion"):
            raise ValueError(f"Procedencia no válida en «{c.get('nombre')}».")
        if c["procedencia"] == "referencia" and not c.get("referencia"):
            raise ValueError(f"Indique la referencia bibliográfica de «{c.get('nombre')}».")
    for t in data.get("tareas_lote") or []:
        if t.get("unidad") not in UNITS or float(t.get("segundos") or 0) < 0 or not (t.get("nombre") or "").strip():
            raise ValueError("Revise las tareas por lote: nombre, tiempo y unidad.")
    for e in data.get("escenarios") or []:
        if float(e.get("factor") or 0) <= 0:
            raise ValueError("Cada escenario necesita un factor mayor que cero.")


def match(categories: list[dict], tipo: str, animales: bool, duracion: float | None, individuos: int | None):
    """Primera categoria que cumple (las categorias son excluyentes por orden). None = sin categoria."""
    for c in categories:
        if c["tipo"] != tipo or bool(c["animales"]) != bool(animales):
            continue
        lo, hi = c.get("dur_min"), c.get("dur_max")
        if tipo == "video" and (lo is not None or hi is not None):
            if duracion is None:
                continue
            d = round(duracion)
            if (lo is not None and d < float(lo)) or (hi is not None and d > float(hi)):
                continue
        if c.get("ind_min") and (individuos or 0) < int(c["ind_min"]):
            continue
        return c
    return None


def measurement_stats(data: dict) -> dict:
    """Por categoria: promedio por archivo (total medido / archivos), mediana y desviacion de las mediciones."""
    out = {}
    for c in data["categorias"]:
        ms = [m for m in data.get("mediciones") or [] if m["categoria"] == c["id"]]
        rates = [m["segundos"] / m["archivos"] for m in ms if m["archivos"]]
        files = sum(m["archivos"] for m in ms)
        out[c["id"]] = {
            "n": len(ms), "archivos": files,
            "promedio": (sum(m["segundos"] for m in ms) / files) if files else None,
            "mediana": statistics.median(rates) if rates else None,
            "desviacion": statistics.stdev(rates) if len(rates) > 1 else None,
            "minimo": min(rates) if rates else None, "maximo": max(rates) if rates else None,
            "herramientas": sorted({m["herramienta"] for m in ms if m.get("herramienta")}),
            "experiencias": sorted({m["experiencia"] for m in ms if m.get("experiencia")}),
            "personas": sorted({m["persona"] for m in ms if m.get("persona")}),
            "ultima_fecha": max((m.get("fecha") or "" for m in ms), default=""),
        }
    return out

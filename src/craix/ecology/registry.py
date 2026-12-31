"""
Registro de campañas de crAIX (config/campanas.json).

Cada carpeta madre es una campaña con un id permanente (PRY-…) guardado en su `_craix_analitica/proyecto.json`.
Este registro vive FUERA de las carpetas de datos, en la configuración de crAIX, y sirve para llevar la
trazabilidad de todas las campañas en un solo lugar:

  * qué campañas existen, dónde está su carpeta y si sigue disponible;
  * en qué va cada una (detección, revisión, identificación), leído de la propia carpeta;
  * un resumen de resultados (periodo observado, cámaras, especies, encuentros) tomado del último análisis
    de la campaña completa (sin filtros);
  * una línea de tiempo con los hitos: registro, avances de cada etapa, informes y entregas SiB, restablecer.

El registro no guarda datos de la campaña que no estén en su carpeta: si se borra, se reconstruye al volver a
abrir cada carpeta (salvo la línea de tiempo). Quitar una campaña del registro no borra su carpeta.
"""

from __future__ import annotations

import datetime as dt
import glob
import json
import re
import os
import threading
from pathlib import Path

FILE = "campanas.json"
MAX_EVENTS = 300
_lock = threading.Lock()

STAGES = (("deteccion", "Detección"), ("revision", "Revisión"), ("identificacion", "Identificación"))


def _now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


def path_of(config_dir: Path) -> Path:
    return Path(config_dir) / FILE


def load(config_dir: Path) -> dict:
    p = path_of(config_dir)
    if not p.exists():
        return {"version": 1, "campanas": []}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        # un registro dañado no debe impedir trabajar: se guarda aparte y se empieza de nuevo
        try:
            p.replace(p.with_name(f"campanas_danado_{dt.datetime.now():%Y%m%d_%H%M%S}.json"))
        except OSError:
            pass
        return {"version": 1, "campanas": []}
    data.setdefault("version", 1)
    data.setdefault("campanas", [])
    return data


def _save(config_dir: Path, data: dict) -> None:
    p = path_of(config_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


def _norm_path(folder: Path | str) -> str:
    return os.path.normcase(os.path.abspath(str(folder)))


def _find(data: dict, campaign_id: str) -> dict | None:
    return next((c for c in data["campanas"] if c.get("id") == campaign_id), None)


def _event(entry: dict, kind: str, text: str, **extra) -> None:
    ev = {"fecha": _now(), "tipo": kind, "detalle": text}
    ev.update({k: v for k, v in extra.items() if v is not None})
    entry.setdefault("eventos", []).append(ev)
    if len(entry["eventos"]) > MAX_EVENTS:
        entry["eventos"] = entry["eventos"][-MAX_EVENTS:]


def register(config_dir: Path, folder: Path, project: dict, cameras: int) -> dict:
    """Alta o actualización de la campaña al abrir su carpeta. Si la misma carpeta tenía otra campaña (por
    ejemplo, después de restablecerla), la anterior queda marcada como reemplazada, no se borra."""
    p = project["proyecto"]
    key = _norm_path(folder)
    with _lock:
        data = load(config_dir)
        entry = _find(data, p["id"])
        changed = False
        if entry is None:
            entry = {"id": p["id"], "registrada": _now(), "eventos": [], "estado_registro": "activa"}
            data["campanas"].append(entry)
            _event(entry, "registro", "Campaña registrada al abrir la carpeta madre.")
            for other in data["campanas"]:
                if other is not entry and other.get("ruta_clave") == key and other.get("estado_registro") == "activa":
                    other["estado_registro"] = "reemplazada"
                    other["reemplazada_por"] = p["id"]
                    _event(other, "reemplazo", f"La carpeta se abrió como una campaña nueva ({p['id']}): "
                                               "probablemente se restableció.")
            changed = True
        previous = entry.get("ruta_clave")
        if previous and previous != key:
            _event(entry, "carpeta", f"La carpeta cambió de ubicación: ahora está en {folder}.")
        info = {"nombre": p.get("nombre") or "", "nombre_carpeta": p.get("nombre_carpeta") or Path(folder).name,
                "carpeta": str(folder), "ruta_clave": key, "proyecto_red": p.get("proyecto_red") or "",
                "institucion": (p.get("institucion") or "").strip(), "camaras": cameras,
                "estado_registro": "activa" if entry.get("estado_registro") != "reemplazada" else "reemplazada"}
        for k, v in info.items():
            if entry.get(k) != v:
                entry[k] = v
                changed = True
        today = _now()[:10]
        if (entry.get("ultima_apertura") or "")[:10] != today:
            entry["ultima_apertura"] = _now()
            changed = True
        if changed:
            _save(config_dir, data)
        return entry


def copy_of(config_dir: Path, campaign_id: str, folder: Path) -> str | None:
    """Si esta campaña ya está registrada en OTRA carpeta que sigue existiendo y conserva el mismo id, la carpeta
    abierta es una copia (no un traslado). Devuelve la ruta de la original."""
    entry = _find(load(config_dir), campaign_id)
    if not entry or not entry.get("carpeta") or entry.get("ruta_clave") == _norm_path(folder):
        return None
    if _folder_state(entry) == "disponible":
        return entry["carpeta"]
    return None


def update_stages(config_dir: Path, folder: Path, campaign_id: str, stages: dict) -> None:
    """Guarda el avance de cada etapa (leído de la carpeta) y deja un hito cuando cambia algo relevante:
    archivos procesados, revisión al día, identificación al día. No escribe si no hay cambios."""
    with _lock:
        data = load(config_dir)
        entry = _find(data, campaign_id)
        if entry is None:
            return
        old = entry.get("etapas") or {}
        if old == stages:
            return
        d_old, d_new = old.get("deteccion") or {}, stages.get("deteccion") or {}
        if d_new.get("procesados", 0) > d_old.get("procesados", 0):
            _event(entry, "deteccion", f"Detección: {d_new['procesados']} archivos procesados en "
                                       f"{d_new.get('camaras_procesadas', 0)} de {d_new.get('camaras', 0)} cámaras.")
        for key, label in (("revision", "Revisión"), ("identificacion", "Identificación de especies")):
            was, now = (old.get(key) or {}).get("estado"), (stages.get(key) or {}).get("estado")
            if now == "al_dia" and was != "al_dia":
                _event(entry, key, f"{label} al día.")
            elif now == "pendiente" and was == "al_dia":
                _event(entry, key, f"{label}: quedaron archivos nuevos por revisar.")
        entry["etapas"] = stages
        entry["etapas_actualizado"] = _now()
        _save(config_dir, data)


def update_summary(config_dir: Path, campaign_id: str, summary: dict) -> None:
    """Resumen de resultados del último análisis de la campaña completa (sin filtros)."""
    with _lock:
        data = load(config_dir)
        entry = _find(data, campaign_id)
        if entry is None:
            return
        old = {k: v for k, v in (entry.get("resumen") or {}).items() if k != "actualizado"}
        if old == summary:
            return
        entry["resumen"] = {**summary, "actualizado": _now()}
        _save(config_dir, data)


def add_event(config_dir: Path, campaign_id: str, kind: str, text: str, **extra) -> None:
    """Hito explícito: informe generado, entrega SiB preparada, campaña restablecida…"""
    with _lock:
        data = load(config_dir)
        entry = _find(data, campaign_id)
        if entry is None:
            return
        _event(entry, kind, text, **extra)
        for k in ("informes", "entregas"):
            entry.setdefault(k, 0)
        if kind == "informe":
            entry["informes"] += 1
        elif kind == "entrega":
            entry["entregas"] += 1
        _save(config_dir, data)


def remove(config_dir: Path, campaign_id: str) -> bool:
    """Quita la campaña del registro (no toca su carpeta). Vuelve a aparecer si se abre la carpeta."""
    with _lock:
        data = load(config_dir)
        n = len(data["campanas"])
        data["campanas"] = [c for c in data["campanas"] if c.get("id") != campaign_id]
        if len(data["campanas"]) == n:
            return False
        _save(config_dir, data)
        return True


def _folder_state(entry: dict) -> str:
    """Disponible (la carpeta existe y conserva esta campaña), restablecida/reemplazada o no encontrada."""
    if entry.get("estado_registro") == "reemplazada":
        return "reemplazada"
    folder = Path(entry.get("carpeta") or "")
    if not entry.get("carpeta") or not folder.is_dir():
        return "no_encontrada"
    proj = folder / "_craix_analitica" / "proyecto.json"
    if not proj.exists():
        return "restablecida" if entry.get("restablecida") else "sin_analitica"
    try:
        pid = (json.loads(proj.read_text(encoding="utf-8")).get("proyecto") or {}).get("id")
    except (OSError, ValueError):
        return "disponible"
    return "disponible" if pid == entry.get("id") else "reemplazada"


def overall(entry: dict) -> tuple[str, str]:
    """Estado de la campaña en palabras, a partir de sus etapas."""
    st = entry.get("etapas") or {}
    d, r, i = st.get("deteccion") or {}, st.get("revision") or {}, st.get("identificacion") or {}
    if not d.get("procesados"):
        return "sin_iniciar", "Sin procesar"
    if d.get("pendientes"):
        return "en_curso", f"Detección en curso · {d['pendientes']} archivos por procesar"
    if r.get("estado") != "al_dia":
        return "en_curso", f"Revisión pendiente · {r.get('pendientes', 0)} archivos"
    if i.get("estado") != "al_dia":
        return "en_curso", f"Identificación pendiente · {i.get('pendientes', 0)} recortes"
    if entry.get("entregas"):
        return "entregada", "Procesada y entregada"
    return "lista", "Procesada · lista para analizar y entregar"


def listing(config_dir: Path) -> list[dict]:
    data = load(config_dir)
    out = []
    for c in data["campanas"]:
        e = {k: v for k, v in c.items() if k != "ruta_clave"}
        e["carpeta_estado"] = _folder_state(c)
        e["estado"], e["estado_texto"] = overall(c)
        e["ultimo_evento"] = (c.get("eventos") or [{}])[-1].get("fecha")
        out.append(e)
    out.sort(key=lambda c: (c["carpeta_estado"] == "reemplazada", -_ts(c.get("ultimo_evento"))))
    return out


def _named(name: str, text: str) -> int:
    """Cuantas palabras del comienzo del nombre estan seguidas en el texto: «Natalia segundo cambio» nombra a «Natalia segundo cambio procesado»."""
    words, text = re.findall(r"\w+", name.lower()), " " + " ".join(re.findall(r"\w+", text.lower())) + " "
    return next((n for n in range(len(words), 0, -1) if f" {' '.join(words[:n])} " in text), 0)


def find_file(config_dir: Path, name: str, hint: str = "", message: str = "", first: str = "", skip: str = "") -> dict | None:
    """En cual de las otras campañas registradas esta un archivo que la IA nombro. Manda la camara que diga la linea (`hint`),
    despues la campaña que nombre el mensaje (`message`), la de la conversacion (`first`) y la mas reciente. `skip`: la que esta en pantalla, donde ya se busco."""
    name, hint = Path(name.replace("\\", "/")).name, hint.lower()
    if not name or not Path(name).suffix:
        return None
    found, seen = [], {_norm_path(skip)} if skip else set()
    for c in listing(config_dir):
        folder, key = Path(c.get("carpeta") or ""), _norm_path(c.get("carpeta") or "")
        if c["carpeta_estado"] in ("reemplazada", "no_encontrada") or key in seen:
            continue
        seen.add(key)
        for p in (p for pattern in ("*/", "*/*/") for p in folder.glob(pattern + glob.escape(name))):
            camera = p.relative_to(folder).parts[0]
            if not camera.startswith("_"):
                found.append((camera.lower() in hint, _named(folder.name, message), bool(first) and key == _norm_path(first), {"carpeta": str(folder), "nombre": c.get("nombre") or folder.name, "camara": camera}))
    if not found:
        return None
    best = max(found, key=lambda x: x[:3])               # entre iguales, el primero: la campaña mas reciente
    return {**best[3], "camara_segura": best[0], "campanas": len({x[3]["carpeta"] for x in found})}


def _ts(iso: str | None) -> float:
    try:
        return dt.datetime.fromisoformat(iso).timestamp() if iso else 0.0
    except ValueError:
        return 0.0

"""
Tiempo humano dedicado a una carpeta (horas-persona), separado del procesamiento automatico.

* Sesiones con inicio, pausa, reanudacion y final, por persona y actividad. Se pueden corregir a mano y
  registrar trabajo hecho fuera de la aplicacion (con hora de inicio y de fin).
* Solo cuenta tiempo ACTIVO: si la interfaz deja de avisar que la persona esta trabajando (sin interaccion), la
  sesion se pausa sola en el ultimo momento de actividad.
* Intervalos simultaneos de UNA misma persona se cuentan una vez; personas distintas en paralelo si suman.
* Nunca se deduce de las fechas de revision ni se asume cero: sin sesiones, el tiempo humano «no esta registrado».
* Las corridas automaticas (Etapa 1 y Etapa 3) se registran aparte: no son trabajo humano.

Se guarda en <carpeta madre>/tiempos_craix.json.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import threading
import time
import uuid
from pathlib import Path

from ..storage.detections_json import swap
from ..storage.escritor import CannotEdit, claim

FILE = "tiempos_craix.json"
ACTIVITIES = {
    "preparacion": "Preparación e importación",
    "revision": "Revisión de presencia/ausencia",
    "identificacion": "Identificación, conteo y correcciones",
    "registro": "Registro, control de calidad y exportación",
}
IDLE_S = 180          # sin aviso de actividad durante 3 min: la sesion se pausa en el ultimo aviso
_lock = threading.Lock()


def _path(folder: Path) -> Path:
    return Path(folder) / FILE


def load(folder: Path) -> dict:
    p = _path(folder)
    if p.exists():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            data.setdefault("sesiones", [])
            data.setdefault("procesamiento", [])
            data.setdefault("duraciones", {})
            return data
        except Exception:
            pass
    return {"sesiones": [], "procesamiento": [], "duraciones": {}}


def save(folder: Path, data: dict) -> None:
    claim(folder)
    p = _path(folder)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    swap(tmp, p)


def _find(data: dict, sid: str) -> dict:
    for s in data["sesiones"]:
        if s["id"] == sid:
            return s
    raise ValueError("La sesión ya no existe.")


def _close_open(s: dict, at: float) -> None:
    if s["intervalos"] and s["intervalos"][-1][1] is None:
        start = s["intervalos"][-1][0]
        s["intervalos"][-1][1] = max(start, at)


def expire_idle(data: dict, now: float | None = None) -> bool:
    """Pausa las sesiones activas sin aviso reciente, en el ultimo momento de actividad."""
    now = now or time.time()
    changed = False
    for s in data["sesiones"]:
        if s["estado"] == "activa" and now - (s.get("ultimo_aviso") or now) > IDLE_S:
            _close_open(s, s["ultimo_aviso"])
            s["estado"] = "auto_pausada"
            changed = True
    return changed


def _mutate(folder: Path, fn):
    with _lock:
        data = load(folder)
        expire_idle(data)
        out = fn(data)
        save(folder, data)
        return out if out is not None else data


def start(folder: Path, persona: str, actividad: str) -> dict:
    persona = (persona or "").strip()
    if not persona:
        raise ValueError("Escriba el nombre de la persona.")
    if actividad not in ACTIVITIES:
        raise ValueError("Elija la actividad.")
    now = time.time()

    def fn(data):
        # una persona no lleva dos sesiones abiertas a la vez: la anterior se finaliza
        for s in data["sesiones"]:
            if s["persona"].lower() == persona.lower() and s["estado"] in ("activa", "pausada", "auto_pausada"):
                _close_open(s, now)
                s["estado"] = "finalizada"
        s = {"id": uuid.uuid4().hex[:10], "persona": persona, "actividad": actividad, "origen": "app",
             "intervalos": [[now, None]], "estado": "activa", "ultimo_aviso": now, "nota": "",
             "creada": now, "ediciones": []}
        data["sesiones"].append(s)
    return _mutate(folder, fn)


def pause(folder: Path, sid: str) -> dict:
    def fn(data):
        s = _find(data, sid)
        if s["estado"] == "activa":
            _close_open(s, time.time())
            s["estado"] = "pausada"
    return _mutate(folder, fn)


def resume(folder: Path, sid: str) -> dict:
    def fn(data):
        s = _find(data, sid)
        if s["estado"] in ("pausada", "auto_pausada"):
            now = time.time()
            s["intervalos"].append([now, None])
            s["estado"], s["ultimo_aviso"] = "activa", now
    return _mutate(folder, fn)


def finish(folder: Path, sid: str) -> dict:
    def fn(data):
        s = _find(data, sid)
        if s["estado"] == "activa":
            _close_open(s, time.time())
        s["estado"] = "finalizada"
    return _mutate(folder, fn)


def ping(folder: Path, sid: str) -> dict:
    """La interfaz avisa que la persona sigue trabajando (hubo interaccion reciente)."""
    def fn(data):
        s = _find(data, sid)
        if s["estado"] == "activa":
            s["ultimo_aviso"] = time.time()
    return _mutate(folder, fn)


def _parse(value) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    return dt.datetime.fromisoformat(str(value)).timestamp()


def add_manual(folder: Path, persona: str, actividad: str, inicio, fin, nota: str = "") -> dict:
    """Trabajo hecho fuera de la aplicacion (o que no se cronometro), con hora de inicio y de fin."""
    persona = (persona or "").strip()
    a, b = _parse(inicio), _parse(fin)
    if not persona or actividad not in ACTIVITIES or b <= a:
        raise ValueError("Indique persona, actividad y un inicio anterior al final.")

    def fn(data):
        data["sesiones"].append({"id": uuid.uuid4().hex[:10], "persona": persona, "actividad": actividad,
                                 "origen": "manual", "intervalos": [[a, b]], "estado": "finalizada",
                                 "ultimo_aviso": b, "nota": (nota or "").strip(), "creada": time.time(),
                                 "ediciones": []})
    return _mutate(folder, fn)


def edit(folder: Path, sid: str, persona: str | None = None, actividad: str | None = None,
         intervalos: list | None = None, nota: str | None = None, editor: str = "") -> dict:
    """Correccion manual de una sesion. Queda constancia de lo que habia antes."""
    def fn(data):
        s = _find(data, sid)
        before = {"persona": s["persona"], "actividad": s["actividad"], "intervalos": s["intervalos"], "nota": s["nota"]}
        if intervalos is not None:
            ivs = []
            for iv in intervalos:
                a = _parse(iv[0])
                b = None if iv[1] in (None, "") else _parse(iv[1])
                if b is not None and b <= a:
                    raise ValueError("Cada intervalo debe terminar después de empezar.")
                ivs.append([a, b])
            if not ivs:
                raise ValueError("La sesión necesita al menos un intervalo.")
            if any(b is None for _, b in ivs[:-1]):
                raise ValueError("Solo el último intervalo puede estar abierto.")
            s["intervalos"] = ivs
            if ivs[-1][1] is not None and s["estado"] == "activa":
                s["estado"] = "pausada"
        if persona is not None and persona.strip():
            s["persona"] = persona.strip()
        if actividad is not None:
            if actividad not in ACTIVITIES:
                raise ValueError("Actividad no válida.")
            s["actividad"] = actividad
        if nota is not None:
            s["nota"] = nota.strip()
        s["ediciones"].append({"fecha": time.time(), "por": editor, "antes": before})
    return _mutate(folder, fn)


def delete(folder: Path, sid: str) -> dict:
    def fn(data):
        _find(data, sid)
        data["sesiones"] = [s for s in data["sesiones"] if s["id"] != sid]
    return _mutate(folder, fn)


def _save_found(folder: Path, data: dict) -> None:
    """Lo que se completa solo al mirar: si otro crAIX edita la campaña, lo guarda ese."""
    try:
        save(folder, data)
    except CannotEdit:
        pass


def current(folder: Path) -> dict:
    with _lock:
        data = load(folder)
        if expire_idle(data):
            _save_found(folder, data)
        return data


# ---------------------------------------------------------------------- calculo
def intervals(data: dict, now: float | None = None, include_open: bool = True):
    """(persona, actividad, inicio, fin, sesion) de cada intervalo; los abiertos llegan al ultimo aviso."""
    now = now or time.time()
    out = []
    for s in data["sesiones"]:
        for a, b in s["intervalos"]:
            if b is None:
                if not include_open:
                    continue
                b = min(now, max(a, s.get("ultimo_aviso") or a))
            if b > a:
                out.append((s["persona"], s["actividad"], a, b, s["id"]))
    return out


def totals(data: dict, now: float | None = None) -> dict:
    """
    Horas-persona sin contar dos veces los intervalos simultaneos de una misma persona: por persona se recorren
    los intervalos en orden y el tiempo ya cubierto no se vuelve a sumar (queda en la actividad que empezo antes).
    Personas distintas trabajando a la vez si suman.
    """
    by_person: dict[str, list] = {}
    for p, act, a, b, sid in intervals(data, now):
        by_person.setdefault(p.strip().lower(), []).append((a, b, act, p))
    person_s, activity_s, overlap = {}, {k: 0.0 for k in ACTIVITIES}, 0.0
    for key, ivs in by_person.items():
        ivs.sort()
        covered, total = float("-inf"), 0.0
        for a, b, act, name in ivs:
            start = max(a, covered)
            if b > start:
                total += b - start
                activity_s[act] = activity_s.get(act, 0.0) + (b - start)
            overlap += max(0.0, min(b, covered) - a)
            covered = max(covered, b)
        person_s[ivs[0][3]] = total
    all_iv = intervals(data, now)
    return {"total_s": sum(person_s.values()), "por_persona": person_s, "por_actividad": activity_s,
            "solapado_s": overlap, "sesiones": len(data["sesiones"]),
            "inicio": min((a for _, _, a, _, _ in all_iv), default=None),
            "fin": max((b for _, _, _, b, _ in all_iv), default=None)}


# ---------------------------------------------------------------------- procesamiento automatico
def record_run(folder: Path, etapa: str, inicio: float, fin: float, archivos: int, camaras: list[str],
               estado: str, dispositivo: str = "") -> None:
    """Corrida desatendida (no es trabajo humano). Lo llaman la Etapa 1 y la Etapa 3 al terminar."""
    try:
        with _lock:
            data = load(folder)
            data["procesamiento"].append({"etapa": etapa, "inicio": inicio, "fin": fin,
                                          "segundos": round(max(0.0, fin - inicio), 1), "archivos": archivos,
                                          "camaras": sorted(camaras), "estado": estado, "dispositivo": dispositivo})
            data["procesamiento"] = dedupe_runs(data["procesamiento"])
            save(folder, data)
    except Exception:
        pass        # el registro de tiempos nunca debe detener el procesamiento


_LOG_LINE = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) \|")
_LOG_FILE = re.compile(r"\| \[([^\]]+)\] .+ -> ")
_LOG_PERF = re.compile(r"Rendimiento: (\d+) videos y (\d+) imagenes en ([\d.]+) min")
_LOG_END = ("Etapa 1 finalizada", "Procesamiento cancelado", "Error en la Etapa 1")


def _parse_stage1_log(log: Path) -> dict | None:
    """
    Inicio, fin y archivos de una corrida de la Etapa 1 segun su registro. El fin es el de la propia corrida
    (linea «Rendimiento ... en X min» o «Etapa 1 finalizada»); lo que crAIX haya escrito despues en el mismo
    archivo (versiones anteriores no lo cerraban al terminar) no se cuenta.
    """
    first = end = last_file = perf_ts = None
    perf = None
    files, cams, estado = 0, set(), "desconocido"
    with open(log, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            m = _LOG_LINE.match(line)
            if not m:
                continue
            ts = dt.datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S").timestamp()
            if first is None:
                first = ts
            if end is not None:
                continue                      # despues del final de la corrida: no es de esta corrida
            f = _LOG_FILE.search(line)
            if f:
                files += 1
                cams.add(f.group(1))
                last_file = ts
            p = _LOG_PERF.search(line)
            if p:
                perf, perf_ts = float(p.group(3)) * 60, ts
            for k in _LOG_END:
                if k in line:
                    end = ts
                    estado = "terminado" if k == "Etapa 1 finalizada" else "cancelado" if "cancelado" in k else "error"
    if first is None:
        return None
    if perf is not None:                     # duracion medida por la propia corrida
        fin = perf_ts
        inicio = max(first, fin - perf)
    else:
        fin = end or last_file
        inicio = first
    if fin is None or fin <= inicio:
        return None
    return {"inicio": inicio, "fin": fin, "archivos": files, "camaras": sorted(cams), "estado": estado}


def backfill_runs(folder: Path, logs_folder: str = "_craix_logs") -> int:
    """
    Corridas de la Etapa 1 hechas antes de que crAIX registrara el procesamiento: se recuperan de sus registros
    (_craix_logs/etapa1_*.log). Quedan marcadas «recuperado del registro», se recalculan cada vez (por si se
    corrige la lectura) y no se duplican con las registradas al terminar.
    """
    logs = sorted((Path(folder) / logs_folder).glob("etapa1_*.log"))
    with _lock:
        data = load(folder)
        old = [r for r in data["procesamiento"] if r.get("origen") == "recuperado del registro"]
        runs = [r for r in data["procesamiento"] if r.get("origen") != "recuperado del registro"]
        recovered = []
        for log in logs:
            try:
                if time.time() - log.stat().st_mtime < 300 and not any(r.get("log") == log.name for r in old):
                    continue        # puede ser la corrida en curso: la registra la propia corrida al terminar
                info = _parse_stage1_log(log)
            except (OSError, ValueError):
                continue
            if not info:
                continue
            recovered.append({"etapa": "Etapa 1 · MegaDetector", **info,
                              "segundos": round(info["fin"] - info["inicio"], 1), "dispositivo": "",
                              "origen": "recuperado del registro", "log": log.name})
        new = dedupe_runs(runs + recovered)
        key = lambda r: (r.get("etapa"), round(r.get("inicio") or 0), round(r.get("fin") or 0), r.get("log"))
        if sorted(map(key, new), key=str) != sorted(map(key, data["procesamiento"]), key=str):
            data["procesamiento"] = new
            _save_found(folder, data)
    return sum(1 for r in new if r.get("origen") == "recuperado del registro" and r.get("log") not in {o.get("log") for o in old})


def dedupe_runs(runs: list[dict]) -> list[dict]:
    """
    Una misma etapa no corre dos veces a la vez: si dos corridas de la misma etapa se solapan en el tiempo, son
    la misma (por ejemplo, la recuperada de un registro mientras la corrida seguia y la registrada al terminar).
    Se conserva la registrada al terminar; entre dos iguales, la mas larga.
    """
    def rank(r):
        return (0 if r.get("origen") == "recuperado del registro" else 1, float(r.get("segundos") or 0))
    out: list[dict] = []
    for r in sorted(runs, key=lambda x: (-rank(x)[0], -rank(x)[1])):
        a, b = float(r.get("inicio") or 0), float(r.get("fin") or 0)
        clash = any(o.get("etapa") == r.get("etapa") and a < float(o.get("fin") or 0) and float(o.get("inicio") or 0) < b
                    for o in out)
        if not clash:
            out.append(r)
    return sorted(out, key=lambda x: x.get("inicio") or 0)


def processing_seconds(runs: list[dict]) -> float:
    """Tiempo de procesamiento: por etapa, la union de sus intervalos (nada se cuenta dos veces)."""
    total = 0.0
    for etapa in {r.get("etapa") for r in runs}:
        spans = sorted((float(r.get("inicio") or 0), float(r.get("fin") or 0)) for r in runs if r.get("etapa") == etapa)
        cur_a = cur_b = None
        for a, b in spans:
            if cur_b is None or a > cur_b:
                if cur_b is not None:
                    total += cur_b - cur_a
                cur_a, cur_b = a, b
            else:
                cur_b = max(cur_b, b)
        if cur_b is not None:
            total += cur_b - cur_a
    return total

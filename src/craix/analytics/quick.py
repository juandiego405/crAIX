"""
Ahorro de tiempo con crAIX, sin nada que llenar: una persona trabajando a mano frente a la misma persona con crAIX.

A mano (una persona, sin herramientas), para dejar el mismo registro basico que deja crAIX:
  1. ver cada video completo una vez (su duracion real, medida del archivo);
  2. decidir si hay animales y que especie: 7,2 a 28,8 s por archivo, la velocidad de etiquetado manual de
     [R1] Whytock et al. (2021), seccion 2.5 (125 a 500 imagenes por hora);
  3. pasar a la hoja de calculo camara, archivo, fecha, hora, presencia y conteo, con el modelo de pulsaciones
     KLM de [R5] Card, Moran y Newell (1980): 1,35 s de preparacion mental por campo y 0,20 a 0,28 s por tecla
     (mecanografo promedio a no secretarial). Se cuentan las teclas reales de esta carpeta. El nombre de la
     especie no se cuenta aqui (ya va en el etiquetado de [R1]) para no sumarlo dos veces.
  Los extremos de [R1] y [R5] dan el rango del resultado.

Con crAIX: tiempo medido de la trazabilidad, contando solo el trabajo efectivo: una accion por archivo revisado,
por individuo verificado y por individuo quitado (aunque se hayan aprobado en bloque; lo deshecho, repetido o de
prueba no suma), multiplicada por el ritmo tipico de esa persona (mediana del tiempo entre dos decisiones finales
seguidas sobre archivos distintos, sin pausas de mas de 5 min). El procesamiento automatico no ocupa a la persona y va aparte.

crAIX ademas registra, sin costo de tiempo, datos que a mano no se suelen tomar (duracion, fps, resolucion,
marca y modelo de camara, cuadro y segundo de cada individuo, recuadro, 5 sugerencias con puntaje, revisor y hora
de cada decision). No se suman al ahorro: la estimacion es conservadora.

Como contraste (no se transfiere a crAIX), [R3] Petroni et al. (2024) midio 12 h 29 min de etiquetado manual
frente a 4 h 18 min de revision de predicciones: 66 % menos tiempo humano.
"""

from __future__ import annotations

import csv
import datetime as dt
import statistics
from pathlib import Path

from ..storage import detections_json
from . import human_time
from .savings import _file_facts

MANUAL_TAG_S = (7.2, 28.8)          # [R1] 125–500 imagenes/hora
IDLE_GAP_S = 300                    # una pausa de mas de 5 min no es trabajo
LEAD_IN_MAX_S = 60                  # tiempo antes de la primera decision de cada tanda (tope)
R3 = {"manual_s": 12 * 3600 + 29 * 60, "revision_s": 4 * 3600 + 18 * 60}
WORKDAY_H = 8


def _read_times(path: Path) -> list[tuple[str, float]]:
    out = []
    if not path.exists():
        return out
    try:
        with open(path, encoding="utf-8-sig", newline="") as fh:
            for row in csv.DictReader(fh, delimiter=";"):
                try:
                    ts = dt.datetime.strptime((row.get("fecha_hora") or "").strip()[:19], "%Y-%m-%d %H:%M:%S").timestamp()
                except ValueError:
                    continue
                if not (row.get("revisor") or "").startswith("IA ·"):          # no es tiempo de una persona
                    out.append(((row.get("revisor") or "").strip().lower(), ts))
    except OSError:
        pass
    return out


def active_time_from_logs(paths: list[Path]) -> dict:
    """Tiempo activo de cada persona segun sus decisiones registradas (sin pausas largas)."""
    by_person: dict[str, list[float]] = {}
    for p in paths:
        for who, ts in _read_times(p):
            by_person.setdefault(who, []).append(ts)
    total, decisions, sessions = 0.0, 0, 0
    for who, times in by_person.items():
        times.sort()
        gaps = [b - a for a, b in zip(times, times[1:])]
        work = [g for g in gaps if g <= IDLE_GAP_S]
        lead = min(statistics.median([g for g in work if g > 0]) if any(g > 0 for g in work) else 20, LEAD_IN_MAX_S)
        n_sessions = 1 + sum(1 for g in gaps if g > IDLE_GAP_S)
        total += sum(work) + lead * n_sessions
        decisions += len(times)
        sessions += n_sessions
    return {"segundos": round(total, 1), "decisiones": decisions, "tandas": sessions, "personas": len(by_person)}


def _pct(saved: float, base: float) -> float | None:
    return round(100 * saved / base, 1) if base > 0 else None


KLM = {"M": 1.35, "K": (0.20, 0.28)}            # [R5] Card, Moran y Newell (1980)
DEFAULT_PACE_S = 10.0


def _rows(path: Path) -> list[dict]:
    if not path.exists():
        return []
    try:
        with open(path, encoding="utf-8-sig", newline="") as fh:
            out = []
            for i, row in enumerate(csv.DictReader(fh, delimiter=";")):
                try:
                    row["_ts"] = dt.datetime.strptime((row.get("fecha_hora") or "").strip()[:19], "%Y-%m-%d %H:%M:%S").timestamp()
                except ValueError:
                    continue
                row["_i"] = i
                row["_who"] = (row.get("revisor") or "").strip().lower()
                out.append(row)
            return out
    except OSError:
        return []


REVIEW_FINAL = ("aprobado", "corregido")
SPECIES_FINAL = ("aceptado", "corregido", "individuo_quitado")


def _pace(rows: list[dict], final: tuple, key) -> tuple[float | None, int]:
    """Ritmo tipico: mediana del tiempo entre dos decisiones finales seguidas de una persona sobre elementos
    DISTINTOS (el tiempo que le tomo el siguiente). Ir y volver sobre el mismo archivo, deshacer, reabrir, las
    decisiones en bloque (mismo segundo) y las pausas de mas de 5 min no cuentan."""
    gaps = []
    by_who: dict[str, list[dict]] = {}
    for r in rows:
        if not r["_who"].startswith("ia ·"):                 # el ritmo es el de las personas
            by_who.setdefault(r["_who"], []).append(r)
    for rs in by_who.values():
        rs.sort(key=lambda r: (r["_ts"], r["_i"]))
        for a, b in zip(rs, rs[1:]):
            gap = b["_ts"] - a["_ts"]
            if (a.get("decision") in final and b.get("decision") in final and key(a) != key(b)
                    and 0 < gap <= IDLE_GAP_S):
                gaps.append(gap)
    return (statistics.median(gaps) if len(gaps) >= 3 else None), len(gaps)


def effective_human_time(review_rows, species_rows, reviewed: list[dict], verified: list[dict], removed: int) -> dict:
    """Trabajo efectivo con crAIX = acciones necesarias x ritmo tipico de la persona.

    Acciones: una por archivo revisado, una por individuo verificado y una por individuo quitado. Aunque se
    aprueben o acepten en bloque, cada archivo e individuo cuenta (la persona igual lo mira): estimacion
    conservadora. Lo deshecho, repetido o de prueba no suma acciones."""
    rv_actions = len(reviewed)
    sp_actions = len(verified) + removed
    rv_pace, rv_n = _pace(review_rows, REVIEW_FINAL, lambda r: (r.get("camara"), r.get("archivo")))
    sp_pace, sp_n = _pace(species_rows, SPECIES_FINAL, lambda r: (r.get("camara"), r.get("video"), r.get("animal")))
    rv_pace = rv_pace or sp_pace or DEFAULT_PACE_S
    sp_pace = sp_pace or rv_pace or DEFAULT_PACE_S
    seconds = rv_actions * rv_pace + sp_actions * sp_pace
    return {"segundos": round(seconds, 1), "acciones_revision": rv_actions, "acciones_especies": sp_actions,
            "ritmo_revision_s": round(rv_pace, 1), "ritmo_especies_s": round(sp_pace, 1),
            "intervalos_medidos": rv_n + sp_n,
            "decisiones_registradas": len(review_rows) + len(species_rows),
            "fuente": "medido de la trazabilidad: acciones efectivas × ritmo típico de la persona"}


def klm_seconds(reviewed: list[dict], species_rows_per_file: dict) -> tuple[float, float, int, int]:
    """Teclear el registro basico de cada archivo en la hoja de calculo ([R5]): (min, max, campos, teclas)."""
    fields = keys = 0
    for it in reviewed:
        vals = [it.get("camera") or "", it.get("name") or "", "dd/mm/aaaa", "hh:mm", "sí"]
        if it.get("category") == "con_animales":
            n = it.get("count_final") if it.get("count_final") is not None else it.get("count_model")
            rows = max(1, species_rows_per_file.get(it["id"], 1))
            vals += [str(n if n is not None else 1)] * rows          # un conteo por especie del archivo
        fields += len(vals)
        keys += sum(len(v) + 1 for v in vals)                       # + Tab para pasar al campo siguiente
    lo = fields * KLM["M"] + keys * KLM["K"][0]
    hi = fields * KLM["M"] + keys * KLM["K"][1]
    return lo, hi, fields, keys


def estimate(review, data_folder: Path, species=None) -> dict:
    folder = Path(data_folder)
    items = [i for i in review.list_items(folder)["items"] if i["status"] != "pendiente"]
    path = folder / review.settings.output["detections_json"]
    records = {detections_json._norm(r.get("video_filepath", "")): r
               for r in (detections_json.load(path) if path.exists() else [])}
    tdata = human_time.current(folder)
    if _file_facts(folder, items, records, tdata.setdefault("duraciones", {})):
        try:
            human_time.save(folder, {**human_time.load(folder), "duraciones": tdata["duraciones"]})
        except Exception:
            pass

    videos = [i for i in items if i["kind"] == "video"]
    images = [i for i in items if i["kind"] != "video"]
    no_dur = [i for i in videos if not i.get("_dur")]
    watch_s = sum(float(i.get("_dur") or 0) for i in videos)
    n = len(items)

    # especies por archivo y verificados (para el registro y para el trabajo con crAIX)
    sp_items = species.list_items(folder)["items"] if species is not None else []
    verified = [i for i in sp_items if i["status"] != "pendiente"]
    per_file: dict[str, set] = {}
    for i in sp_items:
        t = i.get("final") or i.get("prediction") or {}
        per_file.setdefault(i["video_id"], set()).add(t.get("etiqueta") or "?")
    removed = sum(len(r.get("animales_eliminados") or []) for r in records.values())
    klm_lo, klm_hi, n_fields, n_keys = klm_seconds(items, {k: len(v) for k, v in per_file.items()})
    manual_lo = watch_s + n * MANUAL_TAG_S[0] + klm_lo
    manual_hi = watch_s + n * MANUAL_TAG_S[1] + klm_hi

    sp_log = folder / review.settings.section("species").get("review_log", "revision_especies.csv")
    rv_log = folder / review.settings.output.get("review_log", "revision_humana.csv")
    human = effective_human_time(_rows(rv_log), _rows(sp_log), items, verified, removed)
    h = human["segundos"]

    calculable = n > 0 and h > 0
    lo_pct = _pct(manual_lo - h, manual_lo) if calculable else None     # peor caso: a mano rapido
    hi_pct = _pct(manual_hi - h, manual_hi) if calculable else None     # mejor caso: a mano lento
    per_k = 1000 / n if n else 0
    human_time.backfill_runs(folder, review.settings.output.get("logs_folder", "_craix_logs"))
    proc = human_time.processing_seconds(human_time.load(folder).get("procesamiento") or [])
    return {
        "archivos": n, "videos": len(videos), "imagenes": len(images), "videos_sin_duracion": len(no_dur),
        "ver_videos_s": round(watch_s, 1), "etiquetado_s": list(MANUAL_TAG_S),
        "etiquetado_total_s": [round(n * MANUAL_TAG_S[0], 1), round(n * MANUAL_TAG_S[1], 1)],
        "registro_s": [round(klm_lo, 1), round(klm_hi, 1)], "registro_campos": n_fields, "registro_teclas": n_keys,
        "klm": {"M": KLM["M"], "K": list(KLM["K"])},
        "manual_s": [round(manual_lo, 1), round(manual_hi, 1)],
        "humano": human, "calculable": calculable,
        "ahorro_pct": [lo_pct, hi_pct],
        "ahorro_s": [round(manual_lo - h, 1), round(manual_hi - h, 1)] if calculable else None,
        "por_mil": {"manual_h": [round(manual_lo * per_k / 3600, 1), round(manual_hi * per_k / 3600, 1)],
                    "craix_h": round(h * per_k / 3600, 1)} if calculable else None,
        "procesamiento_s": round(proc, 1),
        "contraste_r3": {"manual_s": R3["manual_s"], "revision_s": R3["revision_s"],
                         "ahorro_pct": round(100 * (1 - R3["revision_s"] / R3["manual_s"]), 1)},
    }

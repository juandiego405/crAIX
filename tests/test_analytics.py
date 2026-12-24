"""Ahorro estimado de trabajo humano: linea base, tiempo humano, calculo y reporte."""

import json
import time
from pathlib import Path

import pytest

from craix.analytics import baseline as bl
from craix.analytics import human_time, report, savings


class FakeReview:
    def __init__(self, items):
        self.items = items
        self.settings = type("S", (), {"output": {"detections_json": "video_detections.json"}})()

    def list_items(self, folder):
        return {"items": self.items}


class FakeSpecies:
    def __init__(self, items):
        self.items = items

    def list_items(self, folder):
        return {"items": self.items}


def _video(i, animals, status="aprobado", cam="OTMIN001", count=1):
    return {"id": f"{cam}/{'detected' if animals else 'no_animals'}_videos/v{i:04d}.MOV", "camera": cam,
            "name": f"v{i:04d}.MOV", "kind": "video", "category": "con_animales" if animals else "sin_animales",
            "status": status, "count_model": count if animals else None, "count_final": None}


def _sp(video_id, status="aceptado", label="pecari"):
    return {"video_id": video_id, "status": status, "final": {"etiqueta": label}, "prediction": {"etiqueta": label}}


@pytest.fixture()
def setup(tmp_path, monkeypatch):
    def facts(folder, items, records, cache):
        for it in items:
            it["_dur"], it["_fecha"] = it.get("_dur", 15.0), it.get("_fecha", "2025-05-25T10:00:00")
        return False
    monkeypatch.setattr(savings, "_file_facts", facts)
    b = bl.Baseline(tmp_path / "linea_base.json")
    # Los ejemplos del enunciado usan solo los cuatro supuestos iniciales, sin tareas por lote.
    b.save({"categorias": bl.initial_categories(), "tareas_lote": [],
            "escenarios": [{"nombre": "Supuestos × 0,5", "factor": 0.5}, {"nombre": "Supuestos", "factor": 1.0},
                           {"nombre": "Supuestos × 1,5", "factor": 1.5}]}, "Cuatro supuestos iniciales")
    return tmp_path, b


def _human(folder, seconds, persona="Ana"):
    t0 = time.time() - 100000
    human_time.add_manual(folder, persona, "revision", t0, t0 + seconds)


def test_acceptance_example(setup):
    """700 videos vacios x 20 s + 300 con animales x 90 s = 41.000 s; con 7.200 s humanos: 9,39 h y 82,44 %."""
    folder, b = setup
    items = [_video(i, False) for i in range(700)] + [_video(700 + i, True) for i in range(300)]
    sp = [_sp(it["id"]) for it in items if it["category"] == "con_animales"]
    _human(folder, 7200)
    r = savings.compute(FakeReview(items), FakeSpecies(sp), folder, b.load())
    assert r["completado"]["t_manual"] == 41000
    assert r["ahorro"]["horas"] == pytest.approx(33800 / 3600)
    assert round(r["ahorro"]["horas"], 2) == 9.39 and round(r["ahorro"]["porcentaje"], 2) == 82.44
    assert r["titulo"] == "Ahorro estimado bajo supuestos configurables" and r["estado_linea_base"] == "supuesta"
    assert [round(e["factor"], 1) for e in r["escenarios"]] == [0.5, 1.0, 1.5]


def test_duplicates_crops_pending_unknown(setup):
    folder, b = setup
    a = _video(1, True)
    dup = dict(a)                                     # el mismo archivo listado dos veces
    many = _video(2, True, count=3)                   # tres recortes: sigue siendo un archivo
    pend = _video(3, False, status="pendiente")
    sp_pend = _video(4, True)                         # revisado pero la especie sin verificar
    long = _video(5, False)
    long["_dur"] = 45.0                               # fuera de 10-20 s: sin categoria, no recibe 20 s
    items = [a, dup, many, pend, sp_pend, long]
    sp = [_sp(a["id"]), _sp(many["id"]), _sp(many["id"]), _sp(many["id"]), _sp(sp_pend["id"], "pendiente")]
    _human(folder, 60)
    r = savings.compute(FakeReview(items), FakeSpecies(sp), folder, b.load())
    done = r["completado"]
    assert done["archivos"] == 3                       # a, many y el largo (completado aunque sin categoria)
    assert done["sin_categoria"] == 1 and done["t_manual"] == 2 * 90
    assert r["lote"]["archivos"] == 5 and r["lote"]["pendientes"] == 2
    assert r["lote"]["t_manual"] == 3 * 90 + 20      # el pendiente se estima con la categoria del modelo
    assert any("no encajan" in w for w in r["avisos"])


def test_missing_human_time_zero_denominator_and_negative(setup):
    folder, b = setup
    items = [_video(1, False)]
    r = savings.compute(FakeReview(items), FakeSpecies([]), folder, b.load())
    assert not r["humano"]["registrado"] and r["ahorro"]["horas"] is None
    assert "no registrado" in r["ahorro"]["motivo"].lower()

    _human(folder, 3600)                                # mucho mas que los 20 s de la linea base
    r = savings.compute(FakeReview(items), FakeSpecies([]), folder, b.load())
    assert r["ahorro"]["horas"] < 0 and r["ahorro"]["porcentaje"] < 0   # se conserva el negativo

    r = savings.compute(FakeReview([_video(2, True, status="pendiente")]), FakeSpecies([]), folder, b.load())
    assert r["completado"]["t_manual"] == 0 and r["ahorro"]["porcentaje"] is None
    assert "denominador cero" in r["ahorro"]["motivo"]


def test_filters_do_not_claim_folder_wide_human_time(setup):
    folder, b = setup
    items = [_video(1, False, cam="OTMIN001"), _video(2, False, cam="OTMIN002")]
    _human(folder, 10)
    r = savings.compute(FakeReview(items), FakeSpecies([]), folder, b.load(), {"camara": "OTMIN002"})
    assert r["completado"]["archivos"] == 1 and r["ahorro"]["horas"] is None and r["filtrado"]


def test_batch_tasks_once_per_species_not_per_file(setup):
    folder, b = setup
    b.save({"tareas_lote": [{"nombre": "Consulta de conservación", "segundos": 300, "unidad": "especie"},
                            {"nombre": "Tabla final", "segundos": 600, "unidad": "lote"}]}, "tareas")
    items = [_video(i, True) for i in range(10)]
    sp = [_sp(it["id"], label="pecari" if i < 7 else "agouti") for i, it in enumerate(items)]
    r = savings.compute(FakeReview(items), FakeSpecies(sp), folder, b.load())
    tasks = {t["nombre"]: t for t in r["completado"]["tareas"]}
    assert tasks["Consulta de conservación"]["veces"] == 2 and tasks["Tabla final"]["subtotal"] == 600
    assert r["completado"]["t_manual"] == 10 * 90 + 2 * 300 + 600


def test_human_time_overlaps_same_person_once_different_people_sum(tmp_path):
    t0 = 1_700_000_000.0
    human_time.add_manual(tmp_path, "Ana", "revision", t0, t0 + 3600)
    human_time.add_manual(tmp_path, "ana", "identificacion", t0 + 1800, t0 + 5400)   # se solapa 30 min
    human_time.add_manual(tmp_path, "Luis", "revision", t0, t0 + 3600)              # otra persona: suma
    tot = human_time.totals(human_time.load(tmp_path), now=t0 + 10000)
    assert tot["total_s"] == 5400 + 3600 and tot["solapado_s"] == 1800
    assert tot["por_actividad"]["revision"] == 7200 and tot["por_actividad"]["identificacion"] == 1800


def test_sessions_pause_resume_idle_and_edit(tmp_path, monkeypatch):
    clock = [1_700_000_000.0]
    monkeypatch.setattr(human_time.time, "time", lambda: clock[0])
    s = human_time.start(tmp_path, "Ana", "revision")["sesiones"][0]
    for _ in range(5):                                 # la interfaz avisa cada minuto mientras hay actividad
        clock[0] += 120
        human_time.ping(tmp_path, s["id"])
    clock[0] += 0
    human_time.pause(tmp_path, s["id"])
    clock[0] += 300
    human_time.resume(tmp_path, s["id"])
    clock[0] += 60
    human_time.ping(tmp_path, s["id"])
    clock[0] += 3600                                   # sin actividad: se pausa en el ultimo aviso
    data = human_time.current(tmp_path)
    assert data["sesiones"][0]["estado"] == "auto_pausada"
    assert human_time.totals(data)["total_s"] == 600 + 60
    human_time.edit(tmp_path, s["id"], intervalos=[[clock[0] - 7200, clock[0] - 3600]], editor="Ana")
    data = human_time.current(tmp_path)
    assert human_time.totals(data)["total_s"] == 3600 and data["sesiones"][0]["ediciones"]
    with pytest.raises(ValueError):
        human_time.add_manual(tmp_path, "Ana", "revision", clock[0], clock[0] - 10)


def test_baseline_versions_and_calibration(tmp_path):
    b = bl.Baseline(tmp_path / "lb.json")
    cat0 = next(c for c in b.load()["categorias"] if c["id"] == "vid_animales_10_20")
    assert cat0["segundos"] == 90 and cat0["procedencia"] == "supuesto"
    b.add_measurement({"categoria": "vid_animales_10_20", "segundos": 600, "archivos": 10, "persona": "Ana",
                       "herramienta": "VLC + Excel", "experiencia": "2 años"})
    b.add_measurement({"categoria": "vid_animales_10_20", "segundos": 1000, "archivos": 10, "persona": "Luis"})
    st = bl.measurement_stats(b.load())["vid_animales_10_20"]
    assert st["n"] == 2 and st["promedio"] == 80 and st["mediana"] == 80 and st["desviacion"] > 0
    data = b.calibrate("vid_animales_10_20")
    cat = next(c for c in data["categorias"] if c["id"] == "vid_animales_10_20")
    assert cat["segundos"] == 80 and cat["procedencia"] == "medicion" and cat["medicion"]["n"] == 2
    assert data["version"] == 2 and data["historial"][0]["version"] == 1
    with pytest.raises(ValueError):
        b.save({"categorias": [{**cat, "procedencia": "referencia", "referencia": None}]}, "x")


def test_categories_are_exclusive_by_order():
    cats = bl.initial_categories()
    hard = {**cats[3], "id": "vid_manada", "nombre": "Video con 5+ individuos", "ind_min": 5, "segundos": 150}
    cats = [hard] + cats
    assert bl.match(cats, "video", True, 15, 8)["id"] == "vid_manada"
    assert bl.match(cats, "video", True, 15, 2)["id"] == "vid_animales_10_20"
    assert bl.match(cats, "video", True, 60, 2) is None
    assert bl.match(cats, "imagen", False, None, None)["id"] == "img_vacia"


def test_report_snapshot_and_workbook(setup):
    openpyxl = pytest.importorskip("openpyxl")
    folder, b = setup
    items = [_video(1, False), _video(2, True)]
    _human(folder, 30)
    r = savings.compute(FakeReview(items), FakeSpecies([_sp(items[1]["id"])]), folder, b.load())
    out = report.save(folder, r, b.load())
    snap = json.loads((folder / report.FOLDER / f"{out['nombre']}.json").read_text(encoding="utf-8"))
    assert snap["linea_base"]["version"] == 2 and len(snap["referencias"]) == 5
    wb = openpyxl.load_workbook(report.path_of(folder, out["nombre"]))
    assert {"Resumen", "Fórmula", "Línea base", "Referencias", "Tiempo humano", "Archivos incluidos"} <= set(wb.sheetnames)
    assert report.list_reports(folder)[0]["nombre"] == out["nombre"]


def test_standard_configuration_is_default_and_balanced(tmp_path):
    """Configuracion estandar: amplia los cuatro supuestos (sin cambiarlos) y es excluyente por orden."""
    b = bl.Baseline(tmp_path / "lb.json")
    data = b.load()
    assert bl.is_standard(data) and data["categorias"][0]["procedencia"] == "supuesto"
    cats = data["categorias"]
    seg = {c["id"]: c["segundos"] for c in cats}
    assert (seg["img_vacia"], seg["img_animales"], seg["vid_vacio_10_20"], seg["vid_animales_10_20"]) == (10, 45, 20, 90)
    assert bl.match(cats, "video", True, 10, 2)["id"] == "vid_animales_10_20"
    assert bl.match(cats, "video", True, 10, 7)["id"] == "vid_grupo_0_20"          # grupo numeroso
    assert bl.match(cats, "video", False, 45, None)["id"] == "vid_vacio_21_60"
    assert bl.match(cats, "video", False, 5, None)["id"] == "vid_vacio_0_9"
    assert bl.match(cats, "video", True, 300, 1) is None                          # mas largo: sin categoria
    assert {t["unidad"] for t in data["tareas_lote"]} == {"lote", "especie", "camara"}
    # se puede cambiar y volver a la estandar sin perder el historial
    b.save({"tareas_lote": []}, "sin tareas")
    assert not bl.is_standard(b.load())
    again = b.apply_standard()
    assert bl.is_standard(again) and again["version"] == 3 and len(again["historial"]) == 2


def test_untouched_initial_baseline_upgrades_to_standard(tmp_path):
    p = tmp_path / "lb.json"
    old = {**bl.default_baseline(), "categorias": bl.initial_categories(), "tareas_lote": [],
           "cambio": "Supuestos iniciales sin calibrar"}
    p.write_text(json.dumps(old), encoding="utf-8")
    data = bl.Baseline(p).load()
    assert bl.is_standard(data) and data["version"] == 2 and data["historial"][0]["categorias"][1]["segundos"] == 45


def test_processing_runs_recovered_from_stage1_logs(tmp_path):
    """La duracion sale de la propia corrida, aunque despues el mismo .log haya seguido recibiendo lineas."""
    import os
    logs = tmp_path / "_craix_logs"
    logs.mkdir()
    log = logs / "etapa1_20261124_214000_ab12.log"
    log.write_text(
        "2026-11-24 21:40:00 | INFO    | craix | Camara OTMIN046: 5 videos y 1 imagenes pendientes.\n"
        "2026-11-24 21:40:30 | INFO    | craix.stage1 | [OTMIN046] 05250012.MOV -> con animales\n"
        "2026-11-24 21:41:10 | INFO    | craix.stage1 | [OTMIN046] 05250013.MOV -> con animales\n"
        "2026-11-24 21:42:20 | INFO    | craix.stage1 | Rendimiento: 2 videos y 0 imagenes en 2.0 min (1.0 videos/min)\n"
        "2026-11-24 21:42:30 | INFO    | craix | Etapa 1 finalizada.\n"
        "2026-11-25 04:40:00 | INFO    | craix.tracks | Recorrido calculado para otro video.\n", encoding="utf-8")
    old = time.time() - 3600
    os.utime(log, (old, old))
    assert human_time.backfill_runs(tmp_path) == 1
    assert human_time.backfill_runs(tmp_path) == 0                     # no se duplica
    run = human_time.load(tmp_path)["procesamiento"][0]
    assert run["segundos"] == 120 and run["archivos"] == 2 and run["camaras"] == ["OTMIN046"]
    assert run["estado"] == "terminado" and run["origen"] == "recuperado del registro"


def test_overlapping_runs_of_the_same_stage_count_once(tmp_path):
    """La corrida recuperada del registro mientras seguia y la registrada al terminar son la misma."""
    t0 = 1_700_000_000.0
    data = human_time.load(tmp_path)
    data["procesamiento"] = [
        {"etapa": "Etapa 1 · MegaDetector", "inicio": t0 + 200, "fin": t0 + 1800, "segundos": 1600,
         "origen": "recuperado del registro", "log": "etapa1_x.log"},
        {"etapa": "Etapa 1 · MegaDetector", "inicio": t0, "fin": t0 + 3600, "segundos": 3600},
        {"etapa": "Etapa 3 · SpeciesNet", "inicio": t0 + 100, "fin": t0 + 700, "segundos": 600},
    ]
    human_time.save(tmp_path, data)
    human_time.backfill_runs(tmp_path)                     # limpia los duplicados guardados antes
    runs = human_time.load(tmp_path)["procesamiento"]
    assert len(runs) == 2 and all(r.get("origen") != "recuperado del registro" for r in runs)
    assert human_time.processing_seconds(runs) == 3600 + 600
    human_time.record_run(tmp_path, "Etapa 1 · MegaDetector", t0 + 10, t0 + 3500, 5, ["A"], "terminado")
    assert len(human_time.load(tmp_path)["procesamiento"]) == 2   # no entra una segunda vez la misma corrida


def test_active_time_from_traceability(tmp_path):
    """Tiempo humano medido solo: intervalos entre decisiones seguidas, sin pausas de mas de 5 minutos."""
    from craix.analytics import quick

    log = tmp_path / "revision_humana.csv"
    log.write_text("﻿fecha_hora;revisor;camara\n"
                   "2026-11-24 10:00:00;Ana;A\n2026-11-24 10:00:30;Ana;A\n2026-11-24 10:01:30;Ana;A\n"
                   "2026-11-24 12:00:00;Ana;A\n2026-11-24 12:00:20;Ana;A\n", encoding="utf-8")
    out = quick.active_time_from_logs([log, tmp_path / "no_existe.csv"])
    # trabajo: 30 + 60 + 20 = 110 s; la pausa de 2 h no cuenta; 2 tandas con su arranque (mediana 30 s)
    assert out["segundos"] == 110 + 2 * 30 and out["tandas"] == 2 and out["decisiones"] == 5


def test_quick_estimate_range_from_r1():
    """Ahorro = 1 - crAIX / manual con los dos extremos de [R1]: 7,2 y 28,8 s por archivo."""
    from craix.analytics import quick
    # 10 videos de 10 s: a mano 100 s de verlos + 10 x [7,2; 28,8] = [172; 388] s
    lo, hi = 100 + 10 * quick.MANUAL_TAG_S[0], 100 + 10 * quick.MANUAL_TAG_S[1]
    assert (lo, hi) == (172.0, 388.0)
    h = 86.0
    assert quick._pct(lo - h, lo) == 50.0 and round(quick._pct(hi - h, hi), 1) == 77.8


def _log(path, header, rows):
    path.write_text("﻿" + header + "\n" + "\n".join(rows) + "\n", encoding="utf-8")
    return path


def test_effective_time_ignores_churn(tmp_path):
    """Lo deshecho, repetido o de prueba no infla el tiempo; cada archivo cuenta aunque vaya en bloque."""
    from craix.analytics import quick

    rv = _log(tmp_path / "rv.csv", "fecha_hora;revisor;camara;archivo;decision;lote", [
        "2026-11-24 10:00:00;Ana;A;a.mov;aprobado;",
        "2026-11-24 10:00:02;Ana;A;a.mov;deshecho;",          # prueba: deshace, reabre y vuelve a aprobar
        "2026-11-24 10:00:04;Ana;A;a.mov;reabierto;",
        "2026-11-24 10:00:06;Ana;A;a.mov;aprobado;",
        "2026-11-24 10:00:08;Ana;A;a.mov;reabierto;",
        "2026-11-24 10:00:10;Ana;A;a.mov;aprobado;",
        "2026-11-24 10:00:30;Ana;A;b.mov;corregido;",        # 20 s
        "2026-11-24 10:00:50;Ana;A;c.mov;aprobado;",         # 20 s
        "2026-11-24 10:01:20;Ana;A;d.mov;aprobado;",         # 30 s
        "2026-11-24 10:01:20;Ana;A;e.mov;aprobado;L1",       # bloque: mismo segundo, no da ritmo
        "2026-11-24 10:30:00;Ana;A;f.mov;aprobado;",         # pausa larga: no cuenta
    ])
    sp = _log(tmp_path / "sp.csv", "fecha_hora;revisor;camara;video;animal;decision;origen", [
        "2026-11-24 10:10:00;Ana;A;a.mov;1;aceptado;aceptacion_en_bloque",
        "2026-11-24 10:10:00;Ana;A;a.mov;2;aceptado;aceptacion_en_bloque",
    ])
    reviewed = [{"camera": "A", "name": n} for n in ("a.mov", "b.mov", "c.mov", "d.mov", "e.mov", "f.mov")]
    verified = [{"camera": "A", "video": "a.mov", "animal": 1}, {"camera": "A", "video": "a.mov", "animal": 2}]
    out = quick.effective_human_time(quick._rows(rv), quick._rows(sp), reviewed, verified, removed=1)
    assert out["acciones_revision"] == 6 and out["acciones_especies"] == 3
    assert out["ritmo_revision_s"] == 20.0         # mediana de 20, 20, 30 (los 2 s de ir y volver no cuentan)
    assert out["ritmo_especies_s"] == 20.0         # sin intervalos propios toma el de Revisar
    assert out["decisiones_registradas"] == 13
    assert out["segundos"] == 6 * 20 + 3 * 20


def test_manual_registration_uses_klm():
    """Registro en la hoja: M = 1,35 s por campo y K = 0,20-0,28 s por tecla (incluye el Tab) [R5]."""
    from craix.analytics import quick

    items = [{"id": "v1", "camera": "CAM", "name": "x.mov", "category": "sin_animales"},
             {"id": "v2", "camera": "CAM", "name": "y.mov", "category": "con_animales", "count_final": 2}]
    lo, hi, fields, keys = quick.klm_seconds(items, {"v2": 1})
    assert fields == 5 + 6
    # teclas: CAM(3) x.mov(5) dd/mm/aaaa(10) hh:mm(5) si(2) = 25 + 5 Tab; y.mov igual + "2"(1) + Tab = 32
    assert keys == 30 + 32
    assert round(lo, 2) == round(11 * 1.35 + 62 * 0.20, 2) and round(hi, 2) == round(11 * 1.35 + 62 * 0.28, 2)

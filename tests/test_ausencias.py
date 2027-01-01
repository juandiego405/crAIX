"""Cuando se puede decir «no aparecio»: horas minimas, revision completa y fechas que cuadran. Solo datos inventados."""

import datetime as dt
import time

import pytest
from test_ecology import _ds, _project, _row

from craix.ecology import effort as E
from craix.ecology import metrics as M
from craix.ecology import report as R
from craix.ecology import store
from craix.ecology.service import EcologyService

PUMA, PECARI = "Puma concolor", "Pecari tajacu"


def _campaign(tmp_path, rows, days=3, cams=("A",), **kw):
    p = _project(cams=cams, dates=("2025-05-01 00:00", f"2025-05-{1 + days:02d} 00:00"), **kw)
    ds = _ds(tmp_path, [_row(cam, f"{cam}{i}.MOV", 1, sp, when, 1, estado=state, dur="0")
                        for i, (cam, sp, when, state) in enumerate(rows)], p)
    ds.universo_completo = True
    for m in ds.media:
        m["revision"] = "aprobado"
    return ds


def _values(res, sp, station="EST-A"):
    key = next(c["taxon_clave"] for c in res["historia"]["celdas"] if sp.lower() in c["taxon_clave"].lower())
    return [c["valor"] for c in res["historia"]["celdas"] if c["taxon_clave"] == key and c["estacion_id"] == station]


def _why(res, n):
    return {c["motivo_na"] for c in res["historia"]["celdas"] if c["ocasion"] == n and c["valor"] is None}


def _file(ds, when, revision="pendiente", **kw):
    m = {**ds.media[0], "id": f"MED-{len(ds.media)}", "archivo": f"x{len(ds.media)}.MOV", "revision": revision, "estado_carpeta": "sin_animales",
         "_inicio": ds.media[0]["_inicio"].replace(day=when), **kw}
    ds.media.append(m)
    return m


def test_a_day_needs_twelve_hours_to_count_as_absence(tmp_path):
    ds = _campaign(tmp_path, [("A", PUMA, "2025-05-01T10:00:00", "aceptado")])
    dep = ds.project["despliegues"][0]
    dep["retiro"] = "2025-05-03 11:59"
    res = M.analyze(ds)
    assert _values(res, PUMA) == [1, 0, None] and "12 h" in next(iter(_why(res, 3)))
    dep["retiro"] = "2025-05-03 12:00"                     # 12 horas exactas ya cuentan
    assert _values(M.analyze(ds), PUMA) == [1, 0, 0]
    dep["retiro"] = "2025-05-03 06:00"
    ds.project["politicas"]["ocasion"]["horas_minimas"] = 6
    assert _values(M.analyze(ds), PUMA) == [1, 0, 0]
    ds.project["politicas"]["ocasion"]["horas_minimas"] = 0
    dep["retiro"] = "2025-05-03 00:30"
    assert _values(M.analyze(ds), PUMA) == [1, 0, 0]


def test_a_detection_counts_even_on_a_short_day(tmp_path):
    ds = _campaign(tmp_path, [("A", PUMA, "2025-05-03T01:00:00", "aceptado")])
    ds.project["despliegues"][0]["retiro"] = "2025-05-03 02:00"
    res = M.analyze(ds)
    assert _values(res, PUMA) == [0, 0, 1]
    assert not res["comunidad"]["calculable"] and res["comunidad"]["T"] == 2 and res["comunidad"]["fuera_de_unidades"] == [PUMA]


def test_longer_occasions_ask_for_the_total_hours(tmp_path):
    ds = _campaign(tmp_path, [("A", PUMA, "2025-05-01T10:00:00", "aceptado")], days=9)
    ds.project["politicas"]["ocasion"]["dias"] = 7          # la segunda ocasion solo tiene 2 dias = 48 h de 84
    assert _values(M.analyze(ds), PUMA) == [1, None]
    ds.project["despliegues"][0]["retiro"] = "2025-05-11 12:00"
    assert _values(M.analyze(ds), PUMA) == [1, 0]


def test_paired_cameras_add_up_without_counting_twice(tmp_path):
    ds = _campaign(tmp_path, [("A", PUMA, "2025-05-01T10:00:00", "aceptado")], days=2, cams=("A", "B"), stations={"A": "EST-A", "B": "EST-A"})
    a, b = ds.project["despliegues"]
    a["retiro"], b["instalacion"] = "2025-05-02 08:00", "2025-05-02 04:00"
    b["retiro"] = "2025-05-02 11:00"                       # juntas cubren 11 h, no 15
    assert _values(M.analyze(ds), PUMA) == [1, None]


def test_partly_reviewed_file_gives_presence_but_no_absence(tmp_path):
    ds = _campaign(tmp_path, [("A", PUMA, "2025-05-01T10:00:00", "aceptado"), ("A", PECARI, "2025-05-02T10:00:00", "aceptado")])
    ds.crops.append({**ds.crops[1], "id": "REC-X", "verificado": False, "estado": "pendiente"})
    res = M.analyze(ds)
    assert _values(res, PECARI) == [0, 1, 0] and _values(res, PUMA) == [1, None, 0]
    assert _why(res, 2) == {"especies sin verificar"} and res["comunidad"]["T"] == 2


def test_approved_file_with_unverified_species_is_not_an_absence(tmp_path):
    """La deteccion esta aprobada, pero nadie ha dicho que animal es: antes salia como «no aparecio»."""
    ds = _campaign(tmp_path, [("A", PUMA, "2025-05-01T10:00:00", "aceptado"), ("A", PECARI, "2025-05-02T10:00:00", "pendiente")])
    assert _values(M.analyze(ds), PUMA) == [1, None, 0]
    _file(ds, 3, "aprobado", estado_carpeta="con_animales")  # con animales y sin pasar por Especies
    assert _values(M.analyze(ds), PUMA) == [1, None, None]


def test_hiding_what_is_pending_does_not_create_absences(tmp_path):
    ds = _campaign(tmp_path, [("A", PUMA, "2025-05-01T10:00:00", "aceptado"), ("A", PUMA, "2025-05-03T10:00:00", "aceptado")])
    ds.media[1]["revision"] = "corregido"
    _file(ds, 2)
    assert _values(M.analyze(ds), PUMA) == [1, None, 1]
    assert _values(M.analyze(ds, {"revision": "aprobado"}), PUMA) == [1, None, 1]      # ni borra la del dia 3


def test_pending_files_without_date_are_reported(tmp_path):
    ds = _campaign(tmp_path, [("A", PUMA, "2025-05-01T10:00:00", "aceptado")])
    _file(ds, 2, _inicio=None)
    assert M.analyze(ds)["historia"]["pendientes_sin_ubicar"] == 1


def _broken(tmp_path, a="2025-05-02 06:00", b="2025-05-02 11:00"):
    ds = _campaign(tmp_path, [("A", PUMA, "2025-05-01T10:00:00", "aceptado"), ("A", PUMA, "2025-05-02T10:00:00", "aceptado"),
                              ("A", PECARI, "2025-05-02T20:00:00", "aceptado")])
    ds.project["fallas"].append({"id": "FLL-1", "despliegue_id": "DSP-A", "inicio": a, "fin": b})
    return ds


def test_record_while_the_camera_was_not_working_stays_out_of_the_results(tmp_path):
    ds = _broken(tmp_path)
    res = M.analyze(ds)
    assert res["inventario"]["observaciones"] == 3 and res["inventario"]["especies_confirmadas"] == [PECARI, PUMA]
    assert _values(res, PUMA) == [1, None, 0] and _values(res, PECARI) == [0, 1, 0]    # ni presencia ni ausencia
    assert "figura sin funcionar" in next(iter(_why(res, 2)))
    assert res["episodios"]["excluidas"]["en_falla"] == 1 and len(res["episodios"]["lista"]) == 2
    assert res["actividad"]["n"] == 2 and sum(r["eventos"] for r in res["tasas"]["filas"]) == 2
    ds.project["politicas"]["actividad"]["seleccion"] = "archivos"
    assert M.analyze(ds)["actividad"]["n"] == 2
    [out] = EcologyService.outside_dates(ds, ds.observations)
    assert out["motivo"] == "en_falla" and out["registros"] == 1 and [f["id"] for f in out["fallas"]] == ["FLL-1"]
    ds.project["fallas"][0]["fin"] = "2025-05-02 09:00"     # al corregir la fecha, vuelve
    res = M.analyze(ds)
    assert _values(res, PUMA) == [1, 1, 0] and EcologyService.outside_dates(ds, ds.observations) == []


def test_a_site_with_dates_to_fix_is_not_counted_as_without_the_species(tmp_path):
    ds = _broken(tmp_path)
    ds.observations = [o for o in ds.observations if o["_inicio"].day == 2]
    [pecari, puma] = M.analyze(ds)["uso_observado"]
    assert (pecari["estaciones_muestreadas"], pecari["uso_observado"]) == (1, 1.0)
    assert (puma["estaciones_muestreadas"], puma["uso_observado"]) == (0, None)


def test_the_exact_moment_of_the_cut_counts_as_working(tmp_path):
    for a, b in (("2025-05-02 10:00", "2025-05-02 12:00"), ("2025-05-02 08:00", "2025-05-02 10:00")):
        ds = _broken(tmp_path, a, b)
        res = M.analyze(ds)
        assert res["episodios"]["excluidas"]["en_falla"] == 0 and _values(res, PUMA)[1] == 1


def test_open_failure_is_announced_and_does_not_change_the_effort(tmp_path):
    ds = _broken(tmp_path, b=None)
    res = M.analyze(ds)
    assert res["esfuerzo"]["fallas_abiertas"] == ["FLL-1"] and res["esfuerzo"]["dias_camara"] == 3.0


def test_works_without_time_zone_and_with_mixed_ones(tmp_path):
    ds = _campaign(tmp_path, [("A", PUMA, "2025-05-01T10:00:00", "aceptado")], tz=None)
    assert _values(M.analyze(ds), PUMA) == [1, 0, 0]
    p = _project(cams=("A", "B"), tz=None, dates=("2025-05-01 00:00", "2025-05-03 00:00"))
    p["despliegues"][0]["zona_horaria"] = "America/Bogota"
    p["despliegues"][1].update(instalacion=None, retiro=None)
    ds = _ds(tmp_path, [_row(c, f"{c}.MOV", 1, PUMA, "2025-05-01T10:00:00", 1) for c in "AB"], p)
    assert M.analyze(ds)["historia"]["celdas"][0]["valor"] == 1


def test_old_campaigns_get_the_twelve_hours_and_bad_values_are_refused(tmp_path):
    p = store.empty()
    del p["politicas"]["ocasion"]["horas_minimas"]
    assert store._migrate(p)["politicas"]["ocasion"]["horas_minimas"] == 12
    svc = EcologyService.__new__(EcologyService)
    store.save(tmp_path, store.empty(), "inicio")
    pol = svc.save_policy(tmp_path, "ocasion", {"horas_minimas": 8, "dias": 7}, "Ana")
    assert (pol["horas_minimas"], pol["dias"], pol["version"]) == (8, 7, 2)
    for bad in ({"horas_minimas": 25}, {"horas_minimas": "x"}, {"horas_minimas": float("nan")}, {"dias": 0}, {"dias": 1.5}, {"inicio": "ayer"}):
        with pytest.raises(ValueError):
            svc.save_policy(tmp_path, "ocasion", bad, "Ana")


def test_report_says_the_rule_and_what_was_left_out(tmp_path):
    res = M.analyze(_broken(tmp_path))
    html = R.render(res, {"proyecto": {}, "fecha_corte": "", "version_datos": "", "filtros": {}}, None, "")
    assert "al menos 12 h por día" in html and "figura sin funcionar" in html


def test_large_campaign_is_quick():
    p = _project(cams=[f"C{i}" for i in range(50)], dates=("2025-01-01 00:00", "2025-04-01 00:00"))
    act, t0 = E.summary(p)["_act"], dt.datetime(2025, 1, 1, tzinfo=next(iter(E.summary(p)["_act"]["despliegues"].values()))["activo"][0][0].tzinfo)
    obs = [{"estacion_id": f"EST-C{i % 50}", "despliegue_id": f"DSP-C{i % 50}", "_inicio": t0 + dt.timedelta(minutes=i * 6 % 129000), "taxon_clave": f"t{i % 30}"}
           for i in range(20000)]
    start = time.perf_counter()
    h = E.detection_history(p, act, obs, [], [f"t{i}" for i in range(30)])
    assert len(h["celdas"]) == 50 * 90 * 30 and time.perf_counter() - start < 10

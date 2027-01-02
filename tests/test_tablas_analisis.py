"""Tablas para R, correccion del reloj por lote y aviso de reloj dudoso."""
import datetime as dt
import io

import openpyxl
import pytest
from test_ecology import _ds, _project, _row

from craix.config import load_settings
from craix.ecology import export as X
from craix.ecology import metrics as M
from craix.ecology import store, tablas
from craix.ecology.service import EcologyService


def _sheets(ds, unit="camara", filters=None):
    obs = M.apply_filters(ds, filters or {})[1]
    wb = openpyxl.load_workbook(io.BytesIO(X.to_xlsx_book(tablas.book(ds, obs, M.analyze(ds, filters, unit)))))
    return {ws.title: [list(r) for r in ws.iter_rows(values_only=True)] for ws in wb}


def test_events_effort_rate_and_matrix_agree(tmp_path):
    p = _project(cams=("A", "B"), dates=("2025-05-01 00:00", "2025-05-05 00:00"))
    p["politicas"]["ocasion"]["inicio"] = "2025-05-01 00:00"
    p["politicas"]["episodio"]["umbral_min"] = 30
    sci = "Pecari tajacu"
    ds = _ds(tmp_path, [_row("A", "1.mp4", 1, sci, "2025-05-01T10:00:00", 1), _row("A", "2.mp4", 1, sci, "2025-05-01T10:10:00", 2),
                        _row("A", "3.mp4", 1, sci, "2025-05-01T18:00:00", 1), _row("B", "4.mp4", 1, sci, "2025-05-02T06:30:00", 1)], p)
    t = _sheets(ds)
    ev = [dict(zip(t["Eventos"][0], r)) for r in t["Eventos"][1:]]
    assert len(ev) == 3 and sorted(e["hora_decimal"] for e in ev) == [6.5, 10, 18]
    rec = [dict(zip(t["Registros"][0], r)) for r in t["Registros"][1:]]
    assert len(rec) == 4 and {r["evento"] for r in rec} == {e["evento"] for e in ev}        # los dos de las 10 h son el mismo evento
    assert [r[-1] for r in t["Esfuerzo"][1:]] == [4, 4]
    rai = {r[0]: r[3:] for r in t["IAR"][1:]}
    assert rai == {"Toda la campaña": [3, 8, 37.5], "EST-A": [2, 4, 50], "EST-B": [1, 4, 25]}
    m = {r[1]: r[2:] for r in t["Matriz"][1:]}
    assert m["EST-A"][0] == 1 and m["EST-B"][1] == 1 and m["EST-A"][1] in (0, "NA")
    assert t["Matriz"][0][2:] == [r[0] for r in t["Ocasiones"][1:]] == t["Esfuerzo por ocasión"][0][1:]
    assert len(t["Esfuerzo por ocasión"]) == 3


def test_rate_by_station_with_paired_cameras_does_not_double_the_days(tmp_path):
    p = _project(cams=("A", "B"), dates=("2025-05-01 00:00", "2025-05-05 00:00"), stations={"A": "S", "B": "S"})
    ds = _ds(tmp_path, [_row("A", "1.mp4", 1, "Puma concolor", "2025-05-01T10:00:00", 1)], p)
    assert [r[4] for r in _sheets(ds, "estacion")["IAR"][1:]] == [4, 4]
    assert [r[4] for r in _sheets(ds)["IAR"][1:]] == [8, 8]


def test_without_dates_the_tables_say_what_is_missing(tmp_path):
    p = _project(cams=("A",), dates=(None, None))
    t = _sheets(_ds(tmp_path, [_row("A", "1.mp4", 1, "Puma concolor", "2025-05-01T10:00:00", 1)], p))
    assert len(t["IAR"]) == len(t["Matriz"]) == 1 and t["Esfuerzo"][1][-1] is None          # nunca un cero inventado
    assert "No calculable" in dict(t["Léame"][1:])["IAR"]


def test_one_clock_correction_for_several_cameras(tmp_path):
    p = _project(cams=("A", "B", "C"))
    store.save(tmp_path, p, "prueba")
    eco = EcologyService(load_settings(), None, None)
    r = eco.fix_clock(tmp_path, ["DSP-A", "DSP-B"], "2015-01-01 00:00:10", "2025-05-02 06:30:00", "Ana")
    got = {d["id"]: d["offset_reloj_s"] for d in store.load(tmp_path)["despliegues"]}
    want = int((dt.datetime(2025, 5, 2, 6, 30) - dt.datetime(2015, 1, 1, 0, 0, 10)).total_seconds())
    assert r["desfase_s"] == want and got == {"DSP-A": want, "DSP-B": want, "DSP-C": 0}
    eco.fix_clock(tmp_path, ["DSP-A"], "2025-05-02 06:30", "2025-05-02 06:30")
    assert store.load(tmp_path)["despliegues"][0]["offset_reloj_s"] == 0
    for bad in (([], "2025-01-01 00:00", "2025-01-01 00:00"), (["DSP-A"], "", "2025-01-01 00:00"), (["NO"], "2025-01-01 00:00", "2025-01-02 00:00")):
        with pytest.raises(ValueError):
            eco.fix_clock(tmp_path, *bad)
    ds = _ds(tmp_path, [_row("B", "1.mp4", 1, "Puma concolor", "2015-01-01T00:00:10", 1)], store.load(tmp_path))
    assert ds.observations[0]["inicio"].startswith("2025-05-02T06:30:00") and ds.observations[0]["despliegue_id"] == "DSP-B"
    assert _sheets(ds)["Registros"][1][9].startswith("2015-01-01")                            # la hora original se conserva


def test_odd_clock_is_only_noticed():
    def m(cam, day, **k):
        return {"camara": cam, "fecha_corregida": f"{day}T10:00:00", **k}
    now = dt.datetime(2025, 7, 1)
    good = [m("A", "2025-05-01"), m("B", "2025-05-03")]
    assert M.odd_clocks([*good, m("C", "2025-06-01")], now) == []
    assert M.odd_clocks([*good, m("C", "2015-01-01")], now) == ["C"]                          # no va con las demas
    assert M.odd_clocks([m("A", "2000-01-01"), m("B", "2026-01-01")], now) == ["A", "B"]      # imposible, aunque sean solo dos
    assert M.odd_clocks([m("A", "2015-01-01"), m("B", "2025-05-03")], now) == []              # con dos no se sabe cual es la rara
    assert M.odd_clocks([*good, m("C", "2030-01-01", fecha_estimada=True)], now) == []

"""Rendimiento y estado del sistema."""

import json
import shutil
import socket

import cv2
import pytest

from craix import diagnostico, modelos
from craix.config import load_settings
from craix.pipeline.rendimiento import Performance, Times

from test_stage1 import FakeDetector, data_folder  # noqa: F401


def test_percentiles_are_right_without_keeping_every_value():
    t = Times()
    for i in range(1, 10001):
        t.add(i / 10000)
    assert abs(t.percentile(95) - 0.95) < 0.05 and abs(t.percentile(50) - 0.5) < 0.03 and t.ms()["maximo"] == 1000 and len(t._bins) < 250
    assert Times().ms() == {} and Performance().summary()["velocidad"] == 0


def test_a_run_leaves_its_performance(data_folder):  # noqa: F811
    from craix.pipeline.jobs import JobManager
    m = JobManager(load_settings())
    m._detector = FakeDetector()
    job = m.start(str(data_folder), None)
    m._thread.join(60)
    p = job.to_dict()["performance"]
    assert job.status == "terminado" and p["archivos"] == 4 and p["velocidad"] > 0 and p["ram_gb"] > 0
    assert {"Leer el video", "MegaDetector", "Guardar y mover", "Del modelo a la pantalla"} <= set(p["partes_ms"])
    saved = json.loads(next((data_folder / "_craix_logs").glob("rendimiento_*.json")).read_text(encoding="utf-8"))
    assert saved["archivos"] == 4 and "crAIX" in saved


def test_every_check_works_without_internet():
    tried = []
    with diagnostico.no_internet(tried):
        with pytest.raises(OSError):
            socket.create_connection(("example.com", 80), timeout=1)
        assert tried.pop() == "example.com"
        res = {r["nombre"]: r for r in diagnostico.run(load_settings())}
    assert tried == [] and socket.socket.connect is not None
    assert not [r for r in res.values() if r["estado"] == "error"], res
    assert cv2.__version__ in res["Lectura de videos y fotos"]["detalle"] and res["Etiquetas y taxonomía de especies"]["estado"] == "ok"


def test_a_failing_check_is_told_and_does_not_stop_the_others(monkeypatch):
    def bad(_):
        raise RuntimeError("roto")
    res = diagnostico.run(load_settings(), [("X", bad)])
    assert res[0] == {"nombre": "X", "estado": "error", "detalle": "RuntimeError: roto"} and len(res) == len(diagnostico.CHECKS) + 1


def test_species_files_of_another_version_are_noticed(tmp_path):
    src = load_settings().species_model_dir
    info = json.loads((src / "info.json").read_text(encoding="utf-8"))
    for k in ("classifier_labels", "taxonomy", "geofence"):
        shutil.copy(src / info[k], tmp_path)
    assert modelos.companions(tmp_path, info) == []
    with open(tmp_path / info["taxonomy"], "a", encoding="utf-8") as fh:
        fh.write("x")
    assert modelos.companions(tmp_path, info) == [info["taxonomy"]]


def test_the_build_tells_the_opencv_really_in_use():
    from craix import compilacion
    from craix.paths import project_root
    assert compilacion.collect(project_root())["paquetes"]["opencv (en uso)"] == cv2.__version__

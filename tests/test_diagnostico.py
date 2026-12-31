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
    assert {"Leer el video", "MegaDetector", "Guardar y mover", "Del modelo a la vista lista"} <= set(p["partes_ms"])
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


def test_a_freeze_is_never_hidden_and_a_change_of_file_is_not_a_freeze(monkeypatch):
    from craix.pipeline import rendimiento
    now = [100.0]
    monkeypatch.setattr(rendimiento.time, "perf_counter", lambda: now[0])
    p = Performance()
    for t, media in ((0, "a"), (0.05, "a"), (3.05, "a"), (3.1, "a"), (8.1, "b"), (8.15, "b")):
        now[0] = 100 + t
        p.shown(now[0], media)
    s = p.summary()
    gap = s["partes_ms"]["Entre cuadros de la vista"]
    assert gap["veces"] == 4 and gap["maximo"] == 3000 and s["pausas"] == {"mas_de_250_ms": 1, "mas_de_500_ms": 1, "mas_de_1000_ms": 1}
    assert s["vista_por_segundo"] == 1.3 and s["partes_ms"]["Entre un archivo y otro"]["maximo"] == 5000


@pytest.mark.parametrize("spent,says", [({"modelo": 9, "espera": 1}, "MegaDetector"), ({"modelo": 6, "espera": 4}, "lectura"), ({"modelo": 2, "guardar": 8}, "disco"),
                                        ({"modelo": 4, "guardar": 3, "seguimiento": 3}, "nada en especial"), ({"modelo": 0.1}, "")])
def test_the_bottleneck_is_named_only_with_evidence(spent, says):
    p = Performance()
    for k, v in spent.items():
        p.times[k].add(v)
    assert says in p.summary()["limita"] and bool(says) == bool(p.summary()["limita"])


def test_the_memory_peak_is_seen_in_the_middle_of_a_file():
    import time
    p = Performance()
    p.start()
    block = bytearray(300_000_000)
    time.sleep(1.6)
    del block
    p.stop()
    top = p.ram
    p.file_done()
    import psutil
    assert p.ram == top and top - psutil.Process().memory_info().rss / 1e9 > 0.2 and p.summary()["ram_libre_minima_gb"] > 0


def test_a_frame_sent_to_two_tabs_counts_once():
    p = Performance()
    p.sent(1, 1.0), p.sent(1, 1.0), p.sent(2, 0.0), p.sent(3, 1.0)
    assert p.times["envio"].n == 2


def test_the_same_video_gives_the_same_frames_on_any_computer(tmp_path):
    import time
    import numpy as np
    from craix.detection.video_analyzer import VideoAnalyzer
    path = tmp_path / "a.mp4"
    out = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 30, (160, 160))
    for i in range(600):
        f = np.zeros((160, 160, 3), np.uint8)
        if i % 170 > 60:
            f[40:80, 40:80] = 255
        out.write(f)
    out.release()

    class Slow(FakeDetector):
        def __init__(self, s):
            self.s = s

        def detect(self, *a, **k):
            time.sleep(self.s)
            return super().detect(*a, **k)
    seen = []
    for s in (0, 0.003, 0.02):
        frames = []
        VideoAnalyzer(Slow(s), load_settings().section("video")).analyze(path, on_frame=lambda f, d, n, t: frames.append(n))
        seen.append(frames)
    assert seen[0] == seen[1] == seen[2] and len(seen[0]) > 60


def test_labels_in_another_order_are_refused():
    from craix.species.taxonomy import Taxonomy
    tax = Taxonomy(load_settings().species_model_dir)
    labels = (tax.model_dir / tax.info["classifier_labels"]).read_text(encoding="utf-8").split("\n")
    labels = [x for x in labels if x.strip()]
    modelos.label_order([x + " (corregido)" for x in labels], tax.info)          # cambiar un nombre en español si se puede
    with pytest.raises(RuntimeError, match="orden"):
        modelos.label_order([labels[1], labels[0], *labels[2:]], tax.info)

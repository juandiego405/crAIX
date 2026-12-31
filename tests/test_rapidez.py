"""Aprobar muchas seguidas: listas sin ir al disco por cada archivo y recorridos solo del video que se esta mirando."""

import time
from pathlib import Path

import pytest

from craix.pipeline import tracks
from craix.storage import rutas


def test_paths_inside_the_campaign(tmp_path):
    f = tmp_path / "Campaña Ñ"
    (f / "CAM1" / "ROI").mkdir(parents=True)
    crop = f / "CAM1" / "ROI" / "a.jpg"
    crop.write_bytes(b"x")
    assert rutas.rel(f, crop) == rutas.rel(f, str(crop).replace("\\", "/")) == rutas.rel(f, f / "CAM1" / ".." / "CAM1" / "ROI" / "a.jpg") == "CAM1/ROI/a.jpg"
    for out in (tmp_path / "otra" / "a.jpg", f / ".." / "a.jpg", Path(str(f) + "2") / "a.jpg", f):
        assert rutas.rel(f, out) in (None, ".")
    here = rutas.Present()
    assert here(crop) and not here(f / "CAM1" / "ROI" / "b.jpg") and not here(f / "nada" / "a.jpg")


def test_a_list_is_built_once_per_answer_and_never_kept():
    class Source:
        built = 0

        @rutas.shared
        def list_items(self, folder):
            self.built += 1
            return {"n": self.built}
    s = Source()
    with rutas.once():
        with rutas.once():
            assert s.list_items("a") is s.list_items("a")
        assert s.list_items("a")["n"] == 1 and s.list_items("b")["n"] == 2
    assert s.list_items("a")["n"] == 3 and s.list_items("a")["n"] == 4


@pytest.fixture()
def refiner(monkeypatch, tmp_path):
    monkeypatch.setattr(tracks, "WAIT_S", 0.3)
    r, seen = tracks.TrackRefiner(None, type("J", (), {"is_running": lambda self: False})()), []

    def refine(folder, vid):
        seen.append(vid)
        for _ in range(20):
            if tracks._key(folder, vid) not in r._wanted:
                raise tracks._Left()
            time.sleep(0.02)
        return 1
    r.refine, r.seen, r.folder = refine, seen, tmp_path
    return r


def _until(fn):
    for _ in range(200):
        if fn():
            return True
        time.sleep(0.02)
    return False


def test_going_fast_through_videos_only_computes_the_last(refiner):
    for v in "abcdef":
        refiner.request(refiner.folder, [v])
        time.sleep(0.05)
    assert _until(lambda: refiner.status(refiner.folder, "f")["status"] == "listo")
    assert refiner.seen == ["f"] and refiner.status(refiner.folder, "a")["status"] == "sin_pedir" and not refiner.busy()


def test_leaving_a_video_stops_its_calculation_and_coming_back_repeats_it(refiner):
    refiner.request(refiner.folder, ["a"])
    assert _until(lambda: refiner.seen == ["a"])
    refiner.request(refiner.folder, ["b", "c"])
    assert _until(lambda: refiner.status(refiner.folder, "c")["status"] == "listo")
    assert refiner.seen == ["a", "b", "c"] and refiner.status(refiner.folder, "a")["status"] == "sin_pedir"
    refiner.request(refiner.folder, ["a"])
    assert _until(lambda: refiner.status(refiner.folder, "a")["status"] == "listo")

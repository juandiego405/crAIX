"""Varias vistas por animal, «en blanco» en animales confirmados y personas en video."""

import cv2
import numpy as np
import pytest

from craix.species import vistas
from craix.species.classifier import SpeciesClassifier
from craix.species.taxonomy import BLANK, Taxonomy, blank_of, combine
from test_species import BLANK as BLANK_LABEL, CIERVO, PECARI, TATABRO, model_dir  # noqa: F401


def test_the_moments_are_the_best_ones_spread_over_the_video():
    track = [[n, 0.1, 0.1, 0.2, 0.2, 0.9 if n >= 30 else 0.1] for n in range(0, 60, 3)]
    got = [n for n, _ in vistas.moments({"trayectoria": track, "frame_number": 3, "megadetector_bbox": [0, 0, 1, 1]}, 5)]
    assert len(got) == 5 and got == sorted(got) and got[0] >= 30 and got[-1] == 57
    assert vistas.moments({"frame_number": 7, "megadetector_bbox": [0, 0, 1, 1]}, 5) == [(7, [0, 0, 1, 1])] and vistas.moments({}, 5) == []


def test_every_animal_gets_its_own_tight_crops_and_a_broken_file_gives_none(tmp_path):
    out = cv2.VideoWriter(str(tmp_path / "v.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), 10, (200, 100))
    for _ in range(20):
        f = np.zeros((100, 200, 3), np.uint8)
        f[:, :100] = 200
        out.write(f)
    out.release()
    tr = lambda x: [[n, x, 0.2, 0.2, 0.4, 0.9] for n in range(1, 20, 3)]                          # noqa: E731
    got = vistas.crops(tmp_path / "v.mp4", True, {"a": {"trayectoria": tr(0.1)}, "b": {"trayectoria": tr(0.7)}}, 3)
    assert [len(got[k]) for k in "ab"] == [3, 3] and got["a"][0].shape[:2] == (40, 40)
    assert got["a"][0].mean() > 150 and got["b"][0].mean() < 50
    (tmp_path / "malo.mp4").write_bytes(b"nada")
    assert vistas.crops(tmp_path / "malo.mp4", True, {"a": {"trayectoria": tr(0.1)}}, 3) == {"a": []}


def test_views_are_averaged_and_blank_does_not_compete(monkeypatch):
    clf = SpeciesClassifier.__new__(SpeciesClassifier)
    clf.labels = [PECARI, TATABRO, BLANK_LABEL, CIERVO, "x;mammalia;;;;;otro"]
    table = {0: [0.1, 0.0, 0.8, 0.1, 0.0], 1: [0.7, 0.1, 0.2, 0.0, 0.0], 2: [0.0, 0.9, 0.0, 0.1, 0.0]}
    clf._run = lambda arrays: (np.array([table[int(a)] for a in arrays]), np.array([[float(a)] for a in arrays]))
    rows, vectors = clf.predict_views([[0, 1], [2]], batch=2)
    assert rows[0]["clases"][0] == PECARI and rows[0]["puntajes"][0] == pytest.approx(0.4 / 0.5) and rows[0]["en_blanco"] == 0.5 and rows[0]["vistas"] == 2
    assert BLANK_LABEL not in rows[0]["clases"][:3] and rows[1]["clases"][0] == TATABRO
    assert vectors.tolist() == [[0.0], [2.0]]                                       # el embedding es siempre el del recorte guardado


def test_a_confirmed_animal_is_never_left_as_blank(model_dir):  # noqa: F811
    tax = Taxonomy(model_dir)
    label, score, source = combine(tax, [BLANK_LABEL, PECARI, TATABRO], [0.7, 0.24, 0.03], "COL", 0.5)
    assert (label, source) == (PECARI, "clasificador") and score == pytest.approx(0.8)
    assert combine(tax, [BLANK_LABEL], [0.99], "COL", 0.5)[2] == "sin_identificar"
    assert blank_of({"clases": [BLANK_LABEL, PECARI], "puntajes": [0.7, 0.3]}) == 0.7 and blank_of({"clases": [], "puntajes": [], "en_blanco": 0.2}) == 0.2
    assert BLANK in BLANK_LABEL


# ------------------------------------------------------------------ personas en video
class Scripted:
    """Lo que «ve» en cada cuadro analizado, en orden."""
    threshold = 0.5

    def __init__(self, *seen):
        self.seen = list(seen)

    def detect(self, image, name="", threshold=None):
        from craix.detection.megadetector import FrameResult
        return FrameResult(self.seen.pop(0) if self.seen else [])


A = {"category": "1", "conf": 0.9, "bbox": [0.1, 0.1, 0.2, 0.2]}
P = {"category": "2", "conf": 0.9, "bbox": [0.5, 0.1, 0.3, 0.8]}
PACK = {"category": "1", "conf": 0.8, "bbox": [0.55, 0.3, 0.1, 0.1]}


@pytest.mark.parametrize("seen,animals,people", [
    ([[P], [A], [A], [A]], True, 1),                     # un solo cuadro «persona» ya no borra el animal que viene despues
    ([[P], [P], [A], [A], [A]], False, 2),               # dos: es un video de personas y se deja de mirar
    ([[A], [A], [P], [P], [A]], True, 2),
    ([[P, PACK], [P, PACK], []], False, 2),              # la mochila no es fauna
    ([[P], [], []], False, 1),
])
def test_one_frame_with_a_person_does_not_throw_away_the_animal(tmp_path, seen, animals, people):
    from craix.config import load_settings
    from craix.detection.video_analyzer import VideoAnalyzer
    out = cv2.VideoWriter(str(tmp_path / "v.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), 10, (64, 64))
    for _ in range(30):
        out.write(np.zeros((64, 64, 3), np.uint8))
    out.release()
    r = VideoAnalyzer(Scripted(*seen), load_settings().section("video")).analyze(tmp_path / "v.mp4", faint=0.15)
    assert (r.has_animals, r.human_detections) == (animals, people)

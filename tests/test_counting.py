"""Conteo de individuos: seguimiento entre cuadros, recortes por animal y conteo en la revision."""

import io
import json
import threading
from pathlib import Path

import cv2
import numpy as np
import pytest

from craix.config import load_settings
from craix.detection.megadetector import FrameResult
from craix.detection.tracking import Tracker, dedupe, max_simultaneous
from craix.pipeline.stage1 import Stage1Runner
from craix.pipeline.state import JobState
from craix.review.service import ReviewService
from craix.storage.folders import FolderManager, is_roi_crop


def _det(x, y, w=0.1, h=0.1, conf=0.9):
    return {"category": "1", "conf": conf, "bbox": [x, y, w, h]}


# ------------------------------------------------------------------ seguimiento
def test_tracker_follows_two_animals_walking():
    tr = Tracker(max_gap_frames=30, min_hits=2)
    for f in range(0, 60, 3):
        tr.update([_det(0.1 + f * 0.005, 0.4), _det(0.6 - f * 0.004, 0.5)], f)
    good = tr.confirmed()
    assert len(good) == 2
    assert all(t.hits == 20 for t in good)


def test_tracker_bridges_short_gap_and_running_animal():
    tr = Tracker(max_gap_frames=30, min_hits=2)
    x = 0.05
    for f in range(0, 90, 3):
        x += 0.03                     # corre: mas de media caja por cuadro analizado
        if 30 <= f < 45:              # desaparece medio segundo (tapado por la vegetacion)
            continue
        tr.update([_det(x, 0.4, 0.06, 0.06)], f)
    assert len(tr.confirmed()) == 1


def test_spurious_single_frame_detection_is_not_an_animal():
    tr = Tracker(max_gap_frames=30, min_hits=2)
    for f in range(0, 30, 3):
        dets = [_det(0.2, 0.2)]
        if f == 12:
            dets.append(_det(0.8, 0.8))   # aparece en un solo cuadro
        tr.update(dets, f)
    assert len(tr.confirmed()) == 1


def test_max_simultaneous_ignores_one_off_peaks():
    assert max_simultaneous([2, 2, 3, 3, 4, 3, 2]) == 3        # el 4 solo se vio una vez
    assert max_simultaneous([2, 4, 4, 3]) == 4
    assert max_simultaneous([1]) == 1
    assert max_simultaneous([]) == 0


def test_dedupe_removes_box_inside_box():
    body = _det(0.2, 0.2, 0.3, 0.3, 0.95)
    head = _det(0.22, 0.22, 0.27, 0.27, 0.6)    # casi la misma caja, dentro de la otra
    other = _det(0.6, 0.6, 0.1, 0.1, 0.8)
    assert dedupe([head, body, other]) == [body, other]


# ------------------------------------------------------------------ etapa 1 con varios animales
class HerdDetector:
    """Ve un animal por cada cuadro blanco del frame (izquierda y derecha)."""
    device_name = "CPU (fake)"
    threshold = 0.5

    def detect(self, image_rgb, image_id="frame", threshold=None):
        arr = np.asarray(image_rgb)
        dets = []
        for x0, rel in ((20, 0.1), (100, 0.6)):
            if arr[60:80, x0:x0 + 20].mean() > 200:
                dets.append({"category": "1", "conf": 0.9, "bbox": [rel, 0.35, 0.15, 0.15]})
        return FrameResult(detections=dets)


def _herd_video(path: Path, frames=40):
    vw = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 10, (160, 160))
    for i in range(frames):
        f = np.zeros((160, 160, 3), np.uint8)
        f[55:85, 15:45] = 255                 # animal 1 todo el video
        if i >= 10:
            f[55:85, 95:125] = 255            # animal 2 entra despues
        vw.write(f)
    vw.release()


@pytest.fixture()
def herd(tmp_path):
    cam = tmp_path / "OTMIN009"
    cam.mkdir()
    _herd_video(cam / "manada.mp4")
    img = np.zeros((160, 160, 3), np.uint8)
    img[55:85, 15:45] = 255
    img[55:85, 95:125] = 255
    cv2.imwrite(str(cam / "foto2.jpg"), img)
    settings = load_settings()
    cams = [c for c in FolderManager(settings).scan(tmp_path) if c.pending_videos or c.pending_images]
    Stage1Runner(settings, HerdDetector(), JobState(job_id="t", data_folder=str(tmp_path)),
                 threading.Event(), show_preview=False).run(tmp_path, cams)
    return tmp_path


def _records(folder):
    return {r["original_name"]: r for r in json.loads((folder / "video_detections.json").read_text(encoding="utf-8"))}


def test_stage1_saves_one_crop_per_animal_and_counts(herd):
    recs = _records(herd)
    video, photo = recs["manada.mp4"], recs["foto2.jpg"]
    for rec in (video, photo):
        assert rec["conteo"]["individuos_modelo"] == 2
        assert len(rec["animales"]) == 2
        assert [a["animal_id"] for a in rec["animales"]] == [1, 2]
        assert all(Path(a["roi_filepath"]).exists() for a in rec["animales"])
        # compatibilidad: roi_detection sigue siendo el recorte principal (a1)
        assert rec["roi_detection"]["roi_filepath"] == rec["animales"][0]["roi_filepath"]
        assert "_a1_" in Path(rec["roi_detection"]["roi_filepath"]).name
    assert video["animales"][0]["frames_detectado"] >= 2
    # trayectoria cuadro a cuadro para dibujar el recuadro sobre el video en el resumen (Etapa 4)
    tr = video["animales"][0]["trayectoria"]
    assert len(tr) == video["animales"][0]["frames_detectado"] and len(tr[0]) == 6
    assert [p[0] for p in tr] == video["animales"][0]["frames"]
    assert "trayectoria" not in video["roi_detection"]
    assert len(list((herd / "OTMIN009" / "ROI_animal_images").glob("*.jpg"))) == 4


def test_review_count_override_and_undo(herd):
    svc = ReviewService(load_settings())
    items = {i["name"]: i for i in svc.list_items(herd)["items"]}
    item = items["manada.mp4"]
    assert item["count_model"] == 2 and len(item["animals"]) == 2

    svc.decide(herd, item["id"], "aprobar", "Ana", count=3)
    assert _records(herd)["manada.mp4"]["conteo"]["individuos_revisado"] == 3
    row = list(svc._log(herd).read())[-1]
    assert (row["conteo_modelo"], row["conteo_final"]) == ("2", "3")

    svc.undo(herd, "Ana")
    assert "individuos_revisado" not in _records(herd)["manada.mp4"]["conteo"]


def test_discard_and_undo_move_every_crop(herd):
    svc = ReviewService(load_settings())
    cam = herd / "OTMIN009"
    item = {i["name"]: i for i in svc.list_items(herd)["items"]}["manada.mp4"]
    crops = [Path(a["roi_filepath"]).name for a in _records(herd)["manada.mp4"]["animales"]]

    svc.decide(herd, item["id"], "mover", "Ana", "era sombra")
    assert all((cam / "ROI_descartados" / c).exists() for c in crops)
    assert "manada.mp4" not in _records(herd)

    svc.undo(herd, "Ana")
    rec = _records(herd)["manada.mp4"]
    assert all(Path(a["roi_filepath"]).exists() for a in rec["animales"])
    assert {Path(a["roi_filepath"]).name for a in rec["animales"]} == set(crops)
    assert not list((cam / "ROI_descartados").glob("*.registro.json"))


def test_manual_move_to_with_animals_takes_count(tmp_path):
    cam = tmp_path / "OTMIN010"
    (cam / "no_animals_images").mkdir(parents=True)
    cv2.imwrite(str(cam / "no_animals_images" / "f.jpg"), np.full((80, 80, 3), 120, np.uint8))
    svc = ReviewService(load_settings())
    item = svc.list_items(tmp_path)["items"][0]
    svc.decide(tmp_path, item["id"], "mover", "Ana", bbox=[0.1, 0.1, 0.5, 0.5], count=5)
    rec = _records(tmp_path)["f.jpg"]
    assert rec["conteo"]["individuos_revisado"] == 5 and len(rec["animales"]) == 1


def test_stable_count_speeds_up_long_video(tmp_path):
    """Un animal quieto 30 s: el salto crece mientras el conteo no cambia (antes se analizaba 1 de cada 3)."""
    from craix.detection.video_analyzer import VideoAnalyzer
    path = tmp_path / "largo.mp4"
    _herd_video(path, frames=615)
    settings = load_settings()
    res = VideoAnalyzer(HerdDetector(), settings.section("video")).analyze(path)
    assert res.has_animals and res.max_simultaneous == 2
    assert res.frames_analyzed < 615 / 3 * 0.4, res.frames_analyzed


def test_manual_move_with_several_boxes_and_undo(tmp_path):
    cam = tmp_path / "OTMIN011"
    (cam / "no_animals_images").mkdir(parents=True)
    cv2.imwrite(str(cam / "no_animals_images" / "g.jpg"), np.full((100, 200, 3), 90, np.uint8))
    svc = ReviewService(load_settings())
    item = svc.list_items(tmp_path)["items"][0]
    boxes = [[0.05, 0.1, 0.2, 0.3], [0.4, 0.1, 0.2, 0.3], [0.7, 0.5, 0.2, 0.3]]
    svc.decide(tmp_path, item["id"], "mover", "Ana", crops=[{"bbox": b} for b in boxes])

    rec = _records(tmp_path)["g.jpg"]
    assert rec["conteo"]["individuos_revisado"] == 3          # sin conteo escrito: uno por recuadro
    assert [a["animal_id"] for a in rec["animales"]] == [1, 2, 3]
    names = [Path(a["roi_filepath"]).name for a in rec["animales"]]
    assert all(Path(a["roi_filepath"]).exists() for a in rec["animales"])
    assert [n.split("_")[2] for n in names] == ["revision1", "revision2", "revision3"]
    assert all(is_roi_crop(Path(n)) for n in names)        # restablecer_prueba los reconoce como recortes
    row = list(svc._log(tmp_path).read())[-1]
    assert row["recuadro_roi"].count("|") == 2 and row["conteo_final"] == "3"

    svc.undo(tmp_path, "Ana")
    assert "g.jpg" not in _records(tmp_path)
    assert sorted(p.name for p in (cam / "ROI_descartados").glob("*.jpg")) == sorted(names)
    assert not list((cam / "ROI_animal_images").glob("*.jpg"))


# ------------------------------------------------------------------ recorrido detallado para el resumen
class _Jobs:
    def __init__(self):
        self.det = HerdDetector()

    def detector(self):
        return self.det

    def is_running(self):
        return False


def test_track_refiner_saves_dense_trajectory_per_animal(herd):
    from craix.pipeline.tracks import TrackRefiner
    settings = load_settings()
    rec = _records(herd)["manada.mp4"]
    vid = Path(rec["video_filepath"]).relative_to(herd).as_posix()
    refiner = TrackRefiner(settings, _Jobs())
    assert refiner.refine(herd, vid) == 2                    # las dos trayectorias se emparejan
    rec = _records(herd)["manada.mp4"]
    assert rec["recorrido"]["version"] == 1 and rec["recorrido"]["paso"] == 4   # "CPU" -> cada 4 cuadros
    for a in rec["animales"]:
        frames = [p[0] for p in a["trayectoria"]]
        assert frames == sorted(frames) and all(f % 4 == 0 for f in frames)
    left = next(a for a in rec["animales"] if a["megadetector_bbox"][0] < 0.3)
    assert left["trayectoria"][0][1:5] == [0.1, 0.35, 0.15, 0.15]
    assert refiner.refine(herd, vid) == 0                    # ya calculado: no se repite


def test_remove_and_restore_duplicate_individual(herd):
    from craix.pipeline.stage3 import SpeciesEngine
    from craix.review.species_review import SpeciesReview
    settings = load_settings()
    sr = SpeciesReview(settings, SpeciesEngine(settings))
    rec = _records(herd)["manada.mp4"]
    a2 = Path(rec["animales"][1]["roi_filepath"])
    crop_id = a2.relative_to(herd).as_posix()
    vid = Path(rec["video_filepath"]).relative_to(herd).as_posix()

    assert sr.remove_animal(herd, crop_id, "Ana", "mismo animal") == {"removed": 2, "left": 1}
    rec = _records(herd)["manada.mp4"]
    assert [a["animal_id"] for a in rec["animales"]] == [1]
    assert rec["conteo"]["individuos_revisado"] == 1
    gone = rec["animales_eliminados"][0]
    assert not a2.exists() and Path(gone["roi_filepath"]).exists()
    assert "ROI_descartados" in gone["roi_filepath"]

    with pytest.raises(Exception):        # el ultimo individuo no se quita desde aqui
        sr.remove_animal(herd, Path(rec["animales"][0]["roi_filepath"]).relative_to(herd).as_posix(), "Ana")

    sr.restore_animal(herd, vid, 2, "Ana")
    rec = _records(herd)["manada.mp4"]
    assert [a["animal_id"] for a in rec["animales"]] == [1, 2] and a2.exists()
    assert "animales_eliminados" not in rec and "individuos_revisado" not in rec["conteo"]


def test_redo_after_undo_reapplies_decisions(herd):
    svc = ReviewService(load_settings())
    item = {i["name"]: i for i in svc.list_items(herd)["items"]}["manada.mp4"]
    assert svc.redo_info(herd, "Ana") is None

    svc.decide(herd, item["id"], "aprobar", "Ana", count=3)
    svc.undo(herd, "Ana")
    assert svc.redo_info(herd, "Ana")["label"].startswith("manada.mp4")
    svc.redo(herd, "Ana")
    assert _records(herd)["manada.mp4"]["conteo"]["individuos_revisado"] == 3
    assert svc.redo_info(herd, "Ana") is None              # ya no queda nada por rehacer

    # con -> sin animales: deshacer y rehacer mueven otra vez todo
    item = {i["name"]: i for i in svc.list_items(herd)["items"]}["manada.mp4"]
    svc.decide(herd, item["id"], "mover", "Ana", "era sombra")
    svc.undo(herd, "Ana")
    assert "manada.mp4" in _records(herd)
    svc.redo(herd, "Ana")
    assert "manada.mp4" not in _records(herd)


def test_tables_export_csv_and_xlsx(tmp_path):
    import zipfile
    from craix.storage import tables
    cols, rows = ["cámara", "n"], [["OTMIN046", "12"], ["Ñ & <x>", "3,5"]]
    xlsx = tables.to_xlsx(cols, rows, "Revisión")
    z = zipfile.ZipFile(io.BytesIO(xlsx))
    sheet = z.read("xl/worksheets/sheet1.xml").decode()
    assert "<v>12</v>" in sheet and "Ñ &amp; &lt;x&gt;" in sheet and "<v>3.5</v>" in sheet
    csv_bytes = tables.to_csv(cols, rows)
    assert csv_bytes.startswith("﻿".encode()) and b"OTMIN046;12" in csv_bytes
    p = tmp_path / "t.csv"
    p.write_bytes(csv_bytes)
    assert tables.read_csv(p) == (cols, rows)


def test_live_preview_boxes_use_track_colors():
    """La vista en vivo dibuja recuadros redondeados con el color de cada individuo y su etiqueta."""
    from craix.detection.drawing import PALETTE, draw_boxes

    frame = np.full((540, 960, 3), 90, np.uint8)
    dets = [{"category": "1", "conf": 0.94, "bbox": [0.1, 0.3, 0.2, 0.3], "track": 1},
            {"category": "1", "conf": 0.81, "bbox": [0.5, 0.3, 0.2, 0.3], "track": 2},
            {"category": "2", "conf": 0.70, "bbox": [0.8, 0.1, 0.15, 0.5]}]
    out = draw_boxes(frame.copy(), dets)
    assert out.shape == frame.shape
    for k in (0, 1):
        rgb = np.array(PALETTE[k])
        assert (np.abs(out[:, :, ::-1].astype(int) - rgb).sum(axis=2) < 6).sum() > 200
    assert draw_boxes(frame.copy(), []).tolist() == frame.tolist()

"""Pruebas rapidas de la Etapa 1 con un detector falso (no requieren GPU ni el modelo)."""

import json
import threading
import time
from pathlib import Path

import cv2
import numpy as np
import pytest

from craix.config import load_settings
from craix.detection.megadetector import FrameResult
from craix.pipeline.stage1 import Stage1Runner
from craix.pipeline.state import JobState
from craix.storage.folders import FolderManager
from craix.storage.roi import expanded_crop


class FakeDetector:
    """Detecta un 'animal' si el frame tiene un cuadro blanco; 'persona' si es rojo."""
    device_name = "CPU (fake)"
    threshold = 0.5

    def detect(self, image_rgb, image_id="frame", threshold=None):
        arr = np.asarray(image_rgb)
        dets = []
        if arr[40:60, 40:60].mean() > 200:
            dets.append({"category": "1", "conf": 0.9, "bbox": [0.25, 0.25, 0.25, 0.25]})
        if arr[40:60, 40:60, 0].mean() > 200 and arr[40:60, 40:60, 1].mean() < 50:
            dets = [{"category": "2", "conf": 0.9, "bbox": [0.25, 0.25, 0.25, 0.25]}]
        return FrameResult(detections=dets)


def _write_video(path: Path, color, frames=40):
    vw = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 10, (160, 160))
    for _ in range(frames):
        f = np.zeros((160, 160, 3), np.uint8)
        if color is not None:
            f[40:80, 40:80] = color
        vw.write(f)
    vw.release()


@pytest.fixture()
def data_folder(tmp_path):
    cam = tmp_path / "OTMIN001"
    cam.mkdir()
    _write_video(cam / "animal.mp4", (255, 255, 255))
    _write_video(cam / "vacio.mp4", None)
    _write_video(cam / "persona.mp4", (0, 0, 255))  # BGR rojo
    img = np.zeros((160, 160, 3), np.uint8)
    img[40:80, 40:80] = 255
    cv2.imwrite(str(cam / "foto.jpg"), img)
    (tmp_path / "OTMIN002").mkdir()  # camara vacia
    return tmp_path


def test_scan_lists_cameras(data_folder):
    cams = FolderManager(load_settings()).scan(data_folder)
    assert [c.name for c in cams] == ["OTMIN001", "OTMIN002"]
    assert len(cams[0].pending_videos) == 3 and len(cams[0].pending_images) == 1


def test_stage1_separates_and_writes_contract(data_folder):
    settings = load_settings()
    cams = [c for c in FolderManager(settings).scan(data_folder) if c.pending_videos or c.pending_images]
    state = JobState(job_id="t", data_folder=str(data_folder))
    Stage1Runner(settings, FakeDetector(), state, threading.Event(), show_preview=True).run(data_folder, cams)

    cam = data_folder / "OTMIN001"
    assert (cam / "detected_videos" / "animal.mp4").exists()
    assert (cam / "no_animals_videos" / "vacio.mp4").exists()
    assert (cam / "people_videos" / "persona.mp4").exists()          # solo personas: carpeta aparte
    assert (cam / "detected_images" / "foto.jpg").exists()
    assert len(list((cam / "ROI_animal_images").glob("*.jpg"))) == 2

    records = json.loads((data_folder / "video_detections.json").read_text(encoding="utf-8"))
    assert {r["original_name"] for r in records} == {"animal.mp4", "foto.jpg"}
    for r in records:  # campos que consume la Etapa 2 (SpeciesNet)
        assert {"video_filepath", "roi_detection"} <= r.keys()
        assert Path(r["roi_detection"]["roi_filepath"]).exists()
    assert (data_folder / "resumen_etapa1.csv").exists()
    assert state.get_frame()[1] is not None  # hubo vista en vivo
    t = state.totals()
    assert t["people"] == 1 and t["videos_animals"] == 1 and t["images_animals"] == 1


def test_rerun_keeps_previous_records(data_folder):
    settings = load_settings()
    fm = FolderManager(settings)
    for _ in range(2):
        cams = [c for c in fm.scan(data_folder) if c.pending_videos or c.pending_images]
        Stage1Runner(settings, FakeDetector(), JobState("t", str(data_folder)), threading.Event()).run(data_folder, cams)
        _write_video(data_folder / "OTMIN001" / f"animal_{time.time_ns()}.mp4", (255, 255, 255))
    records = json.loads((data_folder / "video_detections.json").read_text(encoding="utf-8"))
    assert len(records) == 3  # 2 de la primera corrida + 1 de la segunda


def test_cancel_leaves_files_pending(data_folder):
    settings = load_settings()
    cams = FolderManager(settings).scan(data_folder)
    cancel = threading.Event()
    cancel.set()
    Stage1Runner(settings, FakeDetector(), JobState("t", str(data_folder)), cancel).run(data_folder, cams)
    assert (data_folder / "OTMIN001" / "animal.mp4").exists()


def test_expanded_crop_stays_inside_image():
    frame = np.zeros((100, 200, 3), np.uint8)
    crop = expanded_crop(frame, [0.9, 0.9, 0.2, 0.2], 1.5)
    assert crop.shape[0] > 0 and crop.shape[1] > 0



def test_stray_roi_crops_are_not_processed_as_photos(data_folder):
    """Un recorte ROI que quedo entre las fotos no es una captura: no se procesa ni cuenta como pendiente."""
    import shutil
    cam = data_folder / "OTMIN001"
    shutil.copy(cam / "foto.jpg", cam / "02070021_f30_a1_20220207_023131.jpg")
    shutil.copy(cam / "foto.jpg", cam / "05200005_f120_revision_20250520_054740.jpg")
    settings = load_settings()
    fm = FolderManager(settings)
    c = [c for c in fm.scan(data_folder) if c.name == "OTMIN001"][0]
    assert [p.name for p in c.pending_images] == ["foto.jpg"]
    assert len(fm.stray_crops(cam)) == 2


class BoxesDetector:
    """Devuelve las cajas fijadas por nombre de archivo (animal = 1, persona = 2)."""
    device_name = "CPU (fake)"
    threshold = 0.5
    boxes = {}

    def detect(self, image_rgb, image_id="frame", threshold=None):
        return FrameResult(detections=[dict(d) for d in self.boxes.get(image_id, [])])


def test_people_go_to_their_own_folder_but_animals_with_people_stay(tmp_path):
    """Personas sin animal -> people_images. Animal y persona -> con animales (marcado). Un «animal» que es
    parte de la persona (caja dentro de la persona) no cuenta como fauna."""
    cam = tmp_path / "OTMIN009"
    cam.mkdir()
    img = np.full((160, 160, 3), 90, np.uint8)
    for n in ("solo_persona.jpg", "animal_y_persona.jpg", "mochila.jpg"):
        cv2.imwrite(str(cam / n), img)
    person = {"category": "2", "conf": 0.9, "bbox": [0.5, 0.1, 0.3, 0.8]}
    BoxesDetector.boxes = {
        "solo_persona.jpg": [person],
        "animal_y_persona.jpg": [person, {"category": "1", "conf": 0.8, "bbox": [0.05, 0.6, 0.2, 0.2]}],
        "mochila.jpg": [person, {"category": "1", "conf": 0.6, "bbox": [0.55, 0.3, 0.1, 0.15]}],
    }
    settings = load_settings()
    cams = [c for c in FolderManager(settings).scan(tmp_path) if c.pending_images]
    Stage1Runner(settings, BoxesDetector(), JobState("t", str(tmp_path)), threading.Event()).run(tmp_path, cams)
    assert (cam / "people_images" / "solo_persona.jpg").exists()
    assert (cam / "people_images" / "mochila.jpg").exists()
    assert (cam / "detected_images" / "animal_y_persona.jpg").exists()
    rec = json.loads((tmp_path / "video_detections.json").read_text(encoding="utf-8"))
    assert [r["original_name"] for r in rec] == ["animal_y_persona.jpg"] and rec[0]["conteo"]["con_persona"] is True
    # la revisión los ve como «sin animales» (se pueden pasar a con animales) y marcados como persona
    from craix.review.service import ReviewService
    items = {i["name"]: i for i in ReviewService(settings).list_items(tmp_path)["items"]}
    assert items["solo_persona.jpg"]["category"] == "sin_animales" and items["solo_persona.jpg"]["persona"]
    assert FolderManager(settings).scan(tmp_path)[0].processed_images == 3

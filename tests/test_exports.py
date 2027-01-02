"""Archivo de reconocimiento para Timelapse y descargas de fotos y videos con recuadros y nombres."""

import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from craix.config import load_settings
from craix.exports import annotate, timelapse
from craix.storage import detections_json
from test_review import processed  # noqa: F401  (fixture reutilizado)
from test_stage1 import FakeDetector, data_folder  # noqa: F401


class FakeTaxonomy:
    version = "4.0.3a"

    class T:
        def __init__(self, label):
            p = (label.split(";") + [""] * 7)[:7]
            self.uuid, self.label = p[0], label
            self.nombre_comun, self.nombre_cientifico = p[6], f"{p[4].capitalize()} {p[5]}".strip()

        def as_dict(self):
            return {"nivel": "especie", "nombre_comun": self.nombre_comun, "nombre_cientifico": self.nombre_cientifico}

    def taxon(self, label):
        return self.T(label) if label else None


OCELOTE = "22976d14;mammalia;carnivora;felidae;leopardus;pardalis;Ocelote"


def _identify(folder: Path):
    """La foto queda verificada como ocelote; el video, con la predicción del modelo."""
    def fn(records):
        for r in records:
            for a in r.get("animales") or [r["roi_detection"]]:
                ident = a.setdefault("identificacion", {})
                ident["modelo"] = {"etiqueta": OCELOTE, "puntaje": 0.87, "fuente": "clasificador"}
                if r["original_name"] == "foto.jpg":
                    ident["revision"] = {"etiqueta": OCELOTE, "revisor": "Ana"}
    detections_json.update(folder / "video_detections.json", fn)


def test_timelapse_recognition_file(processed):  # noqa: F811
    _identify(processed)
    data = timelapse.build(processed, load_settings(), FakeTaxonomy(), "test")
    res = data.pop("_resumen")
    files = {i["file"]: i for i in data["images"]}
    # todos los procesados, con rutas relativas a la carpeta de la campaña (la raíz de Timelapse)
    assert set(files) == {"OTMIN001/detected_videos/animal.mp4", "OTMIN001/no_animals_videos/vacio.mp4",
                          "OTMIN001/people_videos/persona.mp4", "OTMIN001/detected_images/foto.jpg"}
    assert res["archivos"] == 4 and data["detection_categories"]["1"] == "animal"
    vid = files["OTMIN001/detected_videos/animal.mp4"]
    assert vid["frame_rate"] > 0 and vid["detections"] and all("frame_number" in d for d in vid["detections"])
    assert set(d["frame_number"] for d in vid["detections"]) <= set(vid["frames_processed"])
    assert min(vid["frames_processed"]) >= 0
    foto = files["OTMIN001/detected_images/foto.jpg"]["detections"][0]
    cid, conf = foto["classifications"][0]
    assert conf == 1.0 and data["classification_categories"][cid] == "Ocelote (Leopardus pardalis)"   # verificada
    assert vid["detections"][0]["classifications"][0][1] == 0.87                                        # predicción
    assert data["classification_category_descriptions"][cid] == "mammalia;carnivora;felidae;leopardus;pardalis"
    assert files["OTMIN001/no_animals_videos/vacio.mp4"]["detections"] == []
    b = foto["bbox"]
    assert len(b) == 4 and all(0 <= v <= 1 for v in b)
    json.dumps(data)                                    # serializable


def test_download_with_and_without_boxes(processed, tmp_path):  # noqa: F811
    _identify(processed)
    s = load_settings()
    recs = annotate.records(processed, s)
    tax = FakeTaxonomy()
    # sin recuadros ni nombres: el original tal cual
    orig = annotate.render(processed, s, "OTMIN001/detected_images/foto.jpg", recs, tax, False, False, tmp_path)
    assert orig == (processed / "OTMIN001/detected_images/foto.jpg").resolve()
    # con recuadros: copia distinta, el original no cambia
    before = orig.read_bytes()
    p = annotate.render(processed, s, "OTMIN001/detected_images/foto.jpg", recs, tax, True, True, tmp_path)
    assert p.parent == tmp_path and p.name == "foto_recuadros_nombres.jpg"
    a, b = cv2.imread(str(orig)), cv2.imread(str(p))
    assert a.shape == b.shape and np.abs(a.astype(int) - b.astype(int)).sum() > 0
    assert orig.read_bytes() == before
    # video: mismo número de cuadros, con el recuadro dibujado
    v = annotate.render(processed, s, "OTMIN001/detected_videos/animal.mp4", recs, tax, True, False, tmp_path)
    cap = cv2.VideoCapture(str(v))
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    cap.release()
    src = cv2.VideoCapture(str(processed / "OTMIN001/detected_videos/animal.mp4"))
    assert abs(n - int(src.get(cv2.CAP_PROP_FRAME_COUNT))) <= 1
    src.release()
    with pytest.raises(FileNotFoundError):
        annotate.render(processed, s, "../fuera.jpg", recs, tax, True, True, tmp_path)


def test_zip_by_camera(processed, tmp_path):  # noqa: F811
    import zipfile
    out = tmp_path / "z.zip"
    res = annotate.build_zip(processed, load_settings(), ["OTMIN001/detected_images/foto.jpg",
                                                          "OTMIN001/detected_videos/animal.mp4"],
                             FakeTaxonomy(), True, True, out)
    assert res["archivos"] == 2 and not res["errores"]
    assert sorted(zipfile.ZipFile(out).namelist()) == ["OTMIN001/animal_recuadros_nombres.mp4",
                                                       "OTMIN001/foto_recuadros_nombres.jpg"]


def test_box_at_interpolates_like_the_viewer():
    a = {"trayectoria": [[10, 0.1, 0.1, 0.2, 0.2, 0.9], [20, 0.3, 0.1, 0.2, 0.2, 0.9]],
         "megadetector_bbox": [0.5, 0.5, 0.1, 0.1], "frame_number": 100}
    assert annotate.box_at(a, 15, 20, 30) == pytest.approx([0.2, 0.1, 0.2, 0.2])
    assert annotate.box_at(a, 60, 20, 30) is None
    assert annotate.box_at(a, 100, 20, 30) == [0.5, 0.5, 0.1, 0.1]           # recuadro del recorte


def test_video_without_ffmpeg_uses_opencv(processed, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(annotate, "_ffmpeg", lambda: None)
    s = load_settings()
    v = annotate.render(processed, s, "OTMIN001/detected_videos/animal.mp4", annotate.records(processed, s),
                        FakeTaxonomy(), True, True, tmp_path)
    cap = cv2.VideoCapture(str(v))
    assert cap.isOpened() and int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) > 0
    cap.release()


def test_timelapse_is_sure_only_when_a_person_confirmed():
    from craix.exports.timelapse import _sure
    model = {"etiqueta": "a", "puntaje": 0.8, "top5": {"clases": ["a", "b"], "puntajes": [0.8, 0.1]}}
    assert _sure({"etiqueta": "a", "revisor": "Ana"}, model) == 1.0
    assert _sure({"etiqueta": "a", "revisor": "IA · Demo"}, model) == 0.8
    assert _sure({"etiqueta": "b", "revisor": "IA · Demo"}, model) == 0.1
    assert _sure({"etiqueta": "c", "revisor": "IA · Demo"}, model) == 0.5                                # la IA puso otra: no hay puntaje
    assert _sure({"etiqueta": "a", "revisor": ""}, model) == 0.8                                         # no consta quien

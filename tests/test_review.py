"""Pruebas de la revision humana: aprobar, rectificar y trazabilidad (sin GPU ni modelo)."""

import csv
import json
import threading
from pathlib import Path

import pytest

from craix.config import load_settings
from craix.pipeline.stage1 import Stage1Runner
from craix.pipeline.state import JobState
from craix.review.service import ReviewError, ReviewService
from craix.storage.folders import FolderManager
from test_stage1 import FakeDetector, data_folder  # noqa: F401  (fixture reutilizado)


@pytest.fixture()
def processed(data_folder):  # noqa: F811
    settings = load_settings()
    cams = [c for c in FolderManager(settings).scan(data_folder) if c.pending_videos or c.pending_images]
    Stage1Runner(settings, FakeDetector(), JobState("t", str(data_folder)), threading.Event()).run(data_folder, cams)
    return data_folder


def _items(svc, folder):
    return {i["name"]: i for i in svc.list_items(folder)["items"]}


def _json(folder):
    return json.loads((folder / "video_detections.json").read_text(encoding="utf-8"))


def _log(folder):
    with open(folder / "revision_humana.csv", encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh, delimiter=";"))


def test_list_shows_model_classification(processed):
    items = _items(ReviewService(load_settings()), processed)
    assert items["animal.mp4"]["category"] == "con_animales"
    assert items["animal.mp4"]["roi"] and items["animal.mp4"]["confidence"] == 0.9
    assert items["vacio.mp4"]["category"] == "sin_animales"
    assert all(i["status"] == "pendiente" for i in items.values())


def test_approve_only_logs(processed):
    svc = ReviewService(load_settings())
    before = _json(processed)
    svc.decide(processed, _items(svc, processed)["animal.mp4"]["id"], "aprobar", "Ana", "ok")
    after = _json(processed)
    # Aprobar no mueve nada; solo confirma el conteo del modelo en el registro.
    for b, a in zip(before, after):
        if b["original_name"] == "animal.mp4":
            assert a["conteo"]["individuos_revisado"] == b["conteo"]["individuos_modelo"]
            a["conteo"].pop("individuos_revisado"); a["conteo"].pop("revisor")
    assert after == before
    item = _items(svc, processed)["animal.mp4"]
    assert item["status"] == "aprobado" and item["reviewer"] == "Ana"
    row = _log(processed)[-1]
    assert row["decision"] == "aprobado" and row["clasificacion_final"] == "con_animales" and row["comentario"] == "ok"


def test_move_to_without_animals_removes_from_stage2(processed):
    svc = ReviewService(load_settings())
    item = _items(svc, processed)["animal.mp4"]
    roi_name = item["roi"].split("/")[-1]
    svc.decide(processed, item["id"], "mover", "Ana", "era una hoja")

    cam = processed / "OTMIN001"
    assert (cam / "no_animals_videos" / "animal.mp4").exists()
    assert not any(r["original_name"] == "animal.mp4" for r in _json(processed))
    assert (cam / "ROI_descartados" / roi_name).exists()
    assert not (cam / "ROI_animal_images" / roi_name).exists()
    row = _log(processed)[-1]
    assert (row["decision"], row["clasificacion_modelo"], row["clasificacion_final"]) == \
        ("corregido", "con_animales", "sin_animales")


def test_move_to_with_animals_creates_roi_for_stage2(processed):
    svc = ReviewService(load_settings())
    item = _items(svc, processed)["vacio.mp4"]
    svc.decide(processed, item["id"], "mover", "Luis", video_second=1.0)

    cam = processed / "OTMIN001"
    assert (cam / "detected_videos" / "vacio.mp4").exists()
    rec = next(r for r in _json(processed) if r["original_name"] == "vacio.mp4")
    roi = rec["roi_detection"]
    assert roi["origen"] == "revision_humana" and roi["revisor"] == "Luis"
    assert roi["frame_number"] == 10  # 1 s a 10 fps
    assert (cam / "ROI_animal_images").joinpath(roi["roi_filepath"].split("/")[-1].split("\\")[-1]).exists()
    assert _items(svc, processed)["vacio.mp4"]["status"] == "corregido"


def test_correction_can_be_reverted_and_history_kept(processed):
    svc = ReviewService(load_settings())
    svc.decide(processed, _items(svc, processed)["animal.mp4"]["id"], "mover", "Ana")
    svc.decide(processed, _items(svc, processed)["animal.mp4"]["id"], "mover", "Ana", "me equivoque")
    assert (processed / "OTMIN001" / "detected_videos" / "animal.mp4").exists()
    assert sum(r["original_name"] == "animal.mp4" for r in _json(processed)) == 1
    assert len(_log(processed)) == 2  # las dos decisiones quedan registradas


def test_requires_reviewer_and_stays_inside_folder(processed):
    svc = ReviewService(load_settings())
    item = _items(svc, processed)["animal.mp4"]
    with pytest.raises(ReviewError):
        svc.decide(processed, item["id"], "aprobar", "  ")
    with pytest.raises(ReviewError):
        svc.resolve(processed, "../../etc/passwd")


class SlowFakeDetector(FakeDetector):
    def detect(self, image_rgb, image_id="frame", threshold=None):
        import time
        time.sleep(0.03)  # simula un procesamiento largo para revisar en paralelo
        return super().detect(image_rgb, image_id)


def test_review_while_processing_keeps_corrections(data_folder):  # noqa: F811
    """Una correccion hecha mientras la Etapa 1 sigue escribiendo el JSON no se pierde."""
    import time
    settings = load_settings()
    cams = [c for c in FolderManager(settings).scan(data_folder) if c.pending_videos or c.pending_images]
    runner = Stage1Runner(settings, SlowFakeDetector(), JobState("t", str(data_folder)), threading.Event())
    worker = threading.Thread(target=runner.run, args=(data_folder, cams))
    worker.start()

    svc = ReviewService(load_settings())
    detected = data_folder / "OTMIN001" / "detected_videos" / "animal.mp4"
    deadline = time.time() + 20
    while not detected.exists() and time.time() < deadline:
        time.sleep(0.02)
    assert worker.is_alive(), "la prueba necesita que la Etapa 1 siga corriendo"
    item = _items(svc, data_folder)["animal.mp4"]
    svc.decide(data_folder, item["id"], "mover", "Ana", "revisado en paralelo")
    worker.join(timeout=30)

    names = [r["original_name"] for r in _json(data_folder)]
    assert "animal.mp4" not in names          # la correccion sobrevivio a las escrituras posteriores
    assert "foto.jpg" in names                # y la Etapa 1 siguio agregando registros
    assert (data_folder / "OTMIN001" / "no_animals_videos" / "animal.mp4").exists()


def _jpeg_b64(img):
    import base64
    import cv2
    ok, buf = cv2.imencode(".jpg", img)
    return base64.b64encode(buf.tobytes()).decode()


def test_manual_crop_from_browser_is_saved_as_roi(processed):
    """Pasar a con animales con un recuadro dibujado: se guarda el recorte exacto y su recuadro para la Etapa 2."""
    import cv2
    import numpy as np
    svc = ReviewService(load_settings())
    item = _items(svc, processed)["vacio.mp4"]
    crop = np.full((48, 64, 3), 200, np.uint8)
    svc.decide(processed, item["id"], "mover", "Luis", video_second=2.0,
               bbox=[0.25, 0.25, 0.4, 0.3], crop_jpeg=_jpeg_b64(crop))

    roi = next(r for r in _json(processed) if r["original_name"] == "vacio.mp4")["roi_detection"]
    assert roi["megadetector_bbox"] == [0.25, 0.25, 0.4, 0.3]
    assert roi["recorte"] == "seleccion_manual" and roi["frame_number"] == 20
    saved = cv2.imdecode(np.fromfile(roi["roi_filepath"], np.uint8), cv2.IMREAD_COLOR)
    assert saved.shape[:2] == (48, 64)  # exactamente el recorte que vio la persona
    assert _log(processed)[-1]["recuadro_roi"] == "0.2500,0.2500,0.4000,0.3000"


def test_bbox_without_browser_crop_is_cropped_by_server(processed):
    import cv2
    import numpy as np
    svc = ReviewService(load_settings())
    item = _items(svc, processed)["vacio.mp4"]
    svc.decide(processed, item["id"], "mover", "Luis", video_second=1.0, bbox=[0.5, 0.5, 0.25, 0.5])
    roi = next(r for r in _json(processed) if r["original_name"] == "vacio.mp4")["roi_detection"]
    saved = cv2.imdecode(np.fromfile(roi["roi_filepath"], np.uint8), cv2.IMREAD_COLOR)
    assert saved.shape[:2] == (80, 40)  # video de 160x160


def test_invalid_bbox_or_crop_is_rejected_without_moving(processed):
    svc = ReviewService(load_settings())
    item = _items(svc, processed)["vacio.mp4"]
    for kwargs in ({"bbox": [0.9, 0.9, 0.5, 0.5]}, {"bbox": [0.1, 0.1, 0.001, 0.2]}, {"crop_jpeg": "no-es-imagen"}):
        with pytest.raises(ReviewError):
            svc.decide(processed, item["id"], "mover", "Luis", **kwargs)
    assert (processed / "OTMIN001" / "no_animals_videos" / "vacio.mp4").exists()
    assert not (processed / "revision_humana.csv").exists()


def test_old_trace_file_is_migrated_without_losing_rows(processed):
    old_cols = ["fecha_hora", "revisor", "camara", "archivo", "tipo", "clasificacion_modelo", "decision",
                "clasificacion_final", "ruta_anterior", "ruta_nueva", "recorte_roi", "segundo_video", "comentario"]
    with open(processed / "revision_humana.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(old_cols)
        w.writerow(["2026-11-23 10:00:00", "Ana", "OTMIN001", "x.mp4", "video", "con_animales", "aprobado",
                    "con_animales", "a", "a", "", "", "fila vieja"])
    svc = ReviewService(load_settings())
    svc.decide(processed, _items(svc, processed)["animal.mp4"]["id"], "aprobar", "Ana")
    rows = _log(processed)
    assert len(rows) == 2 and rows[0]["comentario"] == "fila vieja" and "recuadro_roi" in rows[1]


def test_approve_many_only_touches_pending(processed):
    svc = ReviewService(load_settings())
    items = _items(svc, processed)
    svc.decide(processed, items["vacio.mp4"]["id"], "mover", "Ana")       # ya corregido: no se pisa
    items = _items(svc, processed)
    res = svc.approve_many(processed, [i["id"] for i in items.values()], "Luis")
    assert res == {"approved": 3, "skipped": 1}
    items = _items(svc, processed)
    assert items["vacio.mp4"]["status"] == "corregido"
    assert all(i["status"] == "aprobado" for n, i in items.items() if n != "vacio.mp4")
    rows = _log(processed)
    assert len(rows) == 4 and rows[-1]["comentario"] == "aprobacion en bloque"


def test_reopen_returns_to_pending_and_keeps_history(processed):
    svc = ReviewService(load_settings())
    item = _items(svc, processed)["animal.mp4"]
    svc.decide(processed, item["id"], "aprobar", "Ana")
    svc.decide(processed, item["id"], "reabrir", "Ana", "lo vuelvo a mirar")
    item = _items(svc, processed)["animal.mp4"]
    assert item["status"] == "pendiente" and item["last_decision"] == "reabierto"
    assert (processed / "OTMIN001" / "detected_videos" / "animal.mp4").exists()
    assert [r["decision"] for r in _log(processed)] == ["aprobado", "reabierto"]


# ------------------------------------------------------------------ deshacer
def test_undo_with_to_without_restores_everything(processed):
    """Deshacer "con -> sin animales": archivo, recorte y registro de la Etapa 2 vuelven exactamente."""
    svc = ReviewService(load_settings())
    original = next(r for r in _json(processed) if r["original_name"] == "animal.mp4")
    svc.decide(processed, _items(svc, processed)["animal.mp4"]["id"], "mover", "Ana")
    assert not any(r["original_name"] == "animal.mp4" for r in _json(processed))

    res = svc.undo(processed, "Ana")
    assert res["undone"] == 1 and res["id"].endswith("detected_videos/animal.mp4")
    cam = processed / "OTMIN001"
    assert (cam / "detected_videos" / "animal.mp4").exists()
    restored = next(r for r in _json(processed) if r["original_name"] == "animal.mp4")
    assert restored == original                                   # registro identico al original
    assert Path(restored["roi_detection"]["roi_filepath"]).exists()
    assert not any((cam / "ROI_descartados").glob("*"))           # ni recorte ni copia quedan sueltos
    assert _items(svc, processed)["animal.mp4"]["status"] == "pendiente"
    assert _log(processed)[-1]["decision"] == "deshecho" and _log(processed)[-1]["deshace"] == "1"


def test_undo_without_to_with_removes_added_crop(processed):
    svc = ReviewService(load_settings())
    svc.decide(processed, _items(svc, processed)["vacio.mp4"]["id"], "mover", "Luis", video_second=1.0,
               bbox=[0.1, 0.1, 0.5, 0.5])
    crop = Path(next(r for r in _json(processed) if r["original_name"] == "vacio.mp4")["roi_detection"]["roi_filepath"])
    svc.undo(processed, "Luis")
    cam = processed / "OTMIN001"
    assert (cam / "no_animals_videos" / "vacio.mp4").exists()
    assert not any(r["original_name"] == "vacio.mp4" for r in _json(processed))
    assert not crop.exists() and (cam / "ROI_descartados" / crop.name).exists()


def test_undo_is_a_stack_and_only_touches_own_decisions(processed):
    svc = ReviewService(load_settings())
    svc.decide(processed, _items(svc, processed)["animal.mp4"]["id"], "aprobar", "Ana")
    svc.decide(processed, _items(svc, processed)["foto.jpg"]["id"], "aprobar", "Ana")
    svc.decide(processed, _items(svc, processed)["vacio.mp4"]["id"], "aprobar", "Luis")
    assert svc.undo_info(processed, "Ana")["label"] == "foto.jpg aprobado"
    svc.undo(processed, "Ana")
    assert svc.undo_info(processed, "Ana")["label"] == "animal.mp4 aprobado"
    svc.undo(processed, "Ana")
    with pytest.raises(ReviewError):
        svc.undo(processed, "Ana")                                # ya no le quedan decisiones
    items = _items(svc, processed)
    assert items["animal.mp4"]["status"] == items["foto.jpg"]["status"] == "pendiente"
    assert items["vacio.mp4"]["status"] == "aprobado"            # la de Luis no se toco


def test_undo_bulk_approval_as_one_step(processed):
    svc = ReviewService(load_settings())
    svc.approve_many(processed, [i["id"] for i in _items(svc, processed).values()], "Ana")
    assert svc.undo_info(processed, "Ana")["count"] == 4
    assert svc.undo(processed, "Ana")["undone"] == 4
    assert all(i["status"] == "pendiente" for i in _items(svc, processed).values())


def test_undo_blocked_if_someone_decided_later_on_same_file(processed):
    svc = ReviewService(load_settings())
    svc.decide(processed, _items(svc, processed)["animal.mp4"]["id"], "aprobar", "Ana")
    svc.decide(processed, _items(svc, processed)["animal.mp4"]["id"], "mover", "Luis")
    with pytest.raises(ReviewError):
        svc.undo(processed, "Ana")
    assert (processed / "OTMIN001" / "no_animals_videos" / "animal.mp4").exists()


def test_missing_individuals_can_be_added_and_removed(processed):
    """Conteo de menos: la persona señala el individuo que el modelo no vio (a2) y tiene su recorte."""
    import base64
    import cv2
    import numpy as np
    from craix.review.species_review import SpeciesReview
    svc = ReviewService(load_settings())
    item = _items(svc, processed)["animal.mp4"]
    n0 = len(item["animals"])
    ok, jpg = cv2.imencode(".jpg", np.full((40, 30, 3), 120, np.uint8))
    crop = {"bbox": [0.1, 0.2, 0.2, 0.3], "crop_jpeg": base64.b64encode(jpg.tobytes()).decode()}
    with pytest.raises(ReviewError):
        svc.add_animals(processed, item["id"], "", [crop])
    with pytest.raises(ReviewError):
        svc.add_animals(processed, _items(svc, processed)["vacio.mp4"]["id"], "Ana", [crop])
    res = svc.add_animals(processed, item["id"], "Ana", [crop], video_second=1.0, count=n0 + 1)
    assert res["added"] == [n0 + 1] and res["count"] == n0 + 1
    rec = next(r for r in _json(processed) if r["original_name"] == "animal.mp4")
    new = rec["animales"][-1]
    assert new["origen"] == "revision_humana" and new["motivo"] == "individuo_no_detectado"
    assert new["frame_number"] == 11 and new["megadetector_bbox"] == [0.1, 0.2, 0.2, 0.3]   # 1 s a 10 fps, cuadro desde 1
    assert Path(new["roi_filepath"]).exists()
    after = _items(svc, processed)["animal.mp4"]
    assert len(after["animals"]) == n0 + 1 and after["count_final"] == n0 + 1
    assert after["status"] == "pendiente"           # señalar no aprueba el archivo
    # la ✕ lo quita como cualquier individuo de más
    roi_id = next(a["roi"] for a in after["animals"] if a["id"] == n0 + 1)
    SpeciesReview(load_settings(), None).remove_animal(processed, roi_id, "Ana", "me equivoqué")
    assert len(_items(svc, processed)["animal.mp4"]["animals"]) == n0

"""Etapa 3: taxonomia/geocerca, corrida con un clasificador falso y verificacion humana de la especie."""

import csv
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
from craix.pipeline.stage3 import SpeciesEngine, Stage3Runner
from craix.pipeline.state import JobState
from craix.review.service import ReviewService
from craix.review.species_review import SpeciesReview
from craix.species.taxonomy import Taxonomy, combine, uuid_of
from craix.storage.folders import FolderManager

PECARI = "5acf63fb;mammalia;cetartiodactyla;tayassuidae;pecari;tajacu;Pecarí de Collar"
TATABRO = "575008c3;mammalia;cetartiodactyla;tayassuidae;tayassu;pecari;Pecarí de Labios Blancos"
JABALI = "d372cda5;mammalia;cetartiodactyla;suidae;sus;scrofa;jabalí"
CIERVO = "c1e8;mammalia;cetartiodactyla;cervidae;cervus;elaphus;Ciervo Rojo"
FAM_PEC = "988b;mammalia;cetartiodactyla;tayassuidae;;;familia Pecarí"
FAM_CERV = "a1b2;mammalia;cetartiodactyla;cervidae;;;familia Cervidae"
ORDEN = "c3d4;mammalia;cetartiodactyla;;;;orden Cetartiodactyla"
CLASE = "e5f6;mammalia;;;;;mamífero"
ANIMAL = "1f689929-883d-4dae-958c-3d57ab5b6c16;;;;;;animal"
BLANK = "f1856211-cfb7-4a5b-9158-c0f72fd09ee6;;;;;;en blanco"


@pytest.fixture()
def model_dir(tmp_path):
    d = tmp_path / "speciesnet"
    d.mkdir()
    labels = [PECARI, TATABRO, JABALI, CIERVO, BLANK]
    (d / "labels.txt").write_text("\n".join(labels) + "\n\n", encoding="utf-8")
    (d / "taxonomy.txt").write_text("\n".join(labels[:4] + [FAM_PEC, FAM_CERV, ORDEN, CLASE, ANIMAL, BLANK]),
                                    encoding="utf-8")
    geofence = {"mammalia;cetartiodactyla;cervidae;cervus;elaphus": {"allow": {"ESP": [], "FRA": []}},
                "mammalia;cetartiodactyla;tayassuidae;pecari;tajacu": {"allow": {"COL": [], "BRA": []}}}
    (d / "geofence.json").write_text(json.dumps(geofence), encoding="utf-8")
    (d / "info.json").write_text(json.dumps({"version": "4.0.1a", "type": "always_crop", "classifier": "x.pt",
                                             "classifier_labels": "labels.txt", "taxonomy": "taxonomy.txt",
                                             "geofence": "geofence.json"}), encoding="utf-8")
    return d


def test_combine_threshold_rollup_and_geofence(model_dir):
    tax = Taxonomy(model_dir)
    # la especie supera el umbral
    assert combine(tax, [PECARI, JABALI], [0.9, 0.05], "COL", 0.65)[0] == PECARI
    # duda entre dos pecaries: ninguno pasa el umbral, la familia si
    lbl, score, src = combine(tax, [PECARI, TATABRO, JABALI], [0.5, 0.3, 0.1], "COL", 0.65)
    assert lbl == FAM_PEC and src == "agrupado_a_familia" and score == pytest.approx(0.8)
    # mas exigente: sube a orden
    assert combine(tax, [PECARI, TATABRO, JABALI], [0.5, 0.3, 0.1], "COL", 0.85)[0] == ORDEN
    # geocerca: un ciervo europeo en Colombia no se acepta como especie
    lbl, _, src = combine(tax, [CIERVO, BLANK], [0.9, 0.05], "COL", 0.65)
    assert lbl == FAM_CERV and src.startswith("geocerca")
    # en Espana si
    assert combine(tax, [CIERVO, BLANK], [0.9, 0.05], "ESP", 0.65)[0] == CIERVO
    # el modelo ve "en blanco": queda como animal sin identificar (una persona ya confirmo que hay animal)
    assert combine(tax, [BLANK, PECARI], [0.9, 0.05], "COL", 0.65)[2] == "sin_identificar"


def test_search_accents_and_country(model_dir):
    tax = Taxonomy(model_dir)
    assert tax.search("pecari", "COL")[0]["nombre_cientifico"] == "Pecari tajacu"
    assert tax.search("PECARI", "COL")[0]["etiqueta"] == PECARI
    res = tax.search("ciervo", "COL")
    assert res and res[0]["en_pais"] is False
    assert tax.search("x", "COL") == []


# ------------------------------------------------------------------ flujo completo con clasificador falso
class HerdDetector:
    device_name = "CPU (fake)"
    threshold = 0.5

    def detect(self, image_rgb, image_id="frame", threshold=None):
        arr = np.asarray(image_rgb)
        dets = []
        for x0, rel in ((20, 0.1), (100, 0.6)):
            if arr[60:80, x0:x0 + 20].mean() > 200:
                dets.append({"category": "1", "conf": 0.9, "bbox": [rel, 0.35, 0.15, 0.15]})
        return FrameResult(detections=dets)


class FakeClassifier:
    device_name = "CPU (fake)"
    threshold = 0.5
    calls = 0

    def predict(self, arrays):
        FakeClassifier.calls += len(arrays)
        return [([PECARI, TATABRO, JABALI, CIERVO, BLANK], [0.5, 0.3, 0.1, 0.05, 0.05]) for _ in arrays]


@pytest.fixture()
def project(tmp_path, model_dir):
    cam = tmp_path / "data" / "OTMIN020"
    cam.mkdir(parents=True)
    img = np.zeros((160, 160, 3), np.uint8)
    img[55:85, 15:45] = 255
    img[55:85, 95:125] = 255
    cv2.imwrite(str(cam / "foto.jpg"), img)
    settings = load_settings()
    settings.raw["species"]["model_dir"] = str(model_dir)
    data = tmp_path / "data"
    cams = [c for c in FolderManager(settings).scan(data) if c.pending_images]
    Stage1Runner(settings, HerdDetector(), JobState(job_id="t", data_folder=str(data)),
                 threading.Event(), show_preview=False).run(data, cams)
    engine = SpeciesEngine(settings)
    engine._classifier = FakeClassifier()
    return settings, engine, data


def _wait(runner):
    for _ in range(1200):
        if not runner.is_running():
            return
        time.sleep(0.05)


def test_stage3_requires_complete_review_and_reapplies_without_model(project):
    settings, engine, data = project
    runner = Stage3Runner(settings, engine)
    cam = runner.cameras_status(data)[0]
    assert cam["pendientes_revision"] == 1 and not cam["lista"]
    with pytest.raises(ValueError):
        runner.start(data, [], "COL", 0.65)

    rv = ReviewService(settings)
    for it in rv.list_items(data)["items"]:
        rv.decide(data, it["id"], "aprobar", "Ana")
    assert runner.cameras_status(data)[0]["lista"]

    FakeClassifier.calls = 0
    runner.start(data, [], "COL", 0.65)
    _wait(runner)
    assert runner.current.status == "terminado" and FakeClassifier.calls == 2   # un recorte por animal

    items = SpeciesReview(settings, engine).list_items(data)["items"]
    assert len(items) == 2
    assert items[0]["prediction"]["etiqueta"] == FAM_PEC and items[0]["level"] == "familia"
    assert [t["nombre_comun"] for t in items[0]["top5"]][:2] == ["Pecarí de Collar", "Pecarí de Labios Blancos"]

    # otro umbral: se recalcula sin volver a correr el modelo
    runner.apply(data, None, "COL", 0.45)
    assert FakeClassifier.calls == 2
    assert SpeciesReview(settings, engine).list_items(data)["items"][0]["prediction"]["etiqueta"] == PECARI

    # una camara ya identificada no se vuelve a correr (no se reclasifica ni se tocan sus decisiones)
    with pytest.raises(ValueError, match="ya están identificadas"):
        runner.start(data, [], "COL", 0.65)
    assert FakeClassifier.calls == 2


def test_the_method_does_not_depend_on_the_computer_and_can_be_repeated(project):
    """Con o sin tarjeta grafica se miran los mismos momentos. Al cambiar el metodo solo se repite lo que nadie verifico."""
    settings, engine, data = project
    rv = ReviewService(settings)
    for it in rv.list_items(data)["items"]:
        rv.decide(data, it["id"], "aprobar", "Ana")
    runner, seen = Stage3Runner(settings, engine), []
    for device in ("cuda", "cpu"):
        class Clf:
            device_name = device

            @staticmethod
            def predict_views(groups, batch=16):
                return [], None
        Clf.device = device
        import craix.pipeline.stage3 as s3
        old = s3.vistas.crops
        s3.vistas.crops = lambda media, video, animals, n: seen.append(n) or {}
        try:
            job = s3.Stage3Job(data, ["CAM"], "COL", 0.5, runner.views)
            job.animals[s3.norm("x")] = ({"video_filepath": "v.mp4"}, {})
            runner._classify(Clf, job, [("x", None)])
        finally:
            s3.vistas.crops = old
    assert seen == [5, 5]

    runner.start(data, [], "COL", 0.5)
    _wait(runner)
    first = SpeciesReview(settings, engine).list_items(data)["items"][0]
    SpeciesReview(settings, engine).decide(data, first["id"], "aceptar", "Ana")
    assert runner.cameras_status(data)[0]["otro_metodo"] == 0
    engine.cfg["vistas_por_animal"] = 2
    assert runner.cameras_status(data)[0]["otro_metodo"] == 0                               # en una foto solo hay un momento
    from craix.storage import detections_json
    detections_json.update(data / settings.output["detections_json"], lambda rows: [r.update(media_type="video") for r in rows] and None)
    pending = runner.cameras_status(data)[0]["otro_metodo"]
    assert pending == 1                                    # el otro ya lo verifico una persona
    with pytest.raises(ValueError, match="ya están identificadas"):
        runner.start(data, [], "COL", 0.5)
    runner.start(data, [], "COL", 0.5, redo=True)
    _wait(runner)
    assert runner.current.status == "terminado" and runner.current.total == 1 and runner.cameras_status(data)[0]["otro_metodo"] == 0
    after = next(i for i in SpeciesReview(settings, engine).list_items(data)["items"] if i["id"] == first["id"])
    assert after["reviewer"] == "Ana" and after["final"] and after["prediction"]


def test_species_review_accept_correct_reopen_and_export(project):
    settings, engine, data = project
    rv = ReviewService(settings)
    for it in rv.list_items(data)["items"]:
        rv.decide(data, it["id"], "aprobar", "Ana")
    runner = Stage3Runner(settings, engine)
    runner.start(data, [], "COL", 0.65)
    _wait(runner)
    sr = SpeciesReview(settings, engine)
    a1, a2 = sr.list_items(data)["items"]

    sr.decide(data, a1["id"], "aceptar", "Ana")
    sr.decide(data, a2["id"], "corregir", "Ana", label=PECARI, origin="top5", comment="se ve el collar")
    items = {i["id"]: i for i in sr.list_items(data)["items"]}
    assert items[a1["id"]]["status"] == "aceptado" and items[a1["id"]]["final"]["etiqueta"] == FAM_PEC
    assert items[a2["id"]]["status"] == "corregido" and items[a2["id"]]["final"]["especie"] == "tajacu"

    rec = json.loads((data / "video_detections.json").read_text(encoding="utf-8"))[0]
    assert rec["animales"][1]["identificacion"]["revision"]["revisor"] == "Ana"

    sr.decide(data, a2["id"], "reabrir", "Ana")
    assert {i["id"]: i for i in sr.list_items(data)["items"]}[a2["id"]]["status"] == "pendiente"

    with open(data / "revision_especies.csv", encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh, delimiter=";"))
    assert [r["decision"] for r in rows] == ["aceptado", "corregido", "reabierto"]

    out = sr.export_csv(data)
    with open(out, encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh, delimiter=";"))
    assert len(rows) == 2 and rows[0]["video"] == "foto.jpg" and rows[0]["individuos_video"] == "2"
    assert rows[0]["familia"] == "tayassuidae" and rows[0]["estado"] == "aceptado"
    assert rows[0]["top1"] == "Pecarí de Collar" and rows[0]["p1"] == "0.5"

    with pytest.raises(Exception):
        sr.decide(data, a1["id"], "corregir", "Ana", label="no-existe")


def test_custom_species_dictionary(model_dir, tmp_path):
    from craix.species.taxonomy import (CustomSpeciesError, add_custom_species, delete_custom_species,
                                         load_custom_species)
    path = tmp_path / "config" / "especies_agregadas.csv"
    tax = Taxonomy(model_dir)
    load_custom_species(tax, path)
    t = add_custom_species(tax, {"clase": "Aves", "orden": "galliformes", "familia": "cracidae", "genero": "crax",
                                 "especie": "alberti", "nombre_comun": "Paujil colombiano"}, "Ana", "endémica")
    assert t.origen == "agregada" and t.nombre_cientifico == "Crax alberti" and t.uuid.startswith("craix-")
    hit = tax.search("paujil", "COL")[0]
    assert hit["origen"] == "agregada" and hit["en_pais"] is True
    assert tax.dictionary(origin="agregada")["items"][0]["agregada_por"] == "Ana"
    assert "crax" in tax.ranks()["generos"]

    with pytest.raises(CustomSpeciesError):          # repetida
        add_custom_species(tax, {"clase": "aves", "orden": "galliformes", "familia": "cracidae", "genero": "crax",
                                 "especie": "alberti", "nombre_comun": "otra"}, "Ana")
    with pytest.raises(CustomSpeciesError):          # ya viene en SpeciesNet
        add_custom_species(tax, {"clase": "mammalia", "orden": "cetartiodactyla", "familia": "tayassuidae",
                                 "genero": "pecari", "especie": "tajacu", "nombre_comun": "saino"}, "Ana")
    with pytest.raises(CustomSpeciesError):          # niveles saltados
        add_custom_species(tax, {"clase": "aves", "genero": "crax", "nombre_comun": "x"}, "Ana")
    with pytest.raises(CustomSpeciesError):          # las de SpeciesNet no se borran
        delete_custom_species(tax, "5acf63fb")

    # persiste y se distingue al volver a cargar
    tax2 = Taxonomy(model_dir)
    assert load_custom_species(tax2, path) == 1
    assert tax2.taxon(t.uuid).origen == "agregada"
    with open(path, encoding="utf-8-sig") as fh:
        row = next(csv.DictReader(fh, delimiter=";"))
    assert row["agregada_por"] == "Ana" and row["nota"] == "endémica"

    delete_custom_species(tax2, t.uuid)
    assert tax2.search("paujil", "COL") == []
    assert load_custom_species(Taxonomy(model_dir), path) == 0


def test_summary_groups_animals_by_file_with_species(project):
    settings, engine, data = project
    rv = ReviewService(settings)
    for it in rv.list_items(data)["items"]:
        rv.decide(data, it["id"], "aprobar", "Ana")
    runner = Stage3Runner(settings, engine)
    runner.start(data, [], "COL", 0.65)
    _wait(runner)
    sr = SpeciesReview(settings, engine)
    a1, a2 = sr.list_items(data)["items"]
    sr.decide(data, a2["id"], "corregir", "Ana", label=PECARI)

    out = sr.summary(data)
    assert out["summary"] == {"files": 1, "verified_files": 0, "animals": 2, "cameras": 1}
    f = out["files"][0]
    assert f["kind"] == "image" and f["count"] == 2 and not f["verified"]
    assert [a["status"] for a in f["animals"]] == ["pendiente", "corregido"]
    assert f["animals"][1]["species"]["etiqueta"] == PECARI and f["animals"][0]["bbox"]
    assert {e["species"]["etiqueta"]: e["individuals"] for e in out["species"]} == {FAM_PEC: 1, PECARI: 1}

    sr.decide(data, a1["id"], "aceptar", "Ana")
    assert sr.summary(data)["files"][0]["verified"]


def test_decide_file_applies_species_to_every_individual(project):
    settings, engine, data = project
    rv = ReviewService(settings)
    for it in rv.list_items(data)["items"]:
        rv.decide(data, it["id"], "aprobar", "Ana")
    runner = Stage3Runner(settings, engine)
    runner.start(data, [], "COL", 0.65)
    _wait(runner)
    sr = SpeciesReview(settings, engine)
    a1, a2 = sr.list_items(data)["items"]
    r = sr.decide_file(data, a1["id"], "corregir", "Ana", label=PECARI, origin="top5")
    assert r["applied"] == 2 and r["kept"] == 0
    items = {i["id"]: i for i in sr.list_items(data)["items"]}
    assert all(i["final"]["etiqueta"] == PECARI and i["status"] == "corregido" for i in items.values())

    # un individuo ya verificado con otra especie se respeta
    sr.decide(data, a2["id"], "corregir", "Ana", label=JABALI)
    r = sr.decide_file(data, a1["id"], "corregir", "Ana", label=TATABRO)
    assert r["applied"] == 1 and r["kept"] == 1
    items = {i["id"]: i for i in sr.list_items(data)["items"]}
    assert items[a2["id"]]["final"]["etiqueta"] == JABALI


def test_accept_all_includes_unidentified_and_every_individual(project):
    settings, engine, data = project
    rv = ReviewService(settings)
    for it in rv.list_items(data)["items"]:
        rv.decide(data, it["id"], "aprobar", "Ana")
    runner = Stage3Runner(settings, engine)
    runner.start(data, [], "COL", 0.99)            # umbral altisimo: queda algun «sin identificar»
    _wait(runner)
    sr = SpeciesReview(settings, engine)
    items = sr.list_items(data)["items"]
    r = sr.approve_many(data, [i["id"] for i in items], "Ana")
    assert r["approved"] == len(items) and r["skipped"] == 0
    assert all(i["status"] != "pendiente" for i in sr.list_items(data)["items"])


def test_items_carry_box_for_overlay(project):
    """Cada recorte trae su recuadro (y trayectoria si es video) para señalarlo sobre el archivo completo."""
    settings, engine, data = project
    rv = ReviewService(settings)
    for it in rv.list_items(data)["items"]:
        rv.decide(data, it["id"], "aprobar", "Ana")
    runner = Stage3Runner(settings, engine)
    runner.start(data, [], "COL", 0.65)
    _wait(runner)
    items = SpeciesReview(settings, engine).list_items(data)["items"]
    assert len(items) == 2
    for it in items:
        assert len(it["bbox"]) == 4 and "trajectory" in it and "detailed" in it and it["video_id"]


def test_finished_stages_stay_unlocked(project):
    """Si se procesa algo nuevo (o se reabre la revision), Identificar especies y Resumen no se bloquean."""
    from fastapi.testclient import TestClient

    from craix.api.server import create_app

    settings, engine, data = project
    rv = ReviewService(settings)
    items = rv.list_items(data)["items"]
    for it in items:
        rv.decide(data, it["id"], "aprobar", "Ana")
    runner = Stage3Runner(settings, engine)
    runner.start(data, [], "COL", 0.65)
    _wait(runner)
    sr = SpeciesReview(settings, engine)
    sr.decide(data, sr.list_items(data)["items"][0]["id"], "aceptar", "Ana")

    client = TestClient(create_app(settings))
    st = client.post("/api/progress", json={"data_folder": str(data)}).json()
    assert st["species"]["unlocked"] and st["summary"]["unlocked"]
    assert st["process"]["processed"] == 1 and st["review"]["total"] == 1

    assert st["process"]["done"] and st["review"]["done"]
    # una camara nueva sin procesar: las pestañas ya no comunican «lote completo»
    other = data / "OTMIN099"
    other.mkdir()
    cv2.imwrite(str(other / "nueva.jpg"), np.zeros((40, 40, 3), np.uint8))
    st = client.post("/api/progress", json={"data_folder": str(data)}).json()
    assert not st["process"]["done"] and st["process"]["pending"] == 1 and not st["review"]["done"]
    assert st["review"]["tanda_terminada"] and st["species"]["unlocked"]
    (other / "nueva.jpg").unlink()
    other.rmdir()

    rv.decide(data, items[0]["id"], "reabrir", "Ana")          # la revision vuelve a tener pendientes
    st = client.post("/api/progress", json={"data_folder": str(data)}).json()
    assert not st["review"]["done"]
    assert st["species"]["unlocked"] and st["summary"]["unlocked"]


def test_impact_counts_what_the_machine_got_right(project):
    """Impacto de la IA: aprobados vs corregidos en deteccion, conteo y especie."""
    from craix.review import impact

    settings, engine, data = project
    rv = ReviewService(settings)
    items = rv.list_items(data)["items"]
    for it in items:
        rv.decide(data, it["id"], "aprobar", "Ana")
    runner = Stage3Runner(settings, engine)
    runner.start(data, [], "COL", 0.65)
    _wait(runner)
    sr = SpeciesReview(settings, engine)
    a1, a2 = sr.list_items(data)["items"]
    sr.decide(data, a1["id"], "aceptar", "Ana")
    sr.decide(data, a2["id"], "corregir", "Ana", label=PECARI)

    out = impact.compute(rv, sr, data)
    assert out["detection"]["ok"] == len(items) and out["detection"]["ok_pct"] == 100.0
    assert out["species"]["accepted"] == 1 and out["species"]["corrected"] == 1 and out["species"]["ok_pct"] == 50.0
    assert out["species"]["refined"] + out["species"]["unidentified"] + out["species"]["wrong"] == 1
    assert out["overall"]["decisions"] >= 3 and 0 < out["overall"]["ok_pct"] < 100

    # individuos: precision (detectados que eran reales) y exhaustividad (reales que detecto)
    iv = out["individuals"]
    assert iv["detected"] == 2 and iv["correct"] == 2 and iv["precision"] == 100.0 and iv["recall"] == 100.0
    sr.remove_animal(data, items[0]["animals"][1]["roi"], "Ana", "repetido")
    iv = impact.compute(rv, sr, data)["individuals"]
    assert iv["detected"] == 2 and iv["removed"] == 1 and iv["precision"] == 50.0 and iv["files_fixed"] == 1
    sr.restore_animal(data, items[0]["id"], 2, "Ana")

    tracks = rv.tracks(data, items[0]["id"])
    assert len(tracks["animals"]) == 2 and all(len(a["bbox"]) == 4 for a in tracks["animals"])


def test_same_lineage_means_refined():
    from craix.review.impact import _same_lineage

    orden = {"clase": "mammalia", "orden": "cetartiodactyla"}
    pecari = {"clase": "mammalia", "orden": "cetartiodactyla", "familia": "tayassuidae", "genero": "pecari", "especie": "tajacu"}
    ciervo = {"clase": "mammalia", "orden": "carnivora", "familia": "felidae"}
    assert _same_lineage(orden, pecari) and not _same_lineage(orden, ciervo) and not _same_lineage(pecari, pecari)


def test_decide_file_override_changes_already_verified(project):
    """Desde el Resumen, «Aplicar a los N individuos» tambien corrige los ya verificados con otra especie."""
    settings, engine, data = project
    rv = ReviewService(settings)
    for it in rv.list_items(data)["items"]:
        rv.decide(data, it["id"], "aprobar", "Ana")
    runner = Stage3Runner(settings, engine)
    runner.start(data, [], "COL", 0.65)
    _wait(runner)
    sr = SpeciesReview(settings, engine)
    a1, a2 = sr.list_items(data)["items"]
    sr.decide(data, a1["id"], "aceptar", "Ana")
    sr.decide(data, a2["id"], "corregir", "Ana", label=JABALI)
    r = sr.decide_file(data, a1["id"], "corregir", "Ana", label=PECARI, origin="resumen", override=True)
    assert r["applied"] == 2 and r["kept"] == 0
    assert all(i["final"]["etiqueta"] == PECARI for i in sr.list_items(data)["items"])


def test_identified_cameras_are_not_reprocessed_and_verified_are_kept(project):
    """Una camara ya identificada no se vuelve a procesar, y recalcular pais/umbral no toca lo verificado."""
    settings, engine, data = project
    rv = ReviewService(settings)
    for it in rv.list_items(data)["items"]:
        rv.decide(data, it["id"], "aprobar", "Ana")
    runner = Stage3Runner(settings, engine)
    runner.start(data, [], "COL", 0.65)
    _wait(runner)
    sr = SpeciesReview(settings, engine)
    a1, a2 = sr.list_items(data)["items"]
    sr.decide(data, a1["id"], "corregir", "Ana", label=PECARI)
    with pytest.raises(ValueError, match="ya están identificadas"):
        runner.start(data, [], "COL", 0.65)

    before = sr.list_items(data)["items"][0]
    runner.apply(data, None, "USA", 0.99)                 # otro pais y umbral
    after = {i["id"]: i for i in sr.list_items(data)["items"]}
    assert after[a1["id"]]["prediction"] == before["prediction"]          # el verificado conserva lo de entonces
    assert after[a1["id"]]["final"]["etiqueta"] == PECARI


def test_review_lists_removed_individuals_for_restoring(project):
    settings, engine, data = project
    rv = ReviewService(settings)
    item = rv.list_items(data)["items"][0]
    assert len(item["animals"]) == 2 and item["removed_animals"] == []
    sr = SpeciesReview(settings, engine)
    sr.remove_animal(data, item["animals"][1]["roi"], "Ana", "repetido (quitado en Revisar)")
    item = rv.list_items(data)["items"][0]
    assert len(item["animals"]) == 1 and item["removed_animals"][0]["id"] == 2 and item["removed_animals"][0]["by"] == "Ana"
    sr.restore_animal(data, item["id"], 2, "Ana")
    item = rv.list_items(data)["items"][0]
    assert len(item["animals"]) == 2 and item["removed_animals"] == []


def test_old_campaign_labels_are_read_with_the_current_taxonomy(model_dir):
    """Al actualizar SpeciesNet, las 5 clases ya guardadas (orden o UUID de la versión anterior) se leen con la vigente."""
    info = json.loads((model_dir / "info.json").read_text(encoding="utf-8"))
    info["uuid_anteriores"] = {"pecari-viejo": uuid_of(PECARI)}
    (model_dir / "info.json").write_text(json.dumps(info), encoding="utf-8")
    tax = Taxonomy(model_dir)
    viejo = "pecari-viejo;mammalia;cetartiodactylaX;tayassuidae;pecari;tajacu;Pecarí de Collar"
    assert tax.taxon(viejo).label == PECARI                  # UUID anterior -> etiqueta vigente
    lbl, _, src = combine(tax, [viejo, JABALI], [0.9, 0.05], "COL", 0.65)
    assert lbl == PECARI and src == "clasificador"           # la geocerca se evalúa con la etiqueta vigente

"""Memoria del lector local: que se guarda, que etiquetas valen y que SpeciesNet no cambia."""

from pathlib import Path

import cv2
import numpy as np
import pytest

from craix.lector import memoria
from craix.species.classifier import EMBEDDING, SpeciesClassifier
from craix.species.taxonomy import Taxonomy

from test_species import CIERVO, FAM_PEC, JABALI, PECARI, model_dir  # noqa: F401

RUN = "2026-12-29T10:00:00"


@pytest.fixture()
def camp(tmp_path, model_dir):  # noqa: F811
    """Dos camaras; el recorte b2 es una copia exacta de a1."""
    class Camp:
        folder, tax = tmp_path / "Campana", Taxonomy(model_dir)
        spots = {"A/v1_a1": ("A/v1.mov", "2026-01-01T10:00:00"), "A/v1_a2": ("A/v1.mov", "2026-01-01T10:00:00"),
                 "A/v2_a1": ("A/v2.mov", "2026-01-01T10:20:00"), "A/v3_a1": ("A/v3.mov", "2026-01-01T15:00:00"),
                 "B/v9_a1": ("B/v9.mov", "2026-01-01T10:00:00")}

        def path(self, k):
            cam, name = k.split("/")
            return self.folder / cam / "ROI_animal_images" / f"{name}.jpg"

        def records(self, labels, run=RUN, drop=()):
            out = {}
            for k, (video, when) in self.spots.items():
                if k in drop or video in drop:
                    continue
                cam, name = video.split("/")
                a = {"roi_filepath": str(self.path(k)), "timestamp": when,
                     "identificacion": {"modelo": {"etiqueta": PECARI, "pais": "COL", "top5": {"fecha": run}}}}
                if k in labels:
                    label, how = labels[k]
                    a["identificacion"]["revision"] = {"etiqueta": label, "decision": "aceptado" if label == PECARI else "corregido",
                                                       "origen": how, "revisor": "Ana", "fecha": "2026-12-29 11:00:00"}
                out.setdefault(video, {"video_filepath": str(self.folder / cam / "detected_videos" / name), "animales": []})["animales"].append(a)
            return list(out.values())

        def state(self):
            return {f"{r['camara']}/{Path(r['recorte']).stem}": r for r in memoria.classify(memoria.rows(), self.tax)}
    c = Camp()
    for i, k in enumerate(c.spots):
        c.path(k).parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(c.path(k)), np.full((20, 20, 3), 40 * i if k != "B/v9_a1" else 0, np.uint8))
    memoria.add_vectors(c.folder, [str(c.path(k)) for k in c.spots], np.arange(5 * 8, dtype="f4").reshape(5, 8), "4.0.3a")
    return c


def test_only_labels_confirmed_by_a_person_count(camp):
    memoria.sync(camp.folder, camp.records({}))
    assert not any(r["sirve"] or r["etiqueta"] for r in camp.state().values())               # la prediccion no es una etiqueta
    memoria.sync(camp.folder, camp.records({"A/v1_a1": (PECARI, "modelo"), "A/v1_a2": (JABALI, "busqueda"), "A/v2_a1": (FAM_PEC, "manual"),
                                            "A/v3_a1": (PECARI, "aceptacion_en_bloque")}))
    s = camp.state()
    assert s["A/v1_a1"]["origen"] == "aprobada" and s["A/v1_a2"]["origen"] == "corregida" and s["A/v1_a2"]["prediccion"] == PECARI
    assert [s[k]["duda"] for k in ("A/v1_a1", "A/v2_a1", "A/v3_a1")] == ["", "no_llega_a_especie", "aceptada_en_bloque"]
    assert [k for k, r in s.items() if r["sirve"]] == ["A/v1_a1", "A/v1_a2"]
    memoria.sync(camp.folder, camp.records({"A/v1_a1": (CIERVO, "manual")}))
    assert camp.state()["A/v1_a1"]["duda"] == "no_vive_en_el_pais"


def test_encounters_and_repeated_crops(camp):
    memoria.sync(camp.folder, camp.records({k: (PECARI, "modelo") for k in camp.spots}))
    s = camp.state()
    assert s["A/v1_a1"]["encuentro"] == s["A/v1_a2"]["encuentro"] == s["A/v2_a1"]["encuentro"] != s["A/v3_a1"]["encuentro"]
    assert sum(bool(s[k]["repetido_de"]) for k in ("A/v1_a1", "B/v9_a1")) == 1
    r = memoria.resumen(camp.tax)
    assert r["sirven"] == 4 and r["camaras_con_lo_mismo"] == [{"donde": ["Campana/A", "Campana/B"], "recortes": 1}]
    assert r["especies"][0]["encuentros"] == 2


def test_corrections_and_undo_update_the_label(camp):
    memoria.sync(camp.folder, camp.records({"A/v1_a1": (PECARI, "modelo"), "A/v1_a2": (PECARI, "modelo")}))
    memoria.sync(camp.folder, camp.records({"A/v1_a1": (JABALI, "busqueda")}))                # una corregida, la otra deshecha
    s = camp.state()
    assert s["A/v1_a1"]["etiqueta"] == JABALI and s["A/v1_a2"]["estado"] == "sin_etiqueta" and not s["A/v1_a2"]["etiqueta"]
    memoria.sync(camp.folder, camp.records({"A/v1_a2": (PECARI, "modelo")}, drop=("A/v1_a1",)))   # individuo quitado
    assert camp.state()["A/v1_a1"]["estado"] == "sin_etiqueta"


def test_restarting_a_campaign_keeps_what_was_learned(camp):
    memoria.sync(camp.folder, camp.records({"A/v1_a1": (JABALI, "busqueda"), "A/v2_a1": (PECARI, "modelo")}))
    for records in (camp.records({}, drop=("A/v1.mov",)), camp.records({}, run="2026-12-30T08:00:00")):       # a medias y ya clasificada otra vez
        memoria.sync(camp.folder, records)
        assert camp.state()["A/v1_a1"]["estado"] == "archivada" and camp.state()["A/v1_a1"]["etiqueta"] == JABALI
    (camp.folder / "A" / "no_animals_videos").mkdir()
    (camp.folder / "A" / "no_animals_videos" / "v1.mov").touch()                              # esta vez MegaDetector no lo vio
    memoria.sync(camp.folder, camp.records({}, run="2026-12-30T08:00:00", drop=("A/v1.mov",)))
    assert camp.state()["A/v1_a1"]["estado"] == "archivada"
    memoria.sync(camp.folder, camp.records({"A/v1_a1": (PECARI, "modelo")}, run="2026-12-30T08:00:00"))
    assert camp.state()["A/v1_a1"]["estado"] == "vigente" and camp.state()["A/v1_a1"]["etiqueta"] == PECARI
    memoria.sync(camp.folder, camp.records({}, run="2026-12-30T08:00:00", drop=("A/v1.mov",)))                  # la persona dijo «vacio»
    assert camp.state()["A/v1_a1"]["estado"] == "sin_etiqueta"


def test_another_crop_with_the_same_name_does_not_inherit_the_label(camp):
    memoria.sync(camp.folder, camp.records({"A/v1_a1": (PECARI, "modelo")}))
    cv2.imwrite(str(camp.path("A/v1_a1")), np.full((20, 20, 3), 222, np.uint8))
    memoria.add_vectors(camp.folder, [str(camp.path("A/v1_a1"))], np.ones((1, 8), "f4"), "4.0.3a")
    assert camp.state()["A/v1_a1"]["estado"] == "sin_etiqueta"
    assert (memoria.vector(camp.state()["A/v1_a1"]) == 1).all()


def test_reading_the_embedding_does_not_change_speciesnet():
    import torch

    class Net(torch.nn.Module):
        def __init__(self):
            super().__init__()
            self.body, self.head = torch.nn.ModuleDict(), torch.nn.Linear(6, 9)
            self._modules[EMBEDDING] = torch.nn.Flatten()
            self.passes = 0

        def forward(self, x):
            self.passes += 1
            return self.head(self._modules[EMBEDDING](x))

    clf = SpeciesClassifier.__new__(SpeciesClassifier)
    clf.torch, clf.device, clf.model, clf.labels = torch, "cpu", Net().eval(), list("abcdefghi")
    x = [np.random.default_rng(i).random((2, 3), "f4") for i in range(4)]
    with torch.no_grad():
        top = torch.softmax(clf.model(torch.from_numpy(np.stack(x))), -1).topk(5)
    clf.model.passes = 0
    results, vectors = clf.predict_full(x)
    assert clf.model.passes == 1 and vectors.shape == (4, 6) and np.allclose(vectors, np.stack(x).reshape(4, 6))
    assert results == clf.predict(x) == [([clf.labels[i] for i in ids], [round(float(v), 6) for v in s])
                                         for s, ids in zip(top.values.numpy(), top.indices.numpy())]
    assert not clf.model._modules[EMBEDDING]._forward_hooks


def test_real_speciesnet_is_identical_with_the_embedding():
    """Con el modelo de verdad, si esta en el equipo."""
    import json

    from craix.config import load_settings
    folder = load_settings().species_model_dir
    if not (folder / "info.json").exists():
        pytest.skip("sin SpeciesNet")
    clf = SpeciesClassifier(folder, json.loads((folder / "info.json").read_text(encoding="utf-8")))
    torch, x = clf.torch, [np.random.default_rng(i).random((480, 480, 3), "f4") for i in range(2)]
    with torch.no_grad():
        plain = clf.model(torch.from_numpy(np.stack(x)).to(clf.device)).float().cpu()
    results, vectors = clf.predict_full(x)
    assert vectors.shape == (2, 1280)
    top = torch.softmax(plain, -1).topk(5)
    assert results == [([clf.labels[i] for i in ids], [round(float(v), 6) for v in s])
                       for s, ids in zip(top.values.numpy(), top.indices.numpy())]

"""Una decision que se corta a la mitad (proceso terminado de golpe) y una decision sobre algo que otra ventana ya cambio."""

import base64
import csv
import json
import subprocess
import sys

import cv2
import numpy as np
import pytest

from craix.review.service import ReviewError, ReviewService, version_of
from craix.review.species_review import SpeciesReview
from craix.storage import detections_json as D
from craix.storage import escritor, operaciones
from craix.storage.escritor import LockUnavailable, Stale

from test_species import BLANK, JABALI, PECARI, TATABRO, model_dir, project  # noqa: F401

# Hace la decision en otro proceso, que muere en el punto pedido.
CUT = """
import json, os, sys
from pathlib import Path
from craix.config import load_settings
from craix.pipeline.stage3 import SpeciesEngine
from craix.review.service import ReviewService
from craix.review.species_review import SpeciesReview
from craix.storage import detections_json as D, escritor, operaciones
from craix.storage.operaciones import Operation
folder, models, lock, what, at, args = Path(sys.argv[1]), sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5], json.loads(sys.argv[6])
escritor.FILE = Path(lock)
cfg = load_settings()
cfg.raw["species"]["model_dir"] = models
die = lambda *a, **k: os._exit(9)
if at == "anotado":                              # escrito en el diario, sin mover todavia
    Path.replace = lambda self, dest: os._exit(9)
    os.rename = die
elif at == "movido":
    real = Operation.move
    Operation.move = lambda *a, **k: (real(*a, **k), os._exit(9))
elif at == "sin_confirmar":                      # registros escritos, sin COMMIT
    write, some = D._write, D._some
    D._write = lambda *a: (write(*a), os._exit(9))
    D._some = lambda *a: (some(*a), os._exit(9))
elif at == "guardado":                           # falta la trazabilidad
    Operation.record = die
elif at == "media_fila":                         # la trazabilidad quedo escrita a medias
    def half(trace, size, data):
        with open(trace, "r+b" if trace.exists() else "w+b") as fh:
            fh.seek(size)
            fh.write(data[:len(data) * 2 // 3])
        os._exit(9)
    operaciones._write = half
elif at == "casi":                               # todo hecho, falta borrar el diario
    operaciones._forget = die
rv, sp = ReviewService(cfg), SpeciesReview(cfg, SpeciesEngine(cfg))
{"decidir": rv.decide, "deshacer": rv.undo, "especie": sp.decide, "quitar": sp.remove_animal, "devolver": sp.restore_animal}[what](folder, *args)
"""


@pytest.fixture()
def two(project, model_dir):  # noqa: F811
    """Una foto con dos individuos ya identificados por el modelo."""
    settings, engine, folder = project

    def fn(records):
        for r in records:
            for a in r["animales"]:
                a["identificacion"] = {"modelo": {"etiqueta": PECARI, "puntaje": .9, "nivel": "especie", "fuente": "modelo", "pais": "COL", "umbral": .5,
                                                  "top5": {"clases": [PECARI, JABALI], "puntajes": [.9, .1]}}}
            r["roi_detection"]["identificacion"] = r["animales"][0]["identificacion"]
    D.update(folder / "video_detections.json", fn)
    rv, sp = ReviewService(settings), SpeciesReview(settings, engine)
    return rv, sp, folder, model_dir


def state(folder):
    """Archivos, registros y trazabilidad: lo que tiene que concordar."""
    here = sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file() and "_craix" not in p.as_posix() and p.suffix not in (".csv", ".lock", ".tmp")
                  and p.name != "video_detections.json")
    rows = []
    for name in ("revision_humana.csv", "revision_especies.csv"):
        if (folder / name).exists():
            with open(folder / name, newline="", encoding="utf-8-sig") as fh:
                rows += [(r["decision"], r["revisor"]) for r in csv.DictReader(fh, delimiter=";")]
    return here, D.load(folder / "video_detections.json"), rows


def cut(folder, models, what, at, *args):
    escritor.release(folder)
    p = subprocess.run([sys.executable, "-c", CUT, str(folder), str(models), str(escritor.FILE), what, at, json.dumps(args)],
                       capture_output=True, text=True, timeout=60)
    assert p.returncode == 9, p.stderr
    assert operaciones.pending(folder)


def item(rv, folder):
    return rv.list_items(folder)["items"][0]["id"]


@pytest.mark.parametrize("at, what", [(at, what) for at in ("anotado", "movido", "sin_confirmar", "guardado", "media_fila", "casi")
                                      for what in ("decidir", "deshacer", "quitar", "devolver", "especie")
                                      if what != "especie" or at not in ("anotado", "movido")])           # una especie no mueve archivos
def test_a_decision_cut_in_half_is_finished_or_undone(two, what, at):
    rv, sp, folder, models = two
    crops = [i["id"] for i in sp.list_items(folder)["items"]]
    args = {"decidir": lambda: (item(rv, folder), "mover", "Ana"), "deshacer": lambda: ("Ana",), "quitar": lambda: (crops[1], "Ana"),
            "devolver": lambda: (item(rv, folder), 2, "Ana"), "especie": lambda: (crops[0], "corregir", "Ana", JABALI)}
    if what == "deshacer":
        rv.decide(folder, item(rv, folder), "mover", "Ana")
    if what == "devolver":
        sp.remove_animal(folder, crops[1], "Ana")
    before = state(folder)
    cut(folder, models, what, at, *args[what]())
    ReviewService(rv.settings).recover(folder)               # como al volver a abrir la campaña
    after = state(folder)
    assert not operaciones.pending(folder)
    if at in ("guardado", "media_fila", "casi"):
        assert len(after[2]) == len(before[2]) + 1 and after[1] != before[1]              # quedo completa, y anotada una sola vez
    else:
        assert after == before
    assert any("se cortó a la mitad" in n["texto"] for n in D.notices(folder / "video_detections.json"))
    for rec in after[1]:                                     # todo registro tiene su archivo y sus recortes
        assert (folder / rec["video_filepath"]).exists()
        assert all((folder / a["roi_filepath"]).exists() for a in rec["animales"])
    rv.recover(folder)
    assert state(folder) == after


def test_the_next_decision_first_finishes_the_one_that_was_cut(two):
    rv, sp, folder, models = two
    cut(folder, models, "decidir", "movido", item(rv, folder), "mover", "Ana")
    crop = sp._json(folder).parent                       # sin volver a abrir la campaña
    first = next(a for a in ReviewService.animals_of(D.load(crop / "video_detections.json")[0]))
    sp.decide(folder, sp._rel(folder, first["roi_filepath"]), "aceptar", "Beto")
    assert [r for r in state(folder)[2]] == [("aceptado", "Beto")] and not operaciones.pending(folder)


def test_a_journal_cut_while_it_was_written_moves_nothing(two):
    rv, _, folder, _ = two
    before = state(folder)
    for text in ("", '{"id": "x', '{"id": "x"}\n{"de": "a", "a'):
        (folder / operaciones.FILE).write_text(text, encoding="utf-8")
        rv.recover(folder)
        assert state(folder) == before and not operaciones.pending(folder)


def test_a_file_in_use_keeps_the_journal_for_later(two, monkeypatch):
    rv, _, folder, models = two
    it = item(rv, folder)
    before = state(folder)
    cut(folder, models, "decidir", "movido", it, "mover", "Ana")

    def busy(*a):
        raise PermissionError("en uso")
    with monkeypatch.context() as m:
        m.setattr(operaciones, "_undo", busy)
        with pytest.raises(ReviewError, match="en uso"):
            rv.undo(folder, "Ana")
        rv.recover(folder)                                   # abrir la campaña no falla
        assert operaciones.pending(folder)
    rv.recover(folder)
    assert state(folder) == before


# ------------------------------------------------------------------ la trazabilidad, byte por byte
ROW = {"especie": "Ñeque; «guatín»", "persona": "Ana"}


@pytest.fixture()
def book(tmp_path):
    """Campaña con una linea anotada. saved(n) deja otra decision guardada y cortada con n bytes de su linea escritos."""
    js, trace = tmp_path / "video_detections.json", tmp_path / "t.csv"
    D.save(js, [])
    with operaciones.operation(js) as op:
        op.note(trace, ROW)
        op.commit()

    def saved(n=None):
        op = operaciones.Operation(js)
        op.note(trace, ROW)
        op.commit()
        whole = base64.b64decode(op.line["texto"])
        if n is not None:
            with open(trace, "ab") as fh:
                fh.write(whole[:n])
        return whole
    return js, trace, saved


def test_a_line_cut_at_any_byte_is_completed_exactly(book):
    js, trace, saved = book
    size = 1
    n = 0
    while n <= size:                                         # tambien a mitad de una letra con tilde
        before = trace.read_bytes()
        whole = saved(n)
        size = len(whole)
        assert operaciones.settle(js) and trace.read_bytes() == before + whole and not operaciones.pending(js.parent)
        operaciones.settle(js)
        assert trace.read_bytes() == before + whole
        n += 1
    with open(trace, newline="", encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh, delimiter=";"))
    assert len(rows) == size + 2 and all({k: r[k] for k in ROW} == ROW for r in rows)
    assert len({r["operacion"] for r in rows}) == len(rows)               # decisiones iguales: cada una su linea y su identificador


def test_the_first_line_of_a_new_file_can_also_be_cut(tmp_path):
    js, trace = tmp_path / "video_detections.json", tmp_path / "t.csv"
    D.save(js, [])
    for n in (0, 2, 9, 40):
        op = operaciones.Operation(js)
        op.note(trace, ROW)
        op.commit()
        whole = base64.b64decode(op.line["texto"])
        trace.write_bytes(whole[:n])
        operaciones.settle(js)
        assert trace.read_bytes() == whole
        trace.unlink()


def test_a_trace_changed_after_the_cut_is_kept(book):
    """Alguien la abrio y la guardo desde Excel antes de volver a crAIX."""
    js, trace, saved = book
    for left in (5, None):
        whole = saved(left)
        text = trace.read_text(encoding="utf-8-sig") + ("" if left is None else "\n")
        trace.write_text("\ufeff" + text.replace("Ana", "Ana María"), encoding="utf-8")
        before = trace.read_bytes()
        operaciones.settle(js)
        now = trace.read_bytes()
        assert now.startswith(before.rstrip(b"\r\n")) and now.endswith(whole)
        assert before in [p.read_bytes() for p in (js.parent / D.BACKUPS).glob("t_*.csv")]
    whole = saved(0)
    trace.write_bytes(trace.read_bytes().replace("Ana María".encode(), b"Ana") + whole)          # ya estaba: no se repite
    before = trace.read_bytes()
    operaciones.settle(js)
    assert trace.read_bytes() == before


def test_a_trace_open_in_excel_keeps_the_journal(book, monkeypatch):
    js, trace, saved = book
    before, whole = trace.read_bytes(), saved(7)

    def busy(*a):
        raise PermissionError("en uso")
    with monkeypatch.context() as m:
        m.setattr(operaciones, "_write", busy)
        with pytest.raises(OSError):
            operaciones.settle(js)
    assert operaciones.pending(js.parent)
    operaciones.settle(js)
    assert trace.read_bytes() == before + whole


def test_a_journal_from_the_previous_version_is_understood(book):
    js, trace, _ = book
    for _ in range(2):                                       # la segunda vez ya esta
        (js.parent / operaciones.FILE).write_text('{"id": "x"}\n' + json.dumps({"anota": "t.csv", "filas": [{"especie": "Puma", "persona": "Beto"}]}) +
                                                  '\n{"hecho": true}\n', encoding="utf-8")
        operaciones.settle(js)
        assert trace.read_text(encoding="utf-8-sig").count("Puma") == 1


def test_columns_added_by_someone_are_kept(tmp_path):
    js, trace = tmp_path / "video_detections.json", tmp_path / "t.csv"
    D.save(js, [])
    trace.write_text("\ufeffpersona;mi nota;especie\nAna;ojo;Puma", encoding="utf-8")
    with operaciones.operation(js) as op:
        op.note(trace, ROW)
        op.commit()
    with open(trace, newline="", encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh, delimiter=";"))
    assert rows[0] == {"persona": "Ana", "mi nota": "ojo", "especie": "Puma", "operacion": ""}
    assert rows[1]["especie"] == ROW["especie"] and rows[1]["operacion"]
    trace.write_text("especie,persona\nPuma,Ana\n", encoding="utf-8")       # guardado con comas: no se daña
    before = trace.read_bytes()
    with pytest.raises(escritor.StoreError, match="otro formato"), operaciones.operation(js) as op:
        op.note(trace, ROW)
    assert trace.read_bytes() == before and not operaciones.pending(tmp_path)


@pytest.mark.parametrize("where", ["diario", "trazabilidad", "trazabilidad_un_rato"])
def test_a_full_disk_loses_nothing(two, monkeypatch, where):
    rv, sp, folder, _ = two
    crop = sp.list_items(folder)["items"][0]["id"]
    sp.decide(folder, crop, "aceptar", "Ana")
    before, real, left = state(folder), operaciones._write, [1]

    def full(trace, size, data):
        if where == "trazabilidad" or left:
            left and left.pop()
            with open(trace, "r+b") as fh:
                fh.seek(size)
                fh.write(data[:10])
            raise OSError(28, "No queda espacio en el disco")
        real(trace, size, data)

    def no_journal(self, **line):
        raise OSError(28, "No queda espacio en el disco")
    with monkeypatch.context() as m:
        if where == "diario":
            m.setattr(operaciones.Operation, "_add", no_journal)
            with pytest.raises(OSError):
                sp.decide(folder, crop, "corregir", "Ana", JABALI)
            assert state(folder) == before
            return
        m.setattr(operaciones, "_write", full)
        if where == "trazabilidad":
            with pytest.raises(operaciones.Unwritten, match="no la repita"):
                sp.decide(folder, crop, "corregir", "Ana", JABALI)
            assert operaciones.pending(folder)
        else:
            sp.decide(folder, crop, "corregir", "Ana", JABALI)                # al segundo intento si: no hay nada que avisar
    rv.recover(folder)
    after = state(folder)
    assert after[2] == [("aceptado", "Ana"), ("corregido", "Ana")] and not operaciones.pending(folder)
    assert sp.list_items(folder)["items"][0]["final"]["etiqueta"] == JABALI


# ------------------------------------------------------------------ formularios de Analitica, comportamiento e individuos
@pytest.fixture()
def eco(tmp_path, monkeypatch):
    from craix.config import load_settings
    from craix.ecology import store
    from craix.ecology.service import EcologyService
    monkeypatch.setattr(EcologyService, "config_dir", staticmethod(lambda: tmp_path / "config"))
    (tmp_path / "data" / "CAM1").mkdir(parents=True)
    svc, folder = EcologyService(load_settings(), None, None), tmp_path / "data"
    svc.campaign(folder)
    return svc, folder, lambda: store.load(folder)


def test_an_outdated_form_does_not_replace_what_another_person_wrote(eco):
    svc, folder, now = eco
    a = dict(svc.save_entity(folder, "estaciones", {"nombre": "Original", "notas": "", "localidad": "Finca"}, "Ana"))
    b = dict(svc.save_entity(folder, "estaciones", {"nombre": "Otra"}, "Ana"))
    form = {"id": a["id"], "nombre": a["nombre"], "notas": "", "localidad": "Finca"}
    svc.save_entity(folder, "estaciones", {**form, "nombre": "Primera", "localidad": "El Bagre"}, "Ana", seen=a)
    before = now()
    with pytest.raises(Stale) as exc:
        svc.save_entity(folder, "estaciones", {**form, "nombre": "Segunda", "notas": "cerca al río"}, "Beto", seen=a)
    info = exc.value.info
    assert now() == before and [(c["campo"], c["actual"], c["quien"]) for c in info["cambios"]] == [("Nombre", "Primera", "Ana")]
    svc.save_entity(folder, "estaciones", {**form, "nombre": "Segunda", "notas": "cerca al río"}, "Beto", seen=info["version"])       # «Aplicar la mía»
    st = next(s for s in now()["estaciones"] if s["id"] == a["id"])
    assert (st["nombre"], st["notas"], st["localidad"]) == ("Segunda", "cerca al río", "El Bagre")       # lo que Beto no tocó queda como lo dejó Ana
    svc.save_entity(folder, "estaciones", {"id": b["id"], "nombre": "Otra dos"}, "Beto", seen=b)             # otra estacion: sin conflicto
    with pytest.raises(Stale):
        svc.delete_entity(folder, "estaciones", a["id"], "Beto", seen=a)
    svc.delete_entity(folder, "estaciones", a["id"], "Beto", seen=st)
    with pytest.raises(ValueError, match="ya no existe"):
        svc.save_entity(folder, "estaciones", {**form, "nombre": "Tercera"}, "Ana", seen=st)
    assert [s["nombre"] for s in now()["estaciones"]] == ["Otra dos"]


def test_every_form_of_the_campaign_is_checked(eco):
    svc, folder, now = eco
    first = now()
    dep, pol = first["despliegues"][0], first["politicas"]["episodio"]
    svc.save_entity(folder, "proyecto", {"descripcion": "de Ana"}, "Ana", seen=first["proyecto"])
    svc.save_entity(folder, "despliegues", {"id": dep["id"], "instalacion": "2025-05-01 08:00"}, "Ana", seen=dep)
    svc.save_policy(folder, "episodio", {"umbral_min": 45}, "Ana", seen=pol)
    camp = dict(svc.save_entity(folder, "campanas", {"nombre": "Lluvias"}, "Ana"))
    svc.save_entity(folder, "campanas", {"id": camp["id"], "nombre": "Sequía"}, "Ana", seen=camp)
    for call in (lambda: svc.save_entity(folder, "proyecto", {"descripcion": "de Beto"}, "Beto", seen=first["proyecto"]),
                 lambda: svc.save_entity(folder, "despliegues", {"id": dep["id"], "instalacion": "2025-05-02 08:00"}, "Beto", seen=dep),
                 lambda: svc.save_policy(folder, "episodio", {"umbral_min": 60}, "Beto", seen=pol),
                 lambda: svc.save_entity(folder, "campanas", {"id": camp["id"], "nombre": "Invierno"}, "Beto", seen=camp)):
        before = now()
        with pytest.raises(Stale) as exc:
            call()
        assert now() == before and exc.value.info["cambios"][0]["quien"] == "Ana"
    svc.save_entity(folder, "despliegues", {"id": dep["id"], "instalacion": "2025-05-01T08:00", "retiro": "2025-06-01 08:00"}, "Beto", seen=dep)       # la misma fecha
    assert now()["despliegues"][0]["retiro"] == "2025-06-01 08:00"


def test_an_outdated_map_does_not_move_a_camera(eco):
    svc, folder, now = eco
    eq = now()["equipos"][0]
    st = svc.place_camera(folder, eq["id"], "E1", {"lat": "7.5", "lon": "-74.8"}, "Ana")["estacion_id"]
    move = {"reemplazar": True, "lon": "-74.8"}
    svc.add_georef(folder, st, {**move, "lat": "7.6"}, "Ana", seen={"punto": [7.5, -74.8]})
    with pytest.raises(Stale) as exc:
        svc.add_georef(folder, st, {**move, "lat": "7.7"}, "Beto", seen={"punto": [7.5, -74.8]})
    assert "7.60000" in exc.value.info["cambios"][0]["actual"]
    row = {"camara": "CAM1", "lat": "7.8", "lon": "-74.8", "sitio": "Finca"}
    old = {"CAM1": {"sitio": "", "instalacion": "", "retiro": "", "incertidumbre_m": "", "punto": [7.5, -74.8]}}
    with pytest.raises(Stale) as exc:
        svc.save_locations(folder, [row], "4326", True, "Beto", seen=old)
    assert svc.save_locations(folder, [row], "4326", True, "Beto", seen=exc.value.info["version"])["guardadas"] == 1
    with pytest.raises(Stale):
        svc.save_locations(folder, [{"camara": "CAM1", "sitio": "Otra"}], "4326", True, "Ana", seen=old)
    assert svc.save_locations(folder, [{"camara": "CAM1", "instalacion": "2025-05-01 08:00"}], "4326", True, "Ana", seen=old)["guardadas"] == 1


def test_an_outdated_form_gets_a_409(eco):
    from fastapi.testclient import TestClient
    from craix.api.server import create_app
    svc, folder, now = eco
    web = TestClient(create_app(svc.settings), headers={"origin": "http://testserver"})
    a = web.post("/api/eco/entity", json={"data_folder": str(folder), "tipo": "estaciones", "valores": {"nombre": "Original"}, "autor": "Ana"}).json()
    body = {"data_folder": str(folder), "tipo": "estaciones", "seen": a}
    assert web.post("/api/eco/entity", json={**body, "valores": {"id": a["id"], "nombre": "Primera"}, "autor": "Ana"}).status_code == 200
    r = web.post("/api/eco/entity", json={**body, "valores": {"id": a["id"], "nombre": "Segunda"}, "autor": "Beto"})
    assert r.status_code == 409 and r.json()["conflicto"]["cambios"][0]["actual"] == "Primera"
    assert now()["estaciones"][0]["nombre"] == "Primera"


def test_adding_an_individual_someone_already_added(two):
    rv, sp, folder, _ = two
    it = rv.list_items(folder)["items"][0]
    crop = {"bbox": [0.4, 0.4, 0.2, 0.2], "crop_jpeg": base64.b64encode(cv2.imencode(".jpg", np.zeros((40, 40, 3), np.uint8))[1].tobytes()).decode()}
    rv.add_animals(folder, it["id"], "Ana", [crop], seen=it["animals_version"], trace=sp.trace_added(folder, "Ana"))
    before = state(folder)
    with pytest.raises(Stale) as exc:
        rv.add_animals(folder, it["id"], "Beto", [crop], seen=it["animals_version"])
    assert state(folder) == before and before[2] == [("individuo_agregado", "Ana")] and exc.value.info["cambios"][0]["quien"] == "Ana"
    rv.add_animals(folder, it["id"], "Beto", [crop], seen=exc.value.info["version"])


# ------------------------------------------------------------------ dos pestañas
def test_an_outdated_tab_does_not_replace_a_species_in_silence(two):
    _, sp, folder, _ = two
    a, b = sp.list_items(folder)["items"]
    old = {a["id"]: a["version"]}
    sp.decide(folder, a["id"], "corregir", "Ana", JABALI, seen=old)
    for call in (lambda s: sp.decide(folder, a["id"], "corregir", "Beto", TATABRO, seen=s), lambda s: sp.decide(folder, a["id"], "reabrir", "Beto", seen=s),
                 lambda s: sp.decide_file(folder, a["id"], "corregir", "Beto", TATABRO, override=True, seen=s), lambda s: sp.remove_animal(folder, a["id"], "Beto", seen=s),
                 lambda s: sp.unless_changed(folder, s, "sacarlo", lambda: pytest.fail("no debía hacerse"))):
        before = state(folder)
        with pytest.raises(Stale) as exc:
            call(old)
        assert state(folder) == before                       # ni registros, ni archivos, ni trazabilidad
        assert exc.value.info["cambios"][0]["quien"] == "Ana" and not operaciones.pending(folder)
    sp.decide(folder, b["id"], "corregir", "Beto", TATABRO, seen={b["id"]: b["version"]})              # otro individuo del mismo archivo no es conflicto
    sp.decide(folder, a["id"], "corregir", "Beto", JABALI, seen=old)                                   # coincidir en la especie tampoco
    now = sp.list_items(folder)["items"][0]
    with pytest.raises(Stale) as exc:
        sp.decide(folder, a["id"], "corregir", "Ana", TATABRO, seen=old)
    sp.decide(folder, a["id"], "corregir", "Ana", TATABRO, seen=exc.value.info["version"])             # «Aplicar la mía»
    assert sp.list_items(folder)["items"][0]["final"]["etiqueta"] == TATABRO and now["version"] != exc.value.info["suya"]


def test_a_new_prediction_is_not_accepted_without_seeing_it(two):
    _, sp, folder, _ = two
    a = sp.list_items(folder)["items"][0]

    def other(records):                                      # otra pestaña cambió el país o el umbral
        records[0]["animales"][0]["identificacion"]["modelo"]["etiqueta"] = TATABRO
    D.update(folder / "video_detections.json", other)
    with pytest.raises(Stale):
        sp.decide(folder, a["id"], "aceptar", "Ana", PECARI, seen={a["id"]: a["version"]})


def test_an_outdated_tab_in_review_is_told(two):
    rv, _, folder, _ = two
    it = rv.list_items(folder)["items"][0]
    rv.decide(folder, it["id"], "aprobar", "Ana", count=2, seen=it["version"])
    with pytest.raises(Stale) as exc:
        rv.decide(folder, it["id"], "mover", "Beto", seen=it["version"])
    assert exc.value.info["cambios"][0]["quien"] == "Ana" and (folder / it["id"]).exists()
    with pytest.raises(Stale):                               # aprobar con otro conteo
        rv.decide(folder, it["id"], "aprobar", "Beto", count=1, seen=it["version"])
    rv.decide(folder, it["id"], "aprobar", "Beto", count=2, seen=it["version"])                        # lo mismo: no es conflicto
    now = rv.list_items(folder)["items"][0]
    rv.decide(folder, it["id"], "mover", "Beto", seen=now["version"])
    with pytest.raises(ReviewError, match="otra ventana"):
        rv.decide(folder, it["id"], "aprobar", "Ana", seen=now["version"])


def test_the_page_receives_what_it_needs_to_ask(two, monkeypatch):
    from fastapi.testclient import TestClient
    from craix.api.server import create_app
    rv, sp, folder, _ = two
    web = TestClient(create_app(rv.settings), headers={"origin": "http://testserver"})
    a = web.post("/api/species/items", json={"data_folder": str(folder)}).json()["items"][0]
    body = {"data_folder": str(folder), "id": a["id"], "action": "corregir", "label": JABALI, "reviewer": "Ana", "seen": {a["id"]: a["version"]}}
    assert web.post("/api/species/decision", json=body).status_code == 200
    r = web.post("/api/species/decision", json={**body, "label": TATABRO, "reviewer": "Beto"})
    assert r.status_code == 409 and r.json()["conflicto"]["cambios"][0]["quien"] == "Ana"
    assert web.post("/api/species/decision", json={**body, "label": TATABRO, "reviewer": "Beto", "seen": r.json()["conflicto"]["version"]}).status_code == 200
    it = web.post("/api/review/items", json={"data_folder": str(folder)}).json()["items"][0]
    say = {"data_folder": str(folder), "id": it["id"], "action": "aprobar", "reviewer": "Ana", "seen": it["version"]}
    assert web.post("/api/review/decision", json={**say, "count": 2}).status_code == 200
    assert web.post("/api/review/decision", json={**say, "action": "mover", "reviewer": "Beto"}).status_code == 409


def test_version_follows_what_is_shown():
    seen = {version_of(x) for x in (None, {"modelo": {"etiqueta": PECARI}}, {"modelo": {"etiqueta": BLANK}}, {"revision": {"etiqueta": PECARI, "revisor": "Ana"}},
                                    {"revision": {"etiqueta": PECARI, "revisor": "Beto"}})}
    assert len(seen) == 5


# ------------------------------------------------------------------ sin el bloqueo no se escribe
def test_without_the_lock_nothing_is_written_but_it_can_be_read(two, tmp_path, monkeypatch):
    from craix.agent.store import AgentStore
    from craix.ecology import store
    rv, sp, folder, _ = two
    escritor.release(folder)
    before, good = state(folder), escritor.FILE
    (tmp_path / "ocupado").write_text("")
    monkeypatch.setattr(escritor, "_fd", None)
    monkeypatch.setattr(escritor, "FILE", tmp_path / "ocupado" / "edicion.lock")       # esa carpeta no se puede crear
    for write in (lambda: sp.decide(folder, sp.list_items(folder)["items"][0]["id"], "aceptar", "Ana"), lambda: rv.decide(folder, item(rv, folder), "mover", "Ana"),
                  lambda: store.save(folder, store.load(folder), "x"), lambda: AgentStore(folder).log("x", "y"),
                  lambda: D.update(folder / "video_detections.json", lambda rs: rs.clear())):
        with pytest.raises(LockUnavailable, match="no cambió nada"):
            write()
    assert state(folder) == before and not store.path_of(folder).exists()
    store.save_found(folder, store.load(folder), "x")                                  # lo que se completa solo al mirar no estorba
    assert D.recover(folder / "video_detections.json") == [] and len(rv.list_items(folder)["items"]) == 1
    monkeypatch.setattr(escritor, "FILE", good)                                        # se arregló el permiso: sin reiniciar
    rv.decide(folder, item(rv, folder), "mover", "Ana")


def test_a_lock_that_fails_for_another_reason_is_not_another_window(two, monkeypatch):
    _, _, folder, _ = two
    escritor.release(folder)

    def broken(*a):
        raise OSError(5, "error de disco")
    monkeypatch.setattr(escritor, "_lock", broken)
    with pytest.raises(LockUnavailable):
        escritor.claim(folder)

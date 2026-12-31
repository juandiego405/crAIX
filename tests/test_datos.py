"""Los registros de la campaña: base de datos, copia en JSON, apagones, cambio de carpeta y archivos dañados."""

import json
import shutil
import sqlite3
import threading

import cv2
import numpy as np
import pytest

from craix.config import load_settings
from craix.pipeline.stage1 import Stage1Runner
from craix.pipeline.state import JobState
from craix.storage import detections_json as D
from craix.storage.folders import FolderManager

from test_stage1 import FakeDetector, _write_video, data_folder  # noqa: F401


def rec(folder, name, **kw):
    return {"video_filepath": str(folder / "CAM1" / "detected_videos" / name), "roi_filepath": str(folder / "CAM1" / "ROI_animal_images" / f"{name}.jpg"),
            "nota": "Ardilla «ñ» \\ C:/otra", **kw}


def run(folder):
    settings = load_settings()
    cams = [c for c in FolderManager(settings).scan(folder) if c.pending_videos or c.pending_images]
    state = JobState(job_id="t", data_folder=str(folder))
    Stage1Runner(settings, FakeDetector(), state, threading.Event(), show_preview=False).run(folder, cams)
    return state


@pytest.fixture()
def camp(tmp_path):
    (tmp_path / "A" / "CAM1" / "detected_videos").mkdir(parents=True)
    f = tmp_path / "A" / "video_detections.json"
    recs = [rec(f.parent, f"v{i}.mp4", n=i, nada=None) for i in range(5)]
    for r in recs:
        open(r["video_filepath"], "w").close()
    f.write_text(json.dumps(recs, indent=4, ensure_ascii=False), encoding="utf-8")
    return f


def test_looking_converts_nothing_and_the_first_change_keeps_a_copy(camp):
    old = camp.read_bytes()
    recs = D.load(camp)
    assert len(recs) == 5 and not D.database(camp).exists()
    D.update(camp, lambda r: r[2].update(n="x"))
    recs[2]["n"] = "x"
    assert D.load(camp) == recs == json.loads(camp.read_text(encoding="utf-8"))
    assert [p.read_bytes() for p in (camp.parent / D.BACKUPS).iterdir()] == [old]


def test_only_the_changed_rows_are_written(camp):
    D.update(camp, lambda r: None)

    def rows():
        con = sqlite3.connect(D.database(camp))
        out = dict(con.execute("SELECT pos, datos FROM registros"))
        con.close()
        return out
    a = rows()
    D.update(camp, lambda r: r[1].update(n=9))
    b = rows()
    assert [k for k in a if a[k] != b[k]] == [2]
    want = D.load(camp)
    for fn in (lambda r: r.pop(0), lambda r: r.insert(1, rec(camp.parent, "z.mp4")), lambda r: r.append({"video_filepath": ""}), lambda r: r.reverse(), lambda r: r.clear()):
        fn(want)
        D.update(camp, fn)
        assert D.load(camp) == want


def test_a_moved_campaign_keeps_everything(camp, tmp_path):
    D.update(camp, lambda r: None)
    for new in (tmp_path / "B ñ", tmp_path / "C"):                       # con base; despues, solo con el JSON de antes
        shutil.move(str(camp.parent), str(new))
        camp = new / camp.name
        if new.name == "C":
            D.database(camp).unlink()
        assert D.load(camp) == [rec(new, f"v{i}.mp4", n=i, nada=None) for i in range(5)]
        D.update(camp, lambda r: None)
        D.mirror(camp)


def test_another_program_changes_the_json(camp):
    D.update(camp, lambda r: None)
    recs = D.load(camp)
    recs[0]["n"] = "de otro programa"
    camp.write_text(json.dumps(recs), encoding="utf-8")
    assert D.load(camp) == recs
    camp.write_text(json.dumps(recs)[:80], encoding="utf-8")             # a medio escribir: manda la base
    assert D.load(camp) == recs


def test_both_changed_keeps_both(camp, monkeypatch):
    D.update(camp, lambda r: None)
    monkeypatch.setattr(D, "MIRROR_S", 60)
    D.update(camp, lambda r: r[0].update(n="crAIX"))
    camp.write_text("[]", encoding="utf-8")
    assert D.load(camp)[0]["n"] == "crAIX"
    assert any("de_otro_programa" in p.name and p.read_text() == "[]" for p in (camp.parent / D.BACKUPS).iterdir())
    D.flush()
    assert json.loads(camp.read_text(encoding="utf-8"))[0]["n"] == "crAIX"


def test_a_damaged_database_is_rebuilt(camp):
    D.update(camp, lambda r: r[0].update(n=7))
    want = D.load(camp)
    D.database(camp).write_bytes(b"basura" * 2000)
    assert D.load(camp) == want
    assert any(p.suffix == ".db" for p in (camp.parent / D.BACKUPS).iterdir())


def test_an_error_leaves_nothing_half_done(camp):
    D.update(camp, lambda r: None)
    before = D.load(camp)

    def bad(records):
        records.clear()
        raise RuntimeError("x")
    with pytest.raises(RuntimeError):
        D.update(camp, bad)
    assert D.load(camp) == before


@pytest.mark.parametrize("moved", [False, True])
def test_power_cut_while_saving(data_folder, monkeypatch, moved):  # noqa: F811
    """El equipo se apaga justo antes o justo despues de mover el archivo: ni registros perdidos ni repetidos."""
    class Apagon(BaseException):
        pass
    real, folder, js = D._run, data_folder, data_folder / "video_detections.json"
    move = shutil.move

    def cut(src, dst):
        if "animal.mp4" in src:
            if moved:
                move(src, dst)
            monkeypatch.setattr(D, "_run", lambda *a, **k: (_ for _ in ()).throw(Apagon()))        # ya nada se guarda
            raise Apagon()
        return move(src, dst)
    monkeypatch.setattr(shutil, "move", cut)
    try:
        run(folder)
    except BaseException:                                                # noqa: BLE001
        pass
    monkeypatch.setattr(D, "_run", real)
    monkeypatch.setattr(shutil, "move", move)
    assert (folder / "OTMIN001" / "animal.mp4").exists() != moved
    assert run(folder).status != "error"
    names = sorted(r["video_filepath"].replace("\\", "/").rsplit("/", 1)[1] for r in D.load(js))
    assert names == ["animal.mp4", "foto.jpg"] and (folder / "OTMIN001" / "detected_videos" / "animal.mp4").exists()
    con = sqlite3.connect(D.database(js))
    assert con.execute("SELECT count(*) FROM traslados").fetchone() == (0,)
    con.close()


def test_a_file_in_use_does_not_leave_a_record(camp):
    def busy(a, b):
        raise PermissionError("en uso")
    with pytest.raises(PermissionError):
        D.add_and_move(camp, camp.parent / "CAM1" / "q.mp4", camp.parent / "CAM1" / "detected_videos" / "q.mp4", rec(camp.parent, "q.mp4"), busy)
    assert len(D.load(camp)) == 5


def _spoil(path, start):
    b = bytearray(path.read_bytes())
    i, j = b.index(b"mdat") + 4, b.rindex(b"moov") - 4
    k = i + int((j - i) * start)
    b[k:j] = bytes(np.random.default_rng(1).integers(0, 256, j - k, dtype=np.uint8))
    path.write_bytes(bytes(b))


def test_damaged_files_are_never_called_empty(data_folder):  # noqa: F811
    cam, js = data_folder / "OTMIN001", data_folder / "video_detections.json"
    noise = np.random.default_rng(0)
    vw = cv2.VideoWriter(str(cam / "cortado.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), 10, (160, 160))
    for _ in range(60):
        vw.write(noise.integers(0, 90, (160, 160, 3), dtype=np.uint8))
    vw.release()
    good = (cam / "cortado.mp4").read_bytes()
    _spoil(cam / "cortado.mp4", 0)
    (cam / "nada.mp4").write_bytes(b"")
    jpg = (cam / "foto.jpg").read_bytes()
    (cam / "media.jpg").write_bytes(jpg[:len(jpg) // 2])
    state = run(data_folder)
    lost = D.unreadable(js)
    assert set(lost) == {"OTMIN001/cortado.mp4", "OTMIN001/nada.mp4", "OTMIN001/media.jpg"}
    assert all((data_folder / f).exists() for f in lost) and state.to_dict()["totals"]["errors"] == 3
    assert (cam / "no_animals_videos" / "vacio.mp4").exists()            # los sanos sin animales, como siempre
    c = FolderManager(load_settings()).scan(data_folder)[0]
    assert c.unreadable == 3 and not c.pending_videos and not c.pending_images
    (cam / "cortado.mp4").write_bytes(good)                              # copiado otra vez de la tarjeta
    assert D.retry_unreadable(js) == 3
    run(data_folder)
    assert (cam / "no_animals_videos" / "cortado.mp4").exists() and len(D.unreadable(js)) == 2


def test_cut_video_with_animals_says_so(data_folder, monkeypatch):  # noqa: F811
    real = cv2.VideoCapture

    class Cut:
        def __init__(self, *a):
            self.c, self.n = real(*a), 0

        def grab(self):
            self.n += 1
            return self.n < 25 and self.c.grab()

        def __getattr__(self, k):
            return getattr(self.c, k)
    monkeypatch.setattr(cv2, "VideoCapture", Cut)
    run(data_folder)
    js = data_folder / "video_detections.json"
    r = next(r for r in D.load(js) if r["video_filepath"].endswith("animal.mp4"))
    assert '"incompleto"' in json.dumps(r) and set(D.unreadable(js)) == {"OTMIN001/vacio.mp4"}
    assert (data_folder / "OTMIN001" / "people_videos" / "persona.mp4").exists()


def test_the_page_lists_and_retries(data_folder):  # noqa: F811
    from fastapi.testclient import TestClient
    from craix.api.server import create_app
    (data_folder / "OTMIN001" / "nada.mp4").write_bytes(b"")
    run(data_folder)
    with TestClient(create_app(load_settings())) as http:
        body = {"data_folder": str(data_folder)}
        r = http.post("/api/scan", json=body).json()
        assert [u["archivo"] for u in r["ilegibles"]] == ["OTMIN001/nada.mp4"] and r["cameras"][0]["unreadable"] == 1
        assert http.post("/api/progress", json=body).json()["process"]["pending"] == 0
        assert http.post("/api/ilegibles/reintentar", json=body).json() == {"pendientes": 1}
        assert http.post("/api/scan", json=body).json()["cameras"][0]["pending_videos"] == 1


@pytest.mark.parametrize("shift,ok", [(0.0, True), (0.3, False), (float("nan"), False)])
def test_fp16_is_only_used_if_it_sees_the_same(monkeypatch, shift, ok):
    import contextlib
    import types
    import torch
    from craix.detection.megadetector import Detector
    fast = []

    @contextlib.contextmanager
    def cast(*a, **k):
        fast.append(1)
        yield
        fast.pop()
    monkeypatch.setattr(torch, "autocast", cast)
    d = Detector.__new__(Detector)
    d.model = types.SimpleNamespace(device="cpu", model=lambda x: [torch.full((1, 4, 8), 0.5) + (shift if fast else 0)])
    assert d._half_works() is ok


# ------------------------------------------------------------------ segunda auditoria
@pytest.mark.parametrize("content", ['{"info": {}, "images": []}', '"texto"', "[1, 2]", '[{"video_filepath": 5}]', "[]", "", "null"])
def test_a_foreign_json_never_empties_the_campaign(camp, content):
    D.update(camp, lambda r: None)
    before = D.load(camp)
    camp.write_text(content, encoding="utf-8")
    assert D.load(camp) == before
    assert any("de_otro_programa" in p.name and p.read_text(encoding="utf-8") == content for p in (camp.parent / D.BACKUPS).iterdir())
    D.update(camp, lambda r: r[0].update(n="sigue"))
    assert json.loads(camp.read_text(encoding="utf-8")) == D.load(camp) and D.load(camp)[0]["n"] == "sigue"


def test_a_foreign_json_in_a_new_campaign_is_not_overwritten(camp):
    camp.write_text('{"images": []}', encoding="utf-8")
    with pytest.raises(ValueError):
        D.update(camp, lambda r: r.append({}))
    assert camp.read_text(encoding="utf-8") == '{"images": []}'


def test_an_old_copy_does_not_replace_a_bigger_campaign(camp):
    D.update(camp, lambda r: None)
    before = D.load(camp)
    camp.write_text(json.dumps(before[:2]), encoding="utf-8")
    assert D.load(camp) == before
    D.mirror(camp)
    camp.write_text(json.dumps(before[:4]), encoding="utf-8")            # ni uno solo: se quita desde crAIX
    assert D.load(camp) == before and "le faltan 1 de los 5" in D.notices(camp)[-1]["texto"]


def test_changing_some_records_gives_the_same_as_the_whole_campaign(camp, monkeypatch):
    D.update(camp, lambda r: None)
    one, crop = D.load(camp)[3], D.load(camp)[1]["roi_filepath"]
    seen = []

    def fn(records):
        seen.append(len(records))
        for r in records:
            if r["video_filepath"] == one["video_filepath"] or r["roi_filepath"] == crop:
                r["n"] = "cambió «ñ»"
        return "listo"
    want = D.load(camp)
    fn(want)
    assert D.update(camp, fn, files=[one["video_filepath"]], crops=[crop.replace("\\", "/")]) == "listo"
    assert D.load(camp) == want == json.loads(camp.read_text(encoding="utf-8")) and seen == [5, 2]
    D.update(camp, fn, files=[camp.parent / "no_existe.mp4"])            # no aparece: se mira la campaña entera
    assert seen[-1] == 5
    with pytest.raises(ValueError):
        D.update(camp, lambda r: r.clear(), files=[one["video_filepath"]])
    with pytest.raises(KeyError):
        D.update(camp, lambda r: (r[0].update(n="a medias"), r[0]["falta"]), files=[one["video_filepath"]])
    assert D.load(camp) == want


def test_work_goes_on_while_the_copy_is_written(camp, monkeypatch):
    D.update(camp, lambda r: None)
    monkeypatch.setattr(D, "MIRROR_S", 60)
    D.update(camp, lambda r: r[0].update(n="uno"))
    real, writing, go = D._lines, threading.Event(), threading.Event()

    def slow(records):
        writing.set()
        assert go.wait(10)
        return real(records)
    monkeypatch.setattr(D, "_lines", slow)
    t = threading.Thread(target=D.mirror, args=(camp,))
    t.start()
    assert writing.wait(10)
    D.update(camp, lambda r: r[0].update(n="dos"))                       # no espera a la copia
    go.set()
    t.join(10)
    assert json.loads(camp.read_text(encoding="utf-8"))[0]["n"] == "uno" and str(camp) in D._timers      # queda otra programada
    D.flush()
    assert json.loads(camp.read_text(encoding="utf-8"))[0]["n"] == "dos" and not list(camp.parent.glob("*.tmp"))


@pytest.mark.parametrize("src,dest,kept", [(True, True, False), (False, False, True), (False, True, True), (True, False, False)])
def test_recovering_when_it_is_not_clear_what_happened(camp, src, dest, kept):
    D.update(camp, lambda r: None)
    a, b = camp.parent / "CAM1" / "x.mp4", camp.parent / "CAM1" / "detected_videos" / "x.mp4"
    a.write_bytes(b"original")

    def cut(*_):
        raise KeyboardInterrupt
    undo, D_undo = D._undo, lambda *a: None
    D._undo = D_undo                                                     # como si se hubiera ido la luz: nadie alcanza a deshacer
    try:
        with pytest.raises(KeyboardInterrupt):
            D.add_and_move(camp, a, b, rec(camp.parent, "x.mp4"), cut)
    finally:
        D._undo = undo
    if dest:
        b.write_bytes(b"orig")
    if not src:
        a.unlink()
    D.recover(camp)
    assert (D.find(D.load(camp), b) is not None) is kept
    assert a.exists() is src and b.exists() is (dest and not src)
    assert bool(list((camp.parent / D.BACKUPS).glob("copia_a_medias*"))) is (src and dest)


def test_a_changed_model_is_not_opened(tmp_path, monkeypatch):
    import hashlib
    from craix import modelos
    p = tmp_path / "md_v5a.0.0.pt"
    p.write_bytes(b"otra cosa")
    with pytest.raises(RuntimeError, match="no es el modelo original"):
        modelos.check(p)
    monkeypatch.setitem(modelos.KNOWN, p.name, hashlib.sha256(b"otra cosa").hexdigest())
    assert modelos.check(p) == modelos.KNOWN[p.name]
    own = tmp_path / "propio.pt"
    own.write_bytes(b"x")
    code = hashlib.sha256(b"x").hexdigest()
    with pytest.raises(RuntimeError, match=code):                        # dice que hay que agregar para autorizarlo
        modelos.check(own)
    assert modelos.check(own, [code.upper()]) == modelos.check(own, code) == code      # lista, o la huella sola


@pytest.mark.parametrize("change,why", [
    (lambda r: [{}] * 3, "incompletos"), (lambda r: [{}] * 5, "incompletos"), (lambda r: [{**x, "video_filepath": "  "} for x in r], "incompletos"),
    (lambda r: [{**x, "animales": ["no"]} for x in r], "incompletos"),
    (lambda r: [{**x, "video_filepath": f"Z:/x/y/{i}.mov"} for i, x in enumerate(r)], "le faltan 5"),
    (lambda r: r + r[:1], "repetidos"),
    (lambda r: [{k: v for k, v in x.items() if k != "animales"} for x in r], "una persona revisó en 1"),
    (lambda r: [{**x, "conteo": {"individuos_revisado": 9}} for x in r], "una persona revisó en 1"),
])
def test_what_people_reviewed_is_never_replaced_from_outside(camp, change, why):
    def review(r):
        r[0]["animales"] = [{"roi_filepath": r[0]["roi_filepath"], "identificacion": {"revision": {"etiqueta": "puma", "revisor": "Ana"}}}]
        r[1]["conteo"] = {"individuos_revisado": 2}
    D.update(camp, review)
    before = D.load(camp)
    camp.write_text(json.dumps(change(before)), encoding="utf-8")
    assert D.load(camp) == before
    told = D.notices(camp)
    assert len(told) == 1 and why in told[0]["texto"] and (camp.parent / told[0]["archivo"]).is_file()
    D.load(camp)
    assert len(D.notices(camp)) == 1
    D.mirror(camp)
    camp.write_text("{}", encoding="utf-8")                              # llega otro mientras lee el primero
    assert len(D.clear_notices(camp, told)) == 1 and len(D.notices(camp)) == 1 and D.notices(camp) != told
    assert D.clear_notices(camp, D.notices(camp)) == [] and D.load(camp) == before


def test_an_outside_change_that_loses_nothing_is_used(camp):
    D.update(camp, lambda r: r[1].update(conteo={"individuos_revisado": 2}))
    new = [{**x, "nota": "de otro programa"} for x in D.load(camp)] + [rec(camp.parent, "nuevo.mp4")]
    camp.write_text(json.dumps(new), encoding="utf-8")
    assert D.load(camp) == new and D.notices(camp) == []


def test_a_failed_import_leaves_nothing_behind(camp, monkeypatch):
    D.update(camp, lambda r: None)
    before = D.load(camp)
    real = D._write

    def spoiled(con, path, records):
        return real(con, path, [{**r, "n": "dañado"} for r in records])
    monkeypatch.setattr(D, "_write", spoiled)
    camp.write_text(json.dumps([{**x, "nota": "otra"} for x in before]), encoding="utf-8")
    assert D.load(camp) == before


def test_the_page_shows_and_closes_the_notices(data_folder):  # noqa: F811
    from fastapi.testclient import TestClient
    from craix.api.server import create_app
    run(data_folder)
    path = data_folder / "video_detections.json"
    D.mirror(path)
    path.write_text("{}", encoding="utf-8")
    with TestClient(create_app(load_settings())) as http:
        body = {"data_folder": str(data_folder)}
        http.post("/api/review/items", json=body)
        seen = http.post("/api/scan", json=body).json()["avisos"]
        assert len(seen) == 1
        assert http.post("/api/avisos/cerrar", json={**body, "vistos": seen}).json() == {"avisos": []}
        assert http.post("/api/scan", json=body).json()["avisos"] == []
        info = http.get("/api/info").json()
        assert info["etiqueta"].startswith(f"v{info['version']}")


def test_the_build_says_which_code_it_has(tmp_path):
    from craix import compilacion
    a = tmp_path / "src" / "craix"
    a.mkdir(parents=True)
    (a / "x.py").write_bytes(b"uno\ndos\n")
    one = compilacion.fingerprint(tmp_path)
    (a / "x.py").write_bytes(b"uno\r\ndos\r\n")
    assert compilacion.fingerprint(tmp_path) == one
    (a / "x.py").write_bytes(b"uno\n")
    assert compilacion.fingerprint(tmp_path) != one
    got = compilacion.collect(tmp_path)
    assert got["version"] and got["fecha"] and "torch" in got["paquetes"]


@pytest.mark.parametrize("extra", [lambda r: r + [dict(r[0])], lambda r: r + [{"nota": "sin archivo"}], lambda r: r + [{"video_filepath": None}]])
def test_an_old_campaign_with_odd_records_still_opens(camp, extra):
    old = extra(json.loads(camp.read_text(encoding="utf-8")))
    camp.write_text(json.dumps(old), encoding="utf-8")
    assert D.load(camp) == old
    D.update(camp, lambda r: r[0].update(n="cambio"))
    assert len(D.load(camp)) == len(old) and D.load(camp)[0]["n"] == "cambio"
    new = [{**x, "nota": "de otro programa"} for x in D.load(camp)]
    camp.write_text(json.dumps(new), encoding="utf-8")
    assert D.load(camp) == new and D.notices(camp) == []


def test_a_closed_notice_about_a_lost_file_does_not_come_back(camp):
    D.update(camp, lambda r: None)
    gone = rec(camp.parent, "perdido.mp4")
    D.update(camp, lambda r: r.append(gone))
    D._run(camp, lambda con: con.execute("INSERT INTO traslados VALUES ('CAM1/perdido.mp4', 'CAM1/detected_videos/perdido.mp4', 1, 'x')"))
    D.recover(camp)
    assert "perdido.mp4" in D.notices(camp)[0]["texto"]
    D.clear_notices(camp, D.notices(camp))
    D.recover(camp)
    assert D.notices(camp) == [] and D.find(D.load(camp), gone["video_filepath"]) is not None


def test_saving_a_setting_keeps_the_file_readable(tmp_path):
    from craix.config import save_value
    p = tmp_path / "settings.yaml"
    p.write_text("detector:\n  fp16: true\n\n# propios\nmodelos_autorizados: []\n\nvideo:\n  queue_size: 16\n", encoding="utf-8")
    save_value(load_settings(p), "detector", "confidence_threshold", 0.4)
    save_value(load_settings(p), "video", "max_skip_rate", 9)
    got = load_settings(p)
    assert got.raw["detector"]["confidence_threshold"] == 0.4 and got.raw["modelos_autorizados"] == [] and got.raw["video"]["max_skip_rate"] == 9


def _full(folder, i, **kw):
    crop = {"roi_filepath": str(folder / "CAM1" / "ROI_animal_images" / f"v{i}_a1.jpg"), "animal_id": 1, "frame_number": 9, "megadetector_confidence": 0.9,
            "megadetector_bbox": [0.1, 0.1, 0.2, 0.2], "trayectoria": [[9, 0.1, 0.1, 0.2, 0.2, 0.9]],
            "identificacion": {"modelo": {"etiquetas": ["puma", "tigrillo"], "puntajes": [0.8, 0.1]}}}
    return {**rec(folder, f"v{i}.mp4"), "roi_detection": dict(crop), "animales": [crop], "conteo": {"individuos_modelo": 1}, **kw}


def _hand(a):
    return {**a, "origen": "revision_humana", "recorte": "seleccion_manual", "revisor": "Ana", "roi_filepath": a["roi_filepath"].replace("a1", "a2"),
            "animal_id": 2, "identificacion": {}}


@pytest.fixture()
def full(camp):
    recs = [_full(camp.parent, i) for i in range(5)]
    recs[0]["animales"].append(_hand(recs[0]["animales"][0]))            # a mano y todavia sin especie
    recs[1]["animales_eliminados"] = [{**_hand(recs[1]["animales"][0]), "origen": "x", "recorte": "", "eliminado": {"revisor": "Ana"},
                                       "identificacion": {"modelo": {"etiquetas": ["puma"]}, "revision": {"etiqueta": "tigrillo", "revisor": "Ana"}}}]
    recs[0]["conteo"]["individuos_revisado"] = 1
    D.update(camp, lambda r: r.__setitem__(slice(None), recs))
    D.mirror(camp)
    return camp


@pytest.mark.parametrize("change,why", [
    (lambda r: r[0]["animales"].pop(), "una persona revisó en 1 archivo y quita 1 animal"),
    (lambda r: r[0]["animales"][1].update(megadetector_bbox=[0, 0, 1, 1]), "una persona revisó en 1 archivo"),
    (lambda r: r[0]["animales"][1].update(frame_number=50), "una persona revisó en 1 archivo"),
    (lambda r: r[1].pop("animales_eliminados"), "una persona revisó en 1 archivo"),
    (lambda r: [x.pop(k) for x in r[2:] for k in ("animales", "roi_detection", "conteo")], "quita 3 animales detectados"),
    (lambda r: [x.update(animales=[]) for x in r[2:]], "borra datos de 3 archivos"),
    (lambda r: r[2]["animales"][0].pop("megadetector_bbox"), "borra datos de 1 archivo"),
    (lambda r: r[2]["animales"][0].update(trayectoria=[]), "borra datos de 1 archivo"),
    (lambda r: r[2]["animales"][0].update(identificacion={}), "borra datos de 1 archivo"),
    (lambda r: r[2]["animales"][0]["identificacion"].update(modelo={}), "borra datos de 1 archivo"),
    (lambda r: r[2].update(conteo={}), "borra datos de 1 archivo"),
    *[(lambda r, k=k, v=v: r[2].update({k: v}), "de otro tipo") for k, v in (("animales", False), ("animales", ""), ("animales", {}), ("roi_detection", False),
                                                                            ("roi_detection", []), ("conteo", 0), ("animales_eliminados", False))],
    (lambda r: r[2]["animales"][0].update(identificacion=False), "de otro tipo"),
    (lambda r: r[1]["animales_eliminados"][0].pop("identificacion"), "una persona revisó en 1 archivo"),
    (lambda r: r[1]["animales_eliminados"][0]["identificacion"].pop("modelo"), "borra datos de 1 archivo"),
    (lambda r: r[0]["conteo"].update(individuos_revisado=True), "de otro tipo"), (lambda r: r[0]["conteo"].update(individuos_revisado=-1), "de otro tipo"),
    (lambda r: r[0]["conteo"].update(individuos_revisado=1.5), "de otro tipo"), (lambda r: r[0]["conteo"].update(individuos_revisado="1"), "de otro tipo"),
    (lambda r: r[2]["animales"][0].update(megadetector_confidence=float("nan")), "de otro tipo"),
    (lambda r: r[2]["animales"][0].update(megadetector_confidence=1.2), "de otro tipo"),
    (lambda r: r[2]["animales"][0].update(megadetector_bbox=[0, 0, True, 1]), "de otro tipo"),
    (lambda r: r[2]["animales"][0].update(megadetector_bbox=[0, 0, 1]), "de otro tipo"),
    (lambda r: r[2].update(nota=True), "borra datos de 1 archivo"),
    (lambda r: r[2]["animales"].append(dict(r[2]["animales"][0])), "repite 1 animal"),
    (lambda r: r[2]["animales"].append({**r[2]["animales"][0], "animal_id": 7}), "repite 1 animal"),
    (lambda r: r[2]["animales"].append({**r[3]["animales"][0], "animal_id": 7}), "repite 1 animal"),
    (lambda r: r[2]["animales"].append({**r[2]["animales"][0], "roi_filepath": "otro.jpg"}), "repite 1 animal"),
    (lambda r: r[1]["animales"].append(dict(r[1]["animales_eliminados"][0])), "repite 1 animal"),
])
def test_another_program_cannot_take_anything_away(full, change, why):
    before = D.load(full)
    other = json.loads(full.read_text(encoding="utf-8"))
    change(other)
    full.write_text(json.dumps(other), encoding="utf-8")
    assert D.load(full) == before
    told = D.notices(full)
    assert len(told) == 1 and why in told[0]["texto"] and (full.parent / told[0]["archivo"]).is_file()


def test_another_program_can_still_add(full):
    other = json.loads(full.read_text(encoding="utf-8"))
    for r in other:
        r["video_filepath"] = r["video_filepath"].replace("\\", "/")      # misma ruta, escrita distinto
        r["animales"][0]["identificacion"] = {"modelo": {"etiquetas": ["ocelote"]}, "revision": {"etiqueta": "ocelote", "revisor": "Luis"}}
        r["animales"][-1]["nota"] = "campo nuevo"
    other.append(_full(full.parent, 9))
    full.write_text(json.dumps(other), encoding="utf-8")
    for r in other:
        r["video_filepath"] = r["video_filepath"].replace("/", "\\")
    assert D.load(full) == other and D.notices(full) == []


def test_an_old_campaign_written_with_the_other_slash_can_be_saved(camp):
    camp.write_text(camp.read_text(encoding="utf-8").replace(json.dumps(str(camp.parent))[1:-1] + "\\\\", camp.parent.as_posix() + "/"), encoding="utf-8")
    assert camp.parent.as_posix() in camp.read_text(encoding="utf-8")
    D.update(camp, lambda r: r[0].update(n="x"))
    assert len(D.load(camp)) == 5 and D.load(camp)[0]["n"] == "x"


def test_a_file_named_by_the_agent_is_found_in_its_campaign(tmp_path):
    from craix.ecology import registry as reg
    cfg = tmp_path / "cfg"
    cfg.mkdir()
    for name, cam, files in (("A", "CAM1", ["1.JPG"]), ("B", "CAM2", ["1.JPG", "2.MOV"]), ("C", "CAM3", ["1.JPG"])):
        d = tmp_path / name / cam / "detected_images"
        d.mkdir(parents=True)
        for f in files:
            (d / f).touch()
        reg.register(cfg, tmp_path / name, {"proyecto": {"id": f"PRY-{name}", "nombre": name}}, 1)
    find = lambda *a, **k: (reg.find_file(cfg, *a, **k) or {}).get("nombre")                                           # noqa: E731
    a = str(tmp_path / "A")
    assert find("2.mov", skip=a) == "B" and find("CAM9/x/2.MOV", skip=a) == "B" and find("1.jpg", "| 3 | cam3 | 1.jpg", skip=a) == "C"
    assert find("1.jpg", first=str(tmp_path / "B"), skip=a) == "B" and reg.find_file(cfg, "1.jpg", skip=a)["campanas"] == 2
    assert find("1.jpg", message="Están en C.", skip=a) == "C" and reg._named("Natalia segundo cambio procesado", "En **Natalia segundo cambio** hay 5") == 3
    assert reg._named("Muestra", "se muestra en Natalia") == 1 and reg._named("Campamento", "nada") == 0
    assert find("no.jpg") is None and find("*") is None and find("*.jpg") is None and find("../../x.jpg") is None
    shutil.rmtree(tmp_path / "B")
    assert find("2.mov") is None

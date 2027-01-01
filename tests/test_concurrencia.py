"""Dos ediciones a la vez: ninguna se pierde en silencio. Solo datos sinteticos, con procesos de verdad."""

import json
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from craix.ecology import store
from craix.storage import detections_json as D

from test_stage1 import FakeDetector, data_folder  # noqa: F401

CREW: list[subprocess.Popen] = []
_popen = subprocess.Popen


def start(*a, **k):
    CREW.append(_popen(*a, **k))
    return CREW[-1]


@pytest.fixture(autouse=True)
def _nobody_left():
    """Si una prueba falla, sus procesos no quedan corriendo."""
    yield
    for p in CREW:
        if p.poll() is None:
            p.kill()
        p.wait(10)
        for pipe in (p.stdin, p.stdout, p.stderr):
            if pipe:
                pipe.close()
    CREW.clear()


# Toda espera entre procesos tiene limite, y quien se cansa lo dice.
UNTIL = """
import sys, time
def until(*files):
    end = time.time() + 40
    while not any(f.exists() for f in files):
        if time.time() > end:
            sys.exit(f"se agotó la espera de {files[0].name}")
        time.sleep(0.005)
"""
TIMES = 50                          # por proceso: 100 ediciones en total en cada ruta
# La barrera va ANTES de empezar: dentro de la edicion, con las transacciones en fila, el segundo nunca llegaria a ella.
WORKER = UNTIL + """
from pathlib import Path
from craix.storage import detections_json as D

D.claim = lambda folder: None                   # aqui se prueba la transaccion; que solo escriba uno se prueba aparte
D.MIRROR_S = 999
path, me, how, times = Path(sys.argv[1]), int(sys.argv[2]), sys.argv[3], int(sys.argv[4])
mine = path.parent / "CAM1" / "detected_videos" / f"v{me}.mp4"
def fn(records):
    for r in records:
        if Path(r["video_filepath"]).name == mine.name:
            r["n"] += 1
            time.sleep(0.002)
        if how in ("todo", "ausente") and Path(r["video_filepath"]).name == "v2.mp4":
            r["n"] += 1                          # los dos cambian tambien el mismo registro
kw = {"todo": {}, "files": {"files": [mine]}, "crops": {"crops": [path.parent / "CAM1" / "ROI_animal_images" / f"v{me}.jpg"]},
      "ausente": {"files": [path.parent / "no_esta.mp4"]}}[how]
(path.parent / f"listo{me}").touch()
until(path.parent / "ya")
for _ in range(times):
    D.update(path, fn, **kw)
"""


def rows(path):
    return [r["n"] for r in D.load(path)]


@pytest.fixture()
def camp(tmp_path):
    f = tmp_path / "A" / "video_detections.json"
    f.parent.mkdir()
    D.save(f, [{"video_filepath": str(f.parent / "CAM1" / "detected_videos" / f"v{i}.mp4"), "n": 0,
                "animales": [{"roi_filepath": str(f.parent / "CAM1" / "ROI_animal_images" / f"v{i}.jpg")}]} for i in range(3)])
    return f


@pytest.mark.parametrize("how", ["todo", "files", "crops", "ausente"])
def test_two_processes_keep_every_edit(camp, how):
    crew = [start([sys.executable, "-c", WORKER, str(camp), str(k), how, str(TIMES)], stderr=subprocess.PIPE, text=True) for k in (0, 1)]
    end = time.time() + 60
    while not all((camp.parent / f"listo{k}").exists() for k in (0, 1)) and time.time() < end:
        time.sleep(0.01)
    (camp.parent / "ya").touch()
    for p in crew:
        _, err = p.communicate(timeout=90)
        assert p.returncode == 0, err
    assert rows(camp) == [TIMES, TIMES, 2 * TIMES if how in ("todo", "ausente") else 0]


def test_what_was_read_before_another_change_is_refused(camp):
    old, seen = D.versioned(camp)
    D.update(camp, lambda rs: rs[0].update(n=7))
    old[1]["n"] = 9
    with pytest.raises(D.Conflict, match="No se guardó nada"):
        D.save(camp, old, expected=seen)
    assert rows(camp) == [7, 0, 0]
    fresh, seen = D.versioned(camp)
    fresh[1]["n"] = 9
    D.save(camp, fresh, expected=seen)
    assert rows(camp) == [7, 9, 0]


def test_nothing_is_announced_if_it_was_not_saved(camp, monkeypatch):
    told = []
    monkeypatch.setattr(D, "on_save", [told.append])

    def bad(rs):
        rs[0]["n"] = 5
        raise RuntimeError("se cortó")
    for kw in ({}, {"files": [camp.parent / "CAM1" / "detected_videos" / "v0.mp4"]}):
        with pytest.raises(RuntimeError):
            D.update(camp, bad, **kw)
    assert rows(camp) == [0, 0, 0] and not told
    D.update(camp, lambda rs: rs[0].update(n=1))
    assert told == [camp]


def test_an_edit_is_never_run_twice(camp, monkeypatch):
    """Si la base se daña despues de ejecutar la edicion no se repite sola: pudo mover un recorte."""
    ran = []

    def broken(*a):
        raise D.sqlite3.DatabaseError("database disk image is malformed")
    monkeypatch.setattr(D, "_write", broken)
    with pytest.raises(D.sqlite3.DatabaseError):
        D.update(camp, lambda rs: ran.append(1))
    assert ran == [1]


def test_a_busy_database_waits_a_limited_time_and_says_so(camp, monkeypatch):
    monkeypatch.setattr(D, "WAIT_S", 0.3)
    other = D.sqlite3.connect(D.database(camp), isolation_level=None)
    other.execute("BEGIN IMMEDIATE")
    at, ran = time.time(), []
    with pytest.raises(D.Busy, match="vuelva a intentarlo"):
        D.update(camp, lambda rs: ran.append(1))
    other.execute("ROLLBACK")
    other.close()
    assert time.time() - at < 5 and not ran and rows(camp) == [0, 0, 0]


# ------------------------------------------------------------------ un solo crAIX por campaña
def test_a_second_craix_is_told_before_it_changes_anything(camp, tmp_path):
    from craix.storage import escritor
    hold = ("import sys; from pathlib import Path; from craix.storage import escritor as e; e.FILE = Path(sys.argv[1]); "
            "e.claim(sys.argv[2]); print('mia', flush=True); sys.stdin.readline()")
    escritor.release(camp.parent)                        # la fixture ya la edito
    escritor_file = escritor.FILE
    p = start([sys.executable, "-c", hold, str(escritor_file), str(camp.parent)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert p.stdout.readline().strip() == "mia"
        ran = []
        with pytest.raises(escritor.InUse, match="Otra ventana de crAIX"):
            D.update(camp, lambda rs: ran.append(1))
        with pytest.raises(escritor.InUse):
            store.save(camp.parent, store.load(camp.parent), "x")
        assert not ran and rows(camp) == [0, 0, 0] and not store.path_of(camp.parent).exists()       # mirar si se puede
        escritor.claim(tmp_path / "otra")                # las demas campañas siguen libres
        # un traslado que la otra ventana hace ahora mismo no es uno cortado: abrir la campaña aqui no lo deshace
        con = D.sqlite3.connect(D.database(camp), isolation_level=None)
        con.execute("INSERT INTO traslados VALUES ('CAM1/x.mp4', 'CAM1/detected_videos/v0.mp4', 1, '')")
        assert D.recover(camp) == [] and con.execute("SELECT count(*) FROM traslados").fetchone()[0] == 1
        con.execute("DELETE FROM traslados")
        con.close()
        from craix.analytics import human_time
        with pytest.raises(escritor.InUse):
            human_time.start(camp.parent, "Ana", "revision")
        assert human_time.current(camp.parent)["sesiones"] == []
    finally:
        p.kill()                                         # se cierra de golpe: el sistema la suelta
        p.wait()
    for _ in range(50):
        try:
            D.update(camp, lambda rs: rs[0].update(n=1))
            break
        except escritor.InUse:
            time.sleep(0.1)
    assert rows(camp) == [1, 0, 0]


def test_the_page_gets_a_conflict_and_not_a_program_error(monkeypatch):
    from fastapi.testclient import TestClient
    from craix.api.server import create_app
    from craix.config import load_settings
    from craix.storage.escritor import Conflict
    app = create_app(load_settings())

    @app.get("/prueba-conflicto")
    def boom():
        raise Conflict("cambió mientras tanto")
    app.router.routes.insert(0, app.router.routes.pop())
    r = TestClient(app, raise_server_exceptions=False).get("/prueba-conflicto")
    assert r.status_code == 409 and r.json()["detail"] == "cambió mientras tanto"


# ------------------------------------------------------------------ la ficha de Analitica
def test_two_requests_on_the_project_keep_both(tmp_path):
    from craix.ecology.service import EcologyService
    eco, fail = EcologyService.__new__(EcologyService), []

    def add(k):
        try:
            for i in range(10):
                eco.save_entity(tmp_path, "estaciones", {"nombre": f"E{k}-{i}"}, "Ana")
        except Exception as exc:  # noqa: BLE001
            fail.append(exc)
    crew = [threading.Thread(target=add, args=(k,)) for k in range(4)]
    for t in crew:
        t.start()
    for t in crew:
        t.join()
    data = store.load(tmp_path)
    assert not fail and len(data["estaciones"]) == 40 and data["revision"] == 40


def test_an_old_copy_of_the_project_does_not_replace_the_new_one(tmp_path):
    store.save(tmp_path, store.empty(), "uno")
    a, b = store.load(tmp_path), store.load(tmp_path)
    a["proyecto"]["nombre"], b["proyecto"]["nombre"] = "A", "B"
    store.save(tmp_path, a, "dos")
    with pytest.raises(store.Conflict):
        store.save(tmp_path, b, "tres")
    assert store.load(tmp_path)["proyecto"]["nombre"] == "A"
    store.restore(tmp_path, store.backups(tmp_path)[0])      # restaurar reemplaza a proposito
    assert store.load(tmp_path)["proyecto"]["nombre"] == "" and store.load(tmp_path)["revision"] == 3
    p = store.path_of(tmp_path)
    old = json.loads(p.read_text(encoding="utf-8"))
    del old["revision"]                                      # de una version anterior de crAIX
    p.write_text(json.dumps(old), encoding="utf-8")
    assert store.save(tmp_path, store.load(tmp_path), "cuatro")["revision"] == 1


def test_a_crop_returns_if_its_record_was_not_saved(tmp_path):
    from craix.storage.operaciones import FILE, operation
    a, b, c = (tmp_path / n for n in ("a.jpg", "b.jpg", "c.jpg"))
    a.write_bytes(b"x")
    with pytest.raises(OSError):
        with operation(tmp_path / "video_detections.json") as op:
            op.move(a, b)
            c.write_bytes(b"y")
            op.made(c)
            raise OSError("disco lleno")
    assert a.exists() and not b.exists() and not c.exists() and not (tmp_path / FILE).exists()


# ------------------------------------------------------------------ campañas de antes, versiones y cortes, entre procesos
def go(code, *args):
    return start([sys.executable, "-c", code, *map(str, args)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def together(folder, crew):
    end = time.time() + 60
    while not all((folder / f"listo{k}").exists() for k in range(len(crew))) and time.time() < end:
        time.sleep(0.01)
    (folder / "ya").touch()
    return [(p.communicate(timeout=90), p.returncode) for p in crew]


def test_an_old_campaign_with_only_json_is_converted_once(tmp_path):
    f = tmp_path / "video_detections.json"
    f.write_text(json.dumps([{"video_filepath": str(tmp_path / "CAM1" / "detected_videos" / f"v{i}.mp4"), "n": 0} for i in range(3)]), encoding="utf-8")
    for (_, err), code in together(tmp_path, [go(WORKER, f, k, "todo", 20) for k in (0, 1)]):
        assert code == 0, err
    assert rows(f) == [20, 20, 40]
    D.update(f, lambda rs: None)
    D.flush()
    assert [r["n"] for r in json.loads(f.read_text(encoding="utf-8"))] == [20, 20, 40]         # y la copia en JSON queda al dia


def test_two_decisions_on_the_same_version_never_both_win(camp):
    code = UNTIL + """
from pathlib import Path
from craix.storage import detections_json as D
D.claim = lambda f: None
D.MIRROR_S = 999
path, me = Path(sys.argv[1]), sys.argv[2]
(path.parent / f"listo{me}").touch()
until(path.parent / "ya")
won = lost = 0
for _ in range(50):
    got, seen = D.versioned(path)
    got[0]["n"] += 1
    time.sleep(0.003)                            # la persona piensa
    try:
        D.save(path, got, expected=seen)
        won += 1
    except D.Conflict:
        lost += 1
print(won, lost)
"""
    won = lost = 0
    for (out, err), rc in together(camp.parent, [go(code, camp, k) for k in (0, 1)]):
        assert rc == 0, err
        a, b = map(int, out.split())
        won, lost = won + a, lost + b
    assert won + lost == 100 and lost and rows(camp)[0] == won          # cada una se guardo o se aviso


def test_a_process_killed_while_saving_changes_nothing(camp):
    code = """
import os, sys
from pathlib import Path
from craix.storage import detections_json as D
D.claim = lambda f: None
real = D._write
def cut(*a):
    real(*a)
    os._exit(9)                                  # ya escribio las filas, sin confirmar
D._write = cut
D.update(Path(sys.argv[1]), lambda rs: [r.update(n=9) for r in rs])
"""
    p = go(code, camp)
    p.communicate(timeout=60)
    assert p.returncode == 9 and rows(camp) == [0, 0, 0]
    D.update(camp, lambda rs: rs[0].update(n=1))
    assert rows(camp) == [1, 0, 0]


@pytest.mark.parametrize("moved", [False, True])
def test_another_process_finishes_a_move_cut_in_half(camp, moved):
    src, dest = camp.parent / "CAM1" / "q.mp4", camp.parent / "CAM1" / "detected_videos" / "q.mp4"
    dest.parent.mkdir(parents=True)
    src.write_bytes(b"video")
    code = """
import os, sys
from pathlib import Path
from craix.storage import detections_json as D
D.claim = lambda f: None
path, src, dest = map(Path, sys.argv[1:4])
def go(a, b):
    if sys.argv[4] == "True":
        a.replace(b)
    os._exit(9)
D.add_and_move(path, src, dest, {"video_filepath": str(dest), "n": 5}, go)
"""
    p = go(code, camp, src, dest, moved)
    p.communicate(timeout=60)
    assert p.returncode == 9 and len(D.recover(camp)) == 1
    assert rows(camp) == ([0, 0, 0, 5] if moved else [0, 0, 0])         # con su registro, o pendiente como al principio
    assert dest.exists() == moved and src.exists() != moved and D.recover(camp) == []


def test_two_programs_on_the_project_one_saves_and_the_other_is_told(tmp_path):
    from craix.storage import escritor
    code = UNTIL + """
from pathlib import Path
from craix.storage import escritor
escritor.FILE = Path(sys.argv[3])
from craix.ecology.service import EcologyService
folder, me, eco, n = Path(sys.argv[1]), sys.argv[2], EcologyService.__new__(EcologyService), 0
(folder / f"listo{me}").touch()
until(folder / "ya")
try:
    for i in range(20):
        try:
            eco.save_entity(folder, "estaciones", {"nombre": f"E{me}-{i}"}, "Ana")
            n += 1
        except escritor.InUse:
            pass
finally:
    (folder / f"fin{me}").touch()                        # aunque falle: el otro no se queda esperando
print(n)
until(folder / f"fin{1 - int(me)}")                      # quien la tiene no se cierra hasta que el otro termine
"""
    got = together(tmp_path, [go(code, tmp_path, k, escritor.FILE) for k in (0, 1)])
    assert all(rc == 0 for _, rc in got), got
    assert sorted(int(out) for (out, _), _ in got) == [0, 20]
    assert len(store.load(tmp_path)["estaciones"]) == 20


def test_reading_the_project_does_not_stop_another_window_from_saving(tmp_path):
    """Windows no deja reemplazar un archivo que alguien lee en ese instante: se reintenta. Antes el guardado fallaba."""
    store.save(tmp_path, store.empty(), "uno")
    code = UNTIL + """
from pathlib import Path
from craix.ecology import store
folder = Path(sys.argv[1])
(folder / f"listo{sys.argv[2]}").touch()
until(folder / "ya")
while not (folder / "basta").exists():
    store.load(folder)
"""
    crew = [go(code, tmp_path, k) for k in (0, 1)]
    end = time.time() + 40
    while not all((tmp_path / f"listo{k}").exists() for k in (0, 1)) and time.time() < end:
        time.sleep(0.01)
    (tmp_path / "ya").touch()
    try:
        for _ in range(60):
            store.save(tmp_path, store.load(tmp_path), "otro")
    finally:
        (tmp_path / "basta").touch()
    for p in crew:
        _, err = p.communicate(timeout=30)
        assert p.returncode == 0, err
    assert store.load(tmp_path)["revision"] == 61


# ------------------------------------------------------------------ la revision de la persona
@pytest.fixture()
def reviewed(data_folder):  # noqa: F811
    from craix.config import load_settings
    from craix.pipeline.stage1 import Stage1Runner
    from craix.pipeline.state import JobState
    from craix.review.service import ReviewService
    from craix.storage.folders import FolderManager
    cfg = load_settings()
    cams = [c for c in FolderManager(cfg).scan(data_folder) if c.pending_videos or c.pending_images]
    Stage1Runner(cfg, FakeDetector(), JobState("t", str(data_folder)), threading.Event()).run(data_folder, cams)
    svc = ReviewService(cfg)
    return svc, data_folder, next(i["id"] for i in svc.list_items(data_folder)["items"] if i["name"] == "animal.mp4")


def files(folder):
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file() and "_craix" not in p.as_posix() and p.suffix != ".csv")


@pytest.mark.parametrize("fails", ["guardar", "recorte"])
def test_a_correction_that_fails_leaves_everything_as_it_was(reviewed, monkeypatch, fails):
    from craix.review.service import ReviewService
    svc, folder, item = reviewed
    js = folder / "video_detections.json"
    before, data = files(folder), D.load(js)

    def bad(*a, **k):
        raise PermissionError("en uso")
    with monkeypatch.context() as m:
        m.setattr(D, "_write", bad) if fails == "guardar" else m.setattr(ReviewService, "_sidecar", staticmethod(bad))
        with pytest.raises(PermissionError):
            svc.decide(folder, item, "mover", "Ana")
    assert files(folder) == before and D.load(js) == data and not (folder / "revision_humana.csv").exists()
    svc.decide(folder, item, "mover", "Ana")                     # y despues se puede
    after, data = files(folder), D.load(js)
    with monkeypatch.context() as m:
        m.setattr(D, "_write", bad)
        with pytest.raises(PermissionError):
            svc.undo(folder, "Ana")
    assert files(folder) == after and D.load(js) == data
    svc.undo(folder, "Ana")
    assert files(folder) == before


def test_nothing_changes_if_the_decision_cannot_be_written_down(reviewed, monkeypatch):
    import builtins
    from craix.review.service import ReviewError
    svc, folder, item = reviewed
    svc.decide(folder, item, "aprobar", "Ana")
    before, data, real = files(folder), D.load(folder / "video_detections.json"), open

    def excel(p, mode="r", *a, **k):
        if str(p).endswith("revision_humana.csv") and mode != "r":
            raise PermissionError("en uso")
        return real(p, mode, *a, **k)
    monkeypatch.setattr(builtins, "open", excel)
    with pytest.raises(ReviewError, match="Excel"):
        svc.decide(folder, item, "mover", "Ana")
    assert files(folder) == before and D.load(folder / "video_detections.json") == data


def test_two_people_moving_the_same_file_move_it_once(reviewed):
    from craix.review.service import ReviewError
    svc, folder, item = reviewed
    gate, out = threading.Barrier(2), []

    def move(who):
        gate.wait()
        try:
            out.append(svc.decide(folder, item, "mover", who)["status"])
        except ReviewError:
            out.append("avisado")
    crew = [threading.Thread(target=move, args=(w,)) for w in ("Ana", "Beto")]
    for t in crew:
        t.start()
    for t in crew:
        t.join()
    assert sorted(out) == ["avisado", "corregido"] and len(svc._log(folder).read()) == 1
    svc.undo(folder, svc._log(folder).read()[0]["revisor"])
    assert (folder / item).exists()

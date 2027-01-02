"""Dos computadores sobre la misma carpeta de OneDrive, servidor o NAS."""
import json

import pytest

from craix.storage import compartida, escritor


@pytest.fixture
def pc(tmp_path, monkeypatch):
    """La carpeta compartida y una forma de pasar de un computador a otro: cada uno con su bloqueo propio, como en la realidad."""
    camp = tmp_path / "OneDrive - Empresa" / "campaña"
    camp.mkdir(parents=True)
    clock = [1_000_000.0]
    monkeypatch.setattr(escritor.time, "time", lambda: clock[0])
    monkeypatch.setattr(escritor, "_pulse", object())                                        # sin hilo: los latidos se dan a mano
    state = {}

    def use(name):
        mem = state.setdefault(name, {k: type(getattr(escritor, k))() for k in ("_mine", "_since", "_noted", "_lost")} | {"_fd": None})
        for k, v in mem.items():
            monkeypatch.setattr(escritor, k, v)
        monkeypatch.setattr(escritor, "FILE", tmp_path / name / "edicion.lock")
        monkeypatch.setattr(compartida, "me", lambda: (name, f"PC-{name}"))
    use.camp, use.clock = camp, clock
    return use


def test_only_folders_another_computer_can_open(tmp_path):
    assert compartida.shared(tmp_path / "OneDrive - Empresa" / "c") and compartida.shared(tmp_path / "Google Drive" / "c") and compartida.shared(r"\\nas\c")
    assert not compartida.shared(tmp_path / "campaña")
    (tmp_path / "campaña").mkdir()
    escritor.claim(tmp_path / "campaña")
    assert not list((tmp_path / "campaña").iterdir())                                         # en el propio equipo no se deja nada


def test_second_computer_only_looks_until_the_first_closes(pc):
    pc("a")
    escritor.claim(pc.camp)
    pc("b")
    for _ in range(2):
        with pytest.raises(escritor.InUseElsewhere, match="PC-a"):
            escritor.claim(pc.camp)
    assert compartida.other(pc.camp) == "PC-a"
    pc("a")
    escritor.claim(pc.camp)
    escritor.close()
    assert not (pc.camp / compartida.FOLDER).exists()
    pc("b")
    escritor.claim(pc.camp)


def test_a_computer_that_died_does_not_keep_the_campaign(pc):
    pc("a")
    escritor.claim(pc.camp)
    pc("b")
    pc.clock[0] += compartida.LIMIT + 1
    escritor.claim(pc.camp)
    # el primero vuelve de estar suspendido: ahora es el quien solo mira, desde el primer intento
    pc("a")
    pc.clock[0] += 5
    with pytest.raises(escritor.InUseElsewhere, match="PC-b"):
        escritor.claim(pc.camp)
    pc("b")
    escritor.pulse()
    escritor.claim(pc.camp)


def test_notices_are_renewed(pc):
    pc("a")
    escritor.claim(pc.camp)
    for _ in range(4):
        pc.clock[0] += compartida.LIMIT - 50
        escritor.pulse()
    pc("b")
    with pytest.raises(escritor.InUseElsewhere):
        escritor.claim(pc.camp)


def test_both_entered_before_the_sync_arrived(pc):
    """OneDrive tarda: los dos empezaron sin verse. Al llegar los avisos sigue el primero."""
    pc("a")
    escritor.claim(pc.camp)
    notice = pc.camp / compartida.FOLDER / "a.json"
    hidden = notice.read_text("utf-8")
    notice.unlink()
    pc("b")
    pc.clock[0] += 20
    escritor.claim(pc.camp)
    notice.write_text(hidden, "utf-8")
    escritor.pulse()
    with pytest.raises(escritor.InUseElsewhere, match="PC-a"):
        escritor.claim(pc.camp)
    pc("a")
    escritor.pulse()
    escritor.claim(pc.camp)


def test_broken_or_half_synced_notice_is_ignored(pc):
    d = pc.camp / compartida.FOLDER
    d.mkdir()
    (d / "x.json").write_text("{", "utf-8")
    (d / "y.json").write_text(json.dumps({"id": "y"}), "utf-8")
    pc("a")
    escritor.claim(pc.camp)

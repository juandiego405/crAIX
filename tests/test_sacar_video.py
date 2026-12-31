"""Un video sin animales que llego hasta «Identificar especies»: se saca de ahi, no se borra y se puede deshacer."""

import threading
import time

import pytest

from craix.review import service
from craix.review.service import ReviewError
from test_agent import AGENT, WHY, env, model_dir  # noqa: F401
from test_species import CIERVO, PECARI


def _post(env, what, ident, ok=True):  # noqa: F811
    r = env.http.post(f"/api/species/{what}", json={"data_folder": str(env.data), "id": ident, "reviewer": "Ana"})
    assert (r.status_code == 200) == ok, r.text
    return r.json()


def _items(env):  # noqa: F811
    return {i["id"]: i for i in env.svc.species.list_items(env.data)["items"]}


def test_a_file_leaves_species_and_comes_back_as_it_was(env):  # noqa: F811
    env.to_species()
    fid = env.fid("dos.jpg")
    c1, c2 = env.crops("dos.jpg")
    env.svc.species.decide(env.data, c1, "corregir", "Ana", CIERVO)
    before, records = _items(env), sorted(env.records(), key=lambda r: r["original_name"])
    mine = env.op("propose_species_correction", recorte=c2, etiqueta=PECARI, justificacion=WHY, agente=AGENT)["id"]
    other = env.op("propose_species_correction", recorte=env.crops("uno_de_dos.mp4")[0], etiqueta=PECARI, justificacion=WHY, agente=AGENT)["id"]

    out = _post(env, "discard-file", fid)["id"]
    assert (env.data / out).exists() and not (env.data / fid).exists() and out != fid
    assert set(_items(env)) == set(before) - {c1, c2}
    states = {k: env.svc.props.get(env.data, k)["estado"] for k in (mine, other)}
    assert states[mine] == "retirada" and states[other] == "pendiente"
    _post(env, "discard-file", out, ok=False)                     # ya esta sin animales: no lo devuelve por error

    assert _post(env, "restore-file", out)["id"] == fid
    assert _items(env) == before and sorted(env.records(), key=lambda r: r["original_name"]) == records
    _post(env, "restore-file", fid, ok=False)
    assert _post(env, "discard-file", fid)["id"] == out           # rehacer


def test_a_file_in_use_is_never_duplicated(tmp_path):
    a, b = tmp_path / "a.mp4", tmp_path / "b.mp4"
    a.write_bytes(b"x")
    f = open(a, "rb")
    if service.os.name == "nt":
        with pytest.raises(ReviewError):
            service.move_media(a, b, wait=0.2)
        assert a.exists() and not b.exists()
    threading.Thread(target=lambda: (time.sleep(0.3), f.close())).start()
    service.move_media(a, b, wait=5)
    assert b.exists() and not a.exists()

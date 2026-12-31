"""«Se parece a…»: que recortes cuentan, que nunca se sugiere el mismo animal, el acierto que se anota y la pista del agente."""

import json

import cv2
import numpy as np
import pytest

pytest.importorskip("mcp")
from craix.agent import aids  # noqa: E402
from craix.lector import memoria, parecidos  # noqa: E402
from craix.species.taxonomy import Taxonomy  # noqa: E402

from test_agent import env  # noqa: E402,F401
from test_auditoria import on, verified  # noqa: E402
from test_directo import AI, API, every, go  # noqa: E402,F401
from test_species import CIERVO, FAM_PEC, JABALI, PECARI, TATABRO, model_dir  # noqa: E402,F401

V = "4.0.1a"


def put(folder, crop, vector, label="", camera="", video="", when="2026-01-01T10:00:00", by="Ana", via="busqueda", shade=0):
    """Un recorte en la memoria, con su archivo."""
    p = folder / crop
    p.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(p), np.full((12, 12, 3), shade or abs(hash((str(folder), crop))) % 250, np.uint8))
    memoria.add_vectors(folder, [str(p)], np.array([vector], "f4"), V)
    with memoria._open() as db:
        db.execute("UPDATE recortes SET huella=?, camara=?, archivo=?, momento=?, pais='COL', estado=?, etiqueta=?, via=?, revisor=?, fecha='2026-01-02' "
                   "WHERE campana=? AND recorte=?", (f"{folder}{crop}", camera or crop.split("/")[0], video or crop, when,
                                                     "vigente" if label else "sin_etiqueta", label or None, via, by, str(folder), crop))
    db.close()


@pytest.fixture()
def book(tmp_path, model_dir):  # noqa: F811
    class Case:
        tax, old, new = Taxonomy(model_dir), tmp_path / "Vieja", tmp_path / "Nueva"

        def names(self, crop="C/x.jpg"):
            return [(x["nombre_cientifico"], x["parecido"], x["confirmados"]) for x in parecidos.find(self.tax, self.new, crop)]
    put(Case.new, "C/x.jpg", [1, 0, 0, 0], when="2026-03-01T10:00:00")
    return Case()


def test_the_closest_confirmed_species_come_first(book):
    put(book.old, "A/1.jpg", [1, .3, 0, 0], PECARI)
    put(book.old, "A/2.jpg", [1, 0, .3, 0], PECARI, when="2026-01-05T10:00:00")
    put(book.old, "B/3.jpg", [1, 0, 0, .95], JABALI)
    put(book.old, "B/4.jpg", [0, 1, 0, 0], TATABRO)                                          # no se parece
    assert book.names() == [("Pecari tajacu", "alto", 2), ("Sus scrofa", "medio", 1)]
    first = parecidos.find(book.tax, book.new, "C/x.jpg")[0]
    assert first["revisor"] == "Ana" and first["campana"] == "Vieja" and parecidos.photo(first["foto"]).parent.name == "A"
    assert parecidos.find(book.tax, book.new, "C/no_esta.jpg") == [] and parecidos.photo(9999) is None


@pytest.mark.parametrize("bad", [{"by": "IA · m"}, {"via": "aceptacion_en_bloque"}, {"via": "recuperada"}, {"label": FAM_PEC}, {"label": CIERVO}, {"label": ""}])
def test_only_what_a_person_confirmed_by_looking_is_suggested(book, bad):
    put(book.old, "A/1.jpg", [1, 0, 0, 0], **{"label": PECARI, **bad})
    assert book.names() == []


def test_the_same_animal_never_suggests_itself(book):
    """Volver a procesar un lote ya revisado no puede «recordar» la respuesta."""
    put(book.new, "C/x.jpg", [1, 0, 0, 0], camera="C", video="C/v.mov", when="2026-03-01T10:00:00")
    put(book.old, "C/a.jpg", [1, 0, 0, 0], PECARI, camera="C", video="C/otro.mov", when="2026-03-01T10:20:00")          # la misma visita
    put(book.old, "D/b.jpg", [1, 0, 0, 0], PECARI, camera="D", video="D/v_r4.mov", when="2026-03-01T10:00:00")          # el video copiado en otra camara
    assert book.names() == []
    put(book.old, "C/c.jpg", [1, 0, 0, 0], PECARI, camera="C", video="C/z.mov", when="2026-03-01T11:00:00")
    assert book.names() == [("Pecari tajacu", "alto", 1)]


def test_the_memory_is_limited_and_varied_and_follows_corrections(book, monkeypatch):
    monkeypatch.setattr(parecidos, "PER_SPECIES", 3)
    for k in range(6):
        put(book.old, f"A/grupo{k}.jpg", [1, 0, 0, 0], PECARI, video="A/g.mov", when="2026-01-01T10:00:00")
    for k in range(2):
        put(book.old, f"B/solo{k}.jpg", [1, 0, 0, 0], PECARI, when=f"2026-01-0{k + 2}T10:00:00")
    b = parecidos.book(book.tax)
    assert len(b.rows) == 3 and len({r["encuentro"] for r in b.rows}) == 3 and b.fast.dtype == np.float32 and not len(b.compact)
    assert parecidos.book(book.tax) is b                                                    # sin cambios no se vuelve a cargar
    put(book.old, "B/solo0.jpg", [1, 0, 0, 0], JABALI, when="2026-01-02T10:00:00")
    assert ("Sus scrofa", "alto", 1) in book.names()
    parecidos.release()
    assert parecidos._book is None and book.names()


def test_the_likeness_shown_is_the_one_of_the_photo_shown(book):
    put(book.old, "A/1.jpg", [1, .1, 0, 0], PECARI, by="Ana")
    put(book.old, "B/2.jpg", [1, 0, .95, 0], PECARI, by="Luis")
    put(book.old, "D/3.jpg", [1, 0, 0, .8], JABALI)
    assert book.names() == [("Pecari tajacu", "alto", 2), ("Sus scrofa", "alto", 1)]
    (book.old / "A/1.jpg").unlink()                                                          # queda la otra foto, que se parece menos
    t = parecidos.find(book.tax, book.new, "C/x.jpg")
    assert [(x["nombre_cientifico"], x["parecido"]) for x in t] == [("Sus scrofa", "alto"), ("Pecari tajacu", "medio")]
    assert t[1]["revisor"] == "Luis" and t[1]["distancia"] == pytest.approx(.275, abs=.002)


def test_one_more_reference_does_not_slow_down_the_rest(book, monkeypatch):
    rng = np.random.default_rng(1)
    for k in range(5):
        put(book.old, f"A/{k}.jpg", [1, *rng.random(3) * .5], (PECARI, JABALI)[k % 2], when=f"2026-01-0{k + 1}T10:00:00")
    full = parecidos.book(book.tax)
    v, want = np.array([1, 0, 0, 0], "f4"), full.distance(np.array([1, 0, 0, 0], "f4"))
    parecidos.release()
    monkeypatch.setattr(parecidos, "FAST_MB", 3 * 16 / 2 ** 20)                             # caben tres de las cinco
    b = parecidos.book(book.tax)
    assert (len(b.fast), len(b.compact), b.compact.dtype) == (3, 2, np.float16) and b.distance(v) == pytest.approx(want, abs=.002)
    assert [b.vector(i) for i in range(5)] == [pytest.approx(full.vector(i), abs=.002) for i in range(5)]


def test_a_big_memory_takes_half_and_answers_the_same(book, monkeypatch):
    rng = np.random.default_rng(1)
    for k in range(5):
        put(book.old, f"A/{k}.jpg", [1, *rng.random(3) * .5], (PECARI, JABALI)[k % 2], when=f"2026-01-0{k + 1}T10:00:00")
    full = [(x["nombre_cientifico"], x["distancia"]) for x in parecidos.find(book.tax, book.new, "C/x.jpg")]
    parecidos.release()
    monkeypatch.setattr(parecidos, "FAST_MB", 0)
    half = [(x["nombre_cientifico"], x["distancia"]) for x in parecidos.find(book.tax, book.new, "C/x.jpg")]
    assert parecidos.book(book.tax).compact.dtype == np.float16 and not len(parecidos.book(book.tax).fast) and full
    assert [s for s, _ in half] == [s for s, _ in full] and [d for _, d in half] == pytest.approx([d for _, d in full], abs=.002)


def test_it_can_be_measured_without_processing_again(book):
    for k, cam in enumerate("ABC"):
        put(book.old, f"{cam}/p.jpg", [1, 0, .1 * k, 0], PECARI, when=f"2026-01-0{k + 1}T10:00:00")
    put(book.old, "A/j.jpg", [0, 1, 0, 0], JABALI, when="2026-02-01T10:00:00")
    put(book.old, "A/j2.jpg", [0, 1, 0, 0], JABALI, when="2026-02-05T10:00:00")               # solo de su misma camara: no demuestra nada
    m = parecidos.measure(book.tax)
    assert (m["encuentros"], m["primera"], m["alguna"], m["con_sugerencia"]) == (5, 3, 3, 3)
    assert m["especies"][0]["especie"] == "Pecari tajacu"


def like(env, label, count=1):  # noqa: F811
    """La campaña abierta, con recortes que se parecen a uno confirmado en otra."""
    env.to_species()
    items = env.svc.species.list_items(env.data)["items"]
    for i in items:
        memoria.add_vectors(env.data, [str(env.data / i["crop"])], np.array([[1, 0, 0, 0]], "f4"), V)
    memoria.sync(env.data, env.records())
    put(env.data.parent / "Vieja", "Z/1.jpg", [1, 0, 0, 0], label, when="2020-01-01T10:00:00")
    return items


def test_the_screen_gets_suggestions_and_notes_if_they_were_right(env):  # noqa: F811
    items = like(env, TATABRO)
    ask = lambda c: env.http.post("/api/species/similar", json={"data_folder": str(env.data), "id": c}).json()["parecidos"]     # noqa: E731
    t = ask(items[0]["id"])[0]
    assert t["etiqueta"] == TATABRO and env.http.get("/api/species/similar/foto", params={"ref": t["foto"]}).status_code == 200
    assert env.http.get("/api/species/similar/foto", params={"ref": 9999}).status_code == 404

    def decide(c, label, action="corregir", origin="parecido", seen=(TATABRO,)):
        r = env.http.post("/api/species/decision", json={"data_folder": str(env.data), "id": c, "action": action, "reviewer": "Ana", "label": label, "origin": origin,
                                                              "suggested": seen if seen is None else list(seen)})
        assert r.status_code == 200, r.text
    decide(items[0]["id"], TATABRO)
    decide(items[1]["id"], JABALI)
    decide(items[2]["id"], TATABRO, origin="confirmacion_rapida")                            # no se anota: ahi no se sugirio nada
    row, = parecidos.record()
    assert (row["recortes"], row["con_sugerencia"], row["primera"], row["alguna"]) == (2, 2, 1, 1)
    decide(items[1]["id"], TATABRO, seen=None)                                                # corrige algo ya verificado: vale lo que vio la primera vez
    assert parecidos.record()[0]["primera"] == 2
    decide(items[0]["id"], None, action="reabrir")
    assert parecidos.record()[0]["recortes"] == 1
    decide(items[0]["id"], TATABRO, seen=[])                                                 # decidio antes de que saliera, o estaba oculta
    row, = parecidos.record()
    assert (row["recortes"], row["con_sugerencia"], row["primera"]) == (2, 1, 1)
    decide(items[2]["id"], TATABRO, seen=None)                                               # no se sabe que vio: no se anota
    assert parecidos.record()[0]["recortes"] == 2


def test_the_agent_gets_the_clue_only_when_it_is_on_and_it_ends_as_a_proposal(env, go):  # noqa: F811
    like(env, TATABRO)
    go(lambda ai, d: {n: {"respuesta": "?"} for n in d["detalle"]}, etapas=["especies"])
    assert "se_parece_a" not in AI.asked[0].texts[0]


def test_what_comes_from_the_clue_goes_to_the_person(env, go):  # noqa: F811
    on(env, pista_parecidos=True)
    items = like(env, TATABRO)
    r = go(every(TATABRO.split(";")[0]), etapas=["especies"])
    text = AI.asked[0].texts[0]
    assert "puede estar equivocada" in text and "Diferencias utiles" in text and "Tayassu pecari): parecido alto, 1 confirmado" in text
    assert r["propuestas"], r
    p = env.op("get_review_proposal", propuesta=r["propuestas"][0])
    assert "no son dos opiniones independientes" in json.dumps(p, ensure_ascii=False)
    assert all(i["status"] == "pendiente" for i in env.svc.species.list_items(env.data)["items"]) and items


def test_the_clue_is_not_sent_when_speciesnet_already_says_it(env):  # noqa: F811
    item = like(env, TATABRO)[0]
    tax = env.svc.engine.taxonomy()
    assert aids.similar(tax, env.data, item)
    assert aids.similar(tax, env.data, {**item, "prediction": tax.taxon(TATABRO).as_dict()}) == []


def test_the_clue_is_measured_blind_on_the_same_crops(env):  # noqa: F811
    verified(env, TATABRO)
    like(env, TATABRO)
    texts = []
    env.svc.chat._provider = lambda p, m, tools, system: AI(lambda ai, d: (texts.append(ai.texts[0]) or {
        str(n): (TATABRO if "se_parece_a" in d else JABALI).split(";")[0] for n in range(1, d["casillas"] + 1)}) and {
        str(n): {"respuesta": (TATABRO if "se_parece_a" in d else JABALI).split(";")[0]} for n in range(1, d["casillas"] + 1)}, tools)
    for aid in ("ninguna", "parecidos"):
        r = env.http.post(f"{API}/auditar", json={"carpeta": str(env.data), "proveedor": "claude", "modelo": "m", "ayudas": aid})
        assert r.status_code == 200, r.text
        env.svc.chat.direct.thread.join(60)
        assert env.svc.chat.direct.run["estado"] == "terminado", env.svc.chat.direct.run
    helped = next(m for m in env.op("audit_status")["modelos"] if m["ayudas"] == "parecidos")
    n = helped["mismos_recortes"]["recortes"]
    assert helped["mismos_recortes"] == {"recortes": n, "sin_ayudas": 0, "con_ayudas": n} and sum("se_parece_a" in t for t in texts) == 1
    assert env.human("ayudas", modo="parecidos")["ayudas"] == "parecidos" and env.human("ayudas", modo="ninguna")["ayudas"] == "ninguna"


def test_a_quick_confirmation_does_not_grade_the_ai(env):  # noqa: F811
    verified(env, origin="confirmacion_rapida")
    assert env.svc.audit.usable(env.data)[0] == []

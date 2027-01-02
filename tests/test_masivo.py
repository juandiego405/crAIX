"""Revision directa con varias consultas a la vez, aprobacion en bloque completa, enlaces a los videos y visor de documentos."""
import threading
import time

import pytest

pytest.importorskip("mcp")
from craix.agent.store import AgentStore  # noqa: E402
from craix.chat import direct  # noqa: E402
from craix.chat.providers import ProviderError, Step  # noqa: E402
from craix.storage import detections_json  # noqa: E402

from test_agent import AGENT, env, model_dir  # noqa: E402,F401
from test_species import PECARI  # noqa: E402


@pytest.fixture()
def fake(env, monkeypatch):  # noqa: F811
    """El recorrido con hojas de mentira: mide cuantas consultas van a la vez y que todo se registra una sola vez."""
    d, st = env.svc.chat.direct, AgentStore(env.data)
    s = type("S", (), {})()
    s.left, s.live, s.top, s.done, s.main, s.n = 8, 0, 0, [], set(), 0
    lock = threading.Lock()

    def operate(name, folder, a):
        s.main.add(threading.current_thread().name)
        if name == "get_review_mosaic":
            if not s.left:
                return {"datos": {"mosaico": None}, "imagenes": []}
            s.left -= 1
            s.n += 1
            mid = f"X-{s.n}"
            st.update_table("mosaicos", {mid: {"fase": "especies", "entradas": {"1": {"ids": [mid]}}}})
            return {"datos": {"mosaico": mid, "casillas": 1, "quedan_eventos": s.left, "detalle": {"1": {}}}, "imagenes": [{"mime": "image/jpeg", "b64": ""}]}
        s.done.append(a["mosaico"])
        return {"datos": {"propuestas": []}}
    monkeypatch.setattr(env.svc, "operate", operate)
    monkeypatch.setattr(env.svc.mosaics, "plan", lambda *a, **k: {"por_regla_sin_imagen": 0})

    class AI:
        def user(self, text, images=()): ...

        def step(self, on_text, cancelled):
            with lock:
                s.live += 1
                s.top = max(s.top, s.live)
                crowd = s.live
            time.sleep(0.15)
            with lock:
                s.live -= 1
            if s.fail and crowd > 1:
                raise ProviderError("Demasiadas consultas")
            on_text('{"casillas": {"1": {"respuesta": "animal"}}}')
            return Step(usd=s.usd)
    s.fail, s.usd = False, 0.0
    monkeypatch.setattr(env.svc.chat, "_provider", lambda *a: AI())

    def go(provider="chatgpt"):
        run = {"proveedor": provider, "modelo": "m", "camaras": [], "imagenes": 0, "tokens": 0, "consumo": {}, "usd": 0.0, "propuestas": [], "coinciden": 0, "para_la_persona": 0}
        d.halt.clear()
        d._stage(env.data, run, "especies", "", False)
        return run
    s.go = go
    return s


def test_several_questions_travel_at_once_but_crAIX_writes_one_by_one(fake):
    run = fake.go()
    assert fake.top == 4 and run["imagenes"] == 8 and sorted(fake.done) == [f"X-{n}" for n in range(1, 9)]
    assert fake.main == {threading.current_thread().name}


def test_a_local_model_gets_one_at_a_time(fake):
    fake.go("ollama")
    assert fake.top == 1 and len(fake.done) == 8


def test_if_the_provider_refuses_a_crowd_it_goes_on_one_by_one(fake):
    fake.fail = True
    fake.go()
    assert len(fake.done) == 8 and len(set(fake.done)) == 8                                       # nada se pierde ni se repite


def test_the_spending_limit_counts_what_is_on_its_way(fake, env):  # noqa: F811
    env.svc.chat.cfg["limite_usd"], fake.usd = 0.05, 0.02
    with pytest.raises(direct.AgentError, match="límite de gasto"):
        fake.go("claude")
    assert len(fake.done) <= 3


def test_what_an_ai_is_looking_at_is_not_sent_to_another(env):  # noqa: F811
    env.to_species()
    first = env.svc.mosaics.sheet(env.data, "especies")[0]
    ids = {i for e in AgentStore(env.data).table("mosaicos")[first["mosaico"]]["entradas"].values() for i in e["ids"]}
    env.svc.mosaics.flying[str(env.data)] = {f"especies|{i}" for i in ids}
    again = env.svc.mosaics.sheet(env.data, "especies")[0]
    if again["mosaico"]:
        assert not ids & {i for e in AgentStore(env.data).table("mosaicos")[again["mosaico"]]["entradas"].values() for i in e["ids"]}


def test_approving_many_species_writes_once_and_all_or_nothing(env, monkeypatch):  # noqa: F811
    env.to_species()
    ids = [i["id"] for i in env.svc.species.list_items(env.data)["items"]]
    real, n = detections_json._touch, []

    def busy(con):
        n.append(1)
        if len(n) == 1:
            raise PermissionError("OneDrive")
        real(con)
    monkeypatch.setattr(detections_json, "_touch", busy)              # ya escrito, sin confirmar
    with pytest.raises(PermissionError):
        env.svc.species.approve_many(env.data, ids, "Ana")
    assert {i["status"] for i in env.svc.species.list_items(env.data)["items"]} == {"pendiente"}  # nunca a medias
    r = env.http.post("/api/agent/persona/aprobar_todo", json={"carpeta": str(env.data), "persona": "Ana", "fase": "especies"}).json()["datos"]
    assert r["aprobados"] == len(ids) and r["quedan"] == 0 and len(n) == 2
    rows = (env.data / "revision_especies.csv").read_text(encoding="utf-8-sig").splitlines()
    assert len(rows) == len(ids) + 1


def test_a_batch_skips_what_was_already_decided(env):  # noqa: F811
    a, b = env.missing("uno_de_dos.mp4"), env.missing("omitido.mp4")
    env.human("rechazar", propuestas=[a["id"]])
    r = env.human("aprobar", propuestas=[a["id"], b["id"]], aplicar=True, con_alertas=True)
    assert [x["id"] for x in r["aplicadas"]] == [b["id"]] and not r["fallidas"]


def test_every_decision_links_to_its_videos(env):  # noqa: F811
    env.to_species()
    crops = [i["id"] for i in env.svc.species.list_items(env.data)["items"]]
    p = env.op("propose_species_batch", recortes=crops, especie=PECARI.split(";")[0], justificacion="Se ve el collar claro.", agente=AGENT) \
        if hasattr(env, "none") else env.svc.props.species_batch(env.data, AGENT, crops, PECARI, "Se ve el collar claro.", "collar")
    card = env.http.get("/api/agent/tarjeta", params={"carpeta": str(env.data), "propuesta": p["id"]}).json()
    assert {x["id"] for x in card["lugares"]} == {i["video_id"] for i in env.svc.species.list_items(env.data)["items"]}
    assert any(x["segundo"] is not None for x in card["lugares"] if x["tipo"] == "video")
    assert all(x["recorte"] in x["recortes"] and x["especie"]["etiqueta"] == card["datos"]["etiqueta"] for x in card["lugares"])
    tray = env.http.get("/api/agent/bandeja", params={"carpeta": str(env.data)}).json()
    assert all(x["lugares"] for k in ("claras", "dudosas") for x in tray[k])


@pytest.mark.parametrize("fmt", ["xlsx", "docx", "html", "csv"])
def test_documents_can_be_read_inside(env, fmt):  # noqa: F811
    env.to_species()
    parts = [{"tipo": "tabla", "titulo": "Archivos", "fuente": "archivos", "columnas": ["camara", "archivo", "individuos"]}]
    if fmt != "csv":
        parts += [{"tipo": "texto", "titulo": "Nota", "texto": "uno <script>x</script>"}, {"tipo": "fotos", "limite": 2},
                  {"tipo": "grafico", "titulo": "Por especie", "fuente": "identificaciones", "agrupar_por": ["nombre_comun"], "calculos": [{"funcion": "contar"}]}]
    name = env.op("create_document", titulo="Doc", formato=fmt, partes=parts, agente=AGENT)["archivo"]
    r = env.http.get("/api/agent/archivo/ver", params={"carpeta": str(env.data), "nombre": name})
    assert r.status_code == 200 and "sandbox" in r.headers["content-security-policy"] and "attachment" not in r.headers.get("content-disposition", "")
    assert "dos.jpg" in r.text and "<script" not in r.text and r.text.count("data:image/") == {"csv": 0, "xlsx": 3}.get(fmt, 4)          # con el logo arriba y crAIX al pie


def test_a_file_outside_the_campaign_is_not_shown(env):  # noqa: F811
    assert env.http.get("/api/agent/archivo/ver", params={"carpeta": str(env.data), "nombre": "../../x.html"}).status_code == 404
